# YEV deepen wave 11 — engines track (secure storage / files+share / AHAP)

Standard (Ibrahim, sharpened 2026-12-25): each stage completes
its thing **entirely** against both specification documents
plus competitor parity — not a self-declared subset. This file
enumerates **every** document requirement for the two engines
(plus the wave-10 AHAP remainder in haptics), marks it
met/unmet, and splits unmet into (a) closable here — finished
in this wave, none left knowingly in the enumeration below —
and (b) externally blocked (real device hardware, platform
adapters, macOS/Xcode, device tests).

Honest counter unchanged: **0 of 31 spec chapters and 0
engines/libraries are complete in the full sense of the two
documents**, because both engines below still lack their real
platform adapter and on-device proof. Nothing here claims a
real Keystore/Keychain, picker or share sheet was driven, and
no cryptography was invented: the keystore layer names the
platform mechanism and decides policy; the adapter owns keys
and ciphers.

Sources: Mobile Extensions 0.1 ch.6 (Files&Share engine,
permission broker principles), §7.2 Secure Storage, §8.3 deep
links, ch.10 security/privacy, §11.1 mandatory test types,
§11.2 diagnostics redaction, ch.14 proposed APIs
(`SecureStore.get/set` with access policy, `MediaPicker`);
main Specification Draft 0.2 (least-privilege capabilities,
no embedded secrets, explicit Result outcomes, versioned
serialization). Competitor parity: Android Keystore +
EncryptedFile + BiometricPrompt auth validity, iOS Keychain
accessibility classes + Data Protection + Secure Enclave;
Android SAF + persistable URI grants + ShareSheet, iOS
document picker + security-scoped bookmarks + share sheet +
UTType.

Verification: `python3 scripts/check_deepen11_engines.py` —
YEV assertions + outside-developer trial, with independent
Python references (snapshot SHA-256/base64 via hashlib,
AHAP parsed with `json`, policy decision table, quota/stream
per-mille and chunk arithmetic, MIME/UTI and link parsing).
**Not run in this wave**: the first shell command in this
tree failed an execution-risk check, so no code from the tree
was executed here (see "Blocked" below). The check script is
written to the same pattern as `check_deepen10_engines.py`
and must be run by the coordinator before merge; line/check
counts below are therefore stated as written, not as passed.

## Defects found by probing (code-verified), then fixed

Secure storage: camelCase/fused sensitive keys (`authToken`,
`privateKey`, `APIKey`, `apikey`, `token2`) walked into plain
settings past the separator-only check; file names
`/etc/passwd`, `a//b`, `a/./b`, `a\b` were valid; the
integrity-tag material `salt:key:value` was ambiguous
(key `a:b`/value `c` ≡ key `a`/value `b:c`); a failed
re-authentication left the vault unlocked; a regressed clock
reported the vault unlocked and refreshed activity into the
past; lockout escalation never reset on success and its delay
loop walked the whole lifetime count; `sec_secret_version`
answered while locked (contradicting gated secret names) and
`sec_secret_rotate` leaked existence while locked
(NOT_FOUND vs LOCKED); snapshot export carried a
secret-named file (`credentials.json`) in the clear, and
import accepted duplicate keys and sensitive-named entries;
per-entry caps allowed ~1 GiB of files / 64 MiB of secrets in
total.

Files/share: negative share size was accepted by every
target; grants lived one tick past their ttl (expiry was
exclusive in name only); `fsh_quota_milli` and chunk-count
arithmetic overflowed on large valid sizes, and file sizes
themselves were unbounded so usage sums could overflow;
MIME validation accepted `-/-`, `image/.png`, `image/png.`;
filename sanitization kept Windows reserved names (`CON`,
`nul.txt`) and Unicode bidi-override spoofing characters, and
truncation could split a UTF-8 sequence; cache eviction
dropped records without telling the adapter which real files
to delete; a read grant survived deletion of its file.

Haptics: AHAP import/export was the named wave-10 (a)
remainder — now implemented with strict structural
validation (below).

## std/secure_storage.yev — requirement enumeration

| Requirement | State |
|---|---|
| Settings / files / secrets strictly separated (§7.2); sensitive-looking keys refused in settings, recommended compartment queryable | met |
| Secrets encrypted via system keystore, never in plain config/logs (§7.2, 10.1) | met as policy/abstraction: access classes (when-unlocked / after-first-unlock / when-passcode-set-this-device-only), this-device-only, hardware-backed requirement, key-alias + platform-algorithm allowlist (invented ciphers refused by name); real Keystore/Keychain encryption is adapter (b) |
| `SecureStore.get/set(key, value, policy)` with explicit access policy (§7.2 table, ch.14) | met: per-secret policy store, managed put/get re-decides against current device state |
| Lock state, idle auto-lock, escalating lockout, expiry + purge, rotation/versioning, metadata without value, rotation-need by age/expiry | met |
| Biometric gate: required strength, per-use vs validity-window auth, credential fallback, enrollment-change invalidation (secret destroyed, not just refused), auth-required vs auth-unavailable vs invalidated vs keystore-unavailable outcomes | met (decision layer; prompt itself is adapter/biometric engine) |
| Backup exclusion: secrets excluded unless policy allows backup **and** leaving the device; snapshot (settings+files only) excludes sensitive-named entries countably; backup-excluded key list for manifests | met |
| Redaction: diagnostics, per-compartment value redaction, log-line `name=value` redaction (§11.2) | met |
| Integrity: length-prefixed SHA-256 tags (not encryption, not a MAC — stated in file), whole-vault verify, corrupt secret never returned | met |
| Typed settings (int/bool) with missing-vs-malformed distinction; file info/rename without overwrite; wipe secrets/all for account deletion | met |
| Explicit error outcomes with names (locked/auth-required/auth-unavailable/invalidated/keystore-unavailable/policy-denied/…) | met |
| Real Android Keystore/EncryptedFile adapter (hardware-backed keys, StrongBox) | **unmet (b)** — needs device + platform code |
| Real iOS Keychain/Data Protection adapter (Secure Enclave, accessibility classes enforced by OS) | **unmet (b)** — macOS/Xcode + device |
| Device tests on a real phone (§11.1), incl. biometric enrollment-change behaviour | **unmet (b)** |
| In-memory zeroization of plaintext on lock/wipe | unmet — adapter duty, stated in file header (b: runtime/adapter, not closable in this model layer) |

