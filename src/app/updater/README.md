# `app/updater`

Shared self-update library for Xu applications and CLI tools implementing **Unified Updater Contract v1**:

- HTTPS enforcement (loopback permitted for offline tests, opt-in `allow_insecure_http`)
- GitHub Releases API discovery with zero-quota `SHA256SUMS.txt` / `SHA256SUMS` fallback and custom mirror support
- Optional or fail-closed Ed25519 signature verification over `<sig_domain>\n<sums_body>` (`SHA256SUMS.sig`)
- Pre-extraction SHA-256 verification
- Zip-Slip, drive-letter, symlink, and device-node rejection during `.tar.gz` / `.zip` extraction
- Native binary magic verification (Mach-O, ELF, PE)
- Atomic binary replacement, companion binaries/directories update, EXDEV-safe macOS `.app` bundle swap, and `.prev` rollback
- Non-blocking `TaskHost` (`chan UpdateAsyncEvent{cap: 1}` + `task_poll`) for desktop GUIs
- Standard CLI runner (`run_cli`) and Unified Contract v1 JSON encoders (`info_to_json`, `apply_result_to_json`, `rollback_to_json`)
- Freestanding `$xuos` stubs in `stub.xu`
