#!/usr/bin/env python3
"""Old vs new runtime, per experiment and per batch (outer wall-clock, measured reps).
Timeouts count as 300 s in medians. Writes analysis/runtime/{per_experiment,per_batch}.{csv,md}."""
import csv, json, os, statistics
from collections import defaultdict
W = "/home/banaspati/eve-mp-rerun-opt"; N = W + "/outputs"
D2 = "/home/banaspati/eve-mp-cav2027-run-20261202/outputs"; RV = "/home/banaspati/eve-mp-review/outputs"
BATCHES = [  # label, old dir, new dir
 *[(f"main: {b}", f"{D2}/experiments/{b}", f"{N}/main/experiments/{b}") for b in
   ["final_cycle_core_v1", "final_cycle_boundary_v1", "final_robot_corridor_v1", "final_punishment_v1",
    "final_temporal_v1", "final_charge_share_v1", "charge_share_enash_both_work_v1"]],
 ("main: ext_16_16", f"{D2}/experiments-ext-16-16/ext_16_16", f"{N}/main_ext/ext_16_16"),
 *[(f"review: {b}", f"{RV}/{b}", f"{N}/review/{b}") for b in
   ["review_gr1_validation_v1/runs", "review_witness_v1/exports", "review_witness_v1/timing",
    "review_charge_anash_v1/runs", "review_ablation_v1/runs"]],
 ("praline: examples (vs praline_v1)", f"{RV}/praline_v1/examples", f"{N}/praline/examples"),
 ("praline: scaling (vs praline_v1)", f"{RV}/praline_v1/scaling", f"{N}/praline/scaling"),
 ("praline: examples (vs optfix)", f"{RV}/praline_v1_optfix/examples", f"{N}/praline/examples"),
 ("praline: scaling (vs optfix)", f"{RV}/praline_v1_optfix/scaling", f"{N}/praline/scaling"),
 ("praline: witness (vs optfix)", f"{RV}/praline_v1_optfix/witness", f"{N}/praline/witness"),
 ("praline 1.3 tool (control)", f"{RV}/praline_v1/praline_tool", f"{N}/praline/praline_tool"),
]
def load(d):
    rows = defaultdict(list); p = d + "/results.jsonl"
    if os.path.exists(p):
        for l in open(p):
            r = json.loads(l)
            if not r.get("warmup"): rows[r.get("experiment_id", r.get("instance"))].append(r)
    return rows
def summ(rs):
    if not rs: return None
    st = sorted({r["process_status"] for r in rs})
    ts = [300.0 if r["process_status"] == "timeout" else r["outer_wall_time_s"] for r in rs]
    ans = sorted({str(r.get("observed_result", r.get("payoffs_listed"))) for r in rs if r["process_status"] == "success"})
    return dict(st="+".join(st), med=statistics.median(ts), lo=min(ts), hi=max(ts), n=len(rs), ans=ans)
def cell(s):
    if s is None: return "not run"
    if s["st"] == "timeout": return f"timeout, n={s['n']}"
    return f"{s['st'] if s['st']!='success' else '/'.join(s['ans'])} {s['med']:.2f} [{s['lo']:.2f}-{s['hi']:.2f}] n={s['n']}"
pe, pb = [], []
for lab, od, nd in BATCHES:
    o, n = load(od), load(nd)
    if not n: continue
    sp, to, tn, diff, newto, fixedto, both = [], 0, 0, 0, 0, 0, 0
    for e in sorted(set(o) | set(n)):
        a, b = summ(o.get(e)), summ(n.get(e))
        s = "-"
        if a and b and a["st"] == b["st"] == "success":
            both += 1; r = a["med"] / b["med"]; sp.append(r); to += a["med"]; tn += b["med"]; s = f"{r:.1f}x"
            if a["ans"] != b["ans"]: diff += 1; s += " ANSWER DIFFERS"
        elif a and b and a["st"] == "timeout" and b["st"] == "success": fixedto += 1; s = f">{300/b['med']:.1f}x (was timeout)"
        elif a and b and a["st"] == "success" and b["st"] != "success": newto += 1; s = "NEW FAILURE/TIMEOUT"
        elif a and b: s = "both timeout" if a["st"] == b["st"] == "timeout" else "-"
        pe.append([lab, e, cell(a), cell(b), s])
    pb.append([lab, len(set(o) | set(n)), both, f"{to:.1f} -> {tn:.1f}" if both else "-",
               f"{statistics.median(sp):.1f}x" if sp else "-", f"{min(sp):.1f}-{max(sp):.1f}x" if sp else "-",
               fixedto, newto, diff])
out = W + "/analysis/runtime"; os.makedirs(out, exist_ok=True)
def write(name, hdr, rows):
    with open(f"{out}/{name}.csv", "w", newline="") as f: csv.writer(f).writerows([hdr] + rows)
    with open(f"{out}/{name}.md", "w") as f:
        f.write("| " + " | ".join(hdr) + " |\n|" + "---|" * len(hdr) + "\n" + "".join("| " + " | ".join(map(str, r)) + " |\n" for r in rows))
write("per_experiment", ["Batch", "Experiment", "Old median [min-max] s", "New median [min-max] s", "Speed-up"], pe)
write("per_batch", ["Batch", "Experiments", "Both succeeded", "Sum of medians old -> new (s)", "Median speed-up", "Range",
                    "Old timeout -> now solved", "New timeouts/failures", "Answer differs"], pb)
print(open(f"{out}/per_batch.md").read())
