# Validation

State of the CAV 2027 artifact (branch `artifact/cav2027`), checked on
15 December 2026. The paper's results come from the records of the
optimised-solver rerun of 5-6 December 2026 (`records/`, shipped as
`eve-mp-records-cav2027.tar.gz`). The v3 review package of 30 November 2026
and its records (302 runs: 205 YES, 78 NO, 13 timeouts, 6 without an expected
answer) are superseded; its development records remain in
`analysis/sample_data/` as test fixtures only.

## Records archive

* `eve-mp-records-cav2027.tar.gz`: 3,830 files (60.1 MB extracted, 4.6 MB
  compressed), SHA-256
  `6ead24aef86b821eaaa8e5b6054763dfce91b75083c224d233f8abff0ba731dd`.
  `records/SHA256SUMS` covers the other 3,829 files.
* Redaction, as in the v3 package: the home-directory path in 9
  `RUN-RECORD.md` files is replaced by `/home/artifact-user` and the host
  name by `artifact-host` (18 replacements, listed in
  `records/REDACTIONS.md`). A scan for user names, e-mail addresses,
  Windows user paths and IP addresses found nothing else.

## Reproduction from the records

`python3 scripts/reproduce_paper.py --output-dir <fresh>` on the host
(Python 3.12, no solver, about 2 s), from a fresh extraction of the archive:

* 3,829 record files match `records/SHA256SUMS`.
* Main suite: 302 measured runs, outcomes true 209, false 78, timeout 6,
  no_oracle 9; `ext_16_16`: 10 runs, true 5, timeout 5. Every recomputed CSV
  equals `paper-assets/analysis/`. The only validation error is the expected
  "Missing provenance: session metadata has no git_commit_full", once per
  batch (the image has no `.git`; the commit is recorded out of band).
* The CHARGE-SHARE certificate passes for b = 2, 3, 4.
* The seven tables equal the paper's tables byte for byte (`outcomes`,
  `temporal_comparison`, `charging`, `performance` against the paper
  repository's committed files; `praline_results`, `praline`, `ablation`
  against the table environments in its `main.tex`). The paper's working
  copies differ from these only in CRLF line endings. None of the tables
  carries `\newedit` markup.
* The seven figure-data CSVs equal the paper's (row by row; the paper's
  files also match byte for byte apart from line endings).
* Claims: 73 numbers checked, 70 match (72 when the generated PRALINE models
  are present), 1 known deviation (App. E, "at least 0.6 seconds starting the
  temporal checker": the per-query medians start at 0.55 s), 2 not checked
  without the generated models (their sizes, 7.3 MB and 81 MB, were checked
  against the regenerated files: 7,269,954 and 81,377,730 bytes).
* With `--plots`, inside the existing image `eve-mp:v4` with the branch
  bind-mounted: both figures render. They match the paper's PNG previews
  visually; the files differ by about one pixel of width and in font
  rasterisation (the paper's copies were rendered with a different
  Matplotlib build).

## Tests and smoke run

Run in the existing image `eve-mp:v4`
(`sha256:40f07a87e7aad17c7c050b7b57894b5abac589a9f2189d4fa177fd139acf7f6f`;
Python 3.12.13, Spot 2.15.1, Z3 5.1.0, NumPy 2.5.2, SciPy 1.18.0,
python-igraph 1.0.0, Matplotlib 3.11.2), with this branch bind-mounted and
`--network none --user "$(id -u):$(id -g)" -e MPLCONFIGDIR=/tmp/mpl`:

* `scripts/run_tests.sh`: 127 tests, all passed (21 analysis, 3 mean-payoff
  GR(1), 60 temporal, 26 feasibility, 8 feasibility-mode, 9 runner
  profiling and witness), exit 0.
* `scripts/run_smoke.sh`: 3 of 3 verdicts match (1.6 s, 4.6 s, 1.3 s), exit 0.
* `scripts/run_paper_experiments.sh ... laptop main/final_punishment_v1
  review/review_gr1_validation_v1/runs` (a driver check, 60 runs in 2 min,
  including the offline generation of the 24 three-player PRALINE models,
  all matching `GENERATED.sha256`), then `scripts/compare_with_records.py`:
  20 of 20 experiments give the paper's answers, median time ratios 0.95
  and 0.93.
* `scripts/verify_inventory.py`: all files of `MANIFEST.sha256` verified.

No full benchmark suite was rerun for this validation.

## Remaining release steps

* Build the image `eve-mp:cav2027` from this branch (the Dockerfile now
  makes `/opt/eve-mp` writable for `--user` runs and defaults to
  `scripts/reproduce_paper.py --plots`), rerun the commands of `CONTAINER.md`
  in it, and save it (`CONTAINER.md`).
* Upload the records archive and the image to Zenodo and add the DOI to
  `README.md`.
