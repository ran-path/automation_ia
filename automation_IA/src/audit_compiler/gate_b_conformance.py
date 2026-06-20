from __future__ import annotations

from audit_compiler.gate_a_schema import SOURCE_RE
from audit_compiler.models import Activity, CompiledChain, GateResult, SCHEMA_REGISTRY, WrittenPrompt


def validate_prompts(activity: Activity, chain: CompiledChain, prompts: list[WrittenPrompt]) -> GateResult:
    errors: list[str] = []

    prompt_by_step = {prompt.prompt_step: prompt for prompt in prompts}
    if len(prompt_by_step) != len(prompts):
        errors.append("Duplicate prompt_step values in WrittenPrompt list.")

    produced_keys = {subtask.subtask_id for subtask in activity.subtasks if subtask.delegated_to == "AI"}
    external_keys = {
        inp.source
        for subtask in activity.subtasks
        for inp in subtask.ai_inputs
        if SOURCE_RE.search(inp.source) is None
        or SOURCE_RE.search(inp.source).group(1) not in {st.subtask_id for st in activity.subtasks}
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

        if prompt.output_schema_name not in SCHEMA_REGISTRY:
            errors.append(f"Prompt step {prompt.prompt_step} uses unregistered output schema '{prompt.output_schema_name}'.")

        prompt_text_lower = prompt.prompt_text.lower()
        for subtask_id in step.merged_subtasks:
            if subtask_id.lower() not in prompt_text_lower:
                errors.append(f"Prompt step {prompt.prompt_step} does not address merged subtask {subtask_id}.")

    extra_steps = sorted(set(prompt_by_step) - {step.prompt_step for step in chain.compiled_chain})
    if extra_steps:
        errors.append(f"WrittenPrompt list contains prompts for unknown compiled steps: {extra_steps}")

    return GateResult(passed=not errors, stage="Gate B", errors=errors)

