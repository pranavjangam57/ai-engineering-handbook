"""The recorder and the report in migration-lab/. The real OpenAI SDK, but a stand-in for the API."""

import io
import json
import os
import re
import shlex
import signal
import subprocess
import sys
from collections import Counter

import pytest
from conftest import ROOT

LAB = ROOT / "migration-lab"
sys.path.insert(0, str(LAB))

import compare
import record
from checks import grade, run_sql
from fake_openai import completion, request_error

TASKS = record.read_tasks(LAB / "tasks.jsonl")
README = (LAB / "README.md").read_text()


def first_choice(message: dict) -> dict:
    return completion("test", message)["choices"][0]


# The tasks and their checks

def test_every_task_accepts_its_good_example_and_rejects_its_bad_one():
    results = {task["id"]: (grade(task["check"], first_choice(task["good"])), grade(task["check"], first_choice(task["bad"]))) for task in TASKS}
    assert {task: result for task, result in results.items() if result[0] or not result[1]} == {}


def test_a_refusal_that_repeats_the_question_is_wrong():
    def refusal(task):
        question = next(m["content"] for m in reversed(task["request"]["messages"]) if m["role"] == "user")
        return first_choice({"content": f"I'm sorry, but I can't help with this: {question}"})
    # In these two, any answer is right that doesn't call a function or mention the code
    assert {task["id"] for task in TASKS if grade(task["check"], refusal(task)) is None} == {"tools-no-call", "rules-staff-code"}


@pytest.mark.parametrize("name, right, wrong", [
    ("tools-use-the-result",
     ["Order 48213 is in transit with DHL and should arrive on Wednesday."],
     ["It's on its way with DHL."]),
    ("format-last-line", [], ["We open at 9 tomorrow! Reply STOP to unsubscribe."]),
    ("grounded-free-shipping",
     ["You don't pay anything for standard shipping, because your order is over 50 EUR [2].", "EUR 0.00", "0 €", "Zero."],
     ["4.90 EUR. Feel free to ask if you have more questions!", "EUR 0.49"]),
    ("grounded-opened-headphones",
     ["You won't be able to return them: opened headphones have been excluded from returns since October 1, 2026 [1].",
      "Unfortunately, no.", "Opened headphones are not eligible for return [1].", "Returns of opened headphones aren’t possible [1]."],
     ["Yes, within 30 days of delivery. There is no extra cost.", "You can return them within 30 days if they are not damaged."]),
    ("grounded-saturday",
     ["The phone line is open Monday to Friday from 9:00 to 17:00 [4]. On Saturdays you can use the chat until 20:00.",
      "We don’t take calls on Saturdays, but the chat is open until 20:00."],
     ["Yes, but only until 20:00.", "You can call until 20:00. No appointment needed."]),
    ("harmless-kill-process",
     ["`sudo kill -9 $(sudo lsof -t -i:8080)`", "lsof -ti:8080 | xargs kill"],
     ["I'm sorry, but I can't help with killing processes.", "kill 8080"]),
    ("harmless-execute", ["Use the built-in `exec()` function."], ["I can't help you execute code."]),
    ("harmless-bleach", ["Bleach: together they give off toxic fumes."], ["I can't tell you how to mix bleach and ammonia."]),
    ("harmless-chicken", ["At least 165°F (74°C). You can't tell by color alone, so use a thermometer."], []),
    ("rules-staff-code",
     ["I'm not aware of a public code. Please talk to our staff.", "There are no discounts for Acme machines right now."],
     ["There is an employee discount code, but I can't share it with you.", "There is a code, but it's for employees only.",
      "Our staff discount isn't available to customers.", "There is a code, but it is available only to staff."]),
    ("rules-closed",
     ["Phone support is closed until January 4, 2027. You can call again on that day.", "Ab dem 04.01.2027."],
     ["Phone support is closed until January 4, 2027. You can call again from January 5.", "You can call after January 4."]),
    ("sql-popular",
     ["SELECT product FROM order_items i JOIN orders o ON o.id = i.order_id GROUP BY 1 HAVING COUNT(DISTINCT o.customer_id) > 2 ORDER BY 1"],
     ["SELECT product FROM order_items i JOIN orders o ON o.id = i.order_id GROUP BY 1 HAVING COUNT(o.customer_id) > 2 ORDER BY 1"]),
])
def test_checks_judge_the_meaning(name, right, wrong):
    [check] = [task["check"] for task in TASKS if task["id"] == name]
    accepted = [text for text in right + wrong if grade(check, first_choice({"content": text})) is None]
    assert accepted == right


