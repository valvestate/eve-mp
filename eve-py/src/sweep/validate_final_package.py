# -*- coding: utf-8 -*-
"""Cheap static validation for the six final_v1 manifests and the
final-package smoke manifest; runs no solver.

Only SRML parsing (yacc, no arena construction), generator calls,
analytic-oracle calls, the GR(1) checker's own formula parser, and Spot
LTL->NBW translation of the bare temporal property are used -- none of
which is EVE-MP verification.
"""
import os
import sys
from collections import Counter

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(os.path.dirname(SRC_DIR))
sys.path.insert(0, SRC_DIR)
sys.path.insert(0, os.path.join(os.path.dirname(SRC_DIR), "ltl_lim_avg_checker"))
sys.path.insert(1, REPO_ROOT)  # vendored ply, as ltllim_parser.py expects

from benchmarks import charge_share, cycle_anti, punish_threshold, robot_corridor  # noqa: E402
from sweep import build_final_manifests as builder  # noqa: E402
from sweep import prepare_final_fixtures as fx  # noqa: E402
from sweep.runner import load_manifest  # noqa: E402

MANIFEST_DIR = os.path.join(SRC_DIR, "sweep", "manifests")
PILOT_DIR = os.path.join(SRC_DIR, "experiments", "pilot_v1")

EXPECTED_COUNTS = {
    "final_cycle_core_v1": 15,
    "final_cycle_boundary_v1": 6,
    "final_robot_corridor_v1": 24,
    "final_punishment_v1": 4,
    "final_charge_share_v1": 3,
    "final_temporal_v1": 16,
}
SMOKE_MANIFEST = "final_package_smoke_v1"
SMOKE_COUNT = 3


def _expected(entry):
    family = entry["benchmark_family"]
    params = entry["benchmark_parameters"]
    query = entry["query_type"]
    if family == "CYCLE-ANTI":
        oracle = cycle_anti.analytic_oracle(params["n"])
        return {"nonemptiness": oracle["nonempty"], "e_nash": oracle["e_nash_zero_0"],
                "a_nash": oracle["a_nash_zero_0"]}[query]
    if family == "ROBOT-CORRIDOR":
        oracle = robot_corridor.analytic_oracle(params["m"])
        return {"nonemptiness": oracle["nonempty"], "e_nash": oracle["e_nash_both"],
                "a_nash": oracle["a_nash_both"]}[query]
    if family == "PUNISH-THRESHOLD":
        oracle = punish_threshold.analytic_oracle(params["delta"])
        return {"nonemptiness": oracle["nonempty"],
                "e_nash": oracle[f"e_nash_{params['query']}"],
                "a_nash": oracle[f"a_nash_{params['query']}"]}[query]
    if family == "ROBOT-CORRIDOR-SERVICE":
        return robot_corridor.service_metadata(params["m"], params["a"], params["g"])["expected_e_nash"]
    if family == "CHARGE-SHARE":
        return None
    raise AssertionError(f"unknown family: {family}")


def _regenerate(entry):
    """The fixture text, regenerated purely from the entry's explicit
    benchmark_parameters (never from its filename)."""
    family = entry["benchmark_family"]
    p = entry["benchmark_parameters"]
    if family == "CYCLE-ANTI":
        return cycle_anti.generate_srml(p["n"], p["property"])
    if family == "ROBOT-CORRIDOR":
        return robot_corridor.generate_srml(p["m"], p["query"])
    if family == "PUNISH-THRESHOLD":
        return punish_threshold.generate_srml(p["d"], p["delta"], p["query"])
    if family == "CHARGE-SHARE":
        return charge_share.generate_srml(p["query"], p["n"], p["b"])
    if family == "ROBOT-CORRIDOR-SERVICE":
        return robot_corridor.generate_service_srml(p["m"], p["a"], p["g"])
    raise AssertionError(f"unknown family: {family}")


def _split(text):
    """(arena_and_payoffs, property_section) with header comments dropped."""
    body = "\n".join(line for line in text.splitlines() if not line.startswith("--"))
    arena, prop = body.split("\nproperty\n", 1)
    return arena.strip(), prop.strip()


