"""FastAPI application factory."""

from __future__ import annotations

from fastapi import FastAPI

from app.api import router as collision_router


def create_app() -> FastAPI:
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


app = create_app()

