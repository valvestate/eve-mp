# -*- coding: utf-8 -*-
"""Builds the tiny smoke-test manifest for the EVE-MP sweep runner
(runner.py): CYCLE-ANTI(2) NON-EMPTINESS, ROBOT-CORRIDOR(2) E-NASH
(query 'both' -- the same file robot_corridor.write_files already uses
for NON-EMPTINESS too), and one small temporal LTL instance
(ROBOT-CORRIDOR(2) SERVICE(1,1) E-NASH).

Every expected_result here comes from that benchmark family's own
EXISTING analytic-oracle function (benchmarks.cycle_anti.analytic_oracle
/ benchmarks.robot_corridor.analytic_oracle / .service_metadata) --
this script never invents new ground truth, and runner.py never
re-derives or re-parses any of it (see runner.py's own module
docstring for why that split exists: benchmark-family-specific oracle
resolution belongs at manifest-construction time, not in the generic
runner).

No existing write_files()-style helper writes SERVICE/ALLOC/LTL-RESP
instances to disk (robot_corridor.write_files only covers the base
both/either/cleared queries) -- reusing generate_service_srml/
service_metadata (both existing, unmodified) and writing that one extra
file here is the smallest way to get a concrete on-disk instance for
this smoke manifest without adding a new benchmark-module writer for a
one-off instance.

Run with (from eve-py/src, inside the eve-mp conda env):
    python -m sweep.build_smoke_manifest [--out PATH]
"""
import argparse
import json
import os
import sys

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC_DIR)

from benchmarks import cycle_anti, robot_corridor  # noqa: E402

GEN_DIR = os.path.join(SRC_DIR, "experiments", "generated")


def build_entries():
    entries = []

    # 1. CYCLE-ANTI(2), NON-EMPTINESS
    cycle_anti.write_files(2, GEN_DIR)
    ca_oracle = cycle_anti.analytic_oracle(2)
    entries.append({
        "experiment_id": "cycle_anti_2_nonemptiness",
        "benchmark_family": "CYCLE-ANTI",
        "benchmark_parameters": {"n": 2},
        "instance_path": os.path.relpath(os.path.join(GEN_DIR, "cycle_anti_2.rml"), SRC_DIR),
        "query_type": "nonemptiness",
        "temporal_mode": "ltl",
        "expected_result": ca_oracle["nonempty"],
    })

    # 2. ROBOT-CORRIDOR(2), E-NASH (query 'both')
    robot_corridor.write_files(2, GEN_DIR)
    rc_oracle = robot_corridor.analytic_oracle(2)
    entries.append({
        "experiment_id": "robot_corridor_2_e_nash_both",
        "benchmark_family": "ROBOT-CORRIDOR",
        "benchmark_parameters": {"m": 2, "query": "both"},
        "instance_path": os.path.relpath(os.path.join(GEN_DIR, "robot_corridor_2.rml"), SRC_DIR),
        "query_type": "e_nash",
        "temporal_mode": "ltl",
        "expected_result": rc_oracle["e_nash_both"],
    })

    # 3. One small temporal LTL instance: ROBOT-CORRIDOR(2) SERVICE(1,1), E-NASH.
    service_path = os.path.join(GEN_DIR, "robot_corridor_service_2_1_1.rml")
    with open(service_path, "w") as f:
        f.write(robot_corridor.generate_service_srml(2, 1, 1))
    service_meta = robot_corridor.service_metadata(2, 1, 1)
    entries.append({
        "experiment_id": "robot_corridor_2_service_1_1_e_nash",
        "benchmark_family": "ROBOT-CORRIDOR-SERVICE",
        "benchmark_parameters": {"m": 2, "a": 1, "g": 1},
        "instance_path": os.path.relpath(service_path, SRC_DIR),
        "query_type": "e_nash",
        "temporal_mode": "ltl",
        "expected_result": service_meta["expected_e_nash"],
    })

    return entries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", default=os.path.join(os.path.dirname(__file__), "manifests", "smoke_v1.json"),
        help="Output manifest JSON path.",
    )
    args = parser.parse_args()

    manifest = {"manifest_id": "smoke_v1", "entries": build_entries()}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(manifest, f, indent=2)
    print(f"Wrote {len(manifest['entries'])} entries to {args.out}")


if __name__ == "__main__":
    main()
