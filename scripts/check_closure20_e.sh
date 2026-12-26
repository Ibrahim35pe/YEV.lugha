#!/bin/sh
# Closure batch 20 track E check (see
# scripts/check_closure20_e.py).
exec python3 "$(dirname "$0")/check_closure20_e.py" "$@"
