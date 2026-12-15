#!/usr/bin/env python3
"""Tables for docs/PRALINE-REPORT.md: Praline vs two EVE-MP versions.

    python3 scripts/praline_analyze.py [OUT_DIR]      (default outputs/praline_report)

Inputs (paths relative to the repo root):
  outputs/praline_v1/{examples,scaling}/      EVE-MP "original" (paper solver, 0b3e46b/88962c0;
                                              scaling stopped early, see PAUSED.md)
  outputs/praline_v1_optfix/{examples,scaling,witness}/, independent_checks.jsonl
                                              EVE-MP "final" (eve-perf-optimizations 46296f3:
                                              speed-ups + compute_G_z fix)
  outputs/praline_v1/praline_tool/            Praline 1.3
  eve-py/src/sweep/manifests/praline_instances_v1.json   instances, oracle payoffs
Writes OUT_DIR/{queries,instances}.{csv,md}. Times are outer wall-clock per
process (startup included), medians over measured repetitions; a timeout
counts as the 300 s limit (shown as ">300").
"""
import csv
import json
import os
import statistics
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
O = os.path.join(ROOT, "outputs")
PUBLISHED = {"praline_power_control_2p_L2", "praline_medium_access_2p_E1"}
TIMEOUT = 300.0


def load_eve(batches):
    rows = defaultdict(list)
    expected = {}
    for b in batches:
        for e in json.load(open(os.path.join(O, b, "manifest.json")))["entries"]:
            expected[e["experiment_id"]] = e["expected_result"]
        for line in open(os.path.join(O, b, "results.jsonl")):
            r = json.loads(line)
            if not r.get("warmup"):
                rows[r["experiment_id"]].append(r)
    return rows, expected


def q_summary(rs):
    """(label, median_s or None, cell text) for one query's attempts."""
    if not rs:
        return "not run", None, "not run"
    st = sorted({r["process_status"] for r in rs})
    ts = [min(r["outer_wall_time_s"], TIMEOUT) if r["process_status"] == "timeout" else r["outer_wall_time_s"]
          for r in rs]
    med = statistics.median(ts)
    if st == ["success"]:
        ans = {r["observed_result"] for r in rs}
        label = "/".join("yes" if a else "no" for a in sorted(ans))
        if {r["oracle_match"] for r in rs} != {True}:
            label += " MISMATCH"
        cell = f"{label}, {med:.2f} s [{min(ts):.2f}-{max(ts):.2f}], n={len(rs)}"
    elif st == ["timeout"]:
        label = "timeout"
        cell = f"timeout (>300 s), n={len(rs)}"
    else:
        label = "+".join(st)
        cell = f"{label} after {med:.2f} s [{min(ts):.2f}-{max(ts):.2f}], n={len(rs)}"
    return label, med, cell


def game_total(qs, rows):
    """Sum of per-query medians, with a qualifier."""
    total, kinds, missing = 0.0, set(), 0
    for q in qs:
        label, med, _ = q_summary(rows.get(q, []))
        if med is None:
            missing += 1
            continue
        total += med
        kinds.add("ok" if label in ("yes", "no") else label)
    if missing:
        return f"incomplete ({len(qs) - missing}/{len(qs)} queries run)"
    if kinds == {"ok"}:
        return f"{total:.1f} s"
    if "timeout" in kinds:
        return f">{total:.0f} s (timeouts)"
    return f"n/a ({', '.join(sorted(kinds - {'ok'}))})"


def write(base, header, table, title):
    with open(base + ".csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(table)
    with open(base + ".md", "w") as f:
        f.write(f"### {title}\n\n| " + " | ".join(header) + " |\n|" + "---|" * len(header) + "\n")
        for row in table:
            f.write("| " + " | ".join(str(c) for c in row) + " |\n")


def main(out):
    os.makedirs(out, exist_ok=True)
    orig, expected = load_eve(["praline_v1/examples", "praline_v1/scaling"])
    final, expected2 = load_eve(["praline_v1_optfix/examples", "praline_v1_optfix/scaling"])
    expected.update(expected2)
    pra = defaultdict(list)
    for line in open(os.path.join(O, "praline_v1/praline_tool/results.jsonl")):
        r = json.loads(line)
        pra[r["instance"]].append(r)
    insts = json.load(open(os.path.join(ROOT, "eve-py/src/sweep/manifests/praline_instances_v1.json")))["instances"]

    witness = {}
    for line in open(os.path.join(O, "praline_v1_optfix/independent_checks.jsonl")):
        r = json.loads(line)
        witness[r["run_id"].split("__witness")[0]] = r["all_ok"]

    queries = defaultdict(list)
    for q in expected:
        queries[q.split("__")[0]].append(q)

    qtable = []
    for inst in insts:
        name = inst["instance"]
        for q in sorted(queries[name]):
            qtable.append([name.replace("praline_", ""), q.split("__", 1)[1], "yes" if expected[q] else "no",
                           q_summary(orig.get(q, []))[2], q_summary(final.get(q, []))[2],
                           {True: "ok", False: "FAILED"}.get(witness.get(q), "-")])
    write(os.path.join(out, "queries"),
          ["Instance", "Query", "Oracle", "EVE-MP original", "EVE-MP final", "Witness check (final)"],
          qtable, "Per query: answer, median wall-clock [min-max], repetitions")

    itable = []
    for inst in insts:
        name = inst["instance"]
        prs = pra[name]
        pt = [r["outer_wall_time_s"] for r in prs]
        pmed = statistics.median(pt)
        p_ok = all(r["process_status"] == "success" and r["oracle_match"] for r in prs)
        eqs = inst["equilibrium_payoffs"]
        pays = "; ".join("(" + ",".join(map(str, v)) + ")" for v in eqs)
        if len(eqs) > 3:
            pays = f"{len(eqs)} vectors, min payoff {inst['v_worst']}..{inst['v_best']}"
        src = "published" if name in PUBLISHED else "derived"
        qs = sorted(queries[name])
        fin_meds = [q_summary(final.get(q, []))[1] for q in qs]
        fin_total = sum(fin_meds) if all(m is not None for m in fin_meds) else None
        itable.append([
            name.replace("praline_", ""), inst["players"], inst["constant"],
            f"{prs[0]['states']} / {inst['states']}", f"{prs[0]['edges']} / {inst['eve_mp_action_edges']}",
            f"{pays} [{src}]",
            f"{pmed * 1000:.1f} ms [{min(pt) * 1000:.1f}-{max(pt) * 1000:.1f}], n={len(pt)}"
            + ("" if p_ok else " NOT OK"),
            game_total(qs, orig), game_total(qs, final),
            f"{fin_total / pmed:.0f}x" if fin_total else "-",
        ])
    write(os.path.join(out, "instances"),
          ["Instance", "Players", "levelMax / energy", "States (Praline / EVE-MP)",
           "Edges (Praline distinct / EVE-MP action)", "Equilibrium payoffs",
           "Praline (all equilibria)", "EVE-MP original (sum of query medians)",
           "EVE-MP final (sum of query medians)", "Final EVE-MP / Praline"],
          itable, "Per instance")
    for base in ("instances", "queries"):
        print(open(os.path.join(out, base + ".md")).read())


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(O, "praline_report"))
