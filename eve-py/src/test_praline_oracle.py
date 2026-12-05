# -*- coding: utf-8 -*-
"""Praline case study: the oracle reproduces Praline's published results."""
import unittest

from benchmarks.praline_games import MEDIUM, POWER, PralineGame, to_srml
from benchmarks.praline_oracle import oracle


class PralineOracleTest(unittest.TestCase):
    def test_power_control_22_published(self):
        o = oracle(POWER, 2, 2)
        self.assertEqual((o["states"], o["praline_edges"]), (9, 25))
        self.assertEqual(o["equilibrium_payoffs"], [(110, 110), (94, 94)])
        g = o["game"]
        table = {s: g.payoffs(s) for s in g.states}
        self.assertEqual(table[(1, 1)], (110, 110))
        self.assertEqual(table[(2, 1)], (131, 76))
        self.assertEqual(table[(0, 2)], (0, 210))

    def test_medium_access_21_published(self):
        o = oracle(MEDIUM, 2, 1)
        self.assertEqual((o["states"], o["praline_edges"]), (5, 10))
        self.assertEqual(o["equilibrium_payoffs"], [(1, 1)])

    def test_structure(self):
        for fam, n, c in ((POWER, 2, 3), (MEDIUM, 2, 2), (MEDIUM, 3, 2)):
            g = PralineGame(fam, n, c)
            self.assertTrue(g.eventually_constant())
            self.assertTrue(g.actions_inferable())
            # forbidden actions duplicate action 0: no new (state, successor) pairs
            self.assertEqual(g.distinct_successor_pairs(all_actions=True), g.praline_edge_count())

    def test_srml_has_one_command_per_state_and_joint_action(self):
        o = oracle(POWER, 2, 2)
        text = to_srml(o["game"], "F G hi_110", o["hi_values"], "t")
        self.assertEqual(text.count("  :: s_"), 9 * 4)
        self.assertIn(":: (P1, s_1_1, 110);", text)


if __name__ == "__main__":
    unittest.main()
