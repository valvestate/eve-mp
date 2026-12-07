#!/usr/bin/env python3
"""Untimed GR(1) branch confirmation for item 10 (run inside the image, from eve-py/src).

    python scripts/review_branch_check.py MANIFEST OUT_DIR

For every manifest entry with temporal_mode == "gr1", runs eve_mp.py once
WITHOUT -q (so the checker's `branch=` line is printed), with --witness-out
and --profile-out, and keeps <id>.stdout.log, <id>.profile.json and
<id>.witness.json in OUT_DIR. Writes OUT_DIR/branch_check.jsonl: experiment
id, expected branch (manifest), printed branch lines, verdict, exit code.
"""
import json
import os
import re
import subprocess
import sys


def main(manifest, out):
    os.makedirs(out, exist_ok=True)
    entries = [e for e in json.load(open(manifest))["entries"] if e.get("temporal_mode") == "gr1"]
    letter = {"e_nash": "e", "a_nash": "a", "nonemptiness": "n"}
    with open(os.path.join(out, "branch_check.jsonl"), "w") as fo:
        for e in entries:
            eid = e["experiment_id"]
            base = os.path.join(out, eid)
            cmd = [sys.executable, "eve_mp.py", letter[e["query_type"]], e["instance_path"],
                   "--temporal-mode", "gr1", "--witness-out", base + ".witness.json",
                   "--profile-out", base + ".profile.json"]
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            with open(base + ".stdout.log", "w") as f:
                f.write(p.stdout + "\n--- stderr ---\n" + p.stderr)
            branches = re.findall(r"branch=(\S+)", p.stdout)
            result = None
            if os.path.exists(base + ".profile.json"):
                result = json.load(open(base + ".profile.json")).get("result")
            row = {"experiment_id": eid, "expected_branch": e.get("gr1_branch_exercised"),
                   "printed_branches": branches, "result": result,
                   "expected_result": e.get("expected_result"), "exit_code": p.returncode}
            fo.write(json.dumps(row) + "\n")
            print(f"{eid}: rc={p.returncode} result={result} branches={branches}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
