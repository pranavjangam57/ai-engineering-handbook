import pytest
from evaluate import evaluate
from qdrant_client import QdrantClient
from src.rag import RAGPipeline


class Backwards:
    """The worst re-ranker there is: it turns the order around."""

    def rerank(self, query, documents):
        return range(len(documents))


@pytest.fixture
def docs(tmp_path):
    (tmp_path / "shop").mkdir()
    (tmp_path / "shop/returns.md").write_text("# Returns\n\nReturn a product within\n30 days of delivery.")
    (tmp_path / "shop/shipping.txt").write_text("Shipping a product takes two days.")
    (tmp_path / "about.md").write_text("# About us\n\nThe company was founded in Porto.")
    (tmp_path / "photo.jpg").write_bytes(b"\xff")
    return tmp_path


def questions():
    return [
        {"question": "Return a product within how many days of delivery", "passages": ["within 30 days"]},
        {"question": "Shipping a product takes how long", "passages": ["Porto", "takes two days"]},
        {"question": "banana bread", "passages": []},
    ]


def pipeline(embedder) -> RAGPipeline:
    return RAGPipeline(embedder=embedder, reranker=Backwards(), vector_db=QdrantClient(":memory:"), llm="not used")


def test_report(embedder, docs, monkeypatch):
    monkeypatch.setenv("TOP_K_RERANK", "1")
    monkeypatch.setenv("EMBEDDING_MODEL", "words")
    monkeypatch.setenv("RERANKER_MODEL", "backwards")
    text, recall = evaluate(pipeline(embedder), docs, questions())
    assert "3 documents, 3 chunks. 2 questions that they answer, 1 that they don't." in text
    # The search puts both answers on top. The re-ranker wants the last chunk there, and wins ties.
    # So the first answer is second now. For the second question, "Porto" is on top
    assert "| Chunks | 1 | 3 | 10 | 20 |" in text and "| words | 100% | 100% | 100% | 100% |" in text
    assert "| + backwards (0 ms) | 50% | 100% | 100% | 100% |" in text and recall == 0.5
    assert text.count("Missed:") == 1
    assert "- Missed: Return a product within how many days of delivery Position before re-ranking: 1, after: 2" in text
    # Their best scores are 0.738 and 0.577
    assert "| 0.55 | 100% | 0% |" in text and "| 0.60 | 50% | 0% |" in text and "| 0.75 | 0% | 0% |" in text
    assert "- 0.577 Shipping a product takes how long\n- 0.738 Return" in text and "- 0.000 banana bread" in text


def test_a_passage_that_no_document_has_is_a_mistake(embedder, docs):
    with pytest.raises(SystemExit, match="No document has this passage: on the moon"):
        evaluate(pipeline(embedder), docs, [{"question": "Where?", "passages": ["Porto", "on the moon"]}])
