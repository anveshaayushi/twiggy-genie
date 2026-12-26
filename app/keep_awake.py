"""Keeps a Render free service from going to sleep.

Render stops a free service after 15 minutes with no requests, and the next visitor then waits about a minute for it
to start. Asking for our own public health check every 10 minutes counts as a request. It does not touch the
database. Set KEEP_AWAKE=false to turn it off: a service that never sleeps uses nearly all of the free plan's 750
instance hours a month.
"""

import asyncio
import logging

import httpx2

log = logging.getLogger(__name__)

EVERY_SECONDS = 600


async def keep_awake(url: str) -> None:
    async with httpx2.AsyncClient(timeout=30) as http:
        while True:
            await asyncio.sleep(EVERY_SECONDS)
            try:
                await http.get(f"{url.rstrip('/')}/healthz")
            except httpx2.HTTPError as error:  # a missed ping must never stop the loop
                log.warning("keep-awake request failed: %s", error)
