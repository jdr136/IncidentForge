"""Shared S3 fixture loading for the AWS Emulator adapter."""
from __future__ import annotations

from pathlib import Path

import yaml


def load_fixture(fixture_path: Path) -> dict:
    """Load an S3 fixture YAML (bucket/objects definition)."""
    if not fixture_path.exists():
        raise FileNotFoundError(f"S3 fixture not found: {fixture_path}")
    return yaml.safe_load(fixture_path.read_text())


def resolve_object(fixture: dict, ref: str) -> tuple[str, dict]:
    """
    Resolve a logical ref to (bucket, object_spec).
    For the MVP, ref is always "config-object" — the first object in the fixture.
    """
    bucket = fixture["bucket"]
    objects = fixture.get("objects", [])
    if not objects:
        raise ValueError("Fixture defines no objects")
    # The first object is the scenario's config object.
    return bucket, objects[0]
