# `std/payments.yev`

YEV standard library: unified payment-gateway
client (written in YEV), over std/http.yev +
std/https.yev (through std/api_client.yev's CA-bundle
and proxy handling) + std/json.yev + std/hash.yev +
std/cat4_auth.yev.

The payments capability every large ecosystem ships
(Stripe/PayPal SDKs, Hyperswitch-style unified APIs)
and YEV lacked. This unit is a gateway-agnostic
client with the pieces that are the same everywhere:

var config = pay_config_new(
&"https://pay.example.com", &api_key,
&webhook_secret);
let charge = pay_create_charge(&config, 1299,
&"USD", &"Order 42", &idempotency_key, &[]);
// send the payer to charge.checkout_url, then
// confirm from the signed webhook, not the
// browser redirect:
let event = pay_webhook_verify(&config.webhook_secret,
&signature_header, &raw_body, now, 300);

Covered: charge creation with idempotency keys
(safe retries: the same key + same parameters must
return the same charge, the same key + different
parameters is an error -- a client-side ledger
enforces that locally too), capture, cancel,
refunds (full and partial), charge lookup, an
explicit charge state machine so webhook events can
be applied without illegal transitions, money in
minor units with ISO 4217 exponents (JPY has no
minor unit, KWD has three decimals), and webhook
signature signing/verification in the two shapes
gateways actually use: timestamped
"t=<unix>,v1=<hex HMAC-SHA256 of t.payload>" with a
replay tolerance window, and simple
"sha256=<hex HMAC-SHA256 of payload>".

Wire protocol (what the configured base_url must
implement -- a gateway adapter service, or a test
double): JSON over HTTP(S), Authorization: Bearer
<api_key>, Idempotency-Key header on writes.
POST {base}/charges            -> charge object
GET  {base}/charges/{id}       -> charge object
POST {base}/charges/{id}/capture
POST {base}/charges/{id}/cancel
POST {base}/charges/{id}/refunds -> refund object
Charge object: {"id","status","amount_minor"
(or "amount"),"currency","checkout_url"}; errors:
{"error":{"code","message"}} or {"error":"code"}.

Honest limits, stated plainly: NO real gateway
contract exists here. Taking real money needs a
merchant account with a licensed gateway, its API
keys, and usually its own adapter to this protocol;
the loopback tests prove this client, the
idempotency and state rules, and the webhook
cryptography -- not a live charge. Card numbers are
never accepted by this unit (no PAN parameters
anywhere): the payer enters payment details on the
gateway's hosted checkout (checkout_url), which
keeps the app out of PCI scope. Plain http:// is
refused except on loopback; real gateways are https
with mandatory TLS verification. Amounts are
integers in minor units -- floats never touch money.

## Status

**(3) not yet complete in the documents' full sense** — component `payments`; audit basis: unified gateway client with idempotency and signed webhooks, loopback-proven; real merchant contract remains. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/payments.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/payments.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/payments.yev (see docs/std/payments.md).
// Build and run: yevc run examples/std/payments.yev
// Expected stdout:
// amount=12.99 USD / 500 JPY / 1.234 KWD
// parsed_minor=1299
// webhook_ok=true state=succeeded
// transition=true
import "../../std/payments.yev";

