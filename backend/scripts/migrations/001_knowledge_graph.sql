-- ============================================================
-- Migration 001 — Knowledge Graph layer
-- ============================================================
-- The application also creates these tables automatically via
-- SQLAlchemy `Base.metadata.create_all` on startup (see init_db()).
-- This script is the explicit, idempotent equivalent for DBAs who
-- prefer to apply schema changes out-of-band (psql -f ...).
--
-- Safe to run repeatedly: every statement uses IF NOT EXISTS.
-- Requires the `vector` and `pg_trgm` extensions (already enabled by init_db).
-- ============================================================

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ── Entities ────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS kg_entities (
    id              VARCHAR(36)  PRIMARY KEY,
    name            VARCHAR(500) NOT NULL,
    type            VARCHAR(50)  NOT NULL,
    canonical_name  VARCHAR(500) NOT NULL,
    aliases         JSONB,
    metadata_json   JSONB,
    mention_count   INTEGER      NOT NULL DEFAULT 1,
    embedding       vector(768),
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE INDEX        IF NOT EXISTS ix_kg_entities_type            ON kg_entities (type);
CREATE INDEX        IF NOT EXISTS ix_kg_entities_canonical_name  ON kg_entities (canonical_name);
CREATE UNIQUE INDEX IF NOT EXISTS ix_kg_entities_canonical_type  ON kg_entities (canonical_name, type);
CREATE INDEX        IF NOT EXISTS ix_kg_entities_name_trgm       ON kg_entities USING gin (canonical_name gin_trgm_ops);

-- ── Relationships ───────────────────────────────────────────
CREATE TABLE IF NOT EXISTS kg_relationships (
    id                VARCHAR(36) PRIMARY KEY,
    source_entity_id  VARCHAR(36) NOT NULL REFERENCES kg_entities(id) ON DELETE CASCADE,
    target_entity_id  VARCHAR(36) NOT NULL REFERENCES kg_entities(id) ON DELETE CASCADE,
    relationship_type VARCHAR(50) NOT NULL,
    confidence        FLOAT       NOT NULL DEFAULT 0.5,
    mention_count     INTEGER     NOT NULL DEFAULT 1,
    source_document   VARCHAR(36),
    source_chunk_id   VARCHAR(36),
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX        IF NOT EXISTS ix_kg_rel_source       ON kg_relationships (source_entity_id);
CREATE INDEX        IF NOT EXISTS ix_kg_rel_target       ON kg_relationships (target_entity_id);
CREATE INDEX        IF NOT EXISTS ix_kg_rel_type         ON kg_relationships (relationship_type);
CREATE UNIQUE INDEX IF NOT EXISTS ix_kg_rel_unique_edge  ON kg_relationships (source_entity_id, target_entity_id, relationship_type);

-- ── Extraction log (idempotency + admin observability) ──────
CREATE TABLE IF NOT EXISTS kg_extraction_log (
    id                  VARCHAR(36) PRIMARY KEY,
    chunk_id            VARCHAR(36) NOT NULL,
    document_id         VARCHAR(36),
    status              VARCHAR(20) NOT NULL DEFAULT 'success',
    entities_found      INTEGER     NOT NULL DEFAULT 0,
    relationships_found INTEGER     NOT NULL DEFAULT 0,
    model_used          VARCHAR(50),
    error               TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_kg_extraction_chunk  ON kg_extraction_log (chunk_id);
CREATE INDEX        IF NOT EXISTS ix_kg_extraction_status ON kg_extraction_log (status);
CREATE INDEX        IF NOT EXISTS ix_kg_extraction_doc    ON kg_extraction_log (document_id);
