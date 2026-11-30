#!/usr/bin/env python3
"""Flatten sweep JSONL results and produce CSV summaries and SVG plots.

Exit status is nonzero when validation finds errors (see sanity.json); the
outputs are still written so the problems can be inspected.
"""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import html
import json
import math
import re
import statistics
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PILOT_INPUT = ROOT / "analysis/sample_data/pilot_001.zip"
PILOT_MANIFEST = ROOT / "eve-py/src/sweep/manifests/pilot_v1.json"
PILOT_OUTPUT = ROOT / "analysis/pilot_001"
DEFAULT_INPUT = ROOT / "analysis/sample_data/final_temporal_ltl_service_8_8_rerun_001.zip"
DEFAULT_MANIFEST = ROOT / "eve-py/src/sweep/manifests/final_temporal_ltl_service_8_8_rerun_v1.json"
DEFAULT_OUTPUT = ROOT / "analysis/final_temporal_ltl_service_8_8_rerun_001"
FINAL_SUITE_INPUT = ROOT / "analysis/sample_data/final_suite_v1_results"
DEFAULT_INPUTS = (PILOT_INPUT, DEFAULT_INPUT, FINAL_SUITE_INPUT)
DEFAULT_MANIFESTS = (PILOT_MANIFEST, DEFAULT_MANIFEST, None)
OUTCOMES = ("true", "false", "timeout", "no_oracle", "error", "mismatch")
# Outcomes with a valid completed result and therefore a meaningful runtime.
COMPLETED = ("true", "false", "no_oracle")
PHASES = (
    "model_construction",
    "punishment_value",
    "z_security_gz",
    "checker_total",
    "residual",
)
SIZE_KEYS = {
    "CYCLE-ANTI": "n",
    "ROBOT-CORRIDOR": "m",
    "ROBOT-CORRIDOR-SERVICE": "m",
    "PUNISH-THRESHOLD": "d",
    "CHARGE-SHARE": "n",
}
CONFIG_COLUMNS = ("baseline", "benchmark_family", "query_type", "temporal_mode", "benchmark_parameters")


