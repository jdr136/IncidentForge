"""
FastAPI application-level dependencies.
Provides shared singletons (registry, gateway, provider) to route handlers
and the orchestrator background task.

Lazy-loaded on first use and cached for the process lifetime.
"""
from __future__ import annotations

import logging
import os
from functools import lru_cache
from pathlib import Path

from app.scenarios.registry import ScenarioRegistry

logger = logging.getLogger(__name__)

# Scenario root is relative to the project root (two levels up from services/api/)
_SCENARIOS_ROOT = Path(__file__).resolve().parents[4] / "scenarios"

# Single source of truth for providers and models: GET /providers advertises
# these, POST /runs validates against them, and adapters are built from them.
# Model IDs must be active on the provider's API — a retired model fails the
# run with a 404 only after the lab has been prepared and the fault injected.
PROVIDER_CATALOGUE: list[dict] = [
    {
        "provider_id": "openai",
        "display_name": "OpenAI",
        "env_key": "OPENAI_API_KEY",
        "model_env": "OPENAI_MODEL",
        "default_model": "gpt-4o",
        "extra_models": ["gpt-4o-mini"],
    },
    {
        "provider_id": "anthropic",
        "display_name": "Anthropic",
        "env_key": "ANTHROPIC_API_KEY",
        "model_env": "ANTHROPIC_MODEL",
        "default_model": "claude-sonnet-5-6",
        "extra_models": ["claude-haiku-5-5", "claude-opus-5-5"],
    },
]


@lru_cache(maxsize=1)
def get_scenario_registry() -> ScenarioRegistry:
    """Load and cache the scenario registry (called once at first request)."""
    registry = ScenarioRegistry.load(_SCENARIOS_ROOT)
    logger.info("Scenario registry loaded: %d scenario(s)", len(registry))
    return registry


def _catalogue_entry(provider_id: str) -> dict | None:
    return next((p for p in PROVIDER_CATALOGUE if p["provider_id"] == provider_id), None)


def provider_api_key(entry: dict) -> str | None:
    """Return the provider's API key, or None when it is unset or still a placeholder."""
    key = os.environ.get(entry["env_key"], "")
    return key if key and not key.startswith("your-") else None


def advertised_models(entry: dict) -> list[str]:
    """Models offered for a provider: the configured default first, then the extras."""
    configured = os.environ.get(entry["model_env"]) or entry["default_model"]
    return [configured] + [m for m in entry["extra_models"] if m != configured]


@lru_cache(maxsize=32)
def _build_provider_adapter(provider_id: str, model: str):
    """
    Build the adapter for one (provider, model) pair, cached for the process lifetime.
    Returns None when the provider is unknown, has no API key, or fails to construct.
    """
    entry = _catalogue_entry(provider_id)
    api_key = provider_api_key(entry) if entry else None
    if entry is None or api_key is None:
        return None
    try:
        if provider_id == "openai":
            from app.investigator.providers.openai_adapter import OpenAIProviderAdapter
            adapter = OpenAIProviderAdapter(model=model, api_key=api_key)
        elif provider_id == "anthropic":
            from app.investigator.providers.anthropic_adapter import AnthropicProviderAdapter
            adapter = AnthropicProviderAdapter(model=model, api_key=api_key)
        else:
            return None
    except Exception as exc:
        logger.warning("%s provider unavailable: %s", entry["display_name"], exc)
        return None
    logger.info("%s provider registered (model=%s)", entry["display_name"], model)
    return adapter


@lru_cache(maxsize=1)
def get_provider_registry() -> dict:
    """
    Return the configured LLM provider adapters keyed by provider_id, each bound
    to its default model. Runs resolve their adapter via get_provider_for_run().
    A provider is included only when its API key is set and non-placeholder.
    Never exposes API keys.
    """
    registry: dict = {}
    for entry in PROVIDER_CATALOGUE:
        adapter = _build_provider_adapter(entry["provider_id"], advertised_models(entry)[0])
        if adapter is not None:
            registry[entry["provider_id"]] = adapter

    if not registry:
        logger.warning(
            "No LLM providers configured. Set OPENAI_API_KEY or ANTHROPIC_API_KEY "
            "in .env to enable real AI investigations. Running in STUB mode."
        )
    return registry


