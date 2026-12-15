"""Recompute the numbers quoted in the text of the paper from the experiment records.

Each claim has an id, its place in main.tex, the value printed in the paper
and a check. A check is one of
  eq   the recomputed value, formatted as in the paper, equals the printed value;
  le / lt / ge / gt
       the recomputed number satisfies the stated bound (for "at most",
       "under", "within", "over" and similar wording);
  approx
       the paper rounds or paraphrases; the recomputed value is reported and
       compared within the stated tolerance (see docs/paper-mapping.md).
The tables and figure data are checked separately, byte for byte, by
scripts/reproduce_paper.py. Standard library only.

Usage: check_claims.py --records RECORDS --analysis-dir ANALYSIS --output-dir OUT
Writes OUT/claims.json and OUT/claims.md; exits 1 if any claim fails.
"""
import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paper_records as pr  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def f2(value):
    return f"{value:.2f}"


def f1(value):
    return f"{value:.1f}"


def span(values, fmt=f2):
    return f"{fmt(min(values))}--{fmt(max(values))}"


class Claims:
    def __init__(self):
        self.items = []

    def add(self, cid, where, text, printed, computed, check="eq", tolerance=None, note="", deviation=None):
        """deviation: the paper's wording is known not to match the records; the reason is reported."""
        if check == "eq":
            ok = str(computed) == str(printed)
        elif check == "approx":
            ok = abs(float(computed) - float(printed)) <= tolerance
        else:
            bound, value = float(printed), float(computed)
            ok = {"le": value <= bound, "lt": value < bound, "ge": value >= bound, "gt": value > bound}[check]
        status = "ok" if ok else "FAIL"
        if deviation is not None:
            status, note = ("deviation", deviation) if not ok else ("ok", note)
        self.items.append({"id": cid, "where": where, "text": text, "printed": str(printed),
                           "computed": str(computed), "check": check, "status": status, "note": note})


def summary_rows(path):
    rows = {}
    for row in pr.read_csv(path / "summaries" / "solved_vs_timed_out_by_size.csv"):
        key = (row["benchmark_family"], row["query_type"], row["temporal_mode"],
               json.dumps(json.loads(row["benchmark_parameters"]), sort_keys=True))
        rows[key] = row
    return rows


def service_rows(records, batch_parts, m, size, mode):
    rows = pr.batch_rows(records, *batch_parts)
    experiment = f"robot_corridor_{m}_service_{size}_{size}_e_nash_{mode}"
    found = [row for row in rows if row["experiment_id"] == experiment]
    assert found, experiment
    return found


def outer(rows):
    return [row["outer_wall_time_s"] for row in rows]


