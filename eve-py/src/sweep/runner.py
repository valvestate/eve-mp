# -*- coding: utf-8 -*-
'Generic, manifest-driven runner for reproducible EVE-MP performance\nexperiments. Consumes a JSON manifest of PLANNED experiment entries\n(built separately -- see build_smoke_manifest.py -- by code that knows\nabout specific benchmark families and their analytic oracles), invokes\neve_mp.py (the existing EVE-MP CLI) with --profile-out (profiling\nschema v1, see mp_profiling.py) as a fresh subprocess per attempt,\nenforces an outer wall-clock timeout that kills the ENTIRE process tree\n(including the LTL/GR(1) checker subprocess eve_mp.py itself spawns),\nand appends one raw JSON record per attempt to a JSONL results file.\n\nUsage (from eve-py/src, inside the eve-mp conda env):\n    python -m sweep.runner --manifest sweep/manifests/smoke_v1.json \\\n        --out-dir /tmp/eve_mp_sweep_smoke --timeout 60 --measured-reps 1'























import argparse
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC_DIR)

import mp_profiling  # noqa: E402 -- reused for git provenance only, not re-implemented here

EVE_MP_PY = os.path.join(SRC_DIR, "eve_mp.py")

# Generic CLI-syntax mapping (query_type -> eve_mp.py's positional 'problem'
# code) -- NOT benchmark-specific ground truth, just this CLI's own fixed
# vocabulary (see eve_mp.py's PROBLEMS dict), so it is fine for the generic
# runner itself to know this.
QUERY_TYPE_TO_CLI_PROBLEM = {"nonemptiness": "n", "e_nash": "e", "a_nash": "a"}

STDERR_TAIL_LINES = 20


def _utc_now_compact():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


VALID_TEMPORAL_MODES = ("ltl", "gr1")
VALID_FEASIBILITY_MODES = ("hybrid", "smt-only")


def load_manifest(path):
    with open(path) as f:
        manifest = json.load(f)
    for entry in manifest["entries"]:
        if entry["query_type"] not in QUERY_TYPE_TO_CLI_PROBLEM:
            raise ValueError(
                f"manifest entry {entry.get('experiment_id')!r}: unknown query_type "
                f"{entry['query_type']!r} (must be one of {sorted(QUERY_TYPE_TO_CLI_PROBLEM)})"
            )
        temporal_mode = entry.get("temporal_mode", "ltl")
        if temporal_mode not in VALID_TEMPORAL_MODES:
            raise ValueError(
                f"manifest entry {entry.get('experiment_id')!r}: temporal_mode "
                f"{temporal_mode!r} must be one of {VALID_TEMPORAL_MODES}"
            )
        feasibility_mode = entry.get("feasibility_mode")
        if feasibility_mode is not None and feasibility_mode not in VALID_FEASIBILITY_MODES:
            raise ValueError(
                f"manifest entry {entry.get('experiment_id')!r}: feasibility_mode "
                f"{feasibility_mode!r} must be one of {VALID_FEASIBILITY_MODES}"
            )
        entry_reps = entry.get("measured_reps")
        if entry_reps is not None and (not isinstance(entry_reps, int) or entry_reps < 0):
            raise ValueError(
                f"manifest entry {entry.get('experiment_id')!r}: measured_reps must be a "
                f"non-negative int, got {entry_reps!r}"
            )
        if temporal_mode == "gr1" and entry["query_type"] == "nonemptiness":
            raise ValueError(
                f"manifest entry {entry.get('experiment_id')!r}: temporal_mode 'gr1' has no "
                f"Non-Emptiness variant (see eve_mp.py's PROBLEMS -- 'e'/'a' only)."
            )
    return manifest


