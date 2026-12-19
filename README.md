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
    Auth["Auth / Evaluator Access (HttpOnly session cookie)"] --> Ingest
    Ingest["1. Ingest & Privacy Triage (.csv, .ics, .md, .txt, .json)"] --> DB[("SQLite: timeline_events")]
    DB --> Profiler["2. Deterministic Profiler (profiler.py)"]
    Profiler --> Coverage["12-Month Coverage Heatmap & Thin-Data Flags"]
    DB --> Synth["3. Gemini 3.5 Synthesis (gemini-3.5-flash, structured JSON)"]
    Coverage --> Synth
    Synth --> Verifier["Citation Verifier (verifier.py)"]
    Verifier --> QA["4. Streaming Q&A (gemini-3.5-flash-lite + BM25) & Challenge Loop"]
    QA --> Plan["Year-Ahead Plan Builder"]
    DB --> Gate["5. Hard Privacy Gate (privacy/gate.py)"]
    Verifier --> Gate
    Gate --> Story["Shareable Story + Privacy Audit Banner"]
```

### Repository Layout

- `backend/app/config.py`: Pydantic-settings loader (`.env` only).
- `backend/app/auth/`: Salted PBKDF2-SHA256 hashing, `HttpOnly` session tokens, idempotent demo seeding.
- `backend/app/models/`: Canonical Pydantic v2 schemas (`timeline`, `analysis`, `plan`, `story`, `auth`).
- `backend/app/parsers/`: Stateless CSV (with formula-injection sanitization), ICS, Markdown/text, and JSON parsers.
- `backend/app/analytics/`: Deterministic 12-month profiler and BM25/temporal retriever.
- `backend/app/privacy/`: Pre-generation filter and post-generation leak scanner.
- `backend/app/ai/`: `google-genai` Vertex AI wrapper, XML-fenced prompts, synthesizer, and citation verifier.
- `backend/app/storage/`: 12-table SQLite/PostgreSQL-compatible schema and async `aiosqlite` repository with `dataset_hash` caching.
- `backend/app/api/`: Thin FastAPI REST and SSE routes under `/api/v1`.
- `backend/app/demo_data/`: Pre-built `personal_2026` and `team_2026` datasets.
- `frontend/`: React 18, TypeScript, Vite, Tailwind CSS accessible workspace UI.

---

## Local Setup

### Prerequisites

- Python 3.12+ and [`uv`](https://docs.astral.sh/uv/)
- Node.js 22+ and `npm`
- (Optional, for live Vertex AI) Google Cloud CLI authenticated with project `indigo-cider-518205-a4`

### Backend Configuration

1. Copy the non-secret template:
   ```powershell
   Copy-Item backend\.env.example backend\.env
   ```
2. Set a strong random `SESSION_SECRET` in `backend/.env`.
3. Choose an AI mode:
   - **Offline / deterministic local mode:** Set `AI_MOCK_MODE=true` in `backend/.env`. All pipeline stages run locally with zero external API calls.
   - **Live Vertex AI Gemini 3.5 (project `indigo-cider-518205-a4`):** Leave `AI_MOCK_MODE=false`, keep `GOOGLE_GENAI_USE_VERTEXAI=true`, and authenticate with Application Default Credentials:
     ```powershell
     gcloud auth application-default login --project indigo-cider-518205-a4
     ```
     No hardcoded API keys are used.

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `GOOGLE_GENAI_USE_VERTEXAI` | `true` | Route `google-genai` through Vertex AI Model Garden |
| `GOOGLE_CLOUD_PROJECT` | `indigo-cider-518205-a4` | GCP project ID |
| `GOOGLE_CLOUD_LOCATION` | `global` | Vertex AI location |
| `MODEL_GARDEN_SYNTHESIS_MODEL` | `gemini-3.5-flash` | Synthesis, override re-evaluation, planning, and story |
| `MODEL_GARDEN_QA_MODEL` | `gemini-3.5-flash-lite` | Low-latency streaming Q&A |
| `DATABASE_URL` | `sqlite+aiosqlite:///./data/year_in_review.db` | Async SQLite connection string |
| `SESSION_SECRET` | *(change locally)* | Session signing secret |
| `AUTH_DEMO_MODE` | `true` | Enables seeded evaluator accounts and Quick Access UI |
| `DEMO_ACCESS_CODE` | `REVIEW-2026-DEMO` | Demo access code |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated allowed origins |
| `AI_MOCK_MODE` | `false` | Use deterministic offline AI client when `true` |
| `COOKIE_SECURE` | `false` | Set `true` behind HTTPS (e.g., Cloud Run) |

### Run Backend

```powershell
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8000
```

Health check: `GET http://localhost:8000/healthz` returns `{"status": "ok"}`.

### Run Frontend

In a second terminal:

```powershell
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173`.

---

## Evaluator Test Credentials

When `AUTH_DEMO_MODE=true`, startup seeding creates three accounts idempotently:

| Role | Email | Password / Access | Pre-Loaded Workspace | Capabilities |
| :--- | :--- | :--- | :--- | :--- |
| **Evaluator (Personal)** | `evaluator.personal@noventra.local` | `DemoReview!2026` | `personal_2026` | Full ingest, Q&A, challenge/reshape, plan, privacy gate, story export |
| **Evaluator (Team Lead)** | `evaluator.team@noventra.local` | `TeamRetro!2026` | `team_2026` | Team retro synthesis, override history, privacy-filtered public story |
| **Read-Only Guest** | `guest@noventra.local` | *(1-Click Demo button)* | Ephemeral sandbox | Explore pre-computed insights & test privacy audit without mutating seeded state |

