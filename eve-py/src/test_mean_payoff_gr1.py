"""Check direct GR(1) E-/A-Nash against the CYCLE-ANTI analytic answers.

These exercise the SRML front end, punishment computation, restricted arenas,
and real checker subprocess. They are correctness checks, not timing runs.
The tautological assumption makes each existing recurrence property GR(1).
"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from benchmarks.cycle_anti import analytic_oracle, generate_srml


class TestMeanPayoffGr1(unittest.TestCase):
    def check_queries(self, n, property_kind):
        oracle = analytic_oracle(n)
        original = f":: G F {property_kind};"
        model = generate_srml(n, property_kind)
        self.assertEqual(model.count(original), 1)
        model = model.replace(original, f":: true -> (G F {property_kind});")
        with tempfile.TemporaryDirectory(prefix="eve-mp-gr1-test-") as folder:
            path = Path(folder) / "model.rml"
            path.write_text(model, encoding="utf-8")
            for query, name in (("e", "e_nash"), ("a", "a_nash")):
                with self.subTest(query=name):
                    result = oracle[f"{name}_{property_kind}"]
                    process = subprocess.run(
                        [sys.executable, "eve_mp.py", query, str(path), "-q",
                         "--temporal-mode", "gr1"],
                        cwd=Path(__file__).resolve().parent,
                        capture_output=True, text=True, timeout=30,
                    )
                    self.assertEqual(process.returncode, 0 if result else 1,
                                     process.stdout + process.stderr)
                    label = "E-Nash" if query == "e" else "A-Nash"
                    self.assertIn(f"{label}: {'YES' if result else 'NO'}", process.stdout)
                    self.assertEqual(process.stderr, "")

    def test_equilibrium_counterexample_to_recurrence(self):
        # Equilibria exist; some satisfy GF zero_0 and some violate it.
        self.check_queries(2, "zero_0")

    def test_all_equilibria_satisfy_recurrence(self):
        # Equilibria exist and all satisfy GF perfect.
        self.check_queries(2, "perfect")

    def test_a_nash_is_vacuously_true_without_equilibria(self):
        # Odd CYCLE-ANTI has no equilibrium: E-Nash NO, A-Nash YES.
        self.check_queries(3, "zero_0")


if __name__ == "__main__":
    unittest.main()
