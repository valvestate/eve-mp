#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""EVE-MP command-line interface: mean-payoff (quantitative) rational
verification only -- E-Nash, A-Nash, and Non-Emptiness for `.rml` games
that declare a `payoffs` block.

Separate from EVE's own main.py (LTL-goal rational verification over
parity games): main.py's shared e/a/n dispatch always builds an LTL
property automaton (DPW_prop via Spot, spot_backend.py) for prob in
("e", "a"), even though solve_e_nash_mp/solve_a_nash_mp/solve_mp_nonemptiness
never use any of that -- a `payoffs` file with prob in ("e", "a", "n")
is rejected earlier (exit 2) instead, before that point is ever reached.
This script skips straight to the mean-payoff pipeline, and requires
the input file to actually declare a `payoffs` block rather than
silently accepting an LTL-goal file and doing nothing useful with it.
main.py itself still works for mean-payoff games too (its own
`if mp_flag` dispatch now covers e/a/n, see its "Previously missing"
comment) -- this script is a cleaner, dedicated alternative, not a
replacement.

Usage:
    python eve_mp.py e experiments/matching_pennies_payoff.rml   # E-Nash
    python eve_mp.py a experiments/matching_pennies_payoff.rml   # A-Nash
    python eve_mp.py n experiments/matching_pennies_payoff.rml   # Non-Emptiness
    python eve_mp.py e experiments/matching_pennies_payoff.rml -q  # suppress solver chatter
