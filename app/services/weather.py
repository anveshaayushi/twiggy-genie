"""The weather in a delivery city, from Open-Meteo (free, no key; data CC BY 4.0).

It only reorders suggestions. It is optional everywhere: a slow or failed request means "unknown", never a guess.
"""

import logging
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx2

from app.config import get_settings

CENTRES = {"Bengaluru": (12.97, 77.59), "Mumbai": (19.08, 72.88), "Delhi": (28.61, 77.21),
           "Hyderabad": (17.39, 78.49), "Chennai": (13.08, 80.27), "Pune": (18.52, 73.86)}
KEEP_SECONDS, RETRY_SECONDS, TIMEOUT = 1800, 300, 1.5
_cache: dict[str, tuple[float, "Weather | None"]] = {}
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Weather:
    temp_c: int
    condition: str  # "clear", "cloudy", "fog", "rain" or "storm"

    @property
    def wet(self) -> bool:
        return self.condition in ("rain", "storm")


def read(current: dict) -> Weather:
    """Open-Meteo's "current" block. Weather codes are the WMO ones."""
    code, rain = int(current["weather_code"]), float(current.get("precipitation") or 0)
    condition = ("storm" if code >= 95 else "rain" if code >= 51 or rain > 0 else "fog" if code >= 45
                 else "cloudy" if code >= 2 else "clear")
    return Weather(temp_c=round(float(current["temperature_2m"])), condition=condition)


def _query(city: str) -> dict:
    latitude, longitude = CENTRES[city]
    return {"latitude": latitude, "longitude": longitude, "current": "temperature_2m,precipitation,weather_code"}


def lookup_url(city: str) -> str | None:
    """Where the user's browser can ask instead. For when the server's own request fails."""
    if not get_settings().weather_enabled or city not in CENTRES:
        return None
    return f"{get_settings().weather_url}?{urlencode(_query(city))}"


def _fetch(city: str) -> dict:
    response = httpx2.get(get_settings().weather_url, timeout=TIMEOUT, params=_query(city))
    response.raise_for_status()
    return response.json()["current"]


def current(city: str) -> Weather | None:
    now = time.monotonic()
    if (cached := _cache.get(city)) and cached[0] > now:
        return cached[1]
    if not get_settings().weather_enabled or city not in CENTRES:
        return None
    try:
        found = read(_fetch(city))
    except Exception as error:  # weather is a nicety: nothing about it may stop someone ordering food
        log.warning("no weather for %s: %s", city, error)
        found = None
    _cache[city] = (now + (KEEP_SECONDS if found else RETRY_SECONDS), found)
    return found
