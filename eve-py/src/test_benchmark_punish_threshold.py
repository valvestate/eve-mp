"Regression tests for the PUNISH-THRESHOLD(d, delta) generator\n(benchmarks/punish_threshold.py) against its own independent analytic\noracle -- computed from the mathematical definition only (see that\nmodule's docstring), never by calling the solver.\n\nStructure:\n  TestPunishThresholdMath       -- pure-Python oracle/formula checks, no\n                                    SRML parsing or solver involved. Runs\n                                    for the full requested regression\n                                    range d in (2,3,4,5,8,16).\n  TestPunishThresholdSyntax     -- yacc.parse() only (lexer/grammar), no\n                                    Arena2LTS state-space construction.\n                                    Confirms the generator produces valid\n                                    SRML text at every requested d,\n                                    including d=8,16, without paying\n                                    Arena2LTS's cost (see below).\n  TestPunishThresholdFullPipeline -- full generator -> parser ->\n                                    Arena2LTS -> mean_payoff.py pipeline:\n                                    structural counts, exact punishment\n                                    values, NON-EMPTINESS, E-Nash/A-Nash.\n                                    Restricted to FULL_PIPELINE_DS (see\n                                    that constant's own comment for why)."






















































import contextlib
import io
import unittest
from fractions import Fraction

import parsrml as game_spec
import ply.yacc as yacc

import mean_payoff as mp
from srml2lts import Arena2LTS
from srmlutil import updateLabM

from benchmarks.punish_threshold import (
    DELTAS,
    L_of,
    analytic_oracle,
    expected_counts,
    expected_raw_edge_count,
    generate_srml,
    metadata,
    punishment_value,
    relation,
    target_payoff,
)

ALL_DS = (2, 3, 4, 5, 8, 16)

# See the module docstring for the srml2lts.py fix and its measured
# effect. d=2/d=3 both build in well under 20s now; widened here now that
# the fix landed. _load_text_cached below memoizes by (d, delta, query),
# so widening this tuple further is the only edit needed if desired.
FULL_PIPELINE_DS = (2, 3)


def _reset_parsrml():
    game_spec.modules.clear()
    game_spec.environment.clear()
    game_spec.payoffs.clear()
    game_spec.propFormula.clear()
    game_spec.PFAlphabets.clear()
    game_spec.alphabets.clear()


def _load_text(srml_text):
    _reset_parsrml()
    yacc.parse(srml_text)
    M = Arena2LTS(game_spec.modules)
    updateLabM(M)
    return M


# Arena2LTS's build cost (see module docstring) makes it essential that
# every test method sharing a given (d, delta, query) reuse ONE build
# rather than each independently re-parsing/re-building from scratch --
# unittest test methods are otherwise independent, so this module-level
# cache (keyed by (d, delta, query)) is what makes that sharing safe
# across TestCase instances/methods without relying on execution order.
#
# mean_payoff.find_punishment_values/solve_e_nash_mp/solve_a_nash_mp/
# solve_mp_nonemptiness all read game_spec.{modules,payoffs,propFormula,
# environment,...} -- module-level globals -- NOT anything embedded in
# the returned `lts` Graph object itself. Since _reset_parsrml() clears
# and yacc.parse() repopulates those SAME global lists on every build,
# simply caching `lts` objects would silently let a later build's
# globals leak onto an earlier, cached lts the next time it's reused
# (e.g. building (d,-1,"target") after (d,0,"target") is cached would
# leave game_spec.propFormula holding delta=-1's property when a later
# test pulls the delta=0 lts back out of the cache). So each cache entry
# also snapshots those globals and _load_text_cached restores them
# on every call, cached or not -- correctness, not just speed.
_lts_cache = {}
_globals_cache = {}

_GLOBAL_LIST_NAMES = ("modules", "environment", "payoffs", "propFormula", "PFAlphabets", "alphabets")


def _snapshot_globals():
    return {name: list(getattr(game_spec, name)) for name in _GLOBAL_LIST_NAMES}


def _restore_globals(snapshot):
    for name in _GLOBAL_LIST_NAMES:
        target = getattr(game_spec, name)
        target.clear()
        target.extend(snapshot[name])


def _load_text_cached(d, delta, query):
    key = (d, delta, query)
    if key not in _lts_cache:
        _lts_cache[key] = _load_text(generate_srml(d, delta, query))
        _globals_cache[key] = _snapshot_globals()
    else:
        _restore_globals(_globals_cache[key])
    return _lts_cache[key]


def _quiet(fn, *args):
    """mean_payoff.solve_e_nash_mp/solve_a_nash_mp call run_limavg_checker
    with quiet=False unconditionally, so every candidate profile's LTS
    edges get printed -- with this family's raw edge count (up to ~2000
    for d=2,3, see punish_threshold.py's module docstring) that dominates
    this suite's runtime. eve_mp.py's own -q flag works around the same
    thing the same way (contextlib.redirect_stdout), rather than
    threading a quiet= parameter through mean_payoff.py itself."""
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args)


