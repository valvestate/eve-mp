# -*- coding: utf-8 -*-
"""Builds the EVE-MP pilot experiment manifest (runner.py-compatible):
CYCLE-ANTI(n) for n in {2,3,4,5,6,8}, ROBOT-CORRIDOR(m) for m in
{2,3,4,5,6,8}, PUNISH-THRESHOLD(d,delta=0) for d in {2,3} (NON-EMPTINESS
only, per this session's explicit "do not broaden this family yet"),
CHARGE-SHARE(n,b) for the monotonic b-axis sequence (2,2)/(2,3)/(2,4),
and ROBOT-CORRIDOR-SERVICE(m,1,1) for m in {2,3,4} paired LTL/GR(1).

Every expected_result comes from that family's own EXISTING
analytic-oracle/metadata function (imported, never re-derived); CHARGE-
SHARE has no such function (documented case study, no proven ground
truth), so its expected_result is left null rather than guessed -- see
this session's report for the reasoning.

Deliberately does NOT generate, write, or overwrite any benchmark
fixture, and does NOT invoke eve_mp.py/main.py/any solver. The dedicated,
uniform fixture set is generated separately by ``sweep.prepare_pilot_fixtures``.
This builder only reads those files' presence and calls each family's pure
metadata/oracle functions (no arena construction, no solving).

`fixture_status` and `generation_reference` are extra fields runner.py
does not read (it only reads instance_path/query_type/temporal_mode/
benchmark_family/benchmark_parameters/expected_result/experiment_id) --
harmless provenance for whoever runs the generation step later.

Run with (from eve-py/src, inside the eve-mp conda env -- this only
imports benchmark generator modules and does file-existence checks, no
solving):
    python -m sweep.build_pilot_manifest [--out PATH]
"""
import argparse
import json
import os
import sys

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC_DIR)

from benchmarks import cycle_anti, punish_threshold, robot_corridor  # noqa: E402

GEN_DIR = os.path.join(SRC_DIR, "experiments", "pilot_v1")


def _rel(path):
    return os.path.relpath(path, SRC_DIR)


def _status(path):
    return "present" if os.path.exists(path) else "missing"


def _cycle_anti_entries():
    entries = []
    for n in (2, 3, 4, 5, 6, 8):
        oracle = cycle_anti.analytic_oracle(n)
        path = os.path.join(GEN_DIR, f"cycle_anti_{n}.rml")
        status = _status(path)
        gen_ref = None if status == "present" else f"python -m benchmarks.cycle_anti {n}"
        params = {"n": n, "property": "zero_0"}
        for query_type, expected in (
            ("nonemptiness", oracle["nonempty"]),
            ("e_nash", oracle["e_nash_zero_0"]),
            ("a_nash", oracle["a_nash_zero_0"]),
        ):
            entries.append({
                "experiment_id": f"cycle_anti_{n}_zero_0_{query_type}",
                "benchmark_family": "CYCLE-ANTI",
                "benchmark_parameters": params,
                "instance_path": _rel(path),
                "fixture_status": status,
                "generation_reference": gen_ref,
                "query_type": query_type,
                "temporal_mode": "ltl",
                "expected_result": expected,
            })
    return entries


def _robot_corridor_entries():
    entries = []
    for m in (2, 3, 4, 5, 6, 8):
        oracle = robot_corridor.analytic_oracle(m)
        path = os.path.join(GEN_DIR, f"robot_corridor_{m}.rml")  # query="both"
        status = _status(path)
        gen_ref = None if status == "present" else f"python -m benchmarks.robot_corridor {m}"
        params = {"m": m, "query": "both"}
        for query_type, expected in (
            ("nonemptiness", oracle["nonempty"]),
            ("e_nash", oracle["e_nash_both"]),
            ("a_nash", oracle["a_nash_both"]),
        ):
            entries.append({
                "experiment_id": f"robot_corridor_{m}_both_{query_type}",
                "benchmark_family": "ROBOT-CORRIDOR",
                "benchmark_parameters": params,
                "instance_path": _rel(path),
                "fixture_status": status,
                "generation_reference": gen_ref,
                "query_type": query_type,
                "temporal_mode": "ltl",
                "expected_result": expected,
            })
    return entries


