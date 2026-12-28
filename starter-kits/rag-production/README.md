# 🔍 Production RAG Starter Kit

> A Retrieval-Augmented Generation API that starts with one command. Every change is tested by building the stack and running the commands below.

---

## What This Builds

A fully functional RAG API that ingests documents, stores them in a vector database, and answers questions grounded in your data — with source citations.

**Stack:** FastAPI · Qdrant · BGE Embeddings · Claude · Docker

---

## Prerequisites

- Docker with Docker Compose
- 3 GB of free memory and 4 GB of disk space
- An [Anthropic API key](https://platform.claude.com/settings/keys)
- The default model, Claude Opus 5.6, needs an Anthropic organization with 30-day data retention. With zero data retention, set `LLM_MODEL=claude-opus-5-5`.

---

## 3-Step Setup

### Step 1 — Clone and configure

```bash
git clone https://github.com/pranavjangam57/ai-engineering-handbook.git
cd ai-engineering-handbook/starter-kits/rag-production
cp .env.example .env
```

Open `.env` and add your API key:

```env
ANTHROPIC_API_KEY=your_key_here
```

### Step 2 — Start the stack

```bash
docker compose up --build
```

The first build downloads the embedding model (1.2 GB). This starts:
- **FastAPI server** on `http://localhost:8000`
- **Qdrant vector DB** on `http://localhost:6333`

### Step 3 — Ingest documents and query

```bash
# Ingest a document
curl -X POST http://localhost:8000/ingest \
  -H "Content-Type: application/json" \
  -d '{"text": "Customers can return any product within 30 days of delivery for a full refund. Gift cards and opened software are not refundable.", "source": "refund-policy.md"}'

# Ask a question
curl -X POST http://localhost:8000/query \
  -H "Content-Type: application/json" \
  -d '{"question": "How long do customers have to return a product?"}'
```

If nothing you ingested is similar enough to the question, the API says so without calling the LLM.

---

## API Reference

| Endpoint | Method | Description |
|---|---|---|
| `/ingest` | POST | Ingest a document. The same `source` again replaces it |
| `/ingest/batch` | POST | Ingest up to 100 documents |
| `/documents?source=...` | DELETE | Delete a document |
| `/query` | POST | Ask a question, get a grounded answer |
| `/health` | GET | Health check |
| `/docs` | GET | Interactive API docs (Swagger UI) |

### Request / Response Examples

**POST `/ingest`**
```json
{
  "text": "# Refund policy\n\nCustomers can return any product...",
  "source": "refund-policy.md",
  "metadata": {"author": "support-team", "date": "2026-01-15"},
  "chunk_strategy": "markdown"
}
```

**POST `/query`**
```json
{
  "question": "How long do customers have to return a product?",
  "top_k": 5
}
```

**Response:**
```json
{
  "answer": "Customers have 30 days from delivery to return a product for a full refund [Source 1].",
  "sources": [
    {"source": "refund-policy.md", "score": 0.8025, "excerpt": "Customers can return any product within 30 days..."}
  ],
  "model": "claude-opus-5-6",
  "retrieved_chunks": 1,
  "stop_reason": "end_turn"
}
```

`model` is the model that answered. If a safety filter declines a request, the API retries it once on another Claude model. If that doesn't help, `stop_reason` is `refusal`.

---

## Check the Search on Your Documents

If the search doesn't find the right text, the LLM can't answer. So write down some questions, and for each a short passage from your documents that answers it, word for word. An empty list means that your documents don't answer the question:

```json
{"question": "How long do customers have to return a product?", "passages": ["within 30 days of delivery"]}
{"question": "Do you ship to Mars?", "passages": []}
```

Save them in this folder as `questions.jsonl`, put your documents (`.md` and `.txt`) into `my-docs/`, and run:

```bash
docker compose run --rm -v "$PWD/my-docs:/docs:ro" -v "$PWD/questions.jsonl:/questions.jsonl:ro" \
  api python evaluate.py /docs /questions.jsonl
```

It shows how often the answer is among the first 1, 3, 5, 10 and 20 chunks, which questions the search misses, and how many questions each `RELEVANCE_THRESHOLD` lets through. It asks no LLM, so it costs nothing. It needs another 2.4 GB of memory while the API is running.

To compare settings, change one with `-e`, for example `docker compose run --rm -e CHUNK_SIZE=256 ...`. [What we measured ourselves](../../docs/rag/system-design.md#stage-3-re-ranking)

---

## Configuration

All configuration is via environment variables in `.env`:

| Variable | Default | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | required | Your Anthropic API key |
| `API_KEY` | none | If set, clients must send it in the `X-API-Key` header |
| `CORS_ORIGINS` | none | Websites that may call the API from a browser, separated by commas |
| `QDRANT_HOST` | `localhost` | Qdrant host. Docker Compose sets it |
| `QDRANT_PORT` | `6333` | Qdrant port |
| `QDRANT_API_KEY` | none | For Qdrant Cloud. Turns on HTTPS |
| `EMBEDDING_MODEL` | `BAAI/bge-large-en-v1.5` | Any [FastEmbed text model](https://qdrant.github.io/fastembed/examples/Supported_Models/). Needs a new `COLLECTION_NAME` and its own `RELEVANCE_THRESHOLD` |
| `RERANKER_MODEL` | `Xenova/ms-marco-MiniLM-L-6-v2` | Any [FastEmbed re-ranker](https://qdrant.github.io/fastembed/examples/Supported_Models/#supported-rerank-cross-encoder-models) |
| `LLM_MODEL` | `claude-opus-5-6` | Claude model for generation |
| `CHUNK_SIZE` | `512` | Most tokens in a chunk, counted by the embedding model's tokenizer |
| `CHUNK_OVERLAP` | `50` | Tokens that consecutive chunks share |
| `TOP_K_RETRIEVAL` | `20` | Candidates before re-ranking |
| `TOP_K_RERANK` | `5` | Final chunks passed to LLM |
| `RELEVANCE_THRESHOLD` | `0.5` | If the best chunk is less similar to the question than this, the LLM isn't asked. Every embedding model has its own score range. The log shows the best score of each question that was not answered |
| `COLLECTION_NAME` | `documents` | Qdrant collection name |

---

## Project Structure

```text
rag-production/
├── README.md
├── main.py              ← FastAPI app + all endpoints
├── evaluate.py          ← Measures the search on your documents
├── requirements.in      ← Direct dependencies
├── requirements.txt     ← Exact versions of all dependencies, built from requirements.in
├── Dockerfile           ← Container definition
├── docker-compose.yml   ← Full stack orchestration
├── .env.example         ← Environment variable template
├── src/
│   ├── rag.py           ← Core RAG logic
│   ├── chunker.py       ← Document chunking
│   └── models.py        ← Pydantic request/response models
└── tests/               ← Unit tests, and e2e.py for the whole stack
```

---

## Development

```bash
pip install -r requirements-dev.txt
pytest   # No API key, Docker or model download needed
```

To run the API outside Docker (Python 3.11+):

```bash
docker run -d -p 127.0.0.1:6333:6333 qdrant/qdrant:v1.20.4
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
uvicorn main:app --reload
```

---

## Deploying to Production

### Your own server

Set `API_KEY` in `.env` to a long random value, then:

```bash
docker compose up --build -d
```

The ports only listen on the server itself. To reach the API from outside, put a reverse proxy with HTTPS (Caddy, nginx) in front of port 8000.

### Railway, Fly.io, Render and others

These run the `Dockerfile`, not the Compose file, so they start no Qdrant for you:

1. Create a [Qdrant Cloud](https://cloud.qdrant.io) cluster, and set `QDRANT_HOST` and `QDRANT_API_KEY`
2. Set `ANTHROPIC_API_KEY` and `API_KEY`. The API is public there: without `API_KEY`, anyone can read your documents and spend your LLM budget

---

## License

MIT — use freely, deploy anywhere, contribute back.
