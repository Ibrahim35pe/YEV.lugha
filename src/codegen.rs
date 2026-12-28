//! x86-64 code generation from YIR (M2 transitional backend, M3 native
//! codegen): emits Intel-syntax assembly; the system assembler/linker
//! is still used to produce the ELF executable (own assembler/linker
//! is later M3 work). Every value occupies one 8-byte slot; heap values
//! (String/List/struct/enum/Option/Result) are pointers to boxes.

use crate::ast::BinOp;
use crate::checker::Type;
use crate::yir::{Inst, Local, Temp, YirFn, YirModule};

const RUNTIME_ASM_LIBC: &str = include_str!("../runtime/yev_rt.s");
const RUNTIME_ASM_SYSCALL: &str = include_str!("../runtime/yev_rt_syscall.s");

/// Bounded MPMC channel runtime (x86-64), appended after the base
/// runtime when a program uses channels. State layout (qwords):
///   0 lock_next (ticket)   8 closed        16 capacity
///  24 count               32 head         40 tail
///  48 send_seq (futex)    56 recv_seq (futex)
///  64 handoff_gen         72 taken_gen     80 recv_waiters
///  88 lock_serving        96 send_next    104 send_serving
/// 112 recv_next          120 recv_serving
/// 128 ring buffer of max(capacity,1) value slots
/// Fairness (closure batch 13): the channel lock is a ticket
/// lock and blocking send/recv take FIFO tickets; only the head
/// ticket may proceed and try_send/try_recv never barge ahead
/// of a queued waiter, so no waiter can starve under contention
/// (Mutex<T> is a capacity-1 channel and inherits this).
/// Capacity 0 is a rendezvous channel (spec 13.3 default): a
/// blocking send enqueues into the single slot and waits until a
/// receiver takes the value (taken_gen reaches its handoff
/// generation) or the channel closes with the value still pending
/// (then it removes it and returns Err). `try_send` on a
/// rendezvous channel succeeds only while a receiver is waiting
/// (blocked in recv, or registered by select/recv_cancellable
/// polling via poll_begin/poll_end).
/// Waiters snapshot a sequence word under the lock, drop the lock,
/// and futex-wait on the snapshot; state changes bump both
/// sequences under the lock and wake all queued waiters on each
/// non-empty side after unlocking, so no wakeup is lost and the
/// head ticket is always among those woken.
/// Only syscalls + `yev_rt_alloc_zero`/`yev_rt_die` are used, so the
/// same code works over both the syscall and libc runtimes and with
/// YEV's own assembler.
const CHANNEL_ASM_X86: &str = r#"
    .text
# ---- ticket lock: rdi = channel. lock_next at +0 hands out
# tickets by atomic fetch-add (cmpxchg loop; YEV's own assembler
# has no xadd), lock_serving at +88 is the ticket now holding
# the lock. Acquisition is strict FIFO: a new arrival can never
# barge ahead of a queued waiter, unlike the old futex mutex
# (0/1/2 word, unlock wakes one, arrivals race the woken waiter
# and can starve it -- the HTTP/2 reader starvation of 9c1c3cb).
# Waiters spin briefly (critical sections are a few field
# updates) then futex-wait on lock_serving; unlock advances
# serving and wakes all queued tickets, only the head proceeds.
yev_chan_lock:
    mov rax, [rdi]
.Lchan_lock_ticket:
    lea rcx, [rax + 1]
    lock cmpxchg qword ptr [rdi], rcx
    jne .Lchan_lock_ticket
    cmp rax, [rdi + 88]
    je .Lchan_lock_done
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rax
    mov r13, 64
.Lchan_lock_spin:
    mov rax, [rbx + 88]
    cmp rax, r12
    je .Lchan_lock_acquired
    pause
    dec r13
    jnz .Lchan_lock_spin
.Lchan_lock_wait:
    mov rax, [rbx + 88]
    cmp rax, r12
    je .Lchan_lock_acquired
    mov edx, eax
    lea rdi, [rbx + 88]
    xor esi, esi
    xor r10, r10
    mov rax, 202
    syscall
    jmp .Lchan_lock_wait
.Lchan_lock_acquired:
    pop r13
    pop r12
    pop rbx
.Lchan_lock_done:
    ret
yev_chan_unlock:
    mov rax, [rdi + 88]
    inc rax
    mov [rdi + 88], rax
    cmp rax, [rdi]
    je .Lchan_unlock_done
    lea rdi, [rdi + 88]
    mov esi, 1
    mov edx, 2147483647
    mov rax, 202
    syscall
.Lchan_unlock_done:
    ret
# ---- futex wait: rdi = address, esi = expected i32 ----
yev_chan_futex_wait:
    mov edx, esi
    xor esi, esi
    xor r10, r10
    mov rax, 202
    syscall
    ret
# ---- futex wake: rdi = address, esi = max waiters ----
yev_chan_futex_wake:
    mov edx, esi
    mov esi, 1
    mov rax, 202
    syscall
    ret
# ---- state change tail: rbx = channel, lock held. Bump both
# sequence words, unlock, and wake ALL queued senders/receivers
# on each side whose ticket queue is non-empty. Wake-all plus
# ticket checks is what makes acquisition order exactly FIFO.
# Rendezvous channels always wake both sides: a handoff-
# pending sender waits on send_seq without holding a ticket.
# every waiter rechecks, only the head ticket may proceed, the
# rest wait again on the new sequence snapshot, so no wakeup is
# lost and none can overtake. Preserves rbx and r12-r15. ----
yev_chan_bump_wake:
    xor eax, eax
    cmp qword ptr [rbx + 16], 0
    jne .Lchan_bw_queues
    or eax, 3
.Lchan_bw_queues:
    mov rcx, [rbx + 96]
    cmp rcx, [rbx + 104]
    je .Lchan_bw_no_send
    or eax, 1
.Lchan_bw_no_send:
    mov rcx, [rbx + 112]
    cmp rcx, [rbx + 120]
    je .Lchan_bw_no_recv
    or eax, 2
.Lchan_bw_no_recv:
    push rax
    inc qword ptr [rbx + 48]
    inc qword ptr [rbx + 56]
    mov rdi, rbx
    call yev_chan_unlock
    mov rax, [rsp]
    and eax, 1
    cmp eax, 0
    je .Lchan_bw_skip_send
    lea rdi, [rbx + 48]
    mov esi, 2147483647
    call yev_chan_futex_wake
.Lchan_bw_skip_send:
    mov rax, [rsp]
    and eax, 2
    cmp eax, 0
    je .Lchan_bw_skip_recv
    lea rdi, [rbx + 56]
    mov esi, 2147483647
    call yev_chan_futex_wake
.Lchan_bw_skip_recv:
    pop rax
    ret
# ---- tagged box: rdi = tag, rsi = payload -> rax (Option/Result) ----
yev_chan_box:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    mov edi, 16
    call yev_rt_alloc_zero
    mov [rax], rbx
    mov [rax + 8], r12
    pop r13
    pop r12
    pop rbx
    ret
# ---- channel_new: rdi = capacity -> rax = channel ----
    .globl yev_rt_channel_new
yev_rt_channel_new:
    push rbx
    mov rbx, rdi
    cmp rbx, 0
    jl .Lchan_bad_cap
    cmp rbx, 1048576
    jg .Lchan_bad_cap
    lea rdi, [rbx * 8 + 136]
    call yev_rt_alloc_zero
    mov [rax + 16], rbx
    pop rbx
    ret
