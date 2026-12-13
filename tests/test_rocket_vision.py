"""Comprehensive tests for Rocket Vision: UI button states, live capture, change detection, OCR/UIA, control & AI loop."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import PropertyMock, patch

from PIL import Image, ImageDraw, ImageFont

from core.ai_engine import AIEngine
from core.config import ConfigManager
from core.conversation import ConversationManager
from core.memory import MemoryStore
from core.personality import PersonalityEngine
from core.vision_service import (
    VISION_ACTIVE,
    VISION_ACTIVATING,
    VISION_ERROR,
    VISION_OFF,
    VISION_PAUSED,
    RocketVisionService,
    parse_vision_voice_command,
)
from tools.permissions import ConfirmationRequest
from tools.registry import ToolRegistry
from tools.screen_capture import (
    ScreenCaptureManager,
    compute_dhash,
    compute_frame_diff,
)
from tools.screen_inspector import redact_sensitive_text


class RocketVisionUnitAndLiveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="rocket_vision_test_"))
        self.config = ConfigManager(app_root=self.tmp / "app")
        self.config.settings.allowed_directories = [str(self.tmp)]
        self.config.set_api_key("")
        self.config.save_settings()

        self.memory = MemoryStore(self.config.db_path)
        self.conversation = ConversationManager(self.memory)
        self.personality = PersonalityEngine()
        self.tools = ToolRegistry(self.config, self.memory)
        self._test_hwnd: int = 0
        self._win32_thread: threading.Thread | None = None
        self._win32_stop = threading.Event()
        self.vision = RocketVisionService(self.config, self.tools)
        self.ai = AIEngine(
            self.config,
            self.memory,
            self.conversation,
            self.personality,
            self.tools,
            vision_service=self.vision,
        )

    def tearDown(self) -> None:
        self.vision.stop()
        self._destroy_test_win32_window()
        self.tools.screen_inspector.close()
        self.memory.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _destroy_test_win32_window(self) -> None:
        self._win32_stop.set()
        if self._test_hwnd:
            try:
                ctypes.windll.user32.PostMessageW(int(self._test_hwnd), 0x0010, 0, 0)  # WM_CLOSE
            except Exception:
                pass
        if self._win32_thread and self._win32_thread.is_alive():
            self._win32_thread.join(timeout=1.5)
        self._win32_thread = None
        self._test_hwnd = 0

    def _acquire_live_capture_source(self) -> tuple[str, str]:
        """Return monitor:1 when desktop BitBlt is active, else a real Win32 test window."""
        try:
            probe = self.tools.screen_capture.grab_frame("monitor:1", quality="low")
            probe.image.close()
            return "monitor:1", "Screen 1"
        except Exception:
            pass

        if not self._test_hwnd:
            ready = threading.Event()
            holder: dict[str, int] = {}
            self._win32_stop.clear()

            def _ui_loop() -> None:
                user32 = ctypes.User32 if hasattr(ctypes, "User32") else ctypes.WinDLL("user32", use_last_error=True)
                user32.CreateWindowExW.restype = wintypes.HWND
                user32.CreateWindowExW.argtypes = [
                    wintypes.DWORD,
                    wintypes.LPCWSTR,
                    wintypes.LPCWSTR,
                    wintypes.DWORD,
                    ctypes.c_int,
                    ctypes.c_int,
                    ctypes.c_int,
                    ctypes.c_int,
                    wintypes.HWND,
                    wintypes.HMENU,
                    wintypes.HINSTANCE,
                    wintypes.LPVOID,
                ]
                hinst = ctypes.windll.kernel32.GetModuleHandleW(None)
                hwnd = user32.CreateWindowExW(
                    0,
                    "STATIC",
                    "Download Update - Rocket Vision Live Target",
                    0x10000000 | 0x00CF0000,  # WS_VISIBLE | WS_OVERLAPPEDWINDOW
                    120,
                    120,
                    640,
                    380,
                    None,
                    None,
                    hinst,
                    None,
                )
                holder["err"] = ctypes.get_last_error() if not hwnd else 0
                holder["hwnd"] = int(hwnd or 0)
                if hwnd:
                    user32.ShowWindow(hwnd, 5)
                    user32.UpdateWindow(hwnd)
                ready.set()
                msg = wintypes.MSG()
                while not self._win32_stop.is_set() and hwnd:
                    ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                    if ret <= 0:
                        break
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
                if hwnd and user32.IsWindow(hwnd):
                    user32.DestroyWindow(hwnd)

            self._win32_thread = threading.Thread(target=_ui_loop, daemon=True)
            self._win32_thread.start()
            waited = ready.wait(timeout=5.0)
            self._test_hwnd = int(holder.get("hwnd", 0))
            if not waited or self._test_hwnd <= 0:
                self.fail(
                    f"Failed to create fallback Win32 window (waited={waited}, hwnd={self._test_hwnd}, err={holder.get('err')})"
                )

        return f"window:{self._test_hwnd}", "Rocket Vision Live Target"

    def test_01_voice_command_parsing_and_lifecycle(self) -> None:
        self.assertEqual(parse_vision_voice_command("Rocket, look at my screen."), "start")
        self.assertEqual(parse_vision_voice_command("Rocket, start screen vision."), "start")
        self.assertEqual(parse_vision_voice_command("Hey Rocket, stop watching my screen"), "stop")
        self.assertEqual(parse_vision_voice_command("Rocket, pause screen vision please"), "pause")
        self.assertEqual(parse_vision_voice_command("Rocket, resume screen vision"), "resume")
        self.assertIsNone(parse_vision_voice_command("Rocket, open Chrome"))

        resp_start = self.ai.process_message("Rocket, look at my screen.")
        self.assertEqual(resp_start.vision_action, "start")

        # Permission must be explicitly granted when vision_require_permission is True
        self.assertFalse(self.vision.start("monitor:1", permission_granted=False))
        self.assertEqual(self.vision.state, VISION_OFF)

    def test_02_change_detection_and_duplicate_elimination(self) -> None:
        base = Image.new("RGB", (640, 360), (15, 20, 35))
        d = ImageDraw.Draw(base)
        d.rectangle([40, 40, 240, 120], fill=(0, 180, 255))

        t1 = base.convert("L").resize((64, 36), Image.Resampling.BILINEAR).tobytes()
        d_same = compute_frame_diff(t1, t1)
        self.assertEqual(d_same, (0.0, 0.0))

        # Localized popup inside one quadrant
        popup = base.copy()
        dp = ImageDraw.Draw(popup)
        dp.rectangle([460, 240, 620, 340], fill=(255, 60, 80))
        t2 = popup.convert("L").resize((64, 36), Image.Resampling.BILINEAR).tobytes()
        g_diff, max_blk = compute_frame_diff(t1, t2)
        self.assertGreater(max_blk, 0.08)
        self.assertLess(g_diff, 0.10)

        # Full scene change
        scene = Image.new("RGB", (640, 360), (240, 240, 245))
        t3 = scene.convert("L").resize((64, 36), Image.Resampling.BILINEAR).tobytes()
        g_scene, _ = compute_frame_diff(t1, t3)
        self.assertGreater(g_scene, 0.5)

        self.assertNotEqual(compute_dhash(base), compute_dhash(scene))

    def test_03_privacy_redaction_and_password_masking(self) -> None:
        raw_ocr = "Login User: alice Password: SuperSecret123 sk-1234567890abcdefg"
        redacted = redact_sensitive_text(raw_ocr)
        self.assertNotIn("SuperSecret123", redacted)
        self.assertNotIn("sk-1234567890abcdefg", redacted)
        self.assertIn("***REDACTED***", redacted)

        self.assertTrue(self.tools.screen_inspector.is_window_sensitive("Windows Security", "CredentialUIBroker.exe"))
        self.assertTrue(self.tools.screen_inspector.is_window_sensitive("Bitwarden Vault", "bitwarden.exe"))
        self.assertFalse(self.tools.screen_inspector.is_window_sensitive("Downloads - File Explorer", "explorer.exe"))

        # Verify pixel masking draws dark redaction rectangle over password box
        img = Image.new("RGB", (800, 600), (240, 240, 240))
        frame = self.tools.screen_capture.grab_frame("monitor:1", quality="low") if False else None
        from tools.screen_capture import CapturedFrame

        dummy_frame = CapturedFrame(
            frame_id=1,
            timestamp=time.monotonic(),
            source_id="monitor:1",
            source_label="Screen 1",
            origin_x=0,
            origin_y=0,
            raw_width=800,
            raw_height=600,
            scaled_width=800,
            scaled_height=600,
            dpi_scale=1.0,
            image=img,
            thumb_bytes=b"",
            dhash=0,
        )
        masked = ScreenCaptureManager.apply_privacy_masks(dummy_frame, [(100, 100, 300, 140)])
        px = masked.getpixel((200, 120))
        self.assertLess(px[0], 40)
        self.assertLess(px[1], 40)
        masked.close()
        img.close()

    def test_04_winrt_ocr_reads_error_dialog_text(self) -> None:
        img = Image.new("RGB", (760, 220), (245, 245, 248))
        d = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("segoeui.ttf", 28)
        except Exception:
            try:
                font = ImageFont.load_default(size=24)
            except Exception:
                font = ImageFont.load_default()
        d.text((28, 36), "Error 0x80070005: Access Denied", fill=(10, 10, 15), font=font)
        d.text((28, 104), "Click Retry or Cancel to continue", fill=(20, 20, 25), font=font)
        res = self.tools.screen_inspector.ocr.recognize_image(img)
        img.close()
        self.assertTrue(res.get("ok"), f"WinRT OCR failed: {res}")
        txt = (res.get("text") or "").lower()
        self.assertIn("access", txt)
        self.assertIn("denied", txt)
        self.assertIn("retry", txt)

    def test_05_real_desktop_capture_pause_resume_stop_and_no_disk_writes(self) -> None:
        sources = self.tools.screen_capture.list_capture_sources(self.tools.windows)
        self.assertTrue(len(sources) >= 1)

        src_id, src_label = self._acquire_live_capture_source()
        ok = self.vision.start(source_id=src_id, source_label=src_label, permission_granted=True)
        self.assertTrue(ok)

        # Wait up to 3s for first live frame
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and self.vision.state != VISION_ACTIVE:
            time.sleep(0.05)
        self.assertEqual(self.vision.state, VISION_ACTIVE)

        frame = self.vision.get_latest_frame()
        self.assertIsNotNone(frame)
        self.assertGreater(frame.scaled_width, 100)
        self.assertGreater(frame.scaled_height, 100)

        # Verify NO screenshots saved to disk by default
        saved_files = list(self.config.screenshots_dir.glob("*"))
        self.assertEqual(saved_files, [])

        # Pause & Resume
        self.vision.pause()
        self.assertEqual(self.vision.state, VISION_PAUSED)
        self.vision.resume()
        self.assertEqual(self.vision.state, VISION_ACTIVE)

        # Live context generation
        ctx = self.vision.get_live_visual_context(fresh=True, run_ocr=True)
        self.assertTrue(ctx["ok"])
        self.assertTrue(ctx["data_uri"].startswith("data:image/jpeg;base64,"))
        self.assertIn("Shared Source:", ctx["context_text"])

        # Immediate stop clears buffer
        self.vision.stop()
        self.assertEqual(self.vision.state, VISION_OFF)
        self.assertIsNone(self.vision.get_latest_frame())

    def test_06_sensitive_action_confirmation_and_safety_bounds(self) -> None:
        asked: list[ConfirmationRequest] = []

        def deny_cb(req: ConfirmationRequest) -> bool:
            asked.append(req)
            return False

        self.tools.guard.set_confirm_callback(deny_cb)
        res = self.tools.desktop.click_at(100, 100, target_hint="Buy Now Checkout")
        self.assertFalse(res["ok"])
        self.assertTrue(res.get("cancelled"))
        self.assertEqual(len(asked), 1)

    def test_07_live_multimodal_ai_loop_and_post_action_verification(self) -> None:
        self.config.settings.api_provider = "openai"
        self.config.settings.model = "gpt-4o-mini"
        self.config.set_api_key("sk-test-vision-key-123456")

        src_id, src_label = self._acquire_live_capture_source()
        self.vision.start(src_id, src_label, permission_granted=True)
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and self.vision.state != VISION_ACTIVE:
            time.sleep(0.05)
        self.assertEqual(self.vision.state, VISION_ACTIVE)

        captured_payloads = []
        call_count = {"n": 0}

        def fake_completion(_client, **_kwargs):
            call_count["n"] += 1
            captured_payloads.append(list(_kwargs.get("messages", [])))
            if call_count["n"] == 1:
                tc = SimpleNamespace(
                    id="call_vis_1",
                    function=SimpleNamespace(
                        name="inspect_screen_now",
                        arguments="{}",
                    ),
                )
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content="", tool_calls=[tc]))]
                )
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content="Looks like you've got Chrome open, boss. That blue Download button is right in the middle.",
                            tool_calls=[],
                        )
                    )
                ]
            )

        with patch.object(self.ai, "_create_chat_completion", side_effect=fake_completion):
            resp = self.ai.process_message("Rocket, find the download button.")

        self.assertIn("Download", resp.text)
        self.assertIn("rocket_vision", resp.used_tools)
        self.assertIn("inspect_screen_now", resp.used_tools)
        # First request must include multimodal image_url + [LIVE SCREEN CONTEXT]
        first_user = captured_payloads[0][1]
        self.assertIsInstance(first_user["content"], list)
        self.assertEqual(first_user["content"][1]["type"], "image_url")
        self.assertIn("[LIVE SCREEN CONTEXT]", first_user["content"][0]["text"])

    def test_08_ui_vision_button_states_pill_order_and_hud(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from ui.main_window import RocketMainWindow
        from ui.vision_dialog import VisionPermissionDialog
        from voice.speech_to_text import SpeechToTextEngine
        from voice.text_to_speech import TextToSpeechEngine
        from voice.wake_word import WakeWordListener

        app = QApplication.instance() or QApplication([])
        tts = TextToSpeechEngine()
        stt = SpeechToTextEngine(self.config)
        wake = WakeWordListener(self.config, stt)

        win = RocketMainWindow(
            config=self.config,
            memory=self.memory,
            conversation=self.conversation,
            personality=self.personality,
            tools=self.tools,
            ai_engine=self.ai,
            tts=tts,
            stt=stt,
            wake_listener=wake,
            vision_service=self.vision,
        )
        win.show()
        app.processEvents()

        # Verify input pill order: 1. Mic, 2. Input, 3. Vision Button, (hidden stop), 4. Send
        p_lay = win.home_view.input_pill.layout()
        widgets = [p_lay.itemAt(i).widget() for i in range(p_lay.count())]
        self.assertEqual(widgets[0], win.home_view.mic_btn)
        self.assertEqual(widgets[1], win.home_view.input_box)
        self.assertEqual(widgets[2], win.home_view.vision_btn)
        self.assertEqual(widgets[-1], win.home_view.send_btn)

        # Exercise all 5 Vision button states & permanent LIVE HUD indicators
        for st, expect_bar in [
            (VISION_ACTIVATING, True),
            (VISION_ACTIVE, True),
            (VISION_PAUSED, True),
            (VISION_ERROR, True),
            (VISION_OFF, False),
        ]:
            win._on_vision_state_changed(st, f"Test {st}")
            app.processEvents()
            self.assertEqual(win.home_view.vision_btn.vision_state, st)
            self.assertEqual(win.home_view.vision_live_bar.isVisible(), expect_bar)

        dlg = VisionPermissionDialog(
            capture=self.tools.screen_capture,
            window_controller=self.tools.windows,
            current_quality="balanced",
            parent=win,
        )
        self.assertTrue(bool(dlg.selected_source_id))
        self.assertEqual(dlg.selected_quality, "balanced")
        dlg.close()

        win.close()
        app.processEvents()

    def test_09_quality_presets_and_long_running_stability(self) -> None:
        # Rapid 15-frame quality switch + capture cycle verifying no crashes/leaks
        src_id, _ = self._acquire_live_capture_source()
        prev = None
        for q in ("low", "balanced", "high") * 5:
            f = self.tools.screen_capture.grab_frame(src_id, quality=q, prev_frame=prev)
            self.assertGreater(f.scaled_width, 0)
            if prev is not None:
                prev.image.close()
            prev = f
        if prev is not None:
            prev.image.close()

    def test_10_offline_vision_context_and_post_action_verification(self) -> None:
        src_id, src_label = self._acquire_live_capture_source()
        self.vision.start(src_id, src_label, permission_granted=True)
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and self.vision.state != VISION_ACTIVE:
            time.sleep(0.05)
        self.assertEqual(self.vision.state, VISION_ACTIVE)

        # Offline fallback while Vision is active uses live UIA/OCR snapshot
        off_resp = self.ai.process_message("What is on my screen right now?")
        self.assertFalse(off_resp.online)
        self.assertIn("rocket_vision", off_resp.used_tools)
        self.assertIn("I can see", off_resp.text)

        # Online post-action verification loop after a screen-modifying tool call
        self.config.settings.api_provider = "openai"
        self.config.settings.model = "gpt-4o-mini"
        self.config.set_api_key("sk-test-vision-key-123456")

        payloads = []
        calls = {"n": 0}

        def fake_post_action(_client, **_kwargs):
            calls["n"] += 1
            payloads.append(list(_kwargs.get("messages", [])))
            if calls["n"] == 1:
                tc = SimpleNamespace(
                    id="call_move",
                    function=SimpleNamespace(name="desktop_scroll", arguments='{"direction":"down","amount":2}'),
                )
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="", tool_calls=[tc]))])
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="Scrolled down cleanly, boss.", tool_calls=[]))]
            )

        with patch.object(self.ai, "_create_chat_completion", side_effect=fake_post_action), patch.object(
            self.tools.desktop, "scroll_screen", return_value={"ok": True, "direction": "down", "amount": 2, "verified_screen_change": True}
        ):
            resp = self.ai.process_message("Scroll down on this window and tell me what changed.")

        self.assertIn("Scrolled down", resp.text)
        self.assertIn("desktop_scroll", resp.used_tools)
        # Second call must include [POST-ACTION SCREEN VERIFICATION] image message
        second_msgs = payloads[1]
        last_msg = second_msgs[-1]
        self.assertEqual(last_msg["role"], "user")
        self.assertIsInstance(last_msg["content"], list)
        self.assertIn("[POST-ACTION SCREEN VERIFICATION]", last_msg["content"][0]["text"])

    def test_11_live_screen_link_extraction_and_selection(self) -> None:
        from core.vision_service import select_screen_link
        from tools.screen_inspector import ScreenLinkInfo, extract_visible_links, normalize_and_validate_url

        # Safety validation: block javascript:/file: and normalize bare domains
        self.assertEqual(normalize_and_validate_url("javascript:alert(1)"), "")
        self.assertEqual(normalize_and_validate_url("file:///C:/Windows/System32"), "")
        self.assertEqual(normalize_and_validate_url("youtube.com/watch?v=123"), "https://youtube.com/watch?v=123")

        # Extract URLs from WinRT OCR word boxes on a synthetic image
        img = Image.new("RGB", (800, 260), (245, 246, 250))
        d = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("segoeui.ttf", 24)
        except Exception:
            font = ImageFont.load_default()
        d.text((30, 30), "First site: https://youtube.com", fill=(15, 15, 25), font=font)
        d.text((30, 120), "Second site: https://github.com/openai", fill=(15, 15, 25), font=font)
        ocr_res = self.tools.screen_inspector.ocr.recognize_image(img)
        img.close()
        self.assertTrue(ocr_res.get("ok"))

        links = extract_visible_links(frame=None, ocr_res=ocr_res, elements=[])
        urls = [lk.url for lk in links]
        self.assertTrue(any("youtube.com" in u for u in urls), f"Expected youtube.com in {urls}")
        self.assertTrue(any("github.com" in u for u in urls), f"Expected github.com in {urls}")

        # Single link auto-opens
        single = select_screen_link([links[0]])
        self.assertTrue(single["ok"])
        self.assertEqual(single["link"].url, links[0].url)

        # Multiple links + generic command -> asks clarification (never guesses randomly)
        ambig = select_screen_link(links)
        self.assertFalse(ambig["ok"])
        self.assertTrue(ambig.get("needs_clarification"))

        # Ordinal selection ("second link")
        second = select_screen_link(links, ordinal=2)
        self.assertTrue(second["ok"])
        self.assertEqual(second["link"].url, links[1].url)

        # Keyword selection ("youtube")
        yt = select_screen_link(links, query="youtube")
        self.assertTrue(yt["ok"])
        self.assertIn("youtube.com", yt["link"].url)

        # Pointer proximity ("link I am pointing at")
        manual_links = [
            ScreenLinkInfo(index=1, url="https://youtube.com", display_text="youtube.com", source="ocr", left=40, top=40, right=240, bottom=80, cx=140, cy=60),
            ScreenLinkInfo(index=2, url="https://github.com", display_text="github.com", source="ocr", left=40, top=220, right=240, bottom=260, cx=140, cy=240),
        ]
        pointed = select_screen_link(manual_links, pointing=True, cursor_pos=(150, 245))
        self.assertTrue(pointed["ok"])
        self.assertEqual(pointed["link"].url, "https://github.com")

    def test_12_live_screen_link_voice_commands_and_clarification(self) -> None:
        from tools.screen_inspector import ScreenContextSnapshot, ScreenLinkInfo

        links = [
            ScreenLinkInfo(index=1, url="https://youtube.com", display_text="YouTube", source="ocr", left=40, top=40, right=200, bottom=75, cx=120, cy=57),
            ScreenLinkInfo(index=2, url="https://github.com", display_text="GitHub", source="ocr", left=40, top=140, right=200, bottom=175, cx=120, cy=157),
        ]
        snap = ScreenContextSnapshot(
            timestamp=time.monotonic(),
            frame_id=1,
            source_id="monitor:1",
            source_label="Primary Screen",
            active_app="notepad.exe",
            active_title="notes.txt - Notepad",
            visible_links=links,
        )

        # If Vision is OFF, polite guidance and NO web_search
        off_resp = self.ai.process_message("Rocket, open the link on my screen.")
        self.assertIn("Rocket Vision is off", off_resp.text)
        self.assertNotIn("web_search", off_resp.used_tools)

        opened_urls: list[str] = []

        def fake_open_website(url: str):
            opened_urls.append(url)
            return {"ok": True, "url": url}

        with patch.object(RocketVisionService, "is_active", new_callable=PropertyMock, return_value=True), \
             patch.object(self.vision, "get_visible_links", return_value=links), \
             patch.object(self.vision, "get_latest_snapshot", return_value=snap), \
             patch.object(self.ai, "_is_browser_foreground", return_value=False), \
             patch.object(self.tools.screen_inspector, "get_cursor_pos", return_value=(125, 160)), \
             patch.object(self.tools.apps, "open_website", side_effect=fake_open_website):

            # 1. Keyword command: "open the YouTube link"
            r1 = self.ai.process_message("Rocket, open the YouTube link.")
            self.assertIn("youtube.com", r1.text)
            self.assertEqual(opened_urls[-1], "https://youtube.com")

            # 2. Ordinal command: "open the second link"
            r2 = self.ai.process_message("Rocket, open the second link.")
            self.assertIn("github.com", r2.text)
            self.assertEqual(opened_urls[-1], "https://github.com")

            # 3. Pointer command: "open the link I am pointing at"
            r3 = self.ai.process_message("Rocket, open the link I am pointing at.")
            self.assertIn("github.com", r3.text)
            self.assertEqual(opened_urls[-1], "https://github.com")

            # 4. Ambiguous generic command with 2 links -> asks clarification, then opens chosen one
            r4 = self.ai.process_message("Rocket, open the link on my screen.")
            self.assertIn("Which link", r4.text)
            self.assertIsNotNone(self.reasoning_or_ai_clarification())
            r4_ans = self.ai.process_message("the first one")
            self.assertIn("youtube.com", r4_ans.text)
            self.assertEqual(opened_urls[-1], "https://youtube.com")

    def reasoning_or_ai_clarification(self):
        return self.ai.reasoning.ctx.pending_clarification


if __name__ == "__main__":
    unittest.main()
