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


class LocationNeededError(ValidationError):
    """The report is clear but nobody knows where it is; never guess a place."""

    error_code = "location_needed"

    def __init__(self, unknown_place: str | None = None, *, outside_state: bool = False) -> None:
        self.unknown_place = unknown_place
        self.outside_state = outside_state
        found = f"Could not find {unknown_place} on the map. " if unknown_place else ""
        if outside_state:
            found = f"{unknown_place} is not in Andhra Pradesh. "
        super().__init__(f"{found}Where is this? Say or type the town or area.")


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
