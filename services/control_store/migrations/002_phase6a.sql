-- Phase 6a — token purpose/audit binding, ordered message replay
-- Authority: generated-docs/lld/otf-agentic-sql/LLD.md

ALTER TABLE confirm_tokens ADD COLUMN IF NOT EXISTS purpose TEXT NOT NULL DEFAULT 'write';
ALTER TABLE confirm_tokens DROP CONSTRAINT IF EXISTS confirm_tokens_purpose_check;
ALTER TABLE confirm_tokens ADD CONSTRAINT confirm_tokens_purpose_check CHECK (purpose IN ('write', 'restore'));
ALTER TABLE confirm_tokens ADD COLUMN IF NOT EXISTS audit_id UUID;

ALTER TABLE messages ADD COLUMN IF NOT EXISTS seq BIGSERIAL;
CREATE INDEX IF NOT EXISTS messages_session_seq_idx ON messages (session_id, seq);
