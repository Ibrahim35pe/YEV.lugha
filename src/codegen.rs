//! x86-64 code generation from YIR (M2 transitional backend, M3 native
//! codegen): emits Intel-syntax assembly; the system assembler/linker
//! is still used to produce the ELF executable (own assembler/linker
//! is later M3 work). Every value occupies one 8-byte slot; heap values
//! (String/List/struct/enum/Option/Result) are pointers to boxes.

use crate::ast::BinOp;
use crate::checker::Type;
use crate::yir::{Inst, Local, Temp, YirFn, YirModule};
use std::collections::HashMap;

const RUNTIME_ASM_LIBC: &str = include_str!("../runtime/yev_rt.s");
const RUNTIME_ASM_SYSCALL: &str = include_str!("../runtime/yev_rt_syscall.s");

/// Bounded MPMC channel runtime (x86-64), appended after the base
/// runtime when a program uses channels. State layout (qwords):
///   0 mutex (futex word)   8 closed        16 capacity
///  24 count               32 head         40 tail
///  48 send_seq (futex)    56 recv_seq (futex)
///  64 ring buffer of `capacity` value slots
/// Waiters snapshot a sequence word under the mutex, drop the mutex,
/// and futex-wait on the snapshot; state changes bump the sequence
/// under the mutex and wake after unlocking, so no wakeup is lost.
/// Only syscalls + `yev_rt_alloc_zero`/`yev_rt_die` are used, so the
/// same code works over both the syscall and libc runtimes and with
/// YEV's own assembler.
const CHANNEL_ASM_X86: &str = r#"
    .text
# ---- futex mutex: rdi = address of i32 word (0 free, 1 held, 2 contended) ----
yev_chan_lock:
    push rbx
    mov rbx, rdi
    xor eax, eax
    mov ecx, 1
    lock cmpxchg dword ptr [rbx], ecx
    je .Lchan_lock_done
.Lchan_lock_loop:
    mov eax, 2
    xchg eax, dword ptr [rbx]
    test eax, eax
    jz .Lchan_lock_done
    mov rax, 202
    mov rdi, rbx
    xor esi, esi
    mov edx, 2
    xor r10, r10
    syscall
    jmp .Lchan_lock_loop
.Lchan_lock_done:
    pop rbx
    ret
yev_chan_unlock:
    xor eax, eax
    xchg eax, dword ptr [rdi]
    cmp eax, 2
    jne .Lchan_unlock_done
    mov rax, 202
    mov esi, 1
    mov edx, 1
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
    cmp rbx, 1
    jl .Lchan_bad_cap
    cmp rbx, 1048576
    jg .Lchan_bad_cap
    lea rdi, [rbx * 8 + 64]
    call yev_rt_alloc_zero
    mov [rax + 16], rbx
    pop rbx
    ret
.Lchan_bad_cap:
    lea rdi, [rip + .Lchan_bad_cap_msg]
    call yev_rt_die
    pop rbx
    ret
.Lchan_bad_cap_msg: .asciz "channel capacity must be between 1 and 1048576"
# ---- send: rdi = channel, rsi = value, rdx = blocking ----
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
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov rdi, rbx
    call yev_chan_lock
.Lchan_send_loop:
    cmp qword ptr [rbx + 8], 0
    jne .Lchan_send_reject
    mov rax, [rbx + 24]
    cmp rax, [rbx + 16]
    jb .Lchan_send_enqueue
    test r13, r13
    jz .Lchan_send_reject
    mov r14, [rbx + 48]
    mov rdi, rbx
    call yev_chan_unlock
    lea rdi, [rbx + 48]
    mov rsi, r14
    call yev_chan_futex_wait
    mov rdi, rbx
    call yev_chan_lock
    jmp .Lchan_send_loop
.Lchan_send_enqueue:
    mov rax, [rbx + 40]
    lea rcx, [rbx + 64]
    mov [rcx + rax * 8], r12
    inc rax
    cmp rax, [rbx + 16]
    jb .Lchan_send_tail_ok
    xor eax, eax