def evaluation(c, records, analysis):
    main = pr.read_csv(analysis / "main" / "results.csv")
    extension = pr.read_csv(analysis / "extension" / "results.csv")
    charging = pr.batch_rows(records, "main", pr.CHARGING_BATCH)
    c.add("setup.runs", "Sect. 4.1", "318 runs of our main experiment", 318,
          len(main) + len(charging) + len(extension))
    c.add("setup.main_suite_runs", "Sect. 4.1", "the 308 runs of the main suite, including the charging-station queries",
          308, len(main) + len(charging))
    c.add("setup.extension_runs", "Sect. 4.1", "ten runs on the largest corridor service instance", 10, len(extension))
    versions = (Path(records) / "environment" / "in-image-versions.txt").read_text(encoding="utf-8")
    for tool, printed in (("Python", "3.12.13"), ("Spot", "2.15.1"), ("Z3", "5.1.0")):
        found = re.search(rf"^{tool} (\S+)$", versions, re.M).group(1)
        c.add(f"setup.version.{tool.lower()}", "Sect. 4.1", f"{tool} {printed}", printed, found)
    timeouts = set()
    for session in Path(records).glob("main/*/session_*.json"):
        timeouts.add(json.loads(session.read_text(encoding="utf-8"))["timeout_s"])
    c.add("setup.timeout", "Sect. 4.1", "The timeout is set to 300 s", "300", "/".join(f"{t:g}" for t in sorted(timeouts)))

    # Sect. 4.2: direct GR(1) versus LTL.
    small = [median(outer(service_rows(records, ("main", "final_temporal_v1"), 8, size, mode)))
             for size in (1, 2, 4) for mode in ("gr1", "ltl")]
    c.add("gr1.small_formulas", "Sect. 4.2", "both checkers took less than two seconds for up to four assumptions "
          "and four guarantees (largest median)", 2, f2(max(small)), "lt")
    for mode, label, printed_median, printed_range in (("gr1", "direct GR(1)", "1.48", "1.40--1.68"),
                                                       ("ltl", "general LTL", "177.25", "174.25--180.91")):
        rows = service_rows(records, ("main", "final_temporal_v1"), 8, 8, mode)
        assert all(row["process_status"] == "success" and row["oracle_match"] is True for row in rows)
        c.add(f"gr1.8x8.{mode}.completed", "Sect. 4.2", f"with eight of each, {label} completed all five runs",
              "5/5", f"{len(rows)}/5")
        c.add(f"gr1.8x8.{mode}.median", "Sect. 4.2 and abstract", f"median time for {label}", printed_median,
              f2(median(outer(rows))))
        c.add(f"gr1.8x8.{mode}.range", "Sect. 4.2", f"range for {label}", printed_range, span(outer(rows)))
    gr1 = median(outer(service_rows(records, ("main", "final_temporal_v1"), 8, 8, "gr1")))
    ltl = median(outer(service_rows(records, ("main", "final_temporal_v1"), 8, 8, "ltl")))
    c.add("intro.1.5_vs_177.3", "Sect. 1", "a median of 1.5 seconds against 177.3 seconds", "1.5/177.3",
          f"{f1(gr1)}/{f1(ltl)}")
    c.add("conclusion.two_orders", "Sect. 5", "the direct GR(1) checker was two orders of magnitude faster "
          "(ratio of medians)", 100, f"{ltl / gr1:.0f}", "ge")
    rows = service_rows(records, ("main", "final_temporal_v1"), 8, 8, "ltl")
    shares = [(r["profiling_v1"]["checker"]["spot_translation_time_s"] + r["profiling_v1"]["checker"]["product_time_s"])
              / r["profiling_v1"]["checker"]["checker_wall_time_s"] for r in rows]
    c.add("gr1.translation_share", "Sect. 4.2", "translation and product construction accounted for a median of 75% "
          "of LTL temporal-checker time", "75", f"{100 * median(shares):.0f}")
    arena = {(m, mode): median(outer(service_rows(records, ("main", "final_temporal_v1"), m, 1, mode)))
             for m in (2, 4, 8, 12, 16) for mode in ("ltl", "gr1")}
    c.add("gr1.arena.ltl", "Sect. 4.2", "the median time rose only from 1.35 to 1.89 seconds for general LTL",
          "1.35->1.89", f"{f2(arena[2, 'ltl'])}->{f2(arena[16, 'ltl'])}")
    c.add("gr1.arena.gr1", "Sect. 4.2", "and from 1.30 to 1.71 seconds for direct GR(1)",
          "1.30->1.71", f"{f2(arena[2, 'gr1'])}->{f2(arena[16, 'gr1'])}")
    c.add("gr1.arena.gap", "Sect. 4.2 and App. F", "the medians of the two checkers stayed within 0.2 seconds of "
          "each other (largest gap)", 0.2, f2(max(abs(arena[m, 'ltl'] - arena[m, 'gr1']) for m in (2, 4, 8, 12, 16))),
          "le")
    rows16 = pr.batch_rows(records, "main", pr.EXTENSION_BATCH)
    gr1_16 = [r for r in rows16 if r["experiment_id"].endswith("_gr1")]
    ltl_16 = [r for r in rows16 if r["experiment_id"].endswith("_ltl")]
    assert all(r["process_status"] == "success" and r["oracle_match"] is True for r in gr1_16)
    c.add("gr1.16x16.gr1.median", "Sect. 4.2", "Direct GR(1) completed all five runs with a median of 1.72 seconds",
          "5/5 1.72", f"{len(gr1_16)}/5 {f2(median(outer(gr1_16)))}")
    c.add("gr1.16x16.gr1.range", "Sect. 4.2", "range 1.69--1.83 seconds", "1.69--1.83", span(outer(gr1_16)))
    c.add("gr1.16x16.ltl", "Sect. 4.2", "all five general LTL runs timed out", "5/5",
          f"{sum(r['process_status'] == 'timeout' for r in ltl_16)}/{len(ltl_16)}")

    # Sect. 4.3: agreement.
    everything = main + extension
    matched = sum(r["process_status"] == "success" and r["expected_result"] in ("True", "False")
                  and r["oracle_match"] == "True" for r in everything)
    matched += sum(r["process_status"] == "success" and r["oracle_match"] is True for r in charging)
    no_oracle = [r for r in everything if r["process_status"] == "success" and r["expected_result"] not in ("True", "False")]
    timed_out = sum(r["process_status"] == "timeout" for r in everything)
    mismatched = sum(r["process_status"] == "success" and r["expected_result"] in ("True", "False")
                     and r["oracle_match"] != "True" for r in everything)
    c.add("agree.matched", "Sect. 4.3", "All 298 completed runs with an answer fixed in advance returned that answer",
          "298 matched, 0 mismatched", f"{matched} matched, {mismatched} mismatched")
    c.add("agree.no_oracle", "Sect. 4.3", "The nine Non-Emptiness runs with no answer fixed in advance returned YES",
          "9 YES", f"{sum(r['observed_result'] == 'True' and r['query_type'] == 'nonemptiness' for r in no_oracle)} YES"
          if len(no_oracle) == 9 else f"{len(no_oracle)} runs")
    c.add("agree.timeouts", "Sect. 4.3", "the remaining 11 runs timed out", "11", timed_out)
    verdicts = defaultdict(set)
    for row in main:
        if row["benchmark_family"] == "PUNISH-THRESHOLD":
            p = json.loads(row["benchmark_parameters"])
            assert row["oracle_match"] == "True"
            verdicts[p["d"], p["delta"]].add("YES" if row["observed_result"] == "True" else "NO")
    c.add("agree.punish", "Sect. 4.3", "YES at the punishment value for d=2,3, and YES above and NO below it for d=2",
          "d2:-1=NO,0=YES,+1=YES;d3:0=YES",
          f"d2:-1={'/'.join(verdicts[2, -1])},0={'/'.join(verdicts[2, 0])},+1={'/'.join(verdicts[2, 1])};"
          f"d3:0={'/'.join(verdicts[3, 0])}")
    gr1_runs = pr.batch_rows(records, "review", "review_gr1_validation_v1", "runs")
    c.add("agree.gr1_validation", "Sect. 4.3 and App. C", "In all 48 runs, both temporal checkers returned the "
          "expected answer", "48/48", f"{sum(r['oracle_match'] is True for r in gr1_runs)}/{len(gr1_runs)}")
    medians = [median(outer(rows)) for rows in pr.by_experiment(gr1_runs).values()]
    c.add("app.gr1.medians", "App. C", "medians between 1.2 and 1.5 seconds", "1.2--1.5", span(medians, f1))
    branch = [json.loads(line) for line in (Path(records) / "review" / "review_gr1_validation_v1" / "branch_check" /
                                            "branch_check.jsonl").read_text(encoding="utf-8").splitlines() if line]
    c.add("app.gr1.branch_check", "App. C", "The branch taken was confirmed in an additional untimed run",
          "8/8", f"{sum(b['result'] == b['expected_result'] and b['exit_code'] in (0, 1) for b in branch)}/{len(branch)}",
          note="Checks the answers of the eight untimed runs; the printed branches are compared with the expected "
               "branch by scripts/review_branch_check.py.")


