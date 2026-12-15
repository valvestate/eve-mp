"""Render the four-panel figure of the appendix from the exported CSVs."""
import csv
import math
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator

import plot_figures as pf

HERE = Path(__file__).resolve().parent
QUERIES = ('nonemptiness', 'e_nash', 'a_nash')


def rows(name):
    with (HERE / name).open(encoding='utf-8', newline='') as source:
        return list(csv.DictReader(source))


def plain(axis, title, xlabel, limits, ticks, ylim=(0.5, 450)):
    pf.axis_style(axis, title, xlabel, limits, ticks)
    axis.set_ylim(*ylim)
    axis.tick_params(labelsize=6.5)


def main():
    plt.rcParams.update({'text.usetex': False, 'font.family': 'DejaVu Serif',
                         'font.size': 7, 'axes.titlesize': 7, 'axes.labelsize': 7,
                         'mathtext.fontset': 'dejavuserif', 'svg.hashsalt': 'eve-mp-figures-v1',
                         'pdf.fonttype': 42})
    fig, axes = plt.subplots(2, 2, figsize=(4.85, 4.3))
    fig.subplots_adjust(left=0.1, right=0.975, bottom=0.08, top=0.95, wspace=0.22, hspace=0.62)
    (a, b), (c, d) = axes

    # (a) Arena size for the two temporal checkers.
    arena = pf.read_data(HERE / 'temporal_arena.csv', ('ltl', 'gr1'))
    plain(a, '(a) ROBOT-CORRIDOR-SERVICE ($a=g=1$)', 'Checkpoints $m$', (1, 17), [2, 4, 8, 12, 16])
    for name in ('ltl', 'gr1'):
        pf.plot_series(a, arena, name)
    a.set_ylabel('Time (s)')
    a.legend(handles=[Line2D([], [], color=pf.STYLES['ltl'][1], marker='o', markersize=3, label='General LTL (Spot)'),
                      Line2D([], [], color=pf.STYLES['gr1'][1], marker='s', markersize=3, label='Direct GR(1)')],
             loc='upper left', bbox_to_anchor=(0, 0.9), frameon=False, fontsize=6.5, handlelength=1.4)

    # (b) ROBOT-CORRIDOR up to m = 64.
    corridor = pf.read_data(HERE / 'corridor.csv', QUERIES)
    ext = rows('corridor_ext.csv')
    plain(b, '(b) ROBOT-CORRIDOR', 'Checkpoints $m$', (0, 66), [2, 16, 32, 48, 64])
    for name in QUERIES:
        label, color, marker = pf.STYLES[name]
        x = [r['x'] for r in corridor] + [float(r['m']) for r in ext]
        y = [r[f'{name}_median'] for r in corridor] + [float(r[name]) for r in ext]
        b.plot(x, y, color=color, marker=marker, markersize=2.5, linewidth=1.0, label=label, zorder=3)
    b.legend(loc='upper left', bbox_to_anchor=(0, 0.9), frameon=False, fontsize=6.5, handlelength=1.4)

    # (c) CHARGE-SHARE as the battery grows.
    charge = rows('charge_share.csv')
    plain(c, '(c) CHARGE-SHARE', 'Battery capacity $b$', (1.6, 7.4), range(2, 8))
    for name in QUERIES:
        label, color, marker = pf.STYLES[name]
        c.plot([float(r['b']) for r in charge], [float(r[name]) for r in charge],
               color=color, marker=marker, markersize=3, linewidth=1.1, label=label, zorder=3)
    c.axvspan(6.5, 7.4, color='#eeeeee', zorder=0)
    c.text(6.95, 30, 'timed\nout', ha='center', va='center', fontsize=6.5)
    c.set_ylabel('Time (s)')
    c.legend(loc='upper left', bbox_to_anchor=(0, 0.9), frameon=False, fontsize=6.5, handlelength=1.4)

    # (d) PRALINE against EVE-MP on the PRALINE games.
    games = rows('praline.csv')
    d.set(title='(d) Games from PRALINE', xlabel='States', xscale='log', yscale='log',
          xlim=(3.5, 320), ylim=(0.002, 300))
    d.yaxis.set_major_locator(FixedLocator([0.01, 0.1, 1, 10, 100]))
    d.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f'{value:g}'))
    d.yaxis.set_minor_locator(NullLocator())
    d.xaxis.set_major_locator(FixedLocator([5, 10, 30, 100, 300]))
    d.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f'{value:g}'))
    d.xaxis.set_minor_locator(NullLocator())
    d.grid(which='major', color='#dddddd', linewidth=0.5)
    d.set_axisbelow(True)
    d.spines[['top', 'right']].set_visible(False)
    d.tick_params(direction='out', labelsize=6.5)
    for game, marker in (('power', 'o'), ('medium', '^')):
        sel = [g for g in games if g['game'] == game]
        xs = [float(g['states']) for g in sel]
        lo = [float(g['evemp_min']) for g in sel]
        hi = [float(g['evemp_max']) for g in sel]
        mid = [(l + h) / 2 for l, h in zip(lo, hi)]
        d.errorbar(xs, mid, yerr=[[m - l for m, l in zip(mid, lo)], [h - m for m, h in zip(mid, hi)]],
                   color='#d55e00', marker=marker, markersize=3, linestyle='none', elinewidth=0.8, capsize=1.5)
        d.plot(xs, [float(g['praline']) for g in sel], color='#0072b2', marker=marker,
               markersize=3, linestyle='none')
    d.legend(handles=[Line2D([], [], color='#d55e00', marker='s', linestyle='none', markersize=3, label='EVE-MP (one query)'),
                      Line2D([], [], color='#0072b2', marker='s', linestyle='none', markersize=3, label='PRALINE (all equilibria)'),
                      Line2D([], [], color='black', marker='o', linestyle='none', markersize=3, label='power control'),
                      Line2D([], [], color='black', marker='^', linestyle='none', markersize=3, label='medium access')],
             loc='upper left', bbox_to_anchor=(0, 0.93), frameon=False, fontsize=6, handlelength=1.0, ncol=1, labelspacing=0.3)
    pf.save(fig, HERE, 'appendix', ['pdf', 'png'])
    print('Rendered appendix.pdf')


if __name__ == '__main__':
    main()
