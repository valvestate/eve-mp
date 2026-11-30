# -*- coding: utf-8 -*-
'Regression + coverage tests for core/exact_feasibility.py, the one\ncommon exact finite-memory feasibility checker, and for its wiring into\ncore/flow_lp.mscc_flow_feasibility and core/gr1_checker.check_gr1 (the\ntwo production call sites every mean-payoff-only, generic-LTL, and\ndirect-GR(1) query eventually routes through).'







import contextlib
import io
import unittest
from fractions import Fraction

import numpy as np
from scipy.optimize import linprog

from core.QuantitativeKripkeStructure import QuantitativeKripkeStructure
from core.exact_feasibility import (
    build_lasso_witness,
    check_exact_feasibility,
    validate_lasso,
)
from core.flow_lp import mscc_flow_feasibility
from core.gr1_checker import check_gr1, parse_gr1
from core.ltllim_parser import EnhancedLTLimProcessor

_WSL_SCRIPT_PATH = '/home/artifact-user/ltl_to_nbw.py'  # unused (local Spot backend), kept for signature compat


# ---------------------------------------------------------------------------
                                                                  
# EDGE-weighted (not source-vertex-charged) 2-state graph --
#   a->a weight (1,0);  b->b weight (0,1);  a->b weight (0,0);  b->a weight (0,0)
# Edge weights, not vertex weights, are essential here: a->b/b->a must
# carry a DIFFERENT weight than either endpoint's own self-loop, which is
# exactly what lets "route flow through the connector instead" dilute
# the average -- see this module's docstring and
# core/exact_feasibility.py's own module docstring for why a purely
# per-source-vertex-charged model cannot even express this counterexample.
# ---------------------------------------------------------------------------
_AB_EDGES = [('a', 'a'), ('b', 'b'), ('a', 'b'), ('b', 'a')]
_AB_WEIGHTS = {
    ('a', 'a'): {'w1': Fraction(1), 'w2': Fraction(0)},
    ('b', 'b'): {'w1': Fraction(0), 'w2': Fraction(1)},
    ('a', 'b'): {'w1': Fraction(0), 'w2': Fraction(0)},
    ('b', 'a'): {'w1': Fraction(0), 'w2': Fraction(0)},
}


def _ab_weight(e):
    return _AB_WEIGHTS[e]


def _plain_flow_lp_feasible(vertices, edges, weight_fn, bounds, tol=1e-9):
    'EVE-MP verification utilities.'






    edges = list(edges)
    vertices = list(vertices)
    index = {v: i for i, v in enumerate(vertices)}
    n_v, n_e = len(vertices), len(edges)

    A_eq = np.zeros((n_v + 1, n_e))
    for j, (u, v) in enumerate(edges):
        A_eq[index[u], j] -= 1.0
        A_eq[index[v], j] += 1.0
    A_eq[n_v, :] = 1.0
    b_eq = np.zeros(n_v + 1)
    b_eq[n_v] = 1.0

    A_ub, b_ub = [], []
    for var, c in bounds:
        row = [-float(weight_fn(e).get(var, 0)) for e in edges]
        A_ub.append(row)
        b_ub.append(-float(c))

    result = linprog(
        c=np.zeros(n_e),
        A_ub=(np.array(A_ub) if A_ub else None),
        b_ub=(np.array(b_ub) if b_ub else None),
        A_eq=A_eq, b_eq=b_eq,
        bounds=[(0, None)] * n_e,
        method='highs',
    )
    return bool(result.success)


