"""Links inside the repo: every file and every heading they point to must exist."""

import re
import subprocess
import unicodedata

import pytest
from conftest import ROOT

MARKDOWN = [f for f in subprocess.run(
    ["git", "ls-files", "-co", "--exclude-standard", "*.md"], cwd=ROOT, capture_output=True, text=True, check=True
).stdout.splitlines() if (ROOT / f).exists()]
CODE = re.compile(r"^```.*?^```|`[^`\n]+`", re.M | re.S)


def anchors(text: str) -> set[str]:
    """GitHub's heading ids: lower case, punctuation and emoji removed, spaces to hyphens."""
    found, ids = {}, set()
    for heading in re.findall(r"^#{1,6} +(.+?) *$", re.sub(r"^```.*?^```", "", text, flags=re.M | re.S), re.M):
        heading = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", heading).lower()
        slug = "".join(c for c in heading if c in "-_ " or unicodedata.category(c)[0] in "LMN").replace(" ", "-")
        n = found.get(slug, 0)
        found[slug] = n + 1
        ids.add(f"{slug}-{n}" if n else slug)
    return ids


@pytest.mark.parametrize("path", MARKDOWN)
def test_links_inside_the_repo(path):
    text = (ROOT / path).read_text()
    links = re.findall(r"\]\(([^)\s]+)\)", CODE.sub("", text)) + re.findall(r'(?:href|src)="([^"]+)"', CODE.sub("", text))
    broken = []
    for link in links:
        if re.match(r"[a-z]+:", link):
            continue
        target, _, anchor = link.partition("#")
        file = (ROOT / path).parent / target if target else ROOT / path
        if not file.exists():
            broken.append(link)
        elif anchor and file.suffix == ".md" and anchor not in anchors(file.read_text()):
            broken.append(link)
    assert not broken


def test_no_empty_markdown_files():
    assert [f for f in MARKDOWN if not (ROOT / f).read_text().strip()] == []
