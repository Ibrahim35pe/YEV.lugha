#!/usr/bin/env python3
"""Loopback test doubles for std/oauth.yev, std/cloud_sync.yev
and std/payments.yev.

These are INDEPENDENT Python implementations of the three
wire protocols, so the YEV clients are checked against a
second implementation, not against themselves:

- OAuth provider: discovery, authorize (remembers the PKCE
  challenge, redirects with code+state), token endpoint
  (verifies code_verifier against the stored S256 challenge
  with hashlib, verifies HTTP Basic client auth), refresh,
  client_credentials, userinfo, revocation.
- Cloud sync server: record store with vector-clock compare
  reimplemented here; Bearer-token check; push refuses
  concurrent records and returns the server's current ones.
- Payment gateway: charge store with server-side idempotency
  (same key + same body replays, same key + different body
  is a 409), capture/cancel/refunds with state tracking,
  and webhook fixtures signed with Python hmac.

Run directly to serve on the default ports, or import
start_all() from scripts/check_oauth_sync_payments.py.
"""
import base64
import hashlib
import hmac
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

OAUTH_PORT = 18771
SYNC_PORT = 18772
PAY_PORT = 18773


def _send(handler, status, body, content_type="application/json", extra=None):
    data = body.encode() if isinstance(body, str) else body
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(data)))
    for name, value in (extra or {}).items():
        handler.send_header(name, value)
    handler.end_headers()
    handler.wfile.write(data)


def _read_body(handler):
    length = int(handler.headers.get("Content-Length") or 0)
    return handler.rfile.read(length) if length else b""


# ---------------------------------------------------------------- OAuth

class OAuthProvider(BaseHTTPRequestHandler):
    # challenge remembered from /authorize, keyed by code
    challenges = {}
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    @property
    def base(self):
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def do_GET(self):
        parsed = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        if parsed.path == "/.well-known/openid-configuration":
            _send(self, 200, json.dumps({
                "issuer": self.base,
                "authorization_endpoint": self.base + "/authorize",
                "token_endpoint": self.base + "/token",
                "userinfo_endpoint": self.base + "/userinfo",
                "revocation_endpoint": self.base + "/revoke",
                "jwks_uri": self.base + "/jwks",
            }))
        elif parsed.path == "/authorize":
            if query.get("response_type") != "code" or not query.get("state"):
                _send(self, 400, json.dumps({"error": "invalid_request"}))
                return
            if query.get("code_challenge_method") != "S256":
                _send(self, 400, json.dumps({"error": "invalid_request",
                                             "error_description": "S256 required"}))
                return
            OAuthProvider.challenges["code-abc"] = query.get("code_challenge", "")
            redirect = query["redirect_uri"]
            location = f"{redirect}?code=code-abc&state={query['state']}"
            _send(self, 302, "", extra={"Location": location})
        elif parsed.path == "/callback":
            _send(self, 200, json.dumps({"code": query.get("code", ""),
                                         "state": query.get("state", "")}))
        elif parsed.path == "/userinfo":
            if self.headers.get("Authorization") == "Bearer access-token-1":
                _send(self, 200, json.dumps({"sub": "user-42", "name": "Test User"}))
            else:
                _send(self, 401, json.dumps({"error": "invalid_token"}))
        else:
            _send(self, 404, json.dumps({"error": "not_found"}))

    def _basic_credentials(self):
        header = self.headers.get("Authorization", "")
        if not header.startswith("Basic "):
            return None
        try:
            decoded = base64.b64decode(header[6:]).decode()
        except Exception:
            return None
        client_id, _, secret = decoded.partition(":")
        return client_id, secret

    def do_POST(self):
        parsed = urlparse(self.path)
        form = {k: v[0] for k, v in parse_qs(_read_body(self).decode()).items()}
        if parsed.path == "/revoke":
            _send(self, 200, "")
            return
        if parsed.path != "/token":
            _send(self, 404, json.dumps({"error": "not_found"}))
            return
        grant = form.get("grant_type")
        if grant == "authorization_code":
            if self._basic_credentials() != ("test-client", "test-secret"):
                _send(self, 401, json.dumps({"error": "invalid_client"}))
                return
            verifier = form.get("code_verifier", "")
            digest = hashlib.sha256(verifier.encode()).digest()
            challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
            if form.get("code") != "code-abc" or \
                    challenge != OAuthProvider.challenges.get("code-abc"):
                _send(self, 400, json.dumps({
                    "error": "invalid_grant",
                    "error_description": "code or PKCE verifier mismatch"}))
                return
            if not form.get("redirect_uri", "").endswith("/callback"):
                _send(self, 400, json.dumps({"error": "invalid_grant",
                                             "error_description": "redirect_uri mismatch"}))
                return
            _send(self, 200, json.dumps({
                "access_token": "access-token-1",
                "refresh_token": "refresh-token-1",
                "token_type": "Bearer",
                "expires_in": 3600,
                "scope": "openid profile",
            }))
        elif grant == "refresh_token":
            if form.get("refresh_token") != "refresh-token-1":
                _send(self, 400, json.dumps({"error": "invalid_grant"}))
                return
            _send(self, 200, json.dumps({
                "access_token": "access-token-2", "token_type": "Bearer",
                "expires_in": 3600}))
        elif grant == "client_credentials":
            if self._basic_credentials() != ("test-client", "test-secret"):
                _send(self, 401, json.dumps({"error": "invalid_client"}))
                return
            _send(self, 200, json.dumps({
                "access_token": "machine-token-1", "token_type": "Bearer",
                "expires_in": 600}))
        else:
            _send(self, 400, json.dumps({"error": "unsupported_grant_type"}))