class TestDisconnectedSupportRegression(unittest.TestCase):
    'EVE-MP verification utilities.'



    def test_plain_lp_wrongly_accepts_disconnected_solution(self):
        bounds = [('w1', Fraction(1, 2)), ('w2', Fraction(1, 2))]
        self.assertTrue(
            _plain_flow_lp_feasible(['a', 'b'], _AB_EDGES, _ab_weight, bounds),
            "test setup: the connectivity-free LP is expected to accept "
            "x_aa=1/2, x_bb=1/2 (disconnected) at this exact boundary",
        )

    def test_exact_checker_rejects_disconnected_solution(self):
        bounds = [('w1', Fraction(1, 2)), ('w2', Fraction(1, 2))]
        result = check_exact_feasibility(['a', 'b'], _AB_EDGES, _ab_weight, bounds)
        self.assertFalse(result.feasible)

    def test_exact_checker_rejects_even_when_scipy_hint_is_the_disconnected_support(self):
        # A wrong/disconnected candidate_support hint must fall through
        # to the full exact search, never be trusted on its own.
        bounds = [('w1', Fraction(1, 2)), ('w2', Fraction(1, 2))]
        result = check_exact_feasibility(
            ['a', 'b'], _AB_EDGES, _ab_weight, bounds,
            candidate_support=[('a', 'a'), ('b', 'b')],
        )
        self.assertFalse(result.feasible)

    def test_production_flow_lp_regression_on_state_charged_hub_graph(self):
        """The SAME disconnected-support defect, reproduced through the
        REAL production entry point (core.flow_lp.mscc_flow_feasibility,
        as called by core/gr1_checker.py and core/ltllim_parser.py) under
        EVE-MP's actual state-charged (weight-per-source-vertex) QKS
        convention -- via an explicit "connector hub" state c whose own
        weight (0,0) differs from both a's (1,0) and b's (0,1), so
        routing through it dilutes BOTH averages exactly as the edge-
        weighted a/b example's zero-weight connectors do (mirrors that
        example's two-threshold shape precisely -- a single threshold on
        one shared variable is trivially satisfiable from state a alone
        without ever needing b, so it would not actually exercise this
        defect; see this file's module docstring)."""

        class _FakeProduct:
            def __init__(self, transitions, values):
                self.transitions = transitions
                self._values = values

            def get_numeric_valuation(self, u):
                return dict(self._values[u])

        product = _FakeProduct(
            transitions={'a': {'a', 'c'}, 'c': {'a', 'b'}, 'b': {'c', 'b'}},
            values={'a': {'w1': 1.0, 'w2': 0.0}, 'b': {'w1': 0.0, 'w2': 1.0}, 'c': {'w1': 0.0, 'w2': 0.0}},
        )
        mscc = {'a', 'b', 'c'}
        bounds = [('w1', Fraction(1, 2)), ('w2', Fraction(1, 2))]

        result = mscc_flow_feasibility(product, mscc, bounds)
        self.assertFalse(result['feasible'],
                          "any circulation meeting w1>=1/2 AND w2>=1/2 simultaneously forces "
                          "zero flow through the connector c, so the only candidate support "
                          "is the disconnected {a->a, b->b} pair -- must be rejected")


class TestConnectedFeasibleCases(unittest.TestCase):
    """Section 10.2/10.3: connected witnesses must still be accepted."""

    def test_connected_version_with_slack_is_sat(self):
        bounds = [('w1', Fraction(1, 4)), ('w2', Fraction(1, 4))]
        result = check_exact_feasibility(['a', 'b'], _AB_EDGES, _ab_weight, bounds)
        self.assertTrue(result.feasible)
        active = set()
        for (u, v) in result.support:
            active.add(u)
            active.add(v)
        self.assertEqual(active, {'a', 'b'})

    def test_connected_version_with_helpful_connectors_is_sat(self):
        # Same self-loop weights, but connectors now carry weight (1,1)
        # -- "sufficiently good" -- so even the TIGHT (1/2,1/2) threshold
        # is trivially satisfied by routing entirely through the
        # connector 2-cycle a<->b.
        weights = dict(_AB_WEIGHTS)
        weights[('a', 'b')] = {'w1': Fraction(1), 'w2': Fraction(1)}
        weights[('b', 'a')] = {'w1': Fraction(1), 'w2': Fraction(1)}
        bounds = [('w1', Fraction(1, 2)), ('w2', Fraction(1, 2))]
        result = check_exact_feasibility(['a', 'b'], _AB_EDGES, lambda e: weights[e], bounds)
        self.assertTrue(result.feasible)

    def test_proper_strongly_connected_subset_of_larger_bad_scc(self):
        """p<->q<->r<->p forms one SCC; p and q both carry weight 1, r
        carries -100. The whole-SCC circulation cannot meet w>=1 (r drags
        it down), but the proper strongly-connected SUBSET {p,q} (edges
        p->q, q->p only) does, exactly at the boundary -- and does not
        need r at all."""
        weights = {
            ('p', 'q'): {'w': Fraction(1)}, ('q', 'p'): {'w': Fraction(1)},
            ('p', 'r'): {'w': Fraction(1)}, ('r', 'p'): {'w': Fraction(-100)},
            ('q', 'r'): {'w': Fraction(1)}, ('r', 'q'): {'w': Fraction(-100)},
        }
        edges = list(weights)
        bounds = [('w', Fraction(1))]
        result = check_exact_feasibility(['p', 'q', 'r'], edges, lambda e: weights[e], bounds)
        self.assertTrue(result.feasible)
        active = set()
        for (u, v) in result.support:
            active.add(u)
            active.add(v)
        self.assertEqual(active, {'p', 'q'}, "the witness must avoid r entirely")
        self.assertEqual(result.value_point['w'], Fraction(1))


