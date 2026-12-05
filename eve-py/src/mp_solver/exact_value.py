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
    # [low, high] (invariant maintained by the caller). a1 can legitimately
    # be missing when no such fraction lies in [low, midpoint] (e.g.
    # [8/3, 3] with n = 2: only 3 qualifies), and symmetrically a2; then
    # every possible value is on the other side, so the one threshold that
    # exists is used for both (a1 == a2: V_lt / V_eq / V_gt is still an
    # exact three-way split and nothing can lie strictly between). Only
    # both missing means the invariant was violated -- surface it loudly
    # rather than silently falling back to an approximate value.
    if a1 is None:
        a1 = a2
    elif a2 is None:
        a2 = a1
    if a1 is None or a2 is None:
        raise AssertionError(
            f"_solve_recursive: could not find a1/a2 in [{low}, {high}] with "
            f"denominator <= {n} -- invariant violated (n={n} vertices, "
            f"vid:label pairs {sorted((v['vid'], str(_vertex_label(v))) for v in g.vs)})"
        )

    V_lt, V_eq1, V_rest1 = partition_by_threshold_fraction(g, a1)
    if a2 == a1:
        V_lt2, V_eq2, V_gt = V_lt, set(), V_rest1
    else:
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


def solve_mean_payoff_exact_scc(g: Graph) -> Dict:
    """Same contract and result as solve_mean_payoff_exact ({vid: Fraction},
    Brim owner convention), computed one strongly connected component at a
    time, sinks of the component DAG first.

    Soundness: mean payoff ignores any finite prefix, and a play that
    leaves a component C never comes back to it. So the value of v in C
    equals its value in the game restricted to C in which every edge
    leaving C is redirected to a fresh sink whose self-loop carries the
    (already computed, exact) value of the edge's target -- the weight on
    the exit edge itself is transient and irrelevant. Exit values are
    rationals; all weights of that subgame are multiplied by the lcm D of
    their denominators (values scale by D), solved with
    solve_mean_payoff_exact, and divided by D again.

    A single vertex without a self-loop is never revisited, so its value
    is directly the best exit value for its owner (owner 0, Brim's MAX
    role: max; owner 1: min).

    Why: Algorithm 2's denominator bound and SEPM's M_G grow with the
    size of the graph being solved; EVE's punishment games are often
    mostly acyclic (e.g. Praline's power control / medium access), so
    solving each small component separately avoids most of that cost.
    """
    _ensure_vertex_ids(g)
    results: Dict = {}
    n = len(g.vs)
    if n == 0:
        return results

    membership = g.connected_components(mode="strong").membership
    k = max(membership) + 1
    comps = [[] for _ in range(k)]
    for idx, c in enumerate(membership):
        comps[c].append(idx)

    out = [[] for _ in range(n)]
    for (src, tgt), w in zip(g.get_edgelist(), g.es['weight']):
        out[src].append((tgt, w))

    # Kahn's algorithm on the component DAG, then process in reverse
    # topological order (a component only after every component it exits to).
    succ_comps = [set() for _ in range(k)]
    indeg = [0] * k
    for idx in range(n):
        for tgt, _ in out[idx]:
            a, b = membership[idx], membership[tgt]
            if a != b and b not in succ_comps[a]:
                succ_comps[a].add(b)
                indeg[b] += 1
    order = [c for c in range(k) if indeg[c] == 0]
    for c in order:
        for d in succ_comps[c]:
            indeg[d] -= 1
            if indeg[d] == 0:
                order.append(d)
    if len(order) != k:
        raise AssertionError("solve_mean_payoff_exact_scc: component graph is not a DAG")

    vids = g.vs['vid']
    owners = g.vs['owner']
    value = [None] * n  # Fraction per vertex index, filled component by component

    for c in reversed(order):
        members = comps[c]
        if len(members) == 1 and all(t != members[0] for t, _ in out[members[0]]):
            v = members[0]
            vals = [value[t] for t, _ in out[v]]
            if not vals:
                raise ValueError("solve_mean_payoff_exact_scc: vertex without outgoing edges")
            value[v] = max(vals) if owners[v] == 0 else min(vals)
            continue

        local = {idx: i for i, idx in enumerate(members)}
        exit_vals = sorted({value[t] for idx in members for t, _ in out[idx] if t not in local})
        D = 1
        for x in exit_vals:
            D = D * x.denominator // math.gcd(D, x.denominator)
        sink_of = {x: len(members) + j for j, x in enumerate(exit_vals)}

        sub = Graph(directed=True)
        sub.add_vertices(len(members) + len(exit_vals))
        sub.vs['owner'] = [owners[idx] for idx in members] + [0] * len(exit_vals)
        sub.vs['label'] = [f"m{i}" for i in range(len(members))] + [f"sink{j}" for j in range(len(exit_vals))]
        sub.vs['vid'] = list(range(len(members) + len(exit_vals)))
        edges, weights = [], []
        for idx in members:
            for tgt, w in out[idx]:
                if tgt in local:
                    edges.append((local[idx], local[tgt]))
                    weights.append(w * D)
                else:
                    edges.append((local[idx], sink_of[value[tgt]]))
                    weights.append(0)
        for x, s in sink_of.items():
            edges.append((s, s))
            weights.append(int(x * D))
        sub.add_edges(edges)
        sub.es['weight'] = weights
        sub_vals = solve_mean_payoff_exact(sub)
        for idx in members:
            value[idx] = sub_vals[local[idx]] / D

    for idx in range(n):
        results[vids[idx]] = value[idx]
    return results
