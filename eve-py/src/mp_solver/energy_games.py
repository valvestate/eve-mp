"""Phase 1 of the Brim et al. mean-payoff solver replacement.

Brim, Chaloupka, Doyen, Gentilini, Raskin, "Faster Algorithms for
Mean-Payoff Games" (FMSD 2011). This module implements, from scratch and
independently of the existing (unsound) mp_solver.value_iteration energy
code:

  1. Algorithm 1 -- Small Energy Progress Measures (SEPM).
  2. Exact integer reweighting of a mean-payoff threshold p/q into an
     energy game.
  3. The three-way partition V_<v / V_=v / V_>v via the dual ("mirror")
     game, distinguishing "value >= p/q" from "value <= p/q".

This is Phase 1 only: it does NOT implement Algorithm 2 (the bisection
that computes an *exact value* for every vertex -- see
mp_solver.value_iteration.solve_mp_game_exact, which remains EVE's
production punishment-value solver, untouched). Nothing in this module is
wired into mean_payoff.py yet.

Ownership convention (read this before touching anything below): Brim et
al.'s own numbering is used throughout this module's core (the 'owner'
vertex attribute), NOT EVE's 'player' attribute:

    owner == 0  ->  Brim's Player 0: MAX / existential role.
                    Wants the LEAST credit; picks the cheapest option:
                    lift = min(Prog(f, e) over out-edges).
    owner == 1  ->  Brim's Player 1: universal role (the adversary of
                    Player 0's credit-minimisation).
                    Forces the WORST case; picks the priciest option:
                    lift = max(Prog(f, e) over out-edges).

EVE's mean_payoff.create_player_game uses the OPPOSITE numeric sense for
its own 'player' attribute (player==0 = MIN coalition, player==1 = MAX
deviator -- see mean_payoff.py's own module docstring/comments). Mapping
EVE's MAX-payoff deviator (player==1) onto "wants low credit" makes it
Brim's Player 0 (existential); EVE's MIN-payoff coalition (player==0) is
therefore Brim's Player 1 (universal). eve_to_brim_owner() below performs
exactly this flip (owner = 1 - player) and is the ONLY place that
translation happens -- the SEPM core never looks at 'player' at all, so it
cannot silently inherit an orientation mistake from the adapter.
"""
import math
from collections import deque
from fractions import Fraction
from typing import Dict, Set, Tuple, Union

from igraph import Graph


class _Top:
    """Sentinel for the SEPM domain's TOP (= 'needs unbounded credit').
    Deliberately not a number (no __sub__/__add__ etc: arithmetic on TOP
    is a bug and must raise, not silently propagate) -- only ordering and
    equality are defined, since those are all _prog/_lift ever need."""

    def __repr__(self):
        return 'TOP'

    def __eq__(self, other):
        return isinstance(other, _Top)

    def __hash__(self):
        return hash('mp_solver.energy_games.TOP')

    def __lt__(self, other):
        return False  # TOP is never below anything, including itself

    def __le__(self, other):
        return isinstance(other, _Top)

    def __gt__(self, other):
        return not isinstance(other, _Top)  # TOP is above every finite value

    def __ge__(self, other):
        return True


TOP = _Top()


def _vertex_label(v):
    """Presentation-only: the semantic proposition-label attached to a
    vertex. NEVER use this as a dict/set key -- distinct vertices can
    legitimately carry identical labels (see _ensure_vertex_ids)."""
    return v['label'][~0] if isinstance(v['label'], list) else v['label']


def _ensure_vertex_ids(g: Graph) -> None:
    """Assign a stable, unique per-vertex identity (attribute 'vid') if
    g does not already have one. Idempotent and mutates g in place:
    once 'vid' is set on a vertex it must never be reassigned, because
    igraph's .copy() and .subgraph() both preserve vertex attributes
    (verified empirically) while .subgraph() RENUMBERS the transient
    .index -- so 'vid', assigned once at the very top of a computation
    (here, on first touch) and left untouched thereafter, is exactly the
    identity that survives reweighting/mirroring/induced-subgraphing
    across an entire Algorithm 2 recursion. Every public entry point in
    this module calls this defensively, so callers never need to
    remember to.

    Root cause this replaces: every dict/set key in this module's
    computations used to be derived from a vertex's semantic label
    (_vertex_label), which collapses to the LAST element of a
    (typically multi-proposition) label list. Distinct vertices sharing
    that last element -- confirmed to occur in real EVE punishment
    games, e.g. CYCLE-ANTI(3)'s has 40 vertices but only 35 distinct
    _vertex_label values -- silently collided onto the same dict slot,
    corrupting SEPM's fixed-point computation. vid is the underlying
    igraph vertex index at first assignment, which is unique by
    construction and carries no semantic meaning to collide on."""
    if 'vid' not in g.vs.attributes():
        g.vs['vid'] = list(range(len(g.vs)))


