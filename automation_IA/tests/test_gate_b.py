from __future__ import annotations

import json
import unittest
from pathlib import Path

from audit_compiler.gate_b_conformance import validate_prompts
from audit_compiler.models import Activity, WrittenPrompt
from audit_compiler.stage2_chain import compile_chain
from audit_compiler.stage3_writer import PromptWriter


FIXTURE = Path(__file__).parent / "fixtures" / "act_003.json"


def load_activity() -> Activity:
    return Activity.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))


class GateBTests(unittest.TestCase):
    def test_gate_b_accepts_writer_output(self) -> None:
        activity = load_activity()
        chain = compile_chain(activity)
        prompts = PromptWriter().write(activity, chain)

        result = validate_prompts(activity, chain, prompts)

        self.assertTrue(result.passed)
        self.assertEqual(result.errors, [])

    def test_gate_b_rejects_unknown_context_schema_and_dropped_subtask(self) -> None:
        activity = load_activity()
        chain = compile_chain(activity)
        prompts = [
            WrittenPrompt(
                prompt_step=1,
                injected_context_keys=["missing_context"],
                output_schema_name="MissingSchema",
                prompt_text="No explicit merged task identifier here.",
            ),
            *PromptWriter().write(activity, chain)[1:],
        ]

        result = validate_prompts(activity, chain, prompts)

        self.assertFalse(result.passed)
        self.assertTrue(any("unknown injected context" in error for error in result.errors))
        self.assertTrue(any("unregistered output schema" in error for error in result.errors))
        self.assertTrue(any("does not address merged subtask ACT-003-S1" in error for error in result.errors))


if __name__ == "__main__":
    unittest.main()
