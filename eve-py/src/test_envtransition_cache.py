"""envTransition's parsed-update cache / set lookup and getValuation's
literal cache must not change the arena: build the
LTS of real fixtures with the cached envTransition and with the original
per-call eval(u) version, and require identical vertices, edges and
attributes."""
import glob
import os
import unittest

import srml2lts
import srmlutil
from srmlutil import gSkip, merge_two_dicts, parse_rpn


def env_transition_reference(s, env):
    """srmlutil.envTransition as it was before the cache (same body, eval per call)."""
    enabled = []
    commands = []
    for u in env[4]:
        for command in eval(u, vars(srmlutil)).items():
            if parse_rpn(s, command[1]['guard']):
                commands.append(command)
    if len(commands) == 0:
        enabled.append([(-1, merge_two_dicts({'guard': ['true']}, gSkip(s, env)))])
    else:
        enabled.append(commands)
    return enabled


def get_valuation_reference(s):
    """srmlutil.getValuation as it was before the cache."""
    import ast
    invert_dict = {}
    for var in s:
        for k, v in ast.literal_eval(var).items():
            invert_dict[v] = invert_dict.get(v, [])
            invert_dict[v].append(k)
    return invert_dict.get(True)


def snapshot(lts):
    return ([sorted(v.attributes().items(), key=lambda kv: kv[0]) for v in lts.vs],
            [(e.tuple, sorted(e.attributes().items(), key=lambda kv: kv[0])) for e in lts.es])


class TestEnvTransitionCache(unittest.TestCase):
    def test_lts_identical_on_praline_fixtures(self):
        import eve_mp
        files = sorted(f for f in glob.glob(os.path.join("experiments", "praline_v1", "*__ne.rml"))
                       if "_2p_" in f and ("_E1_" in f or "_E2_" in f or "_E3_" in f or "_L2_" in f or "_L3_" in f))
        self.assertGreaterEqual(len(files), 5)
        for path in files:
            with self.subTest(path=path):
                srmlutil._PARSED_UPDATES.clear()
                cached = snapshot(eve_mp.load_game(path))
                saved = srml2lts.envTransition, srml2lts.getValuation
                srml2lts.envTransition = env_transition_reference
                srml2lts.getValuation = get_valuation_reference
                try:
                    ref = snapshot(eve_mp.load_game(path))
                finally:
                    srml2lts.envTransition, srml2lts.getValuation = saved
                self.assertEqual(cached, ref)
                self.assertTrue(srmlutil._PARSED_UPDATES)


if __name__ == '__main__':
    unittest.main()
