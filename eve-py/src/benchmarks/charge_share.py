# -*- coding: utf-8 -*-
'## The model\n\nThree robots R1, R2, R3, each with battery e_i in {0,1,2} (capacity\nB=2), all starting full: (e_1,e_2,e_3) = (2,2,2).\n\n## Propositions and the one-round labelling offset\n\nGlobal: collision, true iff |R|>=2 this round (same round as every\nrequest_i/reqfail_i it is checked against above -- no offset between\nthese).\n\n## Rewards, and a required +1 encoding shift\n\n## Independent structural oracle\n\nexpected_state_count/expected_raw_edge_count below are derived from\ntransition() (a plain-Python reference implementation of the dynamics\nabove, entirely independent of parsrml/srml2lts/mean_payoff.py) by\ndirect enumeration, NOT from a closed-form formula and NOT by calling\nthe solver: all 27 battery-triples (low/mid/full)^3 are reachable from\nthe initial (full,full,full) state (verified by enumeration, not\nassumed), and from each, each of the 8 joint actions yields a target\nwhose (battery, flags) combination is distinct from every other\naction\'s target FROM THE SAME battery-triple (a joint action\'s flags are\ndetermined by, and determine, which of work/request+charged/\nrequest+reqfail/wait each robot did) -- so the state space is exactly\n27*8=216 distinct (battery,flags,collision) combinations, each with\nexactly 8 outgoing edges (one per joint action, fully deterministic),\ni.e. 216*8=1728 raw edges. This is a claim about STRUCTURE only --\nit says nothing about, and is not used to predict, any E-Nash/A-Nash\nverdict.\n\n## Performance notes (a discovered bottleneck, not something fixed here)\n\n.rml generation and yacc parsing are both fast (well under a second).\nBuilding the actual game arena from the parsed modules -- srml2lts.\nArena2LTS\'s synchronous-product construction -- is NOT: ~50-60s of CPU\ntime to reach the 216-state/1728-raw-edge arena confirmed above (direct\nmeasurement, isolated from everything downstream). This is slower than\nthe raw state/edge counts alone would suggest, and slower than every\nprior benchmark\'s own arena (all under ~60 states) ever required -- a\nsecond, shallower instance of the same "this case study is simply larger\nthan anything previously exercised" pattern the punishment-solving wall\nbelow is a much more severe instance of. Once Arena2LTS returns, each of\nR1/R2/R3\'s own zero-sum punishment games (mean_payoff.create_player_game)\nbuilds in well under a second on top of it: 1080 vertices, 2592 edges\neach.\n\n*Solving* one such 1080-vertex punishment game via mean_payoff.\nsolve_mean_payoff_game (mp_solver.exact_value.solve_mean_payoff_exact,\nBrim et al.\'s Algorithm 2) did not finish -- direct measurement here ran\nit standalone for over 640s (>10.5 minutes) with no result, before being\nkilled. This is for a SINGLE player\'s punishment values alone; every one\nof solve_e_nash_mp/solve_a_nash_mp/solve_e_nash_mp_gr1/\nsolve_a_nash_mp_gr1/solve_mp_nonemptiness calls find_punishment_values\nfor ALL THREE players as its very first step, so every one of this case\nstudy\'s required queries hits this same wall immediately, before any\nz_vector/checker work even begins.\n\nThis is consistent with, but goes well beyond, previously-validated\nscales: every existing benchmark family\'s own punishment games top out\nin the tens of vertices (ROBOT-CORRIDOR(m): 2 players, |V|=5m; CYCLE-ANTI\n(n): up to ~40 vertices at n=5; PUNISH-THRESHOLD(d): 2 players, at most\n61 states even at d=8) -- and exact_value.py\'s own test suite\n(mp_solver/test_exact_value.py) never exercises it above roughly a dozen\nvertices either. CHARGE-SHARE(3,2)\'s 216-state arena, and especially the\nresulting ~1080-vertex per-player punishment games (three players\ninstead of two, each facing a coalition of the other two rather than\none, compounds the combinatorial blow-up further -- see\nmean_payoff.create_player_game\'s own docstring for why coalition-action\nenumeration is what drives a punishment game\'s size up from the arena\'s\nown), are simply larger than this solver has been exercised at before.\n\ncharge_share_probe.py stages exactly this generalisation against smaller\ninstances to locate the tractability boundary found above: CHARGE-SHARE\n(3,1) completes end-to-end (punishment solving ~205s, then all 9 queries\nin under a second each thanks to computing punishments once -- see\ncharge_share_worker.py\'s `queries` subcommand); CHARGE-SHARE(2,2)\ncompletes in ~14s total. CHARGE-SHARE(3,2) itself remains the\nunmodified, larger boundary instance this module\'s own "Performance\nnotes" section documents above.\n\nBattery levels are named low (level 0), full (level b), and mid for a\nsingle intermediate level when b=2 (matching the original hand-picked\nnames exactly); for b>2 (not currently exercised by any instance in this\ncodebase) additional intermediate levels would be named mid1, mid2, ...\n-- see _level_name.'































































































































































































































