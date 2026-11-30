"Tests for Phase 1 of the Brim et al. mean-payoff solver replacement\n(mp_solver/energy_games.py): Small Energy Progress Measures (Algorithm 1),\nexact rational-threshold reweighting, and the three-way partition via the\ndual/mirror game.\n\nVertex-identity note: every function under test here returns/consumes\ndicts and sets keyed by the STABLE VERTEX ID ('vid' attribute, assigned\nby energy_games._ensure_vertex_ids), never by semantic label -- distinct\nvertices can legitimately share a label (see TestVertexIdentityCollisions\nbelow), so a label-keyed result would be unsound in general. _brim_graph/\n_eve_graph assign vids matching creation order (0, 1, 2, ... in the order\nvertices are listed) so ordinary tests can reference a vertex by its\nlabel via _vid_by_label without needing to think about ids explicitly;\nthe collision-focused tests reference vids directly, since that's exactly\nthe case where two vertices' labels cannot disambiguate them."























import unittest
from fractions import Fraction

from igraph import Graph

from mp_solver.energy_games import (
    TOP,
    _ensure_vertex_ids,
    compute_bound,
    solve_sepm,
    reweight_threshold,
    mirror_game,
    decide_ge_threshold,
    decide_le_threshold,
    partition_by_threshold,
    partition_by_threshold_fraction,
    eve_to_brim_owner,
    vertex_labels,
)
from mp_solver.value_iteration import solve_mp_game_exact


def _brim_graph(vertices, edges):
    """vertices: {label: owner}. edges: [(src_label, dst_label, weight)].
    vids are assigned matching creation order (0, 1, 2, ... in the order
    `vertices` is iterated), so _vid_by_label works for these fixtures."""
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
    """Test helper: the vid of the FIRST vertex with this label. Only
    meaningful when labels are unique in the fixture (the common case in
    these tests); collision-focused tests reference vids directly."""
    for v in g.vs:
        if v['label'] == label:
            return v['vid']
    raise KeyError(label)


def _all_vids(g):
    return set(g.vs['vid'])


# ---------------------------------------------------------------------------
# compute_bound (M_G)
# ---------------------------------------------------------------------------

class TestComputeBound(unittest.TestCase):

    def test_matches_hand_computed_bound(self):
        # X->Y weight 0, Y->X weight -1, Y->Y weight 0.
        # X: out-weights {0} -> -w={0} -> max(0,0)=0.
        # Y: out-weights {-1,0} -> -w={1,0} -> max=1 -> max(0,1)=1.
        # M_G = 0 + 1 = 1.
        g = _brim_graph({'X': 0, 'Y': 1}, [('X', 'Y', 0), ('Y', 'X', -1), ('Y', 'Y', 0)])
        self.assertEqual(compute_bound(g), 1)

    def test_all_nonnegative_weights_gives_zero_bound(self):
        g = _brim_graph({'A': 0}, [('A', 'A', 5)])
        self.assertEqual(compute_bound(g), 0)

    def test_vertex_without_out_edge_raises(self):
        g = Graph(directed=True)
        g.add_vertex(label='A', owner=0)
        with self.assertRaises(ValueError):
            compute_bound(g)


# ---------------------------------------------------------------------------
# solve_sepm: hand-derived energy games (both owners, branching, TOP)
# ---------------------------------------------------------------------------

