# Zrow Ship

Build an embeddable patch and update SDK in Blood. Keep it independent of ZrowUI, the host language, and the distribution service.

Read `AGENTS.local.md` when present. Keep `CLAUDE.md` as a relative symlink to `AGENTS.md`, never a copy. Keep both files outside Blood package directories.

## Package boundaries

- Start with `ship_patch` and `ship_encode`. Add other packages only when a caller needs them.
- Keep `ship_patch` in pure Blood. It decodes patches and verifies output. It must not require the encoder, C++, network access, or an installer.
- Put delta creation and optional native encoders in `ship_encode`. Test the result with the client decoder.
- Keep update planning in `ship_client`. Let the host execute I/O requests and report results.
- Keep staging, activation, recovery, and rollback in `ship_install`. Never activate unverified content.
- Keep packaging, signing, and publication in `ship_pack`. Client applications must not depend on release tools.
- Implement behavior once in Blood. Expose it through thin C ABI wrappers. Document buffer ownership and lifetime at the boundary.

## Verification

- Run one Blood command at a time per checkout. Use `blood test pkg/<package>/...` while iterating.
- Run `blood check`, `blood lint`, and the relevant tests before merging code. Build and run any changed executable.
- For format changes, test existing D6 and D7 fixtures as well as new round trips. Compare reconstructed bytes with the expected output.
- Test a wrong base, truncated input, and corrupt payloads. Check that failed updates leave the active version intact.
- For C ABI changes, compile and run a C consumer against the built library.
