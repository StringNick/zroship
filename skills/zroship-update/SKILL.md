---
name: zroship-update
description: Embed the headless Zrow Ship update client, wire progress to a custom UI, and resume a local update after cancellation.
---

Choose one format. The C decoder consumes single-file D7 patches made with `zroship delta create`. Use `zroship stream create` and `ship_install` for large files. Do not feed a release channel's whole-app tree delta to the single-file API.

Run `ship_install.apply_with` on a worker. Set `expected_target` from trusted metadata, not from the patch itself. Forward `phase`, `done` and `total` to your UI. Totals are per phase. Return false to cancel. Use a private `resume` path on the destination filesystem. Do not modify the stage or directory while a job runs. Retry with the same stage. A mismatched prefix fails instead of overwriting user data. See `app/ship/headless_tests.blood` for both cancellation points.

Other hosts can spawn `zroship stream apply OLD PATCH -o NEW --resume STAGE --events` and parse one JSON object per stdout line. Only successful process exit means completion. An event named `publish` is not success. If cleanup fails after linking, `PublishedCleanupPending` means the target already exists. Do not write to the remaining staging name.

For a complete macOS flow, see `ship_updater.Updater` in `docs/updater.md`. Use `ship_install.download` for verified HTTP Range transfers and `activate_checked` for a data-file probe. The caller owns trusted keys, protected state and lifecycle. On a store-managed mobile app, patch permitted data assets only. Preserve the previous version until the new one starts successfully.

## Trust and activation

Build the request for `ship_client.verify_bundle_json` locally. Pin roots in the app. Supply a trusted clock, app, channel, target, installed build and the previous saved state. Only the envelopes and descriptor come from the server. Follow the returned disposition, persist `proposedState` in protected storage and check the selected artifact size and SHA-256 before decoding it. See `pkg/client/policy_verify_tests.blood` for rotation, revocation and replay cases. The separate unsigned `selection_from_descriptor` route and `ship_release` channel JSON do not authenticate a publisher. Use the explicit signing flags on full releases and consume `latest.signed.json` with `ship_client.verify_feed`; this is distinct from the multi-key bundle protocol.

For data files, persist a `ship_install.Activation` intent with active/staged paths and the trusted previous/next SHA-256 hashes. Keep the directory private and serialize updates. Call `activate(intent, .Next)` on filesystems with atomic exchange. On restart use `layout(intent)` to distinguish the two states. A failed health check can request `activate(intent, .Previous)`; both directions are idempotent. Never use it to bypass platform app signatures or anti-downgrade policy.

Recovery covers process interruption, not sudden power loss. The host must flush the affected parent directories before clearing its persisted intent if it requires power-loss durability.