.Lchan_bad_cap:
    lea rdi, [rip + .Lchan_bad_cap_msg]
    call yev_rt_die
    pop rbx
    ret
.Lchan_bad_cap_msg: .asciz "channel capacity must be between 0 and 1048576"
# ---- send: rdi = channel, rsi = value, rdx = blocking ----
# r15 state: 0 = no ticket, 1 = rendezvous handoff pending
# (r14 = handoff generation), 2 = queued with ticket at [rsp].
# A sender may enqueue/hand off only at the head of the send
# ticket queue, or immediately when the queue is empty. That
# includes try_send: with senders queued it fails instead of
# barging into a freed slot. Queued senders leave in ticket
# order on close too (head advances serving, wakes the rest).
    .globl yev_rt_channel_send
yev_rt_channel_send:
    mov edx, 1
    jmp yev_chan_send_common
    .globl yev_rt_channel_try_send
yev_rt_channel_try_send:
    xor edx, edx
    jmp yev_chan_send_common
    .globl yev_rt_channel_send_float
yev_rt_channel_send_float:
    movq rsi, xmm0
    mov edx, 1
    jmp yev_chan_send_common
    .globl yev_rt_channel_try_send_float
yev_rt_channel_try_send_float:
    movq rsi, xmm0
    xor edx, edx
    jmp yev_chan_send_common
yev_chan_send_common:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 16
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    xor r15d, r15d
    mov rdi, rbx
    call yev_chan_lock
.Lchan_send_loop:
    cmp r15, 1
    je .Lchan_send_wait_done
    cmp qword ptr [rbx + 8], 0
    jne .Lchan_send_closed
    cmp qword ptr [rbx + 16], 0
    je .Lchan_send_rendezvous
    mov rax, [rbx + 24]
    cmp rax, [rbx + 16]
    jae .Lchan_send_full
    cmp r15, 2
    je .Lchan_send_ticket_space
    mov rax, [rbx + 96]
    cmp rax, [rbx + 104]
    je .Lchan_send_enqueue
    test r13, r13
    jz .Lchan_send_reject
    jmp .Lchan_send_queue
.Lchan_send_ticket_space:
    mov rax, [rsp]
    cmp rax, [rbx + 104]
    je .Lchan_send_enqueue
    jmp .Lchan_send_wait
.Lchan_send_full:
    test r13, r13
    jz .Lchan_send_reject
    jmp .Lchan_send_queue
.Lchan_send_rendezvous:
    cmp qword ptr [rbx + 24], 0
    jne .Lchan_send_rendezvous_full
    cmp r15, 2
    je .Lchan_send_ticket_rendezvous
    mov rax, [rbx + 96]
    cmp rax, [rbx + 104]
    je .Lchan_send_rendezvous_gate
    test r13, r13
    jz .Lchan_send_reject
    jmp .Lchan_send_queue
.Lchan_send_ticket_rendezvous:
    mov rax, [rsp]
    cmp rax, [rbx + 104]
    je .Lchan_send_rendezvous_gate
    jmp .Lchan_send_wait
.Lchan_send_rendezvous_gate:
    test r13, r13
    jnz .Lchan_send_handoff
    cmp qword ptr [rbx + 80], 0
    je .Lchan_send_reject
    jmp .Lchan_send_handoff
.Lchan_send_rendezvous_full:
    test r13, r13
    jz .Lchan_send_reject
    jmp .Lchan_send_queue
.Lchan_send_handoff:
    cmp r15, 2
    jne .Lchan_send_handoff_place
    inc qword ptr [rbx + 104]
.Lchan_send_handoff_place:
    mov [rbx + 128], r12
    mov qword ptr [rbx + 24], 1
    inc qword ptr [rbx + 64]
    mov r14, [rbx + 64]
    mov r15, 1
    call yev_chan_bump_wake
    test r13, r13
    jz .Lchan_send_ok_box
    mov rdi, rbx
    call yev_chan_lock
    jmp .Lchan_send_loop
.Lchan_send_wait_done:
    mov rax, [rbx + 72]
    cmp rax, r14
    jae .Lchan_send_success
    cmp qword ptr [rbx + 8], 0
    jne .Lchan_send_remove
    jmp .Lchan_send_wait
.Lchan_send_closed:
    cmp r15, 2
    jne .Lchan_send_reject
    mov rax, [rsp]
    cmp rax, [rbx + 104]
    jne .Lchan_send_wait
    inc qword ptr [rbx + 104]
    call yev_chan_bump_wake
    mov edi, 1
    mov rsi, r12
    call yev_chan_box
    jmp .Lchan_send_ret
.Lchan_send_queue:
    cmp r15, 2
    je .Lchan_send_wait
    mov rax, [rbx + 96]
    mov [rsp], rax
    inc qword ptr [rbx + 96]
    mov r15, 2
.Lchan_send_wait:
    mov rax, [rbx + 48]
    push rax
    mov rdi, rbx
    call yev_chan_unlock
    lea rdi, [rbx + 48]
    pop rsi
    call yev_chan_futex_wait
    mov rdi, rbx
    call yev_chan_lock
    jmp .Lchan_send_loop
.Lchan_send_remove:
    mov qword ptr [rbx + 24], 0
    mov qword ptr [rbx + 128], 0
    call yev_chan_bump_wake
    mov edi, 1
    mov rsi, r12
    call yev_chan_box
    jmp .Lchan_send_ret
.Lchan_send_success:
    mov rdi, rbx
    call yev_chan_unlock
.Lchan_send_ok_box:
    xor edi, edi
    xor esi, esi
    call yev_chan_box
    jmp .Lchan_send_ret
.Lchan_send_enqueue:
    cmp r15, 2
    jne .Lchan_send_enqueue_place
    inc qword ptr [rbx + 104]
.Lchan_send_enqueue_place:
    mov rax, [rbx + 40]
    lea rcx, [rbx + 128]
    mov [rcx + rax * 8], r12
    inc rax
    cmp rax, [rbx + 16]
    jb .Lchan_send_tail_ok
    xor eax, eax
.Lchan_send_tail_ok:
    mov [rbx + 40], rax
    inc qword ptr [rbx + 24]
    call yev_chan_bump_wake
    xor edi, edi
    xor esi, esi
    call yev_chan_box
    jmp .Lchan_send_ret
.Lchan_send_reject:
    mov rdi, rbx
    call yev_chan_unlock
    mov edi, 1
    mov rsi, r12
    call yev_chan_box
.Lchan_send_ret:
    add rsp, 16
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
# ---- recv: rdi = channel, rsi = blocking ----
# r13 = ticket, r14 = has ticket. Same FIFO rule as send: a
# receiver may dequeue only at the head of the recv ticket
# queue, or immediately when it is empty. try_recv therefore
# returns None while receivers are queued, even if a value is
# momentarily present -- it is reserved for the head waiter.
# This is what makes Mutex<T> (capacity-1 channel) fair: the
# previous holder unlocking and immediately re-locking queues
# behind every waiter already blocked in mutex_lock.
    .globl yev_rt_channel_recv
yev_rt_channel_recv:
    mov esi, 1
    jmp yev_chan_recv_common
    .globl yev_rt_channel_try_recv
yev_rt_channel_try_recv:
    xor esi, esi
    jmp yev_chan_recv_common
