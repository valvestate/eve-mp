# -*- coding: utf-8 -*-
'GR(1) recurrence-fragment checking mode, selected explicitly (never\nauto-detected) alongside the existing generic LTL mode.\n\nSupported fragment only:\n\n    (/\\_i G F A_i)  ->  (/\\_j G F G_j)\n\nwhere each A_i/G_j is a state-local propositional formula (no nested\ntemporal operators). See parse_gr1\'s docstring for the exact grammar and\nGR1SpecificationError\'s docstring for validation behaviour.\n\n    user input\n       |\n       +-- temporal mode = LTL --> existing LTL -> NBW checker (unchanged)\n       |\n       +-- temporal mode = GR1 --> parse_gr1 (validate) --> check_gr1\n                                        (direct SCC + flow_lp, no NBW)\n\nSemantic basis (Boolean algebra on the two sides of the implication):\n\n    (/\\_i G F A_i) -> (/\\_j G F G_j)\n        iff\n    (\\/_i F G !A_i) \\/ (/\\_j G F G_j)\n\nso an infinite computation satisfies the specification iff EITHER some\nassumption A_i eventually stops recurring (Branch A, check_gr1\'s second\nloop) OR every guarantee G_j recurs (Branch B, check_gr1\'s first loop).\nBranch B does NOT require every assumption to keep recurring -- if every\nguarantee recurs, the implication holds regardless of the assumptions.\n\nGraph algorithm: existential checking over infinite computations reduces\nto reachable "cyclic SCCs" (>=2 vertices, or a self-looped singleton --\nan acyclic singleton cannot support infinite recurrence). Finite prefixes\nare irrelevant to both the recurrence conditions and the limit-average\nobjectives, so only cyclic SCCs are ever inspected.\n\nMean-payoff integration: reuses flow_lp.mscc_flow_feasibility completely\nunmodified via a tiny adapter (_QksFlowAdapter) exposing exactly what\nthat function needs (.transitions, .get_numeric_valuation) directly over\na QuantitativeKripkeStructure -- no LP construction, cycle enumeration,\nor threshold parsing is duplicated here. Per flow_lp.py\'s own Lemma\n4.1/4.2 argument, a guarantee-labelled state does NOT need positive\nlimiting flow: Buchi/GR(1) recurrence only demands infinitely many\nvisits (achievable via finite, asymptotically-density-zero detours from\nthe mean-payoff-optimal circulation), never a positive steady-state\nfrequency. This module never adds such a constraint.'

















































import enum
import time
from dataclasses import dataclass
from fractions import Fraction
from typing import Dict, List, Optional, Set, Tuple

from .flow_lp import extract_supported_fragment, mscc_flow_feasibility
from .ltllim_parser import LTLimProcessor
from .QuantitativeKripkeStructure import QuantitativeKripkeStructure


class TemporalMode(enum.Enum):
    """Explicit, user-selected temporal-specification mode. There is no
    heuristic/auto-detection between these -- see main.py's --temporal-mode
    and this module's own docstring."""
    LTL = "ltl"
    GR1 = "gr1"

    @classmethod
    def from_string(cls, value: str) -> "TemporalMode":
        """Raises ValueError (not this module's GR1SpecificationError --
        an invalid MODE NAME is a CLI/API usage error, not a malformed
        GR(1) specification) with a message identifying the valid modes."""
        try:
            return cls(str(value).strip().lower())
        except ValueError:
            valid = ", ".join(m.value for m in cls)
            raise ValueError(f"unknown temporal mode {value!r}. Expected one of: {valid}.") from None


class GR1SpecificationError(Exception):
    """Raised when GR(1) mode is explicitly selected but the input does
    not conform to the supported recurrence fragment
    (/\\ G F A_i) -> (/\\ G F G_j), or a recurrence body contains a nested
    temporal/quantitative operator. Always raised with a message
    identifying exactly what was expected and what was found -- never a
    bare "parse failed". Distinct from ValueError (bad temporal mode
    name) and from any other exception (an internal implementation bug,
    which must propagate with its own type/traceback, not be reported as
    an "invalid GR(1) specification")."""


