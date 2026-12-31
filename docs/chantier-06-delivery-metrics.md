# Chantier 06 — Delivery Lead Time and Deployment Frequency

This document covers the canonical delivery-event schema, CSV validator, read-only exporters, DORA metric calculations, local Maven build benchmarks, unit tests, and honest data-availability limitations for `reservations-code212`.

> **Strict isolation:** Chantiers 01–05 (`src/`, `pom.xml`, `Dockerfile`, `.dockerignore`, `Jenkinsfile`, `README.md`, `k8s/`, `argocd/`, `chantier-05/`) and Jenkins configurations are **untouched**. All Chantier 06 core scripts use only the **Python 3 standard library** and have **no dependency on Kubernetes**.

---

## 1. Layout

```text
chantier-06/
  schemas/
    delivery-events.schema.json
  scripts/
    delivery_events.py         # Core parser, UTC normalizer, deduplicator, metrics engine
    validate_csv.py            # External CSV validator & lead-time calculator
    export_events.py           # Read-only Git, Jenkins API JSON, and K8s snapshot importers
    calculate_metrics.py       # Commit-to-READY lead time & explicit-period frequency
    benchmark_maven.py         # Reproducible local Maven build timing harness
    compare_runs.py            # Parity-checked before/after benchmark comparator
  data/
    actual/                    # Genuine read-only Git, Maven, and live K8s exports
    fixtures/                  # Clearly labeled synthetic software-test fixture ONLY
  reports/                     # Generated JSON validation, metrics, and benchmark reports
  tests/
    test_delivery_metrics.py   # 12 unittest cases (zero external dependencies)
docs/
  chantier-06-delivery-metrics.md
```

---

## 2. Canonical Event Schema & Integration

