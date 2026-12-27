//! AArch64 code generation from YIR (M6 Android target).
//! Emits GNU assembly for aarch64-linux-android (bionic libc runtime).
//! Same slot model as x86-64: every value one 8-byte slot, heap values
//! are pointers. Args x0-x7 / d0-d7, return x0 / d0.

use crate::ast::BinOp;
use crate::checker::Type;
use crate::codegen::mangle;
use crate::yir::{Inst, Local, Temp, YirFn, YirModule};

const RUNTIME_ASM: &str = include_str!("../runtime/yev_rt_aarch64.s");

/// Bounded MPMC channel runtime (AArch64), same state layout,
/// ticket-lock/FIFO-queue fairness protocol and futex use as the
/// x86-64 version in codegen.rs. Uses the raw
/// futex syscall (98) so no pthread mutex/cond layout is embedded;
/// works on Linux and Android (bionic) alike.
const CHANNEL_ASM_AARCH64: &str = r#"
    .text
// Ticket lock (same fairness protocol as x86-64 in codegen.rs):
// x0 = channel, lock_next at +0 hands out tickets, lock_serving
// at +88 is the ticket holding the lock. Strict FIFO acquisition;
// waiters spin briefly then futex-wait on lock_serving, unlock
// advances serving and wakes all queued tickets.
yev_chan_lock:
    mov x12, x0
    add x13, x12, 88
.Lchan_lock_fetch:
    ldaxr x9, [x12]
    add x10, x9, 1
    stlxr w11, x10, [x12]
    cbnz w11, .Lchan_lock_fetch
    mov x11, 64
.Lchan_lock_spin:
    ldar x10, [x13]
    cmp x10, x9
    b.eq .Lchan_lock_done
    yield
    subs x11, x11, 1
    b.ne .Lchan_lock_spin
.Lchan_lock_wait:
    ldar x10, [x13]
    cmp x10, x9
    b.eq .Lchan_lock_done
    add x0, x12, 88
    mov x1, 0
    mov w2, w10
    mov x3, 0
    mov x8, 98
    svc 0
    b .Lchan_lock_wait
.Lchan_lock_done:
    ret
yev_chan_unlock:
    ldr x9, [x0, 88]
    add x9, x9, 1
    add x10, x0, 88
    stlr x9, [x10]
    ldr x11, [x0]
    cmp x9, x11
    b.eq .Lchan_unlock_done
    mov x0, x10
    mov x1, 1
    mov x2, 2147483647
    mov x8, 98
    svc 0
.Lchan_unlock_done:
    ret
// futex wait: x0 = address, x1 = expected i32
yev_chan_futex_wait:
    mov x2, x1
    mov x1, 0
    mov x3, 0
    mov x8, 98
    svc 0
    ret
// futex wake: x0 = address, x1 = max waiters
yev_chan_futex_wake:
    mov x2, x1
    mov x1, 1
    mov x8, 98
    svc 0
    ret
// State change tail: x19 = channel, lock held. Bump both
// sequence words, unlock, wake ALL queued senders/receivers on
// each non-empty ticket queue. Preserves x19-x25.
yev_chan_bump_wake:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    mov x9, 0
    ldr x10, [x19, 16]
    cbnz x10, .Lchan_bw_queues
    orr x9, x9, 3
.Lchan_bw_queues:
    ldr x10, [x19, 96]
    ldr x11, [x19, 104]
    cmp x10, x11
    b.eq .Lchan_bw_no_send
    orr x9, x9, 1
.Lchan_bw_no_send:
    ldr x10, [x19, 112]
    ldr x11, [x19, 120]
    cmp x10, x11
    b.eq .Lchan_bw_no_recv
    orr x9, x9, 2
.Lchan_bw_no_recv:
    str x9, [sp, 16]
    ldr x10, [x19, 48]
    add x10, x10, 1
    str x10, [x19, 48]
    ldr x10, [x19, 56]
    add x10, x10, 1
    str x10, [x19, 56]
    mov x0, x19
    bl yev_chan_unlock
    ldr x9, [sp, 16]
    and x10, x9, 1
    cbz x10, .Lchan_bw_skip_send
    add x0, x19, 48
    mov x1, 2147483647
    bl yev_chan_futex_wake
.Lchan_bw_skip_send:
    ldr x9, [sp, 16]
    and x10, x9, 2
    cbz x10, .Lchan_bw_skip_recv
    add x0, x19, 56
    mov x1, 2147483647
    bl yev_chan_futex_wake
.Lchan_bw_skip_recv:
    ldp x29, x30, [sp], 32
    ret
// tagged box: x0 = tag, x1 = payload -> x0 (Option/Result)
yev_chan_box:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    mov x0, 16
    bl yev_rt_alloc_zero
    str x19, [x0]
    str x20, [x0, 8]
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 32
    ret
// channel_new: x0 = capacity -> x0 = channel
    .globl yev_rt_channel_new
yev_rt_channel_new:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    cmp x19, 0
    b.lt .Lchan_bad_cap
    mov x9, 1048576
    cmp x19, x9
    b.gt .Lchan_bad_cap
    lsl x0, x19, 3
    add x0, x0, 136
    bl yev_rt_alloc_zero
    str x19, [x0, 16]
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret
.Lchan_bad_cap:
    adrp x0, .Lchan_bad_cap_msg
    add x0, x0, :lo12:.Lchan_bad_cap_msg
    bl yev_rt_die
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret
    .section .rodata
.Lchan_bad_cap_msg: .asciz "channel capacity must be between 0 and 1048576"
    .text
// send: x0 = channel, x1 = value, x2 = blocking
// x23 state: 0 = no ticket, 1 = rendezvous handoff pending
// (x22 = generation), 2 = queued with ticket in x24. Only the
// head of the send ticket queue may enqueue/hand off; try_send
// fails rather than barging ahead of queued senders.
    .globl yev_rt_channel_send
yev_rt_channel_send:
    mov x2, 1
    b yev_chan_send_common
    .globl yev_rt_channel_try_send
yev_rt_channel_try_send:
    mov x2, 0
    b yev_chan_send_common
    .globl yev_rt_channel_send_float
yev_rt_channel_send_float:
    fmov x1, d0
    mov x2, 1
    b yev_chan_send_common
    .globl yev_rt_channel_try_send_float
yev_rt_channel_try_send_float:
    fmov x1, d0
    mov x2, 0
    b yev_chan_send_common
yev_chan_send_common:
    stp x29, x30, [sp, -80]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    str x24, [sp, 56]
    str x25, [sp, 64]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    mov x23, 0
    mov x0, x19
    bl yev_chan_lock
