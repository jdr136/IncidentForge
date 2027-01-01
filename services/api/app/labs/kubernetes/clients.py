"""
Kubernetes client factory.

Each function returns a FRESH ApiClient. The Kubernetes client is explicitly
not safe to share across concurrent calls, so long-lived adapters call these
factories per operation instead of caching one client.
"""
from __future__ import annotations

import inspect
import os
from collections.abc import Callable
from pathlib import Path

from kubernetes import config
from kubernetes.client import ApiClient, AuthenticationV1Api, V1SelfSubjectReview
from kubernetes.config import kube_config

# clients.py lives at services/api/app/labs/kubernetes/clients.py
# parents[5] = project root
_PROJECT_ROOT = Path(__file__).resolve().parents[5]


def _resolve_path(raw_path: str) -> str:
    """Expand ~ and resolve relative paths against the project root."""
    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = _PROJECT_ROOT / path
    return str(path.resolve())


def _configuration_from_file(path: str) -> kube_config.Configuration:
    """Build a self-contained Configuration from a kubeconfig file."""
    cfg = kube_config.Configuration()
    loader = kube_config.KubeConfigLoader(
        kube_config.KubeConfigMerger(path)
        if hasattr(kube_config, "KubeConfigMerger")
        else path
    )
    loader.load_and_set(cfg)
    return cfg


def _load_kubeconfig(env_var: str, context: str) -> ApiClient:
    raw = os.environ.get(env_var)
    if raw:
        path = _resolve_path(raw)
        if Path(path).exists():
            config.load_kube_config(config_file=path)
            return ApiClient()
        raise FileNotFoundError(f"{env_var} points to a missing file: {path}")

    # Fall back: in-cluster first, then default kubeconfig.
    try:
        config.load_incluster_config()
        return ApiClient()
    except config.ConfigException:
        pass
    try:
        config.load_kube_config(context=context)
    except config.ConfigException:
        config.load_kube_config()
    return ApiClient()


def get_observer_client() -> ApiClient:
    return _load_kubeconfig("KUBECONFIG_OBSERVER", "incidentforge-observer")


def get_controller_client() -> ApiClient:
    return _load_kubeconfig("KUBECONFIG_CONTROLLER", "incidentforge-controller")


def check_client_credentials(api_client: ApiClient) -> None:
    """
    Make one authenticated call with this client. Raises if the cluster rejects
    its credentials.

    ServiceAccount tokens expire after 24h, and a client holding an expired
    token still constructs without error. Pass the client a component actually
    uses: a long-lived client keeps the token it was built with, so refreshing
    the kubeconfig on disk does not fix it until the API restarts.
    """
    AuthenticationV1Api(api_client).create_self_subject_review(
        body=V1SelfSubjectReview(), _request_timeout=5
    )


def as_client_factory(client_or_factory) -> Callable[[], ApiClient]:
    """
    Normalise a client or client factory into a callable returning a client.

    Production passes the get_*_client function so every operation gets a
    fresh ApiClient (the Kubernetes client is not safe to share across
    concurrent calls). Tests pass a mock object, which is returned unchanged.
    """
    if inspect.isfunction(client_or_factory) or inspect.ismethod(client_or_factory):
        return client_or_factory
    return lambda: client_or_factory