Schema: [delivery-events.schema.json](file:///home/tourist/Desktop/reservations-code212/chantier-06/schemas/delivery-events.schema.json).

Required fields (canonical wide CSV):

| Field | Type / Format | Integration Mapping |
| :--- | :--- | :--- |
| `projectId` | non-empty string | Chantier 02 `Submission.project` / Chantier 03 `provenance.json:project` |
| `revision` | non-empty string | Chantier 02 `Submission.revision` (unique per `(projectId, revision)`) |
| `commitSha` | 40 or 64 lowercase hex (nullable *only* for unlinked runtime exports) | Chantier 02 `Submission.commitSha` / Chantier 03 `provenance.json:commit` |
| `commitTimestamp` | ISO 8601 UTC (`YYYY-MM-DDTHH:MM:SSZ`) | `git log --format=%cI` converted to UTC |
| `buildNumber` | positive integer (nullable if unlinked) | Chantier 02 `Submission.buildNumber` / Jenkins `BUILD_NUMBER` |
| `buildTimestamp` | ISO 8601 UTC | Jenkins API `timestamp + duration` |
| `deploymentTimestamp` | ISO 8601 UTC | Rollout / Deployment start event |
| `readyTimestamp` | ISO 8601 UTC | Verified `READY` / `SwitchService` / `RolloutCompleted` event |
| `deploymentStatus` | `VERIFYING`, `TO_FIX`, `VERIFIED`, `BUILD_FAILED`, `DEPLOYING`, `READY`, `DEPLOY_FAILED`, `UNKNOWN` | Superset of Chantier 02 `SubmissionStatus` |

Optional provenance fields: `imageDigest` (`sha256:<64 hex>`), `dataSource` (`actual_git`, `actual_maven_local`, `actual_jenkins`, `actual_kubernetes`, `synthetic_fixture`), and `notes`.

### Timezone, Association, and Integrity Rules
- Naive timestamps without a timezone offset are **rejected**. Offset timestamps (e.g., `+01:00`, `-05:00`) are converted to **UTC**.
- Wide canonical CSVs and event-stream CSVs (`projectId,revision,commitSha,eventType,eventTimestamp,...`) are both auto-detected and joined on `(projectId, revision)`.
- Conflicting `commitSha` values for the same `(projectId, revision)` are rejected (matching `JdbcSubmissionRepository.rejectsBuildResultForAnotherCommit`).
- Exact duplicate rows/events are deduplicated idempotently; conflicting duplicates raise validation errors.
- Chronological inversions (`build < commit`, `deploy < build`, `ready < deploy`, `ready < commit`) are rejected.

### Future Integration Path (Without Modifying Chantiers 01–03)
- **PostgreSQL (Chantier 02):** Add a future Flyway `V2__create_delivery_events.sql` table (keeping `V1__create_submissions.sql` immutable) storing `commit_timestamp`, `build_timestamp`, `deployment_timestamp`, and `ready_timestamp` as `TIMESTAMPTZ`.
- **Jenkins (Chantier 03):** Feed `/job/<name>/<buildNumber>/api/json` into `export_events.py jenkins-json` alongside `target/provenance.json`.
- **Kubernetes / Argo Rollouts (Chantier 05):** Annotate Rollout/ReplicaSet templates with `code212.uca.ma/commit-sha` (or `org.opencontainers.image.revision`) and `code212.uca.ma/build-number` so `export_events.py k8s-snapshot` automatically populates verified commit/build links.

---

## 3. Verified Real Delivery Metrics (`actual_kubernetes`)

Raw snapshot: [k8s_reservations_recette_raw.json](file:///home/tourist/Desktop/reservations-code212/chantier-06/data/actual/k8s_reservations_recette_raw.json) (namespace `reservations-recette`, client `v1.34`, server `v1.37`). Argo CD had **no** `Application` resources (`argocd_applications_raw.json`: `items: []`).

Normalized CSV: [k8s_recette_events.csv](file:///home/tourist/Desktop/reservations-code212/chantier-06/data/actual/k8s_recette_events.csv).
Metrics report: [k8s_recette_metrics_24h.json](file:///home/tourist/Desktop/reservations-code212/chantier-06/reports/k8s_recette_metrics_24h.json).

| Revision | Image Digest | Deploy Start (UTC) | READY (UTC) | Status | Commit / Build Link |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `deploy-placeholder-576f476946` | *(none)* | `2026-12-30T22:58:18Z` | *(none)* | `DEPLOY_FAILED` | Blank (unlinked) |
| `rollout-rev-1-74d5c4f75d` | `sha256:88c73515...cad64b` | `2026-12-30T23:10:37Z` | `2026-12-30T23:10:43Z` | `READY` | Blank (unlinked) |
| `rollout-rev-2-7b9ccfcdc8` | `sha256:82b4c761...94e80` | `2026-12-30T23:12:01Z` | *(none)* | `VERIFIED` *(analysis passed at 50%; no `RolloutCompleted` event preserved before reset)* | Blank (unlinked) |
| `rollout-rev-3-74d5c4f75d` | `sha256:88c73515...cad64b` | `2026-12-30T23:15:09Z` | `2026-12-30T23:15:11Z` | `READY` *(reset to v2; currently `1/1 Ready`)* | Blank (unlinked) |
| `rollout-rev-4-6b67dfbc5` | `sha256:ac5d385f...6470` | `2026-12-30T23:15:11Z` | *(none)* | `DEPLOY_FAILED` *(aborted: avg latency `1.502 s` > `0.5 s`)* | Blank (unlinked) |

- **Commit-to-READY Lead Time (DORA):** **Not computable (`count = 0`)** because none of the live Kubernetes objects carry verified `commitSha` or `buildNumber` annotations, and Jenkins is not installed locally. Zero links were fabricated.
- **Deployment Frequency (explicit window `2026-12-30T00:00:00Z` → `2026-12-31T00:00:00Z`, 24h):**
  - Verifiable `READY` deployments: **2** (`rollout-rev-1-74d5c4f75d` and `rollout-rev-3-74d5c4f75d`, both digest `sha256:88c73515...`).
  - Excluded: `deploy-placeholder-576f476946` (`DEPLOY_FAILED`), `rollout-rev-2-7b9ccfcdc8` (`VERIFIED`, no preserved `RolloutCompleted`), `rollout-rev-4-6b67dfbc5` (`DEPLOY_FAILED`).
  - Extrapolated rate: `2.0 deployments/day` (`14.0/week`) — **caveat:** reflects a single lab experiment session including a reset to `v2`, not a steady-state production cadence.

---

## 4. Local Git & Maven Evidence (NOT DORA Lead Time)

### Real Git & Pre-Benchmark Maven Metadata
- [git_commits_events.csv](file:///home/tourist/Desktop/reservations-code212/chantier-06/data/actual/git_commits_events.csv): 8 real commits from `cf52db0` (`2026-12-30T20:26:55Z`) to `9a6eb15` (`2026-12-30T23:23:53Z`).
- [maven_initial_build_metadata.json](file:///home/tourist/Desktop/reservations-code212/chantier-06/data/actual/maven_initial_build_metadata.json): read-only snapshot of pre-existing `target/` captured **before** benchmarks (`target/bom.json` at `2026-12-30T22:49:16Z`, 9 CycloneDX components, `target/reservations-1.0.0.jar`, 16/16 passing tests in `38.539 s` total suite time; `target/provenance.json` absent).

### Reproducible Local Maven Benchmarks (Before vs After)

Environment: `openjdk version "21.0.13.1" 2026-11-17`, `Apache Maven 3.8.7`, commit `9a6eb15e2dc53d1086beac9007b164bba8c5cb3a`, warm `~/.m2/repository`, Docker + Testcontainers PostgreSQL 16-alpine.

> **Metric scope warning:** These numbers measure **local Maven `clean verify` execution time only**. They are **NOT** DORA Lead Time for Changes and **NOT** Deployment Frequency.

#### A. Output-Equivalent Comparison (`maven_benchmark_comparison.json`)
Both variants executed all **16 tests**, generated `target/reservations-1.0.0.jar`, and generated `target/bom.json` (`outputsEquivalent: true`). 1 warm-up run (`21.960 s`) excluded; 3 interleaved pairs executed.

| Variant | Command & Cache State | Runs (`n`) | Min | Median | Mean | Max | Stdev |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Baseline | `mvn -B -U clean verify` (online, force metadata update) | 3 | `21.640 s` | `22.740 s` | `22.637 s` | `23.531 s` | `0.950 s` |
| Cached metadata | `mvn -B clean verify` (online, cached metadata) | 3 | `22.195 s` | `23.523 s` | `23.602 s` | `25.087 s` | `1.448 s` |

- **Mean delta:** `+0.965 s` (`+4.26%`).
- **Conclusion:** **`improvementSupportedByMeasurements = false`**. On this single-module project with a warm `~/.m2` cache, omitting `-U` did **not** produce a measurable speedup; Testcontainers PostgreSQL startup and JVM/Docker jitter dominate the ~22–25 s runtime.

#### B. Archived Finding: Why Offline Mode (`-o`) Was Rejected (`maven_benchmark_offline_sbom_skipped_comparison.json`)
An initial run compared `mvn -B -U clean verify` (mean `21.843 s`, `n=3`, `sbomGenerated=True`) against `mvn -B -o -T 1C clean verify` (mean `18.406 s`, `n=3`, `sbomGenerated=False`). Maven logged:

```text
[WARNING] Goal makeBom requires online mode for execution but Maven is currently offline, skipping
```

`compare_runs.py` automatically flagged **`outputsEquivalent: false`** and **`improvementSupportedByMeasurements: false`**. Saving `3.437 s` (`-15.74%`) by silently dropping CycloneDX SBOM generation (`target/bom.json`) breaks Chantier 03 provenance requirements and is therefore **not** an acceptable pipeline optimization.

---

## 5. Synthetic Unit-Test Fixture Validation

- **Fixture:** [synthetic_validation_example.csv](file:///home/tourist/Desktop/reservations-code212/chantier-06/data/fixtures/synthetic_validation_example.csv) (`dataSource=synthetic_fixture`).
- **Explicit notice:** This is a **synthetic software-test fixture only**. It is **NOT** the professor's original supplied CSV, and `exemple-reconstitue.csv` from the separate `CODE212_VERSION_CONTROL` repository was **NOT** used.
- **Validation results** ([synthetic_fixture_metrics.json](file:///home/tourist/Desktop/reservations-code212/chantier-06/reports/synthetic_fixture_metrics.json)):
  - `V2`: `2026-12-15T09:20:00+01:00` → `2026-12-15T09:33:00+01:00` normalized to `08:20:00Z` → `08:33:00Z` = **`780 s` (`13.0 min`)** *(calculated, never hardcoded)*.
  - `V1`: excluded (`build_not_passed:BUILD_FAILED`, `missing_readyTimestamp`).
  - `V3`: excluded (`deployment_failed`, `missing_readyTimestamp`).
  - Deployment frequency (`2026-12-15T00:00:00Z` → `2026-12-16T00:00:00Z`): `1` successful `READY` deployment (`1.0/day`).

---

## 6. Missing Data & Limitations

1. **Professor's original supplied CSV:** Not present in `reservations-code212`, `git log`, or `Kit_TP_Jenkins_Java.zip`. Once obtained, validate it directly with `validate_csv.py`.
2. **Jenkins build logs / API exports:** Jenkins is not installed or accessible locally; `target/provenance.json` is absent.
3. **Argo CD sync history:** No `Application` CR exists in namespace `argocd`.
4. **Traceability gap in live cluster:** Kubernetes Rollouts/ReplicaSets in `reservations-recette` carry immutable `@sha256:` image digests without `commitSha` or `buildNumber` annotations, preventing end-to-end commit-to-recette lead-time computation on live data.
5. **Benchmark sample size:** `n=3` pairs on one local workstation with warm `~/.m2` cache; insufficient to extrapolate to CI runners, cold caches, or multi-module projects.

---

## 7. Exact Commands to Reproduce & Test

```sh
# 1. Run all 12 unit tests (Python stdlib only, no Kubernetes required)
python3 -m unittest discover -s chantier-06/tests -v

# 2. Validate any external CSV (including the professor's original CSV once supplied)
python3 chantier-06/scripts/validate_csv.py /path/to/original-supplied.csv --strict

# 3. Validate the synthetic software-test fixture & compute metrics
python3 chantier-06/scripts/validate_csv.py chantier-06/data/fixtures/synthetic_validation_example.csv --strict \
  --output chantier-06/reports/synthetic_fixture_validation.json
python3 chantier-06/scripts/calculate_metrics.py chantier-06/data/fixtures/synthetic_validation_example.csv \
  --start 2026-12-15T00:00:00Z --end 2026-12-16T00:00:00Z \
  --output chantier-06/reports/synthetic_fixture_metrics.json

# 4. Re-export real local Git history and saved Kubernetes snapshot (read-only)
python3 chantier-06/scripts/export_events.py git --repo . --project-id reservations-code212 \
  --output chantier-06/data/actual/git_commits_events.csv
python3 chantier-06/scripts/export_events.py k8s-snapshot \
  --input chantier-06/data/actual/k8s_reservations_recette_raw.json \
  --project-id reservations-recette \
  --output chantier-06/data/actual/k8s_recette_events.csv

# 5. Compute deployment frequency from real Kubernetes snapshot
python3 chantier-06/scripts/calculate_metrics.py chantier-06/data/actual/k8s_recette_events.csv \
  --start 2026-12-30T00:00:00Z --end 2026-12-31T00:00:00Z \
  --output chantier-06/reports/k8s_recette_metrics_24h.json

# 6. Jenkins API JSON adapter (when a real Jenkins export is available)
python3 chantier-06/scripts/export_events.py jenkins-json \
  --input /path/to/jenkins-build-api.json \
  --project-id code212 --revision V2 \
  --output chantier-06/data/actual/jenkins_v2_event.csv

# 7. Re-run reproducible local Maven benchmarks and comparison report (requires Docker)
python3 chantier-06/scripts/benchmark_maven.py --repo . --pairs 3 \
  --output-csv chantier-06/data/actual/maven_benchmark_runs.csv \
  --output-meta chantier-06/data/actual/maven_benchmark_meta.json
python3 chantier-06/scripts/compare_runs.py chantier-06/data/actual/maven_benchmark_runs.csv \
  --meta chantier-06/data/actual/maven_benchmark_meta.json \
  --output chantier-06/reports/maven_benchmark_comparison.json
```
