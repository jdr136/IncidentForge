"""Unit tests for the AWS Emulator adapter and safety client (mocked boto3)."""
from __future__ import annotations

import os
import sys
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml
from botocore.exceptions import ClientError

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "services", "api"))

from app.labs.aws_emulator.action_dispatcher import S3ActionDispatcher
from app.labs.aws_emulator.adapter import AWSEmulatorAdapter
from app.labs.aws_emulator.check_runner import S3CheckRunner
from app.labs.aws_emulator.client import EmulatorSafetyError, check_safety_conditions
from app.scenarios.loader import load_scenario

SCENARIOS_ROOT = Path(__file__).resolve().parents[2] / "scenarios"
FIXTURE_PATH = SCENARIOS_ROOT / "aws-s3-missing-object" / "v1" / "fixtures" / "s3-config-healthy.yaml"


def _client_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": "mock"}}, "HeadObject")


@pytest.fixture
def fixture() -> dict:
    return yaml.safe_load(FIXTURE_PATH.read_text())


@pytest.fixture
def s3():
    return MagicMock()


@pytest.fixture
def context():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from contracts.types import RunContext
    return RunContext.for_run(
        run_id="run_awstest",
        scenario_id="aws-s3-missing-object",
        scenario_version=1,
        allowed_resources=["incidentforge-config-demo"],
    )


# ── Safety preconditions ─────────────────────────────────────────────────────

class TestEmulatorSafety:
    SAFE_ENV = {
        "AWS_EMULATOR_ALLOW_LOCAL_ENDPOINTS": "true",
        "AWS_ENDPOINT_URL": "https://127.0.0.1:9297",
        "AWS_REGION": "us-east-1",
        "AWS_PROFILE": "emulator",
        "AWS_CA_BUNDLE": str(FIXTURE_PATH),  # any existing file works
    }

    def test_all_conditions_pass(self):
        with patch.dict(os.environ, self.SAFE_ENV, clear=True):
            cfg = check_safety_conditions()
        assert cfg["endpoint_url"] == "https://127.0.0.1:9297"
        assert cfg["profile_name"] == "emulator"

    def test_fails_without_opt_in(self):
        env = {**self.SAFE_ENV, "AWS_EMULATOR_ALLOW_LOCAL_ENDPOINTS": "false"}
        with patch.dict(os.environ, env, clear=True), pytest.raises(EmulatorSafetyError):
            check_safety_conditions()

    def test_fails_without_https(self):
        env = {**self.SAFE_ENV, "AWS_ENDPOINT_URL": "http://127.0.0.1:9297"}
        with patch.dict(os.environ, env, clear=True), pytest.raises(EmulatorSafetyError):
            check_safety_conditions()

    def test_fails_with_real_profile(self):
        env = {**self.SAFE_ENV, "AWS_PROFILE": "default"}
        with patch.dict(os.environ, env, clear=True), pytest.raises(EmulatorSafetyError):
            check_safety_conditions()

    def test_fails_without_region(self):
        env = {k: v for k, v in self.SAFE_ENV.items() if "REGION" not in k}
        with patch.dict(os.environ, env, clear=True), pytest.raises(EmulatorSafetyError):
            check_safety_conditions()

    def test_fails_with_missing_ca_bundle(self):
        env = {**self.SAFE_ENV, "AWS_CA_BUNDLE": "/nonexistent/ca.pem"}
        with patch.dict(os.environ, env, clear=True), pytest.raises(EmulatorSafetyError):
            check_safety_conditions()


# ── Fixture + scenario ───────────────────────────────────────────────────────

class TestFixture:
    def test_fixture_has_bucket_and_objects(self, fixture):
        assert fixture["bucket"] == "incidentforge-config-demo"
        assert len(fixture["objects"]) >= 1
        assert fixture["objects"][0]["key"] == "config/app.json"

    def test_scenario_validates_against_schema(self):
        scenario = load_scenario(
            SCENARIOS_ROOT / "aws-s3-missing-object" / "v1" / "scenario.yaml"
        )
        assert scenario.public.environment == "aws"
        assert "AWS_S3_MISSING_OBJECT" in scenario.private.private_expected.allowed_root_cause_ids
        assert "S3_OBJECT_MISSING" in scenario.private.private_expected.allowed_root_cause_ids


# ── Check runner ─────────────────────────────────────────────────────────────

