#!/bin/sh
# Closure batch 19 track C checks (stages 8-11).
# Sequential; scratch under target/check-tmp.
set -eu
cd "$(dirname "$0")/.."
mkdir -p target/check-tmp
TMPDIR="$PWD/target/check-tmp" exec python3 scripts/check_closure19_c.py "$@"
