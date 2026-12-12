"""Offline Vosk speech-to-text engine with anti-aliased capture, smooth AGC, pre-roll VAD, and voice barge-in."""

from __future__ import annotations

import array
from collections import deque
import json
import queue
import re
import struct
import threading
import time
import warnings
import zipfile
from pathlib import Path
from typing import Callable

with warnings.catch_warnings():
    warnings.simplefilter("ignore", DeprecationWarning)
    import audioop

import httpx

from core.config import ConfigManager

VOSK_SMALL_EN_URL = "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"
VOSK_SMALL_EN_NAME = "vosk-model-small-en-us-0.15"
VOSK_ACCURATE_EN_URL = "https://alphacephei.com/vosk/models/vosk-model-en-us-0.22-lgraph.zip"
VOSK_ACCURATE_EN_NAME = "vosk-model-en-us-0.22-lgraph"

_NOISE_BLIP_WORDS = {
    "huh", "uh", "uhh", "um", "umm", "hm", "hmm", "ah", "oh", "eh", "mhm",
    "the", "yeah", "yep", "yup", "especially", "actually", "really", "basically",
}

_SINGLE_WORD_VALID_COMMANDS = {
    "stop", "quiet", "cancel", "abort", "wait", "enough", "pause", "mute", "unmute",
    "play", "next", "previous", "skip", "screenshot", "roast", "refresh", "reload",
    "time", "date", "chrome", "youtube", "google", "spotify", "notepad", "calculator",
    "settings", "hello", "hi", "hey", "bye", "thanks",
}

# Directed stop phrases always trigger interrupt even if TTS recently spoke a common word like "stop"/"wait"
DIRECTED_STOP_PHRASES = (
    "rocket stop",
    "hey rocket stop",
    "hey rocket",
    "stop talking",
    "stop speaking",
    "stop it",
    "stop now",
    "shut up",
    "be quiet",
    "cancel that",
    "never mind",
    "nevermind",
    "hold on",
    "hush",
)
GENERIC_STOP_WORDS = (
    "stop",
    "quiet",
    "cancel",
    "abort",
    "wait",
    "enough",
    "pause",
    "mute",
)
_BARGE_IN_GRAMMAR = list(dict.fromkeys([*DIRECTED_STOP_PHRASES, *GENERIC_STOP_WORDS, "[unk]"]))
MIC_OFF_PHRASES = {
    "stop listening",
    "turn off mic",
    "turn off microphone",
    "mute microphone",
    "go to sleep",
}


def normalize_spoken_tokens(text: str) -> set[str]:
    """Return normalized lowercase word tokens from spoken or TTS text."""
    return set(re.findall(r"[a-z]+", (text or "").lower()))


def is_stop_command(text: str) -> bool:
    """Return True when an utterance is an explicit short command to stop/cancel Rocket."""
    cleaned = " ".join(re.findall(r"[a-z]+", (text or "").lower()))
    if not cleaned:
        return False
    words = cleaned.split()
    if len(words) > 4:
        return False
    for phrase in DIRECTED_STOP_PHRASES:
        if cleaned == phrase or cleaned.endswith(f" {phrase}") or phrase in cleaned:
            return True
    return cleaned in GENERIC_STOP_WORDS or (len(words) <= 2 and words[-1] in GENERIC_STOP_WORDS)


_IMPERATIVE_BREAKTHROUGH_WORDS = {
    "open",
    "close",
    "launch",
    "start",
    "search",
    "find",
    "check",
    "mute",
    "unmute",
    "pause",
    "play",
    "next",
    "create",
    "delete",
    "move",
    "minimize",
    "maximize",
    "restore",
    "switch",
    "hide",
    "put",
    "bring",
    "make",
    "screenshot",
    "roast",
    "what",
    "how",
    "why",
    "who",
    "when",
    "where",
    "tell",
    "show",
}

