"""Tests for bounded upstream HTTP response reads."""
import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "envfix-backend"))
from bounded_http import ResponseTooLarge, read_bounded_body


class FakeResponse:
    def __init__(self, chunks, headers=None):
        self.chunks = chunks
        self.headers = headers or {}

    async def aiter_bytes(self):
        for chunk in self.chunks:
            yield chunk


def test_bounded_reader_accepts_body_at_limit():
    response = FakeResponse([b"ab", b"cd"])
    assert asyncio.run(read_bounded_body(response, max_bytes=4)) == b"abcd"


def test_bounded_reader_rejects_stream_that_exceeds_limit():
    response = FakeResponse([b"abc", b"de"])
    with pytest.raises(ResponseTooLarge):
        asyncio.run(read_bounded_body(response, max_bytes=4))


def test_bounded_reader_rejects_oversized_content_length_before_reading():
    response = FakeResponse([], headers={"content-length": "100"})
    with pytest.raises(ResponseTooLarge):
        asyncio.run(read_bounded_body(response, max_bytes=4))
