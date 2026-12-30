#!/bin/sh
# Assemble and verify local assets only. This never tags, publishes or reads credentials.
set -eu
cd "$(dirname "$0")/.."
case "$(uname -sm)" in
  'Darwin arm64') host=macos-arm64 ;;
  'Linux aarch64'|'Linux arm64') host=linux-arm64 ;;
  'Linux x86_64') host=linux-x86_64 ;;
  *) echo 'Expected macOS on Apple silicon or Linux on ARM64 or x86-64' >&2; exit 1 ;;
esac
version=$(sed -n 's/^[[:space:]]*version: "\([0-9.]*\)".*/\1/p' app/ship/package.blood)
[ -n "$version" ] || exit 1
for pkg in pkg/*/package.blood; do
  grep -Fq "version: \"$version\"" "$pkg" || { echo "Version mismatch in $pkg" >&2; exit 1; }
done
out=target/release-v$version/$host
name=zroship-$host.tar.gz
check_unsigned() {
  if [ -e "$out/$name.signed.json" ] || [ -L "$out/$name.signed.json" ]; then
    echo "Refusing to replace a signed archive: $out/$name" >&2
    exit 1
  fi
}
check_unsigned
mkdir -p "$out"
stage=$(mktemp -d "$out/build.XXXXXX")
trap 'rm -rf "$stage"' EXIT
trap 'exit 1' INT TERM HUP
BLOOD_CPU=generic blood build app/ship --release -o "$stage/zroship"
[ "$("$stage/zroship" --version)" = "zroship $version" ]
cp THIRD-PARTY-NOTICES.md "$stage/"
cp app/ship/THIRD_PARTY.md "$stage/HDIFF-NOTICES.md"
COPYFILE_DISABLE=1 tar -czf "$stage/$name" -C "$stage" zroship THIRD-PARTY-NOTICES.md HDIFF-NOTICES.md
(
  cd "$stage"
  if command -v sha256sum >/dev/null; then
    sha256sum "$name" >"$name.sha256"
    sha256sum -c "$name.sha256"
  else
    shasum -a 256 "$name" >"$name.sha256"
    shasum -a 256 -c "$name.sha256"
  fi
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
if [ "$host" = macos-arm64 ]; then python3 tests/release_log.py "$stage/check/zroship"; fi
ZROSHIP_BIN_DIR="$PWD/$stage/bin" sh install.sh --archive "$stage/$name"
cmp "$stage/bin/zroship" "$stage/zroship"
check_unsigned
mv "$stage/$name" "$stage/$name.sha256" "$stage/zroship" "$out/"
echo "Verified $out/$name and $name.sha256"
