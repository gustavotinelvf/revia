from fastapi import FastAPI

from app.config.settings import Settings, get_settings


def create_app(settings: Settings) -> FastAPI:
    application = FastAPI(
        title=settings.app_name,
        description=settings.app_description,
        version=settings.app_version,
        debug=settings.debug,
    )

    @application.get("/")
    def root() -> dict[str, str]:
        return {
            "message": "Welcome to ReVia API",
            "status": "running",
        }

    @application.get("/health")
    def health_check() -> dict[str, str]:
        return {"status": "healthy"}

    return application


app = create_app(get_settings())