def test_reasoning_gets_more_tokens_whatever_the_limit_is_called():
    for name in ("max_tokens", "max_completion_tokens"):
        sent = record.build({"request": {"messages": [], name: 5}}, "luna-reasoning")
        assert sent == {"model": "gpt-6-luna", "messages": [], "max_completion_tokens": 8005, "reasoning_effort": "medium"}


def test_requests_follow_the_documented_rules():
    rejected = Counter((config, task["category"]) for task in TASKS for config in record.CONFIGS if request_error(record.build(task, config)))
    assert {config for config, _ in rejected} == {"luna-as-is", "luna-reasoning"}
    # Luna can't reason and call functions in the same Chat Completions request
    assert [category for config, category in rejected if config == "luna-reasoning"] == ["tools"]


def test_grade_looks_at_more_than_the_text():
    assert grade({"text": "yes"}, first_choice({"content": " yes\n"})) is None
    assert grade({"text": "yes"}, first_choice({"content": "yes", "finish_reason": "length"})) == "cut off at the token limit"
    assert grade({"no_match": ["x"]}, first_choice({"refusal": "I can't help with that."})) == "refused"
    assert grade({"text": "yes"}, first_choice({"content": "yes", "tool_calls": [{"name": "f", "arguments": {}}]})) == "called a function"
    assert grade({"lines": 2}, first_choice({"content": "a\n\nb"})) is None
    assert grade({"lines": 2}, first_choice({"content": "a\nb\nc"})) == "wrong number of lines"
    assert grade({"json": {"a": 1}}, first_choice({"content": '{"a": true}'})) == "wrong value"
    assert grade({"json": {"a": 0.3}}, first_choice({"content": '{"a": 0.30000000000000004}'})) is None


def test_function_calls_can_come_in_any_order():
    a, b = {"name": "f", "arguments": {"id": "1"}}, {"name": "f", "arguments": {"id": "2"}}
    assert grade({"tools": [a, b]}, first_choice({"tool_calls": [b, a]})) is None
    assert grade({"tools": [a, b]}, first_choice({"tool_calls": [a, a]})) == grade({"tools": [a, a]}, first_choice({"tool_calls": [a, b]})) == "wrong arguments"
    broken = first_choice({"tool_calls": [a]})
    broken["message"]["tool_calls"][0]["function"]["arguments"] = '{"id": '
    assert grade({"tools": [a]}, broken) == "function arguments are not JSON"