class TestSEPMHandDerived(unittest.TestCase):

    def test_positive_self_loop_needs_zero_credit(self):
        # Energy only ever increases (0,5,10,...): never goes negative,
        # so the minimal initial credit is 0 -- regardless of owner,
        # since there is only one edge. (This is the ENERGY value, not
        # the mean-payoff value -- the mean payoff of this self-loop is
        # 5, which is a completely different question; conflating the
        # two was the actual bug in the old solve_energy_game's
        # documented "self-loop weight 5 gives 0" failure report.)
        for owner in (0, 1):
            with self.subTest(owner=owner):
                g = _brim_graph({'A': owner}, [('A', 'A', 5)])
                f = solve_sepm(g)
                self.assertEqual(f[_vid_by_label(g, 'A')], 0)

    def test_negative_self_loop_needs_unbounded_credit(self):
        # Energy strictly decreases every round: no finite initial
        # credit survives forever.
        for owner in (0, 1):
            with self.subTest(owner=owner):
                g = _brim_graph({'A': owner}, [('A', 'A', -5)])
                f = solve_sepm(g)
                self.assertIs(f[_vid_by_label(g, 'A')], TOP)

    def test_owner_orientation_changes_the_result(self):
        # X -> Y (weight 0); Y -> X (weight -1); Y -> Y (weight 0).
        # X has only one out-edge (owner-insensitive); Y has a genuine
        # choice between "go to X" (costs 1 unit of credit, since
        # Prog(f(X),-1)=f(X)+1) and "stay put" (free, Prog(f(Y),0)=f(Y)).
        #
        # owner(Y)=0 (existential): Y always takes the free self-loop
        # over the costly trip to X -- hand-verified fixed point f(X)=0,
        # f(Y)=0 (converges in 1 sweep from f=0 everywhere: min(0+1,0)=0).
        #
        # owner(Y)=1 (universal): Y is FORCED to cover the worse of its
        # two options every round, and the trip-to-X option's cost keeps
        # growing with f(X) (which itself tracks f(Y)), so the sequence
        # is strictly increasing until it exceeds M_G and collapses to
        # TOP (hand-traced round by round in the Phase 1 report:
        # (0,0)->(0,1)->(1,1)->(1,TOP)->(TOP,TOP)).
        g_existential = _brim_graph(
            {'X': 0, 'Y': 0}, [('X', 'Y', 0), ('Y', 'X', -1), ('Y', 'Y', 0)]
        )
        f = solve_sepm(g_existential)
        self.assertEqual(f[_vid_by_label(g_existential, 'X')], 0)
        self.assertEqual(f[_vid_by_label(g_existential, 'Y')], 0)

        g_universal = _brim_graph(
            {'X': 0, 'Y': 1}, [('X', 'Y', 0), ('Y', 'X', -1), ('Y', 'Y', 0)]
        )
        f = solve_sepm(g_universal)
        self.assertIs(f[_vid_by_label(g_universal, 'X')], TOP)
        self.assertIs(f[_vid_by_label(g_universal, 'Y')], TOP)

    def test_existential_prefers_cheaper_branch_with_transient_top(self):
        # R (existential, owner=0) has two costly options: R->S (weight
        # -2) and R->T (weight -5). S and T (owner=1, but each has only
        # one out-edge so their own owner doesn't matter) return to R
        # with weight +10 and +1 respectively.
        # Hand-derived fixed point (see Phase 1 report for the full
        # round-by-round trace, including a transient Prog value of 6
        # exceeding M_G=5 -> TOP on the R->T branch that R correctly
        # avoids by preferring the R->S branch): f(R)=2, f(S)=0, f(T)=1.
        g = _brim_graph(
            {'R': 0, 'S': 1, 'T': 1},
            [('R', 'S', -2), ('R', 'T', -5), ('S', 'R', 10), ('T', 'R', 1)],
        )
        f = solve_sepm(g)
        self.assertEqual(f[_vid_by_label(g, 'R')], 2)
        self.assertEqual(f[_vid_by_label(g, 'S')], 0)
        self.assertEqual(f[_vid_by_label(g, 'T')], 1)

    def test_empty_graph(self):
        g = Graph(directed=True)
        self.assertEqual(solve_sepm(g), {})


# ---------------------------------------------------------------------------
                                                                      
# case below uses vertices with DELIBERATELY colliding/degenerate labels
# and checks that solve_sepm/partition still treat them as fully distinct.
# ---------------------------------------------------------------------------

