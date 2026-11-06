-- IoT measurements, partitioned by month. Exact names matter: check.sql uses them.
-- Write timestamps with an explicit zone, e.g. '2025-01-01 00:00+00'.

-- TODO: measurements (device_id integer, recorded_at timestamptz, value double precision)
--   all NOT NULL, PRIMARY KEY (device_id, recorded_at)
--   PARTITION BY RANGE (recorded_at)

-- TODO: monthly partitions measurements_2025_01, measurements_2025_02, measurements_2025_03
--   (FOR VALUES FROM (start of month) TO (start of next month): the upper bound is exclusive)
--   plus measurements_default for anything outside them

-- TODO: create_month_partition(p_month date) RETURNS text
--   creates the partition for the month containing p_month, named measurements_YYYY_MM,
--   if it doesn't exist yet (safe to run twice), and returns its name.
--   Hint: EXECUTE format('CREATE TABLE IF NOT EXISTS %I PARTITION OF measurements FOR VALUES FROM (%L) TO (%L)', ...)