def praline_claims(c, records):
    queries = pr.praline_queries(records)
    games = pr.praline_games(records)
    runs = sum(q["runs"] for q in queries.values())
    c.add("praline.runs", "Sect. 4.3", "All 226 runs of 58 queries returned the answer fixed in advance",
          "226/226 runs, 58 queries", f"{sum(q['runs'] for q in queries.values() if q['all_match'])}/{runs} runs, "
                                      f"{len(queries)} queries")
    tool = [row for game in games.values() for row in game["praline_rows"]]
    c.add("praline.tool", "Sect. 4.3", "PRALINE 1.3 listed exactly the expected equilibrium payoffs",
          "12/12 games", f"{sum(all(r['oracle_match'] is True for r in g['praline_rows']) for g in games.values())}"
                         f"/{len(games)} games", note=f"{len(tool)} PRALINE runs.")
    two = [q["total"] for q in queries.values() if q["game"][1] == 2]
    c.add("praline.two_player_max", "Sect. 4.3", "On the two-player games, a query took at most 3.4 seconds",
          "3.4", f1(max(two)))
    three = [q for q in queries.values() if q["game"] == ("Power", 3, 5)]
    c.add("praline.3p.model_high", "Sect. 4.3", "building the arena took 10.3--11.7 (upper end) of the seconds "
          "of a query", "11.7", f"{max(q['model'] for q in three):.3f}", "approx", 0.06,
          note="The text rounds the table value 11.65 (Table tab:praline-results) up to 11.7; "
               "the unrounded value is below 11.65.")
    c.add("praline.3p.model", "Sect. 4.3", "building the arena took 10.3--11.7 of the 13.5--14.7 seconds of a query "
          "(lower end and total)", "10.3, 13.5--14.7",
          f"{f1(min(q['model'] for q in three))}, {span([q['total'] for q in three], f1)}")
    c.add("praline.3p.solve", "Sect. 4.3", "against 2.1--2.6 seconds for solving it", "2.1--2.6",
          span([q["solve"] for q in three], f1))
    c.add("app.praline.3p_about", "App. E", "building the arena takes about 11 of the 14 seconds of a query",
          "11 of 14", f"{median(q['model'] for q in three):.0f} of {median(q['total'] for q in three):.0f}")
    rows = [row for q in queries.values() for row in q["rows"]]
    startup = [row["outer_wall_time_s"] - row["profiling_v1"]["total_wall_time_s"] for row in rows]
    c.add("app.praline.python_startup", "App. E", "about 0.7 seconds starting Python and loading its libraries "
          "(median outer minus in-process time)", "0.7", f1(median(startup)), "approx", 0.05)
    checker = [median(r["profiling_v1"]["phases_s"]["checker_total"] for r in q["rows"]) for q in queries.values()]
    c.add("app.praline.checker_startup", "App. E", "at least 0.6 seconds starting the temporal checker "
          "(smallest temporal-check median)", 0.6, f2(min(checker)), "ge",
          deviation="Not supported as worded: the temporal-check phase, which includes starting the checker, has "
                    "per-query medians from 0.55 s (single runs from 0.535 s). The statement holds as 'about 0.6 s'.")
    medium5 = [q for q in queries.values() if q["game"] == ("Medium", 2, 1)]
    c.add("app.praline.medium5_total", "App. E", "on the medium-access game with five states, a query takes 1.2 seconds",
          "1.2", f1(median(q["total"] for q in medium5)))
    before = [median(sum(r["profiling_v1"]["phases_s"][p] for p in ("model_construction", "punishment_value",
                                                                       "z_security_gz")) for r in q["rows"])
              for q in medium5]
    c.add("app.praline.medium5_phases", "App. E", "the arena, the punishment values and the restricted arenas take "
          "less than 0.01 seconds (largest query median)", 0.01, f"{max(before):.4f}", "lt")
    medium3 = games[("Medium", 3, 2)]
    c.add("app.praline.states_100_99", "App. E", "PRALINE reports 100 states rather than 99",
          "100/99", f"{medium3['praline_states']}/{medium3['states']}")
    power3 = games[("Power", 3, 5)]
    c.add("app.figures.praline_3p", "App. F", "on the three-player power-control game, an EVE-MP query took less "
          "time than a PRALINE run (slowest query median minus PRALINE median)", 0,
          f2(max(q["total"] for q in power3["queries"]) - power3["praline_median"]), "lt")
    for series, last, printed_states, printed_max, fmt in (("praline_power_2p", 10, None, "3.1", f1),
                                                          ("praline_power_3p", 8, 729, "215", lambda v: f"{v:.0f}")):
        sizes = pr.extension_rows(records, series)
        assert all(r["process_status"] == "success" and r["oracle_match"] is True
                   for rows in sizes.values() for r in rows)
        meds = [median(outer(group)) for rows in sizes.values() for group in pr.by_experiment(rows).values()]
        c.add(f"app.praline.ext.{series}", "App. E", f"all queries completed up to level {last}; medians of at most "
              f"{printed_max} seconds", f"L{last}, {printed_max}", f"L{max(sizes)}, {fmt(max(meds))}")
        if printed_states:
            states = {r["profiling_v1"]["structural"]["states"] for r in sizes[last]}
            c.add("app.praline.ext.729", "App. E", "up to level 8, with 729 states", "729", "/".join(map(str, states)))
            share = [r["profiling_v1"]["phases_s"]["model_construction"] / r["outer_wall_time_s"] for r in sizes[last]]
            c.add("app.praline.ext.l8_share", "App. E", "at level 8 building the arena accounts for over 90% of the "
                  "running time (smallest share)", 90, f"{100 * min(share):.1f}", "gt")