# A propositional (temporal-operator-free) formula: the same tuple-tree
# shape LTLimProcessor.parse produces for 'prop'/'\xac'/'∧'/'∨'/'→'/'↔' nodes,
# restricted (by _check_propositional_only) to contain no 'X'/'F'/'G'/'U'/'R'
# and no 'LimInfAvg'/'LimSupAvg'/'assert' node anywhere inside.
PropFormula = tuple


@dataclass(frozen=True)
class GR1RecurrenceSpec:
    """assumptions[i] = A_i, guarantees[j] = G_j (each a PropFormula).
    Either tuple may be empty:
      - no assumptions: the specification reduces to "every guarantee
        recurs" (true -> /\\ G F G_j);
      - no guarantees: the specification is satisfied by any reachable
        cyclic component meeting the mean-payoff constraints (A -> true
        is temporally trivial);
      - both empty: the temporal condition is simply true.
    parse_gr1 builds this from text; construct it directly for the
    empty cases if the textual "true" convenience shorthand (see
    parse_gr1's docstring) is inconvenient for a given caller."""
    assumptions: Tuple[PropFormula, ...]
    guarantees: Tuple[PropFormula, ...]


_TEMPORAL_OPS = frozenset({'X', 'F', 'G', 'U', 'R'})
_QUANTITATIVE_OPS = frozenset({'LimInfAvg', 'LimSupAvg', 'assert'})


def eval_prop_formula(tree: PropFormula, true_props: Set[str]) -> bool:
    """Evaluate a propositional formula tree against a state's set of
    true atomic propositions. `tree` must already have passed
    _check_propositional_only (every A_i/G_j parse_gr1 returns has)."""
    if tree == 'true':
        return True
    if tree == 'false':
        return False
    if not isinstance(tree, tuple):
        raise GR1SpecificationError(f"malformed propositional formula node {tree!r}")
    op = tree[0]
    if op == 'prop':
        return tree[1] in true_props
    if op == '¬':
        return not eval_prop_formula(tree[1], true_props)
    if op == '∧':
        return eval_prop_formula(tree[1], true_props) and eval_prop_formula(tree[2], true_props)
    if op == '∨':
        return eval_prop_formula(tree[1], true_props) or eval_prop_formula(tree[2], true_props)
    if op == '→':
        return (not eval_prop_formula(tree[1], true_props)) or eval_prop_formula(tree[2], true_props)
    if op == '↔':
        return eval_prop_formula(tree[1], true_props) == eval_prop_formula(tree[2], true_props)
    raise GR1SpecificationError(f"unsupported propositional operator {op!r} in recurrence body")


def _check_propositional_only(body, role: str, containing_node, render) -> None:
    def walk(n):
        if isinstance(n, tuple):
            if n[0] in _TEMPORAL_OPS:
                raise GR1SpecificationError(
                    f"GR(1) specification error: temporal operator {n[0]!r} found inside "
                    f"recurrence body {render(containing_node)!r}; recurrence bodies must "
                    f"be propositional."
                )
            if n[0] in _QUANTITATIVE_OPS:
                raise GR1SpecificationError(
                    f"GR(1) specification error: quantitative assertion found inside "
                    f"recurrence body {render(containing_node)!r}; recurrence bodies must "
                    f"be propositional (mean-payoff constraints are supplied separately -- "
                    f"see check_gr1_specification's mp_constraint_text parameter -- not "
                    f"embedded in the GR(1) formula itself)."
                )
            for child in n[1:]:
                walk(child)

    walk(body)


