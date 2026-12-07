import ast
import itertools
import json
import os
import subprocess
import sys
import tempfile
import time
import warnings
from collections import defaultdict
from fractions import Fraction
from typing import Dict

from igraph import Graph

import mp_profiling
import parsrml as game_spec
from mp_solver.energy_games import eve_to_brim_owner
from mp_solver.exact_value import solve_mean_payoff_exact_scc
from srmlutil import productInit, getValuation

# mp_solver.value_iteration.solve_mp_game_exact (the old lcm(1..|V|)-bound,
# float-valued periodicity solver) is intentionally NOT imported here any
# more -- it does not scale past CYCLE-ANTI(2) and loses exactness via
# float division. It remains available, unmodified, purely as a
# differential-testing oracle on tiny games (see
# mp_solver/test_energy_games.py's TestDifferentialAgainstOldSolver and
# mp_solver/test_exact_value.py's equivalent) -- production code must not
# import or call it.


class CheckerSubprocessError(RuntimeError):
    """Raised when the ltl_lim_avg_checker subprocess (main.py) exits with
    a code other than 0 (SAT) or 1 (UNSAT) -- e.g. 2/3 from that CLI's own
    error convention, or any other nonzero code from an uncaught exception
    at that process's own top level (which Python reports as exit 1 too --
    see the caller sites below for why that ambiguity still can't be fully
    resolved by returncode alone, only narrowed). Never silently treated
    as "this z-vector doesn't satisfy the property" -- that conflation is
    exactly the bug this class exists to stop."""


def format_threshold_exact(value: Fraction) -> str:
    """Format an exact mean-payoff punishment value (a Fraction) for
    embedding as a LimInfAvg(...)>=... threshold literal in a formula
    string handed to ltl_lim_avg_checker.

    ltl_lim_avg_checker's threshold grammar now accepts exact p/q
    rational literals (LTLimProcessor's RATIONAL token, see
    ltl_lim_avg_checker/core/ltllim_parser.py) in addition to its
    original int/decimal syntax, and local_lp.py/flow_lp.py's chi-literal
    regexes parse them into fractions.Fraction rather than float -- so
    there is no longer a representable-threshold restriction here.
    str(Fraction) already produces exactly the right literal for every
    case: an integral Fraction (denominator==1) renders as a plain
    integer ("2"), matching the checker's original syntax unchanged; a
    non-integral one renders as "p/q" (e.g. "1/2", "-3/4"), which the
    checker now parses back into the identical Fraction (round-trip
    verified in ltl_lim_avg_checker/core/test_ltllim_parser_rational.py).
    No float conversion happens anywhere in this function.

    (The checker's own LP backends -- scipy.optimize.linprog -- still
    narrow to float64 at their own numerical-solve boundary, since that
    is a genuine requirement of that solver; see local_lp.py/flow_lp.py
    for exactly where and why. That is unrelated to and does not weaken
    this function's own exactness.)"""
    return str(value)


def to_ltllim_syntax(formula):
    """EVE's own infix formulas (parsrml's gf/pf rules) use '[]'/'<>' for
    G/F; ltl_lim_avg_checker's grammar has no tokens for either (and no
    'and'/'or' keywords either -- it only recognises '&&'/'||')."""
    return formula.replace('[]', 'G').replace('<>', 'F')


def solve_e_nash_mp(lts: Graph, profile: dict = None, witness: dict = None):
    if witness is None:
        return _solve_mp_existence(lts, to_ltllim_syntax(''.join(game_spec.propFormula)), profile=profile)
    return _solve_mp_existence(lts, to_ltllim_syntax(''.join(game_spec.propFormula)), profile=profile,
                               witness=witness, _query='e')


def solve_mp_nonemptiness(lts: Graph, profile: dict = None, witness: dict = None):
    """MP NON-EMPTINESS: does at least one Nash-equilibrium-consistent
    outcome exist at all, regardless of any temporal winning condition?

    Not a separate equilibrium algorithm: this is exactly the existing
    E-Nash mean-payoff existence procedure (_solve_mp_existence -- same
    punishment/z-vector/G[z]/checker pipeline as solve_e_nash_mp) with
    the temporal property replaced by the tautology "true". Every
    z-vector's G[z] is therefore accepted iff SOME fair path in it
    achieves that payoff vector, with no additional LTL constraint.

    This is also exactly the condition under which solve_a_nash_mp holds
    vacuously (Gutierrez et al.: "for all equilibria, phi holds" is
    vacuously true when the equilibrium set is empty) -- so
    solve_mp_nonemptiness(lts) is False precisely when every A-Nash query
    on lts is vacuously True regardless of phi.
    """
    if witness is None:
        return _solve_mp_existence(lts, "true", profile=profile)
    return _solve_mp_existence(lts, "true", profile=profile, witness=witness, _query='n')


