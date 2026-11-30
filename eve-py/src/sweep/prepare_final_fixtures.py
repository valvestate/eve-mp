# -*- coding: utf-8 -*-
"""Generate the frozen final_v1 fixture set without invoking EVE-MP.

Every fixture is written fresh into experiments/final_v1/ by the CURRENT
generators, so each scaling series uses one uniform generator/schema and
no historical fixture (experiments/, experiments/generated/,
experiments/pilot_v1/) is touched. validate_final_package.py checks that
every final_v1 fixture whose parameters also appear in pilot_v1 is
byte-identical to it (i.e. the generators have not drifted since the
pilot).

PUNISH-THRESHOLD is generated only for points the benchmark definition
admits (d >= 2, delta in {-1,0,+1}); see POINTS_PUNISH_THRESHOLD.
"""
import os
import sys

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC_DIR)

from benchmarks import charge_share, cycle_anti, punish_threshold, robot_corridor  # noqa: E402

OUT_DIR = os.path.join(SRC_DIR, "experiments", "final_v1")

# A1 (n=2..6) + A2 (n=7,8).
N_CYCLE_ANTI = (2, 3, 4, 5, 6, 7, 8)
# A3.
M_ROBOT_CORRIDOR = (2, 4, 6, 8, 12, 16, 20, 24)
# B1 (E-Nash, target variant): delta=-1/0/+1 at d=2 for the threshold
# relation, plus d=3 at delta=0 for scaling. d=1 is outside the family's
# definition (punish_threshold._validate_d_delta rejects d < 2).
POINTS_PUNISH_THRESHOLD = ((2, -1), (2, 0), (2, 1), (3, 0))
# B2.
POINTS_CHARGE_SHARE = ((2, 2), (2, 3), (2, 4))
# C1 (m-axis at (1,1)) union C2 (m=8, (a,g)-axis); (8,1,1) appears once.
POINTS_SERVICE = tuple(sorted(
    {(m, 1, 1) for m in (2, 4, 8, 12, 16)} | {(8, k, k) for k in (1, 2, 4, 8)}
))


def cycle_anti_name(n):
    return f"cycle_anti_{n}.rml"


def robot_corridor_name(m):
    return f"robot_corridor_{m}.rml"


def punish_threshold_name(d, delta):
    return f"punish_threshold_{d}_{punish_threshold._delta_tag(delta)}.rml"


def charge_share_name(n, b):
    return f"charge_share_{n}_{b}_nonempty.rml"


def service_name(m, a, g):
    return f"robot_corridor_service_{m}_{a}_{g}.rml"


def _write(name, content):
    path = os.path.join(OUT_DIR, name)
    with open(path, "w") as f:
        f.write(content)
    return path


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    paths = []

    for n in N_CYCLE_ANTI:
        paths.append(_write(cycle_anti_name(n), cycle_anti.generate_srml(n, "zero_0")))

    for m in M_ROBOT_CORRIDOR:
        paths.append(_write(robot_corridor_name(m), robot_corridor.generate_srml(m, "both")))

    for d, delta in POINTS_PUNISH_THRESHOLD:
        paths.append(_write(punish_threshold_name(d, delta), punish_threshold.generate_srml(d, delta, "target")))

    for n, b in POINTS_CHARGE_SHARE:
        paths.append(_write(charge_share_name(n, b), charge_share.generate_srml("nonempty", n, b)))

    for m, a, g in POINTS_SERVICE:
        paths.append(_write(service_name(m, a, g), robot_corridor.generate_service_srml(m, a, g)))

    print(f"Wrote {len(paths)} final_v1 fixtures to {OUT_DIR}")
    for path in paths:
        print(os.path.relpath(path, SRC_DIR))


if __name__ == "__main__":
    main()
