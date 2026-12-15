# Paper assets

The tables, figures and figure data of the CAV 2027 paper, and the scripts
that produce them from the experiment records (`records/`, shipped as the
archive `eve-mp-records-cav2027.tar.gz`). `scripts/reproduce_paper.py` runs
everything below in a fresh output directory and compares the results with
the files committed here. `docs/paper-mapping.md` maps each item of the
paper to its records and script.

| File | In the paper | Produced by |
|---|---|---|
| `tables/outcomes.tex` | Table `tab:final-outcomes` (`\input`) | `tables/generate_tables.py` |
| `tables/temporal_comparison.tex` | Table `tab:temporal-comparison` (`\input`) | `tables/generate_tables.py` |
| `tables/charging.tex` | Table `tab:charge-enash` (`\input`) | `tables/generate_tables.py` |
| `tables/performance.tex` | Table `tab:performance` (`\input`) | `tables/generate_tables.py` |
| `tables/praline_results.tex` | Table `tab:praline-results` (inline in `main.tex`) | `tables/generate_tables.py` |
| `tables/praline.tex` | Table `tab:praline`, App. E (inline) | `tables/generate_tables.py` |
| `tables/ablation.tex` | Table `tab:ablation`, App. G (inline) | `tables/generate_tables.py` |
| `figures/results.pdf` | Fig. `fig:results` | `figures/plot_results.py` from `temporal_formula.csv`, `cycle.csv` |
| `figures/appendix.pdf` | Fig. `fig:appendix` | `figures/plot_appendix.py` from `temporal_arena.csv`, `corridor.csv`, `corridor_ext.csv`, `charge_share.csv`, `praline.csv` |
| `figures/{cycle,corridor,temporal_arena,temporal_formula}.csv` | figure data | `figures/generate_data.py` (from the main-suite summary) |
| `figures/{corridor_ext,charge_share,praline}.csv` | figure data | `figures/generate_appendix_data.py` |
| `claims/check_claims.py` | numbers quoted in the text | recomputes them from the records |
| `analysis/main/`, `analysis/extension/` | reference analysis | `analysis/analyze_sweeps.py` (via `artifact/reproduce_analysis.py`) |
| `paper_records.py` | | helpers shared by the scripts above |

The `.tex` and `.pdf` files are the paper's own copies (paper repository,
commit `1de8ff1` of 7 December 2026); the three inline tables were cut from
its `main.tex`. The generators reproduce the tables byte for byte. The PNG
files are previews written by the plotting scripts.

The tables and figures of earlier drafts (`phases`, `input_sizes`,
`query_costs`, `thresholds`, `scaling.pdf`, `temporal.pdf`) are not used by
the paper and were removed; their content is in the analysis CSVs and in
the claims (for example, the PUNISH-THRESHOLD answers).

Only the Python standard library is needed, except for the two plotting
scripts, which need Matplotlib (3.11.2 in the Docker image). The plotting
scripts write next to themselves, so run them on a copy, as
`scripts/reproduce_paper.py --plots` does.
