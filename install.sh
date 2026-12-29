#!/usr/bin/env bash
# One-command local install: build yevc and put it on PATH.
# Usage: ./install.sh [install-dir]   (default: ~/.local/bin)
set -euo pipefail
cd "$(dirname "$0")"
DEST="${1:-$HOME/.local/bin}"
if ! command -v cargo >/dev/null 2>&1; then
  echo "error: cargo (Rust) is required to build the Stage 0 compiler" >&2
  echo "install Rust from https://rustup.rs then re-run ./install.sh" >&2
  exit 1
fi
cargo build --release --bin yevc
mkdir -p "$DEST"
install -m 0755 target/release/yevc "$DEST/yevc"
echo "installed: $DEST/yevc"
"$DEST/yevc" --help | head -1
case ":$PATH:" in
  *":$DEST:"*) ;;
  *) echo "note: add $DEST to PATH to run yevc from anywhere" ;;
esac
echo "next: yevc new myapp && cd myapp && yevc run && yevc test ."
