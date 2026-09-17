#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PYTHONPATH="$(pwd)/backend"
# One API process + one bounded review worker. Never ingest PDFs on startup.
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1 --no-access-log
