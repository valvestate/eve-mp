# -*- coding: utf-8 -*-
'Run from ltl_lim_avg_checker/: python -m unittest test_main_qks_rational'





import json
import os
import tempfile
import unittest
from fractions import Fraction

import main


def _write_qks(numeric_values):
    """A minimal single-state, self-looping QKS JSON fixture with the
    given numeric_values (already JSON-serializable: int/float/str)."""
    data = {
        "states": ["s0"],
        "init_state": "s0",
        "edges": [["s0", "s0"]],
        "boolean_vars": [],
        "logical_formulas": {"s0": []},
        "numeric_values": {"s0": numeric_values},
    }
    fd, path = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
    return path


class TestQksJsonRationalIngestion(unittest.TestCase):
    def _load_and_check(self, numeric_values, expected):
        path = _write_qks(numeric_values)
        try:
            qks = main.load_qks_from_file(path)
        finally:
            os.remove(path)
        got = qks.numeric_values["s0"]
        for var, expected_value in expected.items():
            self.assertEqual(got[var], expected_value)
            self.assertIsInstance(got[var], type(expected_value))
        return got

    def test_decimal_point_one_is_exact_tenth_not_binary_float(self):
        got = self._load_and_check({"x": 0.1}, {"x": Fraction(1, 10)})
        # The whole point: float(0.1) is NOT exactly 1/10 (it's the
        # nearest binary double), so this must differ from what a
        # float()-narrowing implementation would have produced.
        self.assertNotEqual(Fraction(0.1), Fraction(1, 10))
        self.assertEqual(got["x"], Fraction(1, 10))

    def test_p_over_q_string_syntax_one_third(self):
        self._load_and_check({"x": "1/3"}, {"x": Fraction(1, 3)})

    def test_p_over_q_string_syntax_two_sevenths(self):
        self._load_and_check({"x": "2/7"}, {"x": Fraction(2, 7)})

    def test_negative_rational_value(self):
        self._load_and_check({"x": -0.1}, {"x": Fraction(-1, 10)})
        self._load_and_check({"x": "-2/7"}, {"x": Fraction(-2, 7)})

    def test_integers_remain_exact_ints(self):
        got = self._load_and_check({"x": 3, "y": -4}, {"x": 3, "y": -4})
        self.assertIsInstance(got["x"], int)
        self.assertNotIsInstance(got["x"], bool)

    def test_mixed_int_and_rational_state(self):
        got = self._load_and_check(
            {"a": 2, "b": 0.1, "c": "1/3"},
            {"a": 2, "b": Fraction(1, 10), "c": Fraction(1, 3)},
        )
        self.assertEqual(got, {"a": 2, "b": Fraction(1, 10), "c": Fraction(1, 3)})

    def test_bool_is_rejected_not_silently_coerced(self):
        path = _write_qks({"x": True})
        try:
            with self.assertRaises(SystemExit):
                main.load_qks_from_file(path)
        finally:
            os.remove(path)


if __name__ == "__main__":
    unittest.main()
