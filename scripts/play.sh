#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

# Load optional local .env file
if [[ -f "$PROJECT_DIR/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$PROJECT_DIR/.env"
  set +a
fi

HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8080}"
CLIENT_ASSETS_DIR="${CLIENT_ASSETS_DIR:-$PROJECT_DIR/client_assets}"
AIR_ADL_PATH="${AIR_ADL_PATH:-}"
APP_XML="${APP_XML:-META-INF/AIR/application.xml}"
SAVE_PATH="${SAVE_PATH:-$PROJECT_DIR/data/save.json}"
BACKUP_DIR="${BACKUP_DIR:-$PROJECT_DIR/data/backups}"
LOG_FILE="${LOG_FILE:-$PROJECT_DIR/data/server.log}"
SKIP_TUTORIAL="${SKIP_TUTORIAL:-0}"

RESET_SAVE=false
SERVER_ONLY=false

usage() {
  cat <<EOF
Usage: $(basename "$0") [options]

Starts the local Battlefront Heroes preservation RPC server on localhost
and optionally launches your locally provided Adobe AIR client via Wine.

Options:
  --server-only    Start only the local RPC server in the foreground
  --reset-save     Back up current save.json and start a fresh local save
  --skip-tutorial  Start a fresh save skipping the initial tutorial
  -h, --help       Show this help message

Configuration:
  Copy .env.example to .env and adjust HOST, PORT, CLIENT_ASSETS_DIR, and AIR_ADL_PATH.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --server-only)
      SERVER_ONLY=true
      shift
      ;;
    --reset-save)
      RESET_SAVE=true
      shift
      ;;
    --skip-tutorial)
      SKIP_TUTORIAL="1"
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "[ERROR] Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

export HOST PORT CLIENT_ASSETS_DIR SAVE_PATH BACKUP_DIR SKIP_TUTORIAL

if [[ "$RESET_SAVE" == "true" && -f "$SAVE_PATH" ]]; then
  mkdir -p "$BACKUP_DIR"
  STAMP="$(date +%Y%m%d_%H%M%S)"
  cp "$SAVE_PATH" "$BACKUP_DIR/save_reset_${STAMP}.json"
  rm -f "$SAVE_PATH"
  echo "[INFO] Previous save backed up to $BACKUP_DIR/save_reset_${STAMP}.json"
fi

if [[ "$SERVER_ONLY" == "true" ]]; then
  echo "[INFO] Starting local RPC server at http://$HOST:$PORT/rpc/"
  exec python3 -u "$PROJECT_DIR/rpc_codec.py" --serve --host "$HOST" --port "$PORT"
fi

if [[ -z "$AIR_ADL_PATH" || ! -f "$AIR_ADL_PATH" ]]; then
  echo "[ERROR] AIR_ADL_PATH is not configured or does not exist: ${AIR_ADL_PATH:-<unset>}" >&2
  echo "        Set AIR_ADL_PATH in .env (or run with --server-only)." >&2
  exit 1
fi

if [[ ! -f "$CLIENT_ASSETS_DIR/$APP_XML" ]]; then
  echo "[ERROR] Client descriptor not found: $CLIENT_ASSETS_DIR/$APP_XML" >&2
  echo "        Place your legally obtained client files in $CLIENT_ASSETS_DIR (see README.md)." >&2
  exit 1
fi

mkdir -p "$(dirname "$LOG_FILE")"
SERVER_PID=""
cleanup() {
  if [[ -n "$SERVER_PID" ]] && kill -0 "$SERVER_PID" 2>/dev/null; then
    echo "[INFO] Stopping local RPC server (PID $SERVER_PID)..."
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "[INFO] Starting local RPC server at http://$HOST:$PORT/rpc/ (log: $LOG_FILE)..."
python3 -u "$PROJECT_DIR/rpc_codec.py" --serve --host "$HOST" --port "$PORT" >"$LOG_FILE" 2>&1 &
SERVER_PID=$!

READY=false
for _ in $(seq 1 40); do
  if ! kill -0 "$SERVER_PID" 2>/dev/null; then
    echo "[ERROR] Local server exited unexpectedly. Check $LOG_FILE" >&2
    exit 1
  fi
  if python3 -c "import socket; s=socket.create_connection(('$HOST', $PORT), 0.2); s.close()" 2>/dev/null; then
    READY=true
    break
  fi
  sleep 0.15
done

if [[ "$READY" != "true" ]]; then
  echo "[ERROR] Timed out waiting for server at $HOST:$PORT." >&2
  exit 1
fi

echo "[INFO] Launching Adobe AIR client via Wine..."
(
  cd "$CLIENT_ASSETS_DIR"
  wine "$AIR_ADL_PATH" -profile mobileDevice "$APP_XML" .
)
