# 003 · Deep dive: Docker Compose

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/compose.yaml`. `./check.sh` must still print `PASS` (it runs offline). Drills that start the stack need a running Docker daemon; run those commands from `exercise/`.

Contents:
1. [Service networking](#1-service-networking)
2. [Compose file keys, interpolation and merging](#2-compose-file-keys-interpolation-and-merging)
3. [Healthchecks and startup order](#3-healthchecks-and-startup-order)
4. [Volumes and the data lifecycle](#4-volumes-and-the-data-lifecycle)
5. [Secrets and configuration](#5-secrets-and-configuration)
6. [Everyday commands and debugging](#6-everyday-commands-and-debugging)

---

## 1. Service networking

### What Compose creates
`docker compose up` in a folder called `exercise` creates a **project** named `exercise`, and a bridge network called `exercise_default`. Every service joins it, and Docker's embedded DNS server answers each service name with that container's IP. If you scale a service (`--scale app=3`), the name resolves to all of its containers.

```bash
docker compose config --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["networks"])'
# {'default': {'name': 'exercise_default', 'ipam': {}}}
```

### Three meanings of "port"
| Setting | Who can connect |
|---|---|
| nothing | other services on the same network, on *any* port the process listens on |
| `expose: ["5432"]` | the same; it's documentation only |
| `ports: ["5432:5432"]` | also the host, on **all** host interfaces |
| `ports: ["127.0.0.1:5432:5432"]` | also the host, from the host itself only |

Containers on one network don't need `ports:` to talk to each other. Publish a database port only so tools on your laptop (psql, a GUI) can reach it, and then bind it to `127.0.0.1`. On Linux, Docker writes its own firewall rules, so a published port is reachable even if `ufw` says otherwise.

### `localhost` is per container
Each container has its own network namespace, so `localhost` inside `app` is `app`. To reach something running on your *host* from a container, Docker Desktop provides the name `host.docker.internal`. On a plain Linux engine, add it yourself:

```yaml
    extra_hosts:
      - "host.docker.internal:host-gateway"
```

### Splitting networks
By default every service can reach every other service. With explicit networks you can say "the database is reachable from the app, not from the reverse proxy":

```yaml
services:
  proxy:
    networks: [front]
  app:
    networks: [front, back]
  db:
    networks: [back]
networks:
  front:
  back:
```

Once you list `networks:` on a service, it no longer joins `default` unless you include it.

**Drill:** put `app` on two networks, `front` and `back`, and `db` and `redis` on `back` only; declare both networks at the top level. Run `./check.sh`. With the daemon running, `docker compose up -d --build`, then confirm `curl -s localhost:8000/health` still reports both `up`, and that `docker compose exec app python -c "import socket; print(socket.gethostbyname('db'))"` prints an IP. Finish with `docker compose down`.

---

## 2. Compose file keys, interpolation and merging

### Interpolation syntax
Compose substitutes `${...}` before anything runs, using your shell environment and a `.env` file in the project directory:

| Syntax | Result |
|---|---|
| `${VAR}` | value, or empty with a warning if unset |
| `${VAR:-default}` | `default` if unset **or empty** |
| `${VAR-default}` | `default` only if unset |
| `${VAR:?message}` | error with `message` if unset or empty: Compose refuses to run |
| `$$` | a literal `$` (needed for shell commands inside the file) |

Precedence: a variable set in your shell wins over the same variable in `.env`. That surprises people who edit `.env` and see no change because they exported the variable earlier.

### `.env` vs `env_file:` vs `environment:`
- The project's `.env` file feeds **interpolation** of `compose.yaml`. Its variables do not automatically appear inside containers.
- `env_file: [app.env]` on a service loads variables **into that container**.
- `environment:` sets container variables explicitly, and can use interpolated values.

### `docker compose config` is your debugger
It prints the fully resolved file: interpolation done, defaults filled in, overrides merged. When "my variable isn't picked up", run it first.

```bash
docker compose config | grep -n POSTGRES_PASSWORD
POSTGRES_PASSWORD=localonly docker compose config | grep -c localonly   # 2: app's URL and db
```

### Override files
If `compose.override.yaml` exists next to `compose.yaml`, Compose merges it automatically. Teams use it for per-developer tweaks (extra ports, bind-mounted source for live reload) while keeping the base file production-like. For explicit stacks, pass files in order: `docker compose -f compose.yaml -f compose.ci.yaml up`. Later files override scalar values and merge maps.

### Profiles
Services with `profiles: [tools]` are skipped unless that profile is enabled. Good for admin tools or one-off jobs that shouldn't start with `up`:

```bash
docker compose --profile tools run --rm psql
```

**Drill:** add a `psql` service with the same pinned image as `db`, `profiles: [tools]`, and `command: ["psql", "postgres://app:${POSTGRES_PASSWORD:-devonly}@db:5432/app"]`. Check: `docker compose config --services` doesn't list `psql`, `docker compose --profile tools config --services` does, and `./check.sh` still passes. With the stack up, `docker compose --profile tools run --rm psql` gives you a prompt; `\q` to quit.

---

## 3. Healthchecks and startup order

### Healthcheck fields
```yaml
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U app -d app"]
      interval: 5s        # time between checks
      timeout: 3s         # a check taking longer counts as a failure
      retries: 10         # consecutive failures before "unhealthy"
      start_period: 30s   # failures during this window don't count toward retries
