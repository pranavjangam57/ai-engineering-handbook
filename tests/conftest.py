import re
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "tests"))

import fake_claude
import fake_openai

class Guide:
    """A guide in docs/, and the Python in it."""

    def __init__(self, path: str):
        self.text = (ROOT / "docs" / path).read_text()
        self.blocks = re.findall(r"^```python\n(.*?)^```$", self.text, re.M | re.S)

    def run(self, *markers: str, name: str = "guide", **variables) -> dict:
        """
        Run the blocks that contain the markers, in one namespace, and return it.
        name="__main__" also runs the guide's usage example. Variables stand in for what
        the guide leaves to the reader, such as a database.
        """
        namespace = {"__name__": name, **variables}
        for marker in markers:
            [block] = [b for b in self.blocks if marker in b]
            exec(compile(block, marker, "exec"), namespace)
        return namespace


def serve(server):
    threading.Thread(target=server.serve_forever, args=[0.01], daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def claude(monkeypatch):
    server = fake_claude.make_server()
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    yield from serve(server)


@pytest.fixture
def openai_api(monkeypatch):
    server = fake_openai.make_server()
    monkeypatch.setenv("OPENAI_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    yield from serve(server)
