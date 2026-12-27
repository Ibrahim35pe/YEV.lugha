# Closure27 track E — Stage 8 remainders

Base `4a0bfea`, branch `closure27-e`. Additions only, no
new std units, no push. Blocked tracks untouched
(`yev.net` runtime UTS #46/DNSSEC,
`yev.device`/`yev.media`). Phone/device proof last.

Stage 8 closable-here remainders: **8 before, 0 after**
this track. That does not close Stage 8 in full: device
sensors/display/input and phone proof remain excluded.
Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.**

Evidence: `scripts/check_closure27_e.py` — **39/39**;
outside trial `examples/closure27_e.yev`.

## Closed here

### 1. Cloud pooled concurrent multiplexing

`std/http2.yev` gains a split client API:
`http2_client_open_request` sends HEADERS/DATA and
returns the stream id without waiting, and
`http2_client_collect_response` collects one stream
while other streams' events stay queued.
`http2_client_request` is open + collect, preserving
sequential behaviour.

Existing `std/cloud.yev` gains
`CloudBatchRequest`, `cloud_batch_request`, and
`cloud_request_batch`. With HTTP/2 and keep-alive on a
pooled h2/h2c connection, every valid stream opens
first and responses are then collected in caller order,
even when the peer answers out of order. Invalid
entries fail by name in their own slot and are never
sent; valid entries still go out together. One pooled
connection is opened/reused once, `last_alpn` records
what carried the batch, and `client.requests` counts
valid entries.

### 2. Live mTLS+h2 proof

The check script runs a raw Python TLS/HTTP2 server
with an OpenSSL-generated CA, a `localhost` server
certificate, and a required client certificate
(`/CN=yev-client27`). ALPN is `h2`; the server records
the verified peer subject, waits until HEADERS for
streams 1, 3, and 5 have all arrived before sending
any response, records the POST DATA payload on stream
3, and answers in reverse stream order. The cloud
batch returns bodies in request order over one pooled
connection. The same batch without a client
certificate fails and returns no stream bodies. A
sequential client cannot satisfy the
all-headers-before-any-response condition.

### 3. Debugger generator methods

Eager generator methods/functions instrument like plain
methods/functions, including trace return values. Lazy
generator producers instrument under the generator's
name: trace enter/exit pair on the producer thread,
debug breakpoint pauses in the producer while the
consumer blocks in `next()`, and `threads`/`stack`
show both threads. Free lazy generators do the same.
Class generator methods trace/debug too; the class
`lazy generator fn` form keeps the parser's eager
List-accumulating body (its return type is `List<T>`,
there is no producer thread), so it instruments like
an eager generator method and its exit carries the
list.

Synthetic marker/wait expressions now get distinct
source columns. Sharing the enclosing function span
for every synthetic literal/call/local corrupted a
lazy-generator producer frame; the same code written
in source with distinct spans ran correctly. Marker
parts are bound to locals and printed piecewise under
the existing event lock.

### 4. Per-thread event identity

New builtin `io_thread_id() -> Int` returns the OS
thread id (gettid): x86-64 syscall runtimes, AArch64
libc `gettid`, checker/LSP/self-host table parity.
Every debugger/trace/coverage marker carries
`tid=<id>`. REPL, trace/profile, and DAP keep
per-thread frame stacks: depth, stepping
(`next`/`finish`), inclusive time, `threads`, DAP
`threadId`, `stackTrace`, and continued/stopped events
are per-thread. Trace JSON events carry `thread_id`.
DAP `threadId: 1` still maps to the main thread for
older clients when no OS thread has id 1.

### 5. `self`/reference-parameter `set`

Debugger parameter classification now distinguishes
write-through references from shadow copies:

- `set self.n …` through `&mut self` and
  `set p.n …` through `p: &mut Struct` write through
  to the caller's object.
- Owned `self` gets a mutable shadow copy; body
  references are rewritten to it, display/set keep the
  name `self`, and `set self.n …` changes execution.
- Scalar/String reference parameters get a shadow copy
  seen by the function body.
- Settable expansion goes through references, plain
  and generic struct/class instances (with type
  substitution), and nested fields, depth-capped.