def _extract_single_gf(node, role: str, render) -> PropFormula:
    if not (isinstance(node, tuple) and node[0] == 'G'):
        raise GR1SpecificationError(
            f"GR(1) specification error: expected recurrence {role} "
            f"'G F <propositional formula>', found {render(node)!r}."
        )
    inner = node[1]
    if not (isinstance(inner, tuple) and inner[0] == 'F'):
        raise GR1SpecificationError(
            f"GR(1) specification error: expected recurrence {role} "
            f"'G F <propositional formula>', found {render(node)!r} (missing inner F)."
        )
    body = inner[1]
    _check_propositional_only(body, role, node, render)
    return body


def _extract_gf_conjuncts(subtree, role: str, render) -> List[PropFormula]:
    """subtree is the antecedent or consequent of the top-level '->'.
    The literal proposition 'true' (unnested) means "zero conjuncts" --
    see parse_gr1's docstring."""
    if subtree == ('prop', 'true'):
        return []
    conjuncts: List[PropFormula] = []

    def walk(node):
        if isinstance(node, tuple) and node[0] == '∧':
            walk(node[1])
            walk(node[2])
        else:
            conjuncts.append(_extract_single_gf(node, role, render))

    walk(subtree)
    return conjuncts


def parse_gr1(formula_text: str, processor: Optional[LTLimProcessor] = None) -> GR1RecurrenceSpec:
    """Parse and validate formula_text as the GR(1) recurrence fragment
    (/\\ G F A_i) -> (/\\ G F G_j). Raises GR1SpecificationError, with a
    message identifying exactly what was expected and what was found,
    for anything outside that fragment -- this function never falls back
    to treating the input as generic LTL.

    Reuses LTLimProcessor's existing lexer/grammar to tokenize and parse
    (propositional bodies may use any Boolean operator that grammar
    supports: ∧/&&/&, ∨/||/|, ¬/!, →, ↔) but never calls anything
    NBW-related -- only this module's own structural validation walks
    the resulting tree.

    G/F need whitespace or a paren immediately around them to lex
    correctly: "G F p", not "GF p" (t_GLOBALLY/t_FINALLY are \\b-bounded,
    a pre-existing property of this shared lexer -- e.g.
    mean_payoff.to_ltllim_syntax's own output is always "G F zero_0",
    never "GF zero_0"). "G(F(p))"/"G (F p)" also lex correctly, since a
    paren is itself a non-word boundary.

    The literal identifier "true" used (unnested) as the whole antecedent
    or consequent is a convenience shorthand for "zero conjuncts" --
    "true -> G F g" has no assumptions; "G F a -> true" has no
    guarantees; "true -> true" has neither. Construct GR1RecurrenceSpec
    directly if this textual shorthand is inconvenient for a given caller.
    """
    processor = processor or LTLimProcessor()
    try:
        tree = processor.parse(formula_text)
    except SyntaxError as e:
        raise GR1SpecificationError(
            f"GR(1) specification error: could not parse {formula_text!r}: {e}"
        ) from e

    if tree is None:
        raise GR1SpecificationError(
            f"GR(1) specification error: empty parse result for {formula_text!r}."
        )

    render = processor.tree_to_string

    if not (isinstance(tree, tuple) and tree[0] == '→'):
        top_op = tree[0] if isinstance(tree, tuple) else tree
        raise GR1SpecificationError(
            "GR(1) specification error: expected a conjunction of G F assumptions "
            f"implying a conjunction of G F guarantees; found top-level operator "
            f"{top_op!r} in {render(tree)!r}."
        )

    lhs, rhs = tree[1], tree[2]
    assumptions = _extract_gf_conjuncts(lhs, "assumption", render)
    guarantees = _extract_gf_conjuncts(rhs, "guarantee", render)
    return GR1RecurrenceSpec(assumptions=tuple(assumptions), guarantees=tuple(guarantees))


def _edges_to_transitions(edges) -> Dict[str, Set[str]]:
    transitions: Dict[str, Set[str]] = {}
    for src, dst in edges:
        transitions.setdefault(src, set()).add(dst)
    return transitions


