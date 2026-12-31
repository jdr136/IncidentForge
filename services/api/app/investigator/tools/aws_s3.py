"""
AWS S3 tool implementations for the ToolGateway.

Each function takes (context, args, s3_client) and returns a sanitised dict.
"""
from __future__ import annotations

from typing import Any

from botocore.exceptions import ClientError


def _bucket(context, args: dict) -> str:
    """Resolve the bucket argument, falling back to the run's allowed bucket."""
    bucket = args.get("bucket")
    if bucket:
        return bucket
    allowed = getattr(context, "allowed_buckets", []) or []
    if len(allowed) == 1:
        return allowed[0]
    raise ValueError("bucket is required")


async def aws_s3_head_object(context, args: dict, s3_client) -> dict[str, Any]:
    bucket, key = _bucket(context, args), args["key"]
    try:
        resp = s3_client.head_object(Bucket=bucket, Key=key)
        return {
            "exists": True,
            "bucket": bucket,
            "key": key,
            "content_length": resp.get("ContentLength"),
            "content_type": resp.get("ContentType"),
            "etag": resp.get("ETag", "").strip('"'),
        }
    except ClientError as exc:
        code = exc.response["Error"]["Code"]
        return {"exists": False, "bucket": bucket, "key": key, "error_code": code}


async def aws_s3_list_objects(context, args: dict, s3_client) -> dict[str, Any]:
    bucket = _bucket(context, args)
    prefix = args.get("prefix", "")
    try:
        resp = s3_client.list_objects_v2(Bucket=bucket, Prefix=prefix, MaxKeys=50)
        keys = [obj["Key"] for obj in resp.get("Contents", [])]
        return {"bucket": bucket, "prefix": prefix, "keys": keys, "count": len(keys)}
    except ClientError as exc:
        return {"bucket": bucket, "error": str(exc), "keys": []}


async def aws_s3_head_bucket(context, args: dict, s3_client) -> dict[str, Any]:
    bucket = _bucket(context, args)
    try:
        s3_client.head_bucket(Bucket=bucket)
        return {"bucket": bucket, "exists": True, "accessible": True}
    except ClientError as exc:
        return {
            "bucket": bucket,
            "exists": False,
            "accessible": False,
            "error_code": exc.response["Error"]["Code"],
        }
