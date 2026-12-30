# Chantier 05 — Progressive Delivery and Rejection of Degraded Versions (`reservations-recette`)

This document describes the **live, real** progressive delivery setup implemented for Code 212 using **Argo Rollouts**, **NGINX Ingress**, **Prometheus** (`kube-prometheus-stack`), and **Kustomize**, compatible with **Argo CD**.

> **Zero modification to Chantiers 01, 02, and 03:** `src/`, `pom.xml`, `Dockerfile`, `.dockerignore`, `Jenkinsfile`, and `README.md` are untouched. Chantier 05 uses a thin instrumented Java 17 wrapper (`chantier-05/app/`) that reuses `target/reservations-1.0.0.jar` (`ServiceReservations` and `Reservation`) directly.

---

## 1. Verified Environment & Application Facts

| Item | Value |
| :--- | :--- |
| Application framework | Pure JDK `com.sun.net.httpserver.HttpServer` (not Spring Boot / no Actuator) |
| Existing health endpoint | `GET /health` → `200 OK`, body `ok\n` (never artificially delayed) |
| Existing business routes | `GET /materiels`, `GET /reservations` |
| Application port | `8080` (`SERVER_ADDRESS=0.0.0.0`) |
| Namespace | `reservations-recette` |
| Argo Rollouts | `v1.11.0` (`argo-rollouts` namespace + `kubectl-argo-rollouts` CLI) |
| NGINX Ingress | `v1.15.1` (`ingress-nginx` namespace, default `IngressClass: nginx`) |
| Prometheus | `kube-prometheus-stack-96.14.0` (`monitoring` namespace, Prometheus `v3.17.0`) |
| Prometheus service URL | `http://monitoring-kube-prometheus-prometheus.monitoring.svc.cluster.local:9090` |
| Required `ServiceMonitor` label | `release: monitoring` (matched by Prometheus `serviceMonitorSelector`) |
| Argo CD | Installed in `argocd` namespace (manifest: `argocd/recette-chantier-05-application.yaml`) |

---

## 2. Architecture

- **No competing `Deployment`:** The placeholder `Deployment/reservations` and old `Service/reservations` were removed from `reservations-recette` before deploying `Rollout/reservations`.
- **Services:**
  - `reservations-stable` (ClusterIP, port `8080`) — managed by Argo Rollouts (`rollouts-pod-template-hash` updated on promotion).
  - `reservations-canary` (ClusterIP, port `8080`) — managed by Argo Rollouts (`rollouts-pod-template-hash` points to candidate).
  - `reservations-metrics` (Headless ClusterIP, port `8080`) — selects all `app.kubernetes.io/name=reservations` pods so Prometheus scrapes each pod exactly once.
- **NGINX Ingress traffic splitting:**
  - `reservations-ingress` routes `Host: reservations.recette.local` to `reservations-stable`.
  - Argo Rollouts automatically creates and manages `reservations-reservations-ingress-canary` with `nginx.ingress.kubernetes.io/canary: "true"` and `nginx.ingress.kubernetes.io/canary-weight: "10"` (dropping to `"0"` on abort).
- **GitOps compatibility:** `argocd/recette-chantier-05-application.yaml` targets `k8s/chantier-05/overlays/recette` and configures `ignoreDifferences` for `/spec/selector/rollouts-pod-template-hash` on `reservations-stable` and `reservations-canary` so Argo CD `selfHeal` never fights Argo Rollouts.

### Layout

```text
chantier-05/
  app/
    src/ma/uca/code212/canary/ProgressiveDeliveryApplication.java
    Dockerfile
  scripts/
    build-and-push.sh     # Compiles wrapper, builds/pushes V2, V3-healthy, V3-degraded, records real digests
    run-traffic.sh        # Sends controlled HTTP traffic through NGINX Ingress and prints split/latency stats
    verify-scenario.sh    # Displays Rollout, AnalysisRuns, pods, Ingress, and Services
k8s/chantier-05/
  base/
    kustomization.yaml
    rollout.yaml
    services.yaml
    ingress.yaml
    servicemonitor.yaml
    analysistemplate.yaml
  overlays/recette/
    kustomization.yaml
    namespace.yaml
argocd/
  recette-chantier-05-application.yaml
docs/
  chantier-05-progressive-delivery.md
```

