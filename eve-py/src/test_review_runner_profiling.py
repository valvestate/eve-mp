# -*- coding: utf-8 -*-
"""Review additions to sweep/runner.py and mp_profiling.py (items 9/11):
per-entry measured_reps and feasibility_mode, and the feasibility
aggregate in profile records. Default behaviour must be unchanged."""
import json
import os
import tempfile
import unittest

import mp_profiling
from sweep import runner


def _entry(eid, **extra):
    e = {"experiment_id": eid, "instance_path": "x.rml", "query_type": "e_nash"}
    e.update(extra)
    return e


class TestRunnerPlan(unittest.TestCase):

    def test_default_schedule_unchanged(self):
        entries = [_entry("a"), _entry("b")]
        plan = [(e["experiment_id"], w, r) for e, w, r in runner.plan_runs(entries, 2, 1)]
        self.assertEqual(plan, [("a", True, 0), ("b", True, 0),
                                ("a", False, 0), ("b", False, 0),
                                ("a", False, 1), ("b", False, 1)])

    def test_per_entry_measured_reps(self):
        entries = [_entry("a"), _entry("b", measured_reps=1), _entry("c", measured_reps=3)]
        plan = [(e["experiment_id"], r) for e, w, r in runner.plan_runs(entries, 2, 0)]
        self.assertEqual(plan, [("a", 0), ("b", 0), ("c", 0), ("a", 1), ("c", 1), ("c", 2)])

    def test_seed_shuffle_is_deterministic(self):
        entries = [_entry(x) for x in "abcdef"]
        p1 = [e["experiment_id"] for e, _, _ in runner.plan_runs(entries, 1, 0, seed=7)]
        p2 = [e["experiment_id"] for e, _, _ in runner.plan_runs(entries, 1, 0, seed=7)]
        self.assertEqual(p1, p2)

    def test_manifest_validation(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "m.json")
            for bad in ({"feasibility_mode": "lp"}, {"measured_reps": -1}, {"measured_reps": "3"}):
                with open(path, "w") as f:
                    json.dump({"entries": [_entry("a", **bad)]}, f)
                with self.assertRaises(ValueError):
                    runner.load_manifest(path)
            with open(path, "w") as f:
                json.dump({"entries": [_entry("a", feasibility_mode="smt-only", measured_reps=3)]}, f)
            runner.load_manifest(path)


class TestFeasibilityMerge(unittest.TestCase):

    def test_merge_and_record(self):
        profile = mp_profiling.new_profile()
        profile["feasibility"] = mp_profiling.new_feasibility_block("hybrid")
        calls = [
            {"candidate_proposed": True, "fixed_support_result": "sat", "full_search_ran": False,
             "lp_time_s": 0.5, "fixed_support_time_s": 0.25, "full_search_time_s": 0.0,
             "feasibility_time_s": 1.0, "total_time_s": 1.5},
            {"candidate_proposed": True, "fixed_support_result": "unsat", "full_search_ran": True,
             "full_search_result": "unsat", "lp_time_s": 0.5, "fixed_support_time_s": 0.25,
             "full_search_time_s": 2.0, "feasibility_time_s": 3.0, "total_time_s": 3.0},
            {"candidate_proposed": False, "fixed_support_result": "skipped", "full_search_ran": True,
             "full_search_result": "sat", "full_search_time_s": 1.0, "feasibility_time_s": 1.0,
             "total_time_s": 1.25},
        ]
        mp_profiling.merge_checker_metrics(profile, 4.0, {"feasibility_calls": calls}, "ltl")
        f = profile["feasibility"]
        self.assertEqual((f["calls"], f["candidates_proposed"], f["fixed_support_sat"],
                          f["fixed_support_unsat"], f["fixed_support_skipped"]), (3, 2, 1, 1, 1))
        self.assertEqual((f["full_search_runs"], f["full_search_sat"], f["full_search_unsat"]), (2, 1, 1))
        self.assertAlmostEqual(f["lp_time_s"], 1.0)
        self.assertAlmostEqual(f["full_search_z3_time_s"], 3.0)
        self.assertAlmostEqual(f["feasibility_time_s"], 5.0)
        record = mp_profiling.build_record(instance="x", query_type="e", result=True,
                                           total_wall_time_s=5.0, profile=profile)
        self.assertEqual(record["feasibility"]["mode"], "hybrid")
        json.dumps(record)

    def test_record_shape_unchanged_without_feasibility(self):
        record = mp_profiling.build_record(instance="x", query_type="e", result=True,
                                           total_wall_time_s=1.0, profile=mp_profiling.new_profile())
        self.assertNotIn("feasibility", record)
        self.assertNotIn("witness_summary", record)
        mp_profiling.merge_checker_metrics(None, 1.0, {"feasibility_calls": []}, "ltl")


if __name__ == "__main__":
    unittest.main()
