# 011 · Deep dive: Security and secrets

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: either a change to `exercise/app.yaml` that `./check.sh` must still accept, or a few commands against your kind cluster (lesson 005) or local Docker. Nothing here needs a cloud account, and no drill uses a real secret: use throwaway values like `devonly`.

Contents:
1. [Service accounts and workload identity](#1-service-accounts-and-workload-identity)
2. [RBAC](#2-rbac)
3. [Locking down the container](#3-locking-down-the-container)
4. [Pod Security Standards and admission](#4-pod-security-standards-and-admission)
5. [Kubernetes Secrets and secret managers](#5-kubernetes-secrets-and-secret-managers)
6. [Supply chain: images you can trust](#6-supply-chain-images-you-can-trust)

---

## 1. Service accounts and workload identity

### Every pod has an identity
A pod runs as a **ServiceAccount** (`default` if you don't choose one). Unless you opt out, Kubernetes mounts a token for it at `/var/run/secrets/kubernetes.io/serviceaccount/` (`token`, `ca.crt`, `namespace`). Any process in the container, including an attacker's, can use that token to call the API server with the account's permissions.

### Today's tokens are short-lived
Since Kubernetes 1.24, ServiceAccounts no longer get a long-lived token Secret automatically. Pods instead get a **projected** token that is:
- **time-bound**: it expires (around an hour by default), and the kubelet refreshes it,
- **audience-bound**: it's only valid for the audience it was issued to,
- **object-bound**: it becomes invalid when the pod is deleted.

`kubectl create token <sa> --duration=10m` issues one by hand for testing. Avoid creating `kubernetes.io/service-account-token` Secrets by hand: those never expire.

### Turn it off when unused
Most application pods never call the Kubernetes API. Set this on the pod (or on the ServiceAccount; the pod setting wins):

```yaml
spec:
  automountServiceAccountToken: false
```

The `orders-api` in this lesson does need the token (it watches its ConfigMap), so the solution keeps it and grants the smallest possible role instead.

### Identity outside the cluster
To call cloud APIs, don't put a long-lived cloud key in a Secret. Use **workload identity federation**: the cloud trusts the cluster's ServiceAccount tokens (via OIDC) and exchanges them for short-lived cloud credentials. Examples: AWS IRSA or EKS Pod Identity, GKE Workload Identity Federation, Azure Workload Identity. Nothing long-lived to leak or rotate.

### One ServiceAccount per workload
Sharing `default` (or one account for everything) means every pod gets the union of all permissions, and audit logs can't tell who did what. Separate accounts cost nothing.

**Drill:** on kind, apply `solution/app.yaml`, then issue a token and decode its claims:
`kubectl create token orders-api --duration=10m | python3 -c 'import sys, base64, json; p = sys.stdin.read().split(".")[1]; print(json.dumps(json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4))), indent=2))'`.
Find `sub` (`system:serviceaccount:default:orders-api`), `aud` and `exp`, and work out the lifetime from `iat` and `exp`. Then add a second ServiceAccount, `orders-migrate`, with `automountServiceAccountToken: false` to `exercise/app.yaml` (for a future migration Job that never calls the API) and run `./check.sh`.

---

## 2. RBAC

### The model
A **Role** lists rules: `apiGroups` + `resources` (+ optional `resourceNames`) + `verbs`. A **RoleBinding** grants a Role to subjects (users, groups, ServiceAccounts). Permissions only add up; there are no "deny" rules.

| Verb | HTTP | Note |
|---|---|---|
| `get` | GET one object | |
| `list` | GET a collection | returns **full objects**: `list secrets` reads every Secret |
| `watch` | GET with `?watch=true` | streams full objects as they change |
| `create`, `update`, `patch`, `delete`, `deletecollection` | POST, PUT, PATCH, DELETE | |
| `escalate`, `bind`, `impersonate` | special | let a subject grant or assume more than it has |

### Scope combinations

| Role kind | Bound with | Grants |
|---|---|---|
| `Role` | `RoleBinding` | that namespace only |
| `ClusterRole` | `RoleBinding` | the ClusterRole's rules, but **only in the binding's namespace** (a handy way to reuse one definition) |
| `ClusterRole` | `ClusterRoleBinding` | every namespace, plus cluster-scoped objects (nodes, namespaces, CRDs) |

The built-in `view`, `edit` and `admin` ClusterRoles are good starting points. `view` deliberately excludes Secrets.

### `resourceNames` limits
`resourceNames` works for `get`, `update`, `patch` and `delete` on named objects. It can't restrict `create` (the name may not exist yet). If you restrict `list` or `watch` by name, the client has to send a `metadata.name` field selector, or the request is denied. The solution allows `watch` on `orders-config` only, so the app must watch with `fieldSelector=metadata.name=orders-config`. That's a real detail to tell the app's developers.

### Hidden escalation paths
Some permissions are worth more than they look:
- **`create pods`** (or Deployments, Jobs...) in a namespace lets you run a pod as **any** ServiceAccount there, and mount any Secret there. It's effectively "everything those accounts can do".
- `get`/`list` on `secrets` hands over every credential in scope.
- `escalate`, `bind` and `impersonate` let a subject grant or assume more than it has.
- `nodes/proxy`, and write access to webhooks or CRDs, can reach far beyond their namespace.

### Test, don't guess
```bash
kubectl auth can-i --list --as=system:serviceaccount:default:orders-api -n default
kubectl auth can-i get configmap/orders-config --as=system:serviceaccount:default:orders-api
kubectl auth can-i list secrets --as=system:serviceaccount:default:orders-api
```
Put a few `can-i` checks in CI for important accounts, so a later chart change can't widen them silently.

**Drill:** on kind with `solution/app.yaml` applied, run the three commands above, then `kubectl auth can-i list configmaps --as=system:serviceaccount:default:orders-api`. Explain why `get configmap/orders-config` is `yes` but `list configmaps` is `no`. Then apply your `exercise/app.yaml` (after `./check.sh` passes) and confirm the `--list` output matches the solution's.

---

## 3. Locking down the container

### What each field stops

| Field | Level | What it does | Stops |
|---|---|---|---|
| `runAsNonRoot: true` | pod or container | kubelet refuses to start a container whose UID is 0 | root inside the container, which is one bug away from root-equivalent on the node |
| `runAsUser` / `runAsGroup` | pod or container | sets the UID/GID, overriding the image's `USER` | images that default to root |
| `fsGroup` | pod | gives supported volumes this group, so a non-root user can write them | "permission denied" on volumes |
| `seccompProfile: RuntimeDefault` | pod or container | the runtime's default syscall filter | dozens of rarely needed, often exploited syscalls |
| `allowPrivilegeEscalation: false` | container | sets the kernel's `no_new_privs` flag | setuid binaries such as `sudo` gaining privileges |
| `readOnlyRootFilesystem: true` | container | the image's filesystem can't be written | dropping and running tools, modifying binaries |
| `capabilities.drop: ["ALL"]` | container | removes Linux capabilities (raw sockets, chown, kill...) | many container escape and network tricks |

### Gotchas
- **`runAsNonRoot` needs a numeric user.** If the image says `USER appuser` and you don't set `runAsUser`, the kubelet can't prove it's non-root and refuses to start the container. Use a numeric `USER 10001` in the Dockerfile, or set `runAsUser`.
- **Read-only root needs writable scratch space.** Mount an `emptyDir` wherever the app writes (`/tmp`, a cache directory). Give it a `sizeLimit`, and the pod is evicted instead of filling the node's disk. `medium: Memory` makes it tmpfs, and that memory counts against the container's memory limit.
- **Low ports.** A process without capabilities can't bind ports below 1024. Listen on 8080 and let the Service map port 80 to it.
- **`fsGroup` on big volumes** makes the kubelet change ownership of every file at mount time, which can be slow. `fsGroupChangePolicy: OnRootMismatch` skips that when the top directory already matches.
- **Never** in application pods: `privileged: true`, `hostNetwork`, `hostPID`, `hostIPC`, `hostPath` volumes. Each one gives the container a piece of the node.

### Same ideas in plain Docker
The pod fields map directly to `docker run` flags, which makes them easy to try locally:

| Kubernetes | `docker run` |
|---|---|
| `runAsUser: 10001`, `runAsGroup: 10001` | `--user 10001:10001` |
| `readOnlyRootFilesystem: true` | `--read-only` |
| `emptyDir` at `/tmp` | `--tmpfs /tmp` |
| `capabilities.drop: ["ALL"]` | `--cap-drop ALL` |
| `allowPrivilegeEscalation: false` | `--security-opt no-new-privileges` |

**Drill:** with Docker running, try the locked-down flags on a public image: `docker run --rm --read-only --user 10001:10001 --cap-drop ALL --security-opt no-new-privileges python:3.12-slim sh -c 'id; touch /x; touch /tmp/y && echo tmp-ok'`. Both `touch` commands should fail with "Read-only file system". Add `--tmpfs /tmp` and run it again: now `tmp-ok` prints. Then make sure your `exercise/app.yaml` has the matching `/tmp` emptyDir with a `sizeLimit`, and run `./check.sh`.

---

## 4. Pod Security Standards and admission

### Three levels

| Level | Meant for | Highlights |
|---|---|---|
| `privileged` | system components (CNI, storage drivers) | no restrictions |
| `baseline` | most workloads, with minimal changes | blocks `privileged`, host namespaces, `hostPath`, host ports, extra capabilities |
| `restricted` | security-sensitive apps, and a good default for your own | baseline, plus `runAsNonRoot`, `allowPrivilegeEscalation: false`, drop `ALL` capabilities (only `NET_BIND_SERVICE` may be added back), seccomp `RuntimeDefault` or `Localhost`, and only safe volume types |

`restricted` doesn't require `readOnlyRootFilesystem`. That one you enforce yourself (review, `check.sh`, a policy engine).

### Pod Security Admission
Built into Kubernetes (stable since 1.25, the release that removed the old PodSecurityPolicy). You set it per namespace with labels:

```bash
kubectl label namespace prod \
  pod-security.kubernetes.io/enforce=restricted \
  pod-security.kubernetes.io/enforce-version=v1.33 \
  pod-security.kubernetes.io/warn=restricted \
  pod-security.kubernetes.io/audit=restricted
```

| Mode | Effect |
|---|---|
| `enforce` | rejects violating **pods** |
| `warn` | returns a warning to the client (`kubectl` prints it) |
| `audit` | adds an annotation to the audit log entry |

The trap: `enforce` checks **pods**, not Deployments. A violating Deployment is accepted, and then its ReplicaSet silently fails to create pods (look at the ReplicaSet's events). `warn` and `audit` also check workload templates, which is why you set `warn` together with `enforce`.

Pinning `enforce-version` keeps the rules from changing under you when the cluster upgrades. Roll out a stricter level with `warn` and `audit` first, fix what they report, then switch on `enforce`.

### Beyond the built-in levels
For rules PSS doesn't have ("images only from our registry", "every Deployment needs resource requests", "`readOnlyRootFilesystem` required"), use a policy engine: Kyverno, OPA Gatekeeper, or the built-in ValidatingAdmissionPolicy with CEL expressions (stable since Kubernetes 1.30).

**Drill:** on kind: `kubectl create namespace psa-test`, then label it with `enforce=restricted` and `warn=restricted` as above (without the version label). Run `kubectl apply -n psa-test --dry-run=server -f solution/app.yaml` and confirm there are no warnings. Then `sed 's/allowPrivilegeEscalation: false/allowPrivilegeEscalation: true/' solution/app.yaml | kubectl apply -n psa-test --dry-run=server -f -` and read the warning on the Deployment. Note that the Deployment itself is still accepted. Finally run your `exercise/app.yaml` through the same dry run: no warnings means you pass `restricted`.

---

## 5. Kubernetes Secrets and secret managers

### What a Secret is, and isn't
A Secret is a ConfigMap-like object whose values are **base64-encoded**. Encoding isn't encryption: anyone who can read the object can read the value. What Secrets do give you:
- separate RBAC (`view` can't read them),
- encryption at rest in etcd, **if** the cluster is configured for it (an `EncryptionConfiguration` on the API server, ideally with a KMS provider; managed clusters usually offer this as an option). By default, Secret data in etcd is not encrypted,
- delivery to pods as env vars or files, without the value appearing in the pod spec.

### Env var or file?

| | Env var (`secretKeyRef`) | File (`secret` volume) |
|---|---|---|
| Rotation | needs a pod restart | the kubelet updates the file (not with `subPath`) |
| Leak risk | inherited by child processes; often dumped by crash reporters and debug endpoints | stays on a tmpfs mount, readable only per file permissions |
| App support | trivial | the app must read (and maybe re-read) the file |

Files are the safer default for high-value secrets. Env vars are fine for many apps if you know where your env could be printed.

### Getting secrets into the cluster
The source of truth should be a secret manager (Vault, AWS Secrets Manager, GCP Secret Manager, Azure Key Vault), with:
- audit logs of every read,
- rotation, ideally automatic,
- short-lived, dynamic credentials where possible (Vault can issue a database user per pod).

Bridges into Kubernetes:

```yaml
# External Secrets Operator: sync one key from a secret manager into Secret orders-db.
apiVersion: external-secrets.io/v1   # older ESO releases use v1beta1
kind: ExternalSecret
metadata:
  name: orders-db
spec:
  refreshInterval: 1h
  secretStoreRef:
    kind: ClusterSecretStore
    name: company-secret-manager
  target:
    name: orders-db                  # the Secret the pod references
  data:
    - secretKey: password
      remoteRef:
        key: prod/orders/db
        property: password
```

Alternatives: the Secrets Store CSI driver (mounts files straight from the manager), sealed-secrets (encrypted `SealedSecret` objects in git), and SOPS-encrypted files.

### When a secret leaks
Order matters:
1. **Rotate or revoke** the credential first. The leaked value must stop working.
2. **Check for misuse** in the provider's audit logs, from before the leak until the rotation.
3. **Clean up** git history (`git filter-repo`), CI logs and caches, but assume copies exist anyway.
4. **Prevent** the next one: secret scanning in pre-commit and CI (gitleaks, TruffleHog), and push protection on the Git host.

**Drill:** switch the DB password in `exercise/app.yaml` from an env var to a file. Add a `secret` volume for Secret `orders-db` with `defaultMode: 0440` (YAML reads the leading 0 as octal), mount it read-only at `/etc/orders-db`, set the pod's `fsGroup: 10001` so user 10001 can read it (the files are owned by root, with group set to `fsGroup`), and replace the `DATABASE_PASSWORD` env var with `DATABASE_CREDENTIALS_DIR=/etc/orders-db`. Run `./check.sh`. On kind, `kubectl create secret generic orders-db --from-literal=password=devonly`, then `kubectl get secret orders-db -o jsonpath='{.data.password}' | base64 -d` to see that anyone with `get secrets` reads it in one line.

---

## 6. Supply chain: images you can trust

### Tags move, digests don't
`ghcr.io/example/orders-api:1.4.2` is a pointer that anyone with push access can move. `@sha256:...` is the hash of the content itself: if it pulls, it's exactly what you tested. Writing both (`name:1.4.2@sha256:...`) keeps it readable; the runtime uses the digest.

```bash
docker buildx imagetools inspect python:3.12-slim      # shows the index digest and each platform's
crane digest python:3.12-slim                          # same, with go-containerregistry's crane
```

Multi-arch images have an **index** digest that points at one manifest per platform. Pin the index digest, so amd64 and arm64 nodes each pull their own build.

Digest pins go stale on purpose: they never pick up patched base images. Let a bot (Renovate, for example) open PRs that bump digests, and run tests on them.

### Scan, and act on the results
```bash
trivy image --severity HIGH,CRITICAL --ignore-unfixed python:3.12-slim   # CVEs in OS packages and libraries
trivy config exercise/                                                    # misconfigurations in manifests
```
- `--ignore-unfixed` hides CVEs with no available fix, so the failing list is actionable.
- Scan in CI on every build **and** on a schedule: new CVEs are published against images you already run.
- Fewer packages, fewer CVEs: multi-stage builds, then a minimal runtime image (`-slim`, distroless, or `scratch` for static binaries). Distroless images have no shell, which also makes `kubectl exec` less useful to an attacker.

### Know what's inside, and who built it
- **SBOM** (software bill of materials): a list of every package in the image. `trivy image --format cyclonedx` or `syft` produce one; BuildKit can attach one at build time (`docker buildx build --sbom=true`).
- **Signatures and provenance**: `cosign` (Sigstore) signs images, including "keyless" signing with your CI's OIDC identity. `--provenance=true` in BuildKit records how and where the image was built (SLSA provenance).
- **Verify at admission**: a policy (Kyverno `verifyImages`, Sigstore policy-controller) rejects pods whose images aren't signed by your CI. A signature is only useful if something checks it.

**Drill:** with Docker and trivy installed, run `docker buildx imagetools inspect python:3.12-slim` and copy the top-level `Digest`. Scan the tag: `trivy image --severity HIGH,CRITICAL --ignore-unfixed python:3.12-slim`, then a distroless image such as `gcr.io/distroless/static-debian12`, and compare the counts. Generate an SBOM with `trivy image --format cyclonedx --output /tmp/sbom.json python:3.12-slim` and count its `components` with `python3 -c 'import json; print(len(json.load(open("/tmp/sbom.json"))["components"]))'`. Finally, run `./check.sh` with trivy installed so it also runs `trivy config` on your `exercise/app.yaml`.

---

## Further reading
- [Kubernetes: Service accounts](https://kubernetes.io/docs/concepts/security/service-accounts/)
- [Kubernetes: Using RBAC authorization](https://kubernetes.io/docs/reference/access-authn-authz/rbac/) and [RBAC good practices](https://kubernetes.io/docs/concepts/security/rbac-good-practices/)
- [Kubernetes: Configure a security context](https://kubernetes.io/docs/tasks/configure-pod-container/security-context/)
- [Pod Security Standards](https://kubernetes.io/docs/concepts/security/pod-security-standards/) and [Pod Security Admission](https://kubernetes.io/docs/concepts/security/pod-security-admission/)
- [Kubernetes: Secrets](https://kubernetes.io/docs/concepts/configuration/secret/) and [good practices for Secrets](https://kubernetes.io/docs/concepts/security/secrets-good-practices/)
- [Encrypting confidential data at rest](https://kubernetes.io/docs/tasks/administer-cluster/encrypt-data/)
- [OWASP Secrets Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html)
- [Trivy documentation](https://trivy.dev/latest/) and [Sigstore documentation](https://docs.sigstore.dev/)

Back to [the lesson](README.md).
