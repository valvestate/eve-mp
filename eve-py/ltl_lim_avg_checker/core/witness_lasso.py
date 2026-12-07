# -*- coding: utf-8 -*-
"""Witness export for the checker subprocess (CAV 2027 review item 11).

Read-only post-processing of results the checker already computed: the
lasso period built by exact_feasibility.build_lasso_witness (an Euler
circuit inside one MSCC/SCC, with no prefix) and its validate_lasso
result. This module adds a shortest prefix from the initial state to the
period, rotates the period to start where the prefix arrives, and
serialises everything as JSON. It is only called when main.py is given
--witness-out, and never changes a verdict.

Lasso convention used throughout: `prefix` = states visited before the
loop (possibly empty), `period` = states repeated forever, so the run is
prefix . period^omega, with an edge prefix[-1] -> period[0] (or init ==
period[0] when the prefix is empty) and period[-1] -> period[0].
"""
from fractions import Fraction
from typing import Dict, Hashable, Iterable, List, Sequence, Set, Tuple


def _shortest_path(sources: Iterable[Hashable], targets: Set[Hashable], transitions) -> List[Hashable]:
    sources = list(sources)
    for s in sources:
        if s in targets:
            return [s]
    parent = {s: None for s in sources}
    queue = list(sources)
    head = 0
    while head < len(queue):
        v = queue[head]
        head += 1
        for w in sorted(transitions.get(v, ()), key=repr):
            if w in parent:
                continue
            parent[w] = v
            if w in targets:
                path = [w]
                while parent[path[-1]] is not None:
                    path.append(parent[path[-1]])
                return path[::-1]
            queue.append(w)
    raise ValueError("witness export: lasso period is not reachable from the initial state")


def full_lasso(lasso_witness, init_states: Iterable[Hashable], transitions) -> Tuple[list, list]:
    """(prefix, period) from a LassoWitness whose period_states is a closed
    walk [v0, ..., v0]."""
    closed = list(lasso_witness.period_states)
    cycle = closed[:-1] if len(closed) > 1 and closed[0] == closed[-1] else closed
    if not cycle:
        raise ValueError("witness export: empty period")
    path = _shortest_path(init_states, set(cycle), transitions)
    entry = path[-1]
    k = cycle.index(entry)
    period = cycle[k:] + cycle[:k]
    return path[:-1], period


def _frac(v) -> str:
    return str(Fraction(v)) if not isinstance(v, str) else v


def validation_json(validation) -> Dict:
    if not validation:
        return None
    out = {}
    for k, v in validation.items():
        if k == 'mean_payoff':
            out[k] = {var: _frac(x) for var, x in v.items()}
        else:
            out[k] = v
    return out


def _check_closed(seq_prefix: Sequence, period: Sequence, transitions) -> bool:
    run = list(seq_prefix) + list(period) + [period[0]]
    return all(b in transitions.get(a, ()) for a, b in zip(run, run[1:]))


def ltl_payload(results, formula: str) -> Dict:
    """Witness from verify_single's `results` (list of (chi, xi, product,
    phase1_result)): the first feasible flow-LP MSCC of the first
    satisfiable disjunct. States are reported as (QKS state, NBW state)."""
    for d_index, (chi, xi, product, result) in enumerate(results):
        if not result.get('limit_avg_satisfiable'):
            continue
        for m_index, p3 in enumerate(result.get('phase3_results', [])):
            if not p3.get('feasible') or p3.get('lasso_witness') is None:
                continue
            prefix, period = full_lasso(p3['lasso_witness'], sorted(product.initial_states, key=repr),
                                        product.transitions)

            def enc(ps):
                k_state, b_state = ps
                return {'qks_state': k_state, 'nbw_state': getattr(b_state, 'name', str(b_state)),
                        'accepting': ps in product.accepting_states}

            return {
                'mode': 'ltl',
                'formula_checked': formula,
                'disjunct_index': d_index,
                'chi': chi,
                'xi': xi,
                'mscc_index': m_index,
                'prefix': [enc(s) for s in prefix],
                'period': [enc(s) for s in period],
                'temporal_justification': {
                    'kind': 'buchi_accepting_state_in_period',
                    'period_visits_accepting_product_state': any(s in product.accepting_states for s in period),
                    'accepting_period_positions': [i for i, s in enumerate(period)
                                                   if s in product.accepting_states],
                },
                'is_path_in_product': _check_closed(prefix, period, product.transitions),
                'validate_lasso': validation_json(p3.get('lasso_validation')),
            }
    return {'mode': 'ltl', 'formula_checked': formula, 'error': 'no feasible MSCC with a lasso witness found'}


def gr1_payload(result, qks, formula: str, render, check: str) -> Dict:
    """Witness from check_gr1(_violation)_specification's result. `check`
    is 'satisfy' or 'violate'. States are QKS state names."""
    from .gr1_checker import eval_prop_formula  # local import: avoid a cycle at import time

    found = result.get('satisfiable') if check == 'satisfy' else result.get('violated')
    out = {'mode': 'gr1', 'check': check, 'formula_checked': formula, 'branch': result.get('branch')}
    if not found:
        out['error'] = 'no witness: verdict has none'
        return out
    lasso = result.get('lasso_witness')
    if lasso is None:
        out['error'] = 'checker returned no lasso (no flow-feasibility call was needed)'
        return out
    transitions: Dict[str, Set[str]] = {}
    for src, dst in qks.edges:
        transitions.setdefault(src, set()).add(dst)
    prefix, period = full_lasso(lasso, [qks.init_state], transitions)
    labels = {s: qks.logical_formulas.get(s, set()) for s in list(prefix) + list(period)}
    spec = result['spec']
    just = {}
    if result.get('branch') == 'guarantees_recur':
        just['kind'] = 'all_guarantees_visited_in_period'
        just['guarantees'] = [
            {'guarantee': render(g), 'period_positions': [i for i, s in enumerate(period)
                                                         if eval_prop_formula(g, labels[s])]}
            for g in spec.guarantees
        ]
        just['ok'] = all(j['period_positions'] for j in just['guarantees'])
    elif result.get('branch') == 'assumption_violated':
        a = result['violated_assumption']
        just['kind'] = 'assumption_avoided_in_period'
        just['assumption'] = render(a)
        just['period_positions_satisfying_assumption'] = [i for i, s in enumerate(period)
                                                          if eval_prop_formula(a, labels[s])]
        just['ok'] = not just['period_positions_satisfying_assumption']
    elif result.get('branch') == 'guarantee_fails':
        g = result['failing_guarantee']
        just['kind'] = 'guarantee_avoided_and_assumptions_visited_in_period'
        just['failing_guarantee'] = render(g)
        just['period_positions_satisfying_guarantee'] = [i for i, s in enumerate(period)
                                                         if eval_prop_formula(g, labels[s])]
        just['assumptions'] = [
            {'assumption': render(a), 'period_positions': [i for i, s in enumerate(period)
                                                          if eval_prop_formula(a, labels[s])]}
            for a in spec.assumptions
        ]
        just['ok'] = (not just['period_positions_satisfying_guarantee']
                      and all(j['period_positions'] for j in just['assumptions']))
    out.update({
        'prefix': [{'qks_state': s} for s in prefix],
        'period': [{'qks_state': s} for s in period],
        'temporal_justification': just,
        'is_path_in_qks': _check_closed(prefix, period, transitions),
        'validate_lasso': validation_json(result.get('lasso_validation')),
    })
    return out