def _reachable_from(init: str, transitions: Dict[str, Set[str]]) -> Set[str]:
    seen = {init}
    stack = [init]
    while stack:
        v = stack.pop()
        for w in transitions.get(v, ()):
            if w not in seen:
                seen.add(w)
                stack.append(w)
    return seen


def _tarjan_sccs(vertices: Set[str], transitions: Dict[str, Set[str]]) -> List[Set[str]]:
    "Tarjan SCC decomposition restricted to `vertices` -- an edge\n    leaving `vertices` (even if present in `transitions`) is ignored, so\n    callers can pass either a full graph's transitions with its full\n    vertex set, or an already-induced subgraph's."














    index_counter = 0
    indices: Dict[str, int] = {}
    lowlinks: Dict[str, int] = {}
    on_stack: Set[str] = set()
    tarjan_stack: List[str] = []  # the algorithm's own stack (for SCC extraction)
    sccs: List[Set[str]] = []

    def neighbors_of(v):
        return (w for w in transitions.get(v, ()) if w in vertices)

    for start in vertices:
        if start in indices:
            continue

        indices[start] = index_counter
        lowlinks[start] = index_counter
        index_counter += 1
        tarjan_stack.append(start)
        on_stack.add(start)
        work_stack = [(start, neighbors_of(start))]  # explicit call-stack simulation

        while work_stack:
            v, neighbor_iter = work_stack[-1]
            descended = False
            for w in neighbor_iter:
                if w not in indices:
                    indices[w] = index_counter
                    lowlinks[w] = index_counter
                    index_counter += 1
                    tarjan_stack.append(w)
                    on_stack.add(w)
                    work_stack.append((w, neighbors_of(w)))
                    descended = True
                    break
                elif w in on_stack:
                    lowlinks[v] = min(lowlinks[v], indices[w])
                # else: w visited and not on_stack -- already-resolved SCC,
                # matching the recursive version's implicit no-op here.
            if descended:
                continue  # re-fetch work_stack[-1]; now the child just pushed

            # v's neighbours are exhausted: this is the point the
            # recursive strongconnect(v) would return from.
            work_stack.pop()
            if work_stack:
                parent, _ = work_stack[-1]
                lowlinks[parent] = min(lowlinks[parent], lowlinks[v])
            if lowlinks[v] == indices[v]:
                scc = set()
                while True:
                    w = tarjan_stack.pop()
                    on_stack.remove(w)
                    scc.add(w)
                    if w == v:
                        break
                sccs.append(scc)

    return sccs


def _is_cyclic_scc(scc: Set[str], transitions: Dict[str, Set[str]]) -> bool:
    """A cyclic SCC: >=2 vertices, or a singleton with a self-loop. An
    acyclic singleton cannot support an infinite recurrent computation."""
    if len(scc) >= 2:
        return True
    (v,) = tuple(scc)
    return v in transitions.get(v, ())


class _QksFlowAdapter:
    """Exposes exactly what flow_lp.mscc_flow_feasibility needs
    (.transitions, .get_numeric_valuation) directly over a
    QuantitativeKripkeStructure's own states/edges, so the SAME
    component-feasibility routine the LTL+flow-LP fast path uses is
    reused here unmodified -- no LP construction duplicated, no
    approximate/float-early threshold handling introduced."""

    def __init__(self, qks: QuantitativeKripkeStructure, transitions: Dict[str, Set[str]]):
        self.transitions = transitions
        self._qks = qks

    def get_numeric_valuation(self, state):
        return self._qks.get_numeric_valuation(state)


