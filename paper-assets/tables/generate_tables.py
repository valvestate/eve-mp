"""Generate the paper's tables from the experiment records.

Writes, into --output-dir (default: this directory):
  outcomes.tex             Table tab:final-outcomes   (318 runs)
  temporal_comparison.tex  Table tab:temporal-comparison
  charging.tex             Table tab:charge-enash
  performance.tex          Table tab:performance
  praline_results.tex      Table tab:praline-results (inline in main.tex)
  praline.tex              Table tab:praline         (inline in main.tex, App. E)
  ablation.tex             Table tab:ablation        (inline in main.tex, App. G)

--analysis-dir must hold the analyze_sweeps.py outputs main/ (302 main-suite
runs) and extension/ (10 runs of ext_16_16), as written by
scripts/reproduce_paper.py. Only the Python standard library is needed.
"""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paper_records as pr  # noqa: E402


def configuration(row):
    return (
        row["benchmark_family"], row["query_type"], row["temporal_mode"],
        json.dumps(json.loads(row["benchmark_parameters"]), sort_keys=True),
    )


def write_table(output, filename, label, caption, columns, headings, rows, spacing=3, placement="t"):
    lines = [
        rf"\begin{{table}}[{placement}]", r"\centering",
        rf"\caption{{{caption}}}", rf"\label{{{label}}}",
        r"\small", rf"\setlength{{\tabcolsep}}{{{spacing}pt}}",
        rf"\begin{{tabular}}{{{columns}}}", r"\hline", headings, r"\hline",
        *rows, r"\hline", r"\end{tabular}", r"\end{table}",
    ]
    (output / filename).write_text("\n".join(lines) + "\n", encoding="utf-8")


def table_row(*cells):
    return " & ".join(map(str, cells)) + r"\\"


def charging_groups(records):
    """The six CHARGE-SHARE E-Nash runs (separate batch of the main suite)."""
    groups = defaultdict(list)
    for row in pr.batch_rows(records, "main", pr.CHARGING_BATCH):
        profile = row["profiling_v1"]
        assert profile["query_type"] == "e_nash" and profile["benchmark_family"] == "CHARGE-SHARE"
        assert profile["temporal"]["mode"] == "ltl"
        assert row["expected_result"] is True and row["oracle_match"] is True
        assert row["observed_result"] is True and row["process_status"] == "success"
        groups[profile["benchmark_parameters"]["b"]].append(row)
    assert set(groups) == {2, 3} and all(len(rows) == 3 for rows in groups.values())
    return groups


def anash_groups(records):
    """The six CHARGE-SHARE A-Nash runs of review_charge_anash_v1."""
    groups = defaultdict(list)
    for row in pr.batch_rows(records, "review", "review_charge_anash_v1", "runs"):
        profile = row["profiling_v1"]
        assert profile["query_type"] == "a_nash" and profile["benchmark_family"] == "CHARGE-SHARE"
        assert row["process_status"] == "success"
        groups[profile["benchmark_parameters"]["b"]].append(row)
    assert set(groups) == {2, 3} and all(len(rows) == 3 for rows in groups.values())
    return groups


