"""Rocket Raccoon — Personal Desktop AI Assistant entry point."""

from __future__ import annotations

import ctypes
import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from core.ai_engine import AIEngine
from core.config import ConfigManager
from core.conversation import ConversationManager
from core.memory import MemoryStore
from core.personality import PersonalityEngine
from core.vision_service import RocketVisionService
from tools.registry import ToolRegistry
from ui.main_window import RocketMainWindow
from voice.speech_to_text import SpeechToTextEngine
from voice.text_to_speech import TextToSpeechEngine
from voice.wake_word import WakeWordListener


def _set_windows_app_id() -> None:
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "RocketRaccoon.PersonalDesktopAssistant.1.0"
            )
        except Exception:
            pass


def main() -> int:
    _set_windows_app_id()
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setAttribute(Qt.AA_UseHighDpiPixmaps, True) if hasattr(Qt, "AA_UseHighDpiPixmaps") else None
    app.setApplicationName("Rocket Raccoon")
    app.setOrganizationName("RocketRaccoon")

    config = ConfigManager()
    memory = MemoryStore(config.db_path)
    conversation = ConversationManager(memory, max_history=config.settings.max_history_messages)
    personality = PersonalityEngine(sarcasm_level=config.settings.sarcasm_level)
    tools = ToolRegistry(config, memory)
    vision_service = RocketVisionService(config, tools)
    ai_engine = AIEngine(config, memory, conversation, personality, tools, vision_service=vision_service)

    tts = TextToSpeechEngine()
    tts.configure(
        rate=config.settings.tts_rate,
        volume=config.settings.tts_volume,
        voice_id=config.settings.tts_voice_id,
        provider=getattr(config.settings, "tts_provider", "sapi"),
        elevenlabs_api_key=config.get_elevenlabs_api_key(),
        elevenlabs_voice_id=getattr(config.settings, "elevenlabs_voice_id", "N2lVS1w4EtoT3dr4eOWO"),
        elevenlabs_model_id=getattr(config.settings, "elevenlabs_model_id", "eleven_multilingual_v2"),
    )
    stt = SpeechToTextEngine(config)
    wake_listener = WakeWordListener(config, stt)

    window = RocketMainWindow(
        config=config,
        memory=memory,
        conversation=conversation,
        personality=personality,
        tools=tools,
        ai_engine=ai_engine,
        tts=tts,
        stt=stt,
        wake_listener=wake_listener,
        vision_service=vision_service,
    )
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
