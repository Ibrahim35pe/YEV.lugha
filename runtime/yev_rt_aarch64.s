# YEV runtime (yev_rt_*) — AArch64 Android/Linux, bionic/glibc libc.
# String/List layout per ABI 0: { ptr, len, cap }, 8-byte elements.
    .text

yev_rt_die:
    str x0, [sp, -16]!
    bl yev_rt_recover_panic_cstr
    ldr x0, [sp], 16
yev_rt_die_fatal:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    // closure39-c: optional Android logcat sink. The bridge
    // defines yev_rt_android_log_die; host builds leave the
    // weak symbol NULL and only fprintf(stderr) runs, as
    // before. On Android stderr is invisible, so without
    // this a die/panic left no trace in logcat.
    adrp x9, :got:yev_rt_android_log_die
    ldr x9, [x9, :got_lo12:yev_rt_android_log_die]
    cbz x9, .Ldie_no_android_log
    mov x0, x19
    blr x9
.Ldie_no_android_log:
    mov x2, x19
    adrp x1, .Lfmt_die
    add x1, x1, :lo12:.Lfmt_die
    adrp x0, :got:yev_rt_stderr_var
    ldr x0, [x0, :got_lo12:yev_rt_stderr_var]
    ldr x0, [x0]
    bl fprintf
    mov x0, 101
    bl exit
    .weak yev_rt_android_log_die
    .weak yev_rt_android_log_panic
    .weak yev_rt_android_thread_start

// ---- call-depth guard (closure17-e parity with x86-64) ----
// Deep recursion dies cleanly with exit 101, no segfault.
// Same global counter and 60000 limit as both x86-64
// runtimes (threads share the counter, as there). Clobbers
// only x9-x12, so argument registers x0-x7/d0-d7 and the
// return registers x0/d0 survive; the die path branches
// (never returns). The safepoint call does return, so
// x30 is saved/restored around that bl (closure39-b:
// without it, ret jumped back into the restore sequence).
    .globl yev_rt_depth_enter
yev_rt_depth_enter:
    adrp x9, yev_call_depth
    add x9, x9, :lo12:yev_call_depth
.Ldepth_enter_retry:
    ldaxr x10, [x9]
    add x11, x10, 1
    stlxr w12, x11, [x9]
    cbnz w12, .Ldepth_enter_retry
    movz x12, 60000
    cmp x11, x12
    b.gt .Ldepth_die
    adrp x9, yev_recover_pending
    add x9, x9, :lo12:yev_recover_pending
    ldr x10, [x9]
    cbz x10, .Ldepth_ret
    stp x0, x1, [sp, -80]!
    stp x2, x3, [sp, 16]
    stp x4, x5, [sp, 32]
    stp x6, x7, [sp, 48]
    str x30, [sp, 64]
    bl yev_rt_recover_safepoint
    ldr x30, [sp, 64]
    ldp x6, x7, [sp, 48]
    ldp x4, x5, [sp, 32]
    ldp x2, x3, [sp, 16]
    ldp x0, x1, [sp], 80
.Ldepth_ret:
    ret
.Ldepth_die:
    adrp x0, .Lmsg_stack_overflow
    add x0, x0, :lo12:.Lmsg_stack_overflow
    b yev_rt_die
    .globl yev_rt_depth_exit
yev_rt_depth_exit:
    adrp x9, yev_call_depth
    add x9, x9, :lo12:yev_call_depth
.Ldepth_exit_retry:
    ldaxr x10, [x9]
    sub x11, x10, 1
    stlxr w12, x11, [x9]
    cbnz w12, .Ldepth_exit_retry
    ret
    .section .rodata
.Lmsg_stack_overflow: .asciz "stack overflow (call depth limit)"
    .section .bss
    .align 3
    .globl yev_call_depth
yev_call_depth: .zero 8
    .text
    .align 2

    .text
    .align 2
// ---- actor/supervision recovery (closure batch 27-a) ----
// AArch64 twin of the x86-64 recovery runtime in
// yev_rt.s: same control layout (saved sp at +40, fp at
// +48, callee-saved x19-x28 at +56..+128, return address
// at +144, saved call depth at +152, message at +168/+176),
// same semantics. `yev_rt_recover_arm` returns 0 armed,
// 1 panic recovered, 2 brutal_kill at a safepoint. Panic
// and recoverable die paths longjmp to the innermost armed
// control instead of exiting; OOM/sanitizer stay fatal.
// SIGUSR1 (10, reserved like SIGUSR2 for GC) wakes a
// handler blocked in sleep; safepoints are loop iterations,
// function entries (depth guard) and interrupted sleep.
// Assemble-verified here; device proof is deferred.
    .section .bss
    .align 3
yev_recover_lock_word: .zero 8
yev_recover_pending: .zero 8
yev_recover_handler_ok: .zero 8
yev_recover_registry: .zero 2048
    .section .rodata
.Lrecover_brutal: .asciz "brutal_kill"
.Lrecover_empty: .asciz ""
    .text
    .align 2

yev_recover_lock:
    adrp x9, yev_recover_lock_word
    add x9, x9, :lo12:yev_recover_lock_word
.Lrecover_lock_spin:
    ldaxr x10, [x9]
    cbnz x10, .Lrecover_lock_wait
    mov x10, 1
    stlxr w11, x10, [x9]
    cbnz w11, .Lrecover_lock_spin
    ret
.Lrecover_lock_wait:
    yield
    b .Lrecover_lock_spin
yev_recover_unlock:
    adrp x9, yev_recover_lock_word
    add x9, x9, :lo12:yev_recover_lock_word
    stlr xzr, [x9]
    ret

// x0 = tid -> x0 = entry or 0. Caller holds the lock.
// Clobbers x9, x10.
yev_recover_find:
    adrp x9, yev_recover_registry
    add x9, x9, :lo12:yev_recover_registry
    mov x10, 0
.Lrecover_find_loop:
    cmp x10, 128
    b.hs .Lrecover_find_none
    ldr x11, [x9]
    cmp x11, x0
    b.eq .Lrecover_find_found
    add x9, x9, 16
    add x10, x10, 1
    b .Lrecover_find_loop
.Lrecover_find_none:
    mov x0, 0
    ret
.Lrecover_find_found:
    mov x0, x9
    ret

yev_recover_install:
    adrp x9, yev_recover_handler_ok
    add x9, x9, :lo12:yev_recover_handler_ok
    ldr x10, [x9]
    cbnz x10, .Lrecover_install_done
    stp x29, x30, [sp, -48]!
    mov x29, sp
    adrp x10, yev_recover_sig_handler
    add x10, x10, :lo12:yev_recover_sig_handler
    str x10, [sp, 16]
    mov x10, 67108864
    str x10, [sp, 24]
    adrp x10, yev_recover_sig_restorer
    add x10, x10, :lo12:yev_recover_sig_restorer
    str x10, [sp, 32]
    str xzr, [sp, 40]
    mov x8, 134
    mov x0, 10
    add x1, sp, 16
    mov x2, 0
    mov x3, 8
    svc 0
    adrp x9, yev_recover_handler_ok
    add x9, x9, :lo12:yev_recover_handler_ok
    mov x10, 1
    str x10, [x9]
    ldp x29, x30, [sp], 48
.Lrecover_install_done:
    ret
yev_recover_sig_handler:
    ret
yev_recover_sig_restorer:
    mov x8, 139
    svc 0

// Longjmp: x9 = control, x0 = code.
yev_recover_longjmp:
    ldr x19, [x9, 56]
    ldr x20, [x9, 64]
    ldr x21, [x9, 72]
    ldr x22, [x9, 80]
    ldr x23, [x9, 88]
    ldr x24, [x9, 96]
    ldr x25, [x9, 104]
    ldr x26, [x9, 112]
    ldr x27, [x9, 120]
    ldr x28, [x9, 128]
    ldr x29, [x9, 48]
    ldr x30, [x9, 144]
    ldr x10, [x9, 40]
    mov sp, x10
    ret

// Settle a control being recovered into. x19 = control,
// caller holds the lock. Clobbers x0-x11.
yev_recover_settle_locked:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    mov x9, 3
    str x9, [x19, 8]
    ldr x9, [x19, 24]
    cmp x9, 2
    b.ne .Lrecover_settle_pending_done
    adrp x9, yev_recover_pending
    add x9, x9, :lo12:yev_recover_pending
    ldr x10, [x9]
    sub x10, x10, 1
    str x10, [x9]
    mov x9, 1
    str x9, [x19, 24]
.Lrecover_settle_pending_done:
    ldr x9, [x19, 152]
    adrp x10, yev_call_depth
    add x10, x10, :lo12:yev_call_depth
    str x9, [x10]
    ldr x0, [x19, 16]
    bl yev_recover_find
    cbz x0, .Lrecover_settle_done
    ldr x9, [x0, 8]
.Lrecover_settle_walk:
    cbz x9, .Lrecover_settle_pop
    cmp x9, x19
    b.eq .Lrecover_settle_pop
    mov x10, 4
    str x10, [x9, 8]
    ldr x10, [x9, 24]
    cmp x10, 2
    b.ne .Lrecover_settle_next
    adrp x10, yev_recover_pending
    add x10, x10, :lo12:yev_recover_pending
    ldr x11, [x10]
    sub x11, x11, 1
    str x11, [x10]
    mov x10, 1
    str x10, [x9, 24]
.Lrecover_settle_next:
    ldr x9, [x9, 32]
    b .Lrecover_settle_walk
.Lrecover_settle_pop:
    ldr x9, [x19, 32]
    str x9, [x0, 8]
    cbnz x9, .Lrecover_settle_done
    str xzr, [x0]
.Lrecover_settle_done:
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_recover_new
yev_rt_recover_new:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x0, 320
    bl yev_rt_alloc_zero
    mov x19, x0
    movz x9, 0x5652
    movk x9, 0x5945, lsl 16
    str x9, [x19]
    mov x9, 1
    str x9, [x19, 8]
    mov x0, x19
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_recover_arm
yev_rt_recover_arm:
    // Save callee-saved state into the control first.
    str x19, [x0, 56]
    str x20, [x0, 64]
    str x21, [x0, 72]
    str x22, [x0, 80]
    str x23, [x0, 88]
    str x24, [x0, 96]
    str x25, [x0, 104]
    str x26, [x0, 112]
    str x27, [x0, 120]
    str x28, [x0, 128]
    str x29, [x0, 48]
    str x30, [x0, 144]
    mov x9, sp
    str x9, [x0, 40]
    adrp x9, yev_call_depth
    add x9, x9, :lo12:yev_call_depth
    ldr x9, [x9]
    str x9, [x0, 152]
    mov x19, x0
    movz x9, 0x5652
    movk x9, 0x5945, lsl 16
    ldr x10, [x19]
    cmp x9, x10
    b.ne .Lrecover_arm_bad
    bl yev_recover_lock
    bl yev_recover_install
    mov x8, 178
    svc 0
    mov x20, x0
    str x0, [x19, 16]
    bl yev_recover_find
    cbnz x0, .Lrecover_arm_entry
    mov x0, 0
    bl yev_recover_find
    cbz x0, .Lrecover_arm_full
    str x20, [x0]
.Lrecover_arm_entry:
    ldr x9, [x0, 8]
    cmp x9, x19
    b.eq .Lrecover_arm_bound
    str x9, [x19, 32]
    str x19, [x0, 8]
.Lrecover_arm_bound:
    mov x9, 2
    str x9, [x19, 8]
    ldr x9, [x19, 24]
    cbz x9, .Lrecover_arm_ok
    ldr x9, [x19, 168]
    cbnz x9, .Lrecover_arm_killed
    adrp x9, .Lrecover_brutal
    add x9, x9, :lo12:.Lrecover_brutal
    add x10, x19, 176
    mov x11, 0
.Lrecover_arm_msg:
    cmp x11, 11
    b.hs .Lrecover_arm_msg_done
    ldrb w12, [x9, x11]
    strb w12, [x10, x11]
    add x11, x11, 1
    b .Lrecover_arm_msg
.Lrecover_arm_msg_done:
    mov x9, 11
    str x9, [x19, 168]
.Lrecover_arm_killed:
    bl yev_recover_settle_locked
    bl yev_recover_unlock
    mov x0, 2
    b .Lrecover_arm_ret
.Lrecover_arm_ok:
    bl yev_recover_unlock
    mov x0, 0
    b .Lrecover_arm_ret
.Lrecover_arm_full:
    bl yev_recover_unlock
.Lrecover_arm_bad:
    mov x0, 0
.Lrecover_arm_ret:
    mov x9, x19
    ldr x19, [x9, 56]
    ldr x20, [x9, 64]
    ldr x21, [x9, 72]
    ldr x22, [x9, 80]
    ldr x23, [x9, 88]
    ldr x24, [x9, 96]
    ldr x25, [x9, 104]
    ldr x26, [x9, 112]
    ldr x27, [x9, 120]
    ldr x28, [x9, 128]
    ldr x29, [x9, 48]
    ldr x30, [x9, 144]
    ret

    .globl yev_rt_recover_disarm
yev_rt_recover_disarm:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    cbz x19, .Lrecover_disarm_done
    movz x9, 0x5652
    movk x9, 0x5945, lsl 16
    ldr x10, [x19]
    cmp x9, x10
    b.ne .Lrecover_disarm_done
    bl yev_recover_lock
    ldr x9, [x19, 24]
    cmp x9, 2
    b.ne .Lrecover_disarm_pending_done
    adrp x9, yev_recover_pending
    add x9, x9, :lo12:yev_recover_pending
    ldr x10, [x9]
    sub x10, x10, 1
    str x10, [x9]
    mov x9, 1
    str x9, [x19, 24]
.Lrecover_disarm_pending_done:
    ldr x9, [x19, 8]
    cmp x9, 2
    b.ne .Lrecover_disarm_unlink
    mov x9, 4
    str x9, [x19, 8]
.Lrecover_disarm_unlink:
    ldr x0, [x19, 16]
    cbz x0, .Lrecover_disarm_unlock
    bl yev_recover_find
    cbz x0, .Lrecover_disarm_unlock
    mov x20, x0
    ldr x9, [x20, 8]
    cmp x9, x19
    b.eq .Lrecover_disarm_top
.Lrecover_disarm_walk:
    cbz x9, .Lrecover_disarm_unlock
    ldr x10, [x9, 32]
    cmp x10, x19
    b.eq .Lrecover_disarm_splice
    mov x9, x10
    b .Lrecover_disarm_walk
.Lrecover_disarm_splice:
    ldr x10, [x19, 32]
    str x10, [x9, 32]
    b .Lrecover_disarm_unlock
.Lrecover_disarm_top:
    ldr x9, [x19, 32]
    str x9, [x20, 8]
    cbnz x9, .Lrecover_disarm_unlock
    str xzr, [x20]
.Lrecover_disarm_unlock:
    bl yev_recover_unlock
.Lrecover_disarm_done:
    mov x0, 0
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_recover_kill
yev_rt_recover_kill:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    cbz x19, .Lrecover_kill_no
    movz x9, 0x5652
    movk x9, 0x5945, lsl 16
    ldr x10, [x19]
    cmp x9, x10
    b.ne .Lrecover_kill_no
    bl yev_recover_lock
    bl yev_recover_install
    ldr x9, [x19, 8]
    cmp x9, 1
    b.eq .Lrecover_kill_live
    cmp x9, 2
    b.eq .Lrecover_kill_live
    bl yev_recover_unlock
    b .Lrecover_kill_no
.Lrecover_kill_live:
    ldr x9, [x19, 168]
    cbnz x9, .Lrecover_kill_flag
    adrp x9, .Lrecover_brutal
    add x9, x9, :lo12:.Lrecover_brutal
    add x10, x19, 176
    mov x11, 0
.Lrecover_kill_msg:
    cmp x11, 11
    b.hs .Lrecover_kill_msg_done
    ldrb w12, [x9, x11]
    strb w12, [x10, x11]
    add x11, x11, 1
    b .Lrecover_kill_msg
.Lrecover_kill_msg_done:
    mov x9, 11
    str x9, [x19, 168]
.Lrecover_kill_flag:
    ldr x9, [x19, 24]
    cbnz x9, .Lrecover_kill_signal
    ldr x9, [x19, 8]
    cmp x9, 2
    b.eq .Lrecover_kill_counted
    mov x9, 1
    str x9, [x19, 24]
    b .Lrecover_kill_signal
.Lrecover_kill_counted:
    mov x9, 2
    str x9, [x19, 24]
    adrp x9, yev_recover_pending
    add x9, x9, :lo12:yev_recover_pending
    ldr x10, [x9]
    add x10, x10, 1
    str x10, [x9]
.Lrecover_kill_signal:
    ldr x20, [x19, 16]
    bl yev_recover_unlock
    cbz x20, .Lrecover_kill_yes
    mov x8, 172
    svc 0
    mov x1, x20
    mov x2, 10
    mov x8, 131
    svc 0
.Lrecover_kill_yes:
    mov x0, 1
    b .Lrecover_kill_ret
.Lrecover_kill_no:
    mov x0, 0
.Lrecover_kill_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_recover_message
yev_rt_recover_message:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    cbz x19, .Lrecover_message_empty
    movz x9, 0x5652
    movk x9, 0x5945, lsl 16
    ldr x10, [x19]
    cmp x9, x10
    b.ne .Lrecover_message_empty
    add x0, x19, 176
    ldr x1, [x19, 168]
    bl yev_rt_string_from
    b .Lrecover_message_ret
.Lrecover_message_empty:
    adrp x0, .Lrecover_empty
    add x0, x0, :lo12:.Lrecover_empty
    mov x1, 0
    bl yev_rt_string_from
.Lrecover_message_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_recover_safepoint
yev_rt_recover_safepoint:
    adrp x9, yev_recover_pending
    add x9, x9, :lo12:yev_recover_pending
    ldr x10, [x9]
    cbz x10, .Lrecover_safepoint_done
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x8, 178
    svc 0
    mov x20, x0
    bl yev_recover_lock
    mov x0, x20
    bl yev_recover_find
    cbz x0, .Lrecover_safepoint_none
    ldr x19, [x0, 8]
.Lrecover_safepoint_walk:
    cbz x19, .Lrecover_safepoint_none
    ldr x9, [x19, 24]
    cbnz x9, .Lrecover_safepoint_fire
    ldr x19, [x19, 32]
    b .Lrecover_safepoint_walk
.Lrecover_safepoint_fire:
    bl yev_recover_settle_locked
    bl yev_recover_unlock
    mov x9, x19
    mov x0, 2
    b yev_recover_longjmp
.Lrecover_safepoint_none:
    bl yev_recover_unlock
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 32
.Lrecover_safepoint_done:
    ret

    .globl yev_rt_recover_set_reply
yev_rt_recover_set_reply:
    cbz x0, .Lrecover_set_reply_done
    str x1, [x0, 160]
.Lrecover_set_reply_done:
    mov x0, 0
    ret

// x1 = message bytes, x2 = length. Returns x0 = 0 when
// no control is armed; otherwise longjmps with code 1.
yev_rt_recover_panic_common:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x20, x1
    mov x21, x2
    mov x8, 178
    svc 0
    mov x22, x0
    bl yev_recover_lock
    mov x0, x22
    bl yev_recover_find
    cbz x0, .Lrecover_panic_none
    ldr x19, [x0, 8]
    cbz x19, .Lrecover_panic_none
    cmp x21, 127
    b.ls .Lrecover_panic_len
    mov x21, 127
.Lrecover_panic_len:
    str x21, [x19, 168]
    add x9, x19, 176
    mov x10, 0
.Lrecover_panic_copy:
    cmp x10, x21
    b.hs .Lrecover_panic_copied
    ldrb w11, [x20, x10]
    strb w11, [x9, x10]
    add x10, x10, 1
    b .Lrecover_panic_copy
.Lrecover_panic_copied:
    bl yev_recover_settle_locked
    bl yev_recover_unlock
    mov x9, x19
    mov x0, 1
    b yev_recover_longjmp
.Lrecover_panic_none:
    bl yev_recover_unlock
    mov x0, 0
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 48
    ret

yev_rt_recover_panic_string:
    ldr x1, [x0]
    ldr x2, [x0, 8]
    b yev_rt_recover_panic_common
yev_rt_recover_panic_cstr:
    mov x1, x0
    mov x2, 0
.Lrecover_cstr_len:
    ldrb w9, [x1, x2]
    cbz w9, yev_rt_recover_panic_common
    add x2, x2, 1
    b .Lrecover_cstr_len


// ---- ignore SIGPIPE (closure17-e parity) ----
// Writes to a closed pipe/socket must fail with EPIPE
// (which the write helpers report), not kill the process.
// Raw rt_sigaction (asm-generic 134, sigsetsize 8), the
// same shape as the x86-64 syscall runtime; works under
// bionic and glibc. Preserves x0/x1 (argc/argv).
    .globl yev_rt_ignore_sigpipe
yev_rt_ignore_sigpipe:
    stp x29, x30, [sp, -80]!
    mov x29, sp
    str x0, [sp, 16]
    str x1, [sp, 24]
    mov x9, 1
    str x9, [sp, 32]
    str xzr, [sp, 40]
    str xzr, [sp, 48]
    str xzr, [sp, 56]
    str xzr, [sp, 64]
    mov x0, 13
    add x1, sp, 32
    mov x2, 0
    mov x3, 8
    mov x8, 134
    svc 0
    ldr x0, [sp, 16]
    ldr x1, [sp, 24]
    ldp x29, x30, [sp], 80
    ret

// ---- allocator: bump arena + size-class free bins + GC ----
// Closure batch 9: the same arena allocator as the x86-64
// runtimes (batches 8/9), translated for AArch64. Blocks
// tile each mmap chunk contiguously: header 16 bytes
// before the payload, [size|flags][next_all]; flags bit0
// = GC mark, bit1 = free. Allocation reuses size-class
// free bins (splitting large remainders) before bump
// allocating. After enough churn a conservative
// mark-sweep runs: roots are every registered thread's
// machine stack (spawned threads are stopped with a
// SIGUSR2 handshake that copies their registers and parks
// them on a futex; SIGUSR2 is reserved by the runtime),
// the slot root boxes, and .bss outside the allocator
// internals. The sweep coalesces adjacent free blocks,
// returns page-aligned interiors of large free runs with
// MADV_DONTNEED, resets/releases an empty current chunk,
// and munmaps wholly empty non-current chunks; moving
// compaction is not safe under conservative roots.
// Collection is skipped while a thread is registering,
// with no entry stack, after a fork, or after a handshake
// timeout (then disabled permanently, never a hang).
// Thread slot layout (320 bytes, 128 slots): +0 state
// (0 empty, 2 running, 3 parked, 4 exited, 5 abandoned),
// +8 tid, +16 stack_top, +24 saved_sp, +32 root box,
// +40 park generation, +48 saved x0-x30 and sp.

// Ticket lock around the allocator core (closure batch 13:
// strict FIFO, like the channel lock). yev_gc_mutex hands
// out tickets, yev_gc_mutex_serving holds the lock.
yev_gc_lock:
    adrp x9, yev_gc_mutex
    add x9, x9, :lo12:yev_gc_mutex
    adrp x13, yev_gc_mutex_serving
    add x13, x13, :lo12:yev_gc_mutex_serving
.Lgc_lock_fetch:
    ldaxr x10, [x9]
    add x11, x10, 1
    stlxr w12, x11, [x9]
    cbnz w12, .Lgc_lock_fetch
    mov x11, 64
.Lgc_lock_spin:
    ldar x12, [x13]
    cmp x12, x10
    b.eq .Lgc_lock_done
    yield
    subs x11, x11, 1
    b.ne .Lgc_lock_spin
.Lgc_lock_wait:
    ldar x12, [x13]
    cmp x12, x10
    b.eq .Lgc_lock_done
    mov x0, x13
    mov x1, 0
    mov w2, w12
    mov x3, 0
    mov x8, 98
    svc 0
    b .Lgc_lock_wait
.Lgc_lock_done:
    ret
yev_gc_unlock:
    adrp x9, yev_gc_mutex_serving
    add x9, x9, :lo12:yev_gc_mutex_serving
    ldr x10, [x9]
    add x10, x10, 1
    stlr x10, [x9]
    adrp x11, yev_gc_mutex
    add x11, x11, :lo12:yev_gc_mutex
    ldr x11, [x11]
    cmp x10, x11
    b.eq .Lgc_unlock_done
    mov x0, x9
    mov x1, 1
    mov x2, 2147483647
    mov x8, 98
    svc 0
.Lgc_unlock_done:
    ret

// bin index: x0 = size -> x0 (0..127), clobbers x9
yev_gc_bin_index:
    cmp x0, 1024
    b.hi .Lgc_bi_large
    lsr x0, x0, 4
    sub x0, x0, 1
    ret
.Lgc_bi_large:
    mov x9, x0
    mov x0, 0
.Lgc_bi_loop:
    lsr x9, x9, 1
    add x0, x0, 1
    cmp x9, 1
    b.hi .Lgc_bi_loop
    add x0, x0, 54
    cmp x0, 127
    b.ls .Lgc_bi_done
    mov x0, 127
.Lgc_bi_done:
    ret

// push free block: x0 = header. Preserves x19-x28.
yev_gc_bin_push:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    ldr x0, [x19]
    and x0, x0, -16
    bl yev_gc_bin_index
    adrp x9, yev_gc_bins
    add x9, x9, :lo12:yev_gc_bins
    ldr x10, [x9, x0, lsl 3]
    str x10, [x19, 16]
    str x19, [x9, x0, lsl 3]
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

// mark one root/payload word: x0 = word.
// Preserves x19-x28.
yev_gc_mark_word:
    adrp x9, yev_gc_heap_lo
    ldr x9, [x9, :lo12:yev_gc_heap_lo]
    cmp x0, x9
    b.lo .Lgc_mw_ret
    adrp x9, yev_gc_heap_hi
    ldr x9, [x9, :lo12:yev_gc_heap_hi]
    cmp x0, x9
    b.hs .Lgc_mw_ret
    mov x10, 0
    adrp x11, yev_gc_nchunks
    ldr x11, [x11, :lo12:yev_gc_nchunks]
    adrp x12, yev_gc_chunks
    add x12, x12, :lo12:yev_gc_chunks
.Lgc_mw_chunk:
    cmp x10, x11
    b.hs .Lgc_mw_ret
    lsl x13, x10, 5
    add x13, x12, x13
    ldr x14, [x13]
    cmp x0, x14
    b.lo .Lgc_mw_next
    ldr x15, [x13, 16]
    cmp x0, x15
    b.hs .Lgc_mw_next
    sub x14, x0, x14
    lsr x14, x14, 8
    ldr x15, [x13, 24]
    add x12, x15, x14, lsl 3
    ldr x14, [x12]
    cbz x14, .Lgc_mw_ret
.Lgc_mw_walk:
    ldr x15, [x14]
    and x16, x15, -16
    add x17, x14, x16
    add x17, x17, 16
    cmp x0, x17
    b.lo .Lgc_mw_found
    mov x14, x17
    ldr x17, [x13, 16]
    cmp x14, x17
    b.lo .Lgc_mw_walk
    ret
.Lgc_mw_found:
    tst x15, 3
    b.ne .Lgc_mw_ret
    orr x15, x15, 1
    str x15, [x14]
    adrp x9, yev_gc_mark_len
    ldr x16, [x9, :lo12:yev_gc_mark_len]
    adrp x10, yev_gc_mark_cap
    ldr x17, [x10, :lo12:yev_gc_mark_cap]
    cmp x16, x17
    b.hs .Lgc_mw_grow
    adrp x10, yev_gc_mark_stack
    ldr x17, [x10, :lo12:yev_gc_mark_stack]
    str x14, [x17, x16, lsl 3]
    add x16, x16, 1
    str x16, [x9, :lo12:yev_gc_mark_len]
    ret
.Lgc_mw_grow:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x14
    adrp x9, yev_gc_mark_stack
    ldr x0, [x9, :lo12:yev_gc_mark_stack]
    adrp x9, yev_gc_mark_cap
    ldr x1, [x9, :lo12:yev_gc_mark_cap]
    lsl x1, x1, 3
    lsl x2, x1, 1
    mov x3, 1
    mov x8, 216
    svc 0
    cmn x0, 4095
    b.hs .Lgc_mw_overflow
    adrp x9, yev_gc_mark_stack
    str x0, [x9, :lo12:yev_gc_mark_stack]
    adrp x9, yev_gc_mark_cap
    ldr x10, [x9, :lo12:yev_gc_mark_cap]
    add x10, x10, x10
    str x10, [x9, :lo12:yev_gc_mark_cap]
    adrp x9, yev_gc_mark_len
    ldr x16, [x9, :lo12:yev_gc_mark_len]
    str x19, [x0, x16, lsl 3]
    add x16, x16, 1
    str x16, [x9, :lo12:yev_gc_mark_len]
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 32
    ret
.Lgc_mw_overflow:
    adrp x9, yev_gc_overflow
    mov x10, 1
    str x10, [x9, :lo12:yev_gc_overflow]
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 32
    ret
.Lgc_mw_next:
    add x10, x10, 1
    b .Lgc_mw_chunk
.Lgc_mw_ret:
    ret

// SIGUSR2 stop-the-world handler: x2 = ucontext (regs at
// +176, sp at +424). Copies registers into the slot,
// parks on the state word, self-resumes if its collection
// has ended.
yev_gc_stw_handler:
    adrp x9, yev_gc_collecting
    ldr x9, [x9, :lo12:yev_gc_collecting]
    cbz x9, .Lgc_h_ret
    mov x19, x2
    mov x8, 178
    svc 0
    adrp x9, yev_gc_collector_tid
    ldr x9, [x9, :lo12:yev_gc_collector_tid]
    cmp x0, x9
    b.eq .Lgc_h_ret
    mov x20, x0
    adrp x21, yev_gc_threads
    add x21, x21, :lo12:yev_gc_threads
    mov x22, 0
.Lgc_h_find:
    cmp x22, 128
    b.hs .Lgc_h_ret
    ldr x9, [x21, 8]
    cmp x9, x20
    b.ne .Lgc_h_next
    ldr x9, [x21]
    cmp x9, 2
    b.eq .Lgc_h_found
.Lgc_h_next:
    add x21, x21, 320
    add x22, x22, 1
    b .Lgc_h_find
.Lgc_h_found:
    add x9, x19, 176
    add x10, x21, 48
    mov x11, 0
.Lgc_h_copy:
    cmp x11, 31
    b.hs .Lgc_h_copied
    ldr x12, [x9, x11, lsl 3]
    str x12, [x10, x11, lsl 3]
    add x11, x11, 1
    b .Lgc_h_copy
.Lgc_h_copied:
    ldr x9, [x19, 424]
    str x9, [x21, 24]
    add x10, x21, 48
    str x9, [x10, 248]
.Lgc_h_cas:
    ldaxr x9, [x21]
    cmp x9, 2
    b.ne .Lgc_h_cas_fail
    mov x10, 3
    stlxr w11, x10, [x21]
    cbnz w11, .Lgc_h_cas
    b .Lgc_h_park
.Lgc_h_cas_fail:
    cmp x9, 5
    b.ne .Lgc_h_ret
.Lgc_h_reset:
    ldaxr x9, [x21]
    cmp x9, 5
    b.ne .Lgc_h_ret
    mov x10, 2
    stlxr w11, x10, [x21]
    cbnz w11, .Lgc_h_reset
    ret
.Lgc_h_park:
    sub sp, sp, 32
.Lgc_h_wait:
    ldr x9, [x21]
    cmp x9, 3
    b.ne .Lgc_h_wake
    adrp x9, yev_gc_collecting
    ldr x9, [x9, :lo12:yev_gc_collecting]
    cbz x9, .Lgc_h_self_resume
    adrp x9, yev_gc_collect_gen
    ldr x9, [x9, :lo12:yev_gc_collect_gen]
    ldr x10, [x21, 40]
    cmp x9, x10
    b.ne .Lgc_h_self_resume
    str xzr, [sp]
    movz x9, 0xe100
    movk x9, 0x5f5, lsl 16
    str x9, [sp, 8]
    mov x0, x21
    mov x1, 0
    mov x2, 3
    mov x3, sp
    mov x8, 98
    svc 0
    b .Lgc_h_wait
.Lgc_h_self_resume:
    ldaxr x9, [x21]
    cmp x9, 3
    b.ne .Lgc_h_wake
    mov x10, 2
    stlxr w11, x10, [x21]
    cbnz w11, .Lgc_h_self_resume
.Lgc_h_wake:
    add sp, sp, 32
.Lgc_h_ret:
    ret

yev_gc_stw_restorer:
    mov x8, 139
    svc 0
yev_gc_install_handler:
    adrp x9, yev_gc_handler_ok
    ldr x9, [x9, :lo12:yev_gc_handler_ok]
    cbnz x9, .Lgc_ih_ret
    stp x29, x30, [sp, -64]!
    mov x29, sp
    adrp x9, yev_gc_stw_handler
    add x9, x9, :lo12:yev_gc_stw_handler
    str x9, [sp, 16]
    // SA_SIGINFO|SA_RESTORER|SA_RESTART (closure41): the
    // old flags 0x10000004 lacked SA_RESTORER and the
    // restorer field was NULL, so a parked thread had no
    // rt_sigreturn trampoline to return through on device
    // (x86-64 twin and yev_recover_install both set it).
    movz x9, 4
    movk x9, 0x1400, lsl 16
    str x9, [sp, 24]
    adrp x9, yev_gc_stw_restorer
    add x9, x9, :lo12:yev_gc_stw_restorer
    str x9, [sp, 32]
    str xzr, [sp, 40]
    mov x0, 12
    add x1, sp, 16
    mov x2, 0
    mov x3, 8
    mov x8, 134
    svc 0
    cbnz x0, .Lgc_ih_fail
    mov x8, 172
    svc 0
    adrp x9, yev_gc_pid
    str x0, [x9, :lo12:yev_gc_pid]
    adrp x9, yev_gc_handler_ok
    mov x10, 1
    str x10, [x9, :lo12:yev_gc_handler_ok]
    ldp x29, x30, [sp], 64
    ret
.Lgc_ih_fail:
    adrp x9, yev_gc_disabled
    mov x10, 1
    str x10, [x9, :lo12:yev_gc_disabled]
    ldp x29, x30, [sp], 64
.Lgc_ih_ret:
    ret

// x0 = stack_top, x1 = root, x2 = completes a spawn.
// Caller holds the allocator lock.
yev_gc_register_locked:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    bl yev_gc_install_handler
    mov x8, 178
    svc 0
    mov x22, x0
    // Idempotent per thread (closure38-e): an embedded host
    // (Android bridge) re-registers its main thread on
    // activity recreation. A duplicate slot for one tid
    // would never park (the handler parks the first match),
    // so the collector would time out and disable GC.
    adrp x9, yev_gc_threads
    add x9, x9, :lo12:yev_gc_threads
    mov x10, 0
.Lgc_reg_existing:
    cmp x10, 128
    b.hs .Lgc_reg_scan
    ldr x11, [x9, 8]
    cmp x11, x22
    b.ne .Lgc_reg_existing_next
    ldr x11, [x9]
    cmp x11, 2
    b.eq .Lgc_reg_update
    cmp x11, 3
    b.eq .Lgc_reg_update
    cmp x11, 5
    b.eq .Lgc_reg_use
.Lgc_reg_existing_next:
    add x9, x9, 320
    add x10, x10, 1
    b .Lgc_reg_existing
.Lgc_reg_update:
    str x19, [x9, 16]
    str x20, [x9, 32]
    b .Lgc_reg_done
.Lgc_reg_scan:
    adrp x9, yev_gc_threads
    add x9, x9, :lo12:yev_gc_threads
    mov x10, 0
.Lgc_reg_find:
    cmp x10, 128
    b.hs .Lgc_reg_full
    ldr x11, [x9]
    cbz x11, .Lgc_reg_use
    cmp x11, 4
    b.eq .Lgc_reg_use
    add x9, x9, 320
    add x10, x10, 1
    b .Lgc_reg_find
.Lgc_reg_use:
    str x19, [x9, 16]
    str x20, [x9, 32]
    str xzr, [x9, 24]
    str x22, [x9, 8]
    mov x19, x9
    mov x10, 2
.Lgc_reg_state:
    ldaxr x11, [x19]
    stlxr w12, x10, [x19]
    cbnz w12, .Lgc_reg_state
    b .Lgc_reg_done
.Lgc_reg_full:
    adrp x9, yev_gc_disabled
    mov x10, 1
    str x10, [x9, :lo12:yev_gc_disabled]
.Lgc_reg_done:
    cbz x21, .Lgc_reg_ret
    adrp x9, yev_gc_starting
    add x9, x9, :lo12:yev_gc_starting
.Lgc_reg_dec:
    ldaxr x10, [x9]
    sub x10, x10, 1
    stlxr w11, x10, [x9]
    cbnz w11, .Lgc_reg_dec
.Lgc_reg_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 64
    ret

    .globl yev_gc_init_main
yev_gc_init_main:
    adrp x9, yev_stack_base
    ldr x9, [x9, :lo12:yev_stack_base]
    cbz x9, .Lgc_im_ret
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x9
    bl yev_gc_lock
    mov x0, x19
    mov x1, 0
    mov x2, 0
    bl yev_gc_register_locked
    bl yev_gc_unlock
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
.Lgc_im_ret:
    ret

    .globl yev_gc_spawn_begin
yev_gc_spawn_begin:
    adrp x9, yev_gc_starting
    add x9, x9, :lo12:yev_gc_starting
.Lgc_sb_loop:
    ldaxr x10, [x9]
    add x10, x10, 1
    stlxr w11, x10, [x9]
    cbnz w11, .Lgc_sb_loop
    ret
    .globl yev_gc_spawn_abort
yev_gc_spawn_abort:
    adrp x9, yev_gc_starting
    add x9, x9, :lo12:yev_gc_starting
.Lgc_sa_loop:
    ldaxr x10, [x9]
    sub x10, x10, 1
    stlxr w11, x10, [x9]
    cbnz w11, .Lgc_sa_loop
    ret

    .globl yev_gc_thread_register
yev_gc_thread_register:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    bl yev_gc_lock
    mov x0, x19
    mov x1, x20
    mov x2, 1
    bl yev_gc_register_locked
    bl yev_gc_unlock
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret

    .globl yev_gc_thread_exit
yev_gc_thread_exit:
    mov x8, 178
    svc 0
    mov x9, x0
    adrp x10, yev_gc_threads
    add x10, x10, :lo12:yev_gc_threads
    mov x11, 0
.Lgc_te_find:
    cmp x11, 128
    b.hs .Lgc_te_ret
    ldr x12, [x10, 8]
    cmp x12, x9
    b.ne .Lgc_te_next
    ldr x12, [x10]
    cbz x12, .Lgc_te_next
    cmp x12, 4
    b.eq .Lgc_te_next
.Lgc_te_state:
    ldaxr x12, [x10]
    mov x13, 4
    stlxr w14, x13, [x10]
    cbnz w14, .Lgc_te_state
    ret
.Lgc_te_next:
    add x10, x10, 320
    add x11, x11, 1
    b .Lgc_te_find
.Lgc_te_ret:
    ret

    .globl yev_gc_thread_clear
yev_gc_thread_clear:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    bl yev_gc_lock
    adrp x20, yev_gc_threads
    add x20, x20, :lo12:yev_gc_threads
    mov x21, 0
.Lgc_tc_find:
    cmp x21, 128
    b.hs .Lgc_tc_done
    ldr x9, [x20, 32]
    cmp x9, x19
    b.ne .Lgc_tc_next
    ldr x9, [x20]
    cmp x9, 4
    b.ne .Lgc_tc_next
    str xzr, [x20, 32]
    str xzr, [x20, 8]
    str xzr, [x20]
    b .Lgc_tc_done
.Lgc_tc_next:
    add x20, x20, 320
    add x21, x21, 1
    b .Lgc_tc_find
.Lgc_tc_done:
    bl yev_gc_unlock
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

yev_gc_resume_world:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    adrp x9, yev_gc_collecting
    str xzr, [x9, :lo12:yev_gc_collecting]
    adrp x19, yev_gc_threads
    add x19, x19, :lo12:yev_gc_threads
    mov x20, 0
.Lgc_rw_loop:
    cmp x20, 128
    b.hs .Lgc_rw_done
    ldr x9, [x19]
    cmp x9, 3
    b.ne .Lgc_rw_next
.Lgc_rw_state:
    ldaxr x9, [x19]
    cmp x9, 3
    b.ne .Lgc_rw_next
    mov x10, 2
    stlxr w11, x10, [x19]
    cbnz w11, .Lgc_rw_state
    mov x0, x19
    mov x1, 1
    mov x2, 2147483647
    mov x8, 98
    svc 0
.Lgc_rw_next:
    add x19, x19, 320
    add x20, x20, 1
    b .Lgc_rw_loop
.Lgc_rw_done:
    adrp x9, yev_gc_collector_tid
    str xzr, [x9, :lo12:yev_gc_collector_tid]
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret

// Stop every other registered thread; x0 = 1 when all
// parked/exited, 0 to skip. Caller holds the lock.
yev_gc_stop_world:
    stp x29, x30, [sp, -96]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    adrp x9, yev_gc_starting
    ldr x9, [x9, :lo12:yev_gc_starting]
    cbnz x9, .Lgc_sw_skip
    bl yev_gc_install_handler
    adrp x9, yev_gc_disabled
    ldr x9, [x9, :lo12:yev_gc_disabled]
    cbnz x9, .Lgc_sw_skip
    mov x8, 172
    svc 0
    adrp x9, yev_gc_pid
    ldr x10, [x9, :lo12:yev_gc_pid]
    cmp x0, x10
    b.ne .Lgc_sw_forked
    mov x8, 178
    svc 0
    mov x19, x0
    adrp x9, yev_gc_collector_tid
    str x0, [x9, :lo12:yev_gc_collector_tid]
    adrp x9, yev_gc_collect_gen
    add x9, x9, :lo12:yev_gc_collect_gen
.Lgc_sw_gen:
    ldaxr x10, [x9]
    add x10, x10, 1
    stlxr w11, x10, [x9]
    cbnz w11, .Lgc_sw_gen
    adrp x9, yev_gc_collecting
    mov x10, 1
    str x10, [x9, :lo12:yev_gc_collecting]
    adrp x20, yev_gc_threads
    add x20, x20, :lo12:yev_gc_threads
    mov x21, 0
.Lgc_sw_signal:
    cmp x21, 128
    b.hs .Lgc_sw_wait_init
    ldr x9, [x20]
    cmp x9, 2
    b.ne .Lgc_sw_signal_next
    ldr x9, [x20, 8]
    cmp x9, x19
    b.eq .Lgc_sw_signal_next
    adrp x10, yev_gc_collect_gen
    ldr x10, [x10, :lo12:yev_gc_collect_gen]
    str x10, [x20, 40]
    adrp x0, yev_gc_pid
    ldr x0, [x0, :lo12:yev_gc_pid]
    ldr x1, [x20, 8]
    mov x2, 12
    mov x8, 131
    svc 0
    cmn x0, 3
    b.ne .Lgc_sw_signal_next
.Lgc_sw_dead:
    ldaxr x9, [x20]
    mov x10, 4
    stlxr w11, x10, [x20]
    cbnz w11, .Lgc_sw_dead
.Lgc_sw_signal_next:
    add x20, x20, 320
    add x21, x21, 1
    b .Lgc_sw_signal
.Lgc_sw_wait_init:
    mov x0, 1
    add x1, sp, 56
    mov x8, 113
    svc 0
    mov x22, 0
.Lgc_sw_wait:
    adrp x20, yev_gc_threads
    add x20, x20, :lo12:yev_gc_threads
    mov x21, 0
    mov x23, 0
.Lgc_sw_scan:
    cmp x21, 128
    b.hs .Lgc_sw_scan_done
    ldr x9, [x20]
    cmp x9, 2
    b.ne .Lgc_sw_scan_next
    ldr x9, [x20, 8]
    cmp x9, x19
    b.eq .Lgc_sw_scan_next
    mov x23, 1
.Lgc_sw_scan_next:
    add x20, x20, 320
    add x21, x21, 1
    b .Lgc_sw_scan
.Lgc_sw_scan_done:
    cbz x23, .Lgc_sw_ok
    add x22, x22, 1
    cmp x22, 1024
    b.lo .Lgc_sw_yield
    mov x22, 0
    mov x0, 1
    add x1, sp, 72
    mov x8, 113
    svc 0
    ldr x9, [sp, 72]
    ldr x10, [sp, 56]
    sub x9, x9, x10
    cmp x9, 5
    b.hi .Lgc_sw_timeout
    b.lo .Lgc_sw_yield
    ldr x9, [sp, 80]
    ldr x10, [sp, 64]
    cmp x9, x10
    b.hs .Lgc_sw_timeout
.Lgc_sw_yield:
    mov x8, 124
    svc 0
    b .Lgc_sw_wait
.Lgc_sw_ok:
    mov x0, 1
    b .Lgc_sw_ret
.Lgc_sw_timeout:
    adrp x20, yev_gc_threads
    add x20, x20, :lo12:yev_gc_threads
    mov x21, 0
.Lgc_sw_abandon:
    cmp x21, 128
    b.hs .Lgc_sw_abandoned
    ldr x9, [x20, 8]
    cmp x9, x19
    b.eq .Lgc_sw_abandon_next
.Lgc_sw_abandon_cas:
    ldaxr x9, [x20]
    cmp x9, 2
    b.ne .Lgc_sw_abandon_next
    mov x10, 5
    stlxr w11, x10, [x20]
    cbnz w11, .Lgc_sw_abandon_cas
.Lgc_sw_abandon_next:
    add x20, x20, 320
    add x21, x21, 1
    b .Lgc_sw_abandon
.Lgc_sw_abandoned:
    adrp x9, yev_gc_disabled
    mov x10, 1
    str x10, [x9, :lo12:yev_gc_disabled]
    bl yev_gc_resume_world
    mov x0, 0
    b .Lgc_sw_ret
.Lgc_sw_forked:
    adrp x9, yev_gc_disabled
    mov x10, 1
    str x10, [x9, :lo12:yev_gc_disabled]
.Lgc_sw_skip:
    mov x0, 0
.Lgc_sw_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldp x29, x30, [sp], 96
    ret

// Flush free run [x0, x1) into its bin, link into the
// rebuilt all list (x2 head -> x0 new head), release its
// page-aligned interior when large. Preserves x19-x28.
yev_gc_flush_free:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    sub x9, x20, x19
    sub x9, x9, 16
    orr x9, x9, 2
    str x9, [x19]
    str x21, [x19, 8]
    mov x0, x19
    bl yev_gc_bin_push
    add x9, x19, 24
    add x9, x9, 4095
    and x9, x9, -4096
    and x10, x20, -4096
    sub x10, x10, x9
    mov x11, 65536
    cmp x10, x11
    b.lo .Lgc_ff_done
    mov x0, x9
    mov x1, x10
    mov x2, 4
    mov x8, 233
    svc 0
.Lgc_ff_done:
    mov x0, x19
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

// Conservative mark-sweep. Caller holds the lock.
// Preserves x19-x28 and never touches x18 (the Android
// platform/shadow-call-stack register; closure39-b).
yev_gc_collect:
    adrp x9, yev_gc_disabled
    ldr x9, [x9, :lo12:yev_gc_disabled]
    cbnz x9, .Lgc_ret0
    stp x29, x30, [sp, -176]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    str x24, [sp, 56]
    // locals at sp+64.. : +0 idx, +8 chunk, +16 base,
    // +24 used, +32 p, +40 free_run, +48 dirty,
    // +56 any_live, +64 is_current, +72 live_total,
    // +80 all_new, +88 own_top, +96 scratch
    mov x8, 178
    svc 0
    mov x19, x0
    adrp x9, yev_stack_base
    ldr x9, [x9, :lo12:yev_stack_base]
    str x9, [sp, 152]
    adrp x20, yev_gc_threads
    add x20, x20, :lo12:yev_gc_threads
    mov x21, 0
.Lgc_own_find:
    cmp x21, 128
    b.hs .Lgc_own_done
    ldr x9, [x20, 8]
    cmp x9, x19
    b.ne .Lgc_own_next
    ldr x9, [x20]
    cmp x9, 2
    b.ne .Lgc_own_next
    ldr x9, [x20, 16]
    str x9, [sp, 152]
    b .Lgc_own_done
.Lgc_own_next:
    add x20, x20, 320
    add x21, x21, 1
    b .Lgc_own_find
.Lgc_own_done:
    ldr x9, [sp, 152]
    cbz x9, .Lgc_skip
    adrp x9, yev_gc_mark_stack
    ldr x9, [x9, :lo12:yev_gc_mark_stack]
    cbnz x9, .Lgc_have_stack
    mov x0, 0
    mov x1, 16777216
    mov x2, 3
    mov x3, 34
    mov x4, -1
    mov x5, 0
    mov x8, 222
    svc 0
    cmn x0, 4095
    b.hs .Lgc_no_stack
    adrp x9, yev_gc_mark_stack
    str x0, [x9, :lo12:yev_gc_mark_stack]
    adrp x9, yev_gc_mark_cap
    mov x10, 2097152
    str x10, [x9, :lo12:yev_gc_mark_cap]
.Lgc_have_stack:
    bl yev_gc_stop_world
    cbz x0, .Lgc_skip
    // closure42: validate every stack-scan bound before
    // trusting it. A parked thread interrupted on an
    // alternate signal stack (ART fault/suspend handlers)
    // has saved_sp in a small separate mapping far from
    // its registered stack_top; scanning saved_sp..top
    // blindly walks unmapped memory and SIGSEGVs the
    // collector with the world stopped. Same for a bogus
    // own top. Any implausible bound (zero, sp >= top, or
    // span over 32 MiB: real stacks here are 8 MiB) aborts
    // this collection cycle instead: resume the world and
    // skip the sweep, since roots might be missed.
    add x20, sp, 176
    ldr x21, [sp, 152]
    cmp x20, x21
    b.hs .Lgc_bad_bounds
    sub x9, x21, x20
    mov x10, 1
    lsl x10, x10, 25
    cmp x9, x10
    b.hi .Lgc_bad_bounds
    adrp x19, yev_gc_threads
    add x19, x19, :lo12:yev_gc_threads
    mov x22, 0
.Lgc_val_loop:
    cmp x22, 128
    b.hs .Lgc_val_ok
    ldr x9, [x19]
    cmp x9, 3
    b.ne .Lgc_val_next
    ldr x20, [x19, 24]
    ldr x21, [x19, 16]
    cbz x20, .Lgc_bad_bounds
    cmp x20, x21
    b.hs .Lgc_bad_bounds
    sub x9, x21, x20
    mov x10, 1
    lsl x10, x10, 25
    cmp x9, x10
    b.hi .Lgc_bad_bounds
.Lgc_val_next:
    add x19, x19, 320
    add x22, x22, 1
    b .Lgc_val_loop
.Lgc_bad_bounds:
    bl yev_gc_resume_world
    b .Lgc_skip
.Lgc_val_ok:
    adrp x9, yev_gc_mark_len
    str xzr, [x9, :lo12:yev_gc_mark_len]
    adrp x9, yev_gc_overflow
    str xzr, [x9, :lo12:yev_gc_overflow]
    add x20, sp, 176
    ldr x21, [sp, 152]
.Lgc_scan_stack:
    cmp x20, x21
    b.hs .Lgc_scan_threads
    ldr x0, [x20]
    bl yev_gc_mark_word
    add x20, x20, 8
    b .Lgc_scan_stack
.Lgc_scan_threads:
    adrp x19, yev_gc_threads
    add x19, x19, :lo12:yev_gc_threads
    mov x22, 0
.Lgc_st_loop:
    cmp x22, 128
    b.hs .Lgc_scan_bss1
    ldr x9, [x19]
    cbz x9, .Lgc_st_next
    ldr x0, [x19, 32]
    bl yev_gc_mark_word
    ldr x9, [x19]
    cmp x9, 3
    b.ne .Lgc_st_next
    add x20, x19, 48
    add x21, x19, 304
.Lgc_st_regs:
    cmp x20, x21
    b.hs .Lgc_st_stack_init
    ldr x0, [x20]
    bl yev_gc_mark_word
    add x20, x20, 8
    b .Lgc_st_regs
.Lgc_st_stack_init:
    ldr x20, [x19, 24]
    and x20, x20, -8
    ldr x21, [x19, 16]
.Lgc_st_stack:
    cmp x20, x21
    b.hs .Lgc_st_next
    ldr x0, [x20]
    bl yev_gc_mark_word
    add x20, x20, 8
    b .Lgc_st_stack
.Lgc_st_next:
    add x19, x19, 320
    add x22, x22, 1
    b .Lgc_st_loop
.Lgc_scan_bss1:
    adrp x20, yev_bss_start
    add x20, x20, :lo12:yev_bss_start
    adrp x21, yev_gc_internal_start
    add x21, x21, :lo12:yev_gc_internal_start
.Lgc_scan_bss1_loop:
    cmp x20, x21
    b.hs .Lgc_scan_bss2
    ldr x0, [x20]
    bl yev_gc_mark_word
    add x20, x20, 8
    b .Lgc_scan_bss1_loop
.Lgc_scan_bss2:
    adrp x20, yev_gc_internal_end
    add x20, x20, :lo12:yev_gc_internal_end
    adrp x21, yev_bss_end
    add x21, x21, :lo12:yev_bss_end
.Lgc_scan_bss2_loop:
    cmp x20, x21
    b.hs .Lgc_drain
    ldr x0, [x20]
    bl yev_gc_mark_word
    add x20, x20, 8
    b .Lgc_scan_bss2_loop
.Lgc_drain:
    adrp x9, yev_gc_mark_len
    ldr x9, [x9, :lo12:yev_gc_mark_len]
    cbz x9, .Lgc_overflow_check
    sub x9, x9, 1
    adrp x10, yev_gc_mark_len
    str x9, [x10, :lo12:yev_gc_mark_len]
    adrp x10, yev_gc_mark_stack
    ldr x10, [x10, :lo12:yev_gc_mark_stack]
    ldr x20, [x10, x9, lsl 3]
    ldr x9, [x20]
    and x9, x9, -16
    add x21, x20, x9
    add x21, x21, 16
    add x20, x20, 16
.Lgc_drain_loop:
    cmp x20, x21
    b.hs .Lgc_drain
    ldr x0, [x20]
    bl yev_gc_mark_word
    add x20, x20, 8
    b .Lgc_drain_loop
.Lgc_overflow_check:
    adrp x9, yev_gc_overflow
    ldr x9, [x9, :lo12:yev_gc_overflow]
    cbz x9, .Lgc_sweep
    adrp x9, yev_gc_overflow
    str xzr, [x9, :lo12:yev_gc_overflow]
    adrp x20, yev_heap_all
    ldr x20, [x20, :lo12:yev_heap_all]
.Lgc_rescan:
    cbz x20, .Lgc_drain
    ldr x19, [x20, 8]
    ldr x9, [x20]
    tst x9, 1
    b.eq .Lgc_rescan_next
    and x9, x9, -16
    add x21, x20, x9
    add x21, x21, 16
    add x20, x20, 16
.Lgc_rescan_loop:
    cmp x20, x21
    b.hs .Lgc_rescan_next
    ldr x0, [x20]
    bl yev_gc_mark_word
    add x20, x20, 8
    b .Lgc_rescan_loop
.Lgc_rescan_next:
    mov x20, x19
    b .Lgc_rescan
.Lgc_sweep:
    adrp x20, yev_gc_bins
    add x20, x20, :lo12:yev_gc_bins
    mov x9, 0
.Lgc_clear_bins:
    cmp x9, 128
    b.hs .Lgc_sweep_init
    str xzr, [x20, x9, lsl 3]
    add x9, x9, 1
    b .Lgc_clear_bins
.Lgc_sweep_init:
    str xzr, [sp, 64]
    str xzr, [sp, 136]
    str xzr, [sp, 144]
.Lgc_chunk_loop:
    ldr x9, [sp, 64]
    adrp x10, yev_gc_nchunks
    ldr x10, [x10, :lo12:yev_gc_nchunks]
    cmp x9, x10
    b.hs .Lgc_sweep_done
    adrp x11, yev_gc_chunks
    add x11, x11, :lo12:yev_gc_chunks
    lsl x9, x9, 5
    add x11, x11, x9
    str x11, [sp, 72]
    ldr x9, [x11]
    str x9, [sp, 80]
    ldr x9, [x11, 16]
    str x9, [sp, 88]
    str xzr, [sp, 120]
    ldr x9, [sp, 80]
    str x9, [sp, 96]
.Lgc_prescan:
    ldr x9, [sp, 96]
    ldr x10, [sp, 88]
    cmp x9, x10
    b.hs .Lgc_prescan_done
    ldr x11, [x9]
    tst x11, 1
    b.eq .Lgc_prescan_next
    mov x12, 1
    str x12, [sp, 120]
.Lgc_prescan_next:
    and x11, x11, -16
    add x9, x9, x11
    add x9, x9, 16
    str x9, [sp, 96]
    b .Lgc_prescan
.Lgc_prescan_done:
    str xzr, [sp, 128]
    ldr x9, [sp, 72]
    adrp x10, yev_gc_cur_chunk
    ldr x10, [x10, :lo12:yev_gc_cur_chunk]
    cmp x9, x10
    b.ne .Lgc_chunk_empty_check
    mov x9, 1
    str x9, [sp, 128]
.Lgc_chunk_empty_check:
    ldr x9, [sp, 120]
    cbnz x9, .Lgc_chunk_walk_init
    ldr x9, [sp, 88]
    ldr x10, [sp, 80]
    cmp x9, x10
    b.eq .Lgc_chunk_next
    ldr x9, [sp, 128]
    cbz x9, .Lgc_chunk_munmap
    ldr x9, [sp, 88]
    ldr x10, [sp, 80]
    sub x9, x9, x10
    mov x11, 16777216
    cmp x9, x11
    b.lo .Lgc_chunk_walk_init
    ldr x9, [sp, 80]
    adrp x10, yev_heap_cur
    str x9, [x10, :lo12:yev_heap_cur]
    ldr x11, [sp, 72]
    str x9, [x11, 16]
    ldr x9, [sp, 88]
    ldr x10, [sp, 80]
    sub x9, x9, x10
    lsr x9, x9, 8
    ldr x11, [sp, 72]
    ldr x11, [x11, 24]
    mov x12, 0
.Lgc_chunk_reset_granule:
    cmp x12, x9
    b.hi .Lgc_chunk_reset_madvise
    str xzr, [x11, x12, lsl 3]
    add x12, x12, 1
    b .Lgc_chunk_reset_granule
.Lgc_chunk_reset_madvise:
    ldr x11, [sp, 72]
    ldr x1, [x11, 8]
    ldr x0, [x11]
    sub x1, x1, x0
    mov x2, 4
    mov x8, 233
    svc 0
    b .Lgc_chunk_next
.Lgc_chunk_munmap:
    ldr x11, [sp, 72]
    ldr x1, [x11, 8]
    ldr x0, [x11]
    sub x1, x1, x0
    str x1, [sp, 160]
    mov x8, 215
    svc 0
    ldr x11, [sp, 72]
    ldr x0, [x11, 24]
    ldr x1, [sp, 160]
    lsr x1, x1, 5
    mov x8, 215
    svc 0
    adrp x9, yev_gc_nchunks
    ldr x10, [x9, :lo12:yev_gc_nchunks]
    sub x10, x10, 1
    str x10, [x9, :lo12:yev_gc_nchunks]
    ldr x19, [sp, 64]
.Lgc_chunk_shift:
    adrp x9, yev_gc_nchunks
    ldr x9, [x9, :lo12:yev_gc_nchunks]
    cmp x19, x9
    b.hs .Lgc_chunk_loop
    adrp x11, yev_gc_chunks
    add x11, x11, :lo12:yev_gc_chunks
    lsl x12, x19, 5
    add x11, x11, x12
    add x12, x11, 32
    ldr x13, [x12]
    str x13, [x11]
    ldr x13, [x12, 8]
    str x13, [x11, 8]
    ldr x13, [x12, 16]
    str x13, [x11, 16]
    ldr x13, [x12, 24]
    str x13, [x11, 24]
    adrp x13, yev_gc_cur_chunk
    ldr x14, [x13, :lo12:yev_gc_cur_chunk]
    cmp x14, x12
    b.ne .Lgc_chunk_shift_next
    str x11, [x13, :lo12:yev_gc_cur_chunk]
.Lgc_chunk_shift_next:
    add x19, x19, 1
    b .Lgc_chunk_shift
.Lgc_chunk_walk_init:
    str xzr, [sp, 104]
    str xzr, [sp, 112]
    ldr x9, [sp, 80]
    str x9, [sp, 96]
.Lgc_walk:
    ldr x9, [sp, 96]
    ldr x10, [sp, 88]
    cmp x9, x10
    b.hs .Lgc_walk_trailing
    ldr x11, [x9]
    and x12, x11, -16
    add x13, x9, x12
    add x13, x13, 16
    str x13, [sp, 160]
    tst x11, 1
    b.eq .Lgc_walk_free
    ldr x9, [sp, 104]
    cbz x9, .Lgc_walk_live
    ldr x0, [sp, 104]
    ldr x1, [sp, 96]
    ldr x2, [sp, 144]
    bl yev_gc_flush_free
    str x0, [sp, 144]
    str xzr, [sp, 104]
.Lgc_walk_live:
    ldr x9, [sp, 96]
    ldr x11, [x9]
    and x11, x11, -16
    str x11, [x9]
    add x11, x11, 16
    ldr x12, [sp, 136]
    add x12, x12, x11
    str x12, [sp, 136]
    ldr x12, [sp, 144]
    str x12, [x9, 8]
    str x9, [sp, 144]
    b .Lgc_walk_next
.Lgc_walk_free:
    ldr x9, [sp, 104]
    cbnz x9, .Lgc_walk_merge
    ldr x9, [sp, 96]
    str x9, [sp, 104]
    b .Lgc_walk_next
.Lgc_walk_merge:
    mov x9, 1
    str x9, [sp, 112]
.Lgc_walk_next:
    ldr x9, [sp, 160]
    str x9, [sp, 96]
    b .Lgc_walk
.Lgc_walk_trailing:
    ldr x9, [sp, 104]
    cbz x9, .Lgc_chunk_granule
    ldr x9, [sp, 128]
    cbz x9, .Lgc_trailing_flush
    ldr x9, [sp, 88]
    adrp x10, yev_heap_cur
    ldr x10, [x10, :lo12:yev_heap_cur]
    cmp x9, x10
    b.ne .Lgc_trailing_flush
    ldr x9, [sp, 104]
    adrp x10, yev_heap_cur
    str x9, [x10, :lo12:yev_heap_cur]
    ldr x11, [sp, 72]
    str x9, [x11, 16]
    mov x9, 1
    str x9, [sp, 112]
    ldr x9, [sp, 88]
    ldr x10, [sp, 104]
    sub x9, x9, x10
    mov x11, 1048576
    cmp x9, x11
    b.lo .Lgc_chunk_granule
    ldr x9, [sp, 104]
    add x9, x9, 24
    add x9, x9, 4095
    and x9, x9, -4096
    ldr x10, [sp, 88]
    and x10, x10, -4096
    sub x10, x10, x9
    mov x11, 65536
    cmp x10, x11
    b.lo .Lgc_chunk_granule
    mov x0, x9
    mov x1, x10
    mov x2, 4
    mov x8, 233
    svc 0
    b .Lgc_chunk_granule
.Lgc_trailing_flush:
    ldr x0, [sp, 104]
    ldr x1, [sp, 88]
    ldr x2, [sp, 144]
    bl yev_gc_flush_free
    str x0, [sp, 144]
.Lgc_chunk_granule:
    ldr x9, [sp, 112]
    cbz x9, .Lgc_chunk_next
    // Zero up to the pre-trim used end so stale
    // entries in a trimmed region cannot mislead
    // a later mark walk (see x86-64 note).
    ldr x9, [sp, 88]
    ldr x10, [sp, 80]
    sub x9, x9, x10
    lsr x9, x9, 8
    ldr x11, [sp, 72]
    ldr x11, [x11, 24]
    mov x12, 0
.Lgc_granule_zero:
    cmp x12, x9
    b.hi .Lgc_granule_walk_init
    str xzr, [x11, x12, lsl 3]
    add x12, x12, 1
    b .Lgc_granule_zero
.Lgc_granule_walk_init:
    ldr x9, [sp, 80]
    str x9, [sp, 96]
.Lgc_granule_walk:
    ldr x11, [sp, 72]
    ldr x9, [sp, 96]
    ldr x10, [x11, 16]
    cmp x9, x10
    b.hs .Lgc_chunk_next
    ldr x12, [x9]
    and x12, x12, -16
    add x13, x9, x12
    add x13, x13, 16
    str x13, [sp, 160]
    ldr x11, [sp, 72]
    ldr x14, [x11, 24]
    ldr x15, [sp, 96]
    ldr x16, [sp, 80]
    sub x15, x15, x16
    lsr x15, x15, 8
    ldr x17, [sp, 160]
    add x17, x17, 14
    sub x17, x17, x16
    lsr x17, x17, 8
.Lgc_granule_set:
    cmp x15, x17
    b.hi .Lgc_granule_next
    ldr x9, [x14, x15, lsl 3]
    cbnz x9, .Lgc_granule_set_next
    ldr x9, [sp, 96]
    str x9, [x14, x15, lsl 3]
.Lgc_granule_set_next:
    add x15, x15, 1
    b .Lgc_granule_set
.Lgc_granule_next:
    ldr x9, [sp, 160]
    str x9, [sp, 96]
    b .Lgc_granule_walk
.Lgc_chunk_next:
    ldr x9, [sp, 64]
    add x9, x9, 1
    str x9, [sp, 64]
    b .Lgc_chunk_loop
.Lgc_sweep_done:
    ldr x9, [sp, 144]
    adrp x10, yev_heap_all
    str x9, [x10, :lo12:yev_heap_all]
    ldr x9, [sp, 136]
    adrp x10, yev_gc_live
    str x9, [x10, :lo12:yev_gc_live]
    adrp x10, yev_gc_since
    str xzr, [x10, :lo12:yev_gc_since]
    bl yev_gc_resume_world
    b .Lgc_collect_ret
.Lgc_skip:
    adrp x9, yev_gc_since
    ldr x10, [x9, :lo12:yev_gc_since]
    lsr x10, x10, 1
    str x10, [x9, :lo12:yev_gc_since]
    b .Lgc_collect_ret
.Lgc_no_stack:
    adrp x9, yev_gc_disabled
    mov x10, 1
    str x10, [x9, :lo12:yev_gc_disabled]
.Lgc_collect_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldr x24, [sp, 56]
    ldp x29, x30, [sp], 176
.Lgc_ret0:
    ret
yev_gc_collect_end:

// alloc core: x0 = size -> x0 zeroed payload. Caller
// holds the lock and saved caller registers on the stack.
yev_gc_alloc_core:
    stp x29, x30, [sp, -80]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    // closure49-d: reject absurd sizes before the round-up
    // wraps. A negative/huge size (corrupt length, overflowed
    // cap*8) used to wrap to a tiny block the caller then
    // wrote through: heap corruption instead of a clean OOM.
    // 2^42 is far above any single YEV object (frame lists
    // are ~12 MiB) and below every wrap point below.
    mov x9, 1
    lsl x9, x9, 42
    cmp x0, x9
    b.hi .Laz_oom
    add x19, x0, 15
    and x19, x19, -16
    cmp x19, 16
    b.hs .Laz_size_ok
    mov x19, 16
.Laz_size_ok:
    mov x23, 0
    adrp x9, yev_gc_disabled
    ldr x9, [x9, :lo12:yev_gc_disabled]
    cbnz x9, .Laz_search_bins
    adrp x9, yev_gc_live
    ldr x9, [x9, :lo12:yev_gc_live]
    lsr x9, x9, 1
    mov x11, 16777216
    add x9, x9, x11
    adrp x10, yev_gc_since
    ldr x10, [x10, :lo12:yev_gc_since]
    cmp x10, x9
    b.ls .Laz_search_bins
    mov x23, 1
    bl yev_gc_collect
.Laz_search_bins:
    mov x0, x19
    bl yev_gc_bin_index
    mov x20, x0
    add x21, x0, 4
    cmp x21, 128
    b.ls .Laz_bin_loop
    mov x21, 128
.Laz_bin_loop:
    cmp x20, x21
    b.hs .Laz_search_large
    adrp x22, yev_gc_bins
    add x22, x22, :lo12:yev_gc_bins
    add x22, x22, x20, lsl 3
    ldr x9, [x22]
    mov x10, 128
.Laz_block_loop:
    cbz x9, .Laz_next_bin
    ldr x11, [x9]
    and x11, x11, -16
    cmp x11, x19
    b.hs .Laz_found
    add x22, x9, 16
    ldr x9, [x22]
    sub x10, x10, 1
    cbnz x10, .Laz_block_loop
.Laz_next_bin:
    add x20, x20, 1
    b .Laz_bin_loop
.Laz_found:
    ldr x12, [x9, 16]
    str x12, [x22]
    mov x22, x9
    add x12, x19, 64
    cmp x11, x12
    b.lo .Laz_use_whole
    add x13, x22, x19
    add x13, x13, 16
    sub x14, x11, x19
    sub x14, x14, 16
    orr x15, x14, 2
    str x15, [x13]
    ldr x15, [x22, 8]
    str x15, [x13, 8]
    str x13, [x22, 8]
    str x19, [x22]
    mov x0, x13
    bl yev_gc_bin_push
    mov x11, x19
    b .Laz_zero
.Laz_use_whole:
    str x11, [x22]
.Laz_zero:
    // Granule entries starting inside this block
    // point at its header (see x86-64 note).
    mov x9, 0
    adrp x10, yev_gc_nchunks
    ldr x10, [x10, :lo12:yev_gc_nchunks]
    adrp x12, yev_gc_chunks
    add x12, x12, :lo12:yev_gc_chunks
.Laz_gran_chunk:
    cmp x9, x10
    b.hs .Laz_gran_done
    add x13, x12, x9, lsl 5
    ldr x14, [x13]
    cmp x22, x14
    b.lo .Laz_gran_next
    ldr x14, [x13, 16]
    cmp x22, x14
    b.hs .Laz_gran_next
    ldr x14, [x13]
    sub x15, x22, x14
    add x15, x15, 255
    lsr x15, x15, 8
    add x16, x22, x11
    add x16, x16, 16
    sub x16, x16, x14
    add x16, x16, 255
    lsr x16, x16, 8
    ldr x17, [x13, 24]
.Laz_gran_set:
    cmp x15, x16
    b.hs .Laz_gran_done
    str x22, [x17, x15, lsl 3]
    add x15, x15, 1
    b .Laz_gran_set
.Laz_gran_next:
    add x9, x9, 1
    b .Laz_gran_chunk
.Laz_gran_done:
    add x9, x22, 16
    mov x10, 0
.Laz_zero_loop:
    cmp x10, x11
    b.hs .Laz_account
    str xzr, [x9, x10]
    add x10, x10, 8
    b .Laz_zero_loop
.Laz_account:
    adrp x9, yev_gc_since
    ldr x10, [x9, :lo12:yev_gc_since]
    add x10, x10, x19
    add x10, x10, 16
    str x10, [x9, :lo12:yev_gc_since]
    add x0, x22, 16
    b .Laz_ret
    // Split a large coalesced run instead of
    // bump-allocating past it (see x86-64 note).
.Laz_search_large:
    cmp x20, 128
    b.hs .Laz_miss
    adrp x22, yev_gc_bins
    add x22, x22, :lo12:yev_gc_bins
    add x22, x22, x20, lsl 3
    ldr x9, [x22]
    mov x10, 128
.Laz_large_loop:
    cbz x9, .Laz_large_next
    ldr x11, [x9]
    and x11, x11, -16
    cmp x11, x19
    b.hs .Laz_found
    add x22, x9, 16
    ldr x9, [x22]
    sub x10, x10, 1
    cbnz x10, .Laz_large_loop
.Laz_large_next:
    add x20, x20, 1
    b .Laz_search_large
.Laz_miss:
    cbnz x23, .Laz_bump
    mov x23, 1
    adrp x9, yev_gc_disabled
    ldr x9, [x9, :lo12:yev_gc_disabled]
    cbnz x9, .Laz_bump
    adrp x9, yev_gc_live
    ldr x9, [x9, :lo12:yev_gc_live]
    lsr x9, x9, 1
    mov x11, 16777216
    add x9, x9, x11
    adrp x10, yev_gc_since
    ldr x10, [x10, :lo12:yev_gc_since]
    cmp x10, x9
    b.ls .Laz_bump
    bl yev_gc_collect
    b .Laz_search_bins
.Laz_bump:
    adrp x9, yev_heap_cur
    ldr x9, [x9, :lo12:yev_heap_cur]
    cbz x9, .Laz_need_chunk
    add x10, x9, x19
    add x10, x10, 16
    adrp x11, yev_heap_end
    ldr x11, [x11, :lo12:yev_heap_end]
    cmp x10, x11
    b.hi .Laz_need_chunk
    adrp x11, yev_heap_cur
    str x10, [x11, :lo12:yev_heap_cur]
    adrp x11, yev_gc_cur_chunk
    ldr x11, [x11, :lo12:yev_gc_cur_chunk]
    str x10, [x11, 16]
    mov x22, x9
    str x19, [x22]
    adrp x11, yev_heap_all
    ldr x12, [x11, :lo12:yev_heap_all]
    str x12, [x22, 8]
    str x22, [x11, :lo12:yev_heap_all]
    adrp x11, yev_gc_cur_chunk
    ldr x11, [x11, :lo12:yev_gc_cur_chunk]
    ldr x13, [x11, 24]
    ldr x14, [x11]
    sub x15, x22, x14
    lsr x15, x15, 8
    add x16, x22, x19
    add x16, x16, 15
    sub x16, x16, x14
    lsr x16, x16, 8
.Laz_granule_loop:
    cmp x15, x16
    b.hi .Laz_bump_zero
    ldr x17, [x13, x15, lsl 3]
    cbnz x17, .Laz_granule_next
    str x22, [x13, x15, lsl 3]
.Laz_granule_next:
    add x15, x15, 1
    b .Laz_granule_loop
.Laz_bump_zero:
    mov x11, x19
    b .Laz_zero
.Laz_need_chunk:
    cbnz x23, .Laz_new_chunk
    mov x23, 1
    adrp x9, yev_gc_disabled
    ldr x9, [x9, :lo12:yev_gc_disabled]
    cbnz x9, .Laz_new_chunk
    bl yev_gc_collect
    b .Laz_search_bins
.Laz_new_chunk:
    adrp x9, yev_gc_nchunks
    ldr x9, [x9, :lo12:yev_gc_nchunks]
    cmp x9, 64
    b.hs .Laz_oom
    mov x20, 1
    lsl x20, x20, 30
    add x10, x19, 8192
    cmp x10, x20
    b.ls .Laz_chunk_size_ok
    mov x20, x10
    add x20, x20, 4095
    and x20, x20, -4096
.Laz_chunk_size_ok:
    mov x0, 0
    mov x1, x20
    mov x2, 3
    mov x3, 34
    mov x4, -1
    mov x5, 0
    mov x8, 222
    svc 0
    cmn x0, 4095
    b.hs .Laz_oom
    mov x21, x0
    mov x0, 0
    lsr x1, x20, 5
    mov x2, 3
    mov x3, 34
    mov x4, -1
    mov x5, 0
    mov x8, 222
    svc 0
    cmn x0, 4095
    b.hs .Laz_oom
    adrp x11, yev_gc_chunks
    add x11, x11, :lo12:yev_gc_chunks
    adrp x12, yev_gc_nchunks
    ldr x13, [x12, :lo12:yev_gc_nchunks]
    lsl x14, x13, 5
    add x11, x11, x14
    str x21, [x11]
    add x14, x21, x20
    str x14, [x11, 8]
    str x21, [x11, 16]
    str x0, [x11, 24]
    adrp x14, yev_gc_cur_chunk
    str x11, [x14, :lo12:yev_gc_cur_chunk]
    add x13, x13, 1
    str x13, [x12, :lo12:yev_gc_nchunks]
    adrp x14, yev_heap_cur
    str x21, [x14, :lo12:yev_heap_cur]
    add x14, x21, x20
    adrp x15, yev_heap_end
    str x14, [x15, :lo12:yev_heap_end]
    adrp x15, yev_gc_heap_lo
    ldr x16, [x15, :lo12:yev_gc_heap_lo]
    cbz x16, .Laz_lo_set
    cmp x21, x16
    b.hs .Laz_hi_check
.Laz_lo_set:
    str x21, [x15, :lo12:yev_gc_heap_lo]
.Laz_hi_check:
    add x14, x21, x20
    adrp x15, yev_gc_heap_hi
    ldr x16, [x15, :lo12:yev_gc_heap_hi]
    cmp x14, x16
    b.ls .Laz_bump
    str x14, [x15, :lo12:yev_gc_heap_hi]
    b .Laz_bump
.Laz_oom:
    adrp x0, .Lmsg_oom
    add x0, x0, :lo12:.Lmsg_oom
    bl yev_rt_die_fatal
.Laz_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldp x29, x30, [sp], 80
    ret

yev_gc_free_core:
    cbz x0, .Lf_done
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    sub x19, x0, 16
    ldr x9, [x19]
    tst x9, 2
    b.ne .Lf_pop
    orr x9, x9, 2
    str x9, [x19]
    mov x0, x19
    bl yev_gc_bin_push
.Lf_pop:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
.Lf_done:
    ret

// Public entry points save every caller register so the
// root scan sees pointers held only in registers.
    .globl yev_rt_alloc_zero
yev_rt_alloc_zero:
    // closure40: spill x20-x28 too. The old frame stopped
    // at x19, so a heap object held only in a callee-saved
    // register across this call (string_from/concat seq in
    // x21, read_file buffer in x20) was invisible to the
    // collector's stack scan and could be swept in the
    // second alloc, then written through dangling. The
    // x86-64 twin spills every callee-saved register.
    sub sp, sp, 272
    stp x0, x1, [sp]
    stp x2, x3, [sp, 16]
    stp x4, x5, [sp, 32]
    stp x6, x7, [sp, 48]
    stp x8, x9, [sp, 64]
    stp x10, x11, [sp, 80]
    stp x12, x13, [sp, 96]
    stp x14, x15, [sp, 112]
    stp x16, x17, [sp, 128]
    stp x18, x29, [sp, 144]
    str x30, [sp, 160]
    str x19, [sp, 168]
    stp x20, x21, [sp, 176]
    stp x22, x23, [sp, 192]
    stp x24, x25, [sp, 208]
    stp x26, x27, [sp, 224]
    str x28, [sp, 240]
    mov x19, x0
    bl yev_gc_lock
    mov x0, x19
    bl yev_gc_alloc_core
    mov x19, x0
    bl yev_gc_unlock
    mov x0, x19
    ldp x2, x3, [sp, 16]
    ldp x4, x5, [sp, 32]
    ldp x6, x7, [sp, 48]
    ldp x8, x9, [sp, 64]
    ldp x10, x11, [sp, 80]
    ldp x12, x13, [sp, 96]
    ldp x14, x15, [sp, 112]
    ldp x16, x17, [sp, 128]
    ldp x18, x29, [sp, 144]
    ldr x30, [sp, 160]
    ldr x19, [sp, 168]
    ldp x20, x21, [sp, 176]
    ldp x22, x23, [sp, 192]
    ldp x24, x25, [sp, 208]
    ldp x26, x27, [sp, 224]
    ldr x28, [sp, 240]
    add sp, sp, 272
    ret

    .globl yev_rt_free
yev_rt_free:
    sub sp, sp, 272
    stp x0, x1, [sp]
    stp x2, x3, [sp, 16]
    stp x4, x5, [sp, 32]
    stp x6, x7, [sp, 48]
    stp x8, x9, [sp, 64]
    stp x10, x11, [sp, 80]
    stp x12, x13, [sp, 96]
    stp x14, x15, [sp, 112]
    stp x16, x17, [sp, 128]
    stp x18, x29, [sp, 144]
    str x30, [sp, 160]
    str x19, [sp, 168]
    stp x20, x21, [sp, 176]
    stp x22, x23, [sp, 192]
    stp x24, x25, [sp, 208]
    stp x26, x27, [sp, 224]
    str x28, [sp, 240]
    mov x19, x0
    bl yev_gc_lock
    mov x0, x19
    bl yev_gc_free_core
    bl yev_gc_unlock
    ldp x0, x1, [sp]
    ldp x2, x3, [sp, 16]
    ldp x4, x5, [sp, 32]
    ldp x6, x7, [sp, 48]
    ldp x8, x9, [sp, 64]
    ldp x10, x11, [sp, 80]
    ldp x12, x13, [sp, 96]
    ldp x14, x15, [sp, 112]
    ldp x16, x17, [sp, 128]
    ldp x18, x29, [sp, 144]
    ldr x30, [sp, 160]
    ldr x19, [sp, 168]
    ldp x20, x21, [sp, 176]
    ldp x22, x23, [sp, 192]
    ldp x24, x25, [sp, 208]
    ldp x26, x27, [sp, 224]
    ldr x28, [sp, 240]
    add sp, sp, 272
    ret

    .globl yev_rt_realloc
yev_rt_realloc:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    mov x0, x1
    bl yev_rt_alloc_zero
    mov x21, x0
    cbz x19, .Lre_done
    ldr x9, [x19, -16]
    and x9, x9, -16
    cmp x9, x20
    b.ls .Lre_copy_init
    mov x9, x20
.Lre_copy_init:
    // closure56-d: byte-at-a-time copy made every list
    // growth (frame pixel lists are megabytes) a
    // multi-millisecond stall on the phone; memcpy is
    // already linked for string_from/concat.
    mov x0, x21
    mov x1, x19
    mov x2, x9
    bl memcpy
.Lre_free:
    mov x0, x19
    bl yev_rt_free
.Lre_done:
    mov x0, x21
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

    .section .bss
    .align 3
yev_gc_internal_start:
yev_heap_cur:  .zero 8
yev_heap_end:  .zero 8
yev_heap_all:  .zero 8
yev_gc_cur_chunk: .zero 8
yev_gc_nchunks: .zero 8
yev_gc_since:  .zero 8
yev_gc_live:   .zero 8
yev_gc_disabled: .zero 8
    .globl yev_stack_base
yev_stack_base: .zero 8
yev_gc_heap_lo: .zero 8
yev_gc_heap_hi: .zero 8
yev_gc_mark_stack: .zero 8
yev_gc_mark_cap: .zero 8
yev_gc_mark_len: .zero 8
yev_gc_overflow: .zero 8
yev_gc_mutex:  .zero 8
yev_gc_mutex_serving: .zero 8
yev_gc_starting: .zero 8
yev_gc_collecting: .zero 8
yev_gc_collect_gen: .zero 8
yev_gc_collector_tid: .zero 8
yev_gc_pid:    .zero 8
yev_gc_handler_ok: .zero 8
yev_gc_bins:   .zero 1024
yev_gc_chunks: .zero 2048
yev_gc_threads: .zero 40960
yev_gc_internal_end:
    .text

.Loom:
    adrp x0, .Lmsg_oom
    add x0, x0, :lo12:.Lmsg_oom
    bl yev_rt_die_fatal

    .globl yev_rt_string_from
yev_rt_string_from:
    /* closure36-f: the seq pointer MUST NOT live at
       [sp, 8] — that slot holds the saved x30 (LR) from
       the stp below, so the old code overwrote the return
       address with the heap seq pointer and `ret` jumped
       into the heap object. First call on Android is the
       state-path string in ANativeActivity_onCreate, so
       the app died the instant it was tapped (x86-64 twin
       keeps it in r13 and was unaffected). Keep it in
       callee-saved x21, like yev_rt_string_concat. */
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    // closure49-d: negative length would alloc(0) then
    // memcpy a huge size_t. Die cleanly instead.
    cmp x20, 0
    b.lt .Loom
    mov x0, 24
    bl yev_rt_alloc_zero
    mov x21, x0
    add x0, x20, 1
    bl yev_rt_alloc_zero
    cbz x0, .Loom
    str x0, [x21]
    str x20, [x21, 8]
    str x20, [x21, 16]
    mov x1, x19
    mov x2, x20
    bl memcpy
    ldr x1, [x21]
    strb wzr, [x1, x20]
    mov x0, x21
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_string_concat
yev_rt_string_concat:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x19, x0
    mov x20, x1
    mov x0, 24
    bl yev_rt_alloc_zero
    mov x21, x0
    ldr x22, [x19, 8]
    ldr x0, [x20, 8]
    add x22, x22, x0
    add x0, x22, 1
    bl yev_rt_alloc_zero
    cbz x0, .Loom
    str x0, [x21]
    str x22, [x21, 8]
    str x22, [x21, 16]
    ldr x1, [x19]
    ldr x2, [x19, 8]
    bl memcpy
    ldr x0, [x21]
    ldr x1, [x19, 8]
    add x0, x0, x1
    ldr x1, [x20]
    ldr x2, [x20, 8]
    bl memcpy
    ldr x0, [x21]
    strb wzr, [x0, x22]
    mov x0, x21
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_string_eq
yev_rt_string_eq:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x2, [x0, 8]
    ldr x3, [x1, 8]
    cmp x2, x3
    b.ne .Leq_no
    ldr x0, [x0]
    ldr x1, [x1]
    bl memcmp
    cmp x0, 0
    cset x0, eq
    ldp x29, x30, [sp], 16
    ret
.Leq_no:
    mov x0, 0
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_string_cmp
yev_rt_string_cmp:
    ldr x2, [x0, 8]
    ldr x3, [x1, 8]
    ldr x0, [x0]
    ldr x1, [x1]
    mov x4, 0
.La64_scmp_loop:
    cmp x4, x2
    b.hs .La64_scmp_len
    cmp x4, x3
    b.hs .La64_scmp_len
    ldrb w5, [x0, x4]
    ldrb w6, [x1, x4]
    cmp w5, w6
    b.lo .La64_scmp_neg
    b.hi .La64_scmp_pos
    add x4, x4, 1
    b .La64_scmp_loop
.La64_scmp_len:
    cmp x2, x3
    b.lo .La64_scmp_neg
    b.hi .La64_scmp_pos
    mov x0, 0
    ret
.La64_scmp_neg:
    mov x0, -1
    ret
.La64_scmp_pos:
    mov x0, 1
    ret

    .globl yev_rt_string_len
yev_rt_string_len:
    ldr x0, [x0, 8]
    ret

    .globl yev_rt_list_new
yev_rt_list_new:
    mov x0, 24
    b yev_rt_alloc_zero

    .globl yev_rt_list_push
yev_rt_list_push:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    ldr x0, [x19, 8]
    ldr x1, [x19, 16]
    cmp x0, x1
    b.lo .Lpush_store
    cbz x1, .Lpush_init
    // closure56-d: cap doubling / cap*8 wrapped for a
    // corrupt or absurd cap, reallocating a tiny block
    // the store below then wrote through. 2^38 elements
    // is 2^41 bytes, already past the allocator cap.
    mov x9, 1
    lsl x9, x9, 38
    cmp x1, x9
    b.hi .Loom
    lsl x1, x1, 1
    b .Lpush_grow
.Lpush_init:
    mov x1, 4
.Lpush_grow:
    str x1, [x19, 16]
    ldr x0, [x19]
    lsl x1, x1, 3
    bl yev_rt_realloc
    cbz x0, .Loom
    str x0, [x19]
.Lpush_store:
    ldr x0, [x19]
    ldr x1, [x19, 8]
    str x20, [x0, x1, lsl 3]
    add x1, x1, 1
    str x1, [x19, 8]
    mov x0, 0
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_list_len
yev_rt_list_len:
    ldr x0, [x0, 8]
    ret

yev_rt_list_bounds:
    /* x9 scratch: x2 carries list_set's value and must
       survive this call (closure35 silent-corruption fix). */
    cmp x1, 0
    b.lt .Loob
    ldr x9, [x0, 8]
    cmp x1, x9
    b.ge .Loob
    ret
.Loob:
    stp x29, x30, [sp, -16]!
    adrp x0, .Lmsg_oob
    add x0, x0, :lo12:.Lmsg_oob
    bl yev_rt_die

    .globl yev_rt_list_get
yev_rt_list_get:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    bl yev_rt_list_bounds
    ldr x0, [x0]
    ldr x0, [x0, x1, lsl 3]
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_list_set
yev_rt_list_set:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    bl yev_rt_list_bounds
    ldr x0, [x0]
    str x2, [x0, x1, lsl 3]
    mov x0, 0
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_list_elem_ptr
yev_rt_list_elem_ptr:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    bl yev_rt_list_bounds
    ldr x0, [x0]
    add x0, x0, x1, lsl 3
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_print_int
yev_rt_print_int:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    cbz x1, .Lpi_nonl
    adrp x1, .Lfmt_int_nl
    add x1, x1, :lo12:.Lfmt_int_nl
    b .Lpi_go
.Lpi_nonl:
    adrp x1, .Lfmt_int
    add x1, x1, :lo12:.Lfmt_int
.Lpi_go:
    mov x2, x0
    adrp x0, :got:yev_rt_stdout_var
    ldr x0, [x0, :got_lo12:yev_rt_stdout_var]
    ldr x0, [x0]
    bl fprintf
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_print_uint
yev_rt_print_uint:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    cbz x1, .Lpui_nonl
    adrp x1, .Lfmt_uint_nl
    add x1, x1, :lo12:.Lfmt_uint_nl
    b .Lpui_go
.Lpui_nonl:
    adrp x1, .Lfmt_uint
    add x1, x1, :lo12:.Lfmt_uint
.Lpui_go:
    mov x2, x0
    adrp x0, :got:yev_rt_stdout_var
    ldr x0, [x0, :got_lo12:yev_rt_stdout_var]
    ldr x0, [x0]
    bl fprintf
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_print_float
yev_rt_print_float:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    bl yev_rt_float_to_string
    mov x1, x19
    bl yev_rt_print_string
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_fmod
yev_rt_fmod:
    fdiv d2, d0, d1
    frintz d2, d2
    fmul d2, d2, d1
    fsub d0, d0, d2
    ret

    .globl yev_rt_print_bool
yev_rt_print_bool:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x1
    cbz x0, .Lpb_false
    adrp x0, .Lstr_true
    add x0, x0, :lo12:.Lstr_true
    b .Lpb_go
.Lpb_false:
    adrp x0, .Lstr_false
    add x0, x0, :lo12:.Lstr_false
.Lpb_go:
    bl printf
    cbz x19, .Lpb_done
    mov x0, 10
    bl putchar
.Lpb_done:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_print_string
yev_rt_print_string:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x1
    ldr x2, [x0, 8]
    ldr x0, [x0]
    mov x1, 1
    adrp x3, :got:yev_rt_stdout_var
    ldr x3, [x3, :got_lo12:yev_rt_stdout_var]
    ldr x3, [x3]
    bl fwrite
    cbz x19, .Lps_done
    mov x0, 10
    bl putchar
.Lps_done:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_panic
yev_rt_panic:
    str x0, [sp, -16]!
    bl yev_rt_recover_panic_string
    ldr x0, [sp], 16
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    // closure39-c: optional Android logcat sink (see
    // yev_rt_die_fatal); NULL on host, fprintf only.
    adrp x9, :got:yev_rt_android_log_panic
    ldr x9, [x9, :got_lo12:yev_rt_android_log_panic]
    cbz x9, .Lpanic_no_android_log
    ldr x0, [x19]
    ldr x1, [x19, 8]
    blr x9
.Lpanic_no_android_log:
    ldr x2, [x19, 8]
    ldr x3, [x19]
    adrp x1, .Lfmt_panic
    add x1, x1, :lo12:.Lfmt_panic
    adrp x0, :got:yev_rt_stderr_var
    ldr x0, [x0, :got_lo12:yev_rt_stderr_var]
    ldr x0, [x0]
    bl fprintf
    mov x0, 101
    bl exit

    .globl yev_rt_overflow
yev_rt_overflow:
    adrp x0, .Lmsg_overflow
    add x0, x0, :lo12:.Lmsg_overflow
    b yev_rt_die
    .globl yev_rt_div_zero
yev_rt_div_zero:
    adrp x0, .Lmsg_div_zero
    add x0, x0, :lo12:.Lmsg_div_zero
    b yev_rt_die
    .globl yev_rt_shift_overflow
yev_rt_shift_overflow:
    adrp x0, .Lmsg_shift
    add x0, x0, :lo12:.Lmsg_shift
    b yev_rt_die
    .globl yev_rt_conversion_overflow
yev_rt_conversion_overflow:
    adrp x0, .Lmsg_conversion
    add x0, x0, :lo12:.Lmsg_conversion
    b yev_rt_die

    .globl yev_rt_drop_string
yev_rt_drop_string:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    cbz x0, .Lds_done
    mov x19, x0
    ldr x0, [x19]
    bl yev_rt_free
    mov x0, x19
    bl yev_rt_free
.Lds_done:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_drop_list
yev_rt_drop_list:
    b yev_rt_drop_string

    .globl yev_rt_drop_box
yev_rt_drop_box:
    b yev_rt_free

# ---- M5 additions ----
    .globl yev_rt_exit
yev_rt_exit:
    b exit
    .globl yev_rt_arg_count
yev_rt_arg_count:
    adrp x0, yev_argc
    add x0, x0, :lo12:yev_argc
    ldr x0, [x0]
    ret
    .globl yev_rt_arg
yev_rt_arg:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    cmp x0, 0
    b.lt .La64_arg_empty
    adrp x9, yev_argc
    add x9, x9, :lo12:yev_argc
    ldr x9, [x9]
    cmp x0, x9
    b.ge .La64_arg_empty
    adrp x9, yev_argv
    add x9, x9, :lo12:yev_argv
    ldr x9, [x9]
    cbz x9, .La64_arg_empty
    ldr x19, [x9, x0, lsl 3]
    mov x0, x19
    bl strlen
    mov x1, x0
    mov x0, x19
    bl yev_rt_string_from
    b .La64_arg_ret
.La64_arg_empty:
    adrp x0, .Lstr_empty
    add x0, x0, :lo12:.Lstr_empty
    mov x1, 0
    bl yev_rt_string_from
.La64_arg_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret
    .section .bss
    .globl yev_argc
yev_argc: .zero 8
    .globl yev_argv
yev_argv: .zero 8
    .section .init_array
    .quad yev_libc_capture_args
    .quad yev_rt_stdio_init
    .text
yev_libc_capture_args:
    adrp x9, yev_argc
    add x9, x9, :lo12:yev_argc
    str x0, [x9]
    adrp x9, yev_argv
    add x9, x9, :lo12:yev_argv
    str x1, [x9]
    ret
    /* Portable libc surface (closure35 crash fix): bionic
       has no __errno_location (it is __errno) and stdin/
       stdout/stderr variables only from API 23 (before that
       &__sF[0..2], sizeof(FILE)=152 on LP64). Referencing
       the glibc names directly made libyev.so fail to load
       on Android at all (BIND_NOW: every symbol resolves at
       dlopen), so the app exited the instant it was tapped.
       Weak references resolve to 0 where absent; the init
       function below picks whichever surface exists. */
    .weak __errno
    .weak __errno_location
    .weak stdin
    .weak stdout
    .weak stderr
    .weak __sF
    .section .bss
    .globl yev_rt_stdin_var
yev_rt_stdin_var: .zero 8
    .globl yev_rt_stdout_var
yev_rt_stdout_var: .zero 8
    .globl yev_rt_stderr_var
yev_rt_stderr_var: .zero 8
    .text
    .globl yev_rt_errno_location
yev_rt_errno_location:
    adrp x9, :got:__errno_location
    ldr x9, [x9, :got_lo12:__errno_location]
    cbz x9, .Lerrno_bionic
    br x9
.Lerrno_bionic:
    adrp x9, :got:__errno
    ldr x9, [x9, :got_lo12:__errno]
    br x9
yev_rt_stdio_init:
    adrp x9, :got:stdout
    ldr x9, [x9, :got_lo12:stdout]
    cbz x9, .Lstdio_sf
    ldr x10, [x9]
    adrp x11, yev_rt_stdout_var
    add x11, x11, :lo12:yev_rt_stdout_var
    str x10, [x11]
    adrp x9, :got:stdin
    ldr x9, [x9, :got_lo12:stdin]
    ldr x10, [x9]
    adrp x11, yev_rt_stdin_var
    add x11, x11, :lo12:yev_rt_stdin_var
    str x10, [x11]
    adrp x9, :got:stderr
    ldr x9, [x9, :got_lo12:stderr]
    ldr x10, [x9]
    adrp x11, yev_rt_stderr_var
    add x11, x11, :lo12:yev_rt_stderr_var
    str x10, [x11]
    ret
.Lstdio_sf:
    adrp x9, :got:__sF
    ldr x9, [x9, :got_lo12:__sF]
    cbz x9, .Lstdio_done
    adrp x11, yev_rt_stdin_var
    add x11, x11, :lo12:yev_rt_stdin_var
    str x9, [x11]
    add x10, x9, 152
    adrp x11, yev_rt_stdout_var
    add x11, x11, :lo12:yev_rt_stdout_var
    str x10, [x11]
    add x10, x9, 304
    adrp x11, yev_rt_stderr_var
    add x11, x11, :lo12:yev_rt_stderr_var
    str x10, [x11]
.Lstdio_done:
    ret
    .globl yev_rt_string_byte_at
yev_rt_string_byte_at:
    cmp x1, 0
    b.lt .Lstr_oob61
    ldr x2, [x0, 8]
    cmp x1, x2
    b.ge .Lstr_oob61
    ldr x0, [x0]
    ldrb w0, [x0, x1]
    ret
.Lstr_oob61:
    adrp x0, .Lmsg_str_oob
    add x0, x0, :lo12:.Lmsg_str_oob
    b yev_rt_die
    .globl yev_rt_string_slice
yev_rt_string_slice:
    cmp x1, 0
    b.lt .Lstr_oob61
    cmp x2, x1
    b.lt .Lstr_oob61
    ldr x3, [x0, 8]
    cmp x2, x3
    b.gt .Lstr_oob61
    // closure61-a: strings are UTF-8, so a slice bound
    // inside a multi-byte character would manufacture an
    // invalid string. Trap like an out-of-range bound
    // instead; byte bounds on character boundaries keep
    // their exact meaning.
    ldr x4, [x0]
    // closure65-d: an empty slice manufactures no
    // string content, so no bound can split a
    // character: slice(k, k) inside a multi-byte
    // character (or binary data) is the empty string,
    // not a boundary trap. Non-empty bounds keep the
    // closure61-a trap below.
    cmp x1, x2
    b.eq .Lslice61_make
    // closure62-a: bound 0 is always a boundary, even when
    // the first byte is a UTF-8 continuation byte in a
    // binary string (pixel rows copied with slice(0, len)
    // trapped in mui_save_ppm when the first red byte was
    // 128..191); likewise an end bound of 0 (empty slice).
    cmp x1, 0
    b.eq .Lslice61_end
    cmp x1, x3
    b.eq .Lslice61_end
    ldrb w5, [x4, x1]
    and w5, w5, 192
    cmp w5, 128
    b.eq .Lslice61_boundary
.Lslice61_end:
    cmp x2, 0
    b.eq .Lslice61_make
    cmp x2, x3
    b.eq .Lslice61_make
    ldrb w5, [x4, x2]
    and w5, w5, 192
    cmp w5, 128
    b.eq .Lslice61_boundary
.Lslice61_make:
    add x0, x4, x1
    sub x1, x2, x1
    b yev_rt_string_from
.Lslice61_boundary:
    // closure71-a: same validity-gated boundary trap as
    // the x86-64 runtimes. A bound that looks like it
    // splits a character only traps when the whole
    // string is valid UTF-8; an already-invalid string
    // is a byte buffer (binary file/network/codec data)
    // and slices at arbitrary byte offsets, which std
    // parsers rely on. Valid text keeps the closure61-a
    // trap exactly. The scan runs only on the would-trap
    // path. x0 = String*, x1 = start, x2 = end,
    // x3 = len, x4 = data; all preserved for make.
    mov x5, 0
.Lslice71_scan:
    cmp x5, x3
    b.hs .Lslice71_die
    ldrb w6, [x4, x5]
    cmp w6, 128
    b.lo .Lslice71_ascii
    cmp w6, 194
    b.lo .Lslice61_make
    cmp w6, 224
    b.lo .Lslice71_want2
    cmp w6, 240
    b.lo .Lslice71_want3
    cmp w6, 244
    b.hi .Lslice61_make
    mov x7, 4
    b .Lslice71_have
.Lslice71_want3:
    mov x7, 3
    b .Lslice71_have
.Lslice71_want2:
    mov x7, 2
.Lslice71_have:
    add x8, x5, x7
    cmp x8, x3
    b.hi .Lslice61_make
    add x8, x5, 1
    ldrb w8, [x4, x8]
    cmp w8, 128
    b.lo .Lslice61_make
    cmp w8, 191
    b.hi .Lslice61_make
    cmp w6, 224
    b.ne .Lslice71_not_e0
    cmp w8, 160
    b.lo .Lslice61_make
.Lslice71_not_e0:
    cmp w6, 237
    b.ne .Lslice71_not_ed
    cmp w8, 159
    b.hi .Lslice61_make
.Lslice71_not_ed:
    cmp w6, 240
    b.ne .Lslice71_not_f0
    cmp w8, 144
    b.lo .Lslice61_make
.Lslice71_not_f0:
    cmp w6, 244
    b.ne .Lslice71_rest
    cmp w8, 143
    b.hi .Lslice61_make
.Lslice71_rest:
    cmp x7, 3
    b.lo .Lslice71_advance
    add x8, x5, 2
    ldrb w8, [x4, x8]
    cmp w8, 128
    b.lo .Lslice61_make
    cmp w8, 191
    b.hi .Lslice61_make
    cmp x7, 4
    b.lo .Lslice71_advance
    add x8, x5, 3
    ldrb w8, [x4, x8]
    cmp w8, 128
    b.lo .Lslice61_make
    cmp w8, 191
    b.hi .Lslice61_make
.Lslice71_advance:
    add x5, x5, x7
    b .Lslice71_scan
.Lslice71_ascii:
    add x5, x5, 1
    b .Lslice71_scan
.Lslice71_die:
    adrp x0, .Lmsg_str_boundary
    add x0, x0, :lo12:.Lmsg_str_boundary
    b yev_rt_die
    // string_escape_debug: x0=String*, x1=quote byte
    // (34 or 39) -> x0=String* holding the escaped
    // content (no surrounding quotes), for debug
    // rendering (closure61-a). The quote byte and
    // backslash are backslash-escaped, newline/CR/tab/
    // NUL use their short escapes, other control bytes
    // use \u{XX}, and every other byte -- including
    // UTF-8 continuation bytes -- passes through.
    .globl yev_rt_string_escape_debug
yev_rt_string_escape_debug:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    mov x19, x0
    mov x20, x1
    ldr x0, [x19, 8]
    lsr x9, x0, 61
    cbnz x9, .Lesc61_oom
    add x0, x0, x0, lsl 1
    add x0, x0, x0
    add x0, x0, 1
    bl yev_rt_alloc_zero
    cbz x0, .Lesc61_oom
    mov x21, x0
    mov x22, 0
    mov x23, 0
.Lesc61_loop:
    ldr x9, [x19, 8]
    cmp x22, x9
    b.hs .Lesc61_done
    ldr x9, [x19]
    ldrb w10, [x9, x22]
    add x22, x22, 1
    cmp x10, x20
    b.eq .Lesc61_two
    cmp w10, 92
    b.eq .Lesc61_two
    cmp w10, 10
    b.eq .Lesc61_n
    cmp w10, 13
    b.eq .Lesc61_r
    cmp w10, 9
    b.eq .Lesc61_t
    cbz w10, .Lesc61_zero
    cmp w10, 32
    b.lo .Lesc61_uni
    cmp w10, 127
    b.eq .Lesc61_uni
    strb w10, [x21, x23]
    add x23, x23, 1
    b .Lesc61_loop
.Lesc61_two:
    mov w11, 92
    strb w11, [x21, x23]
    add x9, x23, 1
    strb w10, [x21, x9]
    add x23, x23, 2
    b .Lesc61_loop
.Lesc61_n:
    mov w11, 110
    b .Lesc61_short
.Lesc61_r:
    mov w11, 114
    b .Lesc61_short
.Lesc61_t:
    mov w11, 116
    b .Lesc61_short
.Lesc61_zero:
    mov w11, 48
.Lesc61_short:
    mov w12, 92
    strb w12, [x21, x23]
    add x9, x23, 1
    strb w11, [x21, x9]
    add x23, x23, 2
    b .Lesc61_loop
.Lesc61_uni:
    mov w11, 92
    strb w11, [x21, x23]
    mov w11, 117
    add x9, x23, 1
    strb w11, [x21, x9]
    mov w11, 123
    add x9, x23, 2
    strb w11, [x21, x9]
    add x23, x23, 3
    cmp w10, 16
    b.lo .Lesc61_uni_lo
    lsr w11, w10, 4
    cmp w11, 10
    b.lo .Lesc61_hex_hi_digit
    add w11, w11, 87
    b .Lesc61_hex_hi_done
.Lesc61_hex_hi_digit:
    add w11, w11, 48
.Lesc61_hex_hi_done:
    strb w11, [x21, x23]
    add x23, x23, 1
.Lesc61_uni_lo:
    and w11, w10, 15
    cmp w11, 10
    b.lo .Lesc61_hex_lo_digit
    add w11, w11, 87
    b .Lesc61_hex_lo_done
.Lesc61_hex_lo_digit:
    add w11, w11, 48
.Lesc61_hex_lo_done:
    strb w11, [x21, x23]
    add x23, x23, 1
    mov w11, 125
    strb w11, [x21, x23]
    add x23, x23, 1
    b .Lesc61_loop
.Lesc61_done:
    mov x0, x21
    mov x1, x23
    bl yev_rt_string_from
    mov x19, x0
    mov x0, x21
    bl yev_rt_free
    mov x0, x19
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldp x29, x30, [sp], 64
    ret
.Lesc61_oom:
    adrp x0, .Lmsg_oom
    add x0, x0, :lo12:.Lmsg_oom
    b yev_rt_die_fatal
    .globl yev_rt_eprint_string
yev_rt_eprint_string:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x1
    ldr x2, [x0, 8]
    ldr x0, [x0]
    mov x1, 1
    adrp x3, :got:yev_rt_stderr_var
    ldr x3, [x3, :got_lo12:yev_rt_stderr_var]
    ldr x3, [x3]
    bl fwrite
    cbz x19, .Lpes_done
    mov x0, 10
    adrp x1, :got:yev_rt_stderr_var
    ldr x1, [x1, :got_lo12:yev_rt_stderr_var]
    ldr x1, [x1]
    bl fputc
.Lpes_done:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret
    .globl yev_rt_eprint_int
yev_rt_eprint_int:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    cbz x1, .Lpei_nonl
    adrp x1, .Lfmt_int_nl
    add x1, x1, :lo12:.Lfmt_int_nl
    b .Lpei_go
.Lpei_nonl:
    adrp x1, .Lfmt_int
    add x1, x1, :lo12:.Lfmt_int
.Lpei_go:
    mov x2, x0
    adrp x0, :got:yev_rt_stderr_var
    ldr x0, [x0, :got_lo12:yev_rt_stderr_var]
    ldr x0, [x0]
    bl fprintf
    ldp x29, x30, [sp], 16
    ret
    .globl yev_rt_eprint_uint
yev_rt_eprint_uint:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    cbz x1, .Lpeui_nonl
    adrp x1, .Lfmt_uint_nl
    add x1, x1, :lo12:.Lfmt_uint_nl
    b .Lpeui_go
.Lpeui_nonl:
    adrp x1, .Lfmt_uint
    add x1, x1, :lo12:.Lfmt_uint
.Lpeui_go:
    mov x2, x0
    adrp x0, :got:yev_rt_stderr_var
    ldr x0, [x0, :got_lo12:yev_rt_stderr_var]
    ldr x0, [x0]
    bl fprintf
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_eprint_bool
yev_rt_eprint_bool:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x1
    cbz x0, .Lpeb_false
    adrp x0, .Lstr_true
    add x0, x0, :lo12:.Lstr_true
    b .Lpeb_go
.Lpeb_false:
    adrp x0, .Lstr_false
    add x0, x0, :lo12:.Lstr_false
.Lpeb_go:
    adrp x1, :got:yev_rt_stderr_var
    ldr x1, [x1, :got_lo12:yev_rt_stderr_var]
    ldr x1, [x1]
    bl fputs
    cbz x19, .Lpeb_done
    mov x0, 10
    adrp x1, :got:yev_rt_stderr_var
    ldr x1, [x1, :got_lo12:yev_rt_stderr_var]
    ldr x1, [x1]
    bl fputc
.Lpeb_done:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret
    .globl yev_rt_eprint_float
yev_rt_eprint_float:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    bl yev_rt_float_to_string
    mov x1, x19
    bl yev_rt_eprint_string
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret
    .globl yev_rt_read_file
yev_rt_read_file:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    ldr x0, [x0]
    adrp x1, .Lmode_rb
    add x1, x1, :lo12:.Lmode_rb
    bl fopen
    cbz x0, .Lrf_err
    mov x19, x0
    mov x0, 4096
    bl yev_rt_alloc_zero
    cbz x0, .Loom
    mov x20, x0
    mov x21, 0
    mov x22, 4096
.Lrf_loop:
    cmp x21, x22
    b.lo .Lrf_read
    mov x0, x20
    lsl x1, x22, 1
    bl yev_rt_realloc
    cbz x0, .Loom
    mov x20, x0
    lsl x22, x22, 1
.Lrf_read:
    add x0, x20, x21
    mov x1, 1
    sub x2, x22, x21
    mov x3, x19
    bl fread
    cbz x0, .Lrf_eof
    add x21, x21, x0
    b .Lrf_loop
.Lrf_eof:
    mov x0, x19
    bl ferror
    cbnz w0, .Lrf_close_err
    mov x0, x19
    bl fclose
    mov x0, 24
    bl yev_rt_alloc_zero
    str x20, [x0]
    str x21, [x0, 8]
    str x22, [x0, 16]
    strb wzr, [x20, x21]
    mov x19, x0
    mov x0, 16
    bl yev_rt_alloc_zero
    str xzr, [x0]
    str x19, [x0, 8]
    b .Lrf_ret
.Lrf_close_err:
    mov x0, x19
    bl fclose
.Lrf_err:
    adrp x0, .Lmsg_cannot_read
    add x0, x0, :lo12:.Lmsg_cannot_read
    mov x1, 16
    bl yev_rt_string_from
    mov x19, x0
    mov x0, 16
    bl yev_rt_alloc_zero
    mov x1, 1
    str x1, [x0]
    str x19, [x0, 8]
.Lrf_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 64
    ret
    .globl yev_rt_write_file
yev_rt_write_file:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x1
    ldr x0, [x0]
    adrp x1, .Lmode_wb
    add x1, x1, :lo12:.Lmode_wb
    bl fopen
    cbz x0, .Lwf_fail
    str x0, [sp, 32]
    ldr x0, [x19]
    mov x1, 1
    ldr x2, [x19, 8]
    ldr x3, [sp, 32]
    bl fwrite
    ldr x2, [x19, 8]
    cmp x0, x2
    cset x20, eq
    ldr x0, [sp, 32]
    bl fclose
    cmp w0, 0
    b.eq .Lwf_close_ok
    mov x20, 0
.Lwf_close_ok:
    mov x0, x20
    b .Lwf_ret
.Lwf_fail:
    mov x0, 0
.Lwf_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret

    .section .rodata
.Lfmt_die:      .asciz "yev: %s\n"
.Lfmt_panic:    .asciz "yev panic: %.*s\n"
.Lfmt_int:      .asciz "%lld"
.Lfmt_int_nl:   .asciz "%lld\n"
.Lfmt_uint:     .asciz "%llu"
.Lfmt_uint_nl:  .asciz "%llu\n"
.Lfmt_float:    .asciz "%g"
.Lfmt_float_nl: .asciz "%g\n"
.Lstr_true:     .asciz "true"
.Lstr_false:    .asciz "false"
.Lstr_empty:    .asciz ""
.Lmode_rb:      .asciz "rb"
.Lmode_wb:      .asciz "wb"
.Lmsg_oom:      .asciz "out of memory"
.Lmsg_oob:      .asciz "list index out of bounds"
.Lmsg_str_oob:      .asciz "string index out of bounds"
.Lmsg_str_boundary: .asciz "string slice is not on a UTF-8 character boundary"
.Lmsg_overflow: .asciz "integer overflow"
.Lmsg_div_zero: .asciz "division by zero"
.Lmsg_cannot_read: .asciz "cannot read file"
.Lmsg_shift:    .asciz "shift amount out of range"
.Lmsg_conversion: .asciz "conversion overflow"
.La64_str_localhost: .asciz "localhost"


    .text
# ---- to_string conversions ----
    .globl yev_rt_string_clone
yev_rt_string_clone:
    ldr x1, [x0, 8]
    ldr x0, [x0]
    b yev_rt_string_from

    .globl yev_rt_bool_to_string
yev_rt_bool_to_string:
    cmp x0, 0
    b.eq .La64_false
    adrp x0, .Lstr_true
    add x0, x0, :lo12:.Lstr_true
    mov x1, 4
    b yev_rt_string_from
.La64_false:
    adrp x0, .Lstr_false
    add x0, x0, :lo12:.Lstr_false
    mov x1, 5
    b yev_rt_string_from

    .globl yev_rt_int_to_string
yev_rt_int_to_string:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    mov x2, x0
    add x0, sp, 16
    mov x1, 32
    adrp x3, .Lfmt_int
    add x3, x3, :lo12:.Lfmt_int
    mov x4, x2
    mov x2, x3
    mov x3, x4
    bl snprintf
    add x0, sp, 16
    bl strlen
    mov x1, x0
    add x0, sp, 16
    bl yev_rt_string_from
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_uint_to_string
yev_rt_uint_to_string:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    mov x2, x0
    add x0, sp, 16
    mov x1, 32
    adrp x3, .Lfmt_uint
    add x3, x3, :lo12:.Lfmt_uint
    mov x4, x2
    mov x2, x3
    mov x3, x4
    bl snprintf
    add x0, sp, 16
    bl strlen
    mov x1, x0
    add x0, sp, 16
    bl yev_rt_string_from
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_float_to_string
yev_rt_float_to_string:
    stp x29, x30, [sp, -160]!
    mov x29, sp
    str x19, [sp, 144]
    str x20, [sp, 152]
    fmov x19, d0
    // NaN?
    fcmp d0, d0
    b.vs .La64_ft_nan
    // inf? exponent all ones, mantissa zero (NaN already handled)
    mov x1, 0x7ff0000000000000
    and x2, x19, x1
    cmp x2, x1
    b.eq .La64_ft_inf
    fabs d1, d0
    movz x1, 0x8000
    movk x1, 0x37e0, lsl 16
    movk x1, 0xc379, lsl 32
    movk x1, 0x4341, lsl 48
    fmov d2, x1
    fcmp d1, d2
    b.hs .La64_ft_sci
    fcmp d1, 0.0
    b.eq .La64_ft_plain
    movz x1, 0x432d
    movk x1, 0xeb1c, lsl 16
    movk x1, 0x36e2, lsl 32
    movk x1, 0x3f1a, lsl 48
    fmov d2, x1
    fcmp d1, d2
    b.lo .La64_ft_sci
.La64_ft_plain:
    add x0, sp, 16
    mov x1, 64
    adrp x2, .La64_fmt_float6
    add x2, x2, :lo12:.La64_fmt_float6
    bl snprintf
    add x0, sp, 16
    bl strlen
    mov x2, x0
    // trim trailing zeros, then a trailing dot
.La64_ft_trim:
    cmp x2, 0
    b.le .La64_ft_make
    add x1, sp, 16
    sub x3, x2, 1
    ldrb w4, [x1, x3]
    cmp w4, 48
    b.ne .La64_ft_dot
    sub x2, x2, 1
    b .La64_ft_trim
.La64_ft_dot:
    cmp w4, 46
    b.ne .La64_ft_make
    sub x2, x2, 1
.La64_ft_make:
    cmp x2, 0
    b.gt .La64_ft_len_ok
    mov x2, 1
.La64_ft_len_ok:
    // "-0" keeps its sign; plain "0" from a tiny negative keeps '-'
    mov x1, x2
    add x0, sp, 16
    bl yev_rt_string_from
    b .La64_ft_ret
.La64_ft_sci:
    add x0, sp, 16
    mov x1, 64
    adrp x2, .La64_fmt_float_e
    add x2, x2, :lo12:.La64_fmt_float_e
    bl snprintf
    // find 'e' -> x20 = index
    add x19, sp, 16
    mov x20, 0
.La64_ft_find_e:
    ldrb w1, [x19, x20]
    cmp w1, 101
    b.eq .La64_ft_trim_mant
    add x20, x20, 1
    b .La64_ft_find_e
.La64_ft_trim_mant:
    // trim mantissa zeros/dot before e; x2 = mantissa length
    mov x2, x20
.La64_ft_tm_loop:
    sub x3, x2, 1
    ldrb w4, [x19, x3]
    cmp w4, 48
    b.ne .La64_ft_tm_dot
    sub x2, x2, 1
    b .La64_ft_tm_loop
.La64_ft_tm_dot:
    cmp w4, 46
    b.ne .La64_ft_copy_mant
    sub x2, x2, 1
.La64_ft_copy_mant:
    add x0, sp, 80
    mov x1, x19
    bl memcpy
    add x0, sp, 80
    add x0, x0, x2
    mov w1, 101
    strb w1, [x0], 1
    // exponent: sign at e+1, digits after; strip '+' and leading zeros
    add x3, x20, 1
    ldrb w4, [x19, x3]
    cmp w4, 45
    b.ne .La64_ft_exp_digits
    strb w4, [x0], 1
.La64_ft_exp_digits:
    add x3, x3, 1
    // skip leading zeros but keep the last digit
.La64_ft_exp_skip:
    ldrb w4, [x19, x3]
    cmp w4, 48
    b.ne .La64_ft_exp_copy
    add x5, x3, 1
    ldrb w6, [x19, x5]
    cbz w6, .La64_ft_exp_copy
    mov x3, x5
    b .La64_ft_exp_skip
.La64_ft_exp_copy:
    ldrb w4, [x19, x3]
    cbz w4, .La64_ft_sci_make
    strb w4, [x0], 1
    add x3, x3, 1
    b .La64_ft_exp_copy
.La64_ft_sci_make:
    strb wzr, [x0]
    add x0, sp, 80
    bl strlen
    mov x1, x0
    add x0, sp, 80
    bl yev_rt_string_from
    b .La64_ft_ret
.La64_ft_nan:
    adrp x0, .La64_str_nan
    add x0, x0, :lo12:.La64_str_nan
    mov x1, 3
    bl yev_rt_string_from
    b .La64_ft_ret
.La64_ft_inf:
    cmp x19, 0
    b.lt .La64_ft_neg_inf
    adrp x0, .La64_str_inf
    add x0, x0, :lo12:.La64_str_inf
    mov x1, 3
    bl yev_rt_string_from
    b .La64_ft_ret
.La64_ft_neg_inf:
    adrp x0, .La64_str_neg_inf
    add x0, x0, :lo12:.La64_str_neg_inf
    mov x1, 4
    bl yev_rt_string_from
.La64_ft_ret:
    ldr x19, [sp, 144]
    ldr x20, [sp, 152]
    ldp x29, x30, [sp], 160
    ret

# ---- platform builtins ----
    .globl yev_rt_input
yev_rt_input:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x0, 4097
    bl yev_rt_alloc_zero
    mov x19, x0
    adrp x2, :got:yev_rt_stdin_var
    ldr x2, [x2, :got_lo12:yev_rt_stdin_var]
    ldr x2, [x2]
    mov x1, 4097
    bl fgets
    cbz x0, .La64_in_empty
    mov x0, x19
    bl strlen
    mov x2, x0
.La64_in_strip:
    cmp x2, 0
    b.le .La64_in_make
    sub x3, x2, 1
    ldrb w4, [x19, x3]
    cmp w4, 10
    b.eq .La64_in_dec
    cmp w4, 13
    b.ne .La64_in_make
.La64_in_dec:
    sub x2, x2, 1
    b .La64_in_strip
.La64_in_make:
    mov x0, x19
    mov x1, x2
    bl yev_rt_string_from
    b .La64_in_ret
.La64_in_empty:
    adrp x0, .Lstr_empty
    add x0, x0, :lo12:.Lstr_empty
    mov x1, 0
    bl yev_rt_string_from
.La64_in_ret:
    str x0, [sp, 24]
    mov x0, x19
    bl yev_rt_free
    ldr x0, [sp, 24]
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_env
yev_rt_env:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    ldr x0, [x0]
    bl getenv
    cbz x0, .La64_env_none
    mov x19, x0
    bl strlen
    mov x1, x0
    mov x0, x19
    bl yev_rt_string_from
    mov x19, x0
    mov x0, 16
    bl yev_rt_alloc_zero
    mov x1, 1
    str x1, [x0]
    str x19, [x0, 8]
    b .La64_env_ret
.La64_env_none:
    mov x0, 16
    bl yev_rt_alloc_zero
    str xzr, [x0]
.La64_env_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_time_ms
yev_rt_time_ms:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    mov x0, 0
    add x1, sp, 16
    bl clock_gettime
    ldr x0, [sp, 16]
    mov x2, 1000
    mul x0, x0, x2
    ldr x1, [sp, 24]
    mov x2, 0x4240
    movk x2, 0xF, lsl 16
    udiv x1, x1, x2
    add x0, x0, x1
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_monotonic_ms
yev_rt_monotonic_ms:
    // CLOCK_MONOTONIC (1) via libc clock_gettime.
    stp x29, x30, [sp, -32]!
    mov x29, sp
    mov x0, 1
    add x1, sp, 16
    bl clock_gettime
    ldr x0, [sp, 16]
    mov x2, 1000
    mul x0, x0, x2
    ldr x1, [sp, 24]
    mov x2, 0x4240
    movk x2, 0xF, lsl 16
    udiv x1, x1, x2
    add x0, x0, x1
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_os_random
yev_rt_os_random:
    // x0 = n -> String of n bytes from the OS CSPRNG
    // (getrandom syscall 278 on AArch64 Linux/Android, flags=0).
    // n <= 0 or n > 1048576, or any failure, returns the empty
    // string; callers MUST check the length (std/crypto.yev does).
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    cmp x0, 0
    b.le .La64_osr_empty
    mov x1, 1048576
    cmp x0, x1
    b.gt .La64_osr_empty
    mov x19, x0
    bl yev_rt_alloc_zero
    mov x20, x0
    mov x21, 0
.La64_osr_loop:
    cmp x21, x19
    b.hs .La64_osr_done
    add x0, x20, x21
    sub x1, x19, x21
    mov x2, 0
    mov x8, 278
    svc 0
    cmn x0, 4
    b.eq .La64_osr_loop
    cmp x0, 0
    b.le .La64_osr_empty
    add x21, x21, x0
    b .La64_osr_loop
.La64_osr_done:
    mov x0, x20
    mov x1, x19
    bl yev_rt_string_from
    b .La64_osr_ret
.La64_osr_empty:
    adrp x0, .La64_osr_empty_str
    add x0, x0, :lo12:.La64_osr_empty_str
    mov x1, 0
    bl yev_rt_string_from
.La64_osr_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret
    .section .rodata
.La64_osr_empty_str: .asciz ""
    .text

    .globl yev_rt_sleep_ms
yev_rt_sleep_ms:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    cmp x0, 0
    b.le .La64_sleep_done
    mov x2, 1000
    udiv x1, x0, x2
    msub x3, x1, x2, x0
    str x1, [sp, 16]
    mov x2, 0x4240
    movk x2, 0xF, lsl 16
    mul x3, x3, x2
    str x3, [sp, 24]
    add x0, sp, 16
    add x1, sp, 32
.La64_sleep_again:
    bl nanosleep
    cmp w0, 0
    b.eq .La64_sleep_out
    // closure56-d: any nanosleep failure looped, copying
    // the (only-on-EINTR-written) rem timespec back as
    // the request -- garbage/hang on a non-EINTR error.
    // The x86-64 twins retry only on -EINTR; match them.
    bl yev_rt_errno_location
    ldr w0, [x0]
    cmp w0, 4
    b.ne .La64_sleep_out
    bl yev_rt_recover_safepoint
    // EINTR: rem (at sp+32) becomes the new request.
    ldr x2, [sp, 32]
    str x2, [sp, 16]
    ldr x2, [sp, 40]
    str x2, [sp, 24]
    add x0, sp, 16
    add x1, sp, 32
    b .La64_sleep_again
.La64_sleep_out:
.La64_sleep_done:
    mov x0, 0
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_file_exists
yev_rt_file_exists:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x0, [x0]
    mov x1, 0
    bl access
    cmp x0, 0
    cset x0, eq
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_append_file
yev_rt_append_file:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x1
    ldr x0, [x0]
    adrp x1, .La64_mode_ab
    add x1, x1, :lo12:.La64_mode_ab
    bl fopen
    cbz x0, .La64_af_fail
    str x0, [sp, 24]
    ldr x0, [x19]
    mov x1, 1
    ldr x2, [x19, 8]
    ldr x3, [sp, 24]
    bl fwrite
    ldr x2, [x19, 8]
    cmp x0, x2
    cset x19, eq
    ldr x0, [sp, 24]
    bl fclose
    cmp w0, 0
    b.eq .La64_af_close_ok
    mov x19, 0
.La64_af_close_ok:
    mov x0, x19
    b .La64_af_ret
.La64_af_fail:
    mov x0, 0
.La64_af_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_remove_file
yev_rt_remove_file:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x0, [x0]
    bl remove
    cmp x0, 0
    cset x0, eq
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_byte_string
yev_rt_byte_string:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    strb w0, [sp, 16]
    add x0, sp, 16
    mov x1, 1
    bl yev_rt_string_from
    ldp x29, x30, [sp], 32
    ret
    .globl yev_rt_char_string
yev_rt_char_string:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    // invalid code points become U+FFFD
    cmp x0, 0
    b.lt .La64_char_repl
    movz x1, 0xffff
    movk x1, 0x10, lsl 16
    cmp x0, x1
    b.gt .La64_char_repl
    mov x1, 0xD800
    cmp x0, x1
    b.lt .La64_char_encode
    mov x1, 0xDFFF
    cmp x0, x1
    b.gt .La64_char_encode
.La64_char_repl:
    mov x0, 0xFFFD
.La64_char_encode:
    cmp x0, 0x80
    b.lt .La64_char_1
    cmp x0, 0x800
    b.lt .La64_char_2
    mov x1, 0x10000
    cmp x0, x1
    b.lt .La64_char_3
    // 4 bytes
    lsr x1, x0, 18
    orr x1, x1, 0xF0
    strb w1, [sp, 16]
    lsr x1, x0, 12
    and x1, x1, 0x3F
    orr x1, x1, 0x80
    strb w1, [sp, 17]
    lsr x1, x0, 6
    and x1, x1, 0x3F
    orr x1, x1, 0x80
    strb w1, [sp, 18]
    and x1, x0, 0x3F
    orr x1, x1, 0x80
    strb w1, [sp, 19]
    mov x1, 4
    b .La64_char_make
.La64_char_3:
    lsr x1, x0, 12
    orr x1, x1, 0xE0
    strb w1, [sp, 16]
    lsr x1, x0, 6
    and x1, x1, 0x3F
    orr x1, x1, 0x80
    strb w1, [sp, 17]
    and x1, x0, 0x3F
    orr x1, x1, 0x80
    strb w1, [sp, 18]
    mov x1, 3
    b .La64_char_make
.La64_char_2:
    lsr x1, x0, 6
    orr x1, x1, 0xC0
    strb w1, [sp, 16]
    and x1, x0, 0x3F
    orr x1, x1, 0x80
    strb w1, [sp, 17]
    mov x1, 2
    b .La64_char_make
.La64_char_1:
    strb w0, [sp, 16]
    mov x1, 1
.La64_char_make:
    add x0, sp, 16
    bl yev_rt_string_from
    ldp x29, x30, [sp], 32
    ret

# ---- TCP (real, via libc sockets) ----
    .globl yev_rt_tcp_connect
yev_rt_tcp_connect:
    b yev_a64_tcp_connect_impl

inet_pton_wrap:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    mov x2, x1
    mov x1, x0
    mov x0, 2
    bl inet_pton
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_tcp_listen
yev_rt_tcp_listen:
    b yev_a64_tcp_listen_impl

    .globl yev_rt_tcp_accept
yev_rt_tcp_accept:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    mov x1, 0
    mov x2, 0
    bl accept
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_tcp_send
yev_rt_tcp_send:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    ldr x20, [x1]
    ldr x21, [x1, 8]
.La64_ts_loop:
    cbz x21, .La64_ts_ok
    mov x0, x19
    mov x1, x20
    mov x2, x21
    mov x3, 16384
    bl send
    cmp x0, 0
    b.le .La64_ts_fail
    add x20, x20, x0
    sub x21, x21, x0
    b .La64_ts_loop
.La64_ts_ok:
    mov x0, 1
    b .La64_ts_ret
.La64_ts_fail:
    mov x0, 0
.La64_ts_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_tcp_recv
yev_rt_tcp_recv:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    str x0, [sp, 24]
    mov x0, 4096
    bl yev_rt_alloc_zero
    mov x19, x0
    ldr x0, [sp, 24]
    mov x1, x19
    mov x2, 4096
    mov x3, 0
    bl recv
    cmp x0, 0
    b.ge .La64_tr_ok
    bl yev_a64_record_errno
    mov x0, 0
.La64_tr_ok:
    mov x1, x0
    mov x0, x19
    bl yev_rt_string_from
    str x0, [sp, 24]
    mov x0, x19
    bl yev_rt_free
    ldr x0, [sp, 24]
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_tcp_close
yev_rt_tcp_close:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    bl close
    cmp x0, 0
    cset x0, eq
    ldp x29, x30, [sp], 16
    ret

# ---- list methods ----
.La64_none_box:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    mov x0, 16
    bl yev_rt_alloc_zero
    str xzr, [x0]
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_list_pop
yev_rt_list_pop:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    ldr x1, [x0, 8]
    cbz x1, .La64_pop_none
    sub x1, x1, 1
    str x1, [x0, 8]
    ldr x2, [x0]
    ldr x19, [x2, x1, lsl 3]
    mov x0, 16
    bl yev_rt_alloc_zero
    mov x1, 1
    str x1, [x0]
    str x19, [x0, 8]
    b .La64_pop_ret
.La64_pop_none:
    bl .La64_none_box
.La64_pop_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_list_get_opt
yev_rt_list_get_opt:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    cmp x1, 0
    b.lt .La64_go_none
    ldr x2, [x0, 8]
    cmp x1, x2
    b.ge .La64_go_none
    ldr x2, [x0]
    ldr x19, [x2, x1, lsl 3]
    mov x0, 16
    bl yev_rt_alloc_zero
    mov x1, 1
    str x1, [x0]
    str x19, [x0, 8]
    b .La64_go_ret
.La64_go_none:
    bl .La64_none_box
.La64_go_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_list_remove
yev_rt_list_remove:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    cmp x20, 0
    b.lt .La64_rm_none
    ldr x2, [x19, 8]
    cmp x20, x2
    b.ge .La64_rm_none
    ldr x2, [x19]
    ldr x21, [x2, x20, lsl 3]
.La64_rm_shift:
    add x3, x20, 1
    ldr x2, [x19, 8]
    cmp x3, x2
    b.ge .La64_rm_done
    ldr x2, [x19]
    ldr x4, [x2, x3, lsl 3]
    str x4, [x2, x20, lsl 3]
    add x20, x20, 1
    b .La64_rm_shift
.La64_rm_done:
    ldr x2, [x19, 8]
    sub x2, x2, 1
    str x2, [x19, 8]
    mov x0, 16
    bl yev_rt_alloc_zero
    mov x1, 1
    str x1, [x0]
    str x21, [x0, 8]
    b .La64_rm_ret
.La64_rm_none:
    bl .La64_none_box
.La64_rm_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_list_insert
yev_rt_list_insert:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    cmp x20, 0
    b.lt .La64_ins_oob
    ldr x2, [x19, 8]
    cmp x20, x2
    b.le .La64_ins_hi
.La64_ins_oob:
    adrp x0, .Lmsg_oob
    add x0, x0, :lo12:.Lmsg_oob
    bl yev_rt_die
.La64_ins_hi:
    mov x0, x19
    mov x1, 0
    bl yev_rt_list_push
    ldr x3, [x19, 8]
    sub x3, x3, 1
.La64_ins_shift:
    cmp x3, x20
    b.le .La64_ins_store
    ldr x2, [x19]
    sub x4, x3, 1
    ldr x4, [x2, x4, lsl 3]
    str x4, [x2, x3, lsl 3]
    sub x3, x3, 1
    b .La64_ins_shift
.La64_ins_store:
    ldr x2, [x19]
    str x21, [x2, x20, lsl 3]
    mov x0, 0
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_list_clear
yev_rt_list_clear:
    str xzr, [x0, 8]
    mov x0, 0
    ret

// list_resize: x0=list, x1=n, x2=value bits. Sets len to
// max(n, 0), growing capacity in one realloc (pre-sizing:
// closure46-perf). New elements are filled with value.
    .globl yev_rt_list_resize
yev_rt_list_resize:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    cmp x20, 0
    b.ge .La64_resize_cap
    mov x20, 0
.La64_resize_cap:
    // closure56-d: n*8 wrapped for n >= 2^61, so
    // realloc(0) succeeded, cap became n, and the fill
    // loop wrote through the heap (verified hang /
    // corruption on the x86-64 twin). Above 2^39
    // elements the byte size is past the allocator's
    // 2^42 cap: die cleanly as OOM, like alloc_zero.
    mov x9, 1
    lsl x9, x9, 39
    cmp x20, x9
    b.hi .Loom
    ldr x3, [x19, 16]
    cmp x20, x3
    b.le .La64_resize_fill
    ldr x0, [x19]
    lsl x1, x20, 3
    bl yev_rt_realloc
    cbz x0, .Loom
    str x0, [x19]
    str x20, [x19, 16]
.La64_resize_fill:
    ldr x3, [x19, 8]
    ldr x4, [x19]
.La64_resize_loop:
    cmp x3, x20
    b.ge .La64_resize_done
    str x21, [x4, x3, lsl 3]
    add x3, x3, 1
    b .La64_resize_loop
.La64_resize_done:
    str x20, [x19, 8]
    mov x0, 0
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

// list_copy_int: x0=list -> x0=new List<Int>. Native
// memcpy clone (frame buffers are megabytes; a YEV push
// loop cost tens of ms per phone frame).
    .globl yev_rt_list_copy_int
yev_rt_list_copy_int:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    ldr x20, [x19, 8]
    mov x9, 1
    lsl x9, x9, 39
    cmp x20, x9
    b.hi .Loom
    mov x0, 24
    bl yev_rt_alloc_zero
    mov x21, x0
    cbz x20, .La64_copy_done
    lsl x0, x20, 3
    bl yev_rt_alloc_zero
    str x0, [x21]
    str x20, [x21, 8]
    str x20, [x21, 16]
    ldr x1, [x19]
    lsl x2, x20, 3
    bl memcpy
.La64_copy_done:
    mov x0, x21
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

// list_fill_range: x0=list, x1=start, x2=count, x3=value.
// Fills [start, start+count) clamped to bounds; never grows.
    .globl yev_rt_list_fill_range
yev_rt_list_fill_range:
    ldr x4, [x0, 8]
    cmp x1, 0
    b.ge .La64_fill_start_ok
    add x2, x2, x1
    mov x1, 0
.La64_fill_start_ok:
    cmp x2, 0
    b.le .La64_fill_done
    cmp x1, x4
    b.ge .La64_fill_done
    sub x5, x4, x1
    cmp x2, x5
    b.le .La64_fill_count_ok
    mov x2, x5
.La64_fill_count_ok:
    ldr x4, [x0]
    add x4, x4, x1, lsl 3
    mov x5, 0
.La64_fill_loop:
    cmp x5, x2
    b.ge .La64_fill_done
    str x3, [x4, x5, lsl 3]
    add x5, x5, 1
    b .La64_fill_loop
.La64_fill_done:
    mov x0, 0
    ret

    .globl yev_rt_list_contains_int
yev_rt_list_contains_int:
    mov x2, 0
    ldr x3, [x0, 8]
    ldr x0, [x0]
.La64_lci_loop:
    cmp x2, x3
    b.ge .La64_lci_no
    ldr x4, [x0, x2, lsl 3]
    cmp x4, x1
    b.eq .La64_lci_yes
    add x2, x2, 1
    b .La64_lci_loop
.La64_lci_yes:
    mov x0, 1
    ret
.La64_lci_no:
    mov x0, 0
    ret

    .globl yev_rt_list_contains_string
yev_rt_list_contains_string:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    mov x21, 0
.La64_lcs_loop:
    ldr x2, [x19, 8]
    cmp x21, x2
    b.ge .La64_lcs_no
    ldr x2, [x19]
    ldr x0, [x2, x21, lsl 3]
    mov x1, x20
    bl yev_rt_string_eq
    cbnz x0, .La64_lcs_yes
    add x21, x21, 1
    b .La64_lcs_loop
.La64_lcs_yes:
    mov x0, 1
    b .La64_lcs_ret
.La64_lcs_no:
    mov x0, 0
.La64_lcs_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

# ---- string methods ----
    .globl yev_rt_string_starts_with
yev_rt_string_starts_with:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    ldr x2, [x1, 8]
    ldr x3, [x0, 8]
    cmp x2, x3
    b.hi .La64_sw_no
    mov x19, x2
    ldr x0, [x0]
    ldr x1, [x1]
    mov x2, x19
    bl memcmp
    cmp x0, 0
    cset x0, eq
    b .La64_sw_ret
.La64_sw_no:
    mov x0, 0
.La64_sw_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_string_ends_with
yev_rt_string_ends_with:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    ldr x2, [x1, 8]
    ldr x3, [x0, 8]
    cmp x2, x3
    b.hi .La64_ew_no
    mov x19, x2
    ldr x0, [x0]
    sub x3, x3, x2
    add x0, x0, x3
    ldr x1, [x1]
    mov x2, x19
    bl memcmp
    cmp x0, 0
    cset x0, eq
    b .La64_ew_ret
.La64_ew_no:
    mov x0, 0
.La64_ew_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_string_contains
yev_rt_string_contains:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x2, [x1, 8]
    cbz x2, .La64_sc_yes
    ldr x0, [x0]
    ldr x1, [x1]
    bl strstr
    cmp x0, 0
    cset x0, ne
    b .La64_sc_ret
.La64_sc_yes:
    mov x0, 1
.La64_sc_ret:
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_string_trim
yev_rt_string_trim:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, 0
    ldr x21, [x19, 8]
.La64_trim_lo:
    cmp x20, x21
    b.ge .La64_trim_make
    ldr x0, [x19]
    ldrb w1, [x0, x20]
    cmp w1, 32
    b.eq .La64_trim_lo_inc
    cmp w1, 9
    b.eq .La64_trim_lo_inc
    cmp w1, 10
    b.eq .La64_trim_lo_inc
    cmp w1, 13
    b.ne .La64_trim_hi
.La64_trim_lo_inc:
    add x20, x20, 1
    b .La64_trim_lo
.La64_trim_hi:
    cmp x21, x20
    b.le .La64_trim_make
    ldr x0, [x19]
    sub x2, x21, 1
    ldrb w1, [x0, x2]
    cmp w1, 32
    b.eq .La64_trim_hi_dec
    cmp w1, 9
    b.eq .La64_trim_hi_dec
    cmp w1, 10
    b.eq .La64_trim_hi_dec
    cmp w1, 13
    b.ne .La64_trim_make
.La64_trim_hi_dec:
    sub x21, x21, 1
    b .La64_trim_hi
.La64_trim_make:
    ldr x0, [x19]
    add x0, x0, x20
    sub x1, x21, x20
    bl yev_rt_string_from
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_string_upper
yev_rt_string_upper:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    bl yev_rt_string_clone
    mov x19, x0
    mov x2, 0
.La64_up_loop:
    ldr x3, [x19, 8]
    cmp x2, x3
    b.ge .La64_up_done
    ldr x0, [x19]
    ldrb w1, [x0, x2]
    cmp w1, 97
    b.lo .La64_up_next
    cmp w1, 122
    b.hi .La64_up_next
    sub w1, w1, 32
    strb w1, [x0, x2]
.La64_up_next:
    add x2, x2, 1
    b .La64_up_loop
.La64_up_done:
    mov x0, x19
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_string_lower
yev_rt_string_lower:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    bl yev_rt_string_clone
    mov x19, x0
    mov x2, 0
.La64_lo_loop:
    ldr x3, [x19, 8]
    cmp x2, x3
    b.ge .La64_lo_done
    ldr x0, [x19]
    ldrb w1, [x0, x2]
    cmp w1, 65
    b.lo .La64_lo_next
    cmp w1, 90
    b.hi .La64_lo_next
    add w1, w1, 32
    strb w1, [x0, x2]
.La64_lo_next:
    add x2, x2, 1
    b .La64_lo_loop
.La64_lo_done:
    mov x0, x19
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_string_repeat
yev_rt_string_repeat:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x19, x0
    mov x20, x1
    cmp x20, 0
    b.gt .La64_rep_pos
    ldr x0, [x19]
    mov x1, 0
    bl yev_rt_string_from
    b .La64_rep_ret
.La64_rep_pos:
    ldr x0, [x19, 8]
    cbz x0, .La64_rep_zero_len
    mov x1, 2147483647
    udiv x1, x1, x0
    cmp x20, x1
    b.hi .Loom
    mul x0, x0, x20
    b .La64_rep_len_ok
.La64_rep_zero_len:
    mov x0, 0
.La64_rep_len_ok:
    str x0, [sp, 48]
    mov x0, 24
    bl yev_rt_alloc_zero
    mov x21, x0
    ldr x0, [sp, 48]
    str x0, [x21, 8]
    str x0, [x21, 16]
    add x0, x0, 1
    bl yev_rt_alloc_zero
    cbz x0, .Loom
    str x0, [x21]
    // closure57-d: "".repeat(huge) looped count times
    // copying 0 bytes -- an unbounded hang. Empty
    // stays empty (see x86-64 note).
    ldr x0, [x19, 8]
    cbz x0, .La64_rep_done
    mov x22, 0
.La64_rep_loop:
    cmp x22, x20
    b.ge .La64_rep_done
    ldr x0, [x21]
    ldr x1, [x19, 8]
    mul x1, x1, x22
    add x0, x0, x1
    ldr x1, [x19]
    ldr x2, [x19, 8]
    bl memcpy
    add x22, x22, 1
    b .La64_rep_loop
.La64_rep_done:
    ldr x0, [x21]
    ldr x1, [x21, 8]
    strb wzr, [x0, x1]
    mov x0, x21
.La64_rep_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 64
    ret

# ---- spawn/join via pthreads ----
# handle: { done, result, closure, pthread_t }
.La64_thread_main:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    // closure55-d: optional Android thread-start hook
    // (same weak-symbol pattern as the log sinks). The
    // bridge installs a per-thread signal alt stack so a
    // stack-overflow SIGSEGV in a spawned task still runs
    // the crash handler and writes its record; without
    // one, SA_ONSTACK has no stack to switch to on this
    // thread and the process dies unrecorded (main,
    // bridge and sensor threads already install theirs).
    // Host builds leave the weak symbol NULL.
    adrp x9, :got:yev_rt_android_thread_start
    ldr x9, [x9, :got_lo12:yev_rt_android_thread_start]
    cbz x9, .La64_tm_no_hook
    blr x9
.La64_tm_no_hook:
    add x0, sp, 32
    mov x1, x19
    bl yev_gc_thread_register
    ldr x0, [x19, 16]
    ldr x1, [x0]
    blr x1
    ldr x2, [x19, 32]
    cbz x2, .La64_tm_int
    fmov x0, d0
.La64_tm_int:
    str x0, [x19, 8]
    bl yev_gc_thread_exit
    mov x0, 1
    str x0, [x19]
    mov x0, 0
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_spawn
yev_rt_spawn:
    mov x9, 0
    b .La64_spawn_common
    .globl yev_rt_spawn_float
yev_rt_spawn_float:
    mov x9, 1
.La64_spawn_common:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    str x9, [sp, 24]
    bl yev_gc_spawn_begin
    mov x0, 40
    bl yev_rt_alloc_zero
    str x19, [x0, 16]
    ldr x9, [sp, 24]
    str x9, [x0, 32]
    str x0, [sp, 24]
    // closure49-d: 8 MiB stack, like the bridge threads.
    // pthread_create with a NULL attr inherits bionic's
    // 1 MiB default on Android, far below the host stack
    // YEV call chains are exercised on: a spawned task
    // doing deep layout/text recursion overflowed into
    // SIGSEGV long before the depth guard. pthread_attr_t
    // is 56 bytes on bionic and glibc; reserve 128.
    sub sp, sp, 128
    mov x0, sp
    bl pthread_attr_init
    cmp x0, 0
    // closure54-d: attr_init failure used to fall through
    // to a NULL-attr pthread_create -- bionic's 1 MiB
    // default stack, the exact overflow closure49-d/53-d
    // fixed for the setstacksize path. Fail the spawn.
    b.ne .La64_spawn_fail
    mov x0, sp
    mov x1, 8
    lsl x1, x1, 20
    bl pthread_attr_setstacksize
    // closure53-d: unchecked, a failed setstacksize
    // silently spawned on bionic's 1 MiB default -- the
    // exact overflow closure49-d fixed. Fail the spawn
    // (join of the null handle returns 0) instead.
    cmp x0, 0
    b.ne .La64_spawn_attr_fail
    ldr x0, [sp, 128 + 24]
    add x0, x0, 24
    mov x1, sp
    adrp x2, .La64_thread_main
    add x2, x2, :lo12:.La64_thread_main
    ldr x3, [sp, 128 + 24]
    bl pthread_create
    mov x19, x0
    mov x0, sp
    bl pthread_attr_destroy
    add sp, sp, 128
    cmp x19, 0
    b.ne .La64_spawn_fail
    b .La64_spawn_created
.La64_spawn_attr_fail:
    mov x0, sp
    bl pthread_attr_destroy
    add sp, sp, 128
    b .La64_spawn_fail
.La64_spawn_created:
    ldr x0, [sp, 24]
    b .La64_spawn_ret
.La64_spawn_fail:
    bl yev_gc_spawn_abort
    mov x0, 0
.La64_spawn_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_join_float
yev_rt_join_float:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    bl yev_rt_join
    fmov d0, x0
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_join
yev_rt_join:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    cbz x19, .La64_join_zero
    ldr x0, [x19, 24]
    mov x1, 0
    bl pthread_join
    ldr x0, [x19, 8]
    str x0, [sp, 24]
    mov x0, x19
    bl yev_gc_thread_clear
    ldr x0, [sp, 24]
    b .La64_join_ret
.La64_join_zero:
    mov x0, 0
.La64_join_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_task_done
yev_rt_task_done:
    cbz x0, .La64_task_done_yes
    ldr x0, [x0]
    ret
.La64_task_done_yes:
    mov x0, 1
    ret

    .section .rodata
.La64_fmt_float6: .asciz "%.6f"
.La64_fmt_float_e: .asciz "%.6e"
.La64_str_nan: .asciz "NaN"
.La64_str_inf: .asciz "inf"
.La64_str_neg_inf: .asciz "-inf"
.La64_mode_ab:    .asciz "ab"

# ---- wave 11 runtime primitives: UDP, socket timeouts, rename,
# ---- fsync (file + directory), advisory file locking.
# ---- AArch64 via libc (bionic/glibc), same surface and
# ---- semantics as the x86-64 runtimes. Hosts are "localhost"
# ---- or a dotted IPv4 literal, exactly like tcp_connect here
# ---- (inet_pton; no DNS, no IPv6 yet).
    .text

# sockaddr: x0 = dest (16 bytes), x1 = packed addr, x2 = port.
# Clobbers x3. Leaf.
yev_w11_sockaddr:
    str xzr, [x0]
    str xzr, [x0, 8]
    mov w3, 2
    strh w3, [x0]
    rev16 w3, w2
    strh w3, [x0, 2]
    str w1, [x0, 4]
    ret

# parse_host: x0 = &String host, x1 = dest addr (4 bytes)
# -> x0 = Bool. "localhost" or inet_pton dotted IPv4.
yev_w11_parse_host:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    ldr x0, [x19, 8]
    cmp x0, 9
    b.ne .La64_w11_pton
    ldr x0, [x19]
    adrp x1, .La64_str_localhost
    add x1, x1, :lo12:.La64_str_localhost
    mov x2, 9
    bl memcmp
    cbnz w0, .La64_w11_pton
    movz w0, 0x007f
    movk w0, 0x0100, lsl 16
    str w0, [x20]
    mov x0, 1
    b .La64_w11_ph_ret
.La64_w11_pton:
    ldr x0, [x19]
    mov x1, x20
    bl inet_pton_wrap
    cmp w0, 1
    cset x0, eq
.La64_w11_ph_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 32
    ret

# peer table: 4096 direct-mapped slots of 16 bytes
#   +0  fd + 1 (0 = empty)
#   +8  packed addr (low 32) | port << 32
# Same design as x86-64: records the sender of the last
# datagram received on a socket; connected sockets are
# answered from getpeername first.
yev_w11_peer_record:
    # x0 = fd, x1 = sockaddr_in*
    ldrh w2, [x1]
    cmp w2, 2
    b.ne .La64_w11_pr_done
    and x2, x0, 4095
    adrp x3, yev_w11_udp_peers
    add x3, x3, :lo12:yev_w11_udp_peers
    add x2, x3, x2, lsl 4
    add x3, x0, 1
    str x3, [x2]
    ldr w3, [x1, 4]
    str x3, [x2, 8]
    ldrh w3, [x1, 2]
    rev16 w3, w3
    lsl x3, x3, 32
    ldr x4, [x2, 8]
    orr x4, x4, x3
    str x4, [x2, 8]
.La64_w11_pr_done:
    ret

# peer_lookup: x0 = fd -> x0 = packed addr or -1,
# x1 = port or -1.
yev_w11_peer_lookup:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    cmp x19, 0
    b.lt .La64_w11_pl_none
    mov x0, 16
    str x0, [sp, 40]
    mov x0, x19
    add x1, sp, 24
    add x2, sp, 40
    bl getpeername
    cbnz w0, .La64_w11_pl_table
    ldrh w0, [sp, 24]
    cmp w0, 2
    b.ne .La64_w11_pl_table
    ldr w0, [sp, 28]
    ldrh w1, [sp, 26]
    rev16 w1, w1
    b .La64_w11_pl_ret
.La64_w11_pl_table:
    and x0, x19, 4095
    adrp x1, yev_w11_udp_peers
    add x1, x1, :lo12:yev_w11_udp_peers
    add x0, x1, x0, lsl 4
    ldr x1, [x0]
    add x2, x19, 1
    cmp x1, x2
    b.ne .La64_w11_pl_none
    ldr x1, [x0, 8]
    lsr x1, x1, 32
    ldr w0, [x0, 8]
    b .La64_w11_pl_ret
.La64_w11_pl_none:
    mov x0, -1
    mov x1, -1
.La64_w11_pl_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 48
    ret

# format_ipv4: x0 = packed addr -> dotted String*
yev_w11_format_ipv4:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    add x20, sp, 40
    mov x21, 0
.La64_w11_fmt_octet:
    and x0, x19, 255
    lsr x19, x19, 8
    cmp x0, 100
    b.lo .La64_w11_fmt_check10
    mov x1, 100
    udiv x2, x0, x1
    msub x0, x2, x1, x0
    add w2, w2, 48
    strb w2, [x20], 1
    b .La64_w11_fmt_tens
.La64_w11_fmt_check10:
    cmp x0, 10
    b.lo .La64_w11_fmt_single
.La64_w11_fmt_tens:
    mov x1, 10
    udiv x2, x0, x1
    msub x0, x2, x1, x0
    add w2, w2, 48
    strb w2, [x20], 1
.La64_w11_fmt_single:
    add w0, w0, 48
    strb w0, [x20], 1
    add x21, x21, 1
    cmp x21, 4
    b.hs .La64_w11_fmt_done
    mov w0, 46
    strb w0, [x20], 1
    b .La64_w11_fmt_octet
.La64_w11_fmt_done:
    add x0, sp, 40
    sub x1, x20, x0
    bl yev_rt_string_from
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 64
    ret

yev_w11_empty_string:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    adrp x0, .La64_w11_empty
    add x0, x0, :lo12:.La64_w11_empty
    mov x1, 0
    bl yev_rt_string_from
    ldp x29, x30, [sp], 16
    ret

# set_timeout: x0 = fd, x1 = timeout_ms -> Bool. Sets both
# SO_RCVTIMEO and SO_SNDTIMEO; 0 clears (blocking), negative
# is refused.
yev_w11_set_timeout:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    cmp x0, 0
    b.lt .La64_w11_st_fail
    cmp x1, 0
    b.lt .La64_w11_st_fail
    mov x19, x0
    mov x2, 1000
    udiv x3, x1, x2
    msub x4, x3, x2, x1
    mul x4, x4, x2
    str x3, [sp, 24]
    str x4, [sp, 32]
    mov x0, x19
    mov x1, 1
    mov x2, 20
    add x3, sp, 24
    mov x4, 16
    bl setsockopt
    cbnz w0, .La64_w11_st_fail
    mov x0, x19
    mov x1, 1
    mov x2, 21
    add x3, sp, 24
    mov x4, 16
    bl setsockopt
    cbnz w0, .La64_w11_st_fail
    mov x0, 1
    b .La64_w11_st_ret
.La64_w11_st_fail:
    mov x0, 0
.La64_w11_st_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_tcp_set_timeout
yev_rt_tcp_set_timeout:
    b yev_w11_set_timeout
    .globl yev_rt_udp_set_timeout
yev_rt_udp_set_timeout:
    b yev_w11_set_timeout

# udp_bind: x0 = port (0 = ephemeral) -> fd or -1.
# INADDR_ANY, no SO_REUSEADDR (as Rust/Go).
    .globl yev_rt_udp_bind
yev_rt_udp_bind:
    b yev_a64_udp_bind_impl

# udp_connect: x0 = fd, x1 = &String host, x2 = port -> Bool
    .globl yev_rt_udp_connect
yev_rt_udp_connect:
    b yev_a64_udp_connect_impl

# udp_send: x0 = fd, x1 = &String data -> Bool, one datagram
# to the connected peer (empty data = zero-length datagram).
    .globl yev_rt_udp_send
yev_rt_udp_send:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    cmp x0, 0
    b.lt .La64_w11_us_fail
    ldr x20, [x1, 8]
    ldr x1, [x1]
    mov x2, x20
    mov x3, 0
    mov x4, 0
    mov x5, 0
    bl sendto
    cmp x0, x20
    cset x0, eq
    b .La64_w11_us_ret
.La64_w11_us_fail:
    mov x0, 0
.La64_w11_us_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 32
    ret

# udp_send_to: x0 = fd, x1 = &String host, x2 = port,
# x3 = &String data -> Bool
    .globl yev_rt_udp_send_to
yev_rt_udp_send_to:
    b yev_a64_udp_send_to_impl

# udp_recv / udp_recv_from: x0 = fd -> String, one whole
# datagram (binary-safe); "" on error/timeout. Both record
# the sender for udp_peer_host/port.
    .globl yev_rt_udp_recv
yev_rt_udp_recv:
    b yev_a64_udp_recv_impl
    .globl yev_rt_udp_recv_from
yev_rt_udp_recv_from:
    b yev_a64_udp_recv_impl

    .globl yev_rt_udp_peer_host
yev_rt_udp_peer_host:
    b yev_a64_udp_peer_host_impl

    .globl yev_rt_udp_peer_port
yev_rt_udp_peer_port:
    b yev_a64_udp_peer_port_impl

    .globl yev_rt_udp_local_port
yev_rt_udp_local_port:
    b yev_a64_udp_local_port_impl

    .globl yev_rt_udp_close
yev_rt_udp_close:
    b yev_a64_udp_close_impl

# rename_file: x0 = &String old, x1 = &String new -> Bool.
# rename(2): atomic replace within one filesystem.
    .globl yev_rt_rename_file
yev_rt_rename_file:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x0, [x0]
    ldr x1, [x1]
    bl rename
    cmp w0, 0
    cset x0, eq
    ldp x29, x30, [sp], 16
    ret

# is_dir: x0 = &String path -> Bool (O_DIRECTORY probe; the
# asm-generic O_DIRECTORY value is 16384, not x86-64's 65536).
yev_w11_is_dir:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    ldr x0, [x0]
    mov x1, 16384
    bl open
    cmp x0, 0
    b.lt .La64_w11_id_no
    bl close
    mov x0, 1
    b .La64_w11_id_ret
.La64_w11_id_no:
    mov x0, 0
.La64_w11_id_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

# fsync_path: x0 = &String path, x1 = open flags,
# x2 = 1 to reject directories -> Bool.
yev_w11_fsync_path:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    cbz x21, .La64_w11_fs_open
    mov x0, x19
    bl yev_w11_is_dir
    cbnz x0, .La64_w11_fs_fail
.La64_w11_fs_open:
    ldr x0, [x19]
    mov x1, x20
    bl open
    cmp x0, 0
    b.lt .La64_w11_fs_fail
    mov x19, x0
    bl fsync
    mov x20, x0
    mov x0, x19
    bl close
    cbnz w20, .La64_w11_fs_fail
    cbnz w0, .La64_w11_fs_fail
    mov x0, 1
    b .La64_w11_fs_ret
.La64_w11_fs_fail:
    mov x0, 0
.La64_w11_fs_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_fsync_file
yev_rt_fsync_file:
    mov x1, 0
    mov x2, 1
    b yev_w11_fsync_path
    .globl yev_rt_fsync_dir
yev_rt_fsync_dir:
    mov x1, 16384
    mov x2, 0
    b yev_w11_fsync_path

# file_try_lock: x0 = &String path -> handle (fd) or -1.
# Exclusive non-blocking flock on a file created if needed;
# held until file_unlock or process exit. Directories are
# refused.
    .globl yev_rt_file_try_lock
yev_rt_file_try_lock:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    bl yev_w11_is_dir
    cbnz x0, .La64_w11_lk_fail
    ldr x0, [x19]
    mov x1, 66
    mov x2, 420
    bl open
    cmp x0, 0
    b.ge .La64_w11_lk_have
    ldr x0, [x19]
    mov x1, 0
    bl open
    cmp x0, 0
    b.lt .La64_w11_lk_fail
.La64_w11_lk_have:
    mov x20, x0
    mov x1, 6
    bl flock
    cbnz w0, .La64_w11_lk_close_fail
    mov x0, x20
    b .La64_w11_lk_ret
.La64_w11_lk_close_fail:
    mov x0, x20
    bl close
.La64_w11_lk_fail:
    mov x0, -1
.La64_w11_lk_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret

# file_unlock: x0 = handle from file_try_lock -> Bool.
    .globl yev_rt_file_unlock
yev_rt_file_unlock:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    cmp x19, 0
    b.lt .La64_w11_ul_fail
    mov x1, 8
    bl flock
    mov x20, x0
    mov x0, x19
    bl close
    cbnz w20, .La64_w11_ul_fail
    cbnz w0, .La64_w11_ul_fail
    mov x0, 1
    b .La64_w11_ul_ret
.La64_w11_ul_fail:
    mov x0, 0
.La64_w11_ul_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 32
    ret

    .section .rodata
.La64_w11_empty: .asciz ""
    .section .bss
yev_w11_udp_peers: .zero 65536
    .text

# ---- wave 12 networking (AArch64, via libc): IPv6 +
# ---- hostname resolution (getaddrinfo: literals, localhost,
# ---- /etc/hosts and DNS via the platform resolver), UDP
# ---- data path/options, TCP options/timeouts/shutdown.
# ---- Same builtin surface and semantics as x86-64
# ---- (docs/deepen12-net.md); net_error_string wording is
# ---- the platform strerror here. Emission + clang assembly
# ---- are verified on the build host; execution needs an
# ---- AArch64 device/emulator (externally blocked here).
    .text

yev_a64_record_errno:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    bl yev_rt_errno_location
    ldr w0, [x0]
    adrp x1, yev_w12_last_error
    add x1, x1, :lo12:yev_w12_last_error
    str x0, [x1]
    ldp x29, x30, [sp], 16
    ret

yev_a64_clear_err:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    str xzr, [x0]
    ret

# host_cstr: x0 = &String, x1 = buf (256), x2 = want family
# -> x0 = NUL-terminated host ptr or 0. Strips [brackets];
# unwraps ::ffff:a.b.c.d to a.b.c.d when want family is IPv4.
yev_a64_host_cstr:
    ldr x3, [x0, 8]
    ldr x0, [x0]
    cmp x3, 255
    b.hi .La64_hc_fail
    cbz x3, .La64_hc_fail
    ldrb w4, [x0]
    cmp w4, 91
    b.ne .La64_hc_unwrap_check
    sub x4, x3, 1
    ldrb w5, [x0, x4]
    cmp w5, 93
    b.ne .La64_hc_unwrap_check
    add x0, x0, 1
    sub x3, x3, 2
.La64_hc_unwrap_check:
    cmp x2, 2
    b.ne .La64_hc_copy
    cmp x3, 8
    b.lo .La64_hc_copy
    // prefix "::ffff:" (case-insensitive f)
    ldrb w4, [x0]
    cmp w4, 58
    b.ne .La64_hc_copy
    ldrb w4, [x0, 1]
    cmp w4, 58
    b.ne .La64_hc_copy
    mov x4, 2
.La64_hc_ffff:
    cmp x4, 6
    b.hs .La64_hc_colon
    ldrb w5, [x0, x4]
    cmp w5, 102
    b.eq .La64_hc_ffff_next
    cmp w5, 70
    b.ne .La64_hc_copy
.La64_hc_ffff_next:
    add x4, x4, 1
    b .La64_hc_ffff
.La64_hc_colon:
    ldrb w4, [x0, 6]
    cmp w4, 58
    b.ne .La64_hc_copy
    add x0, x0, 7
    sub x3, x3, 7
.La64_hc_copy:
    mov x4, 0
.La64_hc_copy_loop:
    cmp x4, x3
    b.hs .La64_hc_done
    ldrb w5, [x0, x4]
    strb w5, [x1, x4]
    add x4, x4, 1
    b .La64_hc_copy_loop
.La64_hc_done:
    strb wzr, [x1, x3]
    mov x0, x1
    ret
.La64_hc_fail:
    mov x0, 0
    ret

# resolve: x0 = &String host or 0 (passive any), x1 = port,
# x2 = family (0/2/10), x3 = socktype, x4 = passive (0/1)
# -> x0 = addrinfo* (freeaddrinfo by caller) or 0.
# Frame: hints sp+16 (48), result sp+64, host buf sp+80
# (256), service buf sp+336 (16).
yev_a64_resolve:
    stp x29, x30, [sp, -368]!
    mov x29, sp
    str x19, [sp, 352]
    str x20, [sp, 360]
    mov x19, x0
    mov x20, x2
    str xzr, [sp, 16]
    str xzr, [sp, 24]
    str xzr, [sp, 32]
    str xzr, [sp, 40]
    str xzr, [sp, 48]
    str xzr, [sp, 56]
    mov x5, 0
    cbz x4, .La64_res_flags
    mov x5, 1
.La64_res_flags:
    cmp x20, 10
    b.ne .La64_res_hints
    orr x5, x5, 8
.La64_res_hints:
    str w5, [sp, 16]
    str w20, [sp, 20]
    str w3, [sp, 24]
    // service = decimal port
    add x6, sp, 336
    mov x7, x1
    mov x8, 10
    add x9, sp, 352
    strb wzr, [x9, -1]
    sub x9, x9, 1
.La64_res_svc:
    udiv x10, x7, x8
    msub x11, x10, x8, x7
    add w11, w11, 48
    sub x9, x9, 1
    strb w11, [x9]
    mov x7, x10
    cbnz x7, .La64_res_svc
    cbz x19, .La64_res_call_any
    mov x0, x19
    add x1, sp, 80
    mov x2, x20
    bl yev_a64_host_cstr
    cbz x0, .La64_res_fail
    // Dotted-quad lookalike that inet_pton rejects is not
    // a hostname (wildcard DNS would invent an answer).
    add x10, sp, 80
    mov x11, 0
.La64_res_quad:
    ldrb w12, [x10]
    cbz w12, .La64_res_quad_done
    cmp w12, 46
    b.eq .La64_res_quad_dot
    cmp w12, 48
    b.lo .La64_res_quad_no
    cmp w12, 57
    b.hi .La64_res_quad_no
    add x10, x10, 1
    b .La64_res_quad
.La64_res_quad_dot:
    mov x11, 1
    add x10, x10, 1
    b .La64_res_quad
.La64_res_quad_done:
    cbz x11, .La64_res_quad_no
    str x9, [sp, 48]
    mov x0, 2
    add x1, sp, 80
    add x2, sp, 56
    bl inet_pton
    ldr x9, [sp, 48]
    cmp w0, 1
    b.ne .La64_res_fail
.La64_res_quad_no:
    mov x1, x9
    add x2, sp, 16
    add x3, sp, 64
    bl getaddrinfo
    cbnz w0, .La64_res_fail
    ldr x0, [sp, 64]
    b .La64_res_ret
.La64_res_call_any:
    mov x0, 0
    mov x1, x9
    add x2, sp, 16
    add x3, sp, 64
    bl getaddrinfo
    cbnz w0, .La64_res_fail
    ldr x0, [sp, 64]
    b .La64_res_ret
.La64_res_fail:
    mov x0, 0
.La64_res_ret:
    ldr x19, [sp, 352]
    ldr x20, [sp, 360]
    ldp x29, x30, [sp], 368
    ret

# sock_family: x0 = fd -> family or 0
yev_a64_sock_family:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    mov x1, 28
    str x1, [sp, 48]
    add x1, sp, 16
    add x2, sp, 48
    bl getsockname
    cbnz w0, .La64_sf_fail
    ldrh w0, [sp, 16]
    b .La64_sf_ret
.La64_sf_fail:
    mov x0, 0
.La64_sf_ret:
    ldp x29, x30, [sp], 64
    ret

# set_opt: x0 fd, x1 level, x2 opt, x3 value -> Bool
yev_a64_set_opt:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64_so_fail
    str x3, [sp, 16]
    add x3, sp, 16
    mov x4, 4
    bl setsockopt
    cbnz w0, .La64_so_err
    mov x0, 1
    b .La64_so_ret
.La64_so_err:
    bl yev_a64_record_errno
.La64_so_fail:
    mov x0, 0
.La64_so_ret:
    ldp x29, x30, [sp], 32
    ret

# get_opt: x0 fd, x1 level, x2 opt -> Int or -1
yev_a64_get_opt:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64_w12go_fail
    str xzr, [sp, 16]
    mov x3, 4
    str x3, [sp, 24]
    add x3, sp, 16
    add x4, sp, 24
    bl getsockopt
    cbnz w0, .La64_w12go_err
    ldr w0, [sp, 16]
    b .La64_w12go_ret
.La64_w12go_err:
    bl yev_a64_record_errno
.La64_w12go_fail:
    mov x0, -1
.La64_w12go_ret:
    ldp x29, x30, [sp], 32
    ret

# set_timeout_opt: x0 fd, x1 opt (20/21), x2 ms -> Bool
yev_a64_set_timeout_opt:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    cmp x0, 0
    b.lt .La64_sto_fail
    cmp x2, 0
    b.lt .La64_sto_fail
    mov x19, x0
    mov x3, 1000
    udiv x4, x2, x3
    msub x5, x4, x3, x2
    mul x5, x5, x3
    str x4, [sp, 24]
    str x5, [sp, 32]
    mov x2, x1
    mov x0, x19
    mov x1, 1
    add x3, sp, 24
    mov x4, 16
    bl setsockopt
    cbnz w0, .La64_sto_err
    mov x0, 1
    b .La64_sto_ret
.La64_sto_err:
    bl yev_a64_record_errno
.La64_sto_fail:
    mov x0, 0
.La64_sto_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 48
    ret

# format_sockaddr: x0 = sockaddr, x1 = unwrap -> String*
yev_a64_format_sockaddr:
    stp x29, x30, [sp, -128]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    ldrh w0, [x19]
    cmp w0, 2
    b.eq .La64_fs_v4
    cmp w0, 10
    b.ne .La64_fs_empty
    cbz x20, .La64_fs_v6
    // mapped? bytes 8..17 zero, 18/19 = ff
    mov x2, 8
.La64_fs_map_check:
    cmp x2, 18
    b.hs .La64_fs_map_ff
    ldrb w3, [x19, x2]
    cbnz w3, .La64_fs_v6
    add x2, x2, 1
    b .La64_fs_map_check
.La64_fs_map_ff:
    ldrb w3, [x19, 18]
    cmp w3, 255
    b.ne .La64_fs_v6
    ldrb w3, [x19, 19]
    cmp w3, 255
    b.ne .La64_fs_v6
    mov x0, 2
    add x1, x19, 20
    add x2, sp, 32
    mov x3, 64
    bl inet_ntop
    cbz x0, .La64_fs_empty
    b .La64_fs_make
.La64_fs_v4:
    mov x0, 2
    add x1, x19, 4
    add x2, sp, 32
    mov x3, 64
    bl inet_ntop
    cbz x0, .La64_fs_empty
    b .La64_fs_make
.La64_fs_v6:
    mov x0, 10
    add x1, x19, 8
    add x2, sp, 32
    mov x3, 64
    bl inet_ntop
    cbz x0, .La64_fs_empty
    ldr w2, [x19, 24]
    cbz w2, .La64_fs_make
    // append %scope
    add x0, sp, 32
    bl strlen
    add x3, sp, 32
    add x3, x3, x0
    mov w4, 37
    strb w4, [x3], 1
    ldr w2, [x19, 24]
    add x5, sp, 112
    mov x6, 10
.La64_fs_scope:
    udiv x7, x2, x6
    msub x8, x7, x6, x2
    add w8, w8, 48
    sub x5, x5, 1
    strb w8, [x5]
    mov x2, x7
    cbnz x2, .La64_fs_scope
.La64_fs_scope_copy:
    add x6, sp, 112
    cmp x5, x6
    b.hs .La64_fs_scope_done
    ldrb w7, [x5], 1
    strb w7, [x3], 1
    b .La64_fs_scope_copy
.La64_fs_scope_done:
    strb wzr, [x3]
.La64_fs_make:
    add x0, sp, 32
    bl strlen
    mov x1, x0
    add x0, sp, 32
    bl yev_rt_string_from
    b .La64_fs_ret
.La64_fs_empty:
    bl yev_w11_empty_string
.La64_fs_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 128
    ret

# peer_local: x0 fd, x1 which (0 local, 1 peer),
# x2 out sockaddr (28) -> x0 family or 0, x1 port or -1
yev_a64_peer_local:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x2
    mov x20, x1
    mov x3, 28
    str x3, [sp, 32]
    mov x1, x19
    add x2, sp, 32
    cbz x20, .La64_pl_local
    bl getpeername
    b .La64_pl_check
.La64_pl_local:
    bl getsockname
.La64_pl_check:
    cbnz w0, .La64_pl_err
    ldrh w0, [x19]
    ldrh w1, [x19, 2]
    rev16 w1, w1
    b .La64_pl_ret
.La64_pl_err:
    bl yev_a64_record_errno
    mov x0, 0
    mov x1, -1
.La64_pl_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret

# dial_tcp: x0 &String host, x1 port, x2 timeout_ms -> fd/-1
yev_a64_dial_tcp:
    stp x29, x30, [sp, -112]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    cmp x20, 0
    b.lt .La64_dt_fail
    mov x0, 65535
    cmp x20, x0
    b.gt .La64_dt_fail
    cmp x21, 0
    b.lt .La64_dt_fail
    bl yev_a64_clear_err
    bl yev_a64_w27_conn_err_reset
    mov x0, x19
    mov x1, x20
    mov x2, 0
    mov x3, 1
    mov x4, 0
    bl yev_a64_resolve
    cbz x0, .La64_dt_noaddr
    mov x22, x0
    mov x23, x0
.La64_dt_try:
    cbz x23, .La64_dt_exhausted
    ldr w0, [x23, 4]
    ldr w1, [x23, 8]
    ldr w2, [x23, 12]
    bl socket
    cmp x0, 0
    b.lt .La64_dt_try_next_err
    str x0, [sp, 56]
    cbz x21, .La64_dt_connect
    mov x1, 3
    mov x2, 0
    bl fcntl
    cmp x0, 0
    b.lt .La64_dt_try_close_err
    str x0, [sp, 64]
    ldr x0, [sp, 56]
    mov x1, 4
    ldr x2, [sp, 64]
    orr x2, x2, 2048
    bl fcntl
    cmp x0, 0
    b.lt .La64_dt_try_close_err
.La64_dt_connect:
    ldr x0, [sp, 56]
    ldr x1, [x23, 24]
    ldr w2, [x23, 16]
    bl connect
    cbz w0, .La64_dt_connected
    bl yev_a64_record_errno
    cmp x0, 115
    b.ne .La64_dt_try_close
    cbz x21, .La64_dt_try_close
    ldr x0, [sp, 56]
    str w0, [sp, 72]
    mov w0, 4
    strh w0, [sp, 76]
    strh wzr, [sp, 78]
.La64_dt_poll:
    add x0, sp, 72
    mov x1, 1
    mov x2, x21
    bl poll
    cmp x0, 0
    b.gt .La64_dt_so_error
    b.eq .La64_dt_timeout
    bl yev_a64_record_errno
    cmp x0, 4
    b.eq .La64_dt_poll
    b .La64_dt_try_close
.La64_dt_timeout:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 110
    str x1, [x0]
    b .La64_dt_try_close
.La64_dt_so_error:
    str xzr, [sp, 80]
    mov x0, 4
    str x0, [sp, 88]
    ldr x0, [sp, 56]
    mov x1, 1
    mov x2, 4
    add x3, sp, 80
    add x4, sp, 88
    bl getsockopt
    cbnz w0, .La64_dt_try_close_err
    ldr w0, [sp, 80]
    cbz w0, .La64_dt_connected
    adrp x1, yev_w12_last_error
    add x1, x1, :lo12:yev_w12_last_error
    str x0, [x1]
    b .La64_dt_try_close
.La64_dt_connected:
    cbz x21, .La64_dt_done
    ldr x0, [sp, 56]
    mov x1, 4
    ldr x2, [sp, 64]
    bl fcntl
.La64_dt_done:
    mov x0, x22
    bl freeaddrinfo
    ldr x0, [sp, 56]
    b .La64_dt_ret
.La64_dt_try_next_err:
    bl yev_a64_record_errno
    ldr x0, [x23, 24]
    mov x1, x20
    adrp x2, yev_w12_last_error
    add x2, x2, :lo12:yev_w12_last_error
    ldr x2, [x2]
    bl yev_a64_w27_conn_err_record
    ldr x23, [x23, 40]
    b .La64_dt_try
.La64_dt_try_close_err:
    bl yev_a64_record_errno
.La64_dt_try_close:
    ldr x0, [x23, 24]
    mov x1, x20
    adrp x2, yev_w12_last_error
    add x2, x2, :lo12:yev_w12_last_error
    ldr x2, [x2]
    bl yev_a64_w27_conn_err_record
    ldr x0, [sp, 56]
    bl close
    ldr x23, [x23, 40]
    b .La64_dt_try
.La64_dt_exhausted:
    mov x0, x22
    bl freeaddrinfo
    b .La64_dt_fail
.La64_dt_noaddr:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 2
    str x1, [x0]
.La64_dt_fail:
    mov x0, -1
.La64_dt_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldp x29, x30, [sp], 112
    ret

# bind_resolved: x0 addrinfo node, x1 type, x2 reuse,
# x3 listen, x4 v6only (-1 leave) -> fd or -1
yev_a64_bind_node:
    stp x29, x30, [sp, -80]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x19, x0
    mov x20, x2
    mov x21, x3
    mov x22, x4
    ldr w0, [x19, 4]
    mov x2, 0
    bl socket
    cmp x0, 0
    b.lt .La64_bn_err
    str x0, [sp, 48]
    ldr w0, [x19, 4]
    cmp w0, 10
    b.ne .La64_bn_reuse
    cmp x22, -1
    b.eq .La64_bn_reuse
    ldr x0, [sp, 48]
    mov x1, 41
    mov x2, 26
    mov x3, x22
    bl yev_a64_set_opt
    cbz x0, .La64_bn_close_fail
.La64_bn_reuse:
    cbz x20, .La64_bn_bind
    ldr x0, [sp, 48]
    mov x1, 1
    mov x2, 2
    mov x3, 1
    bl yev_a64_set_opt
    ldr w0, [x19, 8]
    cmp w0, 2
    b.ne .La64_bn_bind
    ldr x0, [sp, 48]
    mov x1, 1
    mov x2, 15
    mov x3, 1
    bl yev_a64_set_opt
.La64_bn_bind:
    ldr x0, [sp, 48]
    ldr x1, [x19, 24]
    ldr w2, [x19, 16]
    bl bind
    cbnz w0, .La64_bn_close_err
    cbz x21, .La64_bn_done
    ldr x0, [sp, 48]
    mov x1, 128
    bl listen
    cbnz w0, .La64_bn_close_err
.La64_bn_done:
    ldr x0, [sp, 48]
    b .La64_bn_ret
.La64_bn_close_err:
    bl yev_a64_record_errno
.La64_bn_close_fail:
    ldr x0, [sp, 48]
    bl close
    b .La64_bn_fail
.La64_bn_err:
    bl yev_a64_record_errno
.La64_bn_fail:
    mov x0, -1
.La64_bn_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 80
    ret

# bind_any: x0 port, x1 type, x2 reuse, x3 listen,
# x4 mode (0 dual, 1 v6-only, 2 v4-only) -> fd or -1
yev_a64_bind_any:
    stp x29, x30, [sp, -80]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    mov x22, x3
    mov x23, x4
    cmp x19, 0
    b.lt .La64_ba_fail
    mov x0, 65535
    cmp x19, x0
    b.gt .La64_ba_fail
    cmp x23, 2
    b.eq .La64_ba_v4
    mov x0, 0
    mov x1, x19
    mov x2, 10
    mov x3, x20
    mov x4, 1
    bl yev_a64_resolve
    cbz x0, .La64_ba_v4_fallback
    str x0, [sp, 56]
    mov x1, x20
    mov x2, x21
    mov x3, x22
    mov x4, 0
    cmp x23, 1
    b.ne .La64_ba_call
    mov x4, 1
.La64_ba_call:
    bl yev_a64_bind_node
    str x0, [sp, 64]
    ldr x0, [sp, 56]
    bl freeaddrinfo
    ldr x0, [sp, 64]
    cmp x0, -1
    b.ne .La64_ba_ret
    cmp x23, 1
    b.eq .La64_ba_ret
.La64_ba_v4_fallback:
    cmp x23, 1
    b.eq .La64_ba_fail
.La64_ba_v4:
    mov x0, 0
    mov x1, x19
    mov x2, 2
    mov x3, x20
    mov x4, 1
    bl yev_a64_resolve
    cbz x0, .La64_ba_fail
    str x0, [sp, 56]
    mov x1, x20
    mov x2, x21
    mov x3, x22
    mov x4, -1
    bl yev_a64_bind_node
    str x0, [sp, 64]
    ldr x0, [sp, 56]
    bl freeaddrinfo
    ldr x0, [sp, 64]
    b .La64_ba_ret
.La64_ba_fail:
    mov x0, -1
.La64_ba_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldp x29, x30, [sp], 80
    ret

# bind_host: x0 &String, x1 port, x2 type, x3 reuse,
# x4 listen -> fd or -1. Empty host = dual-stack any.
yev_a64_bind_host:
    stp x29, x30, [sp, -80]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    mov x22, x3
    mov x23, x4
    ldr x0, [x19, 8]
    cbnz x0, .La64_bh_resolve
    mov x0, x20
    mov x1, x21
    mov x2, x22
    mov x3, x23
    mov x4, 0
    bl yev_a64_bind_any
    b .La64_bh_ret
.La64_bh_resolve:
    mov x0, x19
    mov x1, x20
    mov x2, 0
    mov x3, x21
    mov x4, 1
    bl yev_a64_resolve
    cbz x0, .La64_bh_noaddr
    str x0, [sp, 56]
    ldr w1, [x0, 4]
    mov x4, -1
    cmp w1, 10
    b.ne .La64_bh_call
    mov x4, 1
.La64_bh_call:
    mov x1, x21
    mov x2, x22
    mov x3, x23
    bl yev_a64_bind_node
    str x0, [sp, 64]
    ldr x0, [sp, 56]
    bl freeaddrinfo
    ldr x0, [sp, 64]
    b .La64_bh_ret
.La64_bh_noaddr:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 2
    str x1, [x0]
    mov x0, -1
.La64_bh_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldp x29, x30, [sp], 80
    ret

# UDP peer table v2: 4096 slots of 48 bytes:
# +0 fd+1, +8 family, +16 port, +24 address (16), +40 scope
yev_a64_peer_record:
    // x0 fd, x1 sockaddr
    ldrh w2, [x1]
    cmp w2, 2
    b.eq .La64_pr2_ok
    cmp w2, 10
    b.ne .La64_pr2_done
.La64_pr2_ok:
    and x3, x0, 4095
    mov x4, 48
    mul x3, x3, x4
    adrp x4, yev_w12_udp_peers
    add x4, x4, :lo12:yev_w12_udp_peers
    add x3, x4, x3
    add x4, x0, 1
    str x4, [x3]
    str x2, [x3, 8]
    ldrh w4, [x1, 2]
    rev16 w4, w4
    str x4, [x3, 16]
    str xzr, [x3, 24]
    str xzr, [x3, 32]
    str xzr, [x3, 40]
    cmp w2, 2
    b.eq .La64_pr2_v4
    ldr x4, [x1, 8]
    str x4, [x3, 24]
    ldr x4, [x1, 16]
    str x4, [x3, 32]
    ldr w4, [x1, 24]
    str x4, [x3, 40]
    ret
.La64_pr2_v4:
    ldr w4, [x1, 4]
    str w4, [x3, 24]
.La64_pr2_done:
    ret

# udp_peer_sockaddr: x0 fd, x1 out sockaddr (28)
# -> x0 family or 0, x1 port or -1
yev_a64_udp_peer_sockaddr:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    mov x1, 1
    mov x2, x20
    bl yev_a64_peer_local
    cbnz x0, .La64_ups_ret
    and x0, x19, 4095
    mov x1, 48
    mul x0, x0, x1
    adrp x1, yev_w12_udp_peers
    add x1, x1, :lo12:yev_w12_udp_peers
    add x0, x1, x0
    ldr x1, [x0]
    add x2, x19, 1
    cmp x1, x2
    b.ne .La64_ups_none
    str xzr, [x20]
    str xzr, [x20, 8]
    str xzr, [x20, 16]
    str xzr, [x20, 24]
    ldr x1, [x0, 8]
    strh w1, [x20]
    ldr x1, [x0, 16]
    rev16 w1, w1
    strh w1, [x20, 2]
    ldr x1, [x0, 8]
    cmp x1, 2
    b.eq .La64_ups_v4
    ldr x1, [x0, 24]
    str x1, [x20, 8]
    ldr x1, [x0, 32]
    str x1, [x20, 16]
    ldr x1, [x0, 40]
    str w1, [x20, 24]
    b .La64_ups_family
.La64_ups_v4:
    ldr w1, [x0, 24]
    str w1, [x20, 4]
.La64_ups_family:
    ldr x1, [x0, 16]
    ldr x0, [x0, 8]
    b .La64_ups_ret
.La64_ups_none:
    mov x0, 0
    mov x1, -1
.La64_ups_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret

# udp_recv_common: x0 fd, x1 flags -> String
yev_a64_udp_recv_common:
    stp x29, x30, [sp, -96]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x19, x0
    mov x22, x1
    cmp x19, 0
    b.lt .La64_ur2_empty
    mov x0, 65536
    bl yev_rt_alloc_zero
    cbz x0, .La64_ur2_empty
    mov x20, x0
.La64_ur2_again:
    mov x0, 28
    str x0, [sp, 80]
    mov x0, x19
    mov x1, x20
    mov x2, 65536
    mov x3, x22
    add x4, sp, 48
    add x5, sp, 80
    bl recvfrom
    cmp x0, 0
    b.ge .La64_ur2_got
    bl yev_a64_record_errno
    cmp x0, 4
    b.eq .La64_ur2_again
    mov x0, x20
    bl yev_rt_free
    b .La64_ur2_empty
.La64_ur2_got:
    mov x21, x0
    mov x0, x19
    add x1, sp, 48
    bl yev_a64_peer_record
    mov x0, x20
    mov x1, x21
    bl yev_rt_string_from
    mov x21, x0
    mov x0, x20
    bl yev_rt_free
    mov x0, x21
    b .La64_ur2_ret
.La64_ur2_empty:
    bl yev_w11_empty_string
.La64_ur2_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 96
    ret

# udp_sockaddr_for_fd: x0 fd, x1 &String host, x2 port,
# x3 out sockaddr (28) -> x0 length or 0
yev_a64_udp_sockaddr_for_fd:
    stp x29, x30, [sp, -80]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    mov x22, x3
    cmp x21, 0
    b.lt .La64_usf_fail
    mov x0, 65535
    cmp x21, x0
    b.gt .La64_usf_fail
    mov x0, x19
    bl yev_a64_sock_family
    cbz x0, .La64_usf_fail
    mov x2, x0
    mov x0, x20
    mov x1, x21
    mov x3, 2
    mov x4, 0
    bl yev_a64_resolve
    cbz x0, .La64_usf_noaddr
    str x0, [sp, 48]
    ldr x1, [x0, 24]
    ldr w2, [x0, 16]
    str x2, [sp, 56]
    mov x0, x22
    bl memcpy
    ldr x0, [sp, 48]
    bl freeaddrinfo
    ldr x0, [sp, 56]
    b .La64_usf_ret
.La64_usf_noaddr:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 2
    str x1, [x0]
.La64_usf_fail:
    mov x0, 0
.La64_usf_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 80
    ret

# ---- public wave-12 builtins ----
    .globl yev_rt_tcp_connect_timeout
yev_rt_tcp_connect_timeout:
    b yev_a64_dial_tcp
    .globl yev_rt_tcp_listen_addr
yev_rt_tcp_listen_addr:
    mov x2, 1
    mov x3, 1
    mov x4, 1
    b yev_a64_bind_host
    .globl yev_rt_tcp_listen6
yev_rt_tcp_listen6:
    mov x1, 1
    mov x2, 1
    mov x3, 1
    mov x4, 1
    b yev_a64_bind_any
    .globl yev_rt_udp_bind_addr
yev_rt_udp_bind_addr:
    mov x2, 2
    mov x3, 0
    mov x4, 0
    b yev_a64_bind_host
    .globl yev_rt_udp_bind_reuse_addr
yev_rt_udp_bind_reuse_addr:
    mov x2, 2
    mov x3, 1
    mov x4, 0
    b yev_a64_bind_host
    .globl yev_rt_udp_bind6
yev_rt_udp_bind6:
    mov x1, 2
    mov x2, 0
    mov x3, 0
    mov x4, 1
    b yev_a64_bind_any

    .globl yev_rt_tcp_accept_timeout
yev_rt_tcp_accept_timeout:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    cmp x19, 0
    b.lt .La64_at_fail
    cmp x20, 0
    b.lt .La64_at_fail
    str w19, [sp, 32]
    mov w0, 1
    strh w0, [sp, 36]
    strh wzr, [sp, 38]
.La64_at_poll:
    add x0, sp, 32
    mov x1, 1
    mov x2, x20
    bl poll
    cmp x0, 0
    b.gt .La64_at_accept
    b.eq .La64_at_timeout
    bl yev_a64_record_errno
    cmp x0, 4
    b.eq .La64_at_poll
    b .La64_at_fail
.La64_at_timeout:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 110
    str x1, [x0]
    b .La64_at_fail
.La64_at_accept:
    mov x0, x19
    mov x1, 0
    mov x2, 0
    bl accept
    cmp x0, 0
    b.ge .La64_at_ret
    bl yev_a64_record_errno
.La64_at_fail:
    mov x0, -1
.La64_at_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret

yev_a64_host_of:
    // x0 fd, x1 which -> String
    stp x29, x30, [sp, -64]!
    mov x29, sp
    add x2, sp, 16
    bl yev_a64_peer_local
    cbz x0, .La64_ho_empty
    add x0, sp, 16
    mov x1, 1
    bl yev_a64_format_sockaddr
    b .La64_ho_ret
.La64_ho_empty:
    bl yev_w11_empty_string
.La64_ho_ret:
    ldp x29, x30, [sp], 64
    ret

yev_a64_port_of:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    add x2, sp, 16
    bl yev_a64_peer_local
    cbz x0, .La64_po_fail
    mov x0, x1
    b .La64_po_ret
.La64_po_fail:
    mov x0, -1
.La64_po_ret:
    ldp x29, x30, [sp], 64
    ret

    .globl yev_rt_tcp_peer_host
yev_rt_tcp_peer_host:
    mov x1, 1
    b yev_a64_host_of
    .globl yev_rt_tcp_local_host
yev_rt_tcp_local_host:
    mov x1, 0
    b yev_a64_host_of
    .globl yev_rt_udp_local_host
yev_rt_udp_local_host:
    mov x1, 0
    b yev_a64_host_of
    .globl yev_rt_tcp_peer_port
yev_rt_tcp_peer_port:
    mov x1, 1
    b yev_a64_port_of
    .globl yev_rt_tcp_local_port
yev_rt_tcp_local_port:
    mov x1, 0
    b yev_a64_port_of

    .globl yev_rt_tcp_recv_n
yev_rt_tcp_recv_n:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    cmp x19, 0
    b.lt .La64_rn_empty
    cmp x20, 1
    b.lt .La64_rn_empty
    mov x0, 16777216
    cmp x20, x0
    b.gt .La64_rn_empty
    mov x0, x20
    bl yev_rt_alloc_zero
    cbz x0, .La64_rn_empty
    mov x21, x0
.La64_rn_again:
    mov x0, x19
    mov x1, x21
    mov x2, x20
    mov x3, 0
    bl recv
    cmp x0, 0
    b.ge .La64_rn_got
    bl yev_a64_record_errno
    cmp x0, 4
    b.eq .La64_rn_again
    mov x0, x21
    bl yev_rt_free
    b .La64_rn_empty
.La64_rn_got:
    mov x1, x0
    mov x0, x21
    bl yev_rt_string_from
    str x0, [sp, 40]
    mov x0, x21
    bl yev_rt_free
    ldr x0, [sp, 40]
    b .La64_rn_ret
.La64_rn_empty:
    bl yev_w11_empty_string
.La64_rn_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 64
    ret

    .globl yev_rt_tcp_shutdown
yev_rt_tcp_shutdown:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64_sh_fail
    cmp x1, 0
    b.lt .La64_sh_fail
    cmp x1, 2
    b.gt .La64_sh_fail
    bl shutdown
    cbnz w0, .La64_sh_err
    mov x0, 1
    b .La64_sh_ret
.La64_sh_err:
    bl yev_a64_record_errno
.La64_sh_fail:
    mov x0, 0
.La64_sh_ret:
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_tcp_set_read_timeout
yev_rt_tcp_set_read_timeout:
    mov x2, x1
    mov x1, 20
    b yev_a64_set_timeout_opt
    .globl yev_rt_udp_set_read_timeout
yev_rt_udp_set_read_timeout:
    mov x2, x1
    mov x1, 20
    b yev_a64_set_timeout_opt
    .globl yev_rt_tcp_set_write_timeout
yev_rt_tcp_set_write_timeout:
    mov x2, x1
    mov x1, 21
    b yev_a64_set_timeout_opt
    .globl yev_rt_udp_set_write_timeout
yev_rt_udp_set_write_timeout:
    mov x2, x1
    mov x1, 21
    b yev_a64_set_timeout_opt

yev_a64_bool_opt:
    // x0 fd, x1 level, x2 opt, x3 Bool
    cmp x3, 0
    b.lt .La64_bo_fail
    cmp x3, 1
    b.gt .La64_bo_fail
    b yev_a64_set_opt
.La64_bo_fail:
    mov x0, 0
    ret

    .globl yev_rt_tcp_set_nodelay
yev_rt_tcp_set_nodelay:
    mov x3, x1
    mov x1, 6
    mov x2, 1
    b yev_a64_bool_opt
    .globl yev_rt_tcp_get_nodelay
yev_rt_tcp_get_nodelay:
    mov x1, 6
    mov x2, 1
    b yev_a64_get_opt
    .globl yev_rt_tcp_set_keepalive
yev_rt_tcp_set_keepalive:
    mov x3, x1
    mov x1, 1
    mov x2, 9
    b yev_a64_bool_opt
    .globl yev_rt_tcp_get_keepalive
yev_rt_tcp_get_keepalive:
    mov x1, 1
    mov x2, 9
    b yev_a64_get_opt
    .globl yev_rt_udp_set_broadcast
yev_rt_udp_set_broadcast:
    mov x3, x1
    mov x1, 1
    mov x2, 6
    b yev_a64_bool_opt
    .globl yev_rt_udp_get_broadcast
yev_rt_udp_get_broadcast:
    mov x1, 1
    mov x2, 6
    b yev_a64_get_opt
    .globl yev_rt_sock_set_reuseaddr
yev_rt_sock_set_reuseaddr:
    mov x3, x1
    mov x1, 1
    mov x2, 2
    b yev_a64_bool_opt
    .globl yev_rt_sock_get_reuseaddr
yev_rt_sock_get_reuseaddr:
    mov x1, 1
    mov x2, 2
    b yev_a64_get_opt

    .globl yev_rt_tcp_set_keepalive_params
yev_rt_tcp_set_keepalive_params:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    mov x22, x3
    cmp x20, 0
    b.lt .La64_kp_fail
    cmp x21, 0
    b.lt .La64_kp_fail
    cmp x22, 1
    b.lt .La64_kp_fail
    mov x0, x19
    mov x1, 6
    mov x2, 4
    mov x3, x20
    bl yev_a64_set_opt
    cbz x0, .La64_kp_ret
    mov x0, x19
    mov x1, 6
    mov x2, 5
    mov x3, x21
    bl yev_a64_set_opt
    cbz x0, .La64_kp_ret
    mov x0, x19
    mov x1, 6
    mov x2, 6
    mov x3, x22
    bl yev_a64_set_opt
    b .La64_kp_ret
.La64_kp_fail:
    mov x0, 0
.La64_kp_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 64
    ret

    .globl yev_rt_sock_set_recv_buffer
yev_rt_sock_set_recv_buffer:
    cmp x1, 1
    b.lt .La64_buf_fail
    mov x3, x1
    mov x1, 1
    mov x2, 8
    b yev_a64_set_opt
    .globl yev_rt_sock_set_send_buffer
yev_rt_sock_set_send_buffer:
    cmp x1, 1
    b.lt .La64_buf_fail
    mov x3, x1
    mov x1, 1
    mov x2, 7
    b yev_a64_set_opt
.La64_buf_fail:
    mov x0, 0
    ret
    .globl yev_rt_sock_get_recv_buffer
yev_rt_sock_get_recv_buffer:
    mov x1, 1
    mov x2, 8
    b yev_a64_get_opt
    .globl yev_rt_sock_get_send_buffer
yev_rt_sock_get_send_buffer:
    mov x1, 1
    mov x2, 7
    b yev_a64_get_opt

# ttl_opt: x0 fd, x1 value, x2 kind (0 ttl, 1 mcast ttl,
# 2 mcast loop) -> Bool
yev_a64_ttl_opt:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    cmp x21, 2
    b.eq .La64_to_bool
    cmp x20, 0
    b.lt .La64_to_fail
    cmp x20, 255
    b.gt .La64_to_fail
    cbnz x21, .La64_to_family
    cmp x20, 1
    b.lt .La64_to_fail
    b .La64_to_family
.La64_to_bool:
    cmp x20, 0
    b.lt .La64_to_fail
    cmp x20, 1
    b.gt .La64_to_fail
.La64_to_family:
    mov x0, x19
    bl yev_a64_sock_family
    cmp x0, 2
    b.eq .La64_to_v4
    cmp x0, 10
    b.eq .La64_to_v6
    b .La64_to_fail
.La64_to_v4:
    mov x1, 0
    mov x2, 2
    cmp x21, 1
    b.ne .La64_to_v4_loop
    mov x2, 33
    b .La64_to_set
.La64_to_v4_loop:
    cmp x21, 2
    b.ne .La64_to_set
    mov x2, 34
    b .La64_to_set
.La64_to_v6:
    mov x1, 41
    mov x2, 16
    cmp x21, 1
    b.ne .La64_to_v6_loop
    mov x2, 18
    b .La64_to_set
.La64_to_v6_loop:
    cmp x21, 2
    b.ne .La64_to_set
    mov x2, 19
.La64_to_set:
    mov x0, x19
    mov x3, x20
    bl yev_a64_set_opt
    b .La64_to_ret
.La64_to_fail:
    mov x0, 0
.La64_to_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 64
    ret

    .globl yev_rt_udp_set_ttl
yev_rt_udp_set_ttl:
    mov x2, 0
    b yev_a64_ttl_opt
    .globl yev_rt_udp_set_multicast_ttl
yev_rt_udp_set_multicast_ttl:
    mov x2, 1
    b yev_a64_ttl_opt
    .globl yev_rt_udp_set_multicast_loop
yev_rt_udp_set_multicast_loop:
    mov x2, 2
    b yev_a64_ttl_opt

    .globl yev_rt_udp_get_ttl
yev_rt_udp_get_ttl:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    bl yev_a64_sock_family
    cmp x0, 2
    b.eq .La64_gt_v4
    cmp x0, 10
    b.eq .La64_gt_v6
    mov x0, -1
    b .La64_gt_ret
.La64_gt_v4:
    mov x0, x19
    mov x1, 0
    mov x2, 2
    bl yev_a64_get_opt
    b .La64_gt_ret
.La64_gt_v6:
    mov x0, x19
    mov x1, 41
    mov x2, 16
    bl yev_a64_get_opt
.La64_gt_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

# multicast: x0 fd, x1 &String group, x2 join -> Bool
yev_a64_multicast:
    stp x29, x30, [sp, -384]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x2
    add x1, sp, 48
    mov x2, 0
    bl yev_a64_host_cstr
    cbz x0, .La64_mc_fail
    str x0, [sp, 32]
    mov x0, 2
    ldr x1, [sp, 32]
    add x2, sp, 320
    bl inet_pton
    cmp w0, 1
    b.eq .La64_mc_v4
    mov x0, 10
    ldr x1, [sp, 32]
    add x2, sp, 320
    bl inet_pton
    cmp w0, 1
    b.ne .La64_mc_fail
    ldrb w0, [sp, 320]
    cmp w0, 255
    b.ne .La64_mc_fail
    // ip6_mreq at sp+64 already holds group; ifindex after
    str wzr, [sp, 336]
    mov x0, x19
    mov x1, 41
    mov x2, 20
    cbnz x20, .La64_mc_v6_call
    mov x2, 21
.La64_mc_v6_call:
    add x3, sp, 320
    mov x4, 20
    bl setsockopt
    b .La64_mc_result
.La64_mc_v4:
    ldrb w0, [sp, 320]
    cmp w0, 224
    b.lo .La64_mc_fail
    cmp w0, 239
    b.hi .La64_mc_fail
    str wzr, [sp, 324]
    mov x0, x19
    mov x1, 0
    mov x2, 35
    cbnz x20, .La64_mc_v4_call
    mov x2, 36
.La64_mc_v4_call:
    add x3, sp, 320
    mov x4, 8
    bl setsockopt
.La64_mc_result:
    cbnz w0, .La64_mc_err
    mov x0, 1
    b .La64_mc_ret
.La64_mc_err:
    bl yev_a64_record_errno
.La64_mc_fail:
    mov x0, 0
.La64_mc_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 384
    ret

    .globl yev_rt_udp_join_multicast
yev_rt_udp_join_multicast:
    mov x2, 1
    b yev_a64_multicast
    .globl yev_rt_udp_leave_multicast
yev_rt_udp_leave_multicast:
    mov x2, 0
    b yev_a64_multicast

    .globl yev_rt_udp_disconnect
yev_rt_udp_disconnect:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64_dc_fail
    str xzr, [sp, 16]
    str xzr, [sp, 24]
    add x1, sp, 16
    mov x2, 16
    bl connect
    cbnz w0, .La64_dc_err
    mov x0, 1
    b .La64_dc_ret
.La64_dc_err:
    bl yev_a64_record_errno
.La64_dc_fail:
    mov x0, 0
.La64_dc_ret:
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_udp_peek
yev_rt_udp_peek:
    mov x1, 2
    b yev_a64_udp_recv_common

# net_resolve: space-separated canonical addresses,
# deduplicated, platform resolver order.
    .globl yev_rt_net_resolve
yev_rt_net_resolve:
    sub sp, sp, 1408
    stp x29, x30, [sp]
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x1, 0
    mov x2, 0
    mov x3, 1
    mov x4, 0
    bl yev_a64_resolve
    cbz x0, .La64_nr_empty
    mov x19, x0
    mov x20, x0
    add x21, sp, 384
    mov x22, x21
    str xzr, [sp, 48]
    // seen strings at sp+64, 16 slots of 64 -> up to sp+1088
    // output at sp+384 overlaps seen; move output to sp+1088
    add x21, sp, 1088
    mov x22, x21
.La64_nr_loop:
    cbz x20, .La64_nr_done
    cmp x22, x21
    b.hi .La64_nr_check_room
    b .La64_nr_fmt
.La64_nr_check_room:
    add x0, sp, 1400
    cmp x22, x0
    b.hs .La64_nr_done
.La64_nr_fmt:
    ldr x0, [x20, 24]
    mov x1, 0
    bl yev_a64_format_sockaddr
    // x0 String*; copy its bytes to a seen slot, dedup
    ldr x1, [x0]
    ldr x2, [x0, 8]
    str x0, [sp, 56]
    mov x3, 0
.La64_nr_dedup:
    ldr x4, [sp, 48]
    cmp x3, x4
    b.hs .La64_nr_new
    add x5, sp, 64
    add x5, x5, x3, lsl 6
    mov x6, 0
.La64_nr_dedup_cmp:
    cmp x6, x2
    b.hs .La64_nr_dedup_len
    ldrb w7, [x1, x6]
    ldrb w8, [x5, x6]
    cmp w7, w8
    b.ne .La64_nr_dedup_next
    add x6, x6, 1
    b .La64_nr_dedup_cmp
.La64_nr_dedup_len:
    ldrb w7, [x5, x6]
    cbz w7, .La64_nr_next
.La64_nr_dedup_next:
    add x3, x3, 1
    b .La64_nr_dedup
.La64_nr_new:
    ldr x4, [sp, 48]
    cmp x4, 16
    b.hs .La64_nr_next
    add x5, sp, 64
    add x5, x5, x4, lsl 6
    mov x6, 0
.La64_nr_seen_copy:
    cmp x6, x2
    b.hs .La64_nr_seen_done
    ldrb w7, [x1, x6]
    strb w7, [x5, x6]
    add x6, x6, 1
    b .La64_nr_seen_copy
.La64_nr_seen_done:
    strb wzr, [x5, x6]
    add x4, x4, 1
    str x4, [sp, 48]
    cmp x22, x21
    b.eq .La64_nr_append
    mov w7, 32
    strb w7, [x22], 1
.La64_nr_append:
    mov x6, 0
.La64_nr_append_loop:
    cmp x6, x2
    b.hs .La64_nr_next
    ldrb w7, [x1, x6]
    strb w7, [x22], 1
    add x6, x6, 1
    b .La64_nr_append_loop
.La64_nr_next:
    ldr x20, [x20, 40]
    b .La64_nr_loop
.La64_nr_done:
    mov x0, x19
    bl freeaddrinfo
    mov x0, x21
    sub x1, x22, x21
    bl yev_rt_string_from
    b .La64_nr_ret
.La64_nr_empty:
    bl yev_w11_empty_string
.La64_nr_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp]
    add sp, sp, 1408
    ret

# net_parse_ip: literal -> canonical or ""
    .globl yev_rt_net_parse_ip
yev_rt_net_parse_ip:
    stp x29, x30, [sp, -432]!
    mov x29, sp
    str x19, [sp, 16]
    add x1, sp, 32
    mov x2, 0
    bl yev_a64_host_cstr
    cbz x0, .La64_np_empty
    str x0, [sp, 24]
    // split %scope: remember suffix pointer
    mov x19, 0
    mov x1, x0
.La64_np_scan:
    ldrb w2, [x1]
    cbz w2, .La64_np_pton
    cmp w2, 37
    b.eq .La64_np_zone
    add x1, x1, 1
    b .La64_np_scan
.La64_np_zone:
    mov x19, x1
    strb wzr, [x1]
.La64_np_pton:
    mov x0, 2
    ldr x1, [sp, 24]
    add x2, sp, 288
    bl inet_pton
    cmp w0, 1
    b.eq .La64_np_v4
    mov x0, 10
    ldr x1, [sp, 24]
    add x2, sp, 288
    bl inet_pton
    cmp w0, 1
    b.ne .La64_np_empty
    mov x0, 10
    add x1, sp, 288
    add x2, sp, 304
    mov x3, 64
    bl inet_ntop
    cbz x0, .La64_np_empty
    cbz x19, .La64_np_make
    // append %scope suffix (x19 points at '%')
    add x0, sp, 304
    bl strlen
    add x1, sp, 304
    add x1, x1, x0
.La64_np_scope_copy:
    ldrb w2, [x19], 1
    strb w2, [x1], 1
    cbnz w2, .La64_np_scope_copy
    b .La64_np_make
.La64_np_v4:
    cbnz x19, .La64_np_empty
    mov x0, 2
    add x1, sp, 288
    add x2, sp, 304
    mov x3, 64
    bl inet_ntop
    cbz x0, .La64_np_empty
.La64_np_make:
    add x0, sp, 304
    bl strlen
    mov x1, x0
    add x0, sp, 304
    bl yev_rt_string_from
    b .La64_np_ret
.La64_np_empty:
    bl yev_w11_empty_string
.La64_np_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 432
    ret

    .globl yev_rt_net_last_error
yev_rt_net_last_error:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    ldr x0, [x0]
    ret

# net_error_string: "errno N: <strerror>"
    .globl yev_rt_net_error_string
yev_rt_net_error_string:
    stp x29, x30, [sp, -176]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    bl strerror
    mov x4, x0
    add x0, sp, 32
    mov x1, 128
    adrp x2, .La64_es_fmt
    add x2, x2, :lo12:.La64_es_fmt
    mov x3, x19
    bl snprintf
    add x0, sp, 32
    bl strlen
    mov x1, x0
    add x0, sp, 32
    bl yev_rt_string_from
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 176
    ret

    .globl yev_rt_net_hostname
yev_rt_net_hostname:
    stp x29, x30, [sp, -112]!
    mov x29, sp
    add x0, sp, 16
    mov x1, 64
    bl gethostname
    cbnz w0, .La64_hn_empty
    strb wzr, [sp, 79]
    add x0, sp, 16
    bl strlen
    mov x1, x0
    add x0, sp, 16
    bl yev_rt_string_from
    b .La64_hn_ret
.La64_hn_empty:
    bl yev_w11_empty_string
.La64_hn_ret:
    ldp x29, x30, [sp], 112
    ret

# ---- wave-11 entry points, reimplemented ----
yev_a64_tcp_connect_impl:
    mov x2, 0
    b yev_a64_dial_tcp
yev_a64_tcp_listen_impl:
    mov x1, 1
    mov x2, 1
    mov x3, 1
    mov x4, 0
    b yev_a64_bind_any
yev_a64_udp_bind_impl:
    mov x1, 2
    mov x2, 0
    mov x3, 0
    mov x4, 2
    b yev_a64_bind_any

yev_a64_udp_connect_impl:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    add x3, sp, 32
    bl yev_a64_udp_sockaddr_for_fd
    cbz x0, .La64_uc2_fail
    mov x2, x0
    mov x0, x19
    add x1, sp, 32
    bl connect
    cbnz w0, .La64_uc2_err
    mov x0, 1
    b .La64_uc2_ret
.La64_uc2_err:
    bl yev_a64_record_errno
.La64_uc2_fail:
    mov x0, 0
.La64_uc2_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 64
    ret

yev_a64_udp_send_to_impl:
    stp x29, x30, [sp, -80]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x3
    add x3, sp, 32
    bl yev_a64_udp_sockaddr_for_fd
    cbz x0, .La64_ust2_fail
    str x0, [sp, 64]
.La64_ust2_again:
    mov x0, x19
    ldr x1, [x20]
    ldr x2, [x20, 8]
    mov x3, 0
    add x4, sp, 32
    ldr x5, [sp, 64]
    bl sendto
    cmp x0, 0
    b.ge .La64_ust2_sent
    bl yev_a64_record_errno
    cmp x0, 4
    b.eq .La64_ust2_again
    b .La64_ust2_fail
.La64_ust2_sent:
    ldr x1, [x20, 8]
    cmp x0, x1
    cset x0, eq
    b .La64_ust2_ret
.La64_ust2_fail:
    mov x0, 0
.La64_ust2_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 80
    ret

yev_a64_udp_recv_impl:
    mov x1, 0
    b yev_a64_udp_recv_common

yev_a64_udp_peer_host_impl:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    add x1, sp, 16
    bl yev_a64_udp_peer_sockaddr
    cbz x0, .La64_uph_empty
    add x0, sp, 16
    mov x1, 1
    bl yev_a64_format_sockaddr
    b .La64_uph_ret
.La64_uph_empty:
    bl yev_w11_empty_string
.La64_uph_ret:
    ldp x29, x30, [sp], 64
    ret

yev_a64_udp_peer_port_impl:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    add x1, sp, 16
    bl yev_a64_udp_peer_sockaddr
    cbz x0, .La64_upp_fail
    mov x0, x1
    b .La64_upp_ret
.La64_upp_fail:
    mov x0, -1
.La64_upp_ret:
    ldp x29, x30, [sp], 64
    ret

yev_a64_udp_local_port_impl:
    mov x1, 0
    b yev_a64_port_of

yev_a64_udp_close_impl:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    cmp x19, 0
    b.lt .La64_ucl2_fail
    and x0, x19, 4095
    mov x1, 48
    mul x0, x0, x1
    adrp x1, yev_w12_udp_peers
    add x1, x1, :lo12:yev_w12_udp_peers
    add x0, x1, x0
    ldr x1, [x0]
    add x2, x19, 1
    cmp x1, x2
    b.ne .La64_ucl2_close
    str xzr, [x0]
.La64_ucl2_close:
    mov x0, x19
    bl close
    cbnz w0, .La64_ucl2_err
    mov x0, 1
    b .La64_ucl2_ret
.La64_ucl2_err:
    bl yev_a64_record_errno
.La64_ucl2_fail:
    mov x0, 0
.La64_ucl2_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret


# ---- wave 13 networking remainders (AArch64, over libc;
# ---- same symbols/semantics as the x86-64 block in
# ---- docs/deepen13-net.md). Execution proof needs a
# ---- device/emulator (externally blocked); this is
# ---- emission + clang assembly verified.

# now_ms: x0 = clock id -> x0 ms
yev_a64_now_ms:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    add x1, sp, 16
    bl clock_gettime
    ldr x0, [sp, 16]
    mov x1, 1000
    mul x0, x0, x1
    ldr x1, [sp, 24]
    movz x2, 0x4240
    movk x2, 0xf, lsl 16
    udiv x1, x1, x2
    add x0, x0, x1
    ldp x29, x30, [sp], 48
    ret

# remaining: x0 = deadline ms -> x0 ms remaining (>=0)
yev_a64_remaining:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    mov x0, 0
    bl yev_a64_now_ms
    sub x0, x19, x0
    cmp x0, 0
    b.gt .La64_rem_ok
    mov x0, 0
.La64_rem_ok:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

// closure55-d: net_dnssec_last_status() is a language
// builtin on every target (checker.rs), but this runtime
// never defined the symbol: an AArch64/Android program
// using it emitted a call to an undefined symbol and the
// build failed the symbol audit (or dlopen). The AArch64
// resolver is the platform getaddrinfo, which performs
// no DNSSEC validation, so the honest status is 4
// ("off": validation not performed), never 1/2 (secure /
// proven insecure), which only the x86-64 validating
// resolver may report.
    .globl yev_rt_net_dnssec_last_status
yev_rt_net_dnssec_last_status:
    mov x0, 4
    ret

    .globl yev_rt_net_clear_error
yev_rt_net_clear_error:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    bl yev_a64_clear_err
    bl yev_a64_w27_conn_err_reset
    mov x0, 0
    ldp x29, x30, [sp], 16
    ret

# poll2: x0 fd, x1 events (1 read, 2 write), x2 cancel fd,
# x3 timeout_ms (-1 forever) -> mask/0/-1 (see x86-64).
yev_a64_poll2:
    stp x29, x30, [sp, -96]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    mov x22, x3
    cmp x19, 0
    b.lt .La64_p2_bad
    cmp x22, -1
    b.lt .La64_p2_bad
    mov x0, 1
    bl yev_a64_now_ms
    mov x23, x0
.La64_p2_again:
    str w19, [sp, 56]
    and w0, w20, 1
    and w1, w20, 2
    lsl w1, w1, 1
    orr w0, w0, w1
    strh w0, [sp, 60]
    strh wzr, [sp, 62]
    str w21, [sp, 64]
    mov w0, 1
    strh w0, [sp, 68]
    strh wzr, [sp, 70]
    mov x2, x22
    cmp x22, 0
    b.lt .La64_p2_call
    mov x0, 1
    bl yev_a64_now_ms
    sub x0, x0, x23
    sub x2, x22, x0
    cmp x2, 0
    b.ge .La64_p2_call
    mov x2, 0
.La64_p2_call:
    add x0, sp, 56
    mov x1, 1
    cmp x21, 0
    b.lt .La64_p2_nfds
    mov x1, 2
.La64_p2_nfds:
    bl poll
    cmp x0, 0
    b.gt .La64_p2_ready
    b.eq .La64_p2_timeout
    bl yev_a64_record_errno
    cmp x0, 4
    b.eq .La64_p2_again
    mov x0, -1
    b .La64_p2_ret
.La64_p2_timeout:
    mov x0, 0
    b .La64_p2_ret
.La64_p2_ready:
    mov x0, 0
    ldrh w1, [sp, 62]
    tst w1, 1
    b.eq .La64_p2_w
    orr x0, x0, 1
.La64_p2_w:
    tst w1, 4
    b.eq .La64_p2_e
    orr x0, x0, 2
.La64_p2_e:
    tst w1, 24
    b.eq .La64_p2_c
    orr x0, x0, 4
.La64_p2_c:
    cmp x21, 0
    b.lt .La64_p2_ret
    ldrh w1, [sp, 70]
    mov w2, 25
    tst w1, w2
    b.eq .La64_p2_ret
    orr x0, x0, 8
    b .La64_p2_ret
.La64_p2_bad:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 22
    str x1, [x0]
    mov x0, -1
.La64_p2_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldp x29, x30, [sp], 96
    ret

    .globl yev_rt_sock_poll
yev_rt_sock_poll:
    mov x3, x2
    mov x2, -1
    b yev_a64_poll2
    .globl yev_rt_sock_poll_cancel
yev_rt_sock_poll_cancel:
    b yev_a64_poll2

    .globl yev_rt_net_cancel_new
yev_rt_net_cancel_new:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    mov x0, 0
    mov x1, 2048
    bl eventfd
    cmp x0, 0
    b.ge .La64_cn_ret
    bl yev_a64_record_errno
    mov x0, -1
.La64_cn_ret:
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_net_cancel_signal
yev_rt_net_cancel_signal:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64_cs_fail
    mov x1, 1
    str x1, [sp, 16]
    add x1, sp, 16
    mov x2, 8
    bl write
    cmp x0, 8
    b.eq .La64_cs_ok
    bl yev_a64_record_errno
    cmp x0, 11
    b.eq .La64_cs_ok
.La64_cs_fail:
    mov x0, 0
    b .La64_cs_ret
.La64_cs_ok:
    mov x0, 1
.La64_cs_ret:
    ldp x29, x30, [sp], 32
    ret

yev_a64_set_nonblocking:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    cmp x19, 0
    b.lt .La64_nb_fail
    mov x1, 3
    mov x2, 0
    bl fcntl
    cmp x0, 0
    b.lt .La64_nb_err
    cbz x20, .La64_nb_clear
    orr x0, x0, 2048
    b .La64_nb_set
.La64_nb_clear:
    mov x1, 2048
    bic x0, x0, x1
.La64_nb_set:
    mov x2, x0
    mov x0, x19
    mov x1, 4
    bl fcntl
    cmp x0, 0
    b.lt .La64_nb_err
    mov x0, 1
    b .La64_nb_ret
.La64_nb_err:
    bl yev_a64_record_errno
.La64_nb_fail:
    mov x0, 0
.La64_nb_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_sock_set_nonblocking
yev_rt_sock_set_nonblocking:
    b yev_a64_set_nonblocking

    .globl yev_rt_sock_get_nonblocking
yev_rt_sock_get_nonblocking:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64_gnb_fail
    mov x1, 3
    mov x2, 0
    bl fcntl
    cmp x0, 0
    b.lt .La64_gnb_err
    tst x0, 2048
    cset x0, ne
    b .La64_gnb_ret
.La64_gnb_err:
    bl yev_a64_record_errno
.La64_gnb_fail:
    mov x0, -1
.La64_gnb_ret:
    ldp x29, x30, [sp], 16
    ret

# set_deadline_opt: x0 fd, x1 opt, x2 deadline -> Bool
yev_a64_set_deadline_opt:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    cmp x2, 0
    b.lt .La64_sdo_fail
    b.eq .La64_sdo_clear
    mov x0, x2
    bl yev_a64_remaining
    cbnz x0, .La64_sdo_set
    mov x0, 1
.La64_sdo_set:
    mov x2, x0
    mov x0, x19
    mov x1, x20
    bl yev_a64_set_timeout_opt
    b .La64_sdo_ret
.La64_sdo_clear:
    mov x0, x19
    mov x1, x20
    mov x2, 0
    bl yev_a64_set_timeout_opt
    b .La64_sdo_ret
.La64_sdo_fail:
    mov x0, 0
.La64_sdo_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_sock_set_read_deadline
yev_rt_sock_set_read_deadline:
    mov x2, x1
    mov x1, 20
    b yev_a64_set_deadline_opt
    .globl yev_rt_sock_set_write_deadline
yev_rt_sock_set_write_deadline:
    mov x2, x1
    mov x1, 21
    b yev_a64_set_deadline_opt
    .globl yev_rt_sock_family
yev_rt_sock_family:
    b yev_a64_sock_family
    .globl yev_rt_sock_set_reuseport
yev_rt_sock_set_reuseport:
    mov x3, x1
    mov x1, 1
    mov x2, 15
    b yev_a64_bool_opt
    .globl yev_rt_sock_get_reuseport
yev_rt_sock_get_reuseport:
    mov x1, 1
    mov x2, 15
    b yev_a64_get_opt
    .globl yev_rt_sock_set_v6only
yev_rt_sock_set_v6only:
    mov x3, x1
    mov x1, 41
    mov x2, 26
    b yev_a64_bool_opt
    .globl yev_rt_sock_get_v6only
yev_rt_sock_get_v6only:
    mov x1, 41
    mov x2, 26
    b yev_a64_get_opt
    .globl yev_rt_tcp_set_quickack
yev_rt_tcp_set_quickack:
    mov x3, x1
    mov x1, 6
    mov x2, 12
    b yev_a64_bool_opt
    .globl yev_rt_tcp_get_quickack
yev_rt_tcp_get_quickack:
    mov x1, 6
    mov x2, 12
    b yev_a64_get_opt
    .globl yev_rt_tcp_set_cork
yev_rt_tcp_set_cork:
    mov x3, x1
    mov x1, 6
    mov x2, 3
    b yev_a64_bool_opt

    .globl yev_rt_sock_set_linger
yev_rt_sock_set_linger:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64_lg_fail
    cmp x1, 0
    b.lt .La64_lg_fail
    cmp x1, 1
    b.gt .La64_lg_fail
    cmp x2, 0
    b.lt .La64_lg_fail
    str w1, [sp, 16]
    str w2, [sp, 20]
    mov x1, 1
    mov x2, 13
    add x3, sp, 16
    mov x4, 8
    bl setsockopt
    cbnz w0, .La64_lg_err
    mov x0, 1
    b .La64_lg_ret
.La64_lg_err:
    bl yev_a64_record_errno
.La64_lg_fail:
    mov x0, 0
.La64_lg_ret:
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_sock_get_linger
yev_rt_sock_get_linger:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64_gl_fail
    str xzr, [sp, 16]
    mov x1, 8
    str x1, [sp, 24]
    mov x1, 1
    mov x2, 13
    add x3, sp, 16
    add x4, sp, 24
    bl getsockopt
    cbnz w0, .La64_gl_err
    ldr w0, [sp, 16]
    cbz w0, .La64_gl_off
    ldr w0, [sp, 20]
    b .La64_gl_ret
.La64_gl_off:
    mov x0, -2
    b .La64_gl_ret
.La64_gl_err:
    bl yev_a64_record_errno
.La64_gl_fail:
    mov x0, -1
.La64_gl_ret:
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_udp_shutdown
yev_rt_udp_shutdown:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64_us_fail
    cmp x1, 0
    b.lt .La64_us_fail
    cmp x1, 2
    b.gt .La64_us_fail
    bl shutdown
    cbnz w0, .La64_us_err
    mov x0, 1
    b .La64_us_ret
.La64_us_err:
    bl yev_a64_record_errno
.La64_us_fail:
    mov x0, 0
.La64_us_ret:
    ldp x29, x30, [sp], 16
    ret

# start_attempt: x0 addrinfo node -> x0 fd or -1,
# x1 = 1 connected / 0 in progress / errno on failure.
yev_a64_start_attempt:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    ldr w0, [x19, 4]
    ldr w1, [x19, 8]
    ldr w2, [x19, 12]
    bl socket
    cmp x0, 0
    b.lt .La64_sa_err
    mov x20, x0
    mov x1, 1
    bl yev_a64_set_nonblocking
    cbz x0, .La64_sa_close_err
    mov x0, x20
    ldr x1, [x19, 24]
    ldr w2, [x19, 16]
    bl connect
    cbz w0, .La64_sa_connected
    bl yev_a64_record_errno
    cmp x0, 115
    b.eq .La64_sa_progress
    mov x1, x0
    mov x0, x20
    bl close
    mov x0, -1
    b .La64_sa_ret
.La64_sa_connected:
    mov x0, x20
    mov x1, 1
    b .La64_sa_ret
.La64_sa_progress:
    mov x0, x20
    mov x1, 0
    b .La64_sa_ret
.La64_sa_close_err:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    ldr x1, [x0]
    mov x0, x20
    bl close
    mov x0, -1
    b .La64_sa_ret
.La64_sa_err:
    bl yev_a64_record_errno
    mov x1, x0
    mov x0, -1
.La64_sa_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 64
    ret

# dial_happy: x0 &String host, x1 port, x2 timeout_ms,
# x3 delay_ms -> fd or -1 (see x86-64 semantics).
yev_a64_dial_happy:
    sub sp, sp, 912
    stp x29, x30, [sp]
    mov x29, sp
    str x19, [sp, 864]
    str x20, [sp, 872]
    str x21, [sp, 880]
    str x22, [sp, 888]
    str x23, [sp, 896]
    mov x19, x0
    str x1, [sp, 856]
    str x2, [sp, 840]
    str x3, [sp, 848]
    cmp x1, 0
    b.lt .La64_dh_bad
    mov x0, 65535
    cmp x1, x0
    b.gt .La64_dh_bad
    cmp x2, 0
    b.lt .La64_dh_bad
    cmp x3, 0
    b.lt .La64_dh_bad
    bl yev_a64_clear_err
    bl yev_a64_w27_conn_err_reset
    mov x0, x19
    ldr x1, [sp, 856]
    mov x2, 0
    mov x3, 1
    mov x4, 0
    bl yev_a64_resolve
    cbz x0, .La64_dh_noaddr
    mov x22, x0
    mov x20, 0
    mov x21, x0
.La64_dh_collect:
    cbz x21, .La64_dh_collected
    cmp x20, 16
    b.hs .La64_dh_collected
    add x0, sp, 16
    str x21, [x0, x20, lsl 3]
    add x20, x20, 1
    ldr x21, [x21, 40]
    b .La64_dh_collect
.La64_dh_collected:
    str x20, [sp, 784]
    // interleave order by family
    mov x21, 0
.La64_dh_order:
    cmp x21, x20
    b.hs .La64_dh_order_done
    add x0, sp, 16
    ldr x0, [x0]
    ldr w0, [x0, 4]
    tst x21, 1
    b.eq .La64_dh_want
    mov x1, 12
    sub x0, x1, x0
.La64_dh_want:
    str x0, [sp, 816]
    mov x22, 0
    mov x23, -1
.La64_dh_scan:
    cmp x22, x20
    b.hs .La64_dh_scanned
    add x0, sp, 16
    ldr x0, [x0, x22, lsl 3]
    ldr w0, [x0, 4]
    ldr x1, [sp, 816]
    cmp x0, x1
    b.ne .La64_dh_scan_next
    mov x1, 0
.La64_dh_used:
    cmp x1, x21
    b.hs .La64_dh_free
    add x2, sp, 144
    ldr x2, [x2, x1, lsl 3]
    cmp x2, x22
    b.eq .La64_dh_scan_next
    add x1, x1, 1
    b .La64_dh_used
.La64_dh_free:
    mov x23, x22
    b .La64_dh_scanned
.La64_dh_scan_next:
    add x22, x22, 1
    b .La64_dh_scan
.La64_dh_scanned:
    cmp x23, -1
    b.ne .La64_dh_store
    mov x22, 0
.La64_dh_any:
    cmp x22, x20
    b.hs .La64_dh_order_done
    mov x1, 0
.La64_dh_any_used:
    cmp x1, x21
    b.hs .La64_dh_any_free
    add x2, sp, 144
    ldr x2, [x2, x1, lsl 3]
    cmp x2, x22
    b.eq .La64_dh_any_next
    add x1, x1, 1
    b .La64_dh_any_used
.La64_dh_any_free:
    mov x23, x22
    b .La64_dh_store
.La64_dh_any_next:
    add x22, x22, 1
    b .La64_dh_any
.La64_dh_store:
    add x0, sp, 144
    str x23, [x0, x21, lsl 3]
    add x0, sp, 272
    mov x1, -1
    str x1, [x0, x21, lsl 3]
    add x0, sp, 400
    str xzr, [x0, x21, lsl 3]
    add x21, x21, 1
    b .La64_dh_order
.La64_dh_order_done:
    str xzr, [sp, 792]
    str xzr, [sp, 816]
    mov x0, 1
    bl yev_a64_now_ms
    str x0, [sp, 808]
    str xzr, [sp, 800]
    ldr x1, [sp, 840]
    cbz x1, .La64_dh_loop
    add x0, x0, x1
    str x0, [sp, 800]
.La64_dh_loop:
    mov x0, 1
    bl yev_a64_now_ms
    str x0, [sp, 824]
    ldr x1, [sp, 800]
    cbz x1, .La64_dh_start_due
    cmp x0, x1
    b.hs .La64_dh_deadline
.La64_dh_start_due:
    ldr x21, [sp, 792]
    ldr x0, [sp, 784]
    cmp x21, x0
    b.hs .La64_dh_poll_setup
    ldr x0, [sp, 824]
    ldr x1, [sp, 808]
    cmp x0, x1
    b.lo .La64_dh_poll_setup
    add x0, sp, 144
    ldr x0, [x0, x21, lsl 3]
    add x1, sp, 16
    ldr x0, [x1, x0, lsl 3]
    bl yev_a64_start_attempt
    add x2, sp, 792
    ldr x3, [x2]
    add x3, x3, 1
    str x3, [x2]
    cmp x0, -1
    b.eq .La64_dh_start_failed
    add x2, sp, 272
    str x0, [x2, x21, lsl 3]
    cbnz x1, .La64_dh_success
    add x2, sp, 400
    mov x3, 1
    str x3, [x2, x21, lsl 3]
    b .La64_dh_after_start
.La64_dh_start_failed:
    str x1, [sp, 816]
    add x0, sp, 144
    ldr x0, [x0, x21, lsl 3]
    add x2, sp, 16
    ldr x0, [x2, x0, lsl 3]
    ldr x0, [x0, 24]
    ldr x1, [sp, 856]
    ldr x2, [sp, 816]
    bl yev_a64_w27_conn_err_record
    add x2, sp, 400
    mov x3, 2
    str x3, [x2, x21, lsl 3]
.La64_dh_after_start:
    ldr x0, [sp, 824]
    ldr x1, [sp, 848]
    add x0, x0, x1
    str x0, [sp, 808]
    b .La64_dh_start_due
.La64_dh_poll_setup:
    mov x21, 0
    mov x22, 0
.La64_dh_build:
    ldr x0, [sp, 792]
    cmp x21, x0
    b.hs .La64_dh_built
    add x0, sp, 400
    ldr x0, [x0, x21, lsl 3]
    cmp x0, 1
    b.ne .La64_dh_build_next
    add x0, sp, 272
    ldr x0, [x0, x21, lsl 3]
    add x1, sp, 528
    add x1, x1, x22, lsl 3
    str w0, [x1]
    mov w0, 4
    strh w0, [x1, 4]
    strh wzr, [x1, 6]
    add x1, sp, 656
    str x21, [x1, x22, lsl 3]
    add x22, x22, 1
.La64_dh_build_next:
    add x21, x21, 1
    b .La64_dh_build
.La64_dh_built:
    cbnz x22, .La64_dh_poll
    ldr x0, [sp, 792]
    ldr x1, [sp, 784]
    cmp x0, x1
    b.hs .La64_dh_all_failed
    ldr x2, [sp, 808]
    ldr x0, [sp, 824]
    sub x2, x2, x0
    cmp x2, 0
    b.le .La64_dh_loop
    ldr x1, [sp, 800]
    cbz x1, .La64_dh_sleep
    sub x1, x1, x0
    cmp x2, x1
    b.ls .La64_dh_sleep
    mov x2, x1
.La64_dh_sleep:
    mov x0, 0
    mov x1, 0
    bl poll
    b .La64_dh_loop
.La64_dh_poll:
    str x22, [sp, 832]
    mov x2, -1
    ldr x0, [sp, 792]
    ldr x1, [sp, 784]
    cmp x0, x1
    b.hs .La64_dh_slice_deadline
    ldr x2, [sp, 808]
    ldr x0, [sp, 824]
    sub x2, x2, x0
    cmp x2, 0
    b.ge .La64_dh_slice_deadline
    mov x2, 0
.La64_dh_slice_deadline:
    ldr x1, [sp, 800]
    cbz x1, .La64_dh_do_poll
    ldr x0, [sp, 824]
    sub x1, x1, x0
    cmp x2, -1
    b.eq .La64_dh_slice_set
    cmp x2, x1
    b.ls .La64_dh_do_poll
.La64_dh_slice_set:
    mov x2, x1
.La64_dh_do_poll:
    cmp x2, 0
    b.ge .La64_dh_poll_call
    mov x2, 0
.La64_dh_poll_call:
    add x0, sp, 528
    ldr x1, [sp, 832]
    bl poll
    cmp x0, 0
    b.gt .La64_dh_revents_init
    b.eq .La64_dh_loop
    bl yev_a64_record_errno
    cmp x0, 4
    b.eq .La64_dh_loop
    str x0, [sp, 816]
    b .La64_dh_fail_close
.La64_dh_revents_init:
    mov x21, 0
.La64_dh_revents:
    ldr x0, [sp, 832]
    cmp x21, x0
    b.hs .La64_dh_loop
    add x0, sp, 528
    add x0, x0, x21, lsl 3
    ldrh w0, [x0, 6]
    cbz w0, .La64_dh_revents_next
    add x0, sp, 656
    ldr x22, [x0, x21, lsl 3]
    str xzr, [sp, 816]
    mov x0, 4
    str x0, [sp, 824]
    add x0, sp, 272
    ldr x0, [x0, x22, lsl 3]
    mov x1, 1
    mov x2, 4
    add x3, sp, 816
    add x4, sp, 824
    bl getsockopt
    cbnz w0, .La64_dh_attempt_err
    ldr w0, [sp, 816]
    cbz w0, .La64_dh_attempt_success
    str x0, [sp, 816]
    b .La64_dh_attempt_failed
.La64_dh_attempt_err:
    bl yev_a64_record_errno
    str x0, [sp, 816]
.La64_dh_attempt_failed:
    add x0, sp, 144
    ldr x0, [x0, x22, lsl 3]
    add x2, sp, 16
    ldr x0, [x2, x0, lsl 3]
    ldr x0, [x0, 24]
    ldr x1, [sp, 856]
    ldr x2, [sp, 816]
    bl yev_a64_w27_conn_err_record
    add x0, sp, 272
    ldr x0, [x0, x22, lsl 3]
    bl close
    add x0, sp, 272
    mov x1, -1
    str x1, [x0, x22, lsl 3]
    add x0, sp, 400
    mov x1, 2
    str x1, [x0, x22, lsl 3]
    b .La64_dh_revents_next
.La64_dh_attempt_success:
    mov x21, x22
    b .La64_dh_success
.La64_dh_revents_next:
    add x21, x21, 1
    b .La64_dh_revents
.La64_dh_success:
    add x0, sp, 272
    ldr x23, [x0, x21, lsl 3]
    mov x1, -1
    str x1, [x0, x21, lsl 3]
    mov x21, 0
.La64_dh_close_others:
    ldr x0, [sp, 784]
    cmp x21, x0
    b.hs .La64_dh_restore
    add x0, sp, 272
    ldr x0, [x0, x21, lsl 3]
    cmp x0, -1
    b.eq .La64_dh_close_next
    bl close
.La64_dh_close_next:
    add x21, x21, 1
    b .La64_dh_close_others
.La64_dh_restore:
    // freeaddrinfo needs the head pointer; it was kept
    // in the first collected node slot order array base
    // is not the head, so resolve head is nodes[0].
    add x0, sp, 16
    ldr x0, [x0]
    bl freeaddrinfo
    mov x0, x23
    mov x1, 0
    bl yev_a64_set_nonblocking
    mov x0, x23
    b .La64_dh_ret
.La64_dh_deadline:
    mov x0, 110
    str x0, [sp, 816]
    b .La64_dh_fail_close
.La64_dh_all_failed:
    ldr x0, [sp, 816]
    cbnz x0, .La64_dh_fail_close
    mov x0, 111
    str x0, [sp, 816]
.La64_dh_fail_close:
    mov x21, 0
.La64_dh_fail_loop:
    ldr x0, [sp, 784]
    cmp x21, x0
    b.hs .La64_dh_fail_done
    add x0, sp, 400
    ldr x0, [x0, x21, lsl 3]
    cmp x0, 1
    b.ne .La64_dh_fail_close_one
    add x0, sp, 144
    ldr x0, [x0, x21, lsl 3]
    add x2, sp, 16
    ldr x0, [x2, x0, lsl 3]
    ldr x0, [x0, 24]
    ldr x1, [sp, 856]
    ldr x2, [sp, 816]
    bl yev_a64_w27_conn_err_record
.La64_dh_fail_close_one:
    add x0, sp, 272
    ldr x0, [x0, x21, lsl 3]
    cmp x0, -1
    b.eq .La64_dh_fail_next
    bl close
.La64_dh_fail_next:
    add x21, x21, 1
    b .La64_dh_fail_loop
.La64_dh_fail_done:
    add x0, sp, 16
    ldr x0, [x0]
    bl freeaddrinfo
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    ldr x1, [sp, 816]
    str x1, [x0]
    mov x0, -1
    b .La64_dh_ret
.La64_dh_noaddr:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 2
    str x1, [x0]
    mov x0, -1
    b .La64_dh_ret
.La64_dh_bad:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 22
    str x1, [x0]
    mov x0, -1
.La64_dh_ret:
    ldr x19, [sp, 864]
    ldr x20, [sp, 872]
    ldr x21, [sp, 880]
    ldr x22, [sp, 888]
    ldr x23, [sp, 896]
    ldp x29, x30, [sp]
    add sp, sp, 912
    ret

    .globl yev_rt_tcp_connect_happy
yev_rt_tcp_connect_happy:
    b yev_a64_dial_happy

    .globl yev_rt_tcp_connect_start
yev_rt_tcp_connect_start:
    stp x29, x30, [sp, -80]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    cmp x20, 0
    b.lt .La64_cst_bad
    mov x0, 65535
    cmp x20, x0
    b.gt .La64_cst_bad
    bl yev_a64_clear_err
    bl yev_a64_w27_conn_err_reset
    mov x0, x19
    mov x1, x20
    mov x2, 0
    mov x3, 1
    mov x4, 0
    bl yev_a64_resolve
    cbz x0, .La64_cst_noaddr
    str x0, [sp, 32]
    bl yev_a64_start_attempt
    str x0, [sp, 40]
    str x1, [sp, 48]
    ldr x0, [sp, 32]
    bl freeaddrinfo
    ldr x0, [sp, 40]
    cmp x0, -1
    b.ne .La64_cst_ret
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    ldr x1, [sp, 48]
    str x1, [x0]
    ldr x0, [sp, 32]
    ldr x0, [x0, 24]
    mov x1, x20
    ldr x2, [sp, 48]
    bl yev_a64_w27_conn_err_record
    mov x0, -1
    b .La64_cst_ret
.La64_cst_noaddr:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 2
    str x1, [x0]
    mov x0, -1
    b .La64_cst_ret
.La64_cst_bad:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 22
    str x1, [x0]
    mov x0, -1
.La64_cst_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 80
    ret

    .globl yev_rt_sock_connect_result
yev_rt_sock_connect_result:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    mov x1, 2
    mov x2, -1
    mov x3, 0
    bl yev_a64_poll2
    cmp x0, -1
    b.eq .La64_cr_poll_err
    cbz x0, .La64_cr_progress
    str xzr, [sp, 24]
    mov x0, 4
    str x0, [sp, 32]
    mov x0, x19
    mov x1, 1
    mov x2, 4
    add x3, sp, 24
    add x4, sp, 32
    bl getsockopt
    cbnz w0, .La64_cr_err
    ldr w0, [sp, 24]
    cbnz w0, .La64_cr_so_err
    mov x0, x19
    mov x1, 0
    bl yev_a64_set_nonblocking
    mov x0, 0
    b .La64_cr_ret
.La64_cr_progress:
    mov x0, 1
    b .La64_cr_ret
.La64_cr_so_err:
    adrp x1, yev_w12_last_error
    add x1, x1, :lo12:yev_w12_last_error
    str x0, [x1]
    neg x0, x0
    b .La64_cr_ret
.La64_cr_err:
    bl yev_a64_record_errno
.La64_cr_poll_err:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    ldr x0, [x0]
    neg x0, x0
.La64_cr_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 64
    ret

    .globl yev_rt_tcp_connect_deadline
yev_rt_tcp_connect_deadline:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    mov x0, x2
    bl yev_a64_remaining
    cbz x0, .La64_cd_expired
    mov x2, x0
    mov x0, x19
    mov x1, x20
    mov x3, 250
    bl yev_a64_dial_happy
    b .La64_cd_ret
.La64_cd_expired:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 110
    str x1, [x0]
    mov x0, -1
.La64_cd_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_tcp_accept_deadline
yev_rt_tcp_accept_deadline:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x0, x1
    bl yev_a64_remaining
    mov x20, x0
    mov x1, x0
    mov x0, x19
    bl yev_rt_tcp_accept_timeout
    cmp x0, -1
    b.ne .La64_adl_ret
    adrp x1, yev_w12_last_error
    add x1, x1, :lo12:yev_w12_last_error
    ldr x2, [x1]
    cmp x2, 110
    b.eq .La64_adl_ret
    cbnz x20, .La64_adl_ret
    mov x2, 110
    str x2, [x1]
.La64_adl_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret

# ---- datagram truncation, scatter/gather, batching ----

    .globl yev_rt_udp_recv_trunc
yev_rt_udp_recv_trunc:
    stp x29, x30, [sp, -96]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x19, x0
    mov x20, x1
    cmp x19, 0
    b.lt .La64_ut_empty
    cmp x20, 1
    b.lt .La64_ut_bad
    mov x0, 65536
    cmp x20, x0
    b.gt .La64_ut_bad
    mov x0, x20
    bl yev_rt_alloc_zero
    cbz x0, .La64_ut_empty
    mov x21, x0
.La64_ut_again:
    mov x0, 28
    str x0, [sp, 80]
    mov x0, x19
    mov x1, x21
    mov x2, x20
    mov x3, 32
    add x4, sp, 48
    add x5, sp, 80
    bl recvfrom
    cmp x0, 0
    b.ge .La64_ut_got
    bl yev_a64_record_errno
    cmp x0, 4
    b.eq .La64_ut_again
    mov x0, x21
    bl yev_rt_free
    bl yev_w11_empty_string
    b .La64_ut_ret
.La64_ut_got:
    adrp x1, yev_a64_last_dgram
    add x1, x1, :lo12:yev_a64_last_dgram
    str x0, [x1]
    mov x22, x0
    cmp x22, x20
    b.ls .La64_ut_len_ok
    mov x22, x20
.La64_ut_len_ok:
    mov x0, x19
    add x1, sp, 48
    bl yev_a64_peer_record
    mov x0, x21
    mov x1, x22
    bl yev_rt_string_from
    mov x22, x0
    mov x0, x21
    bl yev_rt_free
    mov x0, x22
    b .La64_ut_ret
.La64_ut_bad:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 22
    str x1, [x0]
.La64_ut_empty:
    bl yev_w11_empty_string
.La64_ut_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 96
    ret

    .globl yev_rt_udp_last_datagram_len
yev_rt_udp_last_datagram_len:
    adrp x0, yev_a64_last_dgram
    add x0, x0, :lo12:yev_a64_last_dgram
    ldr x0, [x0]
    ret

# build_iovecs: x0 List<String>, x1 out (cap 64)
# -> x0 count or -1, x1 total bytes
yev_a64_build_iovecs:
    ldr x2, [x0, 8]
    cmp x2, 64
    b.hi .La64_bi_fail
    ldr x3, [x0]
    mov x4, 0
    mov x5, 0
.La64_bi_loop:
    cmp x4, x2
    b.hs .La64_bi_done
    ldr x6, [x3, x4, lsl 3]
    ldr x7, [x6]
    ldr x8, [x6, 8]
    add x9, x1, x4, lsl 4
    str x7, [x9]
    str x8, [x9, 8]
    add x5, x5, x8
    add x4, x4, 1
    b .La64_bi_loop
.La64_bi_done:
    mov x0, x2
    mov x1, x5
    ret
.La64_bi_fail:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 22
    str x1, [x0]
    mov x0, -1
    mov x1, 0
    ret

    .globl yev_rt_tcp_send_parts
yev_rt_tcp_send_parts:
    sub sp, sp, 1120
    stp x29, x30, [sp]
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    mov x19, x0
    cmp x19, 0
    b.lt .La64_tsp_bad
    mov x0, x1
    add x1, sp, 64
    bl yev_a64_build_iovecs
    cmp x0, -1
    b.eq .La64_tsp_fail
    mov x20, x0
    mov x21, x1
    mov x22, 0
    mov x23, 0
.La64_tsp_loop:
    cmp x22, x21
    b.hs .La64_tsp_done
    cmp x23, x20
    b.hs .La64_tsp_done
    mov x0, x19
    add x1, sp, 64
    add x1, x1, x23, lsl 4
    sub x2, x20, x23
    bl writev
    cmp x0, 0
    b.gt .La64_tsp_wrote
    b.eq .La64_tsp_done
    bl yev_a64_record_errno
    cmp x0, 4
    b.eq .La64_tsp_loop
    cbnz x22, .La64_tsp_done
    mov x0, -1
    b .La64_tsp_ret
.La64_tsp_wrote:
    add x22, x22, x0
    mov x3, x0
.La64_tsp_consume:
    cbz x3, .La64_tsp_loop
    add x4, sp, 64
    add x4, x4, x23, lsl 4
    ldr x5, [x4, 8]
    cmp x3, x5
    b.lo .La64_tsp_partial
    sub x3, x3, x5
    add x23, x23, 1
    b .La64_tsp_consume
.La64_tsp_partial:
    ldr x5, [x4]
    add x5, x5, x3
    str x5, [x4]
    ldr x5, [x4, 8]
    sub x5, x5, x3
    str x5, [x4, 8]
    b .La64_tsp_loop
.La64_tsp_done:
    mov x0, x22
    b .La64_tsp_ret
.La64_tsp_fail:
    mov x0, -1
    b .La64_tsp_ret
.La64_tsp_bad:
    mov x0, -1
.La64_tsp_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldp x29, x30, [sp]
    add sp, sp, 1120
    ret

    .globl yev_rt_udp_send_parts
yev_rt_udp_send_parts:
    sub sp, sp, 1152
    stp x29, x30, [sp]
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    cmp x19, 0
    b.lt .La64_usp_fail
    mov x0, x1
    add x1, sp, 128
    bl yev_a64_build_iovecs
    cmp x0, -1
    b.eq .La64_usp_fail
    mov x20, x0
    mov x21, x1
    str xzr, [sp, 64]
    str xzr, [sp, 72]
    add x0, sp, 128
    str x0, [sp, 80]
    str x20, [sp, 88]
    str xzr, [sp, 96]
    str xzr, [sp, 104]
    str wzr, [sp, 112]
.La64_usp_again:
    mov x0, x19
    add x1, sp, 64
    mov x2, 0
    bl sendmsg
    cmp x0, x21
    b.eq .La64_usp_ok
    cmp x0, 0
    b.ge .La64_usp_fail
    bl yev_a64_record_errno
    cmp x0, 4
    b.eq .La64_usp_again
    b .La64_usp_fail
.La64_usp_ok:
    mov x0, 1
    b .La64_usp_ret
.La64_usp_fail:
    mov x0, 0
.La64_usp_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp]
    add sp, sp, 1152
    ret

    .globl yev_rt_udp_send_batch
yev_rt_udp_send_batch:
    stp x29, x30, [sp, -80]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    mov x19, x0
    mov x20, x1
    cmp x19, 0
    b.lt .La64_usb_bad
    ldr x21, [x20, 8]
    cmp x21, 64
    b.hi .La64_usb_bad2
    cbz x21, .La64_usb_zero
    mov x0, 8192
    mov x1, 1
    bl yev_rt_alloc_zero
    cbz x0, .La64_usb_bad
    mov x22, x0
    mov x23, 0
.La64_usb_build:
    cmp x23, x21
    b.hs .La64_usb_call
    ldr x0, [x20]
    ldr x0, [x0, x23, lsl 3]
    ldr x1, [x0]
    ldr x2, [x0, 8]
    add x3, x22, 4096
    add x3, x3, x23, lsl 4
    str x1, [x3]
    str x2, [x3, 8]
    add x4, x22, x23, lsl 6
    str x3, [x4, 16]
    mov x5, 1
    str x5, [x4, 24]
    add x23, x23, 1
    b .La64_usb_build
.La64_usb_call:
    mov x0, x19
    mov x1, x22
    mov x2, x21
    mov x3, 0
    bl sendmmsg
    cmp x0, 0
    b.ge .La64_usb_sent
    bl yev_a64_record_errno
    cmp x0, 4
    b.eq .La64_usb_call
    mov x23, -1
    b .La64_usb_free
.La64_usb_sent:
    mov x23, x0
.La64_usb_free:
    mov x0, x22
    bl yev_rt_free
    mov x0, x23
    b .La64_usb_ret
.La64_usb_zero:
    mov x0, 0
    b .La64_usb_ret
.La64_usb_bad2:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 22
    str x1, [x0]
.La64_usb_bad:
    mov x0, -1
.La64_usb_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldp x29, x30, [sp], 80
    ret

    .globl yev_rt_udp_recv_batch
yev_rt_udp_recv_batch:
    stp x29, x30, [sp, -96]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    str x24, [sp, 56]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    cmp x19, 0
    b.lt .La64_urb_empty
    cmp x20, 1
    b.lt .La64_urb_bad
    cmp x20, 16
    b.gt .La64_urb_bad
    cmp x21, 1
    b.lt .La64_urb_bad
    mov x0, 65536
    cmp x21, x0
    b.gt .La64_urb_bad
    mul x0, x20, x21
    add x0, x0, 2048
    mov x1, 1
    bl yev_rt_alloc_zero
    cbz x0, .La64_urb_empty
    mov x22, x0
    mov x23, 0
.La64_urb_build:
    cmp x23, x20
    b.hs .La64_urb_call
    add x3, x22, 1024
    add x3, x3, x23, lsl 4
    mul x4, x23, x21
    add x4, x4, 2048
    add x4, x22, x4
    str x4, [x3]
    str x21, [x3, 8]
    add x4, x22, 1280
    add x4, x4, x23, lsl 5
    add x5, x22, x23, lsl 6
    str x4, [x5]
    mov w4, 28
    str w4, [x5, 8]
    str x3, [x5, 16]
    mov x4, 1
    str x4, [x5, 24]
    add x23, x23, 1
    b .La64_urb_build
.La64_urb_call:
    mov x0, x19
    mov x1, x22
    mov x2, x20
    mov x3, 65536
    mov x4, 0
    bl recvmmsg
    cmp x0, 0
    b.ge .La64_urb_got
    bl yev_a64_record_errno
    cmp x0, 4
    b.eq .La64_urb_call
    mov x0, x22
    bl yev_rt_free
    bl yev_w11_empty_string
    b .La64_urb_ret
.La64_urb_got:
    str x0, [sp, 64]
    sub x0, x0, 1
    add x1, x22, 1280
    add x1, x1, x0, lsl 5
    mov x0, x19
    bl yev_a64_peer_record
    add x0, x21, 16
    mul x0, x0, x20
    bl yev_rt_alloc_zero
    cbz x0, .La64_urb_free_empty
    mov x23, x0
    mov x24, x0
    str x0, [sp, 72]
    mov x20, 0
.La64_urb_encode:
    ldr x0, [sp, 64]
    cmp x20, x0
    b.hs .La64_urb_make
    add x0, x22, x20, lsl 6
    ldr w0, [x0, 56]
    str x0, [sp, 80]
    mov x0, x24
    mov x1, 32
    adrp x2, .La64_urb_fmt
    add x2, x2, :lo12:.La64_urb_fmt
    ldr x3, [sp, 80]
    bl snprintf
    add x24, x24, x0
    ldr x2, [sp, 80]
    cmp x2, x21
    b.ls .La64_urb_copy_len
    mov x2, x21
.La64_urb_copy_len:
    mul x1, x20, x21
    add x1, x1, 2048
    add x1, x22, x1
    mov x0, x24
    str x2, [sp, 80]
    bl memcpy
    ldr x2, [sp, 80]
    add x24, x24, x2
    mov w0, 59
    strb w0, [x24], 1
    add x20, x20, 1
    b .La64_urb_encode
.La64_urb_make:
    ldr x0, [sp, 72]
    sub x1, x24, x0
    bl yev_rt_string_from
    mov x23, x0
    ldr x0, [sp, 72]
    bl yev_rt_free
    mov x0, x22
    bl yev_rt_free
    mov x0, x23
    b .La64_urb_ret
.La64_urb_free_empty:
    mov x0, x22
    bl yev_rt_free
    bl yev_w11_empty_string
    b .La64_urb_ret
.La64_urb_bad:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 22
    str x1, [x0]
.La64_urb_empty:
    bl yev_w11_empty_string
.La64_urb_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldr x24, [sp, 56]
    ldp x29, x30, [sp], 96
    ret

    .section .rodata
.La64_urb_fmt: .asciz "%lld:"
    .text


# ---- closure27-c Stage 11 tails (AArch64) ----
# getaddrinfo already provides NSS dispatch and RFC 6724
# sorting (with gai.conf) in the platform resolver; this
# block adds the same builtin surface as x86-64:
# net_nss_hosts, net_sort_addresses (default policy),
# unbound sockets, batch receive with senders, and
# connect-error aggregation.

yev_a64_w27_conn_err_reset:
    adrp x0, yev_a64_w27_conn_err_len
    add x0, x0, :lo12:yev_a64_w27_conn_err_len
    str xzr, [x0]
    ret

# conn_err_record: x0 = sockaddr, x1 = port, x2 = errno
yev_a64_w27_conn_err_record:
    stp x29, x30, [sp, -144]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    cmp x21, 0
    b.le .La64w27_ce_ret
    ldrh w0, [x19]
    cmp w0, 2
    b.eq .La64w27_ce_v4
    cmp w0, 10
    b.ne .La64w27_ce_ret
    mov x0, 10
    add x1, x19, 8
    b .La64w27_ce_ntop
.La64w27_ce_v4:
    mov x0, 2
    add x1, x19, 4
.La64w27_ce_ntop:
    add x2, sp, 48
    mov x3, 64
    bl inet_ntop
    cbz x0, .La64w27_ce_ret
    add x0, sp, 48
    bl strlen
    str x0, [sp, 40]
    adrp x0, yev_a64_w27_conn_err_len
    add x0, x0, :lo12:yev_a64_w27_conn_err_len
    ldr x1, [x0]
    ldr x2, [sp, 40]
    add x2, x2, x1
    add x2, x2, 24
    mov x3, 2040
    cmp x2, x3
    b.hi .La64w27_ce_ret
    adrp x0, yev_a64_w27_conn_err_buf
    add x0, x0, :lo12:yev_a64_w27_conn_err_buf
    adrp x1, yev_a64_w27_conn_err_len
    add x1, x1, :lo12:yev_a64_w27_conn_err_len
    ldr x1, [x1]
    add x0, x0, x1
    str x0, [sp, 112]
    add x1, sp, 48
    ldr x2, [sp, 40]
    bl memcpy
    ldr x0, [sp, 112]
    ldr x1, [sp, 40]
    add x0, x0, x1
    mov w1, 32
    strb w1, [x0], 1
    mov x1, 32
    adrp x2, .La64w27_fmt_dec
    add x2, x2, :lo12:.La64w27_fmt_dec
    mov x3, x20
    str x0, [sp, 120]
    bl snprintf
    ldr x0, [sp, 120]
    bl strlen
    ldr x1, [sp, 120]
    add x0, x1, x0
    mov w1, 32
    strb w1, [x0], 1
    mov x1, 32
    adrp x2, .La64w27_fmt_dec
    add x2, x2, :lo12:.La64w27_fmt_dec
    mov x3, x21
    str x0, [sp, 120]
    bl snprintf
    ldr x0, [sp, 120]
    bl strlen
    ldr x1, [sp, 120]
    add x0, x1, x0
    mov w1, 59
    strb w1, [x0], 1
    strb wzr, [x0]
    adrp x1, yev_a64_w27_conn_err_buf
    add x1, x1, :lo12:yev_a64_w27_conn_err_buf
    sub x0, x0, x1
    adrp x1, yev_a64_w27_conn_err_len
    add x1, x1, :lo12:yev_a64_w27_conn_err_len
    str x0, [x1]
.La64w27_ce_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 144
    ret

    .globl yev_rt_net_connect_errors
yev_rt_net_connect_errors:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    adrp x0, yev_a64_w27_conn_err_buf
    add x0, x0, :lo12:yev_a64_w27_conn_err_buf
    adrp x1, yev_a64_w27_conn_err_len
    add x1, x1, :lo12:yev_a64_w27_conn_err_len
    ldr x1, [x1]
    bl yev_rt_string_from
    ldp x29, x30, [sp], 16
    ret

# tok_eq_ci: x0 ptr, x1 len, x2 cstr -> x0 1/0
yev_a64_w27_tok_eq:
    mov x3, 0
.La64w27_te_loop:
    cmp x3, x1
    b.hs .La64w27_te_end
    ldrb w4, [x0, x3]
    cmp w4, 65
    b.lo .La64w27_te_a
    cmp w4, 90
    b.hi .La64w27_te_a
    add w4, w4, 32
.La64w27_te_a:
    ldrb w5, [x2, x3]
    cbz w5, .La64w27_te_no
    cmp w5, 65
    b.lo .La64w27_te_b
    cmp w5, 90
    b.hi .La64w27_te_b
    add w5, w5, 32
.La64w27_te_b:
    cmp w4, w5
    b.ne .La64w27_te_no
    add x3, x3, 1
    b .La64w27_te_loop
.La64w27_te_end:
    ldrb w4, [x2, x3]
    cbnz w4, .La64w27_te_no
    mov x0, 1
    ret
.La64w27_te_no:
    mov x0, 0
    ret

# net_nss_hosts: normalized hosts: line of
# /etc/nsswitch.conf, or the glibc default.
# Frame: out sp+16 (1024), slots sp+1040...
    .globl yev_rt_net_nss_hosts
yev_rt_net_nss_hosts:
    sub sp, sp, 1120
    stp x29, x30, [sp]
    mov x29, sp
    str x19, [sp, 1040]
    str x20, [sp, 1048]
    str x21, [sp, 1056]
    str x22, [sp, 1064]
    str x23, [sp, 1072]
    add x0, sp, 16
    mov x1, 0
    mov x2, 1024
    bl memset
    adrp x0, .La64w27_path_nsswitch
    add x0, x0, :lo12:.La64w27_path_nsswitch
    mov x1, 0
    bl open
    cmp x0, 0
    b.lt .La64w27_nc_default
    str x0, [sp, 1080]
    mov x0, 65536
    bl yev_rt_alloc_zero
    cbz x0, .La64w27_nc_close_default
    mov x19, x0
    mov x20, 0
.La64w27_nc_read:
    mov x0, 65535
    sub x2, x0, x20
    cbz x2, .La64w27_nc_read_done
    ldr x0, [sp, 1080]
    add x1, x19, x20
    bl read
    cmp x0, 0
    b.le .La64w27_nc_read_done
    add x20, x20, x0
    b .La64w27_nc_read
.La64w27_nc_read_done:
    ldr x0, [sp, 1080]
    bl close
    mov x21, 0
.La64w27_nc_line:
    cmp x21, x20
    b.hs .La64w27_nc_notfound
    mov x22, x21
.La64w27_nc_lead:
    cmp x22, x20
    b.hs .La64w27_nc_notfound
    ldrb w0, [x19, x22]
    cmp w0, 32
    b.eq .La64w27_nc_lead_next
    cmp w0, 9
    b.eq .La64w27_nc_lead_next
    b .La64w27_nc_word
.La64w27_nc_lead_next:
    add x22, x22, 1
    b .La64w27_nc_lead
.La64w27_nc_word:
    cmp w0, 10
    b.eq .La64w27_nc_next_line
    cmp w0, 35
    b.eq .La64w27_nc_skip_line
    mov x23, x22
.La64w27_nc_word_scan:
    cmp x22, x20
    b.hs .La64w27_nc_word_done
    ldrb w0, [x19, x22]
    cmp w0, 32
    b.eq .La64w27_nc_word_done
    cmp w0, 9
    b.eq .La64w27_nc_word_done
    cmp w0, 58
    b.eq .La64w27_nc_word_done
    cmp w0, 10
    b.eq .La64w27_nc_word_done
    add x22, x22, 1
    b .La64w27_nc_word_scan
.La64w27_nc_word_done:
    add x0, x19, x23
    sub x1, x22, x23
    adrp x2, .La64w27_kw_hosts
    add x2, x2, :lo12:.La64w27_kw_hosts
    bl yev_a64_w27_tok_eq
    cbz x0, .La64w27_nc_skip_from
.La64w27_nc_colon_ws:
    cmp x22, x20
    b.hs .La64w27_nc_notfound
    ldrb w0, [x19, x22]
    cmp w0, 32
    b.eq .La64w27_nc_colon_next
    cmp w0, 9
    b.eq .La64w27_nc_colon_next
    b .La64w27_nc_colon
.La64w27_nc_colon_next:
    add x22, x22, 1
    b .La64w27_nc_colon_ws
.La64w27_nc_colon:
    cmp w0, 58
    b.ne .La64w27_nc_skip_from
    add x22, x22, 1
    mov x23, 0
    str xzr, [sp, 1088]
.La64w27_nc_copy:
    cmp x22, x20
    b.hs .La64w27_nc_copied
    ldrb w0, [x19, x22]
    cmp w0, 10
    b.eq .La64w27_nc_copied
    cmp w0, 35
    b.eq .La64w27_nc_copied
    cmp w0, 32
    b.eq .La64w27_nc_copy_ws
    cmp w0, 9
    b.eq .La64w27_nc_copy_ws
    cmp w0, 13
    b.eq .La64w27_nc_copy_ws
    ldr x1, [sp, 1088]
    cbz x1, .La64w27_nc_copy_char
    cbz x23, .La64w27_nc_copy_char
    cmp x23, 1022
    b.hs .La64w27_nc_copied
    add x1, sp, 16
    mov w2, 32
    strb w2, [x1, x23]
    add x23, x23, 1
.La64w27_nc_copy_char:
    str xzr, [sp, 1088]
    cmp x23, 1023
    b.hs .La64w27_nc_copied
    add x1, sp, 16
    strb w0, [x1, x23]
    add x23, x23, 1
    add x22, x22, 1
    b .La64w27_nc_copy
.La64w27_nc_copy_ws:
    mov x1, 1
    str x1, [sp, 1088]
    add x22, x22, 1
    b .La64w27_nc_copy
.La64w27_nc_copied:
    cbz x23, .La64w27_nc_notfound
    mov x0, x19
    bl yev_rt_free
    add x0, sp, 16
    mov x1, x23
    bl yev_rt_string_from
    b .La64w27_nc_ret
.La64w27_nc_skip_from:
    mov x21, x22
.La64w27_nc_skip_line:
    cmp x21, x20
    b.hs .La64w27_nc_notfound
    ldrb w0, [x19, x21]
    cmp w0, 10
    b.eq .La64w27_nc_next_line
    add x21, x21, 1
    b .La64w27_nc_skip_line
.La64w27_nc_next_line:
    add x21, x21, 1
    b .La64w27_nc_line
.La64w27_nc_notfound:
    mov x0, x19
    bl yev_rt_free
    b .La64w27_nc_default
.La64w27_nc_close_default:
    ldr x0, [sp, 1080]
    bl close
.La64w27_nc_default:
    adrp x0, .La64w27_nss_default
    add x0, x0, :lo12:.La64w27_nss_default
    str x0, [sp, 1080]
    bl strlen
    mov x1, x0
    ldr x0, [sp, 1080]
    bl yev_rt_string_from
.La64w27_nc_ret:
    ldr x19, [sp, 1040]
    ldr x20, [sp, 1048]
    ldr x21, [sp, 1056]
    ldr x22, [sp, 1064]
    ldr x23, [sp, 1072]
    ldp x29, x30, [sp]
    add sp, sp, 1120
    ret

# class_of: x0 = normalized 16 bytes, x1 = family
# -> x0 precedence, x1 scope, x2 usable (RFC 6724
# default table; gai.conf is applied by getaddrinfo
# itself for resolver results).
yev_a64_w27_class_of:
    mov x3, 40
    mov x4, 14
    mov x5, 1
    // all-zero head?
    mov x6, 0
    mov x7, 1
.La64w27_co_zero:
    cmp x6, 15
    b.hs .La64w27_co_zero_done
    ldrb w8, [x0, x6]
    cbz w8, .La64w27_co_zero_next
    mov x7, 0
.La64w27_co_zero_next:
    add x6, x6, 1
    b .La64w27_co_zero
.La64w27_co_zero_done:
    cbz x7, .La64w27_co_mapped_check
    ldrb w8, [x0, 15]
    cbz w8, .La64w27_co_unspec
    cmp w8, 1
    b.eq .La64w27_co_loop6
    b .La64w27_co_compat
.La64w27_co_unspec:
    mov x3, 1
    mov x4, 1
    mov x5, 0
    b .La64w27_co_done
.La64w27_co_loop6:
    mov x3, 50
    mov x4, 1
    b .La64w27_co_done
.La64w27_co_compat:
    mov x3, 1
    b .La64w27_co_done
.La64w27_co_mapped_check:
    mov x6, 0
    mov x7, 1
.La64w27_co_map_scan:
    cmp x6, 10
    b.hs .La64w27_co_map_ff
    ldrb w8, [x0, x6]
    cbz w8, .La64w27_co_map_next
    mov x7, 0
.La64w27_co_map_next:
    add x6, x6, 1
    b .La64w27_co_map_scan
.La64w27_co_map_ff:
    cbz x7, .La64w27_co_prefixes
    ldrb w8, [x0, 10]
    cmp w8, 255
    b.ne .La64w27_co_compat2
    ldrb w8, [x0, 11]
    cmp w8, 255
    b.ne .La64w27_co_compat2
    mov x3, 35
    ldrb w8, [x0, 12]
    cmp w8, 127
    b.eq .La64w27_co_mapped_link
    cmp w8, 169
    b.ne .La64w27_co_mapped_zero
    ldrb w8, [x0, 13]
    cmp w8, 254
    b.ne .La64w27_co_mapped_zero
.La64w27_co_mapped_link:
    mov x4, 2
.La64w27_co_mapped_zero:
    ldrb w8, [x0, 12]
    cbnz w8, .La64w27_co_done
    ldrb w8, [x0, 13]
    cbnz w8, .La64w27_co_done
    ldrb w8, [x0, 14]
    cbnz w8, .La64w27_co_done
    ldrb w8, [x0, 15]
    cbnz w8, .La64w27_co_done
    mov x5, 0
    mov x4, 1
    b .La64w27_co_done
.La64w27_co_compat2:
    mov x6, 0
    mov x7, 1
.La64w27_co_compat_scan:
    cmp x6, 12
    b.hs .La64w27_co_compat_done
    ldrb w8, [x0, x6]
    cbz w8, .La64w27_co_compat_next
    mov x7, 0
.La64w27_co_compat_next:
    add x6, x6, 1
    b .La64w27_co_compat_scan
.La64w27_co_compat_done:
    cbz x7, .La64w27_co_prefixes
    mov x3, 1
    b .La64w27_co_done
.La64w27_co_prefixes:
    ldrb w8, [x0]
    ldrb w9, [x0, 1]
    cmp w8, 255
    b.eq .La64w27_co_mcast
    cmp w8, 32
    b.ne .La64w27_co_ula
    cmp w9, 2
    b.eq .La64w27_co_6to4
    cmp w9, 1
    b.ne .La64w27_co_done
    ldrb w8, [x0, 2]
    cbnz w8, .La64w27_co_done
    ldrb w8, [x0, 3]
    cbnz w8, .La64w27_co_done
    mov x3, 5
    b .La64w27_co_done
.La64w27_co_6to4:
    mov x3, 30
    b .La64w27_co_done
.La64w27_co_ula:
    cmp w8, 252
    b.eq .La64w27_co_ula_yes
    cmp w8, 253
    b.ne .La64w27_co_link
.La64w27_co_ula_yes:
    mov x3, 3
    b .La64w27_co_done
.La64w27_co_link:
    cmp w8, 254
    b.ne .La64w27_co_done
    cmp w9, 128
    b.lo .La64w27_co_done
    cmp w9, 191
    b.hi .La64w27_co_site
    mov x4, 2
    b .La64w27_co_done
.La64w27_co_site:
    mov x3, 1
    mov x4, 5
    b .La64w27_co_done
.La64w27_co_mcast:
    and x4, x9, 15
.La64w27_co_done:
    mov x0, x3
    mov x1, x4
    mov x2, x5
    ret

# net_sort_addresses: space-separated literals in
# RFC 6724 default-policy order, "" on a bad token.
# Entry array (64 max, stride 48): +0 family, +8 bytes
# (16), +24 precedence, +32 scope, +40 usable/orig
# packed as usable<<32 | orig.
# Frame: token buf sp+16 (80), out sp+96 (4096),
# slots sp+4192...
    .globl yev_rt_net_sort_addresses
yev_rt_net_sort_addresses:
    sub sp, sp, 4096
    sub sp, sp, 224
    stp x29, x30, [sp]
    mov x29, sp
    str x19, [sp, 4192]
    str x20, [sp, 4200]
    str x21, [sp, 4208]
    str x22, [sp, 4216]
    str x23, [sp, 4224]
    str x24, [sp, 4232]
    ldr x19, [x0]
    ldr x20, [x0, 8]
    mov x0, 3072
    bl yev_rt_alloc_zero
    cbz x0, .La64w27_sa_bad
    mov x21, x0
    mov x22, 0
    mov x23, 0
.La64w27_sa_tok:
    cmp x23, x20
    b.hs .La64w27_sa_sort_init
    ldrb w0, [x19, x23]
    cmp w0, 32
    b.eq .La64w27_sa_ws
    cmp w0, 9
    b.ne .La64w27_sa_start
.La64w27_sa_ws:
    add x23, x23, 1
    b .La64w27_sa_tok
.La64w27_sa_start:
    cmp x22, 64
    b.hs .La64w27_sa_bad_free
    mov x24, x23
.La64w27_sa_scan:
    cmp x23, x20
    b.hs .La64w27_sa_have
    ldrb w0, [x19, x23]
    cmp w0, 32
    b.eq .La64w27_sa_have
    cmp w0, 9
    b.eq .La64w27_sa_have
    add x23, x23, 1
    b .La64w27_sa_scan
.La64w27_sa_have:
    sub x0, x23, x24
    cmp x0, 63
    b.hi .La64w27_sa_bad_free
    str x0, [sp, 4240]
    add x0, sp, 16
    add x1, x19, x24
    ldr x2, [sp, 4240]
    bl memcpy
    add x0, sp, 16
    ldr x1, [sp, 4240]
    strb wzr, [x0, x1]
    mov x0, 48
    mul x0, x22, x0
    add x24, x21, x0
    mov x0, 2
    add x1, sp, 16
    add x2, x24, 20
    bl inet_pton
    cmp w0, 1
    b.eq .La64w27_sa_v4
    mov x0, 10
    add x1, sp, 16
    add x2, x24, 8
    bl inet_pton
    cmp w0, 1
    b.ne .La64w27_sa_bad_free
    mov x0, 10
    str x0, [x24]
    b .La64w27_sa_class
.La64w27_sa_v4:
    mov x0, 2
    str x0, [x24]
    mov w0, 255
    strb w0, [x24, 18]
    strb w0, [x24, 19]
.La64w27_sa_class:
    add x0, x24, 8
    ldr x1, [x24]
    bl yev_a64_w27_class_of
    str x0, [x24, 24]
    str x1, [x24, 32]
    lsl x2, x2, 32
    orr x2, x2, x22
    str x2, [x24, 40]
    add x22, x22, 1
    b .La64w27_sa_tok
.La64w27_sa_sort_init:
    mov x23, 1
.La64w27_sa_outer:
    cmp x23, x22
    b.hs .La64w27_sa_format
    mov x0, 48
    mul x0, x23, x0
    add x0, x21, x0
    mov x1, 4248
    add x1, sp, x1
    mov x2, 48
    // copy entry to tmp at sp+4248 via memcpy(dst,src)
    mov x3, x0
    mov x0, x1
    mov x1, x3
    bl memcpy
    mov x24, x23
.La64w27_sa_inner:
    cbz x24, .La64w27_sa_place
    sub x0, x24, 1
    mov x1, 48
    mul x0, x0, x1
    add x0, x21, x0
    // compare tmp (sp+4248) vs prev (x0): before?
    ldr x1, [sp, 4248 + 40]
    lsr x1, x1, 32
    ldr x2, [x0, 40]
    lsr x2, x2, 32
    cmp x1, x2
    b.hi .La64w27_sa_shift
    b.lo .La64w27_sa_place
    ldr x1, [sp, 4248 + 24]
    ldr x2, [x0, 24]
    cmp x1, x2
    b.gt .La64w27_sa_shift
    b.lt .La64w27_sa_place
    ldr x1, [sp, 4248 + 32]
    ldr x2, [x0, 32]
    cmp x1, x2
    b.lt .La64w27_sa_shift
    b .La64w27_sa_place
.La64w27_sa_shift:
    mov x1, 48
    mul x1, x24, x1
    add x1, x21, x1
    mov x2, 48
    // memcpy(dst=x1, src=x0) -- args already x0=src
    mov x3, x0
    mov x0, x1
    mov x1, x3
    bl memcpy
    sub x24, x24, 1
    b .La64w27_sa_inner
.La64w27_sa_place:
    mov x0, 48
    mul x0, x24, x0
    add x0, x21, x0
    mov x1, 4248
    add x1, sp, x1
    mov x2, 48
    mov x3, x0
    mov x0, x3
    bl memcpy
    add x23, x23, 1
    b .La64w27_sa_outer
.La64w27_sa_format:
    add x23, sp, 96
    mov x24, 0
.La64w27_sa_fmt_loop:
    cmp x24, x22
    b.hs .La64w27_sa_make
    cbz x24, .La64w27_sa_fmt_one
    mov w0, 32
    strb w0, [x23], 1
.La64w27_sa_fmt_one:
    mov x0, 48
    mul x0, x24, x0
    add x0, x21, x0
    str x0, [sp, 4240]
    ldr x1, [x0]
    cmp x1, 2
    b.eq .La64w27_sa_fmt_v4
    mov x0, 10
    ldr x1, [sp, 4240]
    add x1, x1, 8
    b .La64w27_sa_fmt_call
.La64w27_sa_fmt_v4:
    mov x0, 2
    ldr x1, [sp, 4240]
    add x1, x1, 20
.La64w27_sa_fmt_call:
    mov x2, x23
    mov x3, 64
    bl inet_ntop
    cbz x0, .La64w27_sa_bad_free
    mov x0, x23
    bl strlen
    add x23, x23, x0
    add x24, x24, 1
    b .La64w27_sa_fmt_loop
.La64w27_sa_make:
    mov x0, x21
    bl yev_rt_free
    add x0, sp, 96
    sub x1, x23, x0
    bl yev_rt_string_from
    b .La64w27_sa_ret
.La64w27_sa_bad_free:
    mov x0, x21
    bl yev_rt_free
.La64w27_sa_bad:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 22
    str x1, [x0]
    bl yev_w11_empty_string
.La64w27_sa_ret:
    ldr x19, [sp, 4192]
    ldr x20, [sp, 4200]
    ldr x21, [sp, 4208]
    ldr x22, [sp, 4216]
    ldr x23, [sp, 4224]
    ldr x24, [sp, 4232]
    ldp x29, x30, [sp]
    add sp, sp, 4096
    add sp, sp, 224
    ret

# ---- unbound sockets (AArch64) ----
    .globl yev_rt_sock_open
yev_rt_sock_open:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    cmp x0, 4
    b.eq .La64w27_so_v4
    cmp x0, 6
    b.eq .La64w27_so_v6
    cmp x0, 2
    b.eq .La64w27_so_kind
    cmp x0, 10
    b.eq .La64w27_so_kind
    b .La64w27_so_bad
.La64w27_so_v4:
    mov x0, 2
    b .La64w27_so_kind
.La64w27_so_v6:
    mov x0, 10
.La64w27_so_kind:
    cmp x1, 1
    b.eq .La64w27_so_call
    cmp x1, 2
    b.ne .La64w27_so_bad
.La64w27_so_call:
    mov x2, 0
    bl socket
    cmp x0, 0
    b.ge .La64w27_so_ret
    bl yev_a64_record_errno
    mov x0, -1
    b .La64w27_so_ret
.La64w27_so_bad:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 22
    str x1, [x0]
    mov x0, -1
.La64w27_so_ret:
    ldp x29, x30, [sp], 16
    ret

# sock_type_of: x0 fd -> SO_TYPE or 0
yev_a64_w27_sock_type:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str xzr, [sp, 16]
    mov x1, 4
    str x1, [sp, 24]
    mov x1, 1
    mov x2, 3
    add x3, sp, 16
    add x4, sp, 24
    bl getsockopt
    cbnz w0, .La64w27_st_fail
    ldr w0, [sp, 16]
    b .La64w27_st_ret
.La64w27_st_fail:
    mov x0, 0
.La64w27_st_ret:
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_sock_bind
yev_rt_sock_bind:
    stp x29, x30, [sp, -96]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    cmp x19, 0
    b.lt .La64w27_sb_bad
    cmp x21, 0
    b.lt .La64w27_sb_bad
    mov x0, 65535
    cmp x21, x0
    b.gt .La64w27_sb_bad
    mov x0, x19
    bl yev_a64_sock_family
    cbz x0, .La64w27_sb_fail
    str x0, [sp, 40]
    ldr x0, [x20, 8]
    cbnz x0, .La64w27_sb_resolve
    // any address of the socket family
    add x0, sp, 48
    mov x1, 0
    mov x2, 28
    bl memset
    ldr x0, [sp, 40]
    strh w0, [sp, 48]
    rev16 w0, w21
    strh w0, [sp, 50]
    mov x0, x19
    add x1, sp, 48
    ldr x2, [sp, 40]
    cmp x2, 2
    b.eq .La64w27_sb_any_len
    mov x2, 28
    b .La64w27_sb_any_call
.La64w27_sb_any_len:
    mov x2, 16
.La64w27_sb_any_call:
    bl bind
    cbnz w0, .La64w27_sb_err
    mov x0, 1
    b .La64w27_sb_ret
.La64w27_sb_resolve:
    mov x0, x19
    bl yev_a64_w27_sock_type
    str x0, [sp, 80]
    mov x0, x20
    mov x1, x21
    ldr x2, [sp, 40]
    ldr x3, [sp, 80]
    mov x4, 1
    bl yev_a64_resolve
    cbz x0, .La64w27_sb_noaddr
    str x0, [sp, 72]
    mov x0, x19
    ldr x1, [sp, 72]
    ldr x1, [x1, 24]
    ldr x2, [sp, 72]
    ldr w2, [x2, 16]
    bl bind
    str x0, [sp, 80]
    cbnz w0, .La64w27_sb_bind_err
    ldr x0, [sp, 72]
    bl freeaddrinfo
    mov x0, 1
    b .La64w27_sb_ret
.La64w27_sb_bind_err:
    bl yev_a64_record_errno
    ldr x0, [sp, 72]
    bl freeaddrinfo
    mov x0, 0
    b .La64w27_sb_ret
.La64w27_sb_err:
    bl yev_a64_record_errno
    mov x0, 0
    b .La64w27_sb_ret
.La64w27_sb_noaddr:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 2
    str x1, [x0]
.La64w27_sb_fail:
    mov x0, 0
    b .La64w27_sb_ret
.La64w27_sb_bad:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 22
    str x1, [x0]
    mov x0, 0
.La64w27_sb_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 96
    ret

    .globl yev_rt_sock_listen
yev_rt_sock_listen:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64w27_sl_bad
    cmp x1, 0
    b.lt .La64w27_sl_bad
    mov x2, 4096
    cmp x1, x2
    b.le .La64w27_sl_call
    mov x1, 4096
.La64w27_sl_call:
    cbnz x1, .La64w27_sl_sys
    mov x1, 1
.La64w27_sl_sys:
    bl listen
    cbnz w0, .La64w27_sl_err
    mov x0, 1
    b .La64w27_sl_ret
.La64w27_sl_err:
    bl yev_a64_record_errno
    mov x0, 0
    b .La64w27_sl_ret
.La64w27_sl_bad:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 22
    str x1, [x0]
    mov x0, 0
.La64w27_sl_ret:
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_sock_connect
yev_rt_sock_connect:
    stp x29, x30, [sp, -96]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    cmp x19, 0
    b.lt .La64w27_sc_bad
    cmp x21, 0
    b.lt .La64w27_sc_bad
    mov x0, 65535
    cmp x21, x0
    b.gt .La64w27_sc_bad
    bl yev_a64_w27_conn_err_reset
    mov x0, x19
    bl yev_a64_sock_family
    cbz x0, .La64w27_sc_fail
    str x0, [sp, 56]
    mov x0, x19
    bl yev_a64_w27_sock_type
    mov x3, x0
    mov x0, x20
    mov x1, x21
    ldr x2, [sp, 56]
    mov x4, 0
    bl yev_a64_resolve
    cbz x0, .La64w27_sc_noaddr
    mov x22, x0
    mov x23, x0
.La64w27_sc_try:
    cbz x23, .La64w27_sc_exhausted
    mov x0, x19
    ldr x1, [x23, 24]
    ldr w2, [x23, 16]
    bl connect
    cbz w0, .La64w27_sc_ok
    bl yev_a64_record_errno
    ldr x0, [x23, 24]
    mov x1, x21
    adrp x2, yev_w12_last_error
    add x2, x2, :lo12:yev_w12_last_error
    ldr x2, [x2]
    bl yev_a64_w27_conn_err_record
    ldr x23, [x23, 40]
    b .La64w27_sc_try
.La64w27_sc_ok:
    mov x0, x22
    bl freeaddrinfo
    mov x0, 1
    b .La64w27_sc_ret
.La64w27_sc_exhausted:
    mov x0, x22
    bl freeaddrinfo
    mov x0, 0
    b .La64w27_sc_ret
.La64w27_sc_noaddr:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 2
    str x1, [x0]
.La64w27_sc_fail:
    mov x0, 0
    b .La64w27_sc_ret
.La64w27_sc_bad:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 22
    str x1, [x0]
    mov x0, 0
.La64w27_sc_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldp x29, x30, [sp], 96
    ret

# udp_recv_batch_from: "hostlen:host port len:data;..."
    .globl yev_rt_udp_recv_batch_from
yev_rt_udp_recv_batch_from:
    stp x29, x30, [sp, -160]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    str x24, [sp, 56]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    cmp x19, 0
    b.lt .La64w27_ubf_empty
    cmp x20, 1
    b.lt .La64w27_ubf_bad
    cmp x20, 16
    b.gt .La64w27_ubf_bad
    cmp x21, 1
    b.lt .La64w27_ubf_bad
    mov x0, 65536
    cmp x21, x0
    b.gt .La64w27_ubf_bad
    mul x0, x20, x21
    add x0, x0, 2048
    bl yev_rt_alloc_zero
    cbz x0, .La64w27_ubf_empty
    mov x22, x0
    mov x23, 0
.La64w27_ubf_build:
    cmp x23, x20
    b.hs .La64w27_ubf_call
    add x3, x22, 1024
    add x3, x3, x23, lsl 4
    mul x4, x23, x21
    add x4, x4, 2048
    add x4, x22, x4
    str x4, [x3]
    str x21, [x3, 8]
    add x4, x22, 1280
    add x4, x4, x23, lsl 5
    add x5, x22, x23, lsl 6
    str x4, [x5]
    mov w4, 28
    str w4, [x5, 8]
    str x3, [x5, 16]
    mov x4, 1
    str x4, [x5, 24]
    add x23, x23, 1
    b .La64w27_ubf_build
.La64w27_ubf_call:
    mov x0, x19
    mov x1, x22
    mov x2, x20
    mov x3, 65536
    mov x4, 0
    bl recvmmsg
    cmp x0, 0
    b.ge .La64w27_ubf_got
    bl yev_a64_record_errno
    cmp x0, 4
    b.eq .La64w27_ubf_call
    mov x0, x22
    bl yev_rt_free
    bl yev_w11_empty_string
    b .La64w27_ubf_ret
.La64w27_ubf_got:
    str x0, [sp, 64]
    sub x0, x0, 1
    add x1, x22, 1280
    add x1, x1, x0, lsl 5
    mov x0, x19
    bl yev_a64_peer_record
    add x0, x21, 80
    mul x0, x0, x20
    bl yev_rt_alloc_zero
    cbz x0, .La64w27_ubf_free_empty
    mov x23, x0
    mov x24, x0
    str x0, [sp, 72]
    mov x20, 0
.La64w27_ubf_encode:
    ldr x0, [sp, 64]
    cmp x20, x0
    b.hs .La64w27_ubf_make
    add x0, x22, 1280
    add x0, x0, x20, lsl 5
    str x0, [sp, 80]
    ldrh w0, [x0]
    cmp w0, 2
    b.eq .La64w27_ubf_host4
    mov x0, 10
    ldr x1, [sp, 80]
    add x1, x1, 8
    b .La64w27_ubf_host_call
.La64w27_ubf_host4:
    mov x0, 2
    ldr x1, [sp, 80]
    add x1, x1, 4
.La64w27_ubf_host_call:
    add x2, sp, 88
    mov x3, 64
    bl inet_ntop
    cbz x0, .La64w27_ubf_host_empty
    add x0, sp, 88
    bl strlen
    str x0, [sp, 152]
    b .La64w27_ubf_header
.La64w27_ubf_host_empty:
    str xzr, [sp, 152]
    strb wzr, [sp, 88]
.La64w27_ubf_header:
    ldr x0, [sp, 80]
    ldrh w0, [x0, 2]
    rev16 w0, w0
    str x0, [sp, 80]
    add x0, x22, x20, lsl 6
    ldr w0, [x0, 56]
    str x0, [sp, 152 - 8]
    mov x0, x24
    mov x1, 160
    adrp x2, .La64w27_ubf_fmt
    add x2, x2, :lo12:.La64w27_ubf_fmt
    ldr x3, [sp, 152]
    add x4, sp, 88
    ldr x5, [sp, 80]
    ldr x6, [sp, 144]
    bl snprintf
    add x24, x24, x0
    ldr x2, [sp, 144]
    cmp x2, x21
    b.ls .La64w27_ubf_copy_len
    mov x2, x21
.La64w27_ubf_copy_len:
    mul x1, x20, x21
    add x1, x1, 2048
    add x1, x22, x1
    mov x0, x24
    str x2, [sp, 144]
    bl memcpy
    ldr x2, [sp, 144]
    add x24, x24, x2
    mov w0, 59
    strb w0, [x24], 1
    add x20, x20, 1
    b .La64w27_ubf_encode
.La64w27_ubf_make:
    ldr x0, [sp, 72]
    sub x1, x24, x0
    bl yev_rt_string_from
    mov x23, x0
    ldr x0, [sp, 72]
    bl yev_rt_free
    mov x0, x22
    bl yev_rt_free
    mov x0, x23
    b .La64w27_ubf_ret
.La64w27_ubf_free_empty:
    mov x0, x22
    bl yev_rt_free
    bl yev_w11_empty_string
    b .La64w27_ubf_ret
.La64w27_ubf_bad:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 22
    str x1, [x0]
.La64w27_ubf_empty:
    bl yev_w11_empty_string
.La64w27_ubf_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldr x24, [sp, 56]
    ldp x29, x30, [sp], 160
    ret

    .section .rodata
.La64w27_path_nsswitch: .asciz "/etc/nsswitch.conf"
.La64w27_nss_default: .asciz "dns [!UNAVAIL=return] files"
.La64w27_kw_hosts: .asciz "hosts"
.La64w27_fmt_dec: .asciz "%lld"
.La64w27_ubf_fmt: .asciz "%lld:%s %lld %lld:"
    .section .bss
    .balign 8
yev_a64_w27_conn_err_len: .zero 8
yev_a64_w27_conn_err_buf: .zero 2048
    .text

# tcp_info via snprintf fields (same keys as x86-64)
    .globl yev_rt_tcp_info
yev_rt_tcp_info:
    sub sp, sp, 832
    stp x29, x30, [sp]
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    cmp x19, 0
    b.lt .La64_ti_empty
    mov x0, 232
    str x0, [sp, 288]
    mov x0, x19
    mov x1, 6
    mov x2, 11
    add x3, sp, 48
    add x4, sp, 288
    bl getsockopt
    cbnz w0, .La64_ti_err
    add x20, sp, 304
    mov x0, x20
    mov x1, 512
    adrp x2, .La64_ti_fmt0
    add x2, x2, :lo12:.La64_ti_fmt0
    ldrb w3, [sp, 48]
    bl snprintf
    add x20, x20, x0
    // field macro pattern: label offset in .rodata table
    // is unrolled through a small loop over (off,label)
    // pairs stored as immediates via adr table below.
    adrp x19, .La64_ti_fields
    add x19, x19, :lo12:.La64_ti_fields
.La64_ti_loop:
    ldr w0, [x19]
    cmp w0, -1
    b.eq .La64_ti_make
    ldr x2, [x19, 8]
    adrp x9, .La64_ti_fields
    add x9, x9, :lo12:.La64_ti_fields
    add x2, x2, x9
    add x3, sp, 48
    add x3, x3, x0
    ldr w3, [x3]
    mov x0, x20
    mov x1, 512
    bl snprintf
    add x20, x20, x0
    add x19, x19, 16
    b .La64_ti_loop
.La64_ti_make:
    // bytes_acked / bytes_received are u64 at 120/128
    mov x0, x20
    mov x1, 512
    adrp x2, .La64_ti_fmt_ba
    add x2, x2, :lo12:.La64_ti_fmt_ba
    ldr x3, [sp, 168]
    bl snprintf
    add x20, x20, x0
    mov x0, x20
    mov x1, 512
    adrp x2, .La64_ti_fmt_br
    add x2, x2, :lo12:.La64_ti_fmt_br
    ldr x3, [sp, 176]
    bl snprintf
    add x20, x20, x0
    add x0, sp, 304
    sub x1, x20, x0
    bl yev_rt_string_from
    b .La64_ti_ret
.La64_ti_err:
    bl yev_a64_record_errno
.La64_ti_empty:
    bl yev_w11_empty_string
.La64_ti_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp]
    add sp, sp, 832
    ret

    .section .rodata
.La64_ti_fmt0: .asciz "state=%lld"
.La64_ti_fmt_ba: .asciz " bytes_acked=%lld"
.La64_ti_fmt_br: .asciz " bytes_received=%lld"
.La64_ti_f_rtt: .asciz " rtt_us=%lld"
.La64_ti_f_rttvar: .asciz " rttvar_us=%lld"
.La64_ti_f_snd_mss: .asciz " snd_mss=%lld"
.La64_ti_f_rcv_mss: .asciz " rcv_mss=%lld"
.La64_ti_f_cwnd: .asciz " snd_cwnd=%lld"
.La64_ti_f_unacked: .asciz " unacked=%lld"
.La64_ti_f_retrans: .asciz " retrans=%lld"
.La64_ti_f_total: .asciz " total_retrans=%lld"
    .balign 8
.La64_ti_fields:
    .word 68, 0
    .quad .La64_ti_f_rtt - .La64_ti_fields
    .word 72, 0
    .quad .La64_ti_f_rttvar - .La64_ti_fields
    .word 16, 0
    .quad .La64_ti_f_snd_mss - .La64_ti_fields
    .word 20, 0
    .quad .La64_ti_f_rcv_mss - .La64_ti_fields
    .word 80, 0
    .quad .La64_ti_f_cwnd - .La64_ti_fields
    .word 24, 0
    .quad .La64_ti_f_unacked - .La64_ti_fields
    .word 36, 0
    .quad .La64_ti_f_retrans - .La64_ti_fields
    .word 100, 0
    .quad .La64_ti_f_total - .La64_ti_fields
    .word -1, 0
    .quad 0
    .text

# iface_addr4: x0 &String iface, x1 out 4 bytes -> 1/0
yev_a64_iface_addr4:
    sub sp, sp, 640
    stp x29, x30, [sp]
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    str wzr, [x20]
    ldr x0, [x19, 8]
    cbz x0, .La64_ia4_ok
    mov x0, x19
    add x1, sp, 48
    mov x2, 0
    bl yev_a64_host_cstr
    cbz x0, .La64_ia4_fail
    str x0, [sp, 32]
    mov x0, 2
    ldr x1, [sp, 32]
    mov x2, x20
    bl inet_pton
    cmp w0, 1
    b.eq .La64_ia4_ok
    mov x0, x19
    mov x1, 0
    mov x2, 2
    mov x3, 2
    mov x4, 0
    bl yev_a64_resolve
    cbz x0, .La64_ia4_name
    str x0, [sp, 40]
    ldr x1, [x0, 24]
    ldr w1, [x1, 4]
    str w1, [x20]
    ldr x0, [sp, 40]
    bl freeaddrinfo
    b .La64_ia4_ok
.La64_ia4_name:
    ldr x0, [x19, 8]
    cmp x0, 15
    b.hi .La64_ia4_fail
    mov x0, 2
    mov x1, 2
    mov x2, 0
    bl socket
    cmp x0, 0
    b.lt .La64_ia4_fail
    str x0, [sp, 40]
    add x0, sp, 320
    mov x1, 0
    mov x2, 40
    bl memset
    add x0, sp, 320
    ldr x1, [sp, 32]
    bl strcpy
    ldr x0, [sp, 40]
    mov x1, 35093
    add x2, sp, 320
    bl ioctl
    str x0, [sp, 32]
    ldr x0, [sp, 40]
    bl close
    ldr x0, [sp, 32]
    cbnz w0, .La64_ia4_fail
    ldr w0, [sp, 340]
    str w0, [x20]
.La64_ia4_ok:
    mov x0, 1
    b .La64_ia4_ret
.La64_ia4_fail:
    mov x0, 0
.La64_ia4_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp]
    add sp, sp, 640
    ret

# mcast4: x0 fd, x1 &String group, x2 &String iface,
# x3 &String source or 0, x4 join -> Bool
yev_a64_mcast4:
    stp x29, x30, [sp, -384]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x19, x0
    mov x20, x2
    mov x21, x3
    mov x22, x4
    cmp x19, 0
    b.lt .La64_m4_fail
    add x1, sp, 64
    mov x2, 0
    bl yev_a64_host_cstr
    cbz x0, .La64_m4_fail
    str x0, [sp, 48]
    mov x0, 2
    ldr x1, [sp, 48]
    add x2, sp, 320
    bl inet_pton
    cmp w0, 1
    b.ne .La64_m4_fail
    ldrb w0, [sp, 320]
    cmp w0, 224
    b.lo .La64_m4_fail
    cmp w0, 239
    b.hi .La64_m4_fail
    mov x0, x20
    add x1, sp, 324
    bl yev_a64_iface_addr4
    cbz x0, .La64_m4_fail
    cbz x21, .La64_m4_plain
    mov x0, x21
    add x1, sp, 328
    bl yev_a64_iface_addr4
    cbz x0, .La64_m4_fail
    ldr w0, [sp, 328]
    cbz w0, .La64_m4_fail
    mov x0, x19
    mov x1, 0
    mov x2, 39
    cbnz x22, .La64_m4_call12
    mov x2, 40
.La64_m4_call12:
    add x3, sp, 320
    mov x4, 12
    bl setsockopt
    b .La64_m4_result
.La64_m4_plain:
    mov x0, x19
    mov x1, 0
    mov x2, 35
    cbnz x22, .La64_m4_call8
    mov x2, 36
.La64_m4_call8:
    add x3, sp, 320
    mov x4, 8
    bl setsockopt
.La64_m4_result:
    cbnz w0, .La64_m4_err
    mov x0, 1
    b .La64_m4_ret
.La64_m4_err:
    bl yev_a64_record_errno
.La64_m4_fail:
    mov x0, 0
.La64_m4_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 384
    ret

    .globl yev_rt_udp_join_multicast_if
yev_rt_udp_join_multicast_if:
    mov x3, 0
    mov x4, 1
    b yev_a64_mcast4
    .globl yev_rt_udp_leave_multicast_if
yev_rt_udp_leave_multicast_if:
    mov x3, 0
    mov x4, 0
    b yev_a64_mcast4
    .globl yev_rt_udp_join_source_multicast
yev_rt_udp_join_source_multicast:
    mov x4, 1
    b yev_a64_mcast4
    .globl yev_rt_udp_leave_source_multicast
yev_rt_udp_leave_source_multicast:
    mov x4, 0
    b yev_a64_mcast4

    .globl yev_rt_udp_set_multicast_if
yev_rt_udp_set_multicast_if:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    cmp x19, 0
    b.lt .La64_smi_fail
    bl yev_a64_sock_family
    cmp x0, 10
    b.eq .La64_smi_v6
    cmp x0, 2
    b.ne .La64_smi_fail
    mov x0, x20
    add x1, sp, 32
    bl yev_a64_iface_addr4
    cbz x0, .La64_smi_fail
    mov x0, x19
    mov x1, 0
    mov x2, 32
    add x3, sp, 32
    mov x4, 4
    bl setsockopt
    b .La64_smi_result
.La64_smi_v6:
    ldr x0, [x20]
    ldr x1, [x20, 8]
    mov x2, 0
    mov x3, 0
.La64_smi_digits:
    cmp x3, x1
    b.hs .La64_smi_v6_set
    ldrb w4, [x0, x3]
    cmp w4, 48
    b.lo .La64_smi_fail
    cmp w4, 57
    b.hi .La64_smi_fail
    sub w4, w4, 48
    mov x5, 10
    mul x2, x2, x5
    add x2, x2, x4
    add x3, x3, 1
    b .La64_smi_digits
.La64_smi_v6_set:
    str w2, [sp, 32]
    mov x0, x19
    mov x1, 41
    mov x2, 17
    add x3, sp, 32
    mov x4, 4
    bl setsockopt
.La64_smi_result:
    cbnz w0, .La64_smi_err
    mov x0, 1
    b .La64_smi_ret
.La64_smi_err:
    bl yev_a64_record_errno
.La64_smi_fail:
    mov x0, 0
.La64_smi_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 64
    ret

yev_a64_mcast6:
    stp x29, x30, [sp, -384]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x2
    mov x21, x3
    cmp x19, 0
    b.lt .La64_m6_fail
    cmp x20, 0
    b.lt .La64_m6_fail
    add x1, sp, 64
    mov x2, 0
    bl yev_a64_host_cstr
    cbz x0, .La64_m6_fail
    str x0, [sp, 48]
    mov x0, 10
    ldr x1, [sp, 48]
    add x2, sp, 320
    bl inet_pton
    cmp w0, 1
    b.ne .La64_m6_fail
    ldrb w0, [sp, 320]
    cmp w0, 255
    b.ne .La64_m6_fail
    str w20, [sp, 336]
    mov x0, x19
    mov x1, 41
    mov x2, 20
    cbnz x21, .La64_m6_call
    mov x2, 21
.La64_m6_call:
    add x3, sp, 320
    mov x4, 20
    bl setsockopt
    cbnz w0, .La64_m6_err
    mov x0, 1
    b .La64_m6_ret
.La64_m6_err:
    bl yev_a64_record_errno
.La64_m6_fail:
    mov x0, 0
.La64_m6_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 384
    ret

    .globl yev_rt_udp_join_multicast6
yev_rt_udp_join_multicast6:
    mov x3, 1
    b yev_a64_mcast6
    .globl yev_rt_udp_leave_multicast6
yev_rt_udp_leave_multicast6:
    mov x3, 0
    b yev_a64_mcast6

# net_idna_to_ascii (AArch64): ASCII labels validated and
# lowercased exactly as x86-64. Non-ASCII labels are a
# declared remaining gap on this runtime (the platform
# resolver still receives the UTF-8 name; getaddrinfo on
# glibc/bionic does not IDNA-encode without AI_IDN, so
# international names need std/net.yev's encoder or the
# x86-64/self-host runtimes today).
    .globl yev_rt_net_idna_to_ascii
yev_rt_net_idna_to_ascii:
    sub sp, sp, 640
    stp x29, x30, [sp]
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    ldr x19, [x0]
    ldr x20, [x0, 8]
    cbz x20, .La64_ia_fail
    // closure65-d: the cap was 1024 but the output
    // buffer below is sp+48 in a 640-byte frame
    // (592 bytes): a name of 593..1024 bytes (ten
    // 63-byte labels is 639) wrote past the frame
    // over the caller's stack. x86-64 rejects a
    // result over 254 bytes (253 + trailing dot);
    // ASCII input maps 1:1, so cap the input there.
    mov x0, 254
    cmp x20, x0
    b.hi .La64_ia_fail
    mov x1, 0
    mov x2, 0
.La64_ia_loop:
    cmp x1, x20
    b.hs .La64_ia_done
    ldrb w3, [x19, x1]
    cmp w3, 128
    b.hs .La64_ia_fail
    cmp w3, 46
    b.eq .La64_ia_dot
    cmp w3, 65
    b.lo .La64_ia_check
    cmp w3, 90
    b.hi .La64_ia_check
    add w3, w3, 32
.La64_ia_check:
    cmp w3, 97
    b.lo .La64_ia_num
    cmp w3, 122
    b.ls .La64_ia_store
    b .La64_ia_fail
.La64_ia_num:
    cmp w3, 48
    b.lo .La64_ia_punct
    cmp w3, 57
    b.ls .La64_ia_store
    b .La64_ia_fail
.La64_ia_punct:
    cmp w3, 45
    b.ne .La64_ia_under
    // closure65-d: a label may not start with a
    // hyphen (x86-64 UTS #46 rejects "-bad.com";
    // this path accepted it). x2 is the label
    // length so far.
    cbz x2, .La64_ia_fail
    b .La64_ia_store
.La64_ia_under:
    cmp w3, 95
    b.eq .La64_ia_store
    b .La64_ia_fail
.La64_ia_dot:
    cbz x2, .La64_ia_fail
    // closure65-d: nor end with one ("bad-.com").
    sub x4, x1, 1
    ldrb w4, [x19, x4]
    cmp w4, 45
    b.eq .La64_ia_fail
    // closure66-d: reserved "--" / malformed "xn--"
    // label check (see .La64_ia_label_check).
    sub x5, x1, x2
    mov x6, x2
    bl .La64_ia_label_check
    cbnz w0, .La64_ia_fail
    mov x2, 0
    b .La64_ia_store2
.La64_ia_store:
    add x2, x2, 1
    cmp x2, 63
    b.hi .La64_ia_fail
.La64_ia_store2:
    add x4, sp, 48
    strb w3, [x4, x1]
    add x1, x1, 1
    b .La64_ia_loop
.La64_ia_done:
    // closure65-d: final label ending in a hyphen
    // ("bad-"); a trailing dot was checked above.
    sub x4, x20, 1
    ldrb w4, [x19, x4]
    cmp w4, 45
    b.eq .La64_ia_fail
    // closure66-d: same label check for a final
    // label with no trailing dot (x2 == 0 after a
    // trailing dot, already checked at the dot).
    cbz x2, .La64_ia_build
    sub x5, x20, x2
    mov x6, x2
    bl .La64_ia_label_check
    cbnz w0, .La64_ia_fail
.La64_ia_build:
    add x0, sp, 48
    mov x1, x20
    bl yev_rt_string_from
    b .La64_ia_ret
.La64_ia_fail:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 22
    str x1, [x0]
    bl yev_w11_empty_string
.La64_ia_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp]
    add sp, sp, 640
    ret
// closure66-d: label-shape parity with x86-64 UTS
// #46 for the ASCII path. x86-64 rejects a label
// with "--" in the third/fourth position unless it
// is an "xn--" A-label ("ab--cd.com" -> []), and
// rejects malformed A-labels ("xn--", "xn--a",
// "xn--invalid_puny"); this path accepted all of
// them, so an already-encoded name was handed to
// the resolver unvalidated. Full punycode decode
// (and non-ASCII labels) remain the declared
// AArch64 gap; this checks the shape that needs no
// decode: reserved "--" refused, an "xn--" label
// needs at least 3 encoding chars (the shortest
// valid IDNA encoding, e.g. "xn--9ca"), an
// alphanumeric first encoding char, and no
// underscore (outside the punycode alphabet).
// closure67-d: shape alone still accepted A-labels
// x86-64 UTS #46 rejects -- incomplete punycode
// ("xn--zzzz", "xn--a-b"), encodings decoding to
// control codepoints ("xn--abc" -> U+0082 U+0081
// U+0080) or to a hyphen-edged label
// ("xn--bcher--kva" -> "bcher-" with an accent).
// The encoding is now punycode-decoded (RFC 3492)
// and the decoded label sanity-checked: at least
// one non-ASCII codepoint, no hyphen edge, ASCII
// part LDH, no controls/surrogates/noncharacters/
// private-use. Full IDNA2008 derived-property,
// bidi and joiner validation (e.g. "xn--n3h", a
// snowman) and non-ASCII label encoding remain
// the declared AArch64 gap; std/net.yev's UTS #46
// layer covers those in YEV itself.
// In: x5 = label offset, x6 = label length,
// x19 = input. Out: w0 = 0 ok, 1 bad. Preserves
// x1, x2, x3, x19, x20.
.La64_ia_label_check:
    cmp x6, 4
    b.lo .La64_ia_lc_ok
    add x7, x5, 2
    ldrb w8, [x19, x7]
    cmp w8, 45
    b.ne .La64_ia_lc_ok
    add x7, x5, 3
    ldrb w8, [x19, x7]
    cmp w8, 45
    b.ne .La64_ia_lc_ok
    // "--" at positions 3-4: only "xn--" may pass.
    ldrb w8, [x19, x5]
    cmp w8, 65
    b.lo .La64_ia_lc_c0
    cmp w8, 90
    b.hi .La64_ia_lc_c0
    add w8, w8, 32
.La64_ia_lc_c0:
    cmp w8, 120
    b.ne .La64_ia_lc_bad
    add x7, x5, 1
    ldrb w8, [x19, x7]
    cmp w8, 65
    b.lo .La64_ia_lc_c1
    cmp w8, 90
    b.hi .La64_ia_lc_c1
    add w8, w8, 32
.La64_ia_lc_c1:
    cmp w8, 110
    b.ne .La64_ia_lc_bad
    cmp x6, 7
    b.lo .La64_ia_lc_bad
    // First encoding char must be alphanumeric.
    add x7, x5, 4
    ldrb w8, [x19, x7]
    cmp w8, 45
    b.eq .La64_ia_lc_bad
    cmp w8, 95
    b.eq .La64_ia_lc_bad
    // No underscore anywhere in the encoding.
    mov x7, 4
.La64_ia_lc_scan:
    cmp x7, x6
    b.hs .La64_ia_pd_decode
    add x9, x5, x7
    ldrb w8, [x19, x9]
    cmp w8, 95
    b.eq .La64_ia_lc_bad
    add x7, x7, 1
    b .La64_ia_lc_scan
.La64_ia_lc_ok:
    mov w0, 0
    ret
.La64_ia_lc_bad:
    mov w0, 1
    ret


// closure67-d: RFC 3492 punycode decode of the
// "xn--" encoding at x19+x5+4, length x6-4, plus
// the decoded-label sanity check described above.
// Frame: saved x21-x28, codepoint buffer at
// sp+128 (64 words; a label is at most 63 bytes,
// so the decoded form fits). x21 = encoding ptr,
// x22 = encoding len, x23 = read index,
// x24 = decoded len, x25 = i, x26 = n (codepoint),
// x27 = bias, x28 = buffer. Algorithm verified
// against the x86-64 runtime oracle cases and
// valid A-labels before transcription; this path
// is assemble-verified here (no AArch64 executor
// on this host), the same proof level as the
// closure65/66-d AArch64 IDNA checks.
.La64_ia_pd_decode:
    sub sp, sp, 512
    stp x29, x30, [sp]
    mov x29, sp
    str x21, [sp, 16]
    str x22, [sp, 24]
    str x23, [sp, 32]
    str x24, [sp, 40]
    str x25, [sp, 48]
    str x26, [sp, 56]
    str x27, [sp, 64]
    str x28, [sp, 72]
    add x21, x19, x5
    add x21, x21, 4
    sub x22, x6, 4
    add x28, sp, 128
    // Find the last hyphen (the delimiter); the
    // basic part before it copies through folded.
    mov x9, -1
    mov x7, 0
.La64_ia_pd_find:
    cmp x7, x22
    b.hs .La64_ia_pd_found
    ldrb w8, [x21, x7]
    cmp w8, 45
    b.ne .La64_ia_pd_find_next
    mov x9, x7
.La64_ia_pd_find_next:
    add x7, x7, 1
    b .La64_ia_pd_find
.La64_ia_pd_found:
    cmp x9, 0
    b.lt .La64_ia_pd_no_basic
    mov x24, x9
    add x23, x9, 1
    b .La64_ia_pd_copy
.La64_ia_pd_no_basic:
    mov x24, 0
    mov x23, 0
.La64_ia_pd_copy:
    mov x7, 0
.La64_ia_pd_copy_loop:
    cmp x7, x24
    b.hs .La64_ia_pd_init
    ldrb w8, [x21, x7]
    cmp w8, 65
    b.lo .La64_ia_pd_copy_store
    cmp w8, 90
    b.hi .La64_ia_pd_copy_store
    add w8, w8, 32
.La64_ia_pd_copy_store:
    str w8, [x28, x7, lsl 2]
    add x7, x7, 1
    b .La64_ia_pd_copy_loop
.La64_ia_pd_init:
    mov x25, 0
    mov x26, 128
    mov x27, 72
.La64_ia_pd_outer:
    cmp x23, x22
    b.hs .La64_ia_pd_validate
    mov x11, x25
    mov x12, 1
    mov x13, 36
.La64_ia_pd_inner:
    cmp x23, x22
    b.hs .La64_ia_pd_bad
    ldrb w14, [x21, x23]
    add x23, x23, 1
    cmp w14, 97
    b.lo .La64_ia_pd_digit_upper
    cmp w14, 122
    b.hi .La64_ia_pd_bad
    sub w14, w14, 97
    b .La64_ia_pd_digit_done
.La64_ia_pd_digit_upper:
    cmp w14, 65
    b.lo .La64_ia_pd_digit_num
    cmp w14, 90
    b.hi .La64_ia_pd_bad
    sub w14, w14, 65
    b .La64_ia_pd_digit_done
.La64_ia_pd_digit_num:
    cmp w14, 48
    b.lo .La64_ia_pd_bad
    cmp w14, 57
    b.hi .La64_ia_pd_bad
    sub w14, w14, 48
    add w14, w14, 26
.La64_ia_pd_digit_done:
    cmp x13, x27
    b.ls .La64_ia_pd_t_one
    add x16, x27, 26
    cmp x13, x16
    b.hs .La64_ia_pd_t_max
    sub x15, x13, x27
    b .La64_ia_pd_have_t
.La64_ia_pd_t_one:
    mov x15, 1
    b .La64_ia_pd_have_t
.La64_ia_pd_t_max:
    mov x15, 26
.La64_ia_pd_have_t:
    movz x16, 0xe100
    movk x16, 0x5f5, lsl 16
    cmp x12, x16
    b.hi .La64_ia_pd_bad
    madd x25, x14, x12, x25
    movz x16, 0xc200
    movk x16, 0xbeb, lsl 16
    cmp x25, x16
    b.hi .La64_ia_pd_bad
    cmp x14, x15
    b.lo .La64_ia_pd_inner_done
    mov x16, 36
    sub x16, x16, x15
    mul x12, x12, x16
    add x13, x13, 36
    b .La64_ia_pd_inner
.La64_ia_pd_inner_done:
    add x16, x24, 1
    // bias = adapt(i - oldi, out_len + 1, oldi == 0)
    sub x17, x25, x11
    cbnz x11, .La64_ia_pd_adapt_half
    mov x9, 700
    udiv x17, x17, x9
    b .La64_ia_pd_adapt_add
.La64_ia_pd_adapt_half:
    lsr x17, x17, 1
.La64_ia_pd_adapt_add:
    udiv x9, x17, x16
    add x17, x17, x9
    mov x9, 0
.La64_ia_pd_adapt_loop:
    cmp x17, 455
    b.ls .La64_ia_pd_adapt_done
    mov x10, 35
    udiv x17, x17, x10
    add x9, x9, 36
    b .La64_ia_pd_adapt_loop
.La64_ia_pd_adapt_done:
    mov x10, 36
    mul x10, x10, x17
    add x14, x17, 38
    udiv x10, x10, x14
    add x27, x9, x10
    udiv x9, x25, x16
    movz x10, 0xffff
    movk x10, 0x10, lsl 16
    cmp x9, x10
    b.hi .La64_ia_pd_bad
    add x26, x26, x9
    msub x25, x9, x16, x25
    // Insert n at position i, shifting right.
    mov x9, x24
.La64_ia_pd_shift:
    cmp x9, x25
    b.ls .La64_ia_pd_insert
    sub x10, x9, 1
    ldr w14, [x28, x10, lsl 2]
    str w14, [x28, x9, lsl 2]
    sub x9, x9, 1
    b .La64_ia_pd_shift
.La64_ia_pd_insert:
    str w26, [x28, x25, lsl 2]
    add x24, x24, 1
    add x25, x25, 1
    b .La64_ia_pd_outer
.La64_ia_pd_validate:
    cbz x24, .La64_ia_pd_bad
    ldr w7, [x28]
    cmp w7, 45
    b.eq .La64_ia_pd_bad
    sub x7, x24, 1
    ldr w7, [x28, x7, lsl 2]
    cmp w7, 45
    b.eq .La64_ia_pd_bad
    mov x9, 0
    mov x7, 0
.La64_ia_pd_check_loop:
    cmp x7, x24
    b.hs .La64_ia_pd_check_done
    ldr w8, [x28, x7, lsl 2]
    cmp w8, 128
    b.hs .La64_ia_pd_check_nonascii
    cmp w8, 45
    b.eq .La64_ia_pd_check_next
    cmp w8, 48
    b.lo .La64_ia_pd_bad
    cmp w8, 57
    b.ls .La64_ia_pd_check_next
    cmp w8, 97
    b.lo .La64_ia_pd_bad
    cmp w8, 122
    b.hi .La64_ia_pd_bad
    b .La64_ia_pd_check_next
.La64_ia_pd_check_nonascii:
    mov x9, 1
    cmp w8, 160
    b.lo .La64_ia_pd_bad
    mov w10, 55296
    cmp w8, w10
    b.lo .La64_ia_pd_check_range
    mov w10, 57343
    cmp w8, w10
    b.ls .La64_ia_pd_bad
.La64_ia_pd_check_range:
    mov w10, 1114111
    cmp w8, w10
    b.hi .La64_ia_pd_bad
    mov w10, 65533
    cmp w8, w10
    b.eq .La64_ia_pd_bad
    mov w10, 64976
    cmp w8, w10
    b.lo .La64_ia_pd_check_plane
    mov w10, 65007
    cmp w8, w10
    b.ls .La64_ia_pd_bad
.La64_ia_pd_check_plane:
    and w10, w8, 65535
    mov w11, 65534
    cmp w10, w11
    b.hs .La64_ia_pd_bad
    mov w10, 57344
    cmp w8, w10
    b.lo .La64_ia_pd_check_next
    mov w10, 63743
    cmp w8, w10
    b.ls .La64_ia_pd_bad
    mov w10, 983040
    cmp w8, w10
    b.lo .La64_ia_pd_check_next
    movz w10, 0xfffd
    movk w10, 0xf, lsl 16
    cmp w8, w10
    b.ls .La64_ia_pd_bad
    mov w10, 1048576
    cmp w8, w10
    b.lo .La64_ia_pd_check_next
    movz w10, 0xfffd
    movk w10, 0x10, lsl 16
    cmp w8, w10
    b.ls .La64_ia_pd_bad
.La64_ia_pd_check_next:
    add x7, x7, 1
    b .La64_ia_pd_check_loop
.La64_ia_pd_check_done:
    cbz x9, .La64_ia_pd_bad
    mov w0, 0
    b .La64_ia_pd_ret
.La64_ia_pd_bad:
    mov w0, 1
.La64_ia_pd_ret:
    ldr x21, [sp, 16]
    ldr x22, [sp, 24]
    ldr x23, [sp, 32]
    ldr x24, [sp, 40]
    ldr x25, [sp, 48]
    ldr x26, [sp, 56]
    ldr x27, [sp, 64]
    ldr x28, [sp, 72]
    ldp x29, x30, [sp]
    add sp, sp, 512
    ret

# net_search_domains (AArch64): parse /etc/resolv.conf
# search/domain/options ndots, same output format as
# x86-64. (getaddrinfo applies them internally here.)
    .globl yev_rt_net_search_domains
yev_rt_net_search_domains:
    sub sp, sp, 4096
    sub sp, sp, 4096
    sub sp, sp, 752
    stp x29, x30, [sp]
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    str x24, [sp, 56]
    str x25, [sp, 64]
    str x26, [sp, 96]
    add x19, sp, 128
    add x22, sp, 4096
    add x22, x22, 4096
    add x22, x22, 128
    mov x23, 0
    mov x24, 0
    mov x25, 1
    adrp x0, .La64_sd_path
    add x0, x0, :lo12:.La64_sd_path
    mov x1, 0
    bl open
    cmp x0, 0
    b.lt .La64_sd_make
    str x0, [sp, 72]
    mov x1, x19
    mov x2, 8191
    bl read
    mov x20, x0
    ldr x0, [sp, 72]
    bl close
    cmp x20, 0
    b.le .La64_sd_make
    mov x21, 0
.La64_sd_line:
    cmp x21, x20
    b.hs .La64_sd_make
    ldrb w0, [x19, x21]
    cmp w0, 32
    b.eq .La64_sd_ws
    cmp w0, 9
    b.eq .La64_sd_ws
    cmp w0, 13
    b.eq .La64_sd_ws
    cmp w0, 10
    b.eq .La64_sd_ws
    cmp w0, 35
    b.eq .La64_sd_skip_line
    cmp w0, 59
    b.eq .La64_sd_skip_line
    str x21, [sp, 80]
.La64_sd_tok1:
    cmp x21, x20
    b.hs .La64_sd_tok1_done
    ldrb w0, [x19, x21]
    cmp w0, 32
    b.eq .La64_sd_tok1_done
    cmp w0, 9
    b.eq .La64_sd_tok1_done
    cmp w0, 10
    b.eq .La64_sd_tok1_done
    cmp w0, 13
    b.eq .La64_sd_tok1_done
    add x21, x21, 1
    b .La64_sd_tok1
.La64_sd_tok1_done:
    ldr x0, [sp, 80]
    sub x0, x21, x0
    str x0, [sp, 88]
    cmp x0, 6
    b.ne .La64_sd_try_options
    add x0, x19, x21
    ldr x1, [sp, 88]
    sub x0, x0, x1
    adrp x1, .La64_sd_search
    add x1, x1, :lo12:.La64_sd_search
    mov x2, 6
    bl strncasecmp
    cbz w0, .La64_sd_search_line
    add x0, x19, x21
    mov x1, 6
    sub x0, x0, x1
    adrp x1, .La64_sd_domain
    add x1, x1, :lo12:.La64_sd_domain
    mov x2, 6
    bl strncasecmp
    cbz w0, .La64_sd_domain_line
    b .La64_sd_skip_line
.La64_sd_try_options:
    cmp x0, 7
    b.ne .La64_sd_skip_line
    add x0, x19, x21
    sub x0, x0, 7
    adrp x1, .La64_sd_options
    add x1, x1, :lo12:.La64_sd_options
    mov x2, 7
    bl strncasecmp
    cbnz w0, .La64_sd_skip_line
    mov x26, 0
    b .La64_sd_tokens
.La64_sd_search_line:
    mov x23, 0
    mov x24, 0
    mov x26, -1
    b .La64_sd_tokens
.La64_sd_domain_line:
    mov x23, 0
    mov x24, 0
    mov x26, 1
.La64_sd_tokens:
    cmp x21, x20
    b.hs .La64_sd_make
    ldrb w0, [x19, x21]
    cmp w0, 10
    b.eq .La64_sd_line_next
    cmp w0, 35
    b.eq .La64_sd_skip_line
    cmp w0, 59
    b.eq .La64_sd_skip_line
    cmp w0, 32
    b.eq .La64_sd_tok_ws
    cmp w0, 9
    b.eq .La64_sd_tok_ws
    cmp w0, 13
    b.eq .La64_sd_tok_ws
    str x21, [sp, 80]
.La64_sd_tok:
    cmp x21, x20
    b.hs .La64_sd_tok_done
    ldrb w0, [x19, x21]
    cmp w0, 32
    b.eq .La64_sd_tok_done
    cmp w0, 9
    b.eq .La64_sd_tok_done
    cmp w0, 10
    b.eq .La64_sd_tok_done
    cmp w0, 13
    b.eq .La64_sd_tok_done
    cmp w0, 35
    b.eq .La64_sd_tok_done
    cmp w0, 59
    b.eq .La64_sd_tok_done
    add x21, x21, 1
    b .La64_sd_tok
.La64_sd_tok_done:
    ldr x0, [sp, 80]
    sub x0, x21, x0
    str x0, [sp, 88]
    cbz x26, .La64_sd_option_tok
    cmp x24, 6
    b.hs .La64_sd_after_tok
    cmp x0, 253
    b.hi .La64_sd_after_tok
    add x1, x23, x0
    add x1, x1, 1
    cmp x1, 512
    b.hi .La64_sd_after_tok
    cbz x23, .La64_sd_copy
    mov w1, 32
    strb w1, [x22, x23]
    add x23, x23, 1
.La64_sd_copy:
    add x0, x22, x23
    ldr x1, [sp, 80]
    add x1, x19, x1
    ldr x2, [sp, 88]
    bl memcpy
    ldr x0, [sp, 88]
    add x23, x23, x0
    add x24, x24, 1
.La64_sd_after_tok:
    cmp x26, 1
    b.eq .La64_sd_skip_line
    b .La64_sd_tokens
.La64_sd_option_tok:
    ldr x0, [sp, 88]
    cmp x0, 7
    b.lo .La64_sd_tokens
    ldr x0, [sp, 80]
    add x0, x19, x0
    adrp x1, .La64_sd_ndots
    add x1, x1, :lo12:.La64_sd_ndots
    mov x2, 6
    bl strncasecmp
    cbnz w0, .La64_sd_tokens
    ldr x0, [sp, 80]
    add x0, x0, 6
    mov x1, 0
    mov x2, 0
.La64_sd_ndots_digit:
    cmp x0, x21
    b.hs .La64_sd_ndots_done
    ldrb w3, [x19, x0]
    cmp w3, 48
    b.lo .La64_sd_ndots_done
    cmp w3, 57
    b.hi .La64_sd_ndots_done
    sub w3, w3, 48
    mov x4, 10
    mul x1, x1, x4
    add x1, x1, x3
    mov x2, 1
    add x0, x0, 1
    b .La64_sd_ndots_digit
.La64_sd_ndots_done:
    cbz x2, .La64_sd_tokens
    cmp x1, 15
    b.ls .La64_sd_ndots_store
    mov x1, 15
.La64_sd_ndots_store:
    mov x25, x1
    b .La64_sd_tokens
.La64_sd_tok_ws:
    add x21, x21, 1
    b .La64_sd_tokens
.La64_sd_ws:
    add x21, x21, 1
    b .La64_sd_line
.La64_sd_skip_line:
    cmp x21, x20
    b.hs .La64_sd_make
    ldrb w0, [x19, x21]
    cmp w0, 10
    b.eq .La64_sd_line_next
    add x21, x21, 1
    b .La64_sd_skip_line
.La64_sd_line_next:
    add x21, x21, 1
    b .La64_sd_line
.La64_sd_make:
    add x0, sp, 4096
    add x0, x0, 4096
    add x0, x0, 640
    mov x1, 64
    adrp x2, .La64_sd_fmt
    add x2, x2, :lo12:.La64_sd_fmt
    mov x3, x25
    bl snprintf
    str x0, [sp, 72]
    cbz x23, .La64_sd_string
    add x0, sp, 4096
    add x0, x0, 4096
    add x0, x0, 640
    ldr x1, [sp, 72]
    add x0, x0, x1
    mov w1, 32
    strb w1, [x0], 1
    mov x1, x22
    mov x2, x23
    bl memcpy
    ldr x0, [sp, 72]
    add x0, x0, x23
    add x0, x0, 1
    str x0, [sp, 72]
.La64_sd_string:
    add x0, sp, 4096
    add x0, x0, 4096
    add x0, x0, 640
    ldr x1, [sp, 72]
    bl yev_rt_string_from
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldr x24, [sp, 56]
    ldr x25, [sp, 64]
    ldr x26, [sp, 96]
    ldp x29, x30, [sp]
    add sp, sp, 4096
    add sp, sp, 4096
    add sp, sp, 752
    ret

    .section .rodata
.La64_sd_path: .asciz "/etc/resolv.conf"
.La64_sd_search: .asciz "search"
.La64_sd_domain: .asciz "domain"
.La64_sd_options: .asciz "options"
.La64_sd_ndots: .asciz "ndots:"
.La64_sd_fmt: .asciz "ndots=%lld"
    .section .bss
yev_a64_last_dgram: .zero 8
    .text

    .section .rodata
.La64_es_fmt: .asciz "errno %lld: %s"
    .section .bss
yev_w12_last_error: .zero 8
yev_w12_udp_peers: .zero 196608
    .text

    .text

# ---- directory listing / path kind (wave 12) ----
# list_dir: x0=&String path -> Result<List<String>, String>.
# Entry names only (no "." or ".."), in OS order.
    .globl yev_rt_list_dir
yev_rt_list_dir:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    ldr x0, [x0]
    bl opendir
    cbz x0, .La64_w12_ld_err
    mov x19, x0
    bl yev_rt_list_new
    mov x20, x0
.La64_w12_ld_loop:
    mov x0, x19
    bl readdir
    cbz x0, .La64_w12_ld_done
    add x21, x0, 19
    ldrb w9, [x21]
    cmp w9, 46
    b.ne .La64_w12_ld_name
    ldrb w9, [x21, 1]
    cbz w9, .La64_w12_ld_loop
    cmp w9, 46
    b.ne .La64_w12_ld_name
    ldrb w9, [x21, 2]
    cbz w9, .La64_w12_ld_loop
.La64_w12_ld_name:
    mov x0, x21
    bl strlen
    mov x1, x0
    mov x0, x21
    bl yev_rt_string_from
    mov x1, x0
    mov x0, x20
    bl yev_rt_list_push
    b .La64_w12_ld_loop
.La64_w12_ld_done:
    mov x0, x19
    bl closedir
    mov x0, 16
    bl yev_rt_alloc_zero
    str xzr, [x0]
    str x20, [x0, 8]
    b .La64_w12_ld_ret
.La64_w12_ld_err:
    adrp x0, .La64_w12_msg_cannot_read_dir
    add x0, x0, :lo12:.La64_w12_msg_cannot_read_dir
    mov x1, 21
    bl yev_rt_string_from
    mov x19, x0
    mov x0, 16
    bl yev_rt_alloc_zero
    mov x9, 1
    str x9, [x0]
    str x19, [x0, 8]
.La64_w12_ld_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

# is_dir: x0=&String path -> Bool (follows symlinks).
    .globl yev_rt_is_dir
yev_rt_is_dir:
    mov x1, 16384
    mov x2, 0
    b yev_w12_path_kind
# is_symlink: x0=&String path -> Bool (the link itself).
    .globl yev_rt_is_symlink
yev_rt_is_symlink:
    mov x1, 40960
    mov x2, 1
    b yev_w12_path_kind
# x0=&String, x1=S_IFMT value, x2=0 stat / 1 lstat.
# struct stat st_mode is at offset 16 on aarch64.
yev_w12_path_kind:
    stp x29, x30, [sp, -176]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x1
    ldr x0, [x0]
    add x1, sp, 32
    cbz x2, .La64_w12_pk_stat
    bl lstat
    b .La64_w12_pk_check
.La64_w12_pk_stat:
    bl stat
.La64_w12_pk_check:
    cbnz w0, .La64_w12_pk_no
    ldr w9, [sp, 48]
    and w9, w9, 61440
    cmp x9, x19
    b.ne .La64_w12_pk_no
    mov x0, 1
    b .La64_w12_pk_ret
.La64_w12_pk_no:
    mov x0, 0
.La64_w12_pk_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 176
    ret

    .section .rodata
.La64_w12_msg_cannot_read_dir: .ascii "cannot read directory"
    .text

# make_dir: x0=&String path -> Bool. Creates one directory
# level; true when the directory exists after the call.
    .globl yev_rt_make_dir
yev_rt_make_dir:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    ldr x0, [x0]
    mov x1, 511
    bl mkdir
    cbz w0, .La64_w12_md_yes
    mov x0, x19
    bl yev_rt_is_dir
    b .La64_w12_md_ret
.La64_w12_md_yes:
    mov x0, 1
.La64_w12_md_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

# remove_dir: x0=&String path -> Bool.
    .globl yev_rt_remove_dir
yev_rt_remove_dir:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x0, [x0]
    bl rmdir
    cmp w0, 0
    cset x0, eq
    ldp x29, x30, [sp], 16
    ret

# ---- yev.io (spec 20.6) errno-typed file operations ----
# Same surface and semantics as the x86-64 runtimes
# (docs/closure-io.md): fallible operations report the positive
# OS errno, 0 on success. Emission + clang assembly are
# verified on the build host; execution needs an AArch64
# device/emulator (externally blocked here).
    .text

# yev_io_errno: -> x0 = current errno (positive).
yev_io_errno:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    bl yev_rt_errno_location
    ldr w0, [x0]
    ldp x29, x30, [sp], 16
    ret

# io_read_file: x0=&String path -> Result<String, Int errno>.
    .globl yev_rt_io_read_file
yev_rt_io_read_file:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    ldr x0, [x0]
    mov x1, 524288
    bl open
    cmp x0, 0
    b.lt .La64_io_rf_err
    mov x22, x0
    mov x0, 4096
    bl yev_rt_alloc_zero
    cbz x0, .La64_io_oom
    mov x19, x0
    mov x20, 0
    mov x21, 4096
.La64_io_rf_loop:
    cmp x20, x21
    b.lo .La64_io_rf_read
    mov x0, x19
    lsl x1, x21, 1
    bl yev_rt_realloc
    cbz x0, .La64_io_oom
    mov x19, x0
    lsl x21, x21, 1
.La64_io_rf_read:
    mov x0, x22
    add x1, x19, x20
    sub x2, x21, x20
    bl read
    cmp x0, 0
    b.gt .La64_io_rf_got
    b.eq .La64_io_rf_eof
    bl yev_io_errno
    cmp x0, 4
    b.eq .La64_io_rf_read
    str x0, [sp, 48]
    mov x0, x22
    bl close
    ldr x19, [sp, 48]
    b .La64_io_rf_err_box
.La64_io_rf_got:
    add x20, x20, x0
    b .La64_io_rf_loop
.La64_io_rf_eof:
    mov x0, x22
    bl close
    mov x0, 24
    bl yev_rt_alloc_zero
    str x19, [x0]
    str x20, [x0, 8]
    str x21, [x0, 16]
    strb wzr, [x19, x20]
    mov x19, x0
    mov x0, 16
    bl yev_rt_alloc_zero
    str xzr, [x0]
    str x19, [x0, 8]
    b .La64_io_rf_ret
.La64_io_rf_err:
    bl yev_io_errno
    mov x19, x0
.La64_io_rf_err_box:
    mov x0, 16
    bl yev_rt_alloc_zero
    mov x9, 1
    str x9, [x0]
    str x19, [x0, 8]
.La64_io_rf_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 64
    ret
.La64_io_oom:
    adrp x0, .Lmsg_oom
    add x0, x0, :lo12:.Lmsg_oom
    bl yev_rt_die_fatal

# io_read_range: x0=&String path, x1=offset, x2=length
# -> Result<String, Int errno>. At most `length` bytes from
# `offset` (short at EOF); negative offset/length is EINVAL.
    .globl yev_rt_io_read_range
yev_rt_io_read_range:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    cmp x1, 0
    b.lt .La64_io_rr_einval
    cmp x2, 0
    b.lt .La64_io_rr_einval
    mov x20, x1
    mov x21, x2
    ldr x0, [x0]
    mov x1, 524288
    bl open
    cmp x0, 0
    b.lt .La64_io_rr_err
    mov x22, x0
    mov x1, x20
    mov x2, 0
    bl lseek
    cmp x0, 0
    b.lt .La64_io_rr_close_err
    add x0, x21, 16
    bl yev_rt_alloc_zero
    cbz x0, .La64_io_oom
    mov x19, x0
    mov x20, 0
.La64_io_rr_loop:
    cmp x20, x21
    b.hs .La64_io_rr_eof
    mov x0, x22
    add x1, x19, x20
    sub x2, x21, x20
    bl read
    cmp x0, 0
    b.gt .La64_io_rr_got
    b.eq .La64_io_rr_eof
    bl yev_io_errno
    cmp x0, 4
    b.eq .La64_io_rr_loop
    str x0, [sp, 48]
    mov x0, x22
    bl close
    ldr x19, [sp, 48]
    b .La64_io_rr_err_box
.La64_io_rr_got:
    add x20, x20, x0
    b .La64_io_rr_loop
.La64_io_rr_eof:
    mov x0, x22
    bl close
    mov x0, 24
    bl yev_rt_alloc_zero
    str x19, [x0]
    str x20, [x0, 8]
    add x9, x21, 16
    str x9, [x0, 16]
    strb wzr, [x19, x20]
    mov x19, x0
    mov x0, 16
    bl yev_rt_alloc_zero
    str xzr, [x0]
    str x19, [x0, 8]
    b .La64_io_rr_ret
.La64_io_rr_close_err:
    bl yev_io_errno
    str x0, [sp, 48]
    mov x0, x22
    bl close
    ldr x19, [sp, 48]
    b .La64_io_rr_err_box
.La64_io_rr_einval:
    mov x19, 22
    b .La64_io_rr_err_box
.La64_io_rr_err:
    bl yev_io_errno
    mov x19, x0
.La64_io_rr_err_box:
    mov x0, 16
    bl yev_rt_alloc_zero
    mov x9, 1
    str x9, [x0]
    str x19, [x0, 8]
.La64_io_rr_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 64
    ret

# io_write_file / io_append_file: x0=&String path,
# x1=&String contents -> Int errno.
    .globl yev_rt_io_write_file
yev_rt_io_write_file:
    mov x2, 577
    b yev_io_write_common
    .globl yev_rt_io_append_file
yev_rt_io_append_file:
    mov x2, 1089
    b yev_io_write_common
yev_io_write_common:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    mov x19, x1
    ldr x0, [x0]
    mov x9, 524288
    orr x1, x2, x9
    mov x2, 420
    bl open
    cmp x0, 0
    b.lt .La64_io_wf_open_err
    mov x20, x0
    ldr x22, [x19]
    ldr x23, [x19, 8]
    mov x21, 0
.La64_io_wf_loop:
    cbz x23, .La64_io_wf_close
    mov x0, x20
    mov x1, x22
    mov x2, x23
    bl write
    cmp x0, 0
    b.gt .La64_io_wf_advance
    b.eq .La64_io_wf_eio
    bl yev_io_errno
    cmp x0, 4
    b.eq .La64_io_wf_loop
    mov x21, x0
    b .La64_io_wf_close
.La64_io_wf_eio:
    mov x21, 5
    b .La64_io_wf_close
.La64_io_wf_advance:
    add x22, x22, x0
    sub x23, x23, x0
    b .La64_io_wf_loop
.La64_io_wf_close:
    mov x0, x20
    bl close
    cbnz x21, .La64_io_wf_ret_errno
    cbz w0, .La64_io_wf_ret_errno
    bl yev_io_errno
    mov x21, x0
.La64_io_wf_ret_errno:
    mov x0, x21
    b .La64_io_wf_ret
.La64_io_wf_open_err:
    bl yev_io_errno
.La64_io_wf_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldp x29, x30, [sp], 64
    ret

# io_copy_file: x0=&String source, x1=&String target -> Int
# errno. Same semantics as x86-64 (directory EISDIR, same-file
# EINVAL checked before truncating, source permission bits).
    .globl yev_rt_io_copy_file
yev_rt_io_copy_file:
    stp x29, x30, [sp, -384]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    str x24, [sp, 56]
    mov x19, x0
    mov x20, x1
    mov x23, 0
    ldr x0, [x19]
    add x1, sp, 64
    bl stat
    cbnz w0, .La64_io_cp_err_ret
    ldr w9, [sp, 80]
    and w9, w9, 61440
    cmp w9, 16384
    b.eq .La64_io_cp_eisdir
    ldr x0, [x19]
    mov x1, 524288
    bl open
    cmp x0, 0
    b.lt .La64_io_cp_err_ret
    mov x21, x0
    mov x0, x21
    add x1, sp, 64
    bl fstat
    cbnz w0, .La64_io_cp_src_err
    ldr w9, [sp, 80]
    and w9, w9, 4095
    str x9, [sp, 328]
    ldr x0, [x20]
    mov x9, 524288
    add x1, x9, 65
    mov x2, 438
    bl open
    cmp x0, 0
    b.lt .La64_io_cp_src_err
    mov x22, x0
    mov x0, x22
    add x1, sp, 192
    bl fstat
    cbnz w0, .La64_io_cp_both_err
    ldr x9, [sp, 64]
    ldr x10, [sp, 192]
    cmp x9, x10
    b.ne .La64_io_cp_truncate
    ldr x9, [sp, 72]
    ldr x10, [sp, 200]
    cmp x9, x10
    b.eq .La64_io_cp_same
.La64_io_cp_truncate:
    mov x0, x22
    mov x1, 0
    bl ftruncate
    cbnz w0, .La64_io_cp_both_err
    mov x0, 32768
    bl yev_rt_alloc_zero
    cbz x0, .La64_io_oom
    str x0, [sp, 320]
.La64_io_cp_loop:
    mov x0, x21
    ldr x1, [sp, 320]
    mov x2, 32768
    bl read
    cmp x0, 0
    b.gt .La64_io_cp_chunk
    b.eq .La64_io_cp_chmod
    bl yev_io_errno
    cmp x0, 4
    b.eq .La64_io_cp_loop
    mov x23, x0
    b .La64_io_cp_close
.La64_io_cp_chunk:
    str x0, [sp, 336]
    str xzr, [sp, 344]
.La64_io_cp_write:
    ldr x9, [sp, 344]
    ldr x10, [sp, 336]
    cmp x9, x10
    b.hs .La64_io_cp_loop
    mov x0, x22
    ldr x1, [sp, 320]
    add x1, x1, x9
    sub x2, x10, x9
    bl write
    cmp x0, 0
    b.gt .La64_io_cp_wrote
    b.eq .La64_io_cp_weio
    bl yev_io_errno
    cmp x0, 4
    b.eq .La64_io_cp_write
    mov x23, x0
    b .La64_io_cp_close
.La64_io_cp_weio:
    mov x23, 5
    b .La64_io_cp_close
.La64_io_cp_wrote:
    ldr x9, [sp, 344]
    add x9, x9, x0
    str x9, [sp, 344]
    b .La64_io_cp_write
.La64_io_cp_chmod:
    mov x0, x22
    ldr x1, [sp, 328]
    bl fchmod
    cbz w0, .La64_io_cp_close
    bl yev_io_errno
    mov x23, x0
.La64_io_cp_close:
    mov x0, x22
    bl close
    cbnz x23, .La64_io_cp_close_src
    cbz w0, .La64_io_cp_close_src
    bl yev_io_errno
    mov x23, x0
.La64_io_cp_close_src:
    mov x0, x21
    bl close
    mov x0, x23
    b .La64_io_cp_ret
.La64_io_cp_same:
    mov x23, 22
    b .La64_io_cp_close
.La64_io_cp_both_err:
    bl yev_io_errno
    mov x23, x0
    b .La64_io_cp_close
.La64_io_cp_src_err:
    bl yev_io_errno
    mov x23, x0
    mov x0, x21
    bl close
    mov x0, x23
    b .La64_io_cp_ret
.La64_io_cp_eisdir:
    mov x0, 21
    b .La64_io_cp_ret
.La64_io_cp_err_ret:
    bl yev_io_errno
.La64_io_cp_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldr x24, [sp, 56]
    ldp x29, x30, [sp], 384
    ret

# io_rename / io_remove / io_mkdir / io_rmdir -> Int errno.
    .globl yev_rt_io_rename
yev_rt_io_rename:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x0, [x0]
    ldr x1, [x1]
    bl rename
    cbz w0, .La64_io_zero
    bl yev_io_errno
    ldp x29, x30, [sp], 16
    ret
    .globl yev_rt_io_chmod
yev_rt_io_chmod:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x0, [x0]
    bl chmod
    cbz w0, .La64_io_zero
    bl yev_io_errno
    ldp x29, x30, [sp], 16
    ret
# ---- closure25-a: fd-based positioned I/O + POSIX locks ----
# Same surface/semantics as the x86-64 runtimes, over libc.
# io_open_rw: x0=&String path, x1=create Bool -> fd or -errno.
    .globl yev_rt_io_open_rw
yev_rt_io_open_rw:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x0, [x0]
    mov x9, 524288
    add x9, x9, 2
    cbz x1, .La64_io_orw_flags
    add x9, x9, 64
.La64_io_orw_flags:
    mov x1, x9
    mov x2, 420
    bl open
    cmp x0, 0
    b.ge .La64_io_orw_ret
    bl yev_io_errno
    neg x0, x0
.La64_io_orw_ret:
    ldp x29, x30, [sp], 16
    ret
# io_pread: x0=fd, x1=offset, x2=length -> Result<String, Int>.
    .globl yev_rt_io_pread
yev_rt_io_pread:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    cmp x0, 0
    b.lt .La64_io_pr_einval
    cmp x1, 0
    b.lt .La64_io_pr_einval
    cmp x2, 0
    b.lt .La64_io_pr_einval
    mov x20, x0
    mov x21, x1
    mov x22, x2
    add x0, x22, 16
    bl yev_rt_alloc_zero
    cbz x0, .La64_io_oom
    mov x19, x0
    str xzr, [sp, 48]
.La64_io_pr_loop:
    ldr x9, [sp, 48]
    cmp x9, x22
    b.hs .La64_io_pr_done
    mov x0, x20
    add x1, x19, x9
    sub x2, x22, x9
    add x3, x21, x9
    bl pread
    cmp x0, 0
    b.gt .La64_io_pr_got
    b.eq .La64_io_pr_done
    bl yev_io_errno
    cmp x0, 4
    b.eq .La64_io_pr_loop
    mov x19, x0
    b .La64_io_pr_err_box
.La64_io_pr_got:
    ldr x9, [sp, 48]
    add x9, x9, x0
    str x9, [sp, 48]
    b .La64_io_pr_loop
.La64_io_pr_done:
    mov x0, 24
    bl yev_rt_alloc_zero
    str x19, [x0]
    ldr x9, [sp, 48]
    str x9, [x0, 8]
    add x9, x22, 16
    str x9, [x0, 16]
    ldr x9, [sp, 48]
    strb wzr, [x19, x9]
    mov x19, x0
    mov x0, 16
    bl yev_rt_alloc_zero
    str xzr, [x0]
    str x19, [x0, 8]
    b .La64_io_pr_ret
.La64_io_pr_einval:
    mov x19, 22
.La64_io_pr_err_box:
    mov x0, 16
    bl yev_rt_alloc_zero
    mov x9, 1
    str x9, [x0]
    str x19, [x0, 8]
.La64_io_pr_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 64
    ret
# io_pwrite: x0=fd, x1=offset, x2=&String -> Int errno.
    .globl yev_rt_io_pwrite
yev_rt_io_pwrite:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    cmp x0, 0
    b.lt .La64_io_pw_einval
    cmp x1, 0
    b.lt .La64_io_pw_einval
    mov x20, x0
    mov x21, x1
    ldr x19, [x2]
    ldr x22, [x2, 8]
    str xzr, [sp, 48]
.La64_io_pw_loop:
    ldr x9, [sp, 48]
    cmp x9, x22
    b.hs .La64_io_pw_ok
    mov x0, x20
    add x1, x19, x9
    sub x2, x22, x9
    add x3, x21, x9
    bl pwrite
    cmp x0, 0
    b.gt .La64_io_pw_got
    b.eq .La64_io_pw_eio
    bl yev_io_errno
    cmp x0, 4
    b.eq .La64_io_pw_loop
    b .La64_io_pw_ret
.La64_io_pw_got:
    ldr x9, [sp, 48]
    add x9, x9, x0
    str x9, [sp, 48]
    b .La64_io_pw_loop
.La64_io_pw_eio:
    mov x0, 5
    b .La64_io_pw_ret
.La64_io_pw_einval:
    mov x0, 22
    b .La64_io_pw_ret
.La64_io_pw_ok:
    mov x0, 0
.La64_io_pw_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 64
    ret
# io_lock_range / io_unlock_range: x0=fd, x1=offset,
# x2=length, x3=exclusive Bool (lock only) -> Int errno.
# Non-blocking POSIX fcntl F_SETLK byte-range lock.
    .globl yev_rt_io_lock_range
yev_rt_io_lock_range:
    cbz x3, .La64_io_lk_shared
    mov x3, 1
    b yev_io_lock_common
.La64_io_lk_shared:
    mov x3, 0
    b yev_io_lock_common
    .globl yev_rt_io_unlock_range
yev_rt_io_unlock_range:
    mov x3, 2
yev_io_lock_common:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64_io_lk_einval
    cmp x1, 0
    b.lt .La64_io_lk_einval
    cmp x2, 0
    b.le .La64_io_lk_einval
    strh w3, [sp, 16]
    strh wzr, [sp, 18]
    str wzr, [sp, 20]
    str x1, [sp, 24]
    str x2, [sp, 32]
    str wzr, [sp, 40]
    str wzr, [sp, 44]
    mov x1, 6
    add x2, sp, 16
    bl fcntl
    cbz w0, .La64_io_lk_ok
    bl yev_io_errno
    b .La64_io_lk_ret
.La64_io_lk_ok:
    mov x0, 0
    b .La64_io_lk_ret
.La64_io_lk_einval:
    mov x0, 22
.La64_io_lk_ret:
    ldp x29, x30, [sp], 64
    ret
# io_close_fd: x0=fd -> Int errno.
    .globl yev_rt_io_close_fd
yev_rt_io_close_fd:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64_io_cf_einval
    bl close
    cbz w0, .La64_io_cf_ok
    bl yev_io_errno
    b .La64_io_cf_ret
.La64_io_cf_ok:
    mov x0, 0
    b .La64_io_cf_ret
.La64_io_cf_einval:
    mov x0, 22
.La64_io_cf_ret:
    ldp x29, x30, [sp], 16
    ret
# io_fsync_fd: x0=fd -> Int errno (EINTR retried).
    .globl yev_rt_io_fsync_fd
yev_rt_io_fsync_fd:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    cmp x0, 0
    b.lt .La64_io_ff_einval
    mov x19, x0
.La64_io_ff_loop:
    mov x0, x19
    bl fsync
    cbz w0, .La64_io_ff_ok
    bl yev_io_errno
    cmp x0, 4
    b.eq .La64_io_ff_loop
    b .La64_io_ff_ret
.La64_io_ff_ok:
    mov x0, 0
    b .La64_io_ff_ret
.La64_io_ff_einval:
    mov x0, 22
.La64_io_ff_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret
# io_ftruncate: x0=fd, x1=size -> Int errno.
    .globl yev_rt_io_ftruncate
yev_rt_io_ftruncate:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64_io_ft_einval
    cmp x1, 0
    b.lt .La64_io_ft_einval
    bl ftruncate
    cbz w0, .La64_io_ft_ok
    bl yev_io_errno
    b .La64_io_ft_ret
.La64_io_ft_ok:
    mov x0, 0
    b .La64_io_ft_ret
.La64_io_ft_einval:
    mov x0, 22
.La64_io_ft_ret:
    ldp x29, x30, [sp], 16
    ret
    .globl yev_rt_io_remove
yev_rt_io_remove:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x0, [x0]
    bl unlink
    cbz w0, .La64_io_zero
    bl yev_io_errno
    ldp x29, x30, [sp], 16
    ret
    .globl yev_rt_io_mkdir
yev_rt_io_mkdir:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x0, [x0]
    mov x1, 511
    bl mkdir
    cbz w0, .La64_io_zero
    bl yev_io_errno
    ldp x29, x30, [sp], 16
    ret
    .globl yev_rt_io_rmdir
yev_rt_io_rmdir:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x0, [x0]
    bl rmdir
    cbz w0, .La64_io_zero
    bl yev_io_errno
    ldp x29, x30, [sp], 16
    ret
.La64_io_zero:
    mov x0, 0
    ldp x29, x30, [sp], 16
    ret

# io_list_dir: x0=&String path -> Result<List<String>, Int>.
    .globl yev_rt_io_list_dir
yev_rt_io_list_dir:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    ldr x0, [x0]
    bl opendir
    cbz x0, .La64_io_ld_err
    mov x19, x0
    bl yev_rt_list_new
    mov x20, x0
.La64_io_ld_loop:
    bl yev_rt_errno_location
    str wzr, [x0]
    mov x0, x19
    bl readdir
    cbz x0, .La64_io_ld_maybe_err
    add x21, x0, 19
    ldrb w9, [x21]
    cmp w9, 46
    b.ne .La64_io_ld_name
    ldrb w9, [x21, 1]
    cbz w9, .La64_io_ld_loop
    cmp w9, 46
    b.ne .La64_io_ld_name
    ldrb w9, [x21, 2]
    cbz w9, .La64_io_ld_loop
.La64_io_ld_name:
    mov x0, x21
    bl strlen
    mov x1, x0
    mov x0, x21
    bl yev_rt_string_from
    mov x1, x0
    mov x0, x20
    bl yev_rt_list_push
    b .La64_io_ld_loop
.La64_io_ld_maybe_err:
    bl yev_io_errno
    cbnz x0, .La64_io_ld_close_err
    mov x0, x19
    bl closedir
    mov x0, 16
    bl yev_rt_alloc_zero
    str xzr, [x0]
    str x20, [x0, 8]
    b .La64_io_ld_ret
.La64_io_ld_close_err:
    str x0, [sp, 40]
    mov x0, x19
    bl closedir
    ldr x19, [sp, 40]
    b .La64_io_ld_err_box
.La64_io_ld_err:
    bl yev_io_errno
    mov x19, x0
.La64_io_ld_err_box:
    mov x0, 16
    bl yev_rt_alloc_zero
    mov x9, 1
    str x9, [x0]
    str x19, [x0, 8]
.La64_io_ld_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

# io_stat: x0=&String path, x1=follow Bool -> List<Int>
# [errno, kind, size, modified_ms, permissions, device, inode].
# struct stat (aarch64 bionic/glibc LP64, NDK sys/stat.h
# __STAT64_BODY; offsetof-verified): dev 0, ino 8, mode 16,
# rdev 32, __pad1 40, size 48, blksize 56, blocks 64,
# atim 72, mtim 88, mtimensec 96, sizeof 128.
# Buffer below is at sp+32.
    .globl yev_rt_io_stat
yev_rt_io_stat:
    stp x29, x30, [sp, -192]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    bl yev_rt_list_new
    str x0, [sp, 160]
    ldr x0, [x19]
    add x1, sp, 32
    cbz x20, .La64_io_st_lstat
    bl stat
    b .La64_io_st_check
.La64_io_st_lstat:
    bl lstat
.La64_io_st_check:
    cbnz w0, .La64_io_st_err
    ldr x0, [sp, 160]
    mov x1, 0
    bl yev_rt_list_push
    ldr w9, [sp, 48]
    and w9, w9, 61440
    cmp w9, 32768
    b.eq .La64_io_st_file
    cmp w9, 16384
    b.eq .La64_io_st_dir
    cmp w9, 40960
    b.eq .La64_io_st_link
    mov x20, 3
    b .La64_io_st_kind
.La64_io_st_file:
    mov x20, 0
    b .La64_io_st_kind
.La64_io_st_dir:
    mov x20, 1
    b .La64_io_st_kind
.La64_io_st_link:
    mov x20, 2
.La64_io_st_kind:
    ldr x0, [sp, 160]
    mov x1, x20
    bl yev_rt_list_push
    ldr x0, [sp, 160]
    ldr x1, [sp, 80]
    bl yev_rt_list_push
    ldr x9, [sp, 120]
    mov x10, 1000
    mul x9, x9, x10
    ldr x10, [sp, 128]
    movz x11, 0x4240
    movk x11, 0xf, lsl 16
    udiv x10, x10, x11
    add x20, x9, x10
    ldr x0, [sp, 160]
    mov x1, x20
    bl yev_rt_list_push
    ldr w9, [sp, 48]
    and w9, w9, 4095
    mov x20, x9
    ldr x0, [sp, 160]
    mov x1, x20
    bl yev_rt_list_push
    ldr x0, [sp, 160]
    ldr x1, [sp, 32]
    bl yev_rt_list_push
    ldr x0, [sp, 160]
    ldr x1, [sp, 40]
    bl yev_rt_list_push
    b .La64_io_st_ret
.La64_io_st_err:
    bl yev_io_errno
    mov x20, x0
    ldr x0, [sp, 160]
    mov x1, x20
    bl yev_rt_list_push
    mov x20, 6
.La64_io_st_zeros:
    ldr x0, [sp, 160]
    mov x1, 0
    bl yev_rt_list_push
    sub x20, x20, 1
    cbnz x20, .La64_io_st_zeros
.La64_io_st_ret:
    ldr x0, [sp, 160]
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 192
    ret

# io_statvfs: x0=&String path -> List<Int> [errno, block_size,
# fragment_size, total_blocks, free_blocks, available_blocks,
# total_inodes, free_inodes, available_inodes, fsid, flags,
# name_max] (statvfs(2) via libc; struct statvfs is eleven
# 8-byte fields on aarch64 glibc, same layout as x86-64).
    .globl yev_rt_io_statvfs
yev_rt_io_statvfs:
    stp x29, x30, [sp, -160]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    bl yev_rt_list_new
    str x0, [sp, 144]
    ldr x0, [x19]
    add x1, sp, 32
    bl statvfs
    cbnz w0, .La64_io_sv_err
    ldr x0, [sp, 144]
    mov x1, 0
    bl yev_rt_list_push
    mov x20, 0
.La64_io_sv_loop:
    cmp x20, 88
    b.hs .La64_io_sv_ret
    ldr x0, [sp, 144]
    add x9, sp, 32
    ldr x1, [x9, x20]
    bl yev_rt_list_push
    add x20, x20, 8
    b .La64_io_sv_loop
.La64_io_sv_err:
    bl yev_io_errno
    mov x20, x0
    ldr x0, [sp, 144]
    mov x1, x20
    bl yev_rt_list_push
    mov x20, 11
.La64_io_sv_zeros:
    ldr x0, [sp, 144]
    mov x1, 0
    bl yev_rt_list_push
    sub x20, x20, 1
    cbnz x20, .La64_io_sv_zeros
.La64_io_sv_ret:
    ldr x0, [sp, 144]
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 160
    ret

# io_thread_id: OS thread id via libc gettid;
# the main thread's id equals the pid (closure27-e).
    .globl yev_rt_io_thread_id
yev_rt_io_thread_id:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    bl gettid
    ldp x29, x30, [sp], 16
    ret

# io_watch_open: x0=&String path -> handle or negative errno
# (inotify, same mask as x86-64).
// proc_run: x0=List<String> argv, x1=&String stdin,
// x2=timeout_ms (0 = no deadline), x3=&String cwd
// ("" = inherit), x4=List<String> extra_env ("KEY=value",
// merged over the inherited environment)
//   -> Result<List<String>, Int errno>
// Ok = [stdout, stderr, exit_code, signal, timed_out]
// (last three decimal text; exit_code -1 when signalled).
// Err = spawn/exec errno from the child's error pipe, so
// a missing program is never confused with a program that
// ran and exited 127. No shell: execve(argv[0], argv,
// envp) exactly as given; PATH lookup is std/process.yev.
// The child gets its own session, so a timeout SIGKILLs
// the whole process group; stdin is written and both
// output pipes are drained concurrently with ppoll(2),
// so a child filling stderr while stdin is still being
// fed cannot deadlock the parent. Output is capped at
// 128 MiB per stream (Err EFBIG past that, child killed).
// Between fork and exec the child runs only syscalls on
// pre-built arrays (no allocator, no locks), so calling
// this from a spawned task is safe. AArch64 has no fork
// syscall; the libc fork is used (this runtime always
// links libc), everything else is raw svc like io_*.
    .globl yev_rt_proc_run
yev_rt_proc_run:
    stp x29, x30, [sp, -96]!
    mov x29, sp
    stp x19, x20, [sp, 16]
    stp x21, x22, [sp, 32]
    stp x23, x24, [sp, 48]
    stp x25, x26, [sp, 64]
    stp x27, x28, [sp, 80]
    sub sp, sp, 4096
    sub sp, sp, 4096
    sub sp, sp, 512
    mov x19, sp
    str x0, [x19]
    str x1, [x19, 8]
    str x2, [x19, 16]
    str x3, [x19, 24]
    str x4, [x19, 32]
    str xzr, [x19, 40]
    str xzr, [x19, 48]
    str xzr, [x19, 56]
    str xzr, [x19, 64]
    str xzr, [x19, 72]
    mov x9, -1
    str x9, [x19, 80]
    str xzr, [x19, 88]
    str xzr, [x19, 96]
    str xzr, [x19, 104]
    str xzr, [x19, 112]
    str xzr, [x19, 120]
    str xzr, [x19, 128]
    str xzr, [x19, 136]
    str xzr, [x19, 144]
    str xzr, [x19, 152]
    str xzr, [x19, 160]
    str xzr, [x19, 168]
    str xzr, [x19, 272]
    str xzr, [x19, 280]
    str xzr, [x19, 288]
    str x9, [x19, 208]
    str x9, [x19, 216]
    str x9, [x19, 224]
    str x9, [x19, 232]
    str x9, [x19, 240]
    str x9, [x19, 248]
    str x9, [x19, 256]
    str x9, [x19, 264]
    // ---- validate ----
    ldr x9, [x19, 16]
    cmp x9, 0
    b.lt .Lproc_einval
    ldr x9, [x19]
    ldr x9, [x9, 8]
    cbz x9, .Lproc_einval
    cmp x9, 1024
    b.hi .Lproc_einval
    ldr x9, [x19, 32]
    ldr x9, [x9, 8]
    cmp x9, 1024
    b.hi .Lproc_einval
    mov x20, 0
.Lproc_val_argv:
    ldr x9, [x19]
    ldr x10, [x9, 8]
    cmp x20, x10
    b.hs .Lproc_val_cwd
    ldr x9, [x9]
    ldr x0, [x9, x20, lsl 3]
    cbnz x20, .Lproc_val_argv_str
    ldr x10, [x0, 8]
    cbz x10, .Lproc_einval
.Lproc_val_argv_str:
    bl .Lproc_str_ok
    cbz x0, .Lproc_einval
    add x20, x20, 1
    b .Lproc_val_argv
.Lproc_val_cwd:
    ldr x0, [x19, 24]
    bl .Lproc_str_ok
    cbz x0, .Lproc_einval
    mov x20, 0
.Lproc_val_env:
    ldr x9, [x19, 32]
    ldr x10, [x9, 8]
    cmp x20, x10
    b.hs .Lproc_build_argv
    ldr x9, [x9]
    ldr x0, [x9, x20, lsl 3]
    bl .Lproc_str_ok
    cbz x0, .Lproc_einval
    ldr x9, [x19, 32]
    ldr x9, [x9]
    ldr x21, [x9, x20, lsl 3]
    mov x10, 0
.Lproc_val_env_key:
    ldr x11, [x21, 8]
    cmp x10, x11
    b.hs .Lproc_einval
    ldr x11, [x21]
    ldrb w12, [x11, x10]
    cmp w12, 61
    b.eq .Lproc_val_env_key_done
    add x10, x10, 1
    b .Lproc_val_env_key
.Lproc_val_env_key_done:
    cbz x10, .Lproc_einval
    add x20, x20, 1
    b .Lproc_val_env
    // ---- argv array ----
.Lproc_build_argv:
    ldr x9, [x19]
    ldr x0, [x9, 8]
    add x0, x0, 1
    lsl x0, x0, 3
    bl yev_rt_alloc_zero
    str x0, [x19, 40]
    mov x20, 0
.Lproc_fill_argv:
    ldr x9, [x19]
    ldr x10, [x9, 8]
    cmp x20, x10
    b.hs .Lproc_build_env
    ldr x9, [x9]
    ldr x9, [x9, x20, lsl 3]
    ldr x9, [x9]
    ldr x10, [x19, 40]
    str x9, [x10, x20, lsl 3]
    add x20, x20, 1
    b .Lproc_fill_argv
    // ---- envp array: inherited, extra_env merged over ----
.Lproc_build_env:
    str xzr, [x19, 312]
    str xzr, [x19, 320]
    adrp x9, yev_argv
    add x9, x9, :lo12:yev_argv
    ldr x9, [x9]
    cbz x9, .Lproc_env_alloc
    adrp x10, yev_argc
    add x10, x10, :lo12:yev_argc
    ldr x10, [x10]
    add x10, x10, 1
    add x9, x9, x10, lsl 3
    str x9, [x19, 320]
    mov x10, 0
.Lproc_env_count:
    cmp x10, 4096
    b.hs .Lproc_env_counted
    ldr x9, [x19, 320]
    ldr x11, [x9, x10, lsl 3]
    cbz x11, .Lproc_env_counted
    add x10, x10, 1
    b .Lproc_env_count
.Lproc_env_counted:
    str x10, [x19, 312]
.Lproc_env_alloc:
    ldr x0, [x19, 312]
    ldr x9, [x19, 32]
    ldr x9, [x9, 8]
    add x0, x0, x9
    add x0, x0, 1
    lsl x0, x0, 3
    bl yev_rt_alloc_zero
    str x0, [x19, 48]
    mov x20, 0
.Lproc_env_copy:
    ldr x10, [x19, 312]
    cmp x20, x10
    b.hs .Lproc_env_merge
    ldr x9, [x19, 320]
    ldr x9, [x9, x20, lsl 3]
    ldr x10, [x19, 48]
    str x9, [x10, x20, lsl 3]
    add x20, x20, 1
    b .Lproc_env_copy
.Lproc_env_merge:
    mov x20, 0
.Lproc_env_each:
    ldr x9, [x19, 32]
    ldr x10, [x9, 8]
    cmp x20, x10
    b.hs .Lproc_pipes
    ldr x9, [x9]
    ldr x21, [x9, x20, lsl 3]
    mov x22, 0
.Lproc_env_keylen:
    ldr x9, [x21]
    ldrb w10, [x9, x22]
    cmp w10, 61
    b.eq .Lproc_env_search
    add x22, x22, 1
    b .Lproc_env_keylen
.Lproc_env_search:
    mov x23, 0
.Lproc_env_scan:
    ldr x10, [x19, 312]
    cmp x23, x10
    b.hs .Lproc_env_append
    ldr x9, [x19, 48]
    ldr x24, [x9, x23, lsl 3]
    mov x10, 0
.Lproc_env_cmp:
    cmp x10, x22
    b.hs .Lproc_env_cmp_eq
    ldr x9, [x21]
    ldrb w11, [x9, x10]
    ldrb w12, [x24, x10]
    cmp w11, w12
    b.ne .Lproc_env_next
    add x10, x10, 1
    b .Lproc_env_cmp
.Lproc_env_cmp_eq:
    ldrb w11, [x24, x10]
    cmp w11, 61
    b.ne .Lproc_env_next
    ldr x9, [x21]
    ldr x10, [x19, 48]
    str x9, [x10, x23, lsl 3]
    b .Lproc_env_done_one
.Lproc_env_next:
    add x23, x23, 1
    b .Lproc_env_scan
.Lproc_env_append:
    ldr x9, [x21]
    ldr x10, [x19, 312]
    ldr x11, [x19, 48]
    str x9, [x11, x10, lsl 3]
    add x10, x10, 1
    str x10, [x19, 312]
.Lproc_env_done_one:
    add x20, x20, 1
    b .Lproc_env_each
    // ---- pipes (all close-on-exec) ----
.Lproc_pipes:
    mov x20, 0
.Lproc_pipe_one:
    cmp x20, 4
    b.hs .Lproc_raise_fds
    add x0, x19, 392
    movz x1, 8, lsl 16
    mov x8, 59
    svc 0
    cmp x0, 0
    b.lt .Lproc_sys_err
    ldr w9, [x19, 392]
    add x10, x19, 208
    add x11, x20, x20
    str x9, [x10, x11, lsl 3]
    ldr w9, [x19, 396]
    add x11, x11, 1
    str x9, [x10, x11, lsl 3]
    add x20, x20, 1
    b .Lproc_pipe_one
.Lproc_raise_fds:
    // Keep every pipe fd above 2 so the child's dup3 and
    // close_range cannot clobber a pipe end when the
    // parent itself was started with a closed std fd.
    mov x20, 0
.Lproc_raise_fd:
    cmp x20, 8
    b.hs .Lproc_do_fork
    add x10, x19, 208
    ldr x21, [x10, x20, lsl 3]
    cmp x21, 2
    b.hi .Lproc_raise_next
    mov x0, x21
    mov x1, 1030
    mov x2, 10
    mov x8, 25
    svc 0
    cmp x0, 0
    b.lt .Lproc_sys_err
    add x10, x19, 208
    str x0, [x10, x20, lsl 3]
    mov x0, x21
    mov x8, 57
    svc 0
.Lproc_raise_next:
    add x20, x20, 1
    b .Lproc_raise_fd
.Lproc_do_fork:
    bl fork
    cmp x0, 0
    b.lt .Lproc_fork_err
    cbz x0, .Lproc_child
    str x0, [x19, 56]
    // parent: close the child's ends
    ldr x0, [x19, 208]
    bl .Lproc_close_fd
    mov x9, -1
    str x9, [x19, 208]
    ldr x0, [x19, 232]
    bl .Lproc_close_fd
    mov x9, -1
    str x9, [x19, 232]
    ldr x0, [x19, 248]
    bl .Lproc_close_fd
    mov x9, -1
    str x9, [x19, 248]
    ldr x0, [x19, 264]
    bl .Lproc_close_fd
    mov x9, -1
    str x9, [x19, 264]
    // parent ends nonblocking
    ldr x0, [x19, 216]
    bl .Lproc_nonblock
    ldr x0, [x19, 224]
    bl .Lproc_nonblock
    ldr x0, [x19, 240]
    bl .Lproc_nonblock
    ldr x0, [x19, 256]
    bl .Lproc_nonblock
    ldr x9, [x19, 8]
    ldr x9, [x9, 8]
    cbnz x9, .Lproc_deadline
    ldr x0, [x19, 216]
    bl .Lproc_close_fd
    mov x9, -1
    str x9, [x19, 216]
.Lproc_deadline:
    ldr x9, [x19, 16]
    cbz x9, .Lproc_buffers
    bl yev_rt_monotonic_ms
    ldr x9, [x19, 16]
    add x0, x0, x9
    str x0, [x19, 64]
.Lproc_buffers:
    movz x0, 1, lsl 16
    bl yev_rt_alloc_zero
    str x0, [x19, 128]
    movz x9, 1, lsl 16
    str x9, [x19, 144]
    movz x0, 1, lsl 16
    bl yev_rt_alloc_zero
    str x0, [x19, 152]
    movz x9, 1, lsl 16
    str x9, [x19, 168]
    // ---- capture loop ----
.Lproc_loop:
    ldr x9, [x19, 104]
    cbnz x9, .Lproc_loop_check
    ldr x0, [x19, 56]
    add x1, x19, 96
    mov x2, 1
    mov x3, 0
    mov x8, 260
    svc 0
    ldr x9, [x19, 56]
    cmp x0, x9
    b.eq .Lproc_reaped
    cmp x0, -4
    b.eq .Lproc_loop_check
    cmp x0, 0
    b.ge .Lproc_loop_check
    cmp x0, -10
    b.ne .Lproc_loop_check
    mov x9, 1
    str x9, [x19, 104]
    b .Lproc_loop_check
.Lproc_reaped:
    mov x9, 1
    str x9, [x19, 104]
    mov x0, x19
    bl .Lproc_decode_status
    ldr x0, [x19, 216]
    bl .Lproc_close_fd
    mov x9, -1
    str x9, [x19, 216]
.Lproc_loop_check:
    ldr x9, [x19, 104]
    cbz x9, .Lproc_timeout_check
    ldr x9, [x19, 224]
    cmp x9, 0
    b.ge .Lproc_timeout_check
    ldr x9, [x19, 240]
    cmp x9, 0
    b.ge .Lproc_timeout_check
    ldr x9, [x19, 256]
    cmp x9, 0
    b.ge .Lproc_timeout_check
    b .Lproc_finish
.Lproc_timeout_check:
    ldr x9, [x19, 64]
    cbz x9, .Lproc_poll
    bl yev_rt_monotonic_ms
    str x0, [x19, 336]
    ldr x9, [x19, 64]
    cmp x0, x9
    b.lt .Lproc_poll
    ldr x9, [x19, 72]
    cbnz x9, .Lproc_hard_stop_check
    mov x9, 1
    str x9, [x19, 72]
    ldr x0, [x19, 56]
    bl .Lproc_kill_group
    b .Lproc_poll
.Lproc_hard_stop_check:
    // Five seconds past the deadline something outside
    // the killed group still holds a pipe; stop waiting
    // on it rather than hang forever.
    ldr x9, [x19, 64]
    add x9, x9, 4096
    add x9, x9, 904
    ldr x10, [x19, 336]
    cmp x10, x9
    b.lt .Lproc_poll
    ldr x0, [x19, 216]
    bl .Lproc_close_fd
    mov x9, -1
    str x9, [x19, 216]
    ldr x0, [x19, 224]
    bl .Lproc_close_fd
    mov x9, -1
    str x9, [x19, 224]
    ldr x0, [x19, 240]
    bl .Lproc_close_fd
    mov x9, -1
    str x9, [x19, 240]
    ldr x0, [x19, 256]
    bl .Lproc_close_fd
    mov x9, -1
    str x9, [x19, 256]
    b .Lproc_finish
.Lproc_poll:
    ldr x9, [x19, 224]
    str w9, [x19, 176]
    mov w9, 1
    str w9, [x19, 180]
    ldr x9, [x19, 240]
    str w9, [x19, 184]
    mov w9, 1
    str w9, [x19, 188]
    ldr x9, [x19, 256]
    str w9, [x19, 192]
    mov w9, 1
    str w9, [x19, 196]
    ldr x9, [x19, 216]
    str w9, [x19, 200]
    mov w9, 4
    str w9, [x19, 204]
    mov x9, 50
    str x9, [x19, 344]
    ldr x9, [x19, 64]
    cbz x9, .Lproc_do_poll
    bl yev_rt_monotonic_ms
    ldr x9, [x19, 64]
    sub x9, x9, x0
    cmp x9, 50
    b.ge .Lproc_do_poll
    cmp x9, 0
    b.gt .Lproc_poll_ms_set
    str xzr, [x19, 344]
    b .Lproc_do_poll
.Lproc_poll_ms_set:
    str x9, [x19, 344]
.Lproc_do_poll:
    // ppoll timespec at frame+400
    ldr x9, [x19, 344]
    mov x10, 1000
    udiv x11, x9, x10
    str x11, [x19, 400]
    msub x9, x11, x10, x9
    mov x10, 0x4240
    movk x10, 0xF, lsl 16
    mul x9, x9, x10
    str x9, [x19, 408]
    add x0, x19, 176
    mov x1, 4
    add x2, x19, 400
    mov x3, 0
    mov x4, 0
    mov x8, 73
    svc 0
    cmp x0, -4
    b.eq .Lproc_loop
    cmp x0, 0
    b.lt .Lproc_loop
    // exec-error pipe
    ldr w9, [x19, 196]
    lsr w9, w9, 16
    cbz w9, .Lproc_read_out
    ldr x9, [x19, 256]
    cmp x9, 0
    b.lt .Lproc_read_out
    ldr x0, [x19, 256]
    add x1, x19, 352
    ldr x9, [x19, 272]
    add x1, x1, x9
    mov x2, 8
    sub x2, x2, x9
    mov x8, 63
    svc 0
    cmp x0, -4
    b.eq .Lproc_read_out
    cmp x0, -11
    b.eq .Lproc_read_out
    cmp x0, 0
    b.gt .Lproc_err_got
    ldr x0, [x19, 256]
    bl .Lproc_close_fd
    mov x9, -1
    str x9, [x19, 256]
    b .Lproc_read_out
.Lproc_err_got:
    ldr x9, [x19, 272]
    add x9, x9, x0
    str x9, [x19, 272]
    cmp x9, 4
    b.lt .Lproc_read_out
    ldr w9, [x19, 352]
    str x9, [x19, 112]
    // stdout
.Lproc_read_out:
    ldr w9, [x19, 180]
    lsr w9, w9, 16
    cbz w9, .Lproc_read_err
    ldr x9, [x19, 224]
    cmp x9, 0
    b.lt .Lproc_read_err
    ldr x0, [x19, 224]
    add x1, x19, 512
    mov x2, 8192
    mov x8, 63
    svc 0
    cmp x0, -4
    b.eq .Lproc_read_err
    cmp x0, -11
    b.eq .Lproc_read_err
    cmp x0, 0
    b.gt .Lproc_out_got
    ldr x0, [x19, 224]
    bl .Lproc_close_fd
    mov x9, -1
    str x9, [x19, 224]
    b .Lproc_read_err
.Lproc_out_got:
    mov x2, x0
    add x0, x19, 128
    add x1, x19, 512
    bl .Lproc_append
    cbnz x0, .Lproc_overflow
    // stderr
.Lproc_read_err:
    ldr w9, [x19, 188]
    lsr w9, w9, 16
    cbz w9, .Lproc_write_in
    ldr x9, [x19, 240]
    cmp x9, 0
    b.lt .Lproc_write_in
    ldr x0, [x19, 240]
    add x1, x19, 512
    mov x2, 8192
    mov x8, 63
    svc 0
    cmp x0, -4
    b.eq .Lproc_write_in
    cmp x0, -11
    b.eq .Lproc_write_in
    cmp x0, 0
    b.gt .Lproc_errstream_got
    ldr x0, [x19, 240]
    bl .Lproc_close_fd
    mov x9, -1
    str x9, [x19, 240]
    b .Lproc_write_in
.Lproc_errstream_got:
    mov x2, x0
    add x0, x19, 152
    add x1, x19, 512
    bl .Lproc_append
    cbnz x0, .Lproc_overflow
    // stdin
.Lproc_write_in:
    ldr w9, [x19, 204]
    lsr w9, w9, 16
    cbz w9, .Lproc_loop
    ldr x9, [x19, 216]
    cmp x9, 0
    b.lt .Lproc_loop
    ldr x9, [x19, 8]
    ldr x2, [x9, 8]
    ldr x10, [x19, 120]
    sub x2, x2, x10
    cmp x2, 8192
    b.ls .Lproc_write_len_ok
    mov x2, 8192
.Lproc_write_len_ok:
    cbz x2, .Lproc_stdin_done
    ldr x1, [x9]
    add x1, x1, x10
    ldr x0, [x19, 216]
    mov x8, 64
    svc 0
    cmp x0, -4
    b.eq .Lproc_loop
    cmp x0, -11
    b.eq .Lproc_loop
    cmp x0, 0
    b.gt .Lproc_stdin_advanced
    b .Lproc_stdin_done
.Lproc_stdin_advanced:
    ldr x9, [x19, 120]
    add x9, x9, x0
    str x9, [x19, 120]
    ldr x10, [x19, 8]
    ldr x10, [x10, 8]
    cmp x9, x10
    b.lt .Lproc_loop
.Lproc_stdin_done:
    ldr x0, [x19, 216]
    bl .Lproc_close_fd
    mov x9, -1
    str x9, [x19, 216]
    b .Lproc_loop
.Lproc_overflow:
    mov x9, 27
    str x9, [x19, 280]
    ldr x0, [x19, 56]
    bl .Lproc_kill_group
    b .Lproc_finish_err
.Lproc_finish:
    ldr x9, [x19, 104]
    cbnz x9, .Lproc_finish_close
.Lproc_finish_wait:
    ldr x0, [x19, 56]
    add x1, x19, 96
    mov x2, 0
    mov x3, 0
    mov x8, 260
    svc 0
    cmp x0, -4
    b.eq .Lproc_finish_wait
    ldr x9, [x19, 56]
    cmp x0, x9
    b.ne .Lproc_finish_close
    mov x9, 1
    str x9, [x19, 104]
    mov x0, x19
    bl .Lproc_decode_status
.Lproc_finish_close:
    ldr x0, [x19, 216]
    bl .Lproc_close_fd
    ldr x0, [x19, 224]
    bl .Lproc_close_fd
    ldr x0, [x19, 240]
    bl .Lproc_close_fd
    ldr x0, [x19, 256]
    bl .Lproc_close_fd
    ldr x9, [x19, 112]
    cbz x9, .Lproc_result
    str x9, [x19, 280]
    b .Lproc_err_cleanup
.Lproc_finish_err:
    ldr x9, [x19, 104]
    cbnz x9, .Lproc_finish_err_close
.Lproc_finish_err_wait:
    ldr x0, [x19, 56]
    add x1, x19, 96
    mov x2, 0
    mov x3, 0
    mov x8, 260
    svc 0
    cmp x0, -4
    b.eq .Lproc_finish_err_wait
.Lproc_finish_err_close:
    ldr x0, [x19, 216]
    bl .Lproc_close_fd
    ldr x0, [x19, 224]
    bl .Lproc_close_fd
    ldr x0, [x19, 240]
    bl .Lproc_close_fd
    ldr x0, [x19, 256]
    bl .Lproc_close_fd
    b .Lproc_err_cleanup
.Lproc_result:
    bl yev_rt_list_new
    str x0, [x19, 288]
    ldr x0, [x19, 128]
    ldr x1, [x19, 136]
    bl yev_rt_string_from
    mov x1, x0
    ldr x0, [x19, 288]
    bl yev_rt_list_push
    ldr x0, [x19, 152]
    ldr x1, [x19, 160]
    bl yev_rt_string_from
    mov x1, x0
    ldr x0, [x19, 288]
    bl yev_rt_list_push
    ldr x0, [x19, 80]
    add x1, x19, 360
    bl .Lproc_itoa
    mov x1, x0
    add x0, x19, 360
    bl yev_rt_string_from
    mov x1, x0
    ldr x0, [x19, 288]
    bl yev_rt_list_push
    ldr x0, [x19, 88]
    add x1, x19, 360
    bl .Lproc_itoa
    mov x1, x0
    add x0, x19, 360
    bl yev_rt_string_from
    mov x1, x0
    ldr x0, [x19, 288]
    bl yev_rt_list_push
    ldr x0, [x19, 72]
    add x1, x19, 360
    bl .Lproc_itoa
    mov x1, x0
    add x0, x19, 360
    bl yev_rt_string_from
    mov x1, x0
    ldr x0, [x19, 288]
    bl yev_rt_list_push
    ldr x0, [x19, 128]
    bl yev_rt_free
    ldr x0, [x19, 152]
    bl yev_rt_free
    ldr x0, [x19, 40]
    bl yev_rt_free
    ldr x0, [x19, 48]
    bl yev_rt_free
    mov x0, 16
    bl yev_rt_alloc_zero
    str xzr, [x0]
    ldr x9, [x19, 288]
    str x9, [x0, 8]
    b .Lproc_ret
.Lproc_einval:
    mov x9, 22
    str x9, [x19, 280]
    b .Lproc_err_cleanup
.Lproc_fork_err:
    // libc fork failure (resource exhaustion) is
    // reported as EAGAIN; the exact errno lives in a
    // libc-specific thread-local slot.
    mov x9, 11
    str x9, [x19, 280]
    b .Lproc_err_cleanup
.Lproc_sys_err:
    neg x9, x0
    str x9, [x19, 280]
.Lproc_err_cleanup:
    mov x20, 0
.Lproc_err_close:
    cmp x20, 8
    b.hs .Lproc_err_free
    add x10, x19, 208
    ldr x0, [x10, x20, lsl 3]
    bl .Lproc_close_fd
    add x20, x20, 1
    b .Lproc_err_close
.Lproc_err_free:
    ldr x0, [x19, 128]
    cbz x0, .Lproc_err_free2
    bl yev_rt_free
.Lproc_err_free2:
    ldr x0, [x19, 152]
    cbz x0, .Lproc_err_free3
    bl yev_rt_free
.Lproc_err_free3:
    ldr x0, [x19, 40]
    cbz x0, .Lproc_err_free4
    bl yev_rt_free
.Lproc_err_free4:
    ldr x0, [x19, 48]
    cbz x0, .Lproc_err_make
    bl yev_rt_free
.Lproc_err_make:
    mov x0, 16
    bl yev_rt_alloc_zero
    mov x9, 1
    str x9, [x0]
    ldr x9, [x19, 280]
    str x9, [x0, 8]
.Lproc_ret:
    add sp, sp, 512
    add sp, sp, 4096
    add sp, sp, 4096
    ldp x19, x20, [sp, 16]
    ldp x21, x22, [sp, 32]
    ldp x23, x24, [sp, 48]
    ldp x25, x26, [sp, 64]
    ldp x27, x28, [sp, 80]
    ldp x29, x30, [sp], 96
    ret
    // ---- child: syscalls only from here to exec ----
.Lproc_child:
    mov x8, 157
    svc 0
    ldr x0, [x19, 208]
    mov x1, 0
    mov x2, 0
    mov x8, 24
    svc 0
    cmp x0, 0
    b.lt .Lproc_child_fail
    ldr x0, [x19, 232]
    mov x1, 1
    mov x2, 0
    mov x8, 24
    svc 0
    cmp x0, 0
    b.lt .Lproc_child_fail
    ldr x0, [x19, 248]
    mov x1, 2
    mov x2, 0
    mov x8, 24
    svc 0
    cmp x0, 0
    b.lt .Lproc_child_fail
    // close everything above 2 except the error pipe
    ldr x21, [x19, 264]
    cmp x21, 3
    b.le .Lproc_child_close_rest
    mov x0, 3
    sub x1, x21, 1
    mov x2, 0
    mov x8, 436
    svc 0
.Lproc_child_close_rest:
    add x0, x21, 1
    mov x1, -1
    mov x2, 0
    mov x8, 436
    svc 0
    // SIGPIPE back to default (the runtime ignores it;
    // an ignored disposition would survive exec)
    str xzr, [x19, 400]
    str xzr, [x19, 408]
    str xzr, [x19, 416]
    str xzr, [x19, 424]
    str xzr, [x19, 432]
    mov x0, 13
    add x1, x19, 400
    mov x2, 0
    mov x3, 8
    mov x8, 134
    svc 0
    ldr x9, [x19, 24]
    ldr x10, [x9, 8]
    cbz x10, .Lproc_child_exec
    ldr x0, [x9]
    mov x8, 49
    svc 0
    cmp x0, 0
    b.lt .Lproc_child_fail
.Lproc_child_exec:
    ldr x1, [x19, 40]
    ldr x0, [x1]
    ldr x2, [x19, 48]
    mov x8, 221
    svc 0
.Lproc_child_fail:
    neg x9, x0
    str w9, [x19, 352]
    ldr x0, [x19, 264]
    add x1, x19, 352
    mov x2, 4
    mov x8, 64
    svc 0
    mov x0, 127
    mov x8, 94
    svc 0
    // ---- helpers ----
// .Lproc_str_ok: x0=String* -> x0=1 when no NUL byte
.Lproc_str_ok:
    mov x10, 0
.Lproc_str_ok_loop:
    ldr x11, [x0, 8]
    cmp x10, x11
    b.hs .Lproc_str_ok_yes
    ldr x11, [x0]
    ldrb w12, [x11, x10]
    cbz w12, .Lproc_str_ok_no
    add x10, x10, 1
    b .Lproc_str_ok_loop
.Lproc_str_ok_yes:
    mov x0, 1
    ret
.Lproc_str_ok_no:
    mov x0, 0
    ret
// .Lproc_close_fd: x0=fd (negative is a no-op)
.Lproc_close_fd:
    cmp x0, 0
    b.lt .Lproc_close_ret
    mov x8, 57
    svc 0
.Lproc_close_ret:
    ret
// .Lproc_nonblock: x0=fd
.Lproc_nonblock:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    mov x1, 3
    mov x2, 0
    mov x8, 25
    svc 0
    cmp x0, 0
    b.lt .Lproc_nonblock_ret
    orr x2, x0, 2048
    mov x0, x19
    mov x1, 4
    mov x8, 25
    svc 0
.Lproc_nonblock_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret
// .Lproc_kill_group: x0=pid; SIGKILL the group and pid
.Lproc_kill_group:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    neg x0, x19
    mov x1, 9
    mov x8, 129
    svc 0
    mov x0, x19
    mov x1, 9
    mov x8, 129
    svc 0
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret
// .Lproc_decode_status: x0=frame; status +96,
// exit_code +80, signal +88.
.Lproc_decode_status:
    ldr x9, [x0, 96]
    and x10, x9, 127
    cbnz x10, .Lproc_decode_signal
    lsr x9, x9, 8
    and x9, x9, 255
    str x9, [x0, 80]
    str xzr, [x0, 88]
    ret
.Lproc_decode_signal:
    cmp x10, 127
    b.eq .Lproc_decode_stopped
    str x10, [x0, 88]
    mov x9, -1
    str x9, [x0, 80]
    ret
.Lproc_decode_stopped:
    str xzr, [x0, 88]
    mov x9, -1
    str x9, [x0, 80]
    ret
// .Lproc_append: x0=&{buf,len,cap}, x1=src, x2=n
// -> x0=0, or 27 when the stream would pass 128 MiB
.Lproc_append:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    stp x19, x20, [sp, 16]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    ldr x9, [x19, 8]
    add x9, x9, x21
    movz x10, 2048, lsl 16
    cmp x9, x10
    b.hi .Lproc_append_over
.Lproc_append_grow:
    ldr x9, [x19, 8]
    add x9, x9, x21
    ldr x10, [x19, 16]
    cmp x9, x10
    b.ls .Lproc_append_copy
    ldr x0, [x19]
    lsl x1, x10, 1
    str x1, [x19, 16]
    bl yev_rt_realloc
    str x0, [x19]
    b .Lproc_append_grow
.Lproc_append_copy:
    ldr x0, [x19]
    ldr x9, [x19, 8]
    add x0, x0, x9
    mov x1, x20
    mov x2, x21
    bl memcpy
    ldr x9, [x19, 8]
    add x9, x9, x21
    str x9, [x19, 8]
    mov x0, 0
    b .Lproc_append_ret
.Lproc_append_over:
    mov x0, 27
.Lproc_append_ret:
    ldp x19, x20, [sp, 16]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret
// .Lproc_itoa: x0=value, x1=buf(32) -> x0=len
.Lproc_itoa:
    mov x10, 0
    cmp x0, 0
    b.ge .Lproc_itoa_digits
    mov w9, 45
    strb w9, [x1]
    add x10, x10, 1
    neg x0, x0
.Lproc_itoa_digits:
    add x11, x1, 16
    mov x12, 0
    mov x13, 10
.Lproc_itoa_loop:
    udiv x14, x0, x13
    msub x15, x14, x13, x0
    add w15, w15, 48
    strb w15, [x11, x12]
    add x12, x12, 1
    mov x0, x14
    cbnz x0, .Lproc_itoa_loop
.Lproc_itoa_copy:
    cbz x12, .Lproc_itoa_done
    sub x12, x12, 1
    ldrb w9, [x11, x12]
    strb w9, [x1, x10]
    add x10, x10, 1
    b .Lproc_itoa_copy
.Lproc_itoa_done:
    mov x0, x10
    ret

    .globl yev_rt_io_watch_open
yev_rt_io_watch_open:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x9, 524288
    add x0, x9, 2048
    bl inotify_init1
    cmp x0, 0
    b.lt .La64_io_wo_err
    mov x20, x0
    ldr x1, [x19]
    mov x2, 4046
    bl inotify_add_watch
    cmp x0, 0
    b.ge .La64_io_wo_ok
    bl yev_io_errno
    str x0, [sp, 32]
    mov x0, x20
    bl close
    ldr x0, [sp, 32]
    neg x0, x0
    b .La64_io_wo_ret
.La64_io_wo_ok:
    mov x0, x20
    b .La64_io_wo_ret
.La64_io_wo_err:
    bl yev_io_errno
    neg x0, x0
.La64_io_wo_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret

# io_watch_close: x0=handle -> Bool.
    .globl yev_rt_io_watch_close
yev_rt_io_watch_close:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64_io_wc_no
    bl close
    cmp w0, 0
    cset x0, eq
    ldp x29, x30, [sp], 16
    ret
.La64_io_wc_no:
    mov x0, 0
    ldp x29, x30, [sp], 16
    ret

# io_watch_next: x0=handle, x1=timeout_ms -> String
# ("" timeout, "E<errno>", else "<mask> <len> <name>\n" records).
    .globl yev_rt_io_watch_next
yev_rt_io_watch_next:
    stp x29, x30, [sp, -96]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    mov x19, x0
    mov x20, x1
    cmp x19, 0
    b.lt .La64_io_wn_einval
    str w19, [sp, 64]
    mov w9, 1
    str w9, [sp, 68]
    add x0, sp, 64
    mov x1, 1
    mov x2, x20
    bl poll
    cmp x0, 0
    b.eq .La64_io_wn_empty
    b.lt .La64_io_wn_poll_err
    mov x0, 65536
    bl yev_rt_alloc_zero
    cbz x0, .La64_io_oom
    mov x21, x0
.La64_io_wn_read:
    mov x0, x19
    mov x1, x21
    mov x2, 65536
    bl read
    cmp x0, 0
    b.gt .La64_io_wn_events
    b.eq .La64_io_wn_empty
    bl yev_io_errno
    cmp x0, 4
    b.eq .La64_io_wn_read
    cmp x0, 11
    b.eq .La64_io_wn_empty
    b .La64_io_wn_err_str
.La64_io_wn_poll_err:
    bl yev_io_errno
    cmp x0, 4
    b.eq .La64_io_wn_empty
    b .La64_io_wn_err_str
.La64_io_wn_events:
    mov x22, x0
    mov x23, 0
    adrp x0, .La64_io_empty
    add x0, x0, :lo12:.La64_io_empty
    mov x1, 0
    bl yev_rt_string_from
    str x0, [sp, 56]
.La64_io_wn_event:
    add x9, x23, 16
    cmp x9, x22
    b.hi .La64_io_wn_done
    add x9, x21, x23
    ldr w10, [x9, 4]
    str x10, [sp, 72]
    ldr w10, [x9, 12]
    add x11, x9, 16
    str x11, [sp, 80]
    mov x12, 0
.La64_io_wn_namelen:
    cmp x12, x10
    b.hs .La64_io_wn_have_len
    ldrb w13, [x11, x12]
    cbz w13, .La64_io_wn_have_len
    add x12, x12, 1
    b .La64_io_wn_namelen
.La64_io_wn_have_len:
    str x12, [sp, 88]
    add x23, x23, x10
    add x23, x23, 16
    ldr x0, [sp, 72]
    bl yev_rt_int_to_string
    mov x1, x0
    ldr x0, [sp, 56]
    bl yev_rt_string_concat
    str x0, [sp, 56]
    adrp x0, .La64_io_space
    add x0, x0, :lo12:.La64_io_space
    mov x1, 1
    bl yev_rt_string_from
    mov x1, x0
    ldr x0, [sp, 56]
    bl yev_rt_string_concat
    str x0, [sp, 56]
    ldr x0, [sp, 88]
    bl yev_rt_int_to_string
    mov x1, x0
    ldr x0, [sp, 56]
    bl yev_rt_string_concat
    str x0, [sp, 56]
    adrp x0, .La64_io_space
    add x0, x0, :lo12:.La64_io_space
    mov x1, 1
    bl yev_rt_string_from
    mov x1, x0
    ldr x0, [sp, 56]
    bl yev_rt_string_concat
    str x0, [sp, 56]
    ldr x0, [sp, 80]
    ldr x1, [sp, 88]
    bl yev_rt_string_from
    mov x1, x0
    ldr x0, [sp, 56]
    bl yev_rt_string_concat
    str x0, [sp, 56]
    adrp x0, .La64_io_nl
    add x0, x0, :lo12:.La64_io_nl
    mov x1, 1
    bl yev_rt_string_from
    mov x1, x0
    ldr x0, [sp, 56]
    bl yev_rt_string_concat
    str x0, [sp, 56]
    b .La64_io_wn_event
.La64_io_wn_done:
    ldr x0, [sp, 56]
    b .La64_io_wn_ret
.La64_io_wn_empty:
    adrp x0, .La64_io_empty
    add x0, x0, :lo12:.La64_io_empty
    mov x1, 0
    bl yev_rt_string_from
    b .La64_io_wn_ret
.La64_io_wn_einval:
    mov x0, 22
.La64_io_wn_err_str:
    str x0, [sp, 56]
    adrp x0, .La64_io_e
    add x0, x0, :lo12:.La64_io_e
    mov x1, 1
    bl yev_rt_string_from
    str x0, [sp, 64]
    ldr x0, [sp, 56]
    bl yev_rt_int_to_string
    mov x1, x0
    ldr x0, [sp, 64]
    bl yev_rt_string_concat
.La64_io_wn_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldp x29, x30, [sp], 96
    ret

    .section .rodata
.La64_io_empty: .asciz ""
.La64_io_space: .asciz " "
.La64_io_nl: .asciz "\n"
.La64_io_e: .asciz "E"
    .text

# ---- SIMD lane pairs (optimizer vectorisation, spec 16.3) ----
    .globl yev_rt_simd_add_i64x2
yev_rt_simd_add_i64x2:
    ldr q0, [x1]
    ldr q1, [x2]
    add v0.2d, v0.2d, v1.2d
    str q0, [x0]
    ret
    .globl yev_rt_simd_sub_i64x2
yev_rt_simd_sub_i64x2:
    ldr q0, [x1]
    ldr q1, [x2]
    sub v0.2d, v0.2d, v1.2d
    str q0, [x0]
    ret
    .globl yev_rt_simd_add_f64x2
yev_rt_simd_add_f64x2:
    ldr q0, [x1]
    ldr q1, [x2]
    fadd v0.2d, v0.2d, v1.2d
    str q0, [x0]
    ret
    .globl yev_rt_simd_sub_f64x2
yev_rt_simd_sub_f64x2:
    ldr q0, [x1]
    ldr q1, [x2]
    fsub v0.2d, v0.2d, v1.2d
    str q0, [x0]
    ret
    .globl yev_rt_simd_mul_f64x2
yev_rt_simd_mul_f64x2:
    ldr q0, [x1]
    ldr q1, [x2]
    fmul v0.2d, v0.2d, v1.2d
    str q0, [x0]
    ret
# ---- sanitizer pointer check (--mode=sanitized) ----
    .globl yev_rt_sanitize_ptr
yev_rt_sanitize_ptr:
    cbz x0, .Lsan_fail
    tst x0, 7
    b.ne .Lsan_fail
    ret
.Lsan_fail:
    adrp x0, .Lmsg_sanitize
    add x0, x0, :lo12:.Lmsg_sanitize
    b yev_rt_die_fatal
    .section .rodata
.Lmsg_sanitize: .asciz "sanitizer: null or misaligned box pointer"
    .text

# ---- closure26-d: ECN marking on a live UDP socket ----
    .globl yev_rt_udp_set_ecn
yev_rt_udp_set_ecn:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    cmp x19, 0
    b.lt .La26_se_fail
    cmp x20, 0
    b.lt .La26_se_fail
    cmp x20, 255
    b.gt .La26_se_fail
    mov x0, x19
    bl yev_a64_sock_family
    cmp x0, 2
    b.eq .La26_se_v4
    cmp x0, 10
    b.eq .La26_se_v6
    b .La26_se_fail
.La26_se_v4:
    mov x0, x19
    mov x1, 0
    mov x2, 1
    mov x3, x20
    bl yev_a64_set_opt
    b .La26_se_ret
.La26_se_v6:
    mov x0, x19
    mov x1, 0
    mov x2, 1
    mov x3, x20
    bl yev_a64_set_opt
    mov x0, x19
    mov x1, 41
    mov x2, 67
    mov x3, x20
    bl yev_a64_set_opt
    b .La26_se_ret
.La26_se_fail:
    mov x0, 0
.La26_se_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret
    .globl yev_rt_udp_get_ecn
yev_rt_udp_get_ecn:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    cmp x19, 0
    b.lt .La26_ge_fail
    mov x0, x19
    bl yev_a64_sock_family
    cmp x0, 2
    b.eq .La26_ge_v4
    cmp x0, 10
    b.eq .La26_ge_v6
    b .La26_ge_fail
.La26_ge_v4:
    mov x0, x19
    mov x1, 0
    mov x2, 1
    bl yev_a64_get_opt
    b .La26_ge_ret
.La26_ge_v6:
    mov x0, x19
    mov x1, 41
    mov x2, 67
    bl yev_a64_get_opt
    b .La26_ge_ret
.La26_ge_fail:
    mov x0, -1
.La26_ge_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret
    .globl yev_rt_udp_set_recv_ecn
yev_rt_udp_set_recv_ecn:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    and x20, x1, 1
    cmp x19, 0
    b.lt .La26_sre_fail
    mov x0, x19
    bl yev_a64_sock_family
    cmp x0, 2
    b.eq .La26_sre_v4
    cmp x0, 10
    b.eq .La26_sre_v6
    b .La26_sre_fail
.La26_sre_v4:
    mov x0, x19
    mov x1, 0
    mov x2, 13
    mov x3, x20
    bl yev_a64_set_opt
    b .La26_sre_ret
.La26_sre_v6:
    mov x0, x19
    mov x1, 0
    mov x2, 13
    mov x3, x20
    bl yev_a64_set_opt
    mov x0, x19
    mov x1, 41
    mov x2, 66
    mov x3, x20
    bl yev_a64_set_opt
    b .La26_sre_ret
.La26_sre_fail:
    mov x0, 0
.La26_sre_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret
    .globl yev_rt_udp_last_recv_ecn
yev_rt_udp_last_recv_ecn:
    adrp x0, yev26_last_recv_ecn
    ldr x0, [x0, :lo12:yev26_last_recv_ecn]
    sub x0, x0, 1
    ret
# udp_recv_from_ecn: recvmsg with control buffer.
    .globl yev_rt_udp_recv_from_ecn
yev_rt_udp_recv_from_ecn:
    stp x29, x30, [sp, -320]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    mov x19, x0
    cmp x19, 0
    b.lt .La26_re_empty
    mov x0, 65536
    bl yev_rt_alloc_zero
    cbz x0, .La26_re_empty
    mov x20, x0
.La26_re_again:
    add x0, sp, 160
    str x0, [sp, 64]
    mov x0, 28
    str w0, [sp, 72]
    add x0, sp, 192
    str x0, [sp, 80]
    mov x0, 1
    str x0, [sp, 88]
    add x0, sp, 224
    str x0, [sp, 96]
    mov x0, 64
    str x0, [sp, 104]
    str wzr, [sp, 112]
    str x20, [sp, 192]
    mov x0, 65536
    str x0, [sp, 200]
    mov x0, x19
    add x1, sp, 64
    mov x2, 0
    bl recvmsg
    cmp x0, 0
    b.ge .La26_re_got
    bl yev_a64_record_errno
    cmp x0, 4
    b.eq .La26_re_again
    mov x0, x20
    bl yev_rt_free
    b .La26_re_empty
.La26_re_got:
    mov x21, x0
    adrp x0, yev26_last_recv_ecn
    str xzr, [x0, :lo12:yev26_last_recv_ecn]
    ldr x22, [sp, 104]
    add x23, sp, 224
.La26_re_cmsg:
    cmp x22, 16
    b.lt .La26_re_peer
    ldr x0, [x23]
    cmp x0, 16
    b.lt .La26_re_peer
    cmp x0, x22
    b.gt .La26_re_peer
    ldr w1, [x23, 8]
    ldr w2, [x23, 12]
    cmp w1, 0
    b.ne .La26_re_cmsg_v6
    cmp w2, 1
    b.ne .La26_re_cmsg_next
    b .La26_re_cmsg_hit
.La26_re_cmsg_v6:
    cmp w1, 41
    b.ne .La26_re_cmsg_next
    cmp w2, 67
    b.ne .La26_re_cmsg_next
.La26_re_cmsg_hit:
    cmp x0, 17
    b.lt .La26_re_cmsg_next
    ldr w1, [x23, 16]
    and x1, x1, 3
    add x1, x1, 1
    adrp x0, yev26_last_recv_ecn
    str x1, [x0, :lo12:yev26_last_recv_ecn]
.La26_re_cmsg_next:
    ldr x0, [x23]
    add x0, x0, 7
    and x0, x0, -8
    add x23, x23, x0
    sub x22, x22, x0
    b .La26_re_cmsg
.La26_re_peer:
    mov x0, x19
    add x1, sp, 160
    bl yev_a64_peer_record
    mov x0, x20
    mov x1, x21
    bl yev_rt_string_from
    mov x21, x0
    mov x0, x20
    bl yev_rt_free
    mov x0, x21
    b .La26_re_ret
.La26_re_empty:
    bl yev_w11_empty_string
.La26_re_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldp x29, x30, [sp], 320
    ret
    .section .bss
    .align 3
yev26_last_recv_ecn: .zero 8
    .text


// ---- closure69-b: process execution (io_process_run)
# Reconciliation: local labels in this block are .Lioproc_* so
# they cannot collide with proc_run's .Lproc_* labels above. ----
// AArch64 twin of the x86-64 block in yev_rt_syscall.s /
// yev_rt.s: same frame layout, same flags, same header
// encoding, same caps and kill semantics (see there for
// the full contract). Implemented over libc calls that
// exist in bionic since API 21 (fork, execve, pipe2,
// poll, waitpid, kill, setsid, dup2, chdir, prctl,
// sigaction, sigprocmask, fcntl) -- no glibc-only
// symbols. Between fork and exec the child calls only
// async-signal-safe libc wrappers and allocates nothing.

yev_a64_proc_now_ms:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    mov x0, 1
    add x1, sp, 16
    bl clock_gettime
    ldr x9, [sp, 16]
    mov x10, 1000
    mul x9, x9, x10
    ldr x10, [sp, 24]
    movz x11, 0x4240
    movk x11, 0xf, lsl 16
    udiv x10, x10, x11
    add x0, x9, x10
    ldp x29, x30, [sp], 32
    ret

// fmt_int: x0 = buf, x1 = signed value -> x0 = length
yev_a64_proc_fmt_int:
    mov x8, 0
    cmp x1, 0
    b.ge .La64_proc_fi_digits
    mov w9, 45
    strb w9, [x0]
    mov x8, 1
    neg x1, x1
.La64_proc_fi_digits:
    sub sp, sp, 32
    mov x10, 0
    mov x11, x1
    mov x12, 10
.La64_proc_fi_loop:
    udiv x13, x11, x12
    msub x14, x13, x12, x11
    add x14, x14, 48
    strb w14, [sp, x10]
    add x10, x10, 1
    mov x11, x13
    cbnz x11, .La64_proc_fi_loop
.La64_proc_fi_copy:
    cbz x10, .La64_proc_fi_done
    sub x10, x10, 1
    ldrb w14, [sp, x10]
    strb w14, [x0, x8]
    add x8, x8, 1
    b .La64_proc_fi_copy
.La64_proc_fi_done:
    add sp, sp, 32
    mov x0, x8
    ret

// copy_cstr: x0 = &String, x1 = max -> x0 = copy or 0,
// x1 = length. String layout {ptr, len, cap}.
yev_a64_proc_copy_cstr:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    ldr x19, [x0]
    ldr x20, [x0, 8]
    cmp x20, x1
    b.hi .La64_proc_cc_bad
    add x0, x20, 1
    bl yev_rt_alloc_zero
    mov x21, x0
    mov x9, 0
.La64_proc_cc_loop:
    cmp x9, x20
    b.hs .La64_proc_cc_done
    ldrb w10, [x19, x9]
    cbz w10, .La64_proc_cc_bad_free
    strb w10, [x21, x9]
    add x9, x9, 1
    b .La64_proc_cc_loop
.La64_proc_cc_done:
    mov x0, x21
    mov x1, x20
    b .La64_proc_cc_ret
.La64_proc_cc_bad_free:
    mov x0, x21
    bl yev_rt_free
.La64_proc_cc_bad:
    mov x0, 0
    mov x1, 0
.La64_proc_cc_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

yev_a64_proc_close:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64_proc_cl_ret
    bl close
.La64_proc_cl_ret:
    ldp x29, x30, [sp], 16
    ret

// ensure_gt2: x0 = fd -> x0 = fd above 2 or -errno
yev_a64_proc_ensure_gt2:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    cmp x0, 2
    b.hi .La64_proc_eg_ret
    mov x19, x0
    mov x1, 1030
    mov x2, 3
    bl fcntl
    sxtw x0, w0
    cmp x0, 0
    b.ge .La64_proc_eg_duped
    bl yev_io_errno
    neg x0, x0
    b .La64_proc_eg_ret
.La64_proc_eg_duped:
    str x0, [sp, 24]
    mov x0, x19
    bl close
    ldr x0, [sp, 24]
.La64_proc_eg_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

yev_a64_proc_set_nonblock:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    mov x1, 3
    mov x2, 0
    bl fcntl
    cmp w0, 0
    b.lt .La64_proc_sn_ret
    orr x2, x0, 2048
    mov x0, x19
    mov x1, 4
    bl fcntl
.La64_proc_sn_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

// make_pipe: x0 = frame, x1 = read-slot offset ->
// x0 = 0 or errno
yev_a64_proc_make_pipe:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    add x0, x19, 544
    mov x1, 524288
    bl pipe2
    cmp w0, 0
    b.lt .La64_proc_mp_errno
    ldr w9, [x19, 544]
    str x9, [x19, x20]
    ldr w9, [x19, 548]
    add x10, x20, 8
    str x9, [x19, x10]
    ldr x0, [x19, x20]
    bl yev_a64_proc_ensure_gt2
    cmp x0, 0
    b.lt .La64_proc_mp_neg
    str x0, [x19, x20]
    add x10, x20, 8
    ldr x0, [x19, x10]
    bl yev_a64_proc_ensure_gt2
    cmp x0, 0
    b.lt .La64_proc_mp_neg
    add x10, x20, 8
    str x0, [x19, x10]
    mov x0, 0
    b .La64_proc_mp_ret
.La64_proc_mp_errno:
    bl yev_io_errno
    b .La64_proc_mp_ret
.La64_proc_mp_neg:
    neg x0, x0
.La64_proc_mp_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret

// env_name_eq: x0/x1 = "NAME=..." -> x0 = 1 on match
yev_a64_proc_env_name_eq:
    mov x9, 0
.La64_proc_en_loop:
    ldrb w10, [x0, x9]
    ldrb w11, [x1, x9]
    cmp w10, 61
    b.eq .La64_proc_en_a_end
    cmp w11, 61
    b.eq .La64_proc_en_no
    cmp w10, w11
    b.ne .La64_proc_en_no
    cbz w10, .La64_proc_en_no
    add x9, x9, 1
    b .La64_proc_en_loop
.La64_proc_en_a_end:
    cmp w11, 61
    b.ne .La64_proc_en_no
    mov x0, 1
    ret
.La64_proc_en_no:
    mov x0, 0
    ret

// kill_group: x0 = frame, x1 = signal (see x86 notes)
yev_a64_proc_kill_group:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    ldr x0, [x19, 184]
    neg x0, x0
    mov x1, x20
    bl kill
    ldr x9, [x19, 328]
    cbnz x9, .La64_proc_kg_ret
    ldr x0, [x19, 184]
    mov x1, x20
    bl kill
.La64_proc_kg_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 32
    ret

yev_a64_proc_enum:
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

    .globl yev_rt_io_process_run
yev_rt_io_process_run:
    sub sp, sp, 704
    str x29, [sp, 640]
    str x30, [sp, 648]
    add x29, sp, 640
    str x19, [sp, 656]
    str x20, [sp, 664]
    str x21, [sp, 672]
    str x22, [sp, 680]
    str x23, [sp, 688]
    mov x19, sp
    // zero frame, store inputs (x0..x7)
    mov x9, 0
.La64_proc_zero:
    str xzr, [x19, x9]
    add x9, x9, 8
    cmp x9, 640
    b.lt .La64_proc_zero
    str x0, [x19]
    str x1, [x19, 8]
    str x2, [x19, 16]
    str x3, [x19, 24]
    str x4, [x19, 32]
    str x5, [x19, 40]
    str x6, [x19, 48]
    str x7, [x19, 56]
    mov x9, -1
    str x9, [x19, 200]
    add x9, x19, 112
    mov x10, 9
.La64_proc_init_fds:
    mov x11, -1
    str x11, [x9]
    add x9, x9, 8
    sub x10, x10, 1
    cbnz x10, .La64_proc_init_fds
    // validate scalars
    ldr x9, [x19, 56]
    tst x9, -64
    b.ne .La64_proc_einval
    and x9, x9, 12
    cmp x9, 12
    b.eq .La64_proc_einval
    ldr x9, [x19, 40]
    cmp x9, 0
    b.lt .La64_proc_einval
    mov x10, 2147483647
    cmp x9, x10
    b.hi .La64_proc_einval
    ldr x9, [x19, 48]
    cmp x9, 0
    b.lt .La64_proc_einval
    mov x10, 67108864
    cmp x9, x10
    b.hi .La64_proc_einval
    cbnz x9, .La64_proc_max_ok
    mov x9, 16777216
    str x9, [x19, 48]
.La64_proc_max_ok:
    // program
    ldr x0, [x19]
    mov x1, 4096
    bl yev_a64_proc_copy_cstr
    cbz x0, .La64_proc_einval
    cbz x1, .La64_proc_einval
    str x0, [x19, 64]
    str x1, [x19, 360]
    // argv
    ldr x9, [x19, 8]
    ldr x9, [x9, 8]
    cmp x9, 1024
    b.hi .La64_proc_e2big
    str x9, [x19, 616]
    lsl x0, x9, 3
    add x0, x0, 16
    bl yev_rt_alloc_zero
    str x0, [x19, 72]
    ldr x9, [x19, 64]
    str x9, [x0]
    str xzr, [x19, 368]
.La64_proc_argv_loop:
    ldr x9, [x19, 368]
    ldr x10, [x19, 616]
    cmp x9, x10
    b.hs .La64_proc_argv_done
    ldr x11, [x19, 8]
    ldr x11, [x11]
    ldr x0, [x11, x9, lsl 3]
    mov x1, 131072
    bl yev_a64_proc_copy_cstr
    cbz x0, .La64_proc_einval
    ldr x9, [x19, 360]
    add x9, x9, x1
    str x9, [x19, 360]
    mov x10, 1048576
    cmp x9, x10
    b.hi .La64_proc_e2big
    ldr x9, [x19, 368]
    ldr x10, [x19, 72]
    add x11, x9, 1
    str x0, [x10, x11, lsl 3]
    add x9, x9, 1
    str x9, [x19, 368]
    b .La64_proc_argv_loop
.La64_proc_argv_done:
    // env overlay
    ldr x9, [x19, 24]
    ldr x9, [x9, 8]
    cmp x9, 1024
    b.hi .La64_proc_e2big
    str x9, [x19, 608]
    lsl x0, x9, 3
    add x0, x0, 8
    bl yev_rt_alloc_zero
    str x0, [x19, 600]
    str xzr, [x19, 368]
.La64_proc_env_loop:
    ldr x9, [x19, 368]
    ldr x10, [x19, 608]
    cmp x9, x10
    b.hs .La64_proc_env_done
    ldr x11, [x19, 24]
    ldr x11, [x11]
    ldr x0, [x11, x9, lsl 3]
    mov x1, 131072
    bl yev_a64_proc_copy_cstr
    cbz x0, .La64_proc_einval
    mov x9, 0
.La64_proc_env_scan:
    cmp x9, x1
    b.hs .La64_proc_einval
    ldrb w10, [x0, x9]
    cmp w10, 61
    b.eq .La64_proc_env_name_ok
    add x9, x9, 1
    b .La64_proc_env_scan
.La64_proc_env_name_ok:
    cbz x9, .La64_proc_einval
    ldr x9, [x19, 360]
    add x9, x9, x1
    str x9, [x19, 360]
    mov x10, 1048576
    cmp x9, x10
    b.hi .La64_proc_e2big
    ldr x9, [x19, 368]
    ldr x10, [x19, 600]
    str x0, [x10, x9, lsl 3]
    add x9, x9, 1
    str x9, [x19, 368]
    b .La64_proc_env_loop
.La64_proc_env_done:
    ldr x9, [x19, 56]
    tst x9, 16
    b.ne .La64_proc_env_replace
    adrp x9, yev_argv
    add x9, x9, :lo12:yev_argv
    ldr x20, [x9]
    cbz x20, .La64_proc_env_replace
    adrp x9, yev_argc
    add x9, x9, :lo12:yev_argc
    ldr x10, [x9]
    add x10, x10, 1
    add x20, x20, x10, lsl 3
    mov x21, 0
.La64_proc_env_count:
    cmp x21, 8192
    b.hs .La64_proc_env_counted
    ldr x9, [x20, x21, lsl 3]
    cbz x9, .La64_proc_env_counted
    add x21, x21, 1
    b .La64_proc_env_count
.La64_proc_env_counted:
    ldr x9, [x19, 608]
    add x0, x21, x9
    lsl x0, x0, 3
    add x0, x0, 8
    bl yev_rt_alloc_zero
    str x0, [x19, 80]
    str xzr, [x19, 368]
    str xzr, [x19, 376]
.La64_proc_env_inh_loop:
    ldr x9, [x19, 368]
    cmp x9, x21
    b.hs .La64_proc_env_append
    ldr x22, [x20, x9, lsl 3]
    mov x23, 0
.La64_proc_env_skip_scan:
    ldr x9, [x19, 608]
    cmp x23, x9
    b.hs .La64_proc_env_keep
    ldr x10, [x19, 600]
    ldr x1, [x10, x23, lsl 3]
    mov x0, x22
    bl yev_a64_proc_env_name_eq
    cbnz x0, .La64_proc_env_skip
    add x23, x23, 1
    b .La64_proc_env_skip_scan
.La64_proc_env_keep:
    ldr x9, [x19, 376]
    ldr x10, [x19, 80]
    str x22, [x10, x9, lsl 3]
    add x9, x9, 1
    str x9, [x19, 376]
.La64_proc_env_skip:
    ldr x9, [x19, 368]
    add x9, x9, 1
    str x9, [x19, 368]
    b .La64_proc_env_inh_loop
.La64_proc_env_append:
    str xzr, [x19, 368]
.La64_proc_env_app_loop:
    ldr x9, [x19, 368]
    ldr x10, [x19, 608]
    cmp x9, x10
    b.hs .La64_proc_env_built
    ldr x11, [x19, 600]
    ldr x11, [x11, x9, lsl 3]
    ldr x9, [x19, 376]
    ldr x10, [x19, 80]
    str x11, [x10, x9, lsl 3]
    add x9, x9, 1
    str x9, [x19, 376]
    ldr x9, [x19, 368]
    add x9, x9, 1
    str x9, [x19, 368]
    b .La64_proc_env_app_loop
.La64_proc_env_replace:
    ldr x9, [x19, 600]
    str x9, [x19, 80]
.La64_proc_env_built:
    // cwd
    ldr x9, [x19, 56]
    tst x9, 32
    b.eq .La64_proc_cwd_done
    ldr x0, [x19, 32]
    mov x1, 4096
    bl yev_a64_proc_copy_cstr
    cbz x0, .La64_proc_einval
    cbz x1, .La64_proc_einval
    str x0, [x19, 104]
.La64_proc_cwd_done:
    // stdin payload
    ldr x9, [x19, 56]
    tst x9, 4
    b.eq .La64_proc_stdin_done
    ldr x9, [x19, 16]
    ldr x10, [x9]
    ldr x11, [x9, 8]
    mov x12, 67108864
    cmp x11, x12
    b.hi .La64_proc_e2big
    str x10, [x19, 88]
    str x11, [x19, 96]
.La64_proc_stdin_done:
    // pipes
    mov x0, x19
    mov x1, 160
    bl yev_a64_proc_make_pipe
    cbnz x0, .La64_proc_fail_errno
    ldr x9, [x19, 56]
    tst x9, 4
    b.eq .La64_proc_pipe_out
    mov x0, x19
    mov x1, 112
    bl yev_a64_proc_make_pipe
    cbnz x0, .La64_proc_fail_errno
.La64_proc_pipe_out:
    ldr x9, [x19, 56]
    tst x9, 1
    b.eq .La64_proc_pipe_err
    mov x0, x19
    mov x1, 128
    bl yev_a64_proc_make_pipe
    cbnz x0, .La64_proc_fail_errno
.La64_proc_pipe_err:
    ldr x9, [x19, 56]
    tst x9, 2
    b.eq .La64_proc_pipe_done
    mov x0, x19
    mov x1, 144
    bl yev_a64_proc_make_pipe
    cbnz x0, .La64_proc_fail_errno
.La64_proc_pipe_done:
    ldr x9, [x19, 56]
    tst x9, 8
    b.eq .La64_proc_null_done
    adrp x0, .La64_proc_devnull
    add x0, x0, :lo12:.La64_proc_devnull
    mov x1, 524288
    mov x2, 0
    bl open
    sxtw x0, w0
    cmp x0, 0
    b.lt .La64_proc_fail_libc
    bl yev_a64_proc_ensure_gt2
    cmp x0, 0
    b.lt .La64_proc_fail_neg
    str x0, [x19, 176]
.La64_proc_null_done:
    ldr x0, [x19, 160]
    bl yev_a64_proc_set_nonblock
    ldr x0, [x19, 120]
    cmp x0, 0
    b.lt .La64_proc_nb_out
    bl yev_a64_proc_set_nonblock
.La64_proc_nb_out:
    ldr x0, [x19, 128]
    cmp x0, 0
    b.lt .La64_proc_nb_err
    bl yev_a64_proc_set_nonblock
.La64_proc_nb_err:
    ldr x0, [x19, 144]
    cmp x0, 0
    b.lt .La64_proc_nb_done
    bl yev_a64_proc_set_nonblock
.La64_proc_nb_done:
    bl getpid
    sxtw x0, w0
    str x0, [x19, 192]
    ldr x9, [x19, 40]
    cbz x9, .La64_proc_fork
    bl yev_a64_proc_now_ms
    ldr x9, [x19, 40]
    add x0, x0, x9
    str x0, [x19, 304]
.La64_proc_fork:
    // flush buffered stdio so an inheriting child
    // cannot overtake parent output (as x86 libc)
    mov x0, 0
    bl fflush
    bl fork
    sxtw x0, w0
    cmp x0, 0
    b.lt .La64_proc_fail_libc
    cbz x0, .La64_proc_child
    str x0, [x19, 184]
    // parent: close child ends
    mov x20, 112
    bl .La64_proc_close_slot
    mov x20, 136
    bl .La64_proc_close_slot
    mov x20, 152
    bl .La64_proc_close_slot
    mov x20, 168
    bl .La64_proc_close_slot
    mov x20, 176
    bl .La64_proc_close_slot
    ldr x9, [x19, 96]
    cbnz x9, .La64_proc_loop
    mov x20, 120
    bl .La64_proc_close_slot
.La64_proc_loop:
    ldr x9, [x19, 328]
    cbz x9, .La64_proc_poll
    ldr x9, [x19, 240]
    cbnz x9, .La64_proc_finish
    ldr x9, [x19, 160]
    cmp x9, 0
    b.ge .La64_proc_poll
    ldr x9, [x19, 128]
    cmp x9, 0
    b.ge .La64_proc_poll
    ldr x9, [x19, 144]
    cmp x9, 0
    b.ge .La64_proc_poll
    ldr x9, [x19, 120]
    cmp x9, 0
    b.ge .La64_proc_poll
    b .La64_proc_finish
.La64_proc_poll:
    bl yev_a64_proc_now_ms
    str x0, [x19, 592]
    mov x9, 100
    str x9, [x19, 584]
    ldr x9, [x19, 320]
    cbnz x9, .La64_proc_poll_grace
    ldr x9, [x19, 304]
    cbz x9, .La64_proc_poll_build
    ldr x10, [x19, 592]
    sub x9, x9, x10
    b .La64_proc_poll_clamp
.La64_proc_poll_grace:
    ldr x9, [x19, 312]
    ldr x10, [x19, 592]
    sub x9, x9, x10
.La64_proc_poll_clamp:
    cmp x9, 0
    b.ge .La64_proc_poll_clamp2
    mov x9, 0
.La64_proc_poll_clamp2:
    cmp x9, 100
    b.hs .La64_proc_poll_build
    str x9, [x19, 584]
.La64_proc_poll_build:
    ldr x9, [x19, 160]
    str w9, [x19, 384]
    mov w9, 1
    strh w9, [x19, 388]
    strh wzr, [x19, 390]
    ldr x9, [x19, 128]
    str w9, [x19, 392]
    mov w9, 1
    strh w9, [x19, 396]
    strh wzr, [x19, 398]
    ldr x9, [x19, 144]
    str w9, [x19, 400]
    mov w9, 1
    strh w9, [x19, 404]
    strh wzr, [x19, 406]
    ldr x9, [x19, 120]
    str w9, [x19, 408]
    mov w9, 4
    strh w9, [x19, 412]
    strh wzr, [x19, 414]
    add x0, x19, 384
    mov x1, 4
    ldr x2, [x19, 584]
    bl poll
    // exec-error pipe
    ldr x9, [x19, 160]
    cmp x9, 0
    b.lt .La64_proc_read_out
    ldrh w9, [x19, 390]
    cbz w9, .La64_proc_read_out
.La64_proc_exec_read:
    ldr x0, [x19, 160]
    add x1, x19, 352
    ldr x9, [x19, 344]
    add x1, x1, x9
    mov x2, 4
    sub x2, x2, x9
    bl read
    cmp x0, 0
    b.gt .La64_proc_exec_got
    b.eq .La64_proc_exec_eof
    bl yev_io_errno
    cmp x0, 4
    b.eq .La64_proc_exec_read
    cmp x0, 11
    b.eq .La64_proc_read_out
.La64_proc_exec_eof:
    mov x20, 160
    bl .La64_proc_close_slot
    mov x9, 1
    str x9, [x19, 336]
    ldr x9, [x19, 344]
    cbz x9, .La64_proc_read_out
    cmp x9, 4
    b.hs .La64_proc_read_out
    mov x9, 5
    str x9, [x19, 240]
    b .La64_proc_read_out
.La64_proc_exec_got:
    ldr x9, [x19, 344]
    add x9, x9, x0
    str x9, [x19, 344]
    cmp x9, 4
    b.lt .La64_proc_exec_read
    ldr w9, [x19, 352]
    str x9, [x19, 240]
    mov x20, 160
    bl .La64_proc_close_slot
    mov x9, 1
    str x9, [x19, 336]
.La64_proc_read_out:
    ldr x9, [x19, 128]
    cmp x9, 0
    b.lt .La64_proc_read_err
    ldrh w9, [x19, 398]
    cbz w9, .La64_proc_read_err
    mov x0, x19
    mov x1, 0
    bl yev_a64_proc_read_stream
.La64_proc_read_err:
    ldr x9, [x19, 144]
    cmp x9, 0
    b.lt .La64_proc_write_in
    ldrh w9, [x19, 406]
    cbz w9, .La64_proc_write_in
    mov x0, x19
    mov x1, 1
    bl yev_a64_proc_read_stream
.La64_proc_write_in:
    ldr x9, [x19, 120]
    cmp x9, 0
    b.lt .La64_proc_reap
    ldrh w9, [x19, 414]
    cbz w9, .La64_proc_reap
.La64_proc_write_loop:
    ldr x9, [x19, 96]
    ldr x10, [x19, 296]
    sub x9, x9, x10
    cbz x9, .La64_proc_write_close
    mov x10, 65536
    cmp x9, x10
    b.ls .La64_proc_write_size
    mov x9, 65536
.La64_proc_write_size:
    mov x2, x9
    ldr x0, [x19, 120]
    ldr x1, [x19, 88]
    ldr x9, [x19, 296]
    add x1, x1, x9
    bl write
    cmp x0, 0
    b.gt .La64_proc_write_advance
    b.eq .La64_proc_write_close
    bl yev_io_errno
    cmp x0, 4
    b.eq .La64_proc_write_loop
    cmp x0, 11
    b.eq .La64_proc_reap
    b .La64_proc_write_close
.La64_proc_write_advance:
    ldr x9, [x19, 296]
    add x9, x9, x0
    str x9, [x19, 296]
    b .La64_proc_write_loop
.La64_proc_write_close:
    mov x20, 120
    bl .La64_proc_close_slot
.La64_proc_reap:
    ldr x9, [x19, 328]
    cbnz x9, .La64_proc_deadline
    ldr x0, [x19, 184]
    add x1, x19, 576
    mov x2, 1
    bl waitpid
    sxtw x0, w0
    cmp x0, 0
    b.lt .La64_proc_reap_err
    ldr x9, [x19, 184]
    cmp x0, x9
    b.ne .La64_proc_deadline
    mov x9, 1
    str x9, [x19, 328]
    ldr w9, [x19, 576]
    and x10, x9, 127
    cbnz x10, .La64_proc_reap_signal
    lsr x9, x9, 8
    and x9, x9, 255
    str x9, [x19, 200]
    str xzr, [x19, 208]
    b .La64_proc_reap_close_in
.La64_proc_reap_signal:
    str x10, [x19, 208]
    mov x9, -1
    str x9, [x19, 200]
    b .La64_proc_reap_close_in
.La64_proc_reap_err:
    bl yev_io_errno
    cmp x0, 10
    b.ne .La64_proc_deadline
    mov x9, 1
    str x9, [x19, 328]
.La64_proc_reap_close_in:
    mov x20, 120
    bl .La64_proc_close_slot
.La64_proc_deadline:
    bl yev_a64_proc_now_ms
    str x0, [x19, 592]
    ldr x9, [x19, 320]
    cbnz x9, .La64_proc_grace_check
    ldr x9, [x19, 304]
    cbz x9, .La64_proc_loop
    cmp x0, x9
    b.lt .La64_proc_loop
    mov x9, 1
    str x9, [x19, 216]
    str x9, [x19, 320]
    ldr x9, [x19, 592]
    add x9, x9, 200
    str x9, [x19, 312]
    mov x0, x19
    mov x1, 15
    bl yev_a64_proc_kill_group
    b .La64_proc_loop
.La64_proc_grace_check:
    ldr x9, [x19, 312]
    cmp x0, x9
    b.lt .La64_proc_loop
    mov x9, 2
    str x9, [x19, 320]
    ldr x9, [x19, 592]
    add x9, x9, 1000
    str x9, [x19, 312]
    mov x0, x19
    mov x1, 9
    bl yev_a64_proc_kill_group
    b .La64_proc_loop
.La64_proc_finish:
    mov x20, 160
    bl .La64_proc_close_slot
    mov x20, 128
    bl .La64_proc_close_slot
    mov x20, 144
    bl .La64_proc_close_slot
    mov x20, 120
    bl .La64_proc_close_slot
    ldr x9, [x19, 240]
    cbnz x9, .La64_proc_spawn_err
    add x20, x19, 416
    mov x0, x20
    ldr x1, [x19, 200]
    bl yev_a64_proc_fmt_int
    add x20, x20, x0
    mov w9, 32
    strb w9, [x20]
    add x20, x20, 1
    mov x0, x20
    ldr x1, [x19, 208]
    bl yev_a64_proc_fmt_int
    add x20, x20, x0
    mov w9, 32
    strb w9, [x20]
    add x20, x20, 1
    mov x0, x20
    ldr x1, [x19, 216]
    bl yev_a64_proc_fmt_int
    add x20, x20, x0
    mov w9, 32
    strb w9, [x20]
    add x20, x20, 1
    mov x0, x20
    ldr x1, [x19, 224]
    bl yev_a64_proc_fmt_int
    add x20, x20, x0
    mov w9, 32
    strb w9, [x20]
    add x20, x20, 1
    mov x0, x20
    ldr x1, [x19, 232]
    bl yev_a64_proc_fmt_int
    add x20, x20, x0
    add x9, x19, 416
    sub x20, x20, x9
    str x20, [x19, 632]
    bl yev_rt_list_new
    str x0, [x19, 624]
    add x0, x19, 416
    ldr x1, [x19, 632]
    bl yev_rt_string_from
    mov x1, x0
    ldr x0, [x19, 624]
    bl yev_rt_list_push
    ldr x0, [x19, 248]
    ldr x1, [x19, 256]
    bl yev_rt_string_from
    mov x1, x0
    ldr x0, [x19, 624]
    bl yev_rt_list_push
    ldr x0, [x19, 272]
    ldr x1, [x19, 280]
    bl yev_rt_string_from
    mov x1, x0
    ldr x0, [x19, 624]
    bl yev_rt_list_push
    ldr x0, [x19, 248]
    bl yev_rt_free
    ldr x0, [x19, 272]
    bl yev_rt_free
    mov x0, 0
    ldr x1, [x19, 624]
    bl yev_a64_proc_enum
    b .La64_proc_ret
.La64_proc_spawn_err:
    mov x0, 1
    ldr x1, [x19, 240]
    bl yev_a64_proc_enum
    b .La64_proc_ret
.La64_proc_einval:
    mov x0, 1
    mov x1, 22
    bl yev_a64_proc_enum
    b .La64_proc_ret
.La64_proc_e2big:
    mov x0, 1
    mov x1, 7
    bl yev_a64_proc_enum
    b .La64_proc_ret
.La64_proc_fail_libc:
    bl yev_io_errno
    b .La64_proc_fail_errno
.La64_proc_fail_neg:
    neg x0, x0
.La64_proc_fail_errno:
    str x0, [x19, 600]
    add x20, x19, 112
    mov x21, 9
.La64_proc_fail_close:
    ldr x0, [x20]
    bl yev_a64_proc_close
    add x20, x20, 8
    sub x21, x21, 1
    cbnz x21, .La64_proc_fail_close
    mov x0, 1
    ldr x1, [x19, 600]
    bl yev_a64_proc_enum
.La64_proc_ret:
    ldr x19, [sp, 656]
    ldr x20, [sp, 664]
    ldr x21, [sp, 672]
    ldr x22, [sp, 680]
    ldr x23, [sp, 688]
    ldr x29, [sp, 640]
    ldr x30, [sp, 648]
    add sp, sp, 704
    ret
// close_slot: x19 = frame, x20 = slot offset; closes
// and stores -1. Local subroutine (bl/ret).
.La64_proc_close_slot:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x0, [x19, x20]
    bl yev_a64_proc_close
    mov x9, -1
    str x9, [x19, x20]
    ldp x29, x30, [sp], 16
    ret

// read_stream: x0 = frame, x1 = 0 stdout / 1 stderr
yev_a64_proc_read_stream:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x19, x0
    cbz x1, .La64_proc_rs_out
    mov x20, 144
    mov x21, 272
    mov x22, 232
    b .La64_proc_rs_loop
.La64_proc_rs_out:
    mov x20, 128
    mov x21, 248
    mov x22, 224
.La64_proc_rs_loop:
    add x9, x21, 8
    ldr x9, [x19, x9]
    ldr x10, [x19, 48]
    cmp x9, x10
    b.hs .La64_proc_rs_probe
    add x11, x21, 16
    ldr x11, [x19, x11]
    add x12, x9, 8192
    cmp x11, x12
    b.hs .La64_proc_rs_read
    cbnz x11, .La64_proc_rs_grow
    mov x11, 8192
    b .La64_proc_rs_cap
.La64_proc_rs_grow:
    add x11, x11, x11
.La64_proc_rs_cap:
    cmp x11, x12
    b.hs .La64_proc_rs_cap2
    mov x11, x12
.La64_proc_rs_cap2:
    ldr x13, [x19, 48]
    add x13, x13, 1
    cmp x11, x13
    b.ls .La64_proc_rs_alloc
    mov x11, x13
.La64_proc_rs_alloc:
    str x11, [x19, 608]
    mov x0, x11
    bl yev_rt_alloc_zero
    str x0, [x19, 600]
    ldr x1, [x19, x21]
    add x9, x21, 8
    ldr x2, [x19, x9]
    cbz x2, .La64_proc_rs_copied
    bl memcpy
.La64_proc_rs_copied:
    ldr x0, [x19, x21]
    bl yev_rt_free
    ldr x9, [x19, 600]
    str x9, [x19, x21]
    ldr x9, [x19, 608]
    add x11, x21, 16
    str x9, [x19, x11]
.La64_proc_rs_read:
    ldr x2, [x19, 48]
    add x9, x21, 8
    ldr x10, [x19, x9]
    sub x2, x2, x10
    add x2, x2, 1
    cmp x2, 8192
    b.ls .La64_proc_rs_size
    mov x2, 8192
.La64_proc_rs_size:
    ldr x0, [x19, x20]
    ldr x1, [x19, x21]
    add x1, x1, x10
    bl read
    cmp x0, 0
    b.gt .La64_proc_rs_got
    b.eq .La64_proc_rs_close
    bl yev_io_errno
    cmp x0, 4
    b.eq .La64_proc_rs_loop
    cmp x0, 11
    b.eq .La64_proc_rs_ret
    b .La64_proc_rs_close
.La64_proc_rs_got:
    add x9, x21, 8
    ldr x10, [x19, x9]
    add x10, x10, x0
    str x10, [x19, x9]
    ldr x11, [x19, 48]
    cmp x10, x11
    b.hi .La64_proc_rs_trunc
    b .La64_proc_rs_loop
.La64_proc_rs_probe:
    ldr x0, [x19, x20]
    add x1, x19, 544
    mov x2, 1
    bl read
    cmp x0, 0
    b.gt .La64_proc_rs_trunc
    b.eq .La64_proc_rs_close
    bl yev_io_errno
    cmp x0, 4
    b.eq .La64_proc_rs_probe
    cmp x0, 11
    b.eq .La64_proc_rs_ret
    b .La64_proc_rs_close
.La64_proc_rs_trunc:
    ldr x9, [x19, 48]
    add x10, x21, 8
    str x9, [x19, x10]
    mov x9, 1
    str x9, [x19, x22]
    mov x9, 2
    str x9, [x19, 320]
    bl yev_a64_proc_now_ms
    add x0, x0, 1000
    str x0, [x19, 312]
    mov x0, x19
    mov x1, 9
    bl yev_a64_proc_kill_group
.La64_proc_rs_close:
    ldr x0, [x19, x20]
    bl yev_a64_proc_close
    mov x9, -1
    str x9, [x19, x20]
.La64_proc_rs_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 48
    ret

// ---- child path: async-signal-safe calls only ----
.La64_proc_child:
    bl setsid
    mov x0, 1
    mov x1, 15
    mov x2, 0
    mov x3, 0
    mov x4, 0
    bl prctl
    bl getppid
    sxtw x0, w0
    ldr x9, [x19, 192]
    cmp x0, x9
    b.ne .La64_proc_child_exit
    mov x0, 2
    adrp x1, .La64_proc_zero_set
    add x1, x1, :lo12:.La64_proc_zero_set
    mov x2, 0
    bl sigprocmask
    mov x0, 13
    adrp x1, .La64_proc_zero_set
    add x1, x1, :lo12:.La64_proc_zero_set
    mov x2, 0
    bl sigaction
    ldr x9, [x19, 56]
    tst x9, 4
    b.ne .La64_proc_child_stdin_pipe
    tst x9, 8
    b.eq .La64_proc_child_stdout
    ldr x0, [x19, 176]
    mov x1, 0
    bl dup2
    cmp w0, 0
    b.lt .La64_proc_child_fail
    b .La64_proc_child_stdout
.La64_proc_child_stdin_pipe:
    ldr x0, [x19, 112]
    mov x1, 0
    bl dup2
    cmp w0, 0
    b.lt .La64_proc_child_fail
.La64_proc_child_stdout:
    ldr x9, [x19, 56]
    tst x9, 1
    b.eq .La64_proc_child_stderr
    ldr x0, [x19, 136]
    mov x1, 1
    bl dup2
    cmp w0, 0
    b.lt .La64_proc_child_fail
.La64_proc_child_stderr:
    ldr x9, [x19, 56]
    tst x9, 2
    b.eq .La64_proc_child_close
    ldr x0, [x19, 152]
    mov x1, 2
    bl dup2
    cmp w0, 0
    b.lt .La64_proc_child_fail
.La64_proc_child_close:
    add x20, x19, 112
    mov x21, 7
.La64_proc_child_close_loop:
    ldr x0, [x20]
    cmp x0, 0
    b.lt .La64_proc_child_close_next
    bl close
.La64_proc_child_close_next:
    add x20, x20, 8
    sub x21, x21, 1
    cbnz x21, .La64_proc_child_close_loop
    ldr x0, [x19, 176]
    cmp x0, 0
    b.lt .La64_proc_child_cwd
    bl close
.La64_proc_child_cwd:
    ldr x0, [x19, 104]
    cbz x0, .La64_proc_child_exec
    bl chdir
    cmp w0, 0
    b.lt .La64_proc_child_fail
.La64_proc_child_exec:
    ldr x0, [x19, 64]
    ldr x1, [x19, 72]
    ldr x2, [x19, 80]
    bl execve
.La64_proc_child_fail:
    bl yev_io_errno
    str w0, [x19, 352]
    mov x20, 0
.La64_proc_child_report:
    cmp x20, 4
    b.hs .La64_proc_child_exit
    ldr x0, [x19, 168]
    add x1, x19, 352
    add x1, x1, x20
    mov x2, 4
    sub x2, x2, x20
    bl write
    cmp x0, 0
    b.le .La64_proc_child_exit
    add x20, x20, x0
    b .La64_proc_child_report
.La64_proc_child_exit:
    mov x0, 127
    bl _exit
    .section .rodata
.La64_proc_devnull: .asciz "/dev/null"
    .align 3
.La64_proc_zero_set: .zero 256
    .text
