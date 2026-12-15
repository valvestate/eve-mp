"""Render the two-panel results figure of Sect. 4 from the exported CSVs."""
import math
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

import plot_figures as pf

HERE = Path(__file__).resolve().parent


def main():
    plt.rcParams.update({'text.usetex': False, 'font.family': 'DejaVu Serif',
                         'font.size': 7, 'axes.titlesize': 7, 'axes.labelsize': 7,
                         'mathtext.fontset': 'dejavuserif', 'svg.hashsalt': 'eve-mp-figures-v1',
                         'pdf.fonttype': 42})
    formula = pf.read_data(HERE / 'temporal_formula.csv', ('ltl', 'gr1'))
    queries = ('nonemptiness', 'e_nash', 'a_nash')
    cycle = pf.read_data(HERE / 'cycle.csv', queries)
    fig, axes = plt.subplots(1, 2, figsize=(4.85, 2.05), sharey=True)
    fig.subplots_adjust(left=0.105, right=0.975, bottom=0.36, top=0.9, wspace=0.14)
    pf.axis_style(axes[0], '(a) ROBOT-CORRIDOR-SERVICE ($m=8$)', 'Assumptions = guarantees', (0.5, 8.5), [1, 2, 4, 8])
    pf.axis_style(axes[1], '(b) CYCLE-ANTI', 'Players $n$', (1.7, 8.3), range(2, 9))
    for axis in axes:
        axis.tick_params(labelsize=6.5)
    axes[0].set_ylabel('Time (s)')
    for name in ('ltl', 'gr1'):
        pf.plot_series(axes[0], formula, name, show_partial=False)
    for name in queries:
        pf.plot_series(axes[1], cycle, name)
    timed_out = [r['x'] for r in cycle if all(math.isfinite(r[f'{q}_timeout']) for q in queries)]
    if timed_out:
        axes[1].axvspan(min(timed_out) - 0.5, axes[1].get_xlim()[1], color='#eeeeee', zorder=0)
        axes[1].text(0.85, 0.72, 'timed\nout', transform=axes[1].transAxes,
                     ha='center', va='center', fontsize=6.5)

    labels = {'ltl': 'General LTL (Spot)', 'gr1': 'Direct GR(1)'}

    def handles(series):
        return [Line2D([], [], color=pf.STYLES[s][1], marker=pf.STYLES[s][2], markersize=3.5,
                       linewidth=1.1, label=labels.get(s, pf.STYLES[s][0])) for s in series]
    box0, box2 = axes[0].get_position(), axes[1].get_position()
    fig.legend(handles=handles(('ltl', 'gr1')), loc='lower center', frameon=False, fontsize=6.5,
               ncol=2, columnspacing=0.8, handlelength=1.6, bbox_to_anchor=((box0.x0 + box0.x1) / 2, 0.0))
    fig.legend(handles=handles(queries), loc='lower center', frameon=False, fontsize=6.5,
               ncol=3, columnspacing=0.6, handlelength=1.4,
               bbox_to_anchor=((box2.x0 + box2.x1) / 2, 0.0))
    pf.save(fig, HERE, 'results', ['pdf', 'png'])
    print('Rendered results.pdf')


if __name__ == '__main__':
    main()
