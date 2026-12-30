"""
Integration test fixtures — require a running kind cluster.

Tests in this directory are skipped when:
- the kind cluster 'incidentforge' is not reachable, OR
- KUBECONFIG_OBSERVER / KUBECONFIG_CONTROLLER are not set

Run after: make bootstrap
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

SCENARIOS_ROOT = Path(__file__).resolve().parents[2] / "scenarios"


def _kind_cluster_available() -> bool:
    """Return True only if the incidentforge kind cluster is reachable."""
    try:
        result = subprocess.run(
            ["kubectl", "--context", "kind-incidentforge", "get", "nodes", "--no-headers"],
            capture_output=True,
            timeout=10,
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def _kubeconfig_available() -> bool:
    obs = os.environ.get("KUBECONFIG_OBSERVER", "")
    ctrl = os.environ.get("KUBECONFIG_CONTROLLER", "")
    return bool(obs and ctrl and Path(obs).exists() and Path(ctrl).exists())


requires_cluster = pytest.mark.skipif(
    not (_kind_cluster_available() and _kubeconfig_available()),
    reason=(
        "Integration test requires a running kind cluster 'incidentforge' and "
        "KUBECONFIG_OBSERVER + KUBECONFIG_CONTROLLER env vars. Run: make bootstrap"
    ),
)


def make_context(scenario_id: str, run_id: str = "run_integration"):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from contracts.types import RunContext

    return RunContext.for_run(
        run_id=run_id,
        scenario_id=scenario_id,
        scenario_version=1,
        allowed_resources=["api"],
    )