def _solve_mp_existence(lts: Graph, game_property: str, profile: dict = None, witness: dict = None,
                        _query: str = None):
    """Shared existence-check pipeline behind solve_e_nash_mp (real
    game_property) and solve_mp_nonemptiness (game_property="true"): is
    there a z-vector whose G[z] has a fair path satisfying
    game_property AND every player's LimInfAvg >= its z-component?

    `profile`, if given a dict (see mp_profiling.new_profile), is
    updated in place with phase timings ('punishment_value',
    'z_security_gz', plus 'checker_total' from the checker subprocess,
    further broken out into profile['checker']'s
    checker_lp_time_s/checker_non_lp_time_s) and counters -- purely
    additive instrumentation, default None leaves this function's
    behavior/return value identical to before `profile` existed."""
    with mp_profiling.phase(profile, 'punishment_value'):
        punishments = find_punishment_values(lts)
    mp_profiling.bump(profile, 'punishment_value_calls', len(punishments))
    mp_profiling.bump(profile, 'distinct_punishment_value_queries', len(punishments))

    z_vectors = generate_z_vectors(punishments)
    mp_profiling.bump(profile, 'z_vectors_total', len(z_vectors))

    for z_vector in z_vectors:
        mp_profiling.bump(profile, 'z_vectors_tried')
        with mp_profiling.phase(profile, 'z_security_gz'):
            G_z = compute_G_z(lts, punishments, z_vector)
        lim_avg_properties = ' && '.join(
            f"LimInfAvg({player_name})>={format_threshold_exact(z_value)}" for player_name, z_value in z_vector.items()
        )
        # Group the whole property first: the checker's '||' binds looser
        # than '&&', so "a || b && LimInfAvg(...)" would attach the payoff
        # constraints to b alone.
        e_nash_property = f"({game_property}) && {lim_avg_properties}"
        print(f"\nChecking property: {e_nash_property}")
        with mp_profiling.phase(profile, 'model_construction'):
            qks = convert_gz_to_qks(G_z, game_spec, game_spec.environment)

        if not qks["states"]:
            print("  G_z is empty (no valid states satisfy the constraints). Skipping.")
            continue

        if not qks["init_state"]:
            print("  The game's actual initial state is not z-secure under this z_vector "
                  "(excluded from G_z). Skipping.")
            continue

        # ltl_lim_avg_checker internally negates whatever formula it's given
        # and reports SAT iff a fair run of THAT NEGATION exists -- i.e. it
        # decides validity (does the input hold on every path?), not plain
        # existential satisfiability (confirmed: checking "p" vs "!p" against
        # its own example structure gives different verdicts only once the
        # negation is applied correctly). Algorithm 2 in Gutierrez et al.,
        # "On Computational Tractability for Rational Verification" (IJCAI
        # 2019) needs "does SOME path in G[z] satisfy e_nash_property" --
        # existential. checker.verify(theta)=SAT iff exists path |= NOT
        # theta, so to test "exists path |= e_nash_property" we must hand
        # the checker its negation and read SAT as "yes, satisfiable".
        negated_formula = f"!({e_nash_property})"
        mp_profiling.set_formula_size(profile, negated_formula)
        wkw, wpath = _witness_request(witness)
        returncode, stdout, stderr = _checked_run(run_limavg_checker, qks, negated_formula, profile, 'ltl', **wkw)

        if stdout:
            print(stdout)
        if stderr:
            print(stderr, file=sys.stderr)

        if _checker_verdict(returncode, stdout, stderr, z_vector, _LTL_RESULT_LINES):
            print(f"  ✓ Property is SATISFIABLE for z_vector {z_vector}")
            _witness_collect(witness, wpath, _query, True, 'ltl', z_vector, punishments, lts, G_z, qks)
            return True
        _witness_discard(wpath)

    print(f"  ✗ Property is UNSATISFIABLE")
    _witness_none(witness, _query, False, 'ltl')
    return False


# Final '-RESULT:' line ltl_lim_avg_checker/main.py prints for each verdict
# exit code (verify_single / verify_gr1 / verify_gr1_violation).
_LTL_RESULT_LINES = {0: "-RESULT: SATISFIABLE", 1: "-RESULT: UNSATISFIABLE"}
_GR1_VIOLATE_RESULT_LINES = {0: "-RESULT: VIOLATED", 1: "-RESULT: NOT VIOLATED"}


def _checker_verdict(returncode, stdout, stderr, z_vector, result_lines):
    """True/False for a checker exit code of 0/1, raising
    CheckerSubprocessError otherwise. Exit 1 also counts only when the
    checker printed the matching '-RESULT:' line: a Python crash before
    the checker reaches a verdict exits 1 too, and must not read as UNSAT."""
    printed = [line.strip() for line in (stdout or "").splitlines() if line.strip().startswith("-RESULT:")]
    if returncode in result_lines and printed[-1:] == [result_lines[returncode]]:
        return returncode == 0
    raise CheckerSubprocessError(
        f"checker subprocess exited with code {returncode} and result line "
        f"{printed[-1] if printed else None!r} (expected 0/1 with {result_lines!r}) while "
        f"checking z_vector {z_vector!r} -- this is an error, not a real verdict; "
        f"stderr:\n{stderr}"
    )


def solve_a_nash_mp(lts: Graph, profile: dict = None, witness: dict = None):
    with mp_profiling.phase(profile, 'punishment_value'):
        punishments = find_punishment_values(lts)
    mp_profiling.bump(profile, 'punishment_value_calls', len(punishments))
    mp_profiling.bump(profile, 'distinct_punishment_value_queries', len(punishments))

    z_vectors = generate_z_vectors(punishments)
    mp_profiling.bump(profile, 'z_vectors_total', len(z_vectors))
    print(z_vectors)

    for z_vector in z_vectors:
        mp_profiling.bump(profile, 'z_vectors_tried')
        with mp_profiling.phase(profile, 'z_security_gz'):
            G_z = compute_G_z(lts, punishments, z_vector)
        game_property = to_ltllim_syntax(''.join(game_spec.propFormula))
        lim_avg_properties = ' && '.join(
            f"LimInfAvg({player_name})>={format_threshold_exact(z_value)}" for player_name, z_value in z_vector.items()
        )
        # A-Nash holds iff EVERY NE outcome satisfies game_property (Sec. 5
        # of the paper), i.e. iff no z-vector admits an NE-consistent path
        # (payoff >= z, per Theorem 4) that violates game_property. So the
        # counterexample to search for is (payoff achieved) AND NOT
        # (property) -- negating game_property, not lim_avg_properties
        # (the previous version negated the payoff part and left
        # game_property un-negated, matching neither A-Nash nor its
        # complement; flagged with a TODO by the original author below).
        negated_game_property = lim_avg_properties + ' && ' + f'!({game_property})'
        print(f"\nChecking a-nash property: {negated_game_property}")

        with mp_profiling.phase(profile, 'model_construction'):
            qks = convert_gz_to_qks(G_z, game_spec, game_spec.environment)

        if not qks["states"]:
            print("  G_z is empty (no valid states satisfy the constraints).")
            continue    # TODO: check this part? is it a counter example?

        if not qks["init_state"]:
            print("  The game's actual initial state is not z-secure under this z_vector "
                  "(excluded from G_z). Skipping.")
            continue

        # See the matching comment in solve_e_nash_mp: we want "does some
        # path in G_z satisfy negated_game_property" (a counterexample to
        # A-Nash), which is existential, so again hand the checker the
        # negation and read SAT as "yes, a counterexample exists".
        negated_formula = f"!({negated_game_property})"
        mp_profiling.set_formula_size(profile, negated_formula)
        wkw, wpath = _witness_request(witness)
        returncode, stdout, stderr = _checked_run(run_limavg_checker, qks, negated_formula, profile, 'ltl', **wkw)

        if stdout:
            print(stdout)
        if stderr:
            print(stderr, file=sys.stderr)

        if _checker_verdict(returncode, stdout, stderr, z_vector, _LTL_RESULT_LINES):
            print(f"  ✗ Property is UNSATISFIABLE")
            _witness_collect(witness, wpath, 'a', False, 'ltl', z_vector, punishments, lts, G_z, qks)
            return False
        _witness_discard(wpath)

    print(f"  ✓ all equilibrium are SATISFIABLE ")
    _witness_none(witness, 'a', True, 'ltl')
    return True


