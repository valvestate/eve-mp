#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent re-check of an eve_mp.py --witness-out file (review item 11).

Uses none of the solver's own checks. It reads the .rml text directly and:
  1. replays the lasso through the SRML modules' guarded commands (its own
     small interpreter, not srml2lts/arena2kripke): the first state must be
     produced by the environment's init commands, every step's
     environment successor must be produced by an enabled environment update
     command under (current labels + that step's action profile), the
     period must close (last step leads back to the first period state), and
     every player's chosen values must be produced by one of its commands;
  2. recomputes every player's reward per step from the `payoffs` block
     (first matching (player, proposition, value) entry, file order) and the
     exact mean payoff over the period;
  3. checks the `property` formula on the lasso word with Spot
     (spot.parse_word ... cycle{...}): it must hold for an E-Nash witness
     and fail for an A-Nash counterexample; for Non-Emptiness the property
     asked is `true` (the file's property is reported for information);
  4. optionally checks every player's mean payoff >= --min-payoff (an
     analytically known punishment value, e.g. 1/2 for ROBOT-CORRIDOR).

Exit 0 iff every check passes; prints a JSON report.
Usage: check_witness.py WITNESS.json MODEL.rml [--min-payoff 1/2]
"""
import argparse
import json
import re
import sys
from fractions import Fraction

import spot


def parse_rml(text):
    lines = [l.split('--', 1)[0].rstrip() for l in text.splitlines()]
    modules, payoffs, prop = [], [], None
    cur, section = None, None
    i = 0
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        m = re.match(r'module\s+(\w+)\s+controls\s+(.+)$', line)
        if m:
            cur = {'name': m.group(1), 'vars': [v.strip() for v in m.group(2).split(',')],
                   'init': [], 'update': []}
            modules.append(cur)
            section = None
            continue
        if line in ('init', 'update', 'goal'):
            section = line
            continue
        if line == 'payoffs':
            cur, section = None, 'payoffs'
            continue
        if line == 'property':
            cur, section = None, 'property'
            continue
        if section == 'payoffs':
            m = re.match(r'::\s*\(\s*(\w+)\s*,\s*(\w+)\s*,\s*(-?[\d/]+)\s*\)\s*;', line)
            if m:
                payoffs.append((m.group(1), m.group(2), Fraction(m.group(3))))
            continue
        if section == 'property':
            m = re.match(r'::\s*(.+?);\s*$', line)
            if m:
                prop = m.group(1)
            continue
        if cur is not None and section in ('init', 'update'):
            m = re.match(r'::\s*(.+?)\s*~>\s*(.+?);\s*$', line)
            if not m:
                raise ValueError(f'unparsed command line: {line!r}')
            assign = {}
            for a in m.group(2).split(','):
                v, val = a.split(':=')
                assign[v.strip().rstrip("'")] = {'true': True, 'false': False}[val.strip()]
            cur[section].append((m.group(1), assign))
    return modules, payoffs, prop


_GUARD_TOKEN = re.compile(r'\s*(\(|\)|!|\band\b|\bor\b|true|false|\w+)')


def eval_guard(guard, true_vars):
    py = []
    pos = 0
    while pos < len(guard):
        m = _GUARD_TOKEN.match(guard, pos)
        if not m:
            raise ValueError(f'cannot parse guard {guard!r}')
        t = m.group(1)
        pos = m.end()
        if t in ('(', ')'):
            py.append(t)
        elif t == '!':
            py.append(' not ')
        elif t in ('and', 'or'):
            py.append(f' {t} ')
        elif t == 'true':
            py.append(' True ')
        elif t == 'false':
            py.append(' False ')
        else:
            py.append(' True ' if t in true_vars else ' False ')
    return bool(eval(''.join(py), {'__builtins__': {}}, {}))


def to_spot(formula):
    f = formula.replace('[]', 'G').replace('<>', 'F')
    f = re.sub(r'\band\b', '&', f)
    f = re.sub(r'\bor\b', '|', f)
    f = re.sub(r'\bnot\b', '!', f)
    return spot.formula(f)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('witness')
    ap.add_argument('model')
    ap.add_argument('--min-payoff', default=None)
    args = ap.parse_args(argv)

    w = json.load(open(args.witness))
    modules, payoffs, prop = parse_rml(open(args.model).read())
    env = [m for m in modules if m['name'] == 'environment']
    players = [m for m in modules if m['name'] != 'environment']
    if len(env) != 1:
        raise ValueError('expected exactly one environment module')
    env = env[0]
    report = {'witness': args.witness, 'model': args.model, 'query': w.get('query'),
              'verdict': w.get('verdict'), 'checks': {}, 'problems': []}

    if 'steps' not in w:
        report['checks']['has_witness'] = False
        report['problems'].append(w.get('error') or w.get('reason') or 'no steps')
        print(json.dumps(report, indent=1))
        return 1

    steps = w['steps']
    prefix_len, L = w['prefix_length'], w['period_length']
    labels = [set(s['labels']) for s in steps]
    actions = []
    for s in steps:
        ap_ = s.get('action_profile')
        if ap_ is None:
            report['problems'].append('step without action profile')
            actions.append(set())
            continue
        actions.append({v for p in ap_.values() for v, val in p.items() if val})

    # 1. replay through the guarded commands
    def env_successors(cur_true, act_true):
        out = []
        for guard, assign in env['update']:
            if eval_guard(guard, cur_true | act_true):
                nxt = {v for v in env['vars'] if (assign[v] if v in assign else v in cur_true)}
                out.append(nxt)
        return out

    init_ok = any({v for v, val in a.items() if val} == labels[0]
                  for g, a in env['init'] if eval_guard(g, set()))
    report['checks']['initial_state_from_env_init'] = init_ok
    seq_ok = True
    for k in range(len(steps)):
        nxt_index = k + 1 if k + 1 < len(steps) else prefix_len  # last period step -> period[0]
        succ = env_successors(labels[k], actions[k])
        if labels[nxt_index] not in succ:
            seq_ok = False
            report['problems'].append(f'step {k}: successor {sorted(labels[nxt_index])} not produced by '
                                      f'environment update under action {sorted(actions[k])}')
    report['checks']['transitions_follow_env_update'] = seq_ok
    choice_ok = True
    for k, s in enumerate(steps):
        for p in players:
            chosen = s['action_profile'][p['name']] if s.get('action_profile') else None
            if chosen is None:
                choice_ok = False
                continue
            cmds = p['update'] + p['init']
            if not any(eval_guard(g, labels[k] | actions[k]) and
                       all(a.get(v, False) == chosen.get(v, False) for v in p['vars'])
                       for g, a in cmds):
                choice_ok = False
                report['problems'].append(f'step {k}: {p["name"]} choice {chosen} matches no command')
    report['checks']['player_choices_match_commands'] = choice_ok

    # 2. payoffs from the payoffs block
    def reward(player, labs):
        for pl, pr, val in payoffs:
            if pl == player and pr in labs:
                return val
        return None
    rewards_ok = True
    mp = {}
    for p in players:
        vals = []
        for k in range(prefix_len, prefix_len + L):
            r = reward(p['name'], labels[k])
            if r is None:
                rewards_ok = False
                report['problems'].append(f'no reward for {p["name"]} at period step {k}')
                r = Fraction(0)
            if str(r) != steps[k]['rewards'][p['name']]:
                rewards_ok = False
                report['problems'].append(f'reward mismatch {p["name"]} step {k}: {r} vs {steps[k]["rewards"][p["name"]]}')
            vals.append(r)
        mp[p['name']] = sum(vals, Fraction(0)) / L
    report['recomputed_mean_payoff'] = {k: str(v) for k, v in mp.items()}
    report['checks']['rewards_match_payoffs_block'] = rewards_ok
    report['checks']['mean_payoff_matches_export'] = all(
        str(mp[p]) == w['mean_payoff_over_period'][p] for p in mp)
    z = {p: Fraction(v) for p, v in w['z'].items()}
    report['checks']['mean_payoff_at_least_z'] = all(mp[p] >= z[p] for p in mp)
    if args.min_payoff is not None:
        bound = Fraction(args.min_payoff)
        report['checks'][f'mean_payoff_at_least_{args.min_payoff}'] = all(v >= bound for v in mp.values())

    # 3. the property on the lasso word, with Spot. Non-Emptiness asks about
    # the temporal property `true` (any equilibrium), so for query 'n' the
    # file's property is evaluated for information only and `true` is checked.
    if w.get('query') == 'n':
        report['file_property_holds_on_lasso_informational'] = None
        info_f = to_spot(prop)
        info_aut = spot.translate(info_f)
        report['file_property_spot'] = str(info_f)
        prop = 'true'
    f = to_spot(prop)
    aps = sorted(str(a) for a in spot.atomic_prop_collect(f))

    def word_text_for(formula):
        fa = sorted(str(a) for a in spot.atomic_prop_collect(formula))

        def let(labs):
            return '&'.join(a if a in labs else f'!{a}' for a in fa) if fa else 'true'
        p_ = [let(labels[k]) for k in range(prefix_len)]
        c_ = [let(labels[k]) for k in range(prefix_len, prefix_len + L)]
        return '; '.join(p_ + [f'cycle{{{"; ".join(c_)}}}'])

    def letter(labs):
        return '&'.join(a if a in labs else f'!{a}' for a in aps) if aps else 'true'
    pre = [letter(labels[k]) for k in range(prefix_len)]
    cyc = [letter(labels[k]) for k in range(prefix_len, prefix_len + L)]
    word_text = '; '.join(pre + [f'cycle{{{"; ".join(cyc)}}}'])
    aut = spot.translate(f)
    word = spot.parse_word(word_text, aut.get_dict())
    holds = aut.intersects(word.as_automaton())
    report['property_spot'] = str(f)
    report['property_holds_on_lasso'] = holds
    expect_holds = w.get('query') in ('e', 'n')
    report['checks']['property_as_expected'] = (holds == expect_holds)
    if w.get('query') == 'n':
        info_word = spot.parse_word(word_text_for(info_f), info_aut.get_dict())
        report['file_property_holds_on_lasso_informational'] = info_aut.intersects(info_word.as_automaton())

    ok = all(report['checks'].values()) and not report['problems']
    report['all_ok'] = ok
    print(json.dumps(report, indent=1))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
