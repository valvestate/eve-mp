# CAV 2027 Artifact: EVE-MP: A Quantitative Rational Verification Tool

EVE-MP checks Non-Emptiness, E-Nash and A-Nash for concurrent games in which
the players have mean-payoff objectives, with properties in LTL and a direct
checker for the recurrence fragment of GR(1). Strategies are pure and use
finite memory. Every answer is decided in exact arithmetic.

This artifact contains the tool, its tests, every benchmark model, the
scripts that ran the experiments of the paper, and the records of those
runs. From the records it reproduces, in seconds, every table and figure of
the paper and the numbers quoted in its text. It can also rerun the
experiments themselves.

The artifact consists of:

* this repository (source, models, scripts, and the paper's tables and
  figures under `paper-assets/`);
* `eve-mp-records-cav2027.tar.gz`: the records of the runs behind the
  paper (4.6 MB, 60 MB extracted). Extract it in the repository root, which
  creates `records/`;
* the Docker image `eve-mp-image-cav2027.tar.gz`, with every dependency
  installed (see `CONTAINER.md`).

Licence: GNU GPL v3 (`LICENSE`); third-party notices in `NOTICE.md`.

## Requirements

* **CPU cores:** 1 is enough. Every experiment runs on one core, one run at
  a time. The paper's runs used an Intel Core i5-1135G7 (4 cores, 8 threads).
* **RAM:** 2 GiB for the smoke test, the unit tests and the reproduction of
  the tables and figures; 8 GiB for the laptop subset; 12 GiB for the full
  reproduction (the three-player PRALINE game at level 8 uses up to
  8.2 GiB). The paper's laptop had 11 GiB available to WSL2.
* **Disk:** about 2 GiB for the Docker image and 0.1 GiB for the repository
  and records. A full reproduction needs 1 GiB more (generated PRALINE models
  and new records).
* **Internet:** none with the Docker image; all commands below run with
  `--network none`. Building the image or the Conda environment yourself
  downloads packages.
* **Software:** Docker (Linux x86-64, or Docker Desktop with WSL2). Without
  Docker: Python 3.12 is enough to reproduce the tables and figures from the
  records (standard library only; Matplotlib for the plots), and
  `environment.yml` gives the solver environment (Conda or Micromamba).
* **Time:** smoke test about 2 minutes; reproduction of all tables and
  figures from the records under 1 minute; rerunning the experiments 3.8 h
  (laptop subset) or 6.5 h (full), as measured on the paper's laptop.

## What this artifact reproduces

| Paper element | Status | Step | Output (under `outputs/paper/`) |
|---|---|---|---|
| Table 2 `tab:temporal-comparison` | Reproduced | 1; rerun 2-3 | `paper-assets/tables/temporal_comparison.tex` |
| Fig. 4 `fig:results` (a), (b) | Reproduced | 1 (`--plots`); rerun 2-3 | `paper-assets/figures/results.pdf` |
| Table 3 `tab:final-outcomes` (318 runs) | Reproduced | 1; rerun 2-3 | `paper-assets/tables/outcomes.tex` |
| Table 4 `tab:praline-results` | Reproduced | 1; rerun 2-3 | `paper-assets/tables/praline_results.tex` |
| Table 5 `tab:charge-enash` | Reproduced | 1; rerun 2-3 | `paper-assets/tables/charging.tex` |
| Table 6 `tab:performance` | Reproduced | 1; rerun 2-3 | `paper-assets/tables/performance.tex` |
| CHARGE-SHARE equilibrium certificate (Sect. 4.4) | Reproduced | 1 | `charging-certificate.json` |
| Numbers quoted in Sects. 1, 4, 5 and the appendices | Reproduced, one deviation (see below) | 1; rerun 2-3 | `claims/claims.md` |
| Table 7 `tab:gr1-validation` (App. C) | Reproduced (answers) | 1; rerun 2-3 | `claims/claims.md` |
| Witness export and check (App. D) | Reproduced | 1; rerun 2-3 | `claims/claims.md` |
| Table 8 `tab:praline` (App. E) | Reproduced from the records; rerunning the PRALINE column needs a PRALINE image | 1; rerun 2-3 | `paper-assets/tables/praline.tex` |
| Fig. 5 `fig:appendix` (a)-(d) | Reproduced from the records; rerunning the PRALINE times in (d) needs a PRALINE image | 1 (`--plots`); rerun 2-3 | `paper-assets/figures/appendix.pdf` |
| Table 9 `tab:ablation` (App. G) | Reproduced | 1; rerun 2-3 | `paper-assets/tables/ablation.tex` |
| Table 1 `tab:related-tools`, Figs. 1-3 (corridor arena, workflow, closed walk) | Not applicable (no data) | | |

