#!/usr/bin/env python3
"""Wave-7 engines completion check (graphics3d/resource/plugin).

1. Builds and runs tests/wave7_engines/engines7_test.yev
   (per-unit check counts, REF values).
2. Verifies REF values against independent references:
   Python math (trig/refraction/analytic volumes), numpy
   (compose matrix + inverse), hashlib/base64 (the .yres
   bundle text, manifest and fingerprint reconstructed from
   the format spec), fnmatch (glob), the official semver.org
   regex (version validity) and npm's documented range
   semantics (54 satisfaction cases).
3. Verifies extract_all landed the right bytes and the unsafe
   bundle wrote nothing.
4. Builds and runs the outside-developer example
   examples/graphics_resource_plugin.yev.
5. All-std coexistence probe (every std module in one program).
"""
import base64
import fnmatch
import hashlib
import math
import os
import re
import subprocess
import sys
import tempfile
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


def close(name, got_milli, want, tol_milli):
    REF_COUNT[0] += 1
    if abs(got_milli - round(want * 1000)) > tol_milli:
        print(f"REF MISMATCH {name}: yev={got_milli} "
              f"reference={want * 1000} tol={tol_milli}")
        sys.exit(1)
    print(f"ref {name}: OK ({got_milli} ~ {want * 1000:.0f})")


