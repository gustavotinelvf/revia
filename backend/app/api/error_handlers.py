from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app.application.geographic_models import UnreachableLocationsError
from app.domain.exceptions import DomainValidationError
from app.geographic.exceptions import GeographicErrorCode, GeographicProviderError
from app.optimization.exceptions import SolverExecutionError

_GEOGRAPHIC_ERROR_HTTP_MAP: Final[Mapping[GeographicErrorCode, tuple[int, str]]] = (
    MappingProxyType(
        {
            GeographicErrorCode.NO_ROUTABLE_SEGMENT: (
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "The provided coordinate could not be matched to a routable road segment.",
            ),
            GeographicErrorCode.NO_ROUTE: (
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "No routable road path exists between the requested waypoints.",
            ),
            GeographicErrorCode.PROVIDER_TIMEOUT: (
                status.HTTP_504_GATEWAY_TIMEOUT,
                "The geographic service timed out while processing the request.",
            ),
            GeographicErrorCode.PROVIDER_UNCONFIGURED: (
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "The requested geographic provider is not configured on the server.",
            ),
            GeographicErrorCode.PROVIDER_RATE_LIMITED: (
                status.HTTP_429_TOO_MANY_REQUESTS,
                "The external geographic provider rate limit was exceeded.",
            ),
            GeographicErrorCode.PROVIDER_UNAVAILABLE: (
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "The geographic service is temporarily unavailable.",
            ),
            GeographicErrorCode.PROVIDER_AUTH_FAILED: (
                status.HTTP_502_BAD_GATEWAY,
                "Authentication with the external geographic provider failed.",
            ),
            GeographicErrorCode.INVALID_RESPONSE: (
                status.HTTP_502_BAD_GATEWAY,
                "The geographic service returned an invalid response.",
            ),
            GeographicErrorCode.PROVIDER_ERROR: (
                status.HTTP_502_BAD_GATEWAY,
                "The external geographic provider failed to process the request.",
            ),
        }
    )
)


def _handle_domain_validation_error(
    _request: Request,
    exc: Exception,
) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={
            "error": "domain_validation_error",
            "detail": str(exc),
        },
    )


def _handle_unreachable_locations_error(
    _request: Request,
    exc: Exception,
) -> JSONResponse:
    unreachable_pairs = (
        [
            {
                "origin_id": pair.origin_id,
                "destination_id": pair.destination_id,
                "origin_index": pair.origin_index,
                "destination_index": pair.destination_index,
            }
            for pair in exc.unreachable_pairs
        ]
        if isinstance(exc, UnreachableLocationsError)
        else []
    )
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={
            "error": "unreachable_matrix_pairs",
            "detail": str(exc),
            "unreachable_pairs": unreachable_pairs,
        },
    )


def _handle_geographic_provider_error(
    _request: Request,
    exc: Exception,
) -> JSONResponse:
    error_code = (
        exc.error_code
        if isinstance(exc, GeographicProviderError)
        else GeographicErrorCode.PROVIDER_ERROR
    )
    status_code, safe_detail = _GEOGRAPHIC_ERROR_HTTP_MAP.get(
        error_code,
        (
            status.HTTP_502_BAD_GATEWAY,
            "The external geographic provider failed to process the request.",
        ),
    )
    return JSONResponse(
        status_code=status_code,
        content={
            "error": error_code.value,
            "detail": safe_detail,
        },
    )


def _handle_solver_execution_error(
    _request: Request,
    _exc: Exception,
) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": "solver_execution_error",
            "detail": "An internal error occurred while executing the optimization solver.",
        },
    )


def register_exception_handlers(application: FastAPI) -> None:
    """Register domain, geographic, and solver exception handlers on the FastAPI app."""
    application.add_exception_handler(
        DomainValidationError,
        _handle_domain_validation_error,
    )
    application.add_exception_handler(
        UnreachableLocationsError,
        _handle_unreachable_locations_error,
    )
    application.add_exception_handler(
        GeographicProviderError,
        _handle_geographic_provider_error,
    )
    application.add_exception_handler(
        SolverExecutionError,
        _handle_solver_execution_error,
    )