def write_coverage(output, measured_rows, charging, extension_rows):
    labels = {
        "CYCLE-ANTI": (r"CYCLE-ANTI ($n=2$--$6$)", "N/E/A"),
        "CYCLE-ANTI (larger)": (r"CYCLE-ANTI ($n=7,8$)", "N/E/A"),
        "ROBOT-CORRIDOR": ("ROBOT-CORRIDOR", "N/E/A"),
        "PUNISH-THRESHOLD": ("PUNISH-THRESHOLD", "E"),
        "CHARGE-SHARE": ("CHARGE-SHARE", "N"),
        "ROBOT-CORRIDOR-SERVICE": ("ROBOT-CORRIDOR-SERVICE", "E"),
    }
    batches = defaultdict(list)
    for row in measured_rows:
        batch = row["benchmark_family"]
        if batch == "CYCLE-ANTI" and json.loads(row["benchmark_parameters"])["n"] >= 7:
            batch = "CYCLE-ANTI (larger)"
        batches[batch].append(row)
    assert set(batches) == set(labels)
    assert len(measured_rows) == 302
    # The ten runs on the largest service instance (m = a = g = 16) are counted
    # with ROBOT-CORRIDOR-SERVICE.
    assert len(extension_rows) == 10
    assert {row["benchmark_family"] for row in extension_rows} == {"ROBOT-CORRIDOR-SERVICE"}
    batches["ROBOT-CORRIDOR-SERVICE"].extend(extension_rows)
    rows = []
    totals = Counter()
    for batch, (label, query) in labels.items():
        attempts = batches[batch]
        repetitions = Counter(configuration(row) for row in attempts)
        runs_per_config, = set(repetitions.values())
        counts = Counter(configs=len(repetitions))
        for row in attempts:
            if row["process_status"] == "timeout":
                counts["timeout"] += 1
            else:
                assert row["process_status"] == "success"
                if row["expected_result"] in ("True", "False"):
                    assert row["oracle_match"] == "True"
                    counts["matched"] += 1
                else:
                    assert batch == "CHARGE-SHARE" and row["observed_result"] == "True"
                    counts["no_expected"] += 1
        totals.update(counts)
        rows.append(table_row(label, query, len(repetitions), runs_per_config,
                              counts["matched"], counts["no_expected"], counts["timeout"]))
    assert totals["configs"] == 70
    charging_count = sum(map(len, charging.values()))
    rows.extend([
        table_row("CHARGE-SHARE", "E", len(charging), 3, charging_count, 0, 0),
        r"\hline",
        table_row("Total", "", totals["configs"] + len(charging), "",
                  totals["matched"] + charging_count, totals["no_expected"], totals["timeout"]),
    ])
    caption = (
        "Benchmark coverage and outcomes. A configuration fixes the model, query and temporal mode. "
        "N, E and A denote Non-Emptiness, E-Nash and A-Nash. The last three columns count runs. "
        "Matched counts completed runs that returned the answer fixed before the experiment. "
        "No expected answer counts completed runs for which no answer was fixed in advance."
    )
    headings = (
        r"Benchmark & Query & Config. & \shortstack{Runs per\\config.} & Matched"
        r" & \shortstack{No expected\\answer} & \shortstack{Timed\\out}\\"
    )
    write_table(output, "outcomes.tex", "tab:final-outcomes", caption, "p{3.55cm}crrrrr",
                headings, rows, spacing=2.5, placement="!htbp")


def write_charging(output, enash, anash, measured_rows):
    rows = []
    for name, groups in (("E-Nash", enash), ("A-Nash", anash)):
        for capacity, attempts in sorted(groups.items()):
            dimensions = {(r["profiling_v1"]["structural"]["states"], r["profiling_v1"]["structural"]["edges"])
                          for r in attempts}
            (states, transitions), = dimensions
            answer, = {r["observed_result"] for r in attempts}
            times = [r["outer_wall_time_s"] for r in attempts]
            rows.append(table_row(capacity, states, transitions, name, "YES" if answer else "NO",
                                  f"{median(times):.2f}", f"{len(times)}/{len(attempts)}"))
    rows.append(r"\hline")
    main_groups = defaultdict(list)
    for row in measured_rows:
        if row["benchmark_family"] == "CHARGE-SHARE" and row["query_type"] == "nonemptiness":
            main_groups[json.loads(row["benchmark_parameters"])["b"]].append(row)
    assert set(main_groups) == {2, 3, 4} and all(len(attempts) == 3 for attempts in main_groups.values())
    for capacity, attempts in sorted(main_groups.items()):
        completed = [row for row in attempts if row["process_status"] == "success"]
        assert all(row["observed_result"] == "True" for row in completed)
        assert all(row["process_status"] in ("success", "timeout") for row in attempts)
        dimensions = {(r["states"], r["edges"]) for r in attempts if r["states"] and r["edges"]}
        (states, transitions) = next(iter(dimensions)) if dimensions else ("--", "--")
        assert len(dimensions) <= 1
        elapsed = f"{median(float(row['wall_time_s']) for row in completed):.2f}" if completed else "--"
        rows.append(table_row(capacity, states, transitions, "Non-Emptiness",
                              "YES" if completed else "Timeout", elapsed,
                              f"{len(completed)}/{len(attempts)}"))
    caption = (
        "Arena sizes, answers and median wall-clock times for CHARGE-SHARE. "
        "The expected E-Nash answer was YES at both capacities. "
        "No answer was fixed in advance for A-Nash."
    )
    headings = r"$b$ & States & Transitions & Query & Result & Median (s) & Completed\\"
    write_table(output, "charging.tex", "tab:charge-enash", caption, "rrrllrr", headings, rows)


