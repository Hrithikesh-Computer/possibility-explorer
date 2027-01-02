# Possibility Explorer

A decision-support tool for exploring a problem before choosing a path.

**Hosted app:** [Possibility Explorer](https://possibility-explorer.streamlit.app/)

> **Availability:** The hosted app may take time to start after inactivity. Inference-provider quotas and availability are independent; transient 429/503 responses may require waiting or selecting another configured provider. For local use, follow the Windows PowerShell setup below.

It creates a hierarchical option map, expands options within options, and runs a challenge pass for overlooked paths, assumptions, conflicts, and missing information. It does **not** claim exhaustive coverage or make the decision for you.

## Supported inference providers

Groq is selected by default. Choose another provider in the sidebar when needed:

- **Groq** — default provider, using `openai/gpt-oss-120b` unless overridden; the API key is read securely from Streamlit Secrets or the server environment. Supports streaming.
- **OpenRouter** — supports model selection, optional reasoning mode, and streaming when reasoning is off.
- **Google Gemini** — direct Gemini Developer API integration.
- **Cerebras** — direct OpenAI-compatible chat-completions integration; enter a model ID enabled for your account.
- **Cloudflare Workers AI** — direct account-scoped Workers AI REST integration. The configured DeepSeek V4.1 Flash model requires Workers Paid or prepaid AI Gateway credits; it is not available on standard Workers Free billing.

Each provider uses its own credentials and quota. The app does not silently switch providers or make paid requests. Free-tier availability, models, and quotas can change. Check each provider's current pricing and rate-limit documentation before use.

## Authentication and durable storage

The default remains the legacy shared-password + local SQLite mode. For named-user access, this project now supports Streamlit 1.42+ native OpenID Connect login and a Firestore history backend.

**Public access mode**

Set `AUTH_MODE = "public"` and `STORAGE_BACKEND = "sqlite"` in Streamlit secrets to allow anyone to open the app without signing in. Each browser session receives a random owner ID; saved history and the default five-per-hour quota are scoped to that session. Anonymous session IDs are not strong identity or abuse controls: users can reset them by starting a new session. Set provider-side spending limits, keep provider credentials only in server-side secrets, and do not enter confidential, personal, or regulated information. Public mode does not make saved history portable or durable on ephemeral hosting.

**Enable OIDC + Firestore only after completing all account-side setup:**

1. Create or select a dedicated Google Cloud project for this app. Do not reuse the portfolio Firebase project by default.
2. Enable the Firestore API and create a Firestore database. Review Google Cloud pricing, quotas, retention, and region before enabling billing.
3. Create a least-privilege service account with access limited to the app's Firestore database. Prefer Application Default Credentials on managed hosting; otherwise place the service-account JSON in Streamlit secrets as `FIRESTORE_SERVICE_ACCOUNT_JSON`. Never commit credentials.
4. Register an OIDC client with your chosen identity provider. Configure its redirect URI to the deployed Streamlit app's `/oauth2callback` endpoint.
5. Add the provider configuration to Streamlit secrets:
   ```toml
   [auth]
   redirect_uri = "https://YOUR-APP.streamlit.app/oauth2callback"
   cookie_secret = "generate-and-store-a-random-value"
   client_id = "set-your-oidc-client-id"
   client_secret = "set-this-in-streamlit-secrets"
   server_metadata_url = "https://YOUR_IDP/.well-known/openid-configuration"
   ```
6. Add `AUTH_MODE = "oidc"`, `STORAGE_BACKEND = "firestore"`, and `FIRESTORE_PROJECT_ID = "YOUR_DEDICATED_PROJECT_ID"` to Streamlit secrets. Add service-account JSON only if Application Default Credentials are unavailable.
7. Deploy first to a private test app. Verify login, logout, per-user history isolation, quota enforcement, and Firestore access before switching production traffic.

The app hashes the OIDC subject before using it as a Firestore document key. It does not store the raw subject, email, or provider token. History is stored under per-user subcollections. Quota reservation uses a Firestore transaction. Usage events carry an `expires_at` timestamp one day after creation; configure a Firestore TTL policy for the `usage_events` collection group on that field to enable automatic cleanup. The transaction also prunes up to 100 stale events opportunistically. The old SQLite/password mode remains available for local development and backward compatibility.

**Important:** This code change does not create a cloud project, database, identity-provider client, service account, billing account, or deployed app. It does not migrate existing SQLite history. Configure and test those separately before enabling OIDC in a live deployment.

## Configure credentials

Copy `.env.example` to `.env` and fill only the credentials for providers you intend to use. Never commit `.env`.

| Setting | Required value |
|---|---|
| App access | `APP_ACCESS_PASSWORD` — required in password mode |
| Authentication mode | `AUTH_MODE` — `public`, `password` (default), or `oidc` |
| Storage backend | `STORAGE_BACKEND` — `sqlite` (default) or `firestore` |
| Firestore | `FIRESTORE_PROJECT_ID`; optional `FIRESTORE_SERVICE_ACCOUNT_JSON` Streamlit secret |
| Usage budget | `MAX_EXPLORATIONS_PER_HOUR` — optional per-browser-session limit (default `5`) |
| OpenRouter | `OPENROUTER_API_KEY`, optional `OPENROUTER_MODEL` |
| Google Gemini | `GEMINI_API_KEY`, optional `GEMINI_MODEL` |
| Groq | `GROQ_API_KEY`, optional `GROQ_MODEL` |
| Cerebras | `CEREBRAS_API_KEY`, `CEREBRAS_MODEL` |
| Cloudflare Workers AI | `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, optional `CLOUDFLARE_MODEL` |

For Streamlit Community Cloud, add the app access password and only the provider credentials you intend to use to App settings → Secrets using TOML syntax. The app fails closed when `APP_ACCESS_PASSWORD` is missing in password mode. Example:

```toml
APP_ACCESS_PASSWORD = "use-a-long-random-secret"
MAX_EXPLORATIONS_PER_HOUR = 5
GEMINI_API_KEY = "..."
GEMINI_MODEL = "gemini-2.5-flash"
GROQ_API_KEY = "..."
GROQ_MODEL = "openai/gpt-oss-120b"
CEREBRAS_API_KEY = "..."
CEREBRAS_MODEL = "your-enabled-model-id"
CLOUDFLARE_API_TOKEN = "..."
CLOUDFLARE_ACCOUNT_ID = "..."
CLOUDFLARE_MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
```

Create keys from the official consoles:
- [OpenRouter](https://openrouter.ai/keys)
- [Google AI Studio](https://aistudio.google.com/apikey)
- [Groq](https://console.groq.com/keys)
- [Cerebras](https://cloud.cerebras.ai/)
- [Cloudflare dashboard](https://dash.cloudflare.com/)

## Run locally (Windows PowerShell)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env and replace APP_ACCESS_PASSWORD with a long random secret.
python -c "import secrets; print(secrets.token_urlsafe(32))"
streamlit run app.py
```

## Exploration settings

- Expansion depth: 1–3.
- Options per level: 2–6.
- Each exploration makes two model calls: one to generate the option tree and one to challenge it.
- Streamed text is available for OpenRouter, Groq, and Cerebras. Gemini and Cloudflare currently return complete responses.
- OpenRouter reasoning mode disables streaming so provider reasoning metadata can be preserved for its follow-up call.

The app does not display private reasoning traces. It asks for concise options, assumptions, risks, consequences, uncertainties, and questions.

## Tests

```powershell
pytest -q
```

## Deploy on Streamlit Community Cloud

1. Push this project to GitHub.
2. Sign in at https://share.streamlit.io using GitHub.
3. Create an app from this repository, branch `main`, entrypoint `app.py`.
4. Add `APP_ACCESS_PASSWORD` and only the provider secrets you intend to use.
5. Deploy.

Hosting and inference are separate services with separate limits. Hosted SQLite history is temporary and may not survive restarts.

## Project structure

```text
possibility-explorer/
├── app.py
├── explorer.py
├── providers.py
├── storage.py
├── cloud_storage.py
├── requirements.txt
├── .env.example
├── .github/workflows/ci.yml
├── .github/workflows/security.yml
├── .gitignore
├── runtime.txt
├── .streamlit/config.toml
└── tests/
    ├── test_explorer.py
    └── test_storage.py
```

## Limitations

- Model output can be incomplete, repetitive, or wrong.
- The challenge pass uses the same selected provider and conversation; it is not independent verification.
- No web research or source verification is performed.
- Provider quotas, model IDs, and free allocations can change.
- No automatic paid-provider fallback is performed.
- Hosted SQLite history may be lost when the instance restarts or is rebuilt. History is session-scoped, not portable between browsers or devices.
- In password + SQLite mode, access is protected by one shared password and history is scoped to a browser session. In public + SQLite mode, no login is required and history is isolated by a random browser-session identifier; this is not an identity or strong abuse-prevention mechanism. This is a basic access gate, not named-user authentication.
- OIDC + Firestore mode provides named-user authentication and per-user durable history, but it is not enabled by default and is not production-ready until the account-side deployment checklist above has been completed and validated.
- Do not use either mode for confidential or regulated information until an appropriate security, privacy, retention, and operational review has been completed.
- The default budget is five explorations per browser session per rolling hour. This limits accidental usage but is not a global billing cap; configure provider-side spending limits as well.
- The interface displays options and trade-offs; it does not calculate objective scores or recommend a winner.

## Next upgrades

1. Set provider-side spending limits and monitor anonymous usage before exposing public mode broadly.
2. Complete and validate the dedicated OIDC + Firestore deployment before enabling named-user access for real users.
3. Add an explicit migration utility if existing SQLite history must be retained; no automatic migration is provided.
4. Add evidence links and fact-checking.
5. Add branch-level expansion on demand.
6. Add comparison criteria supplied by the user.

## Portfolio presentation

Public-facing portfolio copy follows the [canonical brand system](https://github.com/Hrithikesh-Computer/Hrithikesh-Computer/blob/main/docs/BRAND_SYSTEM.md). Repository-specific technical terminology, evidence boundaries, and operating instructions remain authoritative here.


## Verified technical note

See [option-exploration-field-note.md](docs/engineering-notes/option-exploration-field-note.md) for the inspected architecture, replay/test anchors, failure boundaries, and open measurements.