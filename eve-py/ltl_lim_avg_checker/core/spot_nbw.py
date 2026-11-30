# -*- coding: utf-8 -*-
'Local (non-WSL) LTL -> NBW backend for ltllim_parser.py\'s WSLSpotConverter.\n\nWSLSpotConverter.ltl_to_nbw() used to shell out to `wsl python3\n/home/artifact-user/ltl_to_nbw.py "<formula>"` -- a script on the original\nauthor\'s Windows/WSL machine that does not exist in this environment.\nThis module replaces it with a direct, local Spot call, returning the\nsame {\'success\', \'hoa_format\', \'states\', \'edges\', \'acceptance\',\n\'is_deterministic\', \'formula_used\'} dict WSLSpotConverter.ltl_to_nbw()\nalways returned, so nothing downstream of it (NBW._from_hoa, ProductAutomaton)\nneeds to change its call sites.\n\nThe \'hoa_format\' text is NOT real HOA -- NBW._from_hoa() is a hand-rolled\nreader that only understands single-character-per-AP positional transition\nlabels (\'1\'/\'0\'/other), not Spot\'s actual boolean-formula edge conditions\n(e.g. \'[0&!1]\'). So instead of emitting Spot\'s native to_str(\'hoa\'), each\nedge\'s Boolean condition is expanded into explicit per-AP minterms here\n(same technique as spot_backend.py\'s relevant_words()/letter_bdd()) and\none transition line is written per minterm, fully specifying every AP as\nrequired-true (\'1\') or required-false (\'0\') -- never left ambiguous.'




















import itertools
import time

import buddy
import spot


def ltl_to_nbw_spot(ltl_formula):
    """Translate ltl_formula to a state-based Buchi automaton and render
    it as the minterm-labelled pseudo-HOA text NBW._from_hoa() expects.

    The returned dict always carries a 'translation_time' key (seconds
    spent in spot.formula(...).translate(...) alone, excluding the
    minterm-expansion/HOA-rendering below it) -- purely additive, for
    benchmarking; no existing caller reads or depends on this key."""
    t0 = time.perf_counter()
    try:
        f = spot.formula(ltl_formula)
        aut = f.translate('Buchi', 'SBAcc')
    except Exception as e:
        return {'success': False, 'error': str(e), 'translation_time': time.perf_counter() - t0}
    translation_time = time.perf_counter() - t0

    aps = [str(a) for a in aut.ap()]
    n = aut.num_states()
    init = aut.get_init_state_number()

    d = aut.get_dict()
    varnum = {name: d.varnum(spot.formula(name)) for name in aps}
    assignments = list(itertools.product([True, False], repeat=len(aps)))

    def assignment_bdd(assignment):
        b = buddy.bddtrue
        for name, is_true in zip(aps, assignment):
            lit = buddy.bdd_ithvar(varnum[name]) if is_true else buddy.bdd_nithvar(varnum[name])
            b = buddy.bdd_and(b, lit)
        return b

    lines = [
        'HOA: v1',
        'States: %d' % n,
        'Start: %d' % init,
        'AP: %d %s' % (len(aps), ' '.join('"%s"' % a for a in aps)),
        'Acceptance: 1 Inf(0)',
        '--BODY--',
    ]

    edge_count = 0
    for s in range(n):
        out_edges = list(aut.out(s))
        header = 'State: %d' % s
        if aut.state_is_accepting(s):
            header += ' {0}'
        lines.append(header)

        if not aps:
            for e in out_edges:
                lines.append('[t] %d' % e.dst)
                edge_count += 1
            continue

        for assignment in assignments:
            b = assignment_bdd(assignment)
            matches = [e for e in out_edges if buddy.bdd_and(e.cond, b) != buddy.bddfalse]
            if not matches:
                continue
            label = ''.join('1' if v else '0' for v in assignment)
            for e in matches:
                lines.append('[%s] %d' % (label, e.dst))
                edge_count += 1

    lines.append('--END--')

    return {
        'success': True,
        'hoa_format': '\n'.join(lines),
        'states': n,
        'edges': edge_count,
        'acceptance': str(aut.get_acceptance()),
        'is_deterministic': bool(aut.prop_universal().is_true()),
        'formula_used': str(f),
        'translation_time': translation_time,
    }
