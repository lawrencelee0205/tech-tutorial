# 002 · Deep dive: Docker, your first image

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/Dockerfile`. `./check.sh` (needs a running Docker daemon) must still print `PASS`, and each drill names an extra command to confirm the change.

Contents:
1. [Images, containers and layers](#1-images-containers-and-layers)
2. [Dockerfile instructions in depth](#2-dockerfile-instructions-in-depth)
3. [The build cache](#3-the-build-cache)
4. [Choosing and pinning a base image](#4-choosing-and-pinning-a-base-image)
5. [Running as non-root, and other least-privilege defaults](#5-running-as-non-root-and-other-least-privilege-defaults)
6. [Running and debugging containers](#6-running-and-debugging-containers)

---

## 1. Images, containers and layers

### What an image actually is
An image is two things:
- a stack of read-only **filesystem layers** (tarballs of changes: files added, changed or deleted), and
- a **config**: environment variables, working directory, user, exposed ports, the default command.

A container is a process (or several) started from that config, with the layers stacked into one view plus a thin **writable layer** on top. Delete the container and its writable layer goes with it. That's why data that matters lives in volumes (lesson 003).

```
container  ┌─────────────────────────┐  writable, dies with the container
           ├─────────────────────────┤
image      │ COPY app.py             │  read-only, shared by every container
           │ RUN useradd ...         │
           │ python:3.12-slim layers │
           └─────────────────────────┘
