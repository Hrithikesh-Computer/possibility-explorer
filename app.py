from __future__ import annotations

import hmac
import json
import os
import uuid

import streamlit as st
from dotenv import load_dotenv

from explorer import ExplorationConfig, PossibilityExplorer
from providers import (
    OpenRouterProvider, GeminiProvider, GroqProvider, CerebrasProvider,
    CloudflareWorkersAIProvider, ProviderError,
)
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


def require_access() -> str:
    """Resolve a named OIDC owner, anonymous public session, or password session."""
    auth_mode = secret_value("AUTH_MODE", "password").strip().lower()
    if auth_mode == "public":
        # Public access is intentionally anonymous. Keep saved history and quota
        # scoped to a random browser session; never use a shared public owner ID.
        return "public-session:" + st.session_state.setdefault("session_id", uuid.uuid4().hex)
    if auth_mode == "oidc":
        user = st.user
        if not user.is_logged_in:
            st.login()
            st.stop()
        subject = getattr(user, "sub", None)
        if not subject:
            st.error("The identity provider did not return a stable subject. Access is blocked.")
            st.stop()
        from cloud_storage import stable_owner_id

        return stable_owner_id(str(subject))
    if auth_mode != "password":
        st.error("AUTH_MODE must be 'public', 'oidc', or 'password'.")
        st.stop()

    configured_password = secret_value("APP_ACCESS_PASSWORD")
    if not configured_password:
        st.error(
            "This app is locked. Configure APP_ACCESS_PASSWORD in Streamlit secrets "
            "or the server environment before using it."
        )
        st.stop()
    if st.session_state.get("authenticated"):
        return "session:" + st.session_state.setdefault("session_id", uuid.uuid4().hex)
    st.title("Possibility Explorer — private access")
    with st.form("access-gate"):
        entered_password = st.text_input("Access password", type="password")
        submitted = st.form_submit_button("Unlock")
    if submitted:
        if hmac.compare_digest(entered_password, configured_password):
            st.session_state["authenticated"] = True
            st.session_state.setdefault("session_id", uuid.uuid4().hex)
            st.rerun()
        st.error("Incorrect access password.")
    st.stop()


st.set_page_config(page_title="Possibility Explorer", page_icon="🧭", layout="wide")

st.markdown(
    """<style>
@import url("https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@500;600;700;800&display=swap");
:root {
  color-scheme: light;
  --color-canvas: #F7F8FA; --color-surface: #FFFFFF; --color-surface-subtle: #EEF1F6;
  --color-ink: #172033; --color-muted: #5F6B7A; --color-disabled: #778395;
  --color-border: #DDE3EC; --color-accent: #3157D5; --color-accent-subtle: #E9EEFF;
  --color-deep: #111A2E; --color-on-dark: #F7F9FC; --color-on-dark-muted: #C3CDE0;
  --color-accent-soft: #B9F3DD; --color-success: #18734E; --color-warning: #8A5A00;
  --color-danger: #B42318; --color-info: #2458A6;
  --font-display: "Manrope", system-ui, sans-serif; --font-body: "DM Sans", system-ui, sans-serif;
  --radius-control: 10px; --radius-card: 16px; --radius-feature: 22px;
}
[data-testid="stAppViewContainer"] { background: var(--color-canvas); color: var(--color-ink); font-family: var(--font-body); }
[data-testid="stHeader"] { background: rgba(255,255,255,.94); border-bottom: 1px solid var(--color-border); }
.block-container { max-width: 1280px; padding-top: 2.1rem; padding-bottom: 4rem; }
h1,h2,h3,h4 { color: var(--color-ink); font-family: var(--font-display); letter-spacing: -.03em; }
h1 { font-weight: 800; } h2,h3 { font-weight: 700; }
p,li { line-height: 1.65; }
[data-testid="stSidebar"] { background: var(--color-surface); border-right: 1px solid var(--color-border); }
[data-testid="stSidebar"] * { color: var(--color-ink); }
[data-testid="stSidebar"] input,[data-testid="stSidebar"] textarea,[data-testid="stSidebar"] [data-baseweb="select"] * { color: var(--color-ink); }
[data-testid="stMetric"] { padding: 1rem 1.1rem; background: var(--color-surface); border: 1px solid var(--color-border); border-radius: var(--radius-card); box-shadow: none; }
[data-testid="stMetricLabel"] { color: var(--color-muted); font-weight: 600; }
[data-testid="stMetricValue"] { color: var(--color-ink); font-weight: 750; }
[data-testid="stTabs"] [role="tablist"] { gap: .4rem; border-bottom: 1px solid var(--color-border); }
[data-testid="stTabs"] [role="tab"] { border-radius: var(--radius-control) var(--radius-control) 0 0; font-weight: 650; }
[data-testid="stTabs"] [aria-selected="true"] { color: var(--color-accent); border-bottom-color: var(--color-accent); }
[data-testid="stExpander"] { border: 1px solid var(--color-border); border-radius: var(--radius-card); background: var(--color-surface); overflow: hidden; }
[data-testid="stDataFrame"],[data-testid="stTable"] { border: 1px solid var(--color-border); border-radius: var(--radius-control); overflow: hidden; }
[data-testid="stTextInput"] input,[data-testid="stTextArea"] textarea,[data-testid="stNumberInput"] input,[data-testid="stSelectbox"] [data-baseweb="select"],[data-testid="stMultiSelect"] [data-baseweb="select"] { border-radius: var(--radius-control); }
.stButton button,[data-testid="stFormSubmitButton"] button { min-height: 2.75rem; border-radius: var(--radius-control); font-weight: 650; padding-inline: 1.2rem; }
.stButton button[kind="primary"],[data-testid="stFormSubmitButton"] button[kind="primary"] { background: var(--color-accent); border-color: var(--color-accent); color: #FFFFFF; }
[data-testid="stAlert"] { border-radius: var(--radius-control); }
button:focus-visible,a:focus-visible,input:focus-visible,textarea:focus-visible,[role="tab"]:focus-visible,[data-baseweb="select"]:focus-within { outline: 2px solid var(--color-accent) !important; outline-offset: 2px; }
@media (max-width:700px) { .block-container { padding: 1.3rem 1rem 3rem; } h1 { font-size: 1.9rem; } [data-testid="stMetric"] { padding: .8rem; } }
@media (prefers-reduced-motion:reduce) { *,*::before,*::after { animation-duration:.01ms !important; animation-iteration-count:1 !important; transition-duration:.01ms !important; scroll-behavior:auto !important; } }
</style>""",
    unsafe_allow_html=True,
)

