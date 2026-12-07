import argparse
import sys
import json
import os
import traceback
from fractions import Fraction
from typing import Set, Tuple

from core.QuantitativeKripkeStructure import QuantitativeKripkeStructure

try:
    from core.gr1_checker import (
        GR1SpecificationError, TemporalMode, check_gr1_specification, check_gr1_violation_specification,
    )
    from core.ltllim_parser import (
        CheckerOperationalError, EnhancedLTLimProcessor, UnsupportedQuantitativeSpecificationError,
    )
except Exception:
    # A broken/missing transitive dependency here (e.g. z3-solver, which
    # core/exact_feasibility.py hard-imports at module scope) would
    # otherwise crash at import time -- before any of this file's own
    # try/except exit-code discipline exists -- and Python's default
    # "uncaught exception" exit code (1) is indistinguishable from a real
    # UNSATISFIABLE verdict. Deferred here so main() can report it loudly
    # via its own dedicated exit code instead.
    _CORE_IMPORT_TRACEBACK = traceback.format_exc()
    GR1SpecificationError = TemporalMode = check_gr1_specification = check_gr1_violation_specification = None
    EnhancedLTLimProcessor = UnsupportedQuantitativeSpecificationError = CheckerOperationalError = None
else:
    _CORE_IMPORT_TRACEBACK = None

wslScriptPath = '/home/artifact-user/ltl_to_nbw.py'


def _parse_qks_numeric_value(vv):
    '`vv` is either:\n      - a plain JSON number, already produced by json.load\'s own\n        parse_float=Fraction hook (see load_qks_from_file) directly from\n        the literal\'s own source text -- e.g. "0.1" -> Fraction(1, 10)\n        exactly, never via Fraction(float(text)) -- so int/Fraction here\n        are already exact and pass through unchanged;\n      - a JSON string, accepted so a value can be written as an exact\n        rational JSON\'s own number grammar cannot express, e.g. "1/3" or\n        "2/7" (JSON numbers have no division syntax) -- parsed via\n        Fraction(str), which handles both decimal ("0.1") and p/q\n        ("-2/7") text exactly, the same parser core/ltllim_parser.py\'s\n        t_REAL/t_RATIONAL tokens already use for formula thresholds.\n\n    Booleans are rejected (bool is a numeric_values type error, not a\n    silently-coerced 0/1) matching exact_feasibility.to_exact_fraction\'s\n    own convention.'



















    if isinstance(vv, bool):
        raise ValueError(f"invalid numeric_values entry: bool {vv!r} is not a numeric weight")
    if isinstance(vv, (int, Fraction)):
        return vv
    if isinstance(vv, str):
        return Fraction(vv)
    raise ValueError(f"invalid numeric_values entry: {vv!r} (expected a number, or a string "
                      f"like \"1/3\" for a rational JSON cannot express directly)")


def load_qks_from_file(filename: str) -> QuantitativeKripkeStructure:
    try:
        if not os.path.exists(filename):
            print(f"File not found: {filename}", file=sys.stderr)
            sys.exit(3)  # not 1: exit 1 means UNSATISFIABLE

        with open(filename, 'r') as f:
            # parse_float=Fraction: a JSON float literal's OWN SOURCE TEXT
            # (e.g. "0.1") is handed to Fraction directly -- Fraction(1, 10)
            # exactly -- instead of first narrowing through Python's binary
            # float64 (which would already have lost exactness before this
            # value ever reached load_qks_from_file; 0.1 as float64 is not
            # exactly 1/10). Integers are unaffected (parse_int stays the
            # default int, already exact). See _parse_qks_numeric_value for
            # how a value coming out of this call becomes a numeric_values
            # entry.
            data = json.load(f, parse_float=Fraction)

        edges: Set[Tuple[str, str]] = set()
        for edge in data['edges']:
            if len(edge) == 2:
                edges.add((str(edge[0]), str(edge[1])))
            else:
                raise ValueError(f"Invalid edge format: {edge}")

        return QuantitativeKripkeStructure(
            states=set(str(s) for s in data['states']),
            init_state=str(data['init_state']),
            edges=edges,
            boolean_vars=set(str(v) for v in data['boolean_vars']),
            logical_formulas={str(k): set(str(v) for v in vs) for k, vs in data['logical_formulas'].items()},
            numeric_values={str(k): {str(vk): _parse_qks_numeric_value(vv) for vk, vv in v.items()} for k, v in
                            data['numeric_values'].items()}
        )
    except Exception as e:
        print(f"Error loading QKS from {filename}: {e}", file=sys.stderr)
        sys.exit(3)  # not 1: exit 1 means UNSATISFIABLE


