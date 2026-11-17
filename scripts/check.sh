#!/usr/bin/env bash
# One command for lint, strict types and tests. Stops at the first failure.
# Run with the project venv active (CI sets up its own environment).
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

ruff check .
mypy --strict writerdeck main.py
python -m pytest -q
