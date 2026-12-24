//! AArch64 code generation from YIR (M6 Android target).
//! Emits GNU assembly for aarch64-linux-android (bionic libc runtime).
//! Same slot model as x86-64: every value one 8-byte slot, heap values
//! are pointers. Args x0-x7 / d0-d7, return x0 / d0.

use crate::ast::BinOp;
use crate::checker::Type;
use crate::codegen::mangle;
use crate::yir::{Inst, Local, Temp, YirFn, YirModule};

const RUNTIME_ASM: &str = include_str!("../runtime/yev_rt_aarch64.s");

/// Bounded MPMC channel runtime (AArch64), same state layout and
/// futex protocol as the x86-64 version in codegen.rs. Uses the raw
/// futex syscall (98) so no pthread mutex/cond layout is embedded;
/// works on Linux and Android (bionic) alike.
const CHANNEL_ASM_AARCH64: &str = r#"
    .text
// futex mutex: x0 = address of i32 word (0 free, 1 held, 2 contended)
yev_chan_lock:
    mov x9, x0
    mov w10, 1
.Lchan_lock_try:
    ldaxr w11, [x9]
    cbnz w11, .Lchan_lock_contended
    stlxr w12, w10, [x9]
    cbnz w12, .Lchan_lock_try
    ret
.Lchan_lock_contended:
    mov w10, 2
.Lchan_lock_loop:
    ldaxr w11, [x9]
    stlxr w12, w10, [x9]
    cbnz w12, .Lchan_lock_loop
    cbz w11, .Lchan_lock_done
    mov x0, x9
    mov x1, 0
    mov x2, 2
    mov x3, 0
    mov x8, 98
    svc 0
    b .Lchan_lock_loop
.Lchan_lock_done:
    ret
yev_chan_unlock:
    mov x9, x0
    mov w10, 0
.Lchan_unlock_loop:
    ldaxr w11, [x9]
    stlxr w12, w10, [x9]
    cbnz w12, .Lchan_unlock_loop
    cmp w11, 2
    b.ne .Lchan_unlock_done
    mov x0, x9
    mov x1, 1
    mov x2, 1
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
    cmp x19, 1
    b.lt .Lchan_bad_cap
    mov x9, 1048576
    cmp x19, x9
    b.gt .Lchan_bad_cap
    lsl x0, x19, 3
    add x0, x0, 64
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
.Lchan_bad_cap_msg: .asciz "channel capacity must be between 1 and 1048576"
    .text
// send: x0 = channel, x1 = value, x2 = blocking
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
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    mov x0, x19
    bl yev_chan_lock
.Lchan_send_loop:
    ldr x9, [x19, 8]
    cbnz x9, .Lchan_send_reject
    ldr x9, [x19, 24]
    ldr x10, [x19, 16]
    cmp x9, x10
    b.lo .Lchan_send_enqueue
    cbz x21, .Lchan_send_reject
    ldr x22, [x19, 48]
    mov x0, x19
    bl yev_chan_unlock
    add x0, x19, 48
    mov x1, x22
    bl yev_chan_futex_wait
    mov x0, x19
    bl yev_chan_lock
    b .Lchan_send_loop
.Lchan_send_enqueue:
    ldr x9, [x19, 40]
    add x10, x19, 64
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
    ldr x9, [x19, 56]
    add x9, x9, 1
    str x9, [x19, 56]
    mov x0, x19
    bl yev_chan_unlock
    add x0, x19, 56
    mov x1, 1
    bl yev_chan_futex_wake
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
    ldp x29, x30, [sp], 48
    ret
// recv: x0 = channel, x2 = blocking
    .globl yev_rt_channel_recv
yev_rt_channel_recv:
    mov x2, 1
    b yev_chan_recv_common
    .globl yev_rt_channel_try_recv
yev_rt_channel_try_recv:
    mov x2, 0
    b yev_chan_recv_common
yev_chan_recv_common:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x2
    mov x0, x19
    bl yev_chan_lock
.Lchan_recv_loop:
    ldr x9, [x19, 24]
    cbnz x9, .Lchan_recv_dequeue
    ldr x9, [x19, 8]
    cbnz x9, .Lchan_recv_none
    cbz x20, .Lchan_recv_none
    ldr x21, [x19, 56]
    mov x0, x19
    bl yev_chan_unlock
    add x0, x19, 56
    mov x1, x21
    bl yev_chan_futex_wait
    mov x0, x19
    bl yev_chan_lock
    b .Lchan_recv_loop
.Lchan_recv_dequeue:
    ldr x9, [x19, 32]
    add x10, x19, 64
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
    ldr x9, [x19, 48]
    add x9, x9, 1
    str x9, [x19, 48]
    mov x0, x19
    bl yev_chan_unlock
    add x0, x19, 48
    mov x1, 1
    bl yev_chan_futex_wake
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
    ldp x29, x30, [sp], 48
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
// field reads under the mutex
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
}