def create_example_qks() -> QuantitativeKripkeStructure:
    """Create the default example QKS"""
    return QuantitativeKripkeStructure(
        states={'s0', 's1', 's2', 's3'},
        init_state='s0',
        edges={
            ('s0', 's1'), ('s0', 's2'),
            ('s1', 's0'), ('s1', 's2'), ('s1', 's3'),
            ('s2', 's1'), ('s2', 's3'),
            ('s3', 's0'), ('s3', 's2')
        },
        boolean_vars={'p', 'q', 'r'},
        logical_formulas={
            's0': {'p'},
            's1': {'q'},
            's2': {'p', 'r'},
            's3': {'q', 'r'}
        },
        numeric_values={
            's0': {'x': 1.0, 'y': 2.0, 'z': 0.5},
            's1': {'x': 3.0, 'y': 1.0, 'z': 1.5},
            's2': {'x': 2.0, 'y': 3.0, 'z': 0.8},
            's3': {'x': 4.0, 'y': 0.5, 'z': 2.0}
        }
    )


def _write_witness(witness_out, verdict_line, build):
    """Review item 11: write `build()`'s witness payload (plus the verdict
    line) to witness_out. Opt-in only; an export failure is recorded in
    the file and never changes the checker's verdict or exit code."""
    if not witness_out:
        return
    try:
        payload = build()
    except Exception as e:  # export is diagnostic; the verdict stands
        payload = {'error': f'witness export failed: {type(e).__name__}: {e}',
                   'traceback': traceback.format_exc()}
    payload['checker_result'] = verdict_line
    with open(witness_out, 'w') as f:
        json.dump(payload, f, indent=1, default=str)


def verify_single(processor, formula: str, quiet: bool = False, metrics_out: str = None,
                  witness_out: str = None):
    "Verify a single formula.\n\n    `metrics_out`, if given a file path, collects\n    complete_pipeline_with_product's own `metrics` dict (parse/\n    spot_translation/product/scc/flow_lp timings, nbw/product\n    states/edges, lp_calls -- see that function's docstring) and writes\n    it there as JSON on every exit path (including the exception one, as\n    {} ) -- default None leaves behavior identical to before this\n    parameter existed."















    if not quiet:
        print(f"Verifying: {formula}")
        print("=" * 60)

    metrics = {} if metrics_out else None
    try:
        results = processor.complete_pipeline_with_product(formula, metrics=metrics)

        if not results:
            print("Error: checker produced no disjunct results (no verdict)", file=sys.stderr)
            return 4

        # Analyze results
        satisfiable = False
        for i, (chi, xi, product, result) in enumerate(results):
            if not quiet:
                print(f"\nDisjunct {i + 1}:")
                print(f"  Limit-average: {chi}")
                print(f"  LTL: {xi}")
                print(f"  Fair MSCCs: {result['fair_msccs_exist']}")
                print(f"  Satisfiable: {result.get('limit_avg_satisfiable', 'N/A')}")

            if result.get('limit_avg_satisfiable', False):
                satisfiable = True

        # Final result
        if satisfiable:
            if witness_out:
                from core.witness_lasso import ltl_payload
                _write_witness(witness_out, "SATISFIABLE", lambda: ltl_payload(results, formula))
            print(f"\n-RESULT: SATISFIABLE")
            return 0  # Success exit code
        else:
            print(f"\n-RESULT: UNSATISFIABLE")
            return 1  # Error exit code

    except UnsupportedQuantitativeSpecificationError as e:
                                                                         
        print(f"Error: unsupported quantitative specification: {e}")
        print("EVE-MP's exact checker only supports conjunctions of non-strict "
              "LimInfAvg(var) >= c; see --help for the supported syntax.")
        return 2
    except CheckerOperationalError as e:
        # Exit 4: translation or product construction failed, so there is
        # no verdict. Only 0 (SAT) and 1 (UNSAT) are verdicts.
        print(f"Error: operational failure, no verdict: {e}", file=sys.stderr)
        traceback.print_exc()
        return 4
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        traceback.print_exc()
        return 3
    finally:
        if metrics_out:
            with open(metrics_out, 'w') as f:
                json.dump(metrics or {}, f)


