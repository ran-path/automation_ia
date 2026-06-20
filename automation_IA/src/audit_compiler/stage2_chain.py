from __future__ import annotations

import re
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Optional

from audit_compiler.models import (
    Activity,
    AtomicCompiledChain,
    AtomicCompiledStep,
    AtomicTask,
    CompiledChain,
    CompiledStep,
    Subtask,
)


@dataclass
class AISubtask:
    subtask_id: str
    name: str
    ai_action: str
    human_action: str
    risk_flags: list[str]
    output_artifact: str
    raw_inputs: list[dict[str, object]]
    pipes_to: list[str]
    order_index: int
    cognitive_mode: Optional[str] = None
    est_tokens: int = 0


@dataclass(frozen=True)
class Edge:
    src: str
    dst: str
    conditional: bool
    reason: str


class CycleError(Exception):
    """Raised when the hard-edge graph is not a DAG."""


SOURCE_RE = re.compile(r"(ACT-\d+-S\d+)\s+output", re.IGNORECASE)


def parse_ai_subtasks(activity: Activity) -> list[AISubtask]:
    tasks: list[AISubtask] = []
    for i, subtask in enumerate(activity.subtasks):
        if subtask.delegated_to != "AI":
            continue
        tasks.append(
            AISubtask(
                subtask_id=subtask.subtask_id,
                name=subtask.subtask_name,
                ai_action=subtask.ai_action or "",
                human_action=subtask.human_action or "",
                risk_flags=list(subtask.risk_flags),
                output_artifact=subtask.output_artifact or "",
                raw_inputs=[inp.model_dump() for inp in subtask.ai_inputs],
                pipes_to=list(subtask.ai_output.pipes_to if subtask.ai_output else []),
                order_index=i,
            )
        )
    return tasks


def build_graph(tasks: list[AISubtask]) -> tuple[list[Edge], list[Edge]]:
    ids_in_activity = {task.subtask_id for task in tasks}
    hard_edges: list[Edge] = []
    conditional_edges: list[Edge] = []

    for task in tasks:
        for inp in task.raw_inputs:
            source = str(inp.get("source", ""))
            match = SOURCE_RE.search(source)
            if not match:
                continue
            src_id = match.group(1)
            if src_id not in ids_in_activity or src_id == task.subtask_id:
                continue

            is_conditional = bool(inp.get("conditional"))
            edge = Edge(
                src=src_id,
                dst=task.subtask_id,
                conditional=is_conditional,
                reason=str(inp.get("description", "")),
            )
            (conditional_edges if is_conditional else hard_edges).append(edge)

    return hard_edges, conditional_edges


def topological_sort(tasks: list[AISubtask], hard_edges: list[Edge]) -> list[str]:
    order_index = {task.subtask_id: task.order_index for task in tasks}
    ids = [task.subtask_id for task in tasks]

    adj: dict[str, list[str]] = defaultdict(list)
    indegree: dict[str, int] = {subtask_id: 0 for subtask_id in ids}
    for edge in hard_edges:
        adj[edge.src].append(edge.dst)
        indegree[edge.dst] += 1

    ready = deque(sorted([subtask_id for subtask_id in ids if indegree[subtask_id] == 0], key=order_index.get))
    result: list[str] = []

    while ready:
        node = ready.popleft()
        result.append(node)
        newly_ready: list[str] = []
        for nxt in adj[node]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                newly_ready.append(nxt)
        ready.extend(sorted(newly_ready, key=order_index.get))
        ready = deque(sorted(ready, key=order_index.get))

    if len(result) != len(ids):
        remaining = set(ids) - set(result)
        cycle_edges = [f"{edge.src}->{edge.dst}" for edge in hard_edges if edge.src in remaining or edge.dst in remaining]
        raise CycleError(
            f"Hard-edge graph is not a DAG. Tasks stuck in a cycle: {sorted(remaining)}. "
            f"Implicated edges: {cycle_edges}"
        )
    return result


