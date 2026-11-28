import pandas as pd
import streamlit as st

from core import audit
from ui.session import get_conn, require_permission

user = require_permission("audit.view")
conn = get_conn()

st.title("Audit Log")
st.caption("Append-only and hash-chained. Entries cannot be edited or deleted from the app.")

ok, bad_id = audit.verify_chain(conn)
if ok:
    st.success("Hash chain verified: no tampering detected.")
else:
    st.error(f"Hash chain broken at entry #{bad_id}.")

limit = st.slider("Entries to show (newest first)", 50, 1000, 200, step=50)
rows = audit.recent(conn, limit)
df = pd.DataFrame([dict(r) for r in rows], columns=[
    "id", "ts", "actor", "role", "action", "entity_type", "entity_id", "details",
])

action_filter = st.multiselect("Filter by action", sorted(df["action"].unique()))
if action_filter:
    df = df[df["action"].isin(action_filter)]
st.dataframe(df, width="stretch", hide_index=True)
