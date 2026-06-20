from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from audit_compiler.gate_a_schema import validate_stage1_output


FIXTURE = Path(__file__).parent / "fixtures" / "act_003.json"


def load_fixture() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


class GateATests(unittest.TestCase):
    def test_gate_a_accepts_valid_fixture(self) -> None:
        result = validate_stage1_output(load_fixture())

        self.assertTrue(result.passed)
        self.assertEqual(result.errors, [])
        self.assertEqual(result.warnings, [])

    def test_gate_a_hard_fails_bad_intra_activity_source(self) -> None:
        activity = load_fixture()
        activity["subtasks"][1]["ai_inputs"][0]["source"] = "S1 result"

        result = validate_stage1_output(activity)

        self.assertFalse(result.passed)
        self.assertIn("S1 result", result.errors[0])
        self.assertIn("does not match", result.errors[0])

    def test_gate_a_hard_fails_duplicate_subtask_ids(self) -> None:
        activity = load_fixture()
        duplicate = copy.deepcopy(activity["subtasks"][0])
        activity["subtasks"].append(duplicate)

        result = validate_stage1_output(activity)

        self.assertFalse(result.passed)
        self.assertIn("Duplicate subtask_id", result.errors[0])


if __name__ == "__main__":
    unittest.main()