import itertools
import os

ROBOTS = (1, 2, 3)
BATTERY_CAPACITY = 2

QUERIES = ("safety", "service", "gr1", "nonempty")

# See module docstring's "Rewards, and a required +1 encoding shift":
# parsrml has no negative-integer-literal support in `payoffs` tuples, so
                                                                       
# value plus this offset. decode_true_value() undoes it for reporting.
ENCODE_OFFSET = 1
TRUE_TIERS = {"work": 2, "payoff0": 0, "reqfail": -1}
ENCODED_TIERS = {tier: value + ENCODE_OFFSET for tier, value in TRUE_TIERS.items()}


def decode_true_value(encoded):
    'EVE-MP verification utilities.'

    return encoded - ENCODE_OFFSET


# --------------------------------------------------------------------
# Independent reference model (plain Python, no SRML/solver dependency)
# --------------------------------------------------------------------

def _robots(n: int) -> tuple:
    return tuple(range(1, n + 1))


def _level_name(level: int, b: int) -> str:
    """0 -> 'low', b -> 'full', else an intermediate level -- 'mid' if
    b=2 (the only case with exactly one intermediate level, matching the
    original CHARGE-SHARE(3,2) hand-picked name exactly), else 'mid{level}'
    for b>2 (not currently exercised by any instance in this codebase)."""
    if level == 0:
        return "low"
    if level == b:
        return "full"
    if b - 1 == 1:
        return "mid"
    return f"mid{level}"


def _levels(b: int) -> list:
    """Level names in increasing battery order, 0..b."""
    return [_level_name(level, b) for level in range(b + 1)]


def transition(labels: dict, acts: dict, n: int = 3, b: int = 2):
    'EVE-MP verification utilities.'









    robots = _robots(n)
    levels = _levels(b)
    index = {name: k for k, name in enumerate(levels)}

    low_requesters = [i for i in robots if labels[i] == levels[0] and acts[i]]
    collision = len(low_requesters) >= 2

    next_labels = {}
    flags = {}
    for i in robots:
        cur, a = labels[i], acts[i]
        k = index[cur]
        work = request = charged = reqfail = False
        if k == 0:  # low: request/wait
            if a:
                request = True
                if collision:
                    reqfail = True
                    nxt = levels[0]
                else:
                    charged = True
                    nxt = levels[b]
            else:
                nxt = levels[0]
        else:  # e_i>0: work/wait
            if a:
                work = True
                nxt = levels[k - 1]
            else:
                nxt = levels[k]
        next_labels[i] = nxt
        payoff0 = not (work or reqfail)
        flags[i] = (work, request, charged, reqfail, payoff0)

    return next_labels, flags, collision