def _write_metrics_out(metrics_out, instrumentation, temporal_mode=None, temporal_backend=None):
    if not metrics_out:
        return
    payload = dict(instrumentation or {})
    if temporal_mode is not None:
        payload['temporal_mode'] = temporal_mode
    if temporal_backend is not None:
        payload['temporal_backend'] = temporal_backend
    with open(metrics_out, 'w') as f:
        json.dump(payload, f)


def verify_gr1(qks: QuantitativeKripkeStructure, formula: str, mp_constraint: str = None, quiet: bool = False,
                metrics_out: str = None, witness_out: str = None) -> int:
    """GR(1)-mode verification: direct SCC + flow-LP checking
    (core.gr1_checker), never LTL->NBW translation. Exit codes: 0 = SAT,
    1 = UNSAT, 2 = invalid GR(1) specification, 3 = internal error
    (traceback preserved/printed, never disguised as an "invalid GR(1)"
    result) -- distinct from verify_single's 0/1-only convention, since
    that one predates this distinction and is left unchanged.

    `metrics_out`, if given a file path, requests check_gr1_specification's
    own `collect_metrics=True` instrumentation dict (see its docstring)
    and writes it there as JSON on every exit path -- default None
    leaves behavior (including collect_metrics staying False) identical
    to before this parameter existed."""
    if not quiet:
        print(f"Verifying (GR(1) mode): {formula}")
        if mp_constraint:
            print(f"  mean-payoff constraint: {mp_constraint}")
        print("=" * 60)

    try:
        result = check_gr1_specification(qks, formula, mp_constraint, collect_metrics=bool(metrics_out))
    except GR1SpecificationError as e:
        print(f"Error: invalid GR(1) specification:\n{e}")
        _write_metrics_out(metrics_out, {})
        return 2

    _write_metrics_out(metrics_out, result.get('instrumentation'), result['temporal_mode'], result['temporal_backend'])

    if not quiet:
        print(f"  temporal_mode={result['temporal_mode']} temporal_backend={result['temporal_backend']}")
        print(f"  assumptions={len(result['spec'].assumptions)} guarantees={len(result['spec'].guarantees)}")
        if result['satisfiable']:
            print(f"  branch={result['branch']} witness_scc_size={len(result['witness_scc'])}")

    if result['satisfiable']:
        if witness_out:
            from core.witness_lasso import gr1_payload
            from core.ltllim_parser import LTLimProcessor
            render = LTLimProcessor().tree_to_string
            _write_witness(witness_out, "SATISFIABLE",
                           lambda: gr1_payload(result, qks, formula, render, 'satisfy'))
        print("\n-RESULT: SATISFIABLE")
        return 0
    else:
        print("\n-RESULT: UNSATISFIABLE")
        return 1


def verify_gr1_violation(qks: QuantitativeKripkeStructure, formula: str, mp_constraint: str = None,
                          quiet: bool = False, metrics_out: str = None, witness_out: str = None) -> int:
    """GR(1)-mode counterexample check: is `formula` VIOLATED by some
    computation of qks (core.gr1_checker.check_gr1_violation_specification)?
    Needed for callers deciding VALIDITY (e.g. A-Nash) via the direct
    GR(1) backend -- see that function's docstring. Exit codes mirror
    verify_gr1's: 0 = a violation exists, 1 = no violation (formula is
    valid over qks), 2 = invalid GR(1) specification, 3 = internal
    error.

    `metrics_out`: same contract as verify_gr1's own parameter, over
    check_gr1_violation_specification's instrumentation instead."""
    if not quiet:
        print(f"Verifying (GR(1) violation mode): {formula}")
        if mp_constraint:
            print(f"  mean-payoff constraint: {mp_constraint}")
        print("=" * 60)

    try:
        result = check_gr1_violation_specification(qks, formula, mp_constraint, collect_metrics=bool(metrics_out))
    except GR1SpecificationError as e:
        print(f"Error: invalid GR(1) specification:\n{e}")
        _write_metrics_out(metrics_out, {})
        return 2

    _write_metrics_out(metrics_out, result.get('instrumentation'), result['temporal_mode'], result['temporal_backend'])

    if not quiet:
        print(f"  temporal_mode={result['temporal_mode']} temporal_backend={result['temporal_backend']}")
        print(f"  assumptions={len(result['spec'].assumptions)} guarantees={len(result['spec'].guarantees)}")
        if result['violated']:
            print(f"  branch={result['branch']} witness_scc_size={len(result['witness_scc'])}")

    if result['violated']:
        if witness_out:
            from core.witness_lasso import gr1_payload
            from core.ltllim_parser import LTLimProcessor
            render = LTLimProcessor().tree_to_string
            _write_witness(witness_out, "VIOLATED",
                           lambda: gr1_payload(result, qks, formula, render, 'violate'))
        print("\n-RESULT: VIOLATED")
        return 0
    else:
        print("\n-RESULT: NOT VIOLATED")
        return 1


