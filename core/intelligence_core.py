"""ROCKET INTELLIGENCE CORE (RIC) — Centralised orchestration, classification, routing & verification.

Platform-agnostic (PC & Android compatible): contains zero Windows-only imports.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import re
from typing import Any

from core.config import PROVIDER_PRESETS
from core.math_engine import MathBrain, is_math_question
from core.platform_bridge import PlatformAdapter, get_default_platform_adapter
from core.specialised_brains import DataAnalysisBrain, ProgrammingBrain, ResearchEvaluator, ScienceBrain
from core.task_planner import TaskPlanner


class TaskCategory(str, Enum):
    MATHEMATICS = "mathematics"
    SCIENCE = "science"
    EDUCATION = "education"
    PROGRAMMING = "programming"
    IMAGE_ANALYSIS = "image_analysis"
    VIDEO_ANALYSIS = "video_analysis"
    AUDIO_PROCESSING = "audio_processing"
    DOCUMENT_PROCESSING = "document_processing"
    WEB_RESEARCH = "web_research"
    COMPUTER_CONTROL = "computer_control"
    FILE_OPERATIONS = "file_operations"
    CREATIVE = "creative"
    LOGICAL_REASONING = "logical_reasoning"
    PERSONAL_ASSISTANCE = "personal_assistance"
    DATA_ANALYSIS = "data_analysis"
    CONVERSATION = "conversation"
    COMPLEX_MULTI_DOMAIN = "complex_multi_domain"


class ComplexityLevel(str, Enum):
    SIMPLE = "simple"
    MODERATE = "moderate"
    COMPLEX = "complex"


class ModelRole(str, Enum):
    FAST = "fast"
    MAIN = "main"
    REASONING = "reasoning"
    VISION = "vision"
    CODING = "coding"
    AUDIO = "audio"


@dataclass
class AttachmentInfo:
    kind: str  # "image" | "video" | "audio" | "document" | "data"
    path: str
    mime: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class IntentAnalysis:
    raw_text: str
    normalized_text: str
    request_type: str  # "question" | "command" | "explanation" | "task" | "conversation"
    categories: list[TaskCategory]
    complexity: ComplexityLevel
    refers_to_previous: bool
    needs_external_info: bool
    needs_tools: bool
    recommended_role: ModelRole
    recommended_model: str
    constraints: list[str] = field(default_factory=list)
    missing_info: list[str] = field(default_factory=list)
    suggested_tools: list[str] = field(default_factory=list)
    reasoning_modes: list[str] = field(default_factory=list)
    attachments: list[AttachmentInfo] = field(default_factory=list)


@dataclass
class ValidationResult:
    valid: bool
    issues: list[str] = field(default_factory=list)
    corrected_text: str = ""
    confidence: float = 1.0


class TaskClassifier:
    """Multi-label semantic + structural task classifier across all 17 RIC domains."""

    _PATTERNS: dict[TaskCategory, tuple[str, ...]] = {
        TaskCategory.SCIENCE: (
            "physics", "chemistry", "biology", "velocity", "acceleration", "force",
            "newton", "ohm", "voltage", "current", "thermodynamics", "entropy", "quantum",
            "relativity", "atom", "molecule", "stoichiometry", "molarity", "ph ",
            "dna", "rna", "cell", "mitosis", "photosynthesis", "astronomy", "gravity",
            "wavelength", "frequency", "optics", "magnetism", "circuit", "ecosystem",
        ),
        TaskCategory.EDUCATION: (
            "teach me", "explain like", "practice question", "quiz me", "flashcard",
            "give me a hint", "hint", "check my answer", "did i make a mistake",
            "step by step", "tutor", "study", "homework", "lesson", "question paper",
        ),
        TaskCategory.PROGRAMMING: (
            "python", "javascript", "typescript", "java", "kotlin", "c++", "c#", "rust",
            "golang", "php", "sql", "html", "css", "bash", "powershell", "code", "bug",
            "debug", "traceback", "exception", "stack trace", "refactor", "function",
            "class ", "api ", "database", "regex", "unit test", "compile", "syntax error",
        ),
        TaskCategory.IMAGE_ANALYSIS: (
            "image", "photo", "picture", "screenshot", "diagram", "chart", "what is this",
            "what's in this", "compare these two images", "handwritten", "look at this",
        ),
        TaskCategory.VIDEO_ANALYSIS: (
            "video", "mp4", "mkv", "avi", "mov", "screen recording", "clip", "footage",
            "timestamps", "scene", "tutorial video",
        ),
        TaskCategory.AUDIO_PROCESSING: (
            "audio", "mp3", "wav", "m4a", "voice recording", "transcribe", "transcript",
            "spoken", "sound", "recording",
        ),
        TaskCategory.DOCUMENT_PROCESSING: (
            "pdf", "docx", "doc ", "txt", "rtf", "markdown", "pptx", "presentation",
            "document", "chapter", "summarize this file", "summarise this file", "page ",
        ),
        TaskCategory.DATA_ANALYSIS: (
            "csv", "excel", "xlsx", "dataset", "correlation", "regression", "trend",
            "anomaly", "anomalies", "forecast", "plot", "graph", "histogram", "table",
            "summary statistics", "clean this data",
        ),
        TaskCategory.WEB_RESEARCH: (
            "search the internet", "search online", "search the web", "look this up",
            "latest news", "current price", "official documentation", "verify online",
            "research ", "compare sources",
        ),
        TaskCategory.COMPUTER_CONTROL: (
            "open ", "launch ", "close ", "minimize", "minimise", "maximize", "maximise",
            "restore window", "switch window", "scroll", "click ", "volume", "mute",
            "unmute", "screenshot", "new tab", "close tab", "previous tab", "next tab",
            "refresh", "go back", "go forward", "settings",
        ),
        TaskCategory.FILE_OPERATIONS: (
            "folder", "directory", "create file", "delete file", "rename", "move file",
            "copy file", "downloads", "desktop", "find file", "duplicate files", "organize",
        ),
        TaskCategory.CREATIVE: (
            "write a story", "poem", "script", "essay", "email", "letter", "caption",
            "blog", "creative", "draft ", "rewrite", "compose",
        ),
        TaskCategory.LOGICAL_REASONING: (
            "why ", "prove", "deduce", "infer", "hypothesis", "contradiction", "paradox",
            "puzzle", "riddle", "logic", "compare ", "pros and cons", "tradeoff",
            "trade-off", "decision", "if ", "therefore", "assume", "counterfactual",
        ),
        TaskCategory.PERSONAL_ASSISTANCE: (
            "remind", "schedule", "todo", "to-do", "remember that", "my preference",
            "what did i tell you", "plan my", "agenda",
        ),
    }

    def classify(
        self,
        text: str,
        attachments: list[AttachmentInfo] | None = None,
    ) -> list[TaskCategory]:
        low = f" {(text or '').lower()} "
        cats: list[TaskCategory] = []

        if is_math_question(text):
            cats.append(TaskCategory.MATHEMATICS)

        for cat, cues in self._PATTERNS.items():
            if any(cue in low for cue in cues):
                if cat not in cats:
                    cats.append(cat)

        for att in attachments or []:
            k = att.kind.lower()
            if k == "image" and TaskCategory.IMAGE_ANALYSIS not in cats:
                cats.append(TaskCategory.IMAGE_ANALYSIS)
            elif k == "video" and TaskCategory.VIDEO_ANALYSIS not in cats:
                cats.append(TaskCategory.VIDEO_ANALYSIS)
            elif k == "audio" and TaskCategory.AUDIO_PROCESSING not in cats:
                cats.append(TaskCategory.AUDIO_PROCESSING)
            elif k == "document" and TaskCategory.DOCUMENT_PROCESSING not in cats:
                cats.append(TaskCategory.DOCUMENT_PROCESSING)
            elif k == "data" and TaskCategory.DATA_ANALYSIS not in cats:
                cats.append(TaskCategory.DATA_ANALYSIS)

        if not cats:
            cats.append(TaskCategory.CONVERSATION)
        elif len(cats) >= 2 and TaskCategory.COMPLEX_MULTI_DOMAIN not in cats:
            # Multi-domain combination (e.g. image + math, science + math, code + data)
            non_conv = [c for c in cats if c != TaskCategory.CONVERSATION]
            if len(non_conv) >= 2:
                cats.append(TaskCategory.COMPLEX_MULTI_DOMAIN)

        return cats


class ComplexityAssessor:
    """Assess whether a request is simple, moderate, or complex."""

    def assess(
        self,
        text: str,
        categories: list[TaskCategory],
        attachments: list[AttachmentInfo] | None = None,
    ) -> ComplexityLevel:
        low = (text or "").lower()
        word_count = len(low.split())
        if attachments and len(attachments) >= 2:
            return ComplexityLevel.COMPLEX
        if TaskCategory.COMPLEX_MULTI_DOMAIN in categories:
            return ComplexityLevel.COMPLEX
        if any(
            k in low
            for k in (
                "step by step", "detailed", "architecture", "prove", "compare",
                "debug", "diagnose", "analyze", "analyse", "plan ", "refactor",
                "differential equation", "eigenvalue", "integral", "matrix",
            )
        ):
            return ComplexityLevel.COMPLEX
        if word_count > 28 or low.count(" and ") >= 2 or low.count(",") >= 3:
            return ComplexityLevel.COMPLEX
        if any(
            c in categories
            for c in (
                TaskCategory.PROGRAMMING,
                TaskCategory.SCIENCE,
                TaskCategory.DOCUMENT_PROCESSING,
                TaskCategory.VIDEO_ANALYSIS,
                TaskCategory.DATA_ANALYSIS,
                TaskCategory.WEB_RESEARCH,
            )
        ):
            return ComplexityLevel.MODERATE
        if word_count <= 10 and (
            TaskCategory.CONVERSATION in categories
            or TaskCategory.COMPUTER_CONTROL in categories
        ):
            return ComplexityLevel.SIMPLE
        return ComplexityLevel.MODERATE


class ModelRouter:
    """Selects the optimal provider model for the requested task role & modality."""

    def select_model(
        self,
        provider: str,
        configured_model: str,
        vision_override: str,
        role: ModelRole,
    ) -> str:
        preset = PROVIDER_PRESETS.get(provider, {})
        models: list[str] = list(preset.get("models") or [])
        vision_models: list[str] = list(preset.get("vision_models") or [])
        default_model = str(preset.get("default_model") or configured_model or "gpt-4o-mini")
        current = (configured_model or "").strip() or default_model

        if role == ModelRole.VISION:
            if (vision_override or "").strip():
                return vision_override.strip()
            if current in vision_models:
                return current
            if vision_models:
                return vision_models[0]
            return current

        if role == ModelRole.FAST:
            for m in models:
                low_m = m.lower()
                if any(tag in low_m for tag in ("-mini", "flash-lite", "flash", "instant", "8b")):
                    return m
            return current

        if role in (ModelRole.REASONING, ModelRole.CODING):
            for m in models:
                low_m = m.lower()
                if any(tag in low_m for tag in ("-pro", "gpt-4.1", "gpt-4o", "sonnet", "70b", "o4-mini")):
                    if "-mini" not in low_m and "-lite" not in low_m:
                        return m
            return current

        return current


class LogicalReasoningEngine:
    """Provides structured reasoning-mode selection and multi-approach comparison hints."""

    def identify_reasoning_modes(self, text: str, categories: list[TaskCategory]) -> list[str]:
        low = (text or "").lower()
        modes: list[str] = []
        if any(k in low for k in ("prove", "all ", "therefore", "implies", "must be", "if ")):
            modes.append("deductive")
        if any(k in low for k in ("pattern", "sequence", "trend", "next number", "always")):
            modes.append("inductive")
        if any(k in low for k in ("why did", "cause", "error", "broken", "not working", "diagnose")):
            modes.append("abductive_diagnostic")
        if any(k in low for k in ("compare", "vs", "versus", "better", "pros and cons", "trade")):
            modes.append("comparative")
        if any(k in low for k in ("what if", "suppose", "had not", "instead")):
            modes.append("counterfactual")
        if TaskCategory.MATHEMATICS in categories and "deductive" not in modes:
            modes.append("symbolic_verification")
        if not modes:
            modes.append("analytical")
        return modes

    def build_reasoning_guidance(self, analysis: IntentAnalysis) -> str:
        """Compact, non-intrusive system guidance for complex multi-step/logical queries."""
        if analysis.complexity == ComplexityLevel.SIMPLE:
            return ""
        parts = [
            f"RIC_TASK_PROFILE: categories={[c.value for c in analysis.categories]}, "
            f"complexity={analysis.complexity.value}, modes={analysis.reasoning_modes}."
        ]
        if TaskCategory.MATHEMATICS in analysis.categories:
            parts.append("Verify numeric/symbolic math with `solve_math`; show clear steps or concise answer if asked.")
        if TaskCategory.SCIENCE in analysis.categories:
            parts.append("State physical/chemical principles, units, and distinguish established science from hypotheses.")
        if TaskCategory.PROGRAMMING in analysis.categories:
            parts.append("Trace root causes across files, prefer minimal verified fixes, and respect sandboxed execution.")
        if TaskCategory.WEB_RESEARCH in analysis.categories:
            parts.append("Prioritise primary/official sources, cite URLs actually retrieved, and never fabricate results.")
        if analysis.missing_info:
            parts.append(f"Missing details detected ({', '.join(analysis.missing_info)}); ask briefly if essential.")
        return " ".join(parts)


class ResponseValidator:
    """Validates generated answers for arithmetic slips, contradictions, and unverified claims."""

    def __init__(self, math_brain: MathBrain | None = None) -> None:
        self.math = math_brain or MathBrain()

    def validate(self, question: str, answer: str, used_tools: list[str] | None = None) -> ValidationResult:
        issues: list[str] = []
        ans = (answer or "").strip()
        if not ans:
            return ValidationResult(valid=False, issues=["Empty response generated."], confidence=0.0)

        # Check for obvious contradiction phrases when claiming success
        low = ans.lower()
        if ("i have opened" in low or "i closed" in low) and ("failed" in low or "could not" in low):
            issues.append("Response contains contradictory success and failure claims.")

        # If a pure arithmetic/math equation was claimed inline without tool verification, spot-check simple `A op B = C`
        if used_tools is None or "math_brain" not in used_tools and "solve_math" not in used_tools:
            for m in re.finditer(r"(?<![A-Za-z0-9.])(\d+)\s*([+\-*])\s*(\d+)\s*=\s*(-?\d+)(?![A-Za-z0-9.])", ans):
                a, op, b, claimed = int(m.group(1)), m.group(2), int(m.group(3)), int(m.group(4))
                actual = a + b if op == "+" else (a - b if op == "-" else a * b)
                if actual != claimed:
                    issues.append(f"Arithmetic mismatch detected: {a} {op} {b} is {actual}, not {claimed}.")

        return ValidationResult(
            valid=len(issues) == 0,
            issues=issues,
            corrected_text=ans,
            confidence=1.0 if not issues else 0.55,
        )


class RocketIntelligenceCore:
    """Centralised RIC orchestration layer connecting understanding, routing, reasoning, and validation."""

    MAX_SELF_CORRECTION_RETRIES = 2

    def __init__(self, tool_registry: Any = None) -> None:
        self.classifier = TaskClassifier()
        self.complexity = ComplexityAssessor()
        self.router = ModelRouter()
        self.logic = LogicalReasoningEngine()
        self.math_brain = MathBrain()
        self.science_brain = ScienceBrain()
        self.programming_brain = ProgrammingBrain()
        self.data_brain = DataAnalysisBrain()
        self.research_eval = ResearchEvaluator()
        self.planner = TaskPlanner()
        self.platform: PlatformAdapter = get_default_platform_adapter(tool_registry)
        self.validator = ResponseValidator(self.math_brain)

    def analyze_input(
        self,
        text: str,
        provider: str = "openai",
        configured_model: str = "gpt-4o-mini",
        vision_override: str = "",
        attachments: list[AttachmentInfo] | None = None,
    ) -> IntentAnalysis:
        cleaned = (text or "").strip()
        low = cleaned.lower()
        atts = list(attachments or [])

        categories = self.classifier.classify(cleaned, atts)
        complexity = self.complexity.assess(cleaned, categories, atts)
        modes = self.logic.identify_reasoning_modes(cleaned, categories)

        # Request type detection
        if any(low.startswith(p) for p in ("open ", "close ", "minimize", "maximize", "create ", "delete ", "run ", "set ")):
            req_type = "command"
        elif any(low.startswith(p) for p in ("explain ", "why ", "how does ", "what is ", "teach ")):
            req_type = "explanation" if low.startswith(("explain ", "teach ")) else "question"
        elif "?" in cleaned:
            req_type = "question"
        elif any(c in categories for c in (TaskCategory.PROGRAMMING, TaskCategory.FILE_OPERATIONS, TaskCategory.CREATIVE)):
            req_type = "task"
        else:
            req_type = "conversation"

        refers_prev = bool(
            re.search(
                r"\b(it|that|this|those|them|the previous|last one|above|same|continue|again|earlier)\b",
                low,
            )
        )
        needs_ext = TaskCategory.WEB_RESEARCH in categories
        needs_tools = any(
            c in categories
            for c in (
                TaskCategory.MATHEMATICS,
                TaskCategory.COMPUTER_CONTROL,
                TaskCategory.FILE_OPERATIONS,
                TaskCategory.WEB_RESEARCH,
                TaskCategory.IMAGE_ANALYSIS,
                TaskCategory.VIDEO_ANALYSIS,
                TaskCategory.DOCUMENT_PROCESSING,
                TaskCategory.DATA_ANALYSIS,
            )
        )

        # Constraints (e.g., short/brief, detailed, language)
        constraints: list[str] = []
        if any(k in low for k in ("short", "brief", "concise", "tl;dr", "in one line")):
            constraints.append("concise")
        if any(k in low for k in ("detailed", "step by step", "in depth", "thorough")):
            constraints.append("detailed")

        # Role & model routing
        if any(a.kind == "image" for a in atts) or TaskCategory.IMAGE_ANALYSIS in categories:
            role = ModelRole.VISION
        elif TaskCategory.PROGRAMMING in categories:
            role = ModelRole.CODING
        elif complexity == ComplexityLevel.COMPLEX or TaskCategory.LOGICAL_REASONING in categories:
            role = ModelRole.REASONING
        elif complexity == ComplexityLevel.SIMPLE:
            role = ModelRole.FAST
        else:
            role = ModelRole.MAIN

        chosen_model = self.router.select_model(
            provider=provider,
            configured_model=configured_model,
            vision_override=vision_override,
            role=role,
        )

        suggested_tools: list[str] = []
        if TaskCategory.MATHEMATICS in categories:
            suggested_tools.append("solve_math")
        if TaskCategory.WEB_RESEARCH in categories:
            suggested_tools.append("web_search")

        return IntentAnalysis(
            raw_text=text or "",
            normalized_text=cleaned,
            request_type=req_type,
            categories=categories,
            complexity=complexity,
            refers_to_previous=refers_prev,
            needs_external_info=needs_ext,
            needs_tools=needs_tools,
            recommended_role=role,
            recommended_model=chosen_model,
            constraints=constraints,
            suggested_tools=suggested_tools,
            reasoning_modes=modes,
            attachments=atts,
        )

    def validate_response(
        self,
        question: str,
        answer: str,
        used_tools: list[str] | None = None,
    ) -> ValidationResult:
        return self.validator.validate(question, answer, used_tools=used_tools)