Remaining (a) closable-here: none known in this enumeration.

## std/files_share.yev — requirement enumeration

| Requirement | State |
|---|---|
| Open/save/share through system pickers, respecting granted scope (ch.6) | met as model: picker request validation (mode/types/count/size), selection validation (wrong type / too many / oversize / empty=cancelled), save-name sanitization + type agreement; real SAF/document-picker UI is adapter (b) |
| Scoped grants: expiring, revocable (single + all-for-target), write only into inbox/temp, read grant ends when file deleted | met |
| Persistable grants / security-scoped bookmarks: survive session, revocable, identity-bound (replaced file does not inherit) | met (decision layer) |
| Share sheet: targets, MIME-pattern eligibility, per-target limits, whole-payload verdict (text+subject+link+≤32 attachments, total size), eligible list, completed/cancelled/unavailable/failed outcome validity | met |
| MIME guess/match/mismatch + UTI mapping and UTType conformance | met |
| Sandbox areas (documents/cache/temp/inbox) with quotas, LRU cache eviction **plan** for the adapter, rename/copy conflict outcomes, backup/persistence/clear-on-launch area policy | met |
| Path safety: normalization, strict no-`.`/`..` form for grants, join/dirname/is-child, symlink-aware resolution with loop/escape refusal, filename sanitization (reserved names, bidi controls, UTF-8-safe truncation) | met (lexical + reported-symlink model; real filesystem is adapter) |
| Attachments + size/streaming: chunk plan, stream state (pause/resume/cancel, completion only at exact byte count, unknown-length streams, progress) | met |
| Deep/share links (§8.3): https-only, host allowlist with subdomain rule (lookalikes refused), credentials-in-URL and percent-encoded traversal refused, route extraction, share-link building | met |
| Explicit outcomes with names (cancelled/unavailable/denied/too-many/conflict/invalid-link/stream-state/…) | met |
| Real Android SAF/ShareSheet adapter | **unmet (b)** — needs device |
| Real iOS document picker/share sheet adapter, security-scoped bookmark persistence by OS | **unmet (b)** — macOS/Xcode + device |
| Device tests on a real phone (§11.1) | **unmet (b)** |
| Cloud/link hosting for share links (a URL that resolves for recipients) | **unmet (b)** — hosting/service, not closable here; link validation/building is met |

Remaining (a) closable-here: none known in this enumeration.

## std/haptics.yev — AHAP remainder (wave-10 (a))

| Requirement | State |
|---|---|
| AHAP export: Version/Metadata/Pattern, HapticContinuous events at absolute times, intensity/sharpness parameters, pauses as gaps (trailing pause unrepresentable — documented) | met |
| AHAP import validation: JSON structure, version, entry shape, event types (HapticTransient/HapticContinuous/AudioCustom/AudioContinuous), parameter IDs + value ranges, duplicates, curve control points in time order — each refusal named | met |
| Conversion honesty: transient/continuous convert (CHHaptics defaults: intensity 1.0, sharpness 0.5, transient 30 ms); audio events, parameter curves and overlapping events validate as AHAP but are refused whole for conversion, never dropped/approximated | met |
| Real CHHaptics playback of AHAP on iOS | **unmet (b)** — macOS/Xcode + device (as wave 10) |

## Classification

Both engines: **decision/state/computation layer complete
against the enumeration above; partial in the documents' full
sense** until real platform adapters exist and pass device
tests on a real phone. Haptics' AHAP remainder is closed at
the same layer. The gap is exactly the adapter + device
proof (plus link hosting) — no silent stubs remain in these
files.

## Blocked

- **Execution in this tree was blocked**: the first shell
  command failed an execution-risk check, so
  `scripts/check_deepen11_engines.py`, `check_engines.py`
  coexistence, and `cargo test` were **not run** here. The
  coordinator must run them before merge and fix anything the
  compiler rejects; counts in this file are as-written.
- Untouched per instructions: generic classes, YAML/Markdown/
  Template, docs/examples tracks; no other std/src/runtime/
  selfhost/android/README/SPEC_COVERAGE/DEEPEN11 edits.
