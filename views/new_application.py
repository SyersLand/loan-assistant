import streamlit as st

from core import intake
from core import policy_params as P
from ui import format as fmt
from ui.session import flash, get_conn, require_permission

user = require_permission("application.create")
conn = get_conn()

st.title("New Application")
st.caption("Register a loan request for an existing (synthetic) customer. Inputs are validated on entry (INP-1). "
           "Documents then go through AI extraction before the rule checks can run.")

customers = {r["id"]: f"{r['id']} · {r['full_name']}" for r in
             conn.execute("SELECT id, full_name FROM applicants ORDER BY id")}
customer = st.selectbox("Customer", list(customers), format_func=customers.get)
product = st.selectbox("Product", list(P.PRODUCT_LIMITS))
max_amount, max_tenor = P.PRODUCT_LIMITS[product]
amount = st.number_input(f"Amount (Rp, max {max_amount:,})", min_value=0, step=1_000_000, value=50_000_000)
tenor = st.number_input(f"Tenor (months, max {max_tenor})", min_value=0, step=1, value=24)
purpose = st.text_input("Purpose")
collateral_type, collateral_value = None, None
if product != "personal":
    collateral_type = st.selectbox("Collateral type", ["vehicle", "property"])
    collateral_value = st.number_input("Claimed collateral value (Rp)", min_value=0, step=1_000_000, value=0)

mode = st.radio("Documents", ["Copy the customer's latest document pack", "Paste document text"], key="doc_mode")
doc_texts = {}
if mode.startswith("Copy"):
    doc_texts = intake.latest_document_pack(conn, customer)
    st.caption(f"{len(doc_texts)} document(s) will be copied from the customer's latest application.")
else:
    for doc_type in intake.DOC_TYPES:
        doc_texts[doc_type] = st.text_area(fmt.DOC_LABELS[doc_type], key=f"paste_{doc_type}", height=120)

if st.button("Create application"):
    try:
        loan_id = intake.create_application(conn, customer, product, int(amount), int(tenor), purpose,
                                            collateral_type, int(collateral_value) if collateral_value else None,
                                            doc_texts, user.username, user.role)
    except intake.IntakeError as exc:
        for issue in exc.issues:
            st.error(issue)
    except PermissionError as exc:
        st.error(str(exc))
    else:
        flash("success", f"{loan_id} created. Next: extract the documents, then run the rule checks.")
        st.session_state["open_loan"] = loan_id
        st.switch_page("views/applications.py")
