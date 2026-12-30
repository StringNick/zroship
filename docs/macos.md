# macOS: DMG or PKG?

Use **DMG** for a self-contained Mac app. The user opens the disk image and drags the app to Applications. Choose **PKG** when you want Apple's Installer to copy the app to `/Applications`. Neither command builds the input `.app`. Both run on macOS.

## Make a drag-to-install DMG

Put [examples/dmg.json](../examples/dmg.json) beside the existing `Demo.app` and name the file `zroship.json`. Match `app` to the bundle identifier and `executable` to the program inside the bundle. In this release configuration `main_binary` is required, but `--app` selects the bundle copied into the image. The image name can differ from its Finder volume name.

```sh
zroship dmg --config zroship.json --app Demo.app --out Demo.dmg --ad-hoc --dry-run
zroship dmg --config zroship.json --app Demo.app --out Demo.dmg --ad-hoc
hdiutil verify Demo.dmg
codesign --verify Demo.dmg
```

Use a new output path outside the bundle. `hdiutil create -ov` can replace an existing disk image. A dry run resolves settings but does not inspect the bundle or create the image. An actual build prints JSON with `dmg_path`, `volume_name`, `size`, `sha256` and signing information. A valid checksum or ad hoc signature does not establish the publisher's identity.

### Finder layout and artwork

The optional `dmg` object in `zroship.json` controls the layout. Omit it for the defaults.

| Field | Default | Meaning |
| --- | --- | --- |
| `volume_name` | `name` | Volume shown in Finder |
| `window_width`, `window_height` | `600`, `380` | Window dimensions in points, from 200 × 160 to 4096 × 4096 |
| `icon_size` | `120` | Icon size, 16–512 |
| `app_pos`, `apps_pos` | `[165, 190]`, `[435, 190]` | App and Applications shortcut positions |
| `background` | generated at 2× | Optional PNG path relative to the config file |

For a branded image, set `"background": "art/drag.png"` inside `dmg`. Design for the icon positions and leave room for Finder labels. A 600 × 380 window has a 1200 × 760 generated background. A custom file is copied as supplied. PKG uses different background fields.

Open the image and check both icons and the background. The image contains the original bundle, `Applications` pointing to `/Applications`, `.background/background.png` and a Finder `.DS_Store`. The command writes a compressed UDZO image without opening Finder. Eject it before rebuilding.

### Distribution

`--ad-hoc` is for local tests only. Sign and verify the app first. For a standalone image, replace `--ad-hoc` with `--identity "$SIGN_IDENTITY"` to sign the **image**, not the contained app. Notarize and staple before public distribution; the standalone `dmg` command does not do that for you.

For a channel, add `--dmg` to a full `zroship release`. Configure signing and notarization separately. To preview the plan from the repository without publishing anything:

```sh
zroship release --config examples/release.json --channel canary --dmg --ad-hoc --dry-run
```

Use [signed channel metadata](updater.md) for updates. It does not replace Apple signing or authenticate a separately downloaded disk image.

## Build a PKG instead

Edit [examples/installer.json](../examples/installer.json). Here `app` is a bundle **path**, not an identifier. Use optional `background` and `dark_background` files for the Installer window. The dark variant requires the light one.

```sh
zroship pack macos examples/installer.json -o Demo.pkg
pkgutil --expand-full Demo.pkg expanded
```

Use a new output file and a new expansion directory. Inspect `Distribution`, `Resources` and `component.pkg/Payload`. This builder does not sign or notarize the PKG or run installer scripts.
