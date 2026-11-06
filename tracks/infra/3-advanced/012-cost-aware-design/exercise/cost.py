"""Monthly cost model: baseline vs. right-sized + spot + storage tiering + CDN.

Usage: python3 cost.py <prices.json> <usage.json>
"""

import json
import sys
from math import ceil, floor  # noqa: F401


def compute_cost(on_demand, spot, p):
    """Monthly cost of `on_demand` + `spot` instances running all month.
    Spot price = on-demand price x (1 - spot_discount)."""
    # TODO
    return 0.0


def rightsize(instances, util_pct, target_pct, min_instances):
    """Fewest instances that keep p95 utilisation at or below target, never below the minimum."""
    # TODO
    return instances


def storage_cost(u, p, tiered):
    """Block SSD + object storage. Untiered: all objects in standard.
    Tiered: the cold fraction moves to infrequent access, which also charges per GB read."""
    # TODO
    return 0.0


def egress_cost(u, p, cdn):
    """Without CDN: all bytes at internet egress price.
    With CDN: all bytes at CDN price + cache misses also pay internet egress from the origin."""
    # TODO
    return 0.0


# ---- output (no changes needed below) -------------------------------------
def main(prices_path, usage_path):
    p = json.load(open(prices_path))
    u = json.load(open(usage_path))
    per_m = u["requests_per_month"] / 1_000_000

    base = {
        "compute": compute_cost(u["instances"], 0, p),
        "storage": storage_cost(u, p, tiered=False),
        "egress": egress_cost(u, p, cdn=False),
    }
    n = rightsize(u["instances"], u["cpu_p95_utilisation_pct"], u["target_cpu_utilisation_pct"], u["min_instances"])
    spot = floor(n * u["spot_fraction"])
    opt = {
        "compute": compute_cost(n - spot, spot, p),
        "storage": storage_cost(u, p, tiered=True),
        "egress": egress_cost(u, p, cdn=True),
    }

    for name, costs in (("baseline", base), ("optimized", opt)):
        if name == "optimized":
            print(f"rightsized instances {n} (on_demand {n - spot}, spot {spot})")
        for k, v in costs.items():
            print(f"{name} {k} {v:.2f}")
        total = sum(costs.values())
        print(f"{name} total {total:.2f}")
        print(f"{name} per_1M_requests {total / per_m if per_m else 0:.2f}")
    b, o = sum(base.values()), sum(opt.values())
    print(f"savings_pct {(b - o) / b * 100 if b else 0:.1f}")
    print("biggest_baseline_line_item", max(base, key=base.get))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
