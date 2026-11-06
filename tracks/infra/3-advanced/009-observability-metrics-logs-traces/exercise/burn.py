"""SLO error-budget burn rate from per-minute request counts.

Usage: python3 burn.py <requests.csv> [more.csv ...]
CSV columns: minute,requests,errors_5xx  (one row per minute, oldest first)
"""

import csv
import sys

SLO = 0.999                 # 99.9% of requests succeed, over 30 days
PERIOD_HOURS = 30 * 24      # the SLO window: 720 h
FAST_BURN = 14.4            # page threshold: burns 2% of the 30-day budget in 1 h


def load(path):
    """-> list of (requests, errors) tuples, oldest first"""
    # TODO (hint: csv.DictReader)
    return []


def window(rows, minutes):
    """Sum the LAST `minutes` rows -> (requests, errors)"""
    # TODO
    return 0, 0


def burn_rate(requests, errors):
    """How fast we spend the error budget: 1.0 = exactly on budget for the whole period."""
    # TODO: error ratio divided by the error budget (1 - SLO)
    return 0.0


def should_page(burn_long, burn_short):
    """Multi-window: page only if the long window AND the short window both burn fast.
    The long window proves it's significant; the short window proves it's still happening."""
    # TODO
    return False


# ---- output (no changes needed below) -------------------------------------
def main(paths):
    print(f"slo {SLO:.1%} error_budget {1 - SLO:.1%}")
    for path in paths:
        rows = load(path)
        print(f"== {path.rsplit('/', 1)[-1]}")
        burns = {}
        for name, minutes in (("1h", 60), ("5m", 5)):
            req, err = window(rows, minutes)
            burns[name] = burn_rate(req, err) if req else 0.0
            ratio = err / req if req else 0.0
            print(f"window {name} requests {req} errors {err} "
                  f"error_ratio {ratio:.4f} burn_rate {burns[name]:.2f}")
        print("page", "yes" if should_page(burns["1h"], burns["5m"]) else "no")
        # Budget spent in this one hour, as a share of the whole 30-day budget.
        print(f"budget_spent_last_1h {burns['1h'] / PERIOD_HOURS:.2%}")


if __name__ == "__main__":
    main(sys.argv[1:])
