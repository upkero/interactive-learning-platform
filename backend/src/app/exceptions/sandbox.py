"""Sandbox domain exceptions for service communication failures.

These exceptions distinguish between sandbox unavailability (network/transport)
and sandbox timeouts (execution exceeded limits). They are designed to allow
the resolver layer to degrade gracefully while keeping the CodeGenerator
retry loop clean of implementation details.
"""

from src.app.exceptions.base import BaseAppException


class SandboxError(BaseAppException):
    """Base exception for sandbox-related failures."""

    error_code = "sandbox_error"
    default_detail = "Sandbox execution failed."


class SandboxUnavailableError(SandboxError):
    """Sandbox service is unreachable or returned an HTTP error.

    Raised by HttpSandboxClient when:
    - Network connection fails (connection refused, DNS failure, etc.)
    - HTTP 5xx error from sandbox service
    - HTTP 503 "busy" after retry

    The resolver layer catches this and degrades to offline mode,
    using cached/compiled widgets without new execution.

    CodeGenerator should NOT catch this inside its retry loop because
    it represents an infrastructure failure, not a generated code failure.
    """

    status_code = 503
    public = False
    error_code = "sandbox_unavailable"
    default_detail = "Sandbox service is unavailable."

    def __init__(self, message: str | None = None, cause: Exception | None = None) -> None:
        """Initialize with optional message and cause.

        Args:
            message: Optional detail message. If None, uses default.
            cause: The underlying exception (network error, HTTP error).
        """
        detail = message if message is not None else self.default_detail
        super().__init__(detail)
        self.__cause__ = cause


class SandboxInvalidRequestError(SandboxError):
    """The request could not be encoded or was rejected by the sandbox schema."""

    status_code = 400
    public = False
    error_code = "sandbox_invalid_request"
    default_detail = "Sandbox request is invalid."


class SandboxTimeoutError(SandboxError):
    """Sandbox execution exceeded the 30-second timeout.

    Raised by HttpSandboxClient on an HTTP 504 from the sandbox or a
    client-side transport timeout.

    This indicates the widget took too long to render (possibly an
    infinite loop or extremely heavy computation). The resolver
    may fall back to cached results.

    CodeGenerator should NOT catch this inside its retry loop because
    it represents an execution limit, not a code quality issue.
    """

    status_code = 504
    public = False
    error_code = "sandbox_timeout"
    default_detail = "Sandbox execution timed out."

    def __init__(self, message: str | None = None) -> None:
        """Initialize with optional message."""
        detail = message if message is not None else self.default_detail
        super().__init__(detail)
