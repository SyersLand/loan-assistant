import pandas as pd
import streamlit as st

from core import policy_params as P
from core import workflow
from ui import application_view
from ui import format as fmt
from ui.session import get_conn, require_permission

user = require_permission("application.view")
conn = get_conn()

st.title("Applications")

rows = []
for a in conn.execute(
        "SELECT a.id, a.product, a.amount, a.status, p.full_name FROM applications a"
        " JOIN applicants p ON p.id = a.applicant_id ORDER BY a.id"):
    run = workflow.latest_run(conn, a["id"])
    result = run[2] if run else None
    rows.append({
        "Loan": a["id"], "Customer": a["full_name"], "Product": a["product"], "Amount": fmt.rp(a["amount"]),
        "Status": fmt.status_label(a["status"]), "_status": a["status"],
        "Risk": (fmt.RISK_ICONS.get(result["risk_level"], "") + " " + result["risk_level"]) if result and result["valid"] else "-",
        "Flags": len(result["flags"]) if result and result["valid"] else None,
        "2nd approver": "yes" if a["amount"] > P.SECOND_APPROVER_THRESHOLD else "",
    })
df = pd.DataFrame(rows)

left, right = st.columns([3, 2])
wanted = left.multiselect("Status", [workflow.STATUS_LABELS[s] for s in workflow.STATUSES])
search = right.text_input("Search loan or customer")
if wanted:
    df = df[df["_status"].isin([s for s in workflow.STATUSES if workflow.STATUS_LABELS[s] in wanted])]
if search:
    mask = df["Loan"].str.contains(search, case=False) | df["Customer"].str.contains(search, case=False)
    df = df[mask]
df = df.reset_index(drop=True)

event = st.dataframe(df.drop(columns="_status"), hide_index=True, width="stretch",
                     on_select="rerun", selection_mode="single-row", key="applications_table")
if event.selection.rows:
    st.session_state["open_loan"] = df.iloc[event.selection.rows[0]]["Loan"]

loan_id = st.session_state.get("open_loan")
if loan_id:
    st.divider()
    application_view.render(conn, user, loan_id)
else:
    st.caption("Select a row to open an application.")
