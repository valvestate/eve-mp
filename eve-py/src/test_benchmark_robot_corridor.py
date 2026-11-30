"""Regression tests for the ROBOT-CORRIDOR(m) generator
(benchmarks/robot_corridor.py) against its own independent analytic
oracle -- computed from the mathematical definition only, never by
calling the solver.

Structural counts, punishment values, and (since exact rational threshold
support landed end-to-end -- ltl_lim_avg_checker's grammar now accepts
p/q literals, and local_lp.py/flow_lp.py parse them as exact Fraction,
see ltl_lim_avg_checker/core/test_ltllim_parser_rational.py) NON-EMPTINESS
/E-Nash/A-Nash are all fully verified end-to-end (generator -> parser ->
mean_payoff.py -> ltl_lim_avg_checker), previously blocked on
format_threshold_exact refusing to embed the family's non-integral (1/2)
punishment value as a threshold (see TestRobotCorridorNashQueries below).
"""
import unittest
from fractions import Fraction

import parsrml as game_spec
import ply.yacc as yacc

import mean_payoff as mp
from srml2lts import Arena2LTS
from srmlutil import updateLabM

from benchmarks.robot_corridor import (
    generate_srml, expected_counts, analytic_oracle, expected_memoryless_payoff,
    EXPECTED_PUNISHMENT,
)


def _reset_parsrml():
    game_spec.modules.clear()
    game_spec.environment.clear()
    game_spec.payoffs.clear()
    game_spec.propFormula.clear()
    game_spec.PFAlphabets.clear()
    game_spec.alphabets.clear()


def _load_text(srml_text):
    _reset_parsrml()
    yacc.parse(srml_text)
    M = Arena2LTS(game_spec.modules)
    updateLabM(M)
    return M


class TestRobotCorridorGeneratorStructure(unittest.TestCase):
    'EVE-MP verification utilities.'















    def test_state_count(self):
        for m in (2, 3, 4, 5):
            with self.subTest(m=m):
                counts = expected_counts(m)
                lts = _load_text(generate_srml(m, "both"))
                self.assertEqual(len(lts.vs), counts["state_count"], f"m={m} |S|")

    def test_unique_transition_pair_count(self):
        for m in (2, 3, 4, 5):
            with self.subTest(m=m):
                counts = expected_counts(m)
                lts = _load_text(generate_srml(m, "both"))
                unique_pairs = {(e.source, e.target) for e in lts.es}
                self.assertEqual(len(unique_pairs), counts["transition_count"], f"m={m} unique (src,tgt) pairs")

    def test_raw_edge_count_matches_known_multiplicity_formula(self):
        for m in (2, 3, 4, 5):
            with self.subTest(m=m):
                lts = _load_text(generate_srml(m, "both"))
                self.assertEqual(len(lts.es), 20 * m, f"m={m} raw |E| (20m, see class docstring)")

    def test_every_state_has_an_outgoing_edge(self):
        lts = _load_text(generate_srml(3, "both"))
        for v in lts.vs:
            self.assertGreater(len(lts.incident(v, mode="out")), 0, f"state {v['label']} has no outgoing edge")

    def test_generator_rejects_m_below_2(self):
        with self.assertRaises(ValueError):
            generate_srml(1)

    def test_generator_rejects_unknown_query(self):
        with self.assertRaises(ValueError):
            generate_srml(2, query="not_a_real_query")


class TestRobotCorridorPunishmentValues(unittest.TestCase):
    """The intended pure-strategy punishment value, pun_1(s)=pun_2(s)=1/2
    for every state, checked directly via mean_payoff.find_punishment_values
    -- this does not go through format_threshold_exact (which only
    applies when embedding a threshold into an LTL+MP formula string), so
    it is unaffected by the limitation documented below."""

    def test_punishment_is_one_half_everywhere(self):
        for m in (2, 3, 4, 5):
            with self.subTest(m=m):
                lts = _load_text(generate_srml(m, "both"))
                punishments = mp.find_punishment_values(lts)
                self.assertTrue(punishments, "solver returned no punishment values")
                for player_name, per_state in punishments.items():
                    self.assertTrue(per_state, f"{player_name} has no punishment values")
                    for state_id, value in per_state.items():
                        self.assertEqual(
                            value, EXPECTED_PUNISHMENT,
                            f"m={m} player={player_name} state={state_id}: {value} != {EXPECTED_PUNISHMENT}",
                        )


