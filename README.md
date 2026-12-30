<p align="center">
  <img src="assets/readme/banner.webp" width="100%" alt="zroship — Ship only what changed. A container ship at sunset in a pixel-art harbour.">
</p>

<p align="center">
  A native CLI and headless SDK for app updates, game assets and desktop installers.<br>
  Written in <a href="https://github.com/anomalyco/blood">Blood</a>. No UI framework or hosted service required.
</p>

<p align="center">
  <a href="#install"><b>Install</b></a> ·
  <a href="#try-a-patch"><b>Try a patch</b></a> ·
  <a href="#large-files"><b>Large files</b></a> ·
  <a href="#desktop-installers"><b>Installers</b></a> ·
  <a href="#embed-in-your-app"><b>SDK</b></a> ·
  <a href="skills/"><b>Skills</b></a>
</p>

## Install

**Apple silicon · macOS** — download `zroship-macos-arm64.tar.gz` and its `.sha256` file from the same GitHub release. In the download directory:

```sh
shasum -a 256 -c zroship-macos-arm64.tar.gz.sha256 &&
  mkdir -p "$HOME/.local/bin" &&
  tar -xzf zroship-macos-arm64.tar.gz -C "$HOME/.local/bin" zroship
export PATH="$HOME/.local/bin:$PATH"
zroship --version
```

The prebuilt CLI runs without Blood or Node.js. To build it yourself with Blood 0.0.28, run `blood pkg fetch` and `blood build app/ship --release -o target/zroship` from the repository root. Add `target` to your `PATH` for the examples below.

## Try a patch

Start in an empty directory. `cmp` exits silently when the reconstructed file matches the new one.

```sh
printf 'level 1\n' > old.bin
printf 'level 2\n' > new.bin
zroship delta create old.bin new.bin -o change.zrwd
zroship delta inspect change.zrwd
zroship delta apply old.bin change.zrwd -o restored.bin
cmp new.bin restored.bin
```

`inspect` reports `keep`, `patch` or `full`. A tiny file can cost less to replace than to patch. The D7 single-file commands accept files up to 64 MiB and patches up to 80 MiB. These are input limits, not memory bounds. Use new output paths on a filesystem that supports hard links.

## Large files

For a game archive, stream fixed-size blocks instead of loading the whole file into memory. Rerun the last command after an interruption to verify and reuse the completed part.

```sh
zroship stream create old.pak new.pak -o level.patch --block 262144
zroship stream inspect level.patch
zroship stream apply old.pak level.patch -o restored.pak --resume level.partial --events
```

`ZRWSBLK1` reuses blocks at the same offset. Choose a power of two from 64 KiB to 1 MiB. Keep the partial file and output in a private directory. For reuse across files or releases, use the [content cache](skills/zroship-content/SKILL.md) instead.

## Desktop installers

Edit the examples to point to your own binaries and artwork. Installer targets and prebuilt CLI hosts are different things.

| Target | Build | Artwork and requirements |
| --- | --- | --- |
| macOS | `zroship pack macos examples/installer.json -o Demo.pkg` | [Light and dark backgrounds](examples/installer.json), an existing `.app`, Apple packaging tools |
| Debian | `zroship pack linux examples/linux.json -o Demo.deb` | [PNG icon and desktop launcher](examples/linux.json), a single executable, macOS or Linux tar |
| Windows | `zroship pack windows examples/windows.json -o Setup.exe` | [ICO and BMP artwork](examples/windows.json), a single executable, NSIS 3 |

For a macOS channel, start with [release.json](examples/release.json). Keep `.zroship/` between builds so the next release can generate a delta. [Release guide →](skills/zroship-release/SKILL.md)

```sh
zroship release --config examples/release.json --channel canary --ad-hoc --dry-run
```

## Embed in your app

| Package | Where it runs | What it does |
| --- | --- | --- |
| [`ship_encode`](pkg/encode/) | Build machine | Create binary and tree deltas |
| [`ship_patch`](pkg/patch/) | Client | Reconstruct files without the native encoder |
| [`ship_client`](pkg/client/) | Client | Verify signed envelopes and select an artifact |
| [`ship_install`](pkg/install/) | Worker | Report progress, cancel, resume and roll back |
| [`ship_content`](pkg/content/) | Both | Reuse SHA-256 blocks across game assets |
| [`ship_pack`](pkg/pack/) · [`ship_release`](pkg/release/) | Build machine | Package applications and prepare releases |

Your app owns the network, UI and health checks. Run `ship_install.apply_with` on a worker and forward events to the UI. See the [compiled example](app/ship/headless_tests.blood) and [update guide](skills/zroship-update/SKILL.md).

In Blood, use `ship_encode.diff(base, target)` and `ship_patch.apply(base, delta)` for a single file. For trees, use `delta_encode` and `delta_replay_run` with a trusted edge and artifact digest. C hosts can link `libship.a` using [ship.h](include/ship.h) and the [C example](tests/abi.c). `ship_size` and `ship_apply` return byte counts or negative errors.

**Trust boundary:** a checksum verifies bytes, not the publisher. Authenticate the manifest and expected hashes independently. The signed-envelope verifier is separate from the unsigned channel JSON produced by `zroship release`.

<details>
<summary>Build, verification and credits</summary>

Run `sh tests/check.sh` for native tests, the CLI and C consumer. Run `python3 tests/large_stream.py target/zroship` for the separate interruption test above 2 GiB. `sh tools/release.sh` builds and verifies the Apple silicon archive locally without publishing it.

The macOS CLI includes a native HDiff encoder; the decoder is pure Blood. [Encoder notices](app/ship/THIRD_PARTY.md) · [Third-party notices](THIRD-PARTY-NOTICES.md) · [Banner made with ZrowUI Film](assets/readme/banner.blood)

</details>
