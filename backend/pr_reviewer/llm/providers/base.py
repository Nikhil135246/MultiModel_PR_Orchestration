"""
Base provider abstraction layer.

All LLM providers implement BaseProvider. The orchestrator only interacts
through this interface — swapping or adding a provider never touches
orchestration code.
"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class LLMRequest:
    """Immutable request descriptor sent to any provider."""

    messages: list[dict]
    model: str
    temperature: float = 0.7
    max_tokens: int = 4096
    timeout: float = 60.0
    task_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    def with_model(self, model: str) -> "LLMRequest":
        """Return a shallow copy targeting a different model."""
        return LLMRequest(
            messages=list(self.messages),
            model=model,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            timeout=self.timeout,
            task_id=self.task_id,
        )


@dataclass
class LLMResponse:
    """Unified response envelope from any provider."""

    content: str
    provider: str
    model: str
    tokens_used: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    success: bool = True
    error: Optional[str] = None
    finish_reason: str = "stop"
    task_id: str = ""

    @staticmethod
    def from_error(provider: str, model: str, error: str, task_id: str = "") -> "LLMResponse":
        """Factory for error responses — keeps the pipeline flowing."""
        return LLMResponse(
            content="",
            provider=provider,
            model=model,
            success=False,
            error=error,
            task_id=task_id,
        )


class BaseProvider(ABC):
    """
    Abstract provider contract.

    Subclasses must implement:
      - complete()   — async chat completion
      - is_available() — health gate
      - supported_models() — model roster
    """

    name: str = "base"
    base_url: str = ""

    @abstractmethod
    async def complete(self, request: LLMRequest) -> LLMResponse:
        """Execute a chat completion request and return a unified response."""
        ...

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if the provider is configured and healthy."""
        ...

    @abstractmethod
    def supported_models(self) -> list[str]:
        """Return the list of models this provider instance can serve."""
        ...

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} name={self.name}>"
