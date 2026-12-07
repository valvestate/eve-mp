# -*- coding: utf-8 -*-
'Edge-flow LP ComponentCheck for the LimInfAvg(var) >= c conjunction\nfragment -- the exact fragment EVE\'s mean-payoff E/A-Nash path generates\n(mean_payoff.solve_e_nash_mp/solve_a_nash_mp\'s lim_avg_properties is\nalways "LimInfAvg(player) >= threshold" terms joined by \' && \', which\nLTLimProcessor.build_boolean_combination/tree_to_string renders as chi\nstrings shaped like "(LimInfAvg(p0) >= 2) ∧ (LimInfAvg(p1) >= 2)",\nor just "LimInfAvg(p0) >= 2" for a single assertion -- each literal\npossibly ¬-prefixed by the detachment step\'s truth-value substitution).\n\nDo not call mscc_flow_feasibility for any chi outside the exact fragment\nrecognised by extract_supported_fragment -- see its docstring for what\n"outside" means and why it fails closed (returns None => caller must\ndispatch to the legacy cycle-enumeration path) rather than silently\nmis-answering a formula it wasn\'t derived for (LimSupAvg, strict\ninequalities, <=, disjunctions, ... are all out of scope here).\n\nFairness / recurrence witnesses (CORRECTED -- see this fork\'s own\nfinite-memory-witness bugfix reports; the paragraph below describes the\nORIGINAL, now-superseded rationale for reference only): by default (no\n`required_witness_sets`) this module has NO notion of accepting states\nand adds no constraint tying flow to any particular vertex -- it answers\n"is `bounds` satisfiable by SOME circulation in this MSCC", nothing\nabout recurrence. Boker et al.\'s Lemma 4.1/4.2 splicing argument (insert\na finite cycle through the accepting state at vanishingly sparse\npositions {2^i}; LimInfAvg/LimSupAvg values are unchanged, but the Buchi\ncondition is now satisfied) is mathematically valid for GENERAL\nomega-regular witnesses, but is NOT realisable by any finite-memory /\nultimately-periodic (single-lasso) witness: the gaps between the sparse\ndetour\'s visits grow without bound, which no fixed-period repeating path\ncan encode. EVE-MP restricts to finite-memory witnesses throughout\n(both here and in core/gr1_checker.py\'s GR(1) checks), so relying on\nthat splicing argument to skip a positive-flow requirement on a\nRECURRING (GF) witness set is unsound regardless of whether there is one\nsuch set or several -- confirmed by this fix for core/ltllim_parser.py\'s\nown single-Buchi-acceptance-set fast path (_check_fair_computations_flow_lp),\nnot just GR(1)\'s multi-guarantee case. The one condition that genuinely\nneeds no such constraint is a PERSISTENCE (FG / "eventually stays\ninside") condition -- e.g. core/gr1_checker.py\'s Branch A -- which has\nno recurring set to visit at all: once the witness computation is\nconfined to states already satisfying the condition, it satisfies FG by\nconstruction, with nothing further to check here.\n\n`required_witness_sets` below is the opt-in constraint every RECURRING\ncondition (Buchi acceptance, GR(1) guarantees, GR(1) counterexample\nassumptions) must now pass; omitting it (the default) is only correct\nwhen the caller\'s condition has no recurrence requirement at all (e.g.\nBranch A) or is calling this function for MP-feasibility alone with no\ntemporal condition riding along.\n\nEXACT FINITE-MEMORY SEMANTICS (supersedes this docstring\'s own\n"Fairness" paragraph above, which is about POSITIVE FLOW on a witness\nset but says nothing about the flow\'s SUPPORT): a plain circulation LP\n(condition 1-4 in core/exact_feasibility.py\'s own docstring) can combine\nseveral disconnected cycles whose combined average meets every\nthreshold even though no single finite-memory computation realizes that\ncombination -- see core/exact_feasibility.py for the full argument and\ncore/test_exact_feasibility.py\'s disconnected-support regression for a\nconcrete instance this module used to get wrong. mscc_flow_feasibility\nbelow therefore no longer decides feasibility from the raw scipy LP\nresult directly: scipy/HiGHS is retained ONLY as a fast float64 hint at\nwhich support to try (via core.exact_feasibility.check_exact_feasibility\'s\nown `candidate_support` parameter) -- every returned \'feasible\' verdict\nis backed by that module\'s exact Z3 QF_LRA certification, including an\nexact strong-connectivity requirement on the positive-flow support, not\nby scipy\'s own float result.'

















































































