---
name: zroship-update
description: Embed the headless Zrow Ship update client, wire progress to a custom UI, and resume a local update after cancellation.
---

Choose one format. The C decoder consumes single-file D7 patches made with `zroship delta create`. Use `zroship stream create` and `ship_install` for large files. Do not feed a release channel's whole-app tree delta to the single-file API.

Run `ship_install.apply_with` on a worker. Set `expected_target` from trusted metadata, not from the patch itself. Forward `phase`, `done` and `total` to your UI. Totals are per phase. Return false to cancel. Use a private `resume` path on the destination filesystem. Do not modify the stage or directory while a job runs. Retry with the same stage. A mismatched prefix fails instead of overwriting user data. See `app/ship/headless_tests.blood` for both cancellation points.

Other hosts can spawn `zroship stream apply OLD PATCH -o NEW --resume STAGE --events` and parse one JSON object per stdout line. Only successful process exit means completion. An event named `publish` is not success. If cleanup fails after linking, `PublishedCleanupPending` means the target already exists. Do not write to the remaining staging name.

The caller owns download, signature policy, lifecycle and activation. On a store-managed mobile app, patch permitted data assets only. Preserve the previous version until the new one starts successfully.