def verify_batch(processor, filename: str, quiet: bool = False):
    """Verify multiple formulas from a file"""
    try:
        if not os.path.exists(filename):
            print(f"File not found: {filename}")
            return 1

        with open(filename, 'r') as f:
            formulas = [line.strip() for line in f if line.strip() and not line.startswith('#')]
    except Exception as e:
        print(f"Error reading {filename}: {e}")
        return 1

    if not quiet:
        print(f"Batch verifying {len(formulas)} formulas")
        print("=" * 60)

    results = {}
    unsupported = []
    for formula in formulas:
        if not quiet:
            print(f"\nVerifying: {formula}")

        try:
            batch_results = processor.complete_pipeline_with_product(formula)
            satisfiable = any(
                result.get('limit_avg_satisfiable', False)
                for _, _, _, result in batch_results
            )
            results[formula] = satisfiable

            status = "-SAT" if satisfiable else "-UNSAT"
            print(f"  Result: {status}")

        except UnsupportedQuantitativeSpecificationError as e:
                                                                     
            # UNSAT) verdict -- `results` only ever holds real verdicts;
            # unsupported formulas are tracked and reported separately.
            print(f"  Result: -UNSUPPORTED ({e})")
            unsupported.append(formula)

        except Exception as e:
            print(f"Error: {e}")
            results[formula] = False

    # Summary
    sat_count = sum(1 for r in results.values() if r)
    print(f"\nSummary: {sat_count}/{len(formulas)} satisfiable")
    if unsupported:
        print(f"Summary: {len(unsupported)}/{len(formulas)} outside the exact supported "
              f"quantitative fragment (unsupported, not UNSAT): {unsupported}")

    # Return code based on whether any formula is satisfiable
    return 0 if sat_count > 0 else 1


