# -*- coding: utf-8 -*-
"""Tests for local_lp.py's chi-literal parsing, focused on exact rational
threshold support: _parse_conjunction must produce exact fractions.Fraction
values (not float) for every literal form the grammar now accepts."""
import unittest
from fractions import Fraction

from core.local_lp import _parse_conjunction, check_feasibility


class TestParseConjunctionRational(unittest.TestCase):
    def test_all_required_literal_forms(self):
        cases = [
            ("LimInfAvg(x) >= 1/2", Fraction(1, 2)),
            ("LimInfAvg(x) >= -3/4", Fraction(-3, 4)),
            ("LimInfAvg(x) >= 1/3", Fraction(1, 3)),
            ("LimInfAvg(x) >= 2", Fraction(2, 1)),
            ("LimInfAvg(x) >= 0.5", Fraction(1, 2)),
            ("LimInfAvg(x) >= 0.1", Fraction(1, 10)),
        ]
        for formula, expected in cases:
            with self.subTest(formula=formula):
                bounds = _parse_conjunction(formula)
                self.assertEqual(bounds, [("x", ">=", expected)])
                self.assertIsInstance(bounds[0][2], Fraction)

    def test_conjunction_of_rational_and_integer(self):
        bounds = _parse_conjunction("(LimInfAvg(a) >= 1/2) ∧ (LimInfAvg(b) >= 2)")
        self.assertEqual(bounds, [("a", ">=", Fraction(1, 2)), ("b", ">=", Fraction(2, 1))])

    def test_negated_rational_literal_folds_operator(self):
        bounds = _parse_conjunction("¬LimInfAvg(x) < 1/2")
        self.assertEqual(bounds, [("x", ">=", Fraction(1, 2))])


class TestCheckFeasibilityWithRationalThreshold(unittest.TestCase):
    def test_half_threshold_feasible_on_exact_boundary(self):
        # A single cycle vector with x exactly 1/2 (as float, since
        # ProductAutomaton.compute_cycle_values already produces float
        # cycle vectors -- 0.5 is exactly representable in binary, so
        # this checks the LP layer's own float64 boundary is not lossy
        # for this benchmark's actual threshold).
        result = check_feasibility(
            cycle_vectors=[{"x": 0.5}],
            variables=["x"],
            limit_avg_formula="LimInfAvg(x) >= 1/2",
        )
        self.assertTrue(result["success"])
        self.assertTrue(result["feasible"])

    def test_third_threshold_infeasible_when_out_of_reach(self):
        result = check_feasibility(
            cycle_vectors=[{"x": 0.0}],
            variables=["x"],
            limit_avg_formula="LimInfAvg(x) >= 1/3",
        )
        self.assertTrue(result["success"])
        self.assertFalse(result["feasible"])


if __name__ == "__main__":
    unittest.main()
