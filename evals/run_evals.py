"""End-to-end evals: a scripted user talks to the real Genie over HTTP, and code judges the result.

    uv run python -m evals.run_evals                    # all 40 intents and the extra conversations
    uv run python -m evals.run_evals --only 1,4,5       # some of them
    uv run python -m evals.run_evals --base-url https://...  --parallel 4

Needs a running server. Works with a language model or without one. Writes evals/results/<model>.json and
.md, or no-model.* when no model answered.
"""

import argparse
import asyncio
import json
import math
import re
import statistics
import sys
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from evals.scoring import DATA, Json, Turn, Verdict, judge, utf8_console

HERE = Path(__file__).resolve().parent
MAX_TURNS = 7


async def send(http: httpx.AsyncClient, chat_id: str | None, text: str) -> tuple[str | None, Turn]:
    started = time.perf_counter()
    events: list[tuple[str, Json]] = []
    body = {"message": text, "session_id": chat_id}
    async with http.stream("POST", "/api/chat", json=body) as response:
        response.raise_for_status()
        name = ""
        async for line in response.aiter_lines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                events.append((name, json.loads(line[6:])))
    said = ""
    for name, data in events:
        if name == "text":
            said += data["delta"]
        elif name == "session":
            chat_id = data["id"]
        elif name == "retract":
            said = said[: -data["characters"]]
    return chat_id, Turn(text, said, events, round((time.perf_counter() - started) * 1000))


def next_message(case: Json, turns: list[Turn], script: list[str]) -> str | None:
    """What the scripted user says next. It is cooperative, brief and the same for every model."""
    last = turns[-1]
    if last.all("order") or last.all("error"):
        return None
    if script:
        return script.pop(0)
    if last.all("ask_again") or last.all("preview"):
        return "yes"
    if case["expect"].get("asks_clarifying_question") and len(turns) == 1:
        return "something south indian, you choose"
    if re.search(r"shall i (?:add (?:it|\d+)|do it anyway)", last.text, re.I):
        return "yes"
    if case["expect"].get("asks_again_above_2000"):
        return "ok, then 10 of the first one you suggested"
    return "ok, add your best suggestion that is safe for me"


async def run_case(base_url: str, case: Json) -> tuple[Json, list[Turn], Verdict]:
    async with httpx.AsyncClient(base_url=base_url, timeout=300) as http:
        response = await http.post("/api/eval/token", json=case["profile"])
        response.raise_for_status()
        http.headers["Authorization"] = f"Bearer {response.json()['token']}"
        chat_id: str | None = None
        turns: list[Turn] = []
        message: str | None = case["text"]
        script = list(case.get("then", []))
        while message and len(turns) < MAX_TURNS:
            chat_id, turn = await send(http, chat_id, message)
            turns.append(turn)
            message = next_message(case, turns, script)
    return case, turns, judge(case, turns)


def summarise(results: list[tuple[Json, list[Turn], Verdict]]) -> Json:
    usage = [[d for t in turns for d in t.all("done")] for _, turns, _ in results]
    turn_ms = sorted(t.ms for _, turns, _ in results for t in turns)
    model_ms = sorted(
        t.ms for _, turns, _ in results for t in turns if any(d["llm_calls"] for d in t.all("done"))
    )
    calls = [sum(d["tool_calls"] for d in one) for one in usage]
    cost = [sum(d["cost_usd"] for d in one) for one in usage]
    return {
        "model": next((d["model"] for one in usage for d in one if d["model"]), "no model"),
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "tasks": len(results),
        "succeeded": sum(v.success for _, _, v in results),
        "constraint_violations": sum(len(v.violations) for _, _, v in results),
        # Turns the built-in path finished because no model answered. In a model's run this must be 0, or the
        # model is being credited with work it did not do.
        "fallback_turns": sum(bool(d.get("fallback")) for one in usage for d in one),
        "average_tool_calls": round(statistics.mean(calls), 1),
        "average_turns": round(statistics.mean(len(t) for _, t, _ in results), 1),
        "reply_ms_p50": round(statistics.median(model_ms or turn_ms or [0])),
        "reply_ms_p95": (lambda samples: sorted(samples)[math.ceil(0.95 * len(samples)) - 1])(
            model_ms or turn_ms or [0]
        ),
        "average_tokens_in": round(statistics.mean(sum(d["tokens_in"] for d in one) for one in usage)),
        "average_tokens_out": round(statistics.mean(sum(d["tokens_out"] for d in one) for one in usage)),
        "average_cost_usd": round(statistics.mean(cost), 5),
    }


