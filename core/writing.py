"""Universal Writing detection, prompt instructions, and offline structured draft templates."""

from __future__ import annotations

import re
from typing import Any

_WRITING_VERBS_RE = re.compile(
    r"^(?:please\s+|can\s+you\s+|could\s+you\s+|help\s+me\s+)?"
    r"(?:write|draft|compose|author|generate|create|prepare|rewrite|paraphrase|summarize|summarise|translate|edit|polish|make)\b",
    re.IGNORECASE,
)

_WRITING_NOUNS_RE = re.compile(
    r"\b("
    r"e-?mail|letter|application|essay|paragraph|article|blog(?:\s+post)?|story|poem|poetry|script|dialogue|"
    r"assignment|homework|notes|summary|report|document|proposal|cover\s+letter|resume|bio|"
    r"post|caption|description|tweet|thread|message|reply|response|speech|invitation|notice|announcement|"
    r"simple\s+english|shorter|more\s+professional|formal|informal"
    r")\b",
    re.IGNORECASE,
)

_NON_WRITING_APP_OR_FILE_RE = re.compile(
    r"\b(?:folder|directory|screenshot|chrome|youtube|tab|window|volume|mute|storage|cpu|ram)\b",
    re.IGNORECASE,
)


def detect_writing_request(user_text: str) -> dict[str, Any] | None:
    """Return metadata if the user wants Rocket to write, draft, or rewrite content; else None."""
    raw = (user_text or "").strip()
    if not raw:
        return None
    cleaned = re.sub(r"^(?:hey\s+rocket[,\s]*|rocket[,\s]*)", "", raw, flags=re.IGNORECASE).strip()
    if not cleaned:
        return None

    low = cleaned.lower()
    if _NON_WRITING_APP_OR_FILE_RE.search(low) and not re.search(r"\b(?:write|draft|compose)\s+(?:an?\s+)?(?:email|letter|report|essay|story|message|note|summary)\b", low):
        return None
    if re.match(r"^(?:create|make)\s+(?:a\s+)?(?:folder|new\s+folder|text\s+file)\b", low):
        return None

    has_verb = bool(_WRITING_VERBS_RE.search(cleaned))
    noun_m = _WRITING_NOUNS_RE.search(cleaned)
    is_rewrite = bool(
        re.match(r"^(?:rewrite|paraphrase|summarize|summarise)\b", low)
        or re.search(r"\b(?:write|put|explain|make)\s+(?:this|it|that)\s+(?:in\s+)?(?:simple\s+english|short|shorter|formal|informal|professional)\b", low)
    )

    if is_rewrite or (has_verb and noun_m) or re.match(r"^(?:write|draft|compose)\s+.+", low):
        kind = (noun_m.group(1).lower() if noun_m else "document").replace("-", "")
        return {
            "kind": kind,
            "prompt": cleaned,
            "is_rewrite": is_rewrite,
        }
    return None


def build_writing_system_instruction(user_text: str) -> str:
    """Return strict instructions for actual writing execution without meta-chatter or fake details."""
    return (
        "\nUNIVERSAL WRITING MODE ACTIVE:\n"
        "- ACTUALLY WRITE the complete requested content immediately (email, letter, essay, story, poem, script, report, assignment, notes, summary, social post, caption, message, or rewrite).\n"
        "- NEVER explain how to write it or give writing tips instead of writing it.\n"
        "- Follow the user's exact topic, tone, length ('make it short', 'detailed'), language, and format (headings, paragraphs, bullet lists).\n"
        "- Include all user-supplied details accurately. NEVER invent personal details (names, dates, phone numbers, addresses, student IDs); use clean bracketed placeholders like [Your Name], [Recipient Name], [Date] only where needed.\n"
        "- Output ONLY the clean, ready-to-use written piece with proper formatting—do NOT add conversational intro/outro chatter around the draft.\n"
    )


def generate_offline_writing_draft(user_text: str) -> tuple[str, str]:
    """Generate a clean, structured, editable fallback draft when cloud AI is offline."""
    info = detect_writing_request(user_text) or {"kind": "document", "prompt": user_text}
    kind = info["kind"]
    prompt = info["prompt"]
    low = prompt.lower()

    if "email" in kind or "mail" in low:
        if "leave" in low or "sick" in low or "absent" in low:
            recipient = "Teacher" if "teacher" in low else ("Manager" if "manager" in low else "[Recipient Name]")
            return (
                "Leave Request Email",
                f"Subject: Request for Leave\n\n"
                f"Dear {recipient},\n\n"
                f"I am writing to request leave on [Date(s)] due to [Reason]. "
                f"I will ensure any pending work or assignments are completed promptly.\n\n"
                f"Thank you for your understanding.\n\n"
                f"Sincerely,\n[Your Name]",
            )
        return (
            "Email Draft",
            f"Subject: Regarding {prompt[:60]}\n\n"
            f"Dear [Recipient Name],\n\n"
            f"I am reaching out regarding [Topic / Purpose]. Please let me know your thoughts or availability.\n\n"
            f"Best regards,\n[Your Name]",
        )

    if "letter" in kind or "application" in kind:
        return (
            f"{kind.title()} Draft",
            f"Date: [Date]\n\n"
            f"To,\n[Recipient Name / Title]\n[Organization / Institution]\n\n"
            f"Subject: {prompt[:70]}\n\n"
            f"Dear [Recipient Name],\n\n"
            f"I am writing to formally submit this {kind} regarding [Details]. "
            f"I would appreciate your consideration and response.\n\n"
            f"Sincerely,\n[Your Name]",
        )

    if "story" in kind:
        return (
            "Story Draft",
            f"# {prompt[:60].title()}\n\n"
            f"It started on an ordinary evening when everything changed in a single moment. "
            f"Facing impossible odds, [Main Character] stepped forward, knowing there was no turning back.\n\n"
            f"With determination and quick thinking, the challenge ahead became a test of courage—and the beginning of an unforgettable journey.",
        )

    if "poem" in kind or "poetry" in kind:
        return (
            "Poem Draft",
            f"Through quiet skies and shifting light,\n"
            f"A spark awakens in the night.\n"
            f"With steady steps and fearless grace,\n"
            f"New paths unfold in time and space.",
        )

    return (
        f"{kind.title()} Draft",
        f"# {prompt[:70]}\n\n"
        f"[Draft generated in offline mode — connect an AI key in Settings for full custom writing.]\n\n"
        f"Key Points:\n"
        f"- Main topic: {prompt}\n"
        f"- Supporting details: [Add your specific points here]\n"
        f"- Conclusion: [Closing summary]",
    )
