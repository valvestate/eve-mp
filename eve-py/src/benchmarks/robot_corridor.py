# -*- coding: utf-8 -*-
'ROBOT-CORRIDOR(m): parameterised SRML generator + independent analytic\noracle.\n\nTwo players R1, R2 (controlled vars enter1/enter2: true=enter, false=yield).\nFor each checkpoint j in 0..m-1 there are five states: c_j (at checkpoint\nj, both players about to choose), p_j^1 / p_j^2 (R1 / R2 got to proceed),\nb_j (contention: both entered), i_j (idle: both yielded). From c_j:\n  (enter,yield)  -> p_j^1        (yield,enter)  -> p_j^2\n  (enter,enter)  -> b_j          (yield,yield)  -> i_j\np_j^1, p_j^2 -> c_{(j+1) mod m} (dummy continuation, choices ignored);\nb_j, i_j -> c_j (dummy continuation, retry the same checkpoint).\n\nRewards: w(p_j^1) = (2,1), w(p_j^2) = (1,2), w(c_j) = w(b_j) = w(i_j) = (0,0)\nfor every j -- i.e. only which player "won" a given checkpoint matters,\nnot which checkpoint it was.\n\nLabels: progress_1 (any p_j^1), progress_2 (any p_j^2), cleared_j (p_j^1\nor p_j^2, this specific j), at_j (c_j), contention (any b_j), idle (any\ni_j). progress_1/progress_2/contention/idle are global (unindexed, as\nused in the family\'s own property formulas); at_j/cleared_j/progress1_j/\nprogress2_j are per-checkpoint: at_j on c_j, cleared_j on (p_j^1,p_j^2),\nprogress1_j on p_j^1 alone, progress2_j on p_j^2 alone (needed by the\nLTL-RESP/SERVICE/ALLOC temporal-specification families below).\n\nTemporal-specification families (all reuse this SAME arena/payoffs\nunchanged -- only the embedded `property` formula differs):\n\n  LTL-RESP(k), 1<=k<=m: /\\_{j<k} G(at_j -> F cleared_j). Generic LTL only\n  (a conjunction of response formulas, not a GR(1) implication) -- never\n  routed through the direct GR(1) checker. E-NASH=A-NASH=YES.\n\n  SERVICE(a,g), 1<=a,g<=m: (/\\_{j<a} G F at_j) -> (/\\_{j<g} G F cleared_j).\n  GR(1)-shaped: runnable through both generic LTL mode and the direct\n  GR(1) checker (core.gr1_checker) on the identical formula text.\n  E-NASH=A-NASH=YES (some/every checkpoint always eventually gets\n  cleared, by either player, whenever infinitely many are entered).\n\n  ALLOC(a,g), 1<=a,g<=m: (/\\_{j<a} G F at_j) -> (/\\_{j<g} G F progress1_j).\n  Also GR(1)-shaped. E-NASH=YES (witness: R1 always wins checkpoints\n  0..g-1) but A-NASH=NO for every g>=1 (counterexample: R2 always wins\n  every checkpoint, so progress1_j never recurs anywhere).\n\nState identity is encoded the same way CYCLE-ANTI\'s environment encodes\nits derived flags: one boolean "location" variable per (kind, checkpoint)\npair, exactly one true at a time, with the environment\'s update guard\nreferencing the CURRENT location flag together with this round\'s\nenter1/enter2 choices (both readable in a guard per the SRML timing\nconvention already established and validated for CYCLE-ANTI -- see\ndocs/mean_payoff_solver_and_checker.md) and the RHS assigning plain\ntrue/false constants for the next location. Unlike CYCLE-ANTI, there is\nno reward/state timing subtlety here: "state" (location) and "action"\n(this round\'s choice) are genuinely distinct, so guard(location, choice)\n-> next-location\'s constants is a direct, un-relabelled encoding of the\nmathematical transition function above.\n\nEverything here is independent of the EVE-MP solver: expected_counts,\nanalytic_oracle, and expected_memoryless_payoff are computed from the\nmathematical definition above, not by calling mean_payoff.py.\n'


























































