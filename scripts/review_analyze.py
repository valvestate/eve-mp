#!/usr/bin/env python3
"""Summarise the CAV 2027 review batches (items 9-12) into CSV + Markdown.

Usage: review_analyze.py OUTPUTS_DIR
Reads OUTPUTS_DIR/review_*/.../results.jsonl (measured rows only) and writes
  review_ablation_v1/review_ablation_summary.{csv,md}
  review_gr1_validation_v1/review_gr1_validation_summary.{csv,md}
  review_witness_v1/review_witness_summary.{csv,md}, review_witness_timing_summary.{csv,md}
  review_charge_anash_v1/review_charge_anash_summary.{csv,md}
Wall-clock = the runner's outer_wall_time_s (includes process startup).
"""
import csv
import json
import os
import statistics
import sys
from collections import OrderedDict, defaultdict


def rows(path):
    out = []
    with open(path) as f:
        for line in f:
            if line.strip():
                r = json.loads(line)
                if not r.get("warmup"):
                    out.append(r)
    return out


def verdict(r):
    if r["process_status"] != "success":
        return r["process_status"].upper()
    return "YES" if r["observed_result"] else "NO"


def fmt(x, nd=2):
    return "" if x is None else f"{x:.{nd}f}"


def med(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def rng(xs):
    xs = [x for x in xs if x is not None]
    return (min(xs), max(xs)) if xs else (None, None)


def write(base, header, table, title, notes=()):
    with open(base + ".csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(table)
    with open(base + ".md", "w") as f:
        f.write(f"## {title}\n\n")
        f.write("| " + " | ".join(header) + " |\n|" + "---|" * len(header) + "\n")
        for row in table:
            f.write("| " + " | ".join(str(c) for c in row) + " |\n")
        for n in notes:
            f.write(f"\n{n}\n")
    print(open(base + ".md").read())


def group(rs, key):
    g = OrderedDict()
    for r in rs:
        g.setdefault(key(r), []).append(r)
    return g


def verdict_cell(rs):
    vs = sorted(set(verdict(r) for r in rs))
    return "/".join(vs)


def oracle_cell(rs):
    exp = rs[0]["expected_result"]
    if exp is None:
        return "no expected answer"
    m = [r["oracle_match"] for r in rs if r["process_status"] == "success"]
    return f"{sum(1 for x in m if x)}/{len(m)} match"


def manifest_entries(d):
    with open(os.path.join(d, "manifest.json")) as f:
        return {e["experiment_id"]: e for e in json.load(f)["entries"]}


def ablation(out):
    d = os.path.join(out, "review_ablation_v1", "runs")
    if not os.path.exists(os.path.join(d, "results.jsonl")):
        return
    ents = manifest_entries(d)
    rs = rows(os.path.join(d, "results.jsonl"))
    g = group(rs, lambda r: r["experiment_id"])
    header = ["instance", "mode", "verdict", "expected", "completed/total", "median wall (s)", "range wall (s)",
              "median feasibility time (s)", "median LP time (s)", "median fixed-support Z3 (s)",
              "median full-search Z3 (s)", "feasibility calls", "certified by fixed support",
              "full search after failed certification", "full search, LP gave no candidate",
              "calls on edgeless SCC"]
    table, by_inst = [], defaultdict(dict)
    def percall(feas, pred):
        vals = sorted(set(sum(1 for c in f.get("per_call", []) if pred(c)) for f in feas))
        return "/".join(str(v) for v in vals)
    for eid, rr in sorted(g.items(), key=lambda kv: (ents[kv[0]]["source_experiment_id"],
                                                     ents[kv[0]]["feasibility_mode"])):
        e = ents[eid]
        inst = e["source_experiment_id"]
        mode = e["feasibility_mode"]
        ok = [r for r in rr if r["process_status"] == "success"]
        feas = [(r.get("profiling_v1") or {}).get("feasibility") or {} for r in ok]
        walls = [r["outer_wall_time_s"] for r in ok]
        lo, hi = rng(walls)

        def counts(key):
            vals = sorted(set(f.get(key) for f in feas))
            return "/".join(str(v) for v in vals) if vals else ""
        by_inst[inst][mode] = set(verdict(r) for r in ok)
        table.append([inst, mode, verdict_cell(rr), {True: "YES", False: "NO"}[e["expected_result"]],
                      f"{len(ok)}/{len(rr)}", fmt(med(walls)), f"{fmt(lo)}–{fmt(hi)}" if lo is not None else "",
                      fmt(med([f.get("feasibility_time_s") for f in feas]), 3),
                      fmt(med([f.get("lp_time_s") for f in feas]), 3),
                      fmt(med([f.get("fixed_support_z3_time_s") for f in feas]), 3),
                      fmt(med([f.get("full_search_z3_time_s") for f in feas]), 3),
                      counts("calls"), counts("fixed_support_sat"),
                      percall(feas, lambda c: c.get("candidate_proposed") and c.get("fixed_support_result") == "unsat"
                              and c.get("full_search_ran")),
                      percall(feas, lambda c: c.get("full_search_ran") and not c.get("candidate_proposed")),
                      percall(feas, lambda c: c.get("edges") == 0)])
    notes = []
    for inst, modes in by_inst.items():
        if len(modes) == 2 and modes["hybrid"] and modes["smt-only"] and modes["hybrid"] != modes["smt-only"]:
            notes.append(f"**VERDICT MISMATCH between modes on {inst}: {modes}**")
    notes.append("Wall-clock is the runner's outer subprocess time (process startup included). Timeouts are "
                 "excluded from medians. Count columns list the distinct per-run values.")
    write(os.path.join(out, "review_ablation_v1", "review_ablation_summary"), header, table,
          "Item 9: hybrid LP+SMT vs smt-only", notes)


def gr1(out):
    d = os.path.join(out, "review_gr1_validation_v1", "runs")
    if not os.path.exists(os.path.join(d, "results.jsonl")):
        return
    ents = manifest_entries(d)
    rs = rows(os.path.join(d, "results.jsonl"))
    g = group(rs, lambda r: r["experiment_id"])
    keyed = OrderedDict()
    for eid, rr in g.items():
        e = ents[eid]
        k = (e["benchmark_parameters"]["instance"], e["benchmark_parameters"]["formula"], e["query_type"])
        keyed.setdefault(k, {"branch": e["gr1_branch_exercised"], "expected": e["expected_result"]})[e["temporal_mode"]] = rr
    header = ["instance", "formula", "query", "branch exercised", "expected", "GR(1) verdict", "LTL verdict",
              "GR(1) oracle", "LTL oracle", "median GR(1) wall (s)", "median LTL wall (s)", "agree"]
    table = []
    for (inst, formula, q), v in keyed.items():
        g1, lt = v.get("gr1", []), v.get("ltl", [])
        agree = verdict_cell(g1) == verdict_cell(lt) == {True: "YES", False: "NO"}[v["expected"]]
        table.append([inst, f"`{formula}`", q, v["branch"], {True: "YES", False: "NO"}[v["expected"]],
                      verdict_cell(g1), verdict_cell(lt), oracle_cell(g1), oracle_cell(lt),
                      fmt(med([r["outer_wall_time_s"] for r in g1 if r["process_status"] == "success"])),
                      fmt(med([r["outer_wall_time_s"] for r in lt if r["process_status"] == "success"])),
                      "yes" if agree else "**NO**"])
    write(os.path.join(out, "review_gr1_validation_v1", "review_gr1_validation_summary"), header, table,
          "Item 10: GR(1) branch validation (ROBOT-CORRIDOR(2), 3 repetitions per mode)")


def witness(out):
    d = os.path.join(out, "review_witness_v1", "exports")
    if os.path.exists(os.path.join(d, "results.jsonl")):
        checks = {}
        cpath = os.path.join(out, "review_witness_v1", "independent_checks.jsonl")
        if os.path.exists(cpath):
            for line in open(cpath):
                c = json.loads(line)
                checks[c["run_id"]] = c
        rs = rows(os.path.join(d, "results.jsonl"))
        header = ["run", "query", "verdict", "oracle", "witness exported", "validate_lasso valid",
                  "independent check", "period length", "mean payoff over period", "wall (s)"]
        table = []
        for r in rs:
            wp = os.path.join(d, "witnesses", r["run_id"] + ".json")
            w = json.load(open(wp)) if os.path.exists(wp) else None
            has = w is not None and "steps" in w
            vl = (w or {}).get("validate_lasso") or {}
            c = checks.get(r["run_id"])
            table.append([r["experiment_id"].replace("__witness", ""), (w or {}).get("query", ""), verdict(r),
                          r["oracle_match"], "yes" if has else ("none (" + (w or {}).get("reason", "no file") + ")"),
                          vl.get("valid") if has else "",
                          ("n/a (no witness)" if c and c.get("all_ok") is None else
                           ("PASS" if c["all_ok"] else "FAIL") if c else ""),
                          (w or {}).get("period_length", ""),
                          ", ".join(f"{p}={v}" for p, v in (w or {}).get("mean_payoff_over_period", {}).items()),
                          fmt(r["outer_wall_time_s"])])
        write(os.path.join(out, "review_witness_v1", "review_witness_summary"), header, table,
              "Item 11: witness export on smoke, ROBOT-CORRIDOR and PUNISH-THRESHOLD entries")
    d = os.path.join(out, "review_witness_v1", "timing")
    if os.path.exists(os.path.join(d, "results.jsonl")):
        ents = manifest_entries(d)
        rs = rows(os.path.join(d, "results.jsonl"))
        g = group(rs, lambda r: ents[r["experiment_id"]]["source_experiment_id"])
        header = ["instance", "verdict (default)", "verdict (--witness-out)", "median default (s)",
                  "range default (s)", "median --witness-out (s)", "range --witness-out (s)"]
        table = []
        for inst, rr in g.items():
            p = [r for r in rr if not ents[r["experiment_id"]].get("witness")]
            w = [r for r in rr if ents[r["experiment_id"]].get("witness")]
            pw, ww = [r["outer_wall_time_s"] for r in p], [r["outer_wall_time_s"] for r in w]
            table.append([inst, verdict_cell(p), verdict_cell(w), fmt(med(pw)), "%s–%s" % tuple(map(fmt, rng(pw))),
                          fmt(med(ww)), "%s–%s" % tuple(map(fmt, rng(ww)))])
        write(os.path.join(out, "review_witness_v1", "review_witness_timing_summary"), header, table,
              "Item 11: default vs --witness-out timing (3 interleaved repetitions each)")


def charge(out):
    d = os.path.join(out, "review_charge_anash_v1", "runs")
    if not os.path.exists(os.path.join(d, "results.jsonl")):
        return
    rs = rows(os.path.join(d, "results.jsonl"))
    g = group(rs, lambda r: r["experiment_id"])
    header = ["instance", "verdict", "expected", "completed/total", "median wall (s)", "range wall (s)",
              "counterexample exported"]
    table = []
    for eid, rr in g.items():
        ok = [r for r in rr if r["process_status"] == "success"]
        walls = [r["outer_wall_time_s"] for r in ok]
        lo, hi = rng(walls)
        n_w = sum(1 for r in rr if os.path.exists(os.path.join(d, "witnesses", r["run_id"] + ".json"))
                  and "steps" in json.load(open(os.path.join(d, "witnesses", r["run_id"] + ".json"))))
        table.append([eid, verdict_cell(rr), "none", f"{len(ok)}/{len(rr)}", fmt(med(walls)),
                      f"{fmt(lo)}–{fmt(hi)}" if lo is not None else "", f"{n_w}/{len(rr)}"])
    write(os.path.join(out, "review_charge_anash_v1", "review_charge_anash_summary"), header, table,
          "Item 12: A-Nash GF work_1 & GF work_2 on CHARGE-SHARE (LTL, 3 repetitions)")


if __name__ == "__main__":
    out = sys.argv[1]
    gr1(out)
    witness(out)
    charge(out)
    ablation(out)
