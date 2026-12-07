# -*- coding: utf-8 -*-
"""Praline (Brenguier, CAV 2013) example games, translated to SRML.

Praline 1.3's examples (``Praline/examples/*.game`` in praline-1.3.tar.gz):

* ``power_control_22.game`` / ``power_control.game`` (n = 2 / 3 players).
  Variables pow_i in {0..levelMax}, initially 0. Player i may raise
  (action 1, legal iff pow_i < levelMax) or wait (action 0, always legal);
  raising adds 1 to pow_i. State payoff of player i:
  ``1000 * (1 - exp(-0.5 * pow_i / (sum_{j != i} pow_j + 1))) / (pow_i + 1)``,
  evaluated in floating point and truncated by ``int_of_float``
  (Praline generatorParser.mly, ``payoff``).
* ``medium_access_21.game`` / ``medium_access.game`` (n = 2 / 3 players).
  Variables trans_i (initially 0) and energy_i (initially E). Transmit
  (action 1) is legal iff energy_i > 0 and costs one unit of energy; wait
  (action 0) is always legal. If fewer than 2 players transmit in a round,
  every transmitter's trans_i increases by 1. (medium_access_21 writes the
  2-player case as "p_i transmits and p_j waits", which is the same rule.)
  State payoff of player i: trans_i.

Only the numeric constants are read from the .game files (``levelMax``, the
initial ``energy`` values and the number of ``player`` declarations); the
dynamics above are written out here and checked against the files' text by
``check_game_text``. Payoffs are computed exactly as Praline computes them.

SRML encoding (same conventions as the other benchmark generators):

* player Pi controls one Boolean ``a_i`` (true = action 1), free in every
  state (init and update: both values);
* the environment holds one one-hot proposition per reachable state
  (``s_...``) plus the query propositions ``hi_v`` ("every player's state
  payoff is >= v");
* an action that Praline does not allow in a state (raise at levelMax,
  transmit with no energy) is encoded with exactly the effect of action 0
  (wait). It is therefore a duplicate of an allowed action, so the set of
  plays, and the set of pure equilibrium outcomes, is unchanged. EVE-MP's
  arena then has |S| * 2^n action-labelled edges, while Praline's has one
  edge per (state, allowed joint action); the number of distinct
  (state, successor) pairs is the same in both and is what
  ``praline_edge_count`` returns;
* rewards are Praline's integer state payoffs, given in the ``payoffs``
  block for every state (they are all >= 0, so no shift is needed).
"""
import hashlib
import itertools
import math
import os
import re

POWER = "power_control"
MEDIUM = "medium_access"


# --------------------------------------------------------------------------
# reading the .game files

def read_game(path):
    """Return (family, n_players, constant, sha256) for a Praline example."""
    with open(path, "rb") as f:
        raw = f.read()
    text = raw.decode()
    code = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    code = re.sub(r"//[^\n]*", "", code)
    players = re.findall(r"^\s*player\s+(p\d+)", code, flags=re.M)
    n = len(players)
    if "pow1" in code:
        m = re.findall(r"int\s+levelMax\s*=\s*(\d+)\s*;", code)
        assert len(m) == 1, path
        fam, const = POWER, int(m[0])
        assert re.findall(r"int\s+pow(\d+)\s*=\s*0\s*;", code) == [str(i + 1) for i in range(n)], path
    else:
        energies = re.findall(r"int\s+energy(\d+)\s*=\s*(\d+)\s*;", code)
        assert [int(i) for i, _ in energies] == list(range(1, n + 1)), path
        vals = {int(v) for _, v in energies}
        assert len(vals) == 1, path
        fam, const = MEDIUM, vals.pop()
        assert re.findall(r"int\s+trans(\d+)\s*=\s*0\s*;", code) == [str(i + 1) for i in range(n)], path
    check_game_text(fam, n, code, path)
    return fam, n, const, hashlib.sha256(raw).hexdigest()


def check_game_text(fam, n, code, path):
    """Cheap textual check that the file has the dynamics described above."""
    flat = re.sub(r"\s+", "", code)
    for i in range(1, n + 1):
        if fam == POWER:
            assert f"if(pow{i}<levelMax)legalp{i}1;" in flat, (path, i)
            assert f"if(actionp{i}==1)pow{i}=pow{i}+1;" in flat, (path, i)
            others = [f"pow{j}" for j in range(1, n + 1) if j != i]
            m = re.search(rf"playerp{i}\{{1000\*\(1-exp\(-0\.5\*pow{i}/\(([^)]*)\+1\)\)\)/\(pow{i}\+1\)\}};", flat)
            assert m and sorted(m.group(1).split("+")) == sorted(others), (path, i)
        else:
            assert f"if(energy{i}>0)legalp{i}1;" in flat, (path, i)
            assert f"playerp{i}{{trans{i}}};" in flat, (path, i)
        assert f"legalp{i}0;" in flat, (path, i)


# --------------------------------------------------------------------------
# Praline semantics (legal actions only)

def power_payoff(i, pows):
    """Praline's integer payoff of player i (0-based) at power vector pows."""
    pi = pows[i]
    others = sum(pows) - pi
    return int(1000 * (1 - math.exp(-0.5 * pi / (others + 1))) / (pi + 1))


