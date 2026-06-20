from __future__ import annotations

from typing import Any, Protocol

from pydantic import BaseModel

from audit_compiler.models import WrittenPrompt, get_registered_schema


class StructuredLLMClient(Protocol):
    def complete(self, prompt: str, response_format: type[BaseModel], context: dict[str, Any]) -> Any:
        ...


class DryRunStructuredClient:
    """Local structured-output client for deterministic CLI/test execution."""

    def complete(self, prompt: str, response_format: type[BaseModel], context: dict[str, Any]) -> Any:
        return response_format(
            summary="Dry-run structured response.",
            details={"prompt_text": prompt, "available_context_keys": sorted(context)},
            input_inventory_gap=False,
        )


class AIExecutor:
    def __init__(self, client: StructuredLLMClient | None = None) -> None:
        self.client = client or DryRunStructuredClient()
        self.memory: dict[str, Any] = {}

    def execute(self, prompt: WrittenPrompt) -> Any:
        schema = get_registered_schema(prompt.output_schema_name)
        context = {key: self.memory[key] for key in prompt.injected_context_keys if key in self.memory}
        return self.client.complete(prompt.prompt_text, response_format=schema, context=context)

    def write_memory(self, key: str, value: Any) -> None:
        self.memory[key] = value

