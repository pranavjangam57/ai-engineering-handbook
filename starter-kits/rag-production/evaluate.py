"""
evaluate.py — Does the search find the right text? Measure it on your own documents.

    docker compose run --rm -v "$PWD/my-docs:/docs:ro" -v "$PWD/questions.jsonl:/questions.jsonl:ro" \\
        api python evaluate.py /docs /questions.jsonl

The documents are .md and .txt files. questions.jsonl has one question per line:

    {"question": "How long do customers have to return a product?", "passages": ["within 30 days of delivery"]}
    {"question": "Do you ship to Mars?", "passages": []}

passages are texts from your documents that answer the question, word for word. One of them has to
be found, in one piece, so keep them short. Leave the list empty if your documents don't answer it.

It calls no LLM and costs nothing. It has its own database, so it doesn't touch what you ingested.
"""

import argparse
import json
import logging
import time
import warnings
from pathlib import Path

from fastapi import HTTPException
from pydantic import ValidationError
from qdrant_client import QdrantClient

import main
from src.models import IngestRequest
from src.rag import RAGPipeline


def flat(text: str) -> str:
    """The text without line breaks, so that they don't matter when looking for a passage."""
    return " ".join(text.split())


def position(chunks: list[dict], passages: list[str]) -> int | None:
    """The position of the first chunk that has one of the passages. 1 is the top."""
    return next((i for i, chunk in enumerate(chunks, 1) if any(flat(p) in flat(chunk["text"]) for p in passages)), None)


def evaluate(rag: RAGPipeline, docs: Path, questions: list[dict]) -> tuple[str, float]:
    """Returns the report, and the share of answers that the LLM gets."""
    if not any(q["passages"] for q in questions):
        raise SystemExit("At least one question needs a passage that answers it")
    main.rag, texts, skipped = rag, {}, []
    for path in sorted(p for p in docs.rglob("*") if p.is_file() and p.suffix.lower() in (".md", ".txt")):
        source, text = str(path.relative_to(docs)), path.read_text(encoding="utf-8", errors="replace")
        try:
            main.store(IngestRequest(text=text, source=source, chunk_strategy="markdown" if path.suffix.lower() == ".md" else "token"))
            texts[source] = flat(text)
        except (HTTPException, ValidationError) as e:  # The API refuses it too, for example because it's empty
            skipped.append(f"Skipped {source}: {e.detail if isinstance(e, HTTPException) else e.errors()[0]['msg']}")
    if not texts:
        raise SystemExit("\n".join(["No .md or .txt document to search", *skipped]))
    for passage in (p for q in questions for p in q["passages"]):
        if not any(flat(passage) in text for text in texts.values()):
            raise SystemExit(f"No document has this passage: {passage}")

    seconds = 0.0
    for q in questions:
        candidates = rag.retrieve(q["question"])
        q["score"] = candidates[0]["score"]
        if q["passages"]:
            start = time.perf_counter()
            ranked = rag.rerank(q["question"], candidates, len(candidates))
            seconds += time.perf_counter() - start
            q["before"], q["after"] = position(candidates, q["passages"]), position(ranked, q["passages"])

    answerable, others, k = [q for q in questions if q["passages"]], [q for q in questions if not q["passages"]], rag.top_k_rerank
    limits = sorted({min(n, rag.top_k_retrieval) for n in (1, 3, k, 10, rag.top_k_retrieval)})
    within = lambda order, limit: sum(q[order] is not None and q[order] <= limit for q in answerable) / len(answerable)
    row = lambda name, order: f"| {name} | {' | '.join(f'{within(order, n):.0%}' for n in limits)} |"
    out = [
        *skipped,
        f"{len(texts)} documents, {rag.collection_stats()['total_chunks']} chunks. {len(answerable)} questions that they answer, {len(others)} that they don't.",
        "",
        f"How often the answer is among the first chunks. The LLM gets the first {k} (TOP_K_RERANK):",
        "",
        f"| Chunks | {' | '.join(map(str, limits))} |",
        "|---" * (len(limits) + 1) + "|",
        row(rag.embedding_model, "before"),
        row(f"+ {rag.reranker_model} ({1000 * seconds / len(answerable):.0f} ms)", "after"),
        "",
    ]
    for q in answerable:
        if q["after"] is None or q["after"] > k:
            before, after = (q[order] or f"not in the first {rag.top_k_retrieval}" for order in ("before", "after"))
            out.append(f"- Missed: {q['question']} Position before re-ranking: {before}, after: {after}")

    share = lambda group, threshold: f"{sum(q['score'] >= threshold for q in group) / len(group):.0%}" if group else "–"
    out += ["", "| RELEVANCE_THRESHOLD | Lets through, of the questions with an answer | Of those without one |", "|---|---|---|"]
    out += [f"| {t / 100:.2f} | {share(answerable, t / 100)} | {share(others, t / 100)} |" for t in range(30, 85, 5)]
    out += ["", "Lowest scores of questions with an answer:", *(f"- {q['score']:.3f} {q['question']}" for q in sorted(answerable, key=lambda q: q["score"])[:10])]
    out += ["", "Highest scores of questions without one:", *(f"- {q['score']:.3f} {q['question']}" for q in sorted(others, key=lambda q: -q["score"])[:10])]
    return "\n".join(out), within("after", k)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("docs", type=Path)
    parser.add_argument("questions", type=Path)
    parser.add_argument("--at-least", type=int, default=0, metavar="PERCENT", help="fail if the LLM gets fewer answers than this")
    args = parser.parse_args()

    logging.getLogger().setLevel(logging.WARNING)
    warnings.filterwarnings("ignore", message="Payload indexes have no effect")
    questions = [json.loads(line) for line in args.questions.read_text(encoding="utf-8").split("\n") if line.strip()]
    text, recall = evaluate(RAGPipeline(vector_db=QdrantClient(":memory:"), llm="not used"), args.docs, questions)
    print(text)
    if 100 * recall < args.at_least:
        raise SystemExit(f"\nThe LLM gets {recall:.0%} of the answers, less than {args.at_least}%")
