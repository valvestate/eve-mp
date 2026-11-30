# Review-export checks

Version 3 clarifies table purposes and figure annotations and removes IQR bars
from the main figures. Matplotlib still renders the figures without TeX.
Checked on 30 November 2026; solver source and experimental records are
unchanged from version 1.

## Completed

- ZIP CRC checks and the per-file SHA-256 inventory passed.
- The privacy scan included the nested source and data archives. Private
  development files and machine identifiers are excluded or redacted;
  third-party licence notices are retained.
- All 302 main measured attempts reproduced the supplied CSV summaries,
  with outcomes 205 YES, 78 NO, six completed without a prespecified
  expected answer, and 13 timeouts.
- All six supplementary charging attempts were checked and analysed
  separately. Both median times and inclusive IQRs reproduced.
- The charging equilibrium certificate passed for all three capacities.
- All five table sources and four plot-data CSVs regenerated successfully.
- Both figures render as PDF and SVG using Matplotlib without LaTeX.
- Plotted medians and the single completed LTL run match the CSVs. The main
  figures use logarithmic axes and completion/timeout annotations, without
  timeout runtime points or IQR bars. Optional `--iqr` bars still match the CSVs.
- On version 1, 21 analysis tests passed.
- On version 1, 50 focused temporal tests passed: 47 parsing, direct GR(1), payoff and
  recurrence tests, plus three end-to-end tests comprising six real
  GR(1) E-/A-Nash command-line invocations.
- Executable Python syntax in source exports was compared with the
  originals after excluding docstrings and normalising redacted paths.
  String-literal spelling was normalised where needed to avoid invalid
  escape-sequence warnings without changing string values.

The development runtime was Windows with Python 3.12.14, NumPy 2.3.5,
SciPy 1.15.3, Z3 5.4.1 and python-igraph 1.0.0. Figure rendering used
Matplotlib 3.11.2. These versions are not historical experiment versions.

## Linux and container validation (30 November 2026)

The following results were reported for the unmodified version 3 package,
whose ZIP SHA-256 is
`9dc8f066aae04553058b17973ad502ce3429669ee027c406492cc1687e306651`.

- The inventory verified all 1268 packaged files before and after testing.
- All 302 main attempts and six supplementary attempts reproduced; all
  reference summaries, five tables and four plot-data CSVs matched.
- Both figures rendered as PDF and SVG without TeX. Local and container
  figures were byte-identical, and visual inspection found readable labels
  without overlaps.
- All 21 analysis, 63 focused temporal and 26 feasibility tests passed,
  with zero skips, failures or blocked checks.
- All three smoke cases returned the expected verdicts, with empty stderr.
- Docker runtime commands passed with networking disabled.

Versions: Python 3.12.13, Spot 2.15.1, python-igraph 1.0.0, NumPy 2.5.2,
SciPy 1.18.0, Z3 5.1.0 and Matplotlib 3.11.2. These are validation versions,
not a reconstruction of the historical main-suite environment.

Testing left nine diagnostic `automaton_*.hoa` files and local Python cache
directories. It did not regenerate parser tables or change packaged files.
Those generated files are excluded from this repository. No full benchmark
suite was rerun for validation.

## Remaining packaging step

Save the tested Docker image and assemble the final artifact bundle. The
repository documentation and ignore rules differ from the tested ZIP; solver
code, inputs, reproduction scripts and experimental records are unchanged.
