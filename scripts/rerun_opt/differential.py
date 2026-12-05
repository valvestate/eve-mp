#!/usr/bin/env python3
"""Differential check of the optimised punishment-value code against the
reference implementations, on every punishment game of the main suite.

    cd eve-py/src && python ../../scripts/rerun_opt/differential.py OUT.jsonl MANIFEST...

For every distinct .rml model in the manifests and every player, one fresh
subprocess (outer timeout 300 s) builds the player's punishment game exactly
as mean_payoff.find_punishment_values does (create_player_game ->
eve_to_brim_owner) and then:

  1. SCC solver: solve_mean_payoff_exact_scc(g), with energy_games.solve_sepm
     wrapped so that EVERY call also runs the reference _solve_sepm_sweep on
     the same graph and compares the two progress measures vertex by vertex;
  2. reference: solve_mean_payoff_exact(g) (whole arena, as in 243a49a), with
     the same SEPM wrapper;
  3. compares the two value maps vertex by vertex (exact Fractions).

One JSON line per (model, player): status (ok / timeout / error), stage
reached, number of SEPM comparisons and SEPM mismatches, number of vertices
compared and value mismatches (with the first few listed), times.
"""
import json
import multiprocessing as mp
import os
import sys
import time
import traceback

TIMEOUT = 300.0


def _child(path, player_index, q):
    rec = {"stage": "load", "sepm_calls": 0, "sepm_mismatch": 0, "sepm_mismatch_examples": []}
    try:
        import eve_mp
        import mean_payoff
        from mp_solver import energy_games as eg
        from mp_solver import exact_value as ev

        lts = eve_mp.load_game(path)
        spec = mean_payoff.game_spec
        players = [(list(m[1])[0], m[2]) for m in spec.modules]
        name, owned = players[player_index]
        rec.update(player=name, lts_states=len(lts.vs))
        g = mean_payoff.create_player_game(lts, name, owned)
        brim = mean_payoff.eve_to_brim_owner(g)
        rec.update(game_vertices=len(brim.vs), game_edges=len(brim.es))

        fast, ref = eg.solve_sepm, eg._solve_sepm_sweep

        def checked(gr):
            a = fast(gr)
            b = ref(gr)
            rec["sepm_calls"] += 1
            if a != b:
                rec["sepm_mismatch"] += 1
                if len(rec["sepm_mismatch_examples"]) < 3:
                    diff = [k for k in set(a) | set(b) if a.get(k) != b.get(k)][:5]
                    rec["sepm_mismatch_examples"].append(
                        {str(k): [str(a.get(k)), str(b.get(k))] for k in diff})
            return a

        eg.solve_sepm = checked
        rec["stage"] = "scc"
        t = time.perf_counter()
        v_scc = ev.solve_mean_payoff_exact_scc(brim)
        rec["scc_s"] = time.perf_counter() - t
        rec["stage"] = "scc_done"
        q.put(dict(rec))  # partial result, in case the reference times out
        rec["stage"] = "reference"
        t = time.perf_counter()
        v_ref = ev.solve_mean_payoff_exact(brim)
        rec["reference_s"] = time.perf_counter() - t
        keys = set(v_scc) | set(v_ref)
        bad = [k for k in keys if v_scc.get(k) != v_ref.get(k)]
        rec.update(stage="done", vertices_compared=len(keys), value_mismatch=len(bad),
                   value_mismatch_examples={str(k): [str(v_scc.get(k)), str(v_ref.get(k))]
                                            for k in sorted(bad, key=str)[:5]})
        q.put(rec)
    except BaseException:
        rec["error"] = traceback.format_exc()[-1500:]
        q.put(rec)


def main(out, manifests):
    models = []
    for m in manifests:
        for e in json.load(open(m))["entries"]:
            if e["instance_path"] not in models:
                models.append(e["instance_path"])
    with open(out, "a") as fo:
        for path in models:
            sys.path.insert(0, os.getcwd())
            import eve_mp
            import mean_payoff
            eve_mp.load_game(path)
            n_players = len(mean_payoff.game_spec.modules)
            for i in range(n_players):
                q = mp.get_context("fork").Queue()
                p = mp.get_context("fork").Process(target=_child, args=(path, i, q))
                t0 = time.perf_counter()
                p.start()
                last = None
                deadline = t0 + TIMEOUT
                while True:
                    try:
                        last = q.get(timeout=max(0.1, deadline - time.perf_counter()))
                        if last.get("stage") == "done" or "error" in last:
                            break
                    except Exception:
                        if time.perf_counter() >= deadline or not p.is_alive():
                            break
                if p.is_alive():
                    p.kill()
                p.join()
                wall = time.perf_counter() - t0
                rec = last or {"stage": "load"}
                status = "ok" if rec.get("stage") == "done" else ("error" if "error" in rec else "timeout")
                rec.update(model=path, player_index=i, status=status, wall_s=round(wall, 3))
                fo.write(json.dumps(rec) + "\n")
                fo.flush()
                print(f"{path} p{i}: {status} stage={rec.get('stage')} sepm={rec['sepm_calls'] if 'sepm_calls' in rec else '-'}"
                      f"/{rec.get('sepm_mismatch', '-')} values_bad={rec.get('value_mismatch', '-')} "
                      f"wall={wall:.1f}s", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