def _read_inputs(input_path, manifest_path, session_path=None):
    """Return (rows, manifest, session, read_errors).

    The session metadata (timeout, repetitions, commit, manifest id) comes from
    --session, the single session_*.json in the zip, or the one next to a plain
    results.jsonl. It is None when it cannot be identified unambiguously.
    """
    input_path = Path(input_path)
    read_errors = []
    session = None
    if input_path.suffix == ".zip":
        with zipfile.ZipFile(input_path) as archive:
            names = archive.namelist()
            result_files = [name for name in names if name.endswith("/results.jsonl")]
            if len(result_files) != 1:
                raise ValueError(f"Expected one results.jsonl in {input_path}, found {len(result_files)}")
            result_text = archive.read(result_files[0]).decode("utf-8")
            session_files = [
                name for name in names
                if not name.endswith("/") and "/session_" in name and name.endswith(".json")
            ]
            if len(session_files) == 1:
                session = json.loads(archive.read(session_files[0]))
            else:
                read_errors.append(f"Expected one session_*.json in {input_path}, found {len(session_files)}")
    else:
        result_text = input_path.read_text(encoding="utf-8")
        siblings = sorted(input_path.parent.glob("session_*.json"))
        if len(siblings) == 1:
            session = json.loads(siblings[0].read_text(encoding="utf-8"))
    if session_path is not None:
        session = json.loads(Path(session_path).read_text(encoding="utf-8"))
        read_errors = [error for error in read_errors if "session_*.json" not in error]

    manifest_bytes = Path(manifest_path).read_bytes()
    manifest = json.loads(manifest_bytes)
    manifest_sha256 = hashlib.sha256(manifest_bytes).hexdigest()
    entries = {}
    for entry in manifest["entries"]:
        if entry["experiment_id"] in entries:
            read_errors.append(f"Manifest repeats experiment_id {entry['experiment_id']}")
        entries[entry["experiment_id"]] = entry
    rows = []
    for line_number, line in enumerate(result_text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as error:
            raise ValueError(f"Invalid JSON on results line {line_number}: {error}") from error
    manifest_info = {"manifest_id": manifest.get("manifest_id"), "sha256": manifest_sha256}
    return rows, entries, session, manifest_info, read_errors


def _expand_input_specs(input_paths, manifest_paths):
    """Expand result directories into timestamp-ordered result/manifest pairs."""
    expanded = []
    for input_path, manifest_path in zip(input_paths, manifest_paths):
        input_path = Path(input_path)
        if not input_path.is_dir():
            if manifest_path is None:
                raise ValueError(f"No manifest provided for {input_path}")
            expanded.append((input_path, Path(manifest_path)))
            continue
        if manifest_path is not None:
            raise ValueError(
                f"Manifests for result directories are inferred from session metadata: {input_path}"
            )
        result_files = sorted(input_path.glob("*/results.jsonl"))
        if not result_files:
            raise ValueError(f"No */results.jsonl files found in result directory {input_path}")
        directory_results = []
        for result_path in result_files:
            sessions = sorted(result_path.parent.glob("session_*.json"))
            if len(sessions) != 1:
                raise ValueError(
                    f"Expected one session_*.json next to {result_path}, found {len(sessions)}"
                )
            session = json.loads(sessions[0].read_text(encoding="utf-8"))
            manifest_id = session.get("manifest_id")
            if not manifest_id:
                raise ValueError(f"Session metadata has no manifest_id: {sessions[0]}")
            manifest = ROOT / "eve-py/src/sweep/manifests" / f"{manifest_id}.json"
            if not manifest.is_file():
                raise ValueError(f"Manifest {manifest_id!r} referenced by {sessions[0]} does not exist")
            directory_results.append((sessions[0].name, result_path, manifest))
        expanded.extend(
            (result_path, manifest)
            for _, result_path, manifest in sorted(directory_results)
        )
    return expanded


def _outcome(row):
    if row.get("process_status") == "timeout":
        return "timeout"
    if row.get("process_status") != "success":
        return "error"
    expected = row.get("expected_result")
    observed = row.get("observed_result")
    if expected is None:
        return "no_oracle" if observed is not None else "error"
    if observed is None:
        return "error"
    if row.get("oracle_match") is False or expected != observed:
        return "mismatch"
    return "true" if observed else "false"


def _size_for(family, parameters):
    key = SIZE_KEYS.get(family)
    value = parameters.get(key) if key else None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return key, value
    return "", None


def _baseline(manifest_id, commit):
    manifest_id = manifest_id or "unknown"
    short_commit = (commit or "unknown")[:12]
    labels = {
        "pilot_v1": "Pilot",
        "final_temporal_ltl_service_8_8_rerun_v1": "Final temporal LTL service 8-8 rerun",
    }
    name = labels.get(manifest_id)
    if name is None and manifest_id.startswith("final_") and manifest_id.endswith("_v1"):
        name = "Final " + manifest_id[len("final_"):-len("_v1")].replace("_", " ")
    if name is None:
        name = manifest_id
    return f"{name} @ {short_commit}"


def _scenario_key(row, entries):
    entry = entries.get(row.get("experiment_id"), {})
    profile = row.get("profiling_v1") or {}
    parameters = profile.get("benchmark_parameters")
    if parameters is None:
        parameters = entry.get("benchmark_parameters")
    temporal_mode = (profile.get("temporal") or {}).get("mode") or entry.get("temporal_mode")
    scenario = (
        profile.get("benchmark_family") or entry.get("benchmark_family"),
        profile.get("query_type") or entry.get("query_type"),
        temporal_mode,
        json.dumps(parameters, sort_keys=True, separators=(",", ":")) if parameters is not None else None,
    )
    return scenario if any(value is not None for value in scenario) else ("experiment_id", row.get("experiment_id"))


def _session_timestamp(session):
    timestamp = (session or {}).get("timestamp")
    if not isinstance(timestamp, str):
        return None
    try:
        parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def _retained_row_indices(datasets):
    suite_latest_by_family = {}
    for dataset in datasets:
        if dataset["input_group"] is None:
            continue
        timestamp = _session_timestamp(dataset["session"])
        for row in dataset["rows"]:
            scenario = _scenario_key(row, dataset["entries"])
            family = scenario[0] if scenario[0] != "experiment_id" else None
            if family is None:
                continue
            previous = suite_latest_by_family.get(family)
            if previous is None or (timestamp is not None and (previous is None or previous < timestamp)):
                suite_latest_by_family[family] = timestamp

    latest_source = {}
    for dataset in datasets:
        timestamp = _session_timestamp(dataset["session"])
        for row in dataset["rows"]:
            scenario = _scenario_key(row, dataset["entries"])
            family = scenario[0] if scenario[0] != "experiment_id" else None
            suite_timestamp = suite_latest_by_family.get(family)
            if (
                dataset["input_group"] is None
                and family in suite_latest_by_family
                and (timestamp is None or suite_timestamp is None or timestamp <= suite_timestamp)
            ):
                continue
            key = scenario
            previous = latest_source.get(key)
            if previous is None:
                latest_source[key] = (dataset["index"], timestamp)
                continue
            _, previous_timestamp = previous
            if (
                (timestamp is not None and previous_timestamp is None)
                or (
                    timestamp is not None
                    and previous_timestamp is not None
                    and timestamp >= previous_timestamp
                )
                or (timestamp is None and previous_timestamp is None)
            ):
                latest_source[key] = (dataset["index"], timestamp)

    return [
        [
            row_index for row_index, row in enumerate(dataset["rows"])
            if latest_source.get(_scenario_key(row, dataset["entries"]), (None,))[0] == dataset["index"]
        ]
        for dataset in datasets
    ]


def flatten_rows(rows, entries, timeout_s=None, session=None):
    session = session or {}
    flattened = []
    for row in rows:
        run_id = row.get("run_id")
        entry = entries.get(row.get("experiment_id"), {})
        profile = row.get("profiling_v1") or {}
        parameters = profile.get("benchmark_parameters")
        if parameters is None:
            parameters = entry.get("benchmark_parameters", {})
        family = profile.get("benchmark_family") or entry.get("benchmark_family")
        query_type = profile.get("query_type") or entry.get("query_type")
        temporal = profile.get("temporal") or {}
        temporal_mode = temporal.get("mode") or entry.get("temporal_mode")
        size_key, size_value = _size_for(family, parameters)
        outcome = _outcome(row)
        # Completed-runtime fields stay null unless the run produced a result;
        # the raw elapsed time is kept in outer_wall_time_s.
        completed = outcome in COMPLETED
        phases = (profile.get("phases_s") or {}) if completed else {}
        commit = profile.get("git_commit_full") or session.get("git_commit_full")

        flattened.append({
            "run_id": run_id,
            "experiment_id": row.get("experiment_id"),
            "repetition": row.get("repetition"),
            "warmup": row.get("warmup"),
            "outcome": outcome,
            "expected_result": row.get("expected_result"),
            "observed_result": row.get("observed_result"),
            "oracle_match": row.get("oracle_match"),
            "process_status": row.get("process_status"),
            "exit_code": row.get("exit_code"),
            "outer_wall_time_s": row.get("outer_wall_time_s"),
            "wall_time_s": row.get("outer_wall_time_s") if completed else None,
            "time_limit_s": timeout_s,
            "baseline": _baseline(session.get("manifest_id"), commit),
            "git_commit": commit,
            "benchmark_family": family,
            "query_type": query_type,
            "temporal_mode": temporal_mode,
            "instance_size_parameter": size_key,
            "instance_size": size_value,
            "benchmark_parameters": json.dumps(parameters, sort_keys=True, separators=(",", ":")),
            "players": (profile.get("structural") or {}).get("players"),
            "states": (profile.get("structural") or {}).get("states"),
            "edges": (profile.get("structural") or {}).get("edges"),
            "total_profile_wall_time_s": profile.get("total_wall_time_s") if completed else None,
            **{f"phase_{phase}_s": phases.get(phase) for phase in PHASES},
        })
    return flattened


def _combined_sanity(datasets, retained_rows, retained_flat):
    errors = []
    warnings = []
    sources = []
    for dataset in datasets:
        report = dataset["sanity"]
        errors.extend(f"{dataset['input']}: {error}" for error in report["errors"])
        warnings.extend(f"{dataset['input']}: {warning}" for warning in report["warnings"])
        sources.append({
            "input": str(dataset["input"]),
            "manifest": str(dataset["manifest"]),
            "rows": report["rows"],
            "retained_rows": dataset["retained_rows"],
            "ok": report["ok"],
        })

    run_ids = [row.get("run_id") for row in retained_rows]
    if len(run_ids) != len(set(run_ids)):
        errors.append("Merged inputs contain duplicate run_id values")
    measured = [row for row in retained_flat if row["warmup"] is not True]
    time_limits = {row["time_limit_s"] for row in retained_flat}
    return {
        "ok": not errors,
        "rows": len(retained_rows),
        "measured_rows": len(measured),
        "warmup_rows": len(retained_rows) - len(measured),
        "unique_run_ids": len(set(run_ids)),
        "outcomes": dict(sorted(Counter(row["outcome"] for row in measured).items())),
        "baselines": sorted({row["baseline"] for row in retained_flat}),
        "time_limit_s": next(iter(time_limits)) if len(time_limits) == 1 else None,
        "repetition_check": (
            datasets[0]["sanity"]["repetition_check"]
            if len(datasets) == 1
            else "validated independently for each input"
        ),
        "missing_runs": [missing for dataset in datasets for missing in dataset["sanity"]["missing_runs"]],
        "unknown_experiment_ids": sorted({
            experiment_id
            for dataset in datasets
            for experiment_id in dataset["sanity"]["unknown_experiment_ids"]
        }),
        "duplicate_keys": [key for dataset in datasets for key in dataset["sanity"]["duplicate_keys"]],
        "errors": errors,
        "warnings": warnings,
        "sources": sources,
    }


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def sanity_check(rows, flattened, entries=None, session=None, manifest_info=None,
                 timeout_s=None, read_errors=()):
    """Validate the raw rows; returns a report with `errors` and `warnings`."""
    errors = list(read_errors)
    warnings = []
    session = session or {}
    manifest_info = manifest_info or {}

    run_ids = [row.get("run_id") for row in rows]
    if any(not run_id for run_id in run_ids):
        errors.append("Every row must have a run_id")
    if len(run_ids) != len(set(run_ids)):
        errors.append("run_id values must be unique")
    if not rows:
        errors.append("Input contains no result rows")
    if len(flattened) != len(rows):
        errors.append("Flattened row count differs from source row count")

    for row in rows:
        run = row.get("run_id")
        expected = row.get("expected_result")
        observed = row.get("observed_result")
        match = row.get("oracle_match")
        if not isinstance(row.get("warmup"), bool):
            errors.append(f"{run}: warmup must be boolean")
        if not _is_int(row.get("repetition")):
            errors.append(f"{run}: repetition must be an integer")
        if expected is not None and not isinstance(expected, bool):
            errors.append(f"{run}: expected_result must be boolean or null")
        if observed is not None and not isinstance(observed, bool):
            errors.append(f"{run}: observed_result must be boolean or null")
        if row.get("process_status") == "timeout" and row.get("profiling_v1") is not None:
            errors.append(f"{run}: timed-out run unexpectedly has a profile")
        if row.get("process_status") == "success":
            code = row.get("exit_code")
            if observed is None:
                errors.append(f"{run}: successful run has no observed_result")
            if code not in (0, 1) or isinstance(code, bool):
                errors.append(f"{run}: unexpected exit_code {code!r} for a successful run")
            elif observed is not None and code != (0 if observed else 1):
                errors.append(f"{run}: exit_code {code} disagrees with observed_result {observed}")
        if expected is not None and observed is not None:
            if match != (expected == observed):
                errors.append(f"{run}: oracle_match {match!r} disagrees with verdicts")
        elif match is not None:
            errors.append(f"{run}: oracle_match set without both expected and observed verdicts")

    # Manifest coverage and per-row manifest/profile agreement.
    keys = Counter((row.get("experiment_id"), row.get("repetition"), row.get("warmup")) for row in rows)
    duplicates = sorted(key for key, count in keys.items() if count > 1)
    seen_ids = {key[0] for key in keys}
    unknown, missing = [], []
    repetition_check = "not checked: no manifest"
    if entries is not None:
        unknown = sorted(seen_ids - set(entries), key=str)
        measured_reps, warmup_reps = session.get("measured_reps"), session.get("warmup_reps")
        if _is_int(measured_reps) and _is_int(warmup_reps):
            expected_keys = {
                (eid, rep, warm)
                for eid in entries
                for warm, count in ((False, measured_reps), (True, warmup_reps))
                for rep in range(count)
            }
            missing = sorted(expected_keys - set(keys), key=str)
            unexpected = sorted(
                (key for key in keys if key[0] in entries and key not in expected_keys), key=str)
            if unexpected:
                errors.append(f"{len(unexpected)} rows outside the planned repetitions, e.g. {unexpected[0]}")
            repetition_check = f"checked: measured_reps={measured_reps}, warmup_reps={warmup_reps}"
        else:
            missing = sorted(((eid, None, None) for eid in set(entries) - seen_ids), key=str)
            repetition_check = "not checked: session has no measured_reps/warmup_reps; only whole missing experiments reported"
            warnings.append("Repetition completeness was not checked (no measured_reps/warmup_reps)")
        for row in rows:
            entry = entries.get(row.get("experiment_id"))
            if entry is None:
                continue
            run = row.get("run_id")
            if "expected_result" in entry and entry["expected_result"] != row.get("expected_result"):
                errors.append(f"{run}: expected_result differs from manifest")
            profile = row.get("profiling_v1") or {}
            for label, profile_value, manifest_value in (
                ("benchmark_family", profile.get("benchmark_family"), entry.get("benchmark_family")),
                ("query_type", profile.get("query_type"), entry.get("query_type")),
                ("benchmark_parameters", profile.get("benchmark_parameters"), entry.get("benchmark_parameters")),
                ("temporal_mode", (profile.get("temporal") or {}).get("mode"), entry.get("temporal_mode")),
            ):
                if profile_value is not None and manifest_value is not None and profile_value != manifest_value:
                    errors.append(f"{run}: profile {label} {profile_value!r} differs from manifest {manifest_value!r}")
    if duplicates:
        errors.append(f"{len(duplicates)} duplicate (experiment_id, repetition, warmup) keys, e.g. {duplicates[0]}")
    if unknown:
        errors.append(f"{len(unknown)} experiment_ids not in the manifest, e.g. {unknown[0]}")
    if missing:
        errors.append(f"{len(missing)} planned runs missing, e.g. {missing[0]}")

    # Provenance and baselines.
    for field in ("manifest_id", "git_commit_full"):
        if not session.get(field):
            errors.append(f"Missing provenance: session metadata has no {field}")
    if session.get("manifest_id") and manifest_info.get("manifest_id") not in (None, session["manifest_id"]):
        errors.append(f"Session manifest_id {session['manifest_id']!r} differs from manifest {manifest_info['manifest_id']!r}")
    if session.get("manifest_sha256"):
        if manifest_info.get("sha256") not in (None, session["manifest_sha256"]):
            errors.append("Manifest file sha256 differs from the one recorded by the session")
    elif session:
        warnings.append("Session metadata has no manifest_sha256")
    if session.get("git_dirty"):
        warnings.append("Run was made from a dirty working tree (git_dirty is true)")
    for row in rows:
        commit = (row.get("profiling_v1") or {}).get("git_commit_full")
        if commit and session.get("git_commit_full") and commit != session["git_commit_full"]:
            errors.append(f"{row.get('run_id')}: profile git commit differs from the session commit")
    baselines = sorted({item["baseline"] for item in flattened})
    if len(baselines) > 1:
        errors.append(f"Input mixes baselines and will not be pooled in plots: {', '.join(baselines)}")

    # Timeout limit.
    if timeout_s is None:
        if any(row.get("process_status") == "timeout" for row in rows):
            errors.append("Time limit unknown: timeouts present but no session timeout_s or --timeout-s")
        else:
            warnings.append("Time limit unknown (no session timeout_s or --timeout-s)")
    elif session.get("timeout_s") is not None and session["timeout_s"] != timeout_s:
        errors.append(f"--timeout-s {timeout_s:g} differs from session timeout_s {session['timeout_s']:g}")

    measured = [item for item in flattened if item["warmup"] is not True]
    return {
        "ok": not errors,
        "rows": len(rows),
        "measured_rows": len(measured),
        "warmup_rows": len(rows) - len(measured),
        "unique_run_ids": len(set(run_ids)),
        "outcomes": dict(sorted(Counter(item["outcome"] for item in measured).items())),
        "baselines": baselines,
        "time_limit_s": timeout_s,
        "repetition_check": repetition_check,
        "missing_runs": [list(key) for key in missing],
        "unknown_experiment_ids": unknown,
        "duplicate_keys": [list(key) for key in duplicates],
        "errors": errors,
        "warnings": warnings,
    }


def _write_csv(path, rows, columns):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _config(row, baseline_label=None):
    baseline = baseline_label or row["baseline"]
    return (baseline, *(row[column] or "unknown" for column in CONFIG_COLUMNS[1:]))


def _spread(values):
    """(median, q1, q3, iqr); quartiles are blank with fewer than two values."""
    if not values:
        return "", "", "", ""
    median = statistics.median(values)
    if len(values) < 2:
        return median, "", "", ""
    q1, _, q3 = statistics.quantiles(values, n=4, method="inclusive")
    return median, q1, q3, q3 - q1


def _outcome_counts(rows, field, baseline_label=None):
    groups = defaultdict(Counter)
    for row in rows:
        baseline = baseline_label or row["baseline"]
        groups[(baseline, row.get(field) or "unknown")][row["outcome"]] += 1
    result = []
    for baseline, group in sorted(groups):
        result.append({
            "baseline": baseline,
            field: group,
            **{outcome: groups[(baseline, group)][outcome] for outcome in OUTCOMES},
            "total": sum(groups[(baseline, group)].values()),
        })
    return result


def _config_groups(rows, profiled=False, baseline_label=None):
    groups = defaultdict(list)
    for row in rows:
        if profiled and not (row["outcome"] in COMPLETED and row["total_profile_wall_time_s"] is not None):
            continue
        groups[_config(row, baseline_label)].append(row)
    return groups


def write_summaries(rows, output_dir):
    """`rows` are measured (non-warmup) rows; warmups never reach a summary."""
    summaries = output_dir / "summaries"
    baseline_label = None
    outcome_columns = (*OUTCOMES, "total")
    for field in ("benchmark_family", "query_type", "temporal_mode"):
        grouped = _outcome_counts(rows, field, baseline_label)
        _write_csv(summaries / f"outcomes_by_{field}.csv", grouped, ("baseline", field, *outcome_columns))

    correctness = Counter(
        (baseline_label or row["baseline"],
         str(row["expected_result"]).lower() if row["expected_result"] is not None else "unknown",
         str(row["observed_result"]).lower() if row["observed_result"] is not None else "unknown",
         str(row["oracle_match"]).lower() if row["oracle_match"] is not None else "unknown")
        for row in rows
    )
    correctness_rows = [
        {
            "baseline": baseline,
            "expected_result": expected,
            "observed_result": observed,
            "oracle_match": match,
            "count": count,
        }
        for (baseline, expected, observed, match), count in sorted(correctness.items())
    ]
    _write_csv(
        summaries / "correctness.csv",
        correctness_rows,
        ("baseline", "expected_result", "observed_result", "oracle_match", "count"),
    )

    # One row per configuration; runtimes are over completed repetitions only.
    size_rows = []
    for config, group in sorted(
        _config_groups(rows, baseline_label=baseline_label).items(),
        key=lambda item: (item[0][:4], group_size_key(item[1][0]), item[0][4]),
    ):
        times = [float(row["wall_time_s"]) for row in group if row["wall_time_s"] is not None]
        median, q1, q3, iqr = _spread(times)
        size_rows.append({
            **dict(zip(CONFIG_COLUMNS, config)),
            "size_parameter": group[0]["instance_size_parameter"],
            "instance_size": group[0]["instance_size"],
            "completed": len(times),
            "timed_out": sum(row["outcome"] == "timeout" for row in group),
            "errors": sum(row["outcome"] == "error" for row in group),
            "mismatched": sum(row["outcome"] == "mismatch" for row in group),
            "total": len(group),
            "median_wall_time_s": median,
            "q1_wall_time_s": q1,
            "q3_wall_time_s": q3,
            "iqr_wall_time_s": iqr,
        })
    _write_csv(
        summaries / "solved_vs_timed_out_by_size.csv",
        size_rows,
        (*CONFIG_COLUMNS, "size_parameter", "instance_size", "completed", "timed_out", "errors",
         "mismatched", "total", "median_wall_time_s", "q1_wall_time_s", "q3_wall_time_s", "iqr_wall_time_s"),
    )

    phase_rows = []
    for config, group in sorted(
        _config_groups(rows, profiled=True, baseline_label=baseline_label).items()
    ):
        for phase in PHASES:
            values = [row[f"phase_{phase}_s"] for row in group if row[f"phase_{phase}_s"] is not None]
            median, q1, q3, iqr = _spread(values)
            phase_rows.append({
                **dict(zip(CONFIG_COLUMNS, config)),
                "phase": phase,
                "runs": len(values),
                "median_seconds": median,
                "q1_seconds": q1,
                "q3_seconds": q3,
                "iqr_seconds": iqr,
            })
    _write_csv(summaries / "phase_breakdown.csv", phase_rows,
               (*CONFIG_COLUMNS, "phase", "runs", "median_seconds", "q1_seconds", "q3_seconds", "iqr_seconds"))


def group_size_key(row):
    size = row["instance_size"]
    return (size is None, size if size is not None else 0)


def _svg_text(x, y, text, *, size=12, anchor="middle", fill="#222", rotate=None):
    transform = f' transform="rotate({rotate} {x} {y})"' if rotate is not None else ""
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-size="{size}" '
        f'fill="{fill}"{transform}>{html.escape(str(text))}</text>'
    )


