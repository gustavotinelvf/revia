from __future__ import annotations


class DomainValidationError(ValueError):
    """Raised when a domain object or HVRP contract violates a structural invariant."""