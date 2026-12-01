# -*- coding: utf-8 -*-
'EVE-MP verification utilities.'




import getopt

from anash import *
from arena2kripke import *
from enash import *
from gltl2gpar import convertG, convertG_cgs
import eve_mp
from nonemptiness import *
from spot_backend import ltl2dpw
from srml2lts import *


def print_performance(perfConstruction, perfParser, perfPGSolver, empCheck, GPar_v, GPar_e, TTPG_vmax, TTPG_emax,
                      q_flag):
    problem = ["E-Nash", "A-Nash", "Membership", "Non-Emptiness"]
    print('Parser Performance (milisecond)', perfParser)
    print('GPar Construction Performance (milisecond)', perfConstruction)
    print('PGSolver Performance (milisecond)', perfPGSolver)
    print(problem[q_flag - 1] + ' performance (milisecond)', empCheck)
    print('Total performance (milisecond)', perfParser + perfConstruction + perfPGSolver + empCheck)
    print('GPar states', GPar_v)
    print('GPar edges', GPar_e)
    print('Max TTPG states', TTPG_vmax)
    print('Max TTPG edges', TTPG_emax)


def printhelp():
    print("usage: main.py [problem] [path/name of the file] [options]\n")
    print("List of problems (LTL-goal games only -- no `payoffs` block):")
    print("a \t Solve A-Nash")
    print("e \t Solve E-Nash")
    print("n \t Solve Non-Emptiness")
    print("\nList of problems (mean-payoff games only -- file must have a")
    print("`payoffs` block; see eve_mp.py, which this delegates to):")
    print("qa \t Solve A-Nash")
    print("qe \t Solve E-Nash")
    print("qn \t Solve Non-Emptiness")
    print("\na/e/n and qa/qe/qn are mutually exclusive by file kind: running")
    print("a/e/n on a `payoffs` file (or qa/qe/qn on a file with none) is an error.")
    print("\nList of optional arguments:")
    print("-d \t Draw the structures")
    print("-v \t verbose mode")
    print("\n")
    sys.exit()


