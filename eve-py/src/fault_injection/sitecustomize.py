"""Test-only fault injection for the ltl_lim_avg_checker subprocess.

Put this directory on PYTHONPATH and set EVE_MP_INJECT_CHECKER_FAULT to
'translation' or 'product'. Every Python process started with that
environment (eve_mp.py, and the checker subprocess it spawns) imports
this file at startup; when the checker later imports its own modules,
the matching stage is made to fail:

  translation  core.spot_nbw.ltl_to_nbw_spot raises, so
               WSLSpotConverter.ltl_to_nbw returns {'success': False, ...}
               exactly as for a real Spot error.
  product      core.ltllim_parser.ProductAutomaton raises while building
               the product K x A_xi.

Nothing in production code reads this variable; without it this file
does nothing.
"""
import importlib.abc
import importlib.util
import os
import sys

_MODE = os.environ.get("EVE_MP_INJECT_CHECKER_FAULT")
_TARGETS = {"translation": "core.spot_nbw", "product": "core.ltllim_parser"}


def _patch(module):
    if _MODE == "translation":
        def ltl_to_nbw_spot(ltl_formula):
            raise RuntimeError(f"injected LTL translation failure for {ltl_formula!r}")
        module.ltl_to_nbw_spot = ltl_to_nbw_spot
    elif _MODE == "product":
        original = module.ProductAutomaton

        class FailingProductAutomaton(original):
            def _build_product(self):
                raise RuntimeError("injected product construction failure")

        module.ProductAutomaton = FailingProductAutomaton


class _PatchingFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        if fullname != _TARGETS.get(_MODE):
            return None
        sys.meta_path.remove(self)
        try:
            spec = importlib.util.find_spec(fullname)
        finally:
            sys.meta_path.insert(0, self)
        if spec is None or spec.loader is None:
            return spec
        exec_module = spec.loader.exec_module

        def patched_exec_module(module):
            exec_module(module)
            _patch(module)

        spec.loader.exec_module = patched_exec_module
        return spec


if _MODE:
    if _MODE not in _TARGETS:
        raise SystemExit(f"EVE_MP_INJECT_CHECKER_FAULT must be one of {sorted(_TARGETS)}, got {_MODE!r}")
    sys.meta_path.insert(0, _PatchingFinder())
