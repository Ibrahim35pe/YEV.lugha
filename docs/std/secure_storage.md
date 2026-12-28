# `std/secure_storage.yev`

YEV secure storage engine (written in YEV): three strictly
separated compartments -- settings (plain preferences), files
(private app files) and secrets (tokens/keys) -- with lock
state, expiry, integrity tags and redacted diagnostics.

Honest scope, stated plainly because this is security code:
* At-rest encryption (closure36-c, additions only): the
sec_encrypt_*/sec_decrypt_* and sec_vault_*_encrypted /
sec_*_encrypted_secret_file APIs at the end of this file
are REAL generic AEAD -- ChaCha20-Poly1305 from
std/crypto.yev (RFC 8439, vector-tested there), a fresh
OS-CSPRNG nonce per envelope, and either a passphrase
stretched with PBKDF2-HMAC-SHA256 (fresh 16-byte salt,
600000 iterations by default) or a raw 32-byte key the
platform adapter supplies (e.g. a data key unwrapped by
Android Keystore / iOS Keychain). A wrong passphrase/key
or any tampering fails the Poly1305 tag and returns
SEC_ERR_DECRYPT with no plaintext. The envelope is hex
text, so a raw file holding it does not contain the
secret. What this does NOT do: the in-memory vault above
still holds plaintext while unlocked (lock revokes API
access; values are not zeroized), the plain snapshot
export still carries settings/files only, and there is
still no generic Keystore/Keychain adapter in std --
Android Keystore AES-256-GCM exists only in the Tasks
app bridge (android/yev_android_bridge.c, its own
payload), and iOS Keychain has no adapter yet. A caller
wanting hardware-backed keys must obtain the raw key
from its platform adapter and pass it in; a caller with
only a passphrase gets PBKDF2, whose strength is the
passphrase's strength.
* The SHA-256 tag on each secret (from std/hash.yev) is an
INTEGRITY check: it detects corruption or tampering of
the stored value. It is not encryption and not a keyed
MAC -- anyone holding the value and the salt can recompute
it. It never substitutes for keystore encryption.
* Unlock is reported by the adapter as a boolean verdict
(biometric/PIN checked by the OS). No PIN, password or
biometric sample ever enters this engine.
* Secrets are never exported: the snapshot format carries
settings and files only, and diagnostics redact secret
values unconditionally.
* In-memory values in this model are not zeroized on lock;
a production adapter must drop/zeroize its plaintext
copies. Locking here revokes ACCESS through this API and
that boundary is what the tests prove.

Rules enforced here:
* compartments are separate namespaces: the same key may
exist in settings, files and secrets independently, and
no API crosses between them.
* a sensitive-looking key (password/token/secret/...) is
refused in plain settings, pointing at the secrets
compartment instead of silently storing it in the clear.
* secrets require an unlocked vault; unlock auto-expires
after an idle timeout, failed unlocks lock out with
escalating delay, and expired secrets are purged on read.

## Status

**(2) complete except deferred device/platform proof** — component `secure_storage`; audit basis: closure16-d (2) list #6. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/secure_storage.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/secure_storage.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/secure_storage.yev (see docs/std/secure_storage.md).
// Build and run: yevc run examples/std/secure_storage.yev
// Expected stdout:
// key_ok=true
// sensitive=true
// unlocked=false
import "../../std/secure_storage.yev";

