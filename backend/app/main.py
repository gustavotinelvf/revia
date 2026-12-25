
from fastapi import FastAPI

from app.config.settings import get_settings

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    description=settings.app_description,
    version=settings.app_version,
)


@app.get("/")
def root():
    return {
        "message": "Welcome to ReVia API",
        "status": "running",
    }


@app.get("/health")
def health_check():
    return {"status": "healthy"}