def check_gr1(qks: QuantitativeKripkeStructure, spec: GR1RecurrenceSpec,
              mp_bounds: Optional[List[Tuple[str, Fraction]]] = None,
              collect_metrics: bool = False) -> Dict:
    """Direct SCC + flow-LP GR(1) checker -- see module docstring for the
    semantic basis. Returns:
        {'satisfiable': bool,
         'branch': 'guarantees_recur' | 'assumption_violated' | None,
         'witness_scc': Set[str] | None,
         'violated_assumption': PropFormula | None}
    `mp_bounds`, if given, is a [(var, Fraction), ...] LimInfAvg(var)>=c
    conjunction (see flow_lp.extract_supported_fragment) that the witness
    SCC's steady-state mean-payoff circulation must also satisfy -- if
    falsy, no LP call is made at all (mp_check below short-circuits feasible=True).

    `collect_metrics`, if True, adds a result['instrumentation'] dict with
    lightweight phase timings/counts (full_graph_scc_time,
    induced_scc_passes, induced_scc_time, candidate_sccs_checked,
    flow_lp_time, lp_calls) for benchmarking -- purely additive, no effect
    on the algorithm itself; default False preserves the exact prior
    result shape.
    """
    metrics = {
        'full_graph_scc_time': 0.0,
        'induced_scc_passes': 0,
        'induced_scc_time': 0.0,
        'candidate_sccs_checked': 0,
        'flow_lp_time': 0.0,
        'lp_calls': 0,
    } if collect_metrics else None

    transitions = _edges_to_transitions(qks.edges)
    reachable = _reachable_from(qks.init_state, transitions)
    reachable_transitions = {v: {w for w in transitions.get(v, ()) if w in reachable} for v in reachable}
    adapter = _QksFlowAdapter(qks, transitions)

    def mp_check(scc: Set[str], required_witness_sets: Optional[List[Set[str]]] = None) -> Dict:
        'EVE-MP verification utilities.'














        if not mp_bounds and not required_witness_sets:
            return {'feasible': True}
        if collect_metrics:
            t0 = time.perf_counter()
        result = mscc_flow_feasibility(
            adapter, scc, mp_bounds or [], required_witness_sets,
            call_stats=(metrics.setdefault('feasibility_calls', []) if collect_metrics else None),
        )
        if collect_metrics:
            metrics['flow_lp_time'] += time.perf_counter() - t0
            metrics['lp_calls'] += 1
        return result

    def finish(satisfiable, branch, witness_scc, violated_assumption, mp_result=None):
        out = {
            'satisfiable': satisfiable,
            'branch': branch,
            'witness_scc': witness_scc,
            'violated_assumption': violated_assumption,
            'lasso_witness': (mp_result or {}).get('lasso_witness'),
            'lasso_validation': (mp_result or {}).get('lasso_validation'),
        }
        if collect_metrics:
            out['instrumentation'] = metrics
        return out

    # Branch B: every guarantee recurs somewhere in the same reachable
    # cyclic SCC (not necessarily the same state per guarantee). Vacuously
    # true when spec.guarantees is empty (Python's all() over ()), matching
    # "no guarantees" (module docstring / GR1RecurrenceSpec docstring).
    # guarantee_witness_sets[j] = {v in scc : v |= G_j} is reused both to
    # decide "every guarantee has at least one witness state in this SCC"
    # AND (mp_check) to require that the SAME circulation gives every one of
    # them positive frequency -- checking SCC-membership and MP-feasibility
    # separately (the pre-fix code) can accept a pair of guarantees that is
    # only jointly realisable by a non-finite-memory splicing schedule; see
    # mscc_flow_feasibility's docstring.
    if collect_metrics:
        t0 = time.perf_counter()
    full_sccs = _tarjan_sccs(reachable, reachable_transitions)
    if collect_metrics:
        metrics['full_graph_scc_time'] += time.perf_counter() - t0

    for scc in full_sccs:
        if not _is_cyclic_scc(scc, reachable_transitions):
            continue
        if collect_metrics:
            metrics['candidate_sccs_checked'] += 1
        guarantee_witness_sets = [
            {v for v in scc if eval_prop_formula(Gj, qks.logical_formulas.get(v, set()))}
            for Gj in spec.guarantees
        ]
        guarantees_ok = all(bool(W) for W in guarantee_witness_sets)
        if guarantees_ok:
            mp_result = mp_check(scc, guarantee_witness_sets)
            if mp_result.get('feasible'):
                return finish(True, 'guarantees_recur', scc, None, mp_result)

    # Branch A: some assumption A_i eventually stops recurring (F G !A_i).
    # The candidate SCCs are cyclic components of the graph induced on
    # {v : not A_i(v)} -- NOT sub-components of the original graph's own
    # SCCs, since an original SCC can mix A_i- and !A_i-states while still
    # containing a smaller cycle entirely inside !A_i (see the induced-
    # subgraph regression test). Reachability is checked against the
    # ORIGINAL graph (the finite prefix leading into the !A_i cycle may
    # pass through A_i-states) via the already-computed `reachable` set.
    # Vacuous (zero iterations) when spec.assumptions is empty. A SINGLE
    # condition ("this computation eventually stays inside !A_i forever"),
    # not several that must jointly recur -- Boker et al.'s splicing
    # argument is sufficient here (see mscc_flow_feasibility's docstring),
    # so this branch never passes required_witness_sets to mp_check.
    for Ai in spec.assumptions:
        not_ai_states = {
            v for v in qks.states
            if not eval_prop_formula(Ai, qks.logical_formulas.get(v, set()))
        }
        induced = {v: {w for w in transitions.get(v, ()) if w in not_ai_states} for v in not_ai_states}
        if collect_metrics:
            t0 = time.perf_counter()
        induced_sccs = _tarjan_sccs(not_ai_states, induced)
        if collect_metrics:
            metrics['induced_scc_time'] += time.perf_counter() - t0
            metrics['induced_scc_passes'] += 1
        for scc in induced_sccs:
            if not _is_cyclic_scc(scc, induced):
                continue
            if not (reachable & scc):
                continue
            if collect_metrics:
                metrics['candidate_sccs_checked'] += 1
            mp_result = mp_check(scc)
            if mp_result.get('feasible'):
                return finish(True, 'assumption_violated', scc, Ai, mp_result)

    return finish(False, None, None, None)