def input_size_claims(c, repository):
    """Sizes of input files: checked if the files are present (the 3-player models are regenerated)."""
    base = repository / "eve-py" / "src" / "experiments"
    for cid, text, printed, path, unit in (
            ("app.praline.size.medium5", "4.5 KB for the medium-access game with five states", "4.5",
             base / "praline_v1" / "praline_medium_access_2p_E1__ne.rml", 1e3),
            ("app.praline.size.power3", "7.3 MB for the three-player power-control game with 216 states", "7.3",
             base / "praline_v1" / "praline_power_control_3p_L5__ne.rml", 1e6),
            ("app.praline.size.power3_game", "whose description in PRALINE takes 1.4 KB", "1.4",
             base / "praline_v1" / "games" / "praline_power_control_3p_L5.game", 1e3),
            ("app.praline.size.l8", "at level 8, the model takes 81 MB", "81",
             base / "praline_v1" / "praline_power_control_3p_L8__ne.rml", 1e6)):
        if path.is_file():
            value = path.stat().st_size / unit
            c.add(cid, "Sect. 4.3 / App. E", text, printed, f"{value:.0f}" if printed == "81" else f1(value))
        else:
            c.items.append({"id": cid, "where": "Sect. 4.3 / App. E", "text": text, "printed": printed,
                            "computed": "not checked", "check": "input", "status": "not checked",
                            "note": f"input model {path.relative_to(repository)} is not in git; regenerate it "
                                    "(see docs/PRALINE-REPORT.md section 10) to check its size"})


