"""Conversation session and history window manager."""

from __future__ import annotations

from typing import Any

from core.memory import MemoryStore


class ConversationManager:
    """Tracks the active conversation and formats context for LLM calls."""

    def __init__(self, memory: MemoryStore, max_history: int = 24) -> None:
        self.memory = memory
        self.max_history = max_history
        self.active_conversation_id: int = self._ensure_active_conversation()

    def _ensure_active_conversation(self) -> int:
        existing = self.memory.list_conversations(limit=1)
        if existing:
            return int(existing[0]["id"])
        return self.memory.create_conversation("Rocket Session")

    def start_new_conversation(self, title: str = "New Session") -> int:
        self.active_conversation_id = self.memory.create_conversation(title)
        return self.active_conversation_id

    def switch_conversation(self, conversation_id: int) -> None:
        self.active_conversation_id = conversation_id

    def list_conversations(self) -> list[dict[str, Any]]:
        return self.memory.list_conversations()

    def delete_conversation(self, conversation_id: int) -> int:
        self.memory.delete_conversation(conversation_id)
        if self.active_conversation_id == conversation_id:
            self.active_conversation_id = self._ensure_active_conversation()
        return self.active_conversation_id

    def clear_all(self) -> int:
        self.memory.clear_all_conversations()
        self.active_conversation_id = self.memory.create_conversation("Fresh Start")
        return self.active_conversation_id

    def append_user_message(self, content: str) -> None:
        msgs = self.memory.get_messages(self.active_conversation_id, limit=2)
        if not msgs:
            # Auto-title from first user message
            clean_title = " ".join(content.strip().split())[:48]
            if clean_title:
                self.memory.rename_conversation(self.active_conversation_id, clean_title)
        self.memory.add_message(self.active_conversation_id, "user", content)

    def append_assistant_message(self, content: str) -> None:
        self.memory.add_message(self.active_conversation_id, "assistant", content)

    def get_display_messages(self) -> list[dict[str, Any]]:
        return self.memory.get_messages(self.active_conversation_id, limit=200)

    def get_llm_history(self) -> list[dict[str, str]]:
        """Return recent user/assistant turns formatted for OpenAI chat completions."""
        rows = self.memory.get_messages(self.active_conversation_id, limit=200)
        filtered = [
            {"role": r["role"], "content": r["content"]}
            for r in rows
            if r["role"] in ("user", "assistant") and r["content"].strip()
        ]
        return filtered[-self.max_history :]
