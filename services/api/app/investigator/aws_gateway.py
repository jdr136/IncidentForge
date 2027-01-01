"""
AWSToolGateway — implements the ToolGateway Protocol for AWS Emulator.

Wraps the read-only S3 tool executions with the same safety model as the
Kubernetes gateway: allowlist validation, evidence persistence, and size limits.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
from datetime import UTC, datetime
from typing import Any

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", ".."))
from app.investigator.gateway import MAX_PAYLOAD_BYTES
from app.investigator.tools.aws_s3 import (
    aws_s3_head_bucket,
    aws_s3_head_object,
    aws_s3_list_objects,
)
from app.investigator.tools.registry import AWS_TOOLS, TOOLS_BY_NAME
from app.persistence.evidence_repository import EvidenceRepository
from contracts.types import EvidenceItem, RunContext, ToolDefinition

logger = logging.getLogger(__name__)

_AWS_TOOL_FUNCTIONS = {
    "aws.s3.head_object": aws_s3_head_object,
    "aws.s3.list_objects": aws_s3_list_objects,
    "aws.s3.head_bucket": aws_s3_head_bucket,
}


class AWSToolGateway:
    """ToolGateway implementation for AWS Emulator environments."""

    def __init__(self, s3_client) -> None:
        self._s3 = s3_client
        self._evidence_repo = EvidenceRepository()

    def check_live(self) -> None:
        """Raise unless the emulator answers an authenticated call from this gateway's client."""
        self._s3.list_buckets()

    async def call(
        self,
        context: RunContext,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> EvidenceItem:
        from app.investigator.gateway import ToolPolicyDenied

        if tool_name not in TOOLS_BY_NAME:
            raise ToolPolicyDenied(f"Unknown tool: '{tool_name}'")
        if tool_name not in _AWS_TOOL_FUNCTIONS:
            raise ToolPolicyDenied(f"Tool '{tool_name}' not available in aws environment")

        # Bucket allowlist enforcement
        if context.allowed_buckets:
            bucket = arguments.get("bucket")
            if bucket and bucket not in context.allowed_buckets:
                raise ToolPolicyDenied(
                    f"Bucket '{bucket}' is not in the allowed list for this run. "
                    f"Allowed: {context.allowed_buckets}"
                )

        try:
            fn = _AWS_TOOL_FUNCTIONS[tool_name]
            raw_payload = await fn(context, arguments, self._s3)
        except ToolPolicyDenied:
            raise
        except Exception as exc:
            logger.warning("Tool %s execution error: %s", tool_name, exc)
            raw_payload = {"error": str(exc), "tool": tool_name}

        # Truncate if payload exceeds the size cap (same policy as k8s gateway)
        truncated = False
        raw_bytes = json.dumps(raw_payload, sort_keys=True).encode()
        if len(raw_bytes) > MAX_PAYLOAD_BYTES:
            payload = {
                "_truncated": True,
                "_note": f"Payload exceeded {MAX_PAYLOAD_BYTES // 1024} KiB limit and was dropped.",
            }
            truncated = True
        else:
            payload = raw_payload
        seq = await self._evidence_repo.next_seq(context.run_id)
        evidence_id = f"ev_{context.run_short_id}_{seq:04d}"
        sha256 = hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode()
        ).hexdigest()

        item = EvidenceItem(
            evidence_id=evidence_id,
            run_id=context.run_id,
            tool_name=tool_name,
            captured_at=datetime.now(UTC),
            payload=payload,
            sha256=sha256,
            truncated=truncated,
        )
        await self._evidence_repo.save(item)
        return item

    def available_tools(self, context: RunContext) -> list[ToolDefinition]:
        return list(AWS_TOOLS)
