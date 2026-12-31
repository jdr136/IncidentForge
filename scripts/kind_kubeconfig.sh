#!/usr/bin/env bash
# Generate kubeconfig files for the two IncidentForge ServiceAccounts.
# Called by `make kind-kubeconfig` after `make bootstrap`.
#
# Writes into the project's data/ directory (writable), using
# `kind get kubeconfig` output — avoids macOS ~/.kube sandbox restrictions.

set -euo pipefail

CLUSTER_NAME="incidentforge"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
OUT_DIR="$PROJECT_ROOT/data/kubeconfigs"
OBSERVER_OUT="$OUT_DIR/observer.yaml"
CONTROLLER_OUT="$OUT_DIR/controller.yaml"

mkdir -p "$OUT_DIR"

# Capture kind's own kubeconfig (does not touch ~/.kube/config).
KIND_KUBECONFIG=$(kind get kubeconfig --name "$CLUSTER_NAME")
TMP_CONFIG="$(mktemp)"
trap 'rm -f "$TMP_CONFIG"' EXIT
printf '%s\n' "$KIND_KUBECONFIG" > "$TMP_CONFIG"

CLUSTER_SERVER=$(printf '%s\n' "$KIND_KUBECONFIG" | awk '/server:/{print $2; exit}')
CA_DATA=$(printf '%s\n' "$KIND_KUBECONFIG" | awk '/certificate-authority-data:/{print $2; exit}')

if [ -z "$CLUSTER_SERVER" ] || [ -z "$CA_DATA" ]; then
  echo "ERROR: could not extract cluster details from 'kind get kubeconfig'"
  exit 1
fi

make_kubeconfig() {
  local sa_name="$1"
  local token
  token=$(kubectl --kubeconfig "$TMP_CONFIG" create token "$sa_name" -n default --duration=24h)
  cat <<YAML
apiVersion: v1
kind: Config
clusters:
  - name: kind-incidentforge
    cluster:
      server: $CLUSTER_SERVER
      certificate-authority-data: $CA_DATA
contexts:
  - name: kind-incidentforge
    context:
      cluster: kind-incidentforge
      user: $sa_name
current-context: kind-incidentforge
users:
  - name: $sa_name
    user:
      token: $token
YAML
}

make_kubeconfig "incidentforge-observer" > "$OBSERVER_OUT"
make_kubeconfig "incidentforge-controller" > "$CONTROLLER_OUT"

echo "Wrote:"
echo "  $OBSERVER_OUT"
echo "  $CONTROLLER_OUT"