.Lchan_send_loop:
    cmp x23, 1
    b.eq .Lchan_send_wait_done
    ldr x9, [x19, 8]
    cbnz x9, .Lchan_send_closed
    ldr x9, [x19, 16]
    cbz x9, .Lchan_send_rendezvous
    ldr x9, [x19, 24]
    ldr x10, [x19, 16]
    cmp x9, x10
    b.hs .Lchan_send_full
    cmp x23, 2
    b.eq .Lchan_send_ticket_space
    ldr x9, [x19, 96]
    ldr x10, [x19, 104]
    cmp x9, x10
    b.eq .Lchan_send_enqueue
    cbz x21, .Lchan_send_reject
    b .Lchan_send_queue
.Lchan_send_ticket_space:
    ldr x10, [x19, 104]
    cmp x24, x10
    b.eq .Lchan_send_enqueue
    b .Lchan_send_wait
.Lchan_send_full:
    cbz x21, .Lchan_send_reject
    b .Lchan_send_queue
.Lchan_send_rendezvous:
    ldr x9, [x19, 24]
    cbnz x9, .Lchan_send_rendezvous_full
    cmp x23, 2
    b.eq .Lchan_send_ticket_rendezvous
    ldr x9, [x19, 96]
    ldr x10, [x19, 104]
    cmp x9, x10
    b.eq .Lchan_send_rendezvous_gate
    cbz x21, .Lchan_send_reject
    b .Lchan_send_queue
.Lchan_send_ticket_rendezvous:
    ldr x10, [x19, 104]
    cmp x24, x10
    b.eq .Lchan_send_rendezvous_gate
    b .Lchan_send_wait
.Lchan_send_rendezvous_gate:
    cbnz x21, .Lchan_send_handoff
    ldr x9, [x19, 80]
    cbz x9, .Lchan_send_reject
    b .Lchan_send_handoff
.Lchan_send_rendezvous_full:
    cbz x21, .Lchan_send_reject
    b .Lchan_send_queue
.Lchan_send_handoff:
    cmp x23, 2
    b.ne .Lchan_send_handoff_place
    ldr x9, [x19, 104]
    add x9, x9, 1
    str x9, [x19, 104]
.Lchan_send_handoff_place:
    str x20, [x19, 128]
    mov x9, 1
    str x9, [x19, 24]
    ldr x9, [x19, 64]
    add x9, x9, 1
    str x9, [x19, 64]
    mov x22, x9
    mov x23, 1
    bl yev_chan_bump_wake
    cbz x21, .Lchan_send_ok_box
    mov x0, x19
    bl yev_chan_lock
    b .Lchan_send_loop
.Lchan_send_wait_done:
    ldr x9, [x19, 72]
    cmp x9, x22
    b.hs .Lchan_send_success
    ldr x9, [x19, 8]
    cbnz x9, .Lchan_send_remove
    b .Lchan_send_wait
.Lchan_send_closed:
    cmp x23, 2
    b.ne .Lchan_send_reject
    ldr x10, [x19, 104]
    cmp x24, x10
    b.ne .Lchan_send_wait
    ldr x9, [x19, 104]
    add x9, x9, 1
    str x9, [x19, 104]
    bl yev_chan_bump_wake
    mov x0, 1
    mov x1, x20
    bl yev_chan_box
    b .Lchan_send_ret
.Lchan_send_queue:
    cmp x23, 2
    b.eq .Lchan_send_wait
    ldr x24, [x19, 96]
    add x9, x24, 1
    str x9, [x19, 96]
    mov x23, 2
.Lchan_send_wait:
    ldr x25, [x19, 48]
    mov x0, x19
    bl yev_chan_unlock
    add x0, x19, 48
    mov x1, x25
    bl yev_chan_futex_wait
    mov x0, x19
    bl yev_chan_lock
    b .Lchan_send_loop
.Lchan_send_remove:
    str xzr, [x19, 24]
    str xzr, [x19, 128]
    bl yev_chan_bump_wake
    mov x0, 1
    mov x1, x20
    bl yev_chan_box
    b .Lchan_send_ret
.Lchan_send_success:
    mov x0, x19
    bl yev_chan_unlock
.Lchan_send_ok_box:
    mov x0, 0
    mov x1, 0
    bl yev_chan_box
    b .Lchan_send_ret
.Lchan_send_enqueue:
    cmp x23, 2
    b.ne .Lchan_send_enqueue_place
    ldr x9, [x19, 104]
    add x9, x9, 1
    str x9, [x19, 104]
.Lchan_send_enqueue_place:
    ldr x9, [x19, 40]
    add x10, x19, 128
    str x20, [x10, x9, lsl 3]
    add x9, x9, 1
    ldr x10, [x19, 16]
    cmp x9, x10
    b.lo .Lchan_send_tail_ok
    mov x9, 0
.Lchan_send_tail_ok:
    str x9, [x19, 40]
    ldr x9, [x19, 24]
    add x9, x9, 1
    str x9, [x19, 24]
    bl yev_chan_bump_wake
    mov x0, 0
    mov x1, 0
    bl yev_chan_box
    b .Lchan_send_ret
.Lchan_send_reject:
    mov x0, x19
    bl yev_chan_unlock
    mov x0, 1
    mov x1, x20
    bl yev_chan_box
.Lchan_send_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldr x24, [sp, 56]
    ldr x25, [sp, 64]
    ldp x29, x30, [sp], 80
    ret
// recv: x0 = channel, x2 = blocking
// x21 = ticket, x22 = has ticket. Only the head of the recv
// ticket queue may dequeue; try_recv returns None while
// receivers are queued (Mutex<T> fairness).
    .globl yev_rt_channel_recv
yev_rt_channel_recv:
    mov x2, 1
    b yev_chan_recv_common
    .globl yev_rt_channel_try_recv
yev_rt_channel_try_recv:
    mov x2, 0
    b yev_chan_recv_common
yev_chan_recv_common:
    stp x29, x30, [sp, -80]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    mov x19, x0
    mov x20, x2
    mov x22, 0
    mov x0, x19
    bl yev_chan_lock
.Lchan_recv_loop:
    ldr x9, [x19, 24]
    cbnz x9, .Lchan_recv_have_item
    ldr x9, [x19, 8]
    cbnz x9, .Lchan_recv_closed_empty
    cbz x20, .Lchan_recv_none
    b .Lchan_recv_queue
.Lchan_recv_have_item:
    cbnz x22, .Lchan_recv_ticket_item
    ldr x9, [x19, 112]
    ldr x10, [x19, 120]
    cmp x9, x10
    b.eq .Lchan_recv_dequeue
    cbz x20, .Lchan_recv_none
    b .Lchan_recv_queue
.Lchan_recv_ticket_item:
    ldr x10, [x19, 120]
    cmp x21, x10
    b.eq .Lchan_recv_dequeue
    b .Lchan_recv_wait
