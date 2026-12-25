# Deepen wave 11 — runtime primitives (track 1)

Scope: the wave-10 externally-blocked remainders that were
missing runtime primitives — **UDP, receive/send timeouts,
rename, fsync (file + directory), file locking** — implemented
natively (Stage 0 checker / YIR / codegen / LSP, x86-64 syscall
runtime, x86-64 libc runtime, AArch64 runtime), plus the
`std/kv` crash-atomic rewrite + locking and the
`std/sqlite_write` fsync/lock ordering built on them.

Standard applied: the FULL requirement in both spec documents
plus competitor parity (Go `net`/`os`, Rust `std::net`/`std::fs`
+ `fs2`, Python `socket`/`os`/`fcntl`). Unmet items are split
into **(a) closable here, not yet done** and **(b) externally
blocked**. Nothing in this track is classified complete-in-full:
the primitives below are complete to their declared signatures,
but `yev.net` (20.7), `yev.io` (20.6) and the Storage/Network
engines as a whole remain **PARTIAL** for the reasons enumerated
at the end.

Verification: `scripts/check_deepen11_runtime.py` — **261
checks**: invalid-argument probe on both x86-64 runtimes
(syscall/own-assembler and `--linker=cc` libc), a real Python
UDP loopback peer (binary datagram with embedded NUL, empty
datagram, 40 KB datagram both ways, peer/local ports),
wall-clock timeout bounds (150 ms UDP+TCP, clear restores
blocking), cross-process flock contention in both directions
(Python holds / YEV holds), kv trial against a Python dict
model + contention fail-fast, sqlite journal/WAL commits read
back by Python `sqlite3` (integrity ok) + writer-lock
contention, checker negative tests (arity/type/redefinition),
LSP hover/completion for all 17 builtins, AArch64 emission of
all 17 symbols + clang assembly, and an outside-developer
trial (UDP session client + kv preferences + atomic report
export). Existing suites re-run: `cargo test` 78/78,
`cargo fmt`, `cargo clippy` (2 pre-existing warnings in
untouched files), `check_deepen10_std` (328 REF comparisons),
`check_sqlite_write` (511 YEV scenario checks + 341 Python
external checks), `check_deep`. All passed.

Environment note: this sandbox refuses UDP `sendto()` with an
explicit destination address (`EPERM`) while connected-socket
`send()` works. The check script probes for that: here the
`udp_send_to` data path is reported ENV-BLOCKED (the call
fails cleanly with `false`, verified) and every other UDP
path is verified over connected sockets; on a normal host the
same script verifies `udp_send_to` end to end against the
peer. The implementation is a plain `sendto(2)`; `strace`
shows the correct sockaddr.

## Document requirements (enumeration)

From `YEV_Specification_Draft_0_2_AR.pdf`:

- Ch. 17 engines table: **Network Engine** (HTTP, WebSocket,
  TLS, connection operations), **Storage Engine** (files,
  preferences, encrypted storage, databases), both P1.
- 20.5 `yev.datetime`: `timeout(duration, operation)`, wall
  clock vs monotonic clock separation.
- 20.6 `yev.io`: `readText/readBytes/writeText/writeBytes/
  exists/copy/move/delete/list/createDirectory/watch` with
  `throws` errors.
- 20.7 `yev.net`: types incl. `Socket`, `NetworkError`;
  `resolveHost(name)`, `listen(address)`, `connect(address)`;
  TLS on by default, certificate verification not disableable
  in production settings.
- 20.10 `yev.concurrent` + ch. 13: `withTimeout`, cooperative
  cancellation with checkpoints in long operations, no shared
  mutable state without Actor/Lock/Atomic.
- 20.11 `yev.storage`/`yev.db`: `KeyValueStore`, `SecureStore`,
  `Cache`, `preferences.get/set`, transactions.

From `YEV_Mobile_Extensions_Specification_0_1_AR.pdf`:

- 6.1 Permission Broker: network/storage access goes through
  declared permissions (platform side; see (b)).