_TRAILING_INCOMPLETE_WORDS = {
    "open",
    "close",
    "minimize",
    "maximize",
    "restore",
    "switch",
    "hide",
    "put",
    "make",
    "bring",
    "move",
    "create",
    "delete",
    "search",
    "find",
    "check",
    "scroll",
    "click",
    "about",
    "tab",
    "number",
    "and",
    "to",
    "the",
    "my",
    "this",
    "a",
    "in",
    "on",
    "for",
}


def is_tts_self_echo(candidate: str, active_tts_words: set[str] | None = None) -> bool:
    """Return True when heard words are mostly Rocket's own TTS speaker output bleeding back in."""
    if not active_tts_words:
        return False
    tokens = [t for t in re.findall(r"[a-z]+", (candidate or "").lower()) if t not in _NOISE_BLIP_WORDS]
    if not tokens:
        return True
    hits = sum(1 for t in tokens if t in active_tts_words)
    if any(t in _IMPERATIVE_BREAKTHROUGH_WORDS for t in tokens) and hits < len(tokens):
        return False
    return (hits / len(tokens)) > 0.50


_STT_PREFIX_SLIP_RE = re.compile(
    r"^(?:the|a|an|uh|um|oh)\s+(?=(?:open|close|launch|start|minimize|maximize|restore|switch|hide|put|bring|make|search|find|check|mute|unmute|pause|play|next|create|delete|move|rename|what|how|show|stop|rocket)\b)",
    re.IGNORECASE,
)
_STT_HOMOPHONE_PHRASES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:when|one|then)\s+(?:groom|comb|crump|crum)\b", re.I), "open chrome"),
    (re.compile(r"\bopen\s+(?:groom|comb|crump|from)\b", re.I), "open chrome"),
    (re.compile(r"\bopen\s+(?:your\s+do|you're\s+do|you\s+do|you'd\s+you|you\s+to|your\s+tube)\b", re.I), "open youtube"),
    (re.compile(r"\bopen\s+note\s*bad\b", re.I), "open notepad"),
    (re.compile(r"\bopen\s+down\s*load\b", re.I), "open downloads"),
    (re.compile(r"\b(?:many\s+mice|mini\s+mice|minnie\s+mice)\b", re.I), "minimize"),
    (re.compile(r"\b(?:max\s+i\s+mice|maxi\s+mice|maximus)\b", re.I), "maximize"),
    (re.compile(r"\b(close\s+(?:this|the|last|the\s+last|current|active)\s+)(?:tap|dab|cab)\b", re.I), r"\1tab"),
    (re.compile(r"\b(close\s+all\s+)(?:taps|dabs|cabs)\b", re.I), r"\1tabs"),
    (re.compile(r"\b((?:next|previous|new|closed|reopen\s+(?:the\s+)?closed|refresh\s+(?:this|the)|reload\s+(?:this|the))\s+)(?:tap|dab|cab)\b", re.I), r"\1tab"),
    (re.compile(r"\bclose\s+(?:groom|comb|crump|crum)\b", re.I), "close chrome"),
)


def extract_vosk_confidence(res: dict) -> float:
    """Return average word confidence (0.0 - 1.0) when Vosk SetWords(True) results are present."""
    words = res.get("result")
    if not isinstance(words, list) or not words:
        return 1.0
    confs = [float(w.get("conf", 1.0)) for w in words if isinstance(w, dict)]
    return (sum(confs) / len(confs)) if confs else 1.0


def clean_transcript_artifacts(text: str) -> str:
    """Strip common Vosk pre-speech filler prefixes ('the open...') and clear homophone slips."""
    s = " ".join((text or "").strip().split())
    if not s:
        return ""
    s = _STT_PREFIX_SLIP_RE.sub("", s).strip()
    for pat, repl in _STT_HOMOPHONE_PHRASES:
        s = pat.sub(repl, s)
    return " ".join(s.split())


