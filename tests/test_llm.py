"""Switching to the second model provider, against real HTTP servers that fail in different ways."""

import asyncio
import json
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from twiggy.agent import llm
from twiggy.agent.llm import LLMUnavailable, Reply, stream_reply
from twiggy.security import RateLimiter


def _chunk(text: str) -> str:
    delta = {"index": 0, "delta": {"content": text}, "finish_reason": None}
    body = {"id": "x", "object": "chat.completion.chunk", "created": 0, "model": "m", "choices": [delta]}
    return f"data: {json.dumps(body)}\n\n"


async def _answer(request: Request) -> Response:
    async def body(*parts: str) -> AsyncIterator[str]:
        for part in parts:
            yield part

    kind = request.path_params["kind"]
    if kind.isdigit():
        return JSONResponse({"error": {"message": "no"}}, int(kind), headers={"Retry-After": "5"})
    broken = 'data: {"error": {"message": "overloaded", "code": 503}}\n\n'
    parts = {
        "good": (_chunk("hello"), "data: [DONE]\n\n"),
        "early": (broken,),
        "late": (_chunk("he"), broken),
    }
    return StreamingResponse(body(*parts[kind]), media_type="text/event-stream")


@asynccontextmanager
async def _provider() -> AsyncIterator[str]:
    app = Starlette(routes=[Route("/{kind}/chat/completions", _answer, methods=["POST"])])
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.02)
        if task.done():
            task.result()
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    await task


async def _ask(settings, first: str, second: str) -> list[str | Reply]:
    async with _provider() as url:
        settings(
            llm_base_url=f"{url}/{first}",
            llm_model="first",
            llm_fallback_base_url=f"{url}/{second}",
            llm_fallback_model="second",
        )
        return [piece async for piece in stream_reply([{"role": "user", "content": "hi"}], [])]


@pytest.mark.parametrize("failure", ["429", "503", "400", "413", "early"])
async def test_second_provider_answers_at_once(settings, failure: str) -> None:
    started = time.monotonic()
    pieces = await _ask(settings, failure, "good")
    assert isinstance(pieces[-1], Reply) and pieces[-1].text == "hello" and pieces[-1].model == "second"
    assert time.monotonic() - started < 3, "it waited for the first provider"


async def test_no_second_answer_after_text_was_shown(settings) -> None:
    with pytest.raises(LLMUnavailable):
        await _ask(settings, "late", "good")


async def test_the_shared_quota_is_capped(settings, monkeypatch) -> None:
    monkeypatch.setattr(llm, "_per_minute", RateLimiter(1))
    await _ask(settings, "good", "good")
    with pytest.raises(LLMUnavailable):
        await _ask(settings, "good", "good")


async def test_a_refused_call_does_not_use_up_the_day(settings, monkeypatch) -> None:
    monkeypatch.setattr(llm, "_per_minute", RateLimiter(1))
    monkeypatch.setattr(llm, "_per_day", RateLimiter(2, seconds=86_400))
    await _ask(settings, "good", "good")
    for _ in range(4):
        with pytest.raises(LLMUnavailable):
            await _ask(settings, "good", "good")
    monkeypatch.setattr(llm, "_per_minute", RateLimiter(1))  # the next minute
    await _ask(settings, "good", "good")
