# Zroship 0.3.1

Install the native CLI on **macOS 15+ (Apple silicon)** or **Linux (x86-64 and ARM64, glibc 2.34+)**. The prebuilt CLI needs neither Blood nor a Windows SDK.

```sh
curl -fsSL https://raw.githubusercontent.com/StringNick/zroship/v0.3.1/install.sh | sh -s -- --release v0.3.1
export PATH="$HOME/.local/bin:$PATH"
zroship --version
```

The [installer](https://github.com/StringNick/zroship/blob/v0.3.1/install.sh) checks the archive against its SHA-256 file before replacing the CLI. To install offline, download that script and the matching archive and `.sha256` file below, then run `sh install.sh --archive PATH_TO_ARCHIVE`.

## What's new

- **Blood 0.0.29 toolchain.** Updated the workspace pin, locked `image` dependency (`v0.0.29`), and source build instructions to Blood `0.0.29`.
- **Manifest `Ffi.links` migration.** Migrated `app/ship/package.blood` from legacy `Ffi.macos` to `Ffi.links` with `target: "macos"`.
- **MIT license.** Added the repository [LICENSE](https://github.com/StringNick/zroship/blob/v0.3.1/LICENSE) (MIT License) after `v0.3.0`.
- **Checksum note.** The v0.3.1 archives ship with SHA-256 files. Separate `.signed.json` CLI update manifests are not bundled until signed with a dedicated publisher minisign key.

[Quickstart and SDK](https://github.com/StringNick/zroship/tree/v0.3.1#readme) · [Changes since v0.3.0](https://github.com/StringNick/zroship/compare/v0.3.0...v0.3.1)
