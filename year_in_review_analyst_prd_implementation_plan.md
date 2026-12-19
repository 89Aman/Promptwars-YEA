# Year-in-Review Analyst — Product Requirements Document (PRD) & Implementation Plan

**Version:** 2.0  
**Target Stack:** Python 3.12+ (`uv`, FastAPI, Pydantic v2, SQLite/aiosqlite) + React (Vite, TypeScript, Tailwind CSS)  
**Cloud & AI Platform:** Google Cloud Platform — Project ID: `indigo-cider-518205-a4` (Vertex AI Model Garden: Gemini 3.5 via `google-genai` SDK)  
**Target Evaluation Score:** 90–100 / 100 across all 6 rubric dimensions

---

## 1. Executive Summary & Product Vision

**Year-in-Review Analyst** is a GenAI-powered reflection and planning assistant that transforms a person's or team's fragmented yearly artifacts—journal notes, calendar exports, expense/activity CSVs, project logs, and sprint retrospectives—into an honest, insight-rich annual review.

Rather than acting as a brittle chat wrapper over raw uploads, the application enforces a **deterministic data-governance and verification layer** around Vertex AI Gemini 3.5:

1. **Multi-Format Normalization:** Messy `.csv`, `.ics`, `.md`, `.txt`, and `.json` files are parsed deterministically into a single canonical `TimelineEvent` schema.
2. **Evidence-Grounded Synthesis:** Every pattern, turning point, and blind spot is backed by verified, clickable `[EV-xxxx]` citations checked in code after LLM generation.
3. **Honest Thin-Evidence Admissions:** Deterministic pre-analytics detect sparse months or missing data categories and surface plain-English caveats whenever evidence is thin.
4. **Interactive Challenge & Reshape Loop:** Users can ask anything about their year via streaming Q&A and challenge or reshape any conclusion, dynamically updating downstream plans.
5. **Code-Enforced Privacy Gate:** Private events, files, and user-defined keywords are stripped deterministically *before* generating the shareable Year-in-Review story, accompanied by a verifiable Privacy Audit Report.

---

## 2. GCP & Model Garden Gemini 3.5 Configuration

All GenAI calls route through Google Cloud **Model Garden** under project `indigo-cider-518205-a4` using the official `google-genai` Python SDK.

* **Primary Synthesis, Override Re-Evaluation, Planning & Story Model:** `gemini-3.5-flash` (supports structured JSON outputs, thinking, context caching, and streaming).
* **Low-Latency Q&A & Triage Model:** `gemini-3.5-flash-lite` (fast streaming responses for interactive follow-up questions).
* **Authentication:** Application Default Credentials (ADC) locally (`gcloud auth application-default login --project indigo-cider-518205-a4`) and Workload Identity / Service Account on Google Cloud Run. No hardcoded API keys.

### Environment Variables (`.env.example`)
```env
GOOGLE_GENAI_USE_VERTEXAI=true
GOOGLE_CLOUD_PROJECT=indigo-cider-518205-a4
GOOGLE_CLOUD_LOCATION=global
MODEL_GARDEN_SYNTHESIS_MODEL=gemini-3.5-flash
MODEL_GARDEN_QA_MODEL=gemini-3.5-flash-lite

DATABASE_URL=sqlite+aiosqlite:///./data/year_in_review.db
SESSION_SECRET=replace-with-32-byte-random-secret
AUTH_DEMO_MODE=true
DEMO_ACCESS_CODE=REVIEW-2026-DEMO
CORS_ORIGINS=http://localhost:5173
```

---

## 3. Repository & System Architecture

