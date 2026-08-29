#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
SOURCE_FILE="$PROJECT_DIR/data/source/ura_rentals_history.db.gz"
TARGET_FILE="$PROJECT_DIR/data/source/ura_rentals_history.db"

if [[ -e "$TARGET_FILE" ]]; then
  echo "Refusing to overwrite existing $TARGET_FILE"
  exit 1
fi

gzip -dc "$SOURCE_FILE" > "$TARGET_FILE"
echo "Unpacked read-only historical source to $TARGET_FILE"

