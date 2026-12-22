"""Specialised Intelligence Subsystems — Science, Programming (Sandboxed), Data Analysis & Research Evaluation."""

from __future__ import annotations

import ast
import csv
from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any
import urllib.parse

import numpy as np
from PIL import Image, ImageDraw


# ==============================================================================
# 1. SCIENTIFIC INTELLIGENCE (Physics, Chemistry, Biology)
# ==============================================================================

_ATOMIC_MASSES: dict[str, float] = {
    "H": 1.008, "He": 4.0026, "Li": 6.94, "Be": 9.0122, "B": 10.81, "C": 12.011,
    "N": 14.007, "O": 15.999, "F": 18.998, "Ne": 20.180, "Na": 22.990, "Mg": 24.305,
    "Al": 26.982, "Si": 28.085, "P": 30.974, "S": 32.06, "Cl": 35.45, "K": 39.098,
    "Ca": 40.078, "Fe": 55.845, "Cu": 63.546, "Zn": 65.38, "Ag": 107.87, "Au": 196.97,
}


class ScienceBrain:
    """Deterministic Physics, Chemistry, and Science solver with unit tracking."""

    def solve(self, query: str) -> dict[str, Any]:
        q = (query or "").strip()
        low = q.lower()

        # 1. Kinetic Energy: KE = 0.5 * m * v^2
        if "kinetic energy" in low or re.search(r"\bke\b", low):
            m_val = self._extract_unit_val(low, r"(?:mass|m)\s*(?:=|of|is)?\s*(\d+(?:\.\d+)?)\s*(?:kg)?")
            v_val = self._extract_unit_val(low, r"(?:velocity|speed|v)\s*(?:=|of|is)?\s*(\d+(?:\.\d+)?)\s*(?:m/s)?")
            if m_val is not None and v_val is not None:
                ke = 0.5 * m_val * (v_val ** 2)
                return {
                    "ok": True,
                    "domain": "physics_mechanics",
                    "formula": "KE = ½ × m × v²",
                    "answer": f"{ke:g} J",
                    "steps": [
                        f"Given mass m = {m_val:g} kg, velocity v = {v_val:g} m/s",
                        f"KE = 0.5 × {m_val:g} × ({v_val:g})² = {ke:g} Joules",
                    ],
                }

        # 2. Newton's Second Law: F = m * a
        if ("force" in low or "newton" in low) and ("mass" in low or "acceleration" in low):
            m_val = self._extract_unit_val(low, r"(?:mass|m)\s*(?:=|of|is)?\s*(\d+(?:\.\d+)?)\s*(?:kg)?")
            a_val = self._extract_unit_val(low, r"(?:acceleration|a)\s*(?:=|of|is)?\s*(\d+(?:\.\d+)?)\s*(?:m/s\^?2)?")
            if m_val is not None and a_val is not None:
                f_val = m_val * a_val
                return {
                    "ok": True,
                    "domain": "physics_mechanics",
                    "formula": "F = m × a",
                    "answer": f"{f_val:g} N",
                    "steps": [
                        f"Given m = {m_val:g} kg, a = {a_val:g} m/s²",
                        f"F = {m_val:g} × {a_val:g} = {f_val:g} N",
                    ],
                }

        # 3. Ohm's Law: V = I * R
        if any(k in low for k in ("ohm", "voltage", "resistance", "current")):
            i_val = self._extract_unit_val(low, r"(?:current|i)\s*(?:=|of|is)?\s*(\d+(?:\.\d+)?)\s*(?:a|amps?)?")
            r_val = self._extract_unit_val(low, r"(?:resistance|r)\s*(?:=|of|is)?\s*(\d+(?:\.\d+)?)\s*(?:ohm|ohms|ω)?")
            v_val = self._extract_unit_val(low, r"(?:voltage|v)\s*(?:=|of|is)?\s*(\d+(?:\.\d+)?)\s*(?:v|volts?)?")
            if i_val is not None and r_val is not None and v_val is None:
                v_calc = i_val * r_val
                return {
                    "ok": True,
                    "domain": "physics_electricity",
                    "formula": "V = I × R",
                    "answer": f"{v_calc:g} V",
                    "steps": [f"V = {i_val:g} A × {r_val:g} Ω = {v_calc:g} V"],
                }
            if v_val is not None and r_val is not None and r_val != 0 and i_val is None:
                i_calc = v_val / r_val
                return {
                    "ok": True,
                    "domain": "physics_electricity",
                    "formula": "I = V / R",
                    "answer": f"{i_calc:g} A",
                    "steps": [f"I = {v_val:g} V / {r_val:g} Ω = {i_calc:g} A"],
                }

        # 4. Chemistry Molar Mass: e.g. "molar mass of H2O" or "molecular weight of CO2"
        m_mol = re.search(r"(?:molar\s+mass|molecular\s+(?:mass|weight))\s+(?:of\s+)?([A-Za-z0-9]+)", q, re.IGNORECASE)
        if m_mol:
            formula = m_mol.group(1)
            mass_res = self.molar_mass(formula)
            if mass_res["ok"]:
                return mass_res

        # 5. Chemistry pH: "pH of [H+] = 1e-3" or "pH of 0.001 M H+"
        m_ph = re.search(r"ph\s+(?:of|=|for)?.*?(\d+(?:\.\d+)?(?:e[+-]?\d+)?)", low)
        if "ph" in low and m_ph:
            h_conc = float(m_ph.group(1))
            if h_conc > 0:
                ph = -math.log10(h_conc)
                return {
                    "ok": True,
                    "domain": "chemistry_acids_bases",
                    "formula": "pH = -log10([H⁺])",
                    "answer": f"{ph:.4g}",
                    "steps": [f"pH = -log10({h_conc:g}) = {ph:.4g}"],
                }

        return {"ok": False, "error": "No deterministic scientific formula matched; escalate to LLM + SymPy."}

    @staticmethod
    def _extract_unit_val(text: str, pattern: str) -> float | None:
        m = re.search(pattern, text, re.IGNORECASE)
        return float(m.group(1)) if m else None

    def molar_mass(self, formula: str) -> dict[str, Any]:
        tokens = re.findall(r"([A-Z][a-z]?)(\d*)", formula)
        if not tokens or "".join(f"{el}{cnt}" for el, cnt in tokens) != formula:
            return {"ok": False, "error": f"Could not parse chemical formula '{formula}'."}
        total = 0.0
        breakdown: list[str] = []
        for el, cnt_s in tokens:
            if el not in _ATOMIC_MASSES:
                return {"ok": False, "error": f"Unknown element '{el}' in formula."}
            cnt = int(cnt_s) if cnt_s else 1
            part = _ATOMIC_MASSES[el] * cnt
            total += part
            breakdown.append(f"{el}({ _ATOMIC_MASSES[el] }) × {cnt} = {part:.3f}")
        return {
            "ok": True,
            "domain": "chemistry_stoichiometry",
            "formula": "M = Σ(atomic_mass × count)",
            "answer": f"{total:.3f} g/mol",
            "steps": breakdown + [f"Total molar mass of {formula} = {total:.3f} g/mol"],
        }


