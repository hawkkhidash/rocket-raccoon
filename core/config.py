"""Configuration, path resolution, logging, and secure API-key storage for Rocket Raccoon."""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes
import json
import logging
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None


PROVIDER_PRESETS: dict[str, dict[str, Any]] = {
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "models": ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-4.1", "o4-mini"],
        "vision_models": ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-4.1"],
        "requires_key": True,
    },
    "openrouter": {
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "openai/gpt-4o-mini",
        "models": [
            "openai/gpt-4o-mini",
            "openai/gpt-4o",
            "anthropic/claude-3.5-sonnet",
            "google/gemini-2.0-flash-001",
            "meta-llama/llama-3.3-70b-instruct",
        ],
        "vision_models": [
            "openai/gpt-4o-mini",
            "openai/gpt-4o",
            "anthropic/claude-3.5-sonnet",
            "google/gemini-2.0-flash-001",
        ],
        "requires_key": True,
    },
    "gemini": {
        "label": "Google Gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "default_model": "gemini-2.5-flash",
        "models": [
            "gemini-2.5-flash",
            "gemini-2.5-pro",
            "gemini-2.5-flash-lite",
            "gemini-2.0-flash",
            "gemini-3.5-flash-lite",
            "gemini-3.8-flash",
        ],
        "vision_models": [
            "gemini-2.5-flash",
            "gemini-2.5-pro",
            "gemini-2.0-flash",
            "gemini-3.5-flash-lite",
            "gemini-3.8-flash",
        ],
        "requires_key": True,
    },
    "groq": {
        "label": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
        "models": [
            "llama-3.3-70b-versatile",
            "llama-3.1-8b-instant",
            "meta-llama/llama-4-scout-17b-16e-instruct",
        ],
        "vision_models": [],
        "requires_key": True,
    },
    "ollama": {
        "label": "Ollama (Local)",
        "base_url": "http://localhost:11434/v1",
        "default_model": "llama3.2",
        "models": ["llama3.2", "qwen2.5:7b", "llava"],
        "vision_models": ["llava"],
        "requires_key": False,
    },
    "custom": {
        "label": "Custom OpenAI-Compatible",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "models": ["gpt-4o-mini"],
        "vision_models": ["gpt-4o-mini"],
        "requires_key": True,
    },
}


def detect_api_provider(api_key: str, current_provider: str = "openai") -> str:
    """Infer common providers from recognizable API-key prefixes; retain current for unknown formats."""
    key = (api_key or "").strip()
    if not key:
        return current_provider if current_provider in PROVIDER_PRESETS else "openai"
    lowered = key.lower()
    if lowered.startswith(("sk-or-v1-", "sk-or-")):
        return "openrouter"
    if lowered.startswith("gsk_"):
        return "groq"
    if lowered.startswith(("aiza", "aq.")):
        return "gemini"
    if lowered.startswith("sk-"):
        return "openai"
    return current_provider if current_provider in PROVIDER_PRESETS else "openai"


def get_app_root() -> Path:
    """Return the writable application root directory (supports frozen PyInstaller builds)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_bundle_root() -> Path:
    """Return the read-only resource root (PyInstaller _MEIPASS or source root)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return get_app_root()


def default_user_directories() -> list[str]:
    """Return the default allowed Windows user directories."""
    home = Path.home()
    candidates = ["Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music"]
    dirs: list[str] = []
    for name in candidates:
        p = home / name
        if p.exists():
            dirs.append(str(p.resolve()))
    if not dirs:
        dirs.append(str(home.resolve()))
    return dirs


# --- Windows DPAPI Secret Storage -------------------------------------------------


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


def _dpapi_encrypt(plaintext: str) -> str:
    """Encrypt a secret string using Windows DPAPI (current user scope)."""
    if not plaintext:
        return ""
    if os.name != "nt":
        return base64.b64encode(plaintext.encode("utf-8")).decode("ascii")
    raw = plaintext.encode("utf-8")
    buf = ctypes.create_string_buffer(raw, len(raw))
    blob_in = _DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
    blob_out = _DATA_BLOB()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    if not crypt32.CryptProtectData(
        ctypes.byref(blob_in),
        "RocketRaccoonSecret",
        None,
        None,
        None,
        0,
        ctypes.byref(blob_out),
    ):
        raise OSError("Windows DPAPI CryptProtectData failed.")
    try:
        encrypted = ctypes.string_at(blob_out.pbData, blob_out.cbData)
        return base64.b64encode(encrypted).decode("ascii")
    finally:
        kernel32.LocalFree(blob_out.pbData)