Table and figure numbers follow their order in the paper; the labels are
those of its LaTeX source. `docs/paper-mapping.md` lists, for each table,
figure and number, the records and the script that produce it. Absolute
running times depend on the hardware: on other machines the answers must
match, and the trends should match the paper.

## Smoke test (about 2 minutes)

Run these from the directory that holds this README and the records archive:

```sh
gunzip -c eve-mp-image-cav2027.tar.gz | docker load      # about 1 minute
tar -xzf eve-mp-records-cav2027.tar.gz                    # creates records/
mkdir -p outputs
alias evemp='docker run --rm --network none --user "$(id -u):$(id -g)" -e MPLCONFIGDIR=/tmp/mpl \
  -v "$PWD/records:/opt/eve-mp/records:ro" -v "$PWD/outputs:/opt/eve-mp/outputs" eve-mp:cav2027'
evemp python scripts/verify_inventory.py                                     # < 5 s
evemp bash scripts/run_smoke.sh                                              # about 10 s
evemp python scripts/reproduce_paper.py --plots --output-dir outputs/paper   # about 5 s
```

`--user` and `MPLCONFIGDIR` are needed because the outputs go to a
bind-mounted host directory (see `CONTAINER.md`). Expected output, in this
order (`...` marks omitted lines):

```
Verified 1478 packaged files.
...
Done: 3 run(s) executed, 0 skipped (already completed).
All three smoke verdicts match their expected answers.
Verified 3829 record files against records/SHA256SUMS.
Verified main: 302 measured runs, outcomes false=78, no_oracle=9, timeout=6, true=209; all CSV results and summaries match paper-assets/analysis/main
Verified extension: 10 measured runs, outcomes timeout=5, true=5; all CSV results and summaries match paper-assets/analysis/extension
Verified the analytical CHARGE-SHARE certificate (charging-certificate.json).
...
Verified 7 tables (byte for byte) and 7 figure-data CSVs.
Claims: 70 ok, 0 failed, 1 known deviations, 2 not checked (of 73); see /opt/eve-mp/outputs/paper/claims/claims.md
  deviation app.praline.checker_startup: paper '0.6', recomputed '0.55' (...)
Rendered results.pdf
...
All paper tables, figure data and quoted numbers reproduced. Results: /opt/eve-mp/outputs/paper
```

The three smoke runs take 1.3 s (E-Nash YES, direct GR(1)), 1.6 s (E-Nash
YES, LTL) and 4.6 s (E-Nash NO) on the paper's laptop. The two claims "not
checked" are the sizes of two generated input models, which exist only after
`scripts/make_praline_models.sh` has run. If something fails, please include
the console output in your review.

The unit tests take about 30 s:

```sh
evemp bash scripts/run_tests.sh      # 127 tests in 6 groups, each ending in "OK"
```

## Reproducing the results

### 1. Tables, figures and numbers from the records (under 1 minute)

```sh
evemp python scripts/reproduce_paper.py --plots --output-dir outputs/paper
```

This runs no solver. It:

* verifies the records against `records/SHA256SUMS`;
* recomputes the analysis of the 302 main-suite runs and of the 10 runs on
  the largest service instance;
* regenerates the seven tables and the seven figure-data files, and compares
  them with the paper's copies under `paper-assets/` (the tables byte for
  byte, the data row by row);
* recomputes 73 numbers quoted in the text (`outputs/paper/claims/claims.md`);
* renders the two figures into `outputs/paper/paper-assets/figures/`.

The figures match the paper's copies visually. The PDF bytes differ only in
font rasterisation, which depends on the Matplotlib build. Without Docker,
`python3 scripts/reproduce_paper.py` needs only Python 3.12; add `--plots`
if Matplotlib is installed.

