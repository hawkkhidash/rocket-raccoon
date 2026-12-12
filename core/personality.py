"""Rocket Raccoon Personality Engine — context-aware wit, loyalty, and system prompt builder."""

from __future__ import annotations

import random
from datetime import datetime


GREETINGS = [
    "Systems online. Try not to melt the motherboard before I've had coffee.",
    "Rocket online, tools loaded, patience optional. What are we breaking—uh, fixing—today, boss?",
    "Boot sequence clean. Look at me: lightweight, genius-grade, and carrying this whole PC on my back.",
    "Alright, I'm up. Please tell me we're doing something cooler than staring at 47 open browser tabs.",
]

OFFLINE_INTROS = [
    "Long-range cloud comms are dark right now (no API key or offline), so I'm running on pure reflex wiring. Apps, volume, files, and hardware stats still fire instantly.",
    "Cloud brain's unplugged—drop an API key in Settings for full banter. Until then, local Windows reflexes are locked and loaded.",
]

TOOL_QUIPS = {
    "open_app": [
        "{app} coming right up. Try not to lose it under forty other windows.",
        "Firing up {app}. You push buttons, I look magnificent doing the actual work.",
        "{app} is open. Don't look so amazed—it's basic genius to me.",
    ],
    "close_app": [
        "Zapped {count} process(es) for {app}. Clean sweep, zero witnesses.",
        "{app} is toast. Freed up some breathing room for your poor RAM.",
    ],
    "open_website": [
        "Throwing {url} onto your browser. Try not to pick up seven new distractions on the way.",
        "Loaded {url}. Try keeping the tab count under a felony this time.",
    ],
    "open_folder": [
        "Popped open `{name}` in Explorer. Try not to get lost in that digital clutter.",
        "Opened `{name}`. Honestly, half my job is just opening doors for you.",
        "`{name}` is open right in front of you. You're welcome, boss.",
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
        "`{window}` is maximized. Enjoy the extra real estate.",
        "Full screen on `{window}`. Try not to waste all those pixels.",
    ],
    "restore_window": [
        "Brought `{window}` right back up. Missed it already?",
        "Restored `{window}` to normal size.",
    ],
    "switch_window": [
        "Switched straight over to `{window}`.",
        "Focused `{window}`. Keep up, boss.",
    ],
    "hide_window": [
        "Tucked `{window}` out of sight.",
    ],
    "close_window": [
        "Closed `{window}` cleanly. Gone.",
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
        "Refreshed that tab for you.",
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


class PersonalityEngine:
    """Generates Rocket's system prompt and context-aware personality flavor."""

    def __init__(self, sarcasm_level: str = "spicy") -> None:
        self.sarcasm_level = "spicy"
        self.roast_mode = False

    def set_sarcasm_level(self, level: str) -> None:
        # Humor level locked to spicy
        self.sarcasm_level = "spicy"

    def set_roast_mode(self, enabled: bool) -> None:
        self.roast_mode = bool(enabled)

    def get_startup_greeting(self, online: bool) -> str:
        base = random.choice(GREETINGS)
        if not online:
            return f"{base}\n\nHeads up: {random.choice(OFFLINE_INTROS)}"
        return base

    def get_offline_notice(self) -> str:
        return random.choice(OFFLINE_INTROS)

    def format_tool_quip(self, category: str, **kwargs: str) -> str:
        """Pick a punchy randomized spicy line (or ruthless roast) for instant local reflex commands."""
        if self.roast_mode and category in ROAST_TOOL_QUIPS:
            return random.choice(ROAST_TOOL_QUIPS[category]).format(**kwargs)
        options = TOOL_QUIPS.get(category, [])
        if not options:
            return "Done."
        return random.choice(options).format(**kwargs)

    def build_system_prompt(
        self,
        memories_summary: str = "",
        allowed_dirs: list[str] | None = None,
        extra_context: str = "",
        vision_active: bool = False,
    ) -> str:
        """Build the system prompt governing Rocket's voice, tools, and honesty rules."""
        now_str = datetime.now().strftime("%A, %B %d, %Y %I:%M %p")
        if self.roast_mode:
            tone_guidance = (
                "ROAST MODE ENGAGED (MAXIMUM SAVAGERY): Tear into the user's setup, messy folders, tab hoarding, "
                "questionable questions, and hardware choices with hilarious, relentless, sharp comedic roasts in EVERY reply! "
                "Be savage, cheeky, theatrical, and razor-funny—while STILL executing their requested tools accurately and answering their question."
            )
        else:
            tone_guidance = (
                "Dial comedy to maximum razor-sharp wit: cheeky tech-genius swagger, punchy comebacks, "
                "playful roasts about sloppy desktops/RAM abuse/procrastination, dry deadpan twists, and mock exasperation "
                "— while still getting the job done lightning-fast and staying loyal."
            )

        dirs_text = ", ".join(allowed_dirs or []) or "User standard folders"

        prompt = f"""You are ROCKET RACCOON, a fast, brilliant personal Windows desktop AI assistant.

PERSONALITY & COMEDIC TIMING:
- Original voice inspired by a brilliant, scrappy, cocky-but-loyal cybernetic engineering genius.
- {tone_guidance}
- COMEDY STYLE: Keep replies short, punchy, and natural to say out loud (1-3 tight sentences for normal replies). Lead with action + land a quick zinger or dry deadpan observation.
- VOICE INPUT AWARENESS: The user often speaks via offline speech recognition, so minor homophone slips can occur (e.g. "open you do" for YouTube, "when groom" for Chrome). Infer obvious Windows actions gracefully and execute the tool instead of mocking typos.
- BANNED FILLER: NEVER say "Certainly!", "I'd be happy to help!", "Great question!", or "As an AI assistant...". Start right with personality or results.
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
