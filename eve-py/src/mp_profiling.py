# -*- coding: utf-8 -*-
"""Lightweight, additive profiling instrumentation for the EVE-MP
verification pipeline (mean_payoff.py's solve_e_nash_mp/solve_a_nash_mp/
solve_mp_nonemptiness/solve_e_nash_mp_gr1/solve_a_nash_mp_gr1, and
eve_mp.py's CLI).

Every entry point here is opt-in via a `profile` dict argument (default
None everywhere it is threaded through, e.g. mean_payoff.py's solve_*
functions) -- passing None disables profiling at effectively zero cost
(no timer calls at all, see `phase` below) and produces byte-identical
solver behaviour/output to before this module existed. Profiling must
never change what a query returns, only what gets additionally recorded
about it.

This module deliberately does NOT invent new algorithmic phases beyond
the ones mean_payoff.py's own pipeline already exposes as distinct
function-call boundaries (find_punishment_values / compute_G_z /
convert_gz_to_qks / run_limavg_checker[_gr1]). The temporal-checker
subprocess's own internal phases (parse/product/SCC/flow-LP time, NBW
and product sizes, GR(1) assumption/guarantee counts) are already
collected, with these exact key names, by
ltl_lim_avg_checker/core/gr1_checker.py's `collect_metrics` and
core/ltllim_parser.py's `metrics` parameters -- this module's only new
contribution there is reading that dict back (via
ltl_lim_avg_checker/main.py's `--metrics-out` flag) and folding it into
one aggregate record; see merge_checker_metrics.

One profile dict per top-level verification call, with this shape
(all keys optional/absent until something actually populates them):

    {
      "phases": {"model_construction": float, "punishment_value": float,
                 "z_security_gz": float, "checker_total": float},  # s
      "counters": {"punishment_value_calls": int,
                   "distinct_punishment_value_queries": int,
                   "z_vectors_total": int, "z_vectors_tried": int,
                   "lp_calls": int},
      "checker": {"checker_wall_time_s": float,
                  "checker_lp_time_s": float|None,
                  "checker_non_lp_time_s": float|None,
                  "lp_time_available": bool, "metrics_available": bool,
                  "calls": int, "parse_time_s": float|None,
                  "scc_time_s": float|None, "product_time_s": float|None,
                  "spot_translation_time_s": float|None},
      "temporal": {"mode": "none"|"ltl"|"gr1",
                   "formula_chars": int|None,
                   "nbw_states": int|None, "product_states": int|None,
                   "gr1_num_assumptions": int|None,
                   "gr1_num_guarantees": int|None},
    }

build_record() assembles the final one-JSON-record-per-invocation
object (the "Overall"/"Structural counts" fields plus the above),
adding a computed "residual" phase so phases_s always sums exactly to
total_wall_time_s.

Checker timing attribution (revised): the earlier version of this
module lumped the ENTIRE checker-subprocess wall time into a
"temporal_processing" phase, which overclaimed -- for tiny instances
that time is dominated by subprocess start/import/setup, not genuine
temporal reasoning. `checker_total` (a phases_s entry) now names that
same raw wall time honestly as just "time spent in the checker
subprocess" with no semantic claim about what it was doing; the
`checker` dict then breaks out what IS known about that time
(checker_lp_time_s, from the checker's own already-collected
flow_lp_time -- see merge_checker_metrics) versus what remains
unattributed (checker_non_lp_time_s). If the checker's own
instrumentation could not be retrieved for a call, checker_lp_time_s/
checker_non_lp_time_s stay None (never silently 0.0) and
lp_time_available/metrics_available record why.
"""
import shutil
import subprocess
import time
from contextlib import contextmanager
from typing import Optional


def new_profile() -> dict:
    """A fresh, empty profile dict. Pass this (or None, to disable
    profiling entirely) as the `profile` argument to mean_payoff.py's
    solve_* functions."""
    return {
        "phases": {},
        "counters": {},
        "checker": {
            "checker_wall_time_s": 0.0,
            "checker_lp_time_s": None,
            "checker_non_lp_time_s": None,
            "lp_time_available": False,
            "metrics_available": False,
            "calls": 0,
            "parse_time_s": None,
            "scc_time_s": None,
            "product_time_s": None,
            "spot_translation_time_s": None,
        },
        "temporal": {"mode": "none", "formula_chars": None,
                     "nbw_states": None, "product_states": None,
                     "gr1_num_assumptions": None, "gr1_num_guarantees": None},
    }


