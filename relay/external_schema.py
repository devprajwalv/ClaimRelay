"""Durable provider requests, owned separately by each calling service."""
JOBS_V1 = """CREATE TABLE external_jobs (
    job_key text PRIMARY KEY,
    event jsonb NOT NULL,
    config jsonb NOT NULL,
    trace_headers jsonb NOT NULL,
    provider_id text,
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','done','review')),
    created_at timestamptz NOT NULL DEFAULT now(),
    next_at timestamptz NOT NULL DEFAULT now(),
    errors integer NOT NULL DEFAULT 0,
    diagnostic text
)"""
DUE_V1 = "CREATE INDEX external_jobs_due ON external_jobs(next_at) WHERE status='pending'"
