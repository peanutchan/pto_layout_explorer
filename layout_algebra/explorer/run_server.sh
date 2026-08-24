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
if [[ -z "${PTO_VMI_ROOT:-}" && -d /home/happybot/projects/pto-vmi ]]; then
  export PTO_VMI_ROOT=/home/happybot/projects/pto-vmi
fi

if [[ -f "$ROOT/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/.env"
  set +a
fi

# HTTP Basic Auth — enabled whenever a password is set.
export EXPLORER_AUTH_USER="${EXPLORER_AUTH_USER:-explorer}"
if [[ -z "${EXPLORER_AUTH_PASSWORD:-}" && -z "${EXPLORER_BASIC_AUTH:-}" && -z "${EXPLORER_AUTH_DISABLED:-}" ]]; then
  AUTH_FILE="$ROOT/.explorer_auth"
  if [[ -f "$AUTH_FILE" ]]; then
    # shellcheck disable=SC1090
    source "$AUTH_FILE"
  else
    EXPLORER_AUTH_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(12))')"
    umask 077
    printf 'EXPLORER_AUTH_USER=%s\nEXPLORER_AUTH_PASSWORD=%s\n' \
      "$EXPLORER_AUTH_USER" "$EXPLORER_AUTH_PASSWORD" >"$AUTH_FILE"
    echo "explorer auth: wrote $AUTH_FILE (user=${EXPLORER_AUTH_USER})" >&2
  fi
  export EXPLORER_AUTH_USER EXPLORER_AUTH_PASSWORD
fi

if [[ -n "${EXPLORER_AUTH_PASSWORD:-}${EXPLORER_BASIC_AUTH:-}" && -z "${EXPLORER_AUTH_DISABLED:-}" ]]; then
  echo "explorer auth: HTTP Basic enabled (user=${EXPLORER_AUTH_USER:-from EXPLORER_BASIC_AUTH})" >&2
else
  echo "explorer auth: DISABLED (open LAN access)" >&2
fi

cd "$ROOT"
exec "$PY" -m uvicorn server.app:app --host "$HOST" --port "$PORT"
