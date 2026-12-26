#!/usr/bin/env python3
"""Wave-4 engines completion check (geo/game/server).

1. Builds and runs tests/wave4_engines/engines4_test.yev
   (per-unit check counts, REF values).
2. Verifies the REF values against independent Python
   references: a from-scratch Vincenty implementation, the
   published Flinders Peak-Buninyong vector, spherical
   formulas, a Python geohash, Dijkstra for weighted A*, BFS
   for the flow field, and brute-force collision pairs.
3. Real-socket verification: a generated YEV server program
   driven by http.client and raw sockets -- keep-alive reuse,
   HEAD, OPTIONS, 405+Allow, pipelining, chunked request
   bodies, malformed chunked and Content-Length+chunked
   smuggling rejection, static files with index/traversal/
   range/conditional handling, HTTP/1.0 close.
4. Builds and runs the outside-developer example
   examples/geo_game_server.yev.
5. All-std coexistence probe (every std module in one program).
"""
import heapq
import http.client
import math
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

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
R_KM = 6371.0088


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-3000:])
        print(r.stderr[-3000:])
        sys.exit(1)
    return r.stdout


def close(name, got, want, tol):
    if abs(got - want) > tol:
        print(f"REF MISMATCH {name}: yev={got} reference={want} "
              f"tol={tol}")
        sys.exit(1)
    print(f"ref {name}: OK ({got} vs {want})")


def exact(name, got, want):
    if got != want:
        print(f"REF MISMATCH {name}: yev={got} reference={want}")
        sys.exit(1)
    print(f"ref {name}: OK ({got})")


def parse_refs(out):
    refs = {}
    for line in out.splitlines():
        if line.startswith("REF "):
            key, _, value = line[4:].partition("=")
            try:
                refs[key] = float(value)
            except ValueError:
                refs[key] = value
    return refs


# ---------- independent geo references ----------

def vincenty_inverse(lat1, lon1, lat2, lon2):
    a = 6378137.0
    f = 1 / 298.257223563
    b = a * (1 - f)
    big_l = math.radians(lon2 - lon1)
    u1 = math.atan((1 - f) * math.tan(math.radians(lat1)))
    u2 = math.atan((1 - f) * math.tan(math.radians(lat2)))
    sin_u1, cos_u1 = math.sin(u1), math.cos(u1)
    sin_u2, cos_u2 = math.sin(u2), math.cos(u2)
    lam = big_l
    for _ in range(1000):
        sin_lam, cos_lam = math.sin(lam), math.cos(lam)
        sin_sigma = math.hypot(cos_u2 * sin_lam,
                               cos_u1 * sin_u2
                               - sin_u1 * cos_u2 * cos_lam)
        cos_sigma = sin_u1 * sin_u2 + cos_u1 * cos_u2 * cos_lam
        sigma = math.atan2(sin_sigma, cos_sigma)
        sin_alpha = cos_u1 * cos_u2 * sin_lam / sin_sigma
        cos_sq_alpha = 1 - sin_alpha ** 2
        cos_2sigma_m = (cos_sigma - 2 * sin_u1 * sin_u2
                        / cos_sq_alpha) if cos_sq_alpha else 0.0
        c = f / 16 * cos_sq_alpha * (4 + f * (4 - 3 * cos_sq_alpha))
        lam_prev = lam
        lam = big_l + (1 - c) * f * sin_alpha * (
            sigma + c * sin_sigma * (
                cos_2sigma_m + c * cos_sigma
                * (-1 + 2 * cos_2sigma_m ** 2)))
        if abs(lam - lam_prev) < 1e-12:
            break
    u_sq = cos_sq_alpha * (a * a - b * b) / (b * b)
    big_a = 1 + u_sq / 16384 * (4096 + u_sq * (-768 + u_sq
                                                * (320 - 175 * u_sq)))
    big_b = u_sq / 1024 * (256 + u_sq * (-128 + u_sq
                                          * (74 - 47 * u_sq)))
    delta_sigma = big_b * sin_sigma * (
        cos_2sigma_m + big_b / 4 * (
            cos_sigma * (-1 + 2 * cos_2sigma_m ** 2)
            - big_b / 6 * cos_2sigma_m
            * (-3 + 4 * sin_sigma ** 2)
            * (-3 + 4 * cos_2sigma_m ** 2)))
    distance = b * big_a * (sigma - delta_sigma)
    az1 = math.degrees(math.atan2(
        cos_u2 * math.sin(lam),
        cos_u1 * sin_u2 - sin_u1 * cos_u2 * math.cos(lam))) % 360
    az2 = math.degrees(math.atan2(
        cos_u1 * math.sin(lam),
        -sin_u1 * cos_u2 + cos_u1 * sin_u2 * math.cos(lam))) % 360
    return distance, az1, az2


