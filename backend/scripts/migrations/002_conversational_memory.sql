-- ============================================================
-- Migration 002 — Persistent Conversational Memory Architecture
-- ============================================================
-- Idempotent migration adding:
--   1. `conversations` (persistent conversation containers + rolling summary)
--   2. `chat_messages` (ordered full-content conversation messages)
--   3. `user_memories` (long-term user-scoped pgvector memories)
--   4. Backward-compatible nullable columns on `chat_history`
--   5. Safe non-destructive backfill of legacy `chat_history` records
--      WITHOUT deleting history or guessing unattributable ownership.
-- ============================================================

CREATE EXTENSION IF NOT EXISTS vector;

-- ── 1. Conversations ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS conversations (
    id                      VARCHAR(36)  PRIMARY KEY,
    user_id                 VARCHAR(255) NOT NULL,
    title                   VARCHAR(255) NOT NULL DEFAULT 'New Conversation',
    summary                 TEXT,
    summary_updated_at      TIMESTAMPTZ,
    summary_last_message_id VARCHAR(36),
    summary_token_count     INTEGER      NOT NULL DEFAULT 0,
    message_count           INTEGER      NOT NULL DEFAULT 0,
    created_at              TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at              TIMESTAMPTZ  NOT NULL DEFAULT now(),
    last_message_at         TIMESTAMPTZ,
    deleted_at              TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS ix_conversations_user_id     ON conversations (user_id);
CREATE INDEX IF NOT EXISTS ix_conversations_last_msg    ON conversations (last_message_at);
CREATE INDEX IF NOT EXISTS ix_conversations_deleted_at  ON conversations (deleted_at);
CREATE INDEX IF NOT EXISTS ix_conversations_user_active ON conversations (user_id, deleted_at, last_message_at DESC);

-- ── 2. Chat Messages ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS chat_messages (
    id              VARCHAR(36)  PRIMARY KEY,
    conversation_id VARCHAR(36)  NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    user_id         VARCHAR(255) NOT NULL,
    role            VARCHAR(20)  NOT NULL,
    content         TEXT         NOT NULL,
    metadata_json   JSONB,
    token_count     INTEGER      NOT NULL DEFAULT 0,
    sequence_num    INTEGER      NOT NULL DEFAULT 0,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_chat_messages_conversation_id ON chat_messages (conversation_id);
CREATE INDEX IF NOT EXISTS ix_chat_messages_user_id         ON chat_messages (user_id);
CREATE INDEX IF NOT EXISTS ix_chat_messages_conv_seq        ON chat_messages (conversation_id, sequence_num);
CREATE INDEX IF NOT EXISTS ix_chat_messages_user_created    ON chat_messages (user_id, created_at);

-- ── 3. Long-Term User Memories ───────────────────────────────
CREATE TABLE IF NOT EXISTS user_memories (
    id                     VARCHAR(36)  PRIMARY KEY,
    user_id                VARCHAR(255) NOT NULL,
    memory_type            VARCHAR(50)  NOT NULL DEFAULT 'preference',
    content                TEXT         NOT NULL,
    canonical_key          VARCHAR(255),
    embedding              vector(768),
    importance_score       FLOAT        NOT NULL DEFAULT 0.6,
    source_conversation_id VARCHAR(36)  REFERENCES conversations(id) ON DELETE SET NULL,
    expires_at             TIMESTAMPTZ,
    is_active              BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at             TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at             TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_user_memories_user_id        ON user_memories (user_id);
CREATE INDEX IF NOT EXISTS ix_user_memories_source_conv    ON user_memories (source_conversation_id);
CREATE INDEX IF NOT EXISTS ix_user_memories_expires_at     ON user_memories (expires_at);
CREATE INDEX IF NOT EXISTS ix_user_memories_is_active      ON user_memories (is_active);
CREATE INDEX IF NOT EXISTS ix_user_memories_user_active    ON user_memories (user_id, is_active);
CREATE INDEX IF NOT EXISTS ix_user_memories_canonical      ON user_memories (user_id, canonical_key);
CREATE INDEX IF NOT EXISTS ix_user_memories_embedding_hnsw ON user_memories USING hnsw (embedding vector_cosine_ops);

-- ── 4. Extend legacy chat_history non-destructively ──────────
ALTER TABLE chat_history ADD COLUMN IF NOT EXISTS conversation_id VARCHAR(36) REFERENCES conversations(id) ON DELETE SET NULL;
ALTER TABLE chat_history ADD COLUMN IF NOT EXISTS user_id VARCHAR(255);

CREATE INDEX IF NOT EXISTS ix_chat_history_conversation_id ON chat_history (conversation_id);
CREATE INDEX IF NOT EXISTS ix_chat_history_user_id         ON chat_history (user_id);

-- ── 5. Safe non-destructive backfill of legacy chat_history ──
-- Only attributes ownership where determinable reliably (linked_nbn_accounts or
-- non-anonymous rl_events); unattributable records stay isolated under
-- 'legacy:unattributed' and are never exposed to user/guest conversation APIs.
DO $$
DECLARE
    sess RECORD;
    resolved_owner VARCHAR(255);
    row_rec RECORD;
    seq INTEGER;
    q_title VARCHAR(255);
BEGIN
    FOR sess IN
        SELECT
            ch.session_id,
            MIN(ch.created_at) AS first_ts,
            MAX(ch.created_at) AS last_ts,
            COUNT(*) AS turn_cnt
        FROM chat_history ch
        WHERE ch.conversation_id IS NULL
          AND ch.session_id IS NOT NULL
          AND length(trim(ch.session_id)) > 0
        GROUP BY ch.session_id
    LOOP
        resolved_owner := NULL;

        -- Reliable attribution check 1: exact session_id linked to NbN student email
        SELECT 'user:' || lower(trim(lna.nbn_student_email))
        INTO resolved_owner
        FROM linked_nbn_accounts lna
        WHERE lna.chatbot_user_id = sess.session_id
          AND lna.nbn_student_email IS NOT NULL
          AND length(trim(lna.nbn_student_email)) > 0
        LIMIT 1;

        -- Reliable attribution check 2: unique non-anonymous rl_events user_identifier
        IF resolved_owner IS NULL THEN
            SELECT CASE
                WHEN rl.user_identifier LIKE 'user:%' OR rl.user_identifier LIKE 'guest:%'
                    THEN rl.user_identifier
                WHEN position('@' IN rl.user_identifier) > 0
                    THEN 'user:' || lower(trim(rl.user_identifier))
                ELSE 'legacy:' || rl.user_identifier
            END
            INTO resolved_owner
            FROM rl_events rl
            JOIN chat_history ch2 ON ch2.id = rl.chat_id
            WHERE ch2.session_id = sess.session_id
              AND rl.user_identifier IS NOT NULL
              AND lower(trim(rl.user_identifier)) <> 'anonymous'
            GROUP BY rl.user_identifier
            HAVING COUNT(*) > 0
            LIMIT 1;
        END IF;

        IF resolved_owner IS NULL THEN
            resolved_owner := 'legacy:unattributed';
        END IF;

        SELECT left(coalesce(NULLIF(trim(ch3.question), ''), 'Legacy Conversation'), 120)
        INTO q_title
        FROM chat_history ch3
        WHERE ch3.session_id = sess.session_id
        ORDER BY ch3.created_at ASC
        LIMIT 1;

        INSERT INTO conversations (
            id, user_id, title, message_count, created_at, updated_at, last_message_at
        ) VALUES (
            sess.session_id,
            resolved_owner,
            coalesce(q_title, 'Legacy Conversation'),
            sess.turn_cnt * 2,
            coalesce(sess.first_ts, now()),
            coalesce(sess.last_ts, now()),
            sess.last_ts
        )
        ON CONFLICT (id) DO NOTHING;

        UPDATE chat_history
        SET conversation_id = sess.session_id,
            user_id = coalesce(user_id, resolved_owner)
        WHERE session_id = sess.session_id
          AND conversation_id IS NULL;

        -- Populate chat_messages only if conversation has zero messages so re-runs are idempotent
        IF NOT EXISTS (SELECT 1 FROM chat_messages cm WHERE cm.conversation_id = sess.session_id) THEN
            seq := 0;
            FOR row_rec IN
                SELECT id, question, answer, intent, model_used, confidence, citations, created_at
                FROM chat_history
                WHERE session_id = sess.session_id
                ORDER BY created_at ASC, id ASC
            LOOP
                seq := seq + 1;
                INSERT INTO chat_messages (
                    id, conversation_id, user_id, role, content, metadata_json, token_count, sequence_num, created_at
                ) VALUES (
                    'u-' || left(row_rec.id, 34),
                    sess.session_id,
                    resolved_owner,
                    'user',
                    row_rec.question,
                    jsonb_build_object('legacy_chat_id', row_rec.id),
                    GREATEST(1, length(row_rec.question) / 4),
                    seq,
                    coalesce(row_rec.created_at, now())
                )
                ON CONFLICT (id) DO NOTHING;

                seq := seq + 1;
                INSERT INTO chat_messages (
                    id, conversation_id, user_id, role, content, metadata_json, token_count, sequence_num, created_at
                ) VALUES (
                    'a-' || left(row_rec.id, 34),
                    sess.session_id,
                    resolved_owner,
                    'assistant',
                    row_rec.answer,
                    jsonb_build_object(
                        'legacy_chat_id', row_rec.id,
                        'intent', row_rec.intent,
                        'model_used', row_rec.model_used,
                        'confidence', row_rec.confidence,
                        'citations', row_rec.citations
                    ),
                    GREATEST(1, length(row_rec.answer) / 4),
                    seq,
                    coalesce(row_rec.created_at, now())
                )
                ON CONFLICT (id) DO NOTHING;
            END LOOP;
        END IF;
    END LOOP;
END $$;
