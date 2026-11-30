# -*- coding: utf-8 -*-
"""Builds the six final_v1 experiment manifests (runner.py-compatible),
one per repetition policy:

  final_cycle_core_v1.json      A1  CYCLE-ANTI n=2..6, N/E/A
  final_cycle_boundary_v1.json  A2  CYCLE-ANTI n=7,8, N/E/A
  final_robot_corridor_v1.json  A3  ROBOT-CORRIDOR m=2,4,6,8,12,16,20,24 (both), N/E/A
  final_punishment_v1.json      B1  PUNISH-THRESHOLD, E-Nash on GF target
  final_charge_share_v1.json    B2  CHARGE-SHARE (2,2)/(2,3)/(2,4), N only, unoracled
  final_temporal_v1.json        C1+C2 ROBOT-CORRIDOR-SERVICE, E-Nash, paired ltl/gr1

plus final_package_smoke_v1.json: three main-suite configurations on
fixtures new since pilot_v1, run once before the main batches to check
that they parse and execute through their intended paths.

B1 uses E-Nash rather than NON-EMPTINESS: NON-EMPTINESS checks the
formula "true", so the delta-controlled below/equal/above relation to
the punishment value cannot change its verdict, whereas E-Nash(GF target)
flips from NO (delta=-1) to YES (delta=0,+1).

Repetition counts and timeouts are NOT encoded here -- they belong to
FINAL_V1_RUN_PROTOCOL.md. C1 and C2 share the (m=8, a=1, g=1) point; it
appears exactly once per temporal mode, tagged with both series.

As with build_pilot_manifest.py, every expected_result comes from the
family's own analytic-oracle/metadata function (imported, never
re-derived), CHARGE-SHARE's stays null, and this builder only reads
fixture presence -- it generates nothing (see prepare_final_fixtures.py)
and invokes no solver. `series` and `fixture_status` are provenance
fields runner.py ignores.

Run with (from eve-py/src, inside the eve-mp conda env):
    python -m sweep.build_final_manifests [--out-dir DIR]
"""
import argparse
import json
import os
import sys

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC_DIR)

from benchmarks import cycle_anti, punish_threshold, robot_corridor  # noqa: E402
from sweep import prepare_final_fixtures as fx  # noqa: E402

GEN_DIR = fx.OUT_DIR


def _fixture(name):
    path = os.path.join(GEN_DIR, name)
    return os.path.relpath(path, SRC_DIR), ("present" if os.path.exists(path) else "missing")


def _entry(experiment_id, series, family, params, fixture_name, query_type, temporal_mode, expected):
    instance_path, status = _fixture(fixture_name)
    return {
        "experiment_id": experiment_id,
        "series": series,
        "benchmark_family": family,
        "benchmark_parameters": params,
        "instance_path": instance_path,
        "fixture_status": status,
        "query_type": query_type,
        "temporal_mode": temporal_mode,
        "expected_result": expected,
    }


def _cycle_anti_entries(ns, series):
    entries = []
    for n in ns:
        oracle = cycle_anti.analytic_oracle(n)
        for query_type, expected in (
            ("nonemptiness", oracle["nonempty"]),
            ("e_nash", oracle["e_nash_zero_0"]),
            ("a_nash", oracle["a_nash_zero_0"]),
        ):
            entries.append(_entry(
                f"cycle_anti_{n}_zero_0_{query_type}", [series], "CYCLE-ANTI",
                {"n": n, "property": "zero_0"}, fx.cycle_anti_name(n), query_type, "ltl", expected,
            ))
    return entries


def _robot_corridor_entries():
    entries = []
    for m in fx.M_ROBOT_CORRIDOR:
        oracle = robot_corridor.analytic_oracle(m)
        for query_type, expected in (
            ("nonemptiness", oracle["nonempty"]),
            ("e_nash", oracle["e_nash_both"]),
            ("a_nash", oracle["a_nash_both"]),
        ):
            entries.append(_entry(
                f"robot_corridor_{m}_both_{query_type}", ["A3"], "ROBOT-CORRIDOR",
                {"m": m, "query": "both"}, fx.robot_corridor_name(m), query_type, "ltl", expected,
            ))
    return entries


