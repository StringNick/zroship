# From an iOS app to TestFlight

Use a source build of Zroship after v0.2.0 on macOS. The published v0.2.0 CLI does not contain the mobile commands. Install Xcode, select the intended developer directory and run:

```sh
zroship doctor ios --json
xcrun --find altool
```

`doctor` locates tools. It does not check your account, distribution certificate, entitlements or App Store Connect permissions.

## 1. Choose the target

| Goal | Required input | Result |
| --- | --- | --- |
| Run locally in Simulator | Simulator binary or app | Ad hoc signed `.app` |
| Run on an iPhone | Device code and signing valid for the device | `.app` |
| TestFlight | Device code and App Store distribution signing | `.ipa` |

A simulator build is not a candidate for TestFlight. Rebuild for the device SDK. Do not change `Info.plist` to pretend a simulator executable is a device build.

## 2. Give Zroship the compiled input

Use a prebuilt app in `ios.json`:

```json
{"app": "build/Notes.app"}
```

Or assemble a bundle from a linked executable, a plist and an optional resource directory:

```json
{
  "binary": "build/Notes",
  "plist": "build/Info.plist",
  "resources": "build/Resources"
}
```

Choose one form. Paths are relative to your shell's working directory. Use an `APPL` bundle, a stable `CFBundleIdentifier`, a matching `CFBundleExecutable`, and the correct `CFBundleSupportedPlatforms`. Set `CFBundleShortVersionString` and a new `CFBundleVersion` for each upload. Compile icons, storyboards, shaders and other resources with your framework or Xcode tools before packaging. Keep signing keys and profiles out of the resources directory.

For a **simulator** input:

```sh
zroship build ios --config simulator.json --simulator --out Notes.app
zroship run ios --file Notes.app --package com.example.notes --simulator
```

Boot a simulator first. Add `--device SIMULATOR_UDID` to select one. For physical hardware, use a development-signed device `.app` and `--device PHONE_UDID` without `--simulator`. An App Store distribution app is not a cable-installable development build.

If you use a ZrowUI build with `export`, the following example compiles and packages the Bench demo in one command from a ZrowUI checkout. Use a new output directory for each export:

```sh
zroship build ios --simulator --config sim-input/ios.json --out Bench.app -- \
  zrowui export ios app/bench_demo_mobile --simulator --out sim-input --build-num 42
```

For a **device** export, omit `--simulator` on the producer. The resulting app still needs signing. Use your own app ID, assets and version, not the demo's, for TestFlight.

## 3. Package an IPA

Create the app in App Store Connect. Use an explicit App ID and an [App Store provisioning profile](https://developer.apple.com/help/account/provisioning-profiles/create-an-app-store-provisioning-profile/) matching your team, bundle ID and distribution certificate. The signing identity and its private key must be available to `codesign` on the signing Mac.

For an unsigned device app, supply the signing identity and provisioning profile together. For example, save this as `distribution.json`, substituting your own values:

```json
{
  "app": "device-input/Notes.app",
  "identity": "Apple Distribution: Example Company (ABCDE12345)",
  "profile": "/private/signing/Notes_AppStore.mobileprovision",
  "entitlements": "signing/Notes.entitlements"
}
```

Use only entitlements authorized by the profile. If `entitlements` is omitted, Zroship derives minimal app and team identifiers, not every capability in the profile. Supply concrete values for capabilities such as associated domains. Entitlements containing plist data or date values are unsupported. Do not ship `get-task-allow` enabled. If the app already has a valid distribution signature and embedded profile, pass just `app` to preserve them. Do not mix a pre-signed app with only one of `identity` and `profile`.

```sh
zroship pack ios --config distribution.json --format ipa --out Notes.ipa
unzip -tq Notes.ipa
zroship release ios --channel testflight --file Notes.ipa --dry-run
```

Use a fresh `--out`. Local checks do not establish that Apple will accept the build. The dry run checks the path, regular file, suffix and ZIP header only. It does not verify the archive contents, code signature or store identity. For complex targets such as app extensions with separate profiles, use Xcode's archive and export flow and pass the exported IPA directly to `release`.

ZrowUI exports contain **absolute** paths. If you move the export to a signing machine, set `app` to its location there. Keep the entire bundle intact, including file modes. Your own relative paths are interpreted from the working directory.

## 4. Upload only from the release job

Use an App Store Connect **team API key** with permission to upload builds. Give the job `ASC_KEY_ID` and `ASC_ISSUER_ID` and mount `AuthKey_<KEY_ID>.p8` in a private key search directory supported by the installed `xcrun altool --help`, such as `~/.appstoreconnect/private_keys/`. This API key is not the certificate that signs the app. Do not commit it, put it in the manifest or print it in CI logs.

Mount the `.p8` as a readable, nonempty regular file, not a symlink. These commands target the current Xcode 27 `altool` syntax. If you use a different Xcode, confirm support for `--validate-app <file>`, `--upload-app -f <file>`, `--api-key` and `--api-issuer` first. Allow enough temporary space for a private copy of the IPA. Validation and upload read the same copy.

The next command contacts Apple. Run it only when you intend to submit the build:

```sh
zroship release ios --channel testflight --file Notes.ipa --upload
```

Zroship validates the artifact with `altool` before requesting upload. An accepted upload is **not** a successful test session. Wait for processing in App Store Connect, resolve any export compliance questions, then select the build for a TestFlight group. External testing may require Beta App Review. If an upload times out, inspect App Store Connect before retrying.

See [Apple's upload workflow](https://developer.apple.com/help/app-store-connect/manage-builds/upload-builds/) and [TestFlight overview](https://developer.apple.com/help/app-store-connect/test-a-beta-version/testflight-overview/).
