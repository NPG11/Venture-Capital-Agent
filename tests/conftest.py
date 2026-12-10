import os
import sys
import tempfile
from pathlib import Path

# Isolated storage for the test run. CI overrides DATABASE_URL to run against Postgres.
_tmp = tempfile.mkdtemp(prefix="vc_agent_test_")
if not os.environ.get("DATABASE_URL"):
    os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp) / 'test.db'}"
os.environ["CHROMA_PATH"] = str(Path(_tmp) / "chroma")
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")
os.environ.setdefault("TAVILY_API_KEY", "test-key")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402


class FakeResponse:
    def __init__(self, content):
        self.content = content


class FakeLLM:
    """Routes on the system prompt so each agent gets a canned, well-formed reply."""

    def __init__(self, replies: dict[str, str]):
        self.replies = replies
        self.calls: list[str] = []

    def invoke(self, messages):
        system = messages[0].content
        for marker, reply in self.replies.items():
            if marker in system:
                self.calls.append(marker)
                return FakeResponse(reply(messages) if callable(reply) else reply)
        raise AssertionError(f"unexpected prompt: {system[:80]}")


@pytest.fixture
def fake_llm_factory(monkeypatch):
    def install(replies):
        llm = FakeLLM(replies)
        for mod in ("research", "data", "analysis", "verify"):
            monkeypatch.setattr(f"backend.agents.{mod}.get_llm", lambda kind="main": llm)
        return llm

    return install
