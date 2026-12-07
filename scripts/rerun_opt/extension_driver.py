#!/usr/bin/env python3
"""Run one series of rerun_opt_extension_v1 size by size (inside the image).

    cd eve-py/src && python ../../scripts/rerun_opt/extension_driver.py SERIES OUT_ROOT [--first SIZE]

Sizes are the manifests sweep/manifests/rerun_opt_ext/SERIES__<size>.json in
increasing order (from --first on). For each size, into OUT_ROOT/SERIES/<size>/:

  1. python -m sweep.runner ... --measured-reps 1   (repetition 0 of every query)
  2. if no attempt timed out: the same command with --measured-reps 5
     (the runner resumes, so this adds repetitions 1-4; any timeout stops)

and the series stops after the first size at which any attempt timed out.
That size keeps whatever attempts were made: 1 repetition if repetition 0
timed out (the user's rule for instances that time out). Timeout 300 s, no
warmup, same runner as every other batch. Writes OUT_ROOT/SERIES/driver.jsonl,
one line per size: attempts, statuses, and whether the series stopped there.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys


def statuses(out):
    p = os.path.join(out, "results.jsonl")
    return [json.loads(l)["process_status"] for l in open(p)] if os.path.exists(p) else []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("series")
    ap.add_argument("out_root")
    ap.add_argument("--first", type=int, default=None)
    a = ap.parse_args()
    mans = glob.glob(os.path.join("sweep", "manifests", "rerun_opt_ext", f"{a.series}__*.json"))
    mans = [m for m in mans if not m.endswith(".oracle.json")]
    sizes = sorted((int(re.search(r"__(\d+)\.json$", m).group(1)), m) for m in mans)
    os.makedirs(os.path.join(a.out_root, a.series), exist_ok=True)
    log = open(os.path.join(a.out_root, a.series, "driver.jsonl"), "a")
    for size, man in sizes:
        if a.first is not None and size < a.first:
            continue
        out = os.path.join(a.out_root, a.series, str(size))
        for reps in (1, 5):
            cmd = [sys.executable, "-m", "sweep.runner", "--manifest", man, "--out-dir", out,
                   "--timeout", "300", "--measured-reps", str(reps), "--warmup-reps", "0"]
            print(f"[{a.series} {size}] {' '.join(cmd)}", flush=True)
            subprocess.run(cmd, check=False)
            if "timeout" in statuses(out):
                break
        st = statuses(out)
        stop = "timeout" in st or not st
        log.write(json.dumps({"series": a.series, "size": size, "manifest": man, "attempts": len(st),
                              "statuses": {s: st.count(s) for s in set(st)}, "stopped_here": stop}) + "\n")
        log.flush()
        if stop:
            print(f"[{a.series}] stops at size {size}", flush=True)
            break


if __name__ == "__main__":
    main()