def find_punishment_values(lts: Graph) -> Dict[str, Dict[int, Fraction]]:
    """{player_name: {src_state_id: exact punishment value}}, src_state_id
    being the corresponding lts vertex's own .index (see create_player_game
    and solve_mean_payoff_game -- NOT a proposition label, since distinct
    lts states may legitimately share one)."""
    players = [(list(m[1])[0], m[2]) for m in game_spec.modules]
    zero_sum_turn_based_games = []

    punishments = dict()
    for name, owned_vars in players:
        g = create_player_game(lts, name, owned_vars)
        zero_sum_turn_based_games.append(g)

        print(f"{name}'s game is:")
        print(f"vs: {len(g.vs)}")
        print(f"es: {len(g.es)}")
        for v in g.vs:
            for e_index in g.incident(v, mode="out"):
                edge = g.es[e_index]
                e_source = g.vs[edge.source]
                e_target = g.vs[edge.target]
                print(
                    f"{e_source['label'], e_source['player']} -- (l={edge['label']}, {edge['weight']}) --> {e_target['label'], e_target['player']}"
                )

        values = solve_mean_payoff_game(g)
        punishments[name] = values

    return punishments


def generate_z_vectors(punishments):
    player_names = list(punishments.keys())
    all_punishment_values = []

    for player_name in player_names:
        vals = set(punishments[player_name].values())
        all_punishment_values.append(sorted(list(vals)))

    z_vectors = []
    for combo in itertools.product(*all_punishment_values):
        z_vector = {name: val for name, val in zip(player_names, combo)}
        z_vectors.append(z_vector)

    return z_vectors


def create_player_game(lts: Graph, player_name: str, player_vars: set):
    """Build player_name's two-player zero-sum punishment game from the
    real game arena `lts`: at each "state" vertex (MIN/player=0) the
    coalition -i commits to a joint action over its own variables first
    (a "min" edge, weight 0, to an "intermediate" vertex identified by that
    exact commitment); from that intermediate (MAX/player=1) player_name
    reacts with its own action (a "max" edge, weight v_payoff*2, to
    whichever `lts` state the FULL joint action -- coalition's committed
    vars plus player_name's chosen vars -- actually leads to).

    Both loops below iterate over every LTS state and, for that state,
    every joint action combination (coalition x player) that `lts` itself
    enumerates as real transitions -- so an intermediate is keyed by its
    exact coalition commitment (not a fragile positional index), and a max
    edge is only ever added for the specific `lts` transition matching that
    commitment plus the player's own action (not blanket-connected to every
    transition where the player's var happens to be true, which silently
    let MAX reach targets inconsistent with what the coalition had already
    committed to, and never let MAX choose "false" at all -- see the Bug B
    writeup in the CYCLE-ANTI validation report for how this was found).

    Every "state" vertex also carries 'src_state_id' = the corresponding
    lts vertex's own .index -- a guaranteed-unique, stable identifier back
    to the source LTS state, independent of that state's proposition
    label. Distinct lts states may legitimately carry identical labels
    (the same collision this construction used to be vulnerable to: it
    previously located both a state's own game-vertex and an out-edge's
    target game-vertex via g.vs.find(label=...), so two lts states sharing
    a label could resolve to the wrong vertex or to each other's vertex).
    Pass 1 below still adds exactly one state vertex per lts vertex, in
    lts.vs order, so a plain dict from src_state_id (= lts vertex index)
    to game vertex is enough for pass 2 to look up any state's own vertex
    or any out-edge's target vertex without ever touching a label.
    """
    g = Graph(directed=True)

    # Pass 1: create every "state" vertex up front, since pass 2 needs to
    # look up ANY lts state's game-vertex as a max-edge target, not just
    # the one currently being processed.
    for v in lts.vs:
        # player=0 (the MIN role in value_iteration.py's delta()/solve_energy_game()):
        # a "state" vertex is where the coalition -i commits to its joint
        # action first, adversarially, before player_name gets to react --
        # so it must be the minimiser, not the maximiser. Previously this
        # was player=1 (MAX) and intermediates were player=0 (MIN), which
        # was backwards: it let the coalition pick player_name's own response
        # and let player_name pick the coalition's action, silently solving
        # the wrong (nearly inverted) game.
        g.add_vertex(
            label=v["label"][~0], type="state", payoff=get_state_payoff(player_name, v), player=0,
            src_state_id=v.index,
        )

    state_vertex_by_src_id = {v['src_state_id']: v for v in g.vs if v['type'] == 'state'}

    player_vars_list = sorted(player_vars)

    # Pass 2: for each state, build the exact joint-action -> target map its
    # real out-edges encode, then create one intermediate per distinct
    # coalition commitment and, from it, one max edge per player action --
    # each resolved against that map, not merely "any edge with this var".
    for v in lts.vs:
        source = state_vertex_by_src_id[v.index]
        v_payoff = get_state_payoff(player_name, v)

        joint_action_to_target = {}
        coalition_vars = set()
        for edge_index in lts.incident(v, mode="out"):
            out_edge = lts.es[edge_index]
            true_vars = frozenset(var for var in (out_edge["direction"] or []) if var)
            target = source if out_edge.source == out_edge.target else state_vertex_by_src_id[out_edge.target]
            joint_action_to_target[true_vars] = target
            coalition_vars.update(var for var in true_vars if var not in player_vars)

        coalition_vars_list = sorted(coalition_vars)

        for combo in itertools.product([True, False], repeat=len(coalition_vars_list)):
            coalition_assignment = dict(zip(coalition_vars_list, combo))
            suffix = "_".join(f"{var}={str(val).lower()}" for var, val in coalition_assignment.items())
            full_node_name = f"s{v.index}_{suffix}" if suffix else f"s{v.index}_noop"

            try:
                intermediate_vertex = g.vs.find(label=[full_node_name])
            except ValueError:
                # player=1 (MAX role): player_name reacts here, after
                # the coalition's action is already committed -- see
                # the comment on the "state" vertex above.
                g.add_vertex(label=[full_node_name], type="intermediate", payoff=v_payoff, player=1)
                intermediate_vertex = g.vs.find(label=[full_node_name])

            g.add_edge(source=source, target=intermediate_vertex, label="min", weight=0)

            for player_combo in itertools.product([True, False], repeat=len(player_vars_list)):
                player_assignment = dict(zip(player_vars_list, player_combo))
                full_true_vars = frozenset(
                    var for var, val in {**coalition_assignment, **player_assignment}.items() if val
                )
                if full_true_vars not in joint_action_to_target:
                    raise AssertionError(
                        f"create_player_game({player_name!r}): state {v.index} has no lts "
                        f"transition for joint action {sorted(full_true_vars)} (coalition committed "
                        f"{coalition_assignment}, player_name chose {player_assignment}) -- lts does not "
                        f"enumerate every joint action from this state, which this construction assumes"
                    )
                target = joint_action_to_target[full_true_vars]
                # weight=v_payoff*2, not v_payoff: one real round of the
                # original game (visit v, accrue v_payoff once) is encoded
                # as *two* edges here (state->intermediate, then
                # intermediate->next state). solve_mp_game_exact reports the
                # mean payoff per edge traversed, so an uncompensated
                # v_payoff here would report exactly half the game's true
                # per-round rate (confirmed: was reporting 0.5 where the
                # hand-computed answer, and this fix, both give 1.0).
                g.add_edge(source=intermediate_vertex, target=target, label="max", weight=v_payoff * 2)

    return g


