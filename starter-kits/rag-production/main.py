"""
main.py — Production RAG API
FastAPI + Qdrant + BGE Embeddings + Claude

Run locally:   uvicorn main:app --reload
Run via Docker: docker compose up --build
API docs:       http://localhost:8000/docs
"""

from anthropic import APIError
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from contextlib import asynccontextmanager
import logging
import os
import secrets
from dotenv import load_dotenv

load_dotenv()

from src.rag import RAGPipeline
from src.chunker import chunk_documents
from src.models import (
    IngestRequest, IngestResponse,
    BatchIngestRequest, BatchIngestResponse,
    DeleteResponse,
    QueryRequest, QueryResponse,
    HealthResponse,
)

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("api")

# ─── App Lifecycle ────────────────────────────────────────

rag: RAGPipeline = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize the RAG pipeline on startup."""
    global rag
    if not os.getenv("API_KEY"):
        log.warning(
            "API_KEY is not set: anyone who can reach this server can read and delete "
            "your documents and spend your LLM budget."
        )
    rag = RAGPipeline()
    yield

# ─── App Setup ────────────────────────────────────────────

app = FastAPI(
    title="Production RAG API",
    description="Retrieval-Augmented Generation API — ingest documents, ask questions, get grounded answers with citations.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)


def check_api_key(key: str | None = Depends(APIKeyHeader(name="X-API-Key", auto_error=False))):
    """Require the X-API-Key header if API_KEY is set."""
    expected = os.getenv("API_KEY")
    if expected and not secrets.compare_digest((key or "").encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Missing or wrong X-API-Key header")


@app.exception_handler(APIError)
def llm_error(request, exc: APIError):
    """The LLM provider failed, not this API. Details stay in the log."""
    log.error("LLM request failed: %s", exc)
    return JSONResponse(status_code=502, content={"detail": f"LLM request failed: {type(exc).__name__}"})


# ─── Routes ──────────────────────────────────────────────
# Plain "def", not "async def": embedding and database calls block, and FastAPI
# runs plain functions in worker threads. As "async def", one ingest would
# freeze every other request, /health included.

@app.get("/health", response_model=HealthResponse, tags=["System"])
def health_check():
    """Check API health and collection stats."""
    try:
        return HealthResponse(status="healthy", **rag.collection_stats())
    except Exception:
        log.exception("Health check failed")
        raise HTTPException(status_code=503, detail="Vector database unavailable")


def store(doc: IngestRequest) -> list[str]:
    """Chunk, embed and store one document. Returns the chunk IDs."""
    if doc.chunk_size > rag.max_chunk_tokens:
        raise HTTPException(
            status_code=422,
            detail=f"chunk_size can be at most {rag.max_chunk_tokens}: {rag.embedding_model} doesn't read more",
        )

    chunks = chunk_documents(
        text=doc.text,
        source=doc.source,
        token_spans=rag.token_spans,
        strategy=doc.chunk_strategy,
        chunk_size=doc.chunk_size,
        chunk_overlap=doc.chunk_overlap,
    )
    if not chunks:
        raise HTTPException(status_code=422, detail=f"No readable text in '{doc.source}'")

    for chunk in chunks:
        chunk["metadata"].update(doc.metadata or {})
    return rag.ingest_document(doc.source, chunks)


@app.post("/ingest", response_model=IngestResponse, tags=["Ingestion"], dependencies=[Depends(check_api_key)])
def ingest_document(request: IngestRequest):
    """
    Ingest a document into the vector store.

    The document is automatically chunked, embedded, and stored. If the source
    was ingested before, this replaces it.
    Returns the number of chunks created and their IDs.
    """
    point_ids = store(request)
    return IngestResponse(
        success=True,
        chunks_ingested=len(point_ids),
        source=request.source,
        point_ids=point_ids,
    )


@app.post("/ingest/batch", response_model=BatchIngestResponse, tags=["Ingestion"], dependencies=[Depends(check_api_key)])
def ingest_batch(request: BatchIngestRequest):
    """
    Ingest up to 100 documents in one request.

    Documents are stored one by one. If one fails, those before it stay
    stored, and sending the same batch again is safe.
    """
    return BatchIngestResponse(
        success=True,
        total_chunks_ingested=sum(len(store(doc)) for doc in request.documents),
        documents_processed=len(request.documents),
    )


@app.delete("/documents", response_model=DeleteResponse, tags=["Ingestion"], dependencies=[Depends(check_api_key)])
def delete_document(source: str):
    """Delete a document. Returns 404 if the source is unknown."""
    deleted = rag.delete_document(source)
    if not deleted:
        raise HTTPException(status_code=404, detail="No document with this source")
    return DeleteResponse(source=source, chunks_deleted=deleted)


@app.post("/query", response_model=QueryResponse, tags=["Query"], dependencies=[Depends(check_api_key)])
def query(request: QueryRequest):
    """
    Ask a question and get a grounded answer with source citations.

    The pipeline:
    1. Embeds your question
    2. Retrieves top-K similar chunks from the vector store
    3. Re-ranks chunks for precision
    4. Generates a cited answer using Claude
    """
    return QueryResponse(**rag.query(request.question, request.top_k))


# ─── Entry Point ─────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0" if os.getenv("API_KEY") else "127.0.0.1",  # Without a key, only this machine
        port=int(os.getenv("PORT", 8000)),
        reload=os.getenv("ENV", "production") == "development",
    )
