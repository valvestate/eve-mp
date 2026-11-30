# EVE-MP final suite v1 run protocol

The frozen experiment commit is `f0caebc661a21518b43bb7ff8bbcdf8145b8cce7`.

That commit adds the complete package:
- `experiments/final_v1/` (30 fixtures);
- the six `final_*_v1.json` main manifests;
- `final_package_smoke_v1.json`;
- the preparation and validation scripts;
- this protocol.

The only difference between this file and its copy at the frozen commit
is the hash above. Solver code is unchanged from the pilot v1 frozen
commit `3b1ec41c4a9df21f37452dbbb6533fe16126aae7`.

Every run in this protocol uses:
- no warmups;
- a 300-second per-attempt timeout;
- sequential execution;
- quiet solver output (the runner default);
- a clean Git tree.

The table below fixes the repetition count for each manifest. Do not
infer settings from manifest filenames.

| Manifest | Series | Entries | Measured reps | Attempts |
|---|---|---|---|---|
| `final_package_smoke_v1.json` | smoke | 3 | 1 | 3 |
| `final_cycle_core_v1.json` | A1 | 15 | 5 | 75 |
| `final_cycle_boundary_v1.json` | A2 | 6 | 1 | 6 |
| `final_robot_corridor_v1.json` | A3 | 24 | 5 | 120 |
| `final_punishment_v1.json` | B1 | 4 | 3 | 12 |
| `final_charge_share_v1.json` | B2 | 3 | 3 | 9 |
| `final_temporal_v1.json` | C1 + C2 | 16 | 5 | 80 |
| **Main suite total** | | **68** | | **302** |

In the worst case, where every attempt times out, the main suite takes
302 × 300 s ≈ 25.2 h.

## Setup

```bash
git switch --detach f0caebc661a21518b43bb7ff8bbcdf8145b8cce7
git switch -c experiments/final_v1
conda activate eve-mp
cd eve-py/src
git status --short                      # must print nothing
python -m sweep.validate_final_package  # static checks only; must exit 0
```

## Step 1: final-package smoke (run first)

This step checks that the new fixtures parse and run through their
intended solver paths. The three cases are all main-suite configurations
on fixtures that did not exist in pilot v1:

- ROBOT-CORRIDOR, m=12, E-NASH (`both`): expected result YES;
- PUNISH-THRESHOLD, d=2, delta=-1, E-NASH on `G F target`: expected
  result NO;
- ROBOT-CORRIDOR-SERVICE, m=8, (a,g)=(2,2), E-NASH, direct GR(1):
  expected result YES.

From `eve-py/src`, run exactly:

```bash
python -m sweep.runner \
  --manifest sweep/manifests/final_package_smoke_v1.json \
  --out-dir sweep/experiment_batches/final_package_smoke_001 \
  --timeout 300 --measured-reps 1 --warmup-reps 0 --require-clean
```

The smoke passes only if all three rows meet every one of these
conditions:
- `process_status=success`;
- `exit_code` is 0 or 1;
- `oracle_match=True`;
- `stderr_tail` is empty;
- `session_*.json` has `git_commit_full` equal to the frozen commit and
  `git_dirty=false`.

If any of these fails, stop. Do not start any main batch. Preserve
`final_package_smoke_001/` unchanged and report it.

## Step 2: six main batches (only after the smoke passes)

Run each batch separately, one command per manifest, in this order. Do
not combine them into a single script or command. Run each from
`eve-py/src`:

```bash
python -m sweep.runner \
  --manifest sweep/manifests/final_cycle_core_v1.json \
  --out-dir sweep/experiment_batches/final_cycle_core_001 \
  --timeout 300 --measured-reps 5 --warmup-reps 0 --require-clean

python -m sweep.runner \
  --manifest sweep/manifests/final_cycle_boundary_v1.json \
  --out-dir sweep/experiment_batches/final_cycle_boundary_001 \
  --timeout 300 --measured-reps 1 --warmup-reps 0 --require-clean

python -m sweep.runner \
  --manifest sweep/manifests/final_robot_corridor_v1.json \
  --out-dir sweep/experiment_batches/final_robot_corridor_001 \
  --timeout 300 --measured-reps 5 --warmup-reps 0 --require-clean

python -m sweep.runner \
  --manifest sweep/manifests/final_punishment_v1.json \
  --out-dir sweep/experiment_batches/final_punishment_001 \
  --timeout 300 --measured-reps 3 --warmup-reps 0 --require-clean

python -m sweep.runner \
  --manifest sweep/manifests/final_charge_share_v1.json \
  --out-dir sweep/experiment_batches/final_charge_share_001 \
  --timeout 300 --measured-reps 3 --warmup-reps 0 --require-clean

python -m sweep.runner \
  --manifest sweep/manifests/final_temporal_v1.json \
  --out-dir sweep/experiment_batches/final_temporal_001 \
  --timeout 300 --measured-reps 5 --warmup-reps 0 --require-clean
```

