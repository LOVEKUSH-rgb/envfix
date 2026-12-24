"""Regression tests for bounded local-agent HTTP responses."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from envfix.agent import _read_limited_response


class FakeResponse:
    def __init__(self, body, headers=None):
        self.body = body
        self.headers = headers or {}
        self.read_size = None

    def read(self, size=-1):
        self.read_size = size
        return self.body


def test_local_agent_reads_only_up_to_limit_plus_one():
    response = FakeResponse(b"1234")
    assert _read_limited_response(response, max_bytes=4) == b"1234"
    assert response.read_size == 5


def test_local_agent_rejects_oversized_streamed_body():
    response = FakeResponse(b"12345")
    with pytest.raises(ValueError, match="2 MB safety limit"):
        _read_limited_response(response, max_bytes=4)


def test_local_agent_rejects_oversized_declared_body_without_reading():
    response = FakeResponse(b"", headers={"Content-Length": "100"})
    with pytest.raises(ValueError, match="2 MB safety limit"):
        _read_limited_response(response, max_bytes=4)
    assert response.read_size is None
