#!/usr/bin/env bash
# Generate kubeconfig files for the two IncidentForge ServiceAccounts.
# Called by `make kind-kubeconfig` after `make bootstrap`.
#
# Uses `kind get kubeconfig` output (stdout) instead of reading ~/.kube/config,
# which avoids macOS file-permission issues and works in CI.

set -euo pipefail

CLUSTER_NAME="incidentforge"
OUT_DIR="$HOME/.kube"
OBSERVER_OUT="$OUT_DIR/incidentforge-observer.yaml"
CONTROLLER_OUT="$OUT_DIR/incidentforge-controller.yaml"

mkdir -p "$OUT_DIR"

# Capture kind's own kubeconfig (does not touch ~/.kube/config).
KIND_KUBECONFIG=$(kind get kubeconfig --name "$CLUSTER_NAME")

# Extract cluster connection details from kind's output.
CLUSTER_SERVER=$(printf '%s\n' "$KIND_KUBECONFIG" | awk '/server:/{print $2; exit}')
CA_DATA=$(printf '%s\n' "$KIND_KUBECONFIG" | awk '/certificate-authority-data:/{print $2; exit}')

if [ -z "$CLUSTER_SERVER" ] || [ -z "$CA_DATA" ]; then
  echo "ERROR: could not extract cluster details from 'kind get kubeconfig'"
  exit 1
fi

# Service-account tokens require the kubectl context kind wrote by default.
# Write kind's kubeconfig to a temp file and pass --kubeconfig to kubectl.
TMP_CONFIG="$(mktemp)"
trap 'rm -f "$TMP_CONFIG"' EXIT
printf '%s\n' "$KIND_KUBECONFIG" > "$TMP_CONFIG"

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
echo ""
echo "Add these to your .env:"
echo "  KUBECONFIG_OBSERVER=$OBSERVER_OUT"
echo "  KUBECONFIG_CONTROLLER=$CONTROLLER_OUT"