# ---------------------------------------------------------------- sync

def _clock_parse(text):
    clock = {}
    if text:
        for part in text.split(","):
            node, _, count = part.partition(":")
            clock[node] = int(count)
    return clock


def _clock_compare(a, b):
    """1 if a dominates b, -1 if dominated, 0 equal, None concurrent."""
    a_greater = any(a.get(n, 0) > b.get(n, 0) for n in a)
    b_greater = any(b.get(n, 0) > a.get(n, 0) for n in b)
    if a_greater and b_greater:
        return None
    if a_greater:
        return 1
    if b_greater:
        return -1
    return 0


class SyncServer(BaseHTTPRequestHandler):
    records = {}   # key -> record dict
    clock = {}
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _authorized(self):
        return self.headers.get("Authorization") == "Bearer sync-token"

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            _send(self, 200, json.dumps({"ok": True}))
            return
        if not self._authorized():
            _send(self, 401, json.dumps({"error": "unauthorized"}))
            return
        if parsed.path == "/pull":
            query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
            since = _clock_parse(query.get("since", ""))
            out = []
            for record in SyncServer.records.values():
                order = _clock_compare(_clock_parse(record["clock"]), since)
                if order == 1 or order is None:
                    out.append(record)
            clock = ",".join(f"{n}:{SyncServer.clock[n]}"
                             for n in sorted(SyncServer.clock))
            _send(self, 200, json.dumps({"records": out, "clock": clock}))
        else:
            _send(self, 404, json.dumps({"error": "not_found"}))

    def do_POST(self):
        parsed = urlparse(self.path)
        if not self._authorized():
            _send(self, 401, json.dumps({"error": "unauthorized"}))
            return
        if parsed.path != "/push":
            _send(self, 404, json.dumps({"error": "not_found"}))
            return
        try:
            payload = json.loads(_read_body(self).decode())
        except Exception:
            _send(self, 400, json.dumps({"error": "invalid_json"}))
            return
        accepted, conflicts, current = [], [], []
        for record in payload.get("records", []):
            incoming_clock = _clock_parse(record["clock"])
            for node, count in incoming_clock.items():
                SyncServer.clock[node] = max(SyncServer.clock.get(node, 0), count)
            existing = SyncServer.records.get(record["key"])
            if existing is None:
                SyncServer.records[record["key"]] = record
                accepted.append(record["key"])
                continue
            order = _clock_compare(incoming_clock, _clock_parse(existing["clock"]))
            same = (record["value"] == existing["value"]
                    and record["deleted"] == existing["deleted"])
            if order == 1 or (order == 0 and same):
                SyncServer.records[record["key"]] = record
                accepted.append(record["key"])
            elif order == -1:
                current.append(existing)
            else:
                conflicts.append(record["key"])
                current.append(existing)
        clock = ",".join(f"{n}:{SyncServer.clock[n]}"
                         for n in sorted(SyncServer.clock))
        _send(self, 200, json.dumps({
            "accepted": accepted, "conflicts": conflicts,
            "current": current, "clock": clock}))


# ---------------------------------------------------------------- payments