def _svg_start(width, height, physical_width_mm=120):
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{physical_width_mm}mm" height="{height / width * physical_width_mm:.1f}mm" viewBox="0 0 {width} {height}">',
        '<style>text{font-family:"Times New Roman",Times,serif} .grid{stroke:#d9d9d9;stroke-width:0.7} .axis{stroke:#222;stroke-width:1}</style>',
        '<rect width="100%" height="100%" fill="white"/>',
    ]


def _log_y(value, low, high, top, bottom):
    return bottom - (math.log10(value) - math.log10(low)) / (math.log10(high) - math.log10(low)) * (bottom - top)


def _scatter_plot(rows, path, x_field, x_label, timeout_s):
    """One point per measured run: completed runs at their runtime, timeouts as
    right-censored markers at the limit. Failed runs without a result are omitted."""
    width, height = 860, 470
    left, right, top, bottom = 80, 810, 28, 338
    by_size = x_field == "instance_size"
    valid = [
        row for row in rows
        if row["outer_wall_time_s"] is not None
        and row["outcome"] in (*COMPLETED, "timeout")
        and (not by_size or row["instance_size"] is not None)
    ]
    if not valid:
        return
    sizes = sorted({row["instance_size"] for row in valid}) if by_size else []
    category_values = sorted({row.get(x_field) or "unknown" for row in valid}) if not by_size else sizes
    palette = ["#0072b2", "#d55e00", "#009e73", "#cc79a7", "#e69f00", "#56b4e9"]
    series_field = "benchmark_family"
    colors = {value: palette[index % len(palette)] for index, value in enumerate(
        sorted({row.get(series_field) or "unknown" for row in valid})
    )}
    times = [float(row["outer_wall_time_s"]) for row in valid]
    timeout_limits = sorted({
        float(row["time_limit_s"] or timeout_s)
        for row in valid
        if row["outcome"] == "timeout" and (row["time_limit_s"] or timeout_s)
    })
    maximum = max([*timeout_limits, *times])
    high = max(max(timeout_limits, default=0.0) * 1.5, maximum * 1.5, 1.0)
    positive = [value for value in times if value > 0]
    low = 0.1
    svg = _svg_start(width, height)
    for exponent in range(math.floor(math.log10(low)), math.ceil(math.log10(high)) + 1):
        tick = 10.0 ** exponent
        if low <= tick <= high:
            y = _log_y(tick, low, high, top, bottom)
            svg.append(f'<line class="grid" x1="{left}" y1="{y:.1f}" x2="{right}" y2="{y:.1f}"/>')
            svg.append(_svg_text(left - 8, y + 5, f"{tick:g}", anchor="end", size=16))
    svg.extend([
        f'<line class="axis" x1="{left}" y1="{top}" x2="{left}" y2="{bottom}"/>',
        f'<line class="axis" x1="{left}" y1="{bottom}" x2="{right}" y2="{bottom}"/>',
    ])
    positions = {
        value: left + (index + 0.5) * (right - left) / len(category_values)
        for index, value in enumerate(category_values)
    }
    if by_size:
        for size, x in positions.items():
            svg.append(_svg_text(x, bottom + 20, size, size=16))
        svg.append(_svg_text((left + right) / 2, bottom + 42, x_label, size=18))
    else:
        category_labels = {
            value: {
                "a_nash": "A-Nash",
                "e_nash": "E-Nash",
                "nonemptiness": "Non-emptiness",
            }.get(value, value.replace("_", " ").title())
            for value in category_values
        }
        for category, x in positions.items():
            svg.append(_svg_text(x, bottom + 20, category_labels[category], size=16))
        svg.append(_svg_text((left + right) / 2, bottom + 42, x_label, size=18))
    svg.append(_svg_text(18, (top + bottom) / 2, "Wall time (s)", size=18, rotate=-90))
    for limit in timeout_limits:
        timeout_y = _log_y(limit, low, high, top, bottom)
        svg.append(
            f'<line x1="{left}" y1="{timeout_y:.1f}" x2="{right}" y2="{timeout_y:.1f}" '
            'stroke="#555" stroke-width="1" stroke-dasharray="4 3"/>'
        )

    def x_key(row):
        return row["instance_size"] if by_size else row.get(x_field) or "unknown"

    category_width = (right - left) / max(len(category_values), 1)
    spread = max(0, min(category_width * 0.55, category_width - 12))
    group_counts = Counter(x_key(row) for row in valid)
    offsets = defaultdict(int)
    for row in valid:
        key = x_key(row)
        count = group_counts[key]
        offset = (
            (offsets[key] - (count - 1) / 2) * spread / (count - 1)
            if count > 1 else 0
        )
        offsets[key] += 1
        x = positions[key] + offset
        censored = row["outcome"] == "timeout"
        observed = float(row["outer_wall_time_s"])
        limit = row["time_limit_s"] or timeout_s
        if censored and limit:
            observed = min(observed, limit)
        y = _log_y(min(max(observed, low), high), low, high, top, bottom)
        color = colors.get(row.get(series_field) or "unknown", "#666")
        if censored:
            svg.append(f'<path d="M{x:.1f},{y - 5:.1f} l-5,9 h10 z" fill="{color}" stroke="#222" stroke-width="0.8"/>')
        else:
            svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="{color}" stroke="white" stroke-width="0.8"/>')
    note = (
        "right-censored at " + ", ".join(f"{limit:g} s" for limit in timeout_limits)
        if timeout_limits else "time limit unknown"
    )
    svg.append(_svg_text(left, bottom + 74, f"▲ Timeout ({note})", anchor="start", size=14))
    legend_labels = {value: value for value in colors}
    legend_columns = min(2, max(len(colors), 1))
    legend_column_width = (right - left) / legend_columns
    legend_rows = math.ceil(len(colors) / legend_columns)
    legend_start_y = bottom + 112
    height = max(520, legend_start_y + legend_rows * 24 + 12)
    svg[0] = _svg_start(width, height)[0]
    for index, (label, color) in enumerate(colors.items()):
        x = left + (index % legend_columns) * legend_column_width
        y = legend_start_y + (index // legend_columns) * 24
        svg.append(f'<circle cx="{x}" cy="{y - 4}" r="3.5" fill="{color}"/>')
        svg.append(_svg_text(x + 11, y, legend_labels[label], anchor="start", size=13))
    svg.append("</svg>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(svg), encoding="utf-8")


def _temporal_comparison_plot(rows, path):
    """Compare service specifications with identical parameters in both modes."""
    groups = defaultdict(list)
    for row in rows:
        if (
            row["benchmark_family"] == "ROBOT-CORRIDOR-SERVICE"
            and row["query_type"] == "e_nash"
            and row["temporal_mode"] in ("ltl", "gr1")
        ):
            groups[row["benchmark_parameters"]].append(row)
    paired = [
        (json.loads(parameters), group)
        for parameters, group in groups.items()
        if {row["temporal_mode"] for row in group} == {"ltl", "gr1"}
    ]
    if not paired:
        return
    paired.sort(key=lambda item: tuple(item[0][key] for key in ("m", "a", "g")))
    valid = [
        row for _, group in paired for row in group
        if row["outcome"] in (*COMPLETED, "timeout")
        and row["outer_wall_time_s"] is not None
    ]
    if not valid:
        return

    width, height = max(860, 80 + len(paired) * 130), 640
    left, right, top, bottom = 80, width - 30, 60, 420
    low = 0.1
    limits = sorted({
        float(row["time_limit_s"]) for row in valid
        if row["outcome"] == "timeout" and row["time_limit_s"] is not None
    })
    high = max(1.0, max([float(row["outer_wall_time_s"]) for row in valid] + limits) * 1.5)
    svg = _svg_start(width, height, physical_width_mm=190)
    svg.append(_svg_text((left + right) / 2, 25, "ROBOT-CORRIDOR-SERVICE / E-Nash", size=18))
    for exponent in range(math.floor(math.log10(low)), math.ceil(math.log10(high)) + 1):
        tick = 10.0 ** exponent
        if low <= tick <= high:
            y = _log_y(tick, low, high, top, bottom)
            svg.append(f'<line class="grid" x1="{left}" y1="{y:.1f}" x2="{right}" y2="{y:.1f}"/>')
            svg.append(_svg_text(left - 8, y + 5, f"{tick:g}", anchor="end", size=15))
    svg.extend([
        f'<line class="axis" x1="{left}" y1="{top}" x2="{left}" y2="{bottom}"/>',
        f'<line class="axis" x1="{left}" y1="{bottom}" x2="{right}" y2="{bottom}"/>',
        _svg_text(20, (top + bottom) / 2, "Wall time (s)", size=17, rotate=-90),
    ])
    for limit in limits:
        y = _log_y(limit, low, high, top, bottom)
        svg.append(f'<line x1="{left}" y1="{y:.1f}" x2="{right}" y2="{y:.1f}" stroke="#555" stroke-dasharray="4 3"/>')
        svg.append(_svg_text(right, y - 8, f"{limit:g} s limit", anchor="end", size=12))

    modes = (("ltl", "LTL", "#0072b2"), ("gr1", "GR(1)", "#d55e00"))
    for index, (parameters, group) in enumerate(paired):
        center = left + (index + 0.5) * (right - left) / len(paired)
        label = "(" + ",".join(str(parameters[key]) for key in ("m", "a", "g")) + ")"
        svg.append(_svg_text(center, bottom + 24, label, size=14))
        for mode_index, (mode, mode_label, color) in enumerate(modes):
            attempts = [row for row in group if row["temporal_mode"] == mode]
            completed = sum(row["outcome"] in COMPLETED for row in attempts)
            svg.append(_svg_text(center, bottom + 49 + mode_index * 20,
                                 f"{mode_label}: {completed}/{len(attempts)} completed", size=12))
            for rep_index, row in enumerate(attempts):
                if row["outcome"] not in (*COMPLETED, "timeout") or row["outer_wall_time_s"] is None:
                    continue
                x = center + (mode_index - 0.5) * 32 + (rep_index - (len(attempts) - 1) / 2) * 5
                elapsed = float(row["outer_wall_time_s"])
                censored = row["outcome"] == "timeout"
                if censored and row["time_limit_s"] is not None:
                    elapsed = float(row["time_limit_s"])
                y = _log_y(min(max(elapsed, low), high), low, high, top, bottom)
                if censored:
                    svg.append(f'<path d="M{x:.1f},{y - 5:.1f} l-5,9 h10 z" fill="{color}" stroke="#222" stroke-width="0.8"/>')
                elif mode == "ltl":
                    svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="{color}" stroke="white" stroke-width="0.8"/>')
                else:
                    svg.append(f'<rect x="{x - 3.5:.1f}" y="{y - 3.5:.1f}" width="7" height="7" fill="{color}" stroke="white" stroke-width="0.8"/>')
    svg.append(_svg_text((left + right) / 2, bottom + 106, "Configuration (m, a, g)", size=17))
    legend_x = (left + right) / 2 - 85
    legend_y = bottom + 144
    svg.extend([
        f'<circle cx="{legend_x}" cy="{legend_y - 4}" r="4" fill="#0072b2"/>',
        _svg_text(legend_x + 12, legend_y, "LTL", anchor="start", size=14),
        f'<rect x="{legend_x + 96}" y="{legend_y - 8}" width="8" height="8" fill="#d55e00"/>',
        _svg_text(legend_x + 112, legend_y, "GR(1)", anchor="start", size=14),
        _svg_text((left + right) / 2, bottom + 179,
                  "Each marker is one repetition. Triangles mark timeouts at the recorded limit.", size=13),
        "</svg>",
    ])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(svg), encoding="utf-8")


def _phase_plot(rows, path):
    """Show largest profiled configurations and the most costly temporal checker
    configuration in both modes, with the number of available profiles."""
    all_groups = _config_groups(rows)
    profiled_groups = _config_groups(rows, profiled=True)
    largest = {}
    for config, group in profiled_groups.items():
        key = (config[1], config[2], config[3])
        rank = (group_size_key(group[0])[0] is False, group[0]["instance_size"] or 0, config[4])
        if key not in largest or rank > largest[key][0]:
            largest[key] = (rank, config, group)
    selected = {config: group for _, config, group in largest.values()}
    temporal_groups = [
        (config, group) for config, group in profiled_groups.items()
        if config[1] == "ROBOT-CORRIDOR-SERVICE" and config[2] == "e_nash"
        and config[3] in ("ltl", "gr1")
    ]
    if temporal_groups:
        slowest_config, _ = max(
            temporal_groups,
            key=lambda item: statistics.median(row["phase_checker_total_s"] or 0.0 for row in item[1]),
        )
        for config, group in temporal_groups:
            if config[4] == slowest_config[4]:
                selected[config] = group
    bars = []
    for config, group in sorted(selected.items(), key=lambda item: (item[0][1:4], group_size_key(item[1][0]), item[0][4])):
        family, query_type, temporal_mode = config[1:4]
        label = f"{family or 'unknown'} / {str(query_type or 'unknown').replace('_', ' ')}"
        if temporal_mode:
            label += f" ({temporal_mode})"
        parameters = json.loads(config[4])
        parameter_names = sorted(parameters, key=lambda name: (name != group[0]["instance_size_parameter"], name))
        detail = ", ".join(f"{name}={parameters[name]}" for name in parameter_names)
        detail += f"; {len(group)}/{len(all_groups[config])} attempts profiled"
        medians = {}
        for phase in PHASES:
            values = [row[f"phase_{phase}_s"] for row in group if row[f"phase_{phase}_s"] is not None]
            medians[phase] = statistics.median(values) if values else 0.0
        bars.append((label, detail, medians))
    width = 1100
    height = max(280, 100 + len(bars) * 44 + 104)
    longest_label = max((max(len(label), len(detail)) for label, detail, _ in bars), default=0)
    left, right, top = max(315, longest_label * 7.5 + 24), 1060, 42
    row_height = 44
    bottom = top + row_height * len(bars)
    maximum = max((sum(values.values()) for _, _, values in bars), default=1.0) or 1.0
    colors = ("#0072b2", "#d55e00", "#009e73", "#cc79a7", "#999999")
    svg = _svg_start(width, height, physical_width_mm=190)
    for tick in range(5):
        value = maximum * tick / 4
        x = left + tick * (right - left) / 4
        svg.append(f'<line class="grid" x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{bottom}"/>')
        svg.append(_svg_text(x, top - 12, f"{value:.2g}", size=13))
    svg.extend([
        f'<line class="axis" x1="{left}" y1="{bottom}" x2="{right}" y2="{bottom}"/>',
    ])
    for index, (label, detail, medians) in enumerate(bars):
        center_y = top + row_height * (index + 0.5)
        svg.append(_svg_text(left - 12, center_y - 2, label, size=13, anchor="end"))
        svg.append(_svg_text(left - 12, center_y + 14, detail, size=12, anchor="end"))
        x = left
        for phase_index, phase in enumerate(PHASES):
            segment_width = medians[phase] / maximum * (right - left)
            svg.append(
                f'<rect x="{x:.1f}" y="{center_y - 9:.1f}" width="{segment_width:.1f}" '
                f'height="18" fill="{colors[phase_index]}"/>'
            )
            x += segment_width
    svg.append(_svg_text((left + right) / 2, bottom + 28, "Median time (s)", size=15))
    for index, phase in enumerate(PHASES):
        x = left + (index % 2) * (right - left) / 2
        y = bottom + 58 + (index // 2) * 22
        svg.append(f'<rect x="{x}" y="{y - 9}" width="10" height="10" fill="{colors[index]}"/>')
        svg.append(_svg_text(x + 16, y, phase.replace("_", " "), anchor="start", size=13))
    svg.append("</svg>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(svg), encoding="utf-8")


def write_plots(rows, output_dir, timeout_s):
    """Write shared plots from all retained measured results."""
    plots = output_dir / "plots"
    _scatter_plot(rows, plots / "wall_time_by_size.svg", "instance_size", "Instance size", timeout_s)
    _phase_plot(rows, plots / "phase_breakdown.svg")
    _scatter_plot(rows, plots / "query_type_comparison.svg", "query_type", "Query type", timeout_s)
    _temporal_comparison_plot(rows, plots / "temporal_mode_comparison.svg")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input", type=Path, nargs="+", action="extend",
        help="results.jsonl files, zips, or directories of result folders; later runs take precedence per scenario",
    )
    parser.add_argument(
        "--manifest", type=Path, nargs="+", action="extend",
        help="one manifest for each file --input (result directories infer manifests from session metadata)",
    )
    parser.add_argument("--session", type=Path,
                        help="session_*.json for a single input (default: the one in the zip or next to results.jsonl)")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--timeout-s", type=float, help="Timeout limit; defaults to the session's timeout_s")
    args = parser.parse_args(argv)

    if args.timeout_s is not None and args.timeout_s <= 0:
        parser.error("--timeout-s must be positive")
    if args.input:
        input_paths = args.input
        if args.manifest:
            file_inputs = [path for path in input_paths if not path.is_dir()]
            if len(args.manifest) == len(input_paths):
                manifest_paths = args.manifest
            elif len(args.manifest) == len(file_inputs):
                manifests = iter(args.manifest)
                manifest_paths = [
                    None if path.is_dir() else next(manifests)
                    for path in input_paths
                ]
            else:
                parser.error("Provide one --manifest for each file --input; result directories infer manifests from session metadata")
        else:
            manifest_paths = [
                PILOT_MANIFEST if path.name == PILOT_INPUT.name else
                DEFAULT_MANIFEST if path.name == DEFAULT_INPUT.name else
                None if path.is_dir() else DEFAULT_MANIFEST
                for path in input_paths
            ]
    else:
        if args.manifest:
            parser.error("--manifest requires at least one --input")
        input_paths, manifest_paths = DEFAULT_INPUTS, DEFAULT_MANIFESTS
    if args.session is not None and (
        len(input_paths) != 1 or input_paths[0].is_dir()
    ):
        parser.error("--session can only be used with a single file --input")
    try:
        input_specs = _expand_input_specs(input_paths, manifest_paths)
    except ValueError as error:
        parser.error(str(error))
    input_groups = [Path(path).resolve() for path in input_paths if Path(path).is_dir()]

    datasets = []
    for index, (input_path, manifest_path) in enumerate(input_specs):
        session_path = args.session if args.session is not None else None
        raw_rows, entries, session, manifest_info, read_errors = _read_inputs(
            input_path, manifest_path, session_path
        )
        session = session or {}
        timeout_s = args.timeout_s if args.timeout_s is not None else session.get("timeout_s")
        flat = flatten_rows(raw_rows, entries, timeout_s, session)
        report = sanity_check(raw_rows, flat, entries, session, manifest_info, timeout_s, read_errors)
        resolved_input = input_path.resolve()
        input_group = next(
            (group for group in input_groups if resolved_input.is_relative_to(group)),
            None,
        )
        datasets.append({
            "index": index,
            "input": input_path,
            "manifest": manifest_path,
            "session": session,
            "input_group": input_group,
            "rows": raw_rows,
            "flat": flat,
            "entries": entries,
            "sanity": report,
        })

    retained_rows = []
    retained_flat = []
    for dataset, keep in zip(datasets, _retained_row_indices(datasets)):
        dataset["retained_rows"] = len(keep)
        retained_rows.extend(dataset["rows"][index] for index in keep)
        retained_flat.extend(dataset["flat"][index] for index in keep)
    flat = retained_flat
    sanity = _combined_sanity(datasets, retained_rows, flat)
    if args.output_dir is not None:
        output_dir = args.output_dir
    elif args.input and len(input_paths) == 1 and input_paths[0].name == PILOT_INPUT.name:
        output_dir = PILOT_OUTPUT
    elif len(datasets) > 1:
        experiment_names = [
            re.sub(r"[^A-Za-z0-9_-]+", "_", path.stem).strip("_") or "experiment"
            for path in input_paths
        ]
        output_dir = ROOT / "analysis" / f"combined_{'_'.join(experiment_names)}"
    else:
        output_dir = DEFAULT_OUTPUT
    columns = [
        "run_id", "experiment_id", "repetition", "warmup", "outcome",
        "expected_result", "observed_result", "oracle_match", "process_status",
        "exit_code", "outer_wall_time_s", "wall_time_s", "time_limit_s",
        "baseline", "git_commit",
        "benchmark_family", "query_type", "temporal_mode", "instance_size_parameter",
        "instance_size", "benchmark_parameters", "players", "states", "edges",
        "total_profile_wall_time_s",
        *(f"phase_{phase}_s" for phase in PHASES),
    ]
    _write_csv(output_dir / "results.csv", flat, columns)
    measured = [row for row in flat if row["warmup"] is not True]
    write_summaries(measured, output_dir)
    write_plots(measured, output_dir, timeout_s)
    (output_dir / "sanity.json").write_text(json.dumps(sanity, indent=2) + "\n", encoding="utf-8")
    print(f"Processed {len(flat)} runs ({sanity['measured_rows']} measured) into {output_dir}")
    print("Outcomes: " + ", ".join(f"{key}={value}" for key, value in sanity["outcomes"].items()))
    for warning in sanity["warnings"]:
        print(f"warning: {warning}", file=sys.stderr)
    for error in sanity["errors"]:
        print(f"error: {error}", file=sys.stderr)
    return 0 if sanity["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
