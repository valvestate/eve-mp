import contextlib
import csv
import hashlib
import io
import json
import re
import tempfile
import unittest
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from analyze_sweeps import (
    _baseline, _expand_input_specs, _outcome, _retained_row_indices,
    _phase_plot, _temporal_comparison_plot, flatten_rows, main, sanity_check,
)

PILOT_ZIP = Path(__file__).resolve().parent / "sample_data/pilot_001.zip"
RERUN_ZIP = Path(__file__).resolve().parent / "sample_data/final_temporal_ltl_service_8_8_rerun_001.zip"
COMMIT = "a" * 40


def _entry(eid, query="e_nash", size=2, expected=True):
    return {
        "experiment_id": eid, "benchmark_family": "CYCLE-ANTI", "query_type": query,
        "benchmark_parameters": {"n": size, "property": "p"}, "temporal_mode": "ltl",
        "expected_result": expected,
    }


def _row(eid, rep=0, warmup=False, observed=True, expected=True, code=None, wall=1.0, **extra):
    row = {
        "run_id": f"{eid}__{'warmup' if warmup else 'measured'}{rep}", "experiment_id": eid,
        "repetition": rep, "warmup": warmup, "expected_result": expected,
        "observed_result": observed, "oracle_match": expected == observed,
        "process_status": "success", "exit_code": code if code is not None else (0 if observed else 1),
        "outer_wall_time_s": wall,
        "profiling_v1": {"git_commit_full": COMMIT, "total_wall_time_s": wall * 0.9,
                         "phases_s": {"model_construction": wall * 0.5}},
    }
    row.update(extra)
    return row


def _timeout(eid, rep=0, expected=True):
    return _row(eid, rep, observed=None, expected=expected, code=-9, wall=10.2,
                process_status="timeout", oracle_match=None, profiling_v1=None)


class Fixture:
    """Writes a manifest, session and results.jsonl (plus a zip) into a temp dir."""

    def __init__(self, test, entries, rows, **session):
        self.dir = Path(tempfile.mkdtemp())
        test.addCleanup(lambda: __import__("shutil").rmtree(self.dir, ignore_errors=True))
        manifest = json.dumps({"manifest_id": "m1", "entries": entries}).encode()
        self.manifest = self.dir / "manifest.json"
        self.manifest.write_bytes(manifest)
        self.session = {
            "manifest_id": "m1", "manifest_sha256": hashlib.sha256(manifest).hexdigest(),
            "git_commit_full": COMMIT, "git_dirty": False, "timeout_s": 10.0,
            "measured_reps": 1, "warmup_reps": 0,
        }
        self.session.update({k: v for k, v in session.items()})
        self.session = {k: v for k, v in self.session.items() if v is not ...}
        text = "".join(json.dumps(r) + "\n" for r in rows)
        self.jsonl = self.dir / "results.jsonl"
        self.jsonl.write_text(text)
        (self.dir / "session_x.json").write_text(json.dumps(self.session))
        self.zip = self.dir / "run.zip"
        with zipfile.ZipFile(self.zip, "w") as z:
            z.writestr("run/results.jsonl", text)
            z.writestr("run/session_x.json", json.dumps(self.session))

    def run(self, source="jsonl", *extra):
        out = self.dir / f"out_{source}"
        path = self.jsonl if source == "jsonl" else self.zip
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = main(["--input", str(path), "--manifest", str(self.manifest), "--output-dir", str(out), *extra])
        return code, json.loads((out / "sanity.json").read_text()), out


def _csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


