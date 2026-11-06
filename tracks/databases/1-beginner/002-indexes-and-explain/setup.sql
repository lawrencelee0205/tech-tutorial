-- 300k events over the last year. Deterministic, so plans are the same on every run.
SELECT setseed(0.42);

CREATE TABLE events (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id    integer NOT NULL,
    kind       text NOT NULL,
    created_at timestamptz NOT NULL,
    payload    jsonb NOT NULL
);

INSERT INTO events (user_id, kind, created_at, payload)
SELECT
    (random() * 9999)::int + 1,
    CASE WHEN r < 0.70 THEN 'page_view'
         WHEN r < 0.90 THEN 'click'
         WHEN r < 0.98 THEN 'signup'
         ELSE 'purchase' END,
    now() - random() * interval '365 days',
    jsonb_build_object(
        'country', CASE WHEN random() < 0.005 THEN 'NZ'
                        ELSE (ARRAY['US', 'GB', 'DE', 'IN', 'BR'])[1 + (random() * 4)::int] END,
        'device', CASE WHEN random() < 0.6 THEN 'mobile' ELSE 'desktop' END)
FROM (SELECT random() AS r FROM generate_series(1, 300000)) s;
