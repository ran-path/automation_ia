from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from audit_compiler.models import Activity
from audit_compiler.stage2_chain import CycleError, compile_chain


FIXTURE = Path(__file__).parent / "fixtures" / "act_003.json"


def load_activity() -> Activity:
    return Activity.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))


class Stage2ChainTests(unittest.TestCase):
    def test_act_003_conditional_edge_is_flagged_and_excluded_from_sort(self) -> None:
        result = compile_chain(load_activity())

        self.assertEqual(result.topological_order, ["ACT-003-S1", "ACT-003-S2", "ACT-003-S3"])
        self.assertEqual(
            result.conditional_edges_requiring_iteration_design,
            [
                {
                    "from": "ACT-003-S3",
                    "to": "ACT-003-S2",
                    "reason": "Fraud Risk Inventory (scenarios and indicators to incorporate into risk register on second pass)",
                }
            ],
        )
        self.assertEqual(len(result.compiled_chain), 3)
        self.assertEqual(result.compiled_chain[1].merged_subtasks, ["ACT-003-S2"])
        self.assertTrue(result.compiled_chain[1].human_checkpoint_after)

    def test_non_conditional_cycle_raises_cycle_error_with_edges(self) -> None:
        raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
        cyclic = copy.deepcopy(raw)
        s2_iterative = cyclic["subtasks"][1]["ai_inputs"][3]
        s2_iterative.pop("conditional")
        s2_iterative["source"] = "ACT-003-S3 output"

        with self.assertRaises(CycleError) as ctx:
            compile_chain(Activity.model_validate(cyclic))

        message = str(ctx.exception)
        self.assertIn("Hard-edge graph is not a DAG", message)
        self.assertIn("ACT-003-S2->ACT-003-S3", message)
        self.assertIn("ACT-003-S3->ACT-003-S2", message)


if __name__ == "__main__":
    unittest.main()
