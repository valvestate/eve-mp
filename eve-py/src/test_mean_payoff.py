'Regression tests for the CYCLE-ANTI Bug A / Bug B fixes in mean_payoff.py.\n\nBug A: mean_payoff.get_valuation_from_label mis-parsed the post-updateLabM\nstate label shape, so convert_gz_to_qks\'s "logical_formulas" field came\nback [] for every state regardless of the real game -- the E-/A-Nash\nchecker could never see any atomic proposition.'


















import itertools
import unittest
from fractions import Fraction

import parsrml as game_spec  # inserts the vendored ply/ onto sys.path as a side effect
import ply.yacc as yacc

import mean_payoff as mp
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


# ---------------------------------------------------------------------------
# format_threshold_exact: exact rational threshold formatting
# ---------------------------------------------------------------------------

class TestFormatThresholdExact(unittest.TestCase):
    """format_threshold_exact must render every Fraction exactly (no
    NotImplementedError, no float narrowing), matching str(Fraction)
    verbatim -- see ltl_lim_avg_checker/core/test_ltllim_parser_rational.py
    for the matching consumer-side round-trip through the checker's own
    grammar."""

    def test_integral_values_render_as_plain_integers(self):
        self.assertEqual(mp.format_threshold_exact(Fraction(2, 1)), "2")
        self.assertEqual(mp.format_threshold_exact(Fraction(0, 1)), "0")
        self.assertEqual(mp.format_threshold_exact(Fraction(-5, 1)), "-5")

    def test_non_integral_values_render_as_p_over_q(self):
        self.assertEqual(mp.format_threshold_exact(Fraction(1, 2)), "1/2")
        self.assertEqual(mp.format_threshold_exact(Fraction(-3, 4)), "-3/4")
        self.assertEqual(mp.format_threshold_exact(Fraction(1, 3)), "1/3")

    def test_output_is_never_a_float_literal(self):
        # No trailing ".0"/decimal point anywhere -- this must be a p/q
        # or plain-integer literal, never something float()-shaped.
        for value in (Fraction(1, 2), Fraction(-3, 4), Fraction(2, 1), Fraction(1, 3)):
            with self.subTest(value=value):
                self.assertNotIn(".", mp.format_threshold_exact(value))

    def test_no_longer_raises_on_non_integral_values(self):
        # Historical behaviour (before the checker's grammar supported
        # p/q literals): this raised NotImplementedError. The checker
        # now parses "1/2" etc. exactly (see
        # ltl_lim_avg_checker/core/ltllim_parser.py's RATIONAL token), so
        # there is nothing left to guard against here.
        try:
            mp.format_threshold_exact(Fraction(1, 2))
        except NotImplementedError:
            self.fail("format_threshold_exact should no longer raise for non-integral Fractions")


# ---------------------------------------------------------------------------
# Bug A: get_valuation_from_label
# ---------------------------------------------------------------------------

class TestGetValuationFromLabel(unittest.TestCase):

    def test_post_updatelabm_one_true(self):
        label = ('M-0', ['p'])
        self.assertEqual(mp.get_valuation_from_label(label), ['p'])

    def test_post_updatelabm_one_false_among_others(self):
        # 'q' is false (absent from the true-vars list); only 'p' is true.
        label = ('M-0', ['p'])
        result = mp.get_valuation_from_label(label)
        self.assertIn('p', result)
        self.assertNotIn('q', result)

    def test_post_updatelabm_multiple_true(self):
        label = ('M-3', ['diff_0', 'diff_1', 'zero_0', 'perfect'])
        self.assertEqual(
            mp.get_valuation_from_label(label),
            sorted(['diff_0', 'diff_1', 'zero_0', 'perfect']),
        )

    def test_post_updatelabm_none_true(self):
        # srmlutil.getValuation returns None, not [], when no var is true;
        # updateLabM then wraps it as (name, None).
        label = ('M-0', None)
        self.assertEqual(mp.get_valuation_from_label(label), [])

    def test_pre_updatelabm_flat_list(self):
        # Arena2Kripke/Arena2LTS vertices before updateLabM runs, and
        # hand-built test graphs (mp_solver/test_value_iteration.py), use a
        # bare list of true proposition names with no name/tuple wrapper.
        self.assertEqual(mp.get_valuation_from_label(['p', 's0']), ['p', 's0'])

    def test_bare_string_single_true(self):
        self.assertEqual(mp.get_valuation_from_label('p'), ['p'])

    def test_frozenset_label(self):
        self.assertEqual(mp.get_valuation_from_label(frozenset({'p', 'q'})), ['p', 'q'])

    def test_none_label_is_empty_valuation(self):
        self.assertEqual(mp.get_valuation_from_label(None), [])

    def test_legacy_dict_string_entries(self):
        # No genuine producer of this shape was found anywhere in the
        # current repository (see the Bug A investigation report), but the
        # original function was clearly written to accept it, so it is
        # kept working defensively.
        label = ["{'p': True}", "{'q': False}"]
        self.assertEqual(mp.get_valuation_from_label(label), ['p'])

    def test_malformed_top_level_type_raises(self):
        with self.assertRaises(TypeError):
            mp.get_valuation_from_label(42)

    def test_malformed_item_type_raises(self):
        with self.assertRaises(TypeError):
            mp.get_valuation_from_label(['p', 7])

    def test_malformed_legacy_entry_raises_instead_of_swallowing(self):
        # Looks dict-shaped but isn't valid Python literal syntax -- must
        # fail loudly, not silently become "no propositions true".
        with self.assertRaises(ValueError):
            mp.get_valuation_from_label(["{'p': "])


