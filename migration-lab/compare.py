"""
Compares two models in a recording, and prints a report in Markdown.

    python compare.py                                        # gpt-4o and luna, on the 80 tasks
    python compare.py --tasks my_prompts.jsonl --new luna-reasoning
"""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from itertools import combinations, product
from math import comb
from pathlib import Path
from statistics import mean, median

from checks import grade
from record import CONFIGS, HERE, build, price, read_lines, read_tasks, recording_of


def problem(task: dict, row: dict) -> str | None:
    """None if the answer is right. A rejected request is wrong, because your user gets no answer."""
    return "request rejected" if "error" in row else grade(task["check"], row["response"]["choices"][0])


def one_layout(text: str) -> str:
    """If it's JSON, spaces and the order of the keys don't make a difference."""
    try:
        return json.dumps(json.loads(text), sort_keys=True, ensure_ascii=False)
    except ValueError:
        return text


def answer(row: dict) -> str:
    """The answer as text."""
    if "error" in row:
        return f"(rejected: {row['error']['message']})"
    message = row["response"]["choices"][0]["message"]
    if calls := message.get("tool_calls"):
        return " + ".join(sorted(f"{c['function']['name']}({one_layout(c['function']['arguments'])})" for c in calls))
    return one_layout((message.get("content") or message.get("refusal") or "").strip())


def cost(row: dict) -> float:
    """In dollars, without the discount for cached input."""
    per_input, per_output = price(row["sent"]["model"])
    usage = row["response"]["usage"]
    return usage["prompt_tokens"] * per_input + usage["completion_tokens"] * per_output


def percent(shares) -> str:
    shares = list(shares)
    return f"{mean(shares):.0%}" if shares else "–"


def code(text: str, length: int) -> str:
    """Inline code for a table, also if the text has backticks itself."""
    text = (text[:length] + "…" if len(text) > length else text).replace("\n", "⏎") or "(empty)"
    longest = max(map(len, re.findall("`+", text)), default=0)
    fence = "`" * (longest + 1)
    return f"{fence} {text} {fence}" if longest else f"`{text}`"


def table(header: list, rows: list[list]) -> str:
    def line(cells):
        return "| " + " | ".join(str(cell).replace("|", "\\|") for cell in cells) + " |"
    return "\n".join([line(header), "|" + "---|" * len(header), *map(line, rows)])


def usual(texts: list[str], but_not: str | None = None) -> tuple[str, str]:
    """The most common text, for the table and for comparing."""
    text, count = Counter(t for t in texts if t != but_not).most_common(1)[0]
    return text, f"{code(text, 300)} ({count} of {len(texts)})"


def sign_test(broke: int, fixed: int) -> float:
    """How often chance alone gives a split at least this uneven, if breaking and fixing were equally likely."""
    n, k = broke + fixed, min(broke, fixed)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2**n)


