"""Provider-neutral preparation, result, and failure interfaces."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

from .config import GatewaySettings
from .errors import ErrorCode
from .models import GatewayRequest


@dataclass(frozen=True)
class ProviderResult:
    output: object
    input_tokens: int | None = None
    output_tokens: int | None = None


class ProviderFailure(Exception):
    def __init__(
        self,
        code: ErrorCode,
        *,
        transient: bool = False,
        retry_after: float | None = None,
        output_delivered: bool = False,
    ) -> None:
        super().__init__(code.value)
        self.code = code
        self.transient = transient
        self.retry_after = retry_after
        self.output_delivered = output_delivered


ProviderCall = Callable[[float], Awaitable[ProviderResult]]


class Provider(Protocol):
    name: str

    def prepare(self, request: GatewayRequest, settings: GatewaySettings) -> ProviderCall:
        """Validate and assemble locally, then return a one-attempt async call.

        Preparation must be free of network I/O and other side effects. Apply the
        approximate input budget to the assembled request and pass the output cap to
        the provider. The returned call receives the remaining deadline in seconds.
        The implementation must avoid its own retry, fallback, and tool execution.
        """
        ...
