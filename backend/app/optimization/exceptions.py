from __future__ import annotations


class SolverExecutionError(RuntimeError):
    """Raised when an optimization solver fails due to a technical execution error."""