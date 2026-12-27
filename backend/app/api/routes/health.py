from __future__ import annotations

from fastapi import APIRouter

from app.api.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    """Return application availability status without external dependency checks."""
    return HealthResponse(status="healthy")
