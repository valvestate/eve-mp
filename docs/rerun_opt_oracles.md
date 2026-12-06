# Expected answers for `rerun_opt_extension_v1`

Step 6 of the optimised-solver rerun extends each series past its old largest
size, one size at a time. This note fixes every expected answer **before any
extension run**; it is committed together with
`scripts/rerun_opt/build_extension.py`, which writes the fixtures
(`eve-py/src/experiments/rerun_opt_ext_v1/`, and new Praline fixtures in
`experiments/praline_v1/`) and one manifest per series and size
(`eve-py/src/sweep/manifests/rerun_opt_ext/<series>__<size>.json`).

Before generating any new size, the builder regenerates the largest existing
fixture of each series and stops unless it is byte-identical, so every
extension model comes from the same generator as the main suite or the Praline
case study:

| Series | Reproduced first | New sizes generated |
|---|---|---|
| CYCLE-ANTI (`G F zero_0`) | `final_v1/cycle_anti_8.rml` | n = 9, 10, 11, 12 |
| ROBOT-CORRIDOR (`both`) | `final_v1/robot_corridor_24.rml` | m = 28, 32, …, 64 (steps of 4) |
| CHARGE-SHARE(2, b) | `charge_share_2_{2,3,4}_nonempty.rml`, `charge_share_2_{2,3}_both_work.rml` | b = 4, …, 8 |
| Praline power control, 2 players | every `praline_power_control_2p_L5__*.rml` | levelMax = 6, …, 10 |
| Praline power control, 3 players | every `praline_power_control_3p_L5__*.rml` | levelMax = 6, 7, 8 |

Which series are actually extended, and where each stops, is decided by the
protocol in the rerun report (only series whose last old size now completes
well within the 300 s timeout), not by this note.

## CYCLE-ANTI(n), n = 9, 10, 11, 12

The main suite's parity rule (`benchmarks/cycle_anti.py`, `analytic_oracle`),
unchanged:

| Query | n even | n odd |
|---|---|---|
| Non-Emptiness | YES | NO |
| E-Nash `G F zero_0` | YES | NO |
| A-Nash `G F zero_0` | NO | YES (vacuously: there is no equilibrium) |

So n = 10, 12: YES, YES, NO; n = 9, 11: NO, NO, YES.

## ROBOT-CORRIDOR(m), m = 28, 32, …, 64

The same answers as for every smaller m in `final_robot_corridor_v1`
(`benchmarks/robot_corridor.py`, `analytic_oracle`, which does not depend on m):
Non-Emptiness YES, E-Nash `GF progress_1 ∧ GF progress_2` YES, A-Nash NO.

## CHARGE-SHARE(2, b), b = 4, …, 8

Model (`benchmarks/charge_share.py`, `transition()`, n = 2): each robot has a
battery level 0..b, starting at b. Each round both robots choose a bit
simultaneously.

* At level k > 0: `a = 1` is **work** (level k−1, reward +2); `a = 0` is
  **wait** (level k, reward 0).
* At level 0: `a = 1` is **request**. If the other robot is also at level 0
  and also requests, both requests fail (**reqfail**, collision: level stays 0,
  reward −1). Otherwise the request succeeds (**charged**: level b, reward 0).
  `a = 0` is **wait** (level 0, reward 0).

Rewards are the true values above (the `.rml` encodes them +1 because the
SRML payoff grammar has no negative literals; a constant shift changes no
equilibrium and no verdict). The reward is attached to the state reached, a
one-round offset that does not change any mean payoff.

**Non-Emptiness (b ≥ 5) YES and E-Nash `G F work_1 ∧ G F work_2` YES.** By the
paper's staggered-schedule and potential argument: the robots work in
staggered phases so that they are never at level 0 requesting in the same
round, each recharges alone, and both work infinitely often. The punishment
argument in the paper bounds what a deviation can gain, so this profile is an
equilibrium for every b ≥ 1, and Non-Emptiness follows from E-Nash YES. This
answer is taken from the paper, not re-derived here. It agrees with every
earlier run: E-Nash YES at b = 2, 3 (`charge_share_enash_both_work_v1`), and
Non-Emptiness YES at b = 2, 3 (`final_charge_share_v1`, which records no
prespecified answer).

**A-Nash `G F work_1 ∧ G F work_2` YES.** This argument is new, so it is given
in full and checked against `transition()`.

1. Take any equilibrium σ in which the property fails. Then some robot i
   eventually stops working: ¬(GF work_i) = FG ¬work_i. So from some round
   on, every step of robot i is a wait (0), a successful request (0) or a
   failed request (−1). Its mean payoff is therefore **≤ 0**, whatever the
   prefix (the prefix does not affect a mean payoff).
2. Robot i can deviate to strategy τ: *work whenever its level is > 0; at
   level 0, wait one round if the other robot will request in this round,
   otherwise request.* τ may depend on the other robot's next action because
   the other robot's strategy in σ is fixed and known to the deviator; a Nash
   deviation may be any strategy.
3. Against any behaviour of the other robot, τ earns at least 2b/(b+2) per
   round. From level b, robot i works b rounds (+2 each) and reaches 0.
   * If the other robot does not request this round, i requests alone. There
     is no collision, because a collision needs both robots at level 0 and both
     requesting (`collision = len(low_requesters) >= 2`). So i is charged back
     to b, reward 0.
   * If the other robot requests this round, i waits (reward 0, still at 0).
     The other robot is then charged (it requested alone, so there is no
     collision) and is at level b in the next round. At level b, `a = 1` means
     work, not request (`transition()`: a request exists only at level 0), so
     the other robot **cannot request in the next round**. Robot i then
     requests alone and is charged.

   So every cycle from b back to b takes at most b + 2 rounds and contains
   exactly b work rounds and no failed request. The liminf of the averages is
   ≥ 2b/(b+2). Before the first cycle there is only the initial level b, which
   is already the start of a cycle.
4. 2b/(b+2) > 0 ≥ payoff of i under σ, so the deviation is profitable and σ is
   not an equilibrium. Hence every equilibrium satisfies
   GF work_1 ∧ GF work_2: **A-Nash YES**, for every b ≥ 1. This needs no
   existence argument, since an A-Nash query with no equilibrium would also
   be YES.

This agrees with the review run's A-Nash results at b = 2, 3
(`review_charge_anash_v1`, which recorded no prespecified answer then).

## Praline power control, larger levelMax and 3 players

Computed by `benchmarks/praline_oracle.py` (`oracle(POWER, n, L)`), exactly
as for the case study (`docs/praline_oracles.md`):
* it enumerates the equilibria by brute force on Praline's own game
  semantics;
* it asserts the result equal to the closed form (z_i = max_a f_i(a, others at
  levelMax); the equilibrium final states are those with f_i ≥ z_i for all i);
* it derives the queries from the best and worst equilibrium minimum payoffs
  (Non-Emptiness; E-Nash `F G hi_v` at v_best, v_worst and v_best+1; A-Nash at
  v_best and v_worst).

The builder writes each instance's oracle summary (equilibrium payoffs,
punishment at init, queries with reasons) next to its manifest as
`rerun_opt_ext/praline_power_{2p,3p}__<L>.oracle.json`, in the same commit as
this note.
