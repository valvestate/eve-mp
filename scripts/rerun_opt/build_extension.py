#!/usr/bin/env python3
"""Fixtures and manifests for rerun_opt_extension_v1 (step 6 of the rerun).

    cd eve-py/src && python ../../scripts/rerun_opt/build_extension.py

Every expected_result is justified in docs/rerun_opt_oracles.md (committed
with this script, before any extension run). Before generating a new size,
each generator is checked to reproduce the largest EXISTING fixture of its
series byte for byte, so the extension uses the same model as the main
suite / Praline case study:

  CYCLE-ANTI      n = 9..12      reproduce experiments/final_v1/cycle_anti_8.rml
  ROBOT-CORRIDOR  m = 28..64 (+4) reproduce experiments/final_v1/robot_corridor_24.rml
  CHARGE-SHARE    b = 4..8       reproduce charge_share_2_{2,3,4}_nonempty.rml and
                                 charge_share_2_{2,3}_both_work.rml
  PRALINE power   2p L6..L10, 3p L6..L8   reproduce the L5 fixtures (2p and 3p)

One manifest per (series, size): sweep/manifests/rerun_opt_ext/<series>__<size>.json,
entries in the same format as the original manifests, without a per-entry
measured_reps (scripts/rerun_opt/extension_driver.py runs 1 rep, then 5).
CHARGE-SHARE Non-Emptiness starts at b = 5 (b = 4 is in final_charge_share_v1).
"""
import json
import os
import sys

HERE = os.getcwd()
sys.path.insert(0, HERE)
from benchmarks import charge_share, cycle_anti, robot_corridor  # noqa: E402
from benchmarks.praline_games import POWER  # noqa: E402
from sweep.build_praline_manifests import instance_entries  # noqa: E402

FIX = os.path.join("experiments", "rerun_opt_ext_v1")
MAN = os.path.join("sweep", "manifests", "rerun_opt_ext")
SERIES = {
    "cycle_anti": list(range(9, 13)),
    "robot_corridor": list(range(28, 65, 4)),
    "charge_share": list(range(4, 9)),
    "praline_power_2p": list(range(6, 11)),
    "praline_power_3p": list(range(6, 9)),
}


def write_new(path, text):
    if os.path.exists(path):
        if open(path).read() != text:
            raise SystemExit(f"refusing to overwrite different file {path}")
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def same(path, text):
    if open(path).read() != text:
        raise SystemExit(f"generator does not reproduce {path}")
    print(f"reproduced {path}")


def both_work(b):
    t = charge_share.generate_srml("nonempty", 2, b)
    t = t.replace("Specification embedded in this file (nonempty): true",
                  "Specification embedded in this file (both_work): (G F work_1) and (G F work_2)")
    return t.replace("property\n:: true;", "property\n:: (G F work_1) and (G F work_2);")


def manifest(series, size, entries):
    for e in entries:
        e.setdefault("series", ["rerun_opt_extension"])
        e.setdefault("fixture_status", "present")
        e.setdefault("temporal_mode", "ltl")
        e.pop("measured_reps", None)  # repetitions come from the driver (1, then 5)
    text = json.dumps({"manifest_id": f"rerun_opt_ext__{series}__{size}",
                       "description": f"rerun_opt_extension_v1: {series} at size {size}",
                       "entries": entries}, indent=2) + "\n"
    write_new(os.path.join(MAN, f"{series}__{size}.json"), text)


