#!/usr/bin/env bash
# Local CI: the same gates as .github/workflows/ci.yml. Run it before every push (CLAUDE.md, P3).
# The last line is "CI PASSED" only if every gate passed; push behind that condition, never after a tail.
set -euo pipefail
cd "$(dirname "$0")/.."

PY="${PY:-$PWD/web/.venv/bin/python}"
[ -x "$PY" ] || PY="$(command -v python3)"
case "$PY" in /*) ;; *) PY="$PWD/$PY" ;; esac      # absolute: the tests run from web/
echo "== python: $("$PY" --version 2>&1)"

echo "== lint (ruff)"
"$PY" -m ruff check web scripts

echo "== shell syntax"
for f in scripts/*.sh; do bash -n "$f"; done

echo "== file size (ratchet)"
"$PY" scripts/check_file_size.py --selftest
"$PY" scripts/check_file_size.py

echo "== tests"
(cd web && "$PY" -m pytest)
echo "CI PASSED"