yev_chan_recv_common:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rsi
    xor r14d, r14d
    mov rdi, rbx
    call yev_chan_lock
.Lchan_recv_loop:
    cmp qword ptr [rbx + 24], 0
    ja .Lchan_recv_have_item
    cmp qword ptr [rbx + 8], 0
    jne .Lchan_recv_closed_empty
    test r12, r12
    jz .Lchan_recv_none
    jmp .Lchan_recv_queue
.Lchan_recv_have_item:
    test r14, r14
    jnz .Lchan_recv_ticket_item
    mov rax, [rbx + 112]
    cmp rax, [rbx + 120]
    je .Lchan_recv_dequeue
    test r12, r12
    jz .Lchan_recv_none
    jmp .Lchan_recv_queue
.Lchan_recv_ticket_item:
    mov rax, r13
    cmp rax, [rbx + 120]
    je .Lchan_recv_dequeue
    jmp .Lchan_recv_wait
.Lchan_recv_closed_empty:
    test r14, r14
    jz .Lchan_recv_none
    mov rax, r13
    cmp rax, [rbx + 120]
    jne .Lchan_recv_wait
    inc qword ptr [rbx + 120]
    dec qword ptr [rbx + 80]
    call yev_chan_bump_wake
    xor edi, edi
    xor esi, esi
    call yev_chan_box
    jmp .Lchan_recv_ret
.Lchan_recv_queue:
    test r14, r14
    jnz .Lchan_recv_wait
    mov rax, [rbx + 112]
    mov r13, rax
    inc qword ptr [rbx + 112]
    mov r14, 1
    inc qword ptr [rbx + 80]
.Lchan_recv_wait:
    mov rax, [rbx + 56]
    push rax
    mov rdi, rbx
    call yev_chan_unlock
    lea rdi, [rbx + 56]
    pop rsi
    call yev_chan_futex_wait
    mov rdi, rbx
    call yev_chan_lock
    jmp .Lchan_recv_loop
.Lchan_recv_dequeue:
    test r14, r14
    jz .Lchan_recv_dequeue_place
    inc qword ptr [rbx + 120]
    dec qword ptr [rbx + 80]
.Lchan_recv_dequeue_place:
    mov rax, [rbx + 32]
    lea rcx, [rbx + 128]
    mov r12, [rcx + rax * 8]
    mov qword ptr [rcx + rax * 8], 0
    inc rax
    cmp rax, [rbx + 16]
    jb .Lchan_recv_head_ok
    xor eax, eax
.Lchan_recv_head_ok:
    mov [rbx + 32], rax
    dec qword ptr [rbx + 24]
    cmp qword ptr [rbx + 16], 0
    jne .Lchan_recv_bump
    mov rax, [rbx + 64]
    mov [rbx + 72], rax
.Lchan_recv_bump:
    call yev_chan_bump_wake
    mov edi, 1
    mov rsi, r12
    call yev_chan_box
    jmp .Lchan_recv_ret
.Lchan_recv_none:
    mov rdi, rbx
    call yev_chan_unlock
    xor edi, edi
    xor esi, esi
    call yev_chan_box
.Lchan_recv_ret:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
# ---- poll registration: select/recv_cancellable count as receivers ----
# Pollers hold no ticket: they cannot be FIFO-queued because
# they may abandon the wait (timeout/default/cancel), which
# would strand the queue head. They are subordinate to queued
# blocking receivers (try_recv/try_send do not barge), and race
# only with other pollers.
    .globl yev_rt_channel_poll_begin
yev_rt_channel_poll_begin:
    push rbx
    mov rbx, rdi
    mov rdi, rbx
    call yev_chan_lock
    inc qword ptr [rbx + 80]
    mov rdi, rbx
    call yev_chan_unlock
    pop rbx
    ret
    .globl yev_rt_channel_poll_end
yev_rt_channel_poll_end:
    push rbx
    mov rbx, rdi
    mov rdi, rbx
    call yev_chan_lock
    dec qword ptr [rbx + 80]
    mov rdi, rbx
    call yev_chan_unlock
    pop rbx
    ret
# ---- close: rdi = channel -> rax = 1 iff this call closed it ----
    .globl yev_rt_channel_close
yev_rt_channel_close:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov rdi, rbx
    call yev_chan_lock
    cmp qword ptr [rbx + 8], 0
    jne .Lchan_close_already
    mov qword ptr [rbx + 8], 1
    inc qword ptr [rbx + 48]
    inc qword ptr [rbx + 56]
    mov r12, 1
    jmp .Lchan_close_wake
.Lchan_close_already:
    xor r12d, r12d
.Lchan_close_wake:
    mov rdi, rbx
    call yev_chan_unlock
    test r12, r12
    jz .Lchan_close_ret
    lea rdi, [rbx + 48]
    mov esi, 2147483647
    call yev_chan_futex_wake
    lea rdi, [rbx + 56]
    mov esi, 2147483647
    call yev_chan_futex_wake
.Lchan_close_ret:
    mov rax, r12
    pop r13
    pop r12
    pop rbx
    ret
# ---- recover close reply: rdi = recover control ----
# Close the in-flight ask reply channel recorded by
# yev_rt_recover_set_reply (closure batch 27-a), waking
# the asker with None when its actor died mid-ask.
    .globl yev_rt_recover_close_reply
yev_rt_recover_close_reply:
    mov rax, [rdi + 160]
    test rax, rax
    jz .Lrecover_close_reply_done
    mov qword ptr [rdi + 160], 0
    mov rdi, rax
    jmp yev_rt_channel_close
.Lrecover_close_reply_done:
    xor eax, eax
    ret
# ---- field reads under the mutex ----
    .globl yev_rt_channel_is_closed
yev_rt_channel_is_closed:
    mov esi, 8
    jmp yev_chan_field
    .globl yev_rt_channel_len
yev_rt_channel_len:
    mov esi, 24
    jmp yev_chan_field
    .globl yev_rt_channel_capacity
yev_rt_channel_capacity:
    mov esi, 16
    jmp yev_chan_field
yev_chan_field:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r13, rsi
    mov rdi, rbx
    call yev_chan_lock
    mov r12, [rbx + r13]
    mov rdi, rbx
    call yev_chan_unlock
    mov rax, r12
    pop r13
    pop r12
    pop rbx
    ret
"#;

/// pthread-based spawn/join for the libc runtime, replacing its
/// clone+futex version in `emit_asm`. A raw `clone` child shares the
/// parent's TLS, so concurrent libc calls from a spawned thread
/// and the main thread race glibc's per-thread state once channels
/// make allocation genuinely concurrent. Both runtimes share the
/// same arena allocator with its own futex lock and stop-the-world
/// collection (closure batches 8/9); spawned threads register
/// their stack with it so collection keeps working after spawn.
/// Handle box: { done, result, closure, pthread_t, is_float }.
const SPAWN_PTHREAD_ASM_X86: &str = r#"
# ---- spawn/join over pthreads (libc runtime) ----
yev_rt_thread_main:
    push rbx
    mov rbx, rdi
    lea rdi, [rsp + 16]
    mov rsi, rbx
    call yev_gc_thread_register
    mov rdi, [rbx + 16]
    mov rax, [rdi]
    call rax
    cmp qword ptr [rbx + 32], 0
    je .Lw6p_child_int
    movq rax, xmm0
