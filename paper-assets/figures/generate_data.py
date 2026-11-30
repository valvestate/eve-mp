"""Export paper plot data from the verified per-configuration summary CSV."""
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", required=True, type=Path)
    args = parser.parse_args()
    with args.summary.open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source))
    tables = {name: defaultdict(dict) for name in ("cycle", "corridor", "temporal_arena", "temporal_formula")}
    for row in rows:
        parameters = json.loads(row["benchmark_parameters"])
        family = row["benchmark_family"]
        if family == "CYCLE-ANTI":
            tables["cycle"][parameters["n"]][row["query_type"]] = row
        elif family == "ROBOT-CORRIDOR":
            tables["corridor"][parameters["m"]][row["query_type"]] = row
        elif family == "ROBOT-CORRIDOR-SERVICE" and row["query_type"] == "e_nash":
            if parameters["a"] == parameters["g"] == 1:
                tables["temporal_arena"][parameters["m"]][row["temporal_mode"]] = row
            if parameters["m"] == 8 and parameters["a"] == parameters["g"]:
                tables["temporal_formula"][parameters["a"]][row["temporal_mode"]] = row
    output = Path(__file__).resolve().parent
    for name, configurations in tables.items():
        series = ("ltl", "gr1") if name.startswith("temporal") else ("nonemptiness", "e_nash", "a_nash")
        columns = ["x"]
        for label in series:
            columns.extend(f"{label}_{field}" for field in (
                "median", "minus", "plus", "partial", "timeout", "completed", "total",
            ))
        plotted = []
        for size, configuration in sorted(configurations.items()):
            point = {"x": size}
            for label in series:
                row = configuration[label]
                completed, total = int(row["completed"]), int(row["total"])
                median = float(row["median_wall_time_s"]) if completed else None
                point[f"{label}_median"] = median if completed == total else "nan"
                point[f"{label}_partial"] = median if 0 < completed < total else "nan"
                point[f"{label}_timeout"] = 300 if int(row["timed_out"]) else "nan"
                point[f"{label}_minus"] = median - float(row["q1_wall_time_s"]) if row["q1_wall_time_s"] else 0
                point[f"{label}_plus"] = float(row["q3_wall_time_s"]) - median if row["q3_wall_time_s"] else 0
                point[f"{label}_completed"] = completed
                point[f"{label}_total"] = total
            plotted.append(point)
        with (output / f"{name}.csv").open("w", encoding="utf-8", newline="") as destination:
            writer = csv.DictWriter(destination, fieldnames=columns)
            writer.writeheader()
            writer.writerows(plotted)
        print(f"Exported {name}: {len(plotted)} configurations")


if __name__ == "__main__":
    main()