```

| `test` form | Runs |
|---|---|
| `["CMD", "redis-cli", "ping"]` | the program directly, no shell |
| `["CMD-SHELL", "pg_isready -U app"]` | through `/bin/sh -c`, so `&&`, `||` and `$VAR` work |
| `"pg_isready -U app"` (a string) | same as `CMD-SHELL` |

The command runs **inside** the container, so it can only use tools in that image. `pg_isready` and `redis-cli` ship with their images; `curl` is not in `python:*-slim` (lesson 002 shows a Python-based check). `start_interval` (Docker Engine 25 and later) lets you probe quickly during `start_period` and slowly afterwards.

### What `pg_isready` proves
It checks that the server accepts connections. It doesn't need the password and doesn't prove your credentials, schema or migrations are fine. A healthcheck should be cheap and answer "is it up?", not run your test suite.

### `depends_on` conditions
| Condition | Waits until |
|---|---|
| `service_started` (the list form) | the container has started |
| `service_healthy` | its healthcheck passes |
| `service_completed_successfully` | it has exited with code 0: perfect for a `migrate` job |

```yaml
  app:
    depends_on:
      migrate:
        condition: service_completed_successfully
      db:
        condition: service_healthy
        restart: true    # restart app when db is restarted by Compose
```

`restart: true` under `depends_on` is a newer addition to Compose (v2.17 and later).

### Compose order is not a production guarantee
`depends_on` only orders startup. If Postgres restarts an hour later, nothing waits for it. Kubernetes has no `depends_on` at all. Your app must retry connections with backoff (lesson 009 in the backend track), and report itself unhealthy until it can reach what it needs.

### `up --wait`
`docker compose up -d --wait` returns only when services are running and healthy (or fails if one doesn't get there). In scripts and CI that replaces `sleep 10`.

**Drill:** give `app` its own healthcheck that runs `python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=2)"` (the `CMD` form, every 5s), and add `start_period: 10s` to `db`. Run `./check.sh`. With the daemon running, `docker compose up -d --build --wait` should return only once all three show `(healthy)` in `docker compose ps`. Then `docker compose stop redis` and watch `app` turn `unhealthy` within ~20 s (`urlopen` raises on the 503).

---

## 4. Volumes and the data lifecycle

### Three kinds of mounts
| Kind | Syntax | Lives | Best for |
|---|---|---|---|
| Named volume | `pgdata:/var/lib/postgresql/data` | managed by Docker, until removed | database data |
| Bind mount | `./src:/app/src` | your host folder | live-reloading source in development |
| tmpfs | `tmpfs: [/tmp]` | memory, gone on stop | scratch space, secrets you don't want on disk |

Named volumes are prefixed with the project name: in `exercise/` the real volume is `exercise_pgdata` (`docker volume ls`). Run the solution from `solution/` and you get a *different* volume, `solution_pgdata`. Set a top-level `name:` in the file, or use `-p`, if you need a stable project name.

### What removes what
| Command | Containers | Networks | Named volumes | Images |
|---|---|---|---|---|
| `docker compose stop` | stopped, kept | kept | kept | kept |
| `docker compose down` | removed | removed | kept | kept |
| `docker compose down -v` | removed | removed | **removed** | kept |
| `docker compose down --rmi local` | removed | removed | kept | images Compose built without an `image:` name are removed |

### The Postgres init trap
The official Postgres image runs its setup only when the data directory is **empty**: creating the user, setting `POSTGRES_PASSWORD`, running scripts in `/docker-entrypoint-initdb.d/`. Change `POSTGRES_PASSWORD` later and nothing happens: the old password is stored in the volume. Either change it with SQL (`ALTER USER app PASSWORD '...'`) or, in development, recreate the volume.

When upgrading major versions, check the image docs first: the data format isn't compatible across majors, and the postgres 18 images changed the recommended mount point to `/var/lib/postgresql`.

### Bind-mount permissions
Files created by a container in a bind mount are owned by the container's UID. Postgres runs as UID 999 in the Debian image and 70 in the Alpine image, so a bind-mounted data folder on your host ends up owned by a user that doesn't exist there. That's one reason the lesson prefers named volumes.

### Volumes are not backups
A volume lives on one disk on one machine. Back up the *data*, with the database's own tool:

```bash
docker compose exec -T db pg_dump -U app app > backup.sql
docker compose exec -T db psql -U app app < backup.sql
```

