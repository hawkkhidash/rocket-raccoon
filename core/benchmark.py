"""Intelligence Benchmark Suite — Evaluates Math, Science, Classification, Sandbox & Memory."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Any

from core.intelligence_core import RocketIntelligenceCore, TaskCategory
from core.math_engine import MathBrain
from core.specialised_brains import ProgrammingBrain, ScienceBrain


class IntelligenceBenchmark:
    """Runs reproducible intelligence benchmarks and logs historical results."""

    def run(self, record_path: str | Path | None = None) -> dict[str, Any]:
        t_start = time.perf_counter()
        math_brain = MathBrain()
        sci_brain = ScienceBrain()
        prog_brain = ProgrammingBrain()
        ric = RocketIntelligenceCore()

        checks: list[tuple[str, bool]] = []

        # Math
        for q, expected in [
            ("125 * 48", "6000"),
            ("Solve (x - 8)(x - 10) using an identity", "x² - 18x + 80"),
            ("Solve x + y = 10 and x - y = 2", "6"),
            ("Derivative of x^3", "3x²"),
        ]:
            sol = math_brain.solve(q)
            checks.append((f"math:{q}", sol.ok and sol.verified and expected in sol.answer))

        # Science
        ke = sci_brain.solve("Kinetic energy for mass 4 kg and velocity 5 m/s")
        checks.append(("science:ke", ke.get("ok", False) and ke.get("answer") == "50 J"))
        mol = sci_brain.solve("Molar mass of CO2")
        checks.append(("science:co2", mol.get("ok", False) and "44.009" in mol.get("answer", "")))

        # RIC Classification
        a1 = ric.analyze_input("Solve this physics velocity equation step by step")
        checks.append(("ric:multi_domain", TaskCategory.COMPLEX_MULTI_DOMAIN in a1.categories))

        # Programming Sandbox
        p_ok = prog_brain.run_python_sandbox("print(sum(range(1, 11)))")
        checks.append(("prog:exec", p_ok.get("ok", False) and p_ok.get("stdout", "").strip() == "55"))
        p_blk = prog_brain.run_python_sandbox("import os")
        checks.append(("prog:sandbox_block", not p_blk.get("ok", True) and p_blk.get("blocked", False)))

        passed = sum(1 for _, ok in checks if ok)
        total = len(checks)
        elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        report = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "passed": passed,
            "total": total,
            "accuracy_pct": round((passed / max(1, total)) * 100.0, 2),
            "elapsed_ms": elapsed_ms,
            "details": [{"name": n, "ok": ok} for n, ok in checks],
        }

        if record_path is not None:
            p = Path(record_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            history: list[dict[str, Any]] = []
            if p.exists():
                try:
                    history = json.loads(p.read_text(encoding="utf-8"))
                except Exception:
                    history = []
            history.append(report)
            p.write_text(json.dumps(history[-25:], indent=2), encoding="utf-8")

        return report