def haversine_km(p, q):
    lat1, lon1 = map(math.radians, p)
    lat2, lon2 = map(math.radians, q)
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = (math.sin(dlat / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2)
    return 2 * R_KM * math.asin(math.sqrt(h))


def bearing_deg(p, q):
    lat1, lon1 = map(math.radians, p)
    lat2, lon2 = map(math.radians, q)
    dlon = lon2 - lon1
    y = math.sin(dlon) * math.cos(lat2)
    x = (math.cos(lat1) * math.sin(lat2)
         - math.sin(lat1) * math.cos(lat2) * math.cos(dlon))
    return math.degrees(math.atan2(y, x)) % 360


def geohash_encode(lat, lon, precision):
    alphabet = "0123456789bcdefghjkmnpqrstuvwxyz"
    lat_range, lon_range = [-90.0, 90.0], [-180.0, 180.0]
    out, bits, value, even = "", 0, 0, True
    while len(out) < precision:
        if even:
            mid = sum(lon_range) / 2
            if lon >= mid:
                value = value * 2 + 1
                lon_range[0] = mid
            else:
                value *= 2
                lon_range[1] = mid
        else:
            mid = sum(lat_range) / 2
            if lat >= mid:
                value = value * 2 + 1
                lat_range[0] = mid
            else:
                value *= 2
                lat_range[1] = mid
        even = not even
        bits += 1
        if bits == 5:
            out += alphabet[value]
            bits, value = 0, 0
    return out


def geohash_cell(hash_str):
    alphabet = "0123456789bcdefghjkmnpqrstuvwxyz"
    lat_range, lon_range = [-90.0, 90.0], [-180.0, 180.0]
    even = True
    for ch in hash_str:
        value = alphabet.index(ch)
        for bit in (16, 8, 4, 2, 1):
            if even:
                mid = sum(lon_range) / 2
                lon_range[0 if value & bit else 1] = mid
            else:
                mid = sum(lat_range) / 2
                lat_range[0 if value & bit else 1] = mid
            even = not even
    return lat_range, lon_range


def geo_references(refs):
    # Published Vincenty vector (Flinders Peak -> Buninyong).
    close("geo_vincenty_m published", refs["geo_vincenty_m"],
          54972.271, 0.01)
    close("geo_vincenty_az1 published", refs["geo_vincenty_az1"],
          306.86816, 0.0001)
    close("geo_vincenty_az2 published", refs["geo_vincenty_az2"],
          307.17363, 0.0001)
    cairo, alex = (30.0444, 31.2357), (31.2001, 29.9187)
    dist, az1, _ = vincenty_inverse(*cairo, *alex)
    close("geo_cairo_alex_m", refs["geo_cairo_alex_m"], dist, 0.01)
    close("geo_cairo_alex_az1", refs["geo_cairo_alex_az1"], az1,
          0.0001)
    # Geohash neighbours via independent cell arithmetic.
    lat_range, lon_range = geohash_cell("u4pruydqqvj")
    centre_lat = sum(lat_range) / 2
    centre_lon = sum(lon_range) / 2
    height = lat_range[1] - lat_range[0]
    width = lon_range[1] - lon_range[0]
    exact("geo_geohash_north", refs["geo_geohash_north"],
          geohash_encode(centre_lat + height, centre_lon, 11))
    exact("geo_geohash_east", refs["geo_geohash_east"],
          geohash_encode(centre_lat, centre_lon + width, 11))
    # Cross/along track on the equator.
    a, b, p = (0.0, 0.0), (0.0, 10.0), (1.0, 5.0)
    d13 = haversine_km(a, p) / R_KM
    theta13 = math.radians(bearing_deg(a, p))
    theta12 = math.radians(bearing_deg(a, b))
    cross = math.asin(math.sin(d13)
                      * math.sin(theta13 - theta12)) * R_KM
    close("geo_cross_track_km", refs["geo_cross_track_km"], cross,
          0.001)
    along = math.atan2(math.sin(d13) * math.cos(theta13 - theta12),
                       math.cos(d13)) * R_KM
    close("geo_along_track_km", refs["geo_along_track_km"], along,
          0.001)
    close("geo_point_segment_km", refs["geo_point_segment_km"],
          abs(cross), 0.001)
    close("geo_final_bearing", refs["geo_final_bearing"],
          (bearing_deg(alex, cairo) + 180) % 360, 0.0001)
    # Slerp midpoint via unit vectors.
    def unit(point):
        lat, lon = map(math.radians, point)
        return (math.cos(lat) * math.cos(lon),
                math.cos(lat) * math.sin(lon), math.sin(lat))
    va, vb = unit(cairo), unit(alex)
    mid = tuple(x + y for x, y in zip(va, vb))
    close("geo_interp_mid_lat", refs["geo_interp_mid_lat"],
          math.degrees(math.atan2(
              mid[2], math.hypot(mid[0], mid[1]))), 0.0001)
    close("geo_interp_mid_lon", refs["geo_interp_mid_lon"],
          math.degrees(math.atan2(mid[1], mid[0])), 0.0001)
    # Spherical polygon area/perimeter, 1x1 degree equator cell.
    poly = [(0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0)]
    total = 0.0
    perimeter = 0.0
    for i in range(4):
        p1, p2 = poly[i], poly[(i + 1) % 4]
        total += math.radians(p2[1] - p1[1]) * (
            2 + math.sin(math.radians(p1[0]))
            + math.sin(math.radians(p2[0])))
        perimeter += haversine_km(p1, p2)
    close("geo_polygon_area_km2", refs["geo_polygon_area_km2"],
          abs(total) * R_KM ** 2 / 2, 0.01)
    close("geo_polygon_perimeter_km",
          refs["geo_polygon_perimeter_km"], perimeter, 0.001)
    close("geo_centroid_lon", abs(refs["geo_centroid_lon"]), 180.0,
          0.0001)
    # Rhumb line Cairo -> Alexandria.
    lat1, lon1 = map(math.radians, cairo)
    lat2, lon2 = map(math.radians, alex)
    dpsi = math.log(math.tan(math.pi / 4 + lat2 / 2)
                    / math.tan(math.pi / 4 + lat1 / 2))
    q = (lat2 - lat1) / dpsi
    rhumb = math.hypot(lat2 - lat1, q * (lon2 - lon1)) * R_KM
    close("geo_rhumb_km", refs["geo_rhumb_km"], rhumb, 0.001)
    close("geo_rhumb_bearing", refs["geo_rhumb_bearing"],
          math.degrees(math.atan2(lon2 - lon1, dpsi)) % 360,
          0.0001)


# ---------- independent game references ----------

def game_references(refs):
    close("game_inelastic_vx", refs["game_inelastic_vx"], 30.0,
          1e-6)
    close("game_swept_toi", refs["game_swept_toi"],
          (100 - 4) / 200, 1e-6)
    close("game_seek_x", refs["game_seek_x"], 6.0, 1e-6)
    # Pursue: predicted target after distance/max_speed.
    look = 100 / 50
    tx, ty = 100.0, 10.0 * look
    norm = math.hypot(tx, ty)
    close("game_pursue_x", refs["game_pursue_x"],
          tx / norm * 50, 0.001)
    close("game_pursue_y", refs["game_pursue_y"],
          ty / norm * 50, 0.001)
    # Boids pair: separation dominates; recompute in full.
    pos, vel = (102.0, 102.0), (10.0, 0.0)
    other, other_vel = (112.0, 102.0), (10.0, 0.0)
    diff = (pos[0] - other[0], pos[1] - other[1])
    dist = math.hypot(*diff)
    sep = (diff[0] / dist ** 2, diff[1] / dist ** 2)
    def steer(desired):
        sx, sy = desired[0] - vel[0], desired[1] - vel[1]
        length = math.hypot(sx, sy)
        if length > 1000:
            sx, sy = sx * 1000 / length, sy * 1000 / length
        return sx, sy
    def desired_of(vec):
        length = math.hypot(*vec)
        return (vec[0] / length * 30, vec[1] / length * 30)
    total = [0.0, 0.0]
    s = steer(desired_of(sep))
    total[0] += 1.5 * s[0]
    total[1] += 1.5 * s[1]
    s = steer(desired_of(other_vel))
    total[0] += 1.0 * s[0]
    total[1] += 1.0 * s[1]
    s = steer(desired_of((other[0] - pos[0], other[1] - pos[1])))
    total[0] += 1.0 * s[0]
    total[1] += 1.0 * s[1]
    close("game_boids_x", refs["game_boids_x"], total[0], 0.001)
    close("game_boids_y", refs["game_boids_y"], total[1], 0.001)
    close("game_ray_diag_distance",
          refs["game_ray_diag_distance"],
          (96 - 16) / math.cos(math.radians(45)), 0.001)
    # Weighted A* cost via Dijkstra with the same movement rules.
    costs = [1, 50, 1, 1, 50, 1, 1, 1, 1]
    width = height = 3
    dist_map = {0: 0.0}
    heap = [(0.0, 0)]
    while heap:
        d, cell = heapq.heappop(heap)
        if d > dist_map.get(cell, 1e18):
            continue
        cx, cy = cell % width, cell // width
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                nx, ny = cx + dx, cy + dy
                if not (0 <= nx < width and 0 <= ny < height):
                    continue
                nxt = ny * width + nx
                if costs[nxt] <= 0:
                    continue
                if dx and dy and (costs[cy * width + nx] <= 0
                                  or costs[ny * width + cx] <= 0):
                    continue
                step = math.sqrt(2) if dx and dy else 1.0
                nd = d + costs[nxt] * step
                if nd < dist_map.get(nxt, 1e18):
                    dist_map[nxt] = nd
                    heapq.heappush(heap, (nd, nxt))
    close("game_astar_pricey_cost", refs["game_astar_pricey_cost"],
          dist_map[2], 0.001)
    # Flow field BFS distance to cell 11.
    grid = [0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 1, 1, 1]
    field = {0: 0}
    queue = [0]
    while queue:
        cell = queue.pop(0)
        cx, cy = cell % 4, cell // 4
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < 4 and 0 <= ny < 4:
                nxt = ny * 4 + nx
                if grid[nxt] == 0 and nxt not in field:
                    field[nxt] = field[cell] + 1
                    queue.append(nxt)
    exact("game_flow_cell11", refs["game_flow_cell11"], field[11])
    # Easing known values.
    close("game_ease_bounce_half", refs["game_ease_bounce_half"],
          0.765625, 1e-6)
    c1, c3 = 1.70158, 2.70158
    close("game_ease_back_08", refs["game_ease_back_08"],
          1 + c3 * (0.8 - 1) ** 3 + c1 * (0.8 - 1) ** 2, 0.001)
    # Crowd collision pairs, brute force.
    ents = []
    for n in range(120):
        ents.append(((n * 37) % 600, (n * 91) % 600,
                     10 + (n % 5) * 8))
    pairs = 0
    for i in range(120):
        for j in range(i + 1, 120):
            a, b = ents[i], ents[j]
            if (a[0] < b[0] + b[2] and b[0] < a[0] + a[2]
                    and a[1] < b[1] + b[2]
                    and b[1] < a[1] + a[2]):
                pairs += 1
    exact("game_crowd_pairs", refs["game_crowd_pairs"], pairs)


# ---------- real-socket server verification ----------

def read_response(sock):
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(65536)
        if not chunk:
            break
        data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    length = 0
    for line in head.split(b"\r\n")[1:]:
        if line.lower().startswith(b"content-length:"):
            length = int(line.split(b":", 1)[1])
    # HEAD responses carry a Content-Length but no body; the
    # caller uses http.client for those. Raw reads here are
    # only for requests whose bodies are really sent.
    while len(body) < length:
        chunk = sock.recv(65536)
        if not chunk:
            break
        body += chunk
    return head, body[:length], body[length:]


def socket_checks(td):
    www = td / "www"
    (www / "sub").mkdir(parents=True)
    (www / "hello.txt").write_text("static hello")
    (www / "index.html").write_text("<h1>root index</h1>")
    (www / "sub" / "index.html").write_text("<h1>sub index</h1>")
    (td / "secret.txt").write_text("top secret")
    port = 19247
    total_requests = 17
    prog = td / "wave4_server.yev"
    prog.write_text(f'''
import "{ROOT}/std/server.yev";
fn hello(req: ServerRequest) -> ServerResponse {{
    return server_ok(&"hello world");
}}
fn echo(req: ServerRequest) -> ServerResponse {{
    return server_ok(&req.body);
}}
fn static_files(req: ServerRequest) -> ServerResponse {{
    var routed = server_copy_request(&req);
    routed.path = req.path.slice(7, req.path.len());
    return server_static_file(&"{www}", &routed);
}}
fn main() -> Int {{
    var srv = server_new();
    server_get(&mut srv, &"/hello", hello);
    server_post(&mut srv, &"/echo", echo);
    server_get(&mut srv, &"/static/*", static_files);
    println("wave4 server listening");
    if server_serve_n(&srv, {port}, {total_requests}) {{
        println("wave4 server done");
        return 0;
    }}
    return 1;
}}
''')
    exe = td / "wave4_server"
    run([str(YEVC), "build", str(prog), "-o", str(exe)])
    proc = subprocess.Popen([str(exe)], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    try:
        # Wait for the listener (probe connections that close
        # without a request do not consume the request budget).
        deadline = time.time() + 10
        while True:
            try:
                with socket.create_connection(("127.0.0.1", port),
                                              timeout=2):
                    break
            except OSError:
                if time.time() > deadline:
                    raise RuntimeError("server did not start")
                time.sleep(0.05)

        # 1-5: keep-alive reuse, HEAD, OPTIONS, 405 via
        # http.client on one connection.
        conn = http.client.HTTPConnection("127.0.0.1", port,
                                          timeout=5)
        conn.request("GET", "/hello",
                     headers={"Connection": "keep-alive"})
        resp = conn.getresponse()
        exact("socket GET status", resp.status, 200)
        exact("socket GET body", resp.read(), b"hello world")
        exact("socket keep-alive header",
              resp.getheader("Connection"), "keep-alive")
        conn.request("GET", "/hello",
                     headers={"Connection": "keep-alive"})
        resp = conn.getresponse()
        exact("socket second GET on same connection",
              (resp.status, resp.read()), (200, b"hello world"))
        conn.request("HEAD", "/hello",
                     headers={"Connection": "keep-alive"})
        resp = conn.getresponse()
        exact("socket HEAD status", resp.status, 200)
        exact("socket HEAD content-length",
              resp.getheader("Content-Length"), "11")
        exact("socket HEAD body empty", resp.read(), b"")
        conn.request("OPTIONS", "/hello",
                     headers={"Connection": "keep-alive"})
        resp = conn.getresponse()
        exact("socket OPTIONS status", resp.status, 204)
        exact("socket OPTIONS allow",
              resp.getheader("Allow"), "GET, HEAD, OPTIONS")
        resp.read()
        conn.request("DELETE", "/hello")
        resp = conn.getresponse()
        exact("socket 405 status", resp.status, 405)
        exact("socket 405 allow", resp.getheader("Allow"),
              "GET, HEAD, OPTIONS")
        resp.read()
        conn.close()

        # 6-7: pipelined requests in a single send.
        with socket.create_connection(("127.0.0.1", port),
                                      timeout=5) as sock:
            sock.sendall(
                b"GET /hello HTTP/1.1\r\nHost: x\r\n"
                b"Connection: keep-alive\r\n\r\n"
                b"GET /hello HTTP/1.1\r\nHost: x\r\n"
                b"Connection: close\r\n\r\n")
            head1, body1, rest = read_response(sock)
            exact("pipelined first body", body1, b"hello world")
            # Second response may already be in `rest`.
            data = rest
            while b"\r\n\r\n" not in data or len(data) < 60:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                data += chunk
            if b"hello world" not in data:
                print("pipelined second response missing:", data)
                sys.exit(1)
            print("ref pipelined second response: OK")

        # 8: chunked POST body echoed.
        conn = http.client.HTTPConnection("127.0.0.1", port,
                                          timeout=5)
        conn.request("POST", "/echo", body=b"chunked hello",
                     encode_chunked=True)
        resp = conn.getresponse()
        exact("socket chunked echo",
              (resp.status, resp.read()), (200, b"chunked hello"))
        conn.close()

        # 9: malformed chunked -> 400.
        with socket.create_connection(("127.0.0.1", port),
                                      timeout=5) as sock:
            sock.sendall(
                b"POST /echo HTTP/1.1\r\nHost: x\r\n"
                b"Transfer-Encoding: chunked\r\n\r\n"
                b"zz\r\nhello\r\n")
            head, _, _ = read_response(sock)
            exact("socket malformed chunked 400",
                  head.split(b"\r\n")[0],
                  b"HTTP/1.1 400 Bad Request")

        # 10: Content-Length + chunked -> 400 (smuggling guard).
        with socket.create_connection(("127.0.0.1", port),
                                      timeout=5) as sock:
            sock.sendall(
                b"POST /echo HTTP/1.1\r\nHost: x\r\n"
                b"Content-Length: 5\r\n"
                b"Transfer-Encoding: chunked\r\n\r\n"
                b"0\r\n\r\n")
            head, _, _ = read_response(sock)
            exact("socket CL+TE rejected 400",
                  head.split(b"\r\n")[0],
                  b"HTTP/1.1 400 Bad Request")

        # 11-16: static files.
        conn = http.client.HTTPConnection("127.0.0.1", port,
                                          timeout=5)
        conn.request("GET", "/static/hello.txt",
                     headers={"Connection": "keep-alive"})
        resp = conn.getresponse()
        exact("socket static file",
              (resp.status, resp.read()), (200, b"static hello"))
        etag = resp.getheader("ETag")
        if not etag:
            print("static response missing ETag")
            sys.exit(1)
        conn.request("GET", "/static/",
                     headers={"Connection": "keep-alive"})
        resp = conn.getresponse()
        exact("socket static root index",
              (resp.status, resp.read()),
              (200, b"<h1>root index</h1>"))
        conn.request("GET", "/static/sub/",
                     headers={"Connection": "keep-alive"})
        resp = conn.getresponse()
        exact("socket static sub index",
              (resp.status, resp.read()),
              (200, b"<h1>sub index</h1>"))
        conn.request("GET", "/static/%2e%2e/secret.txt",
                     headers={"Connection": "keep-alive"})
        resp = conn.getresponse()
        exact("socket static traversal 403", resp.status, 403)
        resp.read()
        conn.request("GET", "/static/hello.txt",
                     headers={"Range": "bytes=0-5",
                              "Connection": "keep-alive"})
        resp = conn.getresponse()
        exact("socket static range",
              (resp.status, resp.read()), (206, b"static"))
        conn.request("GET", "/static/hello.txt",
                     headers={"If-None-Match": etag})
        resp = conn.getresponse()
        exact("socket static conditional 304", resp.status, 304)
        resp.read()
        conn.close()

        # 17: HTTP/1.0 closes by default.
        with socket.create_connection(("127.0.0.1", port),
                                      timeout=5) as sock:
            sock.sendall(b"GET /hello HTTP/1.0\r\n\r\n")
            head, body, _ = read_response(sock)
            exact("socket http10 body", body, b"hello world")
            if b"Connection: close" not in head:
                print("http10 response missing Connection: close")
                sys.exit(1)
            print("ref socket http10 close header: OK")
            exact("socket http10 server closes", sock.recv(1024),
                  b"")
    finally:
        try:
            out, _ = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, _ = proc.communicate()
            print("server did not finish:", out)
            sys.exit(1)
    print(out)
    if proc.returncode != 0 or "wave4 server done" not in out:
        print("server exited abnormally")
        sys.exit(1)
    print("socket checks: OK")


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" \
        + env["PATH"]
    run(["cargo", "build"], cwd=ROOT, env=env)
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td_str:
        td = Path(td_str)
        src = ROOT / "tests" / "wave4_engines" / "engines4_test.yev"
        exe = td / "engines4_test"
        run([str(YEVC), "build", str(src), "-o", str(exe)])
        out = run([str(exe)])
        print(out)
        if "ALL CHECKS PASSED" not in out:
            print("engines4_test did not pass")
            sys.exit(1)
        refs = parse_refs(out)
        geo_references(refs)
        game_references(refs)
        socket_checks(td)

        # Outside-developer example.
        example = ROOT / "examples" / "geo_game_server.yev"
        exe2 = td / "geo_game_server"
        run([str(YEVC), "build", str(example), "-o", str(exe2)])
        out2 = run([str(exe2)])
        print(out2)
        for needle in ("geo: Cairo->Alexandria metres = 179886",
                       "geo: Cairo geohash = ",
                       "game: save/load round-trip ok = true",
                       "server: form echo = hello ibrahim",
                       "server: OPTIONS status = 204"):
            if needle not in out2:
                print(f"example missing: {needle}")
                sys.exit(1)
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
    print("CHECK ENGINES4 PASSED")


if __name__ == "__main__":
    main()
