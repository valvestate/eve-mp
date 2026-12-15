# Paper-to-records mapping

Which records and which script produce each table, figure and number of the
CAV 2027 paper (snapshot of 8 December 2026, paper repository commit
`1de8ff1` plus one uncommitted sentence in Sect. 4.2). All records come from
one rerun of the optimised solver (`59758ab`, published as `04c7f7a`) on
5-6 December 2026, in the image `eve-mp:v4`, on the paper's laptop (see
`records/README.md`). They ship separately as `eve-mp-records-cav2027.tar.gz`
and are read from `records/`.

`python scripts/reproduce_paper.py` regenerates and checks everything below.
"Check" names the claim id in `outputs/.../claims/claims.md`
(`paper-assets/claims/check_claims.py`); tables are compared byte for byte
with `paper-assets/tables/`, figure data row by row with `paper-assets/figures/`.

Abbreviations: `M` = `records/main/`, `R` = `records/review/`,
`P` = `records/praline/`, `X` = `records/extension/`;
`gen_tables` = `paper-assets/tables/generate_tables.py`,
`gen_data` = `paper-assets/figures/generate_data.py`,
`gen_app` = `paper-assets/figures/generate_appendix_data.py`,
`analysis` = `analysis/analyze_sweeps.py` run by `artifact/reproduce_analysis.py`.

## Tables

| Paper | File | Records | Script |
|---|---|---|---|
| Table `tab:final-outcomes` (318 runs, 72 configurations) | `tables/outcomes.tex` | `M/final_*_v1` (302) via `analysis`, `M/charge_share_enash_both_work_v1` (6), `M/ext_16_16` (10) via `analysis` | `gen_tables` |
| Table `tab:temporal-comparison` | `tables/temporal_comparison.tex` | `M/final_temporal_v1` (rows m = 8), `M/ext_16_16` (row m = 16) | `analysis` + `gen_tables` |
| Table `tab:praline-results` (inline) | `tables/praline_results.tex` | `P/examples`, `P/scaling` (226 runs, 58 queries); Model = in-process time before the printed query time, Solve = printed query time (stdout log), Total = outer wall time | `gen_tables` |
| Table `tab:charge-enash` | `tables/charging.tex` | E-Nash: `M/charge_share_enash_both_work_v1`; A-Nash: `R/review_charge_anash_v1/runs`; Non-Emptiness: `M/final_charge_share_v1` via `analysis` | `gen_tables` |
| Table `tab:performance` | `tables/performance.tex` | `M/final_*_v1` via `analysis` (`phase_breakdown.csv`, `solved_vs_timed_out_by_size.csv`) | `gen_tables` |
| Table `tab:gr1-validation` (App. C) | inline, no measured values | `R/review_gr1_validation_v1` (cases and answers) | claims `agree.gr1_validation`, `app.gr1.*` |
| Table `tab:praline` (App. E, inline) | `tables/praline.tex` | Eq. and PRALINE time: `P/praline_tool`; EVE-MP range: `P/examples`, `P/scaling` | `gen_tables` |
| Table `tab:ablation` (App. G, inline) | `tables/ablation.tex` | `R/review_ablation_v1/runs`; whole run = median outer wall time (Timeout if most runs timed out), closed walks = median `feasibility.feasibility_time_s` of completed runs | `gen_tables` |
| Table `tab:related-tools` (Sect. 1) | inline, qualitative | none | not applicable |

## Figures