def matches_barge_in(candidate: str, active_tts_words: set[str] | None = None) -> str | None:
    """Return matched stop command when candidate speech should interrupt active AI/TTS."""
    cleaned = " ".join(re.findall(r"[a-z]+", (candidate or "").lower()))
    if not cleaned:
        return None
    for phrase in DIRECTED_STOP_PHRASES:
        if phrase in cleaned:
            return phrase
    tts_words = active_tts_words or set()
    for word in GENERIC_STOP_WORDS:
        if word in cleaned.split():
            if not tts_words or word not in tts_words:
                return word
    return None


def download_vosk_model(
    models_dir: Path,
    model_name: str,
    model_url: str,
    progress_cb: Callable[[int, str], None] | None = None,
) -> Path:
    """Download and extract a Vosk speech model into the local models directory."""
    models_dir.mkdir(parents=True, exist_ok=True)
    target_dir = models_dir / model_name
    if target_dir.exists() and (target_dir / "am").exists():
        if progress_cb:
            progress_cb(100, "Model already installed.")
        return target_dir

    zip_path = models_dir / f"{model_name}.zip"
    if progress_cb:
        progress_cb(2, "Connecting to Vosk model server...")

    with httpx.stream("GET", model_url, timeout=120.0, follow_redirects=True) as resp:
        resp.raise_for_status()
        total = int(resp.headers.get("content-length", 0) or 0)
        downloaded = 0
        with zip_path.open("wb") as f:
            for chunk in resp.iter_bytes(chunk_size=65536):
                f.write(chunk)
                downloaded += len(chunk)
                if progress_cb and total > 0:
                    pct = min(88, int((downloaded / total) * 85) + 3)
                    mb_done = downloaded / (1024 * 1024)
                    mb_tot = total / (1024 * 1024)
                    progress_cb(pct, f"Downloading speech model: {mb_done:.1f} / {mb_tot:.1f} MB")

    if progress_cb:
        progress_cb(90, "Extracting speech model...")

    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(models_dir)
    zip_path.unlink(missing_ok=True)

    if not target_dir.exists():
        for child in models_dir.iterdir():
            if child.is_dir() and child.name == model_name and (child / "am").exists():
                target_dir = child
                break

    if not (target_dir / "am").exists():
        raise RuntimeError(f"Downloaded Vosk archive did not contain the expected model: {model_name}")

    if progress_cb:
        progress_cb(100, "Vosk speech model ready.")
    return target_dir


def download_vosk_small_model(
    models_dir: Path,
    progress_cb: Callable[[int, str], None] | None = None,
) -> Path:
    """Download and extract the lightweight ~40MB Vosk English model."""
    return download_vosk_model(models_dir, VOSK_SMALL_EN_NAME, VOSK_SMALL_EN_URL, progress_cb)


def download_vosk_accurate_english_model(
    models_dir: Path,
    progress_cb: Callable[[int, str], None] | None = None,
) -> Path:
    """Download and extract Vosk's more accurate 128MB US English model."""
    return download_vosk_model(models_dir, VOSK_ACCURATE_EN_NAME, VOSK_ACCURATE_EN_URL, progress_cb)




def _pcm16_rms_raw(data: bytes) -> float:
    """Return raw int16 RMS amplitude (0.0 - 32768.0)."""
    count = len(data) // 2
    if count <= 0:
        return 0.0
    try:
        return float(audioop.rms(data, 2))
    except Exception:
        samples = struct.unpack(f"<{count}h", data)
        return (sum(s * s for s in samples) / count) ** 0.5


def _pcm16_rms(data: bytes) -> float:
    """Compute normalized RMS amplitude (0.0 - 1.0) for UI waveform visualization."""
    return min(1.0, _pcm16_rms_raw(data) / 5200.0)


