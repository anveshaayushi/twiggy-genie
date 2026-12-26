"""The keep-awake loop asks for /healthz, and a failed request does not end it."""

import asyncio

import httpx2
import pytest

from app import keep_awake


def test_pings_and_survives_a_failure(monkeypatch):
    asked = []

    class Client:
        def __init__(self, **_):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def get(self, url):
            asked.append(url)
            if len(asked) == 1:
                raise httpx2.ConnectError("down")
            raise asyncio.CancelledError  # ends the otherwise endless loop

    monkeypatch.setattr(keep_awake.httpx2, "AsyncClient", Client)
    monkeypatch.setattr(keep_awake, "EVERY_SECONDS", 0)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(keep_awake.keep_awake("https://example.invalid/"))
    assert asked == ["https://example.invalid/healthz"] * 2
