"""Windows application discovery, launching, closing, and browser control."""

from __future__ import annotations

import os
import shutil
import subprocess
import urllib.parse
import webbrowser
import winreg
from difflib import get_close_matches
from pathlib import Path
from typing import Any

import psutil

from core.memory import MemoryStore
from tools.permissions import ConfirmationRequest, PermissionGuard

# Common Windows Store / URI scheme apps and popular friendly aliases
URI_APPS: dict[str, str] = {
    "settings": "ms-settings:",
    "windows settings": "ms-settings:",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "notepad": "notepad.exe",
    "paint": "mspaint.exe",
    "mspaint": "mspaint.exe",
    "task manager": "taskmgr.exe",
    "file explorer": "explorer.exe",
    "explorer": "explorer.exe",
    "snipping tool": "ms-screenclip:",
    "spotify": "spotify:",
    "microsoft store": "ms-windows-store:",
    "mail": "mailto:",
    "calendar": "outlookcal:",
    "clock": "ms-clock:",
    "camera": "microsoft.windows.camera:",
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
    "chatgpt": "https://chatgpt.com",
}

# Critical Windows processes that must never be terminated by Rocket
PROTECTED_PROCESSES = {
    "system",
    "idle",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "winlogon.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "dwm.exe",
    "explorer.exe",
    "fontdrvhost.exe",
    "memory compression",
}


