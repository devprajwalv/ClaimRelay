"""Immutable messaging DDL used by each service's initial messaging revision."""
OUTBOX_V1 = """CREATE TABLE outbox (
    event_id uuid PRIMARY KEY,
    body jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    published_at timestamptz
)"""
PENDING_V1 = """CREATE INDEX outbox_pending ON outbox (created_at, event_id)
    WHERE published_at IS NULL"""
INBOX_V1 = """CREATE TABLE processed_events (
    event_id uuid PRIMARY KEY, processed_at timestamptz NOT NULL DEFAULT now()
)"""
