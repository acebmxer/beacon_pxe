## What this changes

<!-- One or two sentences. What does a user get, or what breaks less? -->

## Why

<!-- The problem behind the change. Link an issue if there is one (Fixes #N). -->

## Checklist

Tick only what you actually did. An optimistic tick is a false claim about
the state of the repository; leave the rest unticked with a note saying why.

- [ ] This pull request targets `dev`, not `main`
- [ ] `CHANGELOG.md` has an entry under `[Unreleased]` (skip for repository
      plumbing: CI config, templates, editor settings)
- [ ] README and `docs/` updated alongside the code
- [ ] A test covers the fix (bug fixes)
- [ ] `ruff check .`, `ruff format --check .` and `python -m pytest -ra` pass in
      `web/`

## Testing

<!-- What you actually ran, and what you did not. If a path was only reasoned
     about rather than exercised, say so here. -->
