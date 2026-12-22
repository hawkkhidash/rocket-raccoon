"""Multimodal Intelligence Subsystem — Image, Video, Audio & Document processing with retrieval & citations."""

from __future__ import annotations

import base64
import csv
from dataclasses import dataclass, field
import io
import json
import math
import mimetypes
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any
import wave
import xml.etree.ElementTree as ET
import zipfile

from PIL import Image, ImageChops, ImageStat

from core.intelligence_core import AttachmentInfo

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
VIDEO_EXTS = {".mp4", ".avi", ".mkv", ".mov", ".webm"}
AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".ogg", ".flac"}
DATA_EXTS = {".csv", ".xlsx", ".json"}
DOC_EXTS = {
    ".pdf", ".docx", ".doc", ".txt", ".md", ".rtf", ".pptx", ".xml",
    ".html", ".htm", ".py", ".js", ".ts", ".java", ".kt", ".c", ".cpp",
    ".cs", ".rs", ".go", ".php", ".sql", ".ps1", ".sh", ".yaml", ".yml",
}


def classify_attachment(path: str | Path) -> AttachmentInfo:
    p = Path(path)
    ext = p.suffix.lower()
    mime = mimetypes.guess_type(str(p))[0] or "application/octet-stream"
    if ext in IMAGE_EXTS:
        kind = "image"
    elif ext in VIDEO_EXTS:
        kind = "video"
    elif ext in AUDIO_EXTS:
        kind = "audio"
    elif ext in DATA_EXTS:
        kind = "data"
    else:
        kind = "document"
    return AttachmentInfo(kind=kind, path=str(p), mime=mime)


def encode_image_data_uri(path: str | Path, max_dim: int = 1280) -> str:
    p = Path(path)
    with Image.open(p) as im:
        im_copy = im.convert("RGB")
        if max(im_copy.size) > max_dim:
            im_copy.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im_copy.save(buf, format="JPEG", quality=85)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"


@dataclass
class ImageInspection:
    ok: bool
    path: str
    width: int = 0
    height: int = 0
    format_name: str = ""
    data_uri: str = ""
    ocr_lines: list[str] = field(default_factory=list)
    error: str = ""


class ImageProcessor:
    """Validates, encodes, OCRs, and compares uploaded images."""

    def inspect(self, path: str | Path, ocr_engine: Any = None) -> ImageInspection:
        p = Path(path)
        if not p.exists() or not p.is_file():
            return ImageInspection(ok=False, path=str(p), error=f"Image not found: {p}")
        if p.suffix.lower() not in IMAGE_EXTS:
            return ImageInspection(ok=False, path=str(p), error=f"Unsupported image format: {p.suffix}")
        try:
            with Image.open(p) as im:
                w, h = im.size
                fmt = im.format or p.suffix.lstrip(".").upper()
                ocr_lines: list[str] = []
                if ocr_engine is not None:
                    try:
                        res = ocr_engine.recognize_image(im, redact=False)
                        if res.get("ok"):
                            ocr_lines = [
                                str(ln.get("text") or "").strip()
                                for ln in (res.get("lines") or [])
                                if str(ln.get("text") or "").strip()
                            ]
                    except Exception:
                        ocr_lines = []
            return ImageInspection(
                ok=True,
                path=str(p),
                width=w,
                height=h,
                format_name=fmt,
                data_uri=encode_image_data_uri(p),
                ocr_lines=ocr_lines,
            )
        except Exception as exc:
            return ImageInspection(ok=False, path=str(p), error=f"Failed to read image: {exc}")

    def compare(self, path_a: str | Path, path_b: str | Path) -> dict[str, Any]:
        pa, pb = Path(path_a), Path(path_b)
        if not pa.exists() or not pb.exists():
            return {"ok": False, "error": "One or both comparison images do not exist."}
        try:
            with Image.open(pa) as ia, Image.open(pb) as ib:
                size_a, size_b = ia.size, ib.size
                ra = ia.convert("RGB").resize((256, 256), Image.Resampling.BILINEAR)
                rb = ib.convert("RGB").resize((256, 256), Image.Resampling.BILINEAR)
                diff = ImageChops.difference(ra, rb)
                stat = ImageStat.Stat(diff)
                mean_diff = sum(stat.mean) / 3.0
                pct_diff = min(100.0, (mean_diff / 255.0) * 100.0 * 2.5)
                # Find quadrant with highest change
                quads = {
                    "top-left": diff.crop((0, 0, 128, 128)),
                    "top-right": diff.crop((128, 0, 256, 128)),
                    "bottom-left": diff.crop((0, 128, 128, 256)),
                    "bottom-right": diff.crop((128, 128, 256, 256)),
                }
                quad_scores = {
                    name: round(sum(ImageStat.Stat(q).mean) / 3.0, 2)
                    for name, q in quads.items()
                }
                top_region = max(quad_scores, key=lambda k: quad_scores[k])
            return {
                "ok": True,
                "size_a": size_a,
                "size_b": size_b,
                "identical": mean_diff < 0.5 and size_a == size_b,
                "difference_percent": round(pct_diff, 2),
                "most_changed_region": top_region,
                "quadrant_scores": quad_scores,
                "data_uri_a": encode_image_data_uri(pa),
                "data_uri_b": encode_image_data_uri(pb),
            }
        except Exception as exc:
            return {"ok": False, "error": f"Image comparison failed: {exc}"}


