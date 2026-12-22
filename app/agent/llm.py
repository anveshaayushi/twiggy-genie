"""The language model, behind one method. Any OpenAI-compatible endpoint works (Gemini, Groq, OpenRouter)."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from openai import AsyncOpenAI


@dataclass
class Reply:
    content: str = ""
    tool_calls: list[dict] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0

    def as_message(self) -> dict:
        message: dict = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            message["tool_calls"] = self.tool_calls
        return message


class OpenAICompatModel:
    def __init__(self, api_key: str, base_url: str, model: str):
        # The client retries 429, 5xx and timeouts with exponential backoff. The timeout is for silence, not for
        # the whole answer: a healthy reply starts within seconds, and a stalled one works on the next try.
        self.client = AsyncOpenAI(api_key=api_key, base_url=base_url, max_retries=4, timeout=25)
        self.model = model

    async def complete(self, messages: list[dict], tools: list[dict],
                       on_text: Callable[[str], Awaitable[None]]) -> Reply:
        stream = await self.client.chat.completions.create(
            model=self.model, messages=messages, temperature=0.2,
            stream=True, stream_options={"include_usage": True}, **({"tools": tools} if tools else {}),
        )
        reply, open_calls = Reply(), {}
        async for chunk in stream:
            if chunk.usage:
                reply.prompt_tokens = chunk.usage.prompt_tokens
                reply.completion_tokens = chunk.usage.completion_tokens
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta.content:
                reply.content += delta.content
                await on_text(delta.content)
            for part in delta.tool_calls or []:
                call = open_calls.get(part.index)
                # A new id on a used index means a new call (some providers number every call 0).
                if call is None or (part.id and part.id != call["id"]):
                    call = {"id": part.id or f"call_{len(reply.tool_calls)}", "type": "function",
                            "function": {"name": "", "arguments": ""}}
                    reply.tool_calls.append(call)
                    open_calls[part.index] = call
                if part.function and part.function.name:
                    call["function"]["name"] = part.function.name
                if part.function and part.function.arguments:
                    call["function"]["arguments"] += part.function.arguments
                # Gemini 3 rejects the next request unless its "thought signature" comes back unchanged.
                if extra := (part.model_extra or {}).get("extra_content"):
                    call["extra_content"] = extra
        return reply