def _dpapi_decrypt(encoded: str) -> str:
    """Decrypt a Windows DPAPI-protected base64 string."""
    if not encoded:
        return ""
    raw = base64.b64decode(encoded.encode("ascii"))
    if os.name != "nt":
        return raw.decode("utf-8")
    buf = ctypes.create_string_buffer(raw, len(raw))
    blob_in = _DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
    blob_out = _DATA_BLOB()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    if not crypt32.CryptUnprotectData(
        ctypes.byref(blob_in),
        None,
        None,
        None,
        None,
        0,
        ctypes.byref(blob_out),
    ):
        raise OSError("Windows DPAPI CryptUnprotectData failed.")
    try:
        decrypted = ctypes.string_at(blob_out.pbData, blob_out.cbData)
        return decrypted.decode("utf-8")
    finally:
        kernel32.LocalFree(blob_out.pbData)


# --- Secret Redacting Logging -----------------------------------------------------


class SecretRedactingFilter(logging.Filter):
    """Mask API keys or Bearer tokens so secrets never hit log files."""

    _PATTERNS = [
        re.compile(r"(sk-[A-Za-z0-9_\-]{10,})"),
        re.compile(r"(sk_[A-Za-z0-9_\-]{12,})"),
        re.compile(r"(xi-[A-Za-z0-9_\-]{10,})", re.IGNORECASE),
        re.compile(r"(gsk_[A-Za-z0-9_\-]{10,})"),
        re.compile(r"(AIza[0-9A-Za-z_\-]{20,})"),
        re.compile(r"(AQ\.[A-Za-z0-9_\-]{16,})"),
        re.compile(r"(Bearer\s+[A-Za-z0-9_\-\.]{10,})", re.IGNORECASE),
        re.compile(r"(xi-api-key['\"]?\s*[:=]\s*['\"]?)[A-Za-z0-9_\-]{8,}", re.IGNORECASE),
    ]

    def __init__(self, get_secret_fn=None) -> None:
        super().__init__()
        self._get_secret_fn = get_secret_fn

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        secrets_raw = self._get_secret_fn() if self._get_secret_fn else ""
        if isinstance(secrets_raw, (list, tuple, set)):
            secrets = [str(s) for s in secrets_raw if s]
        else:
            secrets = [str(secrets_raw)] if secrets_raw else []
        for secret in secrets:
            if len(secret) >= 6 and secret in msg:
                msg = msg.replace(secret, "***REDACTED***")
        for pat in self._PATTERNS:
            msg = pat.sub("***REDACTED***", msg)
        record.msg = msg
        record.args = ()
        return True


def setup_logging(log_dir: Path, get_secret_fn=None) -> logging.Logger:
    """Configure rotating-safe application logging with secret redaction."""
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "rocket_raccoon.log"
    logger = logging.getLogger("rocket_raccoon")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setFormatter(fmt)
        fh.addFilter(SecretRedactingFilter(get_secret_fn))
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        sh.addFilter(SecretRedactingFilter(get_secret_fn))
        logger.addHandler(fh)
        logger.addHandler(sh)
    return logger


# --- Settings Model ---------------------------------------------------------------