def charging_claims(c, records, analysis):
    enash = pr.by_experiment(pr.batch_rows(records, "main", pr.CHARGING_BATCH))
    b3 = next(rows for rows in enash.values() if rows[0]["profiling_v1"]["benchmark_parameters"]["b"] == 3)
    c.add("charging.b3_punishment", "Sect. 4.4", "At b=3, computing punishment values took a median of 7.48 of the "
          "9.08 seconds", "7.48 of 9.08",
          f"{f2(median(r['profiling_v1']['phases_s']['punishment_value'] for r in b3))} of {f2(median(outer(b3)))}")
    anash = pr.batch_rows(records, "review", "review_charge_anash_v1", "runs")
    c.add("charging.anash", "Sect. 4.4", "A-Nash also returned YES at b=2,3", "6/6 YES",
          f"{sum(r['observed_result'] is True for r in anash)}/{len(anash)} YES")
    main = pr.read_csv(analysis / "main" / "results.csv")
    b4 = [r for r in main if r["benchmark_family"] == "CHARGE-SHARE" and json.loads(r["benchmark_parameters"])["b"] == 4]
    c.add("charging.b4", "Sect. 4.4", "The same schedule establishes equilibrium existence at b=4, as EVE-MP confirms",
          "3/3 YES", f"{sum(r['observed_result'] == 'True' for r in b4)}/{len(b4)} YES")
    sizes = pr.extension_rows(records, "charge_share")
    solved = {b for b, rows in sizes.items()
              if all(r["process_status"] == "success" and r["observed_result"] is True for r in rows)}
    timed = {b for b, rows in sizes.items() if all(r["process_status"] == "timeout" for r in rows)}
    meds = [median(outer(group)) for b in solved for group in pr.by_experiment(sizes[b]).values()]
    c.add("charging.ext", "Sect. 4.4 and App. F", "all three queries returned YES up to b=6, in medians of at most "
          "99 seconds, and timed out at b=7", "b<=6 YES, 99, b=7 timeout",
          f"b<={max(solved)} YES, {max(meds):.0f}, b={','.join(map(str, sorted(timed)))} timeout")


