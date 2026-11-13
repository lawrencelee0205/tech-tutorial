# 008 · Deep dive: Helm and config management

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/chart/` you can check with `./check.sh` and, with Helm installed, `helm template` / `helm lint`. A few drills use the kind cluster from lesson 005.

Contents:
1. [Code, config and secrets](#1-code-config-and-secrets)
2. [Chart anatomy](#2-chart-anatomy)
3. [Templates: Go templates and Sprig](#3-templates-go-templates-and-sprig)
4. [Values and override order](#4-values-and-override-order)
5. [Rolling out config changes](#5-rolling-out-config-changes)
6. [YAML types](#6-yaml-types)
7. [Secrets and Helm](#7-secrets-and-helm)
8. [Releases: upgrade, history, rollback](#8-releases-upgrade-history-rollback)

---

## 1. Code, config and secrets

### The test for "is this config?"
Twelve-factor's test: could you open-source the code right now without leaking anything? If not, something that varies per deploy, or a credential, is baked into the code. A second test: can you promote the **same image digest** from dev to staging to prod? If prod needs a rebuild, config is in the image.

### How a ConfigMap reaches a container

| Mechanism | Pod spec | Updates while running? | Good for |
|---|---|---|---|
| All keys as env vars | `envFrom: - configMapRef` | no, read at start | 12-factor apps, a handful of flags |
| One key as an env var | `env: - valueFrom.configMapKeyRef` | no | picking a single key, renaming it |
| Files in a volume | `volumes: - configMap` + `volumeMounts` | yes, eventually (the kubelet syncs, typically within a minute or so) | config files, apps that watch and reload |
| Volume with `subPath` | `volumeMounts[].subPath` | **never** | dropping one file into an existing dir |
| API watch | the app reads the ConfigMap itself | immediately | hot reload (needs RBAC, see lesson 011) |

Details worth knowing:
- If `env` and `envFrom` set the same name, `env` wins.
- `envFrom` takes an optional `prefix:` (for example `APP_`) added to every key.
- A missing ConfigMap or Secret stops the container from starting (`CreateContainerConfigError`) unless the reference has `optional: true`.
- A ConfigMap is limited to 1 MiB. Big files belong in the image or object storage.
- `immutable: true` (Kubernetes 1.21+) stops edits and lets the kubelet stop watching it. Pair it with a new name per version.

### Secrets are a different kind of config
Secrets differ in who may see them, how they're rotated, and how they're audited. Keep them out of `values.yaml` entirely (section 7). In the pod they look the same as config (`secretKeyRef`, or a `secret` volume), which is why the boundary has to be in your chart's design, not in the app.

**Drill:** decide where each of these belongs, then add the config ones to `exercise/chart/values.yaml` under `config:` (with quoted values) and the secret as a second `secretKeyRef` env var named `PAYMENTS_API_KEY`, reading the Secret named by a new value `payments.apiKeySecret` (key `api-key`): `HTTP_TIMEOUT_MS=3000`, `PAYMENTS_BASE_URL=https://payments.internal`, the payments API key. Run `./check.sh` (it flags anything that looks like an inline secret) and `helm template orders exercise/chart` to see both env sources.

---

## 2. Chart anatomy

```
chart/
  Chart.yaml            apiVersion v2, name, version (the chart), appVersion (the app)
  values.yaml           defaults
  values.schema.json    optional: JSON Schema for values, checked on lint/template/install/upgrade
  templates/
    _helpers.tpl        files starting with _ are not rendered as manifests: put `define`s here
    deployment.yaml
    configmap.yaml
    NOTES.txt           rendered and printed after install/upgrade
  charts/               dependencies (sub-charts), filled by `helm dependency update`
  .helmignore           files to leave out of the packaged chart
```

### Two versions in `Chart.yaml`
- `version` is the **chart's** version (strict semver). Bump it on every chart change, so a packaged chart is immutable per version.
- `appVersion` is the **app's** version. It's informational unless your templates use it. A common idiom is `{{ .Values.image.tag | default .Chart.AppVersion }}`, so the chart version and the image tag move together by default.

