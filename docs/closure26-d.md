# Closure batch 26 track D — stage 13 to zero

Base `3bd8f89` (closure batch 25 merged), branch
`closure26-d`, worktree `~/workspace/yev-wt26d`.
Additions only, no new std units (118), no push. Blocked
tracks untouched (`yev.net` runtime UTS #46/DNSSEC,
`yev.device`/`yev.media`). Phone/device proof last.
Backup: `~/workspace/backups-2026-12-27-yev-batch26d/`
(git bundle of the base).

## Remaining before → after

Before (audit `docs/closure24-stage-audit.md`, stage 13;
`docs/closure25-audit.md` covers stages 6/5/10 and does
not recount 13): **4 closable here** — the same QUIC/DNS
four as stage 12 (`docs/closure20-d.md`):

1. QUIC live connection loop adopting loss/CC decisions
2. ECN marking on a live socket
3. DNS Ed448 signing
4. Kerberos stack for TKEY

After: **0 closable here**; all four are closed below.
Stage 13's excluded items (video/sensors adapters +
device proof) remain, so the stage itself is not
closed. Because the four were shared with stage 12,
stage 12's named closable count also goes 4 → 0 (its
excluded maps/contacts adapters + device remain).
Counters unchanged: **118 std units, 5 complete in full
here, 30 complete except device proof, chapters 0/31,
no stage closed.**

## 1. QUIC live loop adopts loss/CC — closed

`std/quic.yev` (the live loop itself, not a side
decision layer):

- **Recovery period** (RFC 9002 §7.3.2):
  `QuicCongestion.recovery_start_ms`;
  `quic_congestion_event` applies at most one
  congestion response per recovery period — a loss or
  CE event for a packet sent at/before the recovery
  start no longer halves the window again (the old loop
  halved on every `quic_detect_loss` batch).
- **Persistent congestion** (RFC 9002 §7.6), previously
  "approximated" with the flag always false:
  `quic_is_persistent_congestion` requires the lost
  ack-eliciting span to strictly exceed 3 × PTO **and**
  every ack-eliciting packet sent inside the span to be
  lost — none acknowledged (`acked_sent_ms`, recorded in
  `quic_process_ack`, pruned to the last 2048) and none
  still in flight in any packet-number space.
  `quic_detect_loss` collects the exact lost span and
  collapses cwnd to the minimum only then.
- **Loss timer** (RFC 9002 §6.1.2): `quic_loss_deadline`
  arms the pump's wait slice at the earliest
  time-threshold expiry, alongside the PTO deadline, so
  time-threshold loss is declared on time even with no
  incoming datagram.
- **CE response**: an ACK_ECN whose CE count increased
  is a congestion event for the largest newly acked
  packet, once per recovery period. ECN counts that
  decrease (RFC 9000 §13.4.2.2) disable marking.

## 2. ECN marking on a live socket — closed

The runtime surface `std/quic_ecn13.yev` named as the
remainder now exists, added across checker/YIR/LSP
tables, the selfhost checker/compiler tables and its
embedded runtime, and all three Stage 0 runtimes
(x86-64 libc, x86-64 syscall, AArch64):

- `udp_set_ecn(fd, tos)` — `IP_TOS` (IPv4) /
  `IPV6_TCLASS` (IPv6, plus `IP_TOS` best-effort for
  IPv4-mapped peers); `udp_get_ecn(fd)`.
- `udp_set_recv_ecn(fd, enable)` — `IP_RECVTOS` /
  `IPV6_RECVTCLASS`.
- `udp_recv_from_ecn(fd)` — `recvmsg` with a control
  buffer, records the sender like `udp_recv_from` and
  the received codepoint; `udp_last_recv_ecn()` reads
  it (-1 when the kernel supplied none).

Wired into the live QUIC loop: connections enable ECN
on connect/accept (`quic_ecn_enable`), outgoing
datagrams are marked ECT(0) (`quic_send_raw` re-marks
if the socket mark drifted), the pump and the
multi-server pump receive via `udp_recv_from_ecn`,
received codepoints are counted per packet-number space
in `quic_process_packet` (duplicate packets not
double-counted), and `quic_ack_frame` emits ACK_ECN
with the cumulative ECT(0)/ECT(1)/CE counts — the
header's old "ECN counts always zero" limit is gone.
`std/quic_ecn13.yev` gains the live helpers
(`quic26_ecn_mark_socket` — CE origination still
refused — `quic26_ecn_recv`, socket mark/DSCP readers).

