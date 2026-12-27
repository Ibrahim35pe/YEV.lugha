# Closure batch 36 track C — items 16 + 27

Branch `closure36-c` from `c5775af`, isolated worktree
`~/workspace/yev-wt36c`. No push. No new std units (118).

## Item 16 — secure_storage generic at-rest encryption

Before: `std/secure_storage.yev` was policy/model only,
plaintext in memory, SHA-256 integrity tag; the only real
encryption was Android Keystore AES-256-GCM inside the
Tasks app bridge for that app's own payload (closure35
item 16: PARTIAL).

Now (additions only; no existing API changed):
- Real AEAD envelope in `std/secure_storage.yev` using the
  existing `std/crypto.yev`: ChaCha20-Poly1305 (RFC 8439),
  fresh OS-CSPRNG 12-byte nonce per envelope, fail-closed
  `SEC_ERR_NO_RANDOM` if the OS cannot supply randomness.
- Two key sources:
  - passphrase: PBKDF2-HMAC-SHA256, fresh 16-byte salt,
    600000 iterations by default (OWASP figure), stored
    count capped at 2000000 on decrypt so a crafted
    envelope cannot burn unbounded CPU;
  - raw 32-byte platform key (`sec_encrypt_with_key` /
    `sec_decrypt_with_key`) for a data key unwrapped by
    Android Keystore / iOS Keychain / OS keyring; short or
    all-zero keys refused. Derived keys zeroized after use.
- Format (one hex line, safe in a plain file):
  `yevsec-enc1:chacha20poly1305:pbkdf2-sha256:<iterations>:<salt>:<nonce>:<ct||tag>`
  or `...:raw-key:0::<nonce>:<ct||tag>`. Header + caller
  context (secret name, `vault-secrets`) is the AEAD
  additional data: envelopes cannot be moved between
  secret names or contexts, KDF parameters cannot be
  altered, wrong passphrase/key or any tamper returns
  `SEC_ERR_DECRYPT` with no plaintext.
- APIs: `sec_encrypt/decrypt_with_passphrase`,
  `sec_encrypt/decrypt_with_key`,
  `sec_encrypt/decrypt_secret_value` (name-bound),
  `sec_vault_export/import_encrypted` (whole secrets
  compartment, unlocked-only, all-or-nothing restore,
  expired entries dropped not revived),
  `sec_write/read_encrypted_secret_file` (raw file holds
  only the envelope), `sec_enc_envelope_kdf`. New error
  codes `SEC_ERR_DECRYPT/NO_RANDOM/IO` (16/17/18).

Honest adapter status (also in the unit header + docs):
still no generic Android Keystore / iOS Keychain adapter
in std. Android Keystore AES-256-GCM exists only in the
Tasks bridge for its payload; iOS Keychain has no adapter.
Callers with hardware-backed keys pass the unwrapped raw
key in; passphrase callers get PBKDF2 whose strength is
the passphrase's. In-memory vault remains plaintext while
unlocked; plain snapshot still excludes secrets.

Evidence:
- `tests/engines3/secure_enc_test.yev`: 36/36 (roundtrip,
  envelope/raw-file hides secret, wrong passphrase, wrong
  raw key, tamper, context binding, cross-KDF rejection,
  vault export/import, expired not revived, file IO).
- `scripts/check_closure36_c.py`: 0 failures, including an
  independent pure-Python ChaCha20-Poly1305 +
  PBKDF2-HMAC-SHA256 oracle opening a YEV-sealed envelope
  and YEV opening a Python-sealed one (standard AEAD, not
  home-made), and the raw file on disk containing no
  secret.
- Regression: `tests/engines3/device_secure_test.yev`
  377/377; `examples/std/secure_storage.yev` unchanged
  output.

## Item 27 — device units: wiring audit + honest labeling

Verified in code, per unit (status block added to every
unit header and its `docs/std/*.md` page; README mobile
bullets corrected to match):

| unit | std layer | real adapter | wired? |
|---|---|---|---|
| camera | decision | Camera2 preview in `YevHardwareSessions.java` | NO — never instantiated/called, no CAMERA permission, bridge probes facts only |
| location | decision | `LocationManager` in `YevHardwareSessions.java` | NO — uncalled, no location permission, facts only |
| sensors | decision/processing | NDK `ASensorManager` in C bridge | YES, Tasks app only (app-specific `yev_android_sensor_*` contract, not generic std API); Java `startSensor` uncalled |
| biometric | policy | `BiometricPrompt` in `YevHardwareSessions.java` | NO — uncalled, no USE_BIOMETRIC, facts only; no iOS adapter |
| bluetooth_nfc | decision + real NDEF codec | BLE scan + NFC reader in `YevHardwareSessions.java` | NO — uncalled, no BT/NFC permissions, no GATT path, facts only |
| haptics | decision/model | Vibrator playback in C bridge `haptic_tick` | YES, Tasks app only; Java `vibrate()` uncalled |
| gpu | decision only | facts probe (GLES/Vulkan feature) | NO renderer — software RGB only |
| mobile | decision/model | Tasks app imports it, bridge feeds events | Partial: one wired consumer (Tasks), no generic runtime, no iOS |

Why not wire the Java sessions now: there is no generic
YEV-facing channel to wire them to — the bridge contract
is the Tasks app's own `yev_android_*` entry points, and
that app deliberately declares none of these permissions
(least-privilege manifest). Instantiating
`YevHardwareSessions` with no consumer would be dead code
that looks like a feature. Instead its class header now
states plainly that nothing calls it, and each unit is
labeled decision-layer with the exact wired/uncalled
status. Wiring remains future work: design a generic
app contract + per-app permission opt-in, then device
proof on a phone.

## Verification

- `scripts/check_closure36_c.py`: 0 failures.
- `secure_enc_test` 36/36, `device_secure_test` 377/377.
- `cargo fmt --check` clean; `cargo clippy --release --
  -D warnings` clean; `cargo test --release` 148/148
  (no Rust changed in this track).
- New test file is `yevc fmt`-clean; std units were
  already not fmt-clean upstream (verified on main) and
  were not wholesale-reformatted.
- Note: `scripts/gen_std_docs.py` is broken upstream at
  `c5775af` (missing `examples/std/android_decisions.yev`,
  reproduced on main), so `docs/std/*.md` pages for the
  touched units were updated by hand to mirror the unit
  headers; regenerate once the generator is fixed.