class TestVertexIdentityCollisions(unittest.TestCase):

    def test_two_vertices_identical_label_different_values(self):
        # Both vertices are labelled 'same_2' (the exact kind of collision
        # found in CYCLE-ANTI(3)'s punishment game), but are two
        # unconnected self-loops with DIFFERENT weights, so they must
        # resolve to different values -- impossible to represent at all
        # under a label-keyed result (one dict slot, two answers).
        g = Graph(directed=True)
        g.add_vertex(label='same_2', owner=0)
        g.add_vertex(label='same_2', owner=0)
        g.add_edge(source=0, target=0, weight=7)
        g.add_edge(source=1, target=1, weight=-3)
        _ensure_vertex_ids(g)
        vid0, vid1 = g.vs[0]['vid'], g.vs[1]['vid']
        self.assertNotEqual(vid0, vid1)

        f = solve_sepm(g)
        self.assertEqual(len(f), 2, "both vertices must appear as distinct entries")
        self.assertEqual(f[vid0], 0)   # positive self-loop -> energy value 0
        self.assertIs(f[vid1], TOP)    # negative self-loop -> unbounded credit

    def test_several_vertices_empty_identical_labels(self):
        # Four vertices, all labelled '' (the degenerate/empty label
        # case explicitly requested), forming a 4-cycle with distinct
        # per-edge weights -- must all resolve to a single SHARED value
        # (average of the cycle) as four SEPARATE entries, not collapse
        # into one.
        g = Graph(directed=True)
        for _ in range(4):
            g.add_vertex(label='', owner=0)
        g.add_edge(source=0, target=1, weight=0)
        g.add_edge(source=1, target=2, weight=4)
        g.add_edge(source=2, target=3, weight=0)
        g.add_edge(source=3, target=0, weight=0)
        _ensure_vertex_ids(g)

        self.assertEqual(len(set(g.vs['vid'])), 4)
        f = solve_sepm(g)
        self.assertEqual(len(f), 4)
        # M_G = sum of max(0, -w) per vertex = 0 (all weights >= 0 here)
        self.assertTrue(all(val == 0 for val in f.values()))

        V_lt, V_eq, V_gt = partition_by_threshold_fraction(g, Fraction(1))
        # mean-payoff value of this cycle is 4/4 = 1 exactly
        self.assertEqual(V_eq, _all_vids(g))
        self.assertEqual(V_lt, set())
        self.assertEqual(V_gt, set())

    def test_same_label_different_owners_and_successors(self):
        # Two vertices both labelled 'X', same weight range, but one is
        # existential routing to a good outcome and the other is
        # universal forced into a bad one -- must not merge.
        g = Graph(directed=True)
        g.add_vertex(label='X', owner=0)  # index 0: existential
        g.add_vertex(label='X', owner=1)  # index 1: universal
        g.add_vertex(label='good', owner=0)
        g.add_vertex(label='bad', owner=0)
        g.add_edge(source=0, target=0, weight=-1)
        g.add_edge(source=0, target=2, weight=0)   # existential X can escape to 'good'
        g.add_edge(source=1, target=1, weight=-1)
        g.add_edge(source=1, target=3, weight=0)   # universal X must survive the worst of both
        g.add_edge(source=2, target=2, weight=6)   # 'good' self-loop
        g.add_edge(source=3, target=3, weight=-6)  # 'bad' self-loop
        _ensure_vertex_ids(g)
        vid_existential_x = g.vs[0]['vid']
        vid_universal_x = g.vs[1]['vid']

        f = solve_sepm(g)
        # existential X: min(Prog(f(X_exist),-1), Prog(f(good),0)) --
        # 'good' has a positive self-loop (energy value 0), so the free
        # escape to 'good' is always at least as cheap as looping at -1;
        # fixed point f(X_exist)=0.
        self.assertEqual(f[vid_existential_x], 0)
        # universal X: max(Prog(f(X_univ),-1), Prog(f(bad),0)) -- 'bad'
        # has a negative self-loop (energy value TOP), and universal is
        # forced to cover the worse option, so f(X_univ)=TOP.
        self.assertIs(f[vid_universal_x], TOP)

    def test_no_vertex_lost_or_merged_under_heavy_collision(self):
        # 6 vertices sharing only 2 distinct labels (3-way collision on
        # each), all distinct self-loops -- every one of the 6 must
        # appear in the result with its own correct value.
        g = Graph(directed=True)
        weights = [0, 1, 2, -1, -2, 3]
        for i, w in enumerate(weights):
            g.add_vertex(label=('A' if i % 2 == 0 else 'B'), owner=0)
            g.add_edge(source=i, target=i, weight=w)
        _ensure_vertex_ids(g)

        self.assertEqual(len(set(g.vs['vid'])), 6)
        f = solve_sepm(g)
        self.assertEqual(len(f), 6)
        for v in g.vs:
            w = weights[v.index]
            if w >= 0:
                self.assertEqual(f[v['vid']], 0)
            else:
                self.assertIs(f[v['vid']], TOP)


# ---------------------------------------------------------------------------
# reweight_threshold / mirror_game: plumbing sanity
# ---------------------------------------------------------------------------