import json
import os
import re
from fractions import Fraction

FAMILY = "ROBOT-CORRIDOR"

QUERIES = ("both", "either", "cleared")

EXPECTED_PUNISHMENT = Fraction(1, 2)


def _per_checkpoint_vars(m):
    result = []
    for j in range(m):
        result += [
            f"at_{j}", f"p1_{j}", f"p2_{j}", f"b_{j}", f"i_{j}", f"cleared_{j}",
            f"progress1_{j}", f"progress2_{j}",
        ]
    return result


def _global_vars():
    return ["progress_1", "progress_2", "contention", "idle"]


def _all_env_vars(m):
    return _per_checkpoint_vars(m) + _global_vars()


def _target_assignment(m, kind, j):
    """{var: bool} for every environment variable, when the NEXT location
    is (kind, j) -- kind in {'c','p1','p2','b','i'}."""
    assign = {v: False for v in _all_env_vars(m)}
    if kind == "c":
        assign[f"at_{j}"] = True
    elif kind == "p1":
        assign[f"p1_{j}"] = True
        assign[f"cleared_{j}"] = True
        assign[f"progress1_{j}"] = True
        assign["progress_1"] = True
    elif kind == "p2":
        assign[f"p2_{j}"] = True
        assign[f"cleared_{j}"] = True
        assign[f"progress2_{j}"] = True
        assign["progress_2"] = True
    elif kind == "b":
        assign[f"b_{j}"] = True
        assign["contention"] = True
    elif kind == "i":
        assign[f"i_{j}"] = True
        assign["idle"] = True
    else:
        raise ValueError(f"unknown location kind {kind!r}")
    return assign


def _fmt_assignment(assign: dict) -> str:
    return ", ".join(f"{var}' := {str(val).lower()}" for var, val in assign.items())


def _property_formula(m: int, query: str) -> str:
    if query == "both":
        return "(G F progress_1) and (G F progress_2)"
    if query == "either":
        return "G F (progress_1 or progress_2)"
    if query == "cleared":
        return " and ".join(f"(G (at_{j} -> F cleared_{j}))" for j in range(m))
    raise ValueError(f"query must be one of {QUERIES}, got {query!r}")


def _arena_and_payoff_lines(m: int) -> list:
    'EVE-MP verification utilities.'







    lines = []
    for pname, var in (("R1", "enter1"), ("R2", "enter2")):
        lines += [
            f"module {pname} controls {var}",
            "  init",
            f"  :: true ~> {var}' := true;",
            f"  :: true ~> {var}' := false;",
            "  update",
            f"  :: true ~> {var}' := true;",
            f"  :: true ~> {var}' := false;",
            "  goal",
            "  :: true;",
            "",
        ]

    env_vars = _all_env_vars(m)
    lines.append(f"module environment controls {','.join(env_vars)}")
    lines.append("  init")
    lines.append(f"  :: true ~> {_fmt_assignment(_target_assignment(m, 'c', 0))};")

    lines.append("  update")
    for j in range(m):
        for guard, (kind, k) in (
            (f"at_{j} and enter1 and !enter2", ("p1", j)),
            (f"at_{j} and !enter1 and enter2", ("p2", j)),
            (f"at_{j} and enter1 and enter2", ("b", j)),
            (f"at_{j} and !enter1 and !enter2", ("i", j)),
        ):
            lines.append(f"  :: {guard} ~> {_fmt_assignment(_target_assignment(m, kind, k))};")
    for j in range(m):
        nxt = (j + 1) % m
        for guard, (kind, k) in (
            (f"p1_{j}", ("c", nxt)),
            (f"p2_{j}", ("c", nxt)),
            (f"b_{j}", ("c", j)),
            (f"i_{j}", ("c", j)),
        ):
            lines.append(f"  :: {guard} ~> {_fmt_assignment(_target_assignment(m, kind, k))};")
    lines.append("")

    lines.append("payoffs")
    payoff_tiers = {"R1": {"progress_1": 2, "progress_2": 1}, "R2": {"progress_1": 1, "progress_2": 2}}
    for pname, tiers in payoff_tiers.items():
        lines.append(f":: ({pname}, progress_1, {tiers['progress_1']});")
        lines.append(f":: ({pname}, progress_2, {tiers['progress_2']});")
        for j in range(m):
            lines.append(f":: ({pname}, at_{j}, 0);")
        for j in range(m):
            lines.append(f":: ({pname}, b_{j}, 0);")
        for j in range(m):
            lines.append(f":: ({pname}, i_{j}, 0);")
    lines.append("")

    return lines