def vertex_labels(g: Graph) -> Dict:
    """{vid: label} for every vertex in g -- a presentation/output
    mapping only. Never used internally as a computation key; provided
    so a caller can translate a {vid: value} result back to semantic
    labels for display, understanding that two vids may map to the same
    label (that's fine for presentation, just not for keying)."""
    _ensure_vertex_ids(g)
    return {v['vid']: _vertex_label(v) for v in g.vs}


def compute_bound(g: Graph) -> int:
    """M_G = sum over v in V of max({0} union {-w(v,u) : (v,u) in E}).

    This is Brim et al.'s own bound (not a generic n*W estimate): if a
    vertex's true minimal energy ever needs more than M_G credit, it needs
    unbounded credit. Domain for SEPM values is {0, ..., M_G} union {TOP}.
    Requires every vertex to have >=1 out-edge (a total/complete arena, as
    every EVE punishment game already is by construction)."""
    total = 0
    for v in g.vs:
        out_edges = g.es[g.incident(v.index, mode="out")]
        if not out_edges:
            raise ValueError(
                f"compute_bound: vertex {_vertex_label(v)!r} has no outgoing edges -- "
                f"SEPM requires a total arena (every vertex has >=1 out-edge)"
            )
        worst = max(-e['weight'] for e in out_edges)
        total += max(0, worst)
    return total


def _prog(f_target: Union[int, _Top], weight: int, M_G: int) -> Union[int, _Top]:
    """Prog(f, e) = clamp(f(target) - weight, 0, M_G), or TOP if either
    f(target) is already TOP or the (unclamped) result would exceed M_G."""
    if f_target is TOP:
        return TOP
    result = f_target - weight
    if result < 0:
        return 0
    if result > M_G:
        return TOP
    return result


def _lift_value(owner: int, progs):
    # owner==0 (Brim Player 0, existential/MAX): picks the cheapest option.
    # owner==1 (Brim Player 1, universal): forced to cover the priciest.
    return min(progs) if owner == 0 else max(progs)


def solve_sepm(g: Graph) -> Dict:
    """Brim et al. Algorithm 1: Small Energy Progress Measures, worklist
    version (same contract and same result as _solve_sepm_sweep).

    g's vertices must carry an integer 'owner' attribute (0 or 1, Brim's
    own convention -- see the module docstring) and its edges an integer
    'weight' attribute. Returns {vid: value} keyed by the STABLE vertex
    id (see _ensure_vertex_ids -- assigned here if g doesn't already
    have one), value in {0, ..., M_G} or the TOP sentinel.

    f starts at the bottom element 0 everywhere and a vertex is lifted
    only when it is on the worklist; whenever f(v) changes, v's
    predecessors (the only vertices whose lift reads f(v)) are queued
    again. Lift is monotone, so this chaotic iteration from bottom reaches
    the same least fixed point as the full synchronous sweeps of
    _solve_sepm_sweep (Brim et al. present Algorithm 1 this way), but each
    lift costs O(out-degree) and is only redone when an input changed.
    Internally TOP is the integer M_G + 1 (never a reachable finite
    value), mapped back to the TOP sentinel on return.
    """
    n = len(g.vs)
    if n == 0:
        return {}

    _ensure_vertex_ids(g)
    M_G = compute_bound(g)
    INF = M_G + 1
    vids = list(g.vs['vid'])
    owners = list(g.vs['owner'])
    succ = [[] for _ in range(n)]
    pred = [[] for _ in range(n)]
    for (src, tgt), w in zip(g.get_edgelist(), g.es['weight']):
        succ[src].append((tgt, w))
        pred[tgt].append(src)

    f = [0] * n
    queue = deque(range(n))
    queued = [True] * n
    while queue:
        v = queue.popleft()
        queued[v] = False
        is_min = owners[v] == 0
        new_val = INF if is_min else 0
        for tgt, w in succ[v]:
            ft = f[tgt]
            if ft == INF:
                p = INF
            else:
                p = ft - w
                if p < 0:
                    p = 0
                elif p > M_G:
                    p = INF
            if is_min:
                if p < new_val:
                    new_val = p
            elif p > new_val:
                new_val = p
        if new_val != f[v]:
            f[v] = new_val
            for u in pred[v]:
                if not queued[u]:
                    queued[u] = True
                    queue.append(u)

    return {vids[i]: (TOP if f[i] == INF else f[i]) for i in range(n)}