class TestRobotCorridorMemorylessPayoffInvariant(unittest.TestCase):
    """u1 + u2 == 3/2 for every r (checkpoints split r/(m-r) between the
    two players), and the r=0/r=m extremes coincide with each player's
    punishment value (1/2) -- a pure consistency check on the analytic
    oracle itself, independent of the solver."""

    def test_payoffs_sum_to_three_halves_and_bracket_the_punishment_value(self):
        for m in (2, 3, 4, 5):
            for r in range(m + 1):
                with self.subTest(m=m, r=r):
                    payoff = expected_memoryless_payoff(m, r)
                    self.assertEqual(payoff["u1"] + payoff["u2"], Fraction(3, 2))
        for m in (2, 3, 4, 5):
            with self.subTest(m=m, r=0):
                self.assertEqual(expected_memoryless_payoff(m, 0)["u1"], EXPECTED_PUNISHMENT)
            with self.subTest(m=m, r=m):
                self.assertEqual(expected_memoryless_payoff(m, m)["u2"], EXPECTED_PUNISHMENT)

    def test_rejects_r_out_of_range(self):
        with self.assertRaises(ValueError):
            expected_memoryless_payoff(3, 4)


class TestRobotCorridorNashQueries(unittest.TestCase):
    """End-to-end NON-EMPTINESS/E-Nash/A-Nash against analytic_oracle(m),
    for m=2..5 -- previously blocked (format_threshold_exact refused to
    embed the family's non-integral 1/2 punishment value as a threshold;
    see git history for the assertRaises version of this class), now
    unblocked by exact rational threshold support landing end-to-end:
    ltl_lim_avg_checker's grammar parses "1/2" as Fraction(1, 2) exactly
    (core/test_ltllim_parser_rational.py), and local_lp.py/flow_lp.py's
    chi-literal regexes do the same (core/test_local_lp.py,
    core/test_flow_lp.py's rational-literal cases)."""

    def test_oracle_values_are_fixed_and_m_independent(self):
        for m in (2, 3, 4, 5):
            with self.subTest(m=m):
                self.assertEqual(analytic_oracle(m), analytic_oracle(2))
        self.assertEqual(
            analytic_oracle(2),
            {
                "nonempty": True,
                "e_nash_both": True,
                "a_nash_both": False,
                "e_nash_either": True,
                "a_nash_either": True,
                "a_nash_cleared": True,
            },
        )

    def test_nonempty(self):
        for m in (2, 3, 4, 5):
            with self.subTest(m=m):
                lts = _load_text(generate_srml(m, "both"))
                self.assertEqual(mp.solve_mp_nonemptiness(lts), analytic_oracle(m)["nonempty"])

    def test_e_nash_and_a_nash_both(self):
        for m in (2, 3, 4, 5):
            oracle = analytic_oracle(m)
            with self.subTest(m=m, query="both", check="e_nash"):
                lts = _load_text(generate_srml(m, "both"))
                self.assertEqual(mp.solve_e_nash_mp(lts), oracle["e_nash_both"])
            with self.subTest(m=m, query="both", check="a_nash"):
                lts = _load_text(generate_srml(m, "both"))
                self.assertEqual(mp.solve_a_nash_mp(lts), oracle["a_nash_both"])

    def test_e_nash_and_a_nash_either(self):
        for m in (2, 3, 4, 5):
            oracle = analytic_oracle(m)
            with self.subTest(m=m, query="either", check="e_nash"):
                lts = _load_text(generate_srml(m, "either"))
                self.assertEqual(mp.solve_e_nash_mp(lts), oracle["e_nash_either"])
            with self.subTest(m=m, query="either", check="a_nash"):
                lts = _load_text(generate_srml(m, "either"))
                self.assertEqual(mp.solve_a_nash_mp(lts), oracle["a_nash_either"])

    def test_a_nash_cleared(self):
        for m in (2, 3, 4, 5):
            with self.subTest(m=m):
                lts = _load_text(generate_srml(m, "cleared"))
                self.assertEqual(mp.solve_a_nash_mp(lts), analytic_oracle(m)["a_nash_cleared"])


if __name__ == "__main__":
    unittest.main()
