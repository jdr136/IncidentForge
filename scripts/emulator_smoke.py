"""
AWS Emulator smoke test — verifies the five safety preconditions and the
S3 operations required by the aws-s3-missing-object scenario.

Run: make emulator-smoke  (after make emulator-up)

The emulator writes a standard AWS credentials file to
  data/emulator/.aws/emulator/<port>/emulator_credentials
and a CA cert to
  data/emulator/.aws/emulator/<port>/ca.pem
"""
from __future__ import annotations

import sys
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(REPO_ROOT / ".env")
sys.path.insert(0, str(REPO_ROOT / "services" / "api"))
sys.path.insert(0, str(REPO_ROOT))

from app.labs.aws_emulator.client import (  # noqa: E402
    EmulatorSafetyError,
    check_safety_conditions,
    get_s3_client,
)

BUCKET = "incidentforge-emulator-smoke"
KEY = "smoke/config.json"
CONTENT = b'{"smoke_test": true}'


def main() -> int:
    print("AWS Emulator smoke test")
    print("─" * 40)

    try:
        cfg = check_safety_conditions()
        print(f"  ✓ safety preconditions passed ({cfg['endpoint_url']})")
    except EmulatorSafetyError as exc:
        print(f"  ✗ safety precondition failed: {exc}")
        print("    Run 'make emulator-up' and update AWS_* vars in .env")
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

    ok = True
    ok &= check("CreateBucket", lambda: s3.create_bucket(Bucket=BUCKET))
    ok &= check(
        "PutObject",
        lambda: s3.put_object(
            Bucket=BUCKET, Key=KEY, Body=CONTENT, ContentType="application/json"
        ),
    )
    ok &= check("HeadObject (exists)", lambda: s3.head_object(Bucket=BUCKET, Key=KEY))

    def _get_matches():
        body = s3.get_object(Bucket=BUCKET, Key=KEY)["Body"].read()
        assert body == CONTENT, f"content mismatch: {body!r}"

    ok &= check("GetObject content matches", _get_matches)
    ok &= check(
        "ListObjects with prefix",
        lambda: s3.list_objects_v2(Bucket=BUCKET, Prefix="smoke/")["Contents"],
    )
    ok &= check("DeleteObject", lambda: s3.delete_object(Bucket=BUCKET, Key=KEY))

    def _head_missing():
        try:
            s3.head_object(Bucket=BUCKET, Key=KEY)
        except Exception:
            return  # expected: object is gone
        raise AssertionError("object still exists after delete")

    ok &= check("HeadObject (missing after delete)", _head_missing)

    try:
        s3.delete_bucket(Bucket=BUCKET)
    except Exception:
        pass

    print("─" * 40)
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
