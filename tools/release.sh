#!/bin/sh
# Assemble and verify local assets only. This never tags, publishes or reads credentials.
set -eu
cd "$(dirname "$0")/.."
[ "$(uname -sm)" = 'Darwin arm64' ] || { echo 'Expected macOS on Apple silicon' >&2; exit 1; }
version=$(sed -n 's/^[[:space:]]*version: "\([0-9.]*\)".*/\1/p' app/ship/package.blood)
[ -n "$version" ] || exit 1
for pkg in pkg/*/package.blood; do
  grep -Fq "version: \"$version\"" "$pkg" || { echo "Version mismatch in $pkg" >&2; exit 1; }
done
out=target/release-v$version
name=zroship-macos-arm64.tar.gz
mkdir -p "$out"
stage=$(mktemp -d "$out/build.XXXXXX")
trap 'rm -rf "$stage"' EXIT
trap 'exit 1' INT TERM HUP
blood build app/ship --release -o "$stage/zroship"
[ "$("$stage/zroship" --version)" = "zroship $version" ]
cp THIRD-PARTY-NOTICES.md "$stage/"
cp app/ship/THIRD_PARTY.md "$stage/HDIFF-NOTICES.md"
COPYFILE_DISABLE=1 tar -czf "$stage/$name" -C "$stage" zroship THIRD-PARTY-NOTICES.md HDIFF-NOTICES.md
(
  cd "$stage"
  shasum -a 256 "$name" >"$name.sha256"
  shasum -a 256 -c "$name.sha256"
  mkdir check
  tar -xzf "$name" -C check
  cmp check/zroship zroship
  cmp check/HDIFF-NOTICES.md HDIFF-NOTICES.md
  cmp check/THIRD-PARTY-NOTICES.md THIRD-PARTY-NOTICES.md
  cd check
  printf 'level 1\n' >old.bin
  printf 'level 2\n' >new.bin
  ./zroship delta create old.bin new.bin -o change.zrwd
  ./zroship delta apply old.bin change.zrwd -o restored.bin
  cmp new.bin restored.bin
)
python3 tests/release_log.py "$stage/check/zroship"
mv "$stage/$name" "$stage/$name.sha256" "$stage/zroship" "$out/"
echo "Verified $out/$name and $name.sha256"
