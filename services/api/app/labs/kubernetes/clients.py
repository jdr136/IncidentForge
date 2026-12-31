"""
Kubernetes client factory.

Provides two clients:
  observer   — read-only ServiceAccount (get/list/watch on pods, deployments, services, events, pod/log)
  controller — trusted ServiceAccount (create/patch/delete of scenario-owned resources)

Credentials NEVER cross between clients. The observer client is used by the
ToolGateway; the controller client is used by the ScenarioAdapter only.
"""
from __future__ import annotations

import os
from pathlib import Path

from kubernetes import config
from kubernetes.client import ApiClient

# clients.py lives at services/api/app/labs/kubernetes/clients.py
# parents[5] = project root
_PROJECT_ROOT = Path(__file__).resolve().parents[5]


def _resolve_path(raw_path: str) -> str:
    """Expand ~ and resolve relative paths against the project root."""
    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = _PROJECT_ROOT / path
    return str(path.resolve())


def _load_kubeconfig(env_var: str, context: str) -> ApiClient:
    raw = os.environ.get(env_var)
    if raw:
        path = _resolve_path(raw)
        if Path(path).exists():
            config.load_kube_config(config_file=path)
            return ApiClient()
        raise FileNotFoundError(f"{env_var} points to a missing file: {path}")
    # Fall back: try in-cluster, then default kubeconfig.
    try:
        config.load_incluster_config()
        return ApiClient()
    except config.ConfigException:
        pass
    try:
        config.load_kube_config(context=context)
    except config.ConfigException:
        # kind create cluster already sets the current context.
        config.load_kube_config()
    return ApiClient()


def get_observer_client() -> ApiClient:
    return _load_kubeconfig("KUBECONFIG_OBSERVER", "incidentforge-observer")


def get_controller_client() -> ApiClient:
    return _load_kubeconfig("KUBECONFIG_CONTROLLER", "incidentforge-controller")
