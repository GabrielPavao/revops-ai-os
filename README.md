# RevOps AI OS

**Open-source Revenue Intelligence for B2B companies.**

> ⚠️ **Early-stage project.** RevOps AI OS is in pre-alpha (BUILD 1). It
> currently provides the repository foundation plus a synthetic demo
> dataset generator — no validation, canonical data model, metrics,
> scoring, or agents are implemented yet. See
> [Current Status](#current-status) below before expecting any
> functionality.

## What this is

RevOps AI OS is an open-source framework for turning raw revenue data
(pipeline, CRM exports, etc.) into structured, trustworthy findings —
without relying on an LLM to "guess" at numbers.

## The problem it solves

Revenue teams sit on data (deal stages, pipeline history, activity logs)
that could reveal real problems — deals stalling, coverage gaps, reps
trending off pace — but turning that data into a trustworthy answer today
usually means either:

- a manual, spreadsheet-driven analysis that doesn't scale, or
- an AI tool that summarizes the data in natural language but can't be
  trusted to get the arithmetic right.

RevOps AI OS aims to close that gap with a pipeline that computes metrics
deterministically first, and only optionally uses an LLM to explain the
results in plain language.

## Core philosophy

**LLMs explain. The deterministic engine calculates.**

An LLM is never the source of truth for a financial metric, a pipeline
metric, a score, or a statistical calculation in this project. All of that
is computed by ordinary, testable, deterministic code. An LLM, if used at
all, sits downstream of that calculation and turns already-correct
structured findings into a plain-language explanation.

See [`docs/architecture/overview.md`](docs/architecture/overview.md) for
the full pipeline this implies:

```
SOURCE DATA → VALIDATION → CANONICAL REVENUE DATA MODEL → METRICS →
SCORING → DETECTION → AGENTS → STRUCTURED FINDINGS →
OPTIONAL LLM INTERPRETATION → ACTIONS
```

## Current status

**BUILD 0 — Repository Foundation** established the project layout,
Python packaging, and contribution/security policies.

**BUILD 1 — Synthetic Golden Dataset Generator** (current) adds a
deterministic generator for a fully synthetic B2B demo company
("Northstar Cloud") producing three benchmark datasets — a healthy
pipeline, a pipeline with 12 intentionally planted anomalies, and a
deliberately low-quality/incomplete one — plus machine-readable golden
truth for testing future stages against known answers. See
[`docs/data-model/demo-datasets.md`](docs/data-model/demo-datasets.md).

Nothing in this repository yet reads a *real* CSV, computes a metric, or
produces a finding. There is no CRM integration, no authentication, no
billing, no database, no frontend, and no LLM integration yet — those
remain out of scope until later builds.

## Architecture overview

The codebase is organized as:

- `packages/revops_core/` — the deterministic engine (ingestion, mapping,
  validation, normalization, metrics, scoring, detection, agents,
  reporting), plus an optional `llm/` layer for interpretation.
- `services/api/` — a future FastAPI service (not implemented yet).
- `apps/web/` — a future Next.js frontend (not implemented yet).
- `examples/` — synthetic datasets, golden-truth expected outputs, and
  example reports, for testing and demos without real customer data.
- `scripts/` — developer and demo-data tooling.
- `docs/` — architecture, agent, metric, and data-model documentation.

## Planned: Pipeline Doctor

Pipeline Doctor is a planned agent (`revops_core.agents.pipeline_doctor`)
that will diagnose pipeline health issues — coverage gaps, stalled deals,
conversion problems — from the deterministic metrics and detected signals
produced upstream of it. **It is not implemented in BUILD 0.**

## Local-first principle

RevOps AI OS is designed to run on your own machine, over your own data,
with no required external service. The MVP is CSV-first: you bring CSV
exports, the engine computes metrics locally. Any LLM usage is optional
and explicit (see `.env.example`), not required for the deterministic
parts of the pipeline to work.

## Roadmap

- **BUILD 0 — Repository Foundation** *(done)*
- **BUILD 1 — Synthetic Golden Dataset Generator** *(this build)*
- **BUILD 2 — Canonical Revenue Data Model (CRDM)** *(next)*
- Future builds: metrics engine, scoring, detection, Pipeline Doctor
  agent, optional LLM interpretation layer, API, and web frontend.

This roadmap reflects current intent and may change.

## Contribution status

The project is not yet accepting external contributions in a structured
way — the foundation is still being laid. Once the core pipeline exists,
`CONTRIBUTING.md` will be the source of truth for how to get involved. In
the meantime, feel free to open issues.

## License

License decision is pending. Do not assume any particular license until
one is added to this repository.