### Built-in objects

| Object | Example | Notes |
|---|---|---|
| `.Values` | `.Values.replicaCount` | merged values (section 4) |
| `.Release` | `.Release.Name`, `.Release.Namespace`, `.Release.Revision`, `.Release.IsUpgrade` | the install you're rendering |
| `.Chart` | `.Chart.Name`, `.Chart.Version`, `.Chart.AppVersion` | fields from `Chart.yaml` |
| `.Template` | `.Template.Name`, `.Template.BasePath` | used by the `checksum/config` trick |
| `.Capabilities` | `.Capabilities.KubeVersion`, `.Capabilities.APIVersions.Has "..."` | adapt to the target cluster |
| `.Files` | `.Files.Get "files/app.conf"` | non-template files in the chart |

### Helpers and labels
Charts usually define their naming and labels once:

```yaml
{{/* templates/_helpers.tpl */}}
{{- define "orders-api.labels" -}}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}
```

Keep the Deployment's `spec.selector` to a small, stable set (name and instance). The selector is immutable after creation, so putting `version` in it breaks every upgrade.

**Drill:** create `exercise/chart/templates/_helpers.tpl` with the `orders-api.labels` helper above and use it in both `metadata.labels` blocks: `{{- include "orders-api.labels" . | nindent 4 }}` (adjust the indent to where the block sits). Leave `selector.matchLabels` alone. Add a one-line `templates/NOTES.txt` that prints the release name and namespace. Run `helm lint exercise/chart` and `./check.sh`.

---

## 3. Templates: Go templates and Sprig

Helm templates are Go's `text/template` plus the Sprig function library and a few Helm extras (`include`, `tpl`, `required`, `toYaml`, `lookup`). Helm renders **text**, then parses the result as YAML. Most template bugs are whitespace or indentation bugs.

### Whitespace control
`{{-` trims all whitespace (including newlines) **before** the action; `-}}` trims after. A `range` that leaves blank lines, or glues two keys onto one line, is nearly always a misplaced dash.

```yaml
data:
  {{- range $key, $value := .Values.config }}
  {{ $key }}: {{ $value | quote }}
  {{- end }}
```

### Functions you'll use daily

| Function | Example | Note |
|---|---|---|
| `quote` | `{{ .Values.x | quote }}` | always a string; use for env values and ConfigMap data |
| `default` | `{{ .Values.tag | default .Chart.AppVersion }}` | treats `false`, `0`, `""` and empty lists as unset |
| `required` | `{{ required "image.tag is required" .Values.image.tag }}` | fails rendering if nil or empty |
| `toYaml` + `nindent` | `{{- toYaml .Values.resources | nindent 12 }}` | `nindent` adds a newline, then indents every line |
| `include` | `{{ include "orders-api.labels" . | nindent 4 }}` | like `template`, but returns a string you can pipe |
| `tpl` | `{{ tpl .Values.hostTemplate . }}` | renders a string from values as a template |
| `sha256sum` | `{{ ... | sha256sum }}` | the config-checksum trick |

The `default` gotcha bites booleans: `{{ .Values.enabled | default true }}` is **always** true, because `false` counts as empty. Use `{{ if hasKey .Values "enabled" }}` or put the default in `values.yaml`.

### Scope: `.` and `$`
`with` and `range` change what `.` means. Inside them, reach the top level with `$`:

```yaml
{{- with .Values.podAnnotations }}
annotations:
  {{- toYaml . | nindent 2 }}
  release: {{ $.Release.Name }}      # . is podAnnotations here; $ is the root
{{- end }}
```

### Debugging a render
- `helm template orders chart --debug` prints the rendered output even when YAML parsing fails, so you can see the broken indentation.
- `helm template orders chart -s templates/deployment.yaml` (`--show-only`) renders one file.
- `lookup` queries the live cluster. In `helm template` and client-side dry runs it returns an empty result, so templates must handle that case.

