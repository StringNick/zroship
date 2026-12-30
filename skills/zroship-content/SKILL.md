---
name: zroship-content
description: Distribute game packs or repair large data files with a shared, content-addressed block cache.
---

Use `ship_content` when multiple releases or games share fixed-size blocks. The producer calls `ingest(root, source, 262144u64)` per asset. Export the returned `Manifest` with `std.json.encode`. Sign or authenticate the manifest outside this package. Publish each unique block under its lowercase SHA-256 filename.

On the player, create a private cache and authenticate the manifest before decoding. Limit its size and check available space. Call `missing(cache, manifest)` to get each missing or corrupt digest once. Download each object at most `manifest.block` bytes and call `put(cache, key, bytes)`; no networking or UI runs in the library. Repeat after interruption.

Call `materialize(cache, manifest, new_path, progress)` on a worker. Return false to cancel. It checks every chunk and the whole file before publishing to an unused path. Keep the active file separate and follow `zroship-update` for rollback. Do not mutate the cache or stage during assembly. No cache eviction is implicit. See `pkg/content/store_tests.blood` for a complete repair.

Reserve `output.ship-part` for the job. If both names exist after interruption, call `recover_publication(manifest, output)` before activation. It removes only a second hard link to the verified output. If only the temporary name exists, inspect the interrupted job under your exclusive lock before discarding the partial result. The host owns directory flushes for power-loss durability; file sync alone is not sufficient.
