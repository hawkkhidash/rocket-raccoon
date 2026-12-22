"""Unified tool registry, OpenAI function schemas, and safe execution dispatcher."""

from __future__ import annotations

import json
from typing import Any

from core.config import ConfigManager
from core.math_engine import MathBrain
from core.memory import MemoryStore
from core.specialised_brains import DataAnalysisBrain, ProgrammingBrain, ResearchEvaluator, ScienceBrain
from tools.app_control import AppController
from tools.browser_control import BrowserController
from tools.desktop_control import DesktopAutomationController
from tools.file_manager import FileManager
from tools.permissions import PermissionGuard
from tools.screen_capture import ScreenCaptureManager
from tools.screen_inspector import ScreenInspector
from tools.screenshot import ScreenshotTool
from tools.system_control import SystemController
from tools.web_search import WebSearchTool
from tools.window_control import WindowController


class ToolRegistry:
    """Central hub exposing all Rocket Raccoon Windows, File, App, Vision, and Web tools."""

    def __init__(self, config: ConfigManager, memory: MemoryStore) -> None:
        self.config = config
        self.memory = memory
        self.guard = PermissionGuard(config, memory)
        self.math_brain = MathBrain()
        self.science_brain = ScienceBrain()
        self.programming_brain = ProgrammingBrain()
        self.data_brain = DataAnalysisBrain()
        self.research_eval = ResearchEvaluator()
        self.apps = AppController(self.guard, memory)
        self.windows = WindowController(self.guard)
        self.browser = BrowserController(self.guard, self.windows, self.apps)
        self.system = SystemController(self.guard)
        self.files = FileManager(self.guard)
        self.screenshot = ScreenshotTool(self.guard, config.screenshots_dir)
        self.web = WebSearchTool(self.guard)
        self.screen_capture = ScreenCaptureManager()
        self.screen_inspector = ScreenInspector(self.windows, self.browser.cdp)
        self.desktop = DesktopAutomationController(
            self.guard,
            self.windows,
            self.browser,
            self.screen_capture,
            self.screen_inspector,
        )

    def get_openai_tools(self) -> list[dict[str, Any]]:
        """Return OpenAI-compatible function tool definitions."""
        return [
            {
                "type": "function",
                "function": {
                    "name": "open_app",
                    "description": "Launch an installed Windows application by name, alias, or full .exe path.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "app_name_or_path": {
                                "type": "string",
                                "description": "App name (e.g. 'Chrome', 'Spotify', 'Notepad') or full executable path.",
                            }
                        },
                        "required": ["app_name_or_path"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "close_app",
                    "description": (
                        "Terminate a running application process ONLY when user explicitly asks to kill/quit/terminate that app. "
                        "NEVER use close_app for minimize, maximize, restore, hide, or switching windows."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "app_name": {"type": "string", "description": "Application or process name."}
                        },
                        "required": ["app_name"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "minimize_window",
                    "description": "Minimize the active window or a named window WITHOUT closing it (use for 'minimize', 'put this window away').",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "target": {"type": "string", "description": "Optional window title/app name or 'this window'."}
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "maximize_window",
                    "description": "Maximize the active window or a named window WITHOUT closing it (use for 'maximize', 'full screen').",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "target": {"type": "string", "description": "Optional window title/app name or 'this window'."}
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "restore_window",
                    "description": "Restore a minimized or maximized window back to normal size (use for 'restore', 'bring <app> back').",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "target": {"type": "string", "description": "Optional window title/app name or 'this window'."}
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "switch_window",
                    "description": "Switch focus to another open desktop window or a specific open application window.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "target": {"type": "string", "description": "Window title/app name or 'other window'."}
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "hide_window",
                    "description": "Hide a window ONLY when user explicitly says 'hide <window>'. Never use for minimize.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "target": {"type": "string", "description": "Window title/app name or 'this window'."}
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "close_window",
                    "description": "Close an active or named window ONLY when user explicitly requests closing that window (never for minimize/maximize/restore).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "target": {"type": "string", "description": "Window title/app name or 'this window'."}
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "list_open_windows",
                    "description": "List currently open visible desktop windows.",
                    "parameters": {"type": "object", "properties": {}},
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "search_apps",
                    "description": "Search installed Windows applications on this PC.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "Partial app name to search for."}
                        },
                        "required": ["query"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "open_website",
                    "description": "Open a URL in the user's default web browser.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "url": {"type": "string", "description": "Website URL (http/https)."}
                        },
                        "required": ["url"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "browser_control",
                    "description": (
                        "Control browser tabs, scrolling, link clicking, and in-site search across Chrome/Edge/Firefox. "
                        "Actions: 'close_current_tab', 'close_specific_tab' (target=tab title/url/index), "
                        "'close_last_tab', 'close_all_tabs' (with confirmation), 'next_tab', 'previous_tab', "
                        "'reopen_closed_tab', 'open_new_tab', 'refresh_tab', 'go_back', 'go_forward', "
                        "'list_tabs', 'switch_to_tab' (target=name/number), 'scroll_page' (scroll_mode), "
                        "'stop_scrolling', 'search_in_active_site' (query inside active YouTube/Google/Amazon/Wikipedia tab), "
                        "'click_link' (ordinal/query/kind/new_tab/selected_only), or 'close_browser' ONLY when explicitly closing Chrome."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "action": {
                                "type": "string",
                                "enum": [
                                    "close_current_tab",
                                    "close_specific_tab",
                                    "close_last_tab",
                                    "close_all_tabs",
                                    "next_tab",
                                    "previous_tab",
                                    "reopen_closed_tab",
                                    "open_new_tab",
                                    "refresh_tab",
                                    "go_back",
                                    "go_forward",
                                    "list_tabs",
                                    "switch_to_tab",
                                    "scroll_page",
                                    "stop_scrolling",
                                    "search_in_active_site",
                                    "click_link",
                                    "close_browser",
                                ],
                                "description": "Browser tab, scrolling, search, or link action to perform.",
                            },
                            "target": {
                                "type": "string",
                                "description": "URL, query, or tab title/number depending on action.",
                            },
                            "scroll_mode": {
                                "type": "string",
                                "enum": [
                                    "down", "up", "slow_down", "slow_up", "little_down",
                                    "little_up", "bottom", "top", "half", "continuous_down", "continuous_up",
                                ],
                            },
                            "ordinal": {"type": "integer", "description": "1-based link index (1=first link, 2=second link)."},
                            "kind": {"type": "string", "enum": ["any", "link", "button", "video"]},
                            "new_tab": {"type": "boolean"},
                            "selected_only": {"type": "boolean"},
                            "browser": {
                                "type": "string",
                                "description": "Optional browser hint (e.g. 'chrome', 'edge', 'firefox', 'brave').",
                            },
                        },
                        "required": ["action"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_system_info",
                    "description": "Get Windows OS, CPU, RAM capacity, and system uptime details.",
                    "parameters": {"type": "object", "properties": {}},
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_resource_usage",
                    "description": "Check live CPU percentage, RAM usage, and top memory-using apps.",
                    "parameters": {"type": "object", "properties": {}},
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_battery_status",
                    "description": "Check laptop battery percentage and charging status.",
                    "parameters": {"type": "object", "properties": {}},
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_disk_space",
                    "description": "Check free and used storage space across disk drives.",
                    "parameters": {"type": "object", "properties": {}},
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "open_windows_settings",
                    "description": "Open Windows Settings (main, display, sound, wifi, bluetooth, update, storage, privacy, apps).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "page": {"type": "string", "description": "Settings page name."}
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "control_volume",
                    "description": "Control system audio volume: status, set (0-100), up, down, mute, unmute.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "action": {
                                "type": "string",
                                "enum": ["status", "set", "up", "down", "mute", "unmute"],
                            },
                            "level": {
                                "type": "integer",
                                "description": "Target volume 0-100 when action is 'set'.",
                            },
                        },
                        "required": ["action"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "control_media",
                    "description": "Control media playback (play_pause, next, previous, stop).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "action": {
                                "type": "string",
                                "enum": ["play_pause", "next", "previous", "stop"],
                            }
                        },
                        "required": ["action"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "open_path",
                    "description": (
                        "Open an allowed folder in Windows Explorer (e.g. Downloads, Desktop, Documents, Gaming) "
                        "or open a file with its default Windows app. Use this whenever the user says 'open <folder>' or 'open <file>'."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {
                                "type": "string",
                                "description": "Folder/file name or path (e.g. 'Downloads', 'Desktop/Gaming', 'report.pdf').",
                            }
                        },
                        "required": ["path"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "list_directory",
                    "description": "List file names inside a directory without opening Explorer (use open_path when asked to open a folder).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "directory": {"type": "string"},
                            "sort_by": {"type": "string", "enum": ["name", "size", "modified"]},
                        },
                        "required": ["directory"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "search_files",
                    "description": "Search for files or folders by name, extension, or document topic (e.g. latest PDF, biggest files).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "Search term or keyword."},
                            "directory": {"type": "string", "description": "Optional directory (e.g. Downloads, Desktop)."},
                            "extension": {"type": "string", "description": "Optional file extension like '.pdf' or '.png'."},
                            "sort_by": {"type": "string", "enum": ["modified", "size", "name"]},
                            "max_results": {"type": "integer"},
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "create_folder",
                    "description": "Create a new folder inside an allowed directory (e.g. 'Desktop/Gaming' or 'Documents/Rocket Projects').",
                    "parameters": {
                        "type": "object",
                        "properties": {"path": {"type": "string"}},
                        "required": ["path"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "create_text_file",
                    "description": "Create a text file inside an allowed directory (confirms before overwriting).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "content": {"type": "string"},
                        },
                        "required": ["path", "content"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "rename_file",
                    "description": "Rename an existing file or folder.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "new_name": {"type": "string"},
                        },
                        "required": ["path", "new_name"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "copy_file",
                    "description": "Copy a file or folder to a destination inside allowed directories.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "source": {"type": "string"},
                            "destination": {"type": "string"},
                        },
                        "required": ["source", "destination"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "move_file",
                    "description": "Move a single file or folder to a destination inside allowed directories.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "source": {"type": "string"},
                            "destination": {"type": "string"},
                        },
                        "required": ["source", "destination"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "delete_file",
                    "description": "Delete a file or folder (moves to Recycle Bin by default, or permanent=true with explicit confirmation).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "permanent": {"type": "boolean"},
                        },
                        "required": ["path"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "move_matching_files",
                    "description": "Bulk-move files matching an extension or filename pattern from source_dir to destination_dir (requests confirmation).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "source_dir": {"type": "string"},
                            "destination_dir": {"type": "string"},
                            "extension": {"type": "string"},
                            "name_contains": {"type": "string"},
                        },
                        "required": ["source_dir", "destination_dir"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "organize_directory",
                    "description": "Organize loose files in Downloads or Desktop into category subfolders. Use execute=false first to preview, then execute=true to apply with confirmation.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "directory": {"type": "string"},
                            "execute": {"type": "boolean"},
                        },
                        "required": ["directory"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "find_duplicates",
                    "description": "Scan a directory for duplicate files using file size and SHA-256 hash.",
                    "parameters": {
                        "type": "object",
                        "properties": {"directory": {"type": "string"}},
                        "required": ["directory"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "read_document",
                    "description": "Read text contents of a supported file (.txt, .md, .json, .csv, .py, .pdf, .docx).",
                    "parameters": {
                        "type": "object",
                        "properties": {"path": {"type": "string"}},
                        "required": ["path"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "capture_screenshot",
                    "description": "Take an authorized screenshot of the user's screen. Set analyze_with_vision=true when the user asked you to look at or inspect their screen.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "analyze_with_vision": {"type": "boolean"}
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "web_search",
                    "description": (
                        "Search Google for information and optionally open Google search in the browser "
                        "(ONLY open Google https://www.google.com/search?q=... — NEVER open DuckDuckGo)."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string"},
                            "open_in_browser": {"type": "boolean"},
                        },
                        "required": ["query"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "save_memory",
                    "description": "Save a non-sensitive user preference or useful fact to persistent SQLite memory (never store secrets or passwords).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "category": {"type": "string"},
                            "key": {"type": "string"},
                            "value": {"type": "string"},
                        },
                        "required": ["key", "value"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "desktop_click_element",
                    "description": (
                        "Click or toggle a visible desktop UI button, menu item, switch, checkbox, or link by its visible name/label. "
                        "Prioritizes Browser DOM and Windows UI Automation before coordinate click and verifies the screen changed."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "Visible label/name of the button, link, switch, or menu item."},
                            "control_type": {"type": "string", "description": "Optional control type hint: Button, CheckBox, MenuItem, TabItem, Hyperlink, Edit."},
                            "button": {"type": "string", "enum": ["left", "right", "middle"]},
                            "clicks": {"type": "integer", "description": "1 for single click, 2 for double click."},
                            "desired_state": {"type": "string", "enum": ["", "on", "off"], "description": "For toggles/switches (e.g. Dark Mode), set 'on' or 'off'."},
                        },
                        "required": ["query"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "desktop_click",
                    "description": "Move mouse to specific coordinates and click (left/right/double) with pre/post screen verification.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "x": {"type": "number"},
                            "y": {"type": "number"},
                            "button": {"type": "string", "enum": ["left", "right", "middle"]},
                            "clicks": {"type": "integer"},
                            "coord_space": {"type": "string", "enum": ["screen", "frame"], "description": "'screen' for UIA/OS screen coordinates, 'frame' for pixels in the shared image."},
                            "target_hint": {"type": "string", "description": "Short description of what is at (x, y)."},
                        },
                        "required": ["x", "y"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "desktop_move_mouse",
                    "description": "Move the mouse cursor to (x, y).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "x": {"type": "number"},
                            "y": {"type": "number"},
                            "coord_space": {"type": "string", "enum": ["screen", "frame"]},
                        },
                        "required": ["x", "y"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "desktop_type",
                    "description": "Type text into the currently focused desktop or browser input field.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "text": {"type": "string"},
                            "press_enter": {"type": "boolean"},
                            "clear_first": {"type": "boolean"},
                        },
                        "required": ["text"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "desktop_press_keys",
                    "description": "Press a key or keyboard shortcut (e.g. ['ctrl', 'a'], ['alt', 'tab'], ['enter'], ['esc']).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "keys": {"type": "array", "items": {"type": "string"}},
                        },
                        "required": ["keys"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "desktop_scroll",
                    "description": "Scroll inside any active desktop window (Explorer, Settings, games, or browser).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "direction": {"type": "string", "enum": ["down", "up", "left", "right"]},
                            "amount": {"type": "integer", "description": "Scroll wheel notches (1-12)."},
                            "x": {"type": "number"},
                            "y": {"type": "number"},
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "desktop_drag_drop",
                    "description": "Drag from (start_x, start_y) to (end_x, end_y) and drop.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "start_x": {"type": "number"},
                            "start_y": {"type": "number"},
                            "end_x": {"type": "number"},
                            "end_y": {"type": "number"},
                            "coord_space": {"type": "string", "enum": ["screen", "frame"]},
                        },
                        "required": ["start_x", "start_y", "end_x", "end_y"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "inspect_screen_now",
                    "description": "Refresh and inspect the current live screen context (active window, UI elements with coordinates, OCR text, browser DOM) when Rocket Vision is active.",
                    "parameters": {"type": "object", "properties": {}},
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "solve_science",
                    "description": "Solve deterministic Physics or Chemistry calculations (kinetic energy, Newton's law, Ohm's law, molar mass, pH) with SI units.",
                    "parameters": {
                        "type": "object",
                        "properties": {"query": {"type": "string"}},
                        "required": ["query"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "run_python_sandbox",
                    "description": "Execute pure Python code in an isolated, restricted sandbox (no filesystem/network/subprocess access) to test algorithms or compute results.",
                    "parameters": {
                        "type": "object",
                        "properties": {"code": {"type": "string"}},
                        "required": ["code"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "analyze_dataset",
                    "description": "Analyze a CSV or JSON dataset for summary statistics, missing values, correlations, trend slopes, outliers, and generate a bar chart.",
                    "parameters": {
                        "type": "object",
                        "properties": {"path": {"type": "string"}},
                        "required": ["path"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "solve_math",
                    "description": (
                        "Solve and verify any mathematical expression, equation, identity, factorisation, geometry, "
                        "statistics, matrix, trigonometry, or calculus problem using SymPy + NumPy."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "question": {"type": "string", "description": "The mathematical problem or expression to solve."},
                            "detail": {"type": "string", "enum": ["auto", "short", "detailed"]},
                        },
                        "required": ["question"],
                    },
                },
            },
        ]

    def execute_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Dispatch a validated tool call and return structured JSON-serializable output."""
        args = arguments or {}
        try:
            if name == "open_app":
                return self.apps.open_app(str(args.get("app_name_or_path", "")))
            if name == "close_app":
                return self.apps.close_app(str(args.get("app_name", "")))
            if name == "minimize_window":
                return self.windows.minimize_window(str(args.get("target", "")))
            if name == "maximize_window":
                return self.windows.maximize_window(str(args.get("target", "")))
            if name == "restore_window":
                return self.windows.restore_window(str(args.get("target", "")))
            if name == "switch_window":
                return self.windows.switch_window(str(args.get("target", "")))
            if name == "hide_window":
                return self.windows.hide_window(str(args.get("target", "")))
            if name == "close_window":
                return self.windows.close_window(str(args.get("target", "")))
            if name == "list_open_windows":
                return {"ok": True, "windows": self.windows.list_open_windows(include_self=False)}
            if name == "search_apps":
                return {"ok": True, "apps": self.apps.search_apps(str(args.get("query", "")))}
            if name == "open_website":
                return self.apps.open_website(str(args.get("url", "")))
            if name == "browser_control":
                act = str(args.get("action", "")).strip()
                tgt = str(args.get("target", "")).strip()
                brw = str(args.get("browser", "")).strip()
                if act == "close_current_tab":
                    return self.browser.close_current_tab(browser=brw)
                if act == "close_specific_tab":
                    return self.browser.close_specific_tab(target=tgt, browser=brw)
                if act == "close_last_tab":
                    return self.browser.close_last_tab(browser=brw)
                if act == "close_all_tabs":
                    return self.browser.close_all_tabs(browser=brw)
                if act == "next_tab":
                    return self.browser.next_tab(browser=brw)
                if act == "previous_tab":
                    return self.browser.previous_tab(browser=brw)
                if act == "reopen_closed_tab":
                    return self.browser.reopen_closed_tab(browser=brw)
                if act == "open_new_tab":
                    return self.browser.open_new_tab(url=tgt, browser=brw)
                if act == "refresh_tab":
                    return self.browser.refresh_tab(browser=brw)
                if act == "go_back":
                    return self.browser.go_back(browser=brw)
                if act == "go_forward":
                    return self.browser.go_forward(browser=brw)
                if act == "list_tabs":
                    return self.browser.list_tabs(browser=brw)
                if act == "switch_to_tab":
                    return self.browser.switch_to_tab(target=tgt, browser=brw)
                if act == "scroll_page":
                    return self.browser.scroll_page(mode=str(args.get("scroll_mode") or tgt or "down"), browser=brw)
                if act == "stop_scrolling":
                    return self.browser.stop_scrolling()
                if act == "search_in_active_site":
                    return self.browser.search_in_active_site(query=tgt, browser=brw)
                if act == "click_link":
                    ord_val = args.get("ordinal")
                    return self.browser.click_or_open_link(
                        ordinal=int(ord_val) if ord_val is not None else None,
                        query=tgt,
                        kind=str(args.get("kind", "any")),
                        new_tab=bool(args.get("new_tab", False)),
                        selected_only=bool(args.get("selected_only", False)),
                        browser=brw,
                    )
                if act == "close_browser":
                    return self.browser.close_browser(browser_name=brw or tgt or "chrome")
                return {"ok": False, "error": f"Unknown browser_control action '{act}'."}
            if name == "get_system_info":
                return self.system.get_system_info()
            if name == "get_resource_usage":
                return self.system.get_resource_usage()
            if name == "get_battery_status":
                return self.system.get_battery_status()
            if name == "get_disk_space":
                return self.system.get_disk_space()
            if name == "open_windows_settings":
                return self.system.open_windows_settings(str(args.get("page", "main")))
            if name == "control_volume":
                return self.system.control_volume(str(args.get("action", "status")), args.get("level"))
            if name == "control_media":
                return self.system.control_media(str(args.get("action", "play_pause")))
            if name == "open_path":
                return self.files.open_path(str(args.get("path", "")))
            if name == "list_directory":
                return self.files.list_directory(
                    str(args.get("directory", "")),
                    sort_by=str(args.get("sort_by", "name")),
                )
            if name == "search_files":
                return self.files.search_files(
                    query=str(args.get("query", "")),
                    directory=str(args.get("directory", "")),
                    extension=str(args.get("extension", "")),
                    sort_by=str(args.get("sort_by", "modified")),
                    max_results=int(args.get("max_results", 30)),
                )
            if name == "create_folder":
                return self.files.create_folder(str(args.get("path", "")))
            if name == "create_text_file":
                return self.files.create_text_file(
                    str(args.get("path", "")),
                    str(args.get("content", "")),
                )
            if name == "rename_file":
                return self.files.rename_file(
                    str(args.get("path", "")),
                    str(args.get("new_name", "")),
                )
            if name == "copy_file":
                return self.files.copy_file(
                    str(args.get("source", "")),
                    str(args.get("destination", "")),
                )
            if name == "move_file":
                return self.files.move_file(
                    str(args.get("source", "")),
                    str(args.get("destination", "")),
                )
            if name == "delete_file":
                return self.files.delete_file(
                    str(args.get("path", "")),
                    permanent=bool(args.get("permanent", False)),
                )
            if name == "move_matching_files":
                return self.files.move_matching_files(
                    str(args.get("source_dir", "")),
                    str(args.get("destination_dir", "")),
                    extension=str(args.get("extension", "")),
                    name_contains=str(args.get("name_contains", "")),
                )
            if name == "organize_directory":
                return self.files.organize_directory(
                    str(args.get("directory", "")),
                    execute=bool(args.get("execute", False)),
                )
            if name == "find_duplicates":
                return self.files.find_duplicates(str(args.get("directory", "")))
            if name == "read_document":
                return self.files.read_document(str(args.get("path", "")))
            if name == "capture_screenshot":
                res = self.screenshot.capture()
                if res.get("ok") and args.get("analyze_with_vision"):
                    res["analyze_with_vision"] = True
                return res
            if name == "web_search":
                return self.web.search(
                    str(args.get("query", "")),
                    open_in_browser=bool(args.get("open_in_browser", False)),
                )
            if name == "save_memory":
                key = str(args.get("key", "")).strip()
                val = str(args.get("value", "")).strip()
                cat = str(args.get("category", "preference")).strip()
                if not key or not val:
                    return {"ok": False, "error": "Both key and value are required."}
                mem_id = self.memory.upsert_memory(key=key, value=val, category=cat)
                self.guard.audit("save_memory", f"{cat}:{key}", "success")
                return {"ok": True, "memory_id": mem_id, "key": key, "value": val}
            if name == "desktop_click_element":
                return self.desktop.click_element(
                    query=str(args.get("query", "")),
                    control_type=str(args.get("control_type", "")),
                    button=str(args.get("button", "left")),
                    clicks=int(args.get("clicks", 1)),
                    desired_state=str(args.get("desired_state", "")),
                )
            if name == "desktop_click":
                return self.desktop.click_at(
                    x=float(args.get("x", 0)),
                    y=float(args.get("y", 0)),
                    button=str(args.get("button", "left")),
                    clicks=int(args.get("clicks", 1)),
                    coord_space=str(args.get("coord_space", "screen")),
                    target_hint=str(args.get("target_hint", "")),
                )
            if name == "desktop_move_mouse":
                return self.desktop.move_mouse(
                    x=float(args.get("x", 0)),
                    y=float(args.get("y", 0)),
                    coord_space=str(args.get("coord_space", "screen")),
                )
            if name == "desktop_type":
                return self.desktop.type_text(
                    text=str(args.get("text", "")),
                    press_enter=bool(args.get("press_enter", False)),
                    clear_first=bool(args.get("clear_first", False)),
                )
            if name == "desktop_press_keys":
                raw_keys = args.get("keys") or []
                return self.desktop.press_keys([str(k) for k in raw_keys])
            if name == "desktop_scroll":
                x_val = args.get("x")
                y_val = args.get("y")
                return self.desktop.scroll_screen(
                    direction=str(args.get("direction", "down")),
                    amount=int(args.get("amount", 4)),
                    x=float(x_val) if x_val is not None else None,
                    y=float(y_val) if y_val is not None else None,
                )
            if name == "desktop_drag_drop":
                return self.desktop.drag_and_drop(
                    start_x=float(args.get("start_x", 0)),
                    start_y=float(args.get("start_y", 0)),
                    end_x=float(args.get("end_x", 0)),
                    end_y=float(args.get("end_y", 0)),
                    coord_space=str(args.get("coord_space", "screen")),
                )
            if name == "inspect_screen_now":
                frame = self.desktop._latest_frame_provider() if self.desktop._latest_frame_provider else None
                if frame is None:
                    frame = self.screen_capture.grab_frame("monitor:1", quality="balanced", window_controller=self.windows)
                    snap = self.screen_inspector.build_snapshot(frame, run_ocr=True, redact=True)
                    frame.image.close()
                else:
                    snap = self.screen_inspector.build_snapshot(frame, run_ocr=True, redact=True)
                return {"ok": True, "screen_context": snap.format_for_llm()}
            if name == "solve_science":
                return self.science_brain.solve(str(args.get("query", "")))
            if name == "run_python_sandbox":
                return self.programming_brain.run_python_sandbox(str(args.get("code", "")))
            if name == "analyze_dataset":
                return self.data_brain.analyze_file(
                    str(args.get("path", "")),
                    chart_out_dir=self.config.screenshots_dir,
                )
            if name == "solve_math":
                q = str(args.get("question", ""))
                det = str(args.get("detail", "auto"))
                sol = self.math_brain.solve(q, detail=det)
                return {
                    "ok": sol.ok,
                    "topic": sol.topic,
                    "answer": sol.answer,
                    "steps": sol.steps,
                    "verified": sol.verified,
                    "verification_note": sol.verification_note,
                    "formatted": sol.format_response(detail=det, with_quip=False),
                    "error": sol.error,
                }
            return {"ok": False, "error": f"Unknown tool '{name}'."}
        except Exception as exc:
            self.guard.audit("tool_error", name, "error", str(exc))
            return {"ok": False, "error": f"Tool '{name}' encountered an error: {exc}"}

    def execute_tool_json(self, name: str, raw_arguments: str) -> tuple[dict[str, Any], str]:
        try:
            parsed = json.loads(raw_arguments) if raw_arguments else {}
        except json.JSONDecodeError as exc:
            err = {"ok": False, "error": f"Invalid tool arguments JSON: {exc}"}
            return err, json.dumps(err)
        result = self.execute_tool(name, parsed)
        return result, json.dumps(result, ensure_ascii=False)