owner_id = require_access()
st.title("🧭 Possibility Explorer")
st.caption("Turn an open-ended decision into a structured map of options, trade-offs, and questions worth validating.")
st.markdown("[Source repository](https://github.com/Hrithikesh-Computer/possibility-explorer) · [GitHub profile](https://github.com/Hrithikesh-Computer) · [Portfolio](https://my-portfolio-a9ec7.web.app/)")
st.caption("The hosted app may take time to start after inactivity. Each inference provider has separate quotas and availability; 429/503 responses may require waiting or choosing another configured provider. The app does not silently switch providers or make paid requests.")

intro = st.columns(3)
intro[0].markdown("**1 · Frame the decision** — Describe the outcome you need and the constraints that matter.")
intro[1].markdown("**2 · Explore different paths** — Compare practical, incremental, collaborative, and longer-term options.")
intro[2].markdown("**3 · Challenge the map** — Surface assumptions, risks, missing information, and next questions.")
st.info("Use this workspace to widen your thinking—not to delegate the final decision. Model-generated options are starting points and need real-world verification.")

with st.sidebar:
    if secret_value("AUTH_MODE", "password").strip().lower() == "oidc":
        st.caption("Signed in with your identity provider.")
        if st.button("Sign out", use_container_width=True):
            st.logout()
            st.stop()
    st.header("Model provider")
    provider_name = st.selectbox("Provider", ["Groq", "OpenRouter", "Google Gemini", "Cerebras", "Cloudflare Workers AI"])
    provider = None
    effective_streaming = False
    reasoning_enabled = False
    if provider_name == "OpenRouter":
        api_key_input = st.text_input(
            "OpenRouter API key",
            type="password",
            placeholder="Use the configured server key or enter a temporary key",
        )
        api_key = api_key_input.strip() or secret_value("OPENROUTER_API_KEY")
        model = st.text_input("Model ID", value=secret_value("OPENROUTER_MODEL", "openrouter/free"))
        reasoning_enabled = st.checkbox("Enable model reasoning", value=False)
        streaming_enabled = st.checkbox("Stream responses", value=True)
        effective_streaming = streaming_enabled and not reasoning_enabled
        if api_key.strip():
            provider = OpenRouterProvider(api_key.strip(), model.strip() or "openrouter/free", reasoning_enabled=reasoning_enabled, stream=effective_streaming)
    elif provider_name == "Google Gemini":
        api_key_input = st.text_input(
            "Gemini API key",
            type="password",
            placeholder="Use the configured server key or enter a temporary key",
        )
        api_key = api_key_input.strip() or secret_value("GEMINI_API_KEY")
        model = st.text_input("Gemini model ID", value=secret_value("GEMINI_MODEL", "gemini-2.5-flash"))
        if api_key.strip():
            provider = GeminiProvider(api_key.strip(), model.strip())
    elif provider_name == "Groq":
        # Read credentials only from server-side configuration. Never echo a
        # stored API key into a browser input widget.
        api_key = secret_value("GROQ_API_KEY")
        model = st.text_input("Groq model ID", value=secret_value("GROQ_MODEL", "openai/gpt-oss-120b"))
        effective_streaming = st.checkbox("Stream responses", value=True)
        if api_key.strip():
            st.caption("Groq API key: configured securely.")
            provider = GroqProvider(api_key.strip(), model.strip(), stream=effective_streaming)
        else:
            st.warning("Groq API key is not configured. Add GROQ_API_KEY in Streamlit Cloud → App settings → Secrets.")
    elif provider_name == "Cerebras":
        api_key_input = st.text_input(
            "Cerebras API key",
            type="password",
            placeholder="Use the configured server key or enter a temporary key",
        )
        api_key = api_key_input.strip() or secret_value("CEREBRAS_API_KEY")
        model = st.text_input("Cerebras model ID", value=secret_value("CEREBRAS_MODEL", ""))
        effective_streaming = st.checkbox("Stream responses", value=True)
        if api_key.strip() and model.strip():
            provider = CerebrasProvider(api_key.strip(), model.strip(), stream=effective_streaming)
    else:
        api_token_input = st.text_input(
            "Cloudflare API token",
            type="password",
            placeholder="Use the configured server token or enter a temporary token",
        )
        api_token = api_token_input.strip() or secret_value(
            "CLOUDFLARE_API_TOKEN", secret_value("CLOUDFLARE_AUTH_TOKEN", "")
        )
        account_id = st.text_input("Cloudflare account ID", value=secret_value("CLOUDFLARE_ACCOUNT_ID", ""))
        model = st.text_input("Workers AI model ID", value=secret_value("CLOUDFLARE_MODEL", "@cf/deepseek-ai/deepseek-v4.1-flash-1017"))
        st.warning("DeepSeek V4.1 Flash requires Cloudflare Workers Paid or prepaid AI Gateway credits. It is not included in standard Workers Free billing.")
        if api_token.strip() and account_id.strip():
            provider = CloudflareWorkersAIProvider(api_token.strip(), account_id.strip(), model.strip())
    st.caption("Each provider has separate credentials, quotas, and model availability. No automatic paid-provider fallback is performed.")
    st.divider()
    st.header("Exploration limits")
    max_depth = st.slider("Expansion depth", 1, 3, 2)
    branches = st.slider("Options per level", 2, 6, 4)
    st.caption("Higher depth and branch counts use more model tokens.")
    st.markdown("[OpenRouter](https://openrouter.ai/keys) · [Gemini](https://aistudio.google.com/apikey) · [Groq](https://console.groq.com/keys) · [Cerebras](https://cloud.cerebras.ai/) · [Cloudflare](https://dash.cloudflare.com/)")