def _enumerate_reachable_label_triples(n: int = 3, b: int = 2):
    robots = _robots(n)
    levels = _levels(b)
    init = {i: levels[b] for i in robots}
    seen = {tuple(init[i] for i in robots)}
    frontier = set(seen)
    while frontier:
        nxt = set()
        for triple in frontier:
            labels = dict(zip(robots, triple))
            for acts_tuple in itertools.product([True, False], repeat=n):
                acts = dict(zip(robots, acts_tuple))
                out_labels, _, _ = transition(labels, acts, n, b)
                out_triple = tuple(out_labels[i] for i in robots)
                if out_triple not in seen:
                    seen.add(out_triple)
                    nxt.add(out_triple)
        frontier = nxt
    return seen


def expected_counts(n: int = 3, b: int = 2) -> dict:
    """{'state_count': ..., 'raw_edge_count': ...} -- see module
    docstring's "Independent structural oracle" section for the
    derivation. Computed once via direct enumeration (not a hardcoded
    closed-form number written down separately from the code that
    derives it), independent of parsrml/srml2lts/mean_payoff.py."""
    robots = _robots(n)
    label_triples = _enumerate_reachable_label_triples(n, b)
    nodes = set()
    for triple in label_triples:
        labels = dict(zip(robots, triple))
        for acts_tuple in itertools.product([True, False], repeat=n):
            acts = dict(zip(robots, acts_tuple))
            out_labels, flags, collision = transition(labels, acts, n, b)
            out_triple = tuple(out_labels[i] for i in robots)
            flags_triple = tuple(flags[i] for i in robots)
            nodes.add((out_triple, flags_triple, collision))
    return {
        "label_triple_count": len(label_triples),
        "state_count": len(nodes),
        "raw_edge_count": len(nodes) * (2 ** n),
    }


# --------------------------------------------------------------------
# SRML generator
# --------------------------------------------------------------------

def _robot_env_vars(i, b: int = 2):
    return [f"{name}_{i}" for name in _levels(b)] + [
        f"work_{i}", f"request_{i}", f"charged_{i}", f"reqfail_{i}", f"payoff0_{i}",
    ]


def _all_env_vars(robots, b: int = 2):
    result = []
    for i in robots:
        result += _robot_env_vars(i, b)
    result.append("collision")
    return result


def _fmt_assignment(assign: dict) -> str:
    return ", ".join(f"{var}' := {str(val).lower()}" for var, val in assign.items())


def _target_assignment_for(labels: dict, acts: dict, robots, b: int = 2) -> dict:
    'EVE-MP verification utilities.'




    levels = _levels(b)
    index = {name: k for k, name in enumerate(levels)}
    low_requesters = [i for i in robots if labels[i] == levels[0] and acts[i]]
    collision = len(low_requesters) >= 2

    assign = {v: False for v in _all_env_vars(robots, b)}
    assign["collision"] = collision
    for i in robots:
        cur, a = labels[i], acts[i]
        k = index[cur]
        work = request = charged = reqfail = False
        if k == 0:
            if a:
                request = True
                if collision:
                    reqfail = True
                    nxt = levels[0]
                else:
                    charged = True
                    nxt = levels[b]
            else:
                nxt = levels[0]
        else:
            if a:
                work = True
                nxt = levels[k - 1]
            else:
                nxt = levels[k]
        assign[f"{nxt}_{i}"] = True
        assign[f"work_{i}"] = work
        assign[f"request_{i}"] = request
        assign[f"charged_{i}"] = charged
        assign[f"reqfail_{i}"] = reqfail
        assign[f"payoff0_{i}"] = not (work or reqfail)
    return assign


def _init_assignment(robots, b: int = 2) -> dict:
    levels = _levels(b)
    assign = {v: False for v in _all_env_vars(robots, b)}
    for i in robots:
        assign[f"{levels[b]}_{i}"] = True
        assign[f"payoff0_{i}"] = True
    return assign


def _property_formula(query: str, robots=ROBOTS) -> str:
    if query == "safety":
        return "G !collision"
    if query == "service":
        return " and ".join(f"(G (request_{i} -> F charged_{i}))" for i in robots)
    if query == "gr1":
        antecedent = " and ".join(f"(G F request_{i})" for i in robots)
        consequent = " and ".join(f"(G F charged_{i})" for i in robots)
        return f"({antecedent}) -> ({consequent})"
    if query == "nonempty":
        # solve_mp_nonemptiness ignores propFormula entirely (it replaces
        # the property with the tautology "true" itself); this text is
        # never actually evaluated for the 'n' problem, but the file
        # still needs a syntactically valid property section.
        return "true"
    raise ValueError(f"query must be one of {QUERIES}, got {query!r}")