```text
year-in-review-analyst/
├── backend/
│   ├── pyproject.toml              # Managed with uv; strict ruff + mypy config
│   ├── .env.example                # Non-secret template for indigo-cider-518205-a4
│   ├── app/
│   │   ├── main.py                 # FastAPI app, CORS, rate-limit, security headers
│   │   ├── config.py               # Pydantic-settings (.env only)
│   │   ├── auth/
│   │   │   ├── security.py         # Argon2id/PBKDF2 hashing, HttpOnly session tokens
│   │   │   └── seed_demo.py        # Idempotent startup seed for test users & demos
│   │   ├── models/
│   │   │   ├── timeline.py         # TimelineEvent, SourceFile, CoverageReport
│   │   │   ├── analysis.py         # Insight, Citation, UserOverride, SynthesisResult
│   │   │   ├── plan.py             # YearAheadPlan, HabitRule, Guardrail
│   │   │   └── story.py            # ShareableStory, PrivacyAuditReport
│   │   ├── parsers/                # Pure, stateless, 100% unit-testable
│   │   │   ├── base.py             # Abstract parser + CSV formula sanitizer
│   │   │   ├── csv_parser.py       # Expenses, habits, activity logs
│   │   │   ├── ics_parser.py       # Calendar exports (meetings, travel, focus blocks)
│   │   │   ├── markdown_parser.py  # Journals, retros, project logs
│   │   │   └── json_parser.py      # Structured logs / GitHub / task exports
│   │   ├── analytics/
│   │   │   ├── profiler.py         # Monthly volume, coverage gaps, spend/hour rollups
│   │   │   └── retriever.py        # Date-range extraction + BM25/keyword chunker
│   │   ├── privacy/
│   │   │   └── gate.py             # Hard deterministic redaction & leak scanner
│   │   ├── ai/
│   │   │   ├── client.py           # google-genai Vertex AI wrapper + retries
│   │   │   ├── prompts.py          # Versioned, XML-fenced prompt templates
│   │   │   ├── synthesizer.py      # Synthesis, Q&A, override re-evaluation, planning
│   │   │   └── verifier.py         # Post-LLM citation & hallucination checker
│   │   ├── storage/
│   │   │   ├── schema.sql          # 12-table SQLite/Postgres-compatible schema
│   │   │   └── sqlite_repo.py      # Workspace persistence + dataset_hash caching
│   │   ├── demo_data/              # Rich Personal (2026) & Team (2026) datasets
│   │   └── api/routes/             # Thin routes: auth, ingest, analyze, qa, plan, story
│   └── tests/
│       ├── test_parsers.py         # Valid + malformed + CSV formula injection
│       ├── test_privacy_gate.py    # Zero-leakage assertions
│       ├── test_verifier.py        # Hallucinated citation rejection
│       ├── test_auth.py            # Unauthenticated 401 + demo login + scoping
│       └── test_e2e_workflow.py    # Full pipeline with mocked Gemini 3.5 responses
├── frontend/
│   ├── src/
│   │   ├── api/                    # Typed API client + SSE streaming hook
│   │   └── components/
│   │       ├── LoginScreen.tsx     # Standard login + Evaluator Quick Access card
│   │       ├── IngestPanel.tsx     # Drag-drop + 1-click Demo loader + Privacy triage
│   │       ├── TimelineHeatmap.tsx # 12-month coverage bar (flags thin-data months)
│   │       ├── InsightCard.tsx     # Confidence badge, evidence chips, Challenge modal
│   │       ├── EvidenceDrawer.tsx  # Slide-over showing exact source snippet + privacy toggle
│   │       ├── QAChat.tsx          # Streaming Q&A with clickable [EV-xxxx] chips
│   │       ├── PlanBuilder.tsx     # Editable roadmap tied to confirmed insights
│   │       └── StoryStudio.tsx     # Tone picker + Privacy Audit banner + MD/HTML export
└── README.md                       # Architecture diagram, setup, test credentials, rubric notes
```

