"""Health check endpoints."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: str
    version: str


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok", version="0.1.0")


@router.get("/api/v1/labs/health")
async def labs_health() -> dict:
    """Explicit per-lab readiness. Used by the benchmark preflight."""
    from app.api.dependencies import (
        get_adapters_for_scenario,
        get_provider_registry,
        get_scenario_registry,
    )

    providers = get_provider_registry()
    registry = get_scenario_registry()
    labs: dict[str, dict] = {}

    for scenario in registry.list_public():
        adapter, gateway = get_adapters_for_scenario(
            scenario.id, scenario.version, registry
        )
        ready = adapter is not None and gateway is not None
        labs[scenario.environment] = {
            "status": "ready" if ready else "unavailable",
            "real_mode": ready and bool(providers),
        }

    return {
        "providers_configured": bool(providers),
        "labs": labs,
    }