def check_gr1_violation(qks: QuantitativeKripkeStructure, spec: GR1RecurrenceSpec,
                         mp_bounds: Optional[List[Tuple[str, Fraction]]] = None,
                         collect_metrics: bool = False) -> Dict:
    """Direct SCC-based counterexample search: does some infinite
    computation of qks VIOLATE spec = (/\\_i G F A_i) -> (/\\_j G F G_j)?

    check_gr1 only decides SATISFIABILITY of spec (does SOME computation
    satisfy it); callers that need VALIDITY (does spec hold on EVERY
    computation -- e.g. A-Nash: "does every equilibrium-consistent path
    satisfy the property?") need the complementary question, "does some
    computation violate it", which check_gr1's own existential machinery
    does not answer by itself (see its module docstring). This function
    is that other half, kept separate rather than folded into check_gr1
    since the two decide genuinely different questions; it reuses
    check_gr1's SCC/flow-LP building blocks unmodified.

    By De Morgan on check_gr1's own equivalence:
        NOT spec  iff  (/\\_i G F A_i) /\\ (\\/_j F G !G_j)
    A computation eventually confined forever (after a finite prefix) to
    a cyclic SCC entirely within !G_j satisfies F G !G_j for that j; for
    G F A_i to ALSO hold for every i on that same computation, since it
    never leaves the SCC again after the prefix, every A_i must recur
    WITHIN the SCC itself (some state of the SCC satisfies A_i, for each
    i) -- there is no "outside" left to supply it once confined. So: for
    each guarantee G_j, search the graph induced on {v : not G_j(v)} for
    a reachable cyclic SCC in which every assumption is witnessed; the
    first such SCC found (mp_bounds-feasible too, if given) is a valid
    counterexample witness to spec's validity.

    Vacuous case: spec.guarantees empty means spec is "... -> true",
    which no computation can violate -- returns violated=False
    immediately, without inspecting the graph at all.

    Returns {'violated': bool, 'branch': 'guarantee_fails' | None,
             'witness_scc': Set[str] | None,
             'failing_guarantee': PropFormula | None}
    (+ 'instrumentation' if collect_metrics, same shape as check_gr1's
    Branch-A metrics -- there is no Branch-B analogue here)."""
    metrics = {
        'induced_scc_passes': 0,
        'induced_scc_time': 0.0,
        'candidate_sccs_checked': 0,
        'flow_lp_time': 0.0,
        'lp_calls': 0,
    } if collect_metrics else None

    def finish(violated, branch, witness_scc, failing_guarantee, mp_result=None):
        out = {
            'violated': violated,
            'branch': branch,
            'witness_scc': witness_scc,
            'failing_guarantee': failing_guarantee,
            'lasso_witness': (mp_result or {}).get('lasso_witness'),
            'lasso_validation': (mp_result or {}).get('lasso_validation'),
        }
        if collect_metrics:
            out['instrumentation'] = metrics
        return out

    if not spec.guarantees:
        return finish(False, None, None, None)

    transitions = _edges_to_transitions(qks.edges)
    reachable = _reachable_from(qks.init_state, transitions)
    adapter = _QksFlowAdapter(qks, transitions)

    def mp_check(scc: Set[str], required_witness_sets: Optional[List[Set[str]]] = None) -> Dict:
        """Same contract as check_gr1's own mp_check -- see its docstring.
        Here `required_witness_sets` is every assumption's witness set
        (ALL of them must recur within the SAME induced-¬G_j SCC for
        this to be a valid finite-memory counterexample; see this
        function's own docstring and mscc_flow_feasibility's)."""
        if not mp_bounds and not required_witness_sets:
            return {'feasible': True}
        if collect_metrics:
            t0 = time.perf_counter()
        result = mscc_flow_feasibility(
            adapter, scc, mp_bounds or [], required_witness_sets,
            call_stats=(metrics.setdefault('feasibility_calls', []) if collect_metrics else None),
        )
        if collect_metrics:
            metrics['flow_lp_time'] += time.perf_counter() - t0
            metrics['lp_calls'] += 1
        return result

    for Gj in spec.guarantees:
        not_gj_states = {
            v for v in qks.states
            if not eval_prop_formula(Gj, qks.logical_formulas.get(v, set()))
        }
        induced = {v: {w for w in transitions.get(v, ()) if w in not_gj_states} for v in not_gj_states}
        if collect_metrics:
            t0 = time.perf_counter()
        induced_sccs = _tarjan_sccs(not_gj_states, induced)
        if collect_metrics:
            metrics['induced_scc_time'] += time.perf_counter() - t0
            metrics['induced_scc_passes'] += 1
        for scc in induced_sccs:
            if not _is_cyclic_scc(scc, induced):
                continue
            if not (reachable & scc):
                continue
            # assumption_witness_sets[i] = {v in scc : v |= A_i}, reused
            # both to decide "every assumption has a witness state in
            # this SCC" AND (mp_check) to require the SAME circulation give
            # every one of them positive frequency -- see check_gr1's
            # matching Branch B comment and mscc_flow_feasibility's
            # docstring for why checking these separately is unsound.
            assumption_witness_sets = [
                {v for v in scc if eval_prop_formula(Ai, qks.logical_formulas.get(v, set()))}
                for Ai in spec.assumptions
            ]
            if not all(bool(W) for W in assumption_witness_sets):
                continue
            if collect_metrics:
                metrics['candidate_sccs_checked'] += 1
            mp_result = mp_check(scc, assumption_witness_sets)
            if mp_result.get('feasible'):
                return finish(True, 'guarantee_fails', scc, Gj, mp_result)

    return finish(False, None, None, None)