def _punish_threshold_entries():
    # NON-EMPTINESS only, d in {2,3}, delta=0. Use the generator's native
    # target-variant filename: punish_threshold_{d}_{tag}.rml.
    entries = []
    oracle = punish_threshold.analytic_oracle(0)  # delta=0; oracle is delta-only, d-independent
    for d in (2, 3):
        path = os.path.join(GEN_DIR, f"punish_threshold_{d}_0.rml")
        status = _status(path)
        gen_ref = None if status == "present" else (
            f"python -m benchmarks.punish_threshold {d} --delta 0 "
            f"--out-dir experiments/pilot_v1"
        )
        entries.append({
            "experiment_id": f"punish_threshold_{d}_0_nonemptiness",
            "benchmark_family": "PUNISH-THRESHOLD",
            "benchmark_parameters": {"d": d, "delta": 0, "query": "target"},
            "instance_path": _rel(path),
            "fixture_status": status,
            "generation_reference": gen_ref,
            "query_type": "nonemptiness",
            "temporal_mode": "ltl",
            "expected_result": oracle["nonempty"],
        })
    return entries


def _charge_share_entries():
    # (n=2,b) sequence 2/3/4: single-axis (b), n held fixed -- the cleanest
    # interpretable punishment-value scaling axis per this session's
    # analysis (n couples arena size with coalition/solver combinatorics;
    # b grows arena size alone). b=3/4 use the generator's generic battery-
    # level support; structure is checked independently by
    # validate_pilot_package.py. Verdicts remain deliberately unoracled.
    entries = []
    for n, b in ((2, 2), (2, 3), (2, 4)):
        path = os.path.join(GEN_DIR, f"charge_share_{n}_{b}_nonempty.rml")
        status = _status(path)
        gen_ref = None if status == "present" else (
            f"benchmarks.charge_share.generate_srml('nonempty', {n}, {b}) "
            f"written to experiments/pilot_v1/charge_share_{n}_{b}_nonempty.rml"
        )
        entries.append({
            "experiment_id": f"charge_share_{n}_{b}_nonemptiness",
            "benchmark_family": "CHARGE-SHARE",
            "benchmark_parameters": {"n": n, "b": b, "query": "nonempty"},
            "instance_path": _rel(path),
            "fixture_status": status,
            "generation_reference": gen_ref,
            "query_type": "nonemptiness",
            "temporal_mode": "ltl",
            "expected_result": None,  # no analytic_oracle() exists for CHARGE-SHARE
        })
    return entries


def _robot_corridor_service_entries():
    entries = []
    for m in (2, 3, 4):
        meta = robot_corridor.service_metadata(m, 1, 1)
        path = os.path.join(GEN_DIR, f"robot_corridor_service_{m}_1_1.rml")
        status = _status(path)
        gen_ref = None if status == "present" else f"robot_corridor.generate_service_srml({m}, 1, 1)"
        params = {"m": m, "a": 1, "g": 1}
        for temporal_mode in ("ltl", "gr1"):
            entries.append({
                "experiment_id": f"robot_corridor_{m}_service_1_1_e_nash_{temporal_mode}",
                "benchmark_family": "ROBOT-CORRIDOR-SERVICE",
                "benchmark_parameters": params,
                "instance_path": _rel(path),
                "fixture_status": status,
                "generation_reference": gen_ref,
                "query_type": "e_nash",
                "temporal_mode": temporal_mode,
                "expected_result": meta["expected_e_nash"],
            })
    return entries


def build_entries():
    return (
        _cycle_anti_entries()
        + _robot_corridor_entries()
        + _punish_threshold_entries()
        + _charge_share_entries()
        + _robot_corridor_service_entries()
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--out", default=os.path.join(os.path.dirname(__file__), "manifests", "pilot_v1.json"),
        help="Output manifest JSON path.",
    )
    args = parser.parse_args()

    manifest = {"manifest_id": "pilot_v1", "entries": build_entries()}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(manifest, f, indent=2)
    present = sum(1 for e in manifest["entries"] if e["fixture_status"] == "present")
    missing = len(manifest["entries"]) - present
    print(f"Wrote {len(manifest['entries'])} entries to {args.out} "
          f"({present} with existing fixtures, {missing} needing generation).")


if __name__ == "__main__":
    main()