storage_backend = secret_value("STORAGE_BACKEND", "sqlite").strip().lower()
if secret_value("AUTH_MODE", "password").strip().lower() == "oidc" and storage_backend != "firestore":
    st.error("OIDC mode requires STORAGE_BACKEND=firestore. Refusing to use local session storage for named-user accounts.")
    st.stop()
if storage_backend == "firestore":
    from cloud_storage import FirestoreHistoryStore

    try:
        store = FirestoreHistoryStore()
    except Exception as exc:
        st.error(f"Firestore initialization failed: {exc}")
        st.caption(
            "Diagnostic details are deliberately limited to configuration checks and "
            "exception type. Secret values and private keys are never displayed."
        )
        st.stop()
elif storage_backend == "sqlite":
    store = HistoryStore()
else:
    st.error("STORAGE_BACKEND must be either 'sqlite' or 'firestore'.")
    st.stop()

try:
    max_explorations_per_hour = int(secret_value("MAX_EXPLORATIONS_PER_HOUR", "5"))
except ValueError:
    max_explorations_per_hour = 5
max_explorations_per_hour = max(1, min(max_explorations_per_hour, 25))
tab_explore, tab_history, tab_about = st.tabs(["Explore", "History", "About"])

with tab_explore:
    st.subheader("Start with the decision—not the solution")
    st.caption("A useful prompt names the outcome, the people affected, and at least one real constraint.")
    problem = st.text_area("What decision or outcome are you working towards?", height=130, max_chars=4000,
        placeholder="Example: How could a neighbourhood food market attract more repeat visits without increasing fixed costs?")
    context = st.text_area("What should the options take into account? (optional)", height=100, max_chars=6000,
        placeholder="Budget, timeline, people, location, existing attempts, non-negotiables, risks, or known constraints...")
    st.caption("Tip: separate what you know from what you assume. The challenge pass will help identify what still needs checking.")
    col1, col2 = st.columns([1, 4])
    with col1:
        run = st.button("Explore possibilities", type="primary", use_container_width=True)
    with col2:
        st.caption("Maps options, expands branches, challenges gaps, and records uncertainty.")

    if run:
        if not problem.strip():
            st.warning("Enter a problem first.")
        elif len(problem) > 4000 or len(context) > 6000:
            st.warning("Keep the problem under 4,000 characters and context under 6,000 characters.")
        elif provider is None:
            st.warning(f"Add valid credentials and a model for {provider_name} in the sidebar.")
        elif not store.consume_quota(owner_id, limit=max_explorations_per_hour):
            st.warning(
                f"Usage limit reached: {max_explorations_per_hour} explorations per hour. "
                "Wait for the rolling limit to reset."
            )
        else:
            explorer = PossibilityExplorer(
                provider,
                ExplorationConfig(max_depth=max_depth, max_children=branches),
            )
            live_output = st.empty()
            partial_text = [""]

            def show_delta(delta: str) -> None:
                partial_text[0] += delta
                live_output.code(partial_text[0][-12000:], language="text")

            with st.status("Exploring the possibility space…", expanded=True) as status:
                try:
                    result = explorer.run(
                        problem.strip(),
                        context.strip(),
                        on_delta=show_delta if effective_streaming else None,
                    )
                    live_output.empty()
                    status.update(label="Exploration complete", state="complete")
                    record_id = store.save(
                        owner_id, problem.strip(), context.strip(), provider.model_name, result
                    )
                    st.session_state["latest_result"] = result
                    st.session_state["latest_record_id"] = record_id
                    st.session_state["latest_settings"] = {
                        "model": provider.model_name,
                        "provider": provider_name,
                        "reasoning_enabled": reasoning_enabled,
                        "streaming_enabled": effective_streaming,
                    }
                except ProviderError as exc:
                    live_output.empty()
                    status.update(label="The model request failed", state="error")
                    st.error(str(exc))
                except Exception:
                    live_output.empty()
                    status.update(label="Exploration failed", state="error")
                    st.error("Unexpected application error. Check the server logs; sensitive details are hidden from this page.")

    result = st.session_state.get("latest_result")
    if result:
        settings = st.session_state.get("latest_settings", {})
        st.divider()
        tree_nodes = result.get("tree", [])
        def count_nodes(nodes):
            return sum(1 + count_nodes(node.get("children", [])) for node in nodes if isinstance(node, dict))
        challenge = result.get("challenge", {})
        challenge_count = sum(len(challenge.get(key, [])) for key in
                              ("overlooked_options", "assumptions_to_test", "conflicts", "missing_information", "questions"))
        metrics = st.columns(3)
        metrics[0].metric("Top-level paths", len(tree_nodes))
        metrics[1].metric("Total mapped options", count_nodes(tree_nodes))
        metrics[2].metric("Review prompts", challenge_count)
        st.subheader("Your option map")
        st.caption("Open each path to inspect its assumptions, dependencies, risks, consequences, and possible next steps.")
        st.caption(
            f"Provider: {settings.get('provider', 'Unknown')} · Model: {settings.get('model', result.get('model', 'unknown'))} · "
            f"Reasoning: {'on' if settings.get('reasoning_enabled') else 'off'} · "
            f"Streaming: {'on' if settings.get('streaming_enabled') else 'off'}"
        )
        st.info("This is a structured exploration, not proof that every possible option has been found.")
        st.markdown("### Starting question")
        st.write(result.get("problem", ""))
        st.markdown("### Visual option map")
        if tree_nodes:
            dot_lines = [
                "digraph options {",
                '  graph [rankdir=LR, bgcolor="transparent", pad="0.25", nodesep="0.35", ranksep="0.65"];',
                '  node [shape=box, style="rounded,filled", fillcolor="#E9EEFF", color="#3157D5", fontname="Arial", fontsize=10, margin="0.14,0.09"];',
                '  edge [color="#778395", arrowsize=0.7];',
            ]
            visual_count = [0]
            def add_option_node(node, parent_id=None, depth=0):
                if visual_count[0] >= 80 or not isinstance(node, dict):
                    return
                node_id = f"option_{visual_count[0]}"
                visual_count[0] += 1
                title = str(node.get("title") or "Untitled option").replace("\\n", " ")[:52]
                dot_lines.append(f"  {node_id} [label={json.dumps(title)}];")
                if parent_id:
                    dot_lines.append(f"  {parent_id} -> {node_id};")
                for child in node.get("children", []):
                    add_option_node(child, node_id, depth + 1)
            for root_node in tree_nodes:
                add_option_node(root_node)
            dot_lines.append("}")
            st.graphviz_chart("\n".join(dot_lines), use_container_width=True)
            if visual_count[0] >= 80:
                st.caption("The visual map is capped at 80 nodes for readability. Full details remain available below.")
        st.markdown("### Main possibilities")
        for index, node in enumerate(tree_nodes, start=1):
            with st.expander(f"{index:02d} · {node.get('title', 'Untitled option')} · {node.get('status', 'explored')}", expanded=True):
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
        st.caption("Treat these as review prompts. Resolve important questions with primary sources, subject-matter experts, or direct measurement.")
        challenge = result.get("challenge", {})
        for key, heading in [("overlooked_options", "Potentially overlooked options"),
                              ("assumptions_to_test", "Assumptions to test"), ("conflicts", "Conflicts and tensions"),
                              ("missing_information", "Missing information"), ("questions", "Questions worth asking")]:
            if challenge.get(key):
                st.markdown(f"**{heading}**")
                for item in challenge[key]:
                    st.write(f"- {item}")
        st.markdown("### Coverage and limits")
        st.caption("The map is bounded by the selected depth and branch count. It is not exhaustive, fact-checked, or a recommendation.")
        for item in result.get("coverage_notes", []):
            st.write(f"- {item}")
        st.download_button("Download exploration JSON", json.dumps(result, ensure_ascii=False, indent=2),
                           file_name="possibility-exploration.json", mime="application/json")
        st.download_button("Download exploration Markdown", PossibilityExplorer.to_markdown(result),
                           file_name="possibility-exploration.md", mime="text/markdown")