def report(tasks: list[dict], rows: list[dict], old: str, new: str) -> str:
    by_id = {task["id"]: task for task in tasks}
    answers = defaultdict(lambda: defaultdict(list))  # config, task id: rows
    for row in rows:
        # Leaves out the answers to a task that was changed or removed since
        if row["task"] in by_id and row["config"] in CONFIGS and row["sent"] == build(by_id[row["task"]], row["config"]):
            answers[row["config"]][row["task"]].append(row)
    configs = [c for c in CONFIGS if c in answers]
    for config in (old, new):
        if config not in answers:
            raise SystemExit(f"This recording has no answers from {config}")

    # For every task with a check: the share of its answers that are right
    right = {c: {t: mean(problem(by_id[t], r) is None for r in runs) for t, runs in answers[c].items() if "check" in by_id[t]} for c in configs}

    used = {c: [row for runs in answers[c].values() for row in runs] for c in configs}
    days = sorted(row["at"][:10] for c in configs for row in used[c])
    when = f"on {days[0]}" if days[0] == days[-1] else f"from {days[0]} to {days[-1]}"
    out = [f"{len({row['task'] for c in configs for row in used[c]})} tasks, {len(days):,} answers, recorded {when}."]

    summary = []
    for c in configs:
        ok = [row for row in used[c] if "response" in row]
        summary.append([
            c,
            ", ".join(sorted({row["response"]["model"] for row in ok})) or "–",
            percent(right[c].values()),
            f"{1 - len(ok) / len(used[c]):.0%}",
            f"{median(row['seconds'] for row in ok):.1f} s" if ok else "–",
            f"${1000 * mean(map(cost, ok)):.3f}" if ok else "–",
        ])
    out += ["", table(["Configuration", "Model that answered", "Right", "Rejected", "Median time", "Cost of 1,000"], summary)]

    categories = list(dict.fromkeys(task["category"] for task in tasks if "check" in task and "category" in task))
    if categories:
        out += ["", "### Right answers by category", "", table(["Category", *configs], [
            [category, *(percent(share for t, share in right[c].items() if by_id[t].get("category") == category) for c in configs)]
            for category in categories])]

    out += ["", f"### From {old} to {new}"]
    checked = [t for t in right[old] if t in right[new]]
    if checked:
        broke = [t for t in checked if right[old][t] - right[new][t] > 0.5]
        fixed = [t for t in checked if right[new][t] - right[old][t] > 0.5]
        chance = sign_test(len(broke), len(fixed))
        out += ["", f"Tasks with a check: {len(checked)}. Broke: {len(broke)}. Fixed: {len(fixed)}. "
                    f"A task broke if its share of right answers fell by more than 50 points, for example from 5 of 5 to 2 of 5. "
                    f"{'Chance alone rarely gives' if chance < 0.05 else 'Chance alone could give'} a split like that (sign test, p = {chance:.2g})."]
        for title, names, wrong in (("Broke", broke, new), ("Fixed", fixed, old)):
            details = []
            for t in names:
                bad = [r for r in answers[wrong][t] if problem(by_id[t], r)]
                reason = Counter(problem(by_id[t], r) for r in bad).most_common(1)[0][0]
                example = next(r for r in bad if problem(by_id[t], r) == reason)
                details.append([t, f"{right[old][t]:.0%}", f"{right[new][t]:.0%}", code(reason, 60), code(answer(example), 100)])
            if details:
                out += ["", table([title, old, new, "Problem", f"For example, from {wrong}"], details)]

    unchecked = [t for t in answers[old] if "check" not in by_id[t] and t in answers[new]]
    if unchecked:
        texts = {c: {t: [answer(r) for r in answers[c][t]] for t in unchecked} for c in (old, new)}
        # Share of pairs with the same text: between two answers from the old model, and between old and new
        steady = {t: mean(a == b for a, b in combinations(texts[old][t], 2)) for t in unchecked if len(texts[old][t]) > 1}
        kept = {t: mean(a == b for a, b in product(texts[old][t], texts[new][t])) for t in unchecked}
        out += ["", f"Tasks without a check: {len(unchecked)}. If you ask {old} twice, the text is the same in {percent(steady.values())} of all cases. "
                    f"If you ask {old} and then {new}, it is the same in {percent(kept.values())}."]
        # Chance alone makes small differences between two shares of so few answers
        margin = 0.2
        if vague := [t for t in steady if steady[t] <= margin]:
            out += ["", f"{old} hardly ever gives the same text twice for these, so only a check can tell you whether the answers got worse: {', '.join(vague)}"]
        changed = sorted((t for t in unchecked if kept[t] < steady.get(t, 1) - margin), key=lambda t: kept[t] - steady.get(t, 1))
        if changed:
            listed = []
            for t in changed:
                text, shown = usual(texts[old][t])
                listed.append([t, shown, usual(texts[new][t], but_not=text)[1]])
            out += ["", f"Read these yourself. {new} gives {old}'s answer clearly less often than {old} does. The most common answers:", "",
                    table(["Task", old, new], listed)]

    rejected = Counter((c, row["error"]["message"]) for c in configs for row in used[c] if "error" in row)
    if rejected:
        out += ["", "### Rejected requests", "", table(["Configuration", "Requests", "Message"], [[c, n, code(message, 300)] for (c, message), n in rejected.most_common()])]
    return "\n".join(out)


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tasks", type=Path, default=HERE / "tasks.jsonl")
    parser.add_argument("--old", choices=CONFIGS, default="gpt-4o")
    parser.add_argument("--new", choices=CONFIGS, default="luna")
    args = parser.parse_args(arguments)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # For Windows, when you save the report with >
    print(report(read_tasks(args.tasks), read_lines(recording_of(args.tasks)), args.old, args.new))


if __name__ == "__main__":
    main()
