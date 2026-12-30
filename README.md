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
  <a href="#macos-disk-images"><b>DMG</b></a> ·
  <a href="#windows-portable-or-installer"><b>Windows</b></a> ·
  <a href="#desktop-installers"><b>Installers</b></a> ·
  <a href="docs/testflight.md"><b>TestFlight</b></a> ·
  <a href="docs/android-release.md"><b>APK &amp; Google Play</b></a> ·
  <a href="#embed-in-your-app"><b>SDK</b></a> ·
  <a href="skills/"><b>Skills</b></a>
</p>

## Install

**macOS 15+ (Apple silicon) and Linux (ARM64 or x86-64, glibc 2.34+)** · Install the [v0.2.0 CLI](https://github.com/StringNick/zroship/releases/tag/v0.2.0) without Blood, Node.js or `sudo`:

```sh
curl -fsSL https://raw.githubusercontent.com/StringNick/zroship/v0.2.0/install.sh | sh -s -- --release v0.2.0
export PATH="$HOME/.local/bin:$PATH"
zroship --version
```

The [installer](install.sh) picks the archive for the current host, checks SHA-256 and runs the new binary before replacing the old one. It does not edit your shell profile. Add the `export` line to your profile only if needed. Checksums detect corruption, not publisher identity.

- **Offline:** download `install.sh`, the archive for your host and its `.sha256` file from the same trusted release. Keep the two archive files together and run `sh install.sh --archive /path/to/zroship-macos-arm64.tar.gz` with the matching name.
- **From source:** with Git, Blood 0.0.28 and native build tools installed, run `sh install.sh` in the checkout. Set `ZROSHIP_BIN_DIR="$PWD/tools/bin"` before the command to use a project-local directory.

No Windows SDK is required for development on macOS or Linux. Install packaging tools only for the formats you produce. The basic patch commands require none of them.

### Check this installation (source builds after v0.2.0)

```sh
zroship doctor             # host and tool paths, without running the tools
zroship doctor --json      # the same report for scripts
zroship --check-update     # check the latest stable GitHub tag, without installing
zroship --update           # install a newer signed release
zroship --update 1.2.3     # example: request an exact signed version, even an older one
```

**The v0.2.0 downloads above predate these commands and have no signed CLI manifests.** For in-place updates, first pin the publisher's independently verified minisign public key at `~/.config/zroship/cli.pub`. The CLI never fetches a key or falls back to unsigned checksums. See [CLI updates](docs/cli-updates.md) for requirements, rollback and publishing.

## Mobile builds (source builds after v0.2.0)

Use [iOS and TestFlight](docs/testflight.md) for a simulator app, device signing, IPA and App Store Connect upload. Use [Android releases](docs/android-release.md) for sideloadable APKs, signed app bundles and Google Play internal testing.

The CLI takes compiled artifacts, not an Xcode or Gradle project. You can run any compiler first, or pass its argument list after `--` to `build`. No shell is implied. A failed compiler stops the build. `pack` never runs a compiler from a JSON file.

```sh
zroship doctor ios
zroship doctor android --json
zroship build ios --config ios.json --out Demo.app --simulator
zroship pack android --config android.json --format apk --out Demo.apk
```

Use fresh output paths. Relative paths in mobile JSON resolve from the working directory. `release` takes a finished store artifact and requires **either** `--dry-run` **or** `--upload`. An upload is never part of `build` or `pack`. Use the stores, not the desktop delta updater, to distribute executable updates.

### Check the mobile toolchain

Run `sh tests/check.sh` with Xcode and the Android SDK configured. Put `bundletool` on `PATH` to exercise AAB signing, generation of a universal APK and native library alignment. Check for explicit tool skips. Store tests use simulated transports. No production credentials are needed.

For an optional end-to-end build with the ZrowUI Bench demo, use a checkout that exposes `zrowui export`, and both built CLIs:

```sh
python3 tests/mobile_export.py target/zroship "$ZROWUI_CHECKOUT" "$ZROWUI_CHECKOUT/target/zrowui"
```

This builds a simulator `.app`, signs APK and AAB with a temporary key, compares the DEX and native library against the input, and checks the offline Play release plan. It neither installs on devices nor uploads to a store.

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

## macOS disk images

Distributing a standalone Mac app? Give users a **`.dmg`** they can open and drag the app into Applications. Zroship puts the app and an Applications shortcut side by side in Finder. It generates a Retina background or uses your PNG. No Finder automation is needed.

On a Mac, save [the example](examples/dmg.json) as `zroship.json` beside your existing `Demo.app`. Pick a fresh output path: the disk image command can replace an existing image.

```sh
zroship dmg --config zroship.json --app Demo.app --out Demo.dmg --ad-hoc
hdiutil verify Demo.dmg
```

`--ad-hoc` is for local testing. For distribution, sign the app before packaging and notarize the release. Add `--dmg` to `zroship release` to build an image alongside your updates. Choose **`.pkg`** instead if users need Apple's Installer to place the app in `/Applications`.

[DMG layout, artwork and signing](docs/macos.md) · [Release skill](skills/zroship-release/SKILL.md)

## Windows: portable or installer?

- **Portable:** copy the whole folder and run `bin\Demo.exe` without installing. Use this for a Windows executable with helpers or resources. No NSIS or Windows SDK required.
- **Installer:** ship a per-user `Setup.exe` with a Start menu shortcut, an MSI with an upgrade path, or a signed MSIX. These builders take one executable, not a portable folder.

Place [portable.json](examples/portable.json) beside `build/Demo.exe` and use a fresh output directory:

```sh
zroship pack --config portable.json --platform windows --arch x64 --out dist
```

Distribute `dist/Demo-win-x64/` as a unit. For ARM64, supply an ARM64 executable and use `--arch arm64`. [Windows packaging guide](docs/windows.md)

## Desktop installers

Edit the examples to point to your own binaries and artwork. Installer targets and prebuilt CLI hosts are different things.

| Target | Build | Artwork and requirements |
| --- | --- | --- |
| macOS DMG | `zroship dmg --config examples/dmg.json --app Demo.app --out Demo.dmg --ad-hoc` | [Finder layout](examples/dmg.json), generated or custom PNG, macOS |
| macOS PKG | `zroship pack macos examples/installer.json -o Demo.pkg` | [Light and dark backgrounds](examples/installer.json), an existing `.app`, Apple packaging tools |
| Debian | `zroship pack linux examples/linux.json -o Demo.deb` | [PNG icon and desktop launcher](examples/linux.json), a single executable, macOS or Linux tar |
| Windows NSIS | `zroship pack windows examples/windows.json -o Setup.exe` | [ICO and BMP artwork](examples/windows.json), a single executable, NSIS 3 |
| AppImage | `zroship pack appimage examples/appimage.json -o Demo.AppImage` | [appimagetool](docs/linux.md) |
| RPM | `zroship pack rpm examples/rpm.json -o Demo.rpm` | [rpmbuild](docs/linux.md) |
| MSI | `zroship pack msi examples/msi.json -o Demo.msi` | [wixl](docs/windows.md), per-user x64, optional ICO |
| MSIX | `zroship pack msix examples/msix.json -o Demo.msix` | [Windows SDK MakeAppx](docs/windows.md), three PNG logos; sign before distribution |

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
| [`ship_updater`](pkg/updater/) | macOS worker | Check a signed feed, install an app bundle and run a health probe |
| [`ship_content`](pkg/content/) | Both | Reuse SHA-256 blocks across game assets |
| [`ship_pack`](pkg/pack/) · [`ship_release`](pkg/release/) | Build machine | Package applications and prepare releases |

[The high-level macOS updater](docs/updater.md) connects signed channel checks, resumable HTTP downloads, app exchange and a local health probe with rollback. The built-in transport uses curl. The UI and lifecycle stay with the host.

For custom transports and data files, your app controls download and activation. Run `ship_install.apply_with` on a worker and forward events to the UI. See the [compiled example](app/ship/headless_tests.blood) and [update guide](skills/zroship-update/SKILL.md).

In Blood, use `ship_encode.diff(base, target)` and `ship_patch.apply(base, delta)` for a single file. For trees, use `delta_encode` and `delta_replay_run` with a trusted edge and artifact digest. C hosts can link `libship.a` using [ship.h](include/ship.h) and the [C example](tests/abi.c). `ship_size` and `ship_apply` return byte counts or negative errors.

**Trust boundary:** a checksum verifies bytes, not the publisher. Authenticate the manifest and expected hashes independently. Pass `--metadata-key` and `--metadata-pub` to create a verified envelope; pin the public key and use only `latest.signed.json` on the client.

<details>
<summary>Build, verification and credits</summary>

Run `sh tests/check.sh` for native tests, the CLI and C consumer. Run `python3 tests/large_stream.py target/zroship` for the separate interruption test above 2 GiB. `sh tools/release.sh` builds and verifies a native archive for the current host locally without publishing it.

The macOS CLI includes a native HDiff encoder; the decoder is pure Blood. [Encoder notices](app/ship/THIRD_PARTY.md) · [Third-party notices](THIRD-PARTY-NOTICES.md) · [Banner made with ZrowUI Film](assets/readme/banner.blood)

</details>
