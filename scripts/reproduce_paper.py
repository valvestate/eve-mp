"""Regenerate every table, figure and quoted number of the paper from the records, and check them.

This is the artifact's fast path: it runs no solver. It needs Python 3.12
and the standard library; --plots also needs Matplotlib (in the Docker image
and in environment.yml).

Steps (all outputs go to a fresh --output-dir):
  1. verify the records archive against records/SHA256SUMS;
  2. recompute the main-suite analysis (302 runs) and the ext_16_16 analysis
     (10 runs) and compare them with paper-assets/analysis/;
  3. check the analytical CHARGE-SHARE certificate against the SRML models;
  4. regenerate the seven tables and the seven figure-data CSVs and compare
     them with the copies under paper-assets/ (tables byte for byte);
  5. recompute the numbers quoted in the text (paper-assets/claims/);
  6. with --plots, render figures/results.pdf and figures/appendix.pdf.
docs/paper-mapping.md says which records and script produce each item.
"""
import argparse
import csv
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TABLES = ("outcomes", "temporal_comparison", "charging", "performance", "praline_results", "praline", "ablation")
FIGURE_DATA = ("temporal_formula", "cycle", "temporal_arena", "corridor", "corridor_ext", "charge_share", "praline")
FIGURES = ("results", "appendix")


def run(*arguments, cwd=ROOT, quiet=False):
    sys.stdout.flush()
    subprocess.run([sys.executable, *map(str, arguments)], cwd=cwd, check=True,
                   stdout=subprocess.DEVNULL if quiet else None)


def csv_rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def verify_records(records):
    sums = records / "SHA256SUMS"
    if not sums.is_file():
        raise SystemExit(f"{sums} not found: extract eve-mp-records-cav2027.tar.gz in the repository root "
                         "(it creates records/) or pass --records DIR")
    count = 0
    for line in sums.read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        path = records / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit(f"Records checksum mismatch or missing file: {name}")
        count += 1
    print(f"Verified {count} record files against records/SHA256SUMS.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--records", type=Path, default=ROOT / "records",
                        help="extracted records archive (default: records/)")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs" / "paper")
    parser.add_argument("--plots", action="store_true", help="also render the two figures (needs Matplotlib)")
    args = parser.parse_args()
    records, output = args.records.resolve(), args.output_dir.resolve()
    if output.exists():
        parser.error(f"{output} already exists; supply a fresh --output-dir")
    verify_records(records)
    output.mkdir(parents=True)

    run(ROOT / "artifact/reproduce_analysis.py", "--records", records, "--output-dir", output / "analysis")
    run(ROOT / "artifact/validate_charge_share.py", "--output", output / "charging-certificate.json", quiet=True)
    print("Verified the analytical CHARGE-SHARE certificate (charging-certificate.json).")

    assets = output / "paper-assets"
    shutil.copytree(ROOT / "paper-assets", assets, ignore=shutil.ignore_patterns("__pycache__"))
    run(assets / "tables/generate_tables.py", "--records", records, "--analysis-dir", output / "analysis")
    run(assets / "figures/generate_data.py", "--summary",
        output / "analysis/main/summaries/solved_vs_timed_out_by_size.csv")
    run(assets / "figures/generate_appendix_data.py", "--records", records)

    for name in TABLES:
        generated = (assets / f"tables/{name}.tex").read_bytes()
        if generated != (ROOT / f"paper-assets/tables/{name}.tex").read_bytes():
            raise AssertionError(f"Table {name}.tex differs from paper-assets/tables/{name}.tex")
    for name in FIGURE_DATA:
        if csv_rows(assets / f"figures/{name}.csv") != csv_rows(ROOT / f"paper-assets/figures/{name}.csv"):
            raise AssertionError(f"Figure data {name}.csv differs from paper-assets/figures/{name}.csv")
    print(f"Verified {len(TABLES)} tables (byte for byte) and {len(FIGURE_DATA)} figure-data CSVs.")

    sys.stdout.flush()
    claims = subprocess.run([sys.executable, str(assets / "claims/check_claims.py"), "--records", str(records),
                             "--analysis-dir", str(output / "analysis"), "--output-dir", str(output / "claims"),
                             "--repository", str(ROOT)], cwd=ROOT)
    if claims.returncode:
        raise AssertionError("A number quoted in the paper was not reproduced; see claims/claims.md")

    if args.plots:
        figures = assets / "figures"
        for name in FIGURES:
            run(figures / f"plot_{name}.py", cwd=figures)
            same = (figures / f"{name}.pdf").read_bytes() == (ROOT / f"paper-assets/figures/{name}.pdf").read_bytes()
            print(f"  {name}.pdf {'is identical to' if same else 'was rendered; compare it visually with'} "
                  f"paper-assets/figures/{name}.pdf")
    print(f"All paper tables, figure data and quoted numbers reproduced. Results: {output}")


if __name__ == "__main__":
    main()
