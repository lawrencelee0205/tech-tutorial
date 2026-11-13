# 002 · Docker: your first image

> Track: `infra` · Level: beginner · Time: ~30 min

## Why it matters (2 min)
Containers are how almost all software ships today, from a laptop to Kubernetes. A good image is small, reproducible and doesn't run as root; a bad one is 1 GB, rebuilds from scratch on every change, and hands an attacker root. These trade-offs are where your judgment comes in, and they show up in every security review.

## Core concepts (8–10 min)

**Image vs container.** An *image* is a read-only template (filesystem + start command). A *container* is a running instance of it. One image, many containers.

**Dockerfile instructions you'll use daily:**

| Instruction | What it does |
|---|---|
| `FROM python:3.12-slim` | base image; **pin a version**, never rely on `latest` |
| `WORKDIR /app` | set (and create) the working directory |
| `COPY app.py .` | copy files from the build context into the image |
| `RUN ...` | run a command at *build* time; each one creates a layer |
| `ENV KEY=value` | environment variable for build and run |
| `USER appuser` | the user the process runs as |
| `EXPOSE 8000` | documents the port (doesn't actually publish it) |
| `CMD ["python", "app.py"]` | default start command (exec form, so signals reach your app) |

**Layers and caching.** Each instruction is a cached layer. If a layer's inputs don't change, Docker reuses it. So put rarely-changing steps (installing dependencies) *before* often-changing ones (copying source). It's the difference between 2-second and 2-minute rebuilds.

**Base image size:**

| Base | Approx. size | Notes |
|---|---|---|
| `python:3.12` | ~1 GB | full Debian + build tools |
| `python:3.12-slim` | ~130 MB | good default |
| `python:3.12-alpine` | ~50 MB | musl libc; some Python wheels need compiling |
| distroless | ~50 MB | no shell at all; hardest to debug, smallest attack surface |

**Don't run as root.** If the app is compromised, root in the container makes escaping it far easier. Create a user and switch to it with `USER`.

**Commands:**

```bash
docker build -t myapp:dev .          # build from ./Dockerfile
docker run -d -p 8080:8000 myapp:dev # host port 8080 -> container port 8000
docker ps / docker logs <id> / docker exec -it <id> sh
```

## Hands-on (10–15 min)
`app/app.py` is a tiny HTTP service. Write `exercise/Dockerfile` so that:
1. `GET /health` returns `{"status": "ok", ...}` on port 8000,
2. the container doesn't run as root,
3. the image is under 250 MB.

```bash
cd tracks/infra/1-beginner/002-docker-your-first-image
./check.sh                    # builds app/ with exercise/Dockerfile, runs it and checks it
curl localhost:18000/health   # while debugging, run the container yourself
```

Done = `PASS`. Bonus: check the size with `docker images tech-tutorial/infra-002`, then try the alpine base and compare.

## Check yourself
1. You change one line of `app.py` and rebuild. Which layers are rebuilt?
2. What's the difference between `CMD python app.py` and `CMD ["python", "app.py"]`?
3. Why pin `python:3.12-slim` rather than use `python:latest`?

<details>
<summary>Answers</summary>

1. The `COPY app.py` layer and everything after it. Layers before it come from the cache.
2. The shell form runs `/bin/sh -c "python app.py"`, so the shell is PID 1 and `SIGTERM` from `docker stop` may never reach Python (slow, unclean shutdowns). The exec form runs Python directly as PID 1.
3. Reproducibility: `latest` changes under you, so the same Dockerfile builds a different image next month, possibly with a new major Python version.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (images and layers, Dockerfile instructions, build cache, base images, non-root, running and debugging), each with a drill
- [Dockerfile best practices](https://docs.docker.com/build/building/best-practices/)

## Next
→ [003 · Docker Compose](../003-docker-compose/)