def parse_refs(out):
    refs = {}
    for line in out.splitlines():
        if line.startswith("REF "):
            key, _, value = line[4:].partition("=")
            refs[key] = value
    return refs


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" \
        + env.get("PATH", "")
    run(["cargo", "build"], cwd=ROOT, env=env)

    # extract_all targets: clean slate so "unsafe bundle wrote
    # nothing" is observable.
    for name in ("w7_a.txt", "w7_b.bin", "w7_c.txt",
                 "w7_evil.txt"):
        (ROOT / "target" / name).unlink(missing_ok=True)
    (ROOT / "w7_evil.txt").unlink(missing_ok=True)

    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        td = Path(td)
        exe = td / "engines7_test"
        run([str(YEVC), "build",
             "tests/wave7_engines/engines7_test.yev",
             "-o", str(exe)], cwd=ROOT)
        out = run([str(exe)], cwd=ROOT)
        for line in out.splitlines():
            if not line.startswith("REF "):
                print(line)
        assert "ENGINES7 TEST PASSED" in out
        refs = parse_refs(out)

        # --- graphics3d vs Python math / analytic geometry ---
        # Discrete mesh volumes approach the analytic values
        # from below; tolerances cover the tessellation error.
        close("vol_sphere", int(refs["vol_sphere"]),
              4 / 3 * math.pi, 80)
        close("vol_cylinder", int(refs["vol_cylinder"]),
              math.pi * 2, 20)
        close("vol_cone", int(refs["vol_cone"]),
              math.pi * 2 / 3, 10)
        close("vol_torus", int(refs["vol_torus"]),
              2 * math.pi ** 2 * 2 * 0.25, 120)
        exact("vol_cube", int(refs["vol_cube"]), 8000)
        exact("area_cube", int(refs["area_cube"]), 24000)
        close("area_sphere", int(refs["area_sphere"]),
              4 * math.pi, 120)
        exact("sin_big", int(refs["sin_big"]),
              round(math.sin(1000000.0) * 1000))
        exact("sin_nan", int(refs["sin_nan"]), 0)
        exact("atan2_q2", int(refs["atan2_q2"]),
              round(math.atan2(1, -1) * 1000))
        exact("acos_half", int(refs["acos_half"]),
              round(math.acos(0.5) * 1000))
        exact("asin_half", int(refs["asin_half"]),
              round(math.asin(0.5) * 1000))
        exact("angle_90", int(refs["angle_90"]), 90000)
        exact("vec_slerp_x", int(refs["vec_slerp_x"]),
              round(math.cos(math.pi / 4) * 1000))
        exact("vec_slerp_y", int(refs["vec_slerp_y"]),
              round(math.sin(math.pi / 4) * 1000))
        refr_angle = math.asin(math.sin(math.pi / 4) / 1.5)
        exact("refract_x", int(refs["refract_x"]),
              round(math.sin(refr_angle) * 1000))
        exact("refract_y", int(refs["refract_y"]),
              round(-math.cos(refr_angle) * 1000))
        exact("quat_slerp_x", int(refs["quat_slerp_x"]),
              round(math.cos(math.pi / 4) * 1000))
        exact("quat_slerp_y", int(refs["quat_slerp_y"]),
              round(math.sin(math.pi / 4) * 1000))
        # Normal matrix: (1,1,0)/sqrt2 under inverse-transpose
        # of scale(2,1,1) normalises to (1,2,0)/sqrt5.
        exact("normal_matrix_x", int(refs["normal_matrix_x"]),
              round(1000 / math.sqrt(5)))
        exact("normal_matrix_y", int(refs["normal_matrix_y"]),
              round(2000 / math.sqrt(5)))
        exact("bounds_rot_max_x",
              int(refs["bounds_rot_max_x"]),
              round(math.sqrt(2) * 1000))
        exact("ray_sphere_t", int(refs["ray_sphere_t"]), 4000)
        exact("ray_bounds_t", int(refs["ray_bounds_t"]), 4000)
        exact("ray_plane_t", int(refs["ray_plane_t"]), 3000)
        exact("bary_u", int(refs["bary_u"]), 500)
        exact("bary_v", int(refs["bary_v"]), 250)
        exact("bary_w", int(refs["bary_w"]), 250)
        # Intersecting triangles: left pixel is the tilted
        # green triangle (normal (6,0,9), diffuse 9/sqrt(117),
        # ambient+diffuse shading), right pixel flat red.
        green = round(255 * (0.25 + 0.75 * 9 / math.sqrt(117)))
        exact("depth_px_left", int(refs["depth_px_left"]),
              green << 8)
        exact("depth_px_right", int(refs["depth_px_right"]),
              16711680)
        assert int(refs["near_clip_lit"]) > 200
        REF_COUNT[0] += 1
        print("ref near_clip_lit: OK "
              f"({refs['near_clip_lit']} pixels)")

        # Compose/inverse vs numpy (fallback: closed-form
        # rotation matrices in pure Python).
        def rot(axis, deg):
            r = math.radians(deg)
            c, s = math.cos(r), math.sin(r)
            if axis == "x":
                return [[1, 0, 0, 0], [0, c, -s, 0],
                        [0, s, c, 0], [0, 0, 0, 1]]
            if axis == "y":
                return [[c, 0, s, 0], [0, 1, 0, 0],
                        [-s, 0, c, 0], [0, 0, 0, 1]]
            return [[c, -s, 0, 0], [s, c, 0, 0],
                    [0, 0, 1, 0], [0, 0, 0, 1]]

        def matmul(a, b):
            return [[sum(a[i][k] * b[k][j] for k in range(4))
                     for j in range(4)] for i in range(4)]

        try:
            import numpy as np
            composed = np.array(
                matmul(matmul(matmul(
                    [[1, 0, 0, 1], [0, 1, 0, 2],
                     [0, 0, 1, 3], [0, 0, 0, 1]],
                    rot("x", 10)), rot("y", 20)),
                    matmul(rot("z", 30),
                           [[2, 0, 0, 0], [0, 1, 0, 0],
                            [0, 0, 0.5, 0], [0, 0, 0, 1]])),
                dtype=float)
            inverse = np.linalg.inv(composed)
            det = float(np.linalg.det(composed))
            get = lambda m, i, j: float(m[i, j])
        except ImportError:
            print("numpy unavailable, compose checked with "
                  "pure-Python matrices; inverse entries "
                  "skipped")
            composed = matmul(matmul(matmul(
                [[1, 0, 0, 1], [0, 1, 0, 2],
                 [0, 0, 1, 3], [0, 0, 0, 1]],
                rot("x", 10)), rot("y", 20)),
                matmul(rot("z", 30),
                       [[2, 0, 0, 0], [0, 1, 0, 0],
                        [0, 0, 0.5, 0], [0, 0, 0, 1]]))
            inverse = None
            det = 1.0  # rotation * scale(2,1,0.5)
            get = lambda m, i, j: m[i][j]
        exact("compose_m00", int(refs["compose_m00"]),
              round(get(composed, 0, 0) * 1000))
        exact("compose_m01", int(refs["compose_m01"]),
              round(get(composed, 0, 1) * 1000))
        exact("compose_m10", int(refs["compose_m10"]),
              round(get(composed, 1, 0) * 1000))
        exact("compose_m22", int(refs["compose_m22"]),
              round(get(composed, 2, 2) * 1000))
        exact("compose_det", int(refs["compose_det"]),
              round(det * 1000))
        if inverse is not None:
            exact("inverse_m00", int(refs["inverse_m00"]),
                  round(get(inverse, 0, 0) * 1000))
            exact("inverse_m03", int(refs["inverse_m03"]),
                  round(get(inverse, 0, 3) * 1000))
            exact("inverse_m12", int(refs["inverse_m12"]),
                  round(get(inverse, 1, 2) * 1000))

        # --- resource vs hashlib/base64 format oracle ---
        entries = [(b"a.txt", "text", b"hello"),
                   (b"b.bin", "binary", bytes([0, 255, 10])),
                   (b"empty", "text", b"")]
        head = "YEVRES1\n3\n"
        for name, kind, data in entries:
            payload = base64.b64encode(data).decode() \
                if data else "-"
            head += (f"{base64.b64encode(name).decode()} "
                     f"{kind} {len(data)} "
                     f"{hashlib.sha256(data).hexdigest()} "
                     f"{payload}\n")
        bundle = head + (f"END 3 "
                         f"{hashlib.sha256(head.encode()).hexdigest()}\n")
        exact("bundle_text", refs["bundle_text"],
              bundle.replace("\n", ";"))
        manifest = "".join(
            f"{base64.b64encode(n).decode()} {k} {len(d)} "
            f"{hashlib.sha256(d).hexdigest()}\n"
            for n, k, d in sorted(entries))
        exact("manifest", refs["manifest"],
              manifest.replace("\n", ";"))
        exact("bundle_fingerprint",
              refs["bundle_fingerprint"],
              hashlib.sha256(manifest.encode()).hexdigest())
        exact("variant_name", refs["variant_name"],
              "ui/title@ar")
        glob_cases = [("*.png", "a/b.png"), ("a?c", "abc"),
                      ("a?c", "ac"), ("a*c", "abbbc"),
                      ("*", ""), ("a**b", "ab"),
                      ("*.md", "x.md.bak"),
                      ("img/*.png", "img/sub/a.png")]
        exact("glob_bits", refs["glob_bits"], "".join(
            "1" if fnmatch.fnmatchcase(text, pat) else "0"
            for pat, text in glob_cases))
        # extract_all side effects.
        exact("extract_a", (ROOT / "target" / "w7_a.txt")
              .read_bytes(), b"alpha")
        exact("extract_b", (ROOT / "target" / "w7_b.bin")
              .read_bytes(), bytes([0, 1, 255]))
        assert not (ROOT / "target" / "w7_c.txt").exists()
        assert not (ROOT / "target" / "w7_evil.txt").exists()
        assert not (ROOT / "w7_evil.txt").exists()
        REF_COUNT[0] += 1
        print("ref extract_unsafe_wrote_nothing: OK")

        # --- plugin vs semver.org / npm ---
        semver_re = re.compile(
            r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
            r"(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)"
            r"(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
            r"(?:\+([0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$")
        versions = ["1.2.3", "0.0.0", "1.0.0-alpha",
                    "1.0.0-alpha.1+build.5", "01.2.3",
                    "1.02.3", "1.2", "1.2.3.4", "1.2.3-01",
                    "1.2.3-", "1.2.3+", "v1.2.3",
                    "99999999999999999999.0.0",
                    "1.2.3-rc.1+build"]
        # The official regex accepts the huge component; YEV
        # deliberately caps components at 9 digits so parsing
        # can never overflow (documented deviation, bit 12).
        want_bits = "".join(
            "1" if semver_re.match(v) else "0"
            for v in versions)
        want_bits = want_bits[:12] + "0" + want_bits[13:]
        exact("semver_valid_bits", refs["semver_valid_bits"],
              want_bits)
        # Expected satisfaction per npm's documented range
        # semantics, in the test's case order.
        expected_sat = [
            1, 1, 0, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0,
            1, 0, 1, 1, 0, 1, 0, 1, 0, 1, 1, 0, 1, 1, 0, 1,
            1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 0, 0, 1, 0, 0, 1,
            1, 0, 1, 0, 1, 1]
        exact("range_sat_bits", refs["range_sat_bits"],
              "".join(map(str, expected_sat)))
        exact("range_valid_bits", refs["range_valid_bits"],
              "111100001")
        exact("snapshot", refs["snapshot"],
              "app 0.1.0 enabled=1 calls=0 limit=3 "
              "caps=run-app perms= deps=greet@^1.0.0;"
              "greeter 2.0.0 enabled=1 calls=0 limit=3 "
              "caps=greet perms=log deps=;")

        # Outside-developer example.
        exe2 = td / "example"
        run([str(YEVC), "build",
             "examples/graphics_resource_plugin.yev",
             "-o", str(exe2)], cwd=ROOT)
        out2 = run([str(exe2)], cwd=ROOT)
        print(out2)
        for needle in ("cube volume: 8000",
                       "triangles drawn: 6",
                       "cube in frustum: true",
                       "title ar-SA: متجر",
                       "roundtrip ok: true",
                       "load order: greeter,app",
                       "مرحبا إبراهيم",
                       "greeter 1.2.0 enabled=1"):
            assert needle in out2, needle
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
    print("CHECK ENGINES7 PASSED")


if __name__ == "__main__":
    main()
