#!/usr/bin/env python3
"""Wave-6 engines completion check (state/navigation/
observability).

1. Builds and runs tests/wave6_engines/engines6_test.yev
   (per-unit check counts, REF values).
2. Verifies REF values against independent references:
   a Python signals model for the LCG sequence, urllib urljoin
   (RFC 3986), Python re for route constraints, Node
   encodeURIComponent, Prometheus histogram_quantile and
   summary quantiles (numpy), datetime ISO-8601, statistics
   for window/EWMA/rate, and json parsing of the log/OTLP/
   health exports.
3. Builds and runs the outside-developer example
   examples/state_navigation_observability.yev.
4. All-std coexistence probe (every std module in one program).
"""
import datetime
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parent.parent


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = ROOT / "target" / "debug" / "yevc"
REF_COUNT = [0]


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-3000:])
        print(r.stderr[-3000:])
        sys.exit(1)
    return r.stdout


def exact(name, got, want):
    REF_COUNT[0] += 1
    if got != want:
        print(f"REF MISMATCH {name}: yev={got!r} "
              f"reference={want!r}")
        sys.exit(1)
    print(f"ref {name}: OK ({got!r})")


def parse_refs(out):
    refs = {}
    for line in out.splitlines():
        if line.startswith("REF "):
            key, _, value = line[4:].partition("=")
            refs[key] = value
    return refs


def state_model():
    """Independent signals model for the LCG sequence in the
    YEV test: parity = a%2, sum = parity*100+b, effect reads
    sum. Counts evaluations with equality cutoff."""
    a = b = 0
    parity = a % 2
    total = parity * 100 + b
    parity_runs = sum_runs = fx_runs = 1
    x = 123456789
    for i in range(200):
        x = (x * 1103515245 + 12345) % 2147483648
        new_a = x % 10
        new_b = x % 7 if i % 3 == 0 else b
        a_changed = new_a != a
        b_changed = new_b != b
        a, b = new_a, new_b
        parity_changed = False
        if a_changed:
            parity_runs += 1
            new_parity = a % 2
            parity_changed = new_parity != parity
            parity = new_parity
        if parity_changed or b_changed:
            sum_runs += 1
            new_total = parity * 100 + b
            if new_total != total:
                fx_runs += 1
            total = new_total
    return fx_runs, parity_runs, sum_runs, total, a, b


