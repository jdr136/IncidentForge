"""
AWS S3 CheckRunner — implements the CheckRunner protocol.

Check types:
  aws.s3.object_exists           — head_object succeeds
  aws.s3.object_readable         — get_object succeeds
  aws.s3.object_not_found        — head_object raises 404
  aws.s3.object_checksum_matches — SHA-256 of object body matches expected

All checks resolve refs against the scenario fixture and fail closed.
"""
from __future__ import annotations

import hashlib
import logging
import os
import sys
from pathlib import Path

from botocore.exceptions import ClientError

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "..", ".."))
from app.labs.aws_emulator.fixture import load_fixture, resolve_object
from contracts.types import CheckResult, CheckSpec, RunContext

logger = logging.getLogger(__name__)

_CHECK_REGISTRY: dict = {}


def _register(name: str):
    def decorator(fn):
        _CHECK_REGISTRY[name] = fn
        return fn
    return decorator


class S3CheckRunner:
    """Implements the CheckRunner protocol for S3 checks."""

    def __init__(self, s3_client, scenarios_root: Path) -> None:
        self._s3 = s3_client
        self._scenarios_root = scenarios_root

    def _fixture(self, context: RunContext) -> tuple[str, dict]:
        path = (
            self._scenarios_root
            / context.scenario_id
            / f"v{context.scenario_version}"
            / "fixtures"
            / "s3-config-healthy.yaml"
        )
        return resolve_object(load_fixture(path), "config-object")

    async def run(self, check: CheckSpec, context: RunContext) -> CheckResult:
        fn = _CHECK_REGISTRY.get(check.type)
        if fn is None:
            return CheckResult.fail("UNKNOWN_CHECK_TYPE", f"Unknown check type: {check.type}")
        try:
            return await fn(self._s3, self._fixture(context))
        except Exception as exc:
            logger.exception("Check %s failed: %s", check.type, exc)
            return CheckResult.fail("CHECK_ERROR", f"Check {check.type} raised: {exc}")


def _head_object(s3, bucket: str, key: str):
    return s3.head_object(Bucket=bucket, Key=key)


@_register("aws.s3.object_exists")
async def _object_exists(s3, fixture_obj) -> CheckResult:
    bucket, obj = fixture_obj
    try:
        _head_object(s3, bucket, obj["key"])
        return CheckResult.ok("OBJECT_EXISTS", f"s3://{bucket}/{obj['key']} exists")
    except ClientError:
        return CheckResult.fail("OBJECT_NOT_FOUND", f"s3://{bucket}/{obj['key']} not found")


@_register("aws.s3.object_readable")
async def _object_readable(s3, fixture_obj) -> CheckResult:
    bucket, obj = fixture_obj
    try:
        s3.get_object(Bucket=bucket, Key=obj["key"])
        return CheckResult.ok("OBJECT_READABLE", f"s3://{bucket}/{obj['key']} is readable")
    except ClientError as exc:
        return CheckResult.fail("OBJECT_NOT_READABLE", f"GetObject failed: {exc}")


@_register("aws.s3.object_not_found")
async def _object_not_found(s3, fixture_obj) -> CheckResult:
    bucket, obj = fixture_obj
    try:
        _head_object(s3, bucket, obj["key"])
        return CheckResult.fail(
            "OBJECT_STILL_EXISTS",
            f"s3://{bucket}/{obj['key']} still exists — fault not confirmed",
        )
    except ClientError:
        return CheckResult.ok("OBJECT_NOT_FOUND", f"s3://{bucket}/{obj['key']} is missing — fault confirmed")


@_register("aws.s3.object_checksum_matches")
async def _object_checksum_matches(s3, fixture_obj) -> CheckResult:
    bucket, obj = fixture_obj
    expected = hashlib.sha256(obj["content"].encode()).hexdigest()
    try:
        body = s3.get_object(Bucket=bucket, Key=obj["key"])["Body"].read()
    except ClientError as exc:
        return CheckResult.fail("OBJECT_NOT_FOUND", f"Could not read object: {exc}")
    actual = hashlib.sha256(body).hexdigest()
    if actual == expected:
        return CheckResult.ok("CHECKSUM_MATCHES", f"Object content matches fixture (sha256={expected[:12]}…)")
    return CheckResult.fail(
        "CHECKSUM_MISMATCH",
        f"Object sha256 {actual[:12]}… does not match fixture {expected[:12]}…",
    )