def run_id_for(entry, is_warmup, rep_index):
    """Stable, deterministic -- derived purely from the planned entry's
    own experiment_id plus warmup/measured + repetition index, so a
    resumed session recomputes the EXACT same run_id for the exact same
    planned attempt every time (see plan_runs' docstring for the
    ordering these are generated in)."""
    phase = "warmup" if is_warmup else "measured"
    return f"{entry['experiment_id']}__{phase}{rep_index}"


def plan_runs(entries, measured_reps, warmup_reps, seed=None):
    """Yields (entry, is_warmup, rep_index) in execution order: ALL
    entries' warmup-slot-0 first (round-robin across entries), then
    warmup-slot-1, ... warmup-slot-(warmup_reps-1), then measured-slot-0
    across every entry, ... measured-slot-(measured_reps-1) -- i.e.
    round-robin repetitions across experiment entries (never all reps of
    one entry back-to-back), while still keeping every entry's own
    warmups immediately before that SAME entry's measured reps.

    `seed`, if given, deterministically shuffles the ENTRY order once
    (via random.Random(seed).shuffle) before interleaving -- the
    resulting run_id sequence is still fully deterministic for a given
    seed, just not manifest-file order.

    An entry may carry its own optional "measured_reps" (review addition):
    it then gets that many measured slots instead of `measured_reps`, still
    interleaved round-robin with the others. Entries without the field get
    exactly the schedule they had before it existed."""
    ordered_entries = list(entries)
    if seed is not None:
        import random
        random.Random(seed).shuffle(ordered_entries)

    def reps_for(entry):
        own = entry.get("measured_reps")
        return measured_reps if own is None else own

    for rep_index in range(warmup_reps):
        for entry in ordered_entries:
            yield entry, True, rep_index
    max_reps = max([measured_reps] + [reps_for(e) for e in ordered_entries])
    for rep_index in range(max_reps):
        for entry in ordered_entries:
            if rep_index < reps_for(entry):
                yield entry, False, rep_index