def _parsed_property(path):
    """The exact property string solve_e_nash_mp{,_gr1} hand the checker:
    to_ltllim_syntax(''.join(game_spec.propFormula)) after a yacc parse."""
    import eve_mp
    from mean_payoff import to_ltllim_syntax
    import parsrml as game_spec
    eve_mp._reset_parsrml()
    with open(path) as f:
        eve_mp.yacc.parse(f.read())
    return to_ltllim_syntax("".join(game_spec.propFormula))


def _check_entries(name, count):
    manifest = load_manifest(os.path.join(MANIFEST_DIR, f"{name}.json"))
    assert manifest["manifest_id"] == name
    entries = manifest["entries"]
    assert len(entries) == count, (name, len(entries))
    for e in entries:
        eid = e["experiment_id"]
        for key in ("benchmark_family", "benchmark_parameters", "query_type", "temporal_mode"):
            assert e.get(key), (eid, key)
        assert "expected_result" in e, eid
        fixture = os.path.join(SRC_DIR, e["instance_path"])
        assert os.path.isfile(fixture), fixture
        assert os.path.dirname(fixture) == fx.OUT_DIR, (eid, "fixture outside final_v1")
        assert e["expected_result"] == _expected(e), eid
        if e["benchmark_family"] == "CHARGE-SHARE":
            assert e["expected_result"] is None, eid
        else:
            assert e["expected_result"] is not None, eid
        assert open(fixture).read() == _regenerate(e), (eid, "fixture != generator(parameters)")
    return entries


def check_manifests():
    manifests = {name: _check_entries(name, count) for name, count in EXPECTED_COUNTS.items()}

    all_entries = [e for entries in manifests.values() for e in entries]
    ids = Counter(e["experiment_id"] for e in all_entries)
    assert all(c == 1 for c in ids.values()), [i for i, c in ids.items() if c > 1]
    configs = Counter(
        (e["benchmark_family"], tuple(sorted(e["benchmark_parameters"].items())), e["query_type"], e["temporal_mode"])
        for e in all_entries
    )
    assert all(c == 1 for c in configs.values()), "duplicate solver configuration across manifests"

    # Every fixture in final_v1 is referenced by some main-suite entry.
    referenced = {os.path.basename(e["instance_path"]) for e in all_entries}
    assert referenced == set(os.listdir(fx.OUT_DIR)), set(os.listdir(fx.OUT_DIR)) ^ referenced
    return manifests, len(configs)


def check_smoke(manifests):
    """Each smoke entry is a main-suite configuration (identical apart from
    experiment_id/series) on a fixture that did not exist in pilot_v1,
    with an analytic expected result."""
    smoke = _check_entries(SMOKE_MANIFEST, SMOKE_COUNT)
    main_by_id = {e["experiment_id"]: e for entries in manifests.values() for e in entries}
    for e in smoke:
        assert e["experiment_id"].startswith("smoke__"), e["experiment_id"]
        twin = main_by_id[e["experiment_id"][len("smoke__"):]]
        strip = lambda x: {k: v for k, v in x.items() if k not in ("experiment_id", "series")}  # noqa: E731
        assert strip(e) == strip(twin), e["experiment_id"]
        assert e["expected_result"] is not None, e["experiment_id"]
        assert not os.path.exists(os.path.join(PILOT_DIR, os.path.basename(e["instance_path"]))), e
    families = {e["benchmark_family"] for e in smoke}
    assert families == {"ROBOT-CORRIDOR", "PUNISH-THRESHOLD", "ROBOT-CORRIDOR-SERVICE"}, families
    svc = [e for e in smoke if e["benchmark_family"] == "ROBOT-CORRIDOR-SERVICE"]
    assert all(e["temporal_mode"] == "gr1" and e["benchmark_parameters"]["a"] > 1
               and e["benchmark_parameters"]["g"] > 1 for e in svc)
    return smoke


def check_rebuild():
    """Rebuilding the package from the generators and builder reproduces
    every committed manifest byte-for-byte (fixtures are already checked
    against the generators entry-by-entry in _check_entries)."""
    for manifest_id, entries in builder.build_manifests().items():
        on_disk = open(os.path.join(MANIFEST_DIR, f"{manifest_id}.json")).read()
        assert on_disk == builder.render(manifest_id, entries), manifest_id


