from __future__ import annotations

from audit_compiler.gate_a_schema import SOURCE_RE
from audit_compiler.models import (
    Activity,
    AtomicCompiledChain,
    CompiledChain,
    GateResult,
    SCHEMA_REGISTRY,
    WrittenPrompt,
)


def _common_checks(prompts: list[WrittenPrompt]) -> list[str]:
    errors: list[str] = []
    prompt_by_step = {prompt.prompt_step: prompt for prompt in prompts}
    if len(prompt_by_step) != len(prompts):
        errors.append("Duplicate prompt_step values in WrittenPrompt list.")
    return errors


def _schema_check(prompt: WrittenPrompt) -> list[str]:
    if prompt.output_schema_name not in SCHEMA_REGISTRY:
        return [f"Prompt step {prompt.prompt_step} uses unregistered output schema '{prompt.output_schema_name}'."]
    return []


# ---- subtask-level ----

def _validate_subtask(activity: Activity, chain: CompiledChain, prompts: list[WrittenPrompt]) -> list[str]:
    errors = _common_checks(prompts)
    prompt_by_step = {prompt.prompt_step: prompt for prompt in prompts}

    subtask_ids = {st.subtask_id for st in activity.subtasks}
    produced_keys = {subtask.subtask_id for subtask in activity.subtasks if subtask.delegated_to == "AI"}
    external_keys = {
        inp.source
        for subtask in activity.subtasks
        for inp in subtask.ai_inputs
        if SOURCE_RE.search(inp.source) is None
        or SOURCE_RE.search(inp.source).group(1) not in subtask_ids
    }
    valid_context_keys = produced_keys | external_keys

    for step in chain.compiled_chain:
        prompt = prompt_by_step.get(step.prompt_step)
        if prompt is None:
            errors.append(f"Missing WrittenPrompt for compiled step {step.prompt_step}.")
            continue

        for key in prompt.injected_context_keys:
            if key not in valid_context_keys:
                errors.append(f"Prompt step {prompt.prompt_step} references unknown injected context key '{key}'.")

        errors.extend(_schema_check(prompt))

        prompt_text_lower = prompt.prompt_text.lower()
        for subtask_id in step.merged_subtasks:
            if subtask_id.lower() not in prompt_text_lower:
                errors.append(f"Prompt step {prompt.prompt_step} does not address merged subtask {subtask_id}.")

    extra_steps = sorted(set(prompt_by_step) - {step.prompt_step for step in chain.compiled_chain})
    if extra_steps:
        errors.append(f"WrittenPrompt list contains prompts for unknown compiled steps: {extra_steps}")

    return errors


# ---- atomic-task-level ----

def _validate_atomic(activity: Activity, chain: AtomicCompiledChain, prompts: list[WrittenPrompt]) -> list[str]:
    errors = _common_checks(prompts)
    prompt_by_step = {prompt.prompt_step: prompt for prompt in prompts}

    subtask_ids = {st.subtask_id for st in activity.subtasks}
    produced_keys = {subtask.subtask_id for subtask in activity.subtasks if subtask.delegated_to == "AI"}

    # Mirror PromptWriter.write_atomic's candidate-source logic so the gate checks
    # against the same universe of possible context keys the writer could have used.
    external_keys: set[str] = set()
    for subtask in activity.subtasks:
        for atomic_task in subtask.atomic_tasks:
            for pointer in atomic_task.required_input_pointers:
                raw_source = (
                    pointer.input_ref
                    or pointer.source
                    or pointer.artifact_ref
                    or pointer.producer_subtask_id
                )
                if not raw_source:
                    continue
                match = SOURCE_RE.search(raw_source)
                if match is None or match.group(1) not in subtask_ids:
                    external_keys.add(raw_source)

    valid_context_keys = produced_keys | external_keys

    for step in chain.compiled_chain:
        prompt = prompt_by_step.get(step.prompt_step)
        if prompt is None:
            errors.append(f"Missing WrittenPrompt for compiled step {step.prompt_step}.")
            continue

        for key in prompt.injected_context_keys:
            if key not in valid_context_keys:
                errors.append(f"Prompt step {prompt.prompt_step} references unknown injected context key '{key}'.")

        errors.extend(_schema_check(prompt))

        prompt_text_lower = prompt.prompt_text.lower()
        for atomic_task_id in step.atomic_task_ids:
            if atomic_task_id.lower() not in prompt_text_lower:
                errors.append(f"Prompt step {prompt.prompt_step} does not address atomic task {atomic_task_id}.")

    extra_steps = sorted(set(prompt_by_step) - {step.prompt_step for step in chain.compiled_chain})
    if extra_steps:
        errors.append(f"WrittenPrompt list contains prompts for unknown compiled steps: {extra_steps}")

    return errors


def validate_prompts(
    activity: Activity,
    chain: CompiledChain | AtomicCompiledChain,
    prompts: list[WrittenPrompt],
) -> GateResult:
    if isinstance(chain, AtomicCompiledChain):
        errors = _validate_atomic(activity, chain, prompts)
    else:
        errors = _validate_subtask(activity, chain, prompts)

    return GateResult(passed=not errors, stage="Gate B", errors=errors)
