"""
Documents and questions from public collections, for evaluate.py. Not our own, so a fairer test.

    python tests/public_questions.py squad 0 /tmp/squad
    python evaluate.py /tmp/squad/docs /tmp/squad/questions.jsonl

squad    Questions about Wikipedia articles, from SQuAD 2.0. Of the questions without an answer,
         half are about the same articles, and half about others.
scifact  Claims from research papers, and the abstracts that support or refute them, from SciFact.

Each has three parts, 0 to 2: 300 documents, 100 questions with an answer and 100 without.
"""

import io
import json
import random
import sys
import zipfile
from pathlib import Path
from urllib.request import urlopen

SQUAD = "https://rajpurkar.github.io/SQuAD-explorer/dataset/dev-v2.0.json"
SCIFACT = "https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip"


def squad(part: int, rnd: random.Random) -> tuple[list[str], list[dict]]:
    articles = json.load(urlopen(SQUAD))["data"]
    ours = [p for i, a in enumerate(articles) if i % 3 == part for p in a["paragraphs"]]
    others = [p for i, a in enumerate(articles) if i % 3 != part for p in a["paragraphs"]]
    ours = rnd.sample(ours, 300)

    def passages(paragraph: dict, question: dict) -> list[str]:
        text, answers = paragraph["context"], question["answers"]
        return sorted({text[max(0, a["answer_start"] - 40):a["answer_start"] + len(a["text"]) + 40] for a in answers})

    answered = [{"question": q["question"], "passages": passages(p, q)} for p in ours for q in p["qas"] if not q["is_impossible"]]
    same_topic = [{"question": q["question"], "passages": []} for p in ours for q in p["qas"] if q["is_impossible"]]
    other_topic = [{"question": q["question"], "passages": []} for p in others for q in p["qas"] if not q["is_impossible"]]
    return [p["context"] for p in ours], rnd.sample(answered, 100) + rnd.sample(same_topic, 50) + rnd.sample(other_topic, 50)


def scifact(part: int, rnd: random.Random) -> tuple[list[str], list[dict]]:
    files = zipfile.ZipFile(io.BytesIO(urlopen(SCIFACT).read()))
    lines = lambda name: files.read(f"scifact/{name}").decode().splitlines()
    documents = {d["_id"]: d for d in map(json.loads, lines("corpus.jsonl"))}
    claims = {q["_id"]: q["text"] for q in map(json.loads, lines("queries.jsonl"))}
    relevant: dict[str, list[str]] = {}
    for line in lines("qrels/test.tsv")[1:]:
        claim, document, _ = line.split("\t")
        relevant.setdefault(claim, []).append(document)

    ids = rnd.sample(sorted(relevant), len(relevant))
    ours, others = ids[part::3][:100], [c for i, c in enumerate(ids) if i % 3 != part]
    chosen = dict.fromkeys(d for c in ours for d in relevant[c])
    chosen |= dict.fromkeys(rnd.sample(sorted(set(documents) - {d for r in relevant.values() for d in r}), 300 - len(chosen)))
    without = [c for c in others if not chosen.keys() & set(relevant[c])][:100]
    return (
        [f"{documents[d]['title']}\n\n{documents[d]['text']}" for d in chosen],
        [{"question": claims[c], "passages": [documents[d]["title"] for d in relevant[c]]} for c in ours]
        + [{"question": claims[c], "passages": []} for c in without],
    )


if __name__ == "__main__":
    name, part, folder = sys.argv[1], int(sys.argv[2]), Path(sys.argv[3])
    texts, questions = {"squad": squad, "scifact": scifact}[name](part, random.Random(part if name == "squad" else 0))
    (folder / "docs").mkdir(parents=True)
    for i, text in enumerate(texts):
        (folder / f"docs/{i:03}.txt").write_text(text)
    (folder / "questions.jsonl").write_text("".join(json.dumps(q) + "\n" for q in questions))
