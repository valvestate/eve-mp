"""An LTL checker failure on the E-Nash / A-Nash checking path must give an
error with no logical verdict, never YES/NO.

Faults are injected into the real checker subprocess through
fault_injection/sitecustomize.py (PYTHONPATH + EVE_MP_INJECT_CHECKER_FAULT),
so every layer runs unmodified: sweep.runner -> eve_mp.py -> mean_payoff ->
ltl_lim_avg_checker/main.py. Before the fix, every row below was recorded
as a successful verdict (E-Nash NO, A-Nash vacuous YES).

Run from eve-py/src.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import eve_mp
import mean_payoff
from sweep import runner

SRC_DIR = Path(__file__).resolve().parent
FAULT_INJECTION_DIR = str(SRC_DIR / "fault_injection")
CYCLE_ANTI_2 = "experiments/cycle_anti_2.rml"   # G F zero_0: E-Nash YES, A-Nash NO
CYCLE_ANTI_3 = "experiments/cycle_anti_3.rml"   # G F zero_0: E-Nash NO, A-Nash YES (vacuous)

FAULTS = {
    "translation": "LTL-to-NBW translation failed",
    "product": "product construction failed",
}


def _inject(mode):
    return mock.patch.dict(os.environ, {"PYTHONPATH": FAULT_INJECTION_DIR,
                                        "EVE_MP_INJECT_CHECKER_FAULT": mode, "PYTHONUTF8": "1"})


class TestRunnerRecordsInjectedFailuresAsErrors(unittest.TestCase):
    def _execute(self, query_type, expected, instance=CYCLE_ANTI_2):
        entry = {"experiment_id": f"inject_{query_type}", "instance_path": instance,
                 "query_type": query_type, "expected_result": expected, "temporal_mode": "ltl"}
        with tempfile.TemporaryDirectory() as out_dir:
            row = runner.execute_one(entry, False, 0, entry["experiment_id"], out_dir,
                                     timeout_s=120, quiet_solver=True)
            with open(os.path.join(out_dir, row["stdout_path"])) as f:
                stdout = f.read()
        return row, stdout

    def _assert_error_row(self, row, stdout, fault_text):
        self.assertEqual(row["process_status"], "error")
        self.assertEqual(row["exit_code"], 4)
        self.assertIsNone(row["observed_result"])
        self.assertIsNone(row["oracle_match"])
        self.assertIsNotNone(row["profiling_v1"])
        self.assertIsNone(row["profiling_v1"]["result"])
        self.assertEqual(row["profiling_v1"]["status"], "error")
        self.assertIn(fault_text, row["profiling_v1"]["error"])
        self.assertNotIn("E-Nash:", stdout)
        self.assertNotIn("A-Nash:", stdout)

    def test_e_nash(self):
        for mode, fault_text in FAULTS.items():
            with self.subTest(fault=mode), _inject(mode):
                row, stdout = self._execute("e_nash", True)
                self._assert_error_row(row, stdout, fault_text)

    def test_a_nash(self):
        for mode, fault_text in FAULTS.items():
            with self.subTest(fault=mode), _inject(mode):
                row, stdout = self._execute("a_nash", False)
                self._assert_error_row(row, stdout, fault_text)

    def test_genuine_unsat_and_no_verdicts_unaffected(self):
        cases = [("e_nash", CYCLE_ANTI_3, False, 1), ("a_nash", CYCLE_ANTI_2, False, 1),
                 ("e_nash", CYCLE_ANTI_2, True, 0)]
        for query_type, instance, expected, exit_code in cases:
            with self.subTest(query=query_type, instance=instance):
                row, _ = self._execute(query_type, expected, instance)
                self.assertEqual(row["process_status"], "success")
                self.assertEqual(row["exit_code"], exit_code)
                self.assertIs(row["observed_result"], expected)
                self.assertIs(row["oracle_match"], True)


class TestMainPyQeQa(unittest.TestCase):
    def test_injected_failure_exits_4_without_verdict(self):
        for prob in ("qe", "qa"):
            with self.subTest(prob=prob), _inject("translation"):
                proc = subprocess.run([sys.executable, "main.py", prob, CYCLE_ANTI_2], cwd=str(SRC_DIR),
                                      capture_output=True, text=True, timeout=120)
                self.assertEqual(proc.returncode, 4, proc.stderr[-2000:])
                self.assertNotIn("E-Nash:", proc.stdout)
                self.assertNotIn("A-Nash:", proc.stdout)


class TestParentRejectsExit1WithoutResultLine(unittest.TestCase):
    """A Python crash in the checker subprocess also exits 1; mean_payoff
    must not read that as UNSAT."""

    def test_crash_shaped_exit_1(self):
        lts = eve_mp.load_game(str(SRC_DIR / CYCLE_ANTI_2))
        crash = (1, "", "Traceback (most recent call last):\nMemoryError\n")
        for solver in (mean_payoff.solve_e_nash_mp, mean_payoff.solve_a_nash_mp):
            with self.subTest(solver=solver.__name__), \
                    mock.patch.object(mean_payoff, "run_limavg_checker", return_value=crash):
                with self.assertRaises(mean_payoff.CheckerSubprocessError):
                    solver(lts)

    def test_matching_result_line_is_accepted(self):
        verdict = mean_payoff._checker_verdict(1, "...\n-RESULT: UNSATISFIABLE\n", "", {},
                                               mean_payoff._LTL_RESULT_LINES)
        self.assertFalse(verdict)
        with self.assertRaises(mean_payoff.CheckerSubprocessError):
            mean_payoff._checker_verdict(0, "-RESULT: UNSATISFIABLE\n", "", {}, mean_payoff._LTL_RESULT_LINES)


if __name__ == "__main__":
    unittest.main()
