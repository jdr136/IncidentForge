"""
Provider tool-name encoding.

OpenAI's function-calling API requires tool names to match ^[a-zA-Z0-9_-]+$,
so our dotted names (k8s.list_pods, aws.s3.head_bucket) must be encoded before
they are sent to the model, and decoded when the model calls them.

Both providers use the same encoding so behaviour stays consistent.
"""
from __future__ import annotations

_ALLOWED = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
)


def encode_tool_name(name: str) -> str:
    """Encode a dotted tool name into an OpenAI/Anthropic-compatible name."""
    encoded = "".join(ch if ch in _ALLOWED else f"_{ord(ch):x}_" for ch in name)
    return encoded or "tool"


def decode_tool_name(encoded: str, known_names: list[str]) -> str:
    """Map an encoded name from the model back to its original tool name."""
    for name in known_names:
        if encode_tool_name(name) == encoded:
            return name
    return encoded
