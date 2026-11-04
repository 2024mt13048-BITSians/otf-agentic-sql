-- Control plane schema (Postgres 16 + pgvector)
-- Authority: generated-docs/lld/otf-agentic-sql/LLD.md

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS sessions (
  session_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id TEXT NOT NULL,
  user_id TEXT NOT NULL,
  catalog_version TEXT,
  working_set JSONB NOT NULL DEFAULT '{"tables":[],"assumptions":[]}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS sessions_tenant_idx ON sessions (tenant_id);

CREATE TABLE IF NOT EXISTS messages (
  message_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  session_id UUID NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
  tenant_id TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'tool')),
  body JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS messages_session_idx ON messages (session_id, created_at);

CREATE TABLE IF NOT EXISTS audit_log (
  audit_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id TEXT NOT NULL,
  session_id UUID REFERENCES sessions(session_id) ON DELETE SET NULL,
  principal TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('read', 'write', 'restore')),
  sql_text TEXT NOT NULL,
  rowcount INT,
  duration_ms INT,
  before_snapshot_id TEXT,
  after_snapshot_id TEXT,
  table_name TEXT,
  row_keys JSONB,
  llm_provider TEXT,
  llm_model TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS audit_log_session_idx ON audit_log (session_id, created_at);
CREATE INDEX IF NOT EXISTS audit_log_tenant_idx ON audit_log (tenant_id, created_at);

CREATE TABLE IF NOT EXISTS confirm_tokens (
  token_hash TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  session_id UUID NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
  preview_hash TEXT NOT NULL,
  sql_text TEXT NOT NULL,
  expires_at TIMESTAMPTZ NOT NULL,
  consumed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS confirm_tokens_session_idx ON confirm_tokens (session_id);

CREATE TABLE IF NOT EXISTS glossary_terms (
  term_id TEXT NOT NULL,
  tenant_id TEXT NOT NULL,
  term TEXT NOT NULL,
  definition TEXT NOT NULL,
  sql_fragment TEXT,
  tables TEXT[] NOT NULL DEFAULT '{}',
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, term_id)
);

CREATE TABLE IF NOT EXISTS write_allow_list (
  tenant_id TEXT NOT NULL,
  table_name TEXT NOT NULL,
  column_name TEXT NOT NULL,
  allowed_values JSONB,
  PRIMARY KEY (tenant_id, table_name, column_name)
);

-- nomic-embed-text default dim = 768 (confirm at embed time in Phase 4)
CREATE TABLE IF NOT EXISTS semantic_chunks (
  chunk_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('catalog', 'glossary', 'playbook')),
  ref TEXT,
  body TEXT NOT NULL,
  embedding VECTOR(768),
  catalog_version TEXT
);

CREATE INDEX IF NOT EXISTS semantic_chunks_tenant_kind_idx
  ON semantic_chunks (tenant_id, kind);
