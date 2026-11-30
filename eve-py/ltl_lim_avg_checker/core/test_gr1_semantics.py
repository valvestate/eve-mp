# -*- coding: utf-8 -*-
"Semantic tests for core/gr1_checker.py's direct SCC + flow-LP algorithm:"





















import unittest
from fractions import Fraction

from core.QuantitativeKripkeStructure import QuantitativeKripkeStructure
from core.gr1_checker import check_gr1, check_gr1_specification, parse_gr1
from core.ltllim_parser import EnhancedLTLimProcessor

_WSL_SCRIPT_PATH = '/home/artifact-user/ltl_to_nbw.py'  # unused (local Spot backend), kept for signature compat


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


def _ltl_oracle_satisfiable(qks, formula_text):
    """Independent LTL/NBW+flow-LP oracle for `formula_text` (existential
    satisfiability over qks, from qks.init_state) -- used ONLY in tests,
    never for production dispatch. See the checker's own pre-negation
    convention (process_formula_negation checks phi=NOT(input) for a fair
    computation, so the CALLER must hand it NOT(formula) to get back
    "does some computation satisfy formula")."""
    processor = EnhancedLTLimProcessor(_WSL_SCRIPT_PATH, qks)
    results = processor.complete_pipeline_with_product(f"!({formula_text})")
    if not results:
        return False
    return any(r[3].get('limit_avg_satisfiable', False) for r in results)


class TestGr1GraphSemantics(unittest.TestCase):
    'EVE-MP verification utilities.'

    def test_1_guarantee_recurrence(self):
        qks = _qks(
            states={'s0', 's1'}, init='s0',
            edges={('s0', 's1'), ('s1', 's0')},
            logical_formulas={'s1': {'g'}},
        )
        spec = parse_gr1("true -> G F g")
        result = check_gr1(qks, spec)
        self.assertTrue(result['satisfiable'])
        self.assertEqual(result['branch'], 'guarantees_recur')

    def test_2_guarantee_impossible(self):
        # s0<->s1 (reachable cycle, no g); s2 has a self-loop (cyclic) and
        # IS labelled g, but is unreachable from s0.
        qks = _qks(
            states={'s0', 's1', 's2'}, init='s0',
            edges={('s0', 's1'), ('s1', 's0'), ('s2', 's2')},
            logical_formulas={'s2': {'g'}},
        )
        spec = parse_gr1("true -> G F g")
        result = check_gr1(qks, spec)
        self.assertFalse(result['satisfiable'])

    def test_3_violated_assumption(self):
        # s0(a) -> s1 (!a, self-loop). No g anywhere. Branch B fails;
        # Branch A: {s1} is a cyclic (self-loop) SCC entirely in !a,
        # reachable from s0.
        qks = _qks(
            states={'s0', 's1'}, init='s0',
            edges={('s0', 's1'), ('s1', 's1')},
            logical_formulas={'s0': {'a'}},
        )
        spec = parse_gr1("G F a -> G F g")
        result = check_gr1(qks, spec)
        self.assertTrue(result['satisfiable'])
        self.assertEqual(result['branch'], 'assumption_violated')

    def test_4_induced_subgraph_regression(self):
        # s0(a) -> s1(a) -> s2(!a) -> s0, AND s2 -> s2 (self-loop). The
        # maximal SCC {s0,s1,s2} mixes a/!a, but s2's OWN self-loop is a
        # smaller cycle entirely inside !a. No g anywhere. This must be
        # found via the graph INDUCED on !a, not the original graph's own
        # (maximal, mixed) SCC.
        qks = _qks(
            states={'s0', 's1', 's2'}, init='s0',
            edges={('s0', 's1'), ('s1', 's2'), ('s2', 's0'), ('s2', 's2')},
            logical_formulas={'s0': {'a'}, 's1': {'a'}},
        )
        spec = parse_gr1("G F a -> G F g")
        result = check_gr1(qks, spec)
        self.assertTrue(result['satisfiable'])
        self.assertEqual(result['branch'], 'assumption_violated')
        self.assertEqual(result['witness_scc'], {'s2'})

    def test_5_assumption_unavoidable(self):
        # The ONLY cycle is s0(a)<->s1(a): 'a' holds at every state in
        # every reachable cyclic SCC, so Branch A has no candidate (the
        # !a-induced subgraph is empty). No g anywhere either.
        qks = _qks(
            states={'s0', 's1'}, init='s0',
            edges={('s0', 's1'), ('s1', 's0')},
            logical_formulas={'s0': {'a'}, 's1': {'a'}},
        )
        spec = parse_gr1("G F a -> G F g")
        result = check_gr1(qks, spec)
        self.assertFalse(result['satisfiable'])

    def test_6_multiple_assumptions_one_failure_suffices(self):
        # s0(a1,a2) -> s1(a1, self-loop, no a2). a1 holds everywhere
        # reachable-cyclically; a2 fails to recur (its !a2-induced
        # subgraph is exactly {s1}, a self-loop).
        qks = _qks(
            states={'s0', 's1'}, init='s0',
            edges={('s0', 's1'), ('s1', 's1')},
            logical_formulas={'s0': {'a1', 'a2'}, 's1': {'a1'}},
        )
        spec = parse_gr1("(G F a1 & G F a2) -> G F g")
        result = check_gr1(qks, spec)
        self.assertTrue(result['satisfiable'])
        self.assertEqual(result['branch'], 'assumption_violated')
        self.assertEqual(result['violated_assumption'], spec.assumptions[1])

    def test_7_multiple_guarantees_both_recur(self):
        qks = _qks(
            states={'s0', 's1'}, init='s0',
            edges={('s0', 's1'), ('s1', 's0')},
            logical_formulas={'s0': {'a', 'g1'}, 's1': {'a', 'g2'}},
        )
        spec = parse_gr1("G F a -> (G F g1 & G F g2)")
        result = check_gr1(qks, spec)
        self.assertTrue(result['satisfiable'])
        self.assertEqual(result['branch'], 'guarantees_recur')

    def test_7b_multiple_guarantees_one_fails_and_assumption_unavoidable(self):
        qks = _qks(
            states={'s0', 's1'}, init='s0',
            edges={('s0', 's1'), ('s1', 's0')},
            logical_formulas={'s0': {'a', 'g1'}, 's1': {'a'}},  # g2 nowhere
        )
        spec = parse_gr1("G F a -> (G F g1 & G F g2)")
        result = check_gr1(qks, spec)
        self.assertFalse(result['satisfiable'])

    def test_8_unreachable_satisfying_scc(self):
        qks = _qks(
            states={'s0', 's1'}, init='s0',
            edges={('s0', 's0'), ('s1', 's1')},  # disconnected self-loops
            logical_formulas={'s1': {'g'}},
        )
        spec = parse_gr1("true -> G F g")
        result = check_gr1(qks, spec)
        self.assertFalse(result['satisfiable'])

    def test_9_acyclic_guarantee_state(self):
        # s0 -> s1(g) -> s2 (self-loop, no g). s1 is a transient singleton
        # (no way back to itself), so it is in no cyclic SCC at all.
        qks = _qks(
            states={'s0', 's1', 's2'}, init='s0',
            edges={('s0', 's1'), ('s1', 's2'), ('s2', 's2')},
            logical_formulas={'s1': {'g'}},
        )
        spec = parse_gr1("true -> G F g")
        result = check_gr1(qks, spec)
        self.assertFalse(result['satisfiable'])


