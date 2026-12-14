#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
if [ ! -x .venv/bin/python ]; then
  echo 'Run: python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.lock'
  exit 1
fi
exec .venv/bin/python scripts/run.py "$@"
