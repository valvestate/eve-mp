# -*- coding: utf-8 -*-
'EVE-MP verification utilities.'








import subprocess
import sys
import unittest

from core.ltllim_parser import EnhancedLTLimProcessor, UnsupportedQuantitativeSpecificationError
from core.QuantitativeKripkeStructure import QuantitativeKripkeStructure
import main


def _example_qks() -> QuantitativeKripkeStructure:
    return main.create_example_qks()


class TestUnsupportedQuantitativeSyntaxRaisesExplicitly(unittest.TestCase):
    """In-process: EnhancedLTLimProcessor.complete_pipeline_with_product
    must raise, not return a truthy/falsy 'results' value a caller could
    mistake for SAT/UNSAT."""

    def setUp(self):
        self.processor = EnhancedLTLimProcessor(main.wslScriptPath, _example_qks())

    def test_strict_liminfavg_raises_not_sat_or_unsat(self):
        # The example's own text has op '>'; process_formula_negation's
        # truth-assignment detachment may fold this via De Morgan (e.g.
        # into an effective '<=' on the negated-truth branch) before
        # extract_supported_fragment ever sees it -- either spelling is
        # equally outside the exact non-strict '>=' fragment, so this
        # only asserts the exception fires and names "LimInfAvg(x)",
        # not the literal original substring.
        with self.assertRaises(UnsupportedQuantitativeSpecificationError) as ctx:
            self.processor.complete_pipeline_with_product("LimInfAvg(x) > 2.0")
        self.assertIn("LimInfAvg(x)", str(ctx.exception))

    def test_limsupavg_raises(self):
        with self.assertRaises(UnsupportedQuantitativeSpecificationError):
            self.processor.complete_pipeline_with_product("LimSupAvg(x) >= 2")

    def test_formula_with_no_quantitative_assertions_still_works_unaffected(self):
        # Control: a formula with NO LimInfAvg/LimSupAvg assertions at
        # all -- chi is always the trivial "true"/"T" empty conjunction,
        # so B1's check never has anything to reject -- must still return
                                                                         
        # have narrowed support for plain temporal/propositional formulas.
        results = self.processor.complete_pipeline_with_product("F p")
        self.assertIsNotNone(results)


class TestUnsupportedQuantitativeSyntaxCli(unittest.TestCase):
    """Through the real CLI entry point: exit code and printed message
    must clearly distinguish 'unsupported specification' from an ordinary
    SATISFIABLE (0) / UNSATISFIABLE (1) verdict."""

    def _run(self, *args):
        return subprocess.run(
            [sys.executable, "main.py", *args],
            cwd=".", capture_output=True, text=True, timeout=60,
        )

    def test_strict_inequality_cli_is_neither_sat_nor_unsat(self):
        proc = self._run("LimInfAvg(x) > 2.0", "--quiet")
        self.assertNotEqual(proc.returncode, 0)
        self.assertNotIn("RESULT: SATISFIABLE", proc.stdout)
        self.assertNotIn("RESULT: UNSATISFIABLE", proc.stdout)
        self.assertIn("unsupported quantitative specification", proc.stdout.lower())

    def test_help_no_longer_advertises_strict_inequality_example(self):
        proc = self._run("--help")
        self.assertNotIn('"LimInfAvg(x) > 2.0"', proc.stdout)


if __name__ == "__main__":
    unittest.main()