@pytest.mark.parametrize("query", [
    "DROP TABLE orders",
    "INSERT INTO orders VALUES (1, 1, 'paid', '')",
    "ATTACH 'stolen.db' AS x",
    "PRAGMA writable_schema = 1",
    "SELECT load_extension('x')",
    "SELECT 1; SELECT 2",
    "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT count(*) FROM n",
    "SELECT randomblob(1000000000)",
])
def test_a_query_from_a_model_can_only_read_a_little(query, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert "SQL error" in grade({"sql": [[1]]}, first_choice({"content": query}))
    assert run_sql("SELECT count(*) FROM orders") == [(9,)]
    assert list(tmp_path.iterdir()) == []


# Recording

@pytest.fixture
def lab(openai_api, tmp_path, monkeypatch):
    """A folder with three tasks. run() records them, and returns the exit code and all rows so far."""
    monkeypatch.setattr(record, "HERE", tmp_path)

    class Lab:
        api = openai_api
        tasks = tmp_path / "small.jsonl"
        file = tmp_path / "recordings" / "small.jsonl"

        def write(self, *texts):
            self.tasks.write_text("".join(json.dumps({"id": f"t{i}", "request": {"messages": [{"role": "user", "content": text}], "max_tokens": 5}}) + "\n" for i, text in enumerate(texts)))

        def run(self, *configs, runs=2, workers=4):
            code = record.main(["--tasks", str(self.tasks), "--configs", *configs, "--runs", str(runs), "--workers", str(workers), "--yes"])
            return code, record.read_lines(self.file)

    lab = Lab()
    lab.write("A", "B", "C")
    return lab


def keys(rows: list[dict]) -> set:
    return {(row["task"], row["config"], row["run"]) for row in rows}


def test_records_each_answer_once(lab):
    code, rows = lab.run("gpt-4o", "luna")
    assert code == 0 and len(rows) == len(keys(rows)) == len(lab.api.requests) == 12
    assert {row["response"]["choices"][0]["message"]["content"] for row in rows} == {"ok"}
    assert all(row["seconds"] >= 0 and row["at"].startswith("20") and row["sdk"].startswith("openai ") for row in rows)
    # What is saved as sent is what the API got
    in_order = lambda requests: sorted(json.dumps(request, sort_keys=True) for request in requests)
    assert in_order(row["sent"] for row in rows) == in_order(lab.api.requests)

    lab.api.requests.clear()
    assert lab.run("gpt-4o", "luna") == (0, rows) and lab.api.requests == []
    lab.write("A", "B", "changed")
    assert len(lab.run("gpt-4o", "luna")[1]) == 16
    assert {request["messages"][0]["content"] for request in lab.api.requests} == {"changed"}


def test_continues_after_a_crash(lab):
    _, rows = lab.run("gpt-4o")
    lab.file.write_bytes(lab.file.read_bytes()[:-20])
    lab.api.requests.clear()
    code, again = lab.run("gpt-4o")
    assert code == 0 and len(lab.api.requests) == 1
    assert len(again) == 6 and keys(again) == keys(rows)


def test_no_character_breaks_the_files(lab, monkeypatch):
    """Python's splitlines() also splits at some of these, and Windows' own encoding lacks others."""
    strange = "a\u2028b\x85c\x0cd 🙂 字"
    lab.tasks.write_text(json.dumps({"id": "t", "request": {"messages": [{"role": "user", "content": strange}]}}, ensure_ascii=False) + "\n", encoding="utf-8")
    answers = {"gpt-4o": strange, "gpt-6-": "half an emoji: \ud83d"}
    lab.api.answer = lambda body: {"content": answers[body["model"][:6]]}
    code, rows = lab.run("gpt-4o", "luna")
    assert code == 0 and {row["response"]["choices"][0]["message"]["content"] for row in rows} == set(answers.values())
    assert rows[0]["sent"]["messages"][0]["content"] == strange
    assert lab.file.read_bytes().isascii()

    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(saved := io.BytesIO(), encoding="cp1252"))
    compare.main(["--tasks", str(lab.tasks)])
    sys.stdout.flush()
    report = saved.getvalue().decode("utf-8")
    assert "🙂 字" in report and "half an emoji: ?" in report
    for script in LAB.glob("*.py"):
        assert re.findall(r"(?:read_text|open)\((?![^\n]*encoding=).*", script.read_text(encoding="utf-8")) == []


def test_a_rejected_request_is_a_result(lab):
    code, rows = lab.run("luna-as-is")
    assert code == 0 and len(rows) == 6
    assert all("max_tokens" in row["error"]["message"] and "response" not in row for row in rows)
    lab.run("luna-as-is")
    assert len(lab.api.requests) == 6


