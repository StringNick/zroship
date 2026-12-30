# Zroship 0.1.0

The first standalone Zroship release separates desktop delivery from ZrowUI. Use the CLI without a UI framework or embed the SDK in your own updater.

- Create binary and tree deltas, or stream large archives with verified resume.
- Integrate progress, cancellation and rollback into your own interface.
- Reuse verified blocks across game assets and releases.
- Package a macOS app with light and dark artwork, a Debian executable with a desktop launcher, or a per-user Windows setup with NSIS 3.

The downloadable CLI is for Apple silicon Macs. Download the archive and checksum together, run `shasum -a 256 -c zroship-macos-arm64.tar.gz.sha256`, then extract the archive. The Windows generator has not been tested with a real NSIS compiler yet. Installer generation does not sign your app. Verify release metadata independently of content hashes.
