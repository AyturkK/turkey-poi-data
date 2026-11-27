"""SQLite persistence for reusable chat sessions."""

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from poi_enrichment.chat.models import ChatMessage, ChatSession


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ChatStore:
    def __init__(self, database_path: Path):
        self.database_path = database_path
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS chats (
                    chat_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    messages_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    final_output_json TEXT
                )"""
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
        finally:
            connection.close()

    def create(
        self,
        messages: list[ChatMessage],
        model: str,
        title: str = "New chat",
        provider: str = "openai_compatible",
        metadata: dict[str, object] | None = None,
    ) -> ChatSession:
        timestamp = utc_now()
        session = ChatSession(
            chat_id=uuid.uuid4().hex,
            title=title,
            provider=provider,
            model=model,
            messages=messages,
            status="active",
            created_at=timestamp,
            updated_at=timestamp,
            metadata=metadata or {},
        )
        self.save(session)
        return session

    def get(self, chat_id: str) -> ChatSession:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM chats WHERE chat_id = ?", (chat_id,)
            ).fetchone()
        if row is None:
            raise KeyError(f"Chat session not found: {chat_id}")
        return ChatSession(
            chat_id=row["chat_id"],
            title=row["title"],
            provider=row["provider"],
            model=row["model"],
            messages=json.loads(row["messages_json"]),
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            metadata=json.loads(row["metadata_json"]),
            final_output=json.loads(row["final_output_json"])
            if row["final_output_json"] is not None else None,
        )

    def save(self, session: ChatSession) -> None:
        session.updated_at = utc_now()
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO chats (
                    chat_id, title, provider, model, messages_json, status,
                    created_at, updated_at, metadata_json, final_output_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    title = excluded.title,
                    messages_json = excluded.messages_json,
                    status = excluded.status,
                    updated_at = excluded.updated_at,
                    metadata_json = excluded.metadata_json,
                    final_output_json = excluded.final_output_json""",
                (
                    session.chat_id,
                    session.title,
                    session.provider,
                    session.model,
                    json.dumps(session.messages, ensure_ascii=False),
                    session.status,
                    session.created_at,
                    session.updated_at,
                    json.dumps(session.metadata, ensure_ascii=False),
                    json.dumps(session.final_output, ensure_ascii=False)
                    if session.final_output is not None else None,
                ),
            )

    def list_recent(self, limit: int = 20) -> list[dict[str, str]]:
        with self._connect() as connection:
            rows = connection.execute(
                """SELECT chat_id, title, provider, model, status, updated_at
                   FROM chats ORDER BY updated_at DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]