### 2. Rerun the experiments

```sh
evemp bash scripts/run_paper_experiments.sh outputs/rerun laptop   # 3.8 h on the paper's laptop
evemp bash scripts/run_paper_experiments.sh outputs/rerun full     # 6.5 h, 12 GiB RAM
```

The script reruns every EVE-MP batch with the paper's settings (timeout
300 s, no warmup, the same repetitions and seeds). It writes the new records
in the layout of `records/`. Before the first run, it generates the 24
three-player PRALINE models (7-81 MB each, not in git, about 1 minute) and
checks them against their recorded hashes.

`laptop` leaves out the three-player PRALINE extension (levels 6-8), which
alone takes 2.7 h and up to 8.2 GiB of memory. On a laptop half as fast as
the paper's, the subset takes about 8 h. To run single batches, name them,
for example `... outputs/rerun laptop main/final_temporal_v1`.

Time per batch, summed from the records (paper's laptop; a timeout counts as
300 s):

| Batch (`records/...`) | Runs | Time | Supports |
|---|---|---|---|
| `main/final_cycle_core_v1` | 75 | 10 min | Tables 3, 6; Fig. 4(b) |
| `main/final_cycle_boundary_v1` | 6 | 30 min (all time out) | Table 3; Fig. 4(b) |
| `main/final_robot_corridor_v1` | 120 | 3 min | Tables 3, 6; Fig. 5(b) |
| `main/final_punishment_v1` | 12 | 1 min | Tables 3, 6 |
| `main/final_charge_share_v1` | 9 | 2 min | Tables 3, 5, 6; Fig. 5(c) |
| `main/final_temporal_v1` | 80 | 17 min | Tables 2, 3; Figs. 4(a), 5(a) |
| `main/charge_share_enash_both_work_v1` | 6 | 1 min | Tables 3, 5 |
| `main/ext_16_16` | 10 | 25 min (5 time out) | Tables 2, 3 |
| `review/review_gr1_validation_v1/runs` | 48 | 1 min | Table 7, App. C |
| `review/review_witness_v1/{exports,timing}` | 31 + 18 | 2 min | App. D |
| `review/review_charge_anash_v1/runs` | 6 | 1 min | Table 5 |
| `review/review_ablation_v1/runs` | 62 | 51 min (4 time out) | Table 9 |
| `praline/{examples,scaling,witness}` | 60 + 166 + 21 | 8 min | Tables 4, 8; Fig. 5(d) |
| `extension/robot_corridor` | 150 | 12 min | Fig. 5(b), Sect. 4.5 |
| `extension/charge_share` | 43 | 59 min (b = 7 times out) | Fig. 5(c), Sect. 4.4 |
| `extension/praline_power_2p` | 150 | 6 min | App. E |
| `extension/praline_power_3p` (full only) | 90 | 2.7 h | App. E |
| **Total** | | **6.5 h** (laptop subset 3.8 h) | |

### 3. Compare a rerun with the paper

```sh
evemp python scripts/compare_with_records.py outputs/rerun
```

For each batch, it prints how many experiments gave the same answer as the
paper's records (all must), the timeouts in both, and the median ratio of
new to recorded running time. It writes a per-experiment table to
`outputs/rerun/comparison.md`. After a **full** rerun, you can rebuild the
tables and figures from the new records:

```sh
evemp bash -c 'cd outputs/rerun && find . -type f ! -name SHA256SUMS | sed "s#^./##" | sort | xargs sha256sum > SHA256SUMS'
evemp python scripts/reproduce_paper.py --records outputs/rerun --plots --output-dir outputs/paper-rerun
```

Times differ from run to run, so this stops at the first table that differs
from the paper's copy. The generated tables in
`outputs/paper-rerun/paper-assets/tables/` can then be compared with the
paper's by eye.

### What is not reproduced, and why

* **PRALINE 1.3 timings** (`records/praline/praline_tool`: the PRALINE column
  of Table 8 and the blue markers of Fig. 5(d)). Rerunning them needs a
  separate PRALINE image, built by `scripts/praline_build_image.sh` from the
  PRALINE 1.3 sources with OCaml 4.14.5 and ocamlgraph 1.8.8, which needs
  network access (see `docs/PRALINE-REPORT.md`). Step 1 still reproduces the
  table and figure from the records.
