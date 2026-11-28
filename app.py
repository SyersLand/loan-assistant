import streamlit as st

from core import audit
from core.access import ROLE_LABELS, can
from core.auth import authenticate
from core import session_policy
from ui.session import current_user, enforce_idle_timeout, get_conn

st.set_page_config(page_title="AI Loan Underwriting & Compliance Assistant", page_icon="🏦", layout="wide")


def login_screen():
    st.title("AI Loan Underwriting & Compliance Assistant")
    st.caption("Local prototype with synthetic data only. Sign in to continue.")
    notice = st.session_state.pop("_signed_out_notice", None)
    if notice:
        st.warning(notice)
    with st.form("login"):
        username = st.text_input("Username").strip()
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in")
    if submitted:
        user, error = authenticate(get_conn(), username, password)
        if user:
            st.session_state["user"] = user
            st.rerun()
        st.error(error)
    with st.expander("Demo accounts"):
        st.markdown(
            "`analyst1`, `approver1`, `approver2`, `approver3`, `compliance1`, `supervisor1`"
            " — password `demo1234` (synthetic prototype users)."
        )


def build_pages(user):
    pages = [
        st.Page("views/home.py", title="Home", icon="🏠", default=True),
        st.Page("views/applications.py", title="Applications", icon="📂"),
    ]
    if can(user.role, "application.create"):
        pages.append(st.Page("views/new_application.py", title="New Application", icon="➕"))
    pages.append(st.Page("views/policy_assistant.py", title="Policy Assistant", icon="📖"))
    if can(user.role, "report.view"):
        pages.append(st.Page("views/controls.py", title="Controls", icon="🛡️"))
    if can(user.role, "audit.view"):
        pages.append(st.Page("views/audit_log.py", title="Audit Log", icon="📜"))
    if can(user.role, "account.unlock"):
        pages.append(st.Page("views/accounts.py", title="Locked Accounts", icon="🔓"))
    return pages


user = current_user()
if user is not None and enforce_idle_timeout(get_conn()):
    user = None
if user is None:
    login_screen()
    st.stop()

with st.sidebar:
    st.markdown(f"**{user.display_name}**  \n{ROLE_LABELS[user.role]}")
    idle_minutes, idle_warning = session_policy.idle_limit_from_env()
    st.caption(f"Signs out after {idle_minutes:g} min idle")
    if idle_warning:
        st.warning(idle_warning)
    if st.button("Sign out"):
        audit.append(get_conn(), user.username, user.role, "logout", "user", user.username)
        del st.session_state["user"]
        st.session_state.pop("_last_activity", None)
        st.rerun()

st.navigation(build_pages(user)).run()