.Lchan_send_tail_ok:
    mov [rbx + 40], rax
    inc qword ptr [rbx + 24]
    inc qword ptr [rbx + 56]
    mov rdi, rbx
    call yev_chan_unlock
    lea rdi, [rbx + 56]
    mov esi, 1
    call yev_chan_futex_wake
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
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
# ---- recv: rdi = channel, rsi = blocking ----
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
    mov rbx, rdi
    mov r12, rsi
    mov rdi, rbx
    call yev_chan_lock
.Lchan_recv_loop:
    cmp qword ptr [rbx + 24], 0
    ja .Lchan_recv_dequeue
    cmp qword ptr [rbx + 8], 0
    jne .Lchan_recv_none
    test r12, r12
    jz .Lchan_recv_none
    mov r13, [rbx + 56]
    mov rdi, rbx
    call yev_chan_unlock
    lea rdi, [rbx + 56]
    mov rsi, r13
    call yev_chan_futex_wait
    mov rdi, rbx
    call yev_chan_lock
    jmp .Lchan_recv_loop
.Lchan_recv_dequeue:
    mov rax, [rbx + 32]
    lea rcx, [rbx + 64]
    mov r12, [rcx + rax * 8]
    mov qword ptr [rcx + rax * 8], 0
    inc rax
    cmp rax, [rbx + 16]
    jb .Lchan_recv_head_ok
    xor eax, eax
.Lchan_recv_head_ok:
    mov [rbx + 32], rax
    dec qword ptr [rbx + 24]
    inc qword ptr [rbx + 48]
    mov rdi, rbx
    call yev_chan_unlock
    lea rdi, [rbx + 48]
    mov esi, 1
    call yev_chan_futex_wake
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
    pop r13
    pop r12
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

/// The syscall runtime's bump/free-list allocator is not thread-safe;
/// when a program spawns threads or uses channels, wrap it (the base
/// definitions are renamed to `*_unlocked` in `emit_asm`) in the same
/// futex mutex so concurrent allocation/free cannot corrupt the heap.
/// The libc runtime's calloc/free are already thread-safe.
/// pthread-based spawn/join for the libc runtime, replacing its
/// clone+futex version in `emit_asm`. A raw `clone` child shares the
/// parent's TLS, so concurrent `calloc`/`free` from a spawned thread
/// and the main thread races glibc's per-thread cache and corrupts
/// the heap once channels make allocation genuinely concurrent.
/// Handle box: { done, result, closure, pthread_t, is_float }.
const SPAWN_PTHREAD_ASM_X86: &str = r#"
# ---- spawn/join over pthreads (libc runtime) ----
yev_rt_thread_main:
    push rbx
    mov rbx, rdi
    mov rdi, [rbx + 16]
    mov rax, [rdi]
    call rax
    cmp qword ptr [rbx + 32], 0
    je .Lw6p_child_int
    movq rax, xmm0
.Lw6p_child_int:
    mov [rbx + 8], rax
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
    mov rbx, rdi
    mov edi, 40
    call yev_rt_alloc_zero
    mov r12, rax
    mov [r12 + 16], rbx
    mov [r12 + 32], r13
    lea rdi, [r12 + 24]
    xor esi, esi
    lea rdx, [rip + yev_rt_thread_main]
    mov rcx, r12
    call pthread_create@PLT
    test eax, eax
    jnz .Lw6p_spawn_fail
    mov rax, r12
    jmp .Lw6p_spawn_ret
.Lw6p_spawn_fail:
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
    pop rbx
    ret
.Lw6p_join_zero:
    xor eax, eax
    pop rbx
    ret

"#;

const ALLOC_LOCK_ASM_X86: &str = r#"
    .section .bss
    .align 8
yev_alloc_mutex: .zero 8
    .text
    .globl yev_rt_alloc_zero
yev_rt_alloc_zero:
    push rbx
    mov rbx, rdi
    lea rdi, [rip + yev_alloc_mutex]
    call yev_chan_lock
    mov rdi, rbx
    call yev_rt_alloc_zero_unlocked
    mov rbx, rax
    lea rdi, [rip + yev_alloc_mutex]
    call yev_chan_unlock
    mov rax, rbx
    pop rbx
    ret