.Lw6p_child_int:
    mov [rbx + 8], rax
    call yev_gc_thread_exit
    mov qword ptr [rbx], 1
    xor eax, eax
    pop rbx
    ret
    .globl yev_rt_spawn
yev_rt_spawn:
    xor r13d, r13d
    jmp .Lw6p_spawn_common
    .globl yev_rt_spawn_float
yev_rt_spawn_float:
    mov r13, 1
.Lw6p_spawn_common:
    push rbx
    push r12
    push r13
    call yev_gc_spawn_begin
    mov rbx, rdi
    mov edi, 40
    call yev_rt_alloc_zero
    mov r12, rax
    mov [r12 + 16], rbx
    mov [r12 + 32], r13
    // closure49 merge: 8 MiB stack like AArch64 (49-d) and the
    // bridge threads; NULL attr inherits bionic's 1 MiB default
    // on Android x86_64. pthread_attr_t is 56 bytes; reserve 64.
    sub rsp, 64
    mov rdi, rsp
    call pthread_attr_init@PLT
    test eax, eax
    jnz .Lw6p_spawn_noattr
    mov rdi, rsp
    mov esi, 8388608
    call pthread_attr_setstacksize@PLT
    lea rdi, [r12 + 24]
    mov rsi, rsp
    lea rdx, [rip + yev_rt_thread_main]
    mov rcx, r12
    call pthread_create@PLT
    mov ebx, eax
    mov rdi, rsp
    call pthread_attr_destroy@PLT
    add rsp, 64
    test ebx, ebx
    jnz .Lw6p_spawn_fail
    jmp .Lw6p_spawn_created
.Lw6p_spawn_noattr:
    add rsp, 64
    lea rdi, [r12 + 24]
    xor esi, esi
    lea rdx, [rip + yev_rt_thread_main]
    mov rcx, r12
    call pthread_create@PLT
    test eax, eax
    jnz .Lw6p_spawn_fail
.Lw6p_spawn_created:
    mov rax, r12
    jmp .Lw6p_spawn_ret
.Lw6p_spawn_fail:
    call yev_gc_spawn_abort
    xor eax, eax
.Lw6p_spawn_ret:
    pop r13
    pop r12
    pop rbx
    ret
    .globl yev_rt_join_float
yev_rt_join_float:
    push rbx
    call yev_rt_join
    movq xmm0, rax
    pop rbx
    ret
    .globl yev_rt_join
yev_rt_join:
    push rbx
    mov rbx, rdi
    test rbx, rbx
    jz .Lw6p_join_zero
    mov rdi, [rbx + 24]
    xor esi, esi
    call pthread_join@PLT
    mov rax, [rbx + 8]
    push rax
    mov rdi, rbx
    call yev_gc_thread_clear
    pop rax
    pop rbx
    ret
.Lw6p_join_zero:
    xor eax, eax
    pop rbx
    ret

    .globl yev_rt_task_done
yev_rt_task_done:
    test rdi, rdi
    jz .Lw6p_task_done_yes
    mov rax, [rdi]
    ret
.Lw6p_task_done_yes:
    mov eax, 1
    ret

"#;

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Runtime {
    Syscall,
    Libc,
}
const INT_REGS: [&str; 6] = ["rdi", "rsi", "rdx", "rcx", "r8", "r9"];

/// Injective symbol mangling: user identifiers (which may contain
/// `_` and Unicode) can never collide with synthesized names (which
/// contain `$`), because every non-alphanumeric character is escaped.
pub fn mangle(name: &str) -> String {
    if name == "main" {
        return "main".to_string();
    }
    let mut out = String::from("_YEV");
    for c in name.chars() {
        match c {
            'a'..='z' | 'A'..='Z' | '0'..='9' => out.push(c),
            '_' => out.push_str("__"),
            other => out.push_str(&format!("_x{:x}_", other as u32)),
        }
    }
    out
}

struct Gen<'a> {
    f: &'a YirFn,
    out: String,
    strings: Vec<(String, String)>, // label, value
    string_counter: usize,
    div_counter: usize,
}

pub fn emit_asm(module: &YirModule, runtime: Runtime) -> String {
    // yev_bss_start/yev_bss_end bound every .bss global
    // (static fields, runtime state) for the syscall
    // runtime allocator's GC root scan.
    let mut out =
        String::from("    .intel_syntax noprefix\n    .section .bss\nyev_bss_start:\n    .text\n");
    let mut all_strings = Vec::new();
    for f in &module.fns {
        let mut g = Gen {
            f,
            out: String::new(),
            strings: Vec::new(),
            string_counter: all_strings.len(),
            div_counter: 0,
        };
        g.gen_fn();
        out.push_str(&g.out);
        all_strings.extend(g.strings);
    }
    // Static field cells: one zeroed word each.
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
        out.push_str("\n    .section .bss\n    .align 8\n");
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
    // Channels and spawned threads need the channel runtime and, on
    // the syscall runtime, a thread-safe allocator wrapper.
    let uses_channels = module.fns.iter().any(|f| {
        f.insts.iter().any(
            |i| matches!(i, Inst::RtCall(_, name, _, _) if name.starts_with("yev_rt_channel_")),
        )
    });
    let uses_threads = uses_channels
        || module.fns.iter().any(|f| {
            f.insts.iter().any(
                |i| matches!(i, Inst::RtCall(_, name, _, _) if name.starts_with("yev_rt_spawn")),
            )
        });
    let has_main = module.fns.iter().any(|f| f.name == "main");
    if runtime == Runtime::Libc && has_main {
        // The arena allocator's root scan needs the entry
        // stack bound; rename the user entry and wrap it.
        let renamed = out.replacen(
            "    .globl main\nmain:\n",
            "    .globl yev_user_main\nyev_user_main:\n",
            1,
        );
        assert!(
            renamed.contains("yev_user_main:"),
            "libc user main not found for entry wrapper"
        );
        out = renamed;
    }
    match runtime {
        Runtime::Libc => {
            // The libc runtime declares its writable globals with
            // `.zero` while still in `.text`; under a system linker
            // that page is read-only and the call-depth guard
            // segfaults on entry. Move them to `.bss`.
            let fixed = RUNTIME_ASM_LIBC.replacen(
                "    .globl yev_argc\nyev_argc: .zero 8\n",
                "    .section .bss\n    .globl yev_argc\nyev_argc: .zero 8\n",
                1,
            );
            assert!(
                fixed.contains(".section .bss\n    .globl yev_argc"),
                "libc runtime globals not found for .bss fix"
            );
            let fixed = if uses_threads {
                // Swap clone+futex spawn for pthreads (see
                // SPAWN_PTHREAD_ASM_X86): a clone child shares the
                // parent's TLS and corrupts glibc's heap under
                // concurrent allocation.
                let start = fixed
                    .find("# ---- spawn/join over clone + futex ----")
                    .expect("libc runtime spawn block not found");
                let end = fixed[start..]
                    .find("    .text\n\n# ---- call-depth guard")
                    .map(|i| start + i)
                    .expect("libc runtime spawn block end not found");
                let mut spliced = String::with_capacity(fixed.len());
                spliced.push_str(&fixed[..start]);
                spliced.push_str(SPAWN_PTHREAD_ASM_X86);
                spliced.push_str(&fixed[end..]);
                spliced
            } else {
                fixed
            };
            out.push_str(&fixed);
            out.push_str("\n    .text\n");
            if uses_channels {
                out.push_str(CHANNEL_ASM_X86);
            }
            if has_main {
                out.push_str(
                    "\n    .text\n    .globl main\nmain:\n\
                     \x20   push rbx\n\
                     \x20   lea rax, [rsp + 16]\n\
                     \x20   mov [rip + yev_stack_base], rax\n\
                     \x20   call yev_rt_ignore_sigpipe\n\
                     \x20   call yev_gc_init_main\n\
                     \x20   call yev_user_main\n\
                     \x20   pop rbx\n\
                     \x20   ret\n",
                );
            }
        }
        Runtime::Syscall => {
            out.push_str(RUNTIME_ASM_SYSCALL);
            if uses_threads {
                out.push_str(CHANNEL_ASM_X86);
            }
        }
    }
    out.push_str("\n    .section .bss\nyev_bss_end:\n    .text\n");
    out
}