.Lchan_recv_closed_empty:
    cbz x22, .Lchan_recv_none
    ldr x10, [x19, 120]
    cmp x21, x10
    b.ne .Lchan_recv_wait
    ldr x9, [x19, 120]
    add x9, x9, 1
    str x9, [x19, 120]
    ldr x9, [x19, 80]
    sub x9, x9, 1
    str x9, [x19, 80]
    bl yev_chan_bump_wake
    mov x0, 0
    mov x1, 0
    bl yev_chan_box
    b .Lchan_recv_ret
.Lchan_recv_queue:
    cbnz x22, .Lchan_recv_wait
    ldr x21, [x19, 112]
    add x9, x21, 1
    str x9, [x19, 112]
    mov x22, 1
    ldr x9, [x19, 80]
    add x9, x9, 1
    str x9, [x19, 80]
.Lchan_recv_wait:
    ldr x23, [x19, 56]
    mov x0, x19
    bl yev_chan_unlock
    add x0, x19, 56
    mov x1, x23
    bl yev_chan_futex_wait
    mov x0, x19
    bl yev_chan_lock
    b .Lchan_recv_loop
.Lchan_recv_dequeue:
    cbz x22, .Lchan_recv_dequeue_place
    ldr x9, [x19, 120]
    add x9, x9, 1
    str x9, [x19, 120]
    ldr x9, [x19, 80]
    sub x9, x9, 1
    str x9, [x19, 80]
.Lchan_recv_dequeue_place:
    ldr x9, [x19, 32]
    add x10, x19, 128
    ldr x20, [x10, x9, lsl 3]
    str xzr, [x10, x9, lsl 3]
    add x9, x9, 1
    ldr x10, [x19, 16]
    cmp x9, x10
    b.lo .Lchan_recv_head_ok
    mov x9, 0
.Lchan_recv_head_ok:
    str x9, [x19, 32]
    ldr x9, [x19, 24]
    sub x9, x9, 1
    str x9, [x19, 24]
    ldr x9, [x19, 16]
    cbnz x9, .Lchan_recv_bump
    ldr x9, [x19, 64]
    str x9, [x19, 72]
.Lchan_recv_bump:
    bl yev_chan_bump_wake
    mov x0, 1
    mov x1, x20
    bl yev_chan_box
    b .Lchan_recv_ret
.Lchan_recv_none:
    mov x0, x19
    bl yev_chan_unlock
    mov x0, 0
    mov x1, 0
    bl yev_chan_box
.Lchan_recv_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldp x29, x30, [sp], 80
    ret
// poll registration: select/recv_cancellable count as receivers
// (no ticket: pollers may abandon the wait; they are subordinate
// to queued blocking receivers and race only with other pollers)
    .globl yev_rt_channel_poll_begin
yev_rt_channel_poll_begin:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    mov x0, x19
    bl yev_chan_lock
    ldr x9, [x19, 80]
    add x9, x9, 1
    str x9, [x19, 80]
    mov x0, x19
    bl yev_chan_unlock
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret
    .globl yev_rt_channel_poll_end
yev_rt_channel_poll_end:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    mov x0, x19
    bl yev_chan_lock
    ldr x9, [x19, 80]
    sub x9, x9, 1
    str x9, [x19, 80]
    mov x0, x19
    bl yev_chan_unlock
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret
// close: x0 = channel -> x0 = 1 iff this call closed it
    .globl yev_rt_channel_close
yev_rt_channel_close:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x0, x19
    bl yev_chan_lock
    ldr x9, [x19, 8]
    cbnz x9, .Lchan_close_already
    mov x9, 1
    str x9, [x19, 8]
    ldr x9, [x19, 48]
    add x9, x9, 1
    str x9, [x19, 48]
    ldr x9, [x19, 56]
    add x9, x9, 1
    str x9, [x19, 56]
    mov x20, 1
    b .Lchan_close_wake
.Lchan_close_already:
    mov x20, 0
.Lchan_close_wake:
    mov x0, x19
    bl yev_chan_unlock
    cbz x20, .Lchan_close_ret
    add x0, x19, 48
    mov x1, 2147483647
    bl yev_chan_futex_wake
    add x0, x19, 56
    mov x1, 2147483647
    bl yev_chan_futex_wake
.Lchan_close_ret:
    mov x0, x20
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 32
    ret
// recover close reply: x0 = recover control. Close the
// in-flight ask reply channel recorded by
// yev_rt_recover_set_reply (closure batch 27-a).
    .globl yev_rt_recover_close_reply
yev_rt_recover_close_reply:
    ldr x9, [x0, 160]
    cbz x9, .Lrecover_close_reply_done
    str xzr, [x0, 160]
    mov x0, x9
    b yev_rt_channel_close
.Lrecover_close_reply_done:
    mov x0, 0
    ret
// field reads under the lock
    .globl yev_rt_channel_is_closed
yev_rt_channel_is_closed:
    mov x1, 8
    b yev_chan_field
    .globl yev_rt_channel_len
yev_rt_channel_len:
    mov x1, 24
    b yev_chan_field
    .globl yev_rt_channel_capacity
yev_rt_channel_capacity:
    mov x1, 16
    b yev_chan_field
yev_chan_field:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    mov x0, x19
    bl yev_chan_lock
    ldr x20, [x19, x20]
    mov x0, x19
    bl yev_chan_unlock
    mov x0, x20
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 32
    ret
"#;

struct Gen<'a> {
    f: &'a YirFn,
    out: String,
    strings: Vec<(String, String)>,
    string_counter: usize,
    div_counter: usize,
    sp_adjust: usize,
}

