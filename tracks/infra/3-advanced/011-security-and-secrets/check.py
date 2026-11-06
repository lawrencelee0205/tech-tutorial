"""Security checks for ServiceAccount/RBAC/Deployment. Usage: check.py <app.yaml>"""

import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../lib"))
from checklib import find_kind, get, load_yaml_all, require, run  # noqa: E402

SECRET_NAME = re.compile(r"PASSWORD|PASSWD|SECRET|TOKEN|API_?KEY|PRIVATE_?KEY", re.I)


def main():
    docs = load_yaml_all(sys.argv[1])

    # --- RBAC: least privilege -------------------------------------------
    require(not find_kind(docs, "ClusterRole") and not find_kind(docs, "ClusterRoleBinding"),
            "use a namespaced Role/RoleBinding; a ClusterRoleBinding grants access in every namespace")
    roles, bindings = find_kind(docs, "Role"), find_kind(docs, "RoleBinding")
    require(roles and bindings, "add a Role and a RoleBinding")
    role = roles[0]
    for rule in role.get("rules") or []:
        for field in ("apiGroups", "resources", "verbs"):
            require("*" not in (rule.get(field) or []), f"Role: no wildcards in {field}")
        require("secrets" not in (rule.get("resources") or []),
                "Role: the app gets its password via the pod spec; it must not read Secrets from the API")
        extra = set(rule.get("verbs") or []) - {"get", "list", "watch"}
        require(not extra, f"Role: the app only reads; remove verbs {sorted(extra)}")
        require(rule.get("resourceNames"), "Role: restrict to the one ConfigMap with resourceNames")
    b = bindings[0]
    require(get(b, "roleRef.kind") == "Role" and get(b, "roleRef.name") == get(role, "metadata.name"),
            "RoleBinding: roleRef must point at the Role")
    require(any(s.get("kind") == "ServiceAccount" and s.get("name") == "orders-api" for s in b.get("subjects") or []),
            "RoleBinding: bind the orders-api ServiceAccount")

    # --- Pod --------------------------------------------------------------
    deps = find_kind(docs, "Deployment")
    require(deps, "no Deployment found")
    pod = get(deps[0], "spec.template.spec") or {}
    require(pod.get("serviceAccountName") == "orders-api",
            "Deployment: set serviceAccountName: orders-api (not the shared `default` account)")
    for k in ("hostNetwork", "hostPID", "hostIPC"):
        require(not pod.get(k), f"Deployment: {k} gives the pod access to the node; remove it")
    psc = pod.get("securityContext") or {}
    require(psc.get("runAsNonRoot") is True, "pod securityContext: runAsNonRoot: true")
    require(isinstance(psc.get("runAsUser"), int) and psc["runAsUser"] > 0, "pod securityContext: runAsUser > 0")
    require(get(psc, "seccompProfile.type") == "RuntimeDefault", "pod securityContext: seccompProfile.type RuntimeDefault")

    mounts_tmp = False
    for c in pod.get("containers") or []:
        n = c.get("name")
        img = str(c.get("image", ""))
        require(not img.endswith(":latest") and re.search(r"@sha256:[0-9a-f]{64}$", img),
                f"container {n}: pin the image by digest (name:tag@sha256:...); tags are mutable")
        sc = c.get("securityContext") or {}
        require(not sc.get("privileged"), f"container {n}: privileged: true = root on the node; remove it")
        require(sc.get("allowPrivilegeEscalation") is False, f"container {n}: allowPrivilegeEscalation: false")
        require(sc.get("readOnlyRootFilesystem") is True, f"container {n}: readOnlyRootFilesystem: true")
        require("ALL" in (get(sc, "capabilities.drop") or []), f"container {n}: capabilities.drop: [ALL]")
        for e in c.get("env") or []:
            if SECRET_NAME.search(str(e.get("name"))):
                require("value" not in e and get(e, "valueFrom.secretKeyRef"),
                        f"container {n}: {e.get('name')} is a plaintext secret in the manifest; use valueFrom.secretKeyRef")
        mounts_tmp |= any(m.get("mountPath") == "/tmp" for m in c.get("volumeMounts") or [])
    require(mounts_tmp, "mount a writable emptyDir at /tmp (read-only root filesystem breaks apps that write temp files)")
    require(any("emptyDir" in v for v in pod.get("volumes") or []), "declare the emptyDir volume under spec.volumes")


run(main)
