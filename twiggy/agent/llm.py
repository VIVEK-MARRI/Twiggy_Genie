"""Streaming chat with any OpenAI-compatible provider, with a fallback when the first one fails."""

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, cast

import httpx2
from openai import APIError, AsyncOpenAI

from twiggy.config import LLMProvider, get_settings
from twiggy.domain.errors import DomainError
from twiggy.security import RateLimiter

logger = logging.getLogger(__name__)
# The model quota is shared by everyone, and anyone can get a test token, so calls are capped as a whole.
_per_minute = RateLimiter(get_settings().llm_calls_per_minute)
_per_day = RateLimiter(get_settings().llm_calls_per_day, seconds=86_400)


class LLMUnavailable(Exception):
    """No provider could answer. The message is safe to show to the user."""


@dataclass
class Reply:
    """One finished model message."""

    text: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    model: str = ""

    def as_message(self) -> dict[str, Any]:
        message: dict[str, Any] = {"role": "assistant", "content": self.text or None}
        if self.tool_calls:
            message["tool_calls"] = self.tool_calls
        return message


async def stream_reply(
    messages: list[dict[str, Any]], tools: list[dict[str, Any]], *, must_act: bool = False
) -> AsyncIterator[str | Reply]:
    """Yield text pieces as they arrive, then the complete `Reply` as the last item.

    `must_act` asks for a tool call instead of words, where the provider supports it."""
    providers = get_settings().llm_providers
    if not providers:
        raise LLMUnavailable("Genie has no language model configured. Set LLM_BASE_URL and LLM_MODEL.")
    try:
        _per_minute.check("all")  # first, so a refused call does not use up the daily allowance
        _per_day.check("all")
    except DomainError as error:
        logger.warning("shared model quota reached")
        raise LLMUnavailable("Genie's language model is busy. Please try again in a minute.") from error
    for position, provider in enumerate(providers):
        started = False
        last = position == len(providers) - 1
        try:
            async for piece in _stream_from(provider, messages, tools, must_act, retries=1 if last else 0):
                started = True
                yield piece
            return
        except (APIError, httpx2.HTTPError) as error:  # also what a provider sends in mid-stream
            logger.warning("model %s failed: %s", provider.model, error)
            # Once text has reached the user, starting over elsewhere would repeat it.
            if started or last:
                raise LLMUnavailable(
                    "Genie's language model is not answering right now. Please try again in a moment."
                ) from error


async def _stream_from(
    provider: LLMProvider,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    must_act: bool,
    *,
    retries: int,
) -> AsyncIterator[str | Reply]:
    client = AsyncOpenAI(
        base_url=provider.base_url,
        api_key=provider.api_key.get_secret_value() or "none",
        timeout=get_settings().llm_timeout_seconds,
        max_retries=retries,
    )
    options: dict[str, Any] = {"tools": tools} if tools else {}
    if tools and must_act:
        options["tool_choice"] = "required"
    if effort := get_settings().llm_reasoning_effort:
        options["reasoning_effort"] = effort
    reply = Reply(model=provider.model)
    async with client:
        stream: Any = await client.chat.completions.create(
            model=provider.model,
            messages=cast(Any, messages),
            temperature=0.2,
            stream=True,
            stream_options={"include_usage": True},
            **options,
        )
        async for chunk in stream:
            if chunk.usage:
                reply.tokens_in = chunk.usage.prompt_tokens
                reply.tokens_out = chunk.usage.completion_tokens
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            for part in delta.tool_calls or []:
                _merge_tool_call(reply.tool_calls, part)
            if delta.content:
                reply.text += delta.content
                yield delta.content
    reply.cost_usd = (reply.tokens_in * provider.price_in + reply.tokens_out * provider.price_out) / 1_000_000
    yield reply


def _merge_tool_call(calls: list[dict[str, Any]], part: Any) -> None:
    """Tool calls arrive in fragments. Gemini adds signed fields that must be sent back untouched."""
    index = part.index if part.index is not None else len(calls)
    if part.id and index < len(calls) and calls[index]["id"] not in ("", part.id):
        index = len(calls)  # some providers give every parallel call index 0
    while len(calls) <= index:
        calls.append({"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
    call = calls[index]
    call["id"] = part.id or call["id"] or f"call_{index}"
    if part.function:
        call["function"]["name"] += part.function.name or ""
        call["function"]["arguments"] += part.function.arguments or ""
    if extra := (part.model_extra or {}).get("extra_content"):
        call["extra_content"] = extra
