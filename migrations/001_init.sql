CREATE SCHEMA IF NOT EXISTS sql_explain_clinic;

CREATE TABLE IF NOT EXISTS sql_explain_clinic.plan_diagnoses (
    id SERIAL PRIMARY KEY,
    preset_id VARCHAR(64) NOT NULL,
    query_label VARCHAR(160) NOT NULL,
    verdict VARCHAR(32) NOT NULL,
    health_score INTEGER NOT NULL DEFAULT 100,
    execution_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    bottleneck_count INTEGER NOT NULL DEFAULT 0,
    buffer_hit_pct DOUBLE PRECISION NOT NULL DEFAULT 100,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_sql_explain_diagnoses_created_at
    ON sql_explain_clinic.plan_diagnoses (created_at DESC);
