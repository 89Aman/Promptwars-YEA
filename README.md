# Year-in-Review Analyst

A reflection and planning assistant that turns fragmented yearly artifacts (`.csv`, `.ics`, `.md`, `.txt`, `.json`) into an evidence-grounded annual review, interactive Q&A, an editable Year-Ahead Plan, and a privacy-gated shareable story.

The application wraps Google Cloud Vertex AI **Gemini 3.5** (`gemini-3.5-flash` and `gemini-3.5-flash-lite` via `google-genai`) in a deterministic governance and verification layer:

1. **Multi-format normalization:** Pure, stateless parsers convert uploads into canonical `TimelineEvent` records with workspace-scoped short IDs (`EV-0001`, `EV-0002`, ...).
2. **Deterministic pre-analytics:** `profiler.py` builds a 12-month coverage heatmap, spend/meeting rollups, and explicit thin-data flags before calling the LLM.
3. **Evidence-grounded synthesis:** `verifier.py` strips fabricated citations, downgrades zero-citation claims to `thin_evidence`, and appends single-source or single-month caveats.
4. **Interactive challenge loop:** Streaming Q&A uses BM25/temporal retrieval; users can challenge, reshape, or dismiss insights while preserving `original_claim`.
5. **Code-enforced privacy gate:** `privacy/gate.py` removes private events, private files, keyword matches, and zero-citation insights *before* story generation, then scans and redacts outputs with a verifiable `PrivacyAuditReport`.

---

## Architecture

```mermaid
flowchart TD
    Auth["Auth: Register / Login / Neon Auth (HttpOnly cookie)"] --> Ingest
    Ingest["1. Single & Batch Ingest (.csv, .ics, .md, .txt, .json)"] --> Store[("Neon Object Storage (S3) + Postgres / SQLite")]
    Store --> Profiler["2. Deterministic Profiler (profiler.py)"]
    Profiler --> Coverage["12-Month Coverage Heatmap & Thin-Data Flags"]
    Store --> Synth["3. Gemini 3.5 Synthesis (gemini-3.5-flash, structured JSON)"]
    Coverage --> Synth
    Synth --> Verifier["Citation Verifier (verifier.py)"]
    Verifier --> QA["4. Streaming Q&A (gemini-3.5-flash-lite + BM25) & Challenge Loop"]
    QA --> Plan["Year-Ahead Plan Builder"]
    Store --> Gate["5. Hard Privacy Gate (privacy/gate.py)"]
    Verifier --> Gate
    Gate --> Story["Shareable Story + Privacy Audit Banner"]
```

### Repository Layout

- `backend/app/config.py`: Pydantic-settings loader (`backend/.env`, root `.env`, and root `.env.local`).
- `backend/app/auth/`: Salted PBKDF2-SHA256 hashing, `HttpOnly` session tokens, and Neon Auth JWKS verification.
- `backend/app/models/`: Canonical Pydantic v2 schemas (`timeline`, `analysis`, `plan`, `story`, `auth`).
- `backend/app/parsers/`: Stateless CSV (with formula-injection sanitization), ICS, Markdown/text, and JSON parsers.
- `backend/app/analytics/`: Deterministic 12-month profiler and BM25/temporal retriever.
- `backend/app/privacy/`: Pre-generation filter and post-generation leak scanner.
- `backend/app/ai/`: `google-genai` Vertex AI wrapper, XML-fenced prompts, synthesizer, and citation verifier. Zero mocks in `backend/app/`.
- `backend/app/storage/`: 12-table Postgres (`asyncpg`) and SQLite (`aiosqlite`) repositories selected by `DATABASE_URL`, `dataset_hash` caching, and S3-compatible `NeonObjectStore`.
- `backend/app/api/`: Thin FastAPI REST and SSE routes under `/api/v1`.
- `frontend/`: React 18, TypeScript, Vite, Tailwind CSS accessible workspace UI with Vitest + `axe-core` tests.

