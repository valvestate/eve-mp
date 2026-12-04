# -*- coding: utf-8 -*-
"""Arena-level witness export for eve_mp.py --witness-out (CAV 2027 review
item 11).

The checker subprocess (ltl_lim_avg_checker/main.py --witness-out, see
core/witness_lasso.py) reports a lasso over QKS states "s<i>" (GR(1) mode)
or over (QKS state, NBW state) product states (LTL mode). Each QKS state
"s<i>" is vertex i of the restricted arena G_z that mean_payoff.py built for
the z-vector being checked, and every G_z vertex is a copy of one arena
(lts) vertex. This module maps the lasso back to arena states and adds, per
step, the state's labels, the joint action taken (each player's
controlled-variable values), each player's reward, each player's exact mean
payoff over the period, and, per player, the largest punishment value
reachable by a unilateral deviation from the lasso (which must be <= z_i
for the outcome to be z-secure).

Opt-in only: mean_payoff.py calls build_record solely when a `witness`
dict was passed in, which eve_mp.py only does for --witness-out.
"""
import json
from fractions import Fraction
from typing import Dict, List, Optional


def _frac(x) -> Optional[str]:
    return None if x is None else str(Fraction(x))


def _true_vars(direction) -> frozenset:
    return frozenset(v for v in (direction or []) if v)


