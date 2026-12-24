"""Genie's loop: ask the model, run the tools it wants, repeat until it replies.

Tools run through Twiggy's own MCP server as the signed-in user, so every rule there
applies. Genie adds one rule the server can't check: place_order only runs when the
user themself said yes, in a new message, to the preview they were shown.
"""

import asyncio
import copy
import logging
import time
from collections.abc import Callable

import httpx2
from anyio import to_thread
from google.genai import types
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError
from starlette.types import ASGIApp

from app.agent import llm, store
from app.agent.store import Turn
from app.agent.trace import describe
from app.errors import DomainError
from app.mcp.server import INTERNAL_HOST
from app.schemas import CartOut

logger = logging.getLogger(__name__)

MAX_TOOL_CALLS = 10
EMPTY_CART = CartOut(restaurant=None, items=[], total=0, eta_minutes=None).model_dump()

NOT_CONFIRMED = (
    "[not_confirmed] The order was not placed: the user hasn't clearly said yes to the "
    "latest preview in a new message. Show them the preview and ask for a yes."
)
PLACE_ORDER = (
    "Place the order the user was just shown. Call it only when their latest message is "
    "a clear yes to that preview."
)

Emit = Callable[[str, dict], None]


def _declarations(tools) -> list[types.FunctionDeclaration]:
    """The MCP tools as Gemini functions. place_order loses its arguments: Genie fills
    them in, so the model can neither pick a confirmation nor claim a second yes."""
    result = []
    for tool in tools:
        schema, description = copy.deepcopy(tool.input_schema), tool.description
        if tool.name == "place_order":
            schema, description = {"type": "object", "properties": {}}, PLACE_ORDER
        result.append(
            types.FunctionDeclaration(
                name=tool.name, description=description, parameters_json_schema=schema
            )
        )
    return result


