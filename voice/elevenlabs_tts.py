"""ElevenLabs Text-to-Speech API client and low-latency Windows audio playback with real-time RMS lip-sync."""

from __future__ import annotations

import array
import ctypes
import math
import os
import tempfile
import threading
import time
from typing import Any, Callable

import httpx

ELEVENLABS_BASE_URL = "https://api.elevenlabs.io/v1"

ELEVENLABS_MODELS: list[tuple[str, str]] = [
    ("eleven_multilingual_v2", "Eleven Multilingual v2 (Expressive)"),
    ("eleven_flash_v2_5", "Eleven Flash v2.5 (Ultra-Low Latency)"),
    ("eleven_turbo_v2_5", "Eleven Turbo v2.5 (Balanced)"),
    ("eleven_monolingual_v1", "Eleven English v1"),
]

ELEVENLABS_DEFAULT_VOICES: list[dict[str, str]] = [
    {"id": "N2lVS1w4EtoT3dr4eOWO", "name": "Callum - Husky Trickster (Premade)"},
    {"id": "IKne3meq5aSn9XLyUdCD", "name": "Charlie - Deep, Confident, Energetic (Premade)"},
    {"id": "SOYHLrjzK2X1ezoPC6cr", "name": "Harry - Fierce Warrior (Premade)"},
    {"id": "JBFqnCBsd6RMkjVDRZzb", "name": "George - Warm, Captivating Storyteller (Premade)"},
    {"id": "TX3LPaxmHKxFdv7VOQHJ", "name": "Liam - Energetic (Premade)"},
    {"id": "EXAVITQu4vr4xnSDxMaL", "name": "Sarah - Confident (Premade)"},
    {"id": "CwhRBWXzGAHq8TQ4Fs17", "name": "Roger - Casual (Premade)"},
]


