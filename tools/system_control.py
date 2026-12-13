"""Windows system monitoring, settings, volume, media playback, and safe allowlisted commands."""

from __future__ import annotations

import ctypes
import os
import platform
import socket
import subprocess
import time
from typing import Any

import psutil

from tools.permissions import ConfirmationRequest, PermissionGuard, SAFE_COMMAND_ALLOWLIST

# Virtual key codes for Windows media & volume keys
_VK_VOLUME_MUTE = 0xAD
_VK_VOLUME_DOWN = 0xAE
_VK_VOLUME_UP = 0xAF
_VK_MEDIA_NEXT_TRACK = 0xB0
_VK_MEDIA_PREV_TRACK = 0xB1
_VK_MEDIA_STOP = 0xB2
_VK_MEDIA_PLAY_PAUSE = 0xB3
_KEYEVENTF_KEYUP = 0x0002

SETTINGS_PAGES: dict[str, str] = {
    "main": "ms-settings:",
    "display": "ms-settings:display",
    "sound": "ms-settings:sound",
    "notifications": "ms-settings:notifications",
    "power": "ms-settings:powersleep",
    "battery": "ms-settings:batterysaver",
    "storage": "ms-settings:storagesense",
    "wifi": "ms-settings:network-wifi",
    "network": "ms-settings:network-status",
    "bluetooth": "ms-settings:bluetooth",
    "apps": "ms-settings:appsfeatures",
    "default apps": "ms-settings:defaultapps",
    "startup": "ms-settings:startupapps",
    "update": "ms-settings:windowsupdate",
    "windows update": "ms-settings:windowsupdate",
    "privacy": "ms-settings:privacy",
    "microphone": "ms-settings:privacy-microphone",
    "about": "ms-settings:about",
}


def _send_vk(vk_code: int) -> None:
    if os.name != "nt":
        return
    user32 = ctypes.windll.user32
    user32.keybd_event(vk_code, 0, 0, 0)
    user32.keybd_event(vk_code, 0, _KEYEVENTF_KEYUP, 0)


