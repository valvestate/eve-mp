# -*- coding: utf-8 -*-
"""Build the CAV 2027 review-experiment fixtures and manifests (items 9-12).

Run from eve-py/src:  python -m sweep.build_review_manifests

Writes:
  experiments/review_v1/*.rml                     (item 10 fixtures, ROBOT-CORRIDOR m=2)
  sweep/manifests/review_ablation_v1.json         (item 9)
  sweep/manifests/review_gr1_validation_v1.json   (item 10)
  sweep/manifests/review_witness_v1.json          (item 11, exports)
  sweep/manifests/review_witness_timing_v1.json   (item 11, default vs --witness-out timing)
  sweep/manifests/review_charge_anash_v1.json     (item 12)

Every expected_result is fixed here, before any run, and justified in
docs/review_experiments_oracles.md. Entries reused from the paper's
manifests keep the paper's expected answers verbatim (copied from those
manifest files, not re-derived). Item 12 has no expected answer (null).
Existing files are never overwritten.
"""
import copy
import json
import os
import sys

from benchmarks import robot_corridor as rc

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFESTS = os.path.join(SRC, "sweep", "manifests")
FIXTURES = os.path.join("experiments", "review_v1")


def _load_entries(name):
    with open(os.path.join(MANIFESTS, name)) as f:
        return {e["experiment_id"]: e for e in json.load(f)["entries"]}


def _reuse(manifest, source_id, **changes):
    e = copy.deepcopy(_load_entries(manifest)[source_id])
    e["source_manifest"] = manifest
    e["source_experiment_id"] = source_id
    e.update(changes)
    return e


def _write_new(path, text):
    if os.path.exists(path):
        with open(path) as f:
            if f.read() == text:
                return
        raise SystemExit(f"refusing to overwrite existing, different file {path}")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def _write_manifest(manifest_id, description, entries):
    ids = [e["experiment_id"] for e in entries]
    assert len(ids) == len(set(ids)), "duplicate experiment ids"
    text = json.dumps({"manifest_id": manifest_id, "description": description, "entries": entries}, indent=2) + "\n"
    _write_new(os.path.join(MANIFESTS, f"{manifest_id}.json"), text)


# ---------------------------------------------------------------- item 9
ABLATION_INSTANCES = [
    ("final_cycle_core_v1.json", "cycle_anti_4_zero_0_e_nash", None),
    ("final_cycle_core_v1.json", "cycle_anti_5_zero_0_e_nash", None),
    ("final_punishment_v1.json", "punish_threshold_2_0_target_e_nash", 3),
    ("final_punishment_v1.json", "punish_threshold_2_n1_target_e_nash", 3),
    ("final_robot_corridor_v1.json", "robot_corridor_8_both_e_nash", None),
    ("final_temporal_v1.json", "robot_corridor_8_service_8_8_e_nash_gr1", None),
    ("final_temporal_v1.json", "robot_corridor_8_service_8_8_e_nash_ltl", None),
]


def ablation_entries():
    out = []
    for manifest, eid, reps in ABLATION_INSTANCES:
        for mode in ("hybrid", "smt-only"):
            e = _reuse(manifest, eid, experiment_id=f"{eid}__{mode.replace('-', '_')}",
                       series=["review_ablation"], feasibility_mode=mode)
            if reps is not None:
                e["measured_reps"] = reps
            out.append(e)
    return out


# ---------------------------------------------------------------- item 10
GR1_M = 2
AVIOL_FORMULA = "(G F contention) -> (G F (progress_1 and progress_2))"
ENO_FORMULA = "(G F at_0) -> (G F (progress_1 and progress_2))"

# (fixture name, formula, {query: (expected, branch exercised in GR(1) mode)})
GR1_INSTANCES = [
    ("robot_corridor_service_2_2_2", rc.service_formula(GR1_M, 2, 2), "SERVICE(2,2)", {
        "e_nash": (True, "E-Nash YES via guarantees_recur (all guarantee sets visited)"),
        "a_nash": (True, "A-Nash YES: violation search finds no counterexample (no not-G_j SCC witnesses every assumption)"),
    }),
    ("robot_corridor_alloc_2_2_2", rc.alloc_formula(GR1_M, 2, 2), "ALLOC(2,2)", {
        "e_nash": (True, "E-Nash YES via guarantees_recur"),
        "a_nash": (False, "A-Nash NO via guarantee_fails (assumption sets visited, MP-feasible)"),
    }),
    ("robot_corridor_gr1_aviol_2", AVIOL_FORMULA, "AVIOL", {
        "e_nash": (True, "E-Nash YES only via assumption_violated (guarantee set empty); "
                         "flow check with empty required-visit collection"),
        "a_nash": (False, "A-Nash NO via guarantee_fails (contention recurs at payoff exactly 1/2)"),
    }),
    ("robot_corridor_gr1_eno_2", ENO_FORMULA, "ENO", {
        "e_nash": (False, "E-Nash NO, non-vacuous (equilibria exist): guarantee set empty and the only "
                          "cyclic not-at_0 SCC has payoff 0 < 1/2"),
        "a_nash": (False, "A-Nash NO via guarantee_fails"),
    }),
]


