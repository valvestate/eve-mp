# -*- coding: utf-8 -*-
"""A failed LTL-to-NBW translation or product construction is an
operational failure, never an UNSATISFIABLE verdict.

Before this fix, WSLSpotConverter.ltl_to_nbw returned {'success': False}
and build_product_for_disjunct returned None for such a disjunct;
complete_pipeline_with_product recorded it as 'no fair MSCCs', and
verify_single reported UNSATISFIABLE (exit 1) when no other disjunct was
satisfiable.

Run from eve-py/ltl_lim_avg_checker.
"""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import core.ltllim_parser as ltllim_parser
from core.ltllim_parser import (
    CheckerOperationalError, EnhancedLTLimProcessor, LTLTranslationError, ProductConstructionError,
)
import main

CHECKER_DIR = os.path.dirname(os.path.abspath(__file__))
SRC_DIR = os.path.normpath(os.path.join(CHECKER_DIR, "..", "src"))
FAULT_INJECTION_DIR = os.path.join(SRC_DIR, "fault_injection")


def _processor():
    return EnhancedLTLimProcessor(main.wslScriptPath, main.create_example_qks())


def setUpModule():
    # The checker writes automaton_*.hoa files into the working directory.
    global _OLD_CWD, _TMP
    _OLD_CWD, _TMP = os.getcwd(), tempfile.TemporaryDirectory()
    os.chdir(_TMP.name)


def tearDownModule():
    os.chdir(_OLD_CWD)
    _TMP.cleanup()


class TestPipelineRaisesOnOperationalFailure(unittest.TestCase):
    def test_translation_exception_raises(self):
        with mock.patch("core.spot_nbw.ltl_to_nbw_spot", side_effect=RuntimeError("spot exploded")):
            with self.assertRaises(LTLTranslationError) as ctx:
                _processor().complete_pipeline_with_product("q")
        self.assertIn("spot exploded", str(ctx.exception))

    def test_translation_failure_dict_raises(self):
        with mock.patch("core.spot_nbw.ltl_to_nbw_spot",
                        return_value={"success": False, "error": "bad formula", "translation_time": 0.0}):
            with self.assertRaises(LTLTranslationError):
                _processor().complete_pipeline_with_product("q")

    def test_product_failure_raises(self):
        with mock.patch.object(ltllim_parser.ProductAutomaton, "_build_product",
                               side_effect=RuntimeError("product exploded")):
            with self.assertRaises(ProductConstructionError) as ctx:
                _processor().complete_pipeline_with_product("q")
        self.assertIn("product exploded", str(ctx.exception))

    def test_both_are_operational_errors(self):
        self.assertTrue(issubclass(LTLTranslationError, CheckerOperationalError))
        self.assertTrue(issubclass(ProductConstructionError, CheckerOperationalError))


class TestVerifySingleExitCodes(unittest.TestCase):
    def test_translation_failure_exits_4(self):
        with mock.patch("core.spot_nbw.ltl_to_nbw_spot", side_effect=RuntimeError("spot exploded")):
            self.assertEqual(main.verify_single(_processor(), "q", quiet=True), 4)

    def test_product_failure_exits_4(self):
        with mock.patch.object(ltllim_parser.ProductAutomaton, "_build_product",
                               side_effect=RuntimeError("product exploded")):
            self.assertEqual(main.verify_single(_processor(), "q", quiet=True), 4)

    def test_genuine_unsat_still_exits_1(self):
        # Example QKS starts in s0 = {p}; verify_single(psi) asks for a run
        # of !psi, and "p || !p" has none.
        self.assertEqual(main.verify_single(_processor(), "p || !p", quiet=True), 1)

    def test_genuine_sat_still_exits_0(self):
        # !q holds at s0.
        self.assertEqual(main.verify_single(_processor(), "q", quiet=True), 0)


class TestCli(unittest.TestCase):
    def _run(self, *args, env_extra=None):
        env = dict(os.environ, PYTHONUTF8="1", **(env_extra or {}))
        # cwd must sit two levels below the repository root (the checker
        # finds the vendored ply via "../../"); eve-py/src is where
        # mean_payoff runs it, and its automaton_*.hoa output is gitignored.
        return subprocess.run([sys.executable, os.path.join(CHECKER_DIR, "main.py"), *args], cwd=SRC_DIR,
                              capture_output=True, text=True, timeout=120, env=env)

    def _assert_no_verdict(self, proc):
        self.assertNotIn("-RESULT:", proc.stdout)

    def test_injected_translation_failure_cli(self):
        proc = self._run("--quiet", "q", env_extra={
            "PYTHONPATH": FAULT_INJECTION_DIR, "EVE_MP_INJECT_CHECKER_FAULT": "translation"})
        self.assertEqual(proc.returncode, 4, proc.stderr)
        self._assert_no_verdict(proc)
        self.assertIn("translation failed", proc.stderr)

    def test_injected_product_failure_cli(self):
        proc = self._run("--quiet", "q", env_extra={
            "PYTHONPATH": FAULT_INJECTION_DIR, "EVE_MP_INJECT_CHECKER_FAULT": "product"})
        self.assertEqual(proc.returncode, 4, proc.stderr)
        self._assert_no_verdict(proc)
        self.assertIn("product construction failed", proc.stderr)

    def test_missing_qks_file_is_not_exit_1(self):
        proc = self._run("--qks-file", os.path.join(CHECKER_DIR, "no_such_qks.json"), "q")
        self.assertEqual(proc.returncode, 3)
        self._assert_no_verdict(proc)

    def test_uninjected_cli_unchanged(self):
        proc = self._run("--quiet", "p || !p")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("-RESULT: UNSATISFIABLE", proc.stdout)


if __name__ == "__main__":
    unittest.main()
