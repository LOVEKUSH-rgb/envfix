"""Shared bounded HTTP response reader for provider-controlled payloads."""
from __future__ import annotations

DEFAULT_MAX_RESPONSE_BYTES = 2 * 1024 * 1024


class ResponseTooLarge(ValueError):
    """Raised when an upstream response exceeds EnvFix's memory budget."""


async def read_bounded_body(response, max_bytes: int = DEFAULT_MAX_RESPONSE_BYTES) -> bytes:
    """Read a streamed HTTP response without trusting Content-Length."""
    if max_bytes < 1:
        raise ValueError("max_bytes must be positive")
    declared = response.headers.get("content-length")
    if declared:
        try:
            declared_size = int(declared)
        except (TypeError, ValueError):
            declared_size = None
        if declared_size is not None and declared_size > max_bytes:
            raise ResponseTooLarge("Upstream response exceeds the configured size limit")

    body = bytearray()
    async for chunk in response.aiter_bytes():
        if len(body) + len(chunk) > max_bytes:
            raise ResponseTooLarge("Upstream response exceeds the configured size limit")
        body.extend(chunk)
    return bytes(body)
