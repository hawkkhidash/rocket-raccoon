from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from core.config import ConfigManager
from core.memory import MemoryStore
from core.specialised_brains import DataAnalysisBrain, ProgrammingBrain, ResearchEvaluator, ScienceBrain
from tools.registry import ToolRegistry


class TestPhase3Specialised(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="rocket_p3_"))
        self.cfg = ConfigManager(app_root=self.tmp / "app")
        self.mem = MemoryStore(self.cfg.db_path)
        self.tools = ToolRegistry(self.cfg, self.mem)

    def tearDown(self) -> None:
        self.mem.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_science_brain(self) -> None:
        sb = ScienceBrain()
        ke = sb.solve("Calculate kinetic energy for mass = 4 kg and velocity = 5 m/s")
        self.assertTrue(ke["ok"])
        self.assertEqual(ke["answer"], "50 J")

        f = sb.solve("Find force for mass 10 kg and acceleration 3 m/s^2")
        self.assertTrue(f["ok"])
        self.assertEqual(f["answer"], "30 N")

        ohm = sb.solve("Ohm's law: current 2 A and resistance 12 ohms")
        self.assertTrue(ohm["ok"])
        self.assertEqual(ohm["answer"], "24 V")

        mol = sb.solve("Molar mass of H2O")
        self.assertTrue(mol["ok"])
        self.assertIn("18.015", mol["answer"])

        ph = sb.solve("pH of 0.001")
        self.assertTrue(ph["ok"])
        self.assertEqual(ph["answer"], "3")

    def test_programming_sandbox_safety_and_execution(self) -> None:
        pb = ProgrammingBrain()
        ok_res = pb.run_python_sandbox("nums = [1, 2, 3, 4]\nprint(sum(nums))")
        self.assertTrue(ok_res["ok"])
        self.assertEqual(ok_res["stdout"].strip(), "10")

        blocked1 = pb.run_python_sandbox("import os\nprint(os.listdir('.'))")
        self.assertFalse(blocked1["ok"])
        self.assertTrue(blocked1["blocked"])

        blocked2 = pb.run_python_sandbox("open('secret.txt', 'w').write('x')")
        self.assertFalse(blocked2["ok"])
        self.assertTrue(blocked2["blocked"])

    def test_data_analysis_and_charting(self) -> None:
        csv_path = self.tmp / "metrics.csv"
        csv_path.write_text(
            "day,sales,ads\n"
            "1,100,10\n"
            "2,120,12\n"
            "3,140,14\n"
            "4,160,16\n"
            "5,180,18\n"
            "6,200,20\n"
            "7,220,22\n"
            "8,240,24\n"
            "9,260,26\n"
            "10,280,28\n"
            "11,300,30\n"
            "12,9999,32\n",
            encoding="utf-8",
        )
        res = DataAnalysisBrain().analyze_file(csv_path, chart_out_dir=self.tmp / "charts")
        self.assertTrue(res["ok"])
        self.assertEqual(res["rows"], 12)
        self.assertIn(9999.0, res["numeric_stats"]["sales"]["outliers"])
        self.assertTrue(Path(res["chart_path"]).exists())
        self.assertIn("causation", res["note"].lower())

    def test_research_evaluator_ranking(self) -> None:
        ranked = ResearchEvaluator().rank_results([
            {"url": "https://randomblog.example.com/post", "title": "Blog"},
            {"url": "https://github.com/python/cpython", "title": "GitHub"},
            {"url": "https://docs.python.org/3/library/math.html", "title": "Docs"},
        ])
        self.assertEqual(ranked[0]["authority_tier"], 1)
        self.assertEqual(ranked[1]["authority_tier"], 2)
        self.assertEqual(ranked[2]["authority_tier"], 3)

    def test_memory_categories_metadata_and_semantic_retrieval(self) -> None:
        self.mem.upsert_memory("architecture", "RIC 6-phase pipeline", category="project", source="analysis", confidence=0.95, confirmed=True)
        self.mem.upsert_memory("favorite_color", "Electric Cyan", category="preference", source="user", confidence=1.0, confirmed=True)
        self.mem.record_feedback("chrome_tab", "Never close Chrome when closing a tab")

        rel = self.mem.retrieve_relevant_memories("What is the RIC pipeline architecture?")
        self.assertTrue(any(m["key"] == "architecture" for m in rel))
        prompt_block = self.mem.format_relevant_memories_for_prompt("RIC pipeline")
        self.assertIn("confirmed", prompt_block)

    def test_tool_registry_phase3_tools(self) -> None:
        r1 = self.tools.execute_tool("solve_science", {"query": "Molar mass of CO2"})
        self.assertTrue(r1["ok"])
        r2 = self.tools.execute_tool("run_python_sandbox", {"code": "print(6 * 7)"})
        self.assertTrue(r2["ok"])
        self.assertEqual(r2["stdout"].strip(), "42")


if __name__ == "__main__":
    unittest.main()