def get_provider_for_run(provider_id: str, model: str | None = None):
    """
    Return the provider adapter for a run, bound to the model the run asked for.
    Falls back to the provider's default model when no model is given.
    Returns None if provider is not configured (triggers stub mode).
    """
    entry = _catalogue_entry(provider_id)
    if entry is None:
        return None
    return _build_provider_adapter(provider_id, model or advertised_models(entry)[0])


def supported_models_for_run(provider_id: str) -> list[str] | None:
    """
    Models a run may request from this provider. Returns None when the provider
    is not configured: the run then uses stub mode and the model is only a label.
    """
    entry = _catalogue_entry(provider_id)
    if entry is None or provider_api_key(entry) is None:
        return None
    return advertised_models(entry)


@lru_cache(maxsize=1)
def get_tool_gateway():
    """Return the KubernetesToolGateway singleton, or None if k8s unavailable."""
    try:
        from app.investigator.gateway import KubernetesToolGateway
        from app.labs.kubernetes.clients import get_observer_client
        client = get_observer_client()
        gw = KubernetesToolGateway(api_client=client)
        logger.info("KubernetesToolGateway initialised")
        return gw
    except Exception as exc:
        logger.warning("KubernetesToolGateway unavailable: %s", exc)
        return None


@lru_cache(maxsize=1)
def get_kubernetes_adapter():
    """Return the KubernetesAdapter singleton (scenario controller), or None."""
    try:
        from app.labs.kubernetes.adapter import KubernetesAdapter
        from app.labs.kubernetes.clients import get_controller_client
        client = get_controller_client()
        adapter = KubernetesAdapter(
            controller_client=client,
            scenarios_root=_SCENARIOS_ROOT,
        )
        logger.info("KubernetesAdapter initialised")
        return adapter
    except Exception as exc:
        logger.warning("KubernetesAdapter unavailable: %s", exc)
        return None


# Keep backward-compatible aliases used by runs.py
def get_provider_adapter():
    """Deprecated: use get_provider_for_run(provider_id) instead."""
    registry = get_provider_registry()
    return next(iter(registry.values())) if registry else None


@lru_cache(maxsize=1)
def get_aws_emulator_adapter():
    """Return the AWSEmulatorAdapter singleton, or None if safety checks fail."""
    try:
        from app.labs.aws_emulator.adapter import AWSEmulatorAdapter
        from app.labs.aws_emulator.client import get_s3_client
        client = get_s3_client()
        adapter = AWSEmulatorAdapter(client, _SCENARIOS_ROOT)
        logger.info("AWSEmulatorAdapter initialised")
        return adapter
    except Exception as exc:
        logger.warning("AWSEmulatorAdapter unavailable: %s", exc)
        return None


@lru_cache(maxsize=1)
def get_aws_tool_gateway():
    """Return the AWSToolGateway singleton, or None if safety checks fail."""
    try:
        from app.investigator.aws_gateway import AWSToolGateway
        from app.labs.aws_emulator.client import get_s3_client
        gateway = AWSToolGateway(s3_client=get_s3_client())
        logger.info("AWSToolGateway initialised")
        return gateway
    except Exception as exc:
        logger.warning("AWSToolGateway unavailable: %s", exc)
        return None


def get_adapters_for_scenario(scenario_id: str, scenario_version: int, registry):
    """Return (scenario_adapter, tool_gateway) for the scenario's environment."""
    meta = registry.get_public(scenario_id, scenario_version)
    if getattr(meta, "environment", "kubernetes") == "aws":
        return get_aws_emulator_adapter(), get_aws_tool_gateway()
    return get_kubernetes_adapter(), get_tool_gateway()
