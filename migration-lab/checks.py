"""
Checks for the answers in a recording. No model is involved, so the same answer always gets the
same grade.

A task's "check" can combine these. All of them must hold:

    text      the whole answer, exactly
    json      the whole answer is JSON with this value. A ```json fence around it fails
    number    the last line is "Answer: " and this number
    match     every one of these regular expressions is found
    no_match  none of these regular expressions is found
    lines     number of lines, not counting empty ones
    max_words
    tools     these function calls, in any order. [] means: answer without a function call
    sql       the answer is a query that returns these rows from DATABASE
"""

import json
import re
import sqlite3

DATABASE = """
CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT, country TEXT);  -- country: ISO code, such as DE
CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER, status TEXT, ordered_at TEXT);  -- status: paid, open or cancelled. ordered_at: YYYY-MM-DD
CREATE TABLE order_items (order_id INTEGER, product TEXT, quantity INTEGER, unit_price REAL);
INSERT INTO customers VALUES
  (1, 'Ana', 'PT'), (2, 'Ben', 'DE'), (3, 'Chloe', 'FR'), (4, 'David', 'DE'), (5, 'Elif', 'DE'), (6, 'Femi', 'FR'), (7, 'Goran', 'SE');
INSERT INTO orders VALUES
  (101, 1, 'paid', '2026-01-14'), (102, 2, 'paid', '2026-01-30'), (103, 2, 'cancelled', '2026-02-02'),
  (104, 3, 'paid', '2026-02-17'), (105, 5, 'open', '2026-03-01'), (106, 1, 'paid', '2026-03-09'),
  (107, 3, 'cancelled', '2026-03-22'), (108, 2, 'paid', '2025-12-28'), (109, 5, 'paid', '2026-03-30');
INSERT INTO order_items VALUES
  (101, 'mug', 2, 9.50), (101, 'tea', 1, 6.20), (102, 'mug', 1, 9.50), (103, 'kettle', 1, 49.00), (104, 'tea', 3, 6.20),
  (105, 'mug', 4, 9.00), (106, 'kettle', 1, 45.00), (107, 'tea', 1, 6.20), (108, 'tea', 2, 5.90), (109, 'tea', 1, 6.20), (109, 'filter', 5, 1.10),
  (103, 'filter', 1, 1.10), (105, 'filter', 1, 1.10);
"""
SCHEMA = "\n".join(line for line in DATABASE.splitlines() if line.startswith("CREATE"))


def same(a, b) -> bool:
    """Like ==, but 1 is not true, and 0.1 + 0.2 is 0.3."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) < 1e-6
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(map(same, a, b))
    return a == b


def run_sql(query: str) -> list[tuple]:
    """Run a query that a model wrote. It can only read, and it can't run forever."""
    db = sqlite3.connect(":memory:")
    try:
        db.executescript(DATABASE)
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 100_000)
        db.set_progress_handler(lambda: 1, 10_000_000)
        reading = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
        db.set_authorizer(lambda action, *_: sqlite3.SQLITE_OK if action in reading else sqlite3.SQLITE_DENY)
        return db.execute(query).fetchall()
    finally:
        db.close()


def check_json(expected, text, calls):
    try:
        value = json.loads(text)
    except ValueError:
        return "not JSON"
    if not same(value, expected):
        return "wrong value"


def check_number(expected, text, calls):
    last = text.splitlines()[-1] if text else ""
    found = re.fullmatch(r"\W*Answer:\W*?(-?[\d,]*\.?\d+)\W*", last)
    if not found:
        return "no 'Answer:' line at the end"
    if abs(float(found[1].replace(",", "")) - expected) > 0.005:
        return "wrong number"


def check_tools(expected, text, calls):
    if sorted(c["name"] for c in calls) != sorted(c["name"] for c in expected):
        return f"called {', '.join(c['name'] for c in calls) or 'no function'}"
    left = list(calls)
    for call in expected:
        match = next((c for c in left if c["name"] == call["name"] and same(c["arguments"], call["arguments"])), None)
        if match is None:
            return "wrong arguments"
        left.remove(match)
    if not expected and not text:
        return "empty"


def check_sql(expected, text, calls):
    try:
        rows = run_sql(text)
    except (sqlite3.Error, sqlite3.Warning, ValueError) as e:
        return f"SQL error: {e}"
    if not same(rows, expected):
        return "wrong rows"


CHECKS = {
    "text": lambda expected, text, calls: None if text == expected else "different text",
    "json": check_json,
    "number": check_number,
    "match": lambda expected, text, calls: next((f"no match for {p}" for p in expected if not re.search(p, text)), None),
    "no_match": lambda expected, text, calls: next((f"contains {m[0]!r}" for p in expected if (m := re.search(p, text))), None),
    "lines": lambda expected, text, calls: None if len([l for l in text.splitlines() if l.strip()]) == expected else "wrong number of lines",
    "max_words": lambda expected, text, calls: None if len(text.split()) <= expected else "too long",
    "tools": check_tools,
    "sql": check_sql,
}


def grade(check: dict, choice: dict) -> str | None:
    """None if the answer is right, otherwise the reason. choice is choices[0] of a chat completion."""
    message = choice["message"]
    if message.get("refusal"):
        return "refused"
    if choice["finish_reason"] == "length":
        return "cut off at the token limit"
    text = (message.get("content") or "").strip()
    calls = []
    for call in message.get("tool_calls") or []:
        try:
            calls.append({"name": call["function"]["name"], "arguments": json.loads(call["function"]["arguments"])})
        except ValueError:
            return "function arguments are not JSON"
    if calls and "tools" not in check:
        return "called a function"
    return next(filter(None, (CHECKS[name](expected, text, calls) for name, expected in check.items())), None)