# ---------------------------------------------------------------------------
# Bug A: integration -- an atomic proposition must survive into the QKS
# ---------------------------------------------------------------------------

_PROP_SURVIVES_SRML = """
module p0 controls choice_0
  init
  :: true ~> choice_0' := true;
  :: true ~> choice_0' := false;
  update
  :: true ~> choice_0' := true;
  :: true ~> choice_0' := false;
  goal
  :: true;

module environment controls flag,notflag
  init
  :: true ~> flag' := false, notflag' := true;
  update
  :: choice_0 ~> flag' := true, notflag' := false;
  :: !choice_0 ~> flag' := false, notflag' := true;

payoffs
:: (p0, flag, 2);
:: (p0, notflag, 0);

property
:: G F flag;
"""


class TestPropositionSurvivesIntoQKS(unittest.TestCase):

    def setUp(self):
        _parse(_PROP_SURVIVES_SRML)
        self.M = Arena2LTS(game_spec.modules)
        updateLabM(self.M)

    def test_flag_is_not_erased_from_every_state(self):
        qks = mp.convert_gz_to_qks(self.M, game_spec, game_spec.environment)
        all_formulas = qks["logical_formulas"].values()

        # The bug this guards against: every state serialised as [].
        self.assertTrue(
            any(formulas for formulas in all_formulas),
            "every state's logical_formulas came back empty -- 'flag' was erased",
        )

        flag_states = [s for s, props in qks["logical_formulas"].items() if 'flag' in props]
        notflag_states = [s for s, props in qks["logical_formulas"].items() if 'notflag' in props]
        self.assertTrue(flag_states, "'flag' should be true in at least one reachable state")
        self.assertTrue(notflag_states, "'notflag' should be true in at least one reachable state")
        # flag and notflag are complementary by construction; they must
        # never both be reported true (or both absent) in the same state.
        self.assertEqual(set(flag_states).intersection(notflag_states), set())

    def test_environment_controlled_props_are_declared_as_boolean_vars(self):
        # Found while validating the Bug A fix end-to-end: flag/notflag are
        # environment-controlled, and convert_gz_to_qks only ever declared
        # player-controlled variables in "boolean_vars" -- once
        # logical_formulas actually reports them (post-fix), the checker's
        # own QKS loader rejects the file as referencing an undeclared
        # variable unless the environment's vars are declared too.
        qks = mp.convert_gz_to_qks(self.M, game_spec, game_spec.environment)
        self.assertIn('flag', qks["boolean_vars"])
        self.assertIn('notflag', qks["boolean_vars"])

    def test_numeric_payoffs_still_match_the_propositions(self):
        qks = mp.convert_gz_to_qks(self.M, game_spec, game_spec.environment)
        for state, props in qks["logical_formulas"].items():
            payoff = qks["numeric_values"][state]["p0"]
            if 'flag' in props:
                self.assertEqual(payoff, 2)
            else:
                self.assertIn('notflag', props)
                self.assertEqual(payoff, 0)


# ---------------------------------------------------------------------------
# Bug B: create_player_game coalition-action gadget
# ---------------------------------------------------------------------------

