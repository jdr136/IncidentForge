"""
Tests for GET /api/v1/labs/health.

A lab is ready only when its components answer an authenticated call.
Adapters build without error from expired credentials, and keep the
credentials they were built with, so their existence alone proves nothing —
the benchmark would then start runs that can only fail.

No real infrastructure is touched: the lab components are fakes or hold
mocked clients.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from kubernetes.client.exceptions import ApiException

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services" / "api"))

import app.api.dependencies as deps
from app.api.routes.health import labs_health

_SCENARIOS_ROOT = Path(__file__).resolve().parents[2] / "scenarios"


class _Component:
    """Stands in for a lab adapter or tool gateway."""

    def __init__(self, name: str, calls: list[str]) -> None:
        self.name = name
        self.calls = calls
        self.error: Exception | None = None

    def check_live(self) -> None:
        self.calls.append(self.name)
        if self.error:
            raise self.error


@pytest.fixture
def labs(monkeypatch):
    """
    A provider is configured and every lab has an adapter and a gateway whose
    live checks pass. Returns the components by name, plus the checks that ran.
    """
    calls: list[str] = []
    components = {
        f"{env}.{part}": _Component(f"{env}.{part}", calls)
        for env in ("kubernetes", "aws")
        for part in ("adapter", "gateway")
    }

    def adapters_for(scenario_id, scenario_version, registry):
        env = registry.get_public(scenario_id, scenario_version).environment
        return components[f"{env}.adapter"], components[f"{env}.gateway"]

    monkeypatch.setattr(deps, "get_adapters_for_scenario", adapters_for)
    monkeypatch.setattr(deps, "get_provider_registry", lambda: {"openai": object()})
    return components, calls


async def test_labs_are_ready_when_live_checks_pass(labs):
    body = await labs_health()

    assert body["providers_configured"] is True
    assert body["labs"] == {
        "aws": {"status": "ready", "real_mode": True},
        "kubernetes": {"status": "ready", "real_mode": True},
    }


async def test_adapter_and_gateway_are_each_checked_once_per_lab(labs):
    _, calls = labs

    await labs_health()

    # Once per lab, not once per scenario (three scenarios share the cluster).
    assert sorted(calls) == [
        "aws.adapter", "aws.gateway", "kubernetes.adapter", "kubernetes.gateway",
    ]


async def test_rejected_kubernetes_credentials_make_the_lab_unavailable(labs):
    components, _ = labs
    components["kubernetes.gateway"].error = ApiException(status=401, reason="Unauthorized")

    result = (await labs_health())["labs"]

    assert result["kubernetes"]["status"] == "unavailable"
    assert result["kubernetes"]["real_mode"] is False
    assert "HTTP 401" in result["kubernetes"]["reason"]
    assert "make kind-kubeconfig" in result["kubernetes"]["reason"]
    # The other lab is judged on its own check.
    assert result["aws"] == {"status": "ready", "real_mode": True}


async def test_unreachable_emulator_makes_the_lab_unavailable(labs):
    components, _ = labs
    components["aws.adapter"].error = ConnectionError(
        "https://127.0.0.1:9297 refused; key=AKIA-NOT-REAL"
    )

    body = await labs_health()

    assert body["labs"]["aws"]["status"] == "unavailable"
    assert body["labs"]["aws"]["real_mode"] is False
    assert "ConnectionError" in body["labs"]["aws"]["reason"]
    # Only the failure type is reported: exception text can carry endpoints and secrets.
    assert "AKIA-NOT-REAL" not in json.dumps(body)
    assert "127.0.0.1" not in json.dumps(body)
    assert body["labs"]["kubernetes"] == {"status": "ready", "real_mode": True}


async def test_missing_adapter_is_unavailable_without_a_live_check(labs, monkeypatch):
    _, calls = labs
    monkeypatch.setattr(deps, "get_adapters_for_scenario", lambda *a, **k: (None, None))

    result = (await labs_health())["labs"]

    assert calls == []
    for lab in result.values():
        assert lab["status"] == "unavailable"
        assert lab["real_mode"] is False
        assert lab["reason"] == "lab adapter could not be initialised"


async def test_component_without_a_live_check_is_not_reported_ready(labs, monkeypatch):
    """Fail closed: a lab that cannot be checked must not be benchmarked as real."""
    monkeypatch.setattr(deps, "get_adapters_for_scenario", lambda *a, **k: (object(), object()))

    result = (await labs_health())["labs"]

    for lab in result.values():
        assert lab["status"] == "unavailable"
        assert lab["real_mode"] is False


async def test_ready_lab_is_not_real_mode_without_a_provider(labs, monkeypatch):
    monkeypatch.setattr(deps, "get_provider_registry", lambda: {})

    body = await labs_health()

    assert body["providers_configured"] is False
    assert body["labs"]["kubernetes"] == {"status": "ready", "real_mode": False}


# ── The real components check the client they actually use ───────────────────

def test_kubernetes_components_check_their_own_client():
    from app.investigator.gateway import KubernetesToolGateway
    from app.labs.kubernetes.adapter import KubernetesAdapter

    controller, observer = MagicMock(name="controller"), MagicMock(name="observer")
    adapter = KubernetesAdapter(controller_client=controller, scenarios_root=_SCENARIOS_ROOT)
    gateway = KubernetesToolGateway(api_client=observer)

    with patch("app.labs.kubernetes.clients.AuthenticationV1Api") as auth_api:
        adapter.check_live()
        gateway.check_live()

    assert [call.args[0] for call in auth_api.call_args_list] == [controller, observer]
    assert auth_api.return_value.create_self_subject_review.call_count == 2


def test_kubernetes_check_raises_when_the_cluster_rejects_the_token():
    from app.investigator.gateway import KubernetesToolGateway

    gateway = KubernetesToolGateway(api_client=MagicMock())
    rejected = ApiException(status=401, reason="Unauthorized")

    with patch("app.labs.kubernetes.clients.AuthenticationV1Api") as auth_api:
        auth_api.return_value.create_self_subject_review.side_effect = rejected
        with pytest.raises(ApiException):
            gateway.check_live()


def test_aws_components_check_their_own_client():
    from app.investigator.aws_gateway import AWSToolGateway
    from app.labs.aws_emulator.adapter import AWSEmulatorAdapter

    adapter_s3, gateway_s3 = MagicMock(), MagicMock()
    AWSEmulatorAdapter(adapter_s3, _SCENARIOS_ROOT).check_live()
    AWSToolGateway(s3_client=gateway_s3).check_live()

    adapter_s3.list_buckets.assert_called_once_with()
    gateway_s3.list_buckets.assert_called_once_with()

    gateway_s3.list_buckets.side_effect = ConnectionError("emulator down")
    with pytest.raises(ConnectionError):
        AWSToolGateway(s3_client=gateway_s3).check_live()