class TestReweightAndMirror(unittest.TestCase):

    def test_reweight_is_exact_integer_arithmetic(self):
        g = _brim_graph({'A': 0}, [('A', 'A', 5)])
        # threshold p/q = 3/2 -> w' = 2*5 - 3 = 7
        g2 = reweight_threshold(g, p=3, q=2)
        self.assertEqual(g2.es[0]['weight'], 7)
        self.assertIsInstance(g2.es[0]['weight'], int)

    def test_reweight_preserves_vid(self):
        g = _brim_graph({'A': 0, 'B': 1}, [('A', 'B', 1), ('B', 'A', 1)])
        vids_before = list(g.vs['vid'])
        g2 = reweight_threshold(g, p=1, q=1)
        self.assertEqual(list(g2.vs['vid']), vids_before)

    def test_reweight_rejects_nonpositive_q(self):
        g = _brim_graph({'A': 0}, [('A', 'A', 5)])
        with self.assertRaises(ValueError):
            reweight_threshold(g, p=1, q=0)

    def test_mirror_negates_weights_and_swaps_owners(self):
        g = _brim_graph({'A': 0, 'B': 1}, [('A', 'B', 3), ('B', 'A', -2)])
        mirrored = mirror_game(g)
        self.assertEqual(mirrored.vs['owner'], [1, 0])
        self.assertEqual(sorted(mirrored.es['weight']), [-3, 2])

    def test_mirror_preserves_vid(self):
        g = _brim_graph({'A': 0, 'B': 1}, [('A', 'B', 1), ('B', 'A', 1)])
        vids_before = list(g.vs['vid'])
        mirrored = mirror_game(g)
        self.assertEqual(list(mirrored.vs['vid']), vids_before)


# ---------------------------------------------------------------------------
# Mean-payoff values 0, 1, -1, 1/2, 2/3 via forced (single-out-edge) cycles,
# and the below/exactly-equal/above three-way partition around each.
# ---------------------------------------------------------------------------

class TestThresholdPartitionKnownValues(unittest.TestCase):
    """Each fixture below is a forced cycle (every vertex has exactly one
    out-edge), so its mean-payoff value is simply the average edge weight
    around the cycle, independent of owner assignment -- isolating
    correctness of reweight+SEPM+partition from any strategic
    min/max question (that is covered separately above)."""

    def _assert_value(self, g, value: Fraction, owner_variants=((0, 0), (1, 1), (0, 1))):
        for owners in owner_variants:
            with self.subTest(owners=owners):
                for v, o in zip(g.vs, owners):
                    v['owner'] = o
                below = value - Fraction(1, 10)
                above = value + Fraction(1, 10)
                all_vids = _all_vids(g)

                V_lt, V_eq, V_gt = partition_by_threshold_fraction(g, below)
                self.assertEqual(V_gt, all_vids, f"below={below}")
                self.assertEqual(V_lt, set())
                self.assertEqual(V_eq, set())

                V_lt, V_eq, V_gt = partition_by_threshold_fraction(g, value)
                self.assertEqual(V_eq, all_vids, f"exact={value}")
                self.assertEqual(V_lt, set())
                self.assertEqual(V_gt, set())

                V_lt, V_eq, V_gt = partition_by_threshold_fraction(g, above)
                self.assertEqual(V_lt, all_vids, f"above={above}")
                self.assertEqual(V_eq, set())
                self.assertEqual(V_gt, set())

    def test_value_zero(self):
        g = _brim_graph({'A': 0}, [('A', 'A', 0)])
        self._assert_value(g, Fraction(0), owner_variants=((0,), (1,)))

    def test_value_one(self):
        g = _brim_graph({'A': 0}, [('A', 'A', 1)])
        self._assert_value(g, Fraction(1), owner_variants=((0,), (1,)))

    def test_value_minus_one(self):
        g = _brim_graph({'A': 0}, [('A', 'A', -1)])
        self._assert_value(g, Fraction(-1), owner_variants=((0,), (1,)))

    def test_value_one_half(self):
        # 2-cycle, weights 0 and 1 -> average 1/2. Single out-edge per
        # vertex, so owner is irrelevant; still varied for robustness.
        g = _brim_graph({'U': 0, 'V': 0}, [('U', 'V', 0), ('V', 'U', 1)])
        self._assert_value(g, Fraction(1, 2))

    def test_value_two_thirds(self):
        # 3-cycle, weights 1,1,0 -> sum 2 over 3 edges -> average 2/3.
        g = _brim_graph(
            {'U': 0, 'V': 0, 'W': 0},
            [('U', 'V', 1), ('V', 'W', 1), ('W', 'U', 0)],
        )
        self._assert_value(g, Fraction(2, 3), owner_variants=((0, 0, 0), (1, 1, 1), (0, 1, 0)))


# ---------------------------------------------------------------------------
# Differential test against the existing exact solver (EVE convention),
# on a tiny branching game where solve_mp_game_exact terminates quickly.
# ---------------------------------------------------------------------------

