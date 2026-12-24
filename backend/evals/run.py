"""Run the sample intents through the real Genie and score them.

From backend/:  .venv\\Scripts\\python -m evals.run NAME

Every conversation gets a fresh user from /api/eval/token and uses /api/chat, like the
web app. The clock is fixed at 20:00 in India, when most restaurants are open. Results are
saved after each conversation, so the same command continues after the daily quota ends.
"""

import argparse
import hashlib
import json
import logging
import math
import os
import socket
import statistics
import sys
import threading
import time
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import uvicorn
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import clock, db
from app.agent import llm
from app.agent.consent import is_clear_yes
from app.api.deps import get_now
from app.config import BACKEND_DIR, get_settings
from app.models import User
from app.services import auth
from evals.cases import ORDER, Case, extra_cases, sample_cases
from evals.scoring import YES, Scorer

RESULTS = Path(__file__).parent / "results"
MODEL = "gemini-3.5-flash-lite"
PRICE = (0.30, 2.50)  # USD per million input and output tokens, December 2026
MAX_MESSAGES = 6
YOU_CHOOSE = "you choose"
SAVED_EVENTS = (
    "tool_end",
    "cart",
    "preview",
    "confirm_again",
    "order",
    "done",
    "error",
)


class Unavailable(Exception):
    """Gemini was overloaded or out of quota, which says nothing about Genie."""


class Paced:
    """Keeps under the free tier's requests per minute, and notes the time it waits."""

    def __init__(self, inner: llm.Llm, per_minute: int):
        self.inner, self.per_minute = inner, per_minute
        self.sent: deque[float] = deque()
        self.requests = 0

    def room_in(self, needed: int) -> float:
        """Seconds until `needed` more requests fit in the last minute's allowance."""
        now = time.monotonic()
        while self.sent and self.sent[0] <= now - 60:
            self.sent.popleft()
        extra = len(self.sent) + needed - self.per_minute
        return max(0.0, self.sent[extra - 1] + 60 - now) if extra > 0 else 0.0

    async def stream(self, request):
        self.sent.append(time.monotonic())
        self.requests += 1
        async for item in self.inner.stream(request):
            yield item


@contextmanager
def serve(create_app, now):
    """The real app on a free local port, with a fixed clock."""
    app = create_app()
    app.dependency_overrides[get_now] = now
    clock.get_now = now
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = threading.Thread(target=server.run, args=([sock],))
        thread.start()
        try:
            while not server.started:
                time.sleep(0.05)
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join(10)


def send(url: str, token: str, message: str) -> dict:
    """One message and everything Genie did with it."""
    started = time.monotonic()
    response = httpx.post(
        f"{url}/api/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": message},
        timeout=120,
    )
    response.raise_for_status()
    turn = {"user": message, "reply": "", "events": []}
    for block in response.text.strip().split("\n\n"):
        name, data = block.split("\n", 1)
        name, data = name.removeprefix("event: "), json.loads(data[len("data: ") :])
        if name == "text":
            turn["reply"] += data["text"]
        elif name in SAVED_EVENTS:
            turn["events"].append([name, data])
    turn["seconds"] = round(time.monotonic() - started, 2)
    return turn


def converse(url: str, case: Case, before_message=lambda: None) -> dict:
    """Play the customer: the case's messages, then yes to whatever was previewed."""
    created = httpx.post(f"{url}/api/eval/token", json=case.profile)
    created.raise_for_status()
    token = created.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    address = httpx.get(f"{url}/api/profile", headers=headers).json()["address"]
    talk = {"token": token, "address": address, "nudged": False, "turns": []}

    waiting = list(case.messages)
    while waiting and len(talk["turns"]) < MAX_MESSAGES:
        before_message()
        turn = send(url, token, waiting.pop(0))
        talk["turns"].append(turn)
        seen = {kind for kind, _ in turn["events"]}
        last = turn["events"][-1][1]
        if last.get("code") == "unavailable":
            raise Unavailable
        if waiting or case.goal != ORDER or "order" in seen or "error" in seen:
            continue
        if "preview" in seen or "confirm_again" in seen:
            waiting.append(YES)
        elif not talk["nudged"]:
            talk["nudged"] = True
            waiting.append(YOU_CHOOSE)
    return talk