def _render_srml(m: int, formula: str, header_lines: list) -> str:
    """header_lines + arena/payoffs + a `property` section embedding
    `formula` verbatim (see _arena_and_payoff_lines)."""
    lines = list(header_lines) + [""]
    lines += _arena_and_payoff_lines(m)
    lines.append("property")
    lines.append(f":: {formula};")
    lines.append("")
    return "\n".join(lines)


def generate_srml(m: int, query: str = "both") -> str:
    """The .rml text for ROBOT-CORRIDOR(m), with the property formula for
    `query` (see QUERIES)."""
    if m < 2:
        raise ValueError(f"ROBOT-CORRIDOR requires m >= 2, got {m}")
    if query not in QUERIES:
        raise ValueError(f"query must be one of {QUERIES}, got {query!r}")

    header = [
        f"-- ROBOT-CORRIDOR({m}): generated by benchmarks/robot_corridor.py -- see its",
        "-- module docstring and docs/mean_payoff_solver_and_checker.md for the derivation.",
        f"-- Specification embedded in this file ({query}): {_property_formula(m, query)}",
    ]
    return _render_srml(m, _property_formula(m, query), header)


def _validate_checkpoint_param(name: str, value: int, m: int) -> None:
    if not (1 <= value <= m):
        raise ValueError(f"{name} must satisfy 1 <= {name} <= m (m={m}), got {value!r}")


def ltl_resp_formula(m: int, k: int) -> str:
    """LTL-RESP(k): /\\_{j=0}^{k-1} G(at_j -> F cleared_j). Generic LTL
    only (a conjunction of response formulas, not a GR(1) implication) --
    never route this through the direct GR(1) checker."""
    _validate_checkpoint_param("k", k, m)
    return " and ".join(f"(G (at_{j} -> F cleared_{j}))" for j in range(k))


def service_formula(m: int, a: int, g: int) -> str:
    """SERVICE(a,g): (/\\_{j=0}^{a-1} G F at_j) -> (/\\_{j=0}^{g-1} G F cleared_j).
    GR(1)-shaped: the SAME string this returns is runnable through both
    generic LTL mode and the direct GR(1) checker (core.gr1_checker)."""
    _validate_checkpoint_param("a", a, m)
    _validate_checkpoint_param("g", g, m)
    antecedent = " and ".join(f"(G F at_{j})" for j in range(a))
    consequent = " and ".join(f"(G F cleared_{j})" for j in range(g))
    return f"({antecedent}) -> ({consequent})"


def alloc_formula(m: int, a: int, g: int) -> str:
    """ALLOC(a,g): (/\\_{j=0}^{a-1} G F at_j) -> (/\\_{j=0}^{g-1} G F progress1_j).
    GR(1)-shaped, same pairing guarantee as service_formula."""
    _validate_checkpoint_param("a", a, m)
    _validate_checkpoint_param("g", g, m)
    antecedent = " and ".join(f"(G F at_{j})" for j in range(a))
    consequent = " and ".join(f"(G F progress1_{j})" for j in range(g))
    return f"({antecedent}) -> ({consequent})"


def generate_ltl_resp_srml(m: int, k: int) -> str:
    if m < 2:
        raise ValueError(f"ROBOT-CORRIDOR requires m >= 2, got {m}")
    formula = ltl_resp_formula(m, k)
    header = [
        f"-- ROBOT-CORRIDOR({m}) LTL-RESP({k}): generated by benchmarks/robot_corridor.py.",
        f"-- Specification (generic LTL only, never GR(1)): {formula}",
    ]
    return _render_srml(m, formula, header)


