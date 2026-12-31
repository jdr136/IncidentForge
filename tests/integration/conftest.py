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
        # Use kind's own kubeconfig; ~/.kube/config may be unreadable on macOS.
        import tempfile
        result = subprocess.run(
            ["kind", "get", "clusters"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0 or "incidentforge" not in result.stdout.split():
            return False
        kubeconfig = subprocess.run(
            ["kind", "get", "kubeconfig", "--name", "incidentforge"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as tmp:
            tmp.write(kubeconfig)
            tmp_path = tmp.name
        try:
            check = subprocess.run(
                ["kubectl", "--kubeconfig", tmp_path, "get", "nodes", "--no-headers"],
                capture_output=True,
                timeout=10,
            )
            return check.returncode == 0
        finally:
            Path(tmp_path).unlink(missing_ok=True)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def _kubeconfig_available() -> bool:
    obs = os.environ.get("KUBECONFIG_OBSERVER", "")
    ctrl = os.environ.get("KUBECONFIG_CONTROLLER", "")
    root = Path(__file__).resolve().parents[2]
    if not (obs and ctrl):
        return False
    obs_path = Path(os.path.expanduser(obs))
    ctrl_path = Path(os.path.expanduser(ctrl))
    if not obs_path.is_absolute():
        obs_path = root / obs_path
    if not ctrl_path.is_absolute():
        ctrl_path = root / ctrl_path
    return obs_path.exists() and ctrl_path.exists()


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