with tab_history:
    st.subheader("Your saved explorations")
    st.caption("History is scoped to the signed-in identity or current password session, depending on the configured access mode.")
    records = store.list_recent(owner_id, limit=30)
    if not records:
        st.caption("No saved explorations yet.")
    for record in records:
        with st.expander(f"{record['created_at']} · {record['problem'][:90]}"):
            st.caption(f"Model: {record['model']} · ID: {record['id']}")
            if st.button("Load this exploration", key=f"load-{record['id']}"):
                st.session_state["latest_result"] = record["result"]
                st.session_state["latest_settings"] = {"model": record["model"]}
                st.success("Loaded. Return to the Explore tab to view it.")

with tab_about:
    st.subheader("How to interpret the workspace")
    st.markdown("**The purpose is breadth before commitment.** Use the map to surface alternatives and questions, then validate important claims outside the model.")
    st.divider()
    st.subheader("What this version does")
    st.markdown("""
    1. Generates distinct top-level paths.
    2. Expands each path within a controlled depth and branch limit.
    3. Adds assumptions, dependencies, risks, and possible consequences.
    4. Uses a second challenge pass to look for omissions and conflicts.
    5. Supports OpenRouter reasoning mode and preserves provider reasoning metadata
       internally when the model returns it.
    6. Supports streamed text responses when reasoning mode is off.
    7. Saves results to the selected SQLite or Firestore backend and supports exports.

    **It does not claim:** complete coverage, factual verification, a risk assessment, or a correct final decision.
    Model-generated ideas should be checked against real-world evidence. Private reasoning
    metadata is not shown in the interface or included in exported results.
    """)
    if storage_backend == "sqlite":
        st.caption(
            "Access uses one shared password. History is isolated by browser session, not by named user account. "
            "SQLite history is temporary on ephemeral hosting and may not survive restarts."
        )
    else:
        st.caption("Access uses named OIDC accounts. History and usage limits are stored per user in Firestore.")
    st.caption(
        f"Request budget: at most {max_explorations_per_hour} explorations per browser session per rolling hour."
    )
