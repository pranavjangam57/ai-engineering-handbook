"""
Checks model names, prices and shutdown dates against docs/core-llm/models.json.

The weekly run also sets CHECK_AGE=1: then a price that nobody has looked at for 90 days, or a
model that shuts down within 60 days, fails too.
"""

import json
import os
import re
import subprocess
from contextlib import redirect_stdout
from datetime import date, timedelta
from io import StringIO

import pytest
from conftest import ROOT, Guide

DATA = json.loads((ROOT / "docs/core-llm/models.json").read_text())
MODELS = DATA["models"]
GUIDE = Guide("core-llm/model-comparison.md")
TODAY = date.today()

MODEL_ID = re.compile(r"\b(?:claude|gpt|gemini)-[a-z0-9][a-z0-9.-]*[a-z0-9]")
NOT_A_MODEL = {"claude-cookbooks", "claude-code", "gemini-api"}


def files_with_models() -> list[str]:
    files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    # The migration lab compares a model that shuts down with its replacement
    return [f for f in files if f.endswith((".md", ".py", ".yml", ".example")) and (ROOT / f).exists()
            and not f.startswith(("tests/", "migration-lab/"))]


@pytest.mark.parametrize("path", files_with_models())
def test_named_models_are_known_and_running(path):
    for line in (ROOT / path).read_text().splitlines():
        for model in set(MODEL_ID.findall(line)) - NOT_A_MODEL:
            assert model in MODELS, f"{model}: add it to docs/core-llm/models.json, or fix the name"
            shutdown = MODELS[model]["shutdown"]
            assert not shutdown or date.fromisoformat(shutdown) > TODAY, f"{model} was shut down on {shutdown}"


def test_price_table():
    rows = re.findall(r"^\| ([123]) \| (.+?) \| `(.+?)` \| \$([\d.]+) \| \$([\d.]+) \| (.+?) \|$", GUIDE.text, re.M)
    assert len(rows) == 9
    for tier, name, model, price_in, price_out, longer in rows:
        known = MODELS[model]
        assert (int(tier), name, float(price_in), float(price_out)) == (
            known["tier"], known["name"], known["input"], known["output"])
        limit = re.match(r"Over (\d+)K tokens", longer)
        assert known["max_prompt"] == (int(limit[1]) * 1000 if limit else 1_000_000)
    checked = date.fromisoformat(DATA["checked"])
    assert GUIDE.text.count(f"{checked:%B} {checked.day}, {checked.year}") == 2


def run_and_capture(marker: str) -> tuple[dict, str]:
    out = StringIO()
    with redirect_stdout(out):
        names = GUIDE.run(marker)
    return names, out.getvalue()


def documented_output(marker: str) -> str:
    [block] = [b for b in GUIDE.blocks if marker in b]
    return "".join(line.removeprefix("# ") + "\n" for line in block.split("# Output:\n")[1].splitlines())


def test_cost_calculator():
    names, printed = run_and_capture("def estimate_monthly_cost")
    assert printed == documented_output("def estimate_monthly_cost")

    estimate = names["estimate_monthly_cost"]
    priced = re.findall(r'^ +"(.+?)": +\(', GUIDE.text, re.M)
    assert len(priced) == 9
    for model in priced:
        known = MODELS[model]
        result = estimate(1000, 1000, 1000, model)  # 30M tokens a month each way
        assert result["monthly_input_cost"] == f"${30 * known['input']:,.2f}"
        assert result["monthly_output_cost"] == f"${30 * known['output']:,.2f}"
        with pytest.raises(ValueError):  # Longer prompts can cost more: no answer beats a wrong one
            estimate(1, known["max_prompt"] + 1, 1, model)


def test_routing_and_self_hosting_claims():
    opus, haiku = MODELS["claude-opus-5-6"], MODELS["claude-haiku-5-5"]

    def request_cost(model):
        return (500 * model["input"] + 300 * model["output"]) / 1_000_000

    saving = 0.7 * (1 - request_cost(haiku) / request_cost(opus))
    assert f"moving 70% of your requests from Claude Opus 5.6 to Claude Haiku 5.5 cuts the bill by {saving:.0%}" in GUIDE.text

    _, printed = run_and_capture("def self_hosting_cost")
    assert printed == documented_output("def self_hosting_cost")
    requests = 5600 / request_cost(haiku)
    assert f"{requests / 1e6:.0f} million requests" in GUIDE.text
    assert f"or {requests / 30 / 86400:.0f} every second" in GUIDE.text


def test_gpu_memory_table():
    rows = re.findall(r"^ *\| (\d+)B \| (\d+) GB \| (\d+) GB \| (\d+) GB \|$", GUIDE.text, re.M)
    assert len(rows) == 4
    for params, *memory in rows:
        assert [round(int(params) * size * 1.2) for size in (2, 1, 0.5)] == [int(m) for m in memory]


@pytest.mark.skipif(not os.getenv("CHECK_AGE"), reason="only in the weekly run")
def test_nothing_is_about_to_go_stale():
    checked = date.fromisoformat(DATA["checked"])
    assert TODAY - checked < timedelta(days=90), "Check the prices in models.json again, and update 'checked'"
    soon = [f"{m} on {known['shutdown']}" for m, known in MODELS.items()
            if known["shutdown"] and date.fromisoformat(known["shutdown"]) - TODAY < timedelta(days=60)
            # The guide warns about this one. Once it is gone, that warning is old news
            and not (m.startswith("gpt-4o") and TODAY < date.fromisoformat(known["shutdown"]))]
    assert not soon, f"Gone or shutting down soon, so update the guides and migration-lab/README.md: {soon}"
