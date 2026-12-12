"""Microphone device enumeration and availability checks."""

from __future__ import annotations

from typing import Any


def list_input_devices() -> list[dict[str, Any]]:
    """Return available audio input devices using sounddevice."""
    try:
        import sounddevice as sd

        devices = sd.query_devices()
        hostapis = sd.query_hostapis()
    except Exception:
        return []

    results: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for idx, dev in enumerate(devices):
        if int(dev.get("max_input_channels", 0)) <= 0:
            continue
        name = str(dev.get("name", f"Microphone {idx}")).strip()
        host_idx = int(dev.get("hostapi", 0))
        host_name = str(hostapis[host_idx].get("name", "")) if host_idx < len(hostapis) else ""
        # Keep MME / WASAPI cleanly without cluttering with duplicate WDM-KS virtual entries
        key = f"{name.lower()}::{host_name.lower()}"
        if key in seen_names:
            continue
        seen_names.add(key)
        results.append(
            {
                "index": idx,
                "name": name,
                "host_api": host_name,
                "label": f"{name} ({host_name})" if host_name else name,
                "default_samplerate": int(dev.get("default_samplerate", 16000)),
            }
        )
    return results


def get_default_input_device() -> dict[str, Any] | None:
    """Return the system default input device, or None if unavailable."""
    try:
        import sounddevice as sd

        default_in = sd.default.device[0]
        if default_in is None or default_in < 0:
            devices = list_input_devices()
            return devices[0] if devices else None
        dev = sd.query_devices(default_in)
        if int(dev.get("max_input_channels", 0)) <= 0:
            return None
        return {
            "index": int(default_in),
            "name": str(dev.get("name", "Default Microphone")),
            "default_samplerate": int(dev.get("default_samplerate", 16000)),
        }
    except Exception:
        return None