def get_state_payoff(player_name, v):
    v_payoff = None
    for payoff_spec in game_spec.payoffs:
        player = payoff_spec["module"]
        value = payoff_spec["value"]
        state = payoff_spec["state"]
        if player == player_name and state in v["label"][~0]:
            v_payoff = value
            break
    return v_payoff


def solve_mean_payoff_game(g: Graph) -> Dict[int, Fraction]:
    """Exact per-state punishment values for g (mean_payoff.create_player_game's
    output), via mp_solver.exact_value.solve_mean_payoff_exact (Brim et
    al.'s Algorithm 2). Returns {src_state_id: Fraction}, src_state_id
    being the corresponding lts vertex's own .index (see
    create_player_game) -- NOT a label, and NOT a float: every value here
    is an exact fractions.Fraction, propagated as such all the way through
    generate_z_vectors/compute_G_z (see format_threshold_exact for where
    that exactness necessarily ends, at the LTL+MP checker's own
    still-float threshold grammar).

    g's vertices are in EVE's convention (attribute 'player': 0 = MIN
    coalition, 1 = MAX deviator); eve_to_brim_owner flips this to Brim's
    own convention (attribute 'owner') before handing g to the exact
    solver -- see energy_games.py's module docstring for why the flip is
    owner = 1 - player, not owner = player.

    simple_solve_mp_game (raw fixed-point iteration) and
    solve_mp_game_faster (this codebase's energy-game solver) are both
    unsound; the previous production solver, solve_mp_game_exact (value
    iteration with periodicity extraction), was sound but does not scale
    past small games (its burn-in is bounded by lcm(1..|V|)) and returns
    float values -- see mp_solver/value_iteration.py's docstring. It
    remains available, unmodified, for tiny-game differential testing
    only (see mp_solver/test_exact_value.py).
    """
    brim_g = eve_to_brim_owner(g)  # also assigns g.vs['vid'] in place (idempotent)
    # Same values as solve_mean_payoff_exact, one SCC at a time (see its docstring).
    raw_values = solve_mean_payoff_exact_scc(brim_g)  # {vid: Fraction}

    game_values = {}
    for v in g.vs:
        if v["player"] == 0:  # state vertices only; intermediates (player==1) are internal
            game_values[v['src_state_id']] = raw_values[v['vid']]
    return game_values