def read_completed_run_ids(results_path):
    """run_ids already present in results_path (any status counts as
    'completed' -- see the module/CLI docstrings: resume skips an
    already-ATTEMPTED run_id regardless of whether it succeeded, timed
    out, or errored). Tolerates a truncated/malformed trailing line (the
    signature of a crash mid-write) by skipping just that line, not
    failing the whole resume."""
    completed = set()
    if not os.path.exists(results_path):
        return completed
    with open(results_path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            run_id = row.get("run_id")
            if run_id:
                completed.add(run_id)
    return completed


def append_jsonl(path, row):
    """Append one record, flushed and fsynced before returning, so a
    crash immediately after this call cannot lose it (append-mode write
    of a single already-complete line -- never a partial rewrite of the
    file, so a crash mid-write of THIS row can only ever truncate that
    one trailing line, which read_completed_run_ids already tolerates)."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "a") as f:
        f.write(json.dumps(row) + "\n")
        f.flush()
        os.fsync(f.fileno())


def _tail_lines(path, n):
    if not path or not os.path.exists(path):
        return ""
    with open(path, errors="replace") as f:
        lines = f.readlines()
    return "".join(lines[-n:])


def execute_one(entry, is_warmup, rep_index, run_id, out_dir, timeout_s, quiet_solver, witness_dir=None):
    """Run one attempt of `entry` as a fresh eve_mp.py subprocess, in its
    own process session (so the ENTIRE tree -- eve_mp.py plus any
    ltl_lim_avg_checker/main.py checker subprocess IT spawns, since that
    child inherits eve_mp.py's process group by default -- can be killed
    as one unit on timeout via os.killpg). Returns the JSONL row dict.

    Deliberately does NOT re-measure or re-derive anything eve_mp.py's
    own --profile-out record (profiling schema v1) already reports --
    that record is embedded verbatim under this row's 'profiling_v1'
    key. This function's own outer_wall_time_s is a SEPARATE
    measurement (subprocess start/exit included) from profiling_v1's
    own total_wall_time_s, and the two are never combined."""
    instance_path = entry["instance_path"]
    cli_problem = QUERY_TYPE_TO_CLI_PROBLEM[entry["query_type"]]

    logs_dir = os.path.join(out_dir, "logs")
    profiles_dir = os.path.join(out_dir, "profiles")
    os.makedirs(logs_dir, exist_ok=True)
    os.makedirs(profiles_dir, exist_ok=True)
    stdout_path = os.path.join(logs_dir, f"{run_id}.stdout.log")
    stderr_path = os.path.join(logs_dir, f"{run_id}.stderr.log")
    profile_path = os.path.join(profiles_dir, f"{run_id}.json")

    cmd = [sys.executable, EVE_MP_PY, cli_problem, instance_path]
    if quiet_solver:
        cmd.append("-q")
    cmd += ["--profile-out", profile_path]
    cmd += ["--temporal-mode", entry.get("temporal_mode", "ltl")]
    if entry.get("feasibility_mode") is not None:
        cmd += ["--feasibility-mode", entry["feasibility_mode"]]
    if witness_dir is None and entry.get("witness"):
        witness_dir = os.path.join(out_dir, "witnesses")  # per-entry opt-in (review item 11)
    if witness_dir is not None:
        os.makedirs(witness_dir, exist_ok=True)
        witness_path = os.path.join(witness_dir, f"{run_id}.json")
        cmd += ["--witness-out", witness_path]
    if entry.get("benchmark_family") is not None:
        cmd += ["--benchmark-family", entry["benchmark_family"]]
    if entry.get("benchmark_parameters") is not None:
        cmd += ["--benchmark-parameters", json.dumps(entry["benchmark_parameters"])]

    t0 = time.perf_counter()
    process_status = "success"
    exit_code = None
    with open(stdout_path, "w") as out_f, open(stderr_path, "w") as err_f:
        proc = subprocess.Popen(cmd, cwd=SRC_DIR, stdout=out_f, stderr=err_f, start_new_session=True)
        try:
            exit_code = proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            process_status = "timeout"
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except ProcessLookupError:
                pass
            exit_code = proc.wait()  # reap; may block briefly for the kill to land
    outer_wall_time_s = time.perf_counter() - t0

    if process_status != "timeout":
        # eve_mp.py's own convention (see main()): 0 = YES verdict, 1 = NO
        # verdict -- both a real, successfully-reached Boolean answer, so
        # both are "success" here; anything else (2 = usage/ValueError/
        # OSError, or a negative/signal-derived code) is a genuine error.
        process_status = "success" if exit_code in (0, 1) else "error"

    profiling_v1 = None
    if os.path.exists(profile_path):
        try:
            with open(profile_path) as f:
                profiling_v1 = json.load(f)
        except ValueError:
            profiling_v1 = None

    observed_result = profiling_v1["result"] if profiling_v1 is not None else None
    expected_result = entry.get("expected_result")
    oracle_match = (observed_result == expected_result) if (
        expected_result is not None and observed_result is not None
    ) else None

    return {
        "run_id": run_id,
        "experiment_id": entry["experiment_id"],
        "repetition": rep_index,
        "warmup": is_warmup,
        "expected_result": expected_result,
        "observed_result": observed_result,
        "oracle_match": oracle_match,
        "process_status": process_status,
        "exit_code": exit_code,
        "outer_wall_time_s": outer_wall_time_s,
        "profiling_v1": profiling_v1,
        "stdout_path": os.path.relpath(stdout_path, out_dir),
        "stderr_path": os.path.relpath(stderr_path, out_dir),
        "stderr_tail": _tail_lines(stderr_path, STDERR_TAIL_LINES),
        "cmd": cmd,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def write_session_metadata(out_dir, manifest_path, manifest, args):
    provenance = mp_profiling.git_provenance()
    manifest_sha256 = hashlib.sha256(open(manifest_path, "rb").read()).hexdigest()
    session = {
        "session_id": _utc_now_compact(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "profiling_schema_version": 1,
        "git_commit_full": provenance["git_commit_full"],
        "git_dirty": provenance["git_dirty"],
        "timeout_s": args.timeout,
        "measured_reps": args.measured_reps,
        "warmup_reps": args.warmup_reps,
        "seed": args.seed,
        "manifest_path": os.path.abspath(manifest_path),
        "manifest_id": manifest.get("manifest_id"),
        "manifest_sha256": manifest_sha256,
        "runner_args": sys.argv[1:],
        "require_clean": args.require_clean,
    }
    session_path = os.path.join(out_dir, f"session_{session['session_id']}.json")
    os.makedirs(out_dir, exist_ok=True)
    with open(session_path, "w") as f:
        json.dump(session, f, indent=2)
    return session_path, session


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--manifest", required=True, help="Path to a JSON manifest (see build_smoke_manifest.py).")
    parser.add_argument("--out-dir", required=True, help="Directory for results.jsonl, session_*.json, logs/, profiles/.")
    parser.add_argument("--timeout", type=float, default=60.0, help="Per-attempt outer timeout in seconds (default 60).")
    parser.add_argument("--measured-reps", type=int, default=5, help="Measured repetitions per entry (default 5).")
    parser.add_argument("--warmup-reps", type=int, default=0, help="Warmup repetitions per entry (default 0).")
    parser.add_argument("--seed", type=int, default=None, help="Optional deterministic shuffle seed for entry order.")
    parser.add_argument("--overwrite", action="store_true",
                         help="Re-run attempts whose run_id is already in results.jsonl (appends a new row; "
                              "never deletes/rewrites the existing one).")
    parser.add_argument("--require-clean", action="store_true",
                         help="Refuse to run at all if the git tree is dirty.")
    parser.add_argument("--witness-dir", default=None,
                         help="Review addition: pass eve_mp.py --witness-out <DIR>/<run_id>.json for every "
                              "attempt (default: off, command unchanged).")
    parser.add_argument("--verbose-solver", action="store_true",
                         help="Omit eve_mp.py's -q flag (default: pass -q for smaller log files).")
    args = parser.parse_args(argv)

    if args.require_clean:
        provenance = mp_profiling.git_provenance()
        if provenance["git_dirty"]:
            print("ERROR: --require-clean was given but the git tree is dirty; refusing to run.", file=sys.stderr)
            return 3

    manifest = load_manifest(args.manifest)
    results_path = os.path.join(args.out_dir, "results.jsonl")
    completed = set() if args.overwrite else read_completed_run_ids(results_path)

    session_path, session = write_session_metadata(args.out_dir, args.manifest, manifest, args)
    print(f"Session metadata: {session_path}")
    print(f"Results: {results_path}  ({len(completed)} run_id(s) already completed)")

    planned = list(plan_runs(manifest["entries"], args.measured_reps, args.warmup_reps, args.seed))
    ran, skipped = 0, 0
    for entry, is_warmup, rep_index in planned:
        run_id = run_id_for(entry, is_warmup, rep_index)
        if run_id in completed and not args.overwrite:
            skipped += 1
            continue
        print(f"[{ran + skipped + 1}/{len(planned)}] running {run_id} ...")
        witness_dir = None
        if args.witness_dir is not None:
            witness_dir = os.path.abspath(args.witness_dir)
            os.makedirs(witness_dir, exist_ok=True)
        row = execute_one(entry, is_warmup, rep_index, run_id, args.out_dir, args.timeout,
                           quiet_solver=not args.verbose_solver, witness_dir=witness_dir)
        append_jsonl(results_path, row)
        completed.add(run_id)
        ran += 1
        print(f"    status={row['process_status']} exit={row['exit_code']} "
              f"outer_wall={row['outer_wall_time_s']:.3f}s oracle_match={row['oracle_match']}")

    print(f"Done: {ran} run(s) executed, {skipped} skipped (already completed).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
