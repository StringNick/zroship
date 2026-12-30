# Linux Packaging (`ship_pack`)

`ship_pack` provides three Linux builders that all reuse `LinuxInstaller` from `pkg/pack/linux.blood`:

- `build_linux(c: LinuxInstaller, output: str)` — builds a `.deb` archive using `tar` and a built-in `ar` writer (`pkg/pack/linux.blood`).
- `build_appimage(c: LinuxInstaller, output: str)` — builds an executable `.AppImage` using `appimagetool` (`pkg/pack/portable.blood`).
- `build_rpm(c: LinuxInstaller, output: str)` — builds an `.rpm` package using `rpmbuild` (`pkg/pack/portable.blood`).

All three share the same effect and error signature:

```blood
needs { std.sys.Fs, std.sys.Env, std.sys.Process } fails { PackError }
```

## Example Configs

- Debian: `examples/linux.json`
- AppImage: `examples/appimage.json`
- RPM: `examples/rpm.json`

```json
{
  "binary": "build/demo",
  "package": "demo",
  "version": "1.0.0",
  "architecture": "amd64",
  "title": "Demo",
  "maintainer": "Demo <demo@example.org>",
  "icon": "art/icon.png"
}
```

## Field Rules

| Field | `.deb` | `.AppImage` | `.rpm` |
| --- | --- | --- | --- |
| `binary` | Regular file (no symlinks) | Non-empty path to regular file (no symlinks) | Non-empty path to regular file (no symlinks) |
| `package` | 2..92 bytes, `[a-z0-9][a-z0-9+-.]*`, no trailing `-` | Same, plus no `..` and no trailing `.` | Same as AppImage |
| `version` | 1..100 bytes, `[0-9][a-z0-9+-.~]*`, no trailing `-` | Same, plus no `..` and no trailing `.` | Same as AppImage, and **no `-`** (RPM forbids hyphens in `Version`) |
| `architecture` | `amd64` or `arm64` | `amd64` (`ARCH=x86_64`) or `arm64` (`ARCH=aarch64`) | `amd64` (`x86_64`) or `arm64` (`aarch64`) |
| `title` | Non-empty trimmed, <= 255 bytes, no control chars (`< 32`, `127`), no `\` | Same | Same, plus **no `%`** and no leading `#` |
| `maintainer` | Same as `title` | Same as `title` (validated, not embedded) | Same as RPM `title` |
| `icon` | Optional regular file | **Required** regular file (no symlinks) | Optional regular file (no symlinks) |
| `output` | Must end with `.deb` | Must end with `.AppImage` (basename longer than suffix), no NUL | Must end with `.rpm` (basename longer than suffix), no NUL |

Existing output files and symlinks are never clobbered; builders return `PackErrorKind.OutputExists`. Parent directories for `output` are created if absent in `build_appimage` and `build_rpm`.

## Output Layout and Tool Requirements

### AppImage (`build_appimage`)

Requirements:

- `appimagetool` on `PATH` (in containers without FUSE, set `APPIMAGE_EXTRACT_AND_RUN=1` if `appimagetool` is itself an AppImage).
- `/usr/bin/env` and `/bin/chmod`.
- Target tools used by `appimagetool` (such as `desktop-file-validate` and `mksquashfs`, if not bundled).

Staged `AppDir` layout:

- `AppRun` (`0755`): `#!/bin/sh` wrapper resolving `HERE` with `readlink -f -- "$0"` and executing `"$HERE/usr/bin/<package>" "$@"`.
- `<package>.desktop` (`0644`): `Type=Application`, `Name=<title>`, `Exec=<package>`, `Icon=<package>`, `Categories=Utility;`, `Terminal=false`, `X-AppImage-Version=<version>`.
- `<package>.png`, `.DirIcon`, `usr/share/pixmaps/<package>.png` (`0644`).
- `usr/bin/<package>` (`0755`).

`appimagetool` runs in the private temp directory with `ARCH=x86_64` or `ARCH=aarch64` passed via `/usr/bin/env`, outputting `app.AppImage`. The result is published to `output` with mode `0755` (masked by the caller's `umask`).

### RPM (`build_rpm`)

Requirements:

- `rpmbuild` on `PATH`.
- `/bin/chmod` and `install` (coreutils).
- `TMPDIR` (or default `/tmp`) without whitespace, `%`, quotes, `$`, backticks, `;`, `{`, `}`, `\`, or control characters.

Generated spec defaults:

- Fixed `Release: 1` and `License: Unspecified` (since `LinuxInstaller` has no release or license fields).
- `AutoReqProv: no`, `BuildArch: x86_64` or `aarch64`.
- `%global debug_package %{nil}`, `%global __os_install_post %{nil}`, `%global _build_id_links none`, `%global _unpackaged_files_terminate_build 1`.
- `_topdir`, `_tmppath`, and `_rpmdir` are pinned inside the private temp directory via `--define`.
- Installs `/usr/bin/<package>` (`0755`), `/usr/share/applications/<package>.desktop` (`0644`, with `Categories=Utility;`), and optionally `/usr/share/pixmaps/<package>.png` (`0644`).

The built archive at `<rpmdir>/<arch>/<package>-<version>-1.<arch>.rpm` is published to `output` with mode `0644`.

## Security Notes

- Caller paths (`binary`, `icon`, `output`) are never passed to `appimagetool` or `rpmbuild` and never interpolated into `.spec`, `AppRun`, or `.desktop`.
- Source files are copied using `ReadNonBlockNoFollow` and checked to be regular files before staging.
- `%` and leading `#` are rejected for RPM metadata so user input cannot trigger RPM macro expansion (`%{...}`, `%(...)`) or spec directives/comments.
- Staging uses a private `0700` temporary directory that is removed on both success and error. Payload permissions are normalized explicitly with `/bin/chmod` and `install -m` so a restrictive build `umask` does not break installed files.

## Verification Scope

`blood test pkg/pack/` checks validation, generated metadata/spec/AppRun output, path isolation, and no-clobber behavior locally. End-to-end builds and artifact inspection must be verified on Linux with real `appimagetool` and `rpmbuild` (for example in Docker), including `ARCH=x86_64` and `ARCH=aarch64`, with and without icons for RPM, and verifying the resulting AppImage and RPM contents.
