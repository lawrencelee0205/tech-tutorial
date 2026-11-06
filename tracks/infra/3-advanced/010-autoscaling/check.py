"""Structural checks for the Deployment + HPA. Usage: check.py <hpa.yaml>"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../lib"))
from checklib import find_kind, get, load_yaml_all, require, run  # noqa: E402


def main():
    docs = load_yaml_all(sys.argv[1])
    deps, hpas = find_kind(docs, "Deployment"), find_kind(docs, "HorizontalPodAutoscaler")
    require(deps and hpas, "need a Deployment and a HorizontalPodAutoscaler")
    d, h = deps[0], hpas[0]

    for c in get(d, "spec.template.spec.containers") or []:
        require(get(c, "resources.requests.cpu"),
                f"container {c.get('name')}: set resources.requests.cpu (HPA utilisation = usage / request)")

    require(h.get("apiVersion") == "autoscaling/v2", "HPA: use apiVersion autoscaling/v2 (v1 has no behavior/multiple metrics)")
    ref = get(h, "spec.scaleTargetRef") or {}
    require(ref.get("kind") == "Deployment" and ref.get("name") == get(d, "metadata.name"),
            "HPA: scaleTargetRef must point at the Deployment by kind and name")
    lo, hi = get(h, "spec.minReplicas"), get(h, "spec.maxReplicas")
    require(isinstance(lo, int) and lo >= 2, "HPA: minReplicas >= 2 (one pod = no redundancy)")
    require(isinstance(hi, int) and lo < hi <= 30,
            "HPA: maxReplicas should be a deliberate cap above minReplicas (<= 30 here); unbounded scale = unbounded bill")

    cpu = [m for m in get(h, "spec.metrics") or []
           if get(m, "type") == "Resource" and get(m, "resource.name") == "cpu"]
    require(cpu, "HPA: add a Resource metric for cpu")
    target = get(cpu[0], "resource.target") or {}
    require(target.get("type") == "Utilization", "HPA: cpu target type should be Utilization")
    u = target.get("averageUtilization")
    require(isinstance(u, int) and 40 <= u <= 85,
            "HPA: averageUtilization between 40 and 85 (too low = waste, too high = no headroom while pods start)")

    down = get(h, "spec.behavior.scaleDown.stabilizationWindowSeconds")
    require(isinstance(down, int) and down >= 120,
            "HPA: behavior.scaleDown.stabilizationWindowSeconds >= 120 to avoid flapping")
    require(get(h, "spec.behavior.scaleUp.policies"), "HPA: add behavior.scaleUp.policies to bound how fast it grows")


run(main)
