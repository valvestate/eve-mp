# -*- coding: utf-8 -*-
"""Tests for core/flow_lp.py, the edge-flow LP ComponentCheck fast path
for the LimInfAvg(var)>=c conjunction fragment.

Two kinds of tests:
  - TestExtractSupportedFragment: the fragment-detection guard (must
    accept exactly LimInfAvg(...)>=c conjunctions and reject/dispatch-away
    everything else -- LimSupAvg, <=, <, >, unparseable leftovers).
  - TestFlowLpVsCycleEnumeration: numeric equivalence between the new
    mscc_flow_feasibility and the legacy find_simple_cycles_in_mscc +
    compute_cycle_values + local_lp.check_feasibility path, on small
    hand-built MSCCs where explicit enumeration is still tractable.

The equivalence tests build a ProductAutomaton via object.__new__ and set
only the attributes ComponentCheck's methods actually touch (.transitions,
.qks, .variables, .accepting_states) -- this exercises the real
ProductAutomaton methods (find_simple_cycles_in_mscc, compute_cycle_values,
get_numeric_valuation, ...) without needing a real Spot-derived NBW.
"""
import unittest
from fractions import Fraction

from core import local_lp
from core.flow_lp import extract_supported_fragment, mscc_flow_feasibility
from core.ltllim_parser import ProductAutomaton


class _FakeQKS:
    """Just enough of QuantitativeKripkeStructure for ComponentCheck's
    methods: get_numeric_valuation(kripke_state) -> {var: value}."""

    def __init__(self, numeric_values):
        self._nv = numeric_values

    def get_numeric_valuation(self, state):
        return dict(self._nv[state])


def _make_product(edges, numeric_values, accepting_states, variables):
    """edges: iterable of (u, v) PRODUCT-state pairs, each a 2-tuple
    (kripke_state, automaton_state) -- matching real ProductAutomaton
    states, since ProductAutomaton.get_numeric_valuation and
    compute_cycle_values both unpack state as (kripke_state, _).
    numeric_values: {kripke_state: {var: value}}. accepting_states: set
    of PRODUCT states. variables: set of var names."""
    product = ProductAutomaton.__new__(ProductAutomaton)
    product.transitions = {}
    for u, v in edges:
        product.transitions.setdefault(u, set()).add(v)
    states = set()
    for u, v in edges:
        states.add(u)
        states.add(v)
    product.states = states
    product.accepting_states = set(accepting_states)
    product.variables = set(variables)
    product.qks = _FakeQKS(numeric_values)
    product.initial_states = set()
    return product


def _chi_string(bounds):
    terms = [f"LimInfAvg({var}) >= {c}" for var, c in bounds]
    if len(terms) == 1:
        return terms[0]
    return " ∧ ".join(f"({t})" for t in terms)


def _legacy_component_check(product, mscc, bounds):
    """The pre-flow-LP ComponentCheck, reimplemented here from the same
    primitives _check_fair_computations_cycle_enum uses, so tests can
    compare it against mscc_flow_feasibility without going through the
    full NBW/product-construction pipeline."""
    cycles = product.find_simple_cycles_in_mscc(mscc)
    if not cycles:
        return {'feasible': False}
    cycle_values = [product.compute_cycle_values(c) for c in cycles]
    unique_vectors = product.deduplicate_cycle_vectors(cycle_values)
    variable_list = sorted(product.variables)
    return local_lp.check_feasibility(
        cycle_vectors=unique_vectors,
        variables=variable_list,
        limit_avg_formula=_chi_string(bounds),
    )


