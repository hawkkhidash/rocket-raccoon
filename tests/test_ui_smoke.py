"""Headless-safe PySide6 Command Centre UI smoke, responsiveness, and resource check."""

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
            app.processEvents()

            # Default screen MUST be the new Command Centre (index 0)
            self.assertEqual(win.root_stack.currentIndex(), 0)
            self.assertEqual(win.online_badge.lbl.text(), "● OFFLINE (LOCAL)")
            self.assertEqual(
                win.home_view.input_box.placeholderText(),
                "Awaiting orders... How can I help you?",
            )

            # Verify Left 3 panels + Right 3 panels & all 7 required Commands
            expected_cmds = [
                "tactical_scan",
                "open_apps",
                "control_system",
                "weapons_status",
                "get_information",
                "manage_files",
                "automate_tasks",
            ]
            for cmd_key in expected_cmds:
                self.assertIn(cmd_key, win.home_view.commands_panel.buttons)

            # Verify flat waveform in IDLE/silence and animated phase ONLY during speech/speaking
            wf = win.home_view.listening_panel
            p_idle0 = wf._phase
            wf.set_mode("IDLE")
            wf.set_audio_level(0.0)
            wf.advance_phase(0.2)
            self.assertEqual(wf._phase, p_idle0)  # Must stay flat straight line when idle
            wf.set_mode("LISTENING")
            wf.set_audio_level(0.0)
            wf._audio_level = 0.0
            wf.advance_phase(0.2)
            self.assertEqual(wf._phase, p_idle0)  # Flat when mic active but silent
            wf.set_audio_level(0.55)
            wf.advance_phase(0.2)
            self.assertGreater(wf._phase, p_idle0)  # Animates only when user actually speaks

            # Verify responsive geometry across desktop resolutions (no overlaps & Command Bar accessible)
            for rw, rh in [(1920, 1080), (1600, 900), (1366, 768), (1024, 600)]:
                win.resize(rw, rh)
                app.processEvents()
                lg = win.home_view.left_container.geometry()
                cg = win.home_view.center_stack.geometry()
                rg = win.home_view.right_container.geometry()
                bg = win.home_view.input_pill.geometry()
                self.assertLessEqual(lg.right(), cg.left() + 2)
                self.assertLessEqual(cg.right(), rg.left() + 2)
                self.assertTrue(win.home_view.input_pill.isVisible())
                self.assertLessEqual(bg.bottom(), win.home_view.height())

            # Exercise TACTICAL SCAN + every interactive overlay + return cleanly
            win._on_command_shortcut("tactical_scan")
            app.processEvents()
            self.assertIn("TACTICAL SCAN COMPLETE", win.home_view.current_response_label.text())

            for ov_key in (
                "open_apps",
                "control_system",
                "weapons_status",
                "get_information",
                "manage_files",
                "automate_tasks",
                "settings",
            ):
                win.open_command_overlay(ov_key)
                app.processEvents()
                self.assertEqual(win.root_stack.currentIndex(), 1)
                self.assertFalse(win.home_view.orb._timer.isActive())  # paused when overlay covers home
                win.close_overlay()
                app.processEvents()
                self.assertEqual(win.root_stack.currentIndex(), 0)
                self.assertTrue(win.home_view.orb._timer.isActive())

            # Exercise Viseme mouth shapes & 7 visual states
            orb = win.home_view.orb
            orb.set_state("Speaking")
            orb.set_speech_viseme(0.92, 0.05, 0.35, 0.0, 0.95)
            for _ in range(5):
                orb._tick()
            self.assertGreater(orb._mouth_open, 0.50)

            orb.set_speech_viseme(0.60, -0.40, 0.05, 0.0, 0.85)
            for _ in range(5):
                orb._tick()
            self.assertLess(orb._spread_x, -0.20)

            orb.set_speech_viseme(0.22, 0.32, 0.90, 0.0, 0.60)
            for _ in range(5):
                orb._tick()
            self.assertGreater(orb._teeth, 0.55)

            for st in ("Listening", "Thinking", "Executing", "Error", "Success", "Idle"):
                win.home_view.set_status(st)
                orb._tick()
                app.processEvents()
            self.assertEqual(orb._state, "Idle")

            # Visual quality presets ("low", "balanced", "high")
            for q in ("low", "high", "balanced"):
                win.apply_visual_quality(q)
                app.processEvents()
                self.assertEqual(orb._quality, q)
                self.assertEqual(win.stage_backdrop._quality, q)
                self.assertEqual(win.home_view.input_pill._quality, q)

            # Roast Armory toggle
            self.assertEqual(str(win.roast_btn.property("active")), "false")
            self.assertFalse(personality.roast_mode)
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
