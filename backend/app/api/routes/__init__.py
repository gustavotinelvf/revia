from __future__ import annotations

from app.api.routes.geographic import router as geographic_router
from app.api.routes.health import router as health_router
from app.api.routes.optimizations import router as optimizations_router

__all__ = ["geographic_router", "health_router", "optimizations_router"]