**Drill:** wrap the image tag in `required`: `image: "{{ .Values.image.repository }}:{{ required "image.tag is required" .Values.image.tag }}"`. Run `helm template orders exercise/chart --set image.tag=` and read the error; then render normally. Next, add an empty `podAnnotations: {}` to `values.yaml` and a `{{- with .Values.podAnnotations }}` block that merges them into the pod template's annotations next to `checksum/config` (keep the checksum line). Render with `--set podAnnotations.team=orders` and without. `./check.sh` must still pass.

---

## 4. Values and override order

### Order (later wins)
1. the chart's `values.yaml`
2. a parent chart's values for this sub-chart
3. each `-f file.yaml`, left to right
4. `--set`, `--set-string`, `--set-file`, `--set-json`, left to right

**Maps are deep-merged**, so `values-prod.yaml` lists only what differs. **Lists are replaced** as a whole: override one element of `tolerations` and you have to repeat all of them. Setting a key to `null` removes a default: `--set resources.limits=null`.

### `--set` syntax traps

| You want | Write |
|---|---|
| nested key | `--set image.tag=1.4.3` |
| a list | `--set args={--verbose,--port=8080}` |
| one list element | `--set ingress.hosts[0]=orders.example.com` |
| a comma or dot in a value or key | escape it: `--set 'nodeSelector.kubernetes\.io/os=linux'` |
| keep `true` or `123` as a string | `--set-string config.FEATURE_X=true` |
| a whole JSON value | `--set-json 'resources={"requests":{"cpu":"100m"}}'` |

Long `--set` chains are hard to review. Prefer a values file committed per environment; keep `--set` for the one thing CI computes, typically the image tag.

### What the release was rendered with
- `helm get values orders` shows the values *you supplied*; `--all` adds the merged defaults.
- `--reuse-values` on upgrade reuses the previous release's supplied values and merges your new flags on top. It's convenient, but you can lose track of what's set. Being explicit (`-f values-prod.yaml --set image.tag=...` every time) makes each deploy reproducible from git.

### Validate values with a schema
`values.schema.json` is checked on `lint`, `template`, `install` and `upgrade`:

```json
{
  "$schema": "https://json-schema.org/draft-07/schema#",
  "type": "object",
  "required": ["replicaCount", "image"],
  "properties": {
    "replicaCount": { "type": "integer", "minimum": 1 },
    "image": {
      "type": "object",
      "required": ["repository", "tag"],
      "properties": {
        "repository": { "type": "string" },
        "tag": { "type": "string", "minLength": 1 }
      }
    }
  }
}
```

The schema turns "`tag: 1.10` deployed the wrong version" into a render error.

**Drill:** add the schema above as `exercise/chart/values.schema.json`. Check that `helm template orders exercise/chart --set replicaCount=0` fails. Then write a file `/tmp/bad.yaml` containing `image:` / `  tag: 1.10` and run `helm template orders exercise/chart -f /tmp/bad.yaml`: it must fail on the type. Finally run `helm template orders exercise/chart -f exercise/chart/values-prod.yaml --set resources.limits=null | grep -A6 resources:` and confirm the limits are gone. `./check.sh` must still pass.

---

## 5. Rolling out config changes

### Why nothing restarts
A Deployment rolls out only when its **pod template** changes. Updating a ConfigMap doesn't change the pod template, and env vars are read once at container start. The pods keep the old values until something restarts them, which might be days later during an unrelated node drain. Then half your fleet is on old config and half on new.

### Ways to roll on config change

