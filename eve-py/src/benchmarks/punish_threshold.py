# -*- coding: utf-8 -*-
"""PUNISH-THRESHOLD(d, delta): parameterised SRML generator + independent
analytic oracle, exercising the boundary between a target cycle's mean
payoff and each player's punishment value.

Parameters: d >= 2, delta in {-1, 0, +1}. Let

    L      = 2d + 1
    v_d    = d / (2d + 1)             (each player's punishment value)
    t(d,delta) = (d + delta) / (2d + 1)   (the target cycle's mean payoff)

so t(d,delta) - v_d = delta / (2d + 1): delta=-1 puts the target strictly
below the punishment value, delta=0 exactly at it, delta=+1 strictly
above it.

Arena (two players P1, P2), initial state `s`:

               P2: stay        P2: deviate
  P1: stay     T(d,delta)      G2(d)
  P1: deviate  G1(d)           FB

- T: a deterministic length-L cycle; both players get reward 1 on exactly
  d+delta of its L states, 0 on the rest -- exact mean payoff t(d,delta)
  for both, since the cycle is a single lap of length L.
- G1 (symmetric G2): the standard punishment gadget for player 1 (its
  mirror punishes player 2). At x1, P1 picks challenge -> y1 or
  quit -> Z1. At y1, P2 (the punisher) picks punish -> V1 or
  lenient -> H1. Z1 is an absorbing 0-payoff sink for P1; H1 an absorbing
  1-payoff sink for P1; V1 a deterministic length-L cycle where P1 gets
  reward 1 on exactly d of its states (0 on the rest) -- exact mean
  payoff v_d for P1. P2 gets reward 0 throughout G1 (a permitted
  simplification -- only P1's punishment value is exercised there); G2 is
  the mirror image with the roles swapped.
- FB (fallback): absorbing, reward (1,1) for both players -- always
  available regardless of z-vector, which is what guarantees
  NON-EMPTINESS. Named "FB" rather than the more natural "F" because
  parsrml's lexer reserves the bare identifier "F" as the LTL Finally
  operator token (RESERVED in parsrml.py) -- a single-letter "F" location
  name would tokenize as that operator wherever it appears (including
  inside a `controls` var list), not as a state name.

`s`, x1, y1, x2, y2 are transient (visited O(1) times on any infinite
run) and carry reward (0,0) for both players; they never affect a mean
payoff.

Labels: `target` on every T-cycle state, `avoid_target` on every other
state (mutually exclusive, covers every state) -- exactly the two labels
the family's own properties (`G F target`, `G avoid_target`) need.

Player-controlled variables: P1 controls dev1 (deviate at s), chal1
(challenge at x1), pun1 (P1's punish/lenient choice at y2, since P1 is
G2's punisher); P2 controls dev2, chal2, pun2 symmetrically. Each is a
free binary choice every round (the same "choose unconditionally, let
the environment's guard decide what matters" idiom CYCLE-ANTI/
ROBOT-CORRIDOR already use) -- so, as with ROBOT-CORRIDOR, Arena2LTS's
synchronous product multiplies every transition by 2^(unreferenced
controlled vars) parallel copies to an identical (target, reward); see
expected_raw_edge_count and the regression test that checks it against
Arena2LTS's own output.

Everything in this module is independent of the EVE-MP solver:
expected_counts/analytic_oracle/target_payoff/punishment_value are all
computed from the mathematical definition above, never by calling
mean_payoff.py or ltl_lim_avg_checker.
"""
import itertools
import json
import os
from fractions import Fraction

FAMILY = "PUNISH-THRESHOLD"
DELTAS = (-1, 0, 1)
QUERIES = ("target", "avoid_target")

P1_VARS = ("dev1", "chal1", "pun1")
P2_VARS = ("dev2", "chal2", "pun2")
TOTAL_VARS = len(P1_VARS) + len(P2_VARS)


def L_of(d: int) -> int:
    return 2 * d + 1


def target_payoff(d: int, delta: int) -> Fraction:
    return Fraction(d + delta, 2 * d + 1)