def check_gr1_violation_specification(qks: QuantitativeKripkeStructure, formula_text: str,
                                       mp_constraint_text: Optional[str] = None,
                                       processor: Optional[LTLimProcessor] = None,
                                       collect_metrics: bool = False) -> Dict:
    """Top-level counterexample-mode entry point, mirroring
    check_gr1_specification exactly except that it calls
    check_gr1_violation instead of check_gr1. formula_text must still be
    the GR(1) recurrence-fragment implication ITSELF, never its negation
    as text -- negating it is what this function computes algorithmically
    (see check_gr1_violation's docstring for why the negation generally
    falls outside the fragment parse_gr1 accepts, and how this is still
    decided directly despite that)."""
    t0 = time.perf_counter() if collect_metrics else None
    spec = parse_gr1(formula_text, processor)

    mp_bounds = None
    if mp_constraint_text:
        mp_bounds = extract_supported_fragment(mp_constraint_text)
        if mp_bounds is None:
            raise GR1SpecificationError(
                f"GR(1) specification error: mean-payoff constraint "
                f"{mp_constraint_text!r} is not a supported LimInfAvg(var)>=c "
                f"conjunction."
            )
    parse_time = (time.perf_counter() - t0) if collect_metrics else None

    result = check_gr1_violation(qks, spec, mp_bounds, collect_metrics=collect_metrics)
    result['spec'] = spec
    result['mp_bounds'] = mp_bounds
    result['temporal_mode'] = TemporalMode.GR1.value
    result['temporal_backend'] = 'gr1-direct-violation'
    if collect_metrics:
        result['instrumentation']['parse_time'] = parse_time
        result['instrumentation']['num_assumptions'] = len(spec.assumptions)
        result['instrumentation']['num_guarantees'] = len(spec.guarantees)
    return result


