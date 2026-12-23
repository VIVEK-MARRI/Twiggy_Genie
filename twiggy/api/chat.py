"""Genie over HTTP: a streaming chat endpoint and the saved conversation."""

import logging
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from twiggy.agent.loop import load_chat, run_turn
from twiggy.api.commerce import sse
from twiggy.api.deps import CurrentUser, bearer_or_cookie
from twiggy.config import get_settings
from twiggy.db import session_scope
from twiggy.models import ChatMessage, ChatSession
from twiggy.security import RateLimiter

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/chat", tags=["genie"])
_limit = RateLimiter(get_settings().chat_rate_per_minute)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    session_id: str | None = Field(default=None, max_length=40)


@router.post("")
async def chat(body: ChatRequest, request: Request, user: CurrentUser) -> StreamingResponse:
    """Send a message. The reply is a server-sent event stream: text, tool calls, cards, usage."""
    _limit.check(user.id)
    token = bearer_or_cookie(request)
    if body.session_id is not None:
        await load_chat(user.id, body.session_id)  # a wrong id is a 404, not a broken stream

    async def stream() -> AsyncIterator[str]:
        try:
            async for kind, data in run_turn(user.id, token, body.session_id, body.message.strip()):
                yield sse(kind, data)
        except Exception:
            logger.exception("chat turn failed")
            yield sse("error", {"message": "Something went wrong on our side. Please try again."})

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/{session_id}")
async def history(session_id: str, user: CurrentUser) -> dict[str, Any]:
    """What the user and Genie said, without tool traffic."""
    _, _, messages = await load_chat(user.id, session_id)
    return {
        "id": session_id,
        "messages": [
            {"role": m["role"], "text": m["content"]}
            for m in messages
            if m["role"] in ("user", "assistant") and m.get("content")
        ],
    }


MAX_LISTED_CHATS = 50
TITLE_LENGTH = 60


def _title(message: dict[str, Any]) -> str:
    text = " ".join(str(message.get("content") or "").split())
    return text if len(text) <= TITLE_LENGTH else text[: TITLE_LENGTH - 1].rstrip() + "…"


@router.get("")
async def list_chats(user: CurrentUser) -> dict[str, Any]:
    """The user's earlier chats, most recently used first. A chat is named after its first message."""
    async with session_scope() as session:
        rows = (
            await session.execute(
                select(
                    ChatSession.id,
                    ChatSession.created_at,
                    func.min(ChatMessage.id).label("first"),
                    func.max(ChatMessage.id).label("last"),
                )
                .join(ChatMessage, ChatMessage.session_id == ChatSession.id)
                .where(ChatSession.user_id == user.id)
                .group_by(ChatSession.id, ChatSession.created_at)
                .order_by(func.max(ChatMessage.id).desc())
                .limit(MAX_LISTED_CHATS)
            )
        ).all()
        # The first message saved in a chat is always what the user said.
        found = await session.execute(
            select(ChatMessage.id, ChatMessage.message).where(ChatMessage.id.in_([r.first for r in rows]))
        )
        firsts = {row[0]: row[1] for row in found}
    return {
        "chats": [
            {"id": r.id, "title": _title(firsts.get(r.first, {})), "created_at": r.created_at.isoformat()}
            for r in rows
        ]
    }


@router.delete("/{session_id}", status_code=204)
async def delete_chat(session_id: str, user: CurrentUser) -> None:
    """Remove one chat and what was said in it. Carts and orders are not touched."""
    await load_chat(user.id, session_id)  # someone else's chat is a 404
    async with session_scope() as session:
        await session.execute(delete(ChatMessage).where(ChatMessage.session_id == session_id))
        await session.execute(delete(ChatSession).where(ChatSession.id == session_id))
