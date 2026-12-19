PRAGMA foreign_keys = ON;

-- 1. Users (Seeded evaluator accounts + optional standard users)
CREATE TABLE IF NOT EXISTS users (
    id                TEXT PRIMARY KEY,              -- UUID v4
    email             TEXT NOT NULL UNIQUE,
    display_name      TEXT NOT NULL,
    role              TEXT NOT NULL CHECK (role IN ('evaluator', 'member', 'guest')),
    password_hash     TEXT NOT NULL,                 -- Argon2id / salted PBKDF2 hash
    is_demo_account   INTEGER NOT NULL DEFAULT 0,
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 2. Auth Sessions / Revocation Tracking
CREATE TABLE IF NOT EXISTS auth_sessions (
    id                TEXT PRIMARY KEY,              -- UUID v4
    user_id           TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash        TEXT NOT NULL UNIQUE,
    expires_at        TEXT NOT NULL,
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON auth_sessions(user_id);

-- 3. Workspaces (Personal, Team, or Demo sessions)
CREATE TABLE IF NOT EXISTS workspaces (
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
CREATE INDEX IF NOT EXISTS idx_workspaces_owner ON workspaces(owner_user_id);

-- 4. Uploaded Source Files
CREATE TABLE IF NOT EXISTS source_files (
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
CREATE INDEX IF NOT EXISTS idx_source_files_workspace ON source_files(workspace_id);

-- 5. Canonical Timeline Events (Single source of truth for all parsers)
CREATE TABLE IF NOT EXISTS timeline_events (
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
CREATE INDEX IF NOT EXISTS idx_events_workspace_month ON timeline_events(workspace_id, event_month);
CREATE INDEX IF NOT EXISTS idx_events_workspace_private ON timeline_events(workspace_id, is_private);

-- 6. Synthesized Insights (Patterns, Turning Points, Blind Spots)
CREATE TABLE IF NOT EXISTS insights (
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
CREATE INDEX IF NOT EXISTS idx_insights_workspace ON insights(workspace_id, status);

-- 7. Verified Insight Citations (Strict FK prevents hallucinated event IDs)
CREATE TABLE IF NOT EXISTS insight_citations (
    insight_id        TEXT NOT NULL REFERENCES insights(id) ON DELETE CASCADE,
    event_id          TEXT NOT NULL REFERENCES timeline_events(id) ON DELETE CASCADE,
    snippet           TEXT NOT NULL,                 -- Short excerpt from the event
    PRIMARY KEY (insight_id, event_id)
);

-- 8. User Overrides (Challenge / Reshape / Dismiss history)
CREATE TABLE IF NOT EXISTS user_overrides (
    id                TEXT PRIMARY KEY,              -- UUID v4
    workspace_id      TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    insight_id        TEXT NOT NULL REFERENCES insights(id) ON DELETE CASCADE,
    action            TEXT NOT NULL CHECK (action IN ('reshape', 'dismiss', 'restore')),
    user_feedback     TEXT NOT NULL,
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_overrides_insight ON user_overrides(insight_id);

-- 9. Q&A Conversation History
CREATE TABLE IF NOT EXISTS qa_messages (
    id                TEXT PRIMARY KEY,              -- UUID v4
    workspace_id      TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    role              TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content           TEXT NOT NULL,
    cited_event_ids   TEXT NOT NULL DEFAULT '[]',    -- JSON array of verified short_ids
    thin_evidence     INTEGER NOT NULL DEFAULT 0,    -- 1 if assistant admitted thin data
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_qa_workspace ON qa_messages(workspace_id, created_at);

-- 10. Year-Ahead Action Plans
CREATE TABLE IF NOT EXISTS year_ahead_plans (
    id                 TEXT PRIMARY KEY,             -- UUID v4
    workspace_id       TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    target_year        INTEGER NOT NULL DEFAULT 2027,
    plan_json          TEXT NOT NULL,                -- Quarterly focus, habits, guardrails
    linked_insight_ids TEXT NOT NULL DEFAULT '[]',   -- JSON array of insight IDs
    dataset_hash       TEXT NOT NULL,
    updated_at         TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 11. Privacy-Filtered Shareable Stories + Audit Trail
CREATE TABLE IF NOT EXISTS shareable_stories (
    id                 TEXT PRIMARY KEY,             -- UUID v4
    workspace_id       TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    tone               TEXT NOT NULL CHECK (tone IN ('personal', 'team_retro', 'public_post')),
    title              TEXT NOT NULL,
    markdown_body      TEXT NOT NULL,
    privacy_audit_json TEXT NOT NULL,                -- {"excluded_events": 9, "excluded_insights": 2, "redacted_keywords": 3, "leaks_detected": 0}
    created_at         TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 12. Security & Privacy Audit Log
CREATE TABLE IF NOT EXISTS audit_logs (
    id                TEXT PRIMARY KEY,              -- UUID v4
    user_id           TEXT REFERENCES users(id) ON DELETE SET NULL,
    workspace_id      TEXT REFERENCES workspaces(id) ON DELETE CASCADE,
    event_type        TEXT NOT NULL,                 -- 'login_demo', 'privacy_toggle', 'story_export', 'override_applied'
    model_id          TEXT,                          -- e.g., 'gemini-3.5-flash'
    metadata_json     TEXT NOT NULL DEFAULT '{}',
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_audit_workspace ON audit_logs(workspace_id, created_at);