fn main() -> Int {
    println("amount=" + pay_format_amount(
        1299,
        &"USD"
    ) + " USD / " + pay_format_amount(
        500,
        &"JPY"
    ) + " JPY / " + pay_format_amount(1234, &"KWD") + " KWD");
    let parsed = match pay_parse_amount(&"12.99", &"USD") {
        Some(value) => value,
        None => 0 - 1,
    };
    println("parsed_minor=" + to_string(parsed));
    // Verify a signed webhook over its raw body.
    let payload = r#"{"id":"evt_123","type":"charge.succeeded"}"#;
    let header = pay_webhook_sign(&"whsec_example", 1700000000, &payload);
    let event = pay_webhook_verify(&"whsec_example", &header, &payload, 1700000100, 300);
    println("webhook_ok=" + to_string(event.ok) + " state=" + pay_state_name(event.state));
    println("transition=" + to_string(pay_state_can_transition(
        PAY_STATE_REQUIRES_ACTION,
        PAY_STATE_SUCCEEDED
    )));
    return 0;
}
```

Output:

```output
amount=12.99 USD / 500 JPY / 1.234 KWD
parsed_minor=1299
webhook_ok=true state=succeeded
transition=true
```

## Types

- `struct PayConfig`
- `struct PayCharge`
- `struct PayRefund`
- `struct PayLedgerEntry`
- `struct PayIdempotencyLedger`
- `struct PayHttpResult`
- `struct PayUrl`
- `struct PayWebhookEvent`

## Constants

`PAY_STATE_UNKNOWN`, `PAY_STATE_CREATED`, `PAY_STATE_PENDING`, `PAY_STATE_REQUIRES_ACTION`, `PAY_STATE_SUCCEEDED`, `PAY_STATE_FAILED`, `PAY_STATE_CANCELED`, `PAY_STATE_REFUNDED`, `PAY_STATE_PARTIALLY_REFUNDED`, `PAY_IDEMPOTENCY_NEW`, `PAY_IDEMPOTENCY_REPLAY`, `PAY_IDEMPOTENCY_CONFLICT`

## Functions

48 top-level functions. Methods on the types above are documented by their declarations in `std/payments.yev` and by `yevc doc std/payments.yev`.

```text
fn pay_copy(s: &String) -> String
fn pay_has_control(s: &String) -> Bool
fn pay_find(s: &String, needle: &String, start: Int) -> Int
fn pay_currency_valid(currency: &String) -> Bool
fn pay_in_list(list: &String, code: &String) -> Bool
fn pay_currency_exponent(currency: &String) -> Int
fn pay_pow10(n: Int) -> Int
fn pay_format_amount(amount_minor: Int, currency: &String) -> String
fn pay_parse_amount(text: &String, currency: &String) -> Option<Int>
fn pay_state_name(state: Int) -> String
fn pay_state_from_string(name: &String) -> Int
fn pay_state_is_terminal(state: Int) -> Bool
fn pay_state_can_transition(from_state: Int, to_state: Int) -> Bool
fn pay_config_new(base_url: &String, api_key: &String, webhook_secret: &String) -> PayConfig
fn pay_charge_bad( status: Int, code: &String, message: &String, idempotency_key: &String ) -> PayCharge
fn pay_refund_bad( status: Int, code: &String, message: &String, charge_id: &String, idempotency_key: &String ) -> PayRefund
fn pay_json_string(doc: &Json, key: &String) -> String
fn pay_json_int(doc: &Json, key: &String) -> Int
fn pay_error_fields(doc: &Json, status: Int) -> (String, String)
fn pay_parse_charge_response(status: Int, body: &String, idempotency_key: &String) -> PayCharge
fn pay_parse_refund_response( status: Int, body: &String, charge_id: &String, idempotency_key: &String ) -> PayRefund
fn pay_idempotency_key_generate() -> Option<String>
fn pay_request_fingerprint( amount_minor: Int, currency: &String, description: &String, metadata: &List<(String, String)> ) -> String
fn pay_ledger_new() -> PayIdempotencyLedger
fn pay_ledger_check(ledger: &PayIdempotencyLedger, key: &String, fingerprint: &String) -> Int
fn pay_ledger_charge_id(ledger: &PayIdempotencyLedger, key: &String) -> String
fn pay_ledger_record( ledger: & mut PayIdempotencyLedger, key: &String, fingerprint: &String, charge_id: &String ) -> Unit
fn pay_lower(s: &String) -> String
fn pay_is_loopback_host(host: &String) -> Bool
fn pay_parse_uint(s: &String) -> Int
fn pay_parse_url(url: &String) -> PayUrl
fn pay_http_send( config: &PayConfig, method: &String, url: &String, idempotency_key: &String, body: &String ) -> PayHttpResult
fn pay_base_trim(base_url: &String) -> String
fn pay_charge_url(config: &PayConfig, charge_id: &String, suffix: &String) -> String
fn pay_create_charge( config: &PayConfig, amount_minor: Int, currency: &String, description: &String, idempotency_key: &String, metadata: &List<(String, String)> ) -> PayCharge
fn pay_get_charge(config: &PayConfig, charge_id: &String) -> PayCharge
fn pay_capture_charge( config: &PayConfig, charge_id: &String, idempotency_key: &String ) -> PayCharge
fn pay_cancel_charge( config: &PayConfig, charge_id: &String, idempotency_key: &String ) -> PayCharge
fn pay_refund_charge( config: &PayConfig, charge_id: &String, amount_minor: Int, idempotency_key: &String ) -> PayRefund
fn pay_webhook_signature(secret: &String, timestamp: Int, payload: &String) -> String
fn pay_webhook_sign(secret: &String, timestamp: Int, payload: &String) -> String
fn pay_webhook_sign_simple(secret: &String, payload: &String) -> String
fn pay_webhook_bad(reason: &String) -> PayWebhookEvent
fn pay_parse_event_payload(payload: &String, timestamp: Int) -> PayWebhookEvent
fn pay_trim(s: &String) -> String
fn pay_webhook_verify( secret: &String, signature_header: &String, payload: &String, now_seconds: Int, tolerance_seconds: Int ) -> PayWebhookEvent
fn pay_webhook_verify_simple( secret: &String, signature_header: &String, payload: &String ) -> PayWebhookEvent
fn pay_apply_event(current_state: Int, event: &PayWebhookEvent) -> Int
```