| Paper | Panel | Data file | Records | Script |
|---|---|---|---|---|
| Fig. `fig:results` (`figures/results.pdf`) | (a) service, m = 8, a = g = 1..8 | `temporal_formula.csv` | `M/final_temporal_v1` | `analysis` + `gen_data`; `plot_results.py` |
| | (b) CYCLE-ANTI n = 2..8 | `cycle.csv` | `M/final_cycle_core_v1`, `M/final_cycle_boundary_v1` | same |
| Fig. `fig:appendix` (`figures/appendix.pdf`) | (a) service, a = g = 1, m = 2..16 | `temporal_arena.csv` | `M/final_temporal_v1` | `analysis` + `gen_data`; `plot_appendix.py` |
| | (b) ROBOT-CORRIDOR m = 2..64 | `corridor.csv`, `corridor_ext.csv` | `M/final_robot_corridor_v1`; `X/robot_corridor` | `gen_data`, `gen_app` |
| | (c) CHARGE-SHARE b = 2..7 | `charge_share.csv` | `M/final_charge_share_v1`, `M/charge_share_enash_both_work_v1`, `R/review_charge_anash_v1/runs`, `X/charge_share` (b = 7: all time out, shaded) | `gen_app` |
| | (d) PRALINE games | `praline.csv` | `P/praline_tool`, `P/examples`, `P/scaling` | `gen_app` |

`charge_share.csv` and `corridor_ext.csv` use the number formats of the
paper's files: two decimals for medians of the main suite and review
batches, one decimal for the extension batch.

## Numbers in the text

