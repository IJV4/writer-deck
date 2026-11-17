# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.2.0] - Unreleased

### Changed
- Long documents (over 2,000 lines) no longer re-wrap every line on each keystroke.
- A crash now exits with a failure code so the service restarts; errors while handling a key
  no longer stop the app.
- Deleted documents go to a `.trash` folder (newest 50 kept) instead of being removed.
- USB export syncs to disk after copying.

### Fixed
- Rename, move and "save as" refuse to overwrite an existing document.
- Saves are durable across power loss; recovery no longer depends on the clock.

### Developer
- Typing-contract tests and benchmark.
- `scripts/check.sh` (ruff, strict mypy, tests).
- CI workflow.

## [0.1.0]

Initial version. Its history is recorded in [docs/history/](docs/history/).
