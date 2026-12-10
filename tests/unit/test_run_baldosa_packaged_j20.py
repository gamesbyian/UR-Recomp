#!/usr/bin/env python3
"""ROM-free state-machine coverage for bounded J20 plan generation."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from run_baldosa_packaged_j20 import plan_actions


class J20PlanTests(unittest.TestCase):
    def test_generated_plans_retain_required_witnesses(self):
        distinct = set()
        for seed in range(1000):
            plan, modes = plan_actions(seed)
            self.assertEqual((plan, modes), plan_actions(seed))
            self.assertEqual(plan[:3], ["create-mike", "create-andrew", "earn-and-return"])
            self.assertEqual(plan[-1], "read-mike-final")
            self.assertIn(len(plan), (9, 13))
            self.assertEqual(plan.count("invalid-join"), 1)
            self.assertIn(plan.count("read-andrew"), (1, 2))
            active = "mike"
            observed = set()
            switches = 0
            for action in plan[3:]:
                if action.startswith("switch-"):
                    target = action.split("-")[1]
                    self.assertNotEqual(target, active)
                    self.assertIn(target, ("mike", "andrew"))
                    active = target
                    switches += 1
                elif action.startswith("read-"):
                    self.assertEqual(action.split("-")[1], active)
                    observed.add(active)
                else:
                    self.assertEqual(action, "invalid-join")
                    self.assertEqual(active, "mike")
            self.assertEqual(observed, {"mike", "andrew"})
            self.assertEqual(active, "mike")
            self.assertEqual(switches, len(modes))
            self.assertTrue(all(mode in ("6", "7") for mode in modes))
            distinct.add(tuple(plan))
        self.assertGreaterEqual(len(distinct), 6)

    def test_ci_seed_exercises_two_round_trips(self):
        plan, modes = plan_actions(20261209)
        self.assertEqual(plan.count("switch-andrew"), 2)
        self.assertEqual(plan.count("switch-mike"), 2)
        self.assertEqual(len(modes), 4)
        self.assertGreater(plan.index("invalid-join"), plan.index("switch-mike"))


if __name__ == "__main__":
    unittest.main()
