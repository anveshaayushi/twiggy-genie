"""POST /api/chat streams Genie's work to the browser as Server-Sent Events."""

import asyncio
import json
import logging
import time
from collections import defaultdict
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

from app.agent import loop
from app.api import Me, _bearer
from app.config import get_settings

router = APIRouter()
log = logging.getLogger("genie")
_locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)  # one turn at a time per user
_running: set[asyncio.Task] = set()


class Message(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


@router.post("/api/chat")
async def chat(body: Message, request: Request, user: Me,
               creds: Annotated[HTTPAuthorizationCredentials, Depends(_bearer)]):
    settings = get_settings()
    # Genie talks to MCP the way any other client does: over HTTP, with the user's token.
    mcp_url = settings.mcp_url or f"http://127.0.0.1:{request.scope['server'][1]}/mcp"
    queue: asyncio.Queue = asyncio.Queue()

    async def work() -> None:
        started = time.perf_counter()
        usage = {}
        try:
            async with _locks[user.id]:
                usage = await loop.run_turn(user_id=user.id, token=creds.credentials, message=body.message,
                                            model=request.app.state.model, mcp_url=mcp_url, emit=queue.put)
        except Exception:
            log.exception("chat turn failed")
            await queue.put({"type": "error", "message": "Something went wrong. Please try again."})
        finally:
            cost = (usage.get("prompt_tokens", 0) * settings.llm_input_usd_per_m
                    + usage.get("completion_tokens", 0) * settings.llm_output_usd_per_m) / 1_000_000
            await queue.put({"type": "done", "latency_ms": round((time.perf_counter() - started) * 1000),
                             "cost_usd": cost, **usage})
            await queue.put(None)

    # A separate task, so a closed browser tab cannot leave an order half done.
    task = asyncio.create_task(work())
    _running.add(task)
    task.add_done_callback(_running.discard)

    async def stream():
        while (event := await queue.get()) is not None:
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.delete("/api/chat", status_code=204)
async def new_chat(user: Me):
    async with _locks[user.id]:
        await asyncio.to_thread(loop.reset, user.id)
