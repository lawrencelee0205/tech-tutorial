"""Check a landing-zone plan. Usage: check.py <landing-zone.yaml> <regions.json>"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../lib"))
from checklib import fail, load_json, load_yaml, require, run  # noqa: E402

PROVIDERS = {"aws": "aws_account", "gcp": "gcp_project"}
NEEDED_TAGS = {"team", "service", "env", "cost-center"}


def check_regions(plan, regions):
    jurisdiction = plan.get("data_jurisdiction")
    require(jurisdiction, "set data_jurisdiction")
    for cloud in PROVIDERS:
        r = (plan.get("regions") or {}).get(cloud) or {}
        for role in ("primary", "dr"):
            name = r.get(role)
            require(name in regions[cloud], f"regions.{cloud}.{role}: {name!r} is not a {cloud} region in data/regions.json")
            where = regions[cloud][name]["jurisdiction"]
            require(where == jurisdiction,
                    f"regions.{cloud}.{role}: {name} ({regions[cloud][name]['city']}) is in {where}, "
                    f"not {jurisdiction}. A region's name prefix ('eu-', 'europe-') is not a legal jurisdiction")
        require(r["primary"] != r["dr"], f"regions.{cloud}: dr must be a different region from primary")


def check_environments(plan, regions):
    envs = plan.get("environments") or []
    by_name = {e.get("name"): e for e in envs if isinstance(e, dict)}
    for name in ("prod", "staging", "dev"):
        require(name in by_name, f"environments: add {name}")

    for cloud, key in PROVIDERS.items():
        ids = [e.get(key) for e in envs]
        require(all(isinstance(i, str) and i and "TODO" not in i for i in ids), f"environments: every environment needs a {key}")
        require(len(set(ids)) == len(ids),
                f"environments: each environment needs its own {key}; sharing one means dev can break (or read) prod")

    primary = {cloud: plan["regions"][cloud]["primary"] for cloud in PROVIDERS}
    for env in envs:
        name = env.get("name")
        budget = env.get("monthly_budget_usd")
        require(isinstance(budget, (int, float)) and budget > 0, f"environments.{name}: set monthly_budget_usd > 0")
        for cloud in PROVIDERS:
            zones = ((env.get("zones") or {}).get(cloud)) or []
            require(zones, f"environments.{name}.zones.{cloud}: list at least one zone")
            valid = regions[cloud][primary[cloud]]["zones"]
            for z in zones:
                require(z in valid, f"environments.{name}.zones.{cloud}: {z!r} is not a zone of {primary[cloud]} "
                                    f"(valid: {', '.join(valid)})")
            require(len(set(zones)) == len(zones), f"environments.{name}.zones.{cloud}: duplicate zone")
            if name == "prod":
                require(len(zones) >= 2, f"environments.prod.zones.{cloud}: prod needs at least 2 zones to survive a zone outage")

    require(by_name["prod"]["monthly_budget_usd"] > max(by_name["dev"]["monthly_budget_usd"], by_name["staging"]["monthly_budget_usd"]),
            "budgets: prod should have the largest budget; a dev budget above prod usually means something is left running")


def check_shared(plan):
    shared = plan.get("shared") or []
    names = {s.get("name") for s in shared if isinstance(s, dict)}
    require("log-archive" in names, "shared: add a log-archive account/project for audit logs")
    app_ids = {e.get(k) for e in plan["environments"] for k in PROVIDERS.values()}
    for s in shared:
        for cloud, key in PROVIDERS.items():
            sid = s.get(key)
            require(isinstance(sid, str) and sid and "TODO" not in sid, f"shared.{s.get('name')}: set {key}")
            require(sid not in app_ids, f"shared.{s.get('name')}.{key}: must not be one of the application environments; "
                                        "admins of prod shouldn't be able to delete the audit trail")

    tags = set(plan.get("required_tags") or [])
    missing = NEEDED_TAGS - tags
    require(not missing, f"required_tags: missing {', '.join(sorted(missing))}")


def main():
    plan = load_yaml(sys.argv[1])
    regions = load_json(sys.argv[2])
    require(isinstance(plan, dict), "landing-zone.yaml should be a mapping")
    check_regions(plan, regions)
    check_environments(plan, regions)
    check_shared(plan)


run(main)
