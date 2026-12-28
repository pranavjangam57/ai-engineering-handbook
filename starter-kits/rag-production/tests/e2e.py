"""
End-to-end test of the running stack: real Docker image, Qdrant server and models. Only the LLM is fake.

    docker compose -f docker-compose.yml -f tests/docker-compose.e2e.yml up --build --wait
    python tests/e2e.py
"""

import json
import re
import subprocess
from pathlib import Path

KIT = Path(__file__).parent.parent
GUIDES = KIT.parent.parent / "docs"
API = "http://localhost:8000"

# Question, and the guide that answers it. None: no guide does, so the API must say so.
# evaluate.py measures how good the search is. This only checks that it works through the API.
QUESTIONS = [
    ("How should I split documents into chunks for retrieval?", "rag/system-design.md"),
    ("What is indirect prompt injection?", "security/prompt-injection.md"),
    ("When should I use several agents instead of one?", "agents/architecture.md"),
    ("How do I use an LLM as a judge to score answers?", "evals/framework-design.md"),
    ("Which model is the cheapest for simple tasks?", "core-llm/model-comparison.md"),
    ("What is a good recipe for banana bread?", None),
    ("Who won the football world cup in 1998?", None),
    ("How do I change a flat tire?", None),
]


def run(command: str) -> dict:
    out = subprocess.run(["bash", "-c", command], cwd=KIT, capture_output=True, text=True, timeout=300)
    try:
        return json.loads(out.stdout)
    except json.JSONDecodeError:
        raise SystemExit(f"FAILED: {command}\n{out.stdout}\n{out.stderr}")


def post(path: str, body: dict) -> dict:
    data = json.dumps(body).replace("'", "'\\''")
    return run(f"curl -sS -X POST {API}{path} -H 'Content-Type: application/json' -d '{data}'")


def check(name: str, ok: bool, detail: object = ""):
    print("ok    " if ok else "FAILED", name, "" if ok else detail, flush=True)
    failures.append(name) if not ok else None


failures: list[str] = []

# 1. The README's own commands, word for word
readme = (KIT / "README.md").read_text()
ingest, query = re.findall(r"^curl (?:.*\\\n)+.*$", readme, re.M)
check("README: ingest", run(ingest).get("chunks_ingested") == 1)
answer = run(query)
check("README: query", "30 days" in answer.get("answer", ""), answer)
print("      score:", [s["score"] for s in answer["sources"]])
documented = json.loads(re.search(r'^\{\n  "answer".*?^\}$', readme, re.M | re.S).group())
check("README: response has the documented fields", documented.keys() == answer.keys(), answer.keys())

# 2. Retrieval on this handbook's guides
for guide in sorted({g for _, g in QUESTIONS if g}):
    result = post("/ingest", {
        "text": (GUIDES / guide).read_text(), "source": guide, "chunk_strategy": "markdown"})
    check(f"ingest {guide}", result.get("chunks_ingested", 0) > 5, result)

for question, guide in QUESTIONS:
    result = post("/query", {"question": question})
    found = [(s["source"], s["score"]) for s in result["sources"]]
    check(f"{question} -> {guide or 'not answered'}", guide in [source for source, _ in found] if guide else not found, found)

# 3. The container
exec_api = "docker compose exec -T api"
check("data survives a new Qdrant container", run(
    f"docker compose up -d --force-recreate --no-deps --wait qdrant >&2 && curl -sS {API}/health"
).get("total_chunks", 0) > 25)
private = '[".env", "my-docs", "questions.jsonl"]'
check("the image holds neither the API key nor your documents",
      run(f"{exec_api} python -c 'import os; print(sum(map(os.path.exists, {private})))'") == 0)
check("the API does not run as root", run(f"{exec_api} id -u") != 0)

if failures:
    raise SystemExit(f"\n{len(failures)} failed")
print("\nAll passed")