def _solve_sepm_sweep(g: Graph) -> Dict:
    """REFERENCE ONLY (differential tests): the original full-sweep SEPM,
    kept verbatim apart from its name. Production code uses solve_sepm.

    Brim et al. Algorithm 1: Small Energy Progress Measures.

    g's vertices must carry an integer 'owner' attribute (0 or 1, Brim's
    own convention -- see the module docstring) and its edges an integer
    'weight' attribute. Returns {vid: value} keyed by the STABLE vertex
    id (see _ensure_vertex_ids -- assigned here if g doesn't already
    have one), value in {0, ..., M_G} or the TOP sentinel (this module's
    TOP, defined above). Use vertex_labels(g) separately to map vids
    back to presentation labels; do not key on labels (distinct vertices
    can share one).

    Implementation note: iterates full synchronous sweeps to a fixed
    point rather than a worklist. f_0 = 0 is the domain's bottom element;
    Prog is monotone non-decreasing in f_target (clamping/TOP-mapping
    preserve monotonicity), so lift is monotone and the sequence of
    sweeps is a pointwise non-decreasing chain in the finite lattice
    {0,...,M_G,TOP}^|V| -- guaranteed to reach its (unique) fixed point.
    A worklist-based version would be faster but is not needed for Phase
    1's correctness goal; see the migration-plan report for where that
    optimisation would slot in later.
    """
    if len(g.vs) == 0:
        return {}

    _ensure_vertex_ids(g)
    M_G = compute_bound(g)
    vids = list(g.vs['vid'])
    owners = list(g.vs['owner'])
    out_edges_by_index = [g.es[g.incident(idx, mode="out")] for idx in range(len(g.vs))]

    f = {vid: 0 for vid in vids}

    changed = True
    while changed:
        changed = False
        for idx in range(len(g.vs)):
            progs = [_prog(f[vids[e.target]], e['weight'], M_G) for e in out_edges_by_index[idx]]
            new_val = _lift_value(owners[idx], progs)
            if new_val != f[vids[idx]]:
                f[vids[idx]] = new_val
                changed = True

    return f


def reweight_threshold(g: Graph, p: int, q: int) -> Graph:
    """w'(e) = q*w(e) - p, exact integer reweighting for the mean-payoff
    threshold p/q (q > 0). Vertex owners are untouched. g's 'vid'
    attribute (assigned if missing) is preserved into the returned copy
    by igraph's .copy(), so the result stays keyed consistently with g."""
    if q <= 0:
        raise ValueError(f"reweight_threshold: q must be > 0, got {q}")
    _ensure_vertex_ids(g)
    g2 = g.copy()
    g2.es['weight'] = [q * w - p for w in g.es['weight']]
    return g2


def mirror_game(g: Graph) -> Graph:
    """The dual game: negate every weight and swap every vertex's owner
    (0<->1). Used to decide "value <= nu" from "value >= -nu" on the
    mirrored graph -- see decide_le_threshold's docstring for the
    derivation. Equivalent to reweighting the negated graph by (-p, q)
    when applied to an already (p,q)-reweighted graph; applying it AFTER
    reweighting (as done here) avoids re-deriving p,q from a Fraction."""
    _ensure_vertex_ids(g)
    g2 = g.copy()
    g2.es['weight'] = [-w for w in g.es['weight']]
    g2.vs['owner'] = [1 - o for o in g.vs['owner']]
    return g2


def decide_ge_threshold(g: Graph, p: int, q: int) -> Dict:
    """{vid: True} iff value(v) >= p/q, for every vertex (Brim owner
    convention), keyed by the stable vertex id (see _ensure_vertex_ids).
    value(v) >= p/q  <=>  Player 0 (existential) wins the energy game on
    the (p,q)-reweighted graph with SOME finite credit, i.e. SEPM's
    value at v is not TOP."""
    reweighted = reweight_threshold(g, p, q)
    f = solve_sepm(reweighted)
    return {vid: (val is not TOP) for vid, val in f.items()}