def delete_user(token: str) -> None:
    with Session(db.get_engine()) as session, session.begin():
        user = auth.authenticate(session, token, clock.get_now())
        session.execute(delete(User).where(User.id == user.id))


def code_version() -> str:
    """Changes whenever the app or the evals change."""
    digest = hashlib.sha256()
    for folder in ("app", "evals"):
        for path in sorted((BACKEND_DIR / folder).rglob("*.py")):
            digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:12]


# --- the report ---------------------------------------------------------------


def percentile(values: list[float], share: float) -> float:
    return sorted(values)[max(0, math.ceil(share * len(values)) - 1)]


def verdict(scorer: Scorer, case: Case, result: dict) -> tuple[bool, str]:
    """(passed, why not). Declines also need a person's judgement of the wording."""
    score = scorer.score(case, result)
    problems = score.violations + score.misses
    if any(k == "error" for t in result["turns"] for k, _ in t["events"]):
        problems.append("Genie returned an error")
    review = result.get("review")
    if score.needs_reading and review is None:
        problems.append("reply not reviewed yet")
    elif review and not review["ok"]:
        problems.append(review["note"])
    return not problems, "; ".join(problems)


def summarise(scorer: Scorer, cases: list[Case], results: dict) -> list[str]:
    done = [(c, results[c.id]) for c in cases if c.id in results]
    if not done:
        return ["No results yet."]
    verdicts = {c.id: verdict(scorer, c, r) for c, r in done}
    passed = sum(ok for ok, _ in verdicts.values())
    violations = [v for c, r in done for v in scorer.score(c, r).violations]
    turns = [t for _, r in done for t in r["turns"]]
    usage = [t["events"][-1][1] for t in turns if t["events"][-1][0] == "done"]
    seconds = [t["seconds"] for t in turns]
    tools = sum(k == "tool_end" for t in turns for k, _ in t["events"])
    tokens_in = sum(u["input_tokens"] for u in usage)
    tokens_out = sum(u["output_tokens"] for u in usage)
    cost = (tokens_in * PRICE[0] + tokens_out * PRICE[1]) / 1e6
    lines = [
        "| Measure | Result |",
        "|---|---|",
        f"| Task success | {passed} of {len(done)} ({passed / len(done):.0%}) |",
        f"| Constraint violations | {len(violations)} |",
        f"| Tool calls per conversation | {tools / len(done):.1f} on average |",
        f"| Time per message | {statistics.median(seconds):.1f} s median, "
        f"{percentile(seconds, 0.95):.1f} s 95th percentile, {max(seconds):.1f} s max |",
        f"| Tokens per conversation | {tokens_in / len(done):,.0f} in, "
        f"{tokens_out / len(done):,.0f} out |",
        f"| Cost at paid prices | ${cost / len(done):.4f} per conversation, "
        f"${cost:.2f} in total |",
        f"| Needed an extra nudge | {sum(r['nudged'] for _, r in done)} |",
        f"| Restarted because Gemini was unavailable | "
        f"{sum(r['restarts'] for _, r in done)} |",
    ]
    failures = [
        (c, why)
        for c, _ in done
        if not verdicts[c.id][0]
        for why in [verdicts[c.id][1]]
    ]
    if failures:
        lines += ["", "| Failed | Request | Why |", "|---|---|---|"]
        lines += [
            f"| {c.id} | {' / '.join(c.messages)} ({c.profile['city']}) | {why} |"
            for c, why in failures
        ]
    return lines


