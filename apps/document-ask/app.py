"""Streamlit chat UI over the RAG agent in backend/.

Run: uv run streamlit run app.py
"""

import streamlit as st

from backend import run_llm

st.set_page_config(page_title="Govt Job Finder", page_icon="💼")
st.title("💼 Govt Job Finder")
st.caption("Ask about Indian government job openings. Answers come only from the indexed listings.")

# Chat history lives in session state so it survives Streamlit's rerun-on-every-input.
if "messages" not in st.session_state:
    st.session_state.messages = []


def render_sources(sources: list[dict]) -> None:
    """Show the retrieved listings the answer was built from."""
    if not sources:
        return
    with st.expander(f"Sources ({len(sources)})"):
        for i, src in enumerate(sources, start=1):
            link = src["url"]
            st.markdown(f"**{i}.** [{link}]({link})" if link else f"**{i}.** _no link_")
            st.caption(src["snippet"])


with st.sidebar:
    if st.button("Clear chat"):
        st.session_state.messages = []
        st.rerun()

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        render_sources(msg.get("sources", []))

if question := st.chat_input("e.g. Upcoming UP govt jobs for graduates?"):
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        with st.spinner("Searching listings..."):
            try:
                result = run_llm(question)
            except Exception as e:  # show the failure in the UI instead of a stack trace page
                st.error(f"Something went wrong: {e}")
                st.stop()

        # Keep only what the UI needs; Document objects are deduped by URL.
        sources, seen = [], set()
        for doc in result["context"]:
            url = doc.metadata.get("url")
            key = url or doc.page_content
            if key in seen:
                continue
            seen.add(key)
            snippet = doc.page_content
            sources.append({"url": url, "snippet": snippet[:300] + ("…" if len(snippet) > 300 else "")})

        st.markdown(result["answer"])
        render_sources(sources)

    st.session_state.messages.append(
        {"role": "assistant", "content": result["answer"], "sources": sources}
    )