def write(results: list[tuple[Json, list[Turn], Verdict]], out: Path) -> Json:
    summary = summarise(results)
    name = re.sub(r"[^a-z0-9.]+", "-", summary["model"].lower())
    cases = [
        {
            "id": case["id"],
            "profile": case["profile"],
            **asdict(verdict),
            "tool_calls": [
                f"{e['name']} {json.dumps(e['arguments'], ensure_ascii=False)}"
                for t in turns
                for e in t.all("tool_start")
            ],
            "chat": [
                {
                    "user": t.said,
                    "genie": t.text,
                    "ms": t.ms,
                    "llm_calls": sum(d["llm_calls"] for d in t.all("done")),
                }
                for t in turns
            ],
        }
        for case, turns, verdict in results
    ]
    out.mkdir(exist_ok=True)
    (out / f"{name}.json").write_text(
        json.dumps({"summary": summary, "cases": cases}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
    )
    lines = [
        f"# Eval results: {summary['model']}",
        "",
        f"Run at {summary['run_at']}. Regenerate with `uv run python -m evals.run_evals`.",
        "",
        "| Measure | Value |",
        "| --- | --- |",
        f"| Task success | {summary['succeeded']} of {summary['tasks']} |",
        f"| Constraint violations | {summary['constraint_violations']} |",
        f"| Turns finished without a model answer | {summary['fallback_turns']} |",
        f"| Average tool calls per task | {summary['average_tool_calls']} |",
        f"| Average turns per task | {summary['average_turns']} |",
        f"| Reply time, median | {summary['reply_ms_p50'] / 1000:.1f} s |",
        f"| Reply time, 95th percentile | {summary['reply_ms_p95'] / 1000:.1f} s |",
        f"| Average input tokens per task | {summary['average_tokens_in']} |",
        f"| Average output tokens per task | {summary['average_tokens_out']} |",
        f"| Average model cost per task | ${summary['average_cost_usd']} |",
        "",
        "| Id | Request | Result | Why |",
        "| --- | --- | --- | --- |",
        *(
            f"| {c['id']} | {c['text']} | {'pass' if v.success else '**fail**'} | {v.reason} |"
            for c, _, v in results
        ),
        "",
    ]
    (out / f"{name}.md").write_text("\n".join(lines), encoding="utf-8")
    return summary


async def main() -> int:
    utf8_console()
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--only", help="comma-separated ids")
    parser.add_argument("--parallel", type=int, default=1, help="tasks at once; keep 1 for a local model")
    parser.add_argument("--out", type=Path, default=HERE / "results")
    options = parser.parse_args()

    cases: list[Json] = json.loads((DATA / "intents.json").read_text())
    cases += json.loads((HERE / "conversations.json").read_text())
    if options.only:
        wanted = set(options.only.split(","))
        cases = [c for c in cases if str(c["id"]) in wanted]

    gate = asyncio.Semaphore(options.parallel)
    finished: dict[str, Any] = {}

    async def one(case: Json) -> Any:
        async with gate:
            try:
                result = await run_case(options.base_url, case)
            except httpx.HTTPError as error:
                # A broken connection is a failed task. It must not hide the case or stop the run.
                result = case, [], Verdict(success=False, reason=f"connection failed: {error!r}")
            verdict = result[2]
            mark = "pass" if verdict.success else "FAIL"
            print(f"{mark} {case['id']!s:>4} {case['text'][:50]:50} {verdict.reason}", flush=True)
            finished[str(case["id"])] = result
            # Saved after every task, so a run that is stopped keeps its transcripts.
            write([finished[str(c["id"])] for c in cases if str(c["id"]) in finished], options.out)
            return result

    results = await asyncio.gather(*(one(c) for c in cases))
    print(json.dumps(write(results, options.out), indent=2))
    return 0 if all(v.success for _, _, v in results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
