"""Headless-safe PySide6 UI instantiation smoke test and resource check."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from core.ai_engine import AIEngine
from core.config import ConfigManager
from core.conversation import ConversationManager
from core.memory import MemoryStore
from core.personality import PersonalityEngine
from tools.registry import ToolRegistry
from ui.main_window import RocketMainWindow
from voice.speech_to_text import SpeechToTextEngine
from voice.text_to_speech import TextToSpeechEngine
from voice.wake_word import WakeWordListener


class RocketUISmokeTest(unittest.TestCase):
    def test_main_window_boots_cleanly_offline(self) -> None:
        app = QApplication.instance() or QApplication([])
        tmp = Path(tempfile.mkdtemp(prefix="rocket_ui_"))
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
            # Exercise switching across all 6 sidebar pages
            for idx in range(6):
                win._switch_page(idx)
                app.processEvents()

            self.assertEqual(win.stack.count(), 6)
            self.assertEqual(win.online_badge.text(), "● OFFLINE (LOCAL)")

            # Roast button defaults to blue (active=false), turns red (active=true) when engaged
            self.assertEqual(str(win.roast_btn.property("active")), "false")
            self.assertFalse(personality.roast_mode)
            # Exercise Viseme mouth shapes (A wide open, O rounded, E teeth spread, M pressed) & 6 visual states
            orb = win.home_view.orb
            orb.set_state("Speaking")
            orb.set_speech_viseme(0.92, 0.05, 0.35, 0.0, 0.95)  # A
            for _ in range(5):
                orb._tick()
            self.assertGreater(orb._mouth_open, 0.50)

            orb.set_speech_viseme(0.60, -0.40, 0.05, 0.0, 0.85)  # O/U rounded
            for _ in range(5):
                orb._tick()
            self.assertLess(orb._spread_x, -0.20)

            orb.set_speech_viseme(0.22, 0.32, 0.90, 0.0, 0.60)  # S/Z teeth
            for _ in range(5):
                orb._tick()
            self.assertGreater(orb._teeth, 0.55)

            for st in ("Listening", "Thinking", "Executing", "Error", "Idle"):
                win.home_view.set_status(st)
                orb._tick()
                app.processEvents()
            self.assertEqual(orb._state, "Idle")

            # Visual quality presets ("low", "balanced", "high") update stage, orb & pill + timer pauses on hide
            for q in ("low", "high", "balanced"):
                win.apply_visual_quality(q)
                app.processEvents()
                self.assertEqual(orb._quality, q)
                self.assertEqual(win.stage_backdrop._quality, q)
                self.assertEqual(win.home_view.input_pill._quality, q)

            win._switch_page(2)  # Hiding Home page pauses Orb animation timer cleanly
            app.processEvents()
            self.assertFalse(orb._timer.isActive())
            win._switch_page(0)
            app.processEvents()
            self.assertTrue(orb._timer.isActive())

            win._trigger_roast_mode()
            self.assertEqual(str(win.roast_btn.property("active")), "true")
            self.assertTrue(personality.roast_mode)
            win._trigger_roast_mode()
            self.assertEqual(str(win.roast_btn.property("active")), "false")
            self.assertFalse(personality.roast_mode)

            win.close()
            app.processEvents()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
