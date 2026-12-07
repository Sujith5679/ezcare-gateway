"""Environment-backed, non-secret gateway configuration."""

import os

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .errors import ConfigurationError
from .models import NonEmptyText


class GatewaySettings(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        hide_input_in_errors=True,
        revalidate_instances="always",
    )

    provider: NonEmptyText = "groq"
    model_id: NonEmptyText
    allowed_model_ids: frozenset[NonEmptyText] = Field(min_length=1)
    policy_version: NonEmptyText = "0.1"
    timeout_ms: int = Field(default=10_000, gt=0)
    max_input_tokens: int = Field(default=8192, gt=0)
    max_output_tokens: int = Field(default=512, gt=0)
    max_retries: int = Field(default=0, ge=0, le=2)
    require_request_hook: bool = False
    require_response_hook: bool = False

    @model_validator(mode="after")
    def check_model_allowlist(self) -> "GatewaySettings":
        if self.model_id not in self.allowed_model_ids:
            raise ValueError("The configured model is not allowlisted.")
        return self

    @classmethod
    def from_env(cls) -> "GatewaySettings":
        values = {
            field: os.environ[variable]
            for field, variable in {
                "model_id": "EZCARE_MODEL_ID",
                "policy_version": "EZCARE_POLICY_VERSION",
                "timeout_ms": "EZCARE_TIMEOUT_MS",
                "max_input_tokens": "EZCARE_MAX_INPUT_TOKENS",
                "max_output_tokens": "EZCARE_MAX_OUTPUT_TOKENS",
                "max_retries": "EZCARE_MAX_RETRIES",
                "require_request_hook": "EZCARE_REQUIRE_REQUEST_HOOK",
                "require_response_hook": "EZCARE_REQUIRE_RESPONSE_HOOK",
            }.items()
            if variable in os.environ
        }
        allowed = os.getenv("EZCARE_ALLOWED_MODEL_IDS", "")
        try:
            return cls.model_validate(
                {**values, "allowed_model_ids": [value.strip() for value in allowed.split(",")]}
            )
        except ValidationError:
            raise ConfigurationError() from None
