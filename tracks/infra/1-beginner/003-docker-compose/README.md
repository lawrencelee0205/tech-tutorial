# 003 · Docker Compose

> Track: `infra` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
Real services don't run alone: they need a database, a cache, maybe a queue. Compose describes that whole stack in one file, so "works on my machine" becomes "works on every machine with `docker compose up`". The classic bugs here are subtle: the app starts before Postgres accepts connections, someone points at `localhost` inside a container, or `down -v` wipes the dev database. Spotting them takes an understanding of how the containers really connect.

## Core concepts (8–10 min)

**One file, one network.** Every service in `compose.yaml` joins a private network where **the service name is the hostname**. From `app`, Postgres is `db:5432`. `localhost` inside a container means *that container*.

```
host:8000 ──► app ──► db:5432     (postgres)
                 └──► redis:6379  (redis)
              [ compose network: service name = DNS name ]
```

**Keys you'll use daily:**

| Key | What it does |
|---|---|
| `image: postgres:16-alpine` / `build: ../app` | use an image, or build one from a folder |
| `ports: ["8000:8000"]` | publish `host:container`. `"127.0.0.1:5432:5432"` = only your laptop can reach it |
| `environment:` | env vars; `${VAR:-default}` reads from your shell or a `.env` file |
| `volumes: [pgdata:/var/lib/postgresql/data]` | *named volume* → data survives `down`/`up` |
| `healthcheck:` | a command Docker runs to decide if the container is *healthy* |
| `depends_on: {db: {condition: service_healthy}}` | wait until `db` is **healthy**, not just started |

**Started ≠ ready.** Postgres takes a few seconds to initialise after its container starts. `depends_on: [db]` (list form) waits only for *started*, so your app crashes on its first connect. Use a `healthcheck` with `condition: service_healthy`. Your app should still retry connections, because databases restart in production too.

**Volumes.** `docker compose down` removes containers but keeps named volumes. `docker compose down -v` deletes them, along with your data. Bind mounts (`./data:/var/lib/...`) work too, but they cause file-permission headaches and are easy to commit by accident.

**Secrets.** Never hardcode a real password in `compose.yaml` (it ends up in git). `${POSTGRES_PASSWORD:-devonly}` reads it from your environment or a git-ignored `.env`, with a clearly dev-only fallback.

**Commands:**

```bash
docker compose up -d --build     # build + start in the background
docker compose ps                # STATUS shows (healthy) / (starting)
docker compose logs -f app       # follow one service's logs
docker compose exec db psql -U app   # shell into a running service
docker compose down              # stop and remove containers (keeps volumes)
docker compose config            # print the resolved file: great for debugging ${VARS}
```

## Hands-on (10–15 min)
`app/` is a tiny service whose `/health` returns 200 only when it can reach both Postgres and Redis. Complete `exercise/compose.yaml`:
1. `db` and `redis` with pinned images and healthchecks (`pg_isready`, `redis-cli ping`),
2. `app` waits for both to be **healthy**, gets `DATABASE_URL`/`REDIS_URL` that use service names,
3. Postgres data in a named volume, password read from `${POSTGRES_PASSWORD:-...}`,
4. if you publish the db port, bind it to `127.0.0.1`.

```bash
cd tracks/infra/1-beginner/003-docker-compose
./check.sh                                  # structure + `docker compose config`

# With the Docker daemon running, try it for real:
cd exercise && docker compose up -d --build
docker compose ps                           # wait for (healthy)
curl localhost:8000/health                  # {"db": "up", "redis": "up", "status": "ok"}
docker compose stop redis && curl -i localhost:8000/health   # 503 degraded
docker compose down                         # add -v only if you want to wipe the db
```

Done = `PASS`. The check validates the file structurally, so it runs without a Docker daemon.

## Check yourself
1. Your app container logs `connection refused` to `localhost:5432`, yet `docker compose ps` shows Postgres healthy. Why?
2. What's the difference between `depends_on: [db]` and `depends_on: {db: {condition: service_healthy}}`?
3. A teammate ran `docker compose down -v` and lost their seeded dev database. What happened, and how do you prevent surprises?

<details>
<summary>Answers</summary>

1. Inside the app container, `localhost` is the app container itself. Use the service name: `db:5432`.
2. The list form waits only until the `db` container has *started*. The condition form waits until its healthcheck passes, i.e. Postgres actually accepts connections.
3. `-v` deletes named volumes, including `pgdata`. Use plain `down` day to day. Keep a seed/migration script so the database can always be rebuilt, and treat volumes as disposable caches, not backups.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (networking, keys and interpolation, healthchecks, volumes, secrets, everyday commands), each with a drill
- [Compose file reference](https://docs.docker.com/reference/compose-file/)
- [Control startup order](https://docs.docker.com/compose/how-tos/startup-order/)

## Next
→ [004 · Networking: DNS and TLS](../004-networking-dns-and-tls/)
