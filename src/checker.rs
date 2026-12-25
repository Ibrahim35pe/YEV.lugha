use crate::ast::*;
use crate::diag::{Diagnostic, Span};
use std::collections::{HashMap, HashSet};

#[derive(Clone, Debug, PartialEq)]
pub enum Type {
    Bool,
    Int,
    Int8,
    Int16,
    Int32,
    /// Unsigned 8-bit integer; `UInt8` is an alias name.
    Byte,
    UInt16,
    UInt32,
    UInt64,
    Float,
    Float32,
    /// A Unicode scalar value (U+0000..U+10FFFF except surrogates).
    Char,
    Str,
    Unit,
    Never,
    Option(Box<Type>),
    Result(Box<Type>, Box<Type>),
    List(Box<Type>),
    Tuple(Vec<Type>),
    Param(String),
    /// Function/closure type; the bool is the async effect:
    /// calling an `async fn(A) -> R` spawns a thread and returns
    /// `Task<R>`, and `await` is allowed in its body.
    Fn(bool, Vec<Type>, Box<Type>),
    Ref(bool, Box<Type>),
    Named(String),
    Error,
}

/// The type of a suffixed/character literal value.
pub fn num_value_type(v: NumValue) -> Type {
    match v {
        NumValue::Int8(_) => Type::Int8,
        NumValue::Int16(_) => Type::Int16,
        NumValue::Int32(_) => Type::Int32,
        NumValue::Byte(_) => Type::Byte,
        NumValue::UInt16(_) => Type::UInt16,
        NumValue::UInt32(_) => Type::UInt32,
        NumValue::UInt64(_) => Type::UInt64,
        NumValue::Float32(_) => Type::Float32,
        NumValue::Char(_) => Type::Char,
    }
}

/// Target type of a builtin conversion function (`toInt32(x)`),
/// if `name` is one. Conversions are explicit and checked:
/// integer-to-integer and float-to-integer overflow panics
/// (decision D5), float-to-integer truncates toward zero, and
/// there are no implicit conversions between numeric types.
/// Wave-12 networking builtins: (name, argument kinds, return
/// kind, runtime symbol). Argument kinds: `I` = Int, `S` =
/// &String/String, `B` = Bool. Return kinds: `I`/`S`/`B` as
/// above. One table drives the checker, YIR lowering and the
/// YIR runtime-call whitelist so the three cannot drift.
/// Semantics are documented in docs/deepen12-net.md; hosts are
/// IPv4/IPv6 literals, `localhost`, /etc/hosts names, or DNS
/// names (system nameservers), resolved by the runtime.
pub const NET12_BUILTINS: &[(&str, &str, &str, &str)] = &[
    ("net_resolve", "S", "S", "yev_rt_net_resolve"),
    ("net_parse_ip", "S", "S", "yev_rt_net_parse_ip"),
    ("net_last_error", "", "I", "yev_rt_net_last_error"),
    ("net_error_string", "I", "S", "yev_rt_net_error_string"),
    ("net_hostname", "", "S", "yev_rt_net_hostname"),
    (
        "tcp_connect_timeout",
        "SII",
        "I",
        "yev_rt_tcp_connect_timeout",
    ),
    ("tcp_listen_addr", "SI", "I", "yev_rt_tcp_listen_addr"),
    ("tcp_listen6", "I", "I", "yev_rt_tcp_listen6"),
    ("tcp_accept_timeout", "II", "I", "yev_rt_tcp_accept_timeout"),
    ("tcp_peer_host", "I", "S", "yev_rt_tcp_peer_host"),
    ("tcp_peer_port", "I", "I", "yev_rt_tcp_peer_port"),
    ("tcp_local_host", "I", "S", "yev_rt_tcp_local_host"),
    ("tcp_local_port", "I", "I", "yev_rt_tcp_local_port"),
    ("tcp_recv_n", "II", "S", "yev_rt_tcp_recv_n"),
    ("tcp_shutdown", "II", "B", "yev_rt_tcp_shutdown"),
    (
        "tcp_set_read_timeout",
        "II",
        "B",
        "yev_rt_tcp_set_read_timeout",
    ),
    (
        "tcp_set_write_timeout",
        "II",
        "B",
        "yev_rt_tcp_set_write_timeout",
    ),
    (
        "udp_set_read_timeout",
        "II",
        "B",
        "yev_rt_udp_set_read_timeout",
    ),
    (
        "udp_set_write_timeout",
        "II",
        "B",
        "yev_rt_udp_set_write_timeout",
    ),
    ("tcp_set_nodelay", "IB", "B", "yev_rt_tcp_set_nodelay"),
    ("tcp_get_nodelay", "I", "I", "yev_rt_tcp_get_nodelay"),
    ("tcp_set_keepalive", "IB", "B", "yev_rt_tcp_set_keepalive"),
    ("tcp_get_keepalive", "I", "I", "yev_rt_tcp_get_keepalive"),
    (
        "tcp_set_keepalive_params",
        "IIII",
        "B",
        "yev_rt_tcp_set_keepalive_params",
    ),
    ("udp_bind_addr", "SI", "I", "yev_rt_udp_bind_addr"),
    ("udp_bind6", "I", "I", "yev_rt_udp_bind6"),
    (
        "udp_bind_reuse_addr",
        "SI",
        "I",
        "yev_rt_udp_bind_reuse_addr",
    ),
    ("udp_local_host", "I", "S", "yev_rt_udp_local_host"),
    ("udp_disconnect", "I", "B", "yev_rt_udp_disconnect"),
    ("udp_peek", "I", "S", "yev_rt_udp_peek"),
    ("udp_set_broadcast", "IB", "B", "yev_rt_udp_set_broadcast"),
    ("udp_get_broadcast", "I", "I", "yev_rt_udp_get_broadcast"),
    ("udp_set_ttl", "II", "B", "yev_rt_udp_set_ttl"),
    ("udp_get_ttl", "I", "I", "yev_rt_udp_get_ttl"),
    (
        "udp_set_multicast_ttl",
        "II",
        "B",
        "yev_rt_udp_set_multicast_ttl",
    ),
    (
        "udp_set_multicast_loop",
        "IB",
        "B",
        "yev_rt_udp_set_multicast_loop",
    ),
    ("udp_join_multicast", "IS", "B", "yev_rt_udp_join_multicast"),
    (
        "udp_leave_multicast",
        "IS",
        "B",
        "yev_rt_udp_leave_multicast",
    ),
    (
        "sock_set_recv_buffer",
        "II",
        "B",
        "yev_rt_sock_set_recv_buffer",
    ),
    (
        "sock_set_send_buffer",
        "II",
        "B",
        "yev_rt_sock_set_send_buffer",
    ),
    (
        "sock_get_recv_buffer",
        "I",
        "I",
        "yev_rt_sock_get_recv_buffer",
    ),
    (
        "sock_get_send_buffer",
        "I",
        "I",
        "yev_rt_sock_get_send_buffer",
    ),
    ("sock_set_reuseaddr", "IB", "B", "yev_rt_sock_set_reuseaddr"),
    ("sock_get_reuseaddr", "I", "I", "yev_rt_sock_get_reuseaddr"),
    // Wave-13 networking remainders (docs/deepen13-net.md):
    // typed-error support, IDNA, search domains, Happy
    // Eyeballs, absolute deadlines, poll/cancellation,
    // scatter/gather + batched datagrams, more options,
    // multicast interface/source selection. Kind `L` =
    // List<String>.
    ("net_clear_error", "", "I", "yev_rt_net_clear_error"),
    ("net_idna_to_ascii", "S", "S", "yev_rt_net_idna_to_ascii"),
    ("net_search_domains", "", "S", "yev_rt_net_search_domains"),
    ("tcp_connect_happy", "SIII", "I", "yev_rt_tcp_connect_happy"),
    ("tcp_connect_start", "SI", "I", "yev_rt_tcp_connect_start"),
    (
        "sock_connect_result",
        "I",
        "I",
        "yev_rt_sock_connect_result",
    ),
    (
        "tcp_connect_deadline",
        "SII",
        "I",
        "yev_rt_tcp_connect_deadline",
    ),
    (
        "tcp_accept_deadline",
        "II",
        "I",
        "yev_rt_tcp_accept_deadline",
    ),
    ("sock_poll", "III", "I", "yev_rt_sock_poll"),
    ("sock_poll_cancel", "IIII", "I", "yev_rt_sock_poll_cancel"),
    ("net_cancel_new", "", "I", "yev_rt_net_cancel_new"),
    ("net_cancel_signal", "I", "B", "yev_rt_net_cancel_signal"),
    (
        "sock_set_nonblocking",
        "IB",
        "B",
        "yev_rt_sock_set_nonblocking",
    ),
    (
        "sock_get_nonblocking",
        "I",
        "I",
        "yev_rt_sock_get_nonblocking",
    ),
    (
        "sock_set_read_deadline",
        "II",
        "B",
        "yev_rt_sock_set_read_deadline",
    ),
    (
        "sock_set_write_deadline",
        "II",
        "B",
        "yev_rt_sock_set_write_deadline",
    ),
    ("udp_shutdown", "II", "B", "yev_rt_udp_shutdown"),
    ("udp_recv_trunc", "II", "S", "yev_rt_udp_recv_trunc"),
    (
        "udp_last_datagram_len",
        "",
        "I",
        "yev_rt_udp_last_datagram_len",
    ),
    ("tcp_send_parts", "IL", "I", "yev_rt_tcp_send_parts"),
    ("udp_send_parts", "IL", "B", "yev_rt_udp_send_parts"),
    ("udp_send_batch", "IL", "I", "yev_rt_udp_send_batch"),
    ("udp_recv_batch", "III", "S", "yev_rt_udp_recv_batch"),
    ("sock_set_reuseport", "IB", "B", "yev_rt_sock_set_reuseport"),
    ("sock_get_reuseport", "I", "I", "yev_rt_sock_get_reuseport"),
    ("sock_set_v6only", "IB", "B", "yev_rt_sock_set_v6only"),
    ("sock_get_v6only", "I", "I", "yev_rt_sock_get_v6only"),
    ("sock_set_linger", "IBI", "B", "yev_rt_sock_set_linger"),
    ("sock_get_linger", "I", "I", "yev_rt_sock_get_linger"),
    ("tcp_info", "I", "S", "yev_rt_tcp_info"),
    ("tcp_set_quickack", "IB", "B", "yev_rt_tcp_set_quickack"),
    ("tcp_get_quickack", "I", "I", "yev_rt_tcp_get_quickack"),
    ("tcp_set_cork", "IB", "B", "yev_rt_tcp_set_cork"),
    (
        "udp_join_multicast_if",
        "ISS",
        "B",
        "yev_rt_udp_join_multicast_if",
    ),
    (
        "udp_leave_multicast_if",
        "ISS",
        "B",
        "yev_rt_udp_leave_multicast_if",
    ),
    (
        "udp_join_source_multicast",
        "ISSS",
        "B",
        "yev_rt_udp_join_source_multicast",
    ),
    (
        "udp_leave_source_multicast",
        "ISSS",
        "B",
        "yev_rt_udp_leave_source_multicast",
    ),
    (
        "udp_set_multicast_if",
        "IS",
        "B",
        "yev_rt_udp_set_multicast_if",
    ),
    (
        "udp_join_multicast6",
        "ISI",
        "B",
        "yev_rt_udp_join_multicast6",
    ),
    (
        "udp_leave_multicast6",
        "ISI",
        "B",
        "yev_rt_udp_leave_multicast6",
    ),
    ("sock_family", "I", "I", "yev_rt_sock_family"),
];
pub fn net12_builtin(name: &str) -> Option<(&'static str, &'static str, &'static str)> {
    NET12_BUILTINS
        .iter()
        .find(|(n, _, _, _)| *n == name)
        .map(|(_, a, r, rt)| (*a, *r, *rt))
}
/// yev.io (spec 20.6) low-level builtins: same table shape as
/// NET12_BUILTINS. Unlike the legacy file builtins (Bool or a
/// fixed error string), every fallible operation here reports
/// the positive OS errno, so `std/io.yev` can build a typed
/// `IoError` instead of guessing. Return kinds extend the net
/// set: `R` = Result<String, Int> (errno), `D` =
/// Result<List<String>, Int>, `N` = List<Int> (io_stat fields:
/// [errno, kind, size, modified_ms, permissions, device, inode];
/// kind 0=file, 1=directory, 2=symlink, 3=other). The errno
/// return of the `I` operations is 0 on success. `io_watch_open`
/// returns a watch handle (>= 0) or the negative errno;
/// `io_watch_next(handle, timeout_ms)` returns "" on timeout,
/// "E<errno>" on error, otherwise one "<mask> <name-len> <name>"
/// record per pending kernel event, each terminated by '\n'
/// (name is "" for the watched path itself; masks are the
/// inotify IN_* bits). Semantics: docs/closure-io.md.
pub const IO_BUILTINS: &[(&str, &str, &str, &str)] = &[
    ("io_read_file", "S", "R", "yev_rt_io_read_file"),
    ("io_write_file", "SS", "I", "yev_rt_io_write_file"),
    ("io_append_file", "SS", "I", "yev_rt_io_append_file"),
    ("io_copy_file", "SS", "I", "yev_rt_io_copy_file"),
    ("io_rename", "SS", "I", "yev_rt_io_rename"),
    ("io_remove", "S", "I", "yev_rt_io_remove"),
    ("io_mkdir", "S", "I", "yev_rt_io_mkdir"),
    ("io_rmdir", "S", "I", "yev_rt_io_rmdir"),
    ("io_list_dir", "S", "D", "yev_rt_io_list_dir"),
    ("io_stat", "SB", "N", "yev_rt_io_stat"),
    ("io_watch_open", "S", "I", "yev_rt_io_watch_open"),
    ("io_watch_next", "II", "S", "yev_rt_io_watch_next"),
    ("io_watch_close", "I", "B", "yev_rt_io_watch_close"),
];
pub fn io_builtin(name: &str) -> Option<(&'static str, &'static str, &'static str)> {
    IO_BUILTINS
        .iter()
        .find(|(n, _, _, _)| *n == name)
        .map(|(_, a, r, rt)| (*a, *r, *rt))
}
pub fn net12_ret_type(kind: &str) -> Type {
    match kind {
        "S" => Type::Str,
        "B" => Type::Bool,
        "R" => Type::Result(Box::new(Type::Str), Box::new(Type::Int)),
        "D" => Type::Result(
            Box::new(Type::List(Box::new(Type::Str))),
            Box::new(Type::Int),
        ),
        "N" => Type::List(Box::new(Type::Int)),
        _ => Type::Int,
    }
}

pub fn conversion_target(name: &str) -> Option<Type> {
    Some(match name {
        "toInt" => Type::Int,
        "toInt8" => Type::Int8,
        "toInt16" => Type::Int16,
        "toInt32" => Type::Int32,
        "toByte" => Type::Byte,
        "toUInt16" => Type::UInt16,
        "toUInt32" => Type::UInt32,
        "toUInt64" => Type::UInt64,
        "toFloat" => Type::Float,
        "toFloat32" => Type::Float32,
        "toChar" => Type::Char,
        _ => return None,
    })
}

/// Whether a value of `from` may be converted to `to` with a
/// builtin conversion: numeric-to-numeric, Char-to-integer and
/// integer-to-Char. Bool and String never convert implicitly
/// or explicitly through these functions.
pub fn conversion_allowed(from: &Type, to: &Type) -> bool {
    let from = from.deref();
    (from.is_numeric() && to.is_numeric())
        || (from == Type::Char && to.is_integer())
        || (from.is_integer() && *to == Type::Char)
}

/// Value of a builtin associated constant (`Int32::MAX`,
/// `Float::EPSILON`, `Char::MAX`).
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum AssocConst {
    Int(i128),
    Float(f64),
    Float32(f32),
    Char(char),
}

/// Resolve `Owner::NAME` for a builtin scalar type's associated
/// constants. Integer types have `MIN`/`MAX`; floats have
/// `MAX`/`MIN` (largest/smallest finite, so `MIN == -MAX`),
/// `MIN_POSITIVE`, `EPSILON`, `INFINITY`, `NEG_INFINITY` and
/// `NAN`; `Char` has `MIN`/`MAX`.
pub fn associated_const(owner: &str, name: &str) -> Option<(Type, AssocConst)> {
    let ty = Type::from_name(owner)?;
    if ty.is_integer() {
        let (min, max) = ty.int_range()?;
        return match name {
            "MIN" => Some((ty, AssocConst::Int(min))),
            "MAX" => Some((ty, AssocConst::Int(max))),
            _ => None,
        };
    }
    match (&ty, name) {
        (Type::Float, "MAX") => Some((ty.clone(), AssocConst::Float(f64::MAX))),
        (Type::Float, "MIN") => Some((ty.clone(), AssocConst::Float(f64::MIN))),
        (Type::Float, "MIN_POSITIVE") => Some((ty.clone(), AssocConst::Float(f64::MIN_POSITIVE))),
        (Type::Float, "EPSILON") => Some((ty.clone(), AssocConst::Float(f64::EPSILON))),
        (Type::Float, "INFINITY") => Some((ty.clone(), AssocConst::Float(f64::INFINITY))),
        (Type::Float, "NEG_INFINITY") => Some((ty.clone(), AssocConst::Float(f64::NEG_INFINITY))),
        (Type::Float, "NAN") => Some((ty.clone(), AssocConst::Float(f64::NAN))),
        (Type::Float32, "MAX") => Some((ty.clone(), AssocConst::Float32(f32::MAX))),
        (Type::Float32, "MIN") => Some((ty.clone(), AssocConst::Float32(f32::MIN))),
        (Type::Float32, "MIN_POSITIVE") => {
            Some((ty.clone(), AssocConst::Float32(f32::MIN_POSITIVE)))
        }
        (Type::Float32, "EPSILON") => Some((ty.clone(), AssocConst::Float32(f32::EPSILON))),
        (Type::Float32, "INFINITY") => Some((ty.clone(), AssocConst::Float32(f32::INFINITY))),
        (Type::Float32, "NEG_INFINITY") => {
            Some((ty.clone(), AssocConst::Float32(f32::NEG_INFINITY)))
        }
        (Type::Float32, "NAN") => Some((ty.clone(), AssocConst::Float32(f32::NAN))),
        (Type::Char, "MIN") => Some((ty.clone(), AssocConst::Char('\0'))),
        (Type::Char, "MAX") => Some((ty.clone(), AssocConst::Char('\u{10ffff}'))),
        _ => None,
    }
}

/// Builtin numeric methods. Plain operators are always checked
/// (D5); these are the explicit escape hatches: `wrapping_*`
/// reduces modulo 2^bits, `saturating_*` clamps to MIN/MAX and
/// `checked_*` returns `Option` (`None` on overflow or division
/// by zero).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum NumMethod {
    Wrapping(BinOp),
    WrappingNeg,
    Saturating(BinOp),
    Checked(BinOp),
    CheckedNeg,
    Abs,
    Min,
    Max,
    IsNan,
    IsInfinite,
    IsFinite,
}

pub fn num_method(method: &str) -> Option<NumMethod> {
    Some(match method {
        "wrapping_add" => NumMethod::Wrapping(BinOp::Add),
        "wrapping_sub" => NumMethod::Wrapping(BinOp::Sub),
        "wrapping_mul" => NumMethod::Wrapping(BinOp::Mul),
        "wrapping_neg" => NumMethod::WrappingNeg,
        "saturating_add" => NumMethod::Saturating(BinOp::Add),
        "saturating_sub" => NumMethod::Saturating(BinOp::Sub),
        "saturating_mul" => NumMethod::Saturating(BinOp::Mul),
        "checked_add" => NumMethod::Checked(BinOp::Add),
        "checked_sub" => NumMethod::Checked(BinOp::Sub),
        "checked_mul" => NumMethod::Checked(BinOp::Mul),
        "checked_div" => NumMethod::Checked(BinOp::Div),
        "checked_rem" => NumMethod::Checked(BinOp::Mod),
        "checked_neg" => NumMethod::CheckedNeg,
        "abs" => NumMethod::Abs,
        "min" => NumMethod::Min,
        "max" => NumMethod::Max,
        "is_nan" => NumMethod::IsNan,
        "is_infinite" => NumMethod::IsInfinite,
        "is_finite" => NumMethod::IsFinite,
        _ => return None,
    })
}

/// Return type of a builtin numeric method on `ty`, or `None`
/// when the method does not apply to that receiver type.
pub fn num_method_ret(ty: &Type, method: NumMethod) -> Option<Type> {
    match method {
        NumMethod::Wrapping(_) | NumMethod::WrappingNeg | NumMethod::Saturating(_) => {
            ty.is_integer().then(|| ty.clone())
        }
        NumMethod::Checked(_) | NumMethod::CheckedNeg => {
            ty.is_integer().then(|| Type::Option(Box::new(ty.clone())))
        }
        NumMethod::Abs => (ty.is_signed_int() || ty.is_float()).then(|| ty.clone()),
        NumMethod::Min | NumMethod::Max => {
            (ty.is_numeric() || *ty == Type::Char).then(|| ty.clone())
        }
        NumMethod::IsNan | NumMethod::IsInfinite | NumMethod::IsFinite => {
            ty.is_float().then_some(Type::Bool)
        }
    }
}

/// Whether a builtin numeric method takes one argument of the
/// receiver type.
pub fn num_method_takes_arg(method: NumMethod) -> bool {
    matches!(
        method,
        NumMethod::Wrapping(_)
            | NumMethod::Saturating(_)
            | NumMethod::Checked(_)
            | NumMethod::Min
            | NumMethod::Max
    )
}

thread_local! {
    static GENERIC_INSTANCES: std::cell::RefCell<HashMap<String, (String, Vec<Type>)>> =
        std::cell::RefCell::new(HashMap::new());
}

pub fn register_generic_instance(encoded: &str, base: &str, args: &[Type]) {
    GENERIC_INSTANCES.with(|m| {
        m.borrow_mut()
            .insert(encoded.to_string(), (base.to_string(), args.to_vec()));
    });
}

pub fn generic_instance(encoded: &str) -> Option<(String, Vec<Type>)> {
    GENERIC_INSTANCES.with(|m| m.borrow().get(encoded).cloned())
}

/// Encoded concrete owner name for a builtin generic type
/// (`List<Int>` -> `List$Int`), registered so
/// `generic_instance` can recover the type arguments when a
/// method/property body on `impl List`/`impl Option`/
/// `impl Result` is lowered for a concrete element type.
pub fn builtin_concrete_owner(ty: &Type) -> Option<String> {
    let (base, args): (&str, Vec<Type>) = match ty.deref() {
        Type::List(elem) => ("List", vec![*elem]),
        Type::Option(elem) => ("Option", vec![*elem]),
        Type::Result(ok, err) => ("Result", vec![*ok, *err]),
        _ => return None,
    };
    let encoded = format!(
        "{}${}",
        base,
        args.iter().map(type_code).collect::<Vec<_>>().join("$")
    );
    register_generic_instance(&encoded, base, &args);
    Some(encoded)
}

impl Type {
    pub fn display(&self) -> String {
        match self {
            Type::Bool => "Bool".into(),
            Type::Int => "Int".into(),
            Type::Int8 => "Int8".into(),
            Type::Int16 => "Int16".into(),
            Type::Int32 => "Int32".into(),
            Type::Byte => "Byte".into(),
            Type::UInt16 => "UInt16".into(),
            Type::UInt32 => "UInt32".into(),
            Type::UInt64 => "UInt64".into(),
            Type::Float => "Float".into(),
            Type::Float32 => "Float32".into(),
            Type::Char => "Char".into(),
            Type::Str => "String".into(),
            Type::Unit => "Unit".into(),
            Type::Never => "Never".into(),
            Type::Option(t) => format!("Option<{}>", t.display()),
            Type::Result(a, b) => format!("Result<{}, {}>", a.display(), b.display()),
            Type::List(t) => format!("List<{}>", t.display()),
            Type::Tuple(ts) => format!(
                "({})",
                ts.iter()
                    .map(|t| t.display())
                    .collect::<Vec<_>>()
                    .join(", ")
            ),
            Type::Param(n) => n.clone(),
            Type::Fn(is_async, params, ret) => format!(
                "{}fn({}) -> {}",
                if *is_async { "async " } else { "" },
                params
                    .iter()
                    .map(|t| t.display())
                    .collect::<Vec<_>>()
                    .join(", "),
                ret.display()
            ),
            Type::Ref(false, t) => format!("&{}", t.display()),
            Type::Ref(true, t) => format!("&mut {}", t.display()),
            Type::Named(n) => match generic_instance(n) {
                Some((base, args)) => format!(
                    "{}<{}>",
                    base,
                    args.iter()
                        .map(|t| t.display())
                        .collect::<Vec<_>>()
                        .join(", ")
                ),
                None => n.clone(),
            },
            Type::Error => "<error>".into(),
        }
    }
    fn deref(&self) -> Type {
        match self {
            Type::Ref(_, inner) => (**inner).clone(),
            other => other.clone(),
        }
    }

    /// The builtin scalar type with this name, if any. `Int64`,
    /// `Float64` and `UInt8` are alias names for `Int`, `Float`
    /// and `Byte`.
    pub fn from_name(name: &str) -> Option<Type> {
        Some(match name {
            "Bool" => Type::Bool,
            "Int" | "Int64" => Type::Int,
            "Int8" => Type::Int8,
            "Int16" => Type::Int16,
            "Int32" => Type::Int32,
            "Byte" | "UInt8" => Type::Byte,
            "UInt16" => Type::UInt16,
            "UInt32" => Type::UInt32,
            "UInt64" => Type::UInt64,
            "Float" | "Float64" => Type::Float,
            "Float32" => Type::Float32,
            "Char" => Type::Char,
            "String" => Type::Str,
            "Unit" => Type::Unit,
            _ => return None,
        })
    }

    pub fn is_integer(&self) -> bool {
        matches!(
            self,
            Type::Int
                | Type::Int8
                | Type::Int16
                | Type::Int32
                | Type::Byte
                | Type::UInt16
                | Type::UInt32
                | Type::UInt64
        )
    }
    pub fn is_signed_int(&self) -> bool {
        matches!(self, Type::Int | Type::Int8 | Type::Int16 | Type::Int32)
    }
    pub fn is_float(&self) -> bool {
        matches!(self, Type::Float | Type::Float32)
    }
    /// Integer or float (not Char/Bool): arithmetic operands and
    /// conversion sources/targets.
    pub fn is_numeric(&self) -> bool {
        self.is_integer() || self.is_float()
    }
    /// Bit width of an integer type.
    pub fn int_bits(&self) -> Option<u32> {
        Some(match self {
            Type::Int8 | Type::Byte => 8,
            Type::Int16 | Type::UInt16 => 16,
            Type::Int32 | Type::UInt32 => 32,
            Type::Int | Type::UInt64 => 64,
            _ => return None,
        })
    }
    /// Inclusive value range of an integer type, as i128.
    pub fn int_range(&self) -> Option<(i128, i128)> {
        let bits = self.int_bits()?;
        if self.is_signed_int() {
            Some((-(1i128 << (bits - 1)), (1i128 << (bits - 1)) - 1))
        } else {
            Some((0, (1i128 << bits) - 1))
        }
    }
}

/// Injective encoding of a type for synthesized names. Synthesized
/// names use `$` as separator (user identifiers cannot contain `$`),
/// and every component here is length-prefixed, so distinct types
/// never encode to the same string (e.g. `List<Int>` vs a user type
/// named `List_Int`, or `(Int, String)` vs `Tuple_Int_String`).
pub fn type_code(ty: &Type) -> String {
    fn enc(inner: String) -> String {
        format!("{}_{}", inner.len(), inner)
    }
    match ty {
        Type::Bool => "Bool".into(),
        Type::Int => "Int".into(),
        Type::Int8 => "Int8".into(),
        Type::Int16 => "Int16".into(),
        Type::Int32 => "Int32".into(),
        Type::Byte => "Byte".into(),
        Type::UInt16 => "UInt16".into(),
        Type::UInt32 => "UInt32".into(),
        Type::UInt64 => "UInt64".into(),
        Type::Float => "Float".into(),
        Type::Float32 => "Float32".into(),
        Type::Char => "Char".into(),
        Type::Str => "String".into(),
        Type::Unit => "Unit".into(),
        Type::Never => "Never".into(),
        Type::Option(t) => format!("Option{}", enc(type_code(t))),
        Type::Result(a, b) => format!("Result{}{}", enc(type_code(a)), enc(type_code(b))),
        Type::List(t) => format!("List{}", enc(type_code(t))),
        Type::Tuple(ts) => format!(
            "Tuple{}{}",
            ts.len(),
            ts.iter().map(|t| enc(type_code(t))).collect::<String>()
        ),
        Type::Param(n) => format!("Param{}", enc(n.clone())),
        Type::Fn(is_async, params, ret) => format!(
            "{}{}{}{}",
            if *is_async { "AsyncFn" } else { "Fn" },
            params.len(),
            params.iter().map(|t| enc(type_code(t))).collect::<String>(),
            enc(type_code(ret))
        ),
        Type::Ref(m, t) => format!("{}{}", if *m { "RefMut" } else { "Ref" }, enc(type_code(t))),
        Type::Named(n) => format!("Named{}", enc(n.clone())),
        Type::Error => "Error".into(),
    }
}

pub fn subst_type(ty: &Type, subst: &HashMap<String, Type>) -> Type {
    match ty {
        Type::Param(n) => subst.get(n).cloned().unwrap_or_else(|| ty.clone()),
        Type::Option(t) => Type::Option(Box::new(subst_type(t, subst))),
        Type::Result(a, b) => Type::Result(
            Box::new(subst_type(a, subst)),
            Box::new(subst_type(b, subst)),
        ),
        Type::List(t) => Type::List(Box::new(subst_type(t, subst))),
        Type::Tuple(ts) => Type::Tuple(ts.iter().map(|t| subst_type(t, subst)).collect()),
        Type::Ref(m, t) => Type::Ref(*m, Box::new(subst_type(t, subst))),
        Type::Fn(is_async, params, ret) => Type::Fn(
            *is_async,
            params.iter().map(|t| subst_type(t, subst)).collect(),
            Box::new(subst_type(ret, subst)),
        ),
        Type::Named(n) => match generic_instance(n) {
            Some((base, args)) => {
                let concrete: Vec<Type> = args.iter().map(|t| subst_type(t, subst)).collect();
                let encoded = format!(
                    "{}${}",
                    base,
                    concrete.iter().map(type_code).collect::<Vec<_>>().join("$")
                );
                register_generic_instance(&encoded, &base, &concrete);
                Type::Named(encoded)
            }
            None => ty.clone(),
        },
        other => other.clone(),
    }
}

#[derive(Clone, Debug)]
pub struct FnSig {
    pub params: Vec<Type>,
    /// The body's return type. For an async fn the *call* result
    /// is `Task<ret>` (see `Checker::call_result`).
    pub ret: Type,
    pub is_async: bool,
}

/// `Task<inner>` type, registering the generic instance (but not
/// the struct entry; `Checker::task_type` does that too). Usable
/// from read-only guessing code.
pub fn task_type_of(inner: &Type) -> Type {
    let encoded = format!("Task${}", type_code(inner));
    register_generic_instance(&encoded, "Task", std::slice::from_ref(inner));
    Type::Named(encoded)
}

/// `Generator<inner>` type (a lazy generator handle), registering
/// the generic instance. Usable from read-only guessing code;
/// `Checker::generator_type` also registers the hidden struct
/// entry describing the box layout.
pub fn generator_type_of(inner: &Type) -> Type {
    let encoded = format!("Generator${}", type_code(inner));
    register_generic_instance(&encoded, "Generator", std::slice::from_ref(inner));
    Type::Named(encoded)
}

#[derive(Clone, Debug)]
pub struct StructInfo {
    pub fields: Vec<(String, Type)>,
}

#[derive(Clone, Debug)]
pub struct EnumInfo {
    pub variants: Vec<(String, Vec<Type>)>,
}

/// One field declared directly in a class (inherited fields are
/// flattened into `structs` by `resolve_classes`, root-to-leaf,
/// behind a hidden `$vtable` class-id slot when the class takes
/// part in a hierarchy).
#[derive(Clone, Debug)]
pub struct ClassFieldInfo {
    pub name: String,
    pub ty: Type,
    pub vis: Visibility,
    pub default: Option<Expr>,
    pub span: Span,
    pub declaring: String,
}

/// One method/property declared directly for a class: in its
/// body, in an inherent `impl` block, or in a trait `impl`.
/// Synthetic `$…` helpers (contract inners, lazy producers) are
/// not recorded; `$get$`/`$set$` properties are.
#[derive(Clone, Debug)]
pub struct ClassMethodInfo {
    pub name: String,
    pub vis: Visibility,
    pub is_abstract: bool,
    pub is_final: bool,
    pub is_override: bool,
    pub from_trait: bool,
    pub in_class_body: bool,
    pub span: Span,
    pub declaring: String,
}

impl ClassMethodInfo {
    /// Display name without the synthetic property prefix.
    pub fn display_name(&self) -> &str {
        self.name
            .strip_prefix("$get$")
            .or_else(|| self.name.strip_prefix("$set$"))
            .unwrap_or(&self.name)
    }
    pub fn is_property(&self) -> bool {
        self.name.starts_with("$get$") || self.name.starts_with("$set$")
    }
}

/// A class known to the checker: a plain `class` (struct+impl
/// desugaring plus `$class$` marker) or an extended
/// `Item::Class`. See docs/INHERITANCE.md.
#[derive(Clone, Debug)]
pub struct ClassInfo {
    pub name: String,
    pub span: Span,
    pub parent: Option<String>,
    pub parent_span: Span,
    pub implements: Vec<(String, Span)>,
    pub is_abstract: bool,
    pub is_final: bool,
    pub is_sealed: bool,
    pub extended: bool,
    pub file_id: u64,
    pub own_fields: Vec<ClassFieldInfo>,
    pub declared_methods: Vec<ClassMethodInfo>,
    /// True when the class has a parent or a subclass: its
    /// layout then starts with the hidden `$vtable` class id
    /// used for dynamic dispatch, `is_a`, `downcast` and
    /// `class_name`. A standalone plain class keeps its exact
    /// historical layout.
    pub in_hierarchy: bool,
    /// Runtime class id stored in `$vtable` (0 = standalone).
    pub id: i64,
}

#[derive(Clone, Debug)]
struct VarInfo {
    ty: Type,
    mutable: bool,
    moved: bool,
    /// If this variable holds a borrow, the (root name, is_mut) pairs
    /// it borrows from (several for `if`/`match` borrow sources).
    borrow_of: Vec<(String, bool)>,
    /// Captured by the enclosing closure (moving it out is rejected:
    /// a closure may be called more than once).
    captured: bool,
}

pub struct Checker {
    pub fns: HashMap<String, FnSig>,
    pub structs: HashMap<String, StructInfo>,
    pub enums: HashMap<String, EnumInfo>,
    pub consts: HashMap<String, Type>,
    pub aliases: HashMap<String, Type>,
    pub methods: HashMap<(String, String), (String, bool)>, // (type, method) -> (fn key, has self)
    current_impl: Option<String>,
    pub generic_fns: HashMap<String, FnDecl>,
    pub struct_templates: HashMap<String, StructDecl>,
    pub enum_templates: HashMap<String, EnumDecl>,
    pub traits: HashMap<String, TraitDecl>,
    pub trait_impls: HashSet<(String, String)>, // (trait, type)
    /// All classes by name, in declaration order (`class_order`).
    pub classes: HashMap<String, ClassInfo>,
    pub class_order: Vec<String>,
    /// `override`/`final`/visibility marks from inherent `impl`
    /// blocks, recorded by the parser as `$meta$…` constants:
    /// checker key `Type$method` -> mark.
    override_marks: HashSet<String>,
    final_marks: HashSet<String>,
    vis_marks: HashMap<String, Visibility>,
    /// Type of the `self` parameter of the method body being
    /// checked (for `super`), and closure nesting inside it
    /// (`super` does not cross a closure boundary).
    current_self_ty: Option<Type>,
    closure_depth: usize,
    pub instantiations: Vec<(FnDecl, String, HashMap<String, Type>)>,
    pub call_instantiations: HashMap<(usize, usize), (String, Vec<Type>)>,
    /// Concrete owner (`Store$String`) inferred for an associated
    /// function call on a generic type (`Store::spawn(...)`),
    /// keyed by call span, so YIR lowers the right monomorphized
    /// method even when no expected type drove the inference.
    pub assoc_instantiations: HashMap<(usize, usize), String>,
    pub lambda_captures: HashMap<(usize, usize), Vec<(String, Type, bool)>>,
    current_type_params: Vec<(String, Option<String>)>,
    pub method_decls: HashMap<(String, String), FnDecl>,
    alias_decls: HashMap<String, TypeAliasDecl>,
    alias_visiting: Vec<String>,
    /// Inside call arguments, passing a `&mut` variable reborrows it
    /// for the call instead of moving it.
    reborrow: bool,
    /// Direct `spawn(...)` closure may move its captures out once.
    allow_capture_move: bool,
    scopes: Vec<HashMap<String, VarInfo>>,
    errors: Vec<Diagnostic>,
    ret_ty: Type,
    loop_depth: usize,
    /// Labels of enclosing loops, innermost last (`None` for an
    /// unlabeled loop). Reset at closure boundaries with
    /// `loop_depth`: `break outer;` inside a closure cannot reach
    /// a loop outside it.
    loop_labels: Vec<Option<String>>,
    /// Inside an `async fn` / async closure body: `await` allowed.
    /// Reset at every closure boundary to that closure's own effect.
    in_async: bool,
    /// Inside a `defer` block: return/break/continue/`?` rejected
    /// (they would skip or repeat the remaining defers).
    in_defer: usize,
    /// Free names used by defers registered in each enclosing block
    /// (one frame per `check_block`). Moving such a name before the
    /// scope exits is rejected: the defer runs after the move.
    defer_frames: Vec<HashSet<String>>,
    /// Chapter 14 annotations, recorded by the parser as synthetic
    /// `$meta$…` constants: deprecated key -> message, where a key
    /// is a function/const name or `Type$method`.
    deprecated: HashMap<String, String>,
    must_use: HashSet<String>,
    allow_deprecated: HashSet<String>,
    /// Checker key of the function/method body being checked
    /// (`name` or `Type$method`); `None` in const initializers.
    current_fn_key: Option<String>,
    /// The next expression checked is a statement whose value is
    /// discarded (for `@must_use`). Taken by the first `check_expr`
    /// call, so only a call in exactly that position counts.
    discard_stmt: bool,
}

impl Checker {
    pub fn new() -> Self {
        Self {
            fns: HashMap::new(),
            structs: HashMap::new(),
            enums: HashMap::new(),
            consts: HashMap::new(),
            aliases: HashMap::new(),
            methods: HashMap::new(),
            current_impl: None,
            generic_fns: HashMap::new(),
            struct_templates: HashMap::new(),
            enum_templates: HashMap::new(),
            traits: HashMap::new(),
            trait_impls: HashSet::new(),
            classes: HashMap::new(),
            class_order: Vec::new(),
            override_marks: HashSet::new(),
            final_marks: HashSet::new(),
            vis_marks: HashMap::new(),
            current_self_ty: None,
            closure_depth: 0,
            instantiations: Vec::new(),
            call_instantiations: HashMap::new(),
            assoc_instantiations: HashMap::new(),
            lambda_captures: HashMap::new(),
            current_type_params: Vec::new(),
            method_decls: HashMap::new(),
            alias_decls: HashMap::new(),
            alias_visiting: Vec::new(),
            reborrow: false,
            allow_capture_move: false,
            scopes: Vec::new(),
            errors: Vec::new(),
            ret_ty: Type::Unit,
            loop_depth: 0,
            loop_labels: Vec::new(),
            in_async: false,
            in_defer: 0,
            defer_frames: Vec::new(),
            deprecated: HashMap::new(),
            must_use: HashSet::new(),
            allow_deprecated: HashSet::new(),
            current_fn_key: None,
            discard_stmt: false,
        }
    }

    /// `@deprecated` enforcement: using a deprecated function,
    /// method or const is an error (E205) unless the use is inside
    /// the deprecated declaration itself or inside a function
    /// annotated `@allow(deprecated)`. There is no warning channel
    /// in Stage 0 diagnostics, so deprecation rejects rather than
    /// warns; that is the documented semantics.
    fn check_deprecated(&mut self, span: Span, key: &str, display: &str) {
        let Some(msg) = self.deprecated.get(key).cloned() else {
            return;
        };
        if self.current_fn_key.as_deref() == Some(key) {
            return;
        }
        if let Some(caller) = &self.current_fn_key {
            if self.allow_deprecated.contains(caller) {
                return;
            }
        }
        let suffix = if msg.is_empty() {
            String::new()
        } else {
            format!(": {msg}")
        };
        self.err(span, "E205", format!("use of deprecated {display}{suffix}"));
    }

    /// `@must_use` enforcement: a call whose result is discarded as
    /// a statement is an error (E205).
    fn check_must_use(&mut self, span: Span, key: &str, display: &str, discarded: bool) {
        if discarded && self.must_use.contains(key) {
            self.err(
                span,
                "E205",
                format!(
                    "unused result of {display}, which is annotated `@must_use`; assign it or use it in an expression"
                ),
            );
        }
    }

    // ---- inheritance: hierarchy queries (docs/INHERITANCE.md) ----

    /// `name` and its ancestors, nearest first. Cycle-safe: a
    /// cyclic hierarchy is diagnosed in `resolve_classes`, and
    /// queries during that diagnosis must still terminate.
    pub fn class_chain(&self, name: &str) -> Vec<String> {
        let mut out = Vec::new();
        let mut cur = Some(name.to_string());
        while let Some(c) = cur {
            if out.contains(&c) || !self.classes.contains_key(&c) {
                break;
            }
            cur = self.classes[&c].parent.clone();
            out.push(c);
        }
        out
    }

    /// Ancestors of `name`, nearest first (excluding `name`).
    pub fn class_ancestors(&self, name: &str) -> Vec<String> {
        self.class_chain(name).into_iter().skip(1).collect()
    }

    /// `sub` is `sup` or a (transitive) subclass of it. Both
    /// must be classes.
    pub fn is_subclass(&self, sub: &str, sup: &str) -> bool {
        self.classes.contains_key(sup) && self.class_chain(sub).iter().any(|c| c == sup)
    }

    /// Every class in the subtree rooted at `root` (including
    /// `root`), in declaration order. Whole-program compilation
    /// makes this closed world exact: every subclass that can
    /// exist at runtime is listed.
    pub fn class_subtree(&self, root: &str) -> Vec<String> {
        self.class_order
            .iter()
            .filter(|c| self.is_subclass(c, root))
            .cloned()
            .collect()
    }

    /// Least upper bound of two class types, if they share an
    /// ancestor class.
    fn class_lub(&self, a: &str, b: &str) -> Option<String> {
        if !self.classes.contains_key(a) || !self.classes.contains_key(b) {
            return None;
        }
        let b_chain = self.class_chain(b);
        self.class_chain(a)
            .into_iter()
            .find(|c| b_chain.contains(c))
    }

    /// Subtyping for upcasting: a class value/reference may be
    /// used where an ancestor class (or ancestor reference) is
    /// expected. Containers are invariant (`List<Dog>` is not a
    /// `List<Animal>`: pushing a `Cat` through the alias would
    /// corrupt the `List<Dog>`), and there is no implicit
    /// downcast.
    pub fn is_subtype(&self, sub: &Type, sup: &Type) -> bool {
        match (sub, sup) {
            (Type::Named(a), Type::Named(b)) => a == b || self.is_subclass(a, b),
            (Type::Ref(sub_mut, a), Type::Ref(sup_mut, b)) => {
                // &mut Dog -> &mut Animal and &Animal; &Dog -> &Animal.
                (!sup_mut || *sub_mut) && self.is_subtype(a, b)
            }
            _ => sub == sup,
        }
    }

    /// The method/property declared directly for `class` under
    /// `name`, if any.
    pub fn declared_method(&self, class: &str, name: &str) -> Option<ClassMethodInfo> {
        self.classes
            .get(class)?
            .declared_methods
            .iter()
            .find(|m| m.name == name)
            .cloned()
    }

    /// Nearest declaration of `name` starting at `owner` and
    /// walking up its class chain: (declaring class, info).
    /// Non-class owners only match their own declaration.
    pub fn lookup_declared_method(
        &self,
        owner: &str,
        name: &str,
    ) -> Option<(String, ClassMethodInfo)> {
        if self.classes.contains_key(owner) {
            for class in self.class_chain(owner) {
                if let Some(info) = self.declared_method(&class, name) {
                    return Some((class, info));
                }
            }
            None
        } else {
            None
        }
    }

    /// Method-table lookup walking the class chain:
    /// (declaring owner, fn key, has self). Falls back to the
    /// generic-template base owner (`Box<Int>` -> `impl Box`)
    /// exactly as before for non-class owners.
    /// Template/base name of a (possibly monomorphized) owner:
    /// `Box$String` -> `Box`, `$Store$State$String` ->
    /// `$Store$State`. Splitting on `$` is wrong for generated
    /// names that themselves contain `$` (actor state/message
    /// types), so go through the generic-instance registry.
    pub fn base_owner_name(owner: &str) -> String {
        match generic_instance(owner) {
            Some((base, _)) => base,
            None => owner.to_string(),
        }
    }

    pub fn lookup_method(&self, owner: &str, method: &str) -> Option<(String, String, bool)> {
        let mut candidates: Vec<String> = Vec::new();
        if self.classes.contains_key(owner) {
            candidates.extend(self.class_chain(owner));
        } else {
            candidates.push(owner.to_string());
            let base = Self::base_owner_name(owner);
            if base != owner {
                candidates.push(base);
            }
        }
        for candidate in candidates {
            if let Some((key, has_self)) =
                self.methods.get(&(candidate.clone(), method.to_string()))
            {
                return Some((candidate, key.clone(), *has_self));
            }
        }
        None
    }

    /// The field declared for `owner` or an ancestor:
    /// (declaring class, info).
    pub fn lookup_field(&self, owner: &str, field: &str) -> Option<(String, ClassFieldInfo)> {
        if !self.classes.contains_key(owner) {
            return None;
        }
        for class in self.class_chain(owner) {
            if let Some(info) = self.classes[&class]
                .own_fields
                .iter()
                .find(|f| f.name == field)
            {
                return Some((class, info.clone()));
            }
        }
        None
    }

    /// Visibility rule: `pub` everywhere; `private` only inside
    /// methods of the declaring class; `protected` inside
    /// methods of the declaring class or any subclass of it.
    /// There is no module/file privacy in YEV, so a free
    /// function is "outside" every class.
    pub fn can_access(&self, vis: Visibility, declaring: &str) -> bool {
        match vis {
            Visibility::Public => true,
            Visibility::Private => self.current_impl.as_deref() == Some(declaring),
            Visibility::Protected => match &self.current_impl {
                Some(current) => self.is_subclass(current, declaring),
                None => false,
            },
        }
    }

    fn check_visibility(&mut self, span: Span, vis: Visibility, declaring: &str, what: &str) {
        if !self.can_access(vis, declaring) {
            self.err(
                span,
                "E104",
                format!(
                    "{what} is {} in class `{declaring}` and cannot be accessed here",
                    vis.keyword()
                ),
            );
        }
    }

    /// Dynamic-dispatch targets for a virtual call through
    /// static class `static_owner`: for every concrete class in
    /// its subtree, the nearest concrete implementation of
    /// `method` at or above it. Returns (class id, declaring
    /// owner) pairs grouped by declaring owner. A private
    /// declaration is not a virtual slot (a same-named derived
    /// method is a separate method), and a `final` slot root
    /// has exactly one target, so callers can call directly.
    pub fn dispatch_targets(&self, static_owner: &str, method: &str) -> Vec<(Vec<i64>, String)> {
        let mut groups: Vec<(Vec<i64>, String)> = Vec::new();
        if !self.classes.contains_key(static_owner) || !self.classes[static_owner].in_hierarchy {
            return groups;
        }
        // A private slot is not virtual: a same-named method in
        // a subclass is a separate method and must never capture
        // calls through the declaring class.
        if let Some((_, slot)) = self.lookup_declared_method(static_owner, method) {
            if slot.vis == Visibility::Private {
                return groups;
            }
        }
        for class in self.class_subtree(static_owner) {
            let info = &self.classes[&class];
            if info.is_abstract || info.is_sealed {
                continue;
            }
            // Nearest concrete, non-private declaration at or
            // above `class`, not crossing above the slot root:
            // walk from `class` up to the root of the hierarchy;
            // the first declaration found wins, but a private
            // declaration in a subclass is a different method
            // and must not capture the slot, so skip private
            // declarations below the declaring chain of the
            // static owner... in practice private overrides are
            // rejected/narrowing is rejected, so a private
            // declaration here can only be an unrelated new
            // method in a subclass whose ancestor slot is
            // private too; skipping it is the correct rule.
            let mut target: Option<String> = None;
            for anc in self.class_chain(&class) {
                if let Some(decl) = self.declared_method(&anc, method) {
                    if decl.vis == Visibility::Private && anc != static_owner {
                        continue;
                    }
                    if !decl.is_abstract {
                        target = Some(anc);
                    }
                    break;
                }
            }
            if let Some(declaring) = target {
                match groups.iter_mut().find(|(_, d)| *d == declaring) {
                    Some((ids, _)) => ids.push(info.id),
                    None => groups.push((vec![info.id], declaring)),
                }
            }
        }
        groups
    }

    /// Whether calls to `method` through `static_owner` need
    /// runtime dispatch (more than one possible implementation
    /// in the closed world).
    pub fn needs_dispatch(&self, static_owner: &str, method: &str) -> bool {
        self.dispatch_targets(static_owner, method).len() > 1
    }

    fn err(&mut self, span: Span, code: &'static str, msg: impl Into<String>) {
        self.errors.push(Diagnostic::new(span, code, msg));
    }

    pub fn is_copy(&self, ty: &Type) -> bool {
        // Iterative with a visited set: recursive types (through
        // List, or rejected infinite-size types still being checked)
        // must not overflow the stack here.
        let mut work: Vec<Type> = vec![ty.clone()];
        let mut seen: HashSet<String> = HashSet::new();
        while let Some(t) = work.pop() {
            match t {
                Type::Bool
                | Type::Int
                | Type::Int8
                | Type::Int16
                | Type::Int32
                | Type::Byte
                | Type::UInt16
                | Type::UInt32
                | Type::UInt64
                | Type::Float
                | Type::Float32
                | Type::Char
                | Type::Unit
                | Type::Never
                | Type::Error => {}
                // Shared references copy; `&mut` moves (two live
                // `&mut` to one place must never exist).
                Type::Ref(false, _) => {}
                Type::Ref(true, _) => return false,
                Type::Option(inner) => work.push(*inner),
                Type::Result(a, b) => {
                    work.push(*a);
                    work.push(*b);
                }
                Type::Tuple(ts) => work.extend(ts),
                Type::Named(name) => {
                    if !seen.insert(name.clone()) {
                        continue;
                    }
                    // A Task handle is consumed by join(): not Copy,
                    // so a second join is a use-after-move.
                    if name.starts_with("Task$") {
                        return false;
                    }
                    // A Generator handle owns its producer task:
                    // not Copy, so `take`/`collect`/for-each move
                    // it and a second consumer is a use-after-move.
                    // (`next`/`close` borrow it mutably instead.)
                    if name.starts_with("Generator$") {
                        return false;
                    }
                    // A CancelToken is a shared, internally
                    // synchronized flag (backed by a channel that
                    // is only ever closed): copying it shares the
                    // same cancellation state, like Channel.
                    if name == "CancelToken" {
                        continue;
                    }
                    // A Channel handle is a shared, internally
                    // synchronized MPMC endpoint: copying it shares
                    // the same queue (that is its purpose), so it is
                    // Copy like a shared reference. The queue itself
                    // is never freed (conservative leak, no refcount),
                    // so a copy can never dangle.
                    if name.starts_with("Channel$") {
                        continue;
                    }
                    if let Some(info) = self.structs.get(&name) {
                        work.extend(info.fields.iter().map(|(_, t)| t.clone()));
                    } else if let Some(info) = self.enums.get(&name) {
                        for (_, ts) in &info.variants {
                            work.extend(ts.iter().cloned());
                        }
                    } else {
                        return false;
                    }
                }
                Type::Param(_) | Type::Fn(_, _, _) | Type::Str | Type::List(_) => return false,
            }
        }
        true
    }

    /// Does this type contain a reference anywhere (following named
    /// types)? References may only live as a direct variable/parameter
    /// type in YEV (no lifetimes), never stored inside another type
    /// or returned. A closure type may take references as parameters.
    pub fn contains_ref(&self, ty: &Type) -> bool {
        let mut work: Vec<Type> = vec![ty.clone()];
        let mut seen: HashSet<String> = HashSet::new();
        while let Some(t) = work.pop() {
            match t {
                Type::Ref(_, _) => return true,
                Type::Option(inner) | Type::List(inner) => work.push(*inner),
                Type::Result(a, b) => {
                    work.push(*a);
                    work.push(*b);
                }
                Type::Tuple(ts) => work.extend(ts),
                Type::Fn(_, _, ret) => work.push(*ret),
                Type::Named(name) => {
                    if !seen.insert(name.clone()) {
                        continue;
                    }
                    if let Some((_, args)) = generic_instance(&name) {
                        work.extend(args);
                    }
                    if let Some(info) = self.structs.get(&name) {
                        work.extend(info.fields.iter().map(|(_, t)| t.clone()));
                    } else if let Some(info) = self.enums.get(&name) {
                        for (_, ts) in &info.variants {
                            work.extend(ts.iter().cloned());
                        }
                    }
                }
                _ => {}
            }
        }
        false
    }

    /// Reject references stored inside a type. `allow_top` permits a
    /// direct `&T`/`&mut T` (variable/parameter), whose inner type
    /// must still not contain references.
    fn check_type_refs(&mut self, span: Span, ty: &Type, allow_top: bool, what: &str) {
        let bad = match ty {
            Type::Ref(_, inner) if allow_top => self.contains_ref(inner),
            _ => self.contains_ref(ty),
        };
        if bad {
            self.err(
                span,
                "E203",
                format!(
                    "references cannot be stored inside {what}; borrows do not escape their scope"
                ),
            );
        }
    }

    /// Owner name used for method dispatch / trait impl lookup.
    pub fn type_owner_name(ty: &Type) -> Option<String> {
        match ty {
            Type::Named(n) => Some(Self::base_owner_name(n)),
            Type::Str => Some("String".into()),
            Type::Int => Some("Int".into()),
            Type::Int8 => Some("Int8".into()),
            Type::Int16 => Some("Int16".into()),
            Type::Int32 => Some("Int32".into()),
            Type::Byte => Some("Byte".into()),
            Type::UInt16 => Some("UInt16".into()),
            Type::UInt32 => Some("UInt32".into()),
            Type::UInt64 => Some("UInt64".into()),
            Type::Float => Some("Float".into()),
            Type::Float32 => Some("Float32".into()),
            Type::Char => Some("Char".into()),
            Type::Bool => Some("Bool".into()),
            Type::List(_) => Some("List".into()),
            Type::Option(_) => Some("Option".into()),
            Type::Result(_, _) => Some("Result".into()),
            Type::Tuple(_) => Some("Tuple".into()),
            Type::Fn(_, _, _) => Some("Fn".into()),
            Type::Unit => Some("Unit".into()),
            _ => None,
        }
    }

    /// Type-parameter substitution for methods/properties on the
    /// builtin generic owners (`impl List`, `impl Option`,
    /// `impl Result`), whose concrete owner name carries no
    /// encoded type arguments.
    pub fn builtin_owner_subst(ty: &Type) -> HashMap<String, Type> {
        let mut subst = HashMap::new();
        match ty.deref() {
            Type::List(elem) | Type::Option(elem) => {
                subst.insert("T".to_string(), *elem);
            }
            Type::Result(ok, err) => {
                subst.insert("T".to_string(), *ok);
                subst.insert("E".to_string(), *err);
            }
            _ => {}
        }
        subst
    }

    fn variants_of(&self, ty: &Type) -> Option<Vec<(String, Vec<Type>)>> {
        match ty {
            Type::Option(t) => Some(vec![
                ("Some".into(), vec![(**t).clone()]),
                ("None".into(), vec![]),
            ]),
            Type::Result(a, b) => Some(vec![
                ("Ok".into(), vec![(**a).clone()]),
                ("Err".into(), vec![(**b).clone()]),
            ]),
            Type::Named(name) => self.enums.get(name).map(|e| e.variants.clone()),
            _ => None,
        }
    }

    fn resolve_type(&mut self, te: &TypeExpr) -> Type {
        match te {
            TypeExpr::Named(name, span) => self.resolve_named(name, *span),
            TypeExpr::Option(inner, _) => Type::Option(Box::new(self.resolve_type(inner))),
            TypeExpr::Result(a, b, _) => Type::Result(
                Box::new(self.resolve_type(a)),
                Box::new(self.resolve_type(b)),
            ),
            TypeExpr::List(inner, _) => Type::List(Box::new(self.resolve_type(inner))),
            TypeExpr::Ref(m, inner, _) => Type::Ref(*m, Box::new(self.resolve_type(inner))),
            TypeExpr::Tuple(ts, _) => {
                Type::Tuple(ts.iter().map(|t| self.resolve_type(t)).collect())
            }
            TypeExpr::Generic(name, args, span) if name == "$async_fn" => {
                // `async fn(A) -> R` (parser encoding, see ast.rs).
                match args.first() {
                    Some(TypeExpr::Fn(params, ret, _)) => {
                        let param_tys: Vec<Type> =
                            params.iter().map(|t| self.resolve_type(t)).collect();
                        for pty in &param_tys {
                            if self.contains_ref(pty) {
                                self.err(
                                    *span,
                                    "E203",
                                    format!(
                                        "`async fn` type cannot take borrowed parameter {}; arguments move to the spawned thread",
                                        pty.display()
                                    ),
                                );
                            }
                        }
                        Type::Fn(true, param_tys, Box::new(self.resolve_type(ret)))
                    }
                    _ => Type::Error,
                }
            }
            TypeExpr::Generic(name, args, span) => {
                let arg_tys: Vec<Type> = args.iter().map(|a| self.resolve_type(a)).collect();
                self.instantiate_named(name, &arg_tys, *span)
            }
            TypeExpr::Fn(params, ret, _) => Type::Fn(
                false,
                params.iter().map(|t| self.resolve_type(t)).collect(),
                Box::new(self.resolve_type(ret)),
            ),
        }
    }

    fn resolve_alias(&mut self, name: &str, span: Span) -> Type {
        if let Some(t) = self.aliases.get(name).cloned() {
            return t;
        }
        let Some(decl) = self.alias_decls.get(name).cloned() else {
            self.err(span, "E101", format!("unknown type `{name}`"));
            return Type::Error;
        };
        if self.alias_visiting.iter().any(|n| n == name) {
            self.err(
                decl.span,
                "E102",
                format!("cyclic type alias involving `{name}`"),
            );
            self.aliases.insert(name.to_string(), Type::Error);
            return Type::Error;
        }
        self.alias_visiting.push(name.to_string());
        let saved_params = std::mem::take(&mut self.current_type_params);
        let saved_impl = self.current_impl.take();
        let ty = self.resolve_type(&decl.ty);
        self.current_type_params = saved_params;
        self.current_impl = saved_impl;
        self.alias_visiting.retain(|n| n != name);
        self.aliases.insert(name.to_string(), ty.clone());
        ty
    }

    fn resolve_named(&mut self, name: &str, span: Span) -> Type {
        match name {
            "Bool" | "Int" | "Int64" | "Int8" | "Int16" | "Int32" | "Byte" | "UInt8" | "UInt16"
            | "UInt32" | "UInt64" | "Float" | "Float64" | "Float32" | "Char" | "String"
            | "Unit" => Type::from_name(name).expect("builtin scalar"),
            "CancelToken" => self.cancel_token_type(),
            "Generator" => {
                self.err(
                    span,
                    "E102",
                    "`Generator` needs a type argument, e.g. `Generator<Int>`",
                );
                Type::Error
            }
            "Self" => match self.current_impl.clone() {
                Some(owner) if owner == "Self" => Type::Param("Self".to_string()),
                Some(owner) => {
                    if owner == "CancelToken" {
                        self.cancel_token_type()
                    } else if owner == "Channel" || owner == "Task" || owner == "Generator" {
                        // `Self` inside `impl Channel` is `Channel<T>`.
                        self.instantiate_named(&owner, &[Type::Param("T".to_string())], span)
                    } else if owner == "List" {
                        Type::List(Box::new(Type::Param("T".to_string())))
                    } else if owner == "Option" {
                        Type::Option(Box::new(Type::Param("T".to_string())))
                    } else if owner == "Result" {
                        Type::Result(
                            Box::new(Type::Param("T".to_string())),
                            Box::new(Type::Param("E".to_string())),
                        )
                    } else if let Some(tpl) = self.struct_templates.get(&owner).cloned() {
                        let args: Vec<Type> = tpl
                            .type_params
                            .iter()
                            .map(|n| Type::Param(n.clone()))
                            .collect();
                        self.instantiate_named(&owner, &args, span)
                    } else if let Some(tpl) = self.enum_templates.get(&owner).cloned() {
                        let args: Vec<Type> = tpl
                            .type_params
                            .iter()
                            .map(|n| Type::Param(n.clone()))
                            .collect();
                        self.instantiate_named(&owner, &args, span)
                    } else {
                        self.resolve_named(&owner, span)
                    }
                }
                None => {
                    self.err(
                        span,
                        "E101",
                        "`Self` is only valid inside an `impl` or `trait` block",
                    );
                    Type::Error
                }
            },
            _ if self.current_type_params.iter().any(|(n, _)| n == name) => {
                Type::Param(name.to_string())
            }
            _ => {
                if self.alias_decls.contains_key(name) || self.aliases.contains_key(name) {
                    self.resolve_alias(name, span)
                } else if self.structs.contains_key(name) || self.enums.contains_key(name) {
                    Type::Named(name.to_string())
                } else if self.struct_templates.contains_key(name)
                    || self.enum_templates.contains_key(name)
                {
                    self.err(
                        span,
                        "E102",
                        format!("generic type `{name}` needs type arguments, e.g. `{name}<Int>`"),
                    );
                    Type::Error
                } else {
                    self.err(span, "E101", format!("unknown type `{name}`"));
                    Type::Error
                }
            }
        }
    }

    /// The `Channel<T>` type for element type `elem`, registering the
    /// generic instance. The value is a direct pointer to the runtime
    /// queue state; the (empty) struct entry only marks the name as a
    /// known named type, so no field is user-visible.
    pub fn channel_type(&mut self, elem: &Type) -> Type {
        let encoded = format!("Channel${}", type_code(elem));
        register_generic_instance(&encoded, "Channel", std::slice::from_ref(elem));
        self.structs
            .entry(encoded.clone())
            .or_insert(StructInfo { fields: Vec::new() });
        Type::Named(encoded)
    }

    /// Element type of a `Channel<T>` named type, if it is one.
    pub fn channel_elem(name: &str) -> Option<Type> {
        if !name.starts_with("Channel$") {
            return None;
        }
        match generic_instance(name) {
            Some((base, tys)) if base == "Channel" && tys.len() == 1 => Some(tys[0].clone()),
            _ => None,
        }
    }

    /// The `Task<T>` type for result type `inner`.
    pub fn task_type(&mut self, inner: &Type) -> Type {
        let ty = task_type_of(inner);
        if let Type::Named(encoded) = &ty {
            self.structs.entry(encoded.clone()).or_insert(StructInfo {
                fields: vec![("handle".to_string(), Type::Int)],
            });
        }
        ty
    }

    /// Result type of a `Task<T>` named type, if it is one.
    pub fn task_elem(name: &str) -> Option<Type> {
        if !name.starts_with("Task$") {
            return None;
        }
        match generic_instance(name) {
            Some((base, tys)) if base == "Task" && tys.len() == 1 => Some(tys[0].clone()),
            _ => None,
        }
    }

    /// The `Generator<T>` type for element type `elem`. The value
    /// is a heap box with three hidden slots: the producer's
    /// `Channel<T>` (capacity 1), the producer `Task<Unit>`, and a
    /// closed/joined flag. The `$`-field names cannot be written
    /// in user code, so the layout is not user-visible.
    pub fn generator_type(&mut self, elem: &Type) -> Type {
        let ty = generator_type_of(elem);
        if let Type::Named(encoded) = &ty {
            let channel = self.channel_type(elem);
            let task = self.task_type(&Type::Unit);
            self.structs.entry(encoded.clone()).or_insert(StructInfo {
                fields: vec![
                    ("$channel".to_string(), channel),
                    ("$task".to_string(), task),
                    ("$closed".to_string(), Type::Int),
                ],
            });
        }
        ty
    }

    /// Element type of a `Generator<T>` named type, if it is one.
    pub fn generator_elem(name: &str) -> Option<Type> {
        if !name.starts_with("Generator$") {
            return None;
        }
        match generic_instance(name) {
            Some((base, tys)) if base == "Generator" && tys.len() == 1 => Some(tys[0].clone()),
            _ => None,
        }
    }

    /// The `CancelToken` type: a shared cooperative-cancellation
    /// flag. The value is a direct pointer to a runtime channel
    /// that is only ever closed (`cancel` closes it,
    /// `is_cancelled` reads the closed flag); the empty struct
    /// entry only marks the name as a known named type.
    pub fn cancel_token_type(&mut self) -> Type {
        self.structs
            .entry("CancelToken".to_string())
            .or_insert(StructInfo { fields: Vec::new() });
        Type::Named("CancelToken".to_string())
    }

    /// What a call to a function with this signature evaluates to:
    /// `Task<ret>` for async, `ret` otherwise.
    pub fn call_result(&mut self, sig: &FnSig) -> Type {
        if sig.is_async {
            let ret = sig.ret.clone();
            self.task_type(&ret)
        } else {
            sig.ret.clone()
        }
    }

    /// Call result for a closure/function *value* type.
    pub fn fn_call_result(&mut self, is_async: bool, ret: &Type) -> Type {
        if is_async {
            self.task_type(ret)
        } else {
            ret.clone()
        }
    }

    /// Async arguments move to the spawned thread and the task may
    /// outlive the caller, so borrowed parameters (including
    /// `&self`/`&mut self` receivers) are rejected.
    fn check_async_params(&mut self, span: Span, what: &str, params: &[Type]) {
        for pty in params {
            if self.contains_ref(pty) {
                self.err(
                    span,
                    "E203",
                    format!(
                        "`async {what}` cannot take borrowed parameter {}; arguments move to the spawned thread and the task may outlive the caller",
                        pty.display()
                    ),
                );
            }
        }
    }

    /// Is `name` read by a defer registered in an enclosing block?
    fn defer_uses(&self, name: &str) -> bool {
        self.defer_frames.iter().any(|f| f.contains(name))
    }

    /// A channel carries owned values between threads: the element
    /// type must not contain a reference (a borrow cannot be sent to
    /// another thread) and must be a real value type.
    fn check_channel_elem(&mut self, span: Span, elem: &Type) {
        if self.contains_ref(elem) {
            self.err(
                span,
                "E203",
                format!(
                    "`Channel<{}>` cannot carry a borrowed value; channels send owned values between threads",
                    elem.display()
                ),
            );
        }
        if *elem == Type::Never {
            self.err(
                span,
                "E102",
                "`Channel<Never>` is not a usable channel type",
            );
        }
    }

    pub fn instantiate_named(&mut self, name: &str, arg_tys: &[Type], span: Span) -> Type {
        if name == "Channel" {
            if arg_tys.len() != 1 {
                self.err(
                    span,
                    "E102",
                    format!("`Channel` takes 1 type argument, found {}", arg_tys.len()),
                );
                return Type::Error;
            }
            self.check_channel_elem(span, &arg_tys[0]);
            return self.channel_type(&arg_tys[0]);
        }
        if name == "Task" && arg_tys.len() == 1 {
            let encoded = format!("Task${}", type_code(&arg_tys[0]));
            register_generic_instance(&encoded, name, arg_tys);
            self.structs.entry(encoded.clone()).or_insert(StructInfo {
                fields: vec![("handle".to_string(), Type::Int)],
            });
            return Type::Named(encoded);
        }
        if name == "Generator" {
            if arg_tys.len() != 1 {
                self.err(
                    span,
                    "E102",
                    format!("`Generator` takes 1 type argument, found {}", arg_tys.len()),
                );
                return Type::Error;
            }
            // Yielded values travel through the producer channel,
            // so the element rules are the channel rules.
            if self.contains_ref(&arg_tys[0]) {
                self.err(
                    span,
                    "E203",
                    format!(
                        "`Generator<{}>` cannot yield a borrowed value; yielded values move from the producer thread to the consumer",
                        arg_tys[0].display()
                    ),
                );
            }
            if arg_tys[0] == Type::Never {
                self.err(
                    span,
                    "E102",
                    "`Generator<Never>` is not a usable generator type",
                );
            }
            return self.generator_type(&arg_tys[0]);
        }
        if name == "CancelToken" {
            self.err(
                span,
                "E102",
                format!(
                    "`CancelToken` takes no type arguments, found {}",
                    arg_tys.len()
                ),
            );
            return Type::Error;
        }
        let encoded = format!(
            "{}${}",
            name,
            arg_tys.iter().map(type_code).collect::<Vec<_>>().join("$")
        );
        register_generic_instance(&encoded, name, arg_tys);
        if self.structs.contains_key(&encoded) || self.enums.contains_key(&encoded) {
            return Type::Named(encoded);
        }
        if let Some(tpl) = self.struct_templates.get(name).cloned() {
            if tpl.type_params.len() != arg_tys.len() {
                self.err(
                    span,
                    "E102",
                    format!(
                        "`{name}` takes {} type argument(s), found {}",
                        tpl.type_params.len(),
                        arg_tys.len()
                    ),
                );
                return Type::Error;
            }
            let subst: HashMap<String, Type> = tpl
                .type_params
                .iter()
                .cloned()
                .zip(arg_tys.iter().cloned())
                .collect();
            let saved = std::mem::replace(
                &mut self.current_type_params,
                tpl.type_params.iter().map(|n| (n.clone(), None)).collect(),
            );
            // Placeholder first: a self-referential instantiation
            // (Box<T> { value: Box<T> }) must terminate here and be
            // rejected by the infinite-size check, not recurse forever.
            self.structs
                .insert(encoded.clone(), StructInfo { fields: Vec::new() });
            let fields = tpl
                .fields
                .iter()
                .map(|(n, t, _)| (n.clone(), subst_type(&self.resolve_type(t), &subst)))
                .collect();
            self.current_type_params = saved;
            self.structs.insert(encoded.clone(), StructInfo { fields });
            return Type::Named(encoded);
        }
        if let Some(tpl) = self.enum_templates.get(name).cloned() {
            if tpl.type_params.len() != arg_tys.len() {
                self.err(
                    span,
                    "E102",
                    format!(
                        "`{name}` takes {} type argument(s), found {}",
                        tpl.type_params.len(),
                        arg_tys.len()
                    ),
                );
                return Type::Error;
            }
            let subst: HashMap<String, Type> = tpl
                .type_params
                .iter()
                .cloned()
                .zip(arg_tys.iter().cloned())
                .collect();
            let saved = std::mem::replace(
                &mut self.current_type_params,
                tpl.type_params.iter().map(|n| (n.clone(), None)).collect(),
            );
            self.enums.insert(
                encoded.clone(),
                EnumInfo {
                    variants: Vec::new(),
                },
            );
            let variants = tpl
                .variants
                .iter()
                .map(|(n, ts, _)| {
                    (
                        n.clone(),
                        ts.iter()
                            .map(|t| subst_type(&self.resolve_type(t), &subst))
                            .collect(),
                    )
                })
                .collect();
            self.current_type_params = saved;
            self.enums.insert(encoded.clone(), EnumInfo { variants });
            return Type::Named(encoded);
        }
        self.err(span, "E101", format!("unknown generic type `{name}`"));
        Type::Error
    }

    /// Materialize every generic instantiation inside `ty`
    /// (struct/enum entries for encoded names like
    /// `$Store$State$String`). Substitution re-encodes names
    /// without creating those entries, so a type that only ever
    /// appears as a substituted signature type — an actor's
    /// final state, say — would otherwise have no fields.
    fn materialize_type(&mut self, ty: &Type, span: Span) {
        match ty {
            Type::Option(t) | Type::List(t) | Type::Ref(_, t) => self.materialize_type(t, span),
            Type::Result(a, b) => {
                self.materialize_type(a, span);
                self.materialize_type(b, span);
            }
            Type::Tuple(ts) => {
                for t in ts {
                    self.materialize_type(t, span);
                }
            }
            Type::Fn(_, params, ret) => {
                for t in params {
                    self.materialize_type(t, span);
                }
                self.materialize_type(ret, span);
            }
            Type::Named(n) => {
                if let Some((base, args)) = generic_instance(n) {
                    for a in &args {
                        self.materialize_type(a, span);
                    }
                    if !args.iter().any(type_contains_param) {
                        self.instantiate_named(&base, &args, span);
                    }
                }
            }
            _ => {}
        }
    }

    pub fn unify(pattern: &Type, actual: &Type, subst: &mut HashMap<String, Type>) -> bool {
        match (pattern, actual) {
            (Type::Param(n), t) => match subst.get(n) {
                Some(existing) => existing == t,
                None => {
                    subst.insert(n.clone(), t.clone());
                    true
                }
            },
            (Type::Option(a), Type::Option(b)) => Self::unify(a, b, subst),
            (Type::List(a), Type::List(b)) => Self::unify(a, b, subst),
            (Type::Result(a1, a2), Type::Result(b1, b2)) => {
                Self::unify(a1, b1, subst) && Self::unify(a2, b2, subst)
            }
            (Type::Tuple(a), Type::Tuple(b)) if a.len() == b.len() => a
                .iter()
                .zip(b.iter())
                .all(|(x, y)| Self::unify(x, y, subst)),
            (Type::Ref(_, a), Type::Ref(_, b)) => Self::unify(a, b, subst),
            (Type::Fn(aa, pa, ra), Type::Fn(ab, pb, rb)) if aa == ab && pa.len() == pb.len() => {
                pa.iter()
                    .zip(pb.iter())
                    .all(|(x, y)| Self::unify(x, y, subst))
                    && Self::unify(ra, rb, subst)
            }
            (Type::Named(a), Type::Named(b)) => match (generic_instance(a), generic_instance(b)) {
                (Some((base_a, args_a)), Some((base_b, args_b)))
                    if base_a == base_b && args_a.len() == args_b.len() =>
                {
                    args_a
                        .iter()
                        .zip(args_b.iter())
                        .all(|(x, y)| Self::unify(x, y, subst))
                }
                _ => a == b,
            },
            (a, b) => a == b,
        }
    }

    fn resolve_type_clone(&self, te: &TypeExpr) -> Option<Type> {
        self.resolve_type_clone_params(te, &[])
    }

    fn resolve_type_clone_params(&self, te: &TypeExpr, extra_params: &[String]) -> Option<Type> {
        match te {
            TypeExpr::Named(name, _) => match name.as_str() {
                "Bool" | "Int" | "Int64" | "Int8" | "Int16" | "Int32" | "Byte" | "UInt8"
                | "UInt16" | "UInt32" | "UInt64" | "Float" | "Float64" | "Float32" | "Char"
                | "String" | "Unit" => Type::from_name(name),
                "CancelToken" => Some(Type::Named("CancelToken".to_string())),
                "Self" => self.current_impl.as_ref().and_then(|owner| {
                    if owner == "Self" {
                        Some(Type::Param("Self".into()))
                    } else if self.structs.contains_key(owner) || self.enums.contains_key(owner) {
                        Some(Type::Named(owner.clone()))
                    } else {
                        None
                    }
                }),
                _ if extra_params.iter().any(|n| n == name)
                    || self.current_type_params.iter().any(|(n, _)| n == name) =>
                {
                    Some(Type::Param(name.clone()))
                }
                _ => self.aliases.get(name).cloned().or_else(|| {
                    if self.structs.contains_key(name) || self.enums.contains_key(name) {
                        Some(Type::Named(name.clone()))
                    } else {
                        None
                    }
                }),
            },
            TypeExpr::Option(t, _) => Some(Type::Option(Box::new(
                self.resolve_type_clone_params(t, extra_params)?,
            ))),
            TypeExpr::Result(a, b, _) => Some(Type::Result(
                Box::new(self.resolve_type_clone_params(a, extra_params)?),
                Box::new(self.resolve_type_clone_params(b, extra_params)?),
            )),
            TypeExpr::List(t, _) => Some(Type::List(Box::new(
                self.resolve_type_clone_params(t, extra_params)?,
            ))),
            TypeExpr::Ref(m, t, _) => Some(Type::Ref(
                *m,
                Box::new(self.resolve_type_clone_params(t, extra_params)?),
            )),
            TypeExpr::Tuple(ts, _) => {
                let mut out = Vec::new();
                for t in ts {
                    out.push(self.resolve_type_clone_params(t, extra_params)?);
                }
                Some(Type::Tuple(out))
            }
            TypeExpr::Fn(params, ret, _) => {
                let mut ps = Vec::new();
                for t in params {
                    ps.push(self.resolve_type_clone_params(t, extra_params)?);
                }
                Some(Type::Fn(
                    false,
                    ps,
                    Box::new(self.resolve_type_clone_params(ret, extra_params)?),
                ))
            }
            TypeExpr::Generic(name, args, _) if name == "$async_fn" => match args.first()? {
                TypeExpr::Fn(params, ret, _) => {
                    let mut ps = Vec::new();
                    for t in params {
                        ps.push(self.resolve_type_clone_params(t, extra_params)?);
                    }
                    Some(Type::Fn(
                        true,
                        ps,
                        Box::new(self.resolve_type_clone_params(ret, extra_params)?),
                    ))
                }
                _ => None,
            },
            TypeExpr::Generic(name, args, _) => {
                let mut arg_tys = Vec::new();
                for a in args {
                    arg_tys.push(self.resolve_type_clone_params(a, extra_params)?);
                }
                if (name == "Task" || name == "Channel" || name == "Generator")
                    && arg_tys.len() == 1
                {
                    let encoded = format!("{}${}", name, type_code(&arg_tys[0]));
                    register_generic_instance(&encoded, name, &arg_tys);
                    return Some(Type::Named(encoded));
                }
                if !self.struct_templates.contains_key(name)
                    && !self.enum_templates.contains_key(name)
                {
                    return None;
                }
                let encoded = format!(
                    "{}${}",
                    name,
                    arg_tys.iter().map(type_code).collect::<Vec<_>>().join("$")
                );
                register_generic_instance(&encoded, name, &arg_tys);
                Some(Type::Named(encoded))
            }
        }
    }

    fn guess_block_type(&self, b: &Block) -> Option<Type> {
        match &b.tail {
            Some(tail) => self.guess_type(tail),
            None => Some(Type::Unit),
        }
    }

    /// Best-effort type of an expression without checking it (no moves,
    /// no diagnostics). Used only to infer generic type arguments;
    /// the real check still runs afterwards.
    fn guess_type(&self, e: &Expr) -> Option<Type> {
        match &e.kind {
            ExprKind::Int(_) => Some(Type::Int),
            ExprKind::Float(_) => Some(Type::Float),
            ExprKind::Num(v) => Some(num_value_type(*v)),
            ExprKind::Str(_) => Some(Type::Str),
            ExprKind::Bool(_) => Some(Type::Bool),
            ExprKind::Name(n) => self
                .lookup(n)
                .map(|v| v.ty)
                .or_else(|| self.consts.get(n).cloned())
                .or_else(|| {
                    self.fns
                        .get(n)
                        .map(|s| Type::Fn(s.is_async, s.params.clone(), Box::new(s.ret.clone())))
                }),
            ExprKind::ListLit(items) => items
                .first()
                .and_then(|i| self.guess_type(i))
                .map(|t| Type::List(Box::new(t))),
            ExprKind::TupleLit(items) => {
                let mut ts = Vec::new();
                for i in items {
                    ts.push(self.guess_type(i)?);
                }
                Some(Type::Tuple(ts))
            }
            ExprKind::StructLit(name, fields) => {
                if self.structs.contains_key(name) {
                    return Some(Type::Named(name.clone()));
                }
                let tpl = self.struct_templates.get(name)?;
                // Infer type arguments from field guesses. Patterns are
                // resolved with the template parameters in scope; this
                // is read-only apart from generic-instance registration
                // inside resolve, so do it on a scratch parameter list
                // via resolve_type_clone_params.
                let mut subst: HashMap<String, Type> = HashMap::new();
                for (fname, value, _) in fields {
                    if let Some((_, fty, _)) = tpl.fields.iter().find(|(n, _, _)| n == fname) {
                        if let Some(pattern) = self.resolve_type_clone_params(fty, &tpl.type_params)
                        {
                            if let Some(actual) = self.guess_type(value) {
                                Self::unify(&pattern, &actual, &mut subst);
                            }
                        }
                    }
                }
                let arg_tys: Vec<Type> = tpl
                    .type_params
                    .iter()
                    .map(|n| subst.get(n).cloned())
                    .collect::<Option<Vec<_>>>()?;
                let encoded = format!(
                    "{}${}",
                    name,
                    arg_tys.iter().map(type_code).collect::<Vec<_>>().join("$")
                );
                register_generic_instance(&encoded, name, &arg_tys);
                Some(Type::Named(encoded))
            }
            ExprKind::Unary(op, inner) => match op {
                UnOp::Ref => self
                    .guess_type(inner)
                    .map(|t| Type::Ref(false, Box::new(t.deref()))),
                UnOp::RefMut => self
                    .guess_type(inner)
                    .map(|t| Type::Ref(true, Box::new(t.deref()))),
                UnOp::Neg => self.guess_type(inner).map(|t| t.deref()),
                UnOp::Not => Some(Type::Bool),
                UnOp::BitNot => self.guess_type(inner).map(|t| t.deref()),
            },
            ExprKind::Binary(op, lhs, rhs) => match op {
                BinOp::And
                | BinOp::Or
                | BinOp::Eq
                | BinOp::NotEq
                | BinOp::Lt
                | BinOp::Le
                | BinOp::Gt
                | BinOp::Ge => Some(Type::Bool),
                BinOp::Add => {
                    let lt = self.guess_type(lhs)?.deref();
                    if lt == Type::Str {
                        Some(Type::Str)
                    } else {
                        Some(lt)
                    }
                }
                _ => self.guess_type(lhs).map(|t| t.deref()).or_else(|| {
                    let _ = rhs;
                    None
                }),
            },
            ExprKind::If(_, then, els) => self
                .guess_block_type(then)
                .filter(|t| *t != Type::Never)
                .or_else(|| self.guess_block_type(els)),
            ExprKind::Match(_, arms) => arms.iter().find_map(|arm| match &arm.body {
                ArmBody::Expr(e) => self.guess_type(e).filter(|t| *t != Type::Never),
                ArmBody::Block(b) => self.guess_block_type(b).filter(|t| *t != Type::Never),
            }),
            ExprKind::Block(b) => self.guess_block_type(b),
            ExprKind::Try(inner) => match self.guess_type(inner)? {
                Type::Option(t) => Some(*t),
                Type::Result(t, _) => Some(*t),
                _ => None,
            },
            ExprKind::Await(inner) => match self.guess_type(inner)? {
                Type::Named(name) => Self::task_elem(&name).or(Some(Type::Named(name))),
                other => Some(other),
            },
            ExprKind::Defer(_) | ExprKind::Select(_) | ExprKind::Guard { .. } => Some(Type::Unit),
            ExprKind::Yield(_) => Some(Type::Unit),
            // Source-preserving-parse nodes; a normal parse
            // expands these away before checking.
            ExprKind::YieldFrom(_) | ExprKind::MacroCall(..) | ExprKind::NamedArg(..) => None,
            ExprKind::Field(base, field) => {
                let bt = self.guess_type(base)?.deref();
                match &bt {
                    Type::Tuple(ts) => field.parse::<usize>().ok().and_then(|i| ts.get(i).cloned()),
                    _ => self.readable_field_type(&bt, field),
                }
            }
            ExprKind::Index(base, _) => match self.guess_type(base)?.deref() {
                Type::List(elem) => Some(*elem),
                _ => None,
            },
            ExprKind::Qualified(parts) => self.guess_qualified(parts, &[]),
            ExprKind::GenericCall(name, type_args, args) => {
                if name == "is_a" {
                    return Some(Type::Bool);
                }
                if name == "downcast" && type_args.len() == 1 {
                    let target = self.resolve_type_clone(&type_args[0])?;
                    let source = self.guess_type(args.first()?)?.deref();
                    return Some(Type::Result(Box::new(target), Box::new(source)));
                }
                if name == "channel" && type_args.len() == 1 {
                    let elem = self.resolve_type_clone(&type_args[0])?;
                    let encoded = format!("Channel${}", type_code(&elem));
                    register_generic_instance(&encoded, "Channel", &[elem]);
                    return Some(Type::Named(encoded));
                }
                let sig = self.fns.get(name)?;
                let tpl = self.generic_fns.get(name)?;
                let mut subst: HashMap<String, Type> = HashMap::new();
                for ((pname, _), targ) in tpl.type_params.iter().zip(type_args.iter()) {
                    subst.insert(pname.clone(), self.resolve_type_clone(targ)?);
                }
                let ret = subst_type(&sig.ret, &subst);
                Some(if sig.is_async {
                    task_type_of(&ret)
                } else {
                    ret
                })
            }
            ExprKind::Lambda { params, ret, body }
            | ExprKind::AsyncLambda { params, ret, body } => {
                let is_async = matches!(e.kind, ExprKind::AsyncLambda { .. });
                let mut param_tys = Vec::new();
                for (_, pty, _) in params {
                    param_tys.push(self.resolve_type_clone(pty.as_ref()?)?);
                }
                let ret_ty = match ret {
                    Some(t) => self.resolve_type_clone(t)?,
                    None => self.guess_type(body)?,
                };
                Some(Type::Fn(is_async, param_tys, Box::new(ret_ty)))
            }
            ExprKind::Call(callee, args) => match &callee.kind {
                ExprKind::Qualified(parts) => self.guess_qualified(parts, args),
                ExprKind::Field(base, method) => {
                    let bt = self.guess_type(base)?.deref();
                    self.guess_method_type(&bt, method, args)
                }
                ExprKind::Name(name) => {
                    if let Some(v) = self.lookup(name) {
                        if let Type::Fn(is_async, _, ret) = v.ty {
                            return Some(if is_async { task_type_of(&ret) } else { *ret });
                        }
                    }
                    if self.generic_fns.contains_key(name) {
                        let sig = self.fns.get(name)?.clone();
                        let tpl = self.generic_fns.get(name)?.clone();
                        let mut subst: HashMap<String, Type> = HashMap::new();
                        for (arg, pty) in args.iter().zip(sig.params.iter()) {
                            if let Some(actual) = self.guess_type(arg) {
                                Self::unify(pty, &actual, &mut subst);
                            }
                        }
                        if tpl.type_params.iter().any(|(n, _)| !subst.contains_key(n)) {
                            return None;
                        }
                        let ret = subst_type(&sig.ret, &subst);
                        return Some(if sig.is_async {
                            task_type_of(&ret)
                        } else {
                            ret
                        });
                    }
                    match name.as_str() {
                        "to_string" | "input" | "arg" | "char_string" | "byte_string"
                        | "tcp_recv" | "os_random" | "class_name" | "udp_recv"
                        | "udp_recv_from" | "udp_peer_host" | "net_resolve" | "net_parse_ip"
                        | "net_error_string" | "net_hostname" | "tcp_peer_host"
                        | "tcp_local_host" | "tcp_recv_n" | "udp_local_host" | "udp_peek"
                        | "net_idna_to_ascii" | "net_search_domains" | "udp_recv_trunc"
                        | "udp_recv_batch" | "tcp_info" => Some(Type::Str),
                        "print" | "println" | "eprint" | "eprintln" | "sleep_ms" => {
                            Some(Type::Unit)
                        }
                        "panic" | "exit" => Some(Type::Never),
                        "read_file" => Some(Type::Result(Box::new(Type::Str), Box::new(Type::Str))),
                        "list_dir" => Some(Type::Result(
                            Box::new(Type::List(Box::new(Type::Str))),
                            Box::new(Type::Str),
                        )),
                        "write_file"
                        | "append_file"
                        | "file_exists"
                        | "remove_file"
                        | "tcp_send"
                        | "tcp_close"
                        | "udp_connect"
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
                        | "net_cancel_signal"
                        | "sock_set_nonblocking"
                        | "sock_set_read_deadline"
                        | "sock_set_write_deadline"
                        | "udp_shutdown"
                        | "udp_send_parts"
                        | "sock_set_reuseport"
                        | "sock_set_v6only"
                        | "sock_set_linger"
                        | "tcp_set_quickack"
                        | "tcp_set_cork"
                        | "udp_join_multicast_if"
                        | "udp_leave_multicast_if"
                        | "udp_join_source_multicast"
                        | "udp_leave_source_multicast"
                        | "udp_set_multicast_if"
                        | "udp_join_multicast6"
                        | "udp_leave_multicast6"
                        | "is_dir"
                        | "is_symlink"
                        | "make_dir"
                        | "remove_dir" => Some(Type::Bool),
                        "tcp_connect"
                        | "tcp_listen"
                        | "tcp_accept"
                        | "arg_count"
                        | "time_ms"
                        | "monotonic_ms"
                        | "toInt"
                        | "udp_bind"
                        | "udp_peer_port"
                        | "udp_local_port"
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
                        | "sock_get_reuseaddr"
                        | "net_clear_error"
                        | "tcp_connect_happy"
                        | "tcp_connect_start"
                        | "sock_connect_result"
                        | "tcp_connect_deadline"
                        | "tcp_accept_deadline"
                        | "sock_poll"
                        | "sock_poll_cancel"
                        | "net_cancel_new"
                        | "sock_get_nonblocking"
                        | "udp_last_datagram_len"
                        | "tcp_send_parts"
                        | "udp_send_batch"
                        | "sock_get_reuseport"
                        | "sock_get_v6only"
                        | "sock_get_linger"
                        | "tcp_get_quickack"
                        | "sock_family"
                        | "file_try_lock" => Some(Type::Int),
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
                        "env" => Some(Type::Option(Box::new(Type::Str))),
                        "spawn" => {
                            let t = self.guess_type(args.first()?)?;
                            match t {
                                Type::Fn(false, _, ret) => {
                                    let encoded = format!("Task${}", type_code(&ret));
                                    register_generic_instance(&encoded, "Task", &[(*ret).clone()]);
                                    Some(Type::Named(encoded))
                                }
                                _ => None,
                            }
                        }
                        "cancel_token" => Some(Type::Named("CancelToken".to_string())),
                        "sleep_cancellable" => Some(Type::Bool),
                        "spawn_cancellable" => {
                            let t = self.guess_type(args.get(1)?)?;
                            match t {
                                Type::Fn(false, _, ret) => Some(task_type_of(&Type::Option(ret))),
                                _ => None,
                            }
                        }
                        "$generator_new" => match self.guess_type(args.first()?)?.deref() {
                            Type::Named(name) => {
                                Self::channel_elem(&name).map(|elem| generator_type_of(&elem))
                            }
                            _ => None,
                        },
                        _ if io_builtin(name).is_some() => {
                            io_builtin(name).map(|(_, ret, _)| net12_ret_type(ret))
                        }
                        _ => self.fns.get(name).map(|s| {
                            if s.is_async {
                                task_type_of(&s.ret)
                            } else {
                                s.ret.clone()
                            }
                        }),
                    }
                }
                _ => match self.guess_type(callee)? {
                    Type::Fn(is_async, _, ret) => {
                        Some(if is_async { task_type_of(&ret) } else { *ret })
                    }
                    _ => None,
                },
            },
        }
    }

    fn guess_qualified(&self, parts: &[String], args: &[Expr]) -> Option<Type> {
        if parts.len() != 2 {
            return None;
        }
        let (owner, variant) = (&parts[0], &parts[1]);
        if args.is_empty() {
            if let Some((ty, _)) = associated_const(owner, variant) {
                return Some(ty);
            }
        }
        match (owner.as_str(), variant.as_str()) {
            ("Option", "Some") => self
                .guess_type(args.first()?)
                .map(|t| Type::Option(Box::new(t))),
            ("Result", "Ok") | ("Result", "Err") => None,
            _ => {
                if let Some((_, key, _)) = self.lookup_method(owner, variant) {
                    return self.fns.get(&key).map(|s| {
                        if s.is_async {
                            task_type_of(&s.ret)
                        } else {
                            s.ret.clone()
                        }
                    });
                }
                if self.enums.contains_key(owner) {
                    return Some(Type::Named(owner.clone()));
                }
                let tpl = self.enum_templates.get(owner)?;
                let variant_decl = tpl.variants.iter().find(|(n, _, _)| n == variant)?;
                let payload: Vec<Type> = variant_decl
                    .1
                    .iter()
                    .map(|t| self.resolve_type_clone_params(t, &tpl.type_params))
                    .collect::<Option<Vec<_>>>()?;
                let mut subst: HashMap<String, Type> = HashMap::new();
                for (arg, pattern) in args.iter().zip(payload.iter()) {
                    if let Some(actual) = self.guess_type(arg) {
                        Self::unify(pattern, &actual, &mut subst);
                    }
                }
                let arg_tys: Vec<Type> = tpl
                    .type_params
                    .iter()
                    .map(|n| subst.get(n).cloned())
                    .collect::<Option<Vec<_>>>()?;
                let encoded = format!(
                    "{}${}",
                    owner,
                    arg_tys.iter().map(type_code).collect::<Vec<_>>().join("$")
                );
                register_generic_instance(&encoded, owner, &arg_tys);
                Some(Type::Named(encoded))
            }
        }
    }

    fn guess_method_type(&self, bt: &Type, method: &str, _args: &[Expr]) -> Option<Type> {
        if let Type::Param(pname) = bt {
            let bound = self
                .current_type_params
                .iter()
                .find(|(n, _)| n == pname)
                .and_then(|(_, b)| b.clone())?;
            let tdecl = self.traits.get(&bound)?;
            let m = tdecl.methods.iter().find(|m| m.name == method)?;
            let mut subst: HashMap<String, Type> = HashMap::new();
            subst.insert("Self".to_string(), Type::Param(pname.clone()));
            let ret = self.resolve_type_clone_params(&m.ret, &["Self".to_string()])?;
            let ret = subst_type(&ret, &subst);
            return Some(if m.is_async { task_type_of(&ret) } else { ret });
        }
        let owner = match bt {
            Type::Named(n) => n.clone(),
            other => Self::type_owner_name(other)?,
        };
        if let Some((candidate, key, _)) = self.lookup_method(&owner, method) {
            {
                let sig = self.fns.get(&key)?;
                let candidate = &candidate;
                if type_contains_param(&sig.ret) {
                    let subst: HashMap<String, Type> = match generic_instance(&owner) {
                        Some((_, arg_tys)) => self
                            .impl_type_params(candidate)
                            .iter()
                            .map(|(n, _)| n.clone())
                            .zip(arg_tys)
                            .collect(),
                        None => Self::builtin_owner_subst(bt),
                    };
                    if subst.is_empty() {
                        return None;
                    }
                    let ret = subst_type(&sig.ret, &subst);
                    return Some(if sig.is_async {
                        task_type_of(&ret)
                    } else {
                        ret
                    });
                }
                return Some(if sig.is_async {
                    task_type_of(&sig.ret)
                } else {
                    sig.ret.clone()
                });
            }
        }
        if let Some(Type::Fn(is_async, _, ret)) = self.readable_field_type(bt, method) {
            return Some(if is_async { task_type_of(&ret) } else { *ret });
        }
        match (bt, method) {
            (Type::Named(name), "join") if name.starts_with("Task$") => {
                generic_instance(name).and_then(|(_, tys)| tys.into_iter().next())
            }
            (Type::Named(name), "send") | (Type::Named(name), "try_send")
                if name.starts_with("Channel$") =>
            {
                Self::channel_elem(name)
                    .map(|elem| Type::Result(Box::new(Type::Unit), Box::new(elem)))
            }
            (Type::Named(name), "recv") | (Type::Named(name), "try_recv")
                if name.starts_with("Channel$") =>
            {
                Self::channel_elem(name).map(|elem| Type::Option(Box::new(elem)))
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
            (Type::Named(name), "send_cancellable") if name.starts_with("Channel$") => {
                Self::channel_elem(name)
                    .map(|elem| Type::Result(Box::new(Type::Unit), Box::new(elem)))
            }
            (Type::Named(name), "recv_cancellable") if name.starts_with("Channel$") => {
                Self::channel_elem(name).map(|elem| Type::Option(Box::new(elem)))
            }
            (Type::Named(name), "next") if name.starts_with("Generator$") => {
                Self::generator_elem(name).map(|elem| Type::Option(Box::new(elem)))
            }
            (Type::Named(name), "take") | (Type::Named(name), "collect")
                if name.starts_with("Generator$") =>
            {
                Self::generator_elem(name).map(|elem| Type::List(Box::new(elem)))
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
            (Type::List(_), "push") | (Type::List(_), "insert") | (Type::List(_), "clear") => {
                Some(Type::Unit)
            }
            (Type::List(_), "contains")
            | (Type::List(_), "is_empty")
            | (Type::Str, "contains")
            | (Type::Str, "starts_with")
            | (Type::Str, "ends_with")
            | (Type::Str, "is_empty") => Some(Type::Bool),
            (Type::List(_), "len") | (Type::Str, "len") | (Type::Str, "byte_at") => Some(Type::Int),
            (Type::Str, "slice")
            | (Type::Str, "trim")
            | (Type::Str, "upper")
            | (Type::Str, "lower")
            | (Type::Str, "repeat") => Some(Type::Str),
            (other, _) => num_method(method).and_then(|m| num_method_ret(other, m)),
        }
    }

    pub fn check_program(&mut self, prog: &Program) -> Vec<Diagnostic> {
        const RESERVED_TYPES: &[&str] = &[
            "Int",
            "Int64",
            "Int8",
            "Int16",
            "Int32",
            "Byte",
            "UInt8",
            "UInt16",
            "UInt32",
            "UInt64",
            "Float",
            "Float64",
            "Float32",
            "Char",
            "Bool",
            "String",
            "Unit",
            "Option",
            "Result",
            "List",
            "Task",
            "Channel",
            "Self",
            "Never",
            "Generator",
            "CancelToken",
        ];
        const BUILTINS: &[&str] = &[
            "print",
            "println",
            "eprint",
            "eprintln",
            "to_string",
            "panic",
            "read_file",
            "write_file",
            "append_file",
            "file_exists",
            "remove_file",
            "tcp_connect",
            "tcp_send",
            "tcp_recv",
            "tcp_close",
            "tcp_listen",
            "tcp_accept",
            "udp_bind",
            "udp_connect",
            "udp_send",
            "udp_send_to",
            "udp_recv",
            "udp_recv_from",
            "udp_peer_host",
            "udp_peer_port",
            "udp_close",
            "udp_local_port",
            "tcp_set_timeout",
            "udp_set_timeout",
            "net_resolve",
            "net_parse_ip",
            "net_last_error",
            "net_error_string",
            "net_hostname",
            "tcp_connect_timeout",
            "tcp_listen_addr",
            "tcp_listen6",
            "tcp_accept_timeout",
            "tcp_peer_host",
            "tcp_peer_port",
            "tcp_local_host",
            "tcp_local_port",
            "tcp_recv_n",
            "tcp_shutdown",
            "tcp_set_read_timeout",
            "tcp_set_write_timeout",
            "udp_set_read_timeout",
            "udp_set_write_timeout",
            "tcp_set_nodelay",
            "tcp_get_nodelay",
            "tcp_set_keepalive",
            "tcp_get_keepalive",
            "tcp_set_keepalive_params",
            "udp_bind_addr",
            "udp_bind6",
            "udp_bind_reuse_addr",
            "udp_local_host",
            "udp_disconnect",
            "udp_peek",
            "udp_set_broadcast",
            "udp_get_broadcast",
            "udp_set_ttl",
            "udp_get_ttl",
            "udp_set_multicast_ttl",
            "udp_set_multicast_loop",
            "udp_join_multicast",
            "udp_leave_multicast",
            "sock_set_recv_buffer",
            "sock_set_send_buffer",
            "sock_get_recv_buffer",
            "sock_get_send_buffer",
            "sock_set_reuseaddr",
            "sock_get_reuseaddr",
            "net_clear_error",
            "net_idna_to_ascii",
            "net_search_domains",
            "tcp_connect_happy",
            "tcp_connect_start",
            "sock_connect_result",
            "tcp_connect_deadline",
            "tcp_accept_deadline",
            "sock_poll",
            "sock_poll_cancel",
            "net_cancel_new",
            "net_cancel_signal",
            "sock_set_nonblocking",
            "sock_get_nonblocking",
            "sock_set_read_deadline",
            "sock_set_write_deadline",
            "udp_shutdown",
            "udp_recv_trunc",
            "udp_last_datagram_len",
            "tcp_send_parts",
            "udp_send_parts",
            "udp_send_batch",
            "udp_recv_batch",
            "sock_set_reuseport",
            "sock_get_reuseport",
            "sock_set_v6only",
            "sock_get_v6only",
            "sock_set_linger",
            "sock_get_linger",
            "tcp_info",
            "tcp_set_quickack",
            "tcp_get_quickack",
            "tcp_set_cork",
            "udp_join_multicast_if",
            "udp_leave_multicast_if",
            "udp_join_source_multicast",
            "udp_leave_source_multicast",
            "udp_set_multicast_if",
            "udp_join_multicast6",
            "udp_leave_multicast6",
            "sock_family",
            "rename_file",
            "io_read_file",
            "io_write_file",
            "io_append_file",
            "io_copy_file",
            "io_rename",
            "io_remove",
            "io_mkdir",
            "io_rmdir",
            "io_list_dir",
            "io_stat",
            "io_watch_open",
            "io_watch_next",
            "io_watch_close",
            "fsync_file",
            "fsync_dir",
            "list_dir",
            "is_dir",
            "is_symlink",
            "make_dir",
            "remove_dir",
            "file_try_lock",
            "file_unlock",
            "arg_count",
            "arg",
            "exit",
            "toFloat",
            "toInt",
            "toInt8",
            "toInt16",
            "toInt32",
            "toByte",
            "toUInt16",
            "toUInt32",
            "toUInt64",
            "toFloat32",
            "toChar",
            "input",
            "time_ms",
            "monotonic_ms",
            "env",
            "sleep_ms",
            "char_string",
            "byte_string",
            "os_random",
            "spawn",
            "channel",
            "cancel_token",
            "sleep_cancellable",
            "spawn_cancellable",
            "downcast",
            "is_a",
            "class_name",
        ];
        // Chapter 14 annotation records (synthetic `$meta$…`
        // constants emitted by the parser; they travel with imports,
        // so @deprecated/@must_use work across files).
        for item in &prog.items {
            if let Item::Const(decl) = item {
                if let Some(rest) = decl.name.strip_prefix(META_PREFIX) {
                    let msg = match &decl.value.kind {
                        ExprKind::Str(msg) => msg.clone(),
                        _ => String::new(),
                    };
                    if let Some(key) = rest.strip_prefix("deprecated$") {
                        self.deprecated.insert(key.to_string(), msg);
                    } else if let Some(key) = rest.strip_prefix("must_use$") {
                        self.must_use.insert(key.to_string());
                    } else if let Some(key) = rest.strip_prefix("allow_deprecated$") {
                        self.allow_deprecated.insert(key.to_string());
                    } else if let Some(key) = rest.strip_prefix("override$") {
                        self.override_marks.insert(key.to_string());
                    } else if let Some(key) = rest.strip_prefix("final$") {
                        self.final_marks.insert(key.to_string());
                    } else if let Some(key) = rest.strip_prefix("vis$") {
                        let vis = match msg.as_str() {
                            "protected" => Visibility::Protected,
                            "private" => Visibility::Private,
                            _ => Visibility::Public,
                        };
                        self.vis_marks.insert(key.to_string(), vis);
                    }
                }
            }
        }
        // Top-level namespace: one name, one declaration, across all
        // kinds (a const and a function with the same name, a struct
        // and a trait, ... are all duplicates), and builtin/reserved
        // names cannot be redefined.
        let mut declared: HashMap<String, &'static str> = HashMap::new();
        for item in &prog.items {
            if let Item::Const(decl) = item {
                if decl.name.starts_with(META_PREFIX) || decl.name.starts_with("$class$") {
                    continue;
                }
            }
            let (name, span, kind): (&str, Span, &'static str) = match item {
                Item::Fn(f) => (&f.name, f.span, "function"),
                Item::Struct(s) => (&s.name, s.span, "struct"),
                Item::Enum(e) => (&e.name, e.span, "enum"),
                Item::Const(c) => (&c.name, c.span, "const"),
                Item::Trait(t) => (&t.name, t.span, "trait"),
                Item::TypeAlias(a) => (&a.name, a.span, "type alias"),
                Item::Class(c) => (&c.name, c.span, "class"),
                _ => continue,
            };
            if RESERVED_TYPES.contains(&name) {
                self.err(
                    span,
                    "E101",
                    format!("`{name}` is a reserved type name and cannot be redefined"),
                );
            } else if BUILTINS.contains(&name) {
                self.err(
                    span,
                    "E101",
                    format!("`{name}` is a builtin and cannot be redefined"),
                );
            }
            if let Some(prev) = declared.get(name) {
                self.err(
                    span,
                    "E101",
                    format!("duplicate definition of `{name}` (already defined as a {prev})"),
                );
            } else {
                declared.insert(name.to_string(), kind);
            }
        }

        // pass 1a: collect type declarations (forward references)
        for item in &prog.items {
            match item {
                Item::Struct(s) => {
                    if s.type_params.is_empty() {
                        self.structs
                            .entry(s.name.clone())
                            .or_insert(StructInfo { fields: Vec::new() });
                    } else {
                        self.struct_templates
                            .entry(s.name.clone())
                            .or_insert_with(|| s.clone());
                    }
                }
                Item::Enum(e) => {
                    if e.type_params.is_empty() {
                        self.enums.entry(e.name.clone()).or_insert(EnumInfo {
                            variants: Vec::new(),
                        });
                    } else {
                        self.enum_templates
                            .entry(e.name.clone())
                            .or_insert_with(|| e.clone());
                    }
                }
                Item::Trait(t) => {
                    self.traits
                        .entry(t.name.clone())
                        .or_insert_with(|| t.clone());
                }
                Item::TypeAlias(a) => {
                    self.alias_decls
                        .entry(a.name.clone())
                        .or_insert_with(|| a.clone());
                }
                Item::Class(c) => {
                    self.structs
                        .entry(c.name.clone())
                        .or_insert(StructInfo { fields: Vec::new() });
                    if !self.classes.contains_key(&c.name) {
                        self.class_order.push(c.name.clone());
                        self.classes.insert(
                            c.name.clone(),
                            ClassInfo {
                                name: c.name.clone(),
                                span: c.span,
                                parent: c.parent.as_ref().map(|(n, _)| n.clone()),
                                parent_span: c.parent.as_ref().map(|(_, sp)| *sp).unwrap_or(c.span),
                                implements: c.implements.clone(),
                                is_abstract: c.is_abstract,
                                is_final: c.is_final,
                                is_sealed: c.is_sealed,
                                extended: true,
                                file_id: c.file_id,
                                own_fields: Vec::new(),
                                declared_methods: Vec::new(),
                                in_hierarchy: false,
                                id: 0,
                            },
                        );
                    }
                }
                Item::Const(decl) if decl.name.starts_with("$class$") => {
                    // Plain-class marker from the parser.
                    let cname = decl.name["$class$".len()..].to_string();
                    let file_id = match &decl.value.kind {
                        ExprKind::Str(v) => v.parse::<u64>().unwrap_or(0),
                        _ => 0,
                    };
                    if !self.classes.contains_key(&cname) {
                        self.class_order.push(cname.clone());
                        self.classes.insert(
                            cname.clone(),
                            ClassInfo {
                                name: cname,
                                span: decl.span,
                                parent: None,
                                parent_span: decl.span,
                                implements: Vec::new(),
                                is_abstract: false,
                                is_final: false,
                                is_sealed: false,
                                extended: false,
                                file_id,
                                own_fields: Vec::new(),
                                declared_methods: Vec::new(),
                                in_hierarchy: false,
                                id: 0,
                            },
                        );
                    }
                }
                _ => {}
            }
        }
        // Resolve aliases eagerly (forward references and cycles are
        // handled in resolve_alias).
        let alias_names: Vec<String> = self.alias_decls.keys().cloned().collect();
        for name in alias_names {
            let span = self.alias_decls[&name].span;
            let ty = self.resolve_alias(&name, span);
            self.check_type_refs(span, &ty, false, "a type alias");
        }

        // pass 1b: signatures and type bodies
        for item in &prog.items {
            match item {
                Item::Struct(s) => {
                    self.check_dup_type_params(s.span, &s.type_params);
                    self.check_dup_names(
                        s.fields.iter().map(|(n, _, sp)| (n.as_str(), *sp)),
                        "field",
                    );
                    let saved = std::mem::replace(
                        &mut self.current_type_params,
                        s.type_params.iter().map(|n| (n.clone(), None)).collect(),
                    );
                    let fields: Vec<(String, Type)> = s
                        .fields
                        .iter()
                        .map(|(n, t, sp)| {
                            let ty = self.resolve_type(t);
                            self.check_type_refs(*sp, &ty, false, "a struct field");
                            (n.clone(), ty)
                        })
                        .collect();
                    self.current_type_params = saved;
                    if s.type_params.is_empty() {
                        self.structs.insert(s.name.clone(), StructInfo { fields });
                    }
                }
                Item::Enum(e) => {
                    self.check_dup_type_params(e.span, &e.type_params);
                    self.check_dup_names(
                        e.variants.iter().map(|(n, _, sp)| (n.as_str(), *sp)),
                        "variant",
                    );
                    let saved = std::mem::replace(
                        &mut self.current_type_params,
                        e.type_params.iter().map(|n| (n.clone(), None)).collect(),
                    );
                    let variants: Vec<(String, Vec<Type>)> = e
                        .variants
                        .iter()
                        .map(|(n, ts, sp)| {
                            let tys: Vec<Type> = ts
                                .iter()
                                .map(|t| {
                                    let ty = self.resolve_type(t);
                                    self.check_type_refs(*sp, &ty, false, "an enum variant");
                                    ty
                                })
                                .collect();
                            (n.clone(), tys)
                        })
                        .collect();
                    self.current_type_params = saved;
                    if e.type_params.is_empty() {
                        self.enums.insert(e.name.clone(), EnumInfo { variants });
                    }
                }
                Item::Fn(f) => {
                    self.check_type_param_bounds(f);
                    self.current_type_params = f.type_params.clone();
                    let params: Vec<Type> = f
                        .params
                        .iter()
                        .map(|(_, t, sp)| {
                            let ty = self.resolve_type(t);
                            self.check_type_refs(*sp, &ty, true, "a parameter type");
                            ty
                        })
                        .collect();
                    let ret = self.resolve_type(&f.ret);
                    self.current_type_params = Vec::new();
                    if self.contains_ref(&ret) {
                        self.err(
                            f.span,
                            "E203",
                            format!(
                                "function `{}` cannot return {}; borrows do not escape their scope",
                                f.name,
                                ret.display()
                            ),
                        );
                    }
                    if f.is_async {
                        self.check_async_params(f.span, &format!("fn {}", f.name), &params);
                    }
                    if !f.type_params.is_empty() {
                        self.generic_fns
                            .entry(f.name.clone())
                            .or_insert_with(|| f.clone());
                    }
                    self.fns.entry(f.name.clone()).or_insert(FnSig {
                        params,
                        ret,
                        is_async: f.is_async,
                    });
                }
                Item::Trait(t) => self.validate_trait(t),
                Item::Const(c) => {
                    let ty = self.resolve_type(&c.ty);
                    self.check_type_refs(c.span, &ty, false, "a const type");
                    self.consts.entry(c.name.clone()).or_insert(ty);
                }
                Item::Import(_, _) | Item::TypeAlias(_) => {}
                Item::Impl(im) => self.check_impl_decl(im),
                Item::Class(c) => self.check_class_decl(c),
                // Source-preserving-parse items; a normal parse
                // expands these away before checking.
                Item::Macro(m) => {
                    self.err(m.span, "E102", "macro declaration was not expanded");
                }
                Item::Actor(a) => {
                    self.err(a.span, "E102", "actor declaration was not expanded");
                }
            }
        }

        self.resolve_classes(prog);
        self.check_properties(prog);
        self.check_class_property_agreement();
        self.check_infinite_size(prog);
        self.check_const_graph(prog);

        // main check (E301)
        let main_decl = prog.items.iter().find_map(|i| match i {
            Item::Fn(f) if f.name == "main" => Some(f),
            _ => None,
        });
        match (main_decl, self.fns.get("main")) {
            (None, _) | (_, None) => self.err(
                Span::new(1, 1),
                "E301",
                "missing `fn main() -> Int` (or `async fn main() -> Int`) entry point",
            ),
            (Some(decl), Some(sig)) => {
                if !decl.type_params.is_empty() || !sig.params.is_empty() || sig.ret != Type::Int {
                    self.err(
                        decl.span,
                        "E301",
                        "`main` must have signature `fn main() -> Int` or `async fn main() -> Int`",
                    );
                }
            }
        }

        // pass 2: bodies
        for item in &prog.items {
            match item {
                Item::Fn(f) => {
                    self.current_type_params = f.type_params.clone();
                    self.check_fn(f);
                    self.current_type_params = Vec::new();
                }
                Item::Impl(im) => {
                    for m in &im.methods {
                        self.current_impl = Some(im.type_name.clone());
                        self.current_type_params = self.impl_type_params_for(im);
                        self.check_fn_as(m, &format!("{}${}", im.type_name, m.name));
                        self.current_type_params = Vec::new();
                        self.current_impl = None;
                    }
                }
                Item::Class(c) => {
                    // Field defaults are checked in the declaring
                    // class's context (they may use its private
                    // associated functions), with no `self`.
                    for field in &c.fields {
                        if let Some(default) = &field.default {
                            let fty = self
                                .classes
                                .get(&c.name)
                                .and_then(|info| {
                                    info.own_fields
                                        .iter()
                                        .find(|f| f.name == field.name)
                                        .map(|f| f.ty.clone())
                                })
                                .unwrap_or(Type::Error);
                            self.current_impl = Some(c.name.clone());
                            self.scopes.push(HashMap::new());
                            let got = self.check_expr(default, Some(&fty));
                            self.scopes.pop();
                            self.current_impl = None;
                            self.expect_type(default.span, &fty, &got, "field default value");
                        }
                    }
                    for m in &c.methods {
                        if m.is_abstract {
                            continue;
                        }
                        self.current_impl = Some(c.name.clone());
                        self.check_fn_as(&m.decl, &format!("{}${}", c.name, m.decl.name));
                        self.current_impl = None;
                    }
                }
                Item::Const(c) => {
                    self.check_const_form(&c.value);
                    self.scopes.push(HashMap::new());
                    self.ret_ty = Type::Unit;
                    let expected = self.consts.get(&c.name).cloned().unwrap_or(Type::Error);
                    let got = self.check_expr(&c.value, Some(&expected));
                    self.expect_type(c.value.span, &expected, &got, "const initializer");
                    self.scopes.pop();
                }
                _ => {}
            }
        }
        self.check_instantiation_limit();
        std::mem::take(&mut self.errors)
    }

    fn check_dup_names<'a>(&mut self, names: impl Iterator<Item = (&'a str, Span)>, what: &str) {
        let mut seen: HashSet<&str> = HashSet::new();
        for (name, span) in names {
            if !seen.insert(name) {
                self.err(span, "E101", format!("duplicate {what} `{name}`"));
            }
        }
    }

    fn check_dup_type_params(&mut self, _span: Span, params: &[String]) {
        let mut seen: HashSet<&str> = HashSet::new();
        for p in params {
            if !seen.insert(p.as_str()) {
                self.err(_span, "E101", format!("duplicate type parameter `{p}`"));
            }
        }
    }

    fn check_type_param_bounds(&mut self, f: &FnDecl) {
        let mut seen: HashSet<&str> = HashSet::new();
        for (name, bound) in &f.type_params {
            if !seen.insert(name.as_str()) {
                self.err(f.span, "E101", format!("duplicate type parameter `{name}`"));
            }
            if let Some(trait_name) = bound {
                if !self.traits.contains_key(trait_name) {
                    self.err(
                        f.span,
                        "E101",
                        format!("unknown trait `{trait_name}` in bound on `{name}`"),
                    );
                }
            }
        }
    }

    pub fn impl_type_params_pub(&self, type_name: &str) -> Vec<String> {
        self.impl_type_params(type_name)
            .into_iter()
            .map(|(n, _)| n)
            .collect()
    }

    /// Type parameters in scope inside an `impl` block. The two
    /// core traits of `yev.core` (spec 20.1) are known to the
    /// compiler, as in Rust's derive/Clone arrangement: inside
    /// `impl Clone for List` (or any generic type) each type
    /// parameter is bounded by `Clone`, and inside
    /// `impl Default for Ref` each parameter is bounded by
    /// `Default`, so the body may clone/default its elements.
    /// There is no bounded-impl syntax in the language; this is
    /// the documented core-trait rule (docs/closure-core.md).
    fn impl_type_params_for(&self, im: &ImplDecl) -> Vec<(String, Option<String>)> {
        let bound = match im.trait_name.as_deref() {
            Some("Clone") => Some("Clone".to_string()),
            Some("Default") => Some("Default".to_string()),
            _ => None,
        };
        self.impl_type_params(&im.type_name)
            .into_iter()
            .map(|(n, b)| (n, b.or_else(|| bound.clone())))
            .collect()
    }

    fn impl_type_params(&self, type_name: &str) -> Vec<(String, Option<String>)> {
        if type_name == "Channel"
            || type_name == "Task"
            || type_name == "Generator"
            || type_name == "List"
            || type_name == "Option"
        {
            vec![("T".to_string(), None)]
        } else if type_name == "Result" {
            vec![("T".to_string(), None), ("E".to_string(), None)]
        } else if let Some(tpl) = self.struct_templates.get(type_name) {
            tpl.type_params.iter().map(|n| (n.clone(), None)).collect()
        } else if let Some(tpl) = self.enum_templates.get(type_name) {
            tpl.type_params.iter().map(|n| (n.clone(), None)).collect()
        } else {
            Vec::new()
        }
    }

    /// The `Self` type inside `impl ... for type_name` (generic
    /// templates get their type parameters).
    fn impl_self_type(&mut self, type_name: &str, span: Span) -> Type {
        let saved = self.current_impl.replace(type_name.to_string());
        let ty = self.resolve_named("Self", span);
        self.current_impl = saved;
        ty
    }

    fn validate_trait(&mut self, t: &TraitDecl) {
        self.check_dup_names(
            t.methods.iter().map(|m| (m.name.as_str(), m.span)),
            "trait method",
        );
        for m in &t.methods {
            let sig = self.trait_method_sig(t, m);
            for (i, ((pname, _, pspan), pty)) in m.params.iter().zip(sig.params.iter()).enumerate()
            {
                if pname == "self" && i != 0 {
                    self.err(*pspan, "E102", "`self` must be the first parameter");
                }
                self.check_type_refs(*pspan, pty, true, "a parameter type");
            }
            if self.contains_ref(&sig.ret) {
                self.err(
                    m.span,
                    "E203",
                    format!("trait method `{}` cannot return a borrowed value", m.name),
                );
            }
            if m.is_async {
                self.check_async_params(m.span, &format!("fn {}", m.name), &sig.params);
            }
            self.check_self_param(m.span, &m.params, &sig.params, true);
        }
    }

    /// Trait method signature with `Self` as `Param("Self")`.
    fn trait_method_sig(&mut self, _t: &TraitDecl, m: &TraitMethod) -> FnSig {
        let saved_impl = self.current_impl.replace("Self".to_string());
        let saved_params = std::mem::take(&mut self.current_type_params);
        let params: Vec<Type> = m
            .params
            .iter()
            .map(|(_, ty, _)| self.resolve_type(ty))
            .collect();
        let ret = self.resolve_type(&m.ret);
        self.current_type_params = saved_params;
        self.current_impl = saved_impl;
        FnSig {
            params,
            ret,
            is_async: m.is_async,
        }
    }

    fn check_self_param(
        &mut self,
        span: Span,
        params: &[(String, TypeExpr, Span)],
        param_tys: &[Type],
        _in_trait: bool,
    ) {
        if let Some((pname, _, pspan)) = params.first() {
            if pname == "self" {
                let ok = match param_tys.first() {
                    Some(Type::Named(_)) | Some(Type::Param(_)) => true,
                    Some(Type::Ref(_, inner)) => {
                        !matches!(&**inner, Type::Ref(..) | Type::Fn(..) | Type::Never)
                    }
                    Some(Type::Str)
                    | Some(Type::Int)
                    | Some(Type::Int8)
                    | Some(Type::Int16)
                    | Some(Type::Int32)
                    | Some(Type::Byte)
                    | Some(Type::UInt16)
                    | Some(Type::UInt32)
                    | Some(Type::UInt64)
                    | Some(Type::Float)
                    | Some(Type::Float32)
                    | Some(Type::Char)
                    | Some(Type::Bool)
                    | Some(Type::List(_))
                    | Some(Type::Option(_))
                    | Some(Type::Result(_, _))
                    | Some(Type::Tuple(_))
                    | Some(Type::Unit) => true,
                    _ => false,
                };
                if !ok {
                    self.err(
                        *pspan,
                        "E102",
                        "`self` must have type `Self`, `&Self` or `&mut Self`",
                    );
                }
            }
        }
        for (pname, _, pspan) in params.iter().skip(1) {
            if pname == "self" {
                self.err(*pspan, "E102", "`self` must be the first parameter");
            }
        }
        let _ = span;
    }

    /// Register an extended class's fields and method signatures
    /// (pass 1b). Hierarchy-wide rules live in `resolve_classes`,
    /// which runs after every declaration is known.
    fn check_class_decl(&mut self, c: &ClassDecl) {
        self.check_dup_names(c.fields.iter().map(|f| (f.name.as_str(), f.span)), "field");
        let mut own_fields: Vec<ClassFieldInfo> = Vec::new();
        for f in &c.fields {
            if f.name == "self" || f.name == "super" {
                self.err(
                    f.span,
                    "E002",
                    format!("a class field cannot be named `{}`", f.name),
                );
            }
            self.current_impl = Some(c.name.clone());
            let ty = self.resolve_type(&f.ty);
            self.current_impl = None;
            self.check_type_refs(f.span, &ty, false, "a class field");
            own_fields.push(ClassFieldInfo {
                name: f.name.clone(),
                ty,
                vis: f.vis,
                default: f.default.clone(),
                span: f.span,
                declaring: c.name.clone(),
            });
        }
        if let Some(info) = self.classes.get_mut(&c.name) {
            info.own_fields = own_fields;
        }
        let mut declared: Vec<ClassMethodInfo> = Vec::new();
        for m in &c.methods {
            let decl = &m.decl;
            if !decl.type_params.is_empty() {
                self.err(
                    decl.span,
                    "E102",
                    format!(
                        "generic methods are not supported (`{}::{}`)",
                        c.name, decl.name
                    ),
                );
            }
            self.current_impl = Some(c.name.clone());
            let params: Vec<Type> = decl
                .params
                .iter()
                .map(|(_, t, sp)| {
                    let ty = self.resolve_type(t);
                    self.check_type_refs(*sp, &ty, true, "a parameter type");
                    ty
                })
                .collect();
            let ret = self.resolve_type(&decl.ret);
            self.current_impl = None;
            if self.contains_ref(&ret) {
                self.err(
                    decl.span,
                    "E203",
                    format!(
                        "method `{}::{}` cannot return a borrowed value",
                        c.name, decl.name
                    ),
                );
            }
            self.check_self_param(decl.span, &decl.params, &params, false);
            if decl.is_async {
                self.check_async_params(decl.span, &format!("fn {}", decl.name), &params);
            }
            declared.push(ClassMethodInfo {
                name: decl.name.clone(),
                vis: m.vis,
                is_abstract: m.is_abstract,
                is_final: m.is_final,
                is_override: m.is_override,
                from_trait: false,
                in_class_body: true,
                span: decl.span,
                declaring: c.name.clone(),
            });
            let key = format!("{}${}", c.name, decl.name);
            let has_self = decl
                .params
                .first()
                .map(|(n, _, _)| n == "self")
                .unwrap_or(false);
            if self
                .methods
                .insert((c.name.clone(), decl.name.clone()), (key.clone(), has_self))
                .is_some()
            {
                self.err(
                    decl.span,
                    "E101",
                    format!("duplicate method `{}::{}`", c.name, decl.name),
                );
            } else {
                if !m.is_abstract {
                    self.method_decls
                        .insert((c.name.clone(), decl.name.clone()), decl.clone());
                }
                self.fns.insert(
                    key,
                    FnSig {
                        params,
                        ret,
                        is_async: decl.is_async,
                    },
                );
            }
        }
        if let Some(info) = self.classes.get_mut(&c.name) {
            info.declared_methods = declared;
        }
    }

    /// Hierarchy resolution and validation, after pass 1b:
    /// parent links, cycles, `final`/`sealed` parents, flattened
    /// field layout behind the `$vtable` slot, `implements`
    /// obligations, override signature/visibility rules, and
    /// abstract-method obligations of concrete classes.
    /// Diagnostics reuse the frozen codes: E101 unknown/duplicate
    /// name, E102 inheritance/type rule, E104 visibility.
    fn resolve_classes(&mut self, prog: &Program) {
        if self.classes.is_empty() {
            // Still validate stray impl modifiers.
            self.check_stray_method_marks();
            return;
        }
        // Plain classes: own fields come from the struct
        // desugaring (public, no defaults).
        for name in self.class_order.clone() {
            let (extended, has_fields) = {
                let info = &self.classes[&name];
                (info.extended, !info.own_fields.is_empty())
            };
            if !extended && !has_fields {
                let fields: Vec<ClassFieldInfo> = self
                    .structs
                    .get(&name)
                    .map(|s| {
                        s.fields
                            .iter()
                            .map(|(fname, ty)| ClassFieldInfo {
                                name: fname.clone(),
                                ty: ty.clone(),
                                vis: Visibility::Public,
                                default: None,
                                span: self.classes[&name].span,
                                declaring: name.clone(),
                            })
                            .collect()
                    })
                    .unwrap_or_default();
                self.classes.get_mut(&name).unwrap().own_fields = fields;
            }
        }
        // Declared methods from impl blocks (inherent and trait)
        // for every class. Class-body methods are already
        // recorded; synthetic `$…` helpers are not declarations.
        for item in &prog.items {
            let Item::Impl(im) = item else { continue };
            if !self.classes.contains_key(&im.type_name) {
                continue;
            }
            for m in &im.methods {
                if m.name.starts_with('$')
                    && !m.name.starts_with("$get$")
                    && !m.name.starts_with("$set$")
                {
                    continue;
                }
                let key = format!("{}${}", im.type_name, m.name);
                let info = ClassMethodInfo {
                    name: m.name.clone(),
                    vis: self
                        .vis_marks
                        .get(&key)
                        .copied()
                        .unwrap_or(Visibility::Public),
                    is_abstract: false,
                    is_final: self.final_marks.contains(&key),
                    is_override: self.override_marks.contains(&key),
                    from_trait: im.trait_name.is_some(),
                    in_class_body: false,
                    span: m.span,
                    declaring: im.type_name.clone(),
                };
                let class = self.classes.get_mut(&im.type_name).unwrap();
                if !class
                    .declared_methods
                    .iter()
                    .any(|d| d.name == info.name && d.span == info.span)
                {
                    class.declared_methods.push(info);
                }
            }
        }
        self.check_stray_method_marks();

        // Parent links: must name a class; not final; sealed
        // parents only accept same-file subclasses; no cycles.
        for name in self.class_order.clone() {
            let (parent, parent_span, span, file_id) = {
                let info = &self.classes[&name];
                (
                    info.parent.clone(),
                    info.parent_span,
                    info.span,
                    info.file_id,
                )
            };
            let Some(parent) = parent else { continue };
            if parent == name {
                self.err(
                    parent_span,
                    "E102",
                    format!("class `{name}` cannot extend itself"),
                );
                self.classes.get_mut(&name).unwrap().parent = None;
                continue;
            }
            match self.classes.get(&parent).cloned() {
                None => {
                    let what = if self.structs.contains_key(&parent) {
                        format!("`{parent}` is a struct, not a class; only a class can be extended")
                    } else if self.enums.contains_key(&parent) {
                        format!("`{parent}` is an enum, not a class; only a class can be extended")
                    } else if self.traits.contains_key(&parent) {
                        format!(
                            "`{parent}` is a trait/interface; use `implements {parent}` instead of `extends`"
                        )
                    } else {
                        format!("unknown parent class `{parent}` in `extends`")
                    };
                    self.err(parent_span, "E101", what);
                    self.classes.get_mut(&name).unwrap().parent = None;
                }
                Some(pinfo) => {
                    if pinfo.is_final {
                        self.err(
                            parent_span,
                            "E102",
                            format!(
                                "class `{parent}` is `final` and cannot be extended by `{name}`"
                            ),
                        );
                    }
                    if pinfo.is_sealed && pinfo.file_id != file_id {
                        self.err(
                            parent_span,
                            "E102",
                            format!(
                                "class `{parent}` is `sealed`: subclasses may only be declared in the same file as `{parent}`"
                            ),
                        );
                    }
                    let _ = span;
                }
            }
        }
        // Cycles (a -> b -> a): report each cycle once and break
        // the link that closes it so later passes terminate.
        for name in self.class_order.clone() {
            let mut seen: Vec<String> = Vec::new();
            let mut cur = Some(name.clone());
            while let Some(c) = cur {
                if seen.contains(&c) {
                    let span = self.classes[&name].parent_span;
                    self.err(
                        span,
                        "E102",
                        format!(
                            "inheritance cycle: {}",
                            seen.iter()
                                .chain(std::iter::once(&c))
                                .cloned()
                                .collect::<Vec<_>>()
                                .join(" extends ")
                        ),
                    );
                    if let Some(info) = self.classes.get_mut(&name) {
                        info.parent = None;
                    }
                    break;
                }
                seen.push(c.clone());
                cur = self.classes.get(&c).and_then(|i| i.parent.clone());
            }
        }

        // Hierarchy participation and runtime class ids
        // (declaration order, deterministic for a given program).
        let mut next_id: i64 = 1;
        for name in self.class_order.clone() {
            let has_parent = self.classes[&name].parent.is_some();
            let has_child = self
                .classes
                .values()
                .any(|i| i.parent.as_deref() == Some(name.as_str()));
            let info = self.classes.get_mut(&name).unwrap();
            info.in_hierarchy = has_parent || has_child;
            if info.in_hierarchy {
                info.id = next_id;
                next_id += 1;
            }
        }

        // Flattened layout: [$vtable] + root-to-leaf fields.
        // Field names may not shadow an inherited field.
        for name in self.class_order.clone() {
            if !self.classes[&name].in_hierarchy {
                // Standalone class: historical layout, no
                // `$vtable` slot.
                // Actors carry a hidden `$mailbox` in their
                // desugared layout: keep that entry. Every other
                // standalone class gets exactly its own fields
                // (a plain class's desugared entry already
                // matches; an extended class's reserved entry
                // does not yet hold its fields).
                let has_hidden = self
                    .structs
                    .get(&name)
                    .map(|info| info.fields.iter().any(|(n, _)| n.starts_with('$')))
                    .unwrap_or(false);
                if !has_hidden {
                    let fields: Vec<(String, Type)> = self.classes[&name]
                        .own_fields
                        .iter()
                        .map(|f| (f.name.clone(), f.ty.clone()))
                        .collect();
                    self.structs.insert(name.clone(), StructInfo { fields });
                }
                continue;
            }
            let chain: Vec<String> = self.class_chain(&name).into_iter().rev().collect();
            let mut fields: Vec<(String, Type)> = vec![("$vtable".to_string(), Type::Int)];
            let mut seen: HashMap<String, String> = HashMap::new();
            for class in &chain {
                for f in self.classes[class].own_fields.clone() {
                    if let Some(prev) = seen.get(&f.name) {
                        self.err(
                            f.span,
                            "E101",
                            format!(
                                "field `{}` of class `{class}` shadows the field of the same name inherited from `{prev}`; rename one of them",
                                f.name
                            ),
                        );
                        continue;
                    }
                    seen.insert(f.name.clone(), class.clone());
                    fields.push((f.name.clone(), f.ty.clone()));
                }
            }
            self.structs.insert(name.clone(), StructInfo { fields });
        }

        // Field/method/property name collisions across the chain.
        for name in self.class_order.clone() {
            let chain = self.class_chain(&name);
            let mut field_names: HashSet<String> = HashSet::new();
            for class in &chain {
                for f in &self.classes[class].own_fields {
                    field_names.insert(f.name.clone());
                }
            }
            for class in &chain {
                for m in self.classes[class].declared_methods.clone() {
                    if field_names.contains(m.display_name()) {
                        self.err(
                            m.span,
                            "E101",
                            format!(
                                "{} `{}` of class `{class}` conflicts with a field of the same name in the hierarchy of `{name}`; rename one of them",
                                if m.is_property() { "property" } else { "method" },
                                m.display_name()
                            ),
                        );
                    }
                }
            }
        }

        // `implements`: the trait must exist and be implemented
        // for this class or inherited from an ancestor.
        for name in self.class_order.clone() {
            let implements = self.classes[&name].implements.clone();
            let mut seen: HashSet<String> = HashSet::new();
            for (trait_name, tspan) in implements {
                if !seen.insert(trait_name.clone()) {
                    self.err(
                        tspan,
                        "E101",
                        format!("duplicate `implements {trait_name}` on class `{name}`"),
                    );
                    continue;
                }
                if !self.traits.contains_key(&trait_name) {
                    self.err(
                        tspan,
                        "E101",
                        format!("unknown trait/interface `{trait_name}` in `implements`"),
                    );
                    continue;
                }
                let mut satisfied = self
                    .class_chain(&name)
                    .iter()
                    .any(|c| self.trait_impls.contains(&(trait_name.clone(), c.clone())));
                // An abstract (or sealed) class may defer a
                // trait: it declares each trait method abstract
                // with a matching signature, and every concrete
                // subclass must then implement them (abstract
                // obligation) before it satisfies the trait.
                if !satisfied {
                    let info = self.classes[&name].clone();
                    if info.is_abstract || info.is_sealed {
                        let tdecl = self.traits[&trait_name].clone();
                        satisfied = tdecl.methods.iter().all(|req| {
                            let Some((declaring, decl)) =
                                self.lookup_declared_method(&name, &req.name)
                            else {
                                return false;
                            };
                            if !decl.is_abstract {
                                return false;
                            }
                            let want = self.trait_method_sig(&tdecl, req);
                            let Some(got) =
                                self.fns.get(&format!("{declaring}${}", req.name)).cloned()
                            else {
                                return false;
                            };
                            // Receiver class differs by design;
                            // compare receiver kind, the rest of
                            // the parameters, return and async.
                            let kind = |sig: &FnSig| match sig.params.first() {
                                Some(Type::Ref(true, _)) => "&mut Self",
                                Some(Type::Ref(false, _)) => "&Self",
                                Some(_) => "Self",
                                None => "none",
                            };
                            kind(&want) == kind(&got)
                                && want.params.iter().skip(1).eq(got.params.iter().skip(1))
                                && want.ret == got.ret
                                && want.is_async == got.is_async
                        });
                    }
                }
                if !satisfied {
                    self.err(
                        tspan,
                        "E102",
                        format!(
                            "class `{name}` declares `implements {trait_name}` but there is no `impl {trait_name} for {name}` (or for an ancestor of `{name}`)"
                        ),
                    );
                }
            }
        }

        // Override / abstract / final rules per declared method.
        for name in self.class_order.clone() {
            let declared = self.classes[&name].declared_methods.clone();
            let class_abstract = {
                let info = &self.classes[&name];
                info.is_abstract || info.is_sealed
            };
            for m in &declared {
                self.check_class_method_rules(&name, m, class_abstract);
            }
        }

        // Abstract obligations of concrete classes.
        for name in self.class_order.clone() {
            let info = self.classes[&name].clone();
            if info.is_abstract || info.is_sealed {
                continue;
            }
            // Every abstract method declared in the chain must
            // have a concrete nearest declaration.
            let mut abstract_names: Vec<(String, String)> = Vec::new();
            for class in self.class_chain(&name) {
                for m in &self.classes[&class].declared_methods {
                    if m.is_abstract && !abstract_names.iter().any(|(n, _)| n == &m.name) {
                        abstract_names.push((m.name.clone(), class.clone()));
                    }
                }
            }
            for (mname, declaring) in abstract_names {
                let nearest = self.lookup_declared_method(&name, &mname);
                let implemented = matches!(&nearest, Some((_, d)) if !d.is_abstract);
                if !implemented {
                    self.err(
                        info.span,
                        "E102",
                        format!(
                            "class `{name}` does not implement abstract {} `{}` declared in `{declaring}`; add `override fn {}` or declare `{name}` abstract",
                            if mname.starts_with("$get$") || mname.starts_with("$set$") {
                                "property"
                            } else {
                                "method"
                            },
                            mname
                                .strip_prefix("$get$")
                                .or_else(|| mname.strip_prefix("$set$"))
                                .unwrap_or(&mname),
                            mname
                                .strip_prefix("$get$")
                                .or_else(|| mname.strip_prefix("$set$"))
                                .unwrap_or(&mname)
                        ),
                    );
                }
            }
        }
    }

    /// `override`/`final`/visibility marks in an `impl` block
    /// whose owner is not a class are meaningless.
    fn check_stray_method_marks(&mut self) {
        let mut keys: Vec<String> = Vec::new();
        keys.extend(self.override_marks.iter().cloned());
        keys.extend(self.final_marks.iter().cloned());
        keys.extend(self.vis_marks.keys().cloned());
        keys.sort();
        keys.dedup();
        for key in keys {
            let owner = key.split('$').next().unwrap_or("").to_string();
            if !self.classes.contains_key(&owner) {
                self.err(
                    Span::new(1, 1),
                    "E102",
                    format!(
                        "`override`/`final`/visibility modifiers apply to class methods; `{owner}` is not a class"
                    ),
                );
            }
        }
    }

    /// Does `class` satisfy `trait_name`? Either a trait impl
    /// for the class or an ancestor, or an `implements`
    /// declaration in the chain whose trait methods all have a
    /// concrete nearest declaration (the abstract-class deferral
    /// path: `abstract class A implements T` declares the trait
    /// methods abstract and each concrete subclass implements
    /// them with `override`).
    pub fn class_satisfies_trait(&self, class: &str, trait_name: &str) -> bool {
        // `class` may be a non-class type (struct/enum/builtin)
        // with a direct trait impl; `class_chain` is empty then.
        if self
            .trait_impls
            .contains(&(trait_name.to_string(), class.to_string()))
            || self.class_chain(class).iter().any(|c| {
                self.trait_impls
                    .contains(&(trait_name.to_string(), c.clone()))
            })
        {
            return true;
        }
        let Some(tdecl) = self.traits.get(trait_name) else {
            return false;
        };
        let declared = self.class_chain(class).iter().any(|c| {
            self.classes
                .get(c)
                .map(|info| info.implements.iter().any(|(t, _)| t == trait_name))
                .unwrap_or(false)
        });
        // An abstract class type itself satisfies the trait:
        // every concrete instance of it must implement the
        // abstract trait methods. A concrete class must have a
        // concrete nearest declaration for each.
        let class_abstract = self
            .classes
            .get(class)
            .map(|info| info.is_abstract || info.is_sealed)
            .unwrap_or(false);
        declared
            && (class_abstract
                || tdecl.methods.iter().all(|req| {
                    matches!(
                        self.lookup_declared_method(class, &req.name),
                        Some((_, d)) if !d.is_abstract
                    )
                }))
    }

    /// Rules for one declared method/property of class `name`.
    fn check_class_method_rules(&mut self, name: &str, m: &ClassMethodInfo, class_abstract: bool) {
        let display = m.display_name().to_string();
        let sig = self.fns.get(&format!("{name}${}", m.name)).cloned();
        let has_self = self
            .methods
            .get(&(name.to_string(), m.name.clone()))
            .map(|(_, h)| *h)
            .unwrap_or(false);
        // Nearest ancestor declaration of the same name.
        let ancestor: Option<(String, ClassMethodInfo)> = self
            .class_ancestors(name)
            .into_iter()
            .find_map(|anc| self.declared_method(&anc, &m.name).map(|info| (anc, info)));
        let ancestor = ancestor.filter(|(_, info)| info.vis != Visibility::Private);
        if m.is_abstract {
            if !class_abstract {
                self.err(
                    m.span,
                    "E102",
                    format!(
                        "abstract {} `{display}` in class `{name}`, which is not abstract; declare `abstract class {name}` or give `{display}` a body",
                        if m.is_property() { "property" } else { "method" }
                    ),
                );
            }
            if m.vis == Visibility::Private {
                self.err(
                    m.span,
                    "E102",
                    format!(
                        "abstract {} `{display}` cannot be `private`: a subclass could never implement it",
                        if m.is_property() { "property" } else { "method" }
                    ),
                );
            }
            if !has_self {
                self.err(
                    m.span,
                    "E102",
                    format!(
                        "abstract method `{display}` must take a `self` receiver; associated functions cannot be abstract"
                    ),
                );
            }
            if let Some(sig) = &sig {
                if sig.is_async {
                    self.err(
                        m.span,
                        "E102",
                        format!(
                            "abstract method `{display}` cannot be `async`: async methods take `self` by value and cannot dispatch dynamically"
                        ),
                    );
                }
                if let Some(self_ty) = sig.params.first() {
                    if has_self && !matches!(self_ty, Type::Ref(_, _)) {
                        self.err(
                            m.span,
                            "E102",
                            format!(
                                "abstract method `{display}` must take `self: &Self` or `self: &mut Self` so it can dispatch dynamically"
                            ),
                        );
                    }
                }
            }
        }
        match ancestor {
            None => {
                if m.is_override && !m.from_trait {
                    self.err(
                        m.span,
                        "E102",
                        format!(
                            "`override` {} `{display}` in class `{name}` overrides nothing: no ancestor of `{name}` declares `{display}`",
                            if m.is_property() { "property" } else { "method" }
                        ),
                    );
                }
            }
            Some((anc, anc_info)) => {
                // Associated functions (no `self` receiver, e.g.
                // constructors like `new`) are inherited and
                // freely shadowed by a subclass; only an explicit
                // `override` on one is an error.
                let anc_has_self = self
                    .methods
                    .get(&(anc.clone(), m.name.clone()))
                    .map(|(_, h)| *h)
                    .unwrap_or(false);
                if !has_self || !anc_has_self {
                    if m.is_override {
                        self.err(
                            m.span,
                            "E102",
                            format!(
                                "`{display}` in class `{name}` cannot override `{anc}::{display}`: associated functions are inherited and shadowed, not overridden (remove `override`)"
                            ),
                        );
                    }
                    return;
                }
                if anc_info.is_final {
                    self.err(
                        m.span,
                        "E102",
                        format!(
                            "{} `{display}` is `final` in class `{anc}` and cannot be overridden in `{name}`",
                            if m.is_property() { "property" } else { "method" }
                        ),
                    );
                    return;
                }
                if !m.is_override && !m.from_trait {
                    self.err(
                        m.span,
                        "E102",
                        format!(
                            "{} `{display}` in class `{name}` overrides `{anc}::{display}`; mark it `override` (or rename it if a separate {} was intended)",
                            if m.is_property() { "property" } else { "method" },
                            if m.is_property() { "property" } else { "method" }
                        ),
                    );
                }
                if m.vis.rank() > anc_info.vis.rank() {
                    self.err(
                        m.span,
                        "E104",
                        format!(
                            "override `{display}` in class `{name}` narrows the visibility of `{anc}::{display}` from `{}` to `{}`; an override may widen visibility, never narrow it",
                            anc_info.vis.keyword(),
                            m.vis.keyword()
                        ),
                    );
                }
                // Signature identity: same receiver kind, same
                // parameter types after `self`, same return type,
                // same async effect. The receiver's class itself
                // differs by design (`&Animal` vs `&Dog`).
                let anc_sig = self.fns.get(&format!("{anc}${}", m.name)).cloned();
                if let (Some(sig), Some(anc_sig)) = (&sig, &anc_sig) {
                    let receiver_kind = |s: &FnSig, owner: &str| -> &'static str {
                        match s.params.first() {
                            Some(Type::Ref(true, _)) => "&mut Self",
                            Some(Type::Ref(false, _)) => "&Self",
                            Some(Type::Named(n)) if n == owner => "Self",
                            _ => "none",
                        }
                    };
                    let rest = |s: &FnSig| -> Vec<Type> {
                        if s.params.is_empty() {
                            Vec::new()
                        } else {
                            s.params[1..].to_vec()
                        }
                    };
                    if sig.is_async || anc_sig.is_async {
                        self.err(
                            m.span,
                            "E102",
                            format!(
                                "`{display}` in class `{name}` cannot override `{anc}::{display}`: async methods take `self` by value and cannot dispatch dynamically"
                            ),
                        );
                    } else if receiver_kind(sig, name) != receiver_kind(anc_sig, &anc)
                        || rest(sig) != rest(anc_sig)
                        || sig.ret != anc_sig.ret
                    {
                        self.err(
                            m.span,
                            "E102",
                            format!(
                                "override `{display}` in class `{name}` does not match `{anc}::{display}`: expected `fn {display}({}) -> {}`, found `fn {display}({}) -> {}`",
                                anc_sig
                                    .params
                                    .iter()
                                    .map(|t| t.display())
                                    .collect::<Vec<_>>()
                                    .join(", "),
                                anc_sig.ret.display(),
                                sig.params
                                    .iter()
                                    .map(|t| t.display())
                                    .collect::<Vec<_>>()
                                    .join(", "),
                                sig.ret.display()
                            ),
                        );
                    } else if receiver_kind(sig, name) == "Self" {
                        self.err(
                            m.span,
                            "E102",
                            format!(
                                "`{display}` in class `{name}` cannot override `{anc}::{display}` with an owning `self: Self` receiver: a virtual method must take `self: &Self` or `self: &mut Self`"
                            ),
                        );
                    }
                }
            }
        }
    }

    fn check_impl_decl(&mut self, im: &ImplDecl) {
        const BUILTIN_OWNERS: &[&str] = &[
            "String",
            "Int",
            "Int8",
            "Int16",
            "Int32",
            "Byte",
            "UInt16",
            "UInt32",
            "UInt64",
            "Float",
            "Float32",
            "Char",
            "Bool",
            "List",
            "Option",
            "Result",
            "Tuple",
            "Fn",
            "Unit",
            "Task",
            "Channel",
            "Generator",
            "CancelToken",
        ];
        let known_type = BUILTIN_OWNERS.contains(&im.type_name.as_str())
            || self.structs.contains_key(&im.type_name)
            || self.enums.contains_key(&im.type_name)
            || self.struct_templates.contains_key(&im.type_name)
            || self.enum_templates.contains_key(&im.type_name);
        if !known_type {
            if self.alias_decls.contains_key(&im.type_name) {
                self.err(
                    im.span,
                    "E101",
                    format!(
                        "cannot `impl` for type alias `{}`; impl for the underlying type",
                        im.type_name
                    ),
                );
            } else {
                self.err(
                    im.span,
                    "E101",
                    format!("unknown type `{}` in `impl`", im.type_name),
                );
            }
        }
        // Resolve method signatures first so trait comparison uses them.
        let mut sigs: HashMap<String, FnSig> = HashMap::new();
        for m in &im.methods {
            if !m.type_params.is_empty() {
                self.err(
                    m.span,
                    "E102",
                    format!(
                        "generic methods are not supported (`{}::{}`)",
                        im.type_name, m.name
                    ),
                );
            }
            self.current_impl = Some(im.type_name.clone());
            self.current_type_params = self.impl_type_params_for(im);
            let params: Vec<Type> = m
                .params
                .iter()
                .map(|(_, t, sp)| {
                    let ty = self.resolve_type(t);
                    self.check_type_refs(*sp, &ty, true, "a parameter type");
                    ty
                })
                .collect();
            let ret = self.resolve_type(&m.ret);
            self.current_type_params = Vec::new();
            self.current_impl = None;
            if self.contains_ref(&ret) {
                self.err(
                    m.span,
                    "E203",
                    format!(
                        "method `{}::{}` cannot return a borrowed value",
                        im.type_name, m.name
                    ),
                );
            }
            self.check_self_param(m.span, &m.params, &params, false);
            // Builtin methods cannot be shadowed.
            let builtin_collision = match im.type_name.as_str() {
                "List" => matches!(
                    m.name.as_str(),
                    "push"
                        | "pop"
                        | "get"
                        | "remove"
                        | "insert"
                        | "clear"
                        | "contains"
                        | "is_empty"
                        | "len"
                ),
                "String" => matches!(
                    m.name.as_str(),
                    "len"
                        | "byte_at"
                        | "slice"
                        | "contains"
                        | "starts_with"
                        | "ends_with"
                        | "trim"
                        | "upper"
                        | "lower"
                        | "repeat"
                        | "is_empty"
                ),
                "Task" => m.name == "join",
                "Channel" => matches!(
                    m.name.as_str(),
                    "send"
                        | "try_send"
                        | "recv"
                        | "try_recv"
                        | "send_cancellable"
                        | "recv_cancellable"
                        | "close"
                        | "is_closed"
                        | "len"
                        | "capacity"
                ),
                "Generator" => matches!(
                    m.name.as_str(),
                    "next" | "take" | "collect" | "close" | "is_closed"
                ),
                "CancelToken" => matches!(m.name.as_str(), "cancel" | "is_cancelled"),
                "Int" | "Int8" | "Int16" | "Int32" | "Byte" | "UInt16" | "UInt32" | "UInt64"
                | "Float" | "Float32" | "Char" => num_method(&m.name).is_some(),
                _ => false,
            };
            if builtin_collision {
                self.err(
                    m.span,
                    "E101",
                    format!(
                        "method `{}` is a builtin of `{}` and cannot be redefined",
                        m.name, im.type_name
                    ),
                );
            }
            if m.is_async {
                self.check_async_params(m.span, &format!("fn {}", m.name), &params);
            }
            sigs.insert(
                m.name.clone(),
                FnSig {
                    params,
                    ret,
                    is_async: m.is_async,
                },
            );
        }

        if let Some(trait_name) = &im.trait_name {
            match self.traits.get(trait_name).cloned() {
                None => {
                    self.err(im.span, "E101", format!("unknown trait `{trait_name}`"));
                }
                Some(tdecl) => {
                    if !self
                        .trait_impls
                        .insert((trait_name.clone(), im.type_name.clone()))
                    {
                        self.err(
                            im.span,
                            "E101",
                            format!("duplicate `impl {trait_name} for {}`", im.type_name),
                        );
                    }
                    let self_ty = self.impl_self_type(&im.type_name, im.span);
                    let mut subst: HashMap<String, Type> = HashMap::new();
                    subst.insert("Self".to_string(), self_ty);
                    for req in &tdecl.methods {
                        match im.methods.iter().find(|m| m.name == req.name) {
                            None => {
                                self.err(
                                    im.span,
                                    "E102",
                                    format!(
                                        "impl {trait_name} for {} is missing method `{}`",
                                        im.type_name, req.name
                                    ),
                                );
                            }
                            Some(m) => {
                                let want_sig = self.trait_method_sig(&tdecl, req);
                                let want = FnSig {
                                    params: want_sig
                                        .params
                                        .iter()
                                        .map(|t| subst_type(t, &subst))
                                        .collect(),
                                    ret: subst_type(&want_sig.ret, &subst),
                                    is_async: want_sig.is_async,
                                };
                                let got = &sigs[&m.name];
                                let self_name_ok = m
                                    .params
                                    .first()
                                    .map(|(n, _, _)| n == "self")
                                    .unwrap_or(false)
                                    == req
                                        .params
                                        .first()
                                        .map(|(n, _, _)| n == "self")
                                        .unwrap_or(false);
                                if !self_name_ok
                                    || want.params != got.params
                                    || want.ret != got.ret
                                    || want.is_async != got.is_async
                                {
                                    self.err(
                                        m.span,
                                        "E102",
                                        format!(
                                            "method `{}` does not match trait `{trait_name}`: expected `{}fn {}({}) -> {}`, found `{}fn {}({}) -> {}`",
                                            m.name,
                                            if want.is_async { "async " } else { "" },
                                            req.name,
                                            want.params.iter().map(|t| t.display()).collect::<Vec<_>>().join(", "),
                                            want.ret.display(),
                                            if got.is_async { "async " } else { "" },
                                            m.name,
                                            got.params.iter().map(|t| t.display()).collect::<Vec<_>>().join(", "),
                                            got.ret.display()
                                        ),
                                    );
                                }
                            }
                        }
                    }
                    for m in &im.methods {
                        if !tdecl.methods.iter().any(|r| r.name == m.name) {
                            self.err(
                                m.span,
                                "E102",
                                format!(
                                    "method `{}` is not declared in trait `{trait_name}`; put it in an inherent `impl {}` block",
                                    m.name, im.type_name
                                ),
                            );
                        }
                    }
                }
            }
        }

        for m in &im.methods {
            let key = format!("{}${}", im.type_name, m.name);
            let has_self = m
                .params
                .first()
                .map(|(n, _, _)| n == "self")
                .unwrap_or(false);
            if self
                .methods
                .insert(
                    (im.type_name.clone(), m.name.clone()),
                    (key.clone(), has_self),
                )
                .is_some()
            {
                let what = if let Some(prop) = m.name.strip_prefix("$get$") {
                    format!(
                        "duplicate getter for property `{prop}` on `{}`",
                        im.type_name
                    )
                } else if let Some(prop) = m.name.strip_prefix("$set$") {
                    format!(
                        "duplicate setter for property `{prop}` on `{}`",
                        im.type_name
                    )
                } else {
                    format!("duplicate method `{}::{}`", im.type_name, m.name)
                };
                self.err(m.span, "E101", what);
            } else {
                self.method_decls
                    .insert((im.type_name.clone(), m.name.clone()), m.clone());
                if let Some(sig) = sigs.remove(&m.name) {
                    self.fns.insert(key, sig);
                }
            }
        }
    }

    /// Getter/setter type agreement for class properties,
    /// including a getter inherited from an ancestor paired
    /// with a setter declared in a subclass (or vice versa).
    fn check_class_property_agreement(&mut self) {
        for name in self.class_order.clone() {
            let mut props: Vec<String> = Vec::new();
            for class in self.class_chain(&name) {
                for m in &self.classes[&class].declared_methods {
                    if m.is_property() {
                        let prop = m.display_name().to_string();
                        if !props.contains(&prop) {
                            props.push(prop);
                        }
                    }
                }
            }
            for prop in props {
                let get = self
                    .lookup_declared_method(&name, &format!("$get${prop}"))
                    .and_then(|(decl, _)| self.fns.get(&format!("{decl}$$get${prop}")).cloned());
                let set = self
                    .lookup_declared_method(&name, &format!("$set${prop}"))
                    .and_then(|(decl, info)| {
                        self.fns
                            .get(&format!("{decl}$$set${prop}"))
                            .cloned()
                            .map(|sig| (info.span, sig))
                    });
                if let (Some(get), Some((span, set))) = (get, set) {
                    if let Some(param) = set.params.get(1) {
                        if *param != get.ret {
                            self.err(
                                span,
                                "E102",
                                format!(
                                    "property `{prop}` getter returns {} but its setter takes {}; they must agree",
                                    get.ret.display(),
                                    param.display()
                                ),
                            );
                        }
                    }
                }
            }
        }
    }

    /// Reject struct/enum types whose size is infinite: a cycle
    /// through fields/variant payloads that does not pass through a
    /// heap indirection (`List`, closure). `Option<Node>` inside
    /// `Node` is such a cycle in YEV, as in Rust without `Box`.
    fn check_infinite_size(&mut self, prog: &Program) {
        fn edges(ty: &Type, out: &mut Vec<String>) {
            match ty {
                Type::Named(n) => out.push(n.clone()),
                Type::Option(t) => edges(t, out),
                Type::Result(a, b) => {
                    edges(a, out);
                    edges(b, out);
                }
                Type::Tuple(ts) => {
                    for t in ts {
                        edges(t, out);
                    }
                }
                _ => {}
            }
        }
        let mut graph: HashMap<String, Vec<String>> = HashMap::new();
        for (name, info) in &self.structs {
            let mut es = Vec::new();
            for (_, t) in &info.fields {
                edges(t, &mut es);
            }
            graph.insert(name.clone(), es);
        }
        for (name, info) in &self.enums {
            let mut es = Vec::new();
            for (_, ts) in &info.variants {
                for t in ts {
                    edges(t, &mut es);
                }
            }
            graph.insert(name.clone(), es);
        }
        // Iterative DFS coloring; report each cycle once.
        #[derive(Clone, Copy, PartialEq)]
        enum Mark {
            Gray,
            Black,
        }
        let mut marks: HashMap<String, Mark> = HashMap::new();
        let mut reported: HashSet<String> = HashSet::new();
        let nodes: Vec<String> = graph.keys().cloned().collect();
        for start in nodes {
            if marks.contains_key(&start) {
                continue;
            }
            // stack of (node, next edge index); path mirrors gray nodes
            let mut stack: Vec<(String, usize)> = vec![(start.clone(), 0)];
            let mut path: Vec<String> = vec![start.clone()];
            marks.insert(start, Mark::Gray);
            while let Some((node, idx)) = stack.last().cloned() {
                let es = graph.get(&node).cloned().unwrap_or_default();
                if idx >= es.len() {
                    marks.insert(node.clone(), Mark::Black);
                    stack.pop();
                    path.retain(|n| n != &node);
                    continue;
                }
                if let Some(top) = stack.last_mut() {
                    top.1 += 1;
                }
                let next = es[idx].clone();
                if !graph.contains_key(&next) {
                    continue;
                }
                match marks.get(&next) {
                    Some(Mark::Gray) => {
                        if reported.insert(next.clone()) {
                            let base = next.split('$').next().unwrap_or(&next);
                            let span = prog
                                .items
                                .iter()
                                .find_map(|i| match i {
                                    Item::Struct(s) if s.name == base => Some(s.span),
                                    Item::Enum(e) if e.name == base => Some(e.span),
                                    _ => None,
                                })
                                .unwrap_or(Span::new(1, 1));
                            let cycle: Vec<String> = path
                                .iter()
                                .skip_while(|n| *n != &next)
                                .map(|n| Type::Named(n.clone()).display())
                                .collect();
                            self.err(
                                span,
                                "E102",
                                format!(
                                    "type `{}` has infinite size ({} -> {}); break the cycle with a `List<...>`",
                                    Type::Named(next.clone()).display(),
                                    cycle.join(" -> "),
                                    Type::Named(next.clone()).display()
                                ),
                            );
                        }
                    }
                    Some(Mark::Black) => {}
                    None => {
                        marks.insert(next.clone(), Mark::Gray);
                        path.push(next.clone());
                        stack.push((next, 0));
                    }
                }
            }
        }
    }

    fn check_const_graph(&mut self, prog: &Program) {
        let decls: HashMap<String, &ConstDecl> = prog
            .items
            .iter()
            .filter_map(|i| match i {
                Item::Const(c) => Some((c.name.clone(), c)),
                _ => None,
            })
            .collect();
        let mut graph: HashMap<String, Vec<String>> = HashMap::new();
        for (name, decl) in &decls {
            let mut refs = Vec::new();
            let mut bound: HashSet<String> = HashSet::new();
            collect_const_refs(&decl.value, &mut bound, &mut refs);
            refs.retain(|r| decls.contains_key(r));
            refs.sort();
            refs.dedup();
            graph.insert(name.clone(), refs);
        }
        // Iterative DFS: cycle detection + dependency depth (the
        // lowering inlines consts, so depth is bounded).
        const MAX_CONST_DEPTH: usize = 128;
        #[derive(Clone, Copy, PartialEq)]
        enum Mark {
            Gray,
            Black,
        }
        let mut marks: HashMap<String, Mark> = HashMap::new();
        let mut depth: HashMap<String, usize> = HashMap::new();
        for start in graph.keys().cloned().collect::<Vec<_>>() {
            if marks.contains_key(&start) {
                continue;
            }
            let mut stack: Vec<(String, usize)> = vec![(start.clone(), 0)];
            let mut path: Vec<String> = vec![start.clone()];
            marks.insert(start, Mark::Gray);
            while let Some((node, idx)) = stack.last().cloned() {
                let es = graph.get(&node).cloned().unwrap_or_default();
                if idx >= es.len() {
                    let d = es
                        .iter()
                        .map(|e| depth.get(e).copied().unwrap_or(0) + 1)
                        .max()
                        .unwrap_or(0);
                    depth.insert(node.clone(), d);
                    if d > MAX_CONST_DEPTH {
                        self.err(
                            decls[&node].span,
                            "E102",
                            format!("const `{node}` depends on a chain deeper than {MAX_CONST_DEPTH} consts"),
                        );
                    }
                    marks.insert(node.clone(), Mark::Black);
                    stack.pop();
                    path.retain(|n| n != &node);
                    continue;
                }
                if let Some(top) = stack.last_mut() {
                    top.1 += 1;
                }
                let next = es[idx].clone();
                match marks.get(&next) {
                    Some(Mark::Gray) => {
                        let cycle: Vec<String> =
                            path.iter().skip_while(|n| *n != &next).cloned().collect();
                        self.err(
                            decls[&next].span,
                            "E102",
                            format!("cyclic const definition: {} -> {next}", cycle.join(" -> ")),
                        );
                        // Mark black to avoid reporting the same cycle again.
                        marks.insert(next.clone(), Mark::Black);
                        depth.insert(next.clone(), 0);
                    }
                    Some(Mark::Black) => {}
                    None => {
                        marks.insert(next.clone(), Mark::Gray);
                        path.push(next.clone());
                        stack.push((next, 0));
                    }
                }
            }
        }
    }

    /// Const initializers are inlined at each use, so they must be
    /// pure constant expressions: no calls, closures, borrows or `?`.
    fn check_const_form(&mut self, e: &Expr) {
        match &e.kind {
            ExprKind::Int(_)
            | ExprKind::Float(_)
            | ExprKind::Num(_)
            | ExprKind::Str(_)
            | ExprKind::Bool(_)
            | ExprKind::Qualified(_) => {}
            ExprKind::Name(name) => {
                if !self.consts.contains_key(name) {
                    self.err(
                        e.span,
                        "E102",
                        format!("`{name}` is not a const; const initializers may only use literals and other consts"),
                    );
                }
            }
            ExprKind::Unary(op, inner) => {
                if matches!(op, UnOp::Ref | UnOp::RefMut) {
                    self.err(e.span, "E203", "const initializer cannot create a borrow");
                }
                self.check_const_form(inner);
            }
            ExprKind::Binary(_, a, b) | ExprKind::Index(a, b) => {
                self.check_const_form(a);
                self.check_const_form(b);
            }
            ExprKind::Field(base, _) => self.check_const_form(base),
            ExprKind::StructLit(_, fields) => {
                for (_, v, _) in fields {
                    self.check_const_form(v);
                }
            }
            ExprKind::ListLit(items) | ExprKind::TupleLit(items) => {
                for i in items {
                    self.check_const_form(i);
                }
            }
            ExprKind::If(cond, then, els) => {
                self.check_const_form(cond);
                self.check_const_block(then);
                self.check_const_block(els);
            }
            ExprKind::Match(scrut, arms) => {
                self.check_const_form(scrut);
                for arm in arms {
                    if let Some(g) = &arm.guard {
                        self.check_const_form(g);
                    }
                    match &arm.body {
                        ArmBody::Expr(e) => self.check_const_form(e),
                        ArmBody::Block(b) => self.check_const_block(b),
                    }
                }
            }
            ExprKind::Block(b) => self.check_const_block(b),
            ExprKind::Call(callee, args) => {
                // Variant construction Option::Some(..) / E::V(..) is a
                // constant; every other call is not.
                let is_variant = matches!(&callee.kind, ExprKind::Qualified(parts)
                    if parts.len() == 2
                        && (parts[0] == "Option" || parts[0] == "Result"
                            || self.enums.contains_key(&parts[0])
                            || self.enum_templates.contains_key(&parts[0])));
                if !is_variant {
                    self.err(
                        e.span,
                        "E102",
                        "const initializer cannot call functions; use a literal or another const",
                    );
                }
                for a in args {
                    self.check_const_form(a);
                }
            }
            ExprKind::GenericCall(_, _, args) => {
                self.err(e.span, "E102", "const initializer cannot call functions");
                for a in args {
                    self.check_const_form(a);
                }
            }
            ExprKind::Lambda { .. } | ExprKind::AsyncLambda { .. } => {
                self.err(e.span, "E102", "const initializer cannot create a closure");
            }
            ExprKind::Await(_) => {
                self.err(e.span, "E204", "const initializer cannot use `await`");
            }
            ExprKind::Defer(_) | ExprKind::Select(_) | ExprKind::Guard { .. } => {
                self.err(
                    e.span,
                    "E102",
                    "const initializer cannot use `defer`/`select`/`guard`",
                );
            }
            ExprKind::Yield(inner) | ExprKind::YieldFrom(inner) => {
                self.err(
                    e.span,
                    "E102",
                    "`yield` is only allowed directly in a `generator fn` body",
                );
                self.check_const_form(inner);
            }
            ExprKind::MacroCall(_, args) => {
                self.err(e.span, "E102", "macro invocation was not expanded");
                for arg in args {
                    self.check_const_form(arg);
                }
            }
            ExprKind::NamedArg(_, inner) => {
                self.err(e.span, "E102", "named argument was not expanded");
                self.check_const_form(inner);
            }
            ExprKind::Try(inner) => {
                self.err(e.span, "E102", "const initializer cannot use `?`");
                self.check_const_form(inner);
            }
        }
    }

    fn check_const_block(&mut self, b: &Block) {
        for stmt in &b.stmts {
            match stmt {
                Stmt::Let { value, .. } | Stmt::LetTuple { value, .. } => {
                    self.check_const_form(value)
                }
                Stmt::Expr(e) => self.check_const_form(e),
                _ => {
                    self.err(
                        b.span,
                        "E102",
                        "only `let` bindings are allowed in a const initializer block",
                    );
                }
            }
        }
        if let Some(tail) = &b.tail {
            self.check_const_form(tail);
        }
    }

    /// Bound monomorphization: simulate the instantiation graph the
    /// lowering will expand, so recursive generic growth
    /// (`f<T>` calling `f<List<T>>`) is a diagnostic, not a hang.
    fn check_instantiation_limit(&mut self) {
        const MAX_INSTANTIATIONS: usize = 256;
        let mut seen: HashSet<String> = HashSet::new();
        let mut queue: Vec<(FnDecl, HashMap<String, Type>)> = Vec::new();
        for (decl, mangled, subst) in self.instantiations.clone() {
            if seen.insert(mangled) {
                queue.push((decl, subst));
            }
        }
        let mut count = seen.len();
        while let Some((decl, subst)) = queue.pop() {
            let mut calls: Vec<(usize, usize)> = Vec::new();
            collect_generic_call_spans_block(&decl.body, &mut calls);
            for span_key in calls {
                let Some((template, arg_tys)) = self.call_instantiations.get(&span_key).cloned()
                else {
                    continue;
                };
                let concrete: Vec<Type> = arg_tys.iter().map(|t| subst_type(t, &subst)).collect();
                if concrete.iter().any(type_contains_param) {
                    continue;
                }
                let mangled = format!(
                    "{}${}",
                    template,
                    concrete.iter().map(type_code).collect::<Vec<_>>().join("$")
                );
                if seen.insert(mangled) {
                    count += 1;
                    if count > MAX_INSTANTIATIONS {
                        self.err(
                            decl.span,
                            "E102",
                            format!(
                                "generic instantiation limit exceeded ({MAX_INSTANTIATIONS}); a generic function is probably instantiating itself with ever-larger types"
                            ),
                        );
                        return;
                    }
                    if let Some(tpl) = self.generic_fns.get(&template).cloned() {
                        let sub: HashMap<String, Type> = tpl
                            .type_params
                            .iter()
                            .map(|(n, _)| n.clone())
                            .zip(concrete)
                            .collect();
                        queue.push((tpl, sub));
                    }
                }
            }
        }
    }

    fn check_fn(&mut self, f: &FnDecl) {
        self.check_fn_as(f, &f.name.clone());
    }

    fn check_fn_as(&mut self, f: &FnDecl, key: &str) {
        let sig = self.fns.get(key).cloned().unwrap_or(FnSig {
            params: Vec::new(),
            ret: Type::Error,
            is_async: f.is_async,
        });
        let saved_key = self.current_fn_key.replace(key.to_string());
        let self_ty = if f
            .params
            .first()
            .map(|(n, _, _)| n == "self")
            .unwrap_or(false)
        {
            sig.params.first().cloned()
        } else {
            None
        };
        let saved_self_ty = std::mem::replace(&mut self.current_self_ty, self_ty);
        let saved_closure_depth = std::mem::replace(&mut self.closure_depth, 0);
        let saved_async = std::mem::replace(&mut self.in_async, f.is_async);
        let saved_defer = std::mem::replace(&mut self.in_defer, 0);
        self.ret_ty = sig.ret.clone();
        self.scopes.push(HashMap::new());
        for ((pname, _, pspan), pty) in f.params.iter().zip(sig.params.iter()) {
            if self.scopes.last().unwrap().contains_key(pname) {
                self.err(*pspan, "E101", format!("duplicate parameter `{pname}`"));
            }
            self.scopes.last_mut().unwrap().insert(
                pname.clone(),
                VarInfo {
                    ty: pty.clone(),
                    mutable: false,
                    moved: false,
                    borrow_of: Vec::new(),
                    captured: false,
                },
            );
        }
        let body_ty = self.check_block(&f.body, None);
        if f.body.tail.is_some() {
            if self.contains_ref(&body_ty) && !self.contains_ref(&sig.ret) {
                self.err(
                    f.body.span,
                    "E203",
                    "cannot return a borrowed value; borrows do not escape their scope",
                );
            } else {
                self.expect_type(f.body.span, &sig.ret, &body_ty, "function return value");
            }
        } else if sig.ret != Type::Unit
            && sig.ret != Type::Error
            && !self.block_always_returns(&f.body)
        {
            self.err(
                f.span,
                "E102",
                format!(
                    "function `{}` may finish without returning {}",
                    f.name,
                    sig.ret.display()
                ),
            );
        }
        self.scopes.pop();
        self.in_async = saved_async;
        self.in_defer = saved_defer;
        self.current_fn_key = saved_key;
        self.current_self_ty = saved_self_ty;
        self.closure_depth = saved_closure_depth;
    }

    fn block_always_returns(&self, block: &Block) -> bool {
        block.stmts.iter().any(|s| self.stmt_always_returns(s))
            || block
                .tail
                .as_ref()
                .is_some_and(|t| self.expr_always_returns(t))
    }

    /// An expression that never falls through: `panic(...)` /
    /// `exit(...)` (type `Never`), a `match` whose every arm
    /// diverges, or a block that always returns.
    fn expr_always_returns(&self, e: &Expr) -> bool {
        match &e.kind {
            ExprKind::Call(callee, _) => matches!(
                &callee.kind,
                ExprKind::Name(name) if name == "panic" || name == "exit"
            ),
            ExprKind::Match(_, arms) => arms.iter().all(|a| match &a.body {
                ArmBody::Block(b) => self.block_always_returns(b),
                ArmBody::Expr(e) => self.expr_always_returns(e),
            }),
            ExprKind::Block(b) => self.block_always_returns(b),
            _ => false,
        }
    }

    fn stmt_always_returns(&self, stmt: &Stmt) -> bool {
        match stmt {
            Stmt::Return(_, _) => true,
            Stmt::If { then, els, .. } => {
                self.block_always_returns(then)
                    && match els {
                        Some(e) => match &**e {
                            StmtOrBlock::Block(b) => self.block_always_returns(b),
                            StmtOrBlock::If(s) => self.stmt_always_returns(s),
                        },
                        None => false,
                    }
            }
            Stmt::Expr(e) => self.expr_always_returns(e),
            _ => false,
        }
    }

    /// Whether `got` may be used where `expected` is required.
    /// Coercions: `&mut T` -> `&T`, a borrowed scalar reads as
    /// the scalar value (`&Int` where `Int` is expected), and
    /// upcasting a class value or reference to an ancestor class
    /// (the object keeps its dynamic type; see
    /// docs/INHERITANCE.md). A borrowed heap value never
    /// implicitly becomes owned, nor vice versa, and there is no
    /// implicit downcast.
    fn type_accepts(&self, expected: &Type, got: &Type) -> bool {
        if expected == got || *expected == Type::Error || *got == Type::Error || *got == Type::Never
        {
            return true;
        }
        if self.is_subtype(got, expected) {
            return true;
        }
        match (expected, got) {
            (e, Type::Ref(_, g)) => {
                e == &**g && matches!(**g, Type::Int | Type::Float | Type::Bool)
            }
            _ => false,
        }
    }

    /// Common type of two branch/element types: the least upper
    /// bound when both are classes (or class references), else
    /// `None` and the caller reports the mismatch.
    pub fn lub_type(&self, a: &Type, b: &Type) -> Option<Type> {
        if a == b {
            return Some(a.clone());
        }
        if self.is_subtype(a, b) {
            return Some(b.clone());
        }
        if self.is_subtype(b, a) {
            return Some(a.clone());
        }
        match (a, b) {
            (Type::Named(x), Type::Named(y)) => self.class_lub(x, y).map(Type::Named),
            (Type::Ref(am, x), Type::Ref(bm, y)) => {
                let inner = self.lub_type(x, y)?;
                Some(Type::Ref(*am && *bm, Box::new(inner)))
            }
            _ => None,
        }
    }

    fn expect_type(&mut self, span: Span, expected: &Type, got: &Type, what: &str) {
        if !self.type_accepts(expected, got) {
            self.err(
                span,
                "E102",
                format!(
                    "type mismatch in {what}: expected {}, found {}",
                    expected.display(),
                    got.display()
                ),
            );
        }
    }

    /// Check one call argument, allowing an existing `&mut` variable
    /// to be reborrowed (not moved) where a reference is expected.
    fn check_arg(&mut self, arg: &Expr, pty: &Type) -> Type {
        let saved = self.reborrow;
        self.reborrow = matches!(pty, Type::Ref(_, _));
        let got = self.check_expr(arg, Some(pty));
        self.reborrow = saved;
        self.expect_type(arg.span, pty, &got, "argument");
        got
    }

    /// All live borrow holders: (holder name, borrowed root, is_mut).
    fn borrow_holders(&self) -> Vec<(String, String, bool)> {
        let mut out = Vec::new();
        for scope in &self.scopes {
            for (name, v) in scope {
                if v.moved {
                    continue;
                }
                for (root, is_mut) in &v.borrow_of {
                    out.push((name.clone(), root.clone(), *is_mut));
                }
            }
        }
        out
    }

    /// Reject a new borrow of `root` that conflicts with a live one.
    fn check_borrow_conflict(
        &mut self,
        span: Span,
        root: &str,
        is_mut: bool,
        ignore_holder: Option<&str>,
    ) {
        for (holder, borrowed, holder_mut) in self.borrow_holders() {
            if borrowed != root || ignore_holder == Some(holder.as_str()) {
                continue;
            }
            if is_mut || holder_mut {
                self.err(
                    span,
                    "E202",
                    format!(
                        "cannot borrow `{root}` {} because it is already borrowed by `{holder}`",
                        if is_mut { "as mutable" } else { "as immutable" }
                    ),
                );
                return;
            }
        }
    }

    /// Borrows that would be *stored* by evaluating `e` as a value:
    /// (root, is_mut, direct) where direct means a fresh `&`/`&mut`.
    fn stored_borrows(&self, e: &Expr) -> Vec<(String, bool, bool)> {
        match &e.kind {
            ExprKind::Unary(op, inner) if matches!(op, UnOp::Ref | UnOp::RefMut) => {
                match root_name(inner) {
                    Some(root) => vec![(root, *op == UnOp::RefMut, true)],
                    None => Vec::new(),
                }
            }
            ExprKind::Name(name) => match self.lookup(name) {
                Some(v) => match v.ty {
                    Type::Ref(is_mut, _) => vec![(name.clone(), is_mut, false)],
                    _ => Vec::new(),
                },
                None => Vec::new(),
            },
            ExprKind::If(_, then, els) => {
                let mut out = self.stored_borrows_block(then);
                out.extend(self.stored_borrows_block(els));
                out
            }
            ExprKind::Match(_, arms) => {
                let mut out = Vec::new();
                for arm in arms {
                    match &arm.body {
                        ArmBody::Expr(e) => out.extend(self.stored_borrows(e)),
                        ArmBody::Block(b) => out.extend(self.stored_borrows_block(b)),
                    }
                }
                out
            }
            ExprKind::Block(b) => self.stored_borrows_block(b),
            ExprKind::Try(inner) | ExprKind::Await(inner) | ExprKind::Yield(inner) => {
                self.stored_borrows(inner)
            }
            ExprKind::TupleLit(items) | ExprKind::ListLit(items) => {
                items.iter().flat_map(|i| self.stored_borrows(i)).collect()
            }
            ExprKind::StructLit(_, fields) => fields
                .iter()
                .flat_map(|(_, v, _)| self.stored_borrows(v))
                .collect(),
            _ => Vec::new(),
        }
    }

    fn stored_borrows_block(&self, b: &Block) -> Vec<(String, bool, bool)> {
        match &b.tail {
            Some(tail) => self.stored_borrows(tail),
            None => Vec::new(),
        }
    }

    /// Roots borrowed by a value being stored in a variable/place.
    fn borrow_roots_of_value(&self, e: &Expr) -> Vec<(String, bool)> {
        fn push(out: &mut Vec<(String, bool)>, root: String, is_mut: bool) {
            if !out.iter().any(|(r, m)| *r == root && *m == is_mut) {
                out.push((root, is_mut));
            }
        }
        let mut out: Vec<(String, bool)> = Vec::new();
        match &e.kind {
            ExprKind::Unary(op, inner) if matches!(op, UnOp::Ref | UnOp::RefMut) => {
                if let Some(root) = root_name(inner) {
                    if let ExprKind::Name(name) = &inner.kind {
                        if let Some(v) = self.lookup(name) {
                            if matches!(v.ty, Type::Ref(_, _)) && !v.borrow_of.is_empty() {
                                for (r, _) in v.borrow_of.clone() {
                                    push(&mut out, r, *op == UnOp::RefMut);
                                }
                                return out;
                            }
                        }
                    }
                    push(&mut out, root, *op == UnOp::RefMut);
                }
            }
            ExprKind::Name(name) => {
                if let Some(v) = self.lookup(name) {
                    if let Type::Ref(is_mut, _) = v.ty {
                        if v.borrow_of.is_empty() {
                            push(&mut out, name.clone(), is_mut);
                        } else {
                            for (r, m) in v.borrow_of.clone() {
                                push(&mut out, r, m);
                            }
                        }
                    }
                }
            }
            ExprKind::If(_, then, els) => {
                for (r, m) in self
                    .borrow_roots_of_block(then)
                    .into_iter()
                    .chain(self.borrow_roots_of_block(els))
                {
                    push(&mut out, r, m);
                }
            }
            ExprKind::Match(_, arms) => {
                for arm in arms {
                    let roots = match &arm.body {
                        ArmBody::Expr(e) => self.borrow_roots_of_value(e),
                        ArmBody::Block(b) => self.borrow_roots_of_block(b),
                    };
                    for (r, m) in roots {
                        push(&mut out, r, m);
                    }
                }
            }
            ExprKind::Block(b) => {
                for (r, m) in self.borrow_roots_of_block(b) {
                    push(&mut out, r, m);
                }
            }
            ExprKind::Try(inner) | ExprKind::Await(inner) => {
                for (r, m) in self.borrow_roots_of_value(inner) {
                    push(&mut out, r, m);
                }
            }
            _ => {}
        }
        out
    }

    fn borrow_roots_of_block(&self, b: &Block) -> Vec<(String, bool)> {
        match &b.tail {
            Some(tail) => self.borrow_roots_of_value(tail),
            None => Vec::new(),
        }
    }

    fn resolve_borrow_root(&self, name: &str, is_mut: bool) -> Vec<(String, bool)> {
        match self.lookup(name) {
            Some(v) if matches!(v.ty, Type::Ref(_, _)) && !v.borrow_of.is_empty() => v
                .borrow_of
                .iter()
                .map(|(r, _)| (r.clone(), is_mut))
                .collect(),
            _ => vec![(name.to_string(), is_mut)],
        }
    }

    /// Sibling expressions whose borrows would coexist (tuple/list/
    /// struct elements, call arguments) must not conflict.
    fn check_simultaneous_borrows(&mut self, span: Span, children: &[&Expr]) {
        let sets: Vec<Vec<(String, bool, bool)>> =
            children.iter().map(|c| self.stored_borrows(c)).collect();
        for set in &sets {
            for (root, is_mut, direct) in set {
                if *direct {
                    self.check_borrow_conflict(span, root, *is_mut, None);
                }
            }
        }
        for i in 0..sets.len() {
            for j in (i + 1)..sets.len() {
                for (r1, m1, _) in &sets[i] {
                    for (r2, m2, _) in &sets[j] {
                        let roots1 = self.resolve_borrow_root(r1, *m1);
                        let roots2 = self.resolve_borrow_root(r2, *m2);
                        for (a, am) in &roots1 {
                            for (b, bm) in &roots2 {
                                if a == b && (*am || *bm) {
                                    self.err(
                                        span,
                                        "E202",
                                        format!(
                                            "conflicting borrows of `{a}` used at the same time"
                                        ),
                                    );
                                    return;
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    /// A mutating operation on `base` requires a mutable owned
    /// variable or a `&mut`, never a shared borrow or immutable
    /// binding, and not while another borrow is live.
    fn check_mutable_base(&mut self, span: Span, base: &Expr, base_ty: &Type, what: &str) {
        if let Some(prop) = self.place_property(base) {
            self.err(
                span,
                "E104",
                format!(
                    "cannot {what} through computed property `{prop}`; the getter returns a fresh value, so the change would be lost — assign `{prop}` itself (through its setter) or copy it to a variable first"
                ),
            );
            return;
        }
        if matches!(base_ty, Type::Ref(false, _)) {
            self.err(
                span,
                "E104",
                format!(
                    "cannot {what} through a shared borrow `&{}`",
                    base_ty.deref().display()
                ),
            );
            return;
        }
        let Some(root) = root_name(base) else {
            return;
        };
        let Some(v) = self.lookup(&root) else {
            return;
        };
        match &v.ty {
            Type::Ref(false, _) => {
                self.err(
                    span,
                    "E104",
                    format!("cannot {what} through shared borrow `{root}`"),
                );
            }
            Type::Ref(true, _) => {
                let owners: Vec<String> = if v.borrow_of.is_empty() {
                    vec![root.clone()]
                } else {
                    v.borrow_of.iter().map(|(r, _)| r.clone()).collect()
                };
                for (holder, borrowed, _) in self.borrow_holders() {
                    if holder != root && (owners.contains(&borrowed) || borrowed == root) {
                        self.err(
                            span,
                            "E202",
                            format!("cannot {what} through `{root}` while `{borrowed}` is borrowed by `{holder}`"),
                        );
                        return;
                    }
                }
            }
            _ => {
                if !v.mutable {
                    self.err(
                        span,
                        "E104",
                        format!("cannot {what} on immutable `{root}`; declare it with `var`"),
                    );
                    return;
                }
                for (holder, borrowed, _) in self.borrow_holders() {
                    if borrowed == root {
                        self.err(
                            span,
                            "E202",
                            format!("cannot {what} on `{root}` while it is borrowed by `{holder}`"),
                        );
                        return;
                    }
                }
            }
        }
    }

    fn lookup(&self, name: &str) -> Option<VarInfo> {
        for scope in self.scopes.iter().rev() {
            if let Some(v) = scope.get(name) {
                return Some(v.clone());
            }
        }
        None
    }

    fn lookup_mut(&mut self, name: &str) -> Option<&mut VarInfo> {
        for scope in self.scopes.iter_mut().rev() {
            if scope.contains_key(name) {
                return scope.get_mut(name);
            }
        }
        None
    }

    fn declare(&mut self, name: &str, info: VarInfo, span: Span) {
        if self.scopes.last().unwrap().contains_key(name) {
            self.err(
                span,
                "E101",
                format!("duplicate name `{name}` in this scope"),
            );
        }
        self.scopes
            .last_mut()
            .unwrap()
            .insert(name.to_string(), info);
    }

    fn active_borrows(&self) -> HashMap<String, (bool, usize)> {
        let mut map: HashMap<String, (bool, usize)> = HashMap::new();
        for (_, root, is_mut) in self.borrow_holders() {
            let e = map.entry(root).or_insert((false, 0));
            e.0 = e.0 || is_mut;
            e.1 += 1;
        }
        map
    }

    fn snapshot_moved(&self) -> HashMap<String, bool> {
        let mut map = HashMap::new();
        for scope in &self.scopes {
            for (name, v) in scope {
                map.insert(name.clone(), v.moved);
            }
        }
        map
    }

    fn restore_moved(&mut self, snap: &HashMap<String, bool>) {
        for scope in &mut self.scopes {
            for (name, v) in scope.iter_mut() {
                if let Some(m) = snap.get(name) {
                    v.moved = *m;
                }
            }
        }
    }

    fn merge_moved(&mut self, a: &HashMap<String, bool>, b: &HashMap<String, bool>) {
        for scope in &mut self.scopes {
            for (name, v) in scope.iter_mut() {
                let ma = a.get(name).copied().unwrap_or(v.moved);
                let mb = b.get(name).copied().unwrap_or(v.moved);
                v.moved = ma || mb;
            }
        }
    }

    fn check_block(&mut self, block: &Block, expected: Option<&Type>) -> Type {
        self.scopes.push(HashMap::new());
        self.defer_frames.push(HashSet::new());
        for stmt in &block.stmts {
            self.check_stmt(stmt);
        }
        let ty = match &block.tail {
            Some(tail) => self.check_expr(tail, expected),
            None => {
                if block.stmts.iter().any(|s| self.stmt_always_returns(s)) {
                    Type::Never
                } else {
                    Type::Unit
                }
            }
        };
        self.defer_frames.pop();
        self.scopes.pop();
        ty
    }

    /// `defer { ... }`: the body is checked where it is written
    /// (only names declared before the defer are visible), but it
    /// runs at scope exit. It may read/mutate enclosing variables;
    /// it may not move a non-Copy enclosing variable out (the move
    /// would happen after later code, including the return value,
    /// has already used it), and later code may not move a variable
    /// the defer reads. Checker state is restored afterwards: the
    /// defer has no effect on the code that follows it textually.
    fn check_defer(&mut self, _span: Span, block: &Block) {
        let mut bound: HashSet<String> = HashSet::new();
        let mut free: Vec<String> = Vec::new();
        collect_free_block(block, &mut bound, &mut free);
        let saved_scopes = self.scopes.clone();
        let before_moved: Vec<Vec<(String, bool)>> = self
            .scopes
            .iter()
            .map(|scope| scope.iter().map(|(n, v)| (n.clone(), v.moved)).collect())
            .collect();
        self.in_defer += 1;
        self.check_block(block, None);
        self.in_defer -= 1;
        for (idx, scope) in before_moved.iter().enumerate() {
            for (name, was_moved) in scope {
                if *was_moved {
                    continue;
                }
                let now_moved = self
                    .scopes
                    .get(idx)
                    .and_then(|sc| sc.get(name))
                    .map(|v| v.moved)
                    .unwrap_or(false);
                if now_moved {
                    self.err(
                        block.span,
                        "E201",
                        format!(
                            "`defer` cannot move `{name}` out of its scope; it runs at scope exit, after the value may already have been used or returned"
                        ),
                    );
                }
            }
        }
        self.scopes = saved_scopes;
        if let Some(frame) = self.defer_frames.last_mut() {
            frame.extend(free);
        }
    }

    fn block_diverges(&self, block: &Block) -> bool {
        block.stmts.iter().any(|s| self.stmt_diverges(s))
    }

    fn stmt_diverges(&self, stmt: &Stmt) -> bool {
        match stmt {
            Stmt::Return(_, _) | Stmt::Break(_, _) | Stmt::Continue(_, _) => true,
            Stmt::If { then, els, .. } => {
                self.block_diverges(then)
                    && match els {
                        Some(e) => match &**e {
                            StmtOrBlock::Block(b) => self.block_diverges(b),
                            StmtOrBlock::If(s) => self.stmt_diverges(s),
                        },
                        None => false,
                    }
            }
            Stmt::Expr(e) => match &e.kind {
                ExprKind::Match(_, arms) => arms.iter().all(|a| match &a.body {
                    ArmBody::Block(b) => self.block_diverges(b),
                    ArmBody::Expr(_) => false,
                }),
                ExprKind::Guard { els, .. } => self.block_diverges(els),
                _ => false,
            },
            _ => false,
        }
    }

    /// `guard cond else { ... }`: else must diverge, so code after
    /// the guard can rely on `cond`.
    fn check_guard(&mut self, span: Span, cond: &Expr, els: &Block) {
        let ct = self.check_expr(cond, Some(&Type::Bool));
        self.expect_type(cond.span, &Type::Bool, &ct, "guard condition");
        let before = self.snapshot_moved();
        self.check_block(els, None);
        if !self.block_diverges(els) {
            self.err(
                span,
                "E102",
                "`guard` else block must exit the scope (`return`, `break` or `continue`)",
            );
        }
        // The else path diverges; fallthrough keeps the pre-guard
        // moved state.
        self.restore_moved(&before);
    }

    /// `select { v = ch.recv() => { ... } timeout(ms) => { ... }
    /// default => { ... } }`: exactly one arm runs. The binding is
    /// `Option<T>` (`None` = closed and drained).
    fn check_select(&mut self, span: Span, arms: &[SelectArm]) {
        let timeouts = arms
            .iter()
            .filter(|a| matches!(a.kind, SelectArmKind::Timeout(_)))
            .count();
        let defaults = arms
            .iter()
            .filter(|a| matches!(a.kind, SelectArmKind::Default))
            .count();
        if timeouts > 1 {
            self.err(
                span,
                "E102",
                "`select` takes at most one `timeout(...)` arm",
            );
        }
        if defaults > 1 {
            self.err(span, "E102", "`select` takes at most one `default` arm");
        }
        if timeouts > 0 && defaults > 0 {
            self.err(
                span,
                "E102",
                "`select` cannot have both `timeout(...)` and `default`: `default` fires on the first poll, so the timeout could never fire",
            );
        }
        // Channel/timeout expressions are evaluated once, on entry.
        let mut binding_tys: Vec<Option<Type>> = Vec::new();
        for arm in arms {
            match &arm.kind {
                SelectArmKind::Recv { channel, .. } => {
                    let ct = self.check_expr_borrowed(channel);
                    let elem = match ct.deref() {
                        Type::Named(name) => match Self::channel_elem(&name) {
                            Some(elem) => elem,
                            None => {
                                self.err(
                                    channel.span,
                                    "E102",
                                    format!(
                                        "select arm must receive from a `Channel<T>`, found {}",
                                        ct.display()
                                    ),
                                );
                                Type::Error
                            }
                        },
                        Type::Error => Type::Error,
                        other => {
                            self.err(
                                channel.span,
                                "E102",
                                format!(
                                    "select arm must receive from a `Channel<T>`, found {}",
                                    other.display()
                                ),
                            );
                            Type::Error
                        }
                    };
                    binding_tys.push(Some(Type::Option(Box::new(elem))));
                }
                SelectArmKind::Timeout(ms) => {
                    let mt = self.check_expr(ms, Some(&Type::Int));
                    self.expect_type(ms.span, &Type::Int, &mt, "select timeout (milliseconds)");
                    binding_tys.push(None);
                }
                SelectArmKind::Default => binding_tys.push(None),
            }
        }
        let before = self.snapshot_moved();
        let mut merged: Option<HashMap<String, bool>> = None;
        for (arm, binding_ty) in arms.iter().zip(binding_tys.iter()) {
            self.restore_moved(&before);
            self.scopes.push(HashMap::new());
            if let (
                SelectArmKind::Recv {
                    binding: Some(name),
                    ..
                },
                Some(ty),
            ) = (&arm.kind, binding_ty)
            {
                self.declare(
                    name,
                    VarInfo {
                        ty: ty.clone(),
                        mutable: false,
                        moved: false,
                        borrow_of: Vec::new(),
                        captured: false,
                    },
                    arm.span,
                );
            }
            self.check_block(&arm.body, None);
            self.scopes.pop();
            let after = self.snapshot_moved();
            merged = Some(match merged {
                None => after,
                Some(mut m) => {
                    for (name, moved) in after {
                        let entry = m.entry(name).or_insert(false);
                        *entry = *entry || moved;
                    }
                    m
                }
            });
        }
        if let Some(m) = merged {
            self.restore_moved(&m);
        }
    }

    fn push_loop_label(&mut self, label: &Option<String>, span: Span) {
        if let Some(name) = label {
            if self
                .loop_labels
                .iter()
                .any(|l| l.as_deref() == Some(name.as_str()))
            {
                self.err(
                    span,
                    "E101",
                    format!(
                        "duplicate loop label `{name}`; an enclosing loop already uses it (rename one of them)"
                    ),
                );
            }
        }
        self.loop_labels.push(label.clone());
    }

    fn check_stmt(&mut self, stmt: &Stmt) {
        match stmt {
            Stmt::Let {
                name,
                span,
                mutable,
                ty,
                value,
            } => {
                let declared = ty.as_ref().map(|t| self.resolve_type(t));
                let got = self.check_expr(value, declared.as_ref());
                if let Some(d) = &declared {
                    self.expect_type(value.span, d, &got, "initializer");
                }
                let final_ty = declared.unwrap_or(got);
                self.check_type_refs(*span, &final_ty, true, "a variable type");
                let borrow_of = self.borrow_roots_of_value(value);
                for (root, is_mut) in &borrow_of {
                    self.check_borrow_conflict(*span, root, *is_mut, None);
                }
                self.declare(
                    name,
                    VarInfo {
                        ty: final_ty,
                        mutable: *mutable,
                        moved: false,
                        borrow_of,
                        captured: false,
                    },
                    *span,
                );
            }
            Stmt::Assign {
                place,
                value,
                span,
                compound,
            } => {
                let place_ty = self.check_place(place, *span);
                if compound.is_some() {
                    if let ExprKind::Field(base, field) = &place.kind {
                        if let Some(bt) = self.guess_type(base) {
                            if !self.is_real_field(&bt, field)
                                && self.property_sig(&bt, field, true).is_some()
                                && self.property_sig(&bt, field, false).is_none()
                            {
                                self.err(
                                    *span,
                                    "E104",
                                    format!(
                                        "compound assignment to write-only property `{field}` needs a getter to read the current value"
                                    ),
                                );
                            }
                        }
                    }
                }
                if compound.is_some() {
                    // `place op= value` reads value; a borrowed String
                    // is copied by concatenation, so &String is fine.
                    let expected = place_ty.deref();
                    let got = self.check_expr(value, Some(&expected));
                    self.expect_type(value.span, &expected, &got.deref(), "assignment");
                } else {
                    let got = self.check_expr(value, Some(&place_ty));
                    self.expect_type(value.span, &place_ty, &got, "assignment");
                }
                if let Some(op) = compound {
                    let base = place_ty.deref();
                    let ok = match op {
                        BinOp::Add => base.is_numeric() || base == Type::Str,
                        BinOp::Sub | BinOp::Mul | BinOp::Div | BinOp::Mod => base.is_numeric(),
                        BinOp::BitAnd | BinOp::BitOr | BinOp::BitXor | BinOp::Shl | BinOp::Shr => {
                            base.is_integer()
                        }
                        _ => false,
                    };
                    if !ok && base != Type::Error {
                        self.err(
                            *span,
                            "E102",
                            format!(
                                "compound assignment `{}` is not defined for {}",
                                op.symbol(),
                                base.display()
                            ),
                        );
                    }
                }
                if let ExprKind::Name(name) = &place.kind {
                    if compound.is_none() {
                        let roots = self.borrow_roots_of_value(value);
                        for (root, is_mut) in &roots {
                            self.check_borrow_conflict(*span, root, *is_mut, Some(name));
                        }
                        if let Some(v) = self.lookup_mut(name) {
                            v.moved = false;
                            v.borrow_of = roots;
                        }
                    } else if let Some(v) = self.lookup_mut(name) {
                        v.moved = false;
                    }
                }
            }
            Stmt::Return(value, span) => {
                if self.in_defer > 0 {
                    self.err(
                        *span,
                        "E102",
                        "`return` is not allowed inside `defer`; the defer runs while the scope is already exiting",
                    );
                }
                match value {
                    Some(e) => {
                        let expected = self.ret_ty.clone();
                        let got = self.check_expr(e, Some(&expected));
                        if self.contains_ref(&got) {
                            self.err(
                                e.span,
                                "E203",
                                "cannot return a borrowed value; borrows do not escape their scope",
                            );
                        } else {
                            self.expect_type(e.span, &expected, &got, "return value");
                        }
                    }
                    None => {
                        if self.ret_ty != Type::Unit && self.ret_ty != Type::Error {
                            self.err(
                                *span,
                                "E102",
                                format!(
                                    "`return;` in function returning {}",
                                    self.ret_ty.display()
                                ),
                            );
                        }
                    }
                }
            }
            Stmt::Break(label, span) | Stmt::Continue(label, span) => {
                if self.in_defer > 0 {
                    self.err(
                        *span,
                        "E102",
                        "`break`/`continue` is not allowed inside `defer`; the defer runs while the scope is already exiting",
                    );
                }
                match label {
                    Some(name) => {
                        if !self
                            .loop_labels
                            .iter()
                            .any(|l| l.as_deref() == Some(name.as_str()))
                        {
                            self.err(
                                *span,
                                "E101",
                                format!(
                                    "unknown loop label `{name}`; label the loop as `{name}: while ...` (labels do not cross closure boundaries)"
                                ),
                            );
                        }
                    }
                    None => {
                        if self.loop_depth == 0 {
                            self.err(*span, "E002", "`break`/`continue` outside a loop");
                        }
                    }
                }
            }
            Stmt::If {
                cond, then, els, ..
            } => {
                let ct = self.check_expr(cond, Some(&Type::Bool));
                self.expect_type(cond.span, &Type::Bool, &ct, "if condition");
                let before = self.snapshot_moved();
                self.check_block(then, None);
                let after_then = self.snapshot_moved();
                self.restore_moved(&before);
                if let Some(els) = els {
                    match &**els {
                        StmtOrBlock::Block(b) => {
                            self.check_block(b, None);
                        }
                        StmtOrBlock::If(s) => self.check_stmt(s),
                    }
                }
                let after_else = self.snapshot_moved();
                self.merge_moved(&after_then, &after_else);
            }
            Stmt::While {
                cond,
                body,
                label,
                span,
                ..
            } => {
                let before = self.snapshot_moved();
                self.loop_depth += 1;
                self.push_loop_label(label, *span);
                let ct = self.check_expr(cond, Some(&Type::Bool));
                self.expect_type(cond.span, &Type::Bool, &ct, "while condition");
                self.check_block(body, None);
                let after_first = self.snapshot_moved();
                // Second pass over condition + body: catches moves in
                // the condition and use-after-move across iterations.
                let err_len = self.errors.len();
                let ct = self.check_expr(cond, Some(&Type::Bool));
                self.expect_type(cond.span, &Type::Bool, &ct, "while condition");
                self.check_block(body, None);
                let new_errors: Vec<Diagnostic> = self
                    .errors
                    .drain(err_len..)
                    .filter(|d| d.code == "E201" || d.code == "E202")
                    .collect();
                self.errors.extend(new_errors);
                self.loop_depth -= 1;
                self.loop_labels.pop();
                self.restore_moved(&before);
                let current = self.snapshot_moved();
                self.merge_moved(&current, &after_first);
            }
            Stmt::For {
                name,
                span,
                from,
                to,
                inclusive: _,
                body,
                label,
                ..
            } => {
                let ft = self.check_expr(from, None).deref();
                if !ft.is_integer() && ft != Type::Char && ft != Type::Error {
                    self.err(
                        from.span,
                        "E102",
                        format!(
                            "range start must be an integer type or Char, found {}",
                            ft.display()
                        ),
                    );
                }
                let tt = self.check_expr(to, Some(&ft));
                self.expect_type(to.span, &ft, &tt, "range end");
                let var_ty = if ft.is_integer() || ft == Type::Char {
                    ft
                } else {
                    Type::Int
                };
                self.loop_depth += 1;
                self.push_loop_label(label, *span);
                for pass in 0..2 {
                    self.scopes.push(HashMap::new());
                    self.declare(
                        name,
                        VarInfo {
                            ty: var_ty.clone(),
                            mutable: false,
                            moved: false,
                            borrow_of: Vec::new(),
                            captured: false,
                        },
                        *span,
                    );
                    let err_len = self.errors.len();
                    self.check_block(body, None);
                    if pass == 1 {
                        let new_errors: Vec<Diagnostic> = self
                            .errors
                            .drain(err_len..)
                            .filter(|d| d.code == "E201" || d.code == "E202")
                            .collect();
                        self.errors.extend(new_errors);
                    }
                    self.scopes.pop();
                }
                self.loop_depth -= 1;
                self.loop_labels.pop();
            }
            Stmt::ForEach {
                name,
                span,
                iter,
                body,
                label,
                ..
            } => {
                let it = self.check_expr_borrowed(iter);
                let generator_elem = match it.deref() {
                    Type::Named(ref n) => Self::generator_elem(n),
                    _ => None,
                };
                let elem = match it.deref() {
                    Type::List(e) => *e,
                    Type::Str => Type::Int,
                    Type::Error => Type::Error,
                    _ if generator_elem.is_some() => generator_elem.clone().unwrap(),
                    other => {
                        self.err(
                            *span,
                            "E102",
                            format!("cannot iterate over {}", other.display()),
                        );
                        Type::Error
                    }
                };
                if generator_elem.is_some() {
                    // Iterating a lazy generator consumes it: the
                    // loop drives `next()` to exhaustion, or
                    // closes and joins the producer on an early
                    // `break`/`return`. Elements are owned values
                    // fresh from `next()`, so they need not be Copy.
                    if matches!(it, Type::Ref(_, _)) {
                        self.err(
                            *span,
                            "E202",
                            "cannot iterate a generator through a borrowed value; iterate the owned generator (or drive it with `next()` through `&mut`)",
                        );
                    }
                    if let Some(root) = root_name(iter) {
                        if let Some(v) = self.lookup(&root) {
                            if v.captured {
                                self.err(
                                    *span,
                                    "E201",
                                    format!(
                                        "cannot move captured generator `{root}` out of a closure"
                                    ),
                                );
                            }
                            if self.active_borrows().contains_key(&root) {
                                self.err(
                                    *span,
                                    "E202",
                                    format!("cannot iterate `{root}` while it is borrowed"),
                                );
                            }
                        }
                        if let Some(v) = self.lookup_mut(&root) {
                            v.moved = true;
                        }
                    }
                }
                let is_task = generator_elem.is_none()
                    && matches!(&elem, Type::Named(n) if n.starts_with("Task$"));
                if is_task {
                    if matches!(it, Type::Ref(_, _)) {
                        self.err(
                            *span,
                            "E202",
                            "cannot join tasks through a borrowed list; iterate the owned list",
                        );
                    }
                    if let Some(root) = root_name(iter) {
                        if let Some(v) = self.lookup_mut(&root) {
                            v.moved = true;
                        }
                    }
                } else if generator_elem.is_none() && !self.is_copy(&elem) && elem != Type::Error {
                    self.err(*span, "E201", "for-each element must be Copy in this version; iterate by index to move elements (a `Generator<T>` yields owned elements and has no such restriction)");
                }
                self.loop_depth += 1;
                self.push_loop_label(label, *span);
                for pass in 0..2 {
                    self.scopes.push(HashMap::new());
                    self.declare(
                        name,
                        VarInfo {
                            ty: elem.clone(),
                            mutable: false,
                            moved: false,
                            borrow_of: Vec::new(),
                            captured: false,
                        },
                        *span,
                    );
                    let err_len = self.errors.len();
                    self.check_block(body, None);
                    if pass == 1 {
                        let new_errors: Vec<Diagnostic> = self
                            .errors
                            .drain(err_len..)
                            .filter(|d| d.code == "E201" || d.code == "E202")
                            .collect();
                        self.errors.extend(new_errors);
                    }
                    self.scopes.pop();
                }
                self.loop_depth -= 1;
                self.loop_labels.pop();
            }
            Stmt::LetTuple {
                names,
                span,
                mutable,
                value,
            } => {
                let vt = self.check_expr(value, None);
                match vt {
                    Type::Tuple(ts) => {
                        if ts.len() != names.len() {
                            self.err(
                                *span,
                                "E102",
                                format!(
                                    "tuple has {} element(s), pattern binds {}",
                                    ts.len(),
                                    names.len()
                                ),
                            );
                        }
                        let mut seen: HashSet<&str> = HashSet::new();
                        for (n, t) in names.iter().zip(ts.iter()) {
                            if n != "_" {
                                if !seen.insert(n.as_str()) {
                                    self.err(
                                        *span,
                                        "E101",
                                        format!("duplicate name `{n}` in tuple pattern"),
                                    );
                                }
                                self.check_type_refs(*span, t, false, "a tuple element");
                                self.declare(
                                    n,
                                    VarInfo {
                                        ty: t.clone(),
                                        mutable: *mutable,
                                        moved: false,
                                        borrow_of: Vec::new(),
                                        captured: false,
                                    },
                                    *span,
                                );
                            }
                        }
                    }
                    Type::Error => {}
                    other => self.err(
                        *span,
                        "E102",
                        format!("cannot destructure {} as a tuple", other.display()),
                    ),
                }
            }
            Stmt::Expr(e) => match &e.kind {
                ExprKind::Defer(block) => self.check_defer(e.span, block),
                ExprKind::Select(arms) => self.check_select(e.span, arms),
                ExprKind::Guard { cond, els } => self.check_guard(e.span, cond, els),
                _ => {
                    self.discard_stmt = true;
                    self.check_expr(e, None);
                    self.discard_stmt = false;
                }
            },
        }
    }

    /// The class whose method body is being checked, when
    /// `super` is usable there: (current class, parent class).
    /// A local variable named `super` shadows the keyword form
    /// (contextual keyword compatibility).
    fn super_context(&self) -> Option<(String, String)> {
        if self.lookup("super").is_some() || self.closure_depth > 0 {
            return None;
        }
        let current = self.current_impl.clone()?;
        let parent = self.classes.get(&current)?.parent.clone()?;
        Some((current, parent))
    }

    fn is_super_base(&self, base: &Expr) -> bool {
        matches!(&base.kind, ExprKind::Name(n) if n == "super") && self.lookup("super").is_none()
    }

    /// Type of the `super` receiver: the parent class with the
    /// current method's receiver kind (`&Parent`/`&mut Parent`,
    /// or owned `Parent` inside an owning-`self` method, where
    /// only field reads make sense).
    fn super_receiver_type(&mut self, span: Span) -> Type {
        match self.super_context() {
            Some((_, parent)) => match &self.current_self_ty {
                Some(Type::Ref(m, _)) => Type::Ref(*m, Box::new(Type::Named(parent))),
                Some(_) => Type::Named(parent),
                None => {
                    self.err(
                        span,
                        "E102",
                        "`super` is only available inside a method with a `self` receiver",
                    );
                    Type::Error
                }
            },
            None => {
                if self.closure_depth > 0 && self.current_impl.is_some() {
                    self.err(
                        span,
                        "E102",
                        "`super` cannot be used inside a closure; call the parent method outside the closure and capture the result",
                    );
                } else {
                    self.err(
                        span,
                        "E102",
                        "`super` is only available inside a method of a class that extends another class",
                    );
                }
                Type::Error
            }
        }
    }

    fn check_place(&mut self, place: &Expr, span: Span) -> Type {
        match &place.kind {
            ExprKind::Name(name) => match self.lookup(name) {
                Some(v) => {
                    if !v.mutable {
                        self.err(span, "E104", format!("cannot assign to immutable `{name}`"));
                    }
                    if self.active_borrows().contains_key(name) {
                        self.err(
                            span,
                            "E202",
                            format!("cannot assign to `{name}` while it is borrowed"),
                        );
                    }
                    v.ty
                }
                None => {
                    if self.consts.contains_key(name) {
                        self.err(span, "E104", format!("cannot assign to const `{name}`"));
                        self.consts[name].clone()
                    } else {
                        self.err(span, "E101", format!("unknown name `{name}`"));
                        Type::Error
                    }
                }
            },
            ExprKind::Field(base, field) => {
                if self.is_super_base(base) {
                    let bt = self.super_receiver_type(span);
                    if matches!(bt, Type::Ref(false, _)) {
                        self.err(
                            span,
                            "E104",
                            "cannot assign through `super` in a `&self` method; take `self: &mut Self`",
                        );
                    }
                    return self.field_type(span, &bt, field);
                }
                let bt = self.check_expr_borrowed(base);
                self.check_mutable_base(span, base, &bt, "assign to a field");
                if self.is_real_field(&bt, field) {
                    return self.field_type(span, &bt, field);
                }
                if let Some((decl_owner, _, sig)) = self.property_sig(&bt, field, true) {
                    if let Some((_, decl)) =
                        self.lookup_declared_method(&decl_owner, &format!("$set${field}"))
                    {
                        self.check_visibility(
                            span,
                            decl.vis,
                            &decl_owner,
                            &format!("property `{field}`"),
                        );
                    }
                    self.check_deprecated(
                        span,
                        &format!("{decl_owner}$$set${field}"),
                        &format!("property `{field}`"),
                    );
                    return sig.params.get(1).cloned().unwrap_or(Type::Error);
                }
                if self.property_sig(&bt, field, false).is_some() {
                    self.err(
                        span,
                        "E104",
                        format!(
                            "property `{field}` is read-only (it has a getter but no setter); add `set {field}(value: ...)` to make it writable"
                        ),
                    );
                    return Type::Error;
                }
                self.field_type(span, &bt, field)
            }
            ExprKind::Index(base, idx) => {
                let bt = self.check_expr_borrowed(base);
                self.check_mutable_base(span, base, &bt, "assign to an element");
                let it = self.check_expr(idx, Some(&Type::Int));
                self.expect_type(idx.span, &Type::Int, &it, "index");
                match bt.deref() {
                    Type::List(elem) => *elem,
                    Type::Error => Type::Error,
                    other => {
                        self.err(span, "E102", format!("cannot index {}", other.display()));
                        Type::Error
                    }
                }
            }
            _ => {
                self.err(span, "E002", "invalid assignment target");
                Type::Error
            }
        }
    }

    /// Read type of `base.field`: a real field, or a computed
    /// property's getter return type. A setter-only property is
    /// write-only and reading it is E104.
    fn field_type(&mut self, span: Span, base: &Type, field: &str) -> Type {
        if let Type::Tuple(ts) = base.deref() {
            return match field.parse::<usize>() {
                Ok(i) if i < ts.len() => ts[i].clone(),
                _ => {
                    self.err(span, "E101", format!("tuple has no element `.{field}`"));
                    Type::Error
                }
            };
        }
        if let Some(t) = self.real_field_type(base, field) {
            if let Type::Named(owner) = base.deref() {
                if let Some((declaring, finfo)) = self.lookup_field(&owner, field) {
                    self.check_visibility(span, finfo.vis, &declaring, &format!("field `{field}`"));
                }
            }
            return t;
        }
        if let Some((decl_owner, _, sig)) = self.property_sig(base, field, false) {
            if let Some((_, decl)) =
                self.lookup_declared_method(&decl_owner, &format!("$get${field}"))
            {
                self.check_visibility(span, decl.vis, &decl_owner, &format!("property `{field}`"));
            }
            self.check_deprecated(
                span,
                &format!("{decl_owner}$$get${field}"),
                &format!("property `{field}`"),
            );
            return sig.ret;
        }
        if self.property_sig(base, field, true).is_some() {
            self.err(
                span,
                "E104",
                format!(
                    "property `{field}` is write-only (it has a setter but no getter); add `get {field} -> ...` to make it readable"
                ),
            );
            return Type::Error;
        }
        match base.deref() {
            Type::Named(name) => {
                if self.structs.contains_key(&name) {
                    self.err(
                        span,
                        "E101",
                        format!("struct `{name}` has no field or property `{field}`"),
                    );
                } else if self.enums.contains_key(&name) {
                    self.err(
                        span,
                        "E101",
                        format!("enum `{name}` has no property `{field}`"),
                    );
                } else {
                    self.err(span, "E102", format!("`{name}` is not a struct"));
                }
                Type::Error
            }
            Type::Error => Type::Error,
            other => {
                self.err(
                    span,
                    "E102",
                    format!("{} has no fields or properties", other.display()),
                );
                Type::Error
            }
        }
    }

    fn real_field_type(&self, base: &Type, field: &str) -> Option<Type> {
        if let Type::Named(name) = base.deref() {
            if let Some(info) = self.structs.get(&name) {
                return info
                    .fields
                    .iter()
                    .find(|(n, _)| n == field)
                    .map(|(_, t)| t.clone());
            }
        }
        None
    }

    pub fn is_real_field(&self, base: &Type, field: &str) -> bool {
        self.real_field_type(base, field).is_some()
    }

    /// Quiet read type (real field or getter), no diagnostics.
    pub fn readable_field_type(&self, base: &Type, field: &str) -> Option<Type> {
        if let Type::Tuple(ts) = base.deref() {
            return field.parse::<usize>().ok().and_then(|i| ts.get(i).cloned());
        }
        self.real_field_type(base, field).or_else(|| {
            self.property_sig(base, field, false)
                .map(|(_, _, sig)| sig.ret)
        })
    }

    /// The synthetic getter/setter method for a computed property:
    /// (declaring owner, concrete owner, substituted signature).
    pub fn property_sig(
        &self,
        base: &Type,
        prop: &str,
        setter: bool,
    ) -> Option<(String, String, FnSig)> {
        let derefed = base.deref();
        let (concrete, candidates): (String, Vec<String>) = match &derefed {
            Type::Named(name) => {
                if self.classes.contains_key(name) {
                    (name.clone(), self.class_chain(name))
                } else {
                    let base_owner = Self::base_owner_name(name);
                    (name.clone(), vec![name.clone(), base_owner])
                }
            }
            other => {
                let owner = Self::type_owner_name(other)?;
                let concrete = builtin_concrete_owner(other).unwrap_or_else(|| owner.clone());
                (concrete, vec![owner])
            }
        };
        let method = format!("${}${prop}", if setter { "set" } else { "get" });
        for candidate in candidates {
            if let Some((key, has_self)) = self.methods.get(&(candidate.clone(), method.clone())) {
                if !has_self {
                    continue;
                }
                let raw = self.fns.get(key)?.clone();
                let sig = if type_contains_param(&raw.ret)
                    || raw.params.iter().any(type_contains_param)
                {
                    match generic_instance(&concrete) {
                        Some((_, arg_tys)) => {
                            let subst: HashMap<String, Type> = self
                                .impl_type_params(&candidate)
                                .iter()
                                .map(|(n, _)| n.clone())
                                .zip(arg_tys)
                                .collect();
                            FnSig {
                                params: raw.params.iter().map(|t| subst_type(t, &subst)).collect(),
                                ret: subst_type(&raw.ret, &subst),
                                is_async: raw.is_async,
                            }
                        }
                        None => {
                            let subst = Self::builtin_owner_subst(&derefed);
                            if subst.is_empty() {
                                raw
                            } else {
                                FnSig {
                                    params: raw
                                        .params
                                        .iter()
                                        .map(|t| subst_type(t, &subst))
                                        .collect(),
                                    ret: subst_type(&raw.ret, &subst),
                                    is_async: raw.is_async,
                                }
                            }
                        }
                    }
                } else {
                    raw
                };
                return Some((candidate, concrete, sig));
            }
        }
        None
    }

    /// If a place chain passes through a computed property, its
    /// name. Mutating or borrowing through it would act on the
    /// getter's fresh return value and be silently lost.
    fn place_property(&self, e: &Expr) -> Option<String> {
        match &e.kind {
            ExprKind::Field(base, field) => {
                if let Some(bt) = self.guess_type(base) {
                    if !self.is_real_field(&bt, field)
                        && (self.property_sig(&bt, field, false).is_some()
                            || self.property_sig(&bt, field, true).is_some())
                    {
                        return Some(field.clone());
                    }
                }
                self.place_property(base)
            }
            ExprKind::Index(base, _) => self.place_property(base),
            _ => None,
        }
    }

    /// Property/field/method name collisions and getter/setter
    /// type agreement, checked after all declarations are known
    /// (an `impl` may precede the `struct` it extends).
    fn check_properties(&mut self, prog: &Program) {
        for item in &prog.items {
            let Item::Impl(im) = item else { continue };
            for m in &im.methods {
                let Some(prop) = m
                    .name
                    .strip_prefix("$get$")
                    .or_else(|| m.name.strip_prefix("$set$"))
                else {
                    continue;
                };
                let field_clash = self
                    .structs
                    .get(&im.type_name)
                    .map(|info| info.fields.iter().any(|(n, _)| n == prop))
                    .unwrap_or(false)
                    || self
                        .struct_templates
                        .get(&im.type_name)
                        .map(|tpl| tpl.fields.iter().any(|(n, _, _)| n == prop))
                        .unwrap_or(false);
                if field_clash {
                    self.err(
                        m.span,
                        "E101",
                        format!(
                            "property `{prop}` conflicts with the field `{prop}` of `{}`; rename one of them",
                            im.type_name
                        ),
                    );
                }
                if self
                    .methods
                    .contains_key(&(im.type_name.clone(), prop.to_string()))
                {
                    self.err(
                        m.span,
                        "E101",
                        format!(
                            "property `{prop}` conflicts with the method `{}::{prop}`; rename one of them",
                            im.type_name
                        ),
                    );
                }
                if m.name.starts_with("$set$") {
                    let get_key = format!("{}$$get${prop}", im.type_name);
                    let set_key = format!("{}$$set${prop}", im.type_name);
                    if let (Some(get), Some(set)) = (
                        self.fns.get(&get_key).cloned(),
                        self.fns.get(&set_key).cloned(),
                    ) {
                        if let Some(param) = set.params.get(1) {
                            if *param != get.ret {
                                self.err(
                                    m.span,
                                    "E102",
                                    format!(
                                        "property `{prop}` getter returns {} but its setter takes {}; they must agree",
                                        get.ret.display(),
                                        param.display()
                                    ),
                                );
                            }
                        }
                    }
                }
            }
        }
    }

    /// Why a place expression cannot have a non-Copy field moved
    /// out of it, if that is the case. A place is a chain of
    /// field/index projections rooted at a variable; the root
    /// decides ownership, not the last projection. `r.hs[0].f`
    /// with `r: &mut R` only borrows the closure stored in the
    /// list element: extracting it as an owned value would alias
    /// the stored closure box, and dropping the extraction would
    /// free the box the owner still points at (use-after-free on
    /// the next extraction). The same holds for a place rooted at
    /// a closure capture, which may be read again on the next
    /// call. Places rooted at an owned variable are fine: moving
    /// the field out moves the root. A non-place base (a call
    /// result, a literal) is an owned temporary nobody drops, so
    /// extracting from it cannot dangle either.
    fn place_move_blocker(&self, e: &Expr) -> Option<&'static str> {
        match &e.kind {
            ExprKind::Name(name) => match self.lookup(name) {
                Some(v) if matches!(v.ty, Type::Ref(_, _)) => Some("borrowed"),
                Some(v) if v.captured && !self.allow_capture_move => Some("captured"),
                _ => None,
            },
            ExprKind::Field(base, _) | ExprKind::Index(base, _) => self.place_move_blocker(base),
            _ => None,
        }
    }

    /// Check an expression in a position that only borrows its root
    /// (field/index/method base): no move is performed.
    fn check_expr_borrowed(&mut self, e: &Expr) -> Type {
        match &e.kind {
            ExprKind::Name(name) if name == "super" && self.lookup(name).is_none() => {
                self.super_receiver_type(e.span)
            }
            ExprKind::Name(name) => match self.lookup(name) {
                Some(v) => {
                    if v.moved {
                        self.err(e.span, "E201", format!("use of moved value `{name}`"));
                    }
                    v.ty
                }
                None => self.check_expr(e, None),
            },
            ExprKind::Field(base, field) => {
                if self.is_super_base(base) {
                    let bt = self.super_receiver_type(e.span);
                    return self.field_type(e.span, &bt, field);
                }
                let bt = self.check_expr_borrowed(base);
                self.field_type(e.span, &bt, field)
            }
            ExprKind::Index(base, idx) => {
                let bt = self.check_expr_borrowed(base);
                let it = self.check_expr(idx, Some(&Type::Int));
                self.expect_type(idx.span, &Type::Int, &it, "index");
                match bt.deref() {
                    Type::List(elem) => *elem,
                    Type::Error => Type::Error,
                    other => {
                        self.err(e.span, "E102", format!("cannot index {}", other.display()));
                        Type::Error
                    }
                }
            }
            _ => self.check_expr(e, None),
        }
    }

    pub fn check_expr(&mut self, e: &Expr, expected: Option<&Type>) -> Type {
        let discarded = std::mem::take(&mut self.discard_stmt);
        match &e.kind {
            ExprKind::Int(_) => Type::Int,
            ExprKind::Float(_) => Type::Float,
            ExprKind::Num(v) => num_value_type(*v),
            ExprKind::Str(_) => Type::Str,
            ExprKind::Bool(_) => Type::Bool,
            ExprKind::Name(name) => {
                if name == "super" && self.lookup(name).is_none() {
                    self.err(
                        e.span,
                        "E102",
                        "`super` is not a value; write `super.method(...)` or `super.field` inside a subclass method",
                    );
                    return Type::Error;
                }
                if self.lookup(name).is_none() && self.fns.contains_key(name) {
                    self.check_deprecated(e.span, name, &format!("function `{name}`"));
                }
                if self.lookup(name).is_none() {
                    if let Some(Type::Fn(exp_async, params, ret)) = expected {
                        if let Some(sig) = self.fns.get(name).cloned() {
                            if self.generic_fns.contains_key(name) {
                                self.err(
                                    e.span,
                                    "E102",
                                    format!("generic function `{name}` cannot be used as a value"),
                                );
                                return Type::Error;
                            }
                            let want = Type::Fn(*exp_async, params.clone(), ret.clone());
                            let got = Type::Fn(
                                sig.is_async,
                                sig.params.clone(),
                                Box::new(sig.ret.clone()),
                            );
                            self.expect_type(e.span, &want, &got, "function value");
                            return want;
                        }
                    }
                }
                self.check_name(e.span, name, true)
            }
            ExprKind::Lambda { params, ret, body } => {
                self.check_lambda(e.span, false, params, ret.as_ref(), body, expected)
            }
            ExprKind::AsyncLambda { params, ret, body } => {
                self.check_lambda(e.span, true, params, ret.as_ref(), body, expected)
            }
            ExprKind::Await(inner) => {
                if !self.in_async {
                    self.err(
                        e.span,
                        "E204",
                        "`await` is only allowed inside an `async fn` or async closure; in plain code, call `.join()` on the task",
                    );
                }
                let t = self.check_expr(inner, None);
                match t {
                    Type::Named(name) => match Self::task_elem(&name) {
                        Some(elem) => elem,
                        None => Type::Named(name),
                    },
                    Type::Ref(_, _) => {
                        self.err(
                            e.span,
                            "E202",
                            "cannot `await` through a borrowed value; await consumes the task",
                        );
                        Type::Error
                    }
                    other => other,
                }
            }
            ExprKind::Defer(_) => {
                self.err(
                    e.span,
                    "E102",
                    "`defer` is a statement, not a value; write it as its own statement in a block",
                );
                Type::Unit
            }
            ExprKind::Select(_) => {
                self.err(
                    e.span,
                    "E102",
                    "`select` is a statement, not a value; write it as its own statement in a block",
                );
                Type::Unit
            }
            ExprKind::Guard { .. } => {
                self.err(
                    e.span,
                    "E102",
                    "`guard` is a statement, not a value; write it as its own statement in a block",
                );
                Type::Unit
            }
            ExprKind::Yield(inner) | ExprKind::YieldFrom(inner) => {
                // A generator body is rewritten before checking, so
                // any `yield` seen here is in a plain function, a
                // closure, or a `defer` body.
                self.err(
                    e.span,
                    "E102",
                    "`yield` is only allowed directly in a `generator fn` body (not in a plain function, closure or `defer`)",
                );
                self.check_expr(inner, None);
                Type::Unit
            }
            // Source-preserving-parse nodes; a normal parse
            // expands these away before checking.
            ExprKind::MacroCall(_, args) => {
                self.err(e.span, "E102", "macro invocation was not expanded");
                for arg in args {
                    self.check_expr(arg, None);
                }
                Type::Unit
            }
            ExprKind::NamedArg(_, inner) => {
                self.err(e.span, "E102", "named argument was not expanded");
                self.check_expr(inner, expected)
            }
            ExprKind::Qualified(parts) => {
                self.check_qualified(e.span, parts, &[], expected, discarded)
            }
            ExprKind::Unary(op, inner) => self.check_unary(e.span, *op, inner),
            ExprKind::Binary(op, lhs, rhs) => self.check_binary(e.span, *op, lhs, rhs),
            ExprKind::Call(callee, args) => {
                self.check_call(e.span, callee, args, expected, discarded)
            }
            ExprKind::GenericCall(name, type_args, args) => {
                self.check_deprecated(e.span, name, &format!("function `{name}`"));
                self.check_must_use(e.span, name, &format!("`{name}`"), discarded);
                let tys: Vec<Type> = type_args.iter().map(|t| self.resolve_type(t)).collect();
                self.check_generic_call(e.span, name, Some(tys), args, expected)
            }
            ExprKind::Field(base, field) => {
                let bt = self.check_expr_borrowed(base);
                let ft = self.field_type(e.span, &bt, field);
                // A computed property read is a getter call returning
                // a fresh owned value: it neither moves the root nor
                // is blocked by the root being borrowed/captured.
                if !self.is_real_field(&bt, field) && self.property_sig(&bt, field, false).is_some()
                {
                    return ft;
                }
                // The immediate base type loses borrowedness through
                // a place chain (`r.hs[0]` has type `H`, not a
                // reference), so ask the place root, not `bt`.
                let blocker = if matches!(bt, Type::Ref(_, _)) {
                    Some("borrowed")
                } else {
                    self.place_move_blocker(base)
                };
                if !self.is_copy(&ft) {
                    if let Some(kind) = blocker {
                        self.err(
                            e.span,
                            "E201",
                            if kind == "captured" {
                                format!(
                                    "cannot move field `{field}` out of a captured \
                                     value; a closure may be called more than once"
                                )
                            } else {
                                format!("cannot move field `{field}` out of a borrowed value")
                            },
                        );
                    }
                }
                // moving a non-copy field out of an owned value moves the root
                if !self.is_copy(&ft) && blocker.is_none() {
                    if let Some(root) = root_name(base) {
                        let was_moved = self.lookup(&root).map(|v| v.moved).unwrap_or(false);
                        if was_moved {
                            self.err(e.span, "E201", format!("use of moved value `{root}`"));
                        }
                        if self.active_borrows().contains_key(&root) {
                            self.err(
                                e.span,
                                "E202",
                                format!("cannot move field out of `{root}` while it is borrowed"),
                            );
                        }
                        if let Some(v) = self.lookup_mut(&root) {
                            v.moved = true;
                        }
                    }
                }
                ft
            }
            ExprKind::Index(base, idx) => {
                let bt = self.check_expr_borrowed(base);
                let it = self.check_expr(idx, Some(&Type::Int));
                self.expect_type(idx.span, &Type::Int, &it, "index");
                match bt.deref() {
                    Type::List(elem) => {
                        if !self.is_copy(&elem) && !matches!(*elem, Type::Param(_)) {
                            self.err(
                                e.span,
                                "E201",
                                "cannot move an element out of a list by indexing",
                            );
                        }
                        *elem
                    }
                    Type::Error => Type::Error,
                    other => {
                        self.err(e.span, "E102", format!("cannot index {}", other.display()));
                        Type::Error
                    }
                }
            }
            ExprKind::StructLit(name, fields) => {
                if matches!(
                    name.as_str(),
                    "Generator" | "CancelToken" | "Channel" | "Task"
                ) {
                    self.err(
                        e.span,
                        "E102",
                        format!(
                            "`{name}` is a builtin handle type and cannot be constructed with a struct literal"
                        ),
                    );
                    for (_, v, _) in fields {
                        self.check_expr(v, None);
                    }
                    return Type::Error;
                }
                if name == "$named" {
                    self.err(
                        e.span,
                        "E205",
                        "misplaced named argument; `name: value` is only allowed in a call to a free function defined in the same file",
                    );
                    for (_, v, _) in fields {
                        self.check_expr(v, None);
                    }
                    return Type::Error;
                }
                self.check_simultaneous_borrows(
                    e.span,
                    &fields.iter().map(|(_, v, _)| v).collect::<Vec<_>>(),
                );
                // generic struct: instantiate from expected type, field
                // guesses, or (fallback) the checked field types
                let mut prechecked: Option<Vec<Type>> = None;
                let concrete_name = if self.struct_templates.contains_key(name) {
                    match expected {
                        Some(Type::Named(n)) if n.starts_with(&format!("{name}$")) => n.clone(),
                        _ => {
                            let tpl = self.struct_templates[name].clone();
                            let patterns: Vec<Option<Type>> = {
                                self.current_type_params =
                                    tpl.type_params.iter().map(|n| (n.clone(), None)).collect();
                                let pats = fields
                                    .iter()
                                    .map(|(fname, _, _)| {
                                        tpl.fields
                                            .iter()
                                            .find(|(n, _, _)| n == fname)
                                            .map(|(_, fty, _)| self.resolve_type(fty))
                                    })
                                    .collect();
                                self.current_type_params = Vec::new();
                                pats
                            };
                            let mut subst: HashMap<String, Type> = HashMap::new();
                            for ((_, value, _), pattern) in fields.iter().zip(patterns.iter()) {
                                if let (Some(pattern), Some(actual)) =
                                    (pattern, self.guess_type(value))
                                {
                                    Self::unify(pattern, &actual, &mut subst);
                                }
                            }
                            if tpl.type_params.iter().any(|n| !subst.contains_key(n)) {
                                // Check fields once and unify their real types.
                                let mut actuals = Vec::new();
                                for ((_, value, _), pattern) in fields.iter().zip(patterns.iter()) {
                                    let exp = pattern.as_ref().filter(|p| !type_contains_param(p));
                                    actuals.push(self.check_expr(value, exp));
                                }
                                for (pattern, actual) in patterns.iter().zip(actuals.iter()) {
                                    if let Some(pattern) = pattern {
                                        if !type_contains_param(actual) {
                                            Self::unify(pattern, actual, &mut subst);
                                        }
                                    }
                                }
                                prechecked = Some(actuals);
                            }
                            let arg_tys: Vec<Type> = tpl
                                .type_params
                                .iter()
                                .map(|n| subst.get(n).cloned().unwrap_or(Type::Error))
                                .collect();
                            if arg_tys.contains(&Type::Error) {
                                self.err(e.span, "E102", format!("cannot infer type arguments of `{name}`; annotate the type"));
                                if prechecked.is_none() {
                                    for (_, v, _) in fields {
                                        self.check_expr(v, None);
                                    }
                                }
                                return Type::Error;
                            }
                            if arg_tys.iter().any(|t| self.contains_ref(t)) {
                                self.err(
                                    e.span,
                                    "E203",
                                    format!("type arguments of `{name}` cannot be borrowed values"),
                                );
                            }
                            match self.instantiate_named(name, &arg_tys, e.span) {
                                Type::Named(n) => n,
                                _ => return Type::Error,
                            }
                        }
                    }
                } else {
                    name.clone()
                };
                let info = match self.structs.get(&concrete_name).cloned() {
                    Some(i) => i,
                    None => {
                        self.err(e.span, "E101", format!("unknown struct `{name}`"));
                        if prechecked.is_none() {
                            for (_, v, _) in fields {
                                self.check_expr(v, None);
                            }
                        }
                        return Type::Error;
                    }
                };
                // Class construction rules: abstract/sealed
                // classes cannot be instantiated; inherited
                // fields are initialized in the same literal
                // (root-to-leaf), fields with defaults may be
                // omitted, and private/protected fields may only
                // be initialized where they are visible.
                let class_info = self.classes.get(&concrete_name).cloned();
                if let Some(ci) = &class_info {
                    if ci.is_abstract || ci.is_sealed {
                        self.err(
                            e.span,
                            "E102",
                            format!(
                                "class `{name}` is {} and cannot be instantiated; construct a concrete subclass",
                                if ci.is_sealed { "sealed" } else { "abstract" }
                            ),
                        );
                    }
                }
                let mut seen = HashSet::new();
                for (idx, (fname, value, fspan)) in fields.iter().enumerate() {
                    if !seen.insert(fname.clone()) {
                        self.err(
                            *fspan,
                            "E101",
                            format!("duplicate field `{fname}` in `{name}` literal"),
                        );
                    }
                    // Hidden class slots (`$vtable`) cannot be
                    // named; synthetic `$` fields of desugared
                    // non-class types (actor `$mailbox`) are
                    // internal construction and stay allowed.
                    if fname.starts_with('$') && class_info.is_some() {
                        self.err(
                            *fspan,
                            "E101",
                            format!("class `{name}` has no field `{fname}`"),
                        );
                        if prechecked.is_none() {
                            self.check_expr(value, None);
                        }
                        continue;
                    }
                    match info.fields.iter().find(|(n, _)| n == fname) {
                        Some((_, fty)) => {
                            let fty = fty.clone();
                            if class_info.is_some() {
                                if let Some((declaring, finfo)) =
                                    self.lookup_field(&concrete_name, fname)
                                {
                                    self.check_visibility(
                                        *fspan,
                                        finfo.vis,
                                        &declaring,
                                        &format!("field `{fname}`"),
                                    );
                                }
                            }
                            let got = match &prechecked {
                                Some(actuals) => actuals[idx].clone(),
                                None => self.check_expr(value, Some(&fty)),
                            };
                            self.expect_type(value.span, &fty, &got, "field initializer");
                        }
                        None => {
                            self.err(
                                *fspan,
                                "E101",
                                format!("struct `{name}` has no field `{fname}`"),
                            );
                            if prechecked.is_none() {
                                self.check_expr(value, None);
                            }
                        }
                    }
                }
                for (fname, _) in &info.fields {
                    if fname.starts_with('$') || seen.contains(fname) {
                        continue;
                    }
                    let has_default = self
                        .lookup_field(&concrete_name, fname)
                        .map(|(_, f)| f.default.is_some())
                        .unwrap_or(false);
                    if !has_default {
                        self.err(
                            e.span,
                            "E102",
                            format!("missing field `{fname}` in `{name}` literal"),
                        );
                    }
                }
                Type::Named(concrete_name)
            }
            ExprKind::ListLit(elems) => {
                self.check_simultaneous_borrows(e.span, &elems.iter().collect::<Vec<_>>());
                let expected_elem = match expected {
                    Some(Type::List(t)) => Some((**t).clone()),
                    _ => None,
                };
                if elems.is_empty() {
                    return match expected_elem {
                        Some(t) => Type::List(Box::new(t)),
                        None => {
                            self.err(
                                e.span,
                                "E102",
                                "cannot infer element type of empty list; annotate the type",
                            );
                            Type::Error
                        }
                    };
                }
                let first = self.check_expr(&elems[0], expected_elem.as_ref());
                if self.contains_ref(&first) {
                    self.err(e.span, "E203", "a list cannot store borrowed values");
                }
                // Element type is the least upper bound of the
                // elements, so `[dog, cat]` is a `List<Animal>`
                // without an annotation.
                let mut elem_ty = expected_elem.clone().unwrap_or_else(|| first.clone());
                if let Some(exp) = &expected_elem {
                    self.expect_type(elems[0].span, exp, &first, "list element");
                }
                for elem in &elems[1..] {
                    let hint = expected_elem.clone().unwrap_or_else(|| elem_ty.clone());
                    let got = self.check_expr(elem, Some(&hint));
                    match &expected_elem {
                        Some(exp) => {
                            self.expect_type(elem.span, exp, &got, "list element");
                        }
                        None => match self.lub_type(&elem_ty, &got) {
                            Some(lub) => elem_ty = lub,
                            None => {
                                self.expect_type(elem.span, &elem_ty, &got, "list element");
                            }
                        },
                    }
                }
                Type::List(Box::new(elem_ty))
            }
            ExprKind::If(cond, then, els) => {
                let ct = self.check_expr(cond, Some(&Type::Bool));
                self.expect_type(cond.span, &Type::Bool, &ct, "if condition");
                let before = self.snapshot_moved();
                let tt = self.check_block(then, expected);
                let after_then = self.snapshot_moved();
                self.restore_moved(&before);
                let et = self.check_block(els, expected);
                let after_else = self.snapshot_moved();
                self.merge_moved(&after_then, &after_else);
                self.branch_result(e.span, tt, et, "if branches")
            }
            ExprKind::TupleLit(elems) => {
                self.check_simultaneous_borrows(e.span, &elems.iter().collect::<Vec<_>>());
                let expected_ts = match expected {
                    Some(Type::Tuple(ts)) => Some(ts.clone()),
                    _ => None,
                };
                let mut ts = Vec::new();
                for (i, elem) in elems.iter().enumerate() {
                    let exp = expected_ts.as_ref().and_then(|v| v.get(i));
                    let t = self.check_expr(elem, exp);
                    if self.contains_ref(&t) {
                        self.err(elem.span, "E203", "a tuple cannot store borrowed values");
                    }
                    ts.push(t);
                }
                Type::Tuple(ts)
            }
            ExprKind::Try(inner) => {
                if self.in_defer > 0 {
                    self.err(
                        e.span,
                        "E102",
                        "`?` is not allowed inside `defer`; it would return from the function while the scope is already exiting",
                    );
                }
                let inner_expected = match &self.ret_ty {
                    Type::Option(_) | Type::Result(_, _) => Some(self.ret_ty.clone()),
                    _ => None,
                };
                let t = self.check_expr(inner, inner_expected.as_ref());
                match t {
                    Type::Option(v) => {
                        match &self.ret_ty {
                            Type::Option(_) => {}
                            other => self.err(
                                e.span,
                                "E102",
                                format!(
                                    "`?` on Option needs a function returning Option, found {}",
                                    other.display()
                                ),
                            ),
                        }
                        *v
                    }
                    Type::Result(v, err) => {
                        match &self.ret_ty {
                            Type::Result(_, rerr) if **rerr == *err => {}
                            other => self.err(e.span, "E102", format!("`?` on Result<_, {}> needs a function returning Result with the same error type, found {}", err.display(), other.display())),
                        }
                        *v
                    }
                    Type::Error => Type::Error,
                    other => {
                        self.err(
                            e.span,
                            "E102",
                            format!("`?` needs Option or Result, found {}", other.display()),
                        );
                        Type::Error
                    }
                }
            }
            ExprKind::Match(scrutinee, arms) => self.check_match(e.span, scrutinee, arms, expected),
            ExprKind::Block(block) => self.check_block(block, expected),
        }
    }

    /// Result type of if/match branches, normalizing `&mut`/`&`.
    fn branch_result(&mut self, span: Span, a: Type, b: Type, what: &str) -> Type {
        if a == Type::Never {
            return b;
        }
        if b == Type::Never {
            return a;
        }
        match (&a, &b) {
            (Type::Ref(true, x), Type::Ref(false, y)) if x == y => {
                return Type::Ref(false, x.clone());
            }
            (Type::Ref(false, x), Type::Ref(true, y)) if x == y => {
                return Type::Ref(false, x.clone());
            }
            _ => {}
        }
        if let Some(lub) = self.lub_type(&a, &b) {
            return lub;
        }
        self.expect_type(span, &a, &b, what);
        a
    }

    fn check_name(&mut self, span: Span, name: &str, by_value: bool) -> Type {
        if name.starts_with("$macro$") || name == "$named" {
            self.err(span, "E205", "unexpanded macro invocation");
            return Type::Error;
        }
        if let Some(v) = self.lookup(name) {
            if v.moved {
                self.err(span, "E201", format!("use of moved value `{name}`"));
                return v.ty;
            }
            // Reborrowing an existing reference does not move it.
            let reborrow = self.reborrow && matches!(v.ty, Type::Ref(_, _));
            // `$yielded` is the synthetic accumulator of a
            // `generator fn`: every `return $yielded` is on an
            // exclusive exit path, so the conservative branch merge
            // must not mark it moved for the paths that fall
            // through to the final return. User code cannot write
            // `$` in an identifier, so this cannot be forged.
            let synthetic_yielded = name == "$yielded";
            if by_value && !reborrow && !synthetic_yielded && !self.is_copy(&v.ty) {
                if self.defer_uses(name) {
                    self.err(
                        span,
                        "E201",
                        format!(
                            "cannot move `{name}` while a `defer` in this scope uses it; the defer runs at scope exit, after the move"
                        ),
                    );
                }
                if v.captured && !self.allow_capture_move {
                    self.err(
                        span,
                        "E201",
                        format!(
                            "cannot move captured value `{name}` out of a closure; it may be called more than once"
                        ),
                    );
                }
                if self.active_borrows().contains_key(name) {
                    self.err(
                        span,
                        "E202",
                        format!("cannot move `{name}` while it is borrowed"),
                    );
                }
                if let Some(var) = self.lookup_mut(name) {
                    var.moved = true;
                }
            }
            return v.ty;
        }
        if let Some(ty) = self.consts.get(name).cloned() {
            self.check_deprecated(span, name, &format!("const `{name}`"));
            return ty;
        }
        self.err(span, "E101", format!("unknown name `{name}`"));
        Type::Error
    }

    fn check_unary(&mut self, span: Span, op: UnOp, inner: &Expr) -> Type {
        match op {
            UnOp::Neg => {
                let t = self.check_expr_borrowed(inner).deref();
                if !t.is_signed_int() && !t.is_float() && t != Type::Error {
                    self.err(
                        span,
                        "E102",
                        format!(
                            "cannot negate {}; negation needs a signed integer or float (use `wrapping_neg()` on unsigned values)",
                            t.display()
                        ),
                    );
                    return Type::Error;
                }
                t
            }
            UnOp::BitNot => {
                let t = self.check_expr_borrowed(inner).deref();
                if !t.is_integer() && t != Type::Error {
                    self.err(
                        span,
                        "E102",
                        format!("`~` needs an integer operand, found {}", t.display()),
                    );
                    return Type::Error;
                }
                t
            }
            UnOp::Not => {
                let t = self.check_expr_borrowed(inner);
                self.expect_type(inner.span, &Type::Bool, &t, "`!` operand");
                Type::Bool
            }
            UnOp::Ref | UnOp::RefMut => {
                let is_mut = op == UnOp::RefMut;
                if let Some(prop) = self.place_property(inner) {
                    self.err(
                        span,
                        "E104",
                        format!(
                            "cannot borrow computed property `{prop}`; the getter returns a fresh value with no storage to borrow — copy it to a variable first"
                        ),
                    );
                }
                if let Some(root) = root_name(inner) {
                    if let Some(v) = self.lookup(&root) {
                        if v.moved {
                            self.err(span, "E201", format!("borrow of moved value `{root}`"));
                        }
                        match &v.ty {
                            // Upgrading & to &mut is never allowed,
                            // directly or through a field/element.
                            Type::Ref(false, _) if is_mut => {
                                self.err(
                                    span,
                                    "E104",
                                    format!(
                                        "cannot borrow `{root}` as mutable through a shared borrow"
                                    ),
                                );
                            }
                            Type::Ref(true, _) => {}
                            _ => {
                                if is_mut && !v.mutable {
                                    self.err(
                                        span,
                                        "E104",
                                        format!("cannot borrow immutable `{root}` as mutable"),
                                    );
                                }
                            }
                        }
                    }
                }
                let t = self.check_expr_borrowed(inner);
                // reborrowing a reference yields a reference to the inner type
                match t {
                    Type::Ref(_, inner_ty) => Type::Ref(is_mut, inner_ty),
                    other => Type::Ref(is_mut, Box::new(other)),
                }
            }
        }
    }

    fn check_binary(&mut self, span: Span, op: BinOp, lhs: &Expr, rhs: &Expr) -> Type {
        match op {
            BinOp::And | BinOp::Or => {
                let lt = self.check_expr(lhs, Some(&Type::Bool));
                self.expect_type(lhs.span, &Type::Bool, &lt, "logical operand");
                let before = self.snapshot_moved();
                let rt = self.check_expr(rhs, Some(&Type::Bool));
                self.expect_type(rhs.span, &Type::Bool, &rt, "logical operand");
                let after = self.snapshot_moved();
                self.merge_moved(&before, &after);
                Type::Bool
            }
            BinOp::Eq | BinOp::NotEq => {
                let lt = self.check_expr_borrowed(lhs);
                let rt = self.check_expr_borrowed(rhs);
                let (ld, rd) = (lt.deref(), rt.deref());
                if ld != rd && ld != Type::Error && rd != Type::Error {
                    self.err(
                        span,
                        "E102",
                        format!("cannot compare {} with {}", ld.display(), rd.display()),
                    );
                }
                if !(ld.is_numeric()
                    || matches!(
                        ld,
                        Type::Bool | Type::Str | Type::Char | Type::Error | Type::Param(_)
                    ))
                {
                    self.err(
                        span,
                        "E102",
                        format!("{} does not support equality", ld.display()),
                    );
                }
                Type::Bool
            }
            BinOp::Lt | BinOp::Le | BinOp::Gt | BinOp::Ge => {
                let lt = self.check_expr_borrowed(lhs);
                let rt = self.check_expr_borrowed(rhs);
                let (ld, rd) = (lt.deref(), rt.deref());
                if ld != rd && ld != Type::Error && rd != Type::Error {
                    self.err(
                        span,
                        "E102",
                        format!("cannot compare {} with {}", ld.display(), rd.display()),
                    );
                }
                if !(ld.is_numeric()
                    || matches!(ld, Type::Str | Type::Char | Type::Error | Type::Param(_)))
                {
                    self.err(span, "E102", format!("{} is not ordered", ld.display()));
                }
                Type::Bool
            }
            BinOp::Add
            | BinOp::Sub
            | BinOp::Mul
            | BinOp::Div
            | BinOp::Mod
            | BinOp::BitAnd
            | BinOp::BitOr
            | BinOp::BitXor
            | BinOp::Shl
            | BinOp::Shr => {
                let lt = self.check_expr_borrowed(lhs).deref();
                let rt = self.check_expr_borrowed(rhs).deref();
                if lt.deref() == Type::Str && op == BinOp::Add {
                    if rt.deref() != Type::Str && rt != Type::Error {
                        self.err(
                            rhs.span,
                            "E102",
                            format!(
                                "type mismatch in string concatenation: expected String, found {}",
                                rt.display()
                            ),
                        );
                    }
                    return Type::Str;
                }
                if lt != rt && lt != Type::Error && rt != Type::Error {
                    let hint = if lt.is_numeric() && rt.is_numeric() {
                        "; YEV has no implicit numeric conversions, convert explicitly (toInt/toInt32/toFloat/...)"
                    } else {
                        ""
                    };
                    self.err(
                        span,
                        "E102",
                        format!(
                            "operator `{}` needs matching types, found {} and {}{hint}",
                            op.symbol(),
                            lt.display(),
                            rt.display()
                        ),
                    );
                    return Type::Error;
                }
                if matches!(
                    op,
                    BinOp::BitAnd | BinOp::BitOr | BinOp::BitXor | BinOp::Shl | BinOp::Shr
                ) && !lt.is_integer()
                    && lt != Type::Error
                {
                    self.err(
                        span,
                        "E102",
                        format!(
                            "operator `{}` needs integer operands, found {}",
                            op.symbol(),
                            lt.display()
                        ),
                    );
                    return Type::Error;
                }
                if lt.is_numeric() {
                    lt
                } else if lt == Type::Error {
                    Type::Error
                } else {
                    self.err(
                        span,
                        "E102",
                        format!(
                            "operator `{}` not defined for {}",
                            op.symbol(),
                            lt.display()
                        ),
                    );
                    Type::Error
                }
            }
        }
    }

    fn check_qualified(
        &mut self,
        span: Span,
        parts: &[String],
        args: &[Expr],
        expected: Option<&Type>,
        discarded: bool,
    ) -> Type {
        if parts.len() != 2 {
            self.err(span, "E101", format!("unknown name `{}`", parts.join("::")));
            for a in args {
                self.check_expr(a, None);
            }
            return Type::Error;
        }
        self.check_simultaneous_borrows(span, &args.iter().collect::<Vec<_>>());
        // `super::make(...)`: the parent class's associated
        // function, even when this class shadows it.
        let super_owner;
        let parts_owned;
        let parts = if parts[0] == "super" && parts.len() == 2 {
            match self.super_context() {
                Some((_, parent)) => {
                    super_owner = parent;
                    parts_owned = vec![super_owner, parts[1].clone()];
                    &parts_owned
                }
                None => {
                    self.err(
                        span,
                        "E102",
                        "`super::...` is only available inside a method of a class that extends another class",
                    );
                    for a in args {
                        self.check_expr(a, None);
                    }
                    return Type::Error;
                }
            }
        } else {
            parts
        };
        let (owner, variant) = (&parts[0], &parts[1]);
        // `T::assoc(...)`: an associated function of the trait
        // bounding type parameter T (e.g. decode<T: DataDecode>
        // calling T::data_decode). Self resolves to T; YIR
        // substitutes the concrete owner at monomorphisation.
        if let Some(bound) = self
            .current_type_params
            .iter()
            .find(|(n, _)| n == owner)
            .and_then(|(_, b)| b.clone())
        {
            if let Some(tdecl) = self.traits.get(&bound).cloned() {
                if let Some(m) = tdecl.methods.iter().find(|m| m.name == *variant) {
                    let has_self = m
                        .params
                        .first()
                        .map(|(n, _, _)| n == "self")
                        .unwrap_or(false);
                    if has_self {
                        self.err(
                            span,
                            "E102",
                            format!(
                                "`{owner}::{variant}` is a method of trait `{bound}`; call it on a value"
                            ),
                        );
                        for a in args {
                            self.check_expr(a, None);
                        }
                        return Type::Error;
                    }
                    let raw = self.trait_method_sig(&tdecl, m);
                    let mut subst: HashMap<String, Type> = HashMap::new();
                    subst.insert("Self".to_string(), Type::Param(owner.clone()));
                    let sig = FnSig {
                        params: raw.params.iter().map(|t| subst_type(t, &subst)).collect(),
                        ret: subst_type(&raw.ret, &subst),
                        is_async: raw.is_async,
                    };
                    if args.len() != sig.params.len() {
                        self.err(
                            span,
                            "E102",
                            format!(
                                "`{owner}::{variant}` takes {} argument(s), found {}",
                                sig.params.len(),
                                args.len()
                            ),
                        );
                    }
                    for (arg, pty) in args.iter().zip(sig.params.iter()) {
                        self.check_arg(arg, pty);
                    }
                    for arg in args.iter().skip(sig.params.len()) {
                        self.check_expr(arg, None);
                    }
                    return self.call_result(&sig);
                }
            }
            self.err(
                span,
                "E101",
                format!(
                    "type parameter `{owner}` (bound by `{bound}`) has no associated function `{variant}`"
                ),
            );
            for a in args {
                self.check_expr(a, None);
            }
            return Type::Error;
        }
        // Builtin associated constants: `Int32::MAX`, `Float::NAN`.
        if let Some((ty, _)) = associated_const(owner, variant) {
            if !args.is_empty() {
                self.err(
                    span,
                    "E102",
                    format!("`{owner}::{variant}` is a constant, not a function"),
                );
                for a in args {
                    self.check_expr(a, None);
                }
            }
            return ty;
        }
        match (owner.as_str(), variant.as_str()) {
            ("Option", "Some") => {
                let inner_expected = match expected {
                    Some(Type::Option(t)) => Some((**t).clone()),
                    _ => None,
                };
                if args.len() != 1 {
                    self.err(span, "E102", "`Option::Some` takes exactly one argument");
                    for a in args {
                        self.check_expr(a, None);
                    }
                    return Type::Error;
                }
                let t = self.check_expr(&args[0], inner_expected.as_ref());
                if self.contains_ref(&t) {
                    self.err(span, "E203", "`Option` cannot store a borrowed value");
                }
                // `Option::Some(dog)` where `Option<Animal>` is
                // expected upcasts the payload.
                let inner = match &inner_expected {
                    Some(exp) if self.type_accepts(exp, &t) => exp.clone(),
                    _ => t,
                };
                Type::Option(Box::new(inner))
            }
            ("Option", "None") => {
                if !args.is_empty() {
                    self.err(span, "E102", "`Option::None` takes no arguments");
                }
                match expected {
                    Some(Type::Option(t)) => Type::Option(t.clone()),
                    _ => {
                        self.err(
                            span,
                            "E102",
                            "cannot infer type of `Option::None`; annotate the type",
                        );
                        Type::Error
                    }
                }
            }
            ("Result", "Ok") | ("Result", "Err") => {
                let (ok_expected, err_expected) = match expected {
                    Some(Type::Result(a, b)) => (Some((**a).clone()), Some((**b).clone())),
                    _ => (None, None),
                };
                if args.len() != 1 {
                    self.err(
                        span,
                        "E102",
                        format!("`Result::{variant}` takes exactly one argument"),
                    );
                    for a in args {
                        self.check_expr(a, None);
                    }
                    return Type::Error;
                }
                if variant == "Ok" {
                    let t = self.check_expr(&args[0], ok_expected.as_ref());
                    if self.contains_ref(&t) {
                        self.err(span, "E203", "`Result` cannot store a borrowed value");
                    }
                    let t = match &ok_expected {
                        Some(exp) if self.type_accepts(exp, &t) => exp.clone(),
                        _ => t,
                    };
                    match err_expected {
                        Some(e) => Type::Result(Box::new(t), Box::new(e)),
                        None => {
                            self.err(
                                span,
                                "E102",
                                "cannot infer error type of `Result::Ok`; annotate the type",
                            );
                            Type::Error
                        }
                    }
                } else {
                    let t = self.check_expr(&args[0], err_expected.as_ref());
                    if self.contains_ref(&t) {
                        self.err(span, "E203", "`Result` cannot store a borrowed value");
                    }
                    let t = match &err_expected {
                        Some(exp) if self.type_accepts(exp, &t) => exp.clone(),
                        _ => t,
                    };
                    match ok_expected {
                        Some(o) => Type::Result(Box::new(o), Box::new(t)),
                        None => {
                            self.err(
                                span,
                                "E102",
                                "cannot infer value type of `Result::Err`; annotate the type",
                            );
                            Type::Error
                        }
                    }
                }
            }
            _ => {
                if let Some((decl_owner, key, has_self)) = self.lookup_method(owner, variant) {
                    if let Some((_, decl)) = self.lookup_declared_method(&decl_owner, variant) {
                        self.check_visibility(
                            span,
                            decl.vis,
                            &decl_owner,
                            &format!("associated function `{variant}`"),
                        );
                    }
                    self.check_deprecated(span, &key, &format!("function `{owner}::{variant}`"));
                    self.check_must_use(span, &key, &format!("`{owner}::{variant}`"), discarded);
                    if has_self {
                        self.err(
                            span,
                            "E102",
                            format!("`{owner}::{variant}` is a method; call it on a value"),
                        );
                    }
                    let sig = self.fns.get(&key).cloned().unwrap();
                    // Associated function on a generic type: infer
                    // the owner's type arguments (below). An async
                    // associated fn's expected type is `Task<Owner<..>>`.
                    let expected_owned;
                    let expected = if sig.is_async {
                        expected_owned = match expected {
                            Some(Type::Named(n)) => Self::task_elem(n),
                            _ => None,
                        };
                        expected_owned.as_ref()
                    } else {
                        expected
                    };
                    // Infer the owner's type arguments, in order:
                    // the expected type (the owner itself, or any
                    // type the return value unifies with, e.g. an
                    // annotated tuple), then the argument types.
                    // This is what makes `Store::spawn(8, "init", 0)`
                    // work for a generic actor, whose final-state
                    // type cannot be named in an annotation.
                    let tpl_params = self.impl_type_params(owner);
                    let mut subst: HashMap<String, Type> = HashMap::new();
                    if let Some(Type::Named(n)) = expected {
                        if let Some((base, arg_tys)) = generic_instance(n) {
                            if base == *owner {
                                for ((name, _), ty) in tpl_params.iter().zip(arg_tys) {
                                    subst.insert(name.clone(), ty);
                                }
                            }
                        }
                    }
                    if subst.len() < tpl_params.len() {
                        if let Some(exp) = expected {
                            Self::unify(&sig.ret, exp, &mut subst);
                        }
                    }
                    let mut prechecked: Option<Vec<Type>> = None;
                    if tpl_params.iter().any(|(n, _)| !subst.contains_key(n)) {
                        for (arg, pattern) in args.iter().zip(sig.params.iter()) {
                            if let Some(actual) = self.guess_type(arg) {
                                Self::unify(pattern, &actual, &mut subst);
                            }
                        }
                    }
                    if tpl_params.iter().any(|(n, _)| !subst.contains_key(n)) {
                        // Check the arguments once and unify their
                        // real types (the generic-enum-variant path).
                        let mut actuals = Vec::new();
                        for (arg, pattern) in args.iter().zip(sig.params.iter()) {
                            let exp = if type_contains_param(pattern) {
                                None
                            } else {
                                Some(pattern)
                            };
                            let saved = self.reborrow;
                            self.reborrow = matches!(pattern, Type::Ref(_, _));
                            actuals.push(self.check_expr(arg, exp));
                            self.reborrow = saved;
                        }
                        for (pattern, actual) in sig.params.iter().zip(actuals.iter()) {
                            if !type_contains_param(actual) {
                                Self::unify(pattern, actual, &mut subst);
                            }
                        }
                        prechecked = Some(actuals);
                    }
                    let sig = if subst.is_empty() {
                        sig
                    } else {
                        FnSig {
                            params: sig.params.iter().map(|t| subst_type(t, &subst)).collect(),
                            ret: subst_type(&sig.ret, &subst),
                            is_async: sig.is_async,
                        }
                    };
                    // Core `Default` associated call on a generic
                    // type (`Ref<P>::default()`): the element
                    // bound must hold, as for `default::<Ref<P>>()`.
                    if variant == "default"
                        && self
                            .trait_impls
                            .contains(&("Default".to_string(), decl_owner.clone()))
                        && !type_contains_param(&sig.ret)
                    {
                        let ret = sig.ret.clone();
                        self.check_trait_bound(span, &ret, "Default", "Self");
                    }
                    for t in sig.params.iter().chain(std::iter::once(&sig.ret)) {
                        let t = t.clone();
                        self.materialize_type(&t, span);
                    }
                    if !tpl_params.is_empty()
                        && tpl_params.iter().all(|(n, _)| subst.contains_key(n))
                        && subst.values().all(|t| !type_contains_param(t))
                    {
                        let arg_tys: Vec<Type> =
                            tpl_params.iter().map(|(n, _)| subst[n].clone()).collect();
                        if let Type::Named(concrete) = self.instantiate_named(owner, &arg_tys, span)
                        {
                            self.assoc_instantiations
                                .insert((span.line, span.col), concrete);
                        }
                    }
                    if type_contains_param(&sig.ret) || sig.params.iter().any(type_contains_param) {
                        self.err(
                            span,
                            "E102",
                            format!("cannot infer type arguments of `{owner}::{variant}`; annotate the type"),
                        );
                    }
                    if args.len() != sig.params.len() {
                        self.err(
                            span,
                            "E102",
                            format!(
                                "`{owner}::{variant}` takes {} argument(s), found {}",
                                sig.params.len(),
                                args.len()
                            ),
                        );
                    }
                    match &prechecked {
                        Some(actuals) => {
                            for ((arg, pty), got) in
                                args.iter().zip(sig.params.iter()).zip(actuals.iter())
                            {
                                self.expect_type(arg.span, pty, got, "argument");
                            }
                        }
                        None => {
                            for (arg, pty) in args.iter().zip(sig.params.iter()) {
                                self.check_arg(arg, pty);
                            }
                        }
                    }
                    for arg in args.iter().skip(sig.params.len()) {
                        self.check_expr(arg, None);
                    }
                    return self.call_result(&sig);
                }
                // Enum variant, possibly generic: infer the concrete
                // instantiation from the expected type or the payload.
                let mut prechecked: Option<Vec<Type>> = None;
                let concrete_owner = match expected {
                    Some(Type::Named(n)) if n == owner || n.starts_with(&format!("{owner}$")) => {
                        n.clone()
                    }
                    _ if self.enum_templates.contains_key(owner) => {
                        let tpl = self.enum_templates[owner].clone();
                        let payload_patterns: Vec<Type> = {
                            self.current_type_params =
                                tpl.type_params.iter().map(|n| (n.clone(), None)).collect();
                            let pats = tpl
                                .variants
                                .iter()
                                .find(|(n, _, _)| n == variant)
                                .map(|(_, ts, _)| ts.iter().map(|t| self.resolve_type(t)).collect())
                                .unwrap_or_default();
                            self.current_type_params = Vec::new();
                            pats
                        };
                        if !tpl.variants.iter().any(|(n, _, _)| n == variant) {
                            self.err(
                                span,
                                "E101",
                                format!("enum `{owner}` has no variant `{variant}`"),
                            );
                            for a in args {
                                self.check_expr(a, None);
                            }
                            return Type::Error;
                        }
                        let mut subst: HashMap<String, Type> = HashMap::new();
                        for (arg, pattern) in args.iter().zip(payload_patterns.iter()) {
                            if let Some(actual) = self.guess_type(arg) {
                                Self::unify(pattern, &actual, &mut subst);
                            }
                        }
                        if tpl.type_params.iter().any(|n| !subst.contains_key(n)) {
                            let mut actuals = Vec::new();
                            for (i, arg) in args.iter().enumerate() {
                                let exp =
                                    payload_patterns.get(i).filter(|p| !type_contains_param(p));
                                actuals.push(self.check_expr(arg, exp));
                            }
                            for (pattern, actual) in payload_patterns.iter().zip(actuals.iter()) {
                                if !type_contains_param(actual) {
                                    Self::unify(pattern, actual, &mut subst);
                                }
                            }
                            prechecked = Some(actuals);
                        }
                        let arg_tys: Vec<Type> = tpl
                            .type_params
                            .iter()
                            .map(|n| subst.get(n).cloned().unwrap_or(Type::Error))
                            .collect();
                        if arg_tys.contains(&Type::Error) {
                            self.err(
                                span,
                                "E102",
                                format!(
                                    "cannot infer type arguments of `{owner}`; annotate the type"
                                ),
                            );
                            if prechecked.is_none() {
                                for a in args {
                                    self.check_expr(a, None);
                                }
                            }
                            return Type::Error;
                        }
                        if arg_tys.iter().any(|t| self.contains_ref(t)) {
                            self.err(
                                span,
                                "E203",
                                format!("type arguments of `{owner}` cannot be borrowed values"),
                            );
                        }
                        match self.instantiate_named(owner, &arg_tys, span) {
                            Type::Named(n) => n,
                            _ => return Type::Error,
                        }
                    }
                    _ => owner.clone(),
                };
                if let Some(info) = self.enums.get(&concrete_owner).cloned() {
                    match info.variants.iter().find(|(n, _)| n == variant) {
                        Some((_, payload)) => {
                            let payload = payload.clone();
                            if args.len() != payload.len() {
                                self.err(
                                    span,
                                    "E102",
                                    format!(
                                        "`{owner}::{variant}` takes {} argument(s), found {}",
                                        payload.len(),
                                        args.len()
                                    ),
                                );
                            }
                            for (i, (arg, pty)) in args.iter().zip(payload.iter()).enumerate() {
                                let got = match &prechecked {
                                    Some(actuals) => actuals[i].clone(),
                                    None => self.check_expr(arg, Some(pty)),
                                };
                                self.expect_type(arg.span, pty, &got, "variant argument");
                            }
                            for arg in args.iter().skip(payload.len()) {
                                if prechecked.is_none() {
                                    self.check_expr(arg, None);
                                }
                            }
                            Type::Named(concrete_owner.clone())
                        }
                        None => {
                            self.err(
                                span,
                                "E101",
                                format!("enum `{owner}` has no variant `{variant}`"),
                            );
                            if prechecked.is_none() {
                                for a in args {
                                    self.check_expr(a, None);
                                }
                            }
                            Type::Error
                        }
                    }
                } else {
                    self.err(span, "E101", format!("unknown name `{owner}::{variant}`"));
                    if prechecked.is_none() {
                        for a in args {
                            self.check_expr(a, None);
                        }
                    }
                    Type::Error
                }
            }
        }
    }

    fn check_lambda(
        &mut self,
        span: Span,
        is_async: bool,
        params: &[(String, Option<TypeExpr>, Span)],
        ret: Option<&TypeExpr>,
        body: &Expr,
        expected: Option<&Type>,
    ) -> Type {
        let allow_move = self.allow_capture_move;
        self.allow_capture_move = false;
        let expected_fn = match expected {
            Some(Type::Fn(exp_async, p, r)) => {
                if *exp_async != is_async {
                    self.err(
                        span,
                        "E102",
                        format!(
                            "type mismatch: expected {} closure, found {} closure",
                            if *exp_async { "an async" } else { "a plain" },
                            if is_async { "an async" } else { "a plain" }
                        ),
                    );
                }
                Some((p.clone(), (**r).clone()))
            }
            _ => None,
        };
        if let Some((exp_params, _)) = &expected_fn {
            if exp_params.len() != params.len() {
                self.err(
                    span,
                    "E102",
                    format!(
                        "closure takes {} parameter(s), expected {}",
                        params.len(),
                        exp_params.len()
                    ),
                );
            }
        }
        let mut seen_params: HashSet<&str> = HashSet::new();
        let mut param_tys: Vec<Type> = Vec::new();
        for (i, (pname, pty, pspan)) in params.iter().enumerate() {
            if !seen_params.insert(pname.as_str()) {
                self.err(
                    *pspan,
                    "E101",
                    format!("duplicate closure parameter `{pname}`"),
                );
            }
            let ty = match pty {
                Some(t) => self.resolve_type(t),
                None => match expected_fn.as_ref().and_then(|(p, _)| p.get(i)) {
                    Some(t) => t.clone(),
                    None => {
                        self.err(
                            *pspan,
                            "E102",
                            format!(
                                "cannot infer type of closure parameter `{pname}`; annotate it"
                            ),
                        );
                        Type::Error
                    }
                },
            };
            self.check_type_refs(*pspan, &ty, true, "a closure parameter type");
            param_tys.push(ty);
        }
        let ret_ty = match ret {
            Some(t) => self.resolve_type(t),
            None => match expected_fn.as_ref() {
                Some((_, r)) => r.clone(),
                None => {
                    self.err(
                        span,
                        "E102",
                        "cannot infer closure return type; annotate `-> Type`",
                    );
                    Type::Error
                }
            },
        };
        if self.contains_ref(&ret_ty) {
            self.err(span, "E203", "a closure cannot return a borrowed value");
        }
        if is_async {
            self.check_async_params(span, "closure", &param_tys);
        }
        // captures: free names that resolve to outer variables
        let mut bound: HashSet<String> = params.iter().map(|(n, _, _)| n.clone()).collect();
        let mut free: Vec<String> = Vec::new();
        collect_free_expr(body, &mut bound, &mut free);
        let mut captures: Vec<(String, Type, bool)> = Vec::new();
        for name in &free {
            if let Some(v) = self.lookup(name) {
                if v.moved {
                    self.err(
                        span,
                        "E201",
                        format!("closure captures moved value `{name}`"),
                    );
                }
                if self.contains_ref(&v.ty) {
                    self.err(
                        span,
                        "E203",
                        format!(
                            "closure cannot capture borrowed value `{name}`; borrows do not escape their scope"
                        ),
                    );
                }
                if !self.is_copy(&v.ty) && self.active_borrows().contains_key(name) {
                    self.err(
                        span,
                        "E202",
                        format!("cannot capture `{name}` while it is borrowed"),
                    );
                }
                captures.push((name.clone(), v.ty.clone(), v.mutable));
            }
        }
        self.lambda_captures
            .insert((span.line, span.col), captures.clone());
        // capture by value: non-copy captures move out of the outer scope
        for (name, ty, _) in &captures {
            if !self.is_copy(ty) && self.defer_uses(name) {
                self.err(
                    span,
                    "E201",
                    format!(
                        "cannot move `{name}` into a closure while a `defer` in this scope uses it; the defer runs at scope exit, after the move"
                    ),
                );
            }
            if !self.is_copy(ty) {
                if let Some(v) = self.lookup_mut(name) {
                    v.moved = true;
                }
            }
        }
        let saved_ret = std::mem::replace(&mut self.ret_ty, ret_ty.clone());
        let saved_loop = std::mem::replace(&mut self.loop_depth, 0);
        let saved_labels = std::mem::take(&mut self.loop_labels);
        let saved_async = std::mem::replace(&mut self.in_async, is_async);
        let saved_defer = std::mem::replace(&mut self.in_defer, 0);
        let saved_defer_frames = std::mem::take(&mut self.defer_frames);
        self.scopes.push(HashMap::new());
        for (name, ty, mutable) in &captures {
            self.scopes.last_mut().unwrap().insert(
                name.clone(),
                VarInfo {
                    ty: ty.clone(),
                    mutable: *mutable,
                    moved: false,
                    borrow_of: Vec::new(),
                    captured: !allow_move,
                },
            );
        }
        for ((pname, _, _), pty) in params.iter().zip(param_tys.iter()) {
            self.scopes.last_mut().unwrap().insert(
                pname.clone(),
                VarInfo {
                    ty: pty.clone(),
                    mutable: false,
                    moved: false,
                    borrow_of: Vec::new(),
                    captured: false,
                },
            );
        }
        self.closure_depth += 1;
        let body_ty = self.check_expr(body, Some(&ret_ty));
        self.closure_depth -= 1;
        match &body.kind {
            ExprKind::Block(block) => {
                if block.tail.is_some() {
                    self.expect_type(body.span, &ret_ty, &body_ty, "closure return value");
                } else if ret_ty != Type::Unit
                    && ret_ty != Type::Error
                    && !self.block_always_returns(block)
                {
                    self.err(
                        span,
                        "E102",
                        format!("closure may finish without returning {}", ret_ty.display()),
                    );
                }
            }
            _ => {
                if self.contains_ref(&body_ty) && !self.contains_ref(&ret_ty) {
                    self.err(span, "E203", "a closure cannot return a borrowed value");
                } else {
                    self.expect_type(body.span, &ret_ty, &body_ty, "closure return value");
                }
            }
        }
        self.scopes.pop();
        self.ret_ty = saved_ret;
        self.loop_depth = saved_loop;
        self.loop_labels = saved_labels;
        self.in_async = saved_async;
        self.in_defer = saved_defer;
        self.defer_frames = saved_defer_frames;
        Type::Fn(is_async, param_tys, Box::new(ret_ty))
    }

    /// Structural satisfaction of the two `yev.core` traits
    /// (spec 20.1): `@derive(Clone)` / `@derive(Default)`
    /// generate inherent `clone(self: &Self) -> Self` /
    /// `default() -> Self` methods, and a type with exactly
    /// that inherent method satisfies the core trait bound
    /// without a separate `impl Clone for T` (which would
    /// collide with the derived method). The signature must
    /// match; a same-named method of another shape does not
    /// satisfy the bound.
    fn core_structural_satisfies(&self, owner: &str, trait_name: &str) -> bool {
        let (method, want_self) = match trait_name {
            "Clone" => ("clone", true),
            "Default" => ("default", false),
            _ => return false,
        };
        // Ancestor classes: an inherited derived method counts.
        let mut candidates = vec![owner.to_string()];
        candidates.extend(self.class_chain(owner));
        for cand in candidates {
            if let Some((key, has_self)) = self.methods.get(&(cand.clone(), method.to_string())) {
                if *has_self != want_self {
                    continue;
                }
                if let Some(sig) = self.fns.get(key) {
                    let ret_owner = Self::type_owner_name(&sig.ret).unwrap_or_default();
                    let params_ok = if want_self {
                        sig.params.len() == 1
                            && matches!(&sig.params[0], Type::Ref(false, inner)
                                if Self::type_owner_name(inner).as_deref()
                                    == Some(cand.as_str()))
                    } else {
                        sig.params.is_empty()
                    };
                    if params_ok && ret_owner == cand {
                        return true;
                    }
                }
            }
        }
        false
    }

    fn check_trait_bound(&mut self, span: Span, ty: &Type, trait_name: &str, pname: &str) {
        match ty {
            Type::Error => {}
            Type::Param(p) => {
                let ok = self
                    .current_type_params
                    .iter()
                    .any(|(n, b)| n == p && b.as_deref() == Some(trait_name));
                if !ok {
                    self.err(
                        span,
                        "E102",
                        format!(
                            "type parameter `{p}` does not declare bound `{trait_name}` (required by `{pname}: {trait_name}`)"
                        ),
                    );
                }
            }
            Type::Ref(_, _) => {
                self.err(
                    span,
                    "E102",
                    format!(
                        "{} does not implement trait `{trait_name}` (bound on `{pname}`)",
                        ty.display()
                    ),
                );
            }
            _ => {
                let owner = Self::type_owner_name(ty).unwrap_or_default();
                // A trait implemented for an ancestor class is
                // implemented for every subclass (the method is
                // inherited and dispatches dynamically).
                let satisfied = self.class_satisfies_trait(&owner, trait_name)
                    || self.core_structural_satisfies(&owner, trait_name);
                if !satisfied {
                    self.err(
                        span,
                        "E102",
                        format!(
                            "{} does not implement trait `{trait_name}` (bound on `{pname}`)",
                            ty.display()
                        ),
                    );
                    return;
                }
                // Core-trait element bounds (yev.core, spec 20.1):
                // `List<T>`/`Option<T>`/`Result<T, E>` and generic
                // named types are `Clone` only when their elements
                // are, because the core impls clone elements
                // (see `impl_type_params_for`). `Default` needs
                // the element bound only for generic named types
                // (`Ref<T>`, `Owned<T>`): `List<T>` defaults to
                // `[]` and `Option<T>` to `None` for any `T`.
                let elems: Vec<Type> = match (trait_name, ty) {
                    ("Clone", Type::List(e)) | ("Clone", Type::Option(e)) => {
                        vec![(**e).clone()]
                    }
                    ("Clone", Type::Result(a, b)) => {
                        vec![(**a).clone(), (**b).clone()]
                    }
                    ("Clone", Type::Named(n)) | ("Default", Type::Named(n)) => {
                        generic_instance(n)
                            .map(|(_, args)| args)
                            .unwrap_or_default()
                    }
                    _ => Vec::new(),
                };
                for elem in &elems {
                    self.check_trait_bound(span, elem, trait_name, pname);
                }
            }
        }
    }

    /// `channel::<T>(capacity)` / `channel(capacity)` with an expected
    /// `Channel<T>`: a bounded MPMC channel. Capacity must be at
    /// least 1 at runtime (checked there, exit 101).
    fn check_channel_ctor(
        &mut self,
        span: Span,
        explicit: Option<Vec<Type>>,
        args: &[Expr],
        expected: Option<&Type>,
    ) -> Type {
        self.check_simultaneous_borrows(span, &args.iter().collect::<Vec<_>>());
        if args.len() != 1 {
            self.err(
                span,
                "E102",
                "`channel` takes exactly one capacity argument, e.g. `channel::<Int>(16)`",
            );
        }
        for arg in args {
            self.check_arg(arg, &Type::Int);
        }
        let elem = match explicit {
            Some(tys) => {
                if tys.len() != 1 {
                    self.err(
                        span,
                        "E102",
                        format!("`channel` takes 1 type argument, found {}", tys.len()),
                    );
                    return Type::Error;
                }
                tys.into_iter().next().unwrap()
            }
            None => match expected {
                Some(Type::Named(name)) => match Self::channel_elem(name) {
                    Some(elem) => elem,
                    None => {
                        self.err(
                            span,
                            "E102",
                            "cannot infer the channel element type; use `channel::<T>(capacity)` or annotate `Channel<T>`",
                        );
                        return Type::Error;
                    }
                },
                _ => {
                    self.err(
                        span,
                        "E102",
                        "cannot infer the channel element type; use `channel::<T>(capacity)` or annotate `Channel<T>`",
                    );
                    return Type::Error;
                }
            },
        };
        self.check_channel_elem(span, &elem);
        self.call_instantiations.insert(
            (span.line, span.col),
            ("channel".to_string(), vec![elem.clone()]),
        );
        self.channel_type(&elem)
    }

    /// `downcast::<Dog>(value) -> Result<Dog, Animal>` and
    /// `is_a::<Dog>(&value) -> Bool`: the checked dynamic-type
    /// test. There is no unchecked downcast. `downcast`
    /// consumes its argument; on failure the value comes back
    /// as `Err(value)`, so ownership is never lost. The target
    /// must be related to the static type (subclass, the class
    /// itself, or an ancestor); unrelated casts are E102.
    fn check_cast_builtin(
        &mut self,
        span: Span,
        name: &str,
        explicit: Option<Vec<Type>>,
        args: &[Expr],
    ) -> Type {
        self.check_simultaneous_borrows(span, &args.iter().collect::<Vec<_>>());
        let target = match explicit {
            Some(tys) if tys.len() == 1 => tys.into_iter().next().unwrap(),
            _ => {
                self.err(
                    span,
                    "E102",
                    format!("`{name}` takes one explicit target class: `{name}::<Dog>(value)`"),
                );
                for a in args {
                    self.check_expr(a, None);
                }
                return Type::Error;
            }
        };
        let target_name = match &target {
            Type::Named(n) if self.classes.contains_key(n) => n.clone(),
            other => {
                self.err(
                    span,
                    "E102",
                    format!("`{name}` target must be a class, found {}", other.display()),
                );
                for a in args {
                    self.check_expr(a, None);
                }
                return Type::Error;
            }
        };
        if args.len() != 1 {
            self.err(
                span,
                "E102",
                format!("`{name}` takes exactly one value argument"),
            );
            for a in args {
                self.check_expr(a, None);
            }
            return Type::Error;
        }
        let source = if name == "is_a" {
            // Borrowed: testing the dynamic type never consumes.
            self.check_expr_borrowed(&args[0]).deref()
        } else {
            self.check_expr(&args[0], None)
        };
        let source_name = match &source {
            Type::Named(n) if self.classes.contains_key(n) => n.clone(),
            Type::Error => return Type::Error,
            other => {
                self.err(
                    args[0].span,
                    "E102",
                    format!("`{name}` needs a class value, found {}", other.display()),
                );
                return Type::Error;
            }
        };
        if !self.is_subclass(&target_name, &source_name)
            && !self.is_subclass(&source_name, &target_name)
        {
            self.err(
                span,
                "E102",
                format!(
                    "cannot cast `{source_name}` to unrelated class `{target_name}`: neither is an ancestor of the other"
                ),
            );
            return Type::Error;
        }
        self.call_instantiations.insert(
            (span.line, span.col),
            (name.to_string(), vec![target.clone()]),
        );
        if name == "is_a" {
            Type::Bool
        } else {
            Type::Result(Box::new(target), Box::new(source))
        }
    }

    fn check_generic_call(
        &mut self,
        span: Span,
        name: &str,
        explicit: Option<Vec<Type>>,
        args: &[Expr],
        expected: Option<&Type>,
    ) -> Type {
        if name == "channel" {
            return self.check_channel_ctor(span, explicit, args, expected);
        }
        if name == "downcast" || name == "is_a" {
            return self.check_cast_builtin(span, name, explicit, args);
        }
        let Some(tpl) = self.generic_fns.get(name).cloned() else {
            self.err(span, "E101", format!("`{name}` is not a generic function"));
            for a in args {
                self.check_expr(a, None);
            }
            return Type::Error;
        };
        self.check_simultaneous_borrows(span, &args.iter().collect::<Vec<_>>());
        let sig = self.fns.get(name).cloned().unwrap();
        let mut subst: HashMap<String, Type> = HashMap::new();
        let mut prechecked: Option<Vec<Type>> = None;
        if let Some(tys) = explicit {
            if tys.len() != tpl.type_params.len() {
                self.err(
                    span,
                    "E102",
                    format!(
                        "`{name}` takes {} type argument(s), found {}",
                        tpl.type_params.len(),
                        tys.len()
                    ),
                );
            }
            for ((pname, _), ty) in tpl.type_params.iter().zip(tys.iter()) {
                subst.insert(pname.clone(), ty.clone());
            }
        } else {
            if let Some(exp) = expected {
                // An async generic fn's call result is `Task<ret>`,
                // so inference unifies `ret` with the task's inner.
                let exp_owned;
                let exp = if sig.is_async {
                    exp_owned = match exp {
                        Type::Named(n) => Self::task_elem(n),
                        _ => None,
                    };
                    exp_owned.as_ref()
                } else {
                    Some(exp)
                };
                if let Some(exp) = exp {
                    Self::unify(&sig.ret, exp, &mut subst);
                }
            }
            for (arg, pty) in args.iter().zip(sig.params.iter()) {
                if let Some(actual) = self.guess_type(arg) {
                    Self::unify(pty, &actual, &mut subst);
                }
            }
            if tpl.type_params.iter().any(|(n, _)| !subst.contains_key(n)) {
                // Fallback: check the arguments once and unify their
                // real types (covers if/match/block arguments).
                let mut actuals = Vec::new();
                for (i, arg) in args.iter().enumerate() {
                    let exp = sig
                        .params
                        .get(i)
                        .map(|p| subst_type(p, &subst))
                        .filter(|p| !type_contains_param(p));
                    actuals.push(self.check_expr(arg, exp.as_ref()));
                }
                for (actual, pty) in actuals.iter().zip(sig.params.iter()) {
                    if !type_contains_param(actual) {
                        Self::unify(pty, actual, &mut subst);
                    }
                }
                prechecked = Some(actuals);
            }
        }
        let missing: Vec<&str> = tpl
            .type_params
            .iter()
            .filter(|(n, _)| !subst.contains_key(n))
            .map(|(n, _)| n.as_str())
            .collect();
        if !missing.is_empty() {
            self.err(
                span,
                "E102",
                format!(
                    "cannot infer type argument(s) {} of `{name}`; use {name}::<...>(...)",
                    missing.join(", ")
                ),
            );
            if prechecked.is_none() {
                for a in args {
                    self.check_expr(a, None);
                }
            }
            return Type::Error;
        }
        for (pname, bound) in &tpl.type_params {
            let ty = subst[pname].clone();
            if self.contains_ref(&ty) {
                self.err(
                    span,
                    "E203",
                    format!("type argument `{pname}` of `{name}` cannot be a borrowed value"),
                );
            }
            if let Some(trait_name) = bound {
                self.check_trait_bound(span, &ty, trait_name, pname);
            }
        }
        let arg_tys: Vec<Type> = tpl
            .type_params
            .iter()
            .map(|(n, _)| subst[n].clone())
            .collect();
        let mangled = format!(
            "{}${}",
            name,
            arg_tys.iter().map(type_code).collect::<Vec<_>>().join("$")
        );
        self.call_instantiations
            .insert((span.line, span.col), (name.to_string(), arg_tys));
        if !self.fns.contains_key(&mangled) {
            let concrete = FnSig {
                params: sig.params.iter().map(|t| subst_type(t, &subst)).collect(),
                ret: subst_type(&sig.ret, &subst),
                is_async: sig.is_async,
            };
            self.fns.insert(mangled.clone(), concrete);
            if !subst.values().any(type_contains_param) {
                self.instantiations
                    .push((tpl.clone(), mangled.clone(), subst.clone()));
            }
        }
        let concrete = self.fns.get(&mangled).cloned().unwrap();
        for t in concrete.params.iter().chain(std::iter::once(&concrete.ret)) {
            let t = t.clone();
            self.materialize_type(&t, span);
        }
        if self.contains_ref(&concrete.ret) {
            self.err(
                span,
                "E203",
                format!("`{name}` cannot return a borrowed value"),
            );
        }
        if args.len() != concrete.params.len() {
            self.err(
                span,
                "E102",
                format!(
                    "`{name}` takes {} argument(s), found {}",
                    concrete.params.len(),
                    args.len()
                ),
            );
        }
        for (i, (arg, pty)) in args.iter().zip(concrete.params.iter()).enumerate() {
            match &prechecked {
                Some(actuals) => {
                    self.expect_type(arg.span, pty, &actuals[i], "argument");
                }
                None => {
                    self.check_arg(arg, pty);
                }
            }
        }
        for arg in args.iter().skip(concrete.params.len()) {
            if prechecked.is_none() {
                self.check_expr(arg, None);
            }
        }
        self.call_result(&concrete)
    }

    fn check_call(
        &mut self,
        span: Span,
        callee: &Expr,
        args: &[Expr],
        expected: Option<&Type>,
        discarded: bool,
    ) -> Type {
        // method call: base.method(args)
        if let ExprKind::Field(base, method) = &callee.kind {
            return self.check_method(span, base, method, args, discarded);
        }
        if let ExprKind::Qualified(parts) = &callee.kind {
            return self.check_qualified(span, parts, args, expected, discarded);
        }
        self.check_simultaneous_borrows(span, &args.iter().collect::<Vec<_>>());
        if let ExprKind::Name(name) = &callee.kind {
            if name.starts_with("$macro$") || name == "$named" {
                self.err(span, "E205", "unexpanded macro invocation");
                for arg in args {
                    self.check_expr(arg, None);
                }
                return Type::Error;
            }
            if self.lookup(name).is_none() {
                self.check_deprecated(span, name, &format!("function `{name}`"));
                self.check_must_use(span, name, &format!("`{name}`"), discarded);
            }
            if let Some(v) = self.lookup(name) {
                if let Type::Fn(is_async, params, ret) = v.ty.clone() {
                    if v.moved {
                        self.err(span, "E201", format!("use of moved value `{name}`"));
                    }
                    if args.len() != params.len() {
                        self.err(
                            span,
                            "E102",
                            format!(
                                "closure takes {} argument(s), found {}",
                                params.len(),
                                args.len()
                            ),
                        );
                    }
                    for (arg, pty) in args.iter().zip(params.iter()) {
                        self.check_arg(arg, pty);
                    }
                    for arg in args.iter().skip(params.len()) {
                        self.check_expr(arg, None);
                    }
                    return self.fn_call_result(is_async, &ret);
                }
            }
            if self.generic_fns.contains_key(name) {
                return self.check_generic_call(span, name, None, args, expected);
            }
            match name.as_str() {
                "super" => {
                    self.err(
                        span,
                        "E102",
                        "there is no `super(...)` constructor call in YEV; initialize inherited fields in the class literal (root-to-leaf) or call an associated function such as `super::make(...)`",
                    );
                    for arg in args {
                        self.check_expr(arg, None);
                    }
                    return Type::Error;
                }
                "downcast" | "is_a" => {
                    self.err(
                        span,
                        "E102",
                        format!("`{name}` needs an explicit target class: `{name}::<Dog>(value)`"),
                    );
                    for arg in args {
                        self.check_expr(arg, None);
                    }
                    return Type::Error;
                }
                "class_name" => {
                    if args.len() != 1 {
                        self.err(
                            span,
                            "E102",
                            "`class_name` takes exactly one class value: `class_name(&value)`",
                        );
                    }
                    for arg in args {
                        let t = self.check_expr_borrowed(arg).deref();
                        match &t {
                            Type::Named(n) if self.classes.contains_key(n) => {}
                            Type::Error => {}
                            other => {
                                self.err(
                                    arg.span,
                                    "E102",
                                    format!(
                                        "`class_name` needs a class value, found {}",
                                        other.display()
                                    ),
                                );
                            }
                        }
                    }
                    return Type::Str;
                }
                "to_string" => {
                    if args.len() != 1 {
                        self.err(span, "E102", "`to_string` takes exactly one argument");
                    }
                    for arg in args {
                        let t = self.check_expr_borrowed(arg).deref();
                        if !(t.is_numeric()
                            || matches!(t, Type::Str | Type::Bool | Type::Char | Type::Error))
                        {
                            self.err(
                                arg.span,
                                "E102",
                                format!("`to_string` cannot convert {}", t.display()),
                            );
                        }
                    }
                    return Type::Str;
                }
                "print" | "println" | "eprint" | "eprintln" => {
                    if args.len() != 1 {
                        self.err(span, "E102", format!("`{name}` takes exactly one argument"));
                    }
                    for arg in args {
                        let t = self.check_expr_borrowed(arg).deref();
                        if !(t.is_numeric()
                            || matches!(t, Type::Str | Type::Bool | Type::Char | Type::Error))
                        {
                            self.err(
                                arg.span,
                                "E102",
                                format!("`{name}` cannot print {}", t.display()),
                            );
                        }
                    }
                    return Type::Unit;
                }
                "panic" => {
                    if args.len() != 1 {
                        self.err(span, "E102", "`panic` takes exactly one argument");
                    }
                    for arg in args {
                        self.check_arg(arg, &Type::Ref(false, Box::new(Type::Str)));
                    }
                    return Type::Never;
                }
                "read_file" => {
                    if args.len() != 1 {
                        self.err(span, "E102", "`read_file` takes exactly one argument");
                    }
                    for arg in args {
                        self.check_arg(arg, &Type::Ref(false, Box::new(Type::Str)));
                    }
                    return Type::Result(Box::new(Type::Str), Box::new(Type::Str));
                }
                "write_file" => {
                    if args.len() != 2 {
                        self.err(span, "E102", "`write_file` takes exactly two arguments");
                    }
                    for arg in args {
                        self.check_arg(arg, &Type::Ref(false, Box::new(Type::Str)));
                    }
                    return Type::Bool;
                }
                "tcp_connect" => {
                    if args.len() != 2 {
                        self.err(span, "E102", "`tcp_connect` takes host and port");
                    }
                    if let Some(a) = args.first() {
                        self.check_arg(a, &Type::Ref(false, Box::new(Type::Str)));
                    }
                    if let Some(a) = args.get(1) {
                        self.check_arg(a, &Type::Int);
                    }
                    return Type::Int;
                }
                "tcp_send" => {
                    if args.len() != 2 {
                        self.err(span, "E102", "`tcp_send` takes fd and data");
                    }
                    if let Some(a) = args.first() {
                        self.check_arg(a, &Type::Int);
                    }
                    if let Some(a) = args.get(1) {
                        self.check_arg(a, &Type::Ref(false, Box::new(Type::Str)));
                    }
                    return Type::Bool;
                }
                "tcp_recv" => {
                    if args.len() != 1 {
                        self.err(span, "E102", "`tcp_recv` takes fd");
                    }
                    for arg in args {
                        self.check_arg(arg, &Type::Int);
                    }
                    return Type::Str;
                }
                "tcp_close" => {
                    if args.len() != 1 {
                        self.err(span, "E102", "`tcp_close` takes fd");
                    }
                    for arg in args {
                        self.check_arg(arg, &Type::Int);
                    }
                    return Type::Bool;
                }
                "arg_count" => {
                    if !args.is_empty() {
                        self.err(span, "E102", "`arg_count` takes no arguments");
                    }
                    return Type::Int;
                }
                "arg" => {
                    if args.len() != 1 {
                        self.err(span, "E102", "`arg` takes exactly one argument");
                    }
                    for arg in args {
                        self.check_arg(arg, &Type::Int);
                    }
                    return Type::Str;
                }
                "exit" => {
                    if args.len() != 1 {
                        self.err(span, "E102", "`exit` takes exactly one argument");
                    }
                    for arg in args {
                        self.check_arg(arg, &Type::Int);
                    }
                    return Type::Never;
                }
                _ if conversion_target(name).is_some() => {
                    let target = conversion_target(name).expect("checked");
                    if args.len() != 1 {
                        self.err(span, "E102", format!("`{name}` takes exactly one argument"));
                    }
                    for arg in args {
                        let t = self.check_expr_borrowed(arg);
                        if !conversion_allowed(&t, &target) && t.deref() != Type::Error {
                            self.err(
                                arg.span,
                                "E102",
                                format!(
                                    "cannot convert {} to {} with `{name}`",
                                    t.deref().display(),
                                    target.display()
                                ),
                            );
                        }
                    }
                    return target;
                }
                "input" | "time_ms" | "monotonic_ms" => {
                    if !args.is_empty() {
                        self.err(span, "E102", format!("`{name}` takes no arguments"));
                    }
                    return if name == "input" {
                        Type::Str
                    } else {
                        Type::Int
                    };
                }
                "env" => {
                    if args.len() != 1 {
                        self.err(span, "E102", "`env` takes exactly one argument");
                    }
                    for arg in args {
                        self.check_arg(arg, &Type::Ref(false, Box::new(Type::Str)));
                    }
                    return Type::Option(Box::new(Type::Str));
                }
                "sleep_ms" | "tcp_listen" | "tcp_accept" | "char_string" | "byte_string"
                | "os_random" => {
                    if args.len() != 1 {
                        self.err(span, "E102", format!("`{name}` takes exactly one argument"));
                    }
                    for arg in args {
                        self.check_arg(arg, &Type::Int);
                    }
                    return if name == "sleep_ms" {
                        Type::Unit
                    } else if name == "char_string" || name == "byte_string" || name == "os_random"
                    {
                        Type::Str
                    } else {
                        Type::Int
                    };
                }
                "file_exists" | "remove_file" => {
                    if args.len() != 1 {
                        self.err(span, "E102", format!("`{name}` takes exactly one argument"));
                    }
                    for arg in args {
                        self.check_arg(arg, &Type::Ref(false, Box::new(Type::Str)));
                    }
                    return Type::Bool;
                }
                "channel" => {
                    return self.check_channel_ctor(span, None, args, expected);
                }
                "cancel_token" => {
                    if !args.is_empty() {
                        self.err(span, "E102", "`cancel_token` takes no arguments");
                        for arg in args {
                            self.check_expr(arg, None);
                        }
                    }
                    return self.cancel_token_type();
                }
                "sleep_cancellable" => {
                    if args.len() != 2 {
                        self.err(
                            span,
                            "E102",
                            "`sleep_cancellable` takes a `CancelToken` and a millisecond count, e.g. `sleep_cancellable(token, 100)`",
                        );
                    }
                    if let Some(a) = args.first() {
                        let token = self.cancel_token_type();
                        self.check_arg(a, &token);
                    }
                    if let Some(a) = args.get(1) {
                        self.check_arg(a, &Type::Int);
                    }
                    for arg in args.iter().skip(2) {
                        self.check_expr(arg, None);
                    }
                    return Type::Bool;
                }
                "spawn_cancellable" => {
                    if args.len() != 2 {
                        self.err(
                            span,
                            "E102",
                            "`spawn_cancellable` takes a `CancelToken` and a closure, e.g. `spawn_cancellable(token, || -> Int { ... })`",
                        );
                        for arg in args {
                            self.check_expr(arg, None);
                        }
                        return Type::Error;
                    }
                    let token = self.cancel_token_type();
                    self.check_arg(&args[0], &token);
                    if matches!(
                        args[1].kind,
                        ExprKind::Lambda { .. } | ExprKind::AsyncLambda { .. }
                    ) {
                        self.allow_capture_move = true;
                    }
                    let t = self.check_expr(&args[1], None);
                    self.allow_capture_move = false;
                    match t {
                        Type::Fn(true, _, _) => {
                            self.err(
                                span,
                                "E102",
                                "`spawn_cancellable` takes a plain `fn() -> T` closure; an async closure already returns `Task<T>` when called, so call it directly",
                            );
                            return Type::Error;
                        }
                        Type::Fn(false, params, ret) if params.is_empty() => {
                            // `None` from `join()` means the token
                            // was cancelled before the body started
                            // or by the time it returned; the body
                            // stops early by polling the token (or
                            // `recv_cancellable`/`sleep_cancellable`).
                            let opt = Type::Option(ret);
                            return self.task_type(&opt);
                        }
                        other => {
                            self.err(
                                span,
                                "E102",
                                format!(
                                    "`spawn_cancellable` needs a fn() -> T closure, found {}",
                                    other.display()
                                ),
                            );
                            return Type::Error;
                        }
                    }
                }
                "$generator_new" => {
                    // Synthetic constructor emitted by the parser
                    // for a `lazy generator fn` wrapper: wraps the
                    // producer channel and task in a Generator<T>
                    // box. User code cannot write `$` names.
                    if args.len() != 2 {
                        self.err(span, "E102", "internal generator constructor arity");
                        for arg in args {
                            self.check_expr(arg, None);
                        }
                        return Type::Error;
                    }
                    let chan_ty = self.check_expr(&args[0], None);
                    let elem = match chan_ty.deref() {
                        Type::Named(ref n) => Self::channel_elem(n),
                        _ => None,
                    };
                    let Some(elem) = elem else {
                        self.err(
                            span,
                            "E102",
                            "internal generator constructor needs a channel",
                        );
                        self.check_expr(&args[1], None);
                        return Type::Error;
                    };
                    let task = self.task_type(&Type::Unit);
                    self.check_arg(&args[1], &task);
                    return self.generator_type(&elem);
                }
                "spawn" => {
                    if args.len() != 1 {
                        self.err(span, "E102", "`spawn` takes exactly one closure argument");
                        for arg in args {
                            self.check_expr(arg, None);
                        }
                        return Type::Error;
                    }
                    if matches!(
                        args[0].kind,
                        ExprKind::Lambda { .. } | ExprKind::AsyncLambda { .. }
                    ) {
                        self.allow_capture_move = true;
                    }
                    let t = self.check_expr(&args[0], None);
                    self.allow_capture_move = false;
                    match t {
                        Type::Fn(true, _, _) => {
                            self.err(
                                span,
                                "E102",
                                "`spawn` takes a plain `fn() -> T` closure; an async closure already returns `Task<T>` when called, so call it directly",
                            );
                            return Type::Error;
                        }
                        Type::Fn(false, params, ret) if params.is_empty() => {
                            let encoded = format!("Task${}", type_code(&ret));
                            register_generic_instance(&encoded, "Task", &[(*ret).clone()]);
                            self.structs.entry(encoded.clone()).or_insert(StructInfo {
                                fields: vec![("handle".to_string(), Type::Int)],
                            });
                            return Type::Named(encoded);
                        }
                        other => {
                            self.err(
                                span,
                                "E102",
                                format!(
                                    "`spawn` needs a fn() -> T closure, found {}",
                                    other.display()
                                ),
                            );
                            return Type::Error;
                        }
                    }
                }
                "udp_bind" | "udp_recv" | "udp_recv_from" | "udp_peer_host" | "udp_peer_port"
                | "udp_close" | "udp_local_port" | "file_unlock" => {
                    if args.len() != 1 {
                        self.err(span, "E102", format!("`{name}` takes exactly one argument"));
                    }
                    for arg in args {
                        self.check_arg(arg, &Type::Int);
                    }
                    return match name.as_str() {
                        "udp_recv" | "udp_recv_from" | "udp_peer_host" => Type::Str,
                        "udp_close" | "file_unlock" => Type::Bool,
                        _ => Type::Int,
                    };
                }
                "udp_connect" => {
                    if args.len() != 3 {
                        self.err(span, "E102", "`udp_connect` takes fd, host and port");
                    }
                    if let Some(a) = args.first() {
                        self.check_arg(a, &Type::Int);
                    }
                    if let Some(a) = args.get(1) {
                        self.check_arg(a, &Type::Ref(false, Box::new(Type::Str)));
                    }
                    if let Some(a) = args.get(2) {
                        self.check_arg(a, &Type::Int);
                    }
                    return Type::Bool;
                }
                "udp_send" => {
                    if args.len() != 2 {
                        self.err(span, "E102", "`udp_send` takes fd and data");
                    }
                    if let Some(a) = args.first() {
                        self.check_arg(a, &Type::Int);
                    }
                    if let Some(a) = args.get(1) {
                        self.check_arg(a, &Type::Ref(false, Box::new(Type::Str)));
                    }
                    return Type::Bool;
                }
                "udp_send_to" => {
                    if args.len() != 4 {
                        self.err(span, "E102", "`udp_send_to` takes fd, host, port and data");
                    }
                    if let Some(a) = args.first() {
                        self.check_arg(a, &Type::Int);
                    }
                    if let Some(a) = args.get(1) {
                        self.check_arg(a, &Type::Ref(false, Box::new(Type::Str)));
                    }
                    if let Some(a) = args.get(2) {
                        self.check_arg(a, &Type::Int);
                    }
                    if let Some(a) = args.get(3) {
                        self.check_arg(a, &Type::Ref(false, Box::new(Type::Str)));
                    }
                    return Type::Bool;
                }
                "tcp_set_timeout" | "udp_set_timeout" => {
                    if args.len() != 2 {
                        self.err(span, "E102", format!("`{name}` takes fd and timeout_ms"));
                    }
                    for arg in args {
                        self.check_arg(arg, &Type::Int);
                    }
                    return Type::Bool;
                }
                "rename_file" => {
                    if args.len() != 2 {
                        self.err(span, "E102", "`rename_file` takes old_path and new_path");
                    }
                    for arg in args {
                        self.check_arg(arg, &Type::Ref(false, Box::new(Type::Str)));
                    }
                    return Type::Bool;
                }
                "fsync_file" | "fsync_dir" | "file_try_lock" | "list_dir" | "is_dir"
                | "is_symlink" | "make_dir" | "remove_dir" => {
                    if args.len() != 1 {
                        self.err(span, "E102", format!("`{name}` takes exactly one argument"));
                    }
                    for arg in args {
                        self.check_arg(arg, &Type::Ref(false, Box::new(Type::Str)));
                    }
                    return match name.as_str() {
                        "file_try_lock" => Type::Int,
                        "list_dir" => Type::Result(
                            Box::new(Type::List(Box::new(Type::Str))),
                            Box::new(Type::Str),
                        ),
                        _ => Type::Bool,
                    };
                }
                _ if net12_builtin(name).is_some() || io_builtin(name).is_some() => {
                    let (kinds, ret, _) = net12_builtin(name)
                        .or_else(|| io_builtin(name))
                        .expect("guarded");
                    if args.len() != kinds.len() {
                        self.err(
                            span,
                            "E102",
                            format!("`{name}` takes {} argument(s)", kinds.len()),
                        );
                    }
                    for (arg, kind) in args.iter().zip(kinds.chars()) {
                        match kind {
                            'S' => self.check_arg(arg, &Type::Ref(false, Box::new(Type::Str))),
                            'B' => self.check_arg(arg, &Type::Bool),
                            'L' => self.check_arg(arg, &Type::List(Box::new(Type::Str))),
                            _ => self.check_arg(arg, &Type::Int),
                        };
                    }
                    for arg in args.iter().skip(kinds.len()) {
                        self.check_expr(arg, None);
                    }
                    return net12_ret_type(ret);
                }
                "append_file" => {
                    if args.len() != 2 {
                        self.err(span, "E102", "`append_file` takes exactly two arguments");
                    }
                    for arg in args {
                        self.check_arg(arg, &Type::Ref(false, Box::new(Type::Str)));
                    }
                    return Type::Bool;
                }
                _ => {}
            }
            if let Some(sig) = self.fns.get(name).cloned() {
                if args.len() != sig.params.len() {
                    self.err(
                        span,
                        "E102",
                        format!(
                            "`{name}` takes {} argument(s), found {}",
                            sig.params.len(),
                            args.len()
                        ),
                    );
                }
                for (arg, pty) in args.iter().zip(sig.params.iter()) {
                    self.check_arg(arg, pty);
                }
                for arg in args.iter().skip(sig.params.len()) {
                    self.check_expr(arg, None);
                }
                return self.call_result(&sig);
            }
            self.err(span, "E101", format!("unknown function `{name}`"));
            for arg in args {
                self.check_expr(arg, None);
            }
            return Type::Error;
        }
        let ct = self.check_expr_borrowed(callee);
        if let Type::Fn(is_async, params, ret) = ct {
            if args.len() != params.len() {
                self.err(
                    span,
                    "E102",
                    format!(
                        "closure takes {} argument(s), found {}",
                        params.len(),
                        args.len()
                    ),
                );
            }
            for (arg, pty) in args.iter().zip(params.iter()) {
                self.check_arg(arg, pty);
            }
            for arg in args.iter().skip(params.len()) {
                self.check_expr(arg, None);
            }
            return self.fn_call_result(is_async, &ret);
        }
        for arg in args {
            self.check_expr(arg, None);
        }
        self.err(span, "E102", "value is not callable");
        Type::Error
    }

    /// Arguments must not borrow the method receiver in a way that
    /// conflicts with the receiver borrow itself.
    fn check_args_vs_receiver(
        &mut self,
        span: Span,
        base: &Expr,
        receiver_mut: bool,
        args: &[Expr],
    ) {
        let Some(root) = root_name(base) else {
            return;
        };
        // `super` borrows the current object: its root is `self`.
        let root = if root == "super" && self.lookup("super").is_none() {
            "self".to_string()
        } else {
            root
        };
        // Resolve the receiver root through an existing borrow variable.
        let receiver_roots = self.resolve_borrow_root(&root, receiver_mut);
        for arg in args {
            for (r, m, _) in self.stored_borrows(arg) {
                for (ar, am) in self.resolve_borrow_root(&r, m) {
                    for (rr, rm) in &receiver_roots {
                        if ar == *rr && (am || *rm) {
                            self.err(
                                span,
                                "E202",
                                format!(
                                    "argument borrows `{ar}` while the method receiver also borrows it"
                                ),
                            );
                            return;
                        }
                    }
                }
            }
        }
    }

    fn check_receiver(
        &mut self,
        span: Span,
        base: &Expr,
        base_ty: &Type,
        self_ty: &Type,
        method: &str,
        args: &[Expr],
    ) {
        match self_ty {
            Type::Ref(true, _) => {
                self.check_mutable_base(
                    span,
                    base,
                    base_ty,
                    &format!("call `&mut self` method `{method}`"),
                );
                self.check_args_vs_receiver(span, base, true, args);
            }
            Type::Ref(false, _) => {
                self.check_args_vs_receiver(span, base, false, args);
            }
            _ => {
                // Owning self: consumes the receiver.
                if matches!(base_ty, Type::Ref(_, _)) {
                    self.err(
                        span,
                        "E104",
                        format!(
                            "cannot call owning-`self` method `{method}` through a borrowed value"
                        ),
                    );
                    return;
                }
                // Consuming a computed property's fresh return value
                // does not move (or borrow-conflict) the root.
                if self.place_property(base).is_none() {
                    if let Some(root) = root_name(base) {
                        if let Some(v) = self.lookup(&root) {
                            if v.captured && !self.is_copy(&base_ty.deref()) {
                                self.err(
                                    span,
                                    "E201",
                                    format!("cannot move captured value `{root}` out of a closure"),
                                );
                            }
                            if self.active_borrows().contains_key(&root) {
                                self.err(
                                    span,
                                    "E202",
                                    format!("cannot move `{root}` while it is borrowed"),
                                );
                            }
                        }
                        if !self.is_copy(&base_ty.deref()) {
                            if let Some(v) = self.lookup_mut(&root) {
                                v.moved = true;
                            }
                        }
                    }
                }
            }
        }
    }

    fn check_method(
        &mut self,
        span: Span,
        base: &Expr,
        method: &str,
        args: &[Expr],
        discarded: bool,
    ) -> Type {
        let is_super = self.is_super_base(base);
        let bt = if is_super {
            self.super_receiver_type(span)
        } else {
            self.check_expr_borrowed(base)
        };
        let derefed = bt.deref();
        if let Type::Named(owner) = &derefed {
            // Deprecated/must_use follow the declaring class.
            let decl_owner = self
                .lookup_method(owner, method)
                .map(|(d, _, _)| d)
                .unwrap_or_else(|| Self::base_owner_name(owner));
            let key = format!("{decl_owner}${method}");
            self.check_deprecated(span, &key, &format!("method `{decl_owner}::{method}`"));
            self.check_must_use(span, &key, &format!("`{decl_owner}::{method}`"), discarded);
        }
        self.check_simultaneous_borrows(span, &args.iter().collect::<Vec<_>>());
        if let Type::Param(pname) = &derefed {
            let bound = self
                .current_type_params
                .iter()
                .find(|(n, _)| n == pname)
                .and_then(|(_, b)| b.clone());
            if let Some(trait_name) = bound {
                if let Some(tdecl) = self.traits.get(&trait_name).cloned() {
                    if let Some(m) = tdecl.methods.iter().find(|m| m.name == method) {
                        let raw = self.trait_method_sig(&tdecl, m);
                        let mut subst: HashMap<String, Type> = HashMap::new();
                        subst.insert("Self".to_string(), Type::Param(pname.clone()));
                        let sig = FnSig {
                            params: raw.params.iter().map(|t| subst_type(t, &subst)).collect(),
                            ret: subst_type(&raw.ret, &subst),
                            is_async: raw.is_async,
                        };
                        let has_self = m
                            .params
                            .first()
                            .map(|(n, _, _)| n == "self")
                            .unwrap_or(false);
                        if !has_self {
                            self.err(span, "E102", format!("`{method}` is an associated function of trait `{trait_name}`; it has no receiver"));
                            for a in args {
                                self.check_expr(a, None);
                            }
                            return Type::Error;
                        }
                        if let Some(self_ty) = sig.params.first().cloned() {
                            self.check_receiver(span, base, &bt, &self_ty, method, args);
                        }
                        let rest = &sig.params[1.min(sig.params.len())..];
                        if args.len() != rest.len() {
                            self.err(
                                span,
                                "E102",
                                format!(
                                    "`{method}` takes {} argument(s), found {}",
                                    rest.len(),
                                    args.len()
                                ),
                            );
                        }
                        for (arg, pty) in args.iter().zip(rest.iter()) {
                            self.check_arg(arg, pty);
                        }
                        for arg in args.iter().skip(rest.len()) {
                            self.check_expr(arg, None);
                        }
                        return self.call_result(&sig);
                    }
                }
            }
            self.err(
                span,
                "E101",
                format!("type parameter `{pname}` has no method `{method}`; add a trait bound"),
            );
            for a in args {
                self.check_expr(a, None);
            }
            return Type::Error;
        }
        // User-defined method: exact owner first, then the generic
        // template base (`Box<Int>` -> `impl Box`).
        let owner = match &derefed {
            Type::Named(n) => n.clone(),
            other => Self::type_owner_name(other).unwrap_or_default(),
        };
        // Method resolution order: the static class first, then
        // each ancestor in turn (single inheritance, so the
        // order is total). Dynamic dispatch then selects the
        // override for the object's actual class at runtime.
        let found: Option<(String, bool, String)> = self
            .lookup_method(&owner, method)
            .map(|(decl_owner, key, has_self)| (key, has_self, decl_owner));
        if let Some((key, has_self, decl_owner)) = found {
            // Core `Clone` method call on a generic type
            // (`xs.clone()` for `List<P>`): the element bound
            // must hold, exactly as for `clone::<List<P>>(&xs)`,
            // or the monomorphised body would call a `clone`
            // the element type does not have.
            if method == "clone"
                && self
                    .trait_impls
                    .contains(&("Clone".to_string(), decl_owner.clone()))
            {
                self.check_trait_bound(span, &derefed, "Clone", "Self");
            }
            if !has_self {
                self.err(span, "E102", format!("`{decl_owner}::{method}` is an associated function; call it as `{decl_owner}::{method}(...)`"));
                for a in args {
                    self.check_expr(a, None);
                }
                return Type::Error;
            }
            let raw = self.fns.get(&key).cloned().unwrap();
            let sig = if type_contains_param(&raw.ret) || raw.params.iter().any(type_contains_param)
            {
                match generic_instance(&owner) {
                    Some((_, arg_tys)) => {
                        let subst: HashMap<String, Type> = self
                            .impl_type_params(&decl_owner)
                            .iter()
                            .map(|(n, _)| n.clone())
                            .zip(arg_tys)
                            .collect();
                        FnSig {
                            params: raw.params.iter().map(|t| subst_type(t, &subst)).collect(),
                            ret: subst_type(&raw.ret, &subst),
                            is_async: raw.is_async,
                        }
                    }
                    None => {
                        let subst = Self::builtin_owner_subst(&derefed);
                        if subst.is_empty() {
                            raw
                        } else {
                            FnSig {
                                params: raw.params.iter().map(|t| subst_type(t, &subst)).collect(),
                                ret: subst_type(&raw.ret, &subst),
                                is_async: raw.is_async,
                            }
                        }
                    }
                }
            } else {
                raw
            };
            if let Some((_, decl)) = self.lookup_declared_method(&decl_owner, method) {
                self.check_visibility(span, decl.vis, &decl_owner, &format!("method `{method}`"));
                if is_super && decl.is_abstract {
                    self.err(
                        span,
                        "E102",
                        format!(
                            "`super.{method}(...)` has no parent implementation: `{decl_owner}::{method}` is abstract"
                        ),
                    );
                }
            }
            if is_super {
                match sig.params.first() {
                    Some(Type::Ref(true, _))
                        if !matches!(self.current_self_ty, Some(Type::Ref(true, _))) =>
                    {
                        self.err(
                            span,
                            "E104",
                            format!(
                                "cannot call `&mut self` method `{method}` through `super` in a `&self` method"
                            ),
                        );
                    }
                    Some(Type::Ref(_, _)) => {}
                    _ => {
                        self.err(
                            span,
                            "E104",
                            format!(
                                "cannot call owning-`self` method `{method}` through `super`; `super` borrows the current object"
                            ),
                        );
                    }
                }
                self.check_args_vs_receiver(span, base, false, args);
            } else if let Some(self_ty) = sig.params.first().cloned() {
                self.check_receiver(span, base, &bt, &self_ty, method, args);
            }
            let rest = &sig.params[1.min(sig.params.len())..];
            if args.len() != rest.len() {
                self.err(
                    span,
                    "E102",
                    format!(
                        "`{method}` takes {} argument(s), found {}",
                        rest.len(),
                        args.len()
                    ),
                );
            }
            for (arg, pty) in args.iter().zip(rest.iter()) {
                self.check_arg(arg, pty);
            }
            for arg in args.iter().skip(rest.len()) {
                self.check_expr(arg, None);
            }
            return self.call_result(&sig);
        }
        // A field or computed property holding a closure:
        // `obj.handler(args)` calls the stored/returned closure.
        if let Some(Type::Fn(is_async, params, ret)) = self.readable_field_type(&bt, method) {
            if !self.is_real_field(&bt, method) {
                if let Some((decl_owner, _, _)) = self.property_sig(&bt, method, false) {
                    self.check_deprecated(
                        span,
                        &format!("{decl_owner}$$get${method}"),
                        &format!("property `{method}`"),
                    );
                }
            }
            if args.len() != params.len() {
                self.err(
                    span,
                    "E102",
                    format!(
                        "`{method}` closure takes {} argument(s), found {}",
                        params.len(),
                        args.len()
                    ),
                );
            }
            for (arg, pty) in args.iter().zip(params.iter()) {
                self.check_arg(arg, pty);
            }
            for arg in args.iter().skip(params.len()) {
                self.check_expr(arg, None);
            }
            return self.fn_call_result(is_async, &ret);
        }
        match (&derefed, method) {
            // Channels: the handle is shared and internally
            // synchronized, so methods need neither `mut` nor an
            // owning receiver; they work through `&Channel<T>` and
            // on a captured handle inside `spawn`. `send` moves the
            // value in; on a closed/full (try_send) channel the value
            // comes back as `Err(value)` so ownership is never lost.
            (Type::Named(name), "send") | (Type::Named(name), "try_send")
                if name.starts_with("Channel$") =>
            {
                let elem = Self::channel_elem(name).unwrap_or(Type::Error);
                if args.len() != 1 {
                    self.err(
                        span,
                        "E102",
                        format!("`{method}` takes exactly one value argument"),
                    );
                }
                for arg in args {
                    self.check_arg(arg, &elem);
                }
                Type::Result(Box::new(Type::Unit), Box::new(elem))
            }
            (Type::Named(name), "recv") | (Type::Named(name), "try_recv")
                if name.starts_with("Channel$") =>
            {
                let elem = Self::channel_elem(name).unwrap_or(Type::Error);
                if !args.is_empty() {
                    self.err(span, "E102", format!("`{method}` takes no arguments"));
                    for a in args {
                        self.check_expr(a, None);
                    }
                }
                Type::Option(Box::new(elem))
            }
            (Type::Named(name), "close") | (Type::Named(name), "is_closed")
                if name.starts_with("Channel$") =>
            {
                if !args.is_empty() {
                    self.err(span, "E102", format!("`{method}` takes no arguments"));
                    for a in args {
                        self.check_expr(a, None);
                    }
                }
                Type::Bool
            }
            (Type::Named(name), "len") | (Type::Named(name), "capacity")
                if name.starts_with("Channel$") =>
            {
                if !args.is_empty() {
                    self.err(span, "E102", format!("`{method}` takes no arguments"));
                    for a in args {
                        self.check_expr(a, None);
                    }
                }
                Type::Int
            }
            // Cancellable channel waits: like `recv`/`send`, but a
            // cancelled token wakes the wait. `recv_cancellable`
            // returns `None` on cancellation (as on a closed,
            // drained channel; check `token.is_cancelled()` to
            // tell them apart) and `send_cancellable` returns the
            // value as `Err(value)`. A value that is already
            // queued / a slot that is already free wins over a
            // cancellation that races it.
            (Type::Named(name), "recv_cancellable") if name.starts_with("Channel$") => {
                let elem = Self::channel_elem(name).unwrap_or(Type::Error);
                if args.len() != 1 {
                    self.err(
                        span,
                        "E102",
                        "`recv_cancellable` takes exactly one `CancelToken` argument",
                    );
                }
                for arg in args {
                    let token = self.cancel_token_type();
                    self.check_arg(arg, &token);
                }
                Type::Option(Box::new(elem))
            }
            (Type::Named(name), "send_cancellable") if name.starts_with("Channel$") => {
                let elem = Self::channel_elem(name).unwrap_or(Type::Error);
                if args.len() != 2 {
                    self.err(
                        span,
                        "E102",
                        "`send_cancellable` takes a `CancelToken` and a value, e.g. `ch.send_cancellable(token, value)`",
                    );
                }
                if let Some(a) = args.first() {
                    let token = self.cancel_token_type();
                    self.check_arg(a, &token);
                }
                if let Some(a) = args.get(1) {
                    self.check_arg(a, &elem);
                }
                for arg in args.iter().skip(2) {
                    self.check_expr(arg, None);
                }
                Type::Result(Box::new(Type::Unit), Box::new(elem))
            }
            // Lazy generators: `next`/`close` borrow the handle
            // mutably (declare it with `var`, or pass `&mut`);
            // `take`/`collect` consume it like `join` consumes a
            // task. `close` is idempotent and joins the producer,
            // so its defers have run when `close` returns.
            (Type::Named(name), "next") if name.starts_with("Generator$") => {
                let elem = Self::generator_elem(name).unwrap_or(Type::Error);
                if !args.is_empty() {
                    self.err(span, "E102", "`next` takes no arguments");
                    for a in args {
                        self.check_expr(a, None);
                    }
                }
                self.check_mutable_base(span, base, &bt, "call `next` on a generator");
                Type::Option(Box::new(elem))
            }
            (Type::Named(name), "close") if name.starts_with("Generator$") => {
                if !args.is_empty() {
                    self.err(span, "E102", "`close` takes no arguments");
                    for a in args {
                        self.check_expr(a, None);
                    }
                }
                self.check_mutable_base(span, base, &bt, "call `close` on a generator");
                Type::Bool
            }
            (Type::Named(name), "is_closed") if name.starts_with("Generator$") => {
                if !args.is_empty() {
                    self.err(span, "E102", "`is_closed` takes no arguments");
                    for a in args {
                        self.check_expr(a, None);
                    }
                }
                Type::Bool
            }
            (Type::Named(name), "take") | (Type::Named(name), "collect")
                if name.starts_with("Generator$") =>
            {
                let elem = Self::generator_elem(name).unwrap_or(Type::Error);
                let want = if method == "take" { 1 } else { 0 };
                if args.len() != want {
                    self.err(
                        span,
                        "E102",
                        if method == "take" {
                            "`take` takes exactly one count argument"
                        } else {
                            "`collect` takes no arguments"
                        },
                    );
                }
                for arg in args {
                    self.check_arg(arg, &Type::Int);
                }
                if matches!(bt, Type::Ref(_, _)) {
                    self.err(
                        span,
                        "E202",
                        format!(
                            "cannot `{method}` a generator through a borrowed value; `{method}` consumes the generator"
                        ),
                    );
                } else if self.place_property(base).is_none() {
                    if let Some(root) = root_name(base) {
                        if let Some(v) = self.lookup(&root) {
                            if v.captured {
                                self.err(
                                    span,
                                    "E201",
                                    format!(
                                        "cannot move captured generator `{root}` out of a closure"
                                    ),
                                );
                            }
                        }
                        if self.active_borrows().contains_key(&root) {
                            self.err(
                                span,
                                "E202",
                                format!("cannot `{method}` `{root}` while it is borrowed"),
                            );
                        }
                        if let Some(v) = self.lookup_mut(&root) {
                            v.moved = true;
                        }
                    }
                }
                Type::List(Box::new(elem))
            }
            (Type::Named(name), "cancel") | (Type::Named(name), "is_cancelled")
                if name == "CancelToken" =>
            {
                if !args.is_empty() {
                    self.err(span, "E102", format!("`{method}` takes no arguments"));
                    for a in args {
                        self.check_expr(a, None);
                    }
                }
                Type::Bool
            }
            (Type::Named(name), "join") if name.starts_with("Task$") => {
                if !args.is_empty() {
                    self.err(span, "E102", "`join` takes no arguments");
                    for a in args {
                        self.check_expr(a, None);
                    }
                }
                if matches!(bt, Type::Ref(_, _)) {
                    self.err(
                        span,
                        "E202",
                        "cannot `join` a task through a borrowed value; join consumes the task",
                    );
                } else if self.place_property(base).is_none() {
                    if let Some(root) = root_name(base) {
                        if let Some(v) = self.lookup(&root) {
                            if v.captured {
                                self.err(
                                    span,
                                    "E201",
                                    format!("cannot move captured task `{root}` out of a closure"),
                                );
                            }
                        }
                        if self.active_borrows().contains_key(&root) {
                            self.err(
                                span,
                                "E202",
                                format!("cannot join `{root}` while it is borrowed"),
                            );
                        }
                        // join consumes the task: a second join is a
                        // use-after-move.
                        if let Some(v) = self.lookup_mut(&root) {
                            v.moved = true;
                        }
                    }
                }
                match generic_instance(name) {
                    Some((_, tys)) if tys.len() == 1 => tys[0].clone(),
                    _ => Type::Int,
                }
            }
            (Type::List(elem), "push") => {
                self.check_mutable_base(span, base, &bt, "push");
                self.check_args_vs_receiver(span, base, true, args);
                if args.len() != 1 {
                    self.err(span, "E102", "`push` takes exactly one argument");
                }
                let elem = (**elem).clone();
                for arg in args {
                    self.check_arg(arg, &elem);
                }
                Type::Unit
            }
            (Type::List(elem), "pop") => {
                self.check_mutable_base(span, base, &bt, "pop");
                if !args.is_empty() {
                    self.err(span, "E102", "`pop` takes no arguments");
                    for a in args {
                        self.check_expr(a, None);
                    }
                }
                Type::Option(elem.clone())
            }
            (Type::List(elem), "remove") => {
                self.check_mutable_base(span, base, &bt, "remove from");
                self.check_args_vs_receiver(span, base, true, args);
                if args.len() != 1 {
                    self.err(span, "E102", "`remove` takes exactly one argument");
                }
                for arg in args {
                    self.check_arg(arg, &Type::Int);
                }
                Type::Option(elem.clone())
            }
            (Type::List(elem), "get") => {
                if args.len() != 1 {
                    self.err(span, "E102", "`get` takes exactly one argument");
                }
                for arg in args {
                    self.check_arg(arg, &Type::Int);
                }
                Type::Option(elem.clone())
            }
            (Type::List(elem), "insert") => {
                self.check_mutable_base(span, base, &bt, "insert into");
                self.check_args_vs_receiver(span, base, true, args);
                if args.len() != 2 {
                    self.err(span, "E102", "`insert` takes index and value");
                }
                if let Some(a) = args.first() {
                    self.check_arg(a, &Type::Int);
                }
                if let Some(a) = args.get(1) {
                    let elem = (**elem).clone();
                    self.check_arg(a, &elem);
                }
                for a in args.iter().skip(2) {
                    self.check_expr(a, None);
                }
                Type::Unit
            }
            (Type::List(_), "clear") => {
                self.check_mutable_base(span, base, &bt, "clear");
                if !args.is_empty() {
                    self.err(span, "E102", "`clear` takes no arguments");
                    for a in args {
                        self.check_expr(a, None);
                    }
                }
                Type::Unit
            }
            (Type::List(elem), "contains") => {
                if args.len() != 1 {
                    self.err(span, "E102", "`contains` takes exactly one argument");
                }
                let elem = (**elem).clone();
                for arg in args {
                    let got = self.check_expr_borrowed(arg);
                    self.expect_type(arg.span, &elem, &got.deref(), "contains value");
                }
                Type::Bool
            }
            (Type::Str, "byte_at") => {
                if args.len() != 1 {
                    self.err(span, "E102", "`byte_at` takes exactly one argument");
                }
                for arg in args {
                    self.check_arg(arg, &Type::Int);
                }
                Type::Int
            }
            (Type::Str, "slice") => {
                if args.len() != 2 {
                    self.err(span, "E102", "`slice` takes exactly two arguments");
                }
                for arg in args {
                    self.check_arg(arg, &Type::Int);
                }
                Type::Str
            }
            (Type::List(_), "is_empty") | (Type::Str, "is_empty") => {
                if !args.is_empty() {
                    self.err(span, "E102", "`is_empty` takes no arguments");
                    for a in args {
                        self.check_expr(a, None);
                    }
                }
                Type::Bool
            }
            (Type::Str, "contains") | (Type::Str, "starts_with") | (Type::Str, "ends_with") => {
                if args.len() != 1 {
                    self.err(
                        span,
                        "E102",
                        format!("`{method}` takes exactly one argument"),
                    );
                }
                for arg in args {
                    self.check_arg(arg, &Type::Ref(false, Box::new(Type::Str)));
                }
                Type::Bool
            }
            (Type::Str, "trim") | (Type::Str, "upper") | (Type::Str, "lower") => {
                if !args.is_empty() {
                    self.err(span, "E102", format!("`{method}` takes no arguments"));
                    for a in args {
                        self.check_expr(a, None);
                    }
                }
                Type::Str
            }
            (Type::Str, "repeat") => {
                if args.len() != 1 {
                    self.err(span, "E102", "`repeat` takes exactly one argument");
                }
                for arg in args {
                    self.check_arg(arg, &Type::Int);
                }
                Type::Str
            }
            (Type::List(_), "len") | (Type::Str, "len") => {
                if !args.is_empty() {
                    self.err(span, "E102", "`len` takes no arguments");
                    for a in args {
                        self.check_expr(a, None);
                    }
                }
                Type::Int
            }
            (other, _) if num_method(method).is_some() => {
                let m = num_method(method).expect("guarded");
                match num_method_ret(other, m) {
                    Some(ret) => {
                        if num_method_takes_arg(m) {
                            if args.len() != 1 {
                                self.err(
                                    span,
                                    "E102",
                                    format!("`{method}` takes exactly one argument"),
                                );
                            }
                            for arg in args {
                                self.check_arg(arg, other);
                            }
                        } else {
                            if !args.is_empty() {
                                self.err(span, "E102", format!("`{method}` takes no arguments"));
                                for arg in args {
                                    self.check_expr(arg, None);
                                }
                            }
                        }
                        ret
                    }
                    None => {
                        self.err(
                            span,
                            "E101",
                            format!("{} has no method `{method}`", other.display()),
                        );
                        for arg in args {
                            self.check_expr(arg, None);
                        }
                        Type::Error
                    }
                }
            }
            (Type::Error, _) => {
                for arg in args {
                    self.check_expr(arg, None);
                }
                Type::Error
            }
            (other, _) => {
                self.err(
                    span,
                    "E101",
                    format!("{} has no method `{method}`", other.display()),
                );
                for arg in args {
                    self.check_expr(arg, None);
                }
                Type::Error
            }
        }
    }

    fn pattern_bindings(
        &mut self,
        span: Span,
        pattern: &Pattern,
        st: &Type,
        covered: &mut HashSet<String>,
        has_wildcard: &mut bool,
    ) -> Vec<(String, Type)> {
        let mut bindings = Vec::new();
        match pattern {
            Pattern::Wildcard => *has_wildcard = true,
            Pattern::Binding(name) => {
                *has_wildcard = true;
                bindings.push((name.clone(), st.clone()));
            }
            Pattern::Literal(lit) => {
                let lt = match lit {
                    LitPat::Int(_) => Type::Int,
                    LitPat::Num(v) => num_value_type(*v),
                    LitPat::Str(_) => Type::Str,
                    LitPat::Bool(_) => Type::Bool,
                };
                if lt != *st && *st != Type::Error {
                    self.err(
                        span,
                        "E102",
                        format!(
                            "pattern type {} does not match scrutinee {}",
                            lt.display(),
                            st.display()
                        ),
                    );
                }
                if matches!(lit, LitPat::Bool(_)) {
                    covered.insert(format!("{lit:?}"));
                }
            }
            Pattern::Variant(vname, names) => {
                let variants = self.variants_of(st);
                match variants {
                    Some(vs) => match vs.iter().find(|(n, _)| n == vname) {
                        Some((_, payload)) => {
                            covered.insert(vname.clone());
                            if names.len() != payload.len() {
                                self.err(
                                    span,
                                    "E102",
                                    format!(
                                        "variant `{vname}` binds {} value(s), pattern binds {}",
                                        payload.len(),
                                        names.len()
                                    ),
                                );
                            }
                            for (b, pty) in names.iter().zip(payload.iter()) {
                                if b != "_" {
                                    bindings.push((b.clone(), pty.clone()));
                                }
                            }
                        }
                        None => self.err(
                            span,
                            "E101",
                            format!("{} has no variant `{vname}`", st.display()),
                        ),
                    },
                    None => {
                        if *st != Type::Error {
                            self.err(
                                span,
                                "E102",
                                format!("cannot match {} by variant", st.display()),
                            );
                        }
                    }
                }
            }
            Pattern::Tuple(pats) => match st {
                Type::Tuple(ts) => {
                    if pats.len() != ts.len() {
                        self.err(
                            span,
                            "E102",
                            format!(
                                "tuple pattern has {} element(s), scrutinee has {}",
                                pats.len(),
                                ts.len()
                            ),
                        );
                    }
                    let mut all_cover = pats.len() == ts.len();
                    for (pat, t) in pats.iter().zip(ts.iter()) {
                        let mut sub_covered = HashSet::new();
                        let mut sub_wild = false;
                        bindings.extend(self.pattern_bindings(
                            span,
                            pat,
                            t,
                            &mut sub_covered,
                            &mut sub_wild,
                        ));
                        if !sub_wild {
                            all_cover = false;
                        }
                    }
                    if all_cover {
                        *has_wildcard = true;
                    }
                }
                Type::Error => {}
                other => self.err(
                    span,
                    "E102",
                    format!("tuple pattern cannot match {}", other.display()),
                ),
            },
            Pattern::Range { lo, hi, inclusive } => {
                if !st.is_integer() && *st != Type::Char && *st != Type::Error {
                    self.err(
                        span,
                        "E102",
                        format!(
                            "range pattern can only match an integer type or Char, found {}",
                            st.display()
                        ),
                    );
                }
                for bound in [lo, hi].into_iter().flatten() {
                    if bound.is_char {
                        if *st != Type::Char && *st != Type::Error {
                            self.err(
                                span,
                                "E102",
                                format!(
                                    "range pattern bound type Char does not match scrutinee {}",
                                    st.display()
                                ),
                            );
                        }
                    } else if let Some(sfx) = bound.suffix {
                        let bt = Type::from_name(sfx.type_name()).expect("suffix type");
                        if bt != *st && *st != Type::Error {
                            self.err(
                                span,
                                "E102",
                                format!(
                                    "range pattern bound type {} does not match scrutinee {}",
                                    bt.display(),
                                    st.display()
                                ),
                            );
                        }
                    } else {
                        // An unsuffixed bound adopts the scrutinee
                        // type: an integer type it fits in, or Char
                        // when the value is a codepoint range end.
                        let range = if *st == Type::Char {
                            Some((0, 0x10FFFF))
                        } else {
                            st.int_range()
                        };
                        if let Some((min, max)) = range {
                            if bound.value < min || bound.value > max {
                                self.err(
                                    span,
                                    "E102",
                                    format!(
                                        "range pattern bound {} is out of range for {}",
                                        bound.value,
                                        st.display()
                                    ),
                                );
                            }
                        }
                    }
                }
                let empty = match (lo, hi) {
                    (Some(lo), Some(hi)) => {
                        if *inclusive {
                            lo.value > hi.value
                        } else {
                            lo.value >= hi.value
                        }
                    }
                    _ => false,
                };
                if empty {
                    let text = format!(
                        "{}..{}{}",
                        lo.map(|b| b.value.to_string()).unwrap_or_default(),
                        if *inclusive { "=" } else { "" },
                        hi.map(|b| b.value.to_string()).unwrap_or_default()
                    );
                    self.err(
                        span,
                        "E102",
                        format!("range pattern `{text}` is empty and can never match"),
                    );
                }
            }
            Pattern::At(name, inner) => {
                bindings = self.pattern_bindings(span, inner, st, covered, has_wildcard);
                if bindings.iter().any(|(n, _)| n == name) {
                    self.err(
                        span,
                        "E101",
                        format!("duplicate binding `{name}` in pattern"),
                    );
                } else {
                    bindings.push((name.clone(), st.clone()));
                }
            }
            Pattern::Struct { name, fields, rest } => match st {
                Type::Named(encoded) => {
                    let base = generic_instance(encoded)
                        .map(|(base, _)| base)
                        .unwrap_or_else(|| encoded.clone());
                    if base != *name {
                        self.err(
                            span,
                            "E102",
                            format!("struct pattern `{name}` cannot match {}", st.display()),
                        );
                    } else if let Some(info) = self.structs.get(encoded).cloned() {
                        let mut all_cover = true;
                        let mut seen: HashSet<&str> = HashSet::new();
                        for (field, sub) in fields {
                            if !seen.insert(field.as_str()) {
                                self.err(
                                    span,
                                    "E101",
                                    format!("duplicate field `{field}` in struct pattern"),
                                );
                                continue;
                            }
                            match info.fields.iter().find(|(n, _)| n == field) {
                                Some((_, fty)) if !field.starts_with('$') => {
                                    if let Some((declaring, finfo)) =
                                        self.lookup_field(encoded, field)
                                    {
                                        self.check_visibility(
                                            span,
                                            finfo.vis,
                                            &declaring,
                                            &format!("field `{field}`"),
                                        );
                                    }
                                    let mut sub_covered = HashSet::new();
                                    let mut sub_wild = false;
                                    bindings.extend(self.pattern_bindings(
                                        span,
                                        sub,
                                        fty,
                                        &mut sub_covered,
                                        &mut sub_wild,
                                    ));
                                    if !sub_wild {
                                        all_cover = false;
                                    }
                                }
                                _ => {
                                    // The field error is the diagnostic;
                                    // do not also report the match as
                                    // non-exhaustive for it.
                                    self.err(
                                        span,
                                        "E101",
                                        format!("`{name}` has no field `{field}`"),
                                    );
                                }
                            }
                        }
                        if !rest {
                            let missing: Vec<&str> = info
                                .fields
                                .iter()
                                .map(|(n, _)| n.as_str())
                                .filter(|n| !n.starts_with('$') && !seen.contains(n))
                                .collect();
                            if !missing.is_empty() {
                                self.err(
                                    span,
                                    "E102",
                                    format!(
                                        "struct pattern `{name}` is missing field(s) {}; list them or add `..` to ignore the rest",
                                        missing
                                            .iter()
                                            .map(|n| format!("`{n}`"))
                                            .collect::<Vec<_>>()
                                            .join(", ")
                                    ),
                                );
                            }
                        }
                        if all_cover {
                            *has_wildcard = true;
                        }
                    } else {
                        self.err(
                            span,
                            "E102",
                            format!("struct pattern `{name}` cannot match {}", st.display()),
                        );
                    }
                }
                Type::Error => {}
                other => {
                    self.err(
                        span,
                        "E102",
                        format!("struct pattern `{name}` cannot match {}", other.display()),
                    );
                }
            },
            Pattern::Or(alts) => {
                let mut first_bindings: Option<Vec<(String, Type)>> = None;
                for alt in alts {
                    let b = self.pattern_bindings(span, alt, st, covered, has_wildcard);
                    let mut seen: HashSet<&str> = HashSet::new();
                    for (n, _) in &b {
                        if !seen.insert(n.as_str()) {
                            self.err(span, "E101", format!("duplicate binding `{n}` in pattern"));
                        }
                    }
                    match &first_bindings {
                        None => first_bindings = Some(b),
                        Some(fb) => {
                            let mut a: Vec<(&str, &Type)> =
                                fb.iter().map(|(n, t)| (n.as_str(), t)).collect();
                            let mut c: Vec<(&str, &Type)> =
                                b.iter().map(|(n, t)| (n.as_str(), t)).collect();
                            a.sort_by(|x, y| x.0.cmp(y.0));
                            c.sort_by(|x, y| x.0.cmp(y.0));
                            if a != c {
                                self.err(
                                    span,
                                    "E102",
                                    "or-pattern alternatives must bind the same names with the same types",
                                );
                            }
                        }
                    }
                }
                bindings = first_bindings.unwrap_or_default();
            }
        }
        bindings
    }

    fn check_match(
        &mut self,
        span: Span,
        scrutinee: &Expr,
        arms: &[Arm],
        expected: Option<&Type>,
    ) -> Type {
        // Matching through a borrow does not move the scrutinee;
        // non-Copy payloads bind by shared reference (below).
        let borrowed = match &scrutinee.kind {
            ExprKind::Unary(UnOp::Ref | UnOp::RefMut, _) => true,
            _ => match root_name(scrutinee) {
                Some(root) => self
                    .lookup(&root)
                    .map(|v| matches!(v.ty, Type::Ref(_, _)))
                    .unwrap_or(false),
                None => false,
            },
        };
        let st_raw = if borrowed {
            self.check_expr_borrowed(scrutinee)
        } else {
            self.check_expr(scrutinee, None)
        };
        let st = st_raw.deref();
        let variants = self.variants_of(&st);

        let before = self.snapshot_moved();
        // Moves in a guard happen even if that arm is not taken, so
        // they accumulate across arms; body moves are arm-local.
        let mut guard_state = before.clone();
        let mut covered: HashSet<String> = HashSet::new();
        let mut has_wildcard = false;
        // Unguarded integer intervals, for range/literal
        // exhaustiveness on `Int` (see `int_intervals_cover_all`).
        let mut int_intervals: Vec<(i128, i128)> = Vec::new();
        let mut result_ty: Option<Type> = None;
        let mut arm_states = Vec::new();

        for arm in arms {
            self.restore_moved(&guard_state);
            self.scopes.push(HashMap::new());
            let covered_before = covered.clone();
            let wild_before = has_wildcard;
            let bindings =
                self.pattern_bindings(arm.span, &arm.pattern, &st, &mut covered, &mut has_wildcard);
            for (name, ty) in bindings {
                // Matching through a borrow binds non-Copy
                // payloads by shared reference (`&T`), as in
                // Rust's match ergonomics: the binding can be
                // read and cloned, but not moved out or stored,
                // so ownership stays with the scrutinee. Copy
                // payloads bind by value as before.
                let ty = if borrowed && !self.is_copy(&ty) {
                    Type::Ref(false, Box::new(ty))
                } else {
                    ty
                };
                self.check_type_refs(arm.span, &ty, true, "a pattern binding");
                self.declare(
                    &name,
                    VarInfo {
                        ty,
                        mutable: false,
                        moved: false,
                        borrow_of: Vec::new(),
                        captured: false,
                    },
                    arm.span,
                );
            }
            if let Some(guard) = &arm.guard {
                let gt = self.check_expr(guard, Some(&Type::Bool));
                self.expect_type(guard.span, &Type::Bool, &gt, "match guard");
                covered = covered_before;
                has_wildcard = wild_before;
            } else if st == Type::Char {
                collect_int_intervals(&arm.pattern, 0, 0x10FFFF, &mut int_intervals);
            } else if let Some((min, max)) = st.int_range() {
                collect_int_intervals(&arm.pattern, min, max, &mut int_intervals);
            }
            guard_state = self.snapshot_moved();
            let arm_ty = match &arm.body {
                ArmBody::Expr(e) => self.check_expr(e, expected),
                ArmBody::Block(b) => self.check_block(b, expected),
            };
            result_ty = Some(match result_ty {
                None => arm_ty,
                Some(prev) => self.branch_result(arm.span, prev, arm_ty, "match arm"),
            });
            self.scopes.pop();
            arm_states.push(self.snapshot_moved());
        }

        if !has_wildcard {
            match &variants {
                Some(vs) => {
                    let missing: Vec<&str> = vs
                        .iter()
                        .map(|(n, _)| n.as_str())
                        .filter(|n| !covered.contains(*n))
                        .collect();
                    if !missing.is_empty() {
                        self.err(
                            span,
                            "E103",
                            format!("non-exhaustive match: missing {}", missing.join(", ")),
                        );
                    }
                }
                None => {
                    if st == Type::Bool {
                        if !(covered.contains("Bool(true)") && covered.contains("Bool(false)")) {
                            self.err(span, "E103", "non-exhaustive match on Bool");
                        }
                    } else if st == Type::Char
                        && int_intervals_cover_all(&int_intervals, 0, 0xD7FF)
                        && int_intervals_cover_all(&int_intervals, 0xE000, 0x10FFFF)
                    {
                        // Range/literal arms jointly cover every
                        // Unicode scalar value (the surrogate gap
                        // holds no Char).
                    } else if st
                        .int_range()
                        .is_some_and(|(min, max)| int_intervals_cover_all(&int_intervals, min, max))
                    {
                        // Range/literal arms jointly cover the type.
                    } else if st != Type::Error {
                        self.err(
                            span,
                            "E103",
                            format!("non-exhaustive match on {}; add a `_` arm", st.display()),
                        );
                    }
                }
            }
        }

        self.restore_moved(&before);
        for state in arm_states.iter().chain(std::iter::once(&guard_state)) {
            let current = self.snapshot_moved();
            self.merge_moved(&current, state);
        }
        result_ty.unwrap_or(Type::Unit)
    }
}

pub fn root_name(e: &Expr) -> Option<String> {
    match &e.kind {
        ExprKind::Name(name) => Some(name.clone()),
        ExprKind::Field(base, _) => root_name(base),
        ExprKind::Index(base, _) => root_name(base),
        _ => None,
    }
}

/// Closed integer intervals a pattern matches, for integer
/// exhaustiveness: literals, ranges, or-patterns and `@`
/// contribute; anything else contributes nothing (it is
/// either a binding/wildcard, already tracked, or ill-typed).
/// Open range ends clamp to the scrutinee type's `min`/`max`;
/// `i128` bounds keep `..=MAX` arithmetic overflow-free.
fn collect_int_intervals(p: &Pattern, min: i128, max: i128, out: &mut Vec<(i128, i128)>) {
    match p {
        Pattern::Literal(LitPat::Int(n)) => out.push((*n as i128, *n as i128)),
        Pattern::Literal(LitPat::Num(v)) => {
            if let Some(n) = v.int_value() {
                out.push((n, n));
            } else if let crate::ast::NumValue::Char(c) = v {
                out.push((*c as i128, *c as i128));
            }
        }
        Pattern::Range { lo, hi, inclusive } => {
            let start = lo.map(|b| b.value).unwrap_or(min);
            let end = match hi {
                Some(b) if *inclusive => b.value,
                Some(b) => b.value - 1,
                None => max,
            };
            if start <= end {
                out.push((start, end));
            }
        }
        Pattern::Or(alts) => {
            for alt in alts {
                collect_int_intervals(alt, min, max, out);
            }
        }
        Pattern::At(_, inner) => collect_int_intervals(inner, min, max, out),
        _ => {}
    }
}

/// Do these closed intervals jointly cover `min..=max`?
fn int_intervals_cover_all(intervals: &[(i128, i128)], min: i128, max: i128) -> bool {
    let mut sorted: Vec<(i128, i128)> = intervals.to_vec();
    sorted.sort();
    let mut next = min;
    for (start, end) in sorted {
        if start > next {
            return false;
        }
        next = next.max(end + 1);
        if next > max {
            return true;
        }
    }
    next > max
}

fn pattern_bound_names(p: &Pattern, out: &mut HashSet<String>) {
    match p {
        Pattern::Binding(n) => {
            out.insert(n.clone());
        }
        Pattern::Variant(_, names) => {
            for n in names {
                out.insert(n.clone());
            }
        }
        Pattern::Tuple(subs) => {
            for s in subs {
                pattern_bound_names(s, out);
            }
        }
        Pattern::Or(alts) => {
            for a in alts {
                pattern_bound_names(a, out);
            }
        }
        Pattern::At(n, inner) => {
            out.insert(n.clone());
            pattern_bound_names(inner, out);
        }
        Pattern::Struct { fields, .. } => {
            for (_, sub) in fields {
                pattern_bound_names(sub, out);
            }
        }
        _ => {}
    }
}

fn collect_free_block(b: &Block, bound: &mut HashSet<String>, free: &mut Vec<String>) {
    let saved = bound.clone();
    for stmt in &b.stmts {
        collect_free_stmt(stmt, bound, free);
    }
    if let Some(tail) = &b.tail {
        collect_free_expr(tail, bound, free);
    }
    *bound = saved;
}

fn collect_free_stmt(stmt: &Stmt, bound: &mut HashSet<String>, free: &mut Vec<String>) {
    match stmt {
        Stmt::Let { name, value, .. } => {
            collect_free_expr(value, bound, free);
            bound.insert(name.clone());
        }
        Stmt::LetTuple { names, value, .. } => {
            collect_free_expr(value, bound, free);
            for n in names {
                bound.insert(n.clone());
            }
        }
        Stmt::Assign { place, value, .. } => {
            collect_free_expr(place, bound, free);
            collect_free_expr(value, bound, free);
        }
        Stmt::If {
            cond, then, els, ..
        } => {
            collect_free_expr(cond, bound, free);
            collect_free_block(then, bound, free);
            if let Some(e) = els {
                match &**e {
                    StmtOrBlock::Block(b) => collect_free_block(b, bound, free),
                    StmtOrBlock::If(stmt) => collect_free_stmt(stmt, bound, free),
                }
            }
        }
        Stmt::While { cond, body, .. } => {
            collect_free_expr(cond, bound, free);
            let saved = bound.clone();
            collect_free_block(body, bound, free);
            *bound = saved;
        }
        Stmt::For {
            name,
            from,
            to,
            body,
            ..
        } => {
            collect_free_expr(from, bound, free);
            collect_free_expr(to, bound, free);
            let saved = bound.clone();
            bound.insert(name.clone());
            collect_free_block(body, bound, free);
            *bound = saved;
        }
        Stmt::ForEach {
            name, iter, body, ..
        } => {
            collect_free_expr(iter, bound, free);
            let saved = bound.clone();
            bound.insert(name.clone());
            collect_free_block(body, bound, free);
            *bound = saved;
        }
        Stmt::Return(Some(e), _) => collect_free_expr(e, bound, free),
        Stmt::Expr(e) => collect_free_expr(e, bound, free),
        _ => {}
    }
}

fn collect_free_expr(e: &Expr, bound: &mut HashSet<String>, free: &mut Vec<String>) {
    match &e.kind {
        ExprKind::Name(n) => {
            if !bound.contains(n) && !free.contains(n) {
                free.push(n.clone());
            }
        }
        ExprKind::Unary(_, inner)
        | ExprKind::Try(inner)
        | ExprKind::Await(inner)
        | ExprKind::Yield(inner) => collect_free_expr(inner, bound, free),
        ExprKind::Binary(_, a, b) => {
            collect_free_expr(a, bound, free);
            collect_free_expr(b, bound, free);
        }
        ExprKind::Call(callee, args) => {
            // a plain function name is not a capture unless it is a variable;
            // record it anyway: checker only captures names that are variables
            collect_free_expr(callee, bound, free);
            for a in args {
                collect_free_expr(a, bound, free);
            }
        }
        ExprKind::GenericCall(_, _, args) => {
            for a in args {
                collect_free_expr(a, bound, free);
            }
        }
        ExprKind::Field(base, _) => collect_free_expr(base, bound, free),
        ExprKind::Index(base, idx) => {
            collect_free_expr(base, bound, free);
            collect_free_expr(idx, bound, free);
        }
        ExprKind::ListLit(items) | ExprKind::TupleLit(items) => {
            for i in items {
                collect_free_expr(i, bound, free);
            }
        }
        ExprKind::StructLit(_, fields) => {
            for (_, v, _) in fields {
                collect_free_expr(v, bound, free);
            }
        }
        ExprKind::If(cond, then, els) => {
            collect_free_expr(cond, bound, free);
            collect_free_block(then, bound, free);
            collect_free_block(els, bound, free);
        }
        ExprKind::Block(b) => collect_free_block(b, bound, free),
        ExprKind::Match(scrut, arms) => {
            collect_free_expr(scrut, bound, free);
            for arm in arms {
                let saved = bound.clone();
                pattern_bound_names(&arm.pattern, bound);
                if let Some(g) = &arm.guard {
                    collect_free_expr(g, bound, free);
                }
                match &arm.body {
                    ArmBody::Expr(e) => collect_free_expr(e, bound, free),
                    ArmBody::Block(b) => collect_free_block(b, bound, free),
                }
                *bound = saved;
            }
        }
        ExprKind::Lambda { params, body, .. } | ExprKind::AsyncLambda { params, body, .. } => {
            let saved = bound.clone();
            for (n, _, _) in params {
                bound.insert(n.clone());
            }
            collect_free_expr(body, bound, free);
            *bound = saved;
        }
        ExprKind::Defer(b) => collect_free_block(b, bound, free),
        ExprKind::Select(arms) => {
            for arm in arms {
                match &arm.kind {
                    SelectArmKind::Recv { binding, channel } => {
                        collect_free_expr(channel, bound, free);
                        let saved = bound.clone();
                        if let Some(name) = binding {
                            bound.insert(name.clone());
                        }
                        collect_free_block(&arm.body, bound, free);
                        *bound = saved;
                    }
                    SelectArmKind::Timeout(ms) => {
                        collect_free_expr(ms, bound, free);
                        collect_free_block(&arm.body, bound, free);
                    }
                    SelectArmKind::Default => collect_free_block(&arm.body, bound, free),
                }
            }
        }
        ExprKind::Guard { cond, els } => {
            collect_free_expr(cond, bound, free);
            collect_free_block(els, bound, free);
        }
        _ => {}
    }
}

pub fn type_contains_param(ty: &Type) -> bool {
    match ty {
        Type::Param(_) => true,
        Type::Option(t) | Type::List(t) | Type::Ref(_, t) => type_contains_param(t),
        Type::Result(a, b) => type_contains_param(a) || type_contains_param(b),
        Type::Tuple(ts) => ts.iter().any(type_contains_param),
        Type::Fn(_, ps, r) => ps.iter().any(type_contains_param) || type_contains_param(r),
        Type::Named(n) => generic_instance(n)
            .map(|(_, args)| args.iter().any(type_contains_param))
            .unwrap_or(false),
        _ => false,
    }
}

pub fn collect_pattern_binding_names(pat: &Pattern, out: &mut Vec<String>) {
    match pat {
        Pattern::Binding(n) => out.push(n.clone()),
        Pattern::Tuple(ps) | Pattern::Or(ps) => {
            for p in ps {
                collect_pattern_binding_names(p, out);
            }
        }
        Pattern::Variant(_, names) => {
            for n in names {
                if n != "_" {
                    out.push(n.clone());
                }
            }
        }
        Pattern::At(n, inner) => {
            out.push(n.clone());
            collect_pattern_binding_names(inner, out);
        }
        Pattern::Struct { fields, .. } => {
            for (_, sub) in fields {
                collect_pattern_binding_names(sub, out);
            }
        }
        _ => {}
    }
}

/// Names referenced by a const initializer that are not locally bound.
fn collect_const_refs(e: &Expr, bound: &mut HashSet<String>, out: &mut Vec<String>) {
    match &e.kind {
        ExprKind::Name(n) => {
            if !bound.contains(n) {
                out.push(n.clone());
            }
        }
        ExprKind::Unary(_, i)
        | ExprKind::Try(i)
        | ExprKind::Await(i)
        | ExprKind::Yield(i)
        | ExprKind::Field(i, _) => collect_const_refs(i, bound, out),
        ExprKind::Binary(_, a, b) | ExprKind::Index(a, b) => {
            collect_const_refs(a, bound, out);
            collect_const_refs(b, bound, out);
        }
        ExprKind::Call(c, args) => {
            collect_const_refs(c, bound, out);
            for a in args {
                collect_const_refs(a, bound, out);
            }
        }
        ExprKind::GenericCall(_, _, args) => {
            for a in args {
                collect_const_refs(a, bound, out);
            }
        }
        ExprKind::StructLit(_, fields) => {
            for (_, v, _) in fields {
                collect_const_refs(v, bound, out);
            }
        }
        ExprKind::ListLit(items) | ExprKind::TupleLit(items) => {
            for i in items {
                collect_const_refs(i, bound, out);
            }
        }
        ExprKind::If(c, t, el) => {
            collect_const_refs(c, bound, out);
            collect_const_refs_block(t, bound, out);
            collect_const_refs_block(el, bound, out);
        }
        ExprKind::Match(s, arms) => {
            collect_const_refs(s, bound, out);
            for arm in arms {
                let mut inner = bound.clone();
                let mut names = Vec::new();
                collect_pattern_binding_names(&arm.pattern, &mut names);
                for n in names {
                    inner.insert(n);
                }
                if let Some(g) = &arm.guard {
                    collect_const_refs(g, &mut inner, out);
                }
                match &arm.body {
                    ArmBody::Expr(e) => collect_const_refs(e, &mut inner, out),
                    ArmBody::Block(b) => collect_const_refs_block(b, &mut inner, out),
                }
            }
        }
        ExprKind::Block(b) => collect_const_refs_block(b, bound, out),
        ExprKind::Lambda { params, body, .. } | ExprKind::AsyncLambda { params, body, .. } => {
            let mut inner = bound.clone();
            for (n, _, _) in params {
                inner.insert(n.clone());
            }
            collect_const_refs(body, &mut inner, out);
        }
        ExprKind::Defer(b) => collect_const_refs_block(b, bound, out),
        ExprKind::Select(arms) => {
            for arm in arms {
                match &arm.kind {
                    SelectArmKind::Recv { binding, channel } => {
                        collect_const_refs(channel, bound, out);
                        let mut inner = bound.clone();
                        if let Some(name) = binding {
                            inner.insert(name.clone());
                        }
                        collect_const_refs_block(&arm.body, &mut inner, out);
                    }
                    SelectArmKind::Timeout(ms) => {
                        collect_const_refs(ms, bound, out);
                        collect_const_refs_block(&arm.body, bound, out);
                    }
                    SelectArmKind::Default => collect_const_refs_block(&arm.body, bound, out),
                }
            }
        }
        ExprKind::Guard { cond, els } => {
            collect_const_refs(cond, bound, out);
            collect_const_refs_block(els, bound, out);
        }
        _ => {}
    }
}

fn collect_const_refs_block(b: &Block, bound: &mut HashSet<String>, out: &mut Vec<String>) {
    let mut inner = bound.clone();
    for stmt in &b.stmts {
        match stmt {
            Stmt::Let { name, value, .. } => {
                collect_const_refs(value, &mut inner, out);
                inner.insert(name.clone());
            }
            Stmt::LetTuple { names, value, .. } => {
                collect_const_refs(value, &mut inner, out);
                for n in names {
                    inner.insert(n.clone());
                }
            }
            Stmt::Assign { place, value, .. } => {
                collect_const_refs(place, &mut inner, out);
                collect_const_refs(value, &mut inner, out);
            }
            Stmt::Expr(e) | Stmt::Return(Some(e), _) => collect_const_refs(e, &mut inner, out),
            Stmt::If {
                cond, then, els, ..
            } => {
                collect_const_refs(cond, &mut inner, out);
                collect_const_refs_block(then, &mut inner, out);
                if let Some(el) = els {
                    match &**el {
                        StmtOrBlock::Block(b) => collect_const_refs_block(b, &mut inner, out),
                        StmtOrBlock::If(stmt) => {
                            let mut b = Block {
                                stmts: vec![(**stmt).clone()],
                                tail: None,
                                span: then.span,
                            };
                            collect_const_refs_block(&b, &mut inner, out);
                            b.stmts.clear();
                        }
                    }
                }
            }
            Stmt::While { cond, body, .. } => {
                collect_const_refs(cond, &mut inner, out);
                collect_const_refs_block(body, &mut inner, out);
            }
            Stmt::ForEach {
                name, iter, body, ..
            } => {
                collect_const_refs(iter, &mut inner, out);
                let mut b2 = inner.clone();
                b2.insert(name.clone());
                collect_const_refs_block(body, &mut b2, out);
            }
            Stmt::For {
                name,
                from,
                to,
                body,
                ..
            } => {
                collect_const_refs(from, &mut inner, out);
                collect_const_refs(to, &mut inner, out);
                let mut b2 = inner.clone();
                b2.insert(name.clone());
                collect_const_refs_block(body, &mut b2, out);
            }
            _ => {}
        }
    }
    if let Some(tail) = &b.tail {
        collect_const_refs(tail, &mut inner, out);
    }
}

/// Span keys of every call expression in a block (generic calls are
/// keyed by span in `call_instantiations`).
fn collect_generic_call_spans_block(b: &Block, out: &mut Vec<(usize, usize)>) {
    for stmt in &b.stmts {
        match stmt {
            Stmt::Let { value, .. }
            | Stmt::LetTuple { value, .. }
            | Stmt::Expr(value)
            | Stmt::Return(Some(value), _) => collect_generic_call_spans(value, out),
            Stmt::Assign { place, value, .. } => {
                collect_generic_call_spans(place, out);
                collect_generic_call_spans(value, out);
            }
            Stmt::If {
                cond, then, els, ..
            } => {
                collect_generic_call_spans(cond, out);
                collect_generic_call_spans_block(then, out);
                if let Some(el) = els {
                    match &**el {
                        StmtOrBlock::Block(b) => collect_generic_call_spans_block(b, out),
                        StmtOrBlock::If(stmt) => {
                            let b = Block {
                                stmts: vec![(**stmt).clone()],
                                tail: None,
                                span: then.span,
                            };
                            collect_generic_call_spans_block(&b, out);
                        }
                    }
                }
            }
            Stmt::While { cond, body, .. } => {
                collect_generic_call_spans(cond, out);
                collect_generic_call_spans_block(body, out);
            }
            Stmt::ForEach { iter, body, .. }
            | Stmt::For {
                from: iter, body, ..
            } => {
                collect_generic_call_spans(iter, out);
                collect_generic_call_spans_block(body, out);
            }
            _ => {}
        }
    }
    if let Some(tail) = &b.tail {
        collect_generic_call_spans(tail, out);
    }
}

fn collect_generic_call_spans(e: &Expr, out: &mut Vec<(usize, usize)>) {
    match &e.kind {
        ExprKind::Call(c, args) => {
            out.push((e.span.line, e.span.col));
            collect_generic_call_spans(c, out);
            for a in args {
                collect_generic_call_spans(a, out);
            }
        }
        ExprKind::GenericCall(_, _, args) => {
            out.push((e.span.line, e.span.col));
            for a in args {
                collect_generic_call_spans(a, out);
            }
        }
        ExprKind::Unary(_, i)
        | ExprKind::Try(i)
        | ExprKind::Await(i)
        | ExprKind::Yield(i)
        | ExprKind::Field(i, _) => collect_generic_call_spans(i, out),
        ExprKind::Binary(_, a, b) | ExprKind::Index(a, b) => {
            collect_generic_call_spans(a, out);
            collect_generic_call_spans(b, out);
        }
        ExprKind::StructLit(_, fields) => {
            for (_, v, _) in fields {
                collect_generic_call_spans(v, out);
            }
        }
        ExprKind::ListLit(items) | ExprKind::TupleLit(items) => {
            for i in items {
                collect_generic_call_spans(i, out);
            }
        }
        ExprKind::If(c, t, el) => {
            collect_generic_call_spans(c, out);
            collect_generic_call_spans_block(t, out);
            collect_generic_call_spans_block(el, out);
        }
        ExprKind::Match(s, arms) => {
            collect_generic_call_spans(s, out);
            for arm in arms {
                if let Some(g) = &arm.guard {
                    collect_generic_call_spans(g, out);
                }
                match &arm.body {
                    ArmBody::Expr(e) => collect_generic_call_spans(e, out),
                    ArmBody::Block(b) => collect_generic_call_spans_block(b, out),
                }
            }
        }
        ExprKind::Block(b) | ExprKind::Defer(b) => collect_generic_call_spans_block(b, out),
        ExprKind::Lambda { body, .. } | ExprKind::AsyncLambda { body, .. } => {
            collect_generic_call_spans(body, out)
        }
        ExprKind::Select(arms) => {
            for arm in arms {
                match &arm.kind {
                    SelectArmKind::Recv { channel, .. } => collect_generic_call_spans(channel, out),
                    SelectArmKind::Timeout(ms) => collect_generic_call_spans(ms, out),
                    SelectArmKind::Default => {}
                }
                collect_generic_call_spans_block(&arm.body, out);
            }
        }
        ExprKind::Guard { cond, els } => {
            collect_generic_call_spans(cond, out);
            collect_generic_call_spans_block(els, out);
        }
        _ => {}
    }
}

#[cfg(test)]
mod async_defer_select_tests {
    use super::Checker;

    fn check(src: &str) -> Result<(), crate::diag::Diagnostic> {
        let tokens = crate::lexer::lex(src).expect("lex");
        let prog = crate::parser::Parser::new(tokens)
            .parse_program()
            .expect("parse");
        match Checker::new().check_program(&prog).into_iter().next() {
            None => Ok(()),
            Some(d) => Err(d),
        }
    }

    fn code(src: &str) -> &'static str {
        check(src).unwrap_err().code
    }

    #[test]
    fn async_await_defer_select_guard_accepted() {
        check(
            "async fn f(x: Int) -> Int { return x * 2; } \
             async fn main() -> Int { \
                 defer { println(1); } \
                 guard true else { return 1; } \
                 let ch: Channel<Int> = channel(1); \
                 select { v = ch.recv() => { println(2); }, \
                          default => { println(3); }, } \
                 println(await f(21)); \
                 println(await 7); \
                 return 0; \
             }",
        )
        .expect("valid async program");
    }

    #[test]
    fn await_outside_async_is_e204() {
        assert_eq!(
            code(
                "async fn f() -> Int { return 1; } \
                  fn main() -> Int { println(await f()); return 0; }"
            ),
            "E204"
        );
        // A plain closure inside an async fn is not async.
        assert_eq!(
            code(
                "async fn f() -> Int { return 1; } \
                  async fn main() -> Int { \
                      let g: fn() -> Int = || -> Int { return await f(); }; \
                      println(g()); return 0; }"
            ),
            "E204"
        );
    }

    #[test]
    fn async_borrowed_params_are_e203() {
        assert_eq!(
            code(
                "async fn f(x: &Int) -> Int { return 1; } \
                  fn main() -> Int { return 0; }"
            ),
            "E203"
        );
        assert_eq!(
            code(
                "struct S { v: Int } \
                  impl S { async fn get(self: &Self) -> Int { return self.v; } } \
                  fn main() -> Int { return 0; }"
            ),
            "E203"
        );
        assert_eq!(
            code(
                "fn main() -> Int { \
                      let f: async fn(&Int) -> Int = \
                          async |x: &Int| -> Int { return 1; }; \
                      return 0; }"
            ),
            "E203"
        );
    }

    #[test]
    fn async_effect_mismatch_is_e102() {
        assert_eq!(
            code(
                "fn f(x: Int) -> Int { return x; } \
                  fn main() -> Int { let g: async fn(Int) -> Int = f; return 0; }"
            ),
            "E102"
        );
        assert_eq!(
            code(
                "fn main() -> Int { \
                      let t: Task<Int> = spawn(async || -> Int { return 1; }); \
                      return 0; }"
            ),
            "E102"
        );
        assert_eq!(
            code(
                "trait T { async fn m(self: Self) -> Int; } \
                  struct S { v: Int } \
                  impl T for S { fn m(self: Self) -> Int { return 1; } } \
                  fn main() -> Int { return 0; }"
            ),
            "E102"
        );
    }

    #[test]
    fn defer_move_rules_are_e201() {
        assert_eq!(
            code(
                "fn consume(s: String) -> Int { return s.len(); } \
                  fn main() -> Int { let s: String = \"x\"; \
                      defer { println(consume(s)); } println(s); return 0; }"
            ),
            "E201"
        );
        assert_eq!(
            code(
                "fn consume(s: String) -> Int { return s.len(); } \
                  fn main() -> Int { let s: String = \"x\"; \
                      defer { println(s); } println(consume(s)); return 0; }"
            ),
            "E201"
        );
        assert_eq!(
            code("fn main() -> Int { defer { return 1; } return 0; }"),
            "E102"
        );
    }

    #[test]
    fn borrowed_place_field_move_is_e201() {
        // Regression: extracting a closure stored in a struct field
        // inside a list inside a struct, through `&mut`, aliased the
        // stored closure box; dropping the extraction freed it and
        // the second extraction segfaulted. The place root is
        // borrowed, so the move is rejected however deep the chain.
        assert_eq!(
            code(
                "struct H { name: String, f: fn(String) -> String } \
                 struct R { hs: List<H> } \
                 fn call(r: &mut R, x: String) -> String { \
                     let g = r.hs[0].f; return g(x); } \
                 fn main() -> Int { let prefix = \"hi \"; \
                     var r = R { hs: [H { name: \"a\", \
                         f: |x: String| prefix + x }] }; \
                     println(call(&mut r, \"one\")); \
                     println(call(&mut r, \"two\")); return 0; }"
            ),
            "E201"
        );
        // Same hole through a plain field chain, a tuple, a String
        // field, and a closure capture.
        assert_eq!(
            code(
                "struct H { f: fn(Int) -> Int } struct R { h: H } \
                 fn get(r: &R) -> fn(Int) -> Int { return r.h.f; } \
                 fn main() -> Int { return 0; }"
            ),
            "E201"
        );
        assert_eq!(
            code(
                "struct H { name: String } \
                 fn get(p: &(H, Int)) -> String { return p.0.name; } \
                 fn main() -> Int { return 0; }"
            ),
            "E201"
        );
        assert_eq!(
            code(
                "struct H { f: fn(Int) -> Int } \
                 fn main() -> Int { \
                     let h = H { f: |x: Int| x + 1 }; \
                     let outer: fn(Int) -> Int = |x: Int| -> Int { \
                         let g = h.f; return g(x); }; \
                     println(outer(1)); return 0; }"
            ),
            "E201"
        );
        // Copy fields and borrowed reads through the same chain
        // stay legal, as does extracting from an owned root (the
        // root moves with the field).
        check(
            "struct H { name: String, n: Int } struct R { hs: List<H> } \
             fn read(r: &mut R) -> Int { \
                 println(r.hs[0].name); return r.hs[0].n; } \
             fn main() -> Int { \
                 var r = R { hs: [H { name: \"a\", n: 1 }] }; \
                 println(read(&mut r)); return 0; }",
        )
        .expect("copy field and borrowed read through a place chain");
        check(
            "struct H { f: fn(Int) -> Int } \
             fn main() -> Int { \
                 var hs: List<H> = [H { f: |x: Int| x + 1 }]; \
                 let g = hs[0].f; println(g(1)); println(g(2)); \
                 return 0; }",
        )
        .expect("extracting from an owned root moves the root");
    }

    #[test]
    fn select_and_guard_rules_are_e102() {
        assert_eq!(
            code(
                "fn main() -> Int { let ch: Channel<Int> = channel(1); \
                      select { v = ch.recv() => { println(1); }, \
                               timeout(1) => { println(2); }, \
                               default => { println(3); }, } return 0; }"
            ),
            "E102"
        );
        assert_eq!(
            code(
                "fn main() -> Int { let x: Int = 1; \
                      select { v = x.recv() => { println(1); }, } return 0; }"
            ),
            "E102"
        );
        assert_eq!(
            code("fn main() -> Int { guard true else { println(1); } return 0; }"),
            "E102"
        );
    }
    #[test]
    fn deprecated_and_must_use_are_e205() {
        assert_eq!(
            code(
                "@deprecated(\"use new_fn\") fn old_fn() -> Int { return 1; } \
                  fn main() -> Int { return old_fn(); }"
            ),
            "E205"
        );
        // @allow(deprecated) and self-recursion are exempt.
        check(
            "@deprecated fn old_fn(n: Int) -> Int { \
                  if n <= 0 { return 0; } return old_fn(n - 1); } \
              @allow(deprecated) fn main() -> Int { return old_fn(2); }",
        )
        .unwrap();
        assert_eq!(
            code(
                "@must_use fn compute() -> Int { return 1; } \
                  fn main() -> Int { compute(); return 0; }"
            ),
            "E205"
        );
        check(
            "@must_use fn compute() -> Int { return 1; } \
              fn main() -> Int { return compute(); }",
        )
        .unwrap();
    }
}