def punishment_value(d: int) -> Fraction:
    return Fraction(d, 2 * d + 1)


def relation(d: int, delta: int) -> str:
    """'below' | 'equal' | 'above' -- how target_payoff(d,delta) compares
    to punishment_value(d). Equality (delta=0) must count as *stable*:
    Nash equilibrium requires a strictly profitable deviation, and t==v
    means deviating gains nothing."""
    diff = target_payoff(d, delta) - punishment_value(d)
    if diff < 0:
        return "below"
    if diff > 0:
        return "above"
    return "equal"


def _delta_tag(delta: int) -> str:
    return {-1: "n1", 0: "0", 1: "p1"}[delta]


def _validate_d_delta(d: int, delta: int) -> None:
    if d < 2:
        raise ValueError(f"PUNISH-THRESHOLD requires d >= 2, got {d}")
    if delta not in DELTAS:
        raise ValueError(f"delta must be one of {DELTAS}, got {delta}")


def _locations(d: int):
    """Every distinct one-hot location name, in a fixed canonical order:
    s; T0..T(L-1); x1,y1,Z1,H1; V1_0..V1_(L-1); x2,y2,Z2,H2;
    V2_0..V2_(L-1); FB. len() == 3L+10 == 6d+13."""
    L = L_of(d)
    locs = ["s"]
    locs += [f"T{i}" for i in range(L)]
    locs += ["x1", "y1", "Z1", "H1"]
    locs += [f"V1_{i}" for i in range(L)]
    locs += ["x2", "y2", "Z2", "H2"]
    locs += [f"V2_{i}" for i in range(L)]
    locs += ["FB"]
    return locs


def _is_target(loc: str) -> bool:
    return loc[0] == "T" and loc[1:].isdigit()


def _transitions(d: int):
    """[(src_location, guard_or_None, dst_location), ...] -- guard is a
    conjunction of single-var literals over P1_VARS/P2_VARS (e.g.
    "dev1 and !dev2"), or None for an unconditional (fully deterministic)
    successor. One entry per semantic edge; len() == 3L+17 == 6d+20."""
    L = L_of(d)
    edges = []

    edges.append(("s", "!dev1 and !dev2", "T0"))
    edges.append(("s", "!dev1 and dev2", "x2"))
    edges.append(("s", "dev1 and !dev2", "x1"))
    edges.append(("s", "dev1 and dev2", "FB"))

    for i in range(L):
        edges.append((f"T{i}", None, f"T{(i + 1) % L}"))

    edges.append(("x1", "chal1", "y1"))
    edges.append(("x1", "!chal1", "Z1"))
    edges.append(("y1", "pun2", "V1_0"))
    edges.append(("y1", "!pun2", "H1"))
    edges.append(("Z1", None, "Z1"))
    edges.append(("H1", None, "H1"))
    for i in range(L):
        edges.append((f"V1_{i}", None, f"V1_{(i + 1) % L}"))

    edges.append(("x2", "chal2", "y2"))
    edges.append(("x2", "!chal2", "Z2"))
    edges.append(("y2", "pun1", "V2_0"))
    edges.append(("y2", "!pun1", "H2"))
    edges.append(("Z2", None, "Z2"))
    edges.append(("H2", None, "H2"))
    for i in range(L):
        edges.append((f"V2_{i}", None, f"V2_{(i + 1) % L}"))

    edges.append(("FB", None, "FB"))
    return edges


def _assignment_for(loc: str, all_locs) -> dict:
    assign = {l: False for l in all_locs}
    assign[loc] = True
    assign["target"] = _is_target(loc)
    assign["avoid_target"] = not _is_target(loc)
    return assign


def _fmt_assignment(assign: dict) -> str:
    return ", ".join(f"{var}' := {str(val).lower()}" for var, val in assign.items())


def _property_formula(query: str) -> str:
    if query == "target":
        return "G F target"
    if query == "avoid_target":
        return "G avoid_target"
    raise ValueError(f"query must be one of {QUERIES}, got {query!r}")


