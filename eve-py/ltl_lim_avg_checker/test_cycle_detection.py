"""Regression tests for the singleton self-loop simple-cycle bug in
core.ltllim_parser.ProductAutomaton.find_simple_cycles_in_mscc.

Root cause: the DFS's cycle-closing check was `len(path) > 1 and current ==
path[0]`. For an MSCC consisting of a single state with a self-loop, by the
time the DFS follows that self-loop back to the start state, `path` has only
1 element -- so the `> 1` guard skipped the check, the recursive call then
immediately returned via the (now first-hit) "already visited" branch, and
the self-loop was never recorded as a cycle. A singleton MSCC could still be
found as "fair" upstream (product-automaton/MSCC analysis is independent of
this method), but compute_mscc_convex_hull would then report "0 simple
cycles" for it and Phase 3 would skip it entirely -- silently discarding a
real, valid infinite computation (repeat the self-loop forever) from
consideration.

These tests exercise find_simple_cycles_in_mscc/compute_cycle_values
directly against a bare ProductAutomaton instance (built via
object.__new__, bypassing the full QKS/Buchi/product-construction pipeline,
since these two methods only depend on self.transitions/self.variables/
self.qks and the class's own _normalize_cycle helper) -- no CYCLE-ANTI
special-casing.
"""
import unittest

from core.ltllim_parser import ProductAutomaton


class _StubQKS:
    """Minimal stand-in for QuantitativeKripkeStructure: only
    get_numeric_valuation is used by compute_cycle_values."""

    def __init__(self, numeric_vals):
        self._numeric_vals = numeric_vals

    def get_numeric_valuation(self, kripke_state):
        return self._numeric_vals.get(kripke_state, {})


def _make_product_automaton(transitions, variables, numeric_vals=None):
    pa = object.__new__(ProductAutomaton)
    pa.transitions = transitions
    pa.variables = variables
    pa.qks = _StubQKS(numeric_vals or {})
    return pa


class TestSingletonSelfLoopCycle(unittest.TestCase):

    def test_singleton_scc_with_self_loop_is_one_cycle(self):
        # product-automaton states are (kripke_state, buchi_state) pairs in
        # real usage; keep that shape so compute_cycle_values' unpacking
        # ((kripke_state, _) = state) is exercised realistically.
        v = ('s0', 'b0')
        pa = _make_product_automaton(transitions={v: [v]}, variables={'p0', 'p1'})
        mscc = {v}

        cycles = pa.find_simple_cycles_in_mscc(mscc)

        self.assertEqual(len(cycles), 1, f"expected exactly one 1-cycle, got {cycles}")
        self.assertEqual(cycles[0], [v])

    def test_singleton_scc_without_self_loop_has_no_cycle(self):
        v = ('s0', 'b0')
        # No edge at all from v (or an edge leaving the MSCC) -- a
        # singleton with no self-loop must not be reported as a cycle.
        pa = _make_product_automaton(transitions={v: []}, variables={'p0'})
        mscc = {v}

        cycles = pa.find_simple_cycles_in_mscc(mscc)

        self.assertEqual(cycles, [])

    def test_ordinary_two_cycle_still_detected(self):
        a, b = ('s0', 'b0'), ('s1', 'b0')
        pa = _make_product_automaton(transitions={a: [b], b: [a]}, variables={'p0'})
        mscc = {a, b}

        cycles = pa.find_simple_cycles_in_mscc(mscc)

        self.assertEqual(len(cycles), 1, f"expected exactly one 2-cycle (deduplicated), got {cycles}")
        self.assertEqual(set(cycles[0]), {a, b})
        self.assertEqual(len(cycles[0]), 2)

    def test_self_loop_and_larger_cycle_coexist_without_double_counting(self):
        # a has both a self-loop and participates in a 2-cycle with b --
        # must find exactly the two distinct cycles [a] and [a, b]/[b, a],
        # not merge or drop either.
        a, b = ('s0', 'b0'), ('s1', 'b0')
        pa = _make_product_automaton(transitions={a: [a, b], b: [a]}, variables={'p0'})
        mscc = {a, b}

        cycles = pa.find_simple_cycles_in_mscc(mscc)
        cycle_sets = sorted([sorted(map(str, c)) for c in cycles])

        self.assertEqual(len(cycles), 2, f"expected [a] and a 2-cycle, got {cycles}")
        self.assertIn([str(a)], cycle_sets)
        two_cycles = [c for c in cycle_sets if len(c) == 2]
        self.assertEqual(len(two_cycles), 1)

    def test_self_loop_cycle_weight_vector(self):
        # This is the CYCLE-ANTI(2) regression concretely: a state with
        # payoff 2 for both players, self-looped forever, must average to
        # exactly {p0: 2.0, p1: 2.0} -- not skipped, not diluted.
        v = ('diff_state', 'b1')
        pa = _make_product_automaton(
            transitions={v: [v]},
            variables={'p0', 'p1'},
            numeric_vals={'diff_state': {'p0': 2.0, 'p1': 2.0}},
        )
        cycles = pa.find_simple_cycles_in_mscc({v})
        self.assertEqual(len(cycles), 1)

        values = pa.compute_cycle_values(cycles[0])
        self.assertEqual(values, {'p0': 2.0, 'p1': 2.0})

    def test_two_cycle_weight_vector_is_the_average(self):
        a, b = ('s_lo', 'b0'), ('s_hi', 'b0')
        pa = _make_product_automaton(
            transitions={a: [b], b: [a]},
            variables={'p0'},
            numeric_vals={'s_lo': {'p0': 0.0}, 's_hi': {'p0': 2.0}},
        )
        cycles = pa.find_simple_cycles_in_mscc({a, b})
        self.assertEqual(len(cycles), 1)

        values = pa.compute_cycle_values(cycles[0])
        self.assertAlmostEqual(values['p0'], 1.0)


if __name__ == '__main__':
    unittest.main()
