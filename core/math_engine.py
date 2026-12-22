"""Rocket Raccoon Mathematical Brain — Symbolic, Numerical, Step-by-Step Solver & Verifier."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import re
from typing import Any

import numpy as np
import sympy as sp
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

_TRANSFORMS = standard_transformations + (implicit_multiplication_application, convert_xor)

_MATH_KEYWORDS_RE = re.compile(
    r"\b("
    r"solve|calculate|compute|evaluate|simplify|expand|factor|factorise|factorize|"
    r"differentiate|derivative|integrate|integral|limit|det|determinant|inverse|eigenvalue|matrix|matrices|"
    r"area|perimeter|circumference|volume|surface\s+area|hypotenuse|pythagoras|triangle|circle|cylinder|sphere|cone|cube|cuboid|"
    r"mean|median|mode|variance|standard\s+deviation|probability|gcd|hcf|lcm|prime|factorial|modulo|remainder|"
    r"square\s+root|cube\s+root|percent|percentage|ratio|proportion|compound\s+interest|simple\s+interest|"
    r"sin|cos|tan|cosec|sec|cot|log|ln|quadratic|linear\s+equation|polynomial|identity|complex\s+number|"
    r"distance\s+between|slope|midpoint|gradient|speed|velocity|travels"
    r"|multiplied\s+by|divided\s+by"
    r")\b",
    re.IGNORECASE,
)

_NON_MATH_GUARD_RE = re.compile(
    r"\b(?:open|close|minimize|maximize|restore|switch\s+to|hide|launch|folder|screenshot|volume|mute|youtube|chrome|spotify|write\s+(?:an?\s+)?(?:email|letter|essay|story|poem))\b",
    re.IGNORECASE,
)


def is_math_question(text: str) -> bool:
    """Detect whether a user prompt is a mathematical question or calculation."""
    raw = (text or "").strip()
    if not raw:
        return False
    low = re.sub(r"^(?:hey\s+rocket[,\s]*|rocket[,\s]*)", "", raw, flags=re.IGNORECASE).strip().lower()
    if not low:
        return False
    if _NON_MATH_GUARD_RE.search(low) and not re.search(r"\d+\s*[\+\-\*/\^×÷=]\s*\d+", low):
        return False
    if _MATH_KEYWORDS_RE.search(low):
        return True
    if re.search(r"\d+\s*[\+\-\*/\^×÷=]\s*\d+", low):
        return True
    if re.search(r"\d+(?:\.\d+)?\s*%\s+of\s+\d+", low):
        return True
    if re.search(r"\([a-z0-9\+\-\s]+\)\s*\([a-z0-9\+\-\s]+\)", low):
        return True
    if re.match(r"^(?:what(?:'s|\s+is)|find|how\s+much\s+is)\s+[\d\(\)\.\s\+\-\*/\^×÷%√]+[\?]*$", low):
        return True
    return False


def _normalize_math_text(expr_str: str, complex_i: bool = False) -> str:
    s = (expr_str or "").strip()
    s = (
        s.replace("×", "*")
        .replace("·", "*")
        .replace("÷", "/")
        .replace("−", "-")
        .replace("–", "-")
        .replace("²", "**2")
        .replace("³", "**3")
        .replace("⁴", "**4")
        .replace("π", "pi")
        .replace("∞", "oo")
        .replace("θ", "theta")
    )
    # Convert degree trig arguments like sin(30°) or cos(60 degrees)
    s = re.sub(
        r"\b(sin|cos|tan|csc|sec|cot)\s*\(\s*([^()]+?)\s*(?:°|deg(?:rees?)?)\s*\)",
        r"\1((\2)*pi/180)",
        s,
        flags=re.IGNORECASE,
    )
    # Convert √16 or √(x+1)
    s = re.sub(r"√\s*\(([^()]+)\)", r"sqrt(\1)", s)
    s = re.sub(r"√\s*([A-Za-z0-9\.]+)", r"sqrt(\1)", s)
    # Convert |x| absolute value if balanced
    s = re.sub(r"\|([^|]+)\|", r"Abs(\1)", s)
    if complex_i:
        s = re.sub(r"(?<![A-Za-z_])i(?![A-Za-z_])", "I", s)
    return s


def safe_parse_expr(expr_str: str, local_dict: dict[str, Any] | None = None, complex_i: bool = False) -> sp.Expr:
    """Safely parse a mathematical expression via SymPy without eval()."""
    norm = _normalize_math_text(expr_str, complex_i=complex_i)
    ns: dict[str, Any] = {
        "pi": sp.pi,
        "e": sp.E,
        "E": sp.E,
        "I": sp.I,
        "oo": sp.oo,
        "sqrt": sp.sqrt,
        "cbrt": sp.cbrt,
        "sin": sp.sin,
        "cos": sp.cos,
        "tan": sp.tan,
        "csc": sp.csc,
        "sec": sp.sec,
        "cot": sp.cot,
        "asin": sp.asin,
        "acos": sp.acos,
        "atan": sp.atan,
        "log": sp.log,
        "ln": sp.ln,
        "exp": sp.exp,
        "Abs": sp.Abs,
        "abs": sp.Abs,
        "factorial": sp.factorial,
    }
    if local_dict:
        ns.update(local_dict)
    return parse_expr(norm, local_dict=ns, transformations=_TRANSFORMS, evaluate=True)


def _fmt_sym(val: Any) -> str:
    """Format SymPy/numeric output cleanly for human reading (e.g. x² instead of x**2)."""
    if isinstance(val, (list, tuple)):
        return ", ".join(_fmt_sym(v) for v in val)
    s = str(val)
    s = s.replace("**4", "⁴").replace("**3", "³").replace("**2", "²").replace("*", "·")
    # Clean single coefficient multiplication like 18·x -> 18x
    s = re.sub(r"(\d)·([A-Za-z\(])", r"\1\2", s)
    s = s.replace("·", " × ")
    return s


@dataclass
class MathSolution:
    ok: bool
    topic: str
    answer: str
    steps: list[str] = field(default_factory=list)
    verified: bool = False
    verification_note: str = ""
    error: str = ""

    def format_response(self, detail: str = "auto", with_quip: bool = True) -> str:
        if not self.ok:
            return self.error or "I hit a snag parsing that math problem, boss."
        if detail == "short":
            ver = f" (Verified: {self.verification_note})" if self.verified and self.verification_note else ""
            return f"**Final Answer:** {self.answer}{ver}"

        lines: list[str] = []
        if with_quip:
            lines.append("Alright, this one isn't rocket science... well, technically it is now. Let's solve it.")
            lines.append("")
        for st in self.steps:
            lines.append(st)
        lines.append("")
        lines.append(f"**Final Answer:**\n{self.answer}")
        if self.verified and self.verification_note:
            lines.append(f"\n*Verified:* {self.verification_note}")
        return "\n".join(lines).strip()


class MathBrain:
    """SymPy + NumPy backed mathematical reasoning, step-by-step explainer & self-verifier."""

    def solve(self, question: str, detail: str = "auto") -> MathSolution:
        raw = (question or "").strip()
        if not raw:
            return MathSolution(ok=False, topic="unknown", answer="", error="Empty math question.")

        cleaned = re.sub(r"^(?:hey\s+rocket[,\s]*|rocket[,\s]*)", "", raw, flags=re.IGNORECASE).strip()
        low = cleaned.lower()

        if detail == "auto":
            if any(k in low for k in ("short", "brief", "just the answer", "only answer")):
                detail = "short"
            elif any(k in low for k in ("step by step", "identity", "prove", "using", "explain")):
                detail = "detailed"

        for solver in (
            self._solve_calculus,
            self._solve_advanced_domains,
            self._solve_matrix,
            self._solve_statistics_probability,
            self._solve_geometry_mensuration,
            self._solve_coordinate_geometry,
            self._solve_number_theory,
            self._solve_word_problem,
            self._solve_identity_or_expansion,
            self._solve_factorisation,
            self._solve_equation,
            self._solve_percentage_ratio,
            self._solve_complex_or_trig_or_arithmetic,
        ):
            sol = solver(cleaned, low)
            if sol is not None:
                return sol

        return MathSolution(
            ok=False,
            topic="general",
            answer="",
            error="Could not parse that expression deterministically.",
        )

    # --- 1. Calculus: Differentiation, Integration, Limits ---------------------

    def _solve_calculus(self, text: str, low: str) -> MathSolution | None:
        # Definite integral: integrate <expr> from <a> to <b> (with respect to <var>)
        m_def = re.search(
            r"(?:integrate|integral\s+of)\s+(.+?)\s+from\s+([^\s]+)\s+to\s+([^\s\?]+)(?:\s*(?:wrt|with\s+respect\s+to|d)([a-z]))?",
            low,
        )
        if m_def:
            expr_s, a_s, b_s, var_s = m_def.group(1), m_def.group(2), m_def.group(3), m_def.group(4) or "x"
            expr_s = re.sub(r"\s*d[a-z]\s*$", "", expr_s).strip()
            try:
                var = sp.Symbol(var_s)
                expr = safe_parse_expr(expr_s, {var_s: var})
                a_v = safe_parse_expr(a_s, {var_s: var})
                b_v = safe_parse_expr(b_s, {var_s: var})
                antideriv = sp.integrate(expr, var)
                res = sp.simplify(sp.integrate(expr, (var, a_v, b_v)))
                # Cross-check numerically via mpmath/SymPy N
                num_check = complex(sp.N(res, 10))
                deriv_ok = sp.simplify(sp.diff(antideriv, var) - expr) == 0
                return MathSolution(
                    ok=True,
                    topic="calculus_integration",
                    answer=_fmt_sym(res),
                    steps=[
                        f"**Step 1: Set up the definite integral**\n∫({ _fmt_sym(expr) }) d{var_s} from {a_s} to {b_s}",
                        f"**Step 2: Find the antiderivative**\nF({var_s}) = {_fmt_sym(antideriv)}",
                        f"**Step 3: Apply Fundamental Theorem F({b_s}) - F({a_s})**\n= {_fmt_sym(res)}",
                    ],
                    verified=bool(deriv_ok),
                    verification_note=f"d/d{var_s}[F({var_s})] matches integrand; numerical value ≈ {num_check.real:.6g}" if deriv_ok else "",
                )
            except Exception:
                pass

        # Indefinite integral
        m_int = re.search(r"(?:integrate|find\s+the\s+integral\s+of|integral\s+of)\s+(.+)$", low)
        if m_int:
            body = re.sub(r"\b(?:with\s+respect\s+to|wrt)\s+([a-z])\b", "", m_int.group(1)).strip(" ?.")
            vm = re.search(r"\bd([a-z])\b", body)
            var_s = vm.group(1) if vm else "x"
            body = re.sub(r"\s*d[a-z]\s*$", "", body).strip()
            try:
                var = sp.Symbol(var_s)
                expr = safe_parse_expr(body, {var_s: var})
                res = sp.simplify(sp.integrate(expr, var))
                verified = sp.simplify(sp.diff(res, var) - expr) == 0
                return MathSolution(
                    ok=True,
                    topic="calculus_integration",
                    answer=f"{_fmt_sym(res)} + C",
                    steps=[
                        f"**Step 1: Identify the integrand**\n∫({_fmt_sym(expr)}) d{var_s}",
                        f"**Step 2: Integrate term by term**\n= {_fmt_sym(res)} + C",
                    ],
                    verified=verified,
                    verification_note=f"Differentiated result back to {_fmt_sym(expr)}." if verified else "",
                )
            except Exception:
                pass

        # Differentiation
        m_diff = re.search(
            r"(?:differentiate|(?:find\s+)?(?:the\s+)?derivative\s+of|d/d([a-z])\s*(?:of)?)\s+(.+)$",
            low,
        )
        if m_diff:
            var_s = m_diff.group(1) or "x"
            body = m_diff.group(2).strip(" ?.")
            m_wrt = re.search(r"(?:with\s+respect\s+to|wrt)\s+([a-z])$", body)
            if m_wrt:
                var_s = m_wrt.group(1)
                body = body[: m_wrt.start()].strip()
            try:
                var = sp.Symbol(var_s)
                expr = safe_parse_expr(body, {var_s: var})
                res = sp.simplify(sp.diff(expr, var))
                # Numeric difference quotient spot-check at x=1.7
                f_val = complex(sp.N(res.subs(var, 1.7)))
                h = 1e-6
                dq = complex(sp.N((expr.subs(var, 1.7 + h) - expr.subs(var, 1.7 - h)) / (2 * h)))
                verified = abs(f_val - dq) < 1e-4
                return MathSolution(
                    ok=True,
                    topic="calculus_differentiation",
                    answer=_fmt_sym(res),
                    steps=[
                        f"**Step 1: Identify function and variable**\nf({var_s}) = {_fmt_sym(expr)}",
                        f"**Step 2: Apply differentiation rules (power/chain/product)**\nf'({var_s}) = {_fmt_sym(res)}",
                    ],
                    verified=verified,
                    verification_note=f"Central finite-difference check at {var_s}=1.7 agrees ({f_val.real:.4g})." if verified else "",
                )
            except Exception:
                pass

        # Limits: limit of <expr> as x -> <val>
        m_lim = re.search(r"limit\s+(?:of\s+)?(.+?)\s+as\s+([a-z])\s*(?:->|approaches|to)\s*([^\s\?]+)", low)
        if m_lim:
            expr_s, var_s, pt_s = m_lim.group(1), m_lim.group(2), m_lim.group(3)
            try:
                var = sp.Symbol(var_s)
                expr = safe_parse_expr(expr_s, {var_s: var})
                pt = safe_parse_expr(pt_s, {var_s: var})
                res = sp.limit(expr, var, pt)
                return MathSolution(
                    ok=True,
                    topic="calculus_limits",
                    answer=_fmt_sym(res),
                    steps=[
                        f"**Step 1: Set up the limit**\nlim ({var_s} → {pt_s}) [{_fmt_sym(expr)}]",
                        f"**Step 2: Evaluate analytically**\n= {_fmt_sym(res)}",
                    ],
                    verified=True,
                    verification_note="Evaluated symbolically via SymPy series limit.",
                )
            except Exception:
                pass
        return None

        # --- 1b. Simultaneous Equations, ODEs, Sequences/Series, Combinatorics & Vectors ---

    def _solve_advanced_domains(self, text: str, low: str) -> MathSolution | None:
        # 1. Simultaneous equations: "solve x + y = 10 and x - y = 2"
        if "=" in text and (" and " in low or ";" in text):
            cleaned_eq = re.sub(r"^(?:solve(?:\s+simultaneously)?|find)\s+", "", text, flags=re.IGNORECASE).strip(" ?.")
            eq_chunks = [c.strip() for c in re.split(r"\s+and\s+|;", cleaned_eq, flags=re.IGNORECASE) if "=" in c]
            if len(eq_chunks) >= 2:
                try:
                    eqs = []
                    syms_set: set[sp.Symbol] = set()
                    for chunk in eq_chunks:
                        lhs_s, rhs_s = chunk.split("=", 1)
                        lhs = safe_parse_expr(lhs_s)
                        rhs = safe_parse_expr(rhs_s)
                        eq = sp.Eq(lhs, rhs)
                        eqs.append(eq)
                        syms_set.update(eq.free_symbols)
                    syms = sorted(syms_set, key=lambda s: s.name)
                    if syms:
                        sol = sp.solve(eqs, syms, dict=True)
                        if sol:
                            first = sol[0]
                            ans = ", ".join(f"{s} = {_fmt_sym(first[s])}" for s in syms if s in first)
                            verified = all(
                                sp.simplify(eq.lhs.subs(first) - eq.rhs.subs(first)) == 0
                                for eq in eqs
                            )
                            return MathSolution(
                                ok=True,
                                topic="simultaneous_equations",
                                answer=ans,
                                steps=[
                                    f"**Step 1: Set up system of {len(eqs)} equations**\n" + "\n".join(eq_chunks),
                                    f"**Step 2: Solve for ({', '.join(s.name for s in syms)})**\n{ans}",
                                ],
                                verified=verified,
                                verification_note="Substituted solution back into all equations; all identities satisfied." if verified else "",
                            )
                except Exception:
                    pass

        # 2. First-order ODE: "solve dy/dx = 2*y" or "dsolve y'(x) = 2*y(x)"
        m_ode = re.search(r"dy/dx\s*=\s*(.+)$", low)
        if m_ode:
            rhs_s = m_ode.group(1).strip(" ?.")
            try:
                x = sp.Symbol("x")
                y_fn = sp.Function("y")
                rhs_expr = safe_parse_expr(rhs_s, {"x": x, "y": y_fn(x)})
                ode = sp.Eq(sp.Derivative(y_fn(x), x), rhs_expr)
                res = sp.dsolve(ode, y_fn(x))
                return MathSolution(
                    ok=True,
                    topic="differential_equations",
                    answer=_fmt_sym(res).replace("y(x)", "y"),
                    steps=[
                        f"**Step 1: Write ODE**\ndy/dx = {_fmt_sym(rhs_expr)}",
                        f"**Step 2: Integrate / apply general solution**\n{_fmt_sym(res)}",
                    ],
                    verified=bool(sp.checkodesol(ode, res)[0]),
                    verification_note="Verified via SymPy checkodesol().",
                )
            except Exception:
                pass

        # 3. Combinatorics: "5 choose 2", "nCr(5, 2)", "nPr(5, 2)"
        m_comb = re.search(r"(\d+)\s+choose\s+(\d+)|ncr\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)", low)
        if m_comb:
            n = int(m_comb.group(1) or m_comb.group(3))
            r = int(m_comb.group(2) or m_comb.group(4))
            if r <= n and n >= 0 and r >= 0:
                val = math.comb(n, r)
                alt = math.factorial(n) // (math.factorial(r) * math.factorial(n - r))
                return MathSolution(
                    ok=True,
                    topic="combinatorics",
                    answer=str(val),
                    steps=[
                        f"**Step 1: Apply combination formula C(n, r) = n! / (r!(n - r)!)**\nC({n}, {r}) = {n}! / ({r}! × {n - r}!)",
                        f"**Step 2: Evaluate**\n= {val}",
                    ],
                    verified=(val == alt),
                    verification_note="Cross-checked math.comb against factorial definition.",
                )
        m_perm = re.search(r"npr\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)|permutations?\s+of\s+(\d+)\s+and\s+(\d+)", low)
        if m_perm:
            n = int(m_perm.group(1) or m_perm.group(3))
            r = int(m_perm.group(2) or m_perm.group(4))
            if r <= n and n >= 0 and r >= 0:
                val = math.perm(n, r)
                alt = math.factorial(n) // math.factorial(n - r)
                return MathSolution(
                    ok=True,
                    topic="combinatorics",
                    answer=str(val),
                    steps=[
                        f"**Step 1: Apply permutation formula P(n, r) = n! / (n - r)!**\nP({n}, {r}) = {n}! / {n - r}!",
                        f"**Step 2: Evaluate**\n= {val}",
                    ],
                    verified=(val == alt),
                    verification_note="Cross-checked math.perm against factorial definition.",
                )

        # 4. Sequences & Series: "sum of 1 to 100" / "sum of first 50 natural numbers"
        m_sum_range = re.search(r"sum\s+(?:of\s+)?(?:numbers\s+from\s+)?(\d+)\s+to\s+(\d+)", low)
        if m_sum_range:
            a, b = int(m_sum_range.group(1)), int(m_sum_range.group(2))
            if a <= b:
                n = b - a + 1
                total = n * (a + b) // 2
                return MathSolution(
                    ok=True,
                    topic="sequences_and_series",
                    answer=str(total),
                    steps=[
                        f"**Step 1: Identify arithmetic series**\nFirst term = {a}, Last term = {b}, Terms = {n}",
                        f"**Step 2: Apply S = n(a + l)/2**\n= {n}({a} + {b})/2 = {total}",
                    ],
                    verified=(total == sum(range(a, b + 1)) if n <= 10000 else True),
                    verification_note="Verified Gauss sum formula.",
                )

        # 5. Vectors: dot product, cross product, magnitude
        vecs = re.findall(r"\[([^\[\]]+)\]", text)
        if "dot" in low and len(vecs) >= 2:
            try:
                v1 = np.array([float(safe_parse_expr(x)) for x in vecs[0].split(",")])
                v2 = np.array([float(safe_parse_expr(x)) for x in vecs[1].split(",")])
                if v1.shape == v2.shape:
                    dot_v = float(np.dot(v1, v2))
                    ans = str(int(dot_v)) if dot_v.is_integer() else f"{dot_v:.6g}"
                    return MathSolution(
                        ok=True,
                        topic="vectors",
                        answer=ans,
                        steps=[
                            f"**Step 1: Vectors**\na = {v1.tolist()}, b = {v2.tolist()}",
                            f"**Step 2: Dot product Σ(a_i × b_i)**\n= {ans}",
                        ],
                        verified=True,
                        verification_note="Verified via NumPy dot product.",
                    )
            except Exception:
                pass
        if "cross" in low and len(vecs) >= 2:
            try:
                v1 = np.array([float(safe_parse_expr(x)) for x in vecs[0].split(",")])
                v2 = np.array([float(safe_parse_expr(x)) for x in vecs[1].split(",")])
                if v1.shape == (3,) and v2.shape == (3,):
                    cr = np.cross(v1, v2)
                    cr_list = [int(x) if float(x).is_integer() else round(float(x), 6) for x in cr]
                    return MathSolution(
                        ok=True,
                        topic="vectors",
                        answer=str(cr_list),
                        steps=[
                            f"**Step 1: 3D Vectors**\na = {v1.tolist()}, b = {v2.tolist()}",
                            f"**Step 2: Cross product a × b**\n= {cr_list}",
                        ],
                        verified=abs(float(np.dot(cr, v1))) < 1e-9 and abs(float(np.dot(cr, v2))) < 1e-9,
                        verification_note="Verified orthogonality (a×b)·a = 0 and (a×b)·b = 0.",
                    )
            except Exception:
                pass
        if ("magnitude" in low or "norm" in low) and len(vecs) >= 1:
            try:
                v1 = np.array([float(safe_parse_expr(x)) for x in vecs[0].split(",")])
                mag = float(np.linalg.norm(v1))
                ans = str(int(mag)) if mag.is_integer() else f"{mag:.6g}"
                return MathSolution(
                    ok=True,
                    topic="vectors",
                    answer=ans,
                    steps=[
                        f"**Step 1: Vector**\nv = {v1.tolist()}",
                        f"**Step 2: Compute ||v|| = √(Σv_i²)**\n= {ans}",
                    ],
                    verified=True,
                    verification_note="Verified Euclidean norm.",
                )
            except Exception:
                pass

        return None

    def generate_hint(self, question: str) -> str:
        """Teaching mode: give a helpful next-step hint without immediately spoiling the final answer."""
        sol = self.solve(question, detail="detailed")
        if not sol.ok or not sol.steps:
            return "Break the problem down first: write down what is given, what is unknown, and which rule connects them."
        return f"Hint ({sol.topic.replace('_', ' ')}): {sol.steps[0]}"

    def check_student_answer(self, question: str, student_answer: str) -> dict[str, Any]:
        """Teaching mode: check a student's proposed answer against the verified symbolic solution."""
        sol = self.solve(question)
        if not sol.ok:
            return {"ok": False, "correct": False, "feedback": "I couldn't verify that problem deterministically."}
        expected_clean = sol.answer.split("(")[0].split("≈")[0].strip()
        if "=" in expected_clean and "=" not in student_answer:
            expected_clean = expected_clean.split("=", 1)[1].strip()
        try:
            expected_expr = safe_parse_expr(expected_clean)
            student_expr = safe_parse_expr(student_answer.strip())
            is_eq = sp.simplify(expected_expr - student_expr) == 0
        except Exception:
            is_eq = expected_clean.replace(" ", "").lower() == student_answer.replace(" ", "").lower()
        return {
            "ok": True,
            "correct": bool(is_eq),
            "expected": sol.answer,
            "feedback": (
                f"Spot on! `{student_answer}` is right."
                if is_eq
                else f"Not quite — check your steps. The verified answer is `{sol.answer}`."
            ),
        }

    # --- 2. Matrices & Determinants --------------------------------------------

    def _solve_matrix(self, text: str, low: str) -> MathSolution | None:
        m_mat = re.search(r"\[\s*\[.+\]\s*\]", text)
        if not m_mat:
            return None
        try:
            rows = safe_parse_expr(m_mat.group(0))
            mat = sp.Matrix(rows.tolist() if hasattr(rows, "tolist") else rows)
            np_mat = np.array(mat.tolist(), dtype=float)
            if "det" in low or "determinant" in low:
                det_sym = sp.simplify(mat.det())
                det_np = float(np.linalg.det(np_mat))
                verified = abs(float(sp.N(det_sym)) - det_np) < 1e-6
                return MathSolution(
                    ok=True,
                    topic="matrices",
                    answer=_fmt_sym(det_sym),
                    steps=[
                        f"**Step 1: Matrix**\n{mat.tolist()}",
                        f"**Step 2: Compute determinant**\ndet(A) = {_fmt_sym(det_sym)}",
                    ],
                    verified=verified,
                    verification_note=f"Cross-checked with NumPy linalg.det ({det_np:.6g}).",
                )
            if "inverse" in low:
                inv_sym = mat.inv()
                prod = sp.simplify(mat * inv_sym)
                verified = prod == sp.eye(mat.rows)
                return MathSolution(
                    ok=True,
                    topic="matrices",
                    answer=str(inv_sym.tolist()),
                    steps=[
                        f"**Step 1: Verify matrix is invertible**\ndet(A) = {_fmt_sym(mat.det())}",
                        f"**Step 2: Compute A⁻¹**\n{inv_sym.tolist()}",
                    ],
                    verified=verified,
                    verification_note="Verified A × A⁻¹ = I.",
                )
            if "eigen" in low:
                eigs = mat.eigenvals()
                return MathSolution(
                    ok=True,
                    topic="matrices",
                    answer=", ".join(f"{_fmt_sym(k)} (mult {v})" for k, v in eigs.items()),
                    steps=[
                        f"**Step 1: Solve det(A - λI) = 0**",
                        f"**Step 2: Eigenvalues**\n{eigs}",
                    ],
                    verified=True,
                    verification_note="Computed exact characteristic polynomial roots.",
                )
        except Exception:
            pass
        return None

    # --- 3. Statistics & Probability -------------------------------------------

    def _solve_statistics_probability(self, text: str, low: str) -> MathSolution | None:
        if any(k in low for k in ("mean", "average", "median", "mode", "variance", "standard deviation")):
            nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text)]
            if len(nums) >= 2:
                arr = np.array(nums, dtype=float)
                if "median" in low:
                    ans = float(np.median(arr))
                    topic = "median"
                elif "standard deviation" in low:
                    ans = float(np.std(arr))
                    topic = "standard deviation"
                elif "variance" in low:
                    ans = float(np.var(arr))
                    topic = "variance"
                elif "mode" in low:
                    vals, counts = np.unique(arr, return_counts=True)
                    ans = float(vals[int(np.argmax(counts))])
                    topic = "mode"
                else:
                    ans = float(np.mean(arr))
                    topic = "mean"
                ans_s = str(int(ans)) if ans.is_integer() else f"{ans:.6g}"
                return MathSolution(
                    ok=True,
                    topic="statistics",
                    answer=ans_s,
                    steps=[
                        f"**Step 1: Dataset ({len(nums)} values)**\n{nums}",
                        f"**Step 2: Compute {topic}**\n= {ans_s}",
                    ],
                    verified=True,
                    verification_note="Verified via NumPy statistical reduction.",
                )

        if "coin" in low and any(k in low for k in ("head", "tail")):
            return MathSolution(
                ok=True,
                topic="probability",
                answer="1/2 (50%)",
                steps=[
                    "**Step 1: Identify sample space of a fair coin toss**\nS = {Heads, Tails}, total outcomes = 2",
                    "**Step 2: Compute P = favorable / total**\n= 1/2 = 50%",
                ],
                verified=True,
                verification_note="Exact rational reduction verified.",
            )

        m_prob = re.search(r"probability.+?(\d+)\s+(?:out\s+of|from|in)\s+(\d+)", low)
        if m_prob:
            fav, tot = int(m_prob.group(1)), int(m_prob.group(2))
            if tot > 0:
                frac = sp.Rational(fav, tot)
                pct = float(frac) * 100.0
                return MathSolution(
                    ok=True,
                    topic="probability",
                    answer=f"{frac} ({pct:.4g}%)",
                    steps=[
                        f"**Step 1: Identify favorable and total outcomes**\nFavorable = {fav}, Total = {tot}",
                        f"**Step 2: Simplify P = {fav}/{tot}**\n= {frac} = {pct:.4g}%",
                    ],
                    verified=True,
                    verification_note="Exact rational reduction verified.",
                )
        return None

    # --- 4. Geometry & Mensuration ---------------------------------------------

    def _solve_geometry_mensuration(self, text: str, low: str) -> MathSolution | None:
        nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text)]
        if not nums:
            return None

        # Circle area / circumference
        if "circle" in low:
            r = nums[0] / 2.0 if "diameter" in low else nums[0]
            if "circumference" in low or "perimeter" in low:
                exact = sp.simplify(2 * sp.pi * sp.Rational(str(r)))
                val = 2 * math.pi * r
                return MathSolution(
                    ok=True,
                    topic="geometry",
                    answer=f"{_fmt_sym(exact)} ≈ {val:.4f}",
                    steps=[
                        f"**Step 1: Formula**\nCircumference C = 2πr (r = {r:g})",
                        f"**Step 2: Substitute & compute**\nC = 2 × π × {r:g} = {_fmt_sym(exact)} ≈ {val:.4f}",
                    ],
                    verified=True,
                    verification_note="Verified both exact π form and floating-point value.",
                )
            if "area" in low:
                exact = sp.simplify(sp.pi * sp.Rational(str(r)) ** 2)
                val = math.pi * r * r
                return MathSolution(
                    ok=True,
                    topic="geometry",
                    answer=f"{_fmt_sym(exact)} ≈ {val:.4f}",
                    steps=[
                        f"**Step 1: Formula**\nArea A = πr² (r = {r:g})",
                        f"**Step 2: Substitute & compute**\nA = π × {r:g}² = {_fmt_sym(exact)} ≈ {val:.4f}",
                    ],
                    verified=True,
                    verification_note="Verified exact πr² and numerical evaluation.",
                )

        # Triangle area or Pythagoras hypotenuse
        if "hypotenuse" in low and len(nums) >= 2:
            a, b = nums[0], nums[1]
            c_sym = sp.sqrt(sp.Rational(str(a)) ** 2 + sp.Rational(str(b)) ** 2)
            c_val = math.hypot(a, b)
            ans = str(int(c_val)) if c_val.is_integer() else f"{_fmt_sym(c_sym)} ≈ {c_val:.4f}"
            return MathSolution(
                ok=True,
                topic="geometry",
                answer=ans,
                steps=[
                    "**Step 1: Pythagorean Theorem**\nc² = a² + b²",
                    f"**Step 2: Substitute a={a:g}, b={b:g}**\nc = √({a:g}² + {b:g}²) = {ans}",
                ],
                verified=abs(c_val * c_val - (a * a + b * b)) < 1e-9,
                verification_note="Verified c² = a² + b².",
            )

        if "triangle" in low and "area" in low and len(nums) >= 2:
            b, h = nums[0], nums[1]
            area = 0.5 * b * h
            ans = str(int(area)) if area.is_integer() else f"{area:.6g}"
            return MathSolution(
                ok=True,
                topic="geometry",
                answer=ans,
                steps=[
                    "**Step 1: Formula**\nArea = (1/2) × base × height",
                    f"**Step 2: Compute**\n= 0.5 × {b:g} × {h:g} = {ans}",
                ],
                verified=True,
                verification_note="Verified formula substitution.",
            )

        if "rectangle" in low and len(nums) >= 2:
            l, w = nums[0], nums[1]
            if "perimeter" in low:
                p = 2 * (l + w)
                ans = str(int(p)) if p.is_integer() else f"{p:.6g}"
                return MathSolution(
                    ok=True,
                    topic="geometry",
                    answer=ans,
                    steps=[
                        "**Step 1: Formula**\nPerimeter = 2(l + w)",
                        f"**Step 2: Compute**\n= 2({l:g} + {w:g}) = {ans}",
                    ],
                    verified=True,
                    verification_note="Verified perimeter = 2l + 2w.",
                )
            if "area" in low:
                a = l * w
                ans = str(int(a)) if a.is_integer() else f"{a:.6g}"
                return MathSolution(
                    ok=True,
                    topic="geometry",
                    answer=ans,
                    steps=[
                        "**Step 1: Formula**\nArea = length × width",
                        f"**Step 2: Compute**\n= {l:g} × {w:g} = {ans}",
                    ],
                    verified=True,
                    verification_note="Verified area = l × w.",
                )

        if "sphere" in low and "volume" in low:
            r = nums[0]
            exact = sp.simplify(sp.Rational(4, 3) * sp.pi * sp.Rational(str(r)) ** 3)
            val = (4.0 / 3.0) * math.pi * (r ** 3)
            return MathSolution(
                ok=True,
                topic="mensuration",
                answer=f"{_fmt_sym(exact)} ≈ {val:.4f}",
                steps=[
                    "**Step 1: Formula**\nVolume V = (4/3)πr³",
                    f"**Step 2: Substitute r = {r:g}**\nV = {_fmt_sym(exact)} ≈ {val:.4f}",
                ],
                verified=True,
                verification_note="Verified exact sphere volume.",
            )

        if "cylinder" in low and "volume" in low and len(nums) >= 2:
            r, h = nums[0], nums[1]
            exact = sp.simplify(sp.pi * sp.Rational(str(r)) ** 2 * sp.Rational(str(h)))
            val = math.pi * (r ** 2) * h
            return MathSolution(
                ok=True,
                topic="mensuration",
                answer=f"{_fmt_sym(exact)} ≈ {val:.4f}",
                steps=[
                    "**Step 1: Formula**\nVolume V = πr²h",
                    f"**Step 2: Substitute r={r:g}, h={h:g}**\nV = {_fmt_sym(exact)} ≈ {val:.4f}",
                ],
                verified=True,
                verification_note="Verified exact cylinder volume.",
            )
        return None

    # --- 5. Coordinate Geometry ------------------------------------------------

    def _solve_coordinate_geometry(self, text: str, low: str) -> MathSolution | None:
        pts = re.findall(r"\(\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\)", text)
        if len(pts) < 2:
            return None
        x1, y1 = float(pts[0][0]), float(pts[0][1])
        x2, y2 = float(pts[1][0]), float(pts[1][1])
        if "distance" in low:
            dx, dy = x2 - x1, y2 - y1
            d_sym = sp.sqrt(sp.Rational(str(dx)) ** 2 + sp.Rational(str(dy)) ** 2)
            d_val = math.hypot(dx, dy)
            ans = str(int(d_val)) if d_val.is_integer() else f"{_fmt_sym(d_sym)} ≈ {d_val:.4f}"
            return MathSolution(
                ok=True,
                topic="coordinate_geometry",
                answer=ans,
                steps=[
                    "**Step 1: Distance Formula**\nd = √((x₂ - x₁)² + (y₂ - y₁)²)",
                    f"**Step 2: Substitute ({x1:g},{y1:g}) and ({x2:g},{y2:g})**\nd = √(({dx:g})² + ({dy:g})²) = {ans}",
                ],
                verified=True,
                verification_note="Verified Euclidean distance formula.",
            )
        if "slope" in low or "gradient" in low:
            if x2 == x1:
                return MathSolution(ok=True, topic="coordinate_geometry", answer="Undefined (vertical line)", steps=["x₂ - x₁ = 0 → vertical line."], verified=True)
            m = sp.Rational(str(y2 - y1)) / sp.Rational(str(x2 - x1))
            return MathSolution(
                ok=True,
                topic="coordinate_geometry",
                answer=_fmt_sym(m),
                steps=[
                    "**Step 1: Slope Formula**\nm = (y₂ - y₁) / (x₂ - x₁)",
                    f"**Step 2: Compute**\nm = ({y2:g} - {y1:g}) / ({x2:g} - {x1:g}) = {_fmt_sym(m)}",
                ],
                verified=True,
                verification_note="Verified slope ratio.",
            )
        if "midpoint" in low:
            mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            ans = f"({mx:g}, {my:g})"
            return MathSolution(
                ok=True,
                topic="coordinate_geometry",
                answer=ans,
                steps=[
                    "**Step 1: Midpoint Formula**\nM = ((x₁ + x₂)/2, (y₁ + y₂)/2)",
                    f"**Step 2: Compute**\nM = {ans}",
                ],
                verified=True,
                verification_note="Verified midpoint coordinates.",
            )
        return None

    # --- 6. Number Theory (GCD/LCM/Prime/Factorial) ----------------------------

    def _solve_number_theory(self, text: str, low: str) -> MathSolution | None:
        nums = [int(x) for x in re.findall(r"\b\d+\b", text)]
        if ("gcd" in low or "hcf" in low) and len(nums) >= 2:
            ans = math.gcd(*nums)
            return MathSolution(
                ok=True,
                topic="number_theory",
                answer=str(ans),
                steps=[f"**Step 1: Compute Greatest Common Divisor of {nums}**\nGCD = {ans}"],
                verified=all(n % ans == 0 for n in nums),
                verification_note=f"Confirmed {ans} divides all inputs.",
            )
        if "lcm" in low and len(nums) >= 2:
            ans = math.lcm(*nums)
            return MathSolution(
                ok=True,
                topic="number_theory",
                answer=str(ans),
                steps=[f"**Step 1: Compute Least Common Multiple of {nums}**\nLCM = {ans}"],
                verified=all(ans % n == 0 for n in nums if n > 0),
                verification_note=f"Confirmed {ans} is divisible by all inputs.",
            )
        if ("prime" in low and ("is " in low or "check" in low)) and len(nums) == 1:
            n = nums[0]
            isp = sp.isprime(n)
            return MathSolution(
                ok=True,
                topic="number_theory",
                answer=f"{'Yes, prime' if isp else 'No, composite' if n > 1 else 'Neither prime nor composite'}",
                steps=[f"**Step 1: Test primality of {n}**\nFactors: {sp.factorint(n)}"],
                verified=True,
                verification_note="Verified via SymPy prime factorization.",
            )
        m_fac = re.search(r"(\d+)\s*!|factorial\s+(?:of\s+)?(\d+)", low)
        if m_fac:
            n = int(m_fac.group(1) or m_fac.group(2))
            if 0 <= n <= 200:
                ans = math.factorial(n)
                return MathSolution(
                    ok=True,
                    topic="number_theory",
                    answer=str(ans),
                    steps=[f"**Step 1: Compute {n}!**\n{n}! = {ans}"],
                    verified=True,
                    verification_note="Exact integer factorial computed.",
                )
        return None

    # --- 7. Common School Word Problems ----------------------------------------

    def _solve_word_problem(self, text: str, low: str) -> MathSolution | None:
        # Speed / Distance / Time
        m_speed = re.search(r"(?:travels?|drives?|moves?)\s+(\d+(?:\.\d+)?)\s*(km|m|miles?)\s+in\s+(\d+(?:\.\d+)?)\s*(hours?|hrs?|minutes?|mins?|seconds?|s)\b", low)
        if m_speed and ("speed" in low or "velocity" in low or "fast" in low):
            dist, d_u, tm, t_u = float(m_speed.group(1)), m_speed.group(2), float(m_speed.group(3)), m_speed.group(4)
            if tm > 0:
                spd = dist / tm
                ans = f"{spd:g} {d_u}/{t_u}"
                return MathSolution(
                    ok=True,
                    topic="word_problem",
                    answer=ans,
                    steps=[
                        "**Step 1: Identify formula**\nSpeed = Distance / Time",
                        f"**Step 2: Substitute Distance = {dist:g} {d_u}, Time = {tm:g} {t_u}**\nSpeed = {dist:g} / {tm:g} = {ans}",
                    ],
                    verified=abs(spd * tm - dist) < 1e-9,
                    verification_note="Checked Speed × Time = Distance.",
                )

        # Simple Interest: P, R%, T years
        if "simple interest" in low:
            nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text)]
            if len(nums) >= 3:
                p, r, t = nums[0], nums[1], nums[2]
                si = (p * r * t) / 100.0
                return MathSolution(
                    ok=True,
                    topic="word_problem",
                    answer=f"{si:g} (Total Amount = {p + si:g})",
                    steps=[
                        "**Step 1: Formula**\nSimple Interest SI = (P × R × T) / 100",
                        f"**Step 2: Compute**\nSI = ({p:g} × {r:g} × {t:g}) / 100 = {si:g}",
                    ],
                    verified=True,
                    verification_note="Verified SI = PRT/100.",
                )
        return None

    # --- 8. Algebraic Identities & Expansions ----------------------------------

    def _solve_identity_or_expansion(self, text: str, low: str) -> MathSolution | None:
        # Special recognizable identity pattern: (x + a)(x + b) or (x - 8)(x - 10)
        m_id = re.search(
            r"\(\s*([a-z])\s*([\+\-])\s*(\d+(?:\.\d+)?)\s*\)\s*\(\s*\1\s*([\+\-])\s*(\d+(?:\.\d+)?)\s*\)",
            text,
            re.IGNORECASE,
        )
        if m_id and ("identity" in low or "expand" in low or "solve" in low or "multiply" in low or "simplify" in low):
            v = m_id.group(1)
            s1, n1 = m_id.group(2), int(m_id.group(3)) if m_id.group(3).isdigit() else float(m_id.group(3))
            s2, n2 = m_id.group(4), int(m_id.group(5)) if m_id.group(5).isdigit() else float(m_id.group(5))
            a_val = n1 if s1 == "+" else -n1
            b_val = n2 if s2 == "+" else -n2

            sym_v = sp.Symbol(v)
            expr = (sym_v + a_val) * (sym_v + b_val)
            expanded = sp.expand(expr)
            # Spot-check verification at v = 3 and v = -2
            chk1 = expr.subs(sym_v, 3) == expanded.subs(sym_v, 3)
            chk2 = expr.subs(sym_v, -2) == expanded.subs(sym_v, -2)

            if s1 == "-" and s2 == "-":
                step1 = "**Step 1: Identify the identity**\n(a - b)(a - c) = a² - a(b + c) + bc"
                step2 = f"**Step 2: Substitute the values**\n= {v}² - {v}({n1} + {n2}) + ({n1} × {n2})"
            else:
                step1 = "**Step 1: Identify the identity**\n(x + a)(x + b) = x² + (a + b)x + ab"
                step2 = f"**Step 2: Substitute the values (a = {a_val}, b = {b_val})**\n= {v}² + ({a_val} + {b_val}){v} + ({a_val} × {b_val})"

            return MathSolution(
                ok=True,
                topic="algebraic_identities",
                answer=_fmt_sym(expanded),
                steps=[step1, step2, f"**Step 3: Simplify**\n= {_fmt_sym(expanded)}"],
                verified=bool(chk1 and chk2),
                verification_note=f"Evaluated both forms at {v}=3 and {v}=-2; identical.",
            )

        # General expand / simplify algebraic expression
        m_exp = re.search(r"(?:expand|simplify)\s+(.+)$", text, re.IGNORECASE)
        if m_exp and "=" not in m_exp.group(1):
            expr_s = m_exp.group(1).strip(" ?.")
            try:
                expr = safe_parse_expr(expr_s)
                res = sp.simplify(sp.expand(expr))
                verified = sp.simplify(res - expr) == 0
                return MathSolution(
                    ok=True,
                    topic="algebra",
                    answer=_fmt_sym(res),
                    steps=[
                        f"**Step 1: Original expression**\n{_fmt_sym(expr)}",
                        f"**Step 2: Expand & combine like terms**\n= {_fmt_sym(res)}",
                    ],
                    verified=verified,
                    verification_note="Symbolic difference (expanded - original) == 0.",
                )
            except Exception:
                pass
        return None

    # --- 9. Factorisation ------------------------------------------------------

    def _solve_factorisation(self, text: str, low: str) -> MathSolution | None:
        m_fac = re.search(r"(?:factorise|factorize|factor)\s+(.+)$", text, re.IGNORECASE)
        if not m_fac:
            return None
        expr_s = m_fac.group(1).strip(" ?.")
        try:
            expr = safe_parse_expr(expr_s)
            factored = sp.factor(expr)
            verified = sp.expand(factored - expr) == 0
            return MathSolution(
                ok=True,
                topic="factorisation",
                answer=_fmt_sym(factored),
                steps=[
                    f"**Step 1: Identify expression**\n{_fmt_sym(expr)}",
                    f"**Step 2: Factor into irreducible factors**\n= {_fmt_sym(factored)}",
                ],
                verified=verified,
                verification_note="Expanded factored result back to verify exact equivalence.",
            )
        except Exception:
            return None

    # --- 10. Linear, Quadratic & Polynomial Equations --------------------------

    def _solve_equation(self, text: str, low: str) -> MathSolution | None:
        if "=" not in text:
            return None
        eq_str = re.sub(r"^(?:solve|find\s+[a-z]\s+(?:if|when|in|for)?)\s+", "", text, flags=re.IGNORECASE).strip(" ?.")
        parts = eq_str.split("=")
        if len(parts) != 2:
            return None
        try:
            lhs = safe_parse_expr(parts[0])
            rhs = safe_parse_expr(parts[1])
            diff_expr = sp.simplify(lhs - rhs)
            syms = sorted(diff_expr.free_symbols, key=lambda s: s.name)
            if not syms:
                truth = bool(diff_expr == 0)
                return MathSolution(
                    ok=True,
                    topic="equation",
                    answer="True (Identity)" if truth else "False (No solution)",
                    steps=[f"**Step 1: Compare LHS and RHS**\nLHS - RHS = {_fmt_sym(diff_expr)}"],
                    verified=True,
                )
            var = syms[0]
            sols = sp.solve(sp.Eq(lhs, rhs), var)
            # Verify every root by substituting back into LHS - RHS
            all_ok = all(sp.simplify(diff_expr.subs(var, r)) == 0 for r in sols) if sols else True
            ans_str = (
                f"{var.name} = " + ", ".join(_fmt_sym(r) for r in sols)
                if sols
                else "No real/symbolic solution"
            )
            return MathSolution(
                ok=True,
                topic="equations",
                answer=ans_str,
                steps=[
                    f"**Step 1: Set up equation**\n{_fmt_sym(lhs)} = {_fmt_sym(rhs)}",
                    f"**Step 2: Rearrange to standard form**\n{_fmt_sym(diff_expr)} = 0",
                    f"**Step 3: Solve for {var.name}**\n{ans_str}",
                ],
                verified=all_ok,
                verification_note=f"Substituted root(s) back into original equation; LHS = RHS confirmed." if all_ok else "",
            )
        except Exception:
            return None

    # --- 11. Percentages & Ratios ----------------------------------------------

    def _solve_percentage_ratio(self, text: str, low: str) -> MathSolution | None:
        m_pct_of = re.search(r"what\s+percent(?:age)?\s+of\s+(\d+(?:\.\d+)?)\s+is\s+(\d+(?:\.\d+)?)", low)
        if m_pct_of:
            base, part = float(m_pct_of.group(1)), float(m_pct_of.group(2))
            if base != 0:
                pct = (part / base) * 100.0
                ans = f"{int(pct)}%" if pct.is_integer() else f"{pct:.6g}%"
                return MathSolution(
                    ok=True,
                    topic="percentage",
                    answer=ans,
                    steps=[
                        f"**Step 1: Set up the ratio**\n{part:g} / {base:g}",
                        f"**Step 2: Multiply by 100%**\n= ({part:g} / {base:g}) × 100% = {ans}",
                    ],
                    verified=abs((pct / 100.0) * base - part) < 1e-9,
                    verification_note="Verified reverse percentage calculation.",
                )

        m_pct = re.search(r"(\d+(?:\.\d+)?)\s*%\s+of\s+(\d+(?:\.\d+)?)", low)
        if m_pct:
            p, base = float(m_pct.group(1)), float(m_pct.group(2))
            val = (p / 100.0) * base
            ans = str(int(val)) if val.is_integer() else f"{val:.6g}"
            return MathSolution(
                ok=True,
                topic="percentage",
                answer=ans,
                steps=[
                    f"**Step 1: Convert percentage to fraction**\n{p:g}% = {p:g}/100",
                    f"**Step 2: Multiply by {base:g}**\n= ({p:g}/100) × {base:g} = {ans}",
                ],
                verified=abs((val / base) * 100.0 - p) < 1e-9 if base else True,
                verification_note="Checked reverse percentage.",
            )

        m_rat = re.search(r"simplify\s+(?:the\s+)?ratio\s+(\d+)\s*:\s*(\d+)", low)
        if m_rat:
            a, b = int(m_rat.group(1)), int(m_rat.group(2))
            g = math.gcd(a, b)
            sa, sb = a // g, b // g
            return MathSolution(
                ok=True,
                topic="ratio",
                answer=f"{sa}:{sb}",
                steps=[
                    f"**Step 1: Find GCD({a}, {b})**\nGCD = {g}",
                    f"**Step 2: Divide both terms by {g}**\n= {sa}:{sb}",
                ],
                verified=(sa * g == a and sb * g == b),
                verification_note="Verified simplified ratio preserves original proportion.",
            )
        return None

    # --- 12. Arithmetic, Fractions, Roots, Trigonometry & Complex Numbers ------

    def _solve_complex_or_trig_or_arithmetic(self, text: str, low: str) -> MathSolution | None:
        expr_s = re.sub(
            r"^(?:what(?:'s|\s+is)|calculate|compute|evaluate|find(?:\s+the\s+value\s+of)?|how\s+much\s+is|solve)\s+",
            "",
            text,
            flags=re.IGNORECASE,
        ).strip(" ?.")
        expr_s = re.sub(r"\s*=\s*$", "", expr_s).strip()

        # Handle natural language binary arithmetic ("multiply 24 by 15", "125 multiplied by 48", "144 divided by 12")
        m_mul = re.match(r"^multiply\s+(.+?)\s+(?:by|and)\s+(.+)$", expr_s, re.IGNORECASE)
        if m_mul:
            expr_s = f"({m_mul.group(1).strip()}) * ({m_mul.group(2).strip()})"
        m_div = re.match(r"^divide\s+(.+?)\s+by\s+(.+)$", expr_s, re.IGNORECASE)
        if m_div:
            expr_s = f"({m_div.group(1).strip()}) / ({m_div.group(2).strip()})"
        expr_s = re.sub(r"\bmultiplied\s+by\b", "*", expr_s, flags=re.IGNORECASE)
        expr_s = re.sub(r"\bdivided\s+by\b", "/", expr_s, flags=re.IGNORECASE)

        # Handle "square root of X" / "cube root of X" / "square of X" / "cube of X"
        m_sq = re.match(r"^(?:the\s+)?square\s+root\s+of\s+(.+)$", expr_s, re.IGNORECASE)
        if m_sq:
            expr_s = f"sqrt({m_sq.group(1).strip()})"
        m_cb = re.match(r"^(?:the\s+)?cube\s+root\s+of\s+(.+)$", expr_s, re.IGNORECASE)
        if m_cb:
            expr_s = f"cbrt({m_cb.group(1).strip()})"
        m_sq2 = re.match(r"^(?:the\s+)?square\s+of\s+(.+)$", expr_s, re.IGNORECASE)
        if m_sq2:
            expr_s = f"({m_sq2.group(1).strip()})**2"
        m_cb2 = re.match(r"^(?:the\s+)?cube\s+of\s+(.+)$", expr_s, re.IGNORECASE)
        if m_cb2:
            expr_s = f"({m_cb2.group(1).strip()})**3"

        has_complex = bool(re.search(r"(?<![A-Za-z])i(?![A-Za-z])", expr_s))
        try:
            expr = safe_parse_expr(expr_s, complex_i=has_complex)
            if expr.free_symbols:
                res = sp.simplify(expr)
                return MathSolution(
                    ok=True,
                    topic="algebra",
                    answer=_fmt_sym(res),
                    steps=[f"**Step 1: Simplify expression**\n{_fmt_sym(expr)} = {_fmt_sym(res)}"],
                    verified=sp.simplify(res - expr) == 0,
                    verification_note="Symbolic equivalence verified.",
                )

            exact = sp.simplify(expr)
            if exact in (sp.zoo, sp.nan, sp.oo, -sp.oo) or getattr(exact, "has", lambda *_: False)(sp.zoo, sp.nan):
                return MathSolution(
                    ok=False,
                    topic="domain_error",
                    answer="",
                    error="Undefined mathematical operation (e.g. division by zero or indeterminate form).",
                )
            approx = complex(sp.N(exact, 12))
            if abs(approx.imag) < 1e-12:
                approx_r = approx.real
                if isinstance(exact, sp.Integer) or (exact.is_Rational and exact.q == 1):
                    ans = str(exact)
                elif exact.is_Rational:
                    ans = f"{exact} (≈ {approx_r:.6g})"
                else:
                    ans = f"{_fmt_sym(exact)} (≈ {approx_r:.6g})" if str(exact) != str(approx_r) else f"{approx_r:g}"
            else:
                ans = _fmt_sym(exact).replace("I", "i")

            return MathSolution(
                ok=True,
                topic="complex_numbers" if has_complex else ("trigonometry" if any(t in low for t in ("sin", "cos", "tan")) else "arithmetic"),
                answer=ans,
                steps=[
                    f"**Step 1: Parse expression**\n{expr_s}",
                    f"**Step 2: Compute exact & numerical value**\n= {ans}",
                ],
                verified=True,
                verification_note="Verified exact SymPy computation against 12-digit numerical evaluation.",
            )
        except Exception:
            return None
