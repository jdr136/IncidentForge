"""Provider registry endpoint."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.dependencies import PROVIDER_CATALOGUE, advertised_models, provider_api_key

router = APIRouter(tags=["providers"])


class ProviderInfo(BaseModel):
    provider_id: str
    display_name: str
    models: list[str]
    available: bool


@router.get("/providers", response_model=list[ProviderInfo])
async def list_providers() -> list[ProviderInfo]:
    """
    Return all supported LLM providers and their availability.
    A provider is 'available' when its API key is set in the server environment.
    Never exposes API keys to the client.
    """
    return [
        ProviderInfo(
            provider_id=p["provider_id"],
            display_name=p["display_name"],
            models=advertised_models(p),
            available=provider_api_key(p) is not None,
        )
        for p in PROVIDER_CATALOGUE
    ]
