#!/bin/sh
# Run in a private prefix. A failed reinstall must preserve the working CLI.
set -eu
cd "$(dirname "$0")/.."
work=$(mktemp -d "${TMPDIR:-/tmp}/zroship-install.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM
export ZROSHIP_BIN_DIR="$work/private bin"
archive="$work/test.tar.gz"
tar -czf "$archive" -C target zroship
if command -v sha256sum >/dev/null; then
  sha256sum "$archive" >"$archive.sha256"
else
  shasum -a 256 "$archive" >"$archive.sha256"
fi
sh install.sh --archive "$archive" >/dev/null
cmp "$ZROSHIP_BIN_DIR/zroship" target/zroship
printf bad >>"$archive"
if sh install.sh --archive "$archive" 2>"$work/log"; then exit 1; fi
grep -q 'SHA-256 mismatch' "$work/log"
cmp "$ZROSHIP_BIN_DIR/zroship" target/zroship
test -z "$(find "$ZROSHIP_BIN_DIR" -name '.zroship.*' -print)"
echo "ok: CLI install, archive verification and failed reinstall"
