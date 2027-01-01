"""
Regression tests for per-run model routing.

The model requested for a run must be the model the provider SDK is called
with. Adapters used to be built once per provider from the environment, so the
requested model only changed the label stored on the run record.

All provider API calls are mocked — no network requests.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services" / "api"))

from app.api import dependencies as deps
from app.api.routes.providers import list_providers

from contracts.types import IncidentSummary, RunContext

_PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Models the provider APIs no longer serve: requests for these return 404.
_RETIRED_MODELS = {
    "anthropic": {
        "claude-3-5-sonnet-20241022",
        "claude-3-5-haiku-20241022",
        "claude-3-opus-20240229",
    },
    "openai": {"o1", "o1-mini"},
}

_UNKNOWN_DIAGNOSIS = {
    "root_cause_id": "UNKNOWN",
    "summary": ".",
    "confidence": 0.0,
    "evidence_ids": [],
}


# ── Helpers ──────────────────────────────────────────────────────────────────

def _incident() -> IncidentSummary:
    return IncidentSummary(
        scenario_id="k8s-readiness-path",
        title="API pods never become ready",
        objective="Diagnose why the API deployment is not ready",
        environment="kubernetes",
    )


def _context() -> RunContext:
    return RunContext.for_run(
        run_id="run_01TESTROUTE",
        scenario_id="k8s-readiness-path",
        scenario_version=1,
    )


def _anthropic_submit_response() -> MagicMock:
    block = MagicMock()
    block.type = "tool_use"
    block.id = "toolu_01"
    block.name = "submit_diagnosis"
    block.input = _UNKNOWN_DIAGNOSIS
    response = MagicMock()
    response.stop_reason = "tool_use"
    response.content = [block]
    return response


def _openai_submit_response() -> MagicMock:
    tool_call = MagicMock()
    tool_call.id = "call_1"
    tool_call.function.name = "submit_diagnosis"
    tool_call.function.arguments = json.dumps(_UNKNOWN_DIAGNOSIS)
    message = MagicMock()
    message.tool_calls = [tool_call]
    message.content = None
    message.model_dump.return_value = {"role": "assistant", "tool_calls": []}
    choice = MagicMock()
    choice.message = message
    response = MagicMock()
    response.choices = [choice]
    return response


# ── Adapter resolution ───────────────────────────────────────────────────────

@pytest.mark.parametrize(("provider_id", "model"), [
    ("openai", "gpt-4o-mini"),
    ("anthropic", "claude-haiku-5-5"),
])
def test_adapter_is_bound_to_requested_model(provider_env, provider_id, model):
    assert deps.get_provider_for_run(provider_id, model)._model == model


def test_each_model_gets_its_own_cached_adapter(provider_env):
    default = deps.get_provider_for_run("openai", "gpt-4o")
    mini = deps.get_provider_for_run("openai", "gpt-4o-mini")

    assert default is not mini
    assert (default._model, mini._model) == ("gpt-4o", "gpt-4o-mini")
    # Asking again reuses the adapter and must not have rebound its model.
    assert deps.get_provider_for_run("openai", "gpt-4o") is default
    assert default._model == "gpt-4o"


def test_no_model_falls_back_to_catalogue_default(provider_env):
    assert deps.get_provider_for_run("openai")._model == "gpt-4o"
    assert deps.get_provider_for_run("anthropic")._model == "claude-sonnet-5-6"


def test_env_model_overrides_catalogue_default(provider_env, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_MODEL", "claude-opus-5-5")

    assert deps.get_provider_for_run("anthropic")._model == "claude-opus-5-5"
    # An explicit per-run model still wins over the environment default.
    assert deps.get_provider_for_run("anthropic", "claude-haiku-5-5")._model == "claude-haiku-5-5"


def test_unknown_provider_returns_none(provider_env):
    assert deps.get_provider_for_run("test-provider", "test-model") is None
    assert deps.supported_models_for_run("test-provider") is None


@pytest.mark.parametrize("key", ["", "your-anthropic-key-here"])
def test_unset_or_placeholder_key_returns_none(provider_env, monkeypatch, key):
    monkeypatch.setenv("ANTHROPIC_API_KEY", key)

    assert deps.get_provider_for_run("anthropic", "claude-sonnet-5-6") is None
    assert deps.supported_models_for_run("anthropic") is None
    # The other provider is unaffected.
    assert set(deps.get_provider_registry()) == {"openai"}


# ── The requested model reaches the provider SDK ─────────────────────────────

async def test_anthropic_sdk_is_called_with_requested_model(provider_env):
    adapter = deps.get_provider_for_run("anthropic", "claude-haiku-5-5")

    with patch.object(adapter._client.messages, "create", new=AsyncMock(
        return_value=_anthropic_submit_response()
    )) as create:
        result = await adapter.investigate(
            incident=_incident(), tools=[], tool_gateway=MagicMock(),
            context=_context(), max_tool_calls=1,
        )

    assert {call.kwargs["model"] for call in create.call_args_list} == {"claude-haiku-5-5"}
    assert result.model == "claude-haiku-5-5"


async def test_openai_sdk_is_called_with_requested_model(provider_env):
    adapter = deps.get_provider_for_run("openai", "gpt-4o-mini")

    with patch.object(adapter._client.chat.completions, "create", new=AsyncMock(
        return_value=_openai_submit_response()
    )) as create:
        result = await adapter.investigate(
            incident=_incident(), tools=[], tool_gateway=MagicMock(),
            context=_context(), max_tool_calls=1,
        )

    assert {call.kwargs["model"] for call in create.call_args_list} == {"gpt-4o-mini"}
    assert result.model == "gpt-4o-mini"


# ── GET /providers stays consistent with what runs accept ────────────────────

async def test_providers_first_model_is_the_run_default(provider_env):
    for info in await list_providers():
        assert info.available
        assert deps.get_provider_for_run(info.provider_id)._model == info.models[0]


async def test_every_advertised_model_is_accepted_for_runs(provider_env):
    for info in await list_providers():
        assert deps.supported_models_for_run(info.provider_id) == info.models


async def test_retired_models_are_not_advertised(provider_env):
    for info in await list_providers():
        assert not _RETIRED_MODELS[info.provider_id] & set(info.models)


def test_env_example_models_match_catalogue_defaults():
    """
    .env.example is copied to .env, where *_MODEL overrides the catalogue default.
    A stale value there pins every new setup to a model that may be retired.
    """
    example = dict(
        line.split("=", 1)
        for line in (_PROJECT_ROOT / ".env.example").read_text().splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    )
    for entry in deps.PROVIDER_CATALOGUE:
        assert example[entry["model_env"]] == entry["default_model"]
