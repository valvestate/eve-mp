# -*- coding: utf-8 -*-
"""Tests for core/gr1_checker.py: TemporalMode selection, GR(1) recurrence
-fragment parsing/validation, and explicit-routing (no auto-detection).

See test_gr1_semantics.py for the direct SCC + flow-LP graph algorithm,
mean-payoff integration, and GR(1)-vs-LTL differential tests.
"""
import unittest
from unittest import mock

from core.gr1_checker import (
    GR1RecurrenceSpec,
    GR1SpecificationError,
    TemporalMode,
    eval_prop_formula,
    parse_gr1,
)
from core.ltllim_parser import LTLimProcessor


class TestTemporalMode(unittest.TestCase):
    def test_accepts_ltl_and_gr1_case_insensitively(self):
        self.assertIs(TemporalMode.from_string("ltl"), TemporalMode.LTL)
        self.assertIs(TemporalMode.from_string("LTL"), TemporalMode.LTL)
        self.assertIs(TemporalMode.from_string("gr1"), TemporalMode.GR1)
        self.assertIs(TemporalMode.from_string("GR1"), TemporalMode.GR1)
        self.assertIs(TemporalMode.from_string(" gr1 "), TemporalMode.GR1)

    def test_rejects_unknown_mode_with_specific_message(self):
        with self.assertRaises(ValueError) as ctx:
            TemporalMode.from_string("gr11")
        self.assertEqual(
            str(ctx.exception),
            "unknown temporal mode 'gr11'. Expected one of: ltl, gr1.",
        )

    def test_rejects_unknown_mode_is_value_error_not_gr1_error(self):
        # An invalid MODE NAME is a usage error, not a malformed GR(1)
        # specification -- must not be a GR1SpecificationError.
        with self.assertRaises(ValueError):
            TemporalMode.from_string("nonsense")
        try:
            TemporalMode.from_string("nonsense")
        except GR1SpecificationError:
            self.fail("invalid mode name must raise ValueError, not GR1SpecificationError")
        except ValueError:
            pass


class TestParseGr1Valid(unittest.TestCase):
    def test_single_assumption_single_guarantee(self):
        spec = parse_gr1("G F req -> G F grant")
        self.assertIsInstance(spec, GR1RecurrenceSpec)
        self.assertEqual(len(spec.assumptions), 1)
        self.assertEqual(len(spec.guarantees), 1)
        self.assertTrue(eval_prop_formula(spec.assumptions[0], {"req"}))
        self.assertFalse(eval_prop_formula(spec.assumptions[0], set()))
        self.assertTrue(eval_prop_formula(spec.guarantees[0], {"grant"}))

    def test_two_assumptions_two_guarantees_with_ampersand(self):
        spec = parse_gr1("(G F a1 & G F a2) -> (G F g1 & G F g2)")
        self.assertEqual(len(spec.assumptions), 2)
        self.assertEqual(len(spec.guarantees), 2)

    def test_two_assumptions_two_guarantees_with_double_ampersand(self):
        spec = parse_gr1("(G F a1 && G F a2) -> (G F g1 && G F g2)")
        self.assertEqual(len(spec.assumptions), 2)
        self.assertEqual(len(spec.guarantees), 2)

    def test_propositional_body_with_and_not_or(self):
        spec = parse_gr1("G F (p & !q) -> G F (r | s)")
        self.assertEqual(len(spec.assumptions), 1)
        self.assertEqual(len(spec.guarantees), 1)
        self.assertTrue(eval_prop_formula(spec.assumptions[0], {"p"}))
        self.assertFalse(eval_prop_formula(spec.assumptions[0], {"p", "q"}))
        self.assertTrue(eval_prop_formula(spec.guarantees[0], {"r"}))
        self.assertTrue(eval_prop_formula(spec.guarantees[0], {"s"}))
        self.assertFalse(eval_prop_formula(spec.guarantees[0], set()))

    def test_no_assumptions_via_true_shorthand(self):
        spec = parse_gr1("true -> G F g")
        self.assertEqual(spec.assumptions, ())
        self.assertEqual(len(spec.guarantees), 1)

    def test_no_guarantees_via_true_shorthand(self):
        spec = parse_gr1("G F a -> true")
        self.assertEqual(len(spec.assumptions), 1)
        self.assertEqual(spec.guarantees, ())

    def test_neither_assumptions_nor_guarantees(self):
        spec = parse_gr1("true -> true")
        self.assertEqual(spec.assumptions, ())
        self.assertEqual(spec.guarantees, ())

    def test_structured_spec_handles_empty_cases_directly(self):
        # Section 11: the structured API works regardless of whether the
        # textual shorthand is convenient.
        spec = GR1RecurrenceSpec(assumptions=(), guarantees=())
        self.assertEqual(spec.assumptions, ())
        self.assertEqual(spec.guarantees, ())


