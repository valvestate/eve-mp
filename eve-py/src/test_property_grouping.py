"""The E-Nash property must keep the grouping the SRML parser gave it.

Two places used to lose it:
- mean_payoff._solve_mp_existence built `game_property + " && " + payoff
  constraints`, so a top-level `||` in the property bound looser than the
  appended `&&` (the checker's precedence), attaching the payoff
  constraints to the last disjunct only;
- parsrml's property serialization emitted unparenthesised infix text. The
  SRML grammar puts `and`/`or` at one left-associative level and `!` above
  `U`, while the temporal checker binds `&&` tighter than `||` and `->`
  tighter than `&&`, and `U` tighter than `!`, so the checker could regroup
  the property.

Verdicts below are analytic. CYCLE-ANTI(n) (benchmarks/cycle_anti.py)
starts in a state where zero_0 is false; an equilibrium exists iff n is
even; for n = 2 the equilibrium outcomes are exactly the paths on which
choice_0 != choice_1 from some point on, so the first move is free.

Run from eve-py/src.
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import eve_mp
import mean_payoff
import parsrml as game_spec
from benchmarks.cycle_anti import generate_srml

SRC_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SRC_DIR.parent / "ltl_lim_avg_checker"))
from core.ltllim_parser import LTLimProcessor  # noqa: E402


def _write_cycle_anti(directory, n, prop):
    text = generate_srml(n, "zero_0").replace(":: G F zero_0;", f":: {prop};")
    assert f":: {prop};" in text
    path = os.path.join(directory, f"cycle_anti_{n}_{abs(hash(prop))}.rml")
    with open(path, "w") as f:
        f.write(text)
    return path


def _serialize(prop):
    eve_mp._reset_parsrml()
    text = generate_srml(2, "zero_0").replace(":: G F zero_0;", f":: {prop};")
    # The SRML parser explicitly: ply.yacc.parse is whichever parser was built last.
    game_spec.parser.parse(text, lexer=game_spec.lexer)
    return "".join(game_spec.propFormula)


def _checker_parser():
    """LTLimProcessor builds its own PLY parser, which would replace the
    module-level ply.yacc.parse that eve_mp.load_game uses; restore it."""
    import ply.yacc as yacc
    saved = yacc.parse
    try:
        return LTLimProcessor()
    finally:
        yacc.parse = saved


class TestSerializationPreservesSourceGrouping(unittest.TestCase):
    CASES = {
        # source text: the grouping the SRML grammar produces
        "zero_0 or !zero_0": "(zero_0 || (! zero_0))",
        "true or zero_0 and zero_0": "((true || zero_0) && zero_0)",
        "zero_0 and zero_0 -> zero_0": "((zero_0 && zero_0) -> zero_0)",
        "!zero_0 U zero_0": "((! zero_0) U zero_0)",
        "X zero_0": "(X zero_0)",
        "G F zero_0": "([] (<> zero_0))",
    }

    def test_serialized_text(self):
        for source, expected in self.CASES.items():
            with self.subTest(source=source):
                self.assertEqual(_serialize(source), expected)

    def test_checker_reads_the_same_tree_as_explicit_parentheses(self):
        checker = _checker_parser()
        equivalents = {
            "true or zero_0 and zero_0": "(true or zero_0) and zero_0",
            "zero_0 and zero_0 -> zero_0": "(zero_0 and zero_0) -> zero_0",
            "!zero_0 U zero_0": "(!zero_0) U zero_0",
            "zero_0 or !zero_0": "(zero_0) or (!zero_0)",
        }
        for source, explicit in equivalents.items():
            with self.subTest(source=source):
                a = checker.parse(mean_payoff.to_ltllim_syntax(_serialize(source)))
                b = checker.parse(mean_payoff.to_ltllim_syntax(_serialize(explicit)))
                self.assertEqual(a, b)


class TestENashVerdicts(unittest.TestCase):
    """(n, property) -> (Non-Emptiness, E-Nash, A-Nash)."""

    CASES = [
        # The tautology: E-Nash must equal Non-Emptiness.
        (3, "zero_0 or !zero_0", (False, False, True)),
        (3, "!zero_0 or zero_0", (False, False, True)),
        (2, "zero_0 or !zero_0", (True, True, True)),
        (2, "!zero_0 or zero_0", (True, True, True)),
        (2, "(zero_0 or !zero_0)", (True, True, True)),
        # Mixed operators, read with the SRML grammar's grouping.
        (2, "true or zero_0 and zero_0", (True, False, False)),     # == zero_0, false initially
        (2, "(true or zero_0) and zero_0", (True, False, False)),
        (2, "true or (zero_0 and zero_0)", (True, True, True)),     # == true
        (2, "zero_0 and zero_0 -> zero_0", (True, True, True)),     # == true
    ]

    def test_verdicts(self):
        with tempfile.TemporaryDirectory() as d:
            for n, prop, expected in self.CASES:
                path = _write_cycle_anti(d, n, prop)
                with self.subTest(n=n, prop=prop):
                    got = tuple(eve_mp.run(p, path, quiet=True) for p in ("n", "e", "a"))
                    self.assertEqual(got, expected)


class TestTemporalPropertyThroughCli(unittest.TestCase):
    """CYCLE-ANTI(2): an equilibrium may start with choice_0 = false (X zero_0
    holds) or true (it fails), and may keep choice_0 = true forever, so
    F zero_0 fails on some equilibrium outcome."""

    CASES = [
        ("X zero_0", "e", 0, "E-Nash: YES"),
        ("X zero_0", "a", 1, "A-Nash: NO"),
        ("!zero_0 U zero_0", "e", 0, "E-Nash: YES"),   # grammar: (!zero_0) U zero_0 == F zero_0
        ("!zero_0 U zero_0", "a", 1, "A-Nash: NO"),
    ]

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            for prop, problem, exit_code, verdict in self.CASES:
                path = _write_cycle_anti(d, 2, prop)
                with self.subTest(prop=prop, problem=problem):
                    proc = subprocess.run([sys.executable, "eve_mp.py", problem, path, "-q"], cwd=str(SRC_DIR),
                                          capture_output=True, text=True, timeout=120)
                    self.assertEqual(proc.returncode, exit_code, proc.stderr[-2000:])
                    self.assertIn(verdict, proc.stdout)


if __name__ == "__main__":
    unittest.main()
