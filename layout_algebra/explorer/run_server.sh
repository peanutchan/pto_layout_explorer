#!/usr/bin/env bash
# Start VF Layout Algebra Explorer on 0.0.0.0:8765
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$ROOT/../.." && pwd)"
if [[ -n "${PYTHON_BIN:-}" ]]; then
  PY="$PYTHON_BIN"
elif [[ -x "$REPO_ROOT/.venv/bin/python" ]]; then
  PY="$REPO_ROOT/.venv/bin/python"
elif [[ -x "/home/happybot/projects/venv-ptoas-vmi-0.1.3/bin/python" ]]; then
  PY="/home/happybot/projects/venv-ptoas-vmi-0.1.3/bin/python"
else
  PY="$(command -v python3)"
fi
HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8765}"
cd "$ROOT"
exec "$PY" -m uvicorn server.app:app --host "$HOST" --port "$PORT"
