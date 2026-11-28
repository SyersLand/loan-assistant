"""The "AI calls today" panel shown to supervisors."""
import streamlit as st

from core.ai.ratelimit import RateLimitGuard
from ui.session import get_ai


def render(conn) -> None:
    provider, warning = get_ai()
    usage = RateLimitGuard(conn).usage()
    today = usage["today"]
    st.subheader("AI usage (Gemini only)")
    st.caption("Counts requests sent to Gemini. Mock mode sends nothing and is not counted.")
    breakdown = f"{today['ok']} ok · {today['failed']} failed · {today['timed_out']} timed out"
    if today["pending"]:
        breakdown += f" · {today['pending']} unfinished"
    c = st.columns(3)
    c[0].metric("AI calls today", f"{usage['used_today']} of {usage['limit_day']}", breakdown, delta_color="off",
                help=f"Counted per Pacific-time day; resets at {usage['resets_at_utc']} UTC. "
                     "Failed and timed-out requests count, and so does the automatic retry. "
                     "Requests refused by a limit are not counted. Cached results and template answers do not count.")
    c[1].metric("Last minute", f"{usage['calls_last_minute']} of {usage['limit_minute']} requests",
                f"{usage['tokens_last_minute']:,} of {usage['limit_tokens']:,} tokens", delta_color="off")
    c[2].metric("Provider", provider.name)
    t = st.columns(2)
    t[0].metric("Input tokens today", f"{usage['tokens_in_today']:,}",
                help="As reported by Gemini for answered requests. Failed or timed-out requests report none.")
    t[1].metric("Output tokens today", f"{usage['tokens_out_today']:,}")
    timeout = getattr(provider, "timeout", None)
    if timeout is not None:
        st.caption(f"Timeout {timeout:g} s per request. One retry after a timeout, HTTP 429 or 5xx.")
    for text in usage["warnings"] + list(getattr(provider, "warnings", ())):
        st.warning(text)
    if warning:
        st.warning(warning)
    if usage["last_problem"]:
        since = usage["ok_since_problem"]
        st.caption(f"Last failed call: {usage['last_problem']} (sent {usage['last_problem_at'].replace('T', ' ')} UTC). "
                   + (f"{since} successful call(s) since then." if since else "No successful call since then."))
    if provider.name.startswith("mock"):
        st.caption("Mock mode: nothing is sent to an external model.")
