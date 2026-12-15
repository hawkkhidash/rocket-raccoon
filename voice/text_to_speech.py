"""Lightweight Windows SAPI Text-to-Speech engine with non-blocking queue and instant interrupt."""

from __future__ import annotations

import queue
import re
import threading
import time
from typing import Any, Callable
from xml.sax.saxutils import escape as _xml_escape


# Windows SAPI SPVISEMES (0..21) -> (open_y, spread_x, teeth, pressed, vocal_energy)
_VISEME_MAP: dict[int, tuple[float, float, float, float, float]] = {
    0: (0.00, 0.00, 0.00, 0.00, 0.05),   # silence / neutral
    1: (0.76, 0.20, 0.45, 0.00, 0.88),   # ae, ax, ah (A)
    2: (0.94, 0.06, 0.35, 0.00, 1.00),   # aa (A wide)
    3: (0.82, -0.22, 0.20, 0.00, 0.92),  # ao (AW/O)
    4: (0.54, 0.36, 0.62, 0.00, 0.80),   # ey, eh, uh (E)
    5: (0.48, -0.10, 0.30, 0.00, 0.76),  # er
    6: (0.40, 0.48, 0.72, 0.00, 0.74),   # y, iy, ih, ix (E/I wide)
    7: (0.46, -0.45, 0.05, 0.00, 0.82),  # w, uw (U/OO rounded)
    8: (0.64, -0.36, 0.12, 0.00, 0.88),  # ow (O rounded)
    9: (0.86, -0.15, 0.25, 0.00, 0.94),  # aw
    10: (0.68, -0.25, 0.18, 0.00, 0.88), # oy
    11: (0.80, 0.18, 0.45, 0.00, 0.90),  # ay
    12: (0.34, 0.05, 0.25, 0.00, 0.52),  # h
    13: (0.38, -0.18, 0.20, 0.00, 0.64), # r
    14: (0.44, 0.12, 0.48, 0.00, 0.65),  # l
    15: (0.22, 0.30, 0.92, 0.00, 0.58),  # s, z (teeth visible)
    16: (0.32, -0.12, 0.78, 0.00, 0.64), # sh, ch, jh, zh
    17: (0.30, 0.18, 0.86, 0.00, 0.56),  # th, dh (teeth visible)
    18: (0.16, 0.20, 0.90, 0.20, 0.50),  # f, v (teeth on lower lip)
    19: (0.34, 0.14, 0.58, 0.00, 0.62),  # d, t, n
    20: (0.46, 0.08, 0.35, 0.00, 0.68),  # k, g, ng
    21: (0.00, -0.08, 0.00, 1.00, 0.42), # p, b, m (closed pressed lips)
}

_PHONEME_VISEME_VALUES: dict[str, tuple[float, float, float, float, float]] = {
    "REST": (0.00, 0.00, 0.00, 0.00, 0.05),
    "AA":   (0.92, 0.10, 0.35, 0.00, 0.96),
    "EE":   (0.44, 0.62, 0.78, 0.00, 0.80),
    "OO":   (0.56, -0.58, 0.08, 0.00, 0.84),
    "FF":   (0.18, 0.22, 0.95, 0.25, 0.56),
    "MBP":  (0.00, -0.08, 0.00, 1.00, 0.42),
    "TH":   (0.30, 0.20, 0.88, 0.00, 0.58),
    "L":    (0.38, 0.14, 0.52, 0.00, 0.66),
}


def build_phoneme_timeline(text: str) -> list[tuple[float, tuple[float, float, float, float, float]]]:
    """Build cumulative (t_sec, (open_y, spread_x, teeth, pressed, energy)) timeline for fallback sync."""
    s = (text or "").lower()
    out: list[tuple[float, tuple[float, float, float, float, float]]] = []
    t = 0.0
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        nxt = s[i + 1] if i + 1 < n else ""
        if ch in (" ", "\t", "\n"):
            dur, code = 0.04, "REST"
        elif ch in (",", ";", "—"):
            dur, code = 0.13, "REST"
        elif ch in (".", "!", "?"):
            dur, code = 0.22, "REST"
        elif ch == "t" and nxt == "h":
            dur, code = 0.075, "TH"
            i += 1
        elif ch in ("f", "v"):
            dur, code = 0.070, "FF"
        elif ch in ("m", "b", "p"):
            dur, code = 0.068, "MBP"
        elif ch == "l":
            dur, code = 0.065, "L"
        elif ch in ("o", "u", "w", "q"):
            dur, code = 0.082, "OO"
        elif ch in ("e", "i", "y"):
            dur, code = 0.078, "EE"
        elif ch == "a":
            dur, code = 0.088, "AA"
        elif ch.isalpha():
            dur, code = 0.055, ("EE" if ch in ("s", "z", "c") else "AA")
        else:
            i += 1
            continue
        out.append((t, _PHONEME_VISEME_VALUES[code]))
        t += dur
        i += 1
    out.append((t, _PHONEME_VISEME_VALUES["REST"]))
    return out


