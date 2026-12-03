#!/usr/bin/env bash
set -euo pipefail

if [ "$#" -ne 2 ]; then
    printf 'Usage: %s OWNER/REPO FEATURE:STORY[,FEATURE:STORY...]\nRead-only verification; no links are changed.\n' "$0" >&2
    exit 2
fi

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$SKILL_DIR/tools/link_stories_to_features.py" \
    --repo "$1" --links "$2" --verify-only --verbose
