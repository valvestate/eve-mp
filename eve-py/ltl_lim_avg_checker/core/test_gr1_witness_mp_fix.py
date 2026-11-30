# -*- coding: utf-8 -*-
'Adversarial regression tests for the GR(1) recurrence + mean-payoff\ncorrectness fix (core/gr1_checker.py\'s Branch B of check_gr1 and the\nassumption-recurrence condition inside check_gr1_violation\'s chosen\ninduced ¬G_j SCC; core/flow_lp.py\'s mscc_flow_feasibility\n`required_witness_sets`).\n\nAll four tests below are built on the SAME 2-state adversarial graph\n(s0, weight x=1, self-loop; sA, weight x=0, labelled \'A\'; s0<->sA), which\nisolates exactly the "recurring a low-weight state is unavoidable but\nruinous at a tight mean-payoff threshold" scenario:\n\n  Test 1 (check_gr1, guarantee branch):    threshold == the sustaining\n      weight (1) -- the ONLY way to keep the average at 1 is to never\n      visit sA at all, so any required-positive-frequency visit to it is\n      impossible. Expected: UNSAT.\n  Test 2 (check_gr1, guarantee branch):    same graph, a threshold low\n      enough that a genuine periodic cycle through sA (average exactly\n      1/2) still clears it. Expected: SAT.\n  Test 3 (check_gr1_violation):    same graph and threshold as Test 1,\n      but with A reinterpreted as an ASSUMPTION and a guarantee G that\n      never holds anywhere (so the induced ¬G subgraph is the whole\n      graph) -- the same LP shows no finite-memory computation can keep\n      A recurring while meeting the mean-payoff bound, so this is NOT a\n      valid violation witness. Expected: violated=False.\n  Test 4 (check_gr1_violation, no LP involved):    an independent, purely\n      temporal sanity check that check_gr1_violation still correctly\n      finds a violation when one of SEVERAL guarantees never recurs\n      (guards against the fix accidentally breaking the basic multi-\n      guarantee case while requiring the extra assumption-witness check).'









































import unittest
from fractions import Fraction

from core.QuantitativeKripkeStructure import QuantitativeKripkeStructure
from core.gr1_checker import check_gr1, check_gr1_violation, parse_gr1


def _qks(states, init, edges, logical_formulas, numeric_values=None):
    numeric_values = numeric_values or {s: {} for s in states}
    boolean_vars = set()
    for props in logical_formulas.values():
        boolean_vars.update(props)
    return QuantitativeKripkeStructure(
        states=set(states),
        init_state=init,
        edges=set(edges),
        boolean_vars=boolean_vars,
        logical_formulas={s: set(logical_formulas.get(s, ())) for s in states},
        numeric_values={s: dict(numeric_values.get(s, {})) for s in states},
    )


def _detour_graph():
    """s0(x=1, self-loop) <-> sA(x=0, labelled 'A'): the pure s0<->sA
    2-cycle averages exactly 1/2; the self-loop lets the average be
    pushed arbitrarily close to 1 by visiting sA arbitrarily rarely --
    but "arbitrarily rarely" with a FIXED positive lower bound on
    frequency (this fix's own requirement) still costs average exactly
    down to 1/2 at best, per state, when mixed one-to-one; solving the
    LP exactly (see module docstring) pins down 1/2 as the boundary."""
    return _qks(
        states={'s0', 'sA'}, init='s0',
        edges={('s0', 's0'), ('s0', 'sA'), ('sA', 's0')},
        logical_formulas={'sA': {'A'}},
        numeric_values={'s0': {'x': 1.0}, 'sA': {'x': 0.0}},
    )


class TestGr1WitnessMpFix(unittest.TestCase):

    def test_1_scc_lp_separation_unsat_at_sustaining_threshold(self):
        """Test 1: threshold == 1 (the self-loop's own weight). The LP
        (worked by hand): x(s0,s0)=e1, x(s0,sA)=e2, x(sA,s0)=e3=e2
        (conservation), e1+2e2=1 (normalization). average = e1+e2 =
        1-e2. average>=1 forces e2<=0, so e2=0 exactly -- zero flow ever
        enters/leaves sA, so t* (flow out of {sA}) = 0. UNSAT."""
        qks = _detour_graph()
        spec = parse_gr1("true -> G F A")
        result = check_gr1(qks, spec, mp_bounds=[('x', Fraction(1, 1))])
        self.assertFalse(result['satisfiable'])

    def test_2_scc_lp_separation_sat_at_relaxed_threshold(self):
        """Test 2: same graph, threshold lowered to 2/5 (< the pure
        s0<->sA cycle's exact average of 1/2), which a genuine periodic
        circulation CAN clear while also visiting sA with positive
        frequency (e.g. the pure 2-cycle itself, e2=1/2, average=1/2 >=
        2/5, t*=1/2 > 0). SAT."""
        qks = _detour_graph()
        spec = parse_gr1("true -> G F A")
        result = check_gr1(qks, spec, mp_bounds=[('x', Fraction(2, 5))])
        self.assertTrue(result['satisfiable'])
        self.assertIn('sA', result['witness_scc'])

    def test_3_violation_checker_false_at_same_sustaining_threshold(self):
        """Test 3: same graph/threshold as Test 1, but A is now an
        ASSUMPTION and G is a guarantee that holds nowhere (so the
        induced ~G subgraph == the whole graph, identical SCC/LP to Test
        1). At this threshold, no finite-memory computation can keep A
        recurring while also meeting the mean-payoff bound -- NOT a
        valid counterexample to (G F A) -> (G F gg). violated=False."""
        qks = _detour_graph()
        spec = parse_gr1("(G F A) -> (G F gg)")
        result = check_gr1_violation(qks, spec, mp_bounds=[('x', Fraction(1, 1))])
        self.assertFalse(result['violated'])

    def test_4_violation_checker_true_when_one_of_two_guarantees_fails(self):
        """Test 4: g1 never holds anywhere; g2 holds at the single
        (self-looping) state. No assumptions, no mean-payoff bound --
        pure temporal sanity check that multi-guarantee violation search
        still works with the extra assumption-witness check in place
        (vacuously satisfied here, since there are no assumptions)."""
        qks = _qks(
            states={'s0'}, init='s0',
            edges={('s0', 's0')},
            logical_formulas={'s0': {'g2'}},
        )
        spec = parse_gr1("true -> ((G F g1) && (G F g2))")
        result = check_gr1_violation(qks, spec)
        self.assertTrue(result['violated'])
        self.assertEqual(result['failing_guarantee'], ('prop', 'g1'))


if __name__ == "__main__":
    unittest.main()