LABELS = ("low", "mid", "full")  # CHARGE-SHARE(3,2)'s own level names, see _levels(2)


def _arena_and_payoff_lines(n: int = 3, b: int = 2) -> list:
    robots = _robots(n)
    levels = _levels(b)
    lines = []
    for i in robots:
        lines += [
            f"module R{i} controls a_{i}",
            "  init",
            f"  :: true ~> a_{i}' := true;",
            f"  :: true ~> a_{i}' := false;",
            "  update",
            f"  :: true ~> a_{i}' := true;",
            f"  :: true ~> a_{i}' := false;",
            "  goal",
            "  :: true;",
            "",
        ]

    env_vars = _all_env_vars(robots, b)
    lines.append(f"module environment controls {','.join(env_vars)}")
    lines.append("  init")
    lines.append(f"  :: true ~> {_fmt_assignment(_init_assignment(robots, b))};")

    lines.append("  update")
    for label_combo in itertools.product(levels, repeat=n):
        labels = dict(zip(robots, label_combo))
        label_guard = " and ".join(f"{labels[i]}_{i}" for i in robots)
        for acts_combo in itertools.product([True, False], repeat=n):
            acts = dict(zip(robots, acts_combo))
            act_guard = " and ".join(f"a_{i}" if acts[i] else f"!a_{i}" for i in robots)
            guard = f"{label_guard} and {act_guard}"
            assign = _target_assignment_for(labels, acts, robots, b)
            lines.append(f"  :: {guard} ~> {_fmt_assignment(assign)};")
    lines.append("")

    lines.append("payoffs")
    for i in robots:
        lines.append(f":: (R{i}, work_{i}, {ENCODED_TIERS['work']});")
        lines.append(f":: (R{i}, reqfail_{i}, {ENCODED_TIERS['reqfail']});")
        lines.append(f":: (R{i}, payoff0_{i}, {ENCODED_TIERS['payoff0']});")
    lines.append("")

    return lines


def generate_srml(query: str = "safety", n: int = 3, b: int = 2) -> str:
    """The .rml text for CHARGE-SHARE(n,b) (default (3,2), the original
    hand-specified case study, unchanged), with the property formula for
    `query` (see QUERIES) embedded. Arena/payoffs are byte-identical
    across every query for the same (n,b) (only the `property` section
    differs), same discipline as ROBOT-CORRIDOR/CYCLE-ANTI's own
    generators."""
    if query not in QUERIES:
        raise ValueError(f"query must be one of {QUERIES}, got {query!r}")

    robots = _robots(n)
    formula = _property_formula(query, robots)
    lines = [
        f"-- CHARGE-SHARE({n},{b}): generated by benchmarks/charge_share.py -- a single",
        "-- concrete realistic case study, not a parameterised benchmark family.",
        f"-- Specification embedded in this file ({query}): {formula}",
        "",
    ]
    lines += _arena_and_payoff_lines(n, b)
    lines.append("property")
    lines.append(f":: {formula};")
    lines.append("")
    return "\n".join(lines)


def write_files(out_dir: str, n: int = 3, b: int = 2) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    paths = {}
    for query in QUERIES:
        path = os.path.join(out_dir, f"charge_share_{n}_{b}_{query}.rml")
        with open(path, "w") as f:
            f.write(generate_srml(query, n, b))
        paths[query] = path
    return paths


if __name__ == "__main__":
    out_dir = os.path.join(os.path.dirname(__file__), "..", "experiments", "generated")
    paths = write_files(out_dir)
    print("CHARGE-SHARE(3,2):")
    for query, path in paths.items():
        print(f"  {query}: {path}")
    print(expected_counts())
