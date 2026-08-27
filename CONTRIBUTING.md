# Contributing to RevOps AI OS

Thanks for your interest in contributing. This project is in an early,
pre-alpha stage (see `README.md` for current status), so expect the
structure and APIs to change.

## Project principles

- **Deterministic-first.** Metrics, scores, and statistical calculations
  are computed by the deterministic engine (`packages/revops_core`), never
  by an LLM. LLMs may only explain or summarize results that already exist.
- **Local-first, CSV-first.** BUILD 0 has no database, no auth, and no CRM
  integrations. Keep changes aligned with that scope unless a build
  explicitly extends it.
- **No real customer data.** See `SECURITY.md`. Use synthetic data in
  `examples/datasets/` for tests, issues, and examples.

## Development setup

This project uses [`uv`](https://github.com/astral-sh/uv) to manage the
Python environment.

```bash
uv sync --extra dev
uv run pytest
```

## Making changes

1. Open an issue describing the change before starting significant work.
2. Keep pull requests scoped to a single build/feature.
3. Add or update tests for any behavior change.
4. Ensure `uv run pytest` passes before opening a pull request.

## Code style

- Python 3.11+, type-annotated where practical.
- Prefer small, well-named modules over large ones.
- Avoid adding dependencies, especially AI/agent frameworks, without
  discussion — see `docs/architecture/overview.md` for why the engine
  stays deterministic.
