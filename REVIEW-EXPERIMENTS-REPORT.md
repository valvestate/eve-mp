# EVE-MP: CAV 2027 review experiments (items 9–12)

- Date: 2026-12-04 (all times UTC)
- Branch: `cav2027-review-experiments`, from `243a49a6509d4e30654a233af76a77a9f1491114` (the paper's solver revision)
- Checkout: `/home/banaspati/eve-mp-review`, a fresh clone of the zip's `checkout/`, which was left untouched
- Image: `eve-mp-review:v3`, `sha256:813532d1e9deacd985bac7b817c8697df0a5a0173975d7f0e8431d682ce811e0`. Not rebuilt.
  - In-image versions: Python 3.12.13, Spot 2.15.1, z3-solver 5.1.0, SciPy 1.18.0, NumPy 2.5.2, python-igraph 1.0.0.
  - Networking was disabled for every container.
- Host: Intel i5-1135G7 (4 cores, 8 threads), 11 GiB RAM, Ubuntu 22.04.5 LTS on WSL2 (kernel 6.18.58.1), Docker 29.1.3. The same machine as the paper's rerun, otherwise idle (load average about 1.0 throughout).
- Protocol: `python -m sweep.runner` with manifests, 300 s timeout per attempt, no warmup, sequential runs. Wall-clock time is the runner's outer subprocess time, which includes process startup.

All verdicts that had an expected answer matched it. No verdict differed between feasibility modes, and none differed between the GR(1) and LTL checkers. `validate_lasso` never failed.

## 0. Preflight (before and after the changes)

| | `run_tests.sh` | `run_smoke.sh` |
|---|---|---|
| Before (base commit + wrapper only) | 110 tests, 0 failures, 0 skips | 3/3 verdicts match (38.1 s, 35.5 s, 8.9 s) |
| After (HEAD) | 127 tests (the 110 + 17 new), 0 failures, 0 skips | 3/3 verdicts match (22.7 s, 23.3 s, 7.8 s) |

Logs are in `outputs/preflight_before_logs/`, `outputs/preflight_after_logs/`, `outputs/preflight_before/` and `outputs/preflight_after/`. Two earlier "before" smoke attempts failed for environmental reasons; see Deviations 2.

## 1. Item 9: ablation of the hybrid LP+SMT closed-walk check

Output: `outputs/review_ablation_v1/` (`runs/`, `review_ablation_summary.{csv,md}`). Manifest `review_ablation_v1.json`. 5 measured repetitions, 3 for PUNISH-THRESHOLD. Modes were interleaved by `--seed 20261204`.

Column definitions:
- **Feasibility time:** summed over all `mscc_flow_feasibility` calls in the run. It covers the SciPy LP, the fixed-support Z3 certification and the full Z3 search.
- **Calls:** feasibility calls per run (the same in every repetition).
- **Certified:** calls settled by fixed-support certification of the SciPy candidate.
- **Full search, no candidate:** calls where SciPy proposed nothing (LP infeasible; in smt-only, every call with edges).
- **Edgeless:** calls on an MSCC with no edges, which return immediately.
- **Full search after failed certification** is omitted from the table because it was 0 in every run.

| Instance | Mode | Verdict | Completed | Median wall (s) | Range (s) | Median feasibility time (s) | Calls | Certified | Full search, no candidate | Edgeless |
|---|---|---|---|---|---|---|---|---|---|---|
| CYCLE-ANTI(4) E-Nash | hybrid | YES | 5/5 | 1.88 | 1.83–1.93 | 0.019 | 1 | 1 | 0 | 0 |
| | smt-only | YES | 5/5 | 5.45 | 4.99–5.89 | 3.229 | 1 | 0 | 1 | 0 |
| CYCLE-ANTI(5) E-Nash | hybrid | NO | 5/5 | 59.74 | 58.04–61.87 | 50.532 | 1 | 0 | 1 | 0 |
| | smt-only | NO | 5/5 | 59.10 | 57.82–64.65 | 49.541 | 1 | 0 | 1 | 0 |
| PUNISH-THRESHOLD d=2, δ=0 | hybrid | YES | 3/3 | 35.78 | 34.79–35.94 | 0.021 | 2 | 1 | 0 | 1 |
| | smt-only | YES | 3/3 | 35.39 | 35.12–35.64 | 0.015 | 2 | 0 | 1 | 1 |
| PUNISH-THRESHOLD d=2, δ=−1 | hybrid | NO | 3/3 | 23.64 | 22.33–24.45 | 0.072 | 8 | 0 | 4 | 4 |
| | smt-only | NO | 3/3 | 22.39 | 22.03–22.62 | 0.060 | 8 | 0 | 4 | 4 |
| ROBOT-CORRIDOR(8) E-Nash | hybrid | YES | 5/5 | 7.45 | 7.10–8.07 | 0.017 | 1 | 1 | 0 | 0 |
| | smt-only | YES | 5/5 | 11.43 | 10.67–12.93 | 3.901 | 1 | 0 | 1 | 0 |
| ROBOT-CORRIDOR-SERVICE (8,8,8), GR(1) | hybrid | YES | 5/5 | 7.36 | 7.15–9.33 | 0.015 | 1 | 1 | 0 | 0 |
| | smt-only | YES | 5/5 | 8.26 | 8.06–9.19 | 0.648 | 1 | 0 | 1 | 0 |
| ROBOT-CORRIDOR-SERVICE (8,8,8), LTL | hybrid | YES | 5/5 | 170.89 | 165.90–174.83 | 0.285 | 184 | 1 | 56 | 127 |
| | smt-only | YES (2 runs), 3 timeouts | **2/5** | 295.13 (completed runs only) | 293.26–297.00 | 124.097 | 184 | 0 | 57 | 127 |

Every verdict equals the paper's expected answer, and verdicts are identical across modes (timeouts give no verdict). Full per-run data, including LP time, fixed-support Z3 time and full-search Z3 time, is in the CSV.

**Conclusion: hybrid is faster.** Whenever a feasible support exists, hybrid wins:
- CYCLE-ANTI(4): 1.9 s vs 5.5 s.
- ROBOT-CORRIDOR(8): 7.5 s vs 11.4 s.
- SERVICE GR(1): 7.4 s vs 8.3 s.
- SERVICE LTL: 171 s vs ≥ 293 s, with 3 of 5 smt-only runs timing out.

In each of these cases the LP's candidate was certified exactly by Z3 in about 10–30 ms. Without it, the full connected-support search took 0.6–124 s. When no feasible support exists (CYCLE-ANTI(5), PUNISH-THRESHOLD δ=−1) the LP proposes nothing, both modes run the same full search, and times are the same within noise. The LP stage costs at most 0.07 s per run here.

## 2. Item 10: validating the direct GR(1) checker on all branches

Output: `outputs/review_gr1_validation_v1/` (`runs/`, `branch_check/`, `review_gr1_validation_summary.{csv,md}`). Manifest `review_gr1_validation_v1.json`. Arena: ROBOT-CORRIDOR(2), 3 repetitions per checker. Derivations are in `docs/review_experiments_oracles.md`, committed in `e4bd3e6` before any run.

Existing coverage (detailed in the oracle note): unit tests already cover every `check_gr1` and `check_gr1_violation` branch on hand-built graphs. The assumption-violated branch, however, is only tested without payoff bounds, so no flow call happens. End to end (`test_mean_payoff_gr1.py`, CYCLE-ANTI with `true -> GF p`), there was no assumption-violated E-Nash YES, no non-vacuous E-Nash NO, and no A-Nash with assumptions. SERVICE and ALLOC are reused; AVIOL and ENO are new and fill those gaps.

| Instance | Formula | Query | Branch exercised (confirmed in `branch_check/`) | Expected | GR(1) | LTL | Median GR(1) (s) | Median LTL (s) |
|---|---|---|---|---|---|---|---|---|
| SERVICE(2,2) | `(GF at_0 ∧ GF at_1) → (GF cleared_0 ∧ GF cleared_1)` | E-Nash | guarantees_recur | YES | YES 3/3 | YES 3/3 | 1.37 | 1.38 |
| SERVICE(2,2) | same | A-Nash | no violation; no not-G_j SCC contains every assumption, so 0 flow calls | YES | YES 3/3 | YES 3/3 | 1.33 | 1.33 |
| ALLOC(2,2) | `(GF at_0 ∧ GF at_1) → (GF progress1_0 ∧ GF progress1_1)` | E-Nash | guarantees_recur | YES | YES 3/3 | YES 3/3 | 1.33 | 1.38 |
| ALLOC(2,2) | same | A-Nash | guarantee_fails | NO | NO 3/3 | NO 3/3 | 1.32 | 1.37 |
| AVIOL (new) | `GF contention → GF (progress_1 ∧ progress_2)` | E-Nash | **assumption_violated**: guarantee set empty, flow check with empty required-visit collection | YES | YES 3/3 | YES 3/3 | 1.33 | 1.38 |
| AVIOL (new) | same | A-Nash | guarantee_fails, payoff exactly at the 1/2 boundary | NO | NO 3/3 | NO 3/3 | 1.41 | 1.42 |
| ENO (new) | `GF at_0 → GF (progress_1 ∧ progress_2)` | E-Nash | **non-vacuous NO**: 1 flow call on the cyclic not-at_0 SCC, infeasible | NO | NO 3/3 | NO 3/3 | 1.33 | 1.33 |
| ENO (new) | same | A-Nash | guarantee_fails | NO | NO 3/3 | NO 3/3 | 1.33 | 1.37 |

The two checkers agree with each other and with the oracle on 48/48 runs. The timed runs use `-q`, so the branch was confirmed in a separate, untimed pass: one GR(1)-mode run per row with `--witness-out` and `--profile-out`, in `branch_check/`. That pass records the checker's printed `branch=`, the witness's temporal justification and the number of flow calls.

## 3. Item 11: lightweight witness export

Output: `outputs/review_witness_v1/`, containing:
- `exports/`: every entry of `final_package_smoke_v1`, `final_robot_corridor_v1` and `final_punishment_v1`, run once with `--witness-out`; 31 runs;
- `timing/`;
- `independent_checks/`;
- `review_witness_summary.*` and `review_witness_timing_summary.*`.

Implementation:
- `eve_mp.py --witness-out PATH` (off by default) writes:
  - the query and verdict, and z as exact rationals;
  - the prefix and period as arena states, mapped back from product states in LTL mode;
  - per step: the state's labels, each player's controlled-variable values, the rewards, and each player's punishment value at that state;
  - the exact mean payoff over the period;
  - per player, the largest punishment value reachable by a unilateral deviation from the lasso, with its step and target (it is always ≤ z_i);
  - the temporal justification: in LTL mode, the accepting product state(s) in the period; in GR(1) mode, the guarantee sets visited, the assumption avoided, or the failing guarantee avoided with the assumptions visited;
  - the `validate_lasso` result.
- It also prints a short summary.
- The checker subprocess gets `--witness-out` only when it is requested, and an export failure can never change a verdict.

The independent re-check, `scripts/check_witness.py`, reuses none of the solver's checks:
- It re-simulates the lasso through the `.rml` guarded commands with its own small interpreter: the environment init, each environment update under the step's action profile, the closing edge of the period, and each player's choice against its commands.
- It recomputes rewards and the period mean from the `payoffs` block.
- It checks the property on the lasso word with Spot (`spot.parse_word`).

Results:
- 31 runs; all verdicts matched the oracle.
- 29 runs exported a witness. The other 2 are E-Nash NO, which correctly have no witness.
- All 29 pass the independent check. For ROBOT-CORRIDOR it also confirms each payoff is ≥ 1/2.
- `validate_lasso` was valid for all 29, and for every feasible flow call in every review batch (137 calls). **It never failed.**
- Witnesses for ROBOT-CORRIDOR m = 2 … 24 and PUNISH-THRESHOLD d = 2, 3 have periods of 4–48 steps. The PUNISH-THRESHOLD δ=0 witness has payoffs exactly at the boundary, 2/5 = v_2 and 3/7 = v_3.

The test `test_review_witness.py`, now in `run_tests.sh`, covers ROBOT-CORRIDOR(2) E-Nash in LTL and GR(1) mode, and an A-Nash counterexample. In the batch run, the exported ROBOT-CORRIDOR(2) E-Nash witness is the turn-taking outcome: period c_1 →(R2 proceeds) p2_1 → c_0 →(R1 proceeds) p1_0 → c_1, with payoffs (3/4, 3/4). It satisfies GF progress_1 ∧ GF progress_2, which Spot confirms.

Default runs are unaffected (3 interleaved repetitions each):

| Instance | Verdict, default / with witness | Median default (s) | Range (s) | Median `--witness-out` (s) | Range (s) |
|---|---|---|---|---|---|
| PUNISH-THRESHOLD d=2, δ=0 | YES / YES | 35.08 | 34.77–36.04 | 35.44 | 34.98–36.30 |
| SERVICE (8,8,8), GR(1) | YES / YES | 7.10 | 7.10–7.36 | 7.11 | 7.10–7.40 |
| ROBOT-CORRIDOR(8) E-Nash | YES / YES | 7.50 | 7.00–7.50 | 7.25 | 7.05–7.72 |

The differences are within noise.

## 4. Item 12 (optional): A-Nash on CHARGE-SHARE

Output: `outputs/review_charge_anash_v1/`. Manifest `review_charge_anash_v1.json`. Same models as `charge_share_enash_both_work_v1`, LTL mode, 3 repetitions, with `--witness-out` on. There was **no expected answer**: none could be derived analytically, as stated in the oracle note.

| Instance | A-Nash GF work_1 ∧ GF work_2 | Completed | Median (s) | Range (s) |
|---|---|---|---|---|
| CHARGE-SHARE b=2 | YES | 3/3 | 7.45 | 7.00–7.50 |
| CHARGE-SHARE b=3 | YES | 3/3 | 128.83 | 125.41–136.04 |

b = 3 fits within the timeout. The answer is YES, so there is no counterexample to export or explain. The verdict is recorded as "no expected answer", not as a match. For comparison, the paper's rerun took 7.35 s and 140.49 s for E-Nash on the same models.

## 5. Surprises

- **The SciPy candidate was never wrong.** Across all hybrid runs, every proposed support was certified by Z3. Every full search in hybrid mode happened because the float LP was infeasible.
  - On ROBOT-CORRIDOR-SERVICE in LTL mode, 56 of the 184 flow calls are LP-infeasible MSCCs, which a full search then refutes cheaply (0.18 s in total). 127 calls are on edgeless MSCCs. The whole 124 s smt-only cost comes from the single feasible MSCC, which hybrid certifies in 28 ms.
  - Flow feasibility is only about 0.3 s of the 171 s hybrid run; the rest is spent outside the feasibility check. The prior baseline's FINAL-REPORT points to product/NBW construction there; this report did not measure that breakdown.
- **On CYCLE-ANTI(5), the full Z3 search dominates the run.** About 50 s of 60 s is spent proving one MSCC infeasible, in both modes. The float LP is infeasible there too, but that is not an exact certificate, so the code correctly still runs the search. A faster exact refutation, for example an exact LP without the connectivity constraint, is a possible future optimization. It was not attempted, because it would change solver behaviour.
- The SERVICE(2,2) A-Nash YES needs no flow call at all, as predicted: the SCC filter on assumption witnesses already rules out every counterexample.
- Smoke wall times in the "after" preflight (22.7 s and 23.3 s) were lower than "before" (38.1 s and 35.5 s) on the same verdicts. This is host variance, consistent with the interleaved ablation and timing data, where the default paths show no slowdown.

## 6. Deviations from the protocol

1. **No rebuild; code injected into the paper's image.** Each container mounts the branch read-only at `/src` and copies it over the image's `/opt/eve-mp` before the command runs (`scripts/review_docker.sh`). Paths, user (`mambauser`), writable tree and the pre-built Matplotlib cache are then the same as in the paper's runs. The image ID is unchanged.
2. **Two failed "before" preflight attempts, kept for the record.**
   - Attempt 1 ran as host UID 1000 with `HOME=/tmp`. All 3 smoke verdicts matched, but Matplotlib wrote a font-cache notice to stderr, which fails `run_smoke.sh`'s empty-stderr check.
   - Attempt 2 used a read-only tree; the checker could not write its `.hoa` files.
   - Both are in `outputs/preflight_before_attempt{1_uid1000,2_readonly}/`. The valid "before" preflight is `outputs/preflight_before*`.
3. **The git SHA is recorded out of band**, because the image has no git, so `session_*.json` has `git_commit_full: null`. This is the same convention as the paper's run. Every batch ran at `758dc18`.
4. **Dirty tree during 4 batches.** For witness exports, witness timing, CHARGE-SHARE and the ablation, the tree was dirty only through helper scripts that were untracked or modified but not used by the solver or runner (`review_analyze.py`, `review_check_witnesses.py`, and the wrapper fix to `review_run_batch.sh`). This is recorded in each `RUN-RECORD.md`. They were committed in `1ab7e69`.
5. **Recovered run records.** For the first 4 batches, the wrapper's final move failed: the stage directory was owned by the image user. The data was untouched. Those records were completed afterwards from the wrapper's saved temp files, with the end time taken from the last `results.jsonl` timestamp. The wrapper was fixed before the ablation batch.
6. **Runner extensions.** I added optional per-entry fields `measured_reps`, `feasibility_mode` and `witness`, plus `--witness-dir`. Entries without them run exactly as before; there is a unit test for this. Per-entry `measured_reps` is how the single ablation manifest gives PUNISH-THRESHOLD 3 repetitions and the rest 5.
7. **`run_tests.sh` gained 17 tests** for the new code, in a separate trailing block. The original 110 still run first and pass.
8. **Erratum in the item 11 oracle criterion.** The criterion wrongly required the file's property to hold on Non-Emptiness witnesses (Non-Emptiness checks `true`). The first independent check therefore flagged `robot_corridor_6_both_nonemptiness`. The checker was fixed, everything was re-checked (29/29 pass), and the first attempt is kept. An erratum was appended to the oracle note after the runs, in `092da6d`; the pre-run commit `e4bd3e6` is unchanged.
9. **Untimed GR(1) branch pass.** Branch confirmation for item 10 comes from a separate untimed pass (`branch_check/`), because the timed runs suppress solver output.
10. **Small behaviour changes on the default path.**
    - `eve_mp.py` now always exports `EVE_MP_FEASIBILITY_MODE` for the checker subprocess (default `hybrid`, the checker's own default).
    - When profiling is on, the profile record gains a `feasibility` block. Collecting it adds two timer calls per feasibility call. With profiling off there is no instrumentation.
    - Verdicts on all default-path runs equal the paper's answers. The timing check (§3) and the hybrid rows (§1) show no slowdown.
11. **The witness prefix is not minimal in the arena.** It is a shortest path in the product (LTL mode) or in the quantitative Kripke structure (QKS; GR(1) mode), so at the arena level it may repeat part of the period.

## 7. Files changed (`git diff --stat 243a49a..HEAD`)

Solver and CLI (all new behaviour is behind flags whose defaults reproduce the old behaviour):
- `eve-py/ltl_lim_avg_checker/core/flow_lp.py`: mode switch and per-call stats.
- `eve-py/ltl_lim_avg_checker/core/exact_feasibility.py`: optional stats.
- `eve-py/ltl_lim_avg_checker/core/ltllim_parser.py` and `core/gr1_checker.py`: pass the stats sink when metrics are on.
- `eve-py/ltl_lim_avg_checker/core/witness_lasso.py`: new.
- `eve-py/ltl_lim_avg_checker/main.py`: `--witness-out`.
- `eve-py/src/eve_mp.py`: `--feasibility-mode` and `--witness-out`.
- `eve-py/src/mean_payoff.py`: optional `witness` argument.
- `eve-py/src/witness_export.py`: new.
- `eve-py/src/mp_profiling.py`: feasibility aggregate.
- `eve-py/src/sweep/runner.py`.

Tests:
- `core/test_review_feasibility_mode.py`, `src/test_review_runner_profiling.py`, `src/test_review_witness.py`;
- `scripts/run_tests.sh`.

Experiments:
- `eve-py/src/sweep/build_review_manifests.py`;
- `sweep/manifests/review_{ablation,gr1_validation,witness,witness_timing,charge_anash}_v1.json`;
- `eve-py/src/experiments/review_v1/*.rml` (4 fixtures).

Scripts and docs:
- `scripts/review_docker.sh`, `review_run_batch.sh`, `check_witness.py`, `review_check_witnesses.py`, `review_analyze.py`;
- `docs/review_experiments_oracles.md`;
- this report.

The paper itself was not edited.
