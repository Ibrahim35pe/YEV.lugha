#!/usr/bin/env bash
# Build an installable Android APK from a YEV Studio app.
#   studio/scripts/build-apk.sh <file.yev> "<app name>" [options]
# Options, accepted source shapes, outputs and exit codes are
# documented in build_apk.py (run with --help for flags).
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$SCRIPT_DIR/build_apk.py" "$@"