@dataclass
class DocumentPage:
    page_num: int
    label: str  # e.g. "Page 1", "Slide 2", "Sheet 'Sales'"
    text: str


@dataclass
class ParsedDocument:
    ok: bool
    path: str
    doc_type: str
    pages: list[DocumentPage] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)
    formulas: list[str] = field(default_factory=list)
    error: str = ""

    @property
    def full_text(self) -> str:
        return "\n\n".join(f"[{p.label}]\n{p.text}" for p in self.pages if p.text.strip())


class DocumentProcessor:
    """Parses PDF, DOCX, XLSX, PPTX, CSV, JSON, HTML, and source/text files with chunked retrieval."""

    _FORMULA_RE = re.compile(r"[A-Za-z0-9\)\]]+\s*=\s*[^,\n]{2,60}")

    def parse(self, path: str | Path) -> ParsedDocument:
        p = Path(path)
        if not p.exists() or not p.is_file():
            return ParsedDocument(ok=False, path=str(p), doc_type="unknown", error=f"File not found: {p}")
        ext = p.suffix.lower()
        try:
            if ext == ".pdf":
                return self._parse_pdf(p)
            if ext == ".docx":
                return self._parse_docx(p)
            if ext == ".xlsx":
                return self._parse_xlsx(p)
            if ext == ".pptx":
                return self._parse_pptx(p)
            if ext == ".csv":
                return self._parse_csv(p)
            if ext == ".json":
                return self._parse_json(p)
            if ext in {".html", ".htm"}:
                return self._parse_html(p)
            return self._parse_text(p)
        except Exception as exc:
            return ParsedDocument(ok=False, path=str(p), doc_type=ext.lstrip("."), error=f"Parse failed: {exc}")

    def _extract_formulas(self, text: str) -> list[str]:
        found = self._FORMULA_RE.findall(text or "")
        return list(dict.fromkeys(f.strip() for f in found))[:25]

    def _parse_pdf(self, p: Path) -> ParsedDocument:
        from pypdf import PdfReader

        reader = PdfReader(str(p))
        pages: list[DocumentPage] = []
        formulas: list[str] = []
        for idx, page in enumerate(reader.pages, start=1):
            txt = (page.extract_text() or "").strip()
            pages.append(DocumentPage(page_num=idx, label=f"Page {idx}", text=txt))
            formulas.extend(self._extract_formulas(txt))
        return ParsedDocument(ok=True, path=str(p), doc_type="pdf", pages=pages, formulas=formulas[:25])

    def _parse_docx(self, p: Path) -> ParsedDocument:
        import docx

        doc = docx.Document(str(p))
        paras = [para.text.strip() for para in doc.paragraphs if para.text.strip()]
        tables: list[str] = []
        for t_idx, tbl in enumerate(doc.tables, start=1):
            rows = [" | ".join(cell.text.strip() for cell in row.cells) for row in tbl.rows]
            tables.append(f"Table {t_idx}:\n" + "\n".join(rows))
        full = "\n".join(paras)
        pages = [DocumentPage(page_num=1, label="Document", text=full)]
        return ParsedDocument(
            ok=True,
            path=str(p),
            doc_type="docx",
            pages=pages,
            tables=tables,
            formulas=self._extract_formulas(full),
        )

    def _parse_xlsx(self, p: Path) -> ParsedDocument:
        """Zero-dependency XLSX reader via zipfile + XML."""
        pages: list[DocumentPage] = []
        tables: list[str] = []
        with zipfile.ZipFile(p, "r") as zf:
            shared: list[str] = []
            if "xl/sharedStrings.xml" in zf.namelist():
                root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in root.iter():
                    if si.tag.endswith("}si"):
                        txt = "".join(t.text or "" for t in si.iter() if t.tag.endswith("}t"))
                        shared.append(txt)
            sheet_names = sorted(
                n for n in zf.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n)
            )
            for s_idx, s_name in enumerate(sheet_names, start=1):
                s_root = ET.fromstring(zf.read(s_name))
                rows_out: list[str] = []
                for row in s_root.iter():
                    if row.tag.endswith("}row"):
                        cells: list[str] = []
                        for c in row:
                            if not c.tag.endswith("}c"):
                                continue
                            ctype = c.attrib.get("t", "")
                            val = ""
                            for child in c:
                                if child.tag.endswith("}v") and child.text is not None:
                                    val = child.text
                                elif child.tag.endswith("}is"):
                                    val = "".join(t.text or "" for t in child.iter() if t.tag.endswith("}t"))
                            if ctype == "s" and val.isdigit() and int(val) < len(shared):
                                val = shared[int(val)]
                            cells.append(val)
                        if any(cells):
                            rows_out.append(" | ".join(cells))
                txt = "\n".join(rows_out)
                pages.append(DocumentPage(page_num=s_idx, label=f"Sheet {s_idx}", text=txt))
                tables.append(f"Sheet {s_idx}:\n{txt}")
        return ParsedDocument(ok=True, path=str(p), doc_type="xlsx", pages=pages, tables=tables)

    def _parse_pptx(self, p: Path) -> ParsedDocument:
        """Zero-dependency PPTX slide reader via zipfile + XML."""
        pages: list[DocumentPage] = []
        with zipfile.ZipFile(p, "r") as zf:
            slide_names = sorted(
                (n for n in zf.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                key=lambda x: int(re.search(r"slide(\d+)\.xml", x).group(1)),  # type: ignore[union-attr]
            )
            for idx, s_name in enumerate(slide_names, start=1):
                root = ET.fromstring(zf.read(s_name))
                texts = [t.text.strip() for t in root.iter() if t.tag.endswith("}t") and t.text and t.text.strip()]
                pages.append(DocumentPage(page_num=idx, label=f"Slide {idx}", text="\n".join(texts)))
        return ParsedDocument(ok=True, path=str(p), doc_type="pptx", pages=pages)

    def _parse_csv(self, p: Path) -> ParsedDocument:
        with p.open("r", encoding="utf-8", errors="replace", newline="") as f:
            reader = list(csv.reader(f))
        lines = [" | ".join(row) for row in reader[:500]]
        txt = "\n".join(lines)
        return ParsedDocument(
            ok=True,
            path=str(p),
            doc_type="csv",
            pages=[DocumentPage(page_num=1, label="CSV Table", text=txt)],
            tables=[txt],
        )

    def _parse_json(self, p: Path) -> ParsedDocument:
        raw = p.read_text(encoding="utf-8", errors="replace")
        try:
            pretty = json.dumps(json.loads(raw), indent=2, ensure_ascii=False)
        except Exception:
            pretty = raw
        return ParsedDocument(
            ok=True,
            path=str(p),
            doc_type="json",
            pages=[DocumentPage(page_num=1, label="JSON", text=pretty)],
        )

    def _parse_html(self, p: Path) -> ParsedDocument:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(p.read_text(encoding="utf-8", errors="replace"), "html.parser")
        for tag in soup(["script", "style"]):
            tag.decompose()
        txt = "\n".join(ln.strip() for ln in soup.get_text("\n").splitlines() if ln.strip())
        return ParsedDocument(
            ok=True,
            path=str(p),
            doc_type="html",
            pages=[DocumentPage(page_num=1, label="HTML", text=txt)],
        )

    def _parse_text(self, p: Path) -> ParsedDocument:
        raw = p.read_text(encoding="utf-8", errors="replace")
        return ParsedDocument(
            ok=True,
            path=str(p),
            doc_type=p.suffix.lstrip(".") or "txt",
            pages=[DocumentPage(page_num=1, label="Document", text=raw)],
            formulas=self._extract_formulas(raw),
        )

    def retrieve_relevant_chunks(
        self,
        doc: ParsedDocument,
        query: str,
        top_k: int = 5,
        chunk_chars: int = 900,
    ) -> list[dict[str, Any]]:
        """Chunk document pages and rank by TF-IDF / keyword overlap with exact page citations."""
        if not doc.ok or not doc.pages:
            return []
        chunks: list[dict[str, Any]] = []
        for page in doc.pages:
            txt = (page.text or "").strip()
            if not txt:
                continue
            for start in range(0, len(txt), chunk_chars - 120):
                piece = txt[start : start + chunk_chars].strip()
                if piece:
                    chunks.append({"label": page.label, "page_num": page.page_num, "text": piece})
                if start + chunk_chars >= len(txt):
                    break
        if not chunks:
            return []

        q_tokens = [w for w in re.findall(r"[a-z0-9_]{2,}", (query or "").lower())]
        if not q_tokens:
            return chunks[:top_k]

        n_docs = len(chunks)
        df: dict[str, int] = {}
        chunk_tokens_list: list[list[str]] = []
        for ch in chunks:
            toks = re.findall(r"[a-z0-9_]{2,}", ch["text"].lower())
            chunk_tokens_list.append(toks)
            for t in set(toks):
                df[t] = df.get(t, 0) + 1

        scored: list[tuple[float, dict[str, Any]]] = []
        for ch, toks in zip(chunks, chunk_tokens_list):
            if not toks:
                continue
            score = 0.0
            for qt in q_tokens:
                tf = toks.count(qt) / max(1, len(toks))
                idf = math.log((1 + n_docs) / (1 + df.get(qt, 0))) + 1.0
                score += tf * idf
            scored.append((score, ch))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [c for _, c in scored[:top_k]]


class VideoProcessor:
    """Samples keyframes and extracts audio when OpenCV or ffmpeg is available."""

    MAX_FILE_BYTES = 500 * 1024 * 1024

    def analyze(self, path: str | Path, max_frames: int = 5) -> dict[str, Any]:
        p = Path(path)
        if not p.exists() or not p.is_file():
            return {"ok": False, "error": f"Video not found: {p}"}
        size = p.stat().st_size
        if size > self.MAX_FILE_BYTES:
            return {"ok": False, "error": f"Video exceeds 500MB safety limit ({size // (1024*1024)} MB)."}

        frames: list[dict[str, Any]] = []
        duration_sec = 0.0
        method = ""

        # Try OpenCV first
        try:
            import cv2  # type: ignore

            cap = cv2.VideoCapture(str(p))
            if cap.isOpened():
                fps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
                total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                duration_sec = total_frames / fps if fps > 0 else 0.0
                step = max(1, total_frames // max(1, max_frames))
                idx = 0
                while idx < total_frames and len(frames) < max_frames:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                    ok, frame = cap.read()
                    if ok and frame is not None:
                        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                        im = Image.fromarray(rgb)
                        im.thumbnail((960, 960), Image.Resampling.LANCZOS)
                        buf = io.BytesIO()
                        im.save(buf, format="JPEG", quality=80)
                        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
                        ts = idx / fps if fps > 0 else 0.0
                        frames.append({"timestamp_sec": round(ts, 2), "data_uri": f"data:image/jpeg;base64,{b64}"})
                    idx += step
                cap.release()
                method = "opencv"
        except ImportError:
            pass

        # Fallback to ffmpeg if on PATH
        ffmpeg_bin = shutil.which("ffmpeg")
        if not frames and ffmpeg_bin:
            with tempfile.TemporaryDirectory() as tmp:
                out_pat = str(Path(tmp) / "frame_%02d.jpg")
                subprocess.run(
                    [ffmpeg_bin, "-y", "-i", str(p), "-vf", "fps=0.5", "-frames:v", str(max_frames), out_pat],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=30,
                    check=False,
                )
                for idx, fp in enumerate(sorted(Path(tmp).glob("frame_*.jpg"))):
                    frames.append({"timestamp_sec": idx * 2.0, "data_uri": encode_image_data_uri(fp, max_dim=960)})
                if frames:
                    method = "ffmpeg"

        if not frames:
            return {
                "ok": False,
                "path": str(p),
                "size_bytes": size,
                "error": "Video frame extraction requires OpenCV (`opencv-python`) or `ffmpeg` on PATH; neither is installed.",
            }
        return {
            "ok": True,
            "path": str(p),
            "method": method,
            "duration_sec": round(duration_sec, 2),
            "frames": frames,
        }


class AudioProcessor:
    """Processes WAV/audio files and transcribes speech via Vosk when available."""

    def transcribe(self, path: str | Path, vosk_model_path: str | Path | None = None) -> dict[str, Any]:
        p = Path(path)
        if not p.exists() or not p.is_file():
            return {"ok": False, "error": f"Audio file not found: {p}"}

        wav_path = p
        temp_dir: tempfile.TemporaryDirectory[str] | None = None
        if p.suffix.lower() != ".wav":
            ffmpeg_bin = shutil.which("ffmpeg")
            if not ffmpeg_bin:
                return {
                    "ok": False,
                    "error": f"Converting {p.suffix} to WAV requires `ffmpeg` on PATH.",
                }
            temp_dir = tempfile.TemporaryDirectory()
            wav_path = Path(temp_dir.name) / "audio.wav"
            subprocess.run(
                [ffmpeg_bin, "-y", "-i", str(p), "-ac", "1", "-ar", "16000", str(wav_path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=30,
                check=False,
            )

        try:
            with wave.open(str(wav_path), "rb") as wf:
                channels = wf.getnchannels()
                rate = wf.getframerate()
                n_frames = wf.getnframes()
                duration = n_frames / float(rate) if rate > 0 else 0.0
                raw_pcm = wf.readframes(n_frames)

            transcript = ""
            if vosk_model_path and Path(vosk_model_path).exists():
                import vosk  # type: ignore

                vosk.SetLogLevel(-1)
                model = vosk.Model(str(vosk_model_path))
                rec = vosk.KaldiRecognizer(model, rate)
                rec.AcceptWaveform(raw_pcm)
                res_json = json.loads(rec.FinalResult())
                transcript = (res_json.get("text") or "").strip()

            return {
                "ok": True,
                "path": str(p),
                "channels": channels,
                "sample_rate": rate,
                "duration_sec": round(duration, 2),
                "transcript": transcript,
            }
        except Exception as exc:
            return {"ok": False, "error": f"Audio processing failed: {exc}"}
        finally:
            if temp_dir is not None:
                temp_dir.cleanup()
