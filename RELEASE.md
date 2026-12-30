# Zroship 0.2.0

Install the native CLI on **macOS 15+ (Apple silicon)** or **Linux (x86-64 and ARM64, glibc 2.34+)**. The prebuilt CLI needs neither Blood nor a Windows SDK.

```sh
curl -fsSL https://raw.githubusercontent.com/StringNick/zroship/v0.2.0/install.sh | sh -s -- --release v0.2.0
export PATH="$HOME/.local/bin:$PATH"
zroship --version
```

The [installer](https://github.com/StringNick/zroship/blob/v0.2.0/install.sh) checks the archive against its SHA-256 file before replacing the CLI. To install offline, download that script and the matching archive and `.sha256` file below, then run `sh install.sh --archive PATH_TO_ARCHIVE`.

## Distribute a Mac app

Start with a [drag-to-install DMG](https://github.com/StringNick/zroship/blob/v0.2.0/docs/macos.md) for a standalone `.app`. Use the [example config](https://github.com/StringNick/zroship/blob/v0.2.0/examples/dmg.json) as `zroship.json` and choose an unused output path. For a local test:

```sh
zroship dmg --config zroship.json --app Demo.app --out Demo.dmg --ad-hoc
hdiutil verify Demo.dmg
```

Use `zroship pack macos` for a `.pkg` installer instead. Ad hoc signing is not for distribution.

## Windows: portable or installer

Use `zroship pack --config portable.json --platform windows --arch x64 --out dist` to stage a copy-and-run directory. For an installer, choose NSIS, MSI or MSIX. [Portable config](https://github.com/StringNick/zroship/blob/v0.2.0/examples/portable.json) · [Windows packaging guide](https://github.com/StringNick/zroship/blob/v0.2.0/docs/windows.md)

## What's new

- **Signed channels.** `zroship release --metadata-key … --metadata-pub …` signs and verifies `latest.signed.json` for full releases. Pin the public key in the client. Component-only signing is not supported.
- **Resumable downloads.** `ship_install` uses curl for HTTP ranges, retries temporary failures and verifies SHA-256 before publication. Rerunning a download or a resumable stream can recover an interrupted publication.
- **macOS app updater.** `ship_updater` connects signed feed checks, full or delta downloads, app verification and a local health probe. A failed probe rolls back and reports the failed build. The app controls its UI, restart and backup retention. [Updater guide](https://github.com/StringNick/zroship/blob/v0.2.0/docs/updater.md)
- **Desktop packaging.** Add [AppImage and RPM](https://github.com/StringNick/zroship/blob/v0.2.0/docs/linux.md) and [MSI and MSIX](https://github.com/StringNick/zroship/blob/v0.2.0/docs/windows.md). NSIS, MSI and MSIX installation and upgrade were tested on Windows 11. Packaging requires the corresponding external tool. MSIX uses Microsoft MakeAppx; the CLI archives below are for macOS and Linux, not Windows. Installer signing is separate from channel signing.

[Quickstart and SDK](https://github.com/StringNick/zroship/tree/v0.2.0#readme) · [Changes since v0.1.0](https://github.com/StringNick/zroship/compare/v0.1.0...v0.2.0)
