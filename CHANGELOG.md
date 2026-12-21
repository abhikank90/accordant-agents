# Changelog

All notable changes to this project are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Core coordination loop: `Agent` protocol, `Message` inbox type, `Conflict` model with
  a stable SHA-256 fingerprint, `Coordinator` with registration-time ownership checks,
  `targeted` / `full_rerun` / `broadcast` modes and an escape hatch to full re-run,
  `LifecycleTracker` (new, persisting, resolved, reopened) with a convergence summary,
  and `RunResult`. An event hook marks where the event bus will attach.

- Repository scaffold: packaging metadata (hatchling, MIT), `src/accordant_agents`
  package with `py.typed`, the `accordant` console script with `--version`,
  smoke tests, CI on Python 3.10 to 3.13, citation metadata (`CITATION.cff`,
  `codemeta.json`), and contributor documentation.