---

## 3. Instrumentation & Real Immutable Image Digests

### Metrics exposed on `GET /metrics` (pure JDK 17, Prometheus text format `0.0.4`)

- `code212_app_info{app="reservations",version="<v>",variant="<healthy|degraded>"}` (gauge `1`)
- `code212_http_requests_total{app="reservations",version="<v>",variant="<...>",method="<m>",route="<r>",status="<s>"}` (counter)
- `code212_http_request_duration_seconds_bucket{...,le="<...>"}` / `_sum` / `_count` (histogram in seconds; buckets `0.005` through `5.0`, plus `+Inf`)

Every HTTP response also carries:
- `X-App-Version`: `v2` or `v3`
- `X-App-Variant`: `healthy` or `degraded`
- `GET /version`: JSON with `service`, `version`, `variant`, and `artificialLatencyMs`

### Controlled demonstration variant

- `v2` (`healthy`): `ARTIFICIAL_LATENCY_MS=0`
- `v3-healthy` (`healthy`): `ARTIFICIAL_LATENCY_MS=0`
- `v3-degraded` (`degraded`): `ARTIFICIAL_LATENCY_MS=1500` on `/materiels`, `/reservations`, and `/demo-latency`
- `/health` and `/metrics` are **never** artificially delayed so probes stay green and Prometheus scrapes remain fast.

### Real OCI Manifest Digests (pushed to Minikube registry `localhost:5000`)

| Variant | Immutable Image Reference |
| :--- | :--- |
| `v2` (stable baseline) | `localhost:5000/code212/reservations@sha256:88c73515f9749f8aa64dcdb4668c9a20c3190e30e0dd2b35d66a3267cacad64b` |
| `v3-healthy` (Scenario A) | `localhost:5000/code212/reservations@sha256:82b4c761829aa346a5105db430e2c1c94f13c9a281dd50f4d7491e4d39994e80` |
| `v3-degraded` (Scenario B) | `localhost:5000/code212/reservations@sha256:ac5d385f311d8371fb12ca676df716c3406a3d1a9465fc576b1c732b44656470` |

---

## 4. Rollout & AnalysisTemplate Settings

- **Canary traffic weight:** `10%` (`setWeight: 10`), then analysis, then `50%` → `10s` pause → `100%`.
- **Observation duration:** `2m` (`initialDelay: 2m`, `count: 1`).
- **Minimum candidate requests:** `20`.
- **Average latency threshold:** `500 ms` (`0.5 s`).
- **Candidate isolation:** `ServiceMonitor` enables `podTargetLabels: [rollouts-pod-template-hash]` and `Rollout` passes `pod-hash` via `podTemplateHashValue: Latest`. Both PromQL queries filter on `rollouts_pod_template_hash="{{args.pod-hash}}"` and business routes `route=~"/materiels|/reservations"` (excluding `/health` and `/metrics`).
- **Insufficient metrics handled separately:**
  - `candidate-min-requests`: `successCondition: len(result) > 0 && result[0] >= 20`, `failureCondition: "false"`, `inconclusiveLimit: 0`.
  - `candidate-avg-latency-seconds`: guarded by `and (... >= 20)`; empty vector matches neither `successCondition` nor `failureCondition` → `Inconclusive`.
  - Thus, fewer than 20 candidate requests produces **`Inconclusive`** (does **not** falsely pass and does **not** falsely report a latency failure).
- **Failure behavior:** When `candidate-avg-latency-seconds > 0.5`, `AnalysisRun` enters `Failed`, Argo Rollouts aborts the rollout (`Degraded`), sets canary weight back to `0%`, scales down the candidate ReplicaSet, and leaves **100% V2** accessible via `reservations-stable`.

