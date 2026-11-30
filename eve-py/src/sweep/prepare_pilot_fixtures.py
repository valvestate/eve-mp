# -*- coding: utf-8 -*-
"""Generate the frozen pilot_v1 fixture set without invoking EVE-MP."""
import os
import sys

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC_DIR)

from benchmarks import charge_share, cycle_anti, punish_threshold, robot_corridor  # noqa: E402

OUT_DIR = os.path.join(SRC_DIR, "experiments", "pilot_v1")


def _write(name, content):
    path = os.path.join(OUT_DIR, name)
    with open(path, "w") as f:
        f.write(content)
    return path


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    paths = []

    for n in (2, 3, 4, 5, 6, 8):
        paths.append(_write(f"cycle_anti_{n}.rml", cycle_anti.generate_srml(n, "zero_0")))

    # A single current-generator schema is used across the complete scaling series.
    for m in (2, 3, 4, 5, 6, 8):
        paths.append(_write(f"robot_corridor_{m}.rml", robot_corridor.generate_srml(m, "both")))

    for d in (2, 3):
        paths.append(_write(f"punish_threshold_{d}_0.rml", punish_threshold.generate_srml(d, 0, "target")))

    for b in (2, 3, 4):
        paths.append(_write(
            f"charge_share_2_{b}_nonempty.rml",
            charge_share.generate_srml("nonempty", 2, b),
        ))

    for m in (2, 3, 4):
        paths.append(_write(
            f"robot_corridor_service_{m}_1_1.rml",
            robot_corridor.generate_service_srml(m, 1, 1),
        ))

    print(f"Wrote {len(paths)} pilot fixtures to {OUT_DIR}")
    for path in paths:
        print(os.path.relpath(path, SRC_DIR))


if __name__ == "__main__":
    main()
