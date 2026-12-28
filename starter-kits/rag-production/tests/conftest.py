import sys
import threading
import zlib
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from tokenizers import Tokenizer, models, normalizers, pre_tokenizers

sys.path.insert(0, str(Path(__file__).parent.parent))

import main
from src.rag import RAGPipeline
from tests.fake_llm import make_server

SETTINGS = [
    "API_KEY", "CORS_ORIGINS", "LLM_MODEL", "EMBEDDING_MODEL", "RERANKER_MODEL", "COLLECTION_NAME",
    "CHUNK_SIZE", "CHUNK_OVERLAP", "TOP_K_RETRIEVAL", "TOP_K_RERANK",
]


class FakeEmbedder:
    """Counts words: texts that share words get similar vectors. No download, same result every time."""

    embedding_size = 512

    def __init__(self):
        tokenizer = Tokenizer(models.WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
        tokenizer.normalizer = normalizers.BertNormalizer()
        tokenizer.pre_tokenizer = pre_tokenizers.BertPreTokenizer()
        tokenizer.enable_truncation(512)
        self.model = SimpleNamespace(tokenizer=tokenizer)

    def embed(self, texts, **kwargs):
        for text in texts:
            vector = np.zeros(self.embedding_size)
            for word in text.lower().replace(".", " ").replace("?", " ").split():
                vector[zlib.crc32(word.encode()) % self.embedding_size] += 1
            yield vector

    def query_embed(self, query):
        return self.embed([query])


class FakeReranker:
    def rerank(self, query, documents):
        words = set(query.lower().split())
        return [len(words & set(d.lower().split())) for d in documents]


@pytest.fixture
def token_spans():
    tokenizer = FakeEmbedder().model.tokenizer
    tokenizer.no_truncation()
    return lambda text: tokenizer.encode(text).offsets


@pytest.fixture
def llm(monkeypatch):
    """The fake Claude API. llm.requests holds what it received."""
    server = make_server()
    threading.Thread(target=server.serve_forever, args=[0.01], daemon=True).start()
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def embedder():
    return FakeEmbedder()


@pytest.fixture
def client(monkeypatch, llm, embedder):
    """The real app and the real Anthropic SDK, with fake models and an in-memory Qdrant."""
    for name in SETTINGS:  # Importing main loaded the developer's own .env
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("RELEVANCE_THRESHOLD", "0.2")
    monkeypatch.setattr(
        main, "RAGPipeline", lambda: RAGPipeline(embedder, FakeReranker(), QdrantClient(":memory:"))
    )
    with TestClient(main.app) as test_client:
        yield test_client
