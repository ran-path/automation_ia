from __future__ import annotations

from audit_compiler.gate_a_schema import SOURCE_RE
from audit_compiler.models import Activity, CompiledChain, WrittenPrompt


class PromptWriter:
    """Stage 3 adapter that emits conformant WrittenPrompt objects.

    This local scaffold is deterministic so tests and CLI runs do not require network
    LLM access. Production code can replace this class with an LLM-backed writer that
    returns the same Pydantic shape and is checked by Gate B.
    """

    def write(self, activity: Activity, chain: CompiledChain) -> list[WrittenPrompt]:
        subtasks = {subtask.subtask_id: subtask for subtask in activity.subtasks}
        activity_ids = set(subtasks)
        prompts: list[WrittenPrompt] = []

        for step in chain.compiled_chain:
            context_keys: list[str] = []
            lines = [
                f"Activity: {activity.id} - {activity.name}",
                f"Prompt step: {step.prompt_step}",
                "Address these subtasks explicitly:",
            ]
            for subtask_id in step.merged_subtasks:
                subtask = subtasks[subtask_id]
                lines.append(f"- {subtask_id}: {subtask.subtask_name}. {subtask.ai_action or ''}")
                for inp in subtask.ai_inputs:
                    match = SOURCE_RE.search(inp.source)
                    if match and match.group(1) in activity_ids:
                        key = match.group(1)
                    else:
                        key = inp.source
                    if key not in context_keys:
                        context_keys.append(key)

            lines.append("Return a structured GenericArtifact response.")
            prompts.append(
                WrittenPrompt(
                    prompt_step=step.prompt_step,
                    injected_context_keys=context_keys,
                    output_schema_name="GenericArtifact",
                    prompt_text="\n".join(lines),
                )
            )

        return prompts

