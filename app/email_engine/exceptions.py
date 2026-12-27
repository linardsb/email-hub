"""Feature-specific exceptions for email engine."""

from app.core.exceptions import AppError, DomainValidationError, ServiceUnavailableError


class BuildFailedError(AppError):
    """Raised when an email build fails."""


class BuildServiceUnavailableError(ServiceUnavailableError):
    """Raised when the Maizzle builder sidecar is unreachable."""


class CSSCompilationError(AppError):
    """Raised when CSS compilation fails."""


class UnknownTargetClientError(DomainValidationError):
    """Raised when a CSS compiler target is not a client id in the ontology."""


class SchemaInjectionError(AppError):
    """Raised when schema.org markup injection fails."""
