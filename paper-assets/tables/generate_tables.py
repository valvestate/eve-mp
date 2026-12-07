"""Generate manuscript tables from the final EVE-MP analysis summaries."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def configuration(row):
    return (
        row["benchmark_family"], row["query_type"], row["temporal_mode"],
        json.dumps(json.loads(row["benchmark_parameters"]), sort_keys=True),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis-dir", required=True, type=Path)
    args = parser.parse_args()
    summaries = args.analysis_dir / "summaries"
    output = Path(__file__).resolve().parent

    families = ("CYCLE-ANTI", "ROBOT-CORRIDOR", "PUNISH-THRESHOLD", "CHARGE-SHARE", "ROBOT-CORRIDOR-SERVICE")
    measured_rows = read_csv(args.analysis_dir / "results.csv")
    groups = defaultdict(list)
    for row in measured_rows:
        groups[configuration(row)].append(row)
    outcomes = defaultdict(Counter)
    for key, attempts in groups.items():
        family = key[0]
        completed = [r for r in attempts if r["process_status"] == "success"]
        counts = outcomes[family]
        counts["runs"] += len(attempts)
        counts["completed"] += len(completed)
        if not completed:
            counts["unsolved"] += 1
        elif completed[0]["expected_result"] in ("True", "False"):
            assert all(r["oracle_match"] == "True" for r in completed)
            counts["matched"] += 1
        else:
            parameters = json.loads(attempts[0]["benchmark_parameters"])
            assert family == "CHARGE-SHARE" and parameters["n"] == 2 and parameters["b"] in (2, 3, 4)  # rerun_opt: b=4 Non-Emptiness now completes
            assert all(r["observed_result"] == "True" for r in completed)
            counts["analytical"] += 1
    lines = [
        r"\begin{table}[!htbp]",
        r"\centering",
        r"\caption{Correctness coverage of the main suite. Every completed verdict with a prespecified expected answer agrees. Matched, Analytical and Unsolved count configurations; Analytical denotes completed CHARGE-SHARE cases supported by the separate construction. The last column counts completed/attempted runs.}",
        r"\label{tab:final-outcomes}",
        r"\small",
        r"\setlength{\tabcolsep}{4pt}",
        r"\begin{tabular}{lrrrr}",
        r"\hline",
        r"Family & Matched & Analytical & Unsolved & \shortstack{Completed\\runs}\\",
        r"\hline",
    ]
    totals = Counter()
    for family in families:
        counts = outcomes[family]
        lines.append(f"{family} & {counts['matched']} & {counts['analytical']} & {counts['unsolved']} & {counts['completed']}/{counts['runs']}" + r"\\")
        totals.update(counts)
    lines.extend([
        r"\hline",
        f"Total & {totals['matched']} & {totals['analytical']} & {totals['unsolved']} & {totals['completed']}/{totals['runs']}" + r"\\",
        r"\hline", r"\end{tabular}", r"\end{table}",
    ])
    (output / "outcomes.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")

    runtimes = {configuration(row): row for row in read_csv(summaries / "solved_vs_timed_out_by_size.csv")}
    phases = defaultdict(dict)
    for row in read_csv(summaries / "phase_breakdown.csv"):
        phases[configuration(row)][row["phase"]] = float(row["median_seconds"])
    cases = (
        ("CYCLE-ANTI", "e_nash", {"n": 6, "property": "zero_0"}, r"CYCLE-ANTI ($n=6$)"),
        ("ROBOT-CORRIDOR", "e_nash", {"m": 24, "query": "both"}, r"ROBOT-CORRIDOR ($m=24$)"),
        ("PUNISH-THRESHOLD", "e_nash", {"d": 3, "delta": 0, "query": "target"}, r"PUNISH-THRESHOLD ($d=3$)"),
        ("CHARGE-SHARE", "nonemptiness", {"n": 2, "b": 3, "query": "nonempty"}, r"CHARGE-SHARE ($b=3$)"),
    )
    lines = [
        r"\begin{table}[!htbp]",
        r"\centering",
        r"\caption{The main bottleneck differs across benchmark families. Median times in seconds; the largest phase time in each row is bold. All queries are E-Nash except CHARGE-SHARE (Non-Emptiness). Phase medians are computed independently; totals include process startup.}",
        r"\label{tab:phase-times}",
        r"\small",
        r"\setlength{\tabcolsep}{4pt}",
        r"\begin{tabular}{lrrrr}",
        r"\hline",
        r"Instance & Model & Punishment & Checker & Total\\",
        r"\hline",
    ]
    for family, query, parameters, label in cases:
        key = (family, query, "ltl", json.dumps(parameters, sort_keys=True))
        row = runtimes[key]
        assert int(row["completed"]) == int(row["total"])
        times = [phases[key][phase] for phase in ("model_construction", "punishment_value", "checker_total")]
        times.append(float(row["median_wall_time_s"]))
        largest = max(times[:3])
        cells = [rf"\textbf{{{value:.2f}}}" if i < 3 and value == largest else f"{value:.2f}"
                 for i, value in enumerate(times)]
        lines.append(label + " & " + " & ".join(cells) + r"\\")
    lines.extend([r"\hline", r"\end{tabular}", r"\end{table}"])
    (output / "phases.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")

    structures = defaultdict(set)
    for row in measured_rows:
        if all(row[field] for field in ("players", "states", "edges")):
            structures[configuration(row)].add(tuple(int(row[field]) for field in ("players", "states", "edges")))
    size_cases = (
        ("CYCLE-ANTI", {"n": 4, "property": "zero_0"}, r"CYCLE-ANTI ($n=4$)"),
        ("CYCLE-ANTI", {"n": 6, "property": "zero_0"}, r"CYCLE-ANTI ($n=6$)"),
        ("ROBOT-CORRIDOR", {"m": 8, "query": "both"}, r"ROBOT-CORRIDOR ($m=8$)"),
        ("ROBOT-CORRIDOR", {"m": 24, "query": "both"}, r"ROBOT-CORRIDOR ($m=24$)"),
        ("PUNISH-THRESHOLD", {"d": 2, "delta": 0, "query": "target"}, r"PUNISH-THRESHOLD ($d=2$)"),
        ("PUNISH-THRESHOLD", {"d": 3, "delta": 0, "query": "target"}, r"PUNISH-THRESHOLD ($d=3$)"),
    )
    lines = [
        r"\begin{table}[!htbp]",
        r"\centering",
        r"\caption{Modest arena growth can accompany much larger runtime increases. Each pair compares two instances of the same family. Times are median E-Nash runtimes using the general LTL checker; PUNISH-THRESHOLD uses $\delta=0$.}",
        r"\label{tab:input-sizes}",
        r"\small",
        r"\setlength{\tabcolsep}{4pt}",
        r"\begin{tabular}{lrrrr}",
        r"\hline",
        r"Instance & Players & States & Transitions & Time (s)\\",
        r"\hline",
    ]
    previous_family = None
    for family, parameters, label in size_cases:
        if previous_family is not None and family != previous_family:
            lines.append(r"\hline")
        previous_family = family
        key = (family, "e_nash", "ltl", json.dumps(parameters, sort_keys=True))
        assert len(structures[key]) == 1
        players, states, edges = next(iter(structures[key]))
        median = float(runtimes[key]["median_wall_time_s"])
        lines.append(f"{label} & {players} & {states} & {edges} & {median:.2f}" + r"\\")
    lines.extend([r"\hline", r"\end{tabular}", r"\end{table}"])
    (output / "input_sizes.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")

    lines = [
        r"\begin{table}[!htbp]",
        r"\centering",
        r"\caption{Query choice changes verification cost on the same arena. CYCLE-ANTI at $n=5$, with identical rewards; times are medians over five repetitions using the general LTL checker. E-Nash has the highest total and checker times, shown in bold.}",
        r"\label{tab:query-costs}",
        r"\small",
        r"\begin{tabular}{lrr}",
        r"\hline",
        r"Query & Total time (s) & Checker time (s)\\",
        r"\hline",
    ]
    for query, label in (("nonemptiness", "Non-Emptiness"), ("e_nash", "E-Nash"), ("a_nash", "A-Nash")):
        key = ("CYCLE-ANTI", query, "ltl", json.dumps({"n": 5, "property": "zero_0"}, sort_keys=True))
        assert int(runtimes[key]["completed"]) == int(runtimes[key]["total"]) == 5
        total = float(runtimes[key]["median_wall_time_s"])
        checker = phases[key]["checker_total"]
        if query == "e_nash":
            lines.append(label + rf" & \textbf{{{total:.2f}}} & \textbf{{{checker:.2f}}}" + r"\\")
        else:
            lines.append(f"{label} & {total:.2f} & {checker:.2f}" + r"\\")
    lines.extend([r"\hline", r"\end{tabular}", r"\end{table}"])
    (output / "query_costs.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")

    lines = [
        r"\begin{table}[!htbp]",
        r"\centering",
        r"\caption{PUNISH-THRESHOLD accepts equality at the punishment value ($d=2$, $v=2/5$). The observed E-Nash answer agrees with the expected answer in all three repetitions of each case.}",
        r"\label{tab:threshold-results}",
        r"\small",
        r"\begin{tabular}{lcll}",
        r"\hline",
        r"Target $t$ & Relation & Expected & Observed\\",
        r"\hline",
    ]
    for delta, relation, verdict in ((-1, r"$t<v$", "NO"), (0, r"$t=v$", "YES"), (1, r"$t>v$", "YES")):
        key = ("PUNISH-THRESHOLD", "e_nash", "ltl", json.dumps({"d": 2, "delta": delta, "query": "target"}, sort_keys=True))
        attempts = [row for row in measured_rows if configuration(row) == key]
        assert len(attempts) == 3
        assert all(row["process_status"] == "success" and row["oracle_match"] == "True"
                   and row["observed_result"] == str(verdict == "YES") for row in attempts)
        lines.append(rf"${2+delta}/5$ & {relation} & {verdict} & {verdict} (3/3)" + r"\\")
    lines.extend([r"\hline", r"\end{tabular}", r"\end{table}"])
    (output / "thresholds.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Generated outcome, phase-timing, input-size, query-cost and threshold tables")


if __name__ == "__main__":
    main()