impl<'a> Gen<'a> {
    fn slot_local(&self, l: Local) -> String {
        format!("[rbp - {}]", (l + 1) * 8)
    }
    fn slot_temp(&self, t: Temp) -> String {
        format!("[rbp - {}]", (self.f.locals.len() + t) * 8)
    }
    fn temp_ty(&self, t: Temp) -> Type {
        self.f.temp_types.get(&t).cloned().unwrap_or(Type::Int)
    }
    fn line(&mut self, s: impl Into<String>) {
        self.out.push_str("    ");
        self.out.push_str(&s.into());
        self.out.push('\n');
    }
    fn load_temp(&mut self, t: Temp, reg: &str) {
        self.line(format!("mov {reg}, {}", self.slot_temp(t)));
    }
    fn store_temp(&mut self, t: Temp, reg: &str) {
        self.line(format!("mov {}, {reg}", self.slot_temp(t)));
    }

    fn gen_fn(&mut self) {
        let name = mangle(&self.f.name);
        self.out.push_str(&format!("    .globl {name}\n{name}:\n"));
        self.line("push rbp");
        self.line("mov rbp, rsp");
        self.line("call yev_rt_depth_enter");
        let slots = self.f.locals.len() + self.f.temp_types.len() + 2;
        let frame = (slots * 8).div_ceil(16) * 16;
        if frame > 0 {
            self.line(format!("sub rsp, {frame}"));
        }
        // move incoming args to param locals
        let mut int_idx = 0;
        let mut float_idx = 0;
        let mut stack_idx = 0;
        for (local, ty) in &self.f.params {
            if *ty == Type::Float {
                if float_idx < 8 {
                    self.line(format!("movsd {}, xmm{float_idx}", self.slot_local(*local)));
                    float_idx += 1;
                } else {
                    self.line(format!("mov rax, [rbp + {}]", 16 + stack_idx * 8));
                    self.line(format!("mov {}, rax", self.slot_local(*local)));
                    stack_idx += 1;
                }
            } else if int_idx < 6 {
                self.line(format!(
                    "mov {}, {}",
                    self.slot_local(*local),
                    INT_REGS[int_idx]
                ));
                int_idx += 1;
            } else {
                self.line(format!("mov rax, [rbp + {}]", 16 + stack_idx * 8));
                self.line(format!("mov {}, rax", self.slot_local(*local)));
                stack_idx += 1;
            }
        }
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
        // stack args first (pushed in reverse), keeping 16-byte alignment
        let mut int_count = 0;
        let mut float_count = 0;
        let mut stack_args: Vec<Temp> = Vec::new();
        let mut reg_args: Vec<(Temp, bool, usize)> = Vec::new(); // temp, is_float, reg idx
        for (arg, ty) in args.iter().zip(arg_tys.iter()) {
            if *ty == Type::Float {
                if float_count < 8 {
                    reg_args.push((*arg, true, float_count));
                    float_count += 1;
                } else {
                    stack_args.push(*arg);
                }
            } else if int_count < 6 {
                reg_args.push((*arg, false, int_count));
                int_count += 1;
            } else {
                stack_args.push(*arg);
            }
        }
        let pad = if stack_args.len() % 2 == 1 { 8 } else { 0 };
        if pad > 0 {
            self.line(format!("sub rsp, {pad}"));
        }
        for arg in stack_args.iter().rev() {
            self.load_temp(*arg, "rax");
            self.line("push rax");
        }
        // load registers in reverse order of assignment to avoid clobbering
        // (slots are memory, so order does not matter, but keep it simple)
        for (arg, is_float, idx) in &reg_args {
            if *is_float {
                self.line(format!("movsd xmm{idx}, {}", self.slot_temp(*arg)));
            } else {
                self.load_temp(*arg, INT_REGS[*idx]);
            }
        }
        self.line(format!("call {target}"));
        let cleanup = stack_args.len() * 8 + pad;
        if cleanup > 0 {
            self.line(format!("add rsp, {cleanup}"));
        }
        if *ret == Type::Float {
            self.line(format!("movsd {}, xmm0", self.slot_temp(result)));
        } else {
            self.store_temp(result, "rax");
        }
    }