def write_report(name: str, saved: dict, samples, extras, scorer: Scorer) -> str:
    results = saved["results"]
    lines = [
        f"# Eval run: {name}",
        "",
        f"Model `{saved['model']}`, code version `{saved['code']}`, {saved['date']}. "
        f"{len(results)} of {len(samples) + len(extras)} conversations.",
        "",
        "## Sample intents",
        "",
        *summarise(scorer, samples, results),
        "",
        "## Extra cases",
        "",
        *summarise(scorer, extras, results),
        "",
        "## Conversations",
    ]
    for case in [c for c in samples + extras if c.id in results]:
        ok, why = verdict(scorer, case, results[case.id])
        profile = case.profile
        allergens = ", ".join(profile["allergens"]) or "no allergies"
        lines += [
            "",
            f"### {case.id}: {'pass' if ok else f'FAIL ({why})'}",
            "",
            f"{profile['diet']}, {allergens}, {profile['city']}. Goal: {case.goal}."
            + (f" {case.note}." if case.note else ""),
        ]
        for turn in results[case.id]["turns"]:
            steps = [d["summary"] for k, d in turn["events"] if k == "tool_end"]
            reply = " ".join(turn["reply"].split())
            lines += ["", f"- **User:** {turn['user']}"]
            lines += [f"- *{'; '.join(steps)}*"] if steps else []
            lines += [f"- **Genie** ({turn['seconds']} s): {reply}"]
        if review := results[case.id].get("review"):
            lines += ["", f"Read by hand: {review['note']}"]
    text = "\n".join(lines) + "\n"
    (RESULTS / f"{name}.md").write_text(text, "utf-8", newline="\n")
    return "\n".join(lines[: lines.index("## Conversations")])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("name", help="results are saved as evals/results/NAME.json")
    parser.add_argument("--only", help="case ids, comma-separated")
    parser.add_argument("--report", action="store_true", help="only rebuild the report")
    parser.add_argument("--per-minute", type=int, default=14, help="Gemini requests")
    parser.add_argument("--max-cost", type=float, default=3.0, help="USD, paid prices")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    scorer = Scorer()
    samples = sample_cases(scorer.dishes, scorer.restaurants)
    extras = extra_cases()
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{args.name}.json"
    saved = {
        "model": MODEL,
        "code": code_version(),
        "date": datetime.now().date().isoformat(),
        "results": {},
    }
    if path.exists():
        saved = json.loads(path.read_text("utf-8"))
        if not args.report and saved["code"] != code_version():
            sys.exit("The code changed since this run started. Use a new name.")
    if not args.report:
        only = args.only.split(",") if args.only else None
        todo = [
            c
            for c in samples + extras
            if c.id not in saved["results"] and (only is None or c.id in only)
        ]
        run(todo, saved, path, args, scorer)
    print(write_report(args.name, saved, samples, extras, scorer))


def run(todo: list[Case], saved: dict, path: Path, args, scorer: Scorer) -> None:
    from app.main import create_app

    os.environ["GEMINI_MODELS"] = MODEL  # one model, so the numbers mean something
    os.environ["CHAT_TOTAL_PER_DAY"] = "100000"
    get_settings.cache_clear()
    paced = Paced(llm.get_llm(), args.per_minute)
    llm.get_llm = lambda: paced
    logging.disable(logging.INFO)

    started = time.monotonic()
    evening = datetime.now(ZoneInfo("Asia/Kolkata")).replace(
        hour=20, minute=0, second=0
    )

    def now() -> datetime:
        return evening + timedelta(seconds=time.monotonic() - started)

    def wait_for_room() -> None:
        # Wait between messages, not inside one, so it isn't counted as Genie's time.
        time.sleep(paced.room_in(6))

    with serve(create_app, now) as url:
        for case in todo:
            for attempt in range(4):
                if attempt:
                    print(f"{case.id}: Gemini unavailable, trying again in 65 s")
                    time.sleep(65)
                try:
                    talk = converse(url, case, wait_for_room)
                    break
                except Unavailable:
                    pass
            else:
                print("Gemini stays unavailable. Run the same command later to go on.")
                return
            delete_user(talk.pop("token"))
            saved["results"][case.id] = {**talk, "restarts": attempt}
            path.write_text(
                json.dumps(saved, ensure_ascii=False, indent=1), "utf-8", newline="\n"
            )
            ok, why = verdict(scorer, case, saved["results"][case.id])
            print(f"{case.id}: {'pass' if ok else why} [{paced.requests} requests]")
            if spent(saved) > args.max_cost:
                print(f"Stopped: over ${args.max_cost} at paid prices.")
                return


def spent(saved: dict) -> float:
    usage = [
        data
        for result in saved["results"].values()
        for turn in result["turns"]
        for kind, data in turn["events"]
        if kind == "done"
    ]
    tokens = [sum(u[k] for u in usage) for k in ("input_tokens", "output_tokens")]
    return sum(t * p for t, p in zip(tokens, PRICE, strict=True)) / 1e6


assert is_clear_yes(YES) and not is_clear_yes(YOU_CHOOSE)

if __name__ == "__main__":
    main()