def generate_srml(d: int, delta: int, query: str = "target") -> str:
    """The .rml text for PUNISH-THRESHOLD(d, delta), with the property
    formula for `query` (see QUERIES)."""
    _validate_d_delta(d, delta)
    if query not in QUERIES:
        raise ValueError(f"query must be one of {QUERIES}, got {query!r}")

    locs = _locations(d)
    transitions = _transitions(d)
    formula = _property_formula(query)
    L = L_of(d)

    lines = [
        f"-- PUNISH-THRESHOLD({d}, {delta:+d}): generated by benchmarks/punish_threshold.py --",
        "-- see its module docstring for the derivation.",
        f"-- Specification embedded in this file ({query}): {formula}",
        "",
    ]

    for pname, pvars in (("P1", P1_VARS), ("P2", P2_VARS)):
        lines.append(f"module {pname} controls {','.join(pvars)}")
        for block in ("init", "update"):
            lines.append(f"  {block}")
            for combo in itertools.product([True, False], repeat=len(pvars)):
                assign = ", ".join(f"{v}' := {str(c).lower()}" for v, c in zip(pvars, combo))
                lines.append(f"  :: true ~> {assign};")
        lines.append("  goal")
        lines.append("  :: true;")
        lines.append("")

    env_vars = locs + ["target", "avoid_target"]
    lines.append(f"module environment controls {','.join(env_vars)}")
    lines.append("  init")
    lines.append(f"  :: true ~> {_fmt_assignment(_assignment_for('s', locs))};")
    lines.append("  update")
    for src, guard, dst in transitions:
        g = src if guard is None else f"{src} and {guard}"
        lines.append(f"  :: {g} ~> {_fmt_assignment(_assignment_for(dst, locs))};")
    lines.append("")

    lines.append("payoffs")
    reward1_p1 = set(f"T{i}" for i in range(d + delta)) | set(f"V1_{i}" for i in range(d)) | {"H1", "FB"}
    reward1_p2 = set(f"T{i}" for i in range(d + delta)) | set(f"V2_{i}" for i in range(d)) | {"H2", "FB"}
    for pname, reward1 in (("P1", reward1_p1), ("P2", reward1_p2)):
        for loc in locs:
            lines.append(f":: ({pname}, {loc}, {1 if loc in reward1 else 0});")
    lines.append("")

    lines.append("property")
    lines.append(f":: {formula};")
    lines.append("")

    return "\n".join(lines)


def expected_counts(d: int) -> dict:
    """|S| = 3L+10 = 6d+13; |E|_semantic = 3L+17 = 6d+20 (unique
    (source, target, guard) transition triples -- the mathematical
    transition-function count, matching len(_transitions(d)))."""
    L = L_of(d)
    return {
        "player_count": 2,
        "state_count": 3 * L + 10,
        "semantic_edge_count": 3 * L + 17,
    }


def expected_raw_edge_count(d: int) -> int:
    """Arena2LTS's synchronous product emits one raw edge per FULL joint
    action of all TOTAL_VARS controlled variables every round, regardless
    of whether a given transition's guard references all of them -- see
    ROBOT-CORRIDOR's own documented ×4 (2 unreferenced vars) parallel-edge
    behaviour, generalised here to this family's 6 controlled vars: a
    semantic edge whose guard references k distinct vars gets
    2^(TOTAL_VARS - k) raw parallel copies (same (target, reward), each
    tagged with a distinct 'direction'), since the other TOTAL_VARS-k
    vars' free choices are irrelevant to which branch matches but are
    still part of Arena2LTS's per-round joint action. Verified against
    Arena2LTS's actual output in test_benchmark_punish_threshold.py."""
    total = 0
    for _src, guard, _dst in _transitions(d):
        k = 0 if guard is None else guard.count(" and ") + 1
        total += 2 ** (TOTAL_VARS - k)
    return total