class TestZeroFlowCannotFakeConnectivity(unittest.TestCase):
    """Section 10.4: an edge structurally present in a candidate support
    does not "count" toward connectivity unless it can actually carry
    strictly positive flow -- x_e>0 for e in F is enforced exactly, not
    approximated by treating F's mere presence in the edge list as
    sufficient."""

    def test_structurally_connected_candidate_with_forced_zero_flow_still_rejected(self):
        bounds = [('w1', Fraction(1, 2)), ('w2', Fraction(1, 2))]
        # The candidate nominally spans all 4 edges (including both
        # connectors), which LOOKS strongly connected as a static graph
        # -- but at this threshold the only LP-feasible point forces
        # both connectors to exactly zero, so x_e>0 cannot hold for them.
        result = check_exact_feasibility(
            ['a', 'b'], _AB_EDGES, _ab_weight, bounds,
            candidate_support=_AB_EDGES,
        )
        self.assertFalse(result.feasible)


class TestRecurrenceRequiresConnectedSupport(unittest.TestCase):
    """Section 10.5/10.6: a single (Buchi) or generalized (multiple)
    recurrence witness set must lie within the SAME connected positive
    support, not merely receive positive flow independently."""

    _WEIGHTS = {
        ('a', 'a'): {'w': Fraction(1)}, ('b', 'b'): {'w': Fraction(1)},
        ('a', 'c'): {'w': Fraction(1)}, ('c', 'a'): {'w': Fraction(0)},
        ('b', 'c'): {'w': Fraction(1)}, ('c', 'b'): {'w': Fraction(0)},
    }
    _EDGES = list(_WEIGHTS)

    def _w(self, e):
        return self._WEIGHTS[e]

    def test_single_accepting_state_outside_every_feasible_support_is_unsat(self):
        # c can never carry positive flow once w>=1 is required (exactly
        # the disconnected-support argument above), so a recurrence
        # requirement on {c} alone is unsatisfiable.
        bounds = [('w', Fraction(1))]
        result = check_exact_feasibility(['a', 'b', 'c'], self._EDGES, self._w, bounds,
                                          required_witness_sets=[{'c'}])
        self.assertFalse(result.feasible)

    def test_generalized_buchi_sets_split_across_disconnected_supports_is_unsat(self):
        # {a} and {b} can each independently get positive flow (their own
        # self-loops), which is all the OLD "positive flow per set"
        # check required -- but under w>=1 they can never be part of ONE
        # connected support (the only connector, through c, is forced to
        # zero). Must be rejected.
        bounds = [('w', Fraction(1))]
        result = check_exact_feasibility(['a', 'b', 'c'], self._EDGES, self._w, bounds,
                                          required_witness_sets=[{'a'}, {'b'}])
        self.assertFalse(result.feasible)

    def test_generalized_buchi_sets_within_one_connected_support_is_sat(self):
        # Relaxing the bound lets the witness route through c (positive
        # p1=p2 flow), connecting a and b into one strongly connected
        # support that still visits both.
        bounds = [('w', Fraction(1, 4))]
        result = check_exact_feasibility(['a', 'b', 'c'], self._EDGES, self._w, bounds,
                                          required_witness_sets=[{'a'}, {'b'}])
        self.assertTrue(result.feasible)
        active = set()
        for (u, v) in result.support:
            active.add(u)
            active.add(v)
        self.assertEqual(active, {'a', 'b', 'c'})


class TestExactEqualityBoundaries(unittest.TestCase):
    """Section 10.8: exact rational equality boundaries, including
    negative thresholds -- never routed through float()."""

    def test_one_third_boundary(self):
        weights = {('p', 'q'): {'w': Fraction(2, 3)}, ('q', 'p'): {'w': Fraction(0)}}
        result = check_exact_feasibility(['p', 'q'], list(weights), lambda e: weights[e],
                                          [('w', Fraction(1, 3))])
        self.assertTrue(result.feasible)
        self.assertEqual(result.value_point['w'], Fraction(1, 3))

    def test_two_sevenths_boundary(self):
        weights = {('p', 'q'): {'w': Fraction(4, 7)}, ('q', 'p'): {'w': Fraction(0)}}
        result = check_exact_feasibility(['p', 'q'], list(weights), lambda e: weights[e],
                                          [('w', Fraction(2, 7))])
        self.assertTrue(result.feasible)
        self.assertEqual(result.value_point['w'], Fraction(2, 7))

    def test_negative_rational_threshold(self):
        weights = {('p', 'p'): {'w': Fraction(-1, 2)}}
        result = check_exact_feasibility(['p'], list(weights), lambda e: weights[e],
                                          [('w', Fraction(-3, 4))])
        self.assertTrue(result.feasible)
        self.assertEqual(result.value_point['w'], Fraction(-1, 2))

    def test_negative_rational_threshold_infeasible_just_below(self):
        weights = {('p', 'p'): {'w': Fraction(-1, 2)}}
        result = check_exact_feasibility(['p'], list(weights), lambda e: weights[e],
                                          [('w', Fraction(-1, 3))])
        self.assertFalse(result.feasible)