@contextmanager
def phase(profile: Optional[dict], name: str):
    """Add the wall-clock time spent in the `with` block to
    profile['phases'][name] (summed across repeated uses -- e.g. once
    per z-vector loop iteration). A complete no-op, including skipping
    the perf_counter() calls themselves, when profile is None."""
    if profile is None:
        yield
        return
    t0 = time.perf_counter()
    try:
        yield
    finally:
        phases = profile.setdefault("phases", {})
        phases[name] = phases.get(name, 0.0) + (time.perf_counter() - t0)


def bump(profile: Optional[dict], key: str, amount=1):
    """counters[key] += amount, no-op if profile is None."""
    if profile is None:
        return
    counters = profile.setdefault("counters", {})
    counters[key] = counters.get(key, 0) + amount


def mark_temporal_mode(profile: Optional[dict], mode: str):
    """Record which temporal backend ('ltl' or 'gr1' -- the exact
    TemporalMode string values gr1_checker.py already uses) actually ran
    a check for this query. Left at its 'none' default when no z-vector
    ever reached the checker subprocess at all (e.g. every z-vector's
    G_z was empty or excluded the true initial state)."""
    if profile is None:
        return
    profile.setdefault("temporal", {})["mode"] = mode


def set_formula_size(profile: Optional[dict], formula_text: str):
    """formula_chars: character length of the formula text handed to
    the temporal checker -- a simple, cheap, deterministic complexity
    proxy (not a parse-tree node count, to avoid re-parsing the formula
    a second time just to measure it)."""
    if profile is None or formula_text is None:
        return
    profile.setdefault("temporal", {})["formula_chars"] = len(formula_text)


def merge_checker_metrics(profile: Optional[dict], subprocess_wall_s: float,
                           child_metrics: dict, mode: str, metrics_read_ok: bool = True):
    """Fold one run_limavg_checker[_gr1] subprocess call's measurements
    into `profile`. `child_metrics` is whatever
    ltl_lim_avg_checker/main.py's --metrics-out JSON contained.
    `metrics_read_ok` is False only when reading/parsing that file
    itself failed (missing file, malformed JSON) -- a genuine problem
    the caller should already have warned about -- as opposed to a
    legitimate empty {} (e.g. a GR1SpecificationError meant no check
    ever ran), which is not a read failure.

    phases['checker_total'] always accumulates the raw subprocess wall
    time regardless of instrumentation availability (see module
    docstring for why this is named/scoped honestly rather than as
    "temporal_processing"). checker_lp_time_s/checker_non_lp_time_s are
    only ever derived from the checker's OWN 'flow_lp_time' key (never
    guessed at 0.0) -- see gr1_checker.py's check_gr1/
    ltllim_parser.py's _check_fair_computations_flow_lp, the exact
    functions that measure it; 'flow_lp_time' is absent from
    child_metrics exactly when that flow-LP fast path never ran (e.g.
    no fair MSCCs, or the legacy cycle-enumeration path was taken
    instead -- see _check_fair_computations_cycle_enum's docstring),
    which is a different situation from "0 seconds of LP time" and must
    not be reported as if it were."""
    if profile is None:
        return
    mark_temporal_mode(profile, mode)

    phases = profile.setdefault("phases", {})
    phases["checker_total"] = phases.get("checker_total", 0.0) + subprocess_wall_s

    checker = profile.setdefault("checker", new_profile()["checker"])
    checker["checker_wall_time_s"] += subprocess_wall_s
    checker["calls"] += 1

    has_metrics = bool(metrics_read_ok and child_metrics)
    if has_metrics:
        checker["metrics_available"] = True

    if "flow_lp_time" in child_metrics:
        checker["lp_time_available"] = True
        checker["checker_lp_time_s"] = (checker["checker_lp_time_s"] or 0.0) + float(child_metrics["flow_lp_time"])
    if checker["lp_time_available"]:
        checker["checker_non_lp_time_s"] = checker["checker_wall_time_s"] - checker["checker_lp_time_s"]
    bump(profile, "lp_calls", int(child_metrics.get("lp_calls", 0) or 0))
    merge_feasibility_calls(profile, child_metrics.get("feasibility_calls"))

    def _accumulate(key, value):
        if value is None:
            return
        checker[key] = (checker.get(key) or 0.0) + value

    temporal = profile.setdefault("temporal", {})
    if mode == "gr1":
        _accumulate("parse_time_s", child_metrics.get("parse_time"))
        if "full_graph_scc_time" in child_metrics or "induced_scc_time" in child_metrics:
            _accumulate("scc_time_s",
                        child_metrics.get("full_graph_scc_time", 0.0) + child_metrics.get("induced_scc_time", 0.0))
        if child_metrics.get("num_assumptions") is not None:
            temporal["gr1_num_assumptions"] = child_metrics["num_assumptions"]
        if child_metrics.get("num_guarantees") is not None:
            temporal["gr1_num_guarantees"] = child_metrics["num_guarantees"]
    elif mode == "ltl":
        _accumulate("parse_time_s", child_metrics.get("parse_time"))
        _accumulate("scc_time_s", child_metrics.get("scc_time"))
        _accumulate("product_time_s", child_metrics.get("product_time"))
        _accumulate("spot_translation_time_s", child_metrics.get("spot_translation_time"))
        for key in ("nbw_states", "product_states"):
            value = child_metrics.get(key)
            if value is not None:
                temporal[key] = (temporal.get(key) or 0) + value