def generate_service_srml(m: int, a: int, g: int) -> str:
    if m < 2:
        raise ValueError(f"ROBOT-CORRIDOR requires m >= 2, got {m}")
    formula = service_formula(m, a, g)
    header = [
        f"-- ROBOT-CORRIDOR({m}) SERVICE({a},{g}): generated by benchmarks/robot_corridor.py.",
        f"-- Specification (GR(1)-shaped; runnable as generic LTL or direct GR(1)): {formula}",
    ]
    return _render_srml(m, formula, header)


def generate_alloc_srml(m: int, a: int, g: int) -> str:
    if m < 2:
        raise ValueError(f"ROBOT-CORRIDOR requires m >= 2, got {m}")
    formula = alloc_formula(m, a, g)
    header = [
        f"-- ROBOT-CORRIDOR({m}) ALLOC({a},{g}): generated by benchmarks/robot_corridor.py.",
        f"-- Specification (GR(1)-shaped; runnable as generic LTL or direct GR(1)): {formula}",
    ]
    return _render_srml(m, formula, header)


_OPERATOR_TOKEN_RE = re.compile(r"\bG\b|\bF\b|\band\b|\bor\b|->|<->|!")


def _operator_count(formula: str) -> int:
    """A cheap, purely-textual operator/connective count (G, F, and, or,
    ->, <->, !) for the metadata's `formula_size` field -- not a real
    parse, just a count of the temporal/Boolean tokens the formula text
    itself contains."""
    return len(_OPERATOR_TOKEN_RE.findall(formula))


def expected_counts(m: int) -> dict:
    """|S|=5m (c_j,p_j^1,p_j^2,b_j,i_j per checkpoint), |E|=8m (4 from
    each c_j, 1 each from p_j^1,p_j^2,b_j,i_j)."""
    return {
        "player_count": 2,
        "state_count": 5 * m,
        "transition_count": 8 * m,
    }


def analytic_oracle(m: int) -> dict:
    """NON-EMPTINESS/E-Nash/A-Nash ground truth -- independent of m
    (holds for every m >= 2), computed from the mathematical definition,
    never by calling the solver."""
    return {
        "nonempty": True,
        "e_nash_both": True,
        "a_nash_both": False,
        "e_nash_either": True,
        "a_nash_either": True,
        "a_nash_cleared": True,
    }


def expected_memoryless_payoff(m: int, r: int) -> dict:
    """For the always-successful memoryless profile that gives R1 the
    "enter" outcome at r of the m checkpoints (R2 at the other m-r):
    u1 = 1/2 + r/(2m), u2 = 1 - r/(2m). Every full lap visits 2m edges
    (m checkpoint-resolution edges each worth 2 or 1, m dummy c_j-return
    edges each worth 0), so this is an exact Fraction, not an
    approximation. See the module docstring for why 1/2 (r=0 or r=m
    from the other player's perspective) is also each player's
    punishment value."""
    if not (0 <= r <= m):
        raise ValueError(f"r must be in [0, {m}], got {r}")
    u1 = Fraction(1, 2) + Fraction(r, 2 * m)
    u2 = 1 - Fraction(r, 2 * m)
    return {"u1": u1, "u2": u2}


def metadata(m: int) -> dict:
    counts = expected_counts(m)
    oracle = analytic_oracle(m)
    return {
        "family": FAMILY,
        "parameters": {"m": m},
        "expected_player_count": counts["player_count"],
        "expected_state_count": counts["state_count"],
        "expected_transition_count": counts["transition_count"],
        "expected_punishment_value": str(EXPECTED_PUNISHMENT),
        "queries": {
            "nonempty": {"expected": oracle["nonempty"]},
            "both": {
                "formula": _property_formula(m, "both"),
                "e_nash": oracle["e_nash_both"],
                "a_nash": oracle["a_nash_both"],
            },
            "either": {
                "formula": _property_formula(m, "either"),
                "e_nash": oracle["e_nash_either"],
                "a_nash": oracle["a_nash_either"],
            },
            "cleared": {
                "formula": _property_formula(m, "cleared"),
                "a_nash": oracle["a_nash_cleared"],
            },
        },
        "memoryless_payoff_examples": [
            {"r": r, **{k: str(v) for k, v in expected_memoryless_payoff(m, r).items()}}
            for r in range(m + 1)
        ],
    }