def write_performance(output, measured_rows, summaries):
    runtimes = {configuration(row): row for row in pr.read_csv(summaries / "solved_vs_timed_out_by_size.csv")}
    phases = defaultdict(dict)
    for row in pr.read_csv(summaries / "phase_breakdown.csv"):
        phases[configuration(row)][row["phase"]] = float(row["median_seconds"])
    structures = defaultdict(set)
    for row in measured_rows:
        if all(row[field] for field in ("players", "states", "edges")):
            structures[configuration(row)].add(tuple(int(row[field]) for field in ("players", "states", "edges")))
    cases = (
        ("CYCLE-ANTI", "e_nash", {"n": 4, "property": "zero_0"}, r"CYCLE-ANTI ($n=4$)"),
        ("CYCLE-ANTI", "e_nash", {"n": 5, "property": "zero_0"}, r"CYCLE-ANTI ($n=5$)"),
        ("CYCLE-ANTI", "e_nash", {"n": 6, "property": "zero_0"}, r"CYCLE-ANTI ($n=6$)"),
        ("ROBOT-CORRIDOR", "e_nash", {"m": 8, "query": "both"}, r"ROBOT-CORR.\ ($m=8$)"),
        ("ROBOT-CORRIDOR", "e_nash", {"m": 24, "query": "both"}, r"ROBOT-CORR.\ ($m=24$)"),
        ("PUNISH-THRESHOLD", "e_nash", {"d": 2, "delta": 0, "query": "target"}, r"PUNISH-THR.\ ($d=2$)"),
        ("PUNISH-THRESHOLD", "e_nash", {"d": 3, "delta": 0, "query": "target"}, r"PUNISH-THR.\ ($d=3$)"),
        ("CHARGE-SHARE", "nonemptiness", {"n": 2, "b": 3, "query": "nonempty"}, r"CHARGE-SHARE ($b=3$)"),
    )
    rows = []
    for family, query, parameters, label in cases:
        key = (family, query, "ltl", json.dumps(parameters, sort_keys=True))
        (players, states, edges), = structures[key]
        row = runtimes[key]
        assert int(row["completed"]) == int(row["total"])
        times = [phases[key][phase] for phase in ("model_construction", "punishment_value", "checker_total")]
        cells = [rf"\textbf{{{value:.2f}}}" if value == max(times) else f"{value:.2f}" for value in times]
        rows.append(table_row(label, players, states, edges, *cells,
                              f"{float(row['median_wall_time_s']):.2f}"))
    caption = (
        r"Arena sizes and median times in seconds for selected main-suite instances. "
        r"All queries are E-Nash except CHARGE-SHARE (Non-Emptiness), and PUNISH-THRESHOLD uses $\delta=0$. "
        r"Model covers parsing, arena construction and export of restricted arenas, Punish.\ the punishment values, "
        r"and the temporal check also automaton translation and product construction for LTL. "
        r"The largest phase median in each row is in bold. The total includes process startup."
    )
    headings = r"Instance & Players & States & Trans. & Model & Punish. & \shortstack{Temporal\\check} & Total\\"
    write_table(output, "performance.tex", "tab:performance", caption, "lrrrrrrr", headings, rows,
                spacing=2.5, placement="tb")


