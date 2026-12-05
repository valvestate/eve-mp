"""compute_G_z must not leave a state without outgoing edges in G_z.

Shape of the medium_access_21 failure (z = (P1:0, P2:1)): the initial
state's only secure edge leads to a state C that has no secure edge at
all. The old code kept init (it had a secure edge) but dropped C and the
edge into it, so init had no outgoing edge in G_z and the LTL+MP checker
rejected the structure. G_z is now the greatest fixpoint: every kept
state keeps at least one secure edge into the kept set."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction

from igraph import Graph

import mean_payoff as mp

HERE = os.path.dirname(os.path.abspath(__file__))


class TestComputeGzDeadState(unittest.TestCase):
    def setUp(self):
        self._orig_modules = list(mp.game_spec.modules)
        mp.game_spec.modules = [(None, {'i'}, {'a'})]

    def tearDown(self):
        mp.game_spec.modules = self._orig_modules

    def test_state_whose_only_secure_edge_leads_to_dropped_state_is_dropped(self):
        g = Graph(directed=True)
        for name in ['s', 'C', 'X', 'Y', 'K']:
            g.add_vertex(label=[name])
        s, C, X, Y, K = range(5)
        g.add_edge(s, C, direction=frozenset())        # s's only edge: secure (no alternative)
        g.add_edge(C, X, direction=frozenset())        # C's two edges are unilateral
        g.add_edge(C, Y, direction=frozenset({'a'}))   # alternatives of each other ...
        g.add_edge(X, X, direction=frozenset())
        g.add_edge(Y, Y, direction=frozenset())
        g.add_edge(K, K, direction=frozenset())        # unrelated state that must stay
        # ... and both targets are worth 1 > z = 0 to player i: C has no secure edge.
        punishments = {'i': {X: Fraction(1), Y: Fraction(1)}}
        G_z = mp.compute_G_z(g, punishments, {'i': Fraction(0)})

        labels = {v['label'][0] for v in G_z.vs}
        self.assertNotIn('C', labels)
        self.assertNotIn('s', labels, "s's only secure edge leads to dropped C")
        self.assertEqual(labels, {'X', 'Y', 'K'})
        for v in G_z.vs:
            self.assertGreater(G_z.outdegree(v.index), 0, v['label'])


class TestMediumAccess21EndToEnd(unittest.TestCase):
    """The four medium_access_21 queries used to exit with code 4."""
    CASES = [("n", "ne", True), ("e", "e_f_g_hi_1", True),
             ("e", "e_f_g_hi_2", False), ("a", "a_f_g_hi_1", True)]

    def test_queries_answer_with_oracle_value(self):
        for letter, name, expected in self.CASES:
            with self.subTest(query=name), tempfile.TemporaryDirectory() as d:
                prof = os.path.join(d, "p.json")
                path = os.path.join("experiments", "praline_v1", f"praline_medium_access_2p_E1__{name}.rml")
                r = subprocess.run([sys.executable, os.path.join(HERE, "eve_mp.py"), letter, path, "-q",
                                    "--profile-out", prof, "--temporal-mode", "ltl"],
                                   cwd=HERE, capture_output=True, text=True, timeout=300)
                self.assertNotEqual(r.returncode, 4, r.stderr[-800:])
                with open(prof) as f:
                    self.assertIs(json.load(f)["result"], expected)


if __name__ == '__main__':
    unittest.main()
