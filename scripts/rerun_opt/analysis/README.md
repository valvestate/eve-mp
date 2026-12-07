# Rerun analysis: comparison scripts and run drivers

These scripts produced `RERUN-OPT-REPORT.md` (6 Dec 2026): the rerun of every EVE-MP
experiment with the optimised solver at `59758ab`, and its comparison with the earlier
records. They are copied here unchanged, as they were run.

**They contain absolute paths under `/home/banaspati/` that must be adapted** before use
on another machine: the rerun workspace `/home/banaspati/eve-mp-rerun-opt` (with the
checkout in `checkout/` and results in `outputs/`), and the old record directories below.
`run_step7.sh` also reads `work/hostcheck/hostcheck.json` from that workspace, which is
not in this repository.

| File | What it does |
|---|---|
| `run_chain_1to5.sh` | steps 1-5: tests, "before" preflight smoke, differential checks, main suite, 16x16 extension, review experiments, Praline case study, independent witness checks |
| `run_step6.sh`, `run_step6b_7.sh` | step 6: `rerun_opt_extension_v1`, one series at a time (`scripts/rerun_opt/extension_driver.py`); `run_step6b_7.sh` runs the last series, then step 7 |
| `run_step7.sh` | step 7: interleaved host check, old image `eve-mp-review:v3` vs new `eve-mp:v4`, then the "after" preflight smoke |
| `run_analysis.sh` | step 8: the paper's analysis pipeline, tables and figures on the rerun records |
| `compare_runtime.py` | old vs new runtime per experiment and per batch |
| `compare_verdicts.py` | old vs new verdicts, run by run (uses `BATCHES` and `load()` from `compare_runtime.py`) |

## Records compared (`BATCHES` in `compare_runtime.py`)

Old records:

* main suite, 2 Dec 2026: `/home/banaspati/eve-mp-cav2027-run-20261202/outputs/experiments/<batch>`
  and `.../outputs/experiments-ext-16-16/ext_16_16`;
* review experiments, 4 Dec 2026: `/home/banaspati/eve-mp-review/outputs/review_*_v1/...`;
* Praline case study: `/home/banaspati/eve-mp-review/outputs/praline_v1` (original solver,
  including `praline_tool`, Praline 1.3) and `/home/banaspati/eve-mp-review/outputs/praline_v1_optfix` (final).

New records (this rerun), under `/home/banaspati/eve-mp-rerun-opt/outputs/`:
`main/experiments/<batch>`, `main_ext/ext_16_16`, `review/review_*_v1/...` and
`praline/{examples,scaling,witness,praline_tool}`.