---

## 5. Observed Live Experiment Results (Real Cluster Rollouts)

### Scenario A — Healthy V2 → Healthy V3 (`reservations-7b9ccfcdc8-2-1`)
- **Traffic sent:** `400` requests over `109.7s` (`errors=0`, all HTTP `200`).
  - Client observed: `v2:healthy` = `321` req (`avg 12.2 ms`), `v3:healthy` = `79` req (`avg 12.9 ms`; includes requests after stepping up from 10% to 50% upon passing analysis).
- **`AnalysisRun` measurements (candidate hash `7b9ccfcdc8` only):**
  - `candidate-min-requests`: `Successful` (`22.27` extrapolated over `2m` window, ≥ `20`).
  - `candidate-avg-latency-seconds`: `Successful` (`0.00109 s` ≈ `1.09 ms` ≤ `500 ms`).
- **Outcome:** `AnalysisRun` **`Successful`**, Rollout progressed `10% → 50% → 100%` (`Healthy` on `v3-healthy`).

### Scenario B — Healthy V2 → Degraded V3 (`reservations-6b67dfbc5-4-1`)
- **Traffic sent:** `450` requests over `109.8s` (`errors=0`, all HTTP `200`).
  - Client observed: `v2:healthy` = `411` req (`91.3%`, `avg 13.5 ms`, `p95 20.7 ms`), `v3:degraded` = `39` req (`8.7%`, `avg 1515.6 ms`, `p95 1528.3 ms`).
- **`AnalysisRun` measurements (candidate hash `6b67dfbc5` only):**
  - `candidate-min-requests`: `Successful` (`37.30` extrapolated over `2m` window, ≥ `20`).
  - `candidate-avg-latency-seconds`: `Failed` (`1.50222 s` ≈ `1502 ms` > `500 ms`).
- **Prometheus comparison by ReplicaSet hash:**
  - `74d5c4f75d` (`v2`, healthy): `411` req, avg `0.00096 s` (`~0.96 ms`).
  - `6b67dfbc5` (`v3`, degraded): `39` req, avg `1.50231 s` (`~1502 ms`).
- **Outcome:** `AnalysisRun` **`Failed`**, Rollout **`Degraded`** (`RolloutAborted`), canary Ingress weight reset to `"0"`, and `10/10` post-abort requests returned HTTP `200` from `X-App-Version: v2` in `4.8 ms – 19.3 ms`.

### Difference Between a Successful Candidate and a Rejected Candidate

| Aspect | Successful Candidate (Scenario A) | Rejected Candidate (Scenario B) |
| :--- | :--- | :--- |
| Candidate avg latency | `≤ 500 ms` (`~1.09 ms`) | `> 500 ms` (`~1502 ms`) |
| Sample size check | `≥ 20` requests on candidate hash | `≥ 20` requests on candidate hash |
| `AnalysisRun` status | `Successful` | `Failed` |
| Rollout progression | Advances `10% → 50% → 100%` | Aborts (`Degraded`), canary weight → `0%`, candidate scaled down |
| Version serving traffic | V3 becomes new stable (100%) | V2 stays stable and accessible (100%) |
| Insufficient data (< 20 req) | Neither — marked `Inconclusive`, progression stops without promoting or declaring latency failure. | |

---

## 6. Exact Commands to Reproduce & Test

### 1. Build & push images (optional if already pushed)
```sh
./chantier-05/scripts/build-and-push.sh 127.0.0.1:39373 localhost:5000
cat chantier-05/digests.env
```

### 2. Deploy the Chantier 05 stack (ensure no competing Deployment exists)
```sh
kubectl -n reservations-recette delete deployment/reservations service/reservations --ignore-not-found=true
kubectl apply -k k8s/chantier-05/overlays/recette
kubectl-argo-rollouts -n reservations-recette status reservations --watch --timeout 90s
```