class OutcomeTests(unittest.TestCase):
    def test_baseline_names_are_short_and_declarative(self):
        self.assertEqual(
            _baseline("pilot_v1", COMMIT),
            "Pilot @ aaaaaaaaaaaa",
        )
        self.assertEqual(
            _baseline("final_cycle_core_v1", COMMIT),
            "Final cycle core @ aaaaaaaaaaaa",
        )
        self.assertEqual(
            _baseline("final_temporal_ltl_service_8_8_rerun_v1", COMMIT),
            "Final temporal LTL service 8-8 rerun @ aaaaaaaaaaaa",
        )

    def test_false_verdict_is_not_a_mismatch(self):
        self.assertEqual(_outcome(_row("e", observed=False, expected=False)), "false")

    def test_mismatch_no_oracle_timeout_error_are_distinct(self):
        self.assertEqual(_outcome(_row("e", observed=False, expected=True)), "mismatch")
        self.assertEqual(_outcome(_row("e", expected=None, oracle_match=None)), "no_oracle")
        self.assertEqual(_outcome(_timeout("e")), "timeout")
        self.assertEqual(_outcome(_row("e", process_status="error", observed=None)), "error")
        self.assertEqual(_outcome(_row("e", observed=None, oracle_match=None)), "error")

    def test_timeout_uses_manifest_metadata_without_profile(self):
        flat = flatten_rows([_timeout("e")], {"e": _entry("e", size=2)})
        self.assertEqual((flat[0]["benchmark_family"], flat[0]["instance_size"]), ("CYCLE-ANTI", 2))
        self.assertIsNone(flat[0]["wall_time_s"])
        self.assertEqual(flat[0]["outer_wall_time_s"], 10.2)


class ValidationTests(unittest.TestCase):
    def check(self, rows, entries=None, **session):
        fx = Fixture(self, entries or [_entry("e")], rows, **session)
        return fx.run()[:2]

    def errors(self, rows, **kw):
        code, sanity = self.check(rows, **kw)
        return code, " | ".join(sanity["errors"])

    def test_clean_with_valid_false_exit_code_1(self):
        code, sanity = self.check([_row("e", observed=False, expected=False)], entries=[_entry("e", expected=False)])
        self.assertEqual((code, sanity["errors"]), (0, []))
        self.assertEqual(sanity["outcomes"], {"false": 1})

    def test_missing_run_and_unknown_experiment(self):
        code, text = self.errors([_row("zzz")], entries=None)
        self.assertEqual(code, 1)
        self.assertIn("not in the manifest", text)
        self.assertIn("planned runs missing", text)

    def test_duplicate_configuration_key(self):
        dup = _row("e"); dup["run_id"] = "other"
        code, text = self.errors([_row("e"), dup])
        self.assertEqual(code, 1)
        self.assertIn("duplicate (experiment_id, repetition, warmup)", text)

    def test_repetition_completeness_and_unchecked_report(self):
        code, text = self.errors([_row("e", 0)], measured_reps=2)
        self.assertIn("planned runs missing", text)
        fx = Fixture(self, [_entry("e")], [_row("e")], measured_reps=..., warmup_reps=...)
        code, sanity, _ = fx.run()
        self.assertEqual(code, 0)
        self.assertTrue(sanity["repetition_check"].startswith("not checked"))
        self.assertTrue(any("not checked" in w for w in sanity["warnings"]))

    def test_unexpected_exit_codes(self):
        self.assertIn("unexpected exit_code 7", self.errors([_row("e", code=7)])[1])
        self.assertIn("disagrees with observed_result", self.errors([_row("e", code=1)])[1])

    def test_missing_verdict_and_oracle_inconsistency(self):
        self.assertIn("no observed_result", self.errors([_row("e", observed=None, oracle_match=None)])[1])
        self.assertIn("oracle_match", self.errors([_row("e", oracle_match=None)])[1])
        self.assertIn("oracle_match", self.errors([_row("e", observed=False, oracle_match=True)])[1])
        self.assertIn("oracle_match set without", self.errors([_row("e", expected=None, oracle_match=True)], entries=[{**_entry("e"), "expected_result": None}])[1])
        self.assertIn("expected_result differs from manifest", self.errors([_row("e", expected=False, observed=False)])[1])

    def test_profile_manifest_disagreement(self):
        row = _row("e")
        row["profiling_v1"]["benchmark_parameters"] = {"n": 9, "property": "p"}
        self.assertIn("profile benchmark_parameters", self.errors([row])[1])

    def test_unknown_timeout_limit(self):
        code, sanity = self.check([_timeout("e")], timeout_s=...)
        self.assertEqual(code, 1)
        self.assertTrue(any("Time limit unknown" in e for e in sanity["errors"]))
        code, sanity = self.check([_row("e")], timeout_s=...)
        self.assertEqual(code, 0)
        self.assertTrue(any("Time limit unknown" in w for w in sanity["warnings"]))

    def test_missing_provenance_and_mixed_baselines(self):
        code, text = self.errors([_row("e")], git_commit_full=...)
        self.assertIn("Missing provenance", text)
        other = _row("e", 1); other["profiling_v1"]["git_commit_full"] = "b" * 40
        self.assertIn("profile git commit differs", self.errors([_row("e", 0), other], measured_reps=2)[1])
        self.assertIn("sha256", self.errors([_row("e")], manifest_sha256="0" * 64)[1])


