#!/usr/bin/env bash
# AWS Emulator lifecycle management for IncidentForge.
# The emulator runs in a Docker container bound to 127.0.0.1:9297 only.

set -euo pipefail

PORT=9297
IMAGE_NAME="aws-emulator"
EMULATOR_DIR="$HOME/.aws/emulator"

cmd_build() {
  echo "Building AWS Emulator image..."
  docker build -t "$IMAGE_NAME" infra/aws-emulator/
}

cmd_up() {
  mkdir -p "$EMULATOR_DIR"
  echo "Starting AWS Emulator on 127.0.0.1:$PORT..."
  docker run --rm \
    --name incidentforge-aws-emulator \
    --memory=2g --memory-swap=2g \
    -p 127.0.0.1:$PORT:$PORT \
    -e HOME="$HOME" \
    -v "$EMULATOR_DIR:$EMULATOR_DIR" \
    "$IMAGE_NAME" -p $PORT
}

cmd_down() {
  docker stop incidentforge-aws-emulator 2>/dev/null || true
  echo "Emulator stopped."
}

cmd_smoke() {
  echo "Running AWS Emulator smoke tests..."
  python3 scripts/emulator_smoke.py
}

case "${1:-}" in
  build) cmd_build ;;
  up) cmd_up ;;
  down) cmd_down ;;
  smoke) cmd_smoke ;;
  *) echo "Usage: $0 {build|up|down|smoke}"; exit 1 ;;
esac