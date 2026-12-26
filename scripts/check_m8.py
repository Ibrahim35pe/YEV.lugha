#!/usr/bin/env python3
"""M8 engines: std library in YEV (math/text/kv/json) + TCP client."""
import os
import socket
import subprocess
import sys
import tempfile
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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


YEVC = os.path.join(ROOT, "target", "debug", "yevc")
EXPECTED = "1024\n12\n100\ntrue\ntrue\nababab\n3\nyev-lang\n1\nyev\n2026\n"


def main():
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        app = os.path.join(td, "engines")
        subprocess.run(
            [YEVC, "build", os.path.join(ROOT, "tests/engines/main.yev"), "-o", app],
            check=True, capture_output=True, text=True,
        )
        out = subprocess.run([app], capture_output=True, text=True, timeout=10)
        assert out.stdout == EXPECTED, out.stdout
        print("[ok] std math/text/kv/json (written in YEV) produce expected output")

        tcp_src = os.path.join(td, "tcp.yev")
        with open(tcp_src, "w") as f:
            f.write(
                "fn main() -> Int {\n"
                "    let fd: Int = tcp_connect(&\"127.0.0.1\", 18766);\n"
                "    if fd < 0 { return 1; }\n"
                "    tcp_send(fd, &\"ping-yev\");\n"
                "    println(tcp_recv(fd));\n"
                "    tcp_close(fd);\n"
                "    return 0;\n}\n"
            )
        tcp_app = os.path.join(td, "tcp")
        subprocess.run([YEVC, "build", tcp_src, "-o", tcp_app],
                       check=True, capture_output=True, text=True)
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 18766))
        srv.listen(1)

        def serve():
            conn, _ = srv.accept()
            data = conn.recv(4096)
            conn.sendall(b"echo:" + data)
            conn.close()
            srv.close()

        t = threading.Thread(target=serve, daemon=True)
        t.start()
        out = subprocess.run([tcp_app], capture_output=True, text=True, timeout=10)
        t.join(timeout=2)
        assert out.stdout.strip() == "echo:ping-yev", out.stdout + out.stderr
        print("[ok] TCP client connects, sends, receives (localhost echo)")
    print("\nM8 CHECK PASSED (std engines + TCP client; no UI/graphics engine yet)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
