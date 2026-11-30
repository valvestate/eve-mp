"""Regression tests for the RHS Boolean-formula evaluation fix in
srml2lts.Arena2LTS.

Root cause (see the RHS-evaluation call-site analysis in the validation
report): at the three points where an ALREADY-GUARD-SELECTED environment
update branch's right-hand-side formulas are evaluated (formerly lines 43,
73, 110), the code passed only the pre-round macro-state, dropping
`direction` (the players' just-completed, already-simultaneous joint
choice) -- even though `direction` was correctly merged in for selecting
*which* branch applies, two lines above each site. A formula such as
`same' := (cp <-> cq)` therefore silently evaluated as if cp/cq were both
absent (false), regardless of what was actually chosen.

The fix computes `merged = direction + state` once per site (reusing the
existing None-safe try/except already used for guard matching) and passes
`merged` to both envTransition (guard selection, unchanged behaviour) and
parse_rpn (RHS evaluation, the fix). Only the three ENVIRONMENT
update-evaluation sites were touched; the two PLAYER-module
update-evaluation sites (each player computing its own next value from
only the current macro-state) were deliberately left untouched, since a
player must not see any other player's simultaneous choice.

These tests distinguish the four cases the fix must get right without
overreaching, using minimal fixtures -- no CYCLE-ANTI files are read or
modified.
"""
import unittest

import parsrml as game_spec
import ply.yacc as yacc

from srml2lts import Arena2LTS
from srmlutil import updateLabM


def _reset_parsrml():
    game_spec.modules.clear()
    game_spec.environment.clear()
    game_spec.payoffs.clear()
    game_spec.propFormula.clear()
    game_spec.PFAlphabets.clear()
    game_spec.alphabets.clear()


def _parse(srml_text):
    _reset_parsrml()
    yacc.parse(srml_text)


def _build_lts():
    M = Arena2LTS(game_spec.modules)
    updateLabM(M)
    return M


def _label(v):
    return sorted(v['label'][1] or [])


# ---------------------------------------------------------------------------
# Case 3 (the core fix) + the explicit same'/notsame' reproducer, plus
# case 1 (old-state-only formula) and case 4 (cross-player-visibility canary)
# share one fixture: p/q are the two players, `same`/`notsame` are the
# environment's joint-choice-dependent props, `flip`/`notflip` are an
# old-state-only environment prop, and p's own update illegally references
# q's variable directly (case 4).
# ---------------------------------------------------------------------------
_JOINT_CHOICE_SRML = """
module p controls cp
  init
  :: true ~> cp' := true;
  :: true ~> cp' := false;
  update
  :: true ~> cp' := true;
  :: true ~> cp' := false;
  goal
  :: true;

module q controls cq
  init
  :: true ~> cq' := true;
  :: true ~> cq' := false;
  update
  :: true ~> cq' := true;
  :: true ~> cq' := false;
  goal
  :: true;

module environment controls same,notsame,flip,notflip
  init
  :: true ~> same' := false, notsame' := true, flip' := false, notflip' := true;
  update
  :: true ~> same' := (cp <-> cq), notsame' := !(cp <-> cq), flip' := !flip, notflip' := flip;
"""


class TestEnvironmentSeesCompletedJointChoice(unittest.TestCase):
    """Case 3: an environment RHS formula referencing player-controlled
    variables must see the players' actual, just-completed, joint choice --
    this is the `same' := (cp <-> cq)` reproducer, checked against all four
    cp/cq combinations."""

    def setUp(self):
        _parse(_JOINT_CHOICE_SRML)
        self.M = _build_lts()

    def test_all_four_cp_cq_combinations(self):
        checked = {(True, True): False, (True, False): False, (False, True): False, (False, False): False}
        for e in self.M.es:
            direction = e['direction'] or []
            cp = 'cp' in direction
            cq = 'cq' in direction
            tgt = _label(self.M.vs[e.target])
            expected = 'same' if cp == cq else 'notsame'
            self.assertIn(
                expected, tgt,
                f"direction cp={cp} cq={cq}: expected {expected!r} in target, got {tgt}",
            )
            self.assertNotIn('same' if expected == 'notsame' else 'notsame', tgt)
            checked[(cp, cq)] = True

        self.assertTrue(all(checked.values()), f"not all 4 combinations were exercised: {checked}")