def main():
    """Command-line entry point for LTLim Model Checker"""
    parser = argparse.ArgumentParser(
        description='LTLim Model Checker - Verify LTLim formulas on Quantitative Kripke Structures',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
            Note: the exact checker only supports quantitative assertions that are
            conjunctions of non-strict LimInfAvg(var) >= c (e.g. "LimInfAvg(x) >= 2").
            LimSupAvg, strict inequalities (>, <), <=, and disjunctions are not
            supported and raise an explicit error rather than an approximate result.

            Examples:
                python main.py "LimInfAvg(x) >= 2"                     # Verify with example system
                python main.py --qks-file system.json "G(p → F q)"     # Verify with custom QKS
                python main.py --batch formulas.txt                    # Batch verify formulas
                python main.py --quiet "F p"                           # Quiet mode
            '''
        )

    parser.add_argument('formula', nargs='?', help='LTLim formula to verify')
    parser.add_argument('--qks-file', help='JSON file containing Quantitative Kripke Structure')
    parser.add_argument('--batch', help='File containing multiple formulas (one per line)')
    parser.add_argument('--quiet', action='store_true', help='Suppress verbose output')
    parser.add_argument(
        '--temporal-mode', default='ltl', metavar='{ltl,gr1}',
        help="'ltl' (default, existing LTL->NBW checker) or 'gr1' (direct SCC + flow-LP "
             "checker for the (/\\ G F A_i) -> (/\\ G F G_j) recurrence fragment only; "
             "see core/gr1_checker.py). Explicit selection, never auto-detected.",
    )
    parser.add_argument(
        '--mp-constraint', default=None,
        help="GR(1) mode only: an optional separate 'LimInfAvg(var)>=c ∧ ...' mean-payoff "
             "constraint, combined with --temporal-mode gr1's formula via the SCC's own "
             "steady-state circulation (reuses flow_lp.py unmodified). Ignored in ltl mode "
             "(that mode's LimInfAvg constraints are written directly inside the formula).",
    )
    parser.add_argument(
        '--gr1-check', default='satisfy', metavar='{satisfy,violate}',
        help="GR(1) mode only: 'satisfy' (default) checks whether the formula IS satisfiable "
             "by some computation (verify_gr1/check_gr1); 'violate' checks whether it is "
             "VIOLATED by some computation instead (verify_gr1_violation/check_gr1_violation) "
             "-- needed to decide validity questions (e.g. A-Nash) via the direct GR(1) "
             "backend, since its negation generally falls outside the supported grammar as "
             "text. Ignored in ltl mode.",
    )
    parser.add_argument(
        '--metrics-out',
        help="Optional file path: write the checker's own lightweight phase-timing/counter "
             "instrumentation (parse/product/scc/flow-LP time, nbw/product states, lp_calls; "
             "GR(1) mode: see gr1_checker.py's collect_metrics, LTL mode: see "
             "EnhancedLTLimProcessor.complete_pipeline_with_product's metrics) there as a "
             "single JSON object. Purely additive -- omitting this leaves collect_metrics "
             "False / metrics None, identical behavior to before this flag existed.",
    )

    parser.add_argument(
        '--witness-out',
        help="Optional file path (review item 11): on a SATISFIABLE/VIOLATED verdict, write the "
             "lasso witness (prefix + period, temporal justification, validate_lasso result) "
             "there as JSON. Off by default; never changes the verdict.",
    )

    # If no arguments provided, show help
    if len(sys.argv) == 1:
        parser.print_help()
        return

    args = parser.parse_args()

    if _CORE_IMPORT_TRACEBACK is not None:
        print("Fatal error: failed to import the checker core -- a required dependency "
              "(e.g. z3-solver; see eve-py/environment.yml) is likely missing or broken:",
              file=sys.stderr)
        print(_CORE_IMPORT_TRACEBACK, file=sys.stderr)
        sys.exit(5)

    try:
        temporal_mode = TemporalMode.from_string(args.temporal_mode)
    except ValueError as e:
        print(f"Error: {e}")
        sys.exit(2)

    try:
        # Load QKS
        if args.qks_file:
            qks = load_qks_from_file(args.qks_file)
            if not args.quiet:
                print(f"Loaded QKS from {args.qks_file}")
        else:
            qks = create_example_qks()
            if not args.quiet:
                print("Using default example system")

        if temporal_mode is TemporalMode.GR1:
            # Direct SCC + flow-LP path -- never touches EnhancedLTLimProcessor
            # or anything NBW-related (see gr1_checker.py's module docstring).
            # GR1SpecificationError is handled inside verify_gr1 (exit 2); any
            # OTHER exception here is a genuine implementation bug, not an
            # "invalid GR(1) specification" -- caught separately below with
            # its traceback preserved, not folded into the generic
            # "Fatal error" handler (which predates this mode and is left
            # for the ltl-mode path exactly as it already behaved).
            try:
                if not args.formula:
                    parser.print_help()
                    sys.exit(0)
                if args.gr1_check == 'violate':
                    exit_code = verify_gr1_violation(qks, args.formula, args.mp_constraint, args.quiet,
                                                      metrics_out=args.metrics_out,
                                                      witness_out=args.witness_out)
                elif args.gr1_check == 'satisfy':
                    exit_code = verify_gr1(qks, args.formula, args.mp_constraint, args.quiet,
                                            metrics_out=args.metrics_out,
                                            witness_out=args.witness_out)
                else:
                    print(f"Error: --gr1-check must be 'satisfy' or 'violate', got {args.gr1_check!r}")
                    sys.exit(2)
            except GR1SpecificationError:
                raise  # already unreachable (verify_gr1 catches it), kept for clarity
            except Exception:
                print("Internal error while checking GR(1) specification (not a validation "
                      "error -- see traceback):", file=sys.stderr)
                traceback.print_exc()
                sys.exit(3)
            sys.exit(exit_code)

        # Existing LTL mode -- entirely unchanged.
        processor = EnhancedLTLimProcessor(wslScriptPath, qks)

        if args.batch:
            exit_code = verify_batch(processor, args.batch, args.quiet)
        elif args.formula:
            exit_code = verify_single(processor, args.formula, args.quiet, metrics_out=args.metrics_out,
                                      witness_out=args.witness_out)
        else:
            parser.print_help()
            exit_code = 0

        sys.exit(exit_code)

    except KeyboardInterrupt:
        print("\n\nOperation cancelled by user")
        sys.exit(1)
    except Exception as e:
        print(f"Fatal error: {e}", file=sys.stderr)
        traceback.print_exc()
        sys.exit(3)


if __name__ == "__main__":
    main()