import os
import re
import time
from fractions import Fraction
from typing import Dict, List, Optional, Sequence, Set, Tuple

import numpy as np
from scipy.optimize import linprog

from .exact_feasibility import build_lasso_witness, check_exact_feasibility, validate_lasso

# Review ablation switch (CAV 2027 review item 9). 'hybrid' (default, the
# paper's behaviour): SciPy/HiGHS proposes a candidate support, which Z3
# then tries to certify before any full search. 'smt-only': SciPy is never
# called and check_exact_feasibility gets candidate_support=None, so the
# exact connected-support search runs from the start. Verdicts are exact
# in both modes (the candidate is only a hint); only the work differs.
# The checker runs as a subprocess of eve_mp.py, so the mode reaches it via
# this environment variable (eve_mp.py --feasibility-mode sets it), read
# once at import. An unknown value fails loudly at import.
FEASIBILITY_MODES = ('hybrid', 'smt-only')
FEASIBILITY_MODE_ENV = 'EVE_MP_FEASIBILITY_MODE'
DEFAULT_FEASIBILITY_MODE = os.environ.get(FEASIBILITY_MODE_ENV, 'hybrid')
if DEFAULT_FEASIBILITY_MODE not in FEASIBILITY_MODES:
    raise ValueError(f"{FEASIBILITY_MODE_ENV}={DEFAULT_FEASIBILITY_MODE!r}: expected one of {FEASIBILITY_MODES}")

_FRAGMENT_LITERAL_RE = re.compile(
    r'(?P<neg>¬)?\(?\s*Lim(?P<kind>Inf|Sup)Avg\((?P<var>[a-zA-Z_][a-zA-Z0-9_]*)\)\s*'
    r'(?P<op>>=|<=|>|<)\s*(?P<val>-?\d+(?:\.\d+|/\d+)?)\s*\)?'
)

_NEGATED_OP = {'>=': '<', '<=': '>', '>': '<=', '<': '>='}


def extract_supported_fragment(chi: str) -> Optional[List[Tuple[str, Fraction]]]:
    """[(var, c), ...] if chi is EXACTLY a conjunction (possibly a single
    literal; each literal possibly ¬-prefixed per the detachment step) of
    LimInfAvg(var) >= c literals, after folding any leading ¬ into the
    comparison operator via De Morgan (matching local_lp._parse_conjunction's
    own convention). Returns None -- meaning "not this fragment, dispatch
    to the legacy cycle-enumeration ComponentCheck" -- for anything else:
    LimSupAvg anywhere, any effective operator other than >=, or a chi
    string that literal-matching does not fully account for. That last
    check is deliberately conservative: an unrecognised chunk of syntax
    (a disjunction, a comparison this regex doesn't know about, ...) must
    never be silently ignored and treated as trivially satisfied.

    chi == "T" is LTLimProcessor.build_boolean_combination's own encoding
    of "no limit-average assertions at all" when there IS at least one
    detached assertion elsewhere in the disjunction (build_boolean_
    combination's own empty-`assertions` guard); chi == "true" is
    process_formula_negation's OWN separate encoding of the same trivial
    fact when the formula has NO limit-average assertions anywhere at all
    (its early-return single-disjunct case, `[("true", formula_phi)]`) --
    two different call sites spelling the identical "empty conjunction"
    value differently. Both are the trivial empty conjunction, always
    supported, with an empty bounds list.

    c is an exact fractions.Fraction: Fraction(str) parses integer,
    decimal, and p/q literals exactly (no float() intermediate), matching
    mean_payoff.format_threshold_exact's output on the other end of this
    pipeline (str(Fraction(1, 2)) == "1/2", round-trips exactly back to
    Fraction(1, 2) here). See mscc_flow_feasibility for where (and why)
    this eventually narrows to float, at the scipy.optimize.linprog
    boundary.
    """
    if chi.strip() in ("T", "true"):
        return []

    bounds = []
    spans = []
    for m in _FRAGMENT_LITERAL_RE.finditer(chi):
        spans.append((m.start(), m.end()))
        op = m.group('op')
        if m.group('neg'):
            op = _NEGATED_OP[op]
        if m.group('kind') != 'Inf' or op != '>=':
            return None
        bounds.append((m.group('var'), Fraction(m.group('val'))))

    if not bounds:
        return None

    pos = 0
    remainder_chunks = []
    for start, end in spans:
        remainder_chunks.append(chi[pos:start])
        pos = end
    remainder_chunks.append(chi[pos:])
    remainder = ''.join(remainder_chunks)
    if any(c not in ' \t\n∧()' for c in remainder):
        return None

    return bounds


