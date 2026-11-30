"""Recompute and validate the paper's existing results without running solvers.

A temporary Git archive preserves the manifest bytes used in session hashes,
including on Windows checkouts configured to convert LF to CRLF. Source files
and archived experiment records are never modified. A Git clone uses committed
HEAD; an exported artifact uses its supplied files.
"""
import argparse
import csv
import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = Path('analysis/combined_pilot_001_final_temporal_ltl_service_8_8_rerun_001_final_suite_v1_results')


def rows(path):
    with path.open(encoding='utf-8', newline='') as stream:
        return list(csv.DictReader(stream))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if output.exists():
        parser.error('Choose a new output directory; existing results are never overwritten')
    with tempfile.TemporaryDirectory(prefix='eve-mp-analysis-') as directory:
        snapshot = Path(directory)
        if (ROOT / '.git').exists():
            archive = subprocess.run(['git', '-C', str(ROOT), '-c', 'core.autocrlf=false',
                                      'archive', '--format=tar', 'HEAD'],
                                     check=True, stdout=subprocess.PIPE).stdout
            with tarfile.open(fileobj=io.BytesIO(archive), mode='r:') as source:
                source.extractall(snapshot, filter='data')
        else:
            shutil.copytree(ROOT, snapshot, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        subprocess.run([sys.executable, str(snapshot / 'analysis/analyze_sweeps.py'),
                        '--output-dir', str(output)], cwd=snapshot, check=True)
        reference = snapshot / REFERENCE
        for relative in [Path('results.csv'), *[path.relative_to(reference)
                         for path in sorted((reference / 'summaries').glob('*.csv'))]]:
            if rows(output / relative) != rows(reference / relative):
                raise AssertionError(f'Recomputed data differ: {relative}')
    report = json.loads((output / 'sanity.json').read_text(encoding='utf-8'))
    expected = {'true': 205, 'false': 78, 'timeout': 13, 'no_oracle': 6}
    if not report['ok'] or report['measured_rows'] != 302 or report['outcomes'] != expected:
        raise AssertionError('Unexpected validation status or experiment totals')
    print('Verified 302 measured runs; all CSV results and summaries match the committed data.')


if __name__ == '__main__':
    main()
