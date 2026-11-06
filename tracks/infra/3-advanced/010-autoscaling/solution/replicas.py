"""Compute desired replica counts the way autoscalers do.

Usage: python3 replicas.py <cpu.csv> <queue.csv>

Use integer maths (or fractions.Fraction): with floats, 0.9 * 100 = 90.00000000000001
and ceil() then gives one replica too many.
"""

import csv
import sys
from fractions import Fraction
from math import ceil

TOLERANCE = Fraction(1, 10)  # HPA default: ignore changes within 10% of the target


def clamp(n, lo, hi):
    """-> (value, note) where note is "clamped-min"/"clamped-max"/"" """
    if n < lo:
        return lo, "clamped-min"
    if n > hi:
        return hi, "clamped-max"
    return n, ""


def hpa_desired(current, request_m, usage_m, target_pct, lo, hi):
    """Kubernetes HPA on CPU utilisation.

    utilisation = usage / request          (per pod average, as a %)
    ratio       = utilisation / target
    if |ratio - 1| <= 10%: keep current     (tolerance, avoids flapping)
    else desired = ceil(current * ratio), then clamp to [min, max]
    -> (utilisation_pct as int, desired, note)   note: "tolerance" or clamp note or ""
    """
    util = Fraction(usage_m * 100, request_m)
    ratio = util / target_pct
    if abs(ratio - 1) <= TOLERANCE:
        return round(util), current, "tolerance"
    desired, note = clamp(ceil(current * ratio), lo, hi)
    return round(util), desired, note


def queue_desired(depth, arrivals_per_s, per_pod_per_s, drain_s, lo, hi):
    """Queue-based scaling (KEDA-style): keep up with arrivals AND drain the backlog in drain_s.

    needed throughput = arrivals + depth / drain_s
    desired = ceil(needed / per_pod), clamped to [min, max]
    -> (desired, note)
    """
    needed = Fraction(arrivals_per_s) + Fraction(depth, drain_s)
    return clamp(ceil(needed / per_pod_per_s), lo, hi)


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
