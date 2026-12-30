//! YIR 0.1 lowering (M2): AST -> structured YIR -> text + verifier.
//! Temps are SSA (%n defined once); locals are slots (alloc/store/load),
//! which keeps control flow simple while the verifier enforces the
//! frozen rules that are checkable at this stage.

use crate::ast::*;
use crate::checker::{
    associated_const, conversion_target, num_method, num_method_ret, num_method_takes_arg,
    num_value_type, AssocConst, Checker, NumMethod, Type,
};
use crate::diag::Span;
use std::collections::{HashMap, HashSet};

pub type Temp = usize;
pub type Local = usize;

#[derive(Clone, Debug)]
pub enum Inst {
    Label(String),
    ConstInt(Temp, i64),
    ConstFloat(Temp, f64),
    /// Float32 constant; stored in the slot as its IEEE-754 bit
    /// pattern in the low 32 bits, high bits zero. All other
    /// numeric literals use `ConstInt` with the slot
    /// representation of their type (sign/zero-extended).
    ConstFloat32(Temp, f32),
    ConstBool(Temp, bool),
    ConstStr(Temp, String),
    LoadLocal(Temp, Local),
    StoreLocal(Local, Temp),
    // IR completeness: handled by codegen/opt;
    // lowering emits the Cast/address forms today.
    #[allow(dead_code)]
    AddrLocal(Temp, Local),
    Bin(Temp, BinOp, Temp, Temp, Type),
    /// Wrapping integer arithmetic (`wrapping_add` etc.):
    /// result reduced modulo 2^bits, never traps. Only
    /// Add/Sub/Mul on integer types.
    BinWrap(Temp, BinOp, Temp, Temp, Type),
    /// Overflow predicate for checked/saturating arithmetic:
    /// `true` iff the checked operation would trap. Only
    /// Add/Sub/Mul on integer types; result is Bool.
    BinOverflow(Temp, BinOp, Temp, Temp, Type),
    Neg(Temp, Temp, Type),
    Not(Temp, Temp),
    // IR completeness: handled by codegen/opt;
    // lowering emits the Cast/address forms today.
    #[allow(dead_code)]
    ToFloat(Temp, Temp),
    // IR completeness: handled by codegen/opt;
    // lowering emits the Cast/address forms today.
    #[allow(dead_code)]
    ToInt(Temp, Temp),
    /// Checked explicit conversion between numeric types (and
    /// Char <-> integer): overflow, NaN/infinity to integer and
    /// invalid Char codepoints panic at runtime.
    Convert(Temp, Temp, Type, Type),
    Call(Temp, String, Vec<Temp>, Vec<Type>, Type),
    FnAddr(Temp, String),
    CallIndirect(Temp, Temp, Vec<Temp>, Vec<Type>, Type),
    /// Direct function-pointer call (dyn dispatch):
    /// callee temp holds the code address itself.
    CallPtr(Temp, Temp, Vec<Temp>, Vec<Type>, Type),
    RtCall(Temp, &'static str, Vec<Temp>, Type),
    AllocBox(Temp, usize), // zeroed heap box of N 8-byte slots
    FieldLoad(Temp, Temp, usize, Type),
    FieldStore(Temp, usize, Temp),
    // IR completeness: handled by codegen/opt;
    // lowering emits the Cast/address forms today.
    #[allow(dead_code)]
    FieldAddr(Temp, Temp, usize),
    DropLocal(Local, Type),
    /// Static field cell load/store (`Owner$field` global
    /// slot, one 8-byte word like every value).
    GlobalLoad(Temp, String, Type),
    GlobalStore(String, Temp),
    Br(String),
    BrCond(Temp, String, String),
    Ret(Option<Temp>, Type),
}

#[derive(Clone, Debug)]
pub struct YirFn {
    pub name: String,
    pub line: usize,
    pub params: Vec<(Local, Type)>,
    pub ret: Type,
    pub locals: Vec<Type>,
    pub temp_types: HashMap<Temp, Type>,
    pub insts: Vec<Inst>,
    /// `inline` = 1, `noinline` = -1, neither = 0.
    pub inline_hint: i8,
    /// Declared `tailrec`: self tail calls become a loop.
    pub tailrec: bool,
}

#[derive(Clone, Debug)]
pub struct YirModule {
    pub fns: Vec<YirFn>,
}

pub fn yir_type(ty: &Type) -> &'static str {
    match ty {
        Type::Int => "i64",
        Type::Int8 => "i8",
        Type::Int16 => "i16",
        Type::Int32 => "i32",
        Type::Byte => "u8",
        Type::UInt16 => "u16",
        Type::UInt32 => "u32",
        Type::UInt64 => "u64",
        Type::Float => "f64",
        Type::Float32 => "f32",
        Type::Char => "char",
        Type::Bool => "bool",
        Type::Unit | Type::Never => "unit",
        Type::Ref(_, _) => "ref",
        _ => "ptr",
    }
}

impl YirModule {
    pub fn to_text(&self) -> String {
        let mut out = String::from("; yir 0.1\ntarget x86_64-unknown-linux-gnu\n");
        for f in &self.fns {
            out.push('\n');
            let params: Vec<String> = f
                .params
                .iter()
                .map(|(l, t)| format!("{} %l{}", yir_type(t), l))
                .collect();
            out.push_str(&format!(
                "fn @{}({}) -> {} {{\n",
                f.name,
                params.join(", "),
                yir_type(&f.ret)
            ));
            for inst in &f.insts {
                out.push_str(&inst_text(inst, &f.temp_types));
                out.push('\n');
            }
            out.push_str("}\n");
        }
        out
    }

    /// Verifier for the frozen YIR rules checkable on structured YIR:
    /// SSA single definition, use after definition (program order),
    /// block terminators, checked arithmetic only (by construction),
    /// runtime-call whitelist, no returning a `ref`.
    pub fn verify(&self) -> Result<(), String> {
        const RT_WHITELIST: &[&str] = &[
            "yev_rt_simd_add_i64x2",
            "yev_rt_simd_sub_i64x2",
            "yev_rt_simd_add_f64x2",
            "yev_rt_simd_sub_f64x2",
            "yev_rt_simd_mul_f64x2",
            "yev_rt_sanitize_ptr",
            "yev_rt_string_from",
            "yev_rt_string_concat",
            "yev_rt_string_eq",
            "yev_rt_string_len",
            "yev_rt_list_new",
            "yev_rt_list_push",
            "yev_rt_list_len",
            "yev_rt_list_get",
            "yev_rt_list_set",
            "yev_rt_list_elem_ptr",
            "yev_rt_print_int",
            "yev_rt_print_uint",
            "yev_rt_eprint_uint",
            "yev_rt_uint_to_string",
            "yev_rt_print_float",
            "yev_rt_print_bool",
            "yev_rt_print_string",
            "yev_rt_panic",
            "yev_rt_drop_string",
            "yev_rt_drop_list",
            "yev_rt_drop_box",
            "yev_rt_read_file",
            "yev_rt_tcp_connect",
            "yev_rt_tcp_send",
            "yev_rt_tcp_recv",
            "yev_rt_tcp_close",
            "yev_rt_os_random",
            "yev_rt_write_file",
            "yev_rt_arg_count",
            "yev_rt_arg",
            "yev_rt_exit",
            "yev_rt_string_byte_at",
            "yev_rt_string_slice",
            "yev_rt_string_escape_debug",
            "yev_rt_eprint_int",
            "yev_rt_eprint_float",
            "yev_rt_eprint_bool",
            "yev_rt_eprint_string",
            "yev_rt_int_to_string",
            "yev_rt_float_to_string",
            "yev_rt_bool_to_string",
            "yev_rt_string_clone",
            "yev_rt_input",
            "yev_rt_env",
            "yev_rt_time_ms",
            "yev_rt_monotonic_ms",
            "yev_rt_sleep_ms",
            "yev_rt_file_exists",
            "yev_rt_append_file",
            "yev_rt_remove_file",
            "yev_rt_char_string",
            "yev_rt_byte_string",
            "yev_rt_tcp_listen",
            "yev_rt_tcp_accept",
            "yev_rt_udp_bind",
            "yev_rt_udp_connect",
            "yev_rt_udp_send",
            "yev_rt_udp_send_to",
            "yev_rt_udp_recv",
            "yev_rt_udp_recv_from",
            "yev_rt_udp_peer_host",
            "yev_rt_udp_peer_port",
            "yev_rt_udp_close",
            "yev_rt_udp_local_port",
            "yev_rt_tcp_set_timeout",
            "yev_rt_udp_set_timeout",
            "yev_rt_net_resolve",
            "yev_rt_net_parse_ip",
            "yev_rt_net_last_error",
            "yev_rt_net_error_string",
            "yev_rt_net_hostname",
            "yev_rt_tcp_connect_timeout",
            "yev_rt_tcp_listen_addr",
            "yev_rt_tcp_listen6",
            "yev_rt_tcp_accept_timeout",
            "yev_rt_tcp_peer_host",
            "yev_rt_tcp_peer_port",
            "yev_rt_tcp_local_host",
            "yev_rt_tcp_local_port",
            "yev_rt_tcp_recv_n",
            "yev_rt_tcp_shutdown",
            "yev_rt_tcp_set_read_timeout",
            "yev_rt_tcp_set_write_timeout",
            "yev_rt_udp_set_read_timeout",
            "yev_rt_udp_set_write_timeout",
            "yev_rt_tcp_set_nodelay",
            "yev_rt_tcp_get_nodelay",
            "yev_rt_tcp_set_keepalive",
            "yev_rt_tcp_get_keepalive",
            "yev_rt_tcp_set_keepalive_params",
            "yev_rt_udp_bind_addr",
            "yev_rt_udp_bind6",
            "yev_rt_udp_bind_reuse_addr",
            "yev_rt_udp_local_host",
            "yev_rt_udp_disconnect",
            "yev_rt_udp_peek",
            "yev_rt_udp_set_broadcast",
            "yev_rt_udp_get_broadcast",
            "yev_rt_udp_set_ttl",
            "yev_rt_udp_set_ecn",
            "yev_rt_udp_get_ecn",
            "yev_rt_udp_set_recv_ecn",
            "yev_rt_udp_recv_from_ecn",
            "yev_rt_udp_last_recv_ecn",
            "yev_rt_udp_get_ttl",
            "yev_rt_udp_set_multicast_ttl",
            "yev_rt_udp_set_multicast_loop",
            "yev_rt_udp_join_multicast",
            "yev_rt_udp_leave_multicast",
            "yev_rt_sock_set_recv_buffer",
            "yev_rt_sock_set_send_buffer",
            "yev_rt_sock_get_recv_buffer",
            "yev_rt_sock_get_send_buffer",
            "yev_rt_sock_set_reuseaddr",
            "yev_rt_sock_get_reuseaddr",
            "yev_rt_net_clear_error",
            "yev_rt_net_idna_to_ascii",
            "yev_rt_net_search_domains",
            "yev_rt_net_dnssec_last_status",
            "yev_rt_tcp_connect_happy",
            "yev_rt_tcp_connect_start",
            "yev_rt_sock_connect_result",
            "yev_rt_tcp_connect_deadline",
            "yev_rt_tcp_accept_deadline",
            "yev_rt_sock_poll",
            "yev_rt_sock_poll_cancel",
            "yev_rt_net_cancel_new",
            "yev_rt_net_cancel_signal",
            "yev_rt_sock_set_nonblocking",
            "yev_rt_sock_get_nonblocking",
            "yev_rt_sock_set_read_deadline",
            "yev_rt_sock_set_write_deadline",
            "yev_rt_udp_shutdown",
            "yev_rt_udp_recv_trunc",
            "yev_rt_udp_last_datagram_len",
            "yev_rt_tcp_send_parts",
            "yev_rt_udp_send_parts",
            "yev_rt_udp_send_batch",
            "yev_rt_udp_recv_batch",
            "yev_rt_sock_set_reuseport",
            "yev_rt_sock_get_reuseport",
            "yev_rt_sock_set_v6only",
            "yev_rt_sock_get_v6only",
            "yev_rt_sock_set_linger",
            "yev_rt_sock_get_linger",
            "yev_rt_tcp_info",
            "yev_rt_tcp_set_quickack",
            "yev_rt_tcp_get_quickack",
            "yev_rt_tcp_set_cork",
            "yev_rt_udp_join_multicast_if",
            "yev_rt_udp_leave_multicast_if",
            "yev_rt_udp_join_source_multicast",
            "yev_rt_udp_leave_source_multicast",
            "yev_rt_udp_set_multicast_if",
            "yev_rt_udp_join_multicast6",
            "yev_rt_udp_leave_multicast6",
            "yev_rt_sock_family",
            "yev_rt_net_nss_hosts",
            "yev_rt_net_sort_addresses",
            "yev_rt_net_connect_errors",
            "yev_rt_sock_open",
            "yev_rt_sock_bind",
            "yev_rt_sock_listen",
            "yev_rt_sock_connect",
            "yev_rt_udp_recv_batch_from",
            "yev_rt_rename_file",
            "yev_rt_io_read_file",
            "yev_rt_io_read_range",
            "yev_rt_io_write_file",
            "yev_rt_io_append_file",
            "yev_rt_io_copy_file",
            "yev_rt_io_rename",
            "yev_rt_io_remove",
            "yev_rt_io_mkdir",
            "yev_rt_io_rmdir",
            "yev_rt_io_list_dir",
            "yev_rt_io_stat",
            "yev_rt_io_statvfs",
            "yev_rt_io_watch_open",
            "yev_rt_io_watch_next",
            "yev_rt_io_watch_close",
            "yev_rt_io_chmod",
            "yev_rt_io_open_rw",
            "yev_rt_io_pread",
            "yev_rt_io_pwrite",
            "yev_rt_io_lock_range",
            "yev_rt_io_unlock_range",
            "yev_rt_io_close_fd",
            "yev_rt_io_fsync_fd",
            "yev_rt_io_ftruncate",
            "yev_rt_io_thread_id",
            "yev_rt_proc_run",
            "yev_rt_io_process_run",
            "yev_rt_fsync_file",
            "yev_rt_fsync_dir",
            "yev_rt_list_dir",
            "yev_rt_is_dir",
            "yev_rt_is_symlink",
            "yev_rt_make_dir",
            "yev_rt_remove_dir",
            "yev_rt_file_try_lock",
            "yev_rt_file_unlock",
            "yev_rt_list_pop",
            "yev_rt_list_get_opt",
            "yev_rt_list_remove",
            "yev_rt_list_insert",
            "yev_rt_list_clear",
            "yev_rt_list_resize",
            "yev_rt_list_copy_int",
            "yev_rt_list_fill_range",
            "yev_rt_list_contains_int",
            "yev_rt_list_contains_string",
            "yev_rt_string_contains",
            "yev_rt_string_starts_with",
            "yev_rt_string_ends_with",
            "yev_rt_string_trim",
            "yev_rt_string_upper",
            "yev_rt_string_lower",
            "yev_rt_string_repeat",
            "yev_rt_spawn",
            "yev_rt_join",
            "yev_rt_string_cmp",
            "yev_rt_spawn_float",
            "yev_rt_join_float",
            "yev_rt_channel_new",
            "yev_rt_channel_send",
            "yev_rt_channel_send_float",
            "yev_rt_channel_try_send",
            "yev_rt_channel_try_send_float",
            "yev_rt_channel_recv",
            "yev_rt_channel_try_recv",
            "yev_rt_channel_close",
            "yev_rt_channel_is_closed",
            "yev_rt_channel_len",
            "yev_rt_channel_capacity",
            "yev_rt_channel_poll_begin",
            "yev_rt_channel_poll_end",
            "yev_rt_task_done",
            "yev_rt_recover_new",
            "yev_rt_recover_arm",
            "yev_rt_recover_disarm",
            "yev_rt_recover_kill",
            "yev_rt_recover_message",
            "yev_rt_recover_safepoint",
            "yev_rt_recover_set_reply",
            "yev_rt_recover_close_reply",
        ];
        for f in &self.fns {
            if matches!(f.ret, Type::Ref(_, _)) {
                return Err(format!("fn @{} returns a ref", f.name));
            }
            let mut defined: HashSet<Temp> = HashSet::new();
            let mut need_terminator = true;
            for inst in &f.insts {
                let (def, uses) = inst_def_uses(inst);
                for u in uses {
                    if !defined.contains(&u) {
                        return Err(format!("fn @{}: use of undefined %{}", f.name, u));
                    }
                }
                if let Some(d) = def {
                    if !defined.insert(d) {
                        return Err(format!("fn @{}: %{} defined twice", f.name, d));
                    }
                }
                match inst {
                    Inst::Label(_) => {
                        if need_terminator {
                            // previous block fell through into a label: only
                            // allowed for the entry label at the very start
                            if defined.is_empty() {
                                // entry
                            } else {
                                return Err(format!(
                                    "fn @{}: block without terminator before label",
                                    f.name
                                ));
                            }
                        }
                        need_terminator = true;
                    }
                    Inst::Br(_) | Inst::BrCond(..) | Inst::Ret(..) => {
                        need_terminator = false;
                    }
                    Inst::RtCall(_, name, _, _) => {
                        if !RT_WHITELIST.contains(name) {
                            return Err(format!(
                                "fn @{}: runtime call @{name} not whitelisted",
                                f.name
                            ));
                        }
                        need_terminator = true;
                    }
                    _ => {
                        need_terminator = true;
                    }
                }
            }
            if need_terminator {
                return Err(format!("fn @{}: last block has no terminator", f.name));
            }
        }
        Ok(())
    }
}

fn inst_def_uses(inst: &Inst) -> (Option<Temp>, Vec<Temp>) {
    match inst {
        Inst::Label(_) | Inst::Br(_) | Inst::DropLocal(..) => (None, vec![]),
        Inst::ConstInt(t, _)
        | Inst::ConstFloat(t, _)
        | Inst::ConstFloat32(t, _)
        | Inst::ConstBool(t, _)
        | Inst::ConstStr(t, _)
        | Inst::LoadLocal(t, _)
        | Inst::AddrLocal(t, _)
        | Inst::FnAddr(t, _)
        | Inst::AllocBox(t, _) => (Some(*t), vec![]),
        Inst::StoreLocal(_, t) => (None, vec![*t]),
        Inst::GlobalLoad(t, _, _) => (Some(*t), vec![]),
        Inst::GlobalStore(_, t) => (None, vec![*t]),
        Inst::Bin(t, _, a, b, _)
        | Inst::BinWrap(t, _, a, b, _)
        | Inst::BinOverflow(t, _, a, b, _) => (Some(*t), vec![*a, *b]),
        Inst::Neg(t, a, _)
        | Inst::Not(t, a)
        | Inst::ToFloat(t, a)
        | Inst::ToInt(t, a)
        | Inst::Convert(t, a, _, _) => (Some(*t), vec![*a]),
        Inst::Call(t, _, args, _, _) => (Some(*t), args.clone()),
        Inst::CallIndirect(t, callee, args, _, _) | Inst::CallPtr(t, callee, args, _, _) => {
            let mut uses = vec![*callee];
            uses.extend(args.iter().copied());
            (Some(*t), uses)
        }
        Inst::RtCall(t, _, args, _) => (Some(*t), args.clone()),
        Inst::FieldLoad(t, base, _, _) => (Some(*t), vec![*base]),
        Inst::FieldStore(base, _, val) => (None, vec![*base, *val]),
        Inst::FieldAddr(t, base, _) => (Some(*t), vec![*base]),
        Inst::BrCond(c, _, _) => (None, vec![*c]),
        Inst::Ret(t, _) => (None, t.iter().copied().collect()),
    }
}

fn inst_text(inst: &Inst, temp_types: &HashMap<Temp, Type>) -> String {
    let ty = |t: &Temp| temp_types.get(t).map(|x| yir_type(x)).unwrap_or("ptr");
    match inst {
        Inst::Label(l) => format!("{l}:"),
        Inst::ConstInt(t, n) => format!("  %{t} = const i64 {n}"),
        Inst::ConstFloat(t, n) => format!("  %{t} = const f64 {n}"),
        Inst::ConstFloat32(t, n) => format!("  %{t} = const f32 {n}"),
        Inst::ConstBool(t, b) => format!("  %{t} = const bool {b}"),
        Inst::ConstStr(t, s) => format!("  %{t} = const.str {s:?}"),
        Inst::LoadLocal(t, l) => format!("  %{t} = load {} %l{l}", ty(t)),
        Inst::StoreLocal(l, t) => format!("  store {} %{t}, %l{l}", ty(t)),
        Inst::AddrLocal(t, l) => format!("  %{t} = borrow %l{l}"),
        Inst::Bin(t, op, a, b, operand_ty) => {
            let name = match (op, operand_ty) {
                (BinOp::Add, t) if t.is_integer() => "add.checked",
                (BinOp::Sub, t) if t.is_integer() => "sub.checked",
                (BinOp::Mul, t) if t.is_integer() => "mul.checked",
                (BinOp::Div, t) if t.is_integer() => "div.checked",
                (BinOp::Mod, t) if t.is_integer() => "rem.checked",
                (BinOp::Add, t) if t.is_float() => "fadd",
                (BinOp::Sub, t) if t.is_float() => "fsub",
                (BinOp::Mul, t) if t.is_float() => "fmul",
                (BinOp::Div, t) if t.is_float() => "fdiv",
                (BinOp::Mod, t) if t.is_float() => "frem",
                (BinOp::Eq, _) => "cmp.eq",
                (BinOp::NotEq, _) => "cmp.ne",
                (BinOp::Lt, _) => "cmp.lt",
                (BinOp::Le, _) => "cmp.le",
                (BinOp::Gt, _) => "cmp.gt",
                (BinOp::Ge, _) => "cmp.ge",
                (BinOp::And, _) => "and",
                (BinOp::Or, _) => "or",
                (BinOp::BitAnd, _) => "bitand",
                (BinOp::BitOr, _) => "bitor",
                (BinOp::BitXor, _) => "bitxor",
                (BinOp::Shl, _) => "shl",
                (BinOp::Shr, _) => "shr.checked",
                _ => "binop",
            };
            format!("  %{t} = {name} {} %{a}, %{b}", yir_type(operand_ty))
        }
        Inst::BinWrap(t, op, a, b, operand_ty) => {
            let name = match op {
                BinOp::Add => "add.wrapping",
                BinOp::Sub => "sub.wrapping",
                BinOp::Mul => "mul.wrapping",
                _ => "binop.wrapping",
            };
            format!("  %{t} = {name} {} %{a}, %{b}", yir_type(operand_ty))
        }
        Inst::BinOverflow(t, op, a, b, operand_ty) => {
            let name = match op {
                BinOp::Add => "add.overflow",
                BinOp::Sub => "sub.overflow",
                BinOp::Mul => "mul.overflow",
                _ => "binop.overflow",
            };
            format!("  %{t} = {name} {} %{a}, %{b}", yir_type(operand_ty))
        }
        Inst::Neg(t, a, operand_ty) => {
            let name = if operand_ty.is_float() {
                "fneg"
            } else {
                "neg.checked"
            };
            format!("  %{t} = {name} {} %{a}", yir_type(operand_ty))
        }
        Inst::Not(t, a) => format!("  %{t} = not bool %{a}"),
        Inst::ToFloat(t, a) => format!("  %{t} = i64.to.f64 %{a}"),
        Inst::ToInt(t, a) => format!("  %{t} = f64.to.i64 %{a}"),
        Inst::Convert(t, a, from, to) => format!(
            "  %{t} = convert.checked {}.to.{} %{a}",
            yir_type(from),
            yir_type(to)
        ),
        Inst::Call(t, name, args, _, ret) => {
            let args: Vec<String> = args.iter().map(|a| format!("%{a}")).collect();
            format!(
                "  %{t} = call @{name}({}) -> {}",
                args.join(", "),
                yir_type(ret)
            )
        }
        Inst::RtCall(t, name, args, ret) => {
            let args: Vec<String> = args.iter().map(|a| format!("%{a}")).collect();
            format!(
                "  %{t} = call.rt @{name}({}) -> {}",
                args.join(", "),
                yir_type(ret)
            )
        }
        Inst::AllocBox(t, slots) => format!("  %{t} = alloc {slots}"),
        Inst::FnAddr(t, name) => format!("  %{t} = fn.addr @{name}"),
        Inst::CallIndirect(t, callee, args, _, ret) => {
            let args: Vec<String> = args.iter().map(|a| format!("%{a}")).collect();
            format!(
                "  %{t} = call.indirect %{callee}({}) -> {}",
                args.join(", "),
                yir_type(ret)
            )
        }
        Inst::CallPtr(t, callee, args, _, ret) => {
            let args: Vec<String> = args.iter().map(|a| format!("%{a}")).collect();
            format!(
                "  %{t} = call.ptr %{callee}({}) -> {}",
                args.join(", "),
                yir_type(ret)
            )
        }
        Inst::FieldLoad(t, base, idx, fty) => {
            format!("  %{t} = field.load {} %{base}, {idx}", yir_type(fty))
        }
        Inst::FieldStore(base, idx, val) => format!("  field.store %{base}, {idx}, %{val}"),
        Inst::FieldAddr(t, base, idx) => format!("  %{t} = field.ptr %{base}, {idx}"),
        Inst::DropLocal(l, ty) => format!("  drop {} %l{l}", yir_type(ty)),
        Inst::GlobalLoad(t, name, ty) => {
            format!("  %{t} = global.load {} @{name}", yir_type(ty))
        }
        Inst::GlobalStore(name, v) => format!("  global.store @{name}, %{v}"),
        Inst::Br(l) => format!("  br {l}"),
        Inst::BrCond(c, a, b) => format!("  br.cond bool %{c}, {a}, {b}"),
        Inst::Ret(Some(t), rty) => format!("  ret {} %{t}", yir_type(rty)),
        Inst::Ret(None, _) => "  ret unit".to_string(),
    }
}

// ---------- lowering ----------

#[derive(Clone)]
struct LocalInfo {
    id: Local,
    ty: Type,
    moved: bool,
    drop_owned: bool,
}

enum PreparedPlace {
    Local {
        name: String,
        id: Local,
        ty: Type,
        drop_owned: bool,
        moved: bool,
    },
    Field {
        base_t: Temp,
        idx: usize,
        ty: Type,
    },
    Index {
        base_t: Temp,
        idx_t: Temp,
        ty: Type,
    },
    /// User-type index place (closure17-e): load calls
    /// `get`, store calls `set`. Base and index are
    /// evaluated once, in `prepare_place`.
    UserIndex {
        base_t: Temp,
        base_ty: Type,
        idx_t: Temp,
        ty: Type,
    },
    /// Computed property: load calls the getter, store calls the
    /// setter. The base is evaluated once, in `prepare_place`.
    Property {
        base_t: Temp,
        base_ty: Type,
        name: String,
        ty: Type,
        /// `super.prop`: call the parent accessor directly,
        /// without dynamic dispatch.
        direct: bool,
    },
    /// Static field cell (`Owner::field`).
    Global {
        name: String,
        ty: Type,
    },
    Invalid,
}

impl PreparedPlace {
    fn ty(&self) -> Type {
        match self {
            PreparedPlace::Local { ty, .. }
            | PreparedPlace::Field { ty, .. }
            | PreparedPlace::Property { ty, .. }
            | PreparedPlace::Global { ty, .. }
            | PreparedPlace::Index { ty, .. }
            | PreparedPlace::UserIndex { ty, .. } => ty.clone(),
            PreparedPlace::Invalid => Type::Error,
        }
    }
}

struct Lower<'a> {
    checker: &'a mut Checker,
    subst: HashMap<String, Type>,
    const_exprs: HashMap<String, Expr>,
    insts: Vec<Inst>,
    locals: Vec<Type>,
    temp_types: HashMap<Temp, Type>,
    /// Closure57-a: temps holding a shared handle (class/fn/dyn
    /// or other non-Copy value `clone_owned` cannot deep-copy,
    /// e.g. an index/field/for-each read). A local bound to one
    /// must not drop it: the collection/owner still holds it.
    shared_temps: std::collections::HashSet<Temp>,
    next_temp: Temp,
    next_label: usize,
    scopes: Vec<HashMap<String, LocalInfo>>,
    ret_ty: Type,
    self_type: Option<String>,
    /// (label, continue, break, defer-frame depth of the loop
    /// body block, scope depth whose locals drop on exit). A
    /// labeled break/continue targets the matching entry; its
    /// defer depth makes inner scopes' defers run too, and its
    /// scope depth makes locals declared inside the loop (the
    /// loop variable scope included) run their destructors on
    /// break/continue instead of leaking them.
    loops: Vec<(Option<String>, String, String, usize, usize)>,
    /// Generator for-each loops currently being lowered:
    /// (index into `loops`, generator box local, element type).
    /// A `break`/`return`/`?` that leaves such a loop must close
    /// and join its producer; a `continue` that leaves it (to an
    /// outer loop) must too, but continuing the generator loop
    /// itself must not.
    gen_loops: Vec<(usize, Local, Type)>,
    /// Deferred blocks per enclosing block scope, in registration
    /// order; they run LIFO at every exit of that scope.
    defers: Vec<Vec<Block>>,
    /// True while emitting a defer body at an exit point, so a
    /// (checker-rejected) return/break/`?` inside it cannot make
    /// lowering re-emit the same defers forever.
    emitting_defer: bool,
    async_counter: usize,
    lifted: Vec<YirFn>,
    lambda_counter: usize,
    fn_key: String,
    capture_env: Option<(Local, HashMap<String, (usize, Type)>)>,
    /// Result of a leading `super(...)` call: (local holding
    /// the parent-constructor value, parent class). Missing
    /// inherited literal fields load from it.
    super_value: Option<(Local, String)>,
    const_depth: usize,
    /// Set while lowering a `spawn`/`spawn_cancellable` closure
    /// literal: its captures cross a thread boundary and Copy
    /// composites are deep-copied (see `copy_for_thread_boundary`).
    boundary_captures: bool,
    /// Closure72-a: owned method-receiver temporaries to
    /// destroy once the call that borrowed them has
    /// produced its result, keyed by the call span so a
    /// nested call in an argument flushes only its own
    /// receiver. See `register_temp_receiver_drop`.
    pending_temp_drops: Vec<((usize, usize), Temp, Type)>,
}

/// Body of an async spawn wrapper: direct-call `key` (a function or
/// method key, or a captured closure name) with the captured
/// argument names, without spawning again.
/// Body of an async spawn wrapper for a virtual async
/// method: dispatch to the override for the receiver's
/// actual class inside the wrapper thread.
fn virtual_call_expr(owner: &str, method: &str, chosen_key: &str, names: &[String]) -> Expr {
    Expr {
        kind: ExprKind::Call(
            Box::new(Expr {
                kind: ExprKind::Name(format!("$asyncvirtual${owner}${method}${chosen_key}")),
                span: Span::default(),
            }),
            names
                .iter()
                .map(|n| Expr {
                    kind: ExprKind::Name(n.clone()),
                    span: Span::default(),
                })
                .collect(),
        ),
        span: Span::default(),
    }
}

fn direct_call_expr(key: &str, names: &[String]) -> Expr {
    Expr {
        kind: ExprKind::Call(
            Box::new(Expr {
                kind: ExprKind::Name(format!("$asyncdirect${key}")),
                span: Span::default(),
            }),
            names
                .iter()
                .map(|n| Expr {
                    kind: ExprKind::Name(n.clone()),
                    span: Span::default(),
                })
                .collect(),
        ),
        span: Span::default(),
    }
}

/// Body of a `spawn_cancellable` wrapper: a token cancelled
/// before the body starts skips the body entirely, and a token
/// cancelled by the time the body returns discards its result —
/// either way `join()` yields `None`. The body itself stops
/// early by polling the token it captured (or by waiting with
/// `recv_cancellable`/`sleep_cancellable`); its defers run on
/// that normal early return, which is the cleanup guarantee.
fn cancellable_body_expr(token: &str, closure: &str) -> Expr {
    fn name(n: &str) -> Expr {
        Expr {
            kind: ExprKind::Name(n.to_string()),
            span: Span::default(),
        }
    }
    fn is_cancelled(token: &str) -> Expr {
        Expr {
            kind: ExprKind::Call(
                Box::new(Expr {
                    kind: ExprKind::Field(Box::new(name(token)), "is_cancelled".to_string()),
                    span: Span::default(),
                }),
                Vec::new(),
            ),
            span: Span::default(),
        }
    }
    fn none_expr() -> Expr {
        Expr {
            kind: ExprKind::Qualified(vec!["Option".to_string(), "None".to_string()]),
            span: Span::default(),
        }
    }
    fn block(stmts: Vec<Stmt>, tail: Expr) -> Block {
        Block {
            stmts,
            tail: Some(Box::new(tail)),
            span: Span::default(),
        }
    }
    let inner = Expr {
        kind: ExprKind::If(
            Box::new(is_cancelled(token)),
            block(Vec::new(), none_expr()),
            block(
                Vec::new(),
                Expr {
                    kind: ExprKind::Call(
                        Box::new(Expr {
                            kind: ExprKind::Qualified(vec![
                                "Option".to_string(),
                                "Some".to_string(),
                            ]),
                            span: Span::default(),
                        }),
                        vec![name("$cancel_result")],
                    ),
                    span: Span::default(),
                },
            ),
        ),
        span: Span::default(),
    };
    Expr {
        kind: ExprKind::If(
            Box::new(is_cancelled(token)),
            block(Vec::new(), none_expr()),
            block(
                vec![Stmt::Let {
                    name: "$cancel_result".to_string(),
                    span: Span::default(),
                    mutable: false,
                    ty: None,
                    value: Expr {
                        kind: ExprKind::Call(Box::new(name(closure)), Vec::new()),
                        span: Span::default(),
                    },
                }],
                inner,
            ),
        ),
        span: Span::default(),
    }
}

pub fn lower(prog: &Program, checker: &mut Checker) -> YirModule {
    let const_exprs: HashMap<String, Expr> = prog
        .items
        .iter()
        .filter_map(|i| match i {
            Item::Const(c) => Some((c.name.clone(), c.value.clone())),
            _ => None,
        })
        .collect();
    let mut fns = Vec::new();
    for item in &prog.items {
        match item {
            Item::Fn(f) if f.type_params.is_empty() => {
                let key = checker
                    .overload_decl_keys
                    .get(&(f.span.line, f.span.col, f.name.clone()))
                    .cloned()
                    .unwrap_or_else(|| f.name.clone());
                let (f, lifted) = lower_fn(
                    f,
                    &key,
                    None,
                    checker,
                    &const_exprs,
                    HashMap::new(),
                    Vec::new(),
                );
                fns.push(f);
                fns.extend(lifted);
            }
            Item::Impl(im) => {
                if checker.struct_templates.contains_key(&im.type_name)
                    || checker.enum_templates.contains_key(&im.type_name)
                    || checker.class_templates.contains_key(&im.type_name)
                    || im.type_name == "Channel"
                    || im.type_name == "Task"
                    || im.type_name == "Generator"
                {
                    // `CancelToken` is concrete (not generic), so a
                    // user `impl CancelToken` lowers here like any
                    // other impl; only the generic builtin owners
                    // above are instantiated on demand.
                    // Closure23r2 audit: an associated
                    // function of a generic type whose
                    // signature mentions no type parameter
                    // (`companion Box { fn tag() -> Int }`,
                    // reached as `Box::tag()`) has no
                    // concrete owner to instantiate from,
                    // so it lowers once under its
                    // declaration key.
                    for m in &im.methods {
                        let key = checker.method_decl_key(&im.type_name, m);
                        let concrete_assoc = m.type_params.is_empty()
                            && !checker
                                .method_key_has_self
                                .get(&key)
                                .copied()
                                .unwrap_or(false)
                            && checker.fns.get(&key).is_some_and(|sig| {
                                !crate::checker::type_contains_param(&sig.ret)
                                    && !sig.params.iter().any(crate::checker::type_contains_param)
                            });
                        if concrete_assoc && !fns.iter().any(|f| f.name == key) {
                            let (f, lifted) = lower_fn(
                                m,
                                &key,
                                Some(im.type_name.clone()),
                                checker,
                                &const_exprs,
                                HashMap::new(),
                                Vec::new(),
                            );
                            fns.push(f);
                            fns.extend(lifted);
                        }
                    }
                    continue;
                }
                for m in &im.methods {
                    let key = checker.method_decl_key(&im.type_name, m);
                    let (f, lifted) = lower_fn(
                        m,
                        &key,
                        Some(im.type_name.clone()),
                        checker,
                        &const_exprs,
                        HashMap::new(),
                        Vec::new(),
                    );
                    fns.push(f);
                    fns.extend(lifted);
                }
            }
            Item::Class(c) => {
                if !c.type_params.is_empty() {
                    // Generic class template: methods lower
                    // per concrete instance below.
                    continue;
                }
                for m in &c.methods {
                    if m.is_abstract {
                        continue;
                    }
                    let key = checker.method_decl_key(&c.name, &m.decl);
                    let (f, lifted) = lower_fn(
                        &m.decl,
                        &key,
                        Some(c.name.clone()),
                        checker,
                        &const_exprs,
                        HashMap::new(),
                        Vec::new(),
                    );
                    fns.push(f);
                    fns.extend(lifted);
                }
            }
            _ => {}
        }
    }
    // Generic-class instance methods, synthesized derives
    // and generic-function instantiations can each create
    // more of the others while lowering; loop to a fixed
    // point.
    let mut idx = 0;
    loop {
        let before = fns.len();
        while idx < checker.instantiations.len() {
            let (decl, mangled, subst) = checker.instantiations[idx].clone();
            idx += 1;
            if fns.iter().any(|f| f.name == mangled) {
                continue;
            }
            let (f, lifted) = lower_fn(
                &decl,
                &mangled,
                None,
                checker,
                &const_exprs,
                subst,
                Vec::new(),
            );
            fns.push(f);
            fns.extend(lifted);
        }
        // Generic-class instance methods and checker-synthesized
        // `@derive` methods: lower each concrete class's
        // declared methods once (virtual dispatch targets may
        // never be called directly, so on-demand lowering at
        // call sites is not enough). New instances can appear
        // while lowering (a generic function instantiation
        // mentioning `Box<Int>`), so loop to a fixed point.
        loop {
            let mut progress = false;
            let owners: Vec<String> = checker.class_order.clone();
            for owner in owners {
                let Some(info) = checker.classes.get(&owner).cloned() else {
                    continue;
                };
                if info
                    .type_args
                    .iter()
                    .any(crate::checker::type_contains_param)
                {
                    continue;
                }
                let subst: HashMap<String, Type> = match &info.template {
                    Some(tpl) => checker
                        .class_templates
                        .get(tpl)
                        .map(|t| {
                            t.type_params
                                .iter()
                                .map(|(n, _)| n.clone())
                                .zip(info.type_args.iter().cloned())
                                .collect()
                        })
                        .unwrap_or_default(),
                    None => HashMap::new(),
                };
                for m in &info.declared_methods {
                    if m.is_abstract {
                        continue;
                    }
                    // Ordinary class-body/impl methods of a
                    // non-generic class already lowered above;
                    // instance methods and synthesized derives
                    // lower here.
                    let synthesized = checker
                        .synthesized_methods
                        .iter()
                        .any(|(o, d)| o == &owner && d.name == m.name);
                    if info.template.is_none() && !synthesized {
                        continue;
                    }
                    let key = m.key.clone();
                    if fns.iter().any(|f| f.name == key) {
                        continue;
                    }
                    let Some(decl) = checker.method_decl_by_key.get(&key).cloned().or_else(|| {
                        checker
                            .method_decls
                            .get(&(owner.clone(), m.name.clone()))
                            .cloned()
                    }) else {
                        continue;
                    };
                    let (f, lifted) = lower_fn(
                        &decl,
                        &key,
                        Some(owner.clone()),
                        checker,
                        &const_exprs,
                        subst.clone(),
                        Vec::new(),
                    );
                    fns.push(f);
                    fns.extend(lifted);
                    progress = true;
                }
            }
            // Synthesized methods on non-class owners:
            // `@derive` on a generic struct/enum instance
            // and `$deep_clone` helpers (which can be
            // requested while lowering other synthesized
            // bodies, hence the fixed point).
            let synth: Vec<(String, crate::ast::FnDecl)> = checker.synthesized_methods.clone();
            for (owner, decl) in synth {
                if checker.classes.contains_key(&owner) {
                    continue;
                }
                let subst: HashMap<String, Type> = match crate::checker::generic_instance(&owner) {
                    Some((base, args)) => {
                        if args.iter().any(crate::checker::type_contains_param) {
                            continue;
                        }
                        let params: Vec<String> = checker
                            .struct_templates
                            .get(&base)
                            .map(|t| t.type_params.clone())
                            .or_else(|| {
                                checker
                                    .enum_templates
                                    .get(&base)
                                    .map(|t| t.type_params.clone())
                            })
                            .unwrap_or_default();
                        params.into_iter().zip(args).collect()
                    }
                    None => HashMap::new(),
                };
                let key = format!("{owner}${}", decl.name);
                if fns.iter().any(|f| f.name == key) {
                    continue;
                }
                let (f, lifted) = lower_fn(
                    &decl,
                    &key,
                    Some(owner.clone()),
                    checker,
                    &const_exprs,
                    subst,
                    Vec::new(),
                );
                fns.push(f);
                fns.extend(lifted);
                progress = true;
            }
            if !progress {
                break;
            }
        }
        if fns.len() == before {
            break;
        }
    }
    let mut module = YirModule { fns };
    // `tailrec` is a language guarantee (constant
    // stack), not an optimisation: eliminate self tail
    // calls here so every build/run/trace path gets it.
    // (The `run` path previously skipped this and a
    // deep tailrec segfaulted under `yevc run` while
    // the same program worked under `yevc build`.)
    crate::opt::eliminate_tail_calls(&mut module);
    module
}

fn lower_fn(
    f: &FnDecl,
    key: &str,
    self_type: Option<String>,
    checker: &mut Checker,
    const_exprs: &HashMap<String, Expr>,
    subst: HashMap<String, Type>,
    captures: Vec<(String, Type, bool)>,
) -> (YirFn, Vec<YirFn>) {
    let sig = checker
        .fns
        .get(key)
        .cloned()
        .unwrap_or(crate::checker::FnSig {
            params: f.params.iter().map(|_| Type::Error).collect(),
            ret: Type::Error,
            is_async: f.is_async,
        });
    let mut lo = Lower {
        checker,
        subst,
        const_exprs: const_exprs.clone(),
        insts: Vec::new(),
        locals: Vec::new(),
        temp_types: HashMap::new(),
        shared_temps: std::collections::HashSet::new(),
        next_temp: 1,
        next_label: 0,
        scopes: vec![HashMap::new()],
        ret_ty: sig.ret.clone(),
        self_type,
        loops: Vec::new(),
        gen_loops: Vec::new(),
        defers: Vec::new(),
        emitting_defer: false,
        async_counter: 0,
        lifted: Vec::new(),
        lambda_counter: 0,
        fn_key: key.to_string(),
        capture_env: None,
        super_value: None,
        const_depth: 0,
        boundary_captures: false,
        pending_temp_drops: Vec::new(),
    };
    lo.emit(Inst::Label("entry".into()));
    let mut params = Vec::new();
    for ((pname, _, _), pty) in f.params.iter().zip(sig.params.iter()) {
        let id = lo.new_local(pty.clone());
        params.push((id, pty.clone()));
        lo.scopes.last_mut().unwrap().insert(
            pname.clone(),
            LocalInfo {
                id,
                ty: pty.clone(),
                moved: false,
                drop_owned: !matches!(pty, Type::Ref(_, _)),
            },
        );
    }
    if !captures.is_empty() {
        let env_id = params[0].0;
        let mut cap_map: HashMap<String, (usize, Type)> = HashMap::new();
        let env_t = lo.temp(Type::Int);
        lo.emit(Inst::LoadLocal(env_t, env_id));
        for (i, (name, ty, _mutable)) in captures.iter().enumerate() {
            let id = lo.new_local(ty.clone());
            let t = lo.temp(ty.clone());
            lo.emit(Inst::FieldLoad(t, env_t, i + 1, ty.clone()));
            lo.emit(Inst::StoreLocal(id, t));
            lo.scopes.last_mut().unwrap().insert(
                name.clone(),
                LocalInfo {
                    id,
                    ty: ty.clone(),
                    moved: false,
                    drop_owned: false,
                },
            );
            cap_map.insert(name.clone(), (i + 1, ty.clone()));
        }
        lo.capture_env = Some((env_id, cap_map));
    }
    if key == "main" {
        // Static fields initialize once, in declaration
        // order, before the program body.
        let statics = lo.checker.static_fields.clone();
        for (owner, field, ty, init) in &statics {
            let (vt, _) = lo.expr(init, Some(ty));
            lo.emit(Inst::GlobalStore(format!("{owner}${field}"), vt));
        }
    }
    let tail = lo.block(&f.body, Some(&sig.ret));
    // drop owned params/locals not moved, then return tail value
    lo.drop_scope_locals(0);
    match tail {
        Some(t) => lo.emit(Inst::Ret(Some(t), sig.ret.clone())),
        None => {
            if sig.ret == Type::Unit {
                lo.emit(Inst::Ret(None, Type::Unit));
            } else {
                // checker proved a return exists on all paths; this is unreachable
                let t = lo.temp(sig.ret.clone());
                lo.emit(Inst::ConstInt(t, 0));
                lo.emit(Inst::Ret(Some(t), sig.ret.clone()));
            }
        }
    }
    let lifted = std::mem::take(&mut lo.lifted);
    (
        YirFn {
            name: key.to_string(),
            line: f.span.line,
            params,
            ret: sig.ret,
            locals: lo.locals,
            temp_types: lo.temp_types,
            insts: lo.insts,
            tailrec: f.is_tailrec,
            inline_hint: if f.is_inline {
                1
            } else if f.is_noinline {
                -1
            } else {
                0
            },
        },
        lifted,
    )
}

impl<'a> Lower<'a> {
    fn emit(&mut self, inst: Inst) {
        self.insts.push(inst);
    }
    fn temp(&mut self, ty: Type) -> Temp {
        let t = self.next_temp;
        self.next_temp += 1;
        self.temp_types.insert(t, ty);
        t
    }
    fn label(&mut self, hint: &str) -> String {
        self.next_label += 1;
        format!("{hint}{}", self.next_label)
    }
    fn new_local(&mut self, ty: Type) -> Local {
        self.locals.push(ty);
        self.locals.len() - 1
    }
    fn lookup(&self, name: &str) -> Option<LocalInfo> {
        for scope in self.scopes.iter().rev() {
            if let Some(v) = scope.get(name) {
                return Some(v.clone());
            }
        }
        None
    }
    fn mark_moved(&mut self, name: &str) {
        for scope in self.scopes.iter_mut().rev() {
            if let Some(v) = scope.get_mut(name) {
                v.moved = true;
                return;
            }
        }
    }
    fn snapshot_moved(&self) -> HashMap<Local, bool> {
        let mut m = HashMap::new();
        for scope in &self.scopes {
            for v in scope.values() {
                m.insert(v.id, v.moved);
            }
        }
        m
    }
    fn restore_moved(&mut self, snap: &HashMap<Local, bool>) {
        for scope in &mut self.scopes {
            for v in scope.values_mut() {
                if let Some(m) = snap.get(&v.id) {
                    v.moved = *m;
                }
            }
        }
    }
    fn merge_moved(&mut self, a: &HashMap<Local, bool>, b: &HashMap<Local, bool>) {
        for scope in &mut self.scopes {
            for v in scope.values_mut() {
                v.moved = a.get(&v.id).copied().unwrap_or(v.moved)
                    || b.get(&v.id).copied().unwrap_or(v.moved);
            }
        }
    }
    fn drop_scope_locals(&mut self, scope_idx: usize) {
        let mut locals: Vec<LocalInfo> = self.scopes[scope_idx].values().cloned().collect();
        locals.sort_by_key(|v| std::cmp::Reverse(v.id));
        for v in locals {
            if v.drop_owned && !v.moved && !self.checker.is_copy(&v.ty) {
                self.emit_drop_local(v.id, &v.ty.clone());
            }
        }
    }
    fn drop_all_scopes(&mut self, except_root: Option<&str>) {
        for idx in (0..self.scopes.len()).rev() {
            let mut locals: Vec<(String, LocalInfo)> = self.scopes[idx]
                .iter()
                .map(|(n, v)| (n.clone(), v.clone()))
                .collect();
            locals.sort_by_key(|(_, v)| std::cmp::Reverse(v.id));
            for (name, v) in locals {
                if Some(name.as_str()) == except_root {
                    continue;
                }
                if v.drop_owned && !v.moved && !self.checker.is_copy(&v.ty) {
                    self.emit_drop_local(v.id, &v.ty.clone());
                }
            }
        }
    }

    /// Drop every owned local in scopes at or below
    /// `depth` (innermost first), for break/continue exits.
    fn drop_scopes_from(&mut self, depth: usize) {
        for idx in (depth..self.scopes.len()).rev() {
            self.drop_scope_locals(idx);
        }
    }

    fn const_int(&mut self, v: i64) -> Temp {
        let t = self.temp(Type::Int);
        self.emit(Inst::ConstInt(t, v));
        t
    }

    fn const_bool(&mut self, v: bool) -> Temp {
        let t = self.temp(Type::Bool);
        self.emit(Inst::ConstBool(t, v));
        t
    }

    /// A tagged Option/Result box: slot 0 is the tag, slot 1 the
    /// payload (zero when there is none).
    fn tagged_box(&mut self, tag: i64, payload: Option<Temp>, ty: Type) -> Temp {
        let box_t = self.temp(ty);
        self.emit(Inst::AllocBox(box_t, 2));
        let tag_t = self.const_int(tag);
        self.emit(Inst::FieldStore(box_t, 0, tag_t));
        let payload_t = payload.unwrap_or_else(|| self.const_int(0));
        self.emit(Inst::FieldStore(box_t, 1, payload_t));
        box_t
    }

    /// Drop one owned local. A `Generator<T>` local is closed and
    /// its producer joined first (RAII cleanup: forgetting a
    /// generator cannot leave its producer blocked on `yield`
    /// forever); other types keep the plain shallow box drop.
    /// Does destroying a value of this type run user code
    /// (a `drop` destructor on it or anything inside it)?
    fn type_has_destructor(&self, ty: &Type, visiting: &mut Vec<String>) -> bool {
        match ty {
            Type::Option(t) | Type::List(t) | Type::Array(t, _) => {
                self.type_has_destructor(t, visiting)
            }
            Type::Result(a, b) => {
                self.type_has_destructor(a, visiting) || self.type_has_destructor(b, visiting)
            }
            Type::Tuple(ts) => ts.iter().any(|t| self.type_has_destructor(t, visiting)),
            Type::Named(name) => {
                if self.checker.has_destructor(name) {
                    return true;
                }
                if visiting.contains(name) {
                    return false;
                }
                visiting.push(name.clone());
                let found = if let Some(info) = self.checker.structs.get(name) {
                    info.fields
                        .iter()
                        .any(|(_, t)| self.type_has_destructor(t, visiting))
                } else if let Some(info) = self.checker.enums.get(name) {
                    info.variants
                        .iter()
                        .any(|(_, ts)| ts.iter().any(|t| self.type_has_destructor(t, visiting)))
                } else {
                    false
                };
                visiting.pop();
                found
            }
            _ => false,
        }
    }

    /// Run destructors for the value in temp `t`: its own
    /// `drop` first (subclass before ancestor), then fields
    /// / payload / elements in reverse order. The box itself
    /// is freed by the caller's `DropLocal` (or leaks as a
    /// field box, like every nested box today).
    fn emit_destructors(&mut self, t: Temp, ty: &Type) {
        self.emit_destructors_skip(t, ty, None);
    }

    /// `emit_destructors`, optionally sparing one field
    /// slot (closure72-a): a field moved out of an owned
    /// temporary (`outer().inner`) is owned by the reader
    /// now, so the temporary's own destructor and its
    /// remaining fields run, but the extracted field is
    /// not destroyed a second time here.
    fn emit_destructors_skip(&mut self, t: Temp, ty: &Type, skip: Option<usize>) {
        let mut visiting = Vec::new();
        if !self.type_has_destructor(ty, &mut visiting) {
            return;
        }
        match ty {
            Type::Named(name) => {
                // Own destructor(s): every class in the chain
                // that declares `drop`, subclass first; a
                // struct/enum declares at most one.
                let owners: Vec<String> = if self.checker.classes.contains_key(name) {
                    self.checker.class_chain(name)
                } else {
                    vec![name.clone()]
                };
                for owner in &owners {
                    let declares = self
                        .checker
                        .lookup_declared_method(owner, "drop")
                        .map(|(decl, _)| decl == *owner)
                        .unwrap_or(false)
                        || self
                            .checker
                            .methods
                            .contains_key(&(owner.clone(), "drop".to_string()));
                    if !declares {
                        continue;
                    }
                    let concrete = if self.checker.classes.contains_key(owner) {
                        owner.clone()
                    } else {
                        name.clone()
                    };
                    if let Some((key, sig)) = self.ensure_method_lowered(owner, "drop", &concrete) {
                        let out = self.temp(Type::Unit);
                        self.emit(Inst::Call(
                            out,
                            key,
                            vec![t],
                            sig.params.clone(),
                            sig.ret.clone(),
                        ));
                    }
                }
                if let Some(info) = self.checker.structs.get(name).cloned() {
                    for (i, (_, fty)) in info.fields.iter().enumerate().rev() {
                        if skip == Some(i) {
                            continue;
                        }
                        let mut visiting = Vec::new();
                        if self.type_has_destructor(fty, &mut visiting) {
                            let ft = self.temp(fty.clone());
                            self.emit(Inst::FieldLoad(ft, t, i, fty.clone()));
                            self.emit_destructors(ft, fty);
                        }
                    }
                } else if let Some(info) = self.checker.enums.get(name).cloned() {
                    // Dispatch on the tag; each arm destroys
                    // its payload in reverse order.
                    let result_end = self.label("drop_enum_end");
                    let tag = self.temp(Type::Int);
                    self.emit(Inst::FieldLoad(tag, t, 0, Type::Int));
                    let mut arm_labels = Vec::new();
                    for _ in &info.variants {
                        arm_labels.push(self.label("drop_variant"));
                    }
                    for (i, label) in arm_labels.iter().enumerate() {
                        let want = self.const_int(i as i64);
                        let is_it = self.temp(Type::Bool);
                        self.emit(Inst::Bin(is_it, BinOp::Eq, tag, want, Type::Int));
                        let next_l = self.label("drop_variant_next");
                        self.emit(Inst::BrCond(is_it, label.clone(), next_l.clone()));
                        self.emit(Inst::Label(next_l));
                    }
                    self.emit(Inst::Br(result_end.clone()));
                    for (i, (_, payload)) in info.variants.iter().enumerate() {
                        self.emit(Inst::Label(arm_labels[i].clone()));
                        for (j, pty) in payload.iter().enumerate().rev() {
                            let mut visiting = Vec::new();
                            if self.type_has_destructor(pty, &mut visiting) {
                                let ft = self.temp(pty.clone());
                                self.emit(Inst::FieldLoad(ft, t, j + 1, pty.clone()));
                                self.emit_destructors(ft, pty);
                            }
                        }
                        self.emit(Inst::Br(result_end.clone()));
                    }
                    self.emit(Inst::Label(result_end));
                }
            }
            Type::Option(inner) => {
                let inner = (**inner).clone();
                let tag = self.temp(Type::Int);
                self.emit(Inst::FieldLoad(tag, t, 0, Type::Int));
                let one = self.const_int(1);
                let is_some = self.temp(Type::Bool);
                self.emit(Inst::Bin(is_some, BinOp::Eq, tag, one, Type::Int));
                let some_l = self.label("drop_some");
                let end_l = self.label("drop_opt_end");
                self.emit(Inst::BrCond(is_some, some_l.clone(), end_l.clone()));
                self.emit(Inst::Label(some_l));
                let payload = self.temp(inner.clone());
                self.emit(Inst::FieldLoad(payload, t, 1, inner.clone()));
                self.emit_destructors(payload, &inner);
                // Closure71-a: the Some arm must terminate
                // with a branch to the end label, like the
                // Result/enum arms; without it an unused
                // Option<drop-type> local/parameter failed
                // YIR validation ("block without terminator
                // before label") instead of dropping.
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(end_l));
            }
            Type::Result(a, b) => {
                let (a, b) = ((**a).clone(), (**b).clone());
                let tag = self.temp(Type::Int);
                self.emit(Inst::FieldLoad(tag, t, 0, Type::Int));
                let zero = self.const_int(0);
                let is_ok = self.temp(Type::Bool);
                self.emit(Inst::Bin(is_ok, BinOp::Eq, tag, zero, Type::Int));
                let ok_l = self.label("drop_ok");
                let err_l = self.label("drop_err");
                let end_l = self.label("drop_res_end");
                self.emit(Inst::BrCond(is_ok, ok_l.clone(), err_l.clone()));
                for (label, payload_ty) in [(ok_l, a), (err_l, b)] {
                    self.emit(Inst::Label(label));
                    let mut visiting = Vec::new();
                    if self.type_has_destructor(&payload_ty, &mut visiting) {
                        let payload = self.temp(payload_ty.clone());
                        self.emit(Inst::FieldLoad(payload, t, 1, payload_ty.clone()));
                        self.emit_destructors(payload, &payload_ty);
                    }
                    self.emit(Inst::Br(end_l.clone()));
                }
                self.emit(Inst::Label(end_l));
            }
            Type::Tuple(ts) => {
                for (i, fty) in ts.clone().iter().enumerate().rev() {
                    if skip == Some(i) {
                        continue;
                    }
                    let mut visiting = Vec::new();
                    if self.type_has_destructor(fty, &mut visiting) {
                        let ft = self.temp(fty.clone());
                        self.emit(Inst::FieldLoad(ft, t, i, fty.clone()));
                        self.emit_destructors(ft, fty);
                    }
                }
            }
            Type::List(elem) | Type::Array(elem, _) => {
                let elem = (**elem).clone();
                let src = self.new_local(ty.clone());
                self.emit(Inst::StoreLocal(src, t));
                let idx_id = self.new_local(Type::Int);
                let len_t = self.temp(Type::Int);
                self.emit(Inst::RtCall(len_t, "yev_rt_list_len", vec![t], Type::Int));
                let one = self.const_int(1);
                let last = self.temp(Type::Int);
                self.emit(Inst::Bin(last, BinOp::Sub, len_t, one, Type::Int));
                self.emit(Inst::StoreLocal(idx_id, last));
                let cond_l = self.label("drop_list_cond");
                let body_l = self.label("drop_list_body");
                let end_l = self.label("drop_list_end");
                self.emit(Inst::Br(cond_l.clone()));
                self.emit(Inst::Label(cond_l.clone()));
                let idx_t = self.temp(Type::Int);
                self.emit(Inst::LoadLocal(idx_t, idx_id));
                let zero = self.const_int(0);
                let ge = self.temp(Type::Bool);
                self.emit(Inst::Bin(ge, BinOp::Ge, idx_t, zero, Type::Int));
                self.emit(Inst::BrCond(ge, body_l.clone(), end_l.clone()));
                self.emit(Inst::Label(body_l));
                let src_t = self.temp(ty.clone());
                self.emit(Inst::LoadLocal(src_t, src));
                let idx_t = self.temp(Type::Int);
                self.emit(Inst::LoadLocal(idx_t, idx_id));
                let elem_t = self.temp(elem.clone());
                self.emit(Inst::RtCall(
                    elem_t,
                    "yev_rt_list_get",
                    vec![src_t, idx_t],
                    elem.clone(),
                ));
                self.emit_destructors(elem_t, &elem);
                let idx_t = self.temp(Type::Int);
                self.emit(Inst::LoadLocal(idx_t, idx_id));
                let one = self.const_int(1);
                let prev = self.temp(Type::Int);
                self.emit(Inst::Bin(prev, BinOp::Sub, idx_t, one, Type::Int));
                self.emit(Inst::StoreLocal(idx_id, prev));
                self.emit(Inst::Br(cond_l));
                self.emit(Inst::Label(end_l));
            }
            _ => {}
        }
    }

    fn emit_drop_local(&mut self, id: Local, ty: &Type) {
        // RAII: destructors run before the box is freed.
        {
            let mut visiting = Vec::new();
            if self.type_has_destructor(ty, &mut visiting) {
                let t = self.temp(ty.clone());
                self.emit(Inst::LoadLocal(t, id));
                self.emit_destructors(t, ty);
            }
        }
        if let Type::Named(name) = ty {
            if let Some(elem) = crate::checker::Checker::generator_elem(name) {
                let elem = crate::checker::subst_type(&elem, &self.subst);
                let box_t = self.temp(ty.clone());
                self.emit(Inst::LoadLocal(box_t, id));
                self.generator_close_box(box_t, &elem);
            }
        }
        // Closure57-a: class/fn/dyn boxes are shared handles: a
        // copy read out of a collection (or passed onward from
        // one) aliases the owner's box, so freeing it here left
        // the owner dangling (segfault on reuse). The box leaks
        // instead; destructors above still run for owned locals.
        let shared_handle = match ty {
            Type::Fn(_, _, _) | Type::Dyn(_, _) => true,
            Type::Named(name) => {
                self.checker.classes.contains_key(name)
                    || self
                        .checker
                        .classes
                        .contains_key(&crate::checker::Checker::base_owner_name(name))
            }
            _ => false,
        };
        if !shared_handle {
            self.emit(Inst::DropLocal(id, ty.clone()));
        }
    }

    /// Closure72-a: is this expression a freshly produced
    /// owned value (a temporary), rather than a place
    /// aliasing an existing owner? A field/index read is
    /// a temporary only when its own base is one
    /// (`outer().inner`, `[make(1)][0]`): the extracted
    /// value was moved or cloned out of the temporary, so
    /// destroying it after the next field/method use is
    /// exactly-once. The same read from a named place
    /// (`o.inner`, `xs[0]`) stays the owner's, whose own
    /// drop accounts for it.
    fn is_owned_temp_expr(e: &Expr) -> bool {
        match &e.kind {
            ExprKind::Call(..)
            | ExprKind::GenericCall(..)
            | ExprKind::StructLit(..)
            | ExprKind::ListLit(..)
            | ExprKind::TupleLit(..)
            | ExprKind::Match(..)
            | ExprKind::If(..)
            | ExprKind::Block(..)
            | ExprKind::Try(..)
            | ExprKind::Await(..)
            | ExprKind::Binary(..) => true,
            ExprKind::Unary(op, _) => {
                matches!(op, UnOp::Neg | UnOp::Not | UnOp::BitNot)
            }
            ExprKind::Field(base, _) | ExprKind::Index(base, _) => Self::is_owned_temp_expr(base),
            _ => false,
        }
    }

    /// Closure72-a: destroy an owned receiver/base
    /// temporary now that the field value or method
    /// result has been produced (`make(7).n`,
    /// `make(7).get()`), exactly once, before the
    /// surrounding expression continues. `skip` spares a
    /// moved-out field slot (see `emit_destructors_skip`).
    /// Borrowed receivers, shared-handle temps and
    /// non-destructor types are left alone, as before.
    fn drop_temp_receiver(
        &mut self,
        base: &Expr,
        base_t: Temp,
        base_ty: &Type,
        skip: Option<usize>,
    ) {
        if !Self::is_owned_temp_expr(base)
            || matches!(base_ty, Type::Ref(_, _))
            || self.shared_temps.contains(&base_t)
        {
            return;
        }
        let ty = base_ty.deref_ty();
        let mut visiting = Vec::new();
        if !self.type_has_destructor(&ty, &mut visiting) {
            return;
        }
        let id = self.new_local(ty.clone());
        self.emit(Inst::StoreLocal(id, base_t));
        // Destructors first (sparing `skip`), then the
        // box free `emit_drop_local` would do, without
        // running the destructors a second time.
        let t = self.temp(ty.clone());
        self.emit(Inst::LoadLocal(t, id));
        self.emit_destructors_skip(t, &ty, skip);
        let shared_handle = match &ty {
            Type::Fn(_, _, _) | Type::Dyn(_, _) => true,
            Type::Named(name) => {
                self.checker.classes.contains_key(name)
                    || self
                        .checker
                        .classes
                        .contains_key(&crate::checker::Checker::base_owner_name(name))
            }
            _ => false,
        };
        if !shared_handle {
            self.emit(Inst::DropLocal(id, ty));
        }
    }

    /// Closure72-a: queue an owned method-receiver
    /// temporary for destruction when the borrowing call
    /// at `span` returns. Owning-`self` and async
    /// receivers are never queued: the callee (or the
    /// spawned task) owns and drops those.
    fn register_temp_receiver_drop(
        &mut self,
        span: Span,
        base: &Expr,
        base_t: Temp,
        base_ty: &Type,
    ) {
        if !Self::is_owned_temp_expr(base)
            || matches!(base_ty, Type::Ref(_, _))
            || self.shared_temps.contains(&base_t)
        {
            return;
        }
        let ty = base_ty.deref_ty();
        let mut visiting = Vec::new();
        if self.type_has_destructor(&ty, &mut visiting) {
            self.pending_temp_drops
                .push(((span.line, span.col), base_t, ty));
        }
    }

    /// `Generator::close` on a box temp: idempotent. The first
    /// close that finds the producer channel still open closes it
    /// (waking a producer blocked in `yield`, which then returns
    /// and runs its defers), joins the producer task, and returns
    /// true; a close after natural exhaustion or an earlier close
    /// returns false. Joining is cooperative: a producer blocked
    /// somewhere other than `yield` (a channel recv, a sleep, a
    /// long computation) delays the close until it yields or
    /// returns — there is no preemption.
    fn generator_close_box(&mut self, box_t: Temp, _elem: &Type) -> Temp {
        let result_id = self.new_local(Type::Bool);
        let false_t = self.const_bool(false);
        self.emit(Inst::StoreLocal(result_id, false_t));
        let closed_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(closed_t, box_t, 2, Type::Int));
        let zero = self.const_int(0);
        let open_t = self.temp(Type::Bool);
        self.emit(Inst::Bin(open_t, BinOp::Eq, closed_t, zero, Type::Int));
        let do_l = self.label("gen_close");
        let end_l = self.label("gen_close_end");
        self.emit(Inst::BrCond(open_t, do_l.clone(), end_l.clone()));
        self.emit(Inst::Label(do_l));
        let one = self.const_int(1);
        self.emit(Inst::FieldStore(box_t, 2, one));
        let chan_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(chan_t, box_t, 0, Type::Int));
        let closed_now = self.temp(Type::Bool);
        self.emit(Inst::RtCall(
            closed_now,
            "yev_rt_channel_close",
            vec![chan_t],
            Type::Bool,
        ));
        self.emit(Inst::StoreLocal(result_id, closed_now));
        let task_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(task_t, box_t, 1, Type::Int));
        let handle_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(handle_t, task_t, 0, Type::Int));
        let joined = self.temp(Type::Unit);
        self.emit(Inst::RtCall(
            joined,
            "yev_rt_join",
            vec![handle_t],
            Type::Unit,
        ));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(end_l));
        let t = self.temp(Type::Bool);
        self.emit(Inst::LoadLocal(t, result_id));
        t
    }

    /// `Generator::next` on a box temp: `Some(value)` for the next
    /// yielded value, `None` once the producer has finished (or
    /// the generator was closed). Observing exhaustion joins the
    /// producer, so its defers have run before `None` is seen
    /// (they run before the producer closes its channel) and the
    /// thread is reaped.
    fn generator_next_box(&mut self, box_t: Temp, elem: &Type) -> Temp {
        let opt_ty = Type::Option(Box::new(elem.clone()));
        let result_id = self.new_local(opt_ty.clone());
        let none_t = self.tagged_box(0, None, opt_ty.clone());
        self.emit(Inst::StoreLocal(result_id, none_t));
        let closed_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(closed_t, box_t, 2, Type::Int));
        let zero = self.const_int(0);
        let open_t = self.temp(Type::Bool);
        self.emit(Inst::Bin(open_t, BinOp::Eq, closed_t, zero, Type::Int));
        let recv_l = self.label("gen_next_recv");
        let end_l = self.label("gen_next_end");
        self.emit(Inst::BrCond(open_t, recv_l.clone(), end_l.clone()));
        self.emit(Inst::Label(recv_l));
        let chan_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(chan_t, box_t, 0, Type::Int));
        let val_t = self.temp(opt_ty.clone());
        self.emit(Inst::RtCall(
            val_t,
            "yev_rt_channel_recv",
            vec![chan_t],
            opt_ty.clone(),
        ));
        self.emit(Inst::StoreLocal(result_id, val_t));
        let tag_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(tag_t, val_t, 0, Type::Int));
        let one = self.const_int(1);
        let is_some = self.temp(Type::Bool);
        self.emit(Inst::Bin(is_some, BinOp::Eq, tag_t, one, Type::Int));
        let done_l = self.label("gen_next_done");
        self.emit(Inst::BrCond(is_some, end_l.clone(), done_l.clone()));
        self.emit(Inst::Label(done_l));
        let one2 = self.const_int(1);
        self.emit(Inst::FieldStore(box_t, 2, one2));
        let task_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(task_t, box_t, 1, Type::Int));
        let handle_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(handle_t, task_t, 0, Type::Int));
        let joined = self.temp(Type::Unit);
        self.emit(Inst::RtCall(
            joined,
            "yev_rt_join",
            vec![handle_t],
            Type::Unit,
        ));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(end_l));
        let t = self.temp(opt_ty);
        self.emit(Inst::LoadLocal(t, result_id));
        t
    }

    /// Close the generator loops selected by `want` (innermost
    /// first). Used on `break`/`continue`/`return`/`?` exits that
    /// leave a generator for-each loop.
    fn close_gen_loops(&mut self, want: impl Fn(usize) -> bool) {
        let entries: Vec<(usize, Local, Type)> = self
            .gen_loops
            .iter()
            .rev()
            .filter(|(idx, _, _)| want(*idx))
            .cloned()
            .collect();
        for (_, local, elem) in entries {
            let box_t = self.temp(Type::Int);
            self.emit(Inst::LoadLocal(box_t, local));
            self.generator_close_box(box_t, &elem);
        }
    }

    fn token_cancelled(&mut self, token_t: Temp) -> Temp {
        let t = self.temp(Type::Bool);
        self.emit(Inst::RtCall(
            t,
            "yev_rt_channel_is_closed",
            vec![token_t],
            Type::Bool,
        ));
        t
    }

    /// Brutal-kill safepoint (closure batch 27-a): emitted
    /// at every loop head. The runtime fast path is one
    /// load and test when no kill is pending; when a kill
    /// is pending for an armed control on this thread it
    /// longjmps into that control and never returns.
    fn emit_safepoint(&mut self) {
        let t = self.temp(Type::Unit);
        self.emit(Inst::RtCall(
            t,
            "yev_rt_recover_safepoint",
            vec![],
            Type::Unit,
        ));
    }

    fn sleep_1ms(&mut self) {
        let one = self.const_int(1);
        let slept = self.temp(Type::Unit);
        self.emit(Inst::RtCall(
            slept,
            "yev_rt_sleep_ms",
            vec![one],
            Type::Unit,
        ));
    }

    /// `ch.recv_cancellable(token)`: poll with `try_recv` (the
    /// same 1ms polling `select` uses). A queued value wins over
    /// a cancellation observed after it; otherwise cancellation
    /// or a closed, drained channel yields `None`.
    fn channel_recv_cancellable(&mut self, chan_t: Temp, token_t: Temp, elem: &Type) -> Temp {
        let opt_ty = Type::Option(Box::new(elem.clone()));
        let result_id = self.new_local(opt_ty.clone());
        let none_t = self.tagged_box(0, None, opt_ty.clone());
        self.emit(Inst::StoreLocal(result_id, none_t));
        let poll_l = self.label("recv_cancel_poll");
        let end_l = self.label("recv_cancel_end");
        // Count as a waiting receiver so a rendezvous try_send
        // can hand off to this poll loop.
        let begin_t = self.temp(Type::Unit);
        self.emit(Inst::RtCall(
            begin_t,
            "yev_rt_channel_poll_begin",
            vec![chan_t],
            Type::Unit,
        ));
        self.emit(Inst::Br(poll_l.clone()));
        self.emit(Inst::Label(poll_l.clone()));
        let val_t = self.temp(opt_ty.clone());
        self.emit(Inst::RtCall(
            val_t,
            "yev_rt_channel_try_recv",
            vec![chan_t],
            opt_ty.clone(),
        ));
        let tag_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(tag_t, val_t, 0, Type::Int));
        let one = self.const_int(1);
        let is_some = self.temp(Type::Bool);
        self.emit(Inst::Bin(is_some, BinOp::Eq, tag_t, one, Type::Int));
        let some_l = self.label("recv_cancel_some");
        let wait_l = self.label("recv_cancel_wait");
        self.emit(Inst::BrCond(is_some, some_l.clone(), wait_l.clone()));
        self.emit(Inst::Label(some_l));
        self.emit(Inst::StoreLocal(result_id, val_t));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(wait_l));
        let cancelled = self.token_cancelled(token_t);
        let closed_l = self.label("recv_cancel_closed_check");
        self.emit(Inst::BrCond(cancelled, end_l.clone(), closed_l.clone()));
        self.emit(Inst::Label(closed_l));
        let closed_t = self.temp(Type::Bool);
        self.emit(Inst::RtCall(
            closed_t,
            "yev_rt_channel_is_closed",
            vec![chan_t],
            Type::Bool,
        ));
        let recheck_l = self.label("recv_cancel_recheck");
        let sleep_l = self.label("recv_cancel_sleep");
        self.emit(Inst::BrCond(closed_t, recheck_l.clone(), sleep_l.clone()));
        self.emit(Inst::Label(recheck_l));
        // A value sent just before the close must still drain.
        let val2_t = self.temp(opt_ty.clone());
        self.emit(Inst::RtCall(
            val2_t,
            "yev_rt_channel_try_recv",
            vec![chan_t],
            opt_ty.clone(),
        ));
        self.emit(Inst::StoreLocal(result_id, val2_t));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(sleep_l));
        self.sleep_1ms();
        self.emit(Inst::Br(poll_l));
        self.emit(Inst::Label(end_l));
        let end_t = self.temp(Type::Unit);
        self.emit(Inst::RtCall(
            end_t,
            "yev_rt_channel_poll_end",
            vec![chan_t],
            Type::Unit,
        ));
        let t = self.temp(opt_ty);
        self.emit(Inst::LoadLocal(t, result_id));
        t
    }

    /// `ch.send_cancellable(token, value)`: cancellation is
    /// checked before each attempt, so a pre-cancelled token
    /// never enqueues; while the channel is full the send polls
    /// with `try_send`, and cancellation or close returns the
    /// value as `Err(value)`.
    fn channel_send_cancellable(
        &mut self,
        chan_t: Temp,
        token_t: Temp,
        value_t: Temp,
        elem: &Type,
    ) -> Temp {
        let res_ty = Type::Result(Box::new(Type::Unit), Box::new(elem.clone()));
        let value_id = self.new_local(elem.clone());
        self.emit(Inst::StoreLocal(value_id, value_t));
        let result_id = self.new_local(res_ty.clone());
        let poll_l = self.label("send_cancel_poll");
        let err_l = self.label("send_cancel_err");
        let end_l = self.label("send_cancel_end");
        self.emit(Inst::Br(poll_l.clone()));
        self.emit(Inst::Label(poll_l.clone()));
        let cancelled = self.token_cancelled(token_t);
        let try_l = self.label("send_cancel_try");
        self.emit(Inst::BrCond(cancelled, err_l.clone(), try_l.clone()));
        self.emit(Inst::Label(try_l));
        let cur_t = self.temp(elem.clone());
        self.emit(Inst::LoadLocal(cur_t, value_id));
        let rt = if *elem == Type::Float {
            "yev_rt_channel_try_send_float"
        } else {
            "yev_rt_channel_try_send"
        };
        let res_t = self.temp(res_ty.clone());
        self.emit(Inst::RtCall(res_t, rt, vec![chan_t, cur_t], res_ty.clone()));
        let tag_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(tag_t, res_t, 0, Type::Int));
        let zero = self.const_int(0);
        let is_ok = self.temp(Type::Bool);
        self.emit(Inst::Bin(is_ok, BinOp::Eq, tag_t, zero, Type::Int));
        let ok_l = self.label("send_cancel_ok");
        let full_l = self.label("send_cancel_full");
        self.emit(Inst::BrCond(is_ok, ok_l.clone(), full_l.clone()));
        self.emit(Inst::Label(ok_l));
        self.emit(Inst::StoreLocal(result_id, res_t));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(full_l));
        let back_t = self.temp(elem.clone());
        self.emit(Inst::FieldLoad(back_t, res_t, 1, elem.clone()));
        self.emit(Inst::StoreLocal(value_id, back_t));
        let closed_t = self.temp(Type::Bool);
        self.emit(Inst::RtCall(
            closed_t,
            "yev_rt_channel_is_closed",
            vec![chan_t],
            Type::Bool,
        ));
        let sleep_l = self.label("send_cancel_sleep");
        self.emit(Inst::BrCond(closed_t, err_l.clone(), sleep_l.clone()));
        self.emit(Inst::Label(sleep_l));
        self.sleep_1ms();
        self.emit(Inst::Br(poll_l));
        self.emit(Inst::Label(err_l));
        let cur2_t = self.temp(elem.clone());
        self.emit(Inst::LoadLocal(cur2_t, value_id));
        let err_t = self.tagged_box(1, Some(cur2_t), res_ty.clone());
        self.emit(Inst::StoreLocal(result_id, err_t));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(end_l));
        let t = self.temp(res_ty);
        self.emit(Inst::LoadLocal(t, result_id));
        t
    }

    /// `sleep_cancellable(token, ms)`: true when the full sleep
    /// elapsed, false when cancellation cut it short (checked
    /// every millisecond, and once at entry — a pre-cancelled
    /// token returns false even for `ms <= 0`).
    fn sleep_cancellable(&mut self, token_t: Temp, ms_t: Temp) -> Temp {
        let remaining_id = self.new_local(Type::Int);
        self.emit(Inst::StoreLocal(remaining_id, ms_t));
        let result_id = self.new_local(Type::Bool);
        let poll_l = self.label("sleep_cancel_poll");
        let end_l = self.label("sleep_cancel_end");
        self.emit(Inst::Br(poll_l.clone()));
        self.emit(Inst::Label(poll_l.clone()));
        let cancelled = self.token_cancelled(token_t);
        let check_l = self.label("sleep_cancel_check");
        let false_l = self.label("sleep_cancel_false");
        self.emit(Inst::BrCond(cancelled, false_l.clone(), check_l.clone()));
        self.emit(Inst::Label(false_l));
        let false_t = self.const_bool(false);
        self.emit(Inst::StoreLocal(result_id, false_t));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(check_l));
        let remaining_t = self.temp(Type::Int);
        self.emit(Inst::LoadLocal(remaining_t, remaining_id));
        let zero = self.const_int(0);
        let positive = self.temp(Type::Bool);
        self.emit(Inst::Bin(positive, BinOp::Gt, remaining_t, zero, Type::Int));
        let sleep_l = self.label("sleep_cancel_sleep");
        let true_l = self.label("sleep_cancel_true");
        self.emit(Inst::BrCond(positive, sleep_l.clone(), true_l.clone()));
        self.emit(Inst::Label(true_l));
        let true_t = self.const_bool(true);
        self.emit(Inst::StoreLocal(result_id, true_t));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(sleep_l));
        self.sleep_1ms();
        let remaining2_t = self.temp(Type::Int);
        self.emit(Inst::LoadLocal(remaining2_t, remaining_id));
        let one = self.const_int(1);
        let next_t = self.temp(Type::Int);
        self.emit(Inst::Bin(next_t, BinOp::Sub, remaining2_t, one, Type::Int));
        self.emit(Inst::StoreLocal(remaining_id, next_t));
        self.emit(Inst::Br(poll_l));
        self.emit(Inst::Label(end_l));
        let t = self.temp(Type::Bool);
        self.emit(Inst::LoadLocal(t, result_id));
        t
    }

    /// Emit the deferred blocks of frames `from..`, innermost frame
    /// first, LIFO within a frame. The frames stay registered:
    /// this is called on one exit path (return/break/continue/`?`),
    /// and the fallthrough path must still emit them at block exit.
    /// Moved-state is restored afterwards so later lowering (drops)
    /// is unaffected by what the defer body did.
    fn run_defers_from(&mut self, from: usize) {
        // While emitting a defer body, only that body's own frame
        // (nested defers) may run; re-running outer frames from a
        // return/break/`?` inside the defer would recurse forever
        // (the checker rejects those, this is belt and braces).
        if from >= self.defers.len() || (self.emitting_defer && from + 1 < self.defers.len()) {
            return;
        }
        let frames: Vec<Vec<Block>> = self.defers[from..].to_vec();
        if frames.iter().all(|f| f.is_empty()) {
            return;
        }
        let saved_moved = self.snapshot_moved();
        self.emitting_defer = true;
        for frame in frames.iter().rev() {
            for block in frame.iter().rev() {
                self.block(block, None);
            }
        }
        self.emitting_defer = false;
        self.restore_moved(&saved_moved);
    }

    fn run_all_defers(&mut self) {
        self.run_defers_from(0);
    }

    fn block(&mut self, block: &Block, expected: Option<&Type>) -> Option<Temp> {
        self.block_with_ty(block, expected).0
    }

    fn block_with_ty(&mut self, block: &Block, expected: Option<&Type>) -> (Option<Temp>, Type) {
        self.scopes.push(HashMap::new());
        self.defers.push(Vec::new());
        for stmt in &block.stmts {
            self.stmt(stmt);
        }
        let (tail, ty) = match &block.tail {
            Some(tail) => {
                let (t, ty) = self.expr(tail, expected);
                (Some(t), ty)
            }
            None => {
                if block.stmts.iter().any(|s| matches!(s, Stmt::Return(_, _))) {
                    (None, Type::Never)
                } else {
                    (None, Type::Unit)
                }
            }
        };
        // Scope exit: the tail value is already computed; defers
        // run next (they may still read this scope's locals), then
        // owned locals drop. On return/break/continue/`?` paths the
        // defers were already emitted at that exit point, and this
        // fallthrough emission is on the other path.
        let frame = self.defers.len() - 1;
        self.run_defers_from(frame);
        self.defers.pop();
        let scope_idx = self.scopes.len() - 1;
        self.drop_scope_locals(scope_idx);
        self.scopes.pop();
        (tail, ty)
    }

    fn loop_target_idx(
        &self,
        label: &Option<String>,
    ) -> Option<(usize, (Option<String>, String, String, usize, usize))> {
        match label {
            Some(name) => self
                .loops
                .iter()
                .enumerate()
                .rev()
                .find(|(_, (l, _, _, _, _))| l.as_deref() == Some(name.as_str()))
                .map(|(idx, target)| (idx, target.clone())),
            None => self
                .loops
                .last()
                .cloned()
                .map(|target| (self.loops.len() - 1, target)),
        }
    }

    fn stmt(&mut self, stmt: &Stmt) {
        match stmt {
            Stmt::Let {
                name,
                mutable: _,
                ty,
                value,
                ..
            } => {
                let declared = ty.as_ref().map(|t| self.resolve(t));
                let (temp, got) = self.expr(value, declared.as_ref());
                let final_ty = declared.unwrap_or(got);
                let id = self.new_local(final_ty.clone());
                self.emit(Inst::StoreLocal(id, temp));
                // Closure57-a: a shared handle (class/fn/dyn read
                // out of a list/field) is not owned by this
                // binding; dropping it freed the owner's box.
                let shared = self.shared_temps.contains(&temp);
                self.scopes.last_mut().unwrap().insert(
                    name.clone(),
                    LocalInfo {
                        id,
                        moved: false,
                        drop_owned: !shared && !matches!(final_ty, Type::Ref(_, _)),
                        ty: final_ty,
                    },
                );
            }
            Stmt::Assign {
                place,
                value,
                compound,
                span,
            } => {
                // The place (base and index) is evaluated exactly
                // once, before the right-hand side.
                let prepared = self.prepare_place(place, value);
                let place_ty = prepared.ty();
                match compound {
                    None => {
                        let (temp, temp_ty) = self.expr(value, Some(&place_ty));
                        // Closure20-e: a dyn `set` value
                        // unwraps by its recorded type.
                        self.temp_types.insert(temp, temp_ty);
                        self.store_prepared(&prepared, temp);
                    }
                    Some(op) => {
                        // Closure19-e: compound through a
                        // user index calls `get` then
                        // `set` with the same index temp;
                        // `get` owns and drops a non-Copy
                        // index (a String key), so the
                        // store needs its own clone made
                        // before the load.
                        let store_place = match &prepared {
                            PreparedPlace::UserIndex {
                                base_t,
                                base_ty,
                                idx_t,
                                ty,
                            } => {
                                let idx_ty =
                                    self.temp_types.get(idx_t).cloned().unwrap_or(Type::Int);
                                if self.checker.is_copy(&idx_ty) {
                                    None
                                } else {
                                    let idx2 = self.clone_owned(*idx_t, &idx_ty, *span);
                                    Some(PreparedPlace::UserIndex {
                                        base_t: *base_t,
                                        base_ty: base_ty.clone(),
                                        idx_t: idx2,
                                        ty: ty.clone(),
                                    })
                                }
                            }
                            _ => None,
                        };
                        let store_ref = store_place.as_ref().unwrap_or(&prepared);
                        let old = self.load_prepared(&prepared);
                        let operand_ty = place_ty.deref_ty();
                        // Closure17-e: user type with an
                        // operator method — `place op= v` is
                        // `place = place.method(v)`, receiver
                        // and place evaluated once (checker
                        // validated the `&Self` shape).
                        let value_guess = self.guess_ty(value);
                        let op_method = match &operand_ty {
                            Type::Named(owner) => crate::checker::operator_method_name(*op)
                                .and_then(|method| {
                                    self.checker
                                        .method_sig_for_args(
                                            owner,
                                            method,
                                            std::slice::from_ref(&value_guess),
                                        )
                                        .filter(|(_, sig, _)| sig.params.len() == 2)
                                        .map(|(_, sig, _)| (method, sig))
                                }),
                            // Closure20-e: compound
                            // assignment through `dyn Trait`.
                            Type::Dyn(trait_name, _dyn_binds) => {
                                crate::checker::operator_method_name(*op).and_then(|method| {
                                    self.checker
                                        .dyn_operator_sig(trait_name, _dyn_binds, method)
                                        .filter(|sig| sig.params.len() == 2 && !sig.is_async)
                                        .map(|sig| (method, sig))
                                })
                            }
                            _ => None,
                        };
                        if let Some((method, sig)) = op_method {
                            let (rhs, rhs_ty) = self.expr(value, Some(&sig.params[1]));
                            self.temp_types.insert(rhs, rhs_ty);
                            let result =
                                match self.method_call_temp(old, &operand_ty, method, vec![rhs]) {
                                    Some((t, _)) => t,
                                    None => old,
                                };
                            self.temp_types.insert(result, place_ty.deref_ty());
                            self.store_prepared(store_ref, result);
                        } else {
                            let (rhs, _) = self.expr(value, Some(&operand_ty));
                            let result =
                                if operand_ty == Type::Int128 || operand_ty == Type::UInt128 {
                                    self.i128_binary(*op, old, rhs, operand_ty.clone()).0
                                } else if operand_ty == Type::Float16 {
                                    self.f16_binary(*op, old, rhs).0
                                } else if operand_ty == Type::Str && *op == BinOp::Add {
                                    let t = self.temp(Type::Str);
                                    self.emit(Inst::RtCall(
                                        t,
                                        "yev_rt_string_concat",
                                        vec![old, rhs],
                                        Type::Str,
                                    ));
                                    t
                                } else {
                                    let t = self.temp(operand_ty.clone());
                                    self.emit(Inst::Bin(t, *op, old, rhs, operand_ty));
                                    t
                                };
                            self.temp_types.insert(result, place_ty.deref_ty());
                            self.store_prepared(store_ref, result);
                        }
                    }
                }
            }
            Stmt::Return(value, _) => {
                let except = value.as_ref().and_then(|e| match &e.kind {
                    ExprKind::Name(n) => Some(n.clone()),
                    _ => None,
                });
                let temp = value.as_ref().map(|e| {
                    let expected = self.ret_ty.clone();
                    self.expr(e, Some(&expected)).0
                });
                // Return value computed; defers run before drops.
                // Leaving a generator for-each loop by `return`
                // closes and joins its producer first.
                self.run_all_defers();
                self.close_gen_loops(|_| true);
                self.drop_all_scopes(except.as_deref());
                self.emit(Inst::Ret(temp, self.ret_ty.clone()));
                // dead block after return so following code has a label
                let l = self.label("after_ret");
                self.emit(Inst::Label(l));
            }
            Stmt::Break(label, _) => {
                if let Some((target_idx, (_, _, brk, defer_depth, scope_depth))) =
                    self.loop_target_idx(label)
                {
                    self.run_defers_from(defer_depth);
                    self.drop_scopes_from(scope_depth);
                    // Breaking out of a generator for-each loop
                    // (or an outer loop from inside one) closes
                    // and joins the producer(s) being left.
                    self.close_gen_loops(|idx| idx >= target_idx);
                    self.emit(Inst::Br(brk));
                    let l = self.label("after_break");
                    self.emit(Inst::Label(l));
                }
            }
            Stmt::Continue(label, _) => {
                if let Some((target_idx, (_, cont, _, defer_depth, scope_depth))) =
                    self.loop_target_idx(label)
                {
                    self.run_defers_from(defer_depth);
                    self.drop_scopes_from(scope_depth);
                    // Continuing an outer loop leaves any inner
                    // generator loop; continuing the generator
                    // loop itself keeps its producer running.
                    self.close_gen_loops(|idx| idx > target_idx);
                    self.emit(Inst::Br(cont));
                    let l = self.label("after_cont");
                    self.emit(Inst::Label(l));
                }
            }
            Stmt::If {
                cond, then, els, ..
            } => {
                let (c, _) = self.expr(cond, Some(&Type::Bool));
                let then_l = self.label("then");
                let else_l = self.label("else");
                let end_l = self.label("endif");
                self.emit(Inst::BrCond(c, then_l.clone(), else_l.clone()));
                let before = self.snapshot_moved();
                self.emit(Inst::Label(then_l));
                self.block(then, None);
                let after_then = self.snapshot_moved();
                self.emit(Inst::Br(end_l.clone()));
                self.restore_moved(&before);
                self.emit(Inst::Label(else_l));
                if let Some(els) = els {
                    match &**els {
                        StmtOrBlock::Block(b) => {
                            self.block(b, None);
                        }
                        StmtOrBlock::If(s) => self.stmt(s),
                    }
                }
                let after_else = self.snapshot_moved();
                self.merge_moved(&after_then, &after_else);
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(end_l));
            }
            Stmt::While {
                cond, body, label, ..
            } => {
                let cond_l = self.label("while_cond");
                let body_l = self.label("while_body");
                let end_l = self.label("while_end");
                self.emit(Inst::Br(cond_l.clone()));
                self.emit(Inst::Label(cond_l.clone()));
                self.emit_safepoint();
                let (c, _) = self.expr(cond, Some(&Type::Bool));
                self.emit(Inst::BrCond(c, body_l.clone(), end_l.clone()));
                self.emit(Inst::Label(body_l));
                self.loops.push((
                    label.clone(),
                    cond_l.clone(),
                    end_l.clone(),
                    self.defers.len(),
                    self.scopes.len(),
                ));
                self.block(body, None);
                self.loops.pop();
                self.emit(Inst::Br(cond_l));
                self.emit(Inst::Label(end_l));
            }
            Stmt::For {
                name,
                from,
                to,
                inclusive,
                body,
                label,
                ..
            } => {
                let (from_t, from_ty) = self.expr(from, None);
                let var_ty = from_ty.deref_ty();
                let (to_t, _) = self.expr(to, Some(&var_ty));
                let var_id = self.new_local(var_ty.clone());
                let end_id = self.new_local(var_ty.clone());
                self.emit(Inst::StoreLocal(var_id, from_t));
                self.emit(Inst::StoreLocal(end_id, to_t));
                let cond_l = self.label("for_cond");
                let body_l = self.label("for_body");
                let inc_l = self.label("for_inc");
                let end_l = self.label("for_end");
                self.emit(Inst::Br(cond_l.clone()));
                self.emit(Inst::Label(cond_l.clone()));
                self.emit_safepoint();
                let cur = self.temp(var_ty.clone());
                self.emit(Inst::LoadLocal(cur, var_id));
                let end = self.temp(var_ty.clone());
                self.emit(Inst::LoadLocal(end, end_id));
                // Closure50-a: a 128-bit range variable is
                // boxed; compare/increment in 128 bits (the
                // scalar Bin compared box pointers and its
                // overflow check emitted an unassemblable
                // `cmp rax, <i128::MAX>`).
                let c = if matches!(var_ty, Type::Int128 | Type::UInt128) {
                    self.cmp_boxed128(
                        if *inclusive { BinOp::Le } else { BinOp::Lt },
                        cur,
                        end,
                        &var_ty,
                    )
                } else {
                    let c = self.temp(Type::Bool);
                    self.emit(Inst::Bin(
                        c,
                        if *inclusive { BinOp::Le } else { BinOp::Lt },
                        cur,
                        end,
                        var_ty.clone(),
                    ));
                    c
                };
                self.emit(Inst::BrCond(c, body_l.clone(), end_l.clone()));
                self.emit(Inst::Label(body_l));
                self.scopes.push(HashMap::new());
                self.scopes.last_mut().unwrap().insert(
                    name.clone(),
                    LocalInfo {
                        id: var_id,
                        ty: var_ty.clone(),
                        moved: false,
                        drop_owned: false,
                    },
                );
                self.loops.push((
                    label.clone(),
                    inc_l.clone(),
                    end_l.clone(),
                    self.defers.len(),
                    self.scopes.len() - 1,
                ));
                self.block(body, None);
                self.loops.pop();
                self.scopes.pop();
                self.emit(Inst::Br(inc_l.clone()));
                self.emit(Inst::Label(inc_l));
                if *inclusive {
                    let cur0 = self.temp(var_ty.clone());
                    self.emit(Inst::LoadLocal(cur0, var_id));
                    let end0 = self.temp(var_ty.clone());
                    self.emit(Inst::LoadLocal(end0, end_id));
                    let done = if matches!(var_ty, Type::Int128 | Type::UInt128) {
                        self.cmp_boxed128(BinOp::Eq, cur0, end0, &var_ty)
                    } else {
                        let done = self.temp(Type::Bool);
                        self.emit(Inst::Bin(done, BinOp::Eq, cur0, end0, var_ty.clone()));
                        done
                    };
                    let inc2_l = self.label("for_inc2");
                    self.emit(Inst::BrCond(done, end_l.clone(), inc2_l.clone()));
                    self.emit(Inst::Label(inc2_l));
                }
                let cur2 = self.temp(var_ty.clone());
                self.emit(Inst::LoadLocal(cur2, var_id));
                let next = if matches!(var_ty, Type::Int128 | Type::UInt128) {
                    // Increment only runs when cur < end (the
                    // inclusive done-check above, or the loop
                    // condition), so it cannot overflow.
                    let one = self.const_boxed128(1, 0, &var_ty);
                    self.i128_binary(BinOp::Add, cur2, one, var_ty.clone()).0
                } else {
                    let one = self.temp(var_ty.clone());
                    self.emit(Inst::ConstInt(one, 1));
                    let next = self.temp(var_ty.clone());
                    self.emit(Inst::Bin(next, BinOp::Add, cur2, one, var_ty.clone()));
                    next
                };
                if var_ty == Type::Char {
                    // Char iteration steps over Unicode scalar
                    // values only: U+D7FF is followed by U+E000,
                    // never a surrogate codepoint.
                    let gap = self.temp(Type::Char);
                    self.emit(Inst::ConstInt(gap, 0xD800));
                    let is_gap = self.temp(Type::Bool);
                    self.emit(Inst::Bin(is_gap, BinOp::Eq, next, gap, Type::Char));
                    let fix_l = self.label("for_char_gap");
                    let store_l = self.label("for_char_store");
                    self.emit(Inst::BrCond(is_gap, fix_l.clone(), store_l.clone()));
                    self.emit(Inst::Label(fix_l));
                    let after_gap = self.temp(Type::Char);
                    self.emit(Inst::ConstInt(after_gap, 0xE000));
                    self.emit(Inst::StoreLocal(var_id, after_gap));
                    self.emit(Inst::Br(cond_l.clone()));
                    self.emit(Inst::Label(store_l));
                }
                self.emit(Inst::StoreLocal(var_id, next));
                self.emit(Inst::Br(cond_l));
                self.emit(Inst::Label(end_l));
            }
            Stmt::ForEach {
                name,
                pattern,
                iter,
                body,
                label,
                ..
            } => {
                let (iter_t, iter_ty) = self.expr_borrowed(iter);
                let generator_elem = match iter_ty.deref_ty() {
                    Type::Named(ref n) => crate::checker::Checker::generator_elem(n)
                        .map(|elem| crate::checker::subst_type(&elem, &self.subst)),
                    _ => None,
                };
                if let Some(elem) = generator_elem {
                    self.foreach_generator(name, pattern, iter, body, label, iter_t, &elem);
                } else {
                    let (elem_ty, is_string) = match iter_ty.deref_ty() {
                        Type::List(e) | Type::Array(e, _) => (*e, false),
                        Type::Str => (Type::Int, true),
                        _ => (Type::Error, false),
                    };
                    let idx_id = self.new_local(Type::Int);
                    let zero = self.temp(Type::Int);
                    self.emit(Inst::ConstInt(zero, 0));
                    self.emit(Inst::StoreLocal(idx_id, zero));
                    let cond_l = self.label("foreach_cond");
                    let body_l = self.label("foreach_body");
                    let inc_l = self.label("foreach_inc");
                    let end_l = self.label("foreach_end");
                    self.emit(Inst::Br(cond_l.clone()));
                    self.emit(Inst::Label(cond_l.clone()));
                    self.emit_safepoint();
                    let len_t = self.temp(Type::Int);
                    self.emit(Inst::RtCall(
                        len_t,
                        if is_string {
                            "yev_rt_string_len"
                        } else {
                            "yev_rt_list_len"
                        },
                        vec![iter_t],
                        Type::Int,
                    ));
                    let idx_t = self.temp(Type::Int);
                    self.emit(Inst::LoadLocal(idx_t, idx_id));
                    let c = self.temp(Type::Bool);
                    self.emit(Inst::Bin(c, BinOp::Lt, idx_t, len_t, Type::Int));
                    self.emit(Inst::BrCond(c, body_l.clone(), end_l.clone()));
                    self.emit(Inst::Label(body_l));
                    let idx_t2 = self.temp(Type::Int);
                    self.emit(Inst::LoadLocal(idx_t2, idx_id));
                    let elem_t = self.temp(elem_ty.clone());
                    self.emit(Inst::RtCall(
                        elem_t,
                        if is_string {
                            "yev_rt_string_byte_at"
                        } else {
                            "yev_rt_list_get"
                        },
                        vec![iter_t, idx_t2],
                        elem_ty.clone(),
                    ));
                    // Closure57-a: non-Copy elements are deep-cloned
                    // like an index read, so the body owns its copy
                    // (mutating/moving it cannot disturb the
                    // collection, which stays reusable). Shared
                    // handles (class/fn/dyn) keep identity and are
                    // not dropped. String bytes are Copy Ints.
                    let elem_t = if is_string {
                        elem_t
                    } else {
                        self.clone_owned(elem_t, &elem_ty, crate::diag::Span::default())
                    };
                    let shared = self.shared_temps.contains(&elem_t);
                    let elem_id = self.new_local(elem_ty.clone());
                    self.emit(Inst::StoreLocal(elem_id, elem_t));
                    self.scopes.push(HashMap::new());
                    // Closure63-a: a destructuring
                    // pattern binds the element exactly
                    // like a one-arm match over the owned
                    // (cloned) element; the bindings own
                    // the payloads, as in a match arm.
                    match pattern {
                        Some(pat) => {
                            let variants = self.variants_of_ty(&elem_ty);
                            self.bind_pattern(pat, elem_t, &elem_ty, &variants, false);
                        }
                        None => {
                            self.scopes.last_mut().unwrap().insert(
                                name.clone(),
                                LocalInfo {
                                    id: elem_id,
                                    ty: elem_ty,
                                    moved: false,
                                    drop_owned: !shared,
                                },
                            );
                        }
                    }
                    self.loops.push((
                        label.clone(),
                        inc_l.clone(),
                        end_l.clone(),
                        self.defers.len(),
                        self.scopes.len() - 1,
                    ));
                    self.block(body, None);
                    self.loops.pop();
                    self.scopes.pop();
                    self.emit(Inst::Br(inc_l.clone()));
                    self.emit(Inst::Label(inc_l));
                    let cur = self.temp(Type::Int);
                    self.emit(Inst::LoadLocal(cur, idx_id));
                    let one = self.temp(Type::Int);
                    self.emit(Inst::ConstInt(one, 1));
                    let next = self.temp(Type::Int);
                    self.emit(Inst::Bin(next, BinOp::Add, cur, one, Type::Int));
                    self.emit(Inst::StoreLocal(idx_id, next));
                    self.emit(Inst::Br(cond_l));
                    self.emit(Inst::Label(end_l));
                }
            }
            Stmt::LetTuple {
                names,
                mutable: _,
                value,
                ..
            } => {
                let (vt, vty) = self.expr(value, None);
                let ts = match vty {
                    Type::Tuple(ts) => ts,
                    _ => Vec::new(),
                };
                for (i, name) in names.iter().enumerate() {
                    if name == "_" {
                        continue;
                    }
                    let ety = ts.get(i).cloned().unwrap_or(Type::Error);
                    let et = self.temp(ety.clone());
                    self.emit(Inst::FieldLoad(et, vt, i, ety.clone()));
                    let id = self.new_local(ety.clone());
                    self.emit(Inst::StoreLocal(id, et));
                    self.scopes.last_mut().unwrap().insert(
                        name.clone(),
                        LocalInfo {
                            id,
                            ty: ety,
                            moved: false,
                            drop_owned: true,
                        },
                    );
                }
            }
            Stmt::Expr(e) => match &e.kind {
                ExprKind::Defer(block) => {
                    if let Some(frame) = self.defers.last_mut() {
                        frame.push(block.clone());
                    }
                }
                ExprKind::Select(arms) => self.select_stmt(arms),
                ExprKind::Guard { cond, els } => {
                    let (c, _) = self.expr(cond, Some(&Type::Bool));
                    let els_l = self.label("guard_else");
                    let end_l = self.label("guard_end");
                    self.emit(Inst::BrCond(c, end_l.clone(), els_l.clone()));
                    self.emit(Inst::Label(els_l));
                    self.block(els, None);
                    self.emit(Inst::Br(end_l.clone()));
                    self.emit(Inst::Label(end_l));
                }
                _ => {
                    let (temp, ty) = self.expr(e, None);
                    // Closure71-a: a bare owned temporary
                    // (`make(3);`, `Res { .. };`,
                    // `[make(1)];`) is destroyed at the end
                    // of its statement, so its destructor
                    // runs exactly once, immediately. Name
                    // places are excluded: they alias an
                    // existing owner, whose own drop (or
                    // move) already accounts for the value.
                    // Closure72-a: a bare field/index read
                    // (`outer().inner;`, `xs[0];`) yields a
                    // moved/cloned owned value, so it drops
                    // here too; its base temporary was
                    // already destroyed at the extraction.
                    // Only destructor-bearing types are
                    // dropped here; plain heap values stay
                    // with the GC, as before.
                    let owned_temp = matches!(
                        e.kind,
                        ExprKind::Call(..)
                            | ExprKind::GenericCall(..)
                            | ExprKind::StructLit(..)
                            | ExprKind::ListLit(..)
                            | ExprKind::TupleLit(..)
                            | ExprKind::Match(..)
                            | ExprKind::If(..)
                            | ExprKind::Block(..)
                            | ExprKind::Try(..)
                            | ExprKind::Await(..)
                            | ExprKind::Field(..)
                            | ExprKind::Index(..)
                    );
                    if owned_temp
                        && !matches!(ty, Type::Ref(_, _))
                        && !self.shared_temps.contains(&temp)
                    {
                        let mut visiting = Vec::new();
                        if self.type_has_destructor(&ty, &mut visiting) {
                            let id = self.new_local(ty.clone());
                            self.emit(Inst::StoreLocal(id, temp));
                            self.emit_drop_local(id, &ty);
                        }
                    }
                }
            },
            Stmt::GuardLet { .. }
            | Stmt::IfLet { .. }
            | Stmt::WhileLet { .. }
            | Stmt::LetPattern { .. }
            | Stmt::LocalFn(_) => panic!("formatter-only form reached YIR"),
        }
    }

    /// `select` lowering: poll each channel with `try_recv` in
    /// written order (first ready arm wins; not randomized), sleep
    /// 1ms between polls. A closed-and-drained channel is ready
    /// with `None`. `timeout(ms)` uses the monotonic clock (`monotonic_ms`);
    /// `default` fires after the first poll if nothing was ready.
    /// Channel and timeout expressions are evaluated once on entry.
    /// `break`/`continue` inside an arm still target the enclosing
    /// loop (the poll loop is not pushed on the loops stack).
    /// `for x in generator { ... }`: drive `next()` until `None`.
    /// The generator is consumed. Normal exhaustion, `break`,
    /// `return` and `?` all close and join the producer (the
    /// break/return/`?` paths emit the close at the exit point
    /// via `close_gen_loops`; the cleanup label here covers
    /// exhaustion and is idempotent after an early break).
    #[allow(clippy::too_many_arguments)]
    fn foreach_generator(
        &mut self,
        name: &str,
        pattern: &Option<Pattern>,
        iter: &Expr,
        body: &Block,
        label: &Option<String>,
        iter_t: Temp,
        elem: &Type,
    ) {
        if let Some(root) = crate::checker::root_name(iter) {
            self.mark_moved(&root);
        }
        let gen_ty = crate::checker::generator_type_of(elem);
        let gen_id = self.new_local(gen_ty);
        self.emit(Inst::StoreLocal(gen_id, iter_t));
        let cond_l = self.label("gen_foreach_cond");
        let body_l = self.label("gen_foreach_body");
        let cleanup_l = self.label("gen_foreach_cleanup");
        let end_l = self.label("gen_foreach_end");
        self.emit(Inst::Br(cond_l.clone()));
        self.emit(Inst::Label(cond_l.clone()));
        self.emit_safepoint();
        let box_t = self.temp(Type::Int);
        self.emit(Inst::LoadLocal(box_t, gen_id));
        let val_t = self.generator_next_box(box_t, elem);
        let tag_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(tag_t, val_t, 0, Type::Int));
        let one = self.const_int(1);
        let is_some = self.temp(Type::Bool);
        self.emit(Inst::Bin(is_some, BinOp::Eq, tag_t, one, Type::Int));
        self.emit(Inst::BrCond(is_some, body_l.clone(), cleanup_l.clone()));
        self.emit(Inst::Label(body_l));
        let elem_t = self.temp(elem.clone());
        self.emit(Inst::FieldLoad(elem_t, val_t, 1, elem.clone()));
        let elem_id = self.new_local(elem.clone());
        self.emit(Inst::StoreLocal(elem_id, elem_t));
        self.scopes.push(HashMap::new());
        // Closure63-a: pattern bindings own the
        // yielded element's payloads, as in a match.
        match pattern {
            Some(pat) => {
                let variants = self.variants_of_ty(elem);
                self.bind_pattern(pat, elem_t, elem, &variants, false);
            }
            None => {
                self.scopes.last_mut().unwrap().insert(
                    name.to_string(),
                    LocalInfo {
                        id: elem_id,
                        ty: elem.clone(),
                        moved: false,
                        drop_owned: true,
                    },
                );
            }
        }
        self.loops.push((
            label.clone(),
            cond_l.clone(),
            cleanup_l.clone(),
            self.defers.len(),
            self.scopes.len() - 1,
        ));
        self.gen_loops
            .push((self.loops.len() - 1, gen_id, elem.clone()));
        self.block(body, None);
        self.gen_loops.pop();
        self.loops.pop();
        // With a pattern the bindings own the
        // payloads; dropping the element too would
        // double-drop them.
        let elem_moved = pattern.is_some()
            || self
                .scopes
                .last()
                .and_then(|s| s.get(name))
                .map(|v| v.moved)
                .unwrap_or(false);
        if !elem_moved && !self.checker.is_copy(elem) {
            self.emit_drop_local(elem_id, elem);
        }
        self.scopes.pop();
        self.emit(Inst::Br(cond_l));
        self.emit(Inst::Label(cleanup_l));
        let box2_t = self.temp(Type::Int);
        self.emit(Inst::LoadLocal(box2_t, gen_id));
        self.generator_close_box(box2_t, elem);
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(end_l));
    }

    fn select_stmt(&mut self, arms: &[SelectArm]) {
        struct ArmInfo {
            chan_local: Option<Local>,
            elem: Option<Type>,
            // Recv: Option<elem> result. Send: Result<Unit, elem>.
            val_local: Option<Local>,
            // Send only: the value being offered, evaluated once.
            send_local: Option<Local>,
            is_send: bool,
            label: String,
        }
        let end_l = self.label("select_end");
        let poll_l = self.label("select_poll");
        let mut infos: Vec<ArmInfo> = Vec::new();
        let mut deadline_local: Option<Local> = None;
        let mut timeout_label: Option<String> = None;
        let mut default_label: Option<String> = None;
        for arm in arms {
            let label = self.label("select_arm");
            match &arm.kind {
                SelectArmKind::Recv { channel, .. } | SelectArmKind::Send { channel, .. } => {
                    let is_send = matches!(arm.kind, SelectArmKind::Send { .. });
                    let (ct, cty) = self.expr_borrowed(channel);
                    let elem = match cty.deref_ty() {
                        Type::Named(name) => crate::checker::Checker::channel_elem(&name)
                            .map(|e| crate::checker::subst_type(&e, &self.subst))
                            .unwrap_or(Type::Int),
                        _ => Type::Int,
                    };
                    let chan_ty = self.checker.channel_type(&elem);
                    let chan_local = self.new_local(chan_ty);
                    self.emit(Inst::StoreLocal(chan_local, ct));
                    let (val_local, send_local) = if is_send {
                        let value = match &arm.kind {
                            SelectArmKind::Send { value, .. } => value,
                            _ => unreachable!(),
                        };
                        let (vt, _) = self.expr(value, Some(&elem));
                        let vt = self.copy_for_thread_boundary(vt, &elem);
                        let send_local = self.new_local(elem.clone());
                        self.emit(Inst::StoreLocal(send_local, vt));
                        let res_ty = Type::Result(Box::new(Type::Unit), Box::new(elem.clone()));
                        (self.new_local(res_ty), Some(send_local))
                    } else {
                        (self.new_local(Type::Option(Box::new(elem.clone()))), None)
                    };
                    infos.push(ArmInfo {
                        chan_local: Some(chan_local),
                        elem: Some(elem),
                        val_local: Some(val_local),
                        send_local,
                        is_send,
                        label,
                    });
                }
                SelectArmKind::Timeout(ms) => {
                    let (mt, _) = self.expr(ms, Some(&Type::Int));
                    let now = self.temp(Type::Int);
                    self.emit(Inst::RtCall(now, "yev_rt_monotonic_ms", vec![], Type::Int));
                    // deadline = now + max(ms, 0)
                    let dl = self.new_local(Type::Int);
                    self.emit(Inst::StoreLocal(dl, now));
                    let zero = self.temp(Type::Int);
                    self.emit(Inst::ConstInt(zero, 0));
                    let positive = self.temp(Type::Bool);
                    self.emit(Inst::Bin(positive, BinOp::Gt, mt, zero, Type::Int));
                    let add_l = self.label("select_deadline_add");
                    let done_l = self.label("select_deadline_done");
                    self.emit(Inst::BrCond(positive, add_l.clone(), done_l.clone()));
                    self.emit(Inst::Label(add_l));
                    let deadline = self.temp(Type::Int);
                    self.emit(Inst::Bin(deadline, BinOp::Add, now, mt, Type::Int));
                    self.emit(Inst::StoreLocal(dl, deadline));
                    self.emit(Inst::Br(done_l.clone()));
                    self.emit(Inst::Label(done_l));
                    deadline_local = Some(dl);
                    timeout_label = Some(label.clone());
                    infos.push(ArmInfo {
                        chan_local: None,
                        elem: None,
                        val_local: None,
                        send_local: None,
                        is_send: false,
                        label,
                    });
                }
                SelectArmKind::Default => {
                    default_label = Some(label.clone());
                    infos.push(ArmInfo {
                        chan_local: None,
                        elem: None,
                        val_local: None,
                        send_local: None,
                        is_send: false,
                        label,
                    });
                }
            }
        }
        // Register recv arms as waiting receivers so a rendezvous
        // try_send (another select, send_cancellable, try_send)
        // can hand off to this select.
        for info in &infos {
            if !info.is_send {
                if let Some(chan_local) = info.chan_local {
                    let chan_t = self.temp(Type::Int);
                    self.emit(Inst::LoadLocal(chan_t, chan_local));
                    let t = self.temp(Type::Unit);
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_channel_poll_begin",
                        vec![chan_t],
                        Type::Unit,
                    ));
                }
            }
        }
        self.emit(Inst::Br(poll_l.clone()));
        self.emit(Inst::Label(poll_l.clone()));
        for info in &infos {
            let (Some(chan_local), Some(elem), Some(val_local)) =
                (info.chan_local, &info.elem, info.val_local)
            else {
                continue;
            };
            let next_l = self.label("select_next");
            if info.is_send {
                let send_local = info.send_local.unwrap();
                let res_ty = Type::Result(Box::new(Type::Unit), Box::new(elem.clone()));
                let chan_t = self.temp(Type::Int);
                self.emit(Inst::LoadLocal(chan_t, chan_local));
                let value_t = self.temp(elem.clone());
                self.emit(Inst::LoadLocal(value_t, send_local));
                let rt = if *elem == Type::Float {
                    "yev_rt_channel_try_send_float"
                } else {
                    "yev_rt_channel_try_send"
                };
                let res_t = self.temp(res_ty.clone());
                self.emit(Inst::RtCall(res_t, rt, vec![chan_t, value_t], res_ty));
                self.emit(Inst::StoreLocal(val_local, res_t));
                let tag = self.temp(Type::Int);
                self.emit(Inst::FieldLoad(tag, res_t, 0, Type::Int));
                let zero = self.const_int(0);
                let is_ok = self.temp(Type::Bool);
                self.emit(Inst::Bin(is_ok, BinOp::Eq, tag, zero, Type::Int));
                let err_l = self.label("select_send_err");
                self.emit(Inst::BrCond(is_ok, info.label.clone(), err_l.clone()));
                // Err: closed is ready (binding gets the value
                // back); full/not-ready restores the value and
                // polls the next arm.
                self.emit(Inst::Label(err_l));
                let chan_t2 = self.temp(Type::Int);
                self.emit(Inst::LoadLocal(chan_t2, chan_local));
                let closed = self.temp(Type::Bool);
                self.emit(Inst::RtCall(
                    closed,
                    "yev_rt_channel_is_closed",
                    vec![chan_t2],
                    Type::Bool,
                ));
                let restore_l = self.label("select_send_restore");
                self.emit(Inst::BrCond(closed, info.label.clone(), restore_l.clone()));
                self.emit(Inst::Label(restore_l));
                let back_t = self.temp(elem.clone());
                self.emit(Inst::FieldLoad(back_t, res_t, 1, elem.clone()));
                self.emit(Inst::StoreLocal(send_local, back_t));
                self.emit(Inst::Br(next_l.clone()));
                self.emit(Inst::Label(next_l));
                continue;
            }
            let opt_ty = Type::Option(Box::new(elem.clone()));
            let closed_l = self.label("select_closed_check");
            let recheck_l = self.label("select_recheck");
            // try_recv; Some -> arm
            let chan_t = self.temp(Type::Int);
            self.emit(Inst::LoadLocal(chan_t, chan_local));
            let val_t = self.temp(opt_ty.clone());
            self.emit(Inst::RtCall(
                val_t,
                "yev_rt_channel_try_recv",
                vec![chan_t],
                opt_ty.clone(),
            ));
            self.emit(Inst::StoreLocal(val_local, val_t));
            let tag = self.temp(Type::Int);
            self.emit(Inst::FieldLoad(tag, val_t, 0, Type::Int));
            let one = self.temp(Type::Int);
            self.emit(Inst::ConstInt(one, 1));
            let is_some = self.temp(Type::Bool);
            self.emit(Inst::Bin(is_some, BinOp::Eq, tag, one, Type::Int));
            self.emit(Inst::BrCond(is_some, info.label.clone(), closed_l.clone()));
            // Empty: closed-and-drained is ready with None. Recheck
            // with a second try_recv so a value sent just before the
            // close is delivered instead of a spurious None.
            self.emit(Inst::Label(closed_l));
            let chan_t2 = self.temp(Type::Int);
            self.emit(Inst::LoadLocal(chan_t2, chan_local));
            let closed = self.temp(Type::Bool);
            self.emit(Inst::RtCall(
                closed,
                "yev_rt_channel_is_closed",
                vec![chan_t2],
                Type::Bool,
            ));
            self.emit(Inst::BrCond(closed, recheck_l.clone(), next_l.clone()));
            self.emit(Inst::Label(recheck_l));
            let chan_t3 = self.temp(Type::Int);
            self.emit(Inst::LoadLocal(chan_t3, chan_local));
            let val_t2 = self.temp(opt_ty.clone());
            self.emit(Inst::RtCall(
                val_t2,
                "yev_rt_channel_try_recv",
                vec![chan_t3],
                opt_ty,
            ));
            self.emit(Inst::StoreLocal(val_local, val_t2));
            self.emit(Inst::Br(info.label.clone()));
            self.emit(Inst::Label(next_l));
        }
        if let Some(default_l) = &default_label {
            self.emit(Inst::Br(default_l.clone()));
        } else {
            if let (Some(dl), Some(timeout_l)) = (deadline_local, &timeout_label) {
                let now = self.temp(Type::Int);
                self.emit(Inst::RtCall(now, "yev_rt_monotonic_ms", vec![], Type::Int));
                let deadline = self.temp(Type::Int);
                self.emit(Inst::LoadLocal(deadline, dl));
                let expired = self.temp(Type::Bool);
                self.emit(Inst::Bin(expired, BinOp::Ge, now, deadline, Type::Int));
                let sleep_l = self.label("select_sleep");
                self.emit(Inst::BrCond(expired, timeout_l.clone(), sleep_l.clone()));
                self.emit(Inst::Label(sleep_l));
            }
            let one_ms = self.temp(Type::Int);
            self.emit(Inst::ConstInt(one_ms, 1));
            let slept = self.temp(Type::Unit);
            self.emit(Inst::RtCall(
                slept,
                "yev_rt_sleep_ms",
                vec![one_ms],
                Type::Unit,
            ));
            self.emit(Inst::Br(poll_l));
        }
        let before = self.snapshot_moved();
        let mut merged: Option<HashMap<Local, bool>> = None;
        for (idx, (arm, info)) in arms.iter().zip(infos.iter()).enumerate() {
            self.restore_moved(&before);
            self.emit(Inst::Label(info.label.clone()));
            // Unregister recv arms before the body runs (the body
            // may break/return out of the select).
            for other in &infos {
                if !other.is_send {
                    if let Some(chan_local) = other.chan_local {
                        let chan_t = self.temp(Type::Int);
                        self.emit(Inst::LoadLocal(chan_t, chan_local));
                        let t = self.temp(Type::Unit);
                        self.emit(Inst::RtCall(
                            t,
                            "yev_rt_channel_poll_end",
                            vec![chan_t],
                            Type::Unit,
                        ));
                    }
                }
            }
            // Drop send values of arms that did not win.
            for (j, other) in infos.iter().enumerate() {
                if j != idx {
                    if let (Some(send_local), Some(elem)) = (other.send_local, &other.elem) {
                        self.emit(Inst::DropLocal(send_local, elem.clone()));
                    }
                }
            }
            self.scopes.push(HashMap::new());
            let arm_binding = match &arm.kind {
                SelectArmKind::Recv { binding, .. } | SelectArmKind::Send { binding, .. } => {
                    binding
                }
                _ => &None,
            };
            if let (Some(elem), Some(val_local)) = (&info.elem, info.val_local) {
                let binding_ty = if info.is_send {
                    Type::Result(Box::new(Type::Unit), Box::new(elem.clone()))
                } else {
                    Type::Option(Box::new(elem.clone()))
                };
                match arm_binding {
                    Some(name) => {
                        self.scopes.last_mut().unwrap().insert(
                            name.clone(),
                            LocalInfo {
                                id: val_local,
                                ty: binding_ty,
                                moved: false,
                                drop_owned: true,
                            },
                        );
                    }
                    None => {
                        self.emit(Inst::DropLocal(val_local, binding_ty));
                    }
                }
            }
            self.block(&arm.body, None);
            let scope_idx = self.scopes.len() - 1;
            self.drop_scope_locals(scope_idx);
            self.scopes.pop();
            self.emit(Inst::Br(end_l.clone()));
            let after = self.snapshot_moved();
            merged = Some(match merged {
                None => after,
                Some(mut m) => {
                    for (id, moved) in after {
                        let entry = m.entry(id).or_insert(false);
                        *entry = *entry || moved;
                    }
                    m
                }
            });
        }
        if let Some(m) = merged {
            self.restore_moved(&m);
        }
        self.emit(Inst::Label(end_l));
    }

    /// Evaluate an assignment place (base and index) exactly once.
    fn prepare_place(&mut self, place: &Expr, value: &Expr) -> PreparedPlace {
        match &place.kind {
            ExprKind::Name(name) => match self.lookup(name) {
                Some(v) => PreparedPlace::Local {
                    name: name.clone(),
                    id: v.id,
                    ty: v.ty,
                    drop_owned: v.drop_owned,
                    moved: v.moved,
                },
                None => PreparedPlace::Invalid,
            },
            ExprKind::Field(base, field) => {
                let (base_t, base_ty) = self.expr_borrowed(base);
                self.ensure_instance(&base_ty);
                let derefed = base_ty.deref_ty();
                if let Type::Tuple(ts) = &derefed {
                    if let Ok(idx) = field.parse::<usize>() {
                        if let Some(fty) = ts.get(idx).cloned() {
                            return PreparedPlace::Field {
                                base_t,
                                idx,
                                ty: fty,
                            };
                        }
                    }
                }
                if let Type::Named(sname) = &derefed {
                    if let Some(info) = self.checker.structs.get(sname).cloned() {
                        if let Some((idx, (_, fty))) = info
                            .fields
                            .iter()
                            .enumerate()
                            .find(|(_, (n, _))| n == field)
                        {
                            return PreparedPlace::Field {
                                base_t,
                                idx,
                                ty: fty.clone(),
                            };
                        }
                    }
                }
                if let Some((_, _, sig)) = self.checker.property_sig(&base_ty, field, true) {
                    return PreparedPlace::Property {
                        base_t,
                        base_ty,
                        name: field.clone(),
                        ty: sig.params.get(1).cloned().unwrap_or(Type::Error),
                        direct: matches!(&base.kind, ExprKind::Name(n) if n == "super")
                            && self.lookup("super").is_none(),
                    };
                }
                PreparedPlace::Invalid
            }
            ExprKind::Index(base, idx) => {
                let (base_t, base_ty) = self.expr_borrowed(base);
                // User-type index place: `set` decides the
                // index and value types (checker-validated).
                if let Type::Named(owner) = base_ty.deref_ty() {
                    let set_guesses = [self.guess_ty(idx), self.guess_ty(value)];
                    if let Some((_, sig, _)) =
                        self.checker
                            .method_sig_for_args(&owner, "set", &set_guesses)
                    {
                        if sig.params.len() == 3 {
                            let idx_ty = sig.params[1].deref_ty();
                            let (idx_t, idx_actual) = self.expr(idx, Some(&idx_ty));
                            self.temp_types.insert(idx_t, idx_actual);
                            return PreparedPlace::UserIndex {
                                base_t,
                                base_ty,
                                idx_t,
                                ty: sig.params[2].deref_ty(),
                            };
                        }
                    }
                }
                // Closure20-e: index place through
                // `dyn Trait` (`g[i] = v` / `g[i] op= v`
                // call the trait object's `set`/`get`).
                if let Type::Dyn(trait_name, _dyn_binds) = base_ty.deref_ty() {
                    if let Some(sig) =
                        self.checker
                            .dyn_operator_sig(&trait_name, &_dyn_binds, "set")
                    {
                        if sig.params.len() == 3 && !sig.is_async {
                            let idx_ty = sig.params[1].deref_ty();
                            let (idx_t, idx_actual) = self.expr(idx, Some(&idx_ty));
                            self.temp_types.insert(idx_t, idx_actual);
                            return PreparedPlace::UserIndex {
                                base_t,
                                base_ty,
                                idx_t,
                                ty: sig.params[2].deref_ty(),
                            };
                        }
                    }
                }
                let (idx_t, _) = self.expr(idx, Some(&Type::Int));
                let elem = match base_ty.deref_ty() {
                    Type::List(elem) | Type::Array(elem, _) => *elem,
                    _ => Type::Error,
                };
                PreparedPlace::Index {
                    base_t,
                    idx_t,
                    ty: elem,
                }
            }
            ExprKind::Qualified(parts) if parts.len() == 2 => {
                match self
                    .checker
                    .static_fields
                    .iter()
                    .find(|(o, f, _, _)| o == &parts[0] && f == &parts[1])
                {
                    Some((o, f, ty, _)) => PreparedPlace::Global {
                        name: format!("{o}${f}"),
                        ty: ty.clone(),
                    },
                    None => PreparedPlace::Invalid,
                }
            }
            _ => PreparedPlace::Invalid,
        }
    }

    /// The `super` receiver: the current object (`self` local)
    /// viewed as its parent class. The parent layout is a
    /// prefix of the subclass layout, so the pointer is used
    /// unchanged. Returns (temp, parent reference type).
    fn super_receiver(&mut self) -> Option<(Temp, Type)> {
        let owner = self.self_type.clone()?;
        let parent = self.checker.classes.get(&owner)?.parent.clone()?;
        let v = self.lookup("self")?;
        let t = self.temp(v.ty.clone());
        self.emit(Inst::LoadLocal(t, v.id));
        let ty = match &v.ty {
            Type::Ref(m, _) => Type::Ref(*m, Box::new(Type::Named(parent))),
            _ => Type::Named(parent),
        };
        self.temp_types.insert(t, ty.clone());
        Some((t, ty))
    }

    fn is_super_base(&self, base: &Expr) -> bool {
        matches!(&base.kind, ExprKind::Name(n) if n == "super") && self.lookup("super").is_none()
    }

    /// Dynamic dispatch for a virtual method/property call
    /// through static class `static_owner`: load the hidden
    /// `$vtable` class id (slot 0) and branch to the nearest
    /// concrete implementation for the object's actual class.
    /// The closed world (whole-program compilation) makes the
    /// target set exact; the fallback is unreachable for
    /// checked programs and panics rather than calling an
    /// abstract or wrong implementation.
    fn virtual_call(
        &mut self,
        static_owner: &str,
        method: &str,
        base_t: Temp,
        arg_temps: Vec<Temp>,
        ret: &Type,
    ) -> (Temp, Type) {
        let chosen = self
            .checker
            .lookup_method(static_owner, method)
            .map(|(_, key, _)| key)
            .unwrap_or_else(|| format!("{static_owner}${method}"));
        self.virtual_call_key(static_owner, method, &chosen, base_t, arg_temps, ret)
    }

    fn virtual_call_key(
        &mut self,
        static_owner: &str,
        method: &str,
        chosen_key: &str,
        base_t: Temp,
        arg_temps: Vec<Temp>,
        ret: &Type,
    ) -> (Temp, Type) {
        let groups = self
            .checker
            .dispatch_targets_key(static_owner, method, chosen_key);
        let id_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(id_t, base_t, 0, Type::Int));
        let result = self.new_local(ret.clone());
        let end_l = self.label("dispatch_end");
        for (ids, target_key, decl_owner) in &groups {
            let mut cond: Option<Temp> = None;
            for id in ids {
                let id_const = self.const_int(*id);
                let eq = self.cmp(BinOp::Eq, id_t, id_const, &Type::Int);
                cond = Some(match cond {
                    None => eq,
                    Some(prev) => {
                        let t = self.temp(Type::Bool);
                        self.emit(Inst::Bin(t, BinOp::Or, prev, eq, Type::Bool));
                        t
                    }
                });
            }
            let cond = cond.unwrap();
            let call_l = self.label("dispatch_call");
            let next_l = self.label("dispatch_next");
            self.emit(Inst::BrCond(cond, call_l.clone(), next_l.clone()));
            self.emit(Inst::Label(call_l));
            let (key, sig) = self
                .ensure_method_lowered_key(decl_owner, method, target_key, decl_owner)
                .expect("dispatch target is a concrete method");
            let mut call_args = vec![base_t];
            call_args.extend(arg_temps.iter().copied());
            let t = self.temp(sig.ret.clone());
            self.emit(Inst::Call(
                t,
                key,
                call_args,
                sig.params.clone(),
                sig.ret.clone(),
            ));
            self.emit(Inst::StoreLocal(result, t));
            self.emit(Inst::Br(end_l.clone()));
            self.emit(Inst::Label(next_l));
        }
        // Unreachable for a checked program: every concrete
        // subclass in the closed world has a target above.
        let msg_t = self.temp(Type::Str);
        self.emit(Inst::ConstStr(
            msg_t,
            "dynamic dispatch failed: unknown class id".to_string(),
        ));
        let panic_t = self.temp(Type::Never);
        self.emit(Inst::RtCall(
            panic_t,
            "yev_rt_panic",
            vec![msg_t],
            Type::Never,
        ));
        self.emit(Inst::StoreLocal(result, panic_t));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(end_l));
        let t = self.temp(ret.clone());
        self.emit(Inst::LoadLocal(t, result));
        (t, ret.clone())
    }

    fn property_call_direct(
        &mut self,
        base_t: Temp,
        base_ty: &Type,
        prop: &str,
        setter: bool,
        value: Option<Temp>,
        direct: bool,
    ) -> Option<(Temp, Type)> {
        let (decl_owner, concrete, _) = self.checker.property_sig(base_ty, prop, setter)?;
        let method = format!("${}${prop}", if setter { "set" } else { "get" });
        // Virtual property: dispatch unless this is a `super`
        // call or only one implementation exists in the world.
        if !direct {
            if let Type::Named(static_owner) = base_ty.deref_ty() {
                if self.checker.needs_dispatch(&static_owner, &method) {
                    let (_, sig) = self.ensure_method_lowered(&decl_owner, &method, &concrete)?;
                    let args: Vec<Temp> = value.into_iter().collect();
                    return Some(self.virtual_call(
                        &static_owner,
                        &method,
                        base_t,
                        args,
                        &sig.ret.clone(),
                    ));
                }
            }
        }
        // A single dispatch target (e.g. one concrete subclass
        // implementing an abstract property) calls directly.
        let decl_owner = if direct {
            decl_owner
        } else {
            match base_ty.deref_ty() {
                Type::Named(static_owner) => {
                    let groups = self.checker.dispatch_targets(&static_owner, &method);
                    if groups.len() == 1 {
                        groups[0].1.clone()
                    } else {
                        decl_owner
                    }
                }
                _ => decl_owner,
            }
        };
        let concrete = if self.checker.classes.contains_key(&decl_owner) {
            decl_owner.clone()
        } else {
            concrete
        };
        let (key, sig) = self.ensure_method_lowered(&decl_owner, &method, &concrete)?;
        if let Some(self_ty) = sig.params.first() {
            self.temp_types.insert(base_t, self_ty.clone());
        }
        let mut arg_temps = vec![base_t];
        if let Some(v) = value {
            arg_temps.push(v);
        }
        let t = self.temp(sig.ret.clone());
        self.emit(Inst::Call(
            t,
            key,
            arg_temps,
            sig.params.clone(),
            sig.ret.clone(),
        ));
        Some((t, sig.ret))
    }

    /// Call `method` on an already-evaluated receiver temp
    /// (closure17-e: compound-assignment operator methods
    /// and index `get`/`set` places). Mirrors
    /// `property_call_direct`'s dispatch rules: virtual
    /// dispatch when the closed world has more than one
    /// implementation, direct call otherwise, generic owners
    /// instantiated per concrete type. Argument temps are
    /// already lowered against the signature.
    /// Closure20-e: call through a `dyn Trait` box
    /// `[value, method fn ptrs...]`. Arguments whose
    /// declared type mentions the trait object at the top
    /// level (`Self`, `&Self`, `&mut Self` in the trait)
    /// unwrap to the concrete value inside the argument's
    /// box — before this, `a.eq(&b)` compared against the
    /// box itself (wrong answer) and a `Self` return was
    /// handed back as if it were a trait object
    /// (segfault on the next dispatch). A `Self` return
    /// rewraps the concrete result with the receiver's
    /// own vtable slots, so the result is a genuine
    /// `dyn Trait` of the same concrete type.
    fn dyn_call_temp(
        &mut self,
        base_t: Temp,
        trait_name: &str,
        binds: &[(String, Type)],
        method: &str,
        args: Vec<(Temp, Type)>,
    ) -> Option<(Temp, Type)> {
        let methods = self.checker.dyn_trait_methods(trait_name);
        let idx = methods.iter().position(|m| m == method)?;
        let sig = self.checker.dyn_operator_sig(trait_name, binds, method)?;
        let fn_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(fn_t, base_t, idx + 1, Type::Int));
        let recv_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(recv_t, base_t, 0, Type::Int));
        let mut arg_temps = vec![recv_t];
        let mut arg_tys = vec![Type::Int];
        for ((at, aty), pty) in args.into_iter().zip(sig.params.iter().skip(1)) {
            let pty_deref = pty.deref_ty();
            let mut at = at;
            // `dyn`/`&dyn` argument: references to heap
            // values are the value pointer itself, so
            // the temp is the trait object box either
            // way; load the concrete value out of slot
            // 0. (A concrete value already wrapped by
            // `expr` arrives as `dyn` too.) A borrowed
            // concrete value (`&V` for `&Self`) already
            // points at the concrete value and passes
            // unchanged.
            if matches!(pty_deref, Type::Dyn(..)) && matches!(aty.deref_ty(), Type::Dyn(..)) {
                let val_t = self.temp(Type::Int);
                self.emit(Inst::FieldLoad(val_t, at, 0, Type::Int));
                at = val_t;
            }
            arg_temps.push(at);
            arg_tys.push(aty);
        }
        let ret = sig.ret.clone();
        let t = self.temp(ret.clone());
        self.emit(Inst::CallPtr(t, fn_t, arg_temps, arg_tys, ret.clone()));
        if matches!(&ret, Type::Dyn(n, _) if n == trait_name) {
            let box_t = self.temp(ret.clone());
            self.emit(Inst::AllocBox(box_t, methods.len() + 1));
            self.emit(Inst::FieldStore(box_t, 0, t));
            for i in 0..methods.len() {
                let slot = self.temp(Type::Int);
                self.emit(Inst::FieldLoad(slot, base_t, i + 1, Type::Int));
                self.emit(Inst::FieldStore(box_t, i + 1, slot));
            }
            return Some((box_t, ret));
        }
        Some((t, ret))
    }

    fn method_call_temp(
        &mut self,
        base_t: Temp,
        base_ty: &Type,
        method: &str,
        arg_temps: Vec<Temp>,
    ) -> Option<(Temp, Type)> {
        if let Type::Dyn(trait_name, _dyn_binds) = base_ty.deref_ty() {
            let args: Vec<(Temp, Type)> = arg_temps
                .into_iter()
                .map(|t| {
                    let ty = self.temp_types.get(&t).cloned().unwrap_or(Type::Int);
                    (t, ty)
                })
                .collect();
            return self.dyn_call_temp(base_t, &trait_name, &_dyn_binds, method, args);
        }
        let owner = match base_ty.deref_ty() {
            Type::Named(owner) => owner,
            _ => return None,
        };
        // Closure32-a: choose among same-name operator
        // overloads by the argument temp types (compound
        // assignment and index `get`/`set` places), not by
        // the method-table entry.
        let arg_guesses: Vec<Option<Type>> = arg_temps
            .iter()
            .map(|t| self.temp_types.get(t).cloned())
            .collect();
        let (decl_owner, _sig, chosen_key) =
            self.checker
                .method_sig_for_args(&owner, method, &arg_guesses)?;
        if self.checker.needs_dispatch_key(&owner, method, &chosen_key) {
            let (_, lowered) =
                self.ensure_method_lowered_key(&decl_owner, method, &chosen_key, &owner)?;
            return Some(self.virtual_call_key(
                &owner,
                method,
                &chosen_key,
                base_t,
                arg_temps,
                &lowered.ret.clone(),
            ));
        }
        // One possible implementation calls directly, even
        // when the static declaration is abstract.
        let (decl_owner, chosen_key) = {
            let groups = self
                .checker
                .dispatch_targets_key(&owner, method, &chosen_key);
            if groups.len() == 1 {
                (groups[0].2.clone(), groups[0].1.clone())
            } else {
                (decl_owner, chosen_key)
            }
        };
        let concrete = if self.checker.classes.contains_key(&decl_owner) {
            decl_owner.clone()
        } else {
            owner.clone()
        };
        let (key, sig) =
            self.ensure_method_lowered_key(&decl_owner, method, &chosen_key, &concrete)?;
        if let Some(self_ty) = sig.params.first() {
            self.temp_types.insert(base_t, self_ty.clone());
        }
        let mut call_args = vec![base_t];
        call_args.extend(arg_temps);
        let t = self.temp(sig.ret.clone());
        self.emit(Inst::Call(
            t,
            key,
            call_args,
            sig.params.clone(),
            sig.ret.clone(),
        ));
        Some((t, sig.ret))
    }

    fn load_prepared(&mut self, prepared: &PreparedPlace) -> Temp {
        let ty = prepared.ty().deref_ty();
        match prepared {
            PreparedPlace::Local { id, .. } => {
                let t = self.temp(ty);
                self.emit(Inst::LoadLocal(t, *id));
                t
            }
            PreparedPlace::Field { base_t, idx, .. } => {
                let t = self.temp(ty.clone());
                self.emit(Inst::FieldLoad(t, *base_t, *idx, ty));
                t
            }
            PreparedPlace::Property {
                base_t,
                base_ty,
                name,
                direct,
                ..
            } => match self.property_call_direct(*base_t, base_ty, name, false, None, *direct) {
                Some((t, _)) => t,
                None => {
                    let t = self.temp(Type::Int);
                    self.emit(Inst::ConstInt(t, 0));
                    t
                }
            },
            PreparedPlace::Index { base_t, idx_t, .. } => {
                let t = self.temp(ty.clone());
                self.emit(Inst::RtCall(
                    t,
                    "yev_rt_list_get",
                    vec![*base_t, *idx_t],
                    ty,
                ));
                t
            }
            PreparedPlace::UserIndex {
                base_t,
                base_ty,
                idx_t,
                ..
            } => match self.method_call_temp(*base_t, base_ty, "get", vec![*idx_t]) {
                Some((t, _)) => t,
                None => {
                    let t = self.temp(Type::Int);
                    self.emit(Inst::ConstInt(t, 0));
                    t
                }
            },
            PreparedPlace::Global { name, .. } => {
                let t = self.temp(ty.clone());
                self.emit(Inst::GlobalLoad(t, name.clone(), ty));
                t
            }
            PreparedPlace::Invalid => {
                let t = self.temp(Type::Int);
                self.emit(Inst::ConstInt(t, 0));
                t
            }
        }
    }

    fn store_prepared(&mut self, prepared: &PreparedPlace, temp: Temp) {
        match prepared {
            PreparedPlace::Local {
                name,
                id,
                ty,
                drop_owned,
                moved,
            } => {
                // If the RHS moved the old value out, it owns it now;
                // dropping here would double-free.
                let now_moved = self.lookup(name).map(|v| v.moved).unwrap_or(*moved);
                if *drop_owned && !now_moved && !self.checker.is_copy(ty) {
                    self.emit_drop_local(*id, ty);
                }
                self.emit(Inst::StoreLocal(*id, temp));
                if let Some((env_id, cap_map)) = self.capture_env.clone() {
                    if let Some((idx, _)) = cap_map.get(name) {
                        let env_t = self.temp(Type::Int);
                        self.emit(Inst::LoadLocal(env_t, env_id));
                        self.emit(Inst::FieldStore(env_t, *idx, temp));
                    }
                }
                for scope in self.scopes.iter_mut().rev() {
                    if let Some(var) = scope.get_mut(name) {
                        var.moved = false;
                        break;
                    }
                }
            }
            PreparedPlace::Field { base_t, idx, ty } => {
                let mut visiting = Vec::new();
                if self.type_has_destructor(ty, &mut visiting) {
                    let old = self.temp(ty.clone());
                    self.emit(Inst::FieldLoad(old, *base_t, *idx, ty.clone()));
                    self.emit_destructors(old, ty);
                }
                self.emit(Inst::FieldStore(*base_t, *idx, temp));
            }
            PreparedPlace::Property {
                base_t,
                base_ty,
                name,
                direct,
                ..
            } => {
                self.property_call_direct(*base_t, base_ty, name, true, Some(temp), *direct);
            }
            PreparedPlace::Index { base_t, idx_t, .. } => {
                let t = self.temp(Type::Unit);
                self.emit(Inst::RtCall(
                    t,
                    "yev_rt_list_set",
                    vec![*base_t, *idx_t, temp],
                    Type::Unit,
                ));
            }
            PreparedPlace::UserIndex {
                base_t,
                base_ty,
                idx_t,
                ..
            } => {
                self.method_call_temp(*base_t, base_ty, "set", vec![*idx_t, temp]);
            }
            PreparedPlace::Global { name, ty } => {
                let mut visiting = Vec::new();
                if self.type_has_destructor(ty, &mut visiting) {
                    let old = self.temp(ty.clone());
                    self.emit(Inst::GlobalLoad(old, name.clone(), ty.clone()));
                    self.emit_destructors(old, ty);
                }
                self.emit(Inst::GlobalStore(name.clone(), temp));
            }
            PreparedPlace::Invalid => {}
        }
    }

    /// A generic instance created by substitution during
    /// monomorphization (e.g. `CancellableTask$Int` inside a
    /// generic wrapper) may never have been registered in the
    /// checker's struct table, because no checked source wrote
    /// that type. Register it on first use so field access and
    /// struct literals find their layout instead of panicking.
    fn ensure_instance(&mut self, ty: &Type) {
        match ty {
            Type::Named(name) => {
                if !self.checker.structs.contains_key(name)
                    && !self.checker.enums.contains_key(name)
                {
                    if let Some((base, args)) = crate::checker::generic_instance(name) {
                        for arg in &args {
                            self.ensure_instance(arg);
                        }
                        self.checker
                            .instantiate_named(&base, &args, Span::default());
                    }
                }
            }
            Type::Option(inner) | Type::List(inner) | Type::Array(inner, _) => {
                self.ensure_instance(inner)
            }
            Type::Result(a, b) => {
                self.ensure_instance(a);
                self.ensure_instance(b);
            }
            Type::Tuple(ts) => {
                for t in ts {
                    self.ensure_instance(t);
                }
            }
            Type::Ref(_, inner) => self.ensure_instance(inner),
            _ => {}
        }
    }

    fn resolve(&mut self, te: &TypeExpr) -> Type {
        // checker already validated; resolve without diagnostics
        match te {
            TypeExpr::Named(name, _) => match name.as_str() {
                "Self" => match &self.self_type {
                    Some(owner) => self.resolve_named(owner),
                    None => Type::Error,
                },
                _ => Type::from_name(name).unwrap_or_else(|| self.resolve_named(name)),
            },
            TypeExpr::Option(t, _) => Type::Option(Box::new(self.resolve(t))),
            TypeExpr::Result(a, b, _) => {
                Type::Result(Box::new(self.resolve(a)), Box::new(self.resolve(b)))
            }
            TypeExpr::List(t, _) => Type::List(Box::new(self.resolve(t))),
            TypeExpr::Ref(m, t, _) => Type::Ref(*m, Box::new(self.resolve(t))),
            TypeExpr::Tuple(ts, _) => {
                let resolved: Vec<Type> = ts.iter().map(|t| self.resolve(t)).collect();
                Type::Tuple(resolved)
            }
            TypeExpr::Generic(name, args, _) if name == "Array" && args.len() == 2 => {
                let elem = self.resolve(&args[0]);
                let n = match &args[1] {
                    TypeExpr::Named(c, _) => c
                        .strip_prefix("$const")
                        .and_then(|v| v.parse::<usize>().ok())
                        .unwrap_or(0),
                    _ => 0,
                };
                Type::Array(Box::new(elem), n)
            }
            TypeExpr::Generic(name, args, _) if name == "$dyn" => match args.first() {
                Some(TypeExpr::Named(n, _)) => {
                    let mut binds: Vec<(String, Type)> = Vec::new();
                    for arg in args.iter().skip(1) {
                        if let TypeExpr::Generic(bname, bargs, _) = arg {
                            if bname == "$assoc_bind" && bargs.len() == 2 {
                                if let TypeExpr::Named(aname, _) = &bargs[0] {
                                    let ty = self.resolve(&bargs[1]);
                                    binds.push((aname.clone(), ty));
                                }
                            }
                        }
                    }
                    binds.sort_by(|a, b| a.0.cmp(&b.0));
                    Type::Dyn(n.clone(), binds)
                }
                _ => Type::Error,
            },
            TypeExpr::Generic(name, args, _) if name == "$assoc" => {
                let owner = match args.first() {
                    Some(TypeExpr::Named(n, _)) => n.clone(),
                    _ => String::new(),
                };
                let assoc = match args.get(1) {
                    Some(TypeExpr::Named(n, _)) => n.clone(),
                    _ => String::new(),
                };
                if let Some(t) = self.subst.get(&format!("{owner}::{assoc}")) {
                    return t.clone();
                }
                let concrete_owner = if owner == "Self" {
                    self.self_type.clone().unwrap_or_default()
                } else if let Some(Type::Named(n)) = self.subst.get(&owner) {
                    n.clone()
                } else {
                    owner.clone()
                };
                self.checker
                    .assoc_type_of(&Type::Named(concrete_owner), &assoc)
                    .unwrap_or(Type::Error)
            }
            TypeExpr::Generic(name, args, _) if name == "$assoc_owner" => {
                let assoc = match args.get(1) {
                    Some(TypeExpr::Named(n, _)) => n.clone(),
                    _ => String::new(),
                };
                let owner_ty = match args.first() {
                    Some(owner) => self.resolve(owner),
                    None => Type::Error,
                };
                self.checker
                    .assoc_type_of(&owner_ty, &assoc)
                    .unwrap_or(Type::Error)
            }
            TypeExpr::Generic(name, args, span) if name == "$pure_fn" => match args.first() {
                Some(TypeExpr::Fn(params, ret, _)) => {
                    let ps: Vec<Type> = params.iter().map(|t| self.resolve(t)).collect();
                    let r = self.resolve(ret);
                    Type::Fn(false, ps, Box::new(r))
                }
                _ => Type::Error,
            },
            TypeExpr::Generic(name, args, span) if name == "$async_fn" => match args.first() {
                Some(TypeExpr::Fn(params, ret, _)) => {
                    let ps: Vec<Type> = params.iter().map(|t| self.resolve(t)).collect();
                    let r = self.resolve(ret);
                    Type::Fn(true, ps, Box::new(r))
                }
                _ => Type::Error,
            },
            TypeExpr::Generic(name, args, span) => {
                let arg_tys: Vec<Type> = args.iter().map(|a| self.resolve(a)).collect();
                self.checker.instantiate_named(name, &arg_tys, *span)
            }
            TypeExpr::Fn(params, ret, _) => {
                let ps: Vec<Type> = params.iter().map(|t| self.resolve(t)).collect();
                let r = self.resolve(ret);
                Type::Fn(false, ps, Box::new(r))
            }
        }
    }

    fn resolve_named(&self, name: &str) -> Type {
        if let Some(t) = self.subst.get(name) {
            return t.clone();
        }
        // `Self` inside `impl List`/`impl Option`/`impl Result`
        // (plain or encoded concrete owner) is the builtin
        // generic type itself.
        match name {
            "List" => {
                return Type::List(Box::new(
                    self.subst
                        .get("T")
                        .cloned()
                        .unwrap_or_else(|| Type::Param("T".to_string())),
                ));
            }
            "Option" => {
                return Type::Option(Box::new(
                    self.subst
                        .get("T")
                        .cloned()
                        .unwrap_or_else(|| Type::Param("T".to_string())),
                ));
            }
            "Result" => {
                return Type::Result(
                    Box::new(
                        self.subst
                            .get("T")
                            .cloned()
                            .unwrap_or_else(|| Type::Param("T".to_string())),
                    ),
                    Box::new(
                        self.subst
                            .get("E")
                            .cloned()
                            .unwrap_or_else(|| Type::Param("E".to_string())),
                    ),
                );
            }
            "Generator" => {
                let elem = self
                    .subst
                    .get("T")
                    .cloned()
                    .unwrap_or_else(|| Type::Param("T".to_string()));
                return crate::checker::generator_type_of(&elem);
            }
            "Channel" | "Task" => {
                let elem = self
                    .subst
                    .get("T")
                    .cloned()
                    .unwrap_or_else(|| Type::Param("T".to_string()));
                let encoded = format!("{}${}", name, crate::checker::type_code(&elem));
                crate::checker::register_generic_instance(
                    &encoded,
                    name,
                    std::slice::from_ref(&elem),
                );
                return Type::Named(encoded);
            }
            _ => {}
        }
        if let Some((base, args)) = crate::checker::generic_instance(name) {
            match (base.as_str(), args.as_slice()) {
                ("List", [elem]) => return Type::List(Box::new(elem.clone())),
                ("Option", [elem]) => return Type::Option(Box::new(elem.clone())),
                ("Result", [ok, err]) => {
                    return Type::Result(Box::new(ok.clone()), Box::new(err.clone()));
                }
                _ => {}
            }
        }
        if let Some(t) = Type::from_name(name) {
            return t;
        }
        match self.checker.aliases.get(name) {
            Some(t) => t.clone(),
            None => Type::Named(name.to_string()),
        }
    }

    /// Is this place rooted in a borrowed value (`&Self`
    /// field chain, captured variable)? A non-Copy field
    /// read from such a place clones; from an owned root it
    /// moves the root instead.
    fn place_root_borrowed(&self, base: &Expr, base_ty: &Type) -> bool {
        if matches!(base_ty, Type::Ref(_, _)) {
            return true;
        }
        match crate::checker::root_name(base) {
            Some(root) => self
                .lookup(&root)
                .map(|v| matches!(v.ty, Type::Ref(_, _)))
                .unwrap_or(false),
            None => false,
        }
    }

    fn expr_borrowed(&mut self, e: &Expr) -> (Temp, Type) {
        match &e.kind {
            ExprKind::Name(name) => {
                if name == "super" && self.lookup(name).is_none() {
                    if let Some(result) = self.super_receiver() {
                        return result;
                    }
                }
                if let Some(v) = self.lookup(name) {
                    let t = self.temp(v.ty.clone());
                    self.emit(Inst::LoadLocal(t, v.id));
                    return (t, v.ty);
                }
                self.expr(e, None)
            }
            ExprKind::Field(base, field) => {
                let (base_t, base_ty) = self.expr_borrowed(base);
                if let Type::Tuple(ts) = base_ty.deref_ty() {
                    if let Ok(idx) = field.parse::<usize>() {
                        if let Some(fty) = ts.get(idx).cloned() {
                            let t = self.temp(fty.clone());
                            self.emit(Inst::FieldLoad(t, base_t, idx, fty.clone()));
                            // Closure72-a: an owned base
                            // temporary dies at the
                            // extraction, sparing a
                            // moved-out field.
                            if !matches!(fty, Type::Ref(_, _)) {
                                self.drop_temp_receiver(base, base_t, &base_ty, Some(idx));
                            }
                            return (t, fty);
                        }
                    }
                }
                if let Type::Named(sname) = base_ty.deref_ty() {
                    if let Some(info) = self.checker.structs.get(&sname).cloned() {
                        if let Some((idx, (_, fty))) = info
                            .fields
                            .iter()
                            .enumerate()
                            .find(|(_, (n, _))| n == field)
                        {
                            let fty = fty.clone();
                            let t = self.temp(fty.clone());
                            self.emit(Inst::FieldLoad(t, base_t, idx, fty.clone()));
                            if !matches!(fty, Type::Ref(_, _)) {
                                self.drop_temp_receiver(base, base_t, &base_ty, Some(idx));
                            }
                            return (t, fty);
                        }
                    }
                }
                let direct = self.is_super_base(base);
                if let Some(result) =
                    self.property_call_direct(base_t, &base_ty, field, false, None, direct)
                {
                    // Closure72-a: property getter on an
                    // owned temporary; the getter borrows
                    // it, so it dies once the value exists.
                    if !matches!(result.1, Type::Ref(_, _)) {
                        self.drop_temp_receiver(base, base_t, &base_ty, None);
                    }
                    return result;
                }
                self.expr(e, None)
            }
            ExprKind::Index(base, idx) => {
                if let Some(Type::Named(owner)) = self.guess_ty(base).map(|t| t.deref_ty()) {
                    if self.checker.lookup_method(&owner, "get").is_some() {
                        let callee = Expr {
                            kind: ExprKind::Field(Box::new((**base).clone()), "get".to_string()),
                            span: e.span,
                        };
                        return self.call(
                            e.span,
                            &callee,
                            std::slice::from_ref(idx.as_ref()),
                            None,
                        );
                    }
                }
                // Closure20-e: index read through
                // `dyn Trait` in borrowed position.
                if let Some(Type::Dyn(trait_name, _dyn_binds)) =
                    self.guess_ty(base).map(|t| t.deref_ty())
                {
                    if self
                        .checker
                        .dyn_operator_sig(&trait_name, &_dyn_binds, "get")
                        .map(|sig| sig.params.len() == 2 && !sig.is_async)
                        .unwrap_or(false)
                    {
                        let callee = Expr {
                            kind: ExprKind::Field(Box::new((**base).clone()), "get".to_string()),
                            span: e.span,
                        };
                        return self.call(
                            e.span,
                            &callee,
                            std::slice::from_ref(idx.as_ref()),
                            None,
                        );
                    }
                }
                let (base_t, base_ty) = self.expr_borrowed(base);
                let (idx_t, _) = self.expr(idx, Some(&Type::Int));
                let elem = match base_ty.deref_ty() {
                    Type::List(elem) | Type::Array(elem, _) => *elem,
                    _ => Type::Error,
                };
                let t = self.temp(elem.clone());
                self.emit(Inst::RtCall(
                    t,
                    "yev_rt_list_get",
                    vec![base_t, idx_t],
                    elem.clone(),
                ));
                // Closure72-a: indexing an owned list
                // temporary (`[make(1)][0].n`): the reader
                // owns a deep copy (as in value position),
                // then the list temporary and its original
                // elements are destroyed exactly once. A
                // named list keeps sharing, as before.
                if Self::is_owned_temp_expr(base) && !matches!(base_ty, Type::Ref(_, _)) {
                    let t = self.clone_owned(t, &elem, e.span);
                    self.drop_temp_receiver(base, base_t, &base_ty, None);
                    return (t, elem);
                }
                (t, elem)
            }
            _ => self.expr(e, None),
        }
    }

    fn expr(&mut self, e: &Expr, expected: Option<&Type>) -> (Temp, Type) {
        let (t, ty) = self.expr_inner(e, expected);
        if let Some(expected) = expected {
            if let Some(coerced) = self.coerce_dyn(t, &ty, expected) {
                return coerced;
            }
        }
        (t, ty)
    }

    /// Trait-object coercion at an expected-type position
    /// (let/return/argument/assignment and every other
    /// position that lowers through `expr` with an
    /// expected type): a concrete value boxes as
    /// `dyn Trait` (`wrap_dyn`, as before), and
    /// (closure30-b) a `dyn B` upcasts to `dyn A` when
    /// `A` is a supertrait of `B` by rebuilding the box
    /// in `A`'s vtable layout (`upcast_dyn`). The same
    /// applies under a reference: `&S` / `&dyn B` /
    /// a `&dyn B` variable where `&dyn A` (or `&mut`
    /// forms the checker accepts) is expected builds the
    /// `dyn A` box and passes its pointer, which is how
    /// a reference to a heap value is represented. The
    /// checker has already accepted the coercion
    /// (`is_subtype`, including associated-type binding
    /// compatibility); the guard is repeated here so a
    /// downcast or unrelated trait never rebuilds a box
    /// with the wrong layout. Identity (`dyn B` where
    /// `dyn B` is expected, same bindings) returns None
    /// and the value passes through untouched.
    fn coerce_dyn(&mut self, t: Temp, ty: &Type, expected: &Type) -> Option<(Temp, Type)> {
        match expected {
            Type::Dyn(trait_name, binds) => match ty {
                Type::Named(owner) => Some(self.wrap_dyn(t, owner, trait_name, binds)),
                Type::Dyn(sub_t, sub_binds)
                    if ty != expected && self.checker.is_subtype(ty, expected) =>
                {
                    Some(self.upcast_dyn(t, sub_t, sub_binds, trait_name, binds))
                }
                _ => None,
            },
            Type::Ref(_, inner) => {
                let Type::Dyn(trait_name, binds) = &**inner else {
                    return None;
                };
                // `&value` lowers to the value temp with
                // the value's own type; a reference
                // variable keeps its `Ref` type. Both
                // name the same box pointer.
                let source = ty.deref_ty();
                if source == **inner {
                    return None;
                }
                if !self.checker.is_subtype(&source, inner) {
                    return None;
                }
                let (box_t, _) = match &source {
                    Type::Named(owner) => self.wrap_dyn(t, owner, trait_name, binds),
                    Type::Dyn(sub_t, sub_binds) => {
                        self.upcast_dyn(t, sub_t, sub_binds, trait_name, binds)
                    }
                    _ => return None,
                };
                Some((box_t, expected.clone()))
            }
            _ => None,
        }
    }

    /// Upcast a `dyn B` box to `dyn A` (`A` a supertrait
    /// of `B`, closure30-b): a fresh box holding the
    /// same concrete value in slot 0 and, for each of
    /// `A`'s dispatchable methods in `A`'s layout order,
    /// the function pointer copied from that method's
    /// slot in the `dyn B` box. The layouts differ in
    /// general (`dyn B` lays `B`'s own methods out
    /// before its supertraits'), so reusing the box
    /// would dispatch the wrong method; copying by name
    /// also handles diamond inheritance and generic
    /// supertraits, whose method sets are already
    /// deduplicated in both layouts. The source box is
    /// abandoned, not freed: the value was moved (or
    /// borrowed, under `&dyn`), and the concrete value
    /// in slot 0 is shared, never duplicated.
    fn upcast_dyn(
        &mut self,
        value_t: Temp,
        sub_t: &str,
        _sub_binds: &[(String, Type)],
        sup_t: &str,
        sup_binds: &[(String, Type)],
    ) -> (Temp, Type) {
        let sub_methods = self.checker.dyn_trait_methods(sub_t);
        let sup_methods = self.checker.dyn_trait_methods(sup_t);
        let dyn_ty = Type::Dyn(sup_t.to_string(), sup_binds.to_vec());
        let box_t = self.temp(dyn_ty.clone());
        self.emit(Inst::AllocBox(box_t, sup_methods.len() + 1));
        let concrete = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(concrete, value_t, 0, Type::Int));
        self.emit(Inst::FieldStore(box_t, 0, concrete));
        for (i, method) in sup_methods.iter().enumerate() {
            match sub_methods.iter().position(|m| m == method) {
                Some(idx) => {
                    let slot = self.temp(Type::Int);
                    self.emit(Inst::FieldLoad(slot, value_t, idx + 1, Type::Int));
                    self.emit(Inst::FieldStore(box_t, i + 1, slot));
                }
                // Unreachable for a checker-accepted
                // upcast (every supertrait method is in
                // the subtrait's layout); keep lowering
                // total for rejected programs.
                None => {
                    let zero = self.const_int(0);
                    self.emit(Inst::FieldStore(box_t, i + 1, zero));
                }
            }
        }
        (box_t, dyn_ty)
    }

    /// Least upper bound of guessed branch/arm types,
    /// when it is a trait object (or reference to one):
    /// the expected type to lower every branch against
    /// so each branch value is boxed/upcast into that
    /// layout before it is stored (closure30-b). Without
    /// it, `if c { dyn_b } else { dyn_a }` stored the
    /// `dyn B` box raw and dispatched it through `A`'s
    /// layout (the same hazard the concrete/`dyn` mix
    /// already had). Restricted to `dyn` bounds: class
    /// layout is a prefix and needs no adjustment, and
    /// passing an expected type the checker did not use
    /// could otherwise change nested inference. A
    /// branch whose type cannot be guessed contributes
    /// nothing; if the bound then misses a wider
    /// branch, that branch stores raw exactly as before
    /// this change.
    fn dyn_lub_expected(&self, tys: &[Option<Type>]) -> Option<Type> {
        let mut acc: Option<Type> = None;
        for ty in tys.iter().flatten() {
            if *ty == Type::Never {
                continue;
            }
            acc = Some(match acc {
                None => ty.clone(),
                Some(prev) => self.checker.lub_type(&prev, ty)?,
            });
        }
        match &acc {
            Some(Type::Dyn(..)) => acc,
            Some(Type::Ref(_, inner)) if matches!(**inner, Type::Dyn(..)) => acc,
            _ => None,
        }
    }

    /// Box a concrete value as `dyn Trait`:
    /// [value, method fn ptrs in trait order].
    fn wrap_dyn(
        &mut self,
        value_t: Temp,
        owner: &str,
        trait_name: &str,
        binds: &[(String, Type)],
    ) -> (Temp, Type) {
        let methods = self.checker.dyn_trait_methods(trait_name);
        let dyn_ty = Type::Dyn(trait_name.to_string(), binds.to_vec());
        let box_t = self.temp(dyn_ty.clone());
        self.emit(Inst::AllocBox(box_t, methods.len() + 1));
        self.emit(Inst::FieldStore(box_t, 0, value_t));
        for (i, method) in methods.iter().enumerate() {
            let key = match self.checker.lookup_method(owner, method) {
                Some((decl_owner, _, _)) => self
                    .ensure_method_lowered(&decl_owner, method, owner)
                    .map(|(k, _)| k)
                    .unwrap_or_else(|| format!("{decl_owner}${method}")),
                None => format!("{owner}${method}"),
            };
            let addr = self.temp(Type::Int);
            self.emit(Inst::FnAddr(addr, key));
            self.emit(Inst::FieldStore(box_t, i + 1, addr));
        }
        (box_t, dyn_ty)
    }

    fn expr_inner(&mut self, e: &Expr, expected: Option<&Type>) -> (Temp, Type) {
        match &e.kind {
            ExprKind::Int(n) => {
                let t = self.temp(Type::Int);
                self.emit(Inst::ConstInt(t, *n));
                (t, Type::Int)
            }
            ExprKind::Float(n) => {
                let t = self.temp(Type::Float);
                self.emit(Inst::ConstFloat(t, *n));
                (t, Type::Float)
            }
            ExprKind::Num(v) => {
                let ty = num_value_type(*v);
                match v {
                    NumValue::Int128(n) => {
                        let lo = self.const_int(*n as i64);
                        let hi = self.const_int((*n >> 64) as i64);
                        (self.box128(lo, hi, ty.clone()), ty)
                    }
                    NumValue::UInt128(n) => {
                        let lo = self.const_int(*n as i64);
                        let hi = self.const_int((*n >> 64) as i64);
                        (self.box128(lo, hi, ty.clone()), ty)
                    }
                    NumValue::Float32(f) => {
                        let t = self.temp(ty.clone());
                        self.emit(Inst::ConstFloat32(t, *f));
                        (t, ty)
                    }
                    _ => {
                        let t = self.temp(ty.clone());
                        self.emit(Inst::ConstInt(t, v.slot_bits()));
                        (t, ty)
                    }
                }
            }
            ExprKind::Bool(b) => {
                let t = self.temp(Type::Bool);
                self.emit(Inst::ConstBool(t, *b));
                (t, Type::Bool)
            }
            ExprKind::Str(s) => {
                let t = self.temp(Type::Str);
                self.emit(Inst::ConstStr(t, s.clone()));
                (t, Type::Str)
            }
            ExprKind::Name(name) => {
                if let Some(v) = self.lookup(name) {
                    let t = self.temp(v.ty.clone());
                    self.emit(Inst::LoadLocal(t, v.id));
                    if !self.checker.is_copy(&v.ty) {
                        self.mark_moved(name);
                    }
                    (t, v.ty)
                } else if let Some(const_expr) = self.const_exprs.get(name).cloned() {
                    if self.const_depth >= 256 {
                        let t = self.temp(Type::Error);
                        self.emit(Inst::ConstInt(t, 0));
                        return (t, Type::Error);
                    }
                    let const_ty = self.checker.consts.get(name).cloned();
                    self.const_depth += 1;
                    let result = self.expr(&const_expr, expected.or(const_ty.as_ref()));
                    self.const_depth -= 1;
                    result
                } else if matches!(expected, Some(Type::Fn(_, _, _)))
                    && !self.checker.generic_fns.contains_key(name)
                    && (self.checker.fns.contains_key(name)
                        || self
                            .checker
                            .overload_call_keys
                            .contains_key(&(e.span.line, e.span.col)))
                {
                    let key = self
                        .checker
                        .overload_call_keys
                        .get(&(e.span.line, e.span.col))
                        .cloned()
                        .unwrap_or_else(|| name.clone());
                    self.fn_value(&key, expected.unwrap().clone())
                } else if expected.is_none()
                    && self.checker.fns.contains_key(name)
                    && !self.checker.overloads.contains_key(name)
                    && !self.checker.generic_fns.contains_key(name)
                {
                    // Closure58-a: `let f = inc;` — the
                    // checker now types a bare function name
                    // from its single declaration, so the
                    // lowering materializes the same fn
                    // value an annotated binding produced
                    // (it used to fall through to an Error
                    // temp and panic at the call site).
                    let sig = self.checker.fns.get(name).cloned().unwrap();
                    let ty = Type::Fn(sig.is_async, sig.params.clone(), Box::new(sig.ret));
                    self.fn_value(name, ty)
                } else if let Some(Type::Fn(is_async, params, ret)) = expected {
                    // Closure60-a: a generic function under
                    // an expected fn type; the wrapper body
                    // call carries the binding span, where
                    // the checker recorded the
                    // instantiation.
                    if self.checker.generic_fns.contains_key(name) {
                        let fn_ty = expected.unwrap().clone();
                        let fname = name.clone();
                        let span = e.span;
                        let _ = is_async;
                        return self.wrapper_closure(
                            Vec::new(),
                            params.clone(),
                            (**ret).clone(),
                            fn_ty,
                            move |_caps, arg_names| Expr {
                                kind: ExprKind::Call(
                                    Box::new(Expr {
                                        kind: ExprKind::Name(fname),
                                        span,
                                    }),
                                    arg_names
                                        .iter()
                                        .map(|n| Expr {
                                            kind: ExprKind::Name(n.clone()),
                                            span,
                                        })
                                        .collect(),
                                ),
                                span,
                            },
                        );
                    }
                    if let Some(Ok((param_tys, ret))) =
                        self.checker.builtin_fn_value_sig(name, expected)
                    {
                        let fn_ty = Type::Fn(false, param_tys.clone(), Box::new(ret.clone()));
                        let fname = name.clone();
                        let span = e.span;
                        return self.wrapper_closure(
                            Vec::new(),
                            param_tys,
                            ret,
                            fn_ty,
                            move |_caps, arg_names| Expr {
                                kind: ExprKind::Call(
                                    Box::new(Expr {
                                        kind: ExprKind::Name(fname),
                                        span,
                                    }),
                                    arg_names
                                        .iter()
                                        .map(|n| Expr {
                                            kind: ExprKind::Name(n.clone()),
                                            span,
                                        })
                                        .collect(),
                                ),
                                span,
                            },
                        );
                    }
                    let t = self.temp(Type::Error);
                    self.emit(Inst::ConstInt(t, 0));
                    (t, Type::Error)
                } else if let Some(Ok((param_tys, ret))) =
                    self.checker.builtin_fn_value_sig(name, expected)
                {
                    // Closure60-a: a builtin function value;
                    // the wrapper body is the ordinary
                    // builtin call.
                    let fn_ty = Type::Fn(false, param_tys.clone(), Box::new(ret.clone()));
                    let fname = name.clone();
                    let span = e.span;
                    self.wrapper_closure(
                        Vec::new(),
                        param_tys,
                        ret,
                        fn_ty,
                        move |_caps, arg_names| Expr {
                            kind: ExprKind::Call(
                                Box::new(Expr {
                                    kind: ExprKind::Name(fname),
                                    span,
                                }),
                                arg_names
                                    .iter()
                                    .map(|n| Expr {
                                        kind: ExprKind::Name(n.clone()),
                                        span,
                                    })
                                    .collect(),
                            ),
                            span,
                        },
                    )
                } else {
                    let t = self.temp(Type::Error);
                    self.emit(Inst::ConstInt(t, 0));
                    (t, Type::Error)
                }
            }
            ExprKind::Qualified(parts) => self.qualified(e.span, parts, &[], expected, true),
            ExprKind::Unary(op, inner) => match op {
                UnOp::Neg | UnOp::Not | UnOp::BitNot
                    if matches!(self.guess_ty(inner).map(|t| t.deref_ty()), Some(Type::Named(owner)) if self.checker.lookup_method(&owner, match *op { UnOp::Neg => "neg", UnOp::Not => "not", _ => "bitnot" }).is_some())
                        || matches!(self.guess_ty(inner).map(|t| t.deref_ty()), Some(Type::Dyn(trait_name, _dyn_binds)) if self.checker.dyn_operator_sig(&trait_name, &_dyn_binds, match *op { UnOp::Neg => "neg", UnOp::Not => "not", _ => "bitnot" }).map(|sig| sig.params.len() == 1 && !sig.is_async).unwrap_or(false)) =>
                {
                    let method = match *op {
                        UnOp::Neg => "neg",
                        UnOp::Not => "not",
                        _ => "bitnot",
                    };
                    let callee = Expr {
                        kind: ExprKind::Field(Box::new((**inner).clone()), method.to_string()),
                        span: e.span,
                    };
                    self.call(e.span, &callee, &[], expected)
                }
                UnOp::Neg => {
                    let (a, ty) = self.expr_borrowed(inner);
                    let ty = ty.deref_ty();
                    if ty == Type::Int128 || ty == Type::UInt128 {
                        let parts = self.unbox128(a);
                        if ty == Type::Int128 {
                            let z = self.const_int(0);
                            let min_hi = self.const_int(i64::MIN);
                            let is_min = self.cmp128(BinOp::Eq, parts, (z, min_hi), false);
                            self.panic_if(is_min, "integer overflow");
                        }
                        let n = self.neg128(parts);
                        (self.box128(n.0, n.1, ty.clone()), ty)
                    } else if ty == Type::Float16 {
                        let flipped = self.wbin_c(BinOp::BitXor, a, 0x8000);
                        (flipped, ty)
                    } else {
                        let t = self.temp(ty.clone());
                        self.emit(Inst::Neg(t, a, ty.clone()));
                        (t, ty)
                    }
                }
                UnOp::BitNot => {
                    let (a, ty) = self.expr_borrowed(inner);
                    let ty = ty.deref_ty();
                    // XOR with all-ones within the type's width:
                    // -1 for signed (sign-extended slot) and
                    // UInt64, the width mask for smaller unsigned.
                    let mask: i64 = match ty.int_range() {
                        Some((_, max)) if !ty.is_signed_int() => max as i64,
                        _ => -1,
                    };
                    if ty == Type::Int128 || ty == Type::UInt128 {
                        let parts = self.unbox128(a);
                        let m = self.const_int(-1);
                        let lo = self.wbin(BinOp::BitXor, parts.0, m);
                        let hi = self.wbin(BinOp::BitXor, parts.1, m);
                        (self.box128(lo, hi, ty.clone()), ty)
                    } else {
                        let mask_t = self.temp(ty.clone());
                        self.emit(Inst::ConstInt(mask_t, mask));
                        let t = self.temp(ty.clone());
                        self.emit(Inst::Bin(t, BinOp::BitXor, a, mask_t, ty.clone()));
                        (t, ty)
                    }
                }
                UnOp::Not => {
                    let (a, _) = self.expr_borrowed(inner);
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::Not(t, a));
                    (t, Type::Bool)
                }
                UnOp::Ref | UnOp::RefMut => {
                    let is_mut = *op == UnOp::RefMut;
                    // Closure59-a: propagate the expected
                    // pointee type into a hint-needing inner
                    // (`&MyOpt::None`), mirroring the checker.
                    let (t, inner_ty) = match expected {
                        Some(Type::Ref(_, inner_expected))
                            if self.checker.expr_needs_hint(inner) =>
                        {
                            let inner_expected = (**inner_expected).clone();
                            let (t, ty) = self.expr(inner, Some(&inner_expected));
                            (t, ty.deref_ty())
                        }
                        _ => self.borrow_of(inner),
                    };
                    let ref_ty = Type::Ref(is_mut, Box::new(inner_ty));
                    self.temp_types.insert(t, ref_ty.clone());
                    (t, ref_ty)
                }
            },
            ExprKind::Binary(op, lhs, rhs) => {
                let op_method = crate::checker::operator_method_name(*op);
                if let Some(method) = op_method {
                    // Closure20-e: binary operator
                    // through `dyn Trait`, including the
                    // `!=` fallback to `!eq(...)`.
                    if let Some(Type::Dyn(trait_name, _dyn_binds)) =
                        self.guess_ty(lhs).map(|t| t.deref_ty())
                    {
                        let has = self
                            .checker
                            .dyn_operator_sig(&trait_name, &_dyn_binds, method)
                            .map(|sig| sig.params.len() == 2 && !sig.is_async)
                            .unwrap_or(false);
                        if has {
                            let wants_ref = self
                                .checker
                                .dyn_operator_sig(&trait_name, &_dyn_binds, method)
                                .map(|sig| matches!(sig.params.get(1), Some(Type::Ref(_, _))))
                                .unwrap_or(false);
                            let arg = if wants_ref
                                && !matches!(rhs.kind, ExprKind::Unary(UnOp::Ref, _))
                            {
                                Expr {
                                    kind: ExprKind::Unary(UnOp::Ref, Box::new((**rhs).clone())),
                                    span: rhs.span,
                                }
                            } else {
                                (**rhs).clone()
                            };
                            let callee = Expr {
                                kind: ExprKind::Field(
                                    Box::new((**lhs).clone()),
                                    method.to_string(),
                                ),
                                span: e.span,
                            };
                            return self.call(e.span, &callee, &[arg], expected);
                        }
                        if *op == BinOp::NotEq
                            && self
                                .checker
                                .dyn_operator_sig(&trait_name, &_dyn_binds, "eq")
                                .map(|sig| sig.params.len() == 2 && !sig.is_async)
                                .unwrap_or(false)
                        {
                            let arg = Expr {
                                kind: ExprKind::Unary(UnOp::Ref, Box::new((**rhs).clone())),
                                span: rhs.span,
                            };
                            let callee = Expr {
                                kind: ExprKind::Field(Box::new((**lhs).clone()), "eq".to_string()),
                                span: e.span,
                            };
                            let (t, _) = self.call(e.span, &callee, &[arg], expected);
                            let out = self.temp(Type::Bool);
                            self.emit(Inst::Not(out, t));
                            return (out, Type::Bool);
                        }
                    }
                    if let Some(Type::Named(owner)) = self.guess_ty(lhs).map(|t| t.deref_ty()) {
                        let has = self
                            .checker
                            .lookup_method(&owner, method)
                            .map(|(_, key, has_self)| {
                                has_self
                                    && self
                                        .checker
                                        .fns
                                        .get(&key)
                                        .map(|sig| sig.params.len() == 2)
                                        .unwrap_or(false)
                            })
                            .unwrap_or(false);
                        if has {
                            let arg = if matches!(op, BinOp::Eq | BinOp::NotEq)
                                && !matches!(rhs.kind, ExprKind::Unary(UnOp::Ref, _))
                            {
                                Expr {
                                    kind: ExprKind::Unary(UnOp::Ref, Box::new((**rhs).clone())),
                                    span: rhs.span,
                                }
                            } else {
                                (**rhs).clone()
                            };
                            let callee = Expr {
                                kind: ExprKind::Field(
                                    Box::new((**lhs).clone()),
                                    method.to_string(),
                                ),
                                span: e.span,
                            };
                            return self.call(e.span, &callee, &[arg], expected);
                        }
                        if *op == BinOp::NotEq && self.checker.lookup_method(&owner, "eq").is_some()
                        {
                            let arg = Expr {
                                kind: ExprKind::Unary(UnOp::Ref, Box::new((**rhs).clone())),
                                span: rhs.span,
                            };
                            let callee = Expr {
                                kind: ExprKind::Field(Box::new((**lhs).clone()), "eq".to_string()),
                                span: e.span,
                            };
                            let (t, _) = self.call(e.span, &callee, &[arg], expected);
                            let out = self.temp(Type::Bool);
                            self.emit(Inst::Not(out, t));
                            return (out, Type::Bool);
                        }
                    }
                }
                self.binary(*op, lhs, rhs)
            }
            ExprKind::Call(callee, args) => self.call(e.span, callee, args, expected),
            ExprKind::GenericCall(name, _, args) => self.generic_call(e.span, name, args),
            ExprKind::Lambda { params, ret, body } => {
                self.lambda_expr(e.span, false, params, ret.as_ref(), body, expected)
            }
            ExprKind::AsyncLambda { params, ret, body } => {
                self.lambda_expr(e.span, true, params, ret.as_ref(), body, expected)
            }
            ExprKind::Await(inner) => {
                // Thread-backed await: join the task, blocking the
                // current thread. On a plain value it is identity.
                let (t, ty) = self.expr(inner, None);
                match &ty {
                    Type::Named(name) => match crate::checker::Checker::task_elem(name) {
                        Some(elem) => {
                            let elem = crate::checker::subst_type(&elem, &self.subst);
                            if let Some(root) = crate::checker::root_name(inner) {
                                self.mark_moved(&root);
                            }
                            let handle_t = self.temp(Type::Int);
                            self.emit(Inst::FieldLoad(handle_t, t, 0, Type::Int));
                            let joined = self.temp(elem.clone());
                            let rt = if elem == Type::Float {
                                "yev_rt_join_float"
                            } else {
                                "yev_rt_join"
                            };
                            self.emit(Inst::RtCall(joined, rt, vec![handle_t], elem.clone()));
                            (joined, elem)
                        }
                        None => (t, ty),
                    },
                    _ => (t, ty),
                }
            }
            ExprKind::Defer(block) => {
                // Statement position is handled in stmt(); the
                // checker rejects defer as a value.
                if let Some(frame) = self.defers.last_mut() {
                    frame.push(block.clone());
                }
                let t = self.temp(Type::Unit);
                self.emit(Inst::ConstInt(t, 0));
                (t, Type::Unit)
            }
            ExprKind::Select(arms) => {
                self.select_stmt(arms);
                let t = self.temp(Type::Unit);
                self.emit(Inst::ConstInt(t, 0));
                (t, Type::Unit)
            }
            ExprKind::Yield(_)
            | ExprKind::YieldFrom(_)
            | ExprKind::DeferExpr(_)
            | ExprKind::MacroCall(..)
            | ExprKind::NamedArg(..)
            | ExprKind::Spread(..) => {
                // The checker rejects a surviving `yield` (and a
                // normal parse expands macro/named forms away);
                // lowering stays total for error recovery.
                let t = self.temp(Type::Unit);
                self.emit(Inst::ConstInt(t, 0));
                (t, Type::Unit)
            }
            ExprKind::Guard { cond, els } => {
                let (c, _) = self.expr(cond, Some(&Type::Bool));
                let els_l = self.label("guard_else");
                let end_l = self.label("guard_end");
                self.emit(Inst::BrCond(c, end_l.clone(), els_l.clone()));
                self.emit(Inst::Label(els_l));
                self.block(els, None);
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(end_l));
                let t = self.temp(Type::Unit);
                self.emit(Inst::ConstInt(t, 0));
                (t, Type::Unit)
            }
            ExprKind::Field(base, field) => {
                let (base_t, base_ty) = self.expr_borrowed(base);
                self.ensure_instance(&base_ty);
                let derefed = base_ty.deref_ty();
                if let Type::Tuple(ts) = &derefed {
                    if let Ok(idx) = field.parse::<usize>() {
                        if let Some(fty) = ts.get(idx).cloned() {
                            let t = self.temp(fty.clone());
                            self.emit(Inst::FieldLoad(t, base_t, idx, fty.clone()));
                            if self.place_root_borrowed(base, &base_ty) {
                                // Field through a borrow: the reader
                                // owns an independent deep copy.
                                let t = self.clone_owned(t, &fty, e.span);
                                return (t, fty);
                            }
                            if !self.checker.is_copy(&fty) {
                                if let Some(root) = crate::checker::root_name(base) {
                                    self.mark_moved(&root);
                                }
                            }
                            // Closure72-a: an owned base
                            // temporary (`make(7).n`,
                            // `outer().inner`) is destroyed
                            // at the extraction, sparing a
                            // moved-out field slot.
                            if !matches!(fty, Type::Ref(_, _)) {
                                self.drop_temp_receiver(base, base_t, &base_ty, Some(idx));
                            }
                            return (t, fty);
                        }
                    }
                }
                if let Type::Named(sname) = &derefed {
                    if let Some(info) = self.checker.structs.get(sname).cloned() {
                        if let Some((idx, (_, fty))) = info
                            .fields
                            .iter()
                            .enumerate()
                            .find(|(_, (n, _))| n == field)
                        {
                            let fty = fty.clone();
                            let t = self.temp(fty.clone());
                            self.emit(Inst::FieldLoad(t, base_t, idx, fty.clone()));
                            if self.place_root_borrowed(base, &base_ty) {
                                // Field through a borrow: the reader
                                // owns an independent deep copy.
                                let t = self.clone_owned(t, &fty, e.span);
                                return (t, fty);
                            }
                            if !self.checker.is_copy(&fty) {
                                if let Some(root) = crate::checker::root_name(base) {
                                    self.mark_moved(&root);
                                }
                            }
                            // Closure72-a: an owned base
                            // temporary (`make(7).n`,
                            // `outer().inner`) is destroyed
                            // at the extraction, sparing a
                            // moved-out field slot.
                            if !matches!(fty, Type::Ref(_, _)) {
                                self.drop_temp_receiver(base, base_t, &base_ty, Some(idx));
                            }
                            return (t, fty);
                        }
                    }
                }
                // Computed property: a getter call; the root is not
                // moved (the value is freshly produced).
                let direct = self.is_super_base(base);
                if let Some(result) =
                    self.property_call_direct(base_t, &base_ty, field, false, None, direct)
                {
                    // Closure72-a: property getter on an
                    // owned temporary (`make_shape(3).area`).
                    if !matches!(result.1, Type::Ref(_, _)) {
                        self.drop_temp_receiver(base, base_t, &base_ty, None);
                    }
                    return result;
                }
                // Closure59-a: bound method value. The
                // receiver temp is captured (heap receivers
                // share their box, scalars copy — the same
                // semantics as closure capture) and the
                // wrapper body is an ordinary method call,
                // so virtual/dyn/bound dispatch and overload
                // selection match a direct call. The call
                // span is the field span, where the checker
                // recorded the selected overload.
                if !direct {
                    if let Some(Ok((_, _, sig))) =
                        self.checker.method_value_sig(&base_ty, field, expected)
                    {
                        // Closure60-a: async and owning-`self`
                        // methods bind too; the wrapper body
                        // is the ordinary call (awaited for
                        // async, so the spawned wrapper
                        // returns `ret`, not `Task<ret>`).
                        {
                            let is_async = sig.is_async;
                            let (param_tys, ret) = match expected {
                                Some(Type::Fn(_, ps, r))
                                    if sig
                                        .params
                                        .iter()
                                        .any(crate::checker::type_contains_param)
                                        || crate::checker::type_contains_param(&sig.ret) =>
                                {
                                    (ps.clone(), (**r).clone())
                                }
                                _ => (
                                    sig.params.iter().skip(1).cloned().collect::<Vec<_>>(),
                                    sig.ret.clone(),
                                ),
                            };
                            let fn_ty =
                                Type::Fn(is_async, param_tys.clone(), Box::new(ret.clone()));
                            let field_name = field.clone();
                            let span = e.span;
                            return self.wrapper_closure(
                                vec![(base_t, derefed.clone())],
                                param_tys,
                                ret,
                                fn_ty,
                                move |caps, arg_names| {
                                    let call = Expr {
                                        kind: ExprKind::Call(
                                            Box::new(Expr {
                                                kind: ExprKind::Field(
                                                    Box::new(Expr {
                                                        kind: ExprKind::Name(caps[0].clone()),
                                                        span,
                                                    }),
                                                    field_name,
                                                ),
                                                span,
                                            }),
                                            arg_names
                                                .iter()
                                                .map(|n| Expr {
                                                    kind: ExprKind::Name(n.clone()),
                                                    span,
                                                })
                                                .collect(),
                                        ),
                                        span,
                                    };
                                    if is_async {
                                        Expr {
                                            kind: ExprKind::Await(Box::new(call)),
                                            span,
                                        }
                                    } else {
                                        call
                                    }
                                },
                            );
                        }
                    }
                    // Closure60-a: bound builtin method
                    // value; the wrapper body is the
                    // ordinary builtin call on the captured
                    // receiver, so mutation through a heap
                    // receiver (list push/pop/...) is
                    // visible in the original exactly as
                    // with a hand-written closure.
                    if let Some(Ok((param_tys, ret, _))) =
                        self.checker.builtin_method_value_sig(&base_ty, field)
                    {
                        let fn_ty = Type::Fn(false, param_tys.clone(), Box::new(ret.clone()));
                        let field_name = field.clone();
                        let span = e.span;
                        return self.wrapper_closure(
                            vec![(base_t, derefed.clone())],
                            param_tys,
                            ret,
                            fn_ty,
                            move |caps, arg_names| Expr {
                                kind: ExprKind::Call(
                                    Box::new(Expr {
                                        kind: ExprKind::Field(
                                            Box::new(Expr {
                                                kind: ExprKind::Name(caps[0].clone()),
                                                span,
                                            }),
                                            field_name,
                                        ),
                                        span,
                                    }),
                                    arg_names
                                        .iter()
                                        .map(|n| Expr {
                                            kind: ExprKind::Name(n.clone()),
                                            span,
                                        })
                                        .collect(),
                                ),
                                span,
                            },
                        );
                    }
                }
                let t = self.temp(Type::Error);
                self.emit(Inst::ConstInt(t, 0));
                (t, Type::Error)
            }
            ExprKind::Index(base, idx) => {
                // Closure19-e: index read on a user type is
                // a `get` call in value position too (the
                // borrowed path already dispatched; this
                // path fell through to the list runtime and
                // segfaulted). Inside a monomorphised
                // generic body the receiver type is concrete,
                // so bound `get` resolves here as well.
                if let Some(Type::Named(owner)) = self.guess_ty(base).map(|t| t.deref_ty()) {
                    if self.checker.lookup_method(&owner, "get").is_some() {
                        let callee = Expr {
                            kind: ExprKind::Field(Box::new((**base).clone()), "get".to_string()),
                            span: e.span,
                        };
                        return self.call(
                            e.span,
                            &callee,
                            std::slice::from_ref(idx.as_ref()),
                            expected,
                        );
                    }
                }
                // Closure20-e: index read through
                // `dyn Trait` in value position.
                if let Some(Type::Dyn(trait_name, _dyn_binds)) =
                    self.guess_ty(base).map(|t| t.deref_ty())
                {
                    if self
                        .checker
                        .dyn_operator_sig(&trait_name, &_dyn_binds, "get")
                        .map(|sig| sig.params.len() == 2 && !sig.is_async)
                        .unwrap_or(false)
                    {
                        let callee = Expr {
                            kind: ExprKind::Field(Box::new((**base).clone()), "get".to_string()),
                            span: e.span,
                        };
                        return self.call(
                            e.span,
                            &callee,
                            std::slice::from_ref(idx.as_ref()),
                            expected,
                        );
                    }
                }
                let (base_t, base_ty) = self.expr_borrowed(base);
                let (idx_t, _) = self.expr(idx, Some(&Type::Int));
                let elem = match base_ty.deref_ty() {
                    Type::List(elem) | Type::Array(elem, _) => *elem,
                    _ => Type::Error,
                };
                let t = self.temp(elem.clone());
                self.emit(Inst::RtCall(
                    t,
                    "yev_rt_list_get",
                    vec![base_t, idx_t],
                    elem.clone(),
                ));
                // The element stays in the list; the reader
                // owns an independent deep copy (a shallow
                // copy double-freed heap fields on drop).
                let t = self.clone_owned(t, &elem, e.span);
                // Closure72-a: an owned list temporary
                // (`[make(1)][0]`) is destroyed once the
                // element copy exists.
                self.drop_temp_receiver(base, base_t, &base_ty, None);
                (t, elem)
            }
            ExprKind::StructLit(name, fields) => {
                // Closure64-a: struct literal through an
                // alias lowers as the underlying type
                // (plain alias: its concrete instance;
                // generic alias: the underlying template,
                // inferred from fields/expected as usual).
                let alias_name_owned: Option<String> = self
                    .checker
                    .alias_expansion_cached(name)
                    .and_then(|expansion| match &expansion {
                        Type::Named(encoded) => Some(if self.checker.alias_is_generic(name) {
                            crate::checker::Checker::base_owner_name(encoded)
                        } else {
                            encoded.clone()
                        }),
                        _ => None,
                    });
                let name = alias_name_owned.as_ref().unwrap_or(name);
                if name == "$variadic" {
                    return match fields.first() {
                        Some((_, v, _)) => self.expr(v, expected),
                        None => {
                            let t = self.temp(Type::Unit);
                            self.emit(Inst::ConstInt(t, 0));
                            (t, Type::Unit)
                        }
                    };
                }
                let concrete = if self.checker.structs.contains_key(name) {
                    name.clone()
                } else if let Some(Type::Named(n)) = expected
                    .filter(|t| matches!(t, Type::Named(n) if n.starts_with(&format!("{name}$"))))
                {
                    n.clone()
                } else {
                    // Infer type arguments from field guesses
                    // (and an expected ancestor instance) before
                    // evaluating anything, so empty-list/None
                    // fields still get their concrete type.
                    let param_names: Vec<String> =
                        if let Some(tpl) = self.checker.struct_templates.get(name) {
                            tpl.type_params.clone()
                        } else if let Some(tpl) = self.checker.class_templates.get(name) {
                            tpl.type_params.iter().map(|(n, _)| n.clone()).collect()
                        } else {
                            Vec::new()
                        };
                    let mut subst: HashMap<String, Type> = HashMap::new();
                    // Current substitution may already pin the
                    // parameters (inside a generic function or
                    // a generic-class instance method).
                    for pname in &param_names {
                        if let Some(t) = self.subst.get(pname) {
                            if !crate::checker::type_contains_param(t) {
                                subst.insert(pname.clone(), t.clone());
                            }
                        }
                    }
                    if let Some(Type::Named(exp)) = expected {
                        if let Some((exp_base, exp_args)) = crate::checker::generic_instance(exp) {
                            let args: Vec<Type> =
                                param_names.iter().map(|n| Type::Param(n.clone())).collect();
                            if let Type::Named(param_instance) =
                                self.checker.instantiate_named(name, &args, e.span)
                            {
                                for anc in self.checker.class_chain(&param_instance) {
                                    if let Some(ai) = self.checker.classes.get(&anc) {
                                        if ai.template.as_deref() == Some(exp_base.as_str()) {
                                            for (pat, act) in
                                                ai.type_args.iter().zip(exp_args.iter())
                                            {
                                                crate::checker::Checker::unify(
                                                    pat, act, &mut subst,
                                                );
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                    let patterns: Vec<Option<Type>> =
                        if let Some(tpl) = self.checker.struct_templates.get(name).cloned() {
                            let saved = std::mem::replace(
                                &mut self.subst,
                                tpl.type_params
                                    .iter()
                                    .map(|n| (n.clone(), Type::Param(n.clone())))
                                    .collect(),
                            );
                            let pats = fields
                                .iter()
                                .map(|(fname, _, _)| {
                                    tpl.fields
                                        .iter()
                                        .find(|(n, _, _)| n == fname)
                                        .map(|(_, fty, _)| self.resolve(fty))
                                })
                                .collect();
                            self.subst = saved;
                            pats
                        } else {
                            let args: Vec<Type> =
                                param_names.iter().map(|n| Type::Param(n.clone())).collect();
                            let param_instance =
                                match self.checker.instantiate_named(name, &args, e.span) {
                                    Type::Named(n) => n,
                                    _ => name.clone(),
                                };
                            fields
                                .iter()
                                .map(|(fname, _, _)| {
                                    self.checker
                                        .lookup_field(&param_instance, fname)
                                        .map(|(_, f)| f.ty)
                                })
                                .collect()
                        };
                    for ((_, value, _), pattern) in fields.iter().zip(patterns.iter()) {
                        if let (Some(pattern), Some(actual)) = (pattern, self.guess_ty(value)) {
                            crate::checker::Checker::unify(pattern, &actual, &mut subst);
                        }
                    }
                    let arg_tys: Vec<Type> = param_names
                        .iter()
                        .map(|n| {
                            subst
                                .get(n)
                                .cloned()
                                .unwrap_or_else(|| self.subst.get(n).cloned().unwrap_or(Type::Int))
                        })
                        .collect();
                    match self.checker.instantiate_named(name, &arg_tys, e.span) {
                        Type::Named(n) => n,
                        _ => name.clone(),
                    }
                };
                self.ensure_instance(&Type::Named(concrete.clone()));
                let info = self
                    .checker
                    .structs
                    .get(&concrete)
                    .cloned()
                    .unwrap_or_else(|| panic!("struct literal `{concrete}` not instantiated"));
                let mut values: Vec<(usize, Temp)> = Vec::new();
                if self.checker.classes.contains_key(&concrete) {
                    // Class construction: initializers and field
                    // defaults evaluate in flattened root-to-leaf
                    // declaration order (base fields first), then
                    // the hidden `$vtable` class id is stored.
                    let class_id = self.checker.classes[&concrete].id;
                    for (idx, (fname, fty)) in info.fields.iter().enumerate() {
                        if fname == "$vtable" {
                            let vt = self.const_int(class_id);
                            values.push((idx, vt));
                            continue;
                        }
                        let fty = fty.clone();
                        if let Some((_, value, _)) = fields.iter().find(|(n, _, _)| n == fname) {
                            let value = value.clone();
                            let (vt, _) = self.expr(&value, Some(&fty));
                            values.push((idx, vt));
                        } else if let Some((local, _parent)) =
                            self.super_value.clone().filter(|(local, _)| {
                                *local != usize::MAX
                                    && self
                                        .checker
                                        .lookup_field(&concrete, fname)
                                        .map(|(declaring, _)| declaring != concrete)
                                        .unwrap_or(false)
                            })
                        {
                            // Inherited field supplied by
                            // `super(...)`: parent layout is a
                            // prefix, so the index aligns.
                            let super_t = self.temp(Type::Named(concrete.clone()));
                            self.emit(Inst::LoadLocal(super_t, local));
                            let vt = self.temp(fty.clone());
                            self.emit(Inst::FieldLoad(vt, super_t, idx, fty.clone()));
                            values.push((idx, vt));
                        } else if let Some(default) = self
                            .checker
                            .lookup_field(&concrete, fname)
                            .and_then(|(_, f)| f.default)
                        {
                            let (vt, _) = self.expr(&default, Some(&fty));
                            values.push((idx, vt));
                        }
                    }
                } else {
                    for (fname, value, _) in fields {
                        if let Some((idx, (_, fty))) = info
                            .fields
                            .iter()
                            .enumerate()
                            .find(|(_, (n, _))| n == fname)
                        {
                            let fty = fty.clone();
                            let (vt, _) = self.expr(value, Some(&fty));
                            values.push((idx, vt));
                        }
                    }
                }
                // A lazy cache field omitted from the literal
                // starts as an empty list (uncomputed).
                for (idx, (fname, fty)) in info.fields.iter().enumerate() {
                    if fname.starts_with("$lazy$") && !values.iter().any(|(i, _)| *i == idx) {
                        let vt = self.temp(fty.clone());
                        self.emit(Inst::RtCall(vt, "yev_rt_list_new", vec![], fty.clone()));
                        values.push((idx, vt));
                    }
                }
                let box_t = self.temp(Type::Named(concrete.clone()));
                self.emit(Inst::AllocBox(box_t, info.fields.len().max(1)));
                for (idx, vt) in values {
                    self.emit(Inst::FieldStore(box_t, idx, vt));
                }
                (box_t, Type::Named(concrete))
            }
            ExprKind::ListLit(elems) => {
                let expected_array = match expected {
                    Some(Type::Array(t, n)) => Some(((**t).clone(), *n)),
                    _ => None,
                };
                let expected_elem = match expected {
                    Some(Type::List(t)) => Some((**t).clone()),
                    Some(Type::Array(t, _)) => Some((**t).clone()),
                    _ => None,
                };
                let list_t = self.temp(Type::List(Box::new(
                    expected_elem.clone().unwrap_or(Type::Int),
                )));
                self.emit(Inst::RtCall(
                    list_t,
                    "yev_rt_list_new",
                    vec![],
                    Type::List(Box::new(expected_elem.clone().unwrap_or(Type::Int))),
                ));
                // Element type comes from the expected type, or
                // the least upper bound of the elements (so
                // `[Dog, Cat]` is a `List<Animal>`), or the first
                // element's actual type.
                let mut elem_ty = expected_elem
                    .or_else(|| {
                        if elems.iter().any(|e| self.checker.expr_needs_hint(e)) {
                            self.sibling_merged_ty(elems.iter())
                        } else {
                            None
                        }
                    })
                    .or_else(|| {
                        let mut acc: Option<Type> = None;
                        for elem in elems {
                            if let Some(t) = self.guess_ty(elem) {
                                acc = Some(match acc {
                                    None => t,
                                    Some(prev) => self.checker.lub_type(&prev, &t).unwrap_or(prev),
                                });
                            }
                        }
                        acc
                    });
                for elem in elems {
                    let (vt, vty) = self.expr(elem, elem_ty.as_ref());
                    if elem_ty.is_none() {
                        elem_ty = Some(vty);
                    }
                    let t = self.temp(Type::Unit);
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_list_push",
                        vec![list_t, vt],
                        Type::Unit,
                    ));
                }
                let elem_ty = elem_ty.unwrap_or(Type::Int);
                let list_ty = match expected_array {
                    Some((_, n)) => Type::Array(Box::new(elem_ty), n),
                    None => Type::List(Box::new(elem_ty)),
                };
                self.temp_types.insert(list_t, list_ty.clone());
                (list_t, list_ty)
            }
            ExprKind::TupleLit(elems) => {
                let expected_ts = match expected {
                    Some(Type::Tuple(ts)) => Some(ts.clone()),
                    _ => None,
                };
                let mut ts = Vec::new();
                let mut temps = Vec::new();
                for (i, elem) in elems.iter().enumerate() {
                    let exp = expected_ts.as_ref().and_then(|v| v.get(i));
                    let (vt, vty) = self.expr(elem, exp);
                    ts.push(vty);
                    temps.push(vt);
                }
                let ty = Type::Tuple(ts);
                let box_t = self.temp(ty.clone());
                self.emit(Inst::AllocBox(box_t, temps.len().max(1)));
                for (i, vt) in temps.into_iter().enumerate() {
                    self.emit(Inst::FieldStore(box_t, i, vt));
                }
                (box_t, ty)
            }
            ExprKind::Try(inner) => {
                let inner_expected = match &self.ret_ty {
                    Type::Option(_) | Type::Result(_, _) => Some(self.ret_ty.clone()),
                    _ => None,
                };
                let (scrut_t, scrut_ty) = self.expr(inner, inner_expected.as_ref());
                let (value_ty, err_tag) = match &scrut_ty {
                    Type::Option(v) => ((**v).clone(), 0i64),
                    Type::Result(v, _) => ((**v).clone(), 1i64),
                    _ => (Type::Error, 0),
                };
                let tag = self.temp(Type::Int);
                self.emit(Inst::FieldLoad(tag, scrut_t, 0, Type::Int));
                let want = self.temp(Type::Int);
                self.emit(Inst::ConstInt(want, err_tag));
                let is_err = self.temp(Type::Bool);
                self.emit(Inst::Bin(is_err, BinOp::Eq, tag, want, Type::Int));
                let err_l = self.label("try_err");
                let ok_l = self.label("try_ok");
                self.emit(Inst::BrCond(is_err, err_l.clone(), ok_l.clone()));
                self.emit(Inst::Label(err_l));
                // rebuild the error value in the function's return type
                let ret_ty = self.ret_ty.clone();
                let box_t = self.temp(ret_ty.clone());
                self.emit(Inst::AllocBox(box_t, 2));
                let tag2 = self.temp(Type::Int);
                self.emit(Inst::ConstInt(tag2, err_tag));
                self.emit(Inst::FieldStore(box_t, 0, tag2));
                if matches!(scrut_ty, Type::Result(_, _)) {
                    let payload = self.temp(Type::Int);
                    self.emit(Inst::FieldLoad(payload, scrut_t, 1, Type::Int));
                    self.emit(Inst::FieldStore(box_t, 1, payload));
                }
                self.run_all_defers();
                self.close_gen_loops(|_| true);
                self.drop_all_scopes(None);
                self.emit(Inst::Ret(Some(box_t), ret_ty));
                self.emit(Inst::Label(ok_l));
                let t = self.temp(value_ty.clone());
                self.emit(Inst::FieldLoad(t, scrut_t, 1, value_ty.clone()));
                (t, value_ty)
            }
            ExprKind::If(cond, then, els) => {
                let result_id = self.new_local(Type::Int);
                let zero = self.temp(Type::Int);
                self.emit(Inst::ConstInt(zero, 0));
                self.emit(Inst::StoreLocal(result_id, zero));
                let (c, _) = self.expr(cond, Some(&Type::Bool));
                // Closure30-b: with no expected type, a
                // `dyn` least upper bound of the branches
                // is the expected type for both, so a
                // `dyn B` branch upcasts before storing.
                let lub_expected = match expected {
                    Some(_) => None,
                    None => {
                        let guesses = [self.guess_block_ty(then), self.guess_block_ty(els)];
                        self.dyn_lub_expected(&guesses)
                    }
                };
                // Closure58-a: mirror the checker's sibling
                // inference — a branch that needs a hint
                // (`Option::None`, `[]`) lowers against the
                // sibling branch's guessed type, or the
                // result slot is typed from the hint-needing
                // branch's default and a String payload
                // prints as a pointer integer.
                let sibling_expected = if expected.is_none()
                    && (self.checker.block_needs_hint(then) || self.checker.block_needs_hint(els))
                {
                    self.sibling_merged_ty(
                        [then.tail.as_deref(), els.tail.as_deref()]
                            .into_iter()
                            .flatten(),
                    )
                } else {
                    None
                };
                let branch_expected = expected.cloned().or(lub_expected).or(sibling_expected);
                let then_l = self.label("if_then");
                let else_l = self.label("if_else");
                let end_l = self.label("if_end");
                self.emit(Inst::BrCond(c, then_l.clone(), else_l.clone()));
                let before = self.snapshot_moved();
                self.emit(Inst::Label(then_l));
                let (then_t, then_ty) = self.block_with_ty(then, branch_expected.as_ref());
                if let Some(t) = then_t {
                    self.emit(Inst::StoreLocal(result_id, t));
                }
                let after_then = self.snapshot_moved();
                self.emit(Inst::Br(end_l.clone()));
                self.restore_moved(&before);
                self.emit(Inst::Label(else_l));
                // Without an expected type, the then-branch's actual
                // type is the result type (unless it diverges).
                let else_expected = match &branch_expected {
                    Some(t) => Some(t.clone()),
                    None if then_ty != Type::Never => Some(then_ty.clone()),
                    None => None,
                };
                let (else_t, else_ty) = self.block_with_ty(els, else_expected.as_ref());
                if let Some(t) = else_t {
                    self.emit(Inst::StoreLocal(result_id, t));
                }
                let after_else = self.snapshot_moved();
                self.merge_moved(&after_then, &after_else);
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(end_l));
                let result_ty = match expected {
                    Some(t) => t.clone(),
                    None if then_ty == Type::Never => else_ty,
                    None if else_ty == Type::Never => then_ty,
                    None => self.checker.lub_type(&then_ty, &else_ty).unwrap_or(then_ty),
                };
                self.locals[result_id] = result_ty.clone();
                let t = self.temp(result_ty.clone());
                self.emit(Inst::LoadLocal(t, result_id));
                (t, result_ty)
            }
            ExprKind::Match(scrutinee, arms) => self.match_expr(scrutinee, arms, expected),
            ExprKind::Block(block) => {
                let ty = expected.cloned().unwrap_or(Type::Unit);
                match self.block(block, expected) {
                    Some(t) => {
                        let got = self.temp_types.get(&t).cloned().unwrap_or(ty);
                        (t, got)
                    }
                    None => {
                        let t = self.temp(Type::Unit);
                        self.emit(Inst::ConstInt(t, 0));
                        (t, Type::Unit)
                    }
                }
            }
            ExprKind::SafeNav(..)
            | ExprKind::Coalesce(..)
            | ExprKind::Pipeline(..)
            | ExprKind::When(..)
            | ExprKind::IfLet(..)
            | ExprKind::Interp(_)
            | ExprKind::SpreadList(_) => panic!("formatter-only form reached YIR"),
        }
    }

    /// Best-effort type without emitting code, mirroring the
    /// checker's inference for generic struct/enum literals.
    fn guess_ty(&mut self, e: &Expr) -> Option<Type> {
        match &e.kind {
            ExprKind::Int(_) => Some(Type::Int),
            ExprKind::Float(_) => Some(Type::Float),
            ExprKind::Num(v) => Some(num_value_type(*v)),
            // Closure 26-a: associated constants guess
            // their type, so Int128::MAX == x dispatches
            // to the wide comparison, not pointer equality.
            ExprKind::Qualified(parts) if parts.len() == 2 => {
                associated_const(&parts[0], &parts[1]).map(|(ty, _)| ty)
            }
            ExprKind::Str(_) => Some(Type::Str),
            ExprKind::Bool(_) => Some(Type::Bool),
            ExprKind::Name(name) => self
                .lookup(name)
                .map(|v| v.ty)
                .or_else(|| self.checker.consts.get(name).cloned()),
            ExprKind::ListLit(items) => {
                let mut acc: Option<Type> = None;
                for item in items {
                    if let Some(t) = self.guess_ty(item) {
                        acc = Some(match acc {
                            None => t,
                            Some(prev) => self.checker.lub_type(&prev, &t).unwrap_or(prev),
                        });
                    }
                }
                acc.map(|t| Type::List(Box::new(t)))
            }
            ExprKind::TupleLit(items) => {
                let mut ts = Vec::new();
                for i in items {
                    ts.push(self.guess_ty(i)?);
                }
                Some(Type::Tuple(ts))
            }
            ExprKind::StructLit(name, _) => {
                if self.checker.structs.contains_key(name) {
                    Some(Type::Named(name.clone()))
                } else if let Some(expansion) = self.checker.alias_expansion_cached(name) {
                    // Closure64-a: plain alias construction
                    // guesses its expansion.
                    if self.checker.alias_is_generic(name) {
                        None
                    } else {
                        Some(expansion)
                    }
                } else {
                    None
                }
            }
            ExprKind::Unary(op, inner) => match op {
                UnOp::Ref => self
                    .guess_ty(inner)
                    .map(|t| Type::Ref(false, Box::new(t.deref_ty()))),
                UnOp::RefMut => self
                    .guess_ty(inner)
                    .map(|t| Type::Ref(true, Box::new(t.deref_ty()))),
                UnOp::Neg => self.guess_ty(inner).map(|t| t.deref_ty()),
                UnOp::Not => Some(Type::Bool),
                UnOp::BitNot => self.guess_ty(inner).map(|t| t.deref_ty()),
            },
            ExprKind::Binary(op, lhs, _) => match op {
                BinOp::And
                | BinOp::Or
                | BinOp::Eq
                | BinOp::NotEq
                | BinOp::Lt
                | BinOp::Le
                | BinOp::Gt
                | BinOp::Ge => Some(Type::Bool),
                _ => self.guess_ty(lhs).map(|t| t.deref_ty()),
            },
            ExprKind::If(_, then, els) => self
                .guess_block_ty(then)
                .filter(|t| *t != Type::Never)
                .or_else(|| self.guess_block_ty(els)),
            ExprKind::Match(_, arms) => arms.iter().find_map(|arm| match &arm.body {
                ArmBody::Expr(e) => self.guess_ty(e).filter(|t| *t != Type::Never),
                ArmBody::Block(b) => self.guess_block_ty(b).filter(|t| *t != Type::Never),
            }),
            ExprKind::Block(b) => self.guess_block_ty(b),
            ExprKind::Try(inner) => match self.guess_ty(inner)? {
                Type::Option(t) => Some(*t),
                Type::Result(t, _) => Some(*t),
                _ => None,
            },
            ExprKind::Await(inner) => match self.guess_ty(inner)? {
                Type::Named(name) => {
                    crate::checker::Checker::task_elem(&name).or(Some(Type::Named(name)))
                }
                other => Some(other),
            },
            ExprKind::Field(base, field) => {
                let bt = self.guess_ty(base)?.deref_ty();
                self.checker.readable_field_type(&bt, field)
            }
            ExprKind::Index(base, idx) => match self.guess_ty(base)?.deref_ty() {
                Type::List(elem) | Type::Array(elem, _) => Some(*elem),
                // Closure19-e: user-type index read guesses
                // the `get` return type.
                Type::Named(owner) => {
                    let idx_guess = self.guess_ty(idx);
                    self.checker
                        .method_sig_for_args(&owner, "get", &[idx_guess])
                }
                .map(|(decl, sig, _)| (decl, sig))
                .filter(|(_, sig)| sig.params.len() == 2 && !sig.is_async)
                .map(|(_, sig)| sig.ret),
                // Closure20-e: dyn index read guesses
                // the trait `get` return type.
                Type::Dyn(trait_name, _dyn_binds) => self
                    .checker
                    .dyn_operator_sig(&trait_name, &_dyn_binds, "get")
                    .filter(|sig| sig.params.len() == 2 && !sig.is_async)
                    .map(|sig| sig.ret),
                _ => None,
            },
            ExprKind::Call(callee, args) => match &callee.kind {
                ExprKind::Qualified(parts) if parts.len() == 2 => {
                    match (parts[0].as_str(), parts[1].as_str()) {
                        ("Option", "Some") => self
                            .guess_ty(args.first()?)
                            .map(|t| Type::Option(Box::new(t))),
                        _ => {
                            if self.checker.enums.contains_key(&parts[0]) {
                                Some(Type::Named(parts[0].clone()))
                            } else if let Some((key, _)) = self
                                .checker
                                .methods
                                .get(&(parts[0].clone(), parts[1].clone()))
                            {
                                self.checker.fns.get(key).map(|s| {
                                    if s.is_async {
                                        crate::checker::task_type_of(&s.ret)
                                    } else {
                                        s.ret.clone()
                                    }
                                })
                            } else {
                                None
                            }
                        }
                    }
                }
                ExprKind::Field(base, method) => {
                    let bt = self.guess_ty(base)?.deref_ty();
                    // Closure20-e: dyn method call
                    // guesses the trait return type.
                    if let Type::Dyn(trait_name, _dyn_binds) = &bt {
                        return self
                            .checker
                            .dyn_operator_sig(trait_name, _dyn_binds, method)
                            .map(|sig| sig.ret);
                    }
                    let owner = match &bt {
                        Type::Named(n) => n.clone(),
                        Type::Str => "String".to_string(),
                        Type::List(_) => "List".to_string(),
                        Type::Int => "Int".to_string(),
                        Type::Int8 => "Int8".to_string(),
                        Type::Int16 => "Int16".to_string(),
                        Type::Int32 => "Int32".to_string(),
                        Type::Byte => "Byte".to_string(),
                        Type::UInt16 => "UInt16".to_string(),
                        Type::UInt32 => "UInt32".to_string(),
                        Type::UInt64 => "UInt64".to_string(),
                        // Closure50-a: wide owners were missing,
                        // so guess_ty returned None for a numeric
                        // method on Int128/UInt128/Float16 and a
                        // surrounding binary operator fell through
                        // to a scalar pointer comparison
                        // (`a.wrapping_add(0i128) == a` was false).
                        Type::Int128 => "Int128".to_string(),
                        Type::UInt128 => "UInt128".to_string(),
                        Type::Float => "Float".to_string(),
                        Type::Float16 => "Float16".to_string(),
                        Type::Float32 => "Float32".to_string(),
                        Type::Char => "Char".to_string(),
                        Type::Bool => "Bool".to_string(),
                        Type::Option(_) => "Option".to_string(),
                        Type::Result(_, _) => "Result".to_string(),
                        Type::Tuple(_) => "Tuple".to_string(),
                        _ => return None,
                    };
                    let base_owner = crate::checker::Checker::base_owner_name(&owner);
                    for candidate in [&owner, &base_owner] {
                        if let Some((key, _)) = self
                            .checker
                            .methods
                            .get(&(candidate.clone(), method.clone()))
                        {
                            if let Some(sig) = self.checker.fns.get(key) {
                                return Some(if sig.is_async {
                                    crate::checker::task_type_of(&sig.ret)
                                } else {
                                    sig.ret.clone()
                                });
                            }
                        }
                    }
                    match (&bt, method.as_str()) {
                        (Type::Named(name), "join") if name.starts_with("Task$") => {
                            crate::checker::generic_instance(name)
                                .and_then(|(_, tys)| tys.into_iter().next())
                        }
                        (Type::Named(name), "is_done") if name.starts_with("Task$") => {
                            Some(Type::Bool)
                        }
                        (Type::Named(name), "send") | (Type::Named(name), "try_send")
                            if name.starts_with("Channel$") =>
                        {
                            crate::checker::Checker::channel_elem(name)
                                .map(|elem| Type::Result(Box::new(Type::Unit), Box::new(elem)))
                        }
                        (Type::Named(name), "recv") | (Type::Named(name), "try_recv")
                            if name.starts_with("Channel$") =>
                        {
                            crate::checker::Checker::channel_elem(name)
                                .map(|elem| Type::Option(Box::new(elem)))
                        }
                        (Type::Named(name), "close") | (Type::Named(name), "is_closed")
                            if name.starts_with("Channel$") =>
                        {
                            Some(Type::Bool)
                        }
                        (Type::Named(name), "len") | (Type::Named(name), "capacity")
                            if name.starts_with("Channel$") =>
                        {
                            Some(Type::Int)
                        }
                        (Type::Named(name), "recv_cancellable") if name.starts_with("Channel$") => {
                            crate::checker::Checker::channel_elem(name)
                                .map(|elem| Type::Option(Box::new(elem)))
                        }
                        (Type::Named(name), "send_cancellable") if name.starts_with("Channel$") => {
                            crate::checker::Checker::channel_elem(name)
                                .map(|elem| Type::Result(Box::new(Type::Unit), Box::new(elem)))
                        }
                        (Type::Named(name), "next") if name.starts_with("Generator$") => {
                            crate::checker::Checker::generator_elem(name)
                                .map(|elem| Type::Option(Box::new(elem)))
                        }
                        (Type::Named(name), "take") | (Type::Named(name), "collect")
                            if name.starts_with("Generator$") =>
                        {
                            crate::checker::Checker::generator_elem(name)
                                .map(|elem| Type::List(Box::new(elem)))
                        }
                        (Type::Named(name), "close") | (Type::Named(name), "is_closed")
                            if name.starts_with("Generator$") =>
                        {
                            Some(Type::Bool)
                        }
                        (Type::Named(name), "cancel") | (Type::Named(name), "is_cancelled")
                            if name == "CancelToken" =>
                        {
                            Some(Type::Bool)
                        }
                        (Type::List(elem), "pop")
                        | (Type::List(elem), "get")
                        | (Type::List(elem), "remove") => Some(Type::Option(elem.clone())),
                        (Type::List(_), "len") | (Type::Str, "len") => Some(Type::Int),
                        // Closure69-c char API return types.
                        (Type::Str, "byte_len") | (Type::Str, "char_count") => Some(Type::Int),
                        (Type::Str, "is_valid_utf8") => Some(Type::Bool),
                        (Type::Str, "char_at")
                        | (Type::Str, "first_char")
                        | (Type::Str, "last_char") => Some(Type::Option(Box::new(Type::Char))),
                        (Type::Str, "chars") => Some(Type::List(Box::new(Type::Char))),
                        (Type::Str, _) => Some(Type::Str),
                        (other, _) => num_method(method).and_then(|m| num_method_ret(other, m)),
                    }
                }
                ExprKind::Name(name) => {
                    if let Some(v) = self.lookup(name) {
                        if let Type::Fn(is_async, _, ret) = v.ty {
                            return Some(if is_async {
                                crate::checker::task_type_of(&ret)
                            } else {
                                *ret
                            });
                        }
                    }
                    match name.as_str() {
                        "to_string" | "debug_render" | "input" | "arg" | "char_string"
                        | "byte_string" | "tcp_recv" | "os_random" | "udp_recv"
                        | "udp_recv_from" | "udp_peer_host" | "net_resolve" | "net_parse_ip"
                        | "net_error_string" | "net_hostname" | "tcp_peer_host"
                        | "tcp_local_host" | "tcp_recv_n" | "udp_local_host" | "udp_peek" => {
                            Some(Type::Str)
                        }
                        "udp_connect"
                        | "udp_send"
                        | "udp_send_to"
                        | "udp_close"
                        | "tcp_set_timeout"
                        | "udp_set_timeout"
                        | "rename_file"
                        | "fsync_file"
                        | "fsync_dir"
                        | "file_unlock"
                        | "tcp_shutdown"
                        | "tcp_set_read_timeout"
                        | "tcp_set_write_timeout"
                        | "udp_set_read_timeout"
                        | "udp_set_write_timeout"
                        | "tcp_set_nodelay"
                        | "tcp_set_keepalive"
                        | "tcp_set_keepalive_params"
                        | "udp_disconnect"
                        | "udp_set_broadcast"
                        | "udp_set_ttl"
                        | "udp_set_ecn"
                        | "udp_set_recv_ecn"
                        | "udp_set_multicast_ttl"
                        | "udp_set_multicast_loop"
                        | "udp_join_multicast"
                        | "udp_leave_multicast"
                        | "sock_set_recv_buffer"
                        | "sock_set_send_buffer"
                        | "sock_set_reuseaddr"
                        | "is_dir"
                        | "is_symlink"
                        | "make_dir"
                        | "remove_dir" => Some(Type::Bool),
                        "udp_bind"
                        | "udp_peer_port"
                        | "udp_local_port"
                        | "file_try_lock"
                        | "net_last_error"
                        | "tcp_connect_timeout"
                        | "tcp_listen_addr"
                        | "tcp_listen6"
                        | "tcp_accept_timeout"
                        | "tcp_peer_port"
                        | "tcp_local_port"
                        | "tcp_get_nodelay"
                        | "tcp_get_keepalive"
                        | "udp_bind_addr"
                        | "udp_bind6"
                        | "udp_bind_reuse_addr"
                        | "udp_get_broadcast"
                        | "udp_get_ttl"
                        | "sock_get_recv_buffer"
                        | "sock_get_send_buffer"
                        | "sock_get_reuseaddr" => Some(Type::Int),
                        "print" | "println" | "eprint" | "eprintln" | "sleep_ms" => {
                            Some(Type::Unit)
                        }
                        "panic" | "exit" => Some(Type::Never),
                        "read_file" => Some(Type::Result(Box::new(Type::Str), Box::new(Type::Str))),
                        "list_dir" => Some(Type::Result(
                            Box::new(Type::List(Box::new(Type::Str))),
                            Box::new(Type::Str),
                        )),
                        "env" => Some(Type::Option(Box::new(Type::Str))),
                        "toFloat" | "float_from_bits" => Some(Type::Float),
                        "float_bits" => Some(Type::Int),
                        "toInt8" => Some(Type::Int8),
                        "toInt16" => Some(Type::Int16),
                        "toInt32" => Some(Type::Int32),
                        "toByte" => Some(Type::Byte),
                        "toUInt16" => Some(Type::UInt16),
                        "toUInt32" => Some(Type::UInt32),
                        "toUInt64" => Some(Type::UInt64),
                        "toFloat32" => Some(Type::Float32),
                        // Closure 26-a: wide conversions were
                        // missing here, so `toInt128(7) + 1i128`
                        // fell through to a checked pointer add
                        // and the assembler rejected the
                        // Int128::MAX comparison it emitted.
                        "toInt128" => Some(Type::Int128),
                        "toUInt128" => Some(Type::UInt128),
                        "toFloat16" => Some(Type::Float16),
                        "toChar" => Some(Type::Char),
                        "cancel_token" => Some(Type::Named("CancelToken".to_string())),
                        "__yev_recover_new" | "__yev_recover_arm" => Some(Type::Int),
                        "__yev_recover_kill" => Some(Type::Bool),
                        "__yev_recover_message" => Some(Type::Str),
                        "__yev_recover_disarm"
                        | "__yev_recover_set_reply"
                        | "__yev_recover_close_reply" => Some(Type::Unit),
                        "sleep_cancellable" => Some(Type::Bool),
                        _ if crate::checker::io_builtin(name).is_some() => {
                            crate::checker::io_builtin(name)
                                .map(|(_, ret, _)| crate::checker::net12_ret_type(ret))
                        }
                        _ => self.checker.fns.get(name).map(|s| {
                            if s.is_async {
                                crate::checker::task_type_of(&s.ret)
                            } else {
                                s.ret.clone()
                            }
                        }),
                    }
                }
                _ => None,
            },
            _ => None,
        }
    }

    fn guess_block_ty(&mut self, b: &Block) -> Option<Type> {
        match &b.tail {
            Some(tail) => self.guess_ty(tail),
            None => Some(Type::Unit),
        }
    }

    /// Closure59-a: mirror of the checker's partial guess
    /// (with YIR locals): `Result::Ok(1)` guesses
    /// `Result<Int, Error>`, so siblings that each fix part
    /// of the type merge to the complete type both lower
    /// against.
    fn partial_guess_ty(&mut self, e: &Expr) -> Option<Type> {
        if let Some(t) = self.guess_ty(e) {
            if crate::checker::Checker::type_is_complete(&t) {
                return Some(t);
            }
        }
        match &e.kind {
            ExprKind::Qualified(parts) if parts.len() == 2 => {
                if parts[0] == "Option" && parts[1] == "None" {
                    return Some(Type::Option(Box::new(Type::Error)));
                }
                self.partial_generic_ctor_ty(&parts[0], &parts[1], &[])
            }
            ExprKind::Call(callee, args) => match &callee.kind {
                ExprKind::Qualified(parts) if parts.len() == 2 => {
                    match (parts[0].as_str(), parts[1].as_str()) {
                        ("Option", "Some") => Some(Type::Option(Box::new(
                            self.partial_guess_ty(args.first()?)?,
                        ))),
                        ("Result", "Ok") => Some(Type::Result(
                            Box::new(self.partial_guess_ty(args.first()?)?),
                            Box::new(Type::Error),
                        )),
                        ("Result", "Err") => Some(Type::Result(
                            Box::new(Type::Error),
                            Box::new(self.partial_guess_ty(args.first()?)?),
                        )),
                        _ => self.partial_generic_ctor_ty(&parts[0], &parts[1], args),
                    }
                }
                _ => None,
            },
            ExprKind::ListLit(elems) => {
                if elems.is_empty() {
                    return Some(Type::List(Box::new(Type::Error)));
                }
                let mut acc: Option<Type> = None;
                for elem in elems {
                    if let Some(partial) = self.partial_guess_ty(elem) {
                        acc = Some(match acc {
                            None => partial,
                            Some(prev) => crate::checker::Checker::merge_partial(&prev, &partial)?,
                        });
                    }
                }
                acc.map(|t| Type::List(Box::new(t)))
            }
            ExprKind::TupleLit(elems) => {
                let mut ts = Vec::new();
                for elem in elems {
                    ts.push(self.partial_guess_ty(elem)?);
                }
                Some(Type::Tuple(ts))
            }
            ExprKind::If(_, then, els) => {
                let a = then.tail.as_deref().and_then(|e| self.partial_guess_ty(e));
                let b = els.tail.as_deref().and_then(|e| self.partial_guess_ty(e));
                match (a, b) {
                    (Some(a), Some(b)) => crate::checker::Checker::merge_partial(&a, &b),
                    (a, b) => a.or(b),
                }
            }
            ExprKind::Match(_, arms) | ExprKind::When(_, arms) => {
                let mut acc: Option<Type> = None;
                for arm in arms {
                    let partial = match &arm.body {
                        ArmBody::Expr(e) => self.partial_guess_ty(e),
                        ArmBody::Block(b) => {
                            b.tail.as_deref().and_then(|e| self.partial_guess_ty(e))
                        }
                    };
                    if let Some(partial) = partial {
                        acc = Some(match acc {
                            None => partial,
                            Some(prev) => crate::checker::Checker::merge_partial(&prev, &partial)?,
                        });
                    }
                }
                acc
            }
            ExprKind::Block(b) => b.tail.as_deref().and_then(|e| self.partial_guess_ty(e)),
            _ => self.guess_ty(e),
        }
    }

    fn partial_generic_ctor_ty(
        &mut self,
        owner: &str,
        variant: &str,
        args: &[Expr],
    ) -> Option<Type> {
        let tpl = self.checker.enum_templates.get(owner)?.clone();
        let (_, payload, _) = tpl.variants.iter().find(|(n, _, _)| n == variant)?;
        let payload_tys: Vec<Type> = payload
            .iter()
            .map(|t| self.checker.resolve_type_clone_params(t, &tpl.type_params))
            .collect::<Option<Vec<_>>>()?;
        let mut subst: HashMap<String, Type> = HashMap::new();
        for (arg, pattern) in args.iter().zip(payload_tys.iter()) {
            if let Some(actual) = self.partial_guess_ty(arg) {
                crate::checker::Checker::unify(pattern, &actual, &mut subst);
            }
        }
        let arg_tys: Vec<Type> = tpl
            .type_params
            .iter()
            .map(|n| subst.get(n).cloned().unwrap_or(Type::Error))
            .collect();
        let encoded = format!(
            "{}${}",
            owner,
            arg_tys
                .iter()
                .map(crate::checker::type_code)
                .collect::<Vec<_>>()
                .join("$")
        );
        crate::checker::register_generic_instance(&encoded, owner, &arg_tys);
        Some(Type::Named(encoded))
    }

    fn sibling_merged_ty<'b>(&mut self, exprs: impl Iterator<Item = &'b Expr>) -> Option<Type> {
        let mut acc: Option<Type> = None;
        for e in exprs {
            if let Some(partial) = self.partial_guess_ty(e) {
                acc = Some(match acc {
                    None => partial,
                    Some(prev) => crate::checker::Checker::merge_partial(&prev, &partial)?,
                });
            }
        }
        acc.filter(|t| crate::checker::Checker::type_is_complete(t) && *t != Type::Never)
    }

    /// A borrow is represented by the value itself: heap values by
    /// their pointer (so `&mut` mutation is visible to the owner),
    /// scalars by their bits (so `&Int` reads as the Int). There is
    /// no dereference-assignment syntax, so no address is needed.
    fn borrow_of(&mut self, inner: &Expr) -> (Temp, Type) {
        let (t, ty) = self.expr_borrowed(inner);
        (t, ty.deref_ty())
    }

    /// Structural equality of two temps of type `ty`
    /// (`==` on List/Array/Option/Result/Tuple and on
    /// containers of derive-Eq named types). Scalars and
    /// String keep their existing comparisons; a named
    /// type dispatches to its `eq` method.
    fn deep_eq(&mut self, lt: Temp, rt: Temp, ty: &Type) -> Temp {
        match ty.deref_ty() {
            Type::Str => {
                let t = self.temp(Type::Bool);
                self.emit(Inst::RtCall(
                    t,
                    "yev_rt_string_eq",
                    vec![lt, rt],
                    Type::Bool,
                ));
                t
            }
            Type::Int128 | Type::UInt128 => self.i128_binary(BinOp::Eq, lt, rt, ty.deref_ty()).0,
            Type::Float16 => self.f16_binary(BinOp::Eq, lt, rt).0,
            Type::List(elem) | Type::Array(elem, _) => {
                let elem = (*elem).clone();
                let list_ty = ty.deref_ty();
                let result_id = self.new_local(Type::Bool);
                let llen = self.temp(Type::Int);
                self.emit(Inst::RtCall(llen, "yev_rt_list_len", vec![lt], Type::Int));
                let rlen = self.temp(Type::Int);
                self.emit(Inst::RtCall(rlen, "yev_rt_list_len", vec![rt], Type::Int));
                let same_len = self.temp(Type::Bool);
                self.emit(Inst::Bin(same_len, BinOp::Eq, llen, rlen, Type::Int));
                self.emit(Inst::StoreLocal(result_id, same_len));
                let idx_id = self.new_local(Type::Int);
                let zero = self.const_int(0);
                self.emit(Inst::StoreLocal(idx_id, zero));
                let l_id = self.new_local(list_ty.clone());
                self.emit(Inst::StoreLocal(l_id, lt));
                let r_id = self.new_local(list_ty.clone());
                self.emit(Inst::StoreLocal(r_id, rt));
                let cond_l = self.label("deep_eq_cond");
                let body_l = self.label("deep_eq_body");
                let end_l = self.label("deep_eq_end");
                self.emit(Inst::Br(cond_l.clone()));
                self.emit(Inst::Label(cond_l.clone()));
                let ok = self.temp(Type::Bool);
                self.emit(Inst::LoadLocal(ok, result_id));
                let idx = self.temp(Type::Int);
                self.emit(Inst::LoadLocal(idx, idx_id));
                let l_now = self.temp(list_ty.clone());
                self.emit(Inst::LoadLocal(l_now, l_id));
                let len_now = self.temp(Type::Int);
                self.emit(Inst::RtCall(
                    len_now,
                    "yev_rt_list_len",
                    vec![l_now],
                    Type::Int,
                ));
                let in_range = self.temp(Type::Bool);
                self.emit(Inst::Bin(in_range, BinOp::Lt, idx, len_now, Type::Int));
                // Short-circuit: only enter the body when
                // still equal and in range.
                let check_l = self.label("deep_eq_check");
                self.emit(Inst::BrCond(ok, check_l.clone(), end_l.clone()));
                self.emit(Inst::Label(check_l));
                self.emit(Inst::BrCond(in_range, body_l.clone(), end_l.clone()));
                self.emit(Inst::Label(body_l));
                let idx = self.temp(Type::Int);
                self.emit(Inst::LoadLocal(idx, idx_id));
                let l_now = self.temp(list_ty.clone());
                self.emit(Inst::LoadLocal(l_now, l_id));
                let le = self.temp(elem.clone());
                self.emit(Inst::RtCall(
                    le,
                    "yev_rt_list_get",
                    vec![l_now, idx],
                    elem.clone(),
                ));
                let idx2 = self.temp(Type::Int);
                self.emit(Inst::LoadLocal(idx2, idx_id));
                let r_now = self.temp(list_ty.clone());
                self.emit(Inst::LoadLocal(r_now, r_id));
                let re = self.temp(elem.clone());
                self.emit(Inst::RtCall(
                    re,
                    "yev_rt_list_get",
                    vec![r_now, idx2],
                    elem.clone(),
                ));
                let eq = self.deep_eq(le, re, &elem);
                self.emit(Inst::StoreLocal(result_id, eq));
                let idx = self.temp(Type::Int);
                self.emit(Inst::LoadLocal(idx, idx_id));
                let one = self.const_int(1);
                let next = self.temp(Type::Int);
                self.emit(Inst::Bin(next, BinOp::Add, idx, one, Type::Int));
                self.emit(Inst::StoreLocal(idx_id, next));
                self.emit(Inst::Br(cond_l));
                self.emit(Inst::Label(end_l));
                let t = self.temp(Type::Bool);
                self.emit(Inst::LoadLocal(t, result_id));
                t
            }
            Type::Option(elem) => {
                let elem = (*elem).clone();
                self.tagged_eq(lt, rt, &[(1, elem)])
            }
            Type::Result(ok, err) => {
                let (ok, err) = ((*ok).clone(), (*err).clone());
                self.tagged_eq(lt, rt, &[(0, ok), (1, err)])
            }
            Type::Tuple(ts) => {
                let result_id = self.new_local(Type::Bool);
                let yes = self.const_bool(true);
                self.emit(Inst::StoreLocal(result_id, yes));
                for (i, elem) in ts.iter().enumerate() {
                    let le = self.temp(elem.clone());
                    self.emit(Inst::FieldLoad(le, lt, i, elem.clone()));
                    let re = self.temp(elem.clone());
                    self.emit(Inst::FieldLoad(re, rt, i, elem.clone()));
                    let eq = self.deep_eq(le, re, elem);
                    let cur = self.temp(Type::Bool);
                    self.emit(Inst::LoadLocal(cur, result_id));
                    let both = self.temp(Type::Bool);
                    self.emit(Inst::Bin(both, BinOp::BitAnd, cur, eq, Type::Bool));
                    self.emit(Inst::StoreLocal(result_id, both));
                }
                let t = self.temp(Type::Bool);
                self.emit(Inst::LoadLocal(t, result_id));
                t
            }
            Type::Named(owner) => {
                match self.method_call_temp(lt, &Type::Named(owner.clone()), "eq", vec![rt]) {
                    Some((t, _)) => t,
                    None => {
                        let t = self.temp(Type::Bool);
                        self.emit(Inst::Bin(t, BinOp::Eq, lt, rt, Type::Named(owner)));
                        t
                    }
                }
            }
            other => {
                let t = self.temp(Type::Bool);
                self.emit(Inst::Bin(t, BinOp::Eq, lt, rt, other));
                t
            }
        }
    }

    /// Equality of tagged boxes (Option/Result): tags
    /// must match, and the payload of the present variant
    /// must be structurally equal.
    fn tagged_eq(&mut self, lt: Temp, rt: Temp, variants: &[(i64, Type)]) -> Temp {
        let result_id = self.new_local(Type::Bool);
        let ltag = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(ltag, lt, 0, Type::Int));
        let rtag = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(rtag, rt, 0, Type::Int));
        let same = self.temp(Type::Bool);
        self.emit(Inst::Bin(same, BinOp::Eq, ltag, rtag, Type::Int));
        self.emit(Inst::StoreLocal(result_id, same));
        let end_l = self.label("tagged_eq_end");
        for (tag, elem) in variants {
            let ltag = self.temp(Type::Int);
            self.emit(Inst::FieldLoad(ltag, lt, 0, Type::Int));
            let want = self.const_int(*tag);
            let is_it = self.temp(Type::Bool);
            self.emit(Inst::Bin(is_it, BinOp::Eq, ltag, want, Type::Int));
            // Closure58-a: compare payloads only when the
            // tags are equal too. Entering the arm on the
            // left tag alone loaded the right payload of
            // a different variant (`Some("x") == None`
            // string-compared None's empty payload slot
            // and segfaulted; `Ok(..) == Err(..)` likewise).
            let both_tags = self.temp(Type::Bool);
            self.emit(Inst::Bin(both_tags, BinOp::BitAnd, same, is_it, Type::Bool));
            let arm_l = self.label("tagged_eq_arm");
            let next_l = self.label("tagged_eq_next");
            self.emit(Inst::BrCond(both_tags, arm_l.clone(), next_l.clone()));
            self.emit(Inst::Label(arm_l));
            let le = self.temp(elem.clone());
            self.emit(Inst::FieldLoad(le, lt, 1, elem.clone()));
            let re = self.temp(elem.clone());
            self.emit(Inst::FieldLoad(re, rt, 1, elem.clone()));
            let eq = self.deep_eq(le, re, elem);
            let cur = self.temp(Type::Bool);
            self.emit(Inst::LoadLocal(cur, result_id));
            let both = self.temp(Type::Bool);
            self.emit(Inst::Bin(both, BinOp::BitAnd, cur, eq, Type::Bool));
            self.emit(Inst::StoreLocal(result_id, both));
            self.emit(Inst::Br(end_l.clone()));
            self.emit(Inst::Label(next_l));
        }
        // Closure49-a: the last variant's `next` block
        // (tag matched no payload variant, e.g. `None`)
        // must branch to the end; without this the block
        // had no terminator and every Option/Result
        // `==`/`!=` failed YIR validation as an
        // internal error.
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(end_l));
        let t = self.temp(Type::Bool);
        self.emit(Inst::LoadLocal(t, result_id));
        t
    }

    /// Collect a compile-time string: a literal, or a `+` chain
    /// of literals. Folding these is not just an optimization:
    /// embedded data tables (the outline font in std/gfx.yev)
    /// are written as hundreds of concatenated literal chunks,
    /// and evaluating that chain at runtime copies the growing
    /// string on every `+` — quadratic, ~15 ms per glyph drawn,
    /// which made the first Android frame take seconds (black
    /// screen, closure37). A folded literal is static data.
    fn const_str_chain(expr: &Expr, out: &mut String) -> bool {
        match &expr.kind {
            ExprKind::Str(s) => {
                out.push_str(s);
                true
            }
            ExprKind::Binary(BinOp::Add, l, r) => {
                Self::const_str_chain(l, out) && Self::const_str_chain(r, out)
            }
            _ => false,
        }
    }

    fn binary(&mut self, op: BinOp, lhs: &Expr, rhs: &Expr) -> (Temp, Type) {
        if op == BinOp::Add {
            let mut folded = String::new();
            if Self::const_str_chain(lhs, &mut folded) && Self::const_str_chain(rhs, &mut folded) {
                let t = self.temp(Type::Str);
                self.emit(Inst::ConstStr(t, folded));
                return (t, Type::Str);
            }
        }
        if !matches!(op, BinOp::And | BinOp::Or) {
            if let Some(lty) = self.guess_ty(lhs).map(|t| t.deref_ty()) {
                if lty == Type::Int128 || lty == Type::UInt128 {
                    let (lt, _) = self.expr_borrowed(lhs);
                    let (rt, _) = self.expr_borrowed(rhs);
                    return self.i128_binary(op, lt, rt, lty);
                }
                if lty == Type::Float16 {
                    let (lt, _) = self.expr_borrowed(lhs);
                    let (rt, _) = self.expr_borrowed(rhs);
                    return self.f16_binary(op, lt, rt);
                }
            }
        }
        match op {
            BinOp::And | BinOp::Or => {
                let result_id = self.new_local(Type::Bool);
                let (lt, _) = self.expr(lhs, Some(&Type::Bool));
                self.emit(Inst::StoreLocal(result_id, lt));
                let rhs_l = self.label("logic_rhs");
                let end_l = self.label("logic_end");
                if op == BinOp::And {
                    self.emit(Inst::BrCond(lt, rhs_l.clone(), end_l.clone()));
                } else {
                    self.emit(Inst::BrCond(lt, end_l.clone(), rhs_l.clone()));
                }
                self.emit(Inst::Label(rhs_l));
                let (rt, _) = self.expr(rhs, Some(&Type::Bool));
                self.emit(Inst::StoreLocal(result_id, rt));
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(end_l));
                let t = self.temp(Type::Bool);
                self.emit(Inst::LoadLocal(t, result_id));
                (t, Type::Bool)
            }
            BinOp::Eq | BinOp::NotEq | BinOp::Lt | BinOp::Le | BinOp::Gt | BinOp::Ge => {
                // Closure58-a: mirror the checker's sibling
                // inference for equality (`e == Option::None`
                // with `e: Option<String>`): the hint-needing
                // side lowers against the sibling type and
                // deep equality compares that type, not the
                // hint-needing side's Int default (which
                // segfaulted on a String payload).
                let sibling = if matches!(op, BinOp::Eq | BinOp::NotEq)
                    && (self.checker.expr_needs_hint(lhs) || self.checker.expr_needs_hint(rhs))
                {
                    self.sibling_merged_ty([lhs, rhs].into_iter())
                        .map(|t| t.deref_ty())
                } else {
                    None
                };
                let lhs_hint = sibling.clone();
                let rhs_hint = sibling;
                let (lt, lty) = match &lhs_hint {
                    Some(hint) => self.expr(lhs, Some(hint)),
                    None => self.expr_borrowed(lhs),
                };
                let (rt, _) = match &rhs_hint {
                    Some(hint) => self.expr(rhs, Some(hint)),
                    None => self.expr_borrowed(rhs),
                };
                let operand_ty = lhs_hint
                    .clone()
                    .or(rhs_hint)
                    .unwrap_or_else(|| lty.deref_ty());
                if matches!(op, BinOp::Eq | BinOp::NotEq)
                    && matches!(
                        operand_ty,
                        Type::List(_)
                            | Type::Array(_, _)
                            | Type::Option(_)
                            | Type::Result(_, _)
                            | Type::Tuple(_)
                    )
                {
                    let eq = self.deep_eq(lt, rt, &operand_ty);
                    if op == BinOp::Eq {
                        (eq, Type::Bool)
                    } else {
                        let t = self.temp(Type::Bool);
                        self.emit(Inst::Not(t, eq));
                        (t, Type::Bool)
                    }
                } else if operand_ty == Type::Str
                    && matches!(op, BinOp::Lt | BinOp::Le | BinOp::Gt | BinOp::Ge)
                {
                    let cmp = self.temp(Type::Int);
                    self.emit(Inst::RtCall(
                        cmp,
                        "yev_rt_string_cmp",
                        vec![lt, rt],
                        Type::Int,
                    ));
                    let zero = self.temp(Type::Int);
                    self.emit(Inst::ConstInt(zero, 0));
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::Bin(t, op, cmp, zero, Type::Int));
                    (t, Type::Bool)
                } else if operand_ty == Type::Str && matches!(op, BinOp::Eq | BinOp::NotEq) {
                    let eq = self.temp(Type::Bool);
                    self.emit(Inst::RtCall(
                        eq,
                        "yev_rt_string_eq",
                        vec![lt, rt],
                        Type::Bool,
                    ));
                    if op == BinOp::Eq {
                        (eq, Type::Bool)
                    } else {
                        let t = self.temp(Type::Bool);
                        self.emit(Inst::Not(t, eq));
                        (t, Type::Bool)
                    }
                } else {
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::Bin(t, op, lt, rt, operand_ty));
                    (t, Type::Bool)
                }
            }
            _ => {
                let (lt, lty) = self.expr_borrowed(lhs);
                let operand_ty = lty.deref_ty();
                let (rt, _) = self.expr_borrowed(rhs);
                if operand_ty == Type::Str && op == BinOp::Add {
                    let t = self.temp(Type::Str);
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_string_concat",
                        vec![lt, rt],
                        Type::Str,
                    ));
                    return (t, Type::Str);
                }
                let t = self.temp(operand_ty.clone());
                self.emit(Inst::Bin(t, op, lt, rt, operand_ty.clone()));
                (t, operand_ty)
            }
        }
    }

    /// Lower a method of a generic type for one concrete owner
    /// (`impl Box` used as `Box<Int>`), once. Returns the concrete
    /// function key and signature.
    fn ensure_method_lowered(
        &mut self,
        decl_owner: &str,
        method: &str,
        concrete_owner: &str,
    ) -> Option<(String, crate::checker::FnSig)> {
        let (decl_key, _) = self
            .checker
            .methods
            .get(&(decl_owner.to_string(), method.to_string()))
            .cloned()?;
        self.ensure_method_lowered_key(decl_owner, method, &decl_key, concrete_owner)
    }

    /// `ensure_method_lowered` for one specific overload key.
    fn ensure_method_lowered_key(
        &mut self,
        decl_owner: &str,
        method: &str,
        decl_key: &str,
        concrete_owner: &str,
    ) -> Option<(String, crate::checker::FnSig)> {
        let raw_sig = self.checker.fns.get(decl_key).cloned()?;
        if decl_owner == concrete_owner
            && !crate::checker::type_contains_param(&raw_sig.ret)
            && !raw_sig
                .params
                .iter()
                .any(crate::checker::type_contains_param)
        {
            return Some((decl_key.to_string(), raw_sig));
        }
        // Concrete instance key keeps the overload suffix.
        let suffix = decl_key
            .strip_prefix(&format!("{decl_owner}${method}"))
            .unwrap_or("")
            .to_string();
        let concrete_key = format!("{concrete_owner}${method}{suffix}");
        if let Some(sig) = self.checker.fns.get(&concrete_key).cloned() {
            if !crate::checker::type_contains_param(&sig.ret)
                && !sig.params.iter().any(crate::checker::type_contains_param)
            {
                return Some((concrete_key, sig));
            }
        }
        let decl = self
            .checker
            .method_decl_by_key
            .get(decl_key)
            .cloned()
            .or_else(|| {
                self.checker
                    .method_decls
                    .get(&(decl_owner.to_string(), method.to_string()))
                    .cloned()
            })?;
        let arg_tys = crate::checker::generic_instance(concrete_owner)
            .map(|(_, tys)| tys)
            .unwrap_or_default();
        let subst: HashMap<String, Type> = self
            .checker
            .impl_type_params_pub(decl_owner)
            .into_iter()
            .zip(arg_tys)
            .collect();
        let sig = crate::checker::FnSig {
            params: raw_sig
                .params
                .iter()
                .map(|t| crate::checker::subst_type(t, &subst))
                .collect(),
            ret: crate::checker::subst_type(&raw_sig.ret, &subst),
            is_async: raw_sig.is_async,
        };
        // Register before lowering so recursive calls find the sig.
        self.checker.fns.insert(concrete_key.clone(), sig.clone());
        let decl_has_self = self
            .checker
            .method_key_has_self
            .get(decl_key)
            .copied()
            .unwrap_or(false);
        self.checker
            .method_key_has_self
            .entry(concrete_key.clone())
            .or_insert(decl_has_self);
        let const_exprs = self.const_exprs.clone();
        let (lifted_fn, nested) = lower_fn(
            &decl,
            &concrete_key,
            Some(concrete_owner.to_string()),
            self.checker,
            &const_exprs,
            subst,
            Vec::new(),
        );
        self.lifted.push(lifted_fn);
        self.lifted.extend(nested);
        Some((concrete_key, sig))
    }

    fn qualified(
        &mut self,
        span: Span,
        parts: &[String],
        args: &[Expr],
        expected: Option<&Type>,
        as_value: bool,
    ) -> (Temp, Type) {
        // `super::make(...)` is the parent class's associated
        // function.
        let super_parts;
        let parts = if parts[0] == "super" && parts.len() == 2 {
            let parent = self
                .self_type
                .as_ref()
                .and_then(|owner| self.checker.classes.get(owner))
                .and_then(|info| info.parent.clone())
                .unwrap_or_else(|| parts[0].clone());
            super_parts = vec![parent, parts[1].clone()];
            &super_parts
        } else {
            parts
        };
        // `T::assoc(...)` inside a generic function: the
        // substitution map holds T's concrete type. It may be a
        // named type (`P`, `Box$Int`), a builtin scalar
        // (`Int`, `String`, `Bool`, ...), or a builtin generic
        // (`List<Int>`, `Option<Int>`): every one has an owner
        // name for method lookup, and the builtin generics also
        // record their encoded concrete owner so the method is
        // lowered for the right element type. (Previously only
        // `Named` was substituted, so `default::<Int>()` fell
        // through to the enum path and panicked the compiler.)
        let subst_parts;
        let parts = match self.subst.get(&parts[0]).cloned() {
            Some(ty) if parts.len() == 2 => {
                let owner = match &ty {
                    Type::Named(concrete) => concrete.clone(),
                    other => crate::checker::Checker::type_owner_name(other)
                        .unwrap_or_else(|| parts[0].clone()),
                };
                // Record this instantiation's concrete owner at
                // the call span, replacing any earlier
                // monomorphisation of the same generic body:
                // `default::<List<Int>>()` followed by
                // `default::<Bool>()` must not reuse the
                // `List$Int` owner for the Bool call.
                let concrete =
                    crate::checker::builtin_concrete_owner(&ty).unwrap_or_else(|| owner.clone());
                self.checker
                    .assoc_instantiations
                    .insert((span.line, span.col), concrete);
                subst_parts = vec![owner, parts[1].clone()];
                &subst_parts
            }
            _ => parts,
        };
        // Closure64-a: qualified construction through an
        // alias lowers as the underlying owner; a plain
        // alias pins the expected type for variant
        // construction (`Maybe::None`, `E2::A(3)`), as in
        // the checker.
        let mut alias_expected_owned: Option<Type> = None;
        let alias_parts;
        let parts = if parts.len() == 2 {
            match self.checker.alias_expansion_cached(&parts[0]) {
                Some(expansion) => match crate::checker::Checker::alias_owner_name(&expansion) {
                    Some(owner_name) if owner_name != parts[0] => {
                        if !self.checker.alias_is_generic(&parts[0]) {
                            let is_variant = match &expansion {
                                Type::Option(_) | Type::Result(..) => true,
                                Type::Named(encoded) => {
                                    self.checker.enums.get(encoded).is_some_and(|e| {
                                        e.variants.iter().any(|(n, _)| n == &parts[1])
                                    })
                                }
                                _ => false,
                            };
                            if is_variant && !matches!(expected, Some(Type::Fn(..))) {
                                alias_expected_owned = Some(expansion);
                            }
                        }
                        alias_parts = vec![owner_name, parts[1].clone()];
                        &alias_parts
                    }
                    _ => parts,
                },
                None => parts,
            }
        } else {
            parts
        };
        let expected = alias_expected_owned.as_ref().or(expected);
        let (owner, variant) = (&parts[0], &parts[1]);
        if args.is_empty() {
            if let Some((o, f, ty, _)) = self
                .checker
                .static_fields
                .iter()
                .find(|(o, f, _, _)| o == owner && f == variant)
                .cloned()
            {
                let t = self.temp(ty.clone());
                self.emit(Inst::GlobalLoad(t, format!("{o}${f}"), ty.clone()));
                // The cell keeps its value; the reader owns
                // an independent copy.
                let t = self.clone_owned(t, &ty, span);
                return (t, ty);
            }
            if let Some((ty, value)) = associated_const(owner, variant) {
                // Int128/UInt128 constants are boxed
                // [lo, hi] like every wide value (closure
                // 26-a); a truncated ConstInt segfaulted.
                if matches!(ty, Type::Int128 | Type::UInt128) {
                    if let AssocConst::Int(v) = value {
                        let lo = self.const_int(v as i64);
                        let hi = self.const_int((v >> 64) as i64);
                        return (self.box128(lo, hi, ty.clone()), ty);
                    }
                }
                let t = self.temp(ty.clone());
                match value {
                    AssocConst::Int(v) => self.emit(Inst::ConstInt(t, v as i64)),
                    AssocConst::Float(v) => self.emit(Inst::ConstFloat(t, v)),
                    AssocConst::Float32(v) => self.emit(Inst::ConstFloat32(t, v)),
                    AssocConst::Float16(bits) => self.emit(Inst::ConstInt(t, bits as i64)),
                    AssocConst::Char(c) => self.emit(Inst::ConstInt(t, c as i64)),
                }
                return (t, ty);
            }
        }
        match (owner.as_str(), variant.as_str()) {
            ("Option", "Some") => {
                if as_value {
                    // Closure59-a: constructor as a value.
                    if let Some(Type::Fn(_, params, ret)) = expected {
                        let (params, ret) = (params.clone(), (**ret).clone());
                        let fn_ty = Type::Fn(false, params.clone(), Box::new(ret.clone()));
                        let parts_owned = parts.to_vec();
                        return self.wrapper_closure(
                            Vec::new(),
                            params,
                            ret,
                            fn_ty,
                            move |_, arg_names| Expr {
                                kind: ExprKind::Call(
                                    Box::new(Expr {
                                        kind: ExprKind::Qualified(parts_owned),
                                        span,
                                    }),
                                    arg_names
                                        .iter()
                                        .map(|n| Expr {
                                            kind: ExprKind::Name(n.clone()),
                                            span,
                                        })
                                        .collect(),
                                ),
                                span,
                            },
                        );
                    }
                    let t = self.temp(Type::Error);
                    self.emit(Inst::ConstInt(t, 0));
                    return (t, Type::Error);
                }
                let expected_inner = match expected {
                    Some(Type::Option(t)) => Some((**t).clone()),
                    _ => None,
                };
                let (vt, vty) = self.expr(&args[0], expected_inner.as_ref());
                let inner_ty = expected_inner.unwrap_or(vty);
                let ty = Type::Option(Box::new(inner_ty));
                let box_t = self.temp(ty.clone());
                self.emit(Inst::AllocBox(box_t, 2));
                let tag = self.temp(Type::Int);
                self.emit(Inst::ConstInt(tag, 1));
                self.emit(Inst::FieldStore(box_t, 0, tag));
                self.emit(Inst::FieldStore(box_t, 1, vt));
                (box_t, ty)
            }
            ("Option", "None") => {
                let ty = expected
                    .cloned()
                    .unwrap_or(Type::Option(Box::new(Type::Int)));
                let box_t = self.temp(ty.clone());
                self.emit(Inst::AllocBox(box_t, 2));
                let tag = self.temp(Type::Int);
                self.emit(Inst::ConstInt(tag, 0));
                self.emit(Inst::FieldStore(box_t, 0, tag));
                (box_t, ty)
            }
            ("Result", "Ok") | ("Result", "Err") => {
                if as_value {
                    if let Some(Type::Fn(_, params, ret)) = expected {
                        let (params, ret) = (params.clone(), (**ret).clone());
                        let fn_ty = Type::Fn(false, params.clone(), Box::new(ret.clone()));
                        let parts_owned = parts.to_vec();
                        return self.wrapper_closure(
                            Vec::new(),
                            params,
                            ret,
                            fn_ty,
                            move |_, arg_names| Expr {
                                kind: ExprKind::Call(
                                    Box::new(Expr {
                                        kind: ExprKind::Qualified(parts_owned),
                                        span,
                                    }),
                                    arg_names
                                        .iter()
                                        .map(|n| Expr {
                                            kind: ExprKind::Name(n.clone()),
                                            span,
                                        })
                                        .collect(),
                                ),
                                span,
                            },
                        );
                    }
                    let t = self.temp(Type::Error);
                    self.emit(Inst::ConstInt(t, 0));
                    return (t, Type::Error);
                }
                let (expected_ok, expected_err) = match expected {
                    Some(Type::Result(a, b)) => (Some((**a).clone()), Some((**b).clone())),
                    _ => (None, None),
                };
                let payload_expected = if variant == "Ok" {
                    expected_ok.clone()
                } else {
                    expected_err.clone()
                };
                let (vt, vty) = self.expr(&args[0], payload_expected.as_ref());
                let ty = if variant == "Ok" {
                    Type::Result(
                        Box::new(expected_ok.unwrap_or(vty)),
                        Box::new(expected_err.unwrap_or(Type::Str)),
                    )
                } else {
                    Type::Result(
                        Box::new(expected_ok.unwrap_or(Type::Int)),
                        Box::new(expected_err.unwrap_or(vty)),
                    )
                };
                let box_t = self.temp(ty.clone());
                self.emit(Inst::AllocBox(box_t, 2));
                let tag = self.temp(Type::Int);
                self.emit(Inst::ConstInt(tag, if variant == "Ok" { 0 } else { 1 }));
                self.emit(Inst::FieldStore(box_t, 0, tag));
                self.emit(Inst::FieldStore(box_t, 1, vt));
                (box_t, ty)
            }
            _ => {
                if let Some((decl_owner, _, _)) = self.checker.lookup_method(owner, variant) {
                    let expected_fn: Option<(Vec<Type>, Type)> = match expected {
                        Some(Type::Fn(_, ps, r)) if as_value => Some((ps.clone(), (**r).clone())),
                        _ => None,
                    };
                    let parts_owned = parts.to_vec();
                    let owner = &decl_owner;
                    // An async associated fn's expected type is
                    // `Task<Owner<..>>`; unwrap for owner inference.
                    let expected_owned;
                    let expected = match expected {
                        Some(Type::Named(n)) if crate::checker::Checker::task_elem(n).is_some() => {
                            expected_owned = crate::checker::Checker::task_elem(n);
                            expected_owned.as_ref()
                        }
                        other => other,
                    };
                    // The checker records the concrete owner it
                    // inferred for this call (from the expected
                    // type or the arguments); fall back to the
                    // expected type, then the template owner.
                    let concrete_owner = match self
                        .checker
                        .assoc_instantiations
                        .get(&(span.line, span.col))
                    {
                        Some(concrete) => concrete.clone(),
                        None => match expected {
                            Some(Type::Named(n)) if n.starts_with(&format!("{owner}$")) => {
                                n.clone()
                            }
                            Some(Type::Fn(_, _, ret)) if as_value => match &**ret {
                                Type::Named(n) if n.starts_with(&format!("{owner}$")) => n.clone(),
                                _ => owner.clone(),
                            },
                            _ => owner.clone(),
                        },
                    };
                    let chosen_overload = self
                        .checker
                        .overload_call_keys
                        .get(&(span.line, span.col))
                        .cloned()
                        .filter(|k| k.contains("$ov"))
                        .and_then(|k| self.checker.fns.get(&k).cloned().map(|sig| (k, sig)));
                    if let Some((key, sig)) = chosen_overload
                        .or_else(|| self.ensure_method_lowered(owner, variant, &concrete_owner))
                    {
                        if as_value {
                            // Closure59-a: associated
                            // function as a value. Only a
                            // receiver-less candidate binds;
                            // a plain method was rejected by
                            // the checker.
                            let has_assoc = self
                                .checker
                                .method_candidates(owner, variant)
                                .iter()
                                .any(|(_, _, hs)| !*hs);
                            if !has_assoc {
                                let t = self.temp(Type::Error);
                                self.emit(Inst::ConstInt(t, 0));
                                return (t, Type::Error);
                            }
                            let (param_tys, ret) = match &expected_fn {
                                Some((ps, r))
                                    if sig
                                        .params
                                        .iter()
                                        .any(crate::checker::type_contains_param)
                                        || crate::checker::type_contains_param(&sig.ret) =>
                                {
                                    (ps.clone(), r.clone())
                                }
                                _ => (sig.params.clone(), sig.ret.clone()),
                            };
                            let fn_ty =
                                Type::Fn(sig.is_async, param_tys.clone(), Box::new(ret.clone()));
                            if sig.is_async {
                                return self.fn_value(&key, fn_ty);
                            }
                            return self.wrapper_closure(
                                Vec::new(),
                                param_tys,
                                ret,
                                fn_ty,
                                move |_, arg_names| Expr {
                                    kind: ExprKind::Call(
                                        Box::new(Expr {
                                            kind: ExprKind::Qualified(parts_owned),
                                            span,
                                        }),
                                        arg_names
                                            .iter()
                                            .map(|n| Expr {
                                                kind: ExprKind::Name(n.clone()),
                                                span,
                                            })
                                            .collect(),
                                    ),
                                    span,
                                },
                            );
                        }
                        let mut arg_temps = Vec::new();
                        for (arg, pty) in args.iter().zip(sig.params.iter()) {
                            arg_temps.push(self.expr(arg, Some(pty)).0);
                        }
                        if sig.is_async {
                            let captures: Vec<(Temp, Type)> = arg_temps
                                .into_iter()
                                .zip(sig.params.iter().cloned())
                                .collect();
                            let ret = sig.ret.clone();
                            return self.spawn_wrapped(captures, ret, |names| {
                                direct_call_expr(&key, names)
                            });
                        }
                        let t = self.temp(sig.ret.clone());
                        self.emit(Inst::Call(
                            t,
                            key,
                            arg_temps,
                            sig.params.clone(),
                            sig.ret.clone(),
                        ));
                        return (t, sig.ret);
                    }
                }
                let expected_deref;
                let expected = match expected {
                    Some(Type::Ref(_, inner)) => {
                        expected_deref = (**inner).clone();
                        Some(&expected_deref)
                    }
                    other => other,
                };
                let concrete_owner = match expected {
                    Some(Type::Fn(_, _, ret)) if as_value => match &**ret {
                        Type::Named(n) if n == owner || n.starts_with(&format!("{owner}$")) => {
                            n.clone()
                        }
                        _ => owner.clone(),
                    },
                    Some(Type::Named(n)) if n == owner || n.starts_with(&format!("{owner}$")) => {
                        n.clone()
                    }
                    _ if self.checker.enum_templates.contains_key(owner) => {
                        let tpl = self.checker.enum_templates.get(owner).cloned().unwrap();
                        let mut subst: HashMap<String, Type> = HashMap::new();
                        let saved = std::mem::replace(
                            &mut self.subst,
                            tpl.type_params
                                .iter()
                                .map(|n| (n.clone(), Type::Param(n.clone())))
                                .collect(),
                        );
                        if let Some((_, payload, _)) =
                            tpl.variants.iter().find(|(n, _, _)| n == variant)
                        {
                            let payload = payload.clone();
                            for (arg, pty) in args.iter().zip(payload.iter()) {
                                let pattern = self.resolve(pty);
                                if let Some(actual) = self.guess_ty(arg) {
                                    crate::checker::Checker::unify(&pattern, &actual, &mut subst);
                                }
                            }
                        }
                        self.subst = saved;
                        let arg_tys: Vec<Type> = tpl
                            .type_params
                            .iter()
                            .map(|n| subst.get(n).cloned().unwrap_or(Type::Int))
                            .collect();
                        match self
                            .checker
                            .instantiate_named(owner, &arg_tys, Span::default())
                        {
                            Type::Named(n) => n,
                            _ => owner.clone(),
                        }
                    }
                    _ => owner.clone(),
                };
                // Total lowering: a checked program always finds
                // the enum and variant here; anything else is a
                // checker-rejected program being lowered for error
                // recovery, and must not panic the compiler.
                let Some(info) = self.checker.enums.get(&concrete_owner).cloned() else {
                    for arg in args {
                        self.expr(arg, None);
                    }
                    let t = self.temp(Type::Error);
                    self.emit(Inst::ConstInt(t, 0));
                    return (t, Type::Error);
                };
                let Some((tag_idx, payload)) = info
                    .variants
                    .iter()
                    .enumerate()
                    .find(|(_, (n, _))| n == variant)
                    .map(|(i, (_, p))| (i, p.clone()))
                else {
                    for arg in args {
                        self.expr(arg, None);
                    }
                    let t = self.temp(Type::Error);
                    self.emit(Inst::ConstInt(t, 0));
                    return (t, Type::Error);
                };
                if as_value && !payload.is_empty() {
                    // Closure59-a: variant constructor as
                    // a value under the expected fn type.
                    let (param_tys, ret) = match expected {
                        Some(Type::Fn(_, ps, r)) => (ps.clone(), (**r).clone()),
                        _ => (payload.clone(), Type::Named(concrete_owner.clone())),
                    };
                    let fn_ty = Type::Fn(false, param_tys.clone(), Box::new(ret.clone()));
                    let parts_owned = parts.to_vec();
                    return self.wrapper_closure(
                        Vec::new(),
                        param_tys,
                        ret,
                        fn_ty,
                        move |_, arg_names| Expr {
                            kind: ExprKind::Call(
                                Box::new(Expr {
                                    kind: ExprKind::Qualified(parts_owned),
                                    span,
                                }),
                                arg_names
                                    .iter()
                                    .map(|n| Expr {
                                        kind: ExprKind::Name(n.clone()),
                                        span,
                                    })
                                    .collect(),
                            ),
                            span,
                        },
                    );
                }
                let mut values = Vec::new();
                for (arg, pty) in args.iter().zip(payload.iter()) {
                    values.push(self.expr(arg, Some(pty)).0);
                }
                let ty = Type::Named(concrete_owner);
                let box_t = self.temp(ty.clone());
                self.emit(Inst::AllocBox(box_t, payload.len() + 1));
                let tag = self.temp(Type::Int);
                self.emit(Inst::ConstInt(tag, tag_idx as i64));
                self.emit(Inst::FieldStore(box_t, 0, tag));
                for (i, vt) in values.into_iter().enumerate() {
                    self.emit(Inst::FieldStore(box_t, i + 1, vt));
                }
                (box_t, ty)
            }
        }
    }

    /// Deep-copy a Copy composite value crossing a thread boundary
    /// (spawn/async capture, channel send). Plain structs, enums,
    /// tuples and Option/Result are heap boxes: copying the slot
    /// alone would alias the sender's box, so concurrent field
    /// mutation would race (spec 13.2). The copy is recursive for
    /// composite fields; scalars, `Channel`/`CancelToken` handles
    /// (synchronized by construction), fn values, generic
    /// parameters and non-Copy values (moved exclusively) pass
    /// through unchanged. Classes are reference types and are
    /// rejected at the boundary by the checker, so they are not
    /// copied here (copying would slice a subclass box). A
    /// recursive Copy type is copied shallowly at the recursion
    /// point rather than unrolling forever.
    fn copy_for_thread_boundary(&mut self, t: Temp, ty: &Type) -> Temp {
        let mut visiting: Vec<String> = Vec::new();
        self.copy_boundary_rec(t, ty, &mut visiting)
    }

    fn copy_boundary_rec(&mut self, t: Temp, ty: &Type, visiting: &mut Vec<String>) -> Temp {
        if !self.checker.is_copy(ty) {
            return t;
        }
        match ty {
            Type::Tuple(ts) => {
                let box_t = self.temp(ty.clone());
                self.emit(Inst::AllocBox(box_t, ts.len().max(1)));
                for (i, fty) in ts.clone().iter().enumerate() {
                    let ft = self.temp(fty.clone());
                    self.emit(Inst::FieldLoad(ft, t, i, fty.clone()));
                    let ct = self.copy_boundary_rec(ft, fty, visiting);
                    self.emit(Inst::FieldStore(box_t, i, ct));
                }
                box_t
            }
            Type::Option(inner) => {
                let inner = (**inner).clone();
                let result = self.new_local(ty.clone());
                let tag = self.temp(Type::Int);
                self.emit(Inst::FieldLoad(tag, t, 0, Type::Int));
                let one = self.const_int(1);
                let is_some = self.temp(Type::Bool);
                self.emit(Inst::Bin(is_some, BinOp::Eq, tag, one, Type::Int));
                let some_l = self.label("boundary_some");
                let none_l = self.label("boundary_none");
                let end_l = self.label("boundary_end");
                self.emit(Inst::BrCond(is_some, some_l.clone(), none_l.clone()));
                self.emit(Inst::Label(some_l));
                let box_t = self.temp(ty.clone());
                self.emit(Inst::AllocBox(box_t, 2));
                self.emit(Inst::FieldStore(box_t, 0, one));
                let payload = self.temp(inner.clone());
                self.emit(Inst::FieldLoad(payload, t, 1, inner.clone()));
                let copied = self.copy_boundary_rec(payload, &inner, visiting);
                self.emit(Inst::FieldStore(box_t, 1, copied));
                self.emit(Inst::StoreLocal(result, box_t));
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(none_l));
                let box_t = self.temp(ty.clone());
                self.emit(Inst::AllocBox(box_t, 2));
                self.emit(Inst::StoreLocal(result, box_t));
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(end_l));
                let out = self.temp(ty.clone());
                self.emit(Inst::LoadLocal(out, result));
                out
            }
            Type::Result(a, b) => {
                let (a, b) = ((**a).clone(), (**b).clone());
                let result = self.new_local(ty.clone());
                let tag = self.temp(Type::Int);
                self.emit(Inst::FieldLoad(tag, t, 0, Type::Int));
                let zero = self.const_int(0);
                let is_ok = self.temp(Type::Bool);
                self.emit(Inst::Bin(is_ok, BinOp::Eq, tag, zero, Type::Int));
                let ok_l = self.label("boundary_ok");
                let err_l = self.label("boundary_err");
                let end_l = self.label("boundary_end");
                self.emit(Inst::BrCond(is_ok, ok_l.clone(), err_l.clone()));
                for (label, payload_ty, tag_val) in [(ok_l, a, 0i64), (err_l, b, 1i64)] {
                    self.emit(Inst::Label(label));
                    let box_t = self.temp(ty.clone());
                    self.emit(Inst::AllocBox(box_t, 2));
                    let tag_t = self.const_int(tag_val);
                    self.emit(Inst::FieldStore(box_t, 0, tag_t));
                    let payload = self.temp(payload_ty.clone());
                    self.emit(Inst::FieldLoad(payload, t, 1, payload_ty.clone()));
                    let copied = self.copy_boundary_rec(payload, &payload_ty, visiting);
                    self.emit(Inst::FieldStore(box_t, 1, copied));
                    self.emit(Inst::StoreLocal(result, box_t));
                    self.emit(Inst::Br(end_l.clone()));
                }
                self.emit(Inst::Label(end_l));
                let out = self.temp(ty.clone());
                self.emit(Inst::LoadLocal(out, result));
                out
            }
            Type::Named(name) => {
                if name.starts_with("Channel$")
                    || name.starts_with("Task$")
                    || name.starts_with("Generator$")
                    || name == "CancelToken"
                    || self
                        .checker
                        .classes
                        .contains_key(&crate::checker::Checker::base_owner_name(name))
                    || visiting.contains(name)
                {
                    return t;
                }
                if let Some(info) = self.checker.structs.get(name).cloned() {
                    visiting.push(name.clone());
                    let box_t = self.temp(ty.clone());
                    self.emit(Inst::AllocBox(box_t, info.fields.len().max(1)));
                    for (i, (_, fty)) in info.fields.iter().enumerate() {
                        let ft = self.temp(fty.clone());
                        self.emit(Inst::FieldLoad(ft, t, i, fty.clone()));
                        let ct = self.copy_boundary_rec(ft, fty, visiting);
                        self.emit(Inst::FieldStore(box_t, i, ct));
                    }
                    visiting.pop();
                    box_t
                } else if let Some(info) = self.checker.enums.get(name).cloned() {
                    visiting.push(name.clone());
                    let result = self.new_local(ty.clone());
                    let tag = self.temp(Type::Int);
                    self.emit(Inst::FieldLoad(tag, t, 0, Type::Int));
                    let end_l = self.label("boundary_end");
                    let mut arm_labels = Vec::new();
                    for _ in &info.variants {
                        arm_labels.push(self.label("boundary_variant"));
                    }
                    // Dispatch on the tag; an out-of-range tag
                    // (checker-rejected program) falls to the end
                    // with the original value.
                    self.emit(Inst::StoreLocal(result, t));
                    for (i, label) in arm_labels.iter().enumerate() {
                        let want = self.const_int(i as i64);
                        let is_it = self.temp(Type::Bool);
                        self.emit(Inst::Bin(is_it, BinOp::Eq, tag, want, Type::Int));
                        let next_l = self.label("boundary_next");
                        self.emit(Inst::BrCond(is_it, label.clone(), next_l.clone()));
                        self.emit(Inst::Label(next_l));
                    }
                    self.emit(Inst::Br(end_l.clone()));
                    for (i, (_, payload)) in info.variants.iter().enumerate() {
                        self.emit(Inst::Label(arm_labels[i].clone()));
                        let box_t = self.temp(ty.clone());
                        self.emit(Inst::AllocBox(box_t, payload.len() + 1));
                        let tag_t = self.const_int(i as i64);
                        self.emit(Inst::FieldStore(box_t, 0, tag_t));
                        for (j, pty) in payload.iter().enumerate() {
                            let ft = self.temp(pty.clone());
                            self.emit(Inst::FieldLoad(ft, t, j + 1, pty.clone()));
                            let ct = self.copy_boundary_rec(ft, pty, visiting);
                            self.emit(Inst::FieldStore(box_t, j + 1, ct));
                        }
                        self.emit(Inst::StoreLocal(result, box_t));
                        self.emit(Inst::Br(end_l.clone()));
                    }
                    self.emit(Inst::Label(end_l));
                    visiting.pop();
                    let out = self.temp(ty.clone());
                    self.emit(Inst::LoadLocal(out, result));
                    out
                } else {
                    t
                }
            }
            _ => t,
        }
    }

    /// Independent deep copy of a borrowed value being read
    /// into an owned position (indexing a list, a `T` field
    /// through a borrow). Scalars and reference types
    /// (classes, channels, handles) alias; strings, lists,
    /// options, results, tuples and named structs/enums copy
    /// their heap contents, named types through the checker's
    /// synthesized `$deep_clone` helper so recursive types
    /// (`Any`) clone to full depth. The source keeps its own
    /// buffers: neither side's drop can free the other's.
    /// Deep copy of a class object for the async thread
    /// boundary (closure batch 15): an owning `self: Self`
    /// receiver of an async method is consumed by the call,
    /// and the spawned thread must not alias the caller's
    /// heap box (other aliases may exist, classes being
    /// reference types). The copy branches on the hidden
    /// class id so a subclass object keeps its full layout
    /// (no slicing) and its dispatch identity; fields copy
    /// recursively (nested class fields by this same
    /// dynamic copy, other fields by `clone_owned`). A
    /// class reachable again through its own fields (a
    /// cycle in the type graph) aliases at the recursion
    /// point rather than unrolling forever, mirroring
    /// `copy_for_thread_boundary` for recursive Copy types.
    fn copy_class_dynamic(&mut self, t: Temp, static_owner: &str) -> Temp {
        let mut visiting: Vec<String> = Vec::new();
        self.copy_class_dynamic_rec(t, static_owner, &mut visiting)
    }

    fn copy_class_dynamic_rec(
        &mut self,
        t: Temp,
        static_owner: &str,
        visiting: &mut Vec<String>,
    ) -> Temp {
        let base = crate::checker::Checker::base_owner_name(static_owner);
        if visiting.contains(&base) {
            return t;
        }
        let in_hierarchy = self
            .checker
            .classes
            .get(&base)
            .map(|i| i.in_hierarchy)
            .unwrap_or(false);
        if !in_hierarchy {
            return self.copy_class_fields(t, &base, visiting);
        }
        let result = self.new_local(Type::Named(base.clone()));
        self.emit(Inst::StoreLocal(result, t));
        let id_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(id_t, t, 0, Type::Int));
        let end_l = self.label("class_copy_end");
        for class in self.checker.class_subtree(&base) {
            let class_id = self.checker.classes[&class].id;
            let id_const = self.const_int(class_id);
            let eq = self.cmp(BinOp::Eq, id_t, id_const, &Type::Int);
            let copy_l = self.label("class_copy_arm");
            let next_l = self.label("class_copy_next");
            self.emit(Inst::BrCond(eq, copy_l.clone(), next_l.clone()));
            self.emit(Inst::Label(copy_l));
            let copied = self.copy_class_fields(t, &class, visiting);
            self.emit(Inst::StoreLocal(result, copied));
            self.emit(Inst::Br(end_l.clone()));
            self.emit(Inst::Label(next_l));
        }
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(end_l));
        let out = self.temp(Type::Named(base));
        self.emit(Inst::LoadLocal(out, result));
        out
    }

    fn copy_class_fields(&mut self, t: Temp, class: &str, visiting: &mut Vec<String>) -> Temp {
        let fields = self
            .checker
            .structs
            .get(class)
            .map(|info| info.fields.clone())
            .unwrap_or_default();
        visiting.push(class.to_string());
        let box_t = self.temp(Type::Named(class.to_string()));
        self.emit(Inst::AllocBox(box_t, fields.len().max(1)));
        for (i, (_, fty)) in fields.iter().enumerate() {
            let ft = self.temp(fty.clone());
            self.emit(Inst::FieldLoad(ft, t, i, fty.clone()));
            let copied = match fty {
                Type::Named(name)
                    if self
                        .checker
                        .classes
                        .contains_key(&crate::checker::Checker::base_owner_name(name)) =>
                {
                    self.copy_class_dynamic_rec(ft, name, visiting)
                }
                _ => self.clone_owned(ft, fty, crate::diag::Span::default()),
            };
            self.emit(Inst::FieldStore(box_t, i, copied));
        }
        visiting.pop();
        box_t
    }

    fn clone_owned(&mut self, t: Temp, ty: &Type, span: crate::diag::Span) -> Temp {
        if self.checker.is_copy(ty) {
            // Copy composites (struct/enum/tuple of scalars)
            // still need their own box: the source box is
            // dropped by its owner.
            return self.copy_for_thread_boundary(t, ty);
        }
        match ty {
            Type::Str => {
                let out = self.temp(Type::Str);
                self.emit(Inst::RtCall(out, "yev_rt_string_clone", vec![t], Type::Str));
                out
            }
            Type::List(elem) | Type::Array(elem, _) => {
                let elem = (**elem).clone();
                let src = self.new_local(ty.clone());
                self.emit(Inst::StoreLocal(src, t));
                let out_id = self.new_local(ty.clone());
                let empty = self.temp(ty.clone());
                self.emit(Inst::RtCall(empty, "yev_rt_list_new", vec![], ty.clone()));
                self.emit(Inst::StoreLocal(out_id, empty));
                let idx_id = self.new_local(Type::Int);
                let zero = self.const_int(0);
                self.emit(Inst::StoreLocal(idx_id, zero));
                let cond_l = self.label("clone_list_cond");
                let body_l = self.label("clone_list_body");
                let end_l = self.label("clone_list_end");
                self.emit(Inst::Br(cond_l.clone()));
                self.emit(Inst::Label(cond_l.clone()));
                let src_t = self.temp(ty.clone());
                self.emit(Inst::LoadLocal(src_t, src));
                let len_t = self.temp(Type::Int);
                self.emit(Inst::RtCall(
                    len_t,
                    "yev_rt_list_len",
                    vec![src_t],
                    Type::Int,
                ));
                let idx_t = self.temp(Type::Int);
                self.emit(Inst::LoadLocal(idx_t, idx_id));
                let lt = self.temp(Type::Bool);
                self.emit(Inst::Bin(lt, BinOp::Lt, idx_t, len_t, Type::Int));
                self.emit(Inst::BrCond(lt, body_l.clone(), end_l.clone()));
                self.emit(Inst::Label(body_l));
                let src_t = self.temp(ty.clone());
                self.emit(Inst::LoadLocal(src_t, src));
                let idx_t = self.temp(Type::Int);
                self.emit(Inst::LoadLocal(idx_t, idx_id));
                let elem_t = self.temp(elem.clone());
                self.emit(Inst::RtCall(
                    elem_t,
                    "yev_rt_list_get",
                    vec![src_t, idx_t],
                    elem.clone(),
                ));
                let cloned = self.clone_owned(elem_t, &elem, span);
                let out_t = self.temp(ty.clone());
                self.emit(Inst::LoadLocal(out_t, out_id));
                let push_t = self.temp(Type::Unit);
                self.emit(Inst::RtCall(
                    push_t,
                    "yev_rt_list_push",
                    vec![out_t, cloned],
                    Type::Unit,
                ));
                let idx_t = self.temp(Type::Int);
                self.emit(Inst::LoadLocal(idx_t, idx_id));
                let one = self.const_int(1);
                let next = self.temp(Type::Int);
                self.emit(Inst::Bin(next, BinOp::Add, idx_t, one, Type::Int));
                self.emit(Inst::StoreLocal(idx_id, next));
                self.emit(Inst::Br(cond_l));
                self.emit(Inst::Label(end_l));
                let out = self.temp(ty.clone());
                self.emit(Inst::LoadLocal(out, out_id));
                out
            }
            Type::Option(inner) => {
                let inner = (**inner).clone();
                let result = self.new_local(ty.clone());
                let tag = self.temp(Type::Int);
                self.emit(Inst::FieldLoad(tag, t, 0, Type::Int));
                let one = self.const_int(1);
                let is_some = self.temp(Type::Bool);
                self.emit(Inst::Bin(is_some, BinOp::Eq, tag, one, Type::Int));
                let some_l = self.label("clone_some");
                let none_l = self.label("clone_none");
                let end_l = self.label("clone_opt_end");
                self.emit(Inst::BrCond(is_some, some_l.clone(), none_l.clone()));
                self.emit(Inst::Label(some_l));
                let payload = self.temp(inner.clone());
                self.emit(Inst::FieldLoad(payload, t, 1, inner.clone()));
                let cloned = self.clone_owned(payload, &inner, span);
                let box_t = self.temp(ty.clone());
                self.emit(Inst::AllocBox(box_t, 2));
                self.emit(Inst::FieldStore(box_t, 0, one));
                self.emit(Inst::FieldStore(box_t, 1, cloned));
                self.emit(Inst::StoreLocal(result, box_t));
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(none_l));
                let box_t = self.temp(ty.clone());
                self.emit(Inst::AllocBox(box_t, 2));
                self.emit(Inst::StoreLocal(result, box_t));
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(end_l));
                let out = self.temp(ty.clone());
                self.emit(Inst::LoadLocal(out, result));
                out
            }
            Type::Result(a, b) => {
                let (a, b) = ((**a).clone(), (**b).clone());
                let result = self.new_local(ty.clone());
                let tag = self.temp(Type::Int);
                self.emit(Inst::FieldLoad(tag, t, 0, Type::Int));
                let zero = self.const_int(0);
                let is_ok = self.temp(Type::Bool);
                self.emit(Inst::Bin(is_ok, BinOp::Eq, tag, zero, Type::Int));
                let ok_l = self.label("clone_ok");
                let err_l = self.label("clone_err");
                let end_l = self.label("clone_res_end");
                self.emit(Inst::BrCond(is_ok, ok_l.clone(), err_l.clone()));
                for (label, payload_ty, tag_val) in [(ok_l, a, 0i64), (err_l, b, 1i64)] {
                    self.emit(Inst::Label(label));
                    let payload = self.temp(payload_ty.clone());
                    self.emit(Inst::FieldLoad(payload, t, 1, payload_ty.clone()));
                    let cloned = self.clone_owned(payload, &payload_ty, span);
                    let box_t = self.temp(ty.clone());
                    self.emit(Inst::AllocBox(box_t, 2));
                    let tag_t = self.const_int(tag_val);
                    self.emit(Inst::FieldStore(box_t, 0, tag_t));
                    self.emit(Inst::FieldStore(box_t, 1, cloned));
                    self.emit(Inst::StoreLocal(result, box_t));
                    self.emit(Inst::Br(end_l.clone()));
                }
                self.emit(Inst::Label(end_l));
                let out = self.temp(ty.clone());
                self.emit(Inst::LoadLocal(out, result));
                out
            }
            Type::Tuple(ts) => {
                let box_t = self.temp(ty.clone());
                self.emit(Inst::AllocBox(box_t, ts.len().max(1)));
                for (i, fty) in ts.clone().iter().enumerate() {
                    let ft = self.temp(fty.clone());
                    self.emit(Inst::FieldLoad(ft, t, i, fty.clone()));
                    let ct = self.clone_owned(ft, fty, span);
                    self.emit(Inst::FieldStore(box_t, i, ct));
                }
                box_t
            }
            Type::Named(_) => match self.checker.ensure_deep_clone(ty, span) {
                Some(key) => {
                    let out = self.temp(ty.clone());
                    self.emit(Inst::Call(
                        out,
                        key,
                        vec![t],
                        vec![Type::Ref(false, Box::new(ty.clone()))],
                        ty.clone(),
                    ));
                    out
                }
                // Closure57-a: class/actor/channel handles keep
                // identity; the reader shares the owner's box
                // and must not drop it.
                None => {
                    self.shared_temps.insert(t);
                    t
                }
            },
            // Closure57-a: fn/dyn/param handles likewise share.
            _ => {
                if !self.checker.is_copy(ty) {
                    self.shared_temps.insert(t);
                }
                t
            }
        }
    }

    fn closure_box(
        &mut self,
        lifted_name: &str,
        captures: &[(String, Type, bool)],
        fn_ty: Type,
        copy_captures: bool,
    ) -> (Temp, Type) {
        let box_t = self.temp(fn_ty.clone());
        self.emit(Inst::AllocBox(box_t, captures.len() + 1));
        let addr = self.temp(Type::Int);
        self.emit(Inst::FnAddr(addr, lifted_name.to_string()));
        self.emit(Inst::FieldStore(box_t, 0, addr));
        for (i, (name, ty, _)) in captures.iter().enumerate() {
            let vt = if let Some(v) = self.lookup(name) {
                let t = self.temp(ty.clone());
                self.emit(Inst::LoadLocal(t, v.id));
                if !self.checker.is_copy(ty) {
                    self.mark_moved(name);
                }
                if copy_captures {
                    self.copy_for_thread_boundary(t, ty)
                } else {
                    t
                }
            } else {
                let t = self.temp(ty.clone());
                self.emit(Inst::ConstInt(t, 0));
                t
            };
            self.emit(Inst::FieldStore(box_t, i + 1, vt));
        }
        (box_t, fn_ty)
    }

    fn fn_value(&mut self, name: &str, fn_ty: Type) -> (Temp, Type) {
        let sig = self.checker.fns.get(name).cloned().unwrap();
        self.lambda_counter += 1;
        let wrapper = format!("$fnval${}${}${}", self.fn_key, name, self.lambda_counter);
        let mut params: Vec<(String, TypeExpr, Span)> = vec![(
            "$env".to_string(),
            TypeExpr::Named("Int".into(), Span::default()),
            Span::default(),
        )];
        let mut call_args = Vec::new();
        for (i, _) in sig.params.iter().enumerate() {
            let pname = format!("$a{i}");
            params.push((
                pname.clone(),
                TypeExpr::Named("Int".into(), Span::default()),
                Span::default(),
            ));
            call_args.push(Expr {
                kind: ExprKind::Name(pname),
                span: Span::default(),
            });
        }
        let decl = FnDecl {
            annotations: Vec::new(),
            defaults: Vec::new(),
            variadic: false,
            is_pure: false,
            is_inline: false,
            is_noinline: false,
            is_tailrec: false,
            is_static: false,
            requires: Vec::new(),
            ensures: Vec::new(),
            generator: GeneratorKind::None,
            vis: None,
            is_final: false,
            is_override: false,
            name: wrapper.clone(),
            is_async: false,
            async_postfix: false,
            is_init: false,
            span: Span::default(),
            type_params: Vec::new(),
            params,
            ret: TypeExpr::Named("Int".into(), Span::default()),
            body: Block {
                stmts: Vec::new(),
                tail: Some(Box::new(Expr {
                    kind: ExprKind::Call(
                        Box::new(Expr {
                            // For an async fn, direct-call the body:
                            // the spawn happens when the fn *value*
                            // is called, not again inside the wrapper.
                            kind: ExprKind::Name(if sig.is_async {
                                format!("$asyncdirect${name}")
                            } else {
                                name.to_string()
                            }),
                            span: Span::default(),
                        }),
                        call_args,
                    ),
                    span: Span::default(),
                })),
                span: Span::default(),
            },
        };
        let mut wrapper_params = vec![Type::Int];
        wrapper_params.extend(sig.params.iter().cloned());
        self.checker.fns.insert(
            wrapper.clone(),
            crate::checker::FnSig {
                params: wrapper_params,
                ret: sig.ret.clone(),
                is_async: false,
            },
        );
        let const_exprs = self.const_exprs.clone();
        let subst = self.subst.clone();
        let (lifted_fn, nested) = lower_fn(
            &decl,
            &wrapper,
            None,
            self.checker,
            &const_exprs,
            subst,
            Vec::new(),
        );
        self.lifted.push(lifted_fn);
        self.lifted.extend(nested);
        self.closure_box(&wrapper, &[], fn_ty, false)
    }

    /// Closure59-a: materialise a bound method / associated
    /// function / variant constructor as a closure value.
    /// `captures` are already-evaluated temps (the bound
    /// receiver); `make_body` receives capture names then
    /// argument names and builds the call expression, so
    /// dispatch (virtual, dyn, bound, overload) goes through
    /// exactly the direct-call lowering.
    fn wrapper_closure(
        &mut self,
        captures: Vec<(Temp, Type)>,
        param_tys: Vec<Type>,
        ret: Type,
        fn_ty: Type,
        make_body: impl FnOnce(&[String], &[String]) -> Expr,
    ) -> (Temp, Type) {
        self.lambda_counter += 1;
        let counter = self.lambda_counter;
        let mut cap_names: Vec<(String, Type, bool)> = Vec::new();
        for (i, (t, ty)) in captures.iter().enumerate() {
            let name = format!("$boundrecv{counter}${i}");
            let id = self.new_local(ty.clone());
            self.emit(Inst::StoreLocal(id, *t));
            self.scopes.last_mut().unwrap().insert(
                name.clone(),
                LocalInfo {
                    id,
                    ty: ty.clone(),
                    moved: false,
                    drop_owned: false,
                },
            );
            cap_names.push((name, ty.clone(), false));
        }
        let cap_only: Vec<String> = cap_names.iter().map(|(n, _, _)| n.clone()).collect();
        let arg_names: Vec<String> = (0..param_tys.len()).map(|i| format!("$a{i}")).collect();
        let body = make_body(&cap_only, &arg_names);
        let wrapper = format!("$bound${}${}", self.fn_key, counter);
        let mut params: Vec<(String, TypeExpr, Span)> = vec![(
            "$env".to_string(),
            TypeExpr::Named("Int".into(), Span::default()),
            Span::default(),
        )];
        for pname in &arg_names {
            params.push((
                pname.clone(),
                TypeExpr::Named("Int".into(), Span::default()),
                Span::default(),
            ));
        }
        let decl = FnDecl {
            annotations: Vec::new(),
            defaults: Vec::new(),
            variadic: false,
            is_pure: false,
            is_inline: false,
            is_noinline: false,
            is_tailrec: false,
            is_static: false,
            requires: Vec::new(),
            ensures: Vec::new(),
            generator: GeneratorKind::None,
            vis: None,
            is_final: false,
            is_override: false,
            name: wrapper.clone(),
            is_async: false,
            async_postfix: false,
            is_init: false,
            span: Span::default(),
            type_params: Vec::new(),
            params,
            ret: TypeExpr::Named("Int".into(), Span::default()),
            body: Block {
                stmts: Vec::new(),
                tail: Some(Box::new(body)),
                span: Span::default(),
            },
        };
        let mut sig_params = vec![Type::Int];
        sig_params.extend(param_tys.iter().cloned());
        self.checker.fns.insert(
            wrapper.clone(),
            crate::checker::FnSig {
                params: sig_params,
                ret: ret.clone(),
                is_async: false,
            },
        );
        let const_exprs = self.const_exprs.clone();
        let subst = self.subst.clone();
        let (lifted_fn, nested) = lower_fn(
            &decl,
            &wrapper,
            None,
            self.checker,
            &const_exprs,
            subst,
            cap_names.clone(),
        );
        self.lifted.push(lifted_fn);
        self.lifted.extend(nested);
        // Closure60-a: an async fn value's captures cross
        // to the spawned thread, copied like an async
        // lambda's.
        let copy_captures = matches!(fn_ty, Type::Fn(true, _, _));
        self.closure_box(&wrapper, &cap_names, fn_ty, copy_captures)
    }

    fn lambda_expr(
        &mut self,
        span: Span,
        is_async: bool,
        params: &[(String, Option<TypeExpr>, Span)],
        ret: Option<&TypeExpr>,
        body: &Expr,
        expected: Option<&Type>,
    ) -> (Temp, Type) {
        let expected_fn = match expected {
            Some(Type::Fn(_, p, r)) => Some((p.clone(), (**r).clone())),
            _ => None,
        };
        let mut param_tys: Vec<Type> = Vec::new();
        for (i, (_, pty, _)) in params.iter().enumerate() {
            let ty = match pty {
                Some(t) => self.resolve(t),
                None => expected_fn
                    .as_ref()
                    .and_then(|(p, _)| p.get(i))
                    .cloned()
                    .unwrap_or(Type::Int),
            };
            param_tys.push(ty);
        }
        let ret_ty = match ret {
            Some(t) => self.resolve(t),
            None => expected_fn
                .as_ref()
                .map(|(_, r)| r.clone())
                .unwrap_or(Type::Unit),
        };
        let captures = self
            .checker
            .lambda_captures
            .get(&(span.line, span.col))
            .cloned()
            .unwrap_or_default();
        self.lambda_counter += 1;
        let lifted_name = format!("$lambda${}${}", self.fn_key, self.lambda_counter);
        let mut decl_params: Vec<(String, TypeExpr, Span)> = vec![(
            "$env".to_string(),
            TypeExpr::Named("Int".into(), span),
            span,
        )];
        for (pname, _, pspan) in params {
            decl_params.push((pname.clone(), TypeExpr::Named("Int".into(), *pspan), *pspan));
        }
        let body_block = match &body.kind {
            ExprKind::Block(b) => b.clone(),
            _ => Block {
                stmts: Vec::new(),
                tail: Some(Box::new(body.clone())),
                span: body.span,
            },
        };
        let decl = FnDecl {
            annotations: Vec::new(),
            defaults: Vec::new(),
            variadic: false,
            is_pure: false,
            is_inline: false,
            is_noinline: false,
            is_tailrec: false,
            is_static: false,
            requires: Vec::new(),
            ensures: Vec::new(),
            generator: GeneratorKind::None,
            vis: None,
            is_final: false,
            is_override: false,
            name: lifted_name.clone(),
            is_async: false,
            async_postfix: false,
            is_init: false,
            span,
            type_params: Vec::new(),
            params: decl_params,
            ret: TypeExpr::Named("Int".into(), span),
            body: body_block,
        };
        let mut sig_params = vec![Type::Int];
        sig_params.extend(param_tys.iter().cloned());
        self.checker.fns.insert(
            lifted_name.clone(),
            crate::checker::FnSig {
                params: sig_params,
                ret: ret_ty.clone(),
                is_async: false,
            },
        );
        let const_exprs = self.const_exprs.clone();
        let subst = self.subst.clone();
        let (lifted_fn, nested) = lower_fn(
            &decl,
            &lifted_name,
            None,
            self.checker,
            &const_exprs,
            subst,
            captures.clone(),
        );
        self.lifted.push(lifted_fn);
        self.lifted.extend(nested);
        let fn_ty = Type::Fn(is_async, param_tys, Box::new(ret_ty));
        self.closure_box(
            &lifted_name,
            &captures,
            fn_ty,
            is_async || self.boundary_captures,
        )
    }

    /// Spawn a closure box on a thread; returns the `Task<ret>` box.
    fn spawn_box(&mut self, closure_t: Temp, ret: Type) -> (Temp, Type) {
        let encoded = format!("Task${}", crate::checker::type_code(&ret));
        crate::checker::register_generic_instance(&encoded, "Task", std::slice::from_ref(&ret));
        let handle_t = self.temp(Type::Int);
        let rt = if ret == Type::Float {
            "yev_rt_spawn_float"
        } else {
            "yev_rt_spawn"
        };
        self.emit(Inst::RtCall(handle_t, rt, vec![closure_t], Type::Int));
        let ty = Type::Named(encoded);
        let box_t = self.temp(ty.clone());
        self.emit(Inst::AllocBox(box_t, 1));
        self.emit(Inst::FieldStore(box_t, 0, handle_t));
        (box_t, ty)
    }

    /// Lower an async call: argument values (already evaluated in
    /// the caller) are captured into a fresh closure whose body
    /// direct-calls the async function/method/closure, and that
    /// closure is spawned immediately. The call therefore returns
    /// `Task<ret>` and the body runs concurrently on its own
    /// thread; `await`/`.join()` blocks the awaiting thread.
    /// `make_body` receives the capture names in order.
    fn spawn_wrapped(
        &mut self,
        captures: Vec<(Temp, Type)>,
        ret: Type,
        make_body: impl FnOnce(&[String]) -> Expr,
    ) -> (Temp, Type) {
        self.async_counter += 1;
        let counter = self.async_counter;
        let mut cap_names: Vec<(String, Type, bool)> = Vec::new();
        for (i, (t, ty)) in captures.iter().enumerate() {
            let name = format!("$asyncarg{counter}${i}");
            let id = self.new_local(ty.clone());
            self.emit(Inst::StoreLocal(id, *t));
            self.scopes.last_mut().unwrap().insert(
                name.clone(),
                LocalInfo {
                    id,
                    ty: ty.clone(),
                    moved: false,
                    drop_owned: false,
                },
            );
            cap_names.push((name, ty.clone(), false));
        }
        let names: Vec<String> = cap_names.iter().map(|(n, _, _)| n.clone()).collect();
        let body = make_body(&names);
        let wrapper = format!("$async${}${}", self.fn_key, counter);
        let decl = FnDecl {
            annotations: Vec::new(),
            defaults: Vec::new(),
            variadic: false,
            is_pure: false,
            is_inline: false,
            is_noinline: false,
            is_tailrec: false,
            is_static: false,
            requires: Vec::new(),
            ensures: Vec::new(),
            generator: GeneratorKind::None,
            vis: None,
            is_final: false,
            is_override: false,
            name: wrapper.clone(),
            is_async: false,
            async_postfix: false,
            is_init: false,
            span: Span::default(),
            type_params: Vec::new(),
            params: vec![(
                "$env".to_string(),
                TypeExpr::Named("Int".into(), Span::default()),
                Span::default(),
            )],
            ret: TypeExpr::Named("Int".into(), Span::default()),
            body: Block {
                stmts: Vec::new(),
                tail: Some(Box::new(body)),
                span: Span::default(),
            },
        };
        self.checker.fns.insert(
            wrapper.clone(),
            crate::checker::FnSig {
                params: vec![Type::Int],
                ret: ret.clone(),
                is_async: false,
            },
        );
        let const_exprs = self.const_exprs.clone();
        let subst = self.subst.clone();
        let (lifted_fn, nested) = lower_fn(
            &decl,
            &wrapper,
            None,
            self.checker,
            &const_exprs,
            subst,
            cap_names.clone(),
        );
        self.lifted.push(lifted_fn);
        self.lifted.extend(nested);
        let fn_ty = Type::Fn(false, Vec::new(), Box::new(ret.clone()));
        let (closure_t, _) = self.closure_box(&wrapper, &cap_names, fn_ty, true);
        self.spawn_box(closure_t, ret)
    }

    /// Lower `channel(capacity)` for a known element type.
    fn channel_new(&mut self, elem: Type, args: &[Expr]) -> (Temp, Type) {
        // No capacity argument: rendezvous channel (spec 13.3
        // `channel<T>(capacity: Int = 0)`).
        let cap_t = match args.first() {
            Some(arg) => self.expr(arg, Some(&Type::Int)).0,
            None => self.const_int(0),
        };
        let ty = self.checker.channel_type(&elem);
        let t = self.temp(ty.clone());
        self.emit(Inst::RtCall(
            t,
            "yev_rt_channel_new",
            vec![cap_t],
            ty.clone(),
        ));
        (t, ty)
    }

    /// Runtime dynamic-type test shared by `is_a`/`downcast`:
    /// compare the hidden `$vtable` class id against the target
    /// class's subtree. A target that is the static class or an
    /// ancestor always matches.
    fn dynamic_type_matches(&mut self, value_t: Temp, source: &str, target: &str) -> Temp {
        if self.checker.is_subclass(source, target) {
            let t = self.temp(Type::Bool);
            self.emit(Inst::ConstBool(t, true));
            return t;
        }
        let id_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(id_t, value_t, 0, Type::Int));
        let mut cond: Option<Temp> = None;
        for class in self.checker.class_subtree(target) {
            let id = self.checker.classes[&class].id;
            let id_const = self.const_int(id);
            let eq = self.cmp(BinOp::Eq, id_t, id_const, &Type::Int);
            cond = Some(match cond {
                None => eq,
                Some(prev) => {
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::Bin(t, BinOp::Or, prev, eq, Type::Bool));
                    t
                }
            });
        }
        cond.unwrap_or_else(|| {
            let t = self.temp(Type::Bool);
            self.emit(Inst::ConstBool(t, false));
            t
        })
    }

    fn cast_builtin(&mut self, name: &str, target: &Type, args: &[Expr]) -> (Temp, Type) {
        let target_name = match target {
            Type::Named(n) => n.clone(),
            _ => String::new(),
        };
        if name == "is_a" {
            let (value_t, value_ty) = self.expr_borrowed(&args[0]);
            let source = match value_ty.deref_ty() {
                Type::Named(n) => n,
                _ => String::new(),
            };
            let cond = self.dynamic_type_matches(value_t, &source, &target_name);
            return (cond, Type::Bool);
        }
        // downcast consumes the value; Err returns it unchanged.
        let (value_t, value_ty) = self.expr(&args[0], None);
        let source = match value_ty.deref_ty() {
            Type::Named(n) => n,
            _ => String::new(),
        };
        let ret = Type::Result(
            Box::new(target.clone()),
            Box::new(Type::Named(source.clone())),
        );
        let cond = self.dynamic_type_matches(value_t, &source, &target_name);
        let result = self.new_local(ret.clone());
        let ok_l = self.label("downcast_ok");
        let err_l = self.label("downcast_err");
        let end_l = self.label("downcast_end");
        self.emit(Inst::BrCond(cond, ok_l.clone(), err_l.clone()));
        self.emit(Inst::Label(ok_l));
        let ok_box = self.tagged_box(0, Some(value_t), ret.clone());
        self.emit(Inst::StoreLocal(result, ok_box));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(err_l));
        let err_box = self.tagged_box(1, Some(value_t), ret.clone());
        self.emit(Inst::StoreLocal(result, err_box));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(end_l));
        let t = self.temp(ret.clone());
        self.emit(Inst::LoadLocal(t, result));
        (t, ret)
    }

    /// RTTI builtins (closure stage 4 + batch 12):
    /// `class_name` / `class_parent_name` /
    /// `class_ancestors` / `class_depth` /
    /// `class_is_abstract` / `class_is_final` /
    /// `class_is_sealed` / `class_fields` /
    /// `class_methods` / `class_traits` /
    /// `class_subclasses` / `class_metadata`, all over
    /// the dynamic class, selected by the hidden
    /// `$vtable` id (the static class for a standalone
    /// class with no hierarchy). Metadata text is
    /// computed per class by `Checker::class_rtti`.
    fn class_name_builtin(&mut self, args: &[Expr], mode: &str) -> (Temp, Type) {
        let ret = crate::checker::Checker::rtti_return_type(mode);
        let (value_t, value_ty) = self.expr_borrowed(&args[0]);
        let static_name = match value_ty.deref_ty() {
            Type::Named(n) => n,
            _ => String::new(),
        };
        // Emit one class's RTTI value as a constant.
        macro_rules! emit_rtti {
            ($class:expr) => {{
                let text = self.checker.class_rtti($class, mode);
                let t = self.temp(ret.clone());
                match ret {
                    Type::Int => {
                        let value: i64 = text.parse().unwrap_or(0);
                        self.emit(Inst::ConstInt(t, value));
                    }
                    Type::Bool => {
                        self.emit(Inst::ConstBool(t, text == "true"));
                    }
                    _ => {
                        self.emit(Inst::ConstStr(t, text));
                    }
                }
                t
            }};
        }
        let in_hierarchy = self
            .checker
            .classes
            .get(&static_name)
            .map(|c| c.in_hierarchy)
            .unwrap_or(false);
        if !in_hierarchy {
            let t = emit_rtti!(&static_name);
            return (t, ret);
        }
        let id_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(id_t, value_t, 0, Type::Int));
        let result = self.new_local(ret.clone());
        let end_l = self.label("class_name_end");
        for class in self.checker.class_subtree(&static_name) {
            let id = self.checker.classes[&class].id;
            let id_const = self.const_int(id);
            let eq = self.cmp(BinOp::Eq, id_t, id_const, &Type::Int);
            let hit_l = self.label("class_name_hit");
            let next_l = self.label("class_name_next");
            self.emit(Inst::BrCond(eq, hit_l.clone(), next_l.clone()));
            self.emit(Inst::Label(hit_l));
            let value_t = emit_rtti!(&class);
            self.emit(Inst::StoreLocal(result, value_t));
            self.emit(Inst::Br(end_l.clone()));
            self.emit(Inst::Label(next_l));
        }
        let fallback = emit_rtti!(&static_name);
        self.emit(Inst::StoreLocal(result, fallback));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(end_l));
        let t = self.temp(ret.clone());
        self.emit(Inst::LoadLocal(t, result));
        (t, ret)
    }

    fn generic_call(&mut self, span: Span, name: &str, args: &[Expr]) -> (Temp, Type) {
        let (template, arg_tys) = self
            .checker
            .call_instantiations
            .get(&(span.line, span.col, name.to_string()))
            .cloned()
            .unwrap_or_else(|| (name.to_string(), Vec::new()));
        // Closure29-d: a generic trait method called
        // through a bound with explicit type arguments
        // records a `$trait$Trait$method` template; the
        // concrete owner is the receiver's type here.
        let template = if template.starts_with("$trait$") {
            let method = template.rsplit('$').next().unwrap_or("").to_string();
            match args
                .first()
                .and_then(|a| self.guess_ty(a))
                .map(|t| t.deref_ty())
            {
                Some(Type::Named(owner)) => format!("{owner}${method}"),
                _ => template,
            }
        } else {
            template
        };
        if name == "$reflect$typecheck" {
            // Closure24: the wrapper only carried
            // reflection type arguments for the
            // checker; lower the reflection result.
            return self.expr(&args[0], None);
        }
        if template == "$spread_concat" {
            // Concatenate two lists preserving order and
            // ownership: pop each into a reverse buffer,
            // then pop that into the result. Runtime list
            // values are untyped pointers; element type is
            // tracked in temp_types from the arguments.
            let (a_t, a_ty) = self.expr(&args[0], None);
            let (b_t, _) = self.expr(&args[1], Some(&a_ty));
            let out_t = self.temp(a_ty.clone());
            self.emit(Inst::RtCall(out_t, "yev_rt_list_new", vec![], a_ty.clone()));
            for src_t in [a_t, b_t] {
                let rev_t = self.temp(a_ty.clone());
                self.emit(Inst::RtCall(rev_t, "yev_rt_list_new", vec![], a_ty.clone()));
                for (from_t, into_t) in [(src_t, rev_t), (rev_t, out_t)] {
                    let head = self.label("spread_head");
                    let body_l = self.label("spread_body");
                    let end_l = self.label("spread_end");
                    self.emit(Inst::Br(head.clone()));
                    self.emit(Inst::Label(head.clone()));
                    let len_t = self.temp(Type::Int);
                    self.emit(Inst::RtCall(
                        len_t,
                        "yev_rt_list_len",
                        vec![from_t],
                        Type::Int,
                    ));
                    let zero = self.const_int(0);
                    let cond = self.cmp(BinOp::Gt, len_t, zero, &Type::Int);
                    self.emit(Inst::BrCond(cond, body_l.clone(), end_l.clone()));
                    self.emit(Inst::Label(body_l));
                    let elem_ty = match &a_ty {
                        Type::List(elem) => (**elem).clone(),
                        _ => Type::Int,
                    };
                    let opt_ty = Type::Option(Box::new(elem_ty.clone()));
                    let popped = self.temp(opt_ty.clone());
                    self.emit(Inst::RtCall(
                        popped,
                        "yev_rt_list_pop",
                        vec![from_t],
                        opt_ty,
                    ));
                    // Option box: tag at 0, payload at 1.
                    let payload = self.temp(elem_ty.clone());
                    self.emit(Inst::FieldLoad(payload, popped, 1, elem_ty));
                    let unit_t = self.temp(Type::Unit);
                    self.emit(Inst::RtCall(
                        unit_t,
                        "yev_rt_list_push",
                        vec![into_t, payload],
                        Type::Unit,
                    ));
                    self.emit(Inst::Br(head));
                    self.emit(Inst::Label(end_l));
                }
            }
            return (out_t, a_ty);
        }
        if template == "channel" {
            let elem = arg_tys
                .first()
                .map(|t| crate::checker::subst_type(t, &self.subst))
                .unwrap_or(Type::Int);
            return self.channel_new(elem, args);
        }
        if template == "downcast" || template == "is_a" {
            let target = arg_tys.first().cloned().unwrap_or(Type::Error);
            return self.cast_builtin(&template, &target, args);
        }
        let concrete_tys: Vec<Type> = arg_tys
            .iter()
            .map(|t| crate::checker::subst_type(t, &self.subst))
            .collect();
        let mangled = format!(
            "{}${}",
            template,
            concrete_tys
                .iter()
                .map(crate::checker::type_code)
                .collect::<Vec<_>>()
                .join("$")
        );
        if !self.checker.fns.contains_key(&mangled) {
            if let Some(tpl) = self.checker.generic_fns.get(&template).cloned() {
                let subst: HashMap<String, Type> = tpl
                    .type_params
                    .iter()
                    .map(|(n, _)| n.clone())
                    .zip(concrete_tys.iter().cloned())
                    .collect();
                let template_sig = self.checker.fns.get(&template).cloned().unwrap();
                let sig = crate::checker::FnSig {
                    params: template_sig
                        .params
                        .iter()
                        .map(|t| crate::checker::subst_type(t, &subst))
                        .collect(),
                    ret: crate::checker::subst_type(&template_sig.ret, &subst),
                    is_async: template_sig.is_async,
                };
                self.checker.fns.insert(mangled.clone(), sig);
                if self.checker.instantiations.len() < 512 {
                    self.checker
                        .instantiations
                        .push((tpl, mangled.clone(), subst));
                }
            }
        }
        let sig = self.checker.fns.get(&mangled).cloned().unwrap();
        let mut arg_temps = Vec::new();
        for (arg, pty) in args.iter().zip(sig.params.iter()) {
            arg_temps.push(self.expr(arg, Some(pty)).0);
        }
        if sig.is_async {
            let captures: Vec<(Temp, Type)> = arg_temps
                .into_iter()
                .zip(sig.params.iter().cloned())
                .collect();
            let ret = sig.ret.clone();
            return self.spawn_wrapped(captures, ret, |names| direct_call_expr(&mangled, names));
        }
        let t = self.temp(sig.ret.clone());
        self.emit(Inst::Call(
            t,
            mangled,
            arg_temps,
            sig.params.clone(),
            sig.ret.clone(),
        ));
        (t, sig.ret)
    }

    /// Constant temp of an integer type from an i128 value
    /// (slot representation; the value must fit the type).
    fn const_typed_int(&mut self, ty: &Type, value: i128) -> Temp {
        let t = self.temp(ty.clone());
        self.emit(Inst::ConstInt(t, value as i64));
        t
    }

    /// `cond ? then_t : else_t` through a local; both temps must
    /// already be computed (pure values only).
    fn select(&mut self, cond: Temp, then_t: Temp, else_t: Temp, ty: &Type) -> Temp {
        let result = self.new_local(ty.clone());
        let then_l = self.label("select_then");
        let else_l = self.label("select_else");
        let end_l = self.label("select_end");
        self.emit(Inst::BrCond(cond, then_l.clone(), else_l.clone()));
        self.emit(Inst::Label(then_l));
        self.emit(Inst::StoreLocal(result, then_t));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(else_l));
        self.emit(Inst::StoreLocal(result, else_t));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(end_l));
        let t = self.temp(ty.clone());
        self.emit(Inst::LoadLocal(t, result));
        t
    }

    fn cmp(&mut self, op: BinOp, a: Temp, b: Temp, ty: &Type) -> Temp {
        let t = self.temp(Type::Bool);
        self.emit(Inst::Bin(t, op, a, b, ty.clone()));
        t
    }

    /// Option<T> box: tag 1 + payload for Some, tag 0 for None.
    fn option_box(&mut self, payload: Option<Temp>, elem: &Type) -> Temp {
        let ty = Type::Option(Box::new(elem.clone()));
        let box_t = self.temp(ty);
        self.emit(Inst::AllocBox(box_t, 2));
        let tag = self.const_int(if payload.is_some() { 1 } else { 0 });
        self.emit(Inst::FieldStore(box_t, 0, tag));
        if let Some(v) = payload {
            self.emit(Inst::FieldStore(box_t, 1, v));
        }
        box_t
    }

    /// Closure50-a: comparison of two boxed 128-bit values
    /// (for-range bounds, pattern bounds and numeric methods
    /// all share this; a scalar `Bin` on a 128-bit type would
    /// compare box pointers).
    fn cmp_boxed128(&mut self, op: BinOp, a: Temp, b: Temp, ty: &Type) -> Temp {
        let signed = *ty == Type::Int128;
        let a = self.unbox128(a);
        let b = self.unbox128(b);
        self.cmp128(op, a, b, signed)
    }

    /// Boxed 128-bit constant from its two words.
    fn const_boxed128(&mut self, lo: i64, hi: i64, ty: &Type) -> Temp {
        let lo_t = self.const_int(lo);
        let hi_t = self.const_int(hi);
        self.box128(lo_t, hi_t, ty.clone())
    }

    /// Closure50-a: overflow predicate for a 128-bit
    /// add/sub/mul whose wrapped result is `r`.
    fn overflow128(
        &mut self,
        op: BinOp,
        a: (Temp, Temp),
        b: (Temp, Temp),
        signed: bool,
        r: (Temp, Temp),
    ) -> Temp {
        let bool_bin = |this: &mut Self, op: BinOp, x: Temp, y: Temp| {
            let t = this.temp(Type::Bool);
            this.emit(Inst::Bin(t, op, x, y, Type::Bool));
            t
        };
        match op {
            BinOp::Add if signed => {
                let sa = self.sign128(a);
                let sb = self.sign128(b);
                let sr = self.sign128(r);
                let same = bool_bin(self, BinOp::Eq, sa, sb);
                let diff = bool_bin(self, BinOp::NotEq, sr, sa);
                bool_bin(self, BinOp::And, same, diff)
            }
            BinOp::Add => self.cmp128(BinOp::Lt, r, a, false),
            BinOp::Sub if signed => {
                let sa = self.sign128(a);
                let sb = self.sign128(b);
                let sr = self.sign128(r);
                let diff_sign = bool_bin(self, BinOp::NotEq, sa, sb);
                let diff = bool_bin(self, BinOp::NotEq, sr, sa);
                bool_bin(self, BinOp::And, diff_sign, diff)
            }
            BinOp::Sub => self.cmp128(BinOp::Gt, r, a, false),
            // Mul: r / a != b (a != 0), plus the -1 * MIN
            // corner the division cannot see (same check as
            // the checked `*` operator in i128_binary).
            _ => {
                let result_id = self.new_local(Type::Bool);
                let false_t = self.const_bool(false);
                self.emit(Inst::StoreLocal(result_id, false_t));
                let zero = self.const_int(0);
                let a_zero = self.cmp128(BinOp::Eq, a, (zero, zero), false);
                let check_l = self.label("i128_method_mul_check");
                let done_l = self.label("i128_method_mul_done");
                self.emit(Inst::BrCond(a_zero, done_l.clone(), check_l.clone()));
                self.emit(Inst::Label(check_l));
                let (q, _) = self.divmod128(r, a, signed);
                let mut bad = self.cmp128(BinOp::NotEq, q, b, false);
                if signed {
                    let neg_one = self.const_int(-1);
                    let a_neg_one = self.cmp128(BinOp::Eq, a, (neg_one, neg_one), false);
                    let z = self.const_int(0);
                    let min_hi = self.const_int(i64::MIN);
                    let b_min = self.cmp128(BinOp::Eq, b, (z, min_hi), false);
                    let corner = bool_bin(self, BinOp::And, a_neg_one, b_min);
                    bad = bool_bin(self, BinOp::Or, bad, corner);
                }
                self.emit(Inst::StoreLocal(result_id, bad));
                self.emit(Inst::Br(done_l.clone()));
                self.emit(Inst::Label(done_l));
                let t = self.temp(Type::Bool);
                self.emit(Inst::LoadLocal(t, result_id));
                t
            }
        }
    }

    /// Closure50-a: builtin numeric methods on Int128/UInt128.
    /// The checker always accepted them (num_method_ret), but
    /// the generic lowering emitted scalar Bin/BinWrap/
    /// BinOverflow on the box pointer, which failed to
    /// assemble (`cmp rax, <i128::MAX>`). Semantics match the
    /// scalar methods: wrapping reduces modulo 2^128,
    /// saturating clamps, checked returns Option (None on
    /// overflow, division by zero, and MIN / -1 or MIN % -1),
    /// abs(MIN) panics.
    fn num_method_128(
        &mut self,
        base_t: Temp,
        ty: &Type,
        method: NumMethod,
        arg_t: Option<Temp>,
        ret: &Type,
    ) -> Temp {
        let signed = *ty == Type::Int128;
        let a = self.unbox128(base_t);
        let b = arg_t.map(|t| self.unbox128(t));
        let wrapped_parts = |this: &mut Self, op: BinOp| -> (Temp, Temp) {
            let b = b.expect("binary numeric method");
            match op {
                BinOp::Add => this.add128(a, b),
                BinOp::Sub => this.sub128(a, b),
                _ => this.mul128(a, b),
            }
        };
        match method {
            NumMethod::Wrapping(op) => {
                let r = wrapped_parts(self, op);
                self.box128(r.0, r.1, ty.clone())
            }
            NumMethod::WrappingNeg => {
                let r = self.neg128(a);
                self.box128(r.0, r.1, ty.clone())
            }
            NumMethod::Saturating(op) => {
                let b = b.expect("binary numeric method");
                let r = wrapped_parts(self, op);
                let overflow = self.overflow128(op, a, b, signed, r);
                let wrapped = self.box128(r.0, r.1, ty.clone());
                // Clamp direction: the sign of the true result.
                let clamp = if signed {
                    let zero = self.const_int(0);
                    let positive = match op {
                        BinOp::Add => self.cmp128(BinOp::Ge, b, (zero, zero), true),
                        BinOp::Sub => self.cmp128(BinOp::Le, b, (zero, zero), true),
                        _ => {
                            let a_neg = self.sign128(a);
                            let b_neg = self.sign128(b);
                            let t = self.temp(Type::Bool);
                            self.emit(Inst::Bin(t, BinOp::Eq, a_neg, b_neg, Type::Bool));
                            t
                        }
                    };
                    let max = self.const_boxed128(-1, i64::MAX, ty);
                    let min = self.const_boxed128(0, i64::MIN, ty);
                    self.select(positive, max, min, ty)
                } else if op == BinOp::Sub {
                    self.const_boxed128(0, 0, ty)
                } else {
                    self.const_boxed128(-1, -1, ty)
                };
                self.select(overflow, clamp, wrapped, ty)
            }
            NumMethod::Checked(op) => {
                let b = b.expect("binary numeric method");
                // divmod128 panics on a zero divisor, so the
                // quotient is computed only on the not-bad
                // branch (like the scalar checked lowering).
                let bad = if matches!(op, BinOp::Div | BinOp::Mod) {
                    let zero = self.const_int(0);
                    let is_zero = self.cmp128(BinOp::Eq, b, (zero, zero), false);
                    if signed {
                        let z = self.const_int(0);
                        let min_hi = self.const_int(i64::MIN);
                        let is_min = self.cmp128(BinOp::Eq, a, (z, min_hi), false);
                        let neg_one = self.const_int(-1);
                        let is_neg_one = self.cmp128(BinOp::Eq, b, (neg_one, neg_one), false);
                        let both = self.temp(Type::Bool);
                        self.emit(Inst::Bin(both, BinOp::And, is_min, is_neg_one, Type::Bool));
                        let bad = self.temp(Type::Bool);
                        self.emit(Inst::Bin(bad, BinOp::Or, is_zero, both, Type::Bool));
                        bad
                    } else {
                        is_zero
                    }
                } else {
                    let r = wrapped_parts(self, op);
                    self.overflow128(op, a, b, signed, r)
                };
                let result_id = self.new_local(ret.clone());
                let none_l = self.label("checked128_none");
                let some_l = self.label("checked128_some");
                let end_l = self.label("checked128_end");
                self.emit(Inst::BrCond(bad, none_l.clone(), some_l.clone()));
                self.emit(Inst::Label(some_l));
                let value = if matches!(op, BinOp::Div | BinOp::Mod) {
                    let (q, r) = self.divmod128(a, b, signed);
                    let v = if op == BinOp::Div { q } else { r };
                    self.box128(v.0, v.1, ty.clone())
                } else {
                    let r = wrapped_parts(self, op);
                    self.box128(r.0, r.1, ty.clone())
                };
                let some_box = self.option_box(Some(value), ty);
                self.emit(Inst::StoreLocal(result_id, some_box));
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(none_l));
                let none_box = self.option_box(None, ty);
                self.emit(Inst::StoreLocal(result_id, none_box));
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(end_l));
                let t = self.temp(ret.clone());
                self.emit(Inst::LoadLocal(t, result_id));
                t
            }
            NumMethod::CheckedNeg => {
                let bad = if signed {
                    let z = self.const_int(0);
                    let min_hi = self.const_int(i64::MIN);
                    self.cmp128(BinOp::Eq, a, (z, min_hi), false)
                } else {
                    let zero = self.const_int(0);
                    let is_zero = self.cmp128(BinOp::Eq, a, (zero, zero), false);
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::Not(t, is_zero));
                    t
                };
                let r = self.neg128(a);
                let value = self.box128(r.0, r.1, ty.clone());
                let some_box = self.option_box(Some(value), ty);
                let none_box = self.option_box(None, ty);
                self.select(bad, none_box, some_box, ret)
            }
            NumMethod::Abs => {
                let z = self.const_int(0);
                let min_hi = self.const_int(i64::MIN);
                let is_min = self.cmp128(BinOp::Eq, a, (z, min_hi), false);
                self.panic_if(is_min, "integer overflow");
                let neg = self.sign128(a);
                let r = self.neg128(a);
                let negated = self.box128(r.0, r.1, ty.clone());
                self.select(neg, negated, base_t, ty)
            }
            NumMethod::Min | NumMethod::Max => {
                let arg_t = arg_t.expect("binary numeric method");
                let op = if method == NumMethod::Min {
                    BinOp::Le
                } else {
                    BinOp::Ge
                };
                let a_wins = self.cmp_boxed128(op, base_t, arg_t, ty);
                self.select(a_wins, base_t, arg_t, ty)
            }
            // is_nan/is_infinite/is_finite are rejected for
            // integer receivers by the checker.
            _ => self.const_bool(false),
        }
    }

    /// Closure50-a: builtin numeric methods on Float16.
    /// The checker always accepted them, but the generic
    /// lowering emitted Float64 constants and a scalar Neg
    /// on the binary16 bit pattern: `abs()` panicked the
    /// compiler ("signed integer") and `is_nan()` compared
    /// bits, so NaN reported false. Widen to Float, apply
    /// the Float semantics (NaN ignored by min/max), narrow
    /// back.
    fn num_method_f16(&mut self, base_t: Temp, method: NumMethod, arg_t: Option<Temp>) -> Temp {
        let a = self.f16_to_float(base_t);
        let b = arg_t.map(|t| self.f16_to_float(t));
        let zero = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(zero, 0.0));
        match method {
            NumMethod::Abs => {
                let neg = self.temp(Type::Float);
                self.emit(Inst::Neg(neg, a, Type::Float));
                let is_neg = self.cmp(BinOp::Lt, a, zero, &Type::Float);
                // -0.0 is not < 0.0 but must become 0.0; its
                // reciprocal is -inf, which exposes the sign
                // (same trick as the Float/Float32 abs).
                let one = self.temp(Type::Float);
                self.emit(Inst::ConstFloat(one, 1.0));
                let recip = self.temp(Type::Float);
                self.emit(Inst::Bin(recip, BinOp::Div, one, a, Type::Float));
                let recip_neg = self.cmp(BinOp::Lt, recip, zero, &Type::Float);
                let sign_neg = self.temp(Type::Bool);
                self.emit(Inst::Bin(
                    sign_neg,
                    BinOp::Or,
                    is_neg,
                    recip_neg,
                    Type::Bool,
                ));
                let picked = self.select(sign_neg, neg, a, &Type::Float);
                self.float_to_f16(picked)
            }
            NumMethod::Min | NumMethod::Max => {
                let b = b.expect("binary numeric method");
                let a_nan = self.cmp(BinOp::NotEq, a, a, &Type::Float);
                let b_nan = self.cmp(BinOp::NotEq, b, b, &Type::Float);
                let op = if method == NumMethod::Min {
                    BinOp::Le
                } else {
                    BinOp::Ge
                };
                let a_wins = self.cmp(op, a, b, &Type::Float);
                let normal = self.select(a_wins, a, b, &Type::Float);
                let not_b_nan = self.select(b_nan, a, normal, &Type::Float);
                let picked = self.select(a_nan, b, not_b_nan, &Type::Float);
                self.float_to_f16(picked)
            }
            NumMethod::IsNan => self.cmp(BinOp::NotEq, a, a, &Type::Float),
            NumMethod::IsInfinite | NumMethod::IsFinite => {
                let inf = self.temp(Type::Float);
                self.emit(Inst::ConstFloat(inf, f64::INFINITY));
                let neg_inf = self.temp(Type::Float);
                self.emit(Inst::ConstFloat(neg_inf, f64::NEG_INFINITY));
                let is_inf = self.cmp(BinOp::Eq, a, inf, &Type::Float);
                let is_neg_inf = self.cmp(BinOp::Eq, a, neg_inf, &Type::Float);
                let infinite = self.temp(Type::Bool);
                self.emit(Inst::Bin(
                    infinite,
                    BinOp::Or,
                    is_inf,
                    is_neg_inf,
                    Type::Bool,
                ));
                if method == NumMethod::IsInfinite {
                    infinite
                } else {
                    let nan = self.cmp(BinOp::NotEq, a, a, &Type::Float);
                    let not_finite = self.temp(Type::Bool);
                    self.emit(Inst::Bin(not_finite, BinOp::Or, infinite, nan, Type::Bool));
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::Not(t, not_finite));
                    t
                }
            }
            // wrapping/saturating/checked are rejected for
            // float receivers by the checker.
            _ => self.const_bool(false),
        }
    }

    /// Lower a builtin numeric method call. The checker has
    /// already validated receiver, arity and argument type.
    fn num_method_call(
        &mut self,
        base_t: Temp,
        ty: &Type,
        method: NumMethod,
        args: &[Expr],
    ) -> (Temp, Type) {
        let ret = num_method_ret(ty, method).expect("validated by checker");
        let arg_t = if num_method_takes_arg(method) {
            Some(self.expr(&args[0], Some(ty)).0)
        } else {
            None
        };
        // Closure50-a: wide receivers have their own lowering
        // (boxed 128-bit / binary16 bit pattern).
        if matches!(ty, Type::Int128 | Type::UInt128) {
            return (self.num_method_128(base_t, ty, method, arg_t, &ret), ret);
        }
        if *ty == Type::Float16 {
            return (self.num_method_f16(base_t, method, arg_t), ret);
        }
        let result = match method {
            NumMethod::Wrapping(op) => {
                let t = self.temp(ty.clone());
                self.emit(Inst::BinWrap(t, op, base_t, arg_t.unwrap(), ty.clone()));
                t
            }
            NumMethod::WrappingNeg => {
                let zero = self.const_typed_int(ty, 0);
                let t = self.temp(ty.clone());
                self.emit(Inst::BinWrap(t, BinOp::Sub, zero, base_t, ty.clone()));
                t
            }
            NumMethod::Saturating(op) => {
                let arg = arg_t.unwrap();
                let wrapped = self.temp(ty.clone());
                self.emit(Inst::BinWrap(wrapped, op, base_t, arg, ty.clone()));
                let overflow = self.temp(Type::Bool);
                self.emit(Inst::BinOverflow(overflow, op, base_t, arg, ty.clone()));
                let (min, max) = ty.int_range().expect("integer receiver");
                // Clamp direction: the sign of the true result.
                let clamp = if ty.is_signed_int() {
                    let zero = self.const_typed_int(ty, 0);
                    let positive = match op {
                        BinOp::Add => self.cmp(BinOp::Ge, arg, zero, ty),
                        BinOp::Sub => self.cmp(BinOp::Le, arg, zero, ty),
                        // Mul: same signs (or zero) overflow upward.
                        _ => {
                            let a_neg = self.cmp(BinOp::Lt, base_t, zero, ty);
                            let b_neg = self.cmp(BinOp::Lt, arg, zero, ty);
                            let t = self.temp(Type::Bool);
                            self.emit(Inst::Bin(t, BinOp::Eq, a_neg, b_neg, Type::Bool));
                            t
                        }
                    };
                    let max_t = self.const_typed_int(ty, max);
                    let min_t = self.const_typed_int(ty, min);
                    self.select(positive, max_t, min_t, ty)
                } else {
                    // Unsigned: add/mul clamp to MAX, sub to 0.
                    self.const_typed_int(ty, if op == BinOp::Sub { min } else { max })
                };
                self.select(overflow, clamp, wrapped, ty)
            }
            NumMethod::Checked(op) => {
                let arg = arg_t.unwrap();
                let result_local = self.new_local(ret.clone());
                let none_l = self.label("checked_none");
                let some_l = self.label("checked_some");
                let end_l = self.label("checked_end");
                if matches!(op, BinOp::Div | BinOp::Mod) {
                    // None on division by zero and MIN / -1.
                    let zero = self.const_typed_int(ty, 0);
                    let is_zero = self.cmp(BinOp::Eq, arg, zero, ty);
                    let bad_l = self.label("checked_bad");
                    let ok_l = self.label("checked_ok");
                    self.emit(Inst::BrCond(is_zero, none_l.clone(), bad_l.clone()));
                    self.emit(Inst::Label(bad_l));
                    if ty.is_signed_int() {
                        let (min, _) = ty.int_range().expect("integer receiver");
                        let min_t = self.const_typed_int(ty, min);
                        let neg_one = self.const_typed_int(ty, -1);
                        let is_min = self.cmp(BinOp::Eq, base_t, min_t, ty);
                        let is_neg_one = self.cmp(BinOp::Eq, arg, neg_one, ty);
                        let both = self.temp(Type::Bool);
                        self.emit(Inst::Bin(both, BinOp::And, is_min, is_neg_one, Type::Bool));
                        self.emit(Inst::BrCond(both, none_l.clone(), ok_l.clone()));
                    } else {
                        self.emit(Inst::Br(ok_l.clone()));
                    }
                    self.emit(Inst::Label(ok_l));
                    self.emit(Inst::Br(some_l.clone()));
                } else {
                    let overflow = self.temp(Type::Bool);
                    self.emit(Inst::BinOverflow(overflow, op, base_t, arg, ty.clone()));
                    self.emit(Inst::BrCond(overflow, none_l.clone(), some_l.clone()));
                }
                self.emit(Inst::Label(some_l));
                let value = self.temp(ty.clone());
                if matches!(op, BinOp::Div | BinOp::Mod) {
                    self.emit(Inst::Bin(value, op, base_t, arg, ty.clone()));
                } else {
                    self.emit(Inst::BinWrap(value, op, base_t, arg, ty.clone()));
                }
                let some_box = self.option_box(Some(value), ty);
                self.emit(Inst::StoreLocal(result_local, some_box));
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(none_l));
                let none_box = self.option_box(None, ty);
                self.emit(Inst::StoreLocal(result_local, none_box));
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(end_l));
                let t = self.temp(ret.clone());
                self.emit(Inst::LoadLocal(t, result_local));
                t
            }
            NumMethod::CheckedNeg => {
                let (min, _) = ty.int_range().expect("integer receiver");
                let result_local = self.new_local(ret.clone());
                let none_l = self.label("checked_neg_none");
                let some_l = self.label("checked_neg_some");
                let end_l = self.label("checked_neg_end");
                if ty.is_signed_int() {
                    let min_t = self.const_typed_int(ty, min);
                    let is_min = self.cmp(BinOp::Eq, base_t, min_t, ty);
                    self.emit(Inst::BrCond(is_min, none_l.clone(), some_l.clone()));
                } else {
                    let zero = self.const_typed_int(ty, 0);
                    let is_zero = self.cmp(BinOp::Eq, base_t, zero, ty);
                    self.emit(Inst::BrCond(is_zero, some_l.clone(), none_l.clone()));
                }
                self.emit(Inst::Label(some_l));
                let zero = self.const_typed_int(ty, 0);
                let value = self.temp(ty.clone());
                self.emit(Inst::BinWrap(value, BinOp::Sub, zero, base_t, ty.clone()));
                let some_box = self.option_box(Some(value), ty);
                self.emit(Inst::StoreLocal(result_local, some_box));
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(none_l));
                let none_box = self.option_box(None, ty);
                self.emit(Inst::StoreLocal(result_local, none_box));
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(end_l));
                let t = self.temp(ret.clone());
                self.emit(Inst::LoadLocal(t, result_local));
                t
            }
            NumMethod::Abs => {
                if ty.is_float() {
                    // Clear the sign bit via conditional negation;
                    // abs(NaN) is NaN, abs(-0.0) is 0.0.
                    let zero = self.temp(ty.clone());
                    if *ty == Type::Float32 {
                        self.emit(Inst::ConstFloat32(zero, 0.0));
                    } else {
                        self.emit(Inst::ConstFloat(zero, 0.0));
                    }
                    let neg = self.temp(ty.clone());
                    self.emit(Inst::Neg(neg, base_t, ty.clone()));
                    let is_neg = self.cmp(BinOp::Lt, base_t, zero, ty);
                    // -0.0 is not < 0.0 but must become 0.0; its
                    // reciprocal is -inf, which exposes the sign.
                    let one = self.temp(ty.clone());
                    if *ty == Type::Float32 {
                        self.emit(Inst::ConstFloat32(one, 1.0));
                    } else {
                        self.emit(Inst::ConstFloat(one, 1.0));
                    }
                    let recip = self.temp(ty.clone());
                    self.emit(Inst::Bin(recip, BinOp::Div, one, base_t, ty.clone()));
                    let recip_neg = self.cmp(BinOp::Lt, recip, zero, ty);
                    let sign_neg = self.temp(Type::Bool);
                    self.emit(Inst::Bin(
                        sign_neg,
                        BinOp::Or,
                        is_neg,
                        recip_neg,
                        Type::Bool,
                    ));
                    self.select(sign_neg, neg, base_t, ty)
                } else {
                    // Checked: abs(MIN) panics through Neg.
                    let zero = self.const_typed_int(ty, 0);
                    let neg = self.temp(ty.clone());
                    self.emit(Inst::Neg(neg, base_t, ty.clone()));
                    let is_neg = self.cmp(BinOp::Lt, base_t, zero, ty);
                    self.select(is_neg, neg, base_t, ty)
                }
            }
            NumMethod::Min | NumMethod::Max => {
                let arg = arg_t.unwrap();
                if ty.is_float() {
                    // NaN is ignored: min(NaN, x) == min(x, NaN) == x.
                    let a_nan = self.cmp(BinOp::NotEq, base_t, base_t, ty);
                    let b_nan = self.cmp(BinOp::NotEq, arg, arg, ty);
                    let op = if method == NumMethod::Min {
                        BinOp::Le
                    } else {
                        BinOp::Ge
                    };
                    let a_wins = self.cmp(op, base_t, arg, ty);
                    let normal = self.select(a_wins, base_t, arg, ty);
                    let not_b_nan = self.select(b_nan, base_t, normal, ty);
                    self.select(a_nan, arg, not_b_nan, ty)
                } else {
                    let op = if method == NumMethod::Min {
                        BinOp::Le
                    } else {
                        BinOp::Ge
                    };
                    let a_wins = self.cmp(op, base_t, arg, ty);
                    self.select(a_wins, base_t, arg, ty)
                }
            }
            NumMethod::IsNan => self.cmp(BinOp::NotEq, base_t, base_t, ty),
            NumMethod::IsInfinite | NumMethod::IsFinite => {
                let inf = self.temp(ty.clone());
                let neg_inf = self.temp(ty.clone());
                if *ty == Type::Float32 {
                    self.emit(Inst::ConstFloat32(inf, f32::INFINITY));
                    self.emit(Inst::ConstFloat32(neg_inf, f32::NEG_INFINITY));
                } else {
                    self.emit(Inst::ConstFloat(inf, f64::INFINITY));
                    self.emit(Inst::ConstFloat(neg_inf, f64::NEG_INFINITY));
                }
                let is_inf = self.cmp(BinOp::Eq, base_t, inf, ty);
                let is_neg_inf = self.cmp(BinOp::Eq, base_t, neg_inf, ty);
                let infinite = self.temp(Type::Bool);
                self.emit(Inst::Bin(
                    infinite,
                    BinOp::Or,
                    is_inf,
                    is_neg_inf,
                    Type::Bool,
                ));
                if method == NumMethod::IsInfinite {
                    infinite
                } else {
                    let nan = self.cmp(BinOp::NotEq, base_t, base_t, ty);
                    let not_finite = self.temp(Type::Bool);
                    self.emit(Inst::Bin(not_finite, BinOp::Or, infinite, nan, Type::Bool));
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::Not(t, not_finite));
                    t
                }
            }
        };
        (result, ret)
    }

    /// `super(args);`: call the parent class's associated
    /// `new`, keep the result for the returned literal's
    /// missing inherited fields, and in a method assign the
    /// inherited fields into `self` (base reinitialization).
    fn super_call(&mut self, args: &[Expr]) -> (Temp, Type) {
        let owner = self.self_type.clone().unwrap_or_default();
        let parent = self
            .checker
            .classes
            .get(&owner)
            .and_then(|info| info.parent.clone())
            .unwrap_or_default();
        let ctor =
            self.checker
                .lookup_method(&parent, "new")
                .and_then(
                    |(declaring, _, has_self)| {
                        if has_self {
                            None
                        } else {
                            Some(declaring)
                        }
                    },
                );
        if let Some(declaring) = ctor {
            if let Some((key, sig)) = self.ensure_method_lowered(&declaring, "new", &parent) {
                let mut arg_temps = Vec::new();
                for (arg, pty) in args.iter().zip(sig.params.iter()) {
                    arg_temps.push(self.expr(arg, Some(pty)).0);
                }
                let result_t = self.temp(sig.ret.clone());
                self.emit(Inst::Call(
                    result_t,
                    key,
                    arg_temps,
                    sig.params.clone(),
                    sig.ret.clone(),
                ));
                let local = self.new_local(sig.ret.clone());
                self.emit(Inst::StoreLocal(local, result_t));
                self.super_value = Some((local, parent.clone()));
                // Method context: assign inherited fields
                // into self. Parent layout is a prefix of
                // the subclass layout, so indices align.
                if let Some(self_info) = self.lookup("self") {
                    let self_t = self.temp(Type::Named(owner.clone()));
                    self.emit(Inst::LoadLocal(self_t, self_info.id));
                    if let Some(parent_info) = self.checker.structs.get(&parent).cloned() {
                        for (idx, (fname, fty)) in parent_info.fields.iter().enumerate() {
                            if fname == "$vtable" {
                                continue;
                            }
                            let vt = self.temp(fty.clone());
                            self.emit(Inst::FieldLoad(vt, result_t, idx, fty.clone()));
                            self.emit(Inst::FieldStore(self_t, idx, vt));
                        }
                    }
                }
            }
        } else {
            // No parent `new`: default inherited
            // initialization; the literal's defaults apply.
            self.super_value = Some((usize::MAX, parent));
        }
        let t = self.temp(Type::Unit);
        self.emit(Inst::ConstInt(t, 0));
        (t, Type::Unit)
    }

    // ---- Closure69-c: Arabic-safe String char API ----
    //
    // `len`/`slice`/`byte_at` and `for b in s` are
    // byte-based (kept for compatibility); these methods
    // count and index by Unicode codepoint ("char"), so
    // Arabic text is never split inside a multi-byte
    // character. Decoding mirrors std/text.yev
    // `text_decode_codepoint` exactly: a valid UTF-8
    // sequence is one char; any invalid byte (stray
    // continuation, overlong form, surrogate, value
    // above U+10FFFF, truncated sequence) is one char
    // whose codepoint is the byte value itself.
    // `is_valid_utf8` distinguishes the two cases.
    // Lowered inline over the existing byte runtime
    // calls, so x86-64 and AArch64 share one semantics
    // and no new runtime symbol is needed.

    fn sc_load(&mut self, id: Local) -> Temp {
        let t = self.temp(Type::Int);
        self.emit(Inst::LoadLocal(t, id));
        t
    }

    fn sc_store(&mut self, id: Local, v: Temp) {
        self.emit(Inst::StoreLocal(id, v));
    }

    fn sc_store_const(&mut self, id: Local, v: i64) {
        let t = self.const_int(v);
        self.sc_store(id, t);
    }

    fn sc_bin(&mut self, op: BinOp, a: Temp, b: Temp) -> Temp {
        let t = self.temp(Type::Int);
        self.emit(Inst::Bin(t, op, a, b, Type::Int));
        t
    }

    fn sc_bin_const(&mut self, op: BinOp, a: Temp, v: i64) -> Temp {
        let b = self.const_int(v);
        self.sc_bin(op, a, b)
    }

    fn sc_cmp(&mut self, op: BinOp, a: Temp, b: Temp) -> Temp {
        let t = self.temp(Type::Bool);
        self.emit(Inst::Bin(t, op, a, b, Type::Int));
        t
    }

    fn sc_cmp_const(&mut self, op: BinOp, a: Temp, v: i64) -> Temp {
        let b = self.const_int(v);
        self.sc_cmp(op, a, b)
    }

    fn sc_and(&mut self, a: Temp, b: Temp) -> Temp {
        let t = self.temp(Type::Bool);
        self.emit(Inst::Bin(t, BinOp::And, a, b, Type::Bool));
        t
    }

    fn sc_or(&mut self, a: Temp, b: Temp) -> Temp {
        let t = self.temp(Type::Bool);
        self.emit(Inst::Bin(t, BinOp::Or, a, b, Type::Bool));
        t
    }

    fn sc_byte_at(&mut self, base_t: Temp, idx_t: Temp) -> Temp {
        let t = self.temp(Type::Int);
        self.emit(Inst::RtCall(
            t,
            "yev_rt_string_byte_at",
            vec![base_t, idx_t],
            Type::Int,
        ));
        t
    }

    fn sc_str_len(&mut self, base_t: Temp) -> Temp {
        let t = self.temp(Type::Int);
        self.emit(Inst::RtCall(
            t,
            "yev_rt_string_len",
            vec![base_t],
            Type::Int,
        ));
        t
    }

    /// Decode the char at byte offset `at_id` (caller
    /// guarantees `at < len`) into `cp_id` / `step_id` /
    /// `valid_id`, with std/text.yev semantics above.
    #[allow(clippy::too_many_arguments)]
    fn sc_decode(
        &mut self,
        base_t: Temp,
        at_id: Local,
        len_id: Local,
        cp_id: Local,
        step_id: Local,
        valid_id: Local,
    ) {
        let b_id = self.new_local(Type::Int);
        let want_id = self.new_local(Type::Int);
        let acc_id = self.new_local(Type::Int);
        let at_t = self.sc_load(at_id);
        let b_t = self.sc_byte_at(base_t, at_t);
        self.sc_store(b_id, b_t);
        self.sc_store(cp_id, b_t);
        self.sc_store_const(step_id, 1);
        let ascii = self.sc_cmp_const(BinOp::Lt, b_t, 128);
        self.emit(Inst::StoreLocal(valid_id, ascii));
        self.sc_store_const(want_id, 1);
        self.sc_store(acc_id, b_t);
        let done_l = self.label("sc_dec_done");
        let invalid_l = self.label("sc_dec_invalid");
        // Classify the leading byte.
        let cls3_l = self.label("sc_dec_cls3");
        let cls4_l = self.label("sc_dec_cls4");
        let cls_done_l = self.label("sc_dec_cls_done");
        let b_t = self.sc_load(b_id);
        let ge = self.sc_cmp_const(BinOp::Ge, b_t, 194);
        let b_t = self.sc_load(b_id);
        let le = self.sc_cmp_const(BinOp::Le, b_t, 223);
        let is2 = self.sc_and(ge, le);
        let set2_l = self.label("sc_dec_set2");
        self.emit(Inst::BrCond(is2, set2_l.clone(), cls3_l.clone()));
        self.emit(Inst::Label(set2_l));
        self.sc_store_const(want_id, 2);
        let b_t = self.sc_load(b_id);
        let acc = self.sc_bin_const(BinOp::Sub, b_t, 192);
        self.sc_store(acc_id, acc);
        self.emit(Inst::Br(cls_done_l.clone()));
        self.emit(Inst::Label(cls3_l));
        let b_t = self.sc_load(b_id);
        let ge = self.sc_cmp_const(BinOp::Ge, b_t, 224);
        let b_t = self.sc_load(b_id);
        let le = self.sc_cmp_const(BinOp::Le, b_t, 239);
        let is3 = self.sc_and(ge, le);
        let set3_l = self.label("sc_dec_set3");
        self.emit(Inst::BrCond(is3, set3_l.clone(), cls4_l.clone()));
        self.emit(Inst::Label(set3_l));
        self.sc_store_const(want_id, 3);
        let b_t = self.sc_load(b_id);
        let acc = self.sc_bin_const(BinOp::Sub, b_t, 224);
        self.sc_store(acc_id, acc);
        self.emit(Inst::Br(cls_done_l.clone()));
        self.emit(Inst::Label(cls4_l));
        let b_t = self.sc_load(b_id);
        let ge = self.sc_cmp_const(BinOp::Ge, b_t, 240);
        let b_t = self.sc_load(b_id);
        let le = self.sc_cmp_const(BinOp::Le, b_t, 244);
        let is4 = self.sc_and(ge, le);
        let set4_l = self.label("sc_dec_set4");
        self.emit(Inst::BrCond(is4, set4_l.clone(), cls_done_l.clone()));
        self.emit(Inst::Label(set4_l));
        self.sc_store_const(want_id, 4);
        let b_t = self.sc_load(b_id);
        let acc = self.sc_bin_const(BinOp::Sub, b_t, 240);
        self.sc_store(acc_id, acc);
        self.emit(Inst::Br(cls_done_l.clone()));
        self.emit(Inst::Label(cls_done_l));
        // Single-byte char (ASCII or invalid lead): done.
        let want_t = self.sc_load(want_id);
        let single = self.sc_cmp_const(BinOp::Eq, want_t, 1);
        let multi_l = self.label("sc_dec_multi");
        self.emit(Inst::BrCond(single, done_l.clone(), multi_l.clone()));
        self.emit(Inst::Label(multi_l));
        // Truncated sequence at end of string: invalid.
        let at_t = self.sc_load(at_id);
        let want_t = self.sc_load(want_id);
        let end_t = self.sc_bin(BinOp::Add, at_t, want_t);
        let len_t = self.sc_load(len_id);
        let trunc = self.sc_cmp(BinOp::Gt, end_t, len_t);
        let cont_l = self.label("sc_dec_cont");
        self.emit(Inst::BrCond(trunc, invalid_l.clone(), cont_l.clone()));
        self.emit(Inst::Label(cont_l));
        // Continuation bytes.
        let i_id = self.new_local(Type::Int);
        self.sc_store_const(i_id, 1);
        let loop_l = self.label("sc_dec_loop");
        let body_l = self.label("sc_dec_body");
        let check_l = self.label("sc_dec_check");
        self.emit(Inst::Br(loop_l.clone()));
        self.emit(Inst::Label(loop_l.clone()));
        let i_t = self.sc_load(i_id);
        let want_t = self.sc_load(want_id);
        let more = self.sc_cmp(BinOp::Lt, i_t, want_t);
        self.emit(Inst::BrCond(more, body_l.clone(), check_l.clone()));
        self.emit(Inst::Label(body_l));
        let at_t = self.sc_load(at_id);
        let i_t = self.sc_load(i_id);
        let pos = self.sc_bin(BinOp::Add, at_t, i_t);
        let c_t = self.sc_byte_at(base_t, pos);
        let lo = self.sc_cmp_const(BinOp::Lt, c_t, 128);
        let hi = self.sc_cmp_const(BinOp::Gt, c_t, 191);
        let bad = self.sc_or(lo, hi);
        let ok_l = self.label("sc_dec_ok");
        self.emit(Inst::BrCond(bad, invalid_l.clone(), ok_l.clone()));
        self.emit(Inst::Label(ok_l));
        let acc_t = self.sc_load(acc_id);
        let acc64 = self.sc_bin_const(BinOp::Mul, acc_t, 64);
        let c64 = self.sc_bin_const(BinOp::Sub, c_t, 128);
        let acc = self.sc_bin(BinOp::Add, acc64, c64);
        self.sc_store(acc_id, acc);
        let i_t = self.sc_load(i_id);
        let i1 = self.sc_bin_const(BinOp::Add, i_t, 1);
        self.sc_store(i_id, i1);
        self.emit(Inst::Br(loop_l.clone()));
        self.emit(Inst::Label(check_l));
        // Overlong forms, surrogates, out of range.
        let want_t = self.sc_load(want_id);
        let w2 = self.sc_cmp_const(BinOp::Eq, want_t, 2);
        let acc_t = self.sc_load(acc_id);
        let small = self.sc_cmp_const(BinOp::Lt, acc_t, 128);
        let bad = self.sc_and(w2, small);
        let next_l = self.label("sc_dec_next3");
        self.emit(Inst::BrCond(bad, invalid_l.clone(), next_l.clone()));
        self.emit(Inst::Label(next_l));
        let want_t = self.sc_load(want_id);
        let w3 = self.sc_cmp_const(BinOp::Eq, want_t, 3);
        let acc_t = self.sc_load(acc_id);
        let small = self.sc_cmp_const(BinOp::Lt, acc_t, 2048);
        let bad = self.sc_and(w3, small);
        let next_l = self.label("sc_dec_next4");
        self.emit(Inst::BrCond(bad, invalid_l.clone(), next_l.clone()));
        self.emit(Inst::Label(next_l));
        let want_t = self.sc_load(want_id);
        let w4 = self.sc_cmp_const(BinOp::Eq, want_t, 4);
        let acc_t = self.sc_load(acc_id);
        let small = self.sc_cmp_const(BinOp::Lt, acc_t, 65536);
        let bad = self.sc_and(w4, small);
        let next_l = self.label("sc_dec_next_surr");
        self.emit(Inst::BrCond(bad, invalid_l.clone(), next_l.clone()));
        self.emit(Inst::Label(next_l));
        let acc_t = self.sc_load(acc_id);
        let ge = self.sc_cmp_const(BinOp::Ge, acc_t, 55296);
        let acc_t = self.sc_load(acc_id);
        let le = self.sc_cmp_const(BinOp::Le, acc_t, 57343);
        let surr = self.sc_and(ge, le);
        let next_l = self.label("sc_dec_next_range");
        self.emit(Inst::BrCond(surr, invalid_l.clone(), next_l.clone()));
        self.emit(Inst::Label(next_l));
        let acc_t = self.sc_load(acc_id);
        let big = self.sc_cmp_const(BinOp::Gt, acc_t, 1114111);
        let good_l = self.label("sc_dec_good");
        self.emit(Inst::BrCond(big, invalid_l.clone(), good_l.clone()));
        self.emit(Inst::Label(good_l));
        let acc_t = self.sc_load(acc_id);
        self.sc_store(cp_id, acc_t);
        let want_t = self.sc_load(want_id);
        self.sc_store(step_id, want_t);
        let true_t = self.const_bool(true);
        self.emit(Inst::StoreLocal(valid_id, true_t));
        self.emit(Inst::Br(done_l.clone()));
        self.emit(Inst::Label(invalid_l));
        let b_t = self.sc_load(b_id);
        self.sc_store(cp_id, b_t);
        self.sc_store_const(step_id, 1);
        let false_t = self.const_bool(false);
        self.emit(Inst::StoreLocal(valid_id, false_t));
        self.emit(Inst::Br(done_l.clone()));
        self.emit(Inst::Label(done_l));
    }

    /// Lower one closure69-c String char method.
    fn string_char_method(&mut self, base_t: Temp, method: &str, args: &[Expr]) -> (Temp, Type) {
        let len_id = self.new_local(Type::Int);
        let len_t = self.sc_str_len(base_t);
        self.sc_store(len_id, len_t);
        let at_id = self.new_local(Type::Int);
        let cp_id = self.new_local(Type::Int);
        let step_id = self.new_local(Type::Int);
        let valid_id = self.new_local(Type::Bool);
        match method {
            "char_count" | "is_valid_utf8" => {
                let count_id = self.new_local(Type::Int);
                self.sc_store_const(count_id, 0);
                let ok_id = self.new_local(Type::Bool);
                let true_t = self.const_bool(true);
                self.emit(Inst::StoreLocal(ok_id, true_t));
                self.sc_store_const(at_id, 0);
                let cond_l = self.label("sc_count_cond");
                let body_l = self.label("sc_count_body");
                let end_l = self.label("sc_count_end");
                self.emit(Inst::Br(cond_l.clone()));
                self.emit(Inst::Label(cond_l.clone()));
                let at_t = self.sc_load(at_id);
                let len_t = self.sc_load(len_id);
                let more = self.sc_cmp(BinOp::Lt, at_t, len_t);
                self.emit(Inst::BrCond(more, body_l.clone(), end_l.clone()));
                self.emit(Inst::Label(body_l));
                self.sc_decode(base_t, at_id, len_id, cp_id, step_id, valid_id);
                let v_t = self.temp(Type::Bool);
                self.emit(Inst::LoadLocal(v_t, valid_id));
                let ok_t = self.temp(Type::Bool);
                self.emit(Inst::LoadLocal(ok_t, ok_id));
                let both = self.sc_and(ok_t, v_t);
                self.emit(Inst::StoreLocal(ok_id, both));
                let count_t = self.sc_load(count_id);
                let next = self.sc_bin_const(BinOp::Add, count_t, 1);
                self.sc_store(count_id, next);
                let at_t = self.sc_load(at_id);
                let step_t = self.sc_load(step_id);
                let at_next = self.sc_bin(BinOp::Add, at_t, step_t);
                self.sc_store(at_id, at_next);
                self.emit(Inst::Br(cond_l.clone()));
                self.emit(Inst::Label(end_l));
                if method == "char_count" {
                    let t = self.sc_load(count_id);
                    (t, Type::Int)
                } else {
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::LoadLocal(t, ok_id));
                    (t, Type::Bool)
                }
            }
            "chars" => {
                let list_ty = Type::List(Box::new(Type::Char));
                let list_t = self.temp(list_ty.clone());
                self.emit(Inst::RtCall(
                    list_t,
                    "yev_rt_list_new",
                    vec![],
                    list_ty.clone(),
                ));
                let list_id = self.new_local(list_ty.clone());
                self.emit(Inst::StoreLocal(list_id, list_t));
                self.sc_store_const(at_id, 0);
                let cond_l = self.label("sc_chars_cond");
                let body_l = self.label("sc_chars_body");
                let end_l = self.label("sc_chars_end");
                self.emit(Inst::Br(cond_l.clone()));
                self.emit(Inst::Label(cond_l.clone()));
                let at_t = self.sc_load(at_id);
                let len_t = self.sc_load(len_id);
                let more = self.sc_cmp(BinOp::Lt, at_t, len_t);
                self.emit(Inst::BrCond(more, body_l.clone(), end_l.clone()));
                self.emit(Inst::Label(body_l));
                self.sc_decode(base_t, at_id, len_id, cp_id, step_id, valid_id);
                let cp_t = self.sc_load(cp_id);
                let ch_t = self.temp(Type::Char);
                self.emit(Inst::Convert(ch_t, cp_t, Type::Int, Type::Char));
                let cur_list = self.temp(list_ty.clone());
                self.emit(Inst::LoadLocal(cur_list, list_id));
                let pushed = self.temp(Type::Unit);
                self.emit(Inst::RtCall(
                    pushed,
                    "yev_rt_list_push",
                    vec![cur_list, ch_t],
                    Type::Unit,
                ));
                let at_t = self.sc_load(at_id);
                let step_t = self.sc_load(step_id);
                let at_next = self.sc_bin(BinOp::Add, at_t, step_t);
                self.sc_store(at_id, at_next);
                self.emit(Inst::Br(cond_l.clone()));
                self.emit(Inst::Label(end_l));
                let t = self.temp(list_ty.clone());
                self.emit(Inst::LoadLocal(t, list_id));
                (t, list_ty)
            }
            "char_at" | "first_char" | "last_char" => {
                let want_id = self.new_local(Type::Int);
                if method == "char_at" {
                    let (idx_t, _) = self.expr(&args[0], Some(&Type::Int));
                    self.sc_store(want_id, idx_t);
                } else {
                    self.sc_store_const(want_id, 0);
                }
                let idx_id = self.new_local(Type::Int);
                self.sc_store_const(idx_id, 0);
                let found_id = self.new_local(Type::Int);
                self.sc_store_const(found_id, 0);
                let result_id = self.new_local(Type::Int);
                self.sc_store_const(result_id, 0);
                self.sc_store_const(at_id, 0);
                let cond_l = self.label("sc_at_cond");
                let body_l = self.label("sc_at_body");
                let end_l = self.label("sc_at_end");
                self.emit(Inst::Br(cond_l.clone()));
                self.emit(Inst::Label(cond_l.clone()));
                let at_t = self.sc_load(at_id);
                let len_t = self.sc_load(len_id);
                let more = self.sc_cmp(BinOp::Lt, at_t, len_t);
                self.emit(Inst::BrCond(more, body_l.clone(), end_l.clone()));
                self.emit(Inst::Label(body_l));
                self.sc_decode(base_t, at_id, len_id, cp_id, step_id, valid_id);
                // Record this char when it is the wanted
                // index (char_at/first_char) or always
                // (last_char keeps overwriting).
                let idx_t = self.sc_load(idx_id);
                let want_t = self.sc_load(want_id);
                let hit = self.sc_cmp(BinOp::Eq, idx_t, want_t);
                let record_l = self.label("sc_at_record");
                let skip_l = self.label("sc_at_skip");
                if method == "last_char" {
                    self.emit(Inst::Br(record_l.clone()));
                } else {
                    self.emit(Inst::BrCond(hit, record_l.clone(), skip_l.clone()));
                }
                self.emit(Inst::Label(record_l));
                let cp_t = self.sc_load(cp_id);
                self.sc_store(result_id, cp_t);
                self.sc_store_const(found_id, 1);
                self.emit(Inst::Br(skip_l.clone()));
                self.emit(Inst::Label(skip_l));
                let idx_t = self.sc_load(idx_id);
                let next = self.sc_bin_const(BinOp::Add, idx_t, 1);
                self.sc_store(idx_id, next);
                let at_t = self.sc_load(at_id);
                let step_t = self.sc_load(step_id);
                let at_next = self.sc_bin(BinOp::Add, at_t, step_t);
                self.sc_store(at_id, at_next);
                self.emit(Inst::Br(cond_l.clone()));
                self.emit(Inst::Label(end_l));
                let ty = Type::Option(Box::new(Type::Char));
                let box_t = self.temp(ty.clone());
                self.emit(Inst::AllocBox(box_t, 2));
                let tag_t = self.sc_load(found_id);
                self.emit(Inst::FieldStore(box_t, 0, tag_t));
                let payload_t = self.sc_load(result_id);
                self.emit(Inst::FieldStore(box_t, 1, payload_t));
                (box_t, ty)
            }
            "slice_chars" => {
                let (a_t, _) = self.expr(&args[0], Some(&Type::Int));
                let (b_t, _) = self.expr(&args[1], Some(&Type::Int));
                let lo_id = self.new_local(Type::Int);
                let hi_id = self.new_local(Type::Int);
                self.sc_store(lo_id, a_t);
                self.sc_store(hi_id, b_t);
                // Pass 1: total char count.
                let total_id = self.new_local(Type::Int);
                self.sc_store_const(total_id, 0);
                let all_valid_id = self.new_local(Type::Bool);
                let true_t = self.const_bool(true);
                self.emit(Inst::StoreLocal(all_valid_id, true_t));
                self.sc_store_const(at_id, 0);
                let cond_l = self.label("sc_slice_cond");
                let body_l = self.label("sc_slice_body");
                let norm_l = self.label("sc_slice_norm");
                self.emit(Inst::Br(cond_l.clone()));
                self.emit(Inst::Label(cond_l.clone()));
                let at_t = self.sc_load(at_id);
                let len_t = self.sc_load(len_id);
                let more = self.sc_cmp(BinOp::Lt, at_t, len_t);
                self.emit(Inst::BrCond(more, body_l.clone(), norm_l.clone()));
                self.emit(Inst::Label(body_l));
                self.sc_decode(base_t, at_id, len_id, cp_id, step_id, valid_id);
                let v_t = self.temp(Type::Bool);
                self.emit(Inst::LoadLocal(v_t, valid_id));
                let ok_t = self.temp(Type::Bool);
                self.emit(Inst::LoadLocal(ok_t, all_valid_id));
                let both = self.sc_and(ok_t, v_t);
                self.emit(Inst::StoreLocal(all_valid_id, both));
                let total_t = self.sc_load(total_id);
                let next = self.sc_bin_const(BinOp::Add, total_t, 1);
                self.sc_store(total_id, next);
                let at_t = self.sc_load(at_id);
                let step_t = self.sc_load(step_id);
                let at_next = self.sc_bin(BinOp::Add, at_t, step_t);
                self.sc_store(at_id, at_next);
                self.emit(Inst::Br(cond_l.clone()));
                self.emit(Inst::Label(norm_l));
                // Python-style indices, like
                // std/text.yev text_slice_codepoints:
                // negative counts from the end, both
                // ends clamp, start >= end is "".
                for id in [lo_id, hi_id] {
                    let v_t = self.sc_load(id);
                    let neg = self.sc_cmp_const(BinOp::Lt, v_t, 0);
                    let fix_l = self.label("sc_slice_neg");
                    let clamp_l = self.label("sc_slice_clamp");
                    self.emit(Inst::BrCond(neg, fix_l.clone(), clamp_l.clone()));
                    self.emit(Inst::Label(fix_l));
                    let v_t = self.sc_load(id);
                    let total_t = self.sc_load(total_id);
                    let fixed = self.sc_bin(BinOp::Add, v_t, total_t);
                    self.sc_store(id, fixed);
                    self.emit(Inst::Br(clamp_l.clone()));
                    self.emit(Inst::Label(clamp_l));
                    let v_t = self.sc_load(id);
                    let neg = self.sc_cmp_const(BinOp::Lt, v_t, 0);
                    let zero_l = self.label("sc_slice_zero");
                    let hi_check_l = self.label("sc_slice_hicheck");
                    self.emit(Inst::BrCond(neg, zero_l.clone(), hi_check_l.clone()));
                    self.emit(Inst::Label(zero_l));
                    self.sc_store_const(id, 0);
                    self.emit(Inst::Br(hi_check_l.clone()));
                    self.emit(Inst::Label(hi_check_l));
                    let v_t = self.sc_load(id);
                    let total_t = self.sc_load(total_id);
                    let over = self.sc_cmp(BinOp::Gt, v_t, total_t);
                    let cap_l = self.label("sc_slice_cap");
                    let done_l = self.label("sc_slice_norm_done");
                    self.emit(Inst::BrCond(over, cap_l.clone(), done_l.clone()));
                    self.emit(Inst::Label(cap_l));
                    let total_t = self.sc_load(total_id);
                    self.sc_store(id, total_t);
                    self.emit(Inst::Br(done_l.clone()));
                    self.emit(Inst::Label(done_l));
                }
                // Invalid UTF-8: a byte slice at char
                // offsets can land on a continuation byte
                // (each invalid byte is its own char) and
                // the runtime slice would trap. Build the
                // result byte by byte instead; the bytes
                // are preserved exactly. Valid strings
                // take the single-slice path below.
                let ok_t = self.temp(Type::Bool);
                self.emit(Inst::LoadLocal(ok_t, all_valid_id));
                let build_l = self.label("sc_slice_build");
                let pass2_l = self.label("sc_slice_pass2");
                self.emit(Inst::BrCond(ok_t, pass2_l.clone(), build_l.clone()));
                self.emit(Inst::Label(build_l));
                let done_l = self.label("sc_slice_done");
                let out_id = self.new_local(Type::Str);
                let empty_t = self.temp(Type::Str);
                self.emit(Inst::ConstStr(empty_t, String::new()));
                self.emit(Inst::StoreLocal(out_id, empty_t));
                let bidx_id = self.new_local(Type::Int);
                self.sc_store_const(bidx_id, 0);
                self.sc_store_const(at_id, 0);
                let bcond_l = self.label("sc_slice_bcond");
                let bbody_l = self.label("sc_slice_bbody");
                let bend_l = self.label("sc_slice_bend");
                self.emit(Inst::Br(bcond_l.clone()));
                self.emit(Inst::Label(bcond_l.clone()));
                let at_t = self.sc_load(at_id);
                let len_t = self.sc_load(len_id);
                let more = self.sc_cmp(BinOp::Lt, at_t, len_t);
                self.emit(Inst::BrCond(more, bbody_l.clone(), bend_l.clone()));
                self.emit(Inst::Label(bbody_l));
                self.sc_decode(base_t, at_id, len_id, cp_id, step_id, valid_id);
                let idx_t = self.sc_load(bidx_id);
                let lo_t = self.sc_load(lo_id);
                let ge = self.sc_cmp(BinOp::Ge, idx_t, lo_t);
                let idx_t = self.sc_load(bidx_id);
                let hi_t = self.sc_load(hi_id);
                let lt = self.sc_cmp(BinOp::Lt, idx_t, hi_t);
                let in_range = self.sc_and(ge, lt);
                let take_l = self.label("sc_slice_take");
                let bstep_l = self.label("sc_slice_bstep");
                self.emit(Inst::BrCond(in_range, take_l.clone(), bstep_l.clone()));
                self.emit(Inst::Label(take_l));
                // Append this char's original bytes.
                let j_id = self.new_local(Type::Int);
                self.sc_store_const(j_id, 0);
                let jcond_l = self.label("sc_slice_jcond");
                let jbody_l = self.label("sc_slice_jbody");
                self.emit(Inst::Br(jcond_l.clone()));
                self.emit(Inst::Label(jcond_l.clone()));
                let j_t = self.sc_load(j_id);
                let step_t = self.sc_load(step_id);
                let jmore = self.sc_cmp(BinOp::Lt, j_t, step_t);
                self.emit(Inst::BrCond(jmore, jbody_l.clone(), bstep_l.clone()));
                self.emit(Inst::Label(jbody_l));
                let at_t = self.sc_load(at_id);
                let j_t = self.sc_load(j_id);
                let pos = self.sc_bin(BinOp::Add, at_t, j_t);
                let byte_t = self.sc_byte_at(base_t, pos);
                let piece_t = self.temp(Type::Str);
                self.emit(Inst::RtCall(
                    piece_t,
                    "yev_rt_byte_string",
                    vec![byte_t],
                    Type::Str,
                ));
                let cur_t = self.temp(Type::Str);
                self.emit(Inst::LoadLocal(cur_t, out_id));
                let joined_t = self.temp(Type::Str);
                self.emit(Inst::RtCall(
                    joined_t,
                    "yev_rt_string_concat",
                    vec![cur_t, piece_t],
                    Type::Str,
                ));
                self.emit(Inst::StoreLocal(out_id, joined_t));
                let j_t = self.sc_load(j_id);
                let j1 = self.sc_bin_const(BinOp::Add, j_t, 1);
                self.sc_store(j_id, j1);
                self.emit(Inst::Br(jcond_l.clone()));
                self.emit(Inst::Label(bstep_l));
                let idx_t = self.sc_load(bidx_id);
                let next = self.sc_bin_const(BinOp::Add, idx_t, 1);
                self.sc_store(bidx_id, next);
                let at_t = self.sc_load(at_id);
                let step_t = self.sc_load(step_id);
                let at_next = self.sc_bin(BinOp::Add, at_t, step_t);
                self.sc_store(at_id, at_next);
                self.emit(Inst::Br(bcond_l.clone()));
                self.emit(Inst::Label(bend_l));
                self.emit(Inst::Br(done_l.clone()));
                self.emit(Inst::Label(pass2_l));
                // Pass 2: byte offsets of lo and hi.
                let byte_lo_id = self.new_local(Type::Int);
                let byte_hi_id = self.new_local(Type::Int);
                self.sc_store_const(byte_lo_id, 0);
                let len_t = self.sc_load(len_id);
                self.sc_store(byte_hi_id, len_t);
                let idx_id = self.new_local(Type::Int);
                self.sc_store_const(idx_id, 0);
                self.sc_store_const(at_id, 0);
                let cond2_l = self.label("sc_slice2_cond");
                let body2_l = self.label("sc_slice2_body");
                let make_l = self.label("sc_slice_make");
                self.emit(Inst::Br(cond2_l.clone()));
                self.emit(Inst::Label(cond2_l.clone()));
                let at_t = self.sc_load(at_id);
                let len_t = self.sc_load(len_id);
                let more = self.sc_cmp(BinOp::Lt, at_t, len_t);
                self.emit(Inst::BrCond(more, body2_l.clone(), make_l.clone()));
                self.emit(Inst::Label(body2_l));
                let idx_t = self.sc_load(idx_id);
                let lo_t = self.sc_load(lo_id);
                let is_lo = self.sc_cmp(BinOp::Eq, idx_t, lo_t);
                let set_lo_l = self.label("sc_slice_set_lo");
                let hi_cmp_l = self.label("sc_slice_hi_cmp");
                self.emit(Inst::BrCond(is_lo, set_lo_l.clone(), hi_cmp_l.clone()));
                self.emit(Inst::Label(set_lo_l));
                let at_t = self.sc_load(at_id);
                self.sc_store(byte_lo_id, at_t);
                self.emit(Inst::Br(hi_cmp_l.clone()));
                self.emit(Inst::Label(hi_cmp_l));
                let idx_t = self.sc_load(idx_id);
                let hi_t = self.sc_load(hi_id);
                let is_hi = self.sc_cmp(BinOp::Eq, idx_t, hi_t);
                let set_hi_l = self.label("sc_slice_set_hi");
                let step_l = self.label("sc_slice_step");
                self.emit(Inst::BrCond(is_hi, set_hi_l.clone(), step_l.clone()));
                self.emit(Inst::Label(set_hi_l));
                let at_t = self.sc_load(at_id);
                self.sc_store(byte_hi_id, at_t);
                self.emit(Inst::Br(step_l.clone()));
                self.emit(Inst::Label(step_l));
                self.sc_decode(base_t, at_id, len_id, cp_id, step_id, valid_id);
                let idx_t = self.sc_load(idx_id);
                let next = self.sc_bin_const(BinOp::Add, idx_t, 1);
                self.sc_store(idx_id, next);
                let at_t = self.sc_load(at_id);
                let step_t = self.sc_load(step_id);
                let at_next = self.sc_bin(BinOp::Add, at_t, step_t);
                self.sc_store(at_id, at_next);
                self.emit(Inst::Br(cond2_l.clone()));
                self.emit(Inst::Label(make_l));
                // Empty range: slice(0, 0) (never traps).
                let lo_t = self.sc_load(lo_id);
                let hi_t = self.sc_load(hi_id);
                let empty = self.sc_cmp(BinOp::Ge, lo_t, hi_t);
                let empty_l = self.label("sc_slice_empty");
                let full_l = self.label("sc_slice_full");
                self.emit(Inst::BrCond(empty, empty_l.clone(), full_l.clone()));
                self.emit(Inst::Label(empty_l));
                let zero = self.const_int(0);
                let t = self.temp(Type::Str);
                self.emit(Inst::RtCall(
                    t,
                    "yev_rt_string_slice",
                    vec![base_t, zero, zero],
                    Type::Str,
                ));
                self.emit(Inst::StoreLocal(out_id, t));
                self.emit(Inst::Br(done_l.clone()));
                self.emit(Inst::Label(full_l));
                let byte_lo = self.sc_load(byte_lo_id);
                let byte_hi = self.sc_load(byte_hi_id);
                let t = self.temp(Type::Str);
                self.emit(Inst::RtCall(
                    t,
                    "yev_rt_string_slice",
                    vec![base_t, byte_lo, byte_hi],
                    Type::Str,
                ));
                self.emit(Inst::StoreLocal(out_id, t));
                self.emit(Inst::Br(done_l.clone()));
                self.emit(Inst::Label(done_l));
                let t = self.temp(Type::Str);
                self.emit(Inst::LoadLocal(t, out_id));
                (t, Type::Str)
            }
            _ => {
                let t = self.const_int(0);
                (t, Type::Error)
            }
        }
    }

    /// Binary-search membership in a sorted UCD range
    /// table, emitted as branching YIR.
    fn ucd_contains(&mut self, value_t: Temp, ranges: &[(i64, i64)]) -> Temp {
        let result_id = self.new_local(Type::Bool);
        let false_t = self.const_bool(false);
        self.emit(Inst::StoreLocal(result_id, false_t));
        let end_l = self.label("ucd_end");
        self.ucd_search(value_t, ranges, result_id, &end_l);
        self.emit(Inst::Label(end_l));
        let out = self.temp(Type::Bool);
        self.emit(Inst::LoadLocal(out, result_id));
        out
    }

    fn ucd_search(&mut self, value_t: Temp, ranges: &[(i64, i64)], result_id: Local, end_l: &str) {
        if ranges.is_empty() {
            return;
        }
        let mid = ranges.len() / 2;
        let (lo, hi) = ranges[mid];
        let lo_t = self.const_int(lo);
        let lt = self.temp(Type::Bool);
        self.emit(Inst::Bin(lt, BinOp::Lt, value_t, lo_t, Type::Int));
        let left_l = self.label("ucd_left");
        let right_l = self.label("ucd_right");
        self.emit(Inst::BrCond(lt, left_l.clone(), right_l.clone()));
        self.emit(Inst::Label(left_l));
        self.ucd_search(value_t, &ranges[..mid], result_id, end_l);
        self.emit(Inst::Br(end_l.to_string()));
        self.emit(Inst::Label(right_l));
        let hi_t = self.const_int(hi);
        let le = self.temp(Type::Bool);
        self.emit(Inst::Bin(le, BinOp::Le, value_t, hi_t, Type::Int));
        let found_l = self.label("ucd_found");
        let go_right_l = self.label("ucd_goright");
        self.emit(Inst::BrCond(le, found_l.clone(), go_right_l.clone()));
        self.emit(Inst::Label(found_l));
        let true_t = self.const_bool(true);
        self.emit(Inst::StoreLocal(result_id, true_t));
        self.emit(Inst::Br(end_l.to_string()));
        self.emit(Inst::Label(go_right_l));
        self.ucd_search(value_t, &ranges[mid + 1..], result_id, end_l);
        self.emit(Inst::Br(end_l.to_string()));
    }

    /// Simple case mapping via binary search over the
    /// (from, to) pair table; identity when absent.
    fn ucd_case_map(&mut self, value_t: Temp, pairs: &[(i64, i64)]) -> Temp {
        let result_id = self.new_local(Type::Char);
        self.emit(Inst::StoreLocal(result_id, value_t));
        let end_l = self.label("ucd_case_end");
        self.ucd_case_search(value_t, pairs, result_id, &end_l);
        self.emit(Inst::Label(end_l));
        let out = self.temp(Type::Char);
        self.emit(Inst::LoadLocal(out, result_id));
        out
    }

    fn ucd_case_search(
        &mut self,
        value_t: Temp,
        pairs: &[(i64, i64)],
        result_id: Local,
        end_l: &str,
    ) {
        if pairs.is_empty() {
            return;
        }
        let mid = pairs.len() / 2;
        let (from, to) = pairs[mid];
        let from_t = self.const_int(from);
        let lt = self.temp(Type::Bool);
        self.emit(Inst::Bin(lt, BinOp::Lt, value_t, from_t, Type::Int));
        let left_l = self.label("ucd_case_left");
        let right_l = self.label("ucd_case_right");
        self.emit(Inst::BrCond(lt, left_l.clone(), right_l.clone()));
        self.emit(Inst::Label(left_l));
        self.ucd_case_search(value_t, &pairs[..mid], result_id, end_l);
        self.emit(Inst::Br(end_l.to_string()));
        self.emit(Inst::Label(right_l));
        let eq = self.temp(Type::Bool);
        self.emit(Inst::Bin(eq, BinOp::Eq, value_t, from_t, Type::Int));
        let found_l = self.label("ucd_case_found");
        let go_right_l = self.label("ucd_case_goright");
        self.emit(Inst::BrCond(eq, found_l.clone(), go_right_l.clone()));
        self.emit(Inst::Label(found_l));
        let to_t = self.const_int(to);
        self.emit(Inst::StoreLocal(result_id, to_t));
        self.emit(Inst::Br(end_l.to_string()));
        self.emit(Inst::Label(go_right_l));
        self.ucd_case_search(value_t, &pairs[mid + 1..], result_id, end_l);
        self.emit(Inst::Br(end_l.to_string()));
    }

    // ---- Int128/UInt128 (boxed [lo, hi]) and Float16 ----
    fn wbin(&mut self, op: BinOp, a: Temp, b: Temp) -> Temp {
        // BinWrap codegen covers only Add/Sub/Mul; bitwise
        // and shift ops go through Bin (they cannot overflow
        // in the checked sense for UInt64).
        let t = self.temp(Type::UInt64);
        if matches!(op, BinOp::Add | BinOp::Sub | BinOp::Mul) {
            self.emit(Inst::BinWrap(t, op, a, b, Type::UInt64));
        } else {
            self.emit(Inst::Bin(t, op, a, b, Type::UInt64));
        }
        t
    }
    fn wbin_c(&mut self, op: BinOp, a: Temp, c: i64) -> Temp {
        let ct = self.const_int(c);
        self.wbin(op, a, ct)
    }
    fn cmp64_c(&mut self, op: BinOp, a: Temp, c: i64, signed: bool) -> Temp {
        let ct = self.const_int(c);
        self.cmp64(op, a, ct, signed)
    }
    fn cmp64(&mut self, op: BinOp, a: Temp, b: Temp, signed: bool) -> Temp {
        let ty = if signed { Type::Int } else { Type::UInt64 };
        let t = self.temp(Type::Bool);
        self.emit(Inst::Bin(t, op, a, b, ty));
        t
    }
    /// High word sign-extending the signed 64-bit value in
    /// `i` to 128 bits: all-ones when negative, else zero.
    /// Used by float/integer -> Int128/UInt128 conversions
    /// (a negative float wraps modulo 2^128 for UInt128).
    fn sign_extend_hi(&mut self, i: Temp) -> Temp {
        let sign = self.cmp64_c(BinOp::Lt, i, 0, true);
        let neg = self.const_int(-1);
        let zero = self.const_int(0);
        let hi_id = self.new_local(Type::UInt64);
        self.emit(Inst::StoreLocal(hi_id, zero));
        let neg_l = self.label("conv128_neg");
        let end_l = self.label("conv128_end");
        self.emit(Inst::BrCond(sign, neg_l.clone(), end_l.clone()));
        self.emit(Inst::Label(neg_l));
        self.emit(Inst::StoreLocal(hi_id, neg));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(end_l));
        let h = self.temp(Type::UInt64);
        self.emit(Inst::LoadLocal(h, hi_id));
        h
    }
    fn bool_bin(&mut self, op: BinOp, a: Temp, b: Temp) -> Temp {
        let t = self.temp(Type::Bool);
        self.emit(Inst::Bin(t, op, a, b, Type::Bool));
        t
    }

    /// Closure29-d: direct `Float` -> `Int128`/`UInt128`
    /// conversion. The old path converted through the
    /// checked 64-bit `Int` conversion first, so a value
    /// beyond `Int` magnitude (but well inside 128 bits,
    /// e.g. `1.0e30`) panicked with conversion overflow.
    /// A `Float` temp holds its IEEE 754 bit pattern, so
    /// decompose it exactly: value = mantissa * 2^(exp -
    /// 1075) with a 53-bit mantissa, shifted in 128 bits.
    /// Semantics match the other checked conversions
    /// (decision D5): truncation toward zero, overflow /
    /// NaN / infinity panic `conversion overflow`. A
    /// negative value converting to `UInt128` wraps
    /// modulo 2^128, as before (closure28-e), now for
    /// every magnitude below 2^128.
    fn float_to_wide(&mut self, f: Temp, target: Type) -> Temp {
        let signed_target = target == Type::Int128;
        let neg = self.cmp64_c(BinOp::Lt, f, 0, true);
        let exp_shifted = self.wbin_c(BinOp::Shr, f, 52);
        let exp = self.wbin_c(BinOp::BitAnd, exp_shifted, 0x7ff);
        let bad_exp = self.cmp64_c(BinOp::Eq, exp, 0x7ff, false);
        self.panic_if(bad_exp, "conversion overflow");
        let frac_mask = self.const_int((1i64 << 52) - 1);
        let frac = self.wbin(BinOp::BitAnd, f, frac_mask);
        let implicit = self.const_int(1i64 << 52);
        let mantissa = self.wbin(BinOp::BitOr, frac, implicit);
        // Shift amount s = exp - 1075 (signed).
        let s = self.wbin_c(BinOp::Sub, exp, 1075);
        // Magnitude overflow: mantissa is in [2^52, 2^53),
        // so s > 75 always reaches 2^128. For Int128,
        // s == 75 reaches 2^127: only exactly -2^127
        // (mantissa == 2^52, negative) is in range.
        let s_gt75 = self.cmp64_c(BinOp::Gt, s, 75, true);
        let bad = if signed_target {
            let s_eq75 = self.cmp64_c(BinOp::Eq, s, 75, true);
            let m_ne = self.cmp64(BinOp::NotEq, mantissa, implicit, false);
            let false_t = self.const_bool(false);
            let not_neg = self.bool_bin(BinOp::Eq, neg, false_t);
            let edge_bad = self.bool_bin(BinOp::Or, m_ne, not_neg);
            let edge = self.bool_bin(BinOp::And, s_eq75, edge_bad);
            self.bool_bin(BinOp::Or, s_gt75, edge)
        } else {
            s_gt75
        };
        self.panic_if(bad, "conversion overflow");
        let lo_id = self.new_local(Type::UInt64);
        let hi_id = self.new_local(Type::UInt64);
        let zero = self.const_int(0);
        self.emit(Inst::StoreLocal(lo_id, zero));
        self.emit(Inst::StoreLocal(hi_id, zero));
        let end_l = self.label("f2wide_end");
        let normal_l = self.label("f2wide_normal");
        let is_zero_exp = self.cmp64_c(BinOp::Eq, exp, 0, false);
        // Zero / subnormal: magnitude below 1, truncates
        // to zero (the locals already hold zero).
        self.emit(Inst::BrCond(is_zero_exp, end_l.clone(), normal_l.clone()));
        self.emit(Inst::Label(normal_l));
        let left_l = self.label("f2wide_left");
        let right_l = self.label("f2wide_right");
        let s_nonneg = self.cmp64_c(BinOp::Ge, s, 0, true);
        self.emit(Inst::BrCond(s_nonneg, left_l.clone(), right_l.clone()));
        self.emit(Inst::Label(left_l));
        {
            let m_box = self.box128(mantissa, zero, Type::UInt128);
            let c_box = self.box128(s, zero, Type::UInt128);
            let (shifted, _) = self.i128_binary(BinOp::Shl, m_box, c_box, Type::UInt128);
            let (lo, hi) = self.unbox128(shifted);
            self.emit(Inst::StoreLocal(lo_id, lo));
            self.emit(Inst::StoreLocal(hi_id, hi));
        }
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(right_l));
        {
            // s < 0: magnitude = mantissa >> -s, which is
            // zero once -s reaches 53 (mantissa < 2^53).
            let shift_l = self.label("f2wide_rshift");
            let too_far = self.cmp64_c(BinOp::Le, s, -53, true);
            self.emit(Inst::BrCond(too_far, end_l.clone(), shift_l.clone()));
            self.emit(Inst::Label(shift_l));
            let count = self.wbin(BinOp::Sub, zero, s);
            let m_box = self.box128(mantissa, zero, Type::UInt128);
            let c_box = self.box128(count, zero, Type::UInt128);
            let (shifted, _) = self.i128_binary(BinOp::Shr, m_box, c_box, Type::UInt128);
            let (lo, hi) = self.unbox128(shifted);
            self.emit(Inst::StoreLocal(lo_id, lo));
            self.emit(Inst::StoreLocal(hi_id, hi));
            self.emit(Inst::Br(end_l.clone()));
        }
        self.emit(Inst::Label(end_l));
        let lo = self.temp(Type::UInt64);
        self.emit(Inst::LoadLocal(lo, lo_id));
        let hi = self.temp(Type::UInt64);
        self.emit(Inst::LoadLocal(hi, hi_id));
        // Apply the sign modulo 2^128 (exact for Int128
        // in range, wrapping for UInt128 as before).
        let neg_l = self.label("f2wide_neg");
        let done_l = self.label("f2wide_done");
        self.emit(Inst::BrCond(neg, neg_l.clone(), done_l.clone()));
        self.emit(Inst::Label(neg_l));
        let (nlo, nhi) = self.sub128((zero, zero), (lo, hi));
        self.emit(Inst::StoreLocal(lo_id, nlo));
        self.emit(Inst::StoreLocal(hi_id, nhi));
        self.emit(Inst::Br(done_l.clone()));
        self.emit(Inst::Label(done_l));
        let lo = self.temp(Type::UInt64);
        self.emit(Inst::LoadLocal(lo, lo_id));
        let hi = self.temp(Type::UInt64);
        self.emit(Inst::LoadLocal(hi, hi_id));
        self.box128(lo, hi, target)
    }

    /// Closure50-a: Int128/UInt128 -> Float, exactly signed.
    /// The old lowering computed `hi_signed * 2^64 + lo_unsigned`
    /// in Float, which cancels catastrophically for negative
    /// values (`toFloat(-1i128)` was 0.0: -2^64 + (2^64 - 1)
    /// rounds to 0), and the Float16 path converted only the
    /// low word (`toFloat16(2^70)` was 0). Convert the
    /// magnitude as UInt128, then apply the sign.
    fn wide_to_float(&mut self, parts: (Temp, Temp), signed: bool) -> Temp {
        let neg = if signed {
            self.sign128(parts)
        } else {
            self.const_bool(false)
        };
        let mag = self.abs128_cond(parts, neg);
        let lo_f = self.temp(Type::Float);
        self.emit(Inst::Convert(lo_f, mag.0, Type::UInt64, Type::Float));
        let hi_f = self.temp(Type::Float);
        self.emit(Inst::Convert(hi_f, mag.1, Type::UInt64, Type::Float));
        let scale = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(scale, 18446744073709551616.0));
        let hi_scaled = self.temp(Type::Float);
        self.emit(Inst::Bin(hi_scaled, BinOp::Mul, hi_f, scale, Type::Float));
        let sum = self.temp(Type::Float);
        self.emit(Inst::Bin(sum, BinOp::Add, hi_scaled, lo_f, Type::Float));
        let result_id = self.new_local(Type::Float);
        self.emit(Inst::StoreLocal(result_id, sum));
        let neg_l = self.label("wide_to_float_neg");
        let end_l = self.label("wide_to_float_end");
        self.emit(Inst::BrCond(neg, neg_l.clone(), end_l.clone()));
        self.emit(Inst::Label(neg_l));
        let negated = self.temp(Type::Float);
        self.emit(Inst::Neg(negated, sum, Type::Float));
        self.emit(Inst::StoreLocal(result_id, negated));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(end_l));
        let t = self.temp(Type::Float);
        self.emit(Inst::LoadLocal(t, result_id));
        t
    }

    fn box128(&mut self, lo: Temp, hi: Temp, ty: Type) -> Temp {
        let b = self.temp(ty);
        self.emit(Inst::AllocBox(b, 2));
        self.emit(Inst::FieldStore(b, 0, lo));
        self.emit(Inst::FieldStore(b, 1, hi));
        b
    }
    fn unbox128(&mut self, v: Temp) -> (Temp, Temp) {
        let lo = self.temp(Type::UInt64);
        self.emit(Inst::FieldLoad(lo, v, 0, Type::UInt64));
        let hi = self.temp(Type::UInt64);
        self.emit(Inst::FieldLoad(hi, v, 1, Type::UInt64));
        (lo, hi)
    }
    fn add128(&mut self, a: (Temp, Temp), b: (Temp, Temp)) -> (Temp, Temp) {
        let lo = self.wbin(BinOp::Add, a.0, b.0);
        let carry = self.cmp64(BinOp::Lt, lo, a.0, false);
        let hi0 = self.wbin(BinOp::Add, a.1, b.1);
        let hi = self.wbin(BinOp::Add, hi0, carry);
        (lo, hi)
    }
    fn sub128(&mut self, a: (Temp, Temp), b: (Temp, Temp)) -> (Temp, Temp) {
        let lo = self.wbin(BinOp::Sub, a.0, b.0);
        let borrow = self.cmp64(BinOp::Lt, a.0, b.0, false);
        let hi0 = self.wbin(BinOp::Sub, a.1, b.1);
        let hi = self.wbin(BinOp::Sub, hi0, borrow);
        (lo, hi)
    }
    fn neg128(&mut self, a: (Temp, Temp)) -> (Temp, Temp) {
        let zero = self.const_int(0);
        self.sub128((zero, zero), a)
    }
    fn mul128(&mut self, a: (Temp, Temp), b: (Temp, Temp)) -> (Temp, Temp) {
        let mask = self.const_int(0xffff_ffff);
        let c32 = self.const_int(32);
        let a0 = self.wbin(BinOp::BitAnd, a.0, mask);
        let a1 = self.wbin(BinOp::Shr, a.0, c32);
        let b0 = self.wbin(BinOp::BitAnd, b.0, mask);
        let b1 = self.wbin(BinOp::Shr, b.0, c32);
        let p00 = self.wbin(BinOp::Mul, a0, b0);
        let p01 = self.wbin(BinOp::Mul, a0, b1);
        let p10 = self.wbin(BinOp::Mul, a1, b0);
        let p11 = self.wbin(BinOp::Mul, a1, b1);
        let p00_hi = self.wbin(BinOp::Shr, p00, c32);
        let p01_lo = self.wbin(BinOp::BitAnd, p01, mask);
        let p10_lo = self.wbin(BinOp::BitAnd, p10, mask);
        let mid0 = self.wbin(BinOp::Add, p00_hi, p01_lo);
        let mid = self.wbin(BinOp::Add, mid0, p10_lo);
        let mid_hi = self.wbin(BinOp::Shr, mid, c32);
        let mid_lo = self.wbin(BinOp::BitAnd, mid, mask);
        let mid_shift = self.wbin(BinOp::Shl, mid_lo, c32);
        let p00_lo = self.wbin(BinOp::BitAnd, p00, mask);
        let lo = self.wbin(BinOp::BitOr, p00_lo, mid_shift);
        let p01_hi = self.wbin(BinOp::Shr, p01, c32);
        let p10_hi = self.wbin(BinOp::Shr, p10, c32);
        let hi0 = self.wbin(BinOp::Add, p11, p01_hi);
        let hi1 = self.wbin(BinOp::Add, hi0, p10_hi);
        let hi2 = self.wbin(BinOp::Add, hi1, mid_hi);
        let cross1 = self.wbin(BinOp::Mul, a.0, b.1);
        let cross2 = self.wbin(BinOp::Mul, a.1, b.0);
        let hi3 = self.wbin(BinOp::Add, hi2, cross1);
        let hi = self.wbin(BinOp::Add, hi3, cross2);
        (lo, hi)
    }
    fn cmp128(&mut self, op: BinOp, a: (Temp, Temp), b: (Temp, Temp), signed: bool) -> Temp {
        // Returns Bool for op in Eq/NotEq/Lt/Le/Gt/Ge.
        let hi_eq = self.cmp64(BinOp::Eq, a.1, b.1, false);
        let lo_eq = self.cmp64(BinOp::Eq, a.0, b.0, false);
        let eq = self.temp(Type::Bool);
        self.emit(Inst::Bin(eq, BinOp::And, hi_eq, lo_eq, Type::Bool));
        if op == BinOp::Eq {
            return eq;
        }
        if op == BinOp::NotEq {
            let t = self.temp(Type::Bool);
            self.emit(Inst::Not(t, eq));
            return t;
        }
        let hi_lt = self.cmp64(BinOp::Lt, a.1, b.1, signed);
        let lo_lt = self.cmp64(BinOp::Lt, a.0, b.0, false);
        let lo_part = self.temp(Type::Bool);
        self.emit(Inst::Bin(lo_part, BinOp::And, hi_eq, lo_lt, Type::Bool));
        let lt = self.temp(Type::Bool);
        self.emit(Inst::Bin(lt, BinOp::Or, hi_lt, lo_part, Type::Bool));
        match op {
            BinOp::Lt => lt,
            BinOp::Ge => {
                let t = self.temp(Type::Bool);
                self.emit(Inst::Not(t, lt));
                t
            }
            BinOp::Le => {
                let t = self.temp(Type::Bool);
                self.emit(Inst::Bin(t, BinOp::Or, lt, eq, Type::Bool));
                t
            }
            _ => {
                // Gt = !lt && !eq
                let nlt = self.temp(Type::Bool);
                self.emit(Inst::Not(nlt, lt));
                let neq = self.temp(Type::Bool);
                self.emit(Inst::Not(neq, eq));
                let t = self.temp(Type::Bool);
                self.emit(Inst::Bin(t, BinOp::And, nlt, neq, Type::Bool));
                t
            }
        }
    }
    /// Unsigned divmod by bitwise long division.
    fn divmod128u(&mut self, a: (Temp, Temp), b: (Temp, Temp)) -> ((Temp, Temp), (Temp, Temp)) {
        let zero = self.const_int(0);
        let is_zero = self.cmp128(BinOp::Eq, b, (zero, zero), false);
        let ok_l = self.label("i128_div_ok");
        let bad_l = self.label("i128_div_zero");
        self.emit(Inst::BrCond(is_zero, bad_l.clone(), ok_l.clone()));
        self.emit(Inst::Label(bad_l));
        let msg = self.temp(Type::Str);
        self.emit(Inst::ConstStr(msg, "division by zero".to_string()));
        let never = self.temp(Type::Never);
        self.emit(Inst::RtCall(never, "yev_rt_panic", vec![msg], Type::Never));
        self.emit(Inst::Br(ok_l.clone()));
        self.emit(Inst::Label(ok_l));
        let rem_lo = self.new_local(Type::UInt64);
        let rem_hi = self.new_local(Type::UInt64);
        let quo_lo = self.new_local(Type::UInt64);
        let quo_hi = self.new_local(Type::UInt64);
        let idx = self.new_local(Type::Int);
        for id in [rem_lo, rem_hi, quo_lo, quo_hi] {
            let z = self.const_int(0);
            self.emit(Inst::StoreLocal(id, z));
        }
        let start = self.const_int(127);
        self.emit(Inst::StoreLocal(idx, start));
        let loop_l = self.label("i128_div_loop");
        let body_l = self.label("i128_div_body");
        let end_l = self.label("i128_div_end");
        self.emit(Inst::Br(loop_l.clone()));
        self.emit(Inst::Label(loop_l.clone()));
        let i = self.temp(Type::Int);
        self.emit(Inst::LoadLocal(i, idx));
        let neg_one = self.const_int(-1);
        let cont = self.cmp64(BinOp::Gt, i, neg_one, true);
        self.emit(Inst::BrCond(cont, body_l.clone(), end_l.clone()));
        self.emit(Inst::Label(body_l));
        // rem <<= 1
        let rl = self.temp(Type::UInt64);
        self.emit(Inst::LoadLocal(rl, rem_lo));
        let rh = self.temp(Type::UInt64);
        self.emit(Inst::LoadLocal(rh, rem_hi));
        let c63 = self.const_int(63);
        let carry = self.wbin(BinOp::Shr, rl, c63);
        let one = self.const_int(1);
        let rh_shift = self.wbin(BinOp::Shl, rh, one);
        let rh_new = self.wbin(BinOp::BitOr, rh_shift, carry);
        let rl_shift = self.wbin(BinOp::Shl, rl, one);
        // bit i of dividend
        let c64 = self.const_int(64);
        let in_hi = self.cmp64(BinOp::Ge, i, c64, true);
        let bit_id = self.new_local(Type::UInt64);
        let hi_l = self.label("i128_bit_hi");
        let lo_l = self.label("i128_bit_lo");
        let bit_end = self.label("i128_bit_end");
        self.emit(Inst::BrCond(in_hi, hi_l.clone(), lo_l.clone()));
        self.emit(Inst::Label(hi_l));
        let shift_hi = self.wbin(BinOp::Sub, i, c64);
        let shifted_hi = self.wbin(BinOp::Shr, a.1, shift_hi);
        let bit_hi = self.wbin(BinOp::BitAnd, shifted_hi, one);
        self.emit(Inst::StoreLocal(bit_id, bit_hi));
        self.emit(Inst::Br(bit_end.clone()));
        self.emit(Inst::Label(lo_l));
        let shifted_lo = self.wbin(BinOp::Shr, a.0, i);
        let bit_lo = self.wbin(BinOp::BitAnd, shifted_lo, one);
        self.emit(Inst::StoreLocal(bit_id, bit_lo));
        self.emit(Inst::Br(bit_end.clone()));
        self.emit(Inst::Label(bit_end));
        let bit = self.temp(Type::UInt64);
        self.emit(Inst::LoadLocal(bit, bit_id));
        let rl_new = self.wbin(BinOp::BitOr, rl_shift, bit);
        self.emit(Inst::StoreLocal(rem_lo, rl_new));
        self.emit(Inst::StoreLocal(rem_hi, rh_new));
        // if rem >= b { rem -= b; quot |= 1<<i }
        let ge = self.cmp128(BinOp::Ge, (rl_new, rh_new), b, false);
        let sub_l = self.label("i128_div_sub");
        let next_l = self.label("i128_div_next");
        self.emit(Inst::BrCond(ge, sub_l.clone(), next_l.clone()));
        self.emit(Inst::Label(sub_l));
        let diff = self.sub128((rl_new, rh_new), b);
        self.emit(Inst::StoreLocal(rem_lo, diff.0));
        self.emit(Inst::StoreLocal(rem_hi, diff.1));
        let ql = self.temp(Type::UInt64);
        self.emit(Inst::LoadLocal(ql, quo_lo));
        let qh = self.temp(Type::UInt64);
        self.emit(Inst::LoadLocal(qh, quo_hi));
        let qhi_l = self.label("i128_q_hi");
        let qlo_l = self.label("i128_q_lo");
        let qend_l = self.label("i128_q_end");
        self.emit(Inst::BrCond(in_hi, qhi_l.clone(), qlo_l.clone()));
        self.emit(Inst::Label(qhi_l));
        let qbit_hi = self.wbin(BinOp::Shl, one, shift_hi);
        let qh_new = self.wbin(BinOp::BitOr, qh, qbit_hi);
        self.emit(Inst::StoreLocal(quo_hi, qh_new));
        self.emit(Inst::Br(qend_l.clone()));
        self.emit(Inst::Label(qlo_l));
        let qbit_lo = self.wbin(BinOp::Shl, one, i);
        let ql_new = self.wbin(BinOp::BitOr, ql, qbit_lo);
        self.emit(Inst::StoreLocal(quo_lo, ql_new));
        self.emit(Inst::Br(qend_l.clone()));
        self.emit(Inst::Label(qend_l));
        self.emit(Inst::Br(next_l.clone()));
        self.emit(Inst::Label(next_l));
        let i_dec = self.wbin(BinOp::Sub, i, one);
        self.emit(Inst::StoreLocal(idx, i_dec));
        self.emit(Inst::Br(loop_l));
        self.emit(Inst::Label(end_l));
        let qlo = self.temp(Type::UInt64);
        self.emit(Inst::LoadLocal(qlo, quo_lo));
        let qhi = self.temp(Type::UInt64);
        self.emit(Inst::LoadLocal(qhi, quo_hi));
        let rlo = self.temp(Type::UInt64);
        self.emit(Inst::LoadLocal(rlo, rem_lo));
        let rhi = self.temp(Type::UInt64);
        self.emit(Inst::LoadLocal(rhi, rem_hi));
        ((qlo, qhi), (rlo, rhi))
    }
    fn divmod128(
        &mut self,
        a: (Temp, Temp),
        b: (Temp, Temp),
        signed: bool,
    ) -> ((Temp, Temp), (Temp, Temp)) {
        if !signed {
            return self.divmod128u(a, b);
        }
        let zero = self.const_int(0);
        let a_neg = self.cmp64(BinOp::Lt, a.1, zero, true);
        let b_neg = self.cmp64(BinOp::Lt, b.1, zero, true);
        let a_abs = self.abs128_cond(a, a_neg);
        let b_abs = self.abs128_cond(b, b_neg);
        let (q, r) = self.divmod128u(a_abs, b_abs);
        let q_neg = self.temp(Type::Bool);
        self.emit(Inst::Bin(q_neg, BinOp::NotEq, a_neg, b_neg, Type::Bool));
        let q_signed = self.abs128_cond(q, q_neg);
        let r_signed = self.abs128_cond(r, a_neg);
        (q_signed, r_signed)
    }
    fn abs128_cond(&mut self, v: (Temp, Temp), neg: Temp) -> (Temp, Temp) {
        let lo_id = self.new_local(Type::UInt64);
        let hi_id = self.new_local(Type::UInt64);
        self.emit(Inst::StoreLocal(lo_id, v.0));
        self.emit(Inst::StoreLocal(hi_id, v.1));
        let neg_l = self.label("i128_abs_neg");
        let end_l = self.label("i128_abs_end");
        self.emit(Inst::BrCond(neg, neg_l.clone(), end_l.clone()));
        self.emit(Inst::Label(neg_l));
        let n = self.neg128(v);
        self.emit(Inst::StoreLocal(lo_id, n.0));
        self.emit(Inst::StoreLocal(hi_id, n.1));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(end_l));
        let lo = self.temp(Type::UInt64);
        self.emit(Inst::LoadLocal(lo, lo_id));
        let hi = self.temp(Type::UInt64);
        self.emit(Inst::LoadLocal(hi, hi_id));
        (lo, hi)
    }
    fn panic_if(&mut self, cond: Temp, msg: &str) {
        let bad_l = self.label("panic_if_bad");
        let ok_l = self.label("panic_if_ok");
        self.emit(Inst::BrCond(cond, bad_l.clone(), ok_l.clone()));
        self.emit(Inst::Label(bad_l));
        let m = self.temp(Type::Str);
        self.emit(Inst::ConstStr(m, msg.to_string()));
        let never = self.temp(Type::Never);
        self.emit(Inst::RtCall(never, "yev_rt_panic", vec![m], Type::Never));
        self.emit(Inst::Br(ok_l.clone()));
        self.emit(Inst::Label(ok_l));
    }
    fn sign128(&mut self, v: (Temp, Temp)) -> Temp {
        self.cmp64_c(BinOp::Lt, v.1, 0, true)
    }
    fn i128_binary(&mut self, op: BinOp, lt: Temp, rt: Temp, ty: Type) -> (Temp, Type) {
        let signed = ty == Type::Int128;
        let a = self.unbox128(lt);
        let b = self.unbox128(rt);
        match op {
            BinOp::Eq | BinOp::NotEq | BinOp::Lt | BinOp::Le | BinOp::Gt | BinOp::Ge => {
                (self.cmp128(op, a, b, signed), Type::Bool)
            }
            BinOp::Add => {
                let r = self.add128(a, b);
                if signed {
                    let sa = self.sign128(a);
                    let sb = self.sign128(b);
                    let sr = self.sign128(r);
                    let same = self.temp(Type::Bool);
                    self.emit(Inst::Bin(same, BinOp::Eq, sa, sb, Type::Bool));
                    let diff = self.temp(Type::Bool);
                    self.emit(Inst::Bin(diff, BinOp::NotEq, sr, sa, Type::Bool));
                    let ovf = self.temp(Type::Bool);
                    self.emit(Inst::Bin(ovf, BinOp::And, same, diff, Type::Bool));
                    self.panic_if(ovf, "integer overflow");
                } else {
                    let ovf = self.cmp128(BinOp::Lt, r, a, false);
                    self.panic_if(ovf, "integer overflow");
                }
                (self.box128(r.0, r.1, ty.clone()), ty)
            }
            BinOp::Sub => {
                let r = self.sub128(a, b);
                if signed {
                    let sa = self.sign128(a);
                    let sb = self.sign128(b);
                    let sr = self.sign128(r);
                    let diff_sign = self.temp(Type::Bool);
                    self.emit(Inst::Bin(diff_sign, BinOp::NotEq, sa, sb, Type::Bool));
                    let diff = self.temp(Type::Bool);
                    self.emit(Inst::Bin(diff, BinOp::NotEq, sr, sa, Type::Bool));
                    let ovf = self.temp(Type::Bool);
                    self.emit(Inst::Bin(ovf, BinOp::And, diff_sign, diff, Type::Bool));
                    self.panic_if(ovf, "integer overflow");
                } else {
                    let ovf = self.cmp128(BinOp::Gt, r, a, false);
                    self.panic_if(ovf, "integer overflow");
                }
                (self.box128(r.0, r.1, ty.clone()), ty)
            }
            BinOp::Mul => {
                let r = self.mul128(a, b);
                // Overflow check: r / a != b (a != 0), plus
                // the min * -1 corner the division cannot see.
                let zero = self.const_int(0);
                let a_zero = self.cmp128(BinOp::Eq, a, (zero, zero), false);
                let check_l = self.label("i128_mul_check");
                let done_l = self.label("i128_mul_done");
                self.emit(Inst::BrCond(a_zero, done_l.clone(), check_l.clone()));
                self.emit(Inst::Label(check_l));
                let (q, _) = self.divmod128(r, a, signed);
                let bad = self.cmp128(BinOp::NotEq, q, b, false);
                self.panic_if(bad, "integer overflow");
                if signed {
                    let neg_one = self.const_int(-1);
                    let a_neg_one = self.cmp128(BinOp::Eq, a, (neg_one, neg_one), false);
                    let b_min = {
                        let z = self.const_int(0);
                        let min_hi = self.const_int(i64::MIN);
                        self.cmp128(BinOp::Eq, b, (z, min_hi), false)
                    };
                    let corner = self.temp(Type::Bool);
                    self.emit(Inst::Bin(corner, BinOp::And, a_neg_one, b_min, Type::Bool));
                    self.panic_if(corner, "integer overflow");
                }
                self.emit(Inst::Br(done_l.clone()));
                self.emit(Inst::Label(done_l));
                (self.box128(r.0, r.1, ty.clone()), ty)
            }
            BinOp::Div | BinOp::Mod => {
                if signed && op == BinOp::Div {
                    let z = self.const_int(0);
                    let min_hi = self.const_int(i64::MIN);
                    let a_min = self.cmp128(BinOp::Eq, a, (z, min_hi), false);
                    let neg_one = self.const_int(-1);
                    let b_neg_one = self.cmp128(BinOp::Eq, b, (neg_one, neg_one), false);
                    let corner = self.temp(Type::Bool);
                    self.emit(Inst::Bin(corner, BinOp::And, a_min, b_neg_one, Type::Bool));
                    self.panic_if(corner, "integer overflow");
                }
                let (q, r) = self.divmod128(a, b, signed);
                let v = if op == BinOp::Div { q } else { r };
                (self.box128(v.0, v.1, ty.clone()), ty)
            }
            BinOp::BitAnd | BinOp::BitOr | BinOp::BitXor => {
                let lo = self.wbin(op, a.0, b.0);
                let hi = self.wbin(op, a.1, b.1);
                (self.box128(lo, hi, ty.clone()), ty)
            }
            BinOp::Shl | BinOp::Shr => {
                // Shift count is the low word of the right
                // operand (same-type operands); counts
                // outside 0..128 panic like other shifts.
                let count = b.0;
                let too_big = self.cmp64_c(BinOp::Ge, count, 128, false);
                self.panic_if(too_big, "shift overflow");
                let lo_id = self.new_local(Type::UInt64);
                let hi_id = self.new_local(Type::UInt64);
                let big = self.cmp64_c(BinOp::Ge, count, 64, false);
                let big_l = self.label("i128_shift_big");
                let small_l = self.label("i128_shift_small");
                let end_l = self.label("i128_shift_end");
                self.emit(Inst::BrCond(big, big_l.clone(), small_l.clone()));
                self.emit(Inst::Label(big_l));
                let count64 = self.wbin_c(BinOp::Sub, count, 64);
                if op == BinOp::Shl {
                    let hi = self.wbin(BinOp::Shl, a.0, count64);
                    let zero = self.const_int(0);
                    self.emit(Inst::StoreLocal(lo_id, zero));
                    self.emit(Inst::StoreLocal(hi_id, hi));
                } else {
                    // Arithmetic for Int128, logical for UInt128.
                    let hi_shifted = if signed {
                        let t = self.temp(Type::Int);
                        self.emit(Inst::Bin(t, BinOp::Shr, a.1, count64, Type::Int));
                        t
                    } else {
                        self.wbin(BinOp::Shr, a.1, count64)
                    };
                    let fill = if signed {
                        let t = self.temp(Type::Int);
                        let c63 = self.const_int(63);
                        self.emit(Inst::Bin(t, BinOp::Shr, a.1, c63, Type::Int));
                        t
                    } else {
                        self.const_int(0)
                    };
                    self.emit(Inst::StoreLocal(lo_id, hi_shifted));
                    self.emit(Inst::StoreLocal(hi_id, fill));
                }
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(small_l));
                if op == BinOp::Shl {
                    let lo = self.wbin(BinOp::Shl, a.0, count);
                    let hi_shift = self.wbin(BinOp::Shl, a.1, count);
                    // bits crossing from lo into hi; count==0
                    // would shift by 64, so guard it.
                    let cross_id = self.new_local(Type::UInt64);
                    let zero = self.const_int(0);
                    self.emit(Inst::StoreLocal(cross_id, zero));
                    let nonzero = self.cmp64_c(BinOp::Gt, count, 0, false);
                    let cross_l = self.label("i128_shift_cross");
                    let cross_end = self.label("i128_shift_cross_end");
                    self.emit(Inst::BrCond(nonzero, cross_l.clone(), cross_end.clone()));
                    self.emit(Inst::Label(cross_l));
                    let shift_back = {
                        let c64 = self.const_int(64);
                        self.wbin(BinOp::Sub, c64, count)
                    };
                    let cross = self.wbin(BinOp::Shr, a.0, shift_back);
                    self.emit(Inst::StoreLocal(cross_id, cross));
                    self.emit(Inst::Br(cross_end.clone()));
                    self.emit(Inst::Label(cross_end));
                    let cross = self.temp(Type::UInt64);
                    self.emit(Inst::LoadLocal(cross, cross_id));
                    let hi = self.wbin(BinOp::BitOr, hi_shift, cross);
                    self.emit(Inst::StoreLocal(lo_id, lo));
                    self.emit(Inst::StoreLocal(hi_id, hi));
                } else {
                    let hi = if signed {
                        let t = self.temp(Type::Int);
                        self.emit(Inst::Bin(t, BinOp::Shr, a.1, count, Type::Int));
                        t
                    } else {
                        self.wbin(BinOp::Shr, a.1, count)
                    };
                    let lo_shift = self.wbin(BinOp::Shr, a.0, count);
                    let cross_id = self.new_local(Type::UInt64);
                    let zero = self.const_int(0);
                    self.emit(Inst::StoreLocal(cross_id, zero));
                    let nonzero = self.cmp64_c(BinOp::Gt, count, 0, false);
                    let cross_l = self.label("i128_shift_cross");
                    let cross_end = self.label("i128_shift_cross_end");
                    self.emit(Inst::BrCond(nonzero, cross_l.clone(), cross_end.clone()));
                    self.emit(Inst::Label(cross_l));
                    let shift_back = {
                        let c64 = self.const_int(64);
                        self.wbin(BinOp::Sub, c64, count)
                    };
                    let cross = self.wbin(BinOp::Shl, a.1, shift_back);
                    self.emit(Inst::StoreLocal(cross_id, cross));
                    self.emit(Inst::Br(cross_end.clone()));
                    self.emit(Inst::Label(cross_end));
                    let cross = self.temp(Type::UInt64);
                    self.emit(Inst::LoadLocal(cross, cross_id));
                    let lo = self.wbin(BinOp::BitOr, lo_shift, cross);
                    self.emit(Inst::StoreLocal(lo_id, lo));
                    self.emit(Inst::StoreLocal(hi_id, hi));
                }
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(end_l));
                let lo = self.temp(Type::UInt64);
                self.emit(Inst::LoadLocal(lo, lo_id));
                let hi = self.temp(Type::UInt64);
                self.emit(Inst::LoadLocal(hi, hi_id));
                (self.box128(lo, hi, ty.clone()), ty)
            }
            _ => {
                let zero = self.const_int(0);
                (self.box128(zero, zero, ty.clone()), ty)
            }
        }
    }

    // Closure27-e: debug_render(value) lowering. The concrete
    // type is known here (monomorphization substituted it),
    // so a generic value renders its real contents. Bounded:
    // depth cap 4, at most 16 list elements; handles render
    // as `<Type>`.
    fn render_const_str(&mut self, text: &str) -> Temp {
        let t = self.temp(Type::Str);
        self.emit(Inst::ConstStr(t, text.to_string()));
        t
    }
    fn render_concat(&mut self, a: Temp, b: Temp) -> Temp {
        let t = self.temp(Type::Str);
        self.emit(Inst::RtCall(
            t,
            "yev_rt_string_concat",
            vec![a, b],
            Type::Str,
        ));
        t
    }
    fn render_join(&mut self, parts: Vec<Temp>) -> Temp {
        let mut it = parts.into_iter();
        let mut acc = match it.next() {
            Some(first) => first,
            None => self.render_const_str(""),
        };
        for part in it {
            acc = self.render_concat(acc, part);
        }
        acc
    }
    /// Escape a string's content for debug rendering
    /// (closure61-a): `quote` is the surrounding quote byte
    /// (34 for String, 39 for Char).
    fn render_escape_debug(&mut self, v: Temp, quote: i64) -> Temp {
        let q = self.const_int(quote);
        let t = self.temp(Type::Str);
        self.emit(Inst::RtCall(
            t,
            "yev_rt_string_escape_debug",
            vec![v, q],
            Type::Str,
        ));
        t
    }
    fn render_scalar(&mut self, v: Temp, ty: &Type) -> Temp {
        if *ty == Type::Int128 || *ty == Type::UInt128 {
            return self.i128_to_string(v, *ty == Type::Int128);
        }
        if *ty == Type::Float16 {
            let f = self.f16_to_float(v);
            let t = self.temp(Type::Str);
            self.emit(Inst::RtCall(
                t,
                "yev_rt_float_to_string",
                vec![f],
                Type::Str,
            ));
            return t;
        }
        let v = if *ty == Type::Float32 {
            let w = self.temp(Type::Float);
            self.emit(Inst::Convert(w, v, Type::Float32, Type::Float));
            w
        } else {
            v
        };
        let rt = match ty {
            Type::UInt64 => "yev_rt_uint_to_string",
            Type::Float | Type::Float32 => "yev_rt_float_to_string",
            Type::Bool => "yev_rt_bool_to_string",
            Type::Char => "yev_rt_char_string",
            t if t.is_integer() => "yev_rt_int_to_string",
            _ => "yev_rt_string_clone",
        };
        let t = self.temp(Type::Str);
        self.emit(Inst::RtCall(t, rt, vec![v], Type::Str));
        t
    }
    fn render_value(&mut self, v: Temp, ty: &Type, depth: usize) -> Temp {
        let ty = crate::checker::subst_type(ty, &self.subst);
        if depth > 4 {
            return self.render_const_str(&format!("<{}>", ty.display()));
        }
        match &ty {
            Type::Ref(_, inner) => {
                let inner = (**inner).clone();
                self.render_value(v, &inner, depth)
            }
            Type::Str => {
                // Closure61-a: the quoted form escapes its
                // content, so a quote, backslash or newline
                // inside the value cannot break the debug
                // rendering (it used to print raw).
                let quote = self.render_const_str("\"");
                let raw = self.render_scalar(v, &ty);
                let escaped = self.render_escape_debug(raw, 34);
                let quote2 = self.render_const_str("\"");
                self.render_join(vec![quote, escaped, quote2])
            }
            Type::Char => {
                // Closure61-a: a Char renders as a quoted,
                // escaped literal ('a', '\n', '\''), not as
                // the bare character.
                let quote = self.render_const_str("'");
                let raw = self.render_scalar(v, &ty);
                let escaped = self.render_escape_debug(raw, 39);
                let quote2 = self.render_const_str("'");
                self.render_join(vec![quote, escaped, quote2])
            }
            Type::Unit => self.render_const_str("()"),
            t if t.is_numeric() || matches!(t, Type::Bool) => self.render_scalar(v, &ty),
            Type::List(elem) | Type::Array(elem, _) => {
                let elem = (**elem).clone();
                let acc = self.new_local(Type::Str);
                let open = self.render_const_str("[");
                self.emit(Inst::StoreLocal(acc, open));
                let idx = self.new_local(Type::Int);
                let zero = self.const_int(0);
                self.emit(Inst::StoreLocal(idx, zero));
                let len_t = self.temp(Type::Int);
                self.emit(Inst::RtCall(len_t, "yev_rt_list_len", vec![v], Type::Int));
                let len_id = self.new_local(Type::Int);
                self.emit(Inst::StoreLocal(len_id, len_t));
                let loop_l = self.label("render_list_loop");
                let body_l = self.label("render_list_body");
                let end_l = self.label("render_list_end");
                self.emit(Inst::Br(loop_l.clone()));
                self.emit(Inst::Label(loop_l.clone()));
                let i = self.temp(Type::Int);
                self.emit(Inst::LoadLocal(i, idx));
                let len_now = self.temp(Type::Int);
                self.emit(Inst::LoadLocal(len_now, len_id));
                let cap = self.const_int(16);
                let under_len = self.temp(Type::Bool);
                self.emit(Inst::Bin(under_len, BinOp::Lt, i, len_now, Type::Int));
                let under_cap = self.temp(Type::Bool);
                self.emit(Inst::Bin(under_cap, BinOp::Lt, i, cap, Type::Int));
                let cont = self.temp(Type::Bool);
                self.emit(Inst::Bin(
                    cont,
                    BinOp::And,
                    under_len,
                    under_cap,
                    Type::Bool,
                ));
                self.emit(Inst::BrCond(cont, body_l.clone(), end_l.clone()));
                self.emit(Inst::Label(body_l));
                let i2 = self.temp(Type::Int);
                self.emit(Inst::LoadLocal(i2, idx));
                let sep_l = self.label("render_list_sep");
                let elem_l = self.label("render_list_elem");
                let is_first = self.temp(Type::Bool);
                let zero2 = self.const_int(0);
                self.emit(Inst::Bin(is_first, BinOp::Eq, i2, zero2, Type::Int));
                self.emit(Inst::BrCond(is_first, elem_l.clone(), sep_l.clone()));
                self.emit(Inst::Label(sep_l));
                let cur = self.temp(Type::Str);
                self.emit(Inst::LoadLocal(cur, acc));
                let comma = self.render_const_str(", ");
                let joined = self.render_concat(cur, comma);
                self.emit(Inst::StoreLocal(acc, joined));
                self.emit(Inst::Br(elem_l.clone()));
                self.emit(Inst::Label(elem_l));
                let i3 = self.temp(Type::Int);
                self.emit(Inst::LoadLocal(i3, idx));
                let elem_t = self.temp(elem.clone());
                self.emit(Inst::RtCall(
                    elem_t,
                    "yev_rt_list_get",
                    vec![v, i3],
                    elem.clone(),
                ));
                let rendered = self.render_value(elem_t, &elem, depth + 1);
                let cur2 = self.temp(Type::Str);
                self.emit(Inst::LoadLocal(cur2, acc));
                let joined2 = self.render_concat(cur2, rendered);
                self.emit(Inst::StoreLocal(acc, joined2));
                let i4 = self.temp(Type::Int);
                self.emit(Inst::LoadLocal(i4, idx));
                let one = self.const_int(1);
                let next = self.temp(Type::Int);
                self.emit(Inst::Bin(next, BinOp::Add, i4, one, Type::Int));
                self.emit(Inst::StoreLocal(idx, next));
                self.emit(Inst::Br(loop_l));
                self.emit(Inst::Label(end_l));
                let len_end = self.temp(Type::Int);
                self.emit(Inst::LoadLocal(len_end, len_id));
                let cap2 = self.const_int(16);
                let truncated = self.temp(Type::Bool);
                self.emit(Inst::Bin(truncated, BinOp::Gt, len_end, cap2, Type::Int));
                let trunc_l = self.label("render_list_trunc");
                let close_l = self.label("render_list_close");
                self.emit(Inst::BrCond(truncated, trunc_l.clone(), close_l.clone()));
                self.emit(Inst::Label(trunc_l));
                let cur3 = self.temp(Type::Str);
                self.emit(Inst::LoadLocal(cur3, acc));
                let note = self.render_const_str(", ... len=");
                let len_str = self.render_scalar(len_end, &Type::Int);
                let joined3 = self.render_join(vec![cur3, note, len_str]);
                self.emit(Inst::StoreLocal(acc, joined3));
                self.emit(Inst::Br(close_l.clone()));
                self.emit(Inst::Label(close_l));
                let cur4 = self.temp(Type::Str);
                self.emit(Inst::LoadLocal(cur4, acc));
                let close = self.render_const_str("]");
                self.render_concat(cur4, close)
            }
            Type::Option(elem) => {
                let elem = (**elem).clone();
                let out = self.new_local(Type::Str);
                let tag = self.temp(Type::Int);
                self.emit(Inst::FieldLoad(tag, v, 0, Type::Int));
                let one = self.const_int(1);
                let is_some = self.temp(Type::Bool);
                self.emit(Inst::Bin(is_some, BinOp::Eq, tag, one, Type::Int));
                let some_l = self.label("render_some");
                let none_l = self.label("render_none");
                let end_l = self.label("render_option_end");
                self.emit(Inst::BrCond(is_some, some_l.clone(), none_l.clone()));
                self.emit(Inst::Label(some_l));
                let payload = self.temp(elem.clone());
                self.emit(Inst::FieldLoad(payload, v, 1, elem.clone()));
                let rendered = self.render_value(payload, &elem, depth + 1);
                let open = self.render_const_str("Some(");
                let close = self.render_const_str(")");
                let joined = self.render_join(vec![open, rendered, close]);
                self.emit(Inst::StoreLocal(out, joined));
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(none_l));
                let none = self.render_const_str("None");
                self.emit(Inst::StoreLocal(out, none));
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(end_l));
                let result = self.temp(Type::Str);
                self.emit(Inst::LoadLocal(result, out));
                result
            }
            Type::Result(ok_ty, err_ty) => {
                let ok_ty = (**ok_ty).clone();
                let err_ty = (**err_ty).clone();
                let out = self.new_local(Type::Str);
                let tag = self.temp(Type::Int);
                self.emit(Inst::FieldLoad(tag, v, 0, Type::Int));
                // Result tags: Ok = 0, Err = 1.
                let zero = self.const_int(0);
                let is_ok = self.temp(Type::Bool);
                self.emit(Inst::Bin(is_ok, BinOp::Eq, tag, zero, Type::Int));
                let ok_l = self.label("render_ok");
                let err_l = self.label("render_err");
                let end_l = self.label("render_result_end");
                self.emit(Inst::BrCond(is_ok, ok_l.clone(), err_l.clone()));
                self.emit(Inst::Label(ok_l));
                let payload = self.temp(ok_ty.clone());
                self.emit(Inst::FieldLoad(payload, v, 1, ok_ty.clone()));
                let rendered = self.render_value(payload, &ok_ty, depth + 1);
                let open = self.render_const_str("Ok(");
                let close = self.render_const_str(")");
                let joined = self.render_join(vec![open, rendered, close]);
                self.emit(Inst::StoreLocal(out, joined));
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(err_l));
                let payload = self.temp(err_ty.clone());
                self.emit(Inst::FieldLoad(payload, v, 1, err_ty.clone()));
                let rendered = self.render_value(payload, &err_ty, depth + 1);
                let open = self.render_const_str("Err(");
                let close = self.render_const_str(")");
                let joined = self.render_join(vec![open, rendered, close]);
                self.emit(Inst::StoreLocal(out, joined));
                self.emit(Inst::Br(end_l.clone()));
                self.emit(Inst::Label(end_l));
                let result = self.temp(Type::Str);
                self.emit(Inst::LoadLocal(result, out));
                result
            }
            Type::Tuple(elems) => {
                let elems = elems.clone();
                let mut parts = vec![self.render_const_str("(")];
                for (i, elem) in elems.iter().enumerate() {
                    if i > 0 {
                        parts.push(self.render_const_str(", "));
                    }
                    let field = self.temp(elem.clone());
                    self.emit(Inst::FieldLoad(field, v, i, elem.clone()));
                    parts.push(self.render_value(field, elem, depth + 1));
                }
                parts.push(self.render_const_str(")"));
                self.render_join(parts)
            }
            Type::Named(name) => {
                let name = name.clone();
                self.ensure_instance(&ty);
                if let Some(info) = self.checker.structs.get(&name).cloned() {
                    let display = ty.display();
                    let base = display.split('<').next().unwrap_or(&display).to_string();
                    let mut parts = vec![self.render_const_str(&format!("{base}{{"))];
                    let mut first = true;
                    for (i, (fname, fty)) in info.fields.iter().enumerate() {
                        if fname.starts_with('$') {
                            continue;
                        }
                        if !first {
                            parts.push(self.render_const_str(", "));
                        }
                        first = false;
                        parts.push(self.render_const_str(&format!("{fname}=")));
                        let field = self.temp(fty.clone());
                        self.emit(Inst::FieldLoad(field, v, i, fty.clone()));
                        parts.push(self.render_value(field, fty, depth + 1));
                    }
                    parts.push(self.render_const_str("}"));
                    return self.render_join(parts);
                }
                if let Some(info) = self.checker.enums.get(&name).cloned() {
                    let out = self.new_local(Type::Str);
                    let tag = self.temp(Type::Int);
                    self.emit(Inst::FieldLoad(tag, v, 0, Type::Int));
                    let end_l = self.label("render_enum_end");
                    for (vi, (vname, payload_tys)) in info.variants.iter().enumerate() {
                        let case_l = self.label("render_enum_case");
                        let next_l = self.label("render_enum_next");
                        let want = self.const_int(vi as i64);
                        let is_case = self.temp(Type::Bool);
                        self.emit(Inst::Bin(is_case, BinOp::Eq, tag, want, Type::Int));
                        self.emit(Inst::BrCond(is_case, case_l.clone(), next_l.clone()));
                        self.emit(Inst::Label(case_l));
                        if payload_tys.is_empty() {
                            let text = self.render_const_str(vname);
                            self.emit(Inst::StoreLocal(out, text));
                        } else {
                            let mut parts = vec![self.render_const_str(&format!("{vname}("))];
                            for (pi, pty) in payload_tys.iter().enumerate() {
                                if pi > 0 {
                                    parts.push(self.render_const_str(", "));
                                }
                                let field = self.temp(pty.clone());
                                self.emit(Inst::FieldLoad(field, v, pi + 1, pty.clone()));
                                parts.push(self.render_value(field, pty, depth + 1));
                            }
                            parts.push(self.render_const_str(")"));
                            let joined = self.render_join(parts);
                            self.emit(Inst::StoreLocal(out, joined));
                        }
                        self.emit(Inst::Br(end_l.clone()));
                        self.emit(Inst::Label(next_l));
                    }
                    let unknown = self.render_const_str(&format!("<{}>", ty.display()));
                    self.emit(Inst::StoreLocal(out, unknown));
                    self.emit(Inst::Br(end_l.clone()));
                    self.emit(Inst::Label(end_l));
                    let result = self.temp(Type::Str);
                    self.emit(Inst::LoadLocal(result, out));
                    return result;
                }
                self.render_const_str(&format!("<{}>", ty.display()))
            }
            _ => self.render_const_str(&format!("<{}>", ty.display())),
        }
    }

    fn i128_to_string(&mut self, v: Temp, signed: bool) -> Temp {
        let parts = self.unbox128(v);
        let zero = self.const_int(0);
        let is_neg = if signed {
            self.cmp64(BinOp::Lt, parts.1, zero, true)
        } else {
            self.const_bool(false)
        };
        let abs = self.abs128_cond(parts, is_neg);
        let cur_lo = self.new_local(Type::UInt64);
        let cur_hi = self.new_local(Type::UInt64);
        self.emit(Inst::StoreLocal(cur_lo, abs.0));
        self.emit(Inst::StoreLocal(cur_hi, abs.1));
        let out_id = self.new_local(Type::Str);
        let empty = self.temp(Type::Str);
        self.emit(Inst::ConstStr(empty, String::new()));
        self.emit(Inst::StoreLocal(out_id, empty));
        let loop_l = self.label("i128_str_loop");
        let end_l = self.label("i128_str_end");
        self.emit(Inst::Br(loop_l.clone()));
        self.emit(Inst::Label(loop_l.clone()));
        let cl = self.temp(Type::UInt64);
        self.emit(Inst::LoadLocal(cl, cur_lo));
        let ch = self.temp(Type::UInt64);
        self.emit(Inst::LoadLocal(ch, cur_hi));
        let ten = self.const_int(10);
        let (q, r) = self.divmod128u((cl, ch), (ten, zero));
        let digit = self.wbin_c(BinOp::Add, r.0, 48);
        let digit_str = self.temp(Type::Str);
        self.emit(Inst::RtCall(
            digit_str,
            "yev_rt_char_string",
            vec![digit],
            Type::Str,
        ));
        let cur_out = self.temp(Type::Str);
        self.emit(Inst::LoadLocal(cur_out, out_id));
        let joined = self.temp(Type::Str);
        self.emit(Inst::RtCall(
            joined,
            "yev_rt_string_concat",
            vec![digit_str, cur_out],
            Type::Str,
        ));
        self.emit(Inst::StoreLocal(out_id, joined));
        self.emit(Inst::StoreLocal(cur_lo, q.0));
        self.emit(Inst::StoreLocal(cur_hi, q.1));
        let q_zero = self.cmp128(BinOp::Eq, q, (zero, zero), false);
        self.emit(Inst::BrCond(q_zero, end_l.clone(), loop_l.clone()));
        self.emit(Inst::Label(end_l));
        let result_id = self.new_local(Type::Str);
        let body = self.temp(Type::Str);
        self.emit(Inst::LoadLocal(body, out_id));
        self.emit(Inst::StoreLocal(result_id, body));
        let neg_l = self.label("i128_str_neg");
        let done_l = self.label("i128_str_done");
        self.emit(Inst::BrCond(is_neg, neg_l.clone(), done_l.clone()));
        self.emit(Inst::Label(neg_l));
        let minus = self.temp(Type::Str);
        self.emit(Inst::ConstStr(minus, "-".to_string()));
        let with_minus = self.temp(Type::Str);
        self.emit(Inst::RtCall(
            with_minus,
            "yev_rt_string_concat",
            vec![minus, body],
            Type::Str,
        ));
        self.emit(Inst::StoreLocal(result_id, with_minus));
        self.emit(Inst::Br(done_l.clone()));
        self.emit(Inst::Label(done_l));
        let out = self.temp(Type::Str);
        self.emit(Inst::LoadLocal(out, result_id));
        out
    }
    fn f16_to_float(&mut self, bits: Temp) -> Temp {
        // Widen binary16 to Float via runtime-free bit
        // construction: use Convert Float32 path after
        // building f32 bits in an Int, then bit-cast via
        // runtime helper is unavailable, so compute with
        // Float arithmetic on sign/exp/frac fields.
        let sign_bit = self.wbin_c(BinOp::Shr, bits, 15);
        let exp = {
            let shifted = self.wbin_c(BinOp::Shr, bits, 10);
            self.wbin_c(BinOp::BitAnd, shifted, 31)
        };
        let frac = self.wbin_c(BinOp::BitAnd, bits, 1023);
        let exp_f = self.temp(Type::Float);
        self.emit(Inst::Convert(exp_f, exp, Type::UInt64, Type::Float));
        let frac_f = self.temp(Type::Float);
        self.emit(Inst::Convert(frac_f, frac, Type::UInt64, Type::Float));
        let sign_f = self.temp(Type::Float);
        self.emit(Inst::Convert(sign_f, sign_bit, Type::UInt64, Type::Float));
        // magnitude via locals and branches on exp class
        let mag_id = self.new_local(Type::Float);
        let zero_f = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(zero_f, 0.0));
        self.emit(Inst::StoreLocal(mag_id, zero_f));
        let is_zero_exp = self.cmp64_c(BinOp::Eq, exp, 0, false);
        let is_inf_exp = self.cmp64_c(BinOp::Eq, exp, 31, false);
        let sub_l = self.label("f16_sub");
        let check_inf_l = self.label("f16_check_inf");
        let inf_l = self.label("f16_inf");
        let normal_l = self.label("f16_normal");
        let end_l = self.label("f16_end");
        self.emit(Inst::BrCond(
            is_zero_exp,
            sub_l.clone(),
            check_inf_l.clone(),
        ));
        self.emit(Inst::Label(sub_l));
        // frac/1024 * 2^-14
        let m = self.temp(Type::Float);
        let c1024 = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(c1024, 1024.0));
        self.emit(Inst::Bin(m, BinOp::Div, frac_f, c1024, Type::Float));
        let scale = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(scale, f64::powi(2.0, -14)));
        let v = self.temp(Type::Float);
        self.emit(Inst::Bin(v, BinOp::Mul, m, scale, Type::Float));
        self.emit(Inst::StoreLocal(mag_id, v));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(check_inf_l));
        self.emit(Inst::BrCond(is_inf_exp, inf_l.clone(), normal_l.clone()));
        self.emit(Inst::Label(inf_l));
        let frac_zero = self.cmp64_c(BinOp::Eq, frac, 0, false);
        let inf_only_l = self.label("f16_inf_only");
        let nan_l = self.label("f16_nan");
        let inf_end_l = self.label("f16_inf_end");
        self.emit(Inst::BrCond(frac_zero, inf_only_l.clone(), nan_l.clone()));
        self.emit(Inst::Label(inf_only_l));
        let inf = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(inf, f64::INFINITY));
        self.emit(Inst::StoreLocal(mag_id, inf));
        self.emit(Inst::Br(inf_end_l.clone()));
        self.emit(Inst::Label(nan_l));
        let nan = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(nan, f64::NAN));
        self.emit(Inst::StoreLocal(mag_id, nan));
        self.emit(Inst::Br(inf_end_l.clone()));
        self.emit(Inst::Label(inf_end_l));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(normal_l));
        // (1+frac/1024) * 2^(exp-15): loop multiply/divide
        let mant = self.temp(Type::Float);
        let c1024b = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(c1024b, 1024.0));
        let frac_part = self.temp(Type::Float);
        self.emit(Inst::Bin(
            frac_part,
            BinOp::Div,
            frac_f,
            c1024b,
            Type::Float,
        ));
        let one_f = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(one_f, 1.0));
        self.emit(Inst::Bin(mant, BinOp::Add, one_f, frac_part, Type::Float));
        let val_id = self.new_local(Type::Float);
        self.emit(Inst::StoreLocal(val_id, mant));
        let e_id = self.new_local(Type::Int);
        let e_start = self.wbin_c(BinOp::Sub, exp, 15);
        self.emit(Inst::StoreLocal(e_id, e_start));
        let loop_l = self.label("f16_pow_loop");
        let up_l = self.label("f16_pow_up");
        let down_l = self.label("f16_pow_down");
        let pow_end_l = self.label("f16_pow_end");
        self.emit(Inst::Br(loop_l.clone()));
        self.emit(Inst::Label(loop_l.clone()));
        let e = self.temp(Type::Int);
        self.emit(Inst::LoadLocal(e, e_id));
        let e_pos = self.cmp64_c(BinOp::Gt, e, 0, true);
        let e_neg = self.cmp64_c(BinOp::Lt, e, 0, true);
        self.emit(Inst::BrCond(e_pos, up_l.clone(), down_l.clone()));
        self.emit(Inst::Label(up_l));
        let cur = self.temp(Type::Float);
        self.emit(Inst::LoadLocal(cur, val_id));
        let two = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(two, 2.0));
        let doubled = self.temp(Type::Float);
        self.emit(Inst::Bin(doubled, BinOp::Mul, cur, two, Type::Float));
        self.emit(Inst::StoreLocal(val_id, doubled));
        let e_dec = self.wbin_c(BinOp::Sub, e, 1);
        self.emit(Inst::StoreLocal(e_id, e_dec));
        self.emit(Inst::Br(loop_l.clone()));
        self.emit(Inst::Label(down_l));
        let halve_l = self.label("f16_pow_halve");
        self.emit(Inst::BrCond(e_neg, halve_l.clone(), pow_end_l.clone()));
        self.emit(Inst::Label(halve_l));
        let cur2 = self.temp(Type::Float);
        self.emit(Inst::LoadLocal(cur2, val_id));
        let half = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(half, 0.5));
        let halved = self.temp(Type::Float);
        self.emit(Inst::Bin(halved, BinOp::Mul, cur2, half, Type::Float));
        self.emit(Inst::StoreLocal(val_id, halved));
        let e_inc = self.wbin_c(BinOp::Add, e, 1);
        self.emit(Inst::StoreLocal(e_id, e_inc));
        self.emit(Inst::Br(loop_l.clone()));
        self.emit(Inst::Label(pow_end_l));
        let val = self.temp(Type::Float);
        self.emit(Inst::LoadLocal(val, val_id));
        self.emit(Inst::StoreLocal(mag_id, val));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(end_l));
        let magnitude = self.temp(Type::Float);
        self.emit(Inst::LoadLocal(magnitude, mag_id));
        // apply sign: magnitude * (1 - 2*sign)
        let two_f = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(two_f, 2.0));
        let twice_sign = self.temp(Type::Float);
        self.emit(Inst::Bin(
            twice_sign,
            BinOp::Mul,
            two_f,
            sign_f,
            Type::Float,
        ));
        let one_fb = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(one_fb, 1.0));
        let factor = self.temp(Type::Float);
        self.emit(Inst::Bin(
            factor,
            BinOp::Sub,
            one_fb,
            twice_sign,
            Type::Float,
        ));
        let out = self.temp(Type::Float);
        self.emit(Inst::Bin(out, BinOp::Mul, magnitude, factor, Type::Float));
        out
    }

    fn round_ties_even_int(&mut self, v: Temp) -> Temp {
        // v >= 0 Float; returns Int rounded ties-to-even.
        let trunc = self.temp(Type::Int);
        self.emit(Inst::Convert(trunc, v, Type::Float, Type::Int));
        let trunc_f = self.temp(Type::Float);
        self.emit(Inst::Convert(trunc_f, trunc, Type::Int, Type::Float));
        let frac = self.temp(Type::Float);
        self.emit(Inst::Bin(frac, BinOp::Sub, v, trunc_f, Type::Float));
        let half = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(half, 0.5));
        let gt = self.temp(Type::Bool);
        self.emit(Inst::Bin(gt, BinOp::Gt, frac, half, Type::Float));
        let eq = self.temp(Type::Bool);
        self.emit(Inst::Bin(eq, BinOp::Eq, frac, half, Type::Float));
        let odd_bit = self.wbin_c(BinOp::BitAnd, trunc, 1);
        let is_odd = self.cmp64_c(BinOp::Eq, odd_bit, 1, false);
        let tie_up = self.temp(Type::Bool);
        self.emit(Inst::Bin(tie_up, BinOp::And, eq, is_odd, Type::Bool));
        let up = self.temp(Type::Bool);
        self.emit(Inst::Bin(up, BinOp::Or, gt, tie_up, Type::Bool));
        self.wbin(BinOp::Add, trunc, up)
    }
    fn float_to_f16(&mut self, v: Temp) -> Temp {
        let result_id = self.new_local(Type::Int);
        let zero = self.const_int(0);
        self.emit(Inst::StoreLocal(result_id, zero));
        let end_l = self.label("f16_from_end");
        // NaN
        let is_nan = self.temp(Type::Bool);
        self.emit(Inst::Bin(is_nan, BinOp::NotEq, v, v, Type::Float));
        let nan_l = self.label("f16_from_nan");
        let not_nan_l = self.label("f16_from_not_nan");
        self.emit(Inst::BrCond(is_nan, nan_l.clone(), not_nan_l.clone()));
        self.emit(Inst::Label(nan_l));
        let nan_bits = self.const_int(0x7e00);
        self.emit(Inst::StoreLocal(result_id, nan_bits));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(not_nan_l));
        let zero_f = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(zero_f, 0.0));
        let is_neg = self.temp(Type::Bool);
        self.emit(Inst::Bin(is_neg, BinOp::Lt, v, zero_f, Type::Float));
        // -0.0 sign: 1/v < 0
        let one_f = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(one_f, 1.0));
        let recip = self.temp(Type::Float);
        self.emit(Inst::Bin(recip, BinOp::Div, one_f, v, Type::Float));
        let recip_neg = self.temp(Type::Bool);
        self.emit(Inst::Bin(recip_neg, BinOp::Lt, recip, zero_f, Type::Float));
        let sign_bool = self.temp(Type::Bool);
        self.emit(Inst::Bin(
            sign_bool,
            BinOp::Or,
            is_neg,
            recip_neg,
            Type::Bool,
        ));
        let sign_bits = self.wbin_c(BinOp::Shl, sign_bool, 15);
        let neg_one_f = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(neg_one_f, -1.0));
        let neg_v = self.temp(Type::Float);
        self.emit(Inst::Bin(neg_v, BinOp::Mul, v, neg_one_f, Type::Float));
        let abs_id = self.new_local(Type::Float);
        self.emit(Inst::StoreLocal(abs_id, v));
        let abs_neg_l = self.label("f16_abs_neg");
        let abs_end_l = self.label("f16_abs_end");
        self.emit(Inst::BrCond(is_neg, abs_neg_l.clone(), abs_end_l.clone()));
        self.emit(Inst::Label(abs_neg_l));
        self.emit(Inst::StoreLocal(abs_id, neg_v));
        self.emit(Inst::Br(abs_end_l.clone()));
        self.emit(Inst::Label(abs_end_l));
        let abs_v = self.temp(Type::Float);
        self.emit(Inst::LoadLocal(abs_v, abs_id));
        // inf / overflow threshold
        let limit = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(limit, 65520.0));
        let too_big = self.temp(Type::Bool);
        self.emit(Inst::Bin(too_big, BinOp::Ge, abs_v, limit, Type::Float));
        let big_l = self.label("f16_from_big");
        let small_l = self.label("f16_from_small");
        self.emit(Inst::BrCond(too_big, big_l.clone(), small_l.clone()));
        self.emit(Inst::Label(big_l));
        let inf_bits = self.wbin_c(BinOp::BitOr, sign_bits, 0x7c00);
        self.emit(Inst::StoreLocal(result_id, inf_bits));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(small_l));
        let is_zero = self.temp(Type::Bool);
        self.emit(Inst::Bin(is_zero, BinOp::Eq, abs_v, zero_f, Type::Float));
        let zero_l = self.label("f16_from_zero");
        let norm_l = self.label("f16_from_norm");
        self.emit(Inst::BrCond(is_zero, zero_l.clone(), norm_l.clone()));
        self.emit(Inst::Label(zero_l));
        self.emit(Inst::StoreLocal(result_id, sign_bits));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(norm_l));
        // normalize a into [1,2), tracking exp
        let a_id = self.new_local(Type::Float);
        self.emit(Inst::StoreLocal(a_id, abs_v));
        let exp_id = self.new_local(Type::Int);
        self.emit(Inst::StoreLocal(exp_id, zero));
        let up_loop = self.label("f16_norm_up");
        let up_body = self.label("f16_norm_up_body");
        let down_loop = self.label("f16_norm_down");
        let down_body = self.label("f16_norm_down_body");
        let norm_done = self.label("f16_norm_done");
        self.emit(Inst::Br(up_loop.clone()));
        self.emit(Inst::Label(up_loop.clone()));
        let a1 = self.temp(Type::Float);
        self.emit(Inst::LoadLocal(a1, a_id));
        let two_f = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(two_f, 2.0));
        let ge_two = self.temp(Type::Bool);
        self.emit(Inst::Bin(ge_two, BinOp::Ge, a1, two_f, Type::Float));
        self.emit(Inst::BrCond(ge_two, up_body.clone(), down_loop.clone()));
        self.emit(Inst::Label(up_body));
        let half_f = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(half_f, 0.5));
        let a_halved = self.temp(Type::Float);
        self.emit(Inst::Bin(a_halved, BinOp::Mul, a1, half_f, Type::Float));
        self.emit(Inst::StoreLocal(a_id, a_halved));
        let e1 = self.temp(Type::Int);
        self.emit(Inst::LoadLocal(e1, exp_id));
        let e1_inc = self.wbin_c(BinOp::Add, e1, 1);
        self.emit(Inst::StoreLocal(exp_id, e1_inc));
        self.emit(Inst::Br(up_loop.clone()));
        self.emit(Inst::Label(down_loop.clone()));
        let a2 = self.temp(Type::Float);
        self.emit(Inst::LoadLocal(a2, a_id));
        let lt_one = self.temp(Type::Bool);
        self.emit(Inst::Bin(lt_one, BinOp::Lt, a2, one_f, Type::Float));
        self.emit(Inst::BrCond(lt_one, down_body.clone(), norm_done.clone()));
        self.emit(Inst::Label(down_body));
        let a_doubled = self.temp(Type::Float);
        self.emit(Inst::Bin(a_doubled, BinOp::Mul, a2, two_f, Type::Float));
        self.emit(Inst::StoreLocal(a_id, a_doubled));
        let e2 = self.temp(Type::Int);
        self.emit(Inst::LoadLocal(e2, exp_id));
        let e2_dec = self.wbin_c(BinOp::Sub, e2, 1);
        self.emit(Inst::StoreLocal(exp_id, e2_dec));
        self.emit(Inst::Br(down_loop.clone()));
        self.emit(Inst::Label(norm_done));
        let exp_v = self.temp(Type::Int);
        self.emit(Inst::LoadLocal(exp_v, exp_id));
        let a_v = self.temp(Type::Float);
        self.emit(Inst::LoadLocal(a_v, a_id));
        let subnormal = self.cmp64_c(BinOp::Lt, exp_v, -14, true);
        let sub_l = self.label("f16_from_sub");
        let normal_l = self.label("f16_from_normal");
        self.emit(Inst::BrCond(subnormal, sub_l.clone(), normal_l.clone()));
        self.emit(Inst::Label(sub_l));
        let scale = self.temp(Type::Float);
        self.emit(Inst::ConstFloat(scale, 16777216.0));
        let scaled = self.temp(Type::Float);
        self.emit(Inst::Bin(scaled, BinOp::Mul, abs_v, scale, Type::Float));
        let m = self.round_ties_even_int(scaled);
        let bits = self.wbin(BinOp::BitOr, sign_bits, m);
        self.emit(Inst::StoreLocal(result_id, bits));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(normal_l));
        let mant_frac = {
            let diff = self.temp(Type::Float);
            self.emit(Inst::Bin(diff, BinOp::Sub, a_v, one_f, Type::Float));
            let c = self.temp(Type::Float);
            self.emit(Inst::ConstFloat(c, 1024.0));
            let scaled = self.temp(Type::Float);
            self.emit(Inst::Bin(scaled, BinOp::Mul, diff, c, Type::Float));
            self.round_ties_even_int(scaled)
        };
        // mantissa may round up to 1024
        let mant_id = self.new_local(Type::Int);
        self.emit(Inst::StoreLocal(mant_id, mant_frac));
        let exp2_id = self.new_local(Type::Int);
        self.emit(Inst::StoreLocal(exp2_id, exp_v));
        let carry = self.cmp64_c(BinOp::Eq, mant_frac, 1024, false);
        let carry_l = self.label("f16_mant_carry");
        let carry_end = self.label("f16_mant_carry_end");
        self.emit(Inst::BrCond(carry, carry_l.clone(), carry_end.clone()));
        self.emit(Inst::Label(carry_l));
        self.emit(Inst::StoreLocal(mant_id, zero));
        let exp_inc = self.wbin_c(BinOp::Add, exp_v, 1);
        self.emit(Inst::StoreLocal(exp2_id, exp_inc));
        self.emit(Inst::Br(carry_end.clone()));
        self.emit(Inst::Label(carry_end));
        let exp_final = self.temp(Type::Int);
        self.emit(Inst::LoadLocal(exp_final, exp2_id));
        let mant_final = self.temp(Type::Int);
        self.emit(Inst::LoadLocal(mant_final, mant_id));
        let overflow = self.cmp64_c(BinOp::Gt, exp_final, 15, true);
        let ovf_l = self.label("f16_from_ovf");
        let ok_l = self.label("f16_from_ok");
        self.emit(Inst::BrCond(overflow, ovf_l.clone(), ok_l.clone()));
        self.emit(Inst::Label(ovf_l));
        let inf2 = self.wbin_c(BinOp::BitOr, sign_bits, 0x7c00);
        self.emit(Inst::StoreLocal(result_id, inf2));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(ok_l));
        let biased = self.wbin_c(BinOp::Add, exp_final, 15);
        let exp_bits = self.wbin_c(BinOp::Shl, biased, 10);
        let bits0 = self.wbin(BinOp::BitOr, sign_bits, exp_bits);
        let bits = self.wbin(BinOp::BitOr, bits0, mant_final);
        self.emit(Inst::StoreLocal(result_id, bits));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(end_l));
        let out = self.temp(Type::Float16);
        self.emit(Inst::LoadLocal(out, result_id));
        out
    }
    fn f16_binary(&mut self, op: BinOp, lt: Temp, rt: Temp) -> (Temp, Type) {
        let lf = self.f16_to_float(lt);
        let rf = self.f16_to_float(rt);
        match op {
            BinOp::Eq | BinOp::NotEq | BinOp::Lt | BinOp::Le | BinOp::Gt | BinOp::Ge => {
                let t = self.temp(Type::Bool);
                self.emit(Inst::Bin(t, op, lf, rf, Type::Float));
                (t, Type::Bool)
            }
            _ => {
                let r = self.temp(Type::Float);
                self.emit(Inst::Bin(r, op, lf, rf, Type::Float));
                (self.float_to_f16(r), Type::Float16)
            }
        }
    }
    /// Closure72-a: every call goes through here so an
    /// owned receiver temporary queued by `call_inner`
    /// (borrowed-`self` method on a temporary, builtin
    /// method on a `List<drop>` temporary, operator or
    /// index-`get` receiver) is destroyed exactly once
    /// after the result exists, before the surrounding
    /// expression continues. Entries are keyed by call
    /// span: a nested call in an argument flushes only
    /// its own receiver, never the outer one whose
    /// arguments are still being evaluated.
    fn call(
        &mut self,
        span: Span,
        callee: &Expr,
        args: &[Expr],
        expected: Option<&Type>,
    ) -> (Temp, Type) {
        let result = self.call_inner(span, callee, args, expected);
        let mut i = 0;
        while i < self.pending_temp_drops.len() {
            if self.pending_temp_drops[i].0 == (span.line, span.col) {
                let (_, temp, ty) = self.pending_temp_drops.remove(i);
                let id = self.new_local(ty.clone());
                self.emit(Inst::StoreLocal(id, temp));
                self.emit_drop_local(id, &ty);
            } else {
                i += 1;
            }
        }
        result
    }

    fn call_inner(
        &mut self,
        span: Span,
        callee: &Expr,
        args: &[Expr],
        expected: Option<&Type>,
    ) -> (Temp, Type) {
        // `$asyncdirect$<key>`: body of an async spawn wrapper (or
        // async fn-value wrapper) direct-calling the underlying
        // function/method/captured closure without spawning again.
        // `$asyncvirtual$<owner>$<method>$<chosen_key>`:
        // body of an async spawn wrapper for a virtual
        // async method (closure batch 15). Dispatch happens
        // here, inside the spawned thread, on the deep
        // copy of the receiver captured by the wrapper;
        // the selected override body then runs directly on
        // this thread, exactly like `$asyncdirect$`.
        if let ExprKind::Name(name) = &callee.kind {
            if let Some(rest) = name.strip_prefix("$asyncvirtual$") {
                let mut parts = rest.splitn(3, '$');
                let owner = parts.next().unwrap_or("").to_string();
                let method = parts.next().unwrap_or("").to_string();
                let chosen_key = parts.next().unwrap_or("").to_string();
                let sig = self.checker.fns.get(&chosen_key).cloned().unwrap();
                let mut arg_temps = Vec::new();
                for (arg, pty) in args.iter().zip(sig.params.iter()) {
                    arg_temps.push(self.expr(arg, Some(pty)).0);
                }
                let base_t = arg_temps[0];
                let rest_temps: Vec<Temp> = arg_temps.iter().skip(1).copied().collect();
                return self.virtual_call_key(
                    &owner,
                    &method,
                    &chosen_key,
                    base_t,
                    rest_temps,
                    &sig.ret.clone(),
                );
            }
        }
        if let ExprKind::Name(name) = &callee.kind {
            if let Some(target) = name.strip_prefix("$asyncdirect$") {
                let target = target.to_string();
                if let Some(v) = self.lookup(&target) {
                    if let Type::Fn(_, params, ret) = v.ty.clone() {
                        let callee_t = self.temp(v.ty.clone());
                        self.emit(Inst::LoadLocal(callee_t, v.id));
                        let mut arg_temps = Vec::new();
                        for (arg, pty) in args.iter().zip(params.iter()) {
                            arg_temps.push(self.expr(arg, Some(pty)).0);
                        }
                        let mut arg_tys = vec![Type::Int];
                        arg_tys.extend(params.iter().cloned());
                        let t = self.temp((*ret).clone());
                        self.emit(Inst::CallIndirect(
                            t,
                            callee_t,
                            arg_temps,
                            arg_tys,
                            (*ret).clone(),
                        ));
                        return (t, *ret);
                    }
                }
                let sig = self.checker.fns.get(&target).cloned().unwrap();
                let mut arg_temps = Vec::new();
                for (arg, pty) in args.iter().zip(sig.params.iter()) {
                    arg_temps.push(self.expr(arg, Some(pty)).0);
                }
                let t = self.temp(sig.ret.clone());
                self.emit(Inst::Call(
                    t,
                    target,
                    arg_temps,
                    sig.params.clone(),
                    sig.ret.clone(),
                ));
                return (t, sig.ret);
            }
        }
        if let ExprKind::Name(name) = &callee.kind {
            if name == "super" && self.lookup("super").is_none() {
                return self.super_call(args);
            }
        }
        if let ExprKind::Field(base, method) = &callee.kind {
            // The receiver is evaluated exactly once; dispatch uses
            // its actual type.
            let (base_t, base_ty) = self.expr_borrowed(base);
            if let Type::Dyn(trait_name, _dyn_binds) = base_ty.deref_ty() {
                if let Some(sig) = self
                    .checker
                    .dyn_operator_sig(&trait_name, &_dyn_binds, method)
                {
                    let mut dyn_args: Vec<(Temp, Type)> = Vec::new();
                    for (arg, pty) in args.iter().zip(sig.params.iter().skip(1)) {
                        dyn_args.push(self.expr(arg, Some(pty)));
                    }
                    if let Some(result) =
                        self.dyn_call_temp(base_t, &trait_name, &_dyn_binds, method, dyn_args)
                    {
                        return result;
                    }
                }
            }
            let owner = match base_ty.deref_ty() {
                Type::Named(n) => Some(n),
                Type::Str => Some("String".to_string()),
                Type::List(_) | Type::Option(_) | Type::Result(_, _) => {
                    crate::checker::builtin_concrete_owner(&base_ty)
                }
                Type::Int => Some("Int".to_string()),
                Type::Int8 => Some("Int8".to_string()),
                Type::Int16 => Some("Int16".to_string()),
                Type::Int32 => Some("Int32".to_string()),
                Type::Byte => Some("Byte".to_string()),
                Type::UInt16 => Some("UInt16".to_string()),
                Type::UInt32 => Some("UInt32".to_string()),
                Type::UInt64 => Some("UInt64".to_string()),
                // Closure50-a: user `impl Int128` methods were
                // never dispatched (owner was None).
                Type::Int128 => Some("Int128".to_string()),
                Type::UInt128 => Some("UInt128".to_string()),
                Type::Float => Some("Float".to_string()),
                Type::Float16 => Some("Float16".to_string()),
                Type::Float32 => Some("Float32".to_string()),
                Type::Char => Some("Char".to_string()),
                Type::Bool => Some("Bool".to_string()),
                Type::Tuple(_) => Some("Tuple".to_string()),
                Type::Unit => Some("Unit".to_string()),
                Type::Fn(_, _, _) => Some("Fn".to_string()),
                _ => None,
            };
            if let Some(owner) = owner {
                // Resolution order: static class, then ancestors.
                let found = self.checker.lookup_method(&owner, method);
                if let Some((lookup_owner, lookup_key, lookup_has_self)) = found {
                    // The overload the checker chose by argument
                    // types (candidates merge the class chain);
                    // a single candidate needs no choice.
                    let candidates: Vec<(String, String, bool)> = self
                        .checker
                        .method_candidates(&owner, method)
                        .into_iter()
                        .filter(|(_, _, hs)| *hs)
                        .collect();
                    let chosen = self
                        .checker
                        .overload_call_keys
                        .get(&(span.line, span.col))
                        .cloned()
                        .filter(|k| candidates.iter().any(|(_, ck, _)| ck == k));
                    let (mut decl_owner, mut chosen_key) = match &chosen {
                        Some(k) => (
                            candidates
                                .iter()
                                .find(|(_, ck, _)| ck == k)
                                .map(|(o, _, _)| o.clone())
                                .unwrap_or_else(|| lookup_owner.clone()),
                            k.clone(),
                        ),
                        None if candidates.len() == 1 => {
                            (candidates[0].0.clone(), candidates[0].1.clone())
                        }
                        None => (lookup_owner.clone(), lookup_key.clone()),
                    };
                    let has_self = lookup_has_self || !candidates.is_empty();
                    // One possible implementation in the closed
                    // world calls directly, even when the static
                    // declaration is abstract.
                    let dispatch_groups = if self.is_super_base(base) {
                        Vec::new()
                    } else {
                        self.checker
                            .dispatch_targets_key(&owner, method, &chosen_key)
                    };
                    if dispatch_groups.len() == 1 {
                        decl_owner = dispatch_groups[0].2.clone();
                        chosen_key = dispatch_groups[0].1.clone();
                    }
                    if has_self {
                        // Generic method: direct call to the
                        // instantiation recorded by the checker.
                        let template_key = if self.checker.generic_fns.contains_key(&chosen_key) {
                            chosen_key.clone()
                        } else {
                            format!("{decl_owner}${method}")
                        };
                        if self.checker.generic_fns.contains_key(&template_key) {
                            // A generic trait method called
                            // through a bound records its
                            // instantiation under a trait
                            // key (the concrete owner was
                            // unknown at check time); find
                            // it by call span and retarget
                            // it to this owner.
                            let recorded = self
                                .checker
                                .call_instantiations
                                .get(&(span.line, span.col, template_key.clone()))
                                .cloned()
                                .or_else(|| {
                                    self.checker
                                        .call_instantiations
                                        .iter()
                                        .find(|((l, c, k), _)| {
                                            *l == span.line
                                                && *c == span.col
                                                && k.starts_with("$trait$")
                                        })
                                        .map(|(_, (_, tys))| (template_key.clone(), tys.clone()))
                                });
                            if let Some((template, arg_tys)) = recorded {
                                let concrete_tys: Vec<Type> = arg_tys
                                    .iter()
                                    .map(|t| crate::checker::subst_type(t, &self.subst))
                                    .collect();
                                let mangled = format!(
                                    "{}${}",
                                    template,
                                    concrete_tys
                                        .iter()
                                        .map(crate::checker::type_code)
                                        .collect::<Vec<_>>()
                                        .join("$")
                                );
                                if !self.checker.fns.contains_key(&mangled) {
                                    if let Some(tpl) =
                                        self.checker.generic_fns.get(&template).cloned()
                                    {
                                        let subst: HashMap<String, Type> = tpl
                                            .type_params
                                            .iter()
                                            .map(|(n, _)| n.clone())
                                            .zip(concrete_tys.iter().cloned())
                                            .collect();
                                        let template_sig =
                                            self.checker.fns.get(&template).cloned().unwrap();
                                        let sig = crate::checker::FnSig {
                                            params: template_sig
                                                .params
                                                .iter()
                                                .map(|t| crate::checker::subst_type(t, &subst))
                                                .collect(),
                                            ret: crate::checker::subst_type(
                                                &template_sig.ret,
                                                &subst,
                                            ),
                                            is_async: template_sig.is_async,
                                        };
                                        self.checker.fns.insert(mangled.clone(), sig);
                                        if self.checker.instantiations.len() < 512 {
                                            self.checker.instantiations.push((
                                                tpl,
                                                mangled.clone(),
                                                subst,
                                            ));
                                        }
                                    }
                                }
                                let sig = self.checker.fns.get(&mangled).cloned().unwrap();
                                let self_ty = sig.params.first().cloned().unwrap_or(Type::Unit);
                                // Closure72-a: borrowed-self
                                // generic method on an owned
                                // receiver temporary.
                                if !sig.is_async
                                    && matches!(self_ty, Type::Ref(_, _))
                                    && !matches!(sig.ret, Type::Ref(_, _))
                                {
                                    self.register_temp_receiver_drop(span, base, base_t, &base_ty);
                                }
                                self.temp_types.insert(base_t, self_ty);
                                let mut arg_temps = vec![base_t];
                                for (arg, pty) in args.iter().zip(sig.params.iter().skip(1)) {
                                    arg_temps.push(self.expr(arg, Some(pty)).0);
                                }
                                let t = self.temp(sig.ret.clone());
                                self.emit(Inst::Call(
                                    t,
                                    mangled,
                                    arg_temps,
                                    sig.params.clone(),
                                    sig.ret.clone(),
                                ));
                                return (t, sig.ret);
                            }
                        }
                        // An inherited class method lowers once,
                        // under its declaring class (so `super`
                        // inside it means the declaring class's
                        // parent); generic owners instantiate per
                        // concrete type as before.
                        let concrete = if self.checker.classes.contains_key(&owner) {
                            decl_owner.clone()
                        } else {
                            owner.clone()
                        };
                        if let Some((key, sig)) = self.ensure_method_lowered_key(
                            &decl_owner,
                            method,
                            &chosen_key,
                            &concrete,
                        ) {
                            let self_ty = sig.params.first().cloned().unwrap_or(Type::Unit);
                            self.temp_types.insert(base_t, self_ty.clone());
                            if !matches!(self_ty, Type::Ref(_, _))
                                && !self.checker.is_copy(&base_ty.deref_ty())
                            {
                                if let Some(root) = crate::checker::root_name(base) {
                                    self.mark_moved(&root);
                                }
                            }
                            let mut arg_temps = vec![base_t];
                            for (arg, pty) in args.iter().zip(sig.params.iter().skip(1)) {
                                arg_temps.push(self.expr(arg, Some(pty)).0);
                            }
                            if sig.is_async {
                                // Closure batch 15: an owning
                                // class receiver crosses to the
                                // spawned thread as a deep copy
                                // of the dynamic object, never
                                // as an alias of the caller's
                                // box.
                                if let Type::Named(self_name) = &self_ty {
                                    if self.checker.classes.contains_key(
                                        &crate::checker::Checker::base_owner_name(self_name),
                                    ) {
                                        let copied = self.copy_class_dynamic(arg_temps[0], &owner);
                                        arg_temps[0] = copied;
                                    }
                                }
                                let captures: Vec<(Temp, Type)> = arg_temps
                                    .into_iter()
                                    .zip(sig.params.iter().cloned())
                                    .collect();
                                let ret = sig.ret.clone();
                                if dispatch_groups.len() > 1 {
                                    // Virtual async method:
                                    // dispatch inside the
                                    // wrapper (see
                                    // `$asyncvirtual$`).
                                    return self.spawn_wrapped(captures, ret, |names| {
                                        virtual_call_expr(&owner, method, &chosen_key, names)
                                    });
                                }
                                return self.spawn_wrapped(captures, ret, |names| {
                                    direct_call_expr(&key, names)
                                });
                            }
                            // Closure72-a: borrowed-self
                            // method on an owned receiver
                            // temporary (`make(7).get()`);
                            // owning-self and async receivers
                            // are the callee's/task's to drop.
                            if matches!(self_ty, Type::Ref(_, _))
                                && !matches!(sig.ret, Type::Ref(_, _))
                            {
                                self.register_temp_receiver_drop(span, base, base_t, &base_ty);
                            }
                            // Dynamic dispatch: a virtual call
                            // through a base class selects the
                            // override for the object's actual
                            // class. `super.method(...)` and
                            // single-implementation slots call
                            // directly.
                            if dispatch_groups.len() > 1 {
                                let rest: Vec<Temp> = arg_temps.iter().skip(1).copied().collect();
                                return self.virtual_call_key(
                                    &owner,
                                    method,
                                    &chosen_key,
                                    base_t,
                                    rest,
                                    &sig.ret.clone(),
                                );
                            }
                            let t = self.temp(sig.ret.clone());
                            self.emit(Inst::Call(
                                t,
                                key,
                                arg_temps,
                                sig.params.clone(),
                                sig.ret.clone(),
                            ));
                            return (t, sig.ret);
                        }
                    }
                }
            }
            // Closure72-a: builtin method on an owned
            // destructor-bearing temporary (a
            // `List<Res>`/`Option<Res>` literal or call
            // result: `[make(1)].len()`). The gate inside
            // leaves Char/numeric/String/channel/task
            // receivers untouched.
            self.register_temp_receiver_drop(span, base, base_t, &base_ty);
            // Builtin Char classification/conversion over
            // the full Unicode Character Database tables
            // in src/ucd.rs (binary search, not a
            // major-script subset).
            if base_ty.deref_ty() == Type::Char
                && matches!(
                    method.as_str(),
                    "is_alphabetic"
                        | "is_digit"
                        | "is_numeric"
                        | "is_alphanumeric"
                        | "is_whitespace"
                        | "is_uppercase"
                        | "is_lowercase"
                        | "to_uppercase"
                        | "to_lowercase"
                        | "code_point"
                )
            {
                if method == "code_point" {
                    return (base_t, Type::Int);
                }
                if method == "to_uppercase" || method == "to_lowercase" {
                    let pairs = if method == "to_uppercase" {
                        crate::ucd::UCD_TO_UPPER
                    } else {
                        crate::ucd::UCD_TO_LOWER
                    };
                    let result = self.ucd_case_map(base_t, pairs);
                    return (result, Type::Char);
                }
                let ranges: &[(i64, i64)] = match method.as_str() {
                    "is_alphabetic" => crate::ucd::UCD_ALPHA,
                    "is_digit" => crate::ucd::UCD_DIGIT,
                    "is_numeric" => crate::ucd::UCD_NUMERIC,
                    "is_alphanumeric" => crate::ucd::UCD_ALNUM,
                    "is_whitespace" => crate::ucd::UCD_SPACE,
                    "is_uppercase" => crate::ucd::UCD_UPPER,
                    _ => crate::ucd::UCD_LOWER,
                };
                let result = self.ucd_contains(base_t, ranges);
                return (result, Type::Bool);
            }
            // Builtin numeric methods (wrapping_*/saturating_*/
            // checked_*/abs/min/max/is_nan/...). User methods
            // cannot redefine these names on numeric types.
            if let Some(m) = num_method(method) {
                let recv_ty = base_ty.deref_ty();
                if num_method_ret(&recv_ty, m).is_some() {
                    return self.num_method_call(base_t, &recv_ty, m, args);
                }
            }
            // Channel methods (user methods on other types were
            // already dispatched above; `impl Channel` cannot
            // redefine these names).
            if let Type::Named(owner_name) = base_ty.deref_ty() {
                if let Some(elem) = crate::checker::Checker::channel_elem(&owner_name) {
                    let elem = crate::checker::subst_type(&elem, &self.subst);
                    match method.as_str() {
                        "send" | "try_send" => {
                            let (vt, _) = self.expr(&args[0], Some(&elem));
                            let vt = self.copy_for_thread_boundary(vt, &elem);
                            let ty = Type::Result(Box::new(Type::Unit), Box::new(elem.clone()));
                            let rt = match (method.as_str(), &elem) {
                                ("send", Type::Float) => "yev_rt_channel_send_float",
                                ("send", _) => "yev_rt_channel_send",
                                (_, Type::Float) => "yev_rt_channel_try_send_float",
                                _ => "yev_rt_channel_try_send",
                            };
                            let t = self.temp(ty.clone());
                            self.emit(Inst::RtCall(t, rt, vec![base_t, vt], ty.clone()));
                            return (t, ty);
                        }
                        "recv" | "try_recv" => {
                            let ty = Type::Option(Box::new(elem));
                            let rt = if method == "recv" {
                                "yev_rt_channel_recv"
                            } else {
                                "yev_rt_channel_try_recv"
                            };
                            let t = self.temp(ty.clone());
                            self.emit(Inst::RtCall(t, rt, vec![base_t], ty.clone()));
                            return (t, ty);
                        }
                        "close" | "is_closed" => {
                            let rt = if method == "close" {
                                "yev_rt_channel_close"
                            } else {
                                "yev_rt_channel_is_closed"
                            };
                            let t = self.temp(Type::Bool);
                            self.emit(Inst::RtCall(t, rt, vec![base_t], Type::Bool));
                            return (t, Type::Bool);
                        }
                        "len" | "capacity" => {
                            let rt = if method == "len" {
                                "yev_rt_channel_len"
                            } else {
                                "yev_rt_channel_capacity"
                            };
                            let t = self.temp(Type::Int);
                            self.emit(Inst::RtCall(t, rt, vec![base_t], Type::Int));
                            return (t, Type::Int);
                        }
                        "recv_cancellable" => {
                            let token_ty = Type::Named("CancelToken".to_string());
                            let (token_t, _) = self.expr(&args[0], Some(&token_ty));
                            let ty = Type::Option(Box::new(elem.clone()));
                            let t = self.channel_recv_cancellable(base_t, token_t, &elem);
                            return (t, ty);
                        }
                        "send_cancellable" => {
                            let token_ty = Type::Named("CancelToken".to_string());
                            let (token_t, _) = self.expr(&args[0], Some(&token_ty));
                            let (vt, _) = self.expr(&args[1], Some(&elem));
                            let vt = self.copy_for_thread_boundary(vt, &elem);
                            let ty = Type::Result(Box::new(Type::Unit), Box::new(elem.clone()));
                            let t = self.channel_send_cancellable(base_t, token_t, vt, &elem);
                            return (t, ty);
                        }
                        _ => {}
                    }
                }
            }
            // Lazy generator methods (builtin; `impl Generator`
            // cannot redefine these names).
            if let Type::Named(owner_name) = base_ty.deref_ty() {
                if let Some(elem) = crate::checker::Checker::generator_elem(&owner_name) {
                    let elem = crate::checker::subst_type(&elem, &self.subst);
                    match method.as_str() {
                        "next" => {
                            let ty = Type::Option(Box::new(elem.clone()));
                            let t = self.generator_next_box(base_t, &elem);
                            return (t, ty);
                        }
                        "close" => {
                            let t = self.generator_close_box(base_t, &elem);
                            return (t, Type::Bool);
                        }
                        "is_closed" => {
                            let closed_t = self.temp(Type::Int);
                            self.emit(Inst::FieldLoad(closed_t, base_t, 2, Type::Int));
                            let zero = self.const_int(0);
                            let flag_t = self.temp(Type::Bool);
                            self.emit(Inst::Bin(flag_t, BinOp::NotEq, closed_t, zero, Type::Int));
                            let chan_t = self.temp(Type::Int);
                            self.emit(Inst::FieldLoad(chan_t, base_t, 0, Type::Int));
                            let chan_closed = self.temp(Type::Bool);
                            self.emit(Inst::RtCall(
                                chan_closed,
                                "yev_rt_channel_is_closed",
                                vec![chan_t],
                                Type::Bool,
                            ));
                            let t = self.temp(Type::Bool);
                            self.emit(Inst::Bin(t, BinOp::Or, flag_t, chan_closed, Type::Bool));
                            return (t, Type::Bool);
                        }
                        "take" | "collect" => {
                            if let Some(root) = crate::checker::root_name(base) {
                                self.mark_moved(&root);
                            }
                            let limit_id = if method == "take" {
                                let (limit_t, _) = self.expr(&args[0], Some(&Type::Int));
                                let id = self.new_local(Type::Int);
                                self.emit(Inst::StoreLocal(id, limit_t));
                                Some(id)
                            } else {
                                None
                            };
                            let list_ty = Type::List(Box::new(elem.clone()));
                            let list_t = self.temp(list_ty.clone());
                            self.emit(Inst::RtCall(
                                list_t,
                                "yev_rt_list_new",
                                vec![],
                                list_ty.clone(),
                            ));
                            let list_id = self.new_local(list_ty.clone());
                            self.emit(Inst::StoreLocal(list_id, list_t));
                            let count_id = self.new_local(Type::Int);
                            let zero = self.const_int(0);
                            self.emit(Inst::StoreLocal(count_id, zero));
                            let cond_l = self.label("gen_take_cond");
                            let body_l = self.label("gen_take_body");
                            let end_l = self.label("gen_take_end");
                            self.emit(Inst::Br(cond_l.clone()));
                            self.emit(Inst::Label(cond_l.clone()));
                            if let Some(limit_id) = limit_id {
                                let count_t = self.temp(Type::Int);
                                self.emit(Inst::LoadLocal(count_t, count_id));
                                let limit_t = self.temp(Type::Int);
                                self.emit(Inst::LoadLocal(limit_t, limit_id));
                                let more_t = self.temp(Type::Bool);
                                self.emit(Inst::Bin(
                                    more_t,
                                    BinOp::Lt,
                                    count_t,
                                    limit_t,
                                    Type::Int,
                                ));
                                let next_l = self.label("gen_take_next");
                                self.emit(Inst::BrCond(more_t, next_l.clone(), end_l.clone()));
                                self.emit(Inst::Label(next_l));
                            }
                            let val_t = self.generator_next_box(base_t, &elem);
                            let tag_t = self.temp(Type::Int);
                            self.emit(Inst::FieldLoad(tag_t, val_t, 0, Type::Int));
                            let one = self.const_int(1);
                            let is_some = self.temp(Type::Bool);
                            self.emit(Inst::Bin(is_some, BinOp::Eq, tag_t, one, Type::Int));
                            self.emit(Inst::BrCond(is_some, body_l.clone(), end_l.clone()));
                            self.emit(Inst::Label(body_l));
                            let elem_t = self.temp(elem.clone());
                            self.emit(Inst::FieldLoad(elem_t, val_t, 1, elem.clone()));
                            let cur_list_t = self.temp(list_ty.clone());
                            self.emit(Inst::LoadLocal(cur_list_t, list_id));
                            let pushed = self.temp(Type::Unit);
                            self.emit(Inst::RtCall(
                                pushed,
                                "yev_rt_list_push",
                                vec![cur_list_t, elem_t],
                                Type::Unit,
                            ));
                            let count_t = self.temp(Type::Int);
                            self.emit(Inst::LoadLocal(count_t, count_id));
                            let one2 = self.const_int(1);
                            let next_count = self.temp(Type::Int);
                            self.emit(Inst::Bin(next_count, BinOp::Add, count_t, one2, Type::Int));
                            self.emit(Inst::StoreLocal(count_id, next_count));
                            self.emit(Inst::Br(cond_l));
                            self.emit(Inst::Label(end_l));
                            // `take`/`collect` consume the
                            // generator: close and join the
                            // producer even when `take` stopped
                            // early (or asked for zero items).
                            self.generator_close_box(base_t, &elem);
                            let t = self.temp(list_ty.clone());
                            self.emit(Inst::LoadLocal(t, list_id));
                            return (t, list_ty);
                        }
                        _ => {}
                    }
                }
                if owner_name == "CancelToken" {
                    match method.as_str() {
                        "cancel" => {
                            let t = self.temp(Type::Bool);
                            self.emit(Inst::RtCall(
                                t,
                                "yev_rt_channel_close",
                                vec![base_t],
                                Type::Bool,
                            ));
                            return (t, Type::Bool);
                        }
                        "is_cancelled" => {
                            let t = self.token_cancelled(base_t);
                            return (t, Type::Bool);
                        }
                        _ => {}
                    }
                }
            }
            match method.as_str() {
                // Closure30-a: a bound method on a type
                // parameter (`x.get()` where `U:
                // Iter<Item = Int>`) is not a builtin
                // list/string method. The template body
                // of a generic method lowers with the
                // parameter unresolved and must not
                // panic here; the instantiation lowers
                // with the concrete receiver and
                // dispatches to the impl above.
                _ if matches!(base_ty.deref_ty(), Type::Param(_)) => {}
                "push" => {
                    let elem = match base_ty.deref_ty() {
                        Type::List(e) => *e,
                        _ => Type::Int,
                    };
                    let (vt, _) = self.expr(&args[0], Some(&elem));
                    let t = self.temp(Type::Unit);
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_list_push",
                        vec![base_t, vt],
                        Type::Unit,
                    ));
                    return (t, Type::Unit);
                }
                // Closure69-c: Arabic-safe char API,
                // lowered inline (string_char_method).
                "char_count" | "char_at" | "first_char" | "last_char" | "chars" | "slice_chars"
                | "is_valid_utf8"
                    if base_ty.deref_ty() == Type::Str =>
                {
                    return self.string_char_method(base_t, method, args);
                }
                "byte_at" => {
                    let (idx_t, _) = self.expr(&args[0], Some(&Type::Int));
                    let t = self.temp(Type::Int);
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_string_byte_at",
                        vec![base_t, idx_t],
                        Type::Int,
                    ));
                    return (t, Type::Int);
                }
                "slice" | "byte_slice" => {
                    let (a, _) = self.expr(&args[0], Some(&Type::Int));
                    let (b, _) = self.expr(&args[1], Some(&Type::Int));
                    let t = self.temp(Type::Str);
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_string_slice",
                        vec![base_t, a, b],
                        Type::Str,
                    ));
                    return (t, Type::Str);
                }
                "is_done" if matches!(base_ty.deref_ty(), Type::Named(ref n) if n.starts_with("Task$")) =>
                {
                    let handle_t = self.temp(Type::Int);
                    self.emit(Inst::FieldLoad(handle_t, base_t, 0, Type::Int));
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_task_done",
                        vec![handle_t],
                        Type::Bool,
                    ));
                    return (t, Type::Bool);
                }
                "join" => {
                    let owner_name = match base_ty.deref_ty() {
                        Type::Named(n) => n,
                        _ => String::new(),
                    };
                    let elem = match crate::checker::generic_instance(&owner_name) {
                        Some((_, a)) if a.len() == 1 => a[0].clone(),
                        _ => Type::Int,
                    };
                    if let Some(root) = crate::checker::root_name(base) {
                        self.mark_moved(&root);
                    }
                    let handle_t = self.temp(Type::Int);
                    self.emit(Inst::FieldLoad(handle_t, base_t, 0, Type::Int));
                    let t = self.temp(elem.clone());
                    let rt = if elem == Type::Float {
                        "yev_rt_join_float"
                    } else {
                        "yev_rt_join"
                    };
                    self.emit(Inst::RtCall(t, rt, vec![handle_t], elem.clone()));
                    return (t, elem);
                }
                "pop" | "get" | "remove" => {
                    let elem = match base_ty.deref_ty() {
                        Type::List(e) | Type::Array(e, _) => *e,
                        _ => Type::Int,
                    };
                    let ty = Type::Option(Box::new(elem));
                    let mut call_args = vec![base_t];
                    if method != "pop" {
                        call_args.push(self.expr(&args[0], Some(&Type::Int)).0);
                    }
                    let rt = match method.as_str() {
                        "pop" => "yev_rt_list_pop",
                        "get" => "yev_rt_list_get_opt",
                        _ => "yev_rt_list_remove",
                    };
                    let t = self.temp(ty.clone());
                    self.emit(Inst::RtCall(t, rt, call_args, ty.clone()));
                    return (t, ty);
                }
                "insert" => {
                    let elem = match base_ty.deref_ty() {
                        Type::List(e) => *e,
                        _ => Type::Int,
                    };
                    let idx_t = self.expr(&args[0], Some(&Type::Int)).0;
                    let vt = self.expr(&args[1], Some(&elem)).0;
                    let t = self.temp(Type::Unit);
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_list_insert",
                        vec![base_t, idx_t, vt],
                        Type::Unit,
                    ));
                    return (t, Type::Unit);
                }
                "resize" => {
                    let elem = match base_ty.deref_ty() {
                        Type::List(e) => *e,
                        _ => Type::Int,
                    };
                    let n_t = self.expr(&args[0], Some(&Type::Int)).0;
                    let vt = self.expr(&args[1], Some(&elem)).0;
                    let t = self.temp(Type::Unit);
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_list_resize",
                        vec![base_t, n_t, vt],
                        Type::Unit,
                    ));
                    return (t, Type::Unit);
                }
                "clear" => {
                    let t = self.temp(Type::Unit);
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_list_clear",
                        vec![base_t],
                        Type::Unit,
                    ));
                    return (t, Type::Unit);
                }
                // List<Int>.copy(): native memcpy clone
                // (frame buffers are megabytes; a YEV push
                // loop cost ~47ms per phone frame).
                "copy"
                    if matches!(base_ty.deref_ty(),
                        Type::List(ref e) if **e == Type::Int) =>
                {
                    let ty = Type::List(Box::new(Type::Int));
                    let t = self.temp(ty.clone());
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_list_copy_int",
                        vec![base_t],
                        ty.clone(),
                    ));
                    return (t, ty);
                }
                // List<Int>.fill_range(start, count, value):
                // native fill, clamped to the list bounds.
                "fill_range"
                    if matches!(base_ty.deref_ty(),
                        Type::List(ref e) if **e == Type::Int) =>
                {
                    let a = self.expr(&args[0], Some(&Type::Int)).0;
                    let b = self.expr(&args[1], Some(&Type::Int)).0;
                    let v = self.expr(&args[2], Some(&Type::Int)).0;
                    let t = self.temp(Type::Unit);
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_list_fill_range",
                        vec![base_t, a, b, v],
                        Type::Unit,
                    ));
                    return (t, Type::Unit);
                }
                "contains" if matches!(base_ty.deref_ty(), Type::List(_) | Type::Array(_, _)) => {
                    let elem = match base_ty.deref_ty() {
                        Type::List(e) | Type::Array(e, _) => *e,
                        _ => Type::Int,
                    };
                    let vt = self.expr_borrowed(&args[0]).0;
                    let rt = if elem == Type::Str {
                        "yev_rt_list_contains_string"
                    } else {
                        "yev_rt_list_contains_int"
                    };
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::RtCall(t, rt, vec![base_t, vt], Type::Bool));
                    return (t, Type::Bool);
                }
                "is_empty" => {
                    let rt = if base_ty.deref_ty() == Type::Str {
                        "yev_rt_string_len"
                    } else {
                        "yev_rt_list_len"
                    };
                    let len_t = self.temp(Type::Int);
                    self.emit(Inst::RtCall(len_t, rt, vec![base_t], Type::Int));
                    let zero = self.temp(Type::Int);
                    self.emit(Inst::ConstInt(zero, 0));
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::Bin(t, BinOp::Eq, len_t, zero, Type::Int));
                    return (t, Type::Bool);
                }
                "contains" | "starts_with" | "ends_with" => {
                    let nt = self.expr_borrowed(&args[0]).0;
                    let rt = match method.as_str() {
                        "contains" => "yev_rt_string_contains",
                        "starts_with" => "yev_rt_string_starts_with",
                        _ => "yev_rt_string_ends_with",
                    };
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::RtCall(t, rt, vec![base_t, nt], Type::Bool));
                    return (t, Type::Bool);
                }
                "trim" | "upper" | "lower" => {
                    let rt = match method.as_str() {
                        "trim" => "yev_rt_string_trim",
                        "upper" => "yev_rt_string_upper",
                        _ => "yev_rt_string_lower",
                    };
                    let t = self.temp(Type::Str);
                    self.emit(Inst::RtCall(t, rt, vec![base_t], Type::Str));
                    return (t, Type::Str);
                }
                "repeat" => {
                    let nt = self.expr(&args[0], Some(&Type::Int)).0;
                    let t = self.temp(Type::Str);
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_string_repeat",
                        vec![base_t, nt],
                        Type::Str,
                    ));
                    return (t, Type::Str);
                }
                "len" | "byte_len" => {
                    let rt = if base_ty.deref_ty() == Type::Str {
                        "yev_rt_string_len"
                    } else {
                        "yev_rt_list_len"
                    };
                    let t = self.temp(Type::Int);
                    self.emit(Inst::RtCall(t, rt, vec![base_t], Type::Int));
                    return (t, Type::Int);
                }
                _ => {}
            }
        }
        if let ExprKind::Qualified(parts) = &callee.kind {
            return self.qualified(span, parts, args, expected, false);
        }
        if let ExprKind::Name(name) = &callee.kind {
            if let Some(v) = self.lookup(name) {
                if let Type::Fn(is_async, params, ret) = v.ty.clone() {
                    let callee_t = self.temp(v.ty.clone());
                    self.emit(Inst::LoadLocal(callee_t, v.id));
                    let mut arg_temps = Vec::new();
                    for (arg, pty) in args.iter().zip(params.iter()) {
                        arg_temps.push(self.expr(arg, Some(pty)).0);
                    }
                    if is_async {
                        let mut captures = vec![(callee_t, v.ty.clone())];
                        captures.extend(arg_temps.into_iter().zip(params.iter().cloned()));
                        return self.spawn_wrapped(captures, (*ret).clone(), |names| {
                            direct_call_expr(&names[0], &names[1..])
                        });
                    }
                    let mut arg_tys = vec![Type::Int];
                    arg_tys.extend(params.iter().cloned());
                    let t = self.temp((*ret).clone());
                    self.emit(Inst::CallIndirect(
                        t,
                        callee_t,
                        arg_temps,
                        arg_tys,
                        (*ret).clone(),
                    ));
                    return (t, *ret);
                }
            }
            // Closure23r2: the generic overload may be
            // pinned under the plain set name.
            if self.checker.generic_key_for(name).is_some()
                && !self
                    .checker
                    .overload_call_keys
                    .contains_key(&(span.line, span.col))
            {
                return self.generic_call(span, name, args);
            }
            match name.as_str() {
                "class_name" | "class_parent_name" | "class_ancestors" | "class_depth"
                | "class_id" | "class_is_abstract" | "class_is_final" | "class_is_sealed"
                | "class_fields" | "class_methods" | "class_traits" | "class_subclasses"
                | "class_metadata" => {
                    return self.class_name_builtin(args, name);
                }
                "debug_render" => {
                    let (at, aty) = self.expr_borrowed(&args[0]);
                    let rendered = self.render_value(at, &aty, 0);
                    return (rendered, Type::Str);
                }
                "to_string" => {
                    let (at, aty) = self.expr_borrowed(&args[0]);
                    let aty = aty.deref_ty();
                    // Float32 widens exactly to Float for
                    // formatting; Char formats as its UTF-8 string.
                    let at = if aty == Type::Float32 {
                        let w = self.temp(Type::Float);
                        self.emit(Inst::Convert(w, at, Type::Float32, Type::Float));
                        w
                    } else {
                        at
                    };
                    if aty == Type::Int128 || aty == Type::UInt128 {
                        let t = self.i128_to_string(at, aty == Type::Int128);
                        return (t, Type::Str);
                    }
                    if aty == Type::Float16 {
                        let f = self.f16_to_float(at);
                        let t = self.temp(Type::Str);
                        self.emit(Inst::RtCall(
                            t,
                            "yev_rt_float_to_string",
                            vec![f],
                            Type::Str,
                        ));
                        return (t, Type::Str);
                    }
                    let rt = match aty {
                        Type::UInt64 => "yev_rt_uint_to_string",
                        Type::Float | Type::Float32 => "yev_rt_float_to_string",
                        Type::Bool => "yev_rt_bool_to_string",
                        Type::Char => "yev_rt_char_string",
                        t if t.is_integer() => "yev_rt_int_to_string",
                        _ => "yev_rt_string_clone",
                    };
                    let t = self.temp(Type::Str);
                    self.emit(Inst::RtCall(t, rt, vec![at], Type::Str));
                    return (t, Type::Str);
                }
                "print" | "println" | "eprint" | "eprintln" => {
                    let newline = name == "println" || name == "eprintln";
                    let to_stderr = name.starts_with('e');
                    let (at, aty) = self.expr_borrowed(&args[0]);
                    let aty = aty.deref_ty();
                    let at = if aty == Type::Int128 || aty == Type::UInt128 {
                        self.i128_to_string(at, aty == Type::Int128)
                    } else if aty == Type::Float16 {
                        self.f16_to_float(at)
                    } else if aty == Type::Float32 {
                        let w = self.temp(Type::Float);
                        self.emit(Inst::Convert(w, at, Type::Float32, Type::Float));
                        w
                    } else if aty == Type::Char {
                        let s = self.temp(Type::Str);
                        self.emit(Inst::RtCall(s, "yev_rt_char_string", vec![at], Type::Str));
                        s
                    } else {
                        at
                    };
                    let nl = self.temp(Type::Bool);
                    self.emit(Inst::ConstBool(nl, newline));
                    let rt = match (&aty, to_stderr) {
                        (Type::Int128 | Type::UInt128, false) => "yev_rt_print_string",
                        (Type::Int128 | Type::UInt128, true) => "yev_rt_eprint_string",
                        (Type::Float16, false) => "yev_rt_print_float",
                        (Type::Float16, true) => "yev_rt_eprint_float",
                        (Type::UInt64, false) => "yev_rt_print_uint",
                        (Type::Float | Type::Float32, false) => "yev_rt_print_float",
                        (Type::Bool, false) => "yev_rt_print_bool",
                        (t, false) if t.is_integer() => "yev_rt_print_int",
                        (_, false) => "yev_rt_print_string",
                        (Type::UInt64, true) => "yev_rt_eprint_uint",
                        (Type::Float | Type::Float32, true) => "yev_rt_eprint_float",
                        (Type::Bool, true) => "yev_rt_eprint_bool",
                        (t, true) if t.is_integer() => "yev_rt_eprint_int",
                        (_, true) => "yev_rt_eprint_string",
                    };
                    let t = self.temp(Type::Unit);
                    self.emit(Inst::RtCall(t, rt, vec![at, nl], Type::Unit));
                    return (t, Type::Unit);
                }
                "panic" => {
                    let (at, _) = self.expr(&args[0], None);
                    let t = self.temp(Type::Never);
                    self.emit(Inst::RtCall(t, "yev_rt_panic", vec![at], Type::Never));
                    return (t, Type::Never);
                }
                "read_file" => {
                    let (at, _) = self.expr(&args[0], None);
                    let ty = Type::Result(Box::new(Type::Str), Box::new(Type::Str));
                    let t = self.temp(ty.clone());
                    self.emit(Inst::RtCall(t, "yev_rt_read_file", vec![at], ty.clone()));
                    return (t, ty);
                }
                "write_file" => {
                    let (a, _) = self.expr(&args[0], None);
                    let (b, _) = self.expr(&args[1], None);
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::RtCall(t, "yev_rt_write_file", vec![a, b], Type::Bool));
                    return (t, Type::Bool);
                }
                "tcp_connect" => {
                    let (a, _) = self.expr(&args[0], None);
                    let (b, _) = self.expr(&args[1], Some(&Type::Int));
                    let t = self.temp(Type::Int);
                    self.emit(Inst::RtCall(t, "yev_rt_tcp_connect", vec![a, b], Type::Int));
                    return (t, Type::Int);
                }
                "tcp_send" => {
                    let (a, _) = self.expr(&args[0], Some(&Type::Int));
                    let (b, _) = self.expr(&args[1], None);
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::RtCall(t, "yev_rt_tcp_send", vec![a, b], Type::Bool));
                    return (t, Type::Bool);
                }
                "tcp_recv" => {
                    let (a, _) = self.expr(&args[0], Some(&Type::Int));
                    let t = self.temp(Type::Str);
                    self.emit(Inst::RtCall(t, "yev_rt_tcp_recv", vec![a], Type::Str));
                    return (t, Type::Str);
                }
                "tcp_close" => {
                    let (a, _) = self.expr(&args[0], Some(&Type::Int));
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::RtCall(t, "yev_rt_tcp_close", vec![a], Type::Bool));
                    return (t, Type::Bool);
                }
                "arg_count" => {
                    let t = self.temp(Type::Int);
                    self.emit(Inst::RtCall(t, "yev_rt_arg_count", vec![], Type::Int));
                    return (t, Type::Int);
                }
                "arg" => {
                    let (at, _) = self.expr(&args[0], Some(&Type::Int));
                    let t = self.temp(Type::Str);
                    self.emit(Inst::RtCall(t, "yev_rt_arg", vec![at], Type::Str));
                    return (t, Type::Str);
                }
                "exit" => {
                    let (at, _) = self.expr(&args[0], Some(&Type::Int));
                    let t = self.temp(Type::Never);
                    self.emit(Inst::RtCall(t, "yev_rt_exit", vec![at], Type::Never));
                    return (t, Type::Never);
                }
                _ if conversion_target(name).is_some() => {
                    let target = conversion_target(name).expect("guarded");
                    let (at, aty) = self.expr_borrowed(&args[0]);
                    let from = aty.deref_ty();
                    // Int128/UInt128/Float16 conversions are
                    // lowered here; codegen Convert handles
                    // the 64-bit scalar set.
                    if target == Type::Int128 || target == Type::UInt128 {
                        if from == Type::Int128 || from == Type::UInt128 {
                            let parts = self.unbox128(at);
                            return (self.box128(parts.0, parts.1, target.clone()), target);
                        }
                        if from == Type::Float16 {
                            let f = self.f16_to_float(at);
                            return (self.float_to_wide(f, target.clone()), target);
                        }
                        if from.is_float() {
                            // Closure29-d: widen Float32 to
                            // Float first, then convert
                            // directly in 128 bits (never
                            // through the 64-bit Int range).
                            let f = if from == Type::Float32 {
                                let w = self.temp(Type::Float);
                                self.emit(Inst::Convert(w, at, Type::Float32, Type::Float));
                                w
                            } else {
                                at
                            };
                            return (self.float_to_wide(f, target.clone()), target);
                        }
                        // integer source: sign-extend signed,
                        // zero-extend unsigned.
                        let hi = if from.is_signed_int() || from == Type::Char {
                            self.sign_extend_hi(at)
                        } else {
                            self.const_int(0)
                        };
                        return (self.box128(at, hi, target.clone()), target);
                    }
                    if from == Type::Int128 || from == Type::UInt128 {
                        let parts = self.unbox128(at);
                        if target.is_float() {
                            // Closure50-a: magnitude + sign
                            // (wide_to_float); Float16/Float32
                            // narrow from the Float value, so
                            // the high word is never dropped.
                            let f = self.wide_to_float(parts, from == Type::Int128);
                            if target == Type::Float16 {
                                return (self.float_to_f16(f), target);
                            }
                            if target == Type::Float32 {
                                let t = self.temp(Type::Float32);
                                self.emit(Inst::Convert(t, f, Type::Float, Type::Float32));
                                return (t, target);
                            }
                            return (f, target);
                        }
                        // Closure50-a: integer/Char target is a
                        // checked conversion (D5) like every
                        // other width. The old lowering returned
                        // the low word unchecked, so
                        // `toInt(2^64i128)` was 0 and
                        // `toByte(2^64 + 5)` was 5. A signed
                        // target needs hi to be the sign
                        // extension of lo; an unsigned/Char
                        // target needs hi == 0 (the following
                        // Convert then range-checks lo itself,
                        // including the Char surrogate gap).
                        if target.is_signed_int() && from == Type::Int128 {
                            // (From UInt128 a signed target
                            // needs hi == 0 instead: hi == -1
                            // with lo == -1 is u128::MAX, not -1;
                            // the Convert below then rejects
                            // lo >= 2^63.)
                            let expected_hi = self.sign_extend_hi(parts.0);
                            let bad = self.cmp64(BinOp::NotEq, parts.1, expected_hi, false);
                            self.panic_if(bad, "conversion overflow");
                        } else {
                            let bad = self.cmp64_c(BinOp::NotEq, parts.1, 0, false);
                            self.panic_if(bad, "conversion overflow");
                        }
                        if target == Type::Int && from == Type::UInt128 {
                            // hi == 0 above; lo must also fit
                            // the signed 64-bit range.
                            let bad = self.cmp64_c(BinOp::Lt, parts.0, 0, true);
                            self.panic_if(bad, "conversion overflow");
                        }
                        if target == Type::Int || target == Type::UInt64 {
                            return (parts.0, target);
                        }
                        let t = self.temp(target.clone());
                        self.emit(Inst::Convert(t, parts.0, Type::Int, target.clone()));
                        return (t, target);
                    }
                    if target == Type::Float16 {
                        let f = if from == Type::Float16 {
                            return (at, target);
                        } else if from == Type::Float {
                            at
                        } else {
                            let t = self.temp(Type::Float);
                            self.emit(Inst::Convert(t, at, from.clone(), Type::Float));
                            t
                        };
                        return (self.float_to_f16(f), target);
                    }
                    if from == Type::Float16 {
                        let f = self.f16_to_float(at);
                        if target == Type::Float {
                            return (f, target);
                        }
                        let t = self.temp(target.clone());
                        self.emit(Inst::Convert(t, f, Type::Float, target.clone()));
                        return (t, target);
                    }
                    let t = self.temp(target.clone());
                    self.emit(Inst::Convert(t, at, from, target.clone()));
                    return (t, target);
                }
                "float_bits" | "float_from_bits" => {
                    // Identity: a Float temp already holds its
                    // IEEE 754 bit pattern (closure15).
                    let (at, _) = self.expr_borrowed(&args[0]);
                    let ty = if name == "float_bits" {
                        Type::Int
                    } else {
                        Type::Float
                    };
                    return (at, ty);
                }
                "input" => {
                    let t = self.temp(Type::Str);
                    self.emit(Inst::RtCall(t, "yev_rt_input", vec![], Type::Str));
                    return (t, Type::Str);
                }
                "time_ms" | "monotonic_ms" => {
                    let t = self.temp(Type::Int);
                    let rt = if name == "time_ms" {
                        "yev_rt_time_ms"
                    } else {
                        "yev_rt_monotonic_ms"
                    };
                    self.emit(Inst::RtCall(t, rt, vec![], Type::Int));
                    return (t, Type::Int);
                }
                "env" => {
                    let at = self.expr_borrowed(&args[0]).0;
                    let ty = Type::Option(Box::new(Type::Str));
                    let t = self.temp(ty.clone());
                    self.emit(Inst::RtCall(t, "yev_rt_env", vec![at], ty.clone()));
                    return (t, ty);
                }
                "sleep_ms" | "tcp_listen" | "tcp_accept" | "char_string" | "byte_string"
                | "os_random" => {
                    let at = self.expr(&args[0], Some(&Type::Int)).0;
                    let (rt, ty) = match name.as_str() {
                        "sleep_ms" => ("yev_rt_sleep_ms", Type::Unit),
                        "tcp_listen" => ("yev_rt_tcp_listen", Type::Int),
                        "tcp_accept" => ("yev_rt_tcp_accept", Type::Int),
                        "byte_string" => ("yev_rt_byte_string", Type::Str),
                        "os_random" => ("yev_rt_os_random", Type::Str),
                        _ => ("yev_rt_char_string", Type::Str),
                    };
                    let t = self.temp(ty.clone());
                    self.emit(Inst::RtCall(t, rt, vec![at], ty.clone()));
                    return (t, ty);
                }
                "file_exists" | "remove_file" => {
                    let at = self.expr_borrowed(&args[0]).0;
                    let rt = if name == "file_exists" {
                        "yev_rt_file_exists"
                    } else {
                        "yev_rt_remove_file"
                    };
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::RtCall(t, rt, vec![at], Type::Bool));
                    return (t, Type::Bool);
                }
                "channel" => {
                    let elem = self
                        .checker
                        .call_instantiations
                        .get(&(span.line, span.col, "channel".to_string()))
                        .and_then(|(_, tys)| tys.first().cloned())
                        .map(|t| crate::checker::subst_type(&t, &self.subst))
                        .or_else(|| match expected {
                            Some(Type::Named(n)) => crate::checker::Checker::channel_elem(n),
                            _ => None,
                        })
                        .unwrap_or(Type::Int);
                    return self.channel_new(elem, args);
                }
                "spawn" => {
                    let saved = std::mem::replace(&mut self.boundary_captures, true);
                    let (ct, cty) = self.expr(&args[0], None);
                    self.boundary_captures = saved;
                    let ret = match cty {
                        Type::Fn(_, _, r) => *r,
                        _ => Type::Int,
                    };
                    return self.spawn_box(ct, ret);
                }
                "__yev_recover_new" => {
                    let t = self.temp(Type::Int);
                    self.emit(Inst::RtCall(t, "yev_rt_recover_new", vec![], Type::Int));
                    return (t, Type::Int);
                }
                "__yev_recover_arm"
                | "__yev_recover_disarm"
                | "__yev_recover_kill"
                | "__yev_recover_message" => {
                    let at = self.expr(&args[0], Some(&Type::Int)).0;
                    let (rt, ty) = match name.as_str() {
                        "__yev_recover_arm" => ("yev_rt_recover_arm", Type::Int),
                        "__yev_recover_kill" => ("yev_rt_recover_kill", Type::Bool),
                        "__yev_recover_message" => ("yev_rt_recover_message", Type::Str),
                        _ => ("yev_rt_recover_disarm", Type::Unit),
                    };
                    let t = self.temp(ty.clone());
                    self.emit(Inst::RtCall(t, rt, vec![at], ty.clone()));
                    return (t, ty);
                }
                "__yev_recover_set_reply" => {
                    let at = self.expr(&args[0], Some(&Type::Int)).0;
                    let bt = self.expr_borrowed(&args[1]).0;
                    let t = self.temp(Type::Unit);
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_recover_set_reply",
                        vec![at, bt],
                        Type::Unit,
                    ));
                    return (t, Type::Unit);
                }
                "__yev_recover_close_reply" => {
                    let at = self.expr(&args[0], Some(&Type::Int)).0;
                    let t = self.temp(Type::Unit);
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_recover_close_reply",
                        vec![at],
                        Type::Unit,
                    ));
                    return (t, Type::Unit);
                }
                "cancel_token" => {
                    // A token is a capacity-1 channel that is only
                    // ever closed; no value is ever sent on it.
                    let ty = self.checker.cancel_token_type();
                    let cap_t = self.const_int(1);
                    let t = self.temp(ty.clone());
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_channel_new",
                        vec![cap_t],
                        ty.clone(),
                    ));
                    return (t, ty);
                }
                "sleep_cancellable" => {
                    let token_ty = Type::Named("CancelToken".to_string());
                    let (token_t, _) = self.expr(&args[0], Some(&token_ty));
                    let (ms_t, _) = self.expr(&args[1], Some(&Type::Int));
                    let t = self.sleep_cancellable(token_t, ms_t);
                    return (t, Type::Bool);
                }
                "spawn_cancellable" => {
                    let token_ty = Type::Named("CancelToken".to_string());
                    let (token_t, _) = self.expr(&args[0], Some(&token_ty));
                    let saved = std::mem::replace(&mut self.boundary_captures, true);
                    let (ct, cty) = self.expr(&args[1], None);
                    self.boundary_captures = saved;
                    let ret = match cty.clone() {
                        Type::Fn(_, _, r) => *r,
                        _ => Type::Int,
                    };
                    let opt_ty = Type::Option(Box::new(ret));
                    let captures = vec![(token_t, token_ty), (ct, cty)];
                    return self.spawn_wrapped(captures, opt_ty, |names| {
                        cancellable_body_expr(&names[0], &names[1])
                    });
                }
                "$generator_new" => {
                    let (chan_t, chan_ty) = self.expr(&args[0], None);
                    let elem = match chan_ty.deref_ty() {
                        Type::Named(ref n) => crate::checker::Checker::channel_elem(n)
                            .map(|elem| crate::checker::subst_type(&elem, &self.subst))
                            .unwrap_or(Type::Int),
                        _ => Type::Int,
                    };
                    let task_ty = self.checker.task_type(&Type::Unit);
                    let (task_t, _) = self.expr(&args[1], Some(&task_ty));
                    let ty = self.checker.generator_type(&elem);
                    let box_t = self.temp(ty.clone());
                    self.emit(Inst::AllocBox(box_t, 3));
                    self.emit(Inst::FieldStore(box_t, 0, chan_t));
                    self.emit(Inst::FieldStore(box_t, 1, task_t));
                    let zero = self.const_int(0);
                    self.emit(Inst::FieldStore(box_t, 2, zero));
                    return (box_t, ty);
                }
                "udp_bind" | "udp_recv" | "udp_recv_from" | "udp_peer_host" | "udp_peer_port"
                | "udp_close" | "udp_local_port" | "file_unlock" => {
                    let a = self.expr(&args[0], Some(&Type::Int)).0;
                    let (rt, ty) = match name.as_str() {
                        "udp_bind" => ("yev_rt_udp_bind", Type::Int),
                        "udp_recv" => ("yev_rt_udp_recv", Type::Str),
                        "udp_recv_from" => ("yev_rt_udp_recv_from", Type::Str),
                        "udp_peer_host" => ("yev_rt_udp_peer_host", Type::Str),
                        "udp_peer_port" => ("yev_rt_udp_peer_port", Type::Int),
                        "udp_close" => ("yev_rt_udp_close", Type::Bool),
                        "udp_local_port" => ("yev_rt_udp_local_port", Type::Int),
                        _ => ("yev_rt_file_unlock", Type::Bool),
                    };
                    let t = self.temp(ty.clone());
                    self.emit(Inst::RtCall(t, rt, vec![a], ty.clone()));
                    return (t, ty);
                }
                "udp_connect" => {
                    let a = self.expr(&args[0], Some(&Type::Int)).0;
                    let b = self.expr_borrowed(&args[1]).0;
                    let c = self.expr(&args[2], Some(&Type::Int)).0;
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_udp_connect",
                        vec![a, b, c],
                        Type::Bool,
                    ));
                    return (t, Type::Bool);
                }
                "udp_send" => {
                    let a = self.expr(&args[0], Some(&Type::Int)).0;
                    let b = self.expr_borrowed(&args[1]).0;
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::RtCall(t, "yev_rt_udp_send", vec![a, b], Type::Bool));
                    return (t, Type::Bool);
                }
                "udp_send_to" => {
                    let a = self.expr(&args[0], Some(&Type::Int)).0;
                    let b = self.expr_borrowed(&args[1]).0;
                    let c = self.expr(&args[2], Some(&Type::Int)).0;
                    let d = self.expr_borrowed(&args[3]).0;
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_udp_send_to",
                        vec![a, b, c, d],
                        Type::Bool,
                    ));
                    return (t, Type::Bool);
                }
                "tcp_set_timeout" | "udp_set_timeout" => {
                    let a = self.expr(&args[0], Some(&Type::Int)).0;
                    let b = self.expr(&args[1], Some(&Type::Int)).0;
                    let rt = if name == "tcp_set_timeout" {
                        "yev_rt_tcp_set_timeout"
                    } else {
                        "yev_rt_udp_set_timeout"
                    };
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::RtCall(t, rt, vec![a, b], Type::Bool));
                    return (t, Type::Bool);
                }
                "rename_file" => {
                    let a = self.expr_borrowed(&args[0]).0;
                    let b = self.expr_borrowed(&args[1]).0;
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_rename_file",
                        vec![a, b],
                        Type::Bool,
                    ));
                    return (t, Type::Bool);
                }
                "fsync_file" | "fsync_dir" | "file_try_lock" | "list_dir" | "is_dir"
                | "is_symlink" | "make_dir" | "remove_dir" => {
                    let a = self.expr_borrowed(&args[0]).0;
                    let (rt, ty) = match name.as_str() {
                        "fsync_file" => ("yev_rt_fsync_file", Type::Bool),
                        "fsync_dir" => ("yev_rt_fsync_dir", Type::Bool),
                        "list_dir" => (
                            "yev_rt_list_dir",
                            Type::Result(
                                Box::new(Type::List(Box::new(Type::Str))),
                                Box::new(Type::Str),
                            ),
                        ),
                        "is_dir" => ("yev_rt_is_dir", Type::Bool),
                        "is_symlink" => ("yev_rt_is_symlink", Type::Bool),
                        "make_dir" => ("yev_rt_make_dir", Type::Bool),
                        "remove_dir" => ("yev_rt_remove_dir", Type::Bool),
                        _ => ("yev_rt_file_try_lock", Type::Int),
                    };
                    let t = self.temp(ty.clone());
                    self.emit(Inst::RtCall(t, rt, vec![a], ty.clone()));
                    return (t, ty);
                }
                _ if crate::checker::net12_builtin(name).is_some()
                    || crate::checker::io_builtin(name).is_some() =>
                {
                    let (kinds, ret, rt) = crate::checker::net12_builtin(name)
                        .or_else(|| crate::checker::io_builtin(name))
                        .expect("guarded");
                    let mut arg_temps = Vec::new();
                    for (arg, kind) in args.iter().zip(kinds.chars()) {
                        let at = match kind {
                            'S' => self.expr_borrowed(arg).0,
                            'B' => self.expr(arg, Some(&Type::Bool)).0,
                            'L' => self.expr(arg, Some(&Type::List(Box::new(Type::Str)))).0,
                            _ => self.expr(arg, Some(&Type::Int)).0,
                        };
                        arg_temps.push(at);
                    }
                    let ty = crate::checker::net12_ret_type(ret);
                    let t = self.temp(ty.clone());
                    self.emit(Inst::RtCall(t, rt, arg_temps, ty.clone()));
                    return (t, ty);
                }
                "append_file" => {
                    let a = self.expr_borrowed(&args[0]).0;
                    let b = self.expr_borrowed(&args[1]).0;
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::RtCall(
                        t,
                        "yev_rt_append_file",
                        vec![a, b],
                        Type::Bool,
                    ));
                    return (t, Type::Bool);
                }
                _ => {}
            }
            let key = self
                .checker
                .overload_call_keys
                .get(&(span.line, span.col))
                .cloned()
                .unwrap_or_else(|| name.clone());
            let sig = self.checker.fns.get(&key).cloned().unwrap();
            let mut arg_temps = Vec::new();
            for (arg, pty) in args.iter().zip(sig.params.iter()) {
                let (at, _) = self.expr(arg, Some(pty));
                arg_temps.push(at);
            }
            if sig.is_async {
                let captures: Vec<(Temp, Type)> = arg_temps
                    .into_iter()
                    .zip(sig.params.iter().cloned())
                    .collect();
                let ret = sig.ret.clone();
                return self.spawn_wrapped(captures, ret, |names| direct_call_expr(&key, names));
            }
            let t = self.temp(sig.ret.clone());
            self.emit(Inst::Call(
                t,
                key,
                arg_temps,
                sig.params.clone(),
                sig.ret.clone(),
            ));
            return (t, sig.ret);
        }
        let (callee_t, callee_ty) = self.expr_borrowed(callee);
        if let Type::Fn(is_async, params, ret) = callee_ty.clone() {
            let mut arg_temps = Vec::new();
            for (arg, pty) in args.iter().zip(params.iter()) {
                arg_temps.push(self.expr(arg, Some(pty)).0);
            }
            if is_async {
                let mut captures = vec![(callee_t, callee_ty)];
                captures.extend(arg_temps.into_iter().zip(params.iter().cloned()));
                return self.spawn_wrapped(captures, (*ret).clone(), |names| {
                    direct_call_expr(&names[0], &names[1..])
                });
            }
            let mut arg_tys = vec![Type::Int];
            arg_tys.extend(params.iter().cloned());
            let t = self.temp((*ret).clone());
            self.emit(Inst::CallIndirect(
                t,
                callee_t,
                arg_temps,
                arg_tys,
                (*ret).clone(),
            ));
            return (t, *ret);
        }
        let t = self.temp(Type::Error);
        self.emit(Inst::ConstInt(t, 0));
        (t, Type::Error)
    }

    /// Variant tags in declaration order (Option: None=0, Some=1;
    /// Result: Ok=0, Err=1).
    fn variants_of_ty(&self, ty: &Type) -> Vec<(String, Vec<Type>)> {
        match ty.deref_ty() {
            Type::Option(t) => vec![("None".into(), vec![]), ("Some".into(), vec![*t])],
            Type::Result(a, b) => vec![("Ok".into(), vec![*a]), ("Err".into(), vec![*b])],
            Type::Named(name) => self
                .checker
                .enums
                .get(&name)
                .map(|e| e.variants.clone())
                .unwrap_or_default(),
            _ => Vec::new(),
        }
    }

    /// Pattern-matching downcast target (closure batch 12):
    /// `Dog(d)` / `Dog { .. }` against a class scrutinee.
    /// Returns the pattern's class name when both the
    /// pattern head and the scrutinee type are classes.
    fn class_pattern_target(&self, name: &str, scrut_ty: &Type) -> Option<String> {
        // Closure64-a: the pattern may name the class
        // through an alias; the target is the underlying
        // class name.
        let canonical: Option<String> = if self.checker.classes.contains_key(name) {
            Some(name.to_string())
        } else {
            match self.checker.alias_expansion_cached(name) {
                Some(Type::Named(encoded)) => {
                    let base = crate::checker::Checker::base_owner_name(&encoded);
                    self.checker.classes.contains_key(&base).then_some(base)
                }
                _ => None,
            }
        };
        match scrut_ty.deref_ty() {
            Type::Named(encoded)
                if canonical.is_some() && self.checker.classes.contains_key(&encoded) =>
            {
                canonical
            }
            _ => None,
        }
    }

    fn pattern_may_fail(pattern: &Pattern) -> bool {
        match pattern {
            Pattern::Wildcard | Pattern::Binding(_) => false,
            Pattern::Tuple(pats) => pats.iter().any(Self::pattern_may_fail),
            Pattern::Struct { fields, .. } => {
                fields.iter().any(|(_, sub)| Self::pattern_may_fail(sub))
            }
            Pattern::At(_, inner) => Self::pattern_may_fail(inner),
            _ => true,
        }
    }

    /// `head && sub`, computing `sub` only inside the head
    /// branch (closure59-a: a nested payload pattern must
    /// not load payload slots of a different variant, whose
    /// box may be smaller).
    fn guarded_cond(
        &mut self,
        head: Temp,
        make_sub: impl FnOnce(&mut Self) -> Option<Temp>,
    ) -> Temp {
        let result = self.new_local(Type::Bool);
        let false_t = self.temp(Type::Bool);
        self.emit(Inst::ConstBool(false_t, false));
        self.emit(Inst::StoreLocal(result, false_t));
        let hit_l = self.label("pat_hit");
        let end_l = self.label("pat_end");
        self.emit(Inst::BrCond(head, hit_l.clone(), end_l.clone()));
        self.emit(Inst::Label(hit_l));
        let value = match make_sub(self) {
            Some(c) => c,
            None => {
                let t = self.temp(Type::Bool);
                self.emit(Inst::ConstBool(t, true));
                t
            }
        };
        self.emit(Inst::StoreLocal(result, value));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(end_l));
        let t = self.temp(Type::Bool);
        self.emit(Inst::LoadLocal(t, result));
        t
    }

    /// Condition temp for a pattern, or None if it always matches.
    fn pattern_cond(
        &mut self,
        pattern: &Pattern,
        scrut_t: Temp,
        scrut_ty: &Type,
        variants: &[(String, Vec<Type>)],
    ) -> Option<Temp> {
        match pattern {
            Pattern::Wildcard | Pattern::Binding(_) => None,
            Pattern::Variant(vname, subs) => {
                if let Some(target) = self.class_pattern_target(vname, scrut_ty) {
                    let source = match scrut_ty.deref_ty() {
                        Type::Named(n) => n,
                        _ => String::new(),
                    };
                    // Closure64-a: `target` is the underlying
                    // class when the pattern names it through
                    // an alias.
                    let head = self.dynamic_type_matches(scrut_t, &source, &target);
                    // Closure59-a: a refutable payload
                    // sub-pattern runs only after the class
                    // test passes.
                    return Some(match subs.first() {
                        Some(sub) if Self::pattern_may_fail(sub) => {
                            let sub = sub.clone();
                            let sub_ty = Type::Named(target.clone());
                            self.guarded_cond(head, |this| {
                                let sub_variants = this.variants_of_ty(&sub_ty);
                                this.pattern_cond(&sub, scrut_t, &sub_ty, &sub_variants)
                            })
                        }
                        _ => head,
                    });
                }
                // Closure23: a qualified variant pattern
                // (`v2$Mood::Wild`) matches by its bare
                // variant segment (the checker validated
                // the owner).
                let variant_name = vname.rsplit("::").next().unwrap_or(vname);
                let tag_idx = variants
                    .iter()
                    .position(|(n, _)| n == variant_name)
                    .unwrap_or(0);
                let tag = self.temp(Type::Int);
                self.emit(Inst::FieldLoad(tag, scrut_t, 0, Type::Int));
                let want = self.temp(Type::Int);
                self.emit(Inst::ConstInt(want, tag_idx as i64));
                let head = self.temp(Type::Bool);
                self.emit(Inst::Bin(head, BinOp::Eq, tag, want, Type::Int));
                // Closure59-a: nested payload sub-patterns
                // (`Some(Some(v))`, `Some(3)`) are tested
                // only when the tag matches.
                if !subs.iter().any(Self::pattern_may_fail) {
                    return Some(head);
                }
                let payload: Vec<Type> = variants
                    .get(tag_idx)
                    .map(|(_, payload)| payload.clone())
                    .unwrap_or_default();
                let subs = subs.clone();
                Some(self.guarded_cond(head, |this| {
                    let mut acc: Option<Temp> = None;
                    for (j, sub) in subs.iter().enumerate() {
                        if !Self::pattern_may_fail(sub) {
                            continue;
                        }
                        let pty = payload.get(j).cloned().unwrap_or(Type::Error);
                        let pt = this.temp(pty.clone());
                        this.emit(Inst::FieldLoad(pt, scrut_t, j + 1, pty.clone()));
                        let sub_variants = this.variants_of_ty(&pty);
                        if let Some(c) = this.pattern_cond(sub, pt, &pty, &sub_variants) {
                            acc = Some(match acc {
                                None => c,
                                Some(prev) => {
                                    let t = this.temp(Type::Bool);
                                    this.emit(Inst::Bin(t, BinOp::And, prev, c, Type::Bool));
                                    t
                                }
                            });
                        }
                    }
                    acc
                }))
            }
            Pattern::Literal(lit) => {
                // Closure50-a: an Int128/UInt128 scrutinee is a
                // boxed [lo, hi] value; comparing its pointer
                // against the literal's low word (the old
                // scalar Bin) never matched. Box the literal
                // and compare in 128 bits.
                if matches!(scrut_ty.deref_ty(), Type::Int128 | Type::UInt128) {
                    if let LitPat::Num(v) = lit {
                        let (lo, hi) = match v {
                            crate::ast::NumValue::Int128(n) => (*n as i64, (*n >> 64) as i64),
                            crate::ast::NumValue::UInt128(n) => (*n as i64, (*n >> 64) as i64),
                            _ => (v.slot_bits(), 0),
                        };
                        let lo_t = self.const_int(lo);
                        let hi_t = self.const_int(hi);
                        let want = self.box128(lo_t, hi_t, scrut_ty.deref_ty());
                        let signed = scrut_ty.deref_ty() == Type::Int128;
                        let a = self.unbox128(scrut_t);
                        let b = self.unbox128(want);
                        return Some(self.cmp128(BinOp::Eq, a, b, signed));
                    }
                }
                let want = match lit {
                    LitPat::Int(n) => {
                        let t = self.temp(Type::Int);
                        self.emit(Inst::ConstInt(t, *n));
                        t
                    }
                    LitPat::Num(v) => {
                        let t = self.temp(num_value_type(*v));
                        self.emit(Inst::ConstInt(t, v.slot_bits()));
                        t
                    }
                    LitPat::Bool(b) => {
                        let t = self.temp(Type::Bool);
                        self.emit(Inst::ConstBool(t, *b));
                        t
                    }
                    LitPat::Str(s) => {
                        let t = self.temp(Type::Str);
                        self.emit(Inst::ConstStr(t, s.clone()));
                        t
                    }
                };
                if scrut_ty.deref_ty() == Type::Str {
                    let eq = self.temp(Type::Bool);
                    self.emit(Inst::RtCall(
                        eq,
                        "yev_rt_string_eq",
                        vec![scrut_t, want],
                        Type::Bool,
                    ));
                    Some(eq)
                } else {
                    let c = self.temp(Type::Bool);
                    self.emit(Inst::Bin(c, BinOp::Eq, scrut_t, want, scrut_ty.deref_ty()));
                    Some(c)
                }
            }
            Pattern::Tuple(pats) => {
                let ts = match scrut_ty.deref_ty() {
                    Type::Tuple(ts) => ts,
                    _ => Vec::new(),
                };
                let mut acc: Option<Temp> = None;
                for (i, pat) in pats.iter().enumerate() {
                    let ety = ts.get(i).cloned().unwrap_or(Type::Error);
                    let et = self.temp(ety.clone());
                    self.emit(Inst::FieldLoad(et, scrut_t, i, ety.clone()));
                    let sub_variants = self.variants_of_ty(&ety);
                    if let Some(c) = self.pattern_cond(pat, et, &ety, &sub_variants) {
                        acc = Some(match acc {
                            None => c,
                            Some(prev) => {
                                let t = self.temp(Type::Bool);
                                self.emit(Inst::Bin(t, BinOp::And, prev, c, Type::Bool));
                                t
                            }
                        });
                    }
                }
                acc
            }
            Pattern::Or(alts) => {
                let mut acc: Option<Temp> = None;
                for alt in alts {
                    {
                        let c = self.pattern_cond(alt, scrut_t, scrut_ty, variants)?;
                        {
                            acc = Some(match acc {
                                None => c,
                                Some(prev) => {
                                    let t = self.temp(Type::Bool);
                                    self.emit(Inst::Bin(t, BinOp::Or, prev, c, Type::Bool));
                                    t
                                }
                            });
                        }
                    }
                }
                acc
            }
            // Range bounds are comparisons only (no arithmetic),
            // so `..=9223372036854775807` cannot overflow.
            Pattern::Range { lo, hi, inclusive } => {
                let scrut_ty = scrut_ty.deref_ty();
                let mut acc: Option<Temp> = None;
                let mut add_cmp = |this: &mut Self, op: BinOp, bound: i128| {
                    // Closure50-a: 128-bit scrutinees compare
                    // boxed [lo, hi] bounds in 128 bits (a
                    // UInt128 bound is stored as its bit
                    // pattern in `bound`); the old scalar Bin
                    // compared the box pointer and never
                    // matched a range.
                    let c = if matches!(scrut_ty, Type::Int128 | Type::UInt128) {
                        let lo_t = this.const_int(bound as i64);
                        let hi_t = this.const_int((bound >> 64) as i64);
                        let want = this.box128(lo_t, hi_t, scrut_ty.clone());
                        let signed = scrut_ty == Type::Int128;
                        let a = this.unbox128(scrut_t);
                        let b = this.unbox128(want);
                        this.cmp128(op, a, b, signed)
                    } else {
                        let want = this.temp(scrut_ty.clone());
                        this.emit(Inst::ConstInt(want, bound as i64));
                        let c = this.temp(Type::Bool);
                        this.emit(Inst::Bin(c, op, scrut_t, want, scrut_ty.clone()));
                        c
                    };
                    acc = Some(match acc {
                        None => c,
                        Some(prev) => {
                            let t = this.temp(Type::Bool);
                            this.emit(Inst::Bin(t, BinOp::And, prev, c, Type::Bool));
                            t
                        }
                    });
                };
                if let Some(lo) = lo {
                    add_cmp(self, BinOp::Ge, lo.value);
                }
                if let Some(hi) = hi {
                    add_cmp(
                        self,
                        if *inclusive { BinOp::Le } else { BinOp::Lt },
                        hi.value,
                    );
                }
                acc
            }
            Pattern::At(_, inner) => self.pattern_cond(inner, scrut_t, scrut_ty, variants),
            Pattern::Struct { name, fields, .. } => {
                let target = self.class_pattern_target(name, scrut_ty);
                let info_name = target.clone().unwrap_or_else(|| match scrut_ty.deref_ty() {
                    Type::Named(encoded) => encoded,
                    _ => String::new(),
                });
                let info = self.checker.structs.get(&info_name).cloned();
                // Field sub-conditions, computed only when
                // they can fail (loading a downcast field
                // from a smaller sibling box would read
                // past its allocation).
                let field_cond = |this: &mut Self| -> Option<Temp> {
                    let mut acc: Option<Temp> = None;
                    if let Some(info) = &info {
                        for (field, sub) in fields {
                            if !Self::pattern_may_fail(sub) {
                                continue;
                            }
                            if let Some((idx, (_, fty))) = info
                                .fields
                                .iter()
                                .enumerate()
                                .find(|(_, (n, _))| n == field)
                            {
                                let fty = fty.clone();
                                let ft = this.temp(fty.clone());
                                this.emit(Inst::FieldLoad(ft, scrut_t, idx, fty.clone()));
                                let sub_variants = this.variants_of_ty(&fty);
                                if let Some(c) = this.pattern_cond(sub, ft, &fty, &sub_variants) {
                                    acc = Some(match acc {
                                        None => c,
                                        Some(prev) => {
                                            let t = this.temp(Type::Bool);
                                            this.emit(Inst::Bin(
                                                t,
                                                BinOp::And,
                                                prev,
                                                c,
                                                Type::Bool,
                                            ));
                                            t
                                        }
                                    });
                                }
                            }
                        }
                    }
                    acc
                };
                match target {
                    None => field_cond(self),
                    Some(target) => {
                        let source = match scrut_ty.deref_ty() {
                            Type::Named(n) => n,
                            _ => String::new(),
                        };
                        if self.checker.is_subclass(&source, &target) {
                            // Same/ancestor class: always matches
                            // the class test.
                            return field_cond(self);
                        }
                        let class_cond = self.dynamic_type_matches(scrut_t, &source, &target);
                        if !fields.iter().any(|(_, sub)| Self::pattern_may_fail(sub)) {
                            return Some(class_cond);
                        }
                        // Refutable field sub-patterns run
                        // only inside the class-test branch.
                        let result = self.new_local(Type::Bool);
                        let false_t = self.temp(Type::Bool);
                        self.emit(Inst::ConstBool(false_t, false));
                        self.emit(Inst::StoreLocal(result, false_t));
                        let hit_l = self.label("class_pat_hit");
                        let end_l = self.label("class_pat_end");
                        self.emit(Inst::BrCond(class_cond, hit_l.clone(), end_l.clone()));
                        self.emit(Inst::Label(hit_l));
                        let inner = field_cond(self);
                        let value = match inner {
                            Some(c) => c,
                            None => {
                                let t = self.temp(Type::Bool);
                                self.emit(Inst::ConstBool(t, true));
                                t
                            }
                        };
                        self.emit(Inst::StoreLocal(result, value));
                        self.emit(Inst::Br(end_l.clone()));
                        self.emit(Inst::Label(end_l));
                        let t = self.temp(Type::Bool);
                        self.emit(Inst::LoadLocal(t, result));
                        Some(t)
                    }
                }
            }
        }
    }

    fn pattern_binding_types(
        &self,
        pattern: &Pattern,
        scrut_ty: &Type,
        variants: &[(String, Vec<Type>)],
        out: &mut Vec<(String, Type)>,
    ) {
        match pattern {
            Pattern::Binding(name) => out.push((name.clone(), scrut_ty.deref_ty())),
            Pattern::Variant(vname, subs) => {
                if let Some(target) = self.class_pattern_target(vname, scrut_ty) {
                    if let Some(sub) = subs.first() {
                        let sub_ty = Type::Named(target);
                        let sub_variants = self.variants_of_ty(&sub_ty);
                        self.pattern_binding_types(sub, &sub_ty, &sub_variants, out);
                    }
                } else if let Some((_, payload)) = variants
                    .iter()
                    .find(|(n, _)| n == vname.rsplit("::").next().unwrap_or(vname))
                {
                    for (sub, pty) in subs.iter().zip(payload.iter()) {
                        let sub_variants = self.variants_of_ty(pty);
                        self.pattern_binding_types(sub, pty, &sub_variants, out);
                    }
                }
            }
            Pattern::Tuple(pats) => {
                let ts = match scrut_ty.deref_ty() {
                    Type::Tuple(ts) => ts,
                    _ => Vec::new(),
                };
                for (i, pat) in pats.iter().enumerate() {
                    let ety = ts.get(i).cloned().unwrap_or(Type::Error);
                    let sub_variants = self.variants_of_ty(&ety);
                    self.pattern_binding_types(pat, &ety, &sub_variants, out);
                }
            }
            Pattern::Or(alts) => {
                if let Some(first) = alts.first() {
                    self.pattern_binding_types(first, scrut_ty, variants, out);
                }
            }
            Pattern::At(name, inner) => {
                out.push((name.clone(), scrut_ty.deref_ty()));
                self.pattern_binding_types(inner, scrut_ty, variants, out);
            }
            Pattern::Struct { name, fields, .. } => {
                let info_name = self
                    .class_pattern_target(name, scrut_ty)
                    .unwrap_or_else(|| match scrut_ty.deref_ty() {
                        Type::Named(encoded) => encoded,
                        _ => String::new(),
                    });
                let info = self.checker.structs.get(&info_name).cloned();
                if let Some(info) = info {
                    for (field, sub) in fields {
                        if let Some((_, fty)) = info.fields.iter().find(|(n, _)| n == field) {
                            let fty = fty.clone();
                            let sub_variants = self.variants_of_ty(&fty);
                            self.pattern_binding_types(sub, &fty, &sub_variants, out);
                        }
                    }
                }
            }
            _ => {}
        }
    }

    /// Store pattern bindings into preallocated locals. Or-pattern
    /// alternatives extract conditionally, so bindings come from
    /// whichever alternative actually matched.
    fn extract_pattern(
        &mut self,
        pattern: &Pattern,
        scrut_t: Temp,
        scrut_ty: &Type,
        variants: &[(String, Vec<Type>)],
        locals: &HashMap<String, Local>,
    ) {
        match pattern {
            Pattern::Binding(name) => {
                if let Some(id) = locals.get(name) {
                    self.emit(Inst::StoreLocal(*id, scrut_t));
                }
            }
            Pattern::Variant(vname, subs) => {
                if let Some(target) = self.class_pattern_target(vname, scrut_ty) {
                    if let Some(sub) = subs.first() {
                        let sub_ty = Type::Named(target);
                        let sub_variants = self.variants_of_ty(&sub_ty);
                        self.extract_pattern(sub, scrut_t, &sub_ty, &sub_variants, locals);
                    }
                } else if let Some((_, payload)) = variants
                    .iter()
                    .find(|(n, _)| n == vname.rsplit("::").next().unwrap_or(vname))
                    .cloned()
                {
                    for (j, (sub, pty)) in subs.iter().zip(payload.iter()).enumerate() {
                        let vt = self.temp(pty.clone());
                        self.emit(Inst::FieldLoad(vt, scrut_t, j + 1, pty.clone()));
                        let sub_variants = self.variants_of_ty(pty);
                        self.extract_pattern(sub, vt, pty, &sub_variants, locals);
                    }
                }
            }
            Pattern::Tuple(pats) => {
                let ts = match scrut_ty.deref_ty() {
                    Type::Tuple(ts) => ts,
                    _ => Vec::new(),
                };
                for (i, pat) in pats.iter().enumerate() {
                    let ety = ts.get(i).cloned().unwrap_or(Type::Error);
                    let et = self.temp(ety.clone());
                    self.emit(Inst::FieldLoad(et, scrut_t, i, ety.clone()));
                    let sub_variants = self.variants_of_ty(&ety);
                    self.extract_pattern(pat, et, &ety, &sub_variants, locals);
                }
            }
            Pattern::Or(alts) => {
                let done_l = self.label("or_done");
                for (i, alt) in alts.iter().enumerate() {
                    let last = i + 1 == alts.len();
                    match self.pattern_cond(alt, scrut_t, scrut_ty, variants) {
                        None => {
                            self.extract_pattern(alt, scrut_t, scrut_ty, variants, locals);
                            break;
                        }
                        Some(c) => {
                            let take_l = self.label("or_take");
                            let next_l = if last {
                                done_l.clone()
                            } else {
                                self.label("or_next")
                            };
                            self.emit(Inst::BrCond(c, take_l.clone(), next_l.clone()));
                            self.emit(Inst::Label(take_l));
                            self.extract_pattern(alt, scrut_t, scrut_ty, variants, locals);
                            self.emit(Inst::Br(done_l.clone()));
                            if !last {
                                self.emit(Inst::Label(next_l));
                            }
                        }
                    }
                }
                self.emit(Inst::Label(done_l));
            }
            Pattern::At(name, inner) => {
                if let Some(id) = locals.get(name) {
                    self.emit(Inst::StoreLocal(*id, scrut_t));
                }
                self.extract_pattern(inner, scrut_t, scrut_ty, variants, locals);
            }
            Pattern::Struct { name, fields, .. } => {
                let info_name = self
                    .class_pattern_target(name, scrut_ty)
                    .unwrap_or_else(|| match scrut_ty.deref_ty() {
                        Type::Named(encoded) => encoded,
                        _ => String::new(),
                    });
                let info = self.checker.structs.get(&info_name).cloned();
                if let Some(info) = info {
                    for (field, sub) in fields {
                        if let Some((idx, (_, fty))) = info
                            .fields
                            .iter()
                            .enumerate()
                            .find(|(_, (n, _))| n == field)
                        {
                            let fty = fty.clone();
                            let ft = self.temp(fty.clone());
                            self.emit(Inst::FieldLoad(ft, scrut_t, idx, fty.clone()));
                            let sub_variants = self.variants_of_ty(&fty);
                            self.extract_pattern(sub, ft, &fty, &sub_variants, locals);
                        }
                    }
                }
            }
            _ => {}
        }
    }

    fn match_expr(
        &mut self,
        scrutinee: &Expr,
        arms: &[Arm],
        expected: Option<&Type>,
    ) -> (Temp, Type) {
        let borrowed = match &scrutinee.kind {
            ExprKind::Unary(UnOp::Ref | UnOp::RefMut, _) => true,
            _ => match crate::checker::root_name(scrutinee) {
                Some(root) => self
                    .lookup(&root)
                    .map(|v| matches!(v.ty, Type::Ref(_, _)))
                    .unwrap_or(false),
                None => false,
            },
        };
        // Closure58-a: mirror the checker's coalesce
        // inference (`Option::None ?? "fallback"`): the
        // scrutinee lowers as `Option<inner>` from the
        // fallback arm / expected type, or the binding
        // and result slot default to Int and the String
        // fallback prints as a pointer integer.
        let scrut_hint = if !borrowed && self.checker.expr_needs_hint(scrutinee) && arms.len() == 2
        {
            let some_arm = arms.iter().find(|arm| {
                matches!(&arm.pattern, Pattern::Variant(name, binds)
                    if name == "Some" && binds.len() == 1
                        && matches!(&binds[0], Pattern::Binding(bind)
                            if matches!(&arm.body, ArmBody::Expr(e)
                                if matches!(&e.kind, ExprKind::Name(n) if n == bind))))
            });
            let none_arm = arms.iter().find(|arm| {
                matches!(&arm.pattern, Pattern::Variant(name, binds)
                    if name == "None" && binds.is_empty())
            });
            match (some_arm, none_arm) {
                (Some(_), Some(none_arm)) => expected
                    .cloned()
                    .or_else(|| match &none_arm.body {
                        ArmBody::Expr(e) => self.guess_ty(e),
                        ArmBody::Block(b) => self.guess_block_ty(b),
                    })
                    .filter(|t| *t != Type::Never && *t != Type::Error)
                    .map(|inner| Type::Option(Box::new(inner))),
                _ => None,
            }
        } else {
            None
        };
        let (scrut_t, scrut_raw) = if borrowed {
            self.expr_borrowed(scrutinee)
        } else {
            self.expr(scrutinee, scrut_hint.as_ref())
        };
        let scrut_ty = scrut_raw.deref_ty();
        let result_id = self.new_local(Type::Int);
        let zero = self.temp(Type::Int);
        self.emit(Inst::ConstInt(zero, 0));
        self.emit(Inst::StoreLocal(result_id, zero));
        let end_l = self.label("match_end");
        let variants = self.variants_of_ty(&scrut_ty);
        let before = self.snapshot_moved();
        let mut arm_states = Vec::new();
        // Closure30-b: with no expected type, a `dyn`
        // least upper bound of the arms is the expected
        // type for every arm, so a `dyn B` arm upcasts
        // before storing (see `dyn_lub_expected`). Arm
        // types are guessed with the pattern bindings in
        // a throwaway scope, so `Some(v) => v` guesses
        // the payload type.
        let lub_expected = match expected {
            Some(_) => None,
            None => {
                let mut guesses = Vec::new();
                for arm in arms {
                    let mut binding_types = Vec::new();
                    self.pattern_binding_types(
                        &arm.pattern,
                        &scrut_ty,
                        &variants,
                        &mut binding_types,
                    );
                    self.scopes.push(HashMap::new());
                    for (name, ty) in &binding_types {
                        let local_ty = if borrowed && !self.checker.is_copy(ty) {
                            Type::Ref(false, Box::new(ty.clone()))
                        } else {
                            ty.clone()
                        };
                        self.scopes.last_mut().unwrap().insert(
                            name.clone(),
                            LocalInfo {
                                id: usize::MAX,
                                ty: local_ty,
                                moved: false,
                                drop_owned: false,
                            },
                        );
                    }
                    guesses.push(match &arm.body {
                        ArmBody::Expr(e) => self.guess_ty(e),
                        ArmBody::Block(b) => self.guess_block_ty(b),
                    });
                    self.scopes.pop();
                }
                self.dyn_lub_expected(&guesses)
            }
        };
        // Closure58-a: a first arm that needs a hint
        // lowers against a later arm's guessed type
        // (mirror of the checker), so the result slot
        // is not typed from the hint-needing arm.
        // Merge fix (batch 58): only when some arm actually
        // needs a hint — otherwise this retyped every match
        // result slot from the first arm's guess and broke
        // std/storage execute (CREATE TABLE segfaulted).
        let any_arm_needs_hint = arms.iter().any(|arm| match &arm.body {
            ArmBody::Expr(e) => self.checker.expr_needs_hint(e),
            ArmBody::Block(b) => self.checker.block_needs_hint(b),
        });
        let sibling_result = if expected.is_none() && lub_expected.is_none() && any_arm_needs_hint {
            self.sibling_merged_ty(arms.iter().filter_map(|arm| match &arm.body {
                ArmBody::Expr(e) => Some(e),
                ArmBody::Block(b) => b.tail.as_deref(),
            }))
        } else {
            None
        };
        let mut result_ty: Option<Type> = expected.cloned().or(lub_expected).or(sibling_result);
        for arm in arms {
            self.restore_moved(&before);
            let arm_l = self.label("arm");
            let next_l = self.label("arm_next");
            let cond = self.pattern_cond(&arm.pattern, scrut_t, &scrut_ty, &variants);
            match (cond, &arm.guard) {
                (Some(c), Some(_)) => {
                    let guard_l = self.label("arm_guard");
                    self.emit(Inst::BrCond(c, guard_l.clone(), next_l.clone()));
                    self.emit(Inst::Label(guard_l));
                    self.scopes.push(HashMap::new());
                    self.bind_pattern(&arm.pattern, scrut_t, &scrut_ty, &variants, borrowed);
                    let (g, _) = self.expr(arm.guard.as_ref().unwrap(), Some(&Type::Bool));
                    self.scopes.pop();
                    self.emit(Inst::BrCond(g, arm_l.clone(), next_l.clone()));
                }
                (Some(c), None) => self.emit(Inst::BrCond(c, arm_l.clone(), next_l.clone())),
                (None, Some(guard)) => {
                    self.scopes.push(HashMap::new());
                    self.bind_pattern(&arm.pattern, scrut_t, &scrut_ty, &variants, borrowed);
                    let (g, _) = self.expr(guard, Some(&Type::Bool));
                    self.scopes.pop();
                    self.emit(Inst::BrCond(g, arm_l.clone(), next_l.clone()));
                }
                (None, None) => self.emit(Inst::Br(arm_l.clone())),
            }
            self.emit(Inst::Label(arm_l));
            self.scopes.push(HashMap::new());
            self.bind_pattern(&arm.pattern, scrut_t, &scrut_ty, &variants, borrowed);
            let (arm_temp, arm_ty) = match &arm.body {
                ArmBody::Expr(e) => {
                    let (t, ty) = self.expr(e, result_ty.as_ref());
                    (Some(t), ty)
                }
                ArmBody::Block(b) => self.block_with_ty(b, result_ty.as_ref()),
            };
            if arm_ty != Type::Never {
                result_ty = Some(match result_ty {
                    None => arm_ty,
                    Some(prev) if expected.is_some() => prev,
                    Some(prev) => self.checker.lub_type(&prev, &arm_ty).unwrap_or(prev),
                });
            }
            if let Some(t) = arm_temp {
                self.emit(Inst::StoreLocal(result_id, t));
            }
            let scope_idx = self.scopes.len() - 1;
            self.drop_scope_locals(scope_idx);
            self.scopes.pop();
            arm_states.push(self.snapshot_moved());
            self.emit(Inst::Br(end_l.clone()));
            self.emit(Inst::Label(next_l));
        }
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(end_l));
        self.restore_moved(&before);
        for state in &arm_states {
            let current = self.snapshot_moved();
            self.merge_moved(&current, state);
        }
        let result_ty = result_ty.unwrap_or(Type::Unit);
        self.locals[result_id] = result_ty.clone();
        let t = self.temp(result_ty.clone());
        self.emit(Inst::LoadLocal(t, result_id));
        (t, result_ty)
    }

    fn bind_pattern(
        &mut self,
        pattern: &Pattern,
        scrut_t: Temp,
        scrut_ty: &Type,
        variants: &[(String, Vec<Type>)],
        borrowed: bool,
    ) {
        let mut binding_types = Vec::new();
        self.pattern_binding_types(pattern, scrut_ty, variants, &mut binding_types);
        let mut locals: HashMap<String, Local> = HashMap::new();
        for (name, ty) in &binding_types {
            // Borrowed scrutinee: non-Copy payloads bind by
            // shared reference (checker rule) and are never
            // dropped here -- the scrutinee's owner drops them.
            let (local_ty, drop_owned) = if borrowed && !self.checker.is_copy(ty) {
                (Type::Ref(false, Box::new(ty.clone())), false)
            } else if borrowed {
                (ty.clone(), false)
            } else {
                (ty.clone(), true)
            };
            let id = self.new_local(local_ty.clone());
            let zero = self.temp(local_ty.clone());
            self.emit(Inst::ConstInt(zero, 0));
            self.emit(Inst::StoreLocal(id, zero));
            locals.insert(name.clone(), id);
            self.scopes.last_mut().unwrap().insert(
                name.clone(),
                LocalInfo {
                    id,
                    ty: local_ty,
                    moved: false,
                    drop_owned,
                },
            );
        }
        self.extract_pattern(pattern, scrut_t, scrut_ty, variants, &locals);
    }
}

impl Type {
    pub fn deref_ty(&self) -> Type {
        match self {
            Type::Ref(_, inner) => (**inner).clone(),
            other => other.clone(),
        }
    }
}
