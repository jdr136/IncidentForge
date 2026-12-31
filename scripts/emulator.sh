#!/usr/bin/env bash
# AWS Emulator lifecycle management for IncidentForge.
# The emulator runs in a Docker container bound to 127.0.0.1:9297 only.

set -euo pipefail

PORT=9297
IMAGE_NAME="aws-emulator"
# macOS blocks ~/.aws in some sandboxes; use a writable project-local dir.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
EMULATOR_DIR="$PROJECT_ROOT/data/emulator"
CONFIG_DIR="$EMULATOR_DIR/.aws/emulator/$PORT"
SDK_DIR="$PROJECT_ROOT/data/emulator/sdk"

cmd_build() {
  echo "Building AWS Emulator image..."
  docker build -t "$IMAGE_NAME" "$PROJECT_ROOT/infra/aws-emulator/"
}

cmd_up() {
  mkdir -p "$EMULATOR_DIR" "$SDK_DIR"
  echo "Starting AWS Emulator on 127.0.0.1:$PORT..."
  docker run -d --rm \
    --name incidentforge-aws-emulator \
    --memory=2g --memory-swap=2g \
    -p 127.0.0.1:$PORT:$PORT \
    -e HOME=/home/emulator \
    -v "$EMULATOR_DIR:/home/emulator" \
    "$IMAGE_NAME" -p $PORT >/dev/null

  # Wait for the emulator to write its generated config and credentials.
  local i
  for i in $(seq 1 30); do
    if [ -f "$CONFIG_DIR/config" ]; then
      break
    fi
    sleep 1
  done

  write_sdk_profile
  echo "Emulator is running (container incidentforge-aws-emulator)."
  echo "SDK profile: $SDK_DIR"
}

write_sdk_profile() {
  if [ ! -f "$CONFIG_DIR/emulator_credentials" ]; then
    echo "WARNING: emulator credentials not found at $CONFIG_DIR"
    return 1
  fi
  mkdir -p "$SDK_DIR"
  cat > "$SDK_DIR/config" <<CFG
[profile emulator]
region = us-east-1
endpoint_url = https://127.0.0.1:$PORT
ca_bundle = $CONFIG_DIR/ca.pem
s3 =
  signature_version = s3v4
CFG
  # emulator_credentials is already standard AWS format.
  {
    echo "[emulator]"
    grep -E '^aws_(access_key_id|secret_access_key)' "$CONFIG_DIR/emulator_credentials"
  } > "$SDK_DIR/credentials"
  # The emulator config uses the s3v4 signature version.
  sed -i.bak '/^s3 =/d' "$SDK_DIR/config" 2>/dev/null || true
  printf '\ns3 =\n  signature_version = s3v4\n' >> "$SDK_DIR/config"
}

cmd_down() {
  docker stop incidentforge-aws-emulator 2>/dev/null || true
  echo "Emulator stopped."
}

cmd_smoke() {
  echo "Running AWS Emulator smoke tests..."
  python3 "$PROJECT_ROOT/scripts/emulator_smoke.py"
}

case "${1:-}" in
  build) cmd_build ;;
  up) cmd_up ;;
  down) cmd_down ;;
  smoke) cmd_smoke ;;
  *) echo "Usage: $0 {build|up|down|smoke}"; exit 1 ;;
esac
