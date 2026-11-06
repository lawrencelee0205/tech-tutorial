# Databases track (PostgreSQL)

**Goal:** model data well, make queries fast, and understand what the database is doing under load (transactions, locks, replication).

Schemas and data outlive every service written on top of them. Reading a query plan and choosing the right index is a high-leverage skill that AI suggestions often get subtly wrong.

## Setup

Requires Docker.

```bash
cd tracks/databases
docker compose up -d        # Postgres 17 on localhost:5433, user/password/db = learn
```

The image is `pgvector/pgvector:pg17`: built on the official `postgres:17` image, with the [pgvector](https://github.com/pgvector/pgvector) extension added (needed for lesson 012). If you started the track with `postgres:17`, just run `docker compose up -d` again; it recreates the container on the new image and keeps your data volume.

Open a SQL shell any time with:

```bash
docker compose exec db psql -U learn -d learn
```

## Running a lesson

Each lesson runs in a fresh `lesson` schema: optional `setup.sql`, then your `exercise/*.sql`, then `check.sql` (assertions that raise an error on failure).

```bash
./check.sh 1-beginner/001-relational-modeling-basics              # your exercise
./check.sh 1-beginner/001-relational-modeling-basics --solution   # the reference solution
```

## Lessons
See the Databases section of [ROADMAP.md](../../ROADMAP.md#databases-postgresql).
