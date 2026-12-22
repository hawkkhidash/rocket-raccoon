from __future__ import annotations

import shutil
import tempfile
import threading
import unittest
from pathlib import Path

from core.ai_engine import AIEngine
from core.config import ConfigManager
from core.conversation import ConversationManager
from core.intelligence_core import (
    AttachmentInfo,
    ComplexityLevel,
    ModelRole,
    RocketIntelligenceCore,
    TaskCategory,
)
from core.math_engine import MathBrain
from core.memory import MemoryStore
from core.personality import PersonalityEngine
from tools.registry import ToolRegistry


class TestPhase1RIC(unittest.TestCase):
    def setUp(self) -> None:
        self.ric = RocketIntelligenceCore()
        self.brain = MathBrain()

    def test_multi_domain_classification_and_complexity(self) -> None:
        a1 = self.ric.analyze_input("Solve this physics velocity and force equation step by step")
        self.assertIn(TaskCategory.SCIENCE, a1.categories)
        self.assertIn(TaskCategory.COMPLEX_MULTI_DOMAIN, a1.categories)
        self.assertEqual(a1.complexity, ComplexityLevel.COMPLEX)

        a2 = self.ric.analyze_input(
            "What is in this photo?",
            provider="gemini",
            configured_model="gemini-2.5-flash",
            attachments=[AttachmentInfo(kind="image", path="test.png")],
        )
        self.assertIn(TaskCategory.IMAGE_ANALYSIS, a2.categories)
        self.assertEqual(a2.recommended_role, ModelRole.VISION)
        self.assertEqual(a2.recommended_model, "gemini-2.5-flash")

        a3 = self.ric.analyze_input("Hi Rocket", provider="gemini", configured_model="gemini-2.5-pro")
        self.assertIn(TaskCategory.CONVERSATION, a3.categories)
        self.assertEqual(a3.complexity, ComplexityLevel.SIMPLE)
        self.assertEqual(a3.recommended_role, ModelRole.FAST)

    def test_model_router_roles(self) -> None:
        self.assertEqual(
            self.ric.router.select_model("openai", "gpt-4o-mini", "", ModelRole.REASONING),
            "gpt-4o",
        )
        self.assertEqual(
            self.ric.router.select_model("gemini", "gemini-2.5-flash", "", ModelRole.CODING),
            "gemini-2.5-pro",
        )
        self.assertEqual(
            self.ric.router.select_model("gemini", "gemini-2.5-flash", "gemini-2.0-flash", ModelRole.VISION),
            "gemini-2.0-flash",
        )

    def test_response_validator_catches_arithmetic_and_contradiction(self) -> None:
        v1 = self.ric.validate_response("What is 12 + 8?", "12 + 8 = 25")
        self.assertFalse(v1.valid)
        self.assertTrue(any("20" in issue for issue in v1.issues))

        v2 = self.ric.validate_response("Open Chrome", "I have opened Chrome, but it failed to open.")
        self.assertFalse(v2.valid)

        v3 = self.ric.validate_response("What is 12 + 8?", "12 + 8 = 20")
        self.assertTrue(v3.valid)

    def test_expanded_math_brain_domains_and_teaching(self) -> None:
        s1 = self.brain.solve("Solve x + y = 10 and x - y = 2")
        self.assertTrue(s1.ok and s1.verified)
        self.assertIn("6", s1.answer)
        self.assertIn("4", s1.answer)

        s2 = self.brain.solve("dy/dx = 2*y")
        self.assertTrue(s2.ok and s2.verified)
        self.assertIn("exp", s2.answer)

        s3 = self.brain.solve("5 choose 2")
        self.assertTrue(s3.ok and s3.verified)
        self.assertEqual(s3.answer, "10")

        s4 = self.brain.solve("nPr(5, 2)")
        self.assertTrue(s4.ok and s4.verified)
        self.assertEqual(s4.answer, "20")

        s5 = self.brain.solve("sum of 1 to 100")
        self.assertTrue(s5.ok and s5.verified)
        self.assertEqual(s5.answer, "5050")

        s6 = self.brain.solve("dot product of [1, 2, 3] and [4, 5, 6]")
        self.assertTrue(s6.ok and s6.verified)
        self.assertEqual(s6.answer, "32")

        s7 = self.brain.solve("cross product of [1, 0, 0] and [0, 1, 0]")
        self.assertTrue(s7.ok and s7.verified)
        self.assertIn("1", s7.answer)

        s8 = self.brain.solve("magnitude of [3, 4]")
        self.assertTrue(s8.ok and s8.verified)
        self.assertEqual(s8.answer, "5")

        s_undef = self.brain.solve("1 / 0")
        self.assertFalse(s_undef.ok)
        self.assertIn("domain", s_undef.topic)

        hint = self.brain.generate_hint("Solve 3*x + 7 = 22")
        self.assertIn("Hint", hint)
        chk_ok = self.brain.check_student_answer("Solve 3*x + 7 = 22", "5")
        self.assertTrue(chk_ok["correct"])
        chk_bad = self.brain.check_student_answer("Solve 3*x + 7 = 22", "6")
        self.assertFalse(chk_bad["correct"])

    def test_ai_engine_ric_integration_and_cancel(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="rocket_ric_"))
        try:
            cfg = ConfigManager(app_root=tmp / "app")
            cfg.set_api_key("")
            cfg.save_settings()
            mem = MemoryStore(cfg.db_path)
            conv = ConversationManager(mem)
            pers = PersonalityEngine()
            tools = ToolRegistry(cfg, mem)
            ai = AIEngine(cfg, mem, conv, pers, tools)

            resp = ai.process_message("Solve x + y = 10 and x - y = 2")
            self.assertIsNotNone(ai.last_ric_analysis)
            self.assertIn(TaskCategory.MATHEMATICS, ai.last_ric_analysis.categories)
            self.assertIn("6", resp.text)

            ev = threading.Event()
            ev.set()
            resp2 = ai.process_message("Hello Rocket", cancel_event=ev)
            self.assertIsNotNone(resp2)
            mem.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
