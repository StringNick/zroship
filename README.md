# Zrow Ship

Create and apply binary patches with Blood 0.0.28. The SDK does not depend on ZrowUI or a network service. The macOS CLI links a bundled HDiff encoder on Apple silicon. See [notices](app/ship/THIRD_PARTY.md). The decoder is pure Blood.

## Patch a file

```sh
mkdir -p target
blood build app/ship --dev -o target/zroship
target/zroship delta create old.bin new.bin -o change.zrwd
target/zroship delta inspect change.zrwd
target/zroship delta apply old.bin change.zrwd -o restored.bin
cmp new.bin restored.bin
```

Use a new output path on a filesystem that supports hard links. The CLI publishes the completed file without replacing an existing path. `inspect` reports the target byte count and operation (`keep`, `patch`, or `full`). It checks the structure, not the reconstructed bytes.

The single-file API operates in memory. It accepts up to 64 MiB per file and 80 MiB per patch. These are input limits, not a memory bound. The patch is a D7 tree with one non-executable entry named `file` and build numbers 1 and 2. The decoder checks the base tree even for full replacements. Authenticate patches separately before applying them. Embedded hashes do not identify the publisher.

## Embed the decoder

In Blood, use `ship_encode.diff(base, target)` on the producer and `ship_patch.apply(base, delta)` on the client. Both accept byte slices and return a byte vector or an error. For trees, use `delta_encode` and `delta_replay_run` with a trusted edge and artifact digest. A moved file with identical content reuses the original bytes. The optional `delta_encode_with_hdiff` callback must supply its own HDiff encoder.

For C, include `include/ship.h` and link `target/libship.a`. Use `ship_size` to allocate the output, then `ship_apply`. Both return a nonnegative byte count or a negative error code. See `tests/abi.c` for buffer lifetimes and thread registration.

## Verify

```sh
sh tests/check.sh
```

This builds the CLI and static library, checks the generated header, and applies the same patch through the CLI and a C11 consumer. It requires Blood, a C compiler, and Python 3.

## Large files and custom update interfaces

```sh
zroship stream create old.pak new.pak -o level.patch --block 262144
zroship stream inspect level.patch
zroship stream apply old.pak level.patch -o restored.pak --resume level.partial --events
```

This opt-in format uses independent same-offset blocks. Each block reuses the old bytes, stores raw data, or carries a Zstd frame. Choose a power of two from 64 KiB to 1 MiB. The block limit bounds input per record, not process RSS. Applying writes one complete new file. The verified partial file becomes the output without copying it again. Use a private directory, a distinct stage and output, and a filesystem with hard links.

The synchronous `ship_install.apply` has no UI. Use `apply_with` for progress and cancellation, as in the [compiled example](app/ship/headless_tests.blood). Read the [update skill](skills/zroship-update/SKILL.md) before embedding. Run `python3 tests/large_stream.py target/zroship` separately to interrupt and resume an update larger than 2 GiB.

## Installers and channels

Build an unsigned macOS installer with `zroship pack macos examples/installer.json -o Demo.pkg`. Supply an existing application and artwork. Blood hosts call `ship_pack.build_macos` directly. The separate `ship_release` package builds app bundles, assets, DMGs, full archives, component releases, and channel metadata. See the [release skill](skills/zroship-release/SKILL.md) and [release configuration](examples/release.json). Local artifacts are not notarized or published automatically.


Use `zroship pack linux examples/linux.json -o Demo.deb` for a single executable and desktop icon. Build a Windows setup program with `zroship pack windows examples/windows.json -o Setup.exe` using NSIS 3. These are distinct from a portable Windows bundle.

For shared game assets see the [content cache skill](skills/zroship-content/SKILL.md). For signed metadata, protected state, activation and rollback see the [update skill](skills/zroship-update/SKILL.md). The signed-envelope API is separate from the unsigned release channel. The host must supply trusted roots, verify downloads, and retain its own rollback policy.
