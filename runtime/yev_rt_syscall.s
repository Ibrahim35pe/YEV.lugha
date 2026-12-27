# YEV runtime (yev_rt_*) — x86_64 Linux, syscall-only, no libc.
# Assembled and linked by yevc itself (YEV assembler + linker, M3).
# String/List layout per ABI 0: { ptr, len, cap }, 8-byte elements.
# Allocator: mmap bump arena with size-class free bins
# and conservative mark-sweep arena freeing (see below).
    .intel_syntax noprefix
    .text

# ---- ignore SIGPIPE ----
# Writes to a closed socket must fail with EPIPE (which
# yev_rt_write_checked already reports), not kill the
# process. Arena freeing changed allocation timing enough
# to expose this in the HTTP/2 scheduler check: the peer
# closed after sending, and the server died with SIGPIPE
# writing WINDOW_UPDATE while buffered DATA remained.
    .globl yev_rt_ignore_sigpipe
yev_rt_ignore_sigpipe:
    sub rsp, 48
    mov qword ptr [rsp], 1
    mov qword ptr [rsp + 8], 0
    mov qword ptr [rsp + 16], 0
    mov qword ptr [rsp + 24], 0
    mov qword ptr [rsp + 32], 0
    mov rax, 13
    mov rdi, 13
    mov rsi, rsp
    xor edx, edx
    mov r10, 8
    syscall
    add rsp, 48
    ret

# ---- write_checked: rdi=fd, rsi=buf, rdx=len -> rax=bool ----
yev_rt_write_checked:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
.Lwc_loop:
    test r13, r13
    jz .Lwc_ok
    mov rax, 1
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r13
    syscall
    cmp rax, -4
    je .Lwc_loop
    test rax, rax
    jg .Lwc_advance
    test rax, rax
    jz .Lwc_fail
    call yev_w12_set_err
    jmp .Lwc_fail
.Lwc_advance:
    add r12, rax
    sub r13, rax
    jmp .Lwc_loop
.Lwc_ok:
    mov rax, 1
    jmp .Lwc_ret
.Lwc_fail:
    xor eax, eax
.Lwc_ret:
    pop r13
    pop r12
    pop rbx
    ret

# ---- send_checked: rdi=fd, rsi=buf, rdx=len -> rax=bool ----
# sendto with MSG_NOSIGNAL (16384): writing to a socket whose
# peer went away returns EPIPE instead of raising SIGPIPE,
# which would kill the whole process (a concurrent server
# must survive one client disconnecting mid-response).
yev_rt_send_checked:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
.Lsc_loop:
    test r13, r13
    jz .Lsc_ok
    mov rax, 44
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r13
    mov r10, 16384
    xor r8d, r8d
    xor r9d, r9d
    syscall
    cmp rax, -4
    je .Lsc_loop
    test rax, rax
    jg .Lsc_advance
    test rax, rax
    jz .Lsc_fail
    call yev_w12_set_err
    jmp .Lsc_fail
.Lsc_advance:
    add r12, rax
    sub r13, rax
    jmp .Lsc_loop
.Lsc_ok:
    mov rax, 1
    jmp .Lsc_ret
.Lsc_fail:
    xor eax, eax
.Lsc_ret:
    pop r13
    pop r12
    pop rbx
    ret

# ---- write_all: best-effort (printing) ----
yev_rt_write_all:
    jmp yev_rt_write_checked

# ---- die: rdi=C string message, exit 101 ----
yev_rt_die:
    push rdi
    call yev_rt_recover_panic_cstr
    pop rdi
yev_rt_die_fatal:
    push rbx
    mov rbx, rdi
    lea rsi, [rip + .Lstr_yev_prefix]
    mov rdi, 2
    mov rdx, 5
    call yev_rt_write_all
    xor edx, edx
.Ldie_len:
    cmp byte ptr [rbx + rdx], 0
    je .Ldie_write
    inc rdx
    jmp .Ldie_len
.Ldie_write:
    mov rdi, 2
    mov rsi, rbx
    call yev_rt_write_all
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 2
    mov rdx, 1
    call yev_rt_write_all
    mov rax, 231  # exit_group: whole process, not just this thread
    mov rdi, 101
    syscall

# ---- memcpy: rdi=dst, rsi=src, rdx=len ----
yev_rt_memcpy:
    xor ecx, ecx
.Lmc_loop:
    cmp rcx, rdx
    jae .Lmc_done
    mov al, [rsi + rcx]
    mov [rdi + rcx], al
    inc rcx
    jmp .Lmc_loop
.Lmc_done:
    ret

# ---- allocator: bump arena + size-class free bins + GC ----
# Closure batch 8 (arena freeing), batch 9 (threaded
# collection, coalescing, page/chunk return; same allocator
# in the syscall and libc runtimes). Blocks tile each mmap
# chunk contiguously: header 16 bytes before the payload,
# [size|flags][next_all]; flags bit0 = GC mark, bit1 =
# free. A free block threads its bin list through payload
# word 0. Allocation reuses a free block from the size
# bins (splitting a large remainder back into its bin)
# before bump-allocating, so freed arena space is reused
# instead of growing resident memory without bound.
#
# When bin misses show enough allocation churn since the
# last collection, a conservative mark-sweep runs: roots
# are the machine stacks of every registered thread (the
# collector's own plus every spawned thread, stopped with
# a SIGUSR2 handshake that copies their registers and
# parks them on a futex), the slot roots (spawn handle /
# closure boxes), and .bss outside the allocator's own
# internal globals. A word that points into a live block
# (start or interior) marks it; marked blocks' payload
# words are scanned transitively. Values are plain 8-byte
# slots with no pointer tagging, so conservative marking
# cannot miss a reachable block; it may only retain a dead
# block whose address happens to appear as data. SIGUSR2
# is reserved by the runtime for this handshake.
#
# Collection is skipped (bump + explicit-free reuse only,
# the previous behaviour) while a spawned thread is still
# registering, when no entry stack was recorded, after a
# fork (registry tids are stale), or if a thread does not
# park within the handshake deadline (then collection is
# disabled permanently rather than hanging). Moving
# compaction is not safe under conservative roots (an
# ambiguous word cannot be rewritten), so the sweep
# instead coalesces adjacent free blocks into single
# runs, returns page-aligned interiors of large free runs
# to the OS with MADV_DONTNEED, resets and releases an
# empty current chunk, and munmaps wholly empty
# non-current chunks.
#
# Pointer-to-block lookup uses a per-chunk granule table
# (one entry per 256 bytes, mmap'd beside the chunk):
# the entry names a block header at or before the
# granule, and blocks tile the chunk, so walking forward
# by block sizes reaches the containing block. Chunks
# where coalescing merged blocks get their granule table
# rebuilt during the sweep.
#
# Thread slot layout (320 bytes, 128 slots):
#   +0 state (0 empty, 2 running, 3 parked, 4 exited,
#      5 abandoned by a timed-out handshake)
#   +8 tid, +16 stack_top, +24 saved_rsp, +32 root box,
#   +40 park generation, +48 saved registers (23 words)

# Ticket lock around the allocator core (closure batch 13:
# strict FIFO, like the channel lock; the old 0/1/2 futex
# mutex let a thread allocating in a tight loop barge ahead
# of a queued waiter). yev_gc_mutex hands out tickets,
# yev_gc_mutex_serving is the ticket holding the lock.
# Collection runs under it, so the thread registry is stable
# while other threads are parked; a thread waiting for the
# lock is parked by the handshake like any other.
yev_gc_lock:
    push rbx
    lea rbx, [rip + yev_gc_mutex]
    mov rax, [rbx]
.Lgc_lock_ticket:
    lea rcx, [rax + 1]
    lock cmpxchg qword ptr [rbx], rcx
    jne .Lgc_lock_ticket
    lea rcx, [rip + yev_gc_mutex_serving]
    cmp rax, [rcx]
    je .Lgc_lock_done
    push r12
    push r13
    mov rbx, rcx
    mov r12, rax
    mov r13, 64
.Lgc_lock_spin:
    mov rax, [rbx]
    cmp rax, r12
    je .Lgc_lock_acquired
    pause
    dec r13
    jnz .Lgc_lock_spin
.Lgc_lock_wait:
    mov rax, [rbx]
    cmp rax, r12
    je .Lgc_lock_acquired
    mov edx, eax
    mov rdi, rbx
    xor esi, esi
    xor r10d, r10d
    mov rax, 202
    syscall
    jmp .Lgc_lock_wait
.Lgc_lock_acquired:
    pop r13
    pop r12
.Lgc_lock_done:
    pop rbx
    ret
yev_gc_unlock:
    lea rcx, [rip + yev_gc_mutex_serving]
    mov rax, [rcx]
    inc rax
    mov [rcx], rax
    lea rdi, [rip + yev_gc_mutex]
    cmp rax, [rdi]
    je .Lgc_unlock_done
    mov rdi, rcx
    mov esi, 1
    mov edx, 2147483647
    mov rax, 202
    syscall
.Lgc_unlock_done:
    ret

# bin index: rdi = size -> rax (0..127), clobbers rcx
yev_gc_bin_index:
    cmp rdi, 1024
    ja .Lgc_bi_large
    mov rax, rdi
    shr rax, 4
    dec rax
    ret
.Lgc_bi_large:
    xor eax, eax
    mov rcx, rdi
.Lgc_bi_loop:
    shr rcx, 1
    inc rax
    cmp rcx, 1
    ja .Lgc_bi_loop
    add rax, 54
    cmp rax, 127
    jbe .Lgc_bi_done
    mov rax, 127
.Lgc_bi_done:
    ret

# push free block: rdi = header. Preserves rbx, r12-r15.
yev_gc_bin_push:
    push rbx
    mov rbx, rdi
    mov rdi, [rbx]
    and rdi, -16
    call yev_gc_bin_index
    lea rcx, [rip + yev_gc_bins]
    mov rdx, [rcx + rax * 8]
    mov [rbx + 16], rdx
    mov [rcx + rax * 8], rbx
    pop rbx
    ret

# mark one root/payload word: rdi = word.
# Preserves rbx, r12-r15, rbp.
yev_gc_mark_word:
    mov rax, [rip + yev_gc_heap_lo]
    cmp rdi, rax
    jb .Lgc_mw_ret
    mov rax, [rip + yev_gc_heap_hi]
    cmp rdi, rax
    jae .Lgc_mw_ret
    xor r8d, r8d
    mov r9, [rip + yev_gc_nchunks]
    lea r10, [rip + yev_gc_chunks]
.Lgc_mw_chunk:
    cmp r8, r9
    jae .Lgc_mw_ret
    mov rax, r8
    shl rax, 5
    lea r11, [r10 + rax]
    cmp rdi, [r11]
    jb .Lgc_mw_next
    cmp rdi, [r11 + 16]
    jae .Lgc_mw_next
    mov rax, rdi
    sub rax, [r11]
    shr rax, 8
    mov rcx, [r11 + 24]
    lea r8, [rcx + rax * 8]
    mov rax, [r8]
    test rax, rax
    jz .Lgc_mw_ret
.Lgc_mw_walk:
    mov rcx, [rax]
    mov rdx, rcx
    and rdx, -16
    lea rsi, [rax + rdx + 16]
    cmp rdi, rsi
    jb .Lgc_mw_found
    mov rax, rsi
    cmp rax, [r11 + 16]
    jb .Lgc_mw_walk
    ret
.Lgc_mw_found:
    test rcx, 3
    jnz .Lgc_mw_ret
    or rcx, 1
    mov [rax], rcx
    mov rcx, [rip + yev_gc_mark_len]
    cmp rcx, [rip + yev_gc_mark_cap]
    jae .Lgc_mw_grow
    mov rdx, [rip + yev_gc_mark_stack]
    mov [rdx + rcx * 8], rax
    inc rcx
    mov [rip + yev_gc_mark_len], rcx
    ret
.Lgc_mw_grow:
    push rax
    push rdi
    mov rdi, [rip + yev_gc_mark_stack]
    mov rsi, [rip + yev_gc_mark_cap]
    shl rsi, 3
    lea rdx, [rsi + rsi]
    mov r10, 1
    xor r8d, r8d
    mov rax, 25
    syscall
    cmp rax, -4095
    jae .Lgc_mw_overflow
    mov [rip + yev_gc_mark_stack], rax
    mov rax, [rip + yev_gc_mark_cap]
    add rax, rax
    mov [rip + yev_gc_mark_cap], rax
    pop rdi
    pop rax
    mov rcx, [rip + yev_gc_mark_len]
    mov rdx, [rip + yev_gc_mark_stack]
    mov [rdx + rcx * 8], rax
    inc rcx
    mov [rip + yev_gc_mark_len], rcx
    ret
.Lgc_mw_overflow:
    pop rdi
    pop rax
    mov qword ptr [rip + yev_gc_overflow], 1
    ret
.Lgc_mw_next:
    inc r8
    jmp .Lgc_mw_chunk
.Lgc_mw_ret:
    ret

# SIGUSR2 stop-the-world handler. The kernel restores the
# interrupted context on sigreturn, so registers may be
# clobbered freely. Copies the interrupted registers and
# stack pointer into the thread's slot, parks on the slot
# state word, and self-resumes if the collection it parked
# for has ended (spurious or late signal).
yev_gc_stw_handler:
    cmp qword ptr [rip + yev_gc_collecting], 0
    je .Lgc_h_ret
    mov rax, 186
    syscall
    cmp rax, [rip + yev_gc_collector_tid]
    je .Lgc_h_ret
    mov rbx, rax
    lea r12, [rip + yev_gc_threads]
    xor ecx, ecx
.Lgc_h_find:
    cmp rcx, 128
    jae .Lgc_h_ret
    cmp [r12 + 8], rbx
    jne .Lgc_h_next
    cmp qword ptr [r12], 2
    je .Lgc_h_found
.Lgc_h_next:
    add r12, 320
    inc rcx
    jmp .Lgc_h_find
.Lgc_h_found:
    lea rsi, [rdx + 40]
    lea rdi, [r12 + 48]
    xor ecx, ecx
.Lgc_h_copy:
    cmp rcx, 23
    jae .Lgc_h_copied
    mov rax, [rsi + rcx * 8]
    mov [rdi + rcx * 8], rax
    inc rcx
    jmp .Lgc_h_copy
.Lgc_h_copied:
    mov rax, [rdx + 160]
    mov [r12 + 24], rax
    mov rax, 2
    mov rcx, 3
    lock cmpxchg [r12], rcx
    je .Lgc_h_park
    cmp qword ptr [r12], 5
    jne .Lgc_h_ret
    mov rax, 5
    mov rcx, 2
    lock cmpxchg [r12], rcx
    ret
.Lgc_h_park:
    sub rsp, 32
.Lgc_h_wait:
    cmp qword ptr [r12], 3
    jne .Lgc_h_wake
    cmp qword ptr [rip + yev_gc_collecting], 0
    je .Lgc_h_self_resume
    mov rax, [rip + yev_gc_collect_gen]
    cmp rax, [r12 + 40]
    jne .Lgc_h_self_resume
    mov qword ptr [rsp], 0
    mov qword ptr [rsp + 8], 100000000
    mov rax, 202
    mov rdi, r12
    xor esi, esi
    mov edx, 3
    mov r10, rsp
    syscall
    jmp .Lgc_h_wait
.Lgc_h_self_resume:
    mov rax, 3
    mov rcx, 2
    lock cmpxchg [r12], rcx
.Lgc_h_wake:
    add rsp, 32
.Lgc_h_ret:
    ret
yev_gc_stw_restorer:
    mov rax, 15
    syscall

# Install the SIGUSR2 handler once. Caller holds the
# allocator lock (or is the only thread). Failure disables
# collection; allocation continues with bin reuse.
yev_gc_install_handler:
    cmp qword ptr [rip + yev_gc_handler_ok], 0
    jne .Lgc_ih_ret
    sub rsp, 48
    lea rax, [rip + yev_gc_stw_handler]
    mov [rsp], rax
    mov qword ptr [rsp + 8], 335544324
    lea rax, [rip + yev_gc_stw_restorer]
    mov [rsp + 16], rax
    mov qword ptr [rsp + 24], 0
    mov rax, 13
    mov rdi, 12
    mov rsi, rsp
    xor edx, edx
    mov r10, 8
    syscall
    add rsp, 48
    test rax, rax
    jnz .Lgc_ih_fail
    mov rax, 39
    syscall
    mov [rip + yev_gc_pid], rax
    mov qword ptr [rip + yev_gc_handler_ok], 1
    ret
.Lgc_ih_fail:
    mov qword ptr [rip + yev_gc_disabled], 1
.Lgc_ih_ret:
    ret

# Register the current thread. rdi = stack_top, rsi = root
# box (spawn handle/closure, or 0 for main), rdx = 1 when
# this registration completes a spawn (decrements the
# starting count the spawner incremented). Caller holds
# the allocator lock. A full table disables collection.
yev_gc_register_locked:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    call yev_gc_install_handler
    lea rdx, [rip + yev_gc_threads]
    xor ecx, ecx
.Lgc_reg_find:
    cmp rcx, 128
    jae .Lgc_reg_full
    cmp qword ptr [rdx], 0
    je .Lgc_reg_use
    cmp qword ptr [rdx], 4
    je .Lgc_reg_use
    add rdx, 320
    inc rcx
    jmp .Lgc_reg_find
.Lgc_reg_use:
    mov [rdx + 16], rbx
    mov [rdx + 32], r12
    mov qword ptr [rdx + 24], 0
    mov rax, 186
    syscall
    mov [rdx + 8], rax
    mov rax, 2
    xchg [rdx], rax
    jmp .Lgc_reg_done
.Lgc_reg_full:
    mov qword ptr [rip + yev_gc_disabled], 1
.Lgc_reg_done:
    test r13, r13
    jz .Lgc_reg_ret
    lock dec qword ptr [rip + yev_gc_starting]
.Lgc_reg_ret:
    pop r13
    pop r12
    pop rbx
    ret

# Entry registration for the main thread; yev_stack_base
# must already hold the entry stack pointer.
    .globl yev_gc_init_main
yev_gc_init_main:
    cmp qword ptr [rip + yev_stack_base], 0
    je .Lgc_im_ret
    push rbx
    call yev_gc_lock
    mov rdi, [rip + yev_stack_base]
    xor esi, esi
    xor edx, edx
    call yev_gc_register_locked
    call yev_gc_unlock
    pop rbx
.Lgc_im_ret:
    ret

# Spawner: announce a thread that is about to exist so
# collection skips until it registers (or aborts).
    .globl yev_gc_spawn_begin
yev_gc_spawn_begin:
    lock inc qword ptr [rip + yev_gc_starting]
    ret
    .globl yev_gc_spawn_abort
yev_gc_spawn_abort:
    lock dec qword ptr [rip + yev_gc_starting]
    ret

# Spawned thread entry: rdi = stack_top, rsi = root box.
    .globl yev_gc_thread_register
yev_gc_thread_register:
    push rbx
    push r12
    mov rbx, rdi
    mov r12, rsi
    call yev_gc_lock
    mov rdi, rbx
    mov rsi, r12
    mov rdx, 1
    call yev_gc_register_locked
    call yev_gc_unlock
    pop r12
    pop rbx
    ret

# Spawned thread exit, after its result is stored in the
# root box and before the done flag is published. Never
# takes the allocator lock: the collector may hold it and
# be waiting for this thread to park or exit.
    .globl yev_gc_thread_exit
yev_gc_thread_exit:
    push rbx
    push r12
    mov rax, 186
    syscall
    mov rbx, rax
    lea r12, [rip + yev_gc_threads]
    xor ecx, ecx
.Lgc_te_find:
    cmp rcx, 128
    jae .Lgc_te_ret
    cmp [r12 + 8], rbx
    jne .Lgc_te_next
    cmp qword ptr [r12], 0
    je .Lgc_te_next
    cmp qword ptr [r12], 4
    je .Lgc_te_next
    mov rax, 4
    xchg [r12], rax
    jmp .Lgc_te_ret
.Lgc_te_next:
    add r12, 320
    inc rcx
    jmp .Lgc_te_find
.Lgc_te_ret:
    pop r12
    pop rbx
    ret

# Join: release the exited thread's slot (and its root)
# for reuse. rdi = root box.
    .globl yev_gc_thread_clear
yev_gc_thread_clear:
    push rbx
    push r12
    mov rbx, rdi
    call yev_gc_lock
    lea r12, [rip + yev_gc_threads]
    xor ecx, ecx
.Lgc_tc_find:
    cmp rcx, 128
    jae .Lgc_tc_done
    cmp [r12 + 32], rbx
    jne .Lgc_tc_next
    cmp qword ptr [r12], 4
    jne .Lgc_tc_next
    mov qword ptr [r12 + 32], 0
    mov qword ptr [r12 + 8], 0
    mov qword ptr [r12], 0
    jmp .Lgc_tc_done
.Lgc_tc_next:
    add r12, 320
    inc rcx
    jmp .Lgc_tc_find
.Lgc_tc_done:
    call yev_gc_unlock
    pop r12
    pop rbx
    ret

# Stop every other registered thread. Caller holds the
# allocator lock. Returns rax = 1 when all are parked (or
# exited), 0 to skip this collection. On handshake
# timeout the parked threads are resumed and collection
# is disabled permanently: a thread that cannot park
# (blocked signal, uninterruptible sleep) must not hang
# allocation forever.
yev_gc_stop_world:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 48
    cmp qword ptr [rip + yev_gc_starting], 0
    jne .Lgc_sw_skip
    call yev_gc_install_handler
    cmp qword ptr [rip + yev_gc_disabled], 0
    jne .Lgc_sw_skip
    mov rax, 39
    syscall
    cmp rax, [rip + yev_gc_pid]
    jne .Lgc_sw_forked
    mov rax, 186
    syscall
    mov rbx, rax
    mov [rip + yev_gc_collector_tid], rax
    lock inc qword ptr [rip + yev_gc_collect_gen]
    mov qword ptr [rip + yev_gc_collecting], 1
    # signal every running peer
    lea r12, [rip + yev_gc_threads]
    xor r13d, r13d
.Lgc_sw_signal:
    cmp r13, 128
    jae .Lgc_sw_wait_init
    cmp qword ptr [r12], 2
    jne .Lgc_sw_signal_next
    cmp [r12 + 8], rbx
    je .Lgc_sw_signal_next
    mov rax, [rip + yev_gc_collect_gen]
    mov [r12 + 40], rax
    mov rax, 234
    mov rdi, [rip + yev_gc_pid]
    mov rsi, [r12 + 8]
    mov rdx, 12
    syscall
    cmp rax, -3
    jne .Lgc_sw_signal_next
    mov rax, 4
    xchg [r12], rax
.Lgc_sw_signal_next:
    add r12, 320
    inc r13
    jmp .Lgc_sw_signal
.Lgc_sw_wait_init:
    mov rax, 228
    mov rdi, 1
    mov rsi, rsp
    syscall
    xor r14d, r14d
.Lgc_sw_wait:
    lea r12, [rip + yev_gc_threads]
    xor r13d, r13d
    xor r15d, r15d
.Lgc_sw_scan:
    cmp r13, 128
    jae .Lgc_sw_scan_done
    cmp qword ptr [r12], 2
    jne .Lgc_sw_scan_next
    cmp [r12 + 8], rbx
    je .Lgc_sw_scan_next
    mov r15, 1
.Lgc_sw_scan_next:
    add r12, 320
    inc r13
    jmp .Lgc_sw_scan
.Lgc_sw_scan_done:
    test r15, r15
    jz .Lgc_sw_ok
    inc r14
    cmp r14, 1024
    jb .Lgc_sw_yield
    xor r14d, r14d
    mov rax, 228
    mov rdi, 1
    lea rsi, [rsp + 16]
    syscall
    mov rax, [rsp + 16]
    sub rax, [rsp]
    cmp rax, 5
    ja .Lgc_sw_timeout
    jb .Lgc_sw_yield
    mov rax, [rsp + 24]
    cmp rax, [rsp + 8]
    jae .Lgc_sw_timeout
.Lgc_sw_yield:
    mov rax, 24
    syscall
    jmp .Lgc_sw_wait
.Lgc_sw_ok:
    mov rax, 1
    jmp .Lgc_sw_ret
.Lgc_sw_timeout:
    # Abandon unparked peers (their handler, if it ever
    # runs, resets the slot and returns), resume parked
    # ones, and never collect again.
    lea r12, [rip + yev_gc_threads]
    xor r13d, r13d
.Lgc_sw_abandon:
    cmp r13, 128
    jae .Lgc_sw_abandoned
    cmp [r12 + 8], rbx
    je .Lgc_sw_abandon_next
    mov rax, 2
    mov rcx, 5
    lock cmpxchg [r12], rcx
.Lgc_sw_abandon_next:
    add r12, 320
    inc r13
    jmp .Lgc_sw_abandon
.Lgc_sw_abandoned:
    mov qword ptr [rip + yev_gc_disabled], 1
    call yev_gc_resume_world
    xor eax, eax
    jmp .Lgc_sw_ret
.Lgc_sw_forked:
    mov qword ptr [rip + yev_gc_disabled], 1
.Lgc_sw_skip:
    xor eax, eax
.Lgc_sw_ret:
    add rsp, 48
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# Resume every parked thread.
yev_gc_resume_world:
    push rbx
    push r12
    push r13
    mov qword ptr [rip + yev_gc_collecting], 0
    lea r12, [rip + yev_gc_threads]
    xor r13d, r13d
.Lgc_rw_loop:
    cmp r13, 128
    jae .Lgc_rw_done
    cmp qword ptr [r12], 3
    jne .Lgc_rw_next
    mov rax, 2
    xchg [r12], rax
    mov rax, 202
    mov rdi, r12
    mov esi, 1
    mov edx, 2147483647
    syscall
.Lgc_rw_next:
    add r12, 320
    inc r13
    jmp .Lgc_rw_loop
.Lgc_rw_done:
    mov qword ptr [rip + yev_gc_collector_tid], 0
    pop r13
    pop r12
    pop rbx
    ret

# Flush one coalesced free run [rdi, rsi) into its bin,
# link it into the rebuilt all-blocks list (rdx head,
# returns new head in rax), and return its page-aligned
# interior to the OS when large. The header and bin link
# stay resident. Preserves rbx, r12-r15.
yev_gc_flush_free:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov rax, r12
    sub rax, rbx
    sub rax, 16
    or rax, 2
    mov [rbx], rax
    mov [rbx + 8], r13
    mov rdi, rbx
    call yev_gc_bin_push
    lea rax, [rbx + 24]
    add rax, 4095
    and rax, -4096
    mov rcx, r12
    and rcx, -4096
    sub rcx, rax
    cmp rcx, 65536
    jb .Lgc_ff_done
    mov rdi, rax
    mov rsi, rcx
    mov rdx, 4
    mov rax, 28
    syscall
.Lgc_ff_done:
    mov rax, rbx
    pop r13
    pop r12
    pop rbx
    ret

# conservative mark-sweep collection (see header note).
# Caller holds the allocator lock. Preserves rbx, r12-r15,
# rbp.
yev_gc_collect:
    mov rax, [rip + yev_gc_disabled]
    test rax, rax
    jnz .Lgc_ret0
    push rbx
    push r12
    push r13
    push r14
    push r15
    push rbp
    sub rsp, 104
    # own stack top: registered slot, else entry stack
    mov rax, 186
    syscall
    mov rbx, rax
    mov rax, [rip + yev_stack_base]
    mov [rsp + 88], rax
    lea r12, [rip + yev_gc_threads]
    xor ecx, ecx
.Lgc_own_find:
    cmp rcx, 128
    jae .Lgc_own_done
    cmp [r12 + 8], rbx
    jne .Lgc_own_next
    cmp qword ptr [r12], 2
    jne .Lgc_own_next
    mov rax, [r12 + 16]
    mov [rsp + 88], rax
    jmp .Lgc_own_done
.Lgc_own_next:
    add r12, 320
    inc rcx
    jmp .Lgc_own_find
.Lgc_own_done:
    cmp qword ptr [rsp + 88], 0
    je .Lgc_skip
    mov rax, [rip + yev_gc_mark_stack]
    test rax, rax
    jnz .Lgc_have_stack
    mov rax, 9
    xor edi, edi
    mov rsi, 16777216
    mov rdx, 3
    mov r10, 34
    mov r8, -1
    xor r9d, r9d
    syscall
    cmp rax, -4095
    jae .Lgc_no_stack
    mov [rip + yev_gc_mark_stack], rax
    mov qword ptr [rip + yev_gc_mark_cap], 2097152
.Lgc_have_stack:
    call yev_gc_stop_world
    test rax, rax
    jz .Lgc_skip
    mov qword ptr [rip + yev_gc_mark_len], 0
    mov qword ptr [rip + yev_gc_overflow], 0
    # roots: own machine stack
    lea r12, [rsp + 104]
    mov r13, [rsp + 88]
.Lgc_scan_stack:
    cmp r12, r13
    jae .Lgc_scan_threads
    mov rdi, [r12]
    call yev_gc_mark_word
    add r12, 8
    jmp .Lgc_scan_stack
    # roots: parked peers (registers + stack) and every
    # slot root box
.Lgc_scan_threads:
    lea rbx, [rip + yev_gc_threads]
    xor r14d, r14d
.Lgc_st_loop:
    cmp r14, 128
    jae .Lgc_scan_bss1
    cmp qword ptr [rbx], 0
    je .Lgc_st_next
    mov rdi, [rbx + 32]
    call yev_gc_mark_word
    cmp qword ptr [rbx], 3
    jne .Lgc_st_next
    lea r12, [rbx + 48]
    lea r13, [rbx + 232]
.Lgc_st_regs:
    cmp r12, r13
    jae .Lgc_st_stack_init
    mov rdi, [r12]
    call yev_gc_mark_word
    add r12, 8
    jmp .Lgc_st_regs
.Lgc_st_stack_init:
    mov r12, [rbx + 24]
    mov r13, [rbx + 16]
.Lgc_st_stack:
    cmp r12, r13
    jae .Lgc_st_next
    mov rdi, [r12]
    call yev_gc_mark_word
    add r12, 8
    jmp .Lgc_st_stack
.Lgc_st_next:
    add rbx, 320
    inc r14
    jmp .Lgc_st_loop
    # roots: .bss before the allocator internals
.Lgc_scan_bss1:
    lea r12, [rip + yev_bss_start]
    lea r13, [rip + yev_gc_internal_start]
.Lgc_scan_bss1_loop:
    cmp r12, r13
    jae .Lgc_scan_bss2
    mov rdi, [r12]
    call yev_gc_mark_word
    add r12, 8
    jmp .Lgc_scan_bss1_loop
    # roots: .bss after the allocator internals
.Lgc_scan_bss2:
    lea r12, [rip + yev_gc_internal_end]
    lea r13, [rip + yev_bss_end]
.Lgc_scan_bss2_loop:
    cmp r12, r13
    jae .Lgc_drain
    mov rdi, [r12]
    call yev_gc_mark_word
    add r12, 8
    jmp .Lgc_scan_bss2_loop
    # drain the mark stack, scanning payload words
.Lgc_drain:
    mov rax, [rip + yev_gc_mark_len]
    test rax, rax
    jz .Lgc_overflow_check
    dec rax
    mov [rip + yev_gc_mark_len], rax
    mov rcx, [rip + yev_gc_mark_stack]
    mov r14, [rcx + rax * 8]
    mov rax, [r14]
    and rax, -16
    lea r15, [r14 + rax + 16]
    add r14, 16
.Lgc_drain_loop:
    cmp r14, r15
    jae .Lgc_drain
    mov rdi, [r14]
    call yev_gc_mark_word
    add r14, 8
    jmp .Lgc_drain_loop
.Lgc_overflow_check:
    mov rax, [rip + yev_gc_overflow]
    test rax, rax
    jz .Lgc_sweep
    # Mark stack could not grow: rescan every marked
    # block's payload until a pass adds no overflow.
    mov qword ptr [rip + yev_gc_overflow], 0
    mov r12, [rip + yev_heap_all]
.Lgc_rescan:
    test r12, r12
    jz .Lgc_drain
    mov rbx, [r12 + 8]
    mov rax, [r12]
    test rax, 1
    jz .Lgc_rescan_next
    and rax, -16
    lea r15, [r12 + rax + 16]
    lea r14, [r12 + 16]
.Lgc_rescan_loop:
    cmp r14, r15
    jae .Lgc_rescan_next
    mov rdi, [r14]
    call yev_gc_mark_word
    add r14, 8
    jmp .Lgc_rescan_loop
.Lgc_rescan_next:
    mov r12, rbx
    jmp .Lgc_rescan
    # sweep: coalesce adjacent free blocks per chunk,
    # rebuild bins and the all-blocks list, return empty
    # chunks/pages to the OS.
    # locals: +0 chunk idx, +8 chunk ptr, +16 base,
    # +24 used_end, +32 p, +40 free_run, +48 dirty,
    # +56 any_live, +64 is_current, +72 live_total,
    # +80 all_new, +88 own stack top, +96 scratch
.Lgc_sweep:
    lea r12, [rip + yev_gc_bins]
    xor ecx, ecx
.Lgc_clear_bins:
    cmp rcx, 128
    jae .Lgc_sweep_init
    mov qword ptr [r12 + rcx * 8], 0
    inc rcx
    jmp .Lgc_clear_bins
.Lgc_sweep_init:
    mov qword ptr [rsp], 0
    mov qword ptr [rsp + 72], 0
    mov qword ptr [rsp + 80], 0
.Lgc_chunk_loop:
    mov rax, [rsp]
    cmp rax, [rip + yev_gc_nchunks]
    jae .Lgc_sweep_done
    lea rcx, [rip + yev_gc_chunks]
    mov rax, [rsp]
    shl rax, 5
    add rcx, rax
    mov [rsp + 8], rcx
    mov rax, [rcx]
    mov [rsp + 16], rax
    mov rax, [rcx + 16]
    mov [rsp + 24], rax
    mov qword ptr [rsp + 56], 0
    mov rax, [rsp + 16]
    mov [rsp + 32], rax
.Lgc_prescan:
    mov rax, [rsp + 32]
    cmp rax, [rsp + 24]
    jae .Lgc_prescan_done
    mov rcx, [rax]
    test rcx, 1
    jz .Lgc_prescan_next
    mov qword ptr [rsp + 56], 1
.Lgc_prescan_next:
    and rcx, -16
    add rax, rcx
    add rax, 16
    mov [rsp + 32], rax
    jmp .Lgc_prescan
.Lgc_prescan_done:
    mov qword ptr [rsp + 64], 0
    mov rax, [rsp + 8]
    cmp rax, [rip + yev_gc_cur_chunk]
    jne .Lgc_chunk_empty_check
    mov qword ptr [rsp + 64], 1
.Lgc_chunk_empty_check:
    cmp qword ptr [rsp + 56], 0
    jne .Lgc_chunk_walk_init
    mov rax, [rsp + 24]
    cmp rax, [rsp + 16]
    je .Lgc_chunk_next
    cmp qword ptr [rsp + 64], 0
    je .Lgc_chunk_munmap
    mov rax, [rsp + 24]
    sub rax, [rsp + 16]
    cmp rax, 16777216
    jb .Lgc_chunk_walk_init
    # empty current chunk: reset the bump pointer and
    # release its resident pages; it stays mapped for
    # reuse. Granule entries for the used range are
    # cleared so stale words cannot find old headers.
    mov rax, [rsp + 16]
    mov [rip + yev_heap_cur], rax
    mov rcx, [rsp + 8]
    mov [rcx + 16], rax
    mov rax, [rsp + 24]
    sub rax, [rsp + 16]
    shr rax, 8
    mov rcx, [rsp + 8]
    mov rcx, [rcx + 24]
    xor edx, edx
.Lgc_chunk_reset_granule:
    cmp rdx, rax
    ja .Lgc_chunk_reset_madvise
    mov qword ptr [rcx + rdx * 8], 0
    inc rdx
    jmp .Lgc_chunk_reset_granule
.Lgc_chunk_reset_madvise:
    mov rcx, [rsp + 8]
    mov rsi, [rcx + 8]
    sub rsi, [rcx]
    mov rdi, [rcx]
    mov rdx, 4
    mov rax, 28
    syscall
    jmp .Lgc_chunk_next
.Lgc_chunk_munmap:
    # wholly empty non-current chunk: unmap it and its
    # granule table, shift the chunk array down.
    mov rcx, [rsp + 8]
    mov rsi, [rcx + 8]
    sub rsi, [rcx]
    mov [rsp + 96], rsi
    mov rdi, [rcx]
    mov rax, 11
    syscall
    mov rcx, [rsp + 8]
    mov rdi, [rcx + 24]
    mov rsi, [rsp + 96]
    shr rsi, 5
    mov rax, 11
    syscall
    mov rax, [rip + yev_gc_nchunks]
    dec rax
    mov [rip + yev_gc_nchunks], rax
    mov rcx, [rsp]
.Lgc_chunk_shift:
    cmp rcx, [rip + yev_gc_nchunks]
    jae .Lgc_chunk_loop
    lea rdx, [rip + yev_gc_chunks]
    mov rax, rcx
    shl rax, 5
    lea rsi, [rdx + rax]
    lea rdi, [rsi + 32]
    mov rax, [rdi]
    mov [rsi], rax
    mov rax, [rdi + 8]
    mov [rsi + 8], rax
    mov rax, [rdi + 16]
    mov [rsi + 16], rax
    mov rax, [rdi + 24]
    mov [rsi + 24], rax
    # cur_chunk pointer follows its entry when shifted
    cmp [rip + yev_gc_cur_chunk], rdi
    jne .Lgc_chunk_shift_next
    mov [rip + yev_gc_cur_chunk], rsi
.Lgc_chunk_shift_next:
    inc rcx
    jmp .Lgc_chunk_shift
.Lgc_chunk_walk_init:
    mov qword ptr [rsp + 40], 0
    mov qword ptr [rsp + 48], 0
    mov rax, [rsp + 16]
    mov [rsp + 32], rax
.Lgc_walk:
    mov rax, [rsp + 32]
    cmp rax, [rsp + 24]
    jae .Lgc_walk_trailing
    mov rcx, [rax]
    mov rdx, rcx
    and rdx, -16
    lea rsi, [rax + rdx + 16]
    mov [rsp + 96], rsi
    test rcx, 1
    jz .Lgc_walk_free
    cmp qword ptr [rsp + 40], 0
    je .Lgc_walk_live
    mov rdi, [rsp + 40]
    mov rsi, [rsp + 32]
    mov rdx, [rsp + 80]
    call yev_gc_flush_free
    mov [rsp + 80], rax
    mov qword ptr [rsp + 40], 0
.Lgc_walk_live:
    mov rax, [rsp + 32]
    mov rcx, [rax]
    and rcx, -16
    mov [rax], rcx
    add rcx, 16
    add [rsp + 72], rcx
    mov rcx, [rsp + 80]
    mov [rax + 8], rcx
    mov [rsp + 80], rax
    jmp .Lgc_walk_next
.Lgc_walk_free:
    cmp qword ptr [rsp + 40], 0
    jne .Lgc_walk_merge
    mov rax, [rsp + 32]
    mov [rsp + 40], rax
    jmp .Lgc_walk_next
.Lgc_walk_merge:
    mov qword ptr [rsp + 48], 1
.Lgc_walk_next:
    mov rax, [rsp + 96]
    mov [rsp + 32], rax
    jmp .Lgc_walk
.Lgc_walk_trailing:
    cmp qword ptr [rsp + 40], 0
    je .Lgc_chunk_granule
    cmp qword ptr [rsp + 64], 0
    je .Lgc_trailing_flush
    mov rax, [rsp + 24]
    cmp rax, [rip + yev_heap_cur]
    jne .Lgc_trailing_flush
    # trailing free run in the current chunk returns to
    # the bump pointer; release its pages when large
    mov rax, [rsp + 40]
    mov [rip + yev_heap_cur], rax
    mov rcx, [rsp + 8]
    mov [rcx + 16], rax
    mov qword ptr [rsp + 48], 1
    mov rax, [rsp + 24]
    sub rax, [rsp + 40]
    cmp rax, 1048576
    jb .Lgc_chunk_granule
    mov rax, [rsp + 40]
    add rax, 24
    add rax, 4095
    and rax, -4096
    mov rcx, [rsp + 24]
    and rcx, -4096
    sub rcx, rax
    cmp rcx, 65536
    jb .Lgc_chunk_granule
    mov rdi, rax
    mov rsi, rcx
    mov rdx, 4
    mov rax, 28
    syscall
    jmp .Lgc_chunk_granule
.Lgc_trailing_flush:
    mov rdi, [rsp + 40]
    mov rsi, [rsp + 24]
    mov rdx, [rsp + 80]
    call yev_gc_flush_free
    mov [rsp + 80], rax
.Lgc_chunk_granule:
    cmp qword ptr [rsp + 48], 0
    je .Lgc_chunk_next
    # coalescing/trimming moved headers: rebuild this
    # chunk's granule table from the surviving blocks.
    # Zero up to the pre-trim used end ([rsp + 24]) so
    # stale entries in a trimmed trailing region cannot
    # send a later mark walk into payload bytes.
    mov rax, [rsp + 24]
    sub rax, [rsp + 16]
    shr rax, 8
    mov rcx, [rsp + 8]
    mov rcx, [rcx + 24]
    xor edx, edx
.Lgc_granule_zero:
    cmp rdx, rax
    ja .Lgc_granule_walk_init
    mov qword ptr [rcx + rdx * 8], 0
    inc rdx
    jmp .Lgc_granule_zero
.Lgc_granule_walk_init:
    mov rax, [rsp + 16]
    mov [rsp + 32], rax
.Lgc_granule_walk:
    mov rcx, [rsp + 8]
    mov rax, [rsp + 32]
    cmp rax, [rcx + 16]
    jae .Lgc_chunk_next
    mov rdx, [rax]
    and rdx, -16
    lea rsi, [rax + rdx + 16]
    mov [rsp + 96], rsi
    mov rcx, [rsp + 8]
    mov r10, [rcx + 24]
    mov rdx, rax
    sub rdx, [rsp + 16]
    shr rdx, 8
    lea r11, [rax + 14]
    mov rax, [rsp + 96]
    add r11, rax
    sub r11, [rsp + 32]
    sub r11, [rsp + 16]
    shr r11, 8
.Lgc_granule_set:
    cmp rdx, r11
    ja .Lgc_granule_next
    cmp qword ptr [r10 + rdx * 8], 0
    jne .Lgc_granule_set_next
    mov rax, [rsp + 32]
    mov [r10 + rdx * 8], rax
.Lgc_granule_set_next:
    inc rdx
    jmp .Lgc_granule_set
.Lgc_granule_next:
    mov rax, [rsp + 96]
    mov [rsp + 32], rax
    jmp .Lgc_granule_walk
.Lgc_chunk_next:
    inc qword ptr [rsp]
    jmp .Lgc_chunk_loop
.Lgc_sweep_done:
    mov rax, [rsp + 80]
    mov [rip + yev_heap_all], rax
    mov rax, [rsp + 72]
    mov [rip + yev_gc_live], rax
    mov qword ptr [rip + yev_gc_since], 0
    call yev_gc_resume_world
    add rsp, 104
    pop rbp
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
.Lgc_ret0:
    ret
.Lgc_skip:
    # Skipped (thread registering, no entry stack, or
    # handshake abort): retry after half the churn window
    # instead of on every allocation miss.
    mov rax, [rip + yev_gc_since]
    shr rax, 1
    mov [rip + yev_gc_since], rax
    add rsp, 104
    pop rbp
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
.Lgc_no_stack:
    # No mark stack: never collect again (safe fallback).
    mov qword ptr [rip + yev_gc_disabled], 1
    add rsp, 104
    pop rbp
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
yev_gc_collect_end:

# alloc_zero core: rdi = size -> rax = zeroed payload.
# Caller holds the allocator lock and has saved every
# register on the stack for the root scan.
yev_gc_alloc_core:
    push rbx
    push r12
    push r13
    push r14
    push r15
    push rbp
    push rax
    push rcx
    push rdx
    push rsi
    push rdi
    push r8
    push r9
    push r10
    push r11
    mov rbx, rdi
    add rbx, 15
    and rbx, -16
    cmp rbx, 16
    jae .Laz_size_ok
    mov rbx, 16
.Laz_size_ok:
    xor r15d, r15d
    # Churn-triggered collection even when a bin hit
    # would satisfy this allocation: splitting a large
    # coalesced run must not starve the collector.
    mov rax, [rip + yev_gc_disabled]
    test rax, rax
    jnz .Laz_search_bins
    mov rax, [rip + yev_gc_live]
    shr rax, 1
    add rax, 16777216
    mov rcx, [rip + yev_gc_since]
    cmp rcx, rax
    jbe .Laz_search_bins
    mov r15, 1
    push rbx
    call yev_gc_collect
    pop rbx
.Laz_search_bins:
    mov rdi, rbx
    call yev_gc_bin_index
    mov r12, rax
    lea r14, [rax + 4]
    cmp r14, 128
    jbe .Laz_bin_range_ok
    mov r14, 128
.Laz_bin_range_ok:
.Laz_bin_loop:
    cmp r12, r14
    jae .Laz_search_large
    lea r13, [rip + yev_gc_bins]
    lea r13, [r13 + r12 * 8]
    mov rcx, [r13]
    mov r10, 128
.Laz_block_loop:
    test rcx, rcx
    jz .Laz_next_bin
    mov rax, [rcx]
    and rax, -16
    cmp rax, rbx
    jae .Laz_found
    lea r13, [rcx + 16]
    mov rcx, [r13]
    dec r10
    jnz .Laz_block_loop
.Laz_next_bin:
    inc r12
    jmp .Laz_bin_loop
.Laz_found:
    # unlink rcx (size rax) from its bin
    mov rdx, [rcx + 16]
    mov [r13], rdx
    mov r14, rcx
    lea rdx, [rbx + 64]
    cmp rax, rdx
    jb .Laz_use_whole
    # split the remainder back into its bin
    lea r13, [r14 + rbx + 16]
    mov rcx, rax
    sub rcx, rbx
    sub rcx, 16
    mov rdx, rcx
    or rdx, 2
    mov [r13], rdx
    mov rdx, [r14 + 8]
    mov [r13 + 8], rdx
    mov [r14 + 8], r13
    mov [r14], rbx
    mov rdi, r13
    call yev_gc_bin_push
    mov rax, rbx
    jmp .Laz_zero
.Laz_use_whole:
    mov [r14], rax
.Laz_zero:
    # Point granule entries that start inside this
    # block straight at its header. Without this, a
    # mark walk for a block split from a coalesced run
    # traverses every earlier split (the gen-1 compile
    # was quadratic). Entries for the partial first
    # granule keep the earliest touching header.
    push rax
    xor r8d, r8d
    mov r9, [rip + yev_gc_nchunks]
    lea r10, [rip + yev_gc_chunks]
.Laz_gran_chunk:
    cmp r8, r9
    jae .Laz_gran_done
    mov rax, r8
    shl rax, 5
    lea r11, [r10 + rax]
    cmp r14, [r11]
    jb .Laz_gran_next
    cmp r14, [r11 + 16]
    jae .Laz_gran_next
    mov rcx, r14
    sub rcx, [r11]
    add rcx, 255
    shr rcx, 8
    mov rdx, [rsp]
    lea rdx, [r14 + rdx + 16]
    sub rdx, [r11]
    add rdx, 255
    shr rdx, 8
    mov rsi, [r11 + 24]
.Laz_gran_set:
    cmp rcx, rdx
    jae .Laz_gran_done
    mov [rsi + rcx * 8], r14
    inc rcx
    jmp .Laz_gran_set
.Laz_gran_next:
    inc r8
    jmp .Laz_gran_chunk
.Laz_gran_done:
    pop rax
    lea rcx, [r14 + 16]
    xor edx, edx
.Laz_zero_loop:
    cmp rdx, rax
    jae .Laz_account
    mov qword ptr [rcx + rdx], 0
    add rdx, 8
    jmp .Laz_zero_loop
.Laz_account:
    mov rax, [rip + yev_gc_since]
    lea rax, [rax + rbx + 16]
    mov [rip + yev_gc_since], rax
    lea rax, [r14 + 16]
    jmp .Laz_ret
    # Coalesced free runs sit in large bins; a small
    # allocation must be able to split one instead of
    # bump-allocating past it (batch 9: without this the
    # gen-1 compile grew past 4 GiB).
.Laz_search_large:
    cmp r12, 128
    jae .Laz_miss
    lea r13, [rip + yev_gc_bins]
    lea r13, [r13 + r12 * 8]
    mov rcx, [r13]
    mov r10, 128
.Laz_large_loop:
    test rcx, rcx
    jz .Laz_large_next
    mov rax, [rcx]
    and rax, -16
    cmp rax, rbx
    jae .Laz_found
    lea r13, [rcx + 16]
    mov rcx, [r13]
    dec r10
    jnz .Laz_large_loop
.Laz_large_next:
    inc r12
    jmp .Laz_search_large
.Laz_miss:
    test r15, r15
    jnz .Laz_bump
    mov r15, 1
    mov rax, [rip + yev_gc_disabled]
    test rax, rax
    jnz .Laz_bump
    # collect only after enough churn since the last one
    mov rax, [rip + yev_gc_live]
    shr rax, 1
    add rax, 16777216
    mov rcx, [rip + yev_gc_since]
    cmp rcx, rax
    jbe .Laz_bump
    call yev_gc_collect
    jmp .Laz_search_bins
.Laz_bump:
    mov rax, [rip + yev_heap_cur]
    test rax, rax
    jz .Laz_need_chunk
    lea rcx, [rax + rbx + 16]
    cmp rcx, [rip + yev_heap_end]
    ja .Laz_need_chunk
    mov [rip + yev_heap_cur], rcx
    mov rdx, [rip + yev_gc_cur_chunk]
    mov [rdx + 16], rcx
    mov r14, rax
    mov [r14], rbx
    mov rax, [rip + yev_heap_all]
    mov [r14 + 8], rax
    mov [rip + yev_heap_all], r14
    # granule table entries for this block
    mov rdx, [rip + yev_gc_cur_chunk]
    mov r10, [rdx + 24]
    mov rcx, r14
    sub rcx, [rdx]
    shr rcx, 8
    lea r11, [r14 + rbx + 15]
    sub r11, [rdx]
    shr r11, 8
.Laz_granule_loop:
    cmp rcx, r11
    ja .Laz_bump_zero
    cmp qword ptr [r10 + rcx * 8], 0
    jne .Laz_granule_next
    mov [r10 + rcx * 8], r14
.Laz_granule_next:
    inc rcx
    jmp .Laz_granule_loop
.Laz_bump_zero:
    mov rax, rbx
    jmp .Laz_zero
.Laz_need_chunk:
    test r15, r15
    jnz .Laz_new_chunk
    mov r15, 1
    mov rax, [rip + yev_gc_disabled]
    test rax, rax
    jnz .Laz_new_chunk
    call yev_gc_collect
    jmp .Laz_search_bins
.Laz_new_chunk:
    mov rax, [rip + yev_gc_nchunks]
    cmp rax, 64
    jae .Laz_oom
    mov r12, 1073741824
    lea rcx, [rbx + 8192]
    cmp rcx, r12
    jbe .Laz_chunk_size_ok
    mov r12, rcx
    add r12, 4095
    and r12, -4096
.Laz_chunk_size_ok:
    mov rax, 9
    xor edi, edi
    mov rsi, r12
    mov rdx, 3
    mov r10, 34
    mov r8, -1
    xor r9d, r9d
    syscall
    cmp rax, -4095
    jae .Laz_oom
    mov r13, rax
    mov rax, 9
    xor edi, edi
    mov rsi, r12
    shr rsi, 5
    mov rdx, 3
    mov r10, 34
    mov r8, -1
    xor r9d, r9d
    syscall
    cmp rax, -4095
    jae .Laz_oom
    lea rcx, [rip + yev_gc_chunks]
    mov rdx, [rip + yev_gc_nchunks]
    shl rdx, 5
    add rcx, rdx
    mov [rcx], r13
    lea rdx, [r13 + r12]
    mov [rcx + 8], rdx
    mov [rcx + 16], r13
    mov [rcx + 24], rax
    mov [rip + yev_gc_cur_chunk], rcx
    mov rax, [rip + yev_gc_nchunks]
    inc rax
    mov [rip + yev_gc_nchunks], rax
    mov [rip + yev_heap_cur], r13
    lea rax, [r13 + r12]
    mov [rip + yev_heap_end], rax
    mov rax, [rip + yev_gc_heap_lo]
    test rax, rax
    jz .Laz_lo_set
    cmp r13, rax
    jae .Laz_hi_check
.Laz_lo_set:
    mov [rip + yev_gc_heap_lo], r13
.Laz_hi_check:
    lea rax, [r13 + r12]
    cmp rax, [rip + yev_gc_heap_hi]
    jbe .Laz_bump
    mov [rip + yev_gc_heap_hi], rax
    jmp .Laz_bump
.Laz_oom:
    lea rdi, [rip + .Lmsg_oom]
    call yev_rt_die_fatal
.Laz_ret:
    pop r11
    pop r10
    pop r9
    pop r8
    pop rdi
    pop rsi
    pop rdx
    pop rcx
    add rsp, 8
    pop rbp
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# free core: rdi = payload pointer from the allocator.
# Double free is ignored; the block returns to its bin.
# Caller holds the allocator lock.
yev_gc_free_core:
    test rdi, rdi
    jz .Lf_done
    push rbx
    lea rbx, [rdi - 16]
    mov rax, [rbx]
    test rax, 2
    jnz .Lf_pop
    or rax, 2
    mov [rbx], rax
    mov rdi, rbx
    call yev_gc_bin_push
.Lf_pop:
    pop rbx
.Lf_done:
    ret

# ---- public allocator entry points ----
# Every register is saved on entry so the GC stack root
# scan sees any pointer a caller held only in a register.
    .globl yev_rt_alloc_zero
yev_rt_alloc_zero:
    push rbx
    push rax
    push rcx
    push rdx
    push rsi
    push rdi
    push r8
    push r9
    push r10
    push r11
    push r12
    push r13
    push r14
    push r15
    push rbp
    mov rbx, rdi
    call yev_gc_lock
    mov rdi, rbx
    call yev_gc_alloc_core
    mov rbx, rax
    call yev_gc_unlock
    mov rax, rbx
    pop rbp
    pop r15
    pop r14
    pop r13
    pop r12
    pop r11
    pop r10
    pop r9
    pop r8
    pop rdi
    pop rsi
    pop rdx
    pop rcx
    add rsp, 8
    pop rbx
    ret

    .globl yev_rt_free
yev_rt_free:
    push rbx
    push rax
    push rcx
    push rdx
    push rsi
    push rdi
    push r8
    push r9
    push r10
    push r11
    push r12
    push r13
    push r14
    push r15
    push rbp
    mov rbx, rdi
    call yev_gc_lock
    mov rdi, rbx
    call yev_gc_free_core
    call yev_gc_unlock
    pop rbp
    pop r15
    pop r14
    pop r13
    pop r12
    pop r11
    pop r10
    pop r9
    pop r8
    pop rdi
    pop rsi
    pop rdx
    pop rcx
    pop rax
    pop rbx
    ret

# realloc: rdi = old payload or 0, rsi = new size.
# Allocates zeroed, copies the smaller payload, frees old.
    .globl yev_rt_realloc
yev_rt_realloc:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    mov rdi, rsi
    call yev_rt_alloc_zero
    mov r13, rax
    test rbx, rbx
    jz .Lre_done
    mov rax, [rbx - 16]
    and rax, -16
    cmp rax, r12
    jbe .Lre_copy_init
    mov rax, r12
.Lre_copy_init:
    xor ecx, ecx
.Lre_copy:
    cmp rcx, rax
    jae .Lre_free
    mov dl, [rbx + rcx]
    mov [r13 + rcx], dl
    inc rcx
    jmp .Lre_copy
.Lre_free:
    mov rdi, rbx
    call yev_rt_free
.Lre_done:
    mov rax, r13
    pop r13
    pop r12
    pop rbx
    ret

    .section .bss
    .align 8
# Allocator internals are excluded from the GC root scan
# (they hold free-list/chunk/thread-slot pointers, not
# user roots; slot roots are scanned explicitly).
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

# ---- string_from: rdi=bytes, rsi=len -> rax=String* ----
    .globl yev_rt_string_from
yev_rt_string_from:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    mov edi, 24
    call yev_rt_alloc_zero
    mov r13, rax
    lea rdi, [r12 + 1]
    call yev_rt_alloc_zero
    mov [r13], rax
    mov [r13 + 8], r12
    mov [r13 + 16], r12
    mov rdi, rax
    mov rsi, rbx
    mov rdx, r12
    call yev_rt_memcpy
    mov rax, r13
    pop r13
    pop r12
    pop rbx
    ret

# ---- string_concat: rdi=a, rsi=b -> rax ----
    .globl yev_rt_string_concat
yev_rt_string_concat:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rsi
    mov edi, 24
    call yev_rt_alloc_zero
    mov r13, rax
    mov r14, [rbx + 8]
    add r14, [r12 + 8]
    lea rdi, [r14 + 1]
    call yev_rt_alloc_zero
    mov [r13], rax
    mov [r13 + 8], r14
    mov [r13 + 16], r14
    mov rdi, rax
    mov rsi, [rbx]
    mov rdx, [rbx + 8]
    call yev_rt_memcpy
    mov rdi, [r13]
    add rdi, [rbx + 8]
    mov rsi, [r12]
    mov rdx, [r12 + 8]
    call yev_rt_memcpy
    mov rax, r13
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# ---- string_eq: rdi=a, rsi=b -> rax=bool ----
    .globl yev_rt_string_eq
yev_rt_string_eq:
    mov rax, [rdi + 8]
    cmp rax, [rsi + 8]
    jne .Leq_no
    mov r8, [rdi]
    mov r9, [rsi]
    xor ecx, ecx
.Leq_loop:
    cmp rcx, rax
    jae .Leq_yes
    mov dl, [r8 + rcx]
    cmp dl, [r9 + rcx]
    jne .Leq_no
    inc rcx
    jmp .Leq_loop
.Leq_yes:
    mov rax, 1
    ret
.Leq_no:
    xor eax, eax
    ret

# ---- string_cmp: rdi=a, rsi=b -> rax=-1/0/1 (byte order) ----
    .globl yev_rt_string_cmp
yev_rt_string_cmp:
    mov r8, [rdi]
    mov r9, [rsi]
    mov rax, [rdi + 8]
    mov rcx, [rsi + 8]
    cmp rax, rcx
    jbe .Lcmp_min_ok
    mov rax, rcx
.Lcmp_min_ok:
    xor edx, edx
.Lcmp_loop:
    cmp rdx, rax
    jae .Lcmp_len
    movzx r10, byte ptr [r8 + rdx]
    movzx r11, byte ptr [r9 + rdx]
    cmp r10, r11
    jb .Lcmp_less
    ja .Lcmp_greater
    inc rdx
    jmp .Lcmp_loop
.Lcmp_len:
    mov rax, [rdi + 8]
    cmp rax, [rsi + 8]
    jb .Lcmp_less
    ja .Lcmp_greater
    xor eax, eax
    ret
.Lcmp_less:
    mov rax, -1
    ret
.Lcmp_greater:
    mov rax, 1
    ret

    .globl yev_rt_string_len
yev_rt_string_len:
    mov rax, [rdi + 8]
    ret

    .globl yev_rt_list_new
yev_rt_list_new:
    mov edi, 24
    jmp yev_rt_alloc_zero

# ---- list_push: rdi=list, rsi=value ----
    .globl yev_rt_list_push
yev_rt_list_push:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    mov rax, [rbx + 8]
    cmp rax, [rbx + 16]
    jb .Lpush_store
    mov r13, [rbx + 16]
    test r13, r13
    jnz .Lpush_double
    mov r13, 4
    jmp .Lpush_grow
.Lpush_double:
    shl r13, 1
.Lpush_grow:
    lea rdi, [r13 * 8]
    call yev_rt_alloc_zero
    mov rdi, rax
    mov rsi, [rbx]
    mov rdx, [rbx + 8]
    shl rdx, 3
    push rax
    call yev_rt_memcpy
    pop rax
    mov rdi, [rbx]
    mov [rbx], rax
    mov [rbx + 16], r13
    call yev_rt_free
.Lpush_store:
    mov rax, [rbx]
    mov rcx, [rbx + 8]
    mov [rax + rcx * 8], r12
    inc qword ptr [rbx + 8]
    xor eax, eax
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_list_len
yev_rt_list_len:
    mov rax, [rdi + 8]
    ret

yev_rt_list_bounds:
    cmp rsi, 0
    jl .Loob
    cmp rsi, [rdi + 8]
    jge .Loob
    ret
.Loob:
    lea rdi, [rip + .Lmsg_oob]
    call yev_rt_die

    .globl yev_rt_list_get
yev_rt_list_get:
    call yev_rt_list_bounds
    mov rax, [rdi]
    mov rax, [rax + rsi * 8]
    ret

    .globl yev_rt_list_set
yev_rt_list_set:
    call yev_rt_list_bounds
    mov rax, [rdi]
    mov [rax + rsi * 8], rdx
    xor eax, eax
    ret

    .globl yev_rt_list_elem_ptr
yev_rt_list_elem_ptr:
    call yev_rt_list_bounds
    mov rax, [rdi]
    lea rax, [rax + rsi * 8]
    ret

# ---- print_int: rdi=value, rsi=newline ----
    .globl yev_rt_print_int
yev_rt_print_int:
    push rbx
    push r12
    sub rsp, 40
    mov rbx, rsi
    lea r12, [rsp + 40]
    mov rax, rdi
    xor r8d, r8d
    test rax, rax
    jns .Lpi_digits
    mov r8, 1
    neg rax
.Lpi_digits:
    mov rcx, 10
.Lpi_loop:
    xor edx, edx
    div rcx
    add dl, 48
    dec r12
    mov [r12], dl
    test rax, rax
    jnz .Lpi_loop
    test r8, r8
    jz .Lpi_write
    dec r12
    mov byte ptr [r12], 45
.Lpi_write:
    lea rdx, [rsp + 40]
    sub rdx, r12
    mov rdi, 1
    mov rsi, r12
    call yev_rt_write_all
    test rbx, rbx
    jz .Lpi_done
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 1
    mov rdx, 1
    call yev_rt_write_all
.Lpi_done:
    add rsp, 40
    pop r12
    pop rbx
    ret

# ---- print_uint: rdi=value, rsi=newline ----
    .globl yev_rt_print_uint
yev_rt_print_uint:
    push rbx
    push r12
    sub rsp, 40
    mov rbx, rsi
    lea r12, [rsp + 40]
    mov rax, rdi
    mov rcx, 10
.Lpui_loop:
    xor edx, edx
    div rcx
    add dl, 48
    dec r12
    mov [r12], dl
    test rax, rax
    jnz .Lpui_loop
    lea rdx, [rsp + 40]
    sub rdx, r12
    mov rdi, 1
    mov rsi, r12
    call yev_rt_write_all
    test rbx, rbx
    jz .Lpui_done
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 1
    mov rdx, 1
    call yev_rt_write_all
.Lpui_done:
    add rsp, 40
    pop r12
    pop rbx
    ret

# ---- print_float: xmm0=value, rdi=newline ----
    .globl yev_rt_print_float
yev_rt_print_float:
    push rbx
    mov rbx, rdi
    call yev_rt_float_to_string
    mov rdi, rax
    mov rsi, rbx
    call yev_rt_print_string
    pop rbx
    ret

# ---- fmod: xmm0=a, xmm1=b -> xmm0=a - trunc(a/b)*b ----
    .globl yev_rt_fmod
yev_rt_fmod:
    movsd xmm2, xmm0
    divsd xmm2, xmm1
    roundsd xmm2, xmm2, 3
    mulsd xmm2, xmm1
    subsd xmm0, xmm2
    ret

# ---- print_bool: rdi=value, rsi=newline ----
    .globl yev_rt_print_bool
yev_rt_print_bool:
    push rbx
    mov rbx, rsi
    test rdi, rdi
    jz .Lpb_false
    lea rsi, [rip + .Lstr_true]
    mov rdx, 4
    jmp .Lpb_write
.Lpb_false:
    lea rsi, [rip + .Lstr_false]
    mov rdx, 5
.Lpb_write:
    mov rdi, 1
    call yev_rt_write_all
    test rbx, rbx
    jz .Lpb_done
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 1
    mov rdx, 1
    call yev_rt_write_all
.Lpb_done:
    pop rbx
    ret

# ---- print_string: rdi=String*, rsi=newline ----
    .globl yev_rt_print_string
yev_rt_print_string:
    push rbx
    mov rbx, rsi
    mov rdx, [rdi + 8]
    mov rsi, [rdi]
    mov rdi, 1
    call yev_rt_write_all
    test rbx, rbx
    jz .Lps_done
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 1
    mov rdx, 1
    call yev_rt_write_all
.Lps_done:
    pop rbx
    ret

# ---- panic: rdi=String* ----
    .globl yev_rt_panic
yev_rt_panic:
    push rdi
    call yev_rt_recover_panic_string
    pop rdi
    push rbx
    mov rbx, rdi
    lea rsi, [rip + .Lstr_panic_prefix]
    mov rdi, 2
    mov rdx, 11
    call yev_rt_write_all
    mov rdx, [rbx + 8]
    mov rsi, [rbx]
    mov rdi, 2
    call yev_rt_write_all
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 2
    mov rdx, 1
    call yev_rt_write_all
    mov rax, 231  # exit_group: whole process, not just this thread
    mov rdi, 101
    syscall

    .globl yev_rt_overflow
yev_rt_overflow:
    lea rdi, [rip + .Lmsg_overflow]
    jmp yev_rt_die
    .globl yev_rt_div_zero
yev_rt_div_zero:
    lea rdi, [rip + .Lmsg_div_zero]
    jmp yev_rt_die
    .globl yev_rt_shift_overflow
yev_rt_shift_overflow:
    lea rdi, [rip + .Lmsg_shift]
    jmp yev_rt_die
    .globl yev_rt_conversion_overflow
yev_rt_conversion_overflow:
    lea rdi, [rip + .Lmsg_conversion]
    jmp yev_rt_die

    .globl yev_rt_drop_string
yev_rt_drop_string:
    test rdi, rdi
    jz .Lds_done
    push rbx
    mov rbx, rdi
    mov rdi, [rbx]
    call yev_rt_free
    mov rdi, rbx
    call yev_rt_free
    pop rbx
.Lds_done:
    ret

    .globl yev_rt_drop_list
yev_rt_drop_list:
    test rdi, rdi
    jz .Ldl_done
    push rbx
    mov rbx, rdi
    mov rdi, [rbx]
    call yev_rt_free
    mov rdi, rbx
    call yev_rt_free
    pop rbx
.Ldl_done:
    ret

    .globl yev_rt_drop_box
yev_rt_drop_box:
    jmp yev_rt_free

    .section .rodata
.Lstr_yev_prefix:   .asciz "yev: "
.Lstr_panic_prefix: .asciz "yev panic: "
.Lstr_newline:      .asciz "\n"
.Lstr_minus:        .asciz "-"
.Lstr_dot:          .asciz "."
.Lstr_true:         .asciz "true"
.Lstr_false:        .asciz "false"
.Lmsg_oom:          .asciz "out of memory"
.Lmsg_oob:          .asciz "list index out of bounds"
.Lmsg_overflow:     .asciz "integer overflow"
.Lmsg_div_zero:     .asciz "division by zero"
.Lmsg_shift:        .asciz "shift amount out of range"
.Lmsg_conversion:   .asciz "conversion overflow"

# ---- M5 additions: files, args, exit, string byte/slice, eprint ----
    .text
    .globl yev_rt_exit
yev_rt_exit:
    mov rax, 231  # exit_group: whole process, not just this thread
    syscall

    .globl yev_rt_arg_count
yev_rt_arg_count:
    mov rax, [rip + yev_argc]
    ret

# arg: rdi=index -> rax=String* (empty if out of range)
    .globl yev_rt_arg
yev_rt_arg:
    push rbx
    cmp rdi, 0
    jl .Larg_empty
    cmp rdi, [rip + yev_argc]
    jge .Larg_empty
    mov rax, [rip + yev_argv]
    mov rbx, [rax + rdi * 8]
    xor esi, esi
.Larg_len:
    cmp byte ptr [rbx + rsi], 0
    je .Larg_make
    inc rsi
    jmp .Larg_len
.Larg_make:
    mov rdi, rbx
    call yev_rt_string_from
    pop rbx
    ret
.Larg_empty:
    lea rdi, [rip + .Lstr_empty]
    xor esi, esi
    call yev_rt_string_from
    pop rbx
    ret

# string_byte_at: rdi=String*, rsi=index -> rax=byte
    .globl yev_rt_string_byte_at
yev_rt_string_byte_at:
    cmp rsi, 0
    jl .Loob2
    cmp rsi, [rdi + 8]
    jge .Loob2
    mov rax, [rdi]
    movzx eax, byte ptr [rax + rsi]
    ret
.Loob2:
    lea rdi, [rip + .Lmsg_oob]
    call yev_rt_die

# string_slice: rdi=String*, rsi=start, rdx=end -> rax=String*
    .globl yev_rt_string_slice
yev_rt_string_slice:
    cmp rsi, 0
    jl .Loob2
    cmp rdx, rsi
    jl .Loob2
    cmp rdx, [rdi + 8]
    jg .Loob2
    mov rax, [rdi]
    lea rdi, [rax + rsi]
    sub rdx, rsi
    mov rsi, rdx
    jmp yev_rt_string_from

# read_file: rdi=path String* -> rax=Result<String,String> box
# Reads until EOF (works for /proc where st_size is 0); a directory
# or any read error is Err, never a silent empty Ok.
    .globl yev_rt_read_file
yev_rt_read_file:
    push rbx
    push r12
    push r13
    push r14
    push r15
    mov rbx, rdi
    mov rax, 2
    mov rdi, [rbx]
    xor esi, esi
    xor edx, edx
    syscall
    test rax, rax
    js .Lrf_err
    mov r12, rax
    # fstat: reject directories (S_IFMT == S_IFDIR)
    sub rsp, 144
    mov rax, 5
    mov rdi, r12
    mov rsi, rsp
    syscall
    test rax, rax
    js .Lrf_close_err_stack
    mov eax, [rsp + 24]
    and eax, 61440
    cmp eax, 16384
    je .Lrf_close_err_stack
    add rsp, 144
    # buffer: r13=ptr, r14=len, r15=cap
    mov edi, 4096
    call yev_rt_alloc_zero
    mov r13, rax
    xor r14d, r14d
    mov r15, 4096
.Lrf_loop:
    cmp r14, r15
    jb .Lrf_read
    # grow x2
    mov rdi, r15
    shl rdi, 1
    call yev_rt_alloc_zero
    mov rdi, rax
    mov rsi, r13
    mov rdx, r14
    push rax
    call yev_rt_memcpy
    pop rax
    mov rdi, r13
    mov r13, rax
    shl r15, 1
    call yev_rt_free
.Lrf_read:
    mov rax, 0
    mov rdi, r12
    lea rsi, [r13 + r14]
    mov rdx, r15
    sub rdx, r14
    syscall
    cmp rax, -4
    je .Lrf_read
    test rax, rax
    js .Lrf_close_err
    jz .Lrf_eof
    add r14, rax
    jmp .Lrf_loop
.Lrf_eof:
    mov rax, 3
    mov rdi, r12
    syscall
    mov edi, 24
    call yev_rt_alloc_zero
    mov [rax], r13
    mov [rax + 8], r14
    mov [rax + 16], r15
    mov rbx, rax
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 0
    mov [rax + 8], rbx
    jmp .Lrf_ret
.Lrf_close_err_stack:
    add rsp, 144
.Lrf_close_err:
    mov rax, 3
    mov rdi, r12
    syscall
.Lrf_err:
    lea rdi, [rip + .Lmsg_cannot_read]
    mov rsi, 16
    call yev_rt_string_from
    mov rbx, rax
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 1
    mov [rax + 8], rbx
.Lrf_ret:
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# write_file: rdi=path, rsi=contents -> rax=bool (false on any
# write or close error, e.g. /dev/full)
    .globl yev_rt_write_file
yev_rt_write_file:
    push rbx
    push r12
    push r13
    mov rbx, rsi
    mov rax, 2
    mov rdi, [rdi]
    mov rsi, 577
    mov rdx, 420
    syscall
    test rax, rax
    js .Lwf_fail
    mov r12, rax
    mov rdi, rax
    mov rsi, [rbx]
    mov rdx, [rbx + 8]
    call yev_rt_write_checked
    mov r13, rax
    mov rax, 3
    mov rdi, r12
    syscall
    test rax, rax
    jz .Lwf_close_ok
    xor r13d, r13d
.Lwf_close_ok:
    mov rax, r13
    pop r13
    pop r12
    pop rbx
    ret
.Lwf_fail:
    xor eax, eax
    pop r13
    pop r12
    pop rbx
    ret

# eprint variants: temporarily swap fd by duplicating print logic via
# a global fd override is complex; implement string/int/bool directly.
    .globl yev_rt_eprint_string
yev_rt_eprint_string:
    push rbx
    mov rbx, rsi
    mov rdx, [rdi + 8]
    mov rsi, [rdi]
    mov rdi, 2
    call yev_rt_write_all
    test rbx, rbx
    jz .Lpes_done
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 2
    mov rdx, 1
    call yev_rt_write_all
.Lpes_done:
    pop rbx
    ret

    .globl yev_rt_eprint_int
yev_rt_eprint_int:
    # reuse print_int but it writes fd 1; duplicate minimal logic via
    # converting to string in a stack buffer is print_int's job, so
    # fall back: write via print_int is wrong fd. Implement inline:
    push rbx
    push r12
    sub rsp, 40
    mov rbx, rsi
    lea r12, [rsp + 40]
    mov rax, rdi
    xor r8d, r8d
    test rax, rax
    jns .Lpei_digits
    mov r8, 1
    neg rax
.Lpei_digits:
    mov rcx, 10
.Lpei_loop:
    xor edx, edx
    div rcx
    add dl, 48
    dec r12
    mov [r12], dl
    test rax, rax
    jnz .Lpei_loop
    test r8, r8
    jz .Lpei_write
    dec r12
    mov byte ptr [r12], 45
.Lpei_write:
    lea rdx, [rsp + 40]
    sub rdx, r12
    mov rdi, 2
    mov rsi, r12
    call yev_rt_write_all
    test rbx, rbx
    jz .Lpei_done
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 2
    mov rdx, 1
    call yev_rt_write_all
.Lpei_done:
    add rsp, 40
    pop r12
    pop rbx
    ret

    .globl yev_rt_eprint_uint
yev_rt_eprint_uint:
    push rbx
    push r12
    sub rsp, 40
    mov rbx, rsi
    lea r12, [rsp + 40]
    mov rax, rdi
    mov rcx, 10
.Lpeui_loop:
    xor edx, edx
    div rcx
    add dl, 48
    dec r12
    mov [r12], dl
    test rax, rax
    jnz .Lpeui_loop
    lea rdx, [rsp + 40]
    sub rdx, r12
    mov rdi, 2
    mov rsi, r12
    call yev_rt_write_all
    test rbx, rbx
    jz .Lpeui_done
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 2
    mov rdx, 1
    call yev_rt_write_all
.Lpeui_done:
    add rsp, 40
    pop r12
    pop rbx
    ret

    .globl yev_rt_eprint_bool
yev_rt_eprint_bool:
    push rbx
    mov rbx, rsi
    test rdi, rdi
    jz .Lpeb_false
    lea rsi, [rip + .Lstr_true]
    mov rdx, 4
    jmp .Lpeb_write
.Lpeb_false:
    lea rsi, [rip + .Lstr_false]
    mov rdx, 5
.Lpeb_write:
    mov rdi, 2
    call yev_rt_write_all
    test rbx, rbx
    jz .Lpeb_done
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 2
    mov rdx, 1
    call yev_rt_write_all
.Lpeb_done:
    pop rbx
    ret

    .globl yev_rt_eprint_float
yev_rt_eprint_float:
    push rbx
    mov rbx, rdi
    call yev_rt_float_to_string
    mov rdi, rax
    mov rsi, rbx
    call yev_rt_eprint_string
    pop rbx
    ret

    # ---- M8 network engine: TCP client via syscalls ----
    .globl yev_rt_tcp_connect
yev_rt_tcp_connect:
    jmp yev_w12_tcp_connect_impl

    .globl yev_rt_tcp_send
yev_rt_tcp_send:
    # rdi = fd, rsi = &String -> Bool (MSG_NOSIGNAL: a
    # disconnected peer is EPIPE, never SIGPIPE death)
    mov rdx, [rsi + 8]
    mov rsi, [rsi]
    jmp yev_rt_send_checked

    .globl yev_rt_tcp_recv
yev_rt_tcp_recv:
    # rdi = fd -> String (one read, up to 4096 bytes)
    push rbx
    push r12
    sub rsp, 4104
    mov rbx, rdi
    mov rax, 0
    mov rsi, rsp
    mov rdx, 4096
    syscall
    test rax, rax
    jns .Ltcp_recv_ok
    call yev_w12_set_err
    xor rax, rax
.Ltcp_recv_ok:
    mov r12, rax
    mov rdi, rsp
    mov rsi, rax
    call yev_rt_string_from
    add rsp, 4104
    pop r12
    pop rbx
    ret

    .globl yev_rt_tcp_close
yev_rt_tcp_close:
    mov rax, 3
    syscall
    test rax, rax
    jnz .Ltcp_close_fail
    mov rax, 1
    ret
.Ltcp_close_fail:
    xor rax, rax
    ret


# ---- to_string conversions ----
    .globl yev_rt_string_clone
yev_rt_string_clone:
    mov rsi, [rdi + 8]
    mov rdi, [rdi]
    jmp yev_rt_string_from

    .globl yev_rt_bool_to_string
yev_rt_bool_to_string:
    test rdi, rdi
    jz .Lbts_false
    lea rdi, [rip + .Lstr_true]
    mov rsi, 4
    jmp yev_rt_string_from
.Lbts_false:
    lea rdi, [rip + .Lstr_false]
    mov rsi, 5
    jmp yev_rt_string_from

    .globl yev_rt_int_to_string
yev_rt_int_to_string:
    push rbx
    push r12
    sub rsp, 40
    lea r12, [rsp + 40]
    mov rax, rdi
    xor r8d, r8d
    test rax, rax
    jns .Lits_digits
    mov r8, 1
    neg rax
.Lits_digits:
    mov rcx, 10
.Lits_loop:
    xor edx, edx
    div rcx
    add dl, 48
    dec r12
    mov [r12], dl
    test rax, rax
    jnz .Lits_loop
    test r8, r8
    jz .Lits_make
    dec r12
    mov byte ptr [r12], 45
.Lits_make:
    lea rsi, [rsp + 40]
    sub rsi, r12
    mov rdi, r12
    call yev_rt_string_from
    add rsp, 40
    pop r12
    pop rbx
    ret
    .globl yev_rt_uint_to_string
yev_rt_uint_to_string:
    push rbx
    push r12
    sub rsp, 40
    lea r12, [rsp + 40]
    mov rax, rdi
    mov rcx, 10
.Luics_loop:
    xor edx, edx
    div rcx
    add dl, 48
    dec r12
    mov [r12], dl
    test rax, rax
    jnz .Luics_loop
    lea rsi, [rsp + 40]
    sub rsi, r12
    mov rdi, r12
    call yev_rt_string_from
    add rsp, 40
    pop r12
    pop rbx
    ret
# ---- float_to_string: xmm0=value -> rax=String* ----
# Format: inf / -inf / NaN; plain decimal with up to 6 fractional
# digits (rounded, trailing zeros trimmed) for 1e-4 <= |x| < 1e16;
# scientific mantissa (up to 6 fractional digits) otherwise.
    .globl yev_rt_float_to_string
yev_rt_float_to_string:
    push rbx
    push r12
    push r13
    push r14
    sub rsp, 128
    movsd [rsp], xmm0
    lea rbx, [rsp + 64]
    mov rax, [rsp]
    mov r12, rax
    shr r12, 63
    mov rcx, rax
    shr rcx, 52
    and rcx, 2047
    cmp rcx, 2047
    je .Lfts_special
    mov rax, [rsp]
    mov rcx, 9223372036854775807
    and rax, rcx
    test rax, rax
    jz .Lfts_zero
    # abs value at [rsp+8]
    mov [rsp + 8], rax
    test r12, r12
    jz .Lfts_sign_done
    mov byte ptr [rbx], 45
    inc rbx
.Lfts_sign_done:
    movsd xmm0, [rsp + 8]
    mov rax, 4547007122018943789
    movq xmm1, rax
    comisd xmm0, xmm1
    jb .Lfts_sci
    mov rax, 4846369599423283200
    movq xmm1, rax
    comisd xmm0, xmm1
    jae .Lfts_sci
    # plain: int part and rounded 6-digit fraction
    cvttsd2si r13, xmm0
    cvtsi2sd xmm1, r13
    subsd xmm0, xmm1
    mov rax, 4696837146684686336
    movq xmm1, rax
    mulsd xmm0, xmm1
    mov rax, 4602678819172646912
    movq xmm1, rax
    addsd xmm0, xmm1
    cvttsd2si r14, xmm0
    cmp r14, 1000000
    jb .Lfts_plain_int
    inc r13
    xor r14d, r14d
.Lfts_plain_int:
    mov rax, r13
    call .Lfts_append_uint
    test r14, r14
    jz .Lfts_make
    mov byte ptr [rbx], 46
    inc rbx
    # six fraction digits at rsp+96, trim trailing zeros
    mov rax, r14
    mov rcx, 10
    mov r8, 6
.Lfts_frac_digits:
    xor edx, edx
    div rcx
    add dl, 48
    dec r8
    mov [rsp + 96 + r8], dl
    test r8, r8
    jnz .Lfts_frac_digits
    mov rdx, 6
.Lfts_frac_trim:
    cmp rdx, 1
    jbe .Lfts_frac_copy
    cmp byte ptr [rsp + 96 + rdx - 1], 48
    jne .Lfts_frac_copy
    dec rdx
    jmp .Lfts_frac_trim
.Lfts_frac_copy:
    xor ecx, ecx
.Lfts_frac_loop:
    cmp rcx, rdx
    jae .Lfts_make
    mov al, [rsp + 96 + rcx]
    mov [rbx], al
    inc rbx
    inc rcx
    jmp .Lfts_frac_loop
.Lfts_sci:
    movsd xmm0, [rsp + 8]
    xor r13d, r13d
    mov rax, 4621819117588971520
    movq xmm2, rax
.Lfts_norm_hi:
    comisd xmm0, xmm2
    jb .Lfts_norm_lo
    divsd xmm0, xmm2
    inc r13
    jmp .Lfts_norm_hi
.Lfts_norm_lo:
    mov rax, 4607182418800017408
    movq xmm1, rax
    comisd xmm0, xmm1
    jae .Lfts_mantissa
    mulsd xmm0, xmm2
    dec r13
    jmp .Lfts_norm_lo
.Lfts_mantissa:
    mov rax, 4696837146684686336
    movq xmm1, rax
    mulsd xmm0, xmm1
    mov rax, 4602678819172646912
    movq xmm1, rax
    addsd xmm0, xmm1
    cvttsd2si r14, xmm0
    cmp r14, 10000000
    jb .Lfts_sci_digits
    mov r14, 1000000
    inc r13
.Lfts_sci_digits:
    mov rax, r14
    mov rcx, 10
    mov r8, 7
.Lfts_sci_digit_loop:
    xor edx, edx
    div rcx
    add dl, 48
    dec r8
    mov [rsp + 96 + r8], dl
    test r8, r8
    jnz .Lfts_sci_digit_loop
    mov al, [rsp + 96]
    mov [rbx], al
    inc rbx
    mov rdx, 7
.Lfts_sci_trim:
    cmp rdx, 2
    jbe .Lfts_sci_frac
    cmp byte ptr [rsp + 96 + rdx - 1], 48
    jne .Lfts_sci_frac
    dec rdx
    jmp .Lfts_sci_trim
.Lfts_sci_frac:
    cmp rdx, 2
    jb .Lfts_sci_exp
    cmp byte ptr [rsp + 97], 48
    jne .Lfts_sci_dot
    cmp rdx, 2
    je .Lfts_sci_exp
.Lfts_sci_dot:
    mov byte ptr [rbx], 46
    inc rbx
    mov rcx, 1
.Lfts_sci_copy:
    cmp rcx, rdx
    jae .Lfts_sci_exp
    mov al, [rsp + 96 + rcx]
    mov [rbx], al
    inc rbx
    inc rcx
    jmp .Lfts_sci_copy
.Lfts_sci_exp:
    mov byte ptr [rbx], 101
    inc rbx
    test r13, r13
    jns .Lfts_sci_exp_num
    mov byte ptr [rbx], 45
    inc rbx
    neg r13
.Lfts_sci_exp_num:
    mov rax, r13
    call .Lfts_append_uint
    jmp .Lfts_make
.Lfts_special:
    mov rax, [rsp]
    mov rcx, 4503599627370495
    and rax, rcx
    test rax, rax
    jnz .Lfts_nan
    test r12, r12
    jz .Lfts_inf
    mov byte ptr [rbx], 45
    inc rbx
.Lfts_inf:
    mov byte ptr [rbx], 105
    mov byte ptr [rbx + 1], 110
    mov byte ptr [rbx + 2], 102
    add rbx, 3
    jmp .Lfts_make
.Lfts_nan:
    mov byte ptr [rbx], 78
    mov byte ptr [rbx + 1], 97
    mov byte ptr [rbx + 2], 78
    add rbx, 3
    jmp .Lfts_make
.Lfts_zero:
    test r12, r12
    jz .Lfts_zero_digit
    mov byte ptr [rbx], 45
    inc rbx
.Lfts_zero_digit:
    mov byte ptr [rbx], 48
    inc rbx
.Lfts_make:
    lea rdi, [rsp + 64]
    mov rsi, rbx
    sub rsi, rdi
    call yev_rt_string_from
    add rsp, 128
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
# append unsigned rax at rbx, advancing rbx; clobbers rax,rcx,rdx,r8
.Lfts_append_uint:
    lea r8, [rsp + 32]
    mov rcx, 10
    test rax, rax
    jnz .Lfts_au_loop
    mov byte ptr [rbx], 48
    inc rbx
    ret
.Lfts_au_loop:
    test rax, rax
    jz .Lfts_au_copy
    xor edx, edx
    div rcx
    add dl, 48
    dec r8
    mov [r8], dl
    jmp .Lfts_au_loop
.Lfts_au_copy:
    lea rcx, [rsp + 32]
    cmp r8, rcx
    jae .Lfts_au_done
    mov al, [r8]
    mov [rbx], al
    inc rbx
    inc r8
    jmp .Lfts_au_copy
.Lfts_au_done:
    ret


    .section .rodata
.Lstr_empty:       .asciz ""
.Lmsg_cannot_read: .asciz "cannot read file"
.Lstr_localhost:   .asciz "localhost"

    .section .bss
    .globl yev_argc
yev_argc: .zero 8
    .globl yev_call_depth
yev_call_depth: .zero 8
    .globl yev_argv
yev_argv: .zero 8

    .text
# ---- wave 4 platform builtins (syscalls, Linux x86-64) ----
    .globl yev_rt_input
yev_rt_input:
    push rbx
    push r12
    sub rsp, 4104
    xor ebx, ebx
.Lw4_in_loop:
    cmp rbx, 4096
    jae .Lw4_in_done
    mov rax, 0
    xor edi, edi
    lea rsi, [rsp + rbx]
    mov rdx, 1
    syscall
    test rax, rax
    jle .Lw4_in_done
    cmp byte ptr [rsp + rbx], 10
    je .Lw4_in_done
    inc rbx
    jmp .Lw4_in_loop
.Lw4_in_done:
    test rbx, rbx
    jz .Lw4_in_make
    cmp byte ptr [rsp + rbx - 1], 13
    jne .Lw4_in_make
    dec rbx
.Lw4_in_make:
    mov rdi, rsp
    mov rsi, rbx
    call yev_rt_string_from
    add rsp, 4104
    pop r12
    pop rbx
    ret

    .globl yev_rt_env
yev_rt_env:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov rax, [rip + yev_argv]
    test rax, rax
    jz .Lw4_env_none
    mov rcx, [rip + yev_argc]
    lea r12, [rax + rcx * 8 + 8]
.Lw4_env_next:
    mov r13, [r12]
    test r13, r13
    jz .Lw4_env_none
    xor rcx, rcx
.Lw4_env_cmp:
    cmp rcx, [rbx + 8]
    jae .Lw4_env_eq_check
    mov rax, [rbx]
    mov al, [rax + rcx]
    cmp al, [r13 + rcx]
    jne .Lw4_env_no
    inc rcx
    jmp .Lw4_env_cmp
.Lw4_env_eq_check:
    cmp byte ptr [r13 + rcx], 61
    jne .Lw4_env_no
    lea r14, [r13 + rcx + 1]
    xor esi, esi
.Lw4_env_len:
    cmp byte ptr [r14 + rsi], 0
    je .Lw4_env_make
    inc rsi
    jmp .Lw4_env_len
.Lw4_env_make:
    mov rdi, r14
    call yev_rt_string_from
    mov rbx, rax
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 1
    mov [rax + 8], rbx
    jmp .Lw4_env_ret
.Lw4_env_no:
    add r12, 8
    jmp .Lw4_env_next
.Lw4_env_none:
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 0
.Lw4_env_ret:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_time_ms
yev_rt_time_ms:
    sub rsp, 24
    mov rax, 228
    xor edi, edi
    mov rsi, rsp
    syscall
    mov rax, [rsp]
    mov rcx, 1000
    imul rax, rcx
    mov rcx, rax
    mov rax, [rsp + 8]
    xor edx, edx
    mov r8, 1000000
    div r8
    add rax, rcx
    add rsp, 24
    ret

    .globl yev_rt_monotonic_ms
yev_rt_monotonic_ms:
    # CLOCK_MONOTONIC (1): never jumps with wall-clock changes;
    # only differences are meaningful (yev.time separation).
    sub rsp, 24
    mov rax, 228
    mov edi, 1
    mov rsi, rsp
    syscall
    mov rax, [rsp]
    mov rcx, 1000
    imul rax, rcx
    mov rcx, rax
    mov rax, [rsp + 8]
    xor edx, edx
    mov r8, 1000000
    div r8
    add rax, rcx
    add rsp, 24
    ret

    .globl yev_rt_os_random
yev_rt_os_random:
    # rdi = n -> String of n bytes from the OS CSPRNG
    # (getrandom(2), flags=0: blocks until the pool is ready).
    # n <= 0 or n > 1048576, or any getrandom failure, returns the
    # empty string; callers MUST check the length before using the
    # bytes as key material (std/crypto.yev does).
    push rbx
    push r12
    push r13
    cmp rdi, 0
    jle .Losr_empty
    cmp rdi, 1048576
    jg .Losr_empty
    mov rbx, rdi
    call yev_rt_alloc_zero
    mov r12, rax
    xor r13, r13
.Losr_loop:
    cmp r13, rbx
    jae .Losr_done
    mov rax, 318
    lea rdi, [r12 + r13]
    mov rsi, rbx
    sub rsi, r13
    xor edx, edx
    syscall
    cmp rax, -4
    je .Losr_loop
    test rax, rax
    jle .Losr_empty
    add r13, rax
    jmp .Losr_loop
.Losr_done:
    mov rdi, r12
    mov rsi, rbx
    call yev_rt_string_from
    pop r13
    pop r12
    pop rbx
    ret
.Losr_empty:
    lea rdi, [rip + .Losr_empty_str]
    xor esi, esi
    call yev_rt_string_from
    pop r13
    pop r12
    pop rbx
    ret
    .section .rodata
.Losr_empty_str: .asciz ""
    .text

    .globl yev_rt_sleep_ms
yev_rt_sleep_ms:
    test rdi, rdi
    jle .Lw4_sleep_done
    sub rsp, 40
    mov rax, rdi
    xor edx, edx
    mov rcx, 1000
    div rcx
    mov [rsp], rax
    imul rdx, rcx
    mov rcx, 1000
    imul rdx, rcx
    mov [rsp + 8], rdx
    lea rsi, [rsp + 16]
.Lw4_sleep_again:
    mov rax, 35
    mov rdi, rsp
    syscall
    cmp rax, -4
    jne .Lw4_sleep_out
    call yev_rt_recover_safepoint
    mov rax, [rsp + 16]
    mov [rsp], rax
    mov rax, [rsp + 24]
    mov [rsp + 8], rax
    jmp .Lw4_sleep_again
.Lw4_sleep_out:
    add rsp, 40
.Lw4_sleep_done:
    xor eax, eax
    ret

    .globl yev_rt_file_exists
yev_rt_file_exists:
    mov rax, 21
    mov rdi, [rdi]
    xor esi, esi
    syscall
    test rax, rax
    jz .Lw4_fe_yes
    xor eax, eax
    ret
.Lw4_fe_yes:
    mov rax, 1
    ret

    .globl yev_rt_append_file
yev_rt_append_file:
    push rbx
    push r12
    push r13
    mov rbx, rsi
    mov rax, 2
    mov rdi, [rdi]
    mov rsi, 1089
    mov rdx, 420
    syscall
    test rax, rax
    js .Lw4_af_fail
    mov r12, rax
    mov rdi, rax
    mov rsi, [rbx]
    mov rdx, [rbx + 8]
    call yev_rt_write_checked
    mov r13, rax
    mov rax, 3
    mov rdi, r12
    syscall
    test rax, rax
    jz .Lw4_af_close_ok
    xor r13d, r13d
.Lw4_af_close_ok:
    mov rax, r13
    pop r13
    pop r12
    pop rbx
    ret
.Lw4_af_fail:
    xor eax, eax
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_remove_file
yev_rt_remove_file:
    mov rax, 87
    mov rdi, [rdi]
    syscall
    test rax, rax
    jz .Lw4_rf_yes
    xor eax, eax
    ret
.Lw4_rf_yes:
    mov rax, 1
    ret

    .globl yev_rt_byte_string
yev_rt_byte_string:
    sub rsp, 24
    mov [rsp], rdi
    mov rdi, rsp
    mov rsi, 1
    call yev_rt_string_from
    add rsp, 24
    ret
    .globl yev_rt_char_string
yev_rt_char_string:
    # rdi = codepoint -> UTF-8 String; invalid values (negative,
    # > U+10FFFF, surrogates) become U+FFFD replacement character.
    sub rsp, 24
    cmp rdi, 0
    jl .Lcs_repl
    cmp rdi, 1114111
    jg .Lcs_repl
    cmp rdi, 55296
    jl .Lcs_encode
    cmp rdi, 57343
    jle .Lcs_repl
.Lcs_encode:
    cmp rdi, 128
    jae .Lcs_2
    mov [rsp], rdi
    mov rsi, 1
    jmp .Lcs_make
.Lcs_2:
    cmp rdi, 2048
    jae .Lcs_3
    mov rax, rdi
    shr rax, 6
    or rax, 192
    mov [rsp], al
    mov rax, rdi
    and rax, 63
    or rax, 128
    mov [rsp + 1], al
    mov rsi, 2
    jmp .Lcs_make
.Lcs_3:
    cmp rdi, 65536
    jae .Lcs_4
    mov rax, rdi
    shr rax, 12
    or rax, 224
    mov [rsp], al
    mov rax, rdi
    shr rax, 6
    and rax, 63
    or rax, 128
    mov [rsp + 1], al
    mov rax, rdi
    and rax, 63
    or rax, 128
    mov [rsp + 2], al
    mov rsi, 3
    jmp .Lcs_make
.Lcs_4:
    mov rax, rdi
    shr rax, 18
    or rax, 240
    mov [rsp], al
    mov rax, rdi
    shr rax, 12
    and rax, 63
    or rax, 128
    mov [rsp + 1], al
    mov rax, rdi
    shr rax, 6
    and rax, 63
    or rax, 128
    mov [rsp + 2], al
    mov rax, rdi
    and rax, 63
    or rax, 128
    mov [rsp + 3], al
    mov rsi, 4
    jmp .Lcs_make
.Lcs_repl:
    mov byte ptr [rsp], 239
    mov byte ptr [rsp + 1], 191
    mov byte ptr [rsp + 2], 189
    mov rsi, 3
.Lcs_make:
    mov rdi, rsp
    call yev_rt_string_from
    add rsp, 24
    ret

    .globl yev_rt_tcp_listen
yev_rt_tcp_listen:
    jmp yev_w12_tcp_listen_impl

    .globl yev_rt_tcp_accept
yev_rt_tcp_accept:
    mov rax, 43
    xor esi, esi
    xor rdx, rdx
    syscall
    ret

# ---- list methods ----
    .globl yev_rt_list_pop
yev_rt_list_pop:
    push rbx
    mov rbx, rdi
    cmp qword ptr [rbx + 8], 0
    je .Lw4_none_box
    dec qword ptr [rbx + 8]
    mov rax, [rbx]
    mov rcx, [rbx + 8]
    mov rbx, [rax + rcx * 8]
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 1
    mov [rax + 8], rbx
    pop rbx
    ret
.Lw4_none_box:
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 0
    pop rbx
    ret

    .globl yev_rt_list_get_opt
yev_rt_list_get_opt:
    push rbx
    push r12
    mov rbx, rdi
    mov r12, rsi
    cmp r12, 0
    jl .Lw4_go_none
    cmp r12, [rbx + 8]
    jge .Lw4_go_none
    mov rax, [rbx]
    mov rbx, [rax + r12 * 8]
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 1
    mov [rax + 8], rbx
    pop r12
    pop rbx
    ret
.Lw4_go_none:
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 0
    pop r12
    pop rbx
    ret

    .globl yev_rt_list_remove
yev_rt_list_remove:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    cmp r12, 0
    jl .Lw4_rm_none
    cmp r12, [rbx + 8]
    jge .Lw4_rm_none
    mov rax, [rbx]
    mov r13, [rax + r12 * 8]
.Lw4_rm_shift:
    lea rcx, [r12 + 1]
    cmp rcx, [rbx + 8]
    jae .Lw4_rm_done
    mov rax, [rbx]
    mov rdx, [rax + rcx * 8]
    mov [rax + r12 * 8], rdx
    inc r12
    jmp .Lw4_rm_shift
.Lw4_rm_done:
    dec qword ptr [rbx + 8]
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 1
    mov [rax + 8], r13
    pop r13
    pop r12
    pop rbx
    ret
.Lw4_rm_none:
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 0
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_list_insert
yev_rt_list_insert:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    cmp r12, 0
    jl .Lw4_ins_oob
    cmp r12, [rbx + 8]
    jle .Lw4_ins_hi_ok
.Lw4_ins_oob:
    lea rdi, [rip + .Lmsg_oob]
    call yev_rt_die
.Lw4_ins_hi_ok:
    mov rdi, rbx
    xor esi, esi
    call yev_rt_list_push
    mov rcx, [rbx + 8]
    dec rcx
.Lw4_ins_shift:
    cmp rcx, r12
    jle .Lw4_ins_store
    mov rax, [rbx]
    lea rdx, [rcx - 1]
    mov rdx, [rax + rdx * 8]
    mov [rax + rcx * 8], rdx
    dec rcx
    jmp .Lw4_ins_shift
.Lw4_ins_store:
    mov rax, [rbx]
    mov [rax + r12 * 8], r13
    xor eax, eax
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_list_clear
yev_rt_list_clear:
    mov qword ptr [rdi + 8], 0
    xor eax, eax
    ret

    .globl yev_rt_list_contains_int
yev_rt_list_contains_int:
    xor ecx, ecx
.Lw4_lci_loop:
    cmp rcx, [rdi + 8]
    jae .Lw4_lci_no
    mov rax, [rdi]
    cmp [rax + rcx * 8], rsi
    je .Lw4_lci_yes
    inc rcx
    jmp .Lw4_lci_loop
.Lw4_lci_yes:
    mov rax, 1
    ret
.Lw4_lci_no:
    xor eax, eax
    ret

    .globl yev_rt_list_contains_string
yev_rt_list_contains_string:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    xor r13d, r13d
.Lw4_lcs_loop:
    cmp r13, [rbx + 8]
    jae .Lw4_lcs_no
    mov rax, [rbx]
    mov rdi, [rax + r13 * 8]
    mov rsi, r12
    call yev_rt_string_eq
    test rax, rax
    jnz .Lw4_lcs_yes
    inc r13
    jmp .Lw4_lcs_loop
.Lw4_lcs_yes:
    mov rax, 1
    jmp .Lw4_lcs_ret
.Lw4_lcs_no:
    xor eax, eax
.Lw4_lcs_ret:
    pop r13
    pop r12
    pop rbx
    ret

# ---- string methods ----
    .globl yev_rt_string_starts_with
yev_rt_string_starts_with:
    mov rax, [rsi + 8]
    cmp rax, [rdi + 8]
    ja .Lw4_sw_no
    xor ecx, ecx
.Lw4_sw_loop:
    cmp rcx, [rsi + 8]
    jae .Lw4_sw_yes
    mov rax, [rdi]
    mov al, [rax + rcx]
    mov rdx, [rsi]
    cmp al, [rdx + rcx]
    jne .Lw4_sw_no
    inc rcx
    jmp .Lw4_sw_loop
.Lw4_sw_yes:
    mov rax, 1
    ret
.Lw4_sw_no:
    xor eax, eax
    ret

    .globl yev_rt_string_ends_with
yev_rt_string_ends_with:
    mov rax, [rsi + 8]
    cmp rax, [rdi + 8]
    ja .Lw4_ew_no
    mov rcx, [rdi + 8]
    sub rcx, rax
    xor edx, edx
.Lw4_ew_loop:
    cmp rdx, [rsi + 8]
    jae .Lw4_ew_yes
    mov rax, [rdi]
    lea r8, [rcx + rdx]
    mov al, [rax + r8]
    mov r9, [rsi]
    cmp al, [r9 + rdx]
    jne .Lw4_ew_no
    inc rdx
    jmp .Lw4_ew_loop
.Lw4_ew_yes:
    mov rax, 1
    ret
.Lw4_ew_no:
    xor eax, eax
    ret

    .globl yev_rt_string_contains
yev_rt_string_contains:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    cmp qword ptr [r12 + 8], 0
    je .Lw4_sc_yes
    xor r13d, r13d
.Lw4_sc_outer:
    mov rax, [rbx + 8]
    sub rax, [r12 + 8]
    cmp r13, rax
    jg .Lw4_sc_no
    xor ecx, ecx
.Lw4_sc_inner:
    cmp rcx, [r12 + 8]
    jae .Lw4_sc_yes
    mov rax, [rbx]
    lea rdx, [r13 + rcx]
    mov al, [rax + rdx]
    mov rdx, [r12]
    cmp al, [rdx + rcx]
    jne .Lw4_sc_next
    inc rcx
    jmp .Lw4_sc_inner
.Lw4_sc_next:
    inc r13
    jmp .Lw4_sc_outer
.Lw4_sc_yes:
    mov rax, 1
    jmp .Lw4_sc_ret
.Lw4_sc_no:
    xor eax, eax
.Lw4_sc_ret:
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_string_trim
yev_rt_string_trim:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    xor r12d, r12d
    mov r13, [rbx + 8]
.Lw4_trim_lo:
    cmp r12, r13
    jae .Lw4_trim_make
    mov rax, [rbx]
    movzx eax, byte ptr [rax + r12]
    cmp rax, 32
    je .Lw4_trim_lo_inc
    cmp rax, 9
    je .Lw4_trim_lo_inc
    cmp rax, 10
    je .Lw4_trim_lo_inc
    cmp rax, 13
    jne .Lw4_trim_hi
.Lw4_trim_lo_inc:
    inc r12
    jmp .Lw4_trim_lo
.Lw4_trim_hi:
    cmp r13, r12
    jle .Lw4_trim_make
    mov rax, [rbx]
    lea rcx, [r13 - 1]
    movzx eax, byte ptr [rax + rcx]
    cmp rax, 32
    je .Lw4_trim_hi_dec
    cmp rax, 9
    je .Lw4_trim_hi_dec
    cmp rax, 10
    je .Lw4_trim_hi_dec
    cmp rax, 13
    jne .Lw4_trim_make
.Lw4_trim_hi_dec:
    dec r13
    jmp .Lw4_trim_hi
.Lw4_trim_make:
    mov rax, [rbx]
    lea rdi, [rax + r12]
    mov rsi, r13
    sub rsi, r12
    call yev_rt_string_from
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_string_upper
yev_rt_string_upper:
    push rbx
    push r12
    mov rbx, rdi
    call yev_rt_string_clone
    mov r12, rax
    xor ecx, ecx
.Lw4_up_loop:
    cmp rcx, [r12 + 8]
    jae .Lw4_up_done
    mov rax, [r12]
    movzx edx, byte ptr [rax + rcx]
    cmp rdx, 97
    jb .Lw4_up_next
    cmp rdx, 122
    ja .Lw4_up_next
    sub rdx, 32
    mov [rax + rcx], dl
.Lw4_up_next:
    inc rcx
    jmp .Lw4_up_loop
.Lw4_up_done:
    mov rax, r12
    pop r12
    pop rbx
    ret

    .globl yev_rt_string_lower
yev_rt_string_lower:
    push rbx
    push r12
    mov rbx, rdi
    call yev_rt_string_clone
    mov r12, rax
    xor ecx, ecx
.Lw4_lo_loop:
    cmp rcx, [r12 + 8]
    jae .Lw4_lo_done
    mov rax, [r12]
    movzx edx, byte ptr [rax + rcx]
    cmp rdx, 65
    jb .Lw4_lo_next
    cmp rdx, 90
    ja .Lw4_lo_next
    add rdx, 32
    mov [rax + rcx], dl
.Lw4_lo_next:
    inc rcx
    jmp .Lw4_lo_loop
.Lw4_lo_done:
    mov rax, r12
    pop r12
    pop rbx
    ret

    .globl yev_rt_string_repeat
yev_rt_string_repeat:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rsi
    cmp r12, 0
    jg .Lw4_rep_pos
    xor esi, esi
    mov rdi, rbx
    mov rdi, [rbx]
    call yev_rt_string_from
    jmp .Lw4_rep_ret
.Lw4_rep_pos:
    mov edi, 24
    call yev_rt_alloc_zero
    mov r13, rax
    mov rax, [rbx + 8]
    test rax, rax
    jz .Lw4_rep_zero_len
    mov rcx, 268435456
    xor edx, edx
    mov rax, rcx
    div qword ptr [rbx + 8]
    cmp r12, rax
    ja .Lw4_rep_oom
    mov rax, [rbx + 8]
    imul rax, r12
    jmp .Lw4_rep_len_ok
.Lw4_rep_zero_len:
    xor eax, eax
.Lw4_rep_len_ok:
    mov [r13 + 8], rax
    mov [r13 + 16], rax
    lea rdi, [rax + 1]
    call yev_rt_alloc_zero
    mov [r13], rax
    xor r14d, r14d
.Lw4_rep_loop:
    cmp r14, r12
    jae .Lw4_rep_done
    mov rdi, [r13]
    mov rax, [rbx + 8]
    imul rax, r14
    add rdi, rax
    mov rsi, [rbx]
    mov rdx, [rbx + 8]
    call yev_rt_memcpy
    inc r14
    jmp .Lw4_rep_loop
.Lw4_rep_done:
    mov rax, r13
    jmp .Lw4_rep_ret
.Lw4_rep_oom:
    lea rdi, [rip + .Lmsg_oom]
    call yev_rt_die_fatal
.Lw4_rep_ret:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

    .text
# ---- structured concurrency: spawn/join over clone + futex ----
# handle box: { done: i64 (futex word), result: i64, closure: ptr }
    .globl yev_rt_spawn
yev_rt_spawn:
    xor r14d, r14d
    jmp .Lw6_spawn_common
    .globl yev_rt_spawn_float
yev_rt_spawn_float:
    mov r14, 1
.Lw6_spawn_common:
    push rbx
    push r12
    push r13
    push r14
    call yev_gc_spawn_begin
    mov rbx, rdi
    mov edi, 32
    call yev_rt_alloc_zero
    mov r12, rax
    mov [r12 + 16], rbx
    mov [r12 + 24], r14
    # mmap 1 MiB thread stack
    mov rax, 9
    xor edi, edi
    mov rsi, 1048576
    mov rdx, 3
    mov r10, 34
    mov r8, -1
    xor r9d, r9d
    syscall
    cmp rax, -4095
    jae .Lw6_spawn_fail
    lea r13, [rax + 1048576]
    mov [r13 - 8], rbx
    mov [r13 - 16], r12
    # clone(CLONE_VM|FS|FILES|SIGHAND|THREAD|SYSVSEM, stack_top, 0, 0, 0)
    mov rax, 56
    mov rdi, 0x50F00
    mov rsi, r13
    xor rdx, rdx
    xor r10, r10
    xor r8, r8
    syscall
    test rax, rax
    jz .Lw6_child
    js .Lw6_spawn_fail
    mov rax, r12
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
.Lw6_spawn_fail:
    call yev_gc_spawn_abort
    xor eax, eax
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
.Lw6_child:
    mov rbx, [rsp - 8]
    mov r12, [rsp - 16]
    mov rdi, rsp
    mov rsi, r12
    call yev_gc_thread_register
    mov rax, [rbx]
    mov rdi, rbx
    call rax
    cmp qword ptr [r12 + 24], 0
    je .Lw6_child_int
    movq rax, xmm0
.Lw6_child_int:
    mov [r12 + 8], rax
    call yev_gc_thread_exit
    mov qword ptr [r12], 1
    mov rax, 202
    mov rdi, r12
    mov rsi, 1
    mov rdx, 2147483647
    syscall
    mov rax, 60
    xor edi, edi
    syscall

    .globl yev_rt_join_float
yev_rt_join_float:
    call yev_rt_join
    movq xmm0, rax
    ret
    .globl yev_rt_join
yev_rt_join:
    push rbx
    mov rbx, rdi
    test rbx, rbx
    jz .Lw6_join_zero
.Lw6_join_wait:
    cmp qword ptr [rbx], 0
    jne .Lw6_join_done
    mov rax, 202
    mov rdi, rbx
    xor esi, esi
    xor rdx, rdx
    xor r10, r10
    syscall
    jmp .Lw6_join_wait
.Lw6_join_done:
    mov rax, [rbx + 8]
    push rax
    mov rdi, rbx
    call yev_gc_thread_clear
    pop rax
    pop rbx
    ret
.Lw6_join_zero:
    xor eax, eax
    pop rbx
    ret

    .globl yev_rt_task_done
yev_rt_task_done:
    test rdi, rdi
    jz .Ltask_done_yes
    mov rax, [rdi]
    ret
.Ltask_done_yes:
    mov eax, 1
    ret

    .text

# ---- call-depth guard: deep recursion dies cleanly, no segfault ----
    .globl yev_rt_depth_enter
yev_rt_depth_enter:
    lock inc qword ptr [rip + yev_call_depth]
    mov rax, [rip + yev_call_depth]
    cmp rax, 60000
    jg .Ldepth_die
    cmp qword ptr [rip + yev_recover_pending], 0
    je .Ldepth_ret
    push rdi
    push rsi
    push rdx
    push rcx
    push r8
    push r9
    call yev_rt_recover_safepoint
    pop r9
    pop r8
    pop rcx
    pop rdx
    pop rsi
    pop rdi
.Ldepth_ret:
    ret
.Ldepth_die:
    lea rdi, [rip + .Lmsg_stack_overflow]
    jmp yev_rt_die
    .globl yev_rt_depth_exit
yev_rt_depth_exit:
    lock dec qword ptr [rip + yev_call_depth]
    ret
.Lmsg_stack_overflow: .asciz "stack overflow (call depth limit)"

    .text
# ---- actor/supervision recovery (closure batch 27-a) ----
# A recover control is a heap box (320 bytes) naming one
# recoverable execution: an actor loop, a supervised child
# wrapper, or a GenActor loop. `yev_rt_recover_arm` is a
# setjmp: it returns 0 when armed, 1 when a panic/runtime
# failure on this thread is recovered into it, and 2 when a
# brutal_kill request takes effect at a safepoint. Panic and
# recoverable die paths (overflow, division by zero, index
# out of bounds, stack overflow, contract/assert panics via
# yev_rt_panic) longjmp to the innermost armed control on
# the thread instead of exiting the process; with no armed
# control they print and exit 101 exactly as before. OOM and
# sanitizer failures stay fatal (yev_rt_die_fatal): the heap
# state cannot be trusted after them.
#
# brutal_kill is preemptive at safepoints, never inside a
# runtime critical section: loop iterations and function
# entries poll the kill flag (yev_rt_recover_safepoint, also
# called from the depth guard), and a SIGUSR1 (reserved by
# the runtime, like SIGUSR2 for GC) wakes a handler blocked
# in sleep_ms so the safepoint after the interrupted sleep
# fires. A handler blocked in a channel send/recv, a socket
# or file syscall, or foreign code is killed when that call
# returns and the next safepoint runs -- the channel ticket
# queues are never stranded by abandoning a waiter.
# Longjmp abandons handler frames: destructors/defers in
# those frames do not run and a Mutex value held by the
# handler is not released, exactly as with Erlang's
# brutal_kill of a process (state is lost either way).
#
# Control layout (qwords): 0 magic, 8 state (1 allocated,
# 2 armed, 3 dead, 4 finished), 16 tid, 24 kill_flag
# (0 none, 1 requested, 2 requested+counted in the pending
# counter the safepoint fast path polls), 32 prev control
# on this thread's arm stack, 40 saved rsp, 48 saved rbp,
# 56 rbx, 64 r12, 72 r13, 80 r14, 88 r15, 144 return
# address, 152 saved call depth, 168 message length,
# 176 message bytes (128, truncated).
    .section .bss
    .align 8
yev_recover_lock_word: .zero 8
yev_recover_pending: .zero 8
yev_recover_handler_ok: .zero 8
yev_recover_registry: .zero 2048
    .text
.Lrecover_brutal: .asciz "brutal_kill"
.Lrecover_empty: .asciz ""

yev_recover_lock:
    xor eax, eax
    mov ecx, 1
.Lrecover_lock_spin:
    lock cmpxchg qword ptr [rip + yev_recover_lock_word], rcx
    je .Lrecover_lock_done
    pause
    xor eax, eax
    jmp .Lrecover_lock_spin
.Lrecover_lock_done:
    ret
yev_recover_unlock:
    xor eax, eax
    xchg qword ptr [rip + yev_recover_lock_word], rax
    ret

# Find this thread's registry entry. Caller holds the lock.
# rdi = tid -> rax = entry or 0. Clobbers rcx, rdx.
yev_recover_find:
    lea rax, [rip + yev_recover_registry]
    xor ecx, ecx
.Lrecover_find_loop:
    cmp rcx, 128
    jae .Lrecover_find_none
    cmp [rax], rdi
    je .Lrecover_find_done
    add rax, 16
    inc rcx
    jmp .Lrecover_find_loop
.Lrecover_find_none:
    xor eax, eax
.Lrecover_find_done:
    ret

# Install the SIGUSR1 wake handler once. Caller holds the
# lock. No SA_RESTART: the point is to interrupt sleep and
# other blocking syscalls so a safepoint can run; the
# handler itself does nothing.
yev_recover_install:
    cmp qword ptr [rip + yev_recover_handler_ok], 0
    jne .Lrecover_install_done
    sub rsp, 48
    lea rax, [rip + yev_recover_sig_handler]
    mov [rsp], rax
    mov qword ptr [rsp + 8], 67108864
    lea rax, [rip + yev_recover_sig_restorer]
    mov [rsp + 16], rax
    mov qword ptr [rsp + 24], 0
    mov rax, 13
    mov rdi, 10
    mov rsi, rsp
    xor edx, edx
    mov r10, 8
    syscall
    add rsp, 48
    mov qword ptr [rip + yev_recover_handler_ok], 1
.Lrecover_install_done:
    ret
yev_recover_sig_handler:
    ret
yev_recover_sig_restorer:
    mov rax, 15
    syscall

# Longjmp to an armed control. rbx = control, rax = code.
# Registry lock already released, state/message/depth
# already settled by the caller.
yev_recover_longjmp:
    mov r12, [rbx + 64]
    mov r13, [rbx + 72]
    mov r14, [rbx + 80]
    mov r15, [rbx + 88]
    mov rbp, [rbx + 48]
    mov rsp, [rbx + 40]
    mov rcx, [rbx + 144]
    mov rbx, [rbx + 56]
    push rcx
    ret

# Settle a control that is about to be recovered into:
# mark dead, pop the arm stack to its prev (inner controls
# abandoned above it are finished), settle the pending
# counter, restore call depth. Caller holds the lock.
# rbx = control. Clobbers rax, rcx, rdx, rsi, rdi.
yev_recover_settle_locked:
    mov qword ptr [rbx + 8], 3
    cmp qword ptr [rbx + 24], 2
    jne .Lrecover_settle_pending_done
    dec qword ptr [rip + yev_recover_pending]
    mov qword ptr [rbx + 24], 1
.Lrecover_settle_pending_done:
    mov rax, [rbx + 152]
    mov [rip + yev_call_depth], rax
    mov rdi, [rbx + 16]
    call yev_recover_find
    test rax, rax
    jz .Lrecover_settle_done
    mov rcx, [rax + 8]
.Lrecover_settle_walk:
    test rcx, rcx
    jz .Lrecover_settle_pop
    cmp rcx, rbx
    je .Lrecover_settle_pop
    mov qword ptr [rcx + 8], 4
    cmp qword ptr [rcx + 24], 2
    jne .Lrecover_settle_next
    dec qword ptr [rip + yev_recover_pending]
    mov qword ptr [rcx + 24], 1
.Lrecover_settle_next:
    mov rcx, [rcx + 32]
    jmp .Lrecover_settle_walk
.Lrecover_settle_pop:
    mov rcx, [rbx + 32]
    mov [rax + 8], rcx
    test rcx, rcx
    jnz .Lrecover_settle_done
    mov qword ptr [rax], 0
.Lrecover_settle_done:
    ret

    .globl yev_rt_recover_new
yev_rt_recover_new:
    push rbx
    mov edi, 320
    call yev_rt_alloc_zero
    mov rbx, rax
    mov eax, 0x59455652
    mov [rbx], rax
    mov qword ptr [rbx + 8], 1
    mov rax, rbx
    pop rbx
    ret

# arm: rdi = control -> rax = 0 armed, 2 kill already
# requested (control is dead; do not run the body).
    .globl yev_rt_recover_arm
yev_rt_recover_arm:
    push rbx
    push r12
    mov rbx, rdi
    mov eax, 0x59455652
    cmp [rbx], rax
    jne .Lrecover_arm_bad
    # Save the return point before any call: rsp at entry
    # points at the return address; the caller resumes with
    # rsp = entry rsp + 8, as after a normal return.
    lea rax, [rsp + 24]
    mov [rbx + 40], rax
    mov [rbx + 48], rbp
    mov rax, [rsp + 8]
    mov [rbx + 56], rax
    mov rax, [rsp]
    mov [rbx + 64], rax
    mov [rbx + 72], r13
    mov [rbx + 80], r14
    mov [rbx + 88], r15
    mov rax, [rsp + 16]
    mov [rbx + 144], rax
    mov rax, [rip + yev_call_depth]
    mov [rbx + 152], rax
    call yev_recover_lock
    call yev_recover_install
    mov rax, 186
    syscall
    mov r12, rax
    mov [rbx + 16], rax
    mov rdi, rax
    call yev_recover_find
    test rax, rax
    jnz .Lrecover_arm_entry
    mov rdi, 0
    call yev_recover_find
    test rax, rax
    jz .Lrecover_arm_full
    mov [rax], r12
.Lrecover_arm_entry:
    cmp qword ptr [rax + 8], rbx
    je .Lrecover_arm_bound
    mov rcx, [rax + 8]
    mov [rbx + 32], rcx
    mov [rax + 8], rbx
.Lrecover_arm_bound:
    mov qword ptr [rbx + 8], 2
    cmp qword ptr [rbx + 24], 0
    je .Lrecover_arm_ok
    # Kill was requested before this arm: settle as dead
    # and report it without running the body.
    cmp qword ptr [rbx + 168], 0
    jne .Lrecover_arm_killed
    lea rsi, [rip + .Lrecover_brutal]
    lea rdi, [rbx + 176]
    xor ecx, ecx
.Lrecover_arm_msg:
    cmp rcx, 11
    jae .Lrecover_arm_msg_done
    mov al, [rsi + rcx]
    mov [rdi + rcx], al
    inc rcx
    jmp .Lrecover_arm_msg
.Lrecover_arm_msg_done:
    mov qword ptr [rbx + 168], 11
.Lrecover_arm_killed:
    call yev_recover_settle_locked
    call yev_recover_unlock
    mov eax, 2
    pop r12
    pop rbx
    ret
.Lrecover_arm_ok:
    call yev_recover_unlock
    xor eax, eax
    pop r12
    pop rbx
    ret
.Lrecover_arm_full:
    call yev_recover_unlock
.Lrecover_arm_bad:
    xor eax, eax
    pop r12
    pop rbx
    ret

# disarm: rdi = control. Normal completion of the armed
# body; a kill requested but not yet taken effect stays
# recorded in the message/flag for failure reporting.
    .globl yev_rt_recover_disarm
yev_rt_recover_disarm:
    push rbx
    push r12
    mov rbx, rdi
    test rbx, rbx
    jz .Lrecover_disarm_done
    mov eax, 0x59455652
    cmp [rbx], rax
    jne .Lrecover_disarm_done
    call yev_recover_lock
    cmp qword ptr [rbx + 24], 2
    jne .Lrecover_disarm_pending_done
    dec qword ptr [rip + yev_recover_pending]
    mov qword ptr [rbx + 24], 1
.Lrecover_disarm_pending_done:
    cmp qword ptr [rbx + 8], 2
    jne .Lrecover_disarm_unlink
    mov qword ptr [rbx + 8], 4
.Lrecover_disarm_unlink:
    mov rdi, [rbx + 16]
    test rdi, rdi
    jz .Lrecover_disarm_unlock
    call yev_recover_find
    test rax, rax
    jz .Lrecover_disarm_unlock
    mov r12, rax
    cmp qword ptr [r12 + 8], rbx
    je .Lrecover_disarm_top
    mov rcx, [r12 + 8]
.Lrecover_disarm_walk:
    test rcx, rcx
    jz .Lrecover_disarm_unlock
    cmp qword ptr [rcx + 32], rbx
    je .Lrecover_disarm_splice
    mov rcx, [rcx + 32]
    jmp .Lrecover_disarm_walk
.Lrecover_disarm_splice:
    mov rax, [rbx + 32]
    mov [rcx + 32], rax
    jmp .Lrecover_disarm_unlock
.Lrecover_disarm_top:
    mov rax, [rbx + 32]
    mov [r12 + 8], rax
    test rax, rax
    jnz .Lrecover_disarm_unlock
    mov qword ptr [r12], 0
.Lrecover_disarm_unlock:
    call yev_recover_unlock
.Lrecover_disarm_done:
    xor eax, eax
    pop r12
    pop rbx
    ret

# kill: rdi = control -> rax = 1 kill requested (or
# already requested), 0 control already dead/finished.
    .globl yev_rt_recover_kill
yev_rt_recover_kill:
    push rbx
    push r12
    mov rbx, rdi
    test rbx, rbx
    jz .Lrecover_kill_no
    mov eax, 0x59455652
    cmp [rbx], rax
    jne .Lrecover_kill_no
    call yev_recover_lock
    call yev_recover_install
    cmp qword ptr [rbx + 8], 1
    je .Lrecover_kill_live
    cmp qword ptr [rbx + 8], 2
    je .Lrecover_kill_live
    call yev_recover_unlock
    jmp .Lrecover_kill_no
.Lrecover_kill_live:
    cmp qword ptr [rbx + 168], 0
    jne .Lrecover_kill_flag
    lea rsi, [rip + .Lrecover_brutal]
    lea rdi, [rbx + 176]
    xor ecx, ecx
.Lrecover_kill_msg:
    cmp rcx, 11
    jae .Lrecover_kill_msg_done
    mov al, [rsi + rcx]
    mov [rdi + rcx], al
    inc rcx
    jmp .Lrecover_kill_msg
.Lrecover_kill_msg_done:
    mov qword ptr [rbx + 168], 11
.Lrecover_kill_flag:
    cmp qword ptr [rbx + 24], 0
    jne .Lrecover_kill_signal
    cmp qword ptr [rbx + 8], 2
    je .Lrecover_kill_counted
    mov qword ptr [rbx + 24], 1
    jmp .Lrecover_kill_signal
.Lrecover_kill_counted:
    mov qword ptr [rbx + 24], 2
    inc qword ptr [rip + yev_recover_pending]
.Lrecover_kill_signal:
    mov r12, [rbx + 16]
    call yev_recover_unlock
    test r12, r12
    jz .Lrecover_kill_yes
    mov rax, 39
    syscall
    mov rdi, rax
    mov rsi, r12
    mov rdx, 10
    mov rax, 234
    syscall
.Lrecover_kill_yes:
    mov eax, 1
    pop r12
    pop rbx
    ret
.Lrecover_kill_no:
    xor eax, eax
    pop r12
    pop rbx
    ret

# message: rdi = control -> rax = String* ("" if none).
    .globl yev_rt_recover_message
yev_rt_recover_message:
    push rbx
    mov rbx, rdi
    test rbx, rbx
    jz .Lrecover_message_empty
    mov eax, 0x59455652
    cmp [rbx], rax
    jne .Lrecover_message_empty
    lea rdi, [rbx + 176]
    mov rsi, [rbx + 168]
    call yev_rt_string_from
    pop rbx
    ret
.Lrecover_message_empty:
    lea rdi, [rip + .Lrecover_empty]
    xor esi, esi
    call yev_rt_string_from
    pop rbx
    ret

# safepoint: if a brutal_kill is pending for any armed
# control on this thread, recover into it (code 2).
# Preserves all registers except rax/rcx/r11 on the
# no-kill path; the depth guard preserves argument regs
# around its call.
    .globl yev_rt_recover_safepoint
yev_rt_recover_safepoint:
    cmp qword ptr [rip + yev_recover_pending], 0
    je .Lrecover_safepoint_done
    push rbx
    push r12
    mov rax, 186
    syscall
    mov r12, rax
    call yev_recover_lock
    mov rdi, r12
    call yev_recover_find
    test rax, rax
    jz .Lrecover_safepoint_none
    mov rbx, [rax + 8]
.Lrecover_safepoint_walk:
    test rbx, rbx
    jz .Lrecover_safepoint_none
    cmp qword ptr [rbx + 24], 0
    jne .Lrecover_safepoint_fire
    mov rbx, [rbx + 32]
    jmp .Lrecover_safepoint_walk
.Lrecover_safepoint_fire:
    call yev_recover_settle_locked
    call yev_recover_unlock
    mov eax, 2
    jmp yev_recover_longjmp
.Lrecover_safepoint_none:
    call yev_recover_unlock
    pop r12
    pop rbx
.Lrecover_safepoint_done:
    ret

# set_reply: rdi = control, rsi = reply channel or 0.
# The actor loop records the in-flight ask's reply channel
# so the death path can close it (yev_rt_recover_close_reply
# in the channel runtime) and the asker wakes with None
# instead of blocking forever.
    .globl yev_rt_recover_set_reply
yev_rt_recover_set_reply:
    test rdi, rdi
    jz .Lrecover_set_reply_done
    mov [rdi + 160], rsi
.Lrecover_set_reply_done:
    xor eax, eax
    ret

# Panic recovery, called at the head of yev_rt_panic /
# yev_rt_die. rsi = message bytes, rdx = length. Returns
# rax = 0 when no control is armed on this thread (the
# caller prints and exits as before); otherwise records
# the message and longjmps into the innermost control
# with code 1, never returning.
yev_rt_recover_panic_common:
    push rbx
    push r12
    push r13
    push r14
    mov r13, rsi
    mov r14, rdx
    mov rax, 186
    syscall
    mov r12, rax
    call yev_recover_lock
    mov rdi, r12
    call yev_recover_find
    test rax, rax
    jz .Lrecover_panic_none
    mov rbx, [rax + 8]
    test rbx, rbx
    jz .Lrecover_panic_none
    cmp r14, 127
    jbe .Lrecover_panic_len
    mov r14, 127
.Lrecover_panic_len:
    mov [rbx + 168], r14
    lea rdi, [rbx + 176]
    xor ecx, ecx
.Lrecover_panic_copy:
    cmp rcx, r14
    jae .Lrecover_panic_copied
    mov al, [r13 + rcx]
    mov [rdi + rcx], al
    inc rcx
    jmp .Lrecover_panic_copy
.Lrecover_panic_copied:
    call yev_recover_settle_locked
    call yev_recover_unlock
    mov eax, 1
    jmp yev_recover_longjmp
.Lrecover_panic_none:
    call yev_recover_unlock
    xor eax, eax
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# rdi = String*
yev_rt_recover_panic_string:
    mov rsi, [rdi]
    mov rdx, [rdi + 8]
    jmp yev_rt_recover_panic_common
# rdi = C string
yev_rt_recover_panic_cstr:
    mov rsi, rdi
    xor edx, edx
.Lrecover_cstr_len:
    cmp byte ptr [rsi + rdx], 0
    je yev_rt_recover_panic_common
    inc rdx
    jmp .Lrecover_cstr_len


    .text
# ---- wave 11 runtime primitives: UDP, socket timeouts, rename,
# ---- fsync (file + directory), advisory file locking.
# ---- Linux x86-64 syscalls; shared by the syscall and libc
# ---- runtimes (same pattern as the TCP/file code above).
# ---- Hosts are "localhost" or a strict dotted IPv4 literal,
# ---- exactly like tcp_connect (no DNS, no IPv6 yet).

# parse_ipv4: rdi = &String -> rax = packed addr (first octet in
# the low byte, as stored in sockaddr_in) or -1.
# Clobbers rcx, rdx, rsi, r8, r9, r10, r11.
yev_w11_parse_ipv4:
    mov r8, [rdi]
    mov r9, [rdi + 8]
    cmp r9, 9
    jne .Lw11_parse_init
    lea rsi, [rip + .Lstr_localhost]
    xor ecx, ecx
.Lw11_local_cmp:
    cmp rcx, 9
    jae .Lw11_localhost
    mov al, [r8 + rcx]
    cmp al, [rsi + rcx]
    jne .Lw11_parse_init
    inc rcx
    jmp .Lw11_local_cmp
.Lw11_localhost:
    mov rax, 16777343
    ret
.Lw11_parse_init:
    xor ecx, ecx
    xor edx, edx
    xor eax, eax
    xor r10d, r10d
    xor r11d, r11d
.Lw11_parse:
    cmp rcx, r9
    jae .Lw11_parsed
    movzx esi, byte ptr [r8 + rcx]
    cmp rsi, 46
    je .Lw11_dot
    cmp rsi, 48
    jb .Lw11_parse_fail
    cmp rsi, 57
    ja .Lw11_parse_fail
    sub rsi, 48
    push rsi
    mov rsi, rax
    shl rax, 3
    shl rsi, 1
    add rax, rsi
    pop rsi
    add rax, rsi
    cmp rax, 255
    ja .Lw11_parse_fail
    inc r11
    cmp r11, 3
    ja .Lw11_parse_fail
    inc rcx
    jmp .Lw11_parse
.Lw11_dot:
    test r11, r11
    jz .Lw11_parse_fail
    cmp rdx, 3
    jae .Lw11_parse_fail
    push rcx
    mov rcx, rdx
    shl rcx, 3
    shl rax, cl
    or r10, rax
    pop rcx
    inc rdx
    xor eax, eax
    xor r11d, r11d
    inc rcx
    jmp .Lw11_parse
.Lw11_parsed:
    test r11, r11
    jz .Lw11_parse_fail
    cmp rdx, 3
    jne .Lw11_parse_fail
    push rcx
    mov rcx, rdx
    shl rcx, 3
    shl rax, cl
    or r10, rax
    pop rcx
    mov rax, r10
    ret
.Lw11_parse_fail:
    mov rax, -1
    ret

# sockaddr: rdi = dest (16 bytes), rsi = packed addr, rdx = port.
# Clobbers rax, rcx.
yev_w11_sockaddr:
    mov rax, rdx
    and rax, 255
    shl rax, 8
    mov rcx, rdx
    shr rcx, 8
    and rcx, 255
    or rax, rcx
    shl rax, 16
    or rax, 2
    mov [rdi], rax
    mov [rdi + 4], rsi
    mov qword ptr [rdi + 8], 0
    ret

# peer table: 4096 direct-mapped slots of 16 bytes
#   +0  fd + 1 (0 = empty)
#   +8  packed addr (low 32) | port << 32
# Records the sender of the last datagram received on a socket
# so udp_peer_host/udp_peer_port can report it (the YEV surface
# returns only the payload). A slot collision (fds 4096 apart)
# evicts the older record; connected sockets are answered from
# getpeername first and never depend on the table.
yev_w11_peer_record:
    # rdi = fd, rsi = sockaddr_in*
    movzx eax, byte ptr [rsi]
    cmp rax, 2
    jne .Lw11_pr_done
    movzx eax, byte ptr [rsi + 1]
    test rax, rax
    jnz .Lw11_pr_done
    mov rax, rdi
    and rax, 4095
    shl rax, 4
    lea rcx, [rip + yev_w11_udp_peers]
    add rax, rcx
    lea rcx, [rdi + 1]
    mov [rax], rcx
    mov ecx, [rsi + 4]
    mov [rax + 8], rcx
    movzx ecx, byte ptr [rsi + 2]
    shl rcx, 8
    movzx edx, byte ptr [rsi + 3]
    or rcx, rdx
    shl rcx, 32
    or [rax + 8], rcx
.Lw11_pr_done:
    ret

# peer_lookup: rdi = fd -> rax = packed addr or -1, rdx = port
# or -1. Connected peer (getpeername) wins over the table.
yev_w11_peer_lookup:
    cmp rdi, 0
    jl .Lw11_pl_none
    push rbx
    sub rsp, 32
    mov rbx, rdi
    mov qword ptr [rsp + 16], 16
    mov rax, 52
    mov rsi, rsp
    lea rdx, [rsp + 16]
    syscall
    test rax, rax
    jnz .Lw11_pl_table
    movzx eax, byte ptr [rsp]
    cmp rax, 2
    jne .Lw11_pl_table
    movzx eax, byte ptr [rsp + 1]
    test rax, rax
    jnz .Lw11_pl_table
    mov eax, [rsp + 4]
    movzx edx, byte ptr [rsp + 2]
    shl rdx, 8
    movzx ecx, byte ptr [rsp + 3]
    or rdx, rcx
    add rsp, 32
    pop rbx
    ret
.Lw11_pl_table:
    mov rax, rbx
    and rax, 4095
    shl rax, 4
    lea rcx, [rip + yev_w11_udp_peers]
    add rax, rcx
    lea rcx, [rbx + 1]
    cmp [rax], rcx
    jne .Lw11_pl_none2
    mov rdx, [rax + 8]
    shr rdx, 32
    mov eax, [rax + 8]
    add rsp, 32
    pop rbx
    ret
.Lw11_pl_none2:
    add rsp, 32
    pop rbx
.Lw11_pl_none:
    mov rax, -1
    mov rdx, -1
    ret

# format_ipv4: rdi = packed addr -> rax = dotted String*
yev_w11_format_ipv4:
    push rbx
    push r12
    push r13
    sub rsp, 32
    mov rbx, rdi
    mov r12, rsp
    xor r13d, r13d
.Lw11_fmt_octet:
    mov rax, rbx
    and rax, 255
    shr rbx, 8
    cmp rax, 100
    jb .Lw11_fmt_check10
    xor edx, edx
    mov rcx, 100
    div rcx
    add al, 48
    mov [r12], al
    inc r12
    mov rax, rdx
    jmp .Lw11_fmt_tens
.Lw11_fmt_check10:
    cmp rax, 10
    jb .Lw11_fmt_single
.Lw11_fmt_tens:
    xor edx, edx
    mov rcx, 10
    div rcx
    add al, 48
    mov [r12], al
    inc r12
    mov rax, rdx
.Lw11_fmt_single:
    add al, 48
    mov [r12], al
    inc r12
    inc r13
    cmp r13, 4
    jae .Lw11_fmt_done
    mov byte ptr [r12], 46
    inc r12
    jmp .Lw11_fmt_octet
.Lw11_fmt_done:
    mov rdi, rsp
    mov rsi, r12
    sub rsi, rsp
    call yev_rt_string_from
    add rsp, 32
    pop r13
    pop r12
    pop rbx
    ret

yev_w11_empty_string:
    lea rdi, [rip + .Lw11_empty]
    xor esi, esi
    jmp yev_rt_string_from

# set_timeout: rdi = fd, rsi = timeout_ms -> Bool. Sets both
# SO_RCVTIMEO and SO_SNDTIMEO; 0 clears (blocking, the kernel
# convention), negative is refused. A receive that times out
# makes tcp_recv/udp_recv return "" (EAGAIN), like EOF/error.
yev_w11_set_timeout:
    cmp rdi, 0
    jl .Lw11_st_fail
    cmp rsi, 0
    jl .Lw11_st_fail
    push rbx
    sub rsp, 24
    mov rbx, rdi
    mov rax, rsi
    xor edx, edx
    mov rcx, 1000
    div rcx
    mov [rsp], rax
    imul rdx, rcx
    mov [rsp + 8], rdx
    mov rax, 54
    mov rdi, rbx
    mov rsi, 1
    mov rdx, 20
    mov r10, rsp
    mov r8, 16
    syscall
    test rax, rax
    jnz .Lw11_st_fail2
    mov rax, 54
    mov rdi, rbx
    mov rsi, 1
    mov rdx, 21
    mov r10, rsp
    mov r8, 16
    syscall
    test rax, rax
    jnz .Lw11_st_fail2
    mov rax, 1
    jmp .Lw11_st_ret
.Lw11_st_fail2:
    xor eax, eax
.Lw11_st_ret:
    add rsp, 24
    pop rbx
    ret
.Lw11_st_fail:
    xor eax, eax
    ret

    .globl yev_rt_tcp_set_timeout
yev_rt_tcp_set_timeout:
    jmp yev_w11_set_timeout
    .globl yev_rt_udp_set_timeout
yev_rt_udp_set_timeout:
    jmp yev_w11_set_timeout

# udp_bind: rdi = port (0 = ephemeral) -> fd or -1.
# Binds INADDR_ANY, like tcp_listen. No SO_REUSEADDR: a second
# bind of the same port fails, as in Rust/Go.
    .globl yev_rt_udp_bind
yev_rt_udp_bind:
    jmp yev_w12_udp_bind_impl

    .globl yev_rt_udp_connect
yev_rt_udp_connect:
    jmp yev_w12_udp_connect_impl

    .globl yev_rt_udp_send
yev_rt_udp_send:
    cmp rdi, 0
    jl .Lw11_us_fail
    push rbx
    push r12
    mov rbx, rdi
    mov r12, rsi
.Lw11_us_again:
    mov rax, 44
    mov rdi, rbx
    mov rsi, [r12]
    mov rdx, [r12 + 8]
    xor r10d, r10d
    xor r8d, r8d
    xor r9d, r9d
    syscall
    cmp rax, -4
    je .Lw11_us_again
    cmp rax, [r12 + 8]
    jne .Lw11_us_fail2
    mov rax, 1
    jmp .Lw11_us_ret
.Lw11_us_fail2:
    xor eax, eax
.Lw11_us_ret:
    pop r12
    pop rbx
    ret
.Lw11_us_fail:
    xor eax, eax
    ret

# udp_send_to: rdi = fd, rsi = &String host, rdx = port,
# rcx = &String data -> Bool.
    .globl yev_rt_udp_send_to
yev_rt_udp_send_to:
    jmp yev_w12_udp_send_to_impl

    .globl yev_rt_udp_recv
yev_rt_udp_recv:
    jmp yev_w12_udp_recv_impl
    .globl yev_rt_udp_recv_from
yev_rt_udp_recv_from:
    jmp yev_w12_udp_recv_impl

    .globl yev_rt_udp_peer_host
yev_rt_udp_peer_host:
    jmp yev_w12_udp_peer_host_impl

    .globl yev_rt_udp_peer_port
yev_rt_udp_peer_port:
    jmp yev_w12_udp_peer_port_impl

    .globl yev_rt_udp_local_port
yev_rt_udp_local_port:
    jmp yev_w12_udp_local_port_impl

    .globl yev_rt_udp_close
yev_rt_udp_close:
    jmp yev_w12_udp_close_impl

# rename_file: rdi = &String old, rsi = &String new -> Bool.
# rename(2): atomic replace within one filesystem; a
# cross-filesystem rename fails (EXDEV) instead of copying.
    .globl yev_rt_rename_file
yev_rt_rename_file:
    mov rax, 82
    mov rdi, [rdi]
    mov rsi, [rsi]
    syscall
    test rax, rax
    jnz .Lw11_rn_fail
    mov rax, 1
    ret
.Lw11_rn_fail:
    xor eax, eax
    ret

# fsync_path: rdi = &String path, rsi = open flags,
# rdx = 1 to reject directories -> Bool. fsync + close must
# both succeed.
yev_w11_fsync_path:
    push rbx
    push r12
    push r13
    sub rsp, 160
    mov r12, rdx
    mov rax, 2
    mov rdi, [rdi]
    xor edx, edx
    syscall
    test rax, rax
    js .Lw11_fs_fail
    mov rbx, rax
    test r12, r12
    jz .Lw11_fs_sync
    mov rax, 5
    mov rdi, rbx
    mov rsi, rsp
    syscall
    test rax, rax
    js .Lw11_fs_close_fail
    mov eax, [rsp + 24]
    and eax, 61440
    cmp eax, 16384
    je .Lw11_fs_close_fail
.Lw11_fs_sync:
    mov rax, 74
    mov rdi, rbx
    syscall
    cmp rax, -4
    je .Lw11_fs_sync
    mov r13, rax
    mov rax, 3
    mov rdi, rbx
    syscall
    test r13, r13
    jnz .Lw11_fs_fail
    test rax, rax
    jnz .Lw11_fs_fail
    mov rax, 1
    jmp .Lw11_fs_ret
.Lw11_fs_close_fail:
    mov rax, 3
    mov rdi, rbx
    syscall
.Lw11_fs_fail:
    xor eax, eax
.Lw11_fs_ret:
    add rsp, 160
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_fsync_file
yev_rt_fsync_file:
    xor esi, esi
    mov rdx, 1
    jmp yev_w11_fsync_path
    .globl yev_rt_fsync_dir
yev_rt_fsync_dir:
    mov rsi, 65536
    xor edx, edx
    jmp yev_w11_fsync_path

# file_try_lock: rdi = &String path -> handle (fd) or -1.
# Opens (creating if needed) and takes an exclusive
# non-blocking flock; -1 when another open file description
# holds it or the path cannot be opened. The lock is held
# until file_unlock or process exit. Directories are refused.
    .globl yev_rt_file_try_lock
yev_rt_file_try_lock:
    push rbx
    push r12
    sub rsp, 160
    mov r12, rdi
    mov rax, 2
    mov rdi, [r12]
    mov rsi, 66
    mov rdx, 420
    syscall
    test rax, rax
    jns .Lw11_lk_have
    # A read-only existing lock file can still be flocked
    # through a read-only descriptor.
    mov rax, 2
    mov rdi, [r12]
    xor esi, esi
    xor edx, edx
    syscall
    test rax, rax
    js .Lw11_lk_fail
.Lw11_lk_have:
    mov rbx, rax
    mov rax, 5
    mov rdi, rbx
    mov rsi, rsp
    syscall
    test rax, rax
    js .Lw11_lk_close_fail
    mov eax, [rsp + 24]
    and eax, 61440
    cmp eax, 16384
    je .Lw11_lk_close_fail
    mov rax, 73
    mov rdi, rbx
    mov rsi, 6
    syscall
    test rax, rax
    jnz .Lw11_lk_close_fail
    mov rax, rbx
    jmp .Lw11_lk_ret
.Lw11_lk_close_fail:
    mov rax, 3
    mov rdi, rbx
    syscall
.Lw11_lk_fail:
    mov rax, -1
.Lw11_lk_ret:
    add rsp, 160
    pop r12
    pop rbx
    ret

# file_unlock: rdi = handle from file_try_lock -> Bool.
# Releases the flock and closes the handle.
    .globl yev_rt_file_unlock
yev_rt_file_unlock:
    cmp rdi, 0
    jl .Lw11_ul_fail
    push rbx
    push r12
    mov rbx, rdi
    mov rax, 73
    mov rsi, 8
    syscall
    mov r12, rax
    mov rax, 3
    mov rdi, rbx
    syscall
    test r12, r12
    jnz .Lw11_ul_fail2
    test rax, rax
    jnz .Lw11_ul_fail2
    mov rax, 1
    jmp .Lw11_ul_ret
.Lw11_ul_fail2:
    xor eax, eax
.Lw11_ul_ret:
    pop r12
    pop rbx
    ret
.Lw11_ul_fail:
    xor eax, eax
    ret

    .section .rodata
.Lw11_empty: .asciz ""
    .section .bss
yev_w11_udp_peers: .zero 65536
    .text

    .text
# ---- wave 12 networking: IPv6 + hostname resolution, UDP
# ---- data path/options, TCP options/timeouts/shutdown.
# ---- Shared verbatim by the syscall and libc x86-64 runtimes
# ---- (same pattern as the wave-11 block). AArch64 implements
# ---- the same symbols over libc (getaddrinfo) in its runtime.
# ----
# ---- Address entry (32 bytes): +0 family (2 or 10),
# ---- +8 address bytes (16; IPv4 in the first 4, network
# ---- order), +24 IPv6 scope id. A resolution list is 16
# ---- entries. Hosts accepted everywhere a host is taken:
# ---- IPv4 literal, IPv6 literal (optional [brackets] and
# ---- %scope), "localhost", an /etc/hosts name, or a DNS
# ---- name resolved AAAA+A against /etc/resolv.conf
# ---- nameservers (connected UDP, CNAME chase, id/question
# ---- validation). IPv4 literals with leading zeros are
# ---- rejected (harmonised with AArch64 inet_pton; the old
# ---- x86 parser read 010.0.0.1 as 10.0.0.1).
# ---- Failures record the positive errno for net_last_error.

yev_w12_set_err:
    # rax = negative errno -> store positive, return rax.
    test rax, rax
    jns .Lw12_se_done
    push rax
    neg rax
    mov [rip + yev_w12_last_error], rax
    pop rax
.Lw12_se_done:
    ret

yev_w12_clear_err:
    mov qword ptr [rip + yev_w12_last_error], 0
    ret

# memzero: rdi = ptr, rsi = len. Clobbers rcx.
yev_w12_memzero:
    xor ecx, ecx
.Lw12_mz_loop:
    cmp rcx, rsi
    jae .Lw12_mz_done
    mov byte ptr [rdi + rcx], 0
    inc rcx
    jmp .Lw12_mz_loop
.Lw12_mz_done:
    ret

# memcpy: rdi = dst, rsi = src, rdx = len. Clobbers rcx, rax.
yev_w12_memcpy:
    xor ecx, ecx
.Lw12_mc_loop:
    cmp rcx, rdx
    jae .Lw12_mc_done
    movzx eax, byte ptr [rsi + rcx]
    mov [rdi + rcx], al
    inc rcx
    jmp .Lw12_mc_loop
.Lw12_mc_done:
    ret

# parse_ipv4_strict: rdi = ptr, rsi = len, rdx = out (4 bytes)
# -> rax = 1 ok / 0 invalid. Four decimal octets, 1-3 digits,
# no leading zeros (except "0" itself), each <= 255.
yev_w12_parse_ipv4:
    push rbx
    push r12
    push r13
    push r14
    push r15
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    xor r14d, r14d
    xor r15d, r15d
.Lw12_p4_octet:
    cmp r14, r12
    jae .Lw12_p4_fail
    xor eax, eax
    xor ecx, ecx
    mov r8, r14
.Lw12_p4_digit:
    cmp r14, r12
    jae .Lw12_p4_octet_done
    movzx edx, byte ptr [rbx + r14]
    cmp rdx, 46
    je .Lw12_p4_octet_done
    cmp rdx, 48
    jb .Lw12_p4_fail
    cmp rdx, 57
    ja .Lw12_p4_fail
    sub rdx, 48
    mov r10, rax
    shl rax, 3
    shl r10, 1
    add rax, r10
    add rax, rdx
    cmp rax, 255
    ja .Lw12_p4_fail
    inc rcx
    cmp rcx, 3
    ja .Lw12_p4_fail
    inc r14
    jmp .Lw12_p4_digit
.Lw12_p4_octet_done:
    test rcx, rcx
    jz .Lw12_p4_fail
    cmp rcx, 1
    jbe .Lw12_p4_store
    cmp byte ptr [rbx + r8], 48
    je .Lw12_p4_fail
.Lw12_p4_store:
    mov [r13 + r15], al
    inc r15
    cmp r15, 4
    jae .Lw12_p4_end
    cmp r14, r12
    jae .Lw12_p4_fail
    inc r14
    jmp .Lw12_p4_octet
.Lw12_p4_end:
    cmp r14, r12
    jne .Lw12_p4_fail
    mov rax, 1
    jmp .Lw12_p4_ret
.Lw12_p4_fail:
    xor eax, eax
.Lw12_p4_ret:
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# hexval: rdi = byte -> rax = 0..15 or -1.
yev_w12_hexval:
    mov rax, rdi
    cmp rax, 48
    jb .Lw12_hv_fail
    cmp rax, 57
    jbe .Lw12_hv_digit
    cmp rax, 97
    jb .Lw12_hv_upper_check
    cmp rax, 102
    ja .Lw12_hv_fail
    sub rax, 87
    ret
.Lw12_hv_upper_check:
    cmp rax, 65
    jb .Lw12_hv_fail
    cmp rax, 70
    ja .Lw12_hv_fail
    sub rax, 55
    ret
.Lw12_hv_digit:
    sub rax, 48
    ret
.Lw12_hv_fail:
    mov rax, -1
    ret

# parse_ip: rdi = ptr, rsi = len, rdx = out entry (32 bytes)
# -> rax = family (2/10) or 0. IPv4/IPv6 literals, optional
# [brackets] around IPv6, optional %scope on IPv6.
# Frame: groups at rsp..rsp+63 (8 qwords), v4 temp rsp+64.
yev_w12_parse_ip:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 96
    mov rbx, rdi
    mov r12, rsi
    mov r15, rdx
    test r12, r12
    jz .Lw12_pi_fail
    cmp byte ptr [rbx], 91
    jne .Lw12_pi_no_bracket
    cmp r12, 3
    jb .Lw12_pi_fail
    mov rax, r12
    dec rax
    cmp byte ptr [rbx + rax], 93
    jne .Lw12_pi_fail
    inc rbx
    sub r12, 2
.Lw12_pi_no_bracket:
    mov rdi, r15
    mov rsi, 32
    call yev_w12_memzero
    # contains ':'?
    xor ecx, ecx
    xor r8d, r8d
.Lw12_pi_scan:
    cmp rcx, r12
    jae .Lw12_pi_scanned
    cmp byte ptr [rbx + rcx], 58
    jne .Lw12_pi_scan_next
    mov r8, 1
.Lw12_pi_scan_next:
    inc rcx
    jmp .Lw12_pi_scan
.Lw12_pi_scanned:
    test r8, r8
    jnz .Lw12_pi_v6
    mov rdi, rbx
    mov rsi, r12
    lea rdx, [r15 + 8]
    call yev_w12_parse_ipv4
    test rax, rax
    jz .Lw12_pi_fail
    mov qword ptr [r15], 2
    mov rax, 2
    jmp .Lw12_pi_ret
.Lw12_pi_v6:
    # zone: %scope at the end (numeric scope id only)
    xor ecx, ecx
    mov qword ptr [rsp + 72], 0
.Lw12_pi_zone_scan:
    cmp rcx, r12
    jae .Lw12_pi_zone_done
    cmp byte ptr [rbx + rcx], 37
    je .Lw12_pi_zone_found
    inc rcx
    jmp .Lw12_pi_zone_scan
.Lw12_pi_zone_found:
    lea r8, [rcx + 1]
    cmp r8, r12
    jae .Lw12_pi_fail
    xor eax, eax
.Lw12_pi_zone_digit:
    cmp r8, r12
    jae .Lw12_pi_zone_store
    movzx edx, byte ptr [rbx + r8]
    cmp rdx, 48
    jb .Lw12_pi_fail
    cmp rdx, 57
    ja .Lw12_pi_fail
    sub rdx, 48
    mov r10, rax
    shl rax, 3
    shl r10, 1
    add rax, r10
    add rax, rdx
    mov r9, 4294967295
    cmp rax, r9
    ja .Lw12_pi_fail
    inc r8
    jmp .Lw12_pi_zone_digit
.Lw12_pi_zone_store:
    mov [rsp + 72], rax
    mov r12, rcx
.Lw12_pi_zone_done:
    test r12, r12
    jz .Lw12_pi_fail
    mov rdi, rsp
    mov rsi, 64
    call yev_w12_memzero
    xor r13d, r13d
    mov r14, -1
    xor ecx, ecx
    cmp byte ptr [rbx], 58
    jne .Lw12_pi_group_loop
    cmp r12, 2
    jb .Lw12_pi_fail
    cmp byte ptr [rbx + 1], 58
    jne .Lw12_pi_fail
    mov r14, 0
    mov rcx, 2
    cmp rcx, r12
    jae .Lw12_pi_expand
.Lw12_pi_group_loop:
    # embedded IPv4 tail? token until ':' or end contains '.'
    mov r8, rcx
    xor r9d, r9d
.Lw12_pi_tok_scan:
    cmp r8, r12
    jae .Lw12_pi_tok_scanned
    cmp byte ptr [rbx + r8], 58
    je .Lw12_pi_tok_scanned
    cmp byte ptr [rbx + r8], 46
    jne .Lw12_pi_tok_next
    mov r9, 1
.Lw12_pi_tok_next:
    inc r8
    jmp .Lw12_pi_tok_scan
.Lw12_pi_tok_scanned:
    test r9, r9
    jz .Lw12_pi_hex_group
    cmp r8, r12
    jne .Lw12_pi_fail
    cmp r13, 6
    ja .Lw12_pi_fail
    lea rdi, [rbx + rcx]
    mov rsi, r8
    sub rsi, rcx
    lea rdx, [rsp + 64]
    push rcx
    call yev_w12_parse_ipv4
    pop rcx
    test rax, rax
    jz .Lw12_pi_fail
    movzx eax, byte ptr [rsp + 64]
    shl rax, 8
    movzx edx, byte ptr [rsp + 65]
    or rax, rdx
    mov [rsp + r13 * 8], rax
    inc r13
    movzx eax, byte ptr [rsp + 66]
    shl rax, 8
    movzx edx, byte ptr [rsp + 67]
    or rax, rdx
    mov [rsp + r13 * 8], rax
    inc r13
    mov rcx, r12
    jmp .Lw12_pi_expand
.Lw12_pi_hex_group:
    xor eax, eax
    xor r8d, r8d
.Lw12_pi_hex_digit:
    cmp rcx, r12
    jae .Lw12_pi_hex_done
    movzx edi, byte ptr [rbx + rcx]
    cmp rdi, 58
    je .Lw12_pi_hex_done
    push rax
    push rcx
    push r8
    call yev_w12_hexval
    mov rdx, rax
    pop r8
    pop rcx
    pop rax
    cmp rdx, -1
    je .Lw12_pi_fail
    shl rax, 4
    or rax, rdx
    inc r8
    cmp r8, 4
    ja .Lw12_pi_fail
    inc rcx
    jmp .Lw12_pi_hex_digit
.Lw12_pi_hex_done:
    test r8, r8
    jz .Lw12_pi_fail
    cmp r13, 8
    jae .Lw12_pi_fail
    mov [rsp + r13 * 8], rax
    inc r13
    cmp rcx, r12
    jae .Lw12_pi_expand
    # s[rcx] == ':'
    inc rcx
    cmp rcx, r12
    jae .Lw12_pi_fail
    cmp byte ptr [rbx + rcx], 58
    jne .Lw12_pi_group_loop
    cmp r14, -1
    jne .Lw12_pi_fail
    mov r14, r13
    inc rcx
    cmp rcx, r12
    jae .Lw12_pi_expand
    jmp .Lw12_pi_group_loop
.Lw12_pi_expand:
    cmp r14, -1
    jne .Lw12_pi_expand_dc
    cmp r13, 8
    jne .Lw12_pi_fail
    xor ecx, ecx
.Lw12_pi_copy8:
    cmp rcx, 8
    jae .Lw12_pi_store_done
    mov rax, [rsp + rcx * 8]
    mov rdx, rax
    shr rdx, 8
    lea r8, [rcx * 2]
    mov [r15 + r8 + 8], dl
    mov [r15 + r8 + 9], al
    inc rcx
    jmp .Lw12_pi_copy8
.Lw12_pi_expand_dc:
    cmp r13, 7
    ja .Lw12_pi_fail
    # out index r8, src index rcx; zeros = 8 - r13 at r14
    xor ecx, ecx
    xor r8d, r8d
.Lw12_pi_dc_head:
    cmp rcx, r14
    jae .Lw12_pi_dc_zeros
    mov rax, [rsp + rcx * 8]
    mov rdx, rax
    shr rdx, 8
    lea r9, [r8 * 2]
    mov [r15 + r9 + 8], dl
    mov [r15 + r9 + 9], al
    inc rcx
    inc r8
    jmp .Lw12_pi_dc_head
.Lw12_pi_dc_zeros:
    mov rax, 8
    sub rax, r13
    add r8, rax
.Lw12_pi_dc_tail:
    cmp rcx, r13
    jae .Lw12_pi_store_done
    mov rax, [rsp + rcx * 8]
    mov rdx, rax
    shr rdx, 8
    lea r9, [r8 * 2]
    mov [r15 + r9 + 8], dl
    mov [r15 + r9 + 9], al
    inc rcx
    inc r8
    jmp .Lw12_pi_dc_tail
.Lw12_pi_store_done:
    mov qword ptr [r15], 10
    mov rax, [rsp + 72]
    mov [r15 + 24], rax
    mov rax, 10
    jmp .Lw12_pi_ret
.Lw12_pi_fail:
    xor eax, eax
.Lw12_pi_ret:
    add rsp, 96
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# append_dec: rdi = cursor, rsi = value (0..4294967295)
# -> rax = new cursor. Clobbers rcx, rdx, r8, r9.
yev_w12_append_dec:
    sub rsp, 24
    lea r8, [rsp + 24]
    mov rax, rsi
    mov rcx, 10
.Lw12_ad_loop:
    xor edx, edx
    div rcx
    add dl, 48
    dec r8
    mov [r8], dl
    test rax, rax
    jnz .Lw12_ad_loop
    mov rax, rdi
.Lw12_ad_copy:
    lea rcx, [rsp + 24]
    cmp r8, rcx
    jae .Lw12_ad_done
    movzx edx, byte ptr [r8]
    mov [rax], dl
    inc rax
    inc r8
    jmp .Lw12_ad_copy
.Lw12_ad_done:
    add rsp, 24
    ret

# is_mapped: rdi = entry -> rax = 1 if ::ffff:a.b.c.d
yev_w12_is_mapped:
    cmp qword ptr [rdi], 10
    jne .Lw12_im_no
    xor ecx, ecx
.Lw12_im_loop:
    cmp rcx, 10
    jae .Lw12_im_ff
    cmp byte ptr [rdi + rcx + 8], 0
    jne .Lw12_im_no
    inc rcx
    jmp .Lw12_im_loop
.Lw12_im_ff:
    cmp byte ptr [rdi + 18], 255
    jne .Lw12_im_no
    cmp byte ptr [rdi + 19], 255
    jne .Lw12_im_no
    mov rax, 1
    ret
.Lw12_im_no:
    xor eax, eax
    ret

# format_entry: rdi = entry, rsi = out buf (>= 64 bytes),
# rdx = unwrap_mapped (1: ::ffff:a.b.c.d prints as a.b.c.d,
# for peer/local hosts; 0: RFC 5952 mapped form)
# -> rax = length. Canonical: RFC 5952 for IPv6 (longest
# zero run of >= 2 compressed, lowercase, no leading zeros).
yev_w12_format_entry:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 80
    mov rbx, rdi
    mov r12, rsi
    mov r15, rdx
    cmp qword ptr [rbx], 2
    je .Lw12_fe_v4
    test r15, r15
    jz .Lw12_fe_v6
    mov rdi, rbx
    call yev_w12_is_mapped
    test rax, rax
    jnz .Lw12_fe_mapped
.Lw12_fe_v6:
    # groups into rsp..rsp+63
    xor ecx, ecx
.Lw12_fe_groups:
    cmp rcx, 8
    jae .Lw12_fe_run
    lea r8, [rcx * 2]
    movzx eax, byte ptr [rbx + r8 + 8]
    shl rax, 8
    movzx edx, byte ptr [rbx + r8 + 9]
    or rax, rdx
    mov [rsp + rcx * 8], rax
    inc rcx
    jmp .Lw12_fe_groups
.Lw12_fe_run:
    # longest zero run: r13 = start (-1), r14 = len
    mov r13, -1
    xor r14d, r14d
    xor ecx, ecx
.Lw12_fe_run_scan:
    cmp rcx, 8
    jae .Lw12_fe_emit_init
    cmp qword ptr [rsp + rcx * 8], 0
    jne .Lw12_fe_run_next
    mov r8, rcx
.Lw12_fe_run_count:
    cmp r8, 8
    jae .Lw12_fe_run_cmp
    cmp qword ptr [rsp + r8 * 8], 0
    jne .Lw12_fe_run_cmp
    inc r8
    jmp .Lw12_fe_run_count
.Lw12_fe_run_cmp:
    mov rax, r8
    sub rax, rcx
    cmp rax, r14
    jbe .Lw12_fe_run_skip
    mov r14, rax
    mov r13, rcx
.Lw12_fe_run_skip:
    mov rcx, r8
    jmp .Lw12_fe_run_scan
.Lw12_fe_run_next:
    inc rcx
    jmp .Lw12_fe_run_scan
.Lw12_fe_emit_init:
    cmp r14, 2
    jae .Lw12_fe_emit
    mov r13, -1
.Lw12_fe_emit:
    mov r15, r12
    xor ecx, ecx
.Lw12_fe_emit_loop:
    cmp rcx, 8
    jae .Lw12_fe_scope
    cmp rcx, r13
    je .Lw12_fe_emit_dc
    cmp r15, r12
    je .Lw12_fe_emit_group
    mov rax, r15
    dec rax
    cmp byte ptr [rax], 58
    je .Lw12_fe_emit_group
    mov byte ptr [r15], 58
    inc r15
.Lw12_fe_emit_group:
    # mapped tail: group 5 == 0xffff with head all zero and
    # this is the last-but-one group -> dotted form. Only
    # when unwrap was off (peer form unwraps earlier); the
    # RFC 5952 section 5 recommendation.
    cmp rcx, 6
    jne .Lw12_fe_hex
    mov rdi, rbx
    push rcx
    call yev_w12_is_mapped
    pop rcx
    test rax, rax
    jz .Lw12_fe_hex
    lea r8, [rbx + 20]
    jmp .Lw12_fe_dotted
.Lw12_fe_hex:
    mov rax, [rsp + rcx * 8]
    # emit hex without leading zeros via temp at rsp+64
    lea r8, [rsp + 72]
    test rax, rax
    jnz .Lw12_fe_hex_loop
    dec r8
    mov byte ptr [r8], 48
    jmp .Lw12_fe_hex_copy
.Lw12_fe_hex_loop:
    test rax, rax
    jz .Lw12_fe_hex_copy
    mov rdx, rax
    and rdx, 15
    cmp rdx, 10
    jb .Lw12_fe_hex_digit
    add rdx, 87
    jmp .Lw12_fe_hex_store
.Lw12_fe_hex_digit:
    add rdx, 48
.Lw12_fe_hex_store:
    dec r8
    mov [r8], dl
    shr rax, 4
    jmp .Lw12_fe_hex_loop
.Lw12_fe_hex_copy:
    lea rdx, [rsp + 72]
    cmp r8, rdx
    jae .Lw12_fe_group_done
    movzx eax, byte ptr [r8]
    mov [r15], al
    inc r15
    inc r8
    jmp .Lw12_fe_hex_copy
.Lw12_fe_group_done:
    inc rcx
    jmp .Lw12_fe_emit_loop
.Lw12_fe_emit_dc:
    mov byte ptr [r15], 58
    mov byte ptr [r15 + 1], 58
    add r15, 2
    add rcx, r14
    jmp .Lw12_fe_emit_loop
.Lw12_fe_scope:
    cmp qword ptr [rbx + 24], 0
    je .Lw12_fe_done
    mov byte ptr [r15], 37
    inc r15
    mov rdi, r15
    mov rsi, [rbx + 24]
    call yev_w12_append_dec
    mov r15, rax
.Lw12_fe_done:
    mov rax, r15
    sub rax, r12
    jmp .Lw12_fe_ret
.Lw12_fe_mapped:
    lea r8, [rbx + 20]
    mov r15, r12
    jmp .Lw12_fe_dotted
.Lw12_fe_v4:
    lea r8, [rbx + 8]
    mov r15, r12
.Lw12_fe_dotted:
    xor ecx, ecx
.Lw12_fe_dotted_loop:
    cmp rcx, 4
    jae .Lw12_fe_dotted_done
    test rcx, rcx
    jz .Lw12_fe_dotted_num
    mov byte ptr [r15], 46
    inc r15
.Lw12_fe_dotted_num:
    movzx esi, byte ptr [r8 + rcx]
    mov rdi, r15
    push rcx
    push r8
    call yev_w12_append_dec
    pop r8
    pop rcx
    mov r15, rax
    inc rcx
    jmp .Lw12_fe_dotted_loop
.Lw12_fe_dotted_done:
    mov rax, r15
    sub rax, r12
.Lw12_fe_ret:
    add rsp, 80
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# format_entry_string: rdi = entry, rsi = unwrap -> String*
yev_w12_format_entry_string:
    push rbx
    sub rsp, 80
    mov rdx, rsi
    lea rsi, [rsp + 8]
    call yev_w12_format_entry
    lea rdi, [rsp + 8]
    mov rsi, rax
    call yev_rt_string_from
    add rsp, 80
    pop rbx
    ret

# sockaddr_from_entry: rdi = entry, rsi = port, rdx = out
# (32 bytes) -> rax = sockaddr length (16 or 28)
yev_w12_sockaddr:
    push rbx
    mov rbx, rdx
    mov r8, rdi
    mov r9, rsi
    mov rdi, rbx
    push r8
    push r9
    mov rsi, 32
    call yev_w12_memzero
    pop r9
    pop r8
    mov rax, [r8]
    mov [rbx], al
    mov rax, r9
    shr rax, 8
    mov [rbx + 2], al
    mov rax, r9
    mov [rbx + 3], al
    cmp qword ptr [r8], 2
    je .Lw12_sa_v4
    lea rdi, [rbx + 8]
    lea rsi, [r8 + 8]
    mov rdx, 16
    call yev_w12_memcpy
    mov rax, [r8 + 24]
    mov [rbx + 24], rax
    mov rax, 28
    pop rbx
    ret
.Lw12_sa_v4:
    lea rdi, [rbx + 4]
    lea rsi, [r8 + 8]
    mov rdx, 4
    call yev_w12_memcpy
    mov rax, 16
    pop rbx
    ret

# entry_from_sockaddr: rdi = sockaddr, rsi = out entry
# -> rax = family or 0; port returned in rdx.
yev_w12_entry_from_sa:
    push rbx
    push r12
    sub rsp, 8
    mov rbx, rdi
    mov r12, rsi
    mov rdi, r12
    mov rsi, 32
    call yev_w12_memzero
    movzx eax, byte ptr [rbx]
    cmp rax, 2
    je .Lw12_ef_v4
    cmp rax, 10
    je .Lw12_ef_v6
    xor eax, eax
    mov rdx, -1
    jmp .Lw12_ef_ret
.Lw12_ef_v4:
    mov qword ptr [r12], 2
    lea rdi, [r12 + 8]
    lea rsi, [rbx + 4]
    mov rdx, 4
    call yev_w12_memcpy
    mov rax, 2
    jmp .Lw12_ef_port
.Lw12_ef_v6:
    mov qword ptr [r12], 10
    lea rdi, [r12 + 8]
    lea rsi, [rbx + 8]
    mov rdx, 16
    call yev_w12_memcpy
    mov eax, [rbx + 24]
    mov [r12 + 24], rax
    mov rax, 10
.Lw12_ef_port:
    movzx edx, byte ptr [rbx + 2]
    shl rdx, 8
    movzx ecx, byte ptr [rbx + 3]
    or rdx, rcx
.Lw12_ef_ret:
    add rsp, 8
    pop r12
    pop rbx
    ret

# add_entry: rdi = list, rsi = count, rdx = entry,
# rcx = want family (0/2/10) -> rax = new count.
# Maps IPv4 to ::ffff: for want=10 and unwraps mapped for
# want=2; skips other family mismatches; deduplicates;
# caps the list at 16.
yev_w12_add_entry:
    push rbx
    push r12
    push r13
    push r14
    sub rsp, 72
    mov rbx, rdi
    mov r12, rsi
    mov r13, rcx
    cmp r12, 16
    jae .Lw12_ae_done
    lea rdi, [rsp + 8]
    mov rsi, rdx
    mov rdx, 32
    call yev_w12_memcpy
    test r13, r13
    jz .Lw12_ae_dedup
    cmp [rsp + 8], r13
    je .Lw12_ae_dedup
    cmp r13, 10
    je .Lw12_ae_map
    # want=2, entry must be mapped v6 to unwrap
    lea rdi, [rsp + 8]
    call yev_w12_is_mapped
    test rax, rax
    jz .Lw12_ae_done
    lea rdi, [rsp + 16]
    lea rsi, [rsp + 28]
    mov rdx, 4
    call yev_w12_memcpy
    mov qword ptr [rsp + 8], 2
    lea rdi, [rsp + 20]
    mov rsi, 20
    call yev_w12_memzero
    jmp .Lw12_ae_dedup
.Lw12_ae_map:
    cmp qword ptr [rsp + 8], 2
    jne .Lw12_ae_done
    lea rdi, [rsp + 40]
    lea rsi, [rsp + 16]
    mov rdx, 4
    call yev_w12_memcpy
    lea rdi, [rsp + 16]
    mov rsi, 24
    call yev_w12_memzero
    mov qword ptr [rsp + 8], 10
    mov byte ptr [rsp + 26], 255
    mov byte ptr [rsp + 27], 255
    lea rdi, [rsp + 28]
    lea rsi, [rsp + 40]
    mov rdx, 4
    call yev_w12_memcpy
.Lw12_ae_dedup:
    xor ecx, ecx
.Lw12_ae_dedup_loop:
    cmp rcx, r12
    jae .Lw12_ae_append
    lea r8, [rcx * 4]
    shl r8, 3
    lea r8, [rbx + r8]
    mov rax, [rsp + 8]
    cmp rax, [r8]
    jne .Lw12_ae_dedup_next
    mov rax, [rsp + 16]
    cmp rax, [r8 + 8]
    jne .Lw12_ae_dedup_next
    mov rax, [rsp + 24]
    cmp rax, [r8 + 16]
    jne .Lw12_ae_dedup_next
    mov rax, [rsp + 32]
    cmp rax, [r8 + 24]
    je .Lw12_ae_done
.Lw12_ae_dedup_next:
    inc rcx
    jmp .Lw12_ae_dedup_loop
.Lw12_ae_append:
    lea r8, [r12 * 4]
    shl r8, 3
    lea rdi, [rbx + r8]
    lea rsi, [rsp + 8]
    mov rdx, 32
    call yev_w12_memcpy
    inc r12
.Lw12_ae_done:
    mov rax, r12
    add rsp, 72
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# name_eq_ci: rdi = a ptr, rsi = a len, rdx = b ptr,
# rcx = b len -> rax = 1 if equal ignoring ASCII case and
# one trailing dot on either side.
yev_w12_name_eq_ci:
    cmp rsi, 1
    jbe .Lw12_ne_a_done
    mov rax, rsi
    dec rax
    cmp byte ptr [rdi + rax], 46
    jne .Lw12_ne_a_done
    dec rsi
.Lw12_ne_a_done:
    cmp rcx, 1
    jbe .Lw12_ne_b_done
    mov rax, rcx
    dec rax
    cmp byte ptr [rdx + rax], 46
    jne .Lw12_ne_b_done
    dec rcx
.Lw12_ne_b_done:
    cmp rsi, rcx
    jne .Lw12_ne_no
    xor r8d, r8d
.Lw12_ne_loop:
    cmp r8, rsi
    jae .Lw12_ne_yes
    movzx eax, byte ptr [rdi + r8]
    cmp rax, 65
    jb .Lw12_ne_a_ok
    cmp rax, 90
    ja .Lw12_ne_a_ok
    add rax, 32
.Lw12_ne_a_ok:
    movzx r9d, byte ptr [rdx + r8]
    cmp r9, 65
    jb .Lw12_ne_b_ok
    cmp r9, 90
    ja .Lw12_ne_b_ok
    add r9, 32
.Lw12_ne_b_ok:
    cmp rax, r9
    jne .Lw12_ne_no
    inc r8
    jmp .Lw12_ne_loop
.Lw12_ne_yes:
    mov rax, 1
    ret
.Lw12_ne_no:
    xor eax, eax
    ret

# read_small_file: rdi = NUL-terminated path,
# rsi = out length ptr -> rax = alloc'd buffer (65536) or 0.
yev_w12_read_small_file:
    push rbx
    push r12
    push r13
    mov r12, rsi
    mov rax, 2
    xor esi, esi
    xor edx, edx
    syscall
    test rax, rax
    js .Lw12_rf_fail
    mov rbx, rax
    mov edi, 65536
    call yev_rt_alloc_zero
    mov r13, rax
    xor ecx, ecx
.Lw12_rf_loop:
    cmp rcx, 65535
    jae .Lw12_rf_done
    mov rax, 0
    mov rdi, rbx
    lea rsi, [r13 + rcx]
    mov rdx, 65535
    sub rdx, rcx
    push rcx
    syscall
    pop rcx
    cmp rax, -4
    je .Lw12_rf_loop
    test rax, rax
    jle .Lw12_rf_done
    add rcx, rax
    jmp .Lw12_rf_loop
.Lw12_rf_done:
    mov [r12], rcx
    mov rax, 3
    mov rdi, rbx
    syscall
    mov rax, r13
    jmp .Lw12_rf_ret
.Lw12_rf_fail:
    xor eax, eax
.Lw12_rf_ret:
    pop r13
    pop r12
    pop rbx
    ret

# hosts_resolve: rdi = host ptr, rsi = host len,
# rdx = list, rcx = want -> rax = count added from
# /etc/hosts (all matching lines, in file order).
# Frame slots: rsp+0 file len, rsp+8 entry (32),
# rsp+40 addr tok ptr, rsp+48 addr tok len.
yev_w12_hosts_resolve:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 80
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    xor r15d, r15d
    lea rdi, [rip + .Lw12_path_hosts]
    lea rsi, [rsp]
    call yev_w12_read_small_file
    test rax, rax
    jz .Lw12_hr_done
    mov [rsp + 56], rax
    xor ecx, ecx
.Lw12_hr_line:
    cmp rcx, [rsp]
    jae .Lw12_hr_finish
    mov r8, [rsp + 56]
    # skip blank space / comment / empty line
.Lw12_hr_skip_ws:
    cmp rcx, [rsp]
    jae .Lw12_hr_finish
    movzx eax, byte ptr [r8 + rcx]
    cmp rax, 32
    je .Lw12_hr_ws_next
    cmp rax, 9
    je .Lw12_hr_ws_next
    cmp rax, 13
    je .Lw12_hr_ws_next
    cmp rax, 10
    je .Lw12_hr_ws_next
    jmp .Lw12_hr_line_start
.Lw12_hr_ws_next:
    inc rcx
    jmp .Lw12_hr_skip_ws
.Lw12_hr_line_start:
    cmp rax, 35
    je .Lw12_hr_skip_line
    # first token = address
    lea rax, [r8 + rcx]
    mov [rsp + 40], rax
    mov r9, rcx
.Lw12_hr_addr_tok:
    cmp rcx, [rsp]
    jae .Lw12_hr_addr_done
    movzx eax, byte ptr [r8 + rcx]
    cmp rax, 32
    je .Lw12_hr_addr_done
    cmp rax, 9
    je .Lw12_hr_addr_done
    cmp rax, 10
    je .Lw12_hr_addr_done
    cmp rax, 13
    je .Lw12_hr_addr_done
    cmp rax, 35
    je .Lw12_hr_addr_done
    inc rcx
    jmp .Lw12_hr_addr_tok
.Lw12_hr_addr_done:
    mov rax, rcx
    sub rax, r9
    mov [rsp + 48], rax
    # name tokens until EOL/comment
.Lw12_hr_name_loop:
    cmp rcx, [rsp]
    jae .Lw12_hr_finish
    movzx eax, byte ptr [r8 + rcx]
    cmp rax, 10
    je .Lw12_hr_line_next
    cmp rax, 35
    je .Lw12_hr_skip_line
    cmp rax, 32
    je .Lw12_hr_name_ws
    cmp rax, 9
    je .Lw12_hr_name_ws
    cmp rax, 13
    je .Lw12_hr_name_ws
    mov r9, rcx
.Lw12_hr_name_tok:
    cmp rcx, [rsp]
    jae .Lw12_hr_name_check
    movzx eax, byte ptr [r8 + rcx]
    cmp rax, 32
    je .Lw12_hr_name_check
    cmp rax, 9
    je .Lw12_hr_name_check
    cmp rax, 10
    je .Lw12_hr_name_check
    cmp rax, 13
    je .Lw12_hr_name_check
    cmp rax, 35
    je .Lw12_hr_name_check
    inc rcx
    jmp .Lw12_hr_name_tok
.Lw12_hr_name_check:
    lea rdi, [r8 + r9]
    mov rsi, rcx
    sub rsi, r9
    mov rdx, rbx
    push rcx
    push r8
    mov rcx, r12
    call yev_w12_name_eq_ci
    pop r8
    pop rcx
    test rax, rax
    jz .Lw12_hr_name_loop
    mov rdi, [rsp + 40]
    mov rsi, [rsp + 48]
    lea rdx, [rsp + 8]
    push rcx
    push r8
    call yev_w12_parse_ip
    pop r8
    pop rcx
    test rax, rax
    jz .Lw12_hr_name_loop
    mov rdi, r13
    mov rsi, r15
    lea rdx, [rsp + 8]
    push rcx
    push r8
    mov rcx, r14
    call yev_w12_add_entry
    pop r8
    pop rcx
    mov r15, rax
    jmp .Lw12_hr_name_loop
.Lw12_hr_name_ws:
    inc rcx
    jmp .Lw12_hr_name_loop
.Lw12_hr_skip_line:
    cmp rcx, [rsp]
    jae .Lw12_hr_finish
    cmp byte ptr [r8 + rcx], 10
    je .Lw12_hr_line_next
    inc rcx
    jmp .Lw12_hr_skip_line
.Lw12_hr_line_next:
    inc rcx
    jmp .Lw12_hr_line
.Lw12_hr_finish:
    mov rdi, [rsp + 56]
    call yev_rt_free
.Lw12_hr_done:
    mov rax, r15
    add rsp, 80
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# resolv_servers: rdi = out list (4 entries) -> rax = count
# of nameserver literals in /etc/resolv.conf.
yev_w12_resolv_servers:
    push rbx
    push r12
    push r13
    push r14
    sub rsp, 72
    mov rbx, rdi
    xor r12d, r12d
    lea rdi, [rip + .Lw12_path_resolv]
    lea rsi, [rsp]
    call yev_w12_read_small_file
    test rax, rax
    jz .Lw12_rs_done
    mov r13, rax
    xor ecx, ecx
.Lw12_rs_line:
    cmp rcx, [rsp]
    jae .Lw12_rs_finish
    movzx eax, byte ptr [r13 + rcx]
    cmp rax, 32
    je .Lw12_rs_ws
    cmp rax, 9
    je .Lw12_rs_ws
    cmp rax, 13
    je .Lw12_rs_ws
    cmp rax, 10
    je .Lw12_rs_ws
    cmp rax, 35
    je .Lw12_rs_skip_line
    cmp rax, 59
    je .Lw12_rs_skip_line
    # token 1
    mov r8, rcx
.Lw12_rs_tok1:
    cmp rcx, [rsp]
    jae .Lw12_rs_finish
    movzx eax, byte ptr [r13 + rcx]
    cmp rax, 32
    je .Lw12_rs_tok1_done
    cmp rax, 9
    je .Lw12_rs_tok1_done
    cmp rax, 10
    je .Lw12_rs_tok1_done
    cmp rax, 13
    je .Lw12_rs_tok1_done
    inc rcx
    jmp .Lw12_rs_tok1
.Lw12_rs_tok1_done:
    lea rdi, [r13 + r8]
    mov rsi, rcx
    sub rsi, r8
    lea rdx, [rip + .Lw12_str_nameserver]
    push rcx
    mov rcx, 10
    call yev_w12_name_eq_ci
    pop rcx
    test rax, rax
    jz .Lw12_rs_skip_line
.Lw12_rs_skip_ws2:
    cmp rcx, [rsp]
    jae .Lw12_rs_finish
    movzx eax, byte ptr [r13 + rcx]
    cmp rax, 32
    je .Lw12_rs_ws2_next
    cmp rax, 9
    je .Lw12_rs_ws2_next
    jmp .Lw12_rs_tok2
.Lw12_rs_ws2_next:
    inc rcx
    jmp .Lw12_rs_skip_ws2
.Lw12_rs_tok2:
    mov r8, rcx
.Lw12_rs_tok2_loop:
    cmp rcx, [rsp]
    jae .Lw12_rs_tok2_done
    movzx eax, byte ptr [r13 + rcx]
    cmp rax, 32
    je .Lw12_rs_tok2_done
    cmp rax, 9
    je .Lw12_rs_tok2_done
    cmp rax, 10
    je .Lw12_rs_tok2_done
    cmp rax, 13
    je .Lw12_rs_tok2_done
    cmp rax, 35
    je .Lw12_rs_tok2_done
    cmp rax, 59
    je .Lw12_rs_tok2_done
    inc rcx
    jmp .Lw12_rs_tok2_loop
.Lw12_rs_tok2_done:
    cmp r12, 4
    jae .Lw12_rs_skip_line
    lea rdi, [r13 + r8]
    mov rsi, rcx
    sub rsi, r8
    lea rdx, [rsp + 8]
    push rcx
    call yev_w12_parse_ip
    pop rcx
    test rax, rax
    jz .Lw12_rs_skip_line
    mov rdi, rbx
    mov rsi, r12
    lea rdx, [rsp + 8]
    push rcx
    xor ecx, ecx
    call yev_w12_add_entry
    pop rcx
    mov r12, rax
    jmp .Lw12_rs_skip_line
.Lw12_rs_ws:
    inc rcx
    jmp .Lw12_rs_line
.Lw12_rs_skip_line:
    cmp rcx, [rsp]
    jae .Lw12_rs_finish
    cmp byte ptr [r13 + rcx], 10
    je .Lw12_rs_line_next
    inc rcx
    jmp .Lw12_rs_skip_line
.Lw12_rs_line_next:
    inc rcx
    jmp .Lw12_rs_line
.Lw12_rs_finish:
    mov rdi, r13
    call yev_rt_free
.Lw12_rs_done:
    mov rax, r12
    add rsp, 72
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# dns_skip_name: rdi = msg, rsi = msg len, rdx = pos
# -> rax = pos after the name, or -1.
yev_w12_dns_skip_name:
    mov rcx, rdx
.Lw12_dsn_loop:
    cmp rcx, rsi
    jae .Lw12_dsn_fail
    movzx eax, byte ptr [rdi + rcx]
    test rax, rax
    jz .Lw12_dsn_end
    cmp rax, 192
    jae .Lw12_dsn_ptr
    cmp rax, 63
    ja .Lw12_dsn_fail
    lea rcx, [rcx + rax + 1]
    jmp .Lw12_dsn_loop
.Lw12_dsn_end:
    lea rax, [rcx + 1]
    ret
.Lw12_dsn_ptr:
    lea rax, [rcx + 2]
    cmp rax, rsi
    ja .Lw12_dsn_fail
    ret
.Lw12_dsn_fail:
    mov rax, -1
    ret

# dns_decode_name: rdi = msg, rsi = msg len, rdx = pos,
# rcx = out buf, r8 = out cap -> rax = dotted length or -1.
yev_w12_dns_decode_name:
    push rbx
    push r12
    push r13
    push r14
    push r15
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov r15, r8
    xor ecx, ecx
    xor r9d, r9d
.Lw12_ddn_loop:
    cmp r13, r12
    jae .Lw12_ddn_fail
    movzx eax, byte ptr [rbx + r13]
    test rax, rax
    jz .Lw12_ddn_done
    cmp rax, 192
    jae .Lw12_ddn_ptr
    cmp rax, 63
    ja .Lw12_ddn_fail
    mov r10, rax
    test rcx, rcx
    jz .Lw12_ddn_label
    cmp rcx, r15
    jae .Lw12_ddn_fail
    mov byte ptr [r14 + rcx], 46
    inc rcx
.Lw12_ddn_label:
    lea rax, [r13 + r10 + 1]
    cmp rax, r12
    ja .Lw12_ddn_fail
    xor r11d, r11d
.Lw12_ddn_copy:
    cmp r11, r10
    jae .Lw12_ddn_label_done
    cmp rcx, r15
    jae .Lw12_ddn_fail
    lea rax, [r13 + r11 + 1]
    movzx eax, byte ptr [rbx + rax]
    mov [r14 + rcx], al
    inc rcx
    inc r11
    jmp .Lw12_ddn_copy
.Lw12_ddn_label_done:
    lea r13, [r13 + r10 + 1]
    jmp .Lw12_ddn_loop
.Lw12_ddn_ptr:
    lea rax, [r13 + 2]
    cmp rax, r12
    ja .Lw12_ddn_fail
    movzx eax, byte ptr [rbx + r13]
    and rax, 63
    shl rax, 8
    movzx edx, byte ptr [rbx + r13 + 1]
    or rax, rdx
    mov r13, rax
    inc r9
    cmp r9, 16
    ja .Lw12_ddn_fail
    jmp .Lw12_ddn_loop
.Lw12_ddn_done:
    mov rax, rcx
    jmp .Lw12_ddn_ret
.Lw12_ddn_fail:
    mov rax, -1
.Lw12_ddn_ret:
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# dns_query: rdi = ctx, rsi = server entry, rdx = qtype
# ctx: +0 list, +8 want, +16 count (in/out), +24 name ptr,
# +32 name len, +40 cname buf, +48 cname len (out),
# +56 status out (0 ok, 1 transport, 2 retryable rcode,
# 3 NXDOMAIN). -> rax = addresses added.
# Frame: query rsp+0 (512), resp rsp+512 (2048),
# sockaddr rsp+2560, entry rsp+2592, timeval rsp+2624,
# id rsp+2640, fd rsp+2648, qlen rsp+2656, added rsp+2664.
yev_w12_dns_query:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 2704
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov qword ptr [rbx + 56], 1
    mov qword ptr [rsp + 2664], 0
    # id from getrandom, fallback to clock
    mov rax, 318
    lea rdi, [rsp + 2640]
    mov rsi, 2
    xor edx, edx
    syscall
    cmp rax, 2
    je .Lw12_dq_header
    mov rax, 228
    xor edi, edi
    lea rsi, [rsp + 2624]
    syscall
    mov rax, [rsp + 2632]
    mov [rsp + 2640], rax
.Lw12_dq_header:
    mov rdi, rsp
    mov rsi, 512
    call yev_w12_memzero
    movzx eax, byte ptr [rsp + 2640]
    mov [rsp], al
    movzx eax, byte ptr [rsp + 2641]
    mov [rsp + 1], al
    mov byte ptr [rsp + 2], 1
    mov byte ptr [rsp + 5], 1
    # encode labels from ctx name
    mov r14, [rbx + 24]
    mov r15, [rbx + 32]
    cmp r15, 1
    jbe .Lw12_dq_name_len_ok
    mov rax, r15
    dec rax
    cmp byte ptr [r14 + rax], 46
    jne .Lw12_dq_name_len_ok
    dec r15
.Lw12_dq_name_len_ok:
    test r15, r15
    jz .Lw12_dq_fail
    cmp r15, 253
    ja .Lw12_dq_fail
    mov rcx, 12
    xor r8d, r8d
.Lw12_dq_label:
    mov r9, r8
.Lw12_dq_label_scan:
    cmp r9, r15
    jae .Lw12_dq_label_done
    cmp byte ptr [r14 + r9], 46
    je .Lw12_dq_label_done
    movzx eax, byte ptr [r14 + r9]
    cmp rax, 45
    je .Lw12_dq_char_ok
    cmp rax, 95
    je .Lw12_dq_char_ok
    cmp rax, 48
    jb .Lw12_dq_fail
    cmp rax, 57
    jbe .Lw12_dq_char_ok
    cmp rax, 65
    jb .Lw12_dq_fail
    cmp rax, 90
    jbe .Lw12_dq_char_ok
    cmp rax, 97
    jb .Lw12_dq_fail
    cmp rax, 122
    ja .Lw12_dq_fail
.Lw12_dq_char_ok:
    inc r9
    jmp .Lw12_dq_label_scan
.Lw12_dq_label_done:
    mov rax, r9
    sub rax, r8
    test rax, rax
    jz .Lw12_dq_fail
    cmp rax, 63
    ja .Lw12_dq_fail
    mov [rsp + rcx], al
    inc rcx
    xor r10d, r10d
.Lw12_dq_label_copy:
    cmp r10, rax
    jae .Lw12_dq_label_copied
    lea r11, [r8 + r10]
    movzx edx, byte ptr [r14 + r11]
    mov [rsp + rcx], dl
    inc rcx
    inc r10
    jmp .Lw12_dq_label_copy
.Lw12_dq_label_copied:
    cmp r9, r15
    jae .Lw12_dq_name_done
    lea r8, [r9 + 1]
    jmp .Lw12_dq_label
.Lw12_dq_name_done:
    mov byte ptr [rsp + rcx], 0
    inc rcx
    mov rax, r13
    shr rax, 8
    mov [rsp + rcx], al
    mov rax, r13
    mov [rsp + rcx + 1], al
    mov byte ptr [rsp + rcx + 2], 0
    mov byte ptr [rsp + rcx + 3], 1
    add rcx, 4
    mov [rsp + 2656], rcx
    # socket + connect to server:53
    mov rax, 41
    mov rdi, [r12]
    mov rsi, 2
    xor edx, edx
    syscall
    test rax, rax
    js .Lw12_dq_fail
    mov [rsp + 2648], rax
    mov rdi, r12
    mov rsi, 53
    lea rdx, [rsp + 2560]
    call yev_w12_sockaddr
    mov rdx, rax
    mov rax, 42
    mov rdi, [rsp + 2648]
    lea rsi, [rsp + 2560]
    syscall
    test rax, rax
    jnz .Lw12_dq_close_fail
    mov qword ptr [rsp + 2624], 2
    mov qword ptr [rsp + 2632], 0
    mov rax, 54
    mov rdi, [rsp + 2648]
    mov rsi, 1
    mov rdx, 20
    lea r10, [rsp + 2624]
    mov r8, 16
    syscall
    mov rax, 44
    mov rdi, [rsp + 2648]
    mov rsi, rsp
    mov rdx, [rsp + 2656]
    xor r10d, r10d
    xor r8d, r8d
    xor r9d, r9d
    syscall
    cmp rax, [rsp + 2656]
    jne .Lw12_dq_close_fail
    xor r14d, r14d
.Lw12_dq_recv:
    cmp r14, 4
    jae .Lw12_dq_close_fail
    inc r14
    mov rax, 45
    mov rdi, [rsp + 2648]
    lea rsi, [rsp + 512]
    mov rdx, 2048
    xor r10d, r10d
    xor r8d, r8d
    xor r9d, r9d
    syscall
    cmp rax, -4
    je .Lw12_dq_recv
    test rax, rax
    js .Lw12_dq_close_fail
    mov r15, rax
    cmp r15, 12
    jb .Lw12_dq_recv
    movzx eax, byte ptr [rsp + 512]
    cmp al, [rsp]
    jne .Lw12_dq_recv
    movzx eax, byte ptr [rsp + 513]
    cmp al, [rsp + 1]
    jne .Lw12_dq_recv
    movzx eax, byte ptr [rsp + 514]
    and rax, 128
    jz .Lw12_dq_recv
    movzx eax, byte ptr [rsp + 515]
    and rax, 15
    test rax, rax
    jz .Lw12_dq_parse
    cmp rax, 3
    je .Lw12_dq_nxdomain
    mov qword ptr [rbx + 56], 2
    jmp .Lw12_dq_close_ok
.Lw12_dq_nxdomain:
    mov qword ptr [rbx + 56], 3
    jmp .Lw12_dq_close_ok
.Lw12_dq_parse:
    mov qword ptr [rbx + 56], 0
    # skip questions
    movzx r8d, byte ptr [rsp + 516]
    shl r8, 8
    movzx eax, byte ptr [rsp + 517]
    or r8, rax
    mov rcx, 12
.Lw12_dq_skip_q:
    test r8, r8
    jz .Lw12_dq_answers
    lea rdi, [rsp + 512]
    mov rsi, r15
    mov rdx, rcx
    push r8
    push rcx
    call yev_w12_dns_skip_name
    pop rcx
    pop r8
    cmp rax, -1
    je .Lw12_dq_close_ok
    lea rcx, [rax + 4]
    cmp rcx, r15
    ja .Lw12_dq_close_ok
    dec r8
    jmp .Lw12_dq_skip_q
.Lw12_dq_answers:
    movzx r8d, byte ptr [rsp + 518]
    shl r8, 8
    movzx eax, byte ptr [rsp + 519]
    or r8, rax
.Lw12_dq_answer_loop:
    test r8, r8
    jz .Lw12_dq_close_ok
    lea rdi, [rsp + 512]
    mov rsi, r15
    mov rdx, rcx
    push r8
    push rcx
    call yev_w12_dns_skip_name
    pop rcx
    pop r8
    cmp rax, -1
    je .Lw12_dq_close_ok
    mov rcx, rax
    lea rax, [rcx + 10]
    cmp rax, r15
    ja .Lw12_dq_close_ok
    lea r9, [rsp + 512]
    movzx eax, byte ptr [r9 + rcx]
    shl rax, 8
    movzx edx, byte ptr [r9 + rcx + 1]
    or rax, rdx
    mov [rsp + 2672], rax
    movzx eax, byte ptr [r9 + rcx + 8]
    shl rax, 8
    movzx edx, byte ptr [r9 + rcx + 9]
    or rax, rdx
    mov [rsp + 2680], rax
    lea rcx, [rcx + 10]
    lea rax, [rcx + rax]
    cmp rax, r15
    ja .Lw12_dq_close_ok
    cmp qword ptr [rsp + 2672], 5
    je .Lw12_dq_cname
    cmp [rsp + 2672], r13
    jne .Lw12_dq_next_answer
    cmp r13, 1
    je .Lw12_dq_a
    cmp r13, 28
    je .Lw12_dq_aaaa
    jmp .Lw12_dq_next_answer
.Lw12_dq_a:
    cmp qword ptr [rsp + 2680], 4
    jne .Lw12_dq_next_answer
    lea rdi, [rsp + 2592]
    mov rsi, 32
    push rcx
    push r8
    call yev_w12_memzero
    pop r8
    pop rcx
    mov qword ptr [rsp + 2592], 2
    lea rdi, [rsp + 2600]
    lea rsi, [rsp + 512]
    add rsi, rcx
    mov rdx, 4
    push rcx
    push r8
    call yev_w12_memcpy
    pop r8
    pop rcx
    jmp .Lw12_dq_add
.Lw12_dq_aaaa:
    cmp qword ptr [rsp + 2680], 16
    jne .Lw12_dq_next_answer
    lea rdi, [rsp + 2592]
    mov rsi, 32
    push rcx
    push r8
    call yev_w12_memzero
    pop r8
    pop rcx
    mov qword ptr [rsp + 2592], 10
    lea rdi, [rsp + 2600]
    lea rsi, [rsp + 512]
    add rsi, rcx
    mov rdx, 16
    push rcx
    push r8
    call yev_w12_memcpy
    pop r8
    pop rcx
.Lw12_dq_add:
    mov rdi, [rbx]
    mov rsi, [rbx + 16]
    lea rdx, [rsp + 2592]
    push rcx
    push r8
    mov rcx, [rbx + 8]
    call yev_w12_add_entry
    pop r8
    pop rcx
    cmp rax, [rbx + 16]
    je .Lw12_dq_next_answer
    mov [rbx + 16], rax
    inc qword ptr [rsp + 2664]
    jmp .Lw12_dq_next_answer
.Lw12_dq_cname:
    lea rdi, [rsp + 512]
    mov rsi, r15
    mov rdx, rcx
    push rcx
    push r8
    mov rcx, [rbx + 40]
    mov r8, 255
    call yev_w12_dns_decode_name
    pop r8
    pop rcx
    cmp rax, -1
    je .Lw12_dq_next_answer
    mov [rbx + 48], rax
.Lw12_dq_next_answer:
    add rcx, [rsp + 2680]
    dec r8
    jmp .Lw12_dq_answer_loop
.Lw12_dq_close_ok:
    mov rax, 3
    mov rdi, [rsp + 2648]
    syscall
    mov rax, [rsp + 2664]
    jmp .Lw12_dq_ret
.Lw12_dq_close_fail:
    mov rax, 3
    mov rdi, [rsp + 2648]
    syscall
.Lw12_dq_fail:
    xor eax, eax
.Lw12_dq_ret:
    add rsp, 2704
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# dns_resolve: rdi = host ptr, rsi = len, rdx = list,
# rcx = want -> rax = count. AAAA before A, CNAME chase
# (max 3 hops), servers from /etc/resolv.conf in order.
# Frame: servers rsp+0 (128), ctx rsp+128 (64),
# name rsp+192 (256), cname rsp+448 (256), hops rsp+704,
# server count rsp+712, qtype rsp+720, srv idx rsp+728.
yev_w12_dns_resolve:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 768
    mov r13, rdx
    mov r14, rcx
    cmp rsi, 253
    ja .Lw12_dr_fail
    lea r12, [rsp + 192]
    mov [rsp + 736], rsi
    mov rdx, rsi
    mov rsi, rdi
    mov rdi, r12
    call yev_w12_memcpy
    mov rdi, rsp
    call yev_w12_resolv_servers
    test rax, rax
    jz .Lw12_dr_fail
    mov [rsp + 712], rax
    lea rbx, [rsp + 128]
    mov [rbx], r13
    mov [rbx + 8], r14
    mov qword ptr [rbx + 16], 0
    lea rax, [rsp + 448]
    mov [rbx + 40], rax
    mov qword ptr [rsp + 704], 0
.Lw12_dr_hop:
    mov qword ptr [rbx + 48], 0
    lea rax, [rsp + 192]
    mov [rbx + 24], rax
    mov rax, [rsp + 736]
    mov [rbx + 32], rax
    mov qword ptr [rsp + 744], 0
    # qtype sequence: 28 then 1, filtered by want
    mov qword ptr [rsp + 720], 28
.Lw12_dr_qtype:
    cmp qword ptr [rsp + 720], 28
    jne .Lw12_dr_qtype_a
    cmp r14, 2
    je .Lw12_dr_next_qtype
    jmp .Lw12_dr_servers
.Lw12_dr_qtype_a:
    cmp r14, 10
    je .Lw12_dr_after_qtypes
.Lw12_dr_servers:
    mov qword ptr [rsp + 728], 0
.Lw12_dr_server_loop:
    mov rax, [rsp + 728]
    cmp rax, [rsp + 712]
    jae .Lw12_dr_next_qtype
    lea rdi, [rsp + 128]
    lea r8, [rax * 4]
    shl r8, 3
    lea rsi, [rsp + r8]
    mov rdx, [rsp + 720]
    call yev_w12_dns_query
    test rax, rax
    jnz .Lw12_dr_next_qtype
    cmp qword ptr [rbx + 56], 3
    je .Lw12_dr_nxdomain
    inc qword ptr [rsp + 728]
    jmp .Lw12_dr_server_loop
.Lw12_dr_nxdomain:
    mov qword ptr [rsp + 744], 1
    jmp .Lw12_dr_after_qtypes
.Lw12_dr_next_qtype:
    cmp qword ptr [rsp + 720], 28
    jne .Lw12_dr_after_qtypes
    mov qword ptr [rsp + 720], 1
    jmp .Lw12_dr_qtype
.Lw12_dr_after_qtypes:
    cmp qword ptr [rbx + 16], 0
    jne .Lw12_dr_done
    cmp qword ptr [rsp + 744], 0
    jne .Lw12_dr_fail
    cmp qword ptr [rbx + 48], 0
    je .Lw12_dr_fail
    cmp qword ptr [rsp + 704], 3
    jae .Lw12_dr_fail
    inc qword ptr [rsp + 704]
    lea rdi, [rsp + 192]
    lea rsi, [rsp + 448]
    mov rdx, [rbx + 48]
    mov [rsp + 736], rdx
    call yev_w12_memcpy
    jmp .Lw12_dr_hop
.Lw12_dr_done:
    mov rax, [rbx + 16]
    jmp .Lw12_dr_ret
.Lw12_dr_fail:
    xor eax, eax
.Lw12_dr_ret:
    add rsp, 768
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# resolve: rdi = &String host, rsi = list, rdx = want
# -> rax = count. Literal, localhost, /etc/hosts, then DNS
# with search domains/ndots (wave 13). Non-ASCII names are
# IDNA/punycode-encoded first (wave 13), so every host
# argument in the runtime accepts international names.
yev_w12_resolve:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 592
    mov rbx, [rdi]
    mov r12, [rdi + 8]
    mov r13, rsi
    mov r14, rdx
    test r12, r12
    jz .Lw12_res_fail
    cmp r12, 1024
    ja .Lw12_res_fail
    mov rdi, rbx
    mov rsi, r12
    lea rdx, [rsp + 8]
    call yev_w12_parse_ip
    test rax, rax
    jz .Lw12_res_name
    mov rdi, r13
    xor esi, esi
    lea rdx, [rsp + 8]
    mov rcx, r14
    call yev_w12_add_entry
    jmp .Lw12_res_ret
.Lw12_res_name:
    # A dotted-quad lookalike that failed parse_ip (e.g.
    # 999.1.1.1, 010.0.0.1) is not a hostname: never send
    # it to DNS (wildcard resolvers would invent an answer).
    xor ecx, ecx
    xor r8d, r8d
.Lw12_res_quad_loop:
    cmp rcx, r12
    jae .Lw12_res_quad_done
    movzx eax, byte ptr [rbx + rcx]
    cmp rax, 46
    je .Lw12_res_quad_dot
    cmp rax, 48
    jb .Lw12_res_not_quad
    cmp rax, 57
    ja .Lw12_res_not_quad
    inc rcx
    jmp .Lw12_res_quad_loop
.Lw12_res_quad_dot:
    mov r8, 1
    inc rcx
    jmp .Lw12_res_quad_loop
.Lw12_res_quad_done:
    test r8, r8
    jnz .Lw12_res_fail
.Lw12_res_not_quad:
    xor ecx, ecx
.Lw13_res_idna_scan:
    cmp rcx, r12
    jae .Lw13_res_idna_done
    cmp byte ptr [rbx + rcx], 128
    jae .Lw13_res_idna_encode
    inc rcx
    jmp .Lw13_res_idna_scan
.Lw13_res_idna_encode:
    mov rdi, rbx
    mov rsi, r12
    lea rdx, [rsp + 80]
    mov rcx, 512
    call yev_w13_idna_encode
    cmp rax, -1
    je .Lw12_res_fail
    lea rbx, [rsp + 80]
    mov r12, rax
.Lw13_res_idna_done:
    mov rdi, rbx
    mov rsi, r12
    lea rdx, [rip + .Lw12_str_localhost]
    mov rcx, 9
    call yev_w12_name_eq_ci
    test rax, rax
    jz .Lw12_res_hosts
    xor r15d, r15d
    cmp r14, 2
    je .Lw12_res_local_v4
    lea rdi, [rsp + 8]
    mov rsi, 32
    call yev_w12_memzero
    mov qword ptr [rsp + 8], 10
    mov byte ptr [rsp + 31], 1
    mov rdi, r13
    mov rsi, r15
    lea rdx, [rsp + 8]
    mov rcx, r14
    call yev_w12_add_entry
    mov r15, rax
    cmp r14, 10
    je .Lw12_res_local_done
.Lw12_res_local_v4:
    lea rdi, [rsp + 8]
    mov rsi, 32
    call yev_w12_memzero
    mov qword ptr [rsp + 8], 2
    mov byte ptr [rsp + 16], 127
    mov byte ptr [rsp + 19], 1
    mov rdi, r13
    mov rsi, r15
    lea rdx, [rsp + 8]
    mov rcx, r14
    call yev_w12_add_entry
    mov r15, rax
.Lw12_res_local_done:
    mov rax, r15
    jmp .Lw12_res_ret
.Lw12_res_hosts:
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r13
    mov rcx, r14
    call yev_w27_nss_resolve
    jmp .Lw12_res_ret
.Lw12_res_fail:
    xor eax, eax
.Lw12_res_ret:
    cmp rax, 2
    jb .Lw27_res_sorted
    push rax
    mov rdi, r13
    mov rsi, rax
    call yev_w27_sort_entries
    pop rax
.Lw27_res_sorted:
    add rsp, 592
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# sock_family: rdi = fd -> rax = family or 0
yev_w12_sock_family:
    sub rsp, 48
    mov qword ptr [rsp + 32], 28
    mov rax, 51
    mov rsi, rsp
    lea rdx, [rsp + 32]
    syscall
    test rax, rax
    jnz .Lw12_sf_fail
    movzx eax, byte ptr [rsp]
    add rsp, 48
    ret
.Lw12_sf_fail:
    xor eax, eax
    add rsp, 48
    ret

# set_opt: rdi = fd, rsi = level, rdx = opt, rcx = value
# -> Bool. Records errno on failure.
yev_w12_set_opt:
    cmp rdi, 0
    jl .Lw12_so_badfd
    sub rsp, 24
    mov [rsp], rcx
    mov rax, 54
    mov r10, rsp
    mov r8, 4
    syscall
    test rax, rax
    jnz .Lw12_so_err
    mov rax, 1
    add rsp, 24
    ret
.Lw12_so_err:
    call yev_w12_set_err
.Lw12_so_fail:
    xor eax, eax
    add rsp, 24
    ret
.Lw12_so_badfd:
    xor eax, eax
    ret

# get_opt: rdi = fd, rsi = level, rdx = opt -> Int or -1
yev_w12_get_opt:
    cmp rdi, 0
    jl .Lw12_go_badfd
    sub rsp, 24
    mov qword ptr [rsp], 0
    mov qword ptr [rsp + 8], 4
    mov rax, 55
    mov r10, rsp
    lea r8, [rsp + 8]
    syscall
    test rax, rax
    jnz .Lw12_go_err
    mov eax, [rsp]
    add rsp, 24
    ret
.Lw12_go_err:
    call yev_w12_set_err
.Lw12_go_fail:
    mov rax, -1
    add rsp, 24
    ret
.Lw12_go_badfd:
    mov rax, -1
    ret

# set_timeout_opt: rdi = fd, rsi = opt (20 rcv / 21 snd),
# rdx = timeout_ms (0 clears) -> Bool
yev_w12_set_timeout_opt:
    cmp rdi, 0
    jl .Lw12_sto_fail
    cmp rdx, 0
    jl .Lw12_sto_fail
    push rbx
    push r12
    sub rsp, 24
    mov rbx, rdi
    mov r12, rsi
    mov rax, rdx
    xor edx, edx
    mov rcx, 1000
    div rcx
    mov [rsp], rax
    imul rdx, rcx
    mov [rsp + 8], rdx
    mov rax, 54
    mov rdi, rbx
    mov rsi, 1
    mov rdx, r12
    mov r10, rsp
    mov r8, 16
    syscall
    test rax, rax
    jnz .Lw12_sto_err
    mov rax, 1
    jmp .Lw12_sto_ret
.Lw12_sto_err:
    call yev_w12_set_err
    xor eax, eax
.Lw12_sto_ret:
    add rsp, 24
    pop r12
    pop rbx
    ret
.Lw12_sto_fail:
    xor eax, eax
    ret

# dial_tcp: rdi = &String host, rsi = port,
# rdx = timeout_ms (0 = blocking) -> fd or -1.
# Resolves and tries each address in order (sequential
# fallback; not parallel Happy Eyeballs racing).
# Frame: list rsp+0 (512), sockaddr rsp+512, pollfd
# rsp+544, optval rsp+552, flags rsp+560.
yev_w12_dial_tcp:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 592
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    cmp r12, 0
    jl .Lw12_dt_fail
    cmp r12, 65535
    jg .Lw12_dt_fail
    cmp r13, 0
    jl .Lw12_dt_fail
    call yev_w12_clear_err
    call yev_w27_conn_err_reset
    mov rdi, rbx
    mov rsi, rsp
    xor edx, edx
    call yev_w12_resolve
    test rax, rax
    jz .Lw12_dt_noaddr
    mov r14, rax
    xor r15d, r15d
.Lw12_dt_try:
    cmp r15, r14
    jae .Lw12_dt_fail
    lea r8, [r15 * 4]
    shl r8, 3
    lea rbx, [rsp + r8]
    mov rax, 41
    mov rdi, [rbx]
    mov rsi, 1
    xor edx, edx
    syscall
    test rax, rax
    js .Lw12_dt_try_err
    mov [rsp + 568], rax
    test r13, r13
    jz .Lw12_dt_connect
    mov rax, 72
    mov rdi, [rsp + 568]
    mov rsi, 3
    xor edx, edx
    syscall
    test rax, rax
    js .Lw12_dt_try_close_err
    mov [rsp + 560], rax
    mov rax, 72
    mov rdi, [rsp + 568]
    mov rsi, 4
    mov rdx, [rsp + 560]
    or rdx, 2048
    syscall
    test rax, rax
    js .Lw12_dt_try_close_err
.Lw12_dt_connect:
    mov rdi, rbx
    mov rsi, r12
    lea rdx, [rsp + 512]
    call yev_w12_sockaddr
    mov rdx, rax
    mov rax, 42
    mov rdi, [rsp + 568]
    lea rsi, [rsp + 512]
    syscall
    test rax, rax
    jz .Lw12_dt_connected
    cmp rax, -115
    jne .Lw12_dt_try_close_err
    test r13, r13
    jz .Lw12_dt_try_close_err
    mov rax, [rsp + 568]
    mov [rsp + 544], rax
    mov byte ptr [rsp + 548], 4
    mov byte ptr [rsp + 549], 0
    mov byte ptr [rsp + 550], 0
    mov byte ptr [rsp + 551], 0
.Lw12_dt_poll:
    mov rax, 7
    lea rdi, [rsp + 544]
    mov rsi, 1
    mov rdx, r13
    syscall
    cmp rax, -4
    je .Lw12_dt_poll
    test rax, rax
    jz .Lw12_dt_timeout
    js .Lw12_dt_try_close_err
    mov qword ptr [rsp + 552], 0
    mov qword ptr [rsp + 576], 4
    mov rax, 55
    mov rdi, [rsp + 568]
    mov rsi, 1
    mov rdx, 4
    lea r10, [rsp + 552]
    lea r8, [rsp + 576]
    syscall
    test rax, rax
    jnz .Lw12_dt_try_close_err
    cmp qword ptr [rsp + 552], 0
    jne .Lw12_dt_so_error
.Lw12_dt_connected:
    test r13, r13
    jz .Lw12_dt_done
    mov rax, 72
    mov rdi, [rsp + 568]
    mov rsi, 4
    mov rdx, [rsp + 560]
    syscall
.Lw12_dt_done:
    mov rax, [rsp + 568]
    jmp .Lw12_dt_ret
.Lw12_dt_timeout:
    mov qword ptr [rip + yev_w12_last_error], 110
    jmp .Lw12_dt_try_close
.Lw12_dt_so_error:
    mov eax, [rsp + 552]
    mov [rip + yev_w12_last_error], rax
    jmp .Lw12_dt_try_close
.Lw12_dt_try_err:
    call yev_w12_set_err
    mov rdi, rbx
    mov rsi, r12
    mov rdx, [rip + yev_w12_last_error]
    call yev_w27_conn_err_record
    inc r15
    jmp .Lw12_dt_try
.Lw12_dt_try_close_err:
    call yev_w12_set_err
.Lw12_dt_try_close:
    mov rdi, rbx
    mov rsi, r12
    mov rdx, [rip + yev_w12_last_error]
    call yev_w27_conn_err_record
    mov rax, 3
    mov rdi, [rsp + 568]
    syscall
    inc r15
    jmp .Lw12_dt_try
.Lw12_dt_noaddr:
    mov qword ptr [rip + yev_w12_last_error], 2
.Lw12_dt_fail:
    mov rax, -1
.Lw12_dt_ret:
    add rsp, 592
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# bind_entry: rdi = entry, rsi = port, rdx = type (1/2),
# rcx = reuse (0/1), r8 = listen (0/1), r9 = v6only
# (-1 = leave default, else 0/1) -> fd or -1.
yev_w12_bind_entry:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 64
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov [rsp + 40], r8
    mov [rsp + 48], r9
    cmp r12, 0
    jl .Lw12_be_fail
    cmp r12, 65535
    jg .Lw12_be_fail
    mov rax, 41
    mov rdi, [rbx]
    mov rsi, r13
    xor edx, edx
    syscall
    test rax, rax
    js .Lw12_be_err
    mov r15, rax
    cmp qword ptr [rbx], 10
    jne .Lw12_be_reuse
    cmp qword ptr [rsp + 48], -1
    je .Lw12_be_reuse
    mov rdi, r15
    mov rsi, 41
    mov rdx, 26
    mov rcx, [rsp + 48]
    call yev_w12_set_opt
    test rax, rax
    jz .Lw12_be_close_fail
.Lw12_be_reuse:
    test r14, r14
    jz .Lw12_be_bind
    mov rdi, r15
    mov rsi, 1
    mov rdx, 2
    mov rcx, 1
    call yev_w12_set_opt
    cmp r13, 2
    jne .Lw12_be_bind
    mov rdi, r15
    mov rsi, 1
    mov rdx, 15
    mov rcx, 1
    call yev_w12_set_opt
.Lw12_be_bind:
    mov rdi, rbx
    mov rsi, r12
    mov rdx, rsp
    call yev_w12_sockaddr
    mov rdx, rax
    mov rax, 49
    mov rdi, r15
    mov rsi, rsp
    syscall
    test rax, rax
    jnz .Lw12_be_close_err
    cmp qword ptr [rsp + 40], 0
    je .Lw12_be_done
    mov rax, 50
    mov rdi, r15
    mov rsi, 128
    syscall
    test rax, rax
    jnz .Lw12_be_close_err
.Lw12_be_done:
    mov rax, r15
    jmp .Lw12_be_ret
.Lw12_be_close_err:
    call yev_w12_set_err
.Lw12_be_close_fail:
    mov rax, 3
    mov rdi, r15
    syscall
    jmp .Lw12_be_fail
.Lw12_be_err:
    call yev_w12_set_err
.Lw12_be_fail:
    mov rax, -1
.Lw12_be_ret:
    add rsp, 64
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# bind_any: rdi = port, rsi = type, rdx = reuse,
# rcx = listen, r8 = mode (0 dual-stack, 1 IPv6-only,
# 2 IPv4-only) -> fd or -1. Dual falls back to IPv4 when
# IPv6 is unavailable.
yev_w12_bind_any:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 48
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov r15, r8
    cmp r15, 2
    je .Lw12_ba_v4
    lea rdi, [rsp + 8]
    mov rsi, 32
    call yev_w12_memzero
    mov qword ptr [rsp + 8], 10
    lea rdi, [rsp + 8]
    mov rsi, rbx
    mov rdx, r12
    mov rcx, r13
    mov r8, r14
    xor r9d, r9d
    cmp r15, 1
    jne .Lw12_ba_call
    mov r9, 1
.Lw12_ba_call:
    call yev_w12_bind_entry
    cmp rax, -1
    jne .Lw12_ba_ret
    cmp r15, 1
    je .Lw12_ba_ret
.Lw12_ba_v4:
    lea rdi, [rsp + 8]
    mov rsi, 32
    call yev_w12_memzero
    mov qword ptr [rsp + 8], 2
    lea rdi, [rsp + 8]
    mov rsi, rbx
    mov rdx, r12
    mov rcx, r13
    mov r8, r14
    mov r9, -1
    call yev_w12_bind_entry
.Lw12_ba_ret:
    add rsp, 48
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# bind_host: rdi = &String host, rsi = port, rdx = type,
# rcx = reuse, r8 = listen -> fd or -1. Empty host is
# dual-stack any; otherwise the first resolved address.
yev_w12_bind_host:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 544
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov r15, r8
    cmp qword ptr [rbx + 8], 0
    jne .Lw12_bh_resolve
    mov rdi, r12
    mov rsi, r13
    mov rdx, r14
    mov rcx, r15
    xor r8d, r8d
    call yev_w12_bind_any
    jmp .Lw12_bh_ret
.Lw12_bh_resolve:
    mov rdi, rbx
    lea rsi, [rsp + 8]
    xor edx, edx
    call yev_w12_resolve
    test rax, rax
    jz .Lw12_bh_noaddr
    lea rdi, [rsp + 8]
    mov rsi, r12
    mov rdx, r13
    mov rcx, r14
    mov r8, r15
    mov r9, -1
    cmp qword ptr [rsp + 8], 10
    jne .Lw12_bh_call
    mov r9, 1
.Lw12_bh_call:
    call yev_w12_bind_entry
    jmp .Lw12_bh_ret
.Lw12_bh_noaddr:
    mov qword ptr [rip + yev_w12_last_error], 2
    mov rax, -1
.Lw12_bh_ret:
    add rsp, 544
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# peer_local_entry: rdi = fd, rsi = syscall (51 local /
# 52 peer), rdx = out entry -> rax = family or 0,
# rdx = port or -1.
yev_w12_peer_local:
    push rbx
    push r12
    sub rsp, 56
    mov rbx, rdx
    mov qword ptr [rsp + 32], 28
    cmp rsi, 51
    je .Lw12_pl_local
    mov rax, 52
    mov rsi, rsp
    lea rdx, [rsp + 32]
    syscall
    jmp .Lw12_pl_done
.Lw12_pl_local:
    mov rax, 51
    mov rsi, rsp
    lea rdx, [rsp + 32]
    syscall
.Lw12_pl_done:
    test rax, rax
    jnz .Lw12_pl_err
    mov rdi, rsp
    mov rsi, rbx
    call yev_w12_entry_from_sa
    jmp .Lw12_pl_ret
.Lw12_pl_err:
    call yev_w12_set_err
    xor eax, eax
    mov rdx, -1
.Lw12_pl_ret:
    add rsp, 56
    pop r12
    pop rbx
    ret

# ---- UDP peer table v2: 4096 slots of 48 bytes:
# +0 fd+1, +8 family, +16 port, +24 address (16).
yev_w12_peer_record:
    # rdi = fd, rsi = sockaddr
    push rbx
    push r12
    sub rsp, 56
    mov rbx, rdi
    lea rdx, [rsp + 8]
    mov rdi, rsi
    mov rsi, rdx
    call yev_w12_entry_from_sa
    test rax, rax
    jz .Lw12_pr2_done
    mov [rsp + 40], rdx
    mov rax, rbx
    and rax, 4095
    lea rcx, [rax * 2]
    lea rcx, [rcx + rax]
    shl rcx, 4
    lea r12, [rip + yev_w12_udp_peers]
    add r12, rcx
    lea rax, [rbx + 1]
    mov [r12], rax
    mov rax, [rsp + 8]
    mov [r12 + 8], rax
    mov rax, [rsp + 40]
    mov [r12 + 16], rax
    lea rdi, [r12 + 24]
    lea rsi, [rsp + 16]
    mov rdx, 16
    call yev_w12_memcpy
    mov rax, [rsp + 32]
    mov [r12 + 40], rax
.Lw12_pr2_done:
    add rsp, 56
    pop r12
    pop rbx
    ret

# udp_peer_entry: rdi = fd, rsi = out entry
# -> rax = family or 0, rdx = port or -1. Connected peer
# (getpeername) wins over the recorded last sender.
yev_w12_udp_peer_entry:
    push rbx
    push r12
    sub rsp, 8
    mov rbx, rdi
    mov r12, rsi
    mov rsi, 52
    mov rdx, r12
    call yev_w12_peer_local
    test rax, rax
    jnz .Lw12_upe_ret
    mov rax, rbx
    and rax, 4095
    lea rcx, [rax * 2]
    lea rcx, [rcx + rax]
    shl rcx, 4
    lea r8, [rip + yev_w12_udp_peers]
    add r8, rcx
    lea rax, [rbx + 1]
    cmp [r8], rax
    jne .Lw12_upe_none
    mov rax, [r8 + 8]
    mov [r12], rax
    mov rdx, [r8 + 16]
    push rdx
    lea rdi, [r12 + 8]
    lea rsi, [r8 + 24]
    push r8
    mov rdx, 16
    call yev_w12_memcpy
    pop r8
    pop rdx
    mov rax, [r8 + 40]
    mov [r12 + 24], rax
    mov rax, [r12]
    jmp .Lw12_upe_ret
.Lw12_upe_none:
    xor eax, eax
    mov rdx, -1
.Lw12_upe_ret:
    add rsp, 8
    pop r12
    pop rbx
    ret

# udp_recv_common: rdi = fd, rsi = flags (0 or MSG_PEEK=2)
# -> String, one whole datagram, binary-safe, records the
# sender. "" on error/timeout (net_last_error has errno).
yev_w12_udp_recv_common:
    cmp rdi, 0
    jl yev_w11_empty_string
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 64
    mov rbx, rdi
    mov r15, rsi
    mov edi, 65536
    call yev_rt_alloc_zero
    mov r12, rax
.Lw12_ur2_again:
    mov qword ptr [rsp + 32], 28
    mov rax, 45
    mov rdi, rbx
    mov rsi, r12
    mov rdx, 65536
    mov r10, r15
    mov r8, rsp
    lea r9, [rsp + 32]
    syscall
    cmp rax, -4
    je .Lw12_ur2_again
    test rax, rax
    js .Lw12_ur2_err
    mov r13, rax
    mov rdi, rbx
    mov rsi, rsp
    call yev_w12_peer_record
    mov rdi, r12
    mov rsi, r13
    call yev_rt_string_from
    mov r14, rax
    mov rdi, r12
    call yev_rt_free
    mov rax, r14
    jmp .Lw12_ur2_ret
.Lw12_ur2_err:
    call yev_w12_set_err
    mov rdi, r12
    call yev_rt_free
    call yev_w11_empty_string
.Lw12_ur2_ret:
    add rsp, 64
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# udp_resolve_for_fd: rdi = fd, rsi = &String host,
# rdx = port, rcx = out sockaddr (32) -> rax = length or 0.
# Resolves in the socket's own family (mapping/unwrapping
# IPv4-mapped as needed).
yev_w12_udp_resolve_for_fd:
    push rbx
    push r12
    push r13
    push r14
    sub rsp, 552
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    cmp r13, 0
    jl .Lw12_urf_fail
    cmp r13, 65535
    jg .Lw12_urf_fail
    mov rdi, rbx
    call yev_w12_sock_family
    test rax, rax
    jz .Lw12_urf_fail
    mov rdi, r12
    lea rsi, [rsp + 8]
    mov rdx, rax
    call yev_w12_resolve
    test rax, rax
    jz .Lw12_urf_noaddr
    lea rdi, [rsp + 8]
    mov rsi, r13
    mov rdx, r14
    call yev_w12_sockaddr
    jmp .Lw12_urf_ret
.Lw12_urf_noaddr:
    mov qword ptr [rip + yev_w12_last_error], 2
.Lw12_urf_fail:
    xor eax, eax
.Lw12_urf_ret:
    add rsp, 552
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# ---- public wave-12 builtins + wave-11 entry points
# ---- reimplemented over the helpers above ----

    .globl yev_rt_tcp_connect_timeout
yev_rt_tcp_connect_timeout:
    jmp yev_w12_dial_tcp

    .globl yev_rt_tcp_listen_addr
yev_rt_tcp_listen_addr:
    # rdi = host, rsi = port
    mov rdx, 1
    mov rcx, 1
    mov r8, 1
    jmp yev_w12_bind_host

    .globl yev_rt_tcp_listen6
yev_rt_tcp_listen6:
    mov rsi, 1
    mov rdx, 1
    mov rcx, 1
    mov r8, 1
    jmp yev_w12_bind_any

    .globl yev_rt_udp_bind_addr
yev_rt_udp_bind_addr:
    mov rdx, 2
    xor ecx, ecx
    xor r8d, r8d
    jmp yev_w12_bind_host

    .globl yev_rt_udp_bind_reuse_addr
yev_rt_udp_bind_reuse_addr:
    mov rdx, 2
    mov rcx, 1
    xor r8d, r8d
    jmp yev_w12_bind_host

    .globl yev_rt_udp_bind6
yev_rt_udp_bind6:
    mov rsi, 2
    xor edx, edx
    xor ecx, ecx
    mov r8, 1
    jmp yev_w12_bind_any

# tcp_accept_timeout: rdi = fd, rsi = timeout_ms -> fd/-1.
# 0 polls once (non-blocking accept attempt).
    .globl yev_rt_tcp_accept_timeout
yev_rt_tcp_accept_timeout:
    cmp rdi, 0
    jl .Lw12_at_fail
    cmp rsi, 0
    jl .Lw12_at_fail
    push rbx
    push r12
    sub rsp, 40
    mov rbx, rdi
    mov r12, rsi
    mov [rsp], rbx
    mov byte ptr [rsp + 4], 1
    mov byte ptr [rsp + 5], 0
    mov byte ptr [rsp + 6], 0
    mov byte ptr [rsp + 7], 0
.Lw12_at_poll:
    mov rax, 7
    mov rdi, rsp
    mov rsi, 1
    mov rdx, r12
    syscall
    cmp rax, -4
    je .Lw12_at_poll
    test rax, rax
    jz .Lw12_at_timeout
    js .Lw12_at_err
    mov rax, 43
    mov rdi, rbx
    xor esi, esi
    xor edx, edx
    syscall
    test rax, rax
    js .Lw12_at_err
    jmp .Lw12_at_ret
.Lw12_at_timeout:
    mov qword ptr [rip + yev_w12_last_error], 110
    mov rax, -1
    jmp .Lw12_at_ret
.Lw12_at_err:
    call yev_w12_set_err
    mov rax, -1
.Lw12_at_ret:
    add rsp, 40
    pop r12
    pop rbx
    ret
.Lw12_at_fail:
    mov rax, -1
    ret

# peer/local host+port (TCP and UDP share the shape)
yev_w12_host_of:
    # rdi = fd, rsi = syscall -> String ("" on error)
    push rbx
    sub rsp, 48
    mov rdx, rsp
    call yev_w12_peer_local
    test rax, rax
    jz .Lw12_ho_empty
    mov rdi, rsp
    mov rsi, 1
    call yev_w12_format_entry_string
    jmp .Lw12_ho_ret
.Lw12_ho_empty:
    call yev_w11_empty_string
.Lw12_ho_ret:
    add rsp, 48
    pop rbx
    ret

yev_w12_port_of:
    # rdi = fd, rsi = syscall -> Int (-1 on error)
    sub rsp, 56
    mov rdx, rsp
    call yev_w12_peer_local
    test rax, rax
    jz .Lw12_po_fail
    mov rax, rdx
    add rsp, 56
    ret
.Lw12_po_fail:
    mov rax, -1
    add rsp, 56
    ret

    .globl yev_rt_tcp_peer_host
yev_rt_tcp_peer_host:
    mov rsi, 52
    jmp yev_w12_host_of
    .globl yev_rt_tcp_local_host
yev_rt_tcp_local_host:
    mov rsi, 51
    jmp yev_w12_host_of
    .globl yev_rt_udp_local_host
yev_rt_udp_local_host:
    mov rsi, 51
    jmp yev_w12_host_of
    .globl yev_rt_tcp_peer_port
yev_rt_tcp_peer_port:
    mov rsi, 52
    jmp yev_w12_port_of
    .globl yev_rt_tcp_local_port
yev_rt_tcp_local_port:
    mov rsi, 51
    jmp yev_w12_port_of

# tcp_recv_n: rdi = fd, rsi = max_bytes (1..16777216)
# -> String, one read of up to max_bytes.
    .globl yev_rt_tcp_recv_n
yev_rt_tcp_recv_n:
    cmp rdi, 0
    jl yev_w11_empty_string
    cmp rsi, 1
    jl yev_w11_empty_string
    cmp rsi, 16777216
    jg yev_w11_empty_string
    push rbx
    push r12
    push r13
    push r14
    sub rsp, 8
    mov rbx, rdi
    mov r12, rsi
    mov rdi, rsi
    call yev_rt_alloc_zero
    mov r13, rax
.Lw12_rn_again:
    mov rax, 0
    mov rdi, rbx
    mov rsi, r13
    mov rdx, r12
    syscall
    cmp rax, -4
    je .Lw12_rn_again
    test rax, rax
    js .Lw12_rn_err
    mov rdi, r13
    mov rsi, rax
    call yev_rt_string_from
    mov r14, rax
    mov rdi, r13
    call yev_rt_free
    mov rax, r14
    jmp .Lw12_rn_ret
.Lw12_rn_err:
    call yev_w12_set_err
    mov rdi, r13
    call yev_rt_free
    call yev_w11_empty_string
.Lw12_rn_ret:
    add rsp, 8
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# tcp_shutdown: rdi = fd, rsi = how (0 read, 1 write, 2 both)
    .globl yev_rt_tcp_shutdown
yev_rt_tcp_shutdown:
    cmp rdi, 0
    jl .Lw12_sh_fail
    cmp rsi, 0
    jl .Lw12_sh_fail
    cmp rsi, 2
    jg .Lw12_sh_fail
    mov rax, 48
    syscall
    test rax, rax
    jnz .Lw12_sh_err
    mov rax, 1
    ret
.Lw12_sh_err:
    call yev_w12_set_err
.Lw12_sh_fail:
    xor eax, eax
    ret

    .globl yev_rt_tcp_set_read_timeout
yev_rt_tcp_set_read_timeout:
    mov rdx, rsi
    mov rsi, 20
    jmp yev_w12_set_timeout_opt
    .globl yev_rt_udp_set_read_timeout
yev_rt_udp_set_read_timeout:
    mov rdx, rsi
    mov rsi, 20
    jmp yev_w12_set_timeout_opt
    .globl yev_rt_tcp_set_write_timeout
yev_rt_tcp_set_write_timeout:
    mov rdx, rsi
    mov rsi, 21
    jmp yev_w12_set_timeout_opt
    .globl yev_rt_udp_set_write_timeout
yev_rt_udp_set_write_timeout:
    mov rdx, rsi
    mov rsi, 21
    jmp yev_w12_set_timeout_opt

# bool/int socket options. Bool arguments are 0/1.
yev_w12_bool_opt:
    # rdi = fd, rsi = level, rdx = opt, rcx = Bool -> Bool
    cmp rcx, 0
    jl .Lw12_bo_fail
    cmp rcx, 1
    jg .Lw12_bo_fail
    jmp yev_w12_set_opt
.Lw12_bo_fail:
    xor eax, eax
    ret

    .globl yev_rt_tcp_set_nodelay
yev_rt_tcp_set_nodelay:
    mov rcx, rsi
    mov rsi, 6
    mov rdx, 1
    jmp yev_w12_bool_opt
    .globl yev_rt_tcp_get_nodelay
yev_rt_tcp_get_nodelay:
    mov rsi, 6
    mov rdx, 1
    jmp yev_w12_get_opt
    .globl yev_rt_tcp_set_keepalive
yev_rt_tcp_set_keepalive:
    mov rcx, rsi
    mov rsi, 1
    mov rdx, 9
    jmp yev_w12_bool_opt
    .globl yev_rt_tcp_get_keepalive
yev_rt_tcp_get_keepalive:
    mov rsi, 1
    mov rdx, 9
    jmp yev_w12_get_opt
    .globl yev_rt_udp_set_broadcast
yev_rt_udp_set_broadcast:
    mov rcx, rsi
    mov rsi, 1
    mov rdx, 6
    jmp yev_w12_bool_opt
    .globl yev_rt_udp_get_broadcast
yev_rt_udp_get_broadcast:
    mov rsi, 1
    mov rdx, 6
    jmp yev_w12_get_opt
    .globl yev_rt_sock_set_reuseaddr
yev_rt_sock_set_reuseaddr:
    mov rcx, rsi
    mov rsi, 1
    mov rdx, 2
    jmp yev_w12_bool_opt
    .globl yev_rt_sock_get_reuseaddr
yev_rt_sock_get_reuseaddr:
    mov rsi, 1
    mov rdx, 2
    jmp yev_w12_get_opt

# tcp_set_keepalive_params: fd, idle_s, interval_s, count
    .globl yev_rt_tcp_set_keepalive_params
yev_rt_tcp_set_keepalive_params:
    cmp rsi, 0
    jl .Lw12_kp_fail
    cmp rdx, 0
    jl .Lw12_kp_fail
    cmp rcx, 1
    jl .Lw12_kp_fail
    push rbx
    push r12
    push r13
    push r14
    sub rsp, 8
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov rdi, rbx
    mov rsi, 6
    mov rdx, 4
    mov rcx, r12
    call yev_w12_set_opt
    test rax, rax
    jz .Lw12_kp_done
    mov rdi, rbx
    mov rsi, 6
    mov rdx, 5
    mov rcx, r13
    call yev_w12_set_opt
    test rax, rax
    jz .Lw12_kp_done
    mov rdi, rbx
    mov rsi, 6
    mov rdx, 6
    mov rcx, r14
    call yev_w12_set_opt
.Lw12_kp_done:
    add rsp, 8
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
.Lw12_kp_fail:
    xor eax, eax
    ret

    .globl yev_rt_sock_set_recv_buffer
yev_rt_sock_set_recv_buffer:
    cmp rsi, 1
    jl .Lw12_buf_fail
    mov rcx, rsi
    mov rsi, 1
    mov rdx, 8
    jmp yev_w12_set_opt
    .globl yev_rt_sock_set_send_buffer
yev_rt_sock_set_send_buffer:
    cmp rsi, 1
    jl .Lw12_buf_fail
    mov rcx, rsi
    mov rsi, 1
    mov rdx, 7
    jmp yev_w12_set_opt
.Lw12_buf_fail:
    xor eax, eax
    ret
    .globl yev_rt_sock_get_recv_buffer
yev_rt_sock_get_recv_buffer:
    mov rsi, 1
    mov rdx, 8
    jmp yev_w12_get_opt
    .globl yev_rt_sock_get_send_buffer
yev_rt_sock_get_send_buffer:
    mov rsi, 1
    mov rdx, 7
    jmp yev_w12_get_opt

# TTL / multicast TTL / loop: level+opt depend on family.
# rdi = fd, rsi = value, rdx = kind (0 ttl, 1 mcast ttl,
# 2 mcast loop) -> Bool
yev_w12_ttl_opt:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    cmp r13, 2
    je .Lw12_to_range_bool
    cmp r12, 0
    jl .Lw12_to_fail
    cmp r12, 255
    jg .Lw12_to_fail
    cmp r13, 0
    jne .Lw12_to_family
    cmp r12, 1
    jl .Lw12_to_fail
    jmp .Lw12_to_family
.Lw12_to_range_bool:
    cmp r12, 0
    jl .Lw12_to_fail
    cmp r12, 1
    jg .Lw12_to_fail
.Lw12_to_family:
    mov rdi, rbx
    call yev_w12_sock_family
    cmp rax, 2
    je .Lw12_to_v4
    cmp rax, 10
    je .Lw12_to_v6
    jmp .Lw12_to_fail
.Lw12_to_v4:
    mov rsi, 0
    mov rdx, 2
    cmp r13, 1
    jne .Lw12_to_v4_loop
    mov rdx, 33
    jmp .Lw12_to_set
.Lw12_to_v4_loop:
    cmp r13, 2
    jne .Lw12_to_set
    mov rdx, 34
    jmp .Lw12_to_set
.Lw12_to_v6:
    mov rsi, 41
    mov rdx, 16
    cmp r13, 1
    jne .Lw12_to_v6_loop
    mov rdx, 18
    jmp .Lw12_to_set
.Lw12_to_v6_loop:
    cmp r13, 2
    jne .Lw12_to_set
    mov rdx, 19
.Lw12_to_set:
    mov rdi, rbx
    mov rcx, r12
    call yev_w12_set_opt
    jmp .Lw12_to_ret
.Lw12_to_fail:
    xor eax, eax
.Lw12_to_ret:
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_udp_set_ttl
yev_rt_udp_set_ttl:
    xor edx, edx
    jmp yev_w12_ttl_opt
    .globl yev_rt_udp_set_multicast_ttl
yev_rt_udp_set_multicast_ttl:
    mov rdx, 1
    jmp yev_w12_ttl_opt
    .globl yev_rt_udp_set_multicast_loop
yev_rt_udp_set_multicast_loop:
    mov rdx, 2
    jmp yev_w12_ttl_opt

    .globl yev_rt_udp_get_ttl
yev_rt_udp_get_ttl:
    push rbx
    mov rbx, rdi
    call yev_w12_sock_family
    cmp rax, 2
    je .Lw12_gt_v4
    cmp rax, 10
    je .Lw12_gt_v6
    mov rax, -1
    pop rbx
    ret
.Lw12_gt_v4:
    mov rdi, rbx
    xor esi, esi
    mov rdx, 2
    call yev_w12_get_opt
    pop rbx
    ret
.Lw12_gt_v6:
    mov rdi, rbx
    mov rsi, 41
    mov rdx, 16
    call yev_w12_get_opt
    pop rbx
    ret

# multicast join/leave: rdi = fd, rsi = &String group,
# rdx = join (1) / leave (0) -> Bool. Interface is the
# kernel default (INADDR_ANY / ifindex 0); group must be a
# multicast literal in the socket's family (a dual-stack
# IPv6 socket may join an IPv4 group via IP level).
yev_w12_multicast:
    push rbx
    push r12
    push r13
    sub rsp, 80
    mov rbx, rdi
    mov r13, rdx
    mov rdi, [rsi]
    mov rsi, [rsi + 8]
    lea rdx, [rsp + 8]
    call yev_w12_parse_ip
    test rax, rax
    jz .Lw12_mc_fail
    cmp rax, 2
    je .Lw12_mc_v4
    cmp byte ptr [rsp + 16], 255
    jne .Lw12_mc_fail
    lea rdi, [rsp + 40]
    lea rsi, [rsp + 16]
    mov rdx, 16
    call yev_w12_memcpy
    mov qword ptr [rsp + 56], 0
    mov rdi, rbx
    mov rsi, 41
    mov rdx, 20
    test r13, r13
    jnz .Lw12_mc_v6_call
    mov rdx, 21
.Lw12_mc_v6_call:
    mov rax, 54
    lea r10, [rsp + 40]
    mov r8, 20
    syscall
    jmp .Lw12_mc_result
.Lw12_mc_v4:
    movzx eax, byte ptr [rsp + 16]
    cmp rax, 224
    jb .Lw12_mc_fail
    cmp rax, 239
    ja .Lw12_mc_fail
    lea rdi, [rsp + 40]
    lea rsi, [rsp + 16]
    mov rdx, 4
    call yev_w12_memcpy
    mov qword ptr [rsp + 44], 0
    mov rdi, rbx
    xor esi, esi
    mov rdx, 35
    test r13, r13
    jnz .Lw12_mc_v4_call
    mov rdx, 36
.Lw12_mc_v4_call:
    mov rax, 54
    lea r10, [rsp + 40]
    mov r8, 8
    syscall
.Lw12_mc_result:
    test rax, rax
    jnz .Lw12_mc_err
    mov rax, 1
    jmp .Lw12_mc_ret
.Lw12_mc_err:
    call yev_w12_set_err
.Lw12_mc_fail:
    xor eax, eax
.Lw12_mc_ret:
    add rsp, 80
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_udp_join_multicast
yev_rt_udp_join_multicast:
    mov rdx, 1
    jmp yev_w12_multicast
    .globl yev_rt_udp_leave_multicast
yev_rt_udp_leave_multicast:
    xor edx, edx
    jmp yev_w12_multicast

    .globl yev_rt_udp_disconnect
yev_rt_udp_disconnect:
    cmp rdi, 0
    jl .Lw12_dc_fail
    sub rsp, 32
    mov qword ptr [rsp], 0
    mov qword ptr [rsp + 8], 0
    mov rax, 42
    mov rsi, rsp
    mov rdx, 16
    syscall
    add rsp, 32
    test rax, rax
    jnz .Lw12_dc_err
    mov rax, 1
    ret
.Lw12_dc_err:
    call yev_w12_set_err
.Lw12_dc_fail:
    xor eax, eax
    ret

    .globl yev_rt_udp_peek
yev_rt_udp_peek:
    mov rsi, 2
    jmp yev_w12_udp_recv_common

# net_resolve: host -> space-separated canonical addresses
    .globl yev_rt_net_resolve
yev_rt_net_resolve:
    push rbx
    push r12
    push r13
    sub rsp, 1280
    mov rsi, rsp
    xor edx, edx
    call yev_w12_resolve
    mov rbx, rax
    lea r12, [rsp + 512]
    mov r13, r12
    xor ecx, ecx
.Lw12_nr_loop:
    cmp rcx, rbx
    jae .Lw12_nr_done
    test rcx, rcx
    jz .Lw12_nr_fmt
    mov byte ptr [r13], 32
    inc r13
.Lw12_nr_fmt:
    lea r8, [rcx * 4]
    shl r8, 3
    lea rdi, [rsp + r8]
    mov rsi, r13
    xor edx, edx
    push rcx
    call yev_w12_format_entry
    pop rcx
    add r13, rax
    inc rcx
    jmp .Lw12_nr_loop
.Lw12_nr_done:
    mov rdi, r12
    mov rsi, r13
    sub rsi, r12
    call yev_rt_string_from
    add rsp, 1280
    pop r13
    pop r12
    pop rbx
    ret

# net_parse_ip: literal -> canonical form or ""
    .globl yev_rt_net_parse_ip
yev_rt_net_parse_ip:
    sub rsp, 56
    mov rsi, [rdi + 8]
    mov rdi, [rdi]
    lea rdx, [rsp + 8]
    call yev_w12_parse_ip
    test rax, rax
    jz .Lw12_np_empty
    lea rdi, [rsp + 8]
    xor esi, esi
    call yev_w12_format_entry_string
    add rsp, 56
    ret
.Lw12_np_empty:
    call yev_w11_empty_string
    add rsp, 56
    ret

    .globl yev_rt_net_last_error
yev_rt_net_last_error:
    mov rax, [rip + yev_w12_last_error]
    ret

    .globl yev_rt_net_hostname
yev_rt_net_hostname:
    push rbx
    sub rsp, 416
    mov rax, 63
    mov rdi, rsp
    syscall
    test rax, rax
    jnz .Lw12_hn_empty
    lea rbx, [rsp + 65]
    xor ecx, ecx
.Lw12_hn_len:
    cmp byte ptr [rbx + rcx], 0
    je .Lw12_hn_make
    inc rcx
    cmp rcx, 64
    jb .Lw12_hn_len
.Lw12_hn_make:
    mov rdi, rbx
    mov rsi, rcx
    call yev_rt_string_from
    add rsp, 416
    pop rbx
    ret
.Lw12_hn_empty:
    call yev_w11_empty_string
    add rsp, 416
    pop rbx
    ret

# net_error_string: errno -> "NAME (n): description"
    .globl yev_rt_net_error_string
yev_rt_net_error_string:
    cmp rdi, 1
    je .Lw12_es_1
    cmp rdi, 2
    je .Lw12_es_2
    cmp rdi, 4
    je .Lw12_es_4
    cmp rdi, 5
    je .Lw12_es_5
    cmp rdi, 9
    je .Lw12_es_9
    cmp rdi, 11
    je .Lw12_es_11
    cmp rdi, 12
    je .Lw12_es_12
    cmp rdi, 13
    je .Lw12_es_13
    cmp rdi, 14
    je .Lw12_es_14
    cmp rdi, 17
    je .Lw12_es_17
    cmp rdi, 20
    je .Lw12_es_20
    cmp rdi, 21
    je .Lw12_es_21
    cmp rdi, 22
    je .Lw12_es_22
    cmp rdi, 23
    je .Lw12_es_23
    cmp rdi, 24
    je .Lw12_es_24
    cmp rdi, 28
    je .Lw12_es_28
    cmp rdi, 30
    je .Lw12_es_30
    cmp rdi, 32
    je .Lw12_es_32
    cmp rdi, 36
    je .Lw12_es_36
    cmp rdi, 38
    je .Lw12_es_38
    cmp rdi, 40
    je .Lw12_es_40
    cmp rdi, 71
    je .Lw12_es_71
    cmp rdi, 88
    je .Lw12_es_88
    cmp rdi, 89
    je .Lw12_es_89
    cmp rdi, 90
    je .Lw12_es_90
    cmp rdi, 91
    je .Lw12_es_91
    cmp rdi, 92
    je .Lw12_es_92
    cmp rdi, 93
    je .Lw12_es_93
    cmp rdi, 95
    je .Lw12_es_95
    cmp rdi, 97
    je .Lw12_es_97
    cmp rdi, 98
    je .Lw12_es_98
    cmp rdi, 99
    je .Lw12_es_99
    cmp rdi, 100
    je .Lw12_es_100
    cmp rdi, 101
    je .Lw12_es_101
    cmp rdi, 103
    je .Lw12_es_103
    cmp rdi, 104
    je .Lw12_es_104
    cmp rdi, 105
    je .Lw12_es_105
    cmp rdi, 106
    je .Lw12_es_106
    cmp rdi, 107
    je .Lw12_es_107
    cmp rdi, 108
    je .Lw12_es_108
    cmp rdi, 110
    je .Lw12_es_110
    cmp rdi, 111
    je .Lw12_es_111
    cmp rdi, 113
    je .Lw12_es_113
    cmp rdi, 114
    je .Lw12_es_114
    cmp rdi, 115
    je .Lw12_es_115
    # unknown: "errno N"
    push rbx
    sub rsp, 32
    mov rbx, rsp
    lea rsi, [rip + .Lw12_es_errno]
    xor ecx, ecx
.Lw12_es_copy:
    cmp rcx, 6
    jae .Lw12_es_num
    movzx eax, byte ptr [rsi + rcx]
    mov [rbx + rcx], al
    inc rcx
    jmp .Lw12_es_copy
.Lw12_es_num:
    lea rax, [rbx + 6]
    mov rsi, rdi
    mov rdi, rax
    call yev_w12_append_dec
    mov rsi, rax
    sub rsi, rbx
    mov rdi, rbx
    call yev_rt_string_from
    add rsp, 32
    pop rbx
    ret
.Lw12_es_1:
    lea rdi, [rip + .Lw12_es_s1]
    mov rsi, 34
    jmp yev_rt_string_from
.Lw12_es_2:
    lea rdi, [rip + .Lw12_es_s2]
    mov rsi, 57
    jmp yev_rt_string_from
.Lw12_es_4:
    lea rdi, [rip + .Lw12_es_s4]
    mov rsi, 34
    jmp yev_rt_string_from
.Lw12_es_5:
    lea rdi, [rip + .Lw12_es_s5]
    mov rsi, 27
    jmp yev_rt_string_from
.Lw12_es_9:
    lea rdi, [rip + .Lw12_es_s9]
    mov rsi, 30
    jmp yev_rt_string_from
.Lw12_es_11:
    lea rdi, [rip + .Lw12_es_s11]
    mov rsi, 55
    jmp yev_rt_string_from
.Lw12_es_12:
    lea rdi, [rip + .Lw12_es_s12]
    mov rsi, 26
    jmp yev_rt_string_from
.Lw12_es_13:
    lea rdi, [rip + .Lw12_es_s13]
    mov rsi, 30
    jmp yev_rt_string_from
.Lw12_es_14:
    lea rdi, [rip + .Lw12_es_s14]
    mov rsi, 24
    jmp yev_rt_string_from
.Lw12_es_17:
    lea rdi, [rip + .Lw12_es_s17]
    mov rsi, 24
    jmp yev_rt_string_from
.Lw12_es_20:
    lea rdi, [rip + .Lw12_es_s20]
    mov rsi, 29
    jmp yev_rt_string_from
.Lw12_es_21:
    lea rdi, [rip + .Lw12_es_s21]
    mov rsi, 27
    jmp yev_rt_string_from
.Lw12_es_22:
    lea rdi, [rip + .Lw12_es_s22]
    mov rsi, 29
    jmp yev_rt_string_from
.Lw12_es_23:
    lea rdi, [rip + .Lw12_es_s23]
    mov rsi, 42
    jmp yev_rt_string_from
.Lw12_es_24:
    lea rdi, [rip + .Lw12_es_s24]
    mov rsi, 32
    jmp yev_rt_string_from
.Lw12_es_28:
    lea rdi, [rip + .Lw12_es_s28]
    mov rsi, 36
    jmp yev_rt_string_from
.Lw12_es_30:
    lea rdi, [rip + .Lw12_es_s30]
    mov rsi, 33
    jmp yev_rt_string_from
.Lw12_es_32:
    lea rdi, [rip + .Lw12_es_s32]
    mov rsi, 23
    jmp yev_rt_string_from
.Lw12_es_36:
    lea rdi, [rip + .Lw12_es_s36]
    mov rsi, 37
    jmp yev_rt_string_from
.Lw12_es_38:
    lea rdi, [rip + .Lw12_es_s38]
    mov rsi, 37
    jmp yev_rt_string_from
.Lw12_es_40:
    lea rdi, [rip + .Lw12_es_s40]
    mov rsi, 45
    jmp yev_rt_string_from
.Lw12_es_71:
    lea rdi, [rip + .Lw12_es_s71]
    mov rsi, 27
    jmp yev_rt_string_from
.Lw12_es_88:
    lea rdi, [rip + .Lw12_es_s88]
    mov rsi, 45
    jmp yev_rt_string_from
.Lw12_es_89:
    lea rdi, [rip + .Lw12_es_s89]
    mov rsi, 47
    jmp yev_rt_string_from
.Lw12_es_90:
    lea rdi, [rip + .Lw12_es_s90]
    mov rsi, 31
    jmp yev_rt_string_from
.Lw12_es_91:
    lea rdi, [rip + .Lw12_es_s91]
    mov rsi, 47
    jmp yev_rt_string_from
.Lw12_es_92:
    lea rdi, [rip + .Lw12_es_s92]
    mov rsi, 40
    jmp yev_rt_string_from
.Lw12_es_93:
    lea rdi, [rip + .Lw12_es_s93]
    mov rsi, 44
    jmp yev_rt_string_from
.Lw12_es_95:
    lea rdi, [rip + .Lw12_es_s95]
    mov rsi, 40
    jmp yev_rt_string_from
.Lw12_es_97:
    lea rdi, [rip + .Lw12_es_s97]
    mov rsi, 47
    jmp yev_rt_string_from
.Lw12_es_98:
    lea rdi, [rip + .Lw12_es_s98]
    mov rsi, 39
    jmp yev_rt_string_from
.Lw12_es_99:
    lea rdi, [rip + .Lw12_es_s99]
    mov rsi, 51
    jmp yev_rt_string_from
.Lw12_es_100:
    lea rdi, [rip + .Lw12_es_s100]
    mov rsi, 31
    jmp yev_rt_string_from
.Lw12_es_101:
    lea rdi, [rip + .Lw12_es_s101]
    mov rsi, 41
    jmp yev_rt_string_from
.Lw12_es_103:
    lea rdi, [rip + .Lw12_es_s103]
    mov rsi, 52
    jmp yev_rt_string_from
.Lw12_es_104:
    lea rdi, [rip + .Lw12_es_s104]
    mov rsi, 42
    jmp yev_rt_string_from
.Lw12_es_105:
    lea rdi, [rip + .Lw12_es_s105]
    mov rsi, 40
    jmp yev_rt_string_from
.Lw12_es_106:
    lea rdi, [rip + .Lw12_es_s106]
    mov rsi, 54
    jmp yev_rt_string_from
.Lw12_es_107:
    lea rdi, [rip + .Lw12_es_s107]
    mov rsi, 51
    jmp yev_rt_string_from
.Lw12_es_108:
    lea rdi, [rip + .Lw12_es_s108]
    mov rsi, 62
    jmp yev_rt_string_from
.Lw12_es_110:
    lea rdi, [rip + .Lw12_es_s110]
    mov rsi, 37
    jmp yev_rt_string_from
.Lw12_es_111:
    lea rdi, [rip + .Lw12_es_s111]
    mov rsi, 38
    jmp yev_rt_string_from
.Lw12_es_113:
    lea rdi, [rip + .Lw12_es_s113]
    mov rsi, 36
    jmp yev_rt_string_from
.Lw12_es_114:
    lea rdi, [rip + .Lw12_es_s114]
    mov rsi, 45
    jmp yev_rt_string_from
.Lw12_es_115:
    lea rdi, [rip + .Lw12_es_s115]
    mov rsi, 44
    jmp yev_rt_string_from
    .section .rodata
.Lw12_es_s1: .asciz "EPERM (1): operation not permitted"
.Lw12_es_s2: .asciz "ENOENT (2): no such file or directory / name not resolved"
.Lw12_es_s4: .asciz "EINTR (4): interrupted system call"
.Lw12_es_s5: .asciz "EIO (5): input/output error"
.Lw12_es_s9: .asciz "EBADF (9): bad file descriptor"
.Lw12_es_s11: .asciz "EAGAIN (11): resource temporarily unavailable (timeout)"
.Lw12_es_s12: .asciz "ENOMEM (12): out of memory"
.Lw12_es_s13: .asciz "EACCES (13): permission denied"
.Lw12_es_s14: .asciz "EFAULT (14): bad address"
.Lw12_es_s17: .asciz "EEXIST (17): file exists"
.Lw12_es_s20: .asciz "ENOTDIR (20): not a directory"
.Lw12_es_s21: .asciz "EISDIR (21): is a directory"
.Lw12_es_s22: .asciz "EINVAL (22): invalid argument"
.Lw12_es_s23: .asciz "ENFILE (23): too many open files in system"
.Lw12_es_s24: .asciz "EMFILE (24): too many open files"
.Lw12_es_s28: .asciz "ENOSPC (28): no space left on device"
.Lw12_es_s30: .asciz "EROFS (30): read-only file system"
.Lw12_es_s32: .asciz "EPIPE (32): broken pipe"
.Lw12_es_s36: .asciz "ENAMETOOLONG (36): file name too long"
.Lw12_es_s38: .asciz "ENOSYS (38): function not implemented"
.Lw12_es_s40: .asciz "ELOOP (40): too many levels of symbolic links"
.Lw12_es_s71: .asciz "EPROTO (71): protocol error"
.Lw12_es_s88: .asciz "ENOTSOCK (88): socket operation on non-socket"
.Lw12_es_s89: .asciz "EDESTADDRREQ (89): destination address required"
.Lw12_es_s90: .asciz "EMSGSIZE (90): message too long"
.Lw12_es_s91: .asciz "EPROTOTYPE (91): protocol wrong type for socket"
.Lw12_es_s92: .asciz "ENOPROTOOPT (92): protocol not available"
.Lw12_es_s93: .asciz "EPROTONOSUPPORT (93): protocol not supported"
.Lw12_es_s95: .asciz "EOPNOTSUPP (95): operation not supported"
.Lw12_es_s97: .asciz "EAFNOSUPPORT (97): address family not supported"
.Lw12_es_s98: .asciz "EADDRINUSE (98): address already in use"
.Lw12_es_s99: .asciz "EADDRNOTAVAIL (99): cannot assign requested address"
.Lw12_es_s100: .asciz "ENETDOWN (100): network is down"
.Lw12_es_s101: .asciz "ENETUNREACH (101): network is unreachable"
.Lw12_es_s103: .asciz "ECONNABORTED (103): software caused connection abort"
.Lw12_es_s104: .asciz "ECONNRESET (104): connection reset by peer"
.Lw12_es_s105: .asciz "ENOBUFS (105): no buffer space available"
.Lw12_es_s106: .asciz "EISCONN (106): transport endpoint is already connected"
.Lw12_es_s107: .asciz "ENOTCONN (107): transport endpoint is not connected"
.Lw12_es_s108: .asciz "ESHUTDOWN (108): cannot send after transport endpoint shutdown"
.Lw12_es_s110: .asciz "ETIMEDOUT (110): connection timed out"
.Lw12_es_s111: .asciz "ECONNREFUSED (111): connection refused"
.Lw12_es_s113: .asciz "EHOSTUNREACH (113): no route to host"
.Lw12_es_s114: .asciz "EALREADY (114): operation already in progress"
.Lw12_es_s115: .asciz "EINPROGRESS (115): operation now in progress"
.Lw12_es_errno: .asciz "errno "
    .text

# ---- wave-11 entry points, reimplemented (the old bodies
# ---- in the runtime files jump here) ----
# tcp_connect: host (literal/localhost/hosts/DNS), port.
# Tries every resolved address in order.
yev_w12_tcp_connect_impl:
    xor edx, edx
    jmp yev_w12_dial_tcp

# tcp_listen: dual-stack any (IPv4 fallback), REUSEADDR.
yev_w12_tcp_listen_impl:
    mov rsi, 1
    mov rdx, 1
    mov rcx, 1
    xor r8d, r8d
    jmp yev_w12_bind_any

# udp_bind: IPv4 any, no reuse (wave-11 semantics kept:
# a dual-stack socket's mapped-IPv4 connect is intercepted
# by some sandboxes/NATs; dual-stack is udp_bind_addr("")).
yev_w12_udp_bind_impl:
    mov rsi, 2
    xor edx, edx
    xor ecx, ecx
    mov r8, 2
    jmp yev_w12_bind_any

# udp_connect: fd, host, port -> Bool (socket family)
yev_w12_udp_connect_impl:
    push rbx
    sub rsp, 48
    mov rbx, rdi
    lea rcx, [rsp + 8]
    call yev_w12_udp_resolve_for_fd
    test rax, rax
    jz .Lw12_uc2_fail
    mov rdx, rax
    mov rax, 42
    mov rdi, rbx
    lea rsi, [rsp + 8]
    syscall
    test rax, rax
    jnz .Lw12_uc2_err
    mov rax, 1
    jmp .Lw12_uc2_ret
.Lw12_uc2_err:
    call yev_w12_set_err
.Lw12_uc2_fail:
    xor eax, eax
.Lw12_uc2_ret:
    add rsp, 48
    pop rbx
    ret

# udp_send_to: fd, host, port, data -> Bool
yev_w12_udp_send_to_impl:
    push rbx
    push r12
    sub rsp, 56
    mov rbx, rdi
    mov r12, rcx
    lea rcx, [rsp + 8]
    call yev_w12_udp_resolve_for_fd
    test rax, rax
    jz .Lw12_ust2_fail
    mov [rsp + 40], rax
.Lw12_ust2_again:
    mov rax, 44
    mov rdi, rbx
    mov rsi, [r12]
    mov rdx, [r12 + 8]
    xor r10d, r10d
    lea r8, [rsp + 8]
    mov r9, [rsp + 40]
    syscall
    cmp rax, -4
    je .Lw12_ust2_again
    cmp rax, [r12 + 8]
    jne .Lw12_ust2_err
    mov rax, 1
    jmp .Lw12_ust2_ret
.Lw12_ust2_err:
    test rax, rax
    jns .Lw12_ust2_fail
    call yev_w12_set_err
.Lw12_ust2_fail:
    xor eax, eax
.Lw12_ust2_ret:
    add rsp, 56
    pop r12
    pop rbx
    ret

yev_w12_udp_recv_impl:
    xor esi, esi
    jmp yev_w12_udp_recv_common

# udp_peer_host / port over the v2 table + getpeername
yev_w12_udp_peer_host_impl:
    sub rsp, 56
    mov rsi, rsp
    call yev_w12_udp_peer_entry
    test rax, rax
    jz .Lw12_uph_empty
    mov rdi, rsp
    mov rsi, 1
    call yev_w12_format_entry_string
    add rsp, 56
    ret
.Lw12_uph_empty:
    call yev_w11_empty_string
    add rsp, 56
    ret

yev_w12_udp_peer_port_impl:
    sub rsp, 56
    mov rsi, rsp
    call yev_w12_udp_peer_entry
    test rax, rax
    jz .Lw12_upp_fail
    mov rax, rdx
    add rsp, 56
    ret
.Lw12_upp_fail:
    mov rax, -1
    add rsp, 56
    ret

yev_w12_udp_local_port_impl:
    mov rsi, 51
    jmp yev_w12_port_of

yev_w12_udp_close_impl:
    cmp rdi, 0
    jl .Lw12_ucl2_fail
    push rbx
    mov rbx, rdi
    mov rax, rdi
    and rax, 4095
    lea rcx, [rax * 2]
    lea rcx, [rcx + rax]
    shl rcx, 4
    lea rax, [rip + yev_w12_udp_peers]
    add rax, rcx
    lea rcx, [rbx + 1]
    cmp [rax], rcx
    jne .Lw12_ucl2_close
    mov qword ptr [rax], 0
.Lw12_ucl2_close:
    mov rax, 3
    mov rdi, rbx
    syscall
    test rax, rax
    jnz .Lw12_ucl2_err
    mov rax, 1
    pop rbx
    ret
.Lw12_ucl2_err:
    call yev_w12_set_err
    xor eax, eax
    pop rbx
    ret
.Lw12_ucl2_fail:
    xor eax, eax
    ret

    .section .rodata
.Lw12_path_hosts: .asciz "/etc/hosts"
.Lw12_path_resolv: .asciz "/etc/resolv.conf"
.Lw12_str_nameserver: .asciz "nameserver"
.Lw12_str_localhost: .asciz "localhost"
    .section .bss
yev_w12_last_error: .zero 8
yev_w12_udp_peers: .zero 196608
    .text

    .text

# ---- directory listing / path kind (wave 12) ----

    .text
# ---- wave 13 networking remainders (docs/deepen13-net.md).
# ---- Shared verbatim by the syscall and libc x86-64 runtimes;
# ---- the self-host compiler embeds an adapted copy (String /
# ---- List layout shims only). AArch64 implements the same
# ---- symbols over libc. Failures record errno as in wave 12.

# str_ptr_len: rdi = &String -> rax = ptr, rdx = len.
# (Self-host adaptation point: layout differs there.)
yev_w13_str:
    mov rax, [rdi]
    mov rdx, [rdi + 8]
    ret

# list_len: rdi = List<String> -> rax = count.
yev_w13_list_len:
    mov rax, [rdi + 8]
    ret

# list_get: rdi = List<String>, rsi = index -> rax = &String.
yev_w13_list_get:
    mov rax, [rdi]
    mov rax, [rax + rsi * 8]
    ret

# now_ms: rdi = clock id (0 realtime, 1 monotonic) -> rax ms.
yev_w13_now_ms:
    sub rsp, 24
    mov rax, 228
    mov rsi, rsp
    syscall
    mov rax, [rsp]
    mov rcx, 1000
    imul rax, rcx
    mov rcx, rax
    mov rax, [rsp + 8]
    xor edx, edx
    mov r8, 1000000
    div r8
    add rax, rcx
    add rsp, 24
    ret

# remaining_ms: rdi = absolute deadline (realtime ms, as
# time_ms) -> rax = ms remaining, 0 when already past.
yev_w13_remaining:
    push rbx
    mov rbx, rdi
    xor edi, edi
    call yev_w13_now_ms
    mov rcx, rbx
    sub rcx, rax
    cmp rcx, 0
    jg .Lw13_rem_ok
    xor ecx, ecx
.Lw13_rem_ok:
    mov rax, rcx
    pop rbx
    ret

    .globl yev_rt_net_clear_error
yev_rt_net_clear_error:
    call yev_w12_clear_err
    call yev_w27_conn_err_reset
    xor eax, eax
    ret

# poll2: rdi = fd, rsi = events (1 read, 2 write),
# rdx = cancel fd (-1 none), rcx = timeout_ms (-1 forever,
# 0 poll) -> rax = mask (1 readable, 2 writable, 4 error/
# hangup, 8 cancelled), 0 timeout, -1 error (errno recorded).
# EINTR restarts with the remaining time, not the full span.
yev_w13_poll2:
    cmp rdi, 0
    jl .Lw13_p2_bad
    cmp rcx, -1
    jl .Lw13_p2_bad
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 40
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov rdi, 1
    call yev_w13_now_ms
    mov r15, rax
.Lw13_p2_again:
    mov [rsp], ebx
    mov eax, r12d
    and eax, 1
    mov ecx, r12d
    and ecx, 2
    shl ecx, 1
    or eax, ecx
    mov [rsp + 4], eax
    mov [rsp + 8], r13d
    mov dword ptr [rsp + 12], 1
    mov rdx, r14
    cmp r14, 0
    jl .Lw13_p2_call
    mov rdi, 1
    call yev_w13_now_ms
    sub rax, r15
    mov rdx, r14
    sub rdx, rax
    cmp rdx, 0
    jge .Lw13_p2_call
    xor edx, edx
.Lw13_p2_call:
    mov rdi, rsp
    mov rsi, 1
    cmp r13, 0
    jl .Lw13_p2_nfds
    mov rsi, 2
.Lw13_p2_nfds:
    mov rax, 7
    syscall
    cmp rax, -4
    je .Lw13_p2_again
    test rax, rax
    jz .Lw13_p2_timeout
    js .Lw13_p2_err
    xor eax, eax
    mov ecx, [rsp + 6]
    and ecx, 65535
    test ecx, 1
    jz .Lw13_p2_w
    or rax, 1
.Lw13_p2_w:
    test ecx, 4
    jz .Lw13_p2_e
    or rax, 2
.Lw13_p2_e:
    test ecx, 24
    jz .Lw13_p2_c
    or rax, 4
.Lw13_p2_c:
    cmp r13, 0
    jl .Lw13_p2_done
    mov ecx, [rsp + 14]
    and ecx, 65535
    test ecx, 25
    jz .Lw13_p2_done
    or rax, 8
.Lw13_p2_done:
    jmp .Lw13_p2_ret
.Lw13_p2_timeout:
    xor eax, eax
    jmp .Lw13_p2_ret
.Lw13_p2_err:
    call yev_w12_set_err
    mov rax, -1
.Lw13_p2_ret:
    add rsp, 40
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
.Lw13_p2_bad:
    mov qword ptr [rip + yev_w12_last_error], 22
    mov rax, -1
    ret

    .globl yev_rt_sock_poll
yev_rt_sock_poll:
    mov rcx, rdx
    mov rdx, -1
    jmp yev_w13_poll2

    .globl yev_rt_sock_poll_cancel
yev_rt_sock_poll_cancel:
    jmp yev_w13_poll2

# Cancellation fd: an eventfd. signal wakes any poll_cancel
# waiter; close it with tcp_close/udp_close (plain close).
    .globl yev_rt_net_cancel_new
yev_rt_net_cancel_new:
    mov rax, 290
    xor edi, edi
    mov rsi, 2048
    syscall
    test rax, rax
    jns .Lw13_cn_done
    call yev_w12_set_err
    mov rax, -1
.Lw13_cn_done:
    ret

    .globl yev_rt_net_cancel_signal
yev_rt_net_cancel_signal:
    cmp rdi, 0
    jl .Lw13_cs_fail
    sub rsp, 16
    mov qword ptr [rsp], 1
    mov rax, 1
    mov rsi, rsp
    mov rdx, 8
    syscall
    add rsp, 16
    cmp rax, 8
    je .Lw13_cs_ok
    cmp rax, -11
    je .Lw13_cs_ok
    call yev_w12_set_err
.Lw13_cs_fail:
    xor eax, eax
    ret
.Lw13_cs_ok:
    mov rax, 1
    ret

# set_nonblocking: rdi = fd, rsi = on -> Bool (fcntl).
yev_w13_set_nonblocking:
    cmp rdi, 0
    jl .Lw13_nb_fail
    push rbx
    push r12
    mov rbx, rdi
    mov r12, rsi
    mov rax, 72
    mov rsi, 3
    xor edx, edx
    syscall
    test rax, rax
    js .Lw13_nb_err
    test r12, r12
    jz .Lw13_nb_clear
    or rax, 2048
    jmp .Lw13_nb_set
.Lw13_nb_clear:
    and rax, -2049
.Lw13_nb_set:
    mov rdx, rax
    mov rax, 72
    mov rdi, rbx
    mov rsi, 4
    syscall
    test rax, rax
    js .Lw13_nb_err
    mov rax, 1
    jmp .Lw13_nb_ret
.Lw13_nb_err:
    call yev_w12_set_err
    xor eax, eax
.Lw13_nb_ret:
    pop r12
    pop rbx
    ret
.Lw13_nb_fail:
    xor eax, eax
    ret

    .globl yev_rt_sock_set_nonblocking
yev_rt_sock_set_nonblocking:
    jmp yev_w13_set_nonblocking

    .globl yev_rt_sock_get_nonblocking
yev_rt_sock_get_nonblocking:
    cmp rdi, 0
    jl .Lw13_gnb_fail
    mov rax, 72
    mov rsi, 3
    xor edx, edx
    syscall
    test rax, rax
    js .Lw13_gnb_err
    and rax, 2048
    test rax, rax
    jz .Lw13_gnb_zero
    mov rax, 1
    ret
.Lw13_gnb_zero:
    xor eax, eax
    ret
.Lw13_gnb_err:
    call yev_w12_set_err
.Lw13_gnb_fail:
    mov rax, -1
    ret

# set_deadline_opt: rdi = fd, rsi = opt (20/21),
# rdx = absolute deadline ms (0 clears; a past deadline
# becomes a 1 ms timeout so the next operation times out
# instead of blocking) -> Bool.
yev_w13_set_deadline_opt:
    cmp rdx, 0
    jl .Lw13_sdo_fail
    je .Lw13_sdo_clear
    push rbx
    push r12
    mov rbx, rdi
    mov r12, rsi
    mov rdi, rdx
    call yev_w13_remaining
    test rax, rax
    jnz .Lw13_sdo_set
    mov rax, 1
.Lw13_sdo_set:
    mov rdx, rax
    mov rdi, rbx
    mov rsi, r12
    call yev_w12_set_timeout_opt
    pop r12
    pop rbx
    ret
.Lw13_sdo_clear:
    xor edx, edx
    jmp yev_w12_set_timeout_opt
.Lw13_sdo_fail:
    xor eax, eax
    ret

    .globl yev_rt_sock_set_read_deadline
yev_rt_sock_set_read_deadline:
    mov rdx, rsi
    mov rsi, 20
    jmp yev_w13_set_deadline_opt

    .globl yev_rt_sock_set_write_deadline
yev_rt_sock_set_write_deadline:
    mov rdx, rsi
    mov rsi, 21
    jmp yev_w13_set_deadline_opt

    .globl yev_rt_sock_family
yev_rt_sock_family:
    jmp yev_w12_sock_family

# bool_opt_checked: rdi fd, rsi level, rdx opt, rcx on.
yev_w13_bool_opt:
    cmp rcx, 0
    jl .Lw13_bo_fail
    cmp rcx, 1
    jg .Lw13_bo_fail
    jmp yev_w12_set_opt
.Lw13_bo_fail:
    xor eax, eax
    ret

    .globl yev_rt_sock_set_reuseport
yev_rt_sock_set_reuseport:
    mov rcx, rsi
    mov rsi, 1
    mov rdx, 15
    jmp yev_w13_bool_opt
    .globl yev_rt_sock_get_reuseport
yev_rt_sock_get_reuseport:
    mov rsi, 1
    mov rdx, 15
    jmp yev_w12_get_opt
    .globl yev_rt_sock_set_v6only
yev_rt_sock_set_v6only:
    mov rcx, rsi
    mov rsi, 41
    mov rdx, 26
    jmp yev_w13_bool_opt
    .globl yev_rt_sock_get_v6only
yev_rt_sock_get_v6only:
    mov rsi, 41
    mov rdx, 26
    jmp yev_w12_get_opt
    .globl yev_rt_tcp_set_quickack
yev_rt_tcp_set_quickack:
    mov rcx, rsi
    mov rsi, 6
    mov rdx, 12
    jmp yev_w13_bool_opt
    .globl yev_rt_tcp_get_quickack
yev_rt_tcp_get_quickack:
    mov rsi, 6
    mov rdx, 12
    jmp yev_w12_get_opt
    .globl yev_rt_tcp_set_cork
yev_rt_tcp_set_cork:
    mov rcx, rsi
    mov rsi, 6
    mov rdx, 3
    jmp yev_w13_bool_opt

# linger: SO_LINGER {int on, int seconds}.
    .globl yev_rt_sock_set_linger
yev_rt_sock_set_linger:
    cmp rdi, 0
    jl .Lw13_lg_fail
    cmp rsi, 0
    jl .Lw13_lg_fail
    cmp rsi, 1
    jg .Lw13_lg_fail
    cmp rdx, 0
    jl .Lw13_lg_fail
    sub rsp, 24
    mov [rsp], rsi
    mov [rsp + 4], edx
    mov rax, 54
    mov rsi, 1
    mov rdx, 13
    mov r10, rsp
    mov r8, 8
    syscall
    add rsp, 24
    test rax, rax
    jnz .Lw13_lg_err
    mov rax, 1
    ret
.Lw13_lg_err:
    call yev_w12_set_err
.Lw13_lg_fail:
    xor eax, eax
    ret

# get_linger: seconds when on, -2 when off, -1 on error.
    .globl yev_rt_sock_get_linger
yev_rt_sock_get_linger:
    cmp rdi, 0
    jl .Lw13_gl_fail
    sub rsp, 24
    mov qword ptr [rsp], 0
    mov qword ptr [rsp + 8], 8
    mov rax, 55
    mov rsi, 1
    mov rdx, 13
    mov r10, rsp
    lea r8, [rsp + 8]
    syscall
    test rax, rax
    jnz .Lw13_gl_err
    cmp dword ptr [rsp], 0
    je .Lw13_gl_off
    mov eax, [rsp + 4]
    add rsp, 24
    ret
.Lw13_gl_off:
    mov rax, -2
    add rsp, 24
    ret
.Lw13_gl_err:
    call yev_w12_set_err
    add rsp, 24
.Lw13_gl_fail:
    mov rax, -1
    ret

    .globl yev_rt_udp_shutdown
yev_rt_udp_shutdown:
    cmp rdi, 0
    jl .Lw13_us_fail
    cmp rsi, 0
    jl .Lw13_us_fail
    cmp rsi, 2
    jg .Lw13_us_fail
    mov rax, 48
    syscall
    test rax, rax
    jnz .Lw13_us_err
    mov rax, 1
    ret
.Lw13_us_err:
    call yev_w12_set_err
.Lw13_us_fail:
    xor eax, eax
    ret

# ---- IDNA (RFC 3492 punycode; declared subset of UTS #46:
# ---- ASCII + Latin-1 + Greek + Cyrillic simple lowercasing,
# ---- LDH validation, no bidi/joiner/context rules) ----

# utf8_decode: rdi = ptr, rsi = len, rdx = out qwords
# (cap 128) -> rax = codepoint count or -1 (strict: no
# overlong forms, surrogates, or values above U+10FFFF).
yev_w13_utf8_decode:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    xor r14d, r14d
    xor ecx, ecx
.Lw13_u8_loop:
    cmp rcx, r12
    jae .Lw13_u8_done
    cmp r14, 128
    jae .Lw13_u8_fail
    movzx eax, byte ptr [rbx + rcx]
    cmp rax, 128
    jb .Lw13_u8_1
    cmp rax, 194
    jb .Lw13_u8_fail
    cmp rax, 224
    jb .Lw13_u8_2
    cmp rax, 240
    jb .Lw13_u8_3
    cmp rax, 245
    jb .Lw13_u8_4
    jmp .Lw13_u8_fail
.Lw13_u8_1:
    mov [r13 + r14 * 8], rax
    inc r14
    inc rcx
    jmp .Lw13_u8_loop
.Lw13_u8_2:
    lea r8, [rcx + 2]
    cmp r8, r12
    ja .Lw13_u8_fail
    and rax, 31
    shl rax, 6
    movzx edx, byte ptr [rbx + rcx + 1]
    mov r9, rdx
    and r9, 192
    cmp r9, 128
    jne .Lw13_u8_fail
    and rdx, 63
    or rax, rdx
    cmp rax, 128
    jb .Lw13_u8_fail
    mov [r13 + r14 * 8], rax
    inc r14
    add rcx, 2
    jmp .Lw13_u8_loop
.Lw13_u8_3:
    lea r8, [rcx + 3]
    cmp r8, r12
    ja .Lw13_u8_fail
    and rax, 15
    shl rax, 12
    movzx edx, byte ptr [rbx + rcx + 1]
    mov r9, rdx
    and r9, 192
    cmp r9, 128
    jne .Lw13_u8_fail
    and rdx, 63
    shl rdx, 6
    or rax, rdx
    movzx edx, byte ptr [rbx + rcx + 2]
    mov r9, rdx
    and r9, 192
    cmp r9, 128
    jne .Lw13_u8_fail
    and rdx, 63
    or rax, rdx
    cmp rax, 2048
    jb .Lw13_u8_fail
    cmp rax, 55296
    jb .Lw13_u8_3_ok
    cmp rax, 57344
    jb .Lw13_u8_fail
.Lw13_u8_3_ok:
    mov [r13 + r14 * 8], rax
    inc r14
    add rcx, 3
    jmp .Lw13_u8_loop
.Lw13_u8_4:
    lea r8, [rcx + 4]
    cmp r8, r12
    ja .Lw13_u8_fail
    and rax, 7
    shl rax, 18
    movzx edx, byte ptr [rbx + rcx + 1]
    mov r9, rdx
    and r9, 192
    cmp r9, 128
    jne .Lw13_u8_fail
    and rdx, 63
    shl rdx, 12
    or rax, rdx
    movzx edx, byte ptr [rbx + rcx + 2]
    mov r9, rdx
    and r9, 192
    cmp r9, 128
    jne .Lw13_u8_fail
    and rdx, 63
    shl rdx, 6
    or rax, rdx
    movzx edx, byte ptr [rbx + rcx + 3]
    mov r9, rdx
    and r9, 192
    cmp r9, 128
    jne .Lw13_u8_fail
    and rdx, 63
    or rax, rdx
    cmp rax, 65536
    jb .Lw13_u8_fail
    cmp rax, 1114111
    ja .Lw13_u8_fail
    mov [r13 + r14 * 8], rax
    inc r14
    add rcx, 4
    jmp .Lw13_u8_loop
.Lw13_u8_done:
    mov rax, r14
    jmp .Lw13_u8_ret
.Lw13_u8_fail:
    mov rax, -1
.Lw13_u8_ret:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# lower_cp: rax = codepoint -> rax lowercased (declared
# ranges only; other codepoints pass through).
yev_w13_lower_cp:
    cmp rax, 65
    jb .Lw13_lc_done
    cmp rax, 90
    jbe .Lw13_lc_add32
    cmp rax, 192
    jb .Lw13_lc_done
    cmp rax, 222
    jbe .Lw13_lc_latin1
    cmp rax, 913
    jb .Lw13_lc_done
    cmp rax, 937
    jbe .Lw13_lc_add32
    cmp rax, 1024
    jb .Lw13_lc_done
    cmp rax, 1039
    jbe .Lw13_lc_add80
    cmp rax, 1040
    jb .Lw13_lc_done
    cmp rax, 1071
    jbe .Lw13_lc_add32
    ret
.Lw13_lc_latin1:
    cmp rax, 215
    je .Lw13_lc_done
.Lw13_lc_add32:
    add rax, 32
    ret
.Lw13_lc_add80:
    add rax, 80
.Lw13_lc_done:
    ret

# puny_adapt: rdi = delta, rsi = numpoints, rdx = first
# -> rax = bias.
yev_w13_puny_adapt:
    mov rax, rdi
    test rdx, rdx
    jz .Lw13_pa_half
    xor edx, edx
    mov rcx, 700
    div rcx
    jmp .Lw13_pa_add
.Lw13_pa_half:
    shr rax, 1
.Lw13_pa_add:
    mov rcx, rax
    xor edx, edx
    div rsi
    add rax, rcx
    xor r8d, r8d
.Lw13_pa_loop:
    cmp rax, 455
    jbe .Lw13_pa_done
    xor edx, edx
    mov rcx, 35
    div rcx
    add r8, 36
    jmp .Lw13_pa_loop
.Lw13_pa_done:
    mov rcx, rax
    add rcx, 38
    mov r9, 36
    imul rax, r9
    xor edx, edx
    div rcx
    add rax, r8
    ret

# puny_digit: rax = value 0..35 -> rax = ASCII digit char.
yev_w13_puny_digit:
    cmp rax, 26
    jae .Lw13_pd_num
    add rax, 97
    ret
.Lw13_pd_num:
    add rax, 22
    ret

# idna_label: rdi = label ptr, rsi = label len,
# rdx = out, rcx = cap -> rax = out len or -1.
# Frame: codepoints rsp+0 (128 qwords).
yev_w13_idna_label:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 1088
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov [rsp + 1024], rcx
    test r12, r12
    jz .Lw13_il_fail
    cmp r12, 256
    ja .Lw13_il_fail
    # any non-ASCII byte?
    xor ecx, ecx
    xor r8d, r8d
.Lw13_il_scan:
    cmp rcx, r12
    jae .Lw13_il_scanned
    cmp byte ptr [rbx + rcx], 128
    jb .Lw13_il_scan_next
    mov r8, 1
.Lw13_il_scan_next:
    inc rcx
    jmp .Lw13_il_scan
.Lw13_il_scanned:
    test r8, r8
    jnz .Lw13_il_unicode
    # ASCII label: LDH + underscore, lowercase, 1..63,
    # no leading/trailing hyphen.
    cmp r12, 63
    ja .Lw13_il_fail
    cmp byte ptr [rbx], 45
    je .Lw13_il_fail
    mov rax, r12
    dec rax
    cmp byte ptr [rbx + rax], 45
    je .Lw13_il_fail
    xor ecx, ecx
.Lw13_il_ascii:
    cmp rcx, r12
    jae .Lw13_il_ascii_done
    cmp rcx, [rsp + 1024]
    jae .Lw13_il_fail
    movzx eax, byte ptr [rbx + rcx]
    cmp rax, 65
    jb .Lw13_il_ascii_check
    cmp rax, 90
    ja .Lw13_il_ascii_check
    add rax, 32
.Lw13_il_ascii_check:
    cmp rax, 97
    jb .Lw13_il_ascii_num
    cmp rax, 122
    jbe .Lw13_il_ascii_store
    jmp .Lw13_il_fail
.Lw13_il_ascii_num:
    cmp rax, 48
    jb .Lw13_il_ascii_punct
    cmp rax, 57
    jbe .Lw13_il_ascii_store
    jmp .Lw13_il_fail
.Lw13_il_ascii_punct:
    cmp rax, 45
    je .Lw13_il_ascii_store
    cmp rax, 95
    je .Lw13_il_ascii_store
    jmp .Lw13_il_fail
.Lw13_il_ascii_store:
    mov [r13 + rcx], al
    inc rcx
    jmp .Lw13_il_ascii
.Lw13_il_ascii_done:
    mov rax, r12
    jmp .Lw13_il_ret
.Lw13_il_unicode:
    mov rdi, rbx
    mov rsi, r12
    mov rdx, rsp
    call yev_w13_utf8_decode
    cmp rax, -1
    je .Lw13_il_fail
    mov r14, rax
    # lowercase in place; validate basic codepoints LDH.
    xor ecx, ecx
.Lw13_il_lower:
    cmp rcx, r14
    jae .Lw13_il_lower_done
    mov rax, [rsp + rcx * 8]
    call yev_w13_lower_cp
    mov [rsp + rcx * 8], rax
    cmp rax, 128
    jae .Lw13_il_lower_next
    cmp rax, 97
    jb .Lw13_il_basic_num
    cmp rax, 122
    jbe .Lw13_il_lower_next
    jmp .Lw13_il_fail
.Lw13_il_basic_num:
    cmp rax, 48
    jb .Lw13_il_basic_punct
    cmp rax, 57
    jbe .Lw13_il_lower_next
    jmp .Lw13_il_fail
.Lw13_il_basic_punct:
    cmp rax, 45
    je .Lw13_il_lower_next
    cmp rax, 95
    je .Lw13_il_lower_next
    jmp .Lw13_il_fail
.Lw13_il_lower_next:
    inc rcx
    jmp .Lw13_il_lower
.Lw13_il_lower_done:
    cmp qword ptr [rsp], 45
    je .Lw13_il_fail
    mov rax, r14
    dec rax
    cmp qword ptr [rsp + rax * 8], 45
    je .Lw13_il_fail
    # emit xn-- then basic codepoints
    cmp qword ptr [rsp + 1024], 4
    jb .Lw13_il_fail
    mov byte ptr [r13], 120
    mov byte ptr [r13 + 1], 110
    mov byte ptr [r13 + 2], 45
    mov byte ptr [r13 + 3], 45
    mov r15, 4
    xor ecx, ecx
    xor r8d, r8d
.Lw13_il_basic:
    cmp rcx, r14
    jae .Lw13_il_basic_done
    mov rax, [rsp + rcx * 8]
    cmp rax, 128
    jae .Lw13_il_basic_next
    cmp r15, [rsp + 1024]
    jae .Lw13_il_fail
    mov [r13 + r15], al
    inc r15
    inc r8
.Lw13_il_basic_next:
    inc rcx
    jmp .Lw13_il_basic
.Lw13_il_basic_done:
    mov [rsp + 1032], r8
    test r8, r8
    jz .Lw13_il_puny_init
    cmp r15, [rsp + 1024]
    jae .Lw13_il_fail
    mov byte ptr [r13 + r15], 45
    inc r15
.Lw13_il_puny_init:
    # n=128 delta=0 bias=72 h=basic; slots: 1040 n,
    # 1048 delta, 1056 bias, 1064 h, 1072 m
    mov qword ptr [rsp + 1040], 128
    mov qword ptr [rsp + 1048], 0
    mov qword ptr [rsp + 1056], 72
    mov [rsp + 1064], r8
.Lw13_il_puny_loop:
    mov rax, [rsp + 1064]
    cmp rax, r14
    jae .Lw13_il_puny_done
    # m = min cp >= n
    mov qword ptr [rsp + 1072], -1
    xor ecx, ecx
.Lw13_il_find_m:
    cmp rcx, r14
    jae .Lw13_il_m_done
    mov rax, [rsp + rcx * 8]
    cmp rax, [rsp + 1040]
    jb .Lw13_il_m_next
    cmp rax, [rsp + 1072]
    jae .Lw13_il_m_next
    mov [rsp + 1072], rax
.Lw13_il_m_next:
    inc rcx
    jmp .Lw13_il_find_m
.Lw13_il_m_done:
    cmp qword ptr [rsp + 1072], -1
    je .Lw13_il_fail
    mov rax, [rsp + 1072]
    sub rax, [rsp + 1040]
    mov rcx, [rsp + 1064]
    inc rcx
    imul rax, rcx
    add [rsp + 1048], rax
    mov rax, [rsp + 1072]
    mov [rsp + 1040], rax
    xor ecx, ecx
.Lw13_il_each:
    cmp rcx, r14
    jae .Lw13_il_each_done
    mov rax, [rsp + rcx * 8]
    cmp rax, [rsp + 1040]
    jb .Lw13_il_each_inc
    ja .Lw13_il_each_next
    # encode delta as generalized variable-length integer
    mov r8, [rsp + 1048]
    mov r9, 36
.Lw13_il_var:
    mov rax, [rsp + 1056]
    cmp r9, rax
    jbe .Lw13_il_var_t1
    mov rax, r9
    sub rax, [rsp + 1056]
    cmp rax, 26
    jae .Lw13_il_var_t26
    mov r10, rax
    jmp .Lw13_il_var_have_t
.Lw13_il_var_t1:
    mov r10, 1
    jmp .Lw13_il_var_have_t
.Lw13_il_var_t26:
    mov r10, 26
.Lw13_il_var_have_t:
    cmp r8, r10
    jb .Lw13_il_var_last
    mov rax, r8
    sub rax, r10
    mov r11, 36
    sub r11, r10
    xor edx, edx
    div r11
    mov r8, rax
    mov rax, rdx
    add rax, r10
    call yev_w13_puny_digit
    cmp r15, [rsp + 1024]
    jae .Lw13_il_fail
    mov [r13 + r15], al
    inc r15
    add r9, 36
    jmp .Lw13_il_var
.Lw13_il_var_last:
    mov rax, r8
    call yev_w13_puny_digit
    cmp r15, [rsp + 1024]
    jae .Lw13_il_fail
    mov [r13 + r15], al
    inc r15
    # bias = adapt(delta, h+1, h == basic)
    mov rdi, [rsp + 1048]
    mov rsi, [rsp + 1064]
    inc rsi
    xor edx, edx
    mov rax, [rsp + 1064]
    cmp rax, [rsp + 1032]
    jne .Lw13_il_adapt
    mov rdx, 1
.Lw13_il_adapt:
    push rcx
    call yev_w13_puny_adapt
    pop rcx
    mov [rsp + 1056], rax
    mov qword ptr [rsp + 1048], 0
    inc qword ptr [rsp + 1064]
    jmp .Lw13_il_each_next
.Lw13_il_each_inc:
    inc qword ptr [rsp + 1048]
.Lw13_il_each_next:
    inc rcx
    jmp .Lw13_il_each
.Lw13_il_each_done:
    inc qword ptr [rsp + 1048]
    inc qword ptr [rsp + 1040]
    jmp .Lw13_il_puny_loop
.Lw13_il_puny_done:
    cmp r15, 63
    ja .Lw13_il_fail
    mov rax, r15
    jmp .Lw13_il_ret
.Lw13_il_fail:
    mov rax, -1
.Lw13_il_ret:
    add rsp, 1088
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# idna_encode: rdi = ptr, rsi = len, rdx = out, rcx = cap
# -> rax = out len or -1. Whole host name; one trailing
# dot preserved; total <= 254 with the dot.
yev_w13_idna_encode:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 32
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    test r12, r12
    jz .Lw13_ie_fail
    cmp r12, 1024
    ja .Lw13_ie_fail
    xor r15d, r15d
    xor ecx, ecx
.Lw13_ie_label:
    cmp rcx, r12
    jae .Lw13_ie_done
    mov r8, rcx
.Lw13_ie_scan:
    cmp rcx, r12
    jae .Lw13_ie_have
    cmp byte ptr [rbx + rcx], 46
    je .Lw13_ie_have
    inc rcx
    jmp .Lw13_ie_scan
.Lw13_ie_have:
    mov r9, rcx
    sub r9, r8
    test r9, r9
    jnz .Lw13_ie_encode
    # empty label: only a single trailing dot is allowed
    lea rax, [rcx + 1]
    cmp rax, r12
    jne .Lw13_ie_fail
    cmp r15, r14
    jae .Lw13_ie_fail
    mov byte ptr [r13 + r15], 46
    inc r15
    inc rcx
    jmp .Lw13_ie_label
.Lw13_ie_encode:
    mov [rsp], rcx
    mov [rsp + 8], r8
    lea rdi, [rbx + r8]
    mov rsi, r9
    lea rdx, [r13 + r15]
    mov rcx, r14
    sub rcx, r15
    call yev_w13_idna_label
    cmp rax, -1
    je .Lw13_ie_fail
    add r15, rax
    mov rcx, [rsp]
    cmp rcx, r12
    jae .Lw13_ie_done
    cmp r15, r14
    jae .Lw13_ie_fail
    mov byte ptr [r13 + r15], 46
    inc r15
    inc rcx
    jmp .Lw13_ie_label
.Lw13_ie_done:
    cmp r15, 254
    ja .Lw13_ie_fail
    mov rax, r15
    jmp .Lw13_ie_ret
.Lw13_ie_fail:
    mov rax, -1
.Lw13_ie_ret:
    add rsp, 32
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_net_idna_to_ascii
yev_rt_net_idna_to_ascii:
    push rbx
    sub rsp, 528
    call yev_w13_str
    mov rsi, rdx
    mov rdi, rax
    lea rdx, [rsp + 8]
    mov rcx, 512
    call yev_w13_idna_encode
    cmp rax, -1
    je .Lw13_ia_fail
    mov rsi, rax
    lea rdi, [rsp + 8]
    call yev_rt_string_from
    jmp .Lw13_ia_ret
.Lw13_ia_fail:
    mov qword ptr [rip + yev_w12_last_error], 22
    call yev_w11_empty_string
.Lw13_ia_ret:
    add rsp, 528
    pop rbx
    ret

# ---- search domains / ndots (resolv.conf) ----

# append_domain: rdi = buf, rsi = cur len, rdx = tok ptr,
# rcx = tok len, r8 = count ptr -> rax = new len.
# Validates LDH/dot/underscore, strips one trailing dot,
# caps at 6 domains and 512 bytes total.
yev_w13_append_domain:
    push rbx
    push r12
    push r13
    push r14
    push r15
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov r15, r8
    cmp qword ptr [r15], 6
    jae .Lw13_ad_ret_cur
    test r14, r14
    jz .Lw13_ad_ret_cur
    mov rax, r14
    dec rax
    cmp byte ptr [r13 + rax], 46
    jne .Lw13_ad_validate
    dec r14
    test r14, r14
    jz .Lw13_ad_ret_cur
.Lw13_ad_validate:
    cmp r14, 253
    ja .Lw13_ad_ret_cur
    xor ecx, ecx
.Lw13_ad_vloop:
    cmp rcx, r14
    jae .Lw13_ad_vdone
    movzx eax, byte ptr [r13 + rcx]
    cmp rax, 97
    jb .Lw13_ad_vupper
    cmp rax, 122
    jbe .Lw13_ad_vnext
    jmp .Lw13_ad_ret_cur
.Lw13_ad_vupper:
    cmp rax, 65
    jb .Lw13_ad_vnum
    cmp rax, 90
    jbe .Lw13_ad_vnext
    jmp .Lw13_ad_ret_cur
.Lw13_ad_vnum:
    cmp rax, 48
    jb .Lw13_ad_vpunct
    cmp rax, 57
    jbe .Lw13_ad_vnext
    jmp .Lw13_ad_ret_cur
.Lw13_ad_vpunct:
    cmp rax, 46
    je .Lw13_ad_vnext
    cmp rax, 45
    je .Lw13_ad_vnext
    cmp rax, 95
    je .Lw13_ad_vnext
    jmp .Lw13_ad_ret_cur
.Lw13_ad_vnext:
    inc rcx
    jmp .Lw13_ad_vloop
.Lw13_ad_vdone:
    mov rax, r12
    add rax, r14
    inc rax
    cmp rax, 512
    ja .Lw13_ad_ret_cur
    test r12, r12
    jz .Lw13_ad_copy
    mov byte ptr [rbx + r12], 32
    inc r12
.Lw13_ad_copy:
    lea rdi, [rbx + r12]
    mov rsi, r13
    mov rdx, r14
    call yev_w12_memcpy
    add r12, r14
    inc qword ptr [r15]
    mov rax, r12
    jmp .Lw13_ad_ret
.Lw13_ad_ret_cur:
    mov rax, r12
.Lw13_ad_ret:
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# search_config: rdi = out buf (512) -> rax = ndots
# (default 1, capped 15), rdx = domains length (space
# separated, may be 0). Parses search/domain/options
# ndots from /etc/resolv.conf like glibc (last search or
# domain line wins; at most 6 domains).
# Frame: file len rsp+0, buf rsp+8, curlen rsp+16,
# count rsp+24, ndots rsp+32, file rsp+40.
yev_w13_search_config:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 56
    mov [rsp + 8], rdi
    mov qword ptr [rsp + 16], 0
    mov qword ptr [rsp + 24], 0
    mov qword ptr [rsp + 32], 1
    lea rdi, [rip + .Lw12_path_resolv]
    lea rsi, [rsp]
    call yev_w12_read_small_file
    test rax, rax
    jz .Lw13_sc_done
    mov [rsp + 40], rax
    mov rbx, rax
    xor r12d, r12d
.Lw13_sc_line:
    cmp r12, [rsp]
    jae .Lw13_sc_finish
    movzx eax, byte ptr [rbx + r12]
    cmp rax, 32
    je .Lw13_sc_ws
    cmp rax, 9
    je .Lw13_sc_ws
    cmp rax, 13
    je .Lw13_sc_ws
    cmp rax, 10
    je .Lw13_sc_ws
    cmp rax, 35
    je .Lw13_sc_skip_line
    cmp rax, 59
    je .Lw13_sc_skip_line
    # first token [r13, r12)
    mov r13, r12
.Lw13_sc_tok1:
    cmp r12, [rsp]
    jae .Lw13_sc_tok1_done
    movzx eax, byte ptr [rbx + r12]
    cmp rax, 32
    je .Lw13_sc_tok1_done
    cmp rax, 9
    je .Lw13_sc_tok1_done
    cmp rax, 10
    je .Lw13_sc_tok1_done
    cmp rax, 13
    je .Lw13_sc_tok1_done
    inc r12
    jmp .Lw13_sc_tok1
.Lw13_sc_tok1_done:
    lea rdi, [rbx + r13]
    mov rsi, r12
    sub rsi, r13
    lea rdx, [rip + .Lw13_str_search]
    mov rcx, 6
    call yev_w12_name_eq_ci
    test rax, rax
    jnz .Lw13_sc_search
    lea rdi, [rbx + r13]
    mov rsi, r12
    sub rsi, r13
    lea rdx, [rip + .Lw13_str_domain]
    mov rcx, 6
    call yev_w12_name_eq_ci
    test rax, rax
    jnz .Lw13_sc_domain
    lea rdi, [rbx + r13]
    mov rsi, r12
    sub rsi, r13
    lea rdx, [rip + .Lw13_str_options]
    mov rcx, 7
    call yev_w12_name_eq_ci
    test rax, rax
    jnz .Lw13_sc_options
    jmp .Lw13_sc_skip_line
.Lw13_sc_search:
    mov qword ptr [rsp + 16], 0
    mov qword ptr [rsp + 24], 0
    mov r14, -1
    jmp .Lw13_sc_tokens
.Lw13_sc_domain:
    mov qword ptr [rsp + 16], 0
    mov qword ptr [rsp + 24], 0
    mov r14, 1
    jmp .Lw13_sc_tokens
.Lw13_sc_options:
    mov r14, 0
.Lw13_sc_tokens:
    # token loop until EOL/comment; r14: -1 search,
    # 1 domain (one token), 0 options
    cmp r12, [rsp]
    jae .Lw13_sc_finish
    movzx eax, byte ptr [rbx + r12]
    cmp rax, 10
    je .Lw13_sc_line_next
    cmp rax, 35
    je .Lw13_sc_skip_line
    cmp rax, 59
    je .Lw13_sc_skip_line
    cmp rax, 32
    je .Lw13_sc_tok_ws
    cmp rax, 9
    je .Lw13_sc_tok_ws
    cmp rax, 13
    je .Lw13_sc_tok_ws
    mov r13, r12
.Lw13_sc_tok:
    cmp r12, [rsp]
    jae .Lw13_sc_tok_done
    movzx eax, byte ptr [rbx + r12]
    cmp rax, 32
    je .Lw13_sc_tok_done
    cmp rax, 9
    je .Lw13_sc_tok_done
    cmp rax, 10
    je .Lw13_sc_tok_done
    cmp rax, 13
    je .Lw13_sc_tok_done
    cmp rax, 35
    je .Lw13_sc_tok_done
    cmp rax, 59
    je .Lw13_sc_tok_done
    inc r12
    jmp .Lw13_sc_tok
.Lw13_sc_tok_done:
    cmp r14, 0
    je .Lw13_sc_option_tok
    mov rdi, [rsp + 8]
    mov rsi, [rsp + 16]
    lea rdx, [rbx + r13]
    mov rcx, r12
    sub rcx, r13
    lea r8, [rsp + 24]
    call yev_w13_append_domain
    mov [rsp + 16], rax
    cmp r14, 1
    je .Lw13_sc_skip_line
    jmp .Lw13_sc_tokens
.Lw13_sc_option_tok:
    # ndots:N ?
    mov rax, r12
    sub rax, r13
    cmp rax, 7
    jb .Lw13_sc_tokens
    lea rdi, [rbx + r13]
    mov rsi, 6
    lea rdx, [rip + .Lw13_str_ndots]
    mov rcx, 6
    call yev_w12_name_eq_ci
    test rax, rax
    jz .Lw13_sc_tokens
    lea r8, [r13 + 6]
    xor r9d, r9d
    xor r10d, r10d
.Lw13_sc_ndots_digit:
    cmp r8, r12
    jae .Lw13_sc_ndots_done
    movzx eax, byte ptr [rbx + r8]
    cmp rax, 48
    jb .Lw13_sc_ndots_done
    cmp rax, 57
    ja .Lw13_sc_ndots_done
    sub rax, 48
    mov r11, 10
    imul r9, r11
    add r9, rax
    mov r10, 1
    inc r8
    jmp .Lw13_sc_ndots_digit
.Lw13_sc_ndots_done:
    test r10, r10
    jz .Lw13_sc_tokens
    cmp r9, 15
    jbe .Lw13_sc_ndots_store
    mov r9, 15
.Lw13_sc_ndots_store:
    mov [rsp + 32], r9
    jmp .Lw13_sc_tokens
.Lw13_sc_tok_ws:
    inc r12
    jmp .Lw13_sc_tokens
.Lw13_sc_ws:
    inc r12
    jmp .Lw13_sc_line
.Lw13_sc_skip_line:
    cmp r12, [rsp]
    jae .Lw13_sc_finish
    cmp byte ptr [rbx + r12], 10
    je .Lw13_sc_line_next
    inc r12
    jmp .Lw13_sc_skip_line
.Lw13_sc_line_next:
    inc r12
    jmp .Lw13_sc_line
.Lw13_sc_finish:
    mov rdi, [rsp + 40]
    call yev_rt_free
.Lw13_sc_done:
    mov rax, [rsp + 32]
    mov rdx, [rsp + 16]
    add rsp, 56
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

    .section .rodata
.Lw13_str_search: .asciz "search"
.Lw13_str_domain: .asciz "domain"
.Lw13_str_options: .asciz "options"
.Lw13_str_ndots: .asciz "ndots:"
    .text

# resolve_search: rdi = name ptr, rsi = len, rdx = list,
# rcx = want -> rax = count. DNS for the name and for
# search-domain candidates in glibc order (ndots decides
# whether the bare name goes first); candidates also check
# /etc/hosts. The caller already checked hosts for the
# bare name. A trailing dot is absolute: no search.
# Frame: cfg rsp+0 (512), candidate rsp+512 (512),
# ndots rsp+1024, cfglen rsp+1032, idx rsp+1040.
yev_w13_resolve_search:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 1064
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    test r12, r12
    jz .Lw13_rs_fail
    mov rax, r12
    dec rax
    cmp byte ptr [rbx + rax], 46
    je .Lw13_rs_bare_dns
    mov rdi, rsp
    call yev_w13_search_config
    mov [rsp + 1024], rax
    mov [rsp + 1032], rdx
    test rdx, rdx
    jz .Lw13_rs_bare_dns
    # count dots
    xor ecx, ecx
    xor r8d, r8d
.Lw13_rs_dots:
    cmp rcx, r12
    jae .Lw13_rs_dots_done
    cmp byte ptr [rbx + rcx], 46
    jne .Lw13_rs_dots_next
    inc r8
.Lw13_rs_dots_next:
    inc rcx
    jmp .Lw13_rs_dots
.Lw13_rs_dots_done:
    cmp r8, [rsp + 1024]
    jb .Lw13_rs_candidates
    # bare name first
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r13
    mov rcx, r14
    call yev_w12_dns_resolve
    test rax, rax
    jnz .Lw13_rs_ret
    mov r15, 1
    jmp .Lw13_rs_cand_init
.Lw13_rs_candidates:
    xor r15d, r15d
.Lw13_rs_cand_init:
    mov qword ptr [rsp + 1040], 0
.Lw13_rs_cand_loop:
    mov rcx, [rsp + 1040]
    cmp rcx, [rsp + 1032]
    jae .Lw13_rs_cand_done
    mov r8, rcx
.Lw13_rs_cand_scan:
    cmp rcx, [rsp + 1032]
    jae .Lw13_rs_cand_have
    cmp byte ptr [rsp + rcx], 32
    je .Lw13_rs_cand_have
    inc rcx
    jmp .Lw13_rs_cand_scan
.Lw13_rs_cand_have:
    mov [rsp + 1040], rcx
    mov r9, rcx
    sub r9, r8
    mov rax, r12
    add rax, r9
    inc rax
    cmp rax, 511
    ja .Lw13_rs_cand_next
    lea rdi, [rsp + 512]
    mov rsi, rbx
    mov rdx, r12
    push r8
    push r9
    call yev_w12_memcpy
    pop r9
    pop r8
    lea rax, [rsp + 512]
    mov byte ptr [rax + r12], 46
    lea rdi, [rax + r12 + 1]
    lea rsi, [rsp + r8]
    mov rdx, r9
    call yev_w12_memcpy
    mov rax, r12
    add rax, r9
    inc rax
    mov [rsp + 1048], rax
    cmp qword ptr [rip + yev_w27_dns_no_files], 0
    jne .Lw27_rs_skip_hosts
    lea rdi, [rsp + 512]
    mov rsi, rax
    mov rdx, r13
    mov rcx, r14
    call yev_w12_hosts_resolve
    test rax, rax
    jnz .Lw13_rs_ret
.Lw27_rs_skip_hosts:
    lea rdi, [rsp + 512]
    mov rsi, [rsp + 1048]
    mov rdx, r13
    mov rcx, r14
    call yev_w12_dns_resolve
    test rax, rax
    jnz .Lw13_rs_ret
.Lw13_rs_cand_next:
    mov rcx, [rsp + 1040]
    cmp rcx, [rsp + 1032]
    jae .Lw13_rs_cand_done
    inc rcx
    mov [rsp + 1040], rcx
    jmp .Lw13_rs_cand_loop
.Lw13_rs_cand_done:
    test r15, r15
    jnz .Lw13_rs_fail
.Lw13_rs_bare_dns:
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r13
    mov rcx, r14
    call yev_w12_dns_resolve
    jmp .Lw13_rs_ret
.Lw13_rs_fail:
    xor eax, eax
.Lw13_rs_ret:
    add rsp, 1064
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# net_search_domains: "ndots=N" plus space-separated
# search domains from /etc/resolv.conf (may be none).
    .globl yev_rt_net_search_domains
yev_rt_net_search_domains:
    push rbx
    push r12
    sub rsp, 1048
    lea rdi, [rsp + 512]
    call yev_w13_search_config
    mov rbx, rax
    mov r12, rdx
    lea rdi, [rsp + 8]
    lea rsi, [rip + .Lw13_str_ndots_eq]
    mov rdx, 6
    call yev_w12_memcpy
    lea rdi, [rsp + 14]
    mov rsi, rbx
    call yev_w12_append_dec
    test r12, r12
    jz .Lw13_sd_make
    mov byte ptr [rax], 32
    inc rax
    mov rdi, rax
    lea rsi, [rsp + 512]
    mov rdx, r12
    push rax
    call yev_w12_memcpy
    pop rax
    add rax, r12
.Lw13_sd_make:
    mov rsi, rax
    lea rdi, [rsp + 8]
    sub rsi, rdi
    call yev_rt_string_from
    add rsp, 1048
    pop r12
    pop rbx
    ret

    .section .rodata
.Lw13_str_ndots_eq: .asciz "ndots="
    .text

# ---- Happy Eyeballs (RFC 8305 style) + async connect ----

# start_attempt: rdi = entry, rsi = port -> rax = fd
# connecting/succeeded (nonblocking), rdx = 1 when already
# connected, 0 when in progress; rax = -1 + rdx = errno
# on immediate failure.
yev_w13_start_attempt:
    push rbx
    push r12
    push r13
    sub rsp, 48
    mov rbx, rdi
    mov r12, rsi
    mov rax, 41
    mov rdi, [rbx]
    mov rsi, 1
    xor edx, edx
    syscall
    test rax, rax
    js .Lw13_sa_err
    mov r13, rax
    mov rdi, r13
    mov rsi, 1
    call yev_w13_set_nonblocking
    test rax, rax
    jz .Lw13_sa_close_err
    mov rdi, rbx
    mov rsi, r12
    mov rdx, rsp
    call yev_w12_sockaddr
    mov rdx, rax
    mov rax, 42
    mov rdi, r13
    mov rsi, rsp
    syscall
    test rax, rax
    jz .Lw13_sa_connected
    cmp rax, -115
    je .Lw13_sa_progress
    neg rax
    mov rdx, rax
    mov rax, 3
    mov rdi, r13
    syscall
    mov rax, -1
    jmp .Lw13_sa_ret
.Lw13_sa_connected:
    mov rax, r13
    mov rdx, 1
    jmp .Lw13_sa_ret
.Lw13_sa_progress:
    mov rax, r13
    xor edx, edx
    jmp .Lw13_sa_ret
.Lw13_sa_close_err:
    mov rdx, [rip + yev_w12_last_error]
    mov rax, 3
    mov rdi, r13
    syscall
    mov rax, -1
    jmp .Lw13_sa_ret
.Lw13_sa_err:
    neg rax
    mov rdx, rax
    mov rax, -1
.Lw13_sa_ret:
    add rsp, 48
    pop r13
    pop r12
    pop rbx
    ret

# tcp_connect_happy: rdi = &String host, rsi = port,
# rdx = overall timeout_ms (0 = no overall bound),
# rcx = stagger delay_ms (0 = start all at once; the
# RFC 8305 default is 250) -> fd (blocking) or -1.
# Resolved addresses are interleaved IPv6/IPv4, attempts
# start staggered, first success wins and the rest are
# closed. Frame: list rsp+0, order rsp+512, fds rsp+640,
# pollfds rsp+768, state rsp+896, map rsp+1024, slots
# rsp+1152 count, +1160 started, +1168 deadline (mono,
# 0 none), +1176 next_start, +1184 last_err.
yev_w13_dial_happy:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 1216
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    cmp r12, 0
    jl .Lw13_dh_bad
    cmp r12, 65535
    jg .Lw13_dh_bad
    cmp r13, 0
    jl .Lw13_dh_bad
    cmp r14, 0
    jl .Lw13_dh_bad
    call yev_w12_clear_err
    call yev_w27_conn_err_reset
    mov rdi, rbx
    mov rsi, rsp
    xor edx, edx
    call yev_w12_resolve
    test rax, rax
    jz .Lw13_dh_noaddr
    mov [rsp + 1152], rax
    mov r15, rax
    # interleave order: alternate v6 / v4, resolver order
    # within each family, starting with the first entry's
    # family.
    xor ecx, ecx
    mov qword ptr [rsp + 1192], 0
    mov qword ptr [rsp + 1200], 0
.Lw13_dh_order:
    cmp rcx, r15
    jae .Lw13_dh_order_done
    # preferred family for this slot: alternate; slot 0
    # takes entry 0's family. Track with a toggle slot.
    test rcx, rcx
    jnz .Lw13_dh_order_pref
    mov rax, [rsp]
    mov [rsp + 1208], rax
.Lw13_dh_order_pref:
    mov r8, rcx
    and r8, 1
    test r8, r8
    jz .Lw13_dh_order_want_first
    mov rax, 12
    sub rax, [rsp + 1208]
    jmp .Lw13_dh_order_want
.Lw13_dh_order_want_first:
    mov rax, [rsp + 1208]
.Lw13_dh_order_want:
    mov [rsp + 1184], rax
    # scan from per-family cursor for wanted family
    xor r9d, r9d
    mov r10, -1
.Lw13_dh_order_scan:
    cmp r9, r15
    jae .Lw13_dh_order_scanned
    lea r11, [r9 * 4]
    shl r11, 3
    mov rax, [rsp + r11]
    cmp rax, [rsp + 1184]
    jne .Lw13_dh_order_scan_next
    # already used? check order[0..rcx)
    xor r11d, r11d
.Lw13_dh_order_used:
    cmp r11, rcx
    jae .Lw13_dh_order_free
    cmp [rsp + r11 * 8 + 512], r9
    je .Lw13_dh_order_scan_next
    inc r11
    jmp .Lw13_dh_order_used
.Lw13_dh_order_free:
    mov r10, r9
    jmp .Lw13_dh_order_scanned
.Lw13_dh_order_scan_next:
    inc r9
    jmp .Lw13_dh_order_scan
.Lw13_dh_order_scanned:
    cmp r10, -1
    jne .Lw13_dh_order_store
    # wanted family exhausted: take first unused
    xor r9d, r9d
.Lw13_dh_order_any:
    cmp r9, r15
    jae .Lw13_dh_order_done
    xor r11d, r11d
.Lw13_dh_order_any_used:
    cmp r11, rcx
    jae .Lw13_dh_order_any_free
    cmp [rsp + r11 * 8 + 512], r9
    je .Lw13_dh_order_any_next
    inc r11
    jmp .Lw13_dh_order_any_used
.Lw13_dh_order_any_free:
    mov r10, r9
    jmp .Lw13_dh_order_store
.Lw13_dh_order_any_next:
    inc r9
    jmp .Lw13_dh_order_any
.Lw13_dh_order_store:
    mov [rsp + rcx * 8 + 512], r10
    mov qword ptr [rsp + rcx * 8 + 640], -1
    mov qword ptr [rsp + rcx * 8 + 896], 0
    inc rcx
    jmp .Lw13_dh_order
.Lw13_dh_order_done:
    mov qword ptr [rsp + 1160], 0
    mov qword ptr [rsp + 1184], 0
    mov rdi, 1
    call yev_w13_now_ms
    mov [rsp + 1176], rax
    mov qword ptr [rsp + 1168], 0
    test r13, r13
    jz .Lw13_dh_loop
    add rax, r13
    mov [rsp + 1168], rax
.Lw13_dh_loop:
    mov rdi, 1
    call yev_w13_now_ms
    mov [rsp + 1192], rax
    cmp qword ptr [rsp + 1168], 0
    je .Lw13_dh_start_due
    cmp rax, [rsp + 1168]
    jae .Lw13_dh_deadline
.Lw13_dh_start_due:
    mov rax, [rsp + 1160]
    cmp rax, [rsp + 1152]
    jae .Lw13_dh_poll_setup
    mov rax, [rsp + 1192]
    cmp rax, [rsp + 1176]
    jb .Lw13_dh_poll_setup
    # start attempt number [rsp+1160]
    mov rcx, [rsp + 1160]
    mov rax, [rsp + rcx * 8 + 512]
    lea r8, [rax * 4]
    shl r8, 3
    lea rdi, [rsp + r8]
    mov rsi, r12
    call yev_w13_start_attempt
    mov rcx, [rsp + 1160]
    inc qword ptr [rsp + 1160]
    cmp rax, -1
    je .Lw13_dh_start_failed
    mov [rsp + rcx * 8 + 640], rax
    test rdx, rdx
    jnz .Lw13_dh_success
    mov qword ptr [rsp + rcx * 8 + 896], 1
    jmp .Lw13_dh_after_start
.Lw13_dh_start_failed:
    mov [rsp + 1184], rdx
    mov qword ptr [rsp + rcx * 8 + 896], 2
    mov [rsp + 1208], rcx
    mov rax, [rsp + rcx * 8 + 512]
    lea r8, [rax * 4]
    shl r8, 3
    lea rdi, [rsp + r8]
    mov rsi, r12
    mov rdx, [rsp + 1184]
    call yev_w27_conn_err_record
    mov rcx, [rsp + 1208]
.Lw13_dh_after_start:
    mov rax, [rsp + 1192]
    add rax, r14
    mov [rsp + 1176], rax
    jmp .Lw13_dh_start_due
.Lw13_dh_poll_setup:
    # any connecting?
    xor ecx, ecx
    xor r8d, r8d
    xor r9d, r9d
.Lw13_dh_build:
    cmp rcx, [rsp + 1160]
    jae .Lw13_dh_built
    cmp qword ptr [rsp + rcx * 8 + 896], 1
    jne .Lw13_dh_build_next
    mov rax, [rsp + rcx * 8 + 640]
    mov [rsp + r8 * 8 + 768], eax
    mov dword ptr [rsp + r8 * 8 + 772], 4
    mov [rsp + r8 * 8 + 1024], rcx
    inc r8
.Lw13_dh_build_next:
    inc rcx
    jmp .Lw13_dh_build
.Lw13_dh_built:
    test r8, r8
    jnz .Lw13_dh_poll
    mov rax, [rsp + 1160]
    cmp rax, [rsp + 1152]
    jae .Lw13_dh_all_failed
    # nothing connecting but more to start: sleep to
    # next_start (or deadline) via poll with no fds
    mov rdx, [rsp + 1176]
    sub rdx, [rsp + 1192]
    cmp rdx, 0
    jle .Lw13_dh_loop
    cmp qword ptr [rsp + 1168], 0
    je .Lw13_dh_sleep
    mov rax, [rsp + 1168]
    sub rax, [rsp + 1192]
    cmp rdx, rax
    jbe .Lw13_dh_sleep
    mov rdx, rax
.Lw13_dh_sleep:
    mov rax, 7
    xor edi, edi
    xor esi, esi
    syscall
    jmp .Lw13_dh_loop
.Lw13_dh_poll:
    mov [rsp + 1200], r8
    # poll slice: until next stagger or deadline
    mov rdx, -1
    mov rax, [rsp + 1160]
    cmp rax, [rsp + 1152]
    jae .Lw13_dh_slice_deadline
    mov rdx, [rsp + 1176]
    sub rdx, [rsp + 1192]
    cmp rdx, 0
    jge .Lw13_dh_slice_deadline
    xor edx, edx
.Lw13_dh_slice_deadline:
    cmp qword ptr [rsp + 1168], 0
    je .Lw13_dh_do_poll
    mov rax, [rsp + 1168]
    sub rax, [rsp + 1192]
    cmp rdx, -1
    je .Lw13_dh_slice_set
    cmp rdx, rax
    jbe .Lw13_dh_do_poll
.Lw13_dh_slice_set:
    mov rdx, rax
.Lw13_dh_do_poll:
    cmp rdx, 0
    jge .Lw13_dh_poll_call
    xor edx, edx
.Lw13_dh_poll_call:
    mov rax, 7
    lea rdi, [rsp + 768]
    mov rsi, [rsp + 1200]
    syscall
    cmp rax, -4
    je .Lw13_dh_loop
    test rax, rax
    jz .Lw13_dh_loop
    js .Lw13_dh_poll_err
    xor ecx, ecx
.Lw13_dh_revents:
    cmp rcx, [rsp + 1200]
    jae .Lw13_dh_loop
    mov eax, [rsp + rcx * 8 + 774]
    and eax, 65535
    test rax, rax
    jz .Lw13_dh_revents_next
    mov r8, [rsp + rcx * 8 + 1024]
    mov [rsp + 1208], rcx
    mov [rsp + 1192], r8
    # SO_ERROR
    mov qword ptr [rsp + 1184], 0
    mov rax, 55
    mov rdi, [rsp + r8 * 8 + 640]
    mov rsi, 1
    mov rdx, 4
    lea r10, [rsp + 1184]
    lea r8, [rsp + 1192]
    mov qword ptr [r8], 4
    syscall
    mov rcx, [rsp + 1208]
    mov r8, [rsp + rcx * 8 + 1024]
    test rax, rax
    jz .Lw13_dh_so_check
    neg rax
    mov [rsp + 1184], rax
    jmp .Lw13_dh_attempt_failed
.Lw13_dh_so_check:
    cmp dword ptr [rsp + 1184], 0
    je .Lw13_dh_attempt_success
    mov eax, [rsp + 1184]
    mov [rsp + 1184], rax
.Lw13_dh_attempt_failed:
    mov [rsp + 1192], r8
    mov rax, [rsp + r8 * 8 + 512]
    lea r8, [rax * 4]
    shl r8, 3
    lea rdi, [rsp + r8]
    mov rsi, r12
    mov rdx, [rsp + 1184]
    call yev_w27_conn_err_record
    mov rcx, [rsp + 1208]
    mov r8, [rsp + 1192]
    mov rax, 3
    mov rdi, [rsp + r8 * 8 + 640]
    syscall
    mov qword ptr [rsp + r8 * 8 + 640], -1
    mov qword ptr [rsp + r8 * 8 + 896], 2
    jmp .Lw13_dh_revents_next
.Lw13_dh_attempt_success:
    mov rcx, r8
    jmp .Lw13_dh_success
.Lw13_dh_revents_next:
    inc rcx
    jmp .Lw13_dh_revents
.Lw13_dh_success:
    # rcx = winning attempt slot
    mov r15, [rsp + rcx * 8 + 640]
    mov qword ptr [rsp + rcx * 8 + 640], -1
    xor ecx, ecx
.Lw13_dh_close_others:
    cmp rcx, [rsp + 1152]
    jae .Lw13_dh_restore
    cmp qword ptr [rsp + rcx * 8 + 640], -1
    je .Lw13_dh_close_next
    mov rax, 3
    mov rdi, [rsp + rcx * 8 + 640]
    syscall
.Lw13_dh_close_next:
    inc rcx
    jmp .Lw13_dh_close_others
.Lw13_dh_restore:
    mov rdi, r15
    xor esi, esi
    call yev_w13_set_nonblocking
    mov rax, r15
    jmp .Lw13_dh_ret
.Lw13_dh_deadline:
    mov qword ptr [rsp + 1184], 110
    jmp .Lw27_dh_record_connecting
.Lw13_dh_poll_err:
    call yev_w12_set_err
    mov rax, [rip + yev_w12_last_error]
    mov [rsp + 1184], rax
.Lw27_dh_record_connecting:
    xor ecx, ecx
.Lw27_dh_rc_loop:
    cmp rcx, [rsp + 1160]
    jae .Lw13_dh_fail_close
    cmp qword ptr [rsp + rcx * 8 + 896], 1
    jne .Lw27_dh_rc_next
    mov [rsp + 1208], rcx
    mov rax, [rsp + rcx * 8 + 512]
    lea r8, [rax * 4]
    shl r8, 3
    lea rdi, [rsp + r8]
    mov rsi, r12
    mov rdx, [rsp + 1184]
    call yev_w27_conn_err_record
    mov rcx, [rsp + 1208]
.Lw27_dh_rc_next:
    inc rcx
    jmp .Lw27_dh_rc_loop
.Lw13_dh_all_failed:
    cmp qword ptr [rsp + 1184], 0
    jne .Lw13_dh_fail_close
    mov qword ptr [rsp + 1184], 111
.Lw13_dh_fail_close:
    xor ecx, ecx
.Lw13_dh_fail_loop:
    cmp rcx, [rsp + 1152]
    jae .Lw13_dh_fail_done
    cmp qword ptr [rsp + rcx * 8 + 640], -1
    je .Lw13_dh_fail_next
    mov rax, 3
    mov rdi, [rsp + rcx * 8 + 640]
    syscall
.Lw13_dh_fail_next:
    inc rcx
    jmp .Lw13_dh_fail_loop
.Lw13_dh_fail_done:
    mov rax, [rsp + 1184]
    mov [rip + yev_w12_last_error], rax
    mov rax, -1
    jmp .Lw13_dh_ret
.Lw13_dh_noaddr:
    mov qword ptr [rip + yev_w12_last_error], 2
    mov rax, -1
    jmp .Lw13_dh_ret
.Lw13_dh_bad:
    mov qword ptr [rip + yev_w12_last_error], 22
    mov rax, -1
.Lw13_dh_ret:
    add rsp, 1216
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_tcp_connect_happy
yev_rt_tcp_connect_happy:
    jmp yev_w13_dial_happy

# tcp_connect_start: nonblocking connect to the first
# resolved address -> fd (still connecting or connected)
# or -1. Pair with sock_poll(fd, 2, ...) +
# sock_connect_result.
    .globl yev_rt_tcp_connect_start
yev_rt_tcp_connect_start:
    push rbx
    push r12
    sub rsp, 552
    mov rbx, rdi
    mov r12, rsi
    cmp r12, 0
    jl .Lw13_cst_bad
    cmp r12, 65535
    jg .Lw13_cst_bad
    call yev_w12_clear_err
    call yev_w27_conn_err_reset
    mov rdi, rbx
    lea rsi, [rsp + 8]
    xor edx, edx
    call yev_w12_resolve
    test rax, rax
    jz .Lw13_cst_noaddr
    lea rdi, [rsp + 8]
    mov rsi, r12
    call yev_w13_start_attempt
    cmp rax, -1
    jne .Lw13_cst_ret
    mov [rsp + 544], rdx
    lea rdi, [rsp + 8]
    mov rsi, r12
    call yev_w27_conn_err_record
    mov rax, [rsp + 544]
    mov [rip + yev_w12_last_error], rax
    mov rax, -1
    jmp .Lw13_cst_ret
.Lw13_cst_noaddr:
    mov qword ptr [rip + yev_w12_last_error], 2
    mov rax, -1
    jmp .Lw13_cst_ret
.Lw13_cst_bad:
    mov qword ptr [rip + yev_w12_last_error], 22
    mov rax, -1
.Lw13_cst_ret:
    add rsp, 552
    pop r12
    pop rbx
    ret

# sock_connect_result: 0 = connected (blocking mode
# restored), 1 = still connecting, negative = -errno.
    .globl yev_rt_sock_connect_result
yev_rt_sock_connect_result:
    push rbx
    sub rsp, 24
    mov rbx, rdi
    mov rsi, 2
    mov rdx, -1
    xor ecx, ecx
    call yev_w13_poll2
    cmp rax, -1
    je .Lw13_cr_poll_err
    test rax, rax
    jz .Lw13_cr_progress
    mov qword ptr [rsp], 0
    mov qword ptr [rsp + 8], 4
    mov rax, 55
    mov rdi, rbx
    mov rsi, 1
    mov rdx, 4
    mov r10, rsp
    lea r8, [rsp + 8]
    syscall
    test rax, rax
    jnz .Lw13_cr_err
    cmp dword ptr [rsp], 0
    jne .Lw13_cr_so_err
    mov rdi, rbx
    xor esi, esi
    call yev_w13_set_nonblocking
    xor eax, eax
    jmp .Lw13_cr_ret
.Lw13_cr_progress:
    mov rax, 1
    jmp .Lw13_cr_ret
.Lw13_cr_so_err:
    mov eax, [rsp]
    mov [rip + yev_w12_last_error], rax
    neg rax
    jmp .Lw13_cr_ret
.Lw13_cr_err:
    call yev_w12_set_err
.Lw13_cr_poll_err:
    mov rax, [rip + yev_w12_last_error]
    neg rax
.Lw13_cr_ret:
    add rsp, 24
    pop rbx
    ret

# tcp_connect_deadline: absolute deadline (time_ms epoch);
# overall bound via Happy Eyeballs with 250 ms stagger.
    .globl yev_rt_tcp_connect_deadline
yev_rt_tcp_connect_deadline:
    push rbx
    push r12
    mov rbx, rdi
    mov r12, rsi
    mov rdi, rdx
    call yev_w13_remaining
    test rax, rax
    jz .Lw13_cd_expired
    mov rdx, rax
    mov rdi, rbx
    mov rsi, r12
    mov rcx, 250
    call yev_w13_dial_happy
    jmp .Lw13_cd_ret
.Lw13_cd_expired:
    mov qword ptr [rip + yev_w12_last_error], 110
    mov rax, -1
.Lw13_cd_ret:
    pop r12
    pop rbx
    ret

    .globl yev_rt_tcp_accept_deadline
yev_rt_tcp_accept_deadline:
    push rbx
    push r12
    mov rbx, rdi
    mov rdi, rsi
    call yev_w13_remaining
    mov r12, rax
    mov rsi, rax
    mov rdi, rbx
    call yev_rt_tcp_accept_timeout
    cmp rax, -1
    jne .Lw13_adl_ret
    cmp qword ptr [rip + yev_w12_last_error], 110
    je .Lw13_adl_ret
    test r12, r12
    jnz .Lw13_adl_ret
    mov qword ptr [rip + yev_w12_last_error], 110
.Lw13_adl_ret:
    pop r12
    pop rbx
    ret

# ---- datagram truncation, scatter/gather, batching ----

# udp_recv_trunc: rdi = fd, rsi = max_bytes -> String of
# at most max_bytes; udp_last_datagram_len() then holds
# the datagram's true length (MSG_TRUNC), so truncation
# is detectable. Records the sender like udp_recv_from.
    .globl yev_rt_udp_recv_trunc
yev_rt_udp_recv_trunc:
    cmp rdi, 0
    jl .Lw13_ut_empty
    cmp rsi, 1
    jl .Lw13_ut_bad
    cmp rsi, 65536
    jg .Lw13_ut_bad
    push rbx
    push r12
    push r13
    push r14
    sub rsp, 48
    mov rbx, rdi
    mov r13, rsi
    mov rdi, rsi
    call yev_rt_alloc_zero
    mov r12, rax
.Lw13_ut_again:
    mov qword ptr [rsp + 32], 28
    mov rax, 45
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r13
    mov r10, 32
    mov r8, rsp
    lea r9, [rsp + 32]
    syscall
    cmp rax, -4
    je .Lw13_ut_again
    test rax, rax
    js .Lw13_ut_err
    mov [rip + yev_w13_last_dgram], rax
    mov r14, rax
    cmp r14, r13
    jbe .Lw13_ut_len_ok
    mov r14, r13
.Lw13_ut_len_ok:
    mov rdi, rbx
    mov rsi, rsp
    call yev_w12_peer_record
    mov rdi, r12
    mov rsi, r14
    call yev_rt_string_from
    mov r14, rax
    mov rdi, r12
    call yev_rt_free
    mov rax, r14
    jmp .Lw13_ut_ret
.Lw13_ut_err:
    call yev_w12_set_err
    mov rdi, r12
    call yev_rt_free
    call yev_w11_empty_string
.Lw13_ut_ret:
    add rsp, 48
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
.Lw13_ut_bad:
    mov qword ptr [rip + yev_w12_last_error], 22
.Lw13_ut_empty:
    jmp yev_w11_empty_string

    .globl yev_rt_udp_last_datagram_len
yev_rt_udp_last_datagram_len:
    mov rax, [rip + yev_w13_last_dgram]
    ret

# build_iovecs: rdi = List<String>, rsi = out iovecs
# (16 bytes each, cap 64) -> rax = count or -1,
# rdx = total bytes.
yev_w13_build_iovecs:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rsi
    call yev_w13_list_len
    cmp rax, 64
    ja .Lw13_bi_fail
    mov r13, rax
    xor r14d, r14d
    xor ecx, ecx
.Lw13_bi_loop:
    cmp rcx, r13
    jae .Lw13_bi_done
    mov rdi, rbx
    mov rsi, rcx
    push rcx
    call yev_w13_list_get
    mov rdi, rax
    call yev_w13_str
    pop rcx
    lea r8, [rcx * 2]
    shl r8, 3
    mov [r12 + r8], rax
    mov [r12 + r8 + 8], rdx
    add r14, rdx
    inc rcx
    jmp .Lw13_bi_loop
.Lw13_bi_done:
    mov rax, r13
    mov rdx, r14
    jmp .Lw13_bi_ret
.Lw13_bi_fail:
    mov qword ptr [rip + yev_w12_last_error], 22
    mov rax, -1
    xor edx, edx
.Lw13_bi_ret:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# tcp_send_parts: writev over up to 64 parts; returns
# total bytes written, or -1 when nothing was written
# and an error occurred (errno recorded).
    .globl yev_rt_tcp_send_parts
yev_rt_tcp_send_parts:
    cmp rdi, 0
    jl .Lw13_tsp_bad
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 1048
    mov rbx, rdi
    mov rdi, rsi
    lea rsi, [rsp + 8]
    call yev_w13_build_iovecs
    cmp rax, -1
    je .Lw13_tsp_fail
    mov r12, rax
    mov r13, rdx
    xor r14d, r14d
    xor r15d, r15d
.Lw13_tsp_loop:
    cmp r14, r13
    jae .Lw13_tsp_done
    cmp r15, r12
    jae .Lw13_tsp_done
    mov rax, 20
    mov rdi, rbx
    lea rsi, [rsp + r15 * 8 + 8]
    lea rsi, [rsi + r15 * 8]
    mov rdx, r12
    sub rdx, r15
    syscall
    cmp rax, -4
    je .Lw13_tsp_loop
    test rax, rax
    js .Lw13_tsp_err
    jz .Lw13_tsp_done
    add r14, rax
    # consume rax bytes from the iovec array
    mov rcx, rax
.Lw13_tsp_consume:
    test rcx, rcx
    jz .Lw13_tsp_loop
    lea r8, [r15 * 2]
    shl r8, 3
    mov rax, [rsp + r8 + 16]
    cmp rcx, rax
    jb .Lw13_tsp_partial
    sub rcx, rax
    inc r15
    jmp .Lw13_tsp_consume
.Lw13_tsp_partial:
    add [rsp + r8 + 8], rcx
    sub [rsp + r8 + 16], rcx
    jmp .Lw13_tsp_loop
.Lw13_tsp_err:
    call yev_w12_set_err
    test r14, r14
    jnz .Lw13_tsp_done
    mov rax, -1
    jmp .Lw13_tsp_ret
.Lw13_tsp_done:
    mov rax, r14
    jmp .Lw13_tsp_ret
.Lw13_tsp_fail:
    mov rax, -1
.Lw13_tsp_ret:
    add rsp, 1048
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
.Lw13_tsp_bad:
    mov rax, -1
    ret

# udp_send_parts: one datagram from up to 64 parts
# (sendmsg on a connected socket) -> Bool.
    .globl yev_rt_udp_send_parts
yev_rt_udp_send_parts:
    cmp rdi, 0
    jl .Lw13_usp_fail
    push rbx
    push r12
    push r13
    sub rsp, 1128
    mov rbx, rdi
    mov rdi, rsi
    lea rsi, [rsp + 64]
    call yev_w13_build_iovecs
    cmp rax, -1
    je .Lw13_usp_no
    mov r12, rax
    mov r13, rdx
    mov rdi, rsp
    mov rsi, 56
    call yev_w12_memzero
    lea rax, [rsp + 64]
    mov [rsp + 16], rax
    mov [rsp + 24], r12
.Lw13_usp_again:
    mov rax, 46
    mov rdi, rbx
    mov rsi, rsp
    xor edx, edx
    syscall
    cmp rax, -4
    je .Lw13_usp_again
    cmp rax, r13
    jne .Lw13_usp_err
    mov rax, 1
    jmp .Lw13_usp_ret
.Lw13_usp_err:
    test rax, rax
    jns .Lw13_usp_no
    call yev_w12_set_err
.Lw13_usp_no:
    xor eax, eax
.Lw13_usp_ret:
    add rsp, 1128
    pop r13
    pop r12
    pop rbx
    ret
.Lw13_usp_fail:
    xor eax, eax
    ret

# udp_send_batch: sendmmsg of up to 64 datagrams on a
# connected socket -> count sent or -1.
    .globl yev_rt_udp_send_batch
yev_rt_udp_send_batch:
    cmp rdi, 0
    jl .Lw13_usb_bad
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 48
    mov rbx, rdi
    mov r12, rsi
    mov rdi, r12
    call yev_w13_list_len
    cmp rax, 64
    ja .Lw13_usb_bad2
    test rax, rax
    jz .Lw13_usb_zero
    mov r13, rax
    mov edi, 8192
    call yev_rt_alloc_zero
    mov r14, rax
    xor ecx, ecx
.Lw13_usb_build:
    cmp rcx, r13
    jae .Lw13_usb_call
    mov rdi, r12
    mov rsi, rcx
    push rcx
    call yev_w13_list_get
    mov rdi, rax
    call yev_w13_str
    pop rcx
    lea r8, [rcx * 8]
    shl r8, 3
    lea r9, [r14 + r8]
    lea r10, [r14 + 4096]
    lea r10, [r10 + rcx * 8]
    lea r10, [r10 + rcx * 8]
    mov [r10], rax
    mov [r10 + 8], rdx
    mov [r9 + 16], r10
    mov qword ptr [r9 + 24], 1
    inc rcx
    jmp .Lw13_usb_build
.Lw13_usb_call:
    mov rax, 307
    mov rdi, rbx
    mov rsi, r14
    mov rdx, r13
    xor r10d, r10d
    syscall
    cmp rax, -4
    je .Lw13_usb_call
    mov r15, rax
    test rax, rax
    jns .Lw13_usb_free
    call yev_w12_set_err
    mov r15, -1
.Lw13_usb_free:
    mov rdi, r14
    call yev_rt_free
    mov rax, r15
    jmp .Lw13_usb_ret
.Lw13_usb_zero:
    xor eax, eax
    jmp .Lw13_usb_ret
.Lw13_usb_bad2:
    mov qword ptr [rip + yev_w12_last_error], 22
    mov rax, -1
.Lw13_usb_ret:
    add rsp, 48
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
.Lw13_usb_bad:
    mov rax, -1
    ret

# udp_recv_batch: recvmmsg up to count (1..16) datagrams
# of at most max_bytes each, waiting for the first
# (MSG_WAITFORONE) then draining what is available.
# Returns "len:data;len:data;" (binary-safe; std decodes
# to List<String>). "" on error/timeout. The recorded
# peer is the last datagram's sender.
    .globl yev_rt_udp_recv_batch
yev_rt_udp_recv_batch:
    cmp rdi, 0
    jl .Lw13_urb_empty
    cmp rsi, 1
    jl .Lw13_urb_bad
    cmp rsi, 16
    jg .Lw13_urb_bad
    cmp rdx, 1
    jl .Lw13_urb_bad
    cmp rdx, 65536
    jg .Lw13_urb_bad
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 64
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    # alloc: msgs 1024 + iovecs 256 + addrs 512 + data
    mov rax, r12
    imul rax, r13
    lea rdi, [rax + 2048]
    mov [rsp + 40], rdi
    call yev_rt_alloc_zero
    mov r14, rax
    lea r15, [r14 + 2048]
    xor ecx, ecx
.Lw13_urb_build:
    cmp rcx, r12
    jae .Lw13_urb_call
    lea r8, [rcx * 8]
    shl r8, 3
    lea r9, [r14 + r8]
    lea r10, [r14 + 1024]
    lea r10, [r10 + rcx * 8]
    lea r10, [r10 + rcx * 8]
    mov rax, rcx
    imul rax, r13
    lea rax, [r15 + rax]
    mov [r10], rax
    mov [r10 + 8], r13
    lea rax, [r14 + 1280]
    lea rax, [rax + rcx * 8]
    lea rax, [rax + rcx * 8]
    lea rax, [rax + rcx * 8]
    lea rax, [rax + rcx * 8]
    mov [r9], rax
    mov dword ptr [r9 + 8], 28
    mov [r9 + 16], r10
    mov qword ptr [r9 + 24], 1
    inc rcx
    jmp .Lw13_urb_build
.Lw13_urb_call:
    mov rax, 299
    mov rdi, rbx
    mov rsi, r14
    mov rdx, r12
    mov r10, 65536
    xor r8d, r8d
    syscall
    cmp rax, -4
    je .Lw13_urb_call
    test rax, rax
    js .Lw13_urb_err
    mov [rsp + 48], rax
    # record last sender
    dec rax
    lea r8, [rax * 8]
    shl r8, 2
    lea rsi, [r14 + 1280]
    add rsi, r8
    mov rdi, rbx
    call yev_w12_peer_record
    # output buffer: count * (max + 16)
    mov rax, r13
    add rax, 16
    imul rax, r12
    mov rdi, rax
    call yev_rt_alloc_zero
    mov [rsp + 56], rax
    mov r15, rax
    xor ecx, ecx
.Lw13_urb_encode:
    cmp rcx, [rsp + 48]
    jae .Lw13_urb_make
    lea r8, [rcx * 8]
    shl r8, 3
    mov eax, [r14 + r8 + 56]
    mov [rsp + 32], rcx
    mov [rsp + 24], rax
    mov rdi, r15
    mov rsi, rax
    call yev_w12_append_dec
    mov r15, rax
    mov byte ptr [r15], 58
    inc r15
    mov rcx, [rsp + 32]
    mov rax, rcx
    imul rax, r13
    lea rsi, [r14 + 2048]
    add rsi, rax
    mov rdi, r15
    mov rdx, [rsp + 24]
    cmp rdx, r13
    jbe .Lw13_urb_copy
    mov rdx, r13
.Lw13_urb_copy:
    push rcx
    push rdx
    call yev_w12_memcpy
    pop rdx
    pop rcx
    add r15, rdx
    mov byte ptr [r15], 59
    inc r15
    inc rcx
    jmp .Lw13_urb_encode
.Lw13_urb_make:
    mov rdi, [rsp + 56]
    mov rsi, r15
    sub rsi, rdi
    call yev_rt_string_from
    mov r15, rax
    mov rdi, [rsp + 56]
    call yev_rt_free
    mov rdi, r14
    call yev_rt_free
    mov rax, r15
    jmp .Lw13_urb_ret
.Lw13_urb_err:
    call yev_w12_set_err
    mov rdi, r14
    call yev_rt_free
    call yev_w11_empty_string
.Lw13_urb_ret:
    add rsp, 64
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
.Lw13_urb_bad:
    mov qword ptr [rip + yev_w12_last_error], 22
.Lw13_urb_empty:
    jmp yev_w11_empty_string

# ---- closure27-c: Stage 11 runtime tails ----
# NSS dispatch (files/dns/myhostname/mdns + unavailable
# modules with [STATUS=action] semantics), RFC 6724
# getaddrinfo sorting (default label/precedence/scope
# policy, /etc/gai.conf overrides, source-address probe),
# unbound sockets (sock_open/bind/listen/connect, so
# IPV6_V6ONLY and friends are settable pre-bind), batched
# receive with per-datagram senders, and Happy Eyeballs /
# sequential-dial per-attempt error aggregation.
# Shared verbatim by the syscall and libc x86-64 runtimes;
# the self-host compiler embeds the same block (its
# yev_w13_str shim absorbs the String layout difference).

# tok_eq: rdi = ptr, rsi = len, rdx = NUL-terminated
# word -> rax = 1 when equal ignoring ASCII case.
yev_w27_tok_eq:
    xor ecx, ecx
.Lw27_te_loop:
    cmp rcx, rsi
    jae .Lw27_te_end
    movzx eax, byte ptr [rdi + rcx]
    cmp rax, 65
    jb .Lw27_te_a
    cmp rax, 90
    ja .Lw27_te_a
    add rax, 32
.Lw27_te_a:
    movzx r8d, byte ptr [rdx + rcx]
    test r8, r8
    jz .Lw27_te_no
    cmp r8, 65
    jb .Lw27_te_b
    cmp r8, 90
    ja .Lw27_te_b
    add r8, 32
.Lw27_te_b:
    cmp rax, r8
    jne .Lw27_te_no
    inc rcx
    jmp .Lw27_te_loop
.Lw27_te_end:
    cmp byte ptr [rdx + rcx], 0
    jne .Lw27_te_no
    mov rax, 1
    ret
.Lw27_te_no:
    xor eax, eax
    ret

# parse_dec: rdi = ptr, rsi = len -> rax = value or -1.
yev_w27_parse_dec:
    test rsi, rsi
    jz .Lw27_pd_bad
    cmp rsi, 10
    ja .Lw27_pd_bad
    xor eax, eax
    xor ecx, ecx
.Lw27_pd_loop:
    cmp rcx, rsi
    jae .Lw27_pd_done
    movzx edx, byte ptr [rdi + rcx]
    cmp rdx, 48
    jb .Lw27_pd_bad
    cmp rdx, 57
    ja .Lw27_pd_bad
    mov r8, rax
    shl rax, 3
    shl r8, 1
    add rax, r8
    lea rax, [rax + rdx - 48]
    inc rcx
    jmp .Lw27_pd_loop
.Lw27_pd_done:
    ret
.Lw27_pd_bad:
    mov rax, -1
    ret

# ---- connect-error aggregation ----
# Buffer holds "addr port errno;" per failed attempt of
# the most recent dial (Happy Eyeballs, sequential
# tcp_connect_timeout, tcp_connect_start). Reset at the
# start of each dial and by net_clear_error; a successful
# dial keeps the attempts that failed before the winner.
yev_w27_conn_err_reset:
    mov qword ptr [rip + yev_w27_conn_err_len], 0
    ret

# conn_err_record: rdi = entry, rsi = port, rdx = errno.
yev_w27_conn_err_record:
    test rdx, rdx
    jle .Lw27_ce_ret
    push rbx
    push r12
    push r13
    sub rsp, 96
    mov rbx, rsi
    mov r12, rdx
    lea rsi, [rsp + 8]
    xor edx, edx
    call yev_w12_format_entry
    mov r13, rax
    mov rax, [rip + yev_w27_conn_err_len]
    lea rcx, [rax + r13 + 24]
    cmp rcx, 2040
    ja .Lw27_ce_done
    lea rdi, [rip + yev_w27_conn_err_buf]
    add rdi, rax
    lea rsi, [rsp + 8]
    mov rdx, r13
    call yev_w12_memcpy
    mov rax, [rip + yev_w27_conn_err_len]
    add rax, r13
    lea rdi, [rip + yev_w27_conn_err_buf]
    add rdi, rax
    mov byte ptr [rdi], 32
    inc rdi
    mov rsi, rbx
    call yev_w12_append_dec
    mov rdi, rax
    mov byte ptr [rdi], 32
    inc rdi
    mov rsi, r12
    call yev_w12_append_dec
    mov byte ptr [rax], 59
    inc rax
    lea rcx, [rip + yev_w27_conn_err_buf]
    sub rax, rcx
    mov [rip + yev_w27_conn_err_len], rax
.Lw27_ce_done:
    add rsp, 96
    pop r13
    pop r12
    pop rbx
.Lw27_ce_ret:
    ret

    .globl yev_rt_net_connect_errors
yev_rt_net_connect_errors:
    lea rdi, [rip + yev_w27_conn_err_buf]
    mov rsi, [rip + yev_w27_conn_err_len]
    jmp yev_rt_string_from

# ---- RFC 6724 classification ----
# entry_class: rdi = entry, rsi = out (4 qwords:
# precedence, label, scope, usable). Default RFC 6724
# policy table, then /etc/gai.conf overrides (longest
# prefix match per kind; loaded by yev_w27_gai_load).
# Frame: norm rsp+0 (16), out rsp+16 saved in r12.
yev_w27_entry_class:
    push rbx
    push r12
    sub rsp, 40
    mov rbx, rdi
    mov r12, rsi
    mov qword ptr [r12], 40
    mov qword ptr [r12 + 8], 1
    mov qword ptr [r12 + 16], 14
    mov qword ptr [r12 + 24], 1
    # normalized address into rsp
    mov rdi, rsp
    mov rsi, 16
    call yev_w12_memzero
    cmp qword ptr [rbx], 2
    je .Lw27_ec_v4
    lea rdi, [rsp]
    lea rsi, [rbx + 8]
    mov rdx, 16
    call yev_w12_memcpy
    # IPv6 defaults by prefix
    movzx eax, byte ptr [rsp]
    movzx ecx, byte ptr [rsp + 1]
    # unspecified :: and loopback ::1
    xor edx, edx
    xor r8d, r8d
.Lw27_ec_zero_scan:
    cmp r8, 15
    jae .Lw27_ec_zero_done
    cmp byte ptr [rsp + r8], 0
    jne .Lw27_ec_not_zeroish
    inc r8
    jmp .Lw27_ec_zero_scan
.Lw27_ec_zero_done:
    cmp byte ptr [rsp + 15], 0
    je .Lw27_ec_unspec
    cmp byte ptr [rsp + 15], 1
    je .Lw27_ec_loop6
    jmp .Lw27_ec_compat
.Lw27_ec_unspec:
    mov qword ptr [r12], 1
    mov qword ptr [r12 + 8], 3
    mov qword ptr [r12 + 16], 1
    mov qword ptr [r12 + 24], 0
    jmp .Lw27_ec_gai
.Lw27_ec_loop6:
    mov qword ptr [r12], 50
    mov qword ptr [r12 + 8], 0
    mov qword ptr [r12 + 16], 1
    jmp .Lw27_ec_gai
.Lw27_ec_compat:
    # ::/96 (first 12 bytes zero) IPv4-compatible
    xor r8d, r8d
.Lw27_ec_compat_scan:
    cmp r8, 12
    jae .Lw27_ec_compat_yes
    cmp byte ptr [rsp + r8], 0
    jne .Lw27_ec_not_zeroish
    inc r8
    jmp .Lw27_ec_compat_scan
.Lw27_ec_compat_yes:
    cmp byte ptr [rsp + 10], 255
    jne .Lw27_ec_compat_plain
    cmp byte ptr [rsp + 11], 255
    je .Lw27_ec_mapped
.Lw27_ec_compat_plain:
    mov qword ptr [r12], 1
    mov qword ptr [r12 + 8], 3
    jmp .Lw27_ec_gai
.Lw27_ec_mapped:
    mov qword ptr [r12], 35
    mov qword ptr [r12 + 8], 4
    cmp byte ptr [rsp + 12], 127
    je .Lw27_ec_mapped_link
    cmp byte ptr [rsp + 12], 169
    jne .Lw27_ec_gai
    cmp byte ptr [rsp + 13], 254
    jne .Lw27_ec_gai
.Lw27_ec_mapped_link:
    mov qword ptr [r12 + 16], 2
    jmp .Lw27_ec_gai
.Lw27_ec_not_zeroish:
    movzx eax, byte ptr [rsp]
    movzx ecx, byte ptr [rsp + 1]
    cmp rax, 255
    je .Lw27_ec_mcast
    cmp rax, 32
    jne .Lw27_ec_not_2002
    cmp rcx, 2
    jne .Lw27_ec_not_2002
    mov qword ptr [r12], 30
    mov qword ptr [r12 + 8], 2
    jmp .Lw27_ec_gai
.Lw27_ec_not_2002:
    cmp rax, 32
    jne .Lw27_ec_not_teredo
    cmp rcx, 1
    jne .Lw27_ec_not_teredo
    cmp byte ptr [rsp + 2], 0
    jne .Lw27_ec_not_teredo
    cmp byte ptr [rsp + 3], 0
    jne .Lw27_ec_not_teredo
    mov qword ptr [r12], 5
    mov qword ptr [r12 + 8], 7
    jmp .Lw27_ec_gai
.Lw27_ec_not_teredo:
    mov rdx, rax
    and rdx, 254
    cmp rdx, 252
    jne .Lw27_ec_not_ula
    mov qword ptr [r12], 3
    mov qword ptr [r12 + 8], 6
    jmp .Lw27_ec_gai
.Lw27_ec_not_ula:
    cmp rax, 254
    jne .Lw27_ec_gai
    mov rdx, rcx
    and rdx, 192
    cmp rdx, 128
    je .Lw27_ec_link6
    cmp rdx, 192
    jne .Lw27_ec_gai
    mov qword ptr [r12], 1
    mov qword ptr [r12 + 8], 5
    mov qword ptr [r12 + 16], 5
    jmp .Lw27_ec_gai
.Lw27_ec_link6:
    mov qword ptr [r12 + 16], 2
    jmp .Lw27_ec_gai
.Lw27_ec_mcast:
    mov rax, rcx
    and rax, 15
    mov [r12 + 16], rax
    jmp .Lw27_ec_gai
.Lw27_ec_v4:
    mov byte ptr [rsp + 10], 255
    mov byte ptr [rsp + 11], 255
    lea rdi, [rsp + 12]
    lea rsi, [rbx + 8]
    mov rdx, 4
    call yev_w12_memcpy
    mov qword ptr [r12], 35
    mov qword ptr [r12 + 8], 4
    cmp byte ptr [rsp + 12], 0
    jne .Lw27_ec_v4_scope
    cmp byte ptr [rsp + 13], 0
    jne .Lw27_ec_v4_scope
    cmp byte ptr [rsp + 14], 0
    jne .Lw27_ec_v4_scope
    cmp byte ptr [rsp + 15], 0
    jne .Lw27_ec_v4_scope
    mov qword ptr [r12 + 24], 0
    mov qword ptr [r12 + 16], 1
    jmp .Lw27_ec_gai
.Lw27_ec_v4_scope:
    cmp byte ptr [rsp + 12], 127
    je .Lw27_ec_v4_link
    cmp byte ptr [rsp + 12], 169
    jne .Lw27_ec_gai
    cmp byte ptr [rsp + 13], 254
    jne .Lw27_ec_gai
.Lw27_ec_v4_link:
    mov qword ptr [r12 + 16], 2
.Lw27_ec_gai:
    # gai.conf overrides: for each kind, longest matching
    # prefix wins. Rule stride 64: +0 kind (0 label,
    # 1 precedence, 2 scopev4), +8 plen, +16 value,
    # +24 normalized prefix (16 bytes).
    xor r8d, r8d
    mov qword ptr [rsp + 16], -1
    mov qword ptr [rsp + 24], -1
    mov qword ptr [rsp + 32], -1
.Lw27_ec_rule:
    cmp r8, [rip + yev_w27_gai_count]
    jae .Lw27_ec_done
    lea r9, [r8 * 8]
    shl r9, 3
    lea r10, [rip + yev_w27_gai_rules]
    add r10, r9
    # scopev4 applies only to v4 / mapped destinations
    cmp qword ptr [r10], 2
    jne .Lw27_ec_rule_match
    cmp qword ptr [rbx], 2
    je .Lw27_ec_rule_match
    mov rdi, rbx
    push r8
    push r10
    call yev_w12_is_mapped
    pop r10
    pop r8
    test rax, rax
    jz .Lw27_ec_rule_next
.Lw27_ec_rule_match:
    mov rcx, [r10 + 8]
    xor edx, edx
.Lw27_ec_bit:
    cmp rdx, rcx
    jae .Lw27_ec_matched
    mov rax, rdx
    shr rax, 3
    movzx eax, byte ptr [rsp + rax]
    mov r11, rdx
    and r11, 7
    push rcx
    mov rcx, r11
    mov rsi, 128
    shr rsi, cl
    pop rcx
    and rax, rsi
    mov r11, rdx
    shr r11, 3
    movzx edi, byte ptr [r10 + r11 + 24]
    push rcx
    mov rcx, rdx
    and rcx, 7
    mov rsi, 128
    shr rsi, cl
    pop rcx
    and rdi, rsi
    cmp rax, rdi
    jne .Lw27_ec_rule_next
    inc rdx
    jmp .Lw27_ec_bit
.Lw27_ec_matched:
    mov rax, [r10]
    cmp rax, 0
    je .Lw27_ec_apply_label
    cmp rax, 1
    je .Lw27_ec_apply_prec
    cmp rcx, [rsp + 32]
    jl .Lw27_ec_rule_next
    mov [rsp + 32], rcx
    mov rax, [r10 + 16]
    mov [r12 + 16], rax
    jmp .Lw27_ec_rule_next
.Lw27_ec_apply_label:
    cmp rcx, [rsp + 16]
    jl .Lw27_ec_rule_next
    mov [rsp + 16], rcx
    mov rax, [r10 + 16]
    mov [r12 + 8], rax
    jmp .Lw27_ec_rule_next
.Lw27_ec_apply_prec:
    cmp rcx, [rsp + 24]
    jl .Lw27_ec_rule_next
    mov [rsp + 24], rcx
    mov rax, [r10 + 16]
    mov [r12], rax
.Lw27_ec_rule_next:
    inc r8
    jmp .Lw27_ec_rule
.Lw27_ec_done:
    add rsp, 40
    pop r12
    pop rbx
    ret

# next_tok: rdi = buf, rsi = len, rdx = pos ptr,
# rcx = out tok ptr, r8 = out tok len -> rax = 1/0.
# Skips whitespace and #-to-end-of-line comments.
yev_w27_next_tok:
    mov r9, [rdx]
.Lw27_nt_skip:
    cmp r9, rsi
    jae .Lw27_nt_none
    movzx eax, byte ptr [rdi + r9]
    cmp rax, 35
    je .Lw27_nt_comment
    cmp rax, 32
    je .Lw27_nt_ws
    cmp rax, 9
    je .Lw27_nt_ws
    cmp rax, 10
    je .Lw27_nt_ws
    cmp rax, 13
    je .Lw27_nt_ws
    jmp .Lw27_nt_start
.Lw27_nt_ws:
    inc r9
    jmp .Lw27_nt_skip
.Lw27_nt_comment:
    cmp r9, rsi
    jae .Lw27_nt_none
    cmp byte ptr [rdi + r9], 10
    je .Lw27_nt_skip
    inc r9
    jmp .Lw27_nt_comment
.Lw27_nt_start:
    lea rax, [rdi + r9]
    mov [rcx], rax
    xor r10d, r10d
.Lw27_nt_scan:
    cmp r9, rsi
    jae .Lw27_nt_done
    movzx eax, byte ptr [rdi + r9]
    cmp rax, 32
    je .Lw27_nt_done
    cmp rax, 9
    je .Lw27_nt_done
    cmp rax, 10
    je .Lw27_nt_done
    cmp rax, 13
    je .Lw27_nt_done
    cmp rax, 35
    je .Lw27_nt_done
    inc r9
    inc r10
    jmp .Lw27_nt_scan
.Lw27_nt_done:
    mov [rdx], r9
    mov [r8], r10
    mov rax, 1
    ret
.Lw27_nt_none:
    mov [rdx], r9
    xor eax, eax
    ret

# parse_dec_signed: like parse_dec, optional leading '-'.
yev_w27_parse_dec_signed:
    test rsi, rsi
    jz .Lw27_pds_bad
    cmp byte ptr [rdi], 45
    jne yev_w27_parse_dec
    inc rdi
    dec rsi
    call yev_w27_parse_dec
    cmp rax, -1
    je .Lw27_pds_bad
    neg rax
    ret
.Lw27_pds_bad:
    mov rax, -1
    ret

# gai_load: (re)read /etc/gai.conf label/precedence/
# scopev4 rules into yev_w27_gai_rules. Unknown keywords
# (reload, ...) are skipped token-wise. Frame: file len
# rsp+0, pos rsp+8, tok rsp+16/24, prefix rsp+32/40,
# value rsp+48/56, kind rsp+64, entry rsp+72 (32).
yev_w27_gai_load:
    push rbx
    push r12
    sub rsp, 120
    mov qword ptr [rip + yev_w27_gai_count], 0
    lea rdi, [rip + .Lw27_path_gai]
    lea rsi, [rsp]
    call yev_w12_read_small_file
    test rax, rax
    jz .Lw27_gl_done
    mov rbx, rax
    mov r12, [rsp]
    mov qword ptr [rsp + 8], 0
.Lw27_gl_loop:
    cmp qword ptr [rip + yev_w27_gai_count], 32
    jae .Lw27_gl_finish
    mov rdi, rbx
    mov rsi, r12
    lea rdx, [rsp + 8]
    lea rcx, [rsp + 16]
    lea r8, [rsp + 24]
    call yev_w27_next_tok
    test rax, rax
    jz .Lw27_gl_finish
    mov rdi, [rsp + 16]
    mov rsi, [rsp + 24]
    lea rdx, [rip + .Lw27_kw_label]
    call yev_w27_tok_eq
    test rax, rax
    jnz .Lw27_gl_kind0
    mov rdi, [rsp + 16]
    mov rsi, [rsp + 24]
    lea rdx, [rip + .Lw27_kw_prec]
    call yev_w27_tok_eq
    test rax, rax
    jnz .Lw27_gl_kind1
    mov rdi, [rsp + 16]
    mov rsi, [rsp + 24]
    lea rdx, [rip + .Lw27_kw_scopev4]
    call yev_w27_tok_eq
    test rax, rax
    jz .Lw27_gl_loop
    mov qword ptr [rsp + 64], 2
    jmp .Lw27_gl_args
.Lw27_gl_kind0:
    mov qword ptr [rsp + 64], 0
    jmp .Lw27_gl_args
.Lw27_gl_kind1:
    mov qword ptr [rsp + 64], 1
.Lw27_gl_args:
    mov rdi, rbx
    mov rsi, r12
    lea rdx, [rsp + 8]
    lea rcx, [rsp + 32]
    lea r8, [rsp + 40]
    call yev_w27_next_tok
    test rax, rax
    jz .Lw27_gl_finish
    mov rdi, rbx
    mov rsi, r12
    lea rdx, [rsp + 8]
    lea rcx, [rsp + 48]
    lea r8, [rsp + 56]
    call yev_w27_next_tok
    test rax, rax
    jz .Lw27_gl_finish
    # split prefix token at '/'
    mov rcx, [rsp + 32]
    xor edx, edx
.Lw27_gl_slash:
    cmp rdx, [rsp + 40]
    jae .Lw27_gl_loop
    cmp byte ptr [rcx + rdx], 47
    je .Lw27_gl_have_slash
    inc rdx
    jmp .Lw27_gl_slash
.Lw27_gl_have_slash:
    mov [rsp + 104], rdx
    mov rdi, rcx
    mov rsi, rdx
    lea rdx, [rsp + 72]
    call yev_w12_parse_ip
    test rax, rax
    jz .Lw27_gl_loop
    mov rdi, [rsp + 32]
    add rdi, [rsp + 104]
    inc rdi
    mov rsi, [rsp + 40]
    sub rsi, [rsp + 104]
    dec rsi
    call yev_w27_parse_dec
    cmp rax, -1
    je .Lw27_gl_loop
    cmp rax, 128
    ja .Lw27_gl_loop
    mov [rsp + 112], rax
    mov rdi, [rsp + 48]
    mov rsi, [rsp + 56]
    call yev_w27_parse_dec_signed
    cmp rax, -1
    je .Lw27_gl_value_check
    jmp .Lw27_gl_store
.Lw27_gl_value_check:
    # -1 is also a legitimate value; accept it.
    mov rax, -1
.Lw27_gl_store:
    mov rcx, [rip + yev_w27_gai_count]
    lea r8, [rcx * 8]
    shl r8, 3
    lea r9, [rip + yev_w27_gai_rules]
    add r9, r8
    mov rcx, [rsp + 64]
    mov [r9], rcx
    mov rcx, [rsp + 112]
    mov [r9 + 8], rcx
    mov [r9 + 16], rax
    lea rdi, [r9 + 24]
    mov rsi, 16
    push r9
    call yev_w12_memzero
    pop r9
    cmp qword ptr [rsp + 72], 2
    je .Lw27_gl_store_v4
    lea rdi, [r9 + 24]
    lea rsi, [rsp + 80]
    mov rdx, 16
    call yev_w12_memcpy
    jmp .Lw27_gl_stored
.Lw27_gl_store_v4:
    mov byte ptr [r9 + 34], 255
    mov byte ptr [r9 + 35], 255
    lea rdi, [r9 + 36]
    lea rsi, [rsp + 80]
    mov rdx, 4
    call yev_w12_memcpy
    # IPv4 prefix length counts from the mapped base.
    cmp qword ptr [r9 + 8], 32
    ja .Lw27_gl_stored
    add qword ptr [r9 + 8], 96
.Lw27_gl_stored:
    inc qword ptr [rip + yev_w27_gai_count]
    jmp .Lw27_gl_loop
.Lw27_gl_finish:
    mov rdi, rbx
    call yev_rt_free
.Lw27_gl_done:
    add rsp, 120
    pop r12
    pop rbx
    ret

# source_for: rdi = destination entry, rsi = out entry
# -> rax = 1 when a UDP connect probe yields a usable
# source address (no packet is sent), else 0.
yev_w27_source_for:
    push rbx
    push r12
    push r13
    sub rsp, 48
    mov rbx, rdi
    mov r12, rsi
    mov rax, 41
    mov rdi, [rbx]
    mov rsi, 2
    xor edx, edx
    syscall
    test rax, rax
    js .Lw27_sf_no
    mov r13, rax
    mov rdi, rbx
    mov rsi, 9
    mov rdx, rsp
    call yev_w12_sockaddr
    mov rdx, rax
    mov rax, 42
    mov rdi, r13
    mov rsi, rsp
    syscall
    test rax, rax
    jnz .Lw27_sf_close_no
    mov rdi, r13
    mov rsi, 51
    mov rdx, r12
    call yev_w12_peer_local
    mov rbx, rax
    mov rax, 3
    mov rdi, r13
    syscall
    test rbx, rbx
    jz .Lw27_sf_no
    # unspecified source is not usable for matching
    xor ecx, ecx
.Lw27_sf_scan:
    cmp rcx, 16
    jae .Lw27_sf_no
    cmp byte ptr [r12 + rcx + 8], 0
    jne .Lw27_sf_yes
    inc rcx
    jmp .Lw27_sf_scan
.Lw27_sf_yes:
    mov rax, 1
    jmp .Lw27_sf_ret
.Lw27_sf_close_no:
    mov rax, 3
    mov rdi, r13
    syscall
.Lw27_sf_no:
    xor eax, eax
.Lw27_sf_ret:
    add rsp, 48
    pop r13
    pop r12
    pop rbx
    ret

# common_prefix: rdi = entry A, rsi = entry B -> rax =
# matching leading bits of the normalized addresses.
yev_w27_common_prefix:
    push rbx
    push r12
    sub rsp, 40
    mov rbx, rdi
    mov r12, rsi
    mov rdi, rsp
    mov rsi, 32
    call yev_w12_memzero
    cmp qword ptr [rbx], 2
    je .Lw27_cp_a_v4
    lea rdi, [rsp]
    lea rsi, [rbx + 8]
    mov rdx, 16
    call yev_w12_memcpy
    jmp .Lw27_cp_b
.Lw27_cp_a_v4:
    mov byte ptr [rsp + 10], 255
    mov byte ptr [rsp + 11], 255
    lea rdi, [rsp + 12]
    lea rsi, [rbx + 8]
    mov rdx, 4
    call yev_w12_memcpy
.Lw27_cp_b:
    cmp qword ptr [r12], 2
    je .Lw27_cp_b_v4
    lea rdi, [rsp + 16]
    lea rsi, [r12 + 8]
    mov rdx, 16
    call yev_w12_memcpy
    jmp .Lw27_cp_count
.Lw27_cp_b_v4:
    mov byte ptr [rsp + 26], 255
    mov byte ptr [rsp + 27], 255
    lea rdi, [rsp + 28]
    lea rsi, [r12 + 8]
    mov rdx, 4
    call yev_w12_memcpy
.Lw27_cp_count:
    xor eax, eax
.Lw27_cp_loop:
    cmp rax, 128
    jae .Lw27_cp_done
    mov rcx, rax
    shr rcx, 3
    movzx edx, byte ptr [rsp + rcx]
    movzx r8d, byte ptr [rsp + rcx + 16]
    mov rcx, rax
    and rcx, 7
    mov r9, 128
    shr r9, cl
    and rdx, r9
    and r8, r9
    cmp rdx, r8
    jne .Lw27_cp_done
    inc rax
    jmp .Lw27_cp_loop
.Lw27_cp_done:
    add rsp, 40
    pop r12
    pop rbx
    ret

# key_cmp: rdi = key A, rsi = key B -> rax = -1 when A
# sorts before B, 1 when after. Key qwords: +0 prec,
# +8 label, +16 scope, +24 usable, +32 scope-match,
# +40 label-match, +48 common-prefix, +56 original index.
# RFC 6724 destination rules in order (deprecated/home
# address flags are not exposed by the entry list).
yev_w27_key_cmp:
    mov rax, [rdi + 24]
    cmp rax, [rsi + 24]
    ja .Lw27_kc_before
    jb .Lw27_kc_after
    mov rax, [rdi + 32]
    cmp rax, [rsi + 32]
    ja .Lw27_kc_before
    jb .Lw27_kc_after
    mov rax, [rdi + 40]
    cmp rax, [rsi + 40]
    ja .Lw27_kc_before
    jb .Lw27_kc_after
    mov rax, [rdi]
    cmp rax, [rsi]
    jg .Lw27_kc_before
    jl .Lw27_kc_after
    mov rax, [rdi + 16]
    cmp rax, [rsi + 16]
    jl .Lw27_kc_before
    jg .Lw27_kc_after
    mov rax, [rdi + 48]
    cmp rax, [rsi + 48]
    ja .Lw27_kc_before
    jb .Lw27_kc_after
    mov rax, [rdi + 56]
    cmp rax, [rsi + 56]
    jb .Lw27_kc_before
.Lw27_kc_after:
    mov rax, 1
    ret
.Lw27_kc_before:
    mov rax, -1
    ret

# sort_entries: rdi = list, rsi = count (<= 64). Stable
# insertion sort by RFC 6724 keys with a source probe
# per destination. Frame: class rsp+0 (32), src class
# rsp+32 (32), src entry rsp+64 (32), tmp entry rsp+96,
# tmp key rsp+128 (64).
yev_w27_sort_entries:
    cmp rsi, 2
    jb .Lw27_se_ret0
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 208
    mov rbx, rdi
    mov r12, rsi
    call yev_w27_gai_load
    mov rax, r12
    shl rax, 6
    mov rdi, rax
    call yev_rt_alloc_zero
    mov r13, rax
    xor r14d, r14d
.Lw27_se_key_loop:
    cmp r14, r12
    jae .Lw27_se_sort_init
    lea r8, [r14 * 4]
    shl r8, 3
    lea r15, [rbx + r8]
    mov rdi, r15
    mov rsi, rsp
    call yev_w27_entry_class
    lea r9, [r14 * 8]
    shl r9, 3
    lea r10, [r13 + r9]
    mov rax, [rsp]
    mov [r10], rax
    mov rax, [rsp + 8]
    mov [r10 + 8], rax
    mov rax, [rsp + 16]
    mov [r10 + 16], rax
    mov rax, [rsp + 24]
    mov [r10 + 24], rax
    mov [r10 + 56], r14
    mov rdi, r15
    lea rsi, [rsp + 64]
    call yev_w27_source_for
    test rax, rax
    jz .Lw27_se_key_next
    lea rdi, [rsp + 64]
    lea rsi, [rsp + 32]
    call yev_w27_entry_class
    lea r9, [r14 * 8]
    shl r9, 3
    lea r10, [r13 + r9]
    mov rax, [rsp + 48]
    cmp rax, [r10 + 16]
    jne .Lw27_se_label_match
    mov qword ptr [r10 + 32], 1
.Lw27_se_label_match:
    mov rax, [rsp + 40]
    cmp rax, [r10 + 8]
    jne .Lw27_se_common
    mov qword ptr [r10 + 40], 1
.Lw27_se_common:
    mov rdi, r15
    lea rsi, [rsp + 64]
    call yev_w27_common_prefix
    lea r9, [r14 * 8]
    shl r9, 3
    mov [r13 + r9 + 48], rax
.Lw27_se_key_next:
    inc r14
    jmp .Lw27_se_key_loop
.Lw27_se_sort_init:
    mov r14, 1
.Lw27_se_outer:
    cmp r14, r12
    jae .Lw27_se_done
    lea r8, [r14 * 4]
    shl r8, 3
    lea rdi, [rsp + 96]
    lea rsi, [rbx + r8]
    mov rdx, 32
    call yev_w12_memcpy
    lea r9, [r14 * 8]
    shl r9, 3
    lea rdi, [rsp + 128]
    lea rsi, [r13 + r9]
    mov rdx, 64
    call yev_w12_memcpy
    mov r15, r14
.Lw27_se_inner:
    test r15, r15
    jz .Lw27_se_place
    lea rax, [r15 - 1]
    lea r9, [rax * 8]
    shl r9, 3
    lea rdi, [rsp + 128]
    lea rsi, [r13 + r9]
    call yev_w27_key_cmp
    cmp rax, -1
    jne .Lw27_se_place
    # shift entry/key at r15-1 up to r15
    lea rax, [r15 - 1]
    lea r8, [rax * 4]
    shl r8, 3
    lea rdi, [rbx + r8 + 32]
    lea rsi, [rbx + r8]
    mov rdx, 32
    call yev_w12_memcpy
    lea rax, [r15 - 1]
    lea r9, [rax * 8]
    shl r9, 3
    lea rdi, [r13 + r9 + 64]
    lea rsi, [r13 + r9]
    mov rdx, 64
    call yev_w12_memcpy
    dec r15
    jmp .Lw27_se_inner
.Lw27_se_place:
    lea r8, [r15 * 4]
    shl r8, 3
    lea rdi, [rbx + r8]
    lea rsi, [rsp + 96]
    mov rdx, 32
    call yev_w12_memcpy
    lea r9, [r15 * 8]
    shl r9, 3
    lea rdi, [r13 + r9]
    lea rsi, [rsp + 128]
    mov rdx, 64
    call yev_w12_memcpy
    inc r14
    jmp .Lw27_se_outer
.Lw27_se_done:
    mov rdi, r13
    call yev_rt_free
    add rsp, 208
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
.Lw27_se_ret0:
    ret

# net_sort_addresses: space-separated IP literals ->
# the same literals in getaddrinfo (RFC 6724) order.
# "" when any token is not an IP literal or > 64 tokens.
# Frame: list rsp+0 (64*32), out rsp+2048 (4096).
    .globl yev_rt_net_sort_addresses
yev_rt_net_sort_addresses:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 6184
    call yev_w13_str
    mov rbx, rax
    mov r12, rdx
    xor r13d, r13d
    xor ecx, ecx
.Lw27_sa_tok:
    cmp rcx, r12
    jae .Lw27_sa_sort
    cmp byte ptr [rbx + rcx], 32
    je .Lw27_sa_ws
    cmp byte ptr [rbx + rcx], 9
    jne .Lw27_sa_start
.Lw27_sa_ws:
    inc rcx
    jmp .Lw27_sa_tok
.Lw27_sa_start:
    cmp r13, 64
    jae .Lw27_sa_bad
    mov r8, rcx
.Lw27_sa_scan:
    cmp rcx, r12
    jae .Lw27_sa_have
    cmp byte ptr [rbx + rcx], 32
    je .Lw27_sa_have
    cmp byte ptr [rbx + rcx], 9
    je .Lw27_sa_have
    inc rcx
    jmp .Lw27_sa_scan
.Lw27_sa_have:
    lea rdi, [rbx + r8]
    mov rsi, rcx
    sub rsi, r8
    lea rdx, [r13 * 4]
    shl rdx, 3
    add rdx, rsp
    push rcx
    call yev_w12_parse_ip
    pop rcx
    test rax, rax
    jz .Lw27_sa_bad
    inc r13
    jmp .Lw27_sa_tok
.Lw27_sa_sort:
    mov rdi, rsp
    mov rsi, r13
    call yev_w27_sort_entries
    lea r14, [rsp + 2048]
    mov r15, r14
    xor ecx, ecx
.Lw27_sa_fmt:
    cmp rcx, r13
    jae .Lw27_sa_make
    test rcx, rcx
    jz .Lw27_sa_fmt_one
    mov byte ptr [r15], 32
    inc r15
.Lw27_sa_fmt_one:
    lea r8, [rcx * 4]
    shl r8, 3
    lea rdi, [rsp + r8]
    mov rsi, r15
    xor edx, edx
    push rcx
    call yev_w12_format_entry
    pop rcx
    add r15, rax
    inc rcx
    jmp .Lw27_sa_fmt
.Lw27_sa_make:
    mov rdi, r14
    mov rsi, r15
    sub rsi, r14
    call yev_rt_string_from
    jmp .Lw27_sa_ret
.Lw27_sa_bad:
    mov qword ptr [rip + yev_w12_last_error], 22
    call yev_w11_empty_string
.Lw27_sa_ret:
    add rsp, 6184
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# ---- NSS ----
# nss_config: rdi = out buf (1024) -> rax = length of
# the normalized hosts: line from /etc/nsswitch.conf
# (modules and [STATUS=action] criteria, single spaces),
# or the glibc default when the file/line is absent.
yev_w27_nss_config:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 40
    mov rbx, rdi
    mov rsi, 1024
    call yev_w12_memzero
    lea rdi, [rip + .Lw27_path_nsswitch]
    lea rsi, [rsp]
    call yev_w12_read_small_file
    test rax, rax
    jz .Lw27_nc_default
    mov r12, rax
    mov r13, [rsp]
    xor r14d, r14d
.Lw27_nc_line:
    cmp r14, r13
    jae .Lw27_nc_notfound
    # skip leading whitespace on the line
    mov rcx, r14
.Lw27_nc_lead:
    cmp rcx, r13
    jae .Lw27_nc_notfound
    movzx eax, byte ptr [r12 + rcx]
    cmp rax, 32
    je .Lw27_nc_lead_next
    cmp rax, 9
    je .Lw27_nc_lead_next
    jmp .Lw27_nc_word
.Lw27_nc_lead_next:
    inc rcx
    jmp .Lw27_nc_lead
.Lw27_nc_word:
    cmp rax, 10
    je .Lw27_nc_next_line
    cmp rax, 35
    je .Lw27_nc_skip_line
    lea rdi, [r12 + rcx]
    mov r8, rcx
.Lw27_nc_word_scan:
    cmp rcx, r13
    jae .Lw27_nc_word_done
    movzx eax, byte ptr [r12 + rcx]
    cmp rax, 32
    je .Lw27_nc_word_done
    cmp rax, 9
    je .Lw27_nc_word_done
    cmp rax, 58
    je .Lw27_nc_word_done
    cmp rax, 10
    je .Lw27_nc_word_done
    inc rcx
    jmp .Lw27_nc_word_scan
.Lw27_nc_word_done:
    mov rsi, rcx
    sub rsi, r8
    lea rdx, [rip + .Lw27_kw_hosts]
    push rcx
    call yev_w27_tok_eq
    pop rcx
    test rax, rax
    jz .Lw27_nc_skip_line_from
    # expect optional ws then ':'
.Lw27_nc_colon_ws:
    cmp rcx, r13
    jae .Lw27_nc_notfound
    movzx eax, byte ptr [r12 + rcx]
    cmp rax, 32
    je .Lw27_nc_colon_next
    cmp rax, 9
    je .Lw27_nc_colon_next
    jmp .Lw27_nc_colon
.Lw27_nc_colon_next:
    inc rcx
    jmp .Lw27_nc_colon_ws
.Lw27_nc_colon:
    cmp rax, 58
    jne .Lw27_nc_skip_line_from
    inc rcx
    # copy rest of line, collapsing whitespace, to out
    xor r15d, r15d
    xor r8d, r8d
.Lw27_nc_copy:
    cmp rcx, r13
    jae .Lw27_nc_copied
    movzx eax, byte ptr [r12 + rcx]
    cmp rax, 10
    je .Lw27_nc_copied
    cmp rax, 35
    je .Lw27_nc_copied
    cmp rax, 32
    je .Lw27_nc_copy_ws
    cmp rax, 9
    je .Lw27_nc_copy_ws
    cmp rax, 13
    je .Lw27_nc_copy_ws
    test r8, r8
    jz .Lw27_nc_copy_char
    test r15, r15
    jz .Lw27_nc_copy_char
    cmp r15, 1022
    jae .Lw27_nc_copied
    mov byte ptr [rbx + r15], 32
    inc r15
.Lw27_nc_copy_char:
    xor r8d, r8d
    cmp r15, 1023
    jae .Lw27_nc_copied
    mov [rbx + r15], al
    inc r15
    inc rcx
    jmp .Lw27_nc_copy
.Lw27_nc_copy_ws:
    mov r8, 1
    inc rcx
    jmp .Lw27_nc_copy
.Lw27_nc_copied:
    test r15, r15
    jz .Lw27_nc_notfound
    mov rdi, r12
    push r15
    call yev_rt_free
    pop rax
    jmp .Lw27_nc_ret
.Lw27_nc_skip_line_from:
    mov r14, rcx
.Lw27_nc_skip_line:
    cmp r14, r13
    jae .Lw27_nc_notfound
    cmp byte ptr [r12 + r14], 10
    je .Lw27_nc_next_line
    inc r14
    jmp .Lw27_nc_skip_line
.Lw27_nc_next_line:
    inc r14
    jmp .Lw27_nc_line
.Lw27_nc_notfound:
    mov rdi, r12
    call yev_rt_free
.Lw27_nc_default:
    lea rsi, [rip + .Lw27_nss_default]
    xor ecx, ecx
.Lw27_nc_default_copy:
    movzx eax, byte ptr [rsi + rcx]
    test rax, rax
    jz .Lw27_nc_default_done
    mov [rbx + rcx], al
    inc rcx
    jmp .Lw27_nc_default_copy
.Lw27_nc_default_done:
    mov rax, rcx
.Lw27_nc_ret:
    add rsp, 40
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_net_nss_hosts
yev_rt_net_nss_hosts:
    sub rsp, 1048
    lea rdi, [rsp + 8]
    call yev_w27_nss_config
    lea rdi, [rsp + 8]
    mov rsi, rax
    call yev_rt_string_from
    add rsp, 1048
    ret

# myhostname: rdi = name ptr, rsi = len, rdx = list,
# rcx = want -> rax = count. The local hostname (and
# localhost) resolves to loopback, as nss-myhostname.
yev_w27_myhostname:
    push rbx
    push r12
    push r13
    push r14
    sub rsp, 456
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov rax, 63
    lea rdi, [rsp + 40]
    syscall
    test rax, rax
    jnz .Lw27_mh_none
    lea r8, [rsp + 105]
    xor ecx, ecx
.Lw27_mh_len:
    cmp byte ptr [r8 + rcx], 0
    je .Lw27_mh_compare
    inc rcx
    cmp rcx, 64
    jb .Lw27_mh_len
.Lw27_mh_compare:
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r8
    push rcx
    push r8
    call yev_w12_name_eq_ci
    pop r8
    pop rcx
    test rax, rax
    jnz .Lw27_mh_match
    # first label of the hostname
    xor edx, edx
.Lw27_mh_label:
    cmp rdx, rcx
    jae .Lw27_mh_none
    cmp byte ptr [r8 + rdx], 46
    je .Lw27_mh_label_cmp
    inc rdx
    jmp .Lw27_mh_label
.Lw27_mh_label_cmp:
    mov rdi, rbx
    mov rsi, r12
    mov rcx, rdx
    mov rdx, r8
    call yev_w12_name_eq_ci
    test rax, rax
    jz .Lw27_mh_none
.Lw27_mh_match:
    xor eax, eax
    push rax
    cmp r14, 2
    je .Lw27_mh_v4
    lea rdi, [rsp + 8]
    mov rsi, 32
    call yev_w12_memzero
    mov qword ptr [rsp + 8], 10
    mov byte ptr [rsp + 31], 1
    mov rdi, r13
    xor esi, esi
    lea rdx, [rsp + 8]
    mov rcx, r14
    call yev_w12_add_entry
    mov [rsp], rax
    cmp r14, 10
    je .Lw27_mh_done_pop
.Lw27_mh_v4:
    lea rdi, [rsp + 8]
    mov rsi, 32
    call yev_w12_memzero
    mov qword ptr [rsp + 8], 2
    mov byte ptr [rsp + 16], 127
    mov byte ptr [rsp + 19], 1
    mov rdi, r13
    mov rsi, [rsp]
    lea rdx, [rsp + 8]
    mov rcx, r14
    call yev_w12_add_entry
    mov [rsp], rax
.Lw27_mh_done_pop:
    pop rax
    jmp .Lw27_mh_ret
.Lw27_mh_none:
    xor eax, eax
.Lw27_mh_ret:
    add rsp, 456
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# mdns_resolve: rdi = name ptr, rsi = len, rdx = list,
# rcx = want, r8 = mode (0 both, 4, 6) -> rax = count,
# rdx = NSS status (0 success, 1 notfound, 2 unavail).
# One-shot mDNS (RFC 6762) query to 224.0.0.251 /
# ff02::fb port 5353 with the QU bit, collecting A/AAAA
# answers (and additionals) naming the query.
# Frame: query rsp+0 (512), resp rsp+512 (2048),
# dest rsp+2560, entry rsp+2592, namebuf rsp+2624,
# slots rsp+2880 count, +2888 pass, +2896 fd, +2904
# qlen, +2912 resp len, +2920 questions, +2928
# records, +2936 got-response, +2944 timeval,
# +2960 family, +2968 recv count, +2976 offset,
# +2984 record type, +2992 rdlen, +3000 name len.
yev_w27_mdns_resolve:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 3072
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov r15, r8
    mov qword ptr [rsp + 2880], 0
    mov qword ptr [rsp + 2888], 0
    mov qword ptr [rsp + 2936], 0
    cmp r12, 253
    ja .Lw27_md_unavail
.Lw27_md_family:
    cmp qword ptr [rsp + 2888], 2
    jae .Lw27_md_finish
    # family for this pass: pass 0 = IPv4, pass 1 = IPv6
    mov rax, 2
    cmp qword ptr [rsp + 2888], 0
    je .Lw27_md_fam_have
    mov rax, 10
.Lw27_md_fam_have:
    mov [rsp + 2960], rax
    cmp r15, 4
    je .Lw27_md_mode4
    cmp r15, 6
    je .Lw27_md_mode6
    jmp .Lw27_md_want
.Lw27_md_mode4:
    cmp rax, 2
    jne .Lw27_md_next_family
    jmp .Lw27_md_want
.Lw27_md_mode6:
    cmp rax, 10
    jne .Lw27_md_next_family
.Lw27_md_want:
    test r14, r14
    jz .Lw27_md_build
    cmp r14, [rsp + 2960]
    jne .Lw27_md_next_family
.Lw27_md_build:
    # query header: id 0, flags 0, qdcount 1
    mov rdi, rsp
    mov rsi, 512
    call yev_w12_memzero
    mov byte ptr [rsp + 5], 1
    mov rcx, 12
    xor r8d, r8d
    mov r9, r12
    test r9, r9
    jz .Lw27_md_unavail
    cmp byte ptr [rbx + r9 - 1], 46
    jne .Lw27_md_labels
    dec r9
.Lw27_md_labels:
    cmp r8, r9
    jae .Lw27_md_qtype
    mov r10, r8
.Lw27_md_label_scan:
    cmp r10, r9
    jae .Lw27_md_label_have
    cmp byte ptr [rbx + r10], 46
    je .Lw27_md_label_have
    inc r10
    jmp .Lw27_md_label_scan
.Lw27_md_label_have:
    mov rax, r10
    sub rax, r8
    test rax, rax
    jz .Lw27_md_unavail
    cmp rax, 63
    ja .Lw27_md_unavail
    mov [rsp + rcx], al
    inc rcx
    xor r11d, r11d
.Lw27_md_label_copy:
    cmp r11, rax
    jae .Lw27_md_label_done
    lea rdx, [r8 + r11]
    movzx edx, byte ptr [rbx + rdx]
    mov [rsp + rcx], dl
    inc rcx
    inc r11
    jmp .Lw27_md_label_copy
.Lw27_md_label_done:
    lea r8, [r10 + 1]
    jmp .Lw27_md_labels
.Lw27_md_qtype:
    mov byte ptr [rsp + rcx], 0
    inc rcx
    cmp qword ptr [rsp + 2960], 2
    je .Lw27_md_qtype_a
    mov byte ptr [rsp + rcx + 1], 28
    jmp .Lw27_md_qclass
.Lw27_md_qtype_a:
    mov byte ptr [rsp + rcx + 1], 1
.Lw27_md_qclass:
    mov byte ptr [rsp + rcx + 2], 128
    mov byte ptr [rsp + rcx + 3], 1
    add rcx, 4
    mov [rsp + 2904], rcx
    # socket
    mov rax, 41
    mov rdi, [rsp + 2960]
    mov rsi, 2
    xor edx, edx
    syscall
    test rax, rax
    js .Lw27_md_next_family
    mov [rsp + 2896], rax
    # multicast TTL 255 + receive timeout 1s
    mov qword ptr [rsp + 2944], 255
    mov rax, 54
    mov rdi, [rsp + 2896]
    xor esi, esi
    mov rdx, 33
    cmp qword ptr [rsp + 2960], 2
    je .Lw27_md_ttl
    mov rsi, 41
    mov rdx, 18
.Lw27_md_ttl:
    lea r10, [rsp + 2944]
    mov r8, 4
    syscall
    mov qword ptr [rsp + 2944], 1
    mov qword ptr [rsp + 2944 + 8], 0
    mov rax, 54
    mov rdi, [rsp + 2896]
    mov rsi, 1
    mov rdx, 20
    lea r10, [rsp + 2944]
    mov r8, 16
    syscall
    # destination sockaddr
    lea rdi, [rsp + 2560]
    mov rsi, 32
    call yev_w12_memzero
    mov rax, [rsp + 2960]
    mov [rsp + 2560], al
    mov byte ptr [rsp + 2562], 20
    mov byte ptr [rsp + 2563], 233
    cmp qword ptr [rsp + 2960], 2
    je .Lw27_md_dest4
    mov byte ptr [rsp + 2568], 255
    mov byte ptr [rsp + 2569], 2
    mov byte ptr [rsp + 2582], 251
    mov r9, 28
    jmp .Lw27_md_send
.Lw27_md_dest4:
    mov byte ptr [rsp + 2564], 224
    mov byte ptr [rsp + 2567], 251
    mov r9, 16
.Lw27_md_send:
    mov rax, 44
    mov rdi, [rsp + 2896]
    mov rsi, rsp
    mov rdx, [rsp + 2904]
    xor r10d, r10d
    lea r8, [rsp + 2560]
    syscall
    cmp rax, [rsp + 2904]
    jne .Lw27_md_close_family
    mov qword ptr [rsp + 2968], 0
.Lw27_md_recv:
    cmp qword ptr [rsp + 2968], 8
    jae .Lw27_md_close_family
    inc qword ptr [rsp + 2968]
    mov rax, 45
    mov rdi, [rsp + 2896]
    lea rsi, [rsp + 512]
    mov rdx, 2048
    xor r10d, r10d
    xor r8d, r8d
    xor r9d, r9d
    syscall
    cmp rax, -4
    je .Lw27_md_recv
    test rax, rax
    js .Lw27_md_close_family
    cmp rax, 12
    jb .Lw27_md_recv
    mov [rsp + 2912], rax
    movzx eax, byte ptr [rsp + 514]
    and rax, 128
    jz .Lw27_md_recv
    mov qword ptr [rsp + 2936], 1
    # shorten timeout for further responses
    mov qword ptr [rsp + 2944], 0
    mov qword ptr [rsp + 2944 + 8], 250000
    mov rax, 54
    mov rdi, [rsp + 2896]
    mov rsi, 1
    mov rdx, 20
    lea r10, [rsp + 2944]
    mov r8, 16
    syscall
    # records = an + ns + ar; skip questions first
    movzx eax, byte ptr [rsp + 516]
    shl rax, 8
    movzx ecx, byte ptr [rsp + 517]
    or rax, rcx
    mov [rsp + 2920], rax
    movzx eax, byte ptr [rsp + 518]
    shl rax, 8
    movzx ecx, byte ptr [rsp + 519]
    or rax, rcx
    mov [rsp + 2928], rax
    movzx eax, byte ptr [rsp + 520]
    shl rax, 8
    movzx ecx, byte ptr [rsp + 521]
    or rax, rcx
    add [rsp + 2928], rax
    movzx eax, byte ptr [rsp + 522]
    shl rax, 8
    movzx ecx, byte ptr [rsp + 523]
    or rax, rcx
    add [rsp + 2928], rax
    mov qword ptr [rsp + 2976], 12
.Lw27_md_skip_q:
    lea rdi, [rsp + 512]
    mov rsi, [rsp + 2912]
    mov rdx, [rsp + 2976]
    call yev_w12_dns_skip_name
    cmp rax, -1
    je .Lw27_md_recv
    add rax, 4
    mov [rsp + 2976], rax
    dec qword ptr [rsp + 2920]
    jmp .Lw27_md_skip_q
.Lw27_md_records:
    cmp qword ptr [rsp + 2928], 0
    je .Lw27_md_recv
    dec qword ptr [rsp + 2928]
    lea rdi, [rsp + 512]
    mov rsi, [rsp + 2912]
    mov rdx, [rsp + 2976]
    lea rcx, [rsp + 2624]
    mov r8, 256
    call yev_w12_dns_decode_name
    cmp rax, -1
    je .Lw27_md_recv
    mov [rsp + 3000], rax
    lea rdi, [rsp + 512]
    mov rsi, [rsp + 2912]
    mov rdx, [rsp + 2976]
    call yev_w12_dns_skip_name
    cmp rax, -1
    je .Lw27_md_recv
    mov [rsp + 2976], rax
    mov rax, [rsp + 2976]
    add rax, 10
    cmp rax, [rsp + 2912]
    ja .Lw27_md_recv
    lea r8, [rsp + 512]
    add r8, [rsp + 2976]
    movzx eax, byte ptr [r8]
    shl rax, 8
    movzx ecx, byte ptr [r8 + 1]
    or rax, rcx
    mov [rsp + 2984], rax
    movzx eax, byte ptr [r8 + 8]
    shl rax, 8
    movzx ecx, byte ptr [r8 + 9]
    or rax, rcx
    mov [rsp + 2992], rax
    add qword ptr [rsp + 2976], 10
    mov rax, [rsp + 2976]
    add rax, [rsp + 2992]
    cmp rax, [rsp + 2912]
    ja .Lw27_md_recv
    # name must match the query
    lea rdi, [rsp + 2624]
    mov rsi, [rsp + 3000]
    mov rdx, rbx
    mov rcx, r12
    call yev_w12_name_eq_ci
    test rax, rax
    jz .Lw27_md_skip_rdata
    cmp qword ptr [rsp + 2984], 1
    je .Lw27_md_rec_a
    cmp qword ptr [rsp + 2984], 28
    je .Lw27_md_rec_aaaa
    jmp .Lw27_md_skip_rdata
.Lw27_md_rec_a:
    cmp qword ptr [rsp + 2992], 4
    jne .Lw27_md_skip_rdata
    lea rdi, [rsp + 2592]
    mov rsi, 32
    call yev_w12_memzero
    mov qword ptr [rsp + 2592], 2
    lea rdi, [rsp + 2600]
    lea rsi, [rsp + 512]
    add rsi, [rsp + 2976]
    mov rdx, 4
    call yev_w12_memcpy
    jmp .Lw27_md_add
.Lw27_md_rec_aaaa:
    cmp qword ptr [rsp + 2992], 16
    jne .Lw27_md_skip_rdata
    lea rdi, [rsp + 2592]
    mov rsi, 32
    call yev_w12_memzero
    mov qword ptr [rsp + 2592], 10
    lea rdi, [rsp + 2600]
    lea rsi, [rsp + 512]
    add rsi, [rsp + 2976]
    mov rdx, 16
    call yev_w12_memcpy
.Lw27_md_add:
    mov rdi, r13
    mov rsi, [rsp + 2880]
    lea rdx, [rsp + 2592]
    mov rcx, r14
    call yev_w12_add_entry
    mov [rsp + 2880], rax
.Lw27_md_skip_rdata:
    mov rax, [rsp + 2992]
    add [rsp + 2976], rax
    jmp .Lw27_md_records
.Lw27_md_close_family:
    mov rax, 3
    mov rdi, [rsp + 2896]
    syscall
.Lw27_md_next_family:
    inc qword ptr [rsp + 2888]
    jmp .Lw27_md_family
.Lw27_md_finish:
    mov rax, [rsp + 2880]
    test rax, rax
    jnz .Lw27_md_success
    cmp qword ptr [rsp + 2936], 0
    jne .Lw27_md_notfound
    # no response at all: notfound for .local semantics;
    # send failures also land here (module unavailable
    # would need per-family tracking; notfound is the
    # nss-mdns answer for an unanswered .local query).
.Lw27_md_notfound:
    mov rax, [rsp + 2880]
    mov rdx, 1
    jmp .Lw27_md_ret
.Lw27_md_success:
    mov rdx, 0
    jmp .Lw27_md_ret
.Lw27_md_unavail:
    xor eax, eax
    mov rdx, 2
.Lw27_md_ret:
    add rsp, 3072
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# parse_actions: rdi = ptr inside [...], rsi = len,
# rdx = actions (4 qwords, in/out), rcx = neg slot ptr
# (2 qwords: status or -1, action). Criteria are
# [!]STATUS=return|continue separated by whitespace.
yev_w27_parse_actions:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 40
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov qword ptr [rsp], 0
.Lw27_pa_loop:
    mov rdi, rbx
    mov rsi, r12
    lea rdx, [rsp]
    lea rcx, [rsp + 8]
    lea r8, [rsp + 16]
    call yev_w27_next_tok
    test rax, rax
    jz .Lw27_pa_done
    mov r15, [rsp + 8]
    mov rcx, [rsp + 16]
    xor r8d, r8d
    cmp byte ptr [r15], 33
    jne .Lw27_pa_status
    mov r8, 1
    inc r15
    dec rcx
.Lw27_pa_status:
    mov [rsp + 24], r8
    # split at '='
    xor edx, edx
.Lw27_pa_eq:
    cmp rdx, rcx
    jae .Lw27_pa_loop
    cmp byte ptr [r15 + rdx], 61
    je .Lw27_pa_have_eq
    inc rdx
    jmp .Lw27_pa_eq
.Lw27_pa_have_eq:
    mov [rsp + 32], rdx
    mov [rsp + 8], r15
    mov [rsp + 16], rcx
    # status id in r15 (reuse after saving ptr/len)
    mov rdi, [rsp + 8]
    mov rsi, rdx
    lea rdx, [rip + .Lw27_st_success]
    call yev_w27_tok_eq
    test rax, rax
    jnz .Lw27_pa_st0
    mov rdi, [rsp + 8]
    mov rsi, [rsp + 32]
    lea rdx, [rip + .Lw27_st_notfound]
    call yev_w27_tok_eq
    test rax, rax
    jnz .Lw27_pa_st1
    mov rdi, [rsp + 8]
    mov rsi, [rsp + 32]
    lea rdx, [rip + .Lw27_st_unavail]
    call yev_w27_tok_eq
    test rax, rax
    jnz .Lw27_pa_st2
    mov rdi, [rsp + 8]
    mov rsi, [rsp + 32]
    lea rdx, [rip + .Lw27_st_tryagain]
    call yev_w27_tok_eq
    test rax, rax
    jz .Lw27_pa_loop
    mov r15, 3
    jmp .Lw27_pa_action
.Lw27_pa_st0:
    xor r15d, r15d
    jmp .Lw27_pa_action
.Lw27_pa_st1:
    mov r15, 1
    jmp .Lw27_pa_action
.Lw27_pa_st2:
    mov r15, 2
.Lw27_pa_action:
    mov rdi, [rsp + 8]
    add rdi, [rsp + 32]
    inc rdi
    mov rsi, [rsp + 16]
    sub rsi, [rsp + 32]
    dec rsi
    lea rdx, [rip + .Lw27_act_return]
    push r15
    call yev_w27_tok_eq
    pop r15
    test rax, rax
    jnz .Lw27_pa_act1
    mov rdi, [rsp + 8]
    add rdi, [rsp + 32]
    inc rdi
    mov rsi, [rsp + 16]
    sub rsi, [rsp + 32]
    dec rsi
    lea rdx, [rip + .Lw27_act_continue]
    push r15
    call yev_w27_tok_eq
    pop r15
    test rax, rax
    jz .Lw27_pa_loop
    mov rax, 2
    jmp .Lw27_pa_store
.Lw27_pa_act1:
    mov rax, 1
.Lw27_pa_store:
    cmp qword ptr [rsp + 24], 0
    jne .Lw27_pa_neg
    mov [r13 + r15 * 8], rax
    jmp .Lw27_pa_loop
.Lw27_pa_neg:
    mov [r14], r15
    mov [r14 + 8], rax
    jmp .Lw27_pa_loop
.Lw27_pa_done:
    add rsp, 40
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# nss_resolve: rdi = name ptr, rsi = len, rdx = list,
# rcx = want -> rax = count. Walks the hosts: modules
# in order with glibc action semantics (default:
# SUCCESS=return, others continue). files/compat read
# /etc/hosts, dns uses the search-domain resolver
# without /etc/hosts candidate leakage, myhostname maps
# the local hostname to loopback, mdns* queries mDNS;
# every other module (resolve, nis, ldap, sss, db, ...)
# is UNAVAIL here, so its [UNAVAIL=...] action decides.
# Frame: cfg rsp+0 (1024), temp list rsp+1024 (512),
# slots rsp+1536: +1536 cfg len, +1544 pos, +1552 mod
# ptr, +1560 mod len, +1568 saved pos, +1576 tok ptr,
# +1584 tok len, +1592 status, +1600 temp count,
# actions rsp+1616 (32), neg rsp+1648 (16).
yev_w27_nss_resolve:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 1688
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    xor r15d, r15d
    mov rdi, rsp
    call yev_w27_nss_config
    mov [rsp + 1536], rax
    mov qword ptr [rsp + 1544], 0
.Lw27_ns_module:
    mov rdi, rsp
    mov rsi, [rsp + 1536]
    lea rdx, [rsp + 1544]
    lea rcx, [rsp + 1552]
    lea r8, [rsp + 1560]
    call yev_w27_next_tok
    test rax, rax
    jz .Lw27_ns_done
    # a stray bracket token with no module: skip it
    mov rax, [rsp + 1552]
    cmp byte ptr [rax], 91
    je .Lw27_ns_module
    mov qword ptr [rsp + 1616], 0
    mov qword ptr [rsp + 1624], 0
    mov qword ptr [rsp + 1632], 0
    mov qword ptr [rsp + 1640], 0
    mov qword ptr [rsp + 1648], -1
    mov qword ptr [rsp + 1656], 0
.Lw27_ns_actions:
    mov rax, [rsp + 1544]
    mov [rsp + 1568], rax
    mov rdi, rsp
    mov rsi, [rsp + 1536]
    lea rdx, [rsp + 1544]
    lea rcx, [rsp + 1576]
    lea r8, [rsp + 1584]
    call yev_w27_next_tok
    test rax, rax
    jz .Lw27_ns_execute
    mov rax, [rsp + 1576]
    cmp byte ptr [rax], 91
    jne .Lw27_ns_no_action
    # parse inside [...] from the token start to ']'
    mov rcx, rax
    sub rcx, rsp
    mov rdx, rcx
.Lw27_ns_bracket_scan:
    cmp rdx, [rsp + 1536]
    jae .Lw27_ns_bracket_have
    cmp byte ptr [rsp + rdx], 93
    je .Lw27_ns_bracket_have
    inc rdx
    jmp .Lw27_ns_bracket_scan
.Lw27_ns_bracket_have:
    mov [rsp + 1544], rdx
    cmp rdx, [rsp + 1536]
    jae .Lw27_ns_bracket_parse
    inc qword ptr [rsp + 1544]
.Lw27_ns_bracket_parse:
    lea rdi, [rax + 1]
    mov rsi, rdx
    sub rsi, rcx
    dec rsi
    lea rdx, [rsp + 1616]
    lea rcx, [rsp + 1648]
    call yev_w27_parse_actions
    jmp .Lw27_ns_actions
.Lw27_ns_no_action:
    mov rax, [rsp + 1568]
    mov [rsp + 1544], rax
.Lw27_ns_execute:
    mov qword ptr [rsp + 1600], 0
    mov qword ptr [rsp + 1592], 2
    # files / compat
    mov rdi, [rsp + 1552]
    mov rsi, [rsp + 1560]
    lea rdx, [rip + .Lw27_mod_files]
    call yev_w27_tok_eq
    test rax, rax
    jnz .Lw27_ns_files
    mov rdi, [rsp + 1552]
    mov rsi, [rsp + 1560]
    lea rdx, [rip + .Lw27_mod_compat]
    call yev_w27_tok_eq
    test rax, rax
    jnz .Lw27_ns_files
    mov rdi, [rsp + 1552]
    mov rsi, [rsp + 1560]
    lea rdx, [rip + .Lw27_mod_dns]
    call yev_w27_tok_eq
    test rax, rax
    jnz .Lw27_ns_dns
    mov rdi, [rsp + 1552]
    mov rsi, [rsp + 1560]
    lea rdx, [rip + .Lw27_mod_myhostname]
    call yev_w27_tok_eq
    test rax, rax
    jnz .Lw27_ns_myhostname
    # mdns family: mode/minimal encoded in a slot
    mov qword ptr [rsp + 1664], -1
    mov qword ptr [rsp + 1672], 0
    mov rdi, [rsp + 1552]
    mov rsi, [rsp + 1560]
    lea rdx, [rip + .Lw27_mod_mdns]
    call yev_w27_tok_eq
    test rax, rax
    jnz .Lw27_ns_mdns_both
    mov rdi, [rsp + 1552]
    mov rsi, [rsp + 1560]
    lea rdx, [rip + .Lw27_mod_mdns4]
    call yev_w27_tok_eq
    test rax, rax
    jnz .Lw27_ns_mdns_4
    mov rdi, [rsp + 1552]
    mov rsi, [rsp + 1560]
    lea rdx, [rip + .Lw27_mod_mdns6]
    call yev_w27_tok_eq
    test rax, rax
    jnz .Lw27_ns_mdns_6
    mov rdi, [rsp + 1552]
    mov rsi, [rsp + 1560]
    lea rdx, [rip + .Lw27_mod_mdns4min]
    call yev_w27_tok_eq
    test rax, rax
    jnz .Lw27_ns_mdns_4min
    mov rdi, [rsp + 1552]
    mov rsi, [rsp + 1560]
    lea rdx, [rip + .Lw27_mod_mdns6min]
    call yev_w27_tok_eq
    test rax, rax
    jnz .Lw27_ns_mdns_6min
    mov rdi, [rsp + 1552]
    mov rsi, [rsp + 1560]
    lea rdx, [rip + .Lw27_mod_mdnsmin]
    call yev_w27_tok_eq
    test rax, rax
    jz .Lw27_ns_evaluate
    mov qword ptr [rsp + 1664], 0
    mov qword ptr [rsp + 1672], 1
    jmp .Lw27_ns_mdns_run
.Lw27_ns_mdns_both:
    mov qword ptr [rsp + 1664], 0
    jmp .Lw27_ns_mdns_run
.Lw27_ns_mdns_4:
    mov qword ptr [rsp + 1664], 4
    jmp .Lw27_ns_mdns_run
.Lw27_ns_mdns_6:
    mov qword ptr [rsp + 1664], 6
    jmp .Lw27_ns_mdns_run
.Lw27_ns_mdns_4min:
    mov qword ptr [rsp + 1664], 4
    mov qword ptr [rsp + 1672], 1
    jmp .Lw27_ns_mdns_run
.Lw27_ns_mdns_6min:
    mov qword ptr [rsp + 1664], 6
    mov qword ptr [rsp + 1672], 1
.Lw27_ns_mdns_run:
    cmp qword ptr [rsp + 1672], 0
    je .Lw27_ns_mdns_query
    # minimal: only .local names are ours; anything else
    # is UNAVAIL so the next module still runs.
    mov rax, r12
    test rax, rax
    jz .Lw27_ns_evaluate
    cmp byte ptr [rbx + rax - 1], 46
    jne .Lw27_ns_local_check
    dec rax
.Lw27_ns_local_check:
    cmp rax, 6
    jbe .Lw27_ns_evaluate
    lea rdi, [rbx + rax - 6]
    mov rsi, 6
    lea rdx, [rip + .Lw27_str_dotlocal]
    call yev_w27_tok_eq
    test rax, rax
    jz .Lw27_ns_evaluate
.Lw27_ns_mdns_query:
    mov rdi, rbx
    mov rsi, r12
    lea rdx, [rsp + 1024]
    mov rcx, r14
    mov r8, [rsp + 1664]
    call yev_w27_mdns_resolve
    mov [rsp + 1600], rax
    mov [rsp + 1592], rdx
    jmp .Lw27_ns_merge
.Lw27_ns_files:
    mov rdi, rbx
    mov rsi, r12
    lea rdx, [rsp + 1024]
    mov rcx, r14
    call yev_w12_hosts_resolve
    mov [rsp + 1600], rax
    jmp .Lw27_ns_status_from_count
.Lw27_ns_dns:
    mov qword ptr [rip + yev_w27_dns_no_files], 1
    mov rdi, rbx
    mov rsi, r12
    lea rdx, [rsp + 1024]
    mov rcx, r14
    call yev_w13_resolve_search
    mov qword ptr [rip + yev_w27_dns_no_files], 0
    mov [rsp + 1600], rax
    jmp .Lw27_ns_status_from_count
.Lw27_ns_myhostname:
    mov rdi, rbx
    mov rsi, r12
    lea rdx, [rsp + 1024]
    mov rcx, r14
    call yev_w27_myhostname
    mov [rsp + 1600], rax
.Lw27_ns_status_from_count:
    cmp qword ptr [rsp + 1600], 0
    je .Lw27_ns_notfound
    mov qword ptr [rsp + 1592], 0
    jmp .Lw27_ns_merge
.Lw27_ns_notfound:
    mov qword ptr [rsp + 1592], 1
.Lw27_ns_merge:
    xor ecx, ecx
.Lw27_ns_merge_loop:
    cmp rcx, [rsp + 1600]
    jae .Lw27_ns_evaluate
    lea r8, [rcx * 4]
    shl r8, 3
    lea rdx, [rsp + 1024]
    add rdx, r8
    mov rdi, r13
    mov rsi, r15
    push rcx
    mov rcx, r14
    call yev_w12_add_entry
    pop rcx
    mov r15, rax
    inc rcx
    jmp .Lw27_ns_merge_loop
.Lw27_ns_evaluate:
    mov rax, [rsp + 1592]
    mov rax, [rsp + rax * 8 + 1616]
    test rax, rax
    jnz .Lw27_ns_action
    cmp qword ptr [rsp + 1648], -1
    je .Lw27_ns_default_action
    mov rax, [rsp + 1648]
    cmp rax, [rsp + 1592]
    je .Lw27_ns_default_action
    mov rax, [rsp + 1656]
    jmp .Lw27_ns_action
.Lw27_ns_default_action:
    cmp qword ptr [rsp + 1592], 0
    je .Lw27_ns_done
    jmp .Lw27_ns_module
.Lw27_ns_action:
    cmp rax, 1
    je .Lw27_ns_done
    jmp .Lw27_ns_module
.Lw27_ns_done:
    mov rax, r15
    add rsp, 1688
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# ---- unbound sockets ----
# sock_open: rdi = family (2/4 IPv4, 10/6 IPv6),
# rsi = kind (1 stream, 2 datagram) -> fd or -1. The
# socket is unbound/unconnected: options such as
# IPV6_V6ONLY, SO_REUSEPORT and SO_REUSEADDR can be set
# before sock_bind / sock_connect.
    .globl yev_rt_sock_open
yev_rt_sock_open:
    cmp rdi, 4
    je .Lw27_so_v4
    cmp rdi, 6
    je .Lw27_so_v6
    cmp rdi, 2
    je .Lw27_so_kind
    cmp rdi, 10
    je .Lw27_so_kind
    jmp .Lw27_so_bad
.Lw27_so_v4:
    mov rdi, 2
    jmp .Lw27_so_kind
.Lw27_so_v6:
    mov rdi, 10
.Lw27_so_kind:
    cmp rsi, 1
    je .Lw27_so_call
    cmp rsi, 2
    je .Lw27_so_call
    jmp .Lw27_so_bad
.Lw27_so_call:
    mov rax, 41
    xor edx, edx
    syscall
    test rax, rax
    js .Lw27_so_err
    ret
.Lw27_so_err:
    call yev_w12_set_err
    mov rax, -1
    ret
.Lw27_so_bad:
    mov qword ptr [rip + yev_w12_last_error], 22
    mov rax, -1
    ret

# sock_bind: rdi = fd, rsi = &String host ("" = any
# address of the socket family), rdx = port -> Bool.
# On failure the fd stays open with its options intact.
    .globl yev_rt_sock_bind
yev_rt_sock_bind:
    cmp rdi, 0
    jl .Lw27_sb_bad
    cmp rdx, 0
    jl .Lw27_sb_bad
    cmp rdx, 65535
    jg .Lw27_sb_bad
    push rbx
    push r12
    push r13
    sub rsp, 560
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    call yev_w12_sock_family
    test rax, rax
    jz .Lw27_sb_fail
    mov [rsp + 544], rax
    mov rdi, r12
    call yev_w13_str
    test rdx, rdx
    jnz .Lw27_sb_resolve
    lea rdi, [rsp + 8]
    mov rsi, 32
    call yev_w12_memzero
    mov rax, [rsp + 544]
    mov [rsp + 8], rax
    jmp .Lw27_sb_bind
.Lw27_sb_resolve:
    mov rdi, r12
    lea rsi, [rsp + 8]
    mov rdx, [rsp + 544]
    call yev_w12_resolve
    test rax, rax
    jz .Lw27_sb_noaddr
.Lw27_sb_bind:
    lea rdi, [rsp + 8]
    mov rsi, r13
    lea rdx, [rsp + 512]
    call yev_w12_sockaddr
    mov rdx, rax
    mov rax, 49
    mov rdi, rbx
    lea rsi, [rsp + 512]
    syscall
    test rax, rax
    jnz .Lw27_sb_err
    mov rax, 1
    jmp .Lw27_sb_ret
.Lw27_sb_err:
    call yev_w12_set_err
    xor eax, eax
    jmp .Lw27_sb_ret
.Lw27_sb_noaddr:
    mov qword ptr [rip + yev_w12_last_error], 2
.Lw27_sb_fail:
    xor eax, eax
.Lw27_sb_ret:
    add rsp, 560
    pop r13
    pop r12
    pop rbx
    ret
.Lw27_sb_bad:
    mov qword ptr [rip + yev_w12_last_error], 22
    xor eax, eax
    ret

# sock_listen: rdi = fd, rsi = backlog -> Bool.
    .globl yev_rt_sock_listen
yev_rt_sock_listen:
    cmp rdi, 0
    jl .Lw27_sl_bad
    cmp rsi, 0
    jl .Lw27_sl_bad
    cmp rsi, 4096
    jle .Lw27_sl_call
    mov rsi, 4096
.Lw27_sl_call:
    test rsi, rsi
    jnz .Lw27_sl_sys
    mov rsi, 1
.Lw27_sl_sys:
    mov rax, 50
    syscall
    test rax, rax
    jnz .Lw27_sl_err
    mov rax, 1
    ret
.Lw27_sl_err:
    call yev_w12_set_err
    xor eax, eax
    ret
.Lw27_sl_bad:
    mov qword ptr [rip + yev_w12_last_error], 22
    xor eax, eax
    ret

# sock_connect: rdi = fd, rsi = &String host, rdx = port
# -> Bool. Resolves in the socket family and tries each
# address on this fd (options set pre-connect apply);
# failed attempts are aggregated like a dial's.
    .globl yev_rt_sock_connect
yev_rt_sock_connect:
    cmp rdi, 0
    jl .Lw27_sc_bad
    cmp rdx, 0
    jl .Lw27_sc_bad
    cmp rdx, 65535
    jg .Lw27_sc_bad
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 560
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    call yev_w27_conn_err_reset
    mov rdi, rbx
    call yev_w12_sock_family
    test rax, rax
    jz .Lw27_sc_fail
    mov rdi, r12
    lea rsi, [rsp + 8]
    mov rdx, rax
    call yev_w12_resolve
    test rax, rax
    jz .Lw27_sc_noaddr
    mov r14, rax
    xor r15d, r15d
.Lw27_sc_try:
    cmp r15, r14
    jae .Lw27_sc_fail
    lea r8, [r15 * 4]
    shl r8, 3
    lea rdi, [rsp + r8 + 8]
    mov rsi, r13
    lea rdx, [rsp + 512]
    push r8
    call yev_w12_sockaddr
    pop r8
    mov rdx, rax
    mov rax, 42
    mov rdi, rbx
    lea rsi, [rsp + 512]
    syscall
    test rax, rax
    jz .Lw27_sc_ok
    call yev_w12_set_err
    lea r8, [r15 * 4]
    shl r8, 3
    lea rdi, [rsp + r8 + 8]
    mov rsi, r13
    mov rdx, [rip + yev_w12_last_error]
    call yev_w27_conn_err_record
    inc r15
    jmp .Lw27_sc_try
.Lw27_sc_ok:
    mov rax, 1
    jmp .Lw27_sc_ret
.Lw27_sc_noaddr:
    mov qword ptr [rip + yev_w12_last_error], 2
.Lw27_sc_fail:
    xor eax, eax
.Lw27_sc_ret:
    add rsp, 560
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
.Lw27_sc_bad:
    mov qword ptr [rip + yev_w12_last_error], 22
    xor eax, eax
    ret

# udp_recv_batch_from: like udp_recv_batch, but every
# datagram carries its sender:
# "hostlen:host port len:data;..." (binary-safe data;
# std decodes to List<UdpPacket>). The recorded peer is
# still the last datagram's sender.
    .globl yev_rt_udp_recv_batch_from
yev_rt_udp_recv_batch_from:
    cmp rdi, 0
    jl .Lw27_ubf_empty
    cmp rsi, 1
    jl .Lw27_ubf_bad
    cmp rsi, 16
    jg .Lw27_ubf_bad
    cmp rdx, 1
    jl .Lw27_ubf_bad
    cmp rdx, 65536
    jg .Lw27_ubf_bad
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 160
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov rax, r12
    imul rax, r13
    lea rdi, [rax + 2048]
    call yev_rt_alloc_zero
    mov r14, rax
    lea r15, [r14 + 2048]
    xor ecx, ecx
.Lw27_ubf_build:
    cmp rcx, r12
    jae .Lw27_ubf_call
    lea r8, [rcx * 8]
    shl r8, 3
    lea r9, [r14 + r8]
    lea r10, [r14 + 1024]
    lea r10, [r10 + rcx * 8]
    lea r10, [r10 + rcx * 8]
    mov rax, rcx
    imul rax, r13
    lea rax, [r15 + rax]
    mov [r10], rax
    mov [r10 + 8], r13
    lea rax, [r14 + 1280]
    lea rax, [rax + rcx * 8]
    lea rax, [rax + rcx * 8]
    lea rax, [rax + rcx * 8]
    lea rax, [rax + rcx * 8]
    mov [r9], rax
    mov dword ptr [r9 + 8], 28
    mov [r9 + 16], r10
    mov qword ptr [r9 + 24], 1
    inc rcx
    jmp .Lw27_ubf_build
.Lw27_ubf_call:
    mov rax, 299
    mov rdi, rbx
    mov rsi, r14
    mov rdx, r12
    mov r10, 65536
    xor r8d, r8d
    syscall
    cmp rax, -4
    je .Lw27_ubf_call
    test rax, rax
    js .Lw27_ubf_err
    mov [rsp + 48], rax
    dec rax
    lea r8, [rax * 8]
    shl r8, 2
    lea rsi, [r14 + 1280]
    add rsi, r8
    mov rdi, rbx
    call yev_w12_peer_record
    mov rax, r13
    add rax, 80
    imul rax, r12
    mov rdi, rax
    call yev_rt_alloc_zero
    mov [rsp + 56], rax
    mov r15, rax
    xor ecx, ecx
.Lw27_ubf_encode:
    cmp rcx, [rsp + 48]
    jae .Lw27_ubf_make
    mov [rsp + 32], rcx
    # sender entry from sockaddr slot rcx
    lea r8, [rcx * 8]
    shl r8, 2
    lea rdi, [r14 + 1280]
    add rdi, r8
    lea rsi, [rsp + 64]
    call yev_w12_entry_from_sa
    mov [rsp + 96], rdx
    lea rdi, [rsp + 64]
    lea rsi, [rsp + 104]
    mov rdx, 1
    call yev_w12_format_entry
    mov [rsp + 40], rax
    mov rdi, r15
    mov rsi, rax
    call yev_w12_append_dec
    mov r15, rax
    mov byte ptr [r15], 58
    inc r15
    mov rdi, r15
    lea rsi, [rsp + 104]
    mov rdx, [rsp + 40]
    call yev_w12_memcpy
    add r15, [rsp + 40]
    mov byte ptr [r15], 32
    inc r15
    mov rdi, r15
    mov rsi, [rsp + 96]
    cmp rsi, 0
    jge .Lw27_ubf_port
    xor esi, esi
.Lw27_ubf_port:
    call yev_w12_append_dec
    mov r15, rax
    mov byte ptr [r15], 32
    inc r15
    mov rcx, [rsp + 32]
    lea r8, [rcx * 8]
    shl r8, 3
    mov eax, [r14 + r8 + 56]
    mov [rsp + 24], rax
    mov rdi, r15
    mov rsi, rax
    call yev_w12_append_dec
    mov r15, rax
    mov byte ptr [r15], 58
    inc r15
    mov rcx, [rsp + 32]
    mov rax, rcx
    imul rax, r13
    lea rsi, [r14 + 2048]
    add rsi, rax
    mov rdi, r15
    mov rdx, [rsp + 24]
    cmp rdx, r13
    jbe .Lw27_ubf_copy
    mov rdx, r13
.Lw27_ubf_copy:
    push rdx
    call yev_w12_memcpy
    pop rdx
    add r15, rdx
    mov byte ptr [r15], 59
    inc r15
    mov rcx, [rsp + 32]
    inc rcx
    jmp .Lw27_ubf_encode
.Lw27_ubf_make:
    mov rdi, [rsp + 56]
    mov rsi, r15
    sub rsi, rdi
    call yev_rt_string_from
    mov r15, rax
    mov rdi, [rsp + 56]
    call yev_rt_free
    mov rdi, r14
    call yev_rt_free
    mov rax, r15
    jmp .Lw27_ubf_ret
.Lw27_ubf_err:
    call yev_w12_set_err
    mov rdi, r14
    call yev_rt_free
    call yev_w11_empty_string
.Lw27_ubf_ret:
    add rsp, 160
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
.Lw27_ubf_bad:
    mov qword ptr [rip + yev_w12_last_error], 22
.Lw27_ubf_empty:
    jmp yev_w11_empty_string

    .section .rodata
.Lw27_path_nsswitch: .asciz "/etc/nsswitch.conf"
.Lw27_path_gai: .asciz "/etc/gai.conf"
.Lw27_nss_default: .asciz "dns [!UNAVAIL=return] files"
.Lw27_kw_hosts: .asciz "hosts"
.Lw27_kw_label: .asciz "label"
.Lw27_kw_prec: .asciz "precedence"
.Lw27_kw_scopev4: .asciz "scopev4"
.Lw27_mod_files: .asciz "files"
.Lw27_mod_compat: .asciz "compat"
.Lw27_mod_dns: .asciz "dns"
.Lw27_mod_myhostname: .asciz "myhostname"
.Lw27_mod_mdns: .asciz "mdns"
.Lw27_mod_mdns4: .asciz "mdns4"
.Lw27_mod_mdns6: .asciz "mdns6"
.Lw27_mod_mdns4min: .asciz "mdns4_minimal"
.Lw27_mod_mdns6min: .asciz "mdns6_minimal"
.Lw27_mod_mdnsmin: .asciz "mdns_minimal"
.Lw27_str_dotlocal: .asciz ".local"
.Lw27_st_success: .asciz "success"
.Lw27_st_notfound: .asciz "notfound"
.Lw27_st_unavail: .asciz "unavail"
.Lw27_st_tryagain: .asciz "tryagain"
.Lw27_act_return: .asciz "return"
.Lw27_act_continue: .asciz "continue"
    .section .bss
    .align 8
yev_w27_conn_err_len: .zero 8
yev_w27_conn_err_buf: .zero 2048
yev_w27_dns_no_files: .zero 8
yev_w27_gai_count: .zero 8
yev_w27_gai_rules: .zero 2048
    .text

# ---- tcp_info ----

# append_field: rdi = cursor, rsi = label, rdx = label
# len, rcx = value -> rax = new cursor ("label=value",
# caller adds separators).
yev_w13_append_field:
    push rbx
    push r12
    mov rbx, rcx
    mov r12, rdx
    call yev_w12_memcpy
    lea rdi, [rdi + r12]
    mov byte ptr [rdi], 61
    inc rdi
    mov rsi, rbx
    call yev_w12_append_dec
    pop r12
    pop rbx
    ret

    .globl yev_rt_tcp_info
yev_rt_tcp_info:
    cmp rdi, 0
    jl .Lw13_ti_empty
    push rbx
    push r12
    sub rsp, 776
    mov rbx, rdi
    mov qword ptr [rsp + 256], 232
    mov rax, 55
    mov rsi, 6
    mov rdx, 11
    mov r10, rsp
    lea r8, [rsp + 256]
    syscall
    test rax, rax
    jnz .Lw13_ti_err
    lea r12, [rsp + 264]
    mov rdi, r12
    lea rsi, [rip + .Lw13_ti_state]
    mov rdx, 5
    movzx ecx, byte ptr [rsp]
    call yev_w13_append_field
    mov r12, rax
    # macro-like sequence per field via table walk:
    # offsets/labels are unrolled for clarity.
    mov byte ptr [r12], 32
    inc r12
    mov rdi, r12
    lea rsi, [rip + .Lw13_ti_rtt]
    mov rdx, 6
    mov ecx, [rsp + 68]
    call yev_w13_append_field
    mov r12, rax
    mov byte ptr [r12], 32
    inc r12
    mov rdi, r12
    lea rsi, [rip + .Lw13_ti_rttvar]
    mov rdx, 9
    mov ecx, [rsp + 72]
    call yev_w13_append_field
    mov r12, rax
    mov byte ptr [r12], 32
    inc r12
    mov rdi, r12
    lea rsi, [rip + .Lw13_ti_snd_mss]
    mov rdx, 7
    mov ecx, [rsp + 16]
    call yev_w13_append_field
    mov r12, rax
    mov byte ptr [r12], 32
    inc r12
    mov rdi, r12
    lea rsi, [rip + .Lw13_ti_rcv_mss]
    mov rdx, 7
    mov ecx, [rsp + 20]
    call yev_w13_append_field
    mov r12, rax
    mov byte ptr [r12], 32
    inc r12
    mov rdi, r12
    lea rsi, [rip + .Lw13_ti_cwnd]
    mov rdx, 8
    mov ecx, [rsp + 80]
    call yev_w13_append_field
    mov r12, rax
    mov byte ptr [r12], 32
    inc r12
    mov rdi, r12
    lea rsi, [rip + .Lw13_ti_unacked]
    mov rdx, 7
    mov ecx, [rsp + 24]
    call yev_w13_append_field
    mov r12, rax
    mov byte ptr [r12], 32
    inc r12
    mov rdi, r12
    lea rsi, [rip + .Lw13_ti_retrans]
    mov rdx, 7
    mov ecx, [rsp + 36]
    call yev_w13_append_field
    mov r12, rax
    mov byte ptr [r12], 32
    inc r12
    mov rdi, r12
    lea rsi, [rip + .Lw13_ti_total_retrans]
    mov rdx, 13
    mov ecx, [rsp + 100]
    call yev_w13_append_field
    mov r12, rax
    mov byte ptr [r12], 32
    inc r12
    mov rdi, r12
    lea rsi, [rip + .Lw13_ti_bytes_acked]
    mov rdx, 11
    mov rcx, [rsp + 120]
    call yev_w13_append_field64
    mov r12, rax
    mov byte ptr [r12], 32
    inc r12
    mov rdi, r12
    lea rsi, [rip + .Lw13_ti_bytes_received]
    mov rdx, 14
    mov rcx, [rsp + 128]
    call yev_w13_append_field64
    mov r12, rax
    lea rdi, [rsp + 264]
    mov rsi, r12
    sub rsi, rdi
    call yev_rt_string_from
    jmp .Lw13_ti_ret
.Lw13_ti_err:
    call yev_w12_set_err
    call yev_w11_empty_string
.Lw13_ti_ret:
    add rsp, 776
    pop r12
    pop rbx
    ret
.Lw13_ti_empty:
    jmp yev_w11_empty_string

    .section .rodata
.Lw13_ti_state: .asciz "state"
.Lw13_ti_rtt: .asciz "rtt_us"
.Lw13_ti_rttvar: .asciz "rttvar_us"
.Lw13_ti_snd_mss: .asciz "snd_mss"
.Lw13_ti_rcv_mss: .asciz "rcv_mss"
.Lw13_ti_cwnd: .asciz "snd_cwnd"
.Lw13_ti_unacked: .asciz "unacked"
.Lw13_ti_retrans: .asciz "retrans"
.Lw13_ti_total_retrans: .asciz "total_retrans"
.Lw13_ti_bytes_acked: .asciz "bytes_acked"
.Lw13_ti_bytes_received: .asciz "bytes_received"
    .text

# append_dec64: rdi = cursor, rsi = u64 -> rax = cursor.
yev_w13_append_dec64:
    push rbx
    push r12
    sub rsp, 32
    mov rbx, rdi
    mov rax, rsi
    lea r12, [rsp + 32]
.Lw13_ad64_loop:
    xor edx, edx
    mov rcx, 10
    div rcx
    add dl, 48
    dec r12
    mov [r12], dl
    test rax, rax
    jnz .Lw13_ad64_loop
    lea rcx, [rsp + 32]
    sub rcx, r12
    mov rdi, rbx
    mov rsi, r12
    mov rdx, rcx
    push rcx
    call yev_w12_memcpy
    pop rcx
    lea rax, [rbx + rcx]
    add rsp, 32
    pop r12
    pop rbx
    ret

# append_field64: like append_field with a u64 value.
yev_w13_append_field64:
    push rbx
    push r12
    mov rbx, rcx
    mov r12, rdx
    call yev_w12_memcpy
    lea rdi, [rdi + r12]
    mov byte ptr [rdi], 61
    inc rdi
    mov rsi, rbx
    call yev_w13_append_dec64
    pop r12
    pop rbx
    ret

# ---- multicast interface / source selection ----

# iface_addr4: rdi = &String iface ("" = any, IPv4
# literal, hostname, or interface name), rsi = out 4
# bytes -> rax = 1 ok / 0 fail.
yev_w13_iface_addr4:
    push rbx
    push r12
    push r13
    sub rsp, 584
    mov rbx, rdi
    mov r12, rsi
    mov dword ptr [r12], 0
    call yev_w13_str
    test rdx, rdx
    jz .Lw13_ia4_ok
    mov r13, rax
    mov [rsp + 560], rdx
    mov rdi, rax
    mov rsi, rdx
    lea rdx, [rsp + 8]
    call yev_w12_parse_ip
    cmp rax, 2
    je .Lw13_ia4_copy_entry
    test rax, rax
    jnz .Lw13_ia4_fail
    mov rdi, rbx
    lea rsi, [rsp + 48]
    mov rdx, 2
    call yev_w12_resolve
    test rax, rax
    jnz .Lw13_ia4_copy_list
    # interface name via SIOCGIFADDR
    cmp qword ptr [rsp + 560], 15
    ja .Lw13_ia4_fail
    mov rax, 41
    mov rdi, 2
    mov rsi, 2
    xor edx, edx
    syscall
    test rax, rax
    js .Lw13_ia4_fail
    mov [rsp + 568], rax
    lea rdi, [rsp + 48]
    mov rsi, 40
    call yev_w12_memzero
    lea rdi, [rsp + 48]
    mov rsi, r13
    mov rdx, [rsp + 560]
    call yev_w12_memcpy
    mov rax, 16
    mov rdi, [rsp + 568]
    mov rsi, 35093
    lea rdx, [rsp + 48]
    syscall
    mov r13, rax
    mov rax, 3
    mov rdi, [rsp + 568]
    syscall
    test r13, r13
    jnz .Lw13_ia4_fail
    mov eax, [rsp + 68]
    mov [r12], eax
    jmp .Lw13_ia4_ok
.Lw13_ia4_copy_entry:
    mov eax, [rsp + 16]
    mov [r12], eax
    jmp .Lw13_ia4_ok
.Lw13_ia4_copy_list:
    mov eax, [rsp + 56]
    mov [r12], eax
.Lw13_ia4_ok:
    mov rax, 1
    jmp .Lw13_ia4_ret
.Lw13_ia4_fail:
    xor eax, eax
.Lw13_ia4_ret:
    add rsp, 584
    pop r13
    pop r12
    pop rbx
    ret

# mcast4: rdi = fd, rsi = &String group, rdx = &String
# iface, rcx = &String source (0 = plain join/leave),
# r8 = join (1) / leave (0) -> Bool.
yev_w13_mcast4:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 104
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov r15, r8
    cmp rbx, 0
    jl .Lw13_m4_fail
    mov rdi, r12
    call yev_w13_str
    mov rsi, rdx
    mov rdi, rax
    lea rdx, [rsp + 8]
    call yev_w12_parse_ip
    cmp rax, 2
    jne .Lw13_m4_fail
    movzx eax, byte ptr [rsp + 16]
    cmp rax, 224
    jb .Lw13_m4_fail
    cmp rax, 239
    ja .Lw13_m4_fail
    mov eax, [rsp + 16]
    mov [rsp + 48], eax
    test r14, r14
    jz .Lw13_m4_plain_iface
    mov rdi, r14
    lea rsi, [rsp + 52]
    call yev_w13_iface_addr4
    test rax, rax
    jz .Lw13_m4_fail
    mov rdi, r13
    lea rsi, [rsp + 56]
    call yev_w13_iface_addr4
    test rax, rax
    jz .Lw13_m4_fail
    cmp dword ptr [rsp + 56], 0
    je .Lw13_m4_fail
    mov rdi, rbx
    xor esi, esi
    mov rdx, 39
    test r15, r15
    jnz .Lw13_m4_call12
    mov rdx, 40
.Lw13_m4_call12:
    mov rax, 54
    lea r10, [rsp + 48]
    mov r8, 12
    syscall
    jmp .Lw13_m4_result
.Lw13_m4_plain_iface:
    mov rdi, r13
    lea rsi, [rsp + 52]
    call yev_w13_iface_addr4
    test rax, rax
    jz .Lw13_m4_fail
.Lw13_m4_plain:
    mov rdi, rbx
    xor esi, esi
    mov rdx, 35
    test r15, r15
    jnz .Lw13_m4_call8
    mov rdx, 36
.Lw13_m4_call8:
    mov rax, 54
    lea r10, [rsp + 48]
    mov r8, 8
    syscall
.Lw13_m4_result:
    test rax, rax
    jnz .Lw13_m4_err
    mov rax, 1
    jmp .Lw13_m4_ret
.Lw13_m4_err:
    call yev_w12_set_err
.Lw13_m4_fail:
    xor eax, eax
.Lw13_m4_ret:
    add rsp, 104
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_udp_join_multicast_if
yev_rt_udp_join_multicast_if:
    xor ecx, ecx
    mov r8, 1
    jmp yev_w13_mcast4
    .globl yev_rt_udp_leave_multicast_if
yev_rt_udp_leave_multicast_if:
    xor ecx, ecx
    xor r8d, r8d
    jmp yev_w13_mcast4
    .globl yev_rt_udp_join_source_multicast
yev_rt_udp_join_source_multicast:
    mov r8, 1
    jmp yev_w13_mcast4
    .globl yev_rt_udp_leave_source_multicast
yev_rt_udp_leave_source_multicast:
    xor r8d, r8d
    jmp yev_w13_mcast4

# udp_set_multicast_if: IPv4 socket: iface address/name
# ("" = kernel default). IPv6 socket: iface is a decimal
# interface index ("" = 0, kernel default).
    .globl yev_rt_udp_set_multicast_if
yev_rt_udp_set_multicast_if:
    push rbx
    push r12
    sub rsp, 40
    mov rbx, rdi
    mov r12, rsi
    cmp rbx, 0
    jl .Lw13_smi_fail
    mov rdi, rbx
    call yev_w12_sock_family
    cmp rax, 10
    je .Lw13_smi_v6
    cmp rax, 2
    jne .Lw13_smi_fail
    mov rdi, r12
    lea rsi, [rsp + 8]
    call yev_w13_iface_addr4
    test rax, rax
    jz .Lw13_smi_fail
    mov rax, 54
    mov rdi, rbx
    xor esi, esi
    mov rdx, 32
    lea r10, [rsp + 8]
    mov r8, 4
    syscall
    jmp .Lw13_smi_result
.Lw13_smi_v6:
    mov rdi, r12
    call yev_w13_str
    xor ecx, ecx
    xor r8d, r8d
.Lw13_smi_digits:
    cmp rcx, rdx
    jae .Lw13_smi_v6_set
    movzx r9, byte ptr [rax + rcx]
    cmp r9, 48
    jb .Lw13_smi_fail
    cmp r9, 57
    ja .Lw13_smi_fail
    sub r9, 48
    mov r10, 10
    imul r8, r10
    add r8, r9
    inc rcx
    jmp .Lw13_smi_digits
.Lw13_smi_v6_set:
    mov [rsp + 8], r8d
    mov rax, 54
    mov rdi, rbx
    mov rsi, 41
    mov rdx, 17
    lea r10, [rsp + 8]
    mov r8, 4
    syscall
.Lw13_smi_result:
    test rax, rax
    jnz .Lw13_smi_err
    mov rax, 1
    jmp .Lw13_smi_ret
.Lw13_smi_err:
    call yev_w12_set_err
.Lw13_smi_fail:
    xor eax, eax
.Lw13_smi_ret:
    add rsp, 40
    pop r12
    pop rbx
    ret

# mcast6: rdi = fd, rsi = &String group, rdx = ifindex,
# rcx = join -> Bool.
yev_w13_mcast6:
    push rbx
    push r12
    push r13
    sub rsp, 88
    mov rbx, rdi
    mov r12, rdx
    mov r13, rcx
    cmp rbx, 0
    jl .Lw13_m6_fail
    cmp r12, 0
    jl .Lw13_m6_fail
    mov rdi, rsi
    call yev_w13_str
    mov rsi, rdx
    mov rdi, rax
    lea rdx, [rsp + 8]
    call yev_w12_parse_ip
    cmp rax, 10
    jne .Lw13_m6_fail
    cmp byte ptr [rsp + 16], 255
    jne .Lw13_m6_fail
    lea rdi, [rsp + 48]
    lea rsi, [rsp + 16]
    mov rdx, 16
    call yev_w12_memcpy
    mov [rsp + 64], r12d
    mov rdi, rbx
    mov rsi, 41
    mov rdx, 20
    test r13, r13
    jnz .Lw13_m6_call
    mov rdx, 21
.Lw13_m6_call:
    mov rax, 54
    lea r10, [rsp + 48]
    mov r8, 20
    syscall
    test rax, rax
    jnz .Lw13_m6_err
    mov rax, 1
    jmp .Lw13_m6_ret
.Lw13_m6_err:
    call yev_w12_set_err
.Lw13_m6_fail:
    xor eax, eax
.Lw13_m6_ret:
    add rsp, 88
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_udp_join_multicast6
yev_rt_udp_join_multicast6:
    mov rcx, 1
    jmp yev_w13_mcast6
    .globl yev_rt_udp_leave_multicast6
yev_rt_udp_leave_multicast6:
    xor ecx, ecx
    jmp yev_w13_mcast6

    .section .bss
yev_w13_last_dgram: .zero 8
    .text

# list_dir: rdi=&String path -> Result<List<String>, String>.
# Entry names only (no "." or ".."), in OS order; Err when the
# path cannot be opened as a directory or a read fails.
    .globl yev_rt_list_dir
yev_rt_list_dir:
    push rbx
    push r12
    push r13
    sub rsp, 32
    mov rax, 2
    mov rdi, [rdi]
    mov rsi, 65536
    xor edx, edx
    syscall
    test rax, rax
    js .Lw12_ld_err
    mov rbx, rax
    call yev_rt_list_new
    mov r12, rax
    mov edi, 32768
    call yev_rt_alloc_zero
    mov r13, rax
.Lw12_ld_read:
    mov rax, 217
    mov rdi, rbx
    mov rsi, r13
    mov rdx, 32768
    syscall
    cmp rax, -4
    je .Lw12_ld_read
    test rax, rax
    js .Lw12_ld_close_err
    jz .Lw12_ld_done
    mov [rsp], rax
    mov qword ptr [rsp + 8], 0
.Lw12_ld_entry:
    mov rax, [rsp + 8]
    cmp rax, [rsp]
    jae .Lw12_ld_read
    lea rax, [r13 + rax]
    movzx ecx, byte ptr [rax + 16]
    movzx edx, byte ptr [rax + 17]
    shl edx, 8
    or ecx, edx
    test ecx, ecx
    jz .Lw12_ld_close_err
    add [rsp + 8], rcx
    lea rdi, [rax + 19]
    cmp byte ptr [rdi], 46
    jne .Lw12_ld_name
    cmp byte ptr [rdi + 1], 0
    je .Lw12_ld_entry
    cmp byte ptr [rdi + 1], 46
    jne .Lw12_ld_name
    cmp byte ptr [rdi + 2], 0
    je .Lw12_ld_entry
.Lw12_ld_name:
    xor esi, esi
.Lw12_ld_len:
    cmp byte ptr [rdi + rsi], 0
    je .Lw12_ld_push
    inc rsi
    jmp .Lw12_ld_len
.Lw12_ld_push:
    call yev_rt_string_from
    mov rsi, rax
    mov rdi, r12
    call yev_rt_list_push
    jmp .Lw12_ld_entry
.Lw12_ld_done:
    mov rax, 3
    mov rdi, rbx
    syscall
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 0
    mov [rax + 8], r12
    jmp .Lw12_ld_ret
.Lw12_ld_close_err:
    mov rax, 3
    mov rdi, rbx
    syscall
.Lw12_ld_err:
    lea rdi, [rip + .Lw12_msg_cannot_read_dir]
    mov rsi, 21
    call yev_rt_string_from
    mov rbx, rax
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 1
    mov [rax + 8], rbx
.Lw12_ld_ret:
    add rsp, 32
    pop r13
    pop r12
    pop rbx
    ret

# is_dir: rdi=&String path -> Bool (follows symlinks).
    .globl yev_rt_is_dir
yev_rt_is_dir:
    mov rsi, 16384
    mov rdx, 4
    jmp yev_w12_path_kind
# is_symlink: rdi=&String path -> Bool (the link itself).
    .globl yev_rt_is_symlink
yev_rt_is_symlink:
    mov rsi, 40960
    mov rdx, 6
    jmp yev_w12_path_kind
# rdi=&String, rsi=S_IFMT value, rdx=stat(4)/lstat(6) syscall.
yev_w12_path_kind:
    push rbx
    sub rsp, 144
    mov rbx, rsi
    mov rax, rdx
    mov rdi, [rdi]
    mov rsi, rsp
    syscall
    test rax, rax
    jnz .Lw12_pk_no
    mov eax, [rsp + 24]
    and eax, 61440
    cmp rax, rbx
    jne .Lw12_pk_no
    mov rax, 1
    jmp .Lw12_pk_ret
.Lw12_pk_no:
    xor eax, eax
.Lw12_pk_ret:
    add rsp, 144
    pop rbx
    ret

    .section .rodata
.Lw12_msg_cannot_read_dir: .asciz "cannot read directory"
    .text

# make_dir: rdi=&String path -> Bool. Creates one directory
# level (mode 0777 & umask); true when the directory exists
# after the call, false on any other failure.
    .globl yev_rt_make_dir
yev_rt_make_dir:
    push rbx
    mov rbx, rdi
    mov rax, 83
    mov rdi, [rbx]
    mov rsi, 511
    syscall
    test rax, rax
    jz .Lw12_md_yes
    cmp rax, -17
    jne .Lw12_md_no
    mov rdi, rbx
    call yev_rt_is_dir
    pop rbx
    ret
.Lw12_md_yes:
    mov rax, 1
    pop rbx
    ret
.Lw12_md_no:
    xor eax, eax
    pop rbx
    ret

# remove_dir: rdi=&String path -> Bool. Removes one empty
# directory; false when missing, non-empty or not a directory.
    .globl yev_rt_remove_dir
yev_rt_remove_dir:
    mov rax, 84
    mov rdi, [rdi]
    syscall
    test rax, rax
    sete al
    movzx eax, al
    ret

# ---- yev.io (spec 20.6) errno-typed file operations ----
# Unlike the legacy Bool file builtins above, these report the
# positive OS errno (0 on success) so std/io.yev can build a
# typed IoError. Shared verbatim by the syscall and libc x86-64
# runtimes (same pattern as the wave-11/12 blocks).

# io_read_file: rdi=&String path -> Result<String, Int errno>.
# Reads until EOF (works for /proc); a directory fails EISDIR.
    .globl yev_rt_io_read_file
yev_rt_io_read_file:
    push rbx
    push r12
    push r13
    push r14
    push r15
    mov rax, 2
    mov rdi, [rdi]
    mov rsi, 524288
    xor edx, edx
    syscall
    test rax, rax
    js .Lio_rf_err
    mov r12, rax
    mov edi, 4096
    call yev_rt_alloc_zero
    mov r13, rax
    xor r14d, r14d
    mov r15, 4096
.Lio_rf_loop:
    cmp r14, r15
    jb .Lio_rf_read
    mov rdi, r15
    shl rdi, 1
    call yev_rt_alloc_zero
    mov rdi, rax
    mov rsi, r13
    mov rdx, r14
    push rax
    call yev_rt_memcpy
    pop rax
    mov rdi, r13
    mov r13, rax
    shl r15, 1
    call yev_rt_free
.Lio_rf_read:
    mov rax, 0
    mov rdi, r12
    lea rsi, [r13 + r14]
    mov rdx, r15
    sub rdx, r14
    syscall
    cmp rax, -4
    je .Lio_rf_read
    test rax, rax
    js .Lio_rf_close_err
    jz .Lio_rf_eof
    add r14, rax
    jmp .Lio_rf_loop
.Lio_rf_eof:
    mov rax, 3
    mov rdi, r12
    syscall
    mov edi, 24
    call yev_rt_alloc_zero
    mov [rax], r13
    mov [rax + 8], r14
    mov [rax + 16], r15
    mov rbx, rax
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 0
    mov [rax + 8], rbx
    jmp .Lio_rf_ret
.Lio_rf_close_err:
    mov rbx, rax
    mov rax, 3
    mov rdi, r12
    syscall
    mov rax, rbx
.Lio_rf_err:
    neg rax
    mov rbx, rax
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 1
    mov [rax + 8], rbx
.Lio_rf_ret:
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# io_read_range: rdi=&String path, rsi=offset, rdx=length
# -> Result<String, Int errno>. Reads at most `length` bytes
# starting at `offset` (short at EOF, empty past EOF);
# negative offset/length is EINVAL. This is the ranged-read
# primitive true disk streaming is built on: the caller
# never has to materialise a whole file to reach a slice.
    .globl yev_rt_io_read_range
yev_rt_io_read_range:
    push rbx
    push r12
    push r13
    push r14
    push r15
    test rsi, rsi
    js .Lio_rr_einval
    test rdx, rdx
    js .Lio_rr_einval
    mov r14, rsi
    mov r15, rdx
    mov rax, 2
    mov rdi, [rdi]
    mov rsi, 524288
    xor edx, edx
    syscall
    test rax, rax
    js .Lio_rr_err
    mov r12, rax
    mov rax, 8
    mov rdi, r12
    mov rsi, r14
    xor edx, edx
    syscall
    test rax, rax
    js .Lio_rr_close_err
    lea rdi, [r15 + 16]
    call yev_rt_alloc_zero
    mov r13, rax
    xor r14d, r14d
.Lio_rr_loop:
    cmp r14, r15
    jae .Lio_rr_eof
    mov rax, 0
    mov rdi, r12
    lea rsi, [r13 + r14]
    mov rdx, r15
    sub rdx, r14
    syscall
    cmp rax, -4
    je .Lio_rr_loop
    test rax, rax
    js .Lio_rr_close_err
    jz .Lio_rr_eof
    add r14, rax
    jmp .Lio_rr_loop
.Lio_rr_eof:
    mov rax, 3
    mov rdi, r12
    syscall
    mov edi, 24
    call yev_rt_alloc_zero
    mov [rax], r13
    mov [rax + 8], r14
    lea rcx, [r15 + 16]
    mov [rax + 16], rcx
    mov rbx, rax
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 0
    mov [rax + 8], rbx
    jmp .Lio_rr_ret
.Lio_rr_close_err:
    mov rbx, rax
    mov rax, 3
    mov rdi, r12
    syscall
    mov rax, rbx
    jmp .Lio_rr_err
.Lio_rr_einval:
    mov rax, -22
.Lio_rr_err:
    neg rax
    mov rbx, rax
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 1
    mov [rax + 8], rbx
.Lio_rr_ret:
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# io_write_file / io_append_file: rdi=&String path,
# rsi=&String contents -> Int errno (0 on success). Create mode
# 0644 & umask; write and close errors are reported, never a
# silent short write.
    .globl yev_rt_io_write_file
yev_rt_io_write_file:
    mov edx, 577
    jmp yev_io_write_common
    .globl yev_rt_io_append_file
yev_rt_io_append_file:
    mov edx, 1089
    jmp yev_io_write_common
yev_io_write_common:
    push rbx
    push r12
    push r13
    push r14
    push r15
    mov rbx, rsi
    mov rsi, rdx
    or rsi, 524288
    mov rdi, [rdi]
    mov rdx, 420
    mov rax, 2
    syscall
    test rax, rax
    js .Lio_wf_open_err
    mov r12, rax
    mov r14, [rbx]
    mov r15, [rbx + 8]
    xor r13d, r13d
.Lio_wf_loop:
    test r15, r15
    jz .Lio_wf_close
    mov rax, 1
    mov rdi, r12
    mov rsi, r14
    mov rdx, r15
    syscall
    cmp rax, -4
    je .Lio_wf_loop
    test rax, rax
    jg .Lio_wf_advance
    test rax, rax
    jz .Lio_wf_eio
    neg rax
    mov r13, rax
    jmp .Lio_wf_close
.Lio_wf_eio:
    mov r13, 5
    jmp .Lio_wf_close
.Lio_wf_advance:
    add r14, rax
    sub r15, rax
    jmp .Lio_wf_loop
.Lio_wf_close:
    mov rax, 3
    mov rdi, r12
    syscall
    test r13, r13
    jnz .Lio_wf_ret_errno
    test rax, rax
    jz .Lio_wf_ret_errno
    neg rax
    mov r13, rax
.Lio_wf_ret_errno:
    mov rax, r13
    jmp .Lio_wf_ret
.Lio_wf_open_err:
    neg rax
.Lio_wf_ret:
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# io_copy_file: rdi=&String source, rsi=&String target -> Int
# errno. Follows a source symlink; a directory source or target
# is EISDIR; copying a file onto itself (same device+inode,
# checked before truncating) is EINVAL and leaves it intact.
# The target gets the source permission bits (shutil.copy
# semantics); timestamps are not preserved. A failed copy may
# leave a partial target, as with shutil.copy.
    .globl yev_rt_io_copy_file
yev_rt_io_copy_file:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 320
    mov rbx, rdi
    mov r12, rsi
    xor r15d, r15d
    mov rax, 4
    mov rdi, [rbx]
    mov rsi, rsp
    syscall
    test rax, rax
    js .Lio_cp_err_ret
    mov eax, [rsp + 24]
    and eax, 61440
    cmp eax, 16384
    je .Lio_cp_eisdir
    mov rax, 2
    mov rdi, [rbx]
    mov rsi, 524288
    xor edx, edx
    syscall
    test rax, rax
    js .Lio_cp_err_ret
    mov r13, rax
    mov rax, 5
    mov rdi, r13
    mov rsi, rsp
    syscall
    test rax, rax
    js .Lio_cp_src_err
    mov eax, [rsp + 24]
    and eax, 4095
    mov [rsp + 296], rax
    mov rax, 2
    mov rdi, [r12]
    mov rsi, 524353
    mov rdx, 438
    syscall
    test rax, rax
    js .Lio_cp_src_err
    mov r14, rax
    mov rax, 5
    mov rdi, r14
    lea rsi, [rsp + 144]
    syscall
    test rax, rax
    js .Lio_cp_both_err
    mov rax, [rsp]
    cmp rax, [rsp + 144]
    jne .Lio_cp_truncate
    mov rax, [rsp + 8]
    cmp rax, [rsp + 152]
    je .Lio_cp_same
.Lio_cp_truncate:
    mov rax, 77
    mov rdi, r14
    xor esi, esi
    syscall
    test rax, rax
    js .Lio_cp_both_err
    mov edi, 32768
    call yev_rt_alloc_zero
    mov [rsp + 288], rax
.Lio_cp_loop:
    mov rax, 0
    mov rdi, r13
    mov rsi, [rsp + 288]
    mov rdx, 32768
    syscall
    cmp rax, -4
    je .Lio_cp_loop
    test rax, rax
    js .Lio_cp_loop_err
    jz .Lio_cp_chmod
    mov [rsp + 304], rax
    mov qword ptr [rsp + 312], 0
.Lio_cp_write:
    mov rax, [rsp + 312]
    cmp rax, [rsp + 304]
    jae .Lio_cp_loop
    mov rax, 1
    mov rdi, r14
    mov rsi, [rsp + 288]
    add rsi, [rsp + 312]
    mov rdx, [rsp + 304]
    sub rdx, [rsp + 312]
    syscall
    cmp rax, -4
    je .Lio_cp_write
    test rax, rax
    jg .Lio_cp_wrote
    test rax, rax
    jz .Lio_cp_weio
    neg rax
    mov r15, rax
    jmp .Lio_cp_close
.Lio_cp_weio:
    mov r15, 5
    jmp .Lio_cp_close
.Lio_cp_wrote:
    add [rsp + 312], rax
    jmp .Lio_cp_write
.Lio_cp_loop_err:
    neg rax
    mov r15, rax
    jmp .Lio_cp_close
.Lio_cp_chmod:
    mov rax, 91
    mov rdi, r14
    mov rsi, [rsp + 296]
    syscall
    test rax, rax
    jz .Lio_cp_close
    neg rax
    mov r15, rax
.Lio_cp_close:
    mov rax, 3
    mov rdi, r14
    syscall
    test r15, r15
    jnz .Lio_cp_close_src
    test rax, rax
    jz .Lio_cp_close_src
    neg rax
    mov r15, rax
.Lio_cp_close_src:
    mov rax, 3
    mov rdi, r13
    syscall
    mov rax, r15
    jmp .Lio_cp_ret
.Lio_cp_same:
    mov r15, 22
    jmp .Lio_cp_close
.Lio_cp_both_err:
    neg rax
    mov r15, rax
    jmp .Lio_cp_close
.Lio_cp_src_err:
    neg rax
    mov r15, rax
    mov rax, 3
    mov rdi, r13
    syscall
    mov rax, r15
    jmp .Lio_cp_ret
.Lio_cp_eisdir:
    mov rax, 21
    jmp .Lio_cp_ret
.Lio_cp_err_ret:
    neg rax
.Lio_cp_ret:
    add rsp, 320
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# io_rename: rdi=&String old, rsi=&String new -> Int errno.
# rename(2): atomic replace within one filesystem; EXDEV across
# filesystems (std/io.yev move falls back to copy+delete).
    .globl yev_rt_io_rename
yev_rt_io_rename:
    mov rax, 82
    mov rdi, [rdi]
    mov rsi, [rsi]
    syscall
    test rax, rax
    jz .Lio_zero
    neg rax
    ret
# io_remove: rdi=&String path -> Int errno (unlink; a directory
# is EISDIR, a symlink itself is removed, never its target).
# io_chmod: rdi=&String path, rsi=mode -> Int errno (chmod(2);
# follows symlinks, like Python os.chmod). Added by the
# closure-security pass so a secure store can force 0600.
    .globl yev_rt_io_chmod
yev_rt_io_chmod:
    mov rax, 90
    mov rdi, [rdi]
    syscall
    test rax, rax
    jz .Lio_zero
    neg rax
    ret
# ---- closure25-a: fd-based positioned I/O + POSIX locks ----
# io_open_rw: rdi=&String path, rsi=create Bool -> Int fd or
# -errno. O_RDWR|O_CLOEXEC, plus O_CREAT (0644 & umask) when
# create. The fd is the caller's to close (io_close_fd);
# POSIX byte-range locks taken on it are released when any
# fd for the same file is closed in this process, so callers
# must not open/close the same path while holding locks.
    .globl yev_rt_io_open_rw
yev_rt_io_open_rw:
    mov rdx, 524290
    test rsi, rsi
    jz .Lio_orw_flags
    mov rdx, 524354
.Lio_orw_flags:
    mov rsi, rdx
    mov rdi, [rdi]
    mov rdx, 420
    mov rax, 2
    syscall
    ret
# io_pread: rdi=fd, rsi=offset, rdx=length ->
# Result<String, Int errno>. At most length bytes (short at
# EOF); the file position is not used or changed.
    .globl yev_rt_io_pread
yev_rt_io_pread:
    push rbx
    push r12
    push r13
    push r14
    push r15
    cmp rdi, 0
    jl .Lio_pr_einval
    test rsi, rsi
    js .Lio_pr_einval
    test rdx, rdx
    js .Lio_pr_einval
    mov r12, rdi
    mov r14, rsi
    mov r15, rdx
    lea rdi, [r15 + 16]
    call yev_rt_alloc_zero
    mov r13, rax
    xor ebx, ebx
.Lio_pr_loop:
    cmp rbx, r15
    jae .Lio_pr_done
    mov rax, 17
    mov rdi, r12
    lea rsi, [r13 + rbx]
    mov rdx, r15
    sub rdx, rbx
    lea r10, [r14 + rbx]
    syscall
    cmp rax, -4
    je .Lio_pr_loop
    test rax, rax
    js .Lio_pr_err
    jz .Lio_pr_done
    add rbx, rax
    jmp .Lio_pr_loop
.Lio_pr_done:
    mov edi, 24
    call yev_rt_alloc_zero
    mov [rax], r13
    mov [rax + 8], rbx
    lea rcx, [r15 + 16]
    mov [rax + 16], rcx
    mov rbx, rax
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 0
    mov [rax + 8], rbx
    jmp .Lio_pr_ret
.Lio_pr_einval:
    mov rax, -22
.Lio_pr_err:
    neg rax
    mov rbx, rax
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 1
    mov [rax + 8], rbx
.Lio_pr_ret:
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
# io_pwrite: rdi=fd, rsi=offset, rdx=&String contents ->
# Int errno. Writes every byte at offset (extending the
# file, zero-filling any gap) or reports the error.
    .globl yev_rt_io_pwrite
yev_rt_io_pwrite:
    push rbx
    push r12
    push r13
    push r14
    push r15
    cmp rdi, 0
    jl .Lio_pw_einval
    test rsi, rsi
    js .Lio_pw_einval
    mov r12, rdi
    mov r14, rsi
    mov r13, [rdx]
    mov r15, [rdx + 8]
    xor ebx, ebx
.Lio_pw_loop:
    cmp rbx, r15
    jae .Lio_pw_ok
    mov rax, 18
    mov rdi, r12
    lea rsi, [r13 + rbx]
    mov rdx, r15
    sub rdx, rbx
    lea r10, [r14 + rbx]
    syscall
    cmp rax, -4
    je .Lio_pw_loop
    test rax, rax
    jg .Lio_pw_advance
    test rax, rax
    jz .Lio_pw_eio
    neg rax
    jmp .Lio_pw_ret
.Lio_pw_advance:
    add rbx, rax
    jmp .Lio_pw_loop
.Lio_pw_eio:
    mov rax, 5
    jmp .Lio_pw_ret
.Lio_pw_einval:
    mov rax, 22
    jmp .Lio_pw_ret
.Lio_pw_ok:
    xor eax, eax
.Lio_pw_ret:
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
# io_lock_range / io_unlock_range: rdi=fd, rsi=offset,
# rdx=length, rcx=exclusive Bool (lock only) -> Int errno.
# Non-blocking POSIX fcntl F_SETLK byte-range lock
# (F_WRLCK when exclusive, F_RDLCK otherwise; F_UNLCK to
# release). EACCES/EAGAIN when another process holds a
# conflicting lock. struct flock (x86-64): l_type i16 @0,
# l_whence i16 @2, l_start i64 @8, l_len i64 @16, l_pid @24.
    .globl yev_rt_io_lock_range
yev_rt_io_lock_range:
    mov r8, rcx
    test r8, r8
    jz .Lio_lk_shared
    mov r8, 1
    jmp yev_io_lock_common
.Lio_lk_shared:
    xor r8d, r8d
    jmp yev_io_lock_common
    .globl yev_rt_io_unlock_range
yev_rt_io_unlock_range:
    mov r8, 2
yev_io_lock_common:
    cmp rdi, 0
    jl .Lio_lk_einval
    test rsi, rsi
    js .Lio_lk_einval
    cmp rdx, 0
    jle .Lio_lk_einval
    sub rsp, 40
    mov dword ptr [rsp], r8d
    mov dword ptr [rsp + 4], 0
    mov [rsp + 8], rsi
    mov [rsp + 16], rdx
    mov dword ptr [rsp + 24], 0
    mov dword ptr [rsp + 28], 0
    mov rdx, rsp
    mov rsi, 6
    mov rax, 72
    syscall
    add rsp, 40
    test rax, rax
    jz .Lio_lk_ok
    neg rax
    ret
.Lio_lk_ok:
    xor eax, eax
    ret
.Lio_lk_einval:
    mov rax, 22
    ret
# io_close_fd: rdi=fd -> Int errno.
    .globl yev_rt_io_close_fd
yev_rt_io_close_fd:
    cmp rdi, 0
    jl .Lio_cf_einval
    mov rax, 3
    syscall
    test rax, rax
    jz .Lio_cf_ok
    neg rax
    ret
.Lio_cf_ok:
    xor eax, eax
    ret
.Lio_cf_einval:
    mov rax, 22
    ret
# io_fsync_fd: rdi=fd -> Int errno (fsync, EINTR retried).
    .globl yev_rt_io_fsync_fd
yev_rt_io_fsync_fd:
    cmp rdi, 0
    jl .Lio_ff_einval
.Lio_ff_loop:
    mov rax, 74
    syscall
    cmp rax, -4
    je .Lio_ff_loop
    test rax, rax
    jz .Lio_ff_ok
    neg rax
    ret
.Lio_ff_ok:
    xor eax, eax
    ret
.Lio_ff_einval:
    mov rax, 22
    ret
# io_ftruncate: rdi=fd, rsi=size -> Int errno.
    .globl yev_rt_io_ftruncate
yev_rt_io_ftruncate:
    cmp rdi, 0
    jl .Lio_ft_einval
    test rsi, rsi
    js .Lio_ft_einval
    mov rax, 77
    syscall
    test rax, rax
    jz .Lio_ft_ok
    neg rax
    ret
.Lio_ft_ok:
    xor eax, eax
    ret
.Lio_ft_einval:
    mov rax, 22
    ret
    .globl yev_rt_io_remove
yev_rt_io_remove:
    mov rax, 87
    mov rdi, [rdi]
    syscall
    test rax, rax
    jz .Lio_zero
    neg rax
    ret
# io_mkdir: rdi=&String path -> Int errno. One level, mode
# 0777 & umask; EEXIST when anything is already there (unlike
# legacy make_dir, which reports success for an existing dir).
    .globl yev_rt_io_mkdir
yev_rt_io_mkdir:
    mov rax, 83
    mov rdi, [rdi]
    mov rsi, 511
    syscall
    test rax, rax
    jz .Lio_zero
    neg rax
    ret
# io_rmdir: rdi=&String path -> Int errno (one empty directory;
# ENOTEMPTY when it still has entries).
    .globl yev_rt_io_rmdir
yev_rt_io_rmdir:
    mov rax, 84
    mov rdi, [rdi]
    syscall
    test rax, rax
    jz .Lio_zero
    neg rax
    ret
.Lio_zero:
    xor eax, eax
    ret

# io_list_dir: rdi=&String path -> Result<List<String>, Int
# errno>. Entry names only (no "." or ".."), in OS order;
# std/io.yev list sorts and attaches FileInfo metadata.
    .globl yev_rt_io_list_dir
yev_rt_io_list_dir:
    push rbx
    push r12
    push r13
    sub rsp, 32
    mov rax, 2
    mov rdi, [rdi]
    mov rsi, 589824
    xor edx, edx
    syscall
    test rax, rax
    js .Lio_ld_err
    mov rbx, rax
    call yev_rt_list_new
    mov r12, rax
    mov edi, 32768
    call yev_rt_alloc_zero
    mov r13, rax
.Lio_ld_read:
    mov rax, 217
    mov rdi, rbx
    mov rsi, r13
    mov rdx, 32768
    syscall
    cmp rax, -4
    je .Lio_ld_read
    test rax, rax
    js .Lio_ld_close_err
    jz .Lio_ld_done
    mov [rsp], rax
    mov qword ptr [rsp + 8], 0
.Lio_ld_entry:
    mov rax, [rsp + 8]
    cmp rax, [rsp]
    jae .Lio_ld_read
    lea rax, [r13 + rax]
    movzx ecx, byte ptr [rax + 16]
    movzx edx, byte ptr [rax + 17]
    shl edx, 8
    or ecx, edx
    test ecx, ecx
    jz .Lio_ld_close_eio
    add [rsp + 8], rcx
    lea rdi, [rax + 19]
    cmp byte ptr [rdi], 46
    jne .Lio_ld_name
    cmp byte ptr [rdi + 1], 0
    je .Lio_ld_entry
    cmp byte ptr [rdi + 1], 46
    jne .Lio_ld_name
    cmp byte ptr [rdi + 2], 0
    je .Lio_ld_entry
.Lio_ld_name:
    xor esi, esi
.Lio_ld_len:
    cmp byte ptr [rdi + rsi], 0
    je .Lio_ld_push
    inc rsi
    jmp .Lio_ld_len
.Lio_ld_push:
    call yev_rt_string_from
    mov rsi, rax
    mov rdi, r12
    call yev_rt_list_push
    jmp .Lio_ld_entry
.Lio_ld_done:
    mov rax, 3
    mov rdi, rbx
    syscall
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 0
    mov [rax + 8], r12
    jmp .Lio_ld_ret
.Lio_ld_close_eio:
    mov rax, -5
.Lio_ld_close_err:
    mov r12, rax
    mov rax, 3
    mov rdi, rbx
    syscall
    mov rax, r12
.Lio_ld_err:
    neg rax
    mov rbx, rax
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 1
    mov [rax + 8], rbx
.Lio_ld_ret:
    add rsp, 32
    pop r13
    pop r12
    pop rbx
    ret

# io_stat: rdi=&String path, rsi=follow Bool -> List<Int>
# [errno, kind, size, modified_ms, permissions, device, inode].
# kind: 0=file, 1=directory, 2=symlink, 3=other. On error the
# remaining fields are 0. modified_ms is Unix epoch millis
# (may be negative for pre-1970 timestamps).
    .globl yev_rt_io_stat
yev_rt_io_stat:
    push rbx
    push r12
    push r13
    sub rsp, 160
    mov rbx, rdi
    mov r12, rsi
    call yev_rt_list_new
    mov [rsp + 144], rax
    mov rax, 6
    test r12, r12
    jz .Lio_st_call
    mov rax, 4
.Lio_st_call:
    mov rdi, [rbx]
    mov rsi, rsp
    syscall
    test rax, rax
    js .Lio_st_err
    mov rdi, [rsp + 144]
    xor esi, esi
    call yev_rt_list_push
    mov eax, [rsp + 24]
    and eax, 61440
    cmp eax, 32768
    je .Lio_st_file
    cmp eax, 16384
    je .Lio_st_dir
    cmp eax, 40960
    je .Lio_st_link
    mov r13, 3
    jmp .Lio_st_kind
.Lio_st_file:
    xor r13d, r13d
    jmp .Lio_st_kind
.Lio_st_dir:
    mov r13, 1
    jmp .Lio_st_kind
.Lio_st_link:
    mov r13, 2
.Lio_st_kind:
    mov rdi, [rsp + 144]
    mov rsi, r13
    call yev_rt_list_push
    mov rdi, [rsp + 144]
    mov rsi, [rsp + 48]
    call yev_rt_list_push
    mov rax, [rsp + 88]
    mov rcx, 1000
    imul rax, rcx
    mov r13, rax
    mov rax, [rsp + 96]
    xor edx, edx
    mov rcx, 1000000
    div rcx
    add r13, rax
    mov rdi, [rsp + 144]
    mov rsi, r13
    call yev_rt_list_push
    mov eax, [rsp + 24]
    and eax, 4095
    mov r13, rax
    mov rdi, [rsp + 144]
    mov rsi, r13
    call yev_rt_list_push
    mov rdi, [rsp + 144]
    mov rsi, [rsp]
    call yev_rt_list_push
    mov rdi, [rsp + 144]
    mov rsi, [rsp + 8]
    call yev_rt_list_push
    jmp .Lio_st_ret
.Lio_st_err:
    neg rax
    mov r13, rax
    mov rdi, [rsp + 144]
    mov rsi, r13
    call yev_rt_list_push
    mov r13, 6
.Lio_st_zeros:
    mov rdi, [rsp + 144]
    xor esi, esi
    call yev_rt_list_push
    dec r13
    jnz .Lio_st_zeros
.Lio_st_ret:
    mov rax, [rsp + 144]
    add rsp, 160
    pop r13
    pop r12
    pop rbx
    ret

# io_statvfs: rdi=&String path -> List<Int> [errno, block_size,
# fragment_size, total_blocks, free_blocks, available_blocks,
# total_inodes, free_inodes, available_inodes, fsid, flags,
# name_max] (statfs(2) syscall 137, mapped to statvfs
# field order; block counts are in fragment_size units and
# available_inodes mirrors free_inodes, as glibc statvfs
# does). On error the remaining fields are 0.
    .globl yev_rt_io_statvfs
yev_rt_io_statvfs:
    push rbx
    push r12
    sub rsp, 152
    mov rbx, rdi
    call yev_rt_list_new
    mov [rsp + 144], rax
    mov rax, 137
    mov rdi, [rbx]
    mov rsi, rsp
    syscall
    test rax, rax
    js .Lio_sv_err
    mov rdi, [rsp + 144]
    xor esi, esi
    call yev_rt_list_push
    mov rdi, [rsp + 144]
    mov rsi, [rsp + 8]
    call yev_rt_list_push
    mov rdi, [rsp + 144]
    mov rsi, [rsp + 72]
    call yev_rt_list_push
    mov rdi, [rsp + 144]
    mov rsi, [rsp + 16]
    call yev_rt_list_push
    mov rdi, [rsp + 144]
    mov rsi, [rsp + 24]
    call yev_rt_list_push
    mov rdi, [rsp + 144]
    mov rsi, [rsp + 32]
    call yev_rt_list_push
    mov rdi, [rsp + 144]
    mov rsi, [rsp + 40]
    call yev_rt_list_push
    mov rdi, [rsp + 144]
    mov rsi, [rsp + 48]
    call yev_rt_list_push
    mov rdi, [rsp + 144]
    mov rsi, [rsp + 48]
    call yev_rt_list_push
    mov rdi, [rsp + 144]
    mov rsi, [rsp + 56]
    call yev_rt_list_push
    mov rdi, [rsp + 144]
    mov rsi, [rsp + 80]
    call yev_rt_list_push
    mov rdi, [rsp + 144]
    mov rsi, [rsp + 64]
    call yev_rt_list_push
    jmp .Lio_sv_ret
.Lio_sv_err:
    neg rax
    mov r12, rax
    mov rdi, [rsp + 144]
    mov rsi, r12
    call yev_rt_list_push
    mov r12, 11
.Lio_sv_zeros:
    mov rdi, [rsp + 144]
    xor esi, esi
    call yev_rt_list_push
    dec r12
    jnz .Lio_sv_zeros
.Lio_sv_ret:
    mov rax, [rsp + 144]
    add rsp, 152
    pop r12
    pop rbx
    ret

# io_watch_open: rdi=&String path -> Int handle (>= 0) or the
# negative errno. inotify on the path (following symlinks):
# modify/attrib/close-write/move/create/delete events for a
# directory's entries, and the same plus delete-self/move-self
# for the path itself. The kernel queues events; a full queue
# yields an IN_Q_OVERFLOW (mask 16384) record.
# io_thread_id: OS thread id (gettid syscall 186);
# the main thread's id equals the pid (closure27-e).
    .globl yev_rt_io_thread_id
yev_rt_io_thread_id:
    mov rax, 186
    syscall
    ret

    .globl yev_rt_io_watch_open
yev_rt_io_watch_open:
    push rbx
    push r12
    mov rbx, rdi
    mov rax, 294
    mov rdi, 526336
    syscall
    test rax, rax
    js .Lio_wo_ret
    mov r12, rax
    mov rax, 254
    mov rdi, r12
    mov rsi, [rbx]
    mov rdx, 4046
    syscall
    test rax, rax
    jns .Lio_wo_ok
    mov rbx, rax
    mov rax, 3
    mov rdi, r12
    syscall
    mov rax, rbx
    jmp .Lio_wo_ret
.Lio_wo_ok:
    mov rax, r12
.Lio_wo_ret:
    pop r12
    pop rbx
    ret

# io_watch_close: rdi=handle -> Bool.
    .globl yev_rt_io_watch_close
yev_rt_io_watch_close:
    cmp rdi, 0
    jl .Lio_wc_no
    mov rax, 3
    syscall
    test rax, rax
    jnz .Lio_wc_no
    mov rax, 1
    ret
.Lio_wc_no:
    xor eax, eax
    ret

# io_watch_next: rdi=handle, rsi=timeout_ms -> String.
# "" on timeout, "E<errno>" on error, otherwise one
# "<mask> <name-len> <name>\n" record per pending event
# (name "" for the watched path itself).
    .globl yev_rt_io_watch_next
yev_rt_io_watch_next:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 64
    mov rbx, rdi
    mov r12, rsi
    cmp rbx, 0
    jl .Lio_wn_einval
.Lio_wn_poll:
    mov [rsp + 32], ebx
    mov dword ptr [rsp + 36], 1
    mov rax, 7
    lea rdi, [rsp + 32]
    mov rsi, 1
    mov rdx, r12
    syscall
    cmp rax, -4
    je .Lio_wn_empty
    test rax, rax
    jz .Lio_wn_empty
    js .Lio_wn_err
    mov edi, 65536
    call yev_rt_alloc_zero
    mov r13, rax
.Lio_wn_read:
    mov rax, 0
    mov rdi, rbx
    mov rsi, r13
    mov rdx, 65536
    syscall
    cmp rax, -4
    je .Lio_wn_read
    cmp rax, -11
    je .Lio_wn_empty
    test rax, rax
    jz .Lio_wn_empty
    js .Lio_wn_err
    mov r14, rax
    xor r15d, r15d
    lea rdi, [rip + .Lio_empty]
    xor esi, esi
    call yev_rt_string_from
    mov [rsp], rax
.Lio_wn_event:
    lea rax, [r15 + 16]
    cmp rax, r14
    ja .Lio_wn_done
    lea rax, [r13 + r15]
    mov ecx, [rax + 4]
    mov [rsp + 8], rcx
    mov ecx, [rax + 12]
    lea rdx, [rax + 16]
    mov [rsp + 24], rdx
    xor esi, esi
.Lio_wn_namelen:
    cmp rsi, rcx
    jae .Lio_wn_have_len
    cmp byte ptr [rdx + rsi], 0
    je .Lio_wn_have_len
    inc rsi
    jmp .Lio_wn_namelen
.Lio_wn_have_len:
    mov [rsp + 16], rsi
    lea rax, [rcx + 16]
    add r15, rax
    mov rdi, [rsp + 8]
    call yev_rt_int_to_string
    mov rsi, rax
    mov rdi, [rsp]
    call yev_rt_string_concat
    mov [rsp], rax
    lea rdi, [rip + .Lio_space]
    mov rsi, 1
    call yev_rt_string_from
    mov rsi, rax
    mov rdi, [rsp]
    call yev_rt_string_concat
    mov [rsp], rax
    mov rdi, [rsp + 16]
    call yev_rt_int_to_string
    mov rsi, rax
    mov rdi, [rsp]
    call yev_rt_string_concat
    mov [rsp], rax
    lea rdi, [rip + .Lio_space]
    mov rsi, 1
    call yev_rt_string_from
    mov rsi, rax
    mov rdi, [rsp]
    call yev_rt_string_concat
    mov [rsp], rax
    mov rdi, [rsp + 24]
    mov rsi, [rsp + 16]
    call yev_rt_string_from
    mov rsi, rax
    mov rdi, [rsp]
    call yev_rt_string_concat
    mov [rsp], rax
    lea rdi, [rip + .Lio_nl]
    mov rsi, 1
    call yev_rt_string_from
    mov rsi, rax
    mov rdi, [rsp]
    call yev_rt_string_concat
    mov [rsp], rax
    jmp .Lio_wn_event
.Lio_wn_done:
    mov rax, [rsp]
    jmp .Lio_wn_ret
.Lio_wn_empty:
    lea rdi, [rip + .Lio_empty]
    xor esi, esi
    call yev_rt_string_from
    jmp .Lio_wn_ret
.Lio_wn_einval:
    mov rax, -22
.Lio_wn_err:
    neg rax
    mov rbx, rax
    lea rdi, [rip + .Lio_e]
    mov rsi, 1
    call yev_rt_string_from
    mov r12, rax
    mov rdi, rbx
    call yev_rt_int_to_string
    mov rsi, rax
    mov rdi, r12
    call yev_rt_string_concat
.Lio_wn_ret:
    add rsp, 64
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

    .section .rodata
.Lio_empty: .asciz ""
.Lio_space: .asciz " "
.Lio_nl: .asciz "\n"
.Lio_e: .asciz "E"
    .text

# ---- SIMD lane pairs (optimizer vectorisation, spec 16.3) ----
# (dst, a, b) box pointers; two 8-byte lanes at offsets 0 and 8.
    .globl yev_rt_simd_add_i64x2
yev_rt_simd_add_i64x2:
    movdqu xmm0, [rsi]
    movdqu xmm1, [rdx]
    paddq xmm0, xmm1
    movdqu [rdi], xmm0
    ret
    .globl yev_rt_simd_sub_i64x2
yev_rt_simd_sub_i64x2:
    movdqu xmm0, [rsi]
    movdqu xmm1, [rdx]
    psubq xmm0, xmm1
    movdqu [rdi], xmm0
    ret
    .globl yev_rt_simd_add_f64x2
yev_rt_simd_add_f64x2:
    movupd xmm0, [rsi]
    movupd xmm1, [rdx]
    addpd xmm0, xmm1
    movupd [rdi], xmm0
    ret
    .globl yev_rt_simd_sub_f64x2
yev_rt_simd_sub_f64x2:
    movupd xmm0, [rsi]
    movupd xmm1, [rdx]
    subpd xmm0, xmm1
    movupd [rdi], xmm0
    ret
    .globl yev_rt_simd_mul_f64x2
yev_rt_simd_mul_f64x2:
    movupd xmm0, [rsi]
    movupd xmm1, [rdx]
    mulpd xmm0, xmm1
    movupd [rdi], xmm0
    ret

# ---- sanitizer pointer check (--mode=sanitized) ----
    .globl yev_rt_sanitize_ptr
yev_rt_sanitize_ptr:
    test rdi, rdi
    je .Lsan_fail
    test rdi, 7
    jne .Lsan_fail
    ret
.Lsan_fail:
    lea rsi, [rip + .Lmsg_sanitize]
    mov rdi, 2
    mov rdx, 46
    call yev_rt_write_all
    mov rax, 231
    mov rdi, 102
    syscall
    .section .rodata
.Lmsg_sanitize: .asciz "yev sanitizer: null or misaligned box pointer\n"
    .text

# ---- closure26-d: ECN marking on a live UDP socket ----
# udp_set_ecn: rdi = fd, rsi = TOS/Traffic-Class byte -> Bool.
    .globl yev_rt_udp_set_ecn
yev_rt_udp_set_ecn:
    cmp rdi, 0
    jl .L26_se_fail
    cmp rsi, 0
    jl .L26_se_fail
    cmp rsi, 255
    jg .L26_se_fail
    push rbx
    push r12
    mov rbx, rdi
    mov r12, rsi
    call yev_w12_sock_family
    cmp rax, 2
    je .L26_se_v4
    cmp rax, 10
    je .L26_se_v6
    xor eax, eax
    pop r12
    pop rbx
    ret
.L26_se_v4:
    mov rdi, rbx
    xor esi, esi
    mov rdx, 1
    mov rcx, r12
    call yev_w12_set_opt
    pop r12
    pop rbx
    ret
.L26_se_v6:
    mov rdi, rbx
    xor esi, esi
    mov rdx, 1
    mov rcx, r12
    call yev_w12_set_opt
    mov rdi, rbx
    mov rsi, 41
    mov rdx, 67
    mov rcx, r12
    call yev_w12_set_opt
    pop r12
    pop rbx
    ret
.L26_se_fail:
    xor eax, eax
    ret
    .globl yev_rt_udp_get_ecn
yev_rt_udp_get_ecn:
    cmp rdi, 0
    jl .L26_ge_fail
    push rbx
    mov rbx, rdi
    call yev_w12_sock_family
    cmp rax, 2
    je .L26_ge_v4
    cmp rax, 10
    je .L26_ge_v6
    mov rax, -1
    pop rbx
    ret
.L26_ge_v4:
    mov rdi, rbx
    xor esi, esi
    mov rdx, 1
    call yev_w12_get_opt
    pop rbx
    ret
.L26_ge_v6:
    mov rdi, rbx
    mov rsi, 41
    mov rdx, 67
    call yev_w12_get_opt
    pop rbx
    ret
.L26_ge_fail:
    mov rax, -1
    ret
    .globl yev_rt_udp_set_recv_ecn
yev_rt_udp_set_recv_ecn:
    cmp rdi, 0
    jl .L26_sre_fail
    push rbx
    push r12
    mov rbx, rdi
    mov r12, rsi
    and r12, 1
    call yev_w12_sock_family
    cmp rax, 2
    je .L26_sre_v4
    cmp rax, 10
    je .L26_sre_v6
    xor eax, eax
    pop r12
    pop rbx
    ret
.L26_sre_v4:
    mov rdi, rbx
    xor esi, esi
    mov rdx, 13
    mov rcx, r12
    call yev_w12_set_opt
    pop r12
    pop rbx
    ret
.L26_sre_v6:
    mov rdi, rbx
    xor esi, esi
    mov rdx, 13
    mov rcx, r12
    call yev_w12_set_opt
    mov rdi, rbx
    mov rsi, 41
    mov rdx, 66
    mov rcx, r12
    call yev_w12_set_opt
    pop r12
    pop rbx
    ret
.L26_sre_fail:
    xor eax, eax
    ret
    .globl yev_rt_udp_last_recv_ecn
yev_rt_udp_last_recv_ecn:
    mov rax, [rip + yev26_last_recv_ecn]
    dec rax
    ret
# udp_recv_from_ecn: recvmsg with control buffer; records
# sender + received ECN codepoint. "" on error/timeout.
    .globl yev_rt_udp_recv_from_ecn
yev_rt_udp_recv_from_ecn:
    cmp rdi, 0
    jl yev_w11_empty_string
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 256
    mov rbx, rdi
    mov edi, 65536
    call yev_rt_alloc_zero
    mov r12, rax
.L26_re_again:
    lea rax, [rsp + 128]
    mov [rsp + 64], rax
    mov qword ptr [rsp + 72], 28
    lea rax, [rsp + 160]
    mov [rsp + 80], rax
    mov qword ptr [rsp + 88], 1
    lea rax, [rsp + 192]
    mov [rsp + 96], rax
    mov qword ptr [rsp + 104], 64
    mov qword ptr [rsp + 112], 0
    mov [rsp + 160], r12
    mov qword ptr [rsp + 168], 65536
    mov rax, 47
    mov rdi, rbx
    lea rsi, [rsp + 64]
    xor edx, edx
    syscall
    cmp rax, -4
    je .L26_re_again
    test rax, rax
    js .L26_re_err
    mov r13, rax
    mov qword ptr [rip + yev26_last_recv_ecn], 0
    mov r14, [rsp + 104]
    lea r15, [rsp + 192]
.L26_re_cmsg:
    cmp r14, 16
    jl .L26_re_peer
    mov rax, [r15]
    cmp rax, 16
    jl .L26_re_peer
    cmp rax, r14
    jg .L26_re_peer
    mov ecx, [r15 + 8]
    mov edx, [r15 + 12]
    cmp ecx, 0
    jne .L26_re_cmsg_v6
    cmp edx, 1
    jne .L26_re_cmsg_next
    jmp .L26_re_cmsg_hit
.L26_re_cmsg_v6:
    cmp ecx, 41
    jne .L26_re_cmsg_next
    cmp edx, 67
    jne .L26_re_cmsg_next
.L26_re_cmsg_hit:
    cmp rax, 17
    jl .L26_re_cmsg_next
    mov eax, [r15 + 16]
    and eax, 3
    inc eax
    mov [rip + yev26_last_recv_ecn], rax
.L26_re_cmsg_next:
    mov rax, [r15]
    add rax, 7
    and rax, -8
    add r15, rax
    sub r14, rax
    jmp .L26_re_cmsg
.L26_re_peer:
    mov rdi, rbx
    lea rsi, [rsp + 128]
    call yev_w12_peer_record
    mov rdi, r12
    mov rsi, r13
    call yev_rt_string_from
    mov r14, rax
    mov rdi, r12
    call yev_rt_free
    mov rax, r14
    jmp .L26_re_ret
.L26_re_err:
    call yev_w12_set_err
    mov rdi, r12
    call yev_rt_free
    call yev_w11_empty_string
.L26_re_ret:
    add rsp, 256
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
    .section .bss
    .align 8
yev26_last_recv_ecn: .zero 8
    .text