    fn gen_inst(&mut self, inst: &Inst) {
        match inst {
            Inst::Label(l) => {
                self.out
                    .push_str(&format!(".L{}_{l}:\n", mangle(&self.f.name)));
            }
            Inst::ConstInt(t, n) => {
                self.line(format!("mov rax, {n}"));
                self.store_temp(*t, "rax");
            }
            Inst::ConstBool(t, b) => {
                self.line(format!("mov rax, {}", if *b { 1 } else { 0 }));
                self.store_temp(*t, "rax");
            }
            Inst::ConstFloat(t, n) => {
                self.line(format!("mov rax, {}", n.to_bits() as i64));
                self.store_temp(*t, "rax");
            }
            Inst::ConstFloat32(t, n) => {
                self.line(format!("mov rax, {}", n.to_bits() as i64));
                self.store_temp(*t, "rax");
            }
            Inst::ConstStr(t, s) => {
                let label = format!(".Lyev_str_{}", self.string_counter);
                self.string_counter += 1;
                self.strings.push((label.clone(), s.clone()));
                self.line(format!("lea rdi, [rip + {label}]"));
                self.line(format!("mov rsi, {}", s.len()));
                self.line("call yev_rt_string_from");
                self.store_temp(*t, "rax");
            }
            Inst::LoadLocal(t, l) => {
                self.line(format!("mov rax, {}", self.slot_local(*l)));
                self.store_temp(*t, "rax");
            }
            Inst::StoreLocal(l, t) => {
                self.load_temp(*t, "rax");
                self.line(format!("mov {}, rax", self.slot_local(*l)));
            }
            Inst::AddrLocal(t, l) => {
                self.line(format!("lea rax, {}", self.slot_local(*l)));
                self.store_temp(*t, "rax");
            }
            Inst::AllocBox(t, slots) => {
                self.line(format!("mov rdi, {}", slots * 8));
                self.line("call yev_rt_alloc_zero");
                self.store_temp(*t, "rax");
            }
            Inst::FieldLoad(t, base, idx, _) => {
                self.load_temp(*base, "rax");
                self.line(format!("mov rax, [rax + {}]", idx * 8));
                self.store_temp(*t, "rax");
            }
            Inst::FieldStore(base, idx, val) => {
                self.load_temp(*base, "rax");
                self.load_temp(*val, "rcx");
                self.line(format!("mov [rax + {}], rcx", idx * 8));
            }
            Inst::FieldAddr(t, base, idx) => {
                self.load_temp(*base, "rax");
                if *idx > 0 {
                    self.line(format!("add rax, {}", idx * 8));
                }
                self.store_temp(*t, "rax");
            }
            Inst::Neg(t, a, ty) => {
                if *ty == Type::Float {
                    self.line(format!("movsd xmm0, {}", self.slot_temp(*a)));
                    self.line("mov rax, -9223372036854775808");
                    self.line("movq xmm1, rax");
                    self.line("xorpd xmm0, xmm1");
                    self.line(format!("movsd {}, xmm0", self.slot_temp(*t)));
                } else if *ty == Type::Float32 {
                    self.load_temp(*a, "rax");
                    self.line("movd xmm0, eax");
                    self.line("mov rax, 2147483648");
                    self.line("movd xmm1, eax");
                    self.line("xorps xmm0, xmm1");
                    self.line("movd eax, xmm0");
                    self.store_temp(*t, "rax");
                } else {
                    // Signed integer negation, checked against MIN.
                    self.load_temp(*a, "rax");
                    let (min, _) = ty.int_range().expect("signed integer");
                    if min >= i32::MIN as i128 {
                        self.line(format!("cmp rax, {min}"));
                    } else {
                        self.line(format!("mov rcx, {min}"));
                        self.line("cmp rax, rcx");
                    }
                    self.line("je yev_rt_overflow");
                    self.line("neg rax");
                    self.store_temp(*t, "rax");
                }
            }
            Inst::Not(t, a) => {
                self.load_temp(*a, "rax");
                self.line("xor rax, 1");
                self.store_temp(*t, "rax");
            }
            Inst::ToFloat(t, a) => {
                self.load_temp(*a, "rax");
                self.line("cvtsi2sd xmm0, rax");
                self.line(format!("movsd {}, xmm0", self.slot_temp(*t)));
            }
            Inst::ToInt(t, a) => {
                self.line(format!("movsd xmm0, {}", self.slot_temp(*a)));
                self.line("cvttsd2si rax, xmm0");
                self.store_temp(*t, "rax");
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
                self.line(format!("lea rax, [rip + {}]", mangle(name)));
                self.store_temp(*t, "rax");
            }
            Inst::CallIndirect(t, callee, args, arg_tys, ret) => {
                self.load_temp(*callee, "r10");
                self.line("mov r11, [r10]");
                let mut all_args = vec![*callee];
                all_args.extend(args.iter().copied());
                self.gen_call("r11", &all_args, arg_tys, *t, ret);
            }
            Inst::CallPtr(t, callee, args, arg_tys, ret) => {
                self.load_temp(*callee, "r11");
                self.gen_call("r11", args, arg_tys, *t, ret);
            }
            Inst::RtCall(t, name, args, ret) => {
                // Runtime ABI: values are 8-byte words. A Float
                // element/payload (list_push, list_get, box, ...)
                // travels as its bit pattern in an integer register
                // / rax, NOT in xmm. Only the float formatting
                // helpers and the channel *_float send variants
                // take a genuine xmm0 argument,
                // and only join_float returns one in xmm0.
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
                // print_float(xmm0=value, rdi=newline): value is float arg 0,
                // newline is int arg 1 -> register assignment handles both
                let ret_ty = if *ret == Type::Float && *name != "yev_rt_join_float" {
                    Type::Int
                } else {
                    ret.clone()
                };
                self.gen_call(name, args, &arg_tys, *t, &ret_ty);
            }
            Inst::GlobalLoad(t, name, _) => {
                self.line(format!(
                    "mov rax, [rip + {}]",
                    mangle(&format!("static${name}"))
                ));
                self.store_temp(*t, "rax");
            }
            Inst::GlobalStore(name, t) => {
                self.load_temp(*t, "rax");
                self.line(format!(
                    "mov [rip + {}], rax",
                    mangle(&format!("static${name}"))
                ));
            }
            Inst::DropLocal(l, ty) => {
                self.line(format!("mov rdi, {}", self.slot_local(*l)));
                let rt = match ty {
                    Type::Str => "yev_rt_drop_string",
                    Type::List(_) | Type::Array(_, _) => "yev_rt_drop_list",
                    _ => "yev_rt_drop_box",
                };
                self.line(format!("call {rt}"));
            }
            Inst::Br(l) => {
                self.line(format!("jmp .L{}_{l}", mangle(&self.f.name)));
            }
            Inst::BrCond(c, then_l, else_l) => {
                self.load_temp(*c, "rax");
                self.line("test rax, rax");
                self.line(format!("jnz .L{}_{then_l}", mangle(&self.f.name)));
                self.line(format!("jmp .L{}_{else_l}", mangle(&self.f.name)));
            }
            Inst::Ret(t, ret_ty) => {
                if let Some(t) = t {
                    if *ret_ty == Type::Float {
                        self.line(format!("movsd xmm0, {}", self.slot_temp(*t)));
                    } else {
                        self.load_temp(*t, "rax");
                    }
                } else {
                    self.line("xor eax, eax");
                }
                self.line("call yev_rt_depth_exit");
                self.line("leave");
                self.line("ret");
            }
        }
    }

    /// Normalize rax to the slot representation of an integer
    /// type after a wrapping operation: sign-extend signed
    /// values narrower than 64 bits, mask smaller unsigned ones.
    fn normalize_int(&mut self, ty: &Type) {
        let bits = ty.int_bits().unwrap_or(64);
        if bits >= 64 {
            return;
        }
        if ty.is_signed_int() {
            self.line(format!("shl rax, {}", 64 - bits));
            self.line(format!("sar rax, {}", 64 - bits));
        } else if bits == 32 {
            self.line("mov eax, eax");
        } else {
            self.line(format!("and rax, {}", (1i64 << bits) - 1));
        }
    }

    /// Range-check rax (an exact 64-bit result) against a
    /// narrower integer type, jumping to the overflow panic.
    fn check_int_range(&mut self, ty: &Type) {
        let (min, max) = ty.int_range().expect("integer type");
        if ty.is_signed_int() {
            self.line(format!("cmp rax, {max}"));
            self.line("jg yev_rt_overflow");
            self.line(format!("cmp rax, {min}"));
            self.line("jl yev_rt_overflow");
        } else {
            self.line(format!("mov r8, {max}"));
            self.line("cmp rax, r8");
            self.line("ja yev_rt_overflow");
        }
    }

