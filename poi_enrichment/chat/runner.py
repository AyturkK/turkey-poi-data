"""OpenAI-compatible chat completion and tool-call loop."""

import json
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from openai import OpenAI

from poi_enrichment.chat.models import ChatSession, ToolResult
from poi_enrichment.chat.store import ChatStore

EventHandler = Callable[[str], None]
ToolHandler = Callable[[str, dict[str, Any]], ToolResult]


class ChatRunner:
    def __init__(
        self,
        client: OpenAI,
        store: ChatStore,
        tools: Sequence[Mapping[str, Any]],
        tool_handler: ToolHandler,
        max_turns: int = 8,
    ):
        self.client = client
        self.store = store
        self.tools = list(tools)
        self.tool_handler = tool_handler
        self.max_turns = max_turns

    def send_message(
        self,
        session: ChatSession,
        content: str,
        on_event: EventHandler = print,
    ) -> Any:
        session.messages.append({"role": "user", "content": content})
        session.status = "active"
        self.store.save(session)
        return self.run(session, on_event=on_event)

    def run(
        self,
        session: ChatSession,
        on_event: EventHandler = print,
    ) -> Any:
        if session.status == "completed":
            return session.final_output

        session.status = "active"
        self.store.save(session)
        try:
            for _ in range(self.max_turns):
                request: dict[str, Any] = {
                    "model": session.model,
                    "messages": session.messages,
                    "temperature": 0.1,
                    "max_tokens": 4096,
                }
                if self.tools:
                    request.update({
                        "tools": self.tools,
                        "tool_choice": "auto",
                        "parallel_tool_calls": False,
                    })
                response = self.client.chat.completions.create(**request)
                message = response.choices[0].message
                self._append_assistant_message(session, message)
                self.store.save(session)

                if message.content:
                    on_event(f"Assistant: {message.content}")
                if not message.tool_calls:
                    if message.content:
                        session.status = "completed"
                        session.final_output = message.content
                        self.store.save(session)
                        return message.content
                    raise ValueError("The model returned neither a message nor a tool call.")

                for tool_call in message.tool_calls:
                    name = tool_call.function.name
                    arguments = json.loads(tool_call.function.arguments or "{}")
                    on_event(f"Tool call: {name}({json.dumps(arguments, ensure_ascii=False)})")
                    result = self.tool_handler(name, arguments)
                    self._append_tool_message(session, tool_call.id, result.content)
                    self.store.save(session)
                    on_event(f"Tool result: {json.dumps(result.content, ensure_ascii=False)}")
                    if result.is_final:
                        session.status = "completed"
                        session.final_output = result.content
                        self.store.save(session)
                        return result.content
            raise RuntimeError(f"Chat exceeded the {self.max_turns}-turn limit.")
        except Exception:
            session.status = "failed"
            self.store.save(session)
            raise

    @staticmethod
    def _append_assistant_message(session: ChatSession, message: Any) -> None:
        stored_message: dict[str, Any] = {"role": "assistant"}
        if message.content is not None:
            stored_message["content"] = message.content
        if message.tool_calls:
            stored_message["tool_calls"] = [
                call.model_dump(exclude_none=True) for call in message.tool_calls
            ]
        session.messages.append(stored_message)

    @staticmethod
    def _append_tool_message(session: ChatSession, call_id: str, content: Any) -> None:
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False)
        session.messages.append({
            "role": "tool",
            "tool_call_id": call_id,
            "content": content,
        })
