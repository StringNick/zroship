---
name: zroship-release
description: Package desktop apps, check signed updates, prepare TestFlight IPAs, sign Android APKs and AABs, and stage Play internal releases.
---

Use `zroship --version` to check for 0.2.0. From a trusted checkout use `sh install.sh --release v0.2.0`, or `sh install.sh` to build from source with Blood 0.0.28. Add `~/.local/bin` to PATH.

## Mobile release jobs

Use a source build after v0.2.0. Check `zroship doctor ios --json` or `zroship doctor android --json` and the platform help before building. Use `docs/testflight.md` for device profiles, `.ipa` and App Store Connect, or `docs/android-release.md` for APKs, `.aab` and Play internal testing. The manifest describes compiled inputs. Never embed credentials or compiler commands in it. Use a fresh output directory. Compile untrusted sources in a separate job without signing or upload credentials.

Run `zroship release ios --channel testflight --file Notes.ipa --dry-run` or `zroship release android --channel internal --file Notes.aab --package com.example.notes --dry-run`. Neither verifies a store signature. Check actual package contents, version, signature and app identity independently. Only replace `--dry-run` with `--upload` on explicit authorization. Report submission separately from processing, tester availability and store review. Do not retry an uncertain submission without checking the store.

## Choose the Mac format

Prefer DMG for a standalone `.app` unless a package installer was requested. Start from `examples/dmg.json`, save it as `zroship.json` beside the app and adjust the bundle identifier, executable and `main_binary`. Set `dmg.background` to a PNG relative to the config or omit it for generated Retina artwork. For the layout fields see `docs/macos.md`.

On macOS, check that `Demo.app` exists and `Demo.dmg` does not. The command can overwrite the output. Run `zroship dmg --config zroship.json --app Demo.app --out Demo.dmg --ad-hoc` for local testing. Run `hdiutil verify Demo.dmg`, check the returned SHA-256, and inspect the app and Applications shortcut. For public distribution the app must already be signed. The standalone command signs the image, not the app. Use `--dmg` on a full channel release to include a disk image.

For Apple's Installer, use `zroship pack macos examples/installer.json -o Demo.pkg` instead. This manifest uses an app path, not a bundle ID in `app`. Both images are optional. If only `background` is present, both appearances use it. Use `pkgutil --expand-full Demo.pkg expanded` to check `Distribution`, `Resources`, and the application under `component.pkg/Payload`. A local unsigned installer is not a signed release.

## Choose the Windows format

Distinguish a portable folder from an installer. For copy-and-run distribution use `examples/portable.json` beside the project's `build` directory. Run `zroship pack --config portable.json --platform windows --arch x64 --out dist` in a fresh staging directory. Match the architecture to the prebuilt executable. Check the returned `bundle_dir`, launch `bin\Demo.exe` on Windows and distribute the complete folder including resources. This is neither a ZIP nor an MSIX. Rebuilding replaces the named directory.

For a single-executable installer select NSIS for a branded setup, MSI for Windows Installer upgrades, or MSIX for package deployment. Use `docs/windows.md` for the individual manifests, tools and signing requirements.

## Channels and other platforms

For a desktop release from a main binary use `examples/release.json`. Set `app`, `name`, `executable`, `main_binary` and `updates.url`. Use `zroship assets --config CONFIG --platform all --out icons` with `icons.source` set to the master PNG. Use `zroship pack --config CONFIG --platform windows --out stage` for a portable Windows directory, not a signed MSIX.

Check a macOS release locally with `zroship release --config CONFIG --channel canary --build-num 1 --no-build --ad-hoc --out dist`. Repeat after changing the binary and increment the build. Inspect the channel's `latest.json` and verify that the delta hash matches the uploaded bytes. Keep `.zroship/` beside the config between builds. A clean cache produces a full release. Use `--dry-run` to check settings. Do not publish, notarize, or handle production credentials without approval.

For a single Linux executable, use `zroship pack linux examples/linux.json -o Demo.deb` on macOS (bsdtar) or Linux (GNU tar). Set the target architecture yourself, either `amd64` or `arm64`. Use a lowercase Debian package ID, a numeric version such as `1.0.0` and an optional PNG. The package installs `/usr/bin/<package>` and a desktop entry. This does not resolve system dependencies or sign a repository.

For a per-user Windows installer, install NSIS 3 and run `zroship pack windows examples/windows.json -o Setup.exe`. Use an ICO and 24-bit BMP header and welcome images (150 × 57 and 164 × 314). All artwork fields are optional. This path packages one executable, not an entire Windows directory. Test the installer in a clean VM before signing. The builder neither signs nor generates an uninstaller.

For signed metadata, pass both `--metadata-key /secure/ci.key` and `--metadata-pub /secure/ci.pub` on a full release. Pin the public key in the client. Never package signing keys. Consult `docs/updater.md` for publication, build floors and probe policy. See `docs/windows.md` for MSI/MSIX and `docs/linux.md` for AppImage/RPM.
