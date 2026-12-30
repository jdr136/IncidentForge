"""
AWS S3 ActionDispatcher — typed fault and remediation actions.

Actions:
  aws.s3.delete_object          — remove the config object (fault)
  aws.s3.restore_fixture_object — restore the fixture object (remediation)
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "..", ".."))
from app.labs.aws_emulator.fixture import load_fixture, resolve_object
from contracts.types import CheckResult, RunContext

logger = logging.getLogger(__name__)

_ACTION_REGISTRY: dict = {}


def _register(name: str):
    def decorator(fn):
        _ACTION_REGISTRY[name] = fn
        return fn
    return decorator


class S3ActionDispatcher:
    def __init__(self, s3_client, scenarios_root: Path) -> None:
        self._s3 = s3_client
        self._scenarios_root = scenarios_root

    async def dispatch(
        self, action: str, ref: str, context: RunContext, parameters: dict
    ) -> CheckResult:
        fn = _ACTION_REGISTRY.get(action)
        if fn is None:
            return CheckResult.fail("UNKNOWN_ACTION", f"Unknown action: {action}")
        fixture_path = (
            self._scenarios_root
            / context.scenario_id
            / f"v{context.scenario_version}"
            / "fixtures"
            / "s3-config-healthy.yaml"
        )
        fixture = load_fixture(fixture_path)
        try:
            return fn(self._s3, fixture, ref, parameters)
        except Exception as exc:
            logger.exception("Action %s failed: %s", action, exc)
            return CheckResult.fail("ACTION_ERROR", f"Action {action} raised: {exc}")


@_register("aws.s3.delete_object")
def _delete_object(s3, fixture, ref: str, parameters: dict) -> CheckResult:
    bucket, obj = resolve_object(fixture, ref)
    s3.delete_object(Bucket=bucket, Key=obj["key"])
    return CheckResult.ok("OBJECT_DELETED", f"Deleted s3://{bucket}/{obj['key']}")


@_register("aws.s3.restore_fixture_object")
def _restore_fixture_object(s3, fixture, ref: str, parameters: dict) -> CheckResult:
    bucket, obj = resolve_object(fixture, ref)
    s3.put_object(
        Bucket=bucket,
        Key=obj["key"],
        Body=obj["content"].encode(),
        ContentType=obj.get("content_type", "application/octet-stream"),
    )
    return CheckResult.ok("OBJECT_RESTORED", f"Restored s3://{bucket}/{obj['key']} from fixture")
