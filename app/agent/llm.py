"""The language model, behind one method. Any OpenAI-compatible endpoint works (Gemini, Groq, OpenRouter)."""

import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from openai import APIConnectionError, AsyncOpenAI, InternalServerError, RateLimitError

log = logging.getLogger(__name__)

COOL_DOWN_SECONDS = 60  # after a failure, how long to go to the backup model first
# Failures another model may not share. A rejected key or a bad request would fail there too.
TRY_THE_OTHER = (RateLimitError, InternalServerError, APIConnectionError)  # the last includes timeouts
# Gemini accepts only its own signature back. For a call made by another model this value skips the check.
SKIP_SIGNATURE = {"google": {"thought_signature": "skip_thought_signature_validator"}}


@dataclass
class Reply:
    content: str = ""
    tool_calls: list[dict] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    fallback: bool = False  # answered by the backup model

    def as_message(self) -> dict:
        message: dict = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            message["tool_calls"] = self.tool_calls
        return message


def _for(name: str, primary: str, messages: list[dict]) -> list[dict]:
    """The history as `name` will accept it. Each tool call notes which model made it; the API never sees that."""
    out = []
    for message in messages:
        if calls := message.get("tool_calls"):
            cleaned = []
            for position, call in enumerate(calls):
                made_by = call.get("model", primary)
                call = {key: value for key, value in call.items() if key != "model"}
                if made_by != name and (position == 0 or "extra_content" in call):
                    call["extra_content"] = SKIP_SIGNATURE
                cleaned.append(call)
            message = message | {"tool_calls": cleaned}
        out.append(message)
    return out


class OpenAICompatModel:
    """One model, plus an optional backup that takes over while the first is at its rate limit or failing.

    Free quotas are counted per model. The backup gets the same tools, and every safety rule is enforced by the
    server, so switching cannot allow an order that the first model would have been refused.
    """

    def __init__(self, api_key: str, base_url: str, model: str, fallback: str = ""):
        # The client retries 429, 5xx and timeouts with exponential backoff. The timeout is for silence, not for
        # the whole answer: a healthy reply starts within seconds, and a stalled one works on the next try.
        self.client = AsyncOpenAI(api_key=api_key, base_url=base_url, max_retries=4, timeout=25)
        self.model = model
        self.fallback = fallback if fallback != model else ""
        self._limited_until = 0.0

    async def _create(self, client: AsyncOpenAI, name: str, messages: list[dict], tools: list[dict]):
        return await client.chat.completions.create(
            model=name, messages=_for(name, self.model, messages), temperature=0.2,
            stream=True, stream_options={"include_usage": True}, **({"tools": tools} if tools else {}),
        )

    async def _start(self, messages: list[dict], tools: list[dict]):
        """Open the answer stream. Returns it with the name of the model that is answering."""
        if not self.fallback:
            return await self._create(self.client, self.model, messages, tools), self.model
        order = [self.model, self.fallback]
        if time.monotonic() < self._limited_until:
            order.reverse()
        # Waiting is pointless when another model is free: the first is not retried at all, so the client never
        # sleeps on a rate limit (it would honour a Retry-After of up to a minute) before switching.
        try:
            return await self._create(self.client.with_options(max_retries=0), order[0], messages, tools), order[0]
        except TRY_THE_OTHER as error:
            if order[0] == self.model:
                self._limited_until = time.monotonic() + COOL_DOWN_SECONDS
            log.warning("%s failed (%s); trying %s", order[0], type(error).__name__, order[1])
        return await self._create(self.client.with_options(max_retries=2), order[1], messages, tools), order[1]

    async def complete(self, messages: list[dict], tools: list[dict],
                       on_text: Callable[[str], Awaitable[None]]) -> Reply:
        stream, name = await self._start(messages, tools)
        reply, open_calls = Reply(fallback=name != self.model), {}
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
        if self.fallback:
            for call in reply.tool_calls:
                call["model"] = name
        return reply
