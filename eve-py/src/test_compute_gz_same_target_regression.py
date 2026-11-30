# -*- coding: utf-8 -*-
'Minimal instance: from state s, a candidate joint action reaches state\nt; a DISTINCT unilateral alternative available to player i (same other-\nplayers\' commitment, different own action) also reaches t; t\'s\npunishment value for i exceeds z_i. The candidate edge must therefore be\ninsecure -- deviating to the alternative gives player i a state whose\nguaranteed value exceeds what z_i promises it, regardless of the fact\nthat both actions happen to land on the same next state.\n\nThe old code\'s `alt_edge.target == edge.target: continue` treated this\nsame-target alternative as a "raw parallel-edge duplicate" and skipped\nthe punishment comparison entirely, so it wrongly reported the candidate\nedge as secure.\n\nThis builds the tiny two-player-game graph directly (an igraph Graph\nwith \'direction\' edge attributes, matching what create_player_game\'s\ncaller -- compute_G_z -- expects) rather than routing through the full\nSRML/parser pipeline, and monkeypatches mean_payoff.game_spec.modules\n(the only global compute_G_z reads) to a single fake player module --\ncompute_G_z itself has no other dependency on the parser.'























import unittest
from fractions import Fraction

from igraph import Graph

import mean_payoff as mp


class TestComputeGzSameTargetRegression(unittest.TestCase):
    def setUp(self):
        self._orig_modules = list(mp.game_spec.modules)
        # One player 'i' owning boolean variable 'a'; m[1] is the
        # singleton {player_name} set, m[2] the set of owned vars --
        # exactly what `players = [(list(m[1])[0], m[2]) for m in
        # game_spec.modules]` in compute_G_z expects.
        mp.game_spec.modules = [(None, {'i'}, {'a'})]

    def tearDown(self):
        mp.game_spec.modules = self._orig_modules

    def _build_graph(self):
        g = Graph(directed=True)
        g.add_vertex(label=['s'])  # index 0
        g.add_vertex(label=['t'])  # index 1
        g.add_vertex(label=['A'])  # index 2 -- harmless alternative target
        s, t, A = g.vs[0], g.vs[1], g.vs[2]

        # Candidate action: coalition sets b=True (not owned by i, but
        # named here only via 'other' component semantics -- direction
        # just lists every TRUE variable of the joint action), player i
        # sets a=False -> reaches t.
        g.add_edge(source=s, target=t, direction=frozenset({'b'}))
        # Distinct unilateral alternative by player i: same other-player
        # commitment (b still True), i's OWN action flips to a=True ->
        # ALSO reaches t (the same-target case this fix is about).
        g.add_edge(source=s, target=t, direction=frozenset({'a', 'b'}))
        # A genuinely different (safe) action: coalition sets nothing
        # (other-component == {}), no alternative edge shares that
        # other-component, so it is trivially secure -- keeps state s in
        # G_z via this edge regardless of the s->t edges' fate, so the
        # test can assert precisely which EDGES survive, not just state
        # membership.
        g.add_edge(source=s, target=A, direction=frozenset())

        # compute_G_z only keeps an edge if BOTH endpoints survive into
        # G_z, and only keeps a state if it has at least one secure
        # outgoing edge -- so t/A need some (trivially secure, no
        # competing alternative) outgoing edge of their own to remain
        # eligible targets, matching every real LTS's totality.
        g.add_edge(source=t, target=t, direction=frozenset())
        g.add_edge(source=A, target=A, direction=frozenset())

        return g, s, t, A

    def test_same_target_alternative_makes_candidate_insecure(self):
        g, s, t, A = self._build_graph()

        # pun_i(t) = 1 > z_i = 0: player i strictly profits from reaching
        # t, so any action from which i can unilaterally reach t must be
        # insecure.
        punishments = {'i': {t.index: Fraction(1)}}
        z_vector = {'i': Fraction(0)}

        G_z = mp.compute_G_z(g, punishments, z_vector)

        edge_pairs = {
            (g.vs[e.source]['label'][0], g.vs[e.target]['label'][0])
            for e in G_z.es
        }

        # The two s->t actions must both be excluded (each is a
        # deviation target for the other, and t's punishment exceeds
        # z_i) -- neither survives into G_z.
        self.assertNotIn(('s', 't'), edge_pairs,
                          "s->t edge (candidate action) must be insecure and excluded from G_z")

        # The unrelated, non-competing s->A action has no matching
        # alternative and must remain secure.
        self.assertIn(('s', 'A'), edge_pairs,
                       "s->A edge (no competing alternative) must remain secure")

        # State s itself must still be present in G_z (it has the one
        # secure s->A edge) -- this distinguishes "the specific insecure
        # edge was dropped" from "the whole state vanished".
        state_labels = {v['label'][0] for v in G_z.vs}
        self.assertIn('s', state_labels)

    def test_equality_remains_secure(self):
        # Same graph, but pun_i(t) == z_i exactly: equality must remain
        # secure (per compute_G_z's own docstring/spec), so both s->t
        # actions should now survive.
        g, s, t, A = self._build_graph()
        punishments = {'i': {t.index: Fraction(1)}}
        z_vector = {'i': Fraction(1)}

        G_z = mp.compute_G_z(g, punishments, z_vector)
        edge_pairs = {
            (g.vs[e.source]['label'][0], g.vs[e.target]['label'][0])
            for e in G_z.es
        }
        self.assertIn(('s', 't'), edge_pairs)


if __name__ == '__main__':
    unittest.main()
