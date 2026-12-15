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

    def test_elevenlabs_tts_settings_encryption_and_dual_provider(self) -> None:
        import json
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch
        from PySide6.QtWidgets import QLineEdit
        from ui.settings_window import SettingsView
        from voice.elevenlabs_tts import synthesize_elevenlabs_audio, test_elevenlabs_connection

        app = QApplication.instance() or QApplication([])
        tmp = Path(tempfile.mkdtemp(prefix="rocket_el_tts_"))
        try:
            cfg = ConfigManager(app_root=tmp)
            mem = MemoryStore(cfg.db_path)
            conv = ConversationManager(mem)
            pers = PersonalityEngine()
            tools = ToolRegistry(cfg, mem)
            ai = AIEngine(cfg, mem, conv, pers, tools)
            tts = TextToSpeechEngine()
            stt = SpeechToTextEngine(cfg)

            sv = SettingsView(cfg, mem, conv, ai, tts, stt)
            sv.show()
            sv.tabs.setCurrentIndex(1)  # Voice & Speech tab
            app.processEvents()

            # 1. Default provider is Existing Voice Engine (sapi)
            self.assertEqual(sv.tts_provider_combo.currentData(), "sapi")
            self.assertEqual(sv.tts_provider_combo.itemText(0), "Existing Voice Engine")
            self.assertEqual(sv.tts_provider_combo.itemText(1), "ElevenLabs")
            self.assertFalse(sv.elevenlabs_panel.isVisible())
            self.assertEqual(sv.el_api_key_edit.echoMode(), QLineEdit.Password)

            # 2. Switch to ElevenLabs -> displays key, show/hide, save, test, status, voice, model
            el_idx = sv.tts_provider_combo.findData("elevenlabs")
            sv.tts_provider_combo.setCurrentIndex(el_idx)
            app.processEvents()
            self.assertTrue(sv.elevenlabs_panel.isVisible())
            self.assertFalse(sv.sapi_panel.isVisible())

            # Toggle Show/Hide API key
            sv.el_show_key_btn.setChecked(True)
            app.processEvents()
            self.assertEqual(sv.el_api_key_edit.echoMode(), QLineEdit.Normal)
            self.assertEqual(sv.el_show_key_btn.text(), "Hide API Key")
            sv.el_show_key_btn.setChecked(False)
            app.processEvents()
            self.assertEqual(sv.el_api_key_edit.echoMode(), QLineEdit.Password)

            # Save API key via DPAPI (never in settings.json plaintext or logs)
            fake_key = "xi-test-elevenlabs-secret-key-987654"
            sv.el_api_key_edit.setText(fake_key)
            sv._save_elevenlabs_key()
            self.assertEqual(cfg.get_elevenlabs_api_key(), fake_key)
            self.assertNotIn(fake_key, cfg.settings_path.read_text(encoding="utf-8") if cfg.settings_path.exists() else "")

            # Verify log redaction masks xi- keys & DPAPI secrets
            import logging
            from core.config import SecretRedactingFilter

            self.assertIn(fake_key, cfg.get_all_secrets())
            flt = SecretRedactingFilter(cfg.get_all_secrets)
            rec = logging.LogRecord("rocket_raccoon", logging.INFO, "", 0, "Leak check: %s", (fake_key,), None)
            flt.filter(rec)
            self.assertNotIn(fake_key, rec.getMessage())
            self.assertIn("***REDACTED***", rec.getMessage())

            # 3. Mocked ElevenLabs Test Connection fetches voices + models cleanly
            mock_voices_resp = SimpleNamespace(
                status_code=200,
                json=lambda: {"voices": [{"voice_id": "v_rocket_01", "name": "Rocket Test", "category": "cloned"}]},
            )
            mock_models_resp = SimpleNamespace(
                status_code=200,
                json=lambda: [{"model_id": "eleven_flash_v2_5", "name": "Eleven Flash v2.5", "can_do_text_to_speech": True}],
            )
            fake_client = MagicMock()
            fake_client.__enter__.return_value = fake_client
            fake_client.get.side_effect = [mock_voices_resp, mock_models_resp]
            with patch("voice.elevenlabs_tts.httpx.Client", return_value=fake_client):
                conn = test_elevenlabs_connection(fake_key)
            self.assertTrue(conn["ok"])
            sv._on_elevenlabs_test_done(conn)
            app.processEvents()
            self.assertIn("Connected", sv.el_status_lbl.text())
            self.assertGreaterEqual(sv.el_voice_combo.findData("v_rocket_01"), 0)
            sv.el_voice_combo.setCurrentIndex(sv.el_voice_combo.findData("v_rocket_01"))
            sv.el_model_combo.setCurrentIndex(sv.el_model_combo.findData("eleven_flash_v2_5"))
            sv._apply_tts_fields_to_config_and_engine()
            cfg.save_settings()

            # 4. Persistence across restart restores provider + key + voice + model cleanly
            cfg2 = ConfigManager(app_root=tmp)
            self.assertEqual(cfg2.settings.tts_provider, "elevenlabs")
            self.assertEqual(cfg2.settings.elevenlabs_voice_id, "v_rocket_01")
            self.assertEqual(cfg2.settings.elevenlabs_model_id, "eleven_flash_v2_5")
            self.assertEqual(cfg2.get_elevenlabs_api_key(), fake_key)

            # 5. Synthesize speech (PCM_22050 + 403 -> MP3 fallback) & RMS mouth sync
            pcm_sample = b"\x00\x20" * 1800
            fake_post_client = MagicMock()
            fake_post_client.__enter__.return_value = fake_post_client
            fake_post_client.post.side_effect = [
                SimpleNamespace(status_code=403, content=b"", text="pcm tier"),
                SimpleNamespace(status_code=200, content=b"ID3_FAKE_MP3"),
            ]
            with patch("voice.elevenlabs_tts.httpx.Client", return_value=fake_post_client):
                aud = synthesize_elevenlabs_audio(fake_key, "v_rocket_01", "eleven_flash_v2_5", "Hello boss")
            self.assertTrue(aud["ok"])
            self.assertEqual(aud["format"], "mp3")

            mouth_events = []
            tts.set_viseme_callback(lambda oy, sx, th, pr, en: mouth_events.append((oy, en)))
            tts.configure(
                provider="elevenlabs",
                elevenlabs_api_key=fake_key,
                elevenlabs_voice_id="v_rocket_01",
                elevenlabs_model_id="eleven_flash_v2_5",
            )
            with patch(
                "voice.elevenlabs_tts.synthesize_elevenlabs_audio",
                return_value={"ok": True, "format": "pcm_22050", "sample_rate": 22050, "audio": pcm_sample},
            ), patch(
                "voice.elevenlabs_tts.play_pcm_blocking",
                side_effect=lambda *a, **kw: (kw["on_chunk"](0.04, 0.72), True)[1],
            ):
                tts.speak("Rocket online!")
                for _ in range(30):
                    app.processEvents()
                    if any(oy > 0.3 for oy, _ in mouth_events):
                        break
                    import time as _t
                    _t.sleep(0.03)
            self.assertTrue(any(oy > 0.3 for oy, _ in mouth_events), f"Expected open mouth viseme in {mouth_events}")

            # 6. Switching back to Existing Voice Engine leaves SAPI intact
            sapi_idx = sv.tts_provider_combo.findData("sapi")
            sv.tts_provider_combo.setCurrentIndex(sapi_idx)
            app.processEvents()
            sv._apply_tts_fields_to_config_and_engine()
            self.assertEqual(tts.provider, "sapi")
            self.assertTrue(sv.sapi_panel.isVisible())

            sv.close()
            tts.shutdown()
            mem.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