```

### A container is not a VM
There's no guest kernel. The process runs on the host kernel, isolated by Linux **namespaces** (its own PID, network, mount and hostname views) and limited by **cgroups** (CPU, memory). `docker run` on a Mac or Windows works because Docker Desktop runs a small Linux VM for you.

### Looking inside an image
```bash
docker history tech-tutorial/infra-002:exercise        # one row per layer, with size
docker image inspect tech-tutorial/infra-002:exercise  # the config as JSON
docker image inspect -f '{{.Config.User}} {{json .Config.Cmd}}' tech-tutorial/infra-002:exercise
```

`check.sh` uses exactly this to read `.Config.User` and `.Size`.

### Deleting a file doesn't shrink an image
Layers are append-only. If one `RUN` downloads a 200 MB archive and the next `RUN` deletes it, the archive is still in the first layer and still shipped. Create and clean up in the *same* instruction:

```dockerfile
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl \
 && rm -rf /var/lib/apt/lists/*
```

Instructions that only change config (`ENV`, `USER`, `EXPOSE`, `CMD`, `LABEL`) add no filesystem content; `docker history` shows them as 0 B.

**Drill:** add `LABEL org.opencontainers.image.source="https://example.com/your-repo"` to `exercise/Dockerfile`. Run `./check.sh`, then `docker history tech-tutorial/infra-002:exercise` and `docker image inspect -f '{{json .Config.Labels}}' tech-tutorial/infra-002:exercise`. Confirm the label is there and that its history row is 0 B. Which row is the largest, and which instruction created it?

---

## 2. Dockerfile instructions in depth

### Pairs people mix up
| Pair | Difference |
|---|---|
| `COPY` vs `ADD` | `ADD` also fetches URLs and auto-extracts local tar archives. Use `COPY` unless you want that magic. |
| `ARG` vs `ENV` | `ARG` exists only at build time (`docker build --build-arg`). `ENV` is baked into the image and visible to the running app. |
| `CMD` vs `ENTRYPOINT` | `ENTRYPOINT` is the fixed program; `CMD` is the default arguments, replaced by anything after the image name in `docker run`. |
| `EXPOSE` vs `-p` | `EXPOSE` is documentation in the image config. Only `-p` (or `ports:` in Compose) actually publishes a port. |

### ENTRYPOINT + CMD
```dockerfile
ENTRYPOINT ["python", "app.py"]
CMD ["--port", "8000"]
```
`docker run img` runs `python app.py --port 8000`; `docker run img --port 9000` runs `python app.py --port 9000`. With only `CMD`, `docker run img sh` replaces the whole command, which is handy for debugging. `docker run --entrypoint sh img` overrides an entrypoint.

### Exec form vs shell form
`CMD ["python", "app.py"]` (JSON array) runs Python directly. `CMD python app.py` runs `/bin/sh -c "python app.py"`. The shell form gives you variable expansion and `&&`, but the shell becomes PID 1, which matters for signals (section 6). If you need a shell for setup, end it with `exec` so the app replaces the shell:

```dockerfile
CMD ["sh", "-c", "exec python app.py --port \"$PORT\""]
```

### Don't put secrets in ARG or ENV
Both are recorded in the image: `ENV` in the config, `ARG` values in the build history of layers that use them. Anyone who can pull the image can read them. For build-time secrets (a private package index token), BuildKit has secret mounts that never land in a layer:

```dockerfile
RUN --mount=type=secret,id=pip_token \
    PIP_INDEX_URL="https://__token__:$(cat /run/secrets/pip_token)@pypi.example.com/simple" \
    pip install -r requirements.txt
```
```bash
docker build --secret id=pip_token,env=PIP_TOKEN .
```

### The build context
`docker build ... app/` sends the `app/` folder (the **context**) to the builder; `COPY` can only see files inside it. A `.dockerignore` file excludes paths from the context, so `.git`, virtualenvs or `.env` files never get copied in by a careless `COPY . .`. BuildKit also reads `<Dockerfile name>.dockerignore` next to the Dockerfile (for `exercise/Dockerfile`, that's `exercise/Dockerfile.dockerignore`), which takes precedence over the one in the context.

**Drill:** add an `ARG APP_VERSION=dev` and an `ENV APP_VERSION=$APP_VERSION` after it. Build with `docker build --build-arg APP_VERSION=1.2.3 -f exercise/Dockerfile -t tech-tutorial/infra-002:exercise app`, then confirm with `docker image inspect -f '{{json .Config.Env}}' tech-tutorial/infra-002:exercise` that `APP_VERSION=1.2.3` made it into the config. `./check.sh` must still pass (it builds without the arg, so you'll see `dev`).

---

## 3. The build cache

### How a step gets reused
For each instruction, the builder checks whether it has a cached layer for *the same parent layer plus the same instruction*:
- `RUN`: the command string. Docker does not look at what the command downloads, so `RUN apt-get update` stays cached for months unless you change the line.
- `COPY`/`ADD`: a checksum of the files being copied. Last-modified times are not considered, so `touch` alone does not bust the cache.
- Once one step misses, **every step after it** rebuilds.

### Order from least to most frequently changed
For a Python service with dependencies, the classic shape is:

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt   # cached until requirements change
COPY . .                                              # only this and later steps rerun on a code edit
```

Copying all the source before `pip install` means every one-line code change reinstalls every dependency.

### Seeing hits and misses
```bash
docker build --progress=plain -f exercise/Dockerfile -t tech-tutorial/infra-002:exercise app
```
Each step prints `CACHED` when reused. `--no-cache` forces a full rebuild, and `--pull` re-checks the base image tag for a newer version (the cache otherwise keeps using the local copy of `python:3.12-slim`).

### BuildKit cache mounts
A cache mount keeps a directory (like pip's download cache) between builds without putting it in the image:

```dockerfile
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements.txt
```

Even when the layer misses, packages come from the local cache. BuildKit is the default builder in current Docker Engine and Docker Desktop.

### CI has no cache by default
A fresh CI runner starts empty, so every step misses. Lesson 006 wires up `cache-from: type=gha` for exactly this reason.

**Drill:** in the reference solution, `RUN useradd` comes *after* `COPY app.py`. Put the user creation before the `COPY` in your Dockerfile (if it isn't already), build once, then append a comment to `app/app.py` (`echo '# cache test' >> app/app.py`) and rebuild with `--progress=plain`. The `useradd` step should say `CACHED` and only `COPY` and later steps rerun. Revert the edit with `git checkout app/app.py` and run `./check.sh`.

---

## 4. Choosing and pinning a base image

### The trade-off
| Base | Shell & package manager | libc | Good for | Watch out for |
|---|---|---|---|---|
| `python:3.12` | yes, plus compilers | glibc | building wheels | size, many packages to patch |
| `python:3.12-slim` | yes, minimal | glibc | most services | no `curl`, no compilers |
| `python:3.12-alpine` | yes (`apk`) | musl | tiny images | wheels built for glibc (`manylinux`) don't apply; packages without `musllinux` wheels compile from source |
| distroless (e.g. `gcr.io/distroless/python3-debian12`) | no | glibc | small attack surface | no shell to debug with; Python version is whatever the distro ships |
| `scratch` | nothing | none | static binaries (Go, Rust) | not usable for Python |

Fewer packages means fewer CVEs to triage, but a scanner finding a CVE in a package your app never loads is noise, not risk. Smaller is a means, not the goal.

### Multi-stage builds
Build with the heavy image, ship with the light one:

```dockerfile
FROM python:3.12 AS build
WORKDIR /app
COPY requirements.txt .
RUN pip wheel --wheel-dir /wheels -r requirements.txt

FROM python:3.12-slim
COPY --from=build /wheels /wheels
RUN pip install --no-cache-dir /wheels/* && rm -rf /wheels
```

Only the last stage becomes the image. Compilers and caches from `build` stay behind. (The `rm -rf` here doesn't shrink the image, because `COPY` already created a layer with the wheels; a cleaner version installs into a virtualenv in the build stage and copies only that.)

### Tags move, digests don't
`python:3.12-slim` is re-pushed whenever Debian or Python ships a patch. That's good for security and bad for reproducibility. A digest pins the exact bytes:

```bash
docker pull python:3.12-slim
docker image inspect -f '{{index .RepoDigests 0}}' python:3.12-slim
# python@sha256:<64 hex chars>
```

```dockerfile
FROM python:3.12-slim@sha256:<digest from above>
```

When both tag and digest are given, the digest wins; the tag is there for humans. Pinning by digest means you must bump it on purpose, which is what Dependabot or Renovate are for. Many teams pin the tag in development and the digest in production builds.

**Drill:** pin your `FROM` to the digest you get from the commands above (keep the tag in front of `@` for readability), and run `./check.sh`. Then, as a comparison, build a copy with `python:3.12-alpine` (`sed 's/3.12-slim[^ ]*/3.12-alpine/' exercise/Dockerfile > /tmp/Dockerfile.alpine && docker build -f /tmp/Dockerfile.alpine -t infra-002:alpine app`). Note that alpine has no `useradd` by default, so you'll need BusyBox's `adduser -D -u 10001 appuser`. Compare sizes with `docker images`.