Use `POST /api/v1/workspaces/demo/{preset}/reset` (`personal_2026` or `team_2026`) to restore a demo workspace to its clean initial state.

---

## API Contract Summary

All routes except `/healthz` and auth entry points require a valid `yir_session` `HttpOnly` cookie and enforce workspace ownership checks.

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/healthz` | Liveness check (`{"status": "ok"}`) |
| `POST` | `/api/v1/auth/login` | Authenticate with email + password; set `HttpOnly` session cookie |
| `POST` | `/api/v1/auth/demo-guest` | Start ephemeral read-only guest sandbox (`AUTH_DEMO_MODE=true`) |
| `POST` | `/api/v1/auth/logout` | Revoke session token and clear cookie |
| `GET` | `/api/v1/auth/me` | Return current user profile, workspaces, and `demo_mode` |
| `POST` | `/api/v1/workspaces` | Create a workspace (`personal` or `team`; blocked for guest) |
| `POST` | `/api/v1/workspaces/demo/{preset}/reset` | Reset `personal_2026` or `team_2026` demo workspace |
| `GET` | `/api/v1/workspaces/{id}/state` | Load full workspace snapshot (events, coverage, insights, plan, stories) |
| `POST` | `/api/v1/workspaces/{id}/files` | Upload and parse `.csv`, `.ics`, `.md`, `.txt`, `.json` (5 MB/file, 20 MB/workspace) |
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

### Frontend

```powershell
cd frontend
npm run typecheck
npm run build
```

All `pytest` suites run offline with zero live Vertex AI calls using injected mock AI responses and temporary SQLite databases.

---

## Cloud Run Deployment

The root `Dockerfile` performs a two-stage build:

1. **Stage 1 (`frontend-builder`):** `node:22-slim` compiles `frontend/` with `npm ci && npm run build`.
2. **Stage 2 (`runtime`):** `python:3.12-slim` installs backend runtime dependencies via `uv`, copies `backend/app` and `/app/frontend/dist`, creates non-root `appuser`, sets `PORT=8080`, and runs `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}`.

`.gcloudignore` excludes local secrets (`.env`, `.env.*` except `backend/.env.example`), local SQLite databases, virtualenvs, `node_modules`, caches, and editor/agent directories.

### Build and Deploy (Project `indigo-cider-518205-a4`)

```powershell
gcloud run deploy year-in-review-analyst `
  --source . `
  --project indigo-cider-518205-a4 `
  --region us-central1 `
  --allow-unauthenticated `
  --set-env-vars "GOOGLE_GENAI_USE_VERTEXAI=true,GOOGLE_CLOUD_PROJECT=indigo-cider-518205-a4,GOOGLE_CLOUD_LOCATION=global,MODEL_GARDEN_SYNTHESIS_MODEL=gemini-3.5-flash,MODEL_GARDEN_QA_MODEL=gemini-3.5-flash-lite,COOKIE_SECURE=true,AUTH_DEMO_MODE=true" `
  --set-secrets "SESSION_SECRET=year-in-review-session-secret:latest"
```

Ensure the Cloud Run runtime service account has the least-privilege IAM role required to invoke Vertex AI (`roles/aiplatform.user`) and access the secret (`roles/secretmanager.secretAccessor`).

**Persistence note:** The container defaults to SQLite at `/app/data/year_in_review.db`, which is ephemeral across Cloud Run revisions/instances. For durable multi-instance production deployments, migrate the repository to Cloud SQL for PostgreSQL.

---

## Rubric Alignment

| Dimension | Weight | Implementation Highlights |
| :--- | :--- | :--- |
| **Problem Statement Alignment** | High | Multi-format ingest + 2 seeded demos (`personal_2026`, `team_2026`), verified `[EV-xxxx]` citations, explicit thin-evidence flags, streaming Q&A + Challenge/Reshape loop, linked Year-Ahead Plan, and code-enforced Privacy Gate with audit banner. |
| **Code Quality** | High | Python 3.12+ with `uv`, strict `mypy` and `ruff`, clean layered modules (`parsers/`, `analytics/`, `privacy/`, `ai/`, `storage/`, `auth/`, `api/`), typed Pydantic v2 models, and versioned prompts. |
| **Security** | Medium | PBKDF2-SHA256 password hashing, `HttpOnly`/`SameSite=Lax` cookies, workspace ownership checks, 5 MB/file & 20 MB/workspace caps, CSV formula-injection neutralization, XML `<untrusted_user_data>` prompt fencing, security headers, `.env`-only config, and IP rate limiting. |
| **Efficiency** | Medium | Python pre-aggregation before LLM calls, `dataset_hash` synthesis caching in SQLite, top-K BM25/temporal retrieval for Q&A, and SSE streaming. |
| **Testing** | Low | Fast offline `pytest` suite covering parsers, CSV injection, privacy gate zero-leakage, verifier hallucination stripping, auth/isolation, and end-to-end 5-stage workflow. |
| **Accessibility** | Low | Semantic HTML landmarks, keyboard navigation with visible focus rings, `aria-live="polite"` streaming updates, WCAG AA contrast, and icon + text badges for confidence and privacy states. |
