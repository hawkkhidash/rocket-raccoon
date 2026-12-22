from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
import wave
import zipfile

import docx
from PIL import Image, ImageDraw

from core.ai_engine import AIEngine
from core.config import ConfigManager
from core.conversation import ConversationManager
from core.memory import MemoryStore
from core.multimodal import AudioProcessor, DocumentProcessor, ImageProcessor, VideoProcessor, classify_attachment
from core.personality import PersonalityEngine
from tools.registry import ToolRegistry


class TestPhase2Multimodal(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="rocket_mm_"))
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

    def test_image_inspect_compare_and_followup_context(self) -> None:
        p1 = self.tmp / "img1.png"
        p2 = self.tmp / "img2.png"
        im1 = Image.new("RGB", (200, 200), color="black")
        im1.save(p1)
        im2 = Image.new("RGB", (200, 200), color="black")
        ImageDraw.Draw(im2).rectangle((100, 100, 195, 195), fill="red")
        im2.save(p2)

        proc = ImageProcessor()
        info = proc.inspect(p1)
        self.assertTrue(info.ok)
        self.assertEqual((info.width, info.height), (200, 200))
        self.assertTrue(info.data_uri.startswith("data:image/jpeg;base64,"))

        cmp_res = proc.compare(p1, p2)
        self.assertTrue(cmp_res["ok"])
        self.assertFalse(cmp_res["identical"])
        self.assertEqual(cmp_res["most_changed_region"], "bottom-right")

        # Compare via AIEngine
        resp_cmp = self.ai.process_message("Compare these two images", attachments=[str(p1), str(p2)])
        self.assertIn("bottom-right", resp_cmp.text)

        # Single image + follow-up context retention
        resp1 = self.ai.process_message("What is this image?", attachments=[str(p1)])
        self.assertIn("img1.png", resp1.text)
        resp_follow = self.ai.process_message("What does that image show?")
        self.assertIn("img1.png", resp_follow.text)

    def test_document_parsing_docx_xlsx_pptx_csv_json_and_retrieval(self) -> None:
        dp = DocumentProcessor()

        # DOCX
        docx_path = self.tmp / "notes.docx"
        d = docx.Document()
        d.add_paragraph("Chapter 1: Rocket Propulsion uses liquid oxygen and methane.")
        tbl = d.add_table(rows=2, cols=2)
        tbl.cell(0, 0).text = "Fuel"
        tbl.cell(0, 1).text = "Isp"
        tbl.cell(1, 0).text = "Methalox"
        tbl.cell(1, 1).text = "380s"
        d.save(docx_path)
        parsed_docx = dp.parse(docx_path)
        self.assertTrue(parsed_docx.ok)
        self.assertIn("liquid oxygen", parsed_docx.full_text)
        self.assertEqual(len(parsed_docx.tables), 1)

        # XLSX (minimal valid OOXML)
        xlsx_path = self.tmp / "budget.xlsx"
        with zipfile.ZipFile(xlsx_path, "w") as zf:
            zf.writestr(
                "xl/sharedStrings.xml",
                '<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>Item</t></si><si><t>GPU</t></si></sst>',
            )
            zf.writestr(
                "xl/worksheets/sheet1.xml",
                '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1"><v>500</v></c></row><row r="2"><c r="A2" t="s"><v>1</v></c><c r="B2"><v>1200</v></c></row></sheetData></worksheet>',
            )
        parsed_xlsx = dp.parse(xlsx_path)
        self.assertTrue(parsed_xlsx.ok)
        self.assertIn("GPU | 1200", parsed_xlsx.full_text)

        # PPTX (minimal valid OOXML)
        pptx_path = self.tmp / "deck.pptx"
        with zipfile.ZipFile(pptx_path, "w") as zf:
            zf.writestr(
                "ppt/slides/slide1.xml",
                '<?xml version="1.0"?><p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>Mission Briefing</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>',
            )
            zf.writestr(
                "ppt/slides/slide2.xml",
                '<?xml version="1.0"?><p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>Orbital Velocity Equation v = sqrt(GM/r)</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>',
            )
        parsed_pptx = dp.parse(pptx_path)
        self.assertTrue(parsed_pptx.ok)
        self.assertEqual(len(parsed_pptx.pages), 2)
        chunks = dp.retrieve_relevant_chunks(parsed_pptx, "orbital velocity equation", top_k=1)
        self.assertEqual(chunks[0]["label"], "Slide 2")

        # Document retrieval via AIEngine
        resp_doc = self.ai.process_message("What is the orbital velocity?", attachments=[str(pptx_path)])
        self.assertIn("Slide 2", resp_doc.text)

        # CSV & JSON
        csv_path = self.tmp / "data.csv"
        csv_path.write_text("name,score\nRocket,99\nGroot,85\n", encoding="utf-8")
        self.assertIn("Rocket | 99", dp.parse(csv_path).full_text)

        json_path = self.tmp / "cfg.json"
        json_path.write_text(json.dumps({"engine": "RIC", "version": 2}), encoding="utf-8")
        self.assertIn('"engine": "RIC"', dp.parse(json_path).full_text)

    def test_audio_and_video_processors(self) -> None:
        wav_path = self.tmp / "sample.wav"
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(b"\x00\x00" * 16000)
        ares = AudioProcessor().transcribe(wav_path)
        self.assertTrue(ares["ok"])
        self.assertEqual(ares["duration_sec"], 1.0)
        self.assertEqual(classify_attachment(wav_path).kind, "audio")

        # Video check: missing file returns ok=False honestly
        vres = VideoProcessor().analyze(self.tmp / "missing.mp4")
        self.assertFalse(vres["ok"])

    def test_ui_attachment_bar_and_pill_order(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from ui.chat_widget import HomeChatWidget

        app = QApplication.instance() or QApplication([])
        w = HomeChatWidget(self.tools.system)
        w.add_attachments([str(self.tmp / "a.png"), str(self.tmp / "b.pdf")])
        self.assertFalse(w.attachment_bar.isHidden())
        taken = w.take_attachments()
        self.assertEqual(len(taken), 2)
        self.assertTrue(w.attachment_bar.isHidden())
        p_lay = w.input_pill.layout()
        widgets = [p_lay.itemAt(i).widget() for i in range(p_lay.count())]
        self.assertEqual(widgets[0], w.mic_btn)
        self.assertEqual(widgets[1], w.input_box)
        self.assertEqual(widgets[2], w.vision_btn)
        self.assertEqual(widgets[-1], w.send_btn)
        w.cleanup()
        w.deleteLater()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