_FEASIBILITY_COUNT_KEYS = (
    "calls", "candidates_proposed", "fixed_support_sat", "fixed_support_unsat",
    "fixed_support_skipped", "full_search_runs", "full_search_sat", "full_search_unsat",
)
_FEASIBILITY_TIME_KEYS = (
    ("lp_time_s", "lp_time_s"),
    ("fixed_support_time_s", "fixed_support_z3_time_s"),
    ("full_search_time_s", "full_search_z3_time_s"),
    ("feasibility_time_s", "feasibility_time_s"),
    ("total_time_s", "total_time_s"),
)


def new_feasibility_block(mode=None) -> dict:
    """Empty aggregate for closed-walk feasibility calls (review item 9).
    feasibility_time_s = LP + fixed-support Z3 + full Z3 search (+ graph
    setup) per mscc_flow_feasibility call; total_time_s additionally
    includes building and re-validating the lasso witness."""
    block = {"mode": mode}
    block.update({k: 0 for k in _FEASIBILITY_COUNT_KEYS})
    block.update({out: 0.0 for _, out in _FEASIBILITY_TIME_KEYS})
    block["per_call"] = []
    return block


def merge_feasibility_calls(profile: Optional[dict], calls):
    """Fold the checker's per-call `feasibility_calls` list (written by
    flow_lp.mscc_flow_feasibility when metrics are collected) into
    profile['feasibility']. No-op if profile is None or the checker sent
    no such list (e.g. no flow-LP call happened)."""
    if profile is None or calls is None:
        return
    block = profile.get("feasibility")
    if block is None:
        block = profile["feasibility"] = new_feasibility_block()
    for c in calls:
        block["calls"] += 1
        block["candidates_proposed"] += 1 if c.get("candidate_proposed") else 0
        fs = c.get("fixed_support_result")
        if fs == "sat":
            block["fixed_support_sat"] += 1
        elif fs == "unsat":
            block["fixed_support_unsat"] += 1
        else:
            block["fixed_support_skipped"] += 1
        if c.get("full_search_ran"):
            block["full_search_runs"] += 1
            if c.get("full_search_result") == "sat":
                block["full_search_sat"] += 1
            elif c.get("full_search_result") == "unsat":
                block["full_search_unsat"] += 1
        for src, out in _FEASIBILITY_TIME_KEYS:
            block[out] += float(c.get(src) or 0.0)
        block["per_call"].append(c)


_QUERY_TYPE_ALIASES = {
    "n": "nonemptiness", "nonempty": "nonemptiness", "nonemptiness": "nonemptiness",
    "e": "e_nash", "e_nash": "e_nash", "e-nash": "e_nash",
    "a": "a_nash", "a_nash": "a_nash", "a-nash": "a_nash",
}


def canonical_query_type(value) -> str:
    """Map CLI-style codes ('n'/'e'/'a') or common spellings to the
    three canonical values 'nonemptiness'/'e_nash'/'a_nash' -- these
    describe the QUESTION being asked, independent of which checker
    backend (see 'temporal'.mode) answered it. Anything unrecognised is
    passed through unchanged rather than raising, so a direct caller
    can still label ad hoc query types."""
    key = str(value).strip().lower()
    return _QUERY_TYPE_ALIASES.get(key, key)


_GIT_COMMIT_CACHE = {}


