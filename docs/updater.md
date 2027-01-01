# Signed desktop updates

Zroship 0.2.0 adds an opt-in signed feed and a high-level updater. The first adapter updates **macOS app bundles**. Apps on other platforms can use `ship_client.verify_feed`, `ship_install.download` and `ship_install.activate_checked` independently.

## Create a channel

Install `minisign` on the build host. Store a dedicated noninteractive secret key outside the project, all resources and all output locations. Restrict its permissions and mount it only on trusted signing machines. Do not pass the key contents as a CLI argument. For an isolated local experiment only:

```sh
keys=$(mktemp -d)
minisign -G -W -s "$keys/ci.key" -p "$keys/ci.pub"
zroship release --config examples/release.json --channel canary --ad-hoc \
  --metadata-key "$keys/ci.key" --metadata-pub "$keys/ci.pub" --out dist
```

`-W` creates an unencrypted private key. Do not use these example keys for production. Replace `--ad-hoc` with an appropriate Apple signing identity and configure notarization before shipping. Metadata signing authenticates the channel, not the Apple code signature.

The CLI signs the exact schema-3 `latest.json` bytes, verifies the result and writes `latest.signed.json` in the existing `zrowui-signed/1` envelope format. It uses the `zrowui-manifest-v1` trusted comment. With `--upload` the signed pointer follows the immutable assets. The unsigned pointer is still emitted for existing consumers. A signed client must never fall back to it. Changelogs and DMG links are not independently authenticated downloads.

Use full releases including any components for signed channels. Component-only signing is rejected. The local marker prevents an accidental unsigned follow-up on the same machine. Keep `.zroship/` between runs; local and published signing histories are intentionally separate. When switching an existing channel to signing, changing its destination, or using a new host, specify an explicit `--build-num` higher than any previously distributed build. Maintain this floor in CI independently of the cache.

## Check, install, probe

Pin the public key's Base64 line in the app, not a URL that supplies both keys and metadata. Replace the example paths with absolute paths. A probe is a **local, trusted executable** which exits zero only when the new app is healthy, not a command supplied by the channel. It should exit promptly and avoid changing the bundle. `timeout_ms` defaults to 15 seconds.

```blood
let u = ship_updater.Updater {
    feed: "https://updates.example.org/org.example.demo/stable/latest.signed.json",
    policy: ship_client.FeedPolicy {
        public_key: pinned_key, app_id: "org.example.demo", channel: "stable", target: "aarch64-macos"
    },
    installed: "/Applications/Demo.app", cache: private_cache,
    health: ship_install.HealthCheck {
        program: "/Applications/Demo.app/Contents/MacOS/Demo", args: ["--health-check"]
    }
}
if u.check()? is .Some(offer) && offer.build > blocked_build {
    match u.install(offer, |event| true)? {
        .Installed { previous_build, build } => {
            // Persist `offer.issued` and `build`, verify the app is healthy, then retire the verified backup.
            let _ = u.retire_backup(previous_build)?
        }
        .RolledBack { failed_build, restored_build } => {
            // Persist `failed_build` to skip it on future checks, then retire the verified failed candidate.
            blocked_build = failed_build
            let _ = u.retire_failed(failed_build)?
        }
        .Current => {}
    }
}
```

`run` checks, downloads a delta chain when suitable (otherwise the full archive), verifies the reconstructed tree and Apple signing identity, exchanges the bundles and runs the probe. `.Installed { previous_build, build }` reports both builds and does not relaunch a GUI. `.RolledBack { failed_build, restored_build }` means the probe failed and the previous app was restored; persist `failed_build` so future checks skip that build instead of retrying it. A rollback error requires manual recovery. Persist the highest accepted `offer.issued` and build in protected storage; supply `policy.last_issued` and `minimum_build` on subsequent checks. The default maximum feed age is seven days. Development mode permits ad-hoc signatures and HTTP loopback feeds; never enable it for deployed clients.

Serialize the operation in a worker or helper with permission to update the app. Reserve the sibling `.<name>.app.update` path. Call `u.retire_backup(previous_build)` after verifying a successful update and `u.retire_failed(failed_build)` after a rollback. Each method returns `false` if no stage exists and fails with `.StageOccupied` without deleting unless the sibling is a real directory matching the running app's signing identity and the expected build (strictly older for backups, strictly newer for failed candidates). An unknown file, directory, symlink, or mismatched bundle is never discarded by the updater, and a failure before bundle exchange leaves any staged path for manual inspection. Probe rollback is for reported failures and timeouts, not a substitute for a crash supervisor or power-loss recovery.

## HTTP transport

`ship_install.download` runs `curl` with its config disabled and uses 1 MiB ranges. HTTPS is required except for literal loopback test hosts. Use a final URL, not a redirect. Supply an authenticated size and digest. Each range has up to three attempts by default, a connection timeout of 8 seconds and a transfer timeout of 45 seconds. Cancellation is checked between ranges. Both range and metadata requests retry transport failures, HTTP 408, 429 and 5xx. Other 4xx responses return `BadStatus` immediately, and 3xx responses return `RedirectDenied`.

A server that ignores Range must return the exact full object; it is never appended to a prefix. Final verification uses SHA-256 before publishing a new path. Reserve `path.part` in a private directory under exclusive access across restarts. An oversized partial file restarts at zero. If the process stopped between linking the verified file and removing the partial name, repeat the same download. It verifies the two links and digest before removing the partial name, without contacting the server. An existing final path must match the digest. The caller owns cache eviction.

See [the executable example](../pkg/updater/app_tests.blood), [HTTP fault tests](../pkg/install/http_tests.blood) and [CLI signing tests](../tests/signed.py). On a macOS development host the signed integration tests use `minisign`, Python 3, Xcode command-line tools and temporary test keys. Blood 0.0.29 cryptographic primitives have not been independently audited.