pub fn emit_asm_aarch64(module: &YirModule) -> String {
    // yev_bss_start/yev_bss_end bound every .bss global
    // for the arena allocator's GC root scan (batch 9).
    let mut out = String::from("    .section .bss\nyev_bss_start:\n    .text\n");
    let mut all_strings = Vec::new();
    for f in &module.fns {
        let mut g = Gen {
            f,
            out: String::new(),
            strings: Vec::new(),
            string_counter: all_strings.len(),
            div_counter: 0,
            sp_adjust: 0,
        };
        g.gen_fn();
        out.push_str(&g.out);
        // Dump the literal pool after every function as
        // a safeguard. Immediates are movz/movk (see
        // load_imm), so nothing here should need a pool
        // entry; `.ltorg` alone cannot save a duplicate
        // `ldr reg, =imm` literal, which the assembler
        // deduplicates file-wide past the +-1MiB fixup
        // range in a large module.
        out.push_str("    .ltorg\n");
        all_strings.extend(g.strings);
    }
    let mut globals: Vec<String> = Vec::new();
    for f in &module.fns {
        for inst in &f.insts {
            let name = match inst {
                Inst::GlobalLoad(_, name, _) | Inst::GlobalStore(name, _) => Some(name),
                _ => None,
            };
            if let Some(name) = name {
                if !globals.contains(name) {
                    globals.push(name.clone());
                }
            }
        }
    }
    if !globals.is_empty() {
        out.push_str("\n    .section .bss\n    .align 3\n");
        for name in &globals {
            out.push_str(&format!("{}: .zero 8\n", mangle(&format!("static${name}"))));
        }
    }
    out.push_str("\n    .section .rodata\n");
    for (label, value) in &all_strings {
        out.push_str(&format!("{label}:\n    .byte "));
        let bytes: Vec<String> = value.bytes().map(|b| b.to_string()).collect();
        if bytes.is_empty() {
            out.push_str("0\n");
        } else {
            out.push_str(&bytes.join(", "));
            out.push('\n');
        }
    }
    out.push('\n');
    let has_main = module.fns.iter().any(|f| f.name == "main");
    if has_main {
        // Rename the user entry; the wrapper below records
        // the entry stack bound for the GC root scan.
        let renamed = out.replacen(
            "    .globl main\nmain:\n",
            "    .globl yev_user_main\nyev_user_main:\n",
            1,
        );
        assert!(
            renamed.contains("yev_user_main:"),
            "aarch64 user main not found for entry wrapper"
        );
        out = renamed;
    }
    out.push_str(RUNTIME_ASM);
    let uses_channels = module.fns.iter().any(|f| {
        f.insts.iter().any(
            |i| matches!(i, Inst::RtCall(_, name, _, _) if name.starts_with("yev_rt_channel_")),
        )
    });
    if uses_channels {
        out.push_str(CHANNEL_ASM_AARCH64);
    }
    if has_main {
        out.push_str(
            "\n    .text\n    .globl main\nmain:\n\
             \x20   stp x29, x30, [sp, -16]!\n\
             \x20   mov x29, sp\n\
             \x20   adrp x9, yev_stack_base\n\
             \x20   add x9, x9, :lo12:yev_stack_base\n\
             \x20   add x10, sp, 16\n\
             \x20   str x10, [x9]\n\
             \x20   bl yev_rt_ignore_sigpipe\n\
             \x20   bl yev_gc_init_main\n\
             \x20   bl yev_user_main\n\
             \x20   ldp x29, x30, [sp], 16\n\
             \x20   ret\n",
        );
    }
    out.push_str("\n    .section .bss\nyev_bss_end:\n    .text\n");
    widen_rt_cond_branches(&out)
}

/// Conditional branches reach only +-1 MiB; in a large module
/// (e.g. the Android app with embedded font data, .text > 1 MiB)
/// `b.<cond> yev_rt_*` to the runtime helpers at the end of the
/// file is out of range for the system linker. Rewrite each as
/// inverted-cond skip over an unconditional `b` (+-128 MiB).
fn widen_rt_cond_branches(asm: &str) -> String {
    fn invert(cond: &str) -> Option<&'static str> {
        Some(match cond {
            "eq" => "ne",
            "ne" => "eq",
            "lt" => "ge",
            "ge" => "lt",
            "le" => "gt",
            "gt" => "le",
            "lo" => "hs",
            "hs" => "lo",
            "ls" => "hi",
            "hi" => "ls",
            "vs" => "vc",
            "vc" => "vs",
            "mi" => "pl",
            "pl" => "mi",
            "cs" => "cc",
            "cc" => "cs",
            _ => return None,
        })
    }
    let mut out = String::with_capacity(asm.len());
    let mut n = 0usize;
    for line in asm.lines() {
        let t = line.trim();
        let widened = (|| {
            if let Some(rest) = t.strip_prefix("b.") {
                let (cond, target) = rest.split_once(' ')?;
                let target = target.trim();
                if target.starts_with("yev_rt_") {
                    return Some(format!(
                        "    b.{} .Lrt_wide_{n}\n    b {target}\n.Lrt_wide_{n}:",
                        invert(cond)?
                    ));
                }
            }
            for (op, inv) in [("cbz", "cbnz"), ("cbnz", "cbz")] {
                if let Some(rest) = t.strip_prefix(op).and_then(|r| r.strip_prefix(' ')) {
                    let (reg, target) = rest.split_once(',')?;
                    let target = target.trim();
                    if target.starts_with("yev_rt_") {
                        return Some(format!(
                            "    {inv} {}, .Lrt_wide_{n}\n    b {target}\n.Lrt_wide_{n}:",
                            reg.trim()
                        ));
                    }
                }
            }
            None
        })();
        match widened {
            Some(w) => {
                out.push_str(&w);
                n += 1;
            }
            None => out.push_str(line),
        }
        out.push('\n');
    }
    out
}

impl<'a> Gen<'a> {
    fn frame(&self) -> usize {
        let slots = self.f.locals.len() + self.f.temp_types.len() + 2;
        (slots * 8 + 16).div_ceil(16) * 16
    }
    /// Byte offset of a slot from sp (positive, scaled-imm friendly).
    fn slot_pos(&self, index: usize) -> usize {
        // sp_adjust compensates the temporary stack-arg area
        // pushed in gen_call (>8 args): slots are addressed
        // from the original sp (closure35 fix).
        self.frame() - 16 - index * 8 + self.sp_adjust
    }
    fn load_slot(&mut self, index: usize, reg: &str) {
        let pos = self.slot_pos(index);
        if pos <= 32760 {
            self.line(format!("ldr {reg}, [sp, {pos}]"));
        } else {
            self.load_imm("x9", pos as u64);
            self.line("add x9, sp, x9");
            self.line(format!("ldr {reg}, [x9]"));
        }
    }
    fn store_slot(&mut self, index: usize, reg: &str) {
        let pos = self.slot_pos(index);
        if pos <= 32760 {
            self.line(format!("str {reg}, [sp, {pos}]"));
        } else {
            self.load_imm("x9", pos as u64);
            self.line("add x9, sp, x9");
            self.line(format!("str {reg}, [x9]"));
        }
    }
    fn load_local(&mut self, l: Local, reg: &str) {
        self.load_slot(l + 1, reg);
    }
    fn store_local(&mut self, l: Local, reg: &str) {
        self.store_slot(l + 1, reg);
    }
    fn temp_ty(&self, t: Temp) -> Type {
        self.f.temp_types.get(&t).cloned().unwrap_or(Type::Int)
    }
    /// Load a full 64-bit immediate. Never emit
    /// `ldr reg, =imm`: its literal-pool fixup only
    /// reaches +-1MiB, and LLVM's assembler deduplicates
    /// identical literals file-wide, placing the single
    /// pool entry at the last use -- so in a large module
    /// (std/storage probe, where codegen's Char bound
    /// 1114111 recurs in the appended runtime) the first
    /// use failed with "fixup value out of range" despite
    /// a `.ltorg` after every function. movz/movk chunks
    /// always assemble and need no pool.
    fn load_imm(&mut self, reg: &str, value: u64) {
        if value == 0 {
            self.line(format!("mov {reg}, 0"));
            return;
        }
        let mut first = true;
        for chunk in 0..4 {
            let part = (value >> (chunk * 16)) & 0xffff;
            if part == 0 && !first {
                continue;
            }
            if first {
                if chunk == 0 {
                    self.line(format!("movz {reg}, {part}"));
                } else {
                    self.line(format!("movz {reg}, {part}, lsl {}", chunk * 16));
                }
                first = false;
            } else {
                self.line(format!("movk {reg}, {part}, lsl {}", chunk * 16));
            }
        }
    }
    fn line(&mut self, s: impl Into<String>) {
        self.out.push_str("    ");
        self.out.push_str(&s.into());
        self.out.push('\n');
    }
    fn load_temp(&mut self, t: Temp, reg: &str) {
        self.load_slot(self.f.locals.len() + t, reg);
    }
    fn store_temp(&mut self, t: Temp, reg: &str) {
        self.store_slot(self.f.locals.len() + t, reg);
    }

