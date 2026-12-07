"""Pydantic models for the request and discriminated result contract."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from .errors import ERROR_MESSAGES, ErrorCode

CONTRACT_VERSION = "0.1"
NonEmptyText = Annotated[str, Field(min_length=1)]
TokenCount = Annotated[int, Field(ge=0)]


class ContractModel(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
        allow_inf_nan=False,
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class Message(ContractModel):
    role: Literal["system", "user", "assistant"]
    content: NonEmptyText


class ContextItem(ContractModel):
    id: NonEmptyText
    text: str


class GatewayRequest(ContractModel):
    contract_version: Literal["0.1"]
    request_id: NonEmptyText
    task: NonEmptyText
    messages: Annotated[list[Message], Field(min_length=1)]
    context: list[ContextItem] = Field(default_factory=list)
    output_schema: dict[str, JsonValue]

    @model_validator(mode="after")
    def check_context_ids(self) -> "GatewayRequest":
        if len({item.id for item in self.context}) != len(self.context):
            raise ValueError("Context IDs must be unique.")
        return self


class ModelInfo(ContractModel):
    provider: NonEmptyText
    model_id: NonEmptyText
    policy_version: NonEmptyText


class Usage(ContractModel):
    input_tokens: TokenCount | None
    output_tokens: TokenCount | None


class SuccessResponse(ContractModel):
    contract_version: Literal["0.1"] = CONTRACT_VERSION
    request_id: NonEmptyText
    status: Literal["ok"] = "ok"
    output: dict[str, JsonValue]
    model: ModelInfo
    usage: Usage


class ErrorDetails(ContractModel):
    code: ErrorCode
    message: str

    @model_validator(mode="after")
    def check_safe_message(self) -> "ErrorDetails":
        if self.message != ERROR_MESSAGES[self.code]:
            raise ValueError("The message must match the error code.")
        return self


class ErrorResponse(ContractModel):
    contract_version: Literal["0.1"] = CONTRACT_VERSION
    request_id: NonEmptyText | None
    status: Literal["error"] = "error"
    error: ErrorDetails

    @classmethod
    def from_code(cls, request_id: str | None, code: ErrorCode) -> "ErrorResponse":
        return cls(
            request_id=request_id,
            error=ErrorDetails(code=code, message=ERROR_MESSAGES[code]),
        )


GatewayResponse = Annotated[SuccessResponse | ErrorResponse, Field(discriminator="status")]
