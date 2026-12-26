#!/bin/sh
# Closure batch 19 track B checks (stages 4-7).
# The check logic lives in check_closure19_b.py (repo convention:
# Python oracle comparisons against sqlite3); this wrapper is the
# documented entry point.
set -eu
cd "$(dirname "$0")/.."
mkdir -p target/check-tmp
TMPDIR="${TMPDIR:-$PWD/target/check-tmp}" exec python3 scripts/check_closure19_b.py "$@"
