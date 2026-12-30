import streamlit as st

from tracker import assistant, ui

MAX_AI_QUESTIONS = 15  # per visit, to protect the API budget
EXAMPLES = ["Why was Central late in October?",
            "Tỷ lệ đúng giờ tháng 11/2026?",
            "Lowest occupancy by region in September"]


def get_client():
    try:
        key = st.secrets.get("ANTHROPIC_API_KEY", "")
    except FileNotFoundError:
        return None
    if not key.startswith("sk-"):
        return None
    import anthropic
    return anthropic.Anthropic(api_key=key, timeout=30, max_retries=1)


st.title("Ask the Data")
client = get_client()
st.session_state.setdefault("chat", [])
st.session_state.setdefault("ai_used", 0)
use_ai = client is not None and st.session_state.ai_used < MAX_AI_QUESTIONS
st.caption(("AI mode: Claude chooses what to look up" if use_ai else "Rule-based mode: keywords choose what to look up")
           + ", then Python calculates the answer. Ask in English or Vietnamese.")

clicked = None
for i, (col, text) in enumerate(zip(st.columns(len(EXAMPLES)), EXAMPLES)):
    if col.button(text, key=f"example_{i}", width="stretch"):
        clicked = text


def show_calls(calls):
    if calls:
        with st.expander("How this was calculated"):
            for c in calls:
                st.markdown(f"Tool: `{c['tool']}`")
                st.json(c["input"], expanded=False)
                rows = c["result"].get("rows")
                if rows:
                    st.dataframe(rows, hide_index=True)


for m in st.session_state.chat:
    with st.chat_message(m["role"]):
        st.markdown(m["text"])
        show_calls(m.get("calls"))

question = st.chat_input("Ask about on-time, occupancy, incidents...", max_chars=300) or clicked
if question:
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        with st.spinner("Looking it up..."):
            if use_ai:
                st.session_state.ai_used += 1
                try:
                    answer, calls = assistant.ask_ai(question, client, ui.table)
                except Exception as e:  # keep the demo working if the API is down
                    print(f"AI mode failed: {type(e).__name__}")
                    answer, calls = assistant.ask_rules(question, ui.table)
                    answer += "\n\n*AI mode is unavailable, so this used rule-based mode.*"
            else:
                answer, calls = assistant.ask_rules(question, ui.table)
        st.markdown(answer)
        show_calls(calls)
    st.session_state.chat += [{"role": "user", "text": question},
                              {"role": "assistant", "text": answer, "calls": calls}]
