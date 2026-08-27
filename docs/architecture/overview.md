# Architecture Overview

RevOps AI OS separates **deterministic calculation** from **generative
interpretation**. The engine computes; the LLM (optional) explains. The LLM
is never the source of truth for a metric, score, or finding.

## Pipeline

```
SOURCE DATA
    ↓
VALIDATION
    ↓
CANONICAL REVENUE DATA MODEL
    ↓
METRICS
    ↓
SCORING
    ↓
DETECTION
    ↓
AGENTS
    ↓
STRUCTURED FINDINGS
    ↓
OPTIONAL LLM INTERPRETATION
    ↓
ACTIONS
```

### Stage descriptions

- **Source data** — CSV exports supplied by the user (in the MVP), or
  synthetic datasets under `examples/datasets/`.
- **Validation** — Checks structure, types, and required fields before any
  data is trusted downstream. Implemented in `revops_core.validation`.
- **Canonical revenue data model** — Source data is mapped and normalized
  into a shared, versioned schema, independent of the originating CRM or
  export format. Implemented in `revops_core.mapping`,
  `revops_core.normalization`, and `revops_core.models`.
- **Metrics** — Deterministic calculations over the canonical model (e.g.
  pipeline coverage, conversion rates). Implemented in
  `revops_core.metrics`. No LLM involvement.
- **Scoring** — Deterministic scoring built on top of metrics. Implemented
  in `revops_core.scoring`. No LLM involvement.
- **Detection** — Rule- and statistics-based detection of signals worth
  surfacing. Implemented in `revops_core.detection`. No LLM involvement.
- **Agents** — Domain-specific orchestration over metrics, scores, and
  detected signals (e.g. the planned Pipeline Doctor agent, in
  `revops_core.agents.pipeline_doctor`). Agents assemble structured
  findings; they do not invent numbers.
- **Structured findings** — The deterministic output of the pipeline so
  far: numbers, signals, and their supporting evidence, in a well-defined
  schema. This is the boundary the LLM sits behind.
- **Optional LLM interpretation** — An LLM (`revops_core.llm`) may turn
  structured findings into plain-language explanations or narratives. It
  reads findings; it does not calculate them, and it is optional — the
  pipeline is fully usable without it.
- **Actions** — Recommendations or next steps derived from findings, for a
  human (in the MVP) to act on.

## Why this separation matters

LLMs are good at explaining and summarizing, but they are not reliable
sources of truth for arithmetic, statistics, or financial figures. Keeping
every metric, score, and detection deterministic means:

- Results are reproducible and auditable.
- The same input data always produces the same numbers.
- The LLM layer can be swapped, disabled, or removed entirely without
  affecting correctness of the underlying analysis.

This document describes the target architecture. BUILD 0 establishes the
repository structure only; individual stages are implemented in later
builds.
