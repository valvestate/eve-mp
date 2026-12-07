#!/usr/bin/env python3
"""Run-by-run verdicts, old vs new, keyed by (experiment, repetition).
Writes analysis/verdicts/runs.csv (every pair) and summary.md. A 'change' is a pair
where both runs completed and the answers differ; timeouts are listed separately."""
import csv, json, os, sys
from collections import Counter
sys.path.insert(0, os.path.dirname(__file__))
import importlib.util
spec = importlib.util.spec_from_file_location("cr", os.path.join(os.path.dirname(__file__), "compare_runtime.py"))
src = open(spec.origin).read().split("pe, pb = [], []")[0]   # reuse BATCHES and load() only
ns = {}; exec(compile(src, spec.origin, "exec"), ns)
OUT = "/home/banaspati/eve-mp-rerun-opt/analysis/verdicts"; os.makedirs(OUT, exist_ok=True)
def ans(r):
    if r["process_status"] != "success": return r["process_status"]
    return str(r.get("observed_result", r.get("payoffs_listed")))
rows, summ = [], []
for label, old, new in ns["BATCHES"]:
    o, n = ns["load"](old), ns["load"](new)
    c = Counter()
    for eid in sorted(set(o) | set(n)):
        ro = {r.get("repetition", i): r for i, r in enumerate(o.get(eid, []))}
        rn = {r.get("repetition", i): r for i, r in enumerate(n.get(eid, []))}
        for rep in sorted(set(ro) | set(rn), key=str):
            a, b = ro.get(rep), rn.get(rep)
            va, vb = (ans(a) if a else "absent"), (ans(b) if b else "absent")
            om = b.get("oracle_match") if b else None
            if "absent" in (va, vb): k = "unpaired"
            elif va == vb: k = "same"
            elif "timeout" in (va, vb) or "error" in (va, vb): k = f"{va}->{vb}" if va == "timeout" else f"{va}->{vb}"
            else: k = "CHANGED"
            c[k if k in ("same", "CHANGED", "unpaired") else ("old timeout, new solved" if va == "timeout" else f"other {va}->{vb}")] += 1
            rows.append(dict(batch=label, experiment_id=eid, repetition=rep, old=va, new=vb, new_oracle_match=om, kind=k))
    summ.append((label, c))
with open(f"{OUT}/runs.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
keys = ["same", "old timeout, new solved", "CHANGED", "unpaired"]
extra = sorted({k for _, c in summ for k in c} - set(keys))
with open(f"{OUT}/summary.md", "w") as f:
    f.write("| Batch | " + " | ".join(keys + extra) + " |\n|" + "---|" * (len(keys + extra) + 1) + "\n")
    for label, c in summ: f.write(f"| {label} | " + " | ".join(str(c.get(k, 0)) for k in keys + extra) + " |\n")
    tot = Counter(); [tot.update(c) for _, c in summ]
    f.write(f"| **total** | " + " | ".join(str(tot.get(k, 0)) for k in keys + extra) + " |\n")
print(open(f"{OUT}/summary.md").read())
for r in rows:
    if r["kind"] not in ("same",) and not r["kind"].startswith("timeout->"): print(r)