### Connected 5-Stage Data Flow
```text
[Auth / Evaluator Quick Access]
       │
       ▼
[1. Ingest & Privacy Triage (.csv, .ics, .md, .txt, .json)] ──► [SQLite: timeline_events]
       │
       ▼
[2. Deterministic Profiler (profiler.py)] ──► 12-Month Coverage Heatmap & Thin-Data Flags
       │
       ▼
[3. Gemini 3.5 Synthesis (Structured JSON)] ──► [Citation Verifier (verifier.py)]
       │                                              │ (Strips fake IDs, flags thin evidence)
       ▼                                              ▼
[4. Streaming Q&A + Challenge/Reshape Loop] ──► [Realistic Year-Ahead Plan]
       │
       ▼
[5. Hard Privacy Gate (privacy/gate.py)] ──► [Shareable Story + Privacy Audit Banner]
```

---

## 4. Evaluator Test Credentials & Authentication Design

To allow immediate evaluation without weakening security, the app seeds three demo accounts on startup when `AUTH_DEMO_MODE=true`.

| Role | Email | Password / Access | Pre-Loaded Workspace | Capabilities |
| :--- | :--- | :--- | :--- | :--- |
| **Evaluator (Personal)** | `evaluator.personal@noventra.local` | `DemoReview!2026` | `personal_2026` | Full ingest, Q&A, challenge/reshape, plan, privacy gate, story export |
| **Evaluator (Team Lead)** | `evaluator.team@noventra.local` | `TeamRetro!2026` | `team_2026` | Team retro synthesis, override history, privacy-filtered public story |
| **Read-Only Guest** | `guest@noventra.local` | *(1-Click Demo button)* | Ephemeral sandbox | Explore pre-computed insights & test privacy audit without mutating seeded state |

### Auth Security Guardrails
* **Password Hashing:** Argon2id / salted PBKDF2-SHA256 hashes stored in `users` (never plaintext).
* **Sessions:** Short-lived `HttpOnly`, `SameSite=Lax`, `Secure` cookies backed by `auth_sessions` with row-level `owner_user_id` checks on every workspace endpoint.
* **Environment Gate:** Seeded credentials and the UI **"Evaluator Quick Access"** autofill card are active only when `AUTH_DEMO_MODE=true`.
* **Clean Reset:** `POST /api/v1/workspaces/demo/{preset}/reset` restores seeded demo workspaces to their initial state for repeat evaluation.

---

## 5. Functional Requirements

### FR-1: Multi-Format Ingestion & Two Evaluator-Ready Demos
* **Supported Formats:** `.csv`, `.ics`, `.md`, `.txt`, `.json` normalized into `timeline_events` with deterministic workspace-scoped short IDs (`EV-0001`, `EV-0002`, …).
* **Demo Workspace 1 (`personal_2026`):** 4 files (`journal_notes.md`, `calendar_2026.ics`, `expenses_2026.csv`, `side_projects.json`) containing:
  * A clear **drain pattern** (back-to-back meetings + late-night takeout spikes in March & October).
  * A **turning point** (dropping a toxic freelance client in June).
  * A **blind spot** (claiming "no time to read" while logging 14 hrs/week of low-priority meetings).
  * An **intentional data gap** (only 1 entry in August) to trigger honest *Thin Evidence* admissions.
  * **Pre-tagged private entries** (medical appointment, salary negotiation, personal conflict) to test the Privacy Gate immediately.
* **Demo Workspace 2 (`team_2026`):** Sprint retros (`.md`), incident/project logs (`.json`), and team calendar (`.ics`) showing scope creep, release-week burnout, and missing Q3 retro data.

### FR-2: Deterministic Pre-Analytics (`profiler.py`)
* Computes monthly event density across each `source_type`, flags any month with `< 3` events or missing categories as `LOW_COVERAGE`, and calculates quantitative rollups (peak meeting weeks, spend spikes, tag frequencies).
* Rendered in the UI as a **12-Month Coverage Heatmap** and passed to Gemini 3.5 to keep token usage lean and prevent hallucinated trends.

