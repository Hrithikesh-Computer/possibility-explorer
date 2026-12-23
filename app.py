from __future__ import annotations

import json
import os

import streamlit as st
from dotenv import load_dotenv

from explorer import ExplorationConfig, PossibilityExplorer
from providers import (\n    OpenRouterProvider, GeminiProvider, GroqProvider, CerebrasProvider,\n    CloudflareWorkersAIProvider, ProviderError,\n)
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
    st.header('Model provider')
    provider_name = st.selectbox('Provider', ['OpenRouter', 'Google Gemini', 'Groq', 'Cerebras', 'Cloudflare Workers AI'])
    provider = None
    effective_streaming = False
    reasoning_enabled = False
    if provider_name == 'OpenRouter':
        api_key = st.text_input('OpenRouter API key', value=secret_value('OPENROUTER_API_KEY', ''), type='password')
        model = st.text_input('Model ID', value=secret_value('OPENROUTER_MODEL', 'openrouter/free'))
        reasoning_enabled = st.checkbox('Enable model reasoning', value=False)
        streaming_enabled = st.checkbox('Stream responses', value=True)
        effective_streaming = streaming_enabled and not reasoning_enabled
        if api_key.strip():
            provider = OpenRouterProvider(api_key.strip(), model.strip() or 'openrouter/free', reasoning_enabled=reasoning_enabled, stream=effective_streaming)
    elif provider_name == 'Google Gemini':
        api_key = st.text_input('Gemini API key', value=secret_value('GEMINI_API_KEY', ''), type='password')
        model = st.text_input('Gemini model', value=secret_value('GEMINI_MODEL', 'gemini-2.5-flash'))
        if api_key.strip():
            provider = GeminiProvider(api_key.strip(), model.strip())
    elif provider_name == 'Groq':
        api_key = st.text_input('Groq API key', value=secret_value('GROQ_API_KEY', ''), type='password')
        model = st.text_input('Groq model ID', value=secret_value('GROQ_MODEL', 'openai/gpt-oss-120b'))
        effective_streaming = st.checkbox('Stream responses', value=True)
        if api_key.strip():
            provider = GroqProvider(api_key.strip(), model.strip(), stream=effective_streaming)
    elif provider_name == 'Cerebras':
        api_key = st.text_input('Cerebras API key', value=secret_value('CEREBRAS_API_KEY', ''), type='password')
        model = st.text_input('Cerebras model ID', value=secret_value('CEREBRAS_MODEL', ''))
        effective_streaming = st.checkbox('Stream responses', value=True)
        if api_key.strip() and model.strip():
            provider = CerebrasProvider(api_key.strip(), model.strip(), stream=effective_streaming)
    else:
        api_token = st.text_input('Cloudflare API token', value=secret_value('CLOUDFLARE_API_TOKEN', ''), type='password')
        account_id = st.text_input('Cloudflare account ID', value=secret_value('CLOUDFLARE_ACCOUNT_ID', ''))
        model = st.text_input('Workers AI model ID', value=secret_value('CLOUDFLARE_MODEL', '@cf/meta/llama-3.3-70b-instruct-fp8-fast'))
        if api_token.strip() and account_id.strip():
            provider = CloudflareWorkersAIProvider(api_token.strip(), account_id.strip(), model.strip())
    st.caption('Providers have separate credentials, quotas, and model availability. No automatic paid-provider fallback is performed.')
    st.divider()
    st.header('Exploration limits')
    max_depth = st.slider('Expansion depth', 1, 3, 2)
    branches = st.slider('Options per level', 2, 6, 4)
    st.caption('Higher depth and branch counts use more model tokens.')
    st.markdown('[OpenRouter](https://openrouter.ai/keys) · [Gemini](https://aistudio.google.com/apikey) · [Groq](https://console.groq.com/keys) · [Cerebras](https://cloud.cerebras.ai/) · [Cloudflare](https://dash.cloudflare.com/)')
