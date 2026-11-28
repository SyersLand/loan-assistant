import streamlit as st

from core.ai.service import ask_policy
from ui.session import get_ai, get_conn, require_permission

user = require_permission("application.view")
provider, ai_warning = get_ai()

st.title("Policy Assistant")
st.caption(f"Answers come only from the lending policy text and cite the section. Provider: {provider.name}. "
           "It cannot decide loans and never uses gender, religion or ethnicity.")
if ai_warning:
    st.warning(ai_warning)

with st.form("policy_question"):
    question = st.text_input("Ask about the policy", placeholder="When is a second approver needed?")
    asked = st.form_submit_button("Ask")

if asked:
    answer = ask_policy(get_conn(), provider, question, user.username, user.role)
    if answer.status == "answered":
        st.success("From the policy")
    elif answer.status == "refused":
        st.warning("I can't help with that, but here is what the policy says" if answer.citations else "Refused")
    else:
        st.info("Not covered by the policy")
    if answer.notice:
        reason = f" ({answer.notice_detail})" if answer.notice_detail else ""
        st.warning(f"{answer.notice}{reason}. The answer below quotes the policy text directly.")
    st.markdown(answer.text.replace("\n", "\n\n"))
    if answer.cached:
        st.caption("Reused an earlier answer: no AI call was made.")
    if answer.citations:
        st.caption("Sections: " + ", ".join(answer.citations))

st.divider()
st.caption("Examples: What is the DSR limit? · When is a second approver needed? · "
           "What is the cash reporting threshold? · How is structuring defined?")