class TestS3CheckRunner:
    @pytest.fixture
    def runner(self, s3):
        return S3CheckRunner(s3, SCENARIOS_ROOT)

    @pytest.fixture
    def spec(self):
        from contracts.types import CheckSpec
        return CheckSpec(type="aws.s3.object_exists", ref="config-object")

    async def test_object_exists_ok(self, runner, context, s3, fixture):
        s3.head_object.return_value = {"ContentLength": 10}
        from contracts.types import CheckSpec
        result = await runner.run(CheckSpec(type="aws.s3.object_exists", ref="config-object"), context)
        assert result.success
        s3.head_object.assert_called_once_with(
            Bucket="incidentforge-config-demo", Key="config/app.json"
        )

    async def test_object_exists_fails_when_missing(self, runner, context, s3):
        s3.head_object.side_effect = _client_error("404")
        from contracts.types import CheckSpec
        result = await runner.run(CheckSpec(type="aws.s3.object_exists", ref="config-object"), context)
        assert not result.success
        assert result.code == "OBJECT_NOT_FOUND"

    async def test_object_not_found_ok_when_missing(self, runner, context, s3):
        s3.head_object.side_effect = _client_error("404")
        from contracts.types import CheckSpec
        result = await runner.run(CheckSpec(type="aws.s3.object_not_found", ref="config-object"), context)
        assert result.success

    async def test_object_not_found_fails_when_present(self, runner, context, s3):
        s3.head_object.return_value = {}
        from contracts.types import CheckSpec
        result = await runner.run(CheckSpec(type="aws.s3.object_not_found", ref="config-object"), context)
        assert not result.success

    async def test_checksum_matches(self, runner, context, s3, fixture):
        expected = fixture["objects"][0]["content"]
        s3.get_object.return_value = {"Body": BytesIO(expected.encode())}
        from contracts.types import CheckSpec
        result = await runner.run(
            CheckSpec(type="aws.s3.object_checksum_matches", ref="config-object"), context
        )
        assert result.success

    async def test_checksum_mismatch(self, runner, context, s3):
        s3.get_object.return_value = {"Body": BytesIO(b"corrupted content")}
        from contracts.types import CheckSpec
        result = await runner.run(
            CheckSpec(type="aws.s3.object_checksum_matches", ref="config-object"), context
        )
        assert not result.success
        assert result.code == "CHECKSUM_MISMATCH"

    async def test_unknown_check_type(self, runner, context):
        from contracts.types import CheckSpec
        result = await runner.run(CheckSpec(type="aws.s3.made_up", ref="x"), context)
        assert result.code == "UNKNOWN_CHECK_TYPE"


# ── Action dispatcher ────────────────────────────────────────────────────────

class TestS3ActionDispatcher:
    async def test_delete_object(self, s3, context):
        dispatcher = S3ActionDispatcher(s3, SCENARIOS_ROOT)
        result = await dispatcher.dispatch("aws.s3.delete_object", "config-object", context, {})
        assert result.success
        s3.delete_object.assert_called_once_with(
            Bucket="incidentforge-config-demo", Key="config/app.json"
        )

    async def test_restore_fixture_object(self, s3, context, fixture):
        dispatcher = S3ActionDispatcher(s3, SCENARIOS_ROOT)
        result = await dispatcher.dispatch(
            "aws.s3.restore_fixture_object", "config-object", context, {}
        )
        assert result.success
        kwargs = s3.put_object.call_args.kwargs
        assert kwargs["Bucket"] == "incidentforge-config-demo"
        assert kwargs["Key"] == "config/app.json"
        assert kwargs["Body"].decode() == fixture["objects"][0]["content"]

    async def test_unknown_action(self, s3, context):
        dispatcher = S3ActionDispatcher(s3, SCENARIOS_ROOT)
        result = await dispatcher.dispatch("aws.s3.delete_bucket", "config-object", context, {})
        assert result.code == "UNKNOWN_ACTION"


# ── Adapter policy ───────────────────────────────────────────────────────────

class TestAdapterPolicy:
    async def test_unapproved_remediation_denied(self, s3, context):
        from contracts.types import ApprovedRemediation
        adapter = AWSEmulatorAdapter(s3, SCENARIOS_ROOT)
        result = await adapter.apply_remediation(
            context,
            ApprovedRemediation(
                action_type="aws.s3.delete_bucket",
                target_ref="incidentforge-config-demo",
                parameters={},
            ),
        )
        assert not result.success
        assert result.code == "POLICY_DENIED"
        s3.delete_bucket.assert_not_called()
