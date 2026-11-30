"""Tests for Phase 2 of the Brim et al. mean-payoff solver replacement
(mp_solver/exact_value.py): Algorithm 2, exact per-vertex mean-payoff
values via recursive rational bisection on top of the (already tested,
unchanged) Phase 1 primitives in mp_solver/energy_games.py.

mp_solver.value_iteration.solve_mp_game_exact is used only as an
independent oracle for differential testing, in EVE's own convention.

Vertex-identity note: solve_mean_payoff_exact returns {vid: Fraction},
keyed by the stable vertex id (energy_games._ensure_vertex_ids), not by
label. _brim_graph/_eve_graph assign vids matching creation order, so
_vid_by_label works for the ordinary (non-colliding) fixtures used
throughout most of this file; TestVertexIdentityThroughRecursion below
specifically exercises label collisions and induced-subgraph
renumbering, which is exactly the case a label-keyed result could not
represent at all.
"""
import unittest
from fractions import Fraction

from igraph import Graph

from mp_solver.energy_games import _ensure_vertex_ids, eve_to_brim_owner, vertex_labels
from mp_solver.exact_value import solve_mean_payoff_exact
from mp_solver.value_iteration import solve_mp_game_exact


def _brim_graph(vertices, edges):
    """vertices: {label: owner}. edges: [(src_label, dst_label, weight)]."""
    g = Graph(directed=True)
    labels = list(vertices.keys())
    index = {label: i for i, label in enumerate(labels)}
    for label in labels:
        g.add_vertex(label=label, owner=vertices[label])
    for src, dst, w in edges:
        g.add_edge(source=index[src], target=index[dst], weight=w)
    _ensure_vertex_ids(g)
    return g


def _eve_graph(vertices, edges):
    """vertices: {label: player} (EVE convention: 0=MIN, 1=MAX)."""
    g = Graph(directed=True)
    labels = list(vertices.keys())
    index = {label: i for i, label in enumerate(labels)}
    for label in labels:
        g.add_vertex(label=label, player=vertices[label])
    for src, dst, w in edges:
        g.add_edge(source=index[src], target=index[dst], weight=w)
    _ensure_vertex_ids(g)
    return g


def _vid_by_label(g, label):
    for v in g.vs:
        if v['label'] == label:
            return v['vid']
    raise KeyError(label)


# ---------------------------------------------------------------------------
# Exact values 0, 1, -1, 1/2, 2/3
# ---------------------------------------------------------------------------

class TestKnownValues(unittest.TestCase):

    def _assert_all(self, g, expected: Fraction):
        values = solve_mean_payoff_exact(g)
        self.assertEqual(len(values), len(g.vs))
        for vid, value in values.items():
            self.assertEqual(value, expected, f"vid={vid}: got {value}, expected {expected}")
            self.assertIsInstance(value, Fraction)

    def test_value_zero(self):
        g = _brim_graph({'A': 0}, [('A', 'A', 0)])
        self._assert_all(g, Fraction(0))

    def test_value_one(self):
        for owner in (0, 1):
            g = _brim_graph({'A': owner}, [('A', 'A', 1)])
            self._assert_all(g, Fraction(1))

    def test_value_minus_one(self):
        for owner in (0, 1):
            g = _brim_graph({'A': owner}, [('A', 'A', -1)])
            self._assert_all(g, Fraction(-1))

    def test_value_one_half(self):
        g = _brim_graph({'U': 0, 'V': 1}, [('U', 'V', 0), ('V', 'U', 1)])
        self._assert_all(g, Fraction(1, 2))

    def test_value_two_thirds(self):
        g = _brim_graph(
            {'U': 0, 'V': 1, 'W': 0},
            [('U', 'V', 1), ('V', 'W', 1), ('W', 'U', 0)],
        )
        self._assert_all(g, Fraction(2, 3))


# ---------------------------------------------------------------------------
# Recursive cases with multiple distinct vertex values, including negative
# and positive values in the same game.
# ---------------------------------------------------------------------------

