#!/bin/bash
# Mark-XXXIX JARVIS — start script
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

# Activate venv
source .venv/bin/activate

# Load .env if present
if [ -f .env ]; then
  export $(grep -v '^#' .env | grep -v '^$' | xargs)
fi

echo ""
echo "  ╔══════════════════════════════════════╗"
echo "  ║     MARK-XXXIX  ·  JARVIS  ONLINE    ║"
echo "  ╚══════════════════════════════════════╝"
echo "  WebSocket → ws://localhost:8765/ws"
echo "  Health   → http://localhost:8765/health"
echo ""

python3 main.py
