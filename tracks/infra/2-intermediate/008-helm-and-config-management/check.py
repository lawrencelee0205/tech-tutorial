"""Structural checks for the Helm chart. Usage: check.py <chart dir>"""

import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../lib"))
from checklib import get, load_yaml, read, require, run  # noqa: E402

SECRETISH = re.compile(r"password|passwd|token|api_?key|private_?key", re.I)


def secret_literals(obj, path=""):
    """Yield keys that look like they hold a secret value inline."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}" if path else str(k)
            if SECRETISH.search(str(k)) and not re.search(r"secret", str(k), re.I) \
                    and isinstance(v, (str, int)) and str(v):
                yield p
            yield from secret_literals(v, p)


def main():
    chart = sys.argv[1]
    meta = load_yaml(os.path.join(chart, "Chart.yaml"))
    require(meta.get("apiVersion") == "v2", "Chart.yaml: apiVersion v2 (Helm 3)")
    require(re.fullmatch(r"\d+\.\d+\.\d+", str(meta.get("version", ""))), "Chart.yaml: version must be semver")

    v = load_yaml(os.path.join(chart, "values.yaml"))
    require(isinstance(v, dict), "values.yaml is empty (still all TODOs?)")
    require(isinstance(v.get("replicaCount"), int), "values.yaml: set replicaCount")
    require(get(v, "image.repository"), "values.yaml: set image.repository")
    tag = get(v, "image.tag")
    require(isinstance(tag, str) and tag not in ("", "latest"),
            "values.yaml: image.tag must be a quoted, pinned version string (not latest)")
    require(isinstance(v.get("config"), dict) and v["config"], "values.yaml: add a `config:` map of settings")
    require(get(v, "resources.requests"), "values.yaml: set resources.requests")
    require(get(v, "database.passwordSecret"), "values.yaml: set database.passwordSecret (a Secret *name*)")

    prod = load_yaml(os.path.join(chart, "values-prod.yaml"))
    require(isinstance(prod, dict), "values-prod.yaml is empty (still all TODOs?)")
    require(isinstance(prod.get("replicaCount"), int) and prod["replicaCount"] >= 2,
            "values-prod.yaml: replicaCount >= 2 in production")
    require(get(prod, "config.LOG_LEVEL") and get(prod, "config.LOG_LEVEL") != get(v, "config.LOG_LEVEL"),
            "values-prod.yaml: override config.LOG_LEVEL")
    require(get(prod, "resources.requests"), "values-prod.yaml: override resources for production")
    require("image" not in prod or "repository" not in (prod.get("image") or {}),
            "values-prod.yaml: only override what differs; don't repeat image.repository")

    for name, doc in (("values.yaml", v), ("values-prod.yaml", prod)):
        for key in secret_literals(doc):
            require(False, f"{name}: {key} looks like a secret value; reference a Secret instead")

    dep = read(os.path.join(chart, "templates", "deployment.yaml"))
    cm = read(os.path.join(chart, "templates", "configmap.yaml"))
    code = "\n".join(line for line in dep.splitlines() if not line.lstrip().startswith("#"))
    require(not re.search(r"replicas:\s*\d", code), "deployment.yaml: replicas is hardcoded; use .Values.replicaCount")
    require(".Values.replicaCount" in code, "deployment.yaml: replicas: {{ .Values.replicaCount }}")
    require(".Values.image.repository" in code and ".Values.image.tag" in code,
            "deployment.yaml: image from .Values.image.repository and .Values.image.tag")
    require(":latest" not in code, "deployment.yaml: remove the hardcoded :latest image")
    require(re.search(r"toYaml\s+\.Values\.resources", code), "deployment.yaml: resources via toYaml .Values.resources")
    require("configMapRef" in code, "deployment.yaml: load config with envFrom: - configMapRef")
    require("secretKeyRef" in code and ".Values.database.passwordSecret" in code,
            "deployment.yaml: DATABASE_PASSWORD via secretKeyRef to .Values.database.passwordSecret")
    require(not re.search(r"value:\s*hunter2", code), "deployment.yaml: a plaintext password is still in the template")
    require(re.search(r"checksum/config:.*sha256sum", code),
            "deployment.yaml: add a checksum/config annotation (sha256sum of configmap.yaml) so config changes roll pods")

    cm_code = "\n".join(line for line in cm.splitlines() if not line.lstrip().startswith("#"))
    require(re.search(r"kind:\s*ConfigMap", cm_code), "configmap.yaml: define a ConfigMap")
    require(re.search(r"range .*\.Values\.config", cm_code), "configmap.yaml: range over .Values.config")
    require("quote" in cm_code, "configmap.yaml: quote values (ConfigMap data must be strings: \"true\", not true)")


run(main)