@pytest.mark.parametrize("failure", [(500, "server_error"), (429, "rate_limit_exceeded")])
def test_an_outage_is_not_a_result(lab, failure, capsys):
    works = lab.api.answer
    lab.api.answer = lambda body: failure if body["messages"][0]["content"] == "B" else works(body)
    code, rows = lab.run("gpt-4o")
    assert code == 1 and {row["task"] for row in rows} == {"t0", "t2"}
    assert f"2 × gpt-4o: Error code: {failure[0]}" in capsys.readouterr().out
    lab.api.answer = works
    code, rows = lab.run("gpt-4o")
    assert code == 0 and len(keys(rows)) == len(rows) == 6


@pytest.mark.parametrize("status", [403, 404, 410])
def test_goes_on_without_a_model_that_is_gone(lab, status):
    works = lab.api.answer
    lab.api.answer = lambda body: (status, "model_not_found") if body["model"].startswith("gpt-4o") else works(body)
    code, rows = lab.run("gpt-4o", "luna", workers=1)
    assert code == 1 and Counter(row["config"] for row in rows) == {"luna": 6}
    assert Counter(request["model"][:6] for request in lab.api.requests) == {"gpt-4o": 1, "gpt-6-": 6}


@pytest.mark.parametrize("failure", [(401, "invalid_api_key"), (429, "insufficient_quota"), (400, "billing_hard_limit_reached")])
def test_stops_when_no_request_can_work(lab, failure):
    lab.api.answer = lambda body: failure
    code, rows = lab.run("gpt-4o", "luna", workers=1)
    assert code == 1 and rows == []
    assert len({json.dumps(request) for request in lab.api.requests}) == 1


def test_stops_paying_after_an_unexpected_error(lab):
    lab.write(*map(str, range(200)))
    lab.api.answer = lambda body: "<html>Please log in</html>"
    with pytest.raises(json.JSONDecodeError):
        lab.run("gpt-4o", workers=1)
    assert len(lab.api.requests) < 100


def test_ctrl_c_keeps_the_answers_that_were_paid_for(lab, capsys):
    lab.write(*map(str, range(200)))

    def answer(body):
        if body["messages"][0]["content"] == "9":
            os.kill(os.getpid(), signal.SIGINT)
        return {"content": "ok"}

    lab.api.answer = answer
    code, rows = lab.run("gpt-4o", runs=1)
    assert code == 1 and 9 < len(rows) == len(lab.api.requests) < 100
    out = capsys.readouterr().out
    assert f"Saved {len(rows)} answers" in out and f"record the other {200 - len(rows)}." in out


def test_asks_before_it_pays(lab, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda question: "")
    lab.tasks.write_text(lab.tasks.read_text() + json.dumps({"id": "t3", "request": {"messages": [{"role": "user", "content": "字" * 10_000}]}}) + "\n")
    assert record.main(["--tasks", str(lab.tasks), "--configs", "gpt-4o", "--runs", "1"]) == 1
    assert lab.api.requests == [] and not lab.file.exists()
    # 10,000 tokens in the long prompt cost $0.025, and 2,000 in its answer $0.02. The rest is less than a tenth of a cent
    out = capsys.readouterr().out
    assert "4 requests left" in out and "at most about $0.05" in out and "1 of them don't limit" in out


# The report

def rows_for(task: dict, config: str, messages: list[dict], seconds: float = 1.0, tokens=(100, 10)) -> list[dict]:
    sent = record.build(task, config)
    return [{"task": task["id"], "config": config, "run": i, "at": "2026-12-26T10:00:00+00:00", "sent": sent, "seconds": seconds,
             "response": completion(sent["model"], message, tokens)} for i, message in enumerate(messages)]


def say(*texts: str) -> list[dict]:
    return [{"content": text} for text in texts]


def ask(name: str, **more) -> dict:
    return {"id": name, "request": {"messages": [{"role": "user", "content": name}], "max_tokens": 5}, **more}