class TestMultipleDistinctValues(unittest.TestCase):

    def test_disconnected_components_negative_zero_positive(self):
        g = _brim_graph(
            {'Neg': 0, 'Zero': 1, 'Pos': 0},
            [('Neg', 'Neg', -1), ('Zero', 'Zero', 0), ('Pos', 'Pos', 3)],
        )
        values = solve_mean_payoff_exact(g)
        self.assertEqual(values[_vid_by_label(g, 'Neg')], Fraction(-1))
        self.assertEqual(values[_vid_by_label(g, 'Zero')], Fraction(0))
        self.assertEqual(values[_vid_by_label(g, 'Pos')], Fraction(3))

    def test_connected_branching_existential_prefers_higher_value_successor(self):
        # M (owner=0, existential/MAX-payoff role) can route to either A
        # (self-loop weight 4, value 4) or B (self-loop weight -2, value
        # -2) via free (weight-0) edges. M being existential, its own
        # value equals whichever successor it prefers -- the higher one,
        # 4 -- exercising a recursion that must separate M and A's value
        # (4) from B's (-2), both a positive and a negative value
        # present, and (per hand-trace in the Phase 2 report) several
        # extra a1==a2 bisection rounds within the {M,A} subgame before
        # the exact value 4 is pinned down.
        g = _brim_graph(
            {'M': 0, 'A': 0, 'B': 1},
            [('M', 'A', 0), ('M', 'B', 0), ('A', 'A', 4), ('B', 'B', -2)],
        )
        values = solve_mean_payoff_exact(g)
        self.assertEqual(values[_vid_by_label(g, 'M')], Fraction(4))
        self.assertEqual(values[_vid_by_label(g, 'A')], Fraction(4))
        self.assertEqual(values[_vid_by_label(g, 'B')], Fraction(-2))

    def test_universal_owner_forces_lower_value_successor(self):
        # Same shape as above but M is owner=1 (universal): M is forced
        # to the WORST of its two options, so M's value should track B's
        # (-2), not A's (4).
        g = _brim_graph(
            {'M': 1, 'A': 0, 'B': 1},
            [('M', 'A', 0), ('M', 'B', 0), ('A', 'A', 4), ('B', 'B', -2)],
        )
        values = solve_mean_payoff_exact(g)
        self.assertEqual(values[_vid_by_label(g, 'M')], Fraction(-2))
        self.assertEqual(values[_vid_by_label(g, 'A')], Fraction(4))
        self.assertEqual(values[_vid_by_label(g, 'B')], Fraction(-2))

    def test_three_distinct_finite_values_plus_choice(self):
        # C (existential) chooses among three self-loop-backed successors
        # with distinct values -5, 2, 7 -- must correctly pick the best
        # (7) while still reporting each successor's own distinct value.
        g = _brim_graph(
            {'C': 0, 'X': 0, 'Y': 0, 'Z': 0},
            [
                ('C', 'X', 0), ('C', 'Y', 0), ('C', 'Z', 0),
                ('X', 'X', -5), ('Y', 'Y', 2), ('Z', 'Z', 7),
            ],
        )
        values = solve_mean_payoff_exact(g)
        self.assertEqual(values[_vid_by_label(g, 'X')], Fraction(-5))
        self.assertEqual(values[_vid_by_label(g, 'Y')], Fraction(2))
        self.assertEqual(values[_vid_by_label(g, 'Z')], Fraction(7))
        self.assertEqual(values[_vid_by_label(g, 'C')], Fraction(7))


# ---------------------------------------------------------------------------
# Vertex identity through recursion: label collisions AND induced-subgraph
# renumbering, together -- the exact scenario that broke CYCLE-ANTI(3).
# ---------------------------------------------------------------------------