### FR-3: Evidence-Grounded Synthesis & Post-LLM Verification (`verifier.py`)
* Generates structured insights across **Patterns**, **Turning Points**, and **Blind Spots**, each with `confidence` (`strong`, `moderate`, `thin_evidence`) and `evidence_ids`.
* **Deterministic Verification:**
  1. Strips any `evidence_id` not found in `timeline_events` for that workspace.
  2. Rejects or downgrades insights with `0` valid citations to `thin_evidence` with an explicit warning.
  3. Automatically appends a single-source caveat if all citations originate from a single file or single month.

### FR-4: Interactive Q&A & Challenge/Reshape State Machine
* **Streaming Q&A:** `retriever.py` extracts dates/months and ranks relevant events via BM25/keyword scoring, sending the top 15–20 events + `CoverageReport` to `gemini-3.5-flash-lite` over SSE with clickable `[EV-xxxx]` citations and explicit *"insufficient data"* admissions.
* **Challenge / Reshape:** Users click **Challenge** on any insight, submit corrective context (e.g., *"August looks empty because I was on sabbatical, not burned out"*), or **Dismiss** it. Stored in `user_overrides`, re-synthesizes affected insights, preserves `original_claim`, and displays a **Before → After** `Reshaped by you` badge.

### FR-5: Realistic Year-Ahead Plan
* Converts confirmed insights + active `user_overrides` into an editable roadmap:
  * **Quarterly Focus** (Q1–Q4 themes linked to specific insight IDs).
  * **Stop / Start / Continue** behavioral rules.
  * **Early-Warning Guardrails** tied to past drain triggers (e.g., *"If weekly meetings exceed 18 hrs for 2 consecutive weeks, cancel recurring syncs"*).

### FR-6: Hard Privacy Gate & Shareable Story (`privacy/gate.py`)
* **Pre-Generation Filter:** Deterministically excludes all `is_private = 1` events, keyword-matching events (case-insensitive word-boundary regex), and insights whose non-private citation count drops to `0`. Recomputes aggregates without private data.
* **Post-Generation Leak Scanner:** Scans the generated story against all `private_keywords` and private event titles; redacts and logs any match.
* **Outputs:** Selectable tone (*Personal Reflection*, *Team Retrospective*, *Public / LinkedIn*), exportable as Markdown (`.md`) or sanitized printable HTML, with a **Privacy Audit Banner** (*"9 private events, 2 private insights, and 3 restricted keywords stripped before AI generation. 0 leaks detected."*).

---

## 6. Complete Database Schema (12 Tables — SQLite / PostgreSQL Compatible)

