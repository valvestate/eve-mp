# analysis/

`analyze_sweeps.py` turns runner records (`results.jsonl` plus session and
manifest) into `results.csv`, summary CSVs, SVG plots and a `sanity.json`
validation report. `artifact/reproduce_analysis.py` runs it on the paper's
records (`records/main/`) and compares the output with
`paper-assets/analysis/`.

`sample_data/` holds records of earlier development runs (the pilot, the
v1 final suite and a service rerun). They are the default input of
`analyze_sweeps.py` and the fixtures of `test_analyze_sweeps.py`. They are
**not** the records behind the paper's results, which come from the
optimised-solver rerun of 5-6 December 2026 and ship separately as
`eve-mp-records-cav2027.tar.gz`.
