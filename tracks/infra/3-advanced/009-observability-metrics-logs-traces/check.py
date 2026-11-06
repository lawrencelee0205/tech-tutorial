"""Structural checks for Prometheus alert rules. Usage: check.py <alerts.yaml>"""

import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../lib"))
from checklib import get, load_yaml, require, run  # noqa: E402


def norm(expr):
    return re.sub(r"\s+", "", str(expr))


def main():
    doc = load_yaml(sys.argv[1])
    rules = [r for g in get(doc, "groups") or [] for r in (g or {}).get("rules") or []]
    alerts = {r.get("alert"): r for r in rules if isinstance(r, dict) and r.get("alert")}
    for name in ("ErrorBudgetBurnFast", "HighLatencyP99"):
        require(name in alerts, f"missing alert {name}")

    for name, r in alerts.items():
        e = norm(r.get("expr"))
        require(e, f"{name}: missing expr")
        for m in re.finditer(r"[a-zA-Z_:][a-zA-Z0-9_:]*(?:_total|_bucket)(?=[{\[)>]|$)", e):
            require(re.search(r"(rate|increase)\($", e[:m.start()]),
                    f"{name}: wrap {m.group(0)} in rate()/increase(); a raw counter only ever goes up")
        require(r.get("for"), f"{name}: add `for:` so one bad scrape doesn't page anyone")
        require(get(r, "annotations.summary"), f"{name}: add annotations.summary")
        require(str(get(r, "annotations.runbook_url", "")).startswith("http"),
                f"{name}: add annotations.runbook_url (the on-call needs to know what to do)")

    burn = alerts["ErrorBudgetBurnFast"]
    e = norm(burn["expr"])
    require(get(burn, "labels.severity") == "page", "ErrorBudgetBurnFast: severity should be page")
    require("[1h]" in e and "[5m]" in e, "ErrorBudgetBurnFast: use both a [1h] and a [5m] window")
    require(re.search(r"\)and\(", e) or ")and" in e, "ErrorBudgetBurnFast: combine the two windows with `and`")
    require(e.count("/") >= 2, "ErrorBudgetBurnFast: compare an error *ratio* (errors / total) per window")
    require('code=~"5..' in e, 'ErrorBudgetBurnFast: select errors with code=~"5.."')
    require("sum(rate(" in e or "sumby" in e, "ErrorBudgetBurnFast: sum() the rates across instances before dividing")
    require("14.4" in e and ("0.001" in e or "0.0144" in e),
            "ErrorBudgetBurnFast: threshold is 14.4 x the 0.001 error budget")

    lat = norm(alerts["HighLatencyP99"]["expr"])
    require("histogram_quantile(0.99," in lat, "HighLatencyP99: use histogram_quantile(0.99, ...)")
    require(re.search(r"sum(by\(le\)\(rate|\(rate\(.*\)\)by\(le\))", lat),
            "HighLatencyP99: aggregate buckets with sum by (le) (rate(..._bucket[5m])) before the quantile")


run(main)
