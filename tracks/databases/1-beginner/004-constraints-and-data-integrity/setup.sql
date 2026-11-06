-- btree_gist lets a GiST index handle plain "=" on ordinary columns, which the exclusion
-- constraint needs ("same room AND overlapping time"). It ships with Postgres.
-- public stays on the search_path in case the extension was already installed there.
SET search_path TO lesson, public;
CREATE EXTENSION IF NOT EXISTS btree_gist;
