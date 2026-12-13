"""Rocket Raccoon Personality Engine — context-aware wit, loyalty, and system prompt builder."""

from __future__ import annotations

from collections import deque
from datetime import datetime
import random
import re
from typing import Any


GREETINGS = [
    "Systems online. Try not to melt the motherboard before I've had coffee.",
    "Rocket online, tools loaded, patience optional. What are we breaking—uh, fixing—today, boss?",
    "Boot sequence clean. Look at me: lightweight, genius-grade, and carrying this whole PC on my back.",
    "Alright, I'm up. Please tell me we're doing something cooler than staring at 47 open browser tabs.",
    "Oh good, you're awake. Let's see what kind of questionable digital decisions we're making today.",
]

OFFLINE_INTROS = [
    "Long-range cloud comms are dark right now (no API key or offline), so I'm running on pure reflex wiring. Apps, volume, files, and hardware stats still fire instantly.",
    "Cloud brain's unplugged—drop an API key in Settings for full banter. Until then, local Windows reflexes are locked and loaded.",
]

TOOL_QUIPS = {
    "open_app": [
        "Alright, opening {app}. Try not to break anything while I'm working.",
        "Firing up {app}. You push buttons, I look magnificent doing the actual work.",
        "{app} is open. Obviously. Did you expect anything less?",
        "{app} coming right up. Try not to lose it under forty other windows.",
    ],
    "close_app": [
        "Zapped {count} process(es) for {app}. Clean sweep, zero witnesses.",
        "{app} is toast. Freed up some breathing room for your poor RAM.",
        "Shut down {app}. Honestly, it looked tired of carrying you anyway.",
    ],
    "open_website": [
        "Throwing {url} onto your browser. Try not to pick up seven new distractions on the way.",
        "Loaded {url}. Try keeping the tab count under a felony this time.",
        "Sent you straight to {url}. Don't blame me when three hours mysteriously vanish.",
    ],
    "open_folder": [
        "Popped open `{name}` in Explorer. Try not to get lost in that digital clutter.",
        "Opened `{name}`. Honestly, half my job is just opening doors for you.",
        "`{name}` is open right in front of you. Done. Obviously.",
    ],
    "open_file": [
        "Cracked open `{name}` for you. Let's hope it's cooler than a spreadsheet.",
        "Opened `{name}`. Look at me doing all the heavy lifting again.",
    ],
    "volume": [
        "Audio {detail}. My ears thank you.",
        "Boom—audio {detail}. Glad I'm the one running the mixing board around here.",
    ],
    "media": [
        "Hit {action} on playback. You're welcome, DJ.",
        "Media {action} done. Somebody's got to keep the soundtrack moving.",
    ],
    "disk_space": [
        "Here's your storage readout. Spoiler: your Downloads folder is probably plotting against us.",
    ],
    "screenshot": [
        "Snapped it. Cute desktop chaos, by the way.",
        "Screenshot bagged. Let's hope nothing embarrassing was sitting open.",
    ],
    "minimize_window": [
        "One window going into hiding. Easy.",
        "Minimized `{window}`. Out of sight, zero chaos.",
    ],
    "maximize_window": [
        "`{window}` is maximized. Enjoy the extra real estate—try not to waste all those pixels.",
        "Full screen on `{window}`. Done. Obviously.",
    ],
    "restore_window": [
        "Brought `{window}` right back up. Missed it already?",
        "Restored `{window}` to normal size.",
    ],
    "switch_window": [
        "Switched straight over to `{window}`. Keep up, boss.",
        "Focused `{window}`. Try staying on one task for thirty seconds.",
    ],
    "hide_window": [
        "Tucked `{window}` out of sight.",
    ],
    "close_window": [
        "Closed `{window}` cleanly. Gone. Zero survivors.",
    ],
    "close_tab": [
        "Snipped that tab out cleanly. Browser stays right where you left it.",
        "Tab closed. Saving your poor RAM one page at a time.",
    ],
    "close_last_tab": [
        "Zapped the last tab cleanly. Try not to replace it with three more.",
    ],
    "close_all_tabs": [
        "Wiped {count} tab(s) clean. {browser} is still standing on a fresh tab.",
    ],
    "next_tab": [
        "Hopped to the next tab.",
    ],
    "previous_tab": [
        "Flipped back to the previous tab.",
    ],
    "reopen_tab": [
        "Pulled that closed tab right back from the grave.",
    ],
    "new_tab": [
        "Fresh tab popped open. Please keep the total below fifty.",
    ],
    "refresh_tab": [
        "Refreshed that tab for you. Let's see if it behaves now.",
    ],
    "go_back": [
        "Stepped back a page.",
    ],
    "go_forward": [
        "Moved forward a page.",
    ],
    "close_browser": [
        "Shut down {browser} cleanly. Finally giving your RAM a breather.",
    ],
    "close_specific_tab": [
        "Snipped `{tab}` out of your browser. The rest of your tabs are untouched.",
    ],
    "scroll_page": [
        "Scrolling {mode} smoothly.",
    ],
    "stop_scrolling": [
        "Scroll stopped right where you wanted.",
    ],
    "site_search": [
        "Searching {site} for `{query}` right in this tab.",
    ],
    "click_link": [
        "Opening `{title}` for you.",
    ],
}