def check_pilot_identity():
    """Every final_v1 fixture that also exists in pilot_v1 under the same
    name is byte-identical to it (the generators have not drifted)."""
    same = []
    for name in sorted(os.listdir(fx.OUT_DIR)):
        pilot = os.path.join(PILOT_DIR, name)
        if os.path.exists(pilot):
            assert open(pilot).read() == open(os.path.join(fx.OUT_DIR, name)).read(), name
            same.append(name)
    return same


def check_cycle_anti():
    for n in fx.N_CYCLE_ANTI:
        text = open(os.path.join(fx.OUT_DIR, fx.cycle_anti_name(n))).read()
        assert text.count("\nmodule p") == n
        oracle = cycle_anti.analytic_oracle(n)
        assert oracle["nonempty"] == (n % 2 == 0)
    # n=7 follows the existing series' generator: same file shape as the
    # historical generated/ and pilot_v1/ series (checked for n<=6 above).
    return {n: cycle_anti.expected_counts(n) for n in fx.N_CYCLE_ANTI}


def check_robot_corridor():
    counts = {}
    for m in fx.M_ROBOT_CORRIDOR:
        text = open(os.path.join(fx.OUT_DIR, fx.robot_corridor_name(m))).read()
        _, prop = _split(text)
        assert prop == ":: (G F progress_1) and (G F progress_2);", prop
        counts[m] = robot_corridor.expected_counts(m)
    return counts


def check_punish_threshold(manifests):
    b1 = {(e["benchmark_parameters"]["d"], e["benchmark_parameters"]["delta"]): e
          for e in manifests["final_punishment_v1"]}
    assert set(b1) == set(fx.POINTS_PUNISH_THRESHOLD)
    rows = []
    for d, delta in fx.POINTS_PUNISH_THRESHOLD:
        entry = b1[(d, delta)]
        assert entry["query_type"] == "e_nash" and entry["temporal_mode"] == "ltl"
        assert entry["benchmark_parameters"]["query"] == "target"
        path = os.path.join(fx.OUT_DIR, fx.punish_threshold_name(d, delta))
        text = open(path).read()
        rewarded_targets = sum(1 for i in range(2 * d + 1) if f":: (P1, T{i}, 1);" in text)
        assert rewarded_targets == d + delta, (d, delta, rewarded_targets)
        # The property solve_e_nash_mp hands the checker (parsrml's token
        # join adds whitespace the checker's lexer ignores).
        parsed = _parsed_property(path)
        assert " ".join(parsed.split()) == "G F target", parsed
        rows.append((d, delta, str(punish_threshold.target_payoff(d, delta)),
                     str(punish_threshold.punishment_value(d)), punish_threshold.relation(d, delta),
                     entry["expected_result"]))
    assert [(r[4], r[5]) for r in rows] == [
        ("below", False), ("equal", True), ("above", True), ("equal", True)]
    # The requested (d=1, delta=0) point is outside the family's definition.
    try:
        punish_threshold.generate_srml(1, 0, "target")
    except ValueError as exc:
        d1_error = str(exc)
    else:
        raise AssertionError("d=1 unexpectedly accepted by the generator")
    return rows, d1_error


def check_charge_share():
    out = {}
    for n, b in fx.POINTS_CHARGE_SHARE:
        counts = charge_share.expected_counts(n, b)
        assert counts["state_count"] == (b + 1) ** 2 * 2 ** 2
        assert counts["raw_edge_count"] == (b + 1) ** 2 * 4 ** 2
        out[(n, b)] = counts
    return out


