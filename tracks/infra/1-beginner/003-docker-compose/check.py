"""Structural checks for compose.yaml. Usage: check.py <dir containing compose.yaml>"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../lib"))
from checklib import get, image_is_pinned, load_yaml, require, run  # noqa: E402


def as_dict(env):
    """environment: can be a map or a list of KEY=value strings."""
    if isinstance(env, dict):
        return {str(k): str(v) for k, v in env.items()}
    if isinstance(env, list):
        return dict(str(e).split("=", 1) if "=" in str(e) else (str(e), "") for e in env)
    return {}


def main():
    c = load_yaml(os.path.join(sys.argv[1], "compose.yaml"))
    svcs = get(c, "services") or {}
    for name in ("app", "db", "redis"):
        require(isinstance(svcs.get(name), dict), f"service '{name}' is missing or empty")
    app, db, redis = svcs["app"], svcs["db"], svcs["redis"]

    # Images
    for name, svc, base in (("db", db, "postgres"), ("redis", redis, "redis")):
        img = svc.get("image", "")
        require(str(img).startswith(base), f"{name}: use an official '{base}' image")
        require(image_is_pinned(img), f"{name}: pin the image version ('{img}' is not pinned)")

    # Healthchecks
    for name, svc, needle in (("db", db, "pg_isready"), ("redis", redis, "redis-cli")):
        test = get(svc, "healthcheck.test")
        require(test, f"{name}: add a healthcheck (depends_on can't wait for 'healthy' without one)")
        require(needle in " ".join(map(str, test)) if isinstance(test, list) else needle in str(test),
                f"{name}: healthcheck should use {needle}")
        require(get(svc, "healthcheck.interval"), f"{name}: set healthcheck.interval")

    # depends_on with conditions
    dep = app.get("depends_on")
    require(isinstance(dep, dict),
            "app.depends_on must be a map with conditions (a plain list only waits for 'started', not 'ready')")
    for name in ("db", "redis"):
        require(get(dep, f"{name}.condition") == "service_healthy",
                f"app.depends_on.{name}.condition should be service_healthy")

    # Environment
    env = as_dict(app.get("environment"))
    for key, host in (("DATABASE_URL", "@db:"), ("REDIS_URL", "//redis:")):
        require(key in env, f"app: set {key} in environment")
        require("localhost" not in env[key] and "127.0.0.1" not in env[key],
                f"app: {key} points at localhost; inside a container that's the app itself. Use the service name")
        require(host in env[key], f"app: {key} should use the service name as host (expected '{host}')")
    pw = as_dict(db.get("environment")).get("POSTGRES_PASSWORD", "")
    require(pw.startswith("${"), "db: read POSTGRES_PASSWORD from the environment, e.g. ${POSTGRES_PASSWORD:-devonly}")

    # Ports
    require(any("8000" in str(p) for p in app.get("ports") or []), "app: publish port 8000")
    for p in db.get("ports") or []:
        require(str(p).startswith("127.0.0.1:"),
                f"db: port '{p}' is published on all interfaces; bind it to 127.0.0.1")

    # Volumes
    vols = [str(v) for v in db.get("volumes") or []]
    data = [v for v in vols if v.endswith(":/var/lib/postgresql/data")]
    require(data, "db: mount a volume at /var/lib/postgresql/data or data is lost on 'down'")
    vname = data[0].split(":")[0]
    require(not vname.startswith((".", "/")), "db: use a named volume (not a bind mount) for the data dir")
    require(vname in (get(c, "volumes") or {}), f"declare the named volume '{vname}' under top-level volumes:")


run(main)
