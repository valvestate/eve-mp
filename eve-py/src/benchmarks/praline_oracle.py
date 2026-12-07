# -*- coding: utf-8 -*-
"""Expected answers for the Praline case study, computed on Praline's game.

Independent of EVE-MP: works on ``praline_games.PralineGame`` (Praline's own
semantics, legal actions only), not on the SRML, srml2lts or any solver
module. See docs/praline_oracles.md for the derivation; in short:

* every play is eventually constant (the successor relation minus
  self-loops is acyclic), so a play's limsup payoff (Praline) and its mean
  payoff (EVE-MP) both equal the payoff of its final state;
* every player's action can be read off the successor state, so a
  deviator is always identified;
* the punishment value val_i(s) (pure strategies: the coalition fixes its
  strategy, the deviator knows it and best-responds) is computed by
  backward induction over the DAG. In state s the coalition either moves
  (some coalition action is non-zero, so the state changes whatever i
  does), and i answers with its best action, or it waits, and i either
  moves itself or waits forever and gets f_i(s):

      val_i(s) = min( min_{c != 0} max_d val_i(step(s, c, d)),
                      max( f_i(s), max_{d != 0} val_i(step(s, 0, d)) ) )

  (waiting first and moving later never helps the coalition, because i
  could move first);
* a final state t is a pure Nash equilibrium outcome iff t is reachable
  from the initial state along joint actions where no unilateral
  deviation leads to a state s' with val_i(s') > f_i(t), and staying at t
  (all players wait) is such a joint action too.

The closed forms in ``closed_form_equilibria`` are asserted against this
brute force for every instance used.
"""
import itertools
from functools import lru_cache

from benchmarks.praline_games import MEDIUM, POWER, PralineGame, hi_prop, power_payoff


def punishment_values(game, i):
    n = game.n
    others = [j for j in range(n) if j != i]

    def joint(c, d):
        a = [0] * n
        for j, x in zip(others, c):
            a[j] = x
        a[i] = d
        return tuple(a)

    @lru_cache(maxsize=None)
    def val(s):
        coal = list(itertools.product(*(game.legal(s, j) for j in others)))
        mine = game.legal(s, i)
        zero = tuple([0] * len(others))
        best = None
        for c in coal:
            if c == zero:
                continue
            v = max(val(game.step(s, joint(c, d))) for d in mine)
            best = v if best is None else min(best, v)
        wait = max([game.payoff(s, i)] + [val(game.step(s, joint(zero, d))) for d in mine if d != 0])
        return wait if best is None else min(best, wait)

    return {s: val(s) for s in game.states}


def equilibrium_outcomes(game):
    """{final state t: payoff vector} for every pure NE outcome."""
    n = game.n
    pun = [punishment_values(game, i) for i in range(n)]

    def safe(s, a, p):
        for i in range(n):
            for d in game.legal(s, i):
                if d != a[i]:
                    b = list(a)
                    b[i] = d
                    if pun[i][game.step(s, tuple(b))] > p[i]:
                        return False
        return True

    out = {}
    zero = tuple([0] * n)
    for t in game.states:
        p = game.payoffs(t)
        if not safe(t, zero, p):
            continue
        seen, todo = {game.init}, [game.init]
        while todo:
            s = todo.pop()
            for a in game.legal_joints(s):
                if safe(s, a, p):
                    u = game.step(s, a)
                    if u not in seen:
                        seen.add(u)
                        todo.append(u)
        if t in seen:
            out[t] = p
    return out, pun


def closed_form_equilibria(game):
    """Closed forms (docs/praline_oracles.md):
    POWER: z_i = max_a f_i(a, others at levelMax); NE final states are the t
    with f_i(t) >= z_i for all i. MEDIUM: the only NE payoff is (E,...,E)."""
    n, L = game.n, game.const
    if game.family == POWER:
        z = [max(power_payoff(i, tuple(a if j == i else L for j in range(n))) for a in range(L + 1))
             for i in range(n)]
        return {t: game.payoffs(t) for t in game.states if all(game.payoff(t, i) >= z[i] for i in range(n))}
    return {t: game.payoffs(t) for t in game.states if all(game.payoff(t, i) == L for i in range(n))}


def oracle(family, n, const):
    """Everything the manifests and the oracle note need for one instance."""
    g = PralineGame(family, n, const)
    eq, pun = equilibrium_outcomes(g)
    cf = closed_form_equilibria(g)
    assert eq == cf, (family, n, const, sorted(eq), sorted(cf))
    vectors = sorted(set(eq.values()), reverse=True)
    mins = sorted({min(p) for p in vectors})
    v_best, v_worst = mins[-1], mins[0]
    queries = [("nonemptiness", "true", bool(eq), "an equilibrium exists"),
               ("e_nash", f"F G {hi_prop(v_best)}", True,
                f"an equilibrium ends in a state where every payoff is >= {v_best}"),
               ("e_nash", f"F G {hi_prop(v_best + 1)}", False,
                f"no equilibrium has every payoff >= {v_best + 1} ({v_best} is the best minimum payoff)")]
    if v_worst != v_best:
        queries.insert(2, ("e_nash", f"F G {hi_prop(v_worst)}", True,
                           f"the worst equilibrium (minimum payoff {v_worst}) qualifies"))
        queries.append(("a_nash", f"F G {hi_prop(v_best)}", False,
                        f"some equilibrium has a payoff {v_worst} < {v_best}"))
    queries.append(("a_nash", f"F G {hi_prop(v_worst)}", True,
                    f"every equilibrium has every payoff >= {v_worst}"))
    init_pun = tuple(pun[i][g.init] for i in range(n))
    return {
        "game": g,
        "states": len(g.states),
        "praline_edges": g.praline_edge_count(),
        "distinct_successor_pairs": g.distinct_successor_pairs(),
        "eve_mp_action_edges": len(g.states) * 2 ** n,
        "eventually_constant": g.eventually_constant(),
        "actions_inferable": g.actions_inferable(),
        "equilibrium_final_states": sorted(eq),
        "equilibrium_payoffs": vectors,
        "initial_punishment": init_pun,
        "v_best": v_best,
        "v_worst": v_worst,
        "hi_values": sorted({v_best, v_worst, v_best + 1}),
        "queries": queries,
    }
