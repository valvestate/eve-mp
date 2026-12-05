"""Differential test: the worklist solve_sepm (production) against the
original full-sweep _solve_sepm_sweep (reference), on random total arenas
and on their threshold-reweighted and mirrored versions -- exactly the
graphs Brim et al.'s Algorithm 2 hands to SEPM."""
import random
import unittest

from igraph import Graph

from mp_solver.energy_games import (
    TOP, _solve_sepm_sweep, mirror_game, reweight_threshold, solve_sepm,
)


def random_arena(rng, n, max_out, wmax):
    g = Graph(directed=True)
    g.add_vertices(n)
    g.vs['owner'] = [rng.randint(0, 1) for _ in range(n)]
    g.vs['label'] = [f"v{i}" for i in range(n)]
    edges, weights = [], []
    for v in range(n):
        for _ in range(rng.randint(1, max_out)):  # total arena; parallel edges and self-loops allowed
            edges.append((v, rng.randrange(n)))
            weights.append(rng.randint(-wmax, wmax))
    g.add_edges(edges)
    g.es['weight'] = weights
    return g


class TestWorklistMatchesSweep(unittest.TestCase):
    def check(self, g):
        got, ref = solve_sepm(g), _solve_sepm_sweep(g)
        self.assertEqual(set(got), set(ref))
        for vid in ref:
            if ref[vid] is TOP:
                self.assertIs(got[vid], TOP, vid)
            else:
                self.assertEqual(got[vid], ref[vid], vid)

    def test_random_arenas(self):
        rng = random.Random(20261205)
        for trial in range(400):
            n = rng.randint(1, 12)
            g = random_arena(rng, n, rng.randint(1, 4), rng.choice([1, 3, 10, 50]))
            with self.subTest(trial=trial):
                self.check(g)

    def test_reweighted_and_mirrored(self):
        rng = random.Random(7)
        for trial in range(150):
            g = random_arena(rng, rng.randint(2, 10), 3, 20)
            q = rng.randint(1, 6)
            p = rng.randint(-20 * q, 20 * q)
            rw = reweight_threshold(g, p, q)
            with self.subTest(trial=trial):
                self.check(rw)
                self.check(mirror_game(rw))

    def test_empty(self):
        self.assertEqual(solve_sepm(Graph(directed=True)), {})


if __name__ == '__main__':
    unittest.main()
