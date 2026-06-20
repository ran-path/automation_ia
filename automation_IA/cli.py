from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from audit_compiler.pipeline import compile_and_run
from audit_compiler.stage2_chain import compile_chain, compile_atomic_chain
from audit_compiler.models import Activity


def main() -> None:
    parser = argparse.ArgumentParser(description="GIAS audit prompt compiler")
    subcommands = parser.add_subparsers(dest="command", required=True)

    compile_cmd = subcommands.add_parser("compile", help="Compile and dry-run an activity JSON file")
    compile_cmd.add_argument("--activity", required=True, help="Path to activity JSON")
    compile_cmd.add_argument("--stage2-only", action="store_true", help="Only run deterministic chain compiler")
    compile_cmd.add_argument("--atomic", action="store_true", help="Split by atomic_tasks instead of subtasks")

    args = parser.parse_args()
    activity_text = Path(args.activity).read_text(encoding="utf-8")

    if args.stage2_only:
        activity = Activity.model_validate_json(activity_text)
        if args.atomic:
            result = compile_atomic_chain(activity)
        else:
            result = compile_chain(activity)
        print(result.model_dump_json(indent=2))
        return

    if args.atomic:
        activity = Activity.model_validate_json(activity_text)
        result = compile_atomic_chain(activity)
        print(result.model_dump_json(indent=2))
        return

    result = compile_and_run(activity_text)
    print(
        json.dumps(
            {
                "activity_id": result["activity"].id,
                "compiled_chain": result["compiled_chain"].model_dump(),
                "prompt_count": len(result["written_prompts"]),
                "output_keys": sorted(result["outputs"]),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

