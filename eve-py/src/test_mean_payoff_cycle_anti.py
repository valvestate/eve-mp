'Regression tests for the Brim-solver production integration: verifies\nmean_payoff.solve_e_nash_mp/solve_a_nash_mp still give the expected\nverdicts on the CYCLE-ANTI benchmarks now that punishment values are\ncomputed by mp_solver.exact_value.solve_mean_payoff_exact (exact Fraction,\nvia mp_solver.energy_games.eve_to_brim_owner) instead of the old\nmp_solver.value_iteration.solve_mp_game_exact (float, does not scale past\nCYCLE-ANTI(2)).'














import os
import unittest

import parsrml as game_spec
import ply.yacc as yacc

import mean_payoff as mp
from srml2lts import Arena2LTS
from srmlutil import updateLabM

EXPERIMENTS_DIR = os.path.join(os.path.dirname(__file__), "experiments")


def _reset_parsrml():
    game_spec.modules.clear()
    game_spec.environment.clear()
    game_spec.payoffs.clear()
    game_spec.propFormula.clear()
    game_spec.PFAlphabets.clear()
    game_spec.alphabets.clear()


def _load(rml_filename):
    _reset_parsrml()
    path = os.path.join(EXPERIMENTS_DIR, rml_filename)
    with open(path) as f:
        yacc.parse(f.read())
    M = Arena2LTS(game_spec.modules)
    updateLabM(M)
    return M


class TestCycleAnti2Regression(unittest.TestCase):
    'EVE-MP verification utilities.'


    def test_zero_0_e_nash_yes(self):
        lts = _load("cycle_anti_2.rml")
        self.assertTrue(mp.solve_e_nash_mp(lts))

    def test_zero_0_a_nash_no(self):
        lts = _load("cycle_anti_2.rml")
        self.assertFalse(mp.solve_a_nash_mp(lts))

    def test_perfect_e_nash_yes(self):
        lts = _load("cycle_anti_perfect_2.rml")
        self.assertTrue(mp.solve_e_nash_mp(lts))

    def test_perfect_a_nash_yes(self):
        lts = _load("cycle_anti_perfect_2.rml")
        self.assertTrue(mp.solve_a_nash_mp(lts))


class TestCycleAntiScalingEnash(unittest.TestCase):
    """Full E-Nash, GF zero_0, for n=2..5 -- the scaling range the old
    solver could not reach past n=2 (lcm(1..|V|) burn-in)."""

    EXPECTED = {2: True, 3: False, 4: True, 5: False}

    def test_e_nash_zero_0_scaling(self):
        for n, expected in self.EXPECTED.items():
            with self.subTest(n=n):
                lts = _load(f"cycle_anti_{n}.rml")
                result = mp.solve_e_nash_mp(lts)
                self.assertEqual(result, expected, f"n={n}: expected {expected}, got {result}")


class TestCycleAntiGroundTruthTable(unittest.TestCase):
    """The complete CYCLE-ANTI(n) ground-truth table, n=2..5:
    NON-EMPTINESS (solve_mp_nonemptiness, i.e. E-Nash with a tautological
    temporal property), E-Nash, and A-Nash, for both the GF zero_0 and GF
    perfect properties.

    NON-EMPTINESS is exactly what makes each odd n's A-Nash verdict
    vacuously True (no equilibrium exists at all, per Gutierrez et al.,
    "for all equilibria, phi holds" holds vacuously over an empty set)
    and each even n's A-Nash(zero_0) verdict a genuine, non-vacuous False
    -- so NONEMPTY[n] == A_NASH_ZERO[n] would be a red flag (it should be
    the *complement* of a genuine A-Nash(zero_0) failure only because
    zero_0 happens to fail on every non-empty CYCLE-ANTI instance here;
    A-Nash(perfect) being True for every n despite this same NONEMPTY
    split, vacuous for odd n and non-vacuous for even n, is the
    cross-check that these are two different reasons, not the same one).
    """

    # n -> (nonempty, e_nash_zero, a_nash_zero, e_nash_perfect, a_nash_perfect)
    EXPECTED = {
        2: (True, True, False, True, True),
        3: (False, False, True, False, True),
        4: (True, True, False, True, True),
        5: (False, False, True, False, True),
    }

    def test_ground_truth_table(self):
        for n, (nonempty, e_zero, a_zero, e_perfect, a_perfect) in self.EXPECTED.items():
            with self.subTest(n=n, property='NONEMPTY'):
                lts = _load(f"cycle_anti_{n}.rml")
                self.assertEqual(mp.solve_mp_nonemptiness(lts), nonempty, f"n={n} NONEMPTY")

            with self.subTest(n=n, property='zero_0'):
                lts = _load(f"cycle_anti_{n}.rml")
                self.assertEqual(mp.solve_e_nash_mp(lts), e_zero, f"n={n} E-Nash(zero_0)")
                lts = _load(f"cycle_anti_{n}.rml")
                self.assertEqual(mp.solve_a_nash_mp(lts), a_zero, f"n={n} A-Nash(zero_0)")

            with self.subTest(n=n, property='perfect'):
                lts = _load(f"cycle_anti_perfect_{n}.rml")
                self.assertEqual(mp.solve_e_nash_mp(lts), e_perfect, f"n={n} E-Nash(perfect)")
                lts = _load(f"cycle_anti_perfect_{n}.rml")
                self.assertEqual(mp.solve_a_nash_mp(lts), a_perfect, f"n={n} A-Nash(perfect)")

    def test_nonempty_iff_a_nash_zero_is_nonvacuous_false(self):
        """Cross-check tying NONEMPTY to A-Nash(zero_0)'s vacuous/genuine
        split: A-Nash(zero_0) is False exactly on the n's where an
        equilibrium exists (NONEMPTY True), and vacuously True exactly
        where none does (NONEMPTY False)."""
        for n, (nonempty, _e_zero, a_zero, _e_perfect, _a_perfect) in self.EXPECTED.items():
            with self.subTest(n=n):
                self.assertEqual(a_zero, not nonempty, f"n={n}: A-Nash(zero_0) should be NOT NONEMPTY")


if __name__ == '__main__':
    unittest.main()
