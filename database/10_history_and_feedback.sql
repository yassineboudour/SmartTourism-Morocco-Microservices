-- Migration 10: User interaction history and validation feedback.
-- Supports evaluation, error analysis and user-facing history in SmartTourism V2 (Microservices).

CREATE SCHEMA IF NOT EXISTS app_feedback;

CREATE TABLE IF NOT EXISTS app_feedback.interaction_history (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES app_auth.app_users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('search', 'recommendation', 'rag', 'planner', 'place')),
    summary TEXT NOT NULL CHECK (char_length(summary) BETWEEN 1 AND 300),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_interaction_history_user_created
    ON app_feedback.interaction_history (user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS app_feedback.validation_feedback (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES app_auth.app_users(id) ON DELETE CASCADE,
    target_type TEXT NOT NULL CHECK (target_type IN ('rag', 'recommendation', 'planner', 'place')),
    target_ref TEXT NOT NULL CHECK (char_length(target_ref) BETWEEN 1 AND 120),
    verdict TEXT NOT NULL CHECK (verdict IN ('helpful', 'inaccurate', 'incomplete')),
    rating SMALLINT CHECK (rating IS NULL OR rating BETWEEN 1 AND 5),
    comment TEXT CHECK (comment IS NULL OR char_length(comment) <= 400),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_validation_feedback_user_created
    ON app_feedback.validation_feedback (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_validation_feedback_target_verdict
    ON app_feedback.validation_feedback (target_type, verdict);
