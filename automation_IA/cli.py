from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from audit_compiler.models import Activity
from audit_compiler.pipeline import compile_and_run
from audit_compiler.stage2_chain import compile_atomic_chain, compile_chain


def main() -> None:
    parser = argparse.ArgumentParser(description="GIAS audit prompt compiler")
    subcommands = parser.add_subparsers(dest="command", required=True)

    compile_cmd = subcommands.add_parser("compile", help="Compile and dry-run an activity JSON file")
    compile_cmd.add_argument("--activity", required=True, help="Path to activity JSON")
    compile_cmd.add_argument(
        "--stage2-only",
        action="store_true",
        help="Only run the deterministic chain compiler and print the chain (no prompts, no execution)",
    )
    compile_cmd.add_argument(
        "--stage3-only",
        action="store_true",
        help="Run through prompt writing and Gate B, then stop (no execution)",
    )
    compile_cmd.add_argument(
        "--atomic",
        action="store_true",
        help="Compile/run at atomic_task granularity instead of subtask granularity",
    )

    args = parser.parse_args()
    activity_text = Path(args.activity).read_text(encoding="utf-8")

    if args.stage2_only:
        activity = Activity.model_validate_json(activity_text)
        chain = compile_atomic_chain(activity) if args.atomic else compile_chain(activity)
        print(chain.model_dump_json(indent=2))
        return

    result = compile_and_run(activity_text, atomic=args.atomic, stage3_only=args.stage3_only)
    output = {
        "activity_id": result["activity"].id,
        "granularity": "atomic" if args.atomic else "subtask",
        "compiled_chain": result["compiled_chain"].model_dump(),
        "prompt_count": len(result["written_prompts"]),
        "output_keys": sorted(result["outputs"]),
    }
    if args.stage3_only:
        output["written_prompts"] = [prompt.model_dump() for prompt in result["written_prompts"]]
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
