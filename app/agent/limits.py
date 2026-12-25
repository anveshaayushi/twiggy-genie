"""Caps on chat messages that reach the model, so a public link cannot drain the API quota.

Kept in memory: the app runs as one process, and a restart starts the counts again.
"""

import time
from collections import defaultdict, deque

from app.config import get_settings

HOUR, DAY = 3600, 86400
_clock = time.monotonic
_by_user: defaultdict[str, deque[float]] = defaultdict(deque)
_everyone: deque[float] = deque()


def _recent(times: deque[float], window: int, now: float) -> int:
    while times and now - times[0] >= window:
        times.popleft()
    return len(times)


def refuse_chat(user_id: str) -> str | None:
    """Count one message for the model. If a cap is reached, count nothing and say why."""
    settings, now = get_settings(), _clock()
    mine = _by_user[user_id]
    if _recent(mine, HOUR, now) >= settings.chat_per_user_per_hour:
        return ("You've reached the chat limit for this hour. Please try again later. "
                "You can still order from the restaurant pages.")
    if _recent(_everyone, DAY, now) >= settings.chat_per_day:
        return "Genie has reached its chat limit for today. You can still order from the restaurant pages."
    mine.append(now)
    _everyone.append(now)
    return None


def clear() -> None:
    _by_user.clear()
    _everyone.clear()