- 7.1 Local Database Engine: transactions, migrations,
  indexes, relations, size monitoring.
- 7.2 Secure Storage Engine: ordinary settings, files and
  secrets separated; secrets in platform keystores.
- 7.3 Network Engine: HTTP/HTTPS streaming, WebSocket,
  **request cancellation, timeouts with considered retry /
  backoff / jitter**, TLS + certificate verification by
  default, connectivity as a hint, resumable transfer.

Competitor requirements (parity target): Go
`net.ListenUDP/DialUDP/UDPConn.ReadFromUDP/WriteToUDP/
SetDeadline/SetReadDeadline/SetWriteDeadline/LocalAddr`,
`os.Rename`, `File.Sync`, `syscall.Flock`; Rust
`UdpSocket::{bind,connect,send,send_to,recv,recv_from,
set_read_timeout,local_addr,peer_addr}`, `fs::rename`,
`File::sync_all`, `fs2::FileExt::try_lock_exclusive`; Python
`socket` (SOCK_DGRAM, `settimeout`), `os.rename`, `os.fsync`,
`fcntl.flock`.

## Implemented surface (17 builtins, exact signatures)

Hosts are `"localhost"` or a strict dotted IPv4 literal,
exactly like `tcp_connect` (no DNS, **no IPv6 yet** — see (a)).
String arguments follow the existing builtin convention
(`&String` or `String` both accepted by the checker).

| Builtin | Semantics |
|---|---|
| `udp_bind(port: Int) -> Int` | fd or -1; port 0 = ephemeral; binds `INADDR_ANY`; no `SO_REUSEADDR` (second bind of same port fails, as Rust/Go); port outside 0..65535 → -1 |
| `udp_connect(fd, host, port) -> Bool` | sets default peer + kernel source filter; sends nothing; bad host/port/fd → false |
| `udp_send(fd, data) -> Bool` | one datagram to the connected peer; empty data = zero-length datagram; oversize (>65507) → false, never truncated; unconnected → false |
| `udp_send_to(fd, host, port, data) -> Bool` | one datagram to an explicit peer; same size/empty rules |
| `udp_recv(fd) -> String` | one whole datagram, up to the 65507-byte IPv4 maximum, binary-safe (embedded NUL preserved); `""` on error/timeout; also records the sender |
| `udp_recv_from(fd) -> String` | as `udp_recv`, and records the peer for `udp_peer_host/port` |
| `udp_peer_host(fd) -> String` | dotted IPv4 of the connected peer (`getpeername`) or last sender; `""` when none/invalid |
| `udp_peer_port(fd) -> Int` | peer port, or -1 when none/invalid |
| `udp_close(fd) -> Bool` | closes and drops the recorded peer; double close → false |
| `udp_local_port(fd) -> Int` | bound local port via `getsockname` (works for any socket fd); -1 on error |
| `tcp_set_timeout(fd, timeout_ms) -> Bool` | sets **both** `SO_RCVTIMEO` and `SO_SNDTIMEO`; 0 clears (blocking, kernel convention); negative → false |
| `udp_set_timeout(fd, timeout_ms) -> Bool` | same, for UDP sockets |
| `rename_file(old_path, new_path) -> Bool` | `rename(2)`: atomic replace within one filesystem; cross-filesystem → false (`EXDEV`), no copy fallback |
| `fsync_file(path) -> Bool` | open + `fsync` + close, all must succeed; directories and missing files → false |
| `fsync_dir(path) -> Bool` | `O_DIRECTORY` open + `fsync` + close; regular files/missing → false |
| `file_try_lock(path) -> Int` | exclusive non-blocking `flock` handle (fd) or -1; creates the lock file if needed; directories → -1; held until unlock/process exit |
| `file_unlock(handle) -> Bool` | `LOCK_UN` + close; invalid handle → false |

Implementation notes:

- All three runtimes implement all 17: `runtime/yev_rt_syscall.s`
  and `runtime/yev_rt.s` share one syscall block (the existing
  TCP/file pattern; the libc runtime also gained the
  `yev_rt_free` wrapper the UDP receive buffer needs);
  `runtime/yev_rt_aarch64.s` uses libc sockets/files with
  asm-generic constants (`O_DIRECTORY` 16384 there, not
  x86-64's 65536). AArch64 emission + clang assembly are
  verified; AArch64 execution is (b).
- The peer record is a 4096-slot direct-mapped table
  (fd → addr/port) because the YEV surface returns only the
  payload; connected sockets are answered from `getpeername`
  first and never depend on the table. A slot collision
  (fds 4096 apart) evicts the older record — see (a).
- Timeouts make a blocked `tcp_recv`/`udp_recv` return `""`
  (EAGAIN), indistinguishable from EOF/error — the existing
  recv convention; see (a) for typed errors. `SO_RCVTIMEO`
  also bounds `tcp_accept`. It does **not** bound
  `tcp_connect`'s SYN handshake — see (a).
- `file_try_lock` falls back to a read-only descriptor when
  the lock file exists but is not writable (flock does not
  need write access); the lock is advisory and per open file
  description, so a second lock in the same process also
  contends (verified).
- Checker: arity/type errors are E102, builtins cannot be
  redefined; YIR whitelist + lowering and LSP
  completion/hover/signature help cover all 17.
  `selfhost/*` was not touched (parallel track) — self-host
  parity is a named gap in (a).

## std/kv — crash-atomic + locking (still PARTIAL)

Closed from wave 10's (b) list: crash-atomic compaction/delete
and inter-process locking.

- Every mutator (`kv_put`, `kv_put_many`, `kv_delete`,
  `kv_compact`, `kv_clear`, `kv_pop`, `kv_increment`,
  `kv_put_if_absent`, and the typed puts through `kv_put`)
  takes an exclusive non-blocking flock on `"<path>.lock"` for
  the whole read-modify-write and fails fast
  (`false`/`-1`/`None`) under contention instead of
  interleaving. Readers take no lock.
- Rewrites (delete/compact/clear) are crash-atomic: write
  `"<path>.tmp"`, fsync it, rename over the store, fsync the
  directory. Appends are fsynced (plus directory fsync when
  the append created the file) before success is reported.
  Increment and put-if-absent are now atomic across processes.
- Behaviour changes, declared: a contended writer now fails
  where it previously raced; mutators create the `.lock`
  sidecar; a rewrite replaces the inode, so permissions/
  ownership of a pre-existing store file are not preserved;
  a store in a read-only directory can no longer be appended
  to even if the file itself is writable (the lock file and
  rename need directory write access).

Still unmet for kv (from wave 10, unchanged): (a) persistent
TTL entries, range iteration, enforced key/value size limits,
JSON import/export, O(n²) key dedup, batch append not a
transaction; (b) `SecureStore` keystore adapters (mobile 7.2),
transactions/migrations/indexes belong to `db`.

## std/sqlite_write — fsync ordering + writer lock (still PARTIAL)

Safely-scoped durability/locking only; no format or API change.

- Rollback mode: journal write → fsync journal + directory →
  write database → fsync database → delete journal → fsync
  directory. Recovery fsyncs the restored file before deleting
  the journal. WAL mode: commit frames → fsync WAL (+ directory
  for a fresh WAL); checkpoint fsyncs main file, then the
  truncated WAL and directory; journal-mode switch fsyncs the
  rewritten header. An fsync failure fails the commit by name
  and leaves the journal/WAL state recoverable.
- Every persist / checkpoint / journal-mode change / journal
  recovery runs under an exclusive non-blocking flock on
  `"<path>-yevlock"`; a contended writer fails fast with
  "database is locked by another writer" (opening a database
  whose writer lock is held refuses rather than "recovering" a
  live writer's in-flight journal). This is not SQLite's POSIX
  byte-range locking: a live SQLite connection is still
  detected/refused only via the existing `-shm` rule, and
  there is still no `pwrite` (whole-file rewrites remain).

## Unmet (a) closable here, not yet done

- **IPv6** everywhere (bind/connect/send_to/peer formatting,
  and `tcp_connect`/`tcp_listen`): the surface is IPv4 +
  `localhost` only. Hostname resolution in the primitives
  (spec 20.7 `resolveHost`) is likewise absent; `std/dns` can
  now be wired over UDP + timeout, but that unit is a parallel
  track's file.
- **Deadline shape**: separate read/write timeouts and
  absolute deadlines (Go `SetReadDeadline`), a connect timeout
  (non-blocking connect + poll), a distinct accept timeout,
  and cancellation of a blocked recv from another task
  (mobile 7.3 / ch. 13 checkpoints) — one combined
  receive+send timeout is what exists.
- **UDP options**: broadcast, multicast join/leave,
  `SO_REUSEADDR/REUSEPORT`, send/receive buffer sizes, TTL,
  don't-fragment, disconnect, `MSG_PEEK`, truncation
  detection, scatter/gather and batched `sendmmsg/recvmmsg`.
- **Typed errors**: `Bool`/`-1`/`""` collapse errno (spec
  20.7 `NetworkError`, 20.6 `throws`); a zero-length datagram
  is indistinguishable from timeout/error by payload alone
  (the recorded peer disambiguates); peer-table slot
  collisions can evict a record; the peer table is not
  synchronised for one fd shared across threads.
- **Host parsing divergence**: x86-64 accepts leading-zero
  octets (`010.0.0.1` = 10.0.0.1, matching existing
  `tcp_connect` there) while AArch64 `inet_pton` rejects them;
  harmonising (and deciding the `tcp_connect` legacy) is open.
- **yev.io remainder** (20.6): cross-filesystem move (copy
  fallback), `fdatasync`, preserving mode/owner/xattrs across
  an atomic replace (needs chmod/chown builtins), `list`,
  `createDirectory`, `watch`, `pread/pwrite`, truncate,
  stat/metadata.
- **Locking remainder**: blocking lock and lock-with-timeout,
  shared/read locks, byte-range (OFD) locks, upgrade/downgrade,
  holder diagnostics.
- **Self-host parity**: `selfhost/*` does not know the 17 new
  builtins yet (parallel track owns it; coordinator merges).
- **Typed std surface**: `Socket`/`UdpSocket` types and
  timeout wiring in the http/mqtt/websocket/dns units
  (parallel tracks own those files).

## Unmet (b) externally blocked

- **AArch64/Android execution proof**: emission and clang
  assembly verified here; running it needs a device or
  emulator this environment does not provide.
- **`udp_send_to` data-path proof in this sandbox**:
  explicit-address `sendto` is refused with `EPERM` here
  (connected send works and is fully verified); the check
  script verifies the data path automatically wherever the
  host allows it.
- **Power-loss proof**: fsync ordering is implemented and
  syscall-verified, but proving durability needs a
  crash/power-cut rig, not available here.
- **Other platform runtimes** (iOS/macOS/Windows): no such
  runtime exists in this tree; `flock`/`fsync_dir` semantics
  differ there (e.g. Windows `LockFileEx`, no directory fsync).
- **Permission Broker / keystore integration** (mobile 6.1,
  7.2): Android manifest/permission and platform keystore
  adapters are the android track's/platform's work.

## Classification

- Runtime primitives track: **PARTIAL** (declared 17-builtin
  surface complete and verified as above; full `yev.net` /
  `yev.io` / engine requirements unmet per (a)/(b)).
- `std/kv`: **PARTIAL** (wave-10 (b) crash-atomicity and
  locking closed; remaining items above).
- `std/sqlite_write`: **PARTIAL** (fsync ordering + writer
  lock added; format/API unchanged, prior gaps stand).
- Wave-10 remainders closed by this track: UDP transport
  primitive, receive/send timeout primitive, rename/fsync/
  lock primitives. DNS-over-UDP and timeout wiring in
  `std/dns` are unblocked but belong to that unit's track.