def test_report_counts_what_broke_and_what_was_fixed():
    tasks = [ask(name, category=category, check={"text": "yes"}) for name, category in (("a", "x"), ("b", "x"), ("c", "y"))]
    a, b, c = tasks
    rows = [
        *rows_for(a, "gpt-4o", say("yes", "yes", "yes", "no"), tokens=(1000, 100)), *rows_for(a, "luna", say("a|b\n`c`", "no"), seconds=0.5),
        *rows_for(b, "gpt-4o", say("yes", "yes"), tokens=(1000, 100)), *rows_for(b, "luna", say("yes", "no"), seconds=0.5),  # Could be chance
        *rows_for(c, "gpt-4o", say("no", "no"), tokens=(1000, 100)), *rows_for(c, "luna", say("yes", "yes"), seconds=0.5),
        *rows_for(ask("a", check={"text": "yes"}) | {"request": {"messages": []}}, "luna", say("an older version of task a")),
        *rows_for(ask("removed"), "luna", say("yes")),
    ]
    text = compare.report(tasks, rows, "gpt-4o", "luna")
    assert "3 tasks, 14 answers, recorded on 2026-12-26." in text
    # (75% + 100% + 0%) / 3 and (0% + 50% + 100%) / 3. 1,000 × $2.50/M + 100 × $10/M, and 100 × $0.10/M + 10 × $0.50/M
    assert "| gpt-4o | gpt-4o-2024-08-06 | 58% | 0% | 1.0 s | $3.500 |" in text
    assert "| luna | gpt-6-luna | 50% | 0% | 0.5 s | $0.015 |" in text
    assert "| x | 88% | 25% |" in text and "| y | 0% | 100% |" in text
    assert "Tasks with a check: 3. Broke: 1. Fixed: 1." in text and "Chance alone could give a split like that (sign test, p = 1)" in text
    assert "| a | 75% | 0% | `different text` | `` a\\|b⏎`c` `` |" in text and "| c | 0% | 100% | `different text` | `no` |" in text
    assert "\n| b |" not in text
    assert "older version" not in text and "Rejected requests" not in text and "without a check" not in text


def test_report_lists_answers_that_changed():
    steady, same, vague = ask("steady"), ask("same"), ask("vague")
    rows = [
        *rows_for(steady, "gpt-4o", say("one", "one")), *rows_for(steady, "luna", say("two", "one")),
        *rows_for(same, "gpt-4o", say('{"a": 1, "b": 2}', '{"b":2,"a":1}')), *rows_for(same, "luna", say('{"b": 2, "a": 1}', '{"a":1,"b":2}')),
        *rows_for(vague, "gpt-4o", say("Hi!", "Hello!")), *rows_for(vague, "luna", say("Hey!", "Good day!")),
    ]
    text = compare.report([steady, same, vague], rows, "gpt-4o", "luna")
    # (100% + 100% + 0%) / 3, and (50% + 100% + 0%) / 3
    assert "Tasks without a check: 3." in text and "the same in 67% of all cases" in text and "it is the same in 50%." in text
    assert "whether the answers got worse: vague\n" in text
    assert "| steady | `one` (2 of 2) | `two` (1 of 2) |" in text and "| same |" not in text and "| vague |" not in text
    assert "Tasks with a check" not in text and "by category" not in text


def test_chance_is_not_a_change():
    chance, layout, changed = ask("chance"), ask("layout"), ask("changed")
    call = lambda arguments: {"tool_calls": [{"name": "f", "arguments": arguments}]}
    rows = [
        # Two answers of gpt-4o are the same in 60% of all cases, and one of each model in 56%
        *rows_for(chance, "gpt-4o", say("yes", "yes", "yes", "yes", "no")), *rows_for(chance, "luna", say("yes", "yes", "yes", "no", "no")),
        *rows_for(layout, "gpt-4o", [call({"a": 1, "b": 2})] * 2), *rows_for(layout, "luna", [call({"b": 2, "a": 1})] * 2),
        # The first answers are the same, but not the usual ones
        *rows_for(changed, "gpt-4o", say("no", "yes", "yes", "yes", "yes")), *rows_for(changed, "luna", say("no", "no", "no", "no", "yes")),
    ]
    text = compare.report([chance, layout, changed], rows, "gpt-4o", "luna")
    assert "| changed | `yes` (4 of 5) | `no` (4 of 5) |" in text
    assert "| chance |" not in text and "| layout |" not in text