class AppController:
    """Discovers, launches, and safely closes Windows applications."""

    def __init__(self, guard: PermissionGuard, memory: MemoryStore) -> None:
        self.guard = guard
        self.memory = memory
        self._app_cache: dict[str, str] | None = None

    def discover_installed_apps(self, force_refresh: bool = False) -> dict[str, str]:
        """Scan Start Menu shortcuts and Windows Registry App Paths (lightweight cached index)."""
        if self._app_cache is not None and not force_refresh:
            return self._app_cache

        apps: dict[str, str] = {}

        # 1. Start Menu shortcuts (.lnk)
        start_dirs = [
            Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData"))
            / "Microsoft"
            / "Windows"
            / "Start Menu"
            / "Programs",
            Path(os.environ.get("APPDATA", ""))
            / "Microsoft"
            / "Windows"
            / "Start Menu"
            / "Programs",
        ]
        for root in start_dirs:
            if not root.exists():
                continue
            for item in root.rglob("*.lnk"):
                name = item.stem.strip()
                lower = name.lower()
                if any(skip in lower for skip in ("uninstall", "readme", "help", "license")):
                    continue
                apps.setdefault(lower, str(item))

        # 2. Registry App Paths
        reg_paths = [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"),
        ]
        for hive, subkey in reg_paths:
            try:
                with winreg.OpenKey(hive, subkey) as key:
                    count = winreg.QueryInfoKey(key)[0]
                    for i in range(count):
                        try:
                            exe_name = winreg.EnumKey(key, i)
                            with winreg.OpenKey(key, exe_name) as app_key:
                                val, _ = winreg.QueryValueEx(app_key, "")
                                if val:
                                    cleaned = str(val).strip().strip('"')
                                    if Path(cleaned).exists():
                                        short = Path(exe_name).stem.lower()
                                        apps.setdefault(short, cleaned)
                        except OSError:
                            continue
            except OSError:
                continue

        # 3. User-saved aliases from SQLite
        for row in self.memory.list_app_aliases():
            apps[row["alias"].lower()] = row["target"]

        self._app_cache = apps
        return apps

    def search_apps(self, query: str, limit: int = 15) -> list[dict[str, str]]:
        """Search installed applications by substring or fuzzy match."""
        q = (query or "").strip().lower()
        apps = self.discover_installed_apps()
        results: list[dict[str, str]] = []

        for name, target in apps.items():
            if not q or q in name:
                results.append({"name": name, "target": target})
        if not results and q:
            for m in get_close_matches(q, list(apps.keys()), n=limit, cutoff=0.45):
                results.append({"name": m, "target": apps[m]})

        for alias, uri in URI_APPS.items():
            if not q or q in alias:
                if not any(r["name"] == alias for r in results):
                    results.append({"name": alias, "target": uri})

        results.sort(key=lambda r: r["name"])
        return results[:limit]

    def open_app(self, app_name_or_path: str) -> dict[str, Any]:
        """Launch an installed application by name, alias, or executable path."""
        query = (app_name_or_path or "").strip().strip('"')
        if not query:
            return {"ok": False, "error": "No application name or path was provided."}

        lower = query.lower()

        # 1. Explicit path to .exe or .lnk
        candidate_path = Path(query)
        if candidate_path.is_absolute() and candidate_path.exists():
            if candidate_path.suffix.lower() not in (".exe", ".lnk", ".appref-ms"):
                return {
                    "ok": False,
                    "error": f"Refusing to launch unsupported file type '{candidate_path.suffix}'.",
                }
            try:
                os.startfile(str(candidate_path))
                self.guard.audit("open_app", str(candidate_path), "success")
                return {"ok": True, "app": candidate_path.stem, "target": str(candidate_path)}
            except OSError as exc:
                self.guard.audit("open_app", str(candidate_path), "failed", str(exc))
                return {"ok": False, "error": f"Failed to launch '{query}': {exc}"}

        # 2. User-configured alias in memory
        saved_alias = self.memory.get_app_alias(lower)
        if saved_alias:
            return self._launch_target(query, saved_alias)

        # 3. Built-in common URI / system apps (note: check installed Start Menu first for desktop apps like Spotify)
        apps = self.discover_installed_apps()

        # Exact match in discovered apps
        if lower in apps:
            return self._launch_target(query, apps[lower])

        # Known URI / built-in Windows apps & popular sites (check BEFORE substring match so "google" opens Google, not "Google Chrome")
        if lower in URI_APPS:
            target = URI_APPS[lower]
            if target.startswith("https://"):
                return self.open_website(target)
            return self._launch_target(lower, target)

        # Substring match (prefer shortest clean match, e.g., "chrome" -> "google chrome")
        substring_matches = [k for k in apps if lower in k]
        if substring_matches:
            best = min(substring_matches, key=len)
            return self._launch_target(best, apps[best])

        # System PATH executable lookup
        which_hit = shutil.which(lower if lower.endswith(".exe") else f"{lower}.exe")
        if which_hit:
            return self._launch_target(lower, which_hit)

        # Fuzzy match across full names, individual app words (e.g. "chrome" in "google chrome"), and URI aliases
        word_index: dict[str, tuple[str, str]] = {}
        for k, v in apps.items():
            for w in k.split():
                if len(w) >= 3:
                    word_index.setdefault(w, (k, v))
        all_keys = list(apps.keys()) + list(URI_APPS.keys()) + list(word_index.keys())
        fuzzy = get_close_matches(lower, all_keys, n=3, cutoff=0.68)
        if fuzzy:
            hit = fuzzy[0]
            if hit in apps:
                return self._launch_target(hit, apps[hit])
            if hit in URI_APPS:
                target = URI_APPS[hit]
                return self.open_website(target) if target.startswith("https://") else self._launch_target(hit, target)
            app_k, app_v = word_index[hit]
            return self._launch_target(app_k, app_v)

        self.guard.audit("open_app", query, "not_found")
        return {
            "ok": False,
            "error": f"Could not find an installed application matching '{query}'.",
            "suggestions": [r["name"] for r in self.search_apps(query[:4], limit=5)],
        }

    def _launch_target(self, display_name: str, target: str) -> dict[str, Any]:
        try:
            if target.endswith(":") or (":" in target and not Path(target).drive):
                os.startfile(target)
            elif Path(target).exists():
                os.startfile(target)
            else:
                subprocess.Popen([target], shell=False)
            self.guard.audit("open_app", display_name, "success", target)
            return {"ok": True, "app": display_name, "target": target}
        except OSError as exc:
            self.guard.audit("open_app", display_name, "failed", str(exc))
            return {"ok": False, "error": f"Could not start '{display_name}' ({target}): {exc}"}

    def close_app(self, app_name: str) -> dict[str, Any]:
        """Safely close running processes matching app_name."""
        target = (app_name or "").strip().lower()
        if not target:
            return {"ok": False, "error": "Provide an application name to close."}

        # Strip optional .exe for comparison
        needle = target[:-4] if target.endswith(".exe") else target

        matched: list[psutil.Process] = []
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                pname = (proc.info["name"] or "").lower()
                stem = pname[:-4] if pname.endswith(".exe") else pname
                if pname in PROTECTED_PROCESSES:
                    continue
                if needle == stem or needle in stem:
                    matched.append(proc)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        if not matched:
            return {"ok": False, "error": f"No running user application found matching '{app_name}'."}

        summary_names = sorted({p.info["name"] for p in matched})
        req = ConfirmationRequest(
            action="close_app",
            title=f"Close {', '.join(summary_names)}",
            summary=f"Terminate {len(matched)} running process(es) matching '{app_name}'. Unsaved work in that app may be lost.",
            details=[f"PID {p.pid}: {p.info['name']}" for p in matched[:15]],
            risk_level="medium",
        )
        if not self.guard.request_confirmation(
            req, setting_flag=self.guard.config.settings.confirm_app_close
        ):
            return {"ok": False, "cancelled": True, "error": "User cancelled closing the application."}

        closed_pids: list[int] = []
        errors: list[str] = []
        for proc in matched:
            try:
                proc.terminate()
                closed_pids.append(proc.pid)
            except (psutil.NoSuchProcess, psutil.AccessDenied) as exc:
                errors.append(f"PID {proc.pid}: {exc}")

        if closed_pids:
            self.guard.audit("close_app", app_name, "success", f"Closed PIDs: {closed_pids}")
            return {
                "ok": True,
                "closed_count": len(closed_pids),
                "processes": summary_names,
                "errors": errors,
            }
        return {"ok": False, "error": "; ".join(errors) or "Unable to close target processes."}

    def open_website(self, url: str) -> dict[str, Any]:
        """Open an HTTP/HTTPS website safely in the default Windows browser."""
        raw = (url or "").strip()
        if not raw:
            return {"ok": False, "error": "URL cannot be empty."}
        if not raw.startswith(("http://", "https://")):
            raw = "https://" + raw
        parsed = urllib.parse.urlparse(raw)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return {"ok": False, "error": f"Invalid URL: '{url}'."}
        try:
            webbrowser.open(raw)
            self.guard.audit("open_website", raw, "success")
            return {"ok": True, "url": raw}
        except Exception as exc:
            self.guard.audit("open_website", raw, "failed", str(exc))
            return {"ok": False, "error": f"Could not open browser: {exc}"}
