"""Public API for the in-process EzCare Gateway."""

from .config import GatewaySettings
from .errors import ConfigurationError, ErrorCode
from .gateway import Gateway, RequestHook, ResponseHook
from .groq_provider import GroqProvider
from .models import (
    CONTRACT_VERSION,
    ErrorResponse,
    GatewayRequest,
    GatewayResponse,
    SuccessResponse,
)
from .provider import Provider, ProviderCall, ProviderFailure, ProviderResult

__all__ = [
    "CONTRACT_VERSION",
    "ConfigurationError",
    "ErrorCode",
    "ErrorResponse",
    "Gateway",
    "GatewayRequest",
    "GatewayResponse",
    "GatewaySettings",
    "GroqProvider",
    "Provider",
    "ProviderCall",
    "ProviderFailure",
    "ProviderResult",
    "RequestHook",
    "ResponseHook",
    "SuccessResponse",
]
