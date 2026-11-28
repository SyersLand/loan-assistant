import pandas as pd
import streamlit as st

from core import controls, reconciliation
from ui import ai_status
from ui import format as fmt
from ui.session import audited_download, get_conn, require_permission

user = require_permission("report.view")
conn = get_conn()

st.title("Controls & Reconciliation")
st.caption("Output controls and the mapping from the assignment's COSO and COBIT requirements to this prototype.")

tab_rec, tab_map, tab_mon = st.tabs(["Reconciliation", "Control mapping", "AI & security monitoring"])

with tab_rec:
    t = reconciliation.totals(conn)
    c = st.columns(4)
    c[0].metric("Approved (incl. disbursed)", fmt.rp(t["approved_amount"]))
    c[1].metric("Disbursed", fmt.rp(t["disbursed_amount"]), f"{t['disbursed_count']} loan(s)", delta_color="off")
    c[2].metric("Approved, awaiting release", fmt.rp(t["awaiting_release_amount"]))
    c[3].metric("Needing a second approver", t["second_approver_cases"])

    if st.button("Run reconciliation", key="run_reconciliation"):
        st.session_state["reconciliation"] = reconciliation.run_all(conn, user.username, user.role)
    results = st.session_state.get("reconciliation")
    if results is None:
        st.info("Run the reconciliation to re-check every record from the raw tables. Each run is audited.")
    else:
        failed = [r for r in results if not r.passed]
        (st.error if failed else st.success)(
            f"{len(results) - len(failed)} of {len(results)} checks passed." + (" Investigate the failures below." if failed else ""))
        for r in results:
            with st.expander(f"{'✅' if r.passed else '❌'} {r.id} · {r.title}", expanded=not r.passed):
                st.markdown(f"**Control:** {r.control}")
                st.write(r.detail)
                for item in r.items[:50]:
                    st.markdown(f"- {item}")
        report = "\n".join(f"{'PASS' if r.passed else 'FAIL'}  {r.id}  {r.title}: {r.detail}" for r in results)
        audited_download("Download result (text)", report, "reconciliation.txt", "reconciliation_result", user)

with tab_map:
    frameworks = list(controls.by_framework())
    chosen = st.multiselect("Framework", frameworks, default=frameworks)
    shown = [c for c in controls.CONTROLS if c.framework in chosen]
    st.dataframe(pd.DataFrame([{"ID": c.id, "Framework": c.framework, "Control": c.name, "Status": c.status,
                                "Live checks": ", ".join(c.live_checks)} for c in shown]),
                 hide_index=True, width="stretch")
    for c in shown:
        with st.expander(f"{c.id} · {c.name} · {c.status}"):
            st.markdown(f"**How:** {c.implementation}")
            st.markdown(f"**Where:** `{c.where}`")
            if c.tests:
                st.markdown("**Tests:** " + ", ".join(f"`{t}`" for t in c.tests))
            if c.live_checks:
                st.markdown("**Live checks:** " + ", ".join(c.live_checks))
            if c.limitation:
                st.warning(c.limitation)
    audited_download("Download mapping (Markdown table)", controls.to_markdown(shown), "control_mapping.md",
                     "control_mapping", user)

with tab_mon:
    ai_status.render(conn)
    m = reconciliation.monitoring(conn)
    c = st.columns(4)
    c[0].metric("AI explanations", m["explanations"])
    rate = (m["explanation_fallbacks"] / m["explanations"]) if m["explanations"] else 0
    c[1].metric("Replaced by template", m["explanation_fallbacks"], f"{rate:.0%}", delta_color="off",
                help="Model text that failed a safety check. A rising rate means the model needs attention.")
    c[2].metric("Failed logins", m["failed_logins"], f"{m['lockouts']} lockout(s)", delta_color="off")
    c[3].metric("Blocked actions", sum(m["denied_actions"].values()))
    left, right = st.columns(2)
    left.markdown("**Policy answers**")
    left.write(m["policy_answers"] or "none yet")
    left.markdown("**Document extractions**")
    left.write(m["extractions"] or "none yet")
    right.markdown("**Blocked actions (permission denied)**")
    right.write(m["denied_actions"] or "none")
