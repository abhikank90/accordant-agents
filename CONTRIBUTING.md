# Contributing to accordant-agents

Thanks for your interest in the project. This document describes how to set up
a development environment, what checks a change must pass, and how to submit it.

Please also read [CLAUDE.md](CLAUDE.md), which records the repository's working rules.

## Setting up

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
```

Python 3.10 or newer is required.

## Checks

Every change must pass these before it is committed:

```bash
ruff check .
ruff format --check .
mypy --strict src
pytest --cov
```

`pytest --cov` enforces a 90% branch-coverage floor on the `accordant_agents`
package (configured in `pyproject.toml`).

To auto-format, run `ruff format .`.

## Branches and pull requests

- Do not push to `main`. Create a topic branch and open a pull request.
- Keep pull requests focused on one change.
- Describe what changed and how it was checked.

## Commits

- Use short, imperative subject lines, for example `Add CLI version flag`.
- Keep each commit small and self-contained.
- Do not rewrite published history: no amending pushed commits, no rebasing
  shared branches, and no force pushes.
- Do not add co-author trailers or tool attribution lines to commits.

## Releases

Releases (tags, GitHub releases, and PyPI uploads) are made by the maintainer
only. Do not tag or publish as part of a contribution.

## Licensing

By contributing, you agree that your contributions are licensed under the
MIT License in [LICENSE.txt](LICENSE.txt).
