# `std/biometric.yev`

YEV biometric engine (written in YEV): the platform-
independent policy/state layer for fingerprint / face / iris
authentication prompts.

Honest scope, and a hard rule: this engine NEVER sees, stores
or compares biometric data. There is no fingerprint template,
no face embedding, no sample of any kind in this file -- raw
biometrics belong to the OS secure enclave and must never
reach app code. The platform adapter feeds in only what the
OS itself reports: whether hardware exists, how many
biometrics are enrolled (a count, nothing more), an enrollment
version counter, and the verdict of each prompt (matched /
not matched / cancelled / locked out). Everything here is
policy over those verdicts: attempt limits, escalating
lockout, strength requirements per operation, and single-use
expiring authorization tokens bound to one operation.

Rules enforced here:
* a sensitive operation can require STRONG biometrics; a
weak-only device is refused up front, not after a prompt.
* failed attempts are counted; at the limit the engine
locks out for an escalating duration (30s, doubling,
capped), measured against caller-supplied monotonic time.
* an authorization token is single-use, expires, and is
bound to the operation it was issued for; using it for a
different operation, twice, or late is refused.
* if the enrollment set changes (a finger/face added or
removed), every outstanding token is invalidated -- the
classic "new finger added by whoever held the unlocked
phone" hole is closed by construction.

Adapter status (closure36-c): DECISION/POLICY LAYER ONLY
in std. A real BiometricPrompt flow exists in
android/java/com/yev/tasks/YevHardwareSessions.java
(startBiometric, compile-verified, verdict only) but
nothing instantiates or calls it, the Tasks manifest
declares no USE_BIOMETRIC permission, and there is no
generic YEV-facing biometric channel yet; the C bridge
only probes fingerprint/face hardware facts. iOS
LocalAuthentication has no adapter.

## Adapter status

Adapter status (closure36-c): DECISION/POLICY LAYER ONLY
in std. A real BiometricPrompt flow exists in
android/java/com/yev/tasks/YevHardwareSessions.java
(startBiometric, compile-verified, verdict only) but
nothing instantiates or calls it, the Tasks manifest
declares no USE_BIOMETRIC permission, and there is no
generic YEV-facing biometric channel yet; the C bridge
only probes fingerprint/face hardware facts. iOS
LocalAuthentication has no adapter.

## Status

**(3) not yet complete in the documents' full sense** — component `biometric`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/biometric.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/biometric.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/biometric.yev (see docs/std/biometric.md).
// Build and run: yevc run examples/std/biometric.yev
// Expected stdout:
// lockout_1=30
// lockout_2=60
// remaining=0
// blank=true
import "../../std/biometric.yev";