    fn gen_fn(&mut self) {
        let name = mangle(&self.f.name);
        self.out.push_str(&format!("    .globl {name}\n{name}:\n"));
        let frame = self.frame();
        if frame <= 4095 {
            self.line(format!("sub sp, sp, {frame}"));
        } else {
            self.load_imm("x9", frame as u64);
            self.line("sub sp, sp, x9");
        }
        self.line("stp x29, x30, [sp]");
        if frame - 16 <= 4095 {
            self.line(format!("add x29, sp, {}", frame - 16));
        } else {
            self.load_imm("x9", (frame - 16) as u64);
            self.line("add x29, sp, x9");
        }
        // incoming args -> param locals
        let mut int_idx = 0;
        let mut float_idx = 0;
        let mut stack_idx = 0;
        for (local, ty) in &self.f.params {
            if *ty == Type::Float {
                if float_idx < 8 {
                    self.store_local(*local, &format!("d{float_idx}"));
                    float_idx += 1;
                } else {
                    self.line(format!("ldr x9, [x29, {}]", 16 + stack_idx * 8));
                    self.store_local(*local, "x9");
                    stack_idx += 1;
                }
            } else if int_idx < 8 {
                self.store_local(*local, &format!("x{int_idx}"));
                int_idx += 1;
            } else {
                self.line(format!("ldr x9, [x29, {}]", 16 + stack_idx * 8));
                self.store_local(*local, "x9");
                stack_idx += 1;
            }
        }
        // Call-depth guard (closure17-e parity with x86-64):
        // after params are stored; the runtime helper
        // clobbers only x9-x12 and x30 is already saved in
        // the frame, so the bl is safe here.
        self.line("bl yev_rt_depth_enter");
        for inst in self.f.insts.clone() {
            self.gen_inst(&inst);
        }
    }

    fn gen_call(
        &mut self,
        target: &str,
        args: &[Temp],
        arg_tys: &[Type],
        result: Temp,
        ret: &Type,
    ) {
        let mut int_count = 0;
        let mut float_count = 0;
        let mut stack_args: Vec<Temp> = Vec::new();
        let mut reg_args: Vec<(Temp, bool, usize)> = Vec::new();
        for (arg, ty) in args.iter().zip(arg_tys.iter()) {
            if *ty == Type::Float {
                if float_count < 8 {
                    reg_args.push((*arg, true, float_count));
                    float_count += 1;
                } else {
                    stack_args.push(*arg);
                }
            } else if int_count < 8 {
                reg_args.push((*arg, false, int_count));
                int_count += 1;
            } else {
                stack_args.push(*arg);
            }
        }
        let stack_bytes = (stack_args.len() * 8).div_ceil(16) * 16;
        if stack_bytes > 0 {
            self.line(format!("sub sp, sp, {stack_bytes}"));
            self.sp_adjust = stack_bytes;
            for (i, arg) in stack_args.iter().enumerate() {
                self.load_temp(*arg, "x9");
                self.line(format!("str x9, [sp, {}]", i * 8));
            }
        }
        for (arg, is_float, idx) in &reg_args {
            if *is_float {
                self.load_temp(*arg, &format!("d{idx}"));
            } else {
                self.load_temp(*arg, &format!("x{idx}"));
            }
        }
        if let Some(reg) = target.strip_prefix("blr ") {
            self.line(format!("blr {reg}"));
        } else {
            self.line(format!("bl {target}"));
        }
        if stack_bytes > 0 {
            self.sp_adjust = 0;
            self.line(format!("add sp, sp, {stack_bytes}"));
        }
        if *ret == Type::Float {
            self.store_temp(result, "d0");
        } else {
            self.store_temp(result, "x0");
        }
    }