def mscc_flow_feasibility(product, mscc, bounds: List[Tuple[str, Fraction]],
                           required_witness_sets: Optional[List[Set]] = None,
                           feasibility_mode: Optional[str] = None,
                           call_stats: Optional[List[Dict]] = None) -> Dict:
    'ComponentCheck(M, chi) for chi = conjunction of `bounds`, each\n    (var, c) meaning LimInfAvg(var) >= c.\n\n    HISTORICAL (describes the ORIGINAL single-LP formulation; superseded\n    by the "EXACT FINITE-MEMORY SEMANTICS" paragraph further down and by\n    core/exact_feasibility.py -- kept for the shared vocabulary\n    (conservation/normalization/bounds/witness-set rows) it still\n    accurately describes, just no longer as the thing that decides\n    feasibility):\n\n        x_e >= 0                                       for every edge e in M\n        sum_e x_e == 1\n        sum_{e into v} x_e == sum_{e out of v} x_e      for every v in M\n        sum_e x_e * weight_var(source(e)) >= c          for every (var, c) in bounds\n\n    weight_var(source(e)) is read via product.get_numeric_valuation(u)\n    for edge e=(u,v) -- the SAME per-source-state attribution\n    ProductAutomaton.compute_cycle_values (the legacy path) uses: a\n    state\'s numeric value is charged to its one outgoing edge along any\n    cycle it appears in. Using the checker\'s own accessor (rather than\n    re-deriving the state-to-value lookup here) keeps this consistent\n    with the legacy path\'s weight convention by construction.\n\n    `product` only needs .transitions (dict: state -> set of successor\n    states) and .get_numeric_valuation(state) -- both already provided\n    by ProductAutomaton, so this works unmodified against real product\n    automata and against hand-built stand-ins used in tests.\n\n    `required_witness_sets`, if given, is a list of state sets\n    W_1, ..., W_k (each a subset of `mscc`; every current caller only\n    passes nonempty ones, having already confirmed each W_r intersects\n    `mscc` -- see check_gr1\'s guarantees_ok pre-filter and\n    check_gr1_violation\'s assumption-witness pre-filter). Feasibility\n    then additionally requires the SAME circulation that satisfies\n    `bounds` to also assign STRICTLY POSITIVE total outgoing flow to\n    every W_r -- added as one extra decision variable t >= 0 and one\n    extra constraint per W_r:\n\n        sum_{e : src(e) in W_r} x_e >= t     for every r\n        maximize t\n\n    accepted (when required_witness_sets is given) iff the LP is\n    feasible AND the optimal t* > 0. See this module\'s docstring\n    ("Fairness" paragraph) for why this differs from the module\'s\n    original single-condition rationale: a shared, ultimately-periodic\n    (finite-memory) witness cannot realise "vanishing but infinitely\n    often" visits to several DIFFERENT sets the way a single accepting\n    state\'s splicing argument can -- flow-decomposing a circulation with\n    x_e > 0 support on every W_r into a periodic repetition schedule of\n    its constituent simple cycles gives every W_r bounded-below (not\n    density-zero) positive frequency, which is exactly the periodic\n    witness EVE-MP\'s finite-memory semantics requires.\n\n    Feasibility itself is no longer decided by this scipy LP: see this\n    module\'s docstring ("EXACT FINITE-MEMORY SEMANTICS") and\n    core/exact_feasibility.py. scipy/HiGHS is used only by\n    `_scipy_candidate_support` below, purely to propose a likely\n    positive-flow support cheaply; the actual verdict -- including the\n    positive-support strong-connectivity requirement -- always comes\n    from core.exact_feasibility.check_exact_feasibility\'s exact Z3\n    QF_LRA certification. `witness_t` accordingly no longer reports a\n    maximized slack value (that notion belonged to the old single-LP\n    formulation); it is 1.0 when the exact witness certifies every\n    required set met the (now exact, Boolean) recurrence condition, 0.0\n    otherwise -- callers only ever compared it to 0.0.'
































































































    # `feasibility_mode` (None = DEFAULT_FEASIBILITY_MODE, i.e. 'hybrid'
    # unless EVE_MP_FEASIBILITY_MODE says otherwise) and `call_stats` (None =
    # no instrumentation) are review-ablation additions -- see
    # FEASIBILITY_MODES above. With both at their defaults this function
    # does exactly what it did before they existed.
    mode = feasibility_mode or DEFAULT_FEASIBILITY_MODE
    if mode not in FEASIBILITY_MODES:
        raise ValueError(f"feasibility_mode={mode!r}: expected one of {FEASIBILITY_MODES}")
    stats = None
    if call_stats is not None:
        t_call = time.perf_counter()
        stats = {'mode': mode, 'mscc_states': len(mscc), 'edges': 0, 'candidate_proposed': False,
                 'lp_time_s': 0.0, 'feasible': False}
        call_stats.append(stats)

    states = list(mscc)
    index = {s: i for i, s in enumerate(states)}

    edges = []
    for u in states:
        for v in product.transitions.get(u, ()):
            if v in index:
                edges.append((u, v))

    if not edges:
        if stats is not None:
            stats.update(fixed_support_result='skipped', fixed_support_method=None, fixed_support_time_s=0.0,
                         full_search_ran=False, full_search_result=None, full_search_time_s=0.0,
                         total_time_s=time.perf_counter() - t_call)
        return {'success': True, 'feasible': False}

    weight_cache = {u: product.get_numeric_valuation(u) for u in states}

    def edge_weight(e):
        u, _v = e
        return weight_cache[u]

    if mode == 'smt-only':
        candidate_support = None
    elif stats is None:
        candidate_support = _scipy_candidate_support(states, edges, index, weight_cache, bounds, required_witness_sets)
    else:
        t0 = time.perf_counter()
        candidate_support = _scipy_candidate_support(states, edges, index, weight_cache, bounds, required_witness_sets)
        stats['lp_time_s'] = time.perf_counter() - t0
        stats['candidate_proposed'] = candidate_support is not None
        stats['candidate_edges'] = len(candidate_support) if candidate_support is not None else None

    exact_result = check_exact_feasibility(
        states, edges, edge_weight, bounds,
        required_witness_sets=required_witness_sets,
        candidate_support=candidate_support,
        stats=stats,
    )
    if stats is not None:
        stats['edges'] = len(edges)
        stats['feasible'] = exact_result.feasible
        stats['method'] = exact_result.method
        stats['feasibility_time_s'] = time.perf_counter() - t_call

    if not exact_result.feasible:
        if stats is not None:
            stats['total_time_s'] = stats['feasibility_time_s']
        out = {'success': True, 'feasible': False}
        if required_witness_sets:
            out['witness_t'] = 0.0
        return out

    result_point = {var: float(val) for var, val in exact_result.value_point.items()}
    weights_list = [float(exact_result.flow.get(e, Fraction(0))) for e in edges]

                                                               
    # `exact_result` -- the exact, Fraction-valued ExactFeasibilityResult
    # -- NEVER from `result_point`/`weights_list` above (those are the
    # float-narrowed compatibility view existing callers already expect).
    # Every feasible verdict from check_exact_feasibility already IS an
    # exact SAT result, so a witness can always be built and
    # independently re-validated right here, once, for every caller of
    # this function (LTL flow-LP fast path and GR(1)'s mp_ok alike) to
    # retain instead of re-deriving.
    lasso_witness = build_lasso_witness(exact_result)
    lasso_validation = validate_lasso(lasso_witness, edge_weight, bounds, required_witness_sets)

    out = {
        'success': True,
        'feasible': True,
        'result_point': result_point,
        'weights': weights_list,
        'edges': edges,
        'exact_result': exact_result,
        'lasso_witness': lasso_witness,
        'lasso_validation': lasso_validation,
    }
    if required_witness_sets:
        out['witness_t'] = 1.0
    if stats is not None:
        stats['lasso_valid'] = bool(lasso_validation.get('valid'))
        stats['total_time_s'] = time.perf_counter() - t_call
    return out