class Genie:
    def __init__(self, turn: Turn, mcp_app: ASGIApp, emit: Emit):
        self.turn = turn
        self.emit = emit
        self.mcp_app = mcp_app
        self.tool_calls = 0
        self.usage = {"model": "", "input_tokens": 0, "output_tokens": 0}

    async def run(self) -> None:
        """Answer one message. Always emits `done` or `error` last."""
        started = time.monotonic()
        try:
            async with asyncio.timeout(store.TURN_SECONDS):
                await self._answer()
            last = (
                "done",
                {
                    **self.usage,
                    "tool_calls": self.tool_calls,
                    "seconds": round(time.monotonic() - started, 2),
                },
            )
        except TimeoutError:
            message = "That took too long. Please try again."
            last = ("error", {"code": "timeout", "message": message})
        except DomainError as exc:
            last = ("error", {"code": exc.code, "message": exc.message})
        except Exception:
            logger.exception("Genie failed")
            message = "Something went wrong. Please try again."
            last = ("error", {"code": "internal", "message": message})
        try:
            await to_thread.run_sync(store.end_turn, self.turn.user_id)
        finally:
            self.emit(*last)

    async def _answer(self) -> None:
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.mcp_app),
            headers={"Authorization": f"Bearer {self.turn.token}"},
            timeout=30,
        ) as http:
            transport = streamable_http_client(
                f"http://{INTERNAL_HOST}/mcp", http_client=http
            )
            failure = None
            async with Client(transport) as mcp:
                tools = _declarations((await mcp.list_tools()).tools)
                try:
                    await self._loop(mcp, tools)
                except DomainError as exc:
                    # Raised in here, the client would wrap it in an ExceptionGroup.
                    failure = exc
            if failure is not None:
                raise failure

    async def _loop(self, mcp: Client, tools: list[types.FunctionDeclaration]) -> None:
        history = list(self.turn.history)
        while True:
            out_of_calls = self.tool_calls >= MAX_TOOL_CALLS
            reply = await self._ask_model(history, [] if out_of_calls else tools)
            if not reply.calls or out_of_calls:
                if not _has_words(reply.text):
                    sorry = "Sorry, I couldn't work that out. Could you rephrase it?"
                    self.emit("text", {"text": sorry})
                    reply.content = types.Content(
                        role="model", parts=[types.Part(text=sorry)]
                    )
                await self._save(reply.content)
                return

            results = types.Content(
                role="user",
                parts=[
                    types.Part(
                        function_response=types.FunctionResponse(
                            id=call.id,
                            name=call.name,
                            response=await self._run_tool(mcp, call),
                        )
                    )
                    for call in reply.calls
                ],
            )
            await self._save(reply.content, results)
            history += [reply.content, results]

    async def _ask_model(self, history, tools) -> llm.Reply:
        request = llm.Request(system=self.turn.system, history=history, tools=tools)
        unsent = ""  # held back until there is a word: models sometimes write just "_"
        shown = False
        async for item in llm.get_llm().stream(request):
            if isinstance(item, str):
                unsent += item
                shown = shown or _has_words(unsent)
                if shown:
                    self.emit("text", {"text": unsent})
                    unsent = ""
                continue
            self.usage["model"] = item.model
            self.usage["input_tokens"] += item.input_tokens
            self.usage["output_tokens"] += item.output_tokens
            return item
        raise RuntimeError("the model stream ended without a reply")

    async def _save(self, *contents: types.Content) -> None:
        await to_thread.run_sync(store.save, self.turn.user_id, *contents)

    async def _set_waiting(self, confirmation_id, asked_again=False) -> None:
        """Any change here also uses up the user's yes."""
        self.turn.confirmation_id = confirmation_id
        self.turn.asked_again = asked_again
        self.turn.approved = False
        await to_thread.run_sync(
            store.set_waiting, self.turn.user_id, confirmation_id, asked_again
        )

    async def _run_tool(self, mcp: Client, call: types.FunctionCall) -> dict:
        """Run one tool and return what the model may see."""
        self.tool_calls += 1
        name, arguments = call.name or "", dict(call.args or {})
        step = self.tool_calls
        self.emit("tool_start", {"step": step, "tool": name})

        if step > MAX_TOOL_CALLS:
            result, error = {}, "[tool_limit] Too many steps. Answer the user now."
        elif name == "place_order":
            result, error = await self._place_order(mcp)
        else:
            result, error = await _call(mcp, name, arguments)

        code = error[1 : error.index("]")] if error.startswith("[") else "failed"
        self.emit(
            "tool_end",
            {
                "step": step,
                "tool": name,
                "ok": not error,
                "summary": describe(name, arguments, result, code if error else None),
            },
        )
        if error:
            return {"error": error}

        if name == "preview_order":
            await self._set_waiting(result["confirmation_id"])
            self.emit("preview", result)
            return {k: v for k, v in result.items() if k != "confirmation_id"}
        if name in ("add_to_cart", "update_cart_item"):
            # The server has cancelled any earlier preview.
            await self._set_waiting(None)
            self.emit("cart", result)
        elif name == "view_cart":
            self.emit("cart", result)
        elif name == "place_order":
            self.emit("order", result)
            self.emit("cart", EMPTY_CART)
        elif name in ("track_order", "cancel_order"):
            self.emit("order", result)
        return result

    async def _place_order(self, mcp: Client) -> tuple[dict, str]:
        turn = self.turn
        if not turn.approved or turn.confirmation_id is None:
            return {}, NOT_CONFIRMED
        confirmation_id = turn.confirmation_id
        arguments = {
            "confirmation_id": confirmation_id,
            # True only if the user was asked again before this message.
            "confirm_high_value": turn.asked_again,
        }
        turn.approved = False  # one yes allows one attempt
        result, error = await _call(mcp, "place_order", arguments)
        if "[high_value_confirmation_required]" in error:
            await self._set_waiting(confirmation_id, asked_again=True)
            self.emit("confirm_again", {"confirmation_id": confirmation_id})
        else:
            await self._set_waiting(None)
        return result, error


def _has_words(text: str) -> bool:
    return any(c.isalnum() for c in text)


async def _call(mcp: Client, name: str, arguments: dict) -> tuple[dict, str]:
    """(result, "") or ({}, error)."""
    try:
        result = await mcp.call_tool(name, arguments)
    except MCPError as exc:  # for example, a tool that doesn't exist
        return {}, f"The call was refused: {exc}"
    if not result.is_error:
        return result.structured_content, ""
    text = result.content[0].text if result.content else "The tool failed."
    return {}, text.removeprefix(f"Error executing tool {name}: ")