| Approach | How | Trade-off |
|---|---|---|
| Checksum annotation | `checksum/config: {{ include (print $.Template.BasePath "/configmap.yaml") . | sha256sum }}` | built into the chart; only sees config rendered by this chart |
| Name per content | ConfigMap name includes a hash (Kustomize's `configMapGenerator` does this) | old ConfigMaps stay around for rollback; need cleanup |
| Reloader controller | e.g. Stakater Reloader watches ConfigMaps and Secrets and restarts workloads that use them | catches Secrets synced from outside too; one more controller to run |
| Manual | `kubectl rollout restart deployment/orders` | adds a `restartedAt` annotation; easy to forget |
| App hot reload | watch a mounted file or the API | no restarts; the app must reload safely |

### Checksum details
- The hash covers the whole rendered `configmap.yaml`, labels included. A label change also restarts pods. That's usually fine.
- Out-of-band Secrets (created by External Secrets or sealed-secrets) aren't rendered by the chart, so their changes don't change the checksum. Use a controller or a version suffix in the Secret's name for those.
- A config change now goes through the Deployment's rollout strategy (`maxSurge`, `maxUnavailable`, readiness probes). A bad value fails readiness on the first new pod and the rollout stalls, instead of breaking every pod at once. That's a real safety feature, not just convenience.

**Drill:** run `helm template orders exercise/chart | grep checksum/config` and `helm template orders exercise/chart --set config.LOG_LEVEL=warn | grep checksum/config` and confirm the hashes differ. Then change only `replicaCount` with `--set replicaCount=4` and confirm the hash is the **same** (scaling shouldn't restart pods). On kind: `helm upgrade --install orders exercise/chart`, then upgrade again with `--set config.LOG_LEVEL=warn` and run `kubectl rollout history deployment/orders`: a new revision appears.

---

## 6. YAML types

Templates produce text, but values are parsed as YAML first, and YAML guesses types.

| You wrote | YAML reads | What breaks |
|---|---|---|
| `tag: 1.10` | float `1.1` | the wrong image tag |
| `tag: 1.4.2` | string `"1.4.2"` | nothing, but it's luck: quote anyway |
| `FEATURE_X: true` | bool | ConfigMap data and env `value` must be strings |
| `ZIP: 01234` | may be read as a number, losing the leading zero | quote IDs and codes |
| `enabled: yes` / `no` / `on` / `off` | YAML 1.1 parsers read these as booleans | quote them if you mean strings |
| `MAX_BYTES: 1048576` | a number, which Helm 3 holds as a float | `{{ .Values.x }}` may render `1.048576e+06` |

### Rules that avoid all of it
- **Quote every string-ish value in `values.yaml`**: tags, versions, IDs, flags destined for env vars.
- **Quote at the point of use** too: `{{ $value | quote }}` in ConfigMap data, `value: {{ .Values.x | quote }}` in env.
- For numbers that must stay integers in output (ports, replica counts), use `| int` in the template: `containerPort: {{ .Values.port | int }}`.
- Kubernetes itself is strict: an env var `value: 8080` (a number) is rejected by the API server. The error only shows up at apply time, so render and read before you ship.

**Drill:** add `MAX_BODY_BYTES: 1048576` (unquoted) to `config:` in `exercise/chart/values.yaml` and run `helm template orders exercise/chart -s templates/configmap.yaml`. Look at how the value renders. Quote it in `values.yaml` (`"1048576"`) and render again. Then change `image.tag` to an unquoted `1.10` and run `./check.sh`: `check.py` should reject it as not a string. Restore `"1.4.2"`.

---

## 7. Secrets and Helm

### Where a value in `values.yaml` ends up
1. **git**: forever, in history, in every clone, fork and CI cache.
2. **The release record**: Helm 3 stores each revision as a Secret named `sh.helm.release.v1.<release>.v<revision>` in the release's namespace. It holds the chart, the supplied values and the rendered manifest (gzipped and base64-encoded). Anyone who can read Secrets in that namespace can read every value you ever passed.
3. **CI logs**, if a `--set password=...` command line gets echoed.

### Patterns that keep secrets out

| Pattern | How it works | Notes |
|---|---|---|
| Reference by name (this lesson) | chart has `secretKeyRef` to a Secret it doesn't create | something else must create it before the pod starts |
| External Secrets Operator | an `ExternalSecret` object says "sync key X from Vault/AWS/GCP into Secret Y" | the chart can include the `ExternalSecret`; it holds no secret itself |
| Secrets Store CSI driver | mounts secrets from a manager as files | no Kubernetes Secret needed unless you enable syncing |
| sealed-secrets | encrypt with the cluster's public key, commit the `SealedSecret` | only that cluster's controller can decrypt it |
| SOPS (+ helm-secrets plugin) | values file encrypted per value with KMS/age keys | decrypted at deploy time on the deploying machine |

The common thread: what's in git or in the release record is either a **name** or **ciphertext**.

### Rotation
Referencing by name also makes rotation a non-chart change: update the secret in the manager, the operator syncs it, a restart (section 5) picks it up. No chart version bump, no values diff, no secret in a PR.

**Drill:** add `password: hunter2` under `database:` in `exercise/chart/values.yaml` and run `./check.sh`; read the failure, then remove it. On kind, install the chart (`helm upgrade --install orders exercise/chart`), then list the release records with `kubectl get secrets -l owner=helm` and decode the latest one: `kubectl get secret sh.helm.release.v1.orders.v1 -o jsonpath='{.data.release}' | base64 -d | base64 -d | gunzip | head -c 800`. Find your values in the JSON. That's what a password in values would look like to anyone with `get secrets`.

---

## 8. Releases: upgrade, history, rollback

### The release lifecycle
```bash
helm upgrade --install orders chart -f chart/values-prod.yaml --atomic --timeout 5m
helm status orders                  # current revision, notes
helm history orders                 # every revision: status, chart, app version, description
helm get manifest orders            # exactly what was applied
helm rollback orders 3              # re-apply revision 3 as a NEW revision
helm uninstall orders
```

- `upgrade --install` is idempotent: install if missing, upgrade otherwise. It's the only form you need in CI.
- `--wait` waits until Deployments are ready (default timeout 5 minutes). `--atomic` implies `--wait` and rolls back on failure (on a first install, it uninstalls). Helm 4 (late 2025) renamed some of these flags; check `helm upgrade --help` for your version.
- A rollback doesn't rewind history: rolling back to 3 from 5 creates revision 6, with 3's content.
- Helm keeps 10 revisions per release by default (`--history-max`). Old ones are deleted, and you can't roll back to those.

### Know what you're about to change
`helm template` shows what a chart renders, not what changes in the cluster. To see the cluster diff before an upgrade, either:
- `helm template ... | kubectl diff -f -` (server-side diff of rendered manifests), or
- the `helm-diff` plugin: `helm diff upgrade orders chart -f values-prod.yaml`.

Make one of these a required CI step for prod, in the same spirit as reading a `terraform plan`.

### Gotchas
- **Failed releases block upgrades.** A release stuck in `pending-upgrade` (for example, the deploy job was killed) makes the next upgrade refuse to start. `helm history` shows it; roll back to the last `deployed` revision.
- **Hand edits get overwritten.** A `kubectl edit` on a Helm-managed object is undone or conflicts on the next upgrade. Change values instead.
- **Immutable fields.** Changing a Deployment's `selector` or a Service's `clusterIP` fails the upgrade. Design selectors once.

**Drill:** on kind (create the Secret first, as in the README), run `helm upgrade --install orders exercise/chart --atomic --timeout 60s`. The image doesn't exist, so pods never become ready: watch Helm wait, time out, and clean up. Then install without `--atomic`, upgrade once with `--set config.LOG_LEVEL=warn`, and run `helm history orders`, `helm rollback orders 1` and `helm history orders` again. Confirm a third revision says it rolled back to 1, and that `helm get values orders` no longer shows `LOG_LEVEL`.

---

## Further reading
- [The Twelve-Factor App: Config](https://12factor.net/config)
- [Helm: Chart template guide](https://helm.sh/docs/chart_template_guide/)
- [Helm: Charts (structure, Chart.yaml, schema files)](https://helm.sh/docs/topics/charts/)
- [Helm: Chart best practices](https://helm.sh/docs/chart_best_practices/)
- [Kubernetes: ConfigMaps](https://kubernetes.io/docs/concepts/configuration/configmap/)
- [External Secrets Operator](https://external-secrets.io/latest/)

Back to [the lesson](README.md).
