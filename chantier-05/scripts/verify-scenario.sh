#!/usr/bin/env bash
set -euo pipefail

# Inspects Rollout, AnalysisRuns, candidate pods, Ingress, and Prometheus metrics.
NS="${1:-reservations-recette}"

echo "=== Rollout status ==="
kubectl-argo-rollouts -n "${NS}" get rollout reservations --no-color || kubectl -n "${NS}" get rollout reservations -o wide

echo ""
echo "=== AnalysisRuns ==="
kubectl -n "${NS}" get analysisrun -o wide

LATEST_AR="$(kubectl -n "${NS}" get analysisrun --sort-by=.metadata.creationTimestamp -o jsonpath='{.items[-1].metadata.name}' 2>/dev/null || true)"
if [[ -n "${LATEST_AR}" ]]; then
  echo ""
  echo "=== Latest AnalysisRun details (${LATEST_AR}) ==="
  kubectl -n "${NS}" get analysisrun "${LATEST_AR}" -o jsonpath='{range .status.metricResults[*]}{.name}: phase={.phase} measurements={.measurements}{"\n"}{end}'
fi

echo ""
echo "=== Pods and images ==="
kubectl -n "${NS}" get pods -o custom-columns='NAME:.metadata.name,READY:.status.containerStatuses[0].ready,HASH:.metadata.labels.rollouts-pod-template-hash,IMAGE:.spec.containers[0].image,STATUS:.status.phase'

echo ""
echo "=== Ingress resources ==="
kubectl -n "${NS}" get ingress -o wide

echo ""
echo "=== Services ==="
kubectl -n "${NS}" get svc -o custom-columns='NAME:.metadata.name,TYPE:.spec.type,CLUSTER-IP:.spec.clusterIP,SELECTOR:.spec.selector'