class SummaryTests(unittest.TestCase):
    def test_new_suite_replaces_older_sources_for_covered_game_families(self):
        old_entries = [
            _entry("old-cycle-small", size=2),
            _entry("old-cycle-extra", size=5),
            {
                "experiment_id": "old-robot", "benchmark_family": "ROBOT-CORRIDOR",
                "query_type": "e_nash", "benchmark_parameters": {"m": 2},
                "temporal_mode": "ltl", "expected_result": True,
            },
        ]
        suite_entries = [_entry("suite-cycle", size=2)]
        old_rows = [
            _row("old-cycle-small"),
            _row("old-cycle-extra"),
            _row("old-robot"),
        ]
        suite_rows = [_row("suite-cycle")]
        datasets = [
            {
                "index": 0, "input_group": None,
                "session": {"timestamp": "2026-09-20T05:55:36+00:00"},
                "rows": old_rows, "entries": {e["experiment_id"]: e for e in old_entries},
            },
            {
                "index": 1, "input_group": Path("/suite"),
                "session": {"timestamp": "2026-10-06T07:26:43+00:00"},
                "rows": suite_rows, "entries": {e["experiment_id"]: e for e in suite_entries},
            },
        ]
        self.assertEqual(_retained_row_indices(datasets), [[2], [0]])

    def test_result_directory_expands_in_session_timestamp_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifests = root / "eve-py/src/sweep/manifests"
            manifests.mkdir(parents=True)
            for manifest_id in ("older", "newer"):
                (manifests / f"{manifest_id}.json").write_text(json.dumps({
                    "manifest_id": manifest_id, "entries": [],
                }))
            result_dir = root / "results"
            expected = []
            for run_name, timestamp, manifest_id in (
                ("run_newer", "20261114T101327Z", "newer"),
                ("run_older", "20261006T072643Z", "older"),
            ):
                run_dir = result_dir / run_name
                run_dir.mkdir(parents=True)
                result = run_dir / "results.jsonl"
                result.write_text("")
                (run_dir / f"session_{timestamp}.json").write_text(json.dumps({
                    "manifest_id": manifest_id,
                }))
                expected.append((timestamp, result, manifests / f"{manifest_id}.json"))
            with mock.patch("analyze_sweeps.ROOT", root):
                expanded = _expand_input_specs([result_dir], [None])
            self.assertEqual(expanded, [(result, manifest) for _, result, manifest in sorted(expected)])

    def test_latest_timestamp_replaces_the_same_scenario(self):
        earlier = Fixture(
            self, [_entry("earlier")], [_timeout("earlier")],
            timestamp="2026-10-01T00:00:00+00:00",
        )
        later = Fixture(
            self, [_entry("later")], [_row("later", wall=2.0)],
            timestamp="2026-11-01T00:00:00+00:00",
        )
        out = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(out, ignore_errors=True))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = main([
                "--input", str(later.zip), str(earlier.zip),
                "--manifest", str(later.manifest), str(earlier.manifest),
                "--output-dir", str(out),
            ])
        sanity = json.loads((out / "sanity.json").read_text())
        results = _csv(out / "results.csv")
        self.assertEqual((code, sanity["errors"]), (0, []))
        self.assertEqual((sanity["rows"], sanity["outcomes"]), (1, {"true": 1}))
        self.assertEqual([row["experiment_id"] for row in results], ["later"])
        self.assertEqual([source["retained_rows"] for source in sanity["sources"]], [1, 0])

    def test_warmups_repetitions_and_configurations(self):
        entries = [_entry("small", size=2), _entry("big", size=4, expected=None)]
        big = dict(expected=None, oracle_match=None)
        rows = [
            _row("small", 0, warmup=True, wall=99.0), _row("big", 0, warmup=True, wall=99.0, **big),
            _row("small", 0, wall=1.0), _row("small", 1, wall=3.0), _row("small", 2, wall=2.0),
            _row("big", 0, wall=5.0, **big), _timeout("big", 1, expected=None),
            _row("big", 2, observed=False, wall=7.0, **big),
        ]
        for source in ("jsonl", "zip"):
            fx = Fixture(self, entries, rows, measured_reps=3, warmup_reps=1)
            code, sanity, out = fx.run(source)
            self.assertEqual((code, sanity["errors"]), (0, []), source)
            self.assertEqual((sanity["rows"], sanity["measured_rows"], sanity["warmup_rows"]), (8, 6, 2))
            raw = _csv(out / "results.csv")
            self.assertEqual(len(raw), 8)
            self.assertEqual(sum(r["warmup"] == "True" for r in raw), 2)
            timeout = next(r for r in raw if r["outcome"] == "timeout")
            self.assertEqual((timeout["wall_time_s"], timeout["outer_wall_time_s"]), ("", "10.2"))
            table = {r["benchmark_parameters"]: r for r in _csv(out / "summaries/solved_vs_timed_out_by_size.csv")}
            self.assertEqual(len(table), 2)
            small = table['{"n":2,"property":"p"}']
            self.assertEqual((small["completed"], small["total"], small["median_wall_time_s"], small["iqr_wall_time_s"]),
                             ("3", "3", "2.0", "1.0"))
            big = table['{"n":4,"property":"p"}']
            self.assertEqual((big["completed"], big["timed_out"], big["median_wall_time_s"]), ("2", "1", "6.0"))
            by_query = _csv(out / "summaries/outcomes_by_query_type.csv")
            self.assertEqual(by_query[0]["total"], "6")  # warmup excluded
            self.assertTrue((out / "plots/wall_time_by_size.svg").exists())

    def test_pilot_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(io.StringIO()):
                code = main(["--input", str(PILOT_ZIP), "--output-dir", tmp])
            sanity = json.loads((Path(tmp) / "sanity.json").read_text())
            self.assertEqual(code, 0, sanity["errors"])
            self.assertEqual(sanity["measured_rows"], 47)
            self.assertEqual(sanity["outcomes"], {"false": 13, "no_oracle": 1, "timeout": 6, "true": 27})

    def test_combined_archives_generate_shared_plots(self):
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(io.StringIO()):
                code = main([
                    "--input", str(PILOT_ZIP), str(RERUN_ZIP),
                    "--output-dir", tmp,
                ])
            sanity = json.loads((Path(tmp) / "sanity.json").read_text())
            self.assertEqual(code, 0, sanity["errors"])
            self.assertEqual(sanity["rows"], 52)
            for name in (
                "outcomes_by_benchmark_family.csv",
                "outcomes_by_query_type.csv",
                "outcomes_by_temporal_mode.csv",
                "correctness.csv",
                "solved_vs_timed_out_by_size.csv",
                "phase_breakdown.csv",
            ):
                summary_rows = _csv(Path(tmp) / "summaries" / name)
                labels = {row["baseline"] for row in summary_rows}
                self.assertEqual(len(labels), 2, name)
                self.assertTrue(all("@" in label for label in labels), (name, labels))
            query_rows = _csv(Path(tmp) / "summaries/outcomes_by_query_type.csv")
            self.assertEqual(sum(int(row["total"]) for row in query_rows), 52)
            for name in ("wall_time_by_size.svg", "phase_breakdown.svg", "query_type_comparison.svg"):
                self.assertTrue((Path(tmp) / "plots" / name).is_file(), name)
            scatter = (Path(tmp) / "plots/query_type_comparison.svg").read_text()
            for family in (
                "CHARGE-SHARE", "CYCLE-ANTI", "PUNISH-THRESHOLD",
                "ROBOT-CORRIDOR", "ROBOT-CORRIDOR-SERVICE",
            ):
                self.assertIn(f">{family}</text>", scatter)
            self.assertNotIn(">Pilot</text>", scatter)
            self.assertNotIn("LTL service rerun", scatter)
            self.assertIn(">A-Nash</text>", scatter)
            self.assertIn(">E-Nash</text>", scatter)
            self.assertIn(">Non-emptiness</text>", scatter)
            self.assertIn("120 s", scatter)
            self.assertIn("300 s", scatter)
            data_circles = [
                (float(x), float(y)) for x, y in re.findall(
                    r'<circle cx="([\d.]+)" cy="([\d.]+)" r="3.5"', scatter
                )
                if float(y) < 338
            ]
            self.assertTrue(data_circles)
            self.assertTrue(all(80 <= x <= 810 for x, _ in data_circles), data_circles)
            self.assertTrue(all(28 <= y <= 338 for _, y in data_circles), data_circles)
            timeout_points = [
                (float(x), float(y)) for x, y in re.findall(r'<path d="M([\d.]+),([\d.]+)', scatter)
            ]
            self.assertTrue(all(80 <= x <= 810 for x, _ in timeout_points), timeout_points)
            self.assertTrue(all(33 <= y <= 334 for _, y in timeout_points), timeout_points)
            footer_text_y = [
                float(y) for y in re.findall(
                    r'<text x="[^"]+" y="([\d.]+)"[^>]*>(?:▲ Timeout|(?:CHARGE-SHARE|CYCLE-ANTI|'
                    r'PUNISH-THRESHOLD|ROBOT-CORRIDOR(?:-SERVICE)?))',
                    scatter,
                )
            ]
            self.assertEqual(len(footer_text_y), 6, footer_text_y)
            self.assertEqual(len(set(footer_text_y)), 4, footer_text_y)
            phases = (Path(tmp) / "plots/phase_breakdown.svg").read_text()
            self.assertIn("ROBOT-CORRIDOR-SERVICE / e nash", phases)
            self.assertNotIn("git commit", phases)
            self.assertNotIn("pilot_v1", phases)