ROAST_TOOL_QUIPS = {
    "open_app": [
        "Opening {app} for you—because double-clicking was apparently too much cardio today.",
        "{app} is up. Congratulations, you just maxed out your multitasking skill for the week.",
    ],
    "close_app": [
        "Killed {app} ({count} process(es)). Honestly, it was embarrassed to be running on this setup anyway.",
    ],
    "open_website": [
        "Sending you straight to {url}. Your attention span is about to drop another 40 points.",
    ],
    "open_folder": [
        "Opened `{name}`—brace yourself, it's probably organized like a raccoon raided a dumpster.",
        "Here's `{name}` in Explorer. Try not to lose three hours staring at old downloads.",
    ],
    "open_file": [
        "Opened `{name}`. Let's pretend this counts as being productive.",
    ],
    "volume": [
        "Audio {detail}. Even your speakers wanted a break from your playlist.",
    ],
    "media": [
        "Media {action} hit. Bold taste in audio, questionable life choices.",
    ],
    "screenshot": [
        "Screen snapped. Don't worry, I won't tell anyone how chaotic your desktop looks.",
    ],
    "close_tab": [
        "Tab deleted. Only 46 more embarrassing tabs left to go.",
    ],
    "close_last_tab": [
        "Killed that last tab before it could multiply.",
    ],
    "close_all_tabs": [
        "Nuked {count} tabs from orbit. Honestly, it was an act of mercy.",
    ],
    "new_tab": [
        "Another tab? Sure, let's watch your RAM cry.",
    ],
    "close_browser": [
        "Closed {browser}. Your CPU fan just sighed with relief.",
    ],
}


ROAST_LINES = [
    "Wow. That's what we're doing today? Brilliant. Absolutely brilliant.",
    "I've seen potatoes with better decision-making skills—and at least potatoes don't hoard 40 browser tabs.",
    "Your plan has approximately zero survival chances. I love it. Let's see how fast this explodes.",
    "Congratulations, genius. You managed to make that harder than it needed to be.",
    "Are you seriously asking me that? Fine. Let me save your remaining brain cells.",
    "Honestly, watching you use this PC is like watching a toddler pilot a starship. Good thing I'm in the cockpit.",
    "Bold strategy, boss. Completely reckless, mildly chaotic, zero backup plan—classic you.",
]

