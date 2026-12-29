"""Domain exception hierarchy for PRALAYA-X."""


class PralayaError(Exception):
    """Base application exception."""

    status_code: int = 500
    error_code: str = "internal_error"

    def __init__(self, message: str, *, error_code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if error_code:
            self.error_code = error_code


class ValidationError(PralayaError):
    """Input or domain validation error."""

    status_code = 422
    error_code = "validation_error"


class AuthenticationError(PralayaError):
    """Authentication failure."""

    status_code = 401
    error_code = "authentication_failed"


class AuthorizationError(PralayaError):
    """Permission or role boundary violation."""

    status_code = 403
    error_code = "forbidden"


class ResourceNotFoundError(PralayaError):
    """Requested resource does not exist."""

    status_code = 404
    error_code = "not_found"


class ConflictError(PralayaError):
    """State transition or workflow conflict."""

    status_code = 409
    error_code = "conflict"
