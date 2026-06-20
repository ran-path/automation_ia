from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ValidationError

from audit_compiler.models import GateResult, get_registered_schema


def validate_executor_output(schema_name: str, response: Any) -> tuple[GateResult, BaseModel | None]:
    schema = get_registered_schema(schema_name)
    try:
        parsed = schema.model_validate(response)
    except ValidationError as exc:
        return (
            GateResult(
                passed=False,
                stage="Gate C",
                errors=[f"{schema_name} validation failed: {err['loc']}: {err['msg']}" for err in exc.errors()],
            ),
            None,
        )

    if bool(getattr(parsed, "input_inventory_gap", False)):
        return (
            GateResult(
                passed=False,
                stage="Gate C",
                errors=[f"{schema_name} response set input_inventory_gap; downstream consumption halted."],
            ),
            parsed,
        )

    return GateResult(passed=True, stage="Gate C"), parsed