def build_record(*, checker_witness_path: str, query: str, verdict: bool, temporal_mode: str,
                 z_vector: Dict, punishments: Dict, lts, G_z, qks: Dict, game_spec,
                 get_valuation_from_label, get_state_payoff) -> Dict:
    with open(checker_witness_path) as f:
        cw = json.load(f)

    players = [(list(m[1])[0], set(m[2])) for m in game_spec.modules]
    record = {
        'query': query,
        'verdict': verdict,
        'temporal_mode': temporal_mode,
        'z': {p: _frac(v) for p, v in z_vector.items()},
        'checker_witness': {k: v for k, v in cw.items() if k not in ('prefix', 'period')},
    }
    if 'error' in cw or 'period' not in cw:
        record['error'] = cw.get('error', 'checker witness has no period')
        return record

    # G_z vertex i is a copy of exactly one lts vertex; match by label.
    lts_by_label = {}
    for v in lts.vs:
        lts_by_label.setdefault(str(v['label']), []).append(v.index)
    ambiguous_labels = sorted(k for k, idx in lts_by_label.items() if len(idx) > 1)

    def gz_index(qks_state: str) -> int:
        if not (qks_state.startswith('s') and qks_state[1:].isdigit()):
            raise ValueError(f'unexpected QKS state name {qks_state!r}')
        return int(qks_state[1:])

    def arena_index(gz_i: int) -> int:
        idx = lts_by_label[str(G_z.vs[gz_i]['label'])]
        return idx[0]

    def step_info(qks_state_entry):
        gi = gz_index(qks_state_entry['qks_state'])
        gv = G_z.vs[gi]
        ai = arena_index(gi)
        info = {
            'arena_state': gv['label'][0] if isinstance(gv['label'], tuple) else str(gv['label']),
            'arena_vertex': ai,
            'labels': get_valuation_from_label(gv['label']),
            'rewards': {p: _frac(get_state_payoff(p, gv)) for p, _ in players},
            'punishment_values': {p: _frac(punishments[p].get(ai)) for p, _ in players},
        }
        if 'nbw_state' in qks_state_entry:
            info['nbw_state'] = qks_state_entry['nbw_state']
            info['accepting'] = qks_state_entry['accepting']
        return gi, ai, info

    prefix = [step_info(s) for s in cw['prefix']]
    period = [step_info(s) for s in cw['period']]
    run = prefix + period + [period[0]]

    def chosen_action(gi_from, gi_to):
        """A secure G_z edge gi_from -> gi_to (G_z keeps only z-secure edges).
        Several joint actions may lead to the same next state; the first (by
        edge index) is reported and the number of alternatives recorded."""
        eids = [e.index for e in G_z.es.select(_source=gi_from, _target=gi_to)]
        if not eids:
            return None, 0
        return _true_vars(G_z.es[eids[0]]['direction']), len(eids)

    deviation = {p: {'max_value': None, 'at_step': None, 'deviation_target': None} for p, _ in players}
    steps = []
    for k, ((gi, ai, info), (gj, aj, _)) in enumerate(zip(run, run[1:])):
        action, n_alt = chosen_action(gi, gj)
        step = dict(info)
        step['section'] = 'prefix' if k < len(prefix) else 'period'
        if action is None:
            step['action_profile'] = None
            step['error'] = 'no G_z edge between consecutive witness states'
        else:
            step['action_profile'] = {p: {var: (var in action) for var in sorted(vs)} for p, vs in players}
            step['joint_actions_to_same_successor'] = n_alt
            # unilateral deviations from this joint action, in the full arena
            for p, vs in players:
                own = frozenset(x for x in action if x in vs)
                other = action - own
                for eid in lts.incident(ai, mode='out'):
                    e = lts.es[eid]
                    d = _true_vars(e['direction'])
                    if frozenset(x for x in d if x not in vs) != other or frozenset(x for x in d if x in vs) == own:
                        continue
                    val = punishments[p].get(e.target)
                    cur = deviation[p]['max_value']
                    if val is not None and (cur is None or val > cur):
                        deviation[p] = {'max_value': val, 'at_step': k,
                                        'deviation_target': lts.vs[e.target]['label'][0]}
        steps.append(step)

    L = len(period)
    mean_payoff = {}
    for p, _ in players:
        rewards = [Fraction(s['rewards'][p]) if s['rewards'][p] is not None else Fraction(0)
                   for s in steps[len(prefix):]]
        mean_payoff[p] = str(sum(rewards, Fraction(0)) / L)

    record.update({
        'prefix_length': len(prefix),
        'period_length': L,
        'steps': steps,
        'mean_payoff_over_period': mean_payoff,
        'payoff_meets_z': {p: Fraction(mean_payoff[p]) >= Fraction(z_vector[p]) for p, _ in players},
        'deviation_punishment': {
            p: {'max_value': _frac(d['max_value']), 'at_step': d['at_step'],
                'deviation_target': d['deviation_target'],
                'within_z': (d['max_value'] is None or d['max_value'] <= z_vector[p])}
            for p, d in deviation.items()
        },
        'initial_state_punishment': {p: _frac(punishments[p].get(run[0][1])) for p, _ in players},
        'ambiguous_arena_labels': ambiguous_labels,
        'validate_lasso': cw.get('validate_lasso'),
    })
    return record


def summary_lines(record: Dict) -> List[str]:
    """Short human-readable summary printed by eve_mp.py --witness-out."""
    if record.get('witness') is None and 'steps' not in record:
        return [f"Witness: none ({record.get('reason') or record.get('error')})"]
    lines = [f"Witness ({record['temporal_mode']}): prefix {record['prefix_length']} step(s), "
             f"period {record['period_length']} step(s)"]
    lines.append("  z = " + ", ".join(f"{p}={v}" for p, v in record['z'].items()))
    lines.append("  mean payoff over period = " +
                 ", ".join(f"{p}={v}" for p, v in record['mean_payoff_over_period'].items()))
    period = [s['arena_state'] for s in record['steps'] if s['section'] == 'period']
    lines.append("  period: " + " -> ".join(period) + " -> (repeat)")
    vl = record.get('validate_lasso') or {}
    lines.append(f"  validate_lasso: valid={vl.get('valid')}")
    tj = (record.get('checker_witness') or {}).get('temporal_justification') or {}
    if tj:
        lines.append(f"  temporal justification: {tj.get('kind')}")
    return lines