def decide_le_threshold(g: Graph, p: int, q: int) -> Dict:
    """{vid: True} iff value(v) <= p/q, keyed by stable vertex id.

    Derivation: value_G(v) <= p/q  <=>  -value_G(v) >= -p/q  <=>  in the
    negated-weight game with owners swapped (every min-becomes-max and
    vice versa, since maximising -w is the same strategic problem as
    minimising w), the (now-existential) player representing G's
    original universal player wins with value >= -p/q. Reweighting that
    mirrored game by (-p, q) gives exactly the negation of the (p,q)
    -reweighted ORIGINAL graph -- so this is computed here as: reweight
    by (p,q), then mirror (negate + swap owners), then check SEPM
    finiteness, i.e. decide_ge_threshold's finiteness check reused on
    mirror_game(reweight_threshold(g, p, q))."""
    reweighted = reweight_threshold(g, p, q)
    dual = mirror_game(reweighted)
    f = solve_sepm(dual)
    return {vid: (val is not TOP) for vid, val in f.items()}


def partition_by_threshold(g: Graph, p: int, q: int) -> Tuple[Set, Set, Set]:
    """Brim et al.'s three-way partition: (V_lt, V_eq, V_gt), each a set
    of stable vertex ids (see _ensure_vertex_ids -- NOT labels: distinct
    vertices may legitimately share a label, so labels cannot serve as
    set members here without silently merging them), such that for every
    vertex v exactly one of value(v) < p/q, value(v) == p/q, value(v) >
    p/q holds and v's vid is in the correspondingly-named set. Requires
    exactly the two SEPM calls in decide_ge_threshold and
    decide_le_threshold (the dual-game computation) -- a single "value
    >= nu" query alone cannot distinguish V_eq from V_gt."""
    ge = decide_ge_threshold(g, p, q)
    le = decide_le_threshold(g, p, q)

    V_lt = {vid for vid, ok in ge.items() if not ok}
    V_gt = {vid for vid, ok in le.items() if not ok}
    V_eq = {vid for vid in ge if ge[vid] and le[vid]}

    return V_lt, V_eq, V_gt


def partition_by_threshold_fraction(g: Graph, nu: Fraction) -> Tuple[Set, Set, Set]:
    """Convenience wrapper: nu as a fractions.Fraction instead of raw
    (p, q). No floats anywhere in this path -- Fraction.numerator/
    denominator are exact integers."""
    return partition_by_threshold(g, nu.numerator, nu.denominator)


def decide_ge_threshold_fraction(g: Graph, nu: Fraction) -> Dict:
    return decide_ge_threshold(g, nu.numerator, nu.denominator)


def decide_le_threshold_fraction(g: Graph, nu: Fraction) -> Dict:
    return decide_le_threshold(g, nu.numerator, nu.denominator)


def eve_to_brim_owner(g_eve: Graph) -> Graph:
    """Adapt an EVE-convention punishment game (mean_payoff.create_player_game's
    output: vertex attribute 'player', 0 = MIN coalition, 1 = MAX
    deviator) into a Brim-convention graph (vertex attribute 'owner', 0 =
    existential/Player 0, 1 = universal/Player 1) for use with this
    module's functions.

    EVE's numeric MIN/MAX sense is the REVERSE of Brim's
    existential/universal sense: EVE's MAX-payoff deviator (player==1)
    wants to reach a HIGH mean payoff, which -- under the threshold-to-
    energy-game reduction -- corresponds to wanting LOW credit, i.e.
    Brim's Player 0 (existential). EVE's MIN-payoff coalition
    (player==0) is the adversary that forces the worst case, i.e. Brim's
    Player 1 (universal). Hence owner = 1 - player, not owner = player.
    Getting this backwards was flagged explicitly as the likely defect in
    the codebase's prior (unsound, unused in production) energy-game
    code -- see mp_solver/value_iteration.py's solve_energy_game/delta,
    kept only as a source of test fixtures, not reused here.

    Also assigns 'vid' (stable vertex id, see _ensure_vertex_ids) if
    g_eve doesn't already carry one, since this is typically the first
    entry point a real EVE punishment game passes through."""
    _ensure_vertex_ids(g_eve)
    g2 = g_eve.copy()
    g2.vs['owner'] = [1 - p for p in g_eve.vs['player']]
    return g2
