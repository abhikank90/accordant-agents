# CLAUDE.md — working rules for accordant-agents

These rules apply to every agent or contributor working in this repository.

## Git and GitHub

- Commits are authored as **Abhishek Kankanala**. Check `git config user.name` before committing.
- Do **not** add `Co-Authored-By` trailers or any AI/Claude attribution to commits, PR titles, PR bodies, or code comments.
- Small, imperative commit messages (for example, `Add CLI version flag`).
- No `git commit --amend`, no rebase of pushed history, no force pushes.
- Never push to `main`. Work on feature branches and open pull requests.
- Do not create tags, releases, or PyPI uploads without explicit instruction.
- Do not change repository settings (branch protection, visibility, secrets, Actions permissions).
- Push using the `abhikank90` GitHub login. Do not change git or keychain configuration.

## Content hygiene

- Never commit keys, tokens, `.env` files, or credential material.
- Never commit absolute local paths (for example, paths under a home directory).
- Never commit study results or unpublished data.
- Do not name publication venues or journals in repository files.

## Technical standards

- Python **3.10+**. Package layout is `src/accordant_agents`. Build backend is **hatchling**.
- License is **MIT**, stored in `LICENSE.txt`.
- Core runtime dependencies are limited to the standard library and **pydantic**. Integrations live behind optional extras (`anthropic`, `openai`, `langchain`, `otel`).
- Before each commit, all of these must pass:
  - `ruff check .` and `ruff format --check .`
  - `mypy --strict src`
  - `pytest`

## When to stop

If a requested step would break any rule above, stop and report the conflict instead of working around it.