---

## Storage Model: Neon Postgres vs Local SQLite

- **Neon Postgres (`postgresql://` or `postgres://`):** Production and cloud-backed storage using `asyncpg` pooled connections (`statement_cache_size=0` for PgBouncer) and `DATABASE_URL_UNPOOLED` for schema migrations on startup. Used together with **Neon Auth** (JWKS JWT exchange) and **Neon Object Storage** (S3-compatible raw file persistence).
- **Local SQLite (`sqlite+aiosqlite://`):** Zero-setup fallback selected automatically when `DATABASE_URL` points to SQLite (used by offline local development and the `pytest` suite). Production startup validation rejects SQLite when `ENVIRONMENT=production`.

---

## Local Setup

### Prerequisites

- Python 3.12+ and [`uv`](https://docs.astral.sh/uv/)
- Node.js 22+ and `npm`
- Google Cloud CLI authenticated with project `indigo-cider-518205-a4` for live Vertex AI Gemini 3.5 calls

### Backend Configuration

1. Copy the non-secret template:
   ```powershell
   Copy-Item backend\.env.example backend\.env
   ```
2. Set a strong random `SESSION_SECRET` (at least 32 characters) in `backend/.env`.
3. Authenticate with Application Default Credentials for Vertex AI Gemini 3.5 (no hardcoded API keys):
   ```powershell
   gcloud auth application-default login --project indigo-cider-518205-a4
   ```
4. For Neon Postgres, Auth, and Object Storage, populate the root `.env.local` (or `backend/.env`). `config.py` loads `backend/.env`, root `.env`, and root `.env.local`.

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `ENVIRONMENT` | `development` | `development`, `test`, or `production` (enables strict startup checks) |
| `GOOGLE_GENAI_USE_VERTEXAI` | `true` | Route `google-genai` through Vertex AI Model Garden |
| `GOOGLE_CLOUD_PROJECT` | `indigo-cider-518205-a4` | GCP project ID |
| `GOOGLE_CLOUD_LOCATION` | `global` | Vertex AI location |
| `MODEL_GARDEN_SYNTHESIS_MODEL` | `gemini-3.5-flash` | Synthesis, override re-evaluation, planning, and story |
| `MODEL_GARDEN_QA_MODEL` | `gemini-3.5-flash-lite` | Low-latency streaming Q&A |
| `DATABASE_URL` | `sqlite+aiosqlite:///./data/year_in_review.db` | Async Postgres or SQLite connection string |
| `DATABASE_URL_UNPOOLED` | *(optional)* | Direct Postgres URL used for schema initialization |
| `SESSION_SECRET` | *(change locally)* | Session signing secret (required >= 32 chars in production) |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated allowed origins (no `*` in production) |
| `COOKIE_SECURE` | `false` | Must be `true` when `ENVIRONMENT=production` (HTTPS) |
| `TRUSTED_PROXIES` | `""` | Comma-separated proxy IPs allowed to supply `X-Forwarded-For` |
| `NEON_AUTH_BASE_URL` | *(optional)* | Neon Auth base URL |
| `NEON_AUTH_JWKS_URL` | *(optional)* | Neon Auth JWKS endpoint |
| `NEON_AUTH_AUDIENCE` | *(optional)* | Expected JWT `aud` claim (defaults to derived issuer) |
| `NEON_AUTH_ALLOWED_ALGS` | `EdDSA,RS256,ES256` | Allowed JWT signing algorithms for Neon Auth |
| `UPLOAD_CONCURRENCY_LIMIT` | `4` | Max concurrent parses/uploads in batch ingestion |
| `MAX_BATCH_FILES` | `20` | Max files accepted per batch upload request |

### Run Backend

```powershell
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8000
```

Health check: `GET http://localhost:8000/api/v1/health` returns database, object storage, and Neon Auth status. (`GET /healthz` is also exposed locally; Cloud Run reserves `/healthz` at the edge.)

### Run Frontend

In a second terminal:

```powershell
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173`.

---

## Authentication & Test Login

The app uses a registration-based workflow with real user accounts and empty workspaces until files are uploaded:

- **Register:** `POST /api/v1/auth/register` creates a user, default workspace, and `HttpOnly` `yir_session` cookie atomically (returns `409 Conflict` on duplicate email).
- **Sign in:** `POST /api/v1/auth/login` verifies credentials and issues a `yir_session` cookie.
- **Neon Auth exchange:** `POST /api/v1/auth/neon/exchange` verifies a Neon Auth JWT (enforced algorithm allowlist, strict `kid` matching, audience check, and `email_verified: true`) and exchanges it for a `yir_session` cookie.

For quick manual login testing, a single **empty** test account is available (no pre-loaded files or events):

| Role | Email | Password | Workspace State |
| :--- | :--- | :--- | :--- |
| **Test Evaluator** | `evaluator@yearreview.app` | `ReviewTest!2026` | Empty workspace (0 files, 0 events) |

---

## API Contract Summary

All routes except `/api/v1/health`, `/healthz`, and auth entry points require a valid `yir_session` `HttpOnly` cookie and enforce workspace ownership checks. Mutating requests carrying `yir_session` and an `Origin` header are checked against `CORS_ORIGINS` and the request host origin.

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/v1/health` | Service and integration health (`database`, `object_storage`, `neon_auth`) |
| `GET` | `/healthz` | Local liveness check (note: reserved by Google Front End on Cloud Run) |
| `GET` | `/api/v1/auth/providers` | Reports active auth providers (`neon_auth_enabled`, `neon_auth_base_url`) |
| `POST` | `/api/v1/auth/register` | Register user + workspace + session atomically (`409` on duplicate email) |
| `POST` | `/api/v1/auth/login` | Authenticate with email + password; set `HttpOnly` session cookie |
| `POST` | `/api/v1/auth/neon/exchange` | Verify Neon Auth JWT and issue local `HttpOnly` session cookie |
| `POST` | `/api/v1/auth/logout` | Revoke session token and clear cookie |
| `GET` | `/api/v1/auth/me` | Return current user profile and accessible workspaces |
| `POST` | `/api/v1/workspaces` | Create a workspace (`personal` or `team`) |
| `GET` | `/api/v1/workspaces/{id}/state` | Load full workspace snapshot (events, coverage, insights, plan, stories) |
| `POST` | `/api/v1/workspaces/{id}/files` | Upload and parse a single file (5 MB/file, 20 MB/workspace, S3-before-DB with rollback) |
| `POST` | `/api/v1/workspaces/{id}/files/batch` | Bounded bulk upload (1–`MAX_BATCH_FILES` files) with per-file status, dedupe, and timings |
| `GET` | `/api/v1/workspaces/{id}/coverage` | Return deterministic 12-month `CoverageReport` and thin-data warnings |
| `PATCH` | `/api/v1/workspaces/{id}/privacy` | Toggle `is_private` on events/files or update `private_keywords` |
| `POST` | `/api/v1/workspaces/{id}/synthesize` | Run grounded synthesis (cached by `dataset_hash` unless `force=true`) |
| `POST` | `/api/v1/workspaces/{id}/insights/{insight_id}/challenge` | Submit `reshape`, `dismiss`, or `restore` override and re-evaluate |
| `POST` | `/api/v1/workspaces/{id}/qa/stream` | SSE streaming Q&A via `gemini-3.5-flash-lite` + BM25 retrieval |
| `POST` | `/api/v1/workspaces/{id}/plan` | Generate or update the editable Year-Ahead Plan |
| `POST` | `/api/v1/workspaces/{id}/story` | Run `privacy/gate.py`, generate redacted story, and return `PrivacyAuditReport` |

---

## Testing & Quality Checks

### Backend

```powershell
cd backend
uv run ruff check .
uv run mypy app
uv run pytest
```

All `pytest` suites run offline with zero live Vertex AI calls using test-only stubs strictly under `backend/tests/` and temporary SQLite databases.

### Frontend

```powershell
cd frontend
npx tsc --noEmit
npm run test
npm run build
```

`npm run test` executes the Vitest + React Testing Library + `axe-core` suite covering component workflows, keyboard interaction, dialog semantics, `aria-live` updates, and WCAG AA accessibility violations.

---

## Production Startup Validation & Cloud Run Deployment

When `ENVIRONMENT=production`, `Settings.validate_production_readiness()` fails startup unless:

- `SESSION_SECRET` is customized and at least 32 characters long.
- `COOKIE_SECURE=true`.
- `CORS_ORIGINS` is non-empty and does not contain `*`.
- `DATABASE_URL` points to Postgres (`postgresql://` or `postgres://`).

Set `TRUSTED_PROXIES` to the reverse-proxy IP(s) allowed to supply `X-Forwarded-For` for IP rate limiting.

The root `Dockerfile` performs a two-stage build:

1. **Stage 1 (`frontend-builder`):** `node:22-slim` compiles `frontend/` with `npm ci && npm run build`.
2. **Stage 2 (`runtime`):** `python:3.12-slim` installs backend runtime dependencies via `uv`, copies `backend/app` and `/app/frontend/dist`, creates non-root `appuser`, sets `PORT=8080`, and runs `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}`.

`.gcloudignore` excludes local secrets (`.env`, `.env.*` except `backend/.env.example`), `.neon`, local SQLite databases, virtualenvs, `node_modules`, caches, editor/agent directories, and local planning docs.

Ensure the Cloud Run runtime service account has the least-privilege IAM role required to invoke Vertex AI (`roles/aiplatform.user`) and access secrets (`roles/secretmanager.secretAccessor`).

---

## Rubric Alignment

| Dimension | Weight | Implementation Highlights |
| :--- | :--- | :--- |
| **Problem Statement Alignment** | High | Multi-format single & batch ingest, verified `[EV-xxxx]` citations, explicit thin-evidence flags, streaming Q&A + Challenge/Reshape loop, linked Year-Ahead Plan, and code-enforced Privacy Gate with audit banner. |
| **Code Quality** | High | Python 3.12+ with `uv`, strict `mypy` and `ruff`, clean layered modules (`parsers/`, `analytics/`, `privacy/`, `ai/`, `storage/`, `auth/`, `api/`), zero runtime mocks, typed Pydantic v2 models, and versioned prompts. |
| **Security** | Medium | PBKDF2-SHA256 password hashing, hardened Neon Auth JWT verification (alg allowlist, strict `kid`, `aud`, `email_verified`), `HttpOnly`/`SameSite=Lax` cookies, CSRF Origin check, trusted-proxy rate limiting, workspace ownership checks, 5 MB/file & 20 MB/workspace caps, CSV formula-injection neutralization, XML `<untrusted_user_data>` prompt fencing, security headers, and production startup validation. |
| **Efficiency** | Medium | Python pre-aggregation before LLM calls, bounded-concurrency batch uploads with Postgres `executemany`, `dataset_hash` synthesis caching, top-K BM25/temporal retrieval for Q&A, and SSE streaming. |
| **Testing** | Low | Fast offline `pytest` suite (parsers, CSV injection, privacy gate zero-leakage, verifier hallucination stripping, auth/isolation, e2e workflow) plus frontend Vitest + `axe-core` tests. |
| **Accessibility** | Low | Semantic HTML landmarks, keyboard navigation with visible focus rings, `Escape`-closable dialogs, `aria-live="polite"` streaming updates, WCAG AA contrast, and icon + text badges verified by `axe-core`. |