def _punish_threshold_entries():
    entries = []
    for d, delta in fx.POINTS_PUNISH_THRESHOLD:
        tag = punish_threshold._delta_tag(delta)
        entries.append(_entry(
            f"punish_threshold_{d}_{tag}_target_e_nash", ["B1"], "PUNISH-THRESHOLD",
            {"d": d, "delta": delta, "query": "target"}, fx.punish_threshold_name(d, delta),
            "e_nash", "ltl", punish_threshold.analytic_oracle(delta)["e_nash_target"],
        ))
    return entries


def _charge_share_entries():
    return [
        _entry(
            f"charge_share_{n}_{b}_nonemptiness", ["B2"], "CHARGE-SHARE",
            {"n": n, "b": b, "query": "nonempty"}, fx.charge_share_name(n, b),
            "nonemptiness", "ltl", None,  # no analytic_oracle() exists for CHARGE-SHARE
        )
        for n, b in fx.POINTS_CHARGE_SHARE
    ]


def _service_series(m, a, g):
    series = []
    if (a, g) == (1, 1):
        series.append("C1")
    if m == 8:
        series.append("C2")
    return series


def _temporal_entries():
    entries = []
    for m, a, g in fx.POINTS_SERVICE:
        expected = robot_corridor.service_metadata(m, a, g)["expected_e_nash"]
        for temporal_mode in ("ltl", "gr1"):
            entries.append(_entry(
                f"robot_corridor_{m}_service_{a}_{g}_e_nash_{temporal_mode}", _service_series(m, a, g),
                "ROBOT-CORRIDOR-SERVICE", {"m": m, "a": a, "g": g}, fx.service_name(m, a, g),
                "e_nash", temporal_mode, expected,
            ))
    return entries


# Smoke cases, each a main-suite configuration on a fixture that did not
# exist in pilot_v1: ROBOT-CORRIDOR beyond the pilot's m<=8, the corrected
# B1's E-Nash target query on a newly generated delta, and the direct
# GR(1) path on a SERVICE spec with a,g>1.
SMOKE_EXPERIMENT_IDS = (
    "robot_corridor_12_both_e_nash",
    "punish_threshold_2_n1_target_e_nash",
    "robot_corridor_8_service_2_2_e_nash_gr1",
)


def build_main_manifests():
    return {
        "final_cycle_core_v1": _cycle_anti_entries((2, 3, 4, 5, 6), "A1"),
        "final_cycle_boundary_v1": _cycle_anti_entries((7, 8), "A2"),
        "final_robot_corridor_v1": _robot_corridor_entries(),
        "final_punishment_v1": _punish_threshold_entries(),
        "final_charge_share_v1": _charge_share_entries(),
        "final_temporal_v1": _temporal_entries(),
    }


def _smoke_entries(main):
    by_id = {e["experiment_id"]: e for entries in main.values() for e in entries}
    smoke = []
    for experiment_id in SMOKE_EXPERIMENT_IDS:
        entry = dict(by_id[experiment_id])
        entry["experiment_id"] = f"smoke__{experiment_id}"
        entry["series"] = ["SMOKE"] + entry["series"]
        smoke.append(entry)
    return smoke


def build_manifests():
    main = build_main_manifests()
    return {**main, "final_package_smoke_v1": _smoke_entries(main)}


def render(manifest_id, entries):
    return json.dumps({"manifest_id": manifest_id, "entries": entries}, indent=2) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--out-dir", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "manifests"),
        help="Directory to write the seven manifest JSON files into.",
    )
    args = parser.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    for manifest_id, entries in build_manifests().items():
        path = os.path.join(args.out_dir, f"{manifest_id}.json")
        with open(path, "w") as f:
            f.write(render(manifest_id, entries))
        missing = sum(1 for e in entries if e["fixture_status"] != "present")
        print(f"Wrote {len(entries)} entries to {path} ({missing} missing fixtures).")


if __name__ == "__main__":
    main()