def _apply_soft_gain(pcm_16k: bytes, target_rms: float = 3200.0, max_gain: float = 4.0) -> bytes:
    """Boost overly quiet laptop mic audio gently without clipping peaks."""
    rms = _pcm16_rms_raw(pcm_16k)
    if rms < 40.0:
        return pcm_16k
    peak = audioop.max(pcm_16k, 2)
    if peak <= 0:
        return pcm_16k
    desired_gain = min(max_gain, max(1.0, target_rms / rms))
    safe_headroom_gain = 28000.0 / float(peak)
    gain = min(desired_gain, safe_headroom_gain)
    if gain <= 1.05:
        return pcm_16k
    return audioop.mul(pcm_16k, 2, gain)


def _remove_dc_offset(pcm_data: bytes) -> bytes:
    """Strip persistent hardware DC bias if significant so VAD and MFCCs stay accurate."""
    count = len(pcm_data) // 2
    if count <= 0:
        return pcm_data
    try:
        avg = audioop.avg(pcm_data, 2)
        if abs(avg) >= 35:
            return audioop.bias(pcm_data, 2, -avg)
    except Exception:
        pass
    return pcm_data


def _lowpass_prefilter_pcm16(pcm_data: bytes, sample_rate: int) -> bytes:
    """Apply lightweight 3-tap binomial low-pass filter before downsampling >24kHz audio to 16kHz."""
    if sample_rate <= 24000 or len(pcm_data) < 6:
        return pcm_data
    samples = array.array("h")
    samples.frombytes(pcm_data)
    n = len(samples)
    if n < 3:
        return pcm_data
    out = array.array("h", [samples[0]])
    append = out.append
    prev_s = samples[0]
    curr_s = samples[1]
    for idx in range(2, n):
        next_s = samples[idx]
        append((prev_s + (curr_s << 1) + next_s) >> 2)
        prev_s = curr_s
        curr_s = next_s
    append(samples[-1])
    return out.tobytes()


def _highpass_hum_filter_pcm16(
    pcm_data: bytes,
    prev_in: int = 0,
    prev_out: float = 0.0,
) -> tuple[bytes, int, float]:
    """Strip sub-100Hz fan/AC/breath rumble and DC bias cleanly before VAD & Kaldi."""
    if len(pcm_data) < 2:
        return pcm_data, prev_in, prev_out
    samples = array.array("h")
    samples.frombytes(pcm_data)
    out = array.array("h")
    append = out.append
    x_prev = prev_in
    y_prev = prev_out
    for x in samples:
        y = 0.955 * (y_prev + x - x_prev)
        x_prev = x
        y_prev = y
        if y > 32767.0:
            append(32767)
        elif y < -32768.0:
            append(-32768)
        else:
            append(int(y))
    return out.tobytes(), x_prev, y_prev


class _SmoothAGC:
    """Slow-tracking automatic gain control preventing frame-to-frame noise pumping."""

    def __init__(self, target_rms: float = 2800.0, initial_gain: float = 1.2, max_gain: float = 2.5) -> None:
        self.target_rms = target_rms
        self.gain = initial_gain
        self.max_gain = max_gain

    def process(self, pcm_16k: bytes, voiced: bool) -> bytes:
        rms = _pcm16_rms_raw(pcm_16k)
        peak = audioop.max(pcm_16k, 2) if len(pcm_16k) >= 2 else 0
        if peak <= 0:
            return pcm_16k
        if voiced and rms >= 80.0:
            desired = min(self.max_gain, max(1.0, self.target_rms / rms))
            alpha = 0.14 if desired < self.gain else 0.08
            self.gain = self.gain * (1.0 - alpha) + desired * alpha
        safe_headroom = 28000.0 / float(peak)
        effective_gain = min(self.gain, safe_headroom)
        if effective_gain <= 1.03:
            return pcm_16k
        return audioop.mul(pcm_16k, 2, effective_gain)


