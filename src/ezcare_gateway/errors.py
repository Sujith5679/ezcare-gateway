"""Stable error codes and safe messages for the public result."""

from enum import StrEnum


class ErrorCode(StrEnum):
    UNSUPPORTED_VERSION = "UNSUPPORTED_VERSION"
    INVALID_REQUEST = "INVALID_REQUEST"
    CONFIGURATION_ERROR = "CONFIGURATION_ERROR"
    POLICY_BLOCKED = "POLICY_BLOCKED"
    POLICY_ERROR = "POLICY_ERROR"
    PROVIDER_TIMEOUT = "PROVIDER_TIMEOUT"
    RATE_LIMITED = "RATE_LIMITED"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    PROVIDER_ERROR = "PROVIDER_ERROR"
    INVALID_OUTPUT = "INVALID_OUTPUT"


ERROR_MESSAGES = {
    ErrorCode.UNSUPPORTED_VERSION: "The gateway contract version is unsupported.",
    ErrorCode.INVALID_REQUEST: "The gateway request is invalid.",
    ErrorCode.CONFIGURATION_ERROR: "Gateway configuration or provider credentials are invalid.",
    ErrorCode.POLICY_BLOCKED: "A configured guardrail blocked the request or result.",
    ErrorCode.POLICY_ERROR: "A configured guardrail was unavailable or failed.",
    ErrorCode.PROVIDER_TIMEOUT: "The provider or overall gateway deadline elapsed.",
    ErrorCode.RATE_LIMITED: "The provider rate limit was reached.",
    ErrorCode.PROVIDER_UNAVAILABLE: "The provider is unavailable.",
    ErrorCode.PROVIDER_ERROR: "The provider could not complete the request.",
    ErrorCode.INVALID_OUTPUT: "The provider returned an invalid result.",
}


class ConfigurationError(ValueError):
    """The environment could not produce valid gateway settings."""

    def __init__(self) -> None:
        super().__init__(ERROR_MESSAGES[ErrorCode.CONFIGURATION_ERROR])
