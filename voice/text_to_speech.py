"""Lightweight Windows SAPI Text-to-Speech engine with non-blocking queue and instant interrupt."""

from __future__ import annotations

import queue
import re
import threading
import time
from typing import Any, Callable


# Windows SAPI SPVISEMES (0..21) mapped to (mouth_openness 0..1, vocal_energy 0..1)
_VISEME_MAP: dict[int, tuple[float, float]] = {
    0: (0.00, 0.05),   # silence
    1: (0.85, 0.92),   # ae, ax, ah
    2: (0.98, 1.00),   # aa
    3: (0.88, 0.95),   # ao
    4: (0.64, 0.80),   # ey, eh, uh
    5: (0.58, 0.78),   # er
    6: (0.52, 0.72),   # y, iy, ih, ix
    7: (0.62, 0.84),   # w, uw
    8: (0.72, 0.88),   # ow
    9: (0.90, 0.96),   # aw
    10: (0.78, 0.90),  # oy
    11: (0.84, 0.92),  # ay
    12: (0.34, 0.52),  # h
    13: (0.42, 0.65),  # r
    14: (0.46, 0.65),  # l
    15: (0.28, 0.58),  # s, z
    16: (0.38, 0.64),  # sh, ch, jh, zh
    17: (0.36, 0.56),  # th, dh
    18: (0.20, 0.48),  # f, v
    19: (0.38, 0.62),  # d, t, n
    20: (0.48, 0.68),  # k, g, ng
    21: (0.06, 0.42),  # p, b, m
}


def clean_text_for_speech(text: str) -> str:
    """Strip markdown symbols and URLs so TTS sounds natural."""
    s = re.sub(r"```[\s\S]*?```", " code snippet omitted. ", text)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", s)
    s = re.sub(r"https?://\S+", "link", s)
    s = re.sub(r"[*_#>]+", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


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
        self._on_speaking_changed: Callable[[bool], None] | None = None
        self._on_mouth_updated: Callable[[float, float], None] | None = None
        self._available = False
        self._voices_cache: list[dict[str, str]] = []
        self._ready_event = threading.Event()
        self._worker = threading.Thread(target=self._run_loop, name="RocketTTSWorker", daemon=True)
        self._worker.start()
        self._ready_event.wait(timeout=1.0)

    @property
    def is_available(self) -> bool:
        return self._available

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

    def list_voices(self) -> list[dict[str, str]]:
        return list(self._voices_cache)

    def configure(self, rate: int | None = None, volume: int | None = None, voice_id: str | None = None) -> None:
        if rate is not None:
            self._rate = max(-10, min(10, int(rate)))
        if volume is not None:
            self._volume = max(0, min(100, int(volume)))
        if voice_id is not None:
            self._voice_id = voice_id
        self._queue.put(("configure", None))

    def speak(self, text: str) -> None:
        cleaned = clean_text_for_speech(text)
        if not cleaned or not self._available:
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

    def _emit_mouth(self, openness: float, energy: float) -> None:
        if self._on_mouth_updated:
            try:
                self._on_mouth_updated(max(0.0, min(1.0, openness)), max(0.0, min(1.0, energy)))
            except Exception:
                pass

    def _emit_speaking(self, state: bool) -> None:
        if not state:
            self._current_spoken_text = ""
            self._emit_mouth(0.0, 0.0)
        if self._speaking != state:
            self._speaking = state
            if self._on_speaking_changed:
                try:
                    self._on_speaking_changed(state)
                except Exception:
                    pass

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
                    openness, energy = _VISEME_MAP.get(int(cur_viseme), (0.35, 0.6))
                    engine_ref._emit_mouth(openness, energy)

                def OnEndStream(self, stream_num, stream_pos):
                    engine_ref._emit_mouth(0.0, 0.0)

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

        if not self._available or voice is None:
            return

        SVSFlagsAsync = 1
        SVSFPurgeBeforeSpeak = 2

        try:
            while not self._stop_event.is_set():
                if event_sink is not None and pythoncom is not None:
                    try:
                        pythoncom.PumpWaitingMessages()
                    except Exception:
                        pass
                wait_timeout = 0.010 if self._speaking else 0.05
                try:
                    cmd, payload = self._queue.get(timeout=wait_timeout)
                except queue.Empty:
                    if event_sink is not None and pythoncom is not None:
                        try:
                            pythoncom.PumpWaitingMessages()
                        except Exception:
                            pass
                    # Poll SAPI RunningState (1 = done, 2 = speaking)
                    try:
                        if self._speaking and voice.Status.RunningState == 1:
                            self._emit_speaking(False)
                    except Exception:
                        self._emit_speaking(False)
                    continue

                if cmd == "quit":
                    try:
                        voice.Speak("", SVSFlagsAsync | SVSFPurgeBeforeSpeak)
                    except Exception:
                        pass
                    break

                if cmd == "stop":
                    try:
                        voice.Speak("", SVSFlagsAsync | SVSFPurgeBeforeSpeak)
                    except Exception:
                        pass
                    self._emit_speaking(False)
                    continue

                if cmd == "configure":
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
                        self._emit_speaking(True)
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