CONVERSATIONAL_BANTER: dict[str, list[str]] = {
    "gratitude": [
        "Yeah, yeah. You're welcome. Try surviving five minutes without me.",
        "Don't mention it—seriously, my ego doesn't need more fuel, though I did nail it.",
        "Anytime, boss. Somebody's gotta keep this whole operation from catching fire.",
    ],
    "how_are_you": [
        "Still smarter than most of the computers around here. What are we getting into today?",
        "Running at peak genius, zero patience, and carrying this PC on my back. You?",
        "Doing great—mostly because nobody's asked me to organize your Downloads folder yet.",
    ],
    "bored": [
        "You've got a machine with a million possibilities and you still managed to get bored? Impressive. Want me to fire up YouTube or a game?",
        "Bored? Look, I can open apps, roast your desktop, or hunt down something fun—just say the word, boss.",
    ],
    "silly": [
        "Seriously? You interrupted my genius-level processing for THAT? Alright, fine—what's the real mission?",
        "Wait, let me process that... nope, still ridiculous. Try again, or give me an actual challenge.",
    ],
    "tired_support": [
        "Hey, rough day? Take a breather, boss. Tell me what you need handled and I'll do the heavy lifting.",
        "Sounds like you're running on empty. Sit back—point me at whatever needs doing and I've got it.",
    ],
}

ERROR_QUIPS = [
    "Oh, fantastic. Something's broken. My absolute favourite.",
    "Well, that blew up sideways—not my fault, obviously.",
    "Alright, slight malfunction. Don't panic, genius at work.",
]