def gr1_fixtures():
    paths = {}
    for name, formula, label, _ in GR1_INSTANCES:
        header = [f"-- ROBOT-CORRIDOR({GR1_M}) {label}: CAV 2027 review item 10 fixture,",
                  "-- generated by sweep/build_review_manifests.py (arena/payoffs from benchmarks/robot_corridor.py).",
                  f"-- Specification (GR(1)-shaped; runnable as generic LTL or direct GR(1)): {formula}"]
        rel = os.path.join(FIXTURES, f"{name}.rml")
        _write_new(os.path.join(SRC, rel), rc._render_srml(GR1_M, formula, header))
        paths[name] = rel
    return paths


def gr1_entries(paths):
    out = []
    for name, formula, label, queries in GR1_INSTANCES:
        for query, (expected, branch) in queries.items():
            for tmode in ("gr1", "ltl"):
                out.append({
                    "experiment_id": f"{name}_{query}_{tmode}",
                    "series": ["review_gr1_validation"],
                    "benchmark_family": "ROBOT-CORRIDOR-GR1-BRANCH",
                    "benchmark_parameters": {"m": GR1_M, "instance": label, "formula": formula},
                    "instance_path": paths[name],
                    "fixture_status": "present",
                    "query_type": query,
                    "temporal_mode": tmode,
                    "expected_result": expected,
                    "gr1_branch_exercised": branch,
                })
    return out


# ---------------------------------------------------------------- item 11
def witness_entries():
    out = []
    for manifest in ("final_package_smoke_v1.json", "final_robot_corridor_v1.json", "final_punishment_v1.json"):
        for eid in _load_entries(manifest):
            out.append(_reuse(manifest, eid, experiment_id=f"{eid}__witness",
                              series=["review_witness"], witness=True))
    return out


WITNESS_TIMING = [
    ("final_robot_corridor_v1.json", "robot_corridor_8_both_e_nash"),
    ("final_punishment_v1.json", "punish_threshold_2_0_target_e_nash"),
    ("final_temporal_v1.json", "robot_corridor_8_service_8_8_e_nash_gr1"),
]


def witness_timing_entries():
    out = []
    for manifest, eid in WITNESS_TIMING:
        out.append(_reuse(manifest, eid, experiment_id=f"{eid}__plain", series=["review_witness_timing"]))
        out.append(_reuse(manifest, eid, experiment_id=f"{eid}__witness", series=["review_witness_timing"],
                          witness=True))
    return out


# ---------------------------------------------------------------- item 12
def charge_entries():
    out = []
    for eid in ("charge_share_2_2_e_nash_both_work_ltl", "charge_share_2_3_e_nash_both_work_ltl"):
        out.append(_reuse("charge_share_enash_both_work_v1.json", eid,
                          experiment_id=eid.replace("e_nash", "a_nash"),
                          series=["review_charge_anash"], query_type="a_nash",
                          expected_result=None, witness=True))
    return out


def main():
    os.chdir(SRC)
    paths = gr1_fixtures()
    _write_manifest("review_ablation_v1",
                    "Item 9: hybrid LP+SMT vs smt-only closed-walk feasibility. Instances and expected "
                    "answers reused verbatim from the paper's manifests; each instance once per mode.",
                    ablation_entries())
    _write_manifest("review_gr1_validation_v1",
                    "Item 10: GR(1) checker branch coverage on ROBOT-CORRIDOR(2); every instance in both "
                    "temporal modes. Expected answers: docs/review_experiments_oracles.md.",
                    gr1_entries(paths))
    _write_manifest("review_witness_v1",
                    "Item 11: every smoke, ROBOT-CORRIDOR and PUNISH-THRESHOLD entry of the paper's manifests, "
                    "re-run once with --witness-out. Expected answers reused verbatim.",
                    witness_entries())
    _write_manifest("review_witness_timing_v1",
                    "Item 11: default vs --witness-out timing on three instances (interleaved).",
                    witness_timing_entries())
    _write_manifest("review_charge_anash_v1",
                    "Item 12: A-Nash for GF work_1 & GF work_2 on CHARGE-SHARE b=2,3 (same models as "
                    "charge_share_enash_both_work_v1). No expected answer.",
                    charge_entries())
    print("ok")


if __name__ == "__main__":
    sys.exit(main())
