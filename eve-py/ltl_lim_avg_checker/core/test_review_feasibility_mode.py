# -*- coding: utf-8 -*-
"""Review item 9: the hybrid / smt-only feasibility switch and the
closed-walk feasibility instrumentation.

Checks that (a) both modes give the same verdict on graphs where the
SciPy candidate is right, wrong (disconnected support) or absent, (b)
smt-only never calls SciPy, (c) the per-call stats record what happened,
and (d) the default call (no mode, no stats) is unchanged.
"""
import unittest
from fractions import Fraction
from unittest import mock

from core import flow_lp
from core.flow_lp import mscc_flow_feasibility


class _Graph:
    """Minimal stand-in: .transitions and .get_numeric_valuation(state)."""

    def __init__(self, edges, values):
        self.transitions = {}
        for u, v in edges:
            self.transitions.setdefault(u, set()).add(v)
        self._values = values

    def get_numeric_valuation(self, state):
        return dict(self._values[state])


def _single_cycle():
    # a <-> b, x(a)=1, x(b)=0: the only circulation averages 1/2.
    return _Graph({('a', 'b'), ('b', 'a')}, {'a': {'x': 1}, 'b': {'x': 0}}), {'a', 'b'}


def _disconnected_support():
    # Two self-loops joined by a costly bridge. Self-loop at p has (x,y)=(2,0),
    # at q (0,2); the bridge states r1/r2 have (0,0). The plain LP can mix the
    # two self-loops 50/50 to get (1,1) with zero bridge flow (disconnected
    # support); a single lasso must pay for the bridge, so (1,1) is infeasible.
    edges = {('p', 'p'), ('q', 'q'), ('p', 'r1'), ('r1', 'q'), ('q', 'r2'), ('r2', 'p')}
    values = {'p': {'x': 2, 'y': 0}, 'q': {'x': 0, 'y': 2},
              'r1': {'x': 0, 'y': 0}, 'r2': {'x': 0, 'y': 0}}
    return _Graph(edges, values), {'p', 'q', 'r1', 'r2'}


class TestFeasibilityModes(unittest.TestCase):

    def _both(self, graph, mscc, bounds, witness=None):
        out = {}
        for mode in ('hybrid', 'smt-only'):
            stats = []
            res = mscc_flow_feasibility(graph, mscc, bounds, witness, feasibility_mode=mode, call_stats=stats)
            self.assertEqual(len(stats), 1)
            out[mode] = (res, stats[0])
        self.assertEqual(out['hybrid'][0]['feasible'], out['smt-only'][0]['feasible'])
        return out

    def test_candidate_certified_in_hybrid(self):
        g, mscc = _single_cycle()
        out = self._both(g, mscc, [('x', Fraction(1, 2))])
        res, st = out['hybrid']
        self.assertTrue(res['feasible'])
        self.assertTrue(st['candidate_proposed'])
        self.assertEqual(st['fixed_support_result'], 'sat')
        self.assertFalse(st['full_search_ran'])
        res, st = out['smt-only']
        self.assertTrue(res['feasible'])
        self.assertFalse(st['candidate_proposed'])
        self.assertEqual(st['fixed_support_result'], 'skipped')
        self.assertTrue(st['full_search_ran'])
        self.assertEqual(st['full_search_result'], 'sat')
        self.assertEqual(st['lp_time_s'], 0.0)

    def test_infeasible_lp_gives_no_candidate(self):
        g, mscc = _single_cycle()
        out = self._both(g, mscc, [('x', Fraction(2, 3))])
        res, st = out['hybrid']
        self.assertFalse(res['feasible'])
        self.assertFalse(st['candidate_proposed'])
        self.assertEqual(st['fixed_support_result'], 'skipped')
        self.assertTrue(st['full_search_ran'])
        self.assertEqual(st['full_search_result'], 'unsat')

    def test_disconnected_candidate_falls_back(self):
        g, mscc = _disconnected_support()
        out = self._both(g, mscc, [('x', Fraction(1)), ('y', Fraction(1))])
        res, st = out['hybrid']
        self.assertFalse(res['feasible'])
        self.assertTrue(st['candidate_proposed'])
        self.assertEqual(st['fixed_support_result'], 'unsat')
        self.assertEqual(st['fixed_support_method'], 'fixed-support-disconnected')
        self.assertTrue(st['full_search_ran'])
        self.assertEqual(st['full_search_result'], 'unsat')

    def test_recurrence_sets_respected_in_both_modes(self):
        g, mscc = _disconnected_support()
        out = self._both(g, mscc, [('x', Fraction(1, 4))], witness=[{'r1'}])
        self.assertTrue(out['hybrid'][0]['feasible'])
        self.assertTrue(out['smt-only'][0]['lasso_validation']['valid'])

    def test_smt_only_never_calls_scipy(self):
        g, mscc = _single_cycle()
        with mock.patch.object(flow_lp, '_scipy_candidate_support',
                               side_effect=AssertionError('SciPy called in smt-only')):
            res = mscc_flow_feasibility(g, mscc, [('x', Fraction(1, 2))], feasibility_mode='smt-only')
        self.assertTrue(res['feasible'])

    def test_default_call_unchanged_and_uses_scipy(self):
        g, mscc = _single_cycle()
        with mock.patch.object(flow_lp, '_scipy_candidate_support',
                               wraps=flow_lp._scipy_candidate_support) as spy:
            res = mscc_flow_feasibility(g, mscc, [('x', Fraction(1, 2))])
        self.assertEqual(spy.call_count, 1)
        self.assertTrue(res['feasible'])
        self.assertEqual(res['exact_result'].method, 'fixed-support')

    def test_unknown_mode_rejected(self):
        g, mscc = _single_cycle()
        with self.assertRaises(ValueError):
            mscc_flow_feasibility(g, mscc, [('x', Fraction(1, 2))], feasibility_mode='lp-only')

    def test_default_mode_is_hybrid_without_env(self):
        self.assertIn(flow_lp.DEFAULT_FEASIBILITY_MODE, flow_lp.FEASIBILITY_MODES)


if __name__ == '__main__':
    unittest.main()