class TestExtractSupportedFragment(unittest.TestCase):
    def test_single_liminfavg_ge(self):
        result = extract_supported_fragment("LimInfAvg(p0) >= 2")
        self.assertEqual(result, [('p0', Fraction(2, 1))])
        self.assertIsInstance(result[0][1], Fraction)

    def test_conjunction_of_two(self):
        result = extract_supported_fragment("(LimInfAvg(p0) >= 2) ∧ (LimInfAvg(p1) >= 3)")
        self.assertEqual(result, [('p0', Fraction(2, 1)), ('p1', Fraction(3, 1))])

    def test_negated_lt_folds_to_ge(self):
        # ¬(LimInfAvg(p0) < 2) === LimInfAvg(p0) >= 2 -- still in fragment.
        self.assertEqual(extract_supported_fragment("¬LimInfAvg(p0) < 2"), [('p0', Fraction(2, 1))])

    def test_rational_literal_forms(self):
        # The fragment ROBOT-CORRIDOR actually needs: exact non-integral
        # thresholds like the punishment value 1/2, parsed without going
        # through float() anywhere in this function.
        cases = [
            ("LimInfAvg(p0) >= 1/2", Fraction(1, 2)),
            ("LimInfAvg(p0) >= -3/4", Fraction(-3, 4)),
            ("LimInfAvg(p0) >= 1/3", Fraction(1, 3)),
            ("LimInfAvg(p0) >= 0.5", Fraction(1, 2)),
            ("LimInfAvg(p0) >= 0.1", Fraction(1, 10)),
        ]
        for chi, expected in cases:
            with self.subTest(chi=chi):
                result = extract_supported_fragment(chi)
                self.assertEqual(result, [('p0', expected)])
                self.assertIsInstance(result[0][1], Fraction)

    def test_conjunction_with_rational_and_integer_thresholds(self):
        result = extract_supported_fragment("(LimInfAvg(p0) >= 1/2) ∧ (LimInfAvg(p1) >= 2)")
        self.assertEqual(result, [('p0', Fraction(1, 2)), ('p1', Fraction(2, 1))])

    def test_no_assertions_is_trivially_supported(self):
        self.assertEqual(extract_supported_fragment("T"), [])

    def test_limsupavg_rejected(self):
        self.assertIsNone(extract_supported_fragment("LimSupAvg(p0) >= 2"))

    def test_mixed_liminf_and_limsup_rejected(self):
        self.assertIsNone(extract_supported_fragment("(LimInfAvg(p0) >= 2) ∧ (LimSupAvg(p1) >= 3)"))

    def test_le_operator_rejected(self):
        self.assertIsNone(extract_supported_fragment("LimInfAvg(p0) <= 2"))

    def test_strict_gt_rejected(self):
        self.assertIsNone(extract_supported_fragment("LimInfAvg(p0) > 2"))

    def test_strict_lt_without_negation_rejected(self):
        self.assertIsNone(extract_supported_fragment("LimInfAvg(p0) < 2"))

    def test_negated_ge_folds_to_lt_and_is_rejected(self):
        # ¬(LimInfAvg(p0) >= 2) === LimInfAvg(p0) < 2 -- outside fragment.
        self.assertIsNone(extract_supported_fragment("¬LimInfAvg(p0) >= 2"))

    def test_unparseable_leftover_rejected(self):
        # A well-formed literal plus trailing junk this regex doesn't
        # understand must not be silently accepted.
        self.assertIsNone(extract_supported_fragment("LimInfAvg(p0) >= 2 SOMETHING_ELSE"))