class TestOldStateOnlyFormulaUnaffected(unittest.TestCase):
    """Case 1: an environment formula that references only another
    environment variable (no player variable at all) must keep working
    exactly as before -- direction has nothing to contribute here, and the
    fix must not disturb it."""

    def setUp(self):
        _parse(_JOINT_CHOICE_SRML)
        self.M = _build_lts()

    def test_flip_toggles_purely_from_previous_env_state(self):
        for e in self.M.es:
            src = _label(self.M.vs[e.source])
            tgt = _label(self.M.vs[e.target])
            src_flip = 'flip' in src
            tgt_flip = 'flip' in tgt
            tgt_notflip = 'notflip' in tgt
            # flip' := !flip -- depends only on the source state's own
            # flip value, never on direction, regardless of what cp/cq were.
            self.assertEqual(tgt_flip, not src_flip)
            self.assertEqual(tgt_notflip, src_flip)


_CANARY_SRML = """
module p controls cp
  init
  :: true ~> cp' := true;
  :: true ~> cp' := false;
  update
  :: true ~> cp' := cq;
  goal
  :: true;

module q controls cq
  init
  :: true ~> cq' := true;
  :: true ~> cq' := false;
  update
  :: true ~> cq' := true;
  :: true ~> cq' := false;
  goal
  :: true;

module environment controls same,notsame
  init
  :: true ~> same' := false, notsame' := true;
  update
  :: true ~> same' := (cp <-> cq), notsame' := !(cp <-> cq);
"""


class TestCrossPlayerVisibilityCanary(unittest.TestCase):
    'EVE-MP verification utilities.'










    def setUp(self):
        _parse(_CANARY_SRML)
        self.M = _build_lts()

    def test_cp_never_mirrors_cqs_simultaneous_choice(self):
        # Every edge's direction is p and q's SIMULTANEOUS choice for that
        # transition; if cp were leaking cq's value, direction would never
        # contain 'cp' whenever cq was true (cp would always equal cq,
        # i.e. cp true iff cq true) instead of cp being unconditionally
        # false as intended by srml2lts's architecture.
        saw_cq_true = False
        for e in self.M.es:
            direction = e['direction'] or []
            if 'cq' in direction:
                saw_cq_true = True
            self.assertNotIn(
                'cp', direction,
                "cp' := cq must never resolve to true -- q's variable is not "
                "part of the state a player's own update evaluates against",
            )
        self.assertTrue(saw_cq_true, "test fixture never exercised cq=true; canary would not have caught a leak")


# ---------------------------------------------------------------------------
# Case 2: a player's own update RHS is a formula (not a bare constant)
# over a variable it IS legally allowed to see -- an environment-controlled
# variable, part of the pre-round macro-state. This path (lines 64/99) was
# never buggy and is untouched by the fix; the test documents that it
# keeps working.
# ---------------------------------------------------------------------------
_OWN_UPDATE_FORMULA_SRML = """
module r controls cr
  init
  :: true ~> cr' := true;
  :: true ~> cr' := false;
  update
  :: true ~> cr' := !marker;
  goal
  :: true;

module environment controls marker,notmarker
  init
  :: true ~> marker' := false, notmarker' := true;
  update
  :: true ~> marker' := !marker, notmarker' := marker;
"""


class TestOwnUpdateFormulaOverLegallyVisibleVar(unittest.TestCase):

    def setUp(self):
        _parse(_OWN_UPDATE_FORMULA_SRML)
        self.M = _build_lts()

    def test_cr_is_negation_of_pre_round_marker(self):
        for e in self.M.es:
            src = _label(self.M.vs[e.source])
            direction = e['direction'] or []
            src_marker = 'marker' in src
            # cr' := !marker: cr should be true in `direction` iff marker
            # was NOT true in the source state.
            self.assertEqual('cr' in direction, not src_marker)


if __name__ == '__main__':
    unittest.main()