def analytic_oracle(delta: int) -> dict:
    """NON-EMPTINESS/E-Nash/A-Nash ground truth -- independent of d
    (holds for every d >= 2; only delta's relation to 0 matters),
    computed from the mathematical definition, never by calling the
    solver. See the module docstring's ground-truth table."""
    if delta not in DELTAS:
        raise ValueError(f"delta must be one of {DELTAS}, got {delta}")
    if delta == -1:
        return {
            "nonempty": True,
            "e_nash_target": False, "a_nash_target": False,
            "e_nash_avoid_target": True, "a_nash_avoid_target": True,
        }
    # delta == 0 and delta == +1 share the same oracle: the target cycle
    # is reachable at >= v_d (equal or strictly above), so some/every
    # equilibrium sustains it; punishment is credible either way, so
    # A-Nash for `GF target` is still False (deviation to the OTHER
    # gadget can still be a Nash outcome) and A-Nash `G avoid_target` is
    # False (the target-sustaining equilibrium is itself a counterexample).
    return {
        "nonempty": True,
        "e_nash_target": True, "a_nash_target": False,
        "e_nash_avoid_target": True, "a_nash_avoid_target": False,
    }


def metadata(d: int, delta: int) -> dict:
    _validate_d_delta(d, delta)
    counts = expected_counts(d)
    oracle = analytic_oracle(delta)
    t = target_payoff(d, delta)
    v = punishment_value(d)
    return {
        "family": FAMILY,
        "parameters": {"d": d, "delta": delta},
        "L": L_of(d),
        "punishment_value": str(v),
        "target_payoff": str(t),
        "relation": relation(d, delta),
        "expected_state_count": counts["state_count"],
        "expected_semantic_edge_count": counts["semantic_edge_count"],
        "expected_raw_edge_count": expected_raw_edge_count(d),
        "expected_nonempty": oracle["nonempty"],
        "expected_e_nash_target": oracle["e_nash_target"],
        "expected_a_nash_target": oracle["a_nash_target"],
        "expected_e_nash_avoid_target": oracle["e_nash_avoid_target"],
        "expected_a_nash_avoid_target": oracle["a_nash_avoid_target"],
        "properties": {
            "target": {"formula": _property_formula("target")},
            "avoid_target": {"formula": _property_formula("avoid_target")},
        },
    }


def write_files(d: int, delta: int, out_dir: str) -> dict:
    """Writes punish_threshold_{d}_{tag}.rml (query='target'),
    punish_threshold_{d}_{tag}_avoid.rml (query='avoid_target'), and a
    single punish_threshold_{d}_{tag}.json metadata sidecar into out_dir,
    tag being _delta_tag(delta) ('n1'/'0'/'p1')."""
    _validate_d_delta(d, delta)
    os.makedirs(out_dir, exist_ok=True)
    tag = _delta_tag(delta)
    paths = {}

    target_path = os.path.join(out_dir, f"punish_threshold_{d}_{tag}.rml")
    with open(target_path, "w") as f:
        f.write(generate_srml(d, delta, "target"))
    paths["target"] = target_path

    avoid_path = os.path.join(out_dir, f"punish_threshold_{d}_{tag}_avoid.rml")
    with open(avoid_path, "w") as f:
        f.write(generate_srml(d, delta, "avoid_target"))
    paths["avoid_target"] = avoid_path

    meta_path = os.path.join(out_dir, f"punish_threshold_{d}_{tag}.json")
    with open(meta_path, "w") as f:
        json.dump(metadata(d, delta), f, indent=2)
    paths["metadata"] = meta_path

    return paths


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate PUNISH-THRESHOLD(d, delta) SRML benchmark instances.")
    parser.add_argument("d", type=int, nargs="+", help="one or more d values (d >= 2)")
    parser.add_argument("--delta", type=int, choices=DELTAS, nargs="+", default=list(DELTAS),
                         help="one or more delta values (default: all of -1, 0, +1)")
    parser.add_argument(
        "--out-dir",
        default=os.path.join(os.path.dirname(__file__), "..", "experiments", "generated"),
        help="output directory (default: src/experiments/generated)",
    )
    args = parser.parse_args()

    for d in args.d:
        for delta in args.delta:
            paths = write_files(d, delta, args.out_dir)
            print(f"PUNISH-THRESHOLD({d}, {delta:+d}):")
            for kind, path in paths.items():
                print(f"  {kind}: {path}")