# Known-weak deterministic heuristic. The source schema has no authored
# cognitive_mode field, so this keyword match is reproducible but not a true
# judgment. The correct future fix is adding cognitive_mode to Subtask, not
# hiding more elaborate guesses in this compiler.
MODE_KEYWORDS = [
    ("VALIDATE", ["validate", "verify", "check completeness", "review for"]),
    ("SYNTHESISE", ["synthesise", "synthesize", "produce a structured profile", "combine"]),
    ("ANALYSE", ["score", "assess", "analy", "apply a structured", "cross-reference"]),
    ("EXTRACT", ["extract", "identify", "research and profile", "pull"]),
    ("COMPOSE", ["draft", "generate", "present as", "compose", "write"]),
]


def classify_cognitive_mode(ai_action: str) -> str:
    text = ai_action.lower()
    for mode, keywords in MODE_KEYWORDS:
        if any(keyword in text for keyword in keywords):
            return mode
    return "ANALYSE"


HUMAN_CHECKPOINT_TRIGGERS = [
    "approve",
    "must validate",
    "apply professional judgment",
    "professional skepticism",
    "final risk register",
]
TOKEN_BUDGET_PER_STEP = 1500


def estimate_tokens(text: str) -> int:
    return int(len(text.split()) * 1.3)


def requires_human_checkpoint(task: AISubtask) -> bool:
    text = (task.human_action or "").lower()
    return any(trigger in text for trigger in HUMAN_CHECKPOINT_TRIGGERS)


def gate_fires(prev: AISubtask, curr: AISubtask, current_step_tokens: int) -> Optional[str]:
    if prev.cognitive_mode != curr.cognitive_mode:
        return f"mode_change ({prev.cognitive_mode} -> {curr.cognitive_mode})"
    if requires_human_checkpoint(prev):
        return f"human_checkpoint_required_after_{prev.subtask_id}"
    if current_step_tokens + curr.est_tokens > TOKEN_BUDGET_PER_STEP:
        return "token_budget_exceeded"
    return None


def group_into_steps(order: list[str], tasks_by_id: dict[str, AISubtask]) -> list[CompiledStep]:
    steps: list[CompiledStep] = []
    current: list[str] = []
    current_tokens = 0
    step_num = 1

    for task_id in order:
        task = tasks_by_id[task_id]
        if current:
            prev_task = tasks_by_id[current[-1]]
            reason = gate_fires(prev_task, task, current_tokens)
            if reason:
                steps.append(_finalise_step(step_num, current, tasks_by_id))
                step_num += 1
                current = []
                current_tokens = 0
        current.append(task_id)
        current_tokens += task.est_tokens

    if current:
        steps.append(_finalise_step(step_num, current, tasks_by_id))

    return steps


def _finalise_step(step_num: int, subtask_ids: list[str], tasks_by_id: dict[str, AISubtask]) -> CompiledStep:
    modes = {tasks_by_id[subtask_id].cognitive_mode for subtask_id in subtask_ids}
    return CompiledStep(
        prompt_step=step_num,
        cognitive_mode=modes.pop() if len(modes) == 1 else sorted(mode for mode in modes if mode is not None),
        merged_subtasks=subtask_ids,
        human_checkpoint_after=any(requires_human_checkpoint(tasks_by_id[subtask_id]) for subtask_id in subtask_ids),
    )


def compile_chain(activity: Activity) -> CompiledChain:
    tasks = parse_ai_subtasks(activity)
    tasks_by_id = {task.subtask_id: task for task in tasks}

    for task in tasks:
        task.cognitive_mode = classify_cognitive_mode(task.ai_action)
        task.est_tokens = estimate_tokens(task.ai_action)

    hard_edges, conditional_edges = build_graph(tasks)
    order = topological_sort(tasks, hard_edges)
    steps = group_into_steps(order, tasks_by_id)

    return CompiledChain(
        activity_id=activity.id,
        activity_name=activity.name,
        topological_order=order,
        conditional_edges_requiring_iteration_design=[
            {"from": edge.src, "to": edge.dst, "reason": edge.reason} for edge in conditional_edges
        ],
        compiled_chain=steps,
    )