```sql
PRAGMA foreign_keys = ON;

-- 1. Users (Seeded evaluator accounts + optional standard users)
CREATE TABLE users (
    id                TEXT PRIMARY KEY,              -- UUID v4
    email             TEXT NOT NULL UNIQUE,
    display_name      TEXT NOT NULL,
    role              TEXT NOT NULL CHECK (role IN ('evaluator', 'member', 'guest')),
    password_hash     TEXT NOT NULL,                 -- Argon2id / salted PBKDF2 hash
    is_demo_account   INTEGER NOT NULL DEFAULT 0,
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 2. Auth Sessions / Revocation Tracking
CREATE TABLE auth_sessions (
    id                TEXT PRIMARY KEY,              -- UUID v4
    user_id           TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash        TEXT NOT NULL UNIQUE,
    expires_at        TEXT NOT NULL,
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_sessions_user ON auth_sessions(user_id);

-- 3. Workspaces (Personal, Team, or Demo sessions)
CREATE TABLE workspaces (
    id                TEXT PRIMARY KEY,              -- UUID v4
    owner_user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name              TEXT NOT NULL,
    workspace_type    TEXT NOT NULL CHECK (workspace_type IN ('personal', 'team')),
    year              INTEGER NOT NULL DEFAULT 2026,
    is_demo           INTEGER NOT NULL DEFAULT 0,
    private_keywords  TEXT NOT NULL DEFAULT '[]',    -- JSON array of lowercase strings
    dataset_hash      TEXT,                          -- SHA-256 of events + overrides for caching
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_workspaces_owner ON workspaces(owner_user_id);

-- 4. Uploaded Source Files
CREATE TABLE source_files (
    id                TEXT PRIMARY KEY,              -- UUID v4
    workspace_id      TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    filename          TEXT NOT NULL,
    file_ext          TEXT NOT NULL CHECK (file_ext IN ('.csv', '.ics', '.md', '.txt', '.json')),
    source_type       TEXT NOT NULL CHECK (source_type IN ('journal', 'calendar', 'expense', 'project_log', 'retro')),
    size_bytes        INTEGER NOT NULL,
    content_sha256    TEXT NOT NULL,
    event_count       INTEGER NOT NULL DEFAULT 0,
    is_private        INTEGER NOT NULL DEFAULT 0,    -- Cascades to child events
    uploaded_at       TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_source_files_workspace ON source_files(workspace_id);

-- 5. Canonical Timeline Events (Single source of truth for all parsers)
CREATE TABLE timeline_events (
    id                TEXT PRIMARY KEY,              -- UUID v4
    workspace_id      TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    source_file_id    TEXT NOT NULL REFERENCES source_files(id) ON DELETE CASCADE,
    short_id          TEXT NOT NULL,                 -- Deterministic per workspace: "EV-0001"
    event_date        TEXT NOT NULL,                 -- ISO YYYY-MM-DD
    event_month       TEXT NOT NULL,                 -- "YYYY-MM"
    source_type       TEXT NOT NULL CHECK (source_type IN ('journal', 'calendar', 'expense', 'project_log', 'retro')),
    title             TEXT NOT NULL,
    content           TEXT NOT NULL,                 -- Sanitized plain text
    metrics_json      TEXT NOT NULL DEFAULT '{}',    -- e.g., {"amount": 420.0, "duration_mins": 90}
    tags_json         TEXT NOT NULL DEFAULT '[]',    -- JSON array of strings
    is_private        INTEGER NOT NULL DEFAULT 0,
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (workspace_id, short_id)
);
CREATE INDEX idx_events_workspace_month ON timeline_events(workspace_id, event_month);
CREATE INDEX idx_events_workspace_private ON timeline_events(workspace_id, is_private);

-- 6. Synthesized Insights (Patterns, Turning Points, Blind Spots)
CREATE TABLE insights (
    id                 TEXT PRIMARY KEY,             -- UUID v4
    workspace_id       TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    category           TEXT NOT NULL CHECK (category IN ('pattern', 'turning_point', 'blind_spot')),
    title              TEXT NOT NULL,
    claim              TEXT NOT NULL,
    original_claim     TEXT,                         -- Preserved when reshaped by user
    confidence         TEXT NOT NULL CHECK (confidence IN ('strong', 'moderate', 'thin_evidence')),
    thin_evidence_note TEXT,                         -- Plain-English caveat when evidence is sparse
    status             TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'reshaped', 'dismissed')),
    dataset_hash       TEXT NOT NULL,                -- Cache key tying insight to dataset state
    created_at         TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at         TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_insights_workspace ON insights(workspace_id, status);

-- 7. Verified Insight Citations (Strict FK prevents hallucinated event IDs)
CREATE TABLE insight_citations (
    insight_id        TEXT NOT NULL REFERENCES insights(id) ON DELETE CASCADE,
    event_id          TEXT NOT NULL REFERENCES timeline_events(id) ON DELETE CASCADE,
    snippet           TEXT NOT NULL,                 -- Short excerpt from the event
    PRIMARY KEY (insight_id, event_id)
);

-- 8. User Overrides (Challenge / Reshape / Dismiss history)
CREATE TABLE user_overrides (
    id                TEXT PRIMARY KEY,              -- UUID v4
    workspace_id      TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    insight_id        TEXT NOT NULL REFERENCES insights(id) ON DELETE CASCADE,
    action            TEXT NOT NULL CHECK (action IN ('reshape', 'dismiss', 'restore')),
    user_feedback     TEXT NOT NULL,
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_overrides_insight ON user_overrides(insight_id);

-- 9. Q&A Conversation History
CREATE TABLE qa_messages (
    id                TEXT PRIMARY KEY,              -- UUID v4
    workspace_id      TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    role              TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content           TEXT NOT NULL,
    cited_event_ids   TEXT NOT NULL DEFAULT '[]',    -- JSON array of verified short_ids
    thin_evidence     INTEGER NOT NULL DEFAULT 0,    -- 1 if assistant admitted thin data
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_qa_workspace ON qa_messages(workspace_id, created_at);

-- 10. Year-Ahead Action Plans
CREATE TABLE year_ahead_plans (
    id                 TEXT PRIMARY KEY,             -- UUID v4
    workspace_id       TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    target_year        INTEGER NOT NULL DEFAULT 2027,
    plan_json          TEXT NOT NULL,                -- Quarterly focus, habits, guardrails
    linked_insight_ids TEXT NOT NULL DEFAULT '[]',   -- JSON array of insight IDs
    dataset_hash       TEXT NOT NULL,
    updated_at         TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 11. Privacy-Filtered Shareable Stories + Audit Trail
CREATE TABLE shareable_stories (
    id                 TEXT PRIMARY KEY,             -- UUID v4
    workspace_id       TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    tone               TEXT NOT NULL CHECK (tone IN ('personal', 'team_retro', 'public_post')),
    title              TEXT NOT NULL,
    markdown_body      TEXT NOT NULL,
    privacy_audit_json TEXT NOT NULL,                -- {"excluded_events": 9, "excluded_insights": 2, "redacted_keywords": 3, "leaks_detected": 0}
    created_at         TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 12. Security & Privacy Audit Log
CREATE TABLE audit_logs (
    id                TEXT PRIMARY KEY,              -- UUID v4
    user_id           TEXT REFERENCES users(id) ON DELETE SET NULL,
    workspace_id      TEXT REFERENCES workspaces(id) ON DELETE CASCADE,
    event_type        TEXT NOT NULL,                 -- 'login_demo', 'privacy_toggle', 'story_export', 'override_applied'
    model_id          TEXT,                          -- e.g., 'gemini-3.5-flash'
    metadata_json     TEXT NOT NULL DEFAULT '{}',
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_audit_workspace ON audit_logs(workspace_id, created_at);
```

