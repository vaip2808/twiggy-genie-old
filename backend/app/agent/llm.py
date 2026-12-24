"""The language model behind Genie. Only this file talks to Gemini."""

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Protocol

import httpx
import httpx2
from google import genai
from google.genai import errors, types

from app.config import get_settings
from app.errors import Unavailable

logger = logging.getLogger(__name__)

ROUNDS = 2  # how often to go through the list of models
RETRY_DELAY = 1.5
CALL_TIMEOUT = 40  # seconds
FIRST_CHUNK_TIMEOUT = 8  # an overloaded model often hangs instead of failing
SKIP_SECONDS = 300  # how long to avoid a model that just failed


@dataclass
class Reply:
    """One complete model message."""

    content: types.Content
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def text(self) -> str:
        return "".join(p.text or "" for p in self.content.parts or [])

    @property
    def calls(self) -> list[types.FunctionCall]:
        return [p.function_call for p in self.content.parts or [] if p.function_call]


@dataclass
class Request:
    system: str
    history: list[types.Content]
    tools: list[types.FunctionDeclaration] = field(default_factory=list)


class Llm(Protocol):
    def stream(self, request: Request) -> AsyncIterator[str | Reply]:
        """Yield pieces of text as they arrive, then the complete Reply."""
        ...


class Gemini:
    def __init__(self, api_key: str, models: list[str]):
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=CALL_TIMEOUT * 1000),
        )
        self._models = models
        self._skip_until: dict[str, float] = {}

    async def stream(self, request: Request) -> AsyncIterator[str | Reply]:
        for round_number in range(ROUNDS):
            if round_number:
                await asyncio.sleep(RETRY_DELAY)
            out_of_quota = True
            for model in self._candidates():
                started = False
                try:
                    async for item in self._stream_once(model, request):
                        started = True
                        yield item
                    return
                except (
                    errors.APIError,
                    httpx.HTTPError,
                    httpx2.HTTPError,
                    TimeoutError,
                ) as exc:
                    status = getattr(exc, "code", type(exc).__name__)
                    out_of_quota = out_of_quota and status == 429
                    logger.warning("Gemini model %s failed: %s", model, status)
                    self._skip_until[model] = time.monotonic() + SKIP_SECONDS
                    if started:  # the user has seen half a reply, so don't restart
                        raise Unavailable(_BUSY) from exc
            if out_of_quota:  # retrying at once can't help
                break
        raise Unavailable(_BUSY)

    def _candidates(self) -> list[str]:
        """Models that haven't failed recently, or all of them if every one has."""
        now = time.monotonic()
        healthy = [m for m in self._models if self._skip_until.get(m, 0) <= now]
        return healthy or self._models

    async def _stream_once(
        self, model: str, request: Request
    ) -> AsyncIterator[str | Reply]:
        config = types.GenerateContentConfig(
            system_instruction=request.system,
            tools=(
                [types.Tool(function_declarations=request.tools)]
                if request.tools
                else None
            ),
            # Tools must go through Genie's own checks, never run by the SDK.
            automatic_function_calling=types.AutomaticFunctionCallingConfig(
                disable=True
            ),
            thinking_config=types.ThinkingConfig(
                thinking_level=types.ThinkingLevel.LOW
            ),
        )
        parts: list[types.Part] = []
        usage = None
        async with asyncio.timeout(FIRST_CHUNK_TIMEOUT) as patience:
            stream = await self._client.aio.models.generate_content_stream(
                model=model, contents=request.history, config=config
            )
            first = await anext(aiter(stream), None)
            patience.reschedule(None)
        async for chunk in _chain(first, stream):
            usage = chunk.usage_metadata or usage
            content = chunk.candidates[0].content if chunk.candidates else None
            for part in (content.parts if content else None) or []:
                if part.thought:
                    continue
                if part.text:
                    yield part.text
                if part.text or part.function_call or part.thought_signature:
                    parts.append(part)
        yield Reply(
            content=types.Content(role="model", parts=parts),
            model=model,
            input_tokens=(usage and usage.prompt_token_count) or 0,
            output_tokens=((usage and usage.candidates_token_count) or 0)
            + ((usage and usage.thoughts_token_count) or 0),
        )


async def _chain(first, rest):
    if first is not None:
        yield first
        async for item in rest:
            yield item


_BUSY = "Genie is busy right now. Please try again in a minute."


@lru_cache
def get_llm() -> Llm:
    settings = get_settings()
    key = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else ""
    if not key:
        raise Unavailable("Genie isn't set up: GEMINI_API_KEY is missing.")
    models = [m.strip() for m in settings.gemini_models.split(",") if m.strip()]
    return Gemini(key, models)
