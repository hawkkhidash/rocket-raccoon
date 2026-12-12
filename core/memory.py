"""SQLite persistent memory, conversation sessions, app aliases, and audit log."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


_SENSITIVE_KEY_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{12,}"),
    re.compile(r"gsk_[A-Za-z0-9_\-]{12,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"AQ\.[A-Za-z0-9_\-]{16,}"),
    re.compile(r"(password|passwd|api_key|secret_key|token)\s*[:=]\s*\S+", re.IGNORECASE),
]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sanitize_for_memory(text: str) -> str:
    """Strip obvious secrets/tokens before saving text into SQLite memory."""
    cleaned = text
    for pat in _SENSITIVE_KEY_PATTERNS:
        cleaned = pat.sub("[REDACTED_SENSITIVE]", cleaned)
    return cleaned


class MemoryStore:
    """Thread-safe SQLite store for memories, conversations, app aliases, and action logs."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(
                """
                PRAGMA journal_mode=WAL;

                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    tool_name TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL DEFAULT 'general',
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(category, key)
                );

                CREATE TABLE IF NOT EXISTS app_aliases (
                    alias TEXT PRIMARY KEY,
                    target TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS action_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    action TEXT NOT NULL,
                    target TEXT DEFAULT '',
                    status TEXT NOT NULL,
                    details TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS command_corrections (
                    heard_phrase TEXT PRIMARY KEY,
                    corrected_phrase TEXT NOT NULL,
                    kind TEXT NOT NULL DEFAULT 'phrase',
                    hit_count INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL
                );
                """
            )

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # --- Conversations & Messages -------------------------------------------------

    def create_conversation(self, title: str = "New Session") -> int:
        now = _utc_now()
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO conversations (title, created_at, updated_at) VALUES (?, ?, ?)",
                (title[:100], now, now),
            )
            return int(cur.lastrowid)

    def list_conversations(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT c.id, c.title, c.created_at, c.updated_at,
                       COUNT(m.id) AS message_count
                FROM conversations c
                LEFT JOIN messages m ON m.conversation_id = c.id
                GROUP BY c.id
                ORDER BY c.updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def rename_conversation(self, conversation_id: int, title: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                (title[:100], _utc_now(), conversation_id),
            )

    def delete_conversation(self, conversation_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
            self._conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))

    def clear_all_conversations(self) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM messages")
            self._conn.execute("DELETE FROM conversations")

    def add_message(
        self,
        conversation_id: int,
        role: str,
        content: str,
        tool_name: str = "",
    ) -> int:
        now = _utc_now()
        safe_content = sanitize_for_memory(content)
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO messages (conversation_id, role, content, tool_name, created_at) VALUES (?, ?, ?, ?, ?)",
                (conversation_id, role, safe_content, tool_name, now),
            )
            self._conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
            return int(cur.lastrowid)

    def get_messages(self, conversation_id: int, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, conversation_id, role, content, tool_name, created_at
                FROM messages
                WHERE conversation_id = ?
                ORDER BY id ASC
                LIMIT ?
                """,
                (conversation_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    # --- Persistent Memories ------------------------------------------------------

    def upsert_memory(self, key: str, value: str, category: str = "general") -> int:
        now = _utc_now()
        safe_key = sanitize_for_memory(key.strip())[:120]
        safe_val = sanitize_for_memory(value.strip())[:1000]
        safe_cat = category.strip()[:50] or "general"
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO memories (category, key, value, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(category, key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at
                """,
                (safe_cat, safe_key, safe_val, now, now),
            )
            row = self._conn.execute(
                "SELECT id FROM memories WHERE category = ? AND key = ?",
                (safe_cat, safe_key),
            ).fetchone()
            return int(row["id"])

    def list_memories(self, category: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if category:
                rows = self._conn.execute(
                    "SELECT * FROM memories WHERE category = ? ORDER BY updated_at DESC",
                    (category,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM memories ORDER BY category ASC, updated_at DESC"
                ).fetchall()
            return [dict(r) for r in rows]

    def update_memory(self, memory_id: int, key: str, value: str, category: str = "general") -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE memories SET category = ?, key = ?, value = ?, updated_at = ? WHERE id = ?",
                (
                    category.strip()[:50] or "general",
                    sanitize_for_memory(key.strip())[:120],
                    sanitize_for_memory(value.strip())[:1000],
                    _utc_now(),
                    memory_id,
                ),
            )

    def delete_memory(self, memory_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))

    def format_memories_for_prompt(self, limit: int = 25) -> str:
        items = self.list_memories()[:limit]
        if not items:
            return ""
        lines = [f"- [{m['category']}] {m['key']}: {m['value']}" for m in items]
        return "\n".join(lines)

    # --- App Aliases --------------------------------------------------------------

    def set_app_alias(self, alias: str, target: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO app_aliases (alias, target, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(alias) DO UPDATE SET target = excluded.target, updated_at = excluded.updated_at
                """,
                (alias.lower().strip(), target.strip(), _utc_now()),
            )

    def get_app_alias(self, alias: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT target FROM app_aliases WHERE alias = ?",
                (alias.lower().strip(),),
            ).fetchone()
            return str(row["target"]) if row else None

    def list_app_aliases(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM app_aliases ORDER BY alias ASC").fetchall()
            return [dict(r) for r in rows]

    # --- Action Audit Log ---------------------------------------------------------

    def log_action(self, action: str, target: str, status: str, details: Any = "") -> None:
        detail_str = details if isinstance(details, str) else json.dumps(details, ensure_ascii=False)
        detail_str = sanitize_for_memory(detail_str)[:2000]
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO action_logs (action, target, status, details, created_at) VALUES (?, ?, ?, ?, ?)",
                (action[:100], target[:500], status[:40], detail_str, _utc_now()),
            )

    def list_action_logs(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM action_logs ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    # --- Adaptive Voice/Command Corrections ---------------------------------------

    def save_correction(self, heard_phrase: str, corrected_phrase: str, kind: str = "phrase") -> None:
        heard = sanitize_for_memory(" ".join((heard_phrase or "").lower().split()))[:160]
        corr = sanitize_for_memory(" ".join((corrected_phrase or "").strip().split()))[:200]
        if not heard or not corr or heard == corr.lower() or "[REDACTED_SENSITIVE]" in heard or "[REDACTED_SENSITIVE]" in corr:
            return
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO command_corrections (heard_phrase, corrected_phrase, kind, hit_count, updated_at)
                VALUES (?, ?, ?, 1, ?)
                ON CONFLICT(heard_phrase) DO UPDATE SET
                    corrected_phrase = excluded.corrected_phrase,
                    kind = excluded.kind,
                    hit_count = command_corrections.hit_count + 1,
                    updated_at = excluded.updated_at
                """,
                (heard, corr, kind[:30] or "phrase", _utc_now()),
            )

    def get_correction(self, heard_phrase: str) -> str | None:
        heard = " ".join((heard_phrase or "").lower().split())
        if not heard:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT corrected_phrase FROM command_corrections WHERE heard_phrase = ?",
                (heard,),
            ).fetchone()
            return str(row["corrected_phrase"]) if row else None

    def list_corrections(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM command_corrections ORDER BY hit_count DESC, updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def delete_correction(self, heard_phrase: str) -> None:
        heard = " ".join((heard_phrase or "").lower().split())
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM command_corrections WHERE heard_phrase = ?", (heard,))
