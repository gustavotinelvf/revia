from __future__ import annotations

from fastapi import FastAPI

from app.api.error_handlers import register_exception_handlers
from app.api.routes import geographic_router, health_router, optimizations_router
from app.config.settings import Settings, get_settings


def create_app(settings: Settings) -> FastAPI:
    application = FastAPI(
        title=settings.app_name,
        description=settings.app_description,
        version=settings.app_version,
        debug=settings.debug,
    )
    application.state.settings = settings

    register_exception_handlers(application)

    @application.get("/")
    def root() -> dict[str, str]:
        return {
            "message": "Welcome to ReVia API",
            "status": "running",
        }

    application.include_router(health_router)
    application.include_router(optimizations_router)
    application.include_router(geographic_router)

    return application


app = create_app(get_settings())
