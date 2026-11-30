# -*- coding: utf-8 -*-
"""Cheap static validation for pilot_v1 and qualification_v1; runs no solver."""
import json
import os
import sys
from collections import Counter, defaultdict

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC_DIR)

from benchmarks import charge_share, cycle_anti, punish_threshold, robot_corridor  # noqa: E402
from sweep.runner import load_manifest  # noqa: E402

MANIFEST_DIR = os.path.join(SRC_DIR, "sweep", "manifests")


def _expected(entry):
    family = entry["benchmark_family"]
    params = entry["benchmark_parameters"]
    query = entry["query_type"]
    if family == "CYCLE-ANTI":
        oracle = cycle_anti.analytic_oracle(params["n"])
        return {
            "nonemptiness": oracle["nonempty"],
            "e_nash": oracle["e_nash_zero_0"],
            "a_nash": oracle["a_nash_zero_0"],
        }[query]
    if family == "ROBOT-CORRIDOR":
        oracle = robot_corridor.analytic_oracle(params["m"])
        return {
            "nonemptiness": oracle["nonempty"],
            "e_nash": oracle["e_nash_both"],
            "a_nash": oracle["a_nash_both"],
        }[query]
    if family == "PUNISH-THRESHOLD":
        return punish_threshold.analytic_oracle(params["delta"])["nonempty"]
    if family == "ROBOT-CORRIDOR-SERVICE":
        return robot_corridor.service_metadata(params["m"], params["a"], params["g"])[
            "expected_e_nash"
        ]
    if family == "CHARGE-SHARE":
        return None
    raise AssertionError(f"unknown family: {family}")


def _property_text(path):
    text = open(path).read()
    return text.split("\nproperty\n", 1)[1].strip()


def validate_manifest(name, expected_count):
    path = os.path.join(MANIFEST_DIR, name)
    manifest = load_manifest(path)
    entries = manifest["entries"]
    assert len(entries) == expected_count, (name, len(entries))
    for entry in entries:
        assert entry.get("benchmark_parameters"), entry["experiment_id"]
        fixture = os.path.join(SRC_DIR, entry["instance_path"])
        assert os.path.isfile(fixture), fixture
        assert entry["expected_result"] == _expected(entry), entry["experiment_id"]
    return entries


def main():
    pilot = validate_manifest("pilot_v1.json", 47)
    qualification = validate_manifest("qualification_v1.json", 3)
    assert all(entry["expected_result"] is not None for entry in qualification)

    service = defaultdict(dict)
    for entry in pilot:
        if entry["benchmark_family"] == "ROBOT-CORRIDOR-SERVICE":
            key = tuple(entry["benchmark_parameters"][k] for k in ("m", "a", "g"))
            service[key][entry["temporal_mode"]] = os.path.join(SRC_DIR, entry["instance_path"])
    for key, modes in service.items():
        assert set(modes) == {"ltl", "gr1"}, key
        assert modes["ltl"] == modes["gr1"]
        assert _property_text(modes["ltl"]) == _property_text(modes["gr1"])

    for b in (3, 4):
        counts = charge_share.expected_counts(2, b)
        assert counts["state_count"] == (b + 1) ** 2 * 2 ** 2
        assert counts["raw_edge_count"] == (b + 1) ** 2 * 4 ** 2

    breakdown = Counter(entry["benchmark_family"] for entry in pilot)
    print("pilot entries: 47", dict(sorted(breakdown.items())))
    print("qualification entries: 3; all oracle-backed")
    print("all fixture paths exist; all expected results match current oracles")
    print("SERVICE LTL/GR(1) pairs share one fixture and formula for m=2,3,4")
    print("CHARGE-SHARE(2,3): states=64 raw_edges=256")
    print("CHARGE-SHARE(2,4): states=100 raw_edges=400")


if __name__ == "__main__":
    main()