    fn gen_inst(&mut self, inst: &Inst) {
        match inst {
            Inst::Label(l) => {
                self.out
                    .push_str(&format!(".L{}_{l}:\n", mangle(&self.f.name)));
            }
            Inst::ConstInt(t, n) => {
                self.load_imm("x0", *n as u64);
                self.store_temp(*t, "x0");
            }
            Inst::ConstBool(t, b) => {
                self.line(format!("mov x0, {}", if *b { 1 } else { 0 }));
                self.store_temp(*t, "x0");
            }
            Inst::ConstFloat(t, n) => {
                self.load_imm("x0", n.to_bits());
                self.store_temp(*t, "x0");
            }
            Inst::ConstFloat32(t, n) => {
                self.load_imm("x0", n.to_bits() as u64);
                self.store_temp(*t, "x0");
            }
            Inst::ConstStr(t, s) => {
                let label = format!(".Lyev_str_{}", self.string_counter);
                self.string_counter += 1;
                self.strings.push((label.clone(), s.clone()));
                self.line(format!("adrp x0, {label}"));
                self.line(format!("add x0, x0, :lo12:{label}"));
                self.load_imm("x1", s.len() as u64);
                self.line("bl yev_rt_string_from");
                self.store_temp(*t, "x0");
            }
            Inst::LoadLocal(t, l) => {
                self.load_local(*l, "x0");
                self.store_temp(*t, "x0");
            }
            Inst::StoreLocal(l, t) => {
                self.load_temp(*t, "x0");
                self.store_local(*l, "x0");
            }
            Inst::AddrLocal(t, l) => {
                let pos = self.slot_pos(l + 1);
                if pos <= 4095 {
                    self.line(format!("add x0, sp, {pos}"));
                } else {
                    self.load_imm("x0", pos as u64);
                    self.line("add x0, sp, x0");
                }
                self.store_temp(*t, "x0");
            }
            Inst::AllocBox(t, slots) => {
                self.load_imm("x0", (slots * 8) as u64);
                self.line("bl yev_rt_alloc_zero");
                self.store_temp(*t, "x0");
            }
            Inst::FieldLoad(t, base, idx, _) => {
                self.load_temp(*base, "x0");
                self.line(format!("ldr x0, [x0, {}]", idx * 8));
                self.store_temp(*t, "x0");
            }
            Inst::FieldStore(base, idx, val) => {
                self.load_temp(*base, "x0");
                self.load_temp(*val, "x1");
                self.line(format!("str x1, [x0, {}]", idx * 8));
            }
            Inst::FieldAddr(t, base, idx) => {
                self.load_temp(*base, "x0");
                if *idx > 0 {
                    self.line(format!("add x0, x0, {}", idx * 8));
                }
                self.store_temp(*t, "x0");
            }
            Inst::Neg(t, a, ty) => {
                if *ty == Type::Float {
                    self.load_temp(*a, "d0");
                    self.line("fneg d0, d0");
                    self.store_temp(*t, "d0");
                } else if *ty == Type::Float32 {
                    self.load_temp(*a, "x0");
                    self.line("fmov s0, w0");
                    self.line("fneg s0, s0");
                    self.line("fmov w0, s0");
                    self.store_temp(*t, "x0");
                } else {
                    self.load_temp(*a, "x0");
                    let (min, _) = ty.int_range().expect("signed integer");
                    self.load_imm("x1", min as u64);
                    self.line("cmp x0, x1");
                    self.line("b.eq yev_rt_overflow");
                    self.line("neg x0, x0");
                    self.store_temp(*t, "x0");
                }
            }
            Inst::Not(t, a) => {
                self.load_temp(*a, "x0");
                self.line("eor x0, x0, 1");
                self.store_temp(*t, "x0");
            }
            Inst::ToFloat(t, a) => {
                self.load_temp(*a, "x0");
                self.line("scvtf d0, x0");
                self.store_temp(*t, "d0");
            }
            Inst::ToInt(t, a) => {
                self.load_temp(*a, "d0");
                self.line("fcvtzs x0, d0");
                self.store_temp(*t, "x0");
            }
            Inst::Bin(t, op, a, b, operand_ty) => self.gen_bin(*t, *op, *a, *b, operand_ty),
            Inst::BinWrap(t, op, a, b, operand_ty) => {
                self.gen_bin_wrap(*t, *op, *a, *b, operand_ty)
            }
            Inst::BinOverflow(t, op, a, b, operand_ty) => {
                self.gen_bin_overflow(*t, *op, *a, *b, operand_ty)
            }
            Inst::Convert(t, a, from, to) => self.gen_convert(*t, *a, from, to),
            Inst::Call(t, name, args, arg_tys, ret) => {
                let target = mangle(name);
                self.gen_call(&target, args, arg_tys, *t, ret);
            }
            Inst::FnAddr(t, name) => {
                self.line(format!("adrp x0, :got:{}", mangle(name)));
                self.line(format!("ldr x0, [x0, :got_lo12:{}]", mangle(name)));
                self.store_temp(*t, "x0");
            }
            Inst::CallIndirect(t, callee, args, arg_tys, ret) => {
                self.load_temp(*callee, "x16");
                self.line("ldr x16, [x16]");
                let mut all_args = vec![*callee];
                all_args.extend(args.iter().copied());
                self.gen_call("blr x16", &all_args, arg_tys, *t, ret);
            }
            Inst::CallPtr(t, callee, args, arg_tys, ret) => {
                self.load_temp(*callee, "x16");
                self.gen_call("blr x16", args, arg_tys, *t, ret);
            }
            Inst::RtCall(t, name, args, ret) => {
                // Same word ABI as x86-64: Float elements/payloads
                // travel as bit patterns in x registers; only the
                // float formatting helpers take a d0 argument and
                // only join_float returns one in d0.
                let float_arg_rt = matches!(
                    *name,
                    "yev_rt_print_float"
                        | "yev_rt_eprint_float"
                        | "yev_rt_float_to_string"
                        | "yev_rt_channel_send_float"
                        | "yev_rt_channel_try_send_float"
                );
                let arg_tys: Vec<Type> = args
                    .iter()
                    .map(|a| {
                        if float_arg_rt && self.temp_ty(*a) == Type::Float {
                            Type::Float
                        } else {
                            Type::Int
                        }
                    })
                    .collect();
                let ret_ty = if *ret == Type::Float && *name != "yev_rt_join_float" {
                    Type::Int
                } else {
                    ret.clone()
                };
                self.gen_call(name, args, &arg_tys, *t, &ret_ty);
            }
            Inst::GlobalLoad(t, name, _) => {
                let label = mangle(&format!("static${name}"));
                self.line(format!("adrp x0, {label}"));
                self.line(format!("add x0, x0, :lo12:{label}"));
                self.line("ldr x0, [x0]");
                self.store_temp(*t, "x0");
            }
            Inst::GlobalStore(name, t) => {
                let label = mangle(&format!("static${name}"));
                self.load_temp(*t, "x0");
                self.line(format!("adrp x1, {label}"));
                self.line(format!("add x1, x1, :lo12:{label}"));
                self.line("str x0, [x1]");
            }
            Inst::DropLocal(l, ty) => {
                self.load_local(*l, "x0");
                let rt = match ty {
                    Type::Str => "yev_rt_drop_string",
                    Type::List(_) | Type::Array(_, _) => "yev_rt_drop_list",
                    _ => "yev_rt_drop_box",
                };
                self.line(format!("bl {rt}"));
            }
            Inst::Br(l) => {
                self.line(format!("b .L{}_{l}", mangle(&self.f.name)));
            }
            Inst::BrCond(c, then_l, else_l) => {
                self.load_temp(*c, "x0");
                self.line(format!("cbnz x0, .L{}_{then_l}", mangle(&self.f.name)));
                self.line(format!("b .L{}_{else_l}", mangle(&self.f.name)));
            }
            Inst::Ret(t, ret_ty) => {
                if let Some(t) = t {
                    if *ret_ty == Type::Float {
                        self.load_temp(*t, "d0");
                    } else {
                        self.load_temp(*t, "x0");
                    }
                } else {
                    self.line("mov x0, 0");
                }
                // Depth guard exit: preserves x0/d0, and the
                // saved x30 is restored right after.
                self.line("bl yev_rt_depth_exit");
                let frame = self.frame();
                self.line("ldp x29, x30, [sp]");
                if frame <= 4095 {
                    self.line(format!("add sp, sp, {frame}"));
                } else {
                    self.load_imm("x9", frame as u64);
                    self.line("add sp, sp, x9");
                }
                self.line("ret");
            }
        }
    }

    fn normalize_int(&mut self, ty: &Type) {
        let bits = ty.int_bits().unwrap_or(64);
        if bits >= 64 {
            return;
        }
        if ty.is_signed_int() {
            self.line(format!("lsl x0, x0, {}", 64 - bits));
            self.line(format!("asr x0, x0, {}", 64 - bits));
        } else if bits == 32 {
            self.line("mov w0, w0");
        } else {
            self.line(format!("and x0, x0, {}", (1i64 << bits) - 1));
        }
    }

