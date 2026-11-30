# -*- coding: utf-8 -*-
"Also checks the flow_lp.mscc_flow_feasibility wiring point directly and\nthe generic-LTL flow-LP fast path (core.ltllim_parser), since both GR(1)\nand generic-LTL callers share the same production wiring in\nflow_lp.mscc_flow_feasibility (see that function's docstring)."













import unittest
from fractions import Fraction

from core.QuantitativeKripkeStructure import QuantitativeKripkeStructure
from core.exact_feasibility import LassoWitness
from core.flow_lp import mscc_flow_feasibility
from core.gr1_checker import check_gr1_specification


def _two_state_gz_qks():
    """s0 (x=2, guarantee prop 'g') <-> s1 (x=0): the only recurrent
    computation is the 2-cycle, exact mean payoff of x is exactly 1 --
    right at the LimInfAvg(x) >= 1 boundary, so this is also a genuine
    exact-rational-boundary regression (a float64 LP could plausibly
    misjudge a tight boundary; the production result must still say YES
    via the exact Z3 certification)."""
    return QuantitativeKripkeStructure(
        states={'s0', 's1'}, init_state='s0',
        edges={('s0', 's1'), ('s1', 's0')},
        boolean_vars={'g'},
        logical_formulas={'s0': {'g'}, 's1': set()},
        numeric_values={'s0': {'x': 2}, 's1': {'x': 0}},
    )


class TestProductionLassoWitnessGr1(unittest.TestCase):
    """check_gr1_specification is the exact function main.py's verify_gr1
    calls in production -- this is "a normal verification query", not a
    bespoke test-only entry point."""

    def test_yes_verdict_carries_a_validated_exact_lasso_witness(self):
        qks = _two_state_gz_qks()
        result = check_gr1_specification(qks, "true -> G F g", mp_constraint_text="LimInfAvg(x)>=1")

        # 1. returns YES
        self.assertTrue(result['satisfiable'])

        # 2. carries a lasso witness
        witness = result.get('lasso_witness')
        self.assertIsInstance(witness, LassoWitness)
        self.assertTrue(witness.period_edges)

        # 3. the witness validates (independently, via validate_lasso --
        # not merely "the SMT model that produced it said so")
        validation = result.get('lasso_validation')
        self.assertIsNotNone(validation)
        self.assertTrue(validation['valid'])
        self.assertTrue(validation['connected'])

        # 4. its exact mean payoff meets the threshold -- exactly, as a
        # Fraction, never a float64 approximation of the boundary case
        mean_payoff = validation['mean_payoff']
        self.assertIsInstance(mean_payoff['x'], Fraction)
        self.assertEqual(mean_payoff['x'], Fraction(1, 1))
        self.assertGreaterEqual(mean_payoff['x'], Fraction(1, 1))

        # 5. recurrence is present where required: the guarantee 'g' is
        # witnessed by s0, which the witness's periodic part must visit
        self.assertTrue(validation['recurrence_satisfied'])
        self.assertIn('s0', witness.period_states)

    def test_unmet_threshold_still_reports_no_lasso_witness_on_unsat(self):
        """Control: an UNSAT verdict (threshold no achievable circulation
        can meet) must not fabricate a witness."""
        qks = _two_state_gz_qks()
        result = check_gr1_specification(qks, "true -> G F g", mp_constraint_text="LimInfAvg(x)>=2")
        self.assertFalse(result['satisfiable'])
        self.assertIsNone(result.get('lasso_witness'))
        self.assertIsNone(result.get('lasso_validation'))


class TestProductionLassoWitnessFlowLp(unittest.TestCase):
    """The shared wiring point every LTL/GR(1) caller of
    mscc_flow_feasibility goes through (flow_lp.py) -- checked directly,
    once, since gr1_checker.py's _QksFlowAdapter is a thin pass-through
    over exactly these two methods."""

    def test_mscc_flow_feasibility_exposes_exact_result_and_witness(self):
        class _Adapter:
            transitions = {'s0': {'s1'}, 's1': {'s0'}}

            def get_numeric_valuation(self, state):
                return {'s0': {'x': Fraction(2)}, 's1': {'x': Fraction(0)}}[state]

        result = mscc_flow_feasibility(_Adapter(), {'s0', 's1'}, [('x', Fraction(1))])
        self.assertTrue(result['feasible'])
        self.assertIn('exact_result', result)
        self.assertTrue(result['exact_result'].feasible)
        # every flow value in the exact result is an exact Fraction, never
                                                              
        for value in result['exact_result'].flow.values():
            self.assertIsInstance(value, Fraction)

        witness = result['lasso_witness']
        self.assertIsInstance(witness, LassoWitness)
        validation = result['lasso_validation']
        self.assertTrue(validation['valid'])
        self.assertEqual(validation['mean_payoff']['x'], Fraction(1, 1))


if __name__ == "__main__":
    unittest.main()