fn main() -> Int {
    var engine = bio_engine_new();
    println("lockout_1=" + to_string(bio_lockout_duration(1)));
    println("lockout_2=" + to_string(bio_lockout_duration(2)));
    println("remaining=" + to_string(bio_lockout_remaining(&engine, 0)));
    println("blank=" + to_string(bio_is_blank(&"")));
    return 0;
}
```

Output:

```output
lockout_1=30
lockout_2=60
remaining=0
blank=true
```

## Types

- `struct BioToken`
- `struct BioEngine`
- `struct BioPolicy`
- `struct BioPolicyStore`

## Constants

`BIO_KIND_NONE`, `BIO_KIND_FINGERPRINT`, `BIO_KIND_FACE`, `BIO_KIND_IRIS`, `BIO_STRENGTH_NONE`, `BIO_STRENGTH_WEAK`, `BIO_STRENGTH_STRONG`, `BIO_AVAILABLE`, `BIO_ERR_NO_HARDWARE`, `BIO_ERR_HW_UNAVAILABLE`, `BIO_ERR_NONE_ENROLLED`, `BIO_ERR_TOO_WEAK`, `BIO_ERR_LOCKED_OUT`, `BIO_ERR_BAD_STATE`, `BIO_ERR_BAD_INPUT`, `BIO_OUTCOME_SUCCESS`, `BIO_OUTCOME_NOT_RECOGNIZED`, `BIO_OUTCOME_USER_CANCEL`, `BIO_OUTCOME_SYSTEM_CANCEL`, `BIO_OUTCOME_TIMEOUT`, `BIO_OUTCOME_LOCKOUT`, `BIO_OUTCOME_FALLBACK_CHOSEN`, `BIO_MAX_ATTEMPTS`, `BIO_LOCKOUT_BASE_SECONDS`, `BIO_LOCKOUT_MAX_SECONDS`, `BIO_TOKEN_TTL_SECONDS`, `BIO_PROMPT_TIMEOUT_SECONDS`, `BIO_AUTH_WEAK`, `BIO_AUTH_STRONG`, `BIO_AUTH_DEVICE_CREDENTIAL`, `BIO_ACTION_PROMPT`, `BIO_ACTION_ENROLL`, `BIO_ACTION_WAIT`, `BIO_ACTION_FALLBACK`, `BIO_ACTION_RETRY_LATER`, `BIO_ACTION_UNAVAILABLE`, `BIO_PROMPT_CONFIG_OK`, `BIO_PROMPT_CONFIG_NO_TITLE`, `BIO_PROMPT_CONFIG_NEGATIVE_REQUIRED`, `BIO_PROMPT_CONFIG_NEGATIVE_FORBIDDEN`, `BIO_PROMPT_CONFIG_BLANK_OPTIONAL`

## Functions

45 top-level functions. Methods on the types above are documented by their declarations in `std/biometric.yev` and by `yevc doc std/biometric.yev`.

```text
fn bio_copy(s: &String) -> String
fn bio_is_blank(s: &String) -> Bool
fn bio_engine_new() -> BioEngine
fn bio_report_device(engine: &mut BioEngine, kind: Int, strength: Int, hardware_present: Bool, hardware_available: Bool, enrolled_count: Int, enrollment_version: Int) -> Int
fn bio_revoke_all_tokens(engine: &mut BioEngine) -> Int
fn bio_availability(engine: &BioEngine, required_strength: Int, now: Int) -> Int
fn bio_lockout_remaining(engine: &BioEngine, now: Int) -> Int
fn bio_lockout_duration(lockout_number: Int) -> Int
fn bio_begin_prompt(engine: &mut BioEngine, operation: &String, required_strength: Int, now: Int) -> Int
fn bio_cancel_prompt(engine: &mut BioEngine) -> Bool
fn bio_prompt_result(engine: &mut BioEngine, outcome: Int, now: Int) -> Int
fn bio_start_lockout(engine: &mut BioEngine, now: Int) -> Unit
fn bio_credential_unlock(engine: &mut BioEngine) -> Unit
fn bio_attempts_remaining(engine: &BioEngine) -> Int
fn bio_token_index(engine: &BioEngine, token_id: Int) -> Int
fn bio_consume_token(engine: &mut BioEngine, token_id: Int, operation: &String, now: Int) -> Bool
fn bio_token_valid(engine: &BioEngine, token_id: Int, operation: &String, now: Int) -> Bool
fn bio_prune_tokens(engine: &mut BioEngine, now: Int) -> Int
fn bio_fallback_recommended(engine: &BioEngine, required_strength: Int, now: Int) -> Bool
fn bio_kind_name(kind: Int) -> String
fn bio_error_name(code: Int) -> String
fn bio_backoff_ms(failures: Int) -> Int
fn bio_token_remaining(engine: &BioEngine, token_id: Int, now: Int) -> Int
fn bio_token_remaining_ms(engine: &BioEngine, token_id: Int, now: Int) -> Int
fn bio_live_token_count(engine: &BioEngine, now: Int) -> Int
fn bio_authenticator_set_valid(mask: Int) -> Bool
fn bio_operation_name_valid(name: &String) -> Bool
fn bio_policy_store_new() -> BioPolicyStore
fn bio_policy_set(store: &mut BioPolicyStore, operation: &String, required_strength: Int, token_ttl_seconds: Int, allow_credential_fallback: Bool) -> Bool
fn bio_policy_get(store: &BioPolicyStore, operation: &String) -> Option<BioPolicy>
fn bio_policy_remove(store: &mut BioPolicyStore, operation: &String) -> Bool
fn bio_policy_decision(engine: &BioEngine, store: &BioPolicyStore, operation: &String, now: Int) -> Int
fn bio_policies_encode(store: &BioPolicyStore) -> String
fn bio_parse_uint(text: &String) -> Int
fn bio_policies_decode(text: &String) -> Option<BioPolicyStore>
fn bio_next_action(engine: &BioEngine, required_strength: Int, allow_credential_fallback: Bool, now: Int) -> Int
fn bio_action_name(action: Int) -> String
fn bio_policy_authenticator_mask(store: &BioPolicyStore, operation: &String) -> Int
fn bio_confirmation_recommended(kind: Int) -> Bool
fn bio_cooldown_remaining_ms(engine: &BioEngine, now: Int) -> Int
fn bio_prompt_deadline(engine: &BioEngine) -> Int
fn bio_prompt_expired(engine: &BioEngine, now: Int) -> Bool
fn bio_prompt_config_error(title: &String, subtitle: &String, description: &String, negative_text: &String, allow_credential_fallback: Bool) -> Int
fn bio_prompt_config_valid(title: &String, subtitle: &String, description: &String, negative_text: &String, allow_credential_fallback: Bool) -> Bool
fn bio_prompt_config_error_name(code: Int) -> String
```