    fn gen_bin(&mut self, t: Temp, op: BinOp, a: Temp, b: Temp, operand_ty: &Type) {
        let is_cmp = matches!(
            op,
            BinOp::Eq | BinOp::NotEq | BinOp::Lt | BinOp::Le | BinOp::Gt | BinOp::Ge
        );
        if *operand_ty == Type::Float32 {
            self.load_temp(a, "rax");
            self.line("movd xmm0, eax");
            self.load_temp(b, "rcx");
            self.line("movd xmm1, ecx");
            match op {
                BinOp::Add => self.line("addss xmm0, xmm1"),
                BinOp::Sub => self.line("subss xmm0, xmm1"),
                BinOp::Mul => self.line("mulss xmm0, xmm1"),
                BinOp::Div => self.line("divss xmm0, xmm1"),
                BinOp::Mod => {
                    // fmod is exact, so widening to f64, calling
                    // fmod and rounding back gives the exact
                    // Float32 remainder.
                    self.line("cvtss2sd xmm0, xmm0");
                    self.line("cvtss2sd xmm1, xmm1");
                    self.line("mov eax, 2");
                    self.line("call yev_rt_fmod");
                    self.line("cvtsd2ss xmm0, xmm0");
                }
                _ if is_cmp => {
                    self.line("comiss xmm0, xmm1");
                    let cc = match op {
                        BinOp::Eq => "sete",
                        BinOp::NotEq => "setne",
                        BinOp::Lt => "setb",
                        BinOp::Le => "setbe",
                        BinOp::Gt => "seta",
                        _ => "setae",
                    };
                    self.line(format!("{cc} al"));
                    if op == BinOp::NotEq {
                        self.line("setp cl");
                        self.line("or al, cl");
                    } else {
                        self.line("setnp cl");
                        self.line("and al, cl");
                    }
                    self.line("movzx eax, al");
                    self.store_temp(t, "rax");
                    return;
                }
                _ => {}
            }
            self.line("movd eax, xmm0");
            self.store_temp(t, "rax");
            return;
        }
        if *operand_ty == Type::Float {
            self.line(format!("movsd xmm0, {}", self.slot_temp(a)));
            self.line(format!("movsd xmm1, {}", self.slot_temp(b)));
            match op {
                BinOp::Add => self.line("addsd xmm0, xmm1"),
                BinOp::Sub => self.line("subsd xmm0, xmm1"),
                BinOp::Mul => self.line("mulsd xmm0, xmm1"),
                BinOp::Div => self.line("divsd xmm0, xmm1"),
                BinOp::Mod => {
                    // fmod via libm
                    self.line("mov eax, 2");
                    self.line("call yev_rt_fmod");
                }
                _ if is_cmp => {
                    self.line("comisd xmm0, xmm1");
                    let cc = match op {
                        BinOp::Eq => "sete",
                        BinOp::NotEq => "setne",
                        BinOp::Lt => "setb",
                        BinOp::Le => "setbe",
                        BinOp::Gt => "seta",
                        _ => "setae",
                    };
                    self.line(format!("{cc} al"));
                    // comisd sets PF when unordered (NaN): only
                    // != is true then; every other comparison is false.
                    if op == BinOp::NotEq {
                        self.line("setp cl");
                        self.line("or al, cl");
                    } else {
                        self.line("setnp cl");
                        self.line("and al, cl");
                    }
                    self.line("movzx eax, al");
                    self.store_temp(t, "rax");
                    return;
                }
                _ => {}
            }
            self.line(format!("movsd {}, xmm0", self.slot_temp(t)));
            return;
        }
        // Integer, Char and Bool operands live in the slot as
        // sign/zero-extended values, so 64-bit operations are
        // exact for narrower types and only the result needs a
        // range check.
        let bits = operand_ty.int_bits().unwrap_or(64);
        let signed = operand_ty.is_signed_int() || *operand_ty == Type::Char;
        self.load_temp(a, "rax");
        self.load_temp(b, "rcx");
        match op {
            BinOp::Add | BinOp::Sub | BinOp::Mul => {
                let mnemonic = match op {
                    BinOp::Add => "add",
                    BinOp::Sub => "sub",
                    _ => "imul",
                };
                if *operand_ty == Type::UInt64 && op == BinOp::Mul {
                    self.line("mul rcx");
                    self.line("test rdx, rdx");
                    self.line("jnz yev_rt_overflow");
                } else {
                    self.line(format!("{mnemonic} rax, rcx"));
                    if bits == 64 {
                        if signed {
                            self.line("jo yev_rt_overflow");
                        } else {
                            self.line("jb yev_rt_overflow");
                        }
                    } else {
                        self.check_int_range(operand_ty);
                    }
                }
            }
            BinOp::Div | BinOp::Mod => {
                self.line("test rcx, rcx");
                self.line("jz yev_rt_div_zero");
                if signed {
                    self.div_counter += 1;
                    let ok_label =
                        format!(".Ldiv_ok_{}_{}", mangle(&self.f.name), self.div_counter);
                    let (min, _) = operand_ty.int_range().unwrap_or((i64::MIN as i128, 0));
                    if min >= i32::MIN as i128 {
                        self.line(format!("cmp rax, {min}"));
                    } else {
                        self.line(format!("mov r8, {min}"));
                        self.line("cmp rax, r8");
                    }
                    self.line(format!("jne {ok_label}"));
                    self.line("cmp rcx, -1");
                    self.line("je yev_rt_overflow");
                    self.out.push_str(&format!("{ok_label}:\n"));
                    self.line("cqo");
                    self.line("idiv rcx");
                } else {
                    self.line("xor edx, edx");
                    self.line("div rcx");
                }
                if op == BinOp::Mod {
                    self.line("mov rax, rdx");
                }
            }
            BinOp::And | BinOp::BitAnd => self.line("and rax, rcx"),
            BinOp::Or | BinOp::BitOr => self.line("or rax, rcx"),
            BinOp::BitXor => self.line("xor rax, rcx"),
            BinOp::Shl | BinOp::Shr => {
                self.line(format!("cmp rcx, {bits}"));
                self.line("jae yev_rt_shift_overflow");
                if op == BinOp::Shl {
                    self.line("shl rax, cl");
                    self.normalize_int(operand_ty);
                } else if signed {
                    self.line("sar rax, cl");
                } else {
                    self.line("shr rax, cl");
                }
            }
            _ if is_cmp => {
                self.line("cmp rax, rcx");
                let cc = match (op, signed) {
                    (BinOp::Eq, _) => "sete",
                    (BinOp::NotEq, _) => "setne",
                    (BinOp::Lt, true) => "setl",
                    (BinOp::Le, true) => "setle",
                    (BinOp::Gt, true) => "setg",
                    (BinOp::Ge, true) => "setge",
                    (BinOp::Lt, false) => "setb",
                    (BinOp::Le, false) => "setbe",
                    (BinOp::Gt, false) => "seta",
                    _ => "setae",
                };
                self.line(format!("{cc} al"));
                self.line("movzx eax, al");
            }
            _ => {}
        }
        self.store_temp(t, "rax");
    }

    fn gen_bin_wrap(&mut self, t: Temp, op: BinOp, a: Temp, b: Temp, operand_ty: &Type) {
        self.load_temp(a, "rax");
        self.load_temp(b, "rcx");
        let mnemonic = match op {
            BinOp::Add => "add",
            BinOp::Sub => "sub",
            _ => "imul",
        };
        self.line(format!("{mnemonic} rax, rcx"));
        self.normalize_int(operand_ty);
        self.store_temp(t, "rax");
    }

    fn gen_bin_overflow(&mut self, t: Temp, op: BinOp, a: Temp, b: Temp, operand_ty: &Type) {
        let bits = operand_ty.int_bits().unwrap_or(64);
        self.load_temp(a, "rax");
        self.load_temp(b, "rcx");
        if *operand_ty == Type::UInt64 && op == BinOp::Mul {
            self.line("mul rcx");
            self.line("test rdx, rdx");
            self.line("setne al");
        } else {
            let mnemonic = match op {
                BinOp::Add => "add",
                BinOp::Sub => "sub",
                _ => "imul",
            };
            self.line(format!("{mnemonic} rax, rcx"));
            if bits == 64 {
                if operand_ty.is_signed_int() {
                    self.line("seto al");
                } else {
                    self.line("setb al");
                }
            } else if operand_ty.is_signed_int() {
                let (min, max) = operand_ty.int_range().expect("integer type");
                self.line(format!("cmp rax, {max}"));
                self.line("setg al");
                self.line(format!("cmp rax, {min}"));
                self.line("setl cl");
                self.line("or al, cl");
            } else {
                let (_, max) = operand_ty.int_range().expect("integer type");
                self.line(format!("mov r8, {max}"));
                self.line("cmp rax, r8");
                self.line("seta al");
            }
        }
        self.line("movzx eax, al");
        self.store_temp(t, "rax");
    }