def check_service(manifests):
    pairs = {}
    for e in manifests["final_temporal_v1"]:
        p = e["benchmark_parameters"]
        pairs.setdefault((p["m"], p["a"], p["g"]), {})[e["temporal_mode"]] = e["instance_path"]
    assert set(pairs) == set(fx.POINTS_SERVICE)
    for point, modes in pairs.items():
        assert set(modes) == {"ltl", "gr1"} and modes["ltl"] == modes["gr1"], point
    series = Counter(s for e in manifests["final_temporal_v1"] for s in e["series"])
    assert series == {"C1": 10, "C2": 8}, series  # (8,1,1) counted in both

    # Parse every SRML property BEFORE importing the checker's parser (and
    # after check_punish_threshold's parses -- see main's call order):
    # ply's module-level yacc.parse always uses the most recently built
    # parser, and importing core.gr1_checker builds the LTLim one.
    checker_formulas = {
        point: _parsed_property(os.path.join(fx.OUT_DIR, fx.service_name(*point)))
        for point in fx.POINTS_SERVICE
    }
    import spot
    from core.gr1_checker import parse_gr1

    rows = []
    arena_m8 = None
    for m, a, g in fx.POINTS_SERVICE:
        path = os.path.join(fx.OUT_DIR, fx.service_name(m, a, g))
        text = open(path).read()
        arena, prop = _split(text)
        formula = robot_corridor.service_formula(m, a, g)
        assert prop == f":: {formula};"
        # Arena/payoffs identical to the plain ROBOT-CORRIDOR(m) arena.
        assert arena == _split(robot_corridor.generate_srml(m, "both"))[0]
        if m == 8:
            if arena_m8 is None:
                arena_m8 = arena
            assert arena == arena_m8, "m=8 arena differs across (a,g)"
        # Both modes receive this exact string from the same fixture.
        checker_formula = checker_formulas[(m, a, g)]
        spec = parse_gr1(checker_formula)
        assert len(spec.assumptions) == a and len(spec.guarantees) == g, (m, a, g)
        aut = spot.translate(checker_formula, "Buchi", "SBAcc")
        rows.append({
            "m": m, "a": a, "g": g,
            "assumptions": len(spec.assumptions), "guarantees": len(spec.guarantees),
            "operator_count": robot_corridor.service_metadata(m, a, g)["formula_operator_count"],
            "nbw_states": aut.num_states(), "nbw_edges": aut.num_edges(),
            "checker_formula": checker_formula,
        })
    for bad in ((8, 0, 0), (8, 9, 9)):
        try:
            robot_corridor.service_formula(*bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"{bad} unexpectedly accepted")
    return rows


def main():
    manifests, unique_configs = check_manifests()
    smoke = check_smoke(manifests)
    check_rebuild()
    pilot_same = check_pilot_identity()
    ca = check_cycle_anti()
    rc = check_robot_corridor()
    # check_service imports the LTLim parser, which replaces the SRML parser
    # behind ply's module-level yacc.parse; it must run after every other
    # _parsed_property call.
    pt, d1_error = check_punish_threshold(manifests)
    cs = check_charge_share()
    svc = check_service(manifests)

    for name, entries in list(manifests.items()) + [(SMOKE_MANIFEST, smoke)]:
        by = Counter((e["benchmark_family"], e["query_type"], e["temporal_mode"]) for e in entries)
        print(f"{name}: {len(entries)} entries {dict(sorted(by.items()))}")
    print(f"unique solver configurations across the six main manifests: {unique_configs}")
    print("all fixtures exist, live in experiments/final_v1, are all referenced, regenerate "
          "byte-identically from benchmark_parameters, and all expected_result values match current "
          "oracles (CHARGE-SHARE null)")
    print("all seven manifests rebuild byte-identically")
    print("smoke: " + ", ".join(e["experiment_id"] for e in smoke))
    print(f"byte-identical to pilot_v1 counterparts: {len(pilot_same)} ({', '.join(pilot_same)})")
    print("CYCLE-ANTI |S|,|E|: " + ", ".join(f"n={n}:{c['state_count']},{c['transition_count']}" for n, c in ca.items()))
    print("ROBOT-CORRIDOR |S|,|E|: " + ", ".join(f"m={m}:{c['state_count']},{c['transition_count']}" for m, c in rc.items()))
    print("PUNISH-THRESHOLD, E-Nash on 'G F target' (d, delta, t, v, relation, expected):")
    for row in pt:
        print("  ", row)
    print(f"PUNISH-THRESHOLD d=1 rejected by generator: {d1_error}")
    print("CHARGE-SHARE: " + ", ".join(f"{k}: states={v['state_count']} raw_edges={v['raw_edge_count']}" for k, v in cs.items()))
    print("SERVICE (m,a,g): parse_gr1 |A|,|G| ; operator count ; Spot NBW states/edges of the property")
    for r in svc:
        print(f"   ({r['m']},{r['a']},{r['g']}): {r['assumptions']},{r['guarantees']} ; "
              f"{r['operator_count']} ; {r['nbw_states']}/{r['nbw_edges']}")
    print("SERVICE: m=8 arena byte-identical across (a,g); every ltl/gr1 pair shares one fixture and "
          "one checker formula; (8,1,1) listed once per mode, tagged C1+C2")


if __name__ == "__main__":
    main()
