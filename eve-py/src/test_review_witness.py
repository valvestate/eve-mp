# -*- coding: utf-8 -*-
"""Review item 11: eve_mp.py --witness-out on ROBOT-CORRIDOR(2).

The E-Nash witness must be an equilibrium outcome in which each robot's
mean payoff is at least the punishment value 1/2 and which satisfies
GF progress_1 & GF progress_2 (checked independently by
scripts/check_witness.py: SRML command replay, payoffs from the payoffs
block, Spot on the lasso word). Also checks that omitting the flag writes
no witness and leaves the verdict line unchanged."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent
ROOT = SRC.parent.parent
MODEL = SRC / "experiments" / "final_v1" / "robot_corridor_2.rml"
CHECKER = ROOT / "scripts" / "check_witness.py"


def _run(args):
    return subprocess.run([sys.executable, "eve_mp.py", *args], cwd=SRC, capture_output=True,
                          text=True, timeout=120)


def _check(witness, model):
    p = subprocess.run([sys.executable, str(CHECKER), str(witness), str(model), "--min-payoff", "1/2"],
                       capture_output=True, text=True, timeout=120)
    return p.returncode, json.loads(p.stdout)


class TestWitnessExport(unittest.TestCase):

    def test_enash_ltl_witness(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "w.json"
            p = _run(["e", str(MODEL), "-q", "--witness-out", str(out)])
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn("E-Nash: YES", p.stdout)
            self.assertIn("Witness (ltl)", p.stdout)
            w = json.loads(out.read_text())
            self.assertTrue(w["verdict"])
            self.assertEqual(w["z"], {"R1": "1/2", "R2": "1/2"})
            self.assertTrue(w["validate_lasso"]["valid"])
            self.assertTrue(w["checker_witness"]["temporal_justification"]["period_visits_accepting_product_state"])
            rc, report = _check(out, MODEL)
            self.assertEqual(rc, 0, report)
            self.assertTrue(report["property_holds_on_lasso"])

    def test_enash_gr1_witness_and_anash_counterexample(self):
        model_text = MODEL.read_text()
        original = ":: (G F progress_1) and (G F progress_2);"
        self.assertEqual(model_text.count(original), 1)
        with tempfile.TemporaryDirectory() as d:
            model = Path(d) / "rc2_gr1.rml"
            model.write_text(model_text.replace(original, ":: true -> ((G F progress_1) and (G F progress_2));"))
            for query, verdict_line, expect_rc in (("e", "E-Nash: YES", 0), ("a", "A-Nash: NO", 1)):
                with self.subTest(query=query):
                    out = Path(d) / f"w_{query}.json"
                    p = _run([query, str(model), "-q", "--temporal-mode", "gr1", "--witness-out", str(out)])
                    self.assertEqual(p.returncode, expect_rc, p.stdout + p.stderr)
                    self.assertIn(verdict_line, p.stdout)
                    w = json.loads(out.read_text())
                    self.assertTrue(w["validate_lasso"]["valid"])
                    self.assertTrue(w["checker_witness"]["temporal_justification"]["ok"])
                    rc, report = _check(out, model)
                    self.assertEqual(rc, 0, report)

    def test_no_witness_by_default_and_none_for_anash_yes(self):
        with tempfile.TemporaryDirectory() as d:
            p = _run(["e", str(MODEL), "-q"])
            self.assertEqual(p.returncode, 0)
            self.assertNotIn("Witness", p.stdout)
            self.assertEqual(os.listdir(d), [])
            either = SRC / "experiments" / "generated" / "robot_corridor_either_2.rml"
            out = Path(d) / "w.json"
            p = _run(["a", str(either), "-q", "--witness-out", str(out)])
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)  # A-Nash YES: no counterexample
            w = json.loads(out.read_text())
            self.assertIsNone(w["witness"])


if __name__ == "__main__":
    unittest.main()