@dataclass
class AppSettings:
    """Persistent non-secret application settings."""

    # AI Provider
    api_provider: str = "openai"
    api_base_url: str = ""
    model: str = "gpt-4o-mini"
    vision_model: str = ""
    api_timeout_seconds: int = 35
    max_history_messages: int = 24
    sarcasm_level: str = "spicy"  # Locked to spicy mode

    # Voice & TTS Providers
    mic_device_index: int | None = None
    mic_device_name: str = "System Default"
    tts_enabled: bool = True
    tts_provider: str = "sapi"  # "sapi" (Existing Voice Engine) | "elevenlabs"
    tts_voice_id: str = ""
    tts_voice_name: str = "System Default"
    tts_rate: int = 1       # SAPI range -10 to 10
    tts_volume: int = 90    # 0 to 100
    elevenlabs_voice_id: str = "sEvGe9OwdHzYMnAxOHZM"
    elevenlabs_voice_name: str = "Rocket Voice (sEvGe9OwdHzYMnAxOHZM)"
    elevenlabs_model_id: str = "eleven_multilingual_v2"
    wake_word_enabled: bool = False
    wake_word: str = "hey rocket"
    vosk_model_path: str = ""

    # System & UI
    interface_style: str = "original"  # original | holographic_desktop
    theme: str = "rocket_cyber_cyan"  # rocket_cyber_cyan | nebula_blue | goat_crimson
    visual_quality: str = "balanced"  # low | balanced | high
    start_with_windows: bool = False
    minimize_to_tray: bool = False
    location_permission: bool = False
    location_label: str = ""

    # Rocket Vision (Live Screen Awareness & Control)
    vision_quality: str = "balanced"  # low | balanced | high
    vision_require_permission: bool = True
    vision_save_screenshots: bool = False
    vision_privacy_redaction: bool = True
    vision_confirm_sensitive_actions: bool = True
    vision_live_ai_summary: bool = True

    # Permissions & Files
    allowed_directories: list[str] = field(default_factory=default_user_directories)
    confirm_destructive: bool = True
    confirm_bulk_operations: bool = True
    confirm_overwrite: bool = True
    confirm_screenshot: bool = True
    confirm_app_close: bool = False