    fn check_int_range(&mut self, ty: &Type) {
        let (min, max) = ty.int_range().expect("integer type");
        if ty.is_signed_int() {
            self.load_imm("x2", max as u64);
            self.line("cmp x0, x2");
            self.line("b.gt yev_rt_overflow");
            self.load_imm("x2", min as u64);
            self.line("cmp x0, x2");
            self.line("b.lt yev_rt_overflow");
        } else {
            self.load_imm("x2", max as u64);
            self.line("cmp x0, x2");
            self.line("b.hi yev_rt_overflow");
        }
    }

    fn gen_bin(&mut self, t: Temp, op: BinOp, a: Temp, b: Temp, operand_ty: &Type) {
        let is_cmp = matches!(
            op,
            BinOp::Eq | BinOp::NotEq | BinOp::Lt | BinOp::Le | BinOp::Gt | BinOp::Ge
        );
        if *operand_ty == Type::Float32 {
            self.load_temp(a, "x0");
            self.line("fmov s0, w0");
            self.load_temp(b, "x1");
            self.line("fmov s1, w1");
            match op {
                BinOp::Add => self.line("fadd s0, s0, s1"),
                BinOp::Sub => self.line("fsub s0, s0, s1"),
                BinOp::Mul => self.line("fmul s0, s0, s1"),
                BinOp::Div => self.line("fdiv s0, s0, s1"),
                BinOp::Mod => {
                    self.line("fcvt d0, s0");
                    self.line("fcvt d1, s1");
                    self.line("bl yev_rt_fmod");
                    self.line("fcvt s0, d0");
                }
                _ if is_cmp => {
                    self.line("fcmp s0, s1");
                    let cc = match op {
                        BinOp::Eq => "eq",
                        BinOp::NotEq => "ne",
                        BinOp::Lt => "lo",
                        BinOp::Le => "ls",
                        BinOp::Gt => "gt",
                        _ => "ge",
                    };
                    self.line(format!("cset x0, {cc}"));
                    self.store_temp(t, "x0");
                    return;
                }
                _ => {}
            }
            self.line("fmov w0, s0");
            self.store_temp(t, "x0");
            return;
        }
        if *operand_ty == Type::Float {
            self.load_temp(a, "d0");
            self.load_temp(b, "d1");
            match op {
                BinOp::Add => self.line("fadd d0, d0, d1"),
                BinOp::Sub => self.line("fsub d0, d0, d1"),
                BinOp::Mul => self.line("fmul d0, d0, d1"),
                BinOp::Div => self.line("fdiv d0, d0, d1"),
                BinOp::Mod => self.line("bl yev_rt_fmod"),
                _ if is_cmp => {
                    self.line("fcmp d0, d1");
                    // fcmp unordered (NaN): N=0,Z=0,C=1,V=1, so
                    // lt/le must use unsigned lo/ls to stay false.
                    let cc = match op {
                        BinOp::Eq => "eq",
                        BinOp::NotEq => "ne",
                        BinOp::Lt => "lo",
                        BinOp::Le => "ls",
                        BinOp::Gt => "gt",
                        _ => "ge",
                    };
                    self.line(format!("cset x0, {cc}"));
                    self.store_temp(t, "x0");
                    return;
                }
                _ => {}
            }
            self.store_temp(t, "d0");
            return;
        }
        let bits = operand_ty.int_bits().unwrap_or(64);
        let signed = operand_ty.is_signed_int() || *operand_ty == Type::Char;
        self.load_temp(a, "x0");
        self.load_temp(b, "x1");
        match op {
            BinOp::Add | BinOp::Sub => {
                let mnemonic = if op == BinOp::Add { "add" } else { "sub" };
                if bits == 64 {
                    self.line(format!("{mnemonic}s x0, x0, x1"));
                    if signed {
                        self.line("b.vs yev_rt_overflow");
                    } else if op == BinOp::Add {
                        self.line("b.cs yev_rt_overflow");
                    } else {
                        self.line("b.cc yev_rt_overflow");
                    }
                } else {
                    self.line(format!("{mnemonic} x0, x0, x1"));
                    self.check_int_range(operand_ty);
                }
            }
            BinOp::Mul => {
                if *operand_ty == Type::UInt64 {
                    self.line("mul x2, x0, x1");
                    self.line("umulh x3, x0, x1");
                    self.line("cbnz x3, yev_rt_overflow");
                    self.line("mov x0, x2");
                } else if bits == 64 {
                    self.line("mul x2, x0, x1");
                    self.line("smulh x3, x0, x1");
                    self.line("asr x4, x2, 63");
                    self.line("cmp x3, x4");
                    self.line("b.ne yev_rt_overflow");
                    self.line("mov x0, x2");
                } else {
                    self.line("mul x0, x0, x1");
                    self.check_int_range(operand_ty);
                }
            }
            BinOp::Div | BinOp::Mod => {
                self.line("cbz x1, yev_rt_div_zero");
                if signed {
                    self.div_counter += 1;
                    let ok = format!(".Ldiv_ok_{}_{}", mangle(&self.f.name), self.div_counter);
                    let (min, _) = operand_ty.int_range().unwrap_or((i64::MIN as i128, 0));
                    self.load_imm("x2", min as u64);
                    self.line("cmp x0, x2");
                    self.line(format!("b.ne {ok}"));
                    self.line("cmp x1, -1");
                    self.line("b.eq yev_rt_overflow");
                    self.out.push_str(&format!("{ok}:\n"));
                    if op == BinOp::Div {
                        self.line("sdiv x0, x0, x1");
                    } else {
                        self.line("sdiv x2, x0, x1");
                        self.line("msub x0, x2, x1, x0");
                    }
                } else if op == BinOp::Div {
                    self.line("udiv x0, x0, x1");
                } else {
                    self.line("udiv x2, x0, x1");
                    self.line("msub x0, x2, x1, x0");
                }
            }
            BinOp::And | BinOp::BitAnd => self.line("and x0, x0, x1"),
            BinOp::Or | BinOp::BitOr => self.line("orr x0, x0, x1"),
            BinOp::BitXor => self.line("eor x0, x0, x1"),
            BinOp::Shl | BinOp::Shr => {
                self.line(format!("cmp x1, {bits}"));
                self.line("b.hs yev_rt_shift_overflow");
                if op == BinOp::Shl {
                    self.line("lsl x0, x0, x1");
                    self.normalize_int(operand_ty);
                } else if signed {
                    self.line("asr x0, x0, x1");
                } else {
                    self.line("lsr x0, x0, x1");
                }
            }
            _ if is_cmp => {
                self.line("cmp x0, x1");
                let cc = match (op, signed) {
                    (BinOp::Eq, _) => "eq",
                    (BinOp::NotEq, _) => "ne",
                    (BinOp::Lt, true) => "lt",
                    (BinOp::Le, true) => "le",
                    (BinOp::Gt, true) => "gt",
                    (BinOp::Ge, true) => "ge",
                    (BinOp::Lt, false) => "lo",
                    (BinOp::Le, false) => "ls",
                    (BinOp::Gt, false) => "hi",
                    _ => "hs",
                };
                self.line(format!("cset x0, {cc}"));
            }
            _ => {}
        }
        self.store_temp(t, "x0");
    }

