from app.core.config import get_settings
from app.middleware.request_timing import RequestTimingMiddleware
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware


def register_middlewares(app: FastAPI) -> None:
    settings = get_settings()

    # CORS: credentials are enabled, so origins MUST be an explicit allow-list
    # (a wildcard "*" with credentials is invalid and a security hole). The list
    # is configured via the CORS_ORIGINS env var (see app.core.config).
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    if not any(m.cls is RequestTimingMiddleware for m in app.user_middleware):
        app.add_middleware(RequestTimingMiddleware)
