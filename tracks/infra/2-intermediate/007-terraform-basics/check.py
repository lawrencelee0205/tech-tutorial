"""Structural checks for the Terraform config. Usage: check.py <dir with *.tf>"""

import glob
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../lib"))
from checklib import fail, read, require, run  # noqa: E402


def strip_comments(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return "\n".join(re.sub(r'^((?:[^"#]|"[^"]*")*?)\s*(#|//).*$', r"\1", line) for line in text.splitlines())


def blocks(text, kind):
    """{"label1.label2": body} for every top-level/nested `kind "a" "b" {` block."""
    out = {}
    for m in re.finditer(rf'(?m)^\s*{kind}((?:\s+"[^"]*")*)\s*\{{', text):
        depth, i = 1, m.end()
        while depth and i < len(text):
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        labels = ".".join(re.findall(r'"([^"]*)"', m.group(1)))
        out[labels] = text[m.end():i - 1]
    return out


def main():
    files = sorted(glob.glob(os.path.join(sys.argv[1], "*.tf")))
    require(files, "no .tf files found")
    tf = strip_comments("\n".join(read(f) for f in files))

    for cloud in ("aws", "google", "azurerm"):
        require(not re.search(rf'provider\s+"{cloud}"', tf), f"this lesson is local-only: remove the {cloud} provider")

    tblock = blocks(tf, "terraform")
    require(tblock, "add a `terraform { ... }` block")
    tbody = next(iter(tblock.values()))
    require("required_version" in tbody, "terraform block: set required_version")
    rp = blocks(tbody, "required_providers")
    require(rp, "terraform block: add required_providers")
    rp_body = next(iter(rp.values()))
    for p in ("random", "local"):
        m = re.search(rf"{p}\s*=\s*\{{([^}}]*)\}}", rp_body)
        require(m, f"required_providers: declare {p}")
        require(f'"hashicorp/{p}"' in m.group(1), f"required_providers.{p}: source = \"hashicorp/{p}\"")
        require(re.search(r'version\s*=\s*"[^"]+"', m.group(1)), f"required_providers.{p}: pin a version constraint")

    variables = blocks(tf, "variable")
    env = variables.get("environment")
    require(env is not None, 'declare variable "environment"')
    require(blocks(env, "validation"), 'variable "environment": add a validation block (catch typos like "prd" at plan time)')
    rep = variables.get("replicas")
    require(rep is not None, 'declare variable "replicas"')
    require(re.search(r"type\s*=\s*number", rep), 'variable "replicas": type = number')

    resources = blocks(tf, "resource")
    for r in ("random_pet.service", "random_password.db", "local_file.config", "local_sensitive_file.db_password"):
        require(r in resources, f'missing resource "{r.replace(".", chr(34) + " " + chr(34))}"')
    cfg = resources["local_file.config"]
    require("path.module" in cfg, "local_file.config: build filename from path.module (not a hardcoded absolute path)")
    for ref in ("random_pet.service.id", "var.environment", "var.replicas"):
        require(ref in cfg, f"local_file.config: content should reference {ref}")
    require("random_password.db.result" in resources["local_sensitive_file.db_password"],
            "local_sensitive_file.db_password: content = random_password.db.result")

    outputs = blocks(tf, "output")
    for o in ("service_name", "config_path", "db_password"):
        require(o in outputs, f'missing output "{o}"')
    if not re.search(r"sensitive\s*=\s*true", outputs["db_password"]):
        fail('output "db_password": set sensitive = true')


run(main)
