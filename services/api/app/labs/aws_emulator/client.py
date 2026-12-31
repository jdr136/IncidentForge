"""
AWS Emulator Boto3 client factory.

SAFETY: Checks all five preconditions before any call.
If ANY condition fails, the call is rejected — no fallback to real AWS.

Preconditions (spec §10.3):
1. AWS_EMULATOR_ALLOW_LOCAL_ENDPOINTS=true
2. AWS_ENDPOINT_URL starts with https://
3. region is set
4. profile == "emulator"
5. TLS CA bundle path exists on disk
"""
from __future__ import annotations

import os
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.credentials import Credentials


class EmulatorSafetyError(Exception):
    """Raised when any emulator safety precondition fails. Fail closed."""


def check_safety_conditions() -> dict:
    """Verify all five preconditions. Raises EmulatorSafetyError on any failure."""
    allow = os.environ.get("AWS_EMULATOR_ALLOW_LOCAL_ENDPOINTS", "")
    if allow != "true":
        raise EmulatorSafetyError(
            "AWS_EMULATOR_ALLOW_LOCAL_ENDPOINTS must be 'true'. "
            "This is a required safety opt-in for local emulator use."
        )

    endpoint = os.environ.get("AWS_ENDPOINT_URL", "")
    if not endpoint.startswith("https://"):
        raise EmulatorSafetyError(
            f"AWS_ENDPOINT_URL must start with https:// (got: '{endpoint}')."
        )

    region = os.environ.get("AWS_REGION", os.environ.get("AWS_DEFAULT_REGION", ""))
    if not region:
        raise EmulatorSafetyError("AWS_REGION or AWS_DEFAULT_REGION must be set.")

    profile = os.environ.get("AWS_PROFILE", "")
    if profile != "emulator":
        raise EmulatorSafetyError(
            f"AWS_PROFILE must be 'emulator' (got: '{profile}'). "
            "Refusing to run against any non-emulator profile."
        )

    ca_bundle = os.environ.get("AWS_CA_BUNDLE", "")
    if not ca_bundle:
        raise EmulatorSafetyError(
            "AWS_CA_BUNDLE must be set to the emulator CA certificate path."
        )
    if not Path(ca_bundle).exists():
        raise EmulatorSafetyError(f"AWS_CA_BUNDLE path does not exist: {ca_bundle}")

    return {
        "endpoint_url": endpoint,
        "region_name": region,
        "profile_name": profile,
        "ca_bundle": ca_bundle,
    }


def get_s3_client():
    """
    Return a boto3 S3 client configured for the local emulator.
    Raises EmulatorSafetyError if any safety condition fails.

    Credentials are read directly from the emulator's generated
    emulator_credentials file (standard AWS format, [default] profile),
    because the emulator requires request authentication and its file
    uses its own profile name.
    """
    cfg = check_safety_conditions()
    credentials = _load_emulator_credentials()
    session = boto3.Session(
        aws_access_key_id=credentials.access_key,
        aws_secret_access_key=credentials.secret_key,
        region_name=cfg["region_name"],
    )
    return session.client(
        "s3",
        endpoint_url=cfg["endpoint_url"],
        verify=cfg["ca_bundle"],
        config=Config(
            retries={"max_attempts": 2},
            connect_timeout=5,
            read_timeout=10,
        ),
    )


def _load_emulator_credentials() -> Credentials:
    """
    Read the emulator's generated credentials file.

    Expected format (standard AWS credentials):
        [default]
        aws_access_key_id = ...
        aws_secret_access_key = ...

    The path is taken from AWS_EMULATOR_CREDENTIALS if set, otherwise
    derived from AWS_SHARED_CREDENTIALS_FILE.
    """
    path = os.environ.get(
        "AWS_EMULATOR_CREDENTIALS",
        os.environ.get("AWS_SHARED_CREDENTIALS_FILE", ""),
    )
    if not path:
        raise EmulatorSafetyError(
            "AWS_EMULATOR_CREDENTIALS or AWS_SHARED_CREDENTIALS_FILE must be "
            "set to the emulator credentials file."
        )
    values: dict[str, str] = {}
    for raw in Path(path).read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("[") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    access_key = values.get("aws_access_key_id")
    secret_key = values.get("aws_secret_access_key")
    if not access_key or not secret_key:
        raise EmulatorSafetyError(f"Emulator credentials missing from {path}")
    return Credentials(access_key=access_key, secret_key=secret_key)
