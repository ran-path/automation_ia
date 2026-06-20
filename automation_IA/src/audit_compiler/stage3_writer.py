from __future__ import annotations

from audit_compiler.gate_a_schema import SOURCE_RE
from audit_compiler.models import (
    Activity,
    AtomicCompiledChain,
    AtomicTask,
    CompiledChain,
    WrittenPrompt,
)


class PromptWriter:
    """Stage 3 adapter that emits conformant WrittenPrompt objects.

    Supports two compilation granularities:
      - write_subtask(): consumes CompiledChain (groups whole Subtasks)
      - write_atomic():  consumes AtomicCompiledChain (groups individual AtomicTasks)

    Use write() to auto-dispatch based on the chain type you pass in.
    """

    # ---- subtask-level (unchanged from your original) ----

    def write_subtask(self, activity: Activity, chain: CompiledChain) -> list[WrittenPrompt]:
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

    # ---- atomic-task-level (new) ----

    def write_atomic(self, activity: Activity, chain: AtomicCompiledChain) -> list[WrittenPrompt]:
        subtasks = {subtask.subtask_id: subtask for subtask in activity.subtasks}
        activity_ids = set(subtasks)

        # Flatten every atomic task across all subtasks into one lookup table,
        # keyed by atomic_task_id, since the chain only gives us IDs.
        atomic_tasks: dict[str, AtomicTask] = {}
        for subtask in activity.subtasks:
            for atomic_task in subtask.atomic_tasks:
                atomic_tasks[atomic_task.id] = atomic_task

        prompts: list[WrittenPrompt] = []

        for step in chain.compiled_chain:
            context_keys: list[str] = []
            parent_subtask = subtasks.get(step.parent_subtask_id)
            parent_name = parent_subtask.subtask_name if parent_subtask else step.parent_subtask_id

            lines = [
                f"Activity: {activity.id} - {activity.name}",
                f"Prompt step: {step.prompt_step}",
                f"Parent subtask: {step.parent_subtask_id} - {parent_name}",
                "Address these atomic tasks explicitly:",
            ]

            for atomic_task_id in step.atomic_task_ids:
                atomic_task = atomic_tasks.get(atomic_task_id)
                if atomic_task is None:
                    # Defensive: chain references a task ID not found on the activity.
                    lines.append(f"- {atomic_task_id}: (definition not found in activity)")
                    continue

                lines.append(f"- {atomic_task_id}: {atomic_task.task}")

                for pointer in atomic_task.required_input_pointers:
                    # RequiredInputPointer doesn't have a single canonical "source" field
                    # like AIInput does -- check the candidates in priority order.
                    raw_source = (
                        pointer.input_ref
                        or pointer.source
                        or pointer.artifact_ref
                        or pointer.producer_subtask_id
                    )
                    if not raw_source:
                        continue
                    match = SOURCE_RE.search(raw_source)
                    if match and match.group(1) in activity_ids:
                        key = match.group(1)
                    else:
                        key = raw_source
                    if key not in context_keys:
                        context_keys.append(key)

            if step.has_blocked_tasks:
                lines.append(
                    "Note: one or more tasks in this step are blocked pending required input. "
                    "Set input_inventory_gap=true in your response if you cannot complete them."
                )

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

    # ---- dispatcher ----

    def write(self, activity: Activity, chain: CompiledChain | AtomicCompiledChain) -> list[WrittenPrompt]:
        """Auto-detect chain granularity and call the right writer."""
        if isinstance(chain, AtomicCompiledChain):
            return self.write_atomic(activity, chain)
        return self.write_subtask(activity, chain)