### 6. Trace method-exit return value

Trace/profile method exits carry the rendered return
value, captured into a String local at each
`return`, tail-expression, and `?`-propagation site
(Result and Option). Early return, normal return,
tail expression, `?` success, `?` propagation, generic
returns, and eager-generator list returns are all
checked. The deferred exit marker borrows the captured
string rather than moving it.

### 7. Generic return-only type parameter

Free functions whose type parameter appears only in
the return type (for example `make<T>() -> List<T>`
and `empty<T>() -> Option<T>`) now wrap like other
generic functions. The wrapper passes its type
parameters explicitly to the renamed original, so
inference from the caller's expected type and explicit
`make::<String>()` both keep working under trace.

### 8. Generic value rendering `<T>`

New builtin `debug_render(value) -> String` borrows its
argument and renders the concrete type known at
monomorphization: scalars, quoted strings, lists/
arrays (first 16 elements, then `,... len=N`),
`Option`, `Result` (Ok tag 0, Err tag 1), tuples,
named structs/classes as `Name{field=value, …}`, and
named enums by variant and payload, depth-capped at
4. Debugger/trace rendering delegates
generic-containing, nested, enum/class/container, and
other fallback values to it, escaped so tabs/newlines
cannot break the marker protocol. Checked output
includes `42`, `"hi"`, `Point{x=3, label="a"}`,
`[1, 2, 3]`, `Some(7)`, `Box(9, "z")`, nested structs,
generic enums, `Ok(3)`, and lists of structs, with no
`<T>` in trace output.

## Remaining tails, honestly named

These are tails inside the closed surfaces above, not
new Stage 8 closable-here items:

- Shared `&self`/`&param` fields stay unsettable; no
  clone-shadow is faked. Scalar/String
  reference-parameter `set` changes execution inside
  the function but cannot write through to the caller's
  variable, matching the language ABI (there is no
  dereference assignment). Inherited class fields may
  not be settable through debugger field expansion,
  although `debug_render` renders the whole object.
- Cloud batch is one attempt round: no retries and no
  redirects (use `cloud_request_full` per request for
  those). Without h2/keep-alive, or after ALPN fallback
  to HTTP/1.1, the batch runs sequentially through
  pooled HTTP/1.1, which has no multiplexing. A body
  larger than the flow-control window can still block
  in the DATA send while pumping; very large bodies
  are not interleaved chunk-by-chunk.
- `debug_render` self-host parity is not implemented;
  `io_thread_id` has self-host table/runtime parity.
  Opaque handles, function values, unresolved type
  parameters, and values beyond the depth cap render
  as `<Type>`; long lists truncate after 16 elements.
- Trace return rendering is captured before user
  defers run; a defer mutating a returned heap object
  afterwards is not reflected in the exit marker.
- AArch64 `io_thread_id` is assemble/runtime code
  only here, not device-run. Device/phone proof stays
  last, and Stage 8 is not claimed fully closed.

## Verification

Sequential:

- `scripts/check_closure27_e.py` — **39/39**.
- `examples/closure27_e.yev` runs as documented:
  concrete generic rendering, return-only generics,
  lazy/eager generator methods, distinct main/worker
  thread ids, cloud batch request shape.
- Relevant regressions: closure15-c **30/31**,
  closure16-c **74/77**, closure17-c **53/55**,
  closure18-stage811 **79/80**, closure19-c **85/87**.
  The debugger/DAP/cloud/trace checks in those scripts
  pass, with expectations updated where closure27-e
  deliberately supersedes them (pooled h2 opens one
  pooled connection; DAP thread ids are OS thread ids;
  method exits carry returns; generic values render
  concretely). Remaining failures are in untouched
  areas: Studio binary absent from this worktree
  (all five scripts), two package checks in
  closure16-c, and one formatter comment check each in
  closure17-c and closure19-c.
- `cargo test --release` — **145 passed**.
- `cargo fmt` applied; `cargo fmt --check` clean.
- Std units still **118**; no new std unit; blocked
  `yev.net`/`yev.device`/`yev.media` files untouched.
