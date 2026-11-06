-- pgstattuple (ships with Postgres) reads a table page by page and counts live and dead tuples.
-- public stays on the search_path in case the extension was already installed there.
SET search_path TO lesson, public;
CREATE EXTENSION IF NOT EXISTS pgstattuple;

-- Tiny on purpose: on a nearly empty page Postgres won't prune dead tuples on its own,
-- so the counts are exact. Autovacuum is off so it can't clean up mid-experiment.
CREATE TABLE accounts (
    id      integer PRIMARY KEY,
    balance integer NOT NULL
) WITH (autovacuum_enabled = false);
INSERT INTO accounts SELECT i, 100 FROM generate_series(1, 5) AS i;

-- Two identical 10k-row tables; the second is UNLOGGED (no WAL, emptied after a crash).
CREATE TABLE events_logged (
    id integer PRIMARY KEY,
    n  integer NOT NULL
) WITH (autovacuum_enabled = false);
CREATE UNLOGGED TABLE events_unlogged (
    id integer PRIMARY KEY,
    n  integer NOT NULL
) WITH (autovacuum_enabled = false);
INSERT INTO events_logged   SELECT i, 0 FROM generate_series(1, 10000) AS i;
INSERT INTO events_unlogged SELECT i, 0 FROM generate_series(1, 10000) AS i;
