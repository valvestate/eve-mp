# EVE-MP

EVE-MP checks NON-EMPTINESS, E-NASH and A-NASH for concurrent games with
mean-payoff objectives and LTL specifications, with a direct checker for
the supported GR(1) recurrence fragment. Strategies are pure and use finite
memory, without a fixed bound on the memory size.

## Repository status

This repository starts a fresh development history from the tested version 3
review artifact. Solver code, inputs, scripts and experimental records are
byte-identical to that archive. Only repository documentation, ignore rules
and the file inventory have changed.

Validation of the version 3 package passed in WSL and Docker with runtime
network access disabled: 21 analysis tests, 63 temporal tests, 26 feasibility
tests and all three smoke cases, with no failures or skips. Figures reproduce
without LaTeX. See `VALIDATION.md` for the reported checks and environment.
The Docker image still needs to be saved for the final artifact upload.

## Implementation map

- `eve-py/src/eve_mp.py`: command-line entry point.
- `eve-py/src/nonemptiness.py`, `enash.py`, `anash.py`: verification queries.
- `eve-py/src/mean_payoff.py`, `generatepun.py`: punishment computation.
- `eve-py/ltl_lim_avg_checker/core/ltllim_parser.py`: LTL checking pipeline.
- `eve-py/ltl_lim_avg_checker/core/gr1_checker.py`: direct GR(1) checker.
- `eve-py/ltl_lim_avg_checker/core/flow_lp.py`, `exact_feasibility.py`:
  payoff feasibility and exact rational certification.
- `eve-py/src/sweep/`, `analysis/`, `scripts/`: experiments and reproduction.

## Contents

- `eve-py/`, `ply/`: solver, benchmark generators, fixtures and tests.
- `analysis/`: analysis code, reference summaries, and exported run records.
- `analysis/supplementary/`: the separate charging E-Nash experiment.
- `paper-assets/`: table generators, plot data, plot sources and vector PDFs.
- `artifact/`: analysis reproduction and the charging equilibrium certificate.
- `provenance/`: experimental source snapshots and source-version mapping.
- `scripts/`: reviewer commands. No account or private Git repository is needed.

The main results contain 302 measured attempts across 68 configurations:
205 YES, 78 NO, six completed attempts without a prespecified expected answer,
and 13 timeouts. The six additional charging E-Nash attempts are separate;
all returned YES. Preliminary smoke attempts are excluded from these totals.

## Fast checks without a solver installation

Requires Python 3.12 or newer. Run from the extracted folder:

```sh
python scripts/verify_inventory.py
python scripts/reproduce_results.py
```

These commands verify file checksums, recompute the main analysis, check every
reference CSV, analyse the supplementary results, check the analytical charging
certificate, and regenerate the manuscript's table sources and plot data.
The second command writes to a fresh `outputs/` directory and refuses to
overwrite an existing run. An alternate directory can be supplied using
`--output-dir PATH`. Allow a few minutes; no solver experiment is run.

The expected supplementary medians are 4.4316 s (capacity 2) and 84.2695 s
(capacity 3), with inclusive IQRs 0.0494 s and 0.5996 s. These timings come
from a different machine from the main suite and are not a property-change
speed comparison.

## Solver environment and correctness checks

Use Linux x86-64, with Conda or Micromamba. `environment.yml` pins the principal
package versions from the successful Linux temporal checks and supplementary
experiment. It is not a reconstruction of the older main-suite environment.
Creating the environment requires internet access; solver runs and analysis
do not require network access once dependencies are installed.

```sh
conda env create -n eve-mp-review -f environment.yml
conda activate eve-mp-review
bash scripts/run_tests.sh
bash scripts/run_smoke.sh
```

The focused temporal suite has 63 tests. Its source version passed all 63
in Linux before this review export. The exported package passed its own Linux/container checks. The analysis tests and exact-feasibility checks
are also included in `run_tests.sh`.

The smoke command checks three small cases (YES, NO, and direct GR(1)), with
one attempt each and no warmups. Each has a 300-second timeout: allow up to
15 minutes, though normal completion is much faster. New smoke output is
written under `outputs/smoke/`. A successful run has no timeouts or errors,
and all verdicts match their expected answers.

The command-line interface reports verdicts, arena size and solving time.
`--profile-out` adds a JSON profiling record. Witness outcomes and equilibrium
strategy profiles are not exported. For a new input:

```sh
cd eve-py/src
python eve_mp.py e experiments/final_v1/robot_corridor_2.rml -q
python eve_mp.py --help
```

## Figures and tables

`scripts/reproduce_results.py` regenerates all five tabulated data sets and
four plot-data CSVs, and checks them against `paper-assets/`. The root output
contains the corresponding generated assets. Matplotlib renders both figures
as PDF and SVG without a TeX installation or a graphical display. After
installing the supplied environment, run:

```sh
bash scripts/build_figures.sh outputs/paper-assets
```

To reproduce the data and render both figures in one command, choose a fresh
output directory and run `python scripts/reproduce_results.py --plots`.
Rendering uses Matplotlib's bundled fonts with `text.usetex=False`.
For plotting alone, `python -m pip install matplotlib==3.11.2` is sufficient;
the solver environment is not required to plot the supplied CSVs.

The main figures show medians without error bars. The scaling figure separates
player growth from arena growth; the temporal figure compares LTL with direct
GR(1) checking. Completion annotations identify timeouts, which are not plotted
as completed runtimes. The single completed LTL run at the largest specification
uses an open marker. IQR statistics remain in the CSV summaries; add `--iqr`
when invoking `paper-assets/figures/plot_figures.py` to show IQR bars.

The container recipe includes Matplotlib and needs no TeX installation. The workflow
diagram is a manuscript illustration rather than an experimental output;
the manuscript itself is supplied separately with the paper submission.

## Full experiments (optional)

`bash scripts/run_experiments.sh` runs the main retained configurations and
the supplementary charging experiment sequentially, with the recorded
timeouts and repetition counts. Its worst-case budget is about 26 hours
plus startup and setup. It refuses to overwrite an existing output directory.
Do not use the full experiment command for the smoke test. New runtime values
depend on the machine, environment and load. Run outputs are always separate
from the archived records.

Suggested host resources are 4 logical CPUs and 8 GiB RAM for the small
checks; 16 GiB RAM is preferable for the full suite and container build.
These are practical allocations, not measured lower bounds.

## Provenance and redaction

`provenance/source-versions.json` maps the records to the supplied historical
source snapshots. The current solver includes later error-handling fixes;
do not attribute historical measurements to that version.

The exported records replace personal usernames, home directories, email
addresses, host names and private process names with generic placeholders. Recorded verdicts,
timings, parameters, source revision identifiers, dirty flags and manifest
hashes are preserved. Source exports remove private development comments
and replace machine-specific paths. Executable syntax is checked against
the originals after excluding docstrings and normalising those paths.
Original experiment archives are preserved separately from this repository.

No development history, private review notes, exploratory launchers, or
unfinished manuscript are included. Necessary licensing and
third-party attribution are retained. See `LICENSE` and `NOTICE.md`.

## Packaging for evaluation

The sibling ZIP checksum identifies this exact upload. `MANIFEST.sha256`
identifies each file inside the extracted package. For a Docker-format
submission, follow `CONTAINER.md` to build, test and export the image, then
include that saved image in the final upload. A Dockerfile alone is not a
prebuilt runtime.
