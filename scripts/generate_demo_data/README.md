# generate_demo_data

Deterministic generator for the Northstar Cloud synthetic demo datasets.
See [`docs/data-model/demo-datasets.md`](../../docs/data-model/demo-datasets.md)
for what these datasets are and why they exist -- this file is the
developer-facing command reference.

## Regenerate the official datasets

From the repository root:

```
python -m scripts.generate_demo_data --seed 42
```

This overwrites:

- `examples/datasets/demo-b2b-healthy.csv`
- `examples/datasets/demo-b2b-problematic.csv`
- `examples/datasets/demo-b2b-poor-data.csv`
- `examples/golden_truth/healthy-truth.json`
- `examples/golden_truth/problematic-truth.json`
- `examples/golden_truth/poor-data-truth.json`

`--seed 42` is also the default, so a bare `python -m scripts.generate_demo_data`
does the same thing. Re-running with the same seed reproduces
byte-identical files.

## Options

```
python -m scripts.generate_demo_data \
  --seed 42 \
  --datasets-dir examples/datasets \
  --truth-dir examples/golden_truth
```

| Flag | Default | Meaning |
|---|---|---|
| `--seed` | `42` | Random seed. Same seed + same code = identical output. |
| `--datasets-dir` | `examples/datasets` | Output directory for the 3 CSVs. |
| `--truth-dir` | `examples/golden_truth` | Output directory for the 3 golden-truth JSON files. |

Point `--datasets-dir`/`--truth-dir` at a scratch directory to generate a
throwaway copy without touching the committed official datasets (this is
how the test suite verifies determinism).

## Module layout

- `config.py` -- every constant (company profile, stages, owners,
  sources, segments, the fixed analysis-date reference, the CSV column
  order).
- `common.py` -- shared sampling/formatting helpers and the `RoundRobin`
  / `Sequencer` utilities used to keep distributions (owner, source)
  free of sampling noise.
- `healthy.py`, `problematic.py`, `poor_data.py` -- one builder module per
  dataset. `problematic.py` is the most involved: each of its 12 planted
  anomalies is built and mutated deliberately (see the module docstring
  for an anomaly -> function map), never left to chance.
- `checks.py` -- the minimal, planted-property-only calculations (e.g.
  "top-5 open pipeline concentration", "win rate by recency cohort")
  needed to verify what was planted. Not a metrics engine -- scoped
  strictly to what BUILD 1's tests and golden truth need.
- `golden_truth.py` -- builds the three `examples/golden_truth/*.json`
  files from the generated rows plus the anomaly metadata `problematic.py`
  returns.
- `cli.py` / `__main__.py` -- the `python -m scripts.generate_demo_data`
  entry point.

## Tests

```
python -m pytest tests/test_generate_demo_data.py -v
```
