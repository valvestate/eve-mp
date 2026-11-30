# -*- coding: utf-8 -*-
'Adversarial regression tests for the generic LTL + mean-payoff flow-LP\nfast path\'s recurrence/LP separation bug (core/ltllim_parser.py\'s\n_check_fair_computations_flow_lp), the same class of bug already fixed\nfor core/gr1_checker.py\'s guarantee-recurrence and violation-assumption-\nrecurrence checks -- see core/test_gr1_witness_mp_fix.py and this fork\'s\nown bugfix reports.\n\nRoot cause: the fast path selected "fair" MSCCs (containing an accepting\nproduct state) via ProductAutomaton.check_fairness/get_reachable_fair_msccs,\nthen separately asked mscc_flow_feasibility "is SOME circulation in this\nMSCC mean-payoff feasible" -- with NO constraint tying that circulation\nto the accepting state at all. Under EVE-MP\'s finite-memory/ultimately-\nperiodic witness semantics this is unsound: an ultimately periodic path\nrealising Buchi acceptance must visit the accepting state with a\npositive (not density-zero) recurring frequency, and the LP-feasible\ncirculation may route entirely through a subcycle that never touches it.\n\nThe fix passes required_witness_sets=[mscc & product.accepting_states]\nto mscc_flow_feasibility (reusing the mechanism already added for GR(1)),\nrequiring the SAME circulation to also give the accepting witness set\npositive flow.'





























import contextlib
import io
import unittest

from core.QuantitativeKripkeStructure import QuantitativeKripkeStructure
from core.ltllim_parser import EnhancedLTLimProcessor

_WSL_SCRIPT_PATH = '/home/artifact-user/ltl_to_nbw.py'  # unused (local Spot backend), kept for signature compat


def _detour_qks():
    """s0(x=1, self-loop) <-> sA(x=0, labelled 'p'): identical structure
    to test_gr1_witness_mp_fix.py's _detour_graph, with 'p' standing in
    for the accepting condition (checked via the LTL formula "G F p",
    which drives Buchi-acceptance product-state selection through the
    real NBW/product-automaton construction, unlike the GR(1) tests which
    construct a GR1RecurrenceSpec directly)."""
    return QuantitativeKripkeStructure(
        states={'s0', 'sA'}, init_state='s0',
        edges={('s0', 's0'), ('s0', 'sA'), ('sA', 's0')},
        boolean_vars={'p'},
        logical_formulas={'s0': set(), 'sA': {'p'}},
        numeric_values={'s0': {'x': 1.0}, 'sA': {'x': 0.0}},
    )


def _sat_g_f_p_and_mp(threshold_text: str) -> bool:
    """Does some fair computation of _detour_qks() satisfy (G F p) &&
    (LimInfAvg(x) >= threshold_text)? complete_pipeline_with_product
    internally negates whatever formula it is given (see
    core/gr1_checker.py's differential-oracle helper for the same
    convention), so the caller must hand it the NEGATION to get back
    "does some path satisfy (G F p) && MP>=threshold"."""
    qks = _detour_qks()
    processor = EnhancedLTLimProcessor(_WSL_SCRIPT_PATH, qks)
    formula = f"!((G F p) && (LimInfAvg(x) >= {threshold_text}))"
    with contextlib.redirect_stdout(io.StringIO()):
        results = processor.complete_pipeline_with_product(formula)
    if not results:
        return False
    return any(r[3].get('limit_avg_satisfiable', False) for r in results)


class TestLtlFlowLpWitnessFix(unittest.TestCase):

    def test_1_unsat_at_sustaining_threshold(self):
        """threshold == 1 (the self-loop's own weight): the ONLY way to
        keep the average at 1 is to never visit sA at all (same LP as
        test_gr1_witness_mp_fix.py's Test 1), so a Buchi-accepting,
        finite-memory witness that ALSO meets the mean-payoff bound does
        not exist. UNSAT."""
        self.assertFalse(_sat_g_f_p_and_mp("1"))

    def test_2_sat_at_relaxed_threshold(self):
        """Same graph, threshold lowered to 2/5 (< the pure s0<->sA
        cycle's exact average of 1/2): a genuine periodic accepting cycle
        clears it (t*=1/2 > 0 in the underlying LP). SAT."""
        self.assertTrue(_sat_g_f_p_and_mp("2/5"))


if __name__ == "__main__":
    unittest.main()