Put a plain-text `machine_info.txt` in every output directory, including
the smoke directory. It should record:
- OS and version;
- CPU model;
- total RAM;
- Python and conda environment details;
- whether any other substantial workload was running.

## Expected outcomes

- For every entry except CHARGE-SHARE, `expected_result` is non-null.
  A successful attempt must have `oracle_match=True`.
- CHARGE-SHARE's `expected_result` is null, so its `oracle_match` is
  always null. Its verdicts are recorded, not checked.
- B1 is E-NASH on `G F target`. The expected results come from the
  benchmark's analytic oracle:
  - d=2, delta=-1: NO (target payoff 1/5 is below the punishment value
    2/5);
  - d=2, delta=0: YES (2/5 equals 2/5);
  - d=2, delta=+1: YES (3/5 is above 2/5);
  - d=3, delta=0: YES (3/7 equals 3/7).
- `process_status=timeout` is an expected, reportable outcome. This
  applies particularly to A2 (CYCLE-ANTI n=7, 8), B1 d=3 and B2 b=3, 4.
  A timeout is not an anomaly.
- The following are anomalies:
  - `process_status=error`, which includes `exit_code` 4 (a
    `CheckerSubprocessError`) and 2;
  - `oracle_match=False`;
  - non-empty `stderr_tail`;
  - `session_*.json` with a `git_commit_full` other than the frozen
    commit, or `git_dirty=true`.

## Operator rules

- Run the smoke first. Inspect and report any mismatch or error before
  starting a main batch.
- Once the smoke passes, run the six main batches separately, as listed
  above.
- Preserve every output directory unchanged.
- Do not use `--overwrite` or `--seed`.
- Do not change the timeout, repetition, warmup, ordering or
  quiet-output settings.
- Do not modify solver code, benchmark generators, fixtures, expected
  results or manifests.
- Do not discard errors, timeouts, oracle mismatches, logs or partial
  results.
- Do not rerun an anomalous case individually, and do not attempt an ad
  hoc fix.
- If an anomaly occurs:
  1. Stop that runner (use Ctrl-C if necessary).
  2. Preserve its output directory exactly as it is.
  3. Report the anomaly before starting any further manifest.

## Package notes

- **No flow-LP vs cycle-enumeration ablation.** The repository still
  contains `EnhancedLTLimProcessor._check_fair_computations_cycle_enum`
  in `ltl_lim_avg_checker/core/ltllim_parser.py`, but it cannot serve
  as a comparison backend:
  - Nothing can select it: no public path calls it, and no CLI flag or
    environment variable reaches it.
  - It does not answer the same question as the current flow-LP
    ComponentCheck. It uses float64 SciPy LPs, does not require the
    blended cycles to have connected support, and does not enforce the
    accepting-state witness requirement that flow-LP now does.

  A runtime comparison against it would therefore not be a controlled
  ablation, so the suite does not include one.
- **B1 uses E-NASH rather than NON-EMPTINESS.** NON-EMPTINESS checks the
  formula `true`, so the target's relation to the punishment value
  cannot change its verdict.
- **B1 has no d=1 point.** PUNISH-THRESHOLD requires d >= 2.
- **The C1/C2 shared point runs once.** m=8, (a,g)=(1,1) appears once
  per temporal mode in `final_temporal_v1.json`, tagged with both
  series.

## Amendment: C2 service 8/8/8 E-Nash LTL rerun

- **Original attempts.** At commit `f0caebc`, all five measured
  repetitions of `robot_corridor_8_service_8_8_e_nash_ltl` crashed
  because the formula-derived HOA filename exceeded the filesystem
  `NAME_MAX`.
- **Fix.** Commit `fe4491d` (with the regenerated parser table in
  `d265490`) falls back to a short sha256-derived name when the encoded
  filename is too long. It also makes internal errors exit with code 3
  rather than being reported as a verdict.
- **Rerun.** The case was rerun at `d265490e59d5158c72e344bf87722f5879fdf5ea`
  using `final_temporal_ltl_service_8_8_rerun_v1.json` (sha256
  `fce1356291d634a1ad36e6a636d6866b85d480d68e1eb67f2fa1dce4a256f403`),
  with timeout 300 s, 5 measured repetitions, 0 warmup and
  `--require-clean`. The working tree was clean (`git_dirty=false`).
  Output directory: `final_temporal_ltl_service_8_8_rerun_001`.
- **Outcome.** One success and four timeouts:
  - Repetition 0: YES in about 256 s (outer wall time 256.12 s),
    exit code 0, oracle match.
  - Repetitions 1-4: timed out at 300 s (exit code -9, no verdict,
    `oracle_match` null).
  - All stderr logs are empty.
- **Analysis.** These five attempts supersede the original five crashes
  in the final analysis. The case sits near the 300 s timeout boundary,
  so it should be reported as 1/5 completed and 4/5 timed out, not as a
  fixed running time.
