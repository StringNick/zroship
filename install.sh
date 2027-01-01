#!/bin/sh
# Install the CLI only. No changes to shell profiles or system packages.
set -eu

die() { printf 'zroship: %s\n' "$*" >&2; exit 1; }

case "${1:-}" in
  -h|--help)
    echo "Usage: sh install.sh [--release vX.Y.Z | --archive FILE.tar.gz]"
    echo "Default: build this checkout with Blood. Set ZROSHIP_BIN_DIR to override ~/.local/bin."
    exit 0 ;;
esac
case "$(uname -sm)" in
  'Darwin arm64') host=macos-arm64 ;;
  'Linux aarch64'|'Linux arm64') host=linux-arm64 ;;
  'Linux x86_64') host=linux-x86_64 ;;
  *) die "Expected an Apple silicon Mac or Linux on x86-64 or ARM64." ;;
esac

bin=${ZROSHIP_BIN_DIR:-"$HOME/.local/bin"}
case "$bin" in /*) ;; *) die "ZROSHIP_BIN_DIR must be an absolute path." ;; esac
dest=$bin/zroship
if [ -L "$dest" ] || { [ -e "$dest" ] && [ ! -f "$dest" ]; }; then
  die "Refusing to replace $dest; choose a different ZROSHIP_BIN_DIR."
fi
mkdir -p "$bin"
tmp=$(mktemp -d "$bin/.zroship.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' HUP INT TERM

unpack() {
  [ -r "$1" ] && [ -r "$1.sha256" ] || die "Need the archive and its .sha256 file together."
  expected=$(awk 'NR==1 {print $1}' "$1.sha256")
  if command -v sha256sum >/dev/null; then
    actual=$(sha256sum <"$1")
  else
    actual=$(shasum -a 256 <"$1")
  fi
  [ "${actual%% *}" = "$expected" ] || die "Archive SHA-256 mismatch."
  tar -xOzf "$1" zroship >"$tmp/zroship"
}

version=
if [ "$#" = 0 ]; then
  cd "$(dirname "$0")"
  [ -f app/ship/package.blood ] || die "Run from a checkout or specify --release vX.Y.Z."
  command -v blood >/dev/null || die "Source builds require Blood 0.0.29: https://github.com/anomalyco/blood"
  command -v git >/dev/null || die "Source builds require Git."
  blood pkg fetch
  BLOOD_CPU=generic blood build app/ship --release -o "$tmp/zroship"
elif [ "$#" = 2 ] && [ "$1" = --archive ]; then
  case "$2" in /*) unpack "$2" ;; *) unpack "$PWD/$2" ;; esac
elif [ "$#" = 2 ] && [ "$1" = --release ]; then
  printf '%s\n' "$2" | grep -Eq '^v[0-9]+\.[0-9]+\.[0-9]+$' || die "Expected a tag like v0.1.0."
  version=${2#v}
  [ "$version" != 0.1.0 ] || [ "$host" = macos-arm64 ] ||
    die "v0.1.0 has no Linux archive. Run sh install.sh from a checkout instead."
  url=https://github.com/StringNick/zroship/releases/download/$2/zroship-$host.tar.gz
  for suffix in .sha256 ''; do
    curl -qfsSL --proto '=https' --retry 2 "$url$suffix" -o "$tmp/cli.tar.gz$suffix"
  done
  unpack "$tmp/cli.tar.gz"
else
  die "See sh install.sh --help."
fi

chmod 755 "$tmp/zroship"
installed=$("$tmp/zroship" --version) || die "The new CLI failed to start."
case "$installed" in 'zroship '*) ;; *) die "Unexpected CLI version." ;; esac
[ -z "$version" ] || [ "$installed" = "zroship $version" ] || die "Release version mismatch."
mv -f "$tmp/zroship" "$dest"
printf 'Installed %s at %s\n' "$installed" "$dest"
if [ "$(command -v zroship || :)" != "$dest" ]; then
  printf 'Put this directory first on PATH:\n  export PATH="%s:$PATH"\n' "$bin"
fi