# ---------------------------------------------------------------------------
# Atomic-task level compilation
# ---------------------------------------------------------------------------

BLOCKED_RUNTIME_ACTIONS = frozenset({
    "block_until_input_defined_or_task_revised",
})


def _atomic_task_cognitive_mode(task_text: str) -> str:
    """Classify cognitive mode from atomic task description text."""
    return classify_cognitive_mode(task_text)


def _is_blocked(atomic_task: AtomicTask) -> bool:
    """An atomic task is blocked if any pointer has a blocking runtime_action."""
    return any(
        ptr.runtime_action in BLOCKED_RUNTIME_ACTIONS
        for ptr in atomic_task.required_input_pointers
    )


def _finalise_atomic_step(
    step_num: int,
    parent_subtask_id: str,
    atomic_task_ids: list[str],
    cognitive_mode: str,
    parent_subtask_obj: dict[str, Subtask],
    blocked_parent_ids: set[str],
) -> AtomicCompiledStep:
    """Build one AtomicCompiledStep, including a correctly-wired has_blocked_tasks flag.

    has_blocked_tasks is True whenever the step's parent subtask has ANY atomic
    task that got excluded from the chain due to blocking -- not only when a
    task in *this specific step* is blocked. This is a deliberate, broader
    interpretation: it surfaces "this subtask has unresolved gaps" to every
    step under that subtask, on the theory that a human reviewer benefits from
    knowing a sibling task was dropped even if their current step doesn't
    directly depend on it. If you want narrower, dependency-level flagging
    instead (only steps that actually consume a blocked task's output), that
    requires tracing prior_atomic_task_ids against blocked task ids -- happy
    to build that version if the broader flag turns out too noisy in practice.
    """
    sub = parent_subtask_obj[parent_subtask_id]
    dummy = AISubtask(
        subtask_id=sub.subtask_id,
        name=sub.subtask_name,
        ai_action=sub.ai_action or "",
        human_action=sub.human_action or "",
        risk_flags=list(sub.risk_flags),
        output_artifact=sub.output_artifact or "",
        raw_inputs=[],
        pipes_to=[],
        order_index=0,
    )
    return AtomicCompiledStep(
        prompt_step=step_num,
        parent_subtask_id=parent_subtask_id,
        atomic_task_ids=atomic_task_ids,
        cognitive_mode=cognitive_mode,
        has_blocked_tasks=parent_subtask_id in blocked_parent_ids,
        human_checkpoint_after=requires_human_checkpoint(dummy),
    )