class TestFlowLpVsCycleEnumeration(unittest.TestCase):
    def test_single_cycle(self):
        # s0 <-> s1, x: s0=2, s1=4 -> avg over the one simple cycle = 3.
        product = _make_product(
            edges=[(('s0', 'q'), ('s1', 'q')), (('s1', 'q'), ('s0', 'q'))],
            numeric_values={'s0': {'x': 2.0}, 's1': {'x': 4.0}},
            accepting_states={('s0', 'q')},
            variables={'x'},
        )
        mscc = {('s0', 'q'), ('s1', 'q')}

        for bounds, expected in [([('x', 3.0)], True), ([('x', 3.5)], False)]:
            with self.subTest(bounds=bounds):
                legacy = _legacy_component_check(product, mscc, bounds)
                new = mscc_flow_feasibility(product, mscc, bounds)
                self.assertEqual(legacy.get('feasible', False), expected)
                self.assertEqual(new.get('feasible', False), expected)
                self.assertEqual(legacy.get('feasible', False), new.get('feasible', False))

    def test_multiple_cycles_hull_boundary(self):
        # Two simple cycles sharing s0: {s0,s1} (avg x = 2) and
        # {s0,s1,s2} (avg x = (2+2+8)/3 = 4). Achievable range for x is
        # exactly the interval [2, 4] (single dimension, so the >=
        # boundary needs no blending -- either endpoint is a pure cycle).
        product = _make_product(
            edges=[
                (('s0', 'q'), ('s1', 'q')), (('s1', 'q'), ('s0', 'q')),
                (('s1', 'q'), ('s2', 'q')), (('s2', 'q'), ('s0', 'q')),
            ],
            numeric_values={'s0': {'x': 2.0}, 's1': {'x': 2.0}, 's2': {'x': 8.0}},
            accepting_states={('s0', 'q')},
            variables={'x'},
        )
        mscc = {('s0', 'q'), ('s1', 'q'), ('s2', 'q')}

        for bounds, expected in [([('x', 2.0)], True), ([('x', 4.0)], True), ([('x', 4.1)], False)]:
            with self.subTest(bounds=bounds):
                legacy = _legacy_component_check(product, mscc, bounds)
                new = mscc_flow_feasibility(product, mscc, bounds)
                self.assertEqual(legacy.get('feasible', False), expected)
                self.assertEqual(new.get('feasible', False), expected)

    def test_convex_combination_required_two_dimensions(self):
        # Cycle A = {s0,s1}: x=5,y=1 avg. Cycle B = {s0,s2}: x=1,y=5 avg.
        # Neither pure cycle satisfies (x>=3 and y>=3); the 50/50 blend
        # (achievable since both cycles share s0) gives (x=3,y=3), which
        # does.
        product = _make_product(
            edges=[
                (('s0', 'q'), ('s1', 'q')), (('s1', 'q'), ('s0', 'q')),
                (('s0', 'q'), ('s2', 'q')), (('s2', 'q'), ('s0', 'q')),
            ],
            numeric_values={
                's0': {'x': 5.0, 'y': 1.0},
                's1': {'x': 5.0, 'y': 1.0},
                's2': {'x': 1.0, 'y': 5.0},
            },
            accepting_states={('s0', 'q')},
            variables={'x', 'y'},
        )
        mscc = {('s0', 'q'), ('s1', 'q'), ('s2', 'q')}
        bounds = [('x', 3.0), ('y', 3.0)]

        legacy = _legacy_component_check(product, mscc, bounds)
        new = mscc_flow_feasibility(product, mscc, bounds)

        self.assertTrue(legacy.get('feasible', False))
        self.assertTrue(new.get('feasible', False))
        point = new['result_point']
        self.assertGreaterEqual(point['x'] + 1e-6, 3.0)
        self.assertGreaterEqual(point['y'] + 1e-6, 3.0)

    def test_infeasible_multidimensional_thresholds(self):
        # Same graph as above; x(w)=1+4w, y(w)=5-4w for blend weight w on
        # cycle A. x>=4 needs w>=0.75; y>=4 needs w<=0.25: no w works.
        product = _make_product(
            edges=[
                (('s0', 'q'), ('s1', 'q')), (('s1', 'q'), ('s0', 'q')),
                (('s0', 'q'), ('s2', 'q')), (('s2', 'q'), ('s0', 'q')),
            ],
            numeric_values={
                's0': {'x': 5.0, 'y': 1.0},
                's1': {'x': 5.0, 'y': 1.0},
                's2': {'x': 1.0, 'y': 5.0},
            },
            accepting_states={('s0', 'q')},
            variables={'x', 'y'},
        )
        mscc = {('s0', 'q'), ('s1', 'q'), ('s2', 'q')}
        bounds = [('x', 4.0), ('y', 4.0)]

        legacy = _legacy_component_check(product, mscc, bounds)
        new = mscc_flow_feasibility(product, mscc, bounds)

        self.assertFalse(legacy.get('feasible', False))
        self.assertFalse(new.get('feasible', False))

    def test_fair_accepting_state_outside_flow_carrying_cycles(self):
        # {s0,s1} is a 2-cycle with x-avg exactly 5. s2 (accepting) is
        # also part of the same MSCC (s0->s1->s2->s0 exists), but its own
        # weight (-100) makes any flow through it violate x>=5 -- so the
        # only feasible witness must route ALL flow through {s0,s1} and
        # NONE through s2. The MSCC is still fair (contains s2, an
        # accepting state) per Lemma 4.1/4.2 -- feasibility must not
        # require positive flow through s2 itself.
        product = _make_product(
            edges=[
                (('s0', 'q'), ('s1', 'q')), (('s1', 'q'), ('s0', 'q')),
                (('s1', 'q'), ('s2', 'q')), (('s2', 'q'), ('s0', 'q')),
            ],
            numeric_values={'s0': {'x': 5.0}, 's1': {'x': 5.0}, 's2': {'x': -100.0}},
            accepting_states={('s2', 'q')},
            variables={'x'},
        )
        mscc = {('s0', 'q'), ('s1', 'q'), ('s2', 'q')}
        self.assertTrue(mscc & product.accepting_states, "test setup: MSCC must contain the accepting state")

        bounds = [('x', 5.0)]
        legacy = _legacy_component_check(product, mscc, bounds)
        new = mscc_flow_feasibility(product, mscc, bounds)

        self.assertTrue(legacy.get('feasible', False))
        self.assertTrue(new.get('feasible', False))
        # The witnessing flow must carry (essentially) zero weight on the
        # edges touching s2 -- confirms no accepting-state-flow constraint
        # was smuggled in, and that avoiding s2 is in fact necessary here.
        for (u, v), w in zip(new['edges'], new['weights']):
            if u == ('s2', 'q') or v == ('s2', 'q'):
                self.assertAlmostEqual(w, 0.0, places=6)


if __name__ == '__main__':
    unittest.main()
