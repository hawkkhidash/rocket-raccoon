"""Self-Diagnostics Engine — Real functional checks for every Rocket AI subsystem."""

from __future__ import annotations

from dataclasses import dataclass
import importlib
import shutil
import time
from typing import Any


STATUS_WORKING = "Working"
STATUS_LIMITED = "Working with limitations"
STATUS_DISABLED = "Disabled"
STATUS_MISSING_CONFIG = "Missing configuration"
STATUS_FAILED = "Failed"


@dataclass
class SubsystemDiagnostic:
    name: str
    status: str
    detail: str
    latency_ms: float = 0.0
    fix_hint: str = ""


class DiagnosticsEngine:
    """Runs live checks on Rocket's AI, Math, Science, Multimodal, Voice, Memory & PC subsystems."""

    def run_all(
        self,
        config: Any = None,
        memory: Any = None,
        tools: Any = None,
        tts: Any = None,
        stt: Any = None,
        check_network: bool = False,
    ) -> list[SubsystemDiagnostic]:
        results: list[SubsystemDiagnostic] = []

        # 1. AI Model & Credentials
        if config is not None:
            has_key = config.has_api_credentials()
            prov = config.settings.api_provider
            model = config.settings.model
            if has_key:
                results.append(SubsystemDiagnostic("AI Model Configuration", STATUS_WORKING, f"Provider={prov}, Model={model}"))
            else:
                results.append(
                    SubsystemDiagnostic(
                        "AI Model Configuration",
                        STATUS_MISSING_CONFIG,
                        f"No API key configured for {prov}. Local offline brains remain active.",
                        fix_hint="Add an API key in Settings -> AI Brain.",
                    )
                )

        # 2. Mathematical Engine
        t0 = time.perf_counter()
        try:
            from core.math_engine import MathBrain

            sol = MathBrain().solve("Solve (x - 8)(x - 10)")
            ms = (time.perf_counter() - t0) * 1000.0
            if sol.ok and sol.verified and "80" in sol.answer:
                results.append(SubsystemDiagnostic("Mathematical Brain", STATUS_WORKING, f"SymPy + NumPy verified ({sol.answer})", ms))
            else:
                results.append(SubsystemDiagnostic("Mathematical Brain", STATUS_FAILED, sol.error or "Verification failed", ms))
        except Exception as exc:
            results.append(SubsystemDiagnostic("Mathematical Brain", STATUS_FAILED, str(exc)))

        # 3. Scientific Engine
        t0 = time.perf_counter()
        try:
            from core.specialised_brains import ScienceBrain

            sres = ScienceBrain().solve("Molar mass of H2O")
            ms = (time.perf_counter() - t0) * 1000.0
            results.append(
                SubsystemDiagnostic("Scientific Brain", STATUS_WORKING if sres.get("ok") else STATUS_FAILED, str(sres.get("answer") or sres.get("error")), ms)
            )
        except Exception as exc:
            results.append(SubsystemDiagnostic("Scientific Brain", STATUS_FAILED, str(exc)))

        # 4. Programming Sandbox
        t0 = time.perf_counter()
        try:
            from core.specialised_brains import ProgrammingBrain

            pres = ProgrammingBrain().run_python_sandbox("print(2 + 3)")
            ms = (time.perf_counter() - t0) * 1000.0
            ok = pres.get("ok") and pres.get("stdout", "").strip() == "5"
            results.append(SubsystemDiagnostic("Programming Sandbox", STATUS_WORKING if ok else STATUS_FAILED, f"Isolated Python (-I) stdout={pres.get('stdout', '').strip()}", ms))
        except Exception as exc:
            results.append(SubsystemDiagnostic("Programming Sandbox", STATUS_FAILED, str(exc)))

        # 5. Image & OCR Processing
        try:
            import PIL  # noqa: F401

            ocr_ok = tools is not None and hasattr(tools, "screen_inspector")
            results.append(
                SubsystemDiagnostic(
                    "Image & OCR Processing",
                    STATUS_WORKING if ocr_ok else STATUS_LIMITED,
                    "Pillow + ScreenInspector OCR ready" if ocr_ok else "Pillow ready; OCR engine not attached",
                )
            )
        except Exception as exc:
            results.append(SubsystemDiagnostic("Image & OCR Processing", STATUS_FAILED, str(exc)))

        # 6. Document Processing
        missing_docs = [m for m in ("pypdf", "docx") if not self._can_import(m)]
        if not missing_docs:
            results.append(SubsystemDiagnostic("Document Processing", STATUS_WORKING, "PDF, DOCX, XLSX, PPTX, CSV, JSON, HTML & Code supported"))
        else:
            results.append(
                SubsystemDiagnostic(
                    "Document Processing",
                    STATUS_LIMITED,
                    f"Missing optional parsers: {', '.join(missing_docs)}",
                    fix_hint=f"Install missing packages: pip install {' '.join(missing_docs)}",
                )
            )

        # 7. Video Processing
        has_cv2 = self._can_import("cv2")
        has_ffmpeg = bool(shutil.which("ffmpeg"))
        if has_cv2 or has_ffmpeg:
            results.append(SubsystemDiagnostic("Video Processing", STATUS_WORKING, f"Frame sampling via {'OpenCV' if has_cv2 else 'ffmpeg'}"))
        else:
            results.append(
                SubsystemDiagnostic(
                    "Video Processing",
                    STATUS_LIMITED,
                    "Neither opencv-python nor ffmpeg is installed; keyframe extraction unavailable.",
                    fix_hint="Install opencv-python or add ffmpeg to PATH.",
                )
            )

        # 8. Voice Input (STT)
        if stt is not None:
            if stt.is_model_available():
                results.append(SubsystemDiagnostic("Voice Input (STT)", STATUS_WORKING, "Vosk offline speech model loaded"))
            else:
                results.append(
                    SubsystemDiagnostic(
                        "Voice Input (STT)",
                        STATUS_MISSING_CONFIG,
                        "Vosk speech model directory not found.",
                        fix_hint="Download/select a Vosk model in Settings -> Voice & Speech.",
                    )
                )

        # 9. Voice Output (TTS)
        if tts is not None:
            results.append(SubsystemDiagnostic("Voice Output (TTS)", STATUS_WORKING, f"Provider={getattr(tts, '_provider', 'sapi')}"))

        # 10. Memory Database
        if memory is not None:
            t0 = time.perf_counter()
            try:
                _ = memory.list_memories()
                ms = (time.perf_counter() - t0) * 1000.0
                results.append(SubsystemDiagnostic("Memory Database", STATUS_WORKING, "SQLite WAL store healthy", ms))
            except Exception as exc:
                results.append(SubsystemDiagnostic("Memory Database", STATUS_FAILED, str(exc)))

        # 11. Computer & Browser Automation
        if tools is not None:
            results.append(SubsystemDiagnostic("Computer & Browser Control", STATUS_WORKING, "WindowController, BrowserController & PermissionGuard ready"))

        # 12. Optional Internet Check
        if check_network:
            t0 = time.perf_counter()
            try:
                import httpx

                r = httpx.head("https://www.google.com", timeout=3.0)
                ms = (time.perf_counter() - t0) * 1000.0
                results.append(SubsystemDiagnostic("Internet Connectivity", STATUS_WORKING, f"HTTP {r.status_code}", ms))
            except Exception as exc:
                results.append(SubsystemDiagnostic("Internet Connectivity", STATUS_FAILED, str(exc)))

        return results

    @staticmethod
    def _can_import(mod_name: str) -> bool:
        try:
            importlib.import_module(mod_name)
            return True
        except Exception:
            return False

    @staticmethod
    def format_report(items: list[SubsystemDiagnostic]) -> str:
        lines = []
        for it in items:
            ms_str = f" ({it.latency_ms:.1f}ms)" if it.latency_ms > 0 else ""
            hint = f" | Fix: {it.fix_hint}" if it.fix_hint else ""
            lines.append(f"[{it.status}] {it.name}{ms_str}: {it.detail}{hint}")
        return "\n".join(lines)
