"""Public API for the in-process EzCare Gateway."""

from .chat_contract import ChatLimits, ChatMessage, ChatModel, ChatReply, ChatRequest, TaskRoute
from .chat_gateway import ChatGateway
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
from .ollama_provider import OllamaProvider
from .provider import Provider, ProviderCall, ProviderFailure, ProviderResult

__all__ = [
    "ChatGateway",
    "ChatLimits",
    "ChatMessage",
    "ChatModel",
    "ChatReply",
    "ChatRequest",
    "TaskRoute",
    "CONTRACT_VERSION",
    "ConfigurationError",
    "ErrorCode",
    "ErrorResponse",
    "Gateway",
    "GatewayRequest",
    "GatewayResponse",
    "GatewaySettings",
    "GroqProvider",
    "OllamaProvider",
    "Provider",
    "ProviderCall",
    "ProviderFailure",
    "ProviderResult",
    "RequestHook",
    "ResponseHook",
    "SuccessResponse",
]
