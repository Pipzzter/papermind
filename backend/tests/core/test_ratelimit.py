"""Rate-limit configuration + enforcement (app.core.ratelimit).

The suite-wide autouse fixture disables the limiter to avoid cross-test 429s;
these tests explicitly re-enable it (and reset its in-memory counters) so the
strict ``/auth/register`` limit can be observed deterministically.
"""

import pytest
from app.core import ratelimit
from fastapi import status

pytestmark = pytest.mark.asyncio


def test_limiter_config_values():
    # Auth limits are strict; the app-wide default is lenient.
    assert ratelimit.REGISTER_RATE_LIMIT == "5/minute"
    assert ratelimit.LOGIN_RATE_LIMIT == "10/minute"
    assert ratelimit.DEFAULT_LIMITS == ["200/minute"]
    assert ratelimit.limiter is not None


@pytest.fixture()
def enabled_limiter():
    """Enable + reset the shared limiter for the duration of a test."""
    ratelimit.limiter.reset()
    previous = ratelimit.limiter.enabled
    ratelimit.limiter.enabled = True
    try:
        yield ratelimit.limiter
    finally:
        ratelimit.limiter.enabled = previous
        ratelimit.limiter.reset()


async def test_register_endpoint_rate_limited(api_client, enabled_limiter):
    """The 6th registration within the window is rejected with 429."""
    last_status = None
    for i in range(6):
        resp = await api_client.post(
            "/api/v1/auth/register",
            json={
                "email": f"rl{i}@example.com",
                "password": "secretpw",
                "full_name": "RL",
            },
        )
        last_status = resp.status_code

    assert last_status == status.HTTP_429_TOO_MANY_REQUESTS