**Drill:** prove the lifecycle table yourself. Start the stack, run `docker compose exec db psql -U app -c 'CREATE TABLE drill (x int); INSERT INTO drill VALUES (42);'`, then `docker compose down && docker compose up -d --wait` and `docker compose exec db psql -U app -c 'SELECT * FROM drill;'` (still 42). Now `docker compose down -v`, start again, and run the `SELECT` (relation does not exist). `./check.sh` is unaffected; this drill is about behaviour, not the file.

---

## 5. Secrets and configuration

### Environment variables leak easily
Values in `environment:` are visible to anyone who can run `docker inspect`, appear in `docker compose config` output, are inherited by every child process, and often end up in crash reports and debug endpoints that dump the environment. They are fine for development defaults like `devonly`. For real credentials, prefer files.

### Compose secrets
A secret is mounted as a read-only file at `/run/secrets/<name>` and doesn't appear in the container's environment:

```yaml
services:
  app:
    secrets: [api_key]
secrets:
  api_key:
    file: ./api_key.txt        # from a (git-ignored) file
  # or
  # api_key:
  #   environment: API_KEY     # from a variable in your shell
```

The app reads `/run/secrets/api_key`. Many official images accept a `_FILE` variant of their variables for this: the Postgres image reads `POSTGRES_PASSWORD_FILE=/run/secrets/db_password`. (It refuses to start if both `POSTGRES_PASSWORD` and `POSTGRES_PASSWORD_FILE` are set.)

### Keep secrets out of git
- `.env` is in this repo's `.gitignore`. Check any new secret file with `git check-ignore -v <file>`.
- Commit a `.env.example` with placeholder values so others know what to set.
- If a real secret is committed, rotate it. Removing it in a later commit doesn't remove it from history.

### Dev vs production
Compose secrets in a single-host setup are files on that host's disk; they keep secrets out of `inspect` and env dumps, not away from someone with root on the box. Production platforms use a secrets manager or Kubernetes Secrets (lesson 011) with access control and audit logs.

**Drill:** add an `api_key` secret with `environment: API_KEY` as its source, and attach it to `app`. Run `./check.sh`. With the daemon running, `API_KEY=dev-not-real docker compose up -d --build`, then compare `docker compose exec app cat /run/secrets/api_key` (the value) with `docker inspect $(docker compose ps -q app) -f '{{json .Config.Env}}'` (not there), and with the same command for `db` (where `POSTGRES_PASSWORD` *is* visible).

---

## 6. Everyday commands and debugging

### The commands, grouped by question
| Question | Command |
|---|---|
| What's running, and is it healthy? | `docker compose ps` (add `-a` for exited ones) |
| Why did it exit? | `docker compose logs --tail 50 app`, `docker compose ps -a` for the exit code |
| What does the app see? | `docker compose exec app env`, `docker compose exec app sh` |
| What will Compose actually run? | `docker compose config` |
| Run a one-off task | `docker compose run --rm app python -c '...'` |
| Restart one service after a config change | `docker compose up -d app` (recreates it only if its config changed) |
| Rebuild after a code change | `docker compose up -d --build app` |
| Live resource use | `docker compose top`, `docker stats` |

`docker compose restart app` restarts the container but does **not** apply changes to `compose.yaml`. Use `up -d` for that.

### Restart policies
`restart: unless-stopped` (in the solution) brings a crashed container back, and brings everything back after the Docker daemon restarts unless you stopped it by hand. `on-failure` restarts only on non-zero exit. These restart on *crash*, not on *unhealthy*: Docker doesn't act on healthcheck results by itself.

### A debugging routine for "it doesn't work"
1. `docker compose ps -a`: is everything up and healthy? Any exit codes (`137` = killed, often out of memory)?
2. `docker compose logs <service>`: the first error, not the last.
3. `docker compose exec app sh`: can it resolve `db`? Is `DATABASE_URL` what you think?
4. `docker compose config`: did interpolation produce what you expected?

### Develop with `watch`
`docker compose watch` (Compose 2.22 and later) syncs or rebuilds services as you edit files, configured with a `develop.watch` section per service. It's an alternative to bind-mounting source code.

**Drill:** with the stack up, add `LOG_LEVEL: debug` to `app`'s `environment:` and run `./check.sh`. Then run `docker compose restart app` and `docker compose exec app env | grep LOG_LEVEL`: nothing, because `restart` reuses the old container config. Now run `docker compose up -d` (Compose notices the change and recreates only `app`) and check again. Finally `docker compose ps -a` to confirm `db` and `redis` were not recreated (their `CREATED` time didn't change).

---

## Further reading
- [Compose file reference](https://docs.docker.com/reference/compose-file/)
- [Networking in Compose](https://docs.docker.com/compose/how-tos/networking/)
- [Control startup order](https://docs.docker.com/compose/how-tos/startup-order/)
- [Interpolation](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/)
- [Secrets in Compose](https://docs.docker.com/compose/how-tos/use-secrets/)
- [Docker volumes](https://docs.docker.com/engine/storage/volumes/)
- [Docker Official Image: postgres](https://hub.docker.com/_/postgres)

Back to [the lesson](README.md).
