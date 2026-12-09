"""FastAPI application factory."""

from __future__ import annotations

from fastapi import FastAPI

from app.api import router as collision_router
from app.config import ConfigError, EXIT_CONFIG, load_settings


def create_app() -> FastAPI:
    # Fail at import time rather than on the first request: a missing
    # PHONE_HASH_SALT must stop the process, never default silently.
    load_settings()
    app = FastAPI(
        title="Collision Check Service",
        version="1.0.0",
        description="Duplicate-lead (撞单) detection for the membership-space CRM.",
    )
    app.include_router(collision_router)

    @app.get("/healthz", tags=["ops"])
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


try:
    app = create_app()
except ConfigError as exc:  # pragma: no cover - process boundary
    import sys

    print(f"startup refused: {exc}", file=sys.stderr)
    raise SystemExit(EXIT_CONFIG) from exc