# ==============================================================================
# 2. PROGRAMMING & SANDBOXED EXECUTION
# ==============================================================================

class ProgrammingBrain:
    """AST validation, error diagnosis, and isolated sandboxed Python execution."""

    _FORBIDDEN_IMPORTS = {
        "os", "subprocess", "shutil", "socket", "ctypes", "winreg",
        "http", "urllib", "requests", "httpx", "pathlib", "sys",
    }
    _FORBIDDEN_CALLS = {"eval", "exec", "open", "__import__", "compile", "input"}

    def check_python_safety(self, code: str) -> tuple[bool, str]:
        try:
            tree = ast.parse(code)
        except SyntaxError as exc:
            return False, f"SyntaxError on line {exc.lineno}: {exc.msg}"

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top in self._FORBIDDEN_IMPORTS:
                        return False, f"Blocked import '{top}' in sandboxed execution."
            elif isinstance(node, ast.ImportFrom):
                top = (node.module or "").split(".")[0]
                if top in self._FORBIDDEN_IMPORTS:
                    return False, f"Blocked import '{top}' in sandboxed execution."
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id in self._FORBIDDEN_CALLS:
                    return False, f"Blocked builtin '{node.func.id}()' in sandboxed execution."
        return True, ""

    def run_python_sandbox(self, code: str, timeout_sec: float = 5.0) -> dict[str, Any]:
        safe, reason = self.check_python_safety(code)
        if not safe:
            return {"ok": False, "stdout": "", "stderr": reason, "blocked": True}

        with tempfile.TemporaryDirectory(prefix="rocket_sandbox_") as tmp:
            script_path = Path(tmp) / "snippet.py"
            script_path.write_text(code, encoding="utf-8")
            # Strip sensitive env vars; run isolated (-I) in temp dir
            clean_env = {"PATH": "", "PYTHONIOENCODING": "utf-8"}
            try:
                proc = subprocess.run(
                    [sys.executable, "-I", str(script_path)],
                    cwd=tmp,
                    env=clean_env,
                    capture_output=True,
                    text=True,
                    timeout=timeout_sec,
                    check=False,
                )
                return {
                    "ok": proc.returncode == 0,
                    "returncode": proc.returncode,
                    "stdout": proc.stdout[:4000],
                    "stderr": proc.stderr[:2000],
                    "blocked": False,
                }
            except subprocess.TimeoutExpired:
                return {"ok": False, "stdout": "", "stderr": f"Execution timed out after {timeout_sec}s.", "blocked": False}
            except Exception as exc:
                return {"ok": False, "stdout": "", "stderr": str(exc), "blocked": False}