---

## 5. Running as non-root, and other least-privilege defaults

### Why it matters
Root in a container is the same UID 0 as root on the host, fenced in by namespaces, capabilities and seccomp. A kernel or runtime bug, a mounted Docker socket, or a careless `--privileged` turns "root in a container" into "root on the host". A non-root user removes a whole class of escalation.

### Prefer a numeric UID
```dockerfile
RUN useradd --create-home --uid 10001 appuser
USER 10001
```

Kubernetes `runAsNonRoot: true` can only verify a *numeric* user. With `USER appuser`, the kubelet refuses to start the pod because it can't tell whether `appuser` is UID 0. A UID above 10000 also avoids clashing with real users on the host if a volume is shared.

### File ownership
`COPY` creates files owned by root unless you say otherwise. That's usually what you want: the app can read its code but not change it. When the app must write somewhere, give it exactly that directory:

```dockerfile
COPY --chown=10001:10001 data/ /app/data/
```

### More hardening at run time
| Flag | Effect |
|---|---|
| `--read-only` | root filesystem is read-only; add `--tmpfs /tmp` if the app needs scratch space |
| `--cap-drop=ALL` | drop Linux capabilities; the app here needs none (port 8000 is above 1024) |
| `--security-opt no-new-privileges` | setuid binaries can't raise privileges |
| `--user 10001` | override the image's user |
| `--memory 256m --cpus 0.5` | cgroup limits, so one container can't starve the host |

Kubernetes expresses the same ideas in `securityContext` (`runAsNonRoot`, `readOnlyRootFilesystem`, `allowPrivilegeEscalation: false`, `capabilities.drop: ["ALL"]`), covered in lesson 011.

