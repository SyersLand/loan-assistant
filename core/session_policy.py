"""Idle sign-out rule (no Streamlit code): how long a signed-in session may sit unused.

SESSION_IDLE_MINUTES sets the limit (default 15). A missing value means the default; a value that is not a number
between 1 and 480 falls back to the default and says so, so a typo never switches the timeout off.
The check runs when the page is next used (Streamlit only runs code on interaction), not on a timer.
"""
import math
import os

IDLE_VAR = "SESSION_IDLE_MINUTES"
DEFAULT_IDLE_MINUTES = 15
MIN_IDLE_MINUTES, MAX_IDLE_MINUTES = 1, 480


def idle_limit_from_env(env=None) -> tuple[float, str | None]:
    """(minutes, warning)."""
    env = os.environ if env is None else env
    raw = (env.get(IDLE_VAR) or "").strip()
    if not raw:
        return DEFAULT_IDLE_MINUTES, None
    try:
        minutes = float(raw)
        if not (math.isfinite(minutes) and MIN_IDLE_MINUTES <= minutes <= MAX_IDLE_MINUTES):
            raise ValueError
    except ValueError:
        return DEFAULT_IDLE_MINUTES, (f"{IDLE_VAR} must be a number between {MIN_IDLE_MINUTES} and "
                                      f"{MAX_IDLE_MINUTES}; using the default {DEFAULT_IDLE_MINUTES} minutes")
    return minutes, None


def is_expired(last_activity: float, now: float, minutes: float) -> bool:
    """True when strictly more than `minutes` have passed since the last activity (a clock that went backwards is not)."""
    return now - last_activity > minutes * 60