def compute_G_z(g, punishments, z_vector):
    """An edge (v->w), i.e. a specific joint action at v, is z-secure iff
    no player has a unilateral, strictly profitable deviation available
    FROM it: for every player i and every one of v's OTHER outgoing edges
    that agrees with (v->w) on every OTHER player's committed action but
    differs in player i's own action alone (an alternative move a_i' with
    everyone else unchanged), that alternative's target must not give
    player i strictly more than z_i -- pun_i(tr(v,(a_{-i},a_i'))) <= z_i
    for every such a_i'. Equality is secure (strict '>' only). A state v
    is kept in G_z iff it has AT LEAST ONE secure outgoing edge -- v may
    have OTHER, insecure joint actions available too (e.g. a hypothetical
    "both players deviate" combination), but that does not make v itself
    unusable, only THAT specific action; only the secure edges survive
    into G_z, so a later fair-path search can only ever traverse
    deviation-proof transitions. A state with no branching at all (a
    single outgoing edge, or none of its edges have a same-other-
    component alternative to compare against) has nothing to violate and
    is trivially secure.

    This replaced an earlier, weaker per-STATE check (v wholesale excluded
    whenever ITS OWN fully-adversarial minimax value pun_i(v) exceeded
    z_i, later attempted as "exclude v if ANY of its actions has a
    profitable deviation" -- both wrong for the same underlying reason:
    neither distinguishes "v has no secure continuation at all" from "v
    has a secure continuation AND also some other, irrelevant insecure
    one". Both old checks coincide with this one on families whose
    punishment value is uniform across the whole graph (CYCLE-ANTI,
    ROBOT-CORRIDOR: only one z is ever tried, every state's value equals
    it, and there is only ever one real action per state) but are wrong
    wherever punishment values vary by region and a state has multiple
    joint actions available -- see PUNISH-THRESHOLD's d=2, delta=-1 case
    (and delta=0/+1's regression while fixing it) for concrete instances,
    and this fix's own regression tests.

    True same-action duplicates (raw parallel copies of the identical
    semantic edge -- see srml2lts.py's own docstring: variables
    irrelevant to a given transition still vary freely across raw copies)
    are already excluded above by the own_component equality check
    ("same action, not an alternative"); those compare a player's action
    against ITSELF and are correctly skipped regardless of target.

    A DISTINCT unilateral alternative that merely happens to land on the
    same target state as the edge being evaluated is NOT a duplicate --
    it is still a real, observable deviation available to player i, and
    that target's punishment value must still be compared against z_i
    like any other alternative. An earlier version of this function
    additionally skipped any alt_edge with `alt_edge.target ==
    edge.target`, reasoning that comparing a target's punishment value
    against itself could not be "a move to anywhere different" -- but the
    move that matters is the DEVIATION IN ACTION (own_component already
    differs, checked above), not the resulting state: two different
    joint actions from v can perfectly well lead to the same next state
    while still being two different available choices for player i, and
    skipping the comparison could leave an insecure edge (whose
    alternative's target punishment exceeds z_i) wrongly classified as
    secure. See this fix's own regression test
    (test_compute_gz_same_target_regression.py) for a concrete instance.
    """
    players = [(list(m[1])[0], m[2]) for m in game_spec.modules]

    def own_component(direction, player_vars):
        return frozenset(x for x in (direction or []) if x in player_vars)

    def other_component(direction, player_vars):
        return frozenset(x for x in (direction or []) if x not in player_vars)

    def edge_is_secure(edge, out_edges):
        for player_name, player_vars in players:
            if player_name not in z_vector:
                continue
            z_value = z_vector[player_name]
            pun_dict = punishments[player_name]
            edge_other = other_component(edge['direction'], player_vars)
            edge_own = own_component(edge['direction'], player_vars)
            for alt_edge in out_edges:
                if other_component(alt_edge['direction'], player_vars) != edge_other:
                    continue  # not a unilateral deviation by player_name
                if own_component(alt_edge['direction'], player_vars) == edge_own:
                    continue  # same action, not an alternative
                if get_punishment_value(alt_edge.target, pun_dict) > z_value:
                    return False
        return True

    secure_out = {}
    for v in g.vs:
        out_edges = [g.es[idx] for idx in g.incident(v, mode="out")]
        v_secure_edges = [e for e in out_edges if edge_is_secure(e, out_edges)]
        if v_secure_edges:
            secure_out[v.index] = v_secure_edges

    # Keep a state only while it has a secure edge INTO the kept set,
    # iterated to the greatest fixpoint. Without this, a state whose only
    # secure edges lead to dropped states stayed in G_z with no outgoing
    # edge at all (e.g. medium_access_21, z = (P1:0, P2:1): init's only
    # secure edge leads to a state with no secure edge), and the LTL+MP
    # checker's QKS loader rejected the structure ("State s0 has no
    # outgoing transitions") instead of the z-vector being skipped. Such a
    # state lies on no infinite path of G_z, so removing it changes no
    # answer; callers already skip z when init is not in G_z.
    valid_states = set(secure_out)
    changed = True
    while changed:
        changed = False
        for v in list(valid_states):
            if not any(e.target in valid_states for e in secure_out[v]):
                valid_states.discard(v)
                changed = True
    secure_edges = [e for v in sorted(valid_states) for e in secure_out[v]]

    G_z = Graph(directed=True)
    old_to_new_map = {}

    sorted_valid_states = sorted(list(valid_states))
    for new_index, old_index in enumerate(sorted_valid_states):
        old_vertex = g.vs[old_index]
        G_z.add_vertex(**old_vertex.attributes())
        old_to_new_map[old_index] = new_index

    edges_to_add = []
    edge_attributes = defaultdict(list)

    for edge in secure_edges:
        if edge.source in valid_states and edge.target in valid_states:
            new_source = old_to_new_map[edge.source]
            new_target = old_to_new_map[edge.target]
            edges_to_add.append((new_source, new_target))

            for attr_name, attr_val in edge.attributes().items():
                edge_attributes[attr_name].append(attr_val)

    if edges_to_add:
        G_z.add_edges(edges_to_add)
        for attr_name, values in edge_attributes.items():
            G_z.es[attr_name] = values

    return G_z


def get_punishment_value(state_id: int, punishment_dict: Dict[int, Fraction]):
    """punishment_dict[state_id] if present (an exact Fraction), else
    float('inf') as a "no punishment on record for this state" sentinel --
    this is a deliberate missing-value marker, not a real computed
    punishment, so it does not need to be a Fraction; comparing a real
    Fraction against float('inf') is always well-defined and always
    False/True as expected regardless."""
    return punishment_dict.get(state_id, float('inf'))


def run_limavg_checker(qks_dict, formula, quiet=True, metrics_out=None, witness_out=None):
    """`metrics_out`, if given a file path, is passed straight through as
    ltl_lim_avg_checker/main.py's own --metrics-out flag (see there) --
    default None omits the flag entirely, identical subprocess command
    to before this parameter existed."""
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(qks_dict, f, indent=2)
        qks_path = f.name

    tool_path = os.path.join(
        os.path.dirname(__file__),
        "..",
        "ltl_lim_avg_checker",
        "main.py"
    )
    tool_path = os.path.abspath(tool_path)

    cmd = [sys.executable, tool_path, "--qks-file", qks_path]
    if quiet:
        cmd.append("--quiet")
    if metrics_out:
        cmd += ["--metrics-out", metrics_out]
    if witness_out:
        cmd += ["--witness-out", witness_out]
    cmd.append(formula)

    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    out, err = proc.communicate()

    try:
        os.remove(qks_path)
    except:
        pass

    return proc.returncode, out, err


def run_limavg_checker_gr1(qks_dict, formula, mp_constraint=None, gr1_check="satisfy", quiet=True,
                            metrics_out=None, witness_out=None):
    """Same subprocess mechanism as run_limavg_checker, but dispatches
    ltl_lim_avg_checker/main.py's --temporal-mode gr1 path (direct SCC +
    flow-LP, core/gr1_checker.py) instead of its default generic-LTL
    path. `formula` must be a pure GR(1) recurrence-fragment implication
    (no LimInfAvg embedded in it -- exactly what ROBOT-CORRIDOR's own
    property text already is: its payoff condition is supplied
    separately, here as `mp_constraint`, in EITHER temporal mode).
    `gr1_check`: "satisfy" (is formula satisfiable -- E-Nash's question)
    or "violate" (is formula violated by some computation -- A-Nash's
    counterexample-search question; see check_gr1_violation's docstring
    for why this, not a negated formula string, is how GR(1) mode
    decides validity). `metrics_out`: same contract as
    run_limavg_checker's own parameter."""
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(qks_dict, f, indent=2)
        qks_path = f.name

    tool_path = os.path.join(
        os.path.dirname(__file__),
        "..",
        "ltl_lim_avg_checker",
        "main.py"
    )
    tool_path = os.path.abspath(tool_path)

    cmd = [
        sys.executable, tool_path, "--qks-file", qks_path,
        "--temporal-mode", "gr1", "--gr1-check", gr1_check,
    ]
    if mp_constraint:
        cmd += ["--mp-constraint", mp_constraint]
    if quiet:
        cmd.append("--quiet")
    if metrics_out:
        cmd += ["--metrics-out", metrics_out]
    if witness_out:
        cmd += ["--witness-out", witness_out]
    cmd.append(formula)

    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    out, err = proc.communicate()

    try:
        os.remove(qks_path)
    except:
        pass

    return proc.returncode, out, err


