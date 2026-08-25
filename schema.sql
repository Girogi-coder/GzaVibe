-- =========================================================
-- PostgreSQL schema for: users, auth, Gmail (OAuth), chat history
-- =========================================================

-- Enable UUID generation (built into PG 13+, but this is safe/idempotent)
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ---------------------------------------------------------
-- USERS
-- Never store plaintext passwords. Store a bcrypt/argon2 HASH only.
-- password_hash is nullable so users who sign in only via Google
-- (OAuth) don't need a local password at all.
-- ---------------------------------------------------------
CREATE TABLE users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email           TEXT NOT NULL UNIQUE,
    password_hash   TEXT,               -- bcrypt/argon2 hash, NOT plaintext
    display_name    TEXT,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_users_email ON users (email);

-- ---------------------------------------------------------
-- OAUTH ACCOUNTS (e.g. "Sign in with Google" / Gmail API access)
-- Store the TOKENS returned by Google OAuth2, not any password.
-- access_token is short-lived; refresh_token is long-lived and
-- should be encrypted at rest (see README) or stored via a secrets
-- manager (e.g. AWS Secrets Manager / GCP Secret Manager) instead
-- of directly in this column if you want extra protection.
-- ---------------------------------------------------------
CREATE TABLE oauth_accounts (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    provider        TEXT NOT NULL DEFAULT 'google',   -- 'google', 'github', etc.
    provider_user_id TEXT NOT NULL,                   -- Google's "sub" claim
    access_token    TEXT,
    refresh_token   TEXT,
    scope           TEXT,                             -- e.g. gmail.readonly
    expires_at      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (provider, provider_user_id)
);

CREATE INDEX idx_oauth_accounts_user_id ON oauth_accounts (user_id);

-- ---------------------------------------------------------
-- CHAT SESSIONS (a "conversation" / thread)
-- ---------------------------------------------------------
CREATE TABLE chat_sessions (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_chat_sessions_user_id ON chat_sessions (user_id);

-- ---------------------------------------------------------
-- CHAT MESSAGES
-- role: 'user' | 'assistant' | 'system'
-- ---------------------------------------------------------
CREATE TABLE chat_messages (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id  UUID NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
    role        TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content     TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_chat_messages_session_id ON chat_messages (session_id);
CREATE INDEX idx_chat_messages_created_at ON chat_messages (created_at);

-- ---------------------------------------------------------
-- Auto-update "updated_at" columns on row changes
-- ---------------------------------------------------------
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_users_updated_at
    BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_oauth_accounts_updated_at
    BEFORE UPDATE ON oauth_accounts
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_chat_sessions_updated_at
    BEFORE UPDATE ON chat_sessions
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
