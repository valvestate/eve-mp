"""Compatibility entry point: runs scripts/reproduce_paper.py with the same arguments.

Kept because the Docker image's default command and older notes call it.
"""
import runpy
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.argv[0] = str(Path(__file__).with_name("reproduce_paper.py"))
    runpy.run_path(sys.argv[0], run_name="__main__")
