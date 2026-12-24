"""Falling back between Gemini models, without calling Google."""

import asyncio

import pytest
from google.genai import errors, types

from app.agent import llm
from app.errors import Unavailable

OVERLOADED = errors.ServerError(503, {"error": {"message": "busy"}})


def chunk(text):
    part = types.Part(text=text)
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=[part]))],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=7, candidates_token_count=2, thoughts_token_count=3
        ),
    )


@pytest.fixture
def ask(monkeypatch):
    """ask(behaviour) -> (texts, reply, models tried). Behaviour is per model."""
    monkeypatch.setattr(llm, "RETRY_DELAY", 0)
    monkeypatch.setattr(llm, "FIRST_CHUNK_TIMEOUT", 0.05)
    gemini = llm.Gemini("key", ["a", "b"])

    def _ask(**behaviour):
        tried = []

        async def generate(*, model, contents, config):
            tried.append(model)
            what = behaviour[model]
            if what == "quota":
                raise errors.ClientError(429, {"error": {"message": "quota"}})
            if what == "fail":
                raise OVERLOADED
            if what == "hang":
                await asyncio.sleep(5)

            async def stream():
                yield chunk("hel")
                if what == "break":
                    raise OVERLOADED
                await asyncio.sleep(0.1)  # slow, but it has started
                yield chunk("lo")

            return stream()

        monkeypatch.setattr(
            gemini._client.aio.models, "generate_content_stream", generate
        )

        async def collect():
            request = llm.Request(system="", history=[])
            return [item async for item in gemini.stream(request)]

        try:
            *texts, reply = asyncio.run(collect())
        except Unavailable:
            return None, None, tried
        return texts, reply, tried

    return _ask


def test_first_model_answers(ask):
    texts, reply, tried = ask(a="ok", b="ok")
    assert (texts, reply.text, reply.model, tried) == (
        ["hel", "lo"],
        "hello",
        "a",
        ["a"],
    )
    assert (reply.input_tokens, reply.output_tokens) == (7, 5)


@pytest.mark.parametrize("problem", ["fail", "hang"])
def test_falls_back_and_then_skips_the_bad_model(ask, problem):
    assert ask(a=problem, b="ok")[2] == ["a", "b"]
    assert ask(a=problem, b="ok")[2] == ["b"]


def test_half_a_reply_is_never_restarted(ask):
    assert ask(a="break", b="ok") == (None, None, ["a"])


def test_gives_up_when_every_model_fails(ask):
    assert ask(a="fail", b="fail") == (None, None, ["a", "b", "a", "b"])


def test_no_second_round_when_out_of_quota(ask):
    assert ask(a="quota", b="quota") == (None, None, ["a", "b"])