| Where | Claim | Records | Check |
|---|---|---|---|
| Sect. 1 | GR(1) 1.5 s against LTL 177.3 s on the largest formula | `M/final_temporal_v1` | `intro.1.5_vs_177.3` |
| Sect. 4.1 | 318 runs = 308 main suite incl. charging + 10 on the largest service instance | `M/*` | `setup.runs`, `setup.main_suite_runs`, `setup.extension_runs` |
| Sect. 4.1 | Python 3.12.13, Spot 2.15.1, Z3 5.1.0; timeout 300 s | `records/environment/`, `M/*/session_*.json` | `setup.version.*`, `setup.timeout` |
| Sect. 4.1 | Intel Core i5-1135G7, 11 GiB, Ubuntu 22.04.5 under WSL2, same image | `records/environment/host-and-images.txt`, `RUN-RECORD.md` files | not checked by script (host description) |
| Sect. 4.2 | < 2 s up to four assumptions/guarantees; 1.48 s vs 177.25 s; ranges 1.40-1.68 and 174.25-180.91 | `M/final_temporal_v1` | `gr1.small_formulas`, `gr1.8x8.*` |
| Sect. 4.2 | translation + product = median 75% of LTL checker time | `M/final_temporal_v1` profiles (`spot_translation_time_s + product_time_s` over `checker_wall_time_s`) | `gr1.translation_share` |
| Sect. 4.2 | arena 2 to 16 checkpoints: LTL 1.35 -> 1.89 s, GR(1) 1.30 -> 1.71 s, within 0.2 s | `M/final_temporal_v1` | `gr1.arena.*` |
| Sect. 4.2 | 16 x 16: GR(1) 1.72 s (1.69-1.83), all five LTL runs time out | `M/ext_16_16` | `gr1.16x16.*` |
| Sect. 4.3 | 298 matched, 9 no-oracle YES, 11 timeouts | `M/*` | `agree.matched`, `agree.no_oracle`, `agree.timeouts` |
| Sect. 4.3 | PUNISH-THRESHOLD answers at, above and below the value | `M/final_punishment_v1` | `agree.punish` |
| Sect. 4.3, App. C | 48 GR(1) validation runs all correct; medians 1.2-1.5 s; branch check | `R/review_gr1_validation_v1/runs`, `.../branch_check` | `agree.gr1_validation`, `app.gr1.medians`, `app.gr1.branch_check` |
| Sect. 4.3 | 226 runs of 58 queries correct; PRALINE 1.3 lists the expected payoffs | `P/examples`, `P/scaling`, `P/praline_tool` | `praline.runs`, `praline.tool` |
| Sect. 4.3 | two-player query at most 3.4 s; 3p power: arena 10.3-11.7 of 13.5-14.7 s, solving 2.1-2.6 s | `P/examples`, `P/scaling` | `praline.two_player_max`, `praline.3p.*` |
| Sect. 4.3, App. E | model sizes 4.5 KB, 7.3 MB, 81 MB; PRALINE description 1.4 KB | input files (`eve-py/src/experiments/praline_v1/`; the 3p models are generated by `scripts/make_praline_models.sh`) | `app.praline.size.*` |
| Sect. 4.4 | b = 3: punishment values 7.48 of 9.08 s | `M/charge_share_enash_both_work_v1` | `charging.b3_punishment` |
| Sect. 4.4 | A-Nash YES at b = 2, 3; Non-Emptiness YES at b = 4 | `R/review_charge_anash_v1/runs`, `M/final_charge_share_v1` | `charging.anash`, `charging.b4` |
| Sect. 4.4, App. F | all three queries YES up to b = 6 in at most 99 s, timeout at b = 7 | `X/charge_share` | `charging.ext` |
| Sect. 4.4 | the certificate script checks the inequality and schedules on the three models | `eve-py/src/experiments/final_v1/charge_share_2_{2,3,4}_nonempty.rml` | `artifact/validate_charge_share.py` (run by `reproduce_paper.py`) |
| Sect. 4.5 | n = 5 temporal check 53.15 s, n = 6 1.40 s; CYCLE-ANTI n <= 6 done, n = 7, 8 time out | `M/final_cycle_*` | `scal.cycle*` |
| Sect. 4.5 | all corridor runs complete; E-Nash 1.42 -> 2.27 s (m = 8 -> 24); at most 7.4 s at m = 64 | `M/final_robot_corridor_v1`, `X/robot_corridor` | `scal.corridor.*` |
| Sect. 5 | GR(1) two orders of magnitude faster; LP reduces closed-walk time to fractions of a second | `M/final_temporal_v1`, `R/review_ablation_v1` | `conclusion.two_orders`, `ablation.*` |
| App. D | 31 export runs, 29 witnesses all pass the independent check, periods 4-60 steps; overhead at most 0.11 s on three instances | `R/review_witness_v1/exports` (+ `independent_checks.jsonl`), `R/review_witness_v1/timing` | `witness.*` |
| App. E | ~0.7 s Python start-up; >= 0.6 s temporal-checker start-up; 1.2 s on the 5-state game with < 0.01 s before the check; ~11 of 14 s on 3p power; PRALINE reports 100 states vs 99 | `P/examples`, `P/scaling`, `P/praline_tool` | `app.praline.*` |
| App. E | 2p power to level 10 (<= 3.1 s), 3p to level 8 (729 states, <= 215 s), arena > 90% at level 8 | `X/praline_power_2p`, `X/praline_power_3p` | `app.praline.ext.*` |
| App. F | 64 checkpoints = 320 states; EVE-MP faster than PRALINE on 3p power | `X/robot_corridor`, `P/*` | `app.figures.*` |
| App. G | Z3 certifies the LP candidate within 35 ms; smt-only closed walks 3.21, 4.04, 128.66 s; 4 of 5 service runs time out; no LP candidate on CYCLE-ANTI(5) | `R/review_ablation_v1/runs` | `ablation.*` |

## Numbers that do not reproduce exactly

* App. E, "at least 0.6 seconds starting the temporal checker": the
  temporal-check phase (which includes the checker's start-up) has per-query
  medians from 0.55 s and single runs from 0.535 s. Reported as a deviation
  (`app.praline.checker_startup`); "about 0.6 s" would match.
* Sect. 4.3, "10.3--11.7": the upper end is the table value 11.65 rounded up
  a second time (unrounded 11.648 s). Accepted within rounding
  (`praline.3p.model_high`).
* App. D, "at most 0.11 seconds": the unrounded difference of medians is
  0.104 s; the text subtracts the rounded medians 2.15 and 2.04. Holds as an
  upper bound (`witness.overhead`).

## Records not used by the paper

The 2 December rerun of the paper's original code, the 4 December review
batches, the PRALINE batches `praline_v1` and `praline_v1_optfix`, the
old-versus-new host check and the differential check of the 5 December rerun
support the rerun report but no number of the paper; they are not in the
archive. `analysis/sample_data/` holds older development records used only
as test fixtures.
