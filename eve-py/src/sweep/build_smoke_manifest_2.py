# -*- coding: utf-8 -*-
"""Builds the second smoke-test manifest for the EVE-MP sweep runner
(runner.py): one PUNISH-THRESHOLD instance, one GR(1) temporal instance,
and one CHARGE-SHARE instance -- all chosen small enough to normally
complete quickly (see this session's report for observed timings).

As with build_smoke_manifest.py, every expected_result comes from that
benchmark family's own EXISTING analytic-oracle function where one
exists; this script never invents new ground truth, and runner.py never
re-derives or re-parses any of it.

Per this session's explicit instruction: does NOT touch any already-
committed generated fixture. CHARGE-SHARE(2,2) NON-EMPTINESS reuses
eve-py/src/experiments/generated/charge_share_2_2_nonempty.rml exactly
as already committed (no charge_share.write_files() call here, unlike
the CYCLE-ANTI/ROBOT-CORRIDOR entries in build_smoke_manifest.py's
first manifest -- charge_share.py has no analytic_oracle() function at
all, so CHARGE-SHARE's expected_result is left null, honestly recording
"no proven ground truth available" rather than guessing one). The
ROBOT-CORRIDOR-SERVICE(2,1,1) instance file was already written (and is
still untracked, never committed) by build_smoke_manifest.py's own run
in this same session -- reused here unmodified for the GR(1) entry,
NOT regenerated. Only the PUNISH-THRESHOLD instance is newly written
here, since no committed fixture for that family exists to conflict
with (benchmarks/punish_threshold.py's own generate_srml/analytic_oracle,
both existing and unmodified).

Run with (from eve-py/src, inside the eve-mp conda env):
    python -m sweep.build_smoke_manifest_2 [--out PATH]
"""
import argparse
import json
import os
import sys

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC_DIR)

from benchmarks import punish_threshold, robot_corridor  # noqa: E402

GEN_DIR = os.path.join(SRC_DIR, "experiments", "generated")


def build_entries():
    entries = []

    # 1. PUNISH-THRESHOLD(d=2, delta=0), NON-EMPTINESS. d=2 is the
    # family's smallest valid size; this exact (d, delta) instance
    # completed in ~24s total in this session's earlier profiling smoke
    # test (dominated by punishment-value computation, not the checker)
    # -- "reasonable" for a smoke run, unlike CHARGE-SHARE(3,1)/(3,2).
    pt_path = os.path.join(GEN_DIR, "punish_threshold_2_0_target.rml")
    with open(pt_path, "w") as f:
        f.write(punish_threshold.generate_srml(2, 0, "target"))
    pt_oracle = punish_threshold.analytic_oracle(0)
    entries.append({
        "experiment_id": "punish_threshold_2_0_nonemptiness",
        "benchmark_family": "PUNISH-THRESHOLD",
        "benchmark_parameters": {"d": 2, "delta": 0, "query": "target"},
        "instance_path": os.path.relpath(pt_path, SRC_DIR),
        "query_type": "nonemptiness",
        "temporal_mode": "ltl",
        "expected_result": pt_oracle["nonempty"],
    })

    # 2. One GR(1) temporal instance: ROBOT-CORRIDOR(2) SERVICE(1,1),
    # E-NASH, via the direct GR(1) backend (eve_mp.py --temporal-mode
    # gr1, added this session). Reuses the SAME untracked instance file
    # build_smoke_manifest.py's first manifest already wrote (never
    # regenerated here) -- the only difference from that manifest's own
    # "temporal LTL instance" entry is temporal_mode.
    service_path = os.path.join(GEN_DIR, "robot_corridor_service_2_1_1.rml")
    if not os.path.exists(service_path):
        with open(service_path, "w") as f:
            f.write(robot_corridor.generate_service_srml(2, 1, 1))
    service_meta = robot_corridor.service_metadata(2, 1, 1)
    entries.append({
        "experiment_id": "robot_corridor_2_service_1_1_e_nash_gr1",
        "benchmark_family": "ROBOT-CORRIDOR-SERVICE",
        "benchmark_parameters": {"m": 2, "a": 1, "g": 1},
        "instance_path": os.path.relpath(service_path, SRC_DIR),
        "query_type": "e_nash",
        "temporal_mode": "gr1",
        "expected_result": service_meta["expected_e_nash"],
    })

    # 3. One CHARGE-SHARE instance: (2,2) NON-EMPTINESS, the smallest
    # CHARGE-SHARE size (the family's own "realistic case study" default
    # is (3,2), documented in charge_share.py as taking ~50-60s just for
    # Arena2LTS and not finishing punishment-solving within 10+ minutes;
    # (2,2) completed this session's earlier smoke test in ~4.1s).
    # Reuses the ALREADY-COMMITTED charge_share_2_2_nonempty.rml exactly
    # as-is -- no write_files() call, per this session's explicit
    # instruction not to touch committed fixtures. charge_share.py has
    # no analytic_oracle() function (it is documented as a case study
    # without independently-proven E-Nash/A-Nash/Non-Emptiness ground
    # truth, unlike CYCLE-ANTI/ROBOT-CORRIDOR/PUNISH-THRESHOLD), so
    # expected_result is honestly left null rather than guessed.
    entries.append({
        "experiment_id": "charge_share_2_2_nonemptiness",
        "benchmark_family": "CHARGE-SHARE",
        "benchmark_parameters": {"n": 2, "b": 2},
        "instance_path": os.path.relpath(
            os.path.join(GEN_DIR, "charge_share_2_2_nonempty.rml"), SRC_DIR),
        "query_type": "nonemptiness",
        "temporal_mode": "ltl",
        "expected_result": None,
    })

    return entries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", default=os.path.join(os.path.dirname(__file__), "manifests", "smoke_v2.json"),
        help="Output manifest JSON path.",
    )
    args = parser.parse_args()

    manifest = {"manifest_id": "smoke_v2", "entries": build_entries()}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(manifest, f, indent=2)
    print(f"Wrote {len(manifest['entries'])} entries to {args.out}")


if __name__ == "__main__":
    main()
