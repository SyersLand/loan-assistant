import pandas as pd
import streamlit as st

from core import auth
from core.access import ROLE_LABELS
from ui.session import flash, get_conn, require_permission, show_flash

user = require_permission("account.unlock")
conn = get_conn()

show_flash()
st.title("Locked Accounts")
st.caption(f"An account locks for {auth.LOCK_MINUTES} minutes after {auth.MAX_FAILED_ATTEMPTS} failed sign-ins. "
           "A supervisor can lift the lock early. The reason is written to the audit log. You cannot unlock "
           "your own account.")

locked = auth.locked_accounts(conn)
if not locked:
    st.info("No account is locked right now.")
    st.stop()

st.dataframe(pd.DataFrame([{"Username": r["username"], "Name": r["display_name"], "Role": ROLE_LABELS[r["role"]],
                            "Locked until (UTC)": r["locked_until"][:19].replace("T", " ")} for r in locked]),
             hide_index=True, width="stretch")

with st.form("unlock"):
    target = st.selectbox("Account to unlock", [r["username"] for r in locked], key="unlock_user")
    reason = st.text_area("Reason (written to the audit log)", key="unlock_reason",
                          placeholder="For example: user confirmed by phone that they mistyped the password.")
    submitted = st.form_submit_button("Unlock account")
if submitted:
    try:
        auth.unlock_account(conn, user.username, user.role, target, reason)
    except auth.UnlockError as exc:
        st.error(str(exc))
    else:
        flash("success", f"{target} is unlocked.")
        st.rerun()