* **Absolute times.** Reruns on other hardware give other times; answers
  and trends must match. Runs close to the 300 s limit can flip between
  completing and timing out: the smt-only ablation run on the service
  instance (Table 9: 1 of 5 runs completed, in 294 s) and CHARGE-SHARE b = 7.
* **One sentence of App. E**, "at least 0.6 seconds starting the temporal
  checker", is not supported as worded. The temporal-check phase, start-up
  included, has per-query medians from 0.55 s. The check reports it as a
  deviation. Two other numbers match only after the paper's own rounding of
  already-rounded values (11.7 for 11.648 s, and 0.11 for 0.104 s); see
  `docs/paper-mapping.md`.
* **Host description** (CPU, RAM and OS of the paper's laptop) is recorded
  in `records/environment/` and the `RUN-RECORD.md` files, not recomputed.

## Using EVE-MP on new inputs

```sh
evemp bash -c 'cd eve-py/src && python eve_mp.py e experiments/final_v1/robot_corridor_2.rml -q'
evemp bash -c 'cd eve-py/src && python eve_mp.py --help'
```

Queries: `n` (Non-Emptiness), `e` (E-Nash), `a` (A-Nash). `--profile-out`
writes a JSON profile, `--witness-out` the lasso of a YES answer, and
`--feasibility-mode smt-only` disables the LP stage. The input language is
SRML with `payoffs` blocks. The paper's models are in
`eve-py/src/experiments/` and their generators in `eve-py/src/benchmarks/`.

Implementation map:

* `eve-py/src/eve_mp.py`: command-line entry point.
* `eve-py/src/nonemptiness.py`, `enash.py`, `anash.py`: the three queries.
* `eve-py/src/mean_payoff.py`, `mp_solver/`: punishment values (exact, one
  strongly connected component at a time) and restricted arenas.
* `eve-py/ltl_lim_avg_checker/core/ltllim_parser.py`: LTL checking (Spot).
* `eve-py/ltl_lim_avg_checker/core/gr1_checker.py`: direct GR(1) checker.
* `eve-py/ltl_lim_avg_checker/core/flow_lp.py`, `exact_feasibility.py`:
  the LP proposal and the exact Z3 closed-walk checks (Algorithm 1).
* `eve-py/src/sweep/`: experiment runner and manifests. Each manifest
  fixes every experiment's expected answer before the runs.

## Repository layout

* `eve-py/`, `ply/`: the tool, benchmark generators, models and tests.
* `paper-assets/`: the paper's tables and figures, their generators, the
  reference analysis and the claims check (see `paper-assets/README.md`).
* `scripts/`: `reproduce_paper.py`, `run_paper_experiments.sh`,
  `compare_with_records.py`, `run_tests.sh`, `run_smoke.sh`,
  `make_praline_models.sh`, `verify_inventory.py`, and the batch drivers
  used for the paper's runs (`review_*`, `praline_*`, `rerun_opt/`).
* `artifact/`: the main-suite analysis check and the CHARGE-SHARE
  certificate.
* `analysis/`: the analysis tool. `analysis/sample_data/` holds older
  development records used as test fixtures, not the paper's records.
* `docs/`: `paper-mapping.md`; `commit-map.md` (the history was rewritten on
  7 December 2026, so run records and reports quote old commit SHAs; this
  file gives the new ones); oracle notes for the benchmarks; reports on the
  PRALINE case study and the review experiments.
* `provenance/`: source snapshots behind earlier records.
* `records/` (not in git): the extracted records archive.

## Provenance

All records come from one rerun of the solver at commit `59758ab`
(published as `04c7f7a`, see `docs/commit-map.md`) on 5-6 December 2026. The
runs were sequential, in the image `eve-mp:v4`, with `--network none`, a
300 s timeout and no warmup. `records/README.md` describes each batch, and
`records/REDACTIONS.md` lists the redactions (the home-directory path and
host name in the run records). `VALIDATION.md` records the checks of this
artifact.

`MANIFEST.sha256` lists every file of the repository except `records/`;
`python scripts/verify_inventory.py` checks it.
