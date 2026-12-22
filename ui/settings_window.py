"""Comprehensive functional Settings screen for AI, Voice, System, Permissions, and Memory."""

from __future__ import annotations

import os
import sys
import winreg
from pathlib import Path

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.ai_engine import AIEngine
from core.config import ConfigManager, PROVIDER_PRESETS, detect_api_provider
from core.conversation import ConversationManager
from core.memory import MemoryStore
from voice.microphone import list_input_devices
from voice.elevenlabs_tts import (
    ELEVENLABS_DEFAULT_VOICES,
    ELEVENLABS_MODELS,
    test_elevenlabs_connection,
)
from voice.speech_to_text import (
    SpeechToTextEngine,
    download_vosk_accurate_english_model,
    download_vosk_small_model,
)
from voice.text_to_speech import TextToSpeechEngine


def set_windows_startup(enabled: bool) -> tuple[bool, str]:
    """Enable or disable launching Rocket Raccoon when Windows starts (HKCU Run)."""
    if os.name != "nt":
        return False, "Startup registration is only supported on Windows."
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    app_name = "RocketRaccoonAssistant"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                if getattr(sys, "frozen", False):
                    cmd = f'"{sys.executable}"'
                else:
                    root = Path(__file__).resolve().parent.parent
                    pythonw = Path(sys.executable).with_name("pythonw.exe")
                    py = pythonw if pythonw.exists() else Path(sys.executable)
                    cmd = f'"{py}" "{root / "main.py"}"'
                winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, app_name)
                except FileNotFoundError:
                    pass
        return True, "Updated Windows startup setting."
    except OSError as exc:
        return False, str(exc)


class _VoskDownloadThread(QThread):
    progress = Signal(int, str)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, models_dir: Path, model_name: str) -> None:
        super().__init__()
        self.models_dir = models_dir
        self.model_name = model_name

    def run(self) -> None:
        try:
            if self.model_name == "accurate":
                downloader = download_vosk_accurate_english_model
            else:
                downloader = download_vosk_small_model
            path = downloader(
                self.models_dir,
                progress_cb=lambda pct, msg: self.progress.emit(pct, msg),
            )
            self.finished_ok.emit(str(path))
        except Exception as exc:
            self.failed.emit(str(exc))


class _AIConnectionTestThread(QThread):
    completed = Signal(bool, str)

    def __init__(self, ai_engine: AIEngine) -> None:
        super().__init__()
        self.ai_engine = ai_engine

    def run(self) -> None:
        ok, msg = self.ai_engine.check_connection()
        self.completed.emit(ok, msg)


class _ElevenLabsTestThread(QThread):
    completed = Signal(dict)

    def __init__(self, api_key: str) -> None:
        super().__init__()
        self.api_key = api_key

    def run(self) -> None:
        self.completed.emit(test_elevenlabs_connection(self.api_key))