    /// Checked explicit conversion. Panics through
    /// `yev_rt_conversion_overflow` when the value does not fit
    /// the target type (or is NaN/infinite for an integer
    /// target, or not a Unicode scalar for Char).
    fn gen_convert(&mut self, t: Temp, a: Temp, from: &Type, to: &Type) {
        if from == to {
            self.load_temp(a, "rax");
            self.store_temp(t, "rax");
            return;
        }
        // Integer/Char -> integer/Char: range check only; the
        // slot representation already matches.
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
            self.load_temp(a, "rax");
            if from_min < to_min {
                // Source can be negative; signed compare.
                if to_min >= i32::MIN as i128 {
                    self.line(format!("cmp rax, {to_min}"));
                } else {
                    self.line(format!("mov rcx, {to_min}"));
                    self.line("cmp rax, rcx");
                }
                self.line("jl yev_rt_conversion_overflow");
            }
            if from_max > to_max {
                if from.is_signed_int() {
                    if to_max <= i32::MAX as i128 {
                        self.line(format!("cmp rax, {to_max}"));
                    } else {
                        self.line(format!("mov rcx, {to_max}"));
                        self.line("cmp rax, rcx");
                    }
                    self.line("jg yev_rt_conversion_overflow");
                } else {
                    self.line(format!("mov rcx, {to_max}"));
                    self.line("cmp rax, rcx");
                    self.line("ja yev_rt_conversion_overflow");
                }
            }
            if *to == Type::Char {
                // Reject surrogates U+D800..U+DFFF.
                self.div_counter += 1;
                let ok = format!(".Lconv_char_{}_{}", mangle(&self.f.name), self.div_counter);
                self.line("cmp rax, 55296");
                self.line(format!("jb {ok}"));
                self.line("cmp rax, 57343");
                self.line("jbe yev_rt_conversion_overflow");
                self.out.push_str(&format!("{ok}:\n"));
            }
            self.store_temp(t, "rax");
            return;
        }
        // Integer -> Float/Float32 (round to nearest).
        if from.is_integer() && to.is_float() {
            self.load_temp(a, "rax");
            if *from == Type::UInt64 {
                // cvtsi2sd is signed; values with the top bit set
                // go through (x >> 1 | x & 1) * 2, which is
                // correctly rounded.
                self.div_counter += 1;
                let small = format!(".Lconv_u64_{}_{}", mangle(&self.f.name), self.div_counter);
                let done = format!(".Lconv_u64d_{}_{}", mangle(&self.f.name), self.div_counter);
                self.line("test rax, rax");
                self.line(format!("jns {small}"));
                self.line("mov rcx, rax");
                self.line("shr rcx, 1");
                self.line("and rax, 1");
                self.line("or rax, rcx");
                self.line("cvtsi2sd xmm0, rax");
                self.line("addsd xmm0, xmm0");
                self.line(format!("jmp {done}"));
                self.out.push_str(&format!("{small}:\n"));
                self.line("cvtsi2sd xmm0, rax");
                self.out.push_str(&format!("{done}:\n"));
            } else {
                self.line("cvtsi2sd xmm0, rax");
            }
            if *to == Type::Float {
                self.line(format!("movsd {}, xmm0", self.slot_temp(t)));
            } else {
                // Via f64 is correctly rounded for Float32:
                // intermediate precision 53 >= 2*24 + 2 makes
                // double rounding innocuous.
                self.line("cvtsd2ss xmm0, xmm0");
                self.line("movd eax, xmm0");
                self.store_temp(t, "rax");
            }
            return;
        }
        // Float32 -> Float (exact widening).
        if *from == Type::Float32 && *to == Type::Float {
            self.load_temp(a, "rax");
            self.line("movd xmm0, eax");
            self.line("cvtss2sd xmm0, xmm0");
            self.line(format!("movsd {}, xmm0", self.slot_temp(t)));
            return;
        }
        // Float -> Float32 (round to nearest, overflow to inf).
        if *from == Type::Float && *to == Type::Float32 {
            self.line(format!("movsd xmm0, {}", self.slot_temp(a)));
            self.line("cvtsd2ss xmm0, xmm0");
            self.line("movd eax, xmm0");
            self.store_temp(t, "rax");
            return;
        }
        // Float/Float32 -> integer: truncate toward zero, panic
        // on NaN, infinity or out-of-range.
        if from.is_float() && to.is_integer() {
            if *from == Type::Float32 {
                self.load_temp(a, "rax");
                self.line("movd xmm0, eax");
                self.line("cvtss2sd xmm0, xmm0");
            } else {
                self.line(format!("movsd xmm0, {}", self.slot_temp(a)));
            }
            let (min, max) = to.int_range().expect("integer type");
            // trunc(x) in [min, max] iff x > min - 1 and
            // x < max + 1, except Int whose min - 1 is not
            // representable: there x >= min is the exact bound.
            let (lower, lower_inclusive) = if *to == Type::Int {
                (min as f64, true)
            } else {
                ((min - 1) as f64, false)
            };
            let upper = (max + 1) as f64;
            self.line("comisd xmm0, xmm0");
            self.line("jp yev_rt_conversion_overflow");
            self.line(format!("mov rax, {}", lower.to_bits() as i64));
            self.line("movq xmm1, rax");
            self.line("comisd xmm0, xmm1");
            self.line(if lower_inclusive {
                "jb yev_rt_conversion_overflow"
            } else {
                "jbe yev_rt_conversion_overflow"
            });
            self.line(format!("mov rax, {}", upper.to_bits() as i64));
            self.line("movq xmm1, rax");
            self.line("comisd xmm0, xmm1");
            self.line("jae yev_rt_conversion_overflow");
            if *to == Type::UInt64 {
                // cvttsd2si is signed; split at 2^63.
                self.div_counter += 1;
                let small = format!(".Lconv_f64_{}_{}", mangle(&self.f.name), self.div_counter);
                let done = format!(".Lconv_f64d_{}_{}", mangle(&self.f.name), self.div_counter);
                self.line(format!(
                    "mov rax, {}",
                    (9223372036854775808.0f64).to_bits() as i64
                ));
                self.line("movq xmm1, rax");
                self.line("comisd xmm0, xmm1");
                self.line(format!("jb {small}"));
                self.line("subsd xmm0, xmm1");
                self.line("cvttsd2si rax, xmm0");
                self.line("mov rcx, -9223372036854775808");
                self.line("or rax, rcx");
                self.line(format!("jmp {done}"));
                self.out.push_str(&format!("{small}:\n"));
                self.line("cvttsd2si rax, xmm0");
                self.out.push_str(&format!("{done}:\n"));
            } else {
                self.line("cvttsd2si rax, xmm0");
            }
            self.store_temp(t, "rax");
            return;
        }
        // Unreachable for checker-validated conversions; copy
        // the slot so codegen stays total.
        self.load_temp(a, "rax");
        self.store_temp(t, "rax");
    }
}