def ltl_resp_metadata(m: int, k: int) -> dict:
    'EVE-MP verification utilities.'


    formula = ltl_resp_formula(m, k)
    return {
        "arena_family": FAMILY,
        "m": m,
        "property_family": "LTL-RESP",
        "parameters": {"k": k},
        "formula": formula,
        "formula_operator_count": _operator_count(formula),
        "expected_e_nash": True,
        "expected_a_nash": True,
        "supported_modes": ["ltl"],
    }


def service_metadata(m: int, a: int, g: int) -> dict:
    """SERVICE(a,g) metadata: E-NASH=A-NASH=YES for every valid (a,g),
    runnable through both generic LTL and direct GR(1) modes."""
    formula = service_formula(m, a, g)
    return {
        "arena_family": FAMILY,
        "m": m,
        "property_family": "SERVICE",
        "parameters": {"a": a, "g": g},
        "formula": formula,
        "formula_operator_count": _operator_count(formula),
        "expected_e_nash": True,
        "expected_a_nash": True,
        "supported_modes": ["ltl", "gr1"],
    }


def alloc_metadata(m: int, a: int, g: int) -> dict:
    """ALLOC(a,g) metadata: E-NASH=YES (witness: R1 clears checkpoints
    0..g-1), A-NASH=NO for every valid g>=1 (counterexample: R2 clears
    every checkpoint forever, so progress1_j never recurs anywhere) --
    runnable through both generic LTL and direct GR(1) modes."""
    formula = alloc_formula(m, a, g)
    return {
        "arena_family": FAMILY,
        "m": m,
        "property_family": "ALLOC",
        "parameters": {"a": a, "g": g},
        "formula": formula,
        "formula_operator_count": _operator_count(formula),
        "expected_e_nash": True,
        "expected_a_nash": False,
        "supported_modes": ["ltl", "gr1"],
    }


def write_files(m: int, out_dir: str) -> dict:
    """Writes robot_corridor_{m}.rml (query='both', also used for
    NON-EMPTINESS), robot_corridor_either_{m}.rml, robot_corridor_cleared_{m}.rml,
    and a single robot_corridor_{m}.json metadata sidecar into out_dir."""
    os.makedirs(out_dir, exist_ok=True)
    paths = {}

    both_path = os.path.join(out_dir, f"robot_corridor_{m}.rml")
    with open(both_path, "w") as f:
        f.write(generate_srml(m, "both"))
    paths["both"] = both_path

    either_path = os.path.join(out_dir, f"robot_corridor_either_{m}.rml")
    with open(either_path, "w") as f:
        f.write(generate_srml(m, "either"))
    paths["either"] = either_path

    cleared_path = os.path.join(out_dir, f"robot_corridor_cleared_{m}.rml")
    with open(cleared_path, "w") as f:
        f.write(generate_srml(m, "cleared"))
    paths["cleared"] = cleared_path

    meta_path = os.path.join(out_dir, f"robot_corridor_{m}.json")
    with open(meta_path, "w") as f:
        json.dump(metadata(m), f, indent=2)
    paths["metadata"] = meta_path

    return paths


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate ROBOT-CORRIDOR(m) SRML benchmark instances.")
    parser.add_argument("m", type=int, nargs="+", help="one or more m values (m >= 2)")
    parser.add_argument(
        "--out-dir",
        default=os.path.join(os.path.dirname(__file__), "..", "experiments", "generated"),
        help="output directory (default: src/experiments/generated)",
    )
    args = parser.parse_args()

    for m in args.m:
        paths = write_files(m, args.out_dir)
        print(f"ROBOT-CORRIDOR({m}):")
        for kind, path in paths.items():
            print(f"  {kind}: {path}")
