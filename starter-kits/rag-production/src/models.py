"""
src/models.py — Pydantic request and response models
"""

import os
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

# The pipeline sets these on every stored chunk, so request metadata can't use them
RESERVED_METADATA = {"text", "source", "chunk_index", "total_chunks", "strategy"}


# ─── Ingest ───────────────────────────────────────────────

class IngestRequest(BaseModel):
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=10, max_length=1_000_000)
    ] = Field(..., description="Document text to ingest, at most 1M characters")
    source: str = Field(
        ...,
        min_length=1,
        description="Unique document name (filename, URL, etc.). Ingesting a source again replaces it.",
    )
    metadata: Optional[dict] = Field(default=None, description="Optional metadata")
    chunk_strategy: Literal["token", "markdown"] = Field(
        default="token", description="'token' or 'markdown'"
    )
    chunk_size: int = Field(
        default_factory=lambda: int(os.getenv("CHUNK_SIZE", "512")),
        validate_default=True, ge=100,
        description="Most tokens in a chunk. The embedding model sets the limit: 512 for the default one",
    )
    chunk_overlap: int = Field(
        default_factory=lambda: int(os.getenv("CHUNK_OVERLAP", "50")),
        validate_default=True, ge=0,
        description="Tokens that consecutive chunks share, at most half of chunk_size",
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "text": "RAG systems combine retrieval with generation to ground LLM outputs in real data...",
                "source": "rag-guide.md",
                "metadata": {"author": "engineering-team", "date": "2026-01-15"},
            }
        }
    }

    @model_validator(mode="after")
    def check_overlap_and_metadata(self):
        if self.chunk_overlap > self.chunk_size // 2:
            raise ValueError("chunk_overlap can be at most half of chunk_size")
        if used := RESERVED_METADATA & set(self.metadata or {}):
            raise ValueError(f"metadata can't use these keys: {', '.join(sorted(used))}")
        return self


class IngestResponse(BaseModel):
    success: bool
    chunks_ingested: int
    source: str
    point_ids: list[str]


class BatchIngestRequest(BaseModel):
    documents: list[IngestRequest] = Field(..., min_length=1, max_length=100)

    @field_validator("documents")
    @classmethod
    def sources_must_be_unique(cls, documents):
        # A repeated source would replace the earlier one without a warning
        if len({d.source for d in documents}) < len(documents):
            raise ValueError("each document in a batch needs its own source")
        return documents


class BatchIngestResponse(BaseModel):
    success: bool
    total_chunks_ingested: int
    documents_processed: int


# ─── Query ────────────────────────────────────────────────

class QueryRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=4000, description="Question to answer")
    top_k: Optional[int] = Field(
        default=None, ge=1, le=20,
        description="Chunks to pass to the LLM for this request (default: TOP_K_RERANK)",
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "question": "How does chunking strategy affect RAG performance?",
            }
        }
    }


class SourceReference(BaseModel):
    source: str
    score: float
    excerpt: str


class QueryResponse(BaseModel):
    answer: str
    sources: list[SourceReference]
    model: str
    retrieved_chunks: int
    stop_reason: Optional[str] = Field(
        default=None,
        description="Why the LLM stopped. 'max_tokens' means the answer is cut off. Null if the LLM was not called.",
    )


class DeleteResponse(BaseModel):
    source: str
    chunks_deleted: int


# ─── Health ───────────────────────────────────────────────

class HealthResponse(BaseModel):
    status: str
    collection: str
    total_chunks: int
    embedding_model: str
    llm_model: str
