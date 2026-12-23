# Possibility Explorer

A decision-support tool for exploring a problem before choosing a path.

It creates a hierarchical option map, expands options within options, and runs a challenge pass for overlooked paths, assumptions, conflicts, and missing information. It does **not** claim exhaustive coverage or make the decision for you.

## Features

- OpenRouter-compatible inference.
- `openrouter/free` as the default model route, with support for a specific model ID.
- Optional OpenRouter reasoning mode.
- Preserves the provider's opaque `reasoning_details` field in memory when continuing the same model conversation.
- Streaming text responses using Server-Sent Events (SSE).
- Streaming is disabled when reasoning mode is enabled, so reasoning metadata can be passed back unmodified.
- Controlled expansion depth and branch count.
- Assumptions, dependencies, risks, consequences, and open questions.
- SQLite history and JSON/Markdown export.
- Retry handling for temporary provider failures.

## Run locally (Windows PowerShell)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
streamlit run app.py
```

Add your OpenRouter key to `.env`, or paste it into the sidebar for the current session. Never commit `.env`.

## Model settings

- Default model: `openrouter/free`.
- Specific model example: `prime-intellect/intellect-4:free` (availability may change).
- Enable **Model reasoning** only for a model that supports reasoning.
- Enable **Stream responses** to display generated text as it arrives.
- When reasoning is enabled, streaming is automatically disabled. This avoids losing or reconstructing provider-specific reasoning metadata from partial stream chunks.

The app does not display private reasoning traces. It requests concise outputs: options, assumptions, risks, consequences, uncertainties, and questions. The provider's `reasoning_details`, if returned, are kept only in the in-memory conversation for the follow-up call; they are not saved to SQLite or included in downloads.

Each exploration uses two model calls. The second call continues the first conversation and passes the assistant message, including any `reasoning_details`, back to OpenRouter unchanged. This is a model continuation, not an independent review.

Free model availability and quotas change. A run makes two model requests, so start with depth 1–2 and 3–4 branches.

## Deploy on Streamlit Community Cloud

1. Push this project to GitHub.
2. Sign in at https://share.streamlit.io using GitHub.
3. Create an app from this repository, branch `main`, entrypoint `app.py`.
4. In app settings, add secrets:

```toml
OPENROUTER_API_KEY = "your-key"
OPENROUTER_MODEL = "openrouter/free"
```

5. Deploy.

Hosting and inference are separate services with separate limits. SQLite data on a hosted instance should be treated as temporary and may not survive restarts.

## Tests

```powershell
pytest -q
```

## Project structure

```text
possibility-explorer/
├── app.py
├── explorer.py
├── providers.py
├── storage.py
├── requirements.txt
├── .env.example
├── .gitignore
├── runtime.txt
├── .streamlit/config.toml
└── tests/test_explorer.py
```

## Limitations

- Model output can be incomplete, repetitive, or wrong.
- The challenge pass continues the same configured model conversation; it is not an independent model or human review.
- No web research or source verification is performed.
- Hosted SQLite history may be lost when the instance restarts or is rebuilt.
- There is no authentication layer. Do not enter confidential or sensitive information into a publicly shared instance.
- The interface displays options and trade-offs; it does not calculate objective scores or recommend a winner.

## Next upgrades

1. Add durable storage.
2. Add evidence links and fact-checking.
3. Add branch-level expansion on demand.
4. Add comparison criteria supplied by the user.
5. Add authentication before storing private explorations.