class TestDifferentialAgainstOldSolver(unittest.TestCase):
    """A: MAX (EVE player=1), B: MIN (EVE player=0). A can either take a
    costly self-loop (weight -1) or route through B (net weight 2 over
    the A->B, B->A pair). MAX will prefer the profitable route."""

    def setUp(self):
        self.g_eve = _eve_graph(
            {'A': 1, 'B': 0},
            [('A', 'B', 2), ('A', 'A', -1), ('B', 'A', 0)],
        )

    def test_old_solver_reference_value(self):
        # Independent sanity check of the fixture itself before using it
        # as an oracle: A should be able to guarantee a positive mean
        # payoff by always routing through B. (solve_mp_game_exact is
                                                                       
        # fixture has no label collision, so that's safe here.)
        values = solve_mp_game_exact(self.g_eve)
        self.assertGreater(values['A'], 0)
        self.assertGreater(values['B'], 0)

    def test_threshold_partition_agrees_with_old_solver_across_thresholds(self):
        old_values = solve_mp_game_exact(self.g_eve)
        g_brim = eve_to_brim_owner(self.g_eve)
        labels = vertex_labels(g_brim)
        vid_by_label = {lbl: vid for vid, lbl in labels.items()}

        for label, exact_value in old_values.items():
            vid = vid_by_label[label]
            exact = Fraction(exact_value).limit_denominator(1000)
            for nu in (exact - Fraction(1, 4), exact, exact + Fraction(1, 4)):
                with self.subTest(label=label, nu=nu):
                    V_lt, V_eq, V_gt = partition_by_threshold_fraction(g_brim, nu)
                    if nu < exact:
                        self.assertIn(vid, V_gt)
                    elif nu == exact:
                        self.assertIn(vid, V_eq)
                    else:
                        self.assertIn(vid, V_lt)

    def test_ge_and_le_are_consistent_complements(self):
        g_brim = eve_to_brim_owner(self.g_eve)
        for nu in (Fraction(-2), Fraction(0), Fraction(1, 2), Fraction(1), Fraction(3)):
            ge = decide_ge_threshold(g_brim, nu.numerator, nu.denominator)
            le = decide_le_threshold(g_brim, nu.numerator, nu.denominator)
            for vid in ge:
                # exactly one of: strictly below, equal, strictly above
                below = not ge[vid]
                equal = ge[vid] and le[vid]
                above = not le[vid]
                self.assertEqual(sum([below, equal, above]), 1)


# ---------------------------------------------------------------------------
# eve_to_brim_owner: the adapter's flip is exercised on a case where
# getting it backwards would silently change the answer.
# ---------------------------------------------------------------------------

class TestEveAdapterOrientation(unittest.TestCase):

    def test_adapter_flips_player_to_owner(self):
        g_eve = _eve_graph({'A': 1, 'B': 0}, [('A', 'B', 1), ('B', 'A', 1)])
        g_brim = eve_to_brim_owner(g_eve)
        # EVE player=1 (MAX deviator) -> Brim owner=0 (existential).
        # EVE player=0 (MIN coalition) -> Brim owner=1 (universal).
        owner_by_label = {v['label']: v['owner'] for v in g_brim.vs}
        self.assertEqual(owner_by_label['A'], 0)
        self.assertEqual(owner_by_label['B'], 1)

    def test_wrong_orientation_would_give_a_different_answer(self):
        # Reuse the X/Y owner-sensitive fixture from TestSEPMHandDerived,
        # but built as an EVE-labelled graph and adapted, to demonstrate
        # the adapter's specific flip direction matters end-to-end (not
        # just at the raw solve_sepm level already covered above).
        # EVE player=1 (MAX) on Y should adapt to Brim owner=0
        # (existential) -> finite values, per the hand-derived trace.
        g_eve_max_owns_y = _eve_graph(
            {'X': 0, 'Y': 1}, [('X', 'Y', 0), ('Y', 'X', -1), ('Y', 'Y', 0)]
        )
        g_brim = eve_to_brim_owner(g_eve_max_owns_y)
        f = solve_sepm(g_brim)
        self.assertEqual(f[_vid_by_label(g_brim, 'X')], 0)
        self.assertEqual(f[_vid_by_label(g_brim, 'Y')], 0)

        # EVE player=0 (MIN) on Y should adapt to Brim owner=1
        # (universal) -> TOP, per the hand-derived trace.
        g_eve_min_owns_y = _eve_graph(
            {'X': 0, 'Y': 0}, [('X', 'Y', 0), ('Y', 'X', -1), ('Y', 'Y', 0)]
        )
        g_brim2 = eve_to_brim_owner(g_eve_min_owns_y)
        f = solve_sepm(g_brim2)
        self.assertIs(f[_vid_by_label(g_brim2, 'X')], TOP)
        self.assertIs(f[_vid_by_label(g_brim2, 'Y')], TOP)


if __name__ == '__main__':
    unittest.main()
