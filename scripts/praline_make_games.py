#!/usr/bin/env python3
"""Write one Praline .game file per instance of praline_instances_v1.json.

    python3 scripts/praline_make_games.py PRALINE_EXAMPLES_DIR OUT_DIR

Each file is the published example named in the instance's ``source`` with
only the constant changed (``levelMax`` for power control, the initial
``energyN`` values for medium access); the four published examples are
copied byte for byte. Every file is re-read with benchmarks.praline_games
.read_game, which checks family, player count, constant and dynamics.
Writes OUT_DIR/<instance>.game and OUT_DIR/games.json (sha256 per file).
"""
import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "eve-py", "src"))
from benchmarks.praline_games import POWER, MEDIUM, read_game  # noqa: E402

MANIFEST = os.path.join(ROOT, "eve-py/src/sweep/manifests/praline_instances_v1.json")


def substitute(text, family, n, const):
    if family == POWER:
        new, k = re.subn(r"(int\s+levelMax\s*=\s*)\d+(\s*;)", rf"\g<1>{const}\2", text)
        assert k == 1
    else:
        new = text
        for i in range(1, n + 1):
            new, k = re.subn(rf"(int\s+energy{i}\s*=\s*)\d+(\s*;)", rf"\g<1>{const}\2", new)
            assert k == 1, i
    return new


def main(src_dir, out_dir):
    man = json.load(open(MANIFEST))
    os.makedirs(out_dir, exist_ok=True)
    record = []
    for inst in man["instances"]:
        src = inst["source"].split(" ")[0]
        src_path = os.path.join(src_dir, src)
        pub = man["praline_examples"][src]
        raw = open(src_path, "rb").read()
        assert hashlib.sha256(raw).hexdigest() == pub["sha256"], src
        text = raw.decode()
        if inst["constant"] != pub["constant"]:
            text = substitute(text, inst["family"], inst["players"], inst["constant"])
        else:
            assert inst["source"] == src, inst["instance"]
        out = os.path.join(out_dir, inst["instance"] + ".game")
        with open(out, "w") as f:
            f.write(text)
        fam, n, const, sha = read_game(out)
        assert (fam, n, const) == (inst["family"], inst["players"], inst["constant"]), out
        if inst["source"] == src:
            assert sha == pub["sha256"], out
        record.append({"instance": inst["instance"], "file": os.path.basename(out),
                       "source": inst["source"], "sha256": sha})
        print(f"{inst['instance']}: {fam} n={n} const={const} sha256={sha[:12]}")
    with open(os.path.join(out_dir, "games.json"), "w") as f:
        json.dump(record, f, indent=1)
        f.write("\n")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
