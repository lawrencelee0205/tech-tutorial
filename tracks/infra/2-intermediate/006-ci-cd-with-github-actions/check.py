"""Structural checks for a GitHub Actions workflow. Usage: check.py <ci.yml>"""

import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../lib"))
from checklib import get, load_yaml, read, require, run  # noqa: E402


def as_list(x):
    return x if isinstance(x, list) else [] if x is None else [x]


def main():
    path = sys.argv[1]
    wf = load_yaml(path)
    text = read(path)

    on = get(wf, "on")
    require(isinstance(on, dict), "`on:` should be a map with push and pull_request")
    require("main" in as_list(get(on, "push.branches")), "on.push.branches should include main")
    require("pull_request" in on, "run on pull_request too (that's where CI catches bugs before merge)")
    require("pull_request_target" not in on, "avoid pull_request_target: it runs fork code with secrets")

    perms = get(wf, "permissions")
    require(isinstance(perms, dict) and perms.get("contents") == "read",
            "set top-level permissions: {contents: read} (the default token can often write)")
    require(get(wf, "concurrency.group"), "add top-level concurrency (group + cancel-in-progress)")

    jobs = get(wf, "jobs") or {}
    for name in ("test", "build", "deploy"):
        require(isinstance(jobs.get(name), dict), f"missing job '{name}'")
    for name, job in jobs.items():
        require(job.get("timeout-minutes"), f"job '{name}': set timeout-minutes (default is 6 hours of billed runner)")
        for step in job.get("steps") or []:
            uses = step.get("uses") if isinstance(step, dict) else None
            if uses and not uses.startswith("./"):
                require(re.search(r"@(v\d+(\.\d+)*|[0-9a-f]{40})$", uses),
                        f"job '{name}': pin '{uses}' to a release tag (@v4) or commit SHA, not a branch")

    test = jobs["test"]
    matrix = get(test, "strategy.matrix") or {}
    require(any(isinstance(v, list) and len(v) >= 2 for v in matrix.values()),
            "test: add strategy.matrix with at least 2 versions")
    require("matrix." in str(test.get("steps")), "test: use ${{ matrix.<name> }} in a step")
    steps_txt = str(test.get("steps"))
    require("'cache'" in steps_txt or "actions/cache" in steps_txt, "test: enable dependency caching")

    require("test" in as_list(get(jobs, "build.needs")), "build: needs test")
    require("build" in as_list(get(jobs, "deploy.needs")), "deploy: needs build")
    cond = str(get(jobs, "deploy.if", ""))
    require("refs/heads/main" in cond, "deploy: add `if:` so it only runs for refs/heads/main")
    require("push" in cond, "deploy: also require github.event_name == 'push' in the `if:`")
    require(get(jobs, "deploy.environment"), "deploy: set environment: production (approvals + scoped secrets)")
    require(get(jobs, "deploy.concurrency.cancel-in-progress") is False,
            "deploy: give it its own concurrency group with cancel-in-progress: false (never kill a deploy mid-way)")

    require(not re.search(r"echo[^\n]*secrets\.", text), "never echo secrets in a run step")
    require("secrets.DEPLOY_TOKEN" in text, "deploy: pass DEPLOY_TOKEN from secrets via env")


run(main)
