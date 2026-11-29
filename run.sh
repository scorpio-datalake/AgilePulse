#!/usr/bin/env bash
set -euo pipefail

uv sync
uv run pytest
exec uv run uvicorn app.main:create_app \
  --factory \
  --reload \
  --reload-dir app \
  --reload-include '*.html' \
  --reload-include '*.css' \
  --reload-include '*.js' \
  --host 127.0.0.1 \
  --port 8000
