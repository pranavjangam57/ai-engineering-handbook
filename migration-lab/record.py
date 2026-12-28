"""
Records what models answer to a set of requests, so that you still have the answers when a model is gone.

    pip install openai
    export OPENAI_API_KEY=...
    python record.py                           # the 80 tasks in tasks.jsonl
    python record.py --tasks my_prompts.jsonl  # your own requests

Shows the number of requests and what they can cost, and asks before it sends anything. Every
answer is saved as it arrives, in recordings/. Run the same command again to continue: a request
that has an answer isn't sent twice.
"""

import argparse
import json
import re
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
PRICES = json.loads((HERE.parent / "docs/core-llm/models.json").read_text(encoding="utf-8"))["models"]
NO_LIMIT = 2000  # Tokens to expect from a request without max_tokens
OUT_OF_MONEY = ("insufficient_quota", "billing_hard_limit_reached")


def as_is(request: dict) -> dict:
    return request


def adapted(request: dict) -> dict:
    """The smallest change that GPT-6 Luna needs. Without reasoning, it still accepts temperature and tools."""
    request = {**request, "reasoning_effort": "none"}
    if "max_tokens" in request:
        request["max_completion_tokens"] = request.pop("max_tokens")
    return request


def reasoning(request: dict) -> dict:
    """With reasoning, the sampling settings have to go, and the limit needs room for the reasoning."""
    request = {k: v for k, v in request.items() if k not in ("temperature", "top_p", "logprobs", "top_logprobs")}
    if tokens := request.pop("max_tokens", None) or request.get("max_completion_tokens"):
        request["max_completion_tokens"] = tokens + 8000
    return {**request, "reasoning_effort": "medium"}


CONFIGS = {  # name: (model, change to a request that was written for GPT-4o)
    "gpt-4o": ("gpt-4o-2024-08-06", as_is),
    "gpt-4o-nov": ("gpt-4o-2024-11-20", as_is),
    "gpt-4o-mini": ("gpt-4o-mini-2024-07-18", as_is),
    "luna-as-is": ("gpt-6-luna", as_is),
    "luna": ("gpt-6-luna", adapted),
    "luna-reasoning": ("gpt-6-luna", reasoning),
}


def lines(path: Path) -> list[str]:
    """splitlines() would also split at characters that JSON allows inside a line, such as U+2028."""
    return path.read_text(encoding="utf-8").split("\n")


def read_lines(path: Path) -> list[dict]:
    """The objects in a JSONL file. Skips a line that was cut off when the program was stopped."""
    rows = []
    for line in lines(path) if path.exists() else []:
        try:
            rows.append(json.loads(line))
        except ValueError:
            pass
    return rows


def read_tasks(path: Path) -> list[dict]:
    tasks = [json.loads(line) for line in lines(path) if line.strip()]
    if len({task["id"] for task in tasks}) != len(tasks):
        raise SystemExit(f"{path}: every task needs its own id")
    return tasks


def recording_of(tasks_path: Path) -> Path:
    return HERE / "recordings" / f"{tasks_path.stem}.jsonl"


def build(task: dict, config: str) -> dict:
    """The request that goes to the API. Streaming changes how an answer arrives, not the answer."""
    model, change = CONFIGS[config]
    request = {k: v for k, v in task["request"].items() if k not in ("model", "stream", "stream_options")}
    return {"model": model, **change(request)}


def price(model: str) -> tuple[float, float]:
    """Dollars per input token and per output token."""
    name = re.sub(r"-\d{4}-\d{2}-\d{2}$", "", model)
    if name not in PRICES:
        raise SystemExit(f"Add the price of {name} to docs/core-llm/models.json")
    return PRICES[name]["input"] / 1e6, PRICES[name]["output"] / 1e6


def limit(request: dict) -> int | None:
    return request.get("max_completion_tokens") or request.get("max_tokens")


