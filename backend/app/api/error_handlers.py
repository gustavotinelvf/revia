from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app.domain.exceptions import DomainValidationError
from app.optimization.exceptions import SolverExecutionError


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
    """Register domain and solver exception handlers on the FastAPI app."""
    application.add_exception_handler(
        DomainValidationError,
        _handle_domain_validation_error,
    )
    application.add_exception_handler(
        SolverExecutionError,
        _handle_solver_execution_error,
    )
