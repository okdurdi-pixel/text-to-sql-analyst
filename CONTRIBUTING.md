# Contributing to Queryline

Thanks for looking. This is a small, stdlib-first Python project; keep it that way.

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e . ruff
make test
make demo
```

## Ground rules

- No runtime dependencies without a written justification in `docs/DECISIONS.md`.
- Every behaviour change needs a test; edge cases are the point, not an afterthought.
- Truthful labelling: simulated or mocked inputs must be labelled as such in code,
  output, and docs. No invented metrics, no framework claims that are not in the code.
- Run `ruff check src tests demo.py` before opening a PR.
- Keep the web demo (`web/index.html`) self-contained: no external assets beyond fonts.

## Pull requests

Describe what changed, why, and how you verified it (test output). Small PRs merge faster.