class TestLassoConstruction(unittest.TestCase):
    """Section 10.9: a constructed lasso's own independently recomputed
    mean payoff matches the checker's value_point exactly."""

    def test_lasso_mean_payoff_matches_exactly(self):
        bounds = [('w1', Fraction(1, 4)), ('w2', Fraction(1, 4))]
        result = check_exact_feasibility(['a', 'b'], _AB_EDGES, _ab_weight, bounds)
        self.assertTrue(result.feasible)

        lasso = build_lasso_witness(result, init='a', reach_edges=_AB_EDGES)
        self.assertEqual(lasso.prefix, ('a',))
        self.assertGreaterEqual(len(lasso.period_edges), 1)
        for e in lasso.period_edges:
            self.assertGreater(result.flow.get(e, Fraction(0)), 0)

        report = validate_lasso(lasso, _ab_weight, bounds)
        self.assertTrue(report['valid'])
        self.assertEqual(report['mean_payoff'], result.value_point)

    def test_lasso_prefix_search_over_larger_reachable_graph(self):
        # init is OUTSIDE the periodic support entirely; the prefix must
        # be found via reach_edges (a larger ambient graph) rather than
        # just the support's own edges.
        bounds = [('w1', Fraction(1, 4)), ('w2', Fraction(1, 4))]
        result = check_exact_feasibility(['a', 'b'], _AB_EDGES, _ab_weight, bounds)
        reach_edges = _AB_EDGES + [('init', 'a')]
        lasso = build_lasso_witness(result, init='init', reach_edges=reach_edges)
        self.assertEqual(lasso.prefix, ('init', 'a'))


class TestLtlAndGr1AgreeOnDisconnectedSupport(unittest.TestCase):
    """Section 10.7: the SAME disconnected-support-forcing instance
    (generalized recurrence over {a},{b} plus an MP bound that forces
    the only connector to zero flow) must be decided identically by the
    generic-LTL/NBW pipeline and the direct-GR(1) pipeline -- both must
    say NO -- and both must agree on a genuinely satisfiable relaxation
    too."""

    @staticmethod
    def _qks():
        return QuantitativeKripkeStructure(
            states={'a', 'b', 'c'}, init_state='a',
            edges={('a', 'a'), ('a', 'c'), ('c', 'a'), ('c', 'b'), ('b', 'c'), ('b', 'b')},
            boolean_vars={'ga', 'gb'},
            logical_formulas={'a': {'ga'}, 'b': {'gb'}, 'c': set()},
            numeric_values={'a': {'w': 1.0}, 'b': {'w': 1.0}, 'c': {'w': 0.0}},
        )

    def _ltl_sat(self, threshold_text):
        qks = self._qks()
        processor = EnhancedLTLimProcessor(_WSL_SCRIPT_PATH, qks)
        formula = f"!((G F ga) && (G F gb) && (LimInfAvg(w) >= {threshold_text}))"
        with contextlib.redirect_stdout(io.StringIO()):
            results = processor.complete_pipeline_with_product(formula)
        if not results:
            return False
        return any(r[3].get('limit_avg_satisfiable', False) for r in results)

    def _gr1_sat(self, threshold_text):
        qks = self._qks()
        spec = parse_gr1("true -> ((G F ga) && (G F gb))")
        bound = Fraction(threshold_text)
        with contextlib.redirect_stdout(io.StringIO()):
            result = check_gr1(qks, spec, mp_bounds=[('w', bound)])
        return result['satisfiable']

    def test_both_backends_reject_the_forced_disconnection(self):
        self.assertFalse(self._gr1_sat("1"))
        self.assertFalse(self._ltl_sat("1"))

    def test_both_backends_accept_the_relaxed_threshold(self):
        self.assertTrue(self._gr1_sat("1/4"))
        self.assertTrue(self._ltl_sat("1/4"))


class TestZ3Availability(unittest.TestCase):
    'EVE-MP verification utilities.'



    def test_z3_exact_rational_arithmetic(self):
        import z3
        x = z3.Real('x')
        solver = z3.Solver()
        solver.add(x == z3.RealVal('1/3'))
        self.assertEqual(solver.check(), z3.sat)
        model = solver.model()
        value = model.eval(x, model_completion=True)
        self.assertEqual(Fraction(value.numerator_as_long(), value.denominator_as_long()), Fraction(1, 3))


if __name__ == '__main__':
    unittest.main()