def compile_atomic_chain(activity: Activity) -> AtomicCompiledChain:
    """Compile the activity using atomic_tasks as the unit of splitting.

    For each AI-delegated subtask, extracts its atomic_tasks, builds a
    dependency graph from ``prior_atomic_task_ids`` in their
    ``required_input_pointers``, performs topological sort, and groups
    atomic tasks into compiled steps respecting subtask boundaries and
    cognitive mode transitions.

    Blocked tasks (those with ``runtime_action`` =
    ``block_until_input_defined_or_task_revised``) are reported
    separately and excluded from the compiled chain.
    """
    # Collect all atomic tasks across AI subtasks, preserving parent info.
    all_atomic: list[AtomicTask] = []
    parent_subtask: dict[str, str] = {}   # atomic_task_id -> subtask_id
    parent_subtask_obj: dict[str, Subtask] = {}  # subtask_id -> Subtask
    order_index: dict[str, int] = {}      # atomic_task_id -> global index

    idx = 0
    for subtask in activity.subtasks:
        if subtask.delegated_to != "AI":
            continue
        parent_subtask_obj[subtask.subtask_id] = subtask
        for at in subtask.atomic_tasks:
            all_atomic.append(at)
            parent_subtask[at.id] = subtask.subtask_id
            order_index[at.id] = idx
            idx += 1

    all_ids = set(order_index)

    # Separate blocked from executable tasks.
    blocked_tasks: list[dict[str, object]] = []
    executable: list[AtomicTask] = []
    for at in all_atomic:
        if _is_blocked(at):
            blocked_tasks.append({
                "atomic_task_id": at.id,
                "parent_subtask_id": parent_subtask[at.id],
                "task": at.task,
                "blocking_pointers": [
                    {
                        "dependency_status": ptr.dependency_status,
                        "runtime_action": ptr.runtime_action,
                        "required_input_description": ptr.required_input_description,
                    }
                    for ptr in at.required_input_pointers
                    if ptr.runtime_action in BLOCKED_RUNTIME_ACTIONS
                ],
            })
        else:
            executable.append(at)

    executable_ids = {at.id for at in executable}

    # Every subtask that has at least one blocked atomic task -- used to flag
    # has_blocked_tasks on the resulting AtomicCompiledStep objects below.
    blocked_parent_ids: set[str] = {entry["parent_subtask_id"] for entry in blocked_tasks}

    # Build hard-edge DAG from prior_atomic_task_ids.
    adj: dict[str, list[str]] = defaultdict(list)
    indegree: dict[str, int] = {at.id: 0 for at in executable}
    for at in executable:
        for ptr in at.required_input_pointers:
            for dep_id in ptr.prior_atomic_task_ids:
                if dep_id in executable_ids and dep_id != at.id:
                    adj[dep_id].append(at.id)
                    indegree[at.id] += 1

    # Kahn's algorithm for topological sort.
    ready = deque(sorted(
        [tid for tid in executable_ids if indegree[tid] == 0],
        key=lambda t: order_index.get(t, 0),
    ))
    topo_order: list[str] = []

    while ready:
        node = ready.popleft()
        topo_order.append(node)
        newly_ready: list[str] = []
        for nxt in adj[node]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                newly_ready.append(nxt)
        ready.extend(sorted(newly_ready, key=lambda t: order_index.get(t, 0)))
        ready = deque(sorted(ready, key=lambda t: order_index.get(t, 0)))

    if len(topo_order) != len(executable_ids):
        remaining = executable_ids - set(topo_order)
        raise CycleError(
            f"Atomic-task hard-edge graph is not a DAG. "
            f"Tasks stuck in a cycle: {sorted(remaining)}."
        )

    # Group into steps: split on subtask boundary or cognitive mode change.
    at_by_id = {at.id: at for at in executable}
    steps: list[AtomicCompiledStep] = []
    current_group: list[str] = []
    current_parent: str | None = None
    current_mode: str | None = None
    step_num = 1

    for tid in topo_order:
        at = at_by_id[tid]
        pid = parent_subtask[tid]
        mode = _atomic_task_cognitive_mode(at.task)

        if current_group:
            # Split on parent subtask boundary or cognitive mode change.
            if pid != current_parent or mode != current_mode:
                steps.append(_finalise_atomic_step(
                    step_num, current_parent, current_group, current_mode or "ANALYSE",
                    parent_subtask_obj, blocked_parent_ids,
                ))
                step_num += 1
                current_group = []

        current_group.append(tid)
        current_parent = pid
        current_mode = mode

    if current_group and current_parent is not None:
        steps.append(_finalise_atomic_step(
            step_num, current_parent, current_group, current_mode or "ANALYSE",
            parent_subtask_obj, blocked_parent_ids,
        ))

    return AtomicCompiledChain(
        activity_id=activity.id,
        activity_name=activity.name,
        topological_order=topo_order,
        blocked_tasks=blocked_tasks,
        compiled_chain=steps,
    )


def subtask_by_id(activity: Activity) -> dict[str, Subtask]:
    return {subtask.subtask_id: subtask for subtask in activity.subtasks}
