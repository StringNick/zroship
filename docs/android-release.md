# Android releases: APK and Google Play

Use a source build of Zroship after v0.2.0. Choose **APK** for direct installation. Choose **AAB** for Google Play. An AAB cannot be installed with `adb install`. Google Play generates device-specific APKs from it.

## 1. Prepare the host

Install a JDK, Android SDK platforms and Build Tools 35 or newer for APKs. Set `JAVA_HOME` and `ANDROID_HOME` or `ANDROID_SDK_ROOT`. Put `zip`, `unzip`, `adb` and, for AAB builds, Google's `bundletool` on `PATH`. Use a recent AAPT2 with protobuf support. Check tool discovery:

```sh
zroship doctor android --json
bundletool version
```

`doctor` checks availability, not your signing identity or Play Console permissions. Zroship does not require a Gradle project. It does require compiled app code.

## 2. Prepare the input

Save `android.json` with paths relative to the current working directory. The manifest and a compiled `classes.dex` are required:

```json
{
  "manifest": "build/AndroidManifest.xml",
  "dex": "build/classes.dex",
  "resources": "build/res",
  "libraries": "build/lib",
  "assets": "build/assets"
}
```

Omit optional directories you do not use. `resources` holds Android source resources, `assets` holds raw packaged files, and `libraries` contains ABI subdirectories such as `arm64-v8a/libapp.so`. Keep keys, passwords and CI metadata outside these directories. Use a single standalone DEX from D8. Multidex and [experimental DEX 041 containers](https://source.android.com/docs/core/runtime/dex-format) are not supported.

Set the final package name, version name, unique increasing integer `android:versionCode`, SDK levels, permissions and launch activity in the manifest. Do not use `android:debuggable="true"` or `android:testOnly="true"` for distribution.

For a ZrowUI checkout with `export`, the producer can prepare all inputs without signing a debug APK:

```sh
zrowui export android app/bench_demo_mobile --build-num 42 --out android-input
```

Use `--config android-input/android.json` below. Choose a new export directory each time. An export records **absolute** paths. If you move the snapshot to another machine, update the paths in `android.json`. Use your application's package ID rather than the demo's.

## 3. Sign a release

For direct APK updates, keep the signing identity consistent with installed versions. With Play App Signing, use the **upload key** for the AAB. Google uses the app signing key for APKs served to users. An APK signed locally with a different key cannot update that Play installation.

Supply these variables to a trusted, isolated build job from its secret store:

| Variable | Value |
| --- | --- |
| `ZROSHIP_KEYSTORE` | Path to your private keystore outside the output tree |
| `ZROSHIP_KEY_ALIAS` | Key alias |
| `ZROSHIP_STORE_PASSWORD` | Keystore password |
| `ZROSHIP_KEY_PASSWORD` | Key password |

Do not pass passwords as arguments or put them in the input JSON. Disable shell tracing. Use separate compile and signing jobs if the compiler or build scripts must not see signing credentials.

### Sideloadable release APK

```sh
zroship pack android --config android.json --format apk --out Notes.apk
apksigner verify --verbose --print-certs Notes.apk
zipalign -c -P 16 4 Notes.apk
zroship run android --file Notes.apk --package com.example.notes --activity .MainActivity
```

Use the tools in `$ANDROID_HOME/build-tools/<version>/` if they are not on `PATH`. Add `--device SERIAL` to select an emulator or phone. The activity must match the app's manifest.

For local testing only, `zroship build android --debug --config android.json --out Demo.apk` uses an existing `~/.android/debug.keystore`. You can append `-- COMMAND ARGS...` to run a trusted input producer before `build`. A failed producer stops packaging. A release build does not fall back to a debug key.

### Google Play bundle

```sh
zroship pack android --config android.json --format aab --out Notes.aab
bundletool validate --bundle=Notes.aab
jarsigner -verify -verbose -certs Notes.aab
zroship release android --channel internal --package com.example.notes --file Notes.aab --dry-run
```

`bundletool` constructs the bundle from a base module and protobuf resources. AAB signing uses `jarsigner`, not `apksigner`. Do not edit the signed archive. A dry run checks the file path, suffix, ZIP header and package ID syntax without credentials, network requests or a Play edit. It does **not** verify the signature, archive contents or package ID match. Run the independent checks above. Allow enough temporary space for a private copy of the AAB when uploading.

## 4. Submit to internal testing

Create the app in Play Console and complete the initial setup, including the first manual upload if required. Configure an internal tester group. Authorize a service account for this app and the testing track. Provide `ZROSHIP_PLAY_ACCESS_TOKEN` as a short-lived OAuth bearer token with scope `https://www.googleapis.com/auth/androidpublisher`. Do not put a service account JSON file in that variable.

Only the following command submits changes to Google Play:

```sh
zroship release android --channel internal --package com.example.notes --file Notes.aab --upload
```

This creates an edit, uploads the AAB, assigns its returned version code to the internal track and commits the edit. It changes the track. Avoid concurrent Console edits or parallel jobs for the same package. A committed edit is not proof that a tester has received the build. If the commit outcome is uncertain, inspect the track and version code in Play Console before retrying.

References: [Android command-line builds](https://developer.android.com/build/building-cmdline), [apksigner](https://developer.android.com/tools/apksigner), [bundletool](https://developer.android.com/tools/bundletool), [Play edits](https://developers.google.com/android-publisher/edits), [bundle upload](https://developers.google.com/android-publisher/api-ref/rest/v3/edits.bundles/upload) and [track updates](https://developers.google.com/android-publisher/api-ref/rest/v3/edits.tracks/update).
