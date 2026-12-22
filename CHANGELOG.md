# Changelog

All notable changes to this project are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.2] - 2026-12-22

### Fixed

- Empty and cut-off model replies raise `ModelReplyError` in all three adapters instead
  of passing through. A reply counts as cut off when the provider reports a stop reason
  of `length` or `max_tokens`, and as empty when it has no text. Before this, a reasoning
  model that spent its whole token budget could return empty text, and the run still
  reported convergence.

## [0.1.1] - 2026-12-22

### Fixed

- The `anthropic` extra is pinned below 1.0. Newer SDKs removed the `temperature`
  parameter that the adapter sends, so calls failed after a fresh install.
- The OpenAI and LangChain adapters are tested offline against the installed SDKs
  through a local stub server, and the Anthropic request is checked against the SDK
  signature.

## [0.1.0] - 2026-12-22

### Added

- Core coordination loop: `Agent` protocol, `Message` inbox type, `Conflict` model with
  a stable SHA-256 fingerprint, `Coordinator` with registration-time ownership checks,
  `targeted` / `full_rerun` / `broadcast` modes and an escape hatch to full re-run,
  `LifecycleTracker` (new, persisting, resolved, reopened) with a convergence summary,
  and `RunResult`. An event hook marks where the event bus will attach.
- Model layer: `ModelClient` protocol (async `complete`, returns text and token usage),
  `ModelRegistry` (agent `model` names resolve through it; unknown names raise
  `UnknownModelError`), `CostTracker` with a user-supplied `PriceTable` (empty by default,
  so unpriced calls are counted rather than costed at zero), and per-agent and per-model
  summaries.
- Adapters, each imported lazily behind its own extra: `AnthropicClient` (`anthropic`),
  `OpenAIClient` with `base_url` for OpenAI-compatible servers (`openai`), and
  `LangChainClient` for any LangChain chat model (`langchain`). Clients are built with
  the caller's own keys; the package ships none.
- Observability: typed `Event`s for run, round, agent run, rule check, conflict, routed
  message, re-run, lifecycle change, escape hatch and model call, delivered through an
  `EventBus` to pluggable sinks. The default sink writes JSON lines to the
  `accordant_agents.events` logger. Prompts and outputs are withheld unless
  `capture_content=True`. Model calls are attributed to the run, round and agent
  through `observe_costs` and `run_scope`. `OpenTelemetrySink` (extra `otel`) emits a
  root span per run with timed child spans. A failed run still reports `run_finished`
  with error status.

- Hybrid detection: `HybridDetector` asks a model for candidate conflicts as strict JSON
  and confirms each one with a deterministic validator (`RuleBackedValidator`,
  `SumLimitValidator`, or your own `Validator`). Malformed output and unverifiable
  candidates are rejected and never routed. Confirmed conflicts carry fingerprints that
  match rule-detected ones. `Coordinator(hybrid=...)` merges them each round and requires
  an owner for every hybrid constraint type. Detection emits `conflict_proposed`,
  `conflict_confirmed` and `conflict_rejected` events with model, token and cost fields.
- Examples: `examples/incident_response`, `examples/video_production` and
  `examples/home_renovation`. Each has model-driven agents that call their models through
  the `ModelRegistry`, and rules that route conflicts back to the owning agent. Each runs
  offline with `--offline`, and its tests use fake model clients only.
- Examples: `examples/travel` rebuilds the Voyager-TPF travel planner on the library. Intent parsing and the summary call models through the `ModelRegistry`, and the budget rule matches Voyager-TPF's guardrail arithmetic. Tests cover it. A parity test checks the budget numbers against recorded Voyager-TPF inventory when `VOYAGER_TPF_FIXTURES` is set, and is skipped otherwise.
- Repository scaffold: packaging metadata (hatchling, MIT), `src/accordant_agents`
  package with `py.typed`, the `accordant` console script with `--version`,
  smoke tests, CI on Python 3.10 to 3.13, citation metadata (`CITATION.cff`,
  `codemeta.json`), and contributor documentation.
- Examples: incident response, video production, travel and home renovation, each with
  scenario documentation, scripted offline replies, and a `demo` entry point.
- Command line: `accordant run examples/<name>` runs a bundled example offline by default
  (`--live` uses a model named by `EXAMPLE_MODEL`) and prints the event trace and summary.
- Documentation: a rewritten README with a runnable usage example and an offline
  quickstart, guides for concepts, observability and the model map, and an API reference
  generated from docstrings by `scripts/build_api_docs.py`.