    fn gen_bin_wrap(&mut self, t: Temp, op: BinOp, a: Temp, b: Temp, operand_ty: &Type) {
        self.load_temp(a, "x0");
        self.load_temp(b, "x1");
        let mnemonic = match op {
            BinOp::Add => "add",
            BinOp::Sub => "sub",
            _ => "mul",
        };
        self.line(format!("{mnemonic} x0, x0, x1"));
        self.normalize_int(operand_ty);
        self.store_temp(t, "x0");
    }

    fn gen_bin_overflow(&mut self, t: Temp, op: BinOp, a: Temp, b: Temp, operand_ty: &Type) {
        let bits = operand_ty.int_bits().unwrap_or(64);
        self.load_temp(a, "x0");
        self.load_temp(b, "x1");
        if bits == 64 {
            match op {
                BinOp::Add => {
                    self.line("adds x0, x0, x1");
                    self.line(if operand_ty.is_signed_int() {
                        "cset x0, vs"
                    } else {
                        "cset x0, cs"
                    });
                }
                BinOp::Sub => {
                    self.line("subs x0, x0, x1");
                    self.line(if operand_ty.is_signed_int() {
                        "cset x0, vs"
                    } else {
                        "cset x0, cc"
                    });
                }
                _ => {
                    if operand_ty.is_signed_int() {
                        self.line("mul x2, x0, x1");
                        self.line("smulh x3, x0, x1");
                        self.line("asr x4, x2, 63");
                        self.line("cmp x3, x4");
                    } else {
                        self.line("umulh x3, x0, x1");
                        self.line("cmp x3, 0");
                    }
                    self.line("cset x0, ne");
                }
            }
        } else {
            let mnemonic = match op {
                BinOp::Add => "add",
                BinOp::Sub => "sub",
                _ => "mul",
            };
            self.line(format!("{mnemonic} x0, x0, x1"));
            if operand_ty.is_signed_int() {
                let (min, max) = operand_ty.int_range().expect("integer type");
                self.load_imm("x2", max as u64);
                self.line("cmp x0, x2");
                self.line("cset x2, gt");
                self.load_imm("x3", min as u64);
                self.line("cmp x0, x3");
                self.line("cset x0, lt");
                self.line("orr x0, x0, x2");
            } else {
                let (_, max) = operand_ty.int_range().expect("integer type");
                self.load_imm("x2", max as u64);
                self.line("cmp x0, x2");
                self.line("cset x0, hi");
            }
        }
        self.store_temp(t, "x0");
    }

    fn gen_convert(&mut self, t: Temp, a: Temp, from: &Type, to: &Type) {
        if from == to {
            self.load_temp(a, "x0");
            self.store_temp(t, "x0");
            return;
        }
        if (from.is_integer() || *from == Type::Char) && (to.is_integer() || *to == Type::Char) {
            let (from_min, from_max) = if *from == Type::Char {
                (0, 0x10FFFF)
            } else {
                from.int_range().expect("integer type")
            };
            let (to_min, to_max) = if *to == Type::Char {
                (0, 0x10FFFF)
            } else {
                to.int_range().expect("integer type")
            };
            self.load_temp(a, "x0");
            if from_min < to_min {
                self.load_imm("x1", to_min as u64);
                self.line("cmp x0, x1");
                self.line("b.lt yev_rt_conversion_overflow");
            }
            if from_max > to_max {
                self.load_imm("x1", to_max as u64);
                self.line("cmp x0, x1");
                self.line(if from.is_signed_int() {
                    "b.gt yev_rt_conversion_overflow"
                } else {
                    "b.hi yev_rt_conversion_overflow"
                });
            }
            if *to == Type::Char {
                self.div_counter += 1;
                let ok = format!(".Lconv_char_{}_{}", mangle(&self.f.name), self.div_counter);
                // cmp immediates only encode 0..4095 on
                // AArch64; load the surrogate bounds instead
                // (the immediate form did not assemble).
                self.load_imm("x1", 55296);
                self.line("cmp x0, x1");
                self.line(format!("b.lo {ok}"));
                self.load_imm("x1", 57343);
                self.line("cmp x0, x1");
                self.line("b.ls yev_rt_conversion_overflow");
                self.out.push_str(&format!("{ok}:\n"));
            }
            self.store_temp(t, "x0");
            return;
        }
        if from.is_integer() && to.is_float() {
            self.load_temp(a, "x0");
            let cvt = if from.is_signed_int() {
                "scvtf"
            } else {
                "ucvtf"
            };
            if *to == Type::Float {
                self.line(format!("{cvt} d0, x0"));
                self.store_temp(t, "d0");
            } else {
                self.line(format!("{cvt} s0, x0"));
                self.line("fmov w0, s0");
                self.store_temp(t, "x0");
            }
            return;
        }
        if *from == Type::Float32 && *to == Type::Float {
            self.load_temp(a, "x0");
            self.line("fmov s0, w0");
            self.line("fcvt d0, s0");
            self.store_temp(t, "d0");
            return;
        }
        if *from == Type::Float && *to == Type::Float32 {
            self.load_temp(a, "d0");
            self.line("fcvt s0, d0");
            self.line("fmov w0, s0");
            self.store_temp(t, "x0");
            return;
        }
        if from.is_float() && to.is_integer() {
            if *from == Type::Float32 {
                self.load_temp(a, "x0");
                self.line("fmov s0, w0");
                self.line("fcvt d0, s0");
            } else {
                self.load_temp(a, "d0");
            }
            let (min, max) = to.int_range().expect("integer type");
            let (lower, lower_inclusive) = if *to == Type::Int {
                (min as f64, true)
            } else {
                ((min - 1) as f64, false)
            };
            let upper = (max + 1) as f64;
            self.line("fcmp d0, d0");
            self.line("b.vs yev_rt_conversion_overflow");
            self.load_imm("x1", lower.to_bits());
            self.line("fmov d1, x1");
            self.line("fcmp d0, d1");
            self.line(if lower_inclusive {
                "b.lo yev_rt_conversion_overflow"
            } else {
                "b.ls yev_rt_conversion_overflow"
            });
            self.load_imm("x1", upper.to_bits());
            self.line("fmov d1, x1");
            self.line("fcmp d0, d1");
            self.line("b.hs yev_rt_conversion_overflow");
            if to.is_signed_int() {
                self.line("fcvtzs x0, d0");
            } else {
                self.line("fcvtzu x0, d0");
            }
            self.store_temp(t, "x0");
            return;
        }
        self.load_temp(a, "x0");
        self.store_temp(t, "x0");
    }
}