def write_temporal(output, summaries, extension_summaries):
    experiments = [(8, size, summaries) for size in (1, 2, 4, 8)]
    experiments.append((16, 16, extension_summaries))
    runtimes = {
        directory: {configuration(row): row for row in pr.read_csv(directory / "solved_vs_timed_out_by_size.csv")}
        for directory in {directory for _, _, directory in experiments}
    }
    rows = []
    for checkpoints, size, directory in experiments:
        parameters = json.dumps({"a": size, "g": size, "m": checkpoints}, sort_keys=True)
        cells = []
        for mode in ("gr1", "ltl"):
            row = runtimes[directory]["ROBOT-CORRIDOR-SERVICE", "e_nash", mode, parameters]
            completed, total = int(row["completed"]), int(row["total"])
            if int(row["timed_out"]) == total:
                elapsed = "Timeout"
            elif 2 * completed > total:
                elapsed = f"{float(row['median_wall_time_s']):.2f}"
            else:
                elapsed = "--"
            cells.extend((elapsed, f"{completed}/{total}"))
        rows.append(table_row(checkpoints, size, *cells))
    caption = (
        r"E-Nash on ROBOT-CORRIDOR-SERVICE. The first four rows vary the numbers of "
        r"assumptions $a$ and guarantees $g$ on an arena with eight checkpoints ($m=8$). "
        r"The last row increases both $m$ and $a=g$ to 16. "
        r"Times are wall-clock medians in seconds."
    )
    headings = "\n".join((
        r" & & \multicolumn{2}{c}{Direct GR(1)} & \multicolumn{2}{c}{General LTL}\\",
        r"\cline{3-4}\cline{5-6}",
        r"$m$ & $a=g$ & Median (s) & Completed & Median (s) & Completed\\",
    ))
    write_table(output, "temporal_comparison.tex", "tab:temporal-comparison", caption,
                "ccrrrr", headings, rows, placement="!htbp")


def span(values, braces=False):
    low, high = f"{min(values):.2f}", f"{max(values):.2f}"
    text = low if low == high else f"{low}--{high}"
    return f"{{{text}}}" if braces else text


GAME_NAMES = {"Power": "Power control", "Medium": "Medium access"}


def praline_order(games):
    return sorted(games, key=lambda game: (game[0] != "Power", game[1], game[2]))


def write_praline_results(output, games):
    rows, previous = [], None
    for key in praline_order(games):
        name, players, level = key
        game = games[key]
        queries = game["queries"]
        assert all(query["all_match"] for query in queries)
        rows.append(table_row(GAME_NAMES[name] if name != previous else "", players, level, game["states"],
                              span([q["model"] for q in queries], True),
                              span([q["solve"] for q in queries], True),
                              span([q["total"] for q in queries])))
        previous = name
    caption = (
        r"EVE-MP on the games from PRALINE: number of players $n$, maximum level or initial energy (Level), "
        r"number of states, and, in seconds, the range over the queries of the median times for building the model "
        r"(reading the SRML file and constructing the arena), for solving it (punishment values, restricted arenas "
        r"and temporal check), and in total, including start-up. Each query was run five times, except on the "
        r"two-player power-control game with level 5 and on the three-player games, where it was run once."
    )
    headings = r"Game & $n$ & Level & States & Model & Solve & Total\\"
    write_table(output, "praline_results.tex", "tab:praline-results", caption, "lcrrrrr", headings, rows,
                spacing=4)


