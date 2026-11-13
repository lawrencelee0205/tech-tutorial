# 008 · Helm and config management

> Track: `infra` · Level: intermediate · Time: ~30 min

## Why it matters (2 min)
The same service runs in dev, staging and prod with different replica counts, log levels, hosts and sizes. Copy-pasting manifests per environment drifts within weeks, and hardcoded config means a rebuild for every change. Helm templates the differences away. Deciding *what* is config, what is a secret, and what must differ between environments is design work. Get it wrong and you leak a password into git or ship debug logging to prod.

## Core concepts (8–10 min)

**12-factor config.** Store config in the environment, not the code or the image: *one image*, promoted unchanged from dev to prod, configured by env vars. Config = everything that varies between deploys (hosts, flags, log levels, sizes).

| Kind | Where it lives | Example |
|---|---|---|
| Code | image | business logic |
| Config | ConfigMap → env vars | `LOG_LEVEL`, `DATABASE_HOST`, feature flags |
| Secrets | Secret (created out-of-band) → env vars / files | DB password, API keys |

**A Helm chart:**

```
chart/
  Chart.yaml          name, chart version, appVersion
  values.yaml         defaults (here: dev)
  values-prod.yaml    only what differs in prod
  templates/          Go templates rendered with .Values, .Release, .Chart
    deployment.yaml
    configmap.yaml
```

```yaml
replicas: {{ .Values.replicaCount }}
image: "{{ .Values.image.repository }}:{{ .Values.image.tag }}"
resources:
  {{- toYaml .Values.resources | nindent 12 }}     # copy a whole map, re-indented
```

**Override order** (later wins): `values.yaml` → `-f values-prod.yaml` → `--set key=value`. Maps are **deep-merged**, so `values-prod.yaml` only needs the keys that differ. Lists are replaced wholesale.

**Gotchas that bite in production:**
- **Config changes don't restart pods.** Env vars are read at start-up. The fix is a `checksum/config` annotation (a hash of the rendered ConfigMap) on the pod template: config changes → new hash → rolling restart.
- **YAML types.** `tag: 1.10` becomes the number `1.1`. Quote versions. ConfigMap data must be strings, so use `| quote`.
- **Secrets in values files end up in git.** Helm also stores rendered releases in the cluster. Reference a Secret by name and create it with sealed-secrets, External Secrets Operator or Vault (lesson 011).

**Commands:**

```bash
helm template orders chart -f chart/values-prod.yaml   # render locally: always read this diff
helm lint chart
helm upgrade --install orders chart -f chart/values-prod.yaml --atomic   # install or upgrade; roll back on failure
helm history orders / helm rollback orders 1
```

## Hands-on (10–15 min)
`exercise/chart/templates/deployment.yaml` is hardcoded: one replica, `:latest`, inline env vars, and a plaintext password. Refactor the chart:
1. fill `values.yaml` (dev defaults) and `values-prod.yaml` (only the prod differences),
2. render the ConfigMap from `.Values.config`,
3. make the Deployment fully values-driven: `envFrom` the ConfigMap, the password via `secretKeyRef`, and a `checksum/config` annotation.

```bash
cd tracks/infra/2-intermediate/008-helm-and-config-management
./check.sh                      # structural checks; + helm lint/template if helm is installed
```

With [Helm installed](https://helm.sh/docs/intro/install/):

```bash
helm template orders exercise/chart | less                        # dev
diff <(helm template orders exercise/chart) \
     <(helm template orders exercise/chart -f exercise/chart/values-prod.yaml)   # what prod changes
# On the kind cluster from lesson 005:
kubectl create secret generic orders-db --from-literal=password=devonly
helm upgrade --install orders exercise/chart && kubectl get deploy,cm
```

(The `ghcr.io/example/orders-api` image doesn't exist, so pods will sit in `ImagePullBackOff`. The point here is the rendered objects.)

Done = `PASS`.

## Check yourself
1. You change `LOG_LEVEL` in `values-prod.yaml` and run `helm upgrade`. The ConfigMap updates but the app still logs at debug. Why, and what's the fix?
2. Why not put the DB password in `values-prod.yaml` and keep that file in a private repo?
3. `values.yaml` has `image.tag: 1.10`. What gets deployed?

<details>
<summary>Answers</summary>

1. Env vars are read when the container starts, and the pod template didn't change, so no rollout happened. Add a `checksum/config` annotation computed from the ConfigMap, so a config change changes the pod template and triggers a rolling restart.
2. Private repos get cloned to laptops, CI caches and forks. Secrets in git live forever in history, and Helm also stores the rendered values in the cluster. Keep secrets in a secret manager, reference them by name, and rotate them without a chart change.
3. YAML reads `1.10` as the float `1.1`, so Helm deploys `orders-api:1.1`: the wrong version, or an `ImagePullBackOff`. Quote it: `tag: "1.10"`.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (code, config and secrets, chart anatomy, templates, values and override order, rolling config changes, YAML types, secrets in Helm, release lifecycle), each with a drill
- [The Twelve-Factor App: Config](https://12factor.net/config)
- [Helm: chart template guide](https://helm.sh/docs/chart_template_guide/)
- [Helm tips: automatically roll deployments](https://helm.sh/docs/howto/charts_tips_and_tricks/#automatically-roll-deployments)

## Next
→ [009 · Observability: metrics, logs, traces](../../3-advanced/009-observability-metrics-logs-traces/)
