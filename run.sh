#!/usr/bin/env bash
# Mark XXXIX — JARVIS launcher for macOS
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$SCRIPT_DIR/venv/bin/python"

if [ ! -f "$VENV" ]; then
    echo "❌ Virtual environment not found. Run setup first:"
    echo "   python3 -m venv venv && venv/bin/pip install -r requirements.txt && venv/bin/playwright install chromium"
    exit 1
fi

cd "$SCRIPT_DIR"
exec "$VENV" main.py "$@"
