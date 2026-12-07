#!/usr/bin/env python3
"""Time Praline 1.3 on the case-study instances (runs inside the Praline image).

    python3 praline_tool_runner.py PRALINE_BIN GAMES_DIR INSTANCES_JSON OUT_DIR
        [--timeout 300] [--reps 5] [--only NAME,NAME]

Mirrors sweep/runner.py's timing: one fresh process per attempt, outer
wall-clock time measured with time.perf_counter around the whole process,
an outer timeout that kills the process group, no warm-up. Praline is
interactive after printing the equilibria, so "0\\n0\\n" is fed on stdin
(it quits at the first prompt; with stdin closed it would loop forever).
If an attempt times out, the instance's remaining repetitions are skipped
(the user's 1-repetition rule for instances that time out).

Each attempt appends one JSON line to OUT_DIR/results.jsonl:
states/edges as Praline prints them, the payoff vectors it lists, and
oracle_match = (set of listed vectors == the oracle's equilibrium_payoffs)
and size_match = (states, edges) == (states, praline_edges) of the manifest.
"""
import argparse
import datetime
import json
import os
import re
import signal
import subprocess
import time


def parse(out):
    # Praline prints "number of states : k" progress lines while building the
    # game; the final summary follows "number of players".
    tail = out.split("number of players", 1)[-1] if "number of players" in out else ""
    st = re.search(r"number of states : (\d+)", tail)
    ed = re.search(r"number of edges : (\d+)", tail)
    pays = []
    for line in out.splitlines():
        m = re.match(r"payoff of solution \d+ : (.*)$", line.strip())
        if m:
            pays.append([int(v) for v in re.findall(r"p\d+ : (-?\d+)", m.group(1))])
    return (int(st.group(1)) if st else None, int(ed.group(1)) if ed else None,
            pays, "no solution" in out)


def run_once(binary, game, timeout, log_base):
    t0 = time.perf_counter()
    p = subprocess.Popen([binary, game], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, start_new_session=True, text=True)
    try:
        out, err = p.communicate("0\n0\n", timeout=timeout)
        status = "success" if p.returncode == 0 else "error"
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        out, err = p.communicate()
        status = "timeout"
    wall = time.perf_counter() - t0
    with open(log_base + ".stdout.log", "w") as f:
        f.write(out)
    with open(log_base + ".stderr.log", "w") as f:
        f.write(err)
    return status, p.returncode, wall, out, err


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("binary")
    ap.add_argument("games_dir")
    ap.add_argument("instances_json")
    ap.add_argument("out_dir")
    ap.add_argument("--timeout", type=float, default=300)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    insts = json.load(open(a.instances_json))["instances"]
    if a.only:
        keep = set(a.only.split(","))
        insts = [i for i in insts if i["instance"] in keep]
    os.makedirs(os.path.join(a.out_dir, "logs"), exist_ok=True)
    res = open(os.path.join(a.out_dir, "results.jsonl"), "a")
    for inst in insts:
        name = inst["instance"]
        game = os.path.join(a.games_dir, name + ".game")
        expected = sorted({tuple(v) for v in inst["equilibrium_payoffs"]})
        for rep in range(a.reps):
            run_id = f"{name}__measured{rep}"
            status, rc, wall, out, err = run_once(
                a.binary, game, a.timeout, os.path.join(a.out_dir, "logs", run_id))
            states, edges, pays, nosol = parse(out)
            listed = sorted({tuple(v) for v in pays})
            done = status == "success"
            row = {
                "run_id": run_id, "instance": name, "repetition": rep, "warmup": False,
                "process_status": status, "exit_code": rc, "outer_wall_time_s": wall,
                "states": states, "edges": edges,
                "size_match": (states, edges) == (inst["states"], inst["praline_edges"]) if done else None,
                "n_solutions_listed": len(pays), "no_solution": nosol,
                "payoffs_listed": [list(v) for v in listed],
                "expected_payoffs": [list(v) for v in expected],
                "oracle_match": (listed == expected) if done else None,
                "stderr_tail": err[-500:],
                "cmd": [a.binary, game], "timeout_s": a.timeout,
                "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            }
            res.write(json.dumps(row) + "\n")
            res.flush()
            print(f"{run_id}: {status} wall={wall:.3f}s states={states} edges={edges} "
                  f"solutions={len(pays)} oracle_match={row['oracle_match']} "
                  f"size_match={row['size_match']}", flush=True)
            if status == "timeout":
                for r in range(rep + 1, a.reps):
                    print(f"{name}__measured{r}: skipped after timeout", flush=True)
                break


if __name__ == "__main__":
    main()