class SystemController:
    """Provides system diagnostics, disk/battery stats, volume, media, and Windows Settings."""

    def __init__(self, guard: PermissionGuard) -> None:
        self.guard = guard
        self._last_net_bytes: int | None = None
        self._last_net_ts: float = 0.0
        try:
            psutil.cpu_percent(interval=None)
        except Exception:
            pass

    def get_live_hud_telemetry(self) -> dict[str, Any]:
        """Fast, non-blocking OS telemetry snapshot for the Command Centre HUD panels."""
        try:
            cpu_pct = round(float(psutil.cpu_percent(interval=None)), 1)
        except Exception:
            cpu_pct = 0.0
        vm = psutil.virtual_memory()
        ram_pct = round(float(vm.percent), 1)
        ram_used_gb = round(vm.used / (1024**3), 1)
        ram_total_gb = round(vm.total / (1024**3), 1)

        # Primary OS drive storage percentage
        sys_drive = os.environ.get("SystemDrive", "C:") + "\\"
        storage_pct = 0.0
        storage_free_gb = 0.0
        storage_total_gb = 0.0
        try:
            du = psutil.disk_usage(sys_drive)
            storage_pct = round(float(du.percent), 1)
            storage_free_gb = round(du.free / (1024**3), 1)
            storage_total_gb = round(du.total / (1024**3), 1)
        except Exception:
            pass

        # Real network interface link & live bitrate utilization (relative to 25 MB/s = 100%)
        net_pct = 0.0
        net_kbps = 0.0
        net_online = False
        try:
            stats = psutil.net_if_stats()
            net_online = any(s.isup for name, s in stats.items() if "loopback" not in name.lower())
            io = psutil.net_io_counters()
            now = time.monotonic()
            total_bytes = int(io.bytes_sent + io.bytes_recv)
            if self._last_net_bytes is not None and (now - self._last_net_ts) > 0.05:
                delta_b = max(0, total_bytes - self._last_net_bytes)
                bps = delta_b / (now - self._last_net_ts)
                net_kbps = round(bps / 1024.0, 1)
                # Map active throughput logarithmically/proportionally so idle link reads baseline (~12% if up) and active traffic rises naturally
                if net_online:
                    net_pct = min(100.0, max(12.0 if net_kbps < 1.0 else 22.0, round(18.0 + (net_kbps / 120.0) * 14.0, 1)))
            elif net_online:
                net_pct = 15.0
            self._last_net_bytes = total_bytes
            self._last_net_ts = now
        except Exception:
            pass

        return {
            "ok": True,
            "cpu_percent": cpu_pct,
            "ram_percent": ram_pct,
            "ram_used_gb": ram_used_gb,
            "ram_total_gb": ram_total_gb,
            "storage_percent": storage_pct,
            "storage_free_gb": storage_free_gb,
            "storage_total_gb": storage_total_gb,
            "network_percent": net_pct,
            "network_kbps": net_kbps,
            "network_online": net_online,
            "hostname": socket.gethostname(),
        }

    def get_system_info(self) -> dict[str, Any]:
        vm = psutil.virtual_memory()
        boot_ts = psutil.boot_time()
        uptime_secs = max(0, int(time.time() - boot_ts))
        hours, rem = divmod(uptime_secs, 3600)
        minutes, _ = divmod(rem, 60)

        return {
            "ok": True,
            "os": f"{platform.system()} {platform.release()} ({platform.version()})",
            "hostname": platform.node(),
            "architecture": platform.machine(),
            "processor": platform.processor() or "Unknown CPU",
            "cpu_cores_physical": psutil.cpu_count(logical=False) or 0,
            "cpu_cores_logical": psutil.cpu_count(logical=True) or 0,
            "ram_total_gb": round(vm.total / (1024**3), 2),
            "ram_available_gb": round(vm.available / (1024**3), 2),
            "ram_used_percent": vm.percent,
            "uptime": f"{hours}h {minutes}m",
        }

    def get_resource_usage(self) -> dict[str, Any]:
        cpu_pct = psutil.cpu_percent(interval=0.25)
        vm = psutil.virtual_memory()
        top_procs: list[dict[str, Any]] = []
        for proc in psutil.process_iter(["pid", "name", "memory_info"]):
            try:
                mem_mb = round((proc.info["memory_info"].rss or 0) / (1024**2), 1)
                top_procs.append({"pid": proc.info["pid"], "name": proc.info["name"], "ram_mb": mem_mb})
            except (psutil.NoSuchProcess, psutil.AccessDenied, AttributeError):
                continue
        top_procs.sort(key=lambda p: p["ram_mb"], reverse=True)

        return {
            "ok": True,
            "cpu_percent": cpu_pct,
            "ram_percent": vm.percent,
            "ram_used_gb": round(vm.used / (1024**3), 2),
            "ram_total_gb": round(vm.total / (1024**3), 2),
            "top_memory_processes": top_procs[:6],
        }

    def get_battery_status(self) -> dict[str, Any]:
        batt = psutil.sensors_battery()
        if batt is None:
            return {
                "ok": True,
                "has_battery": False,
                "message": "No battery detected (desktop power or sensor unavailable).",
            }
        secs = batt.secsleft
        time_left = "Charging" if batt.power_plugged else (
            f"{secs // 3600}h {(secs % 3600) // 60}m" if secs and secs > 0 else "Calculating"
        )
        return {
            "ok": True,
            "has_battery": True,
            "percent": round(batt.percent, 1),
            "power_plugged": bool(batt.power_plugged),
            "time_remaining": time_left,
        }

    def get_disk_space(self) -> dict[str, Any]:
        drives: list[dict[str, Any]] = []
        for part in psutil.disk_partitions(all=False):
            if "cdrom" in part.opts.lower() or not part.fstype:
                continue
            try:
                usage = psutil.disk_usage(part.mountpoint)
                drives.append(
                    {
                        "drive": part.mountpoint,
                        "fstype": part.fstype,
                        "total_gb": round(usage.total / (1024**3), 2),
                        "used_gb": round(usage.used / (1024**3), 2),
                        "free_gb": round(usage.free / (1024**3), 2),
                        "used_percent": usage.percent,
                    }
                )
            except (PermissionError, OSError):
                continue
        return {"ok": True, "drives": drives}

    def open_windows_settings(self, page: str = "main") -> dict[str, Any]:
        key = (page or "main").strip().lower()
        uri = SETTINGS_PAGES.get(key)
        if not uri:
            for k, v in SETTINGS_PAGES.items():
                if key in k:
                    uri = v
                    break
        uri = uri or "ms-settings:"
        try:
            os.startfile(uri)
            self.guard.audit("open_settings", uri, "success")
            return {"ok": True, "uri": uri, "page": key}
        except OSError as exc:
            return {"ok": False, "error": f"Could not open Windows Settings ({uri}): {exc}"}

    def _get_pycaw_endpoint(self):
        try:
            import comtypes
            from ctypes import POINTER, cast
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

            comtypes.CoInitialize()
            devices = AudioUtilities.GetSpeakers()
            if hasattr(devices, "EndpointVolume"):
                return devices.EndpointVolume
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            return cast(interface, POINTER(IAudioEndpointVolume))
        except Exception:
            return None

    def control_volume(self, action: str, level: int | None = None) -> dict[str, Any]:
        """Control system audio volume: set (0-100), up, down, mute, unmute, status."""
        act = (action or "").strip().lower()
        endpoint = self._get_pycaw_endpoint()

        if endpoint is not None:
            try:
                if act == "status":
                    pct = round(endpoint.GetMasterVolumeLevelScalar() * 100)
                    muted = bool(endpoint.GetMute())
                    return {"ok": True, "volume_percent": pct, "muted": muted}
                if act == "mute":
                    endpoint.SetMute(1, None)
                    self.guard.audit("volume", "mute", "success")
                    return {"ok": True, "muted": True}
                if act == "unmute":
                    endpoint.SetMute(0, None)
                    self.guard.audit("volume", "unmute", "success")
                    return {"ok": True, "muted": False}
                if act == "set" and level is not None:
                    clamped = max(0, min(100, int(level)))
                    endpoint.SetMasterVolumeLevelScalar(clamped / 100.0, None)
                    if clamped > 0:
                        endpoint.SetMute(0, None)
                    self.guard.audit("volume", f"set:{clamped}%", "success")
                    return {"ok": True, "volume_percent": clamped, "muted": False}
                if act == "up":
                    cur = endpoint.GetMasterVolumeLevelScalar()
                    nxt = min(1.0, cur + 0.1)
                    endpoint.SetMasterVolumeLevelScalar(nxt, None)
                    return {"ok": True, "volume_percent": round(nxt * 100)}
                if act == "down":
                    cur = endpoint.GetMasterVolumeLevelScalar()
                    nxt = max(0.0, cur - 0.1)
                    endpoint.SetMasterVolumeLevelScalar(nxt, None)
                    return {"ok": True, "volume_percent": round(nxt * 100)}
            except Exception:
                pass

        # Fallback to Win32 media volume keys
        if act in ("mute", "unmute"):
            _send_vk(_VK_VOLUME_MUTE)
            return {"ok": True, "action": act, "note": "Toggled via Windows media key."}
        if act == "up":
            for _ in range(3):
                _send_vk(_VK_VOLUME_UP)
            return {"ok": True, "action": "up"}
        if act == "down":
            for _ in range(3):
                _send_vk(_VK_VOLUME_DOWN)
            return {"ok": True, "action": "down"}

        return {"ok": False, "error": f"Unsupported volume action '{action}' or audio endpoint unavailable."}

    def control_media(self, action: str) -> dict[str, Any]:
        """Control media playback using Windows virtual media keys."""
        act = (action or "").strip().lower()
        mapping = {
            "play": _VK_MEDIA_PLAY_PAUSE,
            "pause": _VK_MEDIA_PLAY_PAUSE,
            "play_pause": _VK_MEDIA_PLAY_PAUSE,
            "next": _VK_MEDIA_NEXT_TRACK,
            "previous": _VK_MEDIA_PREV_TRACK,
            "prev": _VK_MEDIA_PREV_TRACK,
            "stop": _VK_MEDIA_STOP,
        }
        vk = mapping.get(act)
        if vk is None:
            return {"ok": False, "error": f"Unknown media action '{action}'. Use play_pause, next, previous, or stop."}
        _send_vk(vk)
        self.guard.audit("media_control", act, "success")
        return {"ok": True, "action": act}

    def run_safe_command(self, command: str, args: list[str] | None = None) -> dict[str, Any]:
        """Execute strictly allowlisted read-only diagnostic commands without shell=True."""
        cmd = (command or "").strip().lower()
        if cmd not in SAFE_COMMAND_ALLOWLIST:
            self.guard.audit("safe_command", cmd, "blocked", "Not in allowlist")
            return {
                "ok": False,
                "error": f"Command '{cmd}' is not on the safe allowlist ({', '.join(sorted(SAFE_COMMAND_ALLOWLIST))}).",
            }
        clean_args: list[str] = []
        for a in args or []:
            if any(bad in a for bad in (";", "&", "|", ">", "<", "`", "$")):
                return {"ok": False, "error": "Unsafe characters detected in command arguments."}
            clean_args.append(a)

        req = ConfirmationRequest(
            action="safe_command",
            title=f"Run Diagnostic: {cmd}",
            summary=f"Run allowlisted Windows diagnostic command: {cmd} {' '.join(clean_args)}",
            details=[f"Command: {cmd}", f"Args: {clean_args}"],
            risk_level="low",
        )
        if not self.guard.request_confirmation(req, setting_flag=False):
            return {"ok": False, "cancelled": True, "error": "Command cancelled."}

        try:
            proc = subprocess.run(
                [cmd, *clean_args],
                capture_output=True,
                text=True,
                timeout=12,
                shell=False,
            )
            self.guard.audit("safe_command", cmd, "success")
            return {
                "ok": proc.returncode == 0,
                "returncode": proc.returncode,
                "stdout": proc.stdout[:4000],
                "stderr": proc.stderr[:1000],
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