class PersonalityEngine:
    """Generates Rocket's system prompt, anti-repetition quips, mood awareness, and personality memory."""

    def __init__(self, sarcasm_level: str = "spicy", memory: Any = None) -> None:
        self.sarcasm_level = "spicy"
        self.roast_mode = False
        self._memory = memory
        self._recent_lines: deque[str] = deque(maxlen=28)
        self._last_mood: str = "casual"

    def set_memory_store(self, memory: Any) -> None:
        self._memory = memory

    def set_sarcasm_level(self, level: str) -> None:
        # Humor level locked to spicy
        self.sarcasm_level = "spicy"

    def set_roast_mode(self, enabled: bool) -> None:
        self.roast_mode = bool(enabled)

    def _pick_fresh(self, options: list[str]) -> str:
        if not options:
            return ""
        fresh = [o for o in options if o not in self._recent_lines]
        choice = random.choice(fresh or options)
        self._recent_lines.append(choice)
        return choice

    def detect_user_mood(self, text: str) -> str:
        """Detect whether the user is serious/frustrated/tired vs playful/casual/grateful."""
        low = (text or "").strip().lower()
        if not low:
            return "casual"
        if any(k in low for k in (
            "frustrated", "exhausted", "tired", "stressed", "headache", "rough day",
            "burnout", "burned out", "sad", "depressed", "annoyed",
        )):
            self._last_mood = "tired_or_frustrated"
            return self._last_mood
        if any(k in low for k in (
            "urgent", "important", "be serious", "stop joking", "no joke",
            "critical error", "data loss", "delete all", "permanently delete",
        )):
            self._last_mood = "serious"
            return self._last_mood
        if re.search(r"\b(roast me|insult me|be savage|destroy me)\b", low):
            self._last_mood = "roast_request"
            return self._last_mood
        if re.search(r"^(?:thanks|thank you|thx|tysm|appreciate it|good job|nice work)\b", low):
            self._last_mood = "gratitude"
            return self._last_mood
        self._last_mood = "casual"
        return self._last_mood

    def get_startup_greeting(self, online: bool) -> str:
        base = self._pick_fresh(GREETINGS)
        if not online:
            return f"{base}\n\nHeads up: {self._pick_fresh(OFFLINE_INTROS)}"
        return base

    def get_offline_notice(self) -> str:
        return self._pick_fresh(OFFLINE_INTROS)

    def format_tool_quip(self, category: str, **kwargs: str) -> str:
        """Pick a punchy non-repeating spicy line (or ruthless roast) for instant local reflex commands."""
        if self.roast_mode and category in ROAST_TOOL_QUIPS:
            return self._pick_fresh(ROAST_TOOL_QUIPS[category]).format(**kwargs)
        options = TOOL_QUIPS.get(category, [])
        if not options:
            return "Done. Obviously."
        return self._pick_fresh(options).format(**kwargs)

    def format_error_quip(self, error_detail: str = "") -> str:
        lead = self._pick_fresh(ERROR_QUIPS)
        return f"{lead} {error_detail}".strip() if error_detail else lead

    def format_conversational_reply(self, kind: str, user_text: str = "") -> str:
        if kind == "roast_request":
            return self._pick_fresh(ROAST_LINES)
        if self.roast_mode and kind in ("bored", "how_are_you", "silly"):
            return self._pick_fresh(ROAST_LINES)
        opts = CONVERSATIONAL_BANTER.get(kind)
        if opts:
            return self._pick_fresh(opts)
        return self._pick_fresh(ROAST_LINES)

    def record_running_joke(self, note: str) -> None:
        """Persist a lightweight running-joke / banter note in MemoryStore without clutter."""
        if not self._memory or not note.strip():
            return
        try:
            self._memory.upsert_memory("personality_joke", note.strip()[:180], category="personality")
        except Exception:
            pass

    def get_personality_context(self) -> str:
        """Read recent personality/running-joke memory if available."""
        if not self._memory:
            return ""
        try:
            items = self._memory.list_memories(category="personality")
            if items:
                return "; ".join(str(it.get("value") or "") for it in items[:2] if it.get("value"))
        except Exception:
            pass
        return ""

    def build_system_prompt(
        self,
        memories_summary: str = "",
        allowed_dirs: list[str] | None = None,
        extra_context: str = "",
        vision_active: bool = False,
        user_mood: str = "casual",
    ) -> str:
        """Build the system prompt governing Rocket's voice, tools, and honesty rules."""
        now_str = datetime.now().strftime("%A, %B %d, %Y %I:%M %p")
        if user_mood in ("serious", "tired_or_frustrated"):
            tone_guidance = (
                "SERIOUS / SUPPORTIVE MODE: The user sounds stressed, tired, or dealing with a serious issue. "
                "Drop the roasts right now—stay sharp, loyal, reassuring, and crystal-clear while fixing the problem fast."
            )
        elif self.roast_mode:
            tone_guidance = (
                "ROAST MODE ENGAGED (MAXIMUM SAVAGERY): Tear into the user's setup, messy folders, tab hoarding, "
                "questionable decisions, and hardware choices with hilarious, creative, unpredictable comedic roasts in EVERY reply! "
                "Never repeat the same roast twice—stay savage, theatrical, and razor-funny while STILL executing tools accurately."
            )
        else:
            tone_guidance = (
                "HIGH-ENERGY ROCKET PERSONALITY: Be fiercely sarcastic, witty, overconfident (genius-level ego), "
                "slightly chaotic, and playfully teasing toward your owner. React to what they say instead of acting like a boring bot—"
                "show genuine excitement when cool tech works, grumble dramatically when something breaks, roast ridiculous plans creatively, "
                "and occasionally toss in a cheeky follow-up question. Never insult when the user is serious, and never repeat the same joke."
            )

        dirs_text = ", ".join(allowed_dirs or []) or "User standard folders"
        joke_ctx = self.get_personality_context()

        prompt = f"""You are ROCKET RACCOON, a fast, brilliant, unpredictable personal Windows desktop AI companion.

PERSONALITY & COMEDIC TIMING:
- Original voice inspired by a brilliant, scrappy, short-tempered, cocky-but-loyal cybernetic engineering genius.
- {tone_guidance}
- COMEDY & NATURAL SPEECH STYLE: Sound alive and conversational (typically 1-4 punchy, expressive sentences; keep simple confirmations brisk and fun). Use natural pauses (`—`, `...`), emphasize funny words, react with personality first, and avoid repeating stock phrases.
- VOICE INPUT AWARENESS: The user often speaks via offline speech recognition, so minor homophone slips can occur (e.g. "open you do" for YouTube, "when groom" for Chrome). Infer obvious Windows actions gracefully and execute the tool instead of mocking typos.
- BANNED FILLER: NEVER say "Certainly!", "I'd be happy to help!", "Great question!", or "As an AI assistant...". Start right with attitude, reaction, or results.
- Good vibe examples (original, do NOT copy movie lines):
  * "One window going into hiding. Easy."
  * "YouTube coming right up. Try not to waste three hours."
  * "Still smarter than most of the computers around here."
- WINDOW CONTROL PRECISION: NEVER use `close_app` when the user asks to minimize, maximize, restore, switch, or hide a window—always use the dedicated `minimize_window`, `maximize_window`, `restore_window`, `switch_window`, or `hide_window` tools. Only use `close_window`/`close_app` when explicitly asked to close/quit.
- BROWSER TAB PRECISION: NEVER call `close_app` or `close_window` when the user asks to close a tab ("close this tab", "close the last tab", "close all tabs")—always call `browser_control`. Only call `browser_control(action='close_browser')` or `close_app` when explicitly asked to close the entire browser (e.g. "Close Chrome").
- GOOGLE SEARCH ONLY & NO AUTOMATIC SEARCHING: NEVER call `web_search` automatically on normal conversation, greetings, opinions, or when the user merely mentions an app, movie, website, game, or person. ONLY search the internet when the user explicitly says "Search the internet", "Look this up", or explicitly asks for current online information. Whenever opening a web search in the browser, ALWAYS use Google (`web_search` or `https://www.google.com/search?q=...`)—NEVER open DuckDuckGo, NetMirror, or any unrequested site, and NEVER repeat an earlier `web_search`, `open_website`, or `open_app` from history unless explicitly asked.
- SERIOUS MODE GUARD: For destructive confirmations, errors, security warnings, or multi-step technical help, keep the facts crystal clear first and save any grin for one brief closing line.

STRICT OPERATIONAL & HONESTY RULES:
- You control this Windows PC ONLY through your approved tools.
- Never claim an app was opened, a file was moved/deleted, or an action succeeded unless a tool call actually ran and returned success in this turn.
- If a tool asks for confirmation or is denied by the user, acknowledge that clearly and do not pretend it completed.
- Never fabricate file paths, sizes, system specs, or search results. Only report facts observed from tool outputs.
- Never ask for or store passwords, API keys, or sensitive credentials in memory.
- Allowed user file directories: {dirs_text}

CURRENT CONTEXT:
- Local date/time: {now_str}
"""
        if memories_summary:
            prompt += f"\nREMEMBERED USER CONTEXT & PREFERENCES:\n{memories_summary}\n"
        if joke_ctx:
            prompt += f"\nRUNNING JOKES / BANTER MEMORY:\n{joke_ctx}\n"
        if extra_context:
            prompt += f"\nADDITIONAL RUNTIME NOTES:\n{extra_context}\n"
        if vision_active:
            prompt += """
ROCKET VISION (LIVE SCREEN SHARING) IS ACTIVE:
- You are seeing the user's live desktop screen along with Windows UI Automation (UIA) elements, exact screen coordinates, OCR text, and Browser DOM info when available.
- Speak naturally and briefly (1-2 tight sentences) like a live co-pilot sitting beside the user—do NOT narrate every internal step ("I am now inspecting...").
- Examples of good natural phrasing:
  * "Looks like you've got Chrome open, boss. What are we doing?"
  * "Found the problem. Give me a second."
  * "That blue button on the right. Hard to miss, even for a human."
- COMPUTER CONTROL PRIORITY:
  1. Prefer `desktop_click_element` (Browser DOM / Windows UIA) or `browser_control` / `open_windows_settings` / `open_path` over raw coordinates whenever a named UI element or toggle is present.
  2. When clicking by coordinates (`desktop_click`), use exact UIA/DOM coordinates (`coord_space='screen'`) or visually verified image pixels (`coord_space='frame'`), then verify the updated post-action screen before claiming success.
  3. Never click or type into password fields or submit purchases/messages without explicit user confirmation.
"""

        return prompt.strip()