def _coalition_srml(coalition_size):
    """k=coalition_size coalition players (p1..pk) plus one player under
    test (p0). p0's payoff is 2 iff choice_0 equals AND(choice_1..choice_k),
    else 0 -- an aggregate that only comes out right if every one of the
    2**k distinct coalition commitments is tracked exactly (a symmetric
    reward, e.g. plain equality with a single coalition var, would not
    catch a collision the way an AND-of-several-vars target does)."""
    lines = []
    for j in range(coalition_size + 1):
        lines.append(f"module p{j} controls choice_{j}")
        lines.append("  init")
        lines.append(f"  :: true ~> choice_{j}' := true;")
        lines.append(f"  :: true ~> choice_{j}' := false;")
        lines.append("  update")
        lines.append(f"  :: true ~> choice_{j}' := true;")
        lines.append(f"  :: true ~> choice_{j}' := false;")
        lines.append("  goal")
        lines.append("  :: true;")
        lines.append("")

    lines.append("module environment controls match,nomatch")
    lines.append("  init")
    lines.append("  :: true ~> match' := false, nomatch' := true;")
    lines.append("  update")
    for combo in itertools.product([True, False], repeat=coalition_size + 1):
        guard = " and ".join(
            (f"choice_{i}" if combo[i] else f"!choice_{i}") for i in range(coalition_size + 1)
        )
        coalition_and = all(combo[1:]) if coalition_size else True
        is_match = combo[0] == coalition_and
        lines.append(f"  :: {guard} ~> match' := {str(is_match).lower()}, nomatch' := {str(not is_match).lower()};")
    lines.append("")

    lines.append("payoffs")
    lines.append(":: (p0, match, 2);")
    lines.append(":: (p0, nomatch, 0);")
    lines.append("")
    lines.append("property")
    lines.append(":: G F match;")
    return "\n".join(lines)


class TestCreatePlayerGameCoalitionGadget(unittest.TestCase):

    def _build(self, coalition_size):
        _parse(_coalition_srml(coalition_size))
        M = Arena2LTS(game_spec.modules)
        updateLabM(M)
        g = mp.create_player_game(M, 'p0', {'choice_0'})
        return M, g

    def _check_coalition_size(self, k):
        M, g = self._build(k)

        state_vertices = [v for v in g.vs if v['type'] == 'state']
        intermediate_vertices = [v for v in g.vs if v['type'] == 'intermediate']

        # Every source state must offer exactly 2**k distinct coalition
        # commitments (one min-edge each) before p0's response is resolved.
        for sv in state_vertices:
            min_edges = g.es.select(_source=sv.index, label="min")
            self.assertEqual(
                len(min_edges), 2 ** k,
                f"state {sv['label']} should offer 2**{k}={2 ** k} distinct "
                f"coalition commitments, got {len(min_edges)}",
            )
            # ...and they must be 2**k *distinct* intermediate nodes, not
            # the same node reached repeatedly (the literal Bug B symptom).
            targets = {e.target for e in min_edges}
            self.assertEqual(len(targets), 2 ** k)

        # Every intermediate must offer exactly 2 max-edges (p0 responds
        # true/false), to two DIFFERENT targets (since match/nomatch always
        # flips with p0's own choice for a fixed coalition commitment) --
        # the literal counterexample to the old "max only ever reaches
        # wherever a true out-edge happened to point" behaviour.
        for iv in intermediate_vertices:
            max_edges = g.es.select(_source=iv.index, label="max")
            self.assertEqual(len(max_edges), 2, f"intermediate {iv['label']} should have exactly 2 max-edges")
            targets = {e.target for e in max_edges}
            self.assertEqual(len(targets), 2, f"intermediate {iv['label']}'s 2 responses must lead to different states")

        return M, g

    def test_coalition_size_1(self):
        self._check_coalition_size(1)

    def test_coalition_size_2(self):
        self._check_coalition_size(2)

    def test_coalition_size_3(self):
        self._check_coalition_size(3)

    def test_punishment_value_is_max_for_all_coalition_sizes(self):
        # In this fixture p0 always gets to see the coalition's committed
        # AND-value before responding (that's what the punishment-game
        # gadget models), so p0 can always match it and secure the max
        # payoff (2) regardless of what the coalition does -- for every
        # coalition size. Bug B made this crash outright for k>=2.
        #
        # k=3 is deliberately excluded here: solve_mp_game_exact's
        # periodicity-based value iteration burns in for lcm(1..n) rounds
        # where n is the *punishment-game's own* vertex count (18 for k=3
        # here), which is already ~1.2e7 -- a separate, pre-existing
        # scalability limitation of that solver (see the CYCLE-ANTI n>=3
                                                                    
        # test_coalition_size_3/test_no_crash_and_well_formed_for_all_coalition_sizes
        # above already exercise k=3's gadget structure, cheaply, without
        # invoking the solver.
        for k in (1, 2):
            with self.subTest(coalition_size=k):
                _, g = self._build(k)
                values = mp.solve_mean_payoff_game(g)
                self.assertTrue(values, "solver returned no values")
                for label, value in values.items():
                    self.assertAlmostEqual(value, 2.0, places=3, msg=f"{label} -> {value}")

    def test_no_crash_and_well_formed_for_all_coalition_sizes(self):
        for k in (1, 2, 3):
            with self.subTest(coalition_size=k):
                _, g = self._build(k)
                for v in g.vs:
                    out_edges = g.es.select(_source=v.index)
                    self.assertGreater(
                        len(out_edges), 0,
                        f"vertex {v['label']} (type={v['type']}) has no outgoing edges",
                    )


if __name__ == '__main__':
    unittest.main()