---

## 7. REST & Streaming API Contract

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `POST` | `/api/v1/auth/login` | Authenticate with email + password; set `HttpOnly` session cookie |
| `POST` | `/api/v1/auth/demo-guest` | Start ephemeral read-only guest session (`AUTH_DEMO_MODE=true`) |
| `POST` | `/api/v1/auth/logout` | Revoke session token and clear cookie |
| `GET` | `/api/v1/auth/me` | Return current user profile & accessible workspaces |
| `POST` | `/api/v1/workspaces` | Create a new workspace (`personal` or `team`) |
| `POST` | `/api/v1/workspaces/demo/{preset}/reset` | Reset `personal_2026` or `team_2026` demo workspace |
| `POST` | `/api/v1/workspaces/{id}/files` | Upload & parse `.csv`, `.ics`, `.md`, `.txt`, `.json` |
| `GET` | `/api/v1/workspaces/{id}/coverage` | Return deterministic 12-month `CoverageReport` + gaps |
| `PATCH` | `/api/v1/workspaces/{id}/privacy` | Toggle `is_private` on events/files or update `private_keywords` |
| `POST` | `/api/v1/workspaces/{id}/synthesize` | Run grounded Gemini 3.5 synthesis (cached by `dataset_hash`) |
| `POST` | `/api/v1/workspaces/{id}/insights/{insight_id}/challenge` | Submit `UserOverride` (`reshape` / `dismiss`) & re-evaluate |
| `POST` | `/api/v1/workspaces/{id}/qa/stream` | SSE streaming Q&A via `gemini-3.5-flash-lite` + BM25 retrieval |
| `POST` | `/api/v1/workspaces/{id}/plan` | Generate or update the editable Year-Ahead Plan |
| `POST` | `/api/v1/workspaces/{id}/story` | Run `privacy/gate.py` + generate redacted story + `PrivacyAuditReport` |

