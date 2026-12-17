"""Headless-safe PySide6 Command Centre UI smoke, responsiveness, and resource check."""

from __future__ import annotations

import json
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

    def test_interface_style_persistence_and_live_switching(self) -> None:
        """Verify fresh-install default, corrupted fallback, live non-disruptive switching & restart restore."""
        app = QApplication.instance() or QApplication([])
        tmp = Path(tempfile.mkdtemp(prefix="rocket_holo_ui_"))
        try:
            def _make_win(cfg: ConfigManager):
                mem = MemoryStore(cfg.db_path)
                conv = ConversationManager(mem)
                pers = PersonalityEngine()
                reg = ToolRegistry(cfg, mem)
                ai = AIEngine(cfg, mem, conv, pers, reg)
                tts = TextToSpeechEngine()
                stt = SpeechToTextEngine(cfg)
                wake = WakeWordListener(cfg, stt)
                w = RocketMainWindow(
                    config=cfg,
                    memory=mem,
                    conversation=conv,
                    personality=pers,
                    tools=reg,
                    ai_engine=ai,
                    tts=tts,
                    stt=stt,
                    wake_listener=wake,
                )
                return w

            # 1. Fresh install defaults cleanly to Original Interface
            cfg1 = ConfigManager(app_root=tmp)
            self.assertEqual(cfg1.settings.interface_style, "original")
            w1 = _make_win(cfg1)
            w1.show()
            app.processEvents()
            self.assertTrue(w1.isVisible())
            self.assertFalse(w1.holo_desktop_view.isVisible())
            self.assertEqual(w1.settings_view.interface_style_combo.currentData(), "original")
            self.assertTrue(w1.home_view.orb._timer.isActive())
            self.assertFalse(w1.holo_desktop_view.orb._timer.isActive())

            # Verify transparent overlay window flags & genuine alpha transparency (no fake desktop chrome)
            from PySide6.QtCore import Qt as _Qt
            holo = w1.holo_desktop_view
            self.assertTrue(holo.testAttribute(_Qt.WA_TranslucentBackground))
            self.assertTrue(bool(holo.windowFlags() & _Qt.FramelessWindowHint))
            self.assertFalse(hasattr(holo, "taskbar"))
            self.assertFalse(hasattr(holo, "LEFT_ICONS"))
            self.assertFalse(holo.hover_controls.isVisible())

            # Seed conversation state before switching
            w1._broadcast_append("user", "Status check")
            w1._broadcast_append("assistant", "All systems nominal, boss.")
            app.processEvents()

            # 2. Select Rocket Holographic Desktop via Settings Appearance dropdown -> immediate switch + persist
            idx_holo = w1.settings_view.interface_style_combo.findData("holographic_desktop")
            self.assertGreaterEqual(idx_holo, 0)
            w1.settings_view.interface_style_combo.setCurrentIndex(idx_holo)
            app.processEvents()

            self.assertFalse(w1.isVisible())
            self.assertTrue(holo.isVisible())
            self.assertFalse(w1.home_view.orb._timer.isActive())
            self.assertTrue(holo.orb._timer.isActive())
            self.assertEqual(cfg1.settings.interface_style, "holographic_desktop")
            # Conversation content stays intact across switch
            self.assertIn("All systems nominal", holo.current_response_label.text())

            # Verify corner pixel of transparent overlay has alpha == 0
            snap_img = holo.grab().toImage()
            self.assertEqual(snap_img.pixelColor(2, 2).alpha(), 0)
            self.assertGreater(snap_img.pixelColor(snap_img.width() // 2, snap_img.height() // 2).alpha(), 180)

            # Exercise Holographic Desktop states & Viseme sync
            holo.set_status("Speaking")
            holo.orb.set_speech_viseme(0.85, 0.1, 0.4, 0.0, 0.9)
            for _ in range(4):
                holo.orb._tick()
            self.assertGreater(holo.orb._mouth_open, 0.45)
            w1.close()
            app.processEvents()

            # 3. Simulate app restart -> Rocket Holographic Desktop is restored automatically
            cfg2 = ConfigManager(app_root=tmp)
            self.assertEqual(cfg2.settings.interface_style, "holographic_desktop")
            w2 = _make_win(cfg2)
            w2.show()
            app.processEvents()
            self.assertFalse(w2.isVisible())
            self.assertTrue(w2.holo_desktop_view.isVisible())
            self.assertEqual(w2.settings_view.interface_style_combo.currentData(), "holographic_desktop")

            # 4. Switch back to Original Interface via Settings -> switches & persists cleanly
            idx_orig = w2.settings_view.interface_style_combo.findData("original")
            w2.settings_view.interface_style_combo.setCurrentIndex(idx_orig)
            app.processEvents()
            self.assertTrue(w2.isVisible())
            self.assertFalse(w2.holo_desktop_view.isVisible())
            w2.close()
            app.processEvents()

            cfg3 = ConfigManager(app_root=tmp)
            self.assertEqual(cfg3.settings.interface_style, "original")

            # 5. Corrupted/invalid interface_style in settings.json safely falls back to original
            raw = json.loads(cfg3.settings_path.read_text(encoding="utf-8"))
            raw["interface_style"] = "broken_unknown_theme"
            cfg3.settings_path.write_text(json.dumps(raw), encoding="utf-8")
            cfg4 = ConfigManager(app_root=tmp)
            self.assertEqual(cfg4.settings.interface_style, "original")

            cfg4.settings_path.write_text("{corrupt_json", encoding="utf-8")
            cfg5 = ConfigManager(app_root=tmp)
            self.assertEqual(cfg5.settings.interface_style, "original")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_realistic_lipsync_emotions_and_idle_closure(self) -> None:
        from PySide6.QtWidgets import QApplication
        from ui.holographic_desktop import HolographicDesktopStage
        from ui.orb_widget import AssistantOrbWidget
        from ui.rocket_rig import VISEME_SHAPES
        from voice.text_to_speech import build_phoneme_timeline, classify_speech_emotion

        app = QApplication.instance() or QApplication([])
        self.assertEqual(classify_speech_emotion("Hahaha, that was hilarious!"), "laughing")
        self.assertEqual(classify_speech_emotion("Oh, brilliant. Obviously genius."), "sarcastic")
        self.assertEqual(classify_speech_emotion("Something's broken and crashed!"), "angry")
        self.assertEqual(classify_speech_emotion("Boom! Nailed it!"), "excited")
        self.assertEqual(classify_speech_emotion("Wait, which one do you mean?"), "confused")

        # Full sentence phoneme timeline covers distinct vowels, consonants & sentence pause
        tl = build_phoneme_timeline("Hello boss. Look at that, maybe open Chrome!")
        self.assertGreater(len(tl), 15)
        self.assertEqual(tl[-1][1], (0.0, 0.0, 0.0, 0.0, 0.05))

        for widget in (AssistantOrbWidget(), HolographicDesktopStage()):
            widget.resize(420, 420)
            widget.set_state("Idle")
            for _ in range(10):
                widget._tick()
            self.assertEqual(widget._mouth_open, 0.0)

            # Exercise all 8 visemes on the layered 2D rig
            widget.set_state("Speaking")
            for vname in ("AA", "EE", "OO", "FF", "MBP", "TH", "L", "REST"):
                widget.rig.set_named_viseme(vname)
                for _ in range(5):
                    widget._tick()
                if vname == "AA":
                    self.assertGreater(widget.rig.mouth_open, 0.70)
                    self.assertGreater(widget.rig.muzzle_flare, 0.20)
                elif vname == "EE":
                    self.assertGreater(widget.rig.spread_x, 0.40)
                elif vname == "OO":
                    self.assertLess(widget.rig.spread_x, -0.35)
                elif vname == "MBP":
                    self.assertLess(widget.rig.mouth_open, 0.12)
                    self.assertGreater(widget.rig.pressed, 0.70)
                elif vname == "TH":
                    self.assertGreater(widget.rig.tongue, 0.40)

            # Laughing animation: eye squint + jaw bursts + render cleanly
            import time as _tm
            widget.set_emotion("laughing")
            widget.rig.last_viseme_at = 0.0
            for _ in range(10):
                widget.rig._step_tick_prev = _tm.monotonic() - 0.03
                widget._tick()
            self.assertGreater(widget.rig.squint, 0.25)
            self.assertGreater(widget.rig.mouth_open, 0.25)

            # Sarcastic expression: asymmetric brows + render offscreen pixmap
            widget.set_emotion("sarcastic")
            for _ in range(8):
                widget._tick()
            snap = widget.grab()
            self.assertFalse(snap.isNull())

            # Stop speaking -> returns cleanly to closed idle
            widget.set_state("Idle")
            widget.set_emotion("neutral")
            for _ in range(15):
                widget._tick()
            self.assertEqual(widget._mouth_open, 0.0)
            self.assertEqual(widget.rig._FB_MOUTH, (0.472, 0.344))
            self.assertEqual(widget.rig.head_nod_y, 0.0)
            widget.close()
        app.processEvents()

    def test_autonomous_idle_walking_and_boundaries(self) -> None:
        import time as _t
        from PySide6.QtWidgets import QApplication
        from ui.holographic_desktop import HolographicDesktopStage
        from ui.orb_widget import AssistantOrbWidget

        app = QApplication.instance() or QApplication([])
        for widget in (AssistantOrbWidget(), HolographicDesktopStage()):
            widget.resize(440, 440)
            rig = widget.rig
            self.assertEqual(rig.behavior, "REST")
            self.assertGreaterEqual(rig._behavior_duration, 20.0)

            # Non-repeating behavior selection
            rig._last_behavior = "CIRCULAR_WALK"
            picks = {rig._pick_next_behavior() for _ in range(12)}
            self.assertNotIn("CIRCULAR_WALK", picks)

            # Natural contoured blinking (slow asymmetric blink)
            rig.trigger_blink("slow")
            rig.blink_started_at = _t.monotonic() - 0.12
            widget._tick()
            self.assertGreater(rig.blink_l, 0.25)

            # Exercise WALK_LEFT & CIRCULAR_WALK: bounded within stage and steps feet
            for bname in ("WALK_LEFT", "CIRCULAR_WALK", "IDLE", "LOOK_AROUND"):
                rig.trigger_behavior(bname, duration=2.0)
                rig._behavior_started_at = _t.monotonic() - 0.50
                for _ in range(10):
                    rig._step_tick_prev = _t.monotonic() - 0.03
                    widget._tick()
                self.assertLessEqual(abs(rig.walk_x), 0.10)
                self.assertLessEqual(abs(rig.walk_y), 0.03)
                if bname in ("WALK_LEFT", "CIRCULAR_WALK"):
                    self.assertGreater(rig.walk_blend, 0.05)

            # Priority 1 (Speaking) smoothly overrides wandering via RETURN_TO_POSITION -> REST without breaking lip-sync
            widget.set_state("Speaking")
            rig.set_named_viseme("AA")
            for _ in range(12):
                rig._step_tick_prev = _t.monotonic() - 0.03
                widget._tick()
            self.assertIn(rig.behavior, ("RETURN_TO_POSITION", "REST"))
            self.assertGreater(rig.mouth_open, 0.70)
            self.assertFalse(widget.grab().isNull())
            widget.close()
        app.processEvents()

    def test_universal_writing_and_studio_editor(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from core.writing import detect_writing_request
        from ui.writing_widget import WritingStudioWidget

        app = QApplication.instance() or QApplication([])

        # 1. Detector covers diverse writing genres and ignores PC/file commands
        for q in (
            "Rocket, write an email to my teacher asking for leave.",
            "Write a story about a superhero.",
            "Write this in simple English.",
            "Draft a formal report on solar energy.",
            "Write a short Instagram caption for my sunset photo.",
        ):
            self.assertIsNotNone(detect_writing_request(q), f"Should detect writing: {q}")
        self.assertIsNone(detect_writing_request("open Chrome"))
        self.assertIsNone(detect_writing_request("create a folder named Gaming"))

        # 2. Offline draft & Online LLM Universal Writing mode (max_tokens=2200, no web_search)
        tmp = Path(tempfile.mkdtemp(prefix="rocket_write_"))
        try:
            cfg = ConfigManager(app_root=tmp)
            mem = MemoryStore(cfg.db_path)
            conv = ConversationManager(mem)
            pers = PersonalityEngine()
            tools = ToolRegistry(cfg, mem)
            ai = AIEngine(cfg, mem, conv, pers, tools)
            tts = TextToSpeechEngine()
            stt = SpeechToTextEngine(cfg)
            wake = WakeWordListener(cfg, stt)

            off = ai.process_message("Rocket, write an email to my teacher asking for leave.")
            self.assertTrue(bool(off.writing_content))
            self.assertIn("Dear Teacher", off.writing_content)
            self.assertNotIn("web_search", off.used_tools)

            # Online writing uses max_tokens=2200 & UNIVERSAL WRITING MODE
            cfg.settings.api_provider = "openai"
            cfg.set_api_key("sk-test-writing-123456")
            captured_kwargs = {}

            def fake_chat(_client, **kwargs):
                captured_kwargs.update(kwargs)
                return SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            message=SimpleNamespace(
                                content="Subject: Leave Request\n\nDear Teacher,\n\nPlease grant me leave tomorrow.\n\nSincerely,\n[Your Name]",
                                tool_calls=[],
                            )
                        )
                    ]
                )

            with patch.object(ai, "_create_chat_completion", side_effect=fake_chat):
                on_resp = ai.process_message("Write a formal email to my teacher asking for leave.")
            self.assertEqual(captured_kwargs.get("max_tokens"), 2200)
            self.assertIn("UNIVERSAL WRITING MODE", captured_kwargs["messages"][0]["content"])
            self.assertIn("Dear Teacher", on_resp.writing_content)

            # 3. WritingStudioWidget: set_document, Select All, Copy, Regenerate, Export
            win = RocketMainWindow(cfg, mem, conv, pers, tools, ai, tts, stt, wake)
            win.show()
            win.open_command_overlay("writing")
            self.assertIs(win.overlay_stack.currentWidget(), win.writing_view)

            ws: WritingStudioWidget = win.writing_view
            ws.set_document("Leave Email", "Write a leave email", on_resp.writing_content)
            self.assertIn("Dear Teacher", ws.editor.toPlainText())
            ws.select_all_text()
            ws.copy_text()
            self.assertIn("Dear Teacher", app.clipboard().text())

            regen_calls = []
            ws.regenerate_requested.connect(lambda p: regen_calls.append(p))
            ws.btn_shorter.click()
            self.assertEqual(len(regen_calls), 1)
            self.assertIn("short", regen_calls[0].lower())

            out_file = tmp / "exported_email.txt"
            self.assertTrue(ws.export_document(str(out_file)))
            self.assertIn("Dear Teacher", out_file.read_text(encoding="utf-8"))

            win.close()
            tts.shutdown()
            mem.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