def prom_histogram_quantile(p, bounds, observations):
    """Prometheus histogram_quantile, reimplemented."""
    buckets = []
    cumulative = 0
    for bound in bounds:
        cumulative += sum(1 for v in observations if v <= bound) \
            - (buckets[-1][1] if buckets else 0)
        buckets.append((bound, cumulative))
    count = len(observations)
    rank = p * count
    prev_cumulative = 0
    prev_bound = 0
    for bound, cum in buckets:
        if cum >= rank:
            in_bucket = cum - prev_cumulative
            if in_bucket == 0:
                return bound * 1000
            return round((prev_bound + (bound - prev_bound)
                          * (rank - prev_cumulative)
                          / in_bucket) * 1000)
        prev_cumulative = cum
        prev_bound = bound
    return bounds[-1] * 1000


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" \
        + env.get("PATH", "")
    run(["cargo", "build"], cwd=ROOT, env=env)

    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        td = Path(td)
        exe = td / "engines6_test"
        run([str(YEVC), "build",
             "tests/wave6_engines/engines6_test.yev",
             "-o", str(exe)], cwd=ROOT)
        out = run([str(exe)])
        for line in out.splitlines():
            if not line.startswith("REF "):
                print(line)
        assert "ENGINES6 TEST PASSED" in out
        refs = parse_refs(out)

        # State: Python signals model.
        fx, parity_runs, sum_runs, total, a, b = state_model()
        exact("state_fx_runs", int(refs["state_fx_runs"]), fx)
        exact("state_parity_runs",
              int(refs["state_parity_runs"]), parity_runs)
        exact("state_sum_runs", int(refs["state_sum_runs"]),
              sum_runs)
        exact("state_final", int(refs["state_final"]), total)
        exact("state_a", int(refs["state_a"]), a)
        exact("state_b", int(refs["state_b"]), b)

        # Navigation: route constraints vs Python re.
        constraint_cases = [
            (r"[0-9]{2,4}", "123"),
            (r"[0-9]{2,4}", "12345"),
            (r"\w+@\w+\.com", "a_b@x.com"),
            (r"[^0-9]*", "abc"),
            (r"a.c", "abc"),
            (r"ab*c", "ac"),
        ]
        for i, (pat, text) in enumerate(constraint_cases):
            want = "1" if re.fullmatch(pat, text) else "0"
            exact(f"constraint_{i}", refs[f"constraint_{i}"], want)

        # Navigation: encodeURIComponent via Node.
        node_out = run(["node", "-e",
                        "for (const s of process.argv.slice(1))"
                        " console.log(encodeURIComponent(s))",
                        "a b/c?d=e&f", "متجر!~*'()",
                        "100% + VAT"])
        for i, line in enumerate(node_out.splitlines()):
            exact(f"encode_component_{i}",
                  refs[f"encode_component_{i}"], line)

        # Navigation: RFC 3986 resolution vs urllib urljoin.
        base = "http://a/b/c/d;p?q"
        ref_cases = ["g", "./g", "g/", "/g", "?y", "g?y", "#s",
                     "g#s", ";x", "", ".", "./", "..", "../",
                     "../g", "../..", "../../g", "../../../g",
                     "/./g", "/../g", "g.", ".g", "./../g",
                     "./g/.", "g/./h", "g/../h", "g;x=1/./y",
                     "g;x=1/../y"]
        for i, ref in enumerate(ref_cases):
            exact(f"resolve_{i}", refs[f"resolve_{i}"],
                  urljoin(base, ref))

        # Observability: Prometheus exposition exact text.
        exact("prom_counter", refs["prom_counter"],
              "# HELP http_requests_total Total HTTP requests;"
              "# TYPE http_requests_total counter;"
              'http_requests_total{method="GET",status="200"} 5;'
              'http_requests_total{method="POST",status="500"} 1;')

        # Histogram/summary quantiles.
        observations = [5, 12, 15, 18, 25, 35, 90, 8, 14, 16]
        bounds = [10, 20, 40]
        for p_milli in (500, 900, 990):
            exact(f"hist_quantile_{p_milli}",
                  int(refs[f"hist_quantile_{p_milli}"]),
                  prom_histogram_quantile(p_milli / 1000, bounds,
                                          observations))
        try:
            import numpy as np
            for p_milli in (500, 900, 990):
                want = round(float(np.percentile(
                    observations, p_milli / 10)) * 1000)
                exact(f"summary_quantile_{p_milli}",
                      int(refs[f"summary_quantile_{p_milli}"]),
                      want)
        except ImportError:
            print("numpy unavailable, summary quantile REF "
                  "checked against statistics.quantiles")
            for p_milli in (500, 900, 990):
                qs = statistics.quantiles(
                    observations, n=1000, method="inclusive")
                want = round(qs[p_milli - 1] * 1000)
                exact(f"summary_quantile_{p_milli}",
                      int(refs[f"summary_quantile_{p_milli}"]),
                      want)

        # Rate with reset: 100->160 (+60), reset to 20 (+20),
        # 20->50 (+30) = 110 over 30s.
        exact("rate_increase", int(refs["rate_increase"]), 110)
        exact("rate_per_sec_milli",
              int(refs["rate_per_sec_milli"]),
              110 * 1000000 // 30000)

        # Window stats + EWMA.
        wvals = [10, 20, 30, 40, 50]
        exact("window_mean_milli",
              int(refs["window_mean_milli"]),
              round(statistics.mean(wvals) * 1000))
        exact("window_stddev_milli",
              int(refs["window_stddev_milli"]),
              int(statistics.pstdev(wvals) * 1000))
        ewma = 100.0
        ewma += 0.5 * (200 - ewma)
        exact("ewma_after_2", int(refs["ewma_after_2"]),
              round(ewma * 1000))
        ewma += 0.5 * (200 - ewma)
        exact("ewma_after_3", int(refs["ewma_after_3"]),
              round(ewma * 1000))

        # Log JSON parses and carries context/override/redaction.
        log = json.loads(refs["log_json"])
        exact("log_json_service", log["service"], "store")
        exact("log_json_request_id", log["request_id"], "req-2")
        exact("log_json_password", log["password"], "***")
        exact("log_json_level", log["level"], "info")
        assert "hunter2" not in refs["log_logfmt"]
        assert 'msg="checkout done"' in refs["log_logfmt"]
        REF_COUNT[0] += 2
        print("ref log_logfmt: OK")

        # ISO-8601 timestamps vs datetime.
        for i, ts in enumerate([1766700000123, 0, -1,
                                951782400000]):
            dt = datetime.datetime.fromtimestamp(
                ts / 1000, tz=datetime.timezone.utc)
            want = dt.strftime("%Y-%m-%dT%H:%M:%S.") \
                + f"{dt.microsecond // 1000:03d}Z"
            exact(f"iso_{i}", refs[f"iso_{i}"], want)

        # OTLP/JSON structure.
        otlp = json.loads(refs["otlp_json"])
        spans = otlp["resourceSpans"][0]["scopeSpans"][0]["spans"]
        exact("otlp_span_count", len(spans), 2)
        exact("otlp_root_trace", spans[0]["traceId"],
              "4bf92f3577b34da6a3ce929d0e0e4736")
        exact("otlp_root_parent", spans[0]["parentSpanId"],
              "00f067aa0ba902b7")
        exact("otlp_child_parent", spans[1]["parentSpanId"],
              spans[0]["spanId"])
        exact("otlp_child_kind", spans[1]["kind"], 3)
        exact("otlp_child_status", spans[1]["status"]["code"], 2)
        exact("otlp_child_event",
              spans[1]["events"][0]["name"], "exception")
        exact("otlp_service",
              otlp["resourceSpans"][0]["resource"]
              ["attributes"][0]["value"]["stringValue"], "store")

        # Health JSON.
        health = json.loads(refs["health_json"])
        exact("health_status", health["status"], "degraded")
        exact("health_db_stale", health["checks"][0]["stale"],
              True)
        exact("health_self_ok", health["checks"][1]["ok"], True)

        # Outside-developer example.
        exe2 = td / "example"
        run([str(YEVC), "build",
             "examples/state_navigation_observability.yev",
             "-o", str(exe2)], cwd=ROOT)
        out2 = run([str(exe2)])
        print(out2)
        for needle in ("cart total: 500",
                       "free shipping badge: 1",
                       "after old link: /product/42",
                       "checkout while logged out: /login",
                       "checkout while logged in: /checkout",
                       "back: /login",
                       "forward: /checkout",
                       "deep link: yev://store.example.com"
                       "/product/7?ref=push",
                       "# HELP http_requests_total",
                       'http_requests_total{method="POST",'
                       'status="200"} 1',
                       "POST /checkout (150ms)",
                       "traceparent: 00-4bf92f3577b34da6a3ce"
                       "929d0e0e4736-",
                       '"status":"ok"'):
            assert needle in out2, needle
        assert "secret123" not in out2
        print("example: OK")

        # All-std coexistence.
        mods = sorted(p.name for p in (ROOT / "std").glob("*.yev"))
        probe = ROOT / ".all_std_probe.yev"
        lines = [f'import "std/{m}";' for m in mods]
        lines.append('fn main() -> Int { println("all std ok");'
                     ' return 0; }')
        probe.write_text("\n".join(lines) + "\n")
        exe3 = td / "all_std"
        try:
            run([str(YEVC), "build", str(probe), "-o", str(exe3)],
                cwd=ROOT)
        finally:
            probe.unlink(missing_ok=True)
        out3 = run([str(exe3)])
        assert "all std ok" in out3, out3
        print(f"all_std coexistence: OK ({len(mods)} modules)")
    print(f"REF verifications: {REF_COUNT[0]}")
    print("CHECK ENGINES6 PASSED")


if __name__ == "__main__":
    main()
