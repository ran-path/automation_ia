from __future__ import annotations

import re
from collections import Counter
from typing import Any

from pydantic import ValidationError

from audit_compiler.models import Activity, GateResult


SOURCE_RE = re.compile(r"(ACT-\d+-S\d+)\s+output", re.IGNORECASE)
ACT_SUBTASK_RE = re.compile(r"ACT-\d+-S\d+", re.IGNORECASE)
SHORT_SUBTASK_RE = re.compile(r"\bS\d+\b", re.IGNORECASE)


def validate_stage1_output(raw: Any) -> GateResult:
    errors: list[str] = []
    warnings: list[str] = []

    try:
        activity = Activity.model_validate(raw)
    except ValidationError as exc:
        return GateResult(
            passed=False,
            stage="Gate A",
            errors=[f"Activity schema validation failed: {err['loc']}: {err['msg']}" for err in exc.errors()],
        )

    activity_prefix = f"{activity.id}-"

    for subtask in activity.subtasks:
        for inp in subtask.ai_inputs:
            source = inp.source
            claims_intra_activity = (
                source.upper().startswith(activity_prefix.upper())
                or (SHORT_SUBTASK_RE.search(source) is not None and not ACT_SUBTASK_RE.search(source))
            )
            if claims_intra_activity and not SOURCE_RE.search(source):
                errors.append(
                    f"{subtask.subtask_id}.ai_inputs source '{source}' appears to reference an intra-activity "
                    "subtask but does not match '<ACT-XXX-SY> output'."
                )

    ids = [subtask.subtask_id for subtask in activity.subtasks]
    duplicates = sorted(subtask_id for subtask_id, count in Counter(ids).items() if count > 1)
    if duplicates:
        errors.append(f"Duplicate subtask_id values within {activity.id}: {duplicates}")

    if errors:
        return GateResult(passed=False, stage="Gate A", errors=errors, warnings=warnings)

    subtask_by_id = {subtask.subtask_id: subtask for subtask in activity.subtasks}
    input_pairs = set()
    for dst in activity.subtasks:
        for inp in dst.ai_inputs:
            match = SOURCE_RE.search(inp.source)
            if match:
                input_pairs.add((match.group(1).upper(), dst.subtask_id.upper()))

    for src in activity.subtasks:
        if src.ai_output is None:
            continue
        for downstream_id in src.ai_output.pipes_to:
            if downstream_id not in subtask_by_id:
                continue
            pair = (src.subtask_id.upper(), downstream_id.upper())
            if pair not in input_pairs:
                warnings.append(
                    f"{src.subtask_id}.ai_output.pipes_to includes {downstream_id}, but "
                    f"{downstream_id}.ai_inputs does not name {src.subtask_id} as a source."
                )

    return GateResult(passed=True, stage="Gate A", warnings=warnings)

