import pandas as pd
import streamlit as st

from core import workflow
from core.access import ROLE_LABELS
from ui import ai_status
from ui import format as fmt
from ui.session import get_conn, open_application, require_permission, show_flash

user = require_permission("application.view")
conn = get_conn()

show_flash()
st.title("Home")
st.write(f"Signed in as **{user.display_name}** ({ROLE_LABELS[user.role]}).")

counts = {s: 0 for s in workflow.STATUSES}
for r in conn.execute("SELECT status, COUNT(*) AS n FROM applications GROUP BY status"):
    counts[r["status"]] = r["n"]
st.subheader("Pipeline")
cols = st.columns(len(workflow.STATUSES))
for col, status in zip(cols, workflow.STATUSES):
    col.metric(fmt.status_label(status), counts[status])

st.subheader("Waiting for you")
queue = workflow.queue_for(conn, user.role, user.username)
if not queue:
    st.info("Nothing is waiting for you right now.")
for loan_id in queue[:15]:
    a = conn.execute("SELECT a.*, p.full_name FROM applications a JOIN applicants p ON p.id = a.applicant_id"
                     " WHERE a.id=?", (loan_id,)).fetchone()
    c = st.columns([1, 3, 2, 3, 1])
    c[0].write(f"**{loan_id}**")
    c[1].write(a["full_name"])
    c[2].write(fmt.rp(a["amount"]))
    c[3].write(fmt.status_label(a["status"]))
    if c[4].button("Open", key=f"open_{loan_id}"):
        open_application(loan_id)
if len(queue) > 15:
    st.caption(f"... and {len(queue) - 15} more. Use the Applications page.")

if user.role == "supervisor":
    ai_status.render(conn)
    st.subheader("Oversight")
    rows = conn.execute(
        "SELECT created_at, application_id, event, actor, note FROM workflow_events"
        " WHERE event IN ('reopened','disbursed') OR event LIKE 'reject%' ORDER BY id DESC LIMIT 10").fetchall()
    if rows:
        st.caption("Latest rejections, reopenings and disbursements")
        st.dataframe(pd.DataFrame([dict(r) for r in rows]), hide_index=True, width="stretch")
    else:
        st.caption("No rejections, reopenings or disbursements yet.")