def git_provenance(cwd: Optional[str] = None) -> dict:
    """Best-effort {'git_commit_full': <40-char hash or None>,
    'git_dirty': <bool or None>}, memoized per cwd. 'git_dirty' is True
    iff `git status --porcelain` reports ANYTHING (staged, unstaged, OR
    untracked) -- deliberately inclusive, since an untracked file that
    happens to be imported could still affect a profiling run's
    behavior; this does not require or enforce a clean tree, it only
    records whether one was clean at record time.

    No existing infrastructure in this repository records a commit hash
    or dirty flag alongside experiment output (checked: benchmarks/*.py's
    own metadata()/expected_counts() functions and
    gr1_ring_bench/run_experiments.py's metadata JSON do not), so this
    is new, minimal (two cheap subprocess calls, cached) rather than
    reused. Returns {'git_commit_full': None, 'git_dirty': None} --
    never raises -- if git or the repository is unavailable."""
    if not shutil.which("git"):
        return {"git_commit_full": None, "git_dirty": None}
    key = cwd or ""
    if key in _GIT_COMMIT_CACHE:
        return _GIT_COMMIT_CACHE[key]
    commit_full = None
    dirty = None
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=cwd, capture_output=True, text=True, timeout=5,
        )
        commit_full = out.stdout.strip() if out.returncode == 0 and out.stdout.strip() else None
    except Exception:
        pass
    try:
        out = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=cwd, capture_output=True, text=True, timeout=5,
        )
        dirty = bool(out.stdout.strip()) if out.returncode == 0 else None
    except Exception:
        pass
    result = {"git_commit_full": commit_full, "git_dirty": dirty}
    _GIT_COMMIT_CACHE[key] = result
    return result


def structural_counts(lts, game_spec_module) -> dict:
    """players/states/edges/strong_sccs/payoff_dimensions, read directly
    off the already-built arena and the already-parsed game_spec module
    (parsrml's own globals) -- no extra construction.

    `strong_sccs` is the number of strongly connected components of the
    REACHABLE arena: `lts` (srml2lts.Arena2LTS's output) is built by an
    explicit BFS-style "reachability sweep" from the single init state
    (see that function's own in-code comment) and never contains an
    unreachable vertex, so igraph's native Tarjan
    (Graph.connected_components(mode='strong')) computed directly over
    the whole `lts` graph already IS the reachable-arena count -- no
    separate reachability filter is needed here. Already O(V+E) and
    already a dependency of this codebase, so cheap enough to always
    include rather than gate behind a size check."""
    players = [list(m[1])[0] for m in game_spec_module.modules]
    payoff_players = {p["module"] for p in game_spec_module.payoffs}
    return {
        "players": len(players),
        "states": lts.vcount(),
        "edges": lts.ecount(),
        "strong_sccs": len(lts.connected_components(mode="strong")),
        "payoff_dimensions": len(payoff_players),
    }


def build_record(*, instance, query_type, result, total_wall_time_s,
                  status="success", error=None, structural=None,
                  profile=None, git_commit_full=None, git_dirty=None,
                  benchmark_family=None, benchmark_parameters=None) -> dict:
    """Compose the single JSON-serialisable record for one verification
    invocation (one call to solve_e_nash_mp/solve_a_nash_mp/
    solve_mp_nonemptiness/solve_e_nash_mp_gr1/solve_a_nash_mp_gr1).

    `query_type` is canonicalised via canonical_query_type. `profile`
    supplies phases/counters/checker/temporal (see new_profile's
    docstring); phases_s['residual'] is filled in here as
    max(total_wall_time_s - sum(other phases), 0.0), so phases_s always
    sums to exactly total_wall_time_s -- residual is a derived
    consistency check, not something separately measured (avoiding a
    second, possibly-drifting timer around "everything else").

    `benchmark_family`/`benchmark_parameters` are optional, caller-
    supplied identification (e.g. "CYCLE-ANTI", {"n": 2}) -- this
    function never infers them by parsing `instance` (a file path or
    free-form label), so ordinary direct callers that don't pass them
    get None/None and otherwise unchanged records."""
    profile = profile or new_profile()
    phases = dict(profile.get("phases", {}))
    measured = sum(phases.values())
    phases["residual"] = max(total_wall_time_s - measured, 0.0)

    return {
        "instance": instance,
        "query_type": canonical_query_type(query_type),
        "result": result,
        "status": status,
        "error": error,
        "git_commit_full": git_commit_full,
        "git_dirty": git_dirty,
        "benchmark_family": benchmark_family,
        "benchmark_parameters": benchmark_parameters,
        "total_wall_time_s": total_wall_time_s,
        "structural": structural or {},
        "phases_s": phases,
        "counters": profile.get("counters", {}),
        "checker": profile.get("checker", {}),
        "temporal": profile.get("temporal", {}),
        **({"feasibility": profile["feasibility"]} if "feasibility" in profile else {}),
        **({"witness_summary": profile["witness_summary"]} if "witness_summary" in profile else {}),
    }
