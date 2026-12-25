"""The defaults are written down in several places. They have to be the same everywhere."""

import re
from pathlib import Path

KIT = Path(__file__).parent.parent


def test_defaults_are_the_same_everywhere():
    code = "".join(path.read_text() for path in [KIT / "main.py", *KIT.glob("src/*.py")])
    defaults = dict(re.findall(r'os\.getenv\("(\w+)", "?([^")]+)"?\)', code))
    images = re.findall(r"Text\w+\('([^']+)'\)", (KIT / "Dockerfile").read_text())
    assert images == [defaults["EMBEDDING_MODEL"], defaults["RERANKER_MODEL"]]

    del defaults["PORT"], defaults["ENV"]  # For hosting services and `python main.py`
    assert defaults == dict(re.findall(r"^(\w+)=(.+)$", (KIT / ".env.example").read_text(), re.M))
    assert defaults == dict(re.findall(r"^\| `(\w+)` \| `([^`]+)` \|", (KIT / "README.md").read_text(), re.M))
