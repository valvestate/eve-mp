"""Render the paper figures from the exported CSVs without a TeX installation."""
import argparse
import csv
import math
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator


STYLES = {
    'nonemptiness': ('Non-Emptiness', '#0072b2', 'o'),
    'e_nash': ('E-Nash', '#d55e00', 's'),
    'a_nash': ('A-Nash', '#009e73', 'D'),
    'ltl': ('LTL', '#0072b2', 'o'),
    'gr1': ('GR(1)', '#d55e00', 's'),
}


def read_data(path, series):
    with path.open(encoding='utf-8', newline='') as source:
        data = [{key: float(value) for key, value in row.items()}
                for row in csv.DictReader(source)]
    if not data or len({row['x'] for row in data}) != len(data):
        raise ValueError(f'Empty or duplicate x values: {path}')
    for row in data:
        for name in series:
            completed, total = row[f'{name}_completed'], row[f'{name}_total']
            median, partial = row[f'{name}_median'], row[f'{name}_partial']
            if not 0 <= completed <= total or total < 1:
                raise ValueError(f'Invalid completion counts: {path}')
            if math.isfinite(median) != (completed == total):
                raise ValueError(f'Median must describe fully completed repetitions: {path}')
            if math.isfinite(partial) != (0 < completed < total):
                raise ValueError(f'Invalid partial-result marker: {path}')
            if row[f'{name}_minus'] < 0 or row[f'{name}_plus'] < 0:
                raise ValueError(f'Negative IQR extent: {path}')
            timeout = row[f'{name}_timeout']
            if math.isfinite(timeout) and timeout != 300:
                raise ValueError(f'Unexpected timeout limit: {path}')
    return sorted(data, key=lambda row: row['x'])


def axis_style(axis, title, xlabel, limits, ticks):
    axis.set(title=title, xlabel=xlabel, xlim=limits, ylim=(0.5, 450), yscale='log')
    axis.set_xticks(ticks)
    axis.yaxis.set_major_locator(FixedLocator([1, 10, 100, 300]))
    axis.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f'{value:g}'))
    axis.yaxis.set_minor_locator(NullLocator())
    axis.grid(which='major', color='#dddddd', linewidth=0.5)
    axis.set_axisbelow(True)
    axis.spines[['top', 'right']].set_visible(False)
    axis.axhline(300, color='black', linestyle='--', linewidth=0.65, zorder=1)
    axis.tick_params(direction='out', labelsize=8)


def plot_series(axis, rows, name, show_iqr=False):
    label, color, marker = STYLES[name]
    x = [r['x'] for r in rows]
    y = [r[f'{name}_median'] for r in rows]
    style = dict(color=color, marker=marker, markersize=3.5,
                 linewidth=1.15, label=label, zorder=3)
    if show_iqr:
        axis.errorbar(x, y, yerr=[[r[f'{name}_minus'] for r in rows],
                                 [r[f'{name}_plus'] for r in rows]],
                      elinewidth=0.8, capsize=2, **style)
    else:
        axis.plot(x, y, **style)
    for row in rows:
        if math.isfinite(row[f'{name}_partial']):
            axis.plot(row['x'], row[f'{name}_partial'], marker=marker,
                      markersize=4, markerfacecolor='white', markeredgecolor=color,
                      linestyle='none', zorder=4)


def legend(figure, series):
    handles = [Line2D([], [], color=STYLES[s][1], marker=STYLES[s][2],
                      markersize=3.5, linewidth=1.1, label=STYLES[s][0]) for s in series]
    figure.legend(handles=handles, loc='lower center', bbox_to_anchor=(0.5, 0.01),
                  ncol=len(handles), frameon=False, fontsize=8, columnspacing=1.5)


def save(figure, directory, name, formats):
    for extension in formats:
        metadata = {'Creator': 'EVE-MP plotting script'}
        if extension == 'pdf':
            metadata.update(CreationDate=None, ModDate=None)
        elif extension == 'svg':
            metadata.update(Date=None)
        figure.savefig(directory / f'{name}.{extension}', dpi=200,
                       metadata=metadata, facecolor='white')
    plt.close(figure)


