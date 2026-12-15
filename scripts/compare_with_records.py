"""Compare a rerun (scripts/run_paper_experiments.sh) with the paper's records.

    python scripts/compare_with_records.py RERUN_DIR [--records records]

For every batch present in both directories, and every experiment in it,
compares the answers of completed runs and the median wall-clock times.
Prints one line per batch and writes RERUN_DIR/comparison.md with one line
per experiment. Exits 1 if a completed run gave a different answer from the
paper's records or from its expected answer; differences in time and
timeouts near the 300 s limit are reported, not treated as failures.
Standard library only.
"""
import argparse
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(path):
    rows = defaultdict(list)
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            if not row.get("warmup"):
                rows[row["experiment_id"]].append(row)
    return rows


def summary(rows):
    done = [row for row in rows if row["process_status"] == "success"]
    answers = {row["observed_result"] for row in done}
    times = [row["outer_wall_time_s"] for row in done]
    return {
        "runs": len(rows), "done": len(done),
        "timeouts": sum(row["process_status"] == "timeout" for row in rows),
        "answers": answers,
        "oracle_miss": sum(row.get("oracle_match") is False for row in done),
        "median": statistics.median(times) if times else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("rerun", type=Path)
    parser.add_argument("--records", type=Path, default=ROOT / "records")
    args = parser.parse_args()
    lines = ["| Batch | Experiment | Answer (paper / rerun) | Completed (paper / rerun) | "
             "Median s (paper / rerun) | Ratio |", "|---|---|---|---|---|---|"]
    failures = 0
    print(f"{'batch':42s} {'exps':>4s} {'same':>4s} {'diff':>4s} {'oracle':>6s} "
          f"{'t/o paper':>9s} {'t/o rerun':>9s} {'median ratio':>12s}")
    for new_file in sorted(args.rerun.glob("**/results.jsonl")):
        batch = new_file.parent.relative_to(args.rerun)
        old_file = args.records / batch / "results.jsonl"
        if not old_file.is_file():
            print(f"{str(batch):42s} not in the records; skipped")
            continue
        old, new = load(old_file), load(new_file)
        same = diff = misses = old_to = new_to = 0
        ratios = []
        for experiment in sorted(set(old) & set(new)):
            a, b = summary(old[experiment]), summary(new[experiment])
            misses += b["oracle_miss"]
            old_to += a["timeouts"]
            new_to += b["timeouts"]
            if a["answers"] and b["answers"]:
                if a["answers"] == b["answers"]:
                    same += 1
                else:
                    diff += 1
            ratio = b["median"] / a["median"] if a["median"] and b["median"] else None
            if ratio:
                ratios.append(ratio)
            fmt = lambda s: "/".join(sorted("YES" if v else "NO" for v in s["answers"])) or "-"
            lines.append(f"| {batch} | {experiment} | {fmt(a)} / {fmt(b)} | {a['done']}/{a['runs']} / "
                         f"{b['done']}/{b['runs']} | {a['median'] or 0:.2f} / {b['median'] or 0:.2f} | "
                         + (f"{ratio:.2f}" if ratio else "-") + " |")
        failures += diff + misses
        median_ratio = f"{statistics.median(ratios):.2f}" if ratios else "-"
        print(f"{str(batch):42s} {len(set(old) & set(new)):4d} {same:4d} {diff:4d} {misses:6d} "
              f"{old_to:9d} {new_to:9d} {median_ratio:>12s}")
    (args.rerun / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Per-experiment table: {args.rerun / 'comparison.md'}")
    if failures:
        print(f"{failures} experiments gave a different answer or missed their expected answer.")
        return 1
    print("No completed run gave a different answer. Ratio = rerun median / paper median "
          "(about 1 on hardware like the paper's laptop).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
