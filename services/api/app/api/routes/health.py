"""Health check endpoints."""
from __future__ import annotations

import logging

from fastapi import APIRouter
from pydantic import BaseModel

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])

_LIVE_CHECK_HINTS = {
    "aws": "check `make emulator-up`",
    "kubernetes": "if the tokens have expired, run `make kind-kubeconfig` and restart the API",
}


class HealthResponse(BaseModel):
    status: str
    version: str


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok", version="0.1.0")


def _live_check_failure(environment: str, adapter, gateway) -> str | None:
    """
    Make one authenticated call with each component's own client. Returns None
    when both answer, or a short reason when one does not.

    The components are checked, not the config on disk: they are built once
    and keep the credentials they were built with. A component without a live
    check counts as a failure, so a lab is never reported ready unchecked.

    Runs on the event loop thread like every other lab call, so the shared
    clients are never used from two threads at once.

    The reason names the failure type only. The exception text goes to the
    server log, never to the response: it can carry endpoints and file paths.
    """
    try:
        adapter.check_live()
        gateway.check_live()
    except Exception as exc:
        logger.warning("Live check failed for the %s lab: %s", environment, exc)
        status = getattr(exc, "status", None)
        detail = f"HTTP {status}" if isinstance(status, int) else type(exc).__name__
        hint = _LIVE_CHECK_HINTS.get(environment)
        return f"live check failed ({detail})" + (f"; {hint}" if hint else "")
    return None


@router.get("/api/v1/labs/health")
async def labs_health() -> dict:
    """
    Explicit per-lab readiness. Used by the benchmark preflight.

    A lab is ready only when its adapters exist AND they answer an
    authenticated call. Adapters build without error from expired
    credentials, so their existence alone does not show the lab is usable.
    """
    from app.api.dependencies import (
        get_adapters_for_scenario,
        get_provider_registry,
        get_scenario_registry,
    )

    providers = get_provider_registry()
    registry = get_scenario_registry()
    labs: dict[str, dict] = {}

    for scenario in registry.list_public():
        if scenario.environment in labs:
            continue
        adapter, gateway = get_adapters_for_scenario(
            scenario.id, scenario.version, registry
        )
        if adapter is None or gateway is None:
            reason: str | None = "lab adapter could not be initialised"
        else:
            reason = _live_check_failure(scenario.environment, adapter, gateway)
        ready = reason is None
        labs[scenario.environment] = {
            "status": "ready" if ready else "unavailable",
            "real_mode": ready and bool(providers),
        }
        if reason:
            labs[scenario.environment]["reason"] = reason

    return {
        "providers_configured": bool(providers),
        "labs": labs,
    }