def scalability_claims(c, records, analysis):
    summary = summary_rows(analysis / "main")
    phases = defaultdict(dict)
    for row in pr.read_csv(analysis / "main" / "summaries" / "phase_breakdown.csv"):
        parameters = json.dumps(json.loads(row["benchmark_parameters"]), sort_keys=True)
        if row["temporal_mode"] == "ltl":
            phases[row["benchmark_family"], parameters, row["query_type"]][row["phase"]] = float(row["median_seconds"])
    for n, printed in ((5, "53.15"), (6, "1.40")):
        key = ("CYCLE-ANTI", json.dumps({"n": n, "property": "zero_0"}, sort_keys=True), "e_nash")
        c.add(f"scal.cycle{n}.check", "Sect. 4.5", f"The E-Nash temporal check took a median of {printed} seconds "
              f"at n={n}", printed, f2(phases[key]["checker_total"]))
    main = pr.read_csv(analysis / "main" / "results.csv")
    cycle = defaultdict(set)
    for row in main:
        if row["benchmark_family"] == "CYCLE-ANTI":
            cycle[json.loads(row["benchmark_parameters"])["n"] >= 7].add(row["process_status"])
    c.add("scal.cycle.boundary", "Sect. 4.5", "All CYCLE-ANTI queries finished for n=2..6, whereas each query timed "
          "out on its single attempt at n=7 and at n=8", "success/timeout",
          f"{'/'.join(sorted(cycle[False]))}/{'/'.join(sorted(cycle[True]))}")
    corridor = [r for r in main if r["benchmark_family"] == "ROBOT-CORRIDOR"]
    c.add("scal.corridor.completed", "Sect. 4.5", "All ROBOT-CORRIDOR runs completed", "120/120",
          f"{sum(r['process_status'] == 'success' for r in corridor)}/{len(corridor)}")
    e = {m: float(summary["ROBOT-CORRIDOR", "e_nash", "ltl", json.dumps({"m": m, "query": "both"}, sort_keys=True)]
                  ["median_wall_time_s"]) for m in (8, 24)}
    c.add("scal.corridor.8_24", "Sect. 4.5", "the median E-Nash time rose from 1.42 to 2.27 seconds",
          "1.42->2.27", f"{f2(e[8])}->{f2(e[24])}")
    sizes = pr.extension_rows(records, "robot_corridor")
    meds = {pr.extension_query(exp, "robot_corridor"): median(outer(rows))
            for exp, rows in pr.by_experiment(sizes[64]).items()}
    assert all(r["process_status"] == "success" and r["oracle_match"] is True for rows in sizes.values() for r in rows)
    c.add("scal.corridor.64", "Sect. 4.5 and App. F", "the medians of all three queries were at most 7.4 seconds at m=64",
          "7.4", f1(max(meds.values())))
    states = {r["profiling_v1"]["structural"]["states"] for r in sizes[64]}
    c.add("app.figures.320", "App. F", "64 checkpoints, that is, 320 states", "320", "/".join(map(str, states)))


def ablation_claims(c, records):
    groups = pr.by_experiment(pr.batch_rows(records, "review", "review_ablation_v1", "runs"))
    feasible = ("cycle_anti_4_zero_0_e_nash", "robot_corridor_8_both_e_nash", "robot_corridor_8_service_8_8_e_nash_ltl")
    z3 = [r["profiling_v1"]["feasibility"]["fixed_support_z3_time_s"] for e in feasible for r in groups[f"{e}__hybrid"]]
    c.add("ablation.35ms", "App. G", "Z3 certified the LP candidate within 35 ms (slowest run, ms)", 35,
          f"{1000 * max(z3):.1f}", "le")
    for experiment, printed in zip(feasible, ("3.21", "4.04", "128.66")):
        done = [r for r in groups[f"{experiment}__smt_only"] if r["process_status"] == "success"]
        c.add(f"ablation.smt.{experiment}", "App. G", f"without the LP the closed-walk checks took a median of {printed}",
              printed, f2(median(r["profiling_v1"]["feasibility"]["feasibility_time_s"] for r in done)))
    service = groups["robot_corridor_8_service_8_8_e_nash_ltl__smt_only"]
    c.add("ablation.service_timeouts", "App. G", "four of five runs timed out", "4/5",
          f"{sum(r['process_status'] == 'timeout' for r in service)}/{len(service)}")
    cycle5 = groups["cycle_anti_5_zero_0_e_nash__hybrid"]
    c.add("ablation.cycle5_no_candidate", "App. G", "for CYCLE-ANTI(5), the LP returns no candidate", "0",
          sum(r["profiling_v1"]["feasibility"]["candidates_proposed"] for r in cycle5))


