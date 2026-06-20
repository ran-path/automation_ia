from __future__ import annotations

import unittest
from pathlib import Path

from audit_compiler.pipeline import compile_and_run


FIXTURE = Path(__file__).parent / "fixtures" / "act_003.json"


class PipelineE2ETests(unittest.TestCase):
    def test_pipeline_compile_and_run_fixture(self) -> None:
        result = compile_and_run(FIXTURE.read_text(encoding="utf-8"))

        self.assertEqual(result["compiled_chain"].topological_order, ["ACT-003-S1", "ACT-003-S2", "ACT-003-S3"])
        self.assertEqual(len(result["written_prompts"]), 3)
        self.assertEqual(sorted(result["outputs"]), ["ACT-003-S1", "ACT-003-S2", "ACT-003-S3"])


if __name__ == "__main__":
    unittest.main()
