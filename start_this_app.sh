#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
    printf '%s\n' 'Virtual environment not found. See the one-time setup in README.md.' >&2
    exit 1
fi

export BIND_ADDRESS="${BIND_ADDRESS:-0.0.0.0}"
export PORT="${PORT:-8081}"
printf 'Starting WinKeyer Web Macros on port %s. Press Ctrl+C to stop.\n' "$PORT"
exec .venv/bin/python app.py
