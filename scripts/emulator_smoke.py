#!/usr/bin/env python3
"""
AWS Emulator smoke test — verifies the five safety preconditions and the
S3 operations required by the aws-s3-missing-object scenario.

Run: make emulator-smoke  (after make emulator-up)

Expected environment (set by `make emulator-up` or manually from the
emulator's ~/.aws/emulator/9297/ output):
  AWS_EMULATOR_ALLOW_LOCAL_ENDPOINTS=true
  AWS_PROFILE=emulator
  AWS_ENDPOINT_URL=https://127.0.0.1:9297
  AWS_REGION=us-east-1
  AWS_CA_BUNDLE=~/.aws/emulator/9297/certificate.pem
  AWS_SHARED_CREDENTIALS_FILE=~/.aws/emulator/9297/credentials
"""
from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

# Make the app importable so we reuse the same safety check as the adapter.
REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "services" / "api"))
sys.path.insert(0, str(REPO_ROOT))

from app.labs.aws_emulator.client import EmulatorSafetyError, check_safety_conditions, get_s3_client  # noqa: E402

BUCKET = "incidentforge-emulator-smoke"
KEY = "smoke/config.json"
CONTENT = b'{"smoke_test": true}'


def main() -> int:
    print("AWS Emulator smoke test")
    print("─" * 40)

    # 1. Safety preconditions
    try:
        cfg = check_safety_conditions()
        print(f"  ✓ safety preconditions passed ({cfg['endpoint_url']})")
    except EmulatorSafetyError as exc:
        print(f"  ✗ safety precondition failed: {exc}")
        print("    See .env.example for the AWS Emulator configuration.")
        return 1

    s3 = get_s3_client()

    def check(name, fn):
        try:
            fn()
            print(f"  ✓ {name}")
            return True
        except Exception as exc:
            print(f"  ✗ {name}: {exc}")
            return False

    # 2. Operations required by the scenario
    ok = True
    ok &= check("CreateBucket", lambda: s3.create_bucket(Bucket=BUCKET))
    ok &= check("PutObject", lambda: s3.put_object(
        Bucket=BUCKET, Key=KEY, Body=CONTENT, ContentType="application/json"
    ))
    ok &= check("HeadObject (exists)", lambda: s3.head_object(Bucket=BUCKET, Key=KEY))

    def _get_matches():
        body = s3.get_object(Bucket=BUCKET, Key=KEY)["Body"].read()
        assert body == CONTENT, f"content mismatch: {body!r}"
    ok &= check("GetObject content matches", _get_matches)

    ok &= check("ListObjects with prefix", lambda: (
        s3.list_objects_v2(Bucket=BUCKET, Prefix="smoke/")["Contents"]
    ))
    ok &= check("DeleteObject", lambda: s3.delete_object(Bucket=BUCKET, Key=KEY))

    def _head_missing():
        try:
            s3.head_object(Bucket=BUCKET, Key=KEY)
        except Exception:
            return  # expected: object is gone
        raise AssertionError("object still exists after delete")
    ok &= check("HeadObject (missing after delete)", _head_missing)

    # 3. Cleanup
    try:
        s3.delete_bucket(Bucket=BUCKET)
    except Exception:
        pass

    print("─" * 40)
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
