# TODO: Currently using (default) '' += tool_call.id stuff.
# But should we make it more robust for possible misbehaving implementations
# where they can send multiple tool calls with the same id?

#TODO: Chat ortasında tool_definitions değiştirilebilir mi?
# Mesela önceden çağırılan tool mesajlarda gözükürse, sonra başka mesaj atmadan önce user
# tool_definitions değiştirirse, o request'te model o tool definition'a sahip olmayabilir.

# TODO: Chat ortasında system_prompt değiştirilebilir mi?

import json
from typing import Any, Callable
from annotated_types import dataclass

import openai
from openai.types.chat import ChatCompletion, ChatCompletionMessage


@dataclass
class ModelResponse:
    reasoning_content: str | None = None
    content: str | None = None
    tool_calls: dict[str, Any] | None = None
    finish_reason: str | None = None


class Chat:
    client = openai.Client
    system_prompt: str
    messages: list[dict[str, object]]
    model_id: str
    tool_definitions: Any

    on_new_reasoning_content: Callable[[str]] | None
    on_new_content: Callable[[str]] | None

    def __init__(self, client: openai.Client):
        self.client = client

    def send_prompt(self, prompt_text: str) -> ModelResponse:
        self.messages.append(
            {
                "role": "user",
                "content": prompt_text,
            }
        )

        return self._turn()

    def _turn(self) -> ModelResponse:
        MAX_TOOL_CALLS = 6
        for _ in range(MAX_TOOL_CALLS):
            response = self._send_single()
            tool_calls = response.tool_calls
            
            if tool_calls:
                for tc_index in sorted(tool_calls):
                    tc = tool_calls[tc_index]

                    msg = self._handle_tool_call(tc)

                    self.messages.append(msg)
            else:
                return ModelResponse(response.reasoning_content, response.content)

    def _send_single(self) -> ModelResponse:
        response: ChatCompletion = self.client.chat.completions.create(
            model=self.model_id,
            messages=self.messages,
            tools=self.tool_definitions,
            tool_choice="auto",
            parallel_tool_calls=False,
            temperature=0.1,
            max_tokens=2056,
            stream=True,
        )

        reasoning_content: str = ""
        content: str = ""
        tool_calls: dict[str, Any] = {}
        finish_reason: str | None = None

        for chunk in response:
            choice = chunk.choices[0]
            delta = choice.delta

            if hasattr(delta, "reasoning_content") and delta.reasoning_content:
                reasoning_content += delta.reasoning_content
                if self.on_new_reasoning_content:
                    self.on_new_reasoning_content(delta.reasoning_content)

            if hasattr(delta, "content") and delta.content:
                content += delta.content
                self.on_new_content(delta.content)

            tool_calls = self._update_tool_calls(tool_calls, delta)

            if choice.finish_reason:
                finish_reason = choice.finish_reason

        self._append_assistant_message(content, tool_calls)

        if finish_reason == "length":
            raise RuntimeError("Token length exceeded")

        if finish_reason == "stop":
            return ModelResponse(reasoning_content, content, finish_reason=finish_reason)

        if finish_reason != "tool_calls":
            raise RuntimeError(f"Unexcepted finish reason: {finish_reason}")

        return ModelResponse(reasoning_content, content, finish_reason=finish_reason)
        

    def _handle_tool_call(self, tc: dict[str, any]):
        fn = get_by_name(tc["function"]["name"])
        args = parse_args(tc["function"]["arguments"])

        result = fn(**args)

        return {
            "role": "tool",
            "tool_call_id": tc["id"],
            "content": json.dumps(result, ensure_ascii=False)
        }

    def _update_tool_calls(self, tool_calls, delta) -> dict[str, Any]:
        if not delta.tool_calls:
            return tool_calls
            
        for tool_call in delta.tool_calls:
            index = tool_call.index

            if index not in tool_calls:
                tool_calls[index] = {
                    "id": "",
                    "type": "function",
                    "function": {
                        "name": "",
                        "arguments": "",
                    },
                }

            current = tool_calls[index]

            if tool_call.id:
                current["id"] += tool_call.id

            if tool_call.function:
                if tool_call.function.name:
                    current["function"]["name"] += tool_call.function.name

                if tool_call.function.arguments:
                    current["function"]["arguments"] += (
                        tool_call.function.arguments
                    )

        return tool_calls

    def _append_assistant_message(self, content: str, tool_calls: dict[str, Any]) -> None:
        response_message = ChatCompletionMessage(
            role="assistant",
            content=content or None,
            tool_calls=[
                {
                    "id": tc[1]["id"],
                    "type": "function",
                    "function": tc[1]["function"],
                }
                for tc in sorted(tool_calls.items())
            ]
            or None,
        )

        self.messages.append(response_message.model_dump(exclude_none=True))

