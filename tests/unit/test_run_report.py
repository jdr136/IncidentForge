"""Tests for the Markdown run report endpoint and generator."""
from __future__ import annotations

import os
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services" / "api"))
os.environ.setdefault("DB_PATH", "/tmp/test_run_report.db")

from app.api.run_report import render_run_markdown
from app.persistence.models import RunRecord

from contracts.types import RunStatus


def _make_run() -> RunRecord:
    return RunRecord(
        id="run_reporttest",
        scenario_id="aws-s3-missing-object",
        scenario_version=1,
        provider="anthropic",
        model="claude-3-5-sonnet-20241022",
        seed=None,
        temperature=0.0,
        status=RunStatus.FAILED,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        error_code="INTERNAL_ERROR",
        environment_versions={},
    )


async def test_report_contains_run_metadata(tmp_db):
    md = await render_run_markdown(_make_run())
    assert "run_reporttest" in md
    assert "aws-s3-missing-object" in md
    assert "anthropic" in md
    assert "INTERNAL_ERROR" in md


async def test_report_never_contains_private_fields(tmp_db):
    md = await render_run_markdown(_make_run())
    for forbidden in (
        "private_expected", "allowed_root_cause_ids", "allowed_remediations",
        "post_fix_checks", "baseline_checks", "manifestation_checks",
    ):
        assert forbidden not in md


async def test_report_endpoint_404(tmp_db):
    from httpx import ASGITransport, AsyncClient
    from main import app

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.get("/api/v1/runs/does-not-exist/report.md")
    assert res.status_code == 404


async def test_report_endpoint_existing_run(tmp_db):
    from app.persistence.run_repository import RunRepository
    from httpx import ASGITransport, AsyncClient
    from main import app

    run = _make_run()
    await RunRepository().create(run)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.get(f"/api/v1/runs/{run.id}/report.md")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/markdown")
    assert "IncidentForge Run Report" in res.text
