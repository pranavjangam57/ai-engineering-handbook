"""
src/chunker.py — Document chunking strategies
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

# Gives the start and end character of every token in a text. RAGPipeline.token_spans does it
# with the embedding model's own tokenizer. A guess like "4 characters per token" is not enough:
# the model ignores whatever is over its limit, and search would never find that text.
TokenSpans = Callable[[str], list[tuple[int, int]]]


@dataclass
class Chunk:
    text: str
    index: int
    total_chunks: int


def chunk_by_tokens(
    text: str,
    token_spans: TokenSpans,
    chunk_size: int = 512,
    chunk_overlap: int = 50,
) -> list[Chunk]:
    """
    Split text into overlapping chunks of at most chunk_size tokens.
    Chunks end at a sentence or line end if there is one in their second half.
    """
    if chunk_overlap > chunk_size // 2:
        raise ValueError("chunk_overlap can be at most half of chunk_size")

    spans = token_spans(text)

    def cut_quality(i: int) -> int:
        """How good a place to cut is just before token i? 2: sentence end, 1: word end, 0: mid-word."""
        gap = text[spans[i - 1][1] : spans[i][0]]
        if "\n" in gap or (gap and text[spans[i - 1][1] - 1] in ".!?"):
            return 2
        return 1 if gap else 0

    chunks = []
    first = 0
    while first < len(spans):
        last = first + chunk_size - 2  # The model adds a start and an end token
        if last < len(spans):
            # The best place in the second half. Of equally good places, the latest.
            last = max(range(first + chunk_size // 2 + 1, last + 1), key=lambda i: (cut_quality(i), i))
        else:
            last = len(spans)

        chunks.append(
            Chunk(
                text=text[spans[first][0] : spans[last - 1][1]],
                index=len(chunks),
                total_chunks=0,  # Set after all chunks collected
            )
        )
        if last == len(spans):
            break

        first = last - chunk_overlap
        while first < last and not cut_quality(first):  # Don't start in the middle of a word
            first += 1

    # Set total_chunks now that we know the count
    for chunk in chunks:
        chunk.total_chunks = len(chunks)

    return chunks


def _markdown_sections(text: str) -> list[str]:
    """Split at #, ## and ### headings, but not at '#' comments inside fenced code."""
    sections, current, in_fence = [], "", False
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
        # Under 50 characters is a bare title or a stub: keep it with what follows
        elif not in_fence and re.match(r"#{1,3} ", line) and len(current.strip()) >= 50:
            sections.append(current)
            current = ""
        current += line
    return sections + [current]


def chunk_by_markdown_sections(
    text: str,
    token_spans: TokenSpans,
    chunk_size: int = 512,
    chunk_overlap: int = 50,
) -> list[Chunk]:
    """
    Split markdown by headings (#, ##, ###).
    Preserves section context — best for structured documentation.
    Sections longer than chunk_size are split further by chunk_by_tokens.
    """
    chunks = []
    for section in _markdown_sections(text):
        chunks.extend(chunk_by_tokens(section, token_spans, chunk_size, chunk_overlap))

    for i, chunk in enumerate(chunks):
        chunk.index, chunk.total_chunks = i, len(chunks)

    return chunks


def chunk_documents(
    text: str,
    source: str,
    token_spans: TokenSpans,
    strategy: str = "token",
    chunk_size: int = 512,
    chunk_overlap: int = 50,
) -> list[dict]:
    """
    Chunk a document and return ready-to-ingest dicts.

    Args:
        text: Raw document text
        source: Source identifier (filename, URL, etc.)
        token_spans: The embedding model's tokenizer (RAGPipeline.token_spans)
        strategy: "token" or "markdown"
        chunk_size: Most tokens in a chunk
        chunk_overlap: Overlap tokens between chunks, at most half of chunk_size

    Returns:
        List of dicts with 'text', 'source', and 'metadata' keys
    """
    if strategy == "markdown":
        chunks = chunk_by_markdown_sections(text, token_spans, chunk_size, chunk_overlap)
    else:
        chunks = chunk_by_tokens(text, token_spans, chunk_size, chunk_overlap)

    return [
        {
            "text": chunk.text,
            "source": source,
            "metadata": {
                "chunk_index": chunk.index,
                "total_chunks": chunk.total_chunks,
                "strategy": strategy,
            },
        }
        for chunk in chunks
    ]
