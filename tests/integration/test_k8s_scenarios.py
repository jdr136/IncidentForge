"""
Integration tests — real KubernetesAdapter against a real kind cluster.

Skipped cleanly when the cluster is unavailable (AGENTS.md rule 3).
Run with: PYTHONPATH=.:services/api uv run pytest tests/integration/ -v
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services" / "api"))

from app.labs.kubernetes.adapter import KubernetesAdapter
from app.labs.kubernetes.check_runner import KubernetesCheckRunner
from app.labs.kubernetes.clients import get_controller_client

from contracts.types import ApprovedRemediation, CheckSpec
from tests.integration.conftest import SCENARIOS_ROOT, make_context, requires_cluster


@requires_cluster
async def test_readiness_path_full_cycle():
    """Baseline → inject probe fault → confirm → fix → verify → cleanup."""
    adapter = KubernetesAdapter(get_controller_client(), SCENARIOS_ROOT)
    ctx = make_context("k8s-readiness-path", run_id="run_int_readiness")
    try:
        assert (await adapter.prepare(ctx)).success
        assert (await adapter.inject(ctx)).success
        fault = await adapter.confirm_fault(ctx)
        assert fault.success, f"fault not manifested: {fault.message}"

        fix = ApprovedRemediation(
            action_type="k8s.set_readiness_path",
            target_ref="api",
            parameters={"path": "/healthz"},
        )
        assert (await adapter.apply_remediation(ctx, fix)).success
        verified = await adapter.verify(ctx)
        assert verified.success, f"verification failed: {verified.message}"
    finally:
        await adapter.cleanup(ctx)


@requires_cluster
async def test_service_selector_full_cycle():
    """Baseline → inject selector fault → confirm → fix → verify → cleanup."""
    adapter = KubernetesAdapter(get_controller_client(), SCENARIOS_ROOT)
    ctx = make_context("k8s-service-selector", run_id="run_int_selector")
    try:
        assert (await adapter.prepare(ctx)).success
        assert (await adapter.inject(ctx)).success
        fault = await adapter.confirm_fault(ctx)
        assert fault.success, f"fault not manifested: {fault.message}"

        fix = ApprovedRemediation(
            action_type="k8s.set_service_selector",
            target_ref="api",
            parameters={"selector": {"app": "api"}},
        )
        assert (await adapter.apply_remediation(ctx, fix)).success
        verified = await adapter.verify(ctx)
        assert verified.success, f"verification failed: {verified.message}"
    finally:
        await adapter.cleanup(ctx)


@requires_cluster
async def test_crashloop_configmap_full_cycle():
    """Baseline → corrupt ConfigMap → confirm CrashLoopBackOff → restore → verify."""
    adapter = KubernetesAdapter(get_controller_client(), SCENARIOS_ROOT)
    ctx = make_context("k8s-crashloop-configmap", run_id="run_int_crashloop")
    try:
        assert (await adapter.prepare(ctx)).success
        assert (await adapter.inject(ctx)).success
        fault = await adapter.confirm_fault(ctx)
        assert fault.success, f"fault not manifested: {fault.message}"

        fix = ApprovedRemediation(
            action_type="k8s.restore_configmap_from_fixture",
            target_ref="api-config",
            parameters={"key": "config.json"},
        )
        assert (await adapter.apply_remediation(ctx, fix)).success
        verified = await adapter.verify(ctx)
        assert verified.success, f"verification failed: {verified.message}"
    finally:
        await adapter.cleanup(ctx)


@requires_cluster
async def test_policy_denied_for_unapproved_action():
    """An action not in allowed_remediations is denied before touching the cluster."""
    adapter = KubernetesAdapter(get_controller_client(), SCENARIOS_ROOT)
    ctx = make_context("k8s-readiness-path", run_id="run_int_policy")
    try:
        assert (await adapter.prepare(ctx)).success
        denied = await adapter.apply_remediation(
            ctx,
            ApprovedRemediation(
                action_type="k8s.delete_namespace",
                target_ref="api",
                parameters={},
            ),
        )
        assert not denied.success
        assert denied.code == "POLICY_DENIED"
    finally:
        await adapter.cleanup(ctx)


@requires_cluster
async def test_lazy_cleanup_removes_stale_namespace():
    """prepare() for a new run deletes the previous run's namespace."""
    from kubernetes import client

    core = client.CoreV1Api(get_controller_client())
    adapter = KubernetesAdapter(get_controller_client(), SCENARIOS_ROOT)

    # Create a stale namespace labelled for this scenario
    stale = client.V1Namespace(
        metadata=client.V1ObjectMeta(
            name="if-stale-test",
            labels={
                "app.kubernetes.io/part-of": "incidentforge",
                "incidentforge.io/scenario": "k8s-readiness-path",
            },
        )
    )
    try:
        core.create_namespace(stale)
    except client.ApiException as exc:
        if exc.status != 409:  # already exists is fine
            raise
    # Namespace may be mid-deletion from a prior run; wait for it to be gone
    # and recreate it.
    import asyncio
    for _ in range(30):
        try:
            core.read_namespace("if-stale-test")
            break
        except client.ApiException as exc:
            if exc.status != 404:
                raise
            await asyncio.sleep(1)

    ctx = make_context("k8s-readiness-path", run_id="run_int_lazy")
    try:
        assert (await adapter.prepare(ctx)).success
        with pytest.raises(client.ApiException) as exc_info:
            core.read_namespace("if-stale-test")
        assert exc_info.value.status == 404
    finally:
        await adapter.cleanup(ctx)


async def test_check_runner_unknown_type_no_cluster():
    """Unknown check types return UNKNOWN_CHECK_TYPE — no cluster needed."""
    runner = KubernetesCheckRunner(object())
    result = await runner.run(
        CheckSpec(type="k8s.made_up_check", ref="api"),
        make_context("k8s-readiness-path"),
    )
    assert not result.success
    assert result.code == "UNKNOWN_CHECK_TYPE"
