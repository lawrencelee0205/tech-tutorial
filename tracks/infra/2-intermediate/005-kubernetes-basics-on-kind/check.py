"""Structural checks for a Deployment + Service. Usage: check.py <app.yaml>"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../lib"))
from checklib import find_kind, get, image_is_pinned, load_yaml_all, require, run  # noqa: E402


def selects(selector, labels):
    return bool(selector) and all(labels.get(k) == v for k, v in selector.items())


def main():
    docs = load_yaml_all(sys.argv[1])
    deps, svcs = find_kind(docs, "Deployment"), find_kind(docs, "Service")
    require(deps, "no Deployment found")
    require(svcs, "no Service found")
    d, s = deps[0], svcs[0]

    require(d.get("apiVersion") == "apps/v1", "Deployment apiVersion should be apps/v1")
    require(int(get(d, "spec.replicas", 1)) >= 2, "Deployment: set replicas >= 2 (1 replica = downtime on every restart)")
    labels = get(d, "spec.template.metadata.labels") or {}
    require(selects(get(d, "spec.selector.matchLabels"), labels),
            "Deployment: spec.selector.matchLabels must match spec.template.metadata.labels")

    containers = get(d, "spec.template.spec.containers") or []
    require(containers, "Deployment: no containers")
    for c in containers:
        n = c.get("name", "?")
        require(image_is_pinned(c.get("image")), f"container {n}: pin the image tag (not :latest / no tag)")
        require(c.get("ports"), f"container {n}: declare containerPort")
        for probe in ("readinessProbe", "livenessProbe"):
            p = c.get(probe) or {}
            require(any(k in p for k in ("httpGet", "tcpSocket", "exec", "grpc")),
                    f"container {n}: add a {probe}")
        for key in ("requests.cpu", "requests.memory", "limits.memory"):
            require(get(c, f"resources.{key}"), f"container {n}: set resources.{key}")

    require(selects(get(s, "spec.selector"), labels),
            f"Service selector {get(s, 'spec.selector')} doesn't match pod labels {labels}; it has no endpoints")
    port_names = {p.get("name") for c in containers for p in c.get("ports") or []}
    port_nums = {p.get("containerPort") for c in containers for p in c.get("ports") or []}
    for p in get(s, "spec.ports") or []:
        tp = p.get("targetPort", p.get("port"))
        require(tp in port_names or tp in port_nums or str(tp) in map(str, port_nums),
                f"Service targetPort {tp} matches no containerPort {sorted(map(str, port_nums))}")


run(main)
