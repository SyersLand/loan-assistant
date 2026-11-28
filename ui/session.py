"""Streamlit session helpers: DB connection, current user, idle timeout, permission guard."""
import time

import streamlit as st

from core import audit, auth, db, exports, seed, session_policy
from core.access import can
from core.ai.errors import NOTICE_UNAVAILABLE
from core.ai.providers import MockProvider, get_provider


def get_conn():
    """One connection per browser session (reruns may use different threads, so the thread check is off;
    a session runs one script at a time). Schema, demo users and synthetic data are created on first use."""
    conn = st.session_state.get("_conn")
    if conn is None:
        conn = db.connect(check_same_thread=False)
        db.init_schema(conn)
        auth.seed_demo_users(conn)
        seed.seed_synthetic_data(conn)
        st.session_state["_conn"] = conn
    return conn


def get_ai():
    """(provider, warning) for this browser session. AI_PROVIDER=gemini without a usable key or model name falls
    back to the mock and says so; the app never stops working because the AI is not configured."""
    cached = st.session_state.get("_ai")
    if cached is None:
        try:
            cached = (get_provider(conn=get_conn()), None)
        except (RuntimeError, ValueError) as exc:
            cached = (MockProvider(), f"{NOTICE_UNAVAILABLE}. {exc}")
        st.session_state["_ai"] = cached
    return cached


def current_user() -> auth.User | None:
    return st.session_state.get("user")


def enforce_idle_timeout(conn, now=None) -> bool:
    """Sign the user out when the session has been idle longer than SESSION_IDLE_MINUTES. Returns True if it did.

    Runs at the top of every script run, so it takes effect on the next click after the idle time, not on a timer.
    The sign-out is audited as session.timeout; the person lands on the sign-in screen with a notice."""
    user = current_user()
    if user is None:
        st.session_state.pop("_last_activity", None)
        return False
    minutes, _ = session_policy.idle_limit_from_env()
    now = time.time() if now is None else now
    last = st.session_state.get("_last_activity")
    if last is not None and session_policy.is_expired(last, now, minutes):
        audit.append(conn, user.username, user.role, "session.timeout", "user", user.username,
                     {"idle_minutes": minutes})
        for key in ("user", "open_loan", "_flash", "_last_activity"):
            st.session_state.pop(key, None)
        st.session_state["_signed_out_notice"] = (
            f"You were signed out after {minutes:g} minutes without activity. Sign in again to continue.")
        return True
    st.session_state["_last_activity"] = now
    return False


def audited_download(label: str, data, file_name: str, kind: str, user, **kwargs):
    """A download button whose click is written to the audit log (`export.downloaded`).

    The entry is written when the button is pressed; the browser saves the file itself. Every download in the app
    goes through here (a test fails on a bare st.download_button anywhere else)."""
    def log_click():
        exports.record_export(get_conn(), user.username, user.role, kind, file_name, data)

    return st.download_button(label, data, file_name=file_name, on_click=log_click, **kwargs)


def flash(kind: str, message: str) -> None:
    """Show a message on the next run (survives st.rerun)."""
    st.session_state["_flash"] = (kind, message)


def show_flash() -> None:
    item = st.session_state.pop("_flash", None)
    if item:
        getattr(st, item[0])(item[1])


def open_application(loan_id: str) -> None:
    st.session_state["open_loan"] = loan_id
    st.switch_page("views/applications.py")


def require_permission(permission: str) -> auth.User:
    """Defense in depth: each page re-checks, even though the navigation hides it."""
    user = current_user()
    if user is None or not can(user.role, permission):
        st.error("You do not have access to this page.")
        st.stop()
    return user
