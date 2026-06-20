# GIAS Audit Prompt Compiler

This repository scaffolds a single-activity audit prompt compiler with deterministic
gates around LLM-authored stages.

The core rule is strict: LLM stages may draft content, but deterministic gates decide
whether the shape is valid enough for the next stage. Gates return explicit errors or
warnings and never silently repair malformed input.

## Run

### Subtask-level compilation (default)

Compiles the activity by treating each **subtask** (e.g. `ACT-003-S1`) as the unit of
splitting. Dependencies are inferred from `ai_inputs[].source` references between
subtasks.

```bash
python cli.py compile --activity tests/fixtures/act_003.json
```

Add `--stage2-only` to skip LLM stages and run only the deterministic chain compiler:

```bash
python cli.py compile --activity tests/fixtures/act_003.json --stage2-only
```

### Atomic-task-level compilation (`--atomic`)

Compiles the activity by treating each **atomic task** (e.g. `ACT-003-S1-T01`) as the
unit of splitting. This produces a finer-grained execution plan where each compiled step
maps to a group of atomic tasks rather than whole subtasks.

```bash
python cli.py compile --activity tests/fixtures/act_003.json --atomic
python cli.py compile --activity tests/fixtures/act_003.json --stage2-only --atomic
```

## Why atomic-task splitting was added

The activity JSON schema already contains a rich `atomic_tasks` array inside each
subtask. Each atomic task carries its own `required_input_pointers` with explicit
dependency declarations (`prior_atomic_task_ids`, `dependency_status`, `runtime_action`).
Subtask-level compilation ignores this structure and treats each subtask as a monolithic
unit.

Atomic-task-level splitting was added to:

1. **Respect the authored dependency graph.** The `prior_atomic_task_ids` fields encode a
   DAG within and across subtasks. The atomic compiler builds this DAG, topologically
   sorts it, and groups tasks into steps that honour those dependencies.

2. **Surface blocked tasks explicitly.** Atomic tasks with
   `runtime_action = "block_until_input_defined_or_task_revised"` cannot execute until
   missing inputs are resolved. The atomic compiler separates these into a `blocked_tasks`
   list so the caller knows exactly which tasks are stalled and why, rather than
   discovering this at execution time.

3. **Enable finer-grained execution control.** Instead of one prompt per subtask, the
   atomic chain produces steps scoped to individual task groups. This allows downstream
   prompt writers and executors to operate at the granularity the activity author intended.

## What changed

### `src/audit_compiler/models.py`

| Addition | Purpose |
|---|---|
| `RequiredInputPointer` | Models the `required_input_pointers` entries on each atomic task — captures `dependency_status`, `prior_atomic_task_ids`, `runtime_action`, and related fields. |
| `AtomicTask` | Models a single atomic task (`id`, `task`, `inferred`, `required_input_pointers`). |
| `Subtask.atomic_tasks` | New field on the existing `Subtask` model (defaults to empty list for backward compatibility). |
| `AtomicCompiledStep` | Output model for a single step in the atomic chain — includes `parent_subtask_id`, `atomic_task_ids`, `cognitive_mode`, `has_blocked_tasks`, `human_checkpoint_after`. |
| `AtomicCompiledChain` | Top-level output model for atomic compilation — includes `topological_order`, `blocked_tasks`, and `compiled_chain`. |

### `src/audit_compiler/stage2_chain.py`

Added `compile_atomic_chain(activity) → AtomicCompiledChain` which:

- Extracts all atomic tasks from AI-delegated subtasks.
- Separates blocked tasks (unresolvable dependencies) from executable tasks.
- Builds a hard-edge DAG from `prior_atomic_task_ids`.
- Topologically sorts using Kahn's algorithm (raises `CycleError` on cycles).
- Groups into compiled steps, splitting on parent subtask boundary or cognitive mode
  change.

Existing `compile_chain()` and all subtask-level logic is unchanged.

### `cli.py`

Added `--atomic` flag to the `compile` subcommand. Can be combined with `--stage2-only`.
Without `--atomic`, all existing behaviour is preserved.

## Test

```bash
PYTHONPATH=src python3 -m unittest discover -s tests
```
