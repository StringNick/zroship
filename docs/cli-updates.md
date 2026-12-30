# Updating the Zroship executable

These commands are in the source tree after v0.2.0. They update the standalone `zroship` executable, not your app, its SDK dependency or the [app update channel](updater.md). The original v0.2.0 archives do not include these commands and are not signed update targets.

Run `zroship doctor` or `zroship doctor --json` to check tool paths locally. Missing optional tools are informational. The JSON object has `version`, `target` and a `tools` array. Each entry has `name`, `task`, `available` and `path` (empty if missing). No tool is launched.

## Check and install

1. `zroship --check-update` uses curl over HTTPS to read the latest stable GitHub tag. This is an availability hint, not a signature check. It does not download an archive or change the installation.
2. Obtain the CLI publisher's minisign public key through a trusted channel independent of the download. Verify it before saving the two-line `.pub` file as `~/.config/zroship/cli.pub` (a regular file, not a symlink). Never use a key supplied by an untrusted mirror. No production key is distributed with this change.
3. Run `zroship --update` in a user-owned installation, without `sudo`. It only upgrades. `zroship --update 1.2.3` or `zroship --update v1.2.3` requests that exact version, including a downgrade. The current version is a no-op. Only three decimal components without leading zeros are accepted. Use the package manager instead for managed installations.

The updater requires `curl` on `PATH`, `/usr/bin/tar`, a writable installation directory without group or public write access, and a filesystem supporting atomic exchange. It resolves the running executable, not another copy on `PATH`. Supported targets are `macos-arm64`, `linux-arm64` and `linux-x86_64`. Exit codes: 0 for a successful check, update or no-op; 1 for failure; 2 for invalid usage.

The updater reserves `zroship.update` next to the executable, verifies the signed manifest with `ship_client`, and checks archive and binary sizes and SHA-256 digests. It reads only the `zroship` member from tar, checks `--version`, exchanges the files with `ship_install`, then checks the installed copy. A failed health check triggers rollback. If interrupted or unable to confirm the result, inspect both the installed file and `zroship.update/zroship` before clearing the directory. It may contain the previous executable. Do not remove the directory while an update is running.

## Prepare signed release assets

Run `sh tools/release.sh` on each supported host. It remains credential-free and refuses to replace an archive if its `.signed.json` already exists. Finish building before signing; do not run both steps concurrently in the same output directory. On the signing host, verify the builds and sign each finished archive separately using Python 3 and minisign. For example, with `VERSION` set to the exact CLI version without `v`:

```sh
python3 tools/sign-cli.py --version "$VERSION" \
  --archive "target/release-v$VERSION/macos-arm64/zroship-macos-arm64.tar.gz" \
  --key "$CLI_SIGNING_KEY" --pub "$CLI_PUBLIC_KEY"
```

Use a dedicated, protected, unencrypted minisign secret key outside the output directory. The signer does not run the executable; the release build must check its version and architecture. It independently verifies the signature and refuses to overwrite existing metadata. Publish each `.tar.gz.signed.json` next to the corresponding `.tar.gz` and `.tar.gz.sha256` under the matching `vVERSION` tag. Do not repack or replace signed assets. Distribute the public key separately.

The `zrowui-signed/1` envelope uses the `zrowui-manifest-v1` trusted comment. Its payload contains exactly `type` (`zroship-cli/1`), `version`, `target`, `size`, `sha256`, `binary_size` and `binary_sha256`. Limits: 64 MiB compressed, 128 MiB executable. The CLI uses the SDK verifier; it does not require the minisign executable.