class PralineGame:
    """Explicit Praline game: states, legal actions, successors, payoffs."""

    def __init__(self, family, n, const):
        self.family, self.n, self.const = family, n, const
        if family == POWER:
            self.init = tuple([0] * n)
        else:  # state = (trans_1..trans_n, energy_1..energy_n)
            self.init = tuple([0] * n + [const] * n)
        self.states = self._reachable()
        self.index = {s: k for k, s in enumerate(self.states)}

    # -- dynamics
    def legal(self, s, i):
        if self.family == POWER:
            return (0, 1) if s[i] < self.const else (0,)
        return (0, 1) if s[self.n + i] > 0 else (0,)

    def effective(self, s, joint):
        """Map any joint action to the legal one with the same effect."""
        return tuple(a if a in self.legal(s, i) else 0 for i, a in enumerate(joint))

    def step(self, s, joint):
        joint = self.effective(s, joint)
        n = self.n
        if self.family == POWER:
            return tuple(p + a for p, a in zip(s, joint))
        trans, energy = list(s[:n]), list(s[n:])
        nb = sum(joint)
        for i, a in enumerate(joint):
            if a:
                energy[i] -= 1
                if nb < 2:
                    trans[i] += 1
        return tuple(trans + energy)

    def legal_joints(self, s):
        return list(itertools.product(*(self.legal(s, i) for i in range(self.n))))

    def payoff(self, s, i):
        if self.family == POWER:
            return power_payoff(i, s)
        return s[i]

    def payoffs(self, s):
        return tuple(self.payoff(s, i) for i in range(self.n))

    def _reachable(self):
        seen, todo = {self.init}, [self.init]
        while todo:
            s = todo.pop()
            for j in itertools.product(*(self.legal(s, i) for i in range(self.n))):
                t = self.step(s, j)
                if t not in seen:
                    seen.add(t)
                    todo.append(t)
        return sorted(seen, key=lambda s: (s != self.init, s))

    # -- structural facts
    def praline_edge_count(self):
        """Edges of Praline's arena: one per (state, legal joint action)."""
        return sum(len(self.legal_joints(s)) for s in self.states)

    def distinct_successor_pairs(self, all_actions=False):
        pairs = set()
        for s in self.states:
            joints = itertools.product((0, 1), repeat=self.n) if all_actions else self.legal_joints(s)
            for j in joints:
                pairs.add((s, self.step(s, j)))
        return len(pairs)

    def eventually_constant(self):
        """True iff the successor relation minus self-loops is acyclic."""
        succ = {s: {self.step(s, j) for j in self.legal_joints(s)} - {s} for s in self.states}
        colour = {}

        def dfs(s):
            colour[s] = 1
            for t in succ[s]:
                if colour.get(t) == 1 or (t not in colour and not dfs(t)):
                    return False
            colour[s] = 2
            return True
        return all(colour.get(s) == 2 or dfs(s) for s in self.states)

    def actions_inferable(self):
        """True iff, in every state, the successor determines every player's
        (legal) action, i.e. joint action -> successor is injective."""
        for s in self.states:
            js = self.legal_joints(s)
            if len({self.step(s, j) for j in js}) != len(js):
                return False
        return True

    # -- naming
    def state_name(self, s):
        return "s_" + "_".join(str(x) for x in s)

    def describe(self, s):
        n = self.n
        if self.family == POWER:
            return "pow=(" + ",".join(map(str, s)) + ")"
        return "trans=(" + ",".join(map(str, s[:n])) + "), energy=(" + ",".join(map(str, s[n:])) + ")"


def instance_name(family, n, const):
    tag = "L" if family == POWER else "E"
    return f"praline_{family}_{n}p_{tag}{const}"


# --------------------------------------------------------------------------
# SRML

def hi_prop(v):
    return f"hi_{v}"


def to_srml(game, formula, hi_values, title):
    """SRML text for ``game`` with property ``formula``.

    ``hi_values``: the v for which a proposition ``hi_v`` is emitted."""
    n = game.n
    hi_values = sorted(set(hi_values))
    names = [game.state_name(s) for s in game.states]
    env_vars = names + [hi_prop(v) for v in hi_values]

    def assign(t):
        pay = game.payoffs(t)
        vals = {name: (s == t) for name, s in zip(names, game.states)}
        for v in hi_values:
            vals[hi_prop(v)] = min(pay) >= v
        return ", ".join(f"{x}' := {'true' if vals[x] else 'false'}" for x in env_vars)

    lines = [f"-- {title}",
             "-- Generated by eve-py/src/benchmarks/praline_games.py from Praline 1.3's example",
             "-- constants. Actions Praline forbids in a state have the effect of action 0.",
             f"-- Specification embedded in this file: {formula}", ""]
    for i in range(n):
        a = f"a_{i + 1}"
        lines += [f"module P{i + 1} controls {a}", "  init",
                  f"  :: true ~> {a}' := true;", f"  :: true ~> {a}' := false;", "  update",
                  f"  :: true ~> {a}' := true;", f"  :: true ~> {a}' := false;", "  goal", "  :: true;", ""]
    lines += [f"module environment controls {','.join(env_vars)}", "  init",
              f"  :: true ~> {assign(game.init)};", "  update"]
    for s in game.states:
        for joint in itertools.product((1, 0), repeat=n):
            guard = " and ".join([game.state_name(s)] + [(f"a_{i + 1}" if a else f"!a_{i + 1}")
                                                         for i, a in enumerate(joint)])
            lines.append(f"  :: {guard} ~> {assign(game.step(s, joint))};")
    lines += ["", "payoffs"]
    for i in range(n):
        for s in game.states:
            lines.append(f":: (P{i + 1}, {game.state_name(s)}, {game.payoff(s, i)});")
    lines += ["", "property", f":: {formula};", ""]
    return "\n".join(lines)
