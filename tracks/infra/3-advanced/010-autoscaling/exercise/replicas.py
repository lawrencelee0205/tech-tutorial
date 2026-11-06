"""Compute desired replica counts the way autoscalers do.

Usage: python3 replicas.py <cpu.csv> <queue.csv>

Use integer maths (or fractions.Fraction): with floats, 0.9 * 100 = 90.00000000000001
and ceil() then gives one replica too many.
"""

import csv
import sys
from fractions import Fraction  # noqa: F401
from math import ceil  # noqa: F401

TOLERANCE = Fraction(1, 10)  # HPA default: ignore changes within 10% of the target


def clamp(n, lo, hi):
    """-> (value, note) where note is "clamped-min"/"clamped-max"/"" """
    # TODO
    return n, ""


def hpa_desired(current, request_m, usage_m, target_pct, lo, hi):
    """Kubernetes HPA on CPU utilisation.

    utilisation = usage / request          (per pod average, as a %)
    ratio       = utilisation / target
    if |ratio - 1| <= 10%: keep current     (tolerance, avoids flapping)
    else desired = ceil(current * ratio), then clamp to [min, max]
    -> (utilisation_pct as int, desired, note)   note: "tolerance" or clamp note or ""
    """
    # TODO
    return 0, current, ""


def queue_desired(depth, arrivals_per_s, per_pod_per_s, drain_s, lo, hi):
    """Queue-based scaling (KEDA-style): keep up with arrivals AND drain the backlog in drain_s.

    needed throughput = arrivals + depth / drain_s
    desired = ceil(needed / per_pod), clamped to [min, max]
    -> (desired, note)
    """
    # TODO
    return lo, ""


# ---- output (no changes needed below) -------------------------------------
def rows(path):
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            yield r["name"], [int(v) for k, v in r.items() if k != "name"]


def main(cpu_csv, queue_csv):
    print("== hpa cpu")
    for name, (cur, req, use, tgt, lo, hi) in rows(cpu_csv):
        util, desired, note = hpa_desired(cur, req, use, tgt, lo, hi)
        print(f"{name} util {util}% replicas {cur} -> {desired} {note}".rstrip())
    print("== queue")
    for name, (depth, arr, per, drain, lo, hi) in rows(queue_csv):
        desired, note = queue_desired(depth, arr, per, drain, lo, hi)
        print(f"{name} replicas {desired} {note}".rstrip())


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
