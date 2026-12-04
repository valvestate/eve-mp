#!/usr/bin/env python3
"""Run scripts/check_witness.py on every witness exported by a review batch.

Usage (inside the image, from the repo root):
  python scripts/review_check_witnesses.py BATCH_DIR OUT_JSONL
BATCH_DIR holds results.jsonl, manifest.json and witnesses/. One JSON line per
witness file is appended to OUT_JSONL: run_id, instance, all_ok, checks,
problems, recomputed payoffs, property_holds_on_lasso. ROBOT-CORRIDOR
witnesses are also checked against the analytic punishment value 1/2.
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "eve-py", "src")


def main(batch, out):
    entries = {e["experiment_id"]: e for e in json.load(open(os.path.join(batch, "manifest.json")))["entries"]}
    n = bad = 0
    with open(out, "a") as fo:
        for line in open(os.path.join(batch, "results.jsonl")):
            r = json.loads(line)
            wp = os.path.join(batch, "witnesses", r["run_id"] + ".json")
            if not os.path.exists(wp):
                continue
            w = json.load(open(wp))
            e = entries[r["experiment_id"]]
            model = os.path.join(SRC, e["instance_path"])
            rec = {"run_id": r["run_id"], "instance": e["instance_path"], "query": w.get("query"),
                   "verdict": w.get("verdict")}
            if "steps" not in w:
                rec.update(all_ok=None, note=w.get("reason") or w.get("error"))
            else:
                cmd = [sys.executable, "-I", os.path.join(ROOT, "scripts", "check_witness.py"), wp, model]
                if (e.get("benchmark_family") or "").startswith("ROBOT-CORRIDOR"):
                    cmd += ["--min-payoff", "1/2"]
                p = subprocess.run(cmd, capture_output=True, text=True)
                try:
                    rep = json.loads(p.stdout)
                except ValueError:
                    rep = {"all_ok": False, "problems": [p.stdout[-2000:] + p.stderr[-2000:]]}
                rec.update(all_ok=rep.get("all_ok"), checks=rep.get("checks"), problems=rep.get("problems"),
                           recomputed_mean_payoff=rep.get("recomputed_mean_payoff"),
                           property_holds_on_lasso=rep.get("property_holds_on_lasso"),
                           validate_lasso_valid=(w.get("validate_lasso") or {}).get("valid"))
                n += 1
                bad += 0 if rep.get("all_ok") else 1
            fo.write(json.dumps(rec) + "\n")
    print(f"checked {n} witness(es), {bad} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