def scaling(data_dir, output_dir, formats, show_iqr=False):
    series = ('nonemptiness', 'e_nash', 'a_nash')
    cycle = read_data(data_dir / 'cycle.csv', series)
    corridor = read_data(data_dir / 'corridor.csv', series)
    fig, axes = plt.subplots(1, 2, figsize=(6.6, 3.05), sharey=True)
    fig.subplots_adjust(left=0.09, right=0.985, bottom=0.27, top=0.88, wspace=0.21)
    axis_style(axes[0], 'CYCLE-ANTI: more players', 'Players $n$', (1.7, 8.3), range(2, 9))
    axis_style(axes[1], 'ROBOT-CORRIDOR: larger arena', 'Checkpoints $m$', (1, 25), [2, 8, 16, 24])
    axes[0].set_ylabel('Time (s)')
    for name in series:
        plot_series(axes[0], cycle, name, show_iqr)
        plot_series(axes[1], corridor, name, show_iqr)
    timed_out = []
    for row in cycle:
        flags = [math.isfinite(row[f'{name}_timeout']) for name in series]
        if any(flags):
            if not all(flags):
                raise ValueError('A shared CYCLE-ANTI timeout marker requires all three queries to time out')
            timed_out.append(row['x'])
    if timed_out:
        step = min(b-a for a, b in zip([r['x'] for r in cycle], [r['x'] for r in cycle][1:]))
        axes[0].axvspan(min(timed_out)-step/2, axes[0].get_xlim()[1],
                       color='#eeeeee', zorder=0)
        values = ', '.join(f'{x:g}' for x in timed_out)
        axes[0].text(0.86, 0.79, f'$n={values}$\nall queries\ntimed out',
                     transform=axes[0].transAxes, ha='center', va='center', fontsize=7)
    legend(fig, series)
    save(fig, output_dir, 'scaling', formats)


def temporal(data_dir, output_dir, formats, show_iqr=False):
    series = ('ltl', 'gr1')
    arena = read_data(data_dir / 'temporal_arena.csv', series)
    formula = read_data(data_dir / 'temporal_formula.csv', series)
    fig, axes = plt.subplots(1, 2, figsize=(6.6, 3.05), sharey=True)
    fig.subplots_adjust(left=0.09, right=0.985, bottom=0.27, top=0.88, wspace=0.21)
    axis_style(axes[0], 'Arena size ($a=g=1$)', 'Checkpoints $m$', (1, 17), [2, 4, 8, 12, 16])
    axis_style(axes[1], 'Specification size ($m=8$)', 'Assumptions = guarantees', (0.5, 8.5), [1, 2, 4, 8])
    axes[0].set_ylabel('Time (s)')
    for name in series:
        plot_series(axes[0], arena, name, show_iqr)
        plot_series(axes[1], formula, name, show_iqr)
    for row in formula:
        if math.isfinite(row['ltl_partial']):
            completed, total = int(row['ltl_completed']), int(row['ltl_total'])
            axes[1].annotate(f'LTL: {completed}/{total} completed;\n{total-completed}/{total} timed out',
                             (row['x'], row['ltl_partial']), xytext=(-10, -29),
                             textcoords='offset points', ha='right', fontsize=7.5)
            axes[1].annotate(f"GR(1): {int(row['gr1_completed'])}/{int(row['gr1_total'])} completed",
                             (row['x'], row['gr1_median']), xytext=(-10, 12),
                             textcoords='offset points', ha='right', fontsize=7.5,
                             color=STYLES['gr1'][1])
    legend(fig, series)
    save(fig, output_dir, 'temporal', formats)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--output-dir', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--formats', nargs='+', choices=('pdf', 'svg', 'png'), default=['pdf', 'svg'])
    parser.add_argument('--iqr', action='store_true', help='Add IQR error bars; the main paper uses medians only')
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({'text.usetex': False, 'font.family': 'DejaVu Serif',
                         'font.size': 9, 'axes.titlesize': 9, 'axes.labelsize': 9,
                         'mathtext.fontset': 'dejavuserif', 'svg.hashsalt': 'eve-mp-figures-v1',
                         'pdf.fonttype': 42})
    scaling(args.data_dir, args.output_dir, args.formats, args.iqr)
    temporal(args.data_dir, args.output_dir, args.formats, args.iqr)
    print(f'Rendered scaling and temporal figures as {", ".join(args.formats)} in {args.output_dir}')


if __name__ == '__main__':
    main()
