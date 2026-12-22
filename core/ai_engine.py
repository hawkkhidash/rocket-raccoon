"""Modular OpenAI-compatible AI engine with tool execution, vision analysis, and offline local fallback."""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from openai import APIConnectionError, APIStatusError, APITimeoutError, AuthenticationError, OpenAI

from core.config import ConfigManager, PROVIDER_PRESETS
from core.conversation import ConversationManager
from core.intelligence_core import AttachmentInfo, IntentAnalysis, RocketIntelligenceCore
from core.math_engine import is_math_question
from core.multimodal import (
    AudioProcessor,
    DocumentProcessor,
    ImageProcessor,
    VideoProcessor,
    classify_attachment,
)
from core.memory import MemoryStore
from core.personality import PersonalityEngine
from core.reasoning import ReasoningEngine
from core.vision_service import parse_vision_voice_command
from core.writing import (
    build_writing_system_instruction,
    detect_writing_request,
    generate_offline_writing_draft,
)
from tools.registry import ToolRegistry
from voice.speech_to_text import clean_transcript_artifacts


@dataclass
class AIResponse:
    """Result returned by AIEngine for a single user turn."""

    text: str
    used_tools: list[str] = field(default_factory=list)
    online: bool = True
    error: str = ""
    screenshot_path: str = ""
    cancelled: bool = False
    vision_action: str = ""  # "", "start", "stop", "pause", "resume"
    writing_content: str = ""
    writing_title: str = ""
    writing_prompt: str = ""


