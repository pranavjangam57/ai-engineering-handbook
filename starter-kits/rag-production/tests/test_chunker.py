import pytest

from src.chunker import chunk_by_markdown_sections, chunk_by_tokens


@pytest.mark.parametrize("chunk", [chunk_by_tokens, chunk_by_markdown_sections])
@pytest.mark.parametrize("size, overlap", [(100, 0), (100, 50), (101, 50), (512, 50)])
def test_every_word_is_in_a_chunk_and_no_chunk_is_too_long(token_spans, chunk, size, overlap):
    words = [f"word{i}" + (". " if i % 17 == 0 else "\n## Title\n" if i % 301 == 0 else " ") for i in range(3000)]
    chunks = chunk("".join(words), token_spans, size, overlap)

    assert [w for w in map(str.strip, words) if not any(w.split()[0] in c.text for c in chunks)] == []
    assert max(len(token_spans(c.text)) for c in chunks) <= size - 2  # The model adds two tokens
    assert [c.index for c in chunks] == list(range(len(chunks)))
    assert {c.total_chunks for c in chunks} == {len(chunks)}


def test_chunks_overlap_and_end_at_sentences(token_spans):
    text = " ".join(f"This is sentence number {i}." for i in range(200))
    first, second, *_ = chunk_by_tokens(text, token_spans, 100, 20)
    assert first.text.endswith(".")
    assert second.text.split(".")[1] in first.text


def test_overlap_over_half_is_refused(token_spans):
    with pytest.raises(ValueError):
        chunk_by_tokens("some text", token_spans, 100, 51)


def test_short_markdown_sections_are_kept(token_spans):
    text = "# Refunds\n\nWithin 30 days.\n\n## Exceptions\n\nGift cards.\n\n## Contact\n\nCall 555-0100."
    joined = " ".join(c.text for c in chunk_by_markdown_sections(text, token_spans))
    assert "30 days" in joined and "Gift cards" in joined and "555-0100" in joined


def test_code_comments_are_not_headings(token_spans):
    code = "```bash\n# This comment is not a heading, whatever it looks like\npip install example\n```"
    text = f"## Install\n\nRun this command in the folder that holds your project:\n\n{code}\n\n## Use\n\nImport it."
    first, second = chunk_by_markdown_sections(text, token_spans)
    assert code in first.text
    assert second.text.startswith("## Use")
