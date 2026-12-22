from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from core.ai_engine import AIEngine
from core.benchmark import IntelligenceBenchmark
from core.config import ConfigManager
from core.conversation import ConversationManager
from core.diagnostics import DiagnosticsEngine, STATUS_WORKING
from core.memory import MemoryStore
from core.personality import PersonalityEngine
from tools.registry import ToolRegistry
from voice.speech_to_text import SpeechToTextEngine
from voice.text_to_speech import TextToSpeechEngine


class TestPhase5And6UnifiedDiagnosticsBenchmark(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="rocket_p56_"))
        self.cfg = ConfigManager(app_root=self.tmp / "app")
        self.cfg.set_api_key("")
        self.cfg.save_settings()
        self.mem = MemoryStore(self.cfg.db_path)
        self.conv = ConversationManager(self.mem)
        self.pers = PersonalityEngine()
        self.tools = ToolRegistry(self.cfg, self.mem)
        self.ai = AIEngine(self.cfg, self.mem, self.conv, self.pers, self.tools)

    def tearDown(self) -> None:
        self.mem.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_unified_ric_routing_math_science_and_data(self) -> None:
        r_math = self.ai.process_message("What is 125 multiplied by 48?")
        self.assertIn("6000", r_math.text)

        r_sci = self.ai.process_message("Calculate kinetic energy for mass 4 kg and velocity 5 m/s")
        self.assertIn("50 J", r_sci.text)
        self.assertIn("science_brain", r_sci.used_tools)

        csv_path = self.tmp / "sample.csv"
        csv_path.write_text("x,y\n1,10\n2,20\n3,30\n", encoding="utf-8")
        r_data = self.ai.process_message("Analyze stats and correlations", attachments=[str(csv_path)])
        self.assertIn("data_analysis", r_data.used_tools)
        self.assertIn("causation", r_data.text.lower())

    def test_diagnostics_engine_and_benchmark(self) -> None:
        eng = DiagnosticsEngine()
        items = eng.run_all(config=self.cfg, memory=self.mem, tools=self.tools)
        by_name = {i.name: i for i in items}
        self.assertEqual(by_name["Mathematical Brain"].status, STATUS_WORKING)
        self.assertEqual(by_name["Scientific Brain"].status, STATUS_WORKING)
        self.assertEqual(by_name["Programming Sandbox"].status, STATUS_WORKING)
        self.assertEqual(by_name["Memory Database"].status, STATUS_WORKING)
        report_txt = eng.format_report(items)
        self.assertIn("Mathematical Brain", report_txt)

        bench_path = self.tmp / "benchmarks.json"
        rep = IntelligenceBenchmark().run(record_path=bench_path)
        self.assertEqual(rep["accuracy_pct"], 100.0)
        self.assertTrue(bench_path.exists())
        saved = json.loads(bench_path.read_text(encoding="utf-8"))
        self.assertEqual(len(saved), 1)

    def test_settings_diagnostics_tab_smoke(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from ui.settings_window import SettingsView

        app = QApplication.instance() or QApplication([])
        tts = TextToSpeechEngine()
        stt = SpeechToTextEngine(self.cfg)
        sv = SettingsView(self.cfg, self.mem, self.conv, self.ai, tts, stt)
        sv._run_diagnostics()
        self.assertIn("Mathematical Brain", sv.diag_output.toPlainText())
        sv._run_benchmark()
        self.assertIn("100.0%", sv.diag_output.toPlainText())
        sv.deleteLater()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
