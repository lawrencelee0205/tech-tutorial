#!/usr/bin/env bash
# Runs once, when the primary's data directory is first created.
set -e

# Allow replication connections from the replica container.
echo "host replication learn all scram-sha-256" >> "$PGDATA/pg_hba.conf"

# A physical slot makes the primary keep WAL until the replica has received it.
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
     -c "SELECT pg_create_physical_replication_slot('replica1');"
