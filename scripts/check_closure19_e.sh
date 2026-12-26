#!/bin/sh
# Closure batch 19 track E check (see
# scripts/check_closure19_e.py).
exec python3 "$(dirname "$0")/check_closure19_e.py" "$@"
