"""Cross-Platform Bridge — Clean separation between shared RIC intelligence and PC/Android execution."""

from __future__ import annotations

from abc import ABC, abstractmethod
import platform
from typing import Any


class PlatformAdapter(ABC):
    """Abstract platform capability contract for Windows PC and Android clients."""

    @abstractmethod
    def get_platform_name(self) -> str: ...

    @abstractmethod
    def supports_desktop_automation(self) -> bool: ...

    @abstractmethod
    def supports_android_accessibility(self) -> bool: ...

    @abstractmethod
    def execute_action(self, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]: ...


class WindowsPlatformAdapter(PlatformAdapter):
    """Windows desktop adapter delegating to Rocket's ToolRegistry."""

    def __init__(self, tool_registry: Any = None) -> None:
        self.tools = tool_registry

    def get_platform_name(self) -> str:
        return "windows"

    def supports_desktop_automation(self) -> bool:
        return True

    def supports_android_accessibility(self) -> bool:
        return False

    def execute_action(self, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if action.startswith("android_"):
            return {"ok": False, "error": "Android accessibility actions are not supported on Windows PC."}
        if self.tools is None:
            return {"ok": False, "error": "ToolRegistry is not attached."}
        return self.tools.execute_tool(action, params or {})


class AndroidPlatformAdapter(PlatformAdapter):
    """Android capability adapter for shared RIC core (gracefully rejects PC-only actions)."""

    def __init__(self, bridge_callback: Any = None) -> None:
        self._bridge = bridge_callback

    def get_platform_name(self) -> str:
        return "android"

    def supports_desktop_automation(self) -> bool:
        return False

    def supports_android_accessibility(self) -> bool:
        return True

    def execute_action(self, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if action.startswith(("desktop_", "window_", "close_app", "open_app")):
            return {"ok": False, "error": f"Windows PC action '{action}' is not supported on Android."}
        if self._bridge is not None:
            return self._bridge(action, params or {})
        return {"ok": False, "error": "Android accessibility bridge callback is not connected."}


def get_default_platform_adapter(tool_registry: Any = None) -> PlatformAdapter:
    sys_name = platform.system().lower()
    if "windows" in sys_name:
        return WindowsPlatformAdapter(tool_registry)
    return AndroidPlatformAdapter()
