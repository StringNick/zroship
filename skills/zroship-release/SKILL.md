---
name: zroship-release
description: Package a prebuilt app with zroship, make macOS installers with custom backgrounds, and test a channel before publication.
---

Use Blood 0.0.28. Run `blood pkg fetch`, then `blood build app/ship --dev -o target/zroship`. Add `target` to PATH.

For an existing `.app`, run `zroship pack macos examples/installer.json -o Demo.pkg`. Change the paths to match your working directory. Both images are optional. If only `background` is present, both appearances use it. Use `pkgutil --expand-full Demo.pkg expanded` to check `Distribution`, `Resources`, and the application under `component.pkg/Payload`. A local unsigned installer is not a signed release.

For a desktop release from a main binary use `examples/release.json`. Set `app`, `name`, `executable`, `main_binary` and `updates.url`. Use `zroship assets --config CONFIG --platform all --out icons` with `icons.source` set to the master PNG. Use `zroship pack --config CONFIG --platform windows --out stage` for a portable Windows directory, not a signed MSIX.

Check a macOS release locally with `zroship release --config CONFIG --channel canary --build-num 1 --no-build --ad-hoc --out dist`. Repeat after changing the binary and increment the build. Inspect the channel's `latest.json` and verify that the delta hash matches the uploaded bytes. Keep `.zroship/` beside the config between builds. A clean cache produces a full release. Use `--dry-run` to check settings. Do not publish, notarize, or handle production credentials without approval.

For a single Linux executable, use `zroship pack linux examples/linux.json -o Demo.deb` on macOS (bsdtar) or Linux (GNU tar). Set the target architecture yourself, either `amd64` or `arm64`. Use a lowercase Debian package ID, a numeric version such as `1.0.0` and an optional PNG. The package installs `/usr/bin/<package>` and a desktop entry. This does not resolve system dependencies or sign a repository.

For a per-user Windows installer, install NSIS 3 and run `zroship pack windows examples/windows.json -o Setup.exe`. Use an ICO and 24-bit BMP header and welcome images (150 × 57 and 164 × 314). All artwork fields are optional. This path packages one executable, not an entire Windows directory. Test the installer in a clean VM before signing. The builder neither signs nor generates an uninstaller.
