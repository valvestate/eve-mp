# -*- coding: utf-8 -*-
"""Build the Praline case-study fixtures and manifests.

Run from eve-py/src:
  python -m sweep.build_praline_manifests PRALINE_EXAMPLES_DIR

PRALINE_EXAMPLES_DIR is ``Praline/examples`` from praline-1.3.tar.gz
(sha256 d8525b8f...c866c009). Its .game files are read for their constants
only and are not copied into this repository.

Writes (never overwriting a different existing file):
  experiments/praline_v1/<instance>__<query>.rml
  sweep/manifests/praline_examples_v1.json   the four Praline examples
  sweep/manifests/praline_scaling_v1.json    2-player models, larger constants
  sweep/manifests/praline_witness_v1.json    one witness export per YES query
  sweep/manifests/praline_instances_v1.json  structural facts + oracle summary

Every expected_result comes from benchmarks/praline_oracle.py (brute force
on Praline's own game semantics, asserted equal to the closed forms) and is
justified in docs/praline_oracles.md, both committed before any run.
"""
import json
import os
import re
import sys

from benchmarks.praline_games import MEDIUM, POWER, instance_name, read_game, to_srml
from benchmarks.praline_oracle import oracle
from sweep.build_review_manifests import MANIFESTS, SRC, _write_manifest, _write_new

FIXTURES = os.path.join("experiments", "praline_v1")
EXAMPLES = ("power_control_22.game", "medium_access_21.game", "power_control.game", "medium_access.game")
# 2-player scaling: constants beyond Praline's own example, chosen from an
# untimed probe (outputs/praline_probe_untimed/, see docs/PRALINE-REPORT.md):
# power control completes at levelMax 4 (~35 s) and times out at 5; medium
# access fails fast at every probed energy (see the report), so it is run
# up to energy 6.
SCALING = {POWER: range(3, 6), MEDIUM: range(2, 7)}
REPS = 5
# Instances the probe showed to hit the 300 s timeout get 1 measured
# repetition per query instead of 5 (decision recorded in docs/PRALINE-REPORT.md).
ONE_REP = {(POWER, 2, 5), (POWER, 3, 5), (MEDIUM, 3, 2)}


def query_tag(query, formula):
    q = {"nonemptiness": "ne", "e_nash": "e", "a_nash": "a"}[query]
    return q if formula == "true" else q + "_" + re.sub(r"[^a-z0-9]+", "_", formula.lower()).strip("_")


def instance_entries(fam, n, const, source):
    o = oracle(fam, n, const)
    name = instance_name(fam, n, const)
    entries, witness = [], []
    for query, formula, expected, why in o["queries"]:
        tag = query_tag(query, formula)
        rel = os.path.join(FIXTURES, f"{name}__{tag}.rml")
        _write_new(os.path.join(SRC, rel), to_srml(o["game"], formula, o["hi_values"],
                                                   f"{name}: Praline {source}"))
        e = {
            "experiment_id": f"{name}__{tag}",
            "series": ["praline"],
            "benchmark_family": f"PRALINE-{fam.upper().replace('_', '-')}",
            "benchmark_parameters": {"players": n, ("levelMax" if fam == POWER else "energy"): const,
                                     "formula": formula, "praline_source": source},
            "instance_path": rel,
            "fixture_status": "present",
            "query_type": query,
            "temporal_mode": "ltl",
            "feasibility_mode": "hybrid",
            "expected_result": expected,
            "oracle_reason": why,
            "measured_reps": 1 if (fam, n, const) in ONE_REP else REPS,
        }
        entries.append(e)
        # No witness pass for instances that time out (no verdict, no witness).
        if expected and query != "a_nash" and (fam, n, const) not in ONE_REP:
            w = dict(e, experiment_id=e["experiment_id"] + "__witness", series=["praline_witness"],
                     witness=True, measured_reps=1)
            witness.append(w)
    summary = {k: o[k] for k in ("states", "praline_edges", "distinct_successor_pairs", "eve_mp_action_edges",
                                 "eventually_constant", "actions_inferable", "v_best", "v_worst", "hi_values")}
    summary.update(instance=name, family=fam, players=n, constant=const, source=source,
                   equilibrium_payoffs=[list(p) for p in o["equilibrium_payoffs"]],
                   initial_punishment=list(o["initial_punishment"]),
                   queries=[{"query": q, "formula": f, "expected": x, "reason": r} for q, f, x, r in o["queries"]])
    return entries, witness, summary


def main(examples_dir):
    examples, scaling, witness, summaries = [], [], [], []
    sources = {}
    for fname in EXAMPLES:
        fam, n, const, sha = read_game(os.path.join(examples_dir, fname))
        sources[fname] = {"family": fam, "players": n, "constant": const, "sha256": sha}
        e, w, s = instance_entries(fam, n, const, fname)
        examples += e
        witness += w
        s["game_sha256"] = sha
        summaries.append(s)
    for fname in ("power_control_22.game", "medium_access_21.game"):
        fam, n, _, _ = read_game(os.path.join(examples_dir, fname))
        for const in SCALING[fam]:
            e, w, s = instance_entries(fam, n, const, f"{fname} with the constant set to {const}")
            scaling += e
            witness += w
            summaries.append(s)
    _write_manifest("praline_examples_v1", "Praline 1.3's four example games in EVE-MP (LTL, hybrid).", examples)
    _write_manifest("praline_scaling_v1", "Praline's 2-player examples scaled past the published constants.",
                    scaling)
    _write_manifest("praline_witness_v1", "One --witness-out run per YES query of the Praline case study.",
                    witness)
    _write_new(os.path.join(MANIFESTS, "praline_instances_v1.json"),
               json.dumps({"praline_examples": sources, "instances": summaries}, indent=2) + "\n")
    print(f"{len(examples)} example, {len(scaling)} scaling, {len(witness)} witness entries")


if __name__ == "__main__":
    main(sys.argv[1])
