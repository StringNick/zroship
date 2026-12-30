#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
mkdir -p target
blood check
blood lint
blood test --engine native
blood build app/ship --dev -o target/zroship
sh tests/install.sh
python3 tests/doctor.py target/zroship
python3 tests/mobile.py target/zroship
python3 tests/mobile_device.py target/zroship
python3 tests/mobile_store.py target/zroship
python3 tests/ios_mobile.py target/zroship
python3 tests/android_mobile.py target/zroship
if command -v minisign >/dev/null 2>&1; then
  python3 tests/sign_cli.py
  python3 tests/self_update.py target/zroship
else
  echo 'skip: signed CLI self-update tests require minisign'
fi
blood build pkg/abi --dev --emit staticlib --emit-header target/ship_raw.h -o target/libship.a
cmp include/ship_raw.h target/ship_raw.h
"${CC:-cc}" -std=c11 -Wall -Wextra -Werror -Iinclude tests/abi.c target/libship.a -o target/abi-test
python3 tests/cli.py target/zroship target/abi-test
python3 tests/stream.py target/zroship
python3 tests/installer.py target/zroship
python3 tests/dmg.py target/zroship
python3 tests/release.py target/zroship
python3 tests/desktop.py target/zroship
python3 tests/signed.py target/zroship
if command -v makensis >/dev/null 2>&1; then python3 tests/nsis.py target/zroship; fi
python3 tests/windows.py target/zroship