class TestPunishThresholdMath(unittest.TestCase):
    """Pure-Python oracle/formula checks -- no SRML parsing or solver
    involved. Covers the full requested regression range."""

    def test_punishment_value_is_exact_fraction_d_over_2d_plus_1(self):
        for d in ALL_DS:
            with self.subTest(d=d):
                self.assertEqual(punishment_value(d), Fraction(d, 2 * d + 1))

    def test_target_payoff_is_exact_fraction(self):
        for d in ALL_DS:
            for delta in DELTAS:
                with self.subTest(d=d, delta=delta):
                    self.assertEqual(target_payoff(d, delta), Fraction(d + delta, 2 * d + 1))

    def test_target_payoff_minus_punishment_value_equals_delta_over_L(self):
        for d in ALL_DS:
            for delta in DELTAS:
                with self.subTest(d=d, delta=delta):
                    self.assertEqual(
                        target_payoff(d, delta) - punishment_value(d),
                        Fraction(delta, L_of(d)),
                    )

    def test_relation_matches_delta_sign_for_every_d(self):
        for d in ALL_DS:
            with self.subTest(d=d):
                self.assertEqual(relation(d, -1), "below")
                self.assertEqual(relation(d, 0), "equal")
                self.assertEqual(relation(d, 1), "above")

    def test_equality_case_is_a_true_fraction_equality_not_a_float_coincidence(self):
        'EVE-MP verification utilities.'




        for d in ALL_DS:
            with self.subTest(d=d):
                t = target_payoff(d, 0)
                v = punishment_value(d)
                self.assertEqual(t, v)
                self.assertEqual(t.denominator, L_of(d))
                # the denominator is odd (2d+1), hence not a power of two:
                # float(v) cannot exactly represent it, confirming this
                # equality is only trustworthy as an exact Fraction check.
                self.assertNotEqual(v.denominator & (v.denominator - 1), 0)

    def test_expected_denominators(self):
        for d, L in ((2, 5), (3, 7), (4, 9), (5, 11), (8, 17), (16, 33)):
            with self.subTest(d=d):
                self.assertEqual(L_of(d), L)
                self.assertEqual(punishment_value(d).denominator, L)

    def test_expected_state_and_semantic_edge_counts(self):
        for d in ALL_DS:
            with self.subTest(d=d):
                counts = expected_counts(d)
                self.assertEqual(counts["state_count"], 6 * d + 13)
                self.assertEqual(counts["semantic_edge_count"], 6 * d + 20)

    def test_oracle_key_regression_e_nash_target_delta_minus_one_vs_zero(self):
        'EVE-MP verification utilities.'

        self.assertFalse(analytic_oracle(-1)["e_nash_target"])
        self.assertTrue(analytic_oracle(0)["e_nash_target"])

    def test_oracle_table_matches_task_specification(self):
        self.assertEqual(
            analytic_oracle(-1),
            {
                "nonempty": True,
                "e_nash_target": False, "a_nash_target": False,
                "e_nash_avoid_target": True, "a_nash_avoid_target": True,
            },
        )
        self.assertEqual(
            analytic_oracle(0),
            {
                "nonempty": True,
                "e_nash_target": True, "a_nash_target": False,
                "e_nash_avoid_target": True, "a_nash_avoid_target": False,
            },
        )
        self.assertEqual(analytic_oracle(0), analytic_oracle(1))

    def test_metadata_contains_required_fields(self):
        for d in ALL_DS:
            for delta in DELTAS:
                with self.subTest(d=d, delta=delta):
                    m = metadata(d, delta)
                    for key in (
                        "family", "parameters", "L", "punishment_value", "target_payoff",
                        "relation", "expected_state_count", "expected_semantic_edge_count",
                        "expected_raw_edge_count", "expected_nonempty",
                        "expected_e_nash_target", "expected_a_nash_target",
                        "expected_e_nash_avoid_target", "expected_a_nash_avoid_target",
                    ):
                        self.assertIn(key, m, f"metadata({d},{delta}) missing {key!r}")
                    self.assertEqual(m["punishment_value"], str(Fraction(d, 2 * d + 1)))
                    self.assertEqual(m["target_payoff"], str(Fraction(d + delta, 2 * d + 1)))

    def test_generator_rejects_d_below_2(self):
        with self.assertRaises(ValueError):
            generate_srml(1, 0)

    def test_generator_rejects_unknown_delta(self):
        with self.assertRaises(ValueError):
            generate_srml(2, 2)

    def test_generator_rejects_unknown_query(self):
        with self.assertRaises(ValueError):
            generate_srml(2, 0, query="not_a_real_query")


class TestPunishThresholdSyntax(unittest.TestCase):
    """yacc.parse() only -- confirms the generator emits valid SRML for
    every requested d (including d=8,16), without Arena2LTS's expensive
    state-space construction (see module docstring)."""

    def test_parses_for_every_d_and_delta_and_query(self):
        for d in ALL_DS:
            for delta in DELTAS:
                for query in ("target", "avoid_target"):
                    with self.subTest(d=d, delta=delta, query=query):
                        text = generate_srml(d, delta, query)
                        _reset_parsrml()
                        yacc.parse(text)
                        self.assertEqual(len(game_spec.modules), 2, "expected P1, P2 modules")
                        self.assertTrue(game_spec.environment, "environment module not parsed")
                        self.assertTrue(game_spec.payoffs, "no payoffs parsed")
                        self.assertTrue(game_spec.propFormula, "no property formula parsed")