### Things that quietly undo it
- `-v /var/run/docker.sock:/var/run/docker.sock`: full control of the Docker daemon, which runs as root.
- `--privileged`: all capabilities and all devices.
- Running `chmod -R 777` to "fix" a permission error.

**Drill:** switch to a numeric `USER 10001` and run `./check.sh` (it reports `runs as '10001'`). Then run the image with every hardening flag from the table: `docker run --rm -d --name hardened -p 18001:8000 --read-only --cap-drop=ALL --security-opt no-new-privileges tech-tutorial/infra-002:exercise`, check `curl -s localhost:18001/health` still says `"status": "ok"` and shows `"user": "10001"`, and clean up with `docker rm -f hardened`.

---

## 6. Running and debugging containers

### PID 1 and signals
`docker stop` sends `SIGTERM`, waits 10 seconds (`-t` to change), then sends `SIGKILL`. The process that should react is PID 1 in the container, and PID 1 is special: the kernel does **not** apply default signal actions to it. A signal it has no handler for is simply ignored.

Python installs a handler for `SIGINT` (it raises `KeyboardInterrupt`) but not for `SIGTERM`. So even with the exec form, `app.py` as PID 1 ignores `SIGTERM` and `docker stop` takes the full 10 seconds before the kill. Three fixes:

| Fix | How |
|---|---|
| Handle the signal in the app | `signal.signal(signal.SIGTERM, ...)`; the right fix for real services, which should also finish in-flight requests |
| Use a tiny init | `docker run --init` (or `tini` in the image) runs as PID 1 and forwards signals to your app |
| Change the stop signal | `STOPSIGNAL SIGINT` in the Dockerfile, so Docker sends a signal Python already handles |

With the shell form, `sh` is PID 1 and usually doesn't forward `SIGTERM` to its child at all.

### Publishing ports
`-p 8080:8000` listens on **all** host interfaces. On a laptop on public Wi-Fi, that's everyone. `-p 127.0.0.1:8080:8000` keeps it local. On Linux, Docker manages its own firewall rules, so published ports bypass `ufw` rules you might expect to block them.

### The debugging toolkit
```bash
docker ps -a                          # includes exited containers and their exit codes
docker logs --tail 50 -f <name>       # stdout/stderr of PID 1
docker exec -it <name> sh             # a shell inside (slim has sh; distroless has none)
docker inspect -f '{{.State.ExitCode}} {{.State.OOMKilled}}' <name>
docker run --rm -it --entrypoint sh <image>   # poke around an image that won't start
docker stats                          # live CPU / memory per container
```

`PYTHONUNBUFFERED=1` (set in the solution) matters here: without it, Python buffers stdout when it isn't a terminal, and `docker logs` can look empty while the app is running.

### HEALTHCHECK
A `HEALTHCHECK` instruction makes Docker run a command periodically and mark the container `healthy` or `unhealthy`. Compose uses it for `depends_on` (lesson 003). Plain Docker does **not** restart an unhealthy container; it only reports it. Kubernetes ignores `HEALTHCHECK` and uses its own probes (lesson 005).

`python:3.12-slim` has no `curl`, so use Python itself:

```dockerfile
HEALTHCHECK --interval=10s --timeout=2s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=1)"]
```

**Drill:** first measure the problem: `docker run -d --name s1 tech-tutorial/infra-002:exercise && time docker stop s1` (about 10 s). Add `STOPSIGNAL SIGINT` to `exercise/Dockerfile`, rebuild via `./check.sh`, and time it again with a fresh container (well under a second). Then add the `HEALTHCHECK` above, rerun `./check.sh`, start a container and watch `docker ps` move from `(health: starting)` to `(healthy)`. Clean up with `docker rm -f s1 <name>`.

---

## Further reading
- [Dockerfile reference](https://docs.docker.com/reference/dockerfile/)
- [Building best practices](https://docs.docker.com/build/building/best-practices/)
- [Docker build cache](https://docs.docker.com/build/cache/)
- [Multi-stage builds](https://docs.docker.com/build/building/multi-stage/)
- [Build secrets](https://docs.docker.com/build/building/secrets/)
- [Docker Engine security](https://docs.docker.com/engine/security/)
- [Docker Official Image: python](https://hub.docker.com/_/python)

Back to [the lesson](README.md).