"""
import argparse
import contextlib
import io
import json
import os
import sys
import time
import traceback

import parsrml as game_spec
import ply.yacc as yacc

import mp_profiling
from arena2kripke import Arena2Kripke
from mean_payoff import (
    CheckerSubprocessError,
    solve_a_nash_mp, solve_a_nash_mp_gr1,
    solve_e_nash_mp, solve_e_nash_mp_gr1,
    solve_mp_nonemptiness,
)
from srml2lts import Arena2LTS
from srmlutil import updateLabM

# Must match ltl_lim_avg_checker/core/flow_lp.py (not imported from there:
# that module lives in the checker subprocess's import tree, not this one).
FEASIBILITY_MODES = ("hybrid", "smt-only")
FEASIBILITY_MODE_ENV = "EVE_MP_FEASIBILITY_MODE"

# label, generic-LTL-backend solver, direct-GR(1)-backend solver (None where
# no _gr1 variant exists -- Non-Emptiness has none, see mean_payoff.py).
PROBLEMS = {
    "e": ("E-Nash", solve_e_nash_mp, solve_e_nash_mp_gr1),
    "a": ("A-Nash", solve_a_nash_mp, solve_a_nash_mp_gr1),
    "n": ("Non-Emptiness", solve_mp_nonemptiness, None),
}


def _reset_parsrml():
    game_spec.modules.clear()
    game_spec.environment.clear()
    game_spec.payoffs.clear()
    game_spec.propFormula.clear()
    game_spec.PFAlphabets.clear()
    game_spec.alphabets.clear()


def load_game(file_path: str):
    """Parse file_path and build its arena -- Arena2LTS if the file has
    an `environment` module (concurrent game structure), Arena2Kripke
    otherwise, exactly matching main.py's own cgsFlag dispatch. Raises
    ValueError if the file has no `payoffs` block: this script is
    mean-payoff only, and running it on an LTL-goal file would silently
    produce a meaningless result (solve_e_nash_mp etc. read game_spec.payoffs
    directly, and an empty payoffs list is not the same question as "no
    payoffs block was intended here")."""
    _reset_parsrml()
    with open(file_path) as f:
        yacc.parse(f.read())

    if not game_spec.payoffs:
        raise ValueError(
            f"{file_path!r} has no `payoffs` block -- eve_mp.py only solves mean-payoff "
            f"games. For LTL-goal games, use main.py instead."
        )

    lts = Arena2LTS(game_spec.modules) if game_spec.environment else Arena2Kripke(game_spec.modules)
    updateLabM(lts)
    return lts


def run(problem: str, file_path: str, quiet: bool = False, profile_out: str = None,
        benchmark_family: str = None, benchmark_parameters: dict = None,
        temporal_mode: str = "ltl", feasibility_mode: str = None, witness_out: str = None) -> bool:
    """Load file_path and solve `problem` ('e'/'a'/'n'). Returns the
    boolean verdict. With quiet=True, the solver's own (currently quite
    verbose -- see mean_payoff.py) progress output is captured and
    discarded rather than printed, so only the arena size and final
    verdict/timing appear.

    `profile_out`, if given a file path, additionally collects the
    mp_profiling instrumentation (see that module's docstring: model
    construction / punishment-value / z-security / checker-total phase
    timings, structural counts, temporal metadata) for this single
    invocation and writes it there as one JSON record. Default None: no
    profile dict is even constructed, and solver(lts) is called exactly
    as before this parameter existed.

    `benchmark_family`/`benchmark_parameters`, if given, are passed
    straight through into that record's own identically-named fields
    (see mp_profiling.build_record) -- this function never infers them
    from file_path itself; a caller (e.g. sweep/runner.py, driven by its
    manifest) supplies them. Ignored entirely when profile_out is None.

    `temporal_mode`: 'ltl' (default -- identical solver selection to
    before this parameter existed) or 'gr1' (dispatches problem's direct
    GR(1)-backend solver instead, e.g. mean_payoff.solve_e_nash_mp_gr1 --
    raises ValueError if problem has no such variant, i.e. 'n').

    `feasibility_mode`: None (default -- environment untouched, so the
    checker uses its own default, 'hybrid') or 'hybrid'/'smt-only' (review
    ablation, see ltl_lim_avg_checker/core/flow_lp.py FEASIBILITY_MODES):
    exported as EVE_MP_FEASIBILITY_MODE for the checker subprocess.

    `witness_out`: None (default -- solver called exactly as before) or a
    path: the solver is additionally given a `witness` dict to fill (review
    item 11, see witness_export.py), written there as JSON, and a short
    summary is printed."""
    label, ltl_solver, gr1_solver = PROBLEMS[problem]
    if temporal_mode == "ltl":
        solver = ltl_solver
    elif temporal_mode == "gr1":
        if gr1_solver is None:
            raise ValueError(
                f"problem {problem!r} ({label}) has no GR(1)-backend solver -- "
                f"--temporal-mode gr1 only applies to 'e'/'a' (Non-Emptiness has no "
                f"_gr1 variant; see mean_payoff.py)."
            )
        solver = gr1_solver
    else:
        raise ValueError(f"temporal_mode must be 'ltl' or 'gr1', got {temporal_mode!r}")

    if feasibility_mode is not None:
        if feasibility_mode not in FEASIBILITY_MODES:
            raise ValueError(f"feasibility_mode must be one of {FEASIBILITY_MODES}, got {feasibility_mode!r}")
        os.environ[FEASIBILITY_MODE_ENV] = feasibility_mode

    model_start = time.perf_counter()
    lts = load_game(file_path)
    model_elapsed = time.perf_counter() - model_start

    if not quiet:
        print(f"Solving {label} for {file_path}")
    print(f"Arena states: {lts.vcount()}  edges: {lts.ecount()}")

    profile = mp_profiling.new_profile() if profile_out else None
    if profile is not None:
        profile['phases']['model_construction'] = model_elapsed
        profile['feasibility'] = mp_profiling.new_feasibility_block(
            os.environ.get(FEASIBILITY_MODE_ENV, "hybrid"))

    solver_kwargs = {}
    if profile_out:
        solver_kwargs['profile'] = profile
    witness = None
    if witness_out:
        witness = {}
        solver_kwargs['witness'] = witness

    start = time.perf_counter()
    status, error, result = "success", None, None
    try:
        if quiet:
            with contextlib.redirect_stdout(io.StringIO()):
                result = solver(lts, **solver_kwargs)
        else:
            result = solver(lts, **solver_kwargs)
    except Exception as e:
        status, error = "error", str(e)
        raise
    finally:
        elapsed = time.perf_counter() - start
        if witness_out and status == "success":
            witness_record = {'instance': file_path, 'problem': label, 'temporal_mode': temporal_mode,
                              'feasibility_mode': os.environ.get(FEASIBILITY_MODE_ENV, "hybrid"),
                              **witness}
            with open(witness_out, 'w') as f:
                json.dump(witness_record, f, indent=1, default=str)
            if profile is not None:
                vl = witness.get('validate_lasso') or {}
                profile['witness_summary'] = {
                    'path': witness_out,
                    'has_witness': 'steps' in witness,
                    'error': witness.get('error'),
                    'validate_lasso_valid': vl.get('valid') if vl else None,
                }
        if profile_out:
            provenance = mp_profiling.git_provenance()
            record = mp_profiling.build_record(
                instance=file_path,
                query_type=problem,
                result=result,
                total_wall_time_s=model_elapsed + elapsed,
                status=status,
                error=error,
                structural=mp_profiling.structural_counts(lts, game_spec),
                profile=profile,
                git_commit_full=provenance["git_commit_full"],
                git_dirty=provenance["git_dirty"],
                benchmark_family=benchmark_family,
                benchmark_parameters=benchmark_parameters,
            )
            with open(profile_out, 'w') as f:
                json.dump(record, f, indent=2)

    print(f"\n{label}: {'YES' if result else 'NO'}  ({elapsed:.4f}s)")
    if witness_out:
        import witness_export
        for line in witness_export.summary_lines(witness):
            print(line)
        print(f"Witness written to {witness_out}")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="eve_mp.py",
        description="EVE-MP: mean-payoff rational verification (E-Nash / A-Nash / Non-Emptiness).",
        epilog="Example: python eve_mp.py e experiments/matching_pennies_payoff.rml",
    )
    parser.add_argument("problem", choices=sorted(PROBLEMS), help="e = E-Nash, a = A-Nash, n = Non-Emptiness")
    parser.add_argument("file", help="path to a .rml file with a `payoffs` block")
    parser.add_argument("-q", "--quiet", action="store_true", help="suppress the solver's own progress output")
    parser.add_argument(
        "--profile-out", metavar="PATH",
        help="write one lightweight profiling JSON record (phase timings, structural counts, "
             "temporal metadata -- see mp_profiling.py) for this invocation to PATH. "
             "Omit for no change in behavior.",
    )
    parser.add_argument(
        "--benchmark-family", metavar="NAME", default=None,
        help="Optional provenance label (e.g. 'CYCLE-ANTI') written into --profile-out's own "
             "benchmark_family field. Never inferred from `file` -- ignored if --profile-out is omitted.",
    )
    parser.add_argument(
        "--benchmark-parameters", metavar="JSON", default=None,
        help="Optional JSON object (e.g. '{\"n\": 2}') written into --profile-out's own "
             "benchmark_parameters field. Ignored if --profile-out is omitted.",
    )
    parser.add_argument(
        "--temporal-mode", default="ltl", choices=["ltl", "gr1"], metavar="{ltl,gr1}",
        help="'ltl' (default, generic LTL->NBW checker backend, unchanged) or 'gr1' (direct "
             "SCC + flow-LP checker backend -- 'e'/'a' only, mean_payoff.solve_e_nash_mp_gr1/"
             "solve_a_nash_mp_gr1; Non-Emptiness has no GR(1) variant). Mirrors "
             "ltl_lim_avg_checker/main.py's own --temporal-mode flag.",
    )
    parser.add_argument(
        "--feasibility-mode", default="hybrid", choices=list(FEASIBILITY_MODES),
        help="closed-walk feasibility check: 'hybrid' (default, unchanged: SciPy/HiGHS LP proposes "
             "a support, Z3 certifies it, full Z3 connected-support search only as fallback) or "
             "'smt-only' (review ablation: skip SciPy, run the full Z3 search directly). Passed to "
             "the checker subprocess via EVE_MP_FEASIBILITY_MODE.",
    )
    parser.add_argument(
        "--witness-out", metavar="PATH", default=None,
        help="review item 11: write a JSON witness (E-Nash/Non-Emptiness YES: an equilibrium "
             "outcome; A-Nash NO: a counterexample) as an arena-state lasso with labels, action "
             "profiles, exact payoffs, z and the validate_lasso result, and print a short summary. "
             "Off by default.",
    )
    args = parser.parse_args(argv)

    benchmark_parameters = None
    if args.benchmark_parameters is not None:
        try:
            benchmark_parameters = json.loads(args.benchmark_parameters)
        except ValueError as e:
            print(f"ERROR: --benchmark-parameters is not valid JSON: {e}", file=sys.stderr)
            sys.exit(2)

    try:
        result = run(args.problem, args.file, args.quiet, args.profile_out,
                     args.benchmark_family, benchmark_parameters, args.temporal_mode,
                     feasibility_mode=args.feasibility_mode, witness_out=args.witness_out)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(2)
    except (OSError, IOError) as e:
        print(f"ERROR: could not read {args.file!r}: {e}", file=sys.stderr)
        sys.exit(2)
    except CheckerSubprocessError as e:
        print(f"ERROR: checker subprocess failed: {e}", file=sys.stderr)
        sys.exit(4)
    except Exception:
        # Any other internal error: distinct from the verdict codes 0/1
        # (Python's default uncaught-exception status is 1 == "NO"), and no
        # E-NASH verdict line is printed. Same code as main.py's internal error.
        traceback.print_exc()
        sys.exit(3)

    sys.exit(0 if result else 1)


if __name__ == "__main__":
    main()
