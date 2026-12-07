"""Sandbox protocol: abstracts widget compilation and rendering.

The sandbox service receives TSX source, compiles it via esbuild,
renders it in Chromium with specified parameters, and returns
screenshots and console errors for the judge model to evaluate.
"""

from typing import Protocol

from src.app.contracts.sandbox.run import SandboxRunRequest, SandboxRunResult


class Sandbox(Protocol):
    """Protocol for sandbox widget execution.

    Implementations:
    - HttpSandboxClient: real HTTP client to sandbox service
    - FakeSandbox: test double with pre-configured responses

    The protocol ensures that both production and test code use
    the same signature and type guarantees.
    """

    async def run(self, request: SandboxRunRequest) -> SandboxRunResult:
        """Compile and render the widget in an isolated environment.

        Args:
            request: The sandbox execution request with TSX source,
                parameter sets, mode, and viewport configuration.

        Returns:
            SandboxRunResult with compilation status, compiled JS (if any),
            console errors, screenshots, and timings.

        Raises:
            SandboxInvalidRequestError: If the request cannot be encoded or is rejected by the service.
            SandboxUnavailableError: If the sandbox service is unreachable.
            SandboxTimeoutError: If execution exceeds the timeout limit.
        """
        ...

    async def close(self) -> None:
        """Release resources owned by the sandbox client."""
        ...
