"""Verify the integration tests skip cleanly when the cluster is unavailable."""
from __future__ import annotations

from tests.integration.conftest import _kind_cluster_available


def test_kind_cluster_check_returns_bool():
    """Must return a bool without raising, regardless of cluster state."""
    result = _kind_cluster_available()
    assert isinstance(result, bool)
