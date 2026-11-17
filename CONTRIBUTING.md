# Contributing

## Checks

Run everything CI runs (ruff, strict mypy, pytest) before sending a change:

```bash
source venv/bin/activate
scripts/check.sh
```

## Typing contract

The typing-contract tests (`tests/test_typing_contract.py`, `tests/typing_harness.py`) and the
benchmark baseline (`docs/perf/baseline-desktop.json`) are not edited to make a change pass. If
one of them fails, fix the change; see `docs/perf/README.md`.

## Licensing

The project is GPL-3.0-or-later. Outside contributions are accepted only with a signed
contributor licence agreement, so the project keeps the ability to relicense. No such agreement
exists yet, so pull requests will wait until one does.