def check_gr1_specification(qks: QuantitativeKripkeStructure, formula_text: str,
                             mp_constraint_text: Optional[str] = None,
                             processor: Optional[LTLimProcessor] = None,
                             collect_metrics: bool = False) -> Dict:
    """Top-level GR(1)-mode entry point: parse+validate formula_text
    (raises GR1SpecificationError for anything outside the supported
    fragment), optionally parse mp_constraint_text as a separate
    LimInfAvg(var)>=c conjunction (reusing flow_lp.extract_supported_fragment
    -- the SAME parser the LTL+flow-LP fast path uses -- kept as a string
    separate from formula_text rather than one combined grammar, matching
    how the rest of this pipeline already separates chi (limit-average)
    from xi (LTL) once detached), then runs check_gr1.

    Adds 'temporal_mode'/'temporal_backend' to the result dict for
    instrumentation/logging (see main.py's --temporal-mode).

    `collect_metrics`, if True, adds/extends result['instrumentation']
    with 'parse_time' (formula + mp-constraint parsing/validation),
    'num_assumptions', 'num_guarantees' on top of what check_gr1 already
    records -- see check_gr1's docstring. Default False: identical result
    shape to before this parameter existed.
    """
    t0 = time.perf_counter() if collect_metrics else None
    spec = parse_gr1(formula_text, processor)

    mp_bounds = None
    if mp_constraint_text:
        mp_bounds = extract_supported_fragment(mp_constraint_text)
        if mp_bounds is None:
            raise GR1SpecificationError(
                f"GR(1) specification error: mean-payoff constraint "
                f"{mp_constraint_text!r} is not a supported LimInfAvg(var)>=c "
                f"conjunction."
            )
    parse_time = (time.perf_counter() - t0) if collect_metrics else None

    result = check_gr1(qks, spec, mp_bounds, collect_metrics=collect_metrics)
    result['spec'] = spec
    result['mp_bounds'] = mp_bounds
    result['temporal_mode'] = TemporalMode.GR1.value
    result['temporal_backend'] = 'gr1-direct'
    if collect_metrics:
        result['instrumentation']['parse_time'] = parse_time
        result['instrumentation']['num_assumptions'] = len(spec.assumptions)
        result['instrumentation']['num_guarantees'] = len(spec.guarantees)
    return result
