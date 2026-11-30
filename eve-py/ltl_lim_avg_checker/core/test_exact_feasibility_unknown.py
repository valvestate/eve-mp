"""An inconclusive SMT check must never become a negative feasibility result."""
import contextlib
import importlib.util
import io
import unittest
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import z3

from core.exact_feasibility import (
    ExactFeasibilityUnknownError,
    check_exact_feasibility,
)


class TestUnknownResult(unittest.TestCase):
    def check_unknown(self, candidate_support, phase):
        edge = ('s', 's')
        with patch.object(z3.Solver, 'check', return_value=z3.unknown), \
             patch.object(z3.Solver, 'reason_unknown', return_value='injected resource limit'):
            with self.assertRaisesRegex(ExactFeasibilityUnknownError, phase):
                check_exact_feasibility(
                    ['s'], [edge], lambda _: {'w': 1},
                    [('w', Fraction(1))], candidate_support=candidate_support,
                )

    def test_unknown_fixed_support_raises(self):
        self.check_unknown([('s', 's')], 'fixed-support certification')

    def test_unknown_full_search_raises(self):
        self.check_unknown(None, 'connected-support search')

    def test_sat_and_unsat_remain_distinct(self):
        edge = ('s', 's')
        for candidate in (None, [edge]):
            for bound, expected in ((1, True), (2, False)):
                with self.subTest(candidate=candidate, bound=bound):
                    result = check_exact_feasibility(
                        ['s'], [edge], lambda _: {'w': 1},
                        [('w', Fraction(bound))], candidate_support=candidate,
                    )
                    self.assertEqual(result.feasible, expected)


class TestUnknownExitStatus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location(
            'checker_unknown_exit_tests', Path(__file__).resolve().parents[1] / 'main.py',
        )
        cls.cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.cli)

    def test_ltl_unknown_is_error_without_verdict(self):
        def fail(*args, **kwargs):
            raise ExactFeasibilityUnknownError('injected unknown')

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = self.cli.verify_single(
                SimpleNamespace(complete_pipeline_with_product=fail), 'G F p', quiet=True,
            )
        self.assertEqual(status, 3)
        self.assertNotIn('-RESULT:', out.getvalue())
        self.assertIn('injected unknown', err.getvalue())

    def test_gr1_unknown_is_error_for_satisfaction_and_violation(self):
        for direction, entry in (('satisfy', 'verify_gr1'), ('violate', 'verify_gr1_violation')):
            with self.subTest(direction=direction):
                out, err = io.StringIO(), io.StringIO()
                argv = ['checker', '--temporal-mode', 'gr1', '--gr1-check', direction,
                        '--quiet', '(G F p) -> (G F p)']
                with patch('sys.argv', argv), \
                     patch.object(self.cli, entry, side_effect=ExactFeasibilityUnknownError('injected unknown')), \
                     contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    with self.assertRaises(SystemExit) as exit_status:
                        self.cli.main()
                self.assertEqual(exit_status.exception.code, 3)
                self.assertNotIn('-RESULT:', out.getvalue())
                self.assertIn('injected unknown', err.getvalue())

    def test_gr1_solver_unknown_propagates_through_both_real_backends(self):
        from core.QuantitativeKripkeStructure import QuantitativeKripkeStructure

        for entry, labels in ((self.cli.verify_gr1, {'p'}),
                              (self.cli.verify_gr1_violation, set())):
            with self.subTest(entry=entry.__name__):
                qks = QuantitativeKripkeStructure(
                    states={'s'}, init_state='s', edges={('s', 's')},
                    boolean_vars={'p'}, logical_formulas={'s': labels},
                    numeric_values={'s': {'w': 1}},
                )
                with patch.object(z3.Solver, 'check', return_value=z3.unknown), \
                     patch.object(z3.Solver, 'reason_unknown', return_value='injected resource limit'):
                    with self.assertRaises(ExactFeasibilityUnknownError):
                        entry(qks, 'true -> (G F p)', 'LimInfAvg(w) >= 1', quiet=True)


if __name__ == '__main__':
    unittest.main()