def _checked_run(checker_fn, qks, formula, profile, temporal_mode, **checker_kwargs):
    """Call checker_fn (run_limavg_checker or run_limavg_checker_gr1)
    with quiet=False, measuring its subprocess wall time and, if
    `profile` is given, also requesting its --metrics-out instrumentation
    (a throwaway tempfile, read back and deleted here -- same pattern
    run_limavg_checker already uses for the QKS tempfile) and folding
    both into `profile` via mp_profiling.merge_checker_metrics.
    `profile=None` (the default at every call site) skips the tempfile
    entirely and calls checker_fn exactly as before this helper existed."""
    if profile is None:
        return checker_fn(qks, formula, quiet=False, **checker_kwargs)

    fd, metrics_path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    t0 = time.perf_counter()
    try:
        returncode, stdout, stderr = checker_fn(
            qks, formula, quiet=False, metrics_out=metrics_path, **checker_kwargs
        )
    finally:
        wall = time.perf_counter() - t0

    child_metrics = {}
    metrics_read_ok = True
    try:
        with open(metrics_path) as f:
            child_metrics = json.load(f)
    except (OSError, ValueError) as e:
        # Genuinely unexpected (the checker subprocess should always have
        # written SOME JSON, even {}, to metrics_out -- see main.py's
        # verify_gr1/verify_gr1_violation/verify_single finally blocks) --
        # as opposed to a legitimate {} (e.g. a GR1SpecificationError meant
        # no check ever ran), which is not a read failure and must not be
        # conflated with one. mp_profiling.merge_checker_metrics never
        # guesses a checker_lp_time_s of 0.0 in either case -- it stays
        # None -- but only THIS case is worth surfacing to the caller.
        metrics_read_ok = False
        warnings.warn(
            f"mp_profiling: could not read checker instrumentation from "
            f"{metrics_path!r} ({e}); checker_lp_time_s/checker_non_lp_time_s "
            f"will be recorded as null for this call.",
            RuntimeWarning,
        )
    finally:
        try:
            os.remove(metrics_path)
        except OSError:
            pass

    mp_profiling.merge_checker_metrics(profile, wall, child_metrics, temporal_mode, metrics_read_ok=metrics_read_ok)
    return returncode, stdout, stderr


def _witness_request(witness):
    """Review item 11. ({}, None) when no witness was requested (the
    default), so the checker call is exactly the original one; otherwise a
    fresh temp path for the checker's --witness-out."""
    if witness is None:
        return {}, None
    fd, path = tempfile.mkstemp(suffix=".witness.json")
    os.close(fd)
    os.remove(path)  # the checker creates it only on a SAT/VIOLATED verdict
    return {"witness_out": path}, path


def _witness_discard(path):
    if path is not None:
        try:
            os.remove(path)
        except OSError:
            pass


def _witness_collect(witness, path, query, verdict, temporal_mode, z_vector, punishments, lts, G_z, qks):
    if witness is None:
        return
    import witness_export
    try:
        witness.update(witness_export.build_record(
            checker_witness_path=path, query=query, verdict=verdict, temporal_mode=temporal_mode,
            z_vector=z_vector, punishments=punishments, lts=lts, G_z=G_z, qks=qks, game_spec=game_spec,
            get_valuation_from_label=get_valuation_from_label, get_state_payoff=get_state_payoff,
        ))
    except Exception as e:  # export is diagnostic only; the verdict stands
        import traceback
        witness.update({'query': query, 'verdict': verdict, 'temporal_mode': temporal_mode,
                        'error': f'witness export failed: {type(e).__name__}: {e}',
                        'traceback': traceback.format_exc()})
    finally:
        _witness_discard(path)


def _witness_none(witness, query, verdict, temporal_mode):
    if witness is None:
        return
    reason = {('e', False): 'E-Nash NO has no witness lasso',
              ('n', False): 'Non-Emptiness NO has no witness lasso',
              ('a', True): 'A-Nash YES has no counterexample lasso'}.get((query, verdict), 'no witness')
    witness.update({'query': query, 'verdict': verdict, 'temporal_mode': temporal_mode,
                    'witness': None, 'reason': reason})


def _mp_constraint_text(z_vector: dict) -> str:
    """z_vector formatted as the '(LimInfAvg(var)>=c) ∧ (LimInfAvg(var)>=c) ...'
    conjunction flow_lp.extract_supported_fragment requires (NOT '&&' --
    that separator is generic-LTL-mode's own convention, unrelated to
    this one; see flow_lp.py's own remainder-character check, which only
    accepts '∧'/parens/whitespace between literals)."""
    return ' ∧ '.join(
        f"(LimInfAvg({player_name})>={format_threshold_exact(z_value)})"
        for player_name, z_value in z_vector.items()
    )