def classify_speech_emotion(text: str) -> str:
    """Classify Rocket's facial emotion from the spoken line for synchronized expressions."""
    low = (text or "").strip().lower()
    if not low:
        return "normal"
    if re.search(r"\b((?:ha){2,}h?|(?:he){2,}h?|bwahaha|lol|rofl)\b", low):
        return "laughing"
    if any(k in low for k in ("sigh", "*sigh*", "ugh", "great, another")):
        return "sigh"
    if any(k in low for k in ("whoa", "wait what", "what the", "no way")):
        return "surprised"
    if any(k in low for k in ("broken", "malfunction", "error", "failed", "not my fault", "annoyed", "crashed")):
        return "angry"
    if any(k in low for k in ("brilliant", "obviously", "genius", "fantastic", "seriously", "potatoes", "surviving five minutes")):
        return "sarcastic"
    if "?" in low and any(k in low for k in ("wait", "huh", "which", "confused", "mean")):
        return "confused"
    if "!" in low and any(k in low for k in ("boom", "nailed", "awesome", "easy", "done", "online", "love it")):
        return "excited"
    return "normal"


def clean_text_for_speech(text: str) -> str:
    """Strip markdown symbols and URLs so TTS sounds natural."""
    s = re.sub(r"```[\s\S]*?```", " code snippet omitted. ", text)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", s)
    s = re.sub(r"https?://\S+", "link", s)
    s = re.sub(r"[*_#>]+", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def build_expressive_sapi_xml(text: str) -> str:
    """Wrap speech in lightweight SAPI 5 XML prosody for natural pauses, emphasis, and varied rhythm."""
    cleaned = clean_text_for_speech(text)
    if not cleaned:
        return ""
    esc = _xml_escape(cleaned)
    # Natural dramatic pauses on em-dashes and ellipses
    esc = re.sub(r"\s*—\s*", '<silence msec="140"/> ', esc)
    esc = re.sub(r"\.{3,}", '<silence msec="180"/>', esc)
    # Emphasize ALL-CAPS punch words (2-12 chars like THAT, DONE, RAM, ZERO)
    esc = re.sub(r"\b([A-Z]{2,12})\b", r"<emph>\1</emph>", esc)

    # Emotional tone adjustment: excited/dramatic (!), sarcastic/questioning (?), or punchy normal
    pitch_shift = 0
    rate_shift = 0
    if "!" in cleaned and "?" in cleaned:
        pitch_shift = 2
        rate_shift = 1
    elif "!" in cleaned:
        pitch_shift = 1
        rate_shift = 1
    elif "?" in cleaned:
        pitch_shift = 2
        rate_shift = 0
    elif any(w in cleaned.lower() for w in ("fantastic", "brilliant", "obviously", "seriously", "genius")):
        pitch_shift = -1
        rate_shift = 0

    return f'<pitch absmiddle="{pitch_shift}"><rate absspeed="{rate_shift}">{esc}</rate></pitch>'


class TextToSpeechEngine:
    """Thread-safe Windows SAPI speech synthesizer."""

    def __init__(self) -> None:
        self._queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._stop_event = threading.Event()
        self._speaking = False
        self._current_spoken_text = ""
        self._speak_generation = 0
        self._rate = 1
        self._volume = 90
        self._voice_id = ""
        self._provider = "sapi"  # "sapi" | "elevenlabs"
        self._elevenlabs_api_key = ""
        self._elevenlabs_voice_id = "JBFqnCBsd6RMkjVDRZzb"
        self._elevenlabs_model_id = "eleven_multilingual_v2"
        self._on_speaking_changed: Callable[[bool], None] | None = None
        self._on_mouth_updated: Callable[[float, float], None] | None = None
        self._on_viseme_updated: Callable[[float, float, float, float, float], None] | None = None
        self._on_emotion_changed: Callable[[str], None] | None = None
        self._on_tts_error: Callable[[str], None] | None = None
        self._available = False
        self._voices_cache: list[dict[str, str]] = []
        self._received_sapi_viseme = False
        self._speech_started_at = 0.0
        self._fallback_timeline: list[tuple[float, tuple[float, float, float, float, float]]] = []
        self._fallback_idx = 0
        self._ready_event = threading.Event()
        self._worker = threading.Thread(target=self._run_loop, name="RocketTTSWorker", daemon=True)
        self._worker.start()
        self._ready_event.wait(timeout=1.0)

    @property
    def is_available(self) -> bool:
        return self._available or (self._provider == "elevenlabs" and bool(self._elevenlabs_api_key))

    @property
    def provider(self) -> str:
        return self._provider

    @property
    def is_speaking(self) -> bool:
        return self._speaking

    @property
    def current_spoken_text(self) -> str:
        return self._current_spoken_text if self._speaking else ""

    def set_speaking_callback(self, cb: Callable[[bool], None] | None) -> None:
        self._on_speaking_changed = cb

    def set_mouth_callback(self, cb: Callable[[float, float], None] | None) -> None:
        self._on_mouth_updated = cb

    def set_viseme_callback(self, cb: Callable[[float, float, float, float, float], None] | None) -> None:
        self._on_viseme_updated = cb

    def set_emotion_callback(self, cb: Callable[[str], None] | None) -> None:
        self._on_emotion_changed = cb

    def set_error_callback(self, cb: Callable[[str], None] | None) -> None:
        self._on_tts_error = cb

    def _emit_error(self, msg: str) -> None:
        if self._on_tts_error:
            try:
                self._on_tts_error(msg)
            except Exception:
                pass

    def _emit_emotion(self, emotion: str) -> None:
        if self._on_emotion_changed:
            try:
                self._on_emotion_changed(emotion)
            except Exception:
                pass

    def list_voices(self) -> list[dict[str, str]]:
        return list(self._voices_cache)

    def configure(
        self,
        rate: int | None = None,
        volume: int | None = None,
        voice_id: str | None = None,
        provider: str | None = None,
        elevenlabs_api_key: str | None = None,
        elevenlabs_voice_id: str | None = None,
        elevenlabs_model_id: str | None = None,
    ) -> None:
        if rate is not None:
            self._rate = max(-10, min(10, int(rate)))
        if volume is not None:
            self._volume = max(0, min(100, int(volume)))
        if voice_id is not None:
            self._voice_id = voice_id
        if provider is not None:
            self._provider = provider if provider in ("sapi", "elevenlabs") else "sapi"
        if elevenlabs_api_key is not None:
            self._elevenlabs_api_key = elevenlabs_api_key.strip()
        if elevenlabs_voice_id is not None:
            self._elevenlabs_voice_id = elevenlabs_voice_id.strip() or self._elevenlabs_voice_id
        if elevenlabs_model_id is not None:
            self._elevenlabs_model_id = elevenlabs_model_id.strip() or self._elevenlabs_model_id
        self._queue.put(("configure", None))

    def speak(self, text: str) -> None:
        cleaned = clean_text_for_speech(text)
        if not cleaned or not self.is_available:
            return
        # Replace any pending queued speech so responses stay snappy
        self.stop()
        self._speak_generation += 1
        gen = self._speak_generation
        self._current_spoken_text = cleaned
        self._queue.put(("speak", (gen, cleaned)))

    def stop(self) -> None:
        self._speak_generation += 1
        self._current_spoken_text = ""
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        self._queue.put(("stop", None))
        if self._speaking:
            self._emit_speaking(False)

    def shutdown(self) -> None:
        self._stop_event.set()
        self._queue.put(("quit", None))

    def _emit_mouth(
        self,
        open_y: float,
        energy: float,
        spread_x: float = 0.0,
        teeth: float = 0.0,
        pressed: float = 0.0,
    ) -> None:
        oy = max(0.0, min(1.0, open_y))
        en = max(0.0, min(1.0, energy))
        sx = max(-1.0, min(1.0, spread_x))
        th = max(0.0, min(1.0, teeth))
        pr = max(0.0, min(1.0, pressed))
        if self._on_viseme_updated:
            try:
                self._on_viseme_updated(oy, sx, th, pr, en)
            except Exception:
                pass
        if self._on_mouth_updated:
            try:
                self._on_mouth_updated(oy, en)
            except Exception:
                pass

    def _emit_speaking(self, state: bool) -> None:
        if not state:
            self._current_spoken_text = ""
            self._emit_mouth(0.0, 0.0, 0.0, 0.0, 0.0)
        if self._speaking != state:
            self._speaking = state
            if self._on_speaking_changed:
                try:
                    self._on_speaking_changed(state)
                except Exception:
                    pass

    def _speak_elevenlabs(self, gen: int, speech_text: str) -> bool:
        """Synthesize and play speech via ElevenLabs with RMS + phoneme lip-sync. Returns True if handled."""
        from voice.elevenlabs_tts import (
            play_mp3_blocking,
            play_pcm_blocking,
            synthesize_elevenlabs_audio,
        )

        if gen != self._speak_generation or not self._elevenlabs_api_key:
            return False

        res = synthesize_elevenlabs_audio(
            api_key=self._elevenlabs_api_key,
            voice_id=self._elevenlabs_voice_id,
            model_id=self._elevenlabs_model_id,
            text=speech_text,
            rate=self._rate,
        )
        # If free-tier account blocks a Library/Professional voice (HTTP 402), auto-fallback to Premade Callum
        if not res.get("ok") and "402" in str(res.get("error", "")) and self._elevenlabs_voice_id != "N2lVS1w4EtoT3dr4eOWO":
            self._emit_error(f"{res.get('error')} — playing Callum (Premade) instead.")
            res = synthesize_elevenlabs_audio(
                api_key=self._elevenlabs_api_key,
                voice_id="N2lVS1w4EtoT3dr4eOWO",
                model_id=self._elevenlabs_model_id,
                text=speech_text,
                rate=self._rate,
            )
        if not res.get("ok") or gen != self._speak_generation:
            if res.get("error"):
                self._emit_error(str(res["error"]))
            return False

        timeline = build_phoneme_timeline(speech_text)
        idx_box = [0]

        def _sync_mouth(elapsed_s: float, rms: float | None = None) -> None:
            while idx_box[0] + 1 < len(timeline) and timeline[idx_box[0] + 1][0] <= elapsed_s:
                idx_box[0] += 1
            oy, sx, th, pr, en = timeline[idx_box[0]][1] if timeline else (0.3, 0.0, 0.2, 0.0, 0.5)
            if rms is not None:
                oy = max(0.0, min(1.0, (oy * 0.45) + (rms * 0.85)))
                en = max(en, rms)
                if rms < 0.04:
                    oy *= 0.2
            self._emit_mouth(oy, en, sx, th, pr)

        self._emit_emotion(classify_speech_emotion(speech_text))
        self._emit_speaking(True)
        try:
            fmt = res.get("format")
            audio_bytes = res["audio"]
            if fmt == "pcm_22050":
                play_pcm_blocking(
                    audio_bytes,
                    sample_rate=int(res.get("sample_rate") or 22050),
                    volume=self._volume,
                    is_cancelled=lambda: gen != self._speak_generation or self._stop_event.is_set(),
                    on_chunk=lambda t_s, rms: _sync_mouth(t_s, rms),
                )
            else:
                play_mp3_blocking(
                    audio_bytes,
                    volume=self._volume,
                    is_cancelled=lambda: gen != self._speak_generation or self._stop_event.is_set(),
                    on_tick=lambda t_s: _sync_mouth(t_s, None),
                )
            return True
        except Exception:
            return False
        finally:
            self._emit_mouth(0.0, 0.0, 0.0, 0.0, 0.0)
            self._emit_emotion("neutral")
            self._emit_speaking(False)

    def _run_loop(self) -> None:
        pythoncom = None
        voice = None
        event_sink = None
        try:
            import pythoncom as _pythoncom
            import win32com.client

            pythoncom = _pythoncom
            pythoncom.CoInitialize()
            voice = win32com.client.Dispatch("SAPI.SpVoice")
            engine_ref = self

            class _SAPISink:
                def OnViseme(self, stream_num, stream_pos, duration, next_viseme, feature, cur_viseme):
                    engine_ref._received_sapi_viseme = True
                    oy, sx, th, pr, en = _VISEME_MAP.get(int(cur_viseme), (0.35, 0.05, 0.30, 0.0, 0.60))
                    engine_ref._emit_mouth(oy, en, sx, th, pr)

                def OnEndStream(self, stream_num, stream_pos):
                    engine_ref._fallback_timeline = []
                    engine_ref._emit_mouth(0.0, 0.0, 0.0, 0.0, 0.0)
                    engine_ref._emit_emotion("neutral")

            try:
                event_sink = win32com.client.WithEvents(voice, _SAPISink)
            except Exception:
                event_sink = None

            tokens = voice.GetVoices()
            voices: list[dict[str, str]] = []
            for i in range(tokens.Count):
                tok = tokens.Item(i)
                voices.append({"id": tok.Id, "name": tok.GetDescription()})
            self._voices_cache = voices
            self._available = True
        except Exception:
            self._available = False
        finally:
            self._ready_event.set()

        if not self._available and not self._elevenlabs_api_key:
            return

        SVSFlagsAsync = 1
        SVSFPurgeBeforeSpeak = 2
        SVSFIsXML = 8

        try:
            while not self._stop_event.is_set():
                if event_sink is not None and pythoncom is not None:
                    try:
                        pythoncom.PumpWaitingMessages()
                    except Exception:
                        pass
                wait_timeout = 0.008 if self._speaking else 0.045
                try:
                    cmd, payload = self._queue.get(timeout=wait_timeout)
                except queue.Empty:
                    if event_sink is not None and pythoncom is not None:
                        try:
                            pythoncom.PumpWaitingMessages()
                        except Exception:
                            pass
                    # Fallback phoneme timeline ONLY if SAPI OnViseme hasn't fired
                    if (
                        self._speaking
                        and voice is not None
                        and self._provider == "sapi"
                        and not self._received_sapi_viseme
                        and self._fallback_timeline
                        and (time.monotonic() - self._speech_started_at) >= 0.10
                    ):
                        elapsed_s = time.monotonic() - self._speech_started_at
                        while (
                            self._fallback_idx < len(self._fallback_timeline)
                            and self._fallback_timeline[self._fallback_idx][0] <= elapsed_s
                        ):
                            oy, sx, th, pr, en = self._fallback_timeline[self._fallback_idx][1]
                            self._emit_mouth(oy, en, sx, th, pr)
                            self._fallback_idx += 1

                    # Poll SAPI RunningState (1 = done, 2 = speaking)
                    if voice is not None and self._provider == "sapi":
                        try:
                            if self._speaking and voice.Status.RunningState == 1:
                                self._fallback_timeline = []
                                self._emit_mouth(0.0, 0.0, 0.0, 0.0, 0.0)
                                self._emit_emotion("neutral")
                                self._emit_speaking(False)
                        except Exception:
                            self._emit_speaking(False)
                    continue

                if cmd == "quit":
                    if voice is not None:
                        try:
                            voice.Speak("", SVSFlagsAsync | SVSFPurgeBeforeSpeak)
                        except Exception:
                            pass
                    break

                if cmd == "stop":
                    if voice is not None:
                        try:
                            voice.Speak("", SVSFlagsAsync | SVSFPurgeBeforeSpeak)
                        except Exception:
                            pass
                    self._emit_speaking(False)
                    continue

                if cmd == "configure":
                    if voice is not None:
                        try:
                            voice.Rate = self._rate
                            voice.Volume = self._volume
                            if self._voice_id:
                                tokens = voice.GetVoices()
                                for i in range(tokens.Count):
                                    tok = tokens.Item(i)
                                    if tok.Id == self._voice_id:
                                        voice.Voice = tok
                                        break
                        except Exception:
                            pass
                    continue

                if cmd == "speak":
                    gen, speech_text = payload
                    if gen != self._speak_generation:
                        continue
                    if self._provider == "elevenlabs" and self._elevenlabs_api_key:
                        if self._speak_elevenlabs(gen, str(speech_text)):
                            continue
                        if gen != self._speak_generation:
                            continue
                    if voice is None:
                        self._emit_speaking(False)
                        continue
                    try:
                        voice.Rate = self._rate
                        voice.Volume = self._volume
                        if self._voice_id:
                            tokens = voice.GetVoices()
                            for i in range(tokens.Count):
                                tok = tokens.Item(i)
                                if tok.Id == self._voice_id:
                                    voice.Voice = tok
                                    break
                        if gen != self._speak_generation:
                            continue
                        self._received_sapi_viseme = False
                        self._speech_started_at = time.monotonic()
                        self._fallback_timeline = build_phoneme_timeline(str(speech_text))
                        self._fallback_idx = 0
                        self._emit_emotion(classify_speech_emotion(str(speech_text)))
                        self._emit_speaking(True)
                        sapi_xml = build_expressive_sapi_xml(str(speech_text))
                        try:
                            if sapi_xml:
                                voice.Speak(sapi_xml, SVSFlagsAsync | SVSFPurgeBeforeSpeak | SVSFIsXML)
                            else:
                                voice.Speak(str(speech_text), SVSFlagsAsync | SVSFPurgeBeforeSpeak)
                        except Exception:
                            # Fallback to plain text if voice token rejects XML tags
                            voice.Speak(str(speech_text), SVSFlagsAsync | SVSFPurgeBeforeSpeak)
                        time.sleep(0.05)
                    except Exception:
                        self._emit_speaking(False)
        finally:
            if pythoncom is not None:
                try:
                    pythoncom.CoUninitialize()
                except Exception:
                    pass