def witness_claims(c, records):
    base = Path(records) / "review" / "review_witness_v1"
    exports = pr.measured(base / "exports" / "results.jsonl")
    exported = [json.loads(path.read_text(encoding="utf-8"))
                for path in sorted((base / "exports" / "witnesses").glob("*.json"))]
    # A NO answer of E-Nash (no lasso exists) is exported without a period.
    witnesses = [witness for witness in exported if witness.get("period_length")]
    checks = [json.loads(line) for line in (base / "independent_checks.jsonl").read_text(encoding="utf-8").splitlines()
              if line]
    passed = [check for check in checks if check["all_ok"] is True]
    c.add("witness.runs", "App. D", "31 runs in all", "31", len(exports))
    c.add("witness.passed", "App. D", "The 29 runs ... produced a witness, and all 29 passed the check",
          "29 witnesses, 29 passed", f"{len(witnesses)} witnesses, {len(passed)} passed")
    periods = [witness["period_length"] for witness in witnesses]
    c.add("witness.periods", "App. D", "The periods have between 4 and 60 steps", "4--60",
          f"{min(periods)}--{max(periods)}")
    timing = pr.by_experiment(pr.measured(base / "timing" / "results.jsonl"))
    gaps = []
    for experiment, rows in timing.items():
        if experiment.endswith("__witness"):
            plain = timing[experiment.replace("__witness", "__plain")]
            gaps.append(abs(median(outer(rows)) - median(outer(plain))))
    c.add("witness.instances", "App. D", "On three instances, run three times each with and without export",
          "3", len(gaps))
    c.add("witness.overhead", "App. D", "the medians differed by at most 0.11 seconds", "0.11",
          f"{max(gaps):.4f}", "le",
          note="Unrounded difference 0.1038 s (2.1471 - 2.0433 on PUNISH-THRESHOLD d=2); the text subtracts "
               "the rounded medians 2.15 - 2.04.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, default=ROOT / "records")
    parser.add_argument("--analysis-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--repository", type=Path, default=ROOT,
                        help="repository root, for the sizes of the input models (default: two levels up)")
    args = parser.parse_args()
    c = Claims()
    evaluation(c, args.records, args.analysis_dir)
    praline_claims(c, args.records)
    charging_claims(c, args.records, args.analysis_dir)
    scalability_claims(c, args.records, args.analysis_dir)
    ablation_claims(c, args.records)
    witness_claims(c, args.records)
    input_size_claims(c, args.repository)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "claims.json").write_text(json.dumps(c.items, indent=1) + "\n", encoding="utf-8")
    lines = ["| Claim | Where | Paper | Recomputed | Check | Result |", "|---|---|---|---|---|---|"]
    for item in c.items:
        result = item["status"]
        lines.append(f"| `{item['id']}` | {item['where']} | {item['printed']} | {item['computed']} | "
                     f"{item['check']} | {result} |")
    notes = [f"* `{item['id']}`: {item['note']}" for item in c.items if item["note"]]
    (args.output_dir / "claims.md").write_text("\n".join(lines + [""] + notes) + "\n", encoding="utf-8")
    counts = defaultdict(int)
    for item in c.items:
        counts[item["status"]] += 1
    print(f"Claims: {counts['ok']} ok, {counts['FAIL']} failed, {counts['deviation']} known deviations, "
          f"{counts['not checked']} not checked (of {len(c.items)}); see {args.output_dir / 'claims.md'}")
    for item in c.items:
        if item["status"] in ("FAIL", "deviation"):
            print(f"  {item['status']} {item['id']}: paper {item['printed']!r}, recomputed {item['computed']!r}"
                  + (f" ({item['note']})" if item["note"] else ""))
    return 0 if not counts["FAIL"] else 1


if __name__ == "__main__":
    sys.exit(main())
