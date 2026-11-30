"""Phase 2 of the Brim et al. mean-payoff solver replacement: Algorithm 2,
exact per-vertex mean-payoff values via recursive rational bisection built
directly on top of the Phase 1 primitives in mp_solver.energy_games
(reused here, not duplicated: reweight_threshold, mirror_game, SEPM all
stay exactly as tested in Phase 1 -- this module only adds the a1/a2
selection and recursive subgame decomposition on top).

Not wired into mean_payoff.py. mp_solver.value_iteration.solve_mp_game_exact
remains EVE's production punishment solver.

Algorithm 2, as implemented here:

Every vertex's true mean-payoff value is a rational p/q with 1 <= q <=
|V| (the subgame's own vertex count -- the optimal cycle witnessing it
never needs to leave the subgame it's confined to, by the same
game-theoretic decomposition Brim et al. rely on: once a1/a2 split a
subgame into "strictly below a1" / "strictly above a2" pieces, each
piece's true values coincide with its values as an isolated subgame on
its own induced subgraph). Given a range [low, high] known to contain
every value in the current subgame, and N = the subgame's vertex count:

  1. Pick a1 = the largest fraction with denominator <= N in [low, high]
     that is <= the midpoint (low+high)/2, and a2 = the smallest such
     fraction that is >= the midpoint. a1 and a2 are then Farey
     neighbours of order N (a classical fact about best rational
     approximations with bounded denominator): no fraction with
     denominator <= N lies strictly between them. Since every true value
     in this subgame has denominator <= N, this means every vertex here
     is classified by (a1, a2) into exactly one of four buckets -- there
     is no possible "leftover middle" case.
  2. partition_by_threshold_fraction(g, a1) and (g, a2) (Phase 1) give:
     value < a1  -> recurse on the induced subgraph over these vertices,
                    with range [low, a1];
     value == a1 -> done, exact value a1;
     value == a2 -> done, exact value a2;
     value > a2  -> recurse on the induced subgraph, with range [a2, high].
"""
import math
from fractions import Fraction
from typing import Dict, Optional

from igraph import Graph

from mp_solver.energy_games import _ensure_vertex_ids, _vertex_label, partition_by_threshold_fraction


def _best_at_most(target: Fraction, denom_bound: int, floor_bound: Optional[Fraction]) -> Optional[Fraction]:
    """Largest fraction q/l <= target with 1 <= l <= denom_bound and
    (if floor_bound given) q/l >= floor_bound. None if no such fraction."""
    best = None
    for l in range(1, denom_bound + 1):
        q = math.floor(target * l)
        candidate = Fraction(q, l)
        if candidate > target:
            continue  # exact-arithmetic safety net; floor() should already guarantee this
        if floor_bound is not None and candidate < floor_bound:
            continue
        if best is None or candidate > best:
            best = candidate
    return best


def _best_at_least(target: Fraction, denom_bound: int, ceil_bound: Optional[Fraction]) -> Optional[Fraction]:
    """Smallest fraction q/l >= target with 1 <= l <= denom_bound and
    (if ceil_bound given) q/l <= ceil_bound. None if no such fraction."""
    best = None
    for l in range(1, denom_bound + 1):
        q = math.ceil(target * l)
        candidate = Fraction(q, l)
        if candidate < target:
            continue
        if ceil_bound is not None and candidate > ceil_bound:
            continue
        if best is None or candidate < best:
            best = candidate
    return best


def _induced_subgraph(g: Graph, vids) -> Graph:
    """Vertex-induced subgraph on the given STABLE vertex ids (energy_games's
    'vid' attribute -- NOT labels: distinct vertices may legitimately
    carry identical proposition labels, so filtering by label would
    silently keep the wrong vertex count or merge distinct vertices'
    fates). igraph's subgraph() preserves vertex/edge attributes,
    including 'vid', automatically (verified empirically before relying
    on it here) -- so the returned subgraph's vertices carry the SAME
    'vid' values as their corresponding parent vertices, even though
    subgraph() renumbers the transient .index. This is exactly what
    keeps a vid meaningful across the whole recursion, all the way back
    to solve_mean_payoff_exact's top-level graph."""
    vid_set = set(vids)
    keep_indices = [v.index for v in g.vs if v['vid'] in vid_set]
    return g.subgraph(keep_indices)


def _solve_recursive(g: Graph, low: Fraction, high: Fraction, results: Dict) -> None:
    _ensure_vertex_ids(g)
    n = len(g.vs)
    if n == 0:
        return

    if low == high:
        for v in g.vs:
            results[v['vid']] = low
        return

    target = (low + high) / 2
    a1 = _best_at_most(target, n, floor_bound=low)
    a2 = _best_at_least(target, n, ceil_bound=high)

    # Every true value in this subgame has denominator <= n and lies in
    # [low, high] (invariant maintained by the caller); a1/a2 both search
    # exactly that space, so both must be found. A None here means the
    # invariant was violated somewhere -- surface it loudly rather than
    # silently falling back to an approximate value, which would defeat
    # the purpose of an exact solver.
    if a1 is None or a2 is None:
        raise AssertionError(
            f"_solve_recursive: could not find a1/a2 in [{low}, {high}] with "
            f"denominator <= {n} -- invariant violated (n={n} vertices, "
            f"vid:label pairs {sorted((v['vid'], str(_vertex_label(v))) for v in g.vs)})"
        )

    V_lt, V_eq1, V_rest1 = partition_by_threshold_fraction(g, a1)
    V_lt2, V_eq2, V_gt = partition_by_threshold_fraction(g, a2)

    # Sanity check on the Farey-neighbour guarantee: nothing should be
    # strictly between a1 and a2 (i.e. > a1 and < a2 simultaneously).
    strictly_between = V_rest1 & V_lt2
    if strictly_between:
        raise AssertionError(
            f"_solve_recursive: vids {strictly_between} classified strictly between "
            f"a1={a1} and a2={a2} (denominator bound {n}) -- Farey-neighbour "
            f"invariant violated, this should be impossible"
        )

    for vid in V_eq1:
        results[vid] = a1
    for vid in V_eq2:
        results[vid] = a2

    if V_lt:
        _solve_recursive(_induced_subgraph(g, V_lt), low, a1, results)
    if V_gt:
        _solve_recursive(_induced_subgraph(g, V_gt), a2, high, results)


def solve_mean_payoff_exact(g: Graph) -> Dict:
    """Brim et al. Algorithm 2: exact mean-payoff value for every vertex
    of g (Brim owner convention -- see energy_games.py's module
    docstring; use energy_games.eve_to_brim_owner first for an
    EVE-convention punishment game). Returns {vid: Fraction}, keyed by
    the STABLE vertex id assigned here if g doesn't already have one
    (energy_games._ensure_vertex_ids) -- exact, no floats anywhere in
    the computation, and guaranteed collision-free even when several
    vertices share an identical proposition label (use
    energy_games.vertex_labels(g) separately to map vids back to labels
    for presentation; do not expect a label-keyed result, since two
    vids sharing a label could not both be represented by one).
    """
    _ensure_vertex_ids(g)
    results: Dict = {}
    if len(g.vs) == 0:
        return results

    weights = list(g.es['weight'])
    W = max((abs(w) for w in weights), default=0)
    low = Fraction(-W)
    high = Fraction(W)

    _solve_recursive(g, low, high, results)
    return results
