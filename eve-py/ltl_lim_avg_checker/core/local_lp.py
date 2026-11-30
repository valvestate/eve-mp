# -*- coding: utf-8 -*-
"Local (non-WSL/non-Z3) replacement for WSLZ3Solver.check_feasibility().\n\nPhase 3 of ltllim_parser._check_fair_computations() asks: does the convex\nhull of a fair MSCC's simple-cycle mean-payoff vectors intersect the\nregion defined by chi (a conjunction of possibly-negated LimInfAvg/\nLimSupAvg(var) {>=,<=,>,<} value literals -- guaranteed by\nbuild_boolean_combination()'s construction, never a disjunction at this\npoint)? That is a linear feasibility problem: find convex-combination\nweights w_i >= 0, sum(w_i) = 1, such that point = sum(w_i * vector_i)\nsatisfies every literal in chi. This was previously answered by shelling\nout to a Z3 script over WSL, which is not available in this environment;\nscipy.optimize.linprog (already a dependency for ConvexHull elsewhere in\nthis module) solves the same LP locally."






























import re
from fractions import Fraction

import numpy as np
from scipy.optimize import linprog

_LITERAL_RE = re.compile(
    r'(?P<neg>¬)?\(?\s*Lim(?:Inf|Sup)Avg\((?P<var>[a-zA-Z_][a-zA-Z0-9_]*)\)\s*'
    r'(?P<op>>=|<=|>|<)\s*(?P<val>-?\d+(?:\.\d+|/\d+)?)\s*\)?'
)

_NEGATED_OP = {'>=': '<', '<=': '>', '>': '<=', '<': '>='}

_EPS = 1e-6


def _parse_conjunction(formula):
    """Parse a chi string like '(\xacLimInfAvg(alice) < 0) ∧ (\xacLimInfAvg(bob) < 1/2)'
    into a list of (var, op, value) bounds, with any leading \xac negation
    already folded into the operator (De Morgan on a single comparison).
    value is an exact fractions.Fraction -- Fraction(str) parses integer
    ("2"), decimal ("0.5" -> Fraction(1,2) exactly, no binary-float
    rounding), and p/q ("1/2", "-3/4") literals natively and exactly, so
    no float() conversion happens here. The exact value is only narrowed
    to float() in check_feasibility below, at the point scipy.optimize.linprog
    itself requires a float64 array -- see that function's docstring."""
    bounds = []
    for m in _LITERAL_RE.finditer(formula):
        var = m.group('var')
        op = m.group('op')
        val = Fraction(m.group('val'))
        if m.group('neg'):
            op = _NEGATED_OP[op]
        bounds.append((var, op, val))
    return bounds


def check_feasibility(cycle_vectors, variables, limit_avg_formula):
    """cycle_vectors: list of {var: float} mean-payoff vectors (vertices of
    the region reachable by convex combination). variables: list of var
    names. limit_avg_formula: chi, see _parse_conjunction. Returns a dict
    matching WSLZ3Solver.check_feasibility()'s contract:
    {'success', 'feasible', 'result_point', 'weights'} or
    {'success': False, 'error'}.

    Threshold values (`val` from _parse_conjunction) are exact Fraction
    up to this point; they are narrowed to float() only right here, when
    building the A_ub/b_ub arrays scipy.optimize.linprog requires (it
    needs float64, not exact rationals). cycle_vectors' own entries are
    already float (see ProductAutomaton.compute_cycle_values), so this is
    the single, documented float boundary for this LP -- not a place
    where a threshold like 1/2 loses precision beyond what float64
    already represents exactly for that particular value."""
    try:
        bounds = _parse_conjunction(limit_avg_formula)
    except Exception as e:
        return {'success': False, 'error': 'failed to parse chi: %r (%s)' % (limit_avg_formula, e)}

    k = len(cycle_vectors)
    if k == 0:
        return {'success': True, 'feasible': False}

    var_list = list(variables)
    # matrix[i][j] = value of var_list[j] under cycle_vectors[i]
    matrix = np.array([[vec.get(v, 0.0) for v in var_list] for vec in cycle_vectors])

    A_ub, b_ub = [], []
    for (var, op, val) in bounds:
        if var not in var_list:
            continue
        val = float(val)
        col = matrix[:, var_list.index(var)]
        if op == '<=':
            A_ub.append(col); b_ub.append(val)
        elif op == '<':
            A_ub.append(col); b_ub.append(val - _EPS)
        elif op == '>=':
            A_ub.append(-col); b_ub.append(-val)
        elif op == '>':
            A_ub.append(-col); b_ub.append(-(val + _EPS))

    A_eq = [np.ones(k)]
    b_eq = [1.0]

    result = linprog(
        c=np.zeros(k),
        A_ub=(np.array(A_ub) if A_ub else None),
        b_ub=(np.array(b_ub) if b_ub else None),
        A_eq=A_eq,
        b_eq=b_eq,
        bounds=[(0, 1)] * k,
        method='highs',
    )

    if not result.success:
        return {'success': True, 'feasible': False}

    weights = result.x
    point = {v: float(matrix[:, j] @ weights) for j, v in enumerate(var_list)}
    return {
        'success': True,
        'feasible': True,
        'result_point': point,
        'weights': weights.tolist(),
    }