def main():
    # --- reproduce existing fixtures first
    same("experiments/final_v1/cycle_anti_8.rml", cycle_anti.generate_srml(8, "zero_0"))
    same("experiments/final_v1/robot_corridor_24.rml", robot_corridor.generate_srml(24, "both"))
    for b in (2, 3, 4):
        same(f"experiments/final_v1/charge_share_2_{b}_nonempty.rml", charge_share.generate_srml("nonempty", 2, b))
    for b in (2, 3):
        same(f"experiments/charge_share_enash_v1/charge_share_2_{b}_both_work.rml", both_work(b))
    # instance_entries writes its fixtures with _write_new, which refuses to
    # overwrite a DIFFERENT existing file: regenerating the L5 instances is a
    # byte-for-byte check of every L5 fixture (and of the oracle's queries).
    known = {e["experiment_id"]: e for m in ("praline_examples_v1", "praline_scaling_v1")
             for e in json.load(open(f"sweep/manifests/{m}.json"))["entries"]}
    for n, src in ((2, "power_control_22.game with the constant set to 5"), (3, "power_control.game")):
        entries, _w, _s = instance_entries(POWER, n, 5, src)
        for e in entries:
            old = known[e["experiment_id"]]
            assert (old["expected_result"], old["query_type"], old["instance_path"]) == \
                (e["expected_result"], e["query_type"], e["instance_path"]), e["experiment_id"]
        print(f"reproduced praline power control {n}p L5 ({len(entries)} queries)")

    for n in SERIES["cycle_anti"]:
        rel = os.path.join(FIX, f"cycle_anti_{n}.rml")
        write_new(rel, cycle_anti.generate_srml(n, "zero_0"))
        even = n % 2 == 0
        manifest("cycle_anti", n, [
            {"experiment_id": f"cycle_anti_{n}_zero_0_{q}", "benchmark_family": "CYCLE-ANTI",
             "benchmark_parameters": {"n": n, "property": "zero_0"}, "instance_path": rel,
             "query_type": q, "expected_result": x}
            for q, x in (("nonemptiness", even), ("e_nash", even), ("a_nash", not even))])

    for m in SERIES["robot_corridor"]:
        rel = os.path.join(FIX, f"robot_corridor_{m}.rml")
        write_new(rel, robot_corridor.generate_srml(m, "both"))
        manifest("robot_corridor", m, [
            {"experiment_id": f"robot_corridor_{m}_both_{q}", "benchmark_family": "ROBOT-CORRIDOR",
             "benchmark_parameters": {"m": m, "query": "both"}, "instance_path": rel,
             "query_type": q, "expected_result": x}
            for q, x in (("nonemptiness", True), ("e_nash", True), ("a_nash", False))])

    for b in SERIES["charge_share"]:
        ne = os.path.join(FIX, f"charge_share_2_{b}_nonempty.rml")
        bw = os.path.join(FIX, f"charge_share_2_{b}_both_work.rml")
        entries = []
        if b >= 5:
            write_new(ne, charge_share.generate_srml("nonempty", 2, b))
            entries.append({"experiment_id": f"charge_share_2_{b}_nonemptiness", "benchmark_family": "CHARGE-SHARE",
                            "benchmark_parameters": {"n": 2, "b": b, "query": "nonempty"}, "instance_path": ne,
                            "query_type": "nonemptiness", "expected_result": True})
        write_new(bw, both_work(b))
        for q in ("e_nash", "a_nash"):
            entries.append({"experiment_id": f"charge_share_2_{b}_{q}_both_work_ltl", "benchmark_family": "CHARGE-SHARE",
                            "benchmark_parameters": {"n": 2, "b": b, "query": "both_work"}, "instance_path": bw,
                            "query_type": q, "expected_result": True})
        manifest("charge_share", b, entries)

    for n, key in ((2, "praline_power_2p"), (3, "praline_power_3p")):
        for L in SERIES[key]:
            src = f"power_control{'_22' if n == 2 else ''}.game with the constant set to {L}"
            entries, _w, summary = instance_entries(POWER, n, L, src)
            for e in entries:
                e["series"] = ["rerun_opt_extension"]
            manifest(key, L, entries)
            write_new(os.path.join(MAN, f"{key}__{L}.oracle.json"), json.dumps(summary, indent=2) + "\n")
            print(f"{key} L={L}: {len(entries)} queries, equilibria {summary['equilibrium_payoffs'][:4]}")


if __name__ == "__main__":
    main()
