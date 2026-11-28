"""Errors and user-facing notices shared by the AI adapter, the service layer and the screens."""
from core.ai.ratelimit import LimitReached  # noqa: F401  (re-exported so callers import both from here)

NOTICE_LIMIT = "AI limit reached, using template"
NOTICE_UNAVAILABLE = "AI unavailable, using template"


class AIUnavailable(Exception):
    """The model could not give a usable answer (call failed, or output malformed twice). The app falls back."""


class MalformedOutput(Exception):
    """The model replied, but not in the expected format."""


def limit_detail(exc: BaseException) -> str | None:
    """Which limit was hit, for example "limit of 4 requests per minute reached". None for other errors."""
    return str(exc) if isinstance(exc, LimitReached) else None


def notice_for(exc: BaseException) -> str | None:
    if isinstance(exc, LimitReached):
        return NOTICE_LIMIT
    if isinstance(exc, AIUnavailable):
        return NOTICE_UNAVAILABLE
    return None
