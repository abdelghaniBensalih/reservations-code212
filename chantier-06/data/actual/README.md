# Genuine Local & Live Exports — Chantier 06

Every file in this directory was exported read-only from real sources without fabricating `commitSha`, `buildNumber`, Jenkins build results, or deployment timestamps.

| File | Source | Data Classification | Notes |
| :--- | :--- | :--- | :--- |
| `git_commits.tsv` | `git log --all` in `reservations-code212` | `actual_git` | 8 real commits (`cf52db0` → `9a6eb15`). |
| `git_reflog.txt` | `git reflog` in `reservations-code212` | `actual_git` | Local branch/checkout history showing `1a1a337` checked out before `target/` was built. |
| `git_commits_events.csv` | `export_events.py git` | `actual_git` | Canonical schema export; Jenkins/deployment/READY columns intentionally blank. |
| `maven_initial_build_metadata.json` | Pre-existing `target/` directory | `actual_maven_local` | Captured read-only **before** Chantier 06 benchmarks (`target/bom.json`, `target/reservations-1.0.0.jar`, Surefire/Failsafe XMLs, Pact JSON). `target/provenance.json` is absent. |
| `k8s_reservations_recette_raw.json` | `kubectl -n reservations-recette get rollout,replicaset,analysisrun,pod,service,ingress,events -o json` | `actual_kubernetes` | Unmodified raw snapshot from live Minikube cluster. |
| `argocd_applications_raw.json` | `kubectl -n argocd get applications -o json` | `actual_kubernetes` | Empty list (`items: []`); no Argo CD sync history exists. |
| `kubectl_version.json` | `kubectl version -o json` | `actual_kubernetes` | Client `v1.34`, server `v1.37`. |
| `k8s_recette_events.csv` | `export_events.py k8s-snapshot` | `actual_kubernetes` | Preserves original UTC timestamps and `@sha256:` image digests. `commitSha` and `buildNumber` are intentionally empty because Kubernetes resources carry no verified Git/Jenkins annotations. |
| `maven_benchmark_runs.csv` | `benchmark_maven.py` | `actual_maven_local` | Output-equivalent local Maven build timings (`mvn -B -U clean verify` vs `mvn -B clean verify`; all 16 tests + JAR + SBOM generated). **NOT** DORA Lead Time for Changes. |
| `maven_benchmark_meta.json` | `benchmark_maven.py` | `actual_maven_local` | Java/Maven versions, commands, cache states, and scope warning. |
| `maven_benchmark_runs_offline_sbom_skipped.csv` | `benchmark_maven.py` (earlier run) | `actual_maven_local` | Archived evidence showing `mvn -B -o -T 1C clean verify` skipped CycloneDX `makeBom` (`sbomGenerated=False`), failing output parity. |
| `maven_benchmark_meta_offline_sbom_skipped.json` | `benchmark_maven.py` (earlier run) | `actual_maven_local` | Metadata for the archived offline SBOM-skipped run. |

## Missing Original Sources
- **Professor's original supplied CSV dataset:** Not present in `reservations-code212` or `Kit_TP_Jenkins_Java.zip`.
- **Jenkins build logs / API exports:** Jenkins is not installed or accessible in this environment.
- **Argo CD sync history:** No `Application` CR exists in namespace `argocd`.
- **Verified commit/build annotations on Kubernetes workloads:** Not present on Rollout/ReplicaSet objects in `reservations-recette`.