class SpeechToTextEngine:
    """Lazy-loaded local Vosk recognizer with anti-aliased capture, smooth AGC, pre-roll VAD, and barge-in."""

    def __init__(self, config: ConfigManager) -> None:
        self.config = config
        self._model = None
        self._model_path: Path | None = None
        self._listening = False
        self._paused = False
        self._barge_in = False
        self._barge_in_spoken_words: set[str] = set()
        self._resume_at: float = 0.0
        self._continuous = True
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()

    def is_model_available(self) -> bool:
        return self.config.get_vosk_model_dir() is not None

    def ensure_model_loaded(self):
        """Load the Vosk model lazily only when voice is actually used."""
        with self._lock:
            model_dir = self.config.get_vosk_model_dir()
            if model_dir is None:
                raise FileNotFoundError(
                    "Vosk English speech model not found. Open Settings > Voice && Speech to download the offline model."
                )
            if self._model is not None and self._model_path == model_dir:
                return self._model

            from vosk import Model, SetLogLevel

            SetLogLevel(-1)
            self._model = Model(str(model_dir))
            self._model_path = model_dir
            return self._model

    @property
    def is_listening(self) -> bool:
        return self._listening

    def set_paused(self, paused: bool) -> None:
        """Hard-pause mic processing and apply brief echo cooldown on resume."""
        if paused:
            self._paused = True
        else:
            self._resume_at = time.monotonic() + 0.30
            self._paused = False

    def set_barge_in(self, active: bool, spoken_text: str = "", suppress_cooldown: bool = False) -> None:
        """Switch between normal dictation and barge-in mode during AI/TTS without losing new speech."""
        was_active = self._barge_in
        self._barge_in_spoken_words = normalize_spoken_tokens(spoken_text) if active else set()
        self._barge_in = bool(active)
        if was_active and not active and not suppress_cooldown and self._barge_in_spoken_words:
            # Brief echo tail settle only when exiting active speaker output normally
            self._resume_at = max(self._resume_at, time.monotonic() + 0.15)

    def start_listening(
        self,
        on_partial: Callable[[str], None] | None = None,
        on_final: Callable[[str], None] | None = None,
        on_level: Callable[[float], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_stopped: Callable[[], None] | None = None,
        on_interrupt: Callable[[str], None] | None = None,
        on_barge_in_speech: Callable[[str], None] | None = None,
        on_unclear: Callable[[str], None] | None = None,
        continuous: bool = True,
    ) -> bool:
        if self._listening:
            return True

        self._continuous = continuous
        self._paused = False
        self._barge_in = False
        self._barge_in_spoken_words = set()
        self._resume_at = 0.0
        self._stop_event.clear()
        self._listening = True
        self._thread = threading.Thread(
            target=self._listen_worker,
            args=(on_partial, on_final, on_level, on_error, on_stopped, on_interrupt, on_barge_in_speech, on_unclear),
            name="RocketSTTWorker",
            daemon=True,
        )
        self._thread.start()
        return True

    def stop_listening(self) -> None:
        self._stop_event.set()

    def _open_native_stream(self, sd, device_idx: int | None, callback):
        """Prefer crisp 16kHz OS-resampled capture when supported; fall back to native rate."""
        try:
            target_idx = device_idx if device_idx is not None else sd.default.device[0]
            dev_info = sd.query_devices(target_idx) if target_idx is not None and target_idx >= 0 else None
        except Exception:
            target_idx = device_idx
            dev_info = None

        native_sr = int(dev_info.get("default_samplerate", 16000)) if dev_info else 16000
        if native_sr <= 0:
            native_sr = 16000
        max_ch = int(dev_info.get("max_input_channels", 1)) if dev_info else 1
        ch_candidates = [1, 2] if max_ch >= 2 else [1]

        # 1. Try 16kHz directly so Windows Audio Engine performs high-precision sinc resampling
        for ch in ch_candidates:
            try:
                sd.check_input_settings(device=target_idx, samplerate=16000, channels=ch, dtype="int16")
                stream = sd.RawInputStream(
                    samplerate=16000,
                    blocksize=800,  # 50ms low-latency frames
                    device=device_idx,
                    dtype="int16",
                    channels=ch,
                    callback=callback,
                )
                return stream, 16000, ch
            except Exception:
                continue

        # 2. Fallback: native hardware rate (48kHz / 44.1kHz / 8kHz) with 50ms frames
        for ch in ch_candidates:
            try:
                block = max(200, int(native_sr * 0.05))
                stream = sd.RawInputStream(
                    samplerate=native_sr,
                    blocksize=block,
                    device=device_idx,
                    dtype="int16",
                    channels=ch,
                    callback=callback,
                )
                return stream, native_sr, ch
            except Exception:
                continue

        stream = sd.RawInputStream(
            samplerate=16000,
            blocksize=800,
            device=device_idx,
            dtype="int16",
            channels=1,
            callback=callback,
        )
        return stream, 16000, 1

    def _listen_worker(
        self,
        on_partial: Callable[[str], None] | None,
        on_final: Callable[[str], None] | None,
        on_level: Callable[[float], None] | None,
        on_error: Callable[[str], None] | None,
        on_stopped: Callable[[], None] | None,
        on_interrupt: Callable[[str], None] | None,
        on_barge_in_speech: Callable[[str], None] | None,
        on_unclear: Callable[[str], None] | None,
    ) -> None:
        audio_q: queue.Queue[bytes] = queue.Queue()
        try:
            import sounddevice as sd
            from vosk import KaldiRecognizer

            model = self.ensure_model_loaded()
            device_idx = self.config.settings.mic_device_index
            rec = KaldiRecognizer(model, 16000)
            try:
                rec.SetWords(True)
            except Exception:
                pass

            def _audio_cb(indata, frames, time_info, status):
                if not self._stop_event.is_set() and not self._paused:
                    audio_q.put(bytes(indata))

            stream, native_sr, channels = self._open_native_stream(sd, device_idx, _audio_cb)
            rate_state = None
            hp_prev_in = 0
            hp_prev_out = 0.0
            agc = _SmoothAGC()
            pre_roll: deque[bytes] = deque(maxlen=3)  # ~150ms pre-roll protects consonant onset without room breath
            noise_floor = 160.0
            voiced_frames = 0
            hangover_frames = 0
            active_utterance = False
            was_paused = False
            mid_utterance_barge_in = False
            last_partial = ""
            last_interrupt_at = 0.0
            last_barge_speech_at = 0.0
            silence_flush_chunk = b"\x00" * 1600  # 50ms @ 16kHz int16
            partial_stability: deque[str] = deque(maxlen=4)

            def _meaningful_tokens(phrase: str) -> list[str]:
                return [t for t in re.findall(r"[a-z]+", (phrase or "").lower()) if t not in _NOISE_BLIP_WORDS]

            with stream:
                while not self._stop_event.is_set():
                    if self._paused or (not self._barge_in and not mid_utterance_barge_in and time.monotonic() < self._resume_at):
                        if not was_paused:
                            rec.Reset()
                            pre_roll.clear()
                            partial_stability.clear()
                            hp_prev_in = 0
                            hp_prev_out = 0.0
                            last_partial = ""
                            voiced_frames = 0
                            hangover_frames = 0
                            active_utterance = False
                            mid_utterance_barge_in = False
                            if on_partial:
                                on_partial("")
                            was_paused = True
                        while not audio_q.empty():
                            try:
                                audio_q.get_nowait()
                            except queue.Empty:
                                break
                        if on_level:
                            on_level(0.0)
                        threading.Event().wait(0.05)
                        continue

                    was_paused = False
                    try:
                        raw_data = audio_q.get(timeout=0.12)
                    except queue.Empty:
                        continue

                    if channels == 2:
                        raw_data = audioop.tomono(raw_data, 2, 0.5, 0.5)

                    if native_sr != 16000:
                        filtered = _lowpass_prefilter_pcm16(raw_data, native_sr)
                        pcm_16k, rate_state = audioop.ratecv(filtered, 2, 1, native_sr, 16000, rate_state)
                    else:
                        pcm_16k = raw_data

                    pcm_16k, hp_prev_in, hp_prev_out = _highpass_hum_filter_pcm16(
                        pcm_16k, hp_prev_in, hp_prev_out
                    )
                    rms_raw = _pcm16_rms_raw(pcm_16k)

                    in_barge = self._barge_in
                    tts_words = self._barge_in_spoken_words if in_barge else set()
                    tts_active = bool(tts_words)

                    if on_level:
                        on_level(min(1.0, rms_raw / 5200.0))

                    # Higher gate during active speaker output so speaker rumble doesn't leak
                    if tts_active and not mid_utterance_barge_in:
                        gate_threshold = max(230.0, noise_floor * 2.2)
                    else:
                        gate_threshold = max(165.0, noise_floor * 2.05)

                    is_voiced = rms_raw >= gate_threshold
                    if not is_voiced and not tts_active:
                        noise_floor = max(85.0, min(550.0, noise_floor * 0.94 + rms_raw * 0.06))
                    elif is_voiced:
                        voiced_frames += 1
                        # Give extra pause room when user pauses mid-command (e.g. "open ... chrome")
                        last_word = last_partial.split()[-1] if last_partial else ""
                        hangover_frames = 22 if last_word in _TRAILING_INCOMPLETE_WORDS else 15

                    if not active_utterance:
                        if not is_voiced:
                            # Keep pre-roll unamplified so quiet room hum doesn't turn into phantom "the"
                            pre_roll.append(pcm_16k)
                            continue
                        # Flush 150ms pre-roll into recognizer so the initial consonant is never clipped
                        active_utterance = True
                        while pre_roll:
                            rec.AcceptWaveform(pre_roll.popleft())

                    processed = agc.process(pcm_16k, voiced=is_voiced)

                    if not is_voiced:
                        if hangover_frames > 0:
                            hangover_frames -= 1
                        elif last_partial:
                            rec.AcceptWaveform(silence_flush_chunk * 3)

                    if rec.AcceptWaveform(processed):
                        res = json.loads(rec.Result())
                        avg_conf = extract_vosk_confidence(res)
                        text = clean_transcript_artifacts(res.get("text", "").strip())
                        partial_stability.clear()
                        last_partial = ""
                        if on_partial:
                            on_partial("")

                        tokens = _meaningful_tokens(text)
                        was_mid = mid_utterance_barge_in
                        vf_count = voiced_frames
                        voiced_ok = vf_count >= 3 and len(text) >= 2
                        voiced_frames = 0
                        hangover_frames = 0
                        active_utterance = False
                        mid_utterance_barge_in = False
                        pre_roll.clear()

                        if not text or not voiced_ok or not tokens:
                            continue

                        # 1. Explicit stop command -> halt previous work & stay idle/listening
                        matched_stop = matches_barge_in(text, tts_words) if (in_barge or is_stop_command(text)) else None
                        if matched_stop and is_stop_command(text) and (in_barge or not self._continuous or on_interrupt):
                            now_t = time.monotonic()
                            if (now_t - last_interrupt_at) >= 0.45:
                                last_interrupt_at = now_t
                                if in_barge or is_stop_command(text):
                                    if on_interrupt:
                                        on_interrupt(matched_stop)
                                    continue

                        # 2. Drop pure speaker bleed during TTS if user didn't break through with new speech
                        if tts_active and not was_mid and is_tts_self_echo(text, tts_words):
                            continue

                        # 3. Confidence & single-word ambient gate: drop noise/stray words & ask to repeat when garbled
                        if avg_conf < 0.38:
                            continue
                        if len(tokens) == 1 and tokens[0] not in _SINGLE_WORD_VALID_COMMANDS and avg_conf < 0.78:
                            continue
                        if avg_conf < 0.56 and vf_count >= 4 and len(tokens) >= 2:
                            if on_unclear:
                                on_unclear(text)
                            continue

                        # 4. Full new utterance -> immediately cancels previous command & runs this one!
                        if on_final:
                            on_final(text)
                        if not self._continuous:
                            self._stop_event.set()
                            break
                    else:
                        part = clean_transcript_artifacts(json.loads(rec.PartialResult()).get("partial", "").strip())
                        part = " ".join(re.findall(r"[a-z]+(?:'[a-z]+)?", part.lower()))
                        if part:
                            partial_stability.append(part)
                            stable_counts = {}
                            for candidate in partial_stability:
                                stable_counts[candidate] = stable_counts.get(candidate, 0) + 1
                            most_common = max(stable_counts, key=stable_counts.get)
                            if stable_counts[most_common] >= 2:
                                part = most_common
                        if part != last_partial:
                            last_partial = part
                            if part:
                                now_t = time.monotonic()
                                # Instant stop on partial stop phrases while Rocket is busy/speaking
                                matched_stop = matches_barge_in(part, tts_words) if in_barge else None
                                if matched_stop and (now_t - last_interrupt_at) >= 0.45:
                                    last_interrupt_at = now_t
                                    mid_utterance_barge_in = False
                                    rec.Reset()
                                    partial_stability.clear()
                                    last_partial = ""
                                    voiced_frames = 0
                                    hangover_frames = 0
                                    active_utterance = False
                                    pre_roll.clear()
                                    if on_partial:
                                        on_partial("")
                                    if on_interrupt:
                                        on_interrupt(matched_stop)
                                    continue

                                # Detect fresh user speech starting mid-AI/TTS -> silence old command NOW, keep recording new one!
                                part_tokens = _meaningful_tokens(part)
                                if in_barge and not mid_utterance_barge_in and voiced_frames >= 2 and len(part_tokens) >= 2:
                                    if not (tts_active and is_tts_self_echo(part, tts_words)):
                                        if (now_t - last_barge_speech_at) >= 0.60:
                                            last_barge_speech_at = now_t
                                            mid_utterance_barge_in = True
                                            if on_barge_in_speech:
                                                on_barge_in_speech(part)

                            if on_partial and (not tts_active or mid_utterance_barge_in or not is_tts_self_echo(part, tts_words)):
                                on_partial(part)

                        if not is_voiced and hangover_frames <= 0:
                            # Cleanly finalize and Reset() so half-phrases never concatenate into the next command!
                            raw_final_dict = json.loads(rec.FinalResult())
                            final_conf = extract_vosk_confidence(raw_final_dict)
                            final_res = clean_transcript_artifacts(raw_final_dict.get("text", "").strip())
                            rec.Reset()
                            partial_stability.clear()
                            if on_partial:
                                on_partial("")
                            final_tokens = _meaningful_tokens(final_res)
                            if final_res and voiced_frames >= 3 and final_tokens and final_conf >= 0.46:
                                if len(final_tokens) == 1 and final_tokens[0] not in _SINGLE_WORD_VALID_COMMANDS and final_conf < 0.78:
                                    last_partial = ""
                                    voiced_frames = 0
                                    active_utterance = False
                                    mid_utterance_barge_in = False
                                    pre_roll.clear()
                                    continue
                                if not (tts_active and not mid_utterance_barge_in and is_tts_self_echo(final_res, tts_words)):
                                    if on_final:
                                        on_final(final_res)
                            last_partial = ""
                            voiced_frames = 0
                            active_utterance = False
                            mid_utterance_barge_in = False
                            pre_roll.clear()

                if last_partial and voiced_frames >= 3:
                    final_res = clean_transcript_artifacts(json.loads(rec.FinalResult()).get("text", "").strip())
                    if final_res and _meaningful_tokens(final_res) and on_final:
                        on_final(final_res)

        except Exception as exc:
            if on_error:
                on_error(str(exc))
        finally:
            self._listening = False
            self._paused = False
            self._barge_in = False
            if on_level:
                on_level(0.0)
            if on_stopped:
                on_stopped()
