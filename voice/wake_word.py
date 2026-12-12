"""Lightweight configurable offline wake-word detector using constrained Vosk grammar."""

from __future__ import annotations

import json
import queue
import threading
import time
import warnings
from typing import Callable

with warnings.catch_warnings():
    warnings.simplefilter("ignore", DeprecationWarning)
    import audioop

from core.config import ConfigManager
from voice.speech_to_text import (
    SpeechToTextEngine,
    _SmoothAGC,
    _lowpass_prefilter_pcm16,
    _pcm16_rms_raw,
    _remove_dc_offset,
)


class WakeWordListener:
    """Low-overhead background wake-word listener ('Hey Rocket' by default)."""

    def __init__(self, config: ConfigManager, stt: SpeechToTextEngine) -> None:
        self.config = config
        self.stt = stt
        self._running = False
        self._paused = False
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def is_running(self) -> bool:
        return self._running

    def set_paused(self, paused: bool) -> None:
        """Pause mic capture temporarily while push-to-talk or TTS is active."""
        self._paused = paused

    def start(
        self,
        on_wake: Callable[[], None],
        on_status: Callable[[str], None] | None = None,
    ) -> bool:
        if self._running:
            return True
        if not self.stt.is_model_available():
            if on_status:
                on_status("Wake-word unavailable (Vosk model not installed)")
            return False

        self._stop_event.clear()
        self._running = True
        self._thread = threading.Thread(
            target=self._worker,
            args=(on_wake, on_status),
            name="RocketWakeWord",
            daemon=True,
        )
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop_event.set()
        self._running = False

    def _worker(
        self,
        on_wake: Callable[[], None],
        on_status: Callable[[str], None] | None,
    ) -> None:
        audio_q: queue.Queue[bytes] = queue.Queue()
        try:
            import sounddevice as sd
            from vosk import KaldiRecognizer

            model = self.stt.ensure_model_loaded()
            phrase = (self.config.settings.wake_word or "hey rocket").strip().lower()
            stop_grammar_words = [
                phrase,
                "rocket",
                "rocket stop",
                "hey rocket stop",
                "stop talking",
                "be quiet",
                "[unk]",
            ]
            grammar = json.dumps(list(dict.fromkeys(stop_grammar_words)))
            rec = KaldiRecognizer(model, 16000, grammar)
            device_idx = self.config.settings.mic_device_index

            def _cb(indata, frames, time_info, status):
                if not self._stop_event.is_set() and not self._paused:
                    audio_q.put(bytes(indata))

            stream, native_sr, channels = self.stt._open_native_stream(sd, device_idx, _cb)
            rate_state = None
            agc = _SmoothAGC()
            last_wake_at = 0.0

            with stream:
                if on_status:
                    on_status(f"Wake-word active ('{phrase}')")
                while not self._stop_event.is_set():
                    if self._paused:
                        rec.Reset()
                        while not audio_q.empty():
                            try:
                                audio_q.get_nowait()
                            except queue.Empty:
                                break
                        threading.Event().wait(0.12)
                        continue

                    try:
                        data = audio_q.get(timeout=0.18)
                    except queue.Empty:
                        continue

                    if channels == 2:
                        data = audioop.tomono(data, 2, 0.5, 0.5)
                    if native_sr != 16000:
                        filtered = _lowpass_prefilter_pcm16(data, native_sr)
                        data, rate_state = audioop.ratecv(filtered, 2, 1, native_sr, 16000, rate_state)

                    data = _remove_dc_offset(data)
                    rms_raw = _pcm16_rms_raw(data)
                    data = agc.process(data, voiced=(rms_raw >= 160.0))

                    candidate = ""
                    if rec.AcceptWaveform(data):
                        candidate = json.loads(rec.Result()).get("text", "").strip().lower()
                    else:
                        candidate = json.loads(rec.PartialResult()).get("partial", "").strip().lower()

                    now_t = time.monotonic()
                    if candidate and (now_t - last_wake_at) >= 1.2:
                        candidate_words = " ".join(candidate.split())
                    phrase_words = " ".join(phrase.split())
                    triggers = (phrase_words, "rocket stop", "stop talking", "be quiet")
                    if any(
                            candidate_words == trigger or candidate_words.endswith(" " + trigger)
                            for trigger in triggers
                        ):
                            last_wake_at = now_t
                            rec.Reset()
                            on_wake()
        except Exception as exc:
            if on_status:
                on_status(f"Wake-word error: {exc}")
        finally:
            self._running = False
