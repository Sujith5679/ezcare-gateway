"""Typed, provider-neutral chat inputs and deployment policy."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import Field, JsonValue, model_validator

from .models import ContractModel, Usage

Capability = Literal["text", "schema", "tools", "vision"]
ProviderName = Literal["groq", "ollama"]
Privacy = Literal["public", "private"]


class Function(ContractModel):
    name: str = Field(pattern=r"^[A-Za-z0-9_]{1,64}$")
    arguments: str = Field(max_length=1600)


class ToolCall(ContractModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    type: Literal["function"] = "function"
    function: Function


class ChatMessage(ContractModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str = Field(max_length=32_768)
    tool_calls: list[ToolCall] = Field(default_factory=list, max_length=4)
    tool_call_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,128}$")
    images: list[str] = Field(default_factory=list, max_length=1)

    @model_validator(mode="after")
    def message_shape(self) -> "ChatMessage":
        if (
            (self.tool_calls and self.role != "assistant")
            or ((self.tool_call_id is not None) != (self.role == "tool"))
            or (self.images and self.role != "user")
            or any(len(image) > 2_800_000 for image in self.images)
        ):
            raise ValueError("Invalid chat message shape.")
        return self


class ToolDefinition(ContractModel):
    name: str = Field(pattern=r"^[A-Za-z0-9_]{1,64}$")
    description: str = Field(default="", max_length=1000)
    parameters: dict[str, JsonValue]


class ChatTool(ContractModel):
    type: Literal["function"] = "function"
    function: ToolDefinition


class ChatRequest(ContractModel):
    task: str = Field(pattern=r"^[a-z_]{1,40}$")
    actor: str = Field(min_length=1, max_length=128)
    privacy: Privacy = "private"
    messages: list[ChatMessage] = Field(min_length=1, max_length=32)
    tools: list[ChatTool] = Field(default_factory=list, max_length=16)
    response_schema: dict[str, JsonValue] | None = None
    max_output_tokens: int | None = Field(default=None, ge=1)
    domain_followup: bool = False


class ChatModel(ContractModel):
    provider: ProviderName
    model_id: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,127}$")
    capabilities: list[Capability] = Field(min_length=1, max_length=4)
    max_input_tokens: int = Field(default=8192, ge=256, le=131072)
    max_output_tokens: int = Field(default=800, ge=64, le=8192)
    context_size: int = Field(default=4096, ge=1024, le=131072)
    cpu_only: bool = False


class TaskRoute(ContractModel):
    models: list[str] = Field(min_length=1, max_length=3)
    timeout_seconds: float = Field(default=24, ge=1, le=90)
    max_retries: int = Field(default=0, ge=0, le=2)
    private_only: bool = False


class ChatLimits(ContractModel):
    per_actor_minute: int = Field(default=36, ge=1, le=1000)
    per_provider_minute: int = Field(default=72, ge=1, le=5000)
    global_concurrency: int = Field(default=6, ge=1, le=64)
    provider_concurrency: int = Field(default=3, ge=1, le=32)
    circuit_failures: int = Field(default=3, ge=1, le=20)
    circuit_seconds: float = Field(default=20, ge=1, le=300)


@dataclass(frozen=True)
class ChatReply:
    message: ChatMessage
    provider: ProviderName
    model_id: str
    usage: Usage


Progress = Callable[[str], None]
