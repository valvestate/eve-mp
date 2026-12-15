"""Read the experiment records behind the paper (standard library only).

The records are the archive eve-mp-records-cav2027.tar.gz, extracted so that
its top-level folder is ``records/``. See docs/paper-mapping.md for which
batch supports which table, figure and number.
"""
import csv
import json
import re
import statistics
from collections import defaultdict
from pathlib import Path

# Batches of the main suite analysed by analysis/analyze_sweeps.py (302 runs).
MAIN_BATCHES = (
    "final_cycle_core_v1", "final_cycle_boundary_v1", "final_robot_corridor_v1",
    "final_punishment_v1", "final_temporal_v1", "final_charge_share_v1",
)
CHARGING_BATCH = "charge_share_enash_both_work_v1"   # 6 runs, E-Nash
EXTENSION_BATCH = "ext_16_16"                       # 10 runs, largest service instance
EXTENSION_MANIFEST = "final_temporal_ext_16_16_v1"


def read_csv(path):
    with Path(path).open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def measured(path):
    """Measured (non-warmup) rows of a results.jsonl file."""
    rows = []
    with Path(path).open(encoding="utf-8") as source:
        for line in source:
            if line.strip():
                row = json.loads(line)
                if not row.get("warmup"):
                    rows.append(row)
    return rows


def by_experiment(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["experiment_id"]].append(row)
    return groups


def median(values):
    return statistics.median(list(values))


def batch_rows(records, *parts):
    return measured(Path(records).joinpath(*parts, "results.jsonl"))


def printed_query_time(batch_dir, row):
    """The query time EVE-MP prints on stdout, e.g. 'E-Nash: YES  (0.6008s)'.

    It covers everything after the arena is built: punishment values,
    restricted arenas and the temporal check.
    """
    text = (Path(batch_dir) / row["stdout_path"]).read_text(encoding="utf-8")
    found = re.findall(r"\(([0-9.]+)s\)", text)
    if len(found) != 1:
        raise ValueError(f"Expected one printed query time in {row['stdout_path']}")
    return float(found[0])


PRALINE_NAME = re.compile(r"praline_(power_control|medium_access)_(\d)p_[LE](\d+)")


def praline_game(name):
    game, players, level = PRALINE_NAME.match(name).groups()
    return ("Power" if game == "power_control" else "Medium", int(players), int(level))


def praline_queries(records):
    """Per-query statistics for the 58 EVE-MP queries on the PRALINE games.

    Model = in-process time before the printed query time (reading the SRML
    file and building the arena); Solve = printed query time; Total = outer
    wall-clock time including process start-up. Medians over repetitions.
    """
    queries = {}
    for batch in ("examples", "scaling"):
        directory = Path(records) / "praline" / batch
        for experiment, rows in by_experiment(measured(directory / "results.jsonl")).items():
            solve = [printed_query_time(directory, row) for row in rows]
            model = [row["profiling_v1"]["total_wall_time_s"] - s for row, s in zip(rows, solve)]
            states = {row["profiling_v1"]["structural"]["states"] for row in rows}
            assert len(states) == 1, experiment
            queries[experiment] = {
                "game": praline_game(experiment), "states": states.pop(), "runs": len(rows),
                "model": median(model), "solve": median(solve),
                "total": median(row["outer_wall_time_s"] for row in rows),
                "all_match": all(row["process_status"] == "success" and row["oracle_match"] is True
                                 for row in rows),
                "rows": rows,
            }
    return queries


def praline_games(records):
    """Group praline_queries by game; adds the PRALINE 1.3 runs of the same game."""
    games = defaultdict(lambda: {"queries": []})
    for query in praline_queries(records).values():
        game = games[query["game"]]
        game["queries"].append(query)
        game["states"] = query["states"]
    tool = by_experiment([
        dict(row, experiment_id=row["instance"])
        for row in measured(Path(records) / "praline" / "praline_tool" / "results.jsonl")
    ])
    for instance, rows in tool.items():
        game = games[praline_game(instance)]
        solutions = {row["n_solutions_listed"] for row in rows}
        assert len(solutions) == 1, instance
        game["praline_rows"] = rows
        game["praline_median"] = median(row["outer_wall_time_s"] for row in rows)
        game["equilibria"] = solutions.pop()
        game["praline_states"] = rows[0]["states"]
    return dict(games)


def extension_rows(records, series):
    """Measured rows of one series of the rerun_opt_extension_v1 batch, keyed by size."""
    base = Path(records) / "extension" / series
    return {int(path.name): measured(path / "results.jsonl")
            for path in sorted(base.iterdir()) if (path / "results.jsonl").is_file()}


def extension_query(experiment_id, series):
    """Short query label of an extension experiment id."""
    if series in ("robot_corridor", "charge_share"):
        for query in ("nonemptiness", "e_nash", "a_nash"):
            if query in experiment_id:
                return query
    return experiment_id.split("__", 1)[1]