class TestPunishThresholdFullPipeline(unittest.TestCase):
    """Full generator -> parser -> Arena2LTS -> mean_payoff.py pipeline.
    See FULL_PIPELINE_DS's comment for why this is a subset of ALL_DS."""

    def test_state_count(self):
        for d in FULL_PIPELINE_DS:
            with self.subTest(d=d):
                counts = expected_counts(d)
                lts = _load_text_cached(d, 0, "target")
                self.assertEqual(len(lts.vs), counts["state_count"], f"d={d} |S|")

    def test_unique_transition_pair_count(self):
        for d in FULL_PIPELINE_DS:
            with self.subTest(d=d):
                counts = expected_counts(d)
                lts = _load_text_cached(d, 0, "target")
                unique_pairs = {(e.source, e.target) for e in lts.es}
                self.assertEqual(len(unique_pairs), counts["semantic_edge_count"], f"d={d} unique (src,tgt) pairs")

    def test_raw_edge_count_matches_multiplicity_formula(self):
        for d in FULL_PIPELINE_DS:
            with self.subTest(d=d):
                lts = _load_text_cached(d, 0, "target")
                self.assertEqual(len(lts.es), expected_raw_edge_count(d), f"d={d} raw |E|")

    def test_every_state_has_an_outgoing_edge(self):
        lts = _load_text_cached(FULL_PIPELINE_DS[0], 0, "target")
        for v in lts.vs:
            self.assertGreater(len(lts.incident(v, mode="out")), 0, f"state {v['label']} has no outgoing edge")

    def test_punishment_value_at_gadget_entry_states(self):
        'EVE-MP verification utilities.'










        for d in FULL_PIPELINE_DS:
            with self.subTest(d=d):
                lts = _load_text_cached(d, 0, "target")
                punishments = _quiet(mp.find_punishment_values, lts)
                self.assertIn("P1", punishments)
                self.assertIn("P2", punishments)
                # updateLabM (called by _load_text) replaces each vertex's
                # 'label' with ('M-<index>', [original props list]) -- see
                # srmlutil.py:updateLabM and mean_payoff.get_state_payoff's
                # own v["label"][~0] convention for reading the actual props
                # back out; a bare `"x1" in v["label"]` checks membership in
                # that 2-tuple itself (comparing "x1" against 'M-<index>' and
                # against the whole nested list, never True) rather than in
                # the props list nested at index -1.
                x1_ids = [v.index for v in lts.vs if v["label"] and "x1" in v["label"][~0]]
                x2_ids = [v.index for v in lts.vs if v["label"] and "x2" in v["label"][~0]]
                self.assertEqual(len(x1_ids), 1, "expected exactly one x1 state")
                self.assertEqual(len(x2_ids), 1, "expected exactly one x2 state")
                expected = Fraction(d, 2 * d + 1)
                self.assertEqual(punishments["P1"][x1_ids[0]], expected, f"d={d} P1 punishment value at x1")
                self.assertEqual(punishments["P2"][x2_ids[0]], expected, f"d={d} P2 punishment value at x2")

    def test_nonempty(self):
        for d in FULL_PIPELINE_DS:
            with self.subTest(d=d):
                lts = _load_text_cached(d, 0, "target")
                self.assertEqual(_quiet(mp.solve_mp_nonemptiness, lts), analytic_oracle(0)["nonempty"])

    def test_e_nash_and_a_nash_target_across_deltas(self):
        for d in FULL_PIPELINE_DS:
            for delta in DELTAS:
                oracle = analytic_oracle(delta)
                with self.subTest(d=d, delta=delta, check="e_nash_target"):
                    lts = _load_text_cached(d, delta, "target")
                    self.assertEqual(_quiet(mp.solve_e_nash_mp, lts), oracle["e_nash_target"])
                with self.subTest(d=d, delta=delta, check="a_nash_target"):
                    lts = _load_text_cached(d, delta, "target")
                    self.assertEqual(_quiet(mp.solve_a_nash_mp, lts), oracle["a_nash_target"])

    def test_e_nash_and_a_nash_avoid_target_across_deltas(self):
        for d in FULL_PIPELINE_DS:
            for delta in DELTAS:
                oracle = analytic_oracle(delta)
                with self.subTest(d=d, delta=delta, check="e_nash_avoid_target"):
                    lts = _load_text_cached(d, delta, "avoid_target")
                    self.assertEqual(_quiet(mp.solve_e_nash_mp, lts), oracle["e_nash_avoid_target"])
                with self.subTest(d=d, delta=delta, check="a_nash_avoid_target"):
                    lts = _load_text_cached(d, delta, "avoid_target")
                    self.assertEqual(_quiet(mp.solve_a_nash_mp, lts), oracle["a_nash_avoid_target"])


if __name__ == "__main__":
    unittest.main()
