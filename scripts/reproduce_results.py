"""Reproduce the main and supplementary analysis and manuscript assets."""
import argparse
import csv
import json
import shutil
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / 'analysis/combined_pilot_001_final_temporal_ltl_service_8_8_rerun_001_final_suite_v1_results'


def run(*arguments, quiet=False):
    subprocess.run([sys.executable, *map(str, arguments)], cwd=ROOT, check=True,
                   stdout=subprocess.DEVNULL if quiet else None)


def csv_rows(path):
    with path.open(encoding='utf-8', newline='') as stream:
        return list(csv.DictReader(stream))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=ROOT/'outputs')
    parser.add_argument('--plots', action='store_true', help='Render PDF and SVG figures using Matplotlib')
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if output.exists():
        parser.error('Output already exists; supply a fresh --output-dir')
    output.mkdir(parents=True)
    run(ROOT/'artifact/reproduce_analysis.py', '--output-dir', output/'main')
    run(ROOT/'artifact/validate_charge_share.py', '--output', output/'charging-certificate.json', quiet=True)
    print('Verified the analytical charging certificate.')
    batch = ROOT/'analysis/supplementary/charge_share_enash_both_work_001'
    run(ROOT/'analysis/analyze_sweeps.py', '--input', batch/'results.jsonl',
        '--manifest', ROOT/'eve-py/src/sweep/manifests/charge_share_enash_both_work_v1.json',
        '--output-dir', output/'charging')
    data = [json.loads(line) for line in (batch/'results.jsonl').read_text().splitlines()]
    assert len(data) == 6
    summary = []
    for capacity in (2, 3):
        rows = [r for r in data if r['profiling_v1']['benchmark_parameters']['b'] == capacity]
        assert len(rows) == 3
        assert all(r['process_status']=='success' and r['observed_result'] is True and r['oracle_match'] is True for r in rows)
        times = [r['outer_wall_time_s'] for r in rows]
        q1, _, q3 = statistics.quantiles(times, n=4, method='inclusive')
        summary.append({'capacity': capacity, 'completed': 3, 'attempted': 3,
                        'median_seconds': statistics.median(times), 'iqr_seconds': q3-q1})
    (output/'charging-summary.json').write_text(json.dumps(summary, indent=2)+'\n', encoding='utf-8')
    assets = output/'paper-assets'
    shutil.copytree(ROOT/'paper-assets', assets)
    run(assets/'tables/generate_tables.py', '--analysis-dir', output/'main')
    run(assets/'figures/generate_data.py', '--summary', output/'main/summaries/solved_vs_timed_out_by_size.csv')
    for name in ('outcomes','phases','input_sizes','query_costs','thresholds'):
        assert (assets/f'tables/{name}.tex').read_text(encoding='utf-8') == (ROOT/f'paper-assets/tables/{name}.tex').read_text(encoding='utf-8'), name
    for name in ('cycle','corridor','temporal_arena','temporal_formula'):
        assert csv_rows(assets/f'figures/{name}.csv') == csv_rows(ROOT/f'paper-assets/figures/{name}.csv'), name
    if args.plots:
        run(assets/'figures/plot_figures.py')
    print('Verified 302 main attempts, six supplementary attempts, five tables, and four plot-data CSVs.')
    print(f'Results: {output}')


if __name__ == '__main__':
    main()