def highest_cost(request: dict) -> float:
    """In dollars. Most tokens are longer than 3 bytes, in any language, so this rounds up."""
    per_input, per_output = price(request["model"])
    return len(json.dumps(request, ensure_ascii=False).encode()) / 3 * per_input + (limit(request) or NO_LIMIT) * per_output


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tasks", type=Path, default=HERE / "tasks.jsonl")
    parser.add_argument("--configs", nargs="+", choices=CONFIGS, default=list(CONFIGS), metavar="NAME", help=", ".join(CONFIGS))
    parser.add_argument("--runs", type=int, default=5, help="answers to record for each request (default: 5)")
    parser.add_argument("--workers", type=int, default=8, help="requests at the same time (default: 8)")
    parser.add_argument("--yes", action="store_true", help="send without asking")
    args = parser.parse_args(arguments)

    tasks, out = read_tasks(args.tasks), recording_of(args.tasks)
    before = read_lines(out)
    done = {(row["task"], row["config"], row["run"], json.dumps(row["sent"], sort_keys=True)) for row in before}
    # One round over all models at a time, so that a slow hour at OpenAI doesn't hit only one of them
    jobs = [
        (task["id"], config, run, sent)
        for run in range(args.runs) for task in tasks for config in args.configs
        if (task["id"], config, run, json.dumps(sent := build(task, config), sort_keys=True)) not in done
    ]
    print(f"{len(tasks)} tasks × {len(args.configs)} configurations × {args.runs} runs. {len(jobs):,} requests left to send.")
    if not jobs:
        return 0
    print(f"They cost at most about ${sum(highest_cost(sent) for *_, sent in jobs):.2f}.")
    if unlimited := sum(limit(sent) is None for *_, sent in jobs):
        print(f"{unlimited:,} of them don't limit the length of the answer. This assumes {NO_LIMIT:,} tokens for those.")
    if not args.yes and input("Send them? [y/N] ").strip().lower() != "y":
        return 1

    import openai  # Here, so that compare.py works without it

    client = openai.OpenAI(max_retries=6, timeout=120)
    out.parent.mkdir(exist_ok=True)
    cut_off = out.exists() and not out.read_bytes().endswith(b"\n")
    saving, stop, skip = threading.Lock(), threading.Event(), set()

    def send(job) -> str | None:
        """Record one answer. Returns the problem if that isn't possible."""
        task, config, run, sent = job
        if stop.is_set() or config in skip:
            return "not sent after that"
        row = {"task": task, "config": config, "run": run, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "sdk": f"openai {openai.__version__}", "sent": sent}
        body = {k: v for k, v in sent.items() if k not in ("model", "messages")}
        try:
            raw = client.chat.completions.with_raw_response.create(model=sent["model"], messages=sent["messages"], extra_body=body)
            row |= {"seconds": round(raw.elapsed.total_seconds(), 3), "response": json.loads(raw.text)}
        except openai.APIError as e:
            if isinstance(e, openai.BadRequestError) and e.code not in OUT_OF_MONEY:
                # The model rejects this request. That is a result too
                row["error"] = e.body if isinstance(e.body, dict) else {"message": e.message}
            else:
                # This says nothing about the model, so it isn't saved, and the next start tries again
                if isinstance(e, openai.AuthenticationError) or e.code in OUT_OF_MONEY:
                    stop.set()
                elif getattr(e, "status_code", None) in (403, 404, 410):  # The model is gone, or not for you
                    skip.add(config)
                return f"{config}: {e.message}"
        with saving:
            file.write(json.dumps(row) + "\n")
            file.flush()

    problems = Counter()
    with out.open("a", encoding="utf-8") as file, ThreadPoolExecutor(args.workers) as pool:
        if cut_off:
            file.write("\n")
        try:
            for number, problem in enumerate(pool.map(send, jobs), 1):
                if problem:
                    problems[problem] += 1
                if number % 100 == 0:
                    print(f"{number:,} of {len(jobs):,}")
        except KeyboardInterrupt:
            print("Stopping. The answers that are on their way will still be saved.")

    saved = len(read_lines(out)) - len(before)
    print(f"Saved {saved:,} answers in {out}")
    for problem, count in problems.items():
        print(f"  {count:,} × {problem}")
    if saved < len(jobs):
        print(f"Run the same command again to record the other {len(jobs) - saved:,}.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
