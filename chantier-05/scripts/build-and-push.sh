#!/usr/bin/env bash
set -euo pipefail

# Builds Chantier 05 images (reusing untouched target/reservations-1.0.0.jar),
# pushes them to Minikube's local OCI registry via containerd (works reliably on
# Docker Desktop too), and writes verified immutable @sha256: manifest digests.
# Usage: ./chantier-05/scripts/build-and-push.sh [REGISTRY_HOST_PORT] [REGISTRY_PULL_HOST]

REGISTRY_HOST_PORT="${1:-127.0.0.1:39373}"
PULL_REGISTRY="${2:-localhost:5000}"
PULL_REPO="${PULL_REGISTRY}/code212/reservations"
OUT_FILE="chantier-05/digests.env"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "${ROOT_DIR}"

if [[ ! -f target/reservations-1.0.0.jar ]]; then
  echo "Building existing Maven project (Chantiers 01-03 untouched)..."
  mvn -B -DskipTests package
fi

echo "==> Compiling Chantier 05 wrapper (Java 17 bytecode, reusing reservations-1.0.0.jar)"
rm -rf chantier-05/app/build/classes
mkdir -p chantier-05/app/build/classes
javac --release 17 -cp target/reservations-1.0.0.jar -d chantier-05/app/build/classes \
  chantier-05/app/src/ma/uca/code212/canary/ProgressiveDeliveryApplication.java

build_push_digest() {
  local tag="$1"
  local version="$2"
  local variant="$3"
  local latency_ms="$4"
  local ref="${PULL_REPO}:${tag}"

  echo "==> Building ${ref} (version=${version}, variant=${variant}, artificialLatencyMs=${latency_ms})" >&2
  docker build --provenance=false \
    -f chantier-05/app/Dockerfile \
    --build-arg "APP_VERSION=${version}" \
    --build-arg "APP_VARIANT=${variant}" \
    --build-arg "ARTIFICIAL_LATENCY_MS=${latency_ms}" \
    -t "${ref}" \
    . >&2

  echo "==> Importing and pushing ${ref} to Minikube OCI registry" >&2
  docker save "${ref}" | docker exec -i minikube ctr -n k8s.io images import - >&2
  docker exec minikube ctr -n k8s.io images push --plain-http "${ref}" >&2

  local digest
  digest="$(curl -fsSI \
    -H "Accept: application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json, application/vnd.oci.image.manifest.v1+json" \
    "http://${REGISTRY_HOST_PORT}/v2/code212/reservations/manifests/${tag}" \
    | tr -d '\r' | awk 'tolower($1)=="docker-content-digest:"{print $2}')"
  if [[ -z "${digest}" ]]; then
    echo "ERROR: Could not retrieve OCI manifest digest for ${ref}" >&2
    exit 1
  fi
  echo "${digest}"
}

V2_DIGEST="$(build_push_digest v2 v2 healthy 0)"
V3_HEALTHY_DIGEST="$(build_push_digest v3-healthy v3 healthy 0)"
V3_DEGRADED_DIGEST="$(build_push_digest v3-degraded v3 degraded 1500)"

cat > "${OUT_FILE}" <<EOF
REGISTRY_PUSH_HOST=${REGISTRY_HOST_PORT}
REGISTRY_PULL=${PULL_REGISTRY}
IMAGE_REPO=${PULL_REPO}
V2_DIGEST=${V2_DIGEST}
V3_HEALTHY_DIGEST=${V3_HEALTHY_DIGEST}
V3_DEGRADED_DIGEST=${V3_DEGRADED_DIGEST}
EOF

echo "==> Real immutable OCI digests saved to ${OUT_FILE}:"
cat "${OUT_FILE}"
