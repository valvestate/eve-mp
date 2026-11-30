"""Regression tests for eve_mp.py (the dedicated EVE-MP CLI) and for the
main.py fix that wires up MP Non-Emptiness -- previously, `python main.py
n <mp game>` silently printed the arena size and returned with no verdict
at all, because main.py's `if mp_flag:` dispatch only handled q_flag 1/2
(E-Nash/A-Nash) and fell straight through to `return` for q_flag==4
(Non-Emptiness); see main.py's own "Previously missing" comment at that
fix.
"""
import subprocess
import sys
import unittest
from pathlib import Path

import eve_mp

SRC_DIR = Path(__file__).parent
MATCHING_PENNIES = str(SRC_DIR / "experiments" / "matching_pennies_payoff.rml")
CYCLE_ANTI_2 = str(SRC_DIR / "experiments" / "cycle_anti_2.rml")
LTL_GOAL_FILE = str(SRC_DIR / "experiments" / "gifford_enash2.rml")


class TestLoadGame(unittest.TestCase):
    def test_rejects_file_without_payoffs(self):
        with self.assertRaises(ValueError):
            eve_mp.load_game(LTL_GOAL_FILE)

    def test_loads_mean_payoff_file(self):
        lts = eve_mp.load_game(CYCLE_ANTI_2)
        self.assertEqual(lts.vcount(), 4)
        self.assertEqual(lts.ecount(), 16)


class TestRunVerdicts(unittest.TestCase):
    """Matching pennies has no pure-strategy Nash equilibrium (its only
    equilibrium is mixed, outside this framework's pure-deterministic-
    strategy scope) -- Non-Emptiness/E-Nash are False, A-Nash is
    vacuously True (same vacuous-truth pattern validated extensively for
    CYCLE-ANTI's odd-n case in test_mean_payoff_cycle_anti.py).
    CYCLE-ANTI(2) is the opposite case: an equilibrium exists."""

    def test_matching_pennies_has_no_pure_equilibrium(self):
        self.assertFalse(eve_mp.run("n", MATCHING_PENNIES, quiet=True))
        self.assertFalse(eve_mp.run("e", MATCHING_PENNIES, quiet=True))
        self.assertTrue(eve_mp.run("a", MATCHING_PENNIES, quiet=True))

    def test_cycle_anti_2_nonempty(self):
        self.assertTrue(eve_mp.run("n", CYCLE_ANTI_2, quiet=True))


class TestEveMpCliSubprocess(unittest.TestCase):
    """Exit codes and error handling, exercised through the real CLI
    entry point (argparse dispatch, error path)."""

    def _run(self, *args):
        return subprocess.run(
            [sys.executable, "eve_mp.py", *args],
            cwd=str(SRC_DIR), capture_output=True, text=True, timeout=60,
        )

    def test_exit_code_1_on_no_verdict(self):
        proc = self._run("n", MATCHING_PENNIES, "-q")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("Non-Emptiness: NO", proc.stdout)

    def test_exit_code_0_on_yes_verdict(self):
        proc = self._run("n", CYCLE_ANTI_2, "-q")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("Non-Emptiness: YES", proc.stdout)

    def test_exit_code_2_on_missing_payoffs_block(self):
        proc = self._run("e", LTL_GOAL_FILE, "-q")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("no `payoffs` block", proc.stderr)

    def test_quiet_suppresses_solver_chatter(self):
        quiet = self._run("n", CYCLE_ANTI_2, "-q")
        verbose = self._run("n", CYCLE_ANTI_2)
        self.assertLess(len(quiet.stdout.splitlines()), len(verbose.stdout.splitlines()))
        self.assertIn("Non-Emptiness: YES", quiet.stdout)
        self.assertIn("Non-Emptiness: YES", verbose.stdout)


class TestMainPyProblemExclusivity(unittest.TestCase):
    """e/a/n (LTL-goal/parity-game solver) and qe/qa/qn (mean-payoff
    solver, delegating to eve_mp.run) are mutually exclusive by file
    kind: each errors (exit 2) on the other kind's file, rather than
    e/a/n silently auto-dispatching to the mean-payoff solver for a
    `payoffs` file (the previous behaviour) or qn falling through with
    no verdict at all for a `payoffs` file (the bug this whole feature
    started from -- see git history / eve_mp.py's own tests for that).
    Exercised as subprocesses (main.py is a sys.argv-driven script, not
    an importable function with a clean signature)."""

    def _run(self, *args):
        return subprocess.run(
            [sys.executable, "main.py", *args],
            cwd=str(SRC_DIR), capture_output=True, text=True, timeout=60,
        )

    def test_qn_on_mp_game_prints_a_verdict(self):
        proc = self._run("qn", MATCHING_PENNIES)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("Non-Emptiness: NO", proc.stdout)

    def test_qn_on_mp_game_matches_eve_mp_py(self):
        proc = self._run("qn", CYCLE_ANTI_2)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("Non-Emptiness: YES", proc.stdout)

    def test_qe_and_qa_on_mp_game_work(self):
        proc_e = self._run("qe", MATCHING_PENNIES)
        self.assertIn("E-Nash: NO", proc_e.stdout)
        proc_a = self._run("qa", MATCHING_PENNIES)
        self.assertIn("A-Nash: YES", proc_a.stdout)

    def test_e_a_n_reject_mp_game(self):
        for prob in ("e", "a", "n"):
            with self.subTest(prob=prob):
                proc = self._run(prob, CYCLE_ANTI_2)
                self.assertEqual(proc.returncode, 2)
                self.assertIn("payoffs", proc.stdout)
                self.assertIn(f"q{prob}", proc.stdout)

    def test_qe_qa_qn_reject_ltl_goal_game(self):
        for prob in ("qe", "qa", "qn"):
            with self.subTest(prob=prob):
                proc = self._run(prob, LTL_GOAL_FILE)
                self.assertEqual(proc.returncode, 2)
                self.assertIn("no `payoffs` block", proc.stdout)

    def test_e_and_a_on_ltl_goal_game_still_work_unchanged(self):
        # Regression guard: the exclusivity check must not disturb the
        # pre-existing LTL-goal q_flag==1/2 dispatch -- confirmed by
        # checking execution reaches the normal LTL pipeline (never our
        # new mp_flag/payoffs error) rather than asserting a final
        # success banner: "e" on this file's own LTL pipeline calls out
        # to an external `pgsolver` binary this environment does not
        # have built (a pre-existing, unrelated environmental gap -- see
        # the README's config.sh/OPAM setup step), so it cannot reach a
                                                         
        proc_e = self._run("e", LTL_GOAL_FILE)
        self.assertNotIn("has a `payoffs` block", proc_e.stdout)
        self.assertIn("Checking E-Nash property formula", proc_e.stdout)

        proc_a = self._run("a", LTL_GOAL_FILE)
        self.assertNotIn("has a `payoffs` block", proc_a.stdout)
        self.assertIn(">>>", proc_a.stdout)

    def test_n_on_ltl_goal_game_still_works_unchanged(self):
        proc = self._run("n", LTL_GOAL_FILE)
        self.assertIn(">>>", proc.stdout)


if __name__ == "__main__":
    unittest.main()