# ==============================================================================
# 3. DATA ANALYSIS & VISUALISATION
# ==============================================================================

class DataAnalysisBrain:
    """Statistical analysis, missing-value check, correlation, outlier detection & chart generation."""

    def analyze_file(self, path: str | Path, chart_out_dir: str | Path | None = None) -> dict[str, Any]:
        p = Path(path)
        if not p.exists() or not p.is_file():
            return {"ok": False, "error": f"Dataset not found: {p}"}

        rows: list[dict[str, Any]] = []
        ext = p.suffix.lower()
        try:
            if ext == ".csv":
                with p.open("r", encoding="utf-8", errors="replace", newline="") as f:
                    rows = list(csv.DictReader(f))
            elif ext == ".json":
                data = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                if isinstance(data, list):
                    rows = [r for r in data if isinstance(r, dict)]
            else:
                return {"ok": False, "error": f"Unsupported dataset format '{ext}'. Use CSV or JSON."}
        except Exception as exc:
            return {"ok": False, "error": f"Failed to load dataset: {exc}"}

        if not rows:
            return {"ok": False, "error": "Dataset is empty."}

        cols = list(rows[0].keys())
        numeric_stats: dict[str, dict[str, Any]] = {}
        missing_counts: dict[str, int] = {}
        numeric_vectors: dict[str, np.ndarray] = {}

        for col in cols:
            vals: list[float] = []
            missing = 0
            for r in rows:
                raw = str(r.get(col, "")).strip()
                if raw == "" or raw.lower() in ("na", "nan", "null", "none"):
                    missing += 1
                    continue
                try:
                    vals.append(float(raw))
                except ValueError:
                    pass
            missing_counts[col] = missing
            if len(vals) >= 2:
                arr = np.array(vals, dtype=float)
                numeric_vectors[col] = arr
                mean = float(np.mean(arr))
                std = float(np.std(arr))
                outliers = [
                    float(v) for v in arr if std > 1e-12 and abs(v - mean) / std > 2.5
                ]
                # Linear trend slope
                x = np.arange(len(arr), dtype=float)
                slope = float(np.polyfit(x, arr, 1)[0]) if len(arr) >= 2 else 0.0
                numeric_stats[col] = {
                    "count": int(len(arr)),
                    "mean": round(mean, 4),
                    "median": round(float(np.median(arr)), 4),
                    "std": round(std, 4),
                    "min": round(float(np.min(arr)), 4),
                    "max": round(float(np.max(arr)), 4),
                    "trend_slope": round(slope, 4),
                    "outliers": outliers[:10],
                }

        correlations: dict[str, float] = {}
        num_cols = list(numeric_vectors.keys())
        for i in range(len(num_cols)):
            for j in range(i + 1, len(num_cols)):
                c1, c2 = num_cols[i], num_cols[j]
                v1, v2 = numeric_vectors[c1], numeric_vectors[c2]
                if len(v1) == len(v2) and np.std(v1) > 1e-12 and np.std(v2) > 1e-12:
                    r_val = float(np.corrcoef(v1, v2)[0, 1])
                    correlations[f"{c1} vs {c2}"] = round(r_val, 4)

        chart_path = ""
        if chart_out_dir and numeric_vectors:
            first_col = num_cols[0]
            chart_path = self._render_bar_chart(
                numeric_vectors[first_col][:20],
                title=f"{p.name} — {first_col}",
                out_path=Path(chart_out_dir) / f"{p.stem}_{first_col}_chart.png",
            )

        return {
            "ok": True,
            "rows": len(rows),
            "columns": cols,
            "missing_counts": missing_counts,
            "numeric_stats": numeric_stats,
            "correlations": correlations,
            "note": "Correlation does not imply causation. Missing values were preserved, not invented.",
            "chart_path": chart_path,
        }

    @staticmethod
    def _render_bar_chart(values: np.ndarray, title: str, out_path: Path) -> str:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        w, h = 640, 320
        img = Image.new("RGB", (w, h), (10, 20, 38))
        draw = ImageDraw.Draw(img)
        draw.text((16, 10), title[:60], fill=(0, 217, 255))
        n = len(values)
        if n > 0:
            vmin, vmax = float(np.min(values)), float(np.max(values))
            span = max(1e-9, vmax - vmin if vmax > vmin else abs(vmax) or 1.0)
            base_y = h - 30
            max_bar_h = h - 70
            bar_w = max(8, (w - 48) // n - 4)
            for idx, val in enumerate(values):
                norm = (float(val) - min(0.0, vmin)) / max(1e-9, vmax - min(0.0, vmin))
                bh = max(4, int(norm * max_bar_h))
                x0 = 24 + idx * (bar_w + 4)
                y0 = base_y - bh
                draw.rectangle((x0, y0, x0 + bar_w, base_y), fill=(0, 217, 255), outline=(8, 123, 255))
        img.save(out_path, format="PNG")
        return str(out_path)


# ==============================================================================
# 4. RESEARCH SOURCE EVALUATION
# ==============================================================================

class ResearchEvaluator:
    """Ranks web research results by source authority tier."""

    _TIER_1_DOMAINS = (
        "docs.python.org", "developer.mozilla.org", "learn.microsoft.com",
        "support.microsoft.com", "nasa.gov", "nih.gov", "ietf.org", "w3.org",
    )
    _TIER_2_DOMAINS = ("arxiv.org", "github.com", "wikipedia.org", "pypi.org", "stackoverflow.com")

    def score_url(self, url: str) -> tuple[int, str]:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        if any(host == d or host.endswith("." + d) for d in self._TIER_1_DOMAINS) or host.endswith((".gov", ".edu")):
            return 1, "official_or_academic"
        if any(host == d or host.endswith("." + d) for d in self._TIER_2_DOMAINS):
            return 2, "primary_or_reference"
        return 3, "general_web"

    def rank_results(self, results: list[dict[str, Any]]) -> list[dict[str, Any]]:
        enriched: list[dict[str, Any]] = []
        for item in results:
            url = str(item.get("url") or "")
            tier, label = self.score_url(url)
            copy = dict(item)
            copy["authority_tier"] = tier
            copy["source_type"] = label
            enriched.append(copy)
        enriched.sort(key=lambda x: x["authority_tier"])
        return enriched
