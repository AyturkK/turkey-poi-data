"""Domain-neutral chat data structures."""

from dataclasses import dataclass, field
from typing import Any

ChatMessage = dict[str, Any]


@dataclass
class ChatSession:
    chat_id: str
    title: str
    provider: str
    model: str
    messages: list[ChatMessage]
    status: str
    created_at: str
    updated_at: str
    metadata: dict[str, Any] = field(default_factory=dict)
    final_output: Any = None


@dataclass
class ToolResult:
    content: Any
    is_final: bool = False
