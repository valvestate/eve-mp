# -*- coding: utf-8 -*-
"""Parser/round-trip tests for exact rational threshold literals in
LTLimProcessor's grammar (the RATIONAL token and the extended
signed_real production in ltllim_parser.py).

Covers the required literal set (1/2, -3/4, 1/3, 2, 0.5, 0.1), checking
both the parsed mathematical value (exact fractions.Fraction, no binary
float rounding anywhere in the path) and the format/parse round-trip via
tree_to_string -- since that string is exactly what mean_payoff's
format_threshold_exact/_solve_mp_existence embeds into a real query
formula downstream.
"""
import unittest
from fractions import Fraction

from core.ltllim_parser import LTLimProcessor


class TestRationalThresholdParsing(unittest.TestCase):
    """LimInfAvg(x) >= <literal> must parse to exactly the right Fraction,
    for every literal form the threshold grammar now supports."""

    CASES = [
        ("1/2", Fraction(1, 2)),
        ("-3/4", Fraction(-3, 4)),
        ("1/3", Fraction(1, 3)),
        ("2", Fraction(2, 1)),
        ("0.5", Fraction(1, 2)),
        ("0.1", Fraction(1, 10)),
    ]

    def setUp(self):
        self.processor = LTLimProcessor()

    def test_liminfavg_threshold_values(self):
        for literal, expected in self.CASES:
            with self.subTest(literal=literal):
                tree = self.processor.parse(f"LimInfAvg(x) >= {literal}")
                self.assertEqual(tree, ("LimInfAvg", "x", ">=", expected))
                self.assertIsInstance(tree[3], Fraction)

    def test_limsupavg_threshold_values(self):
        # Same signed_real production backs LimSupAvg too.
        for literal, expected in self.CASES:
            with self.subTest(literal=literal):
                tree = self.processor.parse(f"LimSupAvg(y) <= {literal}")
                self.assertEqual(tree, ("LimSupAvg", "y", "<=", expected))

    def test_one_third_is_not_binary_float_rounded(self):
        # The whole point: 1/3 has no exact binary float representation,
        # so if anything along the path went through float() first, this
        # would not come back out as the mathematically exact Fraction.
        tree = self.processor.parse("LimInfAvg(x) >= 1/3")
        self.assertEqual(tree[3], Fraction(1, 3))
        self.assertEqual(tree[3].numerator, 1)
        self.assertEqual(tree[3].denominator, 3)

    def test_zero_point_one_is_exact_not_binary_float_rounded(self):
        # float(0.1) is actually ~0.1000000000000000055511151231257827;
        # Fraction(float(0.1)) would reveal that as a huge, wrong
        # denominator. The grammar must never construct that intermediate.
        tree = self.processor.parse("LimInfAvg(x) >= 0.1")
        self.assertEqual(tree[3], Fraction(1, 10))
        self.assertEqual(tree[3].denominator, 10)


class TestRationalThresholdRoundTrip(unittest.TestCase):
    """Fraction -> tree_to_string -> re-parse must reproduce the exact
    same Fraction -- this is exactly the path a real query formula built
    by mean_payoff._solve_mp_existence takes (format_threshold_exact
    renders the Fraction into the formula string handed to the checker,
    which then parses it back with this same grammar)."""

    def setUp(self):
        self.processor = LTLimProcessor()

    def test_render_and_reparse_round_trip(self):
        for literal, expected in TestRationalThresholdParsing.CASES:
            with self.subTest(literal=literal):
                tree = self.processor.parse(f"LimInfAvg(x) >= {literal}")
                rendered = self.processor.tree_to_string(tree)
                tree2 = self.processor.parse(rendered)
                self.assertEqual(tree, tree2)
                self.assertEqual(tree2[3], expected)

    def test_format_threshold_exact_output_parses_back_exactly(self):
        # Exercises the actual producer (mean_payoff.format_threshold_exact)
        # against the actual consumer (this grammar), without needing
        # mean_payoff.py's own package on sys.path: str(Fraction) is
        # exactly what format_threshold_exact returns.
        for value in (Fraction(1, 2), Fraction(-3, 4), Fraction(2, 1), Fraction(1, 3)):
            with self.subTest(value=value):
                formatted = str(value)
                tree = self.processor.parse(f"LimInfAvg(x) >= {formatted}")
                self.assertEqual(tree[3], value)


if __name__ == "__main__":
    unittest.main()
