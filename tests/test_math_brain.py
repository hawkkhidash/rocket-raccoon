from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont

from core.ai_engine import AIEngine
from core.config import ConfigManager
from core.conversation import ConversationManager
from core.math_engine import MathBrain, is_math_question
from core.memory import MemoryStore
from core.personality import PersonalityEngine
from tools.registry import ToolRegistry


class TestMathBrainQuestions(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.brain = MathBrain()

    def _assert_math(self, question: str, expected_substrings: list[str], topic_hint: str = "") -> None:
        res = self.brain.solve(question)
        self.assertTrue(res.ok, f"Failed on {question!r}: {res.error}")
        self.assertTrue(res.verified, f"Unverified on {question!r}: {res.verification_note}")
        if topic_hint:
            self.assertIn(topic_hint.lower(), res.topic.lower(), f"Topic mismatch for {question!r}: {res.topic}")
        ans_norm = res.answer.replace(" ", "").lower()
        for sub in expected_substrings:
            self.assertIn(
                sub.replace(" ", "").lower(),
                ans_norm,
                f"Expected {sub!r} in answer {res.answer!r} for {question!r}",
            )

    def test_55_plus_math_questions(self) -> None:
        cases: list[tuple[str, list[str], str]] = [
            # 1-5: Basic Arithmetic
            ("What is 245 + 378?", ["623"], "Arithmetic"),
            ("Calculate 1000 - 467", ["533"], "Arithmetic"),
            ("Multiply 24 by 15", ["360"], "Arithmetic"),
            ("Divide 144 by 12", ["12"], "Arithmetic"),
            ("Evaluate (18 + 6) * 3 - 10", ["62"], "Arithmetic"),
            # 6-10: Fractions, Decimals, Percentages, Ratios
            ("3/4 + 2/5", ["23/20"], "Arithmetic"),
            ("5/6 - 1/3", ["1/2"], "Arithmetic"),
            ("What is 25% of 320?", ["80"], "Percentage"),
            ("What percent of 200 is 50?", ["25%"], "Percentage"),
            ("Simplify ratio 24:36", ["2:3"], "Ratio"),
            # 11-16: Algebraic Identities & Expansion
            ("Solve (x - 8)(x - 10) using an identity", ["x²-18x+80"], ""),
            ("Expand (x + 5)^2", ["x²+10x+25"], ""),
            ("Expand (2*x - 3)^2", ["4x²-12x+9"], ""),
            ("Expand (x + 7)(x - 7)", ["x²-49"], ""),
            ("Expand (x + 2)^3", ["x³+6x²+12x+8"], ""),
            ("Simplify (3*x + 2*x - x) + 4", ["4x+4"], ""),
            # 17-20: Factorisation
            ("Factor x^2 - 5*x + 6", ["(x-3)×(x-2)"], "Factor"),
            ("Factorise x^2 - 16", ["(x-4)×(x+4)"], "Factor"),
            ("Factor 2*x^2 + 7*x + 3", ["(x+3)×(2x+1)"], "Factor"),
            ("Factorise x^3 - 8", ["(x-2)×(x²+2x+4)"], "Factor"),
            # 21-25: Linear, Quadratic & Polynomial Equations
            ("Solve 3*x + 7 = 22", ["5"], "Equation"),
            ("Solve 2*x - 5 = 9", ["7"], "Equation"),
            ("Solve x^2 - 5*x + 6 = 0", ["2", "3"], "Equation"),
            ("Solve x^2 + 4*x + 4 = 0", ["-2"], "Equation"),
            ("Solve 2*x^2 - 8 = 0", ["-2", "2"], "Equation"),
            # 26-29: Roots, Powers & Exponents
            ("Square root of 144", ["12"], ""),
            ("Cube root of 27", ["3"], ""),
            ("2^10", ["1024"], ""),
            ("Square of 19", ["361"], ""),
            # 30-35: Geometry & Mensuration
            ("Area of a circle with radius 7", ["49pi"], "Geometry"),
            ("Circumference of circle with radius 7", ["14pi"], "Geometry"),
            ("Area of triangle with base 10 and height 6", ["30"], "Geometry"),
            ("Area of rectangle with length 12 and width 5", ["60"], "Geometry"),
            ("Volume of sphere with radius 3", ["36pi"], "Mensuration"),
            ("Hypotenuse of right triangle with sides 3 and 4", ["5"], "Geometry"),
            # 36-38: Coordinate Geometry
            ("Distance between (0, 0) and (3, 4)", ["5"], "Coordinate"),
            ("Midpoint of (2, 6) and (8, 10)", ["(5,8)"], "Coordinate"),
            ("Slope between (1, 2) and (3, 6)", ["2"], "Coordinate"),
            # 39-42: Trigonometry
            ("sin(30 degrees)", ["1/2"], "Trig"),
            ("cos(60 degrees)", ["1/2"], "Trig"),
            ("tan(45 degrees)", ["1"], "Trig"),
            ("sin(pi/2)", ["1"], ""),
            # 43-47: Calculus (Diff, Integration, Limits)
            ("Derivative of x^3 + 2*x^2 - 5*x + 1", ["3x²+4x-5"], "Calculus"),
            ("Differentiate sin(x)", ["cos(x)"], "Calculus"),
            ("Integrate 3*x^2 dx", ["x³"], "Calculus"),
            ("Definite integral of x^2 from 0 to 3", ["9"], "Calculus"),
            ("Limit of (x^2 - 1)/(x - 1) as x approaches 1", ["2"], "Calculus"),
            # 48-50: Matrices & Determinants
            ("Determinant of [[1, 2], [3, 4]]", ["-2"], "Matrices"),
            ("Inverse of [[1, 2], [3, 4]]", ["-2", "1"], "Matrices"),
            ("Eigenvalues of [[2, 0], [0, 5]]", ["2", "5"], "Matrices"),
            # 51-52: Complex Numbers
            ("Simplify (3 + 2*i) + (1 - 5*i)", ["4-3i"], ""),
            ("Multiply (2 + 3*i)*(1 - i)", ["5+i"], ""),
            # 53-55: Statistics & Probability
            ("Mean of 10, 20, 30, 40", ["25"], "Stat"),
            ("Median of 3, 9, 1, 7, 5", ["5"], "Stat"),
            ("Probability of getting heads in a coin toss", ["1/2"], "Prob"),
            # 56-59: Number Theory
            ("GCD of 24 and 36", ["12"], "number_theory"),
            ("LCM of 12 and 18", ["36"], "number_theory"),
            ("Is 29 prime?", ["yes"], "number_theory"),
            ("Factorial of 6", ["720"], "number_theory"),
            # 60-61: Word Problems
            ("If a car travels 180 km in 3 hours, what is its speed?", ["60"], "Word"),
            ("Simple interest on principal 1000 at rate 5% for 2 years", ["100"], "Word"),
        ]
        self.assertGreaterEqual(len(cases), 55)
        for q, expected, topic_hint in cases:
            with self.subTest(question=q):
                self._assert_math(q, expected, topic_hint)

    def test_identity_step_formatting_and_adaptive_detail(self) -> None:
        res = self.brain.solve("Solve (x - 8)(x - 10) using an identity")
        self.assertTrue(res.ok)
        detailed = res.format_response(detail="detailed", with_quip=False)
        self.assertIn("Step 1", detailed)
        self.assertIn("Final Answer", detailed)
        self.assertIn("x² - 18x + 80", detailed)

        short = res.format_response(detail="short", with_quip=False)
        self.assertLess(len(short), len(detailed))
        self.assertIn("Final Answer", short)


class TestMathIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="rocket_math_test_"))
        self.config = ConfigManager(app_root=self.tmp / "app")
        self.config.set_api_key("")
        self.config.save_settings()
        self.memory = MemoryStore(self.config.db_path)
        self.conversation = ConversationManager(self.memory)
        self.personality = PersonalityEngine()
        self.tools = ToolRegistry(self.config, self.memory)
        self.engine = AIEngine(
            self.config,
            self.memory,
            self.conversation,
            self.personality,
            self.tools,
        )

    def tearDown(self) -> None:
        self.memory.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_is_math_question_detection(self) -> None:
        self.assertTrue(is_math_question("Solve (x - 8)(x - 10)"))
        self.assertTrue(is_math_question("What is 25% of 400?"))
        self.assertTrue(is_math_question("Derivative of x^3"))
        self.assertFalse(is_math_question("Open Chrome"))
        self.assertFalse(is_math_question("What's the weather in Delhi?"))

    def test_solve_math_tool_registry(self) -> None:
        out = self.tools.execute_tool("solve_math", {"question": "Solve x^2 - 9 = 0", "detail": "detailed"})
        self.assertTrue(out.get("ok"))
        self.assertTrue(out.get("verified"))
        self.assertIn("3", out.get("answer", ""))
        self.assertIn("formatted", out)

    def test_ai_engine_routes_math_locally_without_web_search(self) -> None:
        with patch.object(self.engine.tools, "execute_tool", wraps=self.engine.tools.execute_tool) as spy:
            resp = self.engine.process_message("Solve (x - 8)(x - 10) using an identity")
            for call in spy.call_args_list:
                self.assertNotEqual(call.args[0], "web_search")
        self.assertIn("80", resp.text)
        self.assertIn("Final Answer", resp.text)

    def test_analyze_math_image_with_ocr_fallback_and_unreadable_guard(self) -> None:
        img_path = self.tmp / "math_eq.png"
        img = Image.new("RGB", (600, 180), color="white")
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("arial.ttf", 48)
        except Exception:
            font = ImageFont.load_default()
        draw.text((30, 50), "25 + 17 =", fill="black", font=font)
        img.save(img_path)

        with patch.object(
            self.tools.screen_inspector.ocr,
            "recognize_image",
            return_value={"ok": True, "lines": [{"text": "25 + 17 ="}]},
        ):
            resp = self.engine.analyze_math_image(str(img_path), "Solve this")
        self.assertIn("42", resp.text)

        # Unreadable blank image without OCR or Vision API must ask for clarification, never guess
        blank_path = self.tmp / "blank.png"
        Image.new("RGB", (200, 100), color="white").save(blank_path)
        with patch.object(
            self.tools.screen_inspector.ocr,
            "recognize_image",
            return_value={"ok": True, "lines": []},
        ):
            resp_blank = self.engine.analyze_math_image(str(blank_path))
        self.assertTrue(
            "clear" in resp_blank.text.lower() or "read" in resp_blank.text.lower(),
            f"Expected clarification request, got: {resp_blank.text!r}",
        )


if __name__ == "__main__":
    unittest.main()