fn main() -> Int {
    println("key_ok=" + to_string(sec_key_valid(&"api_token")));
    println("sensitive=" + to_string(sec_key_looks_sensitive(&"password")));
    var vault = sec_vault_new(&"example-salt");
    println("unlocked=" + to_string(sec_is_unlocked(&vault, 0)));
    return 0;
}
```

Output:

```output
key_ok=true
sensitive=true
unlocked=false
```

## Types

- `struct SecSetting`
- `struct SecFile`
- `struct SecSecret`
- `struct SecVault`
- `struct SecSecretResult`
- `struct SecAccessPolicy`
- `struct SecDeviceState`
- `struct SecKeystoreInfo`
- `struct SecIntResult`
- `struct SecBoolResult`
- `struct SecFileInfo`
- `struct SecSecretMetadata`
- `struct SecPolicyEntry`
- `struct SecPolicyStore`

## Constants

`SEC_OK`, `SEC_ERR_BAD_KEY`, `SEC_ERR_LOCKED`, `SEC_ERR_NOT_FOUND`, `SEC_ERR_EXPIRED`, `SEC_ERR_INTEGRITY`, `SEC_ERR_TOO_BIG`, `SEC_ERR_USE_SECRETS`, `SEC_ERR_LOCKOUT`, `SEC_ERR_BAD_INPUT`, `SEC_ERR_TAMPERED_SNAPSHOT`, `SEC_ERR_AUTH_REQUIRED`, `SEC_ERR_AUTH_UNAVAILABLE`, `SEC_ERR_INVALIDATED`, `SEC_ERR_KEYSTORE_UNAVAILABLE`, `SEC_ERR_POLICY_DENIED`, `SEC_ERR_DECRYPT`, `SEC_ERR_NO_RANDOM`, `SEC_ERR_IO`, `SEC_COMPARTMENT_SETTINGS`, `SEC_COMPARTMENT_FILES`, `SEC_COMPARTMENT_SECRETS`, `SEC_ACCESS_WHEN_UNLOCKED`, `SEC_ACCESS_AFTER_FIRST_UNLOCK`, `SEC_ACCESS_WHEN_PASSCODE_SET`, `SEC_PLATFORM_UNKNOWN`, `SEC_PLATFORM_ANDROID`, `SEC_PLATFORM_IOS`, `SEC_MAX_SETTINGS_VALUE`, `SEC_MAX_FILE_BYTES`, `SEC_MAX_SECRET_BYTES`, `SEC_MAX_ENTRIES`, `SEC_MAX_TOTAL_FILE_BYTES`, `SEC_MAX_TOTAL_SECRET_BYTES`, `SEC_UNLOCK_IDLE_SECONDS`, `SEC_MAX_UNLOCK_FAILURES`, `SEC_ENC_PBKDF2_DEFAULT_ITERATIONS`, `SEC_ENC_PBKDF2_MAX_ITERATIONS`, `SEC_ENC_MAX_PLAINTEXT_BYTES`

## Functions

105 top-level functions. Methods on the types above are documented by their declarations in `std/secure_storage.yev` and by `yevc doc std/secure_storage.yev`.

```text
fn sec_copy(s: &String) -> String
fn sec_lower(s: &String) -> String
fn sec_key_valid(key: &String) -> Bool
fn sec_word_sensitive(word: &String) -> Bool
fn sec_key_looks_sensitive(key: &String) -> Bool
fn sec_tags_equal(a: &String, b: &String) -> Bool
fn sec_vault_new(salt: &String) -> SecVault
fn sec_tag(vault: &SecVault, key: &String, value: &String) -> String
fn sec_elapsed_gt(now: Int, since: Int, limit: Int) -> Bool
fn sec_add_saturating(a: Int, b: Int) -> Int
fn sec_is_unlocked(vault: &SecVault, now: Int) -> Bool
fn sec_unlock(vault: &mut SecVault, verified: Bool, now: Int) -> Int
fn sec_lock(vault: &mut SecVault) -> Unit
fn sec_lockout_remaining(vault: &SecVault, now: Int) -> Int
fn sec_require_unlocked(vault: &mut SecVault, now: Int) -> Int
fn sec_setting_index(vault: &SecVault, key: &String) -> Int
fn sec_settings_put(vault: &mut SecVault, key: &String, value: &String) -> Int
fn sec_settings_get(vault: &SecVault, key: &String) -> Option<String>
fn sec_settings_delete(vault: &mut SecVault, key: &String) -> Bool
fn sec_settings_keys(vault: &SecVault) -> List<String>
fn sec_file_index(vault: &SecVault, name: &String) -> Int
fn sec_files_put(vault: &mut SecVault, name: &String, content: &String, now: Int) -> Int
fn sec_files_get(vault: &SecVault, name: &String) -> Option<String>
fn sec_files_delete(vault: &mut SecVault, name: &String) -> Bool
fn sec_files_list(vault: &SecVault) -> List<String>
fn sec_files_total_bytes(vault: &SecVault) -> Int
fn sec_secret_index(vault: &SecVault, key: &String) -> Int
fn sec_secret_put(vault: &mut SecVault, key: &String, value: &String, now: Int, expires_at: Int) -> Int
fn sec_secret_get(vault: &mut SecVault, key: &String, now: Int) -> SecSecretResult
fn sec_secret_remove_at(vault: &mut SecVault, at: Int) -> Unit
fn sec_secret_delete(vault: &mut SecVault, key: &String, now: Int) -> Int
fn sec_secret_names(vault: &mut SecVault, now: Int) -> List<String>
fn sec_secret_version(vault: &SecVault, key: &String) -> Int
fn sec_purge_expired(vault: &mut SecVault, now: Int) -> Int
fn sec_simulate_corruption(vault: &mut SecVault, key: &String) -> Bool
fn sec_diagnostics(vault: &SecVault, now: Int) -> String
fn sec_snapshot_excluded_count(vault: &SecVault) -> Int
fn sec_snapshot_export(vault: &SecVault) -> String
fn sec_split_lines(s: &String) -> List<String>
fn sec_split_spaces(s: &String) -> List<String>
fn sec_snapshot_import(vault: &mut SecVault, snapshot: &String, now: Int) -> Int
fn sec_error_name(code: Int) -> String
fn sec_password_strength(pw: &String) -> Int
fn sec_contains_word(haystack: &String, needle: &String) -> Bool
fn sec_constant_time_equal(a: &String, b: &String) -> Bool
fn sec_secret_rotate(vault: &mut SecVault, key: &String, new_value: &String, now: Int, expires_at: Int) -> Int
fn sec_expiring_within(vault: &SecVault, now: Int, window_s: Int) -> Int
fn sec_policy_new(key_alias: &String) -> SecAccessPolicy
fn sec_policy_clone(p: &SecAccessPolicy) -> SecAccessPolicy
fn sec_policy_error(p: &SecAccessPolicy) -> String
fn sec_policy_valid(p: &SecAccessPolicy) -> Bool
fn sec_access_class_name(access_class: Int) -> String
fn sec_compartment_name(compartment: Int) -> String
fn sec_recommended_compartment(key: &String, declared: Int) -> Int
fn sec_device_new(platform: Int) -> SecDeviceState
fn sec_policy_decision(p: &SecAccessPolicy, device: &SecDeviceState, now: Int, last_auth_at: Int, enrollment_version_at_store: Int) -> Int
fn sec_backup_included(p: &SecAccessPolicy, compartment: Int) -> Bool
fn sec_algorithm_allowed(algorithm: &String) -> Bool
fn sec_keystore_error(info: &SecKeystoreInfo) -> String
fn sec_keystore_meets_policy(p: &SecAccessPolicy, info: &SecKeystoreInfo) -> Bool
fn sec_redacted_value(compartment: Int, key: &String, value: &String) -> String
fn sec_redact_word_byte(b: Int) -> Bool
fn sec_redact_log_line(line: &String) -> String
fn sec_redact_skip_value(line: &String, v: Int) -> Int
fn sec_settings_put_int(vault: &mut SecVault, key: &String, value: Int) -> Int
fn sec_settings_put_bool(vault: &mut SecVault, key: &String, value: Bool) -> Int
fn sec_settings_get_int(vault: &SecVault, key: &String) -> SecIntResult
fn sec_settings_get_bool(vault: &SecVault, key: &String) -> SecBoolResult
fn sec_files_info(vault: &SecVault, name: &String) -> SecFileInfo
fn sec_files_rename(vault: &mut SecVault, from: &String, to: &String, now: Int) -> Int
fn sec_secrets_total_bytes(vault: &SecVault) -> Int
fn sec_vault_salt_ok(vault: &SecVault) -> Bool
fn sec_unlock_remaining(vault: &SecVault, now: Int) -> Int
fn sec_secret_metadata(vault: &mut SecVault, key: &String, now: Int) -> SecSecretMetadata
fn sec_secret_needs_rotation(vault: &mut SecVault, key: &String, now: Int, max_age_seconds: Int, warn_window_seconds: Int) -> Bool
fn sec_verify_integrity(vault: &mut SecVault, now: Int) -> Int
fn sec_wipe_secrets(vault: &mut SecVault) -> Int
fn sec_wipe_all(vault: &mut SecVault) -> Int
fn sec_policy_store_new() -> SecPolicyStore
fn sec_policy_index(store: &SecPolicyStore, key: &String) -> Int
fn sec_policy_store_remove(store: &mut SecPolicyStore, key: &String) -> Bool
fn sec_managed_secret_put(vault: &mut SecVault, store: &mut SecPolicyStore, device: &SecDeviceState, key: &String, value: &String, policy: &SecAccessPolicy, now: Int, expires_at: Int, last_auth_at: Int) -> Int
fn sec_managed_secret_get(vault: &mut SecVault, store: &mut SecPolicyStore, device: &SecDeviceState, key: &String, now: Int, last_auth_at: Int) -> SecSecretResult
fn sec_managed_secret_delete(vault: &mut SecVault, store: &mut SecPolicyStore, key: &String, now: Int) -> Int
fn sec_on_enrollment_changed(vault: &mut SecVault, store: &SecPolicyStore, new_enrollment_version: Int) -> Int
fn sec_backup_excluded_keys(store: &SecPolicyStore) -> List<String>
fn sec_enc_fail(code: Int) -> SecSecretResult
fn sec_enc_ok(value: String) -> SecSecretResult
fn sec_enc_zeroize(bytes: &mut List<Int>) -> Unit
fn sec_enc_split_colons(s: &String) -> List<String>
fn sec_enc_parse_uint(s: &String) -> Int
fn sec_enc_envelope_kdf(envelope: &String) -> String
fn sec_enc_seal(key: &List<Int>, header: &String, context: &String, plaintext: &String) -> SecSecretResult
fn sec_enc_open(key: &List<Int>, parts: &List<String>, context: &String) -> SecSecretResult
fn sec_enc_key_ok(key: &List<Int>) -> Bool
fn sec_encrypt_with_key(key: &List<Int>, context: &String, plaintext: &String) -> SecSecretResult
fn sec_decrypt_with_key(key: &List<Int>, context: &String, envelope: &String) -> SecSecretResult
fn sec_encrypt_with_passphrase(passphrase: &String, context: &String, plaintext: &String, iterations: Int) -> SecSecretResult
fn sec_decrypt_with_passphrase(passphrase: &String, context: &String, envelope: &String) -> SecSecretResult
fn sec_encrypt_secret_value(key_name: &String, value: &String, passphrase: &String, iterations: Int) -> SecSecretResult
fn sec_decrypt_secret_value(key_name: &String, envelope: &String, passphrase: &String) -> SecSecretResult
fn sec_vault_export_encrypted(vault: &mut SecVault, passphrase: &String, iterations: Int, now: Int) -> SecSecretResult
fn sec_vault_import_encrypted(vault: &mut SecVault, envelope: &String, passphrase: &String, now: Int) -> Int
fn sec_write_encrypted_secret_file(path: &String, key_name: &String, value: &String, passphrase: &String, iterations: Int) -> Int
fn sec_read_encrypted_secret_file(path: &String, key_name: &String, passphrase: &String) -> SecSecretResult
```