class TestGr1MeanPayoffIntegration(unittest.TestCase):
    def _sustaining_cycle_with_detour(self):
        """s0(x=1) <-> s1(x=0): sustaining 2-cycle, avg exactly 1/2.
        s1 -> s2(x=-100, g) -> s0: a detour through the guarantee state
        that would ruin the average if visited with positive frequency."""
        return _qks(
            states={'s0', 's1', 's2'}, init='s0',
            edges={('s0', 's1'), ('s1', 's0'), ('s1', 's2'), ('s2', 's0')},
            logical_formulas={'s2': {'g'}},
            numeric_values={'s0': {'x': 1.0}, 's1': {'x': 0.0}, 's2': {'x': -100.0}},
        )

    def test_gr1_feasible_and_mp_feasible_true_at_relaxed_threshold(self):
        # A threshold LOW enough that some positive-frequency visit rate
        # to the detour (s1->s2->s0) still keeps the average above it --
        # the genuinely-joint-feasible case, as opposed to
        # test_threshold_boundary_with_detour_becomes_infeasible below
        # (same graph, exactly-1/2 threshold, no such rate exists). At
        # threshold=0: average = 1/2 - 100.5*b for b = flow into s2's one
        # outgoing edge (s2->s0); b in (0, 1/201] keeps this >= 0, so the
        # LP-maximal t* (~0.00497) is strictly positive, well outside any
        # solver-tolerance boundary concern.
        qks = self._sustaining_cycle_with_detour()
        spec = parse_gr1("true -> G F g")
        result = check_gr1(qks, spec, mp_bounds=[('x', Fraction(0, 1))])
        self.assertTrue(result['satisfiable'])

    def test_gr1_feasible_and_mp_infeasible_false(self):
        qks = self._sustaining_cycle_with_detour()
        spec = parse_gr1("true -> G F g")
        # Max achievable x-average in this SCC is 1 (pure s0<->s1 cannot
        # even reach 1 since s1=0; regardless, 10 is unreachable).
        result = check_gr1(qks, spec, mp_bounds=[('x', Fraction(10, 1))])
        self.assertFalse(result['satisfiable'])

    def test_mp_feasible_and_gr1_infeasible_false(self):
        # Same numeric structure, but no state is ever labelled 'g' --
        # the temporal part alone must fail, regardless of a trivially
        # feasible mean-payoff constraint.
        qks = _qks(
            states={'s0', 's1'}, init='s0',
            edges={('s0', 's1'), ('s1', 's0')},
            logical_formulas={},
            numeric_values={'s0': {'x': 1.0}, 's1': {'x': 0.0}},
        )
        spec = parse_gr1("true -> G F g")
        result = check_gr1(qks, spec, mp_bounds=[('x', Fraction(0, 1))])
        self.assertFalse(result['satisfiable'])

    def test_rational_threshold_one_third(self):
        # 3-cycle s0(x=1)->s1(x=0)->s2(x=0)->s0, avg exactly 1/3; g at s1.
        qks = _qks(
            states={'s0', 's1', 's2'}, init='s0',
            edges={('s0', 's1'), ('s1', 's2'), ('s2', 's0')},
            logical_formulas={'s1': {'g'}},
            numeric_values={'s0': {'x': 1.0}, 's1': {'x': 0.0}, 's2': {'x': 0.0}},
        )
        spec = parse_gr1("true -> G F g")
        self.assertTrue(check_gr1(qks, spec, mp_bounds=[('x', Fraction(1, 3))])['satisfiable'])
        self.assertFalse(check_gr1(qks, spec, mp_bounds=[('x', Fraction(1, 2))])['satisfiable'])

    def test_negative_and_signed_rational_thresholds(self):
        # 2-cycle s0(x=-1) <-> s1(x=0): avg exactly -1/2.
        qks = _qks(
            states={'s0', 's1'}, init='s0',
            edges={('s0', 's1'), ('s1', 's0')},
            logical_formulas={'s1': {'g'}},
            numeric_values={'s0': {'x': -1.0}, 's1': {'x': 0.0}},
        )
        spec = parse_gr1("true -> G F g")
        self.assertTrue(check_gr1(qks, spec, mp_bounds=[('x', Fraction(-3, 4))])['satisfiable'])
        self.assertFalse(check_gr1(qks, spec, mp_bounds=[('x', Fraction(-1, 4))])['satisfiable'])

    def test_threshold_boundary_with_detour_becomes_infeasible(self):
        # A sustaining cycle at EXACTLY the threshold, where the only
        # route to the guarantee requires a detour through a state that
        # violates the threshold under ANY positive steady-state flow.
        #
        # Correctly UNSAT: under EVE-MP's finite-memory/ultimately-periodic
        # witness semantics, checking "SCC contains a g-state" and "SOME
        # circulation meets the mean-payoff bound" as two SEPARATE
        # questions (the pre-fix behaviour this test used to assert, "the
        # detour's visits have asymptotic density zero, so they do not
        # perturb the LimInfAvg value") is unsound: that argument
        # constructs a witness that visits s2 at a vanishing, ever-growing
        # gap (positions 2^i, ...), which is NOT an ultimately-periodic
        # (finite-memory) path. Requiring the SAME circulation to also
        # give s2 strictly positive flow (mscc_flow_feasibility's
        # `required_witness_sets`) forces b=0 exactly at this threshold
        # (solving the LP by hand: average = 1/2 - 100.5*b >= 1/2 iff
        # b<=0), so g can never actually recur on any finite-memory
        # witness that also meets the bound -- see this module's own
        # bugfix report and core/flow_lp.py's docstring.
        qks = self._sustaining_cycle_with_detour()
        spec = parse_gr1("true -> G F g")
        result = check_gr1(qks, spec, mp_bounds=[('x', Fraction(1, 2))])
        self.assertFalse(result['satisfiable'])

    def test_check_gr1_specification_with_separate_mp_constraint_text(self):
        # Same boundary case as test_threshold_boundary_with_detour_
        # becomes_infeasible above (correctly UNSAT post-fix); this test's
        # own purpose is the metadata plumbing (mp_bounds/temporal_mode/
        # temporal_backend), which is independent of the verdict.
        qks = self._sustaining_cycle_with_detour()
        result = check_gr1_specification(qks, "true -> G F g", mp_constraint_text="LimInfAvg(x) >= 1/2")
        self.assertFalse(result['satisfiable'])
        self.assertEqual(result['mp_bounds'], [('x', Fraction(1, 2))])
        self.assertEqual(result['temporal_mode'], 'gr1')
        self.assertEqual(result['temporal_backend'], 'gr1-direct')


