from unittest.mock import AsyncMock, Mock

import pytest
from app.services.health import HealthService
from sqlalchemy.exc import OperationalError

pytestmark = pytest.mark.asyncio


async def test_health_status_contains_expected_keys(monkeypatch):
    class _FakeDatetime:
        @staticmethod
        def now(_timezone):
            return "2024-01-01T00:00:00Z"

    monkeypatch.setattr("app.services.health.datetime", _FakeDatetime)

    result = await HealthService.get_status()

    assert result["status"] == "ok"
    assert result["timestamp"] == "2024-01-01T00:00:00Z"
    # With no session supplied the DB check is skipped but still reported ok.
    assert result["database"] == "ok"


async def test_health_status_ok_when_db_reachable():
    session = Mock()
    session.execute = AsyncMock(return_value=None)

    result = await HealthService.get_status(session)

    assert result["status"] == "ok"
    assert result["database"] == "ok"
    session.execute.assert_awaited_once()


async def test_health_status_degraded_when_db_check_fails():
    session = Mock()
    session.execute = AsyncMock(
        side_effect=OperationalError("SELECT 1", params=None, orig=Exception("down"))
    )

    result = await HealthService.get_status(session)

    assert result["status"] == "degraded"
    assert result["database"] == "error"
