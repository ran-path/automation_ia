from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class AIInput(BaseModel):
    source: str
    description: str
    format: Optional[str] = None
    conditional: Optional[str] = None


class AIOutput(BaseModel):
    artifact_name: str
    description: str
    format: str
    pipes_to: list[str] = Field(default_factory=list)


class RequiredInputPointer(BaseModel):
    model_config = ConfigDict(extra="ignore")

    dependency_status: str
    input_id: Optional[str] = None
    input_ref: Optional[str] = None
    source: Optional[str] = None
    description: Optional[str] = None
    format: Optional[str] = None
    conditional: Optional[str] = None
    required_for: Optional[str] = None
    input_inventory_gap: bool = False
    runtime_action: Optional[str] = None
    prior_atomic_task_ids: list[str] = Field(default_factory=list)
    required_input_description: Optional[str] = None
    required_input_type: Optional[str] = None
    artifact_name: Optional[str] = None
    producer_subtask_id: Optional[str] = None
    artifact_ref: Optional[str] = None


class AtomicTask(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    task: str
    inferred: bool = False
    required_input_pointers: list[RequiredInputPointer] = Field(default_factory=list)


class Subtask(BaseModel):
    model_config = ConfigDict(extra="ignore")

    subtask_id: str
    subtask_name: str
    delegated_to: Literal["AI", "Human"]
    ai_action: Optional[str] = None
    human_action: Optional[str] = None
    risk_flags: list[str] = Field(default_factory=list)
    output_artifact: Optional[str] = None
    ai_inputs: list[AIInput] = Field(default_factory=list)
    ai_output: Optional[AIOutput] = None
    atomic_tasks: list[AtomicTask] = Field(default_factory=list)


class Activity(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    name: str
    domain: Optional[str] = None
    standards: Optional[str] = None
    subtasks: list[Subtask]


class CompiledStep(BaseModel):
    prompt_step: int
    cognitive_mode: str | list[str]
    merged_subtasks: list[str]
    human_checkpoint_after: bool


class AtomicCompiledStep(BaseModel):
    """A single step in an atomic-task-level compiled chain."""

    prompt_step: int
    parent_subtask_id: str
    atomic_task_ids: list[str]
    cognitive_mode: str | list[str]
    has_blocked_tasks: bool = False
    human_checkpoint_after: bool = False


class AtomicCompiledChain(BaseModel):
    """Compilation result when splitting by atomic_tasks."""

    activity_id: str
    activity_name: str
    topological_order: list[str]
    blocked_tasks: list[dict[str, Any]]
    compiled_chain: list[AtomicCompiledStep]


class CompiledChain(BaseModel):
    activity_id: str
    activity_name: str
    topological_order: list[str]
    conditional_edges_requiring_iteration_design: list[dict[str, Any]]
    compiled_chain: list[CompiledStep]


# Either compilation granularity. Used by stage3_writer/pipeline so downstream
# code can accept "a compiled chain" without caring which level it came from.
AnyCompiledChain = CompiledChain | AtomicCompiledChain


class WrittenPrompt(BaseModel):
    prompt_step: int
    injected_context_keys: list[str]
    output_schema_name: str
    prompt_text: str


class GateResult(BaseModel):
    passed: bool
    stage: str
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class GenericArtifact(BaseModel):
    """Fallback structured response schema for v1 prompt execution."""

    summary: str
    details: dict[str, Any] = Field(default_factory=dict)
    input_inventory_gap: bool = False


SCHEMA_REGISTRY: dict[str, type[BaseModel]] = {
    "GenericArtifact": GenericArtifact,
}


def get_registered_schema(name: str) -> type[BaseModel]:
    try:
        return SCHEMA_REGISTRY[name]
    except KeyError as exc:
        raise KeyError(f"Unknown output schema '{name}'. Registered schemas: {sorted(SCHEMA_REGISTRY)}") from exc
