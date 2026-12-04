# -*- coding: utf-8 -*-
"""One common exact finite-memory feasibility checker.

EVE-MP restricts to pure finite-memory (ultimately periodic / lasso)
strategies, so every witnessed outcome is a periodic circulation on a
directed graph. For a conjunction of non-strict mean-payoff constraints
LimInfAvg(w_j) >= c_j, possibly with (generalized) Buchi recurrence sets,
feasibility requires a rational circulation x_e >= 0 such that:

  1. x_e >= 0 for every edge e;
  2. flow conservation at every vertex;
  3. sum_e x_e == 1 (unit normalization);
  4. every exact rational payoff inequality sum_e x_e * w_j(e) >= c_j;
  5. the *positive-flow support* {e : x_e > 0} is strongly connected on
     its own active vertices (a vertex is active iff incident to a
     positive-flow edge);
  6. every required recurrence set intersects that positive support.

A plain circulation LP (condition 1-4 only, as scipy.optimize.linprog
answers) is NOT sufficient: it can combine several disconnected cycles
whose combined average still meets every threshold, even though no
single finite-memory (ultimately periodic) computation can realize that
combination -- a single lasso must traverse whatever connects those
cycles, and that connecting flow is exactly what a plain circulation is
free to leave at zero. See test_exact_feasibility.py's disconnected-
support regression for a concrete instance and its accompanying "plain
LP accepts, exact checker correctly rejects" demonstration.

Architecture (see this module's check_exact_feasibility):

    SciPy LP (float64, HiGHS)
       |  candidate support only -- NEVER authoritative
       v
    exact rational certification of that one candidate support (Z3, QF_LRA)
       |  if that candidate fails (wrong support, or SciPy found nothing)
       v
    full exact search over an UNKNOWN connected support (Z3, Bool y_e + Real x_e)

SciPy/HiGHS is used only to propose a plausible support cheaply; it is
never trusted to establish YES or NO on its own, and in particular is
never used to decide a rational-boundary (`>=`) case -- every returned
verdict is backed by an exact Z3 QF_LRA (linear rational arithmetic)
model, with connectivity enforced by an exact bounded-reachability
Boolean encoding (see _reachability_layers), not any epsilon/tolerance.

Weights: an edge's weight vector is obtained by calling the caller-
supplied `edge_weight(e)` -- deliberately at edge granularity (not
"charged to the edge's source vertex", though a caller charging edges
that way is free to do so, e.g. flow_lp.py's QKS adapter): a graph where
distinct edges leaving the same vertex carry genuinely different weights
is exactly what a positive-flow-support connectivity requirement can be
about, and collapsing to source-vertex weighting cannot even express
that case. See to_exact_fraction for how weight/threshold values become
exact fractions.Fraction -- no float ever reaches a Z3 constraint here.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Callable, Dict, FrozenSet, Hashable, Iterable, List, Optional, Sequence, Set, Tuple

import z3

Vertex = Hashable
Edge = Tuple[Vertex, Vertex]
Bound = Tuple[str, Fraction]


class ExactFeasibilityUnknownError(RuntimeError):
    """The exact solver could not decide feasibility; no verdict is available."""


def _check_solver(solver, phase: str):
    result = solver.check()
    if result == z3.unknown:
        raise ExactFeasibilityUnknownError(
            f"Z3 returned unknown during {phase}: {solver.reason_unknown()}"
        )
    return result


def to_exact_fraction(value) -> Fraction:
    """Exact fractions.Fraction for an int/Fraction/exact-integral-float
    weight or threshold value -- never a float() narrowing of the
    RESULT, only (for the float branch) reflecting a value that was
    already float before reaching this function. int and Fraction inputs
    are always exact. A float input is accepted (QKS's own
    numeric_values are conventionally float, and EVE-MP's current
    benchmarks always give it an integer value there -- see
    mean_payoff.py's docstrings) and converted via Fraction(value), which
    is exact for the IEEE-754 double actually held (5.0 -> Fraction(5,1)
    exactly; this is not the same claim as "the original intended value
    was exactly representable", which is a property of the caller's data
    model, not of this function) -- never via round()/float rounding.
    Rational THRESHOLDS (the c in LimInfAvg(w) >= c) must never reach
    this function as float at all; callers parse those directly to
    Fraction from exact p/q text (see flow_lp.extract_supported_fragment)
    and pass the Fraction straight through.
    """
    if isinstance(value, Fraction):
        return value
    if isinstance(value, bool):
        raise TypeError("to_exact_fraction: bool is not a numeric weight")
    if isinstance(value, int):
        return Fraction(value)
    if isinstance(value, float):
        return Fraction(value)
    raise TypeError(f"to_exact_fraction: unsupported weight type {type(value).__name__}")


def _z3_rational(value: Fraction):
    return z3.RealVal(f"{value.numerator}/{value.denominator}")


def _zsum(xs):
    xs = list(xs)
    return z3.Sum(xs) if xs else z3.RealVal(0)


def _frac_of(model, expr) -> Fraction:
    val = model.eval(expr, model_completion=True)
    return Fraction(val.numerator_as_long(), val.denominator_as_long())


@dataclass(frozen=True)
class ExactFeasibilityResult:
    feasible: bool
    flow: Dict[Edge, Fraction] = field(default_factory=dict)
    support: FrozenSet[Edge] = frozenset()
    value_point: Dict[str, Fraction] = field(default_factory=dict)
    method: str = ""


def _reach(start: Vertex, adjacency: Dict[Vertex, Set[Vertex]]) -> Set[Vertex]:
    seen = {start}
    stack = [start]
    while stack:
        v = stack.pop()
        for w in adjacency.get(v, ()):
            if w not in seen:
                seen.add(w)
                stack.append(w)
    return seen


def support_is_strongly_connected(support_edges: Iterable[Edge], active_vertices: Set[Vertex]) -> bool:
    """Plain graph-theoretic check (no SMT needed once the support is
    FIXED): does `support_edges`, restricted to `active_vertices`, form a
    single strongly connected component covering every active vertex?
    Standard "hub" characterization: pick any active vertex r; the graph
    is strongly connected iff r is reachable from every active vertex AND
    r reaches every active vertex (concatenating u->r->w gives a path for
    any u, w once both halves hold)."""
    support_edges = list(support_edges)
    if not active_vertices:
        return False
    if len(active_vertices) == 1 and not support_edges:
        return False
    fwd: Dict[Vertex, Set[Vertex]] = {}
    bwd: Dict[Vertex, Set[Vertex]] = {}
    for (u, v) in support_edges:
        fwd.setdefault(u, set()).add(v)
        bwd.setdefault(v, set()).add(u)
    root = next(iter(active_vertices))
    reach_fwd = _reach(root, fwd)
    reach_bwd = _reach(root, bwd)
    return active_vertices <= reach_fwd and active_vertices <= reach_bwd


def _compute_value_point(edges: Sequence[Edge], flow: Dict[Edge, Fraction],
                          weights: Dict[Edge, Dict[str, Fraction]]) -> Dict[str, Fraction]:
    all_vars: Set[str] = set()
    for e in edges:
        all_vars.update(weights[e].keys())
    point: Dict[str, Fraction] = {}
    for var in all_vars:
        total = Fraction(0)
        for e in edges:
            w = weights[e].get(var)
            if w:
                total += flow.get(e, Fraction(0)) * w
        point[var] = total
    return point


def _certify_fixed_support(vertices: Sequence[Vertex], edges: Sequence[Edge],
                            weights: Dict[Edge, Dict[str, Fraction]], bounds: Sequence[Bound],
                            required_witness_sets: Sequence[Set[Vertex]],
                            support: FrozenSet[Edge]) -> ExactFeasibilityResult:
    """Section 6: fixed-support exact certification. `support` is only a
    HEURISTIC PROPOSAL (typically SciPy's own apparent positive-flow
    edges) -- connectivity and recurrence are re-checked here from
    scratch, exactly, and failure simply reports infeasible-for-this-
    support so the caller can fall through to the full search; it is
    never treated as proof of infeasibility for the whole problem."""
    active: Set[Vertex] = set()
    for (u, v) in support:
        active.add(u)
        active.add(v)

    if not support_is_strongly_connected(support, active):
        return ExactFeasibilityResult(feasible=False, method='fixed-support-disconnected')

    for W in required_witness_sets:
        if not (set(W) & active):
            return ExactFeasibilityResult(feasible=False, method='fixed-support-recurrence-miss')

    solver = z3.Solver()
    x = {e: z3.Real(f"x_{i}") for i, e in enumerate(support)}
    for e in support:
        solver.add(x[e] > 0)  # x_e > 0 for every e in F -- exact, no epsilon

    incoming: Dict[Vertex, List] = {v: [] for v in active}
    outgoing: Dict[Vertex, List] = {v: [] for v in active}
    for e in support:
        outgoing[e[0]].append(x[e])
        incoming[e[1]].append(x[e])
    for v in active:
        solver.add(_zsum(incoming[v]) == _zsum(outgoing[v]))

    solver.add(_zsum([x[e] for e in support]) == 1)

    for var, c in bounds:
        terms = [x[e] * _z3_rational(weights[e][var]) for e in support if weights[e].get(var)]
        solver.add(_zsum(terms) >= _z3_rational(c))

    if _check_solver(solver, 'fixed-support certification') == z3.unsat:
        return ExactFeasibilityResult(feasible=False, method='fixed-support-unsat')

    model = solver.model()
    flow = {e: (_frac_of(model, x[e]) if e in support else Fraction(0)) for e in edges}
    value_point = _compute_value_point(edges, flow, weights)
    return ExactFeasibilityResult(feasible=True, flow=flow, support=frozenset(support),
                                   value_point=value_point, method='fixed-support')


def _predecessor_adjacency(vertices: Sequence[Vertex], edges: Sequence[Edge]):
    adj: Dict[Vertex, List[Tuple[Vertex, Edge]]] = {v: [] for v in vertices}
    for e in edges:
        u, w = e
        adj[w].append((u, e))
    return adj


def _successor_adjacency(vertices: Sequence[Vertex], edges: Sequence[Edge]):
    adj: Dict[Vertex, List[Tuple[Vertex, Edge]]] = {v: [] for v in vertices}
    for e in edges:
        u, w = e
        adj[u].append((w, e))
    return adj


def _reachability_layers(vertices: Sequence[Vertex], y: Dict[Edge, "z3.BoolRef"],
                          is_root: Dict[Vertex, "z3.BoolRef"], num_layers: int, adjacency):
    """Exact bounded Boolean reachability: layer_0(v) = is_root(v);
    layer_{k+1}(v) = layer_k(v) OR OR_{(nbr,e) in adjacency[v]} (y[e] AND
    layer_k(nbr)). `num_layers` = |vertices| is always enough, since any
    simple path visits at most |vertices| vertices. This is an exact
    unrolled-transitive-closure encoding, not an approximation -- every
    disjunct is either the fixed `is_root` Boolean or a conjunction gated
    by a real support-indicator y_e, so satisfying models correspond
    exactly to genuine directed paths using only active (y_e=true)
    edges."""
    layer: Dict[Vertex, "z3.BoolRef"] = dict(is_root)
    for _ in range(max(num_layers - 1, 0)):
        new_layer = {}
        for v in vertices:
            terms = [layer[v]]
            for nbr, e in adjacency[v]:
                terms.append(z3.And(y[e], layer[nbr]))
            new_layer[v] = terms[0] if len(terms) == 1 else z3.Or(terms)
        layer = new_layer
    return layer


def _full_connected_support_search(vertices: Sequence[Vertex], edges: Sequence[Edge],
                                    weights: Dict[Edge, Dict[str, Fraction]], bounds: Sequence[Bound],
                                    required_witness_sets: Sequence[Set[Vertex]]) -> ExactFeasibilityResult:
    """Section 4/5: the full exact search over an a priori UNKNOWN
    connected support. One Z3 query jointly decides the Boolean support
    indicators y_e and the real flow x_e -- there is no separate
    candidate-support enumeration step here; Z3's own search handles
    that. y_e <-> x_e>0 is enforced by two exact implications (not the
    `x_e <= y_e` scaling trick, which is not an iff and silently accepts
    tiny positive x_e with y_e=false or vice versa depending on scale)."""
    n = len(vertices)
    vidx = {v: i for i, v in enumerate(vertices)}

    solver = z3.Solver()
    x = {e: z3.Real(f"fx_{i}") for i, e in enumerate(edges)}
    y = {e: z3.Bool(f"fy_{i}") for i, e in enumerate(edges)}

    for e in edges:
        solver.add(x[e] >= 0)
        solver.add(z3.Implies(y[e], x[e] > 0))
        solver.add(z3.Implies(z3.Not(y[e]), x[e] == 0))

    incoming: Dict[Vertex, List] = {v: [] for v in vertices}
    outgoing: Dict[Vertex, List] = {v: [] for v in vertices}
    for e in edges:
        outgoing[e[0]].append(x[e])
        incoming[e[1]].append(x[e])
    for v in vertices:
        solver.add(_zsum(incoming[v]) == _zsum(outgoing[v]))

    solver.add(_zsum([x[e] for e in edges]) == 1)

    for var, c in bounds:
        terms = [x[e] * _z3_rational(weights[e][var]) for e in edges if weights[e].get(var)]
        solver.add(_zsum(terms) >= _z3_rational(c))

    active: Dict[Vertex, "z3.BoolRef"] = {}
    for v in vertices:
        incident = [y[e] for e in edges if e[0] == v or e[1] == v]
        av = z3.Bool(f"active_{vidx[v]}")
        solver.add(av == (z3.Or(incident) if incident else z3.BoolVal(False)))
        active[v] = av

    is_root = {v: z3.Bool(f"root_{vidx[v]}") for v in vertices}
    solver.add(z3.PbEq([(is_root[v], 1) for v in vertices], 1))
    for v in vertices:
        solver.add(z3.Implies(is_root[v], active[v]))

    reach_fwd = _reachability_layers(vertices, y, is_root, n, _predecessor_adjacency(vertices, edges))
    reach_bwd = _reachability_layers(vertices, y, is_root, n, _successor_adjacency(vertices, edges))
    for v in vertices:
        solver.add(z3.Implies(active[v], reach_fwd[v]))
        solver.add(z3.Implies(active[v], reach_bwd[v]))

    for W in required_witness_sets:
        members = [active[v] for v in W if v in active]
        solver.add(z3.Or(members) if members else z3.BoolVal(False))

    if _check_solver(solver, 'connected-support search') == z3.unsat:
        return ExactFeasibilityResult(feasible=False, method='full-search-unsat')

    model = solver.model()
    flow = {e: _frac_of(model, x[e]) for e in edges}
    support = frozenset(e for e in edges if flow[e] > 0)
    value_point = _compute_value_point(edges, flow, weights)
    return ExactFeasibilityResult(feasible=True, flow=flow, support=support,
                                   value_point=value_point, method='full-search')


def check_exact_feasibility(vertices: Iterable[Vertex], edges: Sequence[Edge],
                             edge_weight: Callable[[Edge], Dict[str, object]],
                             bounds: Sequence[Bound],
                             required_witness_sets: Optional[Sequence[Set[Vertex]]] = None,
                             candidate_support: Optional[Iterable[Edge]] = None,
                             stats: Optional[Dict[str, object]] = None) -> ExactFeasibilityResult:
    """The one common exact finite-memory feasibility API (see module
    docstring). `edge_weight(e)` may return int/Fraction/float values;
    they are converted once, up front, via to_exact_fraction -- every
    constraint built afterwards is exact QF_LRA over fractions.Fraction-
    derived Z3 rationals. `candidate_support`, if given (typically a
    SciPy/HiGHS float LP's own apparent positive-flow edges -- see
    flow_lp.py's caller), is tried FIRST via exact fixed-support
    certification purely as a performance fast path; it is never
    authoritative on its own -- an infeasible/disconnected candidate
    always falls through to the full exact search below, and a feasible
    one is still only accepted because the exact certification (not
    SciPy) said SAT.

    `stats`, if given a dict (review instrumentation, default None = no
    timers, no extra work), is filled in place with:
      fixed_support_result: 'sat' | 'unsat' | 'skipped' ('skipped' = no
          nonempty candidate was given; 'unsat' also covers a candidate
          rejected before Z3 ran, see fixed_support_method);
      fixed_support_method: the fixed-support ExactFeasibilityResult.method
          ('fixed-support', 'fixed-support-unsat', 'fixed-support-disconnected',
          'fixed-support-recurrence-miss') or None if skipped;
      fixed_support_time_s, full_search_ran, full_search_result
          ('sat' | 'unsat' | None), full_search_time_s.
    It never influences the verdict.
    """
    vertices = list(dict.fromkeys(vertices))
    edges = list(dict.fromkeys(edges))
    required_witness_sets = [set(w) for w in (required_witness_sets or [])]
    bounds = [(var, to_exact_fraction(c)) for var, c in bounds]

    if stats is not None:
        stats.update(fixed_support_result='skipped', fixed_support_method=None, fixed_support_time_s=0.0,
                     full_search_ran=False, full_search_result=None, full_search_time_s=0.0)

    if not edges:
        return ExactFeasibilityResult(feasible=False, method='no-edges')

    weights = {e: {k: to_exact_fraction(v) for k, v in edge_weight(e).items()} for e in edges}

    if candidate_support is not None:
        candidate = frozenset(e for e in candidate_support if e in weights)
        if candidate:
            if stats is None:
                result = _certify_fixed_support(vertices, edges, weights, bounds, required_witness_sets, candidate)
            else:
                t0 = time.perf_counter()
                result = _certify_fixed_support(vertices, edges, weights, bounds, required_witness_sets, candidate)
                stats['fixed_support_time_s'] = time.perf_counter() - t0
                stats['fixed_support_result'] = 'sat' if result.feasible else 'unsat'
                stats['fixed_support_method'] = result.method
            if result.feasible:
                return result

    if stats is None:
        return _full_connected_support_search(vertices, edges, weights, bounds, required_witness_sets)
    t0 = time.perf_counter()
    result = _full_connected_support_search(vertices, edges, weights, bounds, required_witness_sets)
    stats['full_search_time_s'] = time.perf_counter() - t0
    stats['full_search_ran'] = True
    stats['full_search_result'] = 'sat' if result.feasible else 'unsat'
    return result


# ---------------------------------------------------------------------------
# Section 7: lasso construction from an exact feasible circulation.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LassoWitness:
    prefix: Tuple[Vertex, ...]
    period_states: Tuple[Vertex, ...]
    period_edges: Tuple[Edge, ...]


def _eulerian_circuit(multiplicities: Dict[Edge, int]) -> Tuple[List[Vertex], List[Edge]]:
    """Hierholzer's algorithm over the directed multigraph implied by
    `multiplicities` (edge -> positive integer copy count). The graph is
    guaranteed connected (its underlying simple edge set is exactly a
    positive-flow support already checked strongly connected) and
    balanced (multiplicities are an exact integer scaling of a
    conservation-satisfying circulation), so a closed Eulerian walk
    covering every edge copy exists starting from any vertex that has an
    outgoing edge."""
    adj: Dict[Vertex, List[Vertex]] = {}
    for (u, v), cnt in multiplicities.items():
        adj.setdefault(u, []).extend([v] * cnt)
    start = next(iter(multiplicities))[0]
    ptr: Dict[Vertex, int] = {v: 0 for v in adj}
    stack = [start]
    circuit: List[Vertex] = []
    while stack:
        v = stack[-1]
        if ptr.get(v, 0) < len(adj.get(v, [])):
            w = adj[v][ptr[v]]
            ptr[v] += 1
            stack.append(w)
        else:
            circuit.append(stack.pop())
    circuit.reverse()
    edge_seq = list(zip(circuit, circuit[1:]))
    return circuit, edge_seq


def _shortest_path(start: Vertex, targets: Set[Vertex], adjacency: Dict[Vertex, Set[Vertex]]) -> List[Vertex]:
    if start in targets:
        return [start]
    parent: Dict[Vertex, Optional[Vertex]] = {start: None}
    queue = [start]
    head = 0
    while head < len(queue):
        v = queue[head]
        head += 1
        for w in adjacency.get(v, ()):
            if w not in parent:
                parent[w] = v
                if w in targets:
                    path = [w]
                    while parent[path[-1]] is not None:
                        path.append(parent[path[-1]])
                    path.reverse()
                    return path
                queue.append(w)
    raise ValueError(f"build_lasso_witness: no path from {start!r} to the periodic support")


def build_lasso_witness(result: ExactFeasibilityResult, init: Optional[Vertex] = None,
                         reach_edges: Optional[Iterable[Edge]] = None) -> LassoWitness:
    """Section 7: from an exact feasible ExactFeasibilityResult, build a
    concrete finite-memory witness: scale the exact rational flow by the
    LCM of its denominators to get positive integer edge multiplicities,
    take an Eulerian closed walk over that multigraph as the repeating
    period, and (if `init` is given) prepend a shortest path from `init`
    to the periodic support -- searched over `reach_edges` (the ambient
    reachable graph; defaults to the support's own edges, i.e. no real
    prefix search, when the caller has no larger graph to search)."""
    if not result.feasible:
        raise ValueError("build_lasso_witness: result is not feasible")

    positive = {e: f for e, f in result.flow.items() if f > 0}
    if not positive:
        raise ValueError("build_lasso_witness: no positive-flow edges in result")

    lcm = 1
    for f in positive.values():
        lcm = lcm * f.denominator // math.gcd(lcm, f.denominator)
    multiplicities = {e: int(f * lcm) for e, f in positive.items()}

    period_states, period_edges = _eulerian_circuit(multiplicities)

    prefix: Tuple[Vertex, ...] = ()
    if init is not None:
        if init in period_states:
            prefix = (init,)
        else:
            adjacency: Dict[Vertex, Set[Vertex]] = {}
            for (u, v) in (reach_edges if reach_edges is not None else positive.keys()):
                adjacency.setdefault(u, set()).add(v)
            prefix = tuple(_shortest_path(init, set(period_states), adjacency))

    return LassoWitness(prefix=prefix, period_states=tuple(period_states), period_edges=tuple(period_edges))


def validate_lasso(lasso: LassoWitness, edge_weight: Callable[[Edge], Dict[str, object]],
                    bounds: Sequence[Bound], required_witness_sets: Optional[Sequence[Set[Vertex]]] = None) -> Dict[str, object]:
    """Independent re-validation of a constructed lasso -- does NOT trust
    the SMT model that produced it. Recomputes exact mean payoff directly
    from the period's own edges/weights, re-checks support connectivity
    from scratch, and re-checks every recurrence set is visited by the
    period."""
    period_edges = lasso.period_edges
    if not period_edges:
        raise ValueError("validate_lasso: empty period")

    active: Set[Vertex] = set()
    for (u, v) in period_edges:
        active.add(u)
        active.add(v)
    connected = support_is_strongly_connected(period_edges, active)

    totals: Dict[str, Fraction] = {}
    for e in period_edges:
        for k, v in edge_weight(e).items():
            totals[k] = totals.get(k, Fraction(0)) + to_exact_fraction(v)
    period_len = len(period_edges)
    mean_payoff = {k: v / period_len for k, v in totals.items()}

    bounds_ok = all(mean_payoff.get(var, Fraction(0)) >= c for var, c in bounds)

    period_vertex_set = set(lasso.period_states)
    recurrence_ok = all(bool(set(W) & period_vertex_set) for W in (required_witness_sets or []))

    return {
        'connected': connected,
        'bounds_satisfied': bounds_ok,
        'recurrence_satisfied': recurrence_ok,
        'mean_payoff': mean_payoff,
        'valid': connected and bounds_ok and recurrence_ok,
    }
