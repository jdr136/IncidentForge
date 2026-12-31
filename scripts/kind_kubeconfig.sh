#!/usr/bin/env bash
# Generate kubeconfig files for the two IncidentForge ServiceAccounts.
# Called by `make kind-kubeconfig` after `make bootstrap`.

set -euo pipefail

CONTEXT="kind-incidentforge"
OUT_DIR="$HOME/.kube"
OBSERVER_OUT="$OUT_DIR/incidentforge-observer.yaml"
CONTROLLER_OUT="$OUT_DIR/incidentforge-controller.yaml"

mkdir -p "$OUT_DIR"

# Extract cluster connection details from the kind kubeconfig.
CLUSTER_SERVER=$(kubectl config view --context "$CONTEXT" -o jsonpath='{.clusters[?(@.name=="kind-incidentforge")].cluster.server}')
CA_DATA=$(kubectl config view --context "$CONTEXT" --raw -o jsonpath='{.clusters[?(@.name=="kind-incidentforge")].cluster.certificate-authority-data}')

make_kubeconfig() {
  local sa_name="$1"
  local token
  token=$(kubectl --context "$CONTEXT" create token "$sa_name" -n default --duration=24h)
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