def write_praline(output, games):
    rows, previous = [], None
    for key in praline_order(games):
        name, players, level = key
        game = games[key]
        assert all(row["oracle_match"] is True and row["process_status"] == "success"
                   for row in game["praline_rows"])
        rows.append(table_row(name if name != previous else "", players, level, game["states"],
                              game["equilibria"], f"{game['praline_median']:.3f}",
                              span([q["total"] for q in game["queries"]])))
        previous = name
    caption = (
        r"Games from PRALINE, power control and medium access: number of players $n$, maximum level or "
        r"initial energy (Level), number of states (the arena has $|\St|\cdot 2^n$ transitions), number of "
        r"equilibrium payoff vectors (Eq.), median time of a PRALINE run, and range of the median times of the "
        r"EVE-MP queries (Table~\ref{tab:praline-results}), in seconds. Every run returned the expected answer."
    )
    headings = r"Game & $n$ & Level & States & Eq. & PRALINE & EVE-MP\\"
    write_table(output, "praline.tex", "tab:praline", caption, "lcrrrrr", headings, rows,
                spacing=4, placement="!ht")


ABLATION_CASES = (
    ("cycle_anti_4_zero_0_e_nash", r"CYCLE-ANTI ($n=4$)"),
    ("cycle_anti_5_zero_0_e_nash", r"CYCLE-ANTI ($n=5$)"),
    ("robot_corridor_8_both_e_nash", r"ROBOT-CORRIDOR ($m=8$)"),
    ("robot_corridor_8_service_8_8_e_nash_ltl", r"SERVICE ($m=a=g=8$), LTL"),
)


def ablation_cells(rows):
    """Whole-run median, or Timeout if most runs timed out; closed-walk median over completed runs."""
    completed = [row for row in rows if row["process_status"] == "success"]
    assert all(row["process_status"] in ("success", "timeout") for row in rows)
    whole = f"{median(r['outer_wall_time_s'] for r in rows):.2f}" if 2 * len(completed) > len(rows) else "Timeout"
    walks = f"{median(r['profiling_v1']['feasibility']['feasibility_time_s'] for r in completed):.2f}"
    return whole, walks, {row["observed_result"] for row in completed}


def write_ablation(output, records):
    groups = pr.by_experiment(pr.batch_rows(records, "review", "review_ablation_v1", "runs"))
    rows = []
    for experiment, label in ABLATION_CASES:
        hybrid, hybrid_walks, answers = ablation_cells(groups[f"{experiment}__hybrid"])
        smt, smt_walks, smt_answers = ablation_cells(groups[f"{experiment}__smt_only"])
        answer, = answers | smt_answers
        rows.append(table_row(label, "YES" if answer else "NO", hybrid, smt, hybrid_walks, smt_walks))
    caption = (
        r"E-Nash with and without the LP stage of Algorithm~\ref{alg:closed-walk}: median times in seconds over "
        r"five runs. SERVICE is ROBOT-CORRIDOR-SERVICE; without the LP, one of its five runs completed, and its "
        r"closed-walk time is that of this run."
    )
    headings = "\n".join((
        r" & & \multicolumn{2}{c}{Whole run} & \multicolumn{2}{c}{Closed walks}\\",
        r"Instance & Answer & LP+Z3 & Z3 & LP+Z3 & Z3\\",
    ))
    write_table(output, "ablation.tex", "tab:ablation", caption, "lcrrrr", headings, rows, placement="!ht")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, default=Path(__file__).resolve().parents[2] / "records")
    parser.add_argument("--analysis-dir", required=True, type=Path,
                        help="directory with the analyze_sweeps.py outputs main/ and extension/")
    parser.add_argument("--output-dir", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    output = args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    measured_rows = pr.read_csv(args.analysis_dir / "main" / "results.csv")
    extension_rows = pr.read_csv(args.analysis_dir / "extension" / "results.csv")
    enash = charging_groups(args.records)
    write_coverage(output, measured_rows, enash, extension_rows)
    write_charging(output, enash, anash_groups(args.records), measured_rows)
    write_performance(output, measured_rows, args.analysis_dir / "main" / "summaries")
    write_temporal(output, args.analysis_dir / "main" / "summaries", args.analysis_dir / "extension" / "summaries")
    games = pr.praline_games(args.records)
    write_praline_results(output, games)
    write_praline(output, games)
    write_ablation(output, args.records)
    print("Generated outcomes, temporal_comparison, charging, performance, praline_results, praline and ablation")


if __name__ == "__main__":
    main()