def _extract_error_message(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        detail = data.get("detail")
        if isinstance(detail, dict):
            return str(detail.get("message") or detail.get("status") or resp.text[:160])
        if detail:
            return str(detail)[:160]
    except Exception:
        pass
    return (resp.text or f"HTTP {resp.status_code}")[:160]


def test_elevenlabs_connection(api_key: str, timeout: float = 10.0) -> dict[str, Any]:
    """Validate an ElevenLabs API key and retrieve available voices + models safely."""
    key = (api_key or "").strip()
    if not key:
        return {
            "ok": False,
            "error": "Please enter an ElevenLabs API key first.",
            "voices": list(ELEVENLABS_DEFAULT_VOICES),
            "models": list(ELEVENLABS_MODELS),
        }

    headers = {"xi-api-key": key, "Accept": "application/json"}
    try:
        with httpx.Client(timeout=timeout) as client:
            r = client.get(f"{ELEVENLABS_BASE_URL}/voices", headers=headers)
            if r.status_code == 401:
                return {
                    "ok": False,
                    "error": "Authentication failed (401): Invalid ElevenLabs API key.",
                    "voices": list(ELEVENLABS_DEFAULT_VOICES),
                    "models": list(ELEVENLABS_MODELS),
                }
            if r.status_code == 403:
                # Key may have TTS permission without voices_read; verify /models cleanly
                mr = client.get(f"{ELEVENLABS_BASE_URL}/models", headers=headers)
                if mr.status_code in (200, 403):
                    return {
                        "ok": r.status_code == 200 or mr.status_code == 200,
                        "message": "Connected to ElevenLabs (TTS key verified; using preset voices).",
                        "voices": list(ELEVENLABS_DEFAULT_VOICES),
                        "models": _parse_models_response(mr) if mr.status_code == 200 else list(ELEVENLABS_MODELS),
                    }
            if r.status_code != 200:
                return {
                    "ok": False,
                    "error": f"ElevenLabs returned HTTP {r.status_code}: {_extract_error_message(r)}",
                    "voices": list(ELEVENLABS_DEFAULT_VOICES),
                    "models": list(ELEVENLABS_MODELS),
                }

            payload = r.json()
            voices: list[dict[str, str]] = []
            for v in payload.get("voices") or []:
                vid = str(v.get("voice_id") or "").strip()
                vname = str(v.get("name") or "").strip()
                cat = str(v.get("category") or "").strip()
                if vid and vname:
                    if cat.lower() == "professional":
                        label = f"{vname} (Library/Paid API)"
                    elif cat:
                        label = f"{vname} ({cat.title()})"
                    else:
                        label = vname
                    voices.append({"id": vid, "name": label})

            models = list(ELEVENLABS_MODELS)
            try:
                mr = client.get(f"{ELEVENLABS_BASE_URL}/models", headers=headers)
                if mr.status_code == 200:
                    parsed = _parse_models_response(mr)
                    if parsed:
                        models = parsed
            except Exception:
                pass

            return {
                "ok": True,
                "message": f"Connected — {len(voices)} ElevenLabs voice(s) ready.",
                "voices": voices or list(ELEVENLABS_DEFAULT_VOICES),
                "models": models,
            }
    except httpx.TimeoutException:
        return {
            "ok": False,
            "error": "ElevenLabs connection timed out. Check internet access.",
            "voices": list(ELEVENLABS_DEFAULT_VOICES),
            "models": list(ELEVENLABS_MODELS),
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": f"Connection error: {exc}",
            "voices": list(ELEVENLABS_DEFAULT_VOICES),
            "models": list(ELEVENLABS_MODELS),
        }


def _parse_models_response(resp: httpx.Response) -> list[tuple[str, str]]:
    try:
        items = resp.json()
        out: list[tuple[str, str]] = []
        for m in items:
            if isinstance(m, dict) and m.get("can_do_text_to_speech"):
                mid = str(m.get("model_id") or "").strip()
                name = str(m.get("name") or mid).strip()
                if mid:
                    out.append((mid, name))
        return out or list(ELEVENLABS_MODELS)
    except Exception:
        return list(ELEVENLABS_MODELS)


def synthesize_elevenlabs_audio(
    api_key: str,
    voice_id: str,
    model_id: str,
    text: str,
    rate: int = 1,
    timeout: float = 20.0,
) -> dict[str, Any]:
    """Synthesize speech audio from ElevenLabs (prefers pcm_22050, falls back cleanly to mp3_44100_128)."""
    key = (api_key or "").strip()
    vid = (voice_id or "").strip() or ELEVENLABS_DEFAULT_VOICES[0]["id"]
    mid = (model_id or "").strip() or ELEVENLABS_MODELS[0][0]
    if not key:
        return {"ok": False, "error": "ElevenLabs API key is not configured."}
    if not text.strip():
        return {"ok": False, "error": "Nothing to speak."}

    # Map SAPI rate (-10..10) gently to ElevenLabs speed (0.75..1.20)
    speed = max(0.75, min(1.20, 1.0 + (float(rate) * 0.025)))
    url = f"{ELEVENLABS_BASE_URL}/text-to-speech/{vid}"
    headers = {"xi-api-key": key, "Content-Type": "application/json"}
    body: dict[str, Any] = {
        "text": text,
        "model_id": mid,
        "voice_settings": {
            "stability": 0.45,
            "similarity_boost": 0.78,
            "style": 0.35,
            "use_speaker_boost": True,
            "speed": round(speed, 2),
        },
    }

    try:
        with httpx.Client(timeout=timeout) as client:
            r = client.post(url, params={"output_format": "pcm_22050"}, headers={**headers, "Accept": "audio/pcm"}, json=body)
            if r.status_code == 200 and r.content:
                return {"ok": True, "format": "pcm_22050", "sample_rate": 22050, "audio": r.content}

            # Free-tier accounts often require mp3_44100_128 instead of PCM output
            if r.status_code in (400, 403):
                r2 = client.post(
                    url,
                    params={"output_format": "mp3_44100_128"},
                    headers={**headers, "Accept": "audio/mpeg"},
                    json=body,
                )
                if r2.status_code == 200 and r2.content:
                    return {"ok": True, "format": "mp3", "sample_rate": 44100, "audio": r2.content}
                return {"ok": False, "error": f"ElevenLabs HTTP {r2.status_code}: {_extract_error_message(r2)}"}

            return {"ok": False, "error": f"ElevenLabs HTTP {r.status_code}: {_extract_error_message(r)}"}
    except Exception as exc:
        return {"ok": False, "error": f"ElevenLabs request failed: {exc}"}


def _scale_pcm16_chunk(raw: bytes, gain: float) -> tuple[bytes, float]:
    """Scale 16-bit little-endian mono PCM samples by volume gain and return (scaled_bytes, norm_rms)."""
    n_samples = len(raw) // 2
    if n_samples <= 0:
        return raw, 0.0
    samples = array.array("h")
    samples.frombytes(raw[: n_samples * 2])
    sum_sq = 0.0
    for idx in range(n_samples):
        v = samples[idx]
        sum_sq += float(v) * float(v)
        if gain < 0.99:
            samples[idx] = max(-32768, min(32767, int(v * gain)))
    rms = math.sqrt(sum_sq / n_samples) / 32768.0
    norm_rms = min(1.0, rms * 3.8)
    return (samples.tobytes() if gain < 0.99 else raw[: n_samples * 2]), norm_rms


def play_pcm_blocking(
    pcm_bytes: bytes,
    sample_rate: int,
    volume: int,
    is_cancelled: Callable[[], bool],
    on_chunk: Callable[[float, float], None] | None = None,
) -> bool:
    """Stream raw 16-bit mono PCM audio via sounddevice with interrupt check & RMS lip-sync callbacks."""
    import sounddevice as sd

    gain = max(0.0, min(1.0, float(volume) / 100.0))
    chunk_samples = max(441, int(sample_rate * 0.04))  # 40ms chunks
    chunk_bytes = chunk_samples * 2
    started = time.monotonic()

    with sd.RawOutputStream(samplerate=sample_rate, channels=1, dtype="int16", blocksize=chunk_samples) as stream:
        offset = 0
        total = len(pcm_bytes)
        while offset < total:
            if is_cancelled():
                return False
            piece = pcm_bytes[offset : offset + chunk_bytes]
            offset += chunk_bytes
            scaled, norm_rms = _scale_pcm16_chunk(piece, gain)
            if on_chunk:
                on_chunk(time.monotonic() - started, norm_rms)
            if len(scaled) >= 2:
                stream.write(scaled)
    return not is_cancelled()


def play_mp3_blocking(
    mp3_bytes: bytes,
    volume: int,
    is_cancelled: Callable[[], bool],
    on_tick: Callable[[float], None] | None = None,
) -> bool:
    """Play MP3 bytes via Windows winmm MCI natively with zero external decoders & clean temp cleanup."""
    if os.name != "nt":
        return False

    winmm = ctypes.windll.winmm
    alias = f"rocket_el_{threading.get_ident()}"
    tmp = tempfile.NamedTemporaryFile(prefix="rocket_el_", suffix=".mp3", delete=False)
    tmp_path = tmp.name
    try:
        tmp.write(mp3_bytes)
        tmp.close()

        def _mci(cmd: str) -> str:
            buf = ctypes.create_unicode_buffer(256)
            winmm.mciSendStringW(cmd, buf, 255, 0)
            return buf.value

        _mci(f'open "{tmp_path}" type mpegvideo alias {alias}')
        vol_val = max(0, min(1000, int(volume) * 10))
        _mci(f"setaudio {alias} volume to {vol_val}")
        _mci(f"play {alias}")
        started = time.monotonic()
        while True:
            if is_cancelled():
                _mci(f"stop {alias}")
                return False
            mode = _mci(f"status {alias} mode").strip().lower()
            if mode != "playing":
                break
            if on_tick:
                on_tick(time.monotonic() - started)
            time.sleep(0.03)
        return not is_cancelled()
    finally:
        try:
            winmm.mciSendStringW(f"close {alias}", None, 0, 0)
        except Exception:
            pass
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