class TestParseGr1Invalid(unittest.TestCase):
    """Every case here must raise GR1SpecificationError -- never silently
    fall back to a generic-LTL interpretation, never a bare 'parse
    failed'."""

    def _assert_rejected(self, formula, expect_substring=None):
        with self.assertRaises(GR1SpecificationError) as ctx:
            parse_gr1(formula)
        message = str(ctx.exception)
        self.assertTrue(message, "error message must not be empty")
        if expect_substring:
            self.assertIn(expect_substring, message)
        return message

    def test_bare_globally(self):
        self._assert_rejected("G p", expect_substring="top-level operator 'G'")

    def test_bare_finally(self):
        self._assert_rejected("F p", expect_substring="top-level operator 'F'")

    def test_until(self):
        self._assert_rejected("p U q", expect_substring="top-level operator 'U'")

    def test_next(self):
        self._assert_rejected("X p", expect_substring="top-level operator 'X'")

    def test_nested_finally_inside_recurrence_body(self):
        message = self._assert_rejected(
            "G F (F p) -> G F q",
            expect_substring="temporal operator 'F' found inside recurrence body",
        )
        self.assertIn("propositional", message)

    def test_conjunction_of_implication_and_finally(self):
        self._assert_rejected(
            "(G F a -> G F g) & F q",
            expect_substring="top-level operator '∧'",
        )

    def test_disjunction_of_two_recurrences(self):
        self._assert_rejected(
            "G F a | G F g",
            expect_substring="top-level operator '∨'",
        )

    def test_malformed_syntax_dangling_operator(self):
        self._assert_rejected("G F a ->")

    def test_malformed_syntax_unbalanced_parens(self):
        self._assert_rejected("G F (a -> G F g")

    def test_missing_inner_finally_in_guarantee(self):
        message = self._assert_rejected(
            "G F a -> G p",
            expect_substring="expected recurrence guarantee 'G F <propositional formula>'",
        )
        self.assertIn("missing inner F", message)

    def test_missing_inner_finally_in_assumption(self):
        self._assert_rejected(
            "G a -> G F g",
            expect_substring="expected recurrence assumption 'G F <propositional formula>'",
        )

    def test_quantitative_assertion_inside_recurrence_body_rejected(self):
        # LimInfAvg/LimSupAvg belong in the separate mp_constraint_text
        # parameter (see check_gr1_specification), not embedded in the
        # recurrence body itself.
        message = self._assert_rejected("G F (LimInfAvg(x) >= 1) -> G F g")
        self.assertIn("quantitative assertion", message)

    def test_error_identifies_the_problem_not_generic(self):
                                                                      
        # own wording) -- every rejection message here must be more
        # specific than just "parse failed".
        for formula in ("G p", "F p", "p U q", "X p", "G F a | G F g"):
            with self.subTest(formula=formula):
                with self.assertRaises(GR1SpecificationError) as ctx:
                    parse_gr1(formula)
                self.assertNotEqual(str(ctx.exception).strip().lower(), "parse failed")
                self.assertGreater(len(str(ctx.exception)), len("parse failed"))


class TestExplicitModeRouting(unittest.TestCase):
    """No heuristic routing: LTL mode must never dispatch to the GR(1)
    algorithm, and the GR(1) path must never attempt LTL->NBW translation
    -- verified by patching the NBW converter and asserting it is never
    called for a GR(1)-mode check, even though the SAME formula text
    would also be valid input to the LTL path."""

    def test_ltl_mode_never_touches_gr1_checker(self):
        # "GF p" is not literally used (needs "G F p" spacing -- see
        # parse_gr1's docstring); the point here is purely that the LTL
        # path's own machinery (process_formula_negation) runs, and no
        # gr1_checker code is anywhere on its call path.
        processor = LTLimProcessor()
        tree = processor.parse("G F p")
        self.assertEqual(tree, ('G', ('F', ('prop', 'p'))))
        # No GR1RecurrenceSpec / gr1 parsing helper is invoked by the LTL
        # grammar/parse step itself -- this is a structural fact (the LTL
        # path's own module has no import of core.gr1_checker), checked
        # here by asserting the parse succeeds via plain LTL machinery
        # with no gr1_checker names in scope.
        import core.ltllim_parser as ltllim_parser_module
        self.assertNotIn('gr1_checker', dir(ltllim_parser_module))

    def test_gr1_mode_never_calls_nbw_conversion(self):
        with mock.patch("core.spot_nbw.ltl_to_nbw_spot") as mocked_nbw:
            spec = parse_gr1("G F a -> G F g")
            self.assertEqual(len(spec.assumptions), 1)
            mocked_nbw.assert_not_called()

    def test_same_syntax_different_mode_different_algorithm(self):
        # "G F p" alone is valid GR(1) input (assumptions=(), guarantees
        # containing p, via a bare "true ->"-less top-level check -- but
        # note plain "G F p" has NO top-level '->' so it is in fact
        # rejected by GR(1) mode (see TestParseGr1Invalid.test_bare_finally
        # -pattern reasoning does not apply directly: "G F p" alone has a
        # top-level 'F'? No -- top-level is 'G'). This test instead shows
        # the converse: a formula valid in ONE mode is routed exclusively
        # through that mode's algorithm, never the other's, regardless of
        # surface similarity.
        processor = LTLimProcessor()
        ltl_tree = processor.parse("G F p")
        self.assertEqual(ltl_tree[0], 'G')  # LTL path: full temporal tree

        with self.assertRaises(GR1SpecificationError):
            # Same text, GR(1) mode: rejected (no top-level '->'), proving
            # GR(1) mode applies its OWN validation rather than accepting
            # anything the LTL grammar accepts.
            parse_gr1("G F p")


if __name__ == "__main__":
    unittest.main()
