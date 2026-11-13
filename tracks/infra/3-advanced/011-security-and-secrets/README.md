# 011 · Security and secrets

> Track: `infra` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
Most breaches aren't clever zero-days. They're a leaked credential, an over-privileged service account, or a container running as root that turned one bug into control of the whole node. Each default you tighten shrinks the **blast radius** of the compromise you didn't prevent. Knowing what your service actually needs, and denying everything else, is a judgment only someone who knows the system can make. It also holds up a security review.

## Core concepts (8–10 min)

**Least privilege, everywhere.** Ask "what's the worst this identity can do if stolen?" and make the answer boring.

**1. Workload identity and RBAC.** Every pod runs as a ServiceAccount, `default` unless you say otherwise. RBAC = *who* (subject) can do *which verbs* on *which resources*, *where*:

| Object | Scope |
|---|---|
| `Role` + `RoleBinding` | one namespace, the right default |
| `ClusterRole` + `ClusterRoleBinding` | **every** namespace, plus cluster-scoped objects |

`verbs: ["*"]` on `resources: ["*"]` is cluster-admin. `get` on `secrets` = read every password in the namespace. Pin to `resourceNames` when you can. A pod that never calls the API should set `automountServiceAccountToken: false`. Test permissions with `kubectl auth can-i --as=system:serviceaccount:default:orders-api get secrets`.

**2. Lock down the container:**

```yaml
securityContext:                 # pod level
  runAsNonRoot: true             # kubelet refuses to start a root container
  runAsUser: 10001
  seccompProfile: {type: RuntimeDefault}   # block dangerous syscalls
containers:
  - securityContext:
      allowPrivilegeEscalation: false      # no setuid / sudo tricks
      readOnlyRootFilesystem: true         # attacker can't drop binaries; mount emptyDir for /tmp
      capabilities: {drop: ["ALL"]}        # web apps need none
      # never: privileged: true, hostNetwork, hostPID, hostPath mounts
```

[Pod Security Standards](https://kubernetes.io/docs/concepts/security/pod-security-standards/) ("restricted") enforce this per namespace: `kubectl label ns prod pod-security.kubernetes.io/enforce=restricted`.

**3. Secrets.**
- Never in git, manifests, images, `values.yaml`, CI logs, or error messages.
- A Kubernetes `Secret` is only base64, **not encryption**. Enable encryption at rest and restrict `get secrets` RBAC.
- The source of truth is a secret manager (Vault, AWS/GCP Secret Manager), synced in by the External Secrets Operator or the CSI driver, or committed encrypted with sealed-secrets/SOPS.
- Prefer short-lived, workload-identity credentials (IRSA, GKE Workload Identity) over long-lived keys. **Rotate** anything that leaks; deleting the git commit isn't enough.

**4. Supply chain.** A tag (`:1.4.2`) can be re-pushed; a digest (`@sha256:…`) can't. Scan images and manifests in CI: `trivy image ghcr.io/x/y:1.4.2`, `trivy config k8s/`. Fail on fixable HIGH/CRITICAL, and rebuild regularly to pick up base-image patches. Use minimal bases (distroless, `-slim`).

## Hands-on (10–15 min)
`exercise/app.yaml` runs, but it would fail any review: a cluster-wide wildcard ClusterRole, the `default` service account, a privileged container, `:latest`, and a plaintext production password. Harden it so the app gets exactly what it needs: `get`/`watch` on its own ConfigMap, and its DB password from a Secret.

```bash
cd tracks/infra/3-advanced/011-security-and-secrets
./check.sh                       # one finding at a time; fix and re-run
```

Optional real scanners: [trivy](https://trivy.dev/latest/getting-started/installation/) (`check.sh` runs `trivy config` if installed). Scan a real image to see what a CVE report looks like: `trivy image python:3.12-slim`. On your kind cluster:

```bash
kubectl apply -f solution/app.yaml
kubectl auth can-i --as=system:serviceaccount:default:orders-api list secrets      # no
kubectl auth can-i --as=system:serviceaccount:default:orders-api get configmap/orders-config   # yes
```

Done = `PASS`.

## Check yourself
1. Someone committed a live API key, then force-pushed it away 5 minutes later. Is that enough?
2. Why is `readOnlyRootFilesystem: true` worth the hassle of an extra `/tmp` volume?
3. A teammate says "Kubernetes Secrets are encrypted, so we can give the CI service account `get secrets` cluster-wide." What's wrong?

<details>
<summary>Answers</summary>

1. No. Treat it as compromised: bots scrape public pushes within seconds, and forks, clones, CI caches and PR refs may keep the commit. **Rotate the key first**, check the provider's logs for misuse, then clean the history. Add secret scanning (gitleaks, GitHub push protection) to stop the next one.
2. Most exploit chains need to write and run something: a downloaded payload, a modified binary, a web shell. A read-only root filesystem blocks that, and it also catches apps that write state to local disk, which breaks scaling anyway. The `/tmp` emptyDir is a small, explicit, size-limited exception.
3. Secrets are base64-encoded. Encryption at rest (if enabled) only protects etcd on disk; anyone with `get secrets` reads them in plain text. Cluster-wide, a compromised CI token then holds every credential in every namespace. Scope it to one namespace, to named secrets, or give CI no secret access at all.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (service accounts and workload identity, RBAC, container lockdown, Pod Security Standards, Secrets and secret managers, supply chain), each with a drill
- [Kubernetes: RBAC good practices](https://kubernetes.io/docs/concepts/security/rbac-good-practices/)
- [Pod Security Standards](https://kubernetes.io/docs/concepts/security/pod-security-standards/)
- [OWASP Secrets Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html)
- [External Secrets Operator](https://external-secrets.io/latest/)

## Next
→ [012 · Cost-aware design](../012-cost-aware-design/)