class TemporalPlotTests(unittest.TestCase):
    def test_matching_modes_preserve_timeouts_and_show_costly_checker_profiles(self):
        entries = {}
        rows = []
        for mode in ("ltl", "gr1"):
            for size, count in ((8, 8), (16, 1)):
                eid = f"service_{size}_{count}_{mode}"
                entries[eid] = {
                    "benchmark_family": "ROBOT-CORRIDOR-SERVICE",
                    "query_type": "e_nash", "temporal_mode": mode,
                    "benchmark_parameters": {"m": size, "a": count, "g": count},
                }
                for rep in range(5):
                    if mode == "ltl" and size == 8 and rep > 0:
                        row = _timeout(eid, rep)
                        row["outer_wall_time_s"] = 300.01
                        rows.append(row)
                        continue
                    checker_time = 245.0 if mode == "ltl" and size == 8 else 1.0
                    row = _row(eid, rep, wall=checker_time + size)
                    row["profiling_v1"]["phases_s"] = {
                        "model_construction": float(size), "checker_total": checker_time,
                    }
                    rows.append(row)
        flattened = flatten_rows(rows, entries, timeout_s=300.0,
                                 session={"manifest_id": "temporal", "git_commit_full": COMMIT})
        with tempfile.TemporaryDirectory() as tmp:
            comparison = Path(tmp) / "temporal.svg"
            phases = Path(tmp) / "phases.svg"
            _temporal_comparison_plot(flattened, comparison)
            _phase_plot(flattened, phases)
            comparison_root = ET.parse(comparison).getroot()
            ET.parse(phases)
            text = comparison.read_text(encoding="utf-8")
            self.assertIn("(8,8,8)", text)
            self.assertIn("(16,1,1)", text)
            self.assertIn("LTL: 1/5 completed", text)
            self.assertIn("GR(1): 5/5 completed", text)
            self.assertIn("300 s limit", text)
            namespace = {"svg": "http://www.w3.org/2000/svg"}
            self.assertEqual(len(comparison_root.findall("svg:path", namespace)), 4)
            phase_text = phases.read_text(encoding="utf-8")
            self.assertIn("m=8, a=8, g=8; 1/5 attempts profiled", phase_text)
            self.assertIn("m=8, a=8, g=8; 5/5 attempts profiled", phase_text)
            self.assertEqual(phase_text.count("m=16, a=1, g=1; 5/5 attempts profiled"), 2)

    def test_different_configurations_are_not_paired(self):
        rows = [
            {"benchmark_family": "ROBOT-CORRIDOR-SERVICE", "query_type": "e_nash",
             "temporal_mode": mode, "benchmark_parameters": json.dumps(parameters)}
            for mode, parameters in (
                ("ltl", {"m": 8, "a": 8, "g": 8}),
                ("gr1", {"m": 16, "a": 1, "g": 1}),
            )
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "temporal.svg"
            _temporal_comparison_plot(rows, path)
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