class TestVertexIdentityThroughRecursion(unittest.TestCase):

    def test_recursive_split_with_colliding_labels_on_both_sides(self):
        # 4 vertices, only 2 distinct labels ('lo' x2, 'hi' x2), forcing
        # a1/a2 bisection to actually recurse (weight range wide enough
        # that round 0 cannot resolve everyone): two 'lo'-labelled
        # self-loops with DIFFERENT weights (-6 and -1) end up on the
        # low side of the split, two 'hi'-labelled self-loops (5 and 9)
        # on the high side. Every vertex must keep its own distinct
        # value; a label-keyed implementation could not even represent
        # this (2 values fighting over 1 'lo' slot, 2 over 1 'hi' slot).
        g = _brim_graph(
            {'a': 0, 'b': 0, 'c': 0, 'd': 0},
            [('a', 'a', -6), ('b', 'b', -1), ('c', 'c', 5), ('d', 'd', 9)],
        )
        # relabel to force real collisions post-construction (keeps the
        # _brim_graph helper's uniqueness assumption intact for vid
        # look-up by construction order, done via .index below instead
        # of _vid_by_label, since labels are no longer unique here).
        g.vs[0]['label'] = 'lo'
        g.vs[1]['label'] = 'lo'
        g.vs[2]['label'] = 'hi'
        g.vs[3]['label'] = 'hi'

        vid_a, vid_b, vid_c, vid_d = (g.vs[i]['vid'] for i in range(4))
        values = solve_mean_payoff_exact(g)

        self.assertEqual(len(values), 4, "all 4 vertices must be present despite 2 shared labels")
        self.assertEqual(values[vid_a], Fraction(-6))
        self.assertEqual(values[vid_b], Fraction(-1))
        self.assertEqual(values[vid_c], Fraction(5))
        self.assertEqual(values[vid_d], Fraction(9))

    def test_vid_stable_across_induced_subgraph_renumbering(self):
        # Force a genuine multi-level recursion (the {M,A} sub-game from
        # TestMultipleDistinctValues needs several a1==a2 rounds where
        # the SAME vertex set is re-subgraphed repeatedly, renumbering
        # .index each time) while ALSO colliding M and A's labels, to
        # confirm vid (not the transient post-subgraph .index) is what
        # correctly tracks identity across that repeated renumbering.
        g = _brim_graph(
            {'M': 0, 'A': 0, 'B': 1},
            [('M', 'A', 0), ('M', 'B', 0), ('A', 'A', 4), ('B', 'B', -2)],
        )
        g.vs[0]['label'] = 'same'  # M
        g.vs[1]['label'] = 'same'  # A
        vid_m, vid_a, vid_b = (g.vs[i]['vid'] for i in range(3))

        values = solve_mean_payoff_exact(g)
        self.assertEqual(len(values), 3)
        self.assertEqual(values[vid_m], Fraction(4))
        self.assertEqual(values[vid_a], Fraction(4))
        self.assertEqual(values[vid_b], Fraction(-2))

    def test_vertex_labels_helper_maps_back_correctly_after_collision(self):
        g = _brim_graph({'x': 0, 'y': 0}, [('x', 'x', 1), ('y', 'y', 2)])
        g.vs[0]['label'] = 'shared'
        g.vs[1]['label'] = 'shared'
        vid_x, vid_y = g.vs[0]['vid'], g.vs[1]['vid']

        labels = vertex_labels(g)
        self.assertEqual(labels[vid_x], 'shared')
        self.assertEqual(labels[vid_y], 'shared')
        self.assertEqual(len(labels), 2, "both vids must appear even though their labels collide")

        values = solve_mean_payoff_exact(g)
        self.assertEqual(values[vid_x], Fraction(1))
        self.assertEqual(values[vid_y], Fraction(2))


# ---------------------------------------------------------------------------
# Differential tests against the old exact solver (EVE convention).
# ---------------------------------------------------------------------------

class TestDifferentialAgainstOldSolver(unittest.TestCase):

    def _check(self, g_eve):
        old_values = solve_mp_game_exact(g_eve)  # untouched, label-keyed; fixtures here have no collision
        g_brim = eve_to_brim_owner(g_eve)
        new_values = solve_mean_payoff_exact(g_brim)
        labels = vertex_labels(g_brim)
        vid_by_label = {lbl: vid for vid, lbl in labels.items()}

        self.assertEqual(set(old_values.keys()), set(vid_by_label.keys()))
        for label, old_value in old_values.items():
            new_value = new_values[vid_by_label[label]]
            self.assertIsInstance(new_value, Fraction)
            self.assertEqual(
                new_value, Fraction(old_value).limit_denominator(1000),
                f"{label}: old={old_value} new={new_value}",
            )

    def test_small_branching_game(self):
        g = _eve_graph(
            {'A': 1, 'B': 0},
            [('A', 'B', 2), ('A', 'A', -1), ('B', 'A', 0)],
        )
        self._check(g)

    def test_five_vertex_game_from_existing_test_suite(self):
        g = _eve_graph(
            {'x': 1, 'v': 1, 'y': 0, 'z': 0, 'w': 0},
            [
                ('x', 'z', 3),
                ('y', 'x', 2), ('y', 'z', 1),
                ('z', 'y', -3), ('z', 'w', 1),
                ('v', 'z', 1), ('v', 'w', 0),
                ('w', 'v', -4),
            ],
        )
        self._check(g)

    def test_negative_and_positive_weights_together(self):
        g = _eve_graph(
            {'P': 1, 'Q': 0, 'R': 1},
            [('P', 'Q', 5), ('Q', 'P', -3), ('Q', 'R', -1), ('R', 'R', -2)],
        )
        self._check(g)


if __name__ == '__main__':
    unittest.main()
