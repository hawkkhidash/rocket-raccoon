"""Self-correcting NLU, contextual working memory, multi-step planning, error recovery, and verification."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
import re
import time
from typing import Any, Callable
import urllib.parse

import psutil

from core.memory import MemoryStore
from tools.app_control import URI_APPS
from tools.registry import ToolRegistry

_COMMAND_VERBS = {
    "open", "launch", "start", "show", "go", "visit",
    "close", "quit", "exit", "kill",
    "minimize", "minimise", "shrink", "maximize", "maximise", "enlarge", "fullscreen",
    "restore", "unminimize", "unminimise",
    "switch", "focus", "activate",
    "search", "google", "find",
    "scroll", "keep", "stop",
    "click", "press", "play", "pause",
    "refresh", "reload", "reopen", "back", "forward",
    "mute", "unmute", "volume", "take", "capture", "create",
}

_VERB_MISSPELLINGS = {
    "scrawl": "scroll",
    "stroll": "scroll",
    "skroll": "scroll",
    "clothe": "close",
    "closed": "close",
    "clothes": "close",
    "lauch": "launch",
    "lanch": "launch",
    "opin": "open",
    "oopen": "open",
    "serch": "search",
    "sarch": "search",
    "minimise": "minimize",
    "maximise": "maximize",
    "unminimise": "unminimize",
    "swich": "switch",
    "refesh": "refresh",
    "reloade": "reload",
}

_WELL_KNOWN_PHONETIC_TARGETS: dict[str, str] = {
    "youtube": "youtube",
    "google": "google",
    "google chrome": "google chrome",
    "chrome": "chrome",
    "edge": "edge",
    "microsoft edge": "microsoft edge",
    "firefox": "firefox",
    "spotify": "spotify",
    "notepad": "notepad",
    "calculator": "calculator",
    "paint": "paint",
    "task manager": "task manager",
    "file explorer": "file explorer",
    "settings": "settings",
    "amazon": "amazon",
    "wikipedia": "wikipedia",
    "gmail": "gmail",
    "github": "github",
    "chatgpt": "chatgpt",
    "discord": "discord",
    "vlc": "vlc",
}

_PROTECTED_FOLDER_WORDS = {
    "downloads", "download", "documents", "document", "desktop",
    "pictures", "photos", "videos", "music", "home", "files", "my files",
}

_ORDINALS = {
    "first": 1, "1st": 1, "one": 1,
    "second": 2, "2nd": 2, "two": 2,
    "third": 3, "3rd": 3, "three": 3,
    "fourth": 4, "4th": 4, "four": 4,
    "fifth": 5, "5th": 5, "five": 5,
}


def phonetic_key(text: str) -> str:
    """Fold similar English consonants/vowels to catch STT homophones & imperfect pronunciation."""
    s = re.sub(r"['’]s\b", "", (text or "").lower())
    s = re.sub(r"[^a-z0-9]", "", s)
    if not s:
        return ""
    # Common English phonetic equivalents
    for src, dst in (
        ("ph", "f"),
        ("ck", "k"),
        ("qu", "k"),
        ("dg", "j"),
        ("gh", ""),
        ("kn", "n"),
        ("wr", "r"),
        ("ch", "k"),
        ("sh", "s"),
        ("th", "t"),
        ("c", "k"),
        ("q", "k"),
        ("w", "v"),
    ):
        s = s.replace(src, dst)
    # Fold voiced/unvoiced pairs for noisy mic matching
    trans = str.maketrans("bpdtgkfvzs", "ppttkkffss")
    s = s.translate(trans)
    # Deduplicate consecutive identical chars while keeping structure
    out = [s[0]]
    for ch in s[1:]:
        if ch != out[-1]:
            out.append(ch)
    return "".join(out)


def phonetic_similarity(a: str, b: str) -> float:
    """Blend orthographic and phonetic SequenceMatcher similarity (0.0 - 1.0)."""
    a_clean = re.sub(r"\s+", "", re.sub(r"['’]s\b", "", (a or "").lower())).strip()
    b_clean = re.sub(r"\s+", "", re.sub(r"['’]s\b", "", (b or "").lower())).strip()
    if not a_clean or not b_clean:
        return 0.0
    if a_clean == b_clean:
        return 1.0
    raw_sim = SequenceMatcher(None, a_clean, b_clean).ratio()
    ph_a = phonetic_key(a)
    ph_b = phonetic_key(b)
    ph_sim = SequenceMatcher(None, ph_a, ph_b).ratio() if ph_a and ph_b else raw_sim
    # Bonus when multi-word prefix matches cleanly (e.g. "google home" vs "google chrome")
    w_a = (a or "").lower().split()
    w_b = (b or "").lower().split()
    prefix_bonus = 0.08 if (len(w_a) >= 2 and len(w_b) >= 2 and w_a[0] == w_b[0]) else 0.0
    return min(1.0, max(raw_sim, ph_a and ph_sim * 0.65 + raw_sim * 0.35) + prefix_bonus)


@dataclass
class CorrectionResult:
    """Outcome of pre-execution self-correction."""

    original: str
    corrected: str
    changed: bool = False
    confidence: float = 1.0
    correction_note: str = ""
    heard_fragment: str = ""
    resolved_fragment: str = ""
    from_learned_memory: bool = False


@dataclass
class WorkingContext:
    """Short-term contextual state across conversational turns and multi-step workflows."""

    current_task: str = ""
    current_app: str = ""
    current_website: str = ""
    active_tab_title: str = ""
    active_tab_id: str = ""
    previous_search_query: str = ""
    recent_commands: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=12))
    pending_clarification: dict[str, Any] | None = None
    last_raw_input: str = ""
    last_corrected_target: tuple[str, str] | None = None
    last_updated_at: float = 0.0


class ReasoningEngine:
    """Self-thinking reasoning layer for correction, context awareness, planning, recovery & verification."""

    def __init__(self, memory: MemoryStore, tools: ToolRegistry) -> None:
        self.memory = memory
        self.tools = tools
        self.ctx = WorkingContext()
        self._corrections_cache: dict[str, str] | None = None
        self._targets_cache: list[str] | None = None
        self._targets_cache_at: float = 0.0
        self._phonetic_memo: dict[str, tuple[str, float]] = {}

    # --- Adaptive Correction Cache ------------------------------------------------

    def _get_learned_corrections(self) -> dict[str, str]:
        if self._corrections_cache is None:
            rows = self.memory.list_corrections(limit=200)
            self._corrections_cache = {r["heard_phrase"]: r["corrected_phrase"] for r in rows}
        return self._corrections_cache

    def invalidate_corrections_cache(self) -> None:
        self._corrections_cache = None
        self._phonetic_memo.clear()

    def learn_correction(self, heard: str, corrected: str, kind: str = "phrase") -> None:
        """Persist a verified correction into adaptive SQLite memory safely."""
        self.memory.save_correction(heard, corrected, kind=kind)
        self._corrections_cache = None
        self._phonetic_memo.clear()

    def _candidate_targets(self) -> list[str]:
        now = time.monotonic()
        if self._targets_cache is not None and (now - self._targets_cache_at) < 4.0:
            return self._targets_cache
        names: dict[str, None] = {}
        for k in _WELL_KNOWN_PHONETIC_TARGETS:
            names[k] = None
        for k in URI_APPS:
            names[k] = None
        try:
            for k in self.tools.apps.discover_installed_apps().keys():
                if 2 <= len(k) <= 40:
                    names[k.lower()] = None
        except Exception:
            pass
        try:
            for w in self.tools.windows.list_open_windows(include_self=False):
                stem = (w.get("process") or "").lower().removesuffix(".exe")
                if len(stem) >= 2:
                    names[stem] = None
        except Exception:
            pass
        self._targets_cache = list(names.keys())
        self._targets_cache_at = now
        return self._targets_cache

    # --- 1. Self-Correcting Input Normalization -----------------------------------

    def self_correct_input(self, raw_text: str) -> CorrectionResult:
        """Detect and repair STT mishearings, stutters, possessives, and mispronounced app names."""
        raw = " ".join((raw_text or "").strip().split())
        if not raw:
            return CorrectionResult(original="", corrected="")

        low = raw.lower().rstrip(".!?")
        # Separate optional wake prefix
        wake_prefix = ""
        m_wake = re.match(r"^(hey\s+rocket|rocket)[,\s]+(.+)$", low)
        core = m_wake.group(2).strip() if m_wake else low
        if m_wake:
            wake_prefix = f"{m_wake.group(1)}, "

        # A. Adaptive learned corrections from SQLite memory (highest priority)
        learned = self._get_learned_corrections()
        if core in learned:
            fixed = f"{wake_prefix}{learned[core]}"
            return CorrectionResult(
                original=raw,
                corrected=fixed,
                changed=True,
                confidence=0.98,
                correction_note=f"Remembered correction: `{learned[core]}`.",
                heard_fragment=core,
                resolved_fragment=learned[core],
                from_learned_memory=True,
            )

        # B. Strip consecutive repeated stutter words ("open open youtube" -> "open youtube")
        words = core.split()
        dedup_words: list[str] = []
        for w in words:
            if not dedup_words or w != dedup_words[-1] or w in ("up", "down"):
                dedup_words.append(w)

        # C. Repair obvious leading verb typos/STT homophones
        changed = False
        heard_frag = ""
        resolved_frag = ""
        if dedup_words and dedup_words[0] in _VERB_MISSPELLINGS:
            heard_frag = dedup_words[0]
            dedup_words[0] = _VERB_MISSPELLINGS[dedup_words[0]]
            resolved_frag = dedup_words[0]
            changed = True

        rebuilt = " ".join(dedup_words)

        # D. Replace learned target corrections inside command phrases (e.g. "open <heard_target>")
        m_cmd = re.match(
            r"^(open|launch|start|close|quit|minimize|minimise|maximize|maximise|restore|switch\s+to)\s+(.+)$",
            rebuilt,
        )
        if m_cmd:
            verb = m_cmd.group(1)
            target_raw = m_cmd.group(2).strip()
            target_clean = re.sub(r"['’]s\b", "", target_raw).strip()
            if target_clean in learned:
                fixed_target = learned[target_clean]
                rebuilt = f"{verb} {fixed_target}"
                return CorrectionResult(
                    original=raw,
                    corrected=f"{wake_prefix}{rebuilt}",
                    changed=True,
                    confidence=0.96,
                    heard_fragment=target_raw,
                    resolved_fragment=fixed_target,
                    from_learned_memory=True,
                )

            # Ignore folders, paths, explicit URLs, and tab phrases for app-name phonetic matching
            if (
                target_clean not in _PROTECTED_FOLDER_WORDS
                and "tab" not in target_clean.split()
                and "window" not in target_clean.split()
                and "folder" not in target_clean.split()
                and "link" not in target_clean.split()
                and "result" not in target_clean.split()
                and "video" not in target_clean.split()
                and "\\" not in target_clean
                and "/" not in target_clean
                and "." not in target_clean
            ):
                # Strip trailing filler tokens captured by STT ("chrome is" -> "chrome")
                t_stripped = re.sub(r"\s+(?:is|uh|um|please)$", "", target_clean).strip()
                candidates = self._candidate_targets()
                if t_stripped in candidates:
                    if t_stripped != target_raw:
                        rebuilt = f"{verb} {t_stripped}"
                        return CorrectionResult(
                            original=raw,
                            corrected=f"{wake_prefix}{rebuilt}",
                            changed=True,
                            confidence=0.95,
                            correction_note=f"Got it, boss. You meant {t_stripped.title()}.",
                            heard_fragment=target_raw,
                            resolved_fragment=t_stripped,
                        )
                else:
                    # Phonetic + orthographic match against known apps/sites (memoized)
                    cached_match = self._phonetic_memo.get(t_stripped)
                    if cached_match is not None:
                        best_name, best_score = cached_match
                    else:
                        best_name = ""
                        best_score = 0.0
                        t_ph = phonetic_key(t_stripped)
                        for cand in candidates:
                            if len(cand) <= 2 and phonetic_key(cand) != t_ph:
                                continue
                            sc = phonetic_similarity(t_stripped, cand)
                            if sc > best_score:
                                best_score = sc
                                best_name = cand
                        if len(self._phonetic_memo) > 256:
                            self._phonetic_memo.clear()
                        self._phonetic_memo[t_stripped] = (best_name, best_score)
                    if best_name and best_score >= 0.80:
                        rebuilt = f"{verb} {best_name}"
                        return CorrectionResult(
                            original=raw,
                            corrected=f"{wake_prefix}{rebuilt}",
                            changed=True,
                            confidence=best_score,
                            correction_note=f"Got it, boss. You meant {best_name.title()}.",
                            heard_fragment=target_raw,
                            resolved_fragment=best_name,
                        )

        return CorrectionResult(
            original=raw,
            corrected=f"{wake_prefix}{rebuilt}" if wake_prefix else rebuilt,
            changed=changed or (rebuilt != core),
            confidence=0.90 if changed else 1.0,
            heard_fragment=heard_frag,
            resolved_fragment=resolved_frag,
        )

    # --- 2. Multi-Step Task Planner -----------------------------------------------

    @staticmethod
    def plan_steps(text: str) -> list[str]:
        """Decompose multi-action requests into ordered steps only when every clause is an actionable command."""
        low = re.sub(r"^(?:hey\s+rocket[,\s]*|rocket[,\s]*)", "", (text or "").strip().lower()).strip().rstrip(".!?")
        if not low:
            return []

        # Single "open <site> and search (for) <query>" already executes fast cleanly in one step
        if re.match(r"^(?:open|go\s+to|launch)\s+(youtube|google|amazon|wikipedia)\s+and\s+search(?:\s+for)?\s+.+$", low):
            return [low]

        # Split cleanly on explicit step delimiters
        parts = [p.strip(" ,.") for p in re.split(r"\s*(?:,\s*and\s+then|,\s*then\s+|,\s*and\s+|\band\s+then\b|\bthen\b|;\s*|,\s+)\s*", low) if p.strip(" ,.")]
        if len(parts) <= 1:
            # Also try splitting "open chrome and go to youtube" style only when 2nd clause clearly begins with a command verb
            and_parts = [p.strip() for p in re.split(r"\s+and\s+", low) if p.strip()]
            if len(and_parts) >= 2 and all(
                (p.split()[0] in _COMMAND_VERBS) for p in and_parts if p.split()
            ):
                parts = and_parts
            else:
                return [low]

        # Ensure EVERY clause is genuinely a command step (prevents splitting natural prose like "compare X, Y, and Z")
        if len(parts) >= 2 and all((p.split()[0] in _COMMAND_VERBS) for p in parts if p.split()):
            return parts
        return [low]

    # --- 3. Contextual Working Memory Updates -------------------------------------

    def update_from_result(
        self,
        raw_input: str,
        resolved_input: str,
        used_tools: list[str],
        meta: dict[str, Any] | None = None,
    ) -> None:
        info = meta or {}
        low = (resolved_input or "").lower()
        self.ctx.last_raw_input = raw_input
        self.ctx.last_updated_at = time.monotonic()

        if "browser_control" in used_tools:
            if info.get("site"):
                self.ctx.current_website = str(info["site"]).lower()
            if info.get("query"):
                self.ctx.previous_search_query = str(info["query"])
            if info.get("active_tab"):
                self.ctx.active_tab_title = str(info["active_tab"])
            if info.get("browser"):
                self.ctx.current_app = str(info["browser"])
        elif "web_search" in used_tools:
            self.ctx.current_website = "google"
            if info.get("query"):
                self.ctx.previous_search_query = str(info["query"])
            self.ctx.current_app = "Google Chrome"
        elif "open_website" in used_tools:
            url = str(info.get("url", ""))
            host = (urllib.parse.urlparse(url).hostname or "").lower()
            for k in ("youtube", "google", "amazon", "wikipedia", "gmail", "github"):
                if k in host:
                    self.ctx.current_website = k
                    break
            self.ctx.current_app = "Google Chrome"
        elif "open_app" in used_tools:
            app_nm = str(info.get("app", ""))
            if app_nm:
                self.ctx.current_app = app_nm
                if "chrome" in app_nm.lower() or "edge" in app_nm.lower():
                    self.ctx.current_website = ""

        # Check plain phrasing too for fast context continuity
        for site in ("youtube", "google", "amazon", "wikipedia"):
            if f"open {site}" in low or f"go to {site}" in low:
                self.ctx.current_website = site
                self.ctx.current_app = self.ctx.current_app or "Google Chrome"

        self.ctx.recent_commands.append(
            {
                "raw": raw_input,
                "resolved": resolved_input,
                "tools": list(used_tools),
                "ok": bool(info.get("ok", True)),
            }
        )

    # --- 4. Execution Verification & Safe Recovery --------------------------------

    def verify_app_running(self, app_name: str, wait_s: float = 0.65) -> bool:
        """Check whether the requested app process or window actually exists after launch."""
        needle = re.sub(r"\.exe$", "", (app_name or "").lower()).strip()
        if not needle:
            return True
        deadline = time.monotonic() + wait_s
        while time.monotonic() < deadline:
            try:
                for p in psutil.process_iter(["name"]):
                    nm = (p.info["name"] or "").lower().removesuffix(".exe")
                    if needle in nm or nm in needle:
                        return True
                for w in self.tools.windows.list_open_windows(include_self=False):
                    if needle in (w.get("title") or "").lower() or needle in (w.get("process") or "").lower():
                        return True
            except Exception:
                pass
            time.sleep(0.10)
        return False

    def open_app_with_recovery(self, target: str) -> dict[str, Any]:
        """Open app, verify it started (for desktop apps), or recover cleanly via alias/Start Menu."""
        res = self.tools.apps.open_app(target)
        if res.get("ok"):
            # Website shortcuts open default browser cleanly; desktop apps verify process/window
            if not str(res.get("target", "")).startswith("http") and ":" not in str(res.get("target", "")):
                self.verify_app_running(str(res.get("app", target)), wait_s=0.5)
            return res

        # Recovery attempt: phonetic lookup across installed apps
        clean_t = re.sub(r"['’]s\b", "", target.lower()).strip()
        best = ""
        best_sc = 0.0
        for cand in self._candidate_targets():
            sc = phonetic_similarity(clean_t, cand)
            if sc > best_sc:
                best_sc = sc
                best = cand
        if best and best_sc >= 0.78 and best != clean_t:
            retry_res = self.tools.apps.open_app(best)
            if retry_res.get("ok"):
                retry_res["recovered_from"] = target
                retry_res["recovered_to"] = best
                return retry_res
        return res

    def open_folder_with_recovery(self, target: str) -> dict[str, Any]:
        """Try FileManager.open_path and recover if folder alias failed (e.g. Downloads fallback)."""
        res = self.tools.files.open_path(target)
        if res.get("ok"):
            return res

        low = (target or "").lower()
        for std in ("downloads", "documents", "desktop", "pictures", "videos", "music"):
            if std[:5] in low:
                candidate = Path.home() / std.title()
                if candidate.exists():
                    alt = self.tools.files.open_path(str(candidate))
                    if alt.get("ok"):
                        alt["recovered"] = True
                        return alt
        # Also inspect allowed roots directly for partial folder match
        for root in self.tools.guard.get_allowed_roots():
            if root.exists() and (low in root.name.lower() or phonetic_similarity(low, root.name.lower()) >= 0.78):
                alt = self.tools.files.open_path(str(root))
                if alt.get("ok"):
                    alt["recovered"] = True
                    return alt
        return res

    def scroll_with_recovery(self, mode: str) -> dict[str, Any]:
        """Scroll browser page and retry with active browser focus + viewport recovery if needed."""
        res = self.tools.browser.scroll_page(mode=mode)
        if res.get("ok") and not (res.get("scrollable") is False and res.get("maxScroll", 1) == 0):
            return res

        # Recovery: focus Chrome/browser window and send gentle fallback wheel scroll
        win, _ = self.tools.browser._find_browser_window()
        if win:
            hwnd = int(win["hwnd"])
            self.tools.browser._focus_browser(hwnd)
            retry = self.tools.browser.scroll_page(mode=mode)
            if retry.get("ok"):
                retry["recovered"] = True
                return retry
        return res

    # --- 5. Contextual Pre-Router (Before Fast Router / LLM) ----------------------

    def check_context_and_feedback(
        self,
        text: str,
        step_runner: Callable[[str], Any] | None = None,
    ) -> dict[str, Any] | None:
        """Handle clarification replies, adaptive user corrections, contextual 'close it', and smart tab vs app close."""
        low = " ".join((text or "").strip().lower().split()).rstrip(".!?")
        low = re.sub(r"^(?:hey\s+rocket[,\s]*|rocket[,\s]*)", "", low).strip()
        if not low:
            return None

        # A. Explicit user correction teaching: "when I say X I mean Y" or "remember X means Y"
        m_teach = re.match(
            r"^(?:when\s+i\s+say|remember(?:\s+that)?)\s+['\"]?(.+?)['\"]?\s+(?:i\s+mean|means|is)\s+['\"]?(.+?)['\"]?$",
            low,
        )
        if m_teach:
            heard, meant = m_teach.group(1).strip(), m_teach.group(2).strip()
            self.learn_correction(heard, meant, kind="explicit")
            return {
                "handled": True,
                "text": f"Locked that in, boss. Next time I hear `{heard}`, I'll run `{meant}`.",
                "used_tools": ["save_memory"],
            }

        # B. Immediate user correction: "no, I meant <X>" / "actually I meant <X>"
        m_meant = re.match(r"^(?:no[,\s]+|actually[,\s]+)?i\s+meant\s+(.+)$", low)
        if m_meant:
            meant = m_meant.group(1).strip()
            last_raw = re.sub(r"^(?:hey\s+rocket[,\s]*|rocket[,\s]*)", "", (self.ctx.last_raw_input or "").lower()).strip()
            if last_raw:
                self.learn_correction(last_raw, meant, kind="user_fix")
            # If user meant a replacement phrase vs just target app name
            if step_runner and any(meant.startswith(v + " ") for v in _COMMAND_VERBS):
                sub = step_runner(meant)
                return {
                    "handled": True,
                    "text": f"Got it, my bad—running `{meant}` and remembering that for next time. {sub.text}",
                    "used_tools": list(sub.used_tools),
                }
            if step_runner and self.ctx.last_corrected_target:
                verb_prefix = last_raw.split()[0] if last_raw else "open"
                cmd = f"{verb_prefix} {meant}" if verb_prefix in _COMMAND_VERBS else f"open {meant}"
                self.learn_correction(self.ctx.last_corrected_target[0], meant, kind="app")
                sub = step_runner(cmd)
                return {
                    "handled": True,
                    "text": f"Locked in `{meant}` for next time. {sub.text}",
                    "used_tools": list(sub.used_tools),
                }
            return {
                "handled": True,
                "text": f"Got it, boss—I'll remember you meant `{meant}`.",
                "used_tools": [],
            }

        # C. Answer to a pending clarification ("Which tab?" / "Which link?")
        pending = self.ctx.pending_clarification
        if pending:
            kind = pending.get("kind")
            candidates = pending.get("candidates") or []
            if low in ("cancel", "never mind", "nevermind", "forget it"):
                self.ctx.pending_clarification = None
                return {"handled": True, "text": "Alright, dropped it.", "used_tools": []}

            chosen = None
            # Match ordinal ("the second one", "2", "second")
            for w in re.findall(r"[a-z0-9]+", low):
                if w.isdigit() and 1 <= int(w) <= len(candidates):
                    chosen = candidates[int(w) - 1]
                    break
                if w in _ORDINALS and _ORDINALS[w] <= len(candidates):
                    chosen = candidates[_ORDINALS[w] - 1]
                    break
            # Match title/URL words
            if chosen is None:
                clean_ans = re.sub(r"^(?:the|this|that)\s+|\s+one$", "", low).strip()
                if clean_ans:
                    for c in candidates:
                        hay = f"{c.get('title', '')} {c.get('url', '')}".lower()
                        if clean_ans in hay or any(tok in hay for tok in clean_ans.split() if len(tok) >= 3):
                            chosen = c
                            break

            if chosen is not None:
                self.ctx.pending_clarification = None
                if kind == "close_tab":
                    res = self.tools.browser.close_specific_tab(chosen.get("title") or chosen.get("tab_id") or "")
                    return {
                        "handled": True,
                        "text": (
                            f"Closed `{res.get('closed_tab', chosen.get('title'))}` cleanly."
                            if res.get("ok")
                            else res.get("error", "Could not close that tab.")
                        ),
                        "used_tools": ["browser_control"],
                    }
                if kind == "click_link":
                    res = self.tools.browser.click_or_open_link(query=chosen.get("title", ""))
                    return {
                        "handled": True,
                        "text": f"Opening `{res.get('title', chosen.get('title'))}`." if res.get("ok") else res.get("error", "Could not open link."),
                        "used_tools": ["browser_control"],
                    }
                if kind == "open_screen_link":
                    target_url = str(chosen.get("url") or "").strip()
                    res = self.tools.apps.open_website(target_url)
                    return {
                        "handled": True,
                        "text": (
                            f"Opening `{res.get('url', target_url)}`."
                            if res.get("ok")
                            else res.get("error", "Could not open that link.")
                        ),
                        "used_tools": ["rocket_vision", "open_website"],
                    }

        # D. Contextual ambiguous close ("close it", "close that one", "close this one")
        if low in ("close it", "close that", "close that one", "close this one"):
            tabs = []
            try:
                tabs = self.tools.browser.sync_tab_registry()
            except Exception:
                tabs = []
            # If user explicitly asks "close that one" with 2+ open tabs, clarify cleanly instead of guessing!
            if len(tabs) >= 2 and ("that" in low or not self.ctx.active_tab_title):
                names = ", ".join(f"{t['index']}. {t['title'][:32]}" for t in tabs[:5])
                self.ctx.pending_clarification = {
                    "kind": "close_tab",
                    "candidates": tabs[:5],
                    "raw": low,
                }
                return {
                    "handled": True,
                    "text": f"Which one, boss? You've got {len(tabs)} tabs open: {names}.",
                    "used_tools": [],
                }
            if len(tabs) == 1:
                res = self.tools.browser.close_current_tab()
                return {
                    "handled": True,
                    "text": "Closed that tab cleanly and kept your browser open.",
                    "used_tools": ["browser_control"],
                }
            # Fallback to current tracked app window if no browser tabs
            if self.ctx.current_app:
                res = self.tools.windows.close_window(self.ctx.current_app)
                return {
                    "handled": True,
                    "text": f"Closed `{res.get('window', self.ctx.current_app)}`." if res.get("ok") else res.get("error", "Could not close it."),
                    "used_tools": ["close_window"],
                }
            return {
                "handled": True,
                "text": "Hold on. Which window or tab do you want me to close?",
                "used_tools": [],
            }

        # E. Self-Thinking "Close YouTube" / "Close Google" / "Close Amazon": close tab vs standalone app!
        m_close_ent = re.match(r"^close\s+(?:the\s+)?(youtube|amazon|wikipedia|github|gmail|reddit)$", low)
        if m_close_ent:
            site = m_close_ent.group(1)
            tabs = []
            try:
                tabs = self.tools.browser.sync_tab_registry()
            except Exception:
                tabs = []
            matching_tabs = [
                t for t in tabs if site in (t.get("title") or "").lower() or site in (t.get("url") or "").lower()
            ]
            if len(matching_tabs) == 1:
                res = self.tools.browser.close_specific_tab(site)
                return {
                    "handled": True,
                    "text": (
                        f"Closed only the `{res.get('closed_tab', site)}` tab—Chrome stays open."
                        if res.get("ok")
                        else res.get("error", "Could not close that tab.")
                    ),
                    "used_tools": ["browser_control"],
                }
            if len(matching_tabs) > 1:
                names = ", ".join(f"{t['index']}. {t['title'][:30]}" for t in matching_tabs[:5])
                self.ctx.pending_clarification = {
                    "kind": "close_tab",
                    "candidates": matching_tabs[:5],
                    "raw": low,
                }
                return {
                    "handled": True,
                    "text": f"Hold on. You've got {len(matching_tabs)} {site.title()} tabs open ({names})—which one should I close?",
                    "used_tools": [],
                }

        return None
