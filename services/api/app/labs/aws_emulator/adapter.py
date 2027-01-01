"""
AWSEmulatorAdapter — implements the ScenarioAdapter protocol for AWS Emulator scenarios.

One adapter handles all AWS scenarios by reading declarative fixture YAML and
dispatching to S3CheckRunner + S3ActionDispatcher.

Safety: all AWS calls go through the emulator client factory which enforces
the five preconditions (spec §10.3) and fails closed. Never falls back to
real AWS endpoints.
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path

import yaml
from botocore.exceptions import ClientError

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "..", ".."))
from app.labs.aws_emulator.action_dispatcher import S3ActionDispatcher
from app.labs.aws_emulator.check_runner import S3CheckRunner
from app.labs.aws_emulator.fixture import load_fixture
from contracts.types import ApprovedRemediation, CheckResult, CheckSpec, RunContext

logger = logging.getLogger(__name__)


class AWSEmulatorAdapter:
    """Implements ScenarioAdapter for AWS Emulator environments."""

    def __init__(self, s3_client, scenarios_root: Path) -> None:
        self._s3 = s3_client
        self._scenarios_root = scenarios_root
        self._check_runner = S3CheckRunner(s3_client, scenarios_root)
        self._action_dispatcher = S3ActionDispatcher(s3_client, scenarios_root)
        self._bucket_name: str | None = None
        self.allowed_buckets: list[str] = []
        self._refresh_allowed_buckets()

    def check_live(self) -> None:
        """Raise unless the emulator answers an authenticated call from this adapter's client."""
        self._s3.list_buckets()

    def _refresh_allowed_buckets(self) -> None:
        """Collect buckets from AWS scenario fixtures for the tool allowlist."""
        buckets: set[str] = set()
        for fixture in self._scenarios_root.glob("*/v*/fixtures/s3-config-healthy.yaml"):
            try:
                data = yaml.safe_load(fixture.read_text())
            except Exception:
                continue
            if isinstance(data, dict) and data.get("bucket"):
                buckets.add(str(data["bucket"]))
        self.allowed_buckets = sorted(buckets)

    async def prepare(self, context: RunContext) -> CheckResult:
        """Create bucket, put fixture object, verify baseline."""
        fixture = self._load_fixture(context)
        bucket_name = fixture["bucket"]
        self._bucket_name = bucket_name

        # Lazy cleanup: remove bucket left from a previous run
        await self._delete_bucket(bucket_name)

        try:
            self._s3.create_bucket(Bucket=bucket_name)
        except ClientError as exc:
            return CheckResult.fail("BUCKET_CREATE_FAILED", f"create_bucket failed: {exc}")

        for obj in fixture.get("objects", []):
            self._s3.put_object(
                Bucket=bucket_name,
                Key=obj["key"],
                Body=obj["content"].encode(),
                ContentType=obj.get("content_type", "application/octet-stream"),
            )

        checks = [CheckSpec(**c) for c in self._private(context)["setup"]["baseline_checks"]]
        return await self._wait_checks(checks, context, timeout=30)

    async def inject(self, context: RunContext) -> CheckResult:
        private = self._private(context)
        fault = private["fault"]
        return await self._action_dispatcher.dispatch(
            fault["action"], fault["ref"], context, fault.get("parameters", {})
        )

    async def confirm_fault(self, context: RunContext) -> CheckResult:
        checks = [
            CheckSpec(**c)
            for c in self._private(context)["fault"]["manifestation_checks"]
        ]
        return await self._wait_checks(checks, context, timeout=30)

    async def apply_remediation(
        self, context: RunContext, action: ApprovedRemediation
    ) -> CheckResult:
        private = self._private(context)
        allowed = private["private_expected"]["allowed_remediations"]
        if action.action_type not in allowed:
            return CheckResult.fail(
                "POLICY_DENIED",
                "Requested action type is not authorised for this scenario",
            )
        return await self._action_dispatcher.dispatch(
            action.action_type, action.target_ref, context, action.parameters
        )

    async def verify(self, context: RunContext) -> CheckResult:
        checks = [
            CheckSpec(**c)
            for c in self._private(context)["private_expected"]["post_fix_checks"]
        ]
        return await self._wait_checks(checks, context, timeout=30)

    async def cleanup(self, context: RunContext) -> None:
        fixture = self._load_fixture(context)
        await self._delete_bucket(fixture["bucket"])

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _load_fixture(self, context: RunContext) -> dict:
        path = (
            self._scenarios_root
            / context.scenario_id
            / f"v{context.scenario_version}"
            / "fixtures"
            / "s3-config-healthy.yaml"
        )
        return load_fixture(path)

    def _private(self, context: RunContext) -> dict:
        path = (
            self._scenarios_root
            / context.scenario_id
            / f"v{context.scenario_version}"
            / "scenario.yaml"
        )
        return yaml.safe_load(path.read_text())

    async def _delete_bucket(self, bucket_name: str) -> None:
        try:
            objects = self._s3.list_objects_v2(Bucket=bucket_name).get("Contents", [])
            for obj in objects:
                self._s3.delete_object(Bucket=bucket_name, Key=obj["Key"])
            self._s3.delete_bucket(Bucket=bucket_name)
        except ClientError:
            pass  # bucket did not exist — idempotent

    async def _wait_checks(
        self, checks: list[CheckSpec], context: RunContext, timeout: int
    ) -> CheckResult:
        deadline = asyncio.get_event_loop().time() + timeout
        last = CheckResult.fail("TIMEOUT", f"Checks did not pass within {timeout}s")
        while asyncio.get_event_loop().time() < deadline:
            all_ok = True
            for check in checks:
                result = await self._check_runner.run(check, context)
                if not result.success:
                    all_ok = False
                    last = result
                    break
            if all_ok:
                return CheckResult.ok("ALL_CHECKS_PASSED", "All checks passed")
            await asyncio.sleep(2)
        return last