class TestGr1VsLtlDifferential(unittest.TestCase):
    """GR(1)-direct vs LTL/NBW+flow-LP oracle, on the same formula and
    graph. The oracle is used ONLY here, as an independent check -- see
    the module docstring. Varies topology, AP labels, one/two
    assumptions, one/two guarantees, no/simple-integer/rational MP
    constraints."""

    def _compare(self, qks, gr1_formula, mp_constraint_text=None):
        gr1_result = check_gr1_specification(qks, gr1_formula, mp_constraint_text)
        ltl_formula = (
            gr1_formula if not mp_constraint_text
            else f"({gr1_formula}) && ({mp_constraint_text})"
        )
        ltl_result = _ltl_oracle_satisfiable(qks, ltl_formula)
        self.assertEqual(
            gr1_result['satisfiable'], ltl_result,
            f"GR1={gr1_result['satisfiable']} LTL-oracle={ltl_result} for {gr1_formula!r} "
            f"(mp={mp_constraint_text!r})",
        )
        return gr1_result, ltl_result

    def test_diff_guarantee_recurs_two_state_cycle(self):
        qks = _qks({'s0', 's1'}, 's0', {('s0', 's1'), ('s1', 's0')}, {'s1': {'g'}})
        self._compare(qks, "true -> G F g")

    def test_diff_guarantee_impossible_unreachable(self):
        qks = _qks({'s0', 's1', 's2'}, 's0',
                    {('s0', 's1'), ('s1', 's0'), ('s2', 's2')}, {'s2': {'g'}})
        self._compare(qks, "true -> G F g")

    def test_diff_single_assumption_violated(self):
        qks = _qks({'s0', 's1'}, 's0', {('s0', 's1'), ('s1', 's1')}, {'s0': {'a'}})
        self._compare(qks, "G F a -> G F g")

    def test_diff_assumption_unavoidable(self):
        qks = _qks({'s0', 's1'}, 's0', {('s0', 's1'), ('s1', 's0')},
                    {'s0': {'a'}, 's1': {'a'}})
        self._compare(qks, "G F a -> G F g")

    def test_diff_two_assumptions_one_fails(self):
        qks = _qks({'s0', 's1'}, 's0', {('s0', 's1'), ('s1', 's1')},
                    {'s0': {'a1', 'a2'}, 's1': {'a1'}})
        self._compare(qks, "(G F a1 & G F a2) -> G F g")

    def test_diff_two_guarantees_both_recur(self):
        qks = _qks({'s0', 's1'}, 's0', {('s0', 's1'), ('s1', 's0')},
                    {'s0': {'a', 'g1'}, 's1': {'a', 'g2'}})
        self._compare(qks, "G F a -> (G F g1 & G F g2)")

    def test_diff_three_state_topology_with_branching(self):
        # s0 -> s1 -> s2 -> s1 (s1,s2 form the recurrent part; s0 is a
        # transient entry point), g at s2.
        qks = _qks({'s0', 's1', 's2'}, 's0',
                    {('s0', 's1'), ('s1', 's2'), ('s2', 's1')}, {'s2': {'g'}})
        self._compare(qks, "true -> G F g")

    def test_diff_no_mp_constraint(self):
        qks = _qks({'s0', 's1'}, 's0', {('s0', 's1'), ('s1', 's0')}, {'s1': {'g'}},
                    numeric_values={'s0': {'x': 3.0}, 's1': {'x': 1.0}})
        self._compare(qks, "true -> G F g")

    def test_diff_simple_integer_mp_constraint(self):
        qks = _qks({'s0', 's1'}, 's0', {('s0', 's1'), ('s1', 's0')}, {'s1': {'g'}},
                    numeric_values={'s0': {'x': 3.0}, 's1': {'x': 1.0}})
        self._compare(qks, "true -> G F g", mp_constraint_text="LimInfAvg(x) >= 2")

    def test_diff_rational_boundary_mp_constraint(self):
        qks = _qks({'s0', 's1', 's2'}, 's0',
                    {('s0', 's1'), ('s1', 's2'), ('s2', 's0')}, {'s1': {'g'}},
                    numeric_values={'s0': {'x': 1.0}, 's1': {'x': 0.0}, 's2': {'x': 0.0}})
        self._compare(qks, "true -> G F g", mp_constraint_text="LimInfAvg(x) >= 1/3")
        self._compare(qks, "true -> G F g", mp_constraint_text="LimInfAvg(x) >= 1/2")


if __name__ == "__main__":
    unittest.main()