class AIEngine:
    """Coordinates LLM inference, function calling, live screen vision, and offline fallback."""

    def __init__(
        self,
        config: ConfigManager,
        memory: MemoryStore,
        conversation: ConversationManager,
        personality: PersonalityEngine,
        tools: ToolRegistry,
        vision_service: Any = None,
    ) -> None:
        self.config = config
        self.memory = memory
        self.conversation = conversation
        self.personality = personality
        self.personality.set_memory_store(self.memory)
        self.tools = tools
        self.vision_service = vision_service
        self.reasoning = ReasoningEngine(self.memory, self.tools)
        self.ric = RocketIntelligenceCore(tool_registry=self.tools)
        self.last_ric_analysis: IntentAnalysis | None = None
        self.image_proc = ImageProcessor()
        self.doc_proc = DocumentProcessor()
        self.video_proc = VideoProcessor()
        self.audio_proc = AudioProcessor()
        self._recent_image_paths: list[str] = []
        self._recent_doc_paths: list[str] = []
        self.last_connection_ok: bool = config.has_api_credentials()
        self.last_status_message: str = (
            "Ready" if self.last_connection_ok else "Offline (API key not configured)"
        )
        self._client_cache_key: tuple[str, str, str, float] | None = None
        self._client_instance: OpenAI | None = None
        self._supports_reasoning_hint: dict[str, bool] = {}
        self._conv_lock = threading.RLock()

    def set_vision_service(self, vision_service: Any) -> None:
        self.vision_service = vision_service

    def _resolve_vision_model(self) -> str | None:
        """Return the vision model: explicit override, else a vision-capable model from the provider preset."""
        override = self.config.settings.vision_model.strip()
        if override:
            return override
        preset = PROVIDER_PRESETS.get(self.config.settings.api_provider, {})
        for model in preset.get("vision_models", []):
            if model in preset.get("models", []):
                return model
        return None

    def _create_chat_completion(
        self,
        client: OpenAI,
        cancel_event: threading.Event | None = None,
        **kwargs: Any,
    ) -> Any:
        """Create a completion with transient retry/backoff and Gemini model-retirement 404 recovery."""
        max_attempts = 3
        last_exc: Exception | None = None
        for attempt in range(max_attempts):
            if cancel_event and cancel_event.is_set():
                raise InterruptedError("Cancelled by user")
            try:
                return client.chat.completions.create(**kwargs)
            except (APIConnectionError, APITimeoutError) as exc:
                if cancel_event and cancel_event.is_set():
                    raise InterruptedError("Cancelled by user") from exc
                last_exc = exc
                if attempt < max_attempts - 1:
                    time.sleep(0.25 * (attempt + 1))
                    continue
                raise
            except APIStatusError as exc:
                if cancel_event and cancel_event.is_set():
                    raise InterruptedError("Cancelled by user") from exc
                code = getattr(exc, "status_code", None)
                body = getattr(exc, "body", None)
                if isinstance(body, list) and body:
                    body = body[0]
                if isinstance(body, dict):
                    error = body.get("error") if isinstance(body.get("error"), dict) else body
                    message = str(error.get("message", ""))
                    err_code = str(error.get("code", "") or error.get("type", "") or "")
                else:
                    message = str(exc)
                    err_code = ""

                low = (message + " " + err_code).lower()
                # If provider/model doesn't accept reasoning_effort, remember and retry cleanly without it
                if code == 400 and "reasoning_effort" in kwargs and "reasoning" in low:
                    hint_key = f"{self.config.settings.api_provider}:{kwargs.get('model', '')}"
                    self._supports_reasoning_hint[hint_key] = False
                    kwargs.pop("reasoning_effort", None)
                    return client.chat.completions.create(**kwargs)

                # Transient server errors or RPM rate limit (never retry billing/quota exhaustion)
                is_quota = any(k in low for k in ("insufficient_quota", "quota", "billing", "credit"))
                if code in (500, 502, 503, 504) or (code == 429 and not is_quota):
                    last_exc = exc
                    if attempt < max_attempts - 1:
                        time.sleep(0.35 * (attempt + 1))
                        continue
                    raise

                # Recover once from Gemini's model-retirement 404 guidance
                if self.config.settings.api_provider == "gemini" and code == 404:
                    match = re.search(r"(?:use|using)\s+models/([A-Za-z0-9._-]+)", message, re.IGNORECASE)
                    if match:
                        replacement_model = match.group(1)
                        old_model = str(kwargs.get("model", ""))
                        kwargs["model"] = replacement_model
                        if old_model == self.config.settings.model:
                            self.config.settings.model = replacement_model
                        elif old_model == self.config.settings.vision_model:
                            self.config.settings.vision_model = replacement_model
                        self.config.save_settings()
                        self.config.logger.warning(
                            "Gemini retired model %s; retrying with recommended model %s.",
                            old_model,
                            replacement_model,
                        )
                        return client.chat.completions.create(**kwargs)
                raise
        if last_exc is not None:
            raise last_exc

    def _build_client(self) -> OpenAI:
        api_key = self.config.get_api_key() or "ollama-local-key"
        base_url = self.config.get_effective_base_url()
        timeout_s = min(20.0, float(self.config.settings.api_timeout_seconds))
        key = (self.config.settings.api_provider, base_url, api_key, timeout_s)
        if self._client_instance is None or self._client_cache_key != key:
            self._client_instance = OpenAI(
                api_key=api_key,
                base_url=base_url,
                timeout=timeout_s,
                max_retries=0,
            )
            self._client_cache_key = key
        return self._client_instance

    @staticmethod
    def _format_api_error(exc: Exception) -> str:
        """Turn OpenAI-compatible SDK exceptions into clear, actionable messages."""
        if isinstance(exc, AuthenticationError):
            return "API authentication failed (HTTP 401). Check your API key in Settings."
        if isinstance(exc, APIStatusError):
            code = getattr(exc, "status_code", "?")
            body = getattr(exc, "body", None)
            err_msg = ""
            err_code = ""
            if isinstance(body, list) and body:
                body = body[0]
            if isinstance(body, dict):
                err_obj = body.get("error") if isinstance(body.get("error"), dict) else body
                err_msg = str(err_obj.get("message", "") or "")
                err_code = str(err_obj.get("code", "") or err_obj.get("type", "") or "")
            if not err_msg:
                err_msg = str(exc)

            low = (err_msg + " " + err_code).lower()
            if code == 429 and ("insufficient_quota" in low or "quota" in low or "billing" in low or "credit" in low):
                return (
                    "HTTP 429 — API quota/credits exhausted. Check your provider billing/credits "
                    "(or switch Provider in Settings to Google Gemini, Groq, OpenRouter, or Ollama)."
                )
            if code == 429:
                return f"HTTP 429 — Rate limit reached ({err_msg[:140]})."
            if code == 404:
                return f"HTTP 404 — Model or endpoint not found ({err_msg[:140]})."
            return f"API HTTP {code}: {err_msg[:180]}"
        return str(exc)[:180]

    def check_connection(self) -> tuple[bool, str]:
        """Verify both credentials and actual chat-completion quota/model access."""
        if not self.config.has_api_credentials():
            self.last_connection_ok = False
            self.last_status_message = "No API key configured"
            return False, self.last_status_message
        try:
            client = self._build_client()
            self._create_chat_completion(
                client,
                model=self.config.settings.model,
                messages=[{"role": "user", "content": "ping"}],
                max_tokens=16,
            )
            self.last_connection_ok = True
            self.last_status_message = f"Connected ({self.config.settings.model})"
            return True, self.last_status_message
        except Exception as exc:
            friendly = self._format_api_error(exc)
            self.last_connection_ok = False
            self.last_status_message = friendly
            self.config.logger.warning("AI connection check failed: %s", friendly)
            return False, friendly

    def _execute_single_step(
        self,
        step_text: str,
        status_callback: Callable[[str], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> AIResponse:
        """Execute one logical action step using self-correction, local fast-path, or cloud fallback."""
        has_creds = self.config.has_api_credentials()
        fast_resp = self._try_fast_local_command(step_text, status_callback=status_callback, online=has_creds)
        if fast_resp is not None:
            self.reasoning.update_from_result(
                step_text,
                step_text,
                fast_resp.used_tools,
                {"ok": not bool(fast_resp.error)},
            )
            return fast_resp
        if not has_creds:
            return self._local_fallback(step_text, reason="No API key configured")
        return self._run_llm_loop(step_text, status_callback=status_callback, cancel_event=cancel_event)

    def _run_multi_step_plan(
        self,
        steps: list[str],
        raw_input: str,
        status_callback: Callable[[str], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> AIResponse:
        """Execute ordered multi-step user plans with cancellation, inter-step settle, and partial recovery."""
        self.reasoning.ctx.current_task = raw_input
        used_tools: list[str] = []
        completed_notes: list[str] = []
        failed_notes: list[str] = []

        for idx, step in enumerate(steps):
            if cancel_event and cancel_event.is_set():
                return AIResponse(text="", used_tools=used_tools, online=self.last_connection_ok, cancelled=True)

            corr = self.reasoning.self_correct_input(step)
            step_cmd = corr.corrected or step
            if status_callback:
                status_callback(f"Step {idx + 1}/{len(steps)}: {step_cmd}")

            has_creds = self.config.has_api_credentials()
            step_resp = self._try_fast_local_command(step_cmd, status_callback=status_callback, online=has_creds)
            if step_resp is None:
                step_resp = self._local_fallback(step_cmd, reason="Multi-step reflex")

            for t in step_resp.used_tools:
                if t not in used_tools:
                    used_tools.append(t)

            if step_resp.error:
                failed_notes.append(step_cmd)
                # Abort downstream dependent browser/search steps only if opening browser/site itself failed
                if idx == 0 and any(k in step_cmd for k in ("chrome", "edge", "browser")):
                    return AIResponse(
                        text=f"Stopped early at `{step_cmd}`: {step_resp.error}",
                        used_tools=used_tools,
                        online=self.last_connection_ok,
                        error=step_resp.error,
                    )
            else:
                completed_notes.append(step_cmd)
                self.reasoning.update_from_result(step, step_cmd, step_resp.used_tools, {"ok": True})
                # Brief async settle between dependent steps (e.g. Chrome launch -> YouTube -> search -> video)
                if idx < len(steps) - 1 and not (cancel_event and cancel_event.is_set()):
                    time.sleep(0.20)

        self.reasoning.ctx.current_task = ""
        if failed_notes and not completed_notes:
            return AIResponse(
                text=f"None of those steps worked cleanly ({', '.join(failed_notes)}).",
                used_tools=used_tools,
                online=self.last_connection_ok,
                error="Multi-step task failed",
            )
        if failed_notes:
            return AIResponse(
                text=f"Finished `{', '.join(completed_notes)}`, though `{', '.join(failed_notes)}` ran into a snag.",
                used_tools=used_tools,
                online=self.last_connection_ok,
            )
        return AIResponse(
            text=f"All done. That wasn't so difficult, was it? Completed: {', '.join(completed_notes)}.",
            used_tools=used_tools,
            online=self.last_connection_ok,
        )

    def process_message(
        self,
        user_text: str,
        status_callback: Callable[[str], None] | None = None,
        cancel_event: threading.Event | None = None,
        attachments: list[str] | None = None,
    ) -> AIResponse:
        """Process a user prompt with self-correction, contextual reasoning, multimodal routing, or cloud AI."""
        cleaned = clean_transcript_artifacts((user_text or "").strip())
        if not cleaned and not attachments:
            return AIResponse(text="Say something first, boss. I'm good, not psychic.", online=self.last_connection_ok)
        if not cleaned and attachments:
            cleaned = "Analyze the attached file(s)."

        with self._conv_lock:
            self.conversation.append_user_message(cleaned)

        # 1. Self-correct STT mistakes, typos & learned personal speech patterns BEFORE execution
        corr = self.reasoning.self_correct_input(cleaned)
        effective_text = corr.corrected or cleaned
        if corr.changed and corr.heard_fragment and corr.resolved_fragment:
            self.reasoning.ctx.last_corrected_target = (corr.heard_fragment, corr.resolved_fragment)

        att_infos: list[AttachmentInfo] = [classify_attachment(p) for p in (attachments or [])]
        has_creds = self.config.has_api_credentials()
        self.last_ric_analysis = self.ric.analyze_input(
            effective_text,
            provider=self.config.settings.api_provider,
            configured_model=self.config.settings.model,
            vision_override=self.config.settings.vision_model,
            attachments=att_infos,
        )

        # Multimodal attachment pipeline (images, video, audio, documents, or image follow-up)
        if att_infos or (
            self._recent_image_paths
            and self.last_ric_analysis.refers_to_previous
            and any(k in effective_text.lower() for k in ("image", "photo", "picture", "it", "that", "this", "what does it", "is it"))
            and not self._try_fast_local_command(effective_text, online=has_creds)
        ):
            use_atts = att_infos or [classify_attachment(p) for p in self._recent_image_paths]
            mm_resp = self._process_multimodal_attachments(
                effective_text,
                use_atts,
                status_callback=status_callback,
                cancel_event=cancel_event,
            )
            if mm_resp is not None:
                if not (cancel_event and cancel_event.is_set()):
                    with self._conv_lock:
                        self.conversation.append_assistant_message(mm_resp.text)
                return mm_resp

        # 0. Rocket Vision live lifecycle voice/text commands
        vision_cmd = parse_vision_voice_command(effective_text)
        if vision_cmd is not None:
            resp = self._handle_vision_lifecycle_command(vision_cmd, online=has_creds)
            if not (cancel_event and cancel_event.is_set()):
                with self._conv_lock:
                    self.conversation.append_assistant_message(resp.text)
            return resp

        # 2. Check adaptive corrections ("no, I meant ..."), clarification replies, & contextual references
        ctx_hit = self.reasoning.check_context_and_feedback(
            effective_text,
            step_runner=lambda s: self._execute_single_step(s, status_callback=status_callback, cancel_event=cancel_event),
        )
        if ctx_hit is not None:
            reply_text = str(ctx_hit.get("text", "Done."))
            used = list(ctx_hit.get("used_tools") or [])
            resp = AIResponse(text=reply_text, used_tools=used, online=has_creds)
            self.reasoning.update_from_result(cleaned, effective_text, used, {"ok": True})
            if not (cancel_event and cancel_event.is_set()):
                with self._conv_lock:
                    self.conversation.append_assistant_message(resp.text)
            return resp

        # 3. Multi-step natural task planner ("Open Chrome, go to YouTube, search for Rocket Raccoon, and open the first video")
        steps = self.reasoning.plan_steps(effective_text)
        if len(steps) >= 2:
            resp = self._run_multi_step_plan(steps, cleaned, status_callback=status_callback, cancel_event=cancel_event)
            if resp.cancelled or (cancel_event and cancel_event.is_set()):
                return resp
            with self._conv_lock:
                self.conversation.append_assistant_message(resp.text)
            return resp

        # 4. Instant single-step local fast-path
        fast_resp = self._try_fast_local_command(effective_text, status_callback=status_callback, online=has_creds)
        if fast_resp is not None:
            if corr.changed and corr.resolved_fragment and not fast_resp.error:
                nice_target = "YouTube" if corr.resolved_fragment.lower() == "youtube" else corr.resolved_fragment.title()
                fast_resp.text = f"Got it, boss. You meant {nice_target}. {fast_resp.text}"
            self.reasoning.update_from_result(cleaned, effective_text, fast_resp.used_tools, {"ok": not bool(fast_resp.error)})
            if not (cancel_event and cancel_event.is_set()):
                with self._conv_lock:
                    self.conversation.append_assistant_message(fast_resp.text)
            return fast_resp

        if not has_creds:
            self.last_connection_ok = False
            self.last_status_message = "Offline (API key missing)"
            resp = self._local_fallback(effective_text, reason="No API key configured")
            self.reasoning.update_from_result(cleaned, effective_text, resp.used_tools, {"ok": not bool(resp.error)})
            if not (cancel_event and cancel_event.is_set()):
                with self._conv_lock:
                    self.conversation.append_assistant_message(resp.text)
            return resp

        try:
            resp = self._run_llm_loop(
                effective_text,
                status_callback=status_callback,
                cancel_event=cancel_event,
                ric_analysis=self.last_ric_analysis,
            )
            if resp.cancelled or (cancel_event and cancel_event.is_set()):
                return AIResponse(text="", online=self.last_connection_ok, cancelled=True)
            val = self.ric.validate_response(effective_text, resp.text, used_tools=resp.used_tools)
            if not val.valid and val.issues:
                self.config.logger.warning("RIC ResponseValidator flagged: %s", "; ".join(val.issues))
            self.last_connection_ok = True
            self.last_status_message = f"Online ({self.config.settings.model})"
            self.reasoning.update_from_result(cleaned, effective_text, resp.used_tools, {"ok": not bool(resp.error)})
            with self._conv_lock:
                self.conversation.append_assistant_message(resp.text)
            return resp
        except InterruptedError:
            return AIResponse(text="", online=self.last_connection_ok, cancelled=True)
        except (AuthenticationError, APIStatusError) as exc:
            if cancel_event and cancel_event.is_set():
                return AIResponse(text="", online=self.last_connection_ok, cancelled=True)
            friendly = self._format_api_error(exc)
            self.last_connection_ok = False
            self.last_status_message = friendly
            self.config.logger.warning("AI API error: %s", friendly)
            fallback = self._local_fallback(cleaned, reason=friendly)
            self.conversation.append_assistant_message(fallback.text)
            return fallback
        except (APIConnectionError, APITimeoutError) as exc:
            if cancel_event and cancel_event.is_set():
                return AIResponse(text="", online=self.last_connection_ok, cancelled=True)
            friendly = f"Cloud AI unreachable ({type(exc).__name__})"
            self.last_connection_ok = False
            self.last_status_message = f"Unreachable ({type(exc).__name__})"
            self.config.logger.warning("AI connection error: %s", exc)
            fallback = self._local_fallback(cleaned, reason=friendly)
            self.conversation.append_assistant_message(fallback.text)
            return fallback
        except Exception as exc:
            if cancel_event and cancel_event.is_set():
                return AIResponse(text="", online=self.last_connection_ok, cancelled=True)
            self.last_connection_ok = False
            self.last_status_message = f"Error: {str(exc)[:80]}"
            self.config.logger.exception("Unexpected AI engine failure: %s", exc)
            fallback = self._local_fallback(cleaned, reason=str(exc))
            self.conversation.append_assistant_message(fallback.text)
            return fallback

    def analyze_screen(self, question: str = "What is on my screen right now?") -> AIResponse:
        """Capture an authorized screenshot and analyze it with a vision-capable model."""
        shot = self.tools.screenshot.capture(bypass_confirm=True)
        if not shot.get("ok"):
            return AIResponse(
                text=f"Couldn't grab your screen: {shot.get('error', 'cancelled')}",
                online=self.last_connection_ok,
                error=shot.get("error", ""),
            )

        shot_path = shot["path"]
        self.conversation.append_user_message(f"[Screen Look] {question}")

        if not self.config.has_api_credentials():
            msg = (
                f"I captured your screen and saved it to `{shot_path}`, "
                "but my cloud vision brain is offline (no API key configured). Configure an API key in Settings so I can read what's on it."
            )
            self.conversation.append_assistant_message(msg)
            return AIResponse(text=msg, used_tools=["capture_screenshot"], online=False, screenshot_path=shot_path)

        try:
            data_uri = self.tools.screenshot.encode_image_for_vision(shot_path)
            vision_model = self._resolve_vision_model()
            if not vision_model:
                msg = (
                    f"I captured your screen and saved it to `{shot_path}`, "
                    "but no vision-capable model is configured for your selected provider. "
                    "Pick a vision model in Settings (e.g., gpt-4o-mini, gpt-4o, gemini-2.5-flash, or llava)."
                )
                self.conversation.append_assistant_message(msg)
                return AIResponse(
                    text=msg,
                    used_tools=["capture_screenshot"],
                    online=self.last_connection_ok,
                    screenshot_path=shot_path,
                )
            client = self._build_client()
            system_prompt = self.personality.build_system_prompt(
                memories_summary=self.memory.format_memories_for_prompt(),
                allowed_dirs=self.config.settings.allowed_directories,
                extra_context="You are looking at an authorized screenshot of the user's Windows screen.",
            )
            completion = self._create_chat_completion(
                client,
                model=vision_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": question},
                            {"type": "image_url", "image_url": {"url": data_uri}},
                        ],
                    },
                ],
                max_tokens=700,
            )
            answer = completion.choices[0].message.content or "I saw the screen, though the model returned an empty reply."
            self.last_connection_ok = True
            self.conversation.append_assistant_message(answer)
            return AIResponse(
                text=answer,
                used_tools=["capture_screenshot", "vision_analyze"],
                online=True,
                screenshot_path=shot_path,
            )
        except Exception as exc:
            err_msg = (
                f"Screenshot saved to `{shot_path}`, but vision analysis failed ({exc}). "
                "Make sure your selected model supports image inputs (e.g., gpt-4o-mini or gpt-4o)."
            )
            self.conversation.append_assistant_message(err_msg)
            return AIResponse(
                text=err_msg,
                used_tools=["capture_screenshot"],
                online=False,
                error=str(exc),
                screenshot_path=shot_path,
            )

    def _process_multimodal_attachments(
        self,
        question: str,
        attachments: list[AttachmentInfo],
        status_callback: Callable[[str], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> AIResponse | None:
        """Process images, multi-image comparison, videos, audio, and documents through RIC."""
        images = [a for a in attachments if a.kind == "image"]
        videos = [a for a in attachments if a.kind == "video"]
        audios = [a for a in attachments if a.kind == "audio"]
        docs = [a for a in attachments if a.kind in ("document", "data")]
        has_creds = self.config.has_api_credentials()
        vision_model = self._resolve_vision_model()

        if images:
            self._recent_image_paths = [a.path for a in images]
            # Multiple image comparison
            if len(images) >= 2:
                if status_callback:
                    status_callback("Comparing images...")
                cmp = self.image_proc.compare(images[0].path, images[1].path)
                if not cmp.get("ok"):
                    return AIResponse(text=str(cmp.get("error")), used_tools=["image_compare"], online=False)
                if has_creds and vision_model:
                    try:
                        client = self._build_client()
                        completion = self._create_chat_completion(
                            client,
                            cancel_event=cancel_event,
                            model=vision_model,
                            messages=[
                                {"role": "system", "content": self.personality.build_system_prompt()},
                                {
                                    "role": "user",
                                    "content": [
                                        {
                                            "type": "text",
                                            "text": (
                                                f"{question}\n\n[Measured pixel diff: {cmp['difference_percent']}%, "
                                                f"most changed region: {cmp['most_changed_region']}]"
                                            ),
                                        },
                                        {"type": "image_url", "image_url": {"url": cmp["data_uri_a"]}},
                                        {"type": "image_url", "image_url": {"url": cmp["data_uri_b"]}},
                                    ],
                                },
                            ],
                            max_tokens=1000,
                        )
                        ans = (completion.choices[0].message.content or "").strip()
                        if ans:
                            return AIResponse(text=ans, used_tools=["vision_compare"], online=True)
                    except Exception:
                        pass
                status_txt = "identical" if cmp["identical"] else f"~{cmp['difference_percent']}% different (strongest change in {cmp['most_changed_region']})"
                return AIResponse(
                    text=(
                        f"Compared both images (`{Path(images[0].path).name}` {cmp['size_a']} vs "
                        f"`{Path(images[1].path).name}` {cmp['size_b']}): they are **{status_txt}**."
                    ),
                    used_tools=["image_compare"],
                    online=False,
                )

            # Single image: check if math question or math OCR
            img_info = self.image_proc.inspect(images[0].path, ocr_engine=self.tools.screen_inspector.ocr)
            if not img_info.ok:
                return AIResponse(text=img_info.error, used_tools=["image_inspect"], online=False)
            ocr_blob = " ".join(img_info.ocr_lines)
            if is_math_question(question) or (ocr_blob and is_math_question(ocr_blob)):
                return self.analyze_math_image(images[0].path, question)
            if has_creds and vision_model:
                try:
                    if status_callback:
                        status_callback("Analyzing image...")
                    client = self._build_client()
                    prompt = question
                    if img_info.ocr_lines:
                        prompt += "\n\nOCR text detected:\n" + "\n".join(img_info.ocr_lines[:20])
                    completion = self._create_chat_completion(
                        client,
                        cancel_event=cancel_event,
                        model=vision_model,
                        messages=[
                            {"role": "system", "content": self.personality.build_system_prompt()},
                            {
                                "role": "user",
                                "content": [
                                    {"type": "text", "text": prompt},
                                    {"type": "image_url", "image_url": {"url": img_info.data_uri}},
                                ],
                            },
                        ],
                        max_tokens=1100,
                    )
                    ans = (completion.choices[0].message.content or "").strip()
                    if ans:
                        return AIResponse(text=ans, used_tools=["vision_analyze"], online=True)
                except Exception:
                    pass
            ocr_summary = "\n".join(img_info.ocr_lines[:10]) if img_info.ocr_lines else "No readable text detected via offline OCR."
            return AIResponse(
                text=(
                    f"Inspected `{Path(images[0].path).name}` ({img_info.width}x{img_info.height} {img_info.format_name}). "
                    f"Cloud vision is currently offline; offline OCR found:\n{ocr_summary}"
                ),
                used_tools=["image_inspect", "ocr"],
                online=False,
            )

        if docs:
            self._recent_doc_paths = [a.path for a in docs]
            # If dataset (.csv/.json) and analysis requested, run DataAnalysisBrain directly
            data_atts = [a for a in docs if a.kind == "data" and Path(a.path).suffix.lower() in (".csv", ".json")]
            if data_atts and any(k in question.lower() for k in ("analyze", "analyse", "stats", "statistics", "correlation", "outlier", "trend", "chart", "summary")):
                d_res = self.tools.data_brain.analyze_file(data_atts[0].path, chart_out_dir=self.config.screenshots_dir)
                if d_res.get("ok"):
                    return AIResponse(
                        text=(
                            f"Dataset `{Path(data_atts[0].path).name}` ({d_res['rows']} rows, columns: {', '.join(d_res['columns'])}):\n"
                            f"- Numeric stats: {d_res['numeric_stats']}\n"
                            f"- Correlations: {d_res['correlations']}\n"
                            f"- Note: {d_res['note']}"
                            + (f"\n- Chart saved: `{d_res['chart_path']}`" if d_res.get("chart_path") else "")
                        ),
                        used_tools=["data_analysis"],
                        online=False,
                    )
            if status_callback:
                status_callback("Reading document(s)...")
            doc_contexts: list[str] = []
            for d in docs:
                parsed = self.doc_proc.parse(d.path)
                if not parsed.ok:
                    doc_contexts.append(f"File `{Path(d.path).name}` error: {parsed.error}")
                    continue
                chunks = self.doc_proc.retrieve_relevant_chunks(parsed, question, top_k=5)
                cited = "\n\n".join(f"[{Path(d.path).name} — {c['label']}]\n{c['text']}" for c in chunks)
                doc_contexts.append(cited or f"[{Path(d.path).name}] (No extractable text)")
            joined_ctx = "\n\n---\n\n".join(doc_contexts)
            if has_creds:
                try:
                    client = self._build_client()
                    completion = self._create_chat_completion(
                        client,
                        cancel_event=cancel_event,
                        model=self.config.settings.model,
                        messages=[
                            {
                                "role": "system",
                                "content": self.personality.build_system_prompt()
                                + "\nCite exact page/slide/sheet labels from the retrieved document excerpts.",
                            },
                            {"role": "user", "content": f"{question}\n\nRETRIEVED DOCUMENT EXCERPTS:\n{joined_ctx}"},
                        ],
                        max_tokens=1300,
                    )
                    ans = (completion.choices[0].message.content or "").strip()
                    if ans:
                        return AIResponse(text=ans, used_tools=["document_retrieval"], online=True)
                except Exception:
                    pass
            return AIResponse(
                text=f"Extracted relevant document sections:\n\n{joined_ctx[:2400]}",
                used_tools=["document_retrieval"],
                online=False,
            )

        if videos:
            if status_callback:
                status_callback("Sampling video frames...")
            vres = self.video_proc.analyze(videos[0].path, max_frames=5)
            if not vres.get("ok"):
                return AIResponse(text=str(vres.get("error")), used_tools=["video_analyze"], online=False)
            if has_creds and vision_model:
                try:
                    client = self._build_client()
                    content: list[dict[str, Any]] = [
                        {
                            "type": "text",
                            "text": f"{question}\n\nSampled {len(vres['frames'])} video frames in chronological order (duration ~{vres['duration_sec']}s):",
                        }
                    ]
                    for fr in vres["frames"]:
                        content.append({"type": "text", "text": f"Timestamp {fr['timestamp_sec']}s:"})
                        content.append({"type": "image_url", "image_url": {"url": fr["data_uri"]}})
                    completion = self._create_chat_completion(
                        client,
                        cancel_event=cancel_event,
                        model=vision_model,
                        messages=[
                            {"role": "system", "content": self.personality.build_system_prompt()},
                            {"role": "user", "content": content},
                        ],
                        max_tokens=1200,
                    )
                    ans = (completion.choices[0].message.content or "").strip()
                    if ans:
                        return AIResponse(text=ans, used_tools=["video_analyze"], online=True)
                except Exception:
                    pass
            ts_list = ", ".join(f"{fr['timestamp_sec']}s" for fr in vres["frames"])
            return AIResponse(
                text=f"Sampled {len(vres['frames'])} keyframes via {vres['method']} at timestamps [{ts_list}] (duration ~{vres['duration_sec']}s). Enable a Vision API key to describe the visual scenes.",
                used_tools=["video_analyze"],
                online=False,
            )

        if audios:
            if status_callback:
                status_callback("Processing audio...")
            model_dir = self.config.resolve_vosk_model_dir()
            ares = self.audio_proc.transcribe(audios[0].path, vosk_model_path=model_dir)
            if not ares.get("ok"):
                return AIResponse(text=str(ares.get("error")), used_tools=["audio_transcribe"], online=False)
            transcript = ares.get("transcript", "")
            if transcript:
                return AIResponse(
                    text=f"Audio ({ares['duration_sec']}s, {ares['sample_rate']}Hz) transcript:\n\"{transcript}\"",
                    used_tools=["audio_transcribe"],
                    online=False,
                )
            return AIResponse(
                text=f"Read audio file ({ares['duration_sec']}s, {ares['sample_rate']}Hz, {ares['channels']} ch). No offline Vosk speech model or spoken words detected.",
                used_tools=["audio_transcribe"],
                online=False,
            )

        return None

    def analyze_math_image(self, image_path: str, question: str = "") -> AIResponse:
        """Read and solve printed or handwritten mathematical questions from an image/screenshot."""
        from PIL import Image

        p = Path(image_path)
        if not p.exists():
            return AIResponse(text=f"Image not found: `{image_path}`", online=False, error="Image not found")

        ocr_lines: list[str] = []
        try:
            with Image.open(p) as im:
                ocr_res = self.tools.screen_inspector.ocr.recognize_image(im, redact=False)
                if ocr_res.get("ok"):
                    ocr_lines = [
                        str(ln.get("text") or "").strip()
                        for ln in (ocr_res.get("lines") or [])
                        if str(ln.get("text") or "").strip()
                    ]
        except Exception:
            ocr_lines = []

        # If cloud vision AI is available, inspect image visually AND require solve_math verification
        if self.config.has_api_credentials() and self._resolve_vision_model():
            try:
                data_uri = self.tools.screenshot.encode_image_for_vision(str(p))
                vision_model = self._resolve_vision_model()
                client = self._build_client()
                ocr_hint = "\n".join(f"- {ln}" for ln in ocr_lines[:15])
                prompt_text = (
                    (question.strip() or "Read every mathematical question in this image and solve each one step by step.")
                    + "\n\nMATHEMATICAL IMAGE RULES:\n"
                    "- Read fractions, exponents, roots, brackets, and handwritten symbols carefully.\n"
                    "- If multiple questions appear, solve every single one clearly.\n"
                    "- NEVER invent missing numbers or symbols; if genuinely unreadable, ask the user to clarify.\n"
                    "- Call `solve_math` to verify every computed answer.\n"
                )
                if ocr_hint:
                    prompt_text += f"\nOCR extracted lines:\n{ocr_hint}"
                sys_prompt = self.personality.build_system_prompt(
                    memories_summary=self.memory.format_memories_for_prompt(),
                    allowed_dirs=self.config.settings.allowed_directories,
                )
                completion = self._create_chat_completion(
                    client,
                    model=vision_model,
                    messages=[
                        {"role": "system", "content": sys_prompt},
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": prompt_text},
                                {"type": "image_url", "image_url": {"url": data_uri}},
                            ],
                        },
                    ],
                    max_tokens=1400,
                )
                ans = (completion.choices[0].message.content or "").strip()
                if ans:
                    return AIResponse(text=ans, used_tools=["vision_analyze", "math_brain"], online=True)
            except Exception:
                pass

        # Offline / OCR + MathBrain fallback for math images
        solved_blocks: list[str] = []
        for idx, line in enumerate(ocr_lines, start=1):
            if is_math_question(line) or re.search(r"[\d+\-*/=^()]", line):
                sol = self.tools.math_brain.solve(line)
                if sol.ok:
                    solved_blocks.append(f"### Question {idx}: `{line}`\n{sol.format_response(with_quip=False)}")

        if solved_blocks:
            return AIResponse(
                text="Alright, I scanned that image and ran the math through my symbolic brain:\n\n" + "\n\n".join(solved_blocks),
                used_tools=["ocr_math", "math_brain"],
                online=False,
            )
        if ocr_lines:
            return AIResponse(
                text=(
                    "I read the text from the image (`" + " | ".join(ocr_lines[:4]) + "`), "
                    "but couldn't parse a complete equation cleanly. Could you clarify any unclear digits or symbols?"
                ),
                used_tools=["ocr_math"],
                online=False,
            )
        return AIResponse(
            text="That image was too unclear for me to read any numbers or equations reliably—try a sharper photo or type the question.",
            used_tools=["ocr_math"],
            online=False,
            error="Unreadable math image",
        )

    def _build_clean_llm_history(self, current_user_text: str) -> list[dict[str, str]]:
        """Ensure strict user/assistant alternation ending on a user turn (required by Gemini)."""
        with self._conv_lock:
            raw = self.conversation.get_llm_history()[-8:]
        cleaned: list[dict[str, str]] = []
        for entry in raw:
            role = entry.get("role", "")
            content = (entry.get("content") or "").strip()
            if role not in ("user", "assistant") or not content:
                continue
            if cleaned and cleaned[-1]["role"] == role:
                cleaned[-1] = {"role": role, "content": f"{cleaned[-1]['content']}\n{content}"}
            else:
                cleaned.append({"role": role, "content": content})
        while cleaned and cleaned[-1]["role"] != "user":
            cleaned.pop()
        if not cleaned:
            cleaned.append({"role": "user", "content": current_user_text})
        return cleaned

    _TOOL_QUERY_STOPWORDS = frozenset(
        {"the", "and", "for", "with", "from", "into", "about", "this", "that", "your", "you", "web", "google", "search", "find", "open", "show", "look", "link"}
    )
    _NETMIRROR_ALIASES = ("netmirror", "net mirror", "met mirror", "netmiror", "metmirror")
    _EXPLICIT_SEARCH_PATTERNS = (
        re.compile(r"\bsearch\s+(?:the\s+)?(?:internet|web|online|google)\b"),
        re.compile(r"\bsearch\s+on\s+google\b"),
        re.compile(r"\blook\s+(?:this|that|it)\s+up\b"),
        re.compile(r"\blook\s+up\s+\S+"),
        re.compile(r"\b(?:find|check)\s+(?:this|that|it|for\s+me)?\s*(?:on\s+google|online|on\s+the\s+(?:internet|web))\b"),
        re.compile(r"\bbrowse\s+(?:the\s+)?(?:internet|web)\b"),
        re.compile(r"^(?:please\s+)?search(?:\s+for)?\s+\S+"),
        re.compile(r"\b(?:open|go\s+to|launch)\s+(?:youtube|google|amazon|wikipedia)\s+and\s+search\b"),
        re.compile(r"\b(?:latest|today'?s|current|live|real[- ]?time)\s+(?:news|weather|forecast|score|scores|price|prices|stock|exchange\s+rate|updates?)\b"),
        re.compile(r"\b(?:check|what'?s|what\s+is)\s+(?:the\s+)?(?:weather|forecast)\b"),
    )
    _MULTI_SEARCH_PATTERNS = (
        re.compile(r"\band\s+(?:also\s+)?search\b"),
        re.compile(r"\bsearch\s+both\b"),
        re.compile(r"\bmultiple\s+search"),
        re.compile(r"\bsearch\s+for\s+.+\s+and\s+.+\s+separately\b"),
    )

    @classmethod
    def _strip_wake_prefix(cls, text: str) -> str:
        low = (text or "").strip().lower()
        return re.sub(r"^(?:hey\s+rocket[,\s]*|rocket[,\s]*)", "", low).strip()

    @classmethod
    def _contains_netmirror(cls, text: str) -> bool:
        low = (text or "").lower()
        return any(alias in low for alias in cls._NETMIRROR_ALIASES)

    @classmethod
    def is_search_explicitly_requested(cls, user_text: str) -> bool:
        """Strict Search Permission Gate: True ONLY when the user explicitly requests online search/live info."""
        cleaned = cls._strip_wake_prefix(user_text).strip(" .!?")
        if not cleaned:
            return False
        if any(pat.search(cleaned) for pat in cls._EXPLICIT_SEARCH_PATTERNS):
            return True
        # Explicit "google <query>" command, excluding Google product names like "google chrome is slow"
        if re.match(r"^google\s+(?:for\s+)?\S+", cleaned):
            rest = re.sub(r"^google\s+(?:for\s+)?", "", cleaned)
            first_word = rest.split()[0] if rest.split() else ""
            if first_word not in {"chrome", "docs", "drive", "sheets", "slides", "maps", "meet", "calendar", "photos", "translate", "is", "was", "has"}:
                return True
        return False

    @classmethod
    def allows_multiple_searches(cls, user_text: str) -> bool:
        cleaned = cls._strip_wake_prefix(user_text)
        return any(pat.search(cleaned) for pat in cls._MULTI_SEARCH_PATTERNS)

    @classmethod
    def _validate_llm_tool_call(cls, fn_name: str, raw_arguments: str, user_text: str) -> str | None:
        """Prevent unrequested web searches, NetMirror loops, and stale tool calls from history."""
        u_low = (user_text or "").strip().lower()
        if not u_low:
            return "Blocked tool execution on empty user text."

        is_repeat_req = any(tok in u_low for tok in ("again", "repeat", "redo", "same one", "retry"))
        search_requested = cls.is_search_explicitly_requested(user_text)

        try:
            args = json.loads(raw_arguments) if raw_arguments else {}
        except json.JSONDecodeError:
            return None

        u_tokens = {
            t for t in re.findall(r"[a-z0-9]+", u_low) if len(t) >= 3 and t not in cls._TOOL_QUERY_STOPWORDS
        }

        if fn_name == "web_search":
            q = str(args.get("query", "")).strip().lower()
            if not search_requested:
                return (
                    f"Blocked unrequested web_search('{q}') because '{user_text}' "
                    "did not explicitly request an internet search."
                )
            if cls._contains_netmirror(q) and not (cls._contains_netmirror(u_low) or is_repeat_req):
                return f"Blocked automatic NetMirror search('{q}') because user did not request NetMirror."
            if is_repeat_req:
                return None
            q_tokens = {
                t for t in re.findall(r"[a-z0-9]+", q) if len(t) >= 3 and t not in cls._TOOL_QUERY_STOPWORDS
            }
            if q_tokens and not (q_tokens & u_tokens):
                return (
                    f"Blocked unrequested web_search('{q}') because your current message "
                    f"'{user_text}' did not ask to search for '{q}'."
                )

        if fn_name == "open_website":
            url = str(args.get("url", "")).strip().lower()
            if cls._contains_netmirror(url) and not cls._contains_netmirror(u_low):
                return f"Blocked automatic NetMirror navigation('{url}') because user did not request NetMirror."
            if is_repeat_req and any(v in u_low for v in ("open", "launch", "visit", "go to", "website", "site")):
                return None
            domain_tokens = {
                t for t in re.findall(r"[a-z0-9]+", url)
                if len(t) >= 3 and t not in {"http", "https", "www", "com", "org", "net", "search", "html"}
            }
            if domain_tokens and not (domain_tokens & u_tokens):
                if not any(v in u_low for v in ("open", "launch", "visit", "go to", "website", "site", "youtube", "google")):
                    return (
                        f"Blocked unrequested open_website('{url}') because '{user_text}' did not ask to open it."
                    )

        if fn_name == "browser_control":
            action = str(args.get("action", "")).strip().lower()
            b_query = str(args.get("query", "")).strip().lower()
            b_url = str(args.get("url", "")).strip().lower()
            if action == "search_in_site" and not search_requested:
                return (
                    f"Blocked unrequested browser search('{b_query}') because '{user_text}' "
                    "did not explicitly request searching."
                )
            if (cls._contains_netmirror(b_query) or cls._contains_netmirror(b_url)) and not (
                cls._contains_netmirror(u_low) or is_repeat_req
            ):
                return "Blocked automatic NetMirror browser action because user did not request NetMirror."

        if fn_name == "open_app":
            if is_repeat_req:
                return None
            app = str(args.get("app_name_or_path", "")).strip().lower()
            a_tokens = {t for t in re.findall(r"[a-z0-9]+", app) if len(t) >= 3}
            if a_tokens and not (a_tokens & u_tokens):
                if not any(v in u_low for v in ("open", "launch", "start", "run")):
                    return (
                        f"Blocked unrequested open_app('{app}') because '{user_text}' did not ask to launch it."
                    )

        return None

    def _handle_vision_lifecycle_command(self, cmd: str, online: bool) -> AIResponse:
        vs = self.vision_service
        if cmd == "start":
            if vs is not None and vs.is_active:
                return AIResponse(
                    text="My eyes are already on your screen, boss. What are we looking at?",
                    used_tools=["rocket_vision"],
                    online=online,
                )
            if vs is not None and vs.state == "PAUSED":
                vs.resume()
                return AIResponse(
                    text="Screen vision back live, boss.",
                    used_tools=["rocket_vision"],
                    online=online,
                    vision_action="resume",
                )
            return AIResponse(
                text="Requesting screen-sharing permission so I can see what's on your display.",
                used_tools=["rocket_vision"],
                online=online,
                vision_action="start",
            )
        if cmd == "stop":
            if vs is not None and vs.is_running:
                vs.stop()
                return AIResponse(
                    text="Screen vision stopped. Blindfold's back on.",
                    used_tools=["rocket_vision"],
                    online=online,
                    vision_action="stop",
                )
            return AIResponse(
                text="Screen vision isn't running right now.",
                used_tools=["rocket_vision"],
                online=online,
            )
        if cmd == "pause":
            if vs is not None and vs.is_active:
                vs.pause()
                return AIResponse(
                    text="Screen vision paused. Say the word when you want me watching again.",
                    used_tools=["rocket_vision"],
                    online=online,
                    vision_action="pause",
                )
            return AIResponse(
                text="Screen vision isn't active right now.",
                used_tools=["rocket_vision"],
                online=online,
            )
        if cmd == "resume":
            if vs is not None and vs.state == "PAUSED":
                vs.resume()
                return AIResponse(
                    text="Screen vision resumed. Back on the feed.",
                    used_tools=["rocket_vision"],
                    online=online,
                    vision_action="resume",
                )
            if vs is not None and not vs.is_running:
                return AIResponse(
                    text="Requesting screen-sharing permission to start Rocket Vision.",
                    used_tools=["rocket_vision"],
                    online=online,
                    vision_action="start",
                )
            return AIResponse(
                text="Screen vision is already live.",
                used_tools=["rocket_vision"],
                online=online,
            )
        return AIResponse(text="Done.", online=online)

    def _is_browser_foreground(self) -> bool:
        try:
            info = self.tools.screen_inspector.get_active_window_info()
            proc = (info.get("process") or "").lower()
            return proc in ("chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe", "vivaldi.exe")
        except Exception:
            return False

    def _run_llm_loop(
        self,
        user_text: str,
        status_callback: Callable[[str], None] | None = None,
        cancel_event: threading.Event | None = None,
        ric_analysis: IntentAnalysis | None = None,
    ) -> AIResponse:
        client = self._build_client()
        self.personality.set_sarcasm_level(self.config.settings.sarcasm_level)
        c = self.reasoning.ctx
        ctx_parts = []
        if c.current_app:
            ctx_parts.append(f"Current app: {c.current_app}")
        if c.current_website:
            ctx_parts.append(f"Current website: {c.current_website}")
        if c.active_tab_title:
            ctx_parts.append(f"Active tab: {c.active_tab_title}")
        if c.previous_search_query:
            ctx_parts.append(f"Previous search query: {c.previous_search_query}")

        vision_active = bool(self.vision_service and self.vision_service.is_active)
        writing_req = detect_writing_request(user_text)
        user_mood = self.personality.detect_user_mood(user_text)
        rel_mem = self.memory.format_relevant_memories_for_prompt(user_text, limit=10)
        system_prompt = self.personality.build_system_prompt(
            memories_summary=rel_mem or self.memory.format_memories_for_prompt(limit=8),
            allowed_dirs=self.config.settings.allowed_directories,
            extra_context="; ".join(ctx_parts),
            vision_active=vision_active,
            user_mood=user_mood,
        )
        if writing_req is not None:
            system_prompt += build_writing_system_instruction(user_text)
        elif is_math_question(user_text):
            system_prompt += (
                "\nMATHEMATICAL REASONING MODE:\n"
                "- Call `solve_math` to compute and verify algebraic, calculus, matrix, geometry, or arithmetic answers instead of guessing.\n"
                "- Show clear step-by-step reasoning (identify formula/identity, substitute, simplify, verify) adapted to the user's level.\n"
                "- Never invent missing numbers/symbols; if an image/question is genuinely unreadable, ask cleanly.\n"
            )
        if ric_analysis is not None:
            ric_hint = self.ric.logic.build_reasoning_guidance(ric_analysis)
            if ric_hint:
                system_prompt += f"\n{ric_hint}\n"

        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        messages.extend(self._build_clean_llm_history(user_text))

        active_model = (
            ric_analysis.recommended_model
            if ric_analysis is not None and ric_analysis.recommended_model
            else self.config.settings.model
        )
        if vision_active and self.vision_service is not None:
            if status_callback:
                status_callback("Analyzing live screen...")
            live_ctx = self.vision_service.get_live_visual_context(fresh=True, run_ocr=True)
            if live_ctx.get("ok"):
                v_model = self._resolve_vision_model()
                if v_model:
                    active_model = v_model
                ctx_block = live_ctx.get("context_text", "")
                data_uri = live_ctx.get("data_uri", "")
                if messages and messages[-1]["role"] == "user":
                    orig_txt = str(messages[-1]["content"])
                    prompt_txt = f"{orig_txt}\n\n[LIVE SCREEN CONTEXT]\n{ctx_block}"
                    if data_uri:
                        messages[-1] = {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": prompt_txt},
                                {"type": "image_url", "image_url": {"url": data_uri}},
                            ],
                        }
                    else:
                        messages[-1] = {"role": "user", "content": prompt_txt}

        all_tools = self.tools.get_openai_tools()
        search_allowed = self.is_search_explicitly_requested(user_text)
        max_searches = 3 if (search_allowed and self.allows_multiple_searches(user_text)) else (1 if search_allowed else 0)
        searches_executed = 0
        seen_tool_calls: set[tuple[str, str]] = set()
        tool_schemas = (
            list(all_tools)
            if search_allowed
            else [t for t in all_tools if t.get("function", {}).get("name") != "web_search"]
        )
        if writing_req is not None and not search_allowed:
            tool_schemas = []
        used_tools: list[str] = ["rocket_vision"] if vision_active else []
        screenshot_to_analyze: str = ""
        hint_key = f"{self.config.settings.api_provider}:{active_model}"
        extra_kwargs: dict[str, Any] = {}
        if self._supports_reasoning_hint.get(hint_key, True) and self.config.settings.api_provider in ("gemini", "openai"):
            extra_kwargs["reasoning_effort"] = "minimal"

        _SCREEN_VERIFY_TOOLS = {
            "desktop_click",
            "desktop_click_element",
            "desktop_type",
            "desktop_press_keys",
            "desktop_scroll",
            "desktop_drag_drop",
            "open_app",
            "open_windows_settings",
            "open_path",
            "switch_window",
            "browser_control",
        }
        max_rounds = 9 if vision_active else 6

        for _round in range(max_rounds):
            if cancel_event and cancel_event.is_set():
                return AIResponse(text="", used_tools=used_tools, online=True, cancelled=True)
            call_kwargs: dict[str, Any] = {
                "model": active_model,
                "messages": messages,
                "temperature": 0.75,
                "max_tokens": 2200 if writing_req is not None else (550 if vision_active else 450),
                **extra_kwargs,
            }
            if tool_schemas:
                call_kwargs["tools"] = tool_schemas
                call_kwargs["tool_choice"] = "auto"
            completion = self._create_chat_completion(
                client,
                cancel_event=cancel_event,
                **call_kwargs,
            )
            if cancel_event and cancel_event.is_set():
                return AIResponse(text="", used_tools=used_tools, online=True, cancelled=True)
            msg = completion.choices[0].message
            tool_calls = getattr(msg, "tool_calls", None) or []

            if not tool_calls:
                final_text = (msg.content or "").strip() or "Done."
                if writing_req is not None:
                    w_title = f"{str(writing_req.get('kind', 'Document')).title()} Draft"
                    return AIResponse(
                        text=final_text,
                        used_tools=used_tools + ["universal_writer"],
                        online=True,
                        screenshot_path=screenshot_to_analyze,
                        writing_content=final_text,
                        writing_title=w_title,
                        writing_prompt=user_text,
                    )
                return AIResponse(
                    text=final_text,
                    used_tools=used_tools,
                    online=True,
                    screenshot_path=screenshot_to_analyze,
                )

            # Record assistant tool-calling message preserving provider metadata (e.g. Gemini thought_signature)
            raw_msg = msg.model_dump(exclude_none=True) if hasattr(msg, "model_dump") else {}
            serialized_calls = []
            for tc in tool_calls:
                if hasattr(tc, "model_dump"):
                    serialized_calls.append(tc.model_dump(exclude_none=True))
                else:
                    serialized_calls.append(
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                    )
            assistant_entry: dict[str, Any] = {
                "role": "assistant",
                "content": raw_msg.get("content", msg.content) or "",
                "tool_calls": serialized_calls,
            }
            if "extra_content" in raw_msg:
                assistant_entry["extra_content"] = raw_msg["extra_content"]
            messages.append(assistant_entry)

            ran_screen_action = False
            for tc in tool_calls:
                if cancel_event and cancel_event.is_set():
                    self.tools.web.cancel_pending()
                    return AIResponse(text="", used_tools=used_tools, online=True, cancelled=True)
                fn_name = tc.function.name
                raw_args = tc.function.arguments or ""
                is_search_call = fn_name == "web_search"
                if fn_name == "browser_control":
                    try:
                        is_search_call = json.loads(raw_args).get("action") == "search_in_site"
                    except Exception:
                        pass

                call_sig = (fn_name, raw_args.strip())
                blocked_reason = self._validate_llm_tool_call(fn_name, raw_args, user_text)
                if not blocked_reason and call_sig in seen_tool_calls:
                    blocked_reason = f"Blocked recursive/duplicate call to '{fn_name}' in the same turn."
                if not blocked_reason and is_search_call and searches_executed >= max_searches:
                    blocked_reason = (
                        "Search limit reached for this request (maximum 1 search unless explicitly asked for more)."
                    )

                if blocked_reason:
                    self.config.logger.warning("AI guard %s", blocked_reason)
                    result_dict = {"ok": False, "blocked": True, "error": blocked_reason}
                    result_json = json.dumps(result_dict, ensure_ascii=False)
                else:
                    seen_tool_calls.add(call_sig)
                    if is_search_call:
                        searches_executed += 1
                    if fn_name not in used_tools:
                        used_tools.append(fn_name)
                    if fn_name in _SCREEN_VERIFY_TOOLS:
                        ran_screen_action = True
                    if status_callback:
                        status_callback(f"Executing: {fn_name}")
                    result_dict, result_json = self.tools.execute_tool_json(fn_name, raw_args)
                    if fn_name == "capture_screenshot" and result_dict.get("ok") and result_dict.get("analyze_with_vision"):
                        screenshot_to_analyze = result_dict.get("path", "")

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": result_json,
                    }
                )

            # Once search budget is used, strip web_search so search results can never trigger another search
            if searches_executed >= max_searches:
                tool_schemas = [t for t in tool_schemas if t.get("function", {}).get("name") != "web_search"]

            # Live Vision verification step: capture updated screen after UI actions so Rocket sees & verifies result
            if vision_active and ran_screen_action and self.vision_service is not None and not screenshot_to_analyze:
                time.sleep(0.25)
                if cancel_event and cancel_event.is_set():
                    return AIResponse(text="", used_tools=used_tools, online=True, cancelled=True)
                if status_callback:
                    status_callback("Verifying updated screen...")
                post_ctx = self.vision_service.get_live_visual_context(fresh=True, run_ocr=True)
                if post_ctx.get("ok"):
                    p_txt = f"[POST-ACTION SCREEN VERIFICATION]\n{post_ctx.get('context_text', '')}"
                    p_uri = post_ctx.get("data_uri", "")
                    if p_uri:
                        messages.append(
                            {
                                "role": "user",
                                "content": [
                                    {"type": "text", "text": p_txt},
                                    {"type": "image_url", "image_url": {"url": p_uri}},
                                ],
                            }
                        )
                    else:
                        messages.append({"role": "user", "content": p_txt})

            # If capture_screenshot requested vision inspection, inject image into next turn
            if screenshot_to_analyze:
                try:
                    data_uri = self.tools.screenshot.encode_image_for_vision(screenshot_to_analyze)
                    vision_model = self._resolve_vision_model()
                    if not vision_model:
                        return AIResponse(
                            text=f"Screenshot saved at `{screenshot_to_analyze}`, though vision analysis is unavailable: no vision-capable model configured for provider `{self.config.settings.api_provider}`.",
                            used_tools=used_tools,
                            online=True,
                            screenshot_path=screenshot_to_analyze,
                        )
                    vision_resp = self._create_chat_completion(
                        client,
                        model=vision_model,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {
                                "role": "user",
                                "content": [
                                    {"type": "text", "text": user_text},
                                    {"type": "image_url", "image_url": {"url": data_uri}},
                                ],
                            },
                        ],
                        max_tokens=700,
                    )
                    text = (vision_resp.choices[0].message.content or "").strip()
                    used_tools.append("vision_analyze")
                    return AIResponse(
                        text=text or "I grabbed the screen, though the vision model returned nothing.",
                        used_tools=used_tools,
                        online=True,
                        screenshot_path=screenshot_to_analyze,
                    )
                except Exception as exc:
                    return AIResponse(
                        text=f"Screenshot saved at `{screenshot_to_analyze}`, though vision analysis failed: {exc}",
                        used_tools=used_tools,
                        online=True,
                        error=str(exc),
                        screenshot_path=screenshot_to_analyze,
                    )

        return AIResponse(
            text="I hit my tool-step safety limit on that request. Want to break it into a smaller step?",
            used_tools=used_tools,
            online=True,
        )

    # --- Instant Local Fast-Path (<10ms zero-latency reflex actions) ----------------

    @staticmethod
    def _is_likely_website(target: str) -> bool:
        t = target.strip().lower()
        if t.startswith(("http://", "https://", "www.")):
            return True
        if " " in t or "\\" in t or "/" in t:
            return False
        web_tlds = (".com", ".org", ".net", ".io", ".ai", ".dev", ".edu", ".gov", ".co", ".in", ".uk", ".tv", ".me")
        return any(t.endswith(tld) or f"{tld}/" in t for tld in web_tlds)

    @staticmethod
    def _looks_like_folder_or_path(target: str) -> bool:
        t = re.sub(r"^(?:the|my|a|an)\s+", "", target.strip().lower()).strip()
        if any(tok in t.split() for tok in ("folder", "directory", "dir")):
            return True
        if "\\" in t or "/" in t or ":" in t:
            return True
        return t in {"desktop", "downloads", "download", "documents", "document", "pictures", "photos", "videos", "music", "home"}

    def _try_browser_intent(
        self,
        low_clean: str,
        status_callback: Callable[[str], None] | None = None,
        online: bool = True,
    ) -> AIResponse | None:
        """Deterministic intent classifier for browser tab, navigation, and safe explicit Chrome closing."""

        def _respond(
            tool_res: dict[str, Any],
            quip_cat: str,
            tool_label: str = "browser_control",
            **quip_kwargs: str,
        ) -> AIResponse:
            if tool_res.get("ok"):
                return AIResponse(
                    text=self.personality.format_tool_quip(quip_cat, **quip_kwargs),
                    used_tools=[tool_label],
                    online=online,
                )
            return AIResponse(
                text=tool_res.get("error", f"Browser action '{quip_cat}' failed."),
                used_tools=[tool_label],
                online=online,
                error="" if tool_res.get("cancelled") else tool_res.get("error", ""),
            )

        # 0. Stop scrolling immediately ("stop scrolling", "stop scroll")
        if low_clean in ("stop scrolling", "stop scroll", "halt scrolling"):
            res = self.tools.browser.stop_scrolling()
            return _respond(res, "stop_scrolling")

        # 0z. Adaptive correction inspection & removal ("show learned corrections", "forget correction X")
        if low_clean in ("show learned corrections", "show voice corrections", "list corrections", "list voice corrections"):
            rows = self.memory.list_corrections()
            if not rows:
                return AIResponse(text="No custom voice corrections learned yet.", used_tools=[], online=online)
            txt = ", ".join(f"`{r['heard_phrase']}` -> `{r['corrected_phrase']}`" for r in rows[:10])
            return AIResponse(text=f"Learned corrections: {txt}", used_tools=[], online=online)

        m_forget = re.match(r"^(?:forget|delete|remove)\s+(?:voice\s+)?correction\s+(.+)$", low_clean)
        if m_forget:
            phrase = m_forget.group(1).strip().strip("'\"")
            self.memory.delete_correction(phrase)
            self.reasoning.invalidate_corrections_cache()
            return AIResponse(text=f"Forgot voice correction for `{phrase}`.", used_tools=[], online=online)

        # 0y. Direct website shortcuts ("go to youtube", "go to google", "go to amazon", "go to wikipedia")
        m_goto = re.match(r"^(?:go\s+to|visit)\s+(youtube|google|amazon|wikipedia|gmail|github)$", low_clean)
        if m_goto:
            site_kw = m_goto.group(1)
            site_map = {
                "youtube": "https://www.youtube.com",
                "google": "https://www.google.com",
                "amazon": "https://www.amazon.com",
                "wikipedia": "https://en.wikipedia.org",
                "gmail": "https://mail.google.com",
                "github": "https://github.com",
            }
            res = self.tools.apps.open_website(site_map[site_kw])
            if res.get("ok"):
                self.reasoning.ctx.current_website = site_kw
                self.reasoning.ctx.current_app = "Google Chrome"
                return AIResponse(text=self.personality.format_tool_quip("open_website", url=res["url"]), used_tools=["open_website"], online=online)

        # 0a. Compound "open <site> and search (for) <query>" ("open YouTube and search for Minecraft")
        m_compound = re.match(
            r"^(?:open|go\s+to|launch)\s+(youtube|google|amazon|wikipedia)\s+and\s+search(?:\s+for)?\s+(.+)$",
            low_clean,
        )
        if m_compound:
            site_kw = m_compound.group(1).strip()
            q = m_compound.group(2).strip(" .!?")
            encoded_q = urllib.parse.quote_plus(q)
            site_urls = {
                "youtube": f"https://www.youtube.com/results?search_query={encoded_q}",
                "google": f"https://www.google.com/search?q={encoded_q}",
                "amazon": f"https://www.amazon.com/s?k={encoded_q}",
                "wikipedia": f"https://en.wikipedia.org/w/index.php?search={encoded_q}",
            }
            if status_callback:
                status_callback(f"Opening {site_kw.title()} & searching {q}")
            res = self.tools.browser.open_new_tab(url=site_urls[site_kw])
            if res.get("ok"):
                return AIResponse(
                    text=f"Opened {site_kw.title()} and searched for `{q}`.",
                    used_tools=["browser_control"],
                    online=online,
                )
            return AIResponse(text=res.get("error", "Could not search that site."), used_tools=["browser_control"], online=online, error=res.get("error", ""))

        # 1. Close ALL tabs (ALWAYS requires explicit confirmation inside close_all_tabs)
        if re.match(r"^close\s+(?:all|every)(?:\s+open|\s+browser|\s+chrome|\s+edge)?\s+tabs?(?:\s+please)?$", low_clean):
            if status_callback:
                status_callback("Requesting confirmation to close tabs")
            res = self.tools.browser.close_all_tabs()
            return _respond(
                res,
                "close_all_tabs",
                count=str(res.get("closed_count", "all")),
                browser=res.get("browser", "Chrome"),
            )

        # 2. Close the LAST / most recently opened tab
        if re.match(
            r"^close\s+(?:the\s+)?(?:last|newest|latest|most\s+recent(?:ly\s+opened)?)\s+tab(?:\s+please)?$",
            low_clean,
        ):
            if status_callback:
                status_callback("Closing last tab")
            res = self.tools.browser.close_last_tab()
            return _respond(res, "close_last_tab")

        # 3a. Close a specific named/numbered tab ("close the tab that has Google open", "close YouTube tab")
        m_csp = (
            re.match(r"^close\s+(?:the\s+)?tab\s+(?:that\s+has|with|for|named|called)\s+(.+?)(?:\s+open)?$", low_clean)
            or re.match(r"^close\s+(?:the\s+)?(.+?)\s+tab$", low_clean)
        )
        if m_csp:
            tab_tgt = m_csp.group(1).strip()
            if tab_tgt not in ("this", "the", "current", "active", "last", "newest", "latest", "closed"):
                if status_callback:
                    status_callback(f"Closing '{tab_tgt}' tab")
                res = self.tools.browser.close_specific_tab(tab_tgt)
                if res.get("ok"):
                    return AIResponse(
                        text=self.personality.format_tool_quip("close_specific_tab", tab=res.get("closed_tab", tab_tgt)),
                        used_tools=["browser_control"],
                        online=online,
                    )
                return AIResponse(text=res.get("error", "Could not close that tab."), used_tools=["browser_control"], online=online, error="" if res.get("cancelled") else res.get("error", ""))

        # 3. Close THIS / current / active tab (NEVER closes the browser app itself)
        if re.match(r"^close\s+(?:this|the|current|active)?\s*tab(?:\s+please)?$", low_clean):
            if status_callback:
                status_callback("Closing active tab")
            res = self.tools.browser.close_current_tab()
            return _respond(res, "close_tab")

        # 4. Explicit close browser app ("Close Chrome", "Quit Chrome", "Close Edge", "Close Firefox")
        m_cb = re.match(
            r"^(?:close|quit|exit)\s+(?:google\s+chrome|chrome|microsoft\s+edge|edge|firefox|brave|opera|vivaldi)$",
            low_clean,
        )
        if m_cb:
            browser_word = re.sub(r"^(?:close|quit|exit)\s+", "", low_clean).strip()
            if status_callback:
                status_callback(f"Closing {browser_word}")
            res = self.tools.browser.close_browser(browser_word)
            return _respond(res, "close_browser", browser=res.get("browser", browser_word.title()))

        # 5. Reopen closed tab ("Reopen the closed tab", "Restore closed tab", "Undo close tab")
        if re.match(
            r"^(?:reopen|restore|bring\s+back|undo\s+close)\s+(?:the\s+|my\s+)?(?:last\s+)?closed\s+tab$",
            low_clean,
        ) or low_clean in ("reopen tab", "reopen the tab", "reopen last tab", "undo close tab"):
            if status_callback:
                status_callback("Reopening closed tab")
            res = self.tools.browser.reopen_closed_tab()
            return _respond(res, "reopen_tab")

        # 6. Switch to NEXT tab ("Switch to the next tab", "Next tab", "Go to next tab")
        if re.match(r"^(?:(?:switch|go|move)\s+(?:to\s+)?)?(?:the\s+)?next\s+tab$", low_clean):
            if status_callback:
                status_callback("Switching to next tab")
            res = self.tools.browser.next_tab()
            return _respond(res, "next_tab")

        # 7. Go to PREVIOUS tab ("Go to the previous tab", "Previous tab", "Switch to previous tab")
        if re.match(r"^(?:(?:switch|go|move)\s+(?:to\s+)?)?(?:the\s+)?(?:previous|prev|prior)\s+tab$", low_clean):
            if status_callback:
                status_callback("Switching to previous tab")
            res = self.tools.browser.previous_tab()
            return _respond(res, "previous_tab")

        # 8. Open a NEW tab ("Open a new tab", "Open new tab", "New tab")
        if re.match(r"^(?:open\s+(?:a\s+|another\s+)?)?new\s+tab$", low_clean):
            if status_callback:
                status_callback("Opening new tab")
            res = self.tools.browser.open_new_tab()
            return _respond(res, "new_tab")

        # 9. Refresh THIS tab / page ("Refresh this tab", "Reload this tab", "Refresh the page")
        if re.match(r"^(?:refresh|reload)(?:\s+(?:this|the|current|active))?(?:\s+(?:tab|page))?$", low_clean):
            if status_callback:
                status_callback("Refreshing tab")
            res = self.tools.browser.refresh_tab()
            return _respond(res, "refresh_tab")

        # 10. Navigate Back / Forward ("Go back", "Go forward", "Previous page", "Next page")
        if re.match(r"^(?:go\s+back(?:\s+a\s+page)?|navigate\s+back|back\s+a\s+page|previous\s+page)$", low_clean):
            if status_callback:
                status_callback("Navigating back")
            res = self.tools.browser.go_back()
            return _respond(res, "go_back")

        if re.match(r"^(?:go\s+forward(?:\s+a\s+page)?|navigate\s+forward|forward\s+a\s+page|next\s+page)$", low_clean):
            if status_callback:
                status_callback("Navigating forward")
            res = self.tools.browser.go_forward()
            return _respond(res, "go_forward")

        # 11. List or switch named/numbered tab ("List tabs", "Switch to tab 2", "Switch to YouTube", "Switch to the YouTube tab")
        if low_clean in ("list tabs", "list open tabs", "show open tabs", "what tabs are open", "list all open tabs"):
            res = self.tools.browser.list_tabs()
            if res.get("ok"):
                tabs = res.get("tabs") or []
                if tabs:
                    preview = ", ".join(f"{t['index']}. {t['title']}" for t in tabs[:10])
                    return AIResponse(
                        text=f"{res.get('browser', 'Browser')} has {len(tabs)} tab(s): {preview}",
                        used_tools=["browser_control"],
                        online=online,
                    )
                return AIResponse(
                    text=f"Active {res.get('browser', 'browser')} window: `{res.get('active_window_title', 'Unknown')}`.",
                    used_tools=["browser_control"],
                    online=online,
                )
            return AIResponse(text=res.get("error", "No browser open."), used_tools=["browser_control"], online=online)

        m_tab_sw = (
            re.match(r"^(?:switch|go)\s+to\s+tab\s+(?:number\s+)?(.+)$", low_clean)
            or re.match(r"^(?:switch|go)\s+to\s+(?:the\s+)?(.+?)\s+tab$", low_clean)
            or re.match(r"^(?:switch|go)\s+to\s+(youtube|google|amazon|wikipedia|github|gmail)$", low_clean)
        )
        if m_tab_sw:
            res = self.tools.browser.switch_to_tab(m_tab_sw.group(1).strip())
            if res.get("ok"):
                return AIResponse(text=f"Switched to tab `{res.get('active_tab') or m_tab_sw.group(1).strip()}`.", used_tools=["browser_control"], online=online)
            return AIResponse(text=res.get("error", "Could not switch tab."), used_tools=["browser_control"], online=online, error=res.get("error", ""))

        # 12. Scroll control ("scroll down", "scroll up slowly", "scroll halfway down", "scroll continuously until I say stop")
        if (
            re.match(r"^(?:scroll|keep\s+scrolling)\b", low_clean)
            or low_clean in ("back to top", "go to bottom")
        ) and not any(sep in low_clean for sep in (" and ", " then ", " tell ", " what ", " why ", " how ", " check ", " find ")):
            # If Rocket Vision is active and active window is NOT a browser (e.g. Explorer, Settings, PDF, game), scroll the desktop window!
            if self.vision_service and self.vision_service.is_active and not self._is_browser_foreground():
                direction = "up" if "up" in low_clean or "top" in low_clean else ("left" if "left" in low_clean else ("right" if "right" in low_clean else "down"))
                amount = 8 if ("bottom" in low_clean or "top" in low_clean) else (2 if any(k in low_clean for k in ("little", "bit", "slow")) else 5)
                if status_callback:
                    status_callback(f"Scrolling screen {direction}")
                d_res = self.tools.desktop.scroll_screen(direction=direction, amount=amount)
                if d_res.get("ok"):
                    return AIResponse(
                        text=self.personality.format_tool_quip("scroll_page", mode=direction),
                        used_tools=["desktop_scroll"],
                        online=online,
                    )
            mode = "down"
            if "continuous" in low_clean or "until i say stop" in low_clean or low_clean.startswith("keep scrolling"):
                mode = "continuous_up" if "up" in low_clean else "continuous_down"
            elif "bottom" in low_clean or "end" in low_clean:
                mode = "bottom"
            elif "top" in low_clean:
                mode = "top"
            elif "half" in low_clean:
                mode = "half"
            elif any(k in low_clean for k in ("little", "slightly", "bit")):
                mode = "little_up" if "up" in low_clean else "little_down"
            elif "slow" in low_clean:
                mode = "slow_up" if "up" in low_clean else "slow_down"
            elif "up" in low_clean:
                mode = "up"
            if status_callback:
                status_callback("Scrolling browser page")
            res = self.reasoning.scroll_with_recovery(mode=mode)
            if res.get("ok"):
                if mode.startswith("continuous"):
                    return AIResponse(
                        text="Scrolling continuously now—just say `Stop` whenever you want me to freeze.",
                        used_tools=["browser_control"],
                        online=online,
                    )
                prefix = "Had a little malfunction there. Fixed it— " if res.get("recovered") else ""
                return AIResponse(
                    text=prefix + self.personality.format_tool_quip("scroll_page", mode=mode.replace("_", " ")),
                    used_tools=["browser_control"],
                    online=online,
                )
            return AIResponse(text=res.get("error", "Could not scroll page."), used_tools=["browser_control"], online=online, error=res.get("error", ""))

        # 13. Click / Open Links, Videos, Search Results & Buttons
        ordinal_words = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "fifth": 5, "5th": 5}
        in_new_tab = "in a new tab" in low_clean or "new tab" in low_clean
        cleaned_link_phrase = re.sub(r"\s+in\s+(?:a\s+)?new\s+tab$", "", low_clean).strip()

        def _format_screen_link_result(sres: dict[str, Any]) -> AIResponse:
            if sres.get("needs_clarification"):
                cands = sres.get("candidates") or []
                self.reasoning.ctx.pending_clarification = {
                    "kind": "open_screen_link",
                    "candidates": cands,
                    "raw": low_clean,
                }
                opts = ", ".join(f"{c['index']}. `{c['url']}`" for c in cands[:4])
                return AIResponse(
                    text=f"Which link, boss? {sres.get('error', '')} Options: {opts}",
                    used_tools=["rocket_vision"],
                    online=online,
                )
            if sres.get("ok"):
                return AIResponse(
                    text=f"Opening `{sres.get('url', sres.get('title', 'link'))}`.",
                    used_tools=["rocket_vision", "open_website"],
                    online=online,
                )
            return AIResponse(
                text=sres.get("error", "I couldn't find that link on your screen."),
                used_tools=["rocket_vision"],
                online=online,
                error=sres.get("error", ""),
            )

        # 13a. Explicit Rocket Vision screen-link commands (pointing, on screen, that website)
        if re.match(
            r"^(?:open|click)\s+(?:the\s+)?(?:link\s+(?:i\s*(?:am|'m)\s+pointing\s+at|under\s+(?:my\s+)?cursor|on\s+(?:my\s+)?screen)|(?:that|this)\s+(?:website|url)|that\s+link)$",
            cleaned_link_phrase,
        ):
            if not (self.vision_service and self.vision_service.is_active):
                return AIResponse(
                    text="Rocket Vision is off right now, boss. Click the eye icon or say 'Look at my screen' so I can see the links.",
                    used_tools=[],
                    online=online,
                )
            pointing = "pointing" in cleaned_link_phrase or "cursor" in cleaned_link_phrase
            if status_callback:
                status_callback("Scanning screen for links...")
            return _format_screen_link_result(
                self.vision_service.resolve_and_open_screen_link(pointing=pointing, fresh=True)
            )

        m_ord = re.match(r"^(?:open|click)\s+(?:the\s+)?(first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th)\s+(?:link|result|item|video)$", cleaned_link_phrase)
        if m_ord:
            idx = ordinal_words[m_ord.group(1)]
            kind = "video" if cleaned_link_phrase.endswith("video") else "any"
            if self.vision_service and self.vision_service.is_active and kind != "video" and not self._is_browser_foreground():
                if status_callback:
                    status_callback("Scanning screen for links...")
                return _format_screen_link_result(
                    self.vision_service.resolve_and_open_screen_link(ordinal=idx, fresh=True)
                )
            res = self.tools.browser.click_or_open_link(ordinal=idx, kind=kind, new_tab=in_new_tab)
            if not res.get("ok") and not res.get("needs_clarification") and self.vision_service and self.vision_service.is_active:
                sres = self.vision_service.resolve_and_open_screen_link(ordinal=idx, fresh=True)
                if sres.get("ok") or sres.get("needs_clarification"):
                    return _format_screen_link_result(sres)
            if res.get("needs_clarification"):
                self.reasoning.ctx.pending_clarification = {"kind": "click_link", "candidates": res.get("candidates", []), "raw": low_clean}
                opts = ", ".join(f"`{c['title']}`" for c in res.get("candidates", []))
                return AIResponse(text=f"Hold on. {res['error']} Candidates: {opts}", used_tools=["browser_control"], online=online)
            if res.get("ok"):
                return AIResponse(text=self.personality.format_tool_quip("click_link", title=res.get("title", "link")), used_tools=["browser_control"], online=online)
            return AIResponse(text=res.get("error", "Could not open that link."), used_tools=["browser_control"], online=online, error=res.get("error", ""))

        if cleaned_link_phrase in ("open this video", "open the video", "play this video"):
            res = self.tools.browser.click_or_open_link(kind="video", new_tab=in_new_tab)
            if res.get("ok"):
                return AIResponse(text=self.personality.format_tool_quip("click_link", title=res.get("title", "video")), used_tools=["browser_control"], online=online)
            return AIResponse(text=res.get("error", "Could not open video."), used_tools=["browser_control"], online=online, error=res.get("error", ""))

        if cleaned_link_phrase in ("open the selected result", "open selected result", "open selected link", "open this link"):
            if cleaned_link_phrase == "open this link" and self.vision_service and self.vision_service.is_active and not self._is_browser_foreground():
                if status_callback:
                    status_callback("Scanning screen for links...")
                return _format_screen_link_result(self.vision_service.resolve_and_open_screen_link(fresh=True))
            res = self.tools.browser.click_or_open_link(selected_only=True, new_tab=in_new_tab)
            if not res.get("ok") and cleaned_link_phrase == "open this link" and self.vision_service and self.vision_service.is_active:
                return _format_screen_link_result(self.vision_service.resolve_and_open_screen_link(fresh=True))
            if res.get("ok"):
                return AIResponse(text=self.personality.format_tool_quip("click_link", title=res.get("title", "link")), used_tools=["browser_control"], online=online)
            return AIResponse(text=res.get("error", "No selected link found."), used_tools=["browser_control"], online=online, error=res.get("error", ""))

        m_named_link = re.match(r"^(?:open|click)\s+(?:the\s+)?([a-z0-9._\- ]+?)\s+(?:link|website|url)$", cleaned_link_phrase)
        if m_named_link and not m_named_link.group(1).strip() in ("selected", "first", "1st", "second", "2nd", "third", "3rd", "fourth", "4th", "fifth", "5th"):
            kw = m_named_link.group(1).strip()
            if self.vision_service and self.vision_service.is_active:
                if status_callback:
                    status_callback(f"Finding {kw} link on screen...")
                sres = self.vision_service.resolve_and_open_screen_link(query=kw, fresh=True)
                if sres.get("ok") or sres.get("needs_clarification") or not self._is_browser_foreground():
                    return _format_screen_link_result(sres)
            res = self.tools.browser.click_or_open_link(query=kw, kind="link", new_tab=in_new_tab)
            if res.get("ok"):
                return AIResponse(text=self.personality.format_tool_quip("click_link", title=res.get("title", "link")), used_tools=["browser_control"], online=online)
            return AIResponse(text=res.get("error", f"Could not find a {kw} link."), used_tools=["browser_control"], online=online, error=res.get("error", ""))

        m_btn = re.match(r"^(?:click|press)\s+(?:the\s+)?(.+?)\s+button$", cleaned_link_phrase)
        if m_btn:
            tgt_btn = m_btn.group(1).strip()
            if self.vision_service and self.vision_service.is_active and not self._is_browser_foreground():
                d_res = self.tools.desktop.click_element(query=tgt_btn, control_type="Button")
                if d_res.get("ok"):
                    return AIResponse(
                        text=f"Clicked `{d_res.get('element', tgt_btn)}`.",
                        used_tools=["desktop_click_element"],
                        online=online,
                    )
                if online:
                    return None
            res = self.tools.browser.click_or_open_link(query=tgt_btn, kind="button", new_tab=in_new_tab)
            if res.get("needs_clarification"):
                self.reasoning.ctx.pending_clarification = {"kind": "click_link", "candidates": res.get("candidates", []), "raw": low_clean}
                opts = ", ".join(f"`{c['title']}`" for c in res.get("candidates", []))
                return AIResponse(text=f"Hold on. {res['error']} Candidates: {opts}", used_tools=["browser_control"], online=online)
            if res.get("ok"):
                return AIResponse(text=self.personality.format_tool_quip("click_link", title=res.get("title", "button")), used_tools=["browser_control"], online=online)
            if self.vision_service and self.vision_service.is_active:
                d_res = self.tools.desktop.click_element(query=tgt_btn, control_type="Button")
                if d_res.get("ok"):
                    return AIResponse(text=f"Clicked `{d_res.get('element', tgt_btn)}`.", used_tools=["desktop_click_element"], online=online)
                if online:
                    return None
            return AIResponse(text=res.get("error", "Could not find that button."), used_tools=["browser_control"], online=online, error=res.get("error", ""))

        m_link_q = re.match(r"^(?:open|click)\s+(?:the\s+)?link\s+(?:about|for|to)\s+(.+)$", cleaned_link_phrase)
        if m_link_q:
            res = self.tools.browser.click_or_open_link(query=m_link_q.group(1).strip(), kind="link", new_tab=in_new_tab)
            if res.get("needs_clarification"):
                self.reasoning.ctx.pending_clarification = {"kind": "click_link", "candidates": res.get("candidates", []), "raw": low_clean}
                opts = ", ".join(f"`{c['title']}`" for c in res.get("candidates", []))
                return AIResponse(text=f"Hold on. {res['error']} Candidates: {opts}", used_tools=["browser_control"], online=online)
            if res.get("ok"):
                return AIResponse(text=self.personality.format_tool_quip("click_link", title=res.get("title", "link")), used_tools=["browser_control"], online=online)
            return AIResponse(text=res.get("error", "Could not find that link."), used_tools=["browser_control"], online=online, error=res.get("error", ""))

        # 14. Intelligent In-Site Search ("search for <q>" searches active YouTube/Google/Amazon/Wikipedia tab; explicit "google <q>" opens Google)
        if self.is_search_explicitly_requested(low_clean):
            m_explicit_google = re.match(r"^(?:search\s+(?:on\s+)?google\s+(?:for\s+)?|google\s+(?:for\s+)?)(.+)$", low_clean)
            if m_explicit_google:
                q = re.sub(r"\s+on\s+google$", "", m_explicit_google.group(1).strip()).strip(" .!?")
                if q:
                    if status_callback:
                        status_callback(f"Searching Google for {q}")
                    res = self.tools.web.search(q, open_in_browser=True)
                    if res.get("ok"):
                        return AIResponse(text=f"Searching Google for `{q}`.", used_tools=["web_search"], online=online)

            m_site_search = re.match(r"^search(?:\s+the\s+web)?\s+(?:for\s+)?(.+)$", low_clean)
            if m_site_search:
                q = m_site_search.group(1).strip(" .!?")
                if q:
                    if status_callback:
                        status_callback(f"Searching for {q}")
                    res = self.tools.browser.search_in_active_site(q, preferred_site=self.reasoning.ctx.current_website)
                    if res.get("ok"):
                        self.reasoning.ctx.previous_search_query = q
                        if res.get("site"):
                            self.reasoning.ctx.current_website = str(res["site"]).lower()
                        note = f" ({res['note']})" if res.get("note") else ""
                        return AIResponse(
                            text=self.personality.format_tool_quip("site_search", site=res.get("site", "active site"), query=q) + note,
                            used_tools=["browser_control"],
                            online=online,
                        )
                    return AIResponse(text=res.get("error", "Search failed."), used_tools=["browser_control"], online=online, error=res.get("error", ""))

        return None

    def _try_window_intent(
        self,
        low_clean: str,
        status_callback: Callable[[str], None] | None = None,
        online: bool = True,
    ) -> AIResponse | None:
        """Deterministic intent classifier mapping window phrases accurately without ever confusing minimize/maximize with close."""
        # 1. MINIMIZE ("minimize this window", "minimise chrome", "put this window away")
        m_min = re.match(
            r"^(?:minimise|minimize|shrink)\s*(.*)$", low_clean
        ) or re.match(r"^put\s+(.+?)\s+away$", low_clean)
        if m_min:
            target = re.sub(r"\s+(?:is|please|now)$", "", m_min.group(1).strip()).strip()
            if status_callback:
                status_callback("Minimizing window")
            res = self.tools.windows.minimize_window(target)
            if res.get("ok"):
                return AIResponse(
                    text=self.personality.format_tool_quip("minimize_window", window=res.get("window", "window")),
                    used_tools=["minimize_window"],
                    online=online,
                )
            return AIResponse(
                text=res.get("error", "Could not minimize window."),
                used_tools=["minimize_window"],
                online=online,
                error=res.get("error", "Minimize failed"),
            )

        # 2. MAXIMIZE ("maximize this window", "maximise chrome", "make this window full screen")
        m_max = (
            re.match(r"^(?:maximise|maximize|enlarge)\s*(.*)$", low_clean)
            or re.match(r"^make\s+(.+?)\s+(?:full\s*screen|maximized|maximised)$", low_clean)
            or re.match(r"^full\s*screen\s*(.*)$", low_clean)
        )
        if m_max:
            target = re.sub(r"\s+(?:is|please|now)$", "", m_max.group(1).strip()).strip()
            if status_callback:
                status_callback("Maximizing window")
            res = self.tools.windows.maximize_window(target)
            if res.get("ok"):
                return AIResponse(
                    text=self.personality.format_tool_quip("maximize_window", window=res.get("window", "window")),
                    used_tools=["maximize_window"],
                    online=online,
                )
            return AIResponse(
                text=res.get("error", "Could not maximize window."),
                used_tools=["maximize_window"],
                online=online,
                error=res.get("error", "Maximize failed"),
            )

        # 3. RESTORE ("restore chrome", "bring chrome back", "unminimize this window")
        m_res = (
            re.match(r"^(?:restore|unminimise|unminimize)\s*(.*)$", low_clean)
            or re.match(r"^bring\s+(.+?)\s+back$", low_clean)
            or re.match(r"^bring\s+back\s+(.+)$", low_clean)
        )
        if m_res:
            target = re.sub(r"\s+(?:is|please|now)$", "", m_res.group(1).strip()).strip()
            if status_callback:
                status_callback("Restoring window")
            res = self.tools.windows.restore_window(target)
            if res.get("ok"):
                return AIResponse(
                    text=self.personality.format_tool_quip("restore_window", window=res.get("window", "window")),
                    used_tools=["restore_window"],
                    online=online,
                )
            return AIResponse(
                text=res.get("error", "Could not restore window."),
                used_tools=["restore_window"],
                online=online,
                error=res.get("error", "Restore failed"),
            )

        # 4. SWITCH ("switch to my other window", "switch window", "next window", "focus chrome")
        m_sw = (
            re.match(r"^(?:switch(?:\s+to)?|focus|activate)\s*(.*)$", low_clean)
            if ("window" in low_clean or re.match(r"^(?:switch\s+to|focus)\s+\S+", low_clean))
            else None
        )
        if not m_sw and low_clean in ("other window", "next window", "previous window"):
            target = low_clean
            is_sw = True
        elif m_sw:
            target = re.sub(r"^(?:my\s+|the\s+)", "", m_sw.group(1).strip()).strip()
            is_sw = True
        else:
            target = ""
            is_sw = False

        if is_sw:
            if status_callback:
                status_callback("Switching window")
            res = self.tools.windows.switch_window(target or "other window")
            if res.get("ok"):
                return AIResponse(
                    text=self.personality.format_tool_quip("switch_window", window=res.get("window", "window")),
                    used_tools=["switch_window"],
                    online=online,
                )
            return AIResponse(
                text=res.get("error", "Could not switch window."),
                used_tools=["switch_window"],
                online=online,
                error=res.get("error", "Switch failed"),
            )

        # 5. HIDE (ONLY when explicitly asked to hide)
        m_hide = re.match(r"^hide\s+(.+)$", low_clean)
        if m_hide:
            target = m_hide.group(1).strip()
            if status_callback:
                status_callback("Hiding window")
            res = self.tools.windows.hide_window(target)
            if res.get("ok"):
                return AIResponse(
                    text=self.personality.format_tool_quip("hide_window", window=res.get("window", "window")),
                    used_tools=["hide_window"],
                    online=online,
                )
            return AIResponse(
                text=res.get("error", "Could not hide window."),
                used_tools=["hide_window"],
                online=online,
                error=res.get("error", "Hide failed"),
            )

        # 6. EXPLICIT CLOSE WINDOW ("close this window", "close window", "close current window")
        m_cw = re.match(r"^close\s+(?:the\s+|this\s+|current\s+|active\s+)?window(?:\s+please)?$", low_clean)
        if m_cw:
            if status_callback:
                status_callback("Closing active window")
            res = self.tools.windows.close_window("this window")
            if res.get("ok"):
                return AIResponse(
                    text=self.personality.format_tool_quip("close_window", window=res.get("window", "window")),
                    used_tools=["close_window"],
                    online=online,
                )
            return AIResponse(
                text=res.get("error", "Could not close window."),
                used_tools=["close_window"],
                online=online,
                error=res.get("error", "Close window failed"),
            )

        return None

    def _try_fast_local_command(
        self,
        text: str,
        status_callback: Callable[[str], None] | None = None,
        online: bool = True,
    ) -> AIResponse | None:
        """Execute crisp unambiguous local Windows actions instantly without waiting on cloud LLM."""
        low = text.lower().strip()
        low_clean = re.sub(r"^(?:hey\s+rocket[,\s]*|rocket[,\s]*)", "", low).strip().rstrip(".!?")
        if not low_clean or len(low_clean.split()) > 18:
            return None

        # 0. Dedicated Browser, Scrolling, Link & Active-Site Search Intents (includes compound "open X and search for Y")
        brw_resp = self._try_browser_intent(low_clean, status_callback=status_callback, online=online)
        if brw_resp is not None:
            return brw_resp

        # Multi-step sentences still go to the full AI brain
        if any(sep in low_clean for sep in (" and ", " then ", " because ", " why ", " how ")):
            return None

        # 0b. Dedicated Window Control Intents (Minimize/Maximize/Restore/Switch/Hide/Close Window)
        win_resp = self._try_window_intent(low_clean, status_callback=status_callback, online=online)
        if win_resp is not None:
            return win_resp

        # 0c. Deterministic Mathematical Brain (SymPy + NumPy verified step-by-step solver)
        if is_math_question(text) and not any(k in low_clean for k in ("screen", "image", "photo", "picture")):
            if status_callback:
                status_callback("Solving & verifying math...")
            m_sol = self.tools.math_brain.solve(text)
            if m_sol.ok and m_sol.verified:
                return AIResponse(
                    text=m_sol.format_response(detail="auto"),
                    used_tools=["math_brain"],
                    online=online,
                )

        # Deterministic Science Brain fast-path (Physics & Chemistry with SI units)
        if any(k in low_clean for k in ("kinetic energy", "molar mass", "molecular weight", "ohm", "newton", "force", "ph of")):
            sci = self.tools.science_brain.solve(text)
            if sci.get("ok"):
                steps_txt = "\n".join(f"- {s}" for s in sci.get("steps", []))
                return AIResponse(
                    text=f"**Formula:** {sci['formula']}\n{steps_txt}\n\n**Final Answer:** {sci['answer']}",
                    used_tools=["science_brain"],
                    online=online,
                )

        # Quick natural status & personality banter (instant zero-latency)
        mood = self.personality.detect_user_mood(low_clean)
        if mood == "gratitude":
            return AIResponse(
                text=self.personality.format_conversational_reply("gratitude", low_clean),
                online=online,
            )
        if mood == "roast_request":
            return AIResponse(
                text=self.personality.format_conversational_reply("roast_request", low_clean),
                online=online,
            )
        if low_clean in ("how are you", "how are you doing", "how's it going"):
            return AIResponse(
                text=self.personality.format_conversational_reply("how_are_you", low_clean),
                online=online,
            )
        if low_clean in ("i'm bored", "im bored", "i am bored"):
            return AIResponse(
                text=self.personality.format_conversational_reply("bored", low_clean),
                online=online,
            )

        if low_clean in ("open youtube", "youtube"):
            res = self.tools.apps.open_website("https://www.youtube.com")
            if res.get("ok"):
                self.reasoning.ctx.current_website = "youtube"
                self.reasoning.ctx.current_app = "Google Chrome"
                return AIResponse(
                    text=(
                        self.personality.format_tool_quip("open_website", url=res["url"])
                        if self.personality.roast_mode
                        else "YouTube coming right up. Try not to waste three hours."
                    ),
                    used_tools=["open_website"],
                    online=online,
                )

        # 1. Open app / folder / file / website / Windows Settings
        m_open = re.match(r"^(?:open|launch|start|show(?:\s+me)?)\s+(.+)$", low_clean)
        if m_open:
            target = m_open.group(1).strip()
            # Map friendly singular typos like "download folder" -> "downloads"
            norm_alias = re.sub(r"^(?:the|my|a|an)\s+", "", target.lower()).strip()
            if norm_alias in ("download", "download folder", "downloads folder", "my downloads"):
                target = "downloads"
            elif norm_alias in ("document", "document folder", "documents folder"):
                target = "documents"
            elif norm_alias in ("picture", "picture folder", "pictures folder", "photos folder", "photos"):
                target = "pictures"
            elif norm_alias in ("files", "my files", "file explorer"):
                target = "home"

            if "settings" in target and not self._looks_like_folder_or_path(target):
                if status_callback:
                    status_callback("Opening Windows Settings")
                res = self.tools.system.open_windows_settings(target.replace("settings", "").strip() or "main")
                if res.get("ok"):
                    return AIResponse(
                        text=f"Windows Settings ({res['page']}) popped right open. Try not to break anything crucial.",
                        used_tools=["open_windows_settings"],
                        online=online,
                    )

            if self._looks_like_folder_or_path(target):
                if status_callback:
                    status_callback(f"Opening {target}")
                res = self.reasoning.open_folder_with_recovery(target)
                if res.get("ok"):
                    q_cat = "open_folder" if res.get("kind") == "folder" else "open_file"
                    rec_note = "Had a little malfunction there. Fixed it— " if res.get("recovered") else ""
                    return AIResponse(
                        text=rec_note + self.personality.format_tool_quip(q_cat, name=res["name"]),
                        used_tools=["open_path"],
                        online=online,
                    )
                return AIResponse(
                    text=res.get("error", f"Could not open '{target}'."),
                    used_tools=["open_path"],
                    online=online,
                    error=res.get("error", ""),
                )

            if self._is_likely_website(target):
                if status_callback:
                    status_callback(f"Opening {target}")
                res = self.tools.apps.open_website(target)
                if res.get("ok"):
                    return AIResponse(
                        text=self.personality.format_tool_quip("open_website", url=res["url"]),
                        used_tools=["open_website"],
                        online=online,
                    )

            if status_callback:
                status_callback(f"Launching {target}")
            res = self.reasoning.open_app_with_recovery(target)
            if res.get("ok"):
                if str(res.get("target", "")).startswith("http"):
                    for s in ("youtube", "google", "amazon", "wikipedia", "gmail", "github"):
                        if s in str(res.get("target", "")).lower():
                            self.reasoning.ctx.current_website = s
                            break
                return AIResponse(
                    text=self.personality.format_tool_quip("open_app", app=res["app"].title()),
                    used_tools=["open_app"],
                    online=online,
                )

            # Fallback to folder/file open if user meant an allowed folder/file (e.g. "open Gaming" or "open report.pdf")
            f_res = self.tools.files.open_path(target)
            if f_res.get("ok"):
                q_cat = "open_folder" if f_res.get("kind") == "folder" else "open_file"
                return AIResponse(
                    text=self.personality.format_tool_quip(q_cat, name=f_res["name"]),
                    used_tools=["open_path"],
                    online=online,
                )
            # If unknown alias locally, let cloud AI / app finder search smartly when online
            if online:
                return None

        # 2. Close app
        m_close = re.match(r"^(?:close|quit|kill|exit)\s+(.+)$", low_clean)
        if m_close:
            target = m_close.group(1).strip()
            if status_callback:
                status_callback(f"Closing {target}")
            res = self.tools.apps.close_app(target)
            if res.get("ok"):
                return AIResponse(
                    text=self.personality.format_tool_quip(
                        "close_app", app=target, count=str(res["closed_count"])
                    ),
                    used_tools=["close_app"],
                    online=online,
                )

        # 3. Instant Volume controls
        if low_clean in ("mute", "mute volume", "mute audio", "unmute", "unmute volume", "unmute audio"):
            act = "unmute" if "unmute" in low_clean else "mute"
            res = self.tools.system.control_volume(act)
            if res.get("ok"):
                return AIResponse(
                    text=self.personality.format_tool_quip("volume", detail=f"{act}d"),
                    used_tools=["control_volume"],
                    online=online,
                )
        if low_clean in ("volume up", "turn volume up", "louder", "increase volume"):
            res = self.tools.system.control_volume("up", 10)
            if res.get("ok"):
                return AIResponse(
                    text=self.personality.format_tool_quip("volume", detail=f"cranked to {res.get('volume_percent', '')}%"),
                    used_tools=["control_volume"],
                    online=online,
                )
        if low_clean in ("volume down", "turn volume down", "quieter", "lower volume", "decrease volume"):
            res = self.tools.system.control_volume("down", 10)
            if res.get("ok"):
                return AIResponse(
                    text=self.personality.format_tool_quip("volume", detail=f"dropped to {res.get('volume_percent', '')}%"),
                    used_tools=["control_volume"],
                    online=online,
                )
        m_vol = re.match(r"^(?:set\s+)?volume\s+(?:to\s+)?(\d{1,3})%?$", low_clean)
        if m_vol:
            lvl = int(m_vol.group(1))
            res = self.tools.system.control_volume("set", lvl)
            if res.get("ok"):
                return AIResponse(
                    text=self.personality.format_tool_quip("volume", detail=f"locked at {res.get('volume_percent', lvl)}%"),
                    used_tools=["control_volume"],
                    online=online,
                )

        # 4. Instant Media Playback controls
        media_map = {
            "play": "play_pause",
            "pause": "play_pause",
            "play music": "play_pause",
            "pause music": "play_pause",
            "resume music": "play_pause",
            "next": "next",
            "next song": "next",
            "next track": "next",
            "skip": "next",
            "previous": "previous",
            "previous song": "previous",
            "previous track": "previous",
        }
        if low_clean in media_map:
            act = media_map[low_clean]
            res = self.tools.system.control_media(act)
            if res.get("ok"):
                return AIResponse(
                    text=self.personality.format_tool_quip("media", action=act.replace("_", "/")),
                    used_tools=["control_media"],
                    online=online,
                )

        # 5. Instant Time / Date check
        if low_clean in ("what time is it", "what's the time", "whats the time", "time", "current time"):
            from datetime import datetime

            now = datetime.now().strftime("%I:%M %p").lstrip("0")
            return AIResponse(
                text=f"It's {now}. Time keeps flying and you're still asking a raccoon to read a clock.",
                online=online,
            )
        if low_clean in ("what day is it", "what's the date", "whats the date", "today's date", "date"):
            from datetime import datetime

            today = datetime.now().strftime("%A, %B %d, %Y")
            return AIResponse(
                text=f"It's {today}. Mark your calendar before you forget again.",
                online=online,
            )

        # 6. Direct Google Search ("search the internet for ...", "search for ...", "google <query>")
        if self.is_search_explicitly_requested(low_clean):
            m_search = re.match(
                r"^(?:search(?:\s+the\s+web|\s+the\s+internet|\s+online|\s+on\s+google|\s+google)?\s+(?:for\s+)?|look\s+up\s+|google\s+(?:for\s+)?)(.+)$",
                low_clean,
            )
            if m_search:
                q = re.sub(r"\s+on\s+google$", "", m_search.group(1).strip()).strip(" .!?")
                if q:
                    if status_callback:
                        status_callback(f"Searching Google for {q}")
                    res = self.tools.web.search(q, open_in_browser=True)
                    if res.get("ok"):
                        return AIResponse(
                            text=f"Searching Google for `{q}`. Try not to fall down a Wikipedia rabbit hole.",
                            used_tools=["web_search"],
                            online=online,
                        )

        # 7. Plain screenshot capture (vision "look at my screen" still goes to cloud vision AI)
        if low_clean in ("take a screenshot", "take screenshot", "screenshot", "capture screen"):
            res = self.tools.screenshot.capture()
            if res.get("ok"):
                return AIResponse(
                    text=self.personality.format_tool_quip("screenshot") + f" Saved to `{res['path']}`.",
                    used_tools=["capture_screenshot"],
                    online=online,
                    screenshot_path=res["path"],
                )
            return AIResponse(text=res.get("error", "Screenshot cancelled."), used_tools=["capture_screenshot"], online=online)

        return None

    # --- Offline / Local Reflex Fallback ------------------------------------------

    def _local_fallback(self, text: str, reason: str) -> AIResponse:
        """Handle core Windows, app, and file commands locally even when cloud AI is offline."""
        low = text.lower().strip()
        # Strip optional wake prefix
        low_clean = re.sub(r"^(hey\s+rocket[,\s]*|rocket[,\s]*)", "", low).strip().rstrip(".!?")

        # 0. Dedicated Browser Tab & Navigation Intents
        brw_resp = self._try_browser_intent(low_clean, status_callback=None, online=False)
        if brw_resp is not None:
            return brw_resp

        # 0b. Dedicated Window Control Intents
        win_resp = self._try_window_intent(low_clean, status_callback=None, online=False)
        if win_resp is not None:
            return win_resp

        # 1. Open app / folder / file / website
        m_open = re.match(r"^(?:open|launch|start|show(?:\s+me)?)\s+(.+)$", low_clean)
        if m_open:
            target = m_open.group(1).strip(" .!?")
            if "settings" in target and not self._looks_like_folder_or_path(target):
                res = self.tools.system.open_windows_settings(target.replace("settings", "").strip() or "main")
                if res.get("ok"):
                    return AIResponse(text=f"Windows Settings ({res['page']}) coming up.", used_tools=["open_windows_settings"], online=False)
            if self._looks_like_folder_or_path(target):
                res = self.tools.files.open_path(target)
                if res.get("ok"):
                    q_cat = "open_folder" if res.get("kind") == "folder" else "open_file"
                    return AIResponse(text=self.personality.format_tool_quip(q_cat, name=res["name"]), used_tools=["open_path"], online=False)
                return AIResponse(text=res.get("error", f"Could not open '{target}'."), used_tools=["open_path"], online=False, error=res.get("error", ""))
            if self._is_likely_website(target):
                res = self.tools.apps.open_website(target)
                if res.get("ok"):
                    return AIResponse(text=f"Opening `{res['url']}` in your browser.", used_tools=["open_website"], online=False)
            res = self.tools.apps.open_app(target)
            if res.get("ok"):
                return AIResponse(
                    text=f"{res['app'].title()} coming right up. Try not to open 47 tabs this time.",
                    used_tools=["open_app"],
                    online=False,
                )
            f_res = self.tools.files.open_path(target)
            if f_res.get("ok"):
                q_cat = "open_folder" if f_res.get("kind") == "folder" else "open_file"
                return AIResponse(text=self.personality.format_tool_quip(q_cat, name=f_res["name"]), used_tools=["open_path"], online=False)
            return AIResponse(
                text=f"Couldn't launch `{target}` locally: {res.get('error', 'not found')}",
                used_tools=["open_app"],
                online=False,
                error=res.get("error", ""),
            )

        # 2. Close app
        m_close = re.match(r"^(?:close|quit|kill|exit)\s+(.+)$", low_clean)
        if m_close:
            target = m_close.group(1).strip(" .!?")
            res = self.tools.apps.close_app(target)
            if res.get("ok"):
                return AIResponse(
                    text=f"Shut down {res['closed_count']} process(es) for `{target}`. Clean sweep.",
                    used_tools=["close_app"],
                    online=False,
                )
            return AIResponse(text=res.get("error", "Could not close that app."), used_tools=["close_app"], online=False)

        # 3. Storage / Disk space
        if any(k in low_clean for k in ("storage", "disk space", "free space", "hard drive")):
            res = self.tools.system.get_disk_space()
            lines = [
                f"- {d['drive']} {d['free_gb']} GB free of {d['total_gb']} GB ({d['used_percent']}% used)"
                for d in res.get("drives", [])
            ]
            return AIResponse(
                text="Storage readout:\n" + ("\n".join(lines) or "No drives found."),
                used_tools=["get_disk_space"],
                online=False,
            )

        # 4. CPU / RAM
        if any(k in low_clean for k in ("cpu", "ram", "memory usage", "performance", "system info")):
            res = self.tools.system.get_resource_usage()
            return AIResponse(
                text=(
                    f"CPU is at {res['cpu_percent']}%, RAM at {res['ram_percent']}% "
                    f"({res['ram_used_gb']} / {res['ram_total_gb']} GB)."
                ),
                used_tools=["get_resource_usage"],
                online=False,
            )

        # 5. Battery
        if "battery" in low_clean:
            res = self.tools.system.get_battery_status()
            if not res.get("has_battery"):
                return AIResponse(text=res.get("message", "No battery detected."), used_tools=["get_battery_status"], online=False)
            state = "plugged in" if res["power_plugged"] else res["time_remaining"]
            return AIResponse(
                text=f"Battery is at {res['percent']}% ({state}).",
                used_tools=["get_battery_status"],
                online=False,
            )

        # 6. Live Vision Local Context (when Rocket Vision is active offline)
        if self.vision_service and self.vision_service.is_active and any(
            k in low_clean
            for k in (
                "screen",
                "see",
                "visible",
                "what is on",
                "what's on",
                "error",
                "button",
                "folder",
                "window",
                "read",
                "this",
            )
        ):
            live_ctx = self.vision_service.get_live_visual_context(fresh=True, run_ocr=True)
            if live_ctx.get("ok") and live_ctx.get("snapshot") is not None:
                snap = live_ctx["snapshot"]
                app_lbl = snap.active_title or snap.active_app or "Desktop"
                ocr_snip = (snap.ocr_text or "").strip()[:360]
                elems = [e.name for e in snap.elements[:8] if e.name]
                parts = [f"I can see `{app_lbl}` ({snap.active_app or 'active window'}) right now."]
                if elems:
                    parts.append(f"Visible controls: {', '.join(elems)}.")
                if ocr_snip:
                    parts.append(f"Screen text: {ocr_snip}")
                parts.append(f"(Cloud visual AI is offline: {reason}.)")
                return AIResponse(
                    text=" ".join(parts),
                    used_tools=["rocket_vision", "inspect_screen_now"],
                    online=False,
                )

        # 6b. Screenshot
        if "screenshot" in low_clean or "capture screen" in low_clean or "look at my screen" in low_clean:
            res = self.tools.screenshot.capture()
            if res.get("ok"):
                return AIResponse(
                    text=f"Screenshot saved to `{res['path']}` ({res['width']}x{res['height']}). Cloud vision is offline ({reason}), so I saved it locally for you.",
                    used_tools=["capture_screenshot"],
                    online=False,
                    screenshot_path=res["path"],
                )
            return AIResponse(text=res.get("error", "Screenshot failed."), used_tools=["capture_screenshot"], online=False)

        # 7. Volume
        if "mute" in low_clean:
            act = "unmute" if "unmute" in low_clean else "mute"
            self.tools.system.control_volume(act)
            return AIResponse(text=f"Audio {act}d.", used_tools=["control_volume"], online=False)
        m_vol = re.search(r"volume\s+(?:to\s+)?(\d{1,3})", low_clean)
        if m_vol:
            lvl = int(m_vol.group(1))
            res = self.tools.system.control_volume("set", lvl)
            return AIResponse(text=f"Volume set to {res.get('volume_percent', lvl)}%.", used_tools=["control_volume"], online=False)

        # 8. Desktop / Downloads list
        for folder in ("desktop", "downloads", "documents", "pictures"):
            if f"files on my {folder}" in low_clean or f"list {folder}" in low_clean or f"what's in {folder}" in low_clean:
                res = self.tools.files.list_directory(folder)
                if res.get("ok"):
                    preview = "\n".join(f"- {i['name']} ({i['size_human']})" for i in res["items"][:15])
                    return AIResponse(
                        text=f"Found {res['total_items']} item(s) in {folder.title()}:\n{preview}",
                        used_tools=["list_directory"],
                        online=False,
                    )

        # 9. Create folder
        m_mkdir = re.match(r"create\s+(?:a\s+)?folder\s+(?:called|named)\s+(.+)$", low_clean)
        if m_mkdir:
            folder_name = m_mkdir.group(1).strip(" .!?\"'")
            res = self.tools.files.create_folder(f"Desktop/{folder_name}")
            if res.get("ok"):
                return AIResponse(text=f"Created folder `{res['path']}`.", used_tools=["create_folder"], online=False)
            return AIResponse(text=res.get("error", "Could not create folder."), used_tools=["create_folder"], online=False)

        # 10. Web search (only when explicitly requested)
        if self.is_search_explicitly_requested(low_clean):
            m_search = re.match(r"(?:search(?:\s+the\s+web|\s+the\s+internet|\s+online)?\s+for|look\s+up|google)\s+(.+)$", low_clean)
            if m_search:
                q = m_search.group(1).strip()
                res = self.tools.web.search(q, open_in_browser=True)
                return AIResponse(text=f"Opened web search for `{q}` in your browser.", used_tools=["web_search"], online=False)

        # 10b. Offline Universal Writing draft template
        if detect_writing_request(text) is not None:
            w_title, w_draft = generate_offline_writing_draft(text)
            return AIResponse(
                text=w_draft,
                used_tools=["universal_writer"],
                online=False,
                writing_content=w_draft,
                writing_title=w_title,
                writing_prompt=text,
            )

        # 10c. Offline Mathematical Brain
        if is_math_question(text):
            m_sol = self.tools.math_brain.solve(text)
            if m_sol.ok:
                return AIResponse(
                    text=m_sol.format_response(detail="auto"),
                    used_tools=["math_brain"],
                    online=False,
                )

        # 11. Casual greetings
        if any(g in low_clean for g in ("good morning", "hello", "hi", "hey")):
            return AIResponse(
                text=(
                    "Morning, boss. Cloud AI is currently offline "
                    f"({reason}), so I'm running on local reflexes—ask me to open apps, check storage/CPU, or manage files."
                ),
                online=False,
                error=reason,
            )

        return AIResponse(
            text=(
                f"My cloud AI brain is currently unavailable ({reason}).\n"
                "Configure your API key in **Settings** for full conversation & reasoning. "
                "Meanwhile, local commands like `open Chrome`, `how much free storage`, `CPU usage`, `take a screenshot`, and `list Desktop` still work!"
            ),
            online=False,
            error=reason,
        )