class SettingsView(QWidget):
    """Full settings editor covering AI, Voice, Theme, Permissions, and Memory."""

    settings_applied = Signal()
    theme_changed = Signal(str)
    interface_style_changed = Signal(str)
    visual_quality_changed = Signal(str)
    history_cleared = Signal()
    _tts_error_signal = Signal(str)

    def __init__(
        self,
        config: ConfigManager,
        memory: MemoryStore,
        conversation: ConversationManager,
        ai_engine: AIEngine,
        tts: TextToSpeechEngine,
        stt: SpeechToTextEngine,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.memory = memory
        self.conversation = conversation
        self.ai_engine = ai_engine
        self.tts = tts
        self.stt = stt
        self._dl_thread: _VoskDownloadThread | None = None
        self._test_thread: _AIConnectionTestThread | None = None
        self._el_test_thread: _ElevenLabsTestThread | None = None

        self._build_ui()
        self._tts_error_signal.connect(self._on_tts_runtime_error)
        self.tts.set_error_callback(lambda msg: self._tts_error_signal.emit(msg))
        self.load_from_config()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh_memories_table()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        hdr_row = QHBoxLayout()
        hdr = QLabel("G.O.A.T // ROCKET CONFIGURATION")
        hdr.setStyleSheet("font-size: 16px; font-weight: 700; color: #00E5FF;")
        hdr_row.addWidget(hdr)
        hdr_row.addStretch(1)

        save_btn = QPushButton("Save && Apply Settings")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self.save_settings)
        hdr_row.addWidget(save_btn)
        root.addLayout(hdr_row)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_ai_tab(), "AI Brain")
        self.tabs.addTab(self._build_voice_tab(), "Voice && Speech")
        self.tabs.addTab(self._build_system_tab(), "Appearance && Windows")
        self.tabs.addTab(self._build_permissions_tab(), "Permissions && Folders")
        self.tabs.addTab(self._build_memory_tab(), "Memory && History")
        self.tabs.addTab(self._build_diagnostics_tab(), "Diagnostics")
        root.addWidget(self.tabs, 1)

    # --- Tab 1: AI Brain ---------------------------------------------------------

    def _build_ai_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        form = QFormLayout()
        form.setSpacing(10)

        self.provider_combo = QComboBox()
        for key, info in PROVIDER_PRESETS.items():
            self.provider_combo.addItem(info["label"], key)
        self.provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        form.addRow("API Provider:", self.provider_combo)

        self.base_url_edit = QLineEdit()
        self.base_url_edit.setPlaceholderText("https://api.openai.com/v1")
        form.addRow("API Base URL:", self.base_url_edit)

        key_row = QHBoxLayout()
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.Password)
        self.api_key_edit.setPlaceholderText("Enter API key (auto-detects OpenAI, Gemini, Groq, OpenRouter)")
        self.api_key_edit.textEdited.connect(self._on_api_key_edited)
        self.show_key_btn = QPushButton("Show")
        self.show_key_btn.setCheckable(True)
        self.show_key_btn.toggled.connect(
            lambda checked: self.api_key_edit.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        )
        key_row.addWidget(self.api_key_edit, 1)
        key_row.addWidget(self.show_key_btn)
        form.addRow("API Key:", key_row)

        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        form.addRow("Primary Model:", self.model_combo)

        self.vision_model_edit = QLineEdit()
        self.vision_model_edit.setPlaceholderText("Optional vision model override (defaults to provider vision model)")
        form.addRow("Vision Model:", self.vision_model_edit)

        self.vision_quality_combo = QComboBox()
        self.vision_quality_combo.addItem("Low (Lowest CPU / Bandwidth)", "low")
        self.vision_quality_combo.addItem("Balanced (Default — Adaptive Vision)", "balanced")
        self.vision_quality_combo.addItem("High (Sharper Detail & Faster Refresh)", "high")
        form.addRow("Rocket Vision Quality:", self.vision_quality_combo)

        self.sarcasm_combo = QComboBox()
        self.sarcasm_combo.addItems(["spicy"])
        self.sarcasm_combo.setCurrentText("spicy")
        self.sarcasm_combo.setEnabled(False)
        form.addRow("Rocket Humor Level:", self.sarcasm_combo)

        lay.addLayout(form)

        test_row = QHBoxLayout()
        self.test_ai_btn = QPushButton("Test AI Connection")
        self.test_ai_btn.setObjectName("AccentBlueButton")
        self.test_ai_btn.clicked.connect(self.test_ai_connection)
        self.ai_test_status = QLabel("Not tested yet.")
        self.ai_test_status.setWordWrap(True)
        self.ai_test_status.setStyleSheet("color: #8F9BB3;")
        test_row.addWidget(self.test_ai_btn)
        test_row.addWidget(self.ai_test_status, 1)
        lay.addLayout(test_row)

        note = QLabel(
            "Security note: Keys are saved per provider and encrypted with Windows DPAPI (current-user scope), "
            "or loaded from .env / environment variables. They are never stored in SQLite memory or logs."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #8F9BB3; font-size: 11px;")
        lay.addWidget(note)
        lay.addStretch(1)
        return w

    def _on_provider_changed(self) -> None:
        prov = str(self.provider_combo.currentData() or "openai")
        preset = PROVIDER_PRESETS.get(prov)
        if not preset:
            return
        self.base_url_edit.setText(preset["base_url"])
        self.model_combo.clear()
        self.model_combo.addItems(preset["models"])
        self.model_combo.setCurrentText(preset["default_model"])
        saved_key = self.config.get_api_key(provider=prov)
        self.api_key_edit.setText(saved_key)

    def _on_api_key_edited(self, text: str) -> None:
        cur_prov = str(self.provider_combo.currentData() or "openai")
        detected = detect_api_provider(text, cur_prov)
        if detected != cur_prov:
            idx = self.provider_combo.findData(detected)
            if idx >= 0:
                self.provider_combo.blockSignals(True)
                self.provider_combo.setCurrentIndex(idx)
                self.provider_combo.blockSignals(False)
                preset = PROVIDER_PRESETS.get(detected, {})
                self.base_url_edit.setText(preset.get("base_url", ""))
                self.model_combo.clear()
                self.model_combo.addItems(preset.get("models", []))
                self.model_combo.setCurrentText(preset.get("default_model", ""))

    def test_ai_connection(self) -> None:
        if self._test_thread and self._test_thread.isRunning():
            return
        self._apply_ai_fields_to_config()
        self.test_ai_btn.setEnabled(False)
        self.ai_test_status.setStyleSheet("color: #00D4FF; font-weight: 600;")
        self.ai_test_status.setText("Testing connection & model quota...")
        self._test_thread = _AIConnectionTestThread(self.ai_engine)
        self._test_thread.completed.connect(self._on_test_completed)
        self._test_thread.start()

    def _on_test_completed(self, ok: bool, msg: str) -> None:
        self.test_ai_btn.setEnabled(True)
        color = "#2EE59D" if ok else "#FF4D6D"
        self.ai_test_status.setStyleSheet(f"color: {color}; font-weight: 600;")
        if ok:
            self.config.save_settings()
            self.ai_test_status.setText(f"{msg} — Settings saved.")
        else:
            self.ai_test_status.setText(msg)
        self.settings_applied.emit()

    # --- Tab 2: Voice & Speech ---------------------------------------------------

    def _build_voice_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        w = QWidget()
        w.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 6, 12, 10)
        lay.setSpacing(12)

        def _prep(ctl, h: int = 34) -> None:
            ctl.setMinimumHeight(h)
            ctl.setSizePolicy(ctl.sizePolicy().horizontalPolicy(), QSizePolicy.Fixed)

        # Voice & Speech Engine section (Dual TTS Provider: Existing Voice Engine vs ElevenLabs)
        engine_box = QGroupBox("Voice && Speech Engine")
        e_lay = QVBoxLayout(engine_box)
        e_lay.setContentsMargins(12, 18, 12, 12)
        e_lay.setSpacing(10)

        e_form = QFormLayout()
        e_form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        e_form.setHorizontalSpacing(14)
        e_form.setVerticalSpacing(10)

        self.tts_provider_combo = QComboBox()
        self.tts_provider_combo.addItem("Existing Voice Engine", "sapi")
        self.tts_provider_combo.addItem("ElevenLabs", "elevenlabs")
        _prep(self.tts_provider_combo, 34)
        self.tts_provider_combo.currentIndexChanged.connect(self._on_tts_provider_changed)
        e_form.addRow("Voice Provider:", self.tts_provider_combo)

        self.tts_enabled_chk = QCheckBox("Speak Rocket's responses automatically")
        self.tts_enabled_chk.setMinimumHeight(26)
        e_form.addRow("Auto-Speak:", self.tts_enabled_chk)
        e_lay.addLayout(e_form)

        # Existing Voice Engine (Windows SAPI) panel
        self.sapi_panel = QWidget()
        sapi_form = QFormLayout(self.sapi_panel)
        sapi_form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        sapi_form.setContentsMargins(0, 4, 0, 0)
        sapi_form.setHorizontalSpacing(14)
        sapi_form.setVerticalSpacing(10)
        self.voice_combo = QComboBox()
        _prep(self.voice_combo, 34)
        sapi_form.addRow("SAPI Voice:", self.voice_combo)
        e_lay.addWidget(self.sapi_panel)

        # ElevenLabs API Configuration panel
        self.elevenlabs_panel = QWidget()
        el_form = QFormLayout(self.elevenlabs_panel)
        el_form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        el_form.setContentsMargins(0, 6, 0, 2)
        el_form.setHorizontalSpacing(14)
        el_form.setVerticalSpacing(10)

        el_key_row = QHBoxLayout()
        el_key_row.setSpacing(8)
        self.el_api_key_edit = QLineEdit()
        self.el_api_key_edit.setEchoMode(QLineEdit.Password)
        self.el_api_key_edit.setPlaceholderText("Enter ElevenLabs Secret API key (starts with sk_)")
        _prep(self.el_api_key_edit, 34)
        self.el_show_key_btn = QPushButton("Show API Key")
        self.el_show_key_btn.setCheckable(True)
        _prep(self.el_show_key_btn, 34)
        self.el_show_key_btn.toggled.connect(self._on_el_toggle_key_visibility)
        self.el_save_key_btn = QPushButton("Save API Key")
        _prep(self.el_save_key_btn, 34)
        self.el_save_key_btn.clicked.connect(self._save_elevenlabs_key)
        el_key_row.addWidget(self.el_api_key_edit, 1)
        el_key_row.addWidget(self.el_show_key_btn)
        el_key_row.addWidget(self.el_save_key_btn)
        el_form.addRow("ElevenLabs API Key:", el_key_row)

        el_test_row = QHBoxLayout()
        el_test_row.setSpacing(10)
        self.el_test_btn = QPushButton("Test Connection")
        self.el_test_btn.setObjectName("AccentBlueButton")
        _prep(self.el_test_btn, 34)
        self.el_test_btn.clicked.connect(self._test_elevenlabs_connection)
        self.el_status_lbl = QLabel("Disconnected (not tested)")
        self.el_status_lbl.setWordWrap(True)
        self.el_status_lbl.setMinimumHeight(28)
        self.el_status_lbl.setStyleSheet("color: #8F9BB3;")
        el_test_row.addWidget(self.el_test_btn)
        el_test_row.addWidget(self.el_status_lbl, 1)
        el_form.addRow("Connection Status:", el_test_row)

        self.el_voice_combo = QComboBox()
        _prep(self.el_voice_combo, 34)
        for v in ELEVENLABS_DEFAULT_VOICES:
            self.el_voice_combo.addItem(v["name"], v["id"])
        el_form.addRow("ElevenLabs Voice:", self.el_voice_combo)

        self.el_model_combo = QComboBox()
        self.el_model_combo.setEditable(True)
        _prep(self.el_model_combo, 34)
        for mid, label in ELEVENLABS_MODELS:
            self.el_model_combo.addItem(label, mid)
        el_form.addRow("ElevenLabs Model:", self.el_model_combo)

        e_lay.addWidget(self.elevenlabs_panel)
        lay.addWidget(engine_box)

        audio_box = QGroupBox("Audio, Speed && Wake-Word")
        audio_lay = QVBoxLayout(audio_box)
        audio_lay.setContentsMargins(12, 18, 12, 12)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)

        mic_row = QHBoxLayout()
        mic_row.setSpacing(8)
        self.mic_combo = QComboBox()
        _prep(self.mic_combo, 34)
        refresh_mic_btn = QPushButton("Refresh")
        _prep(refresh_mic_btn, 34)
        refresh_mic_btn.clicked.connect(self._populate_microphones)
        mic_row.addWidget(self.mic_combo, 1)
        mic_row.addWidget(refresh_mic_btn)
        form.addRow("Microphone:", mic_row)

        rate_row = QHBoxLayout()
        self.rate_slider = QSlider(Qt.Horizontal)
        self.rate_slider.setRange(-10, 10)
        self.rate_slider.setMinimumHeight(26)
        self.rate_val_lbl = QLabel("1")
        self.rate_slider.valueChanged.connect(lambda v: self.rate_val_lbl.setText(str(v)))
        rate_row.addWidget(self.rate_slider, 1)
        rate_row.addWidget(self.rate_val_lbl)
        form.addRow("Speaking Speed (-10 to 10):", rate_row)

        vol_row = QHBoxLayout()
        self.vol_slider = QSlider(Qt.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setMinimumHeight(26)
        self.vol_val_lbl = QLabel("90%")
        self.vol_slider.valueChanged.connect(lambda v: self.vol_val_lbl.setText(f"{v}%"))
        vol_row.addWidget(self.vol_slider, 1)
        vol_row.addWidget(self.vol_val_lbl)
        form.addRow("TTS Volume:", vol_row)

        test_voice_btn = QPushButton("Test Voice")
        _prep(test_voice_btn, 36)
        test_voice_btn.clicked.connect(self._test_tts)
        form.addRow("", test_voice_btn)

        self.wake_enabled_chk = QCheckBox("Enable offline wake-word listener (requires Vosk model)")
        self.wake_enabled_chk.setMinimumHeight(26)
        form.addRow("Wake-Word:", self.wake_enabled_chk)

        self.wake_phrase_edit = QLineEdit()
        self.wake_phrase_edit.setPlaceholderText("hey rocket")
        _prep(self.wake_phrase_edit, 34)
        form.addRow("Wake-Word Phrase:", self.wake_phrase_edit)

        audio_lay.addLayout(form)
        lay.addWidget(audio_box)

        # Vosk model box
        vosk_box = QGroupBox("Offline Speech Recognition (English models; audio stays on this PC)")
        v_lay = QVBoxLayout(vosk_box)
        v_lay.setContentsMargins(12, 18, 12, 12)
        v_lay.setSpacing(10)
        self.vosk_status_lbl = QLabel("Checking Vosk model...")
        self.vosk_status_lbl.setWordWrap(True)
        v_lay.addWidget(self.vosk_status_lbl)

        dl_row = QHBoxLayout()
        dl_row.setSpacing(10)
        self.dl_vosk_btn = QPushButton("Download Small Model (~40MB)")
        self.dl_vosk_btn.setObjectName("AccentBlueButton")
        _prep(self.dl_vosk_btn, 36)
        self.dl_vosk_btn.clicked.connect(lambda: self._start_vosk_download("small"))
        self.dl_vosk_accurate_btn = QPushButton("Download More Accurate Model (~128MB)")
        _prep(self.dl_vosk_accurate_btn, 36)
        self.dl_vosk_accurate_btn.clicked.connect(lambda: self._start_vosk_download("accurate"))
        self.vosk_progress = QProgressBar()
        self.vosk_progress.setVisible(False)
        dl_row.addWidget(self.dl_vosk_btn)
        dl_row.addWidget(self.dl_vosk_accurate_btn)
        dl_row.addWidget(self.vosk_progress, 1)
        v_lay.addLayout(dl_row)

        lay.addWidget(vosk_box)
        lay.addStretch(1)

        scroll.setWidget(w)
        return scroll

    def _populate_microphones(self) -> None:
        self.mic_combo.clear()
        self.mic_combo.addItem("System Default Microphone", None)
        for dev in list_input_devices():
            self.mic_combo.addItem(dev["label"], dev["index"])

    def _populate_voices(self) -> None:
        self.voice_combo.clear()
        self.voice_combo.addItem("System Default SAPI Voice", "")
        for v in self.tts.list_voices():
            self.voice_combo.addItem(v["name"], v["id"])

    def _on_tts_runtime_error(self, msg: str) -> None:
        self.el_status_lbl.setStyleSheet("color: #FF4D6D; font-weight: 600;")
        self.el_status_lbl.setText(f"ElevenLabs error (using fallback voice): {msg}")

    def _on_tts_provider_changed(self) -> None:
        prov = str(self.tts_provider_combo.currentData() or "sapi")
        is_el = (prov == "elevenlabs")
        self.sapi_panel.setVisible(not is_el)
        self.elevenlabs_panel.setVisible(is_el)

    def _on_el_toggle_key_visibility(self, checked: bool) -> None:
        self.el_api_key_edit.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        self.el_show_key_btn.setText("Hide API Key" if checked else "Show API Key")

    def _save_elevenlabs_key(self) -> None:
        key = self.config._clean_secret(self.el_api_key_edit.text())
        self.config.set_elevenlabs_api_key(key)
        self._apply_tts_fields_to_config_and_engine()
        if not key:
            self.el_status_lbl.setStyleSheet("color: #FFB020; font-weight: 600;")
            self.el_status_lbl.setText("ElevenLabs API key cleared.")
        elif len(key) == 64 and not key.startswith(("sk_", "xi-")):
            self.el_status_lbl.setStyleSheet("color: #FF4D6D; font-weight: 600;")
            self.el_status_lbl.setText(
                "Saved, but this looks like an ElevenLabs Key ID (not a secret key starting with sk_). Click Test Connection to verify."
            )
        else:
            self.el_status_lbl.setStyleSheet("color: #2EE59D; font-weight: 600;")
            self.el_status_lbl.setText("API key encrypted & saved securely.")

    def _test_elevenlabs_connection(self) -> None:
        if self._el_test_thread and self._el_test_thread.isRunning():
            return
        key = self.config._clean_secret(self.el_api_key_edit.text())
        self.config.set_elevenlabs_api_key(key)
        self.el_test_btn.setEnabled(False)
        self.el_status_lbl.setStyleSheet("color: #00D4FF; font-weight: 600;")
        self.el_status_lbl.setText("Connecting to ElevenLabs...")
        self._el_test_thread = _ElevenLabsTestThread(key)
        self._el_test_thread.completed.connect(self._on_elevenlabs_test_done)
        self._el_test_thread.start()

    def _on_elevenlabs_test_done(self, res: dict) -> None:
        self.el_test_btn.setEnabled(True)
        ok = bool(res.get("ok"))
        color = "#2EE59D" if ok else "#FF4D6D"
        self.el_status_lbl.setStyleSheet(f"color: {color}; font-weight: 600;")
        self.el_status_lbl.setText(str(res.get("message") if ok else res.get("error", "Connection failed.")))

        cur_vid = str(self.el_voice_combo.currentData() or self.config.settings.elevenlabs_voice_id)
        voices = res.get("voices") or []
        if voices:
            self.el_voice_combo.clear()
            for v in voices:
                self.el_voice_combo.addItem(v["name"], v["id"])
            idx = self.el_voice_combo.findData(cur_vid)
            self.el_voice_combo.setCurrentIndex(idx if idx >= 0 else 0)

        cur_mid = str(self.el_model_combo.currentData() or self.el_model_combo.currentText() or self.config.settings.elevenlabs_model_id)
        models = res.get("models") or []
        if models:
            self.el_model_combo.clear()
            for mid, label in models:
                self.el_model_combo.addItem(label, mid)
            midx = self.el_model_combo.findData(cur_mid)
            if midx >= 0:
                self.el_model_combo.setCurrentIndex(midx)
            else:
                self.el_model_combo.setCurrentText(cur_mid)

        if ok:
            self._apply_tts_fields_to_config_and_engine()
            self.config.save_settings()
            self.settings_applied.emit()

    def _apply_tts_fields_to_config_and_engine(self) -> None:
        s = self.config.settings
        prov = str(self.tts_provider_combo.currentData() or "sapi")
        s.tts_provider = prov if prov in ("sapi", "elevenlabs") else "sapi"
        s.tts_enabled = self.tts_enabled_chk.isChecked()
        s.tts_voice_id = str(self.voice_combo.currentData() or "")
        s.tts_voice_name = self.voice_combo.currentText()
        s.tts_rate = self.rate_slider.value()
        s.tts_volume = self.vol_slider.value()

        el_key = self.config._clean_secret(self.el_api_key_edit.text())
        self.config.set_elevenlabs_api_key(el_key)
        s.elevenlabs_voice_id = str(self.el_voice_combo.currentData() or s.elevenlabs_voice_id)
        s.elevenlabs_voice_name = self.el_voice_combo.currentText()
        el_m = self.el_model_combo.currentData()
        s.elevenlabs_model_id = str(el_m if el_m else self.el_model_combo.currentText().strip() or "eleven_multilingual_v2")

        self.tts.configure(
            rate=s.tts_rate,
            volume=s.tts_volume,
            voice_id=s.tts_voice_id,
            provider=s.tts_provider,
            elevenlabs_api_key=el_key,
            elevenlabs_voice_id=s.elevenlabs_voice_id,
            elevenlabs_model_id=s.elevenlabs_model_id,
        )

    def _test_tts(self) -> None:
        self._apply_tts_fields_to_config_and_engine()
        if self.config.settings.tts_provider == "elevenlabs" and not self.config.get_elevenlabs_api_key():
            QMessageBox.warning(self, "ElevenLabs", "Enter and save your ElevenLabs API key first.")
            return
        self.tts.speak("Rocket Raccoon audio check. Loud, clear, and dangerously intelligent.")

    def _refresh_vosk_status(self) -> None:
        model_dir = self.config.get_vosk_model_dir()
        accurate_dir = self.config.models_dir / "vosk-model-en-us-0.22-lgraph"
        small_dir = self.config.models_dir / "vosk-model-small-en-us-0.15"
        accurate_installed = (accurate_dir / "am").exists()
        small_installed = (small_dir / "am").exists()
        accurate_active = bool(model_dir and "0.22-lgraph" in str(model_dir))
        small_active = bool(model_dir and "small-en-us" in str(model_dir))

        self.dl_vosk_accurate_btn.setText(
            "More Accurate Model Active" if accurate_active
            else "Use More Accurate Model" if accurate_installed
            else "Download More Accurate Model (~128MB)"
        )
        self.dl_vosk_accurate_btn.setEnabled(not accurate_active)
        self.dl_vosk_btn.setText(
            "Small Model Active" if small_active
            else "Use Small Model" if small_installed
            else "Download Small Model (~40MB)"
        )
        self.dl_vosk_btn.setEnabled(not small_active)
        if model_dir:
            self.vosk_status_lbl.setStyleSheet("color: #2EE59D;")
            model_label = "More accurate English model" if accurate_active else "Small English model"
            self.vosk_status_lbl.setText(f"Active: {model_label} ({model_dir})")
        else:
            self.vosk_status_lbl.setStyleSheet("color: #FFB020;")
            self.vosk_status_lbl.setText("Not installed yet. Download a model to enable offline speech recognition.")

    def _start_vosk_download(self, model_name: str = "small") -> None:
        if self._dl_thread and self._dl_thread.isRunning():
            return
        self.dl_vosk_btn.setEnabled(False)
        self.dl_vosk_accurate_btn.setEnabled(False)
        self.vosk_progress.setVisible(True)
        self.vosk_progress.setValue(0)
        self._dl_thread = _VoskDownloadThread(self.config.models_dir, model_name)
        self._dl_thread.progress.connect(self._on_dl_progress)
        self._dl_thread.finished_ok.connect(self._on_dl_done)
        self._dl_thread.failed.connect(self._on_dl_fail)
        self._dl_thread.start()

    def _on_dl_progress(self, pct: int, msg: str) -> None:
        self.vosk_progress.setValue(pct)
        self.vosk_status_lbl.setText(msg)

    def _on_dl_done(self, path: str) -> None:
        self.config.settings.vosk_model_path = path
        self.config.save_settings()
        self.vosk_progress.setVisible(False)
        self._refresh_vosk_status()
        self.settings_applied.emit()

    def _on_dl_fail(self, err: str) -> None:
        self.vosk_progress.setVisible(False)
        self.dl_vosk_btn.setEnabled(True)
        self.dl_vosk_accurate_btn.setEnabled(True)
        self.vosk_status_lbl.setStyleSheet("color: #FF4D6D;")
        self.vosk_status_lbl.setText(f"Download failed: {err}")

    # --- Tab 3: Appearance & Windows ---------------------------------------------

    def _build_system_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(12)

        appearance_box = QGroupBox("Appearance")
        a_form = QFormLayout(appearance_box)
        a_form.setSpacing(10)

        self.interface_style_combo = QComboBox()
        self.interface_style_combo.addItem("Original Interface (Default)", "original")
        self.interface_style_combo.addItem("Rocket Holographic Desktop", "holographic_desktop")
        self.interface_style_combo.currentIndexChanged.connect(self._on_interface_style_selected)
        a_form.addRow("Interface Style:", self.interface_style_combo)

        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Rocket Tactical Cyan (Default)", "rocket_cyber_cyan")
        self.theme_combo.addItem("Electric Blue Ops", "nebula_blue")
        self.theme_combo.addItem("Rocket Crimson Alert", "goat_crimson")
        a_form.addRow("Color Palette:", self.theme_combo)

        self.quality_combo = QComboBox()
        self.quality_combo.addItem("Low (Lowest CPU / GPU usage)", "low")
        self.quality_combo.addItem("Balanced (Default - Smooth HUD)", "balanced")
        self.quality_combo.addItem("High (Full Cinematic Lighting)", "high")
        a_form.addRow("Visual Quality:", self.quality_combo)
        lay.addWidget(appearance_box)

        win_box = QGroupBox("Windows && Desktop Telemetry")
        form = QFormLayout(win_box)
        form.setSpacing(10)

        self.startup_chk = QCheckBox("Launch Rocket Raccoon automatically when Windows starts")
        form.addRow("Windows Startup:", self.startup_chk)

        self.location_perm_chk = QCheckBox("Allow TODAY panel to display your configured location")
        form.addRow("Location Permission:", self.location_perm_chk)

        self.location_city_edit = QLineEdit()
        self.location_city_edit.setPlaceholderText("Optional city label (e.g., New York, US)")
        form.addRow("Location Label:", self.location_city_edit)

        lay.addWidget(win_box)
        lay.addStretch(1)
        return w

    def _on_interface_style_selected(self) -> None:
        style = str(self.interface_style_combo.currentData() or "original")
        if style not in ("original", "holographic_desktop"):
            style = "original"
        if style != getattr(self.config.settings, "interface_style", "original"):
            self.config.settings.interface_style = style
            self.config.save_settings()
            self.interface_style_changed.emit(style)

    # --- Tab 4: Permissions & Folders --------------------------------------------

    def _build_permissions_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(10)

        perm_box = QGroupBox("Safety & Confirmation Policies")
        p_lay = QVBoxLayout(perm_box)
        self.chk_confirm_destructive = QCheckBox("Confirm before moving files to Recycle Bin (permanent delete ALWAYS confirms)")
        self.chk_confirm_bulk = QCheckBox("Confirm before bulk file moves or folder organization")
        self.chk_confirm_overwrite = QCheckBox("Confirm before overwriting existing files")
        self.chk_confirm_screenshot = QCheckBox("Confirm before AI-triggered screenshots")
        self.chk_confirm_close = QCheckBox("Confirm before closing running applications")
        self.chk_vision_permission = QCheckBox("Ask permission before starting live Rocket Vision screen sharing")
        self.chk_vision_redact = QCheckBox("Mask password fields and sensitive windows before sending frames to AI")
        self.chk_vision_confirm_sensitive = QCheckBox("Always confirm before submitting passwords, purchases, or messages")
        for c in (
            self.chk_confirm_destructive,
            self.chk_confirm_bulk,
            self.chk_confirm_overwrite,
            self.chk_confirm_screenshot,
            self.chk_confirm_close,
            self.chk_vision_permission,
            self.chk_vision_redact,
            self.chk_vision_confirm_sensitive,
        ):
            p_lay.addWidget(c)
        lay.addWidget(perm_box)

        dir_box = QGroupBox("Allowed File Directories")
        d_lay = QVBoxLayout(dir_box)
        self.dirs_list = QListWidget()
        d_lay.addWidget(self.dirs_list)

        btn_row = QHBoxLayout()
        add_dir_btn = QPushButton("Add Directory...")
        add_dir_btn.clicked.connect(self._add_allowed_dir)
        rem_dir_btn = QPushButton("Remove Selected")
        rem_dir_btn.setObjectName("DangerButton")
        rem_dir_btn.clicked.connect(self._remove_allowed_dir)
        btn_row.addWidget(add_dir_btn)
        btn_row.addWidget(rem_dir_btn)
        btn_row.addStretch(1)
        d_lay.addLayout(btn_row)

        lay.addWidget(dir_box, 1)
        return w

    def _add_allowed_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Allowed Folder", str(Path.home()))
        if not folder:
            return
        resolved = str(Path(folder).resolve())
        existing = [self.dirs_list.item(i).text() for i in range(self.dirs_list.count())]
        if resolved not in existing:
            self.dirs_list.addItem(resolved)

    def _remove_allowed_dir(self) -> None:
        row = self.dirs_list.currentRow()
        if row >= 0:
            self.dirs_list.takeItem(row)

    # --- Tab 5: Memory & History -------------------------------------------------

    def _build_memory_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(10)

        top = QHBoxLayout()
        lbl = QLabel("Stored Persistent Memories (SQLite)")
        lbl.setStyleSheet("font-weight: 700; color: #00E5FF;")
        add_btn = QPushButton("Add Memory")
        add_btn.clicked.connect(self._add_memory)
        edit_btn = QPushButton("Edit Selected")
        edit_btn.clicked.connect(self._edit_memory)
        del_btn = QPushButton("Delete Selected")
        del_btn.setObjectName("DangerButton")
        del_btn.clicked.connect(self._delete_memory)
        clear_hist_btn = QPushButton("Clear All Chat History")
        clear_hist_btn.setObjectName("DangerButton")
        clear_hist_btn.clicked.connect(self._clear_history)

        top.addWidget(lbl)
        top.addStretch(1)
        top.addWidget(add_btn)
        top.addWidget(edit_btn)
        top.addWidget(del_btn)
        top.addWidget(clear_hist_btn)
        lay.addLayout(top)

        self.mem_table = QTableWidget(0, 4)
        self.mem_table.setHorizontalHeaderLabels(["ID", "Category", "Key", "Value"])
        self.mem_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.mem_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.mem_table.horizontalHeader().setStretchLastSection(True)
        self.mem_table.setColumnWidth(0, 50)
        self.mem_table.setColumnWidth(1, 110)
        self.mem_table.setColumnWidth(2, 180)
        lay.addWidget(self.mem_table, 1)
        return w

    def refresh_memories_table(self) -> None:
        rows = self.memory.list_memories()
        self.mem_table.setRowCount(len(rows))
        for idx, r in enumerate(rows):
            self.mem_table.setItem(idx, 0, QTableWidgetItem(str(r["id"])))
            self.mem_table.setItem(idx, 1, QTableWidgetItem(str(r["category"])))
            self.mem_table.setItem(idx, 2, QTableWidgetItem(str(r["key"])))
            self.mem_table.setItem(idx, 3, QTableWidgetItem(str(r["value"])))

    def _add_memory(self) -> None:
        key, ok1 = QInputDialog.getText(self, "Add Memory", "Memory key (e.g. 'favorite_browser'):")
        if not ok1 or not key.strip():
            return
        val, ok2 = QInputDialog.getText(self, "Add Memory", f"Value for '{key.strip()}':")
        if not ok2 or not val.strip():
            return
        self.memory.upsert_memory(key.strip(), val.strip(), category="user")
        self.refresh_memories_table()

    def _edit_memory(self) -> None:
        row = self.mem_table.currentRow()
        if row < 0:
            return
        mid = int(self.mem_table.item(row, 0).text())
        cat = self.mem_table.item(row, 1).text()
        key = self.mem_table.item(row, 2).text()
        val = self.mem_table.item(row, 3).text()
        new_val, ok = QInputDialog.getText(self, "Edit Memory", f"Update value for '{key}':", text=val)
        if ok and new_val.strip():
            self.memory.update_memory(mid, key, new_val.strip(), cat)
            self.refresh_memories_table()

    def _delete_memory(self) -> None:
        row = self.mem_table.currentRow()
        if row < 0:
            return
        mid = int(self.mem_table.item(row, 0).text())
        self.memory.delete_memory(mid)
        self.refresh_memories_table()

    def _clear_history(self) -> None:
        ans = QMessageBox.question(
            self,
            "Clear Conversation History",
            "Delete all saved chat sessions and messages? Persistent memories will stay intact.",
        )
        if ans == QMessageBox.Yes:
            self.conversation.clear_all()
            self.history_cleared.emit()
            QMessageBox.information(self, "Cleared", "Conversation history cleared.")

    # --- Load / Save -------------------------------------------------------------

    def load_from_config(self) -> None:
        s = self.config.settings
        idx = self.provider_combo.findData(s.api_provider)
        if idx >= 0:
            self.provider_combo.blockSignals(True)
            self.provider_combo.setCurrentIndex(idx)
            self.provider_combo.blockSignals(False)

        preset = PROVIDER_PRESETS.get(s.api_provider, PROVIDER_PRESETS["openai"])
        self.base_url_edit.setText(self.config.get_effective_base_url())
        self.model_combo.clear()
        self.model_combo.addItems(preset["models"])
        self.model_combo.setCurrentText(s.model)
        self.vision_model_edit.setText(s.vision_model)
        vq_idx = self.vision_quality_combo.findData(getattr(s, "vision_quality", "balanced"))
        self.vision_quality_combo.setCurrentIndex(vq_idx if vq_idx >= 0 else 1)
        self.api_key_edit.setText(self.config.get_api_key())
        self.sarcasm_combo.setCurrentText(s.sarcasm_level)

        self._populate_microphones()
        mic_idx = self.mic_combo.findData(s.mic_device_index)
        self.mic_combo.setCurrentIndex(mic_idx if mic_idx >= 0 else 0)

        self._populate_voices()
        v_idx = self.voice_combo.findData(s.tts_voice_id)
        self.voice_combo.setCurrentIndex(v_idx if v_idx >= 0 else 0)

        p_idx = self.tts_provider_combo.findData(getattr(s, "tts_provider", "sapi"))
        self.tts_provider_combo.setCurrentIndex(p_idx if p_idx >= 0 else 0)
        el_key_saved = self.config.get_elevenlabs_api_key()
        self.el_api_key_edit.setText(el_key_saved)
        el_v_idx = self.el_voice_combo.findData(getattr(s, "elevenlabs_voice_id", "N2lVS1w4EtoT3dr4eOWO"))
        self.el_voice_combo.setCurrentIndex(el_v_idx if el_v_idx >= 0 else 0)
        el_m_idx = self.el_model_combo.findData(getattr(s, "elevenlabs_model_id", "eleven_multilingual_v2"))
        if el_m_idx >= 0:
            self.el_model_combo.setCurrentIndex(el_m_idx)
        else:
            self.el_model_combo.setCurrentText(getattr(s, "elevenlabs_model_id", "eleven_multilingual_v2"))
        if el_key_saved:
            if len(el_key_saved) == 64 and not el_key_saved.startswith(("sk_", "xi-")):
                self.el_status_lbl.setStyleSheet("color: #FF4D6D; font-weight: 600;")
                self.el_status_lbl.setText("Stored value is a Key ID, not a secret key (sk_...). Replace it with your ElevenLabs sk_ key.")
            else:
                self.el_status_lbl.setStyleSheet("color: #2EE59D;")
                self.el_status_lbl.setText("API key configured (click Test Connection to verify & load voices).")
        self._on_tts_provider_changed()

        self.tts_enabled_chk.setChecked(s.tts_enabled)
        self.rate_slider.setValue(s.tts_rate)
        self.vol_slider.setValue(s.tts_volume)
        self.wake_enabled_chk.setChecked(s.wake_word_enabled)
        self.wake_phrase_edit.setText(s.wake_word)
        self._refresh_vosk_status()

        is_idx = self.interface_style_combo.findData(getattr(s, "interface_style", "original"))
        self.interface_style_combo.blockSignals(True)
        self.interface_style_combo.setCurrentIndex(is_idx if is_idx >= 0 else 0)
        self.interface_style_combo.blockSignals(False)

        t_idx = self.theme_combo.findData(s.theme)
        self.theme_combo.setCurrentIndex(t_idx if t_idx >= 0 else 0)
        q_idx = self.quality_combo.findData(getattr(s, "visual_quality", "balanced"))
        self.quality_combo.setCurrentIndex(q_idx if q_idx >= 0 else 1)
        self.startup_chk.setChecked(s.start_with_windows)
        self.location_perm_chk.setChecked(getattr(s, "location_permission", False))
        self.location_city_edit.setText(getattr(s, "location_label", ""))

        self.chk_confirm_destructive.setChecked(s.confirm_destructive)
        self.chk_confirm_bulk.setChecked(s.confirm_bulk_operations)
        self.chk_confirm_overwrite.setChecked(s.confirm_overwrite)
        self.chk_confirm_screenshot.setChecked(s.confirm_screenshot)
        self.chk_confirm_close.setChecked(s.confirm_app_close)
        self.chk_vision_permission.setChecked(getattr(s, "vision_require_permission", True))
        self.chk_vision_redact.setChecked(getattr(s, "vision_privacy_redaction", True))
        self.chk_vision_confirm_sensitive.setChecked(getattr(s, "vision_confirm_sensitive_actions", True))

        self.dirs_list.clear()
        for d in s.allowed_directories:
            self.dirs_list.addItem(d)

    def _apply_ai_fields_to_config(self) -> None:
        s = self.config.settings
        prov = str(self.provider_combo.currentData() or "openai")
        key = self.config._clean_secret(self.api_key_edit.text())
        s.api_provider = prov
        s.api_base_url = self.base_url_edit.text().strip() or PROVIDER_PRESETS.get(prov, {}).get(
            "base_url", "https://api.openai.com/v1"
        )
        s.model = self.model_combo.currentText().strip() or PROVIDER_PRESETS.get(prov, {}).get(
            "default_model", "gpt-4o-mini"
        )
        s.vision_model = self.vision_model_edit.text().strip()
        s.vision_quality = str(self.vision_quality_combo.currentData() or "balanced")
        s.sarcasm_level = "spicy"
        self.config.set_api_key(key, provider=prov)

    def save_settings(self) -> None:
        self._apply_ai_fields_to_config()
        s = self.config.settings

        s.mic_device_index = self.mic_combo.currentData()
        s.mic_device_name = self.mic_combo.currentText()
        self._apply_tts_fields_to_config_and_engine()
        s.wake_word_enabled = self.wake_enabled_chk.isChecked()
        s.wake_word = self.wake_phrase_edit.text().strip() or "hey rocket"

        new_style = str(self.interface_style_combo.currentData() or "original")
        if new_style not in ("original", "holographic_desktop"):
            new_style = "original"
        style_updated = new_style != getattr(s, "interface_style", "original")
        s.interface_style = new_style

        new_theme = str(self.theme_combo.currentData() or "rocket_cyber_cyan")
        theme_updated = new_theme != s.theme
        s.theme = new_theme

        new_quality = str(self.quality_combo.currentData() or "balanced")
        quality_updated = new_quality != getattr(s, "visual_quality", "balanced")
        s.visual_quality = new_quality
        s.location_permission = self.location_perm_chk.isChecked()
        s.location_label = self.location_city_edit.text().strip()

        if s.start_with_windows != self.startup_chk.isChecked():
            ok, msg = set_windows_startup(self.startup_chk.isChecked())
            if ok:
                s.start_with_windows = self.startup_chk.isChecked()
            else:
                QMessageBox.warning(self, "Startup Setting", f"Could not update startup registry: {msg}")

        s.confirm_destructive = self.chk_confirm_destructive.isChecked()
        s.confirm_bulk_operations = self.chk_confirm_bulk.isChecked()
        s.confirm_overwrite = self.chk_confirm_overwrite.isChecked()
        s.confirm_screenshot = self.chk_confirm_screenshot.isChecked()
        s.confirm_app_close = self.chk_confirm_close.isChecked()
        s.vision_require_permission = self.chk_vision_permission.isChecked()
        s.vision_privacy_redaction = self.chk_vision_redact.isChecked()
        s.vision_confirm_sensitive_actions = self.chk_vision_confirm_sensitive.isChecked()

        dirs = [self.dirs_list.item(i).text() for i in range(self.dirs_list.count())]
        if dirs:
            s.allowed_directories = dirs

        self.config.save_settings()
        self._apply_tts_fields_to_config_and_engine()

        if style_updated:
            self.interface_style_changed.emit(new_style)
        if theme_updated:
            self.theme_changed.emit(new_theme)
        if quality_updated:
            self.visual_quality_changed.emit(new_quality)
        self.settings_applied.emit()

    # --- Tab 6: Self-Diagnostics & Benchmarks ------------------------------------

    def _build_diagnostics_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(10)

        btn_row = QHBoxLayout()
        self.run_diag_btn = QPushButton("Run System Diagnostics")
        self.run_diag_btn.setObjectName("PrimaryButton")
        self.run_diag_btn.clicked.connect(self._run_diagnostics)

        self.run_bench_btn = QPushButton("Run Intelligence Benchmark")
        self.run_bench_btn.clicked.connect(self._run_benchmark)

        btn_row.addWidget(self.run_diag_btn)
        btn_row.addWidget(self.run_bench_btn)
        btn_row.addStretch(1)
        lay.addLayout(btn_row)

        self.diag_output = QTextEdit()
        self.diag_output.setReadOnly(True)
        self.diag_output.setPlaceholderText("Click 'Run System Diagnostics' to inspect all Rocket subsystems.")
        self.diag_output.setStyleSheet("font-family: Consolas, monospace; font-size: 12px;")
        lay.addWidget(self.diag_output, 1)
        return w

    def _run_diagnostics(self) -> None:
        from core.diagnostics import DiagnosticsEngine

        eng = DiagnosticsEngine()
        items = eng.run_all(
            config=self.config,
            memory=self.memory,
            tools=getattr(self.ai_engine, "tools", None),
            tts=self.tts,
            stt=self.stt,
            check_network=False,
        )
        self.diag_output.setPlainText(eng.format_report(items))

    def _run_benchmark(self) -> None:
        from core.benchmark import IntelligenceBenchmark

        bench_file = self.config.db_path.parent / "benchmarks.json"
        rep = IntelligenceBenchmark().run(record_path=bench_file)
        lines = [
            f"Benchmark Run @ {rep['timestamp']}",
            f"Score: {rep['passed']}/{rep['total']} ({rep['accuracy_pct']}%) in {rep['elapsed_ms']} ms",
            "",
        ]
        for d in rep["details"]:
            lines.append(f"[{'PASS' if d['ok'] else 'FAIL'}] {d['name']}")
        self.diag_output.setPlainText("\n".join(lines))
        QMessageBox.information(self, "Rocket Raccoon", "Settings saved and applied.")
