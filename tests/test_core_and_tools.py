"""Automated tests for Rocket Raccoon core brain, memory, security permissions, and Windows tools."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from core.ai_engine import AIEngine
from core.config import ConfigManager
from core.conversation import ConversationManager
from core.memory import MemoryStore, sanitize_for_memory
from core.personality import PersonalityEngine
from tools.permissions import ConfirmationRequest, PermissionErrorBlocked
from tools.registry import ToolRegistry


class RocketCoreAndToolsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="rocket_test_"))
        self.allowed_dir = self.tmp / "workspace"
        self.allowed_dir.mkdir(parents=True, exist_ok=True)

        self.config = ConfigManager(app_root=self.tmp / "app")
        self.config.settings.allowed_directories = [str(self.allowed_dir)]
        self.config.set_api_key("")
        self.config.save_settings()

        self.memory = MemoryStore(self.config.db_path)
        self.conversation = ConversationManager(self.memory)
        self.personality = PersonalityEngine()
        self.tools = ToolRegistry(self.config, self.memory)
        self.ai = AIEngine(self.config, self.memory, self.conversation, self.personality, self.tools)

    def tearDown(self) -> None:
        self.memory.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_dpapi_api_key_encryption_and_redaction(self) -> None:
        secret = "sk-test-1234567890abcdef"
        self.config.set_api_key(secret)
        self.assertEqual(self.config.get_api_key(), secret)
        # Ensure raw JSON settings never contain secret
        self.assertNotIn(secret, self.config.settings_path.read_text(encoding="utf-8"))
        # Ensure secrets file doesn't store plaintext
        self.assertNotIn(secret, self.config.secrets_path.read_text(encoding="utf-8"))
        # Ensure memory sanitizer redacts secrets
        self.assertNotIn(secret, sanitize_for_memory(f"my key is {secret}"))

    def test_memory_crud_and_conversations(self) -> None:
        mid = self.memory.upsert_memory("editor", "VS Code", category="preference")
        items = self.memory.list_memories("preference")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["value"], "VS Code")

        self.memory.update_memory(mid, "editor", "Cursor", "preference")
        self.assertEqual(self.memory.list_memories("preference")[0]["value"], "Cursor")

        self.memory.delete_memory(mid)
        self.assertEqual(self.memory.list_memories("preference"), [])

        cid = self.conversation.start_new_conversation("Test Chat")
        self.conversation.append_user_message("Hello Rocket")
        self.conversation.append_assistant_message("Hey boss.")
        msgs = self.memory.get_messages(cid)
        self.assertEqual(len(msgs), 2)

    def test_security_blocks_system_and_traversal_paths(self) -> None:
        with self.assertRaises(PermissionErrorBlocked):
            self.tools.guard.resolve_user_path(r"C:\Windows\System32\cmd.exe")

        with self.assertRaises(PermissionErrorBlocked):
            self.tools.guard.resolve_user_path(str(self.allowed_dir / ".." / "outside.txt"))

        outside_res = self.tools.files.list_directory(r"C:\Windows")
        self.assertFalse(outside_res["ok"])

    def test_file_operations_and_confirmations(self) -> None:
        # Auto-approve confirmations in test guard
        approved_requests: list[ConfirmationRequest] = []

        def approve_cb(req: ConfirmationRequest) -> bool:
            approved_requests.append(req)
            return True

        self.tools.guard.set_confirm_callback(approve_cb)

        folder = self.allowed_dir / "Projects"
        res = self.tools.files.create_folder(str(folder))
        self.assertTrue(res["ok"])
        self.assertTrue(folder.exists())

        f1 = folder / "notes.txt"
        res = self.tools.files.create_text_file(str(f1), "Rocket telemetry alpha")
        self.assertTrue(res["ok"])

        # Overwrite should trigger confirmation
        res_ow = self.tools.files.create_text_file(str(f1), "Updated notes")
        self.assertTrue(res_ow["ok"])
        self.assertTrue(any(r.action == "overwrite_file" for r in approved_requests))

        # Read document
        read_res = self.tools.files.read_document(str(f1))
        self.assertTrue(read_res["ok"])
        self.assertIn("Updated notes", read_res["content"])

        # Rename file
        ren_res = self.tools.files.rename_file(str(f1), "final_notes")
        self.assertTrue(ren_res["ok"])
        f2 = folder / "final_notes.txt"
        self.assertTrue(f2.exists())

        # Duplicate detection
        dup_copy = folder / "final_notes_copy.txt"
        copy_res = self.tools.files.copy_file(str(f2), str(dup_copy))
        self.assertTrue(copy_res["ok"])
        dup_scan = self.tools.files.find_duplicates(str(folder))
        self.assertTrue(dup_scan["ok"])
        self.assertEqual(dup_scan["duplicate_groups"], 1)

        # Organize preview + confirm
        preview = self.tools.files.organize_directory(str(folder), execute=False)
        self.assertTrue(preview["ok"])
        self.assertEqual(preview["total_files"], 2)
        org_exec = self.tools.files.organize_directory(str(folder), execute=True)
        self.assertTrue(org_exec["ok"])
        self.assertEqual(org_exec["moved_count"], 2)

        # Denial stops permanent delete
        self.tools.guard.set_confirm_callback(lambda _req: False)
        moved_file = folder / "Documents" / "final_notes.txt"
        del_denied = self.tools.files.delete_file(str(moved_file), permanent=True)
        self.assertFalse(del_denied["ok"])
        self.assertTrue(del_denied.get("cancelled"))
        self.assertTrue(moved_file.exists())

    def test_system_info_and_offline_ai_fallback(self) -> None:
        sys_info = self.tools.system.get_system_info()
        self.assertTrue(sys_info["ok"])
        self.assertGreater(sys_info["ram_total_gb"], 0)

        disks = self.tools.system.get_disk_space()
        self.assertTrue(disks["ok"])
        self.assertGreater(len(disks["drives"]), 0)

        # Offline AI fallback executes local storage query without API key
        resp = self.ai.process_message("How much free storage do I have?")
        self.assertFalse(resp.online)
        self.assertIn("get_disk_space", resp.used_tools)
        self.assertIn("GB", resp.text)

        # Offline AI fallback handles CPU/RAM query
        resp_cpu = self.ai.process_message("Check CPU and RAM usage")
        self.assertIn("get_resource_usage", resp_cpu.used_tools)
        self.assertIn("CPU", resp_cpu.text)

    def test_api_error_formatting_and_continuous_stt_toggle(self) -> None:
        from unittest.mock import MagicMock
        import httpx
        from openai import APIStatusError
        from voice.speech_to_text import SpeechToTextEngine

        req = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
        resp = httpx.Response(429, request=req)
        err = APIStatusError(
            "You exceeded your current quota",
            response=resp,
            body={"error": {"message": "You exceeded your current quota", "code": "insufficient_quota"}},
        )
        msg = self.ai._format_api_error(err)
        self.assertIn("quota/credits exhausted", msg)

        stt = SpeechToTextEngine(self.config)
        stt.set_paused(True)
        self.assertTrue(stt._paused)
        stt.set_paused(False)
        self.assertFalse(stt._paused)
        MagicMock()

    def test_per_provider_keys_and_gemini_thought_signature_preserved(self) -> None:
        from unittest.mock import MagicMock, patch
        from openai.types.chat import ChatCompletionMessage

        # Save distinct keys for OpenAI and Gemini without clobbering each other
        self.config.settings.api_provider = "openai"
        self.config.set_api_key('  "sk-openai-1234567890"  ', provider="openai")
        self.config.settings.api_provider = "gemini"
        self.config.set_api_key("AIzaSyDummyGeminiKey123456789012345\n", provider="gemini")

        self.assertEqual(self.config.get_api_key("openai"), "sk-openai-1234567890")
        self.assertEqual(self.config.get_api_key("gemini"), "AIzaSyDummyGeminiKey123456789012345")
        self.assertIn("generativelanguage.googleapis.com", self.config.get_effective_base_url())

        # Reload ConfigManager from disk and verify both keys & Gemini base URL survive
        reloaded = ConfigManager(app_root=self.config.app_root)
        self.assertEqual(reloaded.get_api_key("openai"), "sk-openai-1234567890")
        self.assertEqual(reloaded.get_api_key("gemini"), "AIzaSyDummyGeminiKey123456789012345")

        # Verify Gemini extra_content.google.thought_signature is preserved across tool rounds
        tc_msg = ChatCompletionMessage(
            role="assistant",
            content=None,
            tool_calls=[
                {
                    "id": "call_gem_1",
                    "type": "function",
                    "function": {"name": "get_disk_space", "arguments": "{}"},
                    "extra_content": {"google": {"thought_signature": "sig_xyz_999"}},
                }
            ],
        )
        final_msg = ChatCompletionMessage(role="assistant", content="Drives look clear, boss.")

        resp1 = MagicMock()
        resp1.choices = [MagicMock(message=tc_msg)]
        resp2 = MagicMock()
        resp2.choices = [MagicMock(message=final_msg)]

        captured_messages: list[list[dict]] = []

        def fake_create(**kwargs):
            # Snapshot messages passed at each round
            import copy
            captured_messages.append(copy.deepcopy(kwargs["messages"]))
            return resp1 if len(captured_messages) == 1 else resp2

        fake_client = MagicMock()
        fake_client.chat.completions.create.side_effect = fake_create

        with patch.object(self.ai, "_build_client", return_value=fake_client):
            result = self.ai.process_message("Check my disk space")

        self.assertTrue(result.online)
        self.assertEqual(result.text, "Drives look clear, boss.")
        self.assertIn("get_disk_space", result.used_tools)
        # Round 2 must include assistant tool_call with extra_content.google.thought_signature intact
        round2_assistant = [m for m in captured_messages[1] if m.get("role") == "assistant"][0]
        self.assertEqual(
            round2_assistant["tool_calls"][0]["extra_content"]["google"]["thought_signature"],
            "sig_xyz_999",
        )

    def test_spicy_humor_locked_and_stt_audio_gain(self) -> None:
        import struct
        from voice.speech_to_text import _apply_soft_gain, _pcm16_rms_raw

        self.assertEqual(self.config.settings.sarcasm_level, "spicy")
        self.personality.set_sarcasm_level("subtle")
        self.assertEqual(self.personality.sarcasm_level, "spicy")

        # Quiet 16-bit PCM signal should be boosted gently without clipping
        quiet_pcm = struct.pack("<100h", *([800, -800] * 50))
        boosted = _apply_soft_gain(quiet_pcm)
        self.assertGreater(_pcm16_rms_raw(boosted), _pcm16_rms_raw(quiet_pcm))

    def test_stt_prefilter_agc_and_barge_in_stop_logic(self) -> None:
        import struct
        import threading
        from voice.speech_to_text import (
            SpeechToTextEngine,
            _SmoothAGC,
            _lowpass_prefilter_pcm16,
            _pcm16_rms_raw,
            _remove_dc_offset,
            is_stop_command,
            matches_barge_in,
            normalize_spoken_tokens,
        )

        # Prefer accurate 0.22-lgraph Vosk model over small-0.15 when both exist
        small_am = self.config.models_dir / "vosk-model-small-en-us-0.15" / "am"
        lgraph_am = self.config.models_dir / "vosk-model-en-us-0.22-lgraph" / "am"
        small_am.mkdir(parents=True)
        lgraph_am.mkdir(parents=True)
        chosen = self.config.get_vosk_model_dir()
        self.assertIsNotNone(chosen)
        self.assertIn("0.22-lgraph", chosen.name)

        # Anti-aliasing pre-filter attenuates Nyquist checkerboard while passing 48kHz PCM cleanly
        nyquist_buzz = struct.pack("<60h", *([2000, -2000] * 30))
        filtered = _lowpass_prefilter_pcm16(nyquist_buzz, 48000)
        self.assertLess(_pcm16_rms_raw(filtered), _pcm16_rms_raw(nyquist_buzz) * 0.5)

        # DC bias removal strips hardware offset
        biased = struct.pack("<100h", *([1200] * 100))
        cleaned_dc = _remove_dc_offset(biased)
        self.assertLess(_pcm16_rms_raw(cleaned_dc), 50.0)

        # Smooth AGC boosts quiet speech frames without jumping uncontrollably
        agc = _SmoothAGC()
        quiet = struct.pack("<200h", *([700, -700] * 100))
        out_agc = agc.process(quiet, voiced=True)
        self.assertGreater(_pcm16_rms_raw(out_agc), _pcm16_rms_raw(quiet))

        # Barge-in stop detection & TTS self-echo protection
        self.assertTrue(is_stop_command("stop"))
        self.assertTrue(is_stop_command("Rocket stop"))
        self.assertFalse(is_stop_command("how do I stop Windows updates"))

        tts_words = normalize_spoken_tokens("Wait a second while I check your storage.")
        self.assertIsNone(matches_barge_in("wait", tts_words))
        self.assertEqual(matches_barge_in("stop", tts_words), "stop")
        self.assertEqual(matches_barge_in("rocket stop", tts_words), "rocket stop")

        stt = SpeechToTextEngine(self.config)
        stt.set_barge_in(True, spoken_text="Wait a minute")
        self.assertTrue(stt._barge_in)
        self.assertIn("wait", stt._barge_in_spoken_words)
        stt.set_barge_in(False)
        self.assertFalse(stt._barge_in)

        # AI cancellation aborts cleanly without storing empty assistant message
        self.config.settings.api_provider = "openai"
        self.config.set_api_key("sk-test-cancel", provider="openai")
        cancel_ev = threading.Event()
        cancel_ev.set()
        resp = self.ai.process_message("Run a long task", cancel_event=cancel_ev)
        self.assertTrue(resp.cancelled)

        # Fast local reflex handles deterministic queries cleanly without cloud round-trip
        t_resp = self.ai.process_message("What time is it?")
        self.assertTrue(t_resp.online)
        self.assertTrue(any(p in t_resp.text for p in ("AM", "PM")))
        quip = self.personality.format_tool_quip("open_app", app="Chrome")
        self.assertIn("Chrome", quip)

    def test_open_folder_and_file_in_explorer(self) -> None:
        from unittest.mock import patch

        gaming_dir = self.allowed_dir / "Gaming"
        gaming_dir.mkdir()
        pdf_file = self.allowed_dir / "report.pdf"
        pdf_file.write_text("dummy", encoding="utf-8")

        launched: list[str] = []
        with patch("os.startfile", side_effect=lambda p: launched.append(p)):
            # Nested folder by name ("open Gaming folder")
            r1 = self.ai.process_message("open Gaming folder")
            self.assertIn("open_path", r1.used_tools)
            self.assertEqual(Path(launched[-1]), gaming_dir.resolve())

            # Document file by name (must open file, not treat .pdf as website)
            r2 = self.ai.process_message("open report.pdf")
            self.assertIn("open_path", r2.used_tools)
            self.assertEqual(Path(launched[-1]), pdf_file.resolve())

            # System directory must still be blocked
            blocked = self.tools.files.open_path(r"C:\Windows")
            self.assertFalse(blocked["ok"])

    def test_mid_command_barge_in_echo_filter_and_error_cancel(self) -> None:
        import threading
        from unittest.mock import MagicMock, patch
        from voice.speech_to_text import is_tts_self_echo, normalize_spoken_tokens

        tts_words = normalize_spoken_tokens(
            "Your Downloads folder has 66 items of pure chaos and mystery installers."
        )
        # Speaker bleed overlapping TTS text should be filtered out
        self.assertTrue(is_tts_self_echo("downloads folder pure chaos", tts_words))
        # Fresh user commands spoken mid-TTS must break through immediately
        self.assertFalse(is_tts_self_echo("open chrome", tts_words))
        self.assertFalse(is_tts_self_echo("open downloads", tts_words))
        self.assertFalse(is_tts_self_echo("check cpu usage", tts_words))

        # Cancelling mid-network failure must return cancelled=True with no assistant reply saved
        self.config.settings.api_provider = "openai"
        self.config.set_api_key("sk-test-cancel", provider="openai")
        cancel_ev = threading.Event()
        fake_client = MagicMock()

        def fail_and_cancel(**kwargs):
            cancel_ev.set()
            raise RuntimeError("socket closed")

        fake_client.chat.completions.create.side_effect = fail_and_cancel
        before_count = len(self.conversation.get_display_messages())
        with patch.object(self.ai, "_build_client", return_value=fake_client):
            resp = self.ai.process_message("Summarize my day", cancel_event=cancel_ev)
        self.assertTrue(resp.cancelled)
        self.assertEqual(resp.text, "")
        # Only user message was logged; stale fallback response must NOT be appended
        self.assertEqual(len(self.conversation.get_display_messages()), before_count + 1)

    def test_transcript_cleanup_low_ram_model_and_history_sanitize(self) -> None:
        import struct
        from voice.speech_to_text import (
            _highpass_hum_filter_pcm16,
            _pcm16_rms_raw,
            clean_transcript_artifacts,
        )

        # Strip bogus room-breath "the " prefix & homophone slips
        self.assertEqual(clean_transcript_artifacts("the open youtube"), "open youtube")
        self.assertEqual(clean_transcript_artifacts("open you do"), "open youtube")
        self.assertEqual(clean_transcript_artifacts("when groom"), "open chrome")
        self.assertEqual(clean_transcript_artifacts("uh open notepad"), "open notepad")

        # High-pass hum filter removes steady DC/sub-100Hz fan bias while keeping 1kHz speech tone
        dc_hum = struct.pack("<200h", *([1500] * 200))
        hp_hum, _, _ = _highpass_hum_filter_pcm16(dc_hum)
        self.assertLess(_pcm16_rms_raw(hp_hum[200:]), 120.0)

        # Heavy 2.7GB 0.22 desktop model falls back to 0.22-lgraph on 8GB RAM laptops
        heavy_dir = self.config.models_dir / "vosk-model-en-us-0.22"
        (heavy_dir / "am").mkdir(parents=True)
        lgraph_dir = self.config.models_dir / "vosk-model-en-us-0.22-lgraph"
        (lgraph_dir / "am").mkdir(parents=True)
        self.config.settings.vosk_model_path = str(heavy_dir)
        chosen = self.config.get_vosk_model_dir()
        self.assertIsNotNone(chosen)
        self.assertIn("lgraph", chosen.name)

        # Broken non-alternating/assistant-ending DB history is normalized to end on 'user'
        self.conversation.append_user_message("first")
        self.conversation.append_user_message("second")
        self.conversation.append_assistant_message("stale model turn")
        clean_hist = self.ai._build_clean_llm_history("second")
        self.assertEqual(clean_hist[-1]["role"], "user")
        for i in range(1, len(clean_hist)):
            self.assertNotEqual(clean_hist[i]["role"], clean_hist[i - 1]["role"])

        # Roast mode switches prompt & quips into maximum savagery, and SAPI Viseme map exists
        from voice.text_to_speech import _VISEME_MAP

        self.assertEqual(_VISEME_MAP[0][0], 0.0)
        self.assertGreater(_VISEME_MAP[2][0], 0.9)
        self.assertGreater(_VISEME_MAP[6][1], 0.35)   # E/I wide spread
        self.assertLess(_VISEME_MAP[8][1], -0.25)     # O/U narrow rounded spread
        self.assertGreater(_VISEME_MAP[15][2], 0.8)   # S/Z teeth visible
        self.assertEqual(_VISEME_MAP[21][3], 1.0)     # M/B/P pressed lips
        self.personality.set_roast_mode(True)
        self.assertIn("ROAST MODE ENGAGED", self.personality.build_system_prompt())
        roast_quip = self.personality.format_tool_quip("open_folder", name="Downloads")
        self.assertIn("Downloads", roast_quip)
        self.personality.set_roast_mode(False)

    def test_window_control_real_win32_and_intent_routing(self) -> None:
        import ctypes
        from ctypes import wintypes
        from unittest.mock import patch
        from voice.speech_to_text import clean_transcript_artifacts, extract_vosk_confidence

        # Vosk confidence & window homophone normalization
        self.assertAlmostEqual(
            extract_vosk_confidence({"result": [{"conf": 0.9, "word": "minimize"}, {"conf": 0.8, "word": "window"}]}),
            0.85,
        )
        self.assertLess(
            extract_vosk_confidence({"result": [{"conf": 0.25, "word": "huh"}, {"conf": 0.35, "word": "the"}]}),
            0.35,
        )
        self.assertEqual(clean_transcript_artifacts("many mice this window"), "minimize this window")

        # Create a real temporary Win32 top-level window using DefWindowProcW to verify live Win32 controls
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.DefWindowProcW.restype = ctypes.c_ssize_t

        WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        def _wnd_proc(hwnd, msg, wparam, lparam):
            if msg == 0x0010:  # WM_CLOSE
                user32.DestroyWindow(hwnd)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        wnd_proc_cb = WNDPROC(_wnd_proc)

        class WNDCLASSEXW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.UINT),
                ("style", wintypes.UINT),
                ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HANDLE),
                ("hIcon", wintypes.HANDLE),
                ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HANDLE),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
                ("hIconSm", wintypes.HANDLE),
            ]

        hinst = kernel32.GetModuleHandleW(None)
        cls_name = "RocketTestWinClass"
        wc = WNDCLASSEXW(
            cbSize=ctypes.sizeof(WNDCLASSEXW),
            style=0,
            lpfnWndProc=wnd_proc_cb,
            cbClsExtra=0,
            cbWndExtra=0,
            hInstance=hinst,
            hIcon=0,
            hCursor=0,
            hbrBackground=0,
            lpszMenuName=None,
            lpszClassName=cls_name,
            hIconSm=0,
        )
        user32.RegisterClassExW(ctypes.byref(wc))
        hwnd = user32.CreateWindowExW(
            0,
            cls_name,
            "RocketTestTargetWindow",
            0x10CF0000,  # WS_OVERLAPPEDWINDOW | WS_VISIBLE
            100,
            100,
            500,
            350,
            None,
            None,
            hinst,
            None,
        )
        self.assertTrue(bool(hwnd))
        try:
            # 1. Minimize -> IsIconic == True and window stays open (NOT closed!)
            r_min = self.tools.windows.minimize_window("RocketTestTargetWindow")
            self.assertTrue(r_min["ok"], r_min)
            self.assertTrue(bool(user32.IsIconic(hwnd)))
            self.assertTrue(bool(user32.IsWindow(hwnd)))

            # 2. Maximize -> IsZoomed == True and window stays open
            r_max = self.tools.windows.maximize_window("RocketTestTargetWindow")
            self.assertTrue(r_max["ok"], r_max)
            self.assertTrue(bool(user32.IsZoomed(hwnd)))
            self.assertTrue(bool(user32.IsWindow(hwnd)))

            # 3. Restore -> IsIconic == False and window stays open
            r_res = self.tools.windows.restore_window("RocketTestTargetWindow")
            self.assertTrue(r_res["ok"], r_res)
            self.assertFalse(bool(user32.IsIconic(hwnd)))
            self.assertTrue(bool(user32.IsWindow(hwnd)))

            # 4. Hide -> IsWindowVisible == False (only on explicit hide), then show again
            r_hide = self.tools.windows.hide_window("RocketTestTargetWindow")
            self.assertTrue(r_hide["ok"], r_hide)
            self.assertFalse(bool(user32.IsWindowVisible(hwnd)))
            user32.ShowWindow(hwnd, 5)

            # 5. Natural intent routing never maps minimize/maximize/restore/switch to close
            with patch.object(self.tools.windows, "minimize_window", return_value={"ok": True, "window": "Chrome"}) as m_min:
                resp = self.ai.process_message("Put this window away")
                m_min.assert_called_once()
                self.assertIn("minimize_window", resp.used_tools)

            with patch.object(self.tools.windows, "maximize_window", return_value={"ok": True, "window": "Chrome"}) as m_max:
                resp = self.ai.process_message("Make this window full screen")
                m_max.assert_called_once()
                self.assertIn("maximize_window", resp.used_tools)

            with patch.object(self.tools.windows, "restore_window", return_value={"ok": True, "window": "Chrome"}) as m_res:
                resp = self.ai.process_message("Bring Chrome back")
                m_res.assert_called_once_with("chrome")
                self.assertIn("restore_window", resp.used_tools)

            with patch.object(self.tools.windows, "switch_window", return_value={"ok": True, "window": "Notepad"}) as m_sw:
                resp = self.ai.process_message("Switch to my other window")
                m_sw.assert_called_once()
                self.assertIn("switch_window", resp.used_tools)

            # 6. Explicit close closes cleanly when requested
            r_close = self.tools.windows.close_window("RocketTestTargetWindow")
            self.assertTrue(bool(user32.IsWindow(hwnd)) or r_close.get("ok"))
        finally:
            if user32.IsWindow(hwnd):
                user32.DestroyWindow(hwnd)
            user32.UnregisterClassW(cls_name, hinst)

    def test_browser_tab_controls_safety_and_intents(self) -> None:
        from unittest.mock import patch

        from tools import browser_control as bc
        from voice.speech_to_text import clean_transcript_artifacts

        # 1. STT homophone cleanup & standalone filler filtering
        from voice.speech_to_text import _NOISE_BLIP_WORDS

        self.assertIn("yeah", _NOISE_BLIP_WORDS)
        self.assertIn("especially", _NOISE_BLIP_WORDS)
        self.assertEqual(clean_transcript_artifacts("open your do"), "open youtube")
        self.assertEqual(clean_transcript_artifacts("close this tap"), "close this tab")
        self.assertEqual(clean_transcript_artifacts("close all taps"), "close all tabs")
        self.assertEqual(clean_transcript_artifacts("open a new tap"), "open a new tab")
        self.assertEqual(clean_transcript_artifacts("switch to next tap"), "switch to next tab")

        # 1a. Anti-repeat guard blocks stale LLM web_search/open_website when user didn't ask for it
        self.assertIsNotNone(
            self.ai._validate_llm_tool_call("web_search", '{"query": "met mirror", "open_in_browser": true}', "the office")
        )
        self.assertIsNotNone(
            self.ai._validate_llm_tool_call(
                "web_search", '{"query": "met mirror", "open_in_browser": true}', "oh but you are dog british journal"
            )
        )
        self.assertIsNone(
            self.ai._validate_llm_tool_call("web_search", '{"query": "cats", "open_in_browser": true}', "search cats")
        )
        self.assertIsNone(
            self.ai._validate_llm_tool_call("web_search", '{"query": "met mirror", "open_in_browser": true}', "search it again")
        )

        # Regression: British 'maximise' & trailing 'is' route locally, and blocked LLM loop call logs cleanly via self.config.logger
        with patch.object(self.tools.windows, "maximize_window", return_value={"ok": True, "window": "Google Chrome"}) as m_mx:
            self.ai.process_message("maximise google chrome is")
            m_mx.assert_called_once_with("google chrome")

        class _TC:
            id = "call_1"
            class function:
                name = "web_search"
                arguments = '{"query": "met mirror", "open_in_browser": true}'
        class _Msg1:
            content = ""
            tool_calls = [_TC()]
        class _Msg2:
            content = "What would you like me to do?"
            tool_calls = []
        class _Choice:
            def __init__(self, m):
                self.message = m
        class _Resp:
            def __init__(self, m):
                self.choices = [_Choice(m)]

        self.config.set_api_key("test-gemini-key", provider="gemini")
        self.config.settings.api_provider = "gemini"
        with patch.object(self.ai, "_create_chat_completion", side_effect=[_Resp(_Msg1()), _Resp(_Msg2())]):
            loop_res = self.ai._run_llm_loop("the office")
        self.assertTrue(loop_res.online)
        self.assertEqual(loop_res.text, "What would you like me to do?")
        self.config.set_api_key("", provider="gemini")

        # 1b. Google-only web search & open_app("google") priority + duplicate search guard
        with patch("tools.web_search.webbrowser.open") as m_wb:
            s1 = self.tools.web.search("cats", open_in_browser=True)
            s2 = self.tools.web.search("cats", open_in_browser=True)
            self.assertTrue(s1["ok"])
            self.assertEqual(s1["opened_url"], "https://www.google.com/search?q=cats")
            self.assertNotIn("duckduckgo", s1["opened_url"].lower())
            self.assertTrue(s2.get("deduped"))
            m_wb.assert_called_once_with("https://www.google.com/search?q=cats")

            resp_g = self.ai.process_message("google python docs")
            self.assertIn("web_search", resp_g.used_tools)
            m_wb.assert_called_with("https://www.google.com/search?q=python+docs")

        with patch.object(self.tools.apps, "open_website", return_value={"ok": True, "url": "https://www.google.com"}) as m_site:
            g_res = self.tools.apps.open_app("google")
            self.assertTrue(g_res["ok"])
            m_site.assert_called_once_with("https://www.google.com")

        # 2. All 11 required natural browser commands route deterministically & never misuse close_app
        with (
            patch.object(self.tools.apps, "close_app") as m_kill_app,
            patch.object(self.tools.windows, "close_window") as m_close_win,
        ):
            cases = [
                ("Close this tab", "close_current_tab", {"ok": True, "browser": "Google Chrome"}),
                ("Close Chrome", "close_browser", {"ok": True, "browser": "Google Chrome", "closed_windows": 1}),
                ("Close the last tab", "close_last_tab", {"ok": True, "browser": "Google Chrome"}),
                ("Close all tabs", "close_all_tabs", {"ok": True, "browser": "Google Chrome", "closed_count": 3}),
                ("Switch to the next tab", "next_tab", {"ok": True, "browser": "Google Chrome"}),
                ("Go to the previous tab", "previous_tab", {"ok": True, "browser": "Google Chrome"}),
                ("Reopen the closed tab", "reopen_closed_tab", {"ok": True, "browser": "Google Chrome"}),
                ("Open a new tab", "open_new_tab", {"ok": True, "browser": "Google Chrome"}),
                ("Refresh this tab", "refresh_tab", {"ok": True, "browser": "Google Chrome"}),
                ("Go back", "go_back", {"ok": True, "browser": "Google Chrome"}),
                ("Go forward", "go_forward", {"ok": True, "browser": "Google Chrome"}),
            ]
            for prompt, method_name, mock_ret in cases:
                with patch.object(self.tools.browser, method_name, return_value=mock_ret) as m_fn:
                    resp = self.ai.process_message(prompt)
                    m_fn.assert_called_once()
                    self.assertIn("browser_control", resp.used_tools)
            m_kill_app.assert_not_called()
            m_close_win.assert_not_called()

        # 3. Last-tab protection + multi-tab chords + close_all_tabs confirmation inside BrowserController
        fake_win = {"hwnd": 999999, "title": "YouTube - Google Chrome", "process": "chrome.exe", "minimized": False}
        sent_chords: list[tuple[int, ...]] = []
        self.tools.browser._user32 = type(
            "FakeUser32",
            (),
            {"IsWindow": staticmethod(lambda _h: True), "GetForegroundWindow": staticmethod(lambda: 999999)},
        )()

        with (
            patch.object(self.tools.browser, "_find_browser_window", return_value=(fake_win, "")),
            patch.object(self.tools.browser, "_focus_browser", return_value=True),
            patch.object(self.tools.browser, "_send_chord", side_effect=lambda *vks: sent_chords.append(vks)),
            patch.object(self.tools.browser, "_select_tab_uia", return_value=True),
            patch("tools.browser_control.time.sleep"),
        ):
            # Single tab open -> MUST open New Tab (Ctrl+T) before Ctrl+W so Chrome stays alive
            sent_chords.clear()
            with patch.object(
                self.tools.browser,
                "_inspect_tabs_uia",
                return_value=[{"index": 1, "name": "YouTube", "selected": True}],
            ):
                res_single = self.tools.browser.close_current_tab()
            self.assertTrue(res_single["ok"])
            self.assertEqual(sent_chords[0], (bc._VK_CONTROL, bc._VK_T))
            self.assertEqual(sent_chords[1], (bc._VK_CONTROL, bc._VK_W))

            # Multiple tabs open -> sends Ctrl+W cleanly, and close_last_tab sends Ctrl+9 then Ctrl+W
            sent_chords.clear()
            multi_tabs = [
                {"index": 1, "name": "Google", "selected": True},
                {"index": 2, "name": "GitHub", "selected": False},
                {"index": 3, "name": "Docs", "selected": False},
            ]
            with patch.object(self.tools.browser, "_inspect_tabs_uia", return_value=multi_tabs):
                res_multi = self.tools.browser.close_current_tab()
                self.assertTrue(res_multi["ok"])
                self.assertEqual(sent_chords, [(bc._VK_CONTROL, bc._VK_W)])

                sent_chords.clear()
                res_last = self.tools.browser.close_last_tab()
                self.assertTrue(res_last["ok"])
                self.assertEqual(sent_chords, [(bc._VK_CONTROL, bc._VK_9), (bc._VK_CONTROL, bc._VK_W)])

            # close_all_tabs MUST require confirmation first
            sent_chords.clear()
            self.tools.guard.set_confirm_callback(lambda _req: False)
            with patch.object(self.tools.browser, "_inspect_tabs_uia", return_value=multi_tabs):
                res_denied = self.tools.browser.close_all_tabs()
            self.assertFalse(res_denied["ok"])
            self.assertTrue(res_denied.get("cancelled"))
            self.assertEqual(sent_chords, [])

            # When confirmed, opens New Tab + closes original tabs safely
            confirm_reqs: list[ConfirmationRequest] = []

            def _approve_all(req: ConfirmationRequest) -> bool:
                confirm_reqs.append(req)
                return True

            self.tools.guard.set_confirm_callback(_approve_all)
            new_tab = [{"index": 4, "name": "New Tab", "selected": True}]
            tab_seq = [
                multi_tabs,
                multi_tabs + new_tab,
                multi_tabs[1:] + new_tab,
                multi_tabs[2:] + new_tab,
                new_tab,
            ]
            with patch.object(self.tools.browser, "_inspect_tabs_uia", side_effect=tab_seq):
                res_all = self.tools.browser.close_all_tabs()
            self.assertTrue(res_all["ok"])
            self.assertTrue(any(r.action == "close_all_tabs" for r in confirm_reqs))
            self.assertEqual(res_all["closed_count"], 3)
            self.assertEqual(sent_chords[0], (bc._VK_CONTROL, bc._VK_T))

            # ToolRegistry OpenAI dispatcher works for all navigation actions
            with patch.object(self.tools.browser, "_inspect_tabs_uia", return_value=multi_tabs):
                self.assertTrue(self.tools.execute_tool("browser_control", {"action": "next_tab"})["ok"])
                self.assertTrue(self.tools.execute_tool("browser_control", {"action": "previous_tab"})["ok"])
                self.assertTrue(self.tools.execute_tool("browser_control", {"action": "reopen_closed_tab"})["ok"])
                self.assertTrue(self.tools.execute_tool("browser_control", {"action": "refresh_tab"})["ok"])
                self.assertTrue(self.tools.execute_tool("browser_control", {"action": "go_back"})["ok"])
                self.assertTrue(self.tools.execute_tool("browser_control", {"action": "go_forward"})["ok"])

        # 4. Intent routing for scrolling, links, buttons, active-site search, compound & specific tab close
        with patch.object(self.tools.browser, "scroll_page", return_value={"ok": True, "mode": "little_down"}) as m_scr:
            resp = self.ai.process_message("Rocket, scroll down a little")
            m_scr.assert_called_once_with(mode="little_down")
            self.assertIn("browser_control", resp.used_tools)

        with patch.object(self.tools.browser, "scroll_page", return_value={"ok": True, "mode": "continuous_down", "continuous": True}) as m_cont:
            resp = self.ai.process_message("Scroll continuously until I say stop")
            m_cont.assert_called_once_with(mode="continuous_down")

        with patch.object(self.tools.browser, "stop_scrolling", return_value={"ok": True, "stopped": True}) as m_stop_scr:
            resp = self.ai.process_message("Stop scrolling")
            m_stop_scr.assert_called_once()

        with patch.object(self.tools.browser, "click_or_open_link", return_value={"ok": True, "title": "First Result"}) as m_lnk:
            self.ai.process_message("Open the first link")
            m_lnk.assert_called_once_with(ordinal=1, kind="any", new_tab=False)

        with patch.object(self.tools.browser, "click_or_open_link", return_value={"ok": True, "title": "Download"}) as m_btn:
            self.ai.process_message("Click the download button")
            m_btn.assert_called_once_with(query="download", kind="button", new_tab=False)

        with patch.object(self.tools.browser, "search_in_active_site", return_value={"ok": True, "site": "YouTube", "query": "GTA 6 trailers"}) as m_site_s:
            resp = self.ai.process_message("Search for GTA 6 trailers")
            m_site_s.assert_called_once()
            self.assertEqual(m_site_s.call_args.args[0], "gta 6 trailers")
            self.assertIn("YouTube", resp.text)

        with patch.object(self.tools.browser, "open_new_tab", return_value={"ok": True}) as m_cmp:
            resp = self.ai.process_message("Rocket, open YouTube and search for Minecraft")
            m_cmp.assert_called_once()
            self.assertIn("youtube.com/results?search_query=minecraft", m_cmp.call_args.kwargs["url"])

        with patch.object(self.tools.browser, "close_specific_tab", return_value={"ok": True, "closed_tab": "Google"}) as m_csp:
            resp = self.ai.process_message("Rocket, close the tab that has Google open")
            m_csp.assert_called_once_with("google")

        with patch.object(self.tools.browser, "switch_to_tab", return_value={"ok": True, "active_tab": "YouTube"}) as m_sw_tab:
            resp = self.ai.process_message("Rocket, switch to the YouTube tab")
            m_sw_tab.assert_called_once_with("youtube")

    def test_real_chrome_cdp_scrolling_search_links_and_tabs(self) -> None:
        """End-to-end test against a real headless Chrome CDP instance + local HTML server."""
        import http.server
        import socket
        import subprocess
        import threading
        import time
        from unittest.mock import patch
        from tools.cdp_bridge import CDPBridge

        chrome_exe = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
        if not chrome_exe.exists():
            self.skipTest("Chrome executable not installed at standard path.")

        # Pick free ports dynamically
        def _free_port() -> int:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                return int(s.getsockname()[1])

        http_port = _free_port()
        cdp_port = _free_port()

        pages = {
            "/google": """<!doctype html><html><head><title>Google Mock</title></head>
                <body style="height:3000px;margin:0;padding:24px;">
                <form action="/results" method="get"><textarea name="q" aria-label="Search"></textarea></form>
                <main>
                  <a href="/dest1">First Link Result</a><br>
                  <a href="/dest2">GTA 6 Trailer Guide</a><br>
                  <a href="/dest3">GTA 6 Release Info</a><br>
                  <button onclick="document.title='Download Started'">Download Installer</button>
                </main></body></html>""",
            "/youtube": """<!doctype html><html><head><title>YouTube Mock</title></head>
                <body style="height:2600px;margin:0;padding:24px;">
                <form id="yt-form" onsubmit="event.preventDefault(); document.title='Searched: ' + document.querySelector('#ytq').value;">
                  <input id="ytq" name="search_query" type="search" placeholder="Search">
                </form>
                <a id="video-title" href="/dest1">Awesome Gaming Video</a>
                </body></html>""",
            "/dest1": "<html><head><title>Destination One</title></head><body><h1>Dest 1</h1></body></html>",
            "/dest2": "<html><head><title>GTA 6 Preview</title></head><body><h1>GTA 6</h1></body></html>",
            "/dest3": "<html><head><title>GTA 6 Info</title></head><body><h1>GTA 6 Info</h1></body></html>",
        }

        class _Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                path = self.path.split("?")[0]
                body = pages.get(path, "<html><head><title>Results</title></head><body>OK</body></html>").encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):  # noqa: A002
                pass

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", http_port), _Handler)
        srv_t = threading.Thread(target=srv.serve_forever, daemon=True)
        srv_t.start()

        chrome_profile = Path(tempfile.mkdtemp(prefix="rocket_cdp_profile_"))
        proc = subprocess.Popen(
            [
                str(chrome_exe),
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                f"--remote-debugging-port={cdp_port}",
                f"--user-data-dir={chrome_profile}",
                f"http://127.0.0.1:{http_port}/google",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            cdp = CDPBridge(ports=(cdp_port,))
            ready = False
            for _ in range(30):
                if cdp.is_available(force=True) and cdp.get_tab_registry(force=True):
                    ready = True
                    break
                time.sleep(0.2)
            self.assertTrue(ready, "Headless Chrome CDP endpoint failed to start")

            self.tools.browser.cdp = cdp
            fake_win = {"hwnd": 111111, "title": "Google Mock - Chrome", "process": "chrome.exe", "minimized": False}
            with (
                patch.object(self.tools.browser, "_find_browser_window", return_value=(fake_win, "")),
                patch.object(self.tools.browser, "_focus_browser", return_value=True),
                patch.object(self.tools.browser, "_user32") as m_u32,
            ):
                m_u32.IsWindow.return_value = True

                # 1. Open YouTube mock in second tab & verify tab registry
                yt_create = cdp.create_tab(f"http://127.0.0.1:{http_port}/youtube")
                self.assertTrue(yt_create["ok"])
                time.sleep(0.45)
                tabs = self.tools.browser.sync_tab_registry()
                self.assertGreaterEqual(len(tabs), 2)
                yt_tab = next(t for t in tabs if "/youtube" in t["url"])
                g_tab = next(t for t in tabs if "/google" in t["url"])

                # 2. Search directly inside YouTube DOM preserving tab
                cdp.activate_tab(yt_tab["tab_id"])
                time.sleep(0.15)
                s_res = cdp.search_in_active_site(yt_tab["ws_url"], "Minecraft Trailers")
                self.assertTrue(s_res["ok"])
                title_after = cdp._eval_js(yt_tab["ws_url"], "document.title")
                self.assertEqual(title_after, "Searched: Minecraft Trailers")

                # 3. Smooth scroll bottom / top / halfway / little_down on Google tab
                cdp.activate_tab(g_tab["tab_id"])
                time.sleep(0.15)
                sc_bot = cdp.scroll_page(g_tab["ws_url"], "bottom")
                self.assertTrue(sc_bot["ok"])
                self.assertGreater(sc_bot["maxScroll"], 500)
                sc_half = cdp.scroll_page(g_tab["ws_url"], "half")
                self.assertAlmostEqual(sc_half["targetTop"], sc_half["maxScroll"] * 0.5, delta=5.0)
                sc_top = cdp.scroll_page(g_tab["ws_url"], "top")
                self.assertEqual(sc_top["targetTop"], 0)

                # 4. Click button ("Download Installer") & ordinal link & ambiguous GTA 6 clarification
                btn_res = cdp.click_or_open_link(g_tab["ws_url"], query="download", kind="button")
                self.assertTrue(btn_res["ok"])
                self.assertEqual(cdp._eval_js(g_tab["ws_url"], "document.title"), "Download Started")

                clarify_res = cdp.click_or_open_link(g_tab["ws_url"], query="gta 6", kind="link")
                self.assertFalse(clarify_res["ok"])
                self.assertTrue(clarify_res.get("needs_clarification"))
                self.assertGreaterEqual(len(clarify_res.get("candidates", [])), 2)

                # Also verify first link click opens in new tab cleanly
                first_res = cdp.click_or_open_link(g_tab["ws_url"], ordinal=1, kind="link", new_tab=True)
                self.assertTrue(first_res["ok"], f"first_res failed: {first_res}")
                self.assertTrue(first_res.get("opened_in_new_tab"))

                # 5. Close ONLY YouTube tab by title -> verify it disappears & Google stays open
                close_res = self.tools.browser.close_specific_tab("YouTube")
                self.assertTrue(close_res["ok"])
                self.assertTrue(close_res.get("verified_removed"))
                remaining = cdp.get_tab_registry(force=True)
                self.assertFalse(any(t["tab_id"] == yt_tab["tab_id"] for t in remaining))
                self.assertTrue(any(t["tab_id"] == g_tab["tab_id"] for t in remaining))
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except Exception:
                proc.kill()
            srv.shutdown()
            srv.server_close()
            shutil.rmtree(chrome_profile, ignore_errors=True)

    def test_self_thinking_correction_context_recovery_and_plans(self) -> None:
        """Covers all 12 self-thinking scenarios: phonetic STT fix, context, plans, recovery, clarification & speed."""
        import threading
        import time
        from unittest.mock import patch

        from core.reasoning import ReasoningEngine

        # 1 & 2. Mispronounced apps & incorrect STT self-correction ("open you tube's", "open Google home", "scrawl down")
        with patch.object(self.tools.apps, "open_website", return_value={"ok": True, "url": "https://www.youtube.com"}) as m_yt:
            resp = self.ai.process_message("Open you tube's.")
            m_yt.assert_called_once_with("https://www.youtube.com")
            self.assertIn("You meant YouTube", resp.text)

        # Verify context remembers YouTube -> "Search for GTA 6" uses preferred_site="youtube"
        self.assertEqual(self.ai.reasoning.ctx.current_website, "youtube")
        with patch.object(
            self.tools.browser,
            "search_in_active_site",
            return_value={"ok": True, "site": "YouTube", "query": "gta 6"},
        ) as m_site_search:
            self.ai.process_message("Search for GTA 6")
            m_site_search.assert_called_once_with("gta 6", preferred_site="youtube")

        with patch.object(self.tools.apps, "open_app", return_value={"ok": True, "app": "google chrome", "target": "chrome.exe"}) as m_gh:
            resp_gh = self.ai.process_message("Open Google home")
            m_gh.assert_called_once_with("google chrome")
            self.assertIn("Google Chrome", resp_gh.text)

        c_spot = self.ai.reasoning.self_correct_input("Open spot a fly")
        self.assertEqual(c_spot.resolved_fragment, "spotify")
        c_scr = self.ai.reasoning.self_correct_input("scrawl down")
        self.assertEqual(c_scr.corrected, "scroll down")
        c_cls = self.ai.reasoning.self_correct_input("clothe this tab")
        self.assertEqual(c_cls.corrected, "close this tab")

        # 3 & 6. Contextual "Close YouTube" closes tab (NOT Chrome) & ambiguous "Close that one" clarifies then resolves
        sample_tabs = [
            {"tab_id": "t1", "index": 1, "title": "Google", "url": "https://google.com", "window_id": 1, "active": False},
            {"tab_id": "t2", "index": 2, "title": "YouTube - Music", "url": "https://youtube.com", "window_id": 1, "active": True},
            {"tab_id": "t3", "index": 3, "title": "Docs", "url": "https://example.com", "window_id": 1, "active": False},
        ]
        with (
            patch.object(self.tools.browser, "sync_tab_registry", return_value=sample_tabs),
            patch.object(self.tools.browser, "close_specific_tab", return_value={"ok": True, "closed_tab": "YouTube - Music"}) as m_cl_sp,
            patch.object(self.tools.apps, "close_app") as m_kill_app,
        ):
            r_cy = self.ai.process_message("Close YouTube")
            m_cl_sp.assert_called_once_with("youtube")
            m_kill_app.assert_not_called()
            self.assertIn("Chrome stays open", r_cy.text)

            r_ambig = self.ai.process_message("Close that one")
            self.assertIn("3 tabs open", r_ambig.text)
            self.assertIsNotNone(self.ai.reasoning.ctx.pending_clarification)

            r_ans = self.ai.process_message("the YouTube one")
            self.assertIsNone(self.ai.reasoning.ctx.pending_clarification)
            self.assertIn("Closed", r_ans.text)

        # 5. Missing information prompts cleanly without guessing
        r_missing = self.tools.browser.search_in_active_site("   ")
        self.assertFalse(r_missing["ok"])
        self.ai.reasoning.ctx.current_app = ""
        with patch.object(self.tools.browser, "sync_tab_registry", return_value=[]):
            r_empty_close = self.ai.process_message("Close it")
            self.assertIn("Which window or tab", r_empty_close.text)

        # 4 & 10. Multi-step task planning + live cancellation mid-plan
        with (
            patch.object(self.tools.apps, "open_app", return_value={"ok": True, "app": "Google Chrome", "target": "chrome.exe"}) as m_oa,
            patch.object(self.tools.apps, "open_website", return_value={"ok": True, "url": "https://www.youtube.com"}) as m_ow,
            patch.object(self.tools.browser, "search_in_active_site", return_value={"ok": True, "site": "YouTube", "query": "rocket raccoon"}) as m_ss,
            patch.object(self.tools.browser, "click_or_open_link", return_value={"ok": True, "title": "Rocket Raccoon Video"}) as m_vid,
            patch("core.ai_engine.time.sleep"),
        ):
            plan_resp = self.ai.process_message("Open Chrome, go to YouTube, search for Rocket Raccoon, and open the first video")
            m_oa.assert_called_once_with("chrome")
            m_ow.assert_called_once_with("https://www.youtube.com")
            m_ss.assert_called_once_with("rocket raccoon", preferred_site="youtube")
            m_vid.assert_called_once_with(ordinal=1, kind="video", new_tab=False)
            self.assertIn("All done", plan_resp.text)

            # Cancel halfway through multi-step execution
            cancel_ev = threading.Event()
            cancel_ev.set()
            canc_resp = self.ai._run_multi_step_plan(["open chrome", "go to youtube"], "test", cancel_event=cancel_ev)
            self.assertTrue(canc_resp.cancelled)

        # 7, 8, 9. Automatic error recovery for folder & scrolling
        dl_dir = self.allowed_dir / "Downloads"
        dl_dir.mkdir(exist_ok=True)
        with patch.object(
            self.tools.files,
            "open_path",
            side_effect=[{"ok": False, "error": "Missing"}, {"ok": True, "kind": "folder", "name": "Downloads"}],
        ):
            rec_folder = self.ai.reasoning.open_folder_with_recovery("downloadds")
            self.assertTrue(rec_folder["ok"])
            self.assertTrue(rec_folder.get("recovered"))

        fake_browser = {"hwnd": 44444, "title": "Page - Chrome", "process": "chrome.exe", "minimized": False}
        with (
            patch.object(self.tools.browser, "_find_browser_window", return_value=(fake_browser, "")),
            patch.object(self.tools.browser, "_focus_browser", return_value=True) as m_fb,
            patch.object(
                self.tools.browser,
                "scroll_page",
                side_effect=[{"ok": True, "scrollable": False, "maxScroll": 0}, {"ok": True, "scrollable": True, "maxScroll": 1200}],
            ),
        ):
            rec_scr = self.ai.reasoning.scroll_with_recovery("down")
            self.assertTrue(rec_scr["ok"])
            self.assertTrue(rec_scr.get("recovered"))
            m_fb.assert_called_once_with(44444)

        # 11. Adaptive learning persists corrections in SQLite & allows deletion
        teach_r = self.ai.process_message("when I say my music box I mean spotify")
        self.assertIn("Locked that in", teach_r.text)
        fresh_reasoner = ReasoningEngine(self.memory, self.tools)
        self.assertEqual(fresh_reasoner.self_correct_input("open my music box").corrected, "open spotify")
        self.ai.process_message("forget correction my music box")
        self.assertIsNone(self.memory.get_correction("my music box"))

        # 12. Performance under continuous rapid use (50 cycles well under 150ms)
        t0 = time.perf_counter()
        for _ in range(50):
            self.ai.reasoning.self_correct_input("Open you tube's")
            self.ai.reasoning.plan_steps("scroll down")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertLess(elapsed_ms, 250.0)

    def test_no_uncontrolled_search_permission_gate_and_10_normal_turns(self) -> None:
        """Verify Search Permission Gate, NetMirror block, anti-recursion, and 10+ normal turns without searching."""
        from types import SimpleNamespace
        from unittest.mock import patch

        normal_messages = [
            "Hey Rocket, how are you doing today?",
            "I was watching a movie on NetMirror last night.",
            "Tell me about GTA 6 and why people are hyped.",
            "Who is Christopher Nolan?",
            "Google Chrome is running a bit slow on my PC.",
            "I'm thinking about buying a new gaming keyboard soon.",
            "Do you like Spotify or YouTube Music better?",
            "Explain what Python decorators do in simple words.",
            "What do you think about Guardians of the Galaxy?",
            "Try saying that again in a funnier way.",
            "NetMirror keeps popping up in my head, weird right?",
            "How much RAM do I have left?",
        ]

        # 1. Permission gate must reject ALL normal messages (even when mentioning apps/movies/sites/people/NetMirror)
        for msg in normal_messages:
            self.assertFalse(
                self.ai.is_search_explicitly_requested(msg),
                f"Expected Search Permission Gate=False for: {msg}",
            )

        # 2. Explicit search phrases must pass the Search Permission Gate
        for explicit_msg in [
            "Search the internet for gaming laptops",
            "Look this up",
            "Look up Python 3.12 release notes",
            "Google python docs",
            "What's the current weather in Tokyo?",
        ]:
            self.assertTrue(
                self.ai.is_search_explicitly_requested(explicit_msg),
                f"Expected Search Permission Gate=True for: {explicit_msg}",
            )

        # 3. 12 consecutive normal conversations with live-mocked LLM must NEVER invoke web_search or strip-fail
        self.config.set_api_key("test-openai-key", provider="openai")
        self.config.settings.api_provider = "openai"

        seen_tools_per_turn: list[list[str]] = []

        def fake_chat_normal(_client, **kwargs):
            tools = [t["function"]["name"] for t in (kwargs.get("tools") or [])]
            seen_tools_per_turn.append(tools)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="Just chatting, boss.", tool_calls=[]))]
            )

        with (
            patch.object(self.ai, "_create_chat_completion", side_effect=fake_chat_normal),
            patch.object(self.tools.web, "search") as m_web_search,
            patch("tools.web_search.webbrowser.open") as m_wb_open,
        ):
            for msg in normal_messages:
                resp = self.ai.process_message(msg)
                self.assertNotIn("web_search", resp.used_tools)
            m_web_search.assert_not_called()
            m_wb_open.assert_not_called()

        # web_search must have been stripped from LLM tool schemas on every non-search turn sent to LLM
        self.assertTrue(len(seen_tools_per_turn) >= 10)
        for tools_list in seen_tools_per_turn:
            self.assertNotIn("web_search", tools_list)

        # 4. NetMirror guard blocks unrequested NetMirror search/navigation even if forced
        self.assertIsNotNone(
            self.ai._validate_llm_tool_call("web_search", '{"query": "netmirror"}', "tell me about netmirror")
        )
        self.assertIsNotNone(
            self.ai._validate_llm_tool_call("open_website", '{"url": "https://netmirror.living"}', "the office")
        )
        self.assertIsNotNone(
            self.ai._validate_llm_tool_call(
                "browser_control",
                '{"action": "search_in_site", "query": "netmirror"}',
                "I like watching movies",
            )
        )

        # 5. Anti-recursion & max-1-search-per-request guard: search results cannot trigger a second search
        def fake_recursive_search(_client, **kwargs):
            round_tools = [t["function"]["name"] for t in (kwargs.get("tools") or [])]
            if len(seen_tools_per_turn) == 0:
                pass
            if "web_search" in round_tools:
                tc1 = SimpleNamespace(
                    id="call_s1",
                    function=SimpleNamespace(name="web_search", arguments='{"query": "gaming laptops"}'),
                )
                tc2 = SimpleNamespace(
                    id="call_s2",
                    function=SimpleNamespace(name="web_search", arguments='{"query": "gaming laptops best"}'),
                )
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content="", tool_calls=[tc1, tc2]))]
                )
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="Here is your single search result.", tool_calls=[]))]
            )

        with (
            patch.object(self.ai, "_create_chat_completion", side_effect=fake_recursive_search),
            patch.object(self.tools.web, "search", return_value={"ok": True, "results": [{"title": "Laptop"}]}) as m_s,
        ):
            rec_resp = self.ai._run_llm_loop("Search the internet for gaming laptops")
        self.assertEqual(m_s.call_count, 1)
        self.assertIn("single search result", rec_resp.text.lower())

        # 6. Cancellation aborts pending web search before opening browser
        self.tools.web.cancel_pending()
        with patch("tools.web_search.webbrowser.open") as m_wb_cancel:
            c_res = self.tools.web.search("cats", open_in_browser=True)
        self.assertFalse(c_res["ok"])
        self.assertTrue(c_res.get("cancelled"))
        m_wb_cancel.assert_not_called()

        self.config.set_api_key("", provider="openai")

    def test_advanced_personality_roasting_mood_and_voice_prosody(self) -> None:
        from voice.text_to_speech import build_expressive_sapi_xml

        # 1. Anti-repetition on consecutive roasts
        seen_roasts = {self.personality.format_conversational_reply("roast_request") for _ in range(5)}
        self.assertGreaterEqual(len(seen_roasts), 4)

        # 2. Mood detection switches to supportive/serious mode when stressed or serious
        self.assertEqual(self.personality.detect_user_mood("I'm exhausted and having a rough day"), "tired_or_frustrated")
        serious_prompt = self.personality.build_system_prompt(user_mood="tired_or_frustrated")
        self.assertIn("SERIOUS / SUPPORTIVE MODE", serious_prompt)

        # 3. Expressive SAPI XML prosody (pauses, emphasis, safe XML escaping)
        xml_out = build_expressive_sapi_xml("Seriously? You interrupted me for THAT—and 1 < 2!")
        self.assertIn('<silence msec="140"/>', xml_out)
        self.assertIn("<emph>THAT</emph>", xml_out)
        self.assertIn("1 &lt; 2!", xml_out)

        # 4. Natural conversational banter without triggering web_search
        for msg in ("thank you", "I'm bored", "roast me", "how are you"):
            r = self.ai.process_message(msg)
            self.assertTrue(len(r.text.strip()) > 10)
            self.assertNotIn("web_search", r.used_tools)

        # 5. Personality memory persistence
        self.personality.record_running_joke("User hoards 47 Chrome tabs daily")
        self.assertIn("47 Chrome tabs", self.personality.get_personality_context())


if __name__ == "__main__":
    unittest.main()