class ConfigManager:
    """Loads, saves, and manages Rocket Raccoon configuration and DPAPI secrets."""

    def __init__(self, app_root: Path | None = None) -> None:
        self.app_root = app_root or get_app_root()
        self.bundle_root = get_bundle_root()
        self.database_dir = self.app_root / "database"
        self.models_dir = self.app_root / "models"
        self.screenshots_dir = self.app_root / "screenshots"
        self.logs_dir = self.app_root / "logs"
        self.settings_path = self.database_dir / "settings.json"
        self.secrets_path = self.database_dir / "secrets.bin"
        self.db_path = self.database_dir / "memory.db"

        self.database_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)

        env_file = self.app_root / ".env"
        if load_dotenv and env_file.exists():
            load_dotenv(dotenv_path=env_file, override=False)

        self.settings = self._load_settings()
        self._api_keys_cache: dict[str, str] = self._load_api_keys()
        self.logger = setup_logging(self.logs_dir, self.get_all_secrets)

    def _load_settings(self) -> AppSettings:
        defaults = AppSettings()
        if self.settings_path.exists():
            try:
                raw = json.loads(self.settings_path.read_text(encoding="utf-8"))
                valid_fields = {k: v for k, v in raw.items() if hasattr(defaults, k)}
                defaults = AppSettings(**valid_fields)
            except Exception:
                pass

        # Apply environment overrides if settings file does not exist yet
        if not self.settings_path.exists():
            if os.getenv("ROCKET_API_PROVIDER"):
                defaults.api_provider = os.getenv("ROCKET_API_PROVIDER", defaults.api_provider)
            if os.getenv("ROCKET_API_BASE_URL"):
                defaults.api_base_url = os.getenv("ROCKET_API_BASE_URL", defaults.api_base_url)
            if os.getenv("ROCKET_MODEL"):
                defaults.model = os.getenv("ROCKET_MODEL", defaults.model)
            if os.getenv("ROCKET_VISION_MODEL"):
                defaults.vision_model = os.getenv("ROCKET_VISION_MODEL", defaults.vision_model)
            if os.getenv("ROCKET_WAKE_WORD"):
                defaults.wake_word = os.getenv("ROCKET_WAKE_WORD", defaults.wake_word)
            if os.getenv("ROCKET_WAKE_WORD_ENABLED"):
                defaults.wake_word_enabled = os.getenv("ROCKET_WAKE_WORD_ENABLED", "false").lower() == "true"
            if os.getenv("ROCKET_TTS_ENABLED"):
                defaults.tts_enabled = os.getenv("ROCKET_TTS_ENABLED", "true").lower() == "true"
            if os.getenv("ROCKET_TTS_PROVIDER"):
                defaults.tts_provider = os.getenv("ROCKET_TTS_PROVIDER", defaults.tts_provider).strip().lower()
            if os.getenv("ROCKET_TTS_RATE"):
                try:
                    defaults.tts_rate = int(os.getenv("ROCKET_TTS_RATE", "1"))
                except ValueError:
                    pass
            if os.getenv("ROCKET_TTS_VOLUME"):
                try:
                    defaults.tts_volume = int(os.getenv("ROCKET_TTS_VOLUME", "90"))
                except ValueError:
                    pass

        # Fall back to the active provider's preset defaults when missing or empty.
        preset = PROVIDER_PRESETS.get(defaults.api_provider, {})
        if not defaults.api_base_url and defaults.api_provider != "custom":
            defaults.api_base_url = preset.get("base_url", "https://api.openai.com/v1")
        if not defaults.model:
            defaults.model = preset.get("default_model", defaults.model)

        if not defaults.allowed_directories:
            defaults.allowed_directories = default_user_directories()

        # Humor level is locked to spicy mode per user preference
        defaults.sarcasm_level = "spicy"
        if getattr(defaults, "tts_provider", "sapi") not in ("sapi", "elevenlabs"):
            defaults.tts_provider = "sapi"
        if defaults.theme in ("cyber_orange", ""):
            defaults.theme = "goat_crimson"
        if getattr(defaults, "interface_style", "") not in ("original", "holographic_desktop"):
            defaults.interface_style = "original"

        return defaults

    def save_settings(self) -> None:
        """Persist non-secret settings to disk (never includes API keys)."""
        self.database_dir.mkdir(parents=True, exist_ok=True)
        data = asdict(self.settings)
        self.settings_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    @staticmethod
    def _clean_secret(value: str) -> str:
        return (value or "").strip().strip('"').strip("'").replace("\r", "").replace("\n", "")

    def _load_api_keys(self) -> dict[str, str]:
        keys: dict[str, str] = {}
        if self.secrets_path.exists():
            try:
                payload = json.loads(self.secrets_path.read_text(encoding="utf-8"))
                raw_map = payload.get("api_keys")
                if isinstance(raw_map, dict):
                    for prov, enc in raw_map.items():
                        if enc:
                            try:
                                dec = self._clean_secret(_dpapi_decrypt(str(enc)))
                                if dec:
                                    keys[str(prov)] = dec
                            except Exception:
                                pass
                legacy_enc = payload.get("api_key", "")
                if legacy_enc:
                    try:
                        legacy_dec = self._clean_secret(_dpapi_decrypt(str(legacy_enc)))
                        if legacy_dec:
                            detected = detect_api_provider(legacy_dec, self.settings.api_provider)
                            keys.setdefault(detected, legacy_dec)
                            keys.setdefault(self.settings.api_provider, legacy_dec)
                    except Exception:
                        pass
            except Exception:
                pass
        return keys

    def _env_key_for_provider(self, provider: str) -> str:
        env_map = {
            "gemini": "GEMINI_API_KEY",
            "openai": "OPENAI_API_KEY",
            "groq": "GROQ_API_KEY",
            "openrouter": "OPENROUTER_API_KEY",
            "elevenlabs": "ELEVENLABS_API_KEY",
        }
        specific = env_map.get(provider)
        if specific and os.getenv(specific):
            return self._clean_secret(os.getenv(specific, ""))
        if provider == "elevenlabs":
            return ""
        return self._clean_secret(os.getenv("ROCKET_API_KEY", ""))

    def get_all_secrets(self) -> list[str]:
        """Return all configured secrets (LLM + TTS providers) for log redaction."""
        vals = [v for v in self._api_keys_cache.values() if v]
        for prov in ("openai", "gemini", "groq", "openrouter", "elevenlabs"):
            ev = self._env_key_for_provider(prov)
            if ev and ev not in vals:
                vals.append(ev)
        return vals

    def get_elevenlabs_api_key(self) -> str:
        return self.get_api_key(provider="elevenlabs")

    def set_elevenlabs_api_key(self, api_key: str) -> None:
        self.set_api_key(api_key, provider="elevenlabs")

    def get_api_key(self, provider: str | None = None) -> str:
        """Return configured API key for active or specified provider from DPAPI store or env."""
        prov = provider or self.settings.api_provider
        cached = self._api_keys_cache.get(prov, "")
        if cached:
            return cached
        return self._env_key_for_provider(prov)

    def set_api_key(self, api_key: str, provider: str | None = None) -> None:
        """Encrypt and save per-provider API key using Windows DPAPI (never plaintext JSON/SQLite)."""
        prov = provider or self.settings.api_provider
        cleaned = self._clean_secret(api_key)
        if cleaned:
            self._api_keys_cache[prov] = cleaned
        else:
            self._api_keys_cache.pop(prov, None)

        if not self._api_keys_cache:
            if self.secrets_path.exists():
                self.secrets_path.unlink(missing_ok=True)
            return

        enc_map = {p: _dpapi_encrypt(val) for p, val in self._api_keys_cache.items() if val}
        active_val = self._api_keys_cache.get(self.settings.api_provider, "")
        payload: dict[str, Any] = {"api_keys": enc_map}
        if active_val:
            payload["api_key"] = _dpapi_encrypt(active_val)
        self.secrets_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def get_effective_base_url(self) -> str:
        """Return active API base URL, preventing stale URLs from other provider presets."""
        prov = self.settings.api_provider
        preset = PROVIDER_PRESETS.get(prov, {})
        preset_url = preset.get("base_url", "https://api.openai.com/v1")
        configured = (self.settings.api_base_url or "").strip()
        if prov == "custom":
            return configured or "https://api.openai.com/v1"
        other_preset_urls = {
            p_info.get("base_url", "").rstrip("/")
            for p_name, p_info in PROVIDER_PRESETS.items()
            if p_name != prov and p_name != "custom"
        }
        if not configured or configured.rstrip("/") in other_preset_urls:
            return preset_url
        return configured

    def has_api_credentials(self) -> bool:
        """Check whether the active provider can make API calls."""
        preset = PROVIDER_PRESETS.get(self.settings.api_provider, {})
        requires_key = preset.get("requires_key", True)
        if not requires_key:
            return bool(self.get_effective_base_url())
        return bool(self.get_api_key()) and bool(self.get_effective_base_url())

    def get_vosk_model_dir(self) -> Path | None:
        """Return an existing Vosk model directory, protecting <=10GB RAM laptops from 2.7GB model thrashing."""
        light_candidates: list[Path] = []
        if self.models_dir.exists():
            light_candidates = [
                child
                for child in self.models_dir.iterdir()
                if child.is_dir()
                and "vosk" in child.name.lower()
                and (child / "am").exists()
                and ("lgraph" in child.name.lower() or "small" in child.name.lower())
            ]
            light_candidates.sort(key=lambda d: (0 if "lgraph" in d.name.lower() else 1, d.name.lower()))

        low_ram = False
        try:
            import psutil

            low_ram = psutil.virtual_memory().total <= (10 * 1024 * 1024 * 1024)
        except Exception:
            pass

        if self.settings.vosk_model_path:
            p = Path(self.settings.vosk_model_path)
            if p.exists() and (p / "am").exists():
                is_heavy_2gb = "0.22" in p.name and "lgraph" not in p.name.lower() and "small" not in p.name.lower()
                if is_heavy_2gb and low_ram and light_candidates:
                    self.logger.info(
                        "Preferring %s over %s to prevent memory thrashing on 8GB RAM.",
                        light_candidates[0].name,
                        p.name,
                    )
                    return light_candidates[0]
                return p
        if light_candidates:
            return light_candidates[0]
        if self.models_dir.exists():
            for child in self.models_dir.iterdir():
                if child.is_dir() and "vosk" in child.name.lower() and (child / "am").exists():
                    return child
        return None
