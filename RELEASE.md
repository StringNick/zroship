# Zroship 0.3.0

Install the native CLI on **macOS 15+ (Apple silicon)** or **Linux (x86-64 and ARM64, glibc 2.34+)**. The prebuilt CLI needs neither Blood nor a Windows SDK.

```sh
curl -fsSL https://raw.githubusercontent.com/StringNick/zroship/v0.3.0/install.sh | sh -s -- --release v0.3.0
export PATH="$HOME/.local/bin:$PATH"
zroship --version
```

The [installer](https://github.com/StringNick/zroship/blob/v0.3.0/install.sh) checks the archive against its SHA-256 file before replacing the CLI. To install offline, download that script and the matching archive and `.sha256` file below, then run `sh install.sh --archive PATH_TO_ARCHIVE`.

## What's new

- **Mobile packaging and signing.** `zroship build`, `pack`, `run` and `release` support compiled iOS (`.app`, distribution `.ipa`) and Android (`.apk`, Play `.aab`) inputs without requiring a specific UI framework. Optional producer commands run only from argv after `--` with signing variables stripped. [iOS and TestFlight](https://github.com/StringNick/zroship/blob/v0.3.0/docs/testflight.md) · [Android APK and Google Play](https://github.com/StringNick/zroship/blob/v0.3.0/docs/android-release.md)
- **Explicit store delivery.** `release ios --channel testflight` (App Store Connect via `xcrun altool`) and `release android --channel internal` (Google Play Edits API via curl) require exactly one of `--dry-run` or `--upload`, copy a private snapshot before upload, and scrub secrets from errors. Store uploads were verified with simulated transports, not production store accounts.
- **CLI self-updates and doctor.** Add `zroship doctor [ios|android] [--json]`, `zroship --check-update`, `zroship --update [VERSION]`, and `tools/sign-cli.py` for signed CLI manifests with verified rollback on failed health probes. [CLI updates](https://github.com/StringNick/zroship/blob/v0.3.0/docs/cli-updates.md)
- **Checksum note.** The v0.3.0 archives ship with SHA-256 files. Separate `.signed.json` CLI update manifests are not bundled until signed with a dedicated publisher minisign key.

[Quickstart and SDK](https://github.com/StringNick/zroship/tree/v0.3.0#readme) · [Changes since v0.2.0](https://github.com/StringNick/zroship/compare/v0.2.0...v0.3.0)
