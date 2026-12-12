"""Integration tests for Windows SAPI TTS, microphone discovery, app discovery, screenshot, and UI chat flow."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import psutil
from PySide6.QtWidgets import QApplication

from core.ai_engine import AIEngine
from core.config import ConfigManager
from core.conversation import ConversationManager
from core.memory import MemoryStore
from core.personality import PersonalityEngine
from tools.registry import ToolRegistry
from ui.main_window import RocketMainWindow
from voice.microphone import list_input_devices
from voice.speech_to_text import SpeechToTextEngine
from voice.text_to_speech import TextToSpeechEngine
from voice.wake_word import WakeWordListener


class RocketIntegrationTest(unittest.TestCase):
    def test_tts_and_microphone_discovery(self) -> None:
        tts = TextToSpeechEngine()
        try:
            self.assertTrue(tts.is_available)
            voices = tts.list_voices()
            self.assertGreaterEqual(len(voices), 1)
            tts.configure(rate=1, volume=0)
        finally:
            tts.shutdown()

        # Microphone listing should return a list without crashing even if empty
        mics = list_input_devices()
        self.assertIsInstance(mics, list)

    def test_app_discovery_and_screenshot_encode(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="rocket_int_"))
        try:
            config = ConfigManager(app_root=tmp)
            memory = MemoryStore(config.db_path)
            tools = ToolRegistry(config, memory)

            apps = tools.apps.discover_installed_apps()
            self.assertIsInstance(apps, dict)
            self.assertGreater(len(apps), 0)

            shot = tools.screenshot.capture(bypass_confirm=True)
            if shot["ok"]:
                self.assertTrue(Path(shot["path"]).exists())
                img_path = Path(shot["path"])
            else:
                # Non-interactive / locked Windows sessions block GDI BitBlt; verify graceful handling & vision encoder
                self.assertIn("error", shot)
                from PIL import Image

                img_path = tmp / "synthetic_screen.png"
                Image.new("RGB", (1920, 1080), (18, 21, 30)).save(img_path, format="PNG")

            data_uri = tools.screenshot.encode_image_for_vision(img_path)
            self.assertTrue(data_uri.startswith("data:image/jpeg;base64,"))
            memory.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_ui_send_message_and_memory_footprint(self) -> None:
        app = QApplication.instance() or QApplication([])
        tmp = Path(tempfile.mkdtemp(prefix="rocket_ui_int_"))
        try:
            config = ConfigManager(app_root=tmp)
            memory = MemoryStore(config.db_path)
            conversation = ConversationManager(memory)
            personality = PersonalityEngine()
            tools = ToolRegistry(config, memory)
            ai_engine = AIEngine(config, memory, conversation, personality, tools)
            tts = TextToSpeechEngine()
            stt = SpeechToTextEngine(config)
            wake = WakeWordListener(config, stt)

            win = RocketMainWindow(
                config=config,
                memory=memory,
                conversation=conversation,
                personality=personality,
                tools=tools,
                ai_engine=ai_engine,
                tts=tts,
                stt=stt,
                wake_listener=wake,
            )
            win.show()
            win.apply_theme("nebula_blue")
            win.home_view.input_box.setText("How much free storage do I have?")
            win.home_view._on_send_clicked()

            # Process events until worker finishes
            for _ in range(40):
                app.processEvents()
                if win._worker and not win._worker.isRunning():
                    break
                import time
                time.sleep(0.05)
            app.processEvents()

            self.assertIn("GB", win.home_view.current_response_label.text())
            rss_mb = psutil.Process().memory_info().rss / (1024 * 1024)
            self.assertLess(rss_mb, 400.0, msg=f"Unexpected high RSS memory: {rss_mb:.1f} MB")
            win.close()
            app.processEvents()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