---

## 8. Rubric Hardening Checklist (Target: 90–100)

| Parameter | Weight | Concrete Implementation Targets |
| :--- | :--- | :--- |
| **Problem Statement Alignment** | **High** | Multi-format ingestion + 2 pre-loaded demos; verified `[EV-xxxx]` citations; explicit thin-evidence flags; streaming Q&A + Challenge/Reshape state loop; linked Year-Ahead Plan; code-enforced Privacy Gate + Audit Banner. |
| **Code Quality** | **High** | Python 3.12+ managed with `uv`; strict `mypy` + `ruff` compliance; clean modular layers (`parsers/`, `analytics/`, `privacy/`, `ai/`, `storage/`, `auth/`); small pure functions; centralized prompts & error handling. |
| **Security** | **Medium** | Hashed passwords + `HttpOnly` cookies + workspace ownership checks; 5 MB/file & 20 MB/workspace upload caps; CSV formula-injection neutralization (`=`, `+`, `-`, `@`); XML prompt-injection fencing (`<untrusted_user_data>`); XSS-safe Markdown rendering (`react-markdown`); `.env`-only GCP config; IP rate limiting. |
| **Efficiency** | **Medium** | Pre-aggregate numeric/calendar stats in Python; `dataset_hash` caching in SQLite (`< 50ms` cache hits); top-K BM25 retrieval for Q&A; SSE streaming for Q&A and Story generation. |
| **Testing** | **Low** | Fast `pytest` suite (`< 3s`, zero live API calls): `test_parsers.py`, `test_privacy_gate.py` (zero-leak assertions), `test_verifier.py` (hallucinated ID rejection), `test_auth.py`, and `test_e2e_workflow.py`. |
| **Accessibility** | **Low** | Semantic HTML landmarks (`header`, `nav`, `main`, `aside`), full keyboard navigation (`Tab`/`Enter`/`Escape`) with visible focus rings, `aria-live="polite"` for streaming/loading, WCAG AA contrast, and icon + text badges for confidence & privacy states. |

---

## 9. Phased Build & Verification Plan

1. **Phase 1 — Foundation & Auth:** Initialize `backend/` with `uv`, configure `config.py` for `indigo-cider-518205-a4` + Gemini 3.5, apply `schema.sql`, implement `auth/security.py` + `seed_demo.py`, and add `test_auth.py`.
2. **Phase 2 — Parsers, Demos & Profiler:** Build the 4 pure parsers (`.csv`, `.ics`, `.md`/`.txt`, `.json`), craft the `personal_2026` and `team_2026` demo datasets, build `profiler.py` & `retriever.py`, and pass `test_parsers.py`.
3. **Phase 3 — GenAI Engine, Verifier & Privacy Gate:** Build `ai/client.py` (`google-genai`), `ai/synthesizer.py`, `ai/verifier.py`, and `privacy/gate.py` with `dataset_hash` caching; pass `test_verifier.py` and `test_privacy_gate.py`.
4. **Phase 4 — FastAPI Routes & E2E Tests:** Wire all REST + SSE endpoints with rate limiting and audit logging; pass `test_e2e_workflow.py`.
5. **Phase 5 — Accessible React Frontend:** Build the Login screen (with Evaluator Quick Access), 5-stage workspace UI, `TimelineHeatmap`, `EvidenceDrawer`, Challenge modal, Plan Builder, and Story Studio with Privacy Audit Banner.
6. **Phase 6 — Final Audit & Cloud Run Readiness:** Run `uv run ruff check .`, `uv run mypy app`, `uv run pytest`, perform a keyboard-only accessibility walkthrough, and verify container build for GCP project `indigo-cider-518205-a4`.