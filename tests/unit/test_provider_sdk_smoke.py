"""Regression tests for provider adapters against the real SDK signatures.

These tests catch argument mismatches (e.g. passing `temperature` to
Anthropic's Messages API) without making network calls. They mock the
client method but verify the call signature matches the installed SDK.
"""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

from anthropic import AsyncAnthropic
from openai import AsyncOpenAI

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


class TestAnthropicAdapterSignatures:
    def test_messages_create_does_not_accept_temperature(self):
        """
        The Anthropic Messages API does not accept `temperature`.
        If this ever changes, the adapter may pass it — but today it must not.
        """
        client = AsyncAnthropic(api_key="test")
        params = inspect.signature(client.messages.create).parameters
        assert "temperature" not in params

    def test_adapter_calls_messages_create_with_supported_kwargs(self):
        """
        Every keyword passed to messages.create by AnthropicProviderAdapter
        must be accepted by the installed SDK signature.
        """
        import ast

        from app.investigator.providers import anthropic_adapter

        source = Path(anthropic_adapter.__file__).read_text()
        tree = ast.parse(source)
        client = AsyncAnthropic(api_key="test")
        params = inspect.signature(client.messages.create).parameters

        used_kwargs: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr == "create":
                    for kw in node.keywords:
                        if kw.arg:
                            used_kwargs.add(kw.arg)

        # Ignore kwargs we intentionally pass to other helpers.
        allowed = set(params) | {"model", "messages", "tools", "tool_choice"}
        unsupported = used_kwargs - allowed
        assert not unsupported, f"Unsupported Anthropic kwargs: {unsupported}"


class TestOpenAIAdapterSignatures:
    def test_chat_completions_create_accepts_used_kwargs(self):
        import ast

        from app.investigator.providers import openai_adapter

        source = Path(openai_adapter.__file__).read_text()
        tree = ast.parse(source)
        client = AsyncOpenAI(api_key="test")
        params = inspect.signature(client.chat.completions.create).parameters

        used_kwargs: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr == "create":
                    for kw in node.keywords:
                        if kw.arg:
                            used_kwargs.add(kw.arg)

        allowed = set(params)
        unsupported = used_kwargs - allowed
        assert not unsupported, f"Unsupported OpenAI kwargs: {unsupported}"


class TestProviderRegistry:
    def test_provider_adapter_constructors_accept_expected_args(self):
        """Ensure registry construction does not raise for any configured provider."""
        from app.investigator.providers.anthropic_adapter import AnthropicProviderAdapter
        from app.investigator.providers.openai_adapter import OpenAIProviderAdapter

        # Construction must not require network access.
        AnthropicProviderAdapter(model="claude-3-5-sonnet-20241022", api_key="test")
        OpenAIProviderAdapter(model="gpt-4o", api_key="test")
