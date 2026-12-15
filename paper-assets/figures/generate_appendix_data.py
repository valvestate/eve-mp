"""Export the data of Fig. appendix (b)-(d) from the experiment records.

Writes, next to this script (or into --output-dir):
  corridor_ext.csv  ROBOT-CORRIDOR m = 28..64, median seconds per query
                    (rerun_opt_extension_v1; m <= 24 comes from corridor.csv)
  charge_share.csv  CHARGE-SHARE b = 2..6, median seconds per query
  praline.csv       PRALINE run median and EVE-MP query-median range per game

Number formats follow the files used for the paper: medians of the main
suite and of the review batches (three runs each) have two decimals, medians
of the extension batch one decimal. Configurations in which every run timed
out (CHARGE-SHARE b = 7) are not plotted; the figure shades them instead.
Standard library only.
"""
import argparse
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paper_records as pr  # noqa: E402

QUERIES = ("nonemptiness", "e_nash", "a_nash")


def extension_medians(records, series):
    """{size: {query: median}} for the sizes at which every run completed."""
    medians = {}
    for size, rows in pr.extension_rows(records, series).items():
        groups = pr.by_experiment(rows)
        if not all(row["process_status"] == "success" and row["oracle_match"] is True for row in rows):
            assert all(row["process_status"] == "timeout" for row in rows), (series, size)
            continue
        medians[size] = {pr.extension_query(experiment, series): pr.median(r["outer_wall_time_s"] for r in group)
                         for experiment, group in groups.items()}
    return medians


def corridor_ext(records):
    lines = ["m," + ",".join(QUERIES)]
    for size, medians in sorted(extension_medians(records, "robot_corridor").items()):
        lines.append(",".join([str(size)] + [f"{medians[q]:.1f}" for q in QUERIES]))
    return lines


def charge_share(records):
    values = defaultdict(dict)
    for row_group in pr.by_experiment(pr.batch_rows(records, "main", "final_charge_share_v1")).values():
        b = row_group[0]["profiling_v1"]["benchmark_parameters"]["b"]
        assert all(row["process_status"] == "success" for row in row_group)
        values[b]["nonemptiness"] = f"{pr.median(r['outer_wall_time_s'] for r in row_group):.2f}"
    for batch, query in (((("main", pr.CHARGING_BATCH)), "e_nash"),
                         (("review", "review_charge_anash_v1", "runs"), "a_nash")):
        for row_group in pr.by_experiment(pr.batch_rows(records, *batch)).values():
            b = row_group[0]["profiling_v1"]["benchmark_parameters"]["b"]
            assert all(row["process_status"] == "success" for row in row_group)
            values[b][query] = f"{pr.median(r['outer_wall_time_s'] for r in row_group):.2f}"
    for size, medians in extension_medians(records, "charge_share").items():
        for query, value in medians.items():
            assert query not in values[size]
            values[size][query] = f"{value:.1f}"
    lines = ["b," + ",".join(QUERIES)]
    for size in sorted(values):
        assert set(values[size]) == set(QUERIES), size
        lines.append(",".join([str(size)] + [values[size][q] for q in QUERIES]))
    return lines


def praline(records):
    games = pr.praline_games(records)
    lines = ["game,players,level,states,praline,evemp_min,evemp_max"]
    for key in sorted(games, key=lambda game: (game[0] != "Power", game[1], game[2])):
        name, players, level = key
        game = games[key]
        totals = [query["total"] for query in game["queries"]]
        lines.append(f"{name.lower()},{players},{level},{game['states']},{game['praline_median']:.3f},"
                     f"{min(totals):.2f},{max(totals):.2f}")
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, default=Path(__file__).resolve().parents[2] / "records")
    parser.add_argument("--output-dir", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name, lines in (("corridor_ext", corridor_ext(args.records)),
                        ("charge_share", charge_share(args.records)),
                        ("praline", praline(args.records))):
        (args.output_dir / f"{name}.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"Exported {name}: {len(lines) - 1} rows")


if __name__ == "__main__":
    main()