pub fn emit_asm_aarch64(module: &YirModule) -> String {
    let mut out = String::from("    .text\n");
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
    out.push_str(RUNTIME_ASM);
    let uses_channels = module.fns.iter().any(|f| {
        f.insts.iter().any(
            |i| matches!(i, Inst::RtCall(_, name, _, _) if name.starts_with("yev_rt_channel_")),
        )
    });
    if uses_channels {
        out.push_str(CHANNEL_ASM_AARCH64);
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
        self.frame() - 16 - index * 8
    }
    fn load_slot(&mut self, index: usize, reg: &str) {
        let pos = self.slot_pos(index);
        if pos <= 32760 {
            self.line(format!("ldr {reg}, [sp, {pos}]"));
        } else {
            self.line(format!("mov x9, {pos}"));
            self.line("add x9, sp, x9");
            self.line(format!("ldr {reg}, [x9]"));
        }
    }
    fn store_slot(&mut self, index: usize, reg: &str) {
        let pos = self.slot_pos(index);
        if pos <= 32760 {
            self.line(format!("str {reg}, [sp, {pos}]"));
        } else {
            self.line(format!("mov x9, {pos}"));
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
            self.line(format!("mov x9, {frame}"));
            self.line("sub sp, sp, x9");
        }
        self.line("stp x29, x30, [sp]");
        if frame - 16 <= 4095 {
            self.line(format!("add x29, sp, {}", frame - 16));
        } else {
            self.line(format!("mov x9, {}", frame - 16));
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
                self.line(format!("ldr x0, ={n}"));
                self.store_temp(*t, "x0");
            }
            Inst::ConstBool(t, b) => {
                self.line(format!("mov x0, {}", if *b { 1 } else { 0 }));
                self.store_temp(*t, "x0");
            }
            Inst::ConstFloat(t, n) => {
                self.line(format!("ldr x0, ={}", n.to_bits() as i64));
                self.store_temp(*t, "x0");
            }
            Inst::ConstStr(t, s) => {
                let label = format!(".Lyev_str_{}", self.string_counter);
                self.string_counter += 1;
                self.strings.push((label.clone(), s.clone()));
                self.line(format!("adrp x0, {label}"));
                self.line(format!("add x0, x0, :lo12:{label}"));
                self.line(format!("mov x1, {}", s.len()));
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
                    self.line(format!("mov x0, {pos}"));
                    self.line("add x0, sp, x0");
                }
                self.store_temp(*t, "x0");
            }
            Inst::AllocBox(t, slots) => {
                self.line(format!("mov x0, {}", slots * 8));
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
                } else {
                    self.load_temp(*a, "x0");
                    self.line("ldr x1, =-9223372036854775808");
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
            Inst::DropLocal(l, ty) => {
                self.load_local(*l, "x0");
                let rt = match ty {
                    Type::Str => "yev_rt_drop_string",
                    Type::List(_) => "yev_rt_drop_list",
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
                let frame = self.frame();
                self.line("ldp x29, x30, [sp]");
                if frame <= 4095 {
                    self.line(format!("add sp, sp, {frame}"));
                } else {
                    self.line(format!("mov x9, {frame}"));
                    self.line("add sp, sp, x9");
                }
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
        self.load_temp(a, "x0");
        self.load_temp(b, "x1");
        match op {
            BinOp::Add => {
                self.line("adds x0, x0, x1");
                self.line("b.vs yev_rt_overflow");
            }
            BinOp::Sub => {
                self.line("subs x0, x0, x1");
                self.line("b.vs yev_rt_overflow");
            }
            BinOp::Mul => {
                self.line("mul x2, x0, x1");
                self.line("smulh x3, x0, x1");
                self.line("asr x4, x2, 63");
                self.line("cmp x3, x4");
                self.line("b.ne yev_rt_overflow");
                self.line("mov x0, x2");
            }
            BinOp::Div | BinOp::Mod => {
                self.div_counter += 1;
                let ok = format!(".Ldiv_ok_{}_{}", mangle(&self.f.name), self.div_counter);
                self.line("cbz x1, yev_rt_div_zero");
                self.line("ldr x2, =-9223372036854775808");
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
            }
            BinOp::And | BinOp::BitAnd => self.line("and x0, x0, x1"),
            BinOp::Or | BinOp::BitOr => self.line("orr x0, x0, x1"),
            BinOp::BitXor => self.line("eor x0, x0, x1"),
            BinOp::Shl | BinOp::Shr => {
                self.line("cmp x1, 64");
                self.line("b.hs yev_rt_shift_overflow");
                self.line(if op == BinOp::Shl {
                    "lsl x0, x0, x1"
                } else {
                    "asr x0, x0, x1"
                });
            }
            _ if is_cmp => {
                self.line("cmp x0, x1");
                let cc = match op {
                    BinOp::Eq => "eq",
                    BinOp::NotEq => "ne",
                    BinOp::Lt => "lt",
                    BinOp::Le => "le",
                    BinOp::Gt => "gt",
                    _ => "ge",
                };
                self.line(format!("cset x0, {cc}"));
            }
            _ => {}
        }
        self.store_temp(t, "x0");
    }
}
