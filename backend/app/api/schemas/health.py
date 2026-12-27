from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Availability status returned by GET /health."""

    status: Literal["healthy"] = "healthy"