## 3. DNS Ed448 signing — closed

Algorithm 16 (RFC 8080) in `std/dns_signing14.yev`.
The Ed448 primitive and the validator already existed;
the signing side was the remainder:

- `dns26_ed448_key_from_seed` builds a `Dns14Key` with
  algorithm 16 from a 57-byte seed (57-byte public key,
  114-byte signatures), so DS/CDS/CDNSKEY, revocation,
  rollover timers and whole-zone signing work unchanged.
- `dns14_rrsig_sign` dispatches on the key algorithm
  (placeholder and signature length 114 for Ed448,
  unknown algorithms refused); DNSKEY rdata and
  revocation are algorithm-aware
  (`dns26_dnskey_rdata_alg`), so a revoked Ed448 key
  keeps algorithm byte 16.
- `dns26_rrsig_verify` verifies alg 15/16 RRSIGs
  through the validator's signed-data reconstruction.

## 4. Kerberos stack for TKEY — closed

Appended to `std/dns_closure11.yev` (where TKEY mode 3
already lived), additions only:

- **Crypto profiles** (RFC 3962): aes128-cts-hmac-sha1-96
  (17) and aes256-cts-hmac-sha1-96 (18) — n-fold, DK
  derivation (Ke/Ki/Kc by usage), CBC-CS3 ciphertext
  stealing, HMAC-SHA1-96, confounder, string-to-key
  (PBKDF2-HMAC-SHA1 + DK "kerberos"). DES/RC4 etypes are
  refused by name (RFC 8429 deprecates them; a new stack
  must not originate them).
- **DER** for the RFC 4120 types: PrincipalName,
  Ticket, EncryptedData, PA-DATA, KDC-REQ/REP,
  AP-REQ/REP, Authenticator, KRB-ERROR,
  GeneralizedTime both directions.
- **Client flow**: AS-REQ with PA-ENC-TIMESTAMP,
  ETYPE-INFO2 salt/iterations from a KRB-ERROR,
  AS-REP decryption (usage 3), TGS-REQ with PA-TGS-REQ
  AP-REQ (usage 7), TGS-REP decryption (usage 8),
  nonce checking.
- **Service flow**: ticket decryption (usage 2),
  authenticator verification (usage 11; principal match,
  clock skew, caller-held replay list), AP-REP for
  mutual authentication (usage 12).
- **GSS-API Kerberos mechanism** (RFC 4121): initial
  context token (OID 1.2.840.113554.1.2.2 + AP-REQ with
  the 0x8003 authenticator checksum), MIC tokens
  (04 04, checksum over {message | header}, usages
  23/25), Wrap tokens (05 04 sealed and unsealed,
  usages 22/24, received RRC rotation undone).
- **GSS-TSIG** (RFC 3645): TKEY mode-3 query/response
  helpers over the existing TKEY build/parse, and TSIG
  sign/verify with algorithm `gss-tsig` whose MAC is
  the GSS MIC token over the RFC 8945 MAC input.
- KDC TCP 4-octet framing. Transport, entropy
  (confounders/nonces) and clock are the caller's.

## Evidence

`scripts/check_closure26_d.py` — **67/67**, independent Python
oracles: RFC 3962 string-to-key vectors, AES via
openssl with RFC 3961 n-fold/DK and CBC-CS3
reimplemented in the script (YEV ciphertext decrypted
by the oracle and vice versa: PA-ENC-TIMESTAMP, ticket,
authenticator, GSS wrap), a Python-minted AS-REP and
KRB-ERROR parsed by YEV, DER structure checks, a
pure-Python Ed448 verifier over the exact RRSIG signed
data, RFC 9002 arithmetic for the QUIC cases, and live
loopback ECN (ECT(1) + DSCP 46 marked on the sender
socket, codepoint 1 received via control message).
Outside trial: `examples/closure26_d.yev` (Ed448 RRSIG
verify, AP verify, GSS-TSIG verify, live ECN
ECT(1)/DSCP 46 received as codepoint 1). Regressions:
`check_closure20_d.py` 92/92,
`check_closure14_stage1213.py` 59/59, selfhost
checker/compiler `yevc check` clean, AArch64 ECN asm
assembles with clang `--target=aarch64-linux-gnu`.
`check_deepen13_quic.py` units pass (48) but its live
echo handshake times out identically on the unmodified
base tree in this sandbox — pre-existing, not a
regression from this track.
