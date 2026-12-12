"""Security, path validation, allowlists, and user confirmation guard."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from core.config import ConfigManager
from core.memory import MemoryStore


@dataclass
class ConfirmationRequest:
    """Describes a sensitive operation awaiting explicit user approval."""

    action: str
    title: str
    summary: str
    details: list[str]
    risk_level: str = "medium"  # low | medium | high


# Protected system & credential paths that must NEVER be read/modified/deleted by file tools
_BLOCKED_SYSTEM_ROOTS = [
    Path(os.environ.get("WINDIR", r"C:\Windows")),
    Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")),
    Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")),
    Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")),
]

_SENSITIVE_SUBPATHS = [
    ("appdata", "local", "google", "chrome", "user data"),
    ("appdata", "local", "microsoft", "edge", "user data"),
    ("appdata", "roaming", "mozilla", "firefox", "profiles"),
    ("appdata", "local", "brave", "brave-browser", "user data"),
    ("appdata", "local", "microsoft", "credentials"),
    ("appdata", "roaming", "microsoft", "credentials"),
    ("appdata", "roaming", "microsoft", "protect"),
    (".ssh",),
    (".gnupg",),
    (".aws",),
    (".azure",),
    (".kube",),
]

# Safe non-destructive command allowlist (if command runner is ever invoked)
SAFE_COMMAND_ALLOWLIST = {
    "ipconfig",
    "whoami",
    "hostname",
    "ver",
    "systeminfo",
    "tasklist",
    "ping",
}


class PermissionErrorBlocked(PermissionError):
    """Raised when an operation violates Rocket's security or path boundaries."""


class PermissionGuard:
    """Validates paths, blocks sensitive locations, logs actions, and asks confirmation."""

    def __init__(self, config: ConfigManager, memory: MemoryStore) -> None:
        self.config = config
        self.memory = memory
        self._confirm_callback: Callable[[ConfirmationRequest], bool] | None = None

    def set_confirm_callback(self, callback: Callable[[ConfirmationRequest], bool] | None) -> None:
        self._confirm_callback = callback

    def get_allowed_roots(self) -> list[Path]:
        roots: list[Path] = []
        for raw in self.config.settings.allowed_directories:
            try:
                p = Path(raw).expanduser().resolve()
                if p.exists():
                    roots.append(p)
            except Exception:
                continue
        return roots

    def resolve_user_path(self, raw_path: str) -> Path:
        """Resolve common shortcuts (Desktop, Downloads, etc.) and validate against boundaries."""
        cleaned = (raw_path or "").strip().strip('"').strip("'")
        if not cleaned:
            raise ValueError("Path cannot be empty.")

        # Support friendly folder names like "desktop", "downloads/file.txt"
        home = Path.home()
        lower = cleaned.lower().replace("\\", "/")
        aliases = {
            "desktop": home / "Desktop",
            "documents": home / "Documents",
            "downloads": home / "Downloads",
            "pictures": home / "Pictures",
            "videos": home / "Videos",
            "music": home / "Music",
            "home": home,
        }
        parts = lower.split("/", 1)
        if parts[0] in aliases:
            base = aliases[parts[0]]
            candidate = base / parts[1] if len(parts) > 1 and parts[1] else base
        else:
            candidate = Path(cleaned).expanduser()
            if not candidate.is_absolute():
                candidate = home / candidate

        resolved = candidate.resolve()
        self.validate_path_allowed(resolved)
        return resolved

    def is_sensitive_or_system_path(self, path: Path) -> bool:
        resolved = path.resolve()
        resolved_str = str(resolved).lower()

        for sys_root in _BLOCKED_SYSTEM_ROOTS:
            try:
                s_res = sys_root.resolve()
                if resolved == s_res or s_res in resolved.parents:
                    return True
            except Exception:
                pass

        if "$recycle.bin" in resolved_str or "system volume information" in resolved_str:
            return True

        parts_lower = tuple(p.lower() for p in resolved.parts)
        for sub in _SENSITIVE_SUBPATHS:
            n = len(sub)
            for idx in range(len(parts_lower) - n + 1):
                if parts_lower[idx : idx + n] == sub:
                    return True

        # Never expose Rocket's own encrypted secrets file
        if resolved == self.config.secrets_path.resolve():
            return True

        return False

    def validate_path_allowed(self, path: Path) -> None:
        resolved = path.resolve()
        if self.is_sensitive_or_system_path(resolved):
            self.memory.log_action("path_access", str(resolved), "blocked", "Protected system or credential path")
            raise PermissionErrorBlocked(
                f"Access blocked: '{resolved}' is a protected Windows system or credential location."
            )

        allowed_roots = self.get_allowed_roots()
        for root in allowed_roots:
            if resolved == root or root in resolved.parents:
                return

        self.memory.log_action("path_access", str(resolved), "blocked", "Outside allowed directories")
        allowed_str = ", ".join(str(r) for r in allowed_roots)
        raise PermissionErrorBlocked(
            f"Access blocked: '{resolved}' is outside your allowed directories ({allowed_str}). "
            "You can add directories in Settings > Permissions & Folders."
        )

    def request_confirmation(self, req: ConfirmationRequest, setting_flag: bool = True) -> bool:
        """Request explicit user confirmation; logs both approval and denial."""
        if not setting_flag:
            self.memory.log_action(req.action, req.title, "auto_approved", req.summary)
            return True

        if self._confirm_callback is None:
            self.memory.log_action(req.action, req.title, "denied_no_ui", req.summary)
            return False

        approved = bool(self._confirm_callback(req))
        status = "approved" if approved else "denied_by_user"
        self.memory.log_action(
            req.action,
            req.title,
            status,
            {"summary": req.summary, "details": req.details[:20]},
        )
        return approved

    def audit(self, action: str, target: str, status: str, details: str = "") -> None:
        self.memory.log_action(action, target, status, details)
