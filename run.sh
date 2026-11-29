#!/usr/bin/env bash
set -euo pipefail

uv sync
uv run pytest

# A leftover reload server keeps the port open and the next start exits
# with "address already in use". Stop every listener before binding.
port=8000
pids=$(ss -ltnp "sport = :${port}" 2>/dev/null | grep -oE 'pid=[0-9]+' | cut -d= -f2 | sort -u || true)
if [[ -n "${pids}" ]]; then
  echo "Stopping processes on port ${port}: ${pids//$'\n'/ }"
  # shellcheck disable=SC2086
  kill ${pids} 2>/dev/null || true
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    pids=$(ss -ltnp "sport = :${port}" 2>/dev/null | grep -oE 'pid=[0-9]+' | cut -d= -f2 | sort -u || true)
    [[ -z "${pids}" ]] && break
    sleep 0.2
  done
  if [[ -n "${pids}" ]]; then
    echo "Force-stopping processes still on port ${port}: ${pids//$'\n'/ }"
    # shellcheck disable=SC2086
    kill -9 ${pids} 2>/dev/null || true
  fi
fi

exec uv run uvicorn app.main:create_app \
  --factory \
  --reload \
  --reload-dir app \
  --reload-include '*.html' \
  --reload-include '*.css' \
  --reload-include '*.js' \
  --host 127.0.0.1 \
  --port 8000
