"""Chat with Genie. Replies are streamed as server-sent events."""

import asyncio
import json
from collections.abc import AsyncIterator

from anyio import to_thread
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.agent import llm, store
from app.agent.genie import Genie
from app.api.deps import Token
from app.schemas import ChatIn, ChatOut

router = APIRouter(prefix="/api/chat", tags=["genie"])

_running: set[asyncio.Task] = set()  # keeps the tasks alive


@router.post("")
async def send_message(data: ChatIn, request: Request, token: Token):
    """Events: text, tool_start, tool_end, cart, preview, confirm_again, order, and
    finally done or error."""
    llm.get_llm()  # fail before saving anything if Genie isn't set up
    turn = await to_thread.run_sync(store.begin_turn, token, data)
    events: asyncio.Queue[tuple[str, dict]] = asyncio.Queue()
    genie = Genie(
        turn, request.app.state.mcp_app, lambda *event: events.put_nowait(event)
    )
    # A separate task, so a closed browser tab can't stop Genie halfway.
    task = asyncio.create_task(genie.run())
    _running.add(task)
    task.add_done_callback(_running.discard)

    async def stream() -> AsyncIterator[str]:
        while True:
            name, payload = await events.get()
            data = json.dumps(payload, ensure_ascii=False)
            yield f"event: {name}\ndata: {data}\n\n"
            if name in ("done", "error"):
                return

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.get("")
def read_chat(token: Token) -> ChatOut:
    return store.read_chat(token)


@router.delete("", status_code=204)
def clear_chat(token: Token) -> None:
    store.clear_chat(token)


@router.delete("/preview", status_code=204)
def dismiss_preview(token: Token) -> None:
    store.dismiss_preview(token)
