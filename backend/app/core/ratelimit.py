"""Application rate limiting (slowapi).

Exposes a single shared ``limiter`` (keyed by client IP) plus the app-wide
default limit and the strict per-endpoint limits for the auth routes.

Usage / cross-session notes:
- ``app.main`` registers this limiter on the app, installs slowapi's
  ``_rate_limit_exceeded_handler`` (returns HTTP 429), and adds
  ``SlowAPIMiddleware`` so the app-wide ``DEFAULT_LIMITS`` apply everywhere.
- Other sessions can throttle their own endpoints by importing ``limiter`` and
  decorating the route, e.g.::

      from app.core.ratelimit import limiter

      @router.post("/chat/...")
      @limiter.limit("30/minute")
      async def chat(request: Request, ...):
          ...

  Note: slowapi requires the decorated endpoint to take a ``request: Request``
  (or a ``Response``) parameter so it can read the client IP.
"""

from slowapi import Limiter
from slowapi.util import get_remote_address

# App-wide default: lenient, just a safety net against runaway clients. Applied
# to every route via SlowAPIMiddleware (see app.main).
DEFAULT_LIMITS: list[str] = ["200/minute"]

# Strict limits for the abuse-prone auth endpoints (per client IP).
LOGIN_RATE_LIMIT = "10/minute"
REGISTER_RATE_LIMIT = "5/minute"
# Password-reset request/confirm endpoints (per client IP). Kept in line with
# registration to curb token-guessing and reset-email spamming.
PASSWORD_RESET_RATE_LIMIT = "5/minute"

# LLM-cost endpoints (per client IP). These hit the user's Gemini quota and cost
# real money/latency, so they get their own limits distinct from the lenient
# app-wide default. Chat/page-chat are interactive (allow a steady cadence);
# study generations are heavier batch jobs (much tighter hourly cap).
CHAT_RATE_LIMIT = "30/minute"
STUDY_GENERATION_RATE_LIMIT = "10/hour"

# Shared limiter, keyed by remote address. Import this to decorate endpoints.
limiter = Limiter(key_func=get_remote_address, default_limits=DEFAULT_LIMITS)
