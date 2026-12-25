FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Copy and install Python dependencies first (layer caching)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Don't run as root. /models is writable so another EMBEDDING_MODEL can be downloaded.
RUN useradd --create-home app && install -d -o app /models
USER app

# Pre-download the models so startup is fast and needs no network
ENV FASTEMBED_CACHE_PATH=/models
RUN python -c "from fastembed import TextEmbedding; \
    from fastembed.rerank.cross_encoder import TextCrossEncoder; \
    TextEmbedding('BAAI/bge-large-en-v1.5'); \
    TextCrossEncoder('Xenova/ms-marco-MiniLM-L-6-v2')"

# Copy application code (.dockerignore keeps .env, with your API key, out of the image)
COPY . .

# Expose port
EXPOSE 8000

# Healthy once the models are loaded and Qdrant answers
HEALTHCHECK --interval=10s --timeout=5s --start-period=120s \
    CMD python -c "import os, urllib.request as r; r.urlopen(f'http://localhost:{os.getenv(\"PORT\", 8000)}/health')"

# Start the API (Railway, Render and others set PORT)
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
