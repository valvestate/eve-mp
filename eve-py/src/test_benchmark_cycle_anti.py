"""Regression tests for the CYCLE-ANTI(n) generator (benchmarks/cycle_anti.py)
against its own independent analytic oracle -- the oracle is computed from
the mathematical definition (n's parity) only, never by calling the
solver, so a match here is a genuine end-to-end check of generator +
parser + solver.

n=2..5 mirrors the pre-existing hand-written
eve-py/src/experiments/cycle_anti_{2,3,4,5}.rml files (still present,
untouched, still covered by test_mean_payoff_cycle_anti.py); this file
instead exercises the *generator*, parsing its output directly from
memory rather than from those checked-in files.
"""
import unittest

import parsrml as game_spec
import ply.yacc as yacc

import mean_payoff as mp
from srml2lts import Arena2LTS
from srmlutil import updateLabM

from benchmarks.cycle_anti import generate_srml, expected_counts, analytic_oracle


def _reset_parsrml():
    game_spec.modules.clear()
    game_spec.environment.clear()
    game_spec.payoffs.clear()
    game_spec.propFormula.clear()
    game_spec.PFAlphabets.clear()
    game_spec.alphabets.clear()


def _load_text(srml_text):
    _reset_parsrml()
    yacc.parse(srml_text)
    M = Arena2LTS(game_spec.modules)
    updateLabM(M)
    return M


class TestCycleAntiGeneratorStructure(unittest.TestCase):
    """|S|=2^n, |E|=4^n, and every state has >=1 outgoing edge (SEPM/mean
    -payoff solving requires a total arena) -- for n=2..5."""

    def test_structural_counts(self):
        for n in (2, 3, 4, 5):
            with self.subTest(n=n):
                counts = expected_counts(n)
                lts = _load_text(generate_srml(n, "zero_0"))
                self.assertEqual(len(lts.vs), counts["state_count"], f"n={n} |S|")
                self.assertEqual(len(lts.es), counts["transition_count"], f"n={n} |E|")
                for v in lts.vs:
                    self.assertGreater(
                        len(lts.incident(v, mode="out")), 0,
                        f"n={n}: state {v['label']} has no outgoing edge",
                    )

    def test_generator_rejects_n_below_2(self):
        with self.assertRaises(ValueError):
            generate_srml(1)

    def test_generator_rejects_unknown_property_kind(self):
        with self.assertRaises(ValueError):
            generate_srml(2, property_kind="not_a_real_property")


class TestCycleAntiGeneratorGroundTruth(unittest.TestCase):
    """The generator's output, run through mean_payoff.py, must match
    analytic_oracle(n) exactly for n=2..5 -- both zero_0 and perfect."""

    def test_ground_truth_matches_oracle(self):
        for n in (2, 3, 4, 5):
            oracle = analytic_oracle(n)

            with self.subTest(n=n, query="nonempty"):
                lts = _load_text(generate_srml(n, "zero_0"))
                self.assertEqual(mp.solve_mp_nonemptiness(lts), oracle["nonempty"])

            with self.subTest(n=n, query="zero_0"):
                lts = _load_text(generate_srml(n, "zero_0"))
                self.assertEqual(mp.solve_e_nash_mp(lts), oracle["e_nash_zero_0"])
                lts = _load_text(generate_srml(n, "zero_0"))
                self.assertEqual(mp.solve_a_nash_mp(lts), oracle["a_nash_zero_0"])

            with self.subTest(n=n, query="perfect"):
                lts = _load_text(generate_srml(n, "perfect"))
                self.assertEqual(mp.solve_e_nash_mp(lts), oracle["e_nash_perfect"])
                lts = _load_text(generate_srml(n, "perfect"))
                self.assertEqual(mp.solve_a_nash_mp(lts), oracle["a_nash_perfect"])


if __name__ == "__main__":
    unittest.main()
