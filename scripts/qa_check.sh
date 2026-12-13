#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
STEPS=1500
SEED=20260416

if [[ "${1:-}" == "--deep" ]]; then
  STEPS=5000
fi

echo "[1/4] Syntax check (py_compile)..."
python3 -m py_compile \
  "$PROJECT_DIR/rpc_codec.py" \
  "$PROJECT_DIR/game_data.py" \
  "$PROJECT_DIR/server/"*.py \
  "$PROJECT_DIR/scripts/"*.py \
  "$PROJECT_DIR/tests/"*.py

echo "[2/4] APK extractor unit tests..."
python3 "$PROJECT_DIR/tests/test_setup_from_apk.py"

echo "[3/4] End-to-end RPC protocol tests..."
python3 "$PROJECT_DIR/tests/test_rpc_server.py"

echo "[4/4] Stateful chaos fuzzer (steps=$STEPS, seed=$SEED)..."
python3 "$PROJECT_DIR/tests/qa_fuzzer.py" --steps "$STEPS" --seed "$SEED"

echo "[OK] All local emulator checks passed."
