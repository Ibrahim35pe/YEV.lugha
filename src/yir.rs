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
    ToFloat(Temp, Temp),
    ToInt(Temp, Temp),
    /// Checked explicit conversion between numeric types (and
    /// Char <-> integer): overflow, NaN/infinity to integer and
    /// invalid Char codepoints panic at runtime.
    Convert(Temp, Temp, Type, Type),
    Call(Temp, String, Vec<Temp>, Vec<Type>, Type),
    FnAddr(Temp, String),
    CallIndirect(Temp, Temp, Vec<Temp>, Vec<Type>, Type),
    RtCall(Temp, &'static str, Vec<Temp>, Type),
    AllocBox(Temp, usize), // zeroed heap box of N 8-byte slots
    FieldLoad(Temp, Temp, usize, Type),
    FieldStore(Temp, usize, Temp),
    FieldAddr(Temp, Temp, usize),
    DropLocal(Local, Type),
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
            "yev_rt_rename_file",
            "yev_rt_io_read_file",
            "yev_rt_io_write_file",
            "yev_rt_io_append_file",
            "yev_rt_io_copy_file",
            "yev_rt_io_rename",
            "yev_rt_io_remove",
            "yev_rt_io_mkdir",
            "yev_rt_io_rmdir",
            "yev_rt_io_list_dir",
            "yev_rt_io_stat",
            "yev_rt_io_watch_open",
            "yev_rt_io_watch_next",
            "yev_rt_io_watch_close",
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
        Inst::Bin(t, _, a, b, _)
        | Inst::BinWrap(t, _, a, b, _)
        | Inst::BinOverflow(t, _, a, b, _) => (Some(*t), vec![*a, *b]),
        Inst::Neg(t, a, _)
        | Inst::Not(t, a)
        | Inst::ToFloat(t, a)
        | Inst::ToInt(t, a)
        | Inst::Convert(t, a, _, _) => (Some(*t), vec![*a]),
        Inst::Call(t, _, args, _, _) => (Some(*t), args.clone()),
        Inst::CallIndirect(t, callee, args, _, _) => {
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
        Inst::FieldLoad(t, base, idx, fty) => {
            format!("  %{t} = field.load {} %{base}, {idx}", yir_type(fty))
        }
        Inst::FieldStore(base, idx, val) => format!("  field.store %{base}, {idx}, %{val}"),
        Inst::FieldAddr(t, base, idx) => format!("  %{t} = field.ptr %{base}, {idx}"),
        Inst::DropLocal(l, ty) => format!("  drop {} %l{l}", yir_type(ty)),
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
    Invalid,
}

impl PreparedPlace {
    fn ty(&self) -> Type {
        match self {
            PreparedPlace::Local { ty, .. }
            | PreparedPlace::Field { ty, .. }
            | PreparedPlace::Property { ty, .. }
            | PreparedPlace::Index { ty, .. } => ty.clone(),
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
    next_temp: Temp,
    next_label: usize,
    scopes: Vec<HashMap<String, LocalInfo>>,
    ret_ty: Type,
    self_type: Option<String>,
    /// (label, continue, break, defer-frame depth of the loop
    /// body block). A labeled break/continue targets the matching
    /// entry; its defer depth makes inner scopes' defers run too.
    loops: Vec<(Option<String>, String, String, usize)>,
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
    const_depth: usize,
}

/// Body of an async spawn wrapper: direct-call `key` (a function or
/// method key, or a captured closure name) with the captured
/// argument names, without spawning again.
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
                let (f, lifted) = lower_fn(
                    f,
                    &f.name,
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
                    || im.type_name == "Channel"
                    || im.type_name == "Task"
                    || im.type_name == "Generator"
                {
                    // `CancelToken` is concrete (not generic), so a
                    // user `impl CancelToken` lowers here like any
                    // other impl; only the generic builtin owners
                    // above are instantiated on demand.
                    continue;
                }
                for m in &im.methods {
                    let key = format!("{}${}", im.type_name, m.name);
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
                for m in &c.methods {
                    if m.is_abstract {
                        continue;
                    }
                    let key = format!("{}${}", c.name, m.decl.name);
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
    let mut idx = 0;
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
    YirModule { fns }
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
        const_depth: 0,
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
    fn emit_drop_local(&mut self, id: Local, ty: &Type) {
        if let Type::Named(name) = ty {
            if let Some(elem) = crate::checker::Checker::generator_elem(name) {
                let elem = crate::checker::subst_type(&elem, &self.subst);
                let box_t = self.temp(ty.clone());
                self.emit(Inst::LoadLocal(box_t, id));
                self.generator_close_box(box_t, &elem);
            }
        }
        self.emit(Inst::DropLocal(id, ty.clone()));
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

    fn loop_target(
        &self,
        label: &Option<String>,
    ) -> Option<(Option<String>, String, String, usize)> {
        self.loop_target_idx(label).map(|(_, target)| target)
    }

    fn loop_target_idx(
        &self,
        label: &Option<String>,
    ) -> Option<(usize, (Option<String>, String, String, usize))> {
        match label {
            Some(name) => self
                .loops
                .iter()
                .enumerate()
                .rev()
                .find(|(_, (l, _, _, _))| l.as_deref() == Some(name.as_str()))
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
                self.scopes.last_mut().unwrap().insert(
                    name.clone(),
                    LocalInfo {
                        id,
                        moved: false,
                        drop_owned: !matches!(final_ty, Type::Ref(_, _)),
                        ty: final_ty,
                    },
                );
            }
            Stmt::Assign {
                place,
                value,
                compound,
                ..
            } => {
                // The place (base and index) is evaluated exactly
                // once, before the right-hand side.
                let prepared = self.prepare_place(place);
                let place_ty = prepared.ty();
                match compound {
                    None => {
                        let (temp, _) = self.expr(value, Some(&place_ty));
                        self.store_prepared(&prepared, temp);
                    }
                    Some(op) => {
                        let old = self.load_prepared(&prepared);
                        let operand_ty = place_ty.deref_ty();
                        let (rhs, _) = self.expr(value, Some(&operand_ty));
                        let result = if operand_ty == Type::Str && *op == BinOp::Add {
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
                        self.store_prepared(&prepared, result);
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
                if let Some((target_idx, (_, _, brk, defer_depth))) = self.loop_target_idx(label) {
                    self.run_defers_from(defer_depth);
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
                if let Some((target_idx, (_, cont, _, defer_depth))) = self.loop_target_idx(label) {
                    self.run_defers_from(defer_depth);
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
                let (c, _) = self.expr(cond, Some(&Type::Bool));
                self.emit(Inst::BrCond(c, body_l.clone(), end_l.clone()));
                self.emit(Inst::Label(body_l));
                self.loops.push((
                    label.clone(),
                    cond_l.clone(),
                    end_l.clone(),
                    self.defers.len(),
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
                let cur = self.temp(var_ty.clone());
                self.emit(Inst::LoadLocal(cur, var_id));
                let end = self.temp(var_ty.clone());
                self.emit(Inst::LoadLocal(end, end_id));
                let c = self.temp(Type::Bool);
                self.emit(Inst::Bin(
                    c,
                    if *inclusive { BinOp::Le } else { BinOp::Lt },
                    cur,
                    end,
                    var_ty.clone(),
                ));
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
                    let done = self.temp(Type::Bool);
                    self.emit(Inst::Bin(done, BinOp::Eq, cur0, end0, var_ty.clone()));
                    let inc2_l = self.label("for_inc2");
                    self.emit(Inst::BrCond(done, end_l.clone(), inc2_l.clone()));
                    self.emit(Inst::Label(inc2_l));
                }
                let cur2 = self.temp(var_ty.clone());
                self.emit(Inst::LoadLocal(cur2, var_id));
                let one = self.temp(var_ty.clone());
                self.emit(Inst::ConstInt(one, 1));
                let next = self.temp(var_ty.clone());
                self.emit(Inst::Bin(next, BinOp::Add, cur2, one, var_ty.clone()));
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
                    self.foreach_generator(name, iter, body, label, iter_t, &elem);
                } else {
                    let (elem_ty, is_string) = match iter_ty.deref_ty() {
                        Type::List(e) => (*e, false),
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
                    let elem_id = self.new_local(elem_ty.clone());
                    self.emit(Inst::StoreLocal(elem_id, elem_t));
                    self.scopes.push(HashMap::new());
                    self.scopes.last_mut().unwrap().insert(
                        name.clone(),
                        LocalInfo {
                            id: elem_id,
                            ty: elem_ty,
                            moved: false,
                            drop_owned: false,
                        },
                    );
                    self.loops.push((
                        label.clone(),
                        inc_l.clone(),
                        end_l.clone(),
                        self.defers.len(),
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
                    self.expr(e, None);
                }
            },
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
    fn foreach_generator(
        &mut self,
        name: &str,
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
        self.scopes.last_mut().unwrap().insert(
            name.to_string(),
            LocalInfo {
                id: elem_id,
                ty: elem.clone(),
                moved: false,
                drop_owned: true,
            },
        );
        self.loops.push((
            label.clone(),
            cond_l.clone(),
            cleanup_l.clone(),
            self.defers.len(),
        ));
        self.gen_loops
            .push((self.loops.len() - 1, gen_id, elem.clone()));
        self.block(body, None);
        self.gen_loops.pop();
        self.loops.pop();
        let elem_moved = self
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
            val_local: Option<Local>,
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
                SelectArmKind::Recv { channel, .. } => {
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
                    let val_local = self.new_local(Type::Option(Box::new(elem.clone())));
                    infos.push(ArmInfo {
                        chan_local: Some(chan_local),
                        elem: Some(elem),
                        val_local: Some(val_local),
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
                        label,
                    });
                }
                SelectArmKind::Default => {
                    default_label = Some(label.clone());
                    infos.push(ArmInfo {
                        chan_local: None,
                        elem: None,
                        val_local: None,
                        label,
                    });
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
            let opt_ty = Type::Option(Box::new(elem.clone()));
            let next_l = self.label("select_next");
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
        for (arm, info) in arms.iter().zip(infos.iter()) {
            self.restore_moved(&before);
            self.emit(Inst::Label(info.label.clone()));
            self.scopes.push(HashMap::new());
            if let (SelectArmKind::Recv { binding, .. }, Some(elem), Some(val_local)) =
                (&arm.kind, &info.elem, info.val_local)
            {
                let opt_ty = Type::Option(Box::new(elem.clone()));
                match binding {
                    Some(name) => {
                        self.scopes.last_mut().unwrap().insert(
                            name.clone(),
                            LocalInfo {
                                id: val_local,
                                ty: opt_ty,
                                moved: false,
                                drop_owned: true,
                            },
                        );
                    }
                    None => {
                        self.emit(Inst::DropLocal(val_local, opt_ty));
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
    fn prepare_place(&mut self, place: &Expr) -> PreparedPlace {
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
                let (idx_t, _) = self.expr(idx, Some(&Type::Int));
                let elem = match base_ty.deref_ty() {
                    Type::List(elem) => *elem,
                    _ => Type::Error,
                };
                PreparedPlace::Index {
                    base_t,
                    idx_t,
                    ty: elem,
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
        let groups = self.checker.dispatch_targets(static_owner, method);
        let id_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(id_t, base_t, 0, Type::Int));
        let result = self.new_local(ret.clone());
        let end_l = self.label("dispatch_end");
        for (ids, decl_owner) in &groups {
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
                .ensure_method_lowered(decl_owner, method, decl_owner)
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

    /// Call a computed property's getter (`value: None`) or setter.
    fn property_call(
        &mut self,
        base_t: Temp,
        base_ty: &Type,
        prop: &str,
        setter: bool,
        value: Option<Temp>,
    ) -> Option<(Temp, Type)> {
        self.property_call_direct(base_t, base_ty, prop, setter, value, false)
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
            PreparedPlace::Field { base_t, idx, .. } => {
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
            PreparedPlace::Invalid => {}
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
                            return (t, fty);
                        }
                    }
                }
                let direct = self.is_super_base(base);
                if let Some(result) =
                    self.property_call_direct(base_t, &base_ty, field, false, None, direct)
                {
                    return result;
                }
                self.expr(e, None)
            }
            ExprKind::Index(base, idx) => {
                let (base_t, base_ty) = self.expr_borrowed(base);
                let (idx_t, _) = self.expr(idx, Some(&Type::Int));
                let elem = match base_ty.deref_ty() {
                    Type::List(elem) => *elem,
                    _ => Type::Error,
                };
                let t = self.temp(elem.clone());
                self.emit(Inst::RtCall(
                    t,
                    "yev_rt_list_get",
                    vec![base_t, idx_t],
                    elem.clone(),
                ));
                (t, elem)
            }
            _ => self.expr(e, None),
        }
    }

    fn expr(&mut self, e: &Expr, expected: Option<&Type>) -> (Temp, Type) {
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
                let t = self.temp(ty.clone());
                match v {
                    NumValue::Float32(f) => self.emit(Inst::ConstFloat32(t, *f)),
                    _ => self.emit(Inst::ConstInt(t, v.slot_bits())),
                }
                (t, ty)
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
                    && self.checker.fns.contains_key(name)
                {
                    self.fn_value(name, expected.unwrap().clone())
                } else {
                    let t = self.temp(Type::Error);
                    self.emit(Inst::ConstInt(t, 0));
                    (t, Type::Error)
                }
            }
            ExprKind::Qualified(parts) => self.qualified(e.span, parts, &[], expected),
            ExprKind::Unary(op, inner) => match op {
                UnOp::Neg => {
                    let (a, ty) = self.expr_borrowed(inner);
                    let ty = ty.deref_ty();
                    let t = self.temp(ty.clone());
                    self.emit(Inst::Neg(t, a, ty.clone()));
                    (t, ty)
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
                    let mask_t = self.temp(ty.clone());
                    self.emit(Inst::ConstInt(mask_t, mask));
                    let t = self.temp(ty.clone());
                    self.emit(Inst::Bin(t, BinOp::BitXor, a, mask_t, ty.clone()));
                    (t, ty)
                }
                UnOp::Not => {
                    let (a, _) = self.expr_borrowed(inner);
                    let t = self.temp(Type::Bool);
                    self.emit(Inst::Not(t, a));
                    (t, Type::Bool)
                }
                UnOp::Ref | UnOp::RefMut => {
                    let is_mut = *op == UnOp::RefMut;
                    let (t, inner_ty) = self.borrow_of(inner);
                    let ref_ty = Type::Ref(is_mut, Box::new(inner_ty));
                    self.temp_types.insert(t, ref_ty.clone());
                    (t, ref_ty)
                }
            },
            ExprKind::Binary(op, lhs, rhs) => self.binary(*op, lhs, rhs),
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
            | ExprKind::MacroCall(..)
            | ExprKind::NamedArg(..) => {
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
                let derefed = base_ty.deref_ty();
                if let Type::Tuple(ts) = &derefed {
                    if let Ok(idx) = field.parse::<usize>() {
                        if let Some(fty) = ts.get(idx).cloned() {
                            let t = self.temp(fty.clone());
                            self.emit(Inst::FieldLoad(t, base_t, idx, fty.clone()));
                            if !self.checker.is_copy(&fty) && !matches!(base_ty, Type::Ref(_, _)) {
                                if let Some(root) = crate::checker::root_name(base) {
                                    self.mark_moved(&root);
                                }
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
                            if !self.checker.is_copy(&fty) && !matches!(base_ty, Type::Ref(_, _)) {
                                if let Some(root) = crate::checker::root_name(base) {
                                    self.mark_moved(&root);
                                }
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
                    return result;
                }
                let t = self.temp(Type::Error);
                self.emit(Inst::ConstInt(t, 0));
                (t, Type::Error)
            }
            ExprKind::Index(base, idx) => {
                let (base_t, base_ty) = self.expr_borrowed(base);
                let (idx_t, _) = self.expr(idx, Some(&Type::Int));
                let elem = match base_ty.deref_ty() {
                    Type::List(elem) => *elem,
                    _ => Type::Error,
                };
                let t = self.temp(elem.clone());
                self.emit(Inst::RtCall(
                    t,
                    "yev_rt_list_get",
                    vec![base_t, idx_t],
                    elem.clone(),
                ));
                (t, elem)
            }
            ExprKind::StructLit(name, fields) => {
                let concrete = if self.checker.structs.contains_key(name) {
                    name.clone()
                } else if let Some(Type::Named(n)) = expected
                    .filter(|t| matches!(t, Type::Named(n) if n.starts_with(&format!("{name}$"))))
                {
                    n.clone()
                } else {
                    // Infer type arguments from field guesses before
                    // evaluating anything, so empty-list/None fields
                    // still get their concrete expected type.
                    let tpl = self.checker.struct_templates.get(name).cloned().unwrap();
                    let mut subst: HashMap<String, Type> = HashMap::new();
                    let saved = std::mem::replace(
                        &mut self.subst,
                        tpl.type_params
                            .iter()
                            .map(|n| (n.clone(), Type::Param(n.clone())))
                            .collect(),
                    );
                    for (fname, value, _) in fields {
                        if let Some((_, fty, _)) = tpl.fields.iter().find(|(n, _, _)| n == fname) {
                            let pattern = self.resolve(fty);
                            if let Some(actual) = self.guess_ty(value) {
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
                    match self.checker.instantiate_named(name, &arg_tys, e.span) {
                        Type::Named(n) => n,
                        _ => name.clone(),
                    }
                };
                let info = self.checker.structs.get(&concrete).cloned().unwrap();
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
                let box_t = self.temp(Type::Named(concrete.clone()));
                self.emit(Inst::AllocBox(box_t, info.fields.len().max(1)));
                for (idx, vt) in values {
                    self.emit(Inst::FieldStore(box_t, idx, vt));
                }
                (box_t, Type::Named(concrete))
            }
            ExprKind::ListLit(elems) => {
                let expected_elem = match expected {
                    Some(Type::List(t)) => Some((**t).clone()),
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
                let mut elem_ty = expected_elem.or_else(|| {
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
                let list_ty = Type::List(Box::new(elem_ty));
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
                let then_l = self.label("if_then");
                let else_l = self.label("if_else");
                let end_l = self.label("if_end");
                self.emit(Inst::BrCond(c, then_l.clone(), else_l.clone()));
                let before = self.snapshot_moved();
                self.emit(Inst::Label(then_l));
                let (then_t, then_ty) = self.block_with_ty(then, expected);
                if let Some(t) = then_t {
                    self.emit(Inst::StoreLocal(result_id, t));
                }
                let after_then = self.snapshot_moved();
                self.emit(Inst::Br(end_l.clone()));
                self.restore_moved(&before);
                self.emit(Inst::Label(else_l));
                // Without an expected type, the then-branch's actual
                // type is the result type (unless it diverges).
                let else_expected = match expected {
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
        }
    }

    /// Best-effort type without emitting code, mirroring the
    /// checker's inference for generic struct/enum literals.
    fn guess_ty(&mut self, e: &Expr) -> Option<Type> {
        match &e.kind {
            ExprKind::Int(_) => Some(Type::Int),
            ExprKind::Float(_) => Some(Type::Float),
            ExprKind::Num(v) => Some(num_value_type(*v)),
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
            ExprKind::Index(base, _) => match self.guess_ty(base)?.deref_ty() {
                Type::List(elem) => Some(*elem),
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
                        Type::Float => "Float".to_string(),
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
                        "to_string" | "input" | "arg" | "char_string" | "byte_string"
                        | "tcp_recv" | "os_random" | "udp_recv" | "udp_recv_from"
                        | "udp_peer_host" | "net_resolve" | "net_parse_ip" | "net_error_string"
                        | "net_hostname" | "tcp_peer_host" | "tcp_local_host" | "tcp_recv_n"
                        | "udp_local_host" | "udp_peek" => Some(Type::Str),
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
                        "toFloat" => Some(Type::Float),
                        "toInt8" => Some(Type::Int8),
                        "toInt16" => Some(Type::Int16),
                        "toInt32" => Some(Type::Int32),
                        "toByte" => Some(Type::Byte),
                        "toUInt16" => Some(Type::UInt16),
                        "toUInt32" => Some(Type::UInt32),
                        "toUInt64" => Some(Type::UInt64),
                        "toFloat32" => Some(Type::Float32),
                        "toChar" => Some(Type::Char),
                        "cancel_token" => Some(Type::Named("CancelToken".to_string())),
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

    /// A borrow is represented by the value itself: heap values by
    /// their pointer (so `&mut` mutation is visible to the owner),
    /// scalars by their bits (so `&Int` reads as the Int). There is
    /// no dereference-assignment syntax, so no address is needed.
    fn borrow_of(&mut self, inner: &Expr) -> (Temp, Type) {
        let (t, ty) = self.expr_borrowed(inner);
        (t, ty.deref_ty())
    }

    fn binary(&mut self, op: BinOp, lhs: &Expr, rhs: &Expr) -> (Temp, Type) {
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
                let (lt, lty) = self.expr_borrowed(lhs);
                let (rt, _) = self.expr_borrowed(rhs);
                let operand_ty = lty.deref_ty();
                if operand_ty == Type::Str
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
        let raw_sig = self.checker.fns.get(&decl_key).cloned()?;
        if decl_owner == concrete_owner
            && !crate::checker::type_contains_param(&raw_sig.ret)
            && !raw_sig
                .params
                .iter()
                .any(crate::checker::type_contains_param)
        {
            return Some((decl_key, raw_sig));
        }
        let concrete_key = format!("{concrete_owner}${method}");
        if let Some(sig) = self.checker.fns.get(&concrete_key).cloned() {
            return Some((concrete_key, sig));
        }
        let decl = self
            .checker
            .method_decls
            .get(&(decl_owner.to_string(), method.to_string()))
            .cloned()?;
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
                let concrete = crate::checker::builtin_concrete_owner(&ty)
                    .unwrap_or_else(|| owner.clone());
                self.checker
                    .assoc_instantiations
                    .insert((span.line, span.col), concrete);
                subst_parts = vec![owner, parts[1].clone()];
                &subst_parts
            }
            _ => parts,
        };
        let (owner, variant) = (&parts[0], &parts[1]);
        if args.is_empty() {
            if let Some((ty, value)) = associated_const(owner, variant) {
                let t = self.temp(ty.clone());
                match value {
                    AssocConst::Int(v) => self.emit(Inst::ConstInt(t, v as i64)),
                    AssocConst::Float(v) => self.emit(Inst::ConstFloat(t, v)),
                    AssocConst::Float32(v) => self.emit(Inst::ConstFloat32(t, v)),
                    AssocConst::Char(c) => self.emit(Inst::ConstInt(t, c as i64)),
                }
                return (t, ty);
            }
        }
        match (owner.as_str(), variant.as_str()) {
            ("Option", "Some") => {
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
                            _ => owner.clone(),
                        },
                    };
                    if let Some((key, sig)) =
                        self.ensure_method_lowered(owner, variant, &concrete_owner)
                    {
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
                let concrete_owner = match expected {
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

    fn closure_box(
        &mut self,
        lifted_name: &str,
        captures: &[(String, Type, bool)],
        fn_ty: Type,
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
                t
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
            requires: Vec::new(),
            ensures: Vec::new(),
            generator: GeneratorKind::None,
            vis: None,
            is_final: false,
            is_override: false,
            name: wrapper.clone(),
            is_async: false,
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
        self.closure_box(&wrapper, &[], fn_ty)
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
            requires: Vec::new(),
            ensures: Vec::new(),
            generator: GeneratorKind::None,
            vis: None,
            is_final: false,
            is_override: false,
            name: lifted_name.clone(),
            is_async: false,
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
        self.closure_box(&lifted_name, &captures, fn_ty)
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
            requires: Vec::new(),
            ensures: Vec::new(),
            generator: GeneratorKind::None,
            vis: None,
            is_final: false,
            is_override: false,
            name: wrapper.clone(),
            is_async: false,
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
        let (closure_t, _) = self.closure_box(&wrapper, &cap_names, fn_ty);
        self.spawn_box(closure_t, ret)
    }

    /// Lower `channel(capacity)` for a known element type.
    fn channel_new(&mut self, elem: Type, args: &[Expr]) -> (Temp, Type) {
        let cap_t = self.expr(&args[0], Some(&Type::Int)).0;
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

    /// `class_name(&value)`: the dynamic class name, selected
    /// by the hidden `$vtable` id (the static name for a
    /// standalone class with no hierarchy).
    fn class_name_builtin(&mut self, args: &[Expr]) -> (Temp, Type) {
        let (value_t, value_ty) = self.expr_borrowed(&args[0]);
        let static_name = match value_ty.deref_ty() {
            Type::Named(n) => n,
            _ => String::new(),
        };
        let in_hierarchy = self
            .checker
            .classes
            .get(&static_name)
            .map(|c| c.in_hierarchy)
            .unwrap_or(false);
        if !in_hierarchy {
            let t = self.temp(Type::Str);
            self.emit(Inst::ConstStr(t, static_name));
            return (t, Type::Str);
        }
        let id_t = self.temp(Type::Int);
        self.emit(Inst::FieldLoad(id_t, value_t, 0, Type::Int));
        let result = self.new_local(Type::Str);
        let end_l = self.label("class_name_end");
        for class in self.checker.class_subtree(&static_name) {
            let id = self.checker.classes[&class].id;
            let id_const = self.const_int(id);
            let eq = self.cmp(BinOp::Eq, id_t, id_const, &Type::Int);
            let hit_l = self.label("class_name_hit");
            let next_l = self.label("class_name_next");
            self.emit(Inst::BrCond(eq, hit_l.clone(), next_l.clone()));
            self.emit(Inst::Label(hit_l));
            let name_t = self.temp(Type::Str);
            self.emit(Inst::ConstStr(name_t, class));
            self.emit(Inst::StoreLocal(result, name_t));
            self.emit(Inst::Br(end_l.clone()));
            self.emit(Inst::Label(next_l));
        }
        let fallback = self.temp(Type::Str);
        self.emit(Inst::ConstStr(fallback, static_name));
        self.emit(Inst::StoreLocal(result, fallback));
        self.emit(Inst::Br(end_l.clone()));
        self.emit(Inst::Label(end_l));
        let t = self.temp(Type::Str);
        self.emit(Inst::LoadLocal(t, result));
        (t, Type::Str)
    }

    fn generic_call(&mut self, span: Span, name: &str, args: &[Expr]) -> (Temp, Type) {
        let (template, arg_tys) = self
            .checker
            .call_instantiations
            .get(&(span.line, span.col))
            .cloned()
            .unwrap_or_else(|| (name.to_string(), Vec::new()));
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

    fn call(
        &mut self,
        span: Span,
        callee: &Expr,
        args: &[Expr],
        expected: Option<&Type>,
    ) -> (Temp, Type) {
        // `$asyncdirect$<key>`: body of an async spawn wrapper (or
        // async fn-value wrapper) direct-calling the underlying
        // function/method/captured closure without spawning again.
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
        if let ExprKind::Field(base, method) = &callee.kind {
            // The receiver is evaluated exactly once; dispatch uses
            // its actual type.
            let (base_t, base_ty) = self.expr_borrowed(base);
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
                Type::Float => Some("Float".to_string()),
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
                if let Some((decl_owner, _, has_self)) = found {
                    // One possible implementation in the closed
                    // world calls directly, even when the static
                    // declaration is abstract.
                    let decl_owner = if self.is_super_base(base) {
                        decl_owner
                    } else {
                        let groups = self.checker.dispatch_targets(&owner, method);
                        if groups.len() == 1 {
                            groups[0].1.clone()
                        } else {
                            decl_owner
                        }
                    };
                    if has_self {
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
                        if let Some((key, sig)) =
                            self.ensure_method_lowered(&decl_owner, method, &concrete)
                        {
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
                                let captures: Vec<(Temp, Type)> = arg_temps
                                    .into_iter()
                                    .zip(sig.params.iter().cloned())
                                    .collect();
                                let ret = sig.ret.clone();
                                return self.spawn_wrapped(captures, ret, |names| {
                                    direct_call_expr(&key, names)
                                });
                            }
                            // Dynamic dispatch: a virtual call
                            // through a base class selects the
                            // override for the object's actual
                            // class. `super.method(...)` and
                            // single-implementation slots call
                            // directly.
                            if !self.is_super_base(base)
                                && self.checker.needs_dispatch(&owner, method)
                            {
                                let rest: Vec<Temp> = arg_temps.iter().skip(1).copied().collect();
                                return self.virtual_call(
                                    &owner,
                                    method,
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
                "slice" => {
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
                        Type::List(e) => *e,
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
                "contains" if matches!(base_ty.deref_ty(), Type::List(_)) => {
                    let elem = match base_ty.deref_ty() {
                        Type::List(e) => *e,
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
                "len" => {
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
            return self.qualified(span, parts, args, expected);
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
            if self.checker.generic_fns.contains_key(name) {
                return self.generic_call(span, name, args);
            }
            match name.as_str() {
                "class_name" => {
                    return self.class_name_builtin(args);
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
                    let at = if aty == Type::Float32 {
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
                    let t = self.temp(target.clone());
                    self.emit(Inst::Convert(t, at, from, target.clone()));
                    return (t, target);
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
                        .get(&(span.line, span.col))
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
                    let (ct, cty) = self.expr(&args[0], None);
                    let ret = match cty {
                        Type::Fn(_, _, r) => *r,
                        _ => Type::Int,
                    };
                    return self.spawn_box(ct, ret);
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
                    let (ct, cty) = self.expr(&args[1], None);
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
            let sig = self.checker.fns.get(name).cloned().unwrap();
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
                let key = name.clone();
                return self.spawn_wrapped(captures, ret, |names| direct_call_expr(&key, names));
            }
            let t = self.temp(sig.ret.clone());
            self.emit(Inst::Call(
                t,
                name.clone(),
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
            Pattern::Variant(vname, _) => {
                let tag_idx = variants.iter().position(|(n, _)| n == vname).unwrap_or(0);
                let tag = self.temp(Type::Int);
                self.emit(Inst::FieldLoad(tag, scrut_t, 0, Type::Int));
                let want = self.temp(Type::Int);
                self.emit(Inst::ConstInt(want, tag_idx as i64));
                let c = self.temp(Type::Bool);
                self.emit(Inst::Bin(c, BinOp::Eq, tag, want, Type::Int));
                Some(c)
            }
            Pattern::Literal(lit) => {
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
                    let want = this.temp(scrut_ty.clone());
                    this.emit(Inst::ConstInt(want, bound as i64));
                    let c = this.temp(Type::Bool);
                    this.emit(Inst::Bin(c, op, scrut_t, want, scrut_ty.clone()));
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
            Pattern::Struct { fields, .. } => {
                let info = match scrut_ty.deref_ty() {
                    Type::Named(encoded) => self.checker.structs.get(&encoded).cloned(),
                    _ => None,
                };
                let mut acc: Option<Temp> = None;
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
                            if let Some(c) = self.pattern_cond(sub, ft, &fty, &sub_variants) {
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
                    }
                }
                acc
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
            Pattern::Variant(vname, bindings) => {
                if let Some((_, payload)) = variants.iter().find(|(n, _)| n == vname) {
                    for (b, pty) in bindings.iter().zip(payload.iter()) {
                        if b != "_" {
                            out.push((b.clone(), pty.clone()));
                        }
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
            Pattern::Struct { fields, .. } => {
                let info = match scrut_ty.deref_ty() {
                    Type::Named(encoded) => self.checker.structs.get(&encoded).cloned(),
                    _ => None,
                };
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
            Pattern::Variant(vname, bindings) => {
                if let Some((_, payload)) = variants.iter().find(|(n, _)| n == vname).cloned() {
                    for (j, (b, pty)) in bindings.iter().zip(payload.iter()).enumerate() {
                        if b != "_" {
                            if let Some(id) = locals.get(b) {
                                let vt = self.temp(pty.clone());
                                self.emit(Inst::FieldLoad(vt, scrut_t, j + 1, pty.clone()));
                                self.emit(Inst::StoreLocal(*id, vt));
                            }
                        }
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
            Pattern::Struct { fields, .. } => {
                let info = match scrut_ty.deref_ty() {
                    Type::Named(encoded) => self.checker.structs.get(&encoded).cloned(),
                    _ => None,
                };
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
        let (scrut_t, scrut_raw) = if borrowed {
            self.expr_borrowed(scrutinee)
        } else {
            self.expr(scrutinee, None)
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
        let mut result_ty: Option<Type> = expected.cloned();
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
