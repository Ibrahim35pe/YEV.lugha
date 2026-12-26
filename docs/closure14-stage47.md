# Closure batch 14, track stages 4–7 remainders

Worktree `yev-closure14-stage47`, branch
`closure14-stage47`, from `bce66c0` (closure batch 13
merged). Additions only; existing entry points keep
their behaviour (`game_bodies_step_ccd` still caps at 8
events, the legacy single enhanced-auth triple and the
shared bridge credentials still work exactly as before,
the thin `Mqtt5TlsConn` API is untouched). Local commit
only, **no push**. Blocked tracks not attempted:
`yev.net` runtime UTS #46/DNSSEC, `yev.device` /
`yev.media` (so JPEG stays untouched). Phone/device
proof remains last for every stage.

Evidence: `scripts/check_closure14_stage47.py` **70/70**
against the debug `yevc`, with a raw-socket Python
MQTT 5 peer built from the OASIS wire format, OpenSSL
certificates, and brute-force evaluation of the contract
claims over a bounded integer box as independent
references, plus the outside trial
`examples/closure14_stage47.yev`. Regressions: `check_contracts7` 65/65, `check_mqtt5`
86 checks 0 failures, `check_closure13_stage47` 25/25,
`check_closure12_stage4` 72/72.

Counters unchanged: complete here **5**, complete except
device proof **29+**, spec chapters **0/31**, std units
**112**, no stage fully closed. This batch closes named
remainders inside stages 4–7; it does not close a stage.

## Stage 4 — MQTT broker: several enhanced-auth methods

`MqttBrokerConfig.auth_methods` (`std/mqtt_broker.yev`)
offers several enhanced-authentication methods at once,
beside the legacy `auth_method` / `auth_challenge` /
`auth_expected_data` triple, which counts as one more
offered method when set (`mqtt_broker_effective_auth_methods`;
duplicate names: first entry wins). An MQTT 5 client
selects a method in CONNECT and receives that method's
challenge; answering with another method's expected
data is refused (135), an unknown or missing method is
refused (140). The connection remembers its method:
re-authentication must keep it (a different method
disconnects with 140), as MQTT 5 §4.12 requires. Each
method still carries a static challenge/expected
response — plugging in a SCRAM verifier remains
application code. This closes "enhanced authentication
is a single configured method".

## Stages 4+6 — full MQTT 5 client over TLS

`Mqtt5Conn` gained a TLS transport (`std/mqtt5.yev`):
`mqtt5_connect_tls_full` / `mqtt5_connect_tls_config` /
`mqtt5_connect_tls_with_auth` return the ordinary full
client over mqtts:// — QoS flows, properties, topic
aliases, will, disconnect reasons, enhanced
authentication during CONNECT and re-authentication —
with mandatory certificate + hostname verification,
ALPN `mqtt` by default, and optional client
certificate (mTLS), version range and session from the
`TlsClientConfig`. `mqtt5_conn_is_tls` /
`mqtt5_conn_alpn` / `mqtt5_conn_buffered` expose the
transport; cloning a connection transfers it (use only
one of clone/original afterwards, as with the plain fd
before). This closes "enhanced AUTH through the TLS
wrapper" and is what the bridge below runs on.

## Stage 4 — MQTT bridge: per-side credentials and TLS

`MqttBridgeConfig` gained per-side credentials
(`has_local_credentials` / `local_username` /
`local_password`, likewise remote; empty with the flag
set means anonymous on that side) and per-side TLS
(`local_tls_ca_pem` / `remote_tls_ca_pem`, optional
server-name override, optional client cert+key for
mTLS). A non-empty CA bundle makes that side mqtts://
with mandatory verification; half-configured TLS
(server name or client certificate without a CA, cert
without key) is refused by `mqtt_bridge_validate`,
never silently plain. The shared username/password and
plain-TCP sides remain the default. Verified live: a
bridge whose shared credentials are wrong forwards both
ways between a plain local broker (local credentials)
and a TLS remote broker requiring a client certificate
(remote credentials), while wrong-side credentials and
a certificate-less TLS client are refused. This closes
"bridge credentials are the same on both sides and the
bridge client is plain TCP". Clustering remains a named
remainder; a bridge is not a cluster.

## Stage 4 — game CCD contact-event cap

`game_bodies_step_ccd_max(bodies, dt, gravity,
max_events)` (`std/game.yev`): the caller chooses the
TOI-loop contact-event cap; `max_events <= 0` removes
the artificial cap entirely (the loop still terminates
because every iteration strictly consumes remaining
time). `game_bodies_step_ccd_report` additionally
returns a `GameCcdResult` (`contacts`, `events`,
`capped`, `fallback_dt`), so a capped step's discrete
fallback is observable instead of silent. The original
`game_bodies_step_ccd` is unchanged (cap 8). Verified
with a body bouncing between two walls: capped at 8
with fallback reported, uncapped resolving 29 events in
one step and staying inside the walls. This closes "CCD
resolves at most 8 contact events per step".
Networking transport/NAT remains application work.

## Stage 7 — contracts prover: abs/min/max

`contract_prove_linear` (`std/contracts.yev`) now
accepts `abs(expr)`, `min(expr, expr)` and
`max(expr, expr)` terms in hypotheses and goal —
nestable, scalable by a constant on either side; the
bare names remain ordinary variables. Each term becomes
an auxiliary variable with a two-case definition the
proof branches over (like `!=` hypotheses), so verdicts
stay sound: `proven` still means the implication holds
for every integer assignment. At most 8 such terms
across hypotheses + goal, auxiliaries count toward the
12-variable cap, malformed forms (`abs(x, y)`, `min(x)`)
are `invalid`. This narrows, but does not close,
"compiler-integrated proving": the compiler still does
not prove `requires`/`ensures` by itself.

## Remainders after this batch, by name

- **Stage 4** — SQLite: FTS index DML, dbstat rows,
  subqueries/aggregates in CHECK/WHEN/trigger
  expressions, UTF-16, `-shm` wal-index, whole-image
  storage, complex-view OLD-row enumeration, INSERT OR /
  ON CONFLICT into views. MQTT: clustering; enhanced-auth
  methods carry static challenge/expected data (SCRAM
  verifier is application code); the bridge has no
  enhanced-auth client configuration. Game: networking
  transport/NAT is application work. Geo:
  timezone/geocoding data and services. Inheritance:
  self-host parity for pattern downcast/RTTI/formatter
  `init`, struct-pattern `let ... else`, compile-time
  reflection same-file limit, async/by-value/associated
  virtual methods, separately-compiled vtable ABI.
- **Stage 5** — HTTP/2 0-RTT early data (never sent by
  design in the TLS layer); self-host langtools parity
  tail, checker gradual-typing gaps, imported-body
  rechecking.
- **Stage 6** — SQLite `-shm` live maintenance (as
  stage 4); constant-time audit (not honestly closable
  here); Ed448 is TLS 1.3-only.
- **Stage 7** — registry public hosted instance and
  self-service accounts/2FA/OAuth/trusted publishing
  (external); JPEG SOF11/hierarchical/progressive-
  arithmetic (media track, not touched); plugin runtime
  isolation (the engine still does not execute plugin
  source — load-time audit only); contracts: compiler-
  integrated proving beyond the clause-level prover
  above (now with abs/min/max); coverage exclusions for
  generic/async/reference-returning methods.