def solve_e_nash_mp_gr1(lts: Graph, profile: dict = None, witness: dict = None):
    """E-Nash via the direct GR(1) backend: the SAME punishment/z-vector/
    G[z] existence pipeline as solve_e_nash_mp (find_punishment_values,
    generate_z_vectors, compute_G_z, convert_gz_to_qks all reused
    unmodified) but each z-vector's property check goes through
    run_limavg_checker_gr1 (gr1_check="satisfy") instead of the generic
    LTL subprocess -- no negation trick needed here, since check_gr1
    already decides plain existential satisfiability of the formula it is
    given (see gr1_checker.py's module docstring).

    `profile`: see _solve_mp_existence's docstring -- same contract."""
    with mp_profiling.phase(profile, 'punishment_value'):
        punishments = find_punishment_values(lts)
    mp_profiling.bump(profile, 'punishment_value_calls', len(punishments))
    mp_profiling.bump(profile, 'distinct_punishment_value_queries', len(punishments))
    z_vectors = generate_z_vectors(punishments)
    mp_profiling.bump(profile, 'z_vectors_total', len(z_vectors))
    game_property = to_ltllim_syntax(''.join(game_spec.propFormula))
    mp_profiling.set_formula_size(profile, game_property)

    for z_vector in z_vectors:
        mp_profiling.bump(profile, 'z_vectors_tried')
        with mp_profiling.phase(profile, 'z_security_gz'):
            G_z = compute_G_z(lts, punishments, z_vector)
        with mp_profiling.phase(profile, 'model_construction'):
            qks = convert_gz_to_qks(G_z, game_spec, game_spec.environment)

        if not qks["states"]:
            print("  G_z is empty (no valid states satisfy the constraints). Skipping.")
            continue
        if not qks["init_state"]:
            print("  The game's actual initial state is not z-secure under this z_vector "
                  "(excluded from G_z). Skipping.")
            continue

        mp_constraint = _mp_constraint_text(z_vector)
        print(f"\nChecking property (GR(1) mode): {game_property}  [mp_constraint={mp_constraint}]")
        wkw, wpath = _witness_request(witness)
        returncode, stdout, stderr = _checked_run(
            run_limavg_checker_gr1, qks, game_property, profile, 'gr1',
            mp_constraint=mp_constraint, gr1_check="satisfy", **wkw,
        )
        if stdout:
            print(stdout)
        if stderr:
            print(stderr, file=sys.stderr)

        if _checker_verdict(returncode, stdout, stderr, z_vector, _LTL_RESULT_LINES):
            print(f"  ✓ Property is SATISFIABLE for z_vector {z_vector}")
            _witness_collect(witness, wpath, 'e', True, 'gr1', z_vector, punishments, lts, G_z, qks)
            return True
        _witness_discard(wpath)

    print(f"  ✗ Property is UNSATISFIABLE")
    _witness_none(witness, 'e', False, 'gr1')
    return False


def solve_a_nash_mp_gr1(lts: Graph, profile: dict = None, witness: dict = None):
    """A-Nash via the direct GR(1) backend, mirroring solve_a_nash_mp's
    z-vector counterexample search exactly, but asking
    run_limavg_checker_gr1 (gr1_check="violate") directly whether some
    z-secure path VIOLATES game_property, rather than negating
    game_property as text (game_property's negation generally is not
    itself expressible in the GR(1) fragment's grammar -- see
    check_gr1_violation's docstring for why this is still decidable
    directly, without that negated text).

    `profile`: see _solve_mp_existence's docstring -- same contract."""
    with mp_profiling.phase(profile, 'punishment_value'):
        punishments = find_punishment_values(lts)
    mp_profiling.bump(profile, 'punishment_value_calls', len(punishments))
    mp_profiling.bump(profile, 'distinct_punishment_value_queries', len(punishments))
    z_vectors = generate_z_vectors(punishments)
    mp_profiling.bump(profile, 'z_vectors_total', len(z_vectors))
    game_property = to_ltllim_syntax(''.join(game_spec.propFormula))
    mp_profiling.set_formula_size(profile, game_property)

    for z_vector in z_vectors:
        mp_profiling.bump(profile, 'z_vectors_tried')
        with mp_profiling.phase(profile, 'z_security_gz'):
            G_z = compute_G_z(lts, punishments, z_vector)
        with mp_profiling.phase(profile, 'model_construction'):
            qks = convert_gz_to_qks(G_z, game_spec, game_spec.environment)

        if not qks["states"]:
            print("  G_z is empty (no valid states satisfy the constraints).")
            continue
        if not qks["init_state"]:
            print("  The game's actual initial state is not z-secure under this z_vector "
                  "(excluded from G_z). Skipping.")
            continue

        mp_constraint = _mp_constraint_text(z_vector)
        print(f"\nChecking a-nash property (GR(1) mode, violation search): {game_property}  "
              f"[mp_constraint={mp_constraint}]")
        wkw, wpath = _witness_request(witness)
        returncode, stdout, stderr = _checked_run(
            run_limavg_checker_gr1, qks, game_property, profile, 'gr1',
            mp_constraint=mp_constraint, gr1_check="violate", **wkw,
        )
        if stdout:
            print(stdout)
        if stderr:
            print(stderr, file=sys.stderr)

        if _checker_verdict(returncode, stdout, stderr, z_vector, _GR1_VIOLATE_RESULT_LINES):
            print(f"  ✗ Property is VIOLATED by some z-secure computation")
            _witness_collect(witness, wpath, 'a', False, 'gr1', z_vector, punishments, lts, G_z, qks)
            return False
        _witness_discard(wpath)

    print(f"  ✓ all equilibria are SATISFIABLE ")
    _witness_none(witness, 'a', True, 'gr1')
    return True