yev_rt_free:
    push rbx
    mov rbx, rdi
    lea rdi, [rip + yev_alloc_mutex]
    call yev_chan_lock
    mov rdi, rbx
    call yev_rt_free_unlocked
    lea rdi, [rip + yev_alloc_mutex]
    call yev_chan_unlock
    pop rbx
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
    let mut out = String::from("    .intel_syntax noprefix\n    .text\n");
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
        }
        Runtime::Syscall => {
            if uses_threads {
                let renamed = RUNTIME_ASM_SYSCALL
                    .replacen(
                        "\nyev_rt_alloc_zero:\n",
                        "\nyev_rt_alloc_zero_unlocked:\n",
                        1,
                    )
                    .replacen("\nyev_rt_free:\n", "\nyev_rt_free_unlocked:\n", 1);
                assert!(
                    renamed.contains("yev_rt_alloc_zero_unlocked:")
                        && renamed.contains("yev_rt_free_unlocked:"),
                    "syscall runtime allocator definitions not found for thread-safe wrapping"
                );
                out.push_str(&renamed);
                // The mutex helpers live in the channel runtime;
                // include it whenever threads may allocate.
                out.push_str(CHANNEL_ASM_X86);
                out.push_str(ALLOC_LOCK_ASM_X86);
            } else {
                out.push_str(RUNTIME_ASM_SYSCALL);
            }
        }
    }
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
                } else {
                    self.load_temp(*a, "rax");
                    self.line("mov rcx, -9223372036854775808");
                    self.line("cmp rax, rcx");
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
            Inst::DropLocal(l, ty) => {
                self.line(format!("mov rdi, {}", self.slot_local(*l)));
                let rt = match ty {
                    Type::Str => "yev_rt_drop_string",
                    Type::List(_) => "yev_rt_drop_list",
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

    fn gen_bin(&mut self, t: Temp, op: BinOp, a: Temp, b: Temp, operand_ty: &Type) {
        let is_float = *operand_ty == Type::Float;
        let is_cmp = matches!(
            op,
            BinOp::Eq | BinOp::NotEq | BinOp::Lt | BinOp::Le | BinOp::Gt | BinOp::Ge
        );
        if is_float {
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
        self.load_temp(a, "rax");
        self.load_temp(b, "rcx");
        match op {
            BinOp::Add => {
                self.line("add rax, rcx");
                self.line("jo yev_rt_overflow");
            }
            BinOp::Sub => {
                self.line("sub rax, rcx");
                self.line("jo yev_rt_overflow");
            }
            BinOp::Mul => {
                self.line("imul rax, rcx");
                self.line("jo yev_rt_overflow");
            }
            BinOp::Div | BinOp::Mod => {
                self.line("test rcx, rcx");
                self.line("jz yev_rt_div_zero");
                self.div_counter += 1;
                let ok_label = format!(".Ldiv_ok_{}_{}", mangle(&self.f.name), self.div_counter);
                self.line("mov r8, -9223372036854775808");
                self.line("cmp rax, r8");
                self.line(format!("jne {ok_label}"));
                self.line("cmp rcx, -1");
                self.line("je yev_rt_overflow");
                self.out.push_str(&format!("{ok_label}:\n"));
                self.line("cqo");
                self.line("idiv rcx");
                if op == BinOp::Mod {
                    self.line("mov rax, rdx");
                }
            }
            BinOp::And | BinOp::BitAnd => self.line("and rax, rcx"),
            BinOp::Or | BinOp::BitOr => self.line("or rax, rcx"),
            BinOp::BitXor => self.line("xor rax, rcx"),
            BinOp::Shl | BinOp::Shr => {
                self.line("cmp rcx, 64");
                self.line("jae yev_rt_shift_overflow");
                self.line(if op == BinOp::Shl {
                    "shl rax, cl"
                } else {
                    "sar rax, cl"
                });
            }
            _ if is_cmp => {
                self.line("cmp rax, rcx");
                let cc = match op {
                    BinOp::Eq => "sete",
                    BinOp::NotEq => "setne",
                    BinOp::Lt => "setl",
                    BinOp::Le => "setle",
                    BinOp::Gt => "setg",
                    _ => "setge",
                };
                self.line(format!("{cc} al"));
                self.line("movzx eax, al");
            }
            _ => {}
        }
        self.store_temp(t, "rax");
    }
}

// keep HashMap import used if temp_types iteration changes
#[allow(dead_code)]
fn _unused(_: &HashMap<Temp, Type>) {}