class PaymentGateway(BaseHTTPRequestHandler):
    charges = {}          # id -> charge dict
    by_idempotency = {}   # key -> (fingerprint, charge id)
    refunds_by_key = {}
    counter = 0
    charges_created = 0
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    @property
    def base(self):
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def _authorized(self):
        return self.headers.get("Authorization") == "Bearer test-api-key"

    def _charge_view(self, charge):
        return {
            "id": charge["id"],
            "status": charge["status"],
            "amount_minor": charge["amount_minor"],
            "currency": charge["currency"],
            "checkout_url": f"{self.base}/checkout/{charge['id']}",
        }

    def do_GET(self):
        parsed = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        if parsed.path == "/test/stats":
            _send(self, 200, json.dumps(
                {"charges_created": PaymentGateway.charges_created}))
            return
        if parsed.path == "/test/webhook":
            charge = PaymentGateway.charges.get(query.get("charge", ""), {})
            body = json.dumps({
                "id": "evt_gateway_1",
                "type": "charge.succeeded",
                "charge_id": charge.get("id", ""),
                "status": "succeeded",
                "amount_minor": charge.get("amount_minor", 0),
                "currency": charge.get("currency", ""),
            }, separators=(",", ":"))
            timestamp = int(time.time())
            signature = hmac.new(
                b"whsec_testsecret",
                f"{timestamp}.{body}".encode(),
                hashlib.sha256).hexdigest()
            _send(self, 200, json.dumps({
                "header": f"t={timestamp},v1={signature}",
                "body": body,
                "timestamp": timestamp,
            }))
            return
        if not self._authorized():
            _send(self, 401, json.dumps({"error": {"code": "unauthorized",
                                                   "message": "bad api key"}}))
            return
        parts = parsed.path.strip("/").split("/")
        if len(parts) == 2 and parts[0] == "charges":
            charge = PaymentGateway.charges.get(parts[1])
            if charge is None:
                _send(self, 404, json.dumps(
                    {"error": "charge_not_found", "message": "no such charge"}))
                return
            _send(self, 200, json.dumps(self._charge_view(charge)))
            return
        _send(self, 404, json.dumps({"error": "not_found"}))

    def do_POST(self):
        parsed = urlparse(self.path)
        raw = _read_body(self)
        if not self._authorized():
            _send(self, 401, json.dumps({"error": {"code": "unauthorized",
                                                   "message": "bad api key"}}))
            return
        try:
            payload = json.loads(raw.decode() or "{}")
        except Exception:
            _send(self, 400, json.dumps({"error": {"code": "invalid_json",
                                                   "message": "body is not JSON"}}))
            return
        key = self.headers.get("Idempotency-Key", "")
        parts = parsed.path.strip("/").split("/")
        if parts == ["charges"]:
            fingerprint = hashlib.sha256(raw).hexdigest()
            if key in PaymentGateway.by_idempotency:
                old_fingerprint, charge_id = PaymentGateway.by_idempotency[key]
                if old_fingerprint != fingerprint:
                    _send(self, 409, json.dumps({"error": {
                        "code": "idempotency_conflict",
                        "message": "key reused with different parameters"}}))
                    return
                _send(self, 200, json.dumps(
                    self._charge_view(PaymentGateway.charges[charge_id])))
                return
            PaymentGateway.counter += 1
            PaymentGateway.charges_created += 1
            charge_id = f"ch_{PaymentGateway.counter}"
            charge = {
                "id": charge_id,
                "status": "requires_action",
                "amount_minor": payload.get("amount_minor", 0),
                "currency": payload.get("currency", ""),
                "refunded_minor": 0,
            }
            PaymentGateway.charges[charge_id] = charge
            if key:
                PaymentGateway.by_idempotency[key] = (fingerprint, charge_id)
            _send(self, 201, json.dumps(self._charge_view(charge)))
            return
        if len(parts) == 3 and parts[0] == "charges":
            charge = PaymentGateway.charges.get(parts[1])
            if charge is None:
                _send(self, 404, json.dumps(
                    {"error": "charge_not_found", "message": "no such charge"}))
                return
            action = parts[2]
            if action == "capture":
                if charge["status"] in ("requires_action", "pending", "created"):
                    charge["status"] = "succeeded"
                _send(self, 200, json.dumps(self._charge_view(charge)))
                return
            if action == "cancel":
                if charge["status"] == "succeeded":
                    _send(self, 409, json.dumps({"error": {
                        "code": "charge_not_cancelable",
                        "message": "already captured"}}))
                    return
                charge["status"] = "canceled"
                _send(self, 200, json.dumps(self._charge_view(charge)))
                return
            if action == "refunds":
                if key in PaymentGateway.refunds_by_key:
                    _send(self, 200, json.dumps(PaymentGateway.refunds_by_key[key]))
                    return
                remaining = charge["amount_minor"] - charge["refunded_minor"]
                amount = payload.get("amount_minor", remaining)
                if amount <= 0 or amount > remaining:
                    _send(self, 400, json.dumps({"error": {
                        "code": "refund_amount_invalid",
                        "message": "exceeds remaining amount"}}))
                    return
                charge["refunded_minor"] += amount
                charge["status"] = ("refunded" if charge["refunded_minor"]
                                    >= charge["amount_minor"]
                                    else "partially_refunded")
                PaymentGateway.counter += 1
                refund = {
                    "id": f"re_{PaymentGateway.counter}",
                    "charge_id": charge["id"],
                    "status": "succeeded",
                    "amount_minor": amount,
                    "currency": charge["currency"],
                }
                if key:
                    PaymentGateway.refunds_by_key[key] = refund
                _send(self, 201, json.dumps(refund))
                return
        _send(self, 404, json.dumps({"error": "not_found"}))


def start_all(oauth_port=OAUTH_PORT, sync_port=SYNC_PORT, pay_port=PAY_PORT):
    servers = []
    for handler, port in ((OAuthProvider, oauth_port),
                          (SyncServer, sync_port),
                          (PaymentGateway, pay_port)):
        server = ThreadingHTTPServer(("127.0.0.1", port), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        servers.append(server)
    return servers


if __name__ == "__main__":
    start_all()
    print(f"oauth=:{OAUTH_PORT} sync=:{SYNC_PORT} payments=:{PAY_PORT}")
    threading.Event().wait()