def _scipy_candidate_support(states, edges, index, weight_cache, bounds: Sequence[Tuple[str, Fraction]],
                              required_witness_sets: Optional[Sequence[Set]], tol: float = 1e-7):
    """Fast, NON-authoritative candidate: solves the float64 LP relaxation
    (optionally with a witness-maximizing `t`, same construction this
    function used to decide feasibility with directly before the exact
    checker existed) via scipy/HiGHS, and returns the edges whose
    solution value exceeds `tol` as a proposed support -- or None if
    scipy itself found no solution. See check_exact_feasibility's own
    docstring: this candidate is only ever tried first as a performance
    shortcut (exact fixed-support certification); a wrong, infeasible, or
    disconnected proposal here just falls through to the full exact
    search, it can never manufacture a YES or a NO by itself, and this
    function itself never returns a verdict -- only a hint."""
    n_states = len(states)
    n_edges = len(edges)
    has_witness = bool(required_witness_sets)
    t_index = n_edges
    n_vars = n_edges + (1 if has_witness else 0)

    A_eq = np.zeros((n_states + 1, n_vars))
    for j, (u, v) in enumerate(edges):
        A_eq[index[u], j] -= 1.0
        A_eq[index[v], j] += 1.0
    A_eq[n_states, :n_edges] = 1.0
    b_eq = np.zeros(n_states + 1)
    b_eq[n_states] = 1.0

    A_ub, b_ub = [], []
    for var, c in bounds:
        row = [-weight_cache[u].get(var, 0.0) for (u, _v) in edges]
        if has_witness:
            row.append(0.0)
        A_ub.append(row)
        b_ub.append(-float(c))

    if has_witness:
        for W in required_witness_sets:
            row = [(-1.0 if u in W else 0.0) for (u, _v) in edges]
            row.append(1.0)
            A_ub.append(row)
            b_ub.append(0.0)

    c_obj = np.zeros(n_vars)
    if has_witness:
        c_obj[t_index] = -1.0

    try:
        result = linprog(
            c=c_obj,
            A_ub=(np.array(A_ub) if A_ub else None),
            b_ub=(np.array(b_ub) if b_ub else None),
            A_eq=A_eq,
            b_eq=b_eq,
            bounds=[(0, None)] * n_vars,
            method='highs',
        )
    except Exception:
        return None

    if not result.success:
        return None

    if has_witness and not (float(result.x[t_index]) > 0.0):
        return None

    x = result.x[:n_edges]
    return [e for e, xv in zip(edges, x) if xv > tol]