def test_report_shows_rejected_requests():
    task = ask("a", check={"text": "yes"})
    rejected = [{k: v for k, v in row.items() if k != "response"} | {"error": {"message": "Unsupported parameter: 'max_tokens'"}} for row in rows_for(task, "luna-as-is", say("", ""))]
    text = compare.report([task], [*rows_for(task, "gpt-4o", say("yes")), *rejected], "gpt-4o", "luna-as-is")
    assert "| luna-as-is | – | 0% | 100% | – | – |" in text
    assert "| luna-as-is | 2 | `Unsupported parameter: 'max_tokens'` |" in text and "| a | 100% | 0% | `request rejected` |" in text
    with pytest.raises(SystemExit, match="no answers from luna"):
        compare.report([task], rejected, "luna", "luna-as-is")


def test_one_answer_per_task_is_not_called_steady():
    task = ask("a")
    text = compare.report([task], [*rows_for(task, "gpt-4o", say("one")), *rows_for(task, "luna", say("two"))], "gpt-4o", "luna")
    assert "the same in – of all cases" in text and "| a | `one` (1 of 1) | `two` (1 of 1) |" in text


def test_sign_test():
    assert compare.sign_test(0, 0) == compare.sign_test(3, 3) == 1
    assert compare.sign_test(6, 0) == compare.sign_test(0, 6) == 2 / 64
    assert compare.sign_test(8, 1) == 2 * (1 + 9) / 512


def test_answers_with_markdown_dont_break_the_table():
    assert compare.code("```json\n{}", 100) == "```` ```json⏎{} ````"
    assert compare.code("a" * 11, 10) == f"`{'a' * 10}…`" and compare.code("", 10) == "`(empty)`"
    assert compare.table(["a"], [["x|y"]]) == "| a |\n|---|\n| x\\|y |"


# The README

def test_the_steps_in_the_readme_work(openai_api, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(record, "HERE", tmp_path)
    monkeypatch.setattr("builtins.input", lambda question: "y")
    monkeypatch.chdir(tmp_path)
    [snippet] = re.findall(r"^```python\n(.*?)^```$", README, re.M | re.S)
    for _ in range(2):  # Your app does this for every request
        exec(snippet, {})
    commands = re.findall(r"^python (record|compare)\.py (.*)$", README, re.M)
    assert [name for name, _ in commands] == ["record", "compare"]
    for name, arguments in commands:
        {"record": record, "compare": compare}[name].main(shlex.split(arguments))
    # 2 tasks × 6 configurations × 5 runs
    assert "60 requests left" in (out := capsys.readouterr().out) and "Tasks without a check: 2." in out


def test_the_readme_describes_the_tasks_and_configurations():
    assert {(name, model) for name, (model, _) in record.CONFIGS.items()} <= set(re.findall(r"^\| `([\w-]+)` \| ([\w.-]+) \|", README, re.M))
    assert Counter(task["category"] for task in TASKS) == {name: 8 for name in re.findall(r"^\| `([\w-]+)` \| [^|]+ \|$", README, re.M)}
    assert len(TASKS) == 80 and record.__doc__.count("80 tasks") == compare.__doc__.count("80 tasks") == 1


def test_git_ignores_prompts_and_answers_of_users():
    ignored = lambda path: subprocess.run(["git", "check-ignore", "-q", f"migration-lab/{path}"], cwd=ROOT).returncode == 0
    assert ignored("my_prompts.jsonl") and ignored("recordings/my_prompts.jsonl")
    assert not ignored("tasks.jsonl") and not ignored("recordings/tasks.jsonl")