def main(argv):
    args_list = list(sys.argv)
    file_name = args_list[2]
    prob = str(args_list[1])
    q_flag = 0

    with open("verbose_flag", "w") as f:
        f.write("0")
    verbose = False

    with open("draw_flag", "w") as f:
        f.write("0")
    draw_flag = False

    try:
        opts, args = getopt.getopt(argv, "vd")
    except getopt.GetoptError:
        printhelp()

    for o, a in opts:
        if o == "-d":
            with open("draw_flag", "w") as f:
                f.write("1")
                draw_flag = True
        elif o == "-v":
            with open("verbose_flag", "w") as f:
                f.write("1")
            verbose = True
        else:
            print("ERROR: Undefined option")
            printhelp()

    if prob in ("qe", "qa", "qn"):
        # Explicit mean-payoff (quantitative) problem flags -- always
        # mean "run the mean-payoff solver" (mean_payoff.py, via
        # eve_mp.run so there is exactly one implementation of this
        # behaviour, not two that could drift apart), and error clearly
        # if the file has no `payoffs` block. Plain e/a/n below are the
        # LTL-goal/parity-game solver and refuse to run on a `payoffs`
        # file (see the mp_flag check further down) -- the two problem
        # sets are mutually exclusive by file kind, not auto-detected.
        try:
            result = eve_mp.run(prob[1], file_name, quiet=not verbose)
        except (ValueError, OSError) as e:
            print(f"ERROR: {e}")
            sys.exit(2)
        except eve_mp.CheckerSubprocessError as e:
            # Same code as eve_mp.py: an uncaught exception would exit 1 == "NO".
            print(f"ERROR: checker subprocess failed: {e}", file=sys.stderr)
            sys.exit(4)
        except Exception:
            import traceback
            traceback.print_exc()
            sys.exit(3)
        sys.exit(0 if result else 1)

    '''read and parse the file'''
    perfParser = 0.0
    start = time.time() * 1000
    if yacc.parse(open(str(file_name)).read()):
        perfParser = time.time() * 1000 - start
    if len(environment) != 0:
        cgsFlag = True
    else:
        cgsFlag = False

    if payoffs:
        mp_flag = True
    else:
        mp_flag = False

    if mp_flag and prob in ("e", "a", "n"):
        # e/a/n and qe/qa/qn are mutually exclusive by file kind: a
        # `payoffs` file is a mean-payoff game and must be solved with
        # qe/qa/qn (see the qe/qa/qn branch above); e/a/n below always
        # mean the LTL-goal/parity-game solver, for a file with no
        # `payoffs` block. This used to auto-dispatch instead (silently
        # running the mean-payoff solver for e/a/n on a `payoffs` file),
        # which made prob alone an unreliable indicator of which solver
        # actually ran.
        print(
            f"ERROR: {file_name!r} has a `payoffs` block (mean-payoff game) -- "
            f"use q{prob} instead of {prob} (e.g. `python main.py q{prob} {file_name}`)."
        )
        sys.exit(2)

    perfConstruction = 0.0
    start = time.time() * 1000

    '''get the property formula for E/A-Nash'''
    try:
        pf = str(propFormula[0])
    except IndexError:
        pf = None

    if prob == "e":
        if pf is None:
            print("No property formula input...")
        else:
            print("Checking E-Nash property formula: " + replace_symbols(pf))
        q_flag = 1
    elif prob == "a":
        if pf is None:
            print("No property formula input...")
        else:
            print("Checking A-Nash property formula: " + replace_symbols(pf))
        q_flag = 2
    elif prob == "n":
        print("Solving Non-Emptiness of " + file_name)
        q_flag = 4
    else:
        print("ERROR: Undefined problem")
        printhelp()

    if cgsFlag:
        '''Concurrent Game uses LTS instead of KS'''
        M = (Arena2LTS(modules))
    else:
        '''RMG uses Kripke structure'''
        M = (Arena2Kripke(modules))

    updateLabM(M)
    print("Kripke states", M.vcount())
    print("Kripke edges", M.ecount())
    # if draw_flag:
    #     drawM(M)

    # mp_flag is always False from this point on: the mp_flag+e/a/n
    # combination already exited above, and qe/qa/qn returned earlier
    # still (before this point) via eve_mp.run.

    '''Don't need to do LTL2DPW conversion for memoryless case'''
    if q_flag in [1, 2, 4]:
        DPWs = Graph(directed=True)

        '''Convert LTL goals directly to DPWs via Spot (spot_backend.py).
        Every valuation these DPWs could ever be queried against, while
        convertG_cgs()/convertG() walk M to build GPar, is already
        present on M's own vertices.'''
        valuations = [frozenset(M.vs[i]['label'][1]) for i in range(M.vcount())]

        '''Convert the property formula (phi) to a DPW the same way --
        graph_product() (utils.py) queries DPW_prop over exactly the same
        valuation domain as the player-goal DPWs above (GPar's vertex
        labels, themselves sourced from M), so it's safe to build it from
        the same `valuations` list.'''
        if q_flag == 1:
            DPW_prop = ltl2dpw(propFormula[0], PFAlphabets[0], valuations)
        elif q_flag == 2:
            DPW_prop = ltl2dpw('!(' + propFormula[0] + ')', PFAlphabets[0], valuations)

        for m in modules:
            goal = list(m[5])[0]
            goal_display = replace_symbols(goal)
            print(list(m[1])[0], goal_display)
            DPWs[list(m[1])[0]] = ltl2dpw(goal, list(m[6]), valuations)

        if not cgsFlag:
            if verbose:
                print("\n Convert G_{LTL} to G_{PAR}...\n")
            GPar = convertG(modules, DPWs, M)

        else:
            if verbose:
                print("\n Convert G_{LTL} to G_{PAR}...\n")
            GPar = convertG_cgs(modules, DPWs, M)

        GPar_v = GPar.vcount()
        GPar_e = GPar.ecount()
        perfConstruction = time.time() * 1000 - start
    else:
        print("ERROR: Undefined problem")
        printhelp()

    if q_flag == 1:
        '''E-Nash'''
        empCheck = 0.0
        perfPGSolver = 0.0
        TTPG_vmax = 0
        TTPG_emax = 0
        start = time.time() * 1000
        perfPGSolver, TTPG_vmax, TTPG_emax = enash(modules, GPar, draw_flag, cgsFlag, pf, DPW_prop, PFAlphabets[0])
        empCheck = time.time() * 1000 - start
    elif q_flag == 2:
        '''A-Nash'''
        empCheck = 0.0
        perfPGSolver = 0.0
        TTPG_vmax = 0
        TTPG_emax = 0
        start = time.time() * 1000
        perfPGSolver, TTPG_vmax, TTPG_emax = anash(modules, GPar, draw_flag, cgsFlag, pf, DPW_prop, PFAlphabets[0])
        empCheck = time.time() * 1000 - start
    elif q_flag == 4:
        '''Solving Non-Emptiness'''
        empCheck = 0.0
        perfPGSolver = 0.0
        TTPG_vmax = 0
        TTPG_emax = 0
        start = time.time() * 1000
        perfPGSolver, TTPG_vmax, TTPG_emax = nonemptiness(modules, GPar, draw_flag, cgsFlag)
        empCheck = time.time() * 1000 - start
    else:
        print("Undefined Problem!")
        printhelp()
        return True

    if (q_flag not in [6, 7, 8]) and verbose:
        print_performance(perfConstruction, perfParser, perfPGSolver, empCheck, GPar_v, GPar_e, TTPG_vmax, TTPG_emax,
                          q_flag)


if __name__ == "__main__":
    main(sys.argv[3:])