def convert_gz_to_qks(g_z: Graph, spec, environment):
    qks_dict = {
        "states": [],
        "init_state": "",
        "edges": [],
        "boolean_vars": [],
        "logical_formulas": {},
        "numeric_values": {}
    }

    all_bool_vars = set()
    player_names = []
    for module in spec.modules:
        p_name = list(module[1])[0]
        player_names.append(p_name)
        for var in module[2]:
            all_bool_vars.add(var)
    # Bug A fix follow-on: propositions like the CYCLE-ANTI diff_i/zero_0/
    # perfect flags are controlled by the environment module, not a player
    # module, so they were never declared here -- with get_valuation_from_label
    # fixed to actually report them in logical_formulas, the checker's own
    # QKS loader started rejecting the file ("Boolean variable ... not
    # declared") instead of silently seeing []. Declaring every module's
    # (including the environment's) controlled variables is what
    # "faithfully transmitted to the MP checker" requires end-to-end.
    for env_module in environment:
        for var in env_module[2]:
            all_bool_vars.add(var)

    qks_dict["boolean_vars"] = sorted(list(all_bool_vars))

    label_to_new_name = {}
    for v in g_z.vs:
        state_name = f"s{v.index}"
        qks_dict["states"].append(state_name)
        label_to_new_name[str(v["label"])] = state_name

        qks_dict["logical_formulas"][state_name] = get_valuation_from_label(v['label'])

        state_payoffs = {}
        for player_name in player_names:
            state_payoffs[player_name] = get_state_payoff(player_name, v)
        qks_dict["numeric_values"][state_name] = state_payoffs

    found_init = False

    init_raw_states = productInit(environment)

    # Get initial label from environment
    init_label = None
    for s in init_raw_states:
        init_label = getValuation(s)
        break  # productInit should return at most one state

    # Normalize init_label for comparison (handle None case)
    if init_label is None:
        init_label_list = []
    elif isinstance(init_label, (list, tuple)):
        init_label_list = sorted(list(init_label))
    else:
        init_label_list = [init_label]

    # Try to find matching state in G_z by comparing label contents
    # First try exact string match (original behavior)
    if init_label is not None:
        init_label_str = str(init_label)
        if init_label_str in label_to_new_name:
            qks_dict["init_state"] = label_to_new_name[init_label_str]
            found_init = True
    
    # If string match failed, try content-based matching
    if not found_init:
        for v in g_z.vs:
            vertex_label = v["label"]
            # Handle different label formats: could be list, tuple, or last element of tuple
            if isinstance(vertex_label, tuple) and len(vertex_label) > 0:
                vertex_label_content = vertex_label[-1]
            else:
                vertex_label_content = vertex_label
            
            # Normalize vertex label for comparison
            if vertex_label_content is None:
                vertex_label_list = []
            elif isinstance(vertex_label_content, (list, tuple)):
                vertex_label_list = sorted(list(vertex_label_content))
            else:
                vertex_label_list = [vertex_label_content]
            
            # Compare normalized labels (sorted lists to handle order differences)
            if vertex_label_list == init_label_list:
                vertex_label_str = str(vertex_label)
                if vertex_label_str in label_to_new_name:
                    qks_dict["init_state"] = label_to_new_name[vertex_label_str]
                    found_init = True
                    break

    if not found_init:
        # The game's actual initial state is not z-secure under this
        # z_vector (compute_G_z excluded it -- e.g. because a player has
        # a strictly profitable unilateral deviation available from it),
        # so this z_vector cannot witness anything reachable from where
        # the game actually starts. Substituting an arbitrary OTHER state
        # as if it were reachable from init (the previous behavior) let a
        # z_vector "prove" properties using a state the real game can
        # never even get to -- see compute_G_z's own docstring and this
        # fix's regression tests (PUNISH-THRESHOLD d=2, delta=-1) for a
        # concrete case this produced a false witness for. Leaving
        # init_state empty here signals the caller to skip this z_vector,
        # the same way an empty qks_dict["states"] already does.
        qks_dict["init_state"] = ""

    for edge in g_z.es:
        source_v = g_z.vs[edge.source]
        target_v = g_z.vs[edge.target]

        src_lbl = str(source_v["label"])
        tgt_lbl = str(target_v["label"])

        if src_lbl in label_to_new_name and tgt_lbl in label_to_new_name:
            source_name = label_to_new_name[src_lbl]
            target_name = label_to_new_name[tgt_lbl]
            qks_dict["edges"].append([source_name, target_name])

    return qks_dict


def get_valuation_from_label(label_data):
    """Extract the sorted list of atomic propositions true in an LTS/Kripke
    state, from that state's igraph vertex 'label' attribute.

    Two label shapes occur in this codebase (confirmed by tracing every
    producer of a graph vertex 'label' in arena2kripke.py/srml2lts.py/
    srmlutil.py -- see the CYCLE-ANTI Bug A investigation):

    - post-srmlutil.updateLabM (the shape M's vertices actually have by the
      time main.py hands them to solve_e_nash_mp/solve_a_nash_mp): a 2-tuple
      (state_name: str, true_vars) where true_vars is a list of the
      proposition names true in that state, or None if none are true (see
      srmlutil.getValuation). This is the shape that was previously
      mis-handled: ast.literal_eval-ing the *whole* true_vars list back into
      itself and then requiring the result to be a dict silently discarded
      every proposition, which is what made zero_0/perfect invisible to the
      MP checker for every CYCLE-ANTI query regardless of the real game.
    - pre-updateLabM / directly-constructed (Arena2Kripke, Arena2LTS before
      updateLabM runs, and hand-built graphs such as
      mp_solver/test_value_iteration.py's g.add_vertex(label=["p", "s0"])):
      a bare list/tuple/frozenset/set of the true proposition names
      themselves (srmlutil.getValuation's own return value), or None.

    A legacy per-item '{var: True}' string shape is also accepted inside a
    flat collection, for compatibility with any caller that still produces
    it (none currently found in this repository), matching the original
    function's intent for that shape.

    Anything else is programmer error, not "no propositions true" -- it is
    raised rather than silently swallowed, since silently reporting an
    empty valuation is exactly the failure mode this function exists to
    prevent.
    """
    if label_data is None:
        return []

    if (isinstance(label_data, tuple) and len(label_data) == 2
            and isinstance(label_data[0], str)
            and (label_data[1] is None or isinstance(label_data[1], (list, tuple, frozenset, set)))):
        return get_valuation_from_label(label_data[1])

    if isinstance(label_data, str):
        return get_valuation_from_label([label_data])

    if isinstance(label_data, (list, tuple, frozenset, set)):
        true_vars = set()
        for item in label_data:
            if not isinstance(item, str):
                raise TypeError(
                    f"get_valuation_from_label: expected a proposition name (str) "
                    f"in label {label_data!r}, got {item!r} ({type(item).__name__})"
                )
            if item.startswith('{'):
                try:
                    parsed = ast.literal_eval(item)
                except (ValueError, SyntaxError) as exc:
                    raise ValueError(
                        f"get_valuation_from_label: {item!r} looks like a legacy "
                        f"'{{var: bool}}' entry but is not valid Python literal syntax"
                    ) from exc
                if not isinstance(parsed, dict):
                    raise TypeError(
                        f"get_valuation_from_label: legacy entry {item!r} parsed to "
                        f"a {type(parsed).__name__}, expected a dict"
                    )
                for k, v in parsed.items():
                    if v is True:
                        true_vars.add(k)
                    elif v is not False:
                        raise TypeError(
                            f"get_valuation_from_label: legacy entry {item!r} has "
                            f"non-boolean value for {k!r}: {v!r}"
                        )
            else:
                true_vars.add(item)
        return sorted(true_vars)

    raise TypeError(
        f"get_valuation_from_label: unrecognised state label {label_data!r} "
        f"({type(label_data).__name__})"
    )
