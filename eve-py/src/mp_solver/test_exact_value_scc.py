"""solve_mean_payoff_exact_scc (production punishment solver) and
solve_mean_payoff_exact against an independent brute-force oracle (small
games), and against each other (larger games)."""
import itertools
import random
from fractions import Fraction
import unittest

from igraph import Graph

from mp_solver.exact_value import solve_mean_payoff_exact, solve_mean_payoff_exact_scc


def arena(rng, n, edge_fn, wmax):
    g = Graph(directed=True)
    g.add_vertices(n)
    g.vs['owner'] = [rng.randint(0, 1) for _ in range(n)]
    g.vs['label'] = [f"v{i}" for i in range(n)]
    edges = []
    for v in range(n):
        for t in edge_fn(v):
            edges.append((v, t))
    g.add_edges(edges)
    g.es['weight'] = [rng.randint(-wmax, wmax) for _ in edges]
    return g


def brute_force_values(g):
    """Mean-payoff games are positionally determined: value(v) = max over
    owner-0 (MAX) positional strategies of min over owner-1 positional
    strategies of the mean weight of the cycle the play from v ends in."""
    n = len(g.vs)
    out = [[] for _ in range(n)]
    for (s, t), w in zip(g.get_edgelist(), g.es['weight']):
        out[s].append((t, w))
    max_vs = [v for v in range(n) if g.vs[v]['owner'] == 0]
    min_vs = [v for v in range(n) if g.vs[v]['owner'] == 1]

    def cycle_mean(start, choice):
        seen, path, v = {}, [], start
        while v not in seen:
            seen[v] = len(path)
            t, w = out[v][choice[v]]
            path.append(w)
            v = t
        cyc = path[seen[v]:]
        return Fraction(sum(cyc), len(cyc))

    vals = {}
    for start in range(n):
        best = None
        for sig in itertools.product(*[range(len(out[v])) for v in max_vs]):
            worst = None
            for tau in itertools.product(*[range(len(out[v])) for v in min_vs]):
                choice = dict(zip(max_vs, sig))
                choice.update(zip(min_vs, tau))
                m = cycle_mean(start, choice)
                worst = m if worst is None or m < worst else worst
            best = worst if best is None or worst > best else best
        vals[start] = best
    return vals


class TestAgainstBruteForce(unittest.TestCase):
    def test_small_random(self):
        rng = random.Random(99)
        for trial in range(300):
            n = rng.randint(1, 5)
            g = arena(rng, n, lambda v: [rng.randrange(n) for _ in range(rng.randint(1, 2))],
                      rng.choice([2, 5, 20]))
            oracle = brute_force_values(g)
            with self.subTest(trial=trial):
                self.assertEqual(solve_mean_payoff_exact_scc(g.copy()), oracle)
                self.assertEqual(solve_mean_payoff_exact(g.copy()), oracle)

    def test_regression_one_sided_bracket(self):
        # found by the differential test: the bisection reached a bracket
        # with an admissible fraction on one side of the midpoint only
        rng = random.Random(1205)
        for trial in range(6):
            n = rng.randint(1, 9)
            g = arena(rng, n, lambda v: [rng.randrange(n) for _ in range(rng.randint(1, 3))],
                      rng.choice([2, 5, 20]))
        self.assertEqual(solve_mean_payoff_exact_scc(g.copy()), solve_mean_payoff_exact(g.copy()))


class TestSccMatchesWhole(unittest.TestCase):
    def check(self, g):
        whole = solve_mean_payoff_exact(g.copy())
        scc = solve_mean_payoff_exact_scc(g.copy())
        self.assertEqual(scc, whole)

    def test_random_general(self):
        rng = random.Random(1205)
        for trial in range(200):
            n = rng.randint(1, 9)
            g = arena(rng, n, lambda v: [rng.randrange(n) for _ in range(rng.randint(1, 3))],
                      rng.choice([2, 5, 20]))
            with self.subTest(trial=trial):
                self.check(g)

    def test_mostly_acyclic(self):
        # forward edges plus occasional self-loops / back-edges to the
        # previous vertex, sinks with self-loops: EVE punishment-game shape
        rng = random.Random(42)
        for trial in range(200):
            n = rng.randint(2, 14)

            def edges(v):
                es = [rng.randrange(v, n) for _ in range(rng.randint(1, 3))]
                if v == n - 1:
                    es = [v]
                if v > 0 and rng.random() < 0.15:
                    es.append(v - 1)
                return es
            g = arena(rng, n, edges, rng.choice([3, 50, 210]))
            with self.subTest(trial=trial):
                self.check(g)

    def test_single_scc(self):
        rng = random.Random(3)
        for trial in range(60):
            n = rng.randint(2, 7)
            g = arena(rng, n, lambda v: [(v + 1) % n] + [rng.randrange(n) for _ in range(rng.randint(0, 2))], 10)
            with self.subTest(trial=trial):
                self.check(g)


if __name__ == '__main__':
    unittest.main()