### 3. Open port-forwards (separate terminals or backgrounded)
```sh
kubectl port-forward -n ingress-nginx svc/ingress-nginx-controller 18080:80
kubectl port-forward -n monitoring svc/monitoring-kube-prometheus-prometheus 19090:9090
```

### 4. Repeat Scenario A (Healthy V2 → Healthy V3)
```sh
source chantier-05/digests.env

# Ensure clean V2 stable baseline
kubectl-argo-rollouts -n reservations-recette set image reservations "reservations=${IMAGE_REPO}@${V2_DIGEST}"
sleep 8
kubectl-argo-rollouts -n reservations-recette promote reservations --full
kubectl-argo-rollouts -n reservations-recette status reservations --watch --timeout 60s

# Start Scenario A (healthy V3 candidate)
kubectl-argo-rollouts -n reservations-recette set image reservations "reservations=${IMAGE_REPO}@${V3_HEALTHY_DIGEST}"
sleep 15

# Generate enough traffic during the 2-minute window (10% weight => ~40 req to V3)
./chantier-05/scripts/run-traffic.sh http://127.0.0.1:18080 reservations.recette.local 400 110

# Inspect outcome
./chantier-05/scripts/verify-scenario.sh
```

### 5. Repeat Scenario B (Healthy V2 → Degraded V3)
```sh
source chantier-05/digests.env

# Reset baseline to V2 stable
kubectl-argo-rollouts -n reservations-recette set image reservations "reservations=${IMAGE_REPO}@${V2_DIGEST}"
sleep 8
kubectl-argo-rollouts -n reservations-recette promote reservations --full
kubectl-argo-rollouts -n reservations-recette status reservations --watch --timeout 60s

# Start Scenario B (degraded V3 candidate with 1500 ms artificial latency)
kubectl-argo-rollouts -n reservations-recette set image reservations "reservations=${IMAGE_REPO}@${V3_DEGRADED_DIGEST}"
sleep 15

# Generate traffic during the 2-minute window
./chantier-05/scripts/run-traffic.sh http://127.0.0.1:18080 reservations.recette.local 450 110

# Inspect failed AnalysisRun, aborted Rollout, and verify V2 remains accessible
./chantier-05/scripts/verify-scenario.sh
kubectl -n reservations-recette get ingress reservations-reservations-ingress-canary -o jsonpath='{.metadata.annotations}{"\n"}'
for i in $(seq 1 10); do
  curl -sI -H "Host: reservations.recette.local" http://127.0.0.1:18080/materiels \
    | tr -d '\r' | awk 'tolower($1)=="x-app-version:"{print $2}'
done
```

### 6. Inspect Prometheus metrics directly
```sh
# Scrape target health
curl -s http://127.0.0.1:19090/api/v1/targets \
  | jq -r '.data.activeTargets[] | select(.labels.namespace=="reservations-recette") | "\(.labels.job) health=\(.health) pod=\(.labels.pod)"'

# Request count by ReplicaSet hash and version
curl -sG http://127.0.0.1:19090/api/v1/query \
  --data-urlencode 'query=sum by (rollouts_pod_template_hash, version, variant) (code212_http_requests_total{namespace="reservations-recette",route=~"/materiels|/reservations"})' \
  | jq -c '.data.result[]'

# Average latency (seconds) by ReplicaSet hash and version over 2m
curl -sG http://127.0.0.1:19090/api/v1/query \
  --data-urlencode 'query=sum by (rollouts_pod_template_hash, version, variant) (increase(code212_http_request_duration_seconds_sum{namespace="reservations-recette",route=~"/materiels|/reservations"}[2m])) / sum by (rollouts_pod_template_hash, version, variant) (increase(code212_http_request_duration_seconds_count{namespace="reservations-recette",route=~"/materiels|/reservations"}[2m]))' \
  | jq -c '.data.result[]'
```

### 7. Apply via Argo CD (GitOps)
```sh
# Once feature/chantier-05-progressive-delivery is pushed/merged:
kubectl apply -f argocd/recette-chantier-05-application.yaml
```
