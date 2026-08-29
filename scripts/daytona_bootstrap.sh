#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
PORT_VALUE="${PORT:-8000}"

cd "$PROJECT_DIR"
python3 scripts/verify_package.py
python3 -m unittest discover -s tests -v
exec python3 -m rental_buddy.server --host 0.0.0.0 --port "$PORT_VALUE"

