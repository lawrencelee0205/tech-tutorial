-- A job queue in a table, and a document that several users edit.
CREATE TABLE jobs (
    id        integer PRIMARY KEY,
    kind      text NOT NULL,
    status    text NOT NULL DEFAULT 'queued'
              CHECK (status IN ('queued', 'running', 'done', 'failed')),
    priority  integer NOT NULL DEFAULT 0,          -- higher runs first
    run_at    timestamptz NOT NULL DEFAULT now(),  -- not before this time
    locked_by text,
    locked_at timestamptz,
    attempts  integer NOT NULL DEFAULT 0
);

INSERT INTO jobs (id, kind, status, priority, run_at, locked_by) VALUES
    (1, 'email',  'queued',   0, now() - interval '10 minutes', NULL),
    (2, 'report', 'queued',  10, now() - interval '5 minutes',  NULL),
    (3, 'email',  'running', 10, now() - interval '30 minutes', 'w0'),
    (4, 'email',  'queued',   0, now() + interval '1 hour',     NULL),
    (5, 'resize', 'queued',   5, now() - interval '1 minute',   NULL),
    (6, 'email',  'done',    10, now() - interval '2 hours',    NULL),
    (7, 'report', 'queued',   0, now() - interval '20 minutes', NULL);

-- Workers look for queued jobs by priority; a partial index keeps that cheap as done jobs pile up.
CREATE INDEX jobs_queued_idx ON jobs (priority DESC, run_at) WHERE status = 'queued';

CREATE TABLE documents (
    id      integer PRIMARY KEY,
    body    text NOT NULL,
    version integer NOT NULL DEFAULT 1
);
INSERT INTO documents (id, body) VALUES (1, 'first draft');
