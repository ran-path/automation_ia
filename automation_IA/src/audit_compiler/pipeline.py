from __future__ import annotations

from typing import Any

from audit_compiler.executor import AIExecutor
from audit_compiler.gate_a_schema import validate_stage1_output
from audit_compiler.gate_b_conformance import validate_prompts
from audit_compiler.gate_c_output import validate_executor_output
from audit_compiler.models import Activity
from audit_compiler.stage1_author import ActivityAuthor
from audit_compiler.stage2_chain import compile_chain, compile_atomic_chain
from audit_compiler.stage3_writer import PromptWriter


class PipelineHalt(RuntimeError):
    pass


def _raise_on_gate_failure(stage: str, errors: list[str]) -> None:
    raise PipelineHalt(f"{stage} failed: " + "; ".join(errors))


def compile_and_run(
    raw_activity_text: str,
    context: str | None = None,
    atomic: bool = False,
    stage3_only: bool = False,
) -> dict[str, Any]:
    author = ActivityAuthor()
    raw_activity = author.author(raw_activity_text, context=context)

    gate_a = validate_stage1_output(raw_activity)
    if not gate_a.passed:
        _raise_on_gate_failure(gate_a.stage, gate_a.errors)
    activity = Activity.model_validate(raw_activity)

    chain = compile_atomic_chain(activity) if atomic else compile_chain(activity)

    prompts = PromptWriter().write(activity, chain)
    gate_b = validate_prompts(activity, chain, prompts)
    if not gate_b.passed:
        _raise_on_gate_failure(gate_b.stage, gate_b.errors)

    if stage3_only:
        # Stop here: prompts are written and Gate B has passed, but nothing
        # gets executed. Useful for inspecting prompt quality in isolation.
        return {
            "activity": activity,
            "gate_a": gate_a,
            "compiled_chain": chain,
            "written_prompts": prompts,
            "gate_b": gate_b,
            "outputs": {},
        }

    executor = AIExecutor()
    outputs: dict[str, Any] = {}
    for step, prompt in zip(chain.compiled_chain, prompts, strict=True):
        response = executor.execute(prompt)
        gate_c, parsed = validate_executor_output(prompt.output_schema_name, response)
        if not gate_c.passed:
            _raise_on_gate_failure(gate_c.stage, gate_c.errors)

        # Atomic steps key memory/outputs by atomic_task_id; subtask steps key by subtask_id.
        step_ids = step.atomic_task_ids if atomic else step.merged_subtasks
        for entity_id in step_ids:
            executor.write_memory(entity_id, parsed)
            outputs[entity_id] = parsed

    return {
        "activity": activity,
        "gate_a": gate_a,
        "compiled_chain": chain,
        "written_prompts": prompts,
        "gate_b": gate_b,
        "outputs": outputs,
    }
