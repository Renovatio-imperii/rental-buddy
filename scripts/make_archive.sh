#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
PARENT_DIR="$(cd "$PROJECT_DIR/.." && pwd)"
ARCHIVE_PATH="$PARENT_DIR/Rental-Buddy-Hackathon-ready.tar.gz"

cd "$PROJECT_DIR"
python3 scripts/verify_package.py
cd "$PARENT_DIR"
tar --exclude='Rental-Buddy-Hackathon/.git' \
    --exclude='Rental-Buddy-Hackathon/__pycache__' \
    --exclude='Rental-Buddy-Hackathon/*/__pycache__' \
    --exclude='Rental-Buddy-Hackathon/harness/state/*.lock' \
    -czf "$ARCHIVE_PATH" Rental-Buddy-Hackathon
echo "Created $ARCHIVE_PATH"

