from __future__ import annotations

import json
import os

import streamlit as st
from dotenv import load_dotenv

from explorer import ExplorationConfig, PossibilityExplorer
from providers import OpenRouterProvider, ProviderError
from storage import HistoryStore

load_dotenv()


def secret_value(name: str, default: str = "") -> str:
    """Read Streamlit Cloud secrets first, then environment variables."""
    try:
        value = st.secrets.get(name)
        if value:
            return str(value)
    except Exception:
        pass
    return os.getenv(name, default)


st.set_page_config(page_title="Possibility Explorer", page_icon="🧭", layout="wide")
st.title("🧭 Possibility Explorer")
st.caption("Explore the space of options before narrowing down. You stay in control of the decision.")

with st.sidebar:
    st.header("Model")
    api_key = st.text_input("OpenRouter API key", value=secret_value("OPENROUTER_API_KEY", ""), type="password",
                            help="For deployment, add this in Streamlit Secrets.")
    model = st.text_input("Model ID", value=secret_value("OPENROUTER_MODEL", "openrouter/free"),
                          help="Use openrouter/free or enter a model ID from OpenRouter.")
    st.caption("Free models are rate-limited. Availability and quotas can change.")
    st.divider()
    st.header("Exploration limits")
    max_depth = st.slider("Expansion depth", 1, 3, 2)
    branches = st.slider("Options per level", 2, 6, 4)
    st.caption("Higher depth and branch counts use more model tokens.")
    st.divider()
    st.markdown("[OpenRouter API keys](https://openrouter.ai/keys)")

store = HistoryStore()
tab_explore, tab_history, tab_about = st.tabs(["Explore", "History", "About"])

with tab_explore:
    problem = st.text_area("What problem or decision are you exploring?", height=130,
        placeholder="Example: How can a small neighbourhood food market improve visibility, parking, family comfort, and repeat visits?")
    context = st.text_area("Context and constraints (optional)", height=90,
        placeholder="What have you tried? What must remain true? Budget, time, people, location, rules...")
    col1, col2 = st.columns([1, 4])
    with col1:
        run = st.button("Explore possibilities", type="primary", use_container_width=True)
    with col2:
        st.caption("Generates options, expands branches, challenges gaps, and records uncertainty.")

    if run:
        if not problem.strip():
            st.warning("Enter a problem first.")
        elif not api_key.strip():
            st.warning("Add your OpenRouter API key in the sidebar.")
        else:
            cfg = ExplorationConfig(max_depth=max_depth, max_children=branches)
            provider = OpenRouterProvider(api_key=api_key.strip(), model=model.strip() or "openrouter/free")
            explorer = PossibilityExplorer(provider, cfg)
            with st.status("Exploring the possibility space…", expanded=True) as status:
                try:
                    result = explorer.run(problem.strip(), context.strip())
                    status.update(label="Exploration complete", state="complete")
                    record_id = store.save(problem.strip(), context.strip(), model.strip() or "openrouter/free", result)
                    st.session_state["latest_result"] = result
                    st.session_state["latest_record_id"] = record_id
                except ProviderError as exc:
                    status.update(label="The model request failed", state="error")
                    st.error(str(exc))
                except Exception as exc:
                    status.update(label="Exploration failed", state="error")
                    st.exception(exc)

    result = st.session_state.get("latest_result")
    if result:
        st.divider()
        st.subheader("Exploration map")
        st.info("This is a structured exploration, not proof that every possible option has been found.")
        st.markdown("### Starting question")
        st.write(result.get("problem", ""))
        st.markdown("### Main possibilities")
        for node in result.get("tree", []):
            with st.expander(f"{node.get('title', 'Untitled option')} · {node.get('status', 'explored')}", expanded=True):
                st.write(node.get("description", ""))
                for key, heading in [("assumptions", "Assumptions"), ("consequences", "Possible consequences"),
                                     ("risks", "Risks and trade-offs"), ("dependencies", "Dependencies")]:
                    if node.get(key):
                        st.markdown(f"**{heading}**")
                        for item in node[key]:
                            st.write(f"- {item}")
                children = node.get("children", [])
                if children:
                    st.markdown("**Options within this option**")
                    for child in children:
                        st.markdown(f"- **{child.get('title', 'Option')}** — {child.get('description', '')}")
                        for grandchild in child.get("children", []):
                            st.markdown(f"  - {grandchild.get('title', 'Sub-option')} — {grandchild.get('description', '')}")
        st.markdown("### Challenge pass")
        challenge = result.get("challenge", {})
        for key, heading in [("overlooked_options", "Potentially overlooked options"),
                              ("assumptions_to_test", "Assumptions to test"), ("conflicts", "Conflicts and tensions"),
                              ("missing_information", "Missing information"), ("questions", "Questions worth asking")]:
            if challenge.get(key):
                st.markdown(f"**{heading}**")
                for item in challenge[key]:
                    st.write(f"- {item}")
        st.markdown("### Coverage and limits")
        for item in result.get("coverage_notes", []):
            st.write(f"- {item}")
        st.download_button("Download exploration JSON", json.dumps(result, ensure_ascii=False, indent=2),
                           file_name="possibility-exploration.json", mime="application/json")
        st.download_button("Download exploration Markdown", PossibilityExplorer.to_markdown(result),
                           file_name="possibility-exploration.md", mime="text/markdown")

with tab_history:
    st.subheader("Saved explorations")
    records = store.list_recent(limit=30)
    if not records:
        st.caption("No saved explorations yet.")
    for record in records:
        with st.expander(f"{record['created_at']} · {record['problem'][:90]}"):
            st.caption(f"Model: {record['model']} · ID: {record['id']}")
            if st.button("Load this exploration", key=f"load-{record['id']}"):
                st.session_state["latest_result"] = record["result"]
                st.success("Loaded. Return to the Explore tab to view it.")

with tab_about:
    st.subheader("What this first version does")
    st.markdown("""
    1. Generates distinct top-level paths.
    2. Expands each path within a controlled depth and branch limit.
    3. Adds assumptions, dependencies, risks, and possible consequences.
    4. Uses a second challenge pass to look for omissions and conflicts.
    5. Saves results locally in SQLite and supports exports.

    **It does not claim:** complete coverage, factual verification, or a correct final decision.
    Model-generated ideas should be checked against real-world evidence.
    """)
    st.caption("Hosted SQLite history is temporary and may not survive restarts.")
