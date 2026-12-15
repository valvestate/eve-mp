"""Recompute and validate the paper's main-suite analysis from the records, without running solvers.

Runs analysis/analyze_sweeps.py on the six main-suite batches (302 measured
runs) and on the largest service instance (ext_16_16, 10 runs), then checks
the outcome counts and compares every CSV with the committed reference under
paper-assets/analysis/.

A temporary Git archive preserves the manifest bytes used in session hashes,
including on Windows checkouts configured to convert LF to CRLF. A Git clone
uses committed HEAD; an exported artifact uses its supplied files. Records
are never modified.

The records come from a Docker image without a .git directory, so each
session's git_commit_full is null and analyze_sweeps.py reports one
"Missing provenance" error per batch. That is the only error accepted here;
the commit (59758ab, now 04c7f7a, see docs/commit-map.md) is recorded out of
band in records/environment/host-and-images.txt.
"""
import argparse
import csv
import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = Path("paper-assets/analysis")
MAIN_BATCHES = (
    "final_cycle_core_v1", "final_cycle_boundary_v1", "final_robot_corridor_v1",
    "final_punishment_v1", "final_temporal_v1", "final_charge_share_v1",
)
EXPECTED = {
    # analysis name: (input batches, manifests, measured runs, outcomes)
    "main": (MAIN_BATCHES, MAIN_BATCHES, 302, {"false": 78, "no_oracle": 9, "timeout": 6, "true": 209}),
    "extension": (("ext_16_16",), ("final_temporal_ext_16_16_v1",), 10, {"timeout": 5, "true": 5}),
}
ACCEPTED_ERROR = "Missing provenance: session metadata has no git_commit_full"


def rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def snapshot_tree(directory):
    if (ROOT / ".git").exists() and shutil.which("git"):
        archive = subprocess.run(["git", "-C", str(ROOT), "-c", "core.autocrlf=false",
                                  "archive", "--format=tar", "HEAD"],
                                 check=True, stdout=subprocess.PIPE).stdout
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as source:
            source.extractall(directory, filter="data")
    else:
        shutil.copytree(ROOT, directory, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "records", "outputs", ".git"))


def analyse(snapshot, records, name, output):
    batches, manifests, runs, outcomes = EXPECTED[name]
    inputs = [str(records / "main" / batch / "results.jsonl") for batch in batches]
    manifest_paths = [str(snapshot / "eve-py/src/sweep/manifests" / f"{manifest}.json") for manifest in manifests]
    for path in inputs:
        if not Path(path).is_file():
            raise SystemExit(f"Missing record file {path}: extract eve-mp-records-cav2027.tar.gz "
                             "so that records/ is next to this repository's README, or pass --records")
    process = subprocess.run([sys.executable, str(snapshot / "analysis/analyze_sweeps.py"),
                              "--input", *inputs, "--manifest", *manifest_paths, "--output-dir", str(output)],
                             cwd=snapshot, capture_output=True, text=True)
    report = json.loads((output / "sanity.json").read_text(encoding="utf-8"))
    unexpected = [error for error in report["errors"] if not error.endswith(ACCEPTED_ERROR)]
    if unexpected or report["warnings"] or process.returncode not in (0, 1):
        sys.stderr.write(process.stdout + process.stderr)
        raise AssertionError(f"{name}: unexpected validation errors or warnings: {unexpected or report['warnings']}")
    if report["measured_rows"] != runs or report["outcomes"] != outcomes:
        raise AssertionError(f"{name}: expected {runs} runs with outcomes {outcomes}, "
                             f"got {report['measured_rows']} with {report['outcomes']}")
    reference = snapshot / REFERENCE / name
    for relative in [Path("results.csv"), *[path.relative_to(reference)
                     for path in sorted((reference / "summaries").glob("*.csv"))]]:
        if rows(output / relative) != rows(reference / relative):
            raise AssertionError(f"{name}: recomputed data differ from {REFERENCE / name / relative}")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, default=ROOT / "records",
                        help="extracted records archive (default: records/ in the repository)")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    records = args.records.resolve()
    if output.exists():
        parser.error("Choose a new output directory; existing results are never overwritten")
    with tempfile.TemporaryDirectory(prefix="eve-mp-analysis-") as directory:
        snapshot = Path(directory)
        snapshot_tree(snapshot)
        for name in EXPECTED:
            report = analyse(snapshot, records, name, output / name)
            print(f"Verified {name}: {report['measured_rows']} measured runs, outcomes "
                  + ", ".join(f"{key}={value}" for key, value in report["outcomes"].items())
                  + "; all CSV results and summaries match paper-assets/analysis/" + name)


if __name__ == "__main__":
    main()
