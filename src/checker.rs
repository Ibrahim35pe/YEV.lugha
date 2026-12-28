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
    /// Fixed-size array `Array<T, N>` (list representation,
    /// length checked at construction).
    Array(Box<Type>, usize),
    /// Boxed trait object `dyn Trait`, with
    /// associated-type bindings (`dyn Iter<Item =
    /// Int>`, closure29-d; sorted by associated name).
    Dyn(String, Vec<(String, Type)>),
    Int128,
    UInt128,
    Float16,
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

/// Operator-overloading convention (closure17-e completes
/// the set): a binary operator on a user type calls the
/// method of this name on the left operand, when declared.
/// Shared by the checker and YIR lowering so the two cannot
/// drift. `!=` additionally falls back to `!eq(...)`.
pub fn operator_method_name(op: BinOp) -> Option<&'static str> {
    match op {
        BinOp::Add => Some("add"),
        BinOp::Sub => Some("sub"),
        BinOp::Mul => Some("mul"),
        BinOp::Div => Some("div"),
        BinOp::Mod => Some("rem"),
        BinOp::Eq => Some("eq"),
        BinOp::NotEq => Some("ne"),
        BinOp::Lt => Some("lt"),
        BinOp::Le => Some("le"),
        BinOp::Gt => Some("gt"),
        BinOp::Ge => Some("ge"),
        BinOp::BitAnd => Some("bitand"),
        BinOp::BitOr => Some("bitor"),
        BinOp::BitXor => Some("bitxor"),
        BinOp::Shl => Some("shl"),
        BinOp::Shr => Some("shr"),
        BinOp::And | BinOp::Or => None,
    }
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
        NumValue::Int128(_) => Type::Int128,
        NumValue::UInt128(_) => Type::UInt128,
        NumValue::Float16(_) => Type::Float16,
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
    ("udp_set_ecn", "II", "B", "yev_rt_udp_set_ecn"),
    ("udp_get_ecn", "I", "I", "yev_rt_udp_get_ecn"),
    ("udp_set_recv_ecn", "IB", "B", "yev_rt_udp_set_recv_ecn"),
    ("udp_recv_from_ecn", "I", "S", "yev_rt_udp_recv_from_ecn"),
    ("udp_last_recv_ecn", "", "I", "yev_rt_udp_last_recv_ecn"),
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
    (
        "net_dnssec_last_status",
        "",
        "I",
        "yev_rt_net_dnssec_last_status",
    ),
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
    // Closure27-c Stage 11 tails: NSS, getaddrinfo
    // sorting, unbound sockets, batch senders, connect
    // error aggregation.
    ("net_nss_hosts", "", "S", "yev_rt_net_nss_hosts"),
    ("net_sort_addresses", "S", "S", "yev_rt_net_sort_addresses"),
    ("net_connect_errors", "", "S", "yev_rt_net_connect_errors"),
    ("sock_open", "II", "I", "yev_rt_sock_open"),
    ("sock_bind", "ISI", "B", "yev_rt_sock_bind"),
    ("sock_listen", "II", "B", "yev_rt_sock_listen"),
    ("sock_connect", "ISI", "B", "yev_rt_sock_connect"),
    (
        "udp_recv_batch_from",
        "III",
        "S",
        "yev_rt_udp_recv_batch_from",
    ),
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
/// kind 0=file, 1=directory, 2=symlink, 3=other;
/// io_statvfs fields: [errno, block_size, fragment_size,
/// total_blocks, free_blocks, available_blocks, total_inodes,
/// free_inodes, available_inodes, fsid, flags, name_max]).
/// The errno
/// return of the `I` operations is 0 on success. `io_watch_open`
/// returns a watch handle (>= 0) or the negative errno;
/// `io_watch_next(handle, timeout_ms)` returns "" on timeout,
/// "E<errno>" on error, otherwise one "<mask> <name-len> <name>"
/// record per pending kernel event, each terminated by '\n'
/// (name is "" for the watched path itself; masks are the
/// inotify IN_* bits). Semantics: docs/closure-io.md.
pub const IO_BUILTINS: &[(&str, &str, &str, &str)] = &[
    ("io_read_file", "S", "R", "yev_rt_io_read_file"),
    ("io_read_range", "SII", "R", "yev_rt_io_read_range"),
    ("io_write_file", "SS", "I", "yev_rt_io_write_file"),
    ("io_append_file", "SS", "I", "yev_rt_io_append_file"),
    ("io_copy_file", "SS", "I", "yev_rt_io_copy_file"),
    ("io_rename", "SS", "I", "yev_rt_io_rename"),
    ("io_remove", "S", "I", "yev_rt_io_remove"),
    ("io_mkdir", "S", "I", "yev_rt_io_mkdir"),
    ("io_rmdir", "S", "I", "yev_rt_io_rmdir"),
    ("io_list_dir", "S", "D", "yev_rt_io_list_dir"),
    ("io_stat", "SB", "N", "yev_rt_io_stat"),
    ("io_statvfs", "S", "N", "yev_rt_io_statvfs"),
    ("io_watch_open", "S", "I", "yev_rt_io_watch_open"),
    ("io_watch_next", "II", "S", "yev_rt_io_watch_next"),
    ("io_watch_close", "I", "B", "yev_rt_io_watch_close"),
    ("io_chmod", "SI", "I", "yev_rt_io_chmod"),
    ("io_open_rw", "SB", "I", "yev_rt_io_open_rw"),
    ("io_pread", "III", "R", "yev_rt_io_pread"),
    ("io_pwrite", "IIS", "I", "yev_rt_io_pwrite"),
    ("io_lock_range", "IIIB", "I", "yev_rt_io_lock_range"),
    ("io_unlock_range", "III", "I", "yev_rt_io_unlock_range"),
    ("io_close_fd", "I", "I", "yev_rt_io_close_fd"),
    ("io_fsync_fd", "I", "I", "yev_rt_io_fsync_fd"),
    ("io_ftruncate", "II", "I", "yev_rt_io_ftruncate"),
    // Closure27-e: OS thread id (gettid), so debugger/trace
    // events can carry per-thread identity. Main thread id
    // equals the pid; spawned threads differ.
    ("io_thread_id", "", "I", "yev_rt_io_thread_id"),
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
        "toInt128" => Type::Int128,
        "toUInt128" => Type::UInt128,
        "toFloat16" => Type::Float16,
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
    /// Float16 bit pattern (binary16 in the low 16 bits).
    Float16(u16),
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
        // UInt128::MAX does not fit the i128 payload; it
        // is carried as the all-ones bit pattern (-1) and
        // boxed as [lo, hi] by the lowering (closure 26-a).
        if ty == Type::UInt128 {
            return match name {
                "MIN" => Some((ty, AssocConst::Int(0))),
                "MAX" => Some((ty, AssocConst::Int(-1))),
                _ => None,
            };
        }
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
        // Closure50-a: Float16 associated constants, matching
        // Float/Float32 (MAX/MIN are the largest/smallest
        // finite values, MIN_POSITIVE the smallest normal,
        // EPSILON the gap above 1.0). Bit patterns are
        // binary16: 65504, -65504, 2^-14, 2^-10, infinities, NaN.
        (Type::Float16, "MAX") => Some((ty.clone(), AssocConst::Float16(0x7bff))),
        (Type::Float16, "MIN") => Some((ty.clone(), AssocConst::Float16(0xfbff))),
        (Type::Float16, "MIN_POSITIVE") => Some((ty.clone(), AssocConst::Float16(0x0400))),
        (Type::Float16, "EPSILON") => Some((ty.clone(), AssocConst::Float16(0x1400))),
        (Type::Float16, "INFINITY") => Some((ty.clone(), AssocConst::Float16(0x7c00))),
        (Type::Float16, "NEG_INFINITY") => Some((ty.clone(), AssocConst::Float16(0xfc00))),
        (Type::Float16, "NAN") => Some((ty.clone(), AssocConst::Float16(0x7e00))),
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
            Type::Array(t, n) => format!("Array<{}, {}>", t.display(), n),
            Type::Dyn(t, binds) => {
                let binds: Vec<String> = binds
                    .iter()
                    .map(|(n, ty)| format!("{n} = {}", ty.display()))
                    .collect();
                match generic_instance(t) {
                    Some((base, args)) => {
                        let mut parts: Vec<String> = args.iter().map(|a| a.display()).collect();
                        parts.extend(binds);
                        format!("dyn {base}<{}>", parts.join(", "))
                    }
                    None if binds.is_empty() => format!("dyn {t}"),
                    None => format!("dyn {t}<{}>", binds.join(", ")),
                }
            }
            Type::Int128 => "Int128".into(),
            Type::UInt128 => "UInt128".into(),
            Type::Float16 => "Float16".into(),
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
            "Int128" => Type::Int128,
            "UInt128" => Type::UInt128,
            "Float16" => Type::Float16,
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
                | Type::Int128
                | Type::UInt128
        )
    }
    pub fn is_signed_int(&self) -> bool {
        matches!(
            self,
            Type::Int | Type::Int8 | Type::Int16 | Type::Int32 | Type::Int128
        )
    }
    pub fn is_float(&self) -> bool {
        matches!(self, Type::Float | Type::Float32 | Type::Float16)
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
            Type::Int128 | Type::UInt128 => 128,
            _ => return None,
        })
    }
    /// Inclusive value range of an integer type, as i128.
    pub fn int_range(&self) -> Option<(i128, i128)> {
        let bits = self.int_bits()?;
        if bits >= 128 {
            // i128 cannot hold the UInt128 maximum; callers
            // only range-check narrower literals.
            return Some((i128::MIN, i128::MAX));
        }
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
        Type::Array(t, n) => format!("Array{}{}", n, enc(type_code(t))),
        Type::Dyn(t, binds) => format!(
            "Dyn{}{}{}",
            enc(t.clone()),
            binds.len(),
            binds
                .iter()
                .map(|(n, ty)| format!("{}{}", enc(n.clone()), enc(type_code(ty))))
                .collect::<String>()
        ),
        Type::Int128 => "Int128".into(),
        Type::UInt128 => "UInt128".into(),
        Type::Float16 => "Float16".into(),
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

pub fn subst_type_expr(te: &TypeExpr, subst: &HashMap<String, TypeExpr>) -> TypeExpr {
    match te {
        TypeExpr::Named(name, _) => subst.get(name).cloned().unwrap_or_else(|| te.clone()),
        TypeExpr::Option(inner, span) => {
            TypeExpr::Option(Box::new(subst_type_expr(inner, subst)), *span)
        }
        TypeExpr::Result(a, b, span) => TypeExpr::Result(
            Box::new(subst_type_expr(a, subst)),
            Box::new(subst_type_expr(b, subst)),
            *span,
        ),
        TypeExpr::List(inner, span) => {
            TypeExpr::List(Box::new(subst_type_expr(inner, subst)), *span)
        }
        TypeExpr::Tuple(items, span) => TypeExpr::Tuple(
            items.iter().map(|i| subst_type_expr(i, subst)).collect(),
            *span,
        ),
        TypeExpr::Generic(name, args, span) if name == "$assoc_bind" => TypeExpr::Generic(
            name.clone(),
            args.iter()
                .enumerate()
                .map(|(i, a)| {
                    if i == 0 {
                        a.clone()
                    } else {
                        subst_type_expr(a, subst)
                    }
                })
                .collect(),
            *span,
        ),
        TypeExpr::Generic(name, args, span) => TypeExpr::Generic(
            name.clone(),
            args.iter().map(|a| subst_type_expr(a, subst)).collect(),
            *span,
        ),
        TypeExpr::Fn(params, ret, span) => TypeExpr::Fn(
            params.iter().map(|a| subst_type_expr(a, subst)).collect(),
            Box::new(subst_type_expr(ret, subst)),
            *span,
        ),
        TypeExpr::Ref(m, inner, span) => {
            TypeExpr::Ref(*m, Box::new(subst_type_expr(inner, subst)), *span)
        }
    }
}

pub fn subst_type(ty: &Type, subst: &HashMap<String, Type>) -> Type {
    match ty {
        Type::Param(n) => {
            if let Some(t) = subst.get(n) {
                return t.clone();
            }
            // `Self::Item` with Self := T becomes `T::Item`.
            if let Some((owner, assoc)) = n.split_once("::") {
                if let Some(Type::Param(p)) = subst.get(owner) {
                    return Type::Param(format!("{p}::{assoc}"));
                }
            }
            ty.clone()
        }
        Type::Option(t) => Type::Option(Box::new(subst_type(t, subst))),
        Type::Result(a, b) => Type::Result(
            Box::new(subst_type(a, subst)),
            Box::new(subst_type(b, subst)),
        ),
        Type::List(t) => Type::List(Box::new(subst_type(t, subst))),
        Type::Tuple(ts) => Type::Tuple(ts.iter().map(|t| subst_type(t, subst)).collect()),
        Type::Dyn(name, binds) => Type::Dyn(
            name.clone(),
            binds
                .iter()
                .map(|(n, t)| (n.clone(), subst_type(t, subst)))
                .collect(),
        ),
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

/// Separately-compiled vtable ABI v1 class id: FNV-1a
/// 64-bit over `yev-class-v1\0<name>`, folded to a
/// positive 63-bit integer (never 0, the standalone
/// marker). Deterministic across compilations and
/// independent of declaration/import order, so a class
/// compiled in one unit dispatches correctly in another.
pub fn stable_class_id(name: &str) -> i64 {
    let mut hash: u64 = 0xcbf29ce484222325;
    for byte in b"yev-class-v1\0".iter().chain(name.as_bytes()) {
        hash ^= u64::from(*byte);
        hash = hash.wrapping_mul(0x100000001b3);
    }
    let id = (hash & 0x7fff_ffff_ffff_ffff) as i64;
    if id == 0 {
        1
    } else {
        id
    }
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
    // Declaring owner, recorded for diagnostics/LSP
    // attribution; layout uses the field order today.
    #[allow(dead_code)]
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
    // Provenance (class body vs impl block), recorded
    // for diagnostics; resolution does not branch on it.
    #[allow(dead_code)]
    pub in_class_body: bool,
    pub span: Span,
    pub declaring: String,
    /// Function key of this declaration (`Owner$method`, or
    /// `Owner$method$ovN` for one of several overloads).
    pub key: String,
    pub has_self: bool,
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
    // The class name duplicates the registry key;
    // kept so a ClassInfo is self-describing in
    // diagnostics/debug output.
    #[allow(dead_code)]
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
    /// For a monomorphized generic-class instance
    /// (`Box$Int`): the template name (`Box`) and the type
    /// arguments it was instantiated with. `None` for an
    /// ordinary class. An instance whose arguments still
    /// contain a type parameter (`Box$Param1_T`) is the
    /// template-checking instance: it validates the template
    /// body once and never exists at runtime.
    pub template: Option<String>,
    pub type_args: Vec<Type>,
    /// `@derive(...)` names declared on this class (copied
    /// from the template for an instance).
    pub derives: Vec<String>,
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
    /// Closure28-c: declared `pure fn(...)` (a
    /// parameter or annotated local), so calling it
    /// from a `pure fn` and passing it where a pure
    /// closure is required are both allowed.
    pure_closure: bool,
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
    /// Generic class templates by name (`class Box<T>`).
    pub class_templates: HashMap<String, ClassDecl>,
    /// Every `impl` block, kept so a generic-class instance
    /// created after `resolve_classes` can still pick up the
    /// methods declared in `impl Box` / `impl Trait for Box`.
    impl_decls: Vec<ImplDecl>,
    /// True once `resolve_classes` has run; a generic-class
    /// instance created after that (inferred in a body) is
    /// finalized on creation instead.
    classes_resolved: bool,
    validated_classes: HashSet<String>,
    layout_reported: HashSet<String>,
    /// Checker-synthesized methods (`@derive` on an extended
    /// or generic class): (owner, declaration), lowered by
    /// YIR like ordinary class methods.
    pub synthesized_methods: Vec<(String, FnDecl)>,
    pub traits: HashMap<String, TraitDecl>,
    /// Generic trait templates (`trait Converter<T>`);
    /// uses instantiate into `traits` under encoded names.
    pub trait_templates: HashMap<String, TraitDecl>,
    pub trait_impls: HashSet<(String, String)>, // (trait, type)
    /// Associated type assignments: (trait, owner, name) -> type.
    pub assoc_impls: HashMap<(String, String, String), Type>,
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
    pub call_instantiations: HashMap<(usize, usize, String), (String, Vec<Type>)>,
    /// Concrete owner (`Store$String`) inferred for an associated
    /// function call on a generic type (`Store::spawn(...)`),
    /// keyed by call span, so YIR lowers the right monomorphized
    /// method even when no expected type drove the inference.
    pub assoc_instantiations: HashMap<(usize, usize), String>,
    /// Overloaded free functions: name -> mangled keys
    /// (`name$ov1`, ...; a generic overload keeps the plain
    /// name), declaration span -> key, and call span ->
    /// chosen key for YIR.
    pub overloads: HashMap<String, Vec<String>>,
    pub overload_decl_keys: HashMap<(usize, usize, String), String>,
    pub overload_call_keys: HashMap<(usize, usize), String>,
    /// Overloaded inherent methods: (owner, method) -> keys
    /// (`owner$method$ov1`, ...; a generic overload keeps
    /// the plain `owner$method` key as fallback), and
    /// declaration span -> key. Chosen call keys share
    /// `overload_call_keys` with free functions.
    pub method_overloads: HashMap<(String, String), Vec<String>>,
    /// Owners declaring a `drop` destructor (pre-scanned so
    /// `is_copy` is exact before method registration).
    pub destructor_owners: HashSet<String>,
    /// Static fields in declaration order:
    /// (owner, field, type, initializer). One shared cell
    /// per owner, initialized once before `main` runs.
    pub static_fields: Vec<(String, String, Type, Expr)>,
    pub method_overload_decl_keys: HashMap<(String, String, usize, usize), String>,
    /// Fn key -> whether the declaration takes `self`
    /// (overload candidates mix methods and associated
    /// functions under one name; call kind filters them).
    pub method_key_has_self: HashMap<String, bool>,
    /// Fn key -> declaration, for every method/associated
    /// function (overloads included). `method_decls` keeps
    /// the first declaration per (owner, name).
    pub method_decl_by_key: HashMap<String, FnDecl>,
    /// Every free-function declaration by its key (plain
    /// name or `$ovN` overload key).
    pub fn_decl_by_key: HashMap<String, FnDecl>,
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
    /// Span of a leading `super(...)` statement in the
    /// function body being checked (the only place it may
    /// appear), and the parent it resolved to once checked:
    /// (parent class, parent has a `new` constructor).
    super_pending: Option<Span>,
    super_parent: Option<(String, bool)>,
    /// The next expression checked is a statement whose value is
    /// discarded (for `@must_use`). Taken by the first `check_expr`
    /// call, so only a call in exactly that position counts.
    discard_stmt: bool,
    /// Closure28-c: `pure fn(...)` parameter flags
    /// per declaration key (free name, `Owner$method`,
    /// `Trait$method`), for checking arguments passed
    /// where a pure closure is required.
    pure_param_flags: HashMap<String, Vec<bool>>,
    /// Closure28-c: arguments recorded at call sites
    /// against a `pure fn(...)` parameter, judged in
    /// the purity pass once pure keys are known:
    /// (argument, argument was a pure-typed local).
    pending_pure_args: Vec<(Expr, bool)>,
    /// Closure28-c: pure-closure parameter names of
    /// the pure declaration being validated.
    pure_closure_params: HashSet<String>,
}

/// Closure23r2: the plain (base) name of a pinned
/// overload declaration (`pick$pin$a` -> `pick`), or
/// the name itself. A plain copy's function is pinned
/// when a qualified reference must reach its file's
/// overload alone; the checker keeps the pinned
/// declaration in the plain overload set under the
/// base name, and a direct reference to the pinned
/// name resolves that declaration alone.
pub fn fn_base_name(name: &str) -> &str {
    // Closure24: a scope-set reference
    // (`pick$scope$...`) groups and displays under
    // its written name. A hidden declaration name
    // (`$scope$<hash>$bar`) does not: it is one
    // copy's declaration and must not join the
    // plain overload set of its base name.
    if !name.starts_with('$') {
        if let Some((base, _)) = name.split_once("$scope$") {
            return base;
        }
    }
    name.split_once("$pin$")
        .map(|(base, _)| base)
        .unwrap_or(name)
}

/// Closure24: display form of a function key/name:
/// pinned, hidden and scope-set names display as
/// the written base name; overload keys display
/// without their `$ovN` suffix.
pub fn fn_display_name(name: &str) -> String {
    if let Some(rest) = name.strip_prefix("$scope$") {
        if let Some((hash, base)) = rest.split_once('$') {
            if hash.len() == 16 && hash.chars().all(|c| c.is_ascii_hexdigit()) {
                return base.split("$ov").next().unwrap_or(base).to_string();
            }
        }
    }
    let base = fn_base_name(name);
    let shown = match base.rsplit_once("$ov") {
        Some((head, tail)) if !tail.is_empty() && tail.chars().all(|c| c.is_ascii_digit()) => head,
        _ => base,
    };
    // Closure28-c: an alias/mangled declaration
    // (`lib$helper`) displays as the qualified name
    // the user wrote (`lib::helper`), never leaking
    // the internal `$` form in diagnostics (the
    // same-alias collision message named it raw).
    if shown.starts_with('$') {
        shown.to_string()
    } else {
        shown.replace('$', "::")
    }
}

/// Closure49-a: "did you mean" suggestion suffix for an
/// unknown name/function/type/field/variant diagnostic.
/// Char-based edit distance (Arabic identifiers measure
/// per character, not per byte); a candidate qualifies
/// when it is a case-only difference, a prefix of the
/// written name (or vice versa, both at least 3 chars),
/// or within a small edit distance. Internal `$` names
/// are never suggested. Returns "" when nothing is
/// close, so existing messages are unchanged then.
pub fn suggestion_suffix<'a>(name: &str, candidates: impl Iterator<Item = &'a str>) -> String {
    fn edit_distance(a: &[char], b: &[char]) -> usize {
        let mut prev: Vec<usize> = (0..=b.len()).collect();
        for (i, ca) in a.iter().enumerate() {
            let mut cur = vec![i + 1];
            for (j, cb) in b.iter().enumerate() {
                let cost = if ca == cb { 0 } else { 1 };
                cur.push((prev[j] + cost).min(prev[j + 1] + 1).min(cur[j] + 1));
            }
            prev = cur;
        }
        prev[b.len()]
    }
    let name_chars: Vec<char> = name.chars().collect();
    let limit = match name_chars.len() {
        0..=3 => 1,
        4..=6 => 2,
        _ => 3,
    };
    let mut best: Option<(usize, &str)> = None;
    for cand in candidates {
        if cand.is_empty() || cand == name || cand.contains('$') {
            continue;
        }
        let cand_chars: Vec<char> = cand.chars().collect();
        let score = if cand.eq_ignore_ascii_case(name) {
            0
        } else if name_chars.len() >= 3 && cand_chars.len() >= 3 && cand.starts_with(name) {
            // Completion beats truncation: `printl`
            // suggests `println`, not `print`.
            1
        } else if name_chars.len() >= 3 && cand_chars.len() >= 3 && name.starts_with(cand) {
            2
        } else {
            edit_distance(&name_chars, &cand_chars)
        };
        if score > limit && score > 1 {
            continue;
        }
        let better = match best {
            None => true,
            Some((s, c)) => score < s || (score == s && cand < c),
        };
        if better {
            best = Some((score, cand));
        }
    }
    match best {
        Some((_, cand)) => format!("; did you mean `{cand}`?"),
        None => String::new(),
    }
}

/// Closure24: decode a scope-set reference name
/// (see the loader's `scope_set_name`) into its
/// provider declaration names.
fn scope_set_targets(name: &str) -> Option<Vec<String>> {
    if name.starts_with('$') {
        return None;
    }
    let (_, encoded) = name.split_once("$scope$")?;
    if encoded.is_empty() {
        return None;
    }
    let mut targets = Vec::new();
    for part in encoded.split('+') {
        let mut target = String::new();
        let mut chars = part.chars();
        while let Some(c) = chars.next() {
            if c == '%' {
                let hex: String = chars.by_ref().take(2).collect();
                match hex.as_str() {
                    "24" => target.push('$'),
                    "25" => target.push('%'),
                    "2B" => target.push('+'),
                    _ => return None,
                }
            } else {
                target.push(c);
            }
        }
        targets.push(target);
    }
    Some(targets)
}

/// Closure24: collect scope-set reference names in
/// a program (plain references the loader scoped to
/// their file's visible providers), so the checker
/// can expand each set to exactly those provider
/// declarations before checking bodies.
fn collect_scope_names_expr(e: &Expr, out: &mut Vec<String>) {
    match &e.kind {
        ExprKind::Name(name) | ExprKind::GenericCall(name, _, _) => {
            if scope_set_targets(name).is_some() && !out.contains(name) {
                out.push(name.clone());
            }
            if let ExprKind::GenericCall(_, _, args) = &e.kind {
                for arg in args {
                    collect_scope_names_expr(arg, out);
                }
            }
        }
        ExprKind::Call(callee, args) => {
            collect_scope_names_expr(callee, out);
            for arg in args {
                collect_scope_names_expr(arg, out);
            }
        }
        ExprKind::Unary(_, inner)
        | ExprKind::Try(inner)
        | ExprKind::Await(inner)
        | ExprKind::Yield(inner)
        | ExprKind::YieldFrom(inner)
        | ExprKind::Spread(inner)
        | ExprKind::DeferExpr(inner)
        | ExprKind::Field(inner, _) => collect_scope_names_expr(inner, out),
        ExprKind::Binary(_, a, b)
        | ExprKind::Index(a, b)
        | ExprKind::Coalesce(a, b)
        | ExprKind::Pipeline(a, b) => {
            collect_scope_names_expr(a, out);
            collect_scope_names_expr(b, out);
        }
        ExprKind::StructLit(_, fields) => {
            for (_, value, _) in fields {
                collect_scope_names_expr(value, out);
            }
        }
        ExprKind::ListLit(items) | ExprKind::TupleLit(items) | ExprKind::SpreadList(items) => {
            for item in items {
                collect_scope_names_expr(item, out);
            }
        }
        ExprKind::Lambda { body, .. } | ExprKind::AsyncLambda { body, .. } => {
            collect_scope_names_expr(body, out)
        }
        ExprKind::If(cond, then, els) => {
            collect_scope_names_expr(cond, out);
            collect_scope_names_block(then, out);
            collect_scope_names_block(els, out);
        }
        ExprKind::Match(scrut, arms) | ExprKind::When(scrut, arms) => {
            collect_scope_names_expr(scrut, out);
            for arm in arms {
                if let Some(guard) = &arm.guard {
                    collect_scope_names_expr(guard, out);
                }
                match &arm.body {
                    ArmBody::Expr(body) => collect_scope_names_expr(body, out),
                    ArmBody::Block(block) => collect_scope_names_block(block, out),
                }
            }
        }
        ExprKind::Block(block) | ExprKind::Defer(block) => collect_scope_names_block(block, out),
        ExprKind::Guard { cond, els } => {
            collect_scope_names_expr(cond, out);
            collect_scope_names_block(els, out);
        }
        ExprKind::Select(arms) => {
            for arm in arms {
                match &arm.kind {
                    SelectArmKind::Recv { channel, .. } => collect_scope_names_expr(channel, out),
                    SelectArmKind::Send { channel, value, .. } => {
                        collect_scope_names_expr(channel, out);
                        collect_scope_names_expr(value, out);
                    }
                    SelectArmKind::Timeout(timeout) => collect_scope_names_expr(timeout, out),
                    SelectArmKind::Default => {}
                }
                collect_scope_names_block(&arm.body, out);
            }
        }
        ExprKind::MacroCall(_, args) => {
            for arg in args {
                collect_scope_names_expr(arg, out);
            }
        }
        ExprKind::NamedArg(_, value) => collect_scope_names_expr(value, out),
        ExprKind::SafeNav(recv, _, args) => {
            collect_scope_names_expr(recv, out);
            if let Some(args) = args {
                for arg in args {
                    collect_scope_names_expr(arg, out);
                }
            }
        }
        ExprKind::IfLet(segs, then, els) => {
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, scrut, _) => collect_scope_names_expr(scrut, out),
                    LetChainSeg::Cond(cond) => collect_scope_names_expr(cond, out),
                }
            }
            collect_scope_names_block(then, out);
            collect_scope_names_block(els, out);
        }
        ExprKind::Interp(segs) => {
            for seg in segs {
                if let InterpSeg::Expr(inner) = seg {
                    collect_scope_names_expr(inner, out);
                }
            }
        }
        _ => {}
    }
}

fn collect_scope_names_block(block: &Block, out: &mut Vec<String>) {
    for stmt in &block.stmts {
        collect_scope_names_stmt(stmt, out);
    }
    if let Some(tail) = &block.tail {
        collect_scope_names_expr(tail, out);
    }
}

fn collect_scope_names_stmt(stmt: &Stmt, out: &mut Vec<String>) {
    match stmt {
        Stmt::Let { value, .. }
        | Stmt::LetTuple { value, .. }
        | Stmt::Return(Some(value), _)
        | Stmt::Expr(value) => collect_scope_names_expr(value, out),
        Stmt::Assign { place, value, .. } => {
            collect_scope_names_expr(place, out);
            collect_scope_names_expr(value, out);
        }
        Stmt::If {
            cond, then, els, ..
        } => {
            collect_scope_names_expr(cond, out);
            collect_scope_names_block(then, out);
            if let Some(els) = els {
                match &**els {
                    StmtOrBlock::Block(block) => collect_scope_names_block(block, out),
                    StmtOrBlock::If(inner) => collect_scope_names_stmt(inner, out),
                }
            }
        }
        Stmt::While {
            cond,
            body,
            invariants,
            variant,
            ..
        } => {
            collect_scope_names_expr(cond, out);
            for invariant in invariants {
                collect_scope_names_expr(invariant, out);
            }
            if let Some(variant) = variant {
                collect_scope_names_expr(variant, out);
            }
            collect_scope_names_block(body, out);
        }
        Stmt::For {
            from,
            to,
            body,
            invariants,
            variant,
            ..
        } => {
            collect_scope_names_expr(from, out);
            collect_scope_names_expr(to, out);
            for invariant in invariants {
                collect_scope_names_expr(invariant, out);
            }
            if let Some(variant) = variant {
                collect_scope_names_expr(variant, out);
            }
            collect_scope_names_block(body, out);
        }
        Stmt::ForEach {
            iter,
            body,
            invariants,
            variant,
            ..
        } => {
            collect_scope_names_expr(iter, out);
            for invariant in invariants {
                collect_scope_names_expr(invariant, out);
            }
            if let Some(variant) = variant {
                collect_scope_names_expr(variant, out);
            }
            collect_scope_names_block(body, out);
        }
        Stmt::GuardLet { value, els, .. } => {
            collect_scope_names_expr(value, out);
            collect_scope_names_block(els, out);
        }
        Stmt::IfLet {
            segs, then, els, ..
        } => {
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, scrut, _) => collect_scope_names_expr(scrut, out),
                    LetChainSeg::Cond(cond) => collect_scope_names_expr(cond, out),
                }
            }
            collect_scope_names_block(then, out);
            if let Some(els) = els {
                match &**els {
                    StmtOrBlock::Block(block) => collect_scope_names_block(block, out),
                    StmtOrBlock::If(inner) => collect_scope_names_stmt(inner, out),
                }
            }
        }
        Stmt::WhileLet { segs, body, .. } => {
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, scrut, _) => collect_scope_names_expr(scrut, out),
                    LetChainSeg::Cond(cond) => collect_scope_names_expr(cond, out),
                }
            }
            collect_scope_names_block(body, out);
        }
        Stmt::LetPattern { value, els, .. } => {
            collect_scope_names_expr(value, out);
            if let Some(els) = els {
                collect_scope_names_block(els, out);
            }
        }
        Stmt::LocalFn(decl) => collect_scope_names_fn(decl, out),
        _ => {}
    }
}

fn collect_scope_names_fn(decl: &FnDecl, out: &mut Vec<String>) {
    for default in decl.defaults.iter().flatten() {
        collect_scope_names_expr(default, out);
    }
    for clause in decl.requires.iter().chain(decl.ensures.iter()) {
        collect_scope_names_expr(clause, out);
    }
    collect_scope_names_block(&decl.body, out);
}

fn collect_scope_names_item(item: &Item, out: &mut Vec<String>) {
    match item {
        Item::Fn(decl) => collect_scope_names_fn(decl, out),
        Item::Const(decl) => collect_scope_names_expr(&decl.value, out),
        Item::Impl(decl) => {
            for (_, _, init, _) in &decl.companion_statics {
                collect_scope_names_expr(init, out);
            }
            for method in &decl.methods {
                collect_scope_names_fn(method, out);
            }
        }
        Item::Class(decl) => {
            for field in &decl.fields {
                if let Some(default) = &field.default {
                    collect_scope_names_expr(default, out);
                }
            }
            for invariant in &decl.invariants {
                collect_scope_names_expr(invariant, out);
            }
            for method in &decl.methods {
                collect_scope_names_fn(&method.decl, out);
            }
        }
        Item::Struct(decl) => {
            for (_, _, _, init, _) in &decl.special_fields {
                collect_scope_names_expr(init, out);
            }
        }
        Item::Trait(decl) => {
            for method in &decl.methods {
                for clause in method.requires.iter().chain(method.ensures.iter()) {
                    collect_scope_names_expr(clause, out);
                }
            }
        }
        Item::Actor(decl) => {
            for method in &decl.methods {
                collect_scope_names_fn(method, out);
            }
        }
        Item::Macro(decl) => collect_scope_names_expr(&decl.body, out),
        _ => {}
    }
}

impl Checker {
    /// The generic-function key for a written name: the
    /// name itself, or the pinned generic overload in
    /// its plain overload set.
    pub fn generic_key_for(&self, name: &str) -> Option<String> {
        if self.generic_fns.contains_key(name) {
            return Some(name.to_string());
        }
        self.overloads
            .get(name)?
            .iter()
            .find(|key| self.generic_fns.contains_key(*key))
            .cloned()
    }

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
            class_templates: HashMap::new(),
            impl_decls: Vec::new(),
            classes_resolved: false,
            validated_classes: HashSet::new(),
            layout_reported: HashSet::new(),
            synthesized_methods: Vec::new(),
            traits: HashMap::new(),
            trait_templates: HashMap::new(),
            trait_impls: HashSet::new(),
            assoc_impls: HashMap::new(),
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
            overloads: HashMap::new(),
            overload_decl_keys: HashMap::new(),
            overload_call_keys: HashMap::new(),
            method_overloads: HashMap::new(),
            destructor_owners: HashSet::new(),
            static_fields: Vec::new(),
            method_overload_decl_keys: HashMap::new(),
            method_key_has_self: HashMap::new(),
            method_decl_by_key: HashMap::new(),
            fn_decl_by_key: HashMap::new(),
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
            super_pending: None,
            super_parent: None,
            discard_stmt: false,
            pure_param_flags: HashMap::new(),
            pending_pure_args: Vec::new(),
            pure_closure_params: HashSet::new(),
        }
    }

    /// `@deprecated` enforcement: using a deprecated function,
    /// method or const is an error (E205) unless the use is inside
    /// the deprecated declaration itself or inside a function
    /// annotated `@allow(deprecated)`. There is no warning channel
    /// in Stage 0 diagnostics, so deprecation rejects rather than
    /// warns; that is the documented semantics.
    fn check_deprecated(&mut self, span: Span, key: &str, display: &str) {
        // Closure24: annotation records are keyed by
        // the exact declaration (see the association
        // pass in `check_program`), so enforcement
        // follows the overload actually selected and
        // never falls back to a sibling overload's
        // record.
        let Some(msg) = self.deprecated.get(key).cloned() else {
            return;
        };
        if self.current_fn_key.as_deref() == Some(key) {
            return;
        }
        // Closure16-e: a deprecated type/field/variant may be
        // used inside its own owner's methods (derive-generated
        // code included) without tripping its own deprecation.
        if let Some(caller) = &self.current_fn_key {
            for marker in ["$type", "$field$", "$variant$"] {
                if let Some(owner) = key.split(marker).next() {
                    if key.contains(marker)
                        && (caller == owner || caller.starts_with(&format!("{owner}$")))
                    {
                        return;
                    }
                }
            }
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
        let display = display
            .replace(key, &fn_display_name(key))
            .replace('$', "::");
        self.err(span, "E205", format!("use of deprecated {display}{suffix}"));
    }

    /// `@deprecated` on a type (closure16-e). Type references
    /// are only enforced inside a function body/signature
    /// context (`current_fn_key` set): declaration registration
    /// resolves field/payload types with no caller, and a
    /// deprecated type must still be able to declare itself
    /// (recursive fields included). Construction sites
    /// (struct literal, qualified variant) check separately.
    fn check_deprecated_type(&mut self, span: Span, name: &str) {
        if self.current_fn_key.is_none() {
            return;
        }
        let display = name.replace('$', "::");
        self.check_deprecated(span, &format!("{name}$type"), &format!("type `{display}`"));
    }

    /// Walk a written type for deprecated type names
    /// (function signatures, closure16-e).
    fn check_deprecated_in_type(&mut self, te: &TypeExpr) {
        match te {
            TypeExpr::Named(name, span) => {
                if name != "Self" {
                    self.check_deprecated_type(*span, name);
                }
            }
            TypeExpr::Generic(name, args, span) => {
                self.check_deprecated_type(*span, name);
                for a in args {
                    self.check_deprecated_in_type(a);
                }
            }
            TypeExpr::Option(inner, _) | TypeExpr::List(inner, _) | TypeExpr::Ref(_, inner, _) => {
                self.check_deprecated_in_type(inner)
            }
            TypeExpr::Result(a, b, _) => {
                self.check_deprecated_in_type(a);
                self.check_deprecated_in_type(b);
            }
            TypeExpr::Tuple(ts, _) => {
                for t in ts {
                    self.check_deprecated_in_type(t);
                }
            }
            TypeExpr::Fn(params, ret, _) => {
                for t in params {
                    self.check_deprecated_in_type(t);
                }
                self.check_deprecated_in_type(ret);
            }
        }
    }

    /// `@must_use` enforcement: a call whose result is discarded as
    /// a statement is an error (E205).
    fn check_must_use(&mut self, span: Span, key: &str, display: &str, discarded: bool) {
        if discarded && self.must_use.contains(key) {
            let display = &display.replace(key, &fn_display_name(key));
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

    /// Return type of an RTTI builtin (closure batch 12).
    pub fn rtti_return_type(mode: &str) -> Type {
        match mode {
            "class_depth" | "class_id" => Type::Int,
            "class_is_abstract" | "class_is_final" | "class_is_sealed" => Type::Bool,
            _ => Type::Str,
        }
    }

    /// Runtime type information for one (dynamic) class, as
    /// text: the RTTI builtins select by the hidden class
    /// id at runtime and return this per class. Formats:
    /// fields `name:Type,...` (flattened, root-to-leaf),
    /// methods effective names (root-to-leaf, overrides
    /// once, properties by name), traits implemented by
    /// the class or an ancestor, direct subclasses in
    /// declaration order, metadata one `key=value;...`
    /// record. Empty string when there is nothing to list.
    pub fn class_rtti(&self, class: &str, mode: &str) -> String {
        let info = self.classes.get(class);
        let display = |n: &str| Type::Named(n.to_string()).display();
        let fields = || -> String {
            self.structs
                .get(class)
                .map(|st| {
                    st.fields
                        .iter()
                        .filter(|(n, _)| !n.starts_with('$'))
                        .map(|(n, t)| format!("{n}:{}", t.display()))
                        .collect::<Vec<_>>()
                        .join(",")
                })
                .unwrap_or_default()
        };
        let methods = || -> String {
            let mut out: Vec<String> = Vec::new();
            let mut chain = self.class_chain(class);
            chain.reverse();
            for owner in &chain {
                if let Some(owner_info) = self.classes.get(owner) {
                    for m in &owner_info.declared_methods {
                        let name = m.display_name().to_string();
                        if name.starts_with('$') {
                            continue;
                        }
                        if !out.contains(&name) {
                            out.push(name);
                        }
                    }
                }
            }
            out.join(",")
        };
        let traits = || -> String {
            let mut out: Vec<String> = Vec::new();
            let mut chain = self.class_chain(class);
            chain.reverse();
            for owner in &chain {
                if let Some(owner_info) = self.classes.get(owner) {
                    for (t, _) in &owner_info.implements {
                        let name = display(t);
                        if !out.contains(&name) {
                            out.push(name);
                        }
                    }
                }
            }
            out.join(",")
        };
        let subclasses = || -> String {
            self.class_order
                .iter()
                .filter(|c| self.classes[*c].parent.as_deref() == Some(class))
                .map(|c| display(c))
                .collect::<Vec<_>>()
                .join(",")
        };
        match mode {
            "class_name" => display(class),
            "class_parent_name" => info
                .and_then(|c| c.parent.clone())
                .map(|parent| display(&parent))
                .unwrap_or_default(),
            "class_ancestors" => self
                .class_chain(class)
                .iter()
                .map(|c| display(c))
                .collect::<Vec<_>>()
                .join(","),
            "class_depth" => {
                self.class_ancestors(class).len().to_string()
            }
            "class_id" => stable_class_id(class).to_string(),
            "class_is_abstract" => info
                .map(|c| c.is_abstract)
                .unwrap_or(false)
                .to_string(),
            "class_is_final" => info
                .map(|c| c.is_final)
                .unwrap_or(false)
                .to_string(),
            "class_is_sealed" => info
                .map(|c| c.is_sealed)
                .unwrap_or(false)
                .to_string(),
            "class_fields" => fields(),
            "class_methods" => methods(),
            "class_traits" => traits(),
            "class_subclasses" => subclasses(),
            "class_metadata" => format!(
                "name={};parent={};depth={};abstract={};final={};sealed={};fields={};methods={};traits={};subclasses={}",
                display(class),
                self.class_rtti(class, "class_parent_name"),
                self.class_rtti(class, "class_depth"),
                self.class_rtti(class, "class_is_abstract"),
                self.class_rtti(class, "class_is_final"),
                self.class_rtti(class, "class_is_sealed"),
                fields(),
                methods(),
                traits(),
                subclasses(),
            ),
            _ => String::new(),
        }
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
            // Template-checking parameter instances are not
            // runtime classes.
            .filter(|c| !self.classes[*c].type_args.iter().any(type_contains_param))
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
    /// expected, and a `dyn B` where a `dyn A` is expected
    /// when `A` is a (transitive) supertrait of `B`
    /// (closure30-b; YIR rebuilds the trait-object box with
    /// `A`'s vtable layout, since `dyn B` lays its own
    /// methods out before its supertraits'). Containers are
    /// invariant (`List<Dog>` is not a `List<Animal>`: pushing
    /// a `Cat` through the alias would corrupt the
    /// `List<Dog>`; likewise `List<dyn B>` is not a
    /// `List<dyn A>`), and there is no implicit downcast.
    pub fn is_subtype(&self, sub: &Type, sup: &Type) -> bool {
        match (sub, sup) {
            (Type::Named(a), Type::Named(b)) => a == b || self.is_subclass(a, b),
            (Type::Named(a), Type::Dyn(t, binds)) => {
                (self.trait_impls.contains(&(t.clone(), a.clone()))
                    || self
                        .trait_impls
                        .contains(&(t.clone(), Self::base_owner_name(a)))
                    || self.class_satisfies_trait(a, t))
                    // An associated type fixed through
                    // `dyn` (explicit binding, supertrait
                    // constraint, or trait default) is
                    // concrete through the trait object;
                    // only an impl assigning exactly it
                    // may coerce. Unfixed associated
                    // types do not block coercion (their
                    // methods are E205 at the call).
                    && self.trait_all_assoc(t).iter().all(|(_, aname, _)| {
                        match self.dyn_assoc_type(t, binds, aname) {
                            Some(dty) => {
                                self.assoc_type_of(&Type::Named(a.clone()), aname)
                                    == Some(dty)
                            }
                            None => true,
                        }
                    })
            }
            (Type::Dyn(sub_t, sub_binds), Type::Dyn(sup_t, sup_binds)) => {
                // Closure30-b: `dyn B` upcasts to `dyn A`
                // exactly when `A` is in `B`'s supertrait
                // closure (encoded names, so a generic
                // supertrait must match its arguments:
                // `dyn IntConv` -> `dyn Conv<Int>` yes,
                // -> `dyn Conv<String>` no; `dyn B` ->
                // `dyn B` is the identity case of the
                // same rule). Associated types: for every
                // associated type visible through `A`, if
                // the target fixes it (explicit binding,
                // then a supertrait constraint of `A`,
                // then the trait default) the source must
                // fix it to exactly that type the same
                // way; an unfixed source cannot prove the
                // impl's assignment, so it is rejected
                // (`dyn B` -> `dyn A<Item = Int>` when
                // nothing fixes `Item` through `B`). If
                // the target does not fix it, the
                // coercion drops the knowledge
                // (`dyn B<Item = Int>` -> plain `dyn A`
                // is allowed; methods mentioning `Item`
                // are then E205 through the target, as
                // with any unfixed `dyn`). Associated
                // types only `B` declares are dropped
                // with `B`'s own methods.
                self.trait_closure(sub_t).iter().any(|t| t == sup_t)
                    && self.trait_all_assoc(sup_t).iter().all(|(_, aname, _)| {
                        match self.dyn_assoc_type(sup_t, sup_binds, aname) {
                            Some(want) => {
                                self.dyn_assoc_type(sub_t, sub_binds, aname) == Some(want)
                            }
                            None => true,
                        }
                    })
            }
            (Type::Ref(sub_mut, a), Type::Ref(sup_mut, b)) => {
                // &mut Dog -> &mut Animal and &Animal; &Dog -> &Animal.
                // Likewise &dyn B -> &dyn A (and &mut forms)
                // by recursion into the dyn arm above.
                (!sup_mut || *sub_mut) && self.is_subtype(a, b)
            }
            _ => sub == sup,
        }
    }

    /// Covariant-return test for a class override. Class
    /// layout is a prefix, so a subclass return reads
    /// soundly through the ancestor type; a trait object
    /// is not a prefix of another trait object (nor of the
    /// concrete value), and virtual dispatch hands the
    /// override's result to a caller expecting the
    /// ancestor's exact `dyn` layout with no place to
    /// rebuild the box. An override whose return type
    /// differs from the ancestor's in a `dyn` therefore
    /// does not match, even though the same pair coerces
    /// at a let/return/argument/assignment position
    /// (closure30-b; before this guard a concrete return
    /// overriding a `dyn` return was accepted and
    /// segfaulted at the caller's dispatch).
    fn override_ret_ok(&self, sub: &Type, sup: &Type) -> bool {
        if sub != sup && (matches!(sub, Type::Dyn(..)) || matches!(sup, Type::Dyn(..))) {
            return false;
        }
        self.is_subtype(sub, sup)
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

    /// The declaration with exactly this fn key, searching
    /// `owner` and its ancestors (overloads may differ in
    /// visibility, so name lookup is not enough).
    pub fn declared_method_by_key(
        &self,
        owner: &str,
        key: &str,
    ) -> Option<(String, ClassMethodInfo)> {
        if self.classes.contains_key(owner) {
            for class in self.class_chain(owner) {
                if let Some(info) = self.classes.get(&class) {
                    if let Some(decl) = info.declared_methods.iter().find(|m| m.key == key) {
                        return Some((class, decl.clone()));
                    }
                }
            }
        }
        None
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
            for class in self.class_chain(owner) {
                candidates.push(class.clone());
                // `impl Box` methods live under the template
                // name; a concrete instance falls back to it.
                if let Some(tpl) = self.classes[&class].template.clone() {
                    if tpl != class {
                        candidates.push(tpl);
                    }
                }
            }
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

    /// `method_sig_for` choosing among same-name operator
    /// overloads by argument types (closure32-a: compound
    /// assignment and index `get`/`set` used the method-table
    /// entry, so `v += "x"` / `g["k"] = v` were rejected or
    /// misdirected when the matching overload was not first).
    /// `arg_tys` are the non-self argument types when known
    /// (`None` = unknown, neutral). Exact match beats subtype;
    /// when no candidate matches, the first candidate is
    /// returned so the caller reports against it as before.
    /// Returns the declaring owner, substituted signature and
    /// the chosen overload's function key.
    pub fn method_sig_for_args(
        &self,
        owner: &str,
        method: &str,
        arg_tys: &[Option<Type>],
    ) -> Option<(String, FnSig, String)> {
        let candidates: Vec<(String, String, bool)> = self
            .method_candidates(owner, method)
            .into_iter()
            .filter(|(_, _, has_self)| *has_self)
            .collect();
        let (decl_owner, key, has_self) = if candidates.len() > 1 && !arg_tys.is_empty() {
            let mut best: Option<(i64, String, String)> = None;
            for (cand_owner, cand_key, _) in &candidates {
                let Some(raw) = self.fns.get(cand_key) else {
                    continue;
                };
                if raw.params.len() != arg_tys.len() + 1 {
                    continue;
                }
                let mut score: i64 = 0;
                let mut ok = true;
                for (guess, pty) in arg_tys.iter().zip(raw.params.iter().skip(1)) {
                    match guess {
                        None => {}
                        Some(g) => {
                            let g = g.deref();
                            let p = pty.deref();
                            if g == p {
                                score += 4;
                            } else if self.is_subtype(&g, &p) {
                                score += 2;
                            } else if matches!(g, Type::Error) {
                                score += 1;
                            } else {
                                ok = false;
                                break;
                            }
                        }
                    }
                }
                if ok && best.as_ref().map(|(s, _, _)| score > *s).unwrap_or(true) {
                    best = Some((score, cand_owner.clone(), cand_key.clone()));
                }
            }
            match best {
                Some((_, o, k)) => (o, k, true),
                None => self.lookup_method(owner, method)?,
            }
        } else {
            self.lookup_method(owner, method)?
        };
        if !has_self {
            return None;
        }
        let raw = self.fns.get(&key)?.clone();
        let sig = if type_contains_param(&raw.ret) || raw.params.iter().any(type_contains_param) {
            match generic_instance(owner) {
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
                None => raw,
            }
        } else {
            raw
        };
        Some((decl_owner, sig, key))
    }

    /// Function key assigned to one method declaration
    /// (`Owner$method$ovN` inside an overload set, else the
    /// plain `Owner$method`).
    pub fn method_decl_key(&self, owner: &str, decl: &FnDecl) -> String {
        self.method_overload_decl_keys
            .get(&(
                owner.to_string(),
                decl.name.clone(),
                decl.span.line,
                decl.span.col,
            ))
            .cloned()
            .unwrap_or_else(|| format!("{}${}", owner, decl.name))
    }

    /// Two overloads with identical parameter types are a
    /// duplicate, whatever the return type (E101).
    fn check_overload_duplicate(&mut self, owner: &str, decl: &FnDecl, key: &str, sig: &FnSig) {
        if !decl.type_params.is_empty() {
            return;
        }
        let Some(keys) = self
            .method_overloads
            .get(&(owner.to_string(), decl.name.clone()))
            .cloned()
        else {
            return;
        };
        let has_self = decl
            .params
            .first()
            .map(|(n, _, _)| n == "self")
            .unwrap_or(false);
        for other in keys {
            if other == key || self.method_key_has_self.get(&other).copied() != Some(has_self) {
                continue;
            }
            if let Some(other_sig) = self.fns.get(&other) {
                if other_sig.params == sig.params && !sig.params.iter().any(type_contains_param) {
                    self.err(
                        decl.span,
                        "E101",
                        format!(
                            "duplicate overload of `{}::{}` with the same parameter types ({}); overloads must differ in parameter types",
                            owner,
                            decl.name,
                            sig.params
                                .iter()
                                .map(|t| t.display())
                                .collect::<Vec<_>>()
                                .join(", ")
                        ),
                    );
                }
            }
        }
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
        // Inside a generic class template body the current
        // owner is the template name while the declaring
        // class is its parameter instance (or a concrete
        // instance); compare template bases as well as exact
        // names so private/protected access works there.
        let same_template =
            |a: &str, b: &str| a == b || Self::base_owner_name(a) == Self::base_owner_name(b);
        match vis {
            Visibility::Public => true,
            Visibility::Private => match &self.current_impl {
                Some(current) => same_template(current, declaring),
                None => false,
            },
            Visibility::Protected => match &self.current_impl {
                Some(current) => {
                    same_template(current, declaring)
                        || self.is_subclass(current, declaring)
                        || self
                            .class_chain(current)
                            .iter()
                            .any(|c| same_template(c, declaring))
                        || self
                            .class_templates
                            .get(current)
                            .and_then(|tpl| tpl.parent.as_ref())
                            .map(|(p, _)| same_template(p, declaring))
                            .unwrap_or(false)
                }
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

    /// Signature identity of a method declaration for
    /// override/overload purposes: receiver kind, parameter
    /// types after `self`, async effect. The receiver's
    /// class and the return type are excluded (an override
    /// may return a subtype). `None` when the key is unknown.
    pub fn method_sig_identity(&self, key: &str) -> Option<(String, Vec<Type>, bool)> {
        let sig = self.fns.get(key)?;
        let has_self = self.method_key_has_self.get(key).copied().unwrap_or(false);
        if has_self {
            let kind = match sig.params.first() {
                Some(Type::Ref(true, _)) => "&mut Self",
                Some(Type::Ref(false, _)) => "&Self",
                Some(_) => "Self",
                None => "none",
            };
            Some((
                kind.to_string(),
                sig.params.iter().skip(1).cloned().collect(),
                sig.is_async,
            ))
        } else {
            Some(("none".to_string(), sig.params.clone(), sig.is_async))
        }
    }

    /// Every overload candidate for `method` visible through
    /// `owner`: (declaring owner, fn key, has self), nearest
    /// declaration first. For a class, the whole chain
    /// contributes (an inherited overload set merges with
    /// overloads added in a subclass); declarations with the
    /// same signature identity as a nearer one are shadowed
    /// (that is the override). A generic overload (plain key,
    /// type parameters in its signature) is kept as the
    /// fallback candidate.
    pub fn method_candidates(&self, owner: &str, method: &str) -> Vec<(String, String, bool)> {
        let mut owners: Vec<String> = Vec::new();
        if self.classes.contains_key(owner) {
            for class in self.class_chain(owner) {
                owners.push(class.clone());
                if let Some(tpl) = self.classes[&class].template.clone() {
                    if tpl != class {
                        owners.push(tpl);
                    }
                }
            }
        } else {
            owners.push(owner.to_string());
            let base = Self::base_owner_name(owner);
            if base != owner {
                owners.push(base);
            }
        }
        let mut out: Vec<(String, String, bool)> = Vec::new();
        let mut seen_identities: Vec<(String, Vec<Type>, bool)> = Vec::new();
        for candidate_owner in owners {
            let keys: Vec<String> = match self
                .method_overloads
                .get(&(candidate_owner.clone(), method.to_string()))
            {
                Some(keys) => keys.clone(),
                None => match self
                    .methods
                    .get(&(candidate_owner.clone(), method.to_string()))
                {
                    Some((key, _)) => vec![key.clone()],
                    None => Vec::new(),
                },
            };
            for key in keys {
                if out.iter().any(|(_, k, _)| *k == key) {
                    continue;
                }
                let has_self = self
                    .method_key_has_self
                    .get(&key)
                    .copied()
                    .unwrap_or_else(|| {
                        self.methods
                            .get(&(candidate_owner.clone(), method.to_string()))
                            .map(|(_, h)| *h)
                            .unwrap_or(false)
                    });
                // Generic overloads keep the plain key and a
                // parameterised signature; they never shadow
                // or get shadowed by a concrete signature.
                let is_generic = self.generic_fns.contains_key(&key);
                if !is_generic {
                    if let Some(identity) = self.method_sig_identity(&key) {
                        if seen_identities.contains(&identity) {
                            continue;
                        }
                        seen_identities.push(identity);
                    }
                }
                out.push((candidate_owner.clone(), key, has_self));
            }
        }
        out
    }

    /// Dynamic-dispatch targets for a virtual call through
    /// static class `static_owner` to the overload identified
    /// by `chosen_key`: for every concrete class in its
    /// subtree, the nearest concrete implementation with the
    /// same signature identity. Returns (class ids, target
    /// fn key, declaring owner) grouped by target key. A
    /// private declaration is not a virtual slot, and a
    /// `final` slot has exactly one target.
    pub fn dispatch_targets_key(
        &self,
        static_owner: &str,
        method: &str,
        chosen_key: &str,
    ) -> Vec<(Vec<i64>, String, String)> {
        let mut groups: Vec<(Vec<i64>, String, String)> = Vec::new();
        if !self.classes.contains_key(static_owner) || !self.classes[static_owner].in_hierarchy {
            return groups;
        }
        let Some(identity) = self.method_sig_identity(chosen_key) else {
            return groups;
        };
        // A private slot is not virtual: a same-named method
        // in a subclass is a separate method and must never
        // capture calls through the declaring class.
        for class in self.class_chain(static_owner) {
            if let Some(info) = self.classes.get(&class) {
                for decl in &info.declared_methods {
                    if decl.name == method
                        && self.method_sig_identity(&decl.key).as_ref() == Some(&identity)
                        && decl.vis == Visibility::Private
                    {
                        return groups;
                    }
                }
            }
        }
        for class in self.class_subtree(static_owner) {
            let info = &self.classes[&class];
            if info.is_abstract || info.is_sealed {
                continue;
            }
            if info.type_args.iter().any(type_contains_param) {
                continue;
            }
            let mut target: Option<(String, String)> = None;
            for anc in self.class_chain(&class) {
                let Some(anc_info) = self.classes.get(&anc) else {
                    continue;
                };
                let mut matched = false;
                for decl in &anc_info.declared_methods {
                    if decl.name != method
                        || self.method_sig_identity(&decl.key).as_ref() != Some(&identity)
                    {
                        continue;
                    }
                    if decl.vis == Visibility::Private && anc != static_owner {
                        continue;
                    }
                    matched = true;
                    if !decl.is_abstract {
                        target = Some((decl.key.clone(), anc.clone()));
                    }
                    break;
                }
                if matched {
                    break;
                }
            }
            if let Some((key, declaring)) = target {
                match groups.iter_mut().find(|(_, k, _)| *k == key) {
                    Some((ids, _, _)) => ids.push(info.id),
                    None => groups.push((vec![info.id], key, declaring)),
                }
            }
        }
        groups
    }

    /// Whether a call to the `chosen_key` overload through
    /// `static_owner` needs runtime dispatch.
    pub fn needs_dispatch_key(&self, static_owner: &str, method: &str, chosen_key: &str) -> bool {
        self.dispatch_targets_key(static_owner, method, chosen_key)
            .len()
            > 1
    }

    /// Dynamic-dispatch targets for a virtual call through
    /// static class `static_owner`: for every concrete class in
    /// its subtree, the nearest concrete implementation of
    /// `method` at or above it. Returns (class id, declaring
    /// owner) pairs grouped by declaring owner.
    pub fn dispatch_targets(&self, static_owner: &str, method: &str) -> Vec<(Vec<i64>, String)> {
        let Some((_, key, _)) = self.lookup_method(static_owner, method) else {
            return Vec::new();
        };
        self.dispatch_targets_key(static_owner, method, &key)
            .into_iter()
            .map(|(ids, _, declaring)| (ids, declaring))
            .collect()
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
                | Type::Float16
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
                    // A destructor makes the type non-Copy:
                    // copies would run `drop` twice.
                    if self.destructor_owners.contains(&name)
                        || self
                            .destructor_owners
                            .contains(&Self::base_owner_name(&name))
                    {
                        return false;
                    }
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
                Type::Param(_)
                | Type::Fn(_, _, _)
                | Type::Str
                | Type::List(_)
                | Type::Array(_, _)
                | Type::Dyn(..)
                | Type::Int128
                | Type::UInt128 => return false,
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
                Type::Option(inner) | Type::List(inner) | Type::Array(inner, _) => {
                    work.push(*inner)
                }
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
            // Closure50-a: user `impl Int128` methods were
            // unreachable (owner was None).
            Type::Int128 => Some("Int128".into()),
            Type::UInt128 => Some("UInt128".into()),
            Type::Float => Some("Float".into()),
            Type::Float16 => Some("Float16".into()),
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
            TypeExpr::Generic(name, args, _) if name == "$pure_fn" => {
                // Closure28-c: `pure fn(A) -> R`; the
                // value type is the plain fn type, the
                // purity is tracked separately.
                match args.first() {
                    Some(TypeExpr::Fn(params, ret, _)) => Type::Fn(
                        false,
                        params.iter().map(|t| self.resolve_type(t)).collect(),
                        Box::new(self.resolve_type(ret)),
                    ),
                    _ => Type::Error,
                }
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
            TypeExpr::Generic(name, args, span) if name == "Array" && args.len() == 2 => {
                let elem = self.resolve_type(&args[0]);
                let n = match &args[1] {
                    TypeExpr::Named(c, _) => c
                        .strip_prefix("$const")
                        .and_then(|v| v.parse::<usize>().ok())
                        .unwrap_or(0),
                    _ => 0,
                };
                Type::Array(Box::new(elem), n)
            }
            TypeExpr::Generic(name, args, span) if name == "$dyn" => {
                let trait_name = match args.first() {
                    Some(TypeExpr::Named(n, _)) => n.clone(),
                    _ => String::new(),
                };
                if !self.ensure_trait(&trait_name) {
                    self.err(
                        *span,
                        "E101",
                        format!("unknown trait `{trait_name}` in `dyn {trait_name}`"),
                    );
                }
                // Closure29-d: associated-type bindings
                // (`dyn Iter<Item = Int>`), validated
                // against the trait (supertraits
                // included) and sorted by name so the
                // type identity is order-independent.
                let mut binds: Vec<(String, Type)> = Vec::new();
                for arg in args.iter().skip(1) {
                    if let TypeExpr::Generic(bname, bargs, bspan) = arg {
                        if bname == "$assoc_bind" && bargs.len() == 2 {
                            if let TypeExpr::Named(aname, _) = &bargs[0] {
                                if binds.iter().any(|(n, _)| n == aname) {
                                    self.err(
                                        *bspan,
                                        "E101",
                                        format!(
                                            "duplicate associated-type binding `{aname}` in `dyn {trait_name}`"
                                        ),
                                    );
                                } else if !self
                                    .trait_all_assoc(&trait_name)
                                    .iter()
                                    .any(|(_, n, _)| n == aname)
                                {
                                    self.err(
                                        *bspan,
                                        "E101",
                                        format!(
                                            "trait `{trait_name}` has no associated type `{aname}` to bind in `dyn {trait_name}`"
                                        ),
                                    );
                                }
                                let ty = self.resolve_type(&bargs[1]);
                                binds.push((aname.clone(), ty));
                            }
                        }
                    }
                }
                binds.sort_by(|a, b| a.0.cmp(&b.0));
                Type::Dyn(trait_name, binds)
            }
            TypeExpr::Generic(name, args, span) if name == "$assoc" => {
                let owner = match args.first() {
                    Some(TypeExpr::Named(n, _)) => n.clone(),
                    _ => String::new(),
                };
                let assoc = match args.get(1) {
                    Some(TypeExpr::Named(n, _)) => n.clone(),
                    _ => String::new(),
                };
                self.resolve_assoc_type(&owner, &assoc, *span)
            }
            // `Box<Int>::Item`: associated type of a
            // generic owner with concrete arguments.
            TypeExpr::Generic(name, args, span) if name == "$assoc_owner" => {
                let assoc = match args.get(1) {
                    Some(TypeExpr::Named(n, _)) => n.clone(),
                    _ => String::new(),
                };
                let owner_ty = match args.first() {
                    Some(owner) => self.resolve_type(owner),
                    None => Type::Error,
                };
                match self.assoc_type_of(&owner_ty, &assoc) {
                    Some(t) => t,
                    None => {
                        self.err(
                            *span,
                            "E101",
                            format!("no associated type `{assoc}` for `{}`", owner_ty.display()),
                        );
                        Type::Error
                    }
                }
            }
            TypeExpr::Generic(name, args, span) => {
                self.check_deprecated_type(*span, name);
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

    /// `Owner::Assoc` / `Self::Assoc` / `T::Assoc`.
    fn resolve_assoc_type(&mut self, owner: &str, assoc: &str, span: Span) -> Type {
        if owner == "Self" {
            return match self.current_impl.clone() {
                Some(o) if o == "Self" => Type::Param(format!("Self::{assoc}")),
                Some(o) => self.lookup_assoc_type(&o, assoc, span),
                None => {
                    self.err(
                        span,
                        "E101",
                        format!("`Self::{assoc}` outside a trait or impl"),
                    );
                    Type::Error
                }
            };
        }
        if self.current_type_params.iter().any(|(n, _)| n == owner) {
            // An explicit binding (`T: Iter<Item =
            // Int>`, closure30-a) or a supertrait
            // constraint on the bound (`T: B`,
            // `trait B: A<Item = Int>`) fixes the
            // associated type concretely.
            if let Some(bound) = self
                .current_type_params
                .iter()
                .find(|(n, _)| n == owner)
                .and_then(|(_, b)| b.clone())
            {
                if let Some(ty) = self.bound_assoc_constraint(&bound, assoc) {
                    return ty;
                }
            }
            return Type::Param(format!("{owner}::{assoc}"));
        }
        self.lookup_assoc_type(owner, assoc, span)
    }

    fn lookup_assoc_type(&mut self, owner: &str, assoc: &str, span: Span) -> Type {
        let mut found: Vec<Type> = Vec::new();
        for ((_, o, a), ty) in &self.assoc_impls {
            if a == assoc
                && (o == owner || *o == Self::base_owner_name(owner))
                && !found.contains(ty)
            {
                found.push(ty.clone());
            }
        }
        match found.len() {
            1 => found.into_iter().next().unwrap(),
            0 => {
                self.err(
                    span,
                    "E101",
                    format!("no associated type `{assoc}` for `{owner}`; assign it in `impl Trait for {owner} {{ type {assoc} = ...; }}`"),
                );
                Type::Error
            }
            _ => {
                self.err(
                    span,
                    "E102",
                    format!("associated type `{owner}::{assoc}` is ambiguous across traits"),
                );
                Type::Error
            }
        }
    }

    /// Associated type `assoc` of a concrete owner type,
    /// substituting the owner's type arguments into an
    /// assignment that mentions its parameters (`impl
    /// Iter for Box<T> { type Item = T; }` gives
    /// `Box<Int>::Item = Int`). None when no impl assigns
    /// it (or several traits assign different types).
    pub fn assoc_type_of(&self, concrete: &Type, assoc: &str) -> Option<Type> {
        let owner = match concrete {
            Type::Named(n) => Self::base_owner_name(n),
            other => other.display(),
        };
        let mut found: Vec<Type> = Vec::new();
        for ((_, o, a), ty) in &self.assoc_impls {
            if *o == owner && a == assoc {
                let resolved = match concrete {
                    Type::Named(n) => match generic_instance(n) {
                        Some((base, args)) => {
                            let params = self.impl_type_params(&base);
                            let subst: HashMap<String, Type> = params
                                .iter()
                                .map(|(p, _)| p.clone())
                                .zip(args.iter().cloned())
                                .collect();
                            subst_type(ty, &subst)
                        }
                        None => ty.clone(),
                    },
                    _ => ty.clone(),
                };
                if !found.contains(&resolved) {
                    found.push(resolved);
                }
            }
        }
        if found.len() == 1 {
            found.into_iter().next()
        } else {
            None
        }
    }

    /// Add `T::Assoc` entries for every associated type of
    /// each concrete type in `subst`, so `subst_type`
    /// resolves `Param("T::Item")` to the impl's concrete
    /// assignment (owner type arguments substituted).
    pub fn enrich_assoc_subst(&self, subst: &mut HashMap<String, Type>) {
        let entries: Vec<(String, Type)> =
            subst.iter().map(|(k, v)| (k.clone(), v.clone())).collect();
        for (param, concrete) in entries {
            if param.contains("::") {
                continue;
            }
            let owner = match &concrete {
                Type::Named(n) => Self::base_owner_name(n),
                other => other.display(),
            };
            let names: Vec<String> = self
                .assoc_impls
                .keys()
                .filter(|(_, o, _)| *o == owner)
                .map(|(_, _, a)| a.clone())
                .collect();
            for a in names {
                if let Some(ty) = self.assoc_type_of(&concrete, &a) {
                    subst.entry(format!("{param}::{a}")).or_insert(ty);
                }
            }
        }
    }

    fn resolve_alias(&mut self, name: &str, span: Span) -> Type {
        if let Some(t) = self.aliases.get(name).cloned() {
            return t;
        }
        let Some(decl) = self.alias_decls.get(name).cloned() else {
            let hint = self.type_hint(name);
            self.err(span, "E101", format!("unknown type `{name}`{hint}"));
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
        if name != "Self" {
            self.check_deprecated_type(span, name);
        }
        match name {
            "Bool" | "Int" | "Int64" | "Int8" | "Int16" | "Int32" | "Byte" | "UInt8" | "UInt16"
            | "UInt32" | "UInt64" | "Int128" | "UInt128" | "Float" | "Float64" | "Float32"
            | "Float16" | "Char" | "String" | "Unit" => {
                Type::from_name(name).expect("builtin scalar")
            }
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
                    } else if let Some(tpl) = self.class_templates.get(&owner).cloned() {
                        let args: Vec<Type> = tpl
                            .type_params
                            .iter()
                            .map(|(n, _)| Type::Param(n.clone()))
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
                    || self.class_templates.contains_key(name)
                {
                    self.err(
                        span,
                        "E102",
                        format!("generic type `{name}` needs type arguments, e.g. `{name}<Int>`"),
                    );
                    Type::Error
                } else {
                    let hint = self.type_hint(name);
                    self.err(span, "E101", format!("unknown type `{name}`{hint}"));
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
        self.check_async_params_ex(span, what, params, false);
    }

    /// As `check_async_params`, but an owning `self: Self`
    /// receiver of a class method is exempt from the
    /// class-alias rule (closure batch 15): the receiver is
    /// consumed by the call and YIR deep-copies the dynamic
    /// object at the thread boundary, so no alias crosses.
    /// Borrowed receivers and every other parameter keep
    /// the full rule.
    fn check_async_params_ex(
        &mut self,
        span: Span,
        what: &str,
        params: &[Type],
        exempt_receiver: bool,
    ) {
        for (i, pty) in params.iter().enumerate() {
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
            if exempt_receiver && i == 0 && matches!(pty, Type::Named(_)) {
                continue;
            }
            self.check_sendable(span, pty, &format!("`async {what}` parameter"));
        }
    }

    /// The first class type reachable inside `ty` outside a
    /// synchronized container (`Channel<T>`/`CancelToken` subtrees
    /// are exempt: the value inside is only reachable under the
    /// channel's lock, which is how `Mutex<T>` works). Classes are
    /// reference types: a Copy class value aliases one heap box, so
    /// letting it cross a thread boundary while the sender keeps an
    /// alias is an unsynchronized data race (spec 13.2: no shared
    /// mutable state without Actor/Lock/Atomic). Plain Copy
    /// structs/enums/tuples are value types and are deep-copied at
    /// the boundary instead (see YIR `copy_for_thread_boundary`).
    fn contains_class(&self, ty: &Type) -> Option<String> {
        let mut work: Vec<Type> = vec![ty.clone()];
        let mut seen: HashSet<String> = HashSet::new();
        while let Some(t) = work.pop() {
            match t {
                Type::Option(inner) | Type::List(inner) => work.push(*inner),
                Type::Result(a, b) => {
                    work.push(*a);
                    work.push(*b);
                }
                Type::Tuple(ts) => work.extend(ts),
                Type::Named(name) => {
                    if name.starts_with("Channel$") || name == "CancelToken" {
                        continue;
                    }
                    let base = Self::base_owner_name(&name);
                    if self.classes.contains_key(&base) {
                        return Some(base);
                    }
                    if !seen.insert(name.clone()) {
                        continue;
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
        None
    }

    /// Reject a Copy value containing a class at a thread boundary
    /// (spawn capture, async parameter, channel element): the
    /// sender keeps an alias to the same heap box, so concurrent
    /// mutation races. Non-Copy values move exclusively and are
    /// fine; wrap a class in `Mutex<T>`/an actor to share it.
    fn check_sendable(&mut self, span: Span, ty: &Type, what: &str) {
        if self.is_copy(ty) {
            if let Some(class) = self.contains_class(ty) {
                self.err(
                    span,
                    "E203",
                    format!(
                        "{what} of type {} contains class `{class}`, a reference type whose copies alias one heap box; sharing it across threads would race — wrap it in `Mutex<T>` or an actor, or pass a plain struct value",
                        ty.display()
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
        self.check_sendable(span, elem, "channel element");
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
        if self.classes.contains_key(&encoded) {
            return Type::Named(encoded);
        }
        if self.class_templates.contains_key(name) {
            return self.instantiate_class(name, arg_tys, &encoded, span);
        }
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
            if !arg_tys.iter().any(type_contains_param) {
                self.synthesize_derives_named(&encoded, name, span);
            }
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
            if !arg_tys.iter().any(type_contains_param) {
                self.synthesize_derives_named(&encoded, name, span);
            }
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
            // An associated-type placeholder (`T::Item`)
            // is never inferred from the argument itself:
            // it is determined by `T`'s impl (filled by
            // `enrich_assoc_subst`), and the argument is
            // then checked against that concrete type.
            // Binding it here accepted any argument type.
            (Type::Param(n), _) if n.contains("::") => true,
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
                | "UInt16" | "UInt32" | "UInt64" | "Int128" | "UInt128" | "Float" | "Float64"
                | "Float32" | "Float16" | "Char" | "String" | "Unit" => Type::from_name(name),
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
                    if self.structs.contains_key(name)
                        || self.enums.contains_key(name)
                        || self.classes.contains_key(name)
                    {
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
            TypeExpr::Generic(name, args, _) if name == "Array" && args.len() == 2 => {
                let elem = self.resolve_type_clone_params(&args[0], extra_params)?;
                let n = match &args[1] {
                    TypeExpr::Named(c, _) => c
                        .strip_prefix("$const")
                        .and_then(|v| v.parse::<usize>().ok())?,
                    _ => return None,
                };
                Some(Type::Array(Box::new(elem), n))
            }
            TypeExpr::Generic(name, args, _) if name == "$dyn" => match args.first()? {
                TypeExpr::Named(n, _) => {
                    let mut binds: Vec<(String, Type)> = Vec::new();
                    for arg in args.iter().skip(1) {
                        if let TypeExpr::Generic(bname, bargs, _) = arg {
                            if bname == "$assoc_bind" && bargs.len() == 2 {
                                if let TypeExpr::Named(aname, _) = &bargs[0] {
                                    let ty =
                                        self.resolve_type_clone_params(&bargs[1], extra_params)?;
                                    binds.push((aname.clone(), ty));
                                }
                            }
                        }
                    }
                    binds.sort_by(|a, b| a.0.cmp(&b.0));
                    Some(Type::Dyn(n.clone(), binds))
                }
                _ => None,
            },
            TypeExpr::Generic(name, args, _) if name == "$assoc" => {
                let owner = match args.first()? {
                    TypeExpr::Named(n, _) => n.clone(),
                    _ => return None,
                };
                let assoc = match args.get(1)? {
                    TypeExpr::Named(n, _) => n.clone(),
                    _ => return None,
                };
                if owner == "Self" {
                    match self.current_impl.as_deref() {
                        Some("Self") => Some(Type::Param(format!("Self::{assoc}"))),
                        Some(o) => self
                            .assoc_impls
                            .iter()
                            .find(|((_, oo, a), _)| oo == o && *a == assoc)
                            .map(|(_, t)| t.clone()),
                        None => None,
                    }
                } else if extra_params.iter().any(|n| n == &owner)
                    || self.current_type_params.iter().any(|(n, _)| n == &owner)
                {
                    // A bound binding / supertrait
                    // constraint fixes `T::Item`
                    // (closure30-a).
                    let fixed = self
                        .current_type_params
                        .iter()
                        .find(|(n, _)| n == &owner)
                        .and_then(|(_, b)| b.as_deref())
                        .and_then(|b| self.bound_assoc_constraint(b, &assoc));
                    Some(fixed.unwrap_or_else(|| Type::Param(format!("{owner}::{assoc}"))))
                } else {
                    self.assoc_type_of(&Type::Named(owner), &assoc)
                }
            }
            TypeExpr::Generic(name, args, _) if name == "$pure_fn" => match args.first()? {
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
                _ => None,
            },
            TypeExpr::Generic(name, args, _) if name == "$assoc_owner" => {
                let assoc = match args.get(1)? {
                    TypeExpr::Named(n, _) => n.clone(),
                    _ => return None,
                };
                let owner_ty = self.resolve_type_clone_params(args.first()?, extra_params)?;
                self.assoc_type_of(&owner_ty, &assoc)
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
                    && !self.class_templates.contains_key(name)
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
                if name == "$variadic" {
                    return fields.first().and_then(|(_, v, _)| self.guess_type(v));
                }
                if self.structs.contains_key(name) {
                    return Some(Type::Named(name.clone()));
                }
                if let Some(tpl) = self.class_templates.get(name) {
                    // Generic class literal: infer from the
                    // flattened field patterns.
                    let param_args: Vec<Type> = tpl
                        .type_params
                        .iter()
                        .map(|(n, _)| Type::Param(n.clone()))
                        .collect();
                    let encoded_param = format!(
                        "{}${}",
                        name,
                        param_args
                            .iter()
                            .map(type_code)
                            .collect::<Vec<_>>()
                            .join("$")
                    );
                    let mut subst: HashMap<String, Type> = HashMap::new();
                    for (fname, value, _) in fields {
                        if let Some((_, finfo)) = self.lookup_field(&encoded_param, fname) {
                            if let Some(actual) = self.guess_type(value) {
                                Self::unify(&finfo.ty, &actual, &mut subst);
                            }
                        }
                    }
                    let arg_tys: Vec<Type> = tpl
                        .type_params
                        .iter()
                        .map(|(n, _)| subst.get(n).cloned())
                        .collect::<Option<Vec<_>>>()?;
                    let encoded = format!(
                        "{}${}",
                        name,
                        arg_tys.iter().map(type_code).collect::<Vec<_>>().join("$")
                    );
                    register_generic_instance(&encoded, name, &arg_tys);
                    return Some(Type::Named(encoded));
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
            ExprKind::Defer(_)
            | ExprKind::DeferExpr(_)
            | ExprKind::Select(_)
            | ExprKind::Guard { .. } => Some(Type::Unit),
            ExprKind::Yield(_) => Some(Type::Unit),
            // Source-preserving-parse nodes; a normal parse
            // expands these away before checking.
            ExprKind::YieldFrom(_)
            | ExprKind::MacroCall(..)
            | ExprKind::NamedArg(..)
            | ExprKind::Spread(..) => None,
            ExprKind::Field(base, field) => {
                let bt = self.guess_type(base)?.deref();
                match &bt {
                    Type::Tuple(ts) => field.parse::<usize>().ok().and_then(|i| ts.get(i).cloned()),
                    _ => self.readable_field_type(&bt, field),
                }
            }
            ExprKind::Index(base, idx) => match self.guess_type(base)?.deref() {
                Type::List(elem) | Type::Array(elem, _) => Some(*elem),
                // Closure19-e: index read on a user type
                // guesses the `get` return type, so an
                // operator on the result dispatches.
                Type::Named(owner) => self
                    .method_sig_for_args(&owner, "get", &[self.guess_type(idx)])
                    .map(|(decl, sig, _)| (decl, sig))
                    .filter(|(_, sig)| sig.params.len() == 2 && !sig.is_async)
                    .map(|(_, sig)| sig.ret),
                // Closure19-e: index read through a trait
                // bound guesses the bound `get` return type.
                Type::Param(pname) => self
                    .bound_operator_sig(&pname, "get")
                    .filter(|sig| sig.params.len() == 2 && !sig.is_async)
                    .map(|sig| sig.ret),
                // Closure20-e: index read through
                // `dyn Trait` guesses the trait `get`
                // return type (`Self` as the trait object).
                Type::Dyn(trait_name, _dyn_binds) => self
                    .dyn_operator_sig(&trait_name, &_dyn_binds, "get")
                    .filter(|sig| sig.params.len() == 2 && !sig.is_async)
                    .map(|sig| sig.ret),
                _ => None,
            },
            ExprKind::Qualified(parts) => self.guess_qualified(parts, &[]),
            ExprKind::GenericCall(name, type_args, args) => {
                if name == "$reflect$typecheck" {
                    return args.first().and_then(|inner| self.guess_type(inner));
                }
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
                let template = self.generic_key_for(name)?;
                let sig = self.fns.get(&template)?;
                let tpl = self.generic_fns.get(&template)?;
                let mut subst: HashMap<String, Type> = HashMap::new();
                for ((pname, _), targ) in tpl.type_params.iter().zip(type_args.iter()) {
                    subst.insert(pname.clone(), self.resolve_type_clone(targ)?);
                }
                self.enrich_assoc_subst(&mut subst);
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
                    if let Some(template) = self.generic_key_for(name) {
                        let sig = self.fns.get(&template)?.clone();
                        let tpl = self.generic_fns.get(&template)?.clone();
                        let mut subst: HashMap<String, Type> = HashMap::new();
                        for (arg, pty) in args.iter().zip(sig.params.iter()) {
                            if let Some(actual) = self.guess_type(arg) {
                                Self::unify(pty, &actual, &mut subst);
                            }
                        }
                        if tpl.type_params.iter().any(|(n, _)| !subst.contains_key(n)) {
                            return None;
                        }
                        self.enrich_assoc_subst(&mut subst);
                        let ret = subst_type(&sig.ret, &subst);
                        return Some(if sig.is_async {
                            task_type_of(&ret)
                        } else {
                            ret
                        });
                    }
                    match name.as_str() {
                        "class_depth" | "class_id" => Some(Type::Int),
                        "class_is_abstract" | "class_is_final" | "class_is_sealed" => {
                            Some(Type::Bool)
                        }
                        "to_string"
                        | "debug_render"
                        | "input"
                        | "arg"
                        | "char_string"
                        | "byte_string"
                        | "tcp_recv"
                        | "os_random"
                        | "class_name"
                        | "class_parent_name"
                        | "class_ancestors"
                        | "class_fields"
                        | "class_methods"
                        | "class_traits"
                        | "class_subclasses"
                        | "class_metadata"
                        | "udp_recv"
                        | "udp_recv_from"
                        | "udp_recv_from_ecn"
                        | "udp_peer_host"
                        | "net_resolve"
                        | "net_parse_ip"
                        | "net_error_string"
                        | "net_hostname"
                        | "tcp_peer_host"
                        | "tcp_local_host"
                        | "tcp_recv_n"
                        | "udp_local_host"
                        | "udp_peek"
                        | "net_idna_to_ascii"
                        | "net_search_domains"
                        | "__yev_recover_message"
                        | "udp_recv_trunc"
                        | "udp_recv_batch"
                        | "udp_recv_batch_from"
                        | "tcp_info"
                        | "net_nss_hosts"
                        | "net_sort_addresses"
                        | "net_connect_errors" => Some(Type::Str),
                        "print"
                        | "println"
                        | "eprint"
                        | "eprintln"
                        | "sleep_ms"
                        | "__yev_recover_disarm"
                        | "__yev_recover_set_reply"
                        | "__yev_recover_close_reply" => Some(Type::Unit),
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
                        | "udp_set_ecn"
                        | "udp_set_recv_ecn"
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
                        | "sock_bind"
                        | "sock_listen"
                        | "sock_connect"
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
                        | "float_bits"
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
                        | "udp_get_ecn"
                        | "udp_last_recv_ecn"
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
                        | "sock_open"
                        | "file_try_lock" => Some(Type::Int),
                        "toFloat" | "float_from_bits" => Some(Type::Float),
                        "toInt8" => Some(Type::Int8),
                        "toInt16" => Some(Type::Int16),
                        "toInt32" => Some(Type::Int32),
                        "toByte" => Some(Type::Byte),
                        "toUInt16" => Some(Type::UInt16),
                        "toUInt32" => Some(Type::UInt32),
                        "toUInt64" => Some(Type::UInt64),
                        "toFloat32" => Some(Type::Float32),
                        "toInt128" => Some(Type::Int128),
                        "toUInt128" => Some(Type::UInt128),
                        "toFloat16" => Some(Type::Float16),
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
                        "__yev_recover_new" | "__yev_recover_arm" => Some(Type::Int),
                        "__yev_recover_kill" => Some(Type::Bool),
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
            ExprKind::SafeNav(..)
            | ExprKind::Coalesce(..)
            | ExprKind::Pipeline(..)
            | ExprKind::When(..)
            | ExprKind::IfLet(..)
            | ExprKind::SpreadList(_) => None,
            ExprKind::Interp(_) => Some(Type::Str),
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

    fn guess_method_type(&self, bt: &Type, method: &str, args: &[Expr]) -> Option<Type> {
        if let Type::Dyn(trait_name, _dyn_binds) = bt {
            let sig = self.dyn_operator_sig(trait_name, _dyn_binds, method)?;
            return Some(if sig.is_async {
                task_type_of(&sig.ret)
            } else {
                sig.ret
            });
        }
        if let Type::Param(pname) = bt {
            let bound = self
                .current_type_params
                .iter()
                .find(|(n, _)| n == pname)
                .and_then(|(_, b)| b.clone())?;
            let (owner, _tdecl, m) = self.bound_method(&bound, method)?;
            let mut extra = vec!["Self".to_string()];
            extra.extend(m.type_params.iter().map(|(n, _)| n.clone()));
            let mut subst: HashMap<String, Type> = HashMap::new();
            subst.insert("Self".to_string(), Type::Param(pname.clone()));
            self.bound_assoc_subst(&bound, pname, &owner, &mut subst);
            // Generic trait method: infer its parameters
            // from the argument guesses, as the checker
            // proper does.
            for (arg, (_, pty, _)) in args.iter().zip(m.params.iter().skip(1)) {
                if let (Some(actual), Some(pattern)) = (
                    self.guess_type(arg),
                    self.resolve_type_clone_params(pty, &extra),
                ) {
                    Self::unify(&subst_type(&pattern, &subst), &actual, &mut subst);
                }
            }
            let ret = self.resolve_type_clone_params(&m.ret, &extra)?;
            let ret = subst_type(&ret, &subst);
            if m.type_params
                .iter()
                .any(|(n, _)| !subst.contains_key(n) && ret == Type::Param(n.clone()))
            {
                return None;
            }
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
            (Type::Named(name), "is_done") if name.starts_with("Task$") => Some(Type::Bool),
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
            (Type::List(_), "push")
            | (Type::List(_), "insert")
            | (Type::List(_), "clear")
            | (Type::List(_), "resize") => Some(Type::Unit),
            (Type::List(_), "contains")
            | (Type::List(_), "is_empty")
            | (Type::Str, "contains")
            | (Type::Str, "starts_with")
            | (Type::Str, "ends_with")
            | (Type::Str, "is_empty") => Some(Type::Bool),
            (Type::List(_), "len")
            | (Type::Array(_, _), "len")
            | (Type::Str, "len")
            | (Type::Str, "byte_at") => Some(Type::Int),
            (Type::Str, "slice")
            | (Type::Str, "trim")
            | (Type::Str, "upper")
            | (Type::Str, "lower")
            | (Type::Str, "repeat") => Some(Type::Str),
            (other, _) => num_method(method).and_then(|m| num_method_ret(other, m)),
        }
    }

    pub fn check_program(&mut self, prog: &Program) -> Vec<Diagnostic> {
        // Closure28-c: `pure fn(...)` parameter flags
        // per declaration, known before bodies check
        // so call sites can record pure arguments.
        for item in &prog.items {
            match item {
                Item::Fn(f) => {
                    self.pure_param_flags.insert(
                        f.name.clone(),
                        f.params
                            .iter()
                            .map(|(_, ty, _)| Self::is_pure_fn_type(ty))
                            .collect(),
                    );
                }
                Item::Impl(im) => {
                    for m in &im.methods {
                        self.pure_param_flags.insert(
                            format!("{}${}", im.type_name, m.name),
                            m.params
                                .iter()
                                .map(|(_, ty, _)| Self::is_pure_fn_type(ty))
                                .collect(),
                        );
                    }
                }
                Item::Class(c) => {
                    for m in &c.methods {
                        self.pure_param_flags.insert(
                            format!("{}${}", c.name, m.decl.name),
                            m.decl
                                .params
                                .iter()
                                .map(|(_, ty, _)| Self::is_pure_fn_type(ty))
                                .collect(),
                        );
                    }
                }
                Item::Trait(t) => {
                    for m in &t.methods {
                        self.pure_param_flags.insert(
                            format!("{}${}", t.name, m.name),
                            m.params
                                .iter()
                                .map(|(_, ty, _)| Self::is_pure_fn_type(ty))
                                .collect(),
                        );
                    }
                }
                _ => {}
            }
        }
        // Pre-scan destructor owners so `is_copy` (a type
        // with a destructor is never Copy) is exact from
        // the first signature on.
        for item in &prog.items {
            match item {
                Item::Impl(im) => {
                    if im.methods.iter().any(|m| m.name == "drop") {
                        self.destructor_owners.insert(im.type_name.clone());
                    }
                }
                Item::Class(c) if c.methods.iter().any(|m| m.decl.name == "drop") => {
                    self.destructor_owners.insert(c.name.clone());
                }
                _ => {}
            }
        }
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
            "Int128",
            "UInt128",
            "Float",
            "Float64",
            "Float32",
            "Float16",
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
            "debug_render",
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
            "udp_set_ecn",
            "udp_get_ecn",
            "udp_set_recv_ecn",
            "udp_recv_from_ecn",
            "udp_last_recv_ecn",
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
            "net_nss_hosts",
            "net_sort_addresses",
            "net_connect_errors",
            "sock_open",
            "sock_bind",
            "sock_listen",
            "sock_connect",
            "udp_recv_batch_from",
            "rename_file",
            "io_read_file",
            "io_read_range",
            "io_write_file",
            "io_append_file",
            "io_copy_file",
            "io_rename",
            "io_remove",
            "io_mkdir",
            "io_rmdir",
            "io_list_dir",
            "io_stat",
            "io_statvfs",
            "io_watch_open",
            "io_watch_next",
            "io_watch_close",
            "io_chmod",
            "io_open_rw",
            "io_pread",
            "io_pwrite",
            "io_lock_range",
            "io_unlock_range",
            "io_close_fd",
            "io_fsync_fd",
            "io_ftruncate",
            "io_thread_id",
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
            "toInt128",
            "toUInt128",
            "toFloat16",
            "toChar",
            "input",
            "time_ms",
            "monotonic_ms",
            "env",
            "sleep_ms",
            "char_string",
            "byte_string",
            "os_random",
            "float_bits",
            "float_from_bits",
            "spawn",
            "__yev_recover_new",
            "__yev_recover_arm",
            "__yev_recover_disarm",
            "__yev_recover_kill",
            "__yev_recover_message",
            "__yev_recover_set_reply",
            "__yev_recover_close_reply",
            "channel",
            "cancel_token",
            "sleep_cancellable",
            "spawn_cancellable",
            "downcast",
            "is_a",
            "class_name",
            "class_parent_name",
            "class_ancestors",
            "class_depth",
            "class_id",
            "class_is_abstract",
            "class_is_final",
            "class_is_sealed",
            "class_fields",
            "class_methods",
            "class_traits",
            "class_subclasses",
            "class_metadata",
        ];
        // Chapter 14 annotation records (synthetic `$meta$…`
        // constants emitted by the parser; they travel with imports,
        // so @deprecated/@must_use work across files).
        // Closure24: records are collected raw here and
        // associated with their exact declaration below,
        // once overload keys exist: a record's span is
        // its annotation, immediately before the
        // declaration it annotates, so same-file
        // overloads each keep their own record instead
        // of sharing one by name.
        let mut meta_records: Vec<(&'static str, String, String, Span)> = Vec::new();
        for item in &prog.items {
            if let Item::Const(decl) = item {
                if let Some(rest) = decl.name.strip_prefix(META_PREFIX) {
                    let msg = match &decl.value.kind {
                        ExprKind::Str(msg) => msg.clone(),
                        _ => String::new(),
                    };
                    for kind in [
                        "deprecated",
                        "must_use",
                        "allow_deprecated",
                        "override",
                        "final",
                        "vis",
                    ] {
                        if let Some(key) = rest.strip_prefix(&format!("{kind}$")) {
                            meta_records.push((kind, key.to_string(), msg.clone(), decl.span));
                            break;
                        }
                    }
                }
            }
        }
        // Top-level namespace: one name, one declaration, across all
        // kinds (a const and a function with the same name, a struct
        // and a trait, ... are all duplicates), and builtin/reserved
        // names cannot be redefined.
        // Overloaded free functions share one name; assign
        // each declaration its mangled key up front.
        {
            // Closure23r2: pinned declarations
            // (`pick$pin$a`) group under their base name
            // for the plain overload set; their own key
            // is the pinned name itself (a qualified
            // reference resolves it alone), unless one
            // file declares several overloads under the
            // pinned name, which keep `$ovN` keys and
            // also form the pinned name's own set.
            let mut counts: HashMap<String, usize> = HashMap::new();
            let mut exact_counts: HashMap<String, usize> = HashMap::new();
            for item in &prog.items {
                if let Item::Fn(f) = item {
                    *counts.entry(fn_base_name(&f.name).to_string()).or_default() += 1;
                    *exact_counts.entry(f.name.clone()).or_default() += 1;
                }
            }
            let mut indices: HashMap<String, usize> = HashMap::new();
            let mut base_indices: HashMap<String, usize> = HashMap::new();
            for item in &prog.items {
                if let Item::Fn(f) = item {
                    let base = fn_base_name(&f.name).to_string();
                    let base_idx = base_indices.entry(base.clone()).or_default();
                    *base_idx += 1;
                    let base_idx = *base_idx;
                    if counts.get(&base).copied().unwrap_or(0) > 1 {
                        let idx = indices.entry(f.name.clone()).or_default();
                        *idx += 1;
                        let key = if !f.type_params.is_empty() {
                            f.name.clone()
                        } else if exact_counts.get(&f.name).copied().unwrap_or(0) > 1 {
                            format!("{}$ov{}", f.name, idx)
                        } else if base != f.name {
                            f.name.clone()
                        } else {
                            // Plain-name overloads keep
                            // their historical `$ovN`
                            // numbering across the set.
                            format!("{}$ov{}", f.name, base_idx)
                        };
                        self.overload_decl_keys
                            .insert((f.span.line, f.span.col, f.name.clone()), key.clone());
                        self.overloads
                            .entry(base.clone())
                            .or_default()
                            .push(key.clone());
                        if base != f.name && exact_counts.get(&f.name).copied().unwrap_or(0) > 1 {
                            self.overloads.entry(f.name.clone()).or_default().push(key);
                        }
                    }
                }
            }
            for item in &prog.items {
                if let Item::Fn(f) = item {
                    let key = self
                        .overload_decl_keys
                        .get(&(f.span.line, f.span.col, f.name.clone()))
                        .cloned()
                        .unwrap_or_else(|| f.name.clone());
                    self.fn_decl_by_key.insert(key, f.clone());
                }
            }
        }
        // Overloaded inherent methods share one name per
        // owner; assign each declaration its mangled key up
        // front, exactly like overloaded free functions.
        // Class-body methods (extended classes included) and
        // inherent `impl` methods form one overload set per
        // owner. Trait impls are excluded: a trait method has
        // one signature, so a second declaration there stays
        // a duplicate error. Synthetic `$...` helpers and
        // properties are never overloaded.
        {
            // (owner, declaration) for every inherent method.
            let mut decls: Vec<(String, &FnDecl)> = Vec::new();
            for item in &prog.items {
                match item {
                    Item::Impl(im) if im.trait_name.is_none() => {
                        for m in &im.methods {
                            if !m.name.starts_with('$') {
                                decls.push((im.type_name.clone(), m));
                            }
                        }
                    }
                    Item::Class(c) => {
                        for m in &c.methods {
                            if !m.decl.name.starts_with('$') {
                                decls.push((c.name.clone(), &m.decl));
                            }
                        }
                    }
                    _ => {}
                }
            }
            let mut counts: HashMap<(String, String), usize> = HashMap::new();
            for (owner, m) in &decls {
                *counts.entry((owner.clone(), m.name.clone())).or_default() += 1;
            }
            let mut indices: HashMap<(String, String), usize> = HashMap::new();
            for (owner, m) in &decls {
                let has_self = m
                    .params
                    .first()
                    .map(|(n, _, _)| n == "self")
                    .unwrap_or(false);
                let pair = (owner.clone(), m.name.clone());
                if counts.get(&pair).copied().unwrap_or(0) > 1 {
                    let idx = indices.entry(pair.clone()).or_default();
                    *idx += 1;
                    let key = if m.type_params.is_empty() {
                        format!("{}${}$ov{}", owner, m.name, idx)
                    } else {
                        format!("{}${}", owner, m.name)
                    };
                    self.method_overload_decl_keys.insert(
                        (owner.clone(), m.name.clone(), m.span.line, m.span.col),
                        key.clone(),
                    );
                    self.method_key_has_self.insert(key.clone(), has_self);
                    self.method_overloads.entry(pair).or_default().push(key);
                } else {
                    self.method_key_has_self
                        .insert(format!("{}${}", owner, m.name), has_self);
                }
            }
        }
        // Closure24: expand scope-set plain references
        // to exactly their file-visible provider
        // declarations. The set is the overload set
        // for that reference; declarations outside it
        // (another file's same-named functions) never
        // take part, however well they match.
        {
            let mut scope_names: Vec<String> = Vec::new();
            for item in &prog.items {
                collect_scope_names_item(item, &mut scope_names);
            }
            for scope_name in scope_names {
                let Some(targets) = scope_set_targets(&scope_name) else {
                    continue;
                };
                let mut keys: Vec<String> = Vec::new();
                for target in &targets {
                    for (key, decl) in &self.fn_decl_by_key {
                        if &decl.name == target && !keys.contains(key) {
                            keys.push(key.clone());
                        }
                    }
                }
                // Deterministic order: provider order,
                // then declaration order within a
                // provider (fn_decl_by_key is a map, so
                // sort each provider's keys by span).
                let mut ordered: Vec<String> = Vec::new();
                for target in &targets {
                    let mut provider_keys: Vec<String> = keys
                        .iter()
                        .filter(|key| {
                            self.fn_decl_by_key
                                .get(*key)
                                .is_some_and(|decl| &decl.name == target)
                        })
                        .cloned()
                        .collect();
                    provider_keys.sort_by_key(|key| {
                        self.fn_decl_by_key
                            .get(key)
                            .map(|decl| (decl.span.line, decl.span.col))
                            .unwrap_or((0, 0))
                    });
                    ordered.extend(provider_keys);
                }
                if !ordered.is_empty() {
                    self.overloads.insert(scope_name, ordered);
                }
            }
        }
        // Closure24: associate each annotation record
        // with its exact declaration. The record's
        // span is the annotation itself, immediately
        // before the declaration in the same file
        // (span lines are offset per file by
        // 1_000_000), so the nearest following
        // declaration with a matching name form is
        // the annotated one — including one overload
        // among same-file siblings, whose key
        // (`pick$ovN`, `S$get$ovN`) the record then
        // carries. Records with no function/method
        // candidate (types, fields, variants, consts)
        // keep their written key.
        {
            // (span, exact key, matching name forms)
            let mut candidates: Vec<(Span, String, Vec<String>)> = Vec::new();
            for item in &prog.items {
                match item {
                    Item::Fn(f) => {
                        let key = self
                            .overload_decl_keys
                            .get(&(f.span.line, f.span.col, f.name.clone()))
                            .cloned()
                            .unwrap_or_else(|| f.name.clone());
                        candidates.push((
                            f.span,
                            key,
                            vec![
                                f.name.clone(),
                                fn_base_name(&f.name).to_string(),
                                fn_display_name(&f.name).to_string(),
                            ],
                        ));
                    }
                    Item::Impl(im) => {
                        for m in &im.methods {
                            let key = self.method_decl_key(&im.type_name, m);
                            candidates.push((
                                m.span,
                                key,
                                vec![
                                    format!("{}${}", im.type_name, m.name),
                                    format!("{}${}", fn_display_name(&im.type_name), m.name),
                                ],
                            ));
                        }
                    }
                    Item::Class(c) => {
                        for m in &c.methods {
                            let key = self.method_decl_key(&c.name, &m.decl);
                            candidates.push((
                                m.decl.span,
                                key,
                                vec![
                                    format!("{}${}", c.name, m.decl.name),
                                    format!("{}${}", fn_display_name(&c.name), m.decl.name),
                                ],
                            ));
                        }
                    }
                    Item::Trait(t) => {
                        for m in &t.methods {
                            candidates.push((
                                m.span,
                                format!("{}${}", t.name, m.name),
                                vec![format!("{}${}", t.name, m.name)],
                            ));
                        }
                    }
                    Item::Actor(a) => {
                        for m in &a.methods {
                            candidates.push((
                                m.span,
                                format!("{}${}", a.name, m.name),
                                vec![format!("{}${}", a.name, m.name)],
                            ));
                        }
                    }
                    _ => {}
                }
            }
            for (kind, key, msg, span) in meta_records {
                let exact = if key.contains("$type")
                    || key.contains("$field$")
                    || key.contains("$variant$")
                {
                    key.clone()
                } else {
                    candidates
                        .iter()
                        .filter(|(decl_span, _, forms)| {
                            decl_span.line / 1_000_000 == span.line / 1_000_000
                                && (decl_span.line, decl_span.col) >= (span.line, span.col)
                                && forms.iter().any(|form| form == &key)
                        })
                        .min_by_key(|(decl_span, _, _)| (decl_span.line, decl_span.col))
                        .map(|(_, exact, _)| exact.clone())
                        .unwrap_or_else(|| key.clone())
                };
                match kind {
                    "deprecated" => {
                        self.deprecated.insert(exact, msg);
                    }
                    "must_use" => {
                        self.must_use.insert(exact);
                    }
                    "allow_deprecated" => {
                        self.allow_deprecated.insert(exact);
                    }
                    "override" => {
                        self.override_marks.insert(exact);
                    }
                    "final" => {
                        self.final_marks.insert(exact);
                    }
                    "vis" => {
                        let vis = match msg.as_str() {
                            "protected" => Visibility::Protected,
                            "private" => Visibility::Private,
                            _ => Visibility::Public,
                        };
                        self.vis_marks.insert(exact, vis);
                    }
                    _ => {}
                }
            }
        }
        let mut declared: HashMap<String, &'static str> = HashMap::new();
        for item in &prog.items {
            if let Item::Const(decl) = item {
                if decl.name.starts_with(META_PREFIX)
                    || decl.name.starts_with("$class$")
                    || decl.name.starts_with("$static$")
                {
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
            // Closure23r2: a pinned function declaration
            // occupies its base name in the top-level
            // namespace.
            let name = fn_base_name(name);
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
                if !(*prev == "function" && kind == "function") {
                    self.err(
                        span,
                        "E101",
                        format!("duplicate definition of `{name}` (already defined as a {prev})"),
                    );
                }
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
                Item::Trait(t) if !t.type_params.is_empty() => {
                    self.trait_templates
                        .entry(t.name.clone())
                        .or_insert_with(|| t.clone());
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
                Item::Class(c) if !c.type_params.is_empty() => {
                    // Generic class template: instances are
                    // created on use by `instantiate_named`.
                    self.class_templates
                        .entry(c.name.clone())
                        .or_insert_with(|| c.clone());
                }
                Item::Impl(im) => {
                    self.impl_decls.push(im.clone());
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
                                template: None,
                                type_args: Vec::new(),
                                derives: c.derives.clone(),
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
                                template: None,
                                type_args: Vec::new(),
                                derives: Vec::new(),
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

        // Generic class templates first: a signature elsewhere
        // may instantiate one (`fn f(b: Box<Int>)`) before the
        // class declaration is reached in item order.
        for item in &prog.items {
            if let Item::Class(c) = item {
                if !c.type_params.is_empty() {
                    self.check_class_decl(c);
                }
            }
        }
        // Closure29-d: pre-register every trait impl's
        // associated-type assignments (diagnostics
        // suppressed; `check_impl_decl` re-resolves and
        // reports) so `Self::Item` resolves regardless
        // of impl order — `impl B for S` may precede
        // `impl A for S` when `B: A`.
        {
            let before = self.errors.len();
            for item in &prog.items {
                if let Item::Impl(im) = item {
                    if let Some(trait_name) = &im.trait_name {
                        self.ensure_trait(trait_name);
                        if let Some(tdecl) = self.traits.get(trait_name).cloned() {
                            for (aname, aty, _) in &im.assoc_types {
                                if tdecl.assoc_types.iter().any(|(n, _, _)| n == aname) {
                                    self.current_impl = Some(im.type_name.clone());
                                    self.current_type_params = self.impl_type_params_for(im);
                                    let ty = self.resolve_type(aty);
                                    self.current_type_params = Vec::new();
                                    self.current_impl = None;
                                    self.assoc_impls
                                        .entry((
                                            trait_name.clone(),
                                            im.type_name.clone(),
                                            aname.clone(),
                                        ))
                                        .or_insert(ty);
                                }
                            }
                            for (aname, default, _) in &tdecl.assoc_types {
                                if let Some(dty) = default {
                                    let key =
                                        (trait_name.clone(), im.type_name.clone(), aname.clone());
                                    if !self.assoc_impls.contains_key(&key) {
                                        self.current_impl = Some(im.type_name.clone());
                                        self.current_type_params = self.impl_type_params_for(im);
                                        let ty = self.resolve_type(dty);
                                        self.current_type_params = Vec::new();
                                        self.current_impl = None;
                                        self.assoc_impls.insert(key, ty);
                                    }
                                }
                            }
                        }
                    }
                }
            }
            self.errors.truncate(before);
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
                        if self.generic_fns.contains_key(&f.name) {
                            self.err(
                                f.span,
                                "E101",
                                format!(
                                    "duplicate generic function `{}`; only one generic overload is supported",
                                    f.name
                                ),
                            );
                        }
                        self.generic_fns
                            .entry(f.name.clone())
                            .or_insert_with(|| f.clone());
                    }
                    let key = self
                        .overload_decl_keys
                        .get(&(f.span.line, f.span.col, f.name.clone()))
                        .cloned()
                        .unwrap_or_else(|| f.name.clone());
                    // Two overloads with identical parameter
                    // types are a duplicate, whatever the
                    // return type (calls could not choose).
                    if self.overloads.contains_key(fn_base_name(&f.name))
                        && f.type_params.is_empty()
                    {
                        for other in self.overloads[fn_base_name(&f.name)].clone() {
                            if other == key {
                                continue;
                            }
                            if let Some(sig) = self.fns.get(&other) {
                                if sig.params == params
                                    && !sig.params.iter().any(type_contains_param)
                                {
                                    self.err(
                                        f.span,
                                        "E101",
                                        format!(
                                            "duplicate overload of `{}` with the same parameter types ({}); overloads must differ in parameter types",
                                            fn_display_name(&f.name),
                                            params
                                                .iter()
                                                .map(|t| t.display())
                                                .collect::<Vec<_>>()
                                                .join(", ")
                                        ),
                                    );
                                }
                            }
                        }
                    }
                    self.fns.entry(key).or_insert(FnSig {
                        params,
                        ret,
                        is_async: f.is_async,
                    });
                }
                Item::Trait(t) => self.validate_trait(t),
                Item::Const(c) => {
                    let ty = self.resolve_type(&c.ty);
                    self.check_type_refs(c.span, &ty, false, "a const type");
                    if let Some(rest) = c.name.strip_prefix("$static$") {
                        if let Some((owner, field)) = rest.split_once('$') {
                            if self
                                .static_fields
                                .iter()
                                .any(|(o, f, _, _)| o == owner && f == field)
                            {
                                self.err(
                                    c.span,
                                    "E101",
                                    format!("duplicate static field `{owner}::{field}`"),
                                );
                            } else {
                                self.static_fields.push((
                                    owner.to_string(),
                                    field.to_string(),
                                    ty,
                                    c.value.clone(),
                                ));
                            }
                        }
                    } else {
                        self.consts.entry(c.name.clone()).or_insert(ty);
                    }
                }
                Item::Import(_, _, _, _) | Item::TypeAlias(_) => {}
                Item::Impl(im) => self.check_impl_decl(im),
                Item::Class(c) => {
                    if c.type_params.is_empty() {
                        self.check_class_decl(c);
                    }
                }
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
        let main_sig = main_decl.and_then(|decl| {
            let key = self
                .overload_decl_keys
                .get(&(decl.span.line, decl.span.col, decl.name.clone()))
                .cloned()
                .unwrap_or_else(|| "main".to_string());
            self.fns.get(&key)
        });
        match (main_decl, main_sig) {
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
                    let key = self
                        .overload_decl_keys
                        .get(&(f.span.line, f.span.col, f.name.clone()))
                        .cloned()
                        .unwrap_or_else(|| f.name.clone());
                    self.check_fn_as(f, &key);
                    self.current_type_params = Vec::new();
                }
                Item::Impl(im) => {
                    for m in &im.methods {
                        self.current_impl = Some(im.type_name.clone());
                        self.current_type_params = self.impl_type_params_for(im);
                        self.current_type_params.extend(m.type_params.clone());
                        let key = self.method_decl_key(&im.type_name, m);
                        self.check_fn_as(m, &key);
                        self.current_type_params = Vec::new();
                        self.current_impl = None;
                    }
                }
                Item::Class(c) => {
                    self.current_type_params = c.type_params.clone();
                    // Field defaults are checked in the declaring
                    // class's context (they may use its private
                    // associated functions), with no `self`.
                    for field in &c.fields {
                        if let Some(default) = &field.default {
                            let owner_name = if c.type_params.is_empty() {
                                c.name.clone()
                            } else {
                                let args: Vec<Type> = c
                                    .type_params
                                    .iter()
                                    .map(|(n, _)| Type::Param(n.clone()))
                                    .collect();
                                match self.instantiate_named(&c.name, &args, c.span) {
                                    Type::Named(n) => n,
                                    _ => c.name.clone(),
                                }
                            };
                            let fty = self
                                .classes
                                .get(&owner_name)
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
                        let saved = std::mem::replace(
                            &mut self.current_type_params,
                            c.type_params
                                .iter()
                                .cloned()
                                .chain(m.decl.type_params.clone())
                                .collect(),
                        );
                        let key = self.method_decl_key(&c.name, &m.decl);
                        self.check_fn_as(&m.decl, &key);
                        self.current_type_params = saved;
                        self.current_impl = None;
                    }
                    self.current_type_params = Vec::new();
                }
                Item::Const(c) => {
                    // A static initializer is ordinary code
                    // run once before `main`, not a const
                    // expression.
                    if !c.name.starts_with("$static$") {
                        self.check_const_form(&c.value);
                    }
                    self.scopes.push(HashMap::new());
                    self.ret_ty = Type::Unit;
                    let expected = if c.name.starts_with("$static$") {
                        self.static_fields
                            .iter()
                            .find(|(o, f, _, _)| c.name == format!("$static${o}${f}"))
                            .map(|(_, _, ty, _)| ty.clone())
                            .unwrap_or(Type::Error)
                    } else {
                        self.consts.get(&c.name).cloned().unwrap_or(Type::Error)
                    };
                    let got = self.check_expr(&c.value, Some(&expected));
                    self.expect_type(c.value.span, &expected, &got, "const initializer");
                    self.scopes.pop();
                }
                _ => {}
            }
        }
        // `pure` / `tailrec` enforcement.
        {
            let mut pure_keys: HashSet<String> = HashSet::new();
            for item in &prog.items {
                match item {
                    // Closure24: purity is exact per
                    // declaration. No base-name or
                    // `Owner$method` key is inserted: one
                    // pure overload must not make its
                    // impure sibling callable from a pure
                    // function. Call sites resolve to
                    // their selected key below.
                    Item::Fn(f) if f.is_pure => {
                        pure_keys.insert(
                            self.overload_decl_keys
                                .get(&(f.span.line, f.span.col, f.name.clone()))
                                .cloned()
                                .unwrap_or_else(|| f.name.clone()),
                        );
                    }
                    Item::Impl(im) => {
                        for m in &im.methods {
                            if m.is_pure {
                                pure_keys.insert(self.method_decl_key(&im.type_name, m));
                            }
                        }
                    }
                    Item::Class(c) => {
                        for m in &c.methods {
                            if m.decl.is_pure {
                                pure_keys.insert(self.method_decl_key(&c.name, &m.decl));
                            }
                        }
                    }
                    // Closure28-c: a `pure fn` trait
                    // method keys dyn/bound dispatch
                    // (`Trait$method`, the key those
                    // call sites record), so a pure
                    // function may call through it; the
                    // implementation is required pure
                    // at the impl check.
                    Item::Trait(t) => {
                        for m in &t.methods {
                            if m.is_pure {
                                pure_keys.insert(format!("{}${}", t.name, m.name));
                            }
                        }
                    }
                    _ => {}
                }
            }
            // Closure28-c: judge recorded pure-closure
            // arguments: a pure function by name, a
            // pure-typed local, or a lambda whose body
            // is pure. Anything else is refused where
            // a `pure fn(...)` value is required.
            {
                let pending = std::mem::take(&mut self.pending_pure_args);
                for (arg, pure_var) in pending {
                    let ok = pure_var
                        || match &arg.kind {
                            ExprKind::Name(name) => {
                                pure_keys.contains(name)
                                    || self
                                        .generic_key_for(name)
                                        .is_some_and(|key| pure_keys.contains(&key))
                                    || self
                                        .overload_call_keys
                                        .get(&(arg.span.line, arg.span.col))
                                        .is_some_and(|key| pure_keys.contains(key))
                            }
                            ExprKind::Lambda { body, .. } => {
                                let before = self.errors.len();
                                self.check_pure_expr(body, "closure", &pure_keys);
                                let clean = self.errors.len() == before;
                                self.errors.truncate(before);
                                clean
                            }
                            _ => false,
                        };
                    if !ok {
                        self.err(
                            arg.span,
                            "E102",
                            "this value is not known to be pure; a `pure fn(...)` parameter takes a `pure fn`, a pure-typed closure, or a lambda with a pure body",
                        );
                    }
                }
            }
            let validate = |checker: &mut Self, decl: &FnDecl| {
                if decl.is_pure {
                    for (pname, pty, pspan) in &decl.params {
                        if matches!(pty, TypeExpr::Ref(true, _, _)) {
                            checker.err(
                                *pspan,
                                "E102",
                                format!(
                                    "`pure fn {}` cannot take `&mut` parameter `{pname}`; purity means no observable mutation",
                                    decl.name
                                ),
                            );
                        }
                    }
                    checker.pure_closure_params = decl
                        .params
                        .iter()
                        .filter(|(_, ty, _)| Self::is_pure_fn_type(ty))
                        .map(|(name, _, _)| name.clone())
                        .collect();
                    checker.check_pure_block(&decl.body, &fn_display_name(&decl.name), &pure_keys);
                    checker.pure_closure_params.clear();
                }
                if decl.is_tailrec {
                    checker.check_tailrec_block(&decl.body, &fn_display_name(&decl.name), true);
                }
            };
            for item in &prog.items {
                match item {
                    Item::Fn(f) => validate(self, f),
                    Item::Impl(im) => {
                        for m in &im.methods {
                            validate(self, m);
                        }
                    }
                    Item::Class(c) => {
                        for m in &c.methods {
                            validate(self, &m.decl);
                        }
                    }
                    _ => {}
                }
            }
        }
        // Synthesized `@derive` bodies are checked like
        // written methods, per concrete instance: deriving
        // is conditional on the type arguments supporting
        // it (`Pair<Int>` clones because `Int` does), the
        // way derive adds bounds in other languages. The
        // parameter instance is not checked (a single
        // `T: Trait` bound cannot name Clone+Eq+Debug).
        let synthesized = self.synthesized_methods.clone();
        for (owner, decl) in &synthesized {
            // Class derives, generic struct/enum derives and
            // `$deep_clone` helpers all check the same way:
            // `Self` is the concrete owner, template type
            // parameters are in scope for the class form.
            let (impl_owner, type_params, is_param_instance) =
                if let Some(info) = self.classes.get(owner).cloned() {
                    let params = match &info.template {
                        Some(tpl) => self
                            .class_templates
                            .get(tpl)
                            .map(|t| t.type_params.clone())
                            .unwrap_or_default(),
                        None => Vec::new(),
                    };
                    (
                        info.template.clone().unwrap_or_else(|| owner.clone()),
                        params,
                        info.type_args.iter().any(type_contains_param),
                    )
                } else {
                    let param_instance = generic_instance(owner)
                        .map(|(_, args)| args.iter().any(type_contains_param))
                        .unwrap_or(false);
                    (owner.clone(), Vec::new(), param_instance)
                };
            if is_param_instance {
                continue;
            }
            let before = self.errors.len();
            self.current_impl = Some(impl_owner);
            self.current_type_params = type_params;
            self.check_fn_as(decl, &format!("{owner}${}", decl.name));
            self.current_type_params = Vec::new();
            self.current_impl = None;
            for diag in &mut self.errors[before..] {
                diag.message = format!(
                    "in synthesized `@derive` method `{}::{}`: {}",
                    Type::Named(owner.clone()).display(),
                    decl.name,
                    diag.message
                );
            }
        }
        // Closure29-d: supertrait obligations, checked
        // after every impl is registered so impl order
        // in the source does not matter. Implementing
        // `B` requires implementing each supertrait,
        // and an associated-type constraint
        // (`trait B: Iter<Item = Int>`) must match the
        // supertrait impl's assignment.
        {
            let impls = self.impl_decls.clone();
            for im in &impls {
                let Some(trait_name) = &im.trait_name else {
                    continue;
                };
                if !self.traits.contains_key(trait_name) {
                    continue;
                }
                for sup in self.trait_closure(trait_name).into_iter().skip(1) {
                    let satisfied = self.class_satisfies_trait(&im.type_name, &sup)
                        || self
                            .trait_impls
                            .contains(&(sup.clone(), im.type_name.clone()));
                    if !satisfied {
                        self.err(
                            im.span,
                            "E102",
                            format!(
                                "`impl {trait_name} for {}` requires `impl {sup} for {}`: `{sup}` is a supertrait of `{trait_name}`",
                                im.type_name, im.type_name
                            ),
                        );
                    }
                }
                if let Some(tdecl) = self.traits.get(trait_name).cloned() {
                    for s in &tdecl.supertraits {
                        for (aname, aty, aspan) in &s.assoc {
                            self.current_impl = Some(im.type_name.clone());
                            self.current_type_params = self.impl_type_params_for(im);
                            let want = self.resolve_type(aty);
                            self.current_type_params = Vec::new();
                            self.current_impl = None;
                            if type_contains_param(&want) {
                                continue;
                            }
                            let got = self.assoc_type_of(&Type::Named(im.type_name.clone()), aname);
                            if let Some(got) = got {
                                if got != want {
                                    self.err(
                                        *aspan,
                                        "E102",
                                        format!(
                                            "associated type `{aname}` of `{}` is {}, but supertrait constraint of `{trait_name}` requires {}",
                                            im.type_name,
                                            got.display(),
                                            want.display()
                                        ),
                                    );
                                }
                            }
                        }
                    }
                }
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

    /// The trait names in a (possibly multiple) bound:
    /// `A + B` is stored joined with `+`, and a part's
    /// associated-type bindings (`Iter<Item = Int>`,
    /// closure30-a) are stripped.
    pub fn bound_traits(bound: &str) -> Vec<&str> {
        bound
            .split('+')
            .filter(|b| !b.is_empty())
            .map(bound_part_trait)
            .collect()
    }

    /// The parts of a (possibly multiple) bound, each
    /// with its associated-type bindings:
    /// `Iter<Item = Int> + Named` ->
    /// `[("Iter", [("Item", Int)]), ("Named", [])]`.
    pub fn bound_parts(bound: &str) -> Vec<(&str, Vec<(String, TypeExpr)>)> {
        bound
            .split('+')
            .filter(|b| !b.is_empty())
            .map(|part| (bound_part_trait(part), bound_assoc_bindings(part)))
            .collect()
    }

    /// Encoded identity of a supertrait use, matching
    /// the parser's trait-use encoding (`Conv<Int>` ->
    /// `Conv$Int`).
    pub fn supertrait_encoded(s: &Supertrait) -> String {
        fn enc(t: &TypeExpr) -> String {
            match t {
                TypeExpr::Named(name, _) => name.clone(),
                TypeExpr::Generic(name, args, _) => {
                    let mut out = name.clone();
                    for a in args {
                        out.push('$');
                        out.push_str(&enc(a));
                    }
                    out
                }
                TypeExpr::List(inner, _) => format!("List${}", enc(inner)),
                TypeExpr::Option(inner, _) => format!("Option${}", enc(inner)),
                TypeExpr::Ref(_, inner, _) => format!("Ref${}", enc(inner)),
                TypeExpr::Tuple(items, _) => {
                    let mut out = "Tuple".to_string();
                    for i in items {
                        out.push('$');
                        out.push_str(&enc(i));
                    }
                    out
                }
                other => format!("{other:?}"),
            }
        }
        let mut out = s.name.clone();
        for a in &s.args {
            out.push('$');
            out.push_str(&enc(a));
        }
        out
    }

    /// Closure29-d: `trait_name` plus every supertrait
    /// reachable from it, in declaration order (the
    /// trait itself first), deduplicated. A diamond
    /// (`D: B + C`, both `: A`) lists `A` once. Cycles
    /// are rejected at declaration; the visited set
    /// keeps this total regardless.
    pub fn trait_closure(&self, trait_name: &str) -> Vec<String> {
        let mut out: Vec<String> = Vec::new();
        let mut stack = vec![trait_name.to_string()];
        while let Some(name) = stack.pop() {
            if out.contains(&name) {
                continue;
            }
            out.push(name.clone());
            if let Some(tdecl) = self.traits.get(&name) {
                // Push reversed so declaration order pops
                // first (depth-first, own supertraits
                // before their supertraits' siblings is
                // not required; order only fixes the
                // vtable layout, which both sides share).
                for s in tdecl.supertraits.iter().rev() {
                    stack.push(Self::supertrait_encoded(s));
                }
            }
        }
        out
    }

    /// Every method visible through `trait_name`: its
    /// own methods, then supertraits' (deduplicated by
    /// name), each with the trait that declares it.
    pub fn trait_all_methods(&self, trait_name: &str) -> Vec<(String, TraitMethod)> {
        let mut out: Vec<(String, TraitMethod)> = Vec::new();
        for owner in self.trait_closure(trait_name) {
            if let Some(tdecl) = self.traits.get(&owner) {
                for m in &tdecl.methods {
                    if !out.iter().any(|(_, om)| om.name == m.name) {
                        out.push((owner.clone(), m.clone()));
                    }
                }
            }
        }
        out
    }

    /// The trait in `trait_name`'s closure declaring
    /// `method`, with the method declaration.
    pub fn trait_method_owner(
        &self,
        trait_name: &str,
        method: &str,
    ) -> Option<(String, TraitDecl, TraitMethod)> {
        for owner in self.trait_closure(trait_name) {
            let tdecl = self.traits.get(&owner)?;
            if let Some(m) = tdecl.methods.iter().find(|m| m.name == method) {
                return Some((owner, tdecl.clone(), m.clone()));
            }
        }
        None
    }

    /// Every associated type visible through
    /// `trait_name`: (declaring trait, name, default),
    /// deduplicated by name.
    pub fn trait_all_assoc(&self, trait_name: &str) -> Vec<(String, String, Option<TypeExpr>)> {
        let mut out: Vec<(String, String, Option<TypeExpr>)> = Vec::new();
        for owner in self.trait_closure(trait_name) {
            if let Some(tdecl) = self.traits.get(&owner) {
                for (aname, default, _) in &tdecl.assoc_types {
                    if !out.iter().any(|(_, n, _)| n == aname) {
                        out.push((owner.clone(), aname.clone(), default.clone()));
                    }
                }
            }
        }
        out
    }

    /// A supertrait associated-type constraint visible
    /// through `trait_name` (`trait B: Iter<Item =
    /// Int>` constrains `Item` for every `B`), resolved
    /// to a concrete type when it mentions no
    /// parameters.
    pub fn supertrait_assoc_constraint(&self, trait_name: &str, assoc: &str) -> Option<Type> {
        for owner in self.trait_closure(trait_name) {
            let Some(tdecl) = self.traits.get(&owner) else {
                continue;
            };
            for s in &tdecl.supertraits {
                for (aname, aty, _) in &s.assoc {
                    if aname == assoc {
                        let ty = self.resolve_type_clone_params(aty, &[])?;
                        if !type_contains_param(&ty) {
                            return Some(ty);
                        }
                    }
                }
            }
        }
        None
    }

    /// The concrete type of associated type `assoc` as
    /// seen through `dyn trait_name` with the given
    /// bindings: an explicit binding wins, then a
    /// supertrait constraint, then the trait default.
    /// None when none of those fixes it (the method is
    /// then not dispatchable through the trait object).
    pub fn dyn_assoc_type(
        &self,
        trait_name: &str,
        binds: &[(String, Type)],
        assoc: &str,
    ) -> Option<Type> {
        if let Some((_, ty)) = binds.iter().find(|(n, _)| n == assoc) {
            return Some(ty.clone());
        }
        if let Some(ty) = self.supertrait_assoc_constraint(trait_name, assoc) {
            return Some(ty);
        }
        for (owner, aname, _) in self.trait_all_assoc(trait_name) {
            if aname == assoc {
                return self.dyn_assoc_default(&owner, assoc);
            }
        }
        None
    }

    /// Closure30-a: the type a bound fixes associated
    /// type `assoc` to, if any: an explicit binding
    /// (`T: Iter<Item = Int>`) wins, then a supertrait
    /// constraint visible through a bound trait
    /// (`T: B`, `trait B: Iter<Item = Int>`). The
    /// binding type resolves in the current type
    /// parameters, so `Item = U` fixes it to the
    /// parameter `U`.
    pub fn bound_assoc_constraint(&self, bound: &str, assoc: &str) -> Option<Type> {
        for (_, binds) in Self::bound_parts(bound) {
            for (aname, aty) in &binds {
                if aname == assoc {
                    if let Some(ty) = self.resolve_type_clone_params(aty, &[]) {
                        return Some(ty);
                    }
                }
            }
        }
        Self::bound_traits(bound)
            .into_iter()
            .find_map(|one| self.supertrait_assoc_constraint(one, assoc))
    }

    /// Closure30-a: fill `subst` with the associated
    /// types a bound fixes (`Self::Item` and
    /// `T::Item` -> the bound type), so a bound
    /// method signature mentioning `Self::Item` is
    /// seen at the fixed type.
    fn bound_assoc_subst(
        &self,
        bound: &str,
        pname: &str,
        trait_name: &str,
        subst: &mut HashMap<String, Type>,
    ) {
        for (_, aname, _) in self.trait_all_assoc(trait_name) {
            if let Some(ty) = self.bound_assoc_constraint(bound, &aname) {
                subst.insert(format!("Self::{aname}"), ty.clone());
                subst.insert(format!("{pname}::{aname}"), ty);
            }
        }
    }

    /// Closure30-a: validate one bound at its
    /// declaration: every trait is known, every
    /// associated-type binding names an associated
    /// type of that trait (inherited ones included),
    /// no binding is duplicated or conflicting, and
    /// the binding type resolves. `params` are the
    /// type parameters in scope for the binding type
    /// (`Item = U`). Unknown/duplicate bindings are
    /// E101, like `dyn` bindings.
    fn validate_bound(
        &mut self,
        span: Span,
        pname: &str,
        bound: &str,
        params: &[(String, Option<String>)],
    ) {
        // Associated types fixed so far across the
        // whole bound (`T: A<Item = Int> + B<Item =
        // String>` conflicts; repeating the identical
        // fixing, e.g. inline plus `where`, is fine).
        let mut fixed: Vec<(String, Type)> = Vec::new();
        for (trait_name, binds) in Self::bound_parts(bound) {
            if !self.ensure_trait(trait_name) {
                self.err(
                    span,
                    "E101",
                    format!("unknown trait `{trait_name}` in bound on `{pname}`"),
                );
                continue;
            }
            let mut seen: HashSet<&str> = HashSet::new();
            for (aname, aty) in &binds {
                if !seen.insert(aname.as_str()) {
                    self.err(
                        span,
                        "E101",
                        format!(
                            "duplicate associated-type binding `{aname}` in bound `{pname}: {}`",
                            display_bound(bound)
                        ),
                    );
                    continue;
                }
                if !self
                    .trait_all_assoc(trait_name)
                    .iter()
                    .any(|(_, n, _)| n == aname)
                {
                    self.err(
                        span,
                        "E101",
                        format!(
                            "trait `{trait_name}` has no associated type `{aname}` to bind in bound on `{pname}`"
                        ),
                    );
                    continue;
                }
                let saved = std::mem::replace(&mut self.current_type_params, params.to_vec());
                let want = self.resolve_type(aty);
                self.current_type_params = saved;
                if want == Type::Error {
                    continue;
                }
                if let Some(super_ty) = self.supertrait_assoc_constraint(trait_name, aname) {
                    if !type_contains_param(&want) && want != super_ty {
                        self.err(
                            span,
                            "E101",
                            format!(
                                "associated-type binding `{aname} = {}` in bound on `{pname}` conflicts with the supertrait constraint of `{trait_name}`, which fixes `{aname}` to {}",
                                want.display(),
                                super_ty.display()
                            ),
                        );
                        continue;
                    }
                }
                match fixed.iter().find(|(n, _)| n == aname) {
                    Some((_, prev)) if *prev != want => {
                        self.err(
                            span,
                            "E101",
                            format!(
                                "conflicting associated-type bindings for `{aname}` in bound `{pname}: {}`: {} and {}",
                                display_bound(bound),
                                prev.display(),
                                want.display()
                            ),
                        );
                    }
                    Some(_) => {}
                    None => fixed.push((aname.clone(), want)),
                }
            }
        }
    }

    /// Find a method visible through a (possibly
    /// multiple) bound, searching supertraits too:
    /// (declaring trait, its declaration, the method).
    pub fn bound_method(
        &self,
        bound: &str,
        method: &str,
    ) -> Option<(String, TraitDecl, TraitMethod)> {
        Self::bound_traits(bound)
            .into_iter()
            .find_map(|one| self.trait_method_owner(one, method))
    }

    fn check_type_param_bounds(&mut self, f: &FnDecl) {
        let mut seen: HashSet<&str> = HashSet::new();
        for (name, bound) in &f.type_params {
            if !seen.insert(name.as_str()) {
                self.err(f.span, "E101", format!("duplicate type parameter `{name}`"));
            }
            if let Some(bound) = bound {
                let params = f.type_params.clone();
                self.validate_bound(f.span, name, bound, &params);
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
        // `impl Clone for List` / `impl Default for
        // Box<T>` are conditional: the element/parameter
        // must itself be Clone/Default, so the impl's
        // type parameters carry that bound. A rich
        // (grouped/alias) import renames the trait
        // (`$scope$<hash>$Clone`, `alias$Clone`), so
        // recognise the base name and bind the renamed
        // trait itself.
        let bound = match im.trait_name.as_deref() {
            Some(t) if matches!(t.rsplit('$').next(), Some("Clone" | "Default")) => {
                Some(t.to_string())
            }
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
        } else if let Some(tpl) = self.class_templates.get(type_name) {
            tpl.type_params.clone()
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

    /// Instantiate a generic trait use (`Converter$Int`)
    /// into `traits` with substituted method signatures.
    /// Returns true when the (possibly encoded) trait is
    /// known afterwards.
    pub fn ensure_trait(&mut self, name: &str) -> bool {
        if self.traits.contains_key(name) {
            return true;
        }
        let Some((base, _)) = name.split_once('$') else {
            return false;
        };
        let Some(tpl) = self.trait_templates.get(base).cloned() else {
            return false;
        };
        let segments: Vec<&str> = name.split('$').collect();
        let mut pos = 1usize;
        let mut subst: HashMap<String, TypeExpr> = HashMap::new();
        for param in &tpl.type_params {
            let Some(te) = self.decode_encoded_type(&segments, &mut pos) else {
                return false;
            };
            subst.insert(param.clone(), te);
        }
        if pos != segments.len() {
            return false;
        }
        let mut decl = tpl.clone();
        decl.name = name.to_string();
        decl.type_params = Vec::new();
        for m in &mut decl.methods {
            // A generic method's own parameters shadow
            // the trait's; do not substitute those names.
            let inner: HashMap<String, TypeExpr> = subst
                .iter()
                .filter(|(n, _)| !m.type_params.iter().any(|(p, _)| p == *n))
                .map(|(n, t)| (n.clone(), t.clone()))
                .collect();
            for (_, ty, _) in &mut m.params {
                *ty = subst_type_expr(ty, &inner);
            }
            m.ret = subst_type_expr(&m.ret, &inner);
        }
        for (_, default, _) in &mut decl.assoc_types {
            if let Some(d) = default {
                *d = subst_type_expr(d, &subst);
            }
        }
        for s in &mut decl.supertraits {
            for a in &mut s.args {
                *a = subst_type_expr(a, &subst);
            }
            for (_, aty, _) in &mut s.assoc {
                *aty = subst_type_expr(aty, &subst);
            }
        }
        self.traits.insert(name.to_string(), decl);
        // Instantiate supertraits too, so closure walks
        // find them (`trait C<T>: Conv<T>` used as
        // `C<Int>` needs `Conv$Int` present).
        let supers: Vec<String> = self.traits[name]
            .supertraits
            .iter()
            .map(Self::supertrait_encoded)
            .collect();
        for sup in supers {
            self.ensure_trait(&sup);
        }
        true
    }

    fn decode_encoded_type(&self, segments: &[&str], pos: &mut usize) -> Option<TypeExpr> {
        let name = segments.get(*pos)?;
        *pos += 1;
        let span = crate::diag::Span::default();
        match *name {
            "List" => Some(TypeExpr::List(
                Box::new(self.decode_encoded_type(segments, pos)?),
                span,
            )),
            "Option" => Some(TypeExpr::Option(
                Box::new(self.decode_encoded_type(segments, pos)?),
                span,
            )),
            "Ref" => Some(TypeExpr::Ref(
                false,
                Box::new(self.decode_encoded_type(segments, pos)?),
                span,
            )),
            _ => {
                let arity = self
                    .struct_templates
                    .get(*name)
                    .map(|t| t.type_params.len())
                    .or_else(|| self.class_templates.get(*name).map(|t| t.type_params.len()))
                    .or_else(|| self.enum_templates.get(*name).map(|t| t.type_params.len()))
                    .unwrap_or(0);
                if arity == 0 {
                    Some(TypeExpr::Named(name.to_string(), span))
                } else {
                    let mut args = Vec::new();
                    for _ in 0..arity {
                        args.push(self.decode_encoded_type(segments, pos)?);
                    }
                    Some(TypeExpr::Generic(name.to_string(), args, span))
                }
            }
        }
    }

    /// Declaration of a trait by encoded name, falling
    /// back to the generic template (`Conv$T` before
    /// instantiation resolves to the `Conv` template).
    fn trait_decl_any(&self, name: &str) -> Option<TraitDecl> {
        if let Some(d) = self.traits.get(name) {
            return Some(d.clone());
        }
        let base = name.split('$').next().unwrap_or(name);
        self.trait_templates.get(base).cloned()
    }

    fn validate_trait(&mut self, t: &TraitDecl) {
        self.check_dup_names(
            t.assoc_types.iter().map(|(n, _, sp)| (n.as_str(), *sp)),
            "associated type",
        );
        self.check_dup_names(
            t.methods.iter().map(|m| (m.name.as_str(), m.span)),
            "trait method",
        );
        // Closure29-d: supertraits exist, are acyclic,
        // and their methods/associated types are
        // inherited without redeclaration (there is no
        // trait-method override; rename instead).
        {
            fn mentions_param(ty: &TypeExpr, params: &[String]) -> bool {
                match ty {
                    TypeExpr::Named(n, _) => params.contains(n),
                    TypeExpr::Option(i, _) | TypeExpr::List(i, _) | TypeExpr::Ref(_, i, _) => {
                        mentions_param(i, params)
                    }
                    TypeExpr::Result(a, b, _) => {
                        mentions_param(a, params) || mentions_param(b, params)
                    }
                    TypeExpr::Tuple(ts, _) => ts.iter().any(|x| mentions_param(x, params)),
                    TypeExpr::Generic(_, args, _) => args.iter().any(|x| mentions_param(x, params)),
                    TypeExpr::Fn(ps, r, _) => {
                        ps.iter().any(|x| mentions_param(x, params)) || mentions_param(r, params)
                    }
                }
            }
            for s in &t.supertraits {
                let encoded = Self::supertrait_encoded(s);
                let param_args = s.args.iter().any(|a| mentions_param(a, &t.type_params));
                let known = if param_args {
                    // Do not instantiate `Conv<T>` with a
                    // parameter; the template must exist
                    // with matching arity.
                    match self.trait_templates.get(&s.name) {
                        Some(tpl) => tpl.type_params.len() == s.args.len(),
                        None => self.traits.contains_key(&s.name) && s.args.is_empty(),
                    }
                } else {
                    self.ensure_trait(&encoded)
                };
                if !known {
                    self.err(
                        s.span,
                        "E101",
                        format!("unknown supertrait `{}` of trait `{}`", s.name, t.name),
                    );
                    continue;
                }
                // Associated-type constraints name an
                // associated type of the supertrait
                // (inherited ones included), once each.
                let mut seen_bind: HashSet<&str> = HashSet::new();
                for (aname, aty, aspan) in &s.assoc {
                    if !seen_bind.insert(aname.as_str()) {
                        self.err(
                            *aspan,
                            "E101",
                            format!(
                                "duplicate associated-type constraint `{aname}` on supertrait `{}`",
                                s.name
                            ),
                        );
                    }
                    let mut assoc_names: Vec<String> = Vec::new();
                    let mut stack = vec![encoded.clone()];
                    let mut visited: HashSet<String> = HashSet::new();
                    while let Some(owner) = stack.pop() {
                        if !visited.insert(owner.clone()) {
                            continue;
                        }
                        if let Some(d) = self.trait_decl_any(&owner) {
                            for (n, _, _) in &d.assoc_types {
                                assoc_names.push(n.clone());
                            }
                            for sup in &d.supertraits {
                                stack.push(Self::supertrait_encoded(sup));
                            }
                        }
                    }
                    if !assoc_names.iter().any(|n| n == aname) {
                        self.err(
                            *aspan,
                            "E101",
                            format!(
                                "supertrait `{}` has no associated type `{aname}` to constrain",
                                s.name
                            ),
                        );
                    }
                    let saved = std::mem::replace(
                        &mut self.current_type_params,
                        t.type_params.iter().map(|n| (n.clone(), None)).collect(),
                    );
                    let ty = self.resolve_type(aty);
                    self.current_type_params = saved;
                    self.check_type_refs(*aspan, &ty, false, "an associated-type constraint");
                }
            }
            // Cycle check over encoded names.
            fn visit(
                checker: &Checker,
                node: &str,
                stack: &mut Vec<String>,
                done: &mut HashSet<String>,
            ) -> bool {
                if stack.iter().any(|n| n == node) {
                    return true;
                }
                if done.contains(node) {
                    return false;
                }
                stack.push(node.to_string());
                let mut cycle = false;
                if let Some(d) = checker.trait_decl_any(node) {
                    for sup in &d.supertraits {
                        if visit(checker, &Checker::supertrait_encoded(sup), stack, done) {
                            cycle = true;
                            break;
                        }
                    }
                }
                stack.pop();
                done.insert(node.to_string());
                cycle
            }
            // The trait's own node: its template name, or
            // the instantiated name when validate runs on
            // a concrete declaration.
            if visit(self, &t.name, &mut Vec::new(), &mut HashSet::new()) {
                self.err(
                    t.span,
                    "E102",
                    format!("cyclic supertrait relation involving trait `{}`", t.name),
                );
            }
            // Inherited members: redeclaration is an
            // error, and two supertraits contributing
            // the same associated type from different
            // declarations is ambiguous.
            let mut inherited_methods: Vec<(String, String)> = Vec::new();
            let mut inherited_assoc: Vec<(String, String)> = Vec::new();
            {
                let mut stack: Vec<String> =
                    t.supertraits.iter().map(Self::supertrait_encoded).collect();
                let mut visited: HashSet<String> = HashSet::new();
                while let Some(owner) = stack.pop() {
                    if !visited.insert(owner.clone()) {
                        continue;
                    }
                    if let Some(d) = self.trait_decl_any(&owner) {
                        for m in &d.methods {
                            inherited_methods.push((owner.clone(), m.name.clone()));
                        }
                        for (n, _, _) in &d.assoc_types {
                            inherited_assoc.push((owner.clone(), n.clone()));
                        }
                        for sup in &d.supertraits {
                            stack.push(Self::supertrait_encoded(sup));
                        }
                    }
                }
            }
            for m in &t.methods {
                if let Some((owner, _)) = inherited_methods.iter().find(|(_, n)| *n == m.name) {
                    self.err(
                        m.span,
                        "E101",
                        format!(
                            "method `{}` is already declared by supertrait `{owner}` of `{}`; trait methods cannot be overridden, rename one",
                            m.name, t.name
                        ),
                    );
                }
            }
            for (aname, _, aspan) in &t.assoc_types {
                if let Some((owner, _)) = inherited_assoc.iter().find(|(_, n)| n == aname) {
                    self.err(
                        *aspan,
                        "E101",
                        format!(
                            "associated type `{aname}` is already declared by supertrait `{owner}` of `{}`; constrain it in the supertrait list instead (`trait {}: {owner}<{aname} = ...>`)",
                            t.name, t.name
                        ),
                    );
                }
            }
            let mut assoc_owners: HashMap<&str, &str> = HashMap::new();
            for (owner, aname) in &inherited_assoc {
                match assoc_owners.get(aname.as_str()) {
                    Some(prev) if *prev != owner.as_str() => {
                        self.err(
                            t.span,
                            "E101",
                            format!(
                                "associated type `{aname}` is inherited by `{}` from both `{prev}` and `{owner}`; it is ambiguous",
                                t.name
                            ),
                        );
                    }
                    _ => {
                        assoc_owners.insert(aname.as_str(), owner.as_str());
                    }
                }
            }
        }
        for m in &t.methods {
            // Closure29-d: generic trait method
            // parameters are distinct, do not shadow
            // the trait's parameters, and their bounds
            // name known traits.
            let mut seen: HashSet<&str> = HashSet::new();
            for (pname, bound) in &m.type_params {
                if !seen.insert(pname.as_str()) {
                    self.err(
                        m.span,
                        "E101",
                        format!(
                            "duplicate type parameter `{pname}` on trait method `{}`",
                            m.name
                        ),
                    );
                }
                if t.type_params.contains(pname) {
                    self.err(
                        m.span,
                        "E101",
                        format!(
                            "type parameter `{pname}` of trait method `{}` shadows the trait's parameter of the same name; rename one",
                            m.name
                        ),
                    );
                }
                if let Some(bound) = bound {
                    let params: Vec<(String, Option<String>)> = t
                        .type_params
                        .iter()
                        .map(|n| (n.clone(), None))
                        .chain(m.type_params.iter().cloned())
                        .collect();
                    self.validate_bound(m.span, pname, bound, &params);
                }
            }
        }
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
            if m.is_pure {
                for ((pname, pty, pspan), _) in m.params.iter().zip(sig.params.iter()) {
                    if matches!(pty, TypeExpr::Ref(true, _, _)) {
                        self.err(
                            *pspan,
                            "E102",
                            format!(
                                "`pure fn {}` cannot take `&mut` parameter `{pname}`; purity means no observable mutation",
                                m.name
                            ),
                        );
                    }
                }
            }
            if m.is_async {
                let has_self = m
                    .params
                    .first()
                    .map(|(n, _, _)| n == "self")
                    .unwrap_or(false);
                self.check_async_params_ex(
                    m.span,
                    &format!("fn {}", m.name),
                    &sig.params,
                    has_self,
                );
            }
            self.check_self_param(m.span, &m.params, &sig.params, true);
        }
    }

    /// Trait method signature with `Self` as `Param("Self")`.
    fn trait_method_sig(&mut self, t: &TraitDecl, m: &TraitMethod) -> FnSig {
        let saved_impl = self.current_impl.replace("Self".to_string());
        let saved_params = std::mem::replace(
            &mut self.current_type_params,
            t.type_params
                .iter()
                .map(|n| (n.clone(), None))
                .chain(m.type_params.iter().cloned())
                .collect(),
        );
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

    /// Default type of trait `trait_name`'s associated
    /// type `assoc`, when it declares one that does not
    /// mention `Self`/parameters. Through `dyn Trait`
    /// such an associated type is that concrete type,
    /// and only impls assigning exactly it may coerce
    /// (see `is_subtype`).
    pub fn dyn_assoc_default(&self, trait_name: &str, assoc: &str) -> Option<Type> {
        let tdecl = self.traits.get(trait_name)?;
        let (_, default, _) = tdecl.assoc_types.iter().find(|(n, _, _)| n == assoc)?;
        let ty = self.resolve_type_clone_params(default.as_ref()?, &[])?;
        if type_contains_param(&ty) {
            None
        } else {
            Some(ty)
        }
    }

    /// Signature of a trait method as seen through
    /// `dyn Trait`: `Self` becomes the trait object
    /// (with its associated-type bindings), and
    /// `Self::Assoc` becomes the bound / constrained /
    /// default associated type when one fixes it.
    /// Supertrait methods are visible too.
    pub fn dyn_method_sig(
        &mut self,
        trait_name: &str,
        binds: &[(String, Type)],
        method: &str,
    ) -> Option<FnSig> {
        let (_, tdecl, m) = self.trait_method_owner(trait_name, method)?;
        let raw = self.trait_method_sig(&tdecl, &m);
        let mut subst: HashMap<String, Type> = HashMap::new();
        subst.insert(
            "Self".to_string(),
            Type::Dyn(trait_name.to_string(), binds.to_vec()),
        );
        for (_, aname, _) in self.trait_all_assoc(trait_name) {
            if let Some(dty) = self.dyn_assoc_type(trait_name, binds, &aname) {
                subst.insert(format!("Self::{aname}"), dty);
            }
        }
        Some(FnSig {
            params: raw.params.iter().map(|t| subst_type(t, &subst)).collect(),
            ret: subst_type(&raw.ret, &subst),
            is_async: raw.is_async,
        })
    }

    /// Vtable method names for `dyn trait_name`, in
    /// layout order: own dispatchable methods, then
    /// supertraits'. Generic methods have no vtable
    /// slot (not dispatchable through `dyn`, E205 at
    /// the call), exactly as associated functions.
    pub fn dyn_trait_methods(&self, trait_name: &str) -> Vec<String> {
        self.trait_all_methods(trait_name)
            .into_iter()
            .filter(|(_, m)| {
                m.type_params.is_empty()
                    && m.params
                        .first()
                        .map(|(n, _, _)| n == "self")
                        .unwrap_or(false)
            })
            .map(|(_, m)| m.name)
            .collect()
    }

    /// Closure20-e: signature of a trait method as seen
    /// through `dyn Trait`, read-only (for operator/index
    /// dispatch decisions): `Self` becomes the trait
    /// object, exactly as `dyn_method_sig`. None when the
    /// trait has no such method, it has no `self`, or it
    /// is generic (not dispatchable through `dyn`).
    pub fn dyn_operator_sig(
        &self,
        trait_name: &str,
        binds: &[(String, Type)],
        method: &str,
    ) -> Option<FnSig> {
        let (_, _tdecl, m) = self.trait_method_owner(trait_name, method)?;
        if !m.type_params.is_empty()
            || m.params
                .first()
                .map(|(n, _, _)| n != "self")
                .unwrap_or(true)
        {
            return None;
        }
        // Intercept `Self` (and references to it) before
        // delegating: resolve_type_clone_params only
        // resolves `Self` inside an impl.
        fn resolve_dyn(
            checker: &Checker,
            trait_name: &str,
            binds: &[(String, Type)],
            ty: &TypeExpr,
        ) -> Option<Type> {
            match ty {
                TypeExpr::Named(name, _) if name == "Self" => {
                    Some(Type::Dyn(trait_name.to_string(), binds.to_vec()))
                }
                TypeExpr::Ref(m, inner, _) => Some(Type::Ref(
                    *m,
                    Box::new(resolve_dyn(checker, trait_name, binds, inner)?),
                )),
                TypeExpr::Option(t, _) => Some(Type::Option(Box::new(resolve_dyn(
                    checker, trait_name, binds, t,
                )?))),
                TypeExpr::List(t, _) => Some(Type::List(Box::new(resolve_dyn(
                    checker, trait_name, binds, t,
                )?))),
                TypeExpr::Result(a, b, _) => Some(Type::Result(
                    Box::new(resolve_dyn(checker, trait_name, binds, a)?),
                    Box::new(resolve_dyn(checker, trait_name, binds, b)?),
                )),
                TypeExpr::Tuple(ts, _) => Some(Type::Tuple(
                    ts.iter()
                        .map(|t| resolve_dyn(checker, trait_name, binds, t))
                        .collect::<Option<Vec<_>>>()?,
                )),
                TypeExpr::Generic(name, args, _) if name == "$assoc" => {
                    // `Self::Item` through dyn is the
                    // bound / constrained / default
                    // associated type; without one the
                    // method is not dispatchable (E205
                    // at the call site in the checker).
                    let assoc = match args.get(1) {
                        Some(TypeExpr::Named(n, _)) => n.clone(),
                        _ => return None,
                    };
                    checker
                        .dyn_assoc_type(trait_name, binds, &assoc)
                        .or(Some(Type::Param(format!("Self::{assoc}"))))
                }
                _ => {
                    let resolved = checker.resolve_type_clone_params(ty, &["Self".to_string()])?;
                    let mut subst: HashMap<String, Type> = HashMap::new();
                    subst.insert(
                        "Self".to_string(),
                        Type::Dyn(trait_name.to_string(), binds.to_vec()),
                    );
                    for (_, aname, _) in checker.trait_all_assoc(trait_name) {
                        if let Some(dty) = checker.dyn_assoc_type(trait_name, binds, &aname) {
                            subst.insert(format!("Self::{aname}"), dty);
                        }
                    }
                    Some(subst_type(&resolved, &subst))
                }
            }
        }
        let params: Vec<Type> = m
            .params
            .iter()
            .map(|(_, ty, _)| resolve_dyn(self, trait_name, binds, ty))
            .collect::<Option<Vec<_>>>()?;
        let ret = resolve_dyn(self, trait_name, binds, &m.ret)?;
        Some(FnSig {
            params,
            ret,
            is_async: m.is_async,
        })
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
                    | Some(Type::Int128)
                    | Some(Type::UInt128)
                    | Some(Type::Float)
                    | Some(Type::Float16)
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
        // Generic class template: its type parameters are in
        // scope for fields, method signatures and the parent
        // type arguments. Bounds must name known traits.
        let saved_params = std::mem::replace(&mut self.current_type_params, c.type_params.clone());
        {
            let mut seen: HashSet<&str> = HashSet::new();
            for (pname, bound) in &c.type_params {
                if !seen.insert(pname.as_str()) {
                    self.err(
                        c.span,
                        "E101",
                        format!("duplicate type parameter `{pname}`"),
                    );
                }
                if let Some(bound) = bound {
                    let params = c.type_params.clone();
                    self.validate_bound(c.span, pname, bound, &params);
                }
            }
        }
        // A non-generic class extending a generic parent:
        // instantiate the parent now so the hierarchy is
        // concrete before `resolve_classes`.
        if c.type_params.is_empty() {
            if let Some((pname, pspan)) = &c.parent {
                if !c.parent_args.is_empty() {
                    if self.class_templates.contains_key(pname) {
                        let saved_impl = self.current_impl.replace(c.name.clone());
                        let pargs: Vec<Type> =
                            c.parent_args.iter().map(|t| self.resolve_type(t)).collect();
                        self.current_impl = saved_impl;
                        if let Type::Named(encoded) = self.instantiate_named(pname, &pargs, *pspan)
                        {
                            if let Some(info) = self.classes.get_mut(&c.name) {
                                info.parent = Some(encoded);
                            }
                        }
                    } else {
                        self.err(
                            *pspan,
                            "E102",
                            format!(
                                "parent class `{pname}` is not generic; write `extends {pname}` without type arguments"
                            ),
                        );
                    }
                }
            }
        }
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
            // Closure30-a: generic class method bounds
            // (including associated-type bindings) are
            // validated like free-function bounds.
            for (pname, bound) in &decl.type_params {
                if let Some(bound) = bound {
                    let params: Vec<(String, Option<String>)> = c
                        .type_params
                        .iter()
                        .cloned()
                        .chain(decl.type_params.iter().cloned())
                        .collect();
                    self.validate_bound(decl.span, pname, bound, &params);
                }
            }
            if !decl.type_params.is_empty() {
                if m.is_abstract || m.is_override {
                    self.err(
                        decl.span,
                        "E102",
                        format!(
                            "generic method `{}::{}` cannot be abstract or override (no virtual dispatch for generic methods)",
                            c.name, decl.name
                        ),
                    );
                }
                self.generic_fns
                    .entry(format!("{}${}", c.name, decl.name))
                    .or_insert_with(|| decl.clone());
            }
            self.current_impl = Some(c.name.clone());
            let saved_params = std::mem::replace(
                &mut self.current_type_params,
                c.type_params
                    .iter()
                    .cloned()
                    .chain(decl.type_params.clone())
                    .collect(),
            );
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
            self.current_type_params = saved_params;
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
            if !m.is_abstract {
                self.check_drop_signature(
                    &c.name,
                    decl,
                    &FnSig {
                        params: params.clone(),
                        ret: ret.clone(),
                        is_async: decl.is_async,
                    },
                );
            }
            if decl.is_async {
                let has_self = decl
                    .params
                    .first()
                    .map(|(n, _, _)| n == "self")
                    .unwrap_or(false);
                self.check_async_params_ex(
                    decl.span,
                    &format!("fn {}", decl.name),
                    &params,
                    has_self,
                );
            }
            let key = self.method_decl_key(&c.name, decl);
            let has_self = decl
                .params
                .first()
                .map(|(n, _, _)| n == "self")
                .unwrap_or(false);
            // Closure batch 16: properties (`$get$`/`$set$`)
            // are excluded from the overload pre-pass, so
            // their receiver flag was never recorded and
            // `method_sig_identity` treated the receiver as
            // an ordinary parameter -- a property override
            // then never matched its ancestor (`&Square`
            // vs `&Shape`) and abstract properties could
            // not be implemented. Record it here, where
            // every class-body declaration passes.
            self.method_key_has_self.insert(key.clone(), has_self);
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
                key: key.clone(),
                has_self,
            });
            let sig = FnSig {
                params,
                ret,
                is_async: decl.is_async,
            };
            self.check_overload_duplicate(&c.name, decl, &key, &sig);
            let overloaded = self
                .method_overloads
                .contains_key(&(c.name.clone(), decl.name.clone()));
            if overloaded {
                // The plain (owner, method) entry points at
                // the first overload; call resolution picks
                // among all of them by argument types.
                self.methods
                    .entry((c.name.clone(), decl.name.clone()))
                    .or_insert((key.clone(), has_self));
                if !m.is_abstract {
                    self.method_decls
                        .entry((c.name.clone(), decl.name.clone()))
                        .or_insert_with(|| decl.clone());
                    self.method_decl_by_key.insert(key.clone(), decl.clone());
                }
                self.fns.insert(key, sig);
            } else if self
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
                    self.method_decl_by_key.insert(key.clone(), decl.clone());
                }
                self.fns.insert(key, sig);
            }
        }
        if let Some(info) = self.classes.get_mut(&c.name) {
            info.declared_methods = declared;
        }
        self.current_type_params = saved_params;
        // Create the parameter instance so the template body
        // (checked in pass 2) has a concrete hierarchy to
        // resolve `self`, `super` and field access against.
        if !c.type_params.is_empty() {
            let args: Vec<Type> = c
                .type_params
                .iter()
                .map(|(n, _)| Type::Param(n.clone()))
                .collect();
            self.instantiate_named(&c.name, &args, c.span);
        }
    }

    /// Hierarchy resolution and validation, after pass 1b:
    /// parent links, cycles, `final`/`sealed` parents, flattened
    /// field layout behind the `$vtable` slot, `implements`
    /// obligations, override signature/visibility rules, and
    /// abstract-method obligations of concrete classes.
    /// Diagnostics reuse the frozen codes: E101 unknown/duplicate
    /// name, E102 inheritance/type rule, E104 visibility.
    /// Monomorphize a generic class template for one set of
    /// type arguments: a real class (`Box$Int`) with
    /// substituted fields/methods and, for
    /// `extends Parent<...>`, the corresponding parent
    /// instance as its parent. The parameter instance
    /// (`Box$Param1_T`) is created the same way and used to
    /// check the template body once.
    fn instantiate_class(
        &mut self,
        name: &str,
        arg_tys: &[Type],
        encoded: &str,
        span: Span,
    ) -> Type {
        let tpl = self.class_templates[name].clone();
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
        if arg_tys.iter().any(|t| self.contains_ref(t)) {
            self.err(
                span,
                "E203",
                format!("type arguments of `{name}` cannot be borrowed values"),
            );
        }
        let subst: HashMap<String, Type> = tpl
            .type_params
            .iter()
            .map(|(n, _)| n.clone())
            .zip(arg_tys.iter().cloned())
            .collect();
        // Bounds on the template's parameters
        // (including associated-type bindings,
        // closure30-a). The caller's type parameters
        // stay in scope so `Box<U>` inside a generic
        // function checks `U`'s own bound; the
        // template's parameters fill in for the
        // parameter instance (`Box<T>` checked
        // against its own declaration).
        for ((pname, bound), arg) in tpl.type_params.iter().zip(arg_tys.iter()) {
            if let Some(bound) = bound {
                let mut known = true;
                for one in Self::bound_traits(bound) {
                    if !self.ensure_trait(one) {
                        self.err(
                            tpl.span,
                            "E101",
                            format!("unknown trait `{one}` in bound on `{pname}`"),
                        );
                        known = false;
                    }
                }
                if known {
                    let mut merged = self.current_type_params.clone();
                    for param in &tpl.type_params {
                        if !merged.iter().any(|(n, _)| n == &param.0) {
                            merged.push(param.clone());
                        }
                    }
                    let saved = std::mem::replace(&mut self.current_type_params, merged);
                    self.check_trait_bound_subst(span, arg, bound, pname, Some(&subst));
                    self.current_type_params = saved;
                }
            }
        }
        // Placeholder first: recursive references
        // (`class Node<T> { next: Option<Node<T>> }`, a parent
        // cycle) terminate here and are diagnosed by the
        // infinite-size / cycle checks.
        self.class_order.push(encoded.to_string());
        self.classes.insert(
            encoded.to_string(),
            ClassInfo {
                name: encoded.to_string(),
                span: tpl.span,
                parent: None,
                parent_span: tpl.parent.as_ref().map(|(_, sp)| *sp).unwrap_or(tpl.span),
                implements: tpl.implements.clone(),
                is_abstract: tpl.is_abstract,
                is_final: tpl.is_final,
                is_sealed: tpl.is_sealed,
                extended: true,
                file_id: tpl.file_id,
                own_fields: Vec::new(),
                declared_methods: Vec::new(),
                in_hierarchy: false,
                id: 0,
                template: Some(name.to_string()),
                type_args: arg_tys.to_vec(),
                derives: tpl.derives.clone(),
            },
        );
        self.structs
            .insert(encoded.to_string(), StructInfo { fields: Vec::new() });
        // Parent instance.
        if let Some((pname, pspan)) = &tpl.parent {
            let parent = if tpl.parent_args.is_empty() {
                if self.class_templates.contains_key(pname) {
                    self.err(
                        *pspan,
                        "E102",
                        format!(
                            "generic parent class `{pname}` needs type arguments, e.g. `extends {pname}<Int>`"
                        ),
                    );
                    None
                } else {
                    Some(pname.clone())
                }
            } else {
                let saved_params =
                    std::mem::replace(&mut self.current_type_params, tpl.type_params.clone());
                let saved_impl = self.current_impl.replace(name.to_string());
                let pargs: Vec<Type> = tpl
                    .parent_args
                    .iter()
                    .map(|t| subst_type(&self.resolve_type(t), &subst))
                    .collect();
                self.current_type_params = saved_params;
                self.current_impl = saved_impl;
                match self.instantiate_named(pname, &pargs, *pspan) {
                    Type::Named(n) => Some(n),
                    _ => None,
                }
            };
            if let Some(info) = self.classes.get_mut(encoded) {
                info.parent = parent;
            }
        }
        // Own fields, substituted.
        let mut own_fields = Vec::new();
        for f in &tpl.fields {
            let saved_params =
                std::mem::replace(&mut self.current_type_params, tpl.type_params.clone());
            let saved_impl = self.current_impl.replace(name.to_string());
            let ty = subst_type(&self.resolve_type(&f.ty), &subst);
            self.current_type_params = saved_params;
            self.current_impl = saved_impl;
            own_fields.push(ClassFieldInfo {
                name: f.name.clone(),
                ty,
                vis: f.vis,
                default: f.default.clone(),
                span: f.span,
                declaring: encoded.to_string(),
            });
        }
        if let Some(info) = self.classes.get_mut(encoded) {
            info.own_fields = own_fields;
        }
        // Class-body methods, substituted.
        for m in &tpl.methods {
            self.register_instance_method(
                encoded,
                name,
                &tpl.type_params,
                &subst,
                &m.decl,
                m.vis,
                m.is_abstract,
                m.is_final,
                m.is_override,
                false,
                true,
            );
        }
        // `impl Box` / `impl Trait for Box` methods.
        self.register_impl_methods_for_instance(encoded, name, &tpl.type_params, &subst);
        // Layout for this instance and everything whose
        // hierarchy participation it may have changed.
        self.layout_class_tree(encoded);
        if self.classes_resolved {
            self.finalize_class(encoded);
        }
        Type::Named(encoded.to_string())
    }

    /// Register one method on a generic-class instance with
    /// the template substitution applied to its signature.
    #[allow(clippy::too_many_arguments)]
    fn register_instance_method(
        &mut self,
        encoded: &str,
        template: &str,
        type_params: &[(String, Option<String>)],
        subst: &HashMap<String, Type>,
        decl: &FnDecl,
        vis: Visibility,
        is_abstract: bool,
        is_final: bool,
        is_override: bool,
        from_trait: bool,
        in_class_body: bool,
    ) {
        let saved_params = std::mem::replace(&mut self.current_type_params, type_params.to_vec());
        let saved_impl = self.current_impl.replace(template.to_string());
        let params: Vec<Type> = decl
            .params
            .iter()
            .map(|(_, t, _)| subst_type(&self.resolve_type(t), subst))
            .collect();
        let ret = subst_type(&self.resolve_type(&decl.ret), subst);
        self.current_type_params = saved_params;
        self.current_impl = saved_impl;
        // The instance key keeps the template declaration's
        // overload suffix (`Box$Int$pick$ov2`), so overload
        // sets and override identity survive instantiation.
        let template_key = self.method_decl_key(template, decl);
        let suffix = template_key
            .strip_prefix(&format!("{}${}", template, decl.name))
            .unwrap_or("")
            .to_string();
        let key = format!("{encoded}${}{suffix}", decl.name);
        let has_self = decl
            .params
            .first()
            .map(|(n, _, _)| n == "self")
            .unwrap_or(false);
        self.method_key_has_self.insert(key.clone(), has_self);
        if self
            .method_overloads
            .contains_key(&(template.to_string(), decl.name.clone()))
        {
            let keys = self
                .method_overloads
                .entry((encoded.to_string(), decl.name.clone()))
                .or_default();
            if !keys.contains(&key) {
                keys.push(key.clone());
            }
        }
        if let Some(info) = self.classes.get_mut(encoded) {
            if !info
                .declared_methods
                .iter()
                .any(|d| d.name == decl.name && d.span == decl.span)
            {
                info.declared_methods.push(ClassMethodInfo {
                    name: decl.name.clone(),
                    vis,
                    is_abstract,
                    is_final,
                    is_override,
                    from_trait,
                    in_class_body,
                    span: decl.span,
                    declaring: encoded.to_string(),
                    key: key.clone(),
                    has_self,
                });
            }
        }
        self.methods
            .entry((encoded.to_string(), decl.name.clone()))
            .or_insert((key.clone(), has_self));
        self.fns.entry(key.clone()).or_insert(FnSig {
            params,
            ret,
            is_async: decl.is_async,
        });
        if !is_abstract {
            self.method_decls
                .entry((encoded.to_string(), decl.name.clone()))
                .or_insert_with(|| decl.clone());
            self.method_decl_by_key
                .entry(key.clone())
                .or_insert_with(|| decl.clone());
        }
    }

    /// Pick up `impl Template` / `impl Trait for Template`
    /// methods for one instance.
    fn register_impl_methods_for_instance(
        &mut self,
        encoded: &str,
        template: &str,
        type_params: &[(String, Option<String>)],
        subst: &HashMap<String, Type>,
    ) {
        for im in self.impl_decls.clone() {
            if im.type_name != template {
                continue;
            }
            for m in &im.methods {
                if m.name.starts_with('$')
                    && !m.name.starts_with("$get$")
                    && !m.name.starts_with("$set$")
                {
                    continue;
                }
                // Closure24: marks are keyed by the
                // exact method declaration.
                let key = self.method_decl_key(&im.type_name, m);
                let vis = self
                    .vis_marks
                    .get(&key)
                    .copied()
                    .unwrap_or(Visibility::Public);
                let is_final = self.final_marks.contains(&key);
                let is_override = self.override_marks.contains(&key);
                self.register_instance_method(
                    encoded,
                    template,
                    type_params,
                    subst,
                    m,
                    vis,
                    false,
                    is_final,
                    is_override,
                    im.trait_name.is_some(),
                    false,
                );
            }
        }
    }

    /// Flattened layout for one class: `[$vtable]` (when it
    /// takes part in a hierarchy) + root-to-leaf fields.
    /// Field shadowing is reported once per class.
    fn layout_one_class(&mut self, name: &str) {
        let Some(info) = self.classes.get(name).cloned() else {
            return;
        };
        let has_parent = info.parent.is_some();
        let has_child = self
            .classes
            .values()
            .any(|i| i.parent.as_deref() == Some(name));
        let in_hierarchy = has_parent || has_child;
        if let Some(info) = self.classes.get_mut(name) {
            info.in_hierarchy = in_hierarchy;
            if in_hierarchy && info.id == 0 {
                // Closure batch 28: separately-compiled
                // vtable ABI v1 -- the class id in slot 0
                // is a deterministic hash of the class
                // name, not a whole-program sequence
                // number, so separately compiled units
                // agree on it (see docs/INHERITANCE.md).
                info.id = stable_class_id(name);
            }
        }
        if in_hierarchy {
            let id = stable_class_id(name);
            let collision = self
                .classes
                .iter()
                .find(|(other, info)| other.as_str() != name && info.in_hierarchy && info.id == id)
                .map(|(other, _)| other.clone());
            if let Some(other) = collision {
                if !self.layout_reported.insert(format!("{name}$stable-id")) {
                    // Already reported on an earlier layout.
                } else {
                    let span = self.classes[name].span;
                    self.err(
                    span,
                    "E102",
                    format!(
                        "class `{name}` collides with `{other}` in the stable vtable ABI class id; rename one of them"
                    ),
                );
                }
            }
        }
        if !in_hierarchy {
            // Standalone class: historical layout, no
            // `$vtable` slot. Actors carry a hidden
            // `$mailbox`: keep that entry.
            let has_hidden = self
                .structs
                .get(name)
                .map(|s| s.fields.iter().any(|(n, _)| n.starts_with('$')))
                .unwrap_or(false);
            if !has_hidden {
                let fields: Vec<(String, Type)> = info
                    .own_fields
                    .iter()
                    .map(|f| (f.name.clone(), f.ty.clone()))
                    .collect();
                self.structs.insert(name.to_string(), StructInfo { fields });
            }
            return;
        }
        let chain: Vec<String> = self.class_chain(name).into_iter().rev().collect();
        let mut fields: Vec<(String, Type)> = vec![("$vtable".to_string(), Type::Int)];
        let mut seen: HashMap<String, String> = HashMap::new();
        let report = self.layout_reported.insert(name.to_string());
        for class in &chain {
            for f in self.classes[class].own_fields.clone() {
                if let Some(prev) = seen.get(&f.name) {
                    if report {
                        self.err(
                            f.span,
                            "E101",
                            format!(
                                "field `{}` of class `{class}` shadows the field of the same name inherited from `{prev}`; rename one of them",
                                f.name
                            ),
                        );
                    }
                    continue;
                }
                seen.insert(f.name.clone(), class.clone());
                fields.push((f.name.clone(), f.ty.clone()));
            }
        }
        self.structs.insert(name.to_string(), StructInfo { fields });
    }

    /// Re-layout a class, its ancestors, and every descendant
    /// of its root ancestor (a late generic instantiation can
    /// pull a previously standalone ancestor into a
    /// hierarchy, which changes every layout below it).
    fn layout_class_tree(&mut self, name: &str) {
        let chain = self.class_chain(name);
        let root = chain.last().cloned().unwrap_or_else(|| name.to_string());
        for class in self.class_order.clone() {
            if self.is_subclass(&class, &root) || chain.contains(&class) {
                self.layout_one_class(&class);
            }
        }
        self.layout_one_class(name);
    }

    /// Parent-link validation for one class: the parent must
    /// be a class, not `final`, `sealed` parents accept only
    /// same-file subclasses, and cycles are broken.
    fn validate_parent_link(&mut self, name: &str) {
        let Some(info) = self.classes.get(name).cloned() else {
            return;
        };
        if let Some(parent) = &info.parent {
            if parent == name {
                self.err(
                    info.parent_span,
                    "E102",
                    format!("class `{name}` cannot extend itself"),
                );
                self.classes.get_mut(name).unwrap().parent = None;
                return;
            }
            match self.classes.get(parent).cloned() {
                None => {
                    let what = if self.class_templates.contains_key(parent) {
                        format!(
                            "generic parent class `{parent}` needs type arguments, e.g. `extends {parent}<Int>`"
                        )
                    } else if self.structs.contains_key(parent) {
                        format!("`{parent}` is a struct, not a class; only a class can be extended")
                    } else if self.enums.contains_key(parent) {
                        format!("`{parent}` is an enum, not a class; only a class can be extended")
                    } else if self.traits.contains_key(parent) {
                        format!(
                            "`{parent}` is a trait/interface; use `implements {parent}` instead of `extends`"
                        )
                    } else {
                        format!("unknown parent class `{parent}` in `extends`")
                    };
                    self.err(info.parent_span, "E101", what);
                    self.classes.get_mut(name).unwrap().parent = None;
                }
                Some(pinfo) => {
                    if pinfo.is_final {
                        self.err(
                            info.parent_span,
                            "E102",
                            format!(
                                "class `{parent}` is `final` and cannot be extended by `{name}`"
                            ),
                        );
                    }
                    if pinfo.is_sealed && pinfo.file_id != info.file_id {
                        self.err(
                            info.parent_span,
                            "E102",
                            format!(
                                "class `{parent}` is `sealed`: subclasses may only be declared in the same file as `{parent}`"
                            ),
                        );
                    }
                }
            }
        }
        // Cycle reachable from this class: report once and
        // break the link that closes it.
        let mut seen: Vec<String> = Vec::new();
        let mut cur = Some(name.to_string());
        while let Some(c) = cur {
            if seen.contains(&c) {
                let span = self.classes[name].parent_span;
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
                if let Some(info) = self.classes.get_mut(name) {
                    info.parent = None;
                }
                break;
            }
            seen.push(c.clone());
            cur = self.classes.get(&c).and_then(|i| i.parent.clone());
        }
    }

    /// Hierarchy-wide rules for one class: field/method
    /// collisions, `implements` obligations, override rules,
    /// abstract obligations. Runs once per class.
    fn validate_class_rules(&mut self, name: &str) {
        if !self.validated_classes.insert(name.to_string()) {
            return;
        }
        let Some(info) = self.classes.get(name).cloned() else {
            return;
        };
        // Field/method/property name collisions.
        let chain = self.class_chain(name);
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
        // `implements`: trait exists and is implemented for
        // this class, an ancestor, or (generic instance) the
        // template; abstract classes may defer by declaring
        // each trait method abstract.
        let mut seen_traits: HashSet<String> = HashSet::new();
        for (trait_name, tspan) in info.implements.clone() {
            if !seen_traits.insert(trait_name.clone()) {
                self.err(
                    tspan,
                    "E101",
                    format!("duplicate `implements {trait_name}` on class `{name}`"),
                );
                continue;
            }
            if !self.ensure_trait(&trait_name) {
                self.err(
                    tspan,
                    "E101",
                    format!("unknown trait/interface `{trait_name}` in `implements`"),
                );
                continue;
            }
            let mut satisfied = self.class_chain(name).iter().any(|c| {
                self.trait_impls.contains(&(trait_name.clone(), c.clone()))
                    || self
                        .trait_impls
                        .contains(&(trait_name.clone(), Self::base_owner_name(c)))
            });
            if !satisfied && (info.is_abstract || info.is_sealed) {
                // Supertrait methods are part of the
                // obligation (`implements B`, `B: A`).
                let reqs = self.trait_all_methods(&trait_name);
                satisfied = reqs.iter().all(|(owner, req)| {
                    if !req.type_params.is_empty() {
                        return false;
                    }
                    let Some((_, decl)) = self.lookup_declared_method(name, &req.name) else {
                        return false;
                    };
                    if !decl.is_abstract {
                        return false;
                    }
                    let tdecl = self.traits[owner].clone();
                    let want = self.trait_method_sig(&tdecl, req);
                    let Some(got) = self.fns.get(&decl.key).cloned() else {
                        return false;
                    };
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
        // Override / abstract / final rules.
        let class_abstract = info.is_abstract || info.is_sealed;
        for m in &info.declared_methods {
            self.check_class_method_rules(name, m, class_abstract);
        }
        // Abstract obligations of concrete classes, per
        // overload signature: implementing one overload does
        // not discharge another.
        if !class_abstract {
            let mut abstract_sigs: Vec<(String, String, Option<(String, Vec<Type>, bool)>)> =
                Vec::new();
            for class in self.class_chain(name) {
                for m in &self.classes[&class].declared_methods {
                    if m.is_abstract {
                        let identity = self.method_sig_identity(&m.key);
                        if !abstract_sigs
                            .iter()
                            .any(|(n, _, i)| n == &m.name && *i == identity)
                        {
                            abstract_sigs.push((m.name.clone(), class.clone(), identity));
                        }
                    }
                }
            }
            for (mname, declaring, identity) in abstract_sigs {
                let implemented = self.class_chain(name).iter().any(|class| {
                    self.classes[class].declared_methods.iter().any(|d| {
                        d.name == mname
                            && !d.is_abstract
                            && self.method_sig_identity(&d.key) == identity
                    })
                });
                if !implemented {
                    let display = mname
                        .strip_prefix("$get$")
                        .or_else(|| mname.strip_prefix("$set$"))
                        .unwrap_or(&mname);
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
                            display,
                            display
                        ),
                    );
                }
            }
        }
    }

    /// Finalize a generic-class instance created after
    /// `resolve_classes` (inferred inside a body): parent
    /// link, layout, derives, hierarchy rules.
    fn finalize_class(&mut self, name: &str) {
        self.validate_parent_link(name);
        self.layout_class_tree(name);
        self.synthesize_derives(name);
        self.validate_class_rules(name);
    }

    /// `@derive(...)` on an extended or generic class: the
    /// checker synthesizes the methods once the flattened
    /// inherited + own field set is known. Clone/Eq/Debug/
    /// Default are inherent methods; Serialize/Deserialize
    /// generate `data_encode`/`data_decode` (+ name/version/
    /// schema) and register the `DataEncode`/`DataDecode`
    /// trait impls from `std/data.yev`, exactly as the
    /// parser's struct derive does. A derived method that
    /// replaces an ancestor's derived method is an override
    /// (dynamic dispatch reaches the subclass version).
    /// Deep-clone helper for a concrete struct/enum type,
    /// synthesized on demand (`$deep_clone`, a name user code
    /// cannot write). Reading a non-Copy element out of a
    /// `List<T>` by indexing, or a `T` field through a borrow,
    /// clones the value: the list/owner keeps its copy and the
    /// reader owns an independent one, so neither drop can
    /// free the other's heap buffers. (Before this, the read
    /// was a shallow copy and the third repeated
    /// `gmap_get<String, Any>` corrupted the heap.) Classes
    /// are reference types and alias instead; they never get
    /// a helper. Returns the helper's function key.
    pub fn ensure_deep_clone(&mut self, ty: &Type, span: Span) -> Option<String> {
        let Type::Named(owner) = ty else { return None };
        if self.classes.contains_key(owner)
            || (!self.structs.contains_key(owner) && !self.enums.contains_key(owner))
        {
            return None;
        }
        let key = format!("{owner}$$deep_clone");
        if self.fns.contains_key(&key) {
            return Some(key);
        }
        // Register the signature first: a recursive type
        // (`Any` holds `List<Any>`) clones through its own
        // helper, so body generation must find it present.
        self.fns.insert(
            key.clone(),
            FnSig {
                params: vec![Type::Ref(false, Box::new(ty.clone()))],
                ret: ty.clone(),
                is_async: false,
            },
        );
        self.method_key_has_self.insert(key.clone(), true);
        self.methods.insert(
            (owner.clone(), "$deep_clone".to_string()),
            (key.clone(), true),
        );
        let body = if let Some(info) = self.structs.get(owner).cloned() {
            let fields = info
                .fields
                .iter()
                .map(|(fname, fty)| {
                    let value = Expr {
                        kind: ExprKind::Field(Box::new(derive_name("self", span)), fname.clone()),
                        span,
                    };
                    (fname.clone(), self.deep_clone_expr(value, fty, span), span)
                })
                .collect();
            Expr {
                kind: ExprKind::StructLit(owner.clone(), fields),
                span,
            }
        } else {
            let info = self.enums.get(owner).cloned().unwrap();
            let arms = info
                .variants
                .iter()
                .map(|(vname, payload)| {
                    let binds: Vec<String> =
                        (0..payload.len()).map(|i| format!("$dc{i}")).collect();
                    let args: Vec<Expr> = payload
                        .iter()
                        .enumerate()
                        .map(|(i, pty)| {
                            self.deep_clone_expr(derive_name(&binds[i], span), pty, span)
                        })
                        .collect();
                    let body = if args.is_empty() {
                        Expr {
                            kind: ExprKind::Qualified(vec![owner.clone(), vname.clone()]),
                            span,
                        }
                    } else {
                        Expr {
                            kind: ExprKind::Call(
                                Box::new(Expr {
                                    kind: ExprKind::Qualified(vec![owner.clone(), vname.clone()]),
                                    span,
                                }),
                                args,
                            ),
                            span,
                        }
                    };
                    Arm {
                        pattern: Pattern::Variant(vname.clone(), binds),
                        guard: None,
                        body: ArmBody::Expr(body),
                        span,
                    }
                })
                .collect();
            Expr {
                kind: ExprKind::Match(Box::new(derive_name("self", span)), arms),
                span,
            }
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
            generator: crate::ast::GeneratorKind::None,
            vis: None,
            is_final: false,
            is_override: false,
            name: "$deep_clone".to_string(),
            is_async: false,
            async_postfix: false,
            is_init: false,
            span,
            type_params: Vec::new(),
            params: vec![(
                "self".to_string(),
                TypeExpr::Ref(false, Box::new(TypeExpr::Named("Self".into(), span)), span),
                span,
            )],
            ret: TypeExpr::Named("Self".into(), span),
            body: Block {
                stmts: Vec::new(),
                tail: Some(Box::new(body)),
                span,
            },
        };
        self.method_decls
            .insert((owner.clone(), "$deep_clone".to_string()), decl.clone());
        self.synthesized_methods.push((owner.clone(), decl));
        Some(key)
    }

    /// Expression producing an independent deep copy of
    /// `value` (which is borrowed: a field, a match binding,
    /// an index read). Mirrors `derive_clone_value`, except a
    /// named struct/enum goes through its `$deep_clone`
    /// helper instead of a user-written `clone` method, so
    /// the copy is deep whether or not the type derives
    /// Clone.
    fn deep_clone_expr(&mut self, value: Expr, ty: &Type, span: Span) -> Expr {
        match ty {
            _ if derive_is_primitive(ty) => value,
            Type::Str => {
                let len = derive_method(value.clone(), "len", Vec::new(), span);
                derive_method(
                    value,
                    "slice",
                    vec![derive_ex(ExprKind::Int(0), span), len],
                    span,
                )
            }
            Type::List(inner) => {
                // Indexing already deep-clones the element in
                // YIR, so the loop body is the index read
                // itself; cloning again would only leak.
                let elem = derive_ex(
                    ExprKind::Index(Box::new(value.clone()), Box::new(derive_name("$i", span))),
                    span,
                );
                let _ = inner;
                derive_ex(
                    ExprKind::Block(Block {
                        stmts: vec![
                            Stmt::Let {
                                name: "$out".into(),
                                span,
                                mutable: true,
                                ty: Some(derive_type_expr(ty, span)),
                                value: derive_ex(ExprKind::ListLit(Vec::new()), span),
                            },
                            Stmt::Let {
                                name: "$i".into(),
                                span,
                                mutable: true,
                                ty: None,
                                value: derive_ex(ExprKind::Int(0), span),
                            },
                            Stmt::While {
                                is_loop: false,
                                invariants: Vec::new(),
                                variant: None,
                                label: None,
                                span,
                                cond: derive_ex(
                                    ExprKind::Binary(
                                        BinOp::Lt,
                                        Box::new(derive_name("$i", span)),
                                        Box::new(derive_method(value, "len", Vec::new(), span)),
                                    ),
                                    span,
                                ),
                                body: Block {
                                    stmts: vec![
                                        Stmt::Expr(derive_method(
                                            derive_name("$out", span),
                                            "push",
                                            vec![elem],
                                            span,
                                        )),
                                        Stmt::Assign {
                                            place: derive_name("$i", span),
                                            value: derive_ex(
                                                ExprKind::Binary(
                                                    BinOp::Add,
                                                    Box::new(derive_name("$i", span)),
                                                    Box::new(derive_ex(ExprKind::Int(1), span)),
                                                ),
                                                span,
                                            ),
                                            span,
                                            compound: None,
                                        },
                                    ],
                                    tail: None,
                                    span,
                                },
                            },
                        ],
                        tail: Some(Box::new(derive_name("$out", span))),
                        span,
                    }),
                    span,
                )
            }
            Type::Option(inner) => {
                let inner = (**inner).clone();
                let cloned = self.deep_clone_expr(derive_name("$v", span), &inner, span);
                derive_ex(
                    ExprKind::Match(
                        Box::new(value),
                        vec![
                            Arm {
                                pattern: Pattern::Variant("Some".into(), vec!["$v".into()]),
                                guard: None,
                                body: ArmBody::Expr(derive_ex(
                                    ExprKind::Call(
                                        Box::new(derive_ex(
                                            ExprKind::Qualified(vec![
                                                "Option".into(),
                                                "Some".into(),
                                            ]),
                                            span,
                                        )),
                                        vec![cloned],
                                    ),
                                    span,
                                )),
                                span,
                            },
                            Arm {
                                pattern: Pattern::Variant("None".into(), Vec::new()),
                                guard: None,
                                body: ArmBody::Expr(derive_ex(
                                    ExprKind::Qualified(vec!["Option".into(), "None".into()]),
                                    span,
                                )),
                                span,
                            },
                        ],
                    ),
                    span,
                )
            }
            Type::Result(ok, err) => {
                let (ok, err) = ((**ok).clone(), (**err).clone());
                let ok_cloned = self.deep_clone_expr(derive_name("$v", span), &ok, span);
                let err_cloned = self.deep_clone_expr(derive_name("$e", span), &err, span);
                derive_ex(
                    ExprKind::Match(
                        Box::new(value),
                        vec![
                            Arm {
                                pattern: Pattern::Variant("Ok".into(), vec!["$v".into()]),
                                guard: None,
                                body: ArmBody::Expr(derive_ex(
                                    ExprKind::Call(
                                        Box::new(derive_ex(
                                            ExprKind::Qualified(vec!["Result".into(), "Ok".into()]),
                                            span,
                                        )),
                                        vec![ok_cloned],
                                    ),
                                    span,
                                )),
                                span,
                            },
                            Arm {
                                pattern: Pattern::Variant("Err".into(), vec!["$e".into()]),
                                guard: None,
                                body: ArmBody::Expr(derive_ex(
                                    ExprKind::Call(
                                        Box::new(derive_ex(
                                            ExprKind::Qualified(vec![
                                                "Result".into(),
                                                "Err".into(),
                                            ]),
                                            span,
                                        )),
                                        vec![err_cloned],
                                    ),
                                    span,
                                )),
                                span,
                            },
                        ],
                    ),
                    span,
                )
            }
            Type::Tuple(elems) => {
                let elems = elems.clone();
                let items: Vec<Expr> = elems
                    .iter()
                    .enumerate()
                    .map(|(i, t)| {
                        let field = derive_ex(
                            ExprKind::Field(Box::new(value.clone()), i.to_string()),
                            span,
                        );
                        self.deep_clone_expr(field, t, span)
                    })
                    .collect();
                derive_ex(ExprKind::TupleLit(items), span)
            }
            Type::Named(_) => match self.ensure_deep_clone(ty, span) {
                Some(key) => derive_ex(
                    ExprKind::Call(
                        Box::new(derive_name(&key, span)),
                        vec![derive_ref(value, span)],
                    ),
                    span,
                ),
                // Class / channel / task handle: reference
                // semantics, the copy aliases.
                None => value,
            },
            _ => value,
        }
    }

    /// Register one checker-synthesized method on `owner`
    /// (generic struct/enum instance derive, `$deep_clone`
    /// is registered by its own path). The signature is
    /// resolved with `Self` bound to the concrete owner, so
    /// call sites see concrete types. A template alias lets
    /// `Pair::default()` resolve like a written associated
    /// function when no concrete instance is known yet.
    fn register_synthesized(&mut self, owner: &str, decl: FnDecl, template: Option<&str>) {
        if self
            .method_decls
            .contains_key(&(owner.to_string(), decl.name.clone()))
        {
            return;
        }
        let saved_impl = self.current_impl.replace(owner.to_string());
        let saved_params = std::mem::take(&mut self.current_type_params);
        let params: Vec<Type> = decl
            .params
            .iter()
            .map(|(_, t, _)| self.resolve_type(t))
            .collect();
        let ret = self.resolve_type(&decl.ret);
        self.current_type_params = saved_params;
        self.current_impl = saved_impl;
        let key = format!("{owner}${}", decl.name);
        let has_self = decl
            .params
            .first()
            .map(|(n, _, _)| n == "self")
            .unwrap_or(false);
        self.method_key_has_self.insert(key.clone(), has_self);
        self.methods
            .entry((owner.to_string(), decl.name.clone()))
            .or_insert((key.clone(), has_self));
        self.fns.entry(key.clone()).or_insert(FnSig {
            params,
            ret,
            is_async: false,
        });
        self.method_decls
            .entry((owner.to_string(), decl.name.clone()))
            .or_insert_with(|| decl.clone());
        if let Some(tpl) = template {
            if tpl != owner {
                let tkey = format!("{tpl}${}", decl.name);
                self.method_key_has_self.insert(tkey.clone(), has_self);
                self.methods
                    .entry((tpl.to_string(), decl.name.clone()))
                    .or_insert((tkey.clone(), has_self));
                if let Some(sig) = self.fns.get(&key).cloned() {
                    // The template alias signature names the
                    // parameter instance (`Pair<T>`), so an
                    // associated call infers the concrete
                    // owner from the expected type instead of
                    // pinning the first instance synthesized.
                    let param_args: Vec<Type> = self
                        .impl_type_params(tpl)
                        .iter()
                        .map(|(n, _)| Type::Param(n.clone()))
                        .collect();
                    let param_owner = match self.instantiate_named(tpl, &param_args, decl.span) {
                        Type::Named(n) => n,
                        _ => owner.to_string(),
                    };
                    fn paramize(ty: &Type, owner: &str, param_owner: &str) -> Type {
                        match ty {
                            Type::Named(n) if n == owner => Type::Named(param_owner.to_string()),
                            Type::Option(t) => {
                                Type::Option(Box::new(paramize(t, owner, param_owner)))
                            }
                            Type::Result(a, b) => Type::Result(
                                Box::new(paramize(a, owner, param_owner)),
                                Box::new(paramize(b, owner, param_owner)),
                            ),
                            Type::List(t) => Type::List(Box::new(paramize(t, owner, param_owner))),
                            Type::Tuple(ts) => Type::Tuple(
                                ts.iter().map(|t| paramize(t, owner, param_owner)).collect(),
                            ),
                            Type::Ref(m, t) => {
                                Type::Ref(*m, Box::new(paramize(t, owner, param_owner)))
                            }
                            other => other.clone(),
                        }
                    }
                    let sig = FnSig {
                        params: sig
                            .params
                            .iter()
                            .map(|t| paramize(t, owner, &param_owner))
                            .collect(),
                        ret: paramize(&sig.ret, owner, &param_owner),
                        is_async: sig.is_async,
                    };
                    self.fns.entry(tkey).or_insert(sig);
                }
                self.method_decls
                    .entry((tpl.to_string(), decl.name.clone()))
                    .or_insert_with(|| decl.clone());
            }
        }
        self.synthesized_methods.push((owner.to_string(), decl));
    }

    /// `@derive` on a generic struct/enum, synthesized per
    /// concrete instance at instantiation: deriving is
    /// conditional on the type arguments (`Pair<Int>`
    /// clones because `Int` does; `Pair<NoClone>` fails in
    /// the synthesized body with that context named).
    fn synthesize_derives_named(&mut self, owner: &str, template: &str, span: Span) {
        let display = Type::Named(owner.to_string()).display();
        if let Some(tpl) = self.struct_templates.get(template).cloned() {
            if tpl.derives.is_empty() {
                return;
            }
            let Some(info) = self.structs.get(owner).cloned() else {
                return;
            };
            let fields: Vec<ClassFieldInfo> = info
                .fields
                .iter()
                .map(|(n, t)| ClassFieldInfo {
                    name: n.clone(),
                    ty: t.clone(),
                    vis: Visibility::Public,
                    default: None,
                    span,
                    declaring: owner.to_string(),
                })
                .collect();
            for derive in &tpl.derives {
                if fields.iter().any(|f| {
                    matches!(f.ty, Type::Fn(..) | Type::Ref(..)) || self.contains_ref(&f.ty)
                }) {
                    self.err(
                        span,
                        "E205",
                        format!(
                            "`@derive({derive})` on struct `{display}` does not support function or borrowed fields; write the method manually"
                        ),
                    );
                    continue;
                }
                let decls = self.derive_method_decls(owner, &display, derive, &fields, span);
                for decl in decls {
                    self.register_synthesized(owner, decl, Some(template));
                }
                self.register_derive_trait(owner, &display, derive, span);
            }
            return;
        }
        if let Some(tpl) = self.enum_templates.get(template).cloned() {
            if tpl.derives.is_empty() {
                return;
            }
            let Some(info) = self.enums.get(owner).cloned() else {
                return;
            };
            for derive in &tpl.derives {
                let decls = self.derive_enum_decls(owner, &display, derive, &info, span);
                for decl in decls {
                    self.register_synthesized(owner, decl, Some(template));
                }
                self.register_derive_trait(owner, &display, derive, span);
            }
        }
    }

    fn register_derive_trait(&mut self, owner: &str, display: &str, derive: &str, span: Span) {
        if derive != "Serialize" && derive != "Deserialize" {
            return;
        }
        let trait_name = if derive == "Serialize" {
            "DataEncode"
        } else {
            "DataDecode"
        };
        if self.traits.contains_key(trait_name) {
            self.trait_impls
                .insert((trait_name.to_string(), owner.to_string()));
        } else {
            self.err(
                span,
                "E205",
                format!(
                    "`@derive({derive})` on `{display}` needs `import \"std/data.yev\"` (trait `{trait_name}`)"
                ),
            );
        }
    }

    /// Derived methods for one concrete generic-enum
    /// instance. Unlike the parser's plain-enum derive,
    /// payloads may be any type: bindings come out of a
    /// borrowed scrutinee and clone/eq/debug go through
    /// the same value helpers as struct fields.
    fn derive_enum_decls(
        &mut self,
        owner: &str,
        display: &str,
        derive: &str,
        info: &EnumInfo,
        span: Span,
    ) -> Vec<FnDecl> {
        let self_ref = TypeExpr::Ref(false, Box::new(TypeExpr::Named("Self".into(), span)), span);
        let self_ty = TypeExpr::Named("Self".into(), span);
        let mk = |name: &str,
                  params: Vec<(String, TypeExpr, Span)>,
                  ret: TypeExpr,
                  body: Expr|
         -> FnDecl {
            FnDecl {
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
                generator: crate::ast::GeneratorKind::None,
                vis: None,
                is_final: false,
                is_override: false,
                name: name.to_string(),
                is_async: false,
                async_postfix: false,
                is_init: false,
                span,
                type_params: Vec::new(),
                params,
                ret,
                body: Block {
                    stmts: Vec::new(),
                    tail: Some(Box::new(body)),
                    span,
                },
            }
        };
        let variant_call = |vname: &str, args: Vec<Expr>| -> Expr {
            if args.is_empty() {
                derive_ex(
                    ExprKind::Qualified(vec![owner.to_string(), vname.to_string()]),
                    span,
                )
            } else {
                derive_ex(
                    ExprKind::Call(
                        Box::new(derive_ex(
                            ExprKind::Qualified(vec![owner.to_string(), vname.to_string()]),
                            span,
                        )),
                        args,
                    ),
                    span,
                )
            }
        };
        match derive {
            "Clone" => {
                let arms = info
                    .variants
                    .iter()
                    .map(|(vname, payload)| {
                        let binds: Vec<String> =
                            (0..payload.len()).map(|i| format!("$v{i}")).collect();
                        let args: Vec<Expr> = payload
                            .iter()
                            .enumerate()
                            .map(|(i, pty)| {
                                derive_clone_value(derive_name(&binds[i], span), pty, span)
                            })
                            .collect();
                        Arm {
                            pattern: Pattern::Variant(vname.clone(), binds),
                            guard: None,
                            body: ArmBody::Expr(variant_call(vname, args)),
                            span,
                        }
                    })
                    .collect();
                vec![mk(
                    "clone",
                    vec![("self".into(), self_ref, span)],
                    self_ty,
                    derive_ex(
                        ExprKind::Match(Box::new(derive_name("self", span)), arms),
                        span,
                    ),
                )]
            }
            "Eq" => {
                let arms = info
                    .variants
                    .iter()
                    .map(|(vname, payload)| {
                        let abinds: Vec<String> =
                            (0..payload.len()).map(|i| format!("$a{i}")).collect();
                        let bbinds: Vec<String> =
                            (0..payload.len()).map(|i| format!("$b{i}")).collect();
                        let mut cmp = derive_ex(ExprKind::Bool(true), span);
                        for (i, pty) in payload.iter().enumerate() {
                            let c = derive_eq_value(
                                derive_name(&abinds[i], span),
                                derive_name(&bbinds[i], span),
                                pty,
                                span,
                            );
                            cmp = derive_ex(
                                ExprKind::Binary(BinOp::And, Box::new(cmp), Box::new(c)),
                                span,
                            );
                        }
                        let inner = derive_ex(
                            ExprKind::Match(
                                Box::new(derive_name("other", span)),
                                vec![
                                    Arm {
                                        pattern: Pattern::Variant(vname.clone(), bbinds),
                                        guard: None,
                                        body: ArmBody::Expr(cmp),
                                        span,
                                    },
                                    Arm {
                                        pattern: Pattern::Wildcard,
                                        guard: None,
                                        body: ArmBody::Expr(derive_ex(ExprKind::Bool(false), span)),
                                        span,
                                    },
                                ],
                            ),
                            span,
                        );
                        Arm {
                            pattern: Pattern::Variant(vname.clone(), abinds),
                            guard: None,
                            body: ArmBody::Expr(inner),
                            span,
                        }
                    })
                    .collect();
                vec![mk(
                    "eq",
                    vec![
                        ("self".into(), self_ref.clone(), span),
                        ("other".into(), self_ref, span),
                    ],
                    TypeExpr::Named("Bool".into(), span),
                    derive_ex(
                        ExprKind::Match(Box::new(derive_name("self", span)), arms),
                        span,
                    ),
                )]
            }
            "Debug" => {
                let arms = info
                    .variants
                    .iter()
                    .map(|(vname, payload)| {
                        let binds: Vec<String> =
                            (0..payload.len()).map(|i| format!("$v{i}")).collect();
                        let body = if payload.is_empty() {
                            derive_ex(ExprKind::Str(format!("{display}::{vname}")), span)
                        } else {
                            let mut parts =
                                vec![derive_ex(ExprKind::Str(format!("{vname}(")), span)];
                            for (i, pty) in payload.iter().enumerate() {
                                if i > 0 {
                                    parts.push(derive_ex(ExprKind::Str(", ".into()), span));
                                }
                                parts.push(derive_debug_value(
                                    derive_name(&binds[i], span),
                                    pty,
                                    span,
                                ));
                            }
                            parts.push(derive_ex(ExprKind::Str(")".into()), span));
                            parts
                                .into_iter()
                                .reduce(|a, b| {
                                    derive_ex(
                                        ExprKind::Binary(BinOp::Add, Box::new(a), Box::new(b)),
                                        span,
                                    )
                                })
                                .unwrap()
                        };
                        Arm {
                            pattern: Pattern::Variant(vname.clone(), binds),
                            guard: None,
                            body: ArmBody::Expr(body),
                            span,
                        }
                    })
                    .collect();
                vec![mk(
                    "debug",
                    vec![("self".into(), self_ref, span)],
                    TypeExpr::Named("String".into(), span),
                    derive_ex(
                        ExprKind::Match(Box::new(derive_name("self", span)), arms),
                        span,
                    ),
                )]
            }
            "Default" => {
                // The first variant, with zero payload values
                // (the plain-enum rule).
                let Some((vname, payload)) = info.variants.first() else {
                    return Vec::new();
                };
                let args: Vec<Expr> = payload
                    .iter()
                    .map(|pty| derive_default_value(pty, span))
                    .collect();
                vec![mk(
                    "default",
                    Vec::new(),
                    self_ty,
                    variant_call(vname, args),
                )]
            }
            "Serialize" | "Deserialize" => {
                let prefix = if derive == "Serialize" {
                    "encode"
                } else {
                    "decode"
                };
                // Schema methods mirroring the plain-enum derive.
                let named = |n: &str| TypeExpr::Named(n.into(), span);
                let mut schema = derive_call(
                    "data_schema_enum",
                    vec![
                        derive_ref(derive_ex(ExprKind::Str(display.to_string()), span), span),
                        derive_ex(ExprKind::Int(1), span),
                    ],
                    span,
                );
                for (vname, payload) in &info.variants {
                    if payload.is_empty() {
                        schema = derive_call(
                            "data_schema_unit_variant",
                            vec![
                                derive_ref(schema, span),
                                derive_ref(derive_ex(ExprKind::Str(vname.clone()), span), span),
                            ],
                            span,
                        );
                    } else {
                        let payload_ty = if payload.len() == 1 {
                            payload[0].clone()
                        } else {
                            Type::Tuple(payload.clone())
                        };
                        schema = derive_call(
                            "data_schema_variant",
                            vec![
                                derive_ref(schema, span),
                                derive_ref(derive_ex(ExprKind::Str(vname.clone()), span), span),
                                derive_schema_expr(&payload_ty, prefix, span),
                            ],
                            span,
                        );
                    }
                }
                let schema_decls = vec![
                    mk(
                        &format!("data_{prefix}_name"),
                        Vec::new(),
                        named("String"),
                        derive_ex(ExprKind::Str(display.to_string()), span),
                    ),
                    mk(
                        &format!("data_{prefix}_version"),
                        Vec::new(),
                        named("Int"),
                        derive_ex(ExprKind::Int(1), span),
                    ),
                    mk(
                        &format!("data_{prefix}_schema"),
                        Vec::new(),
                        named("DataSchema"),
                        schema,
                    ),
                ];
                if derive == "Serialize" {
                    let arms = info
                        .variants
                        .iter()
                        .map(|(vname, payload)| {
                            let binds: Vec<String> =
                                (0..payload.len()).map(|i| format!("$v{i}")).collect();
                            let body = if payload.is_empty() {
                                derive_call(
                                    "data_encode_string",
                                    vec![derive_ex(ExprKind::Str(vname.clone()), span)],
                                    span,
                                )
                            } else {
                                let encoded = if payload.len() == 1 {
                                    derive_encode_value(
                                        derive_name(&binds[0], span),
                                        &payload[0],
                                        span,
                                    )
                                } else {
                                    derive_encode_value(
                                        derive_ex(
                                            ExprKind::TupleLit(
                                                binds
                                                    .iter()
                                                    .map(|b| derive_name(b, span))
                                                    .collect(),
                                            ),
                                            span,
                                        ),
                                        &Type::Tuple(payload.clone()),
                                        span,
                                    )
                                };
                                derive_ex(
                                    ExprKind::Block(Block {
                                        stmts: vec![
                                            Stmt::Let {
                                                name: "$out".into(),
                                                span,
                                                mutable: true,
                                                ty: None,
                                                value: derive_call("json_object", Vec::new(), span),
                                            },
                                            Stmt::Expr(derive_call(
                                                "json_object_put",
                                                vec![
                                                    derive_ex(
                                                        ExprKind::Unary(
                                                            UnOp::RefMut,
                                                            Box::new(derive_name("$out", span)),
                                                        ),
                                                        span,
                                                    ),
                                                    derive_ref(
                                                        derive_ex(
                                                            ExprKind::Str(vname.clone()),
                                                            span,
                                                        ),
                                                        span,
                                                    ),
                                                    derive_ex(
                                                        ExprKind::Try(Box::new(encoded)),
                                                        span,
                                                    ),
                                                ],
                                                span,
                                            )),
                                        ],
                                        tail: Some(Box::new(derive_ok(
                                            derive_name("$out", span),
                                            &Type::Named("Json".into()),
                                            span,
                                        ))),
                                        span,
                                    }),
                                    span,
                                )
                            };
                            Arm {
                                pattern: Pattern::Variant(vname.clone(), binds),
                                guard: None,
                                body: ArmBody::Expr(body),
                                span,
                            }
                        })
                        .collect();
                    let mut decls = vec![mk(
                        "data_encode",
                        vec![("self".into(), self_ty.clone(), span)],
                        TypeExpr::Result(Box::new(named("Json")), Box::new(named("String")), span),
                        derive_ex(
                            ExprKind::Match(Box::new(derive_name("self", span)), arms),
                            span,
                        ),
                    )];
                    decls.extend(schema_decls);
                    decls
                } else {
                    // Deserialize: string = unit variant,
                    // single-key object = payload variant.
                    let err_expr = |msg: String| -> Expr {
                        derive_ex(
                            ExprKind::GenericCall(
                                "data_err".into(),
                                vec![TypeExpr::Named(owner.to_string(), span)],
                                vec![derive_ex(ExprKind::Str(msg), span)],
                            ),
                            span,
                        )
                    };
                    let mut stmts: Vec<Stmt> = Vec::new();
                    let mut unit_checks: Vec<Stmt> = Vec::new();
                    for (vname, payload) in &info.variants {
                        if payload.is_empty() {
                            unit_checks.push(Stmt::If {
                                cond: derive_ex(
                                    ExprKind::Binary(
                                        BinOp::Eq,
                                        Box::new(derive_name("$name", span)),
                                        Box::new(derive_ex(ExprKind::Str(vname.clone()), span)),
                                    ),
                                    span,
                                ),
                                then: Block {
                                    stmts: vec![Stmt::Return(
                                        Some(derive_ok(
                                            variant_call(vname, Vec::new()),
                                            &Type::Named(owner.to_string()),
                                            span,
                                        )),
                                        span,
                                    )],
                                    tail: None,
                                    span,
                                },
                                els: None,
                                span,
                            });
                        }
                    }
                    unit_checks.push(Stmt::Return(
                        Some(err_expr(format!("{display}: unknown variant"))),
                        span,
                    ));
                    let mut inner = vec![Stmt::Let {
                        name: "$name".into(),
                        span,
                        mutable: false,
                        ty: None,
                        value: derive_ex(
                            ExprKind::Try(Box::new(derive_call(
                                "data_decode_string",
                                vec![derive_ref(derive_name("value", span), span)],
                                span,
                            ))),
                            span,
                        ),
                    }];
                    inner.extend(unit_checks);
                    stmts.push(Stmt::If {
                        cond: derive_ex(
                            ExprKind::Binary(
                                BinOp::Eq,
                                Box::new(derive_ex(
                                    ExprKind::Field(
                                        Box::new(derive_name("value", span)),
                                        "kind".into(),
                                    ),
                                    span,
                                )),
                                Box::new(derive_name("JSON_STRING", span)),
                            ),
                            span,
                        ),
                        then: Block {
                            stmts: inner,
                            tail: None,
                            span,
                        },
                        els: None,
                        span,
                    });
                    let payload_names: Vec<Expr> = info
                        .variants
                        .iter()
                        .filter(|(_, payload)| !payload.is_empty())
                        .map(|(vname, _)| derive_ex(ExprKind::Str(vname.clone()), span))
                        .collect();
                    stmts.push(Stmt::Expr(derive_ex(
                        ExprKind::Try(Box::new(derive_call(
                            "data_object_check",
                            vec![
                                derive_ref(derive_name("value", span), span),
                                derive_ref(derive_ex(ExprKind::ListLit(payload_names), span), span),
                                derive_ref(
                                    derive_ex(ExprKind::Str(display.to_string()), span),
                                    span,
                                ),
                            ],
                            span,
                        ))),
                        span,
                    )));
                    for (vname, payload) in &info.variants {
                        if payload.is_empty() {
                            continue;
                        }
                        let decoded = if payload.len() == 1 {
                            let one =
                                derive_decode_value(derive_name("$raw", span), &payload[0], span);
                            variant_call(vname, vec![derive_ex(ExprKind::Try(Box::new(one)), span)])
                        } else {
                            let tuple_ty = Type::Tuple(payload.clone());
                            let decoded_tuple =
                                derive_decode_value(derive_name("$raw", span), &tuple_ty, span);
                            let args: Vec<Expr> = (0..payload.len())
                                .map(|i| {
                                    derive_ex(
                                        ExprKind::Field(
                                            Box::new(derive_name("$tuple", span)),
                                            i.to_string(),
                                        ),
                                        span,
                                    )
                                })
                                .collect();
                            derive_ex(
                                ExprKind::Block(Block {
                                    stmts: vec![Stmt::Let {
                                        name: "$tuple".into(),
                                        span,
                                        mutable: false,
                                        ty: Some(derive_type_expr(&tuple_ty, span)),
                                        value: derive_ex(
                                            ExprKind::Try(Box::new(decoded_tuple)),
                                            span,
                                        ),
                                    }],
                                    tail: Some(Box::new(variant_call(vname, args))),
                                    span,
                                }),
                                span,
                            )
                        };
                        stmts.push(Stmt::If {
                            cond: derive_call(
                                "json_object_has",
                                vec![
                                    derive_ref(derive_name("value", span), span),
                                    derive_ref(derive_ex(ExprKind::Str(vname.clone()), span), span),
                                ],
                                span,
                            ),
                            then: Block {
                                stmts: vec![
                                    Stmt::Let {
                                        name: "$raw".into(),
                                        span,
                                        mutable: false,
                                        ty: None,
                                        value: derive_ex(
                                            ExprKind::Try(Box::new(derive_call(
                                                "data_required_field",
                                                vec![
                                                    derive_ref(derive_name("value", span), span),
                                                    derive_ref(
                                                        derive_ex(
                                                            ExprKind::Str(vname.clone()),
                                                            span,
                                                        ),
                                                        span,
                                                    ),
                                                    derive_ref(
                                                        derive_ex(
                                                            ExprKind::Str(display.to_string()),
                                                            span,
                                                        ),
                                                        span,
                                                    ),
                                                ],
                                                span,
                                            ))),
                                            span,
                                        ),
                                    },
                                    Stmt::Return(
                                        Some(derive_ok(
                                            decoded,
                                            &Type::Named(owner.to_string()),
                                            span,
                                        )),
                                        span,
                                    ),
                                ],
                                tail: None,
                                span,
                            },
                            els: None,
                            span,
                        });
                    }
                    let body = derive_ex(
                        ExprKind::Block(Block {
                            stmts,
                            tail: Some(Box::new(err_expr(format!("{display}: unknown variant")))),
                            span,
                        }),
                        span,
                    );
                    let mut decls = vec![mk(
                        "data_decode",
                        vec![(
                            "value".into(),
                            TypeExpr::Ref(false, Box::new(named("Json")), span),
                            span,
                        )],
                        TypeExpr::Result(
                            Box::new(self_ty.clone()),
                            Box::new(named("String")),
                            span,
                        ),
                        body,
                    )];
                    decls.extend(schema_decls);
                    decls
                }
            }
            _ => Vec::new(),
        }
    }

    fn synthesize_derives(&mut self, name: &str) {
        let Some(info) = self.classes.get(name).cloned() else {
            return;
        };
        if info.derives.is_empty() {
            return;
        }
        // Flattened fields root-to-leaf (no `$vtable`).
        let chain: Vec<String> = self.class_chain(name).into_iter().rev().collect();
        let mut fields: Vec<ClassFieldInfo> = Vec::new();
        for class in &chain {
            for f in &self.classes[class].own_fields {
                if !fields.iter().any(|x| x.name == f.name) {
                    fields.push(f.clone());
                }
            }
        }
        let span = info.span;
        let display = Type::Named(name.to_string()).display();
        for derive in info.derives.clone() {
            let method_name = match derive.as_str() {
                "Clone" => "clone",
                "Eq" => "eq",
                "Debug" => "debug",
                "Default" => "default",
                "Serialize" => "data_encode",
                "Deserialize" => "data_decode",
                _ => continue,
            };
            if info
                .declared_methods
                .iter()
                .any(|d| d.name == method_name && d.declaring == name)
            {
                continue; // already synthesized (or written)
            }
            if (derive == "Clone" || derive == "Default" || derive == "Deserialize")
                && (info.is_abstract || info.is_sealed)
            {
                self.err(
                    span,
                    "E205",
                    format!(
                        "`@derive({derive})` cannot construct abstract/sealed class `{display}`; derive it on each concrete subclass"
                    ),
                );
                continue;
            }
            if fields
                .iter()
                .any(|f| matches!(f.ty, Type::Fn(..) | Type::Ref(..)) || self.contains_ref(&f.ty))
            {
                self.err(
                    span,
                    "E205",
                    format!(
                        "`@derive({derive})` on class `{display}` does not support function or borrowed fields; write the method manually"
                    ),
                );
                continue;
            }
            let decls = self.derive_method_decls(name, &display, &derive, &fields, span);
            for decl in decls {
                let is_override = self
                    .class_ancestors(name)
                    .iter()
                    .any(|a| self.declared_method(a, &decl.name).is_some());
                let decl_key = format!("{name}${}", decl.name);
                let decl_has_self = decl
                    .params
                    .first()
                    .map(|(n, _, _)| n == "self")
                    .unwrap_or(false);
                self.method_key_has_self
                    .insert(decl_key.clone(), decl_has_self);
                if let Some(info) = self.classes.get_mut(name) {
                    info.declared_methods.push(ClassMethodInfo {
                        name: decl.name.clone(),
                        vis: Visibility::Public,
                        is_abstract: false,
                        is_final: false,
                        is_override,
                        from_trait: derive == "Serialize" || derive == "Deserialize",
                        in_class_body: false,
                        span,
                        declaring: name.to_string(),
                        key: decl_key,
                        has_self: decl_has_self,
                    });
                }
                let saved_impl = self.current_impl.replace(name.to_string());
                let saved_params = std::mem::replace(
                    &mut self.current_type_params,
                    match &info.template {
                        Some(tpl) => self
                            .class_templates
                            .get(tpl)
                            .map(|t| t.type_params.clone())
                            .unwrap_or_default(),
                        None => Vec::new(),
                    },
                );
                let params: Vec<Type> = decl
                    .params
                    .iter()
                    .map(|(_, t, _)| self.resolve_type(t))
                    .collect();
                let ret = self.resolve_type(&decl.ret);
                self.current_type_params = saved_params;
                self.current_impl = saved_impl;
                let key = format!("{name}${}", decl.name);
                let has_self = decl
                    .params
                    .first()
                    .map(|(n, _, _)| n == "self")
                    .unwrap_or(false);
                self.methods
                    .entry((name.to_string(), decl.name.clone()))
                    .or_insert((key.clone(), has_self));
                self.fns.entry(key.clone()).or_insert(FnSig {
                    params,
                    ret,
                    is_async: false,
                });
                self.method_decls
                    .entry((name.to_string(), decl.name.clone()))
                    .or_insert_with(|| decl.clone());
                self.method_decl_by_key
                    .entry(key.clone())
                    .or_insert_with(|| decl.clone());
                // Template alias so `Pair::default()` /
                // `Pair::data_decode(...)` resolve and infer
                // the instance like a written associated fn.
                if let Some(tpl) = &info.template {
                    if info.type_args.iter().any(type_contains_param) {
                        let tkey = format!("{tpl}${}", decl.name);
                        self.method_key_has_self.insert(tkey.clone(), has_self);
                        self.methods
                            .entry((tpl.clone(), decl.name.clone()))
                            .or_insert((tkey.clone(), has_self));
                        if let Some(sig) = self.fns.get(&key).cloned() {
                            self.fns.entry(tkey).or_insert(sig);
                        }
                        self.method_decls
                            .entry((tpl.clone(), decl.name.clone()))
                            .or_insert_with(|| decl.clone());
                    }
                }
                self.synthesized_methods.push((name.to_string(), decl));
            }
            if derive == "Serialize" || derive == "Deserialize" {
                let trait_name = if derive == "Serialize" {
                    "DataEncode"
                } else {
                    "DataDecode"
                };
                if self.traits.contains_key(trait_name) {
                    self.trait_impls
                        .insert((trait_name.to_string(), name.to_string()));
                } else {
                    self.err(
                        span,
                        "E205",
                        format!(
                            "`@derive({derive})` on class `{display}` needs `import \"std/data.yev\"` (trait `{trait_name}`)"
                        ),
                    );
                }
            }
        }
    }

    fn derive_method_decls(
        &mut self,
        owner: &str,
        display: &str,
        derive: &str,
        fields: &[ClassFieldInfo],
        span: Span,
    ) -> Vec<FnDecl> {
        let self_ref = TypeExpr::Ref(false, Box::new(TypeExpr::Named("Self".into(), span)), span);
        let self_ty = TypeExpr::Named("Self".into(), span);
        let named = |n: &str| TypeExpr::Named(n.into(), span);
        let mk = |name: &str,
                  params: Vec<(String, TypeExpr, Span)>,
                  ret: TypeExpr,
                  body: Expr|
         -> FnDecl {
            FnDecl {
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
                generator: crate::ast::GeneratorKind::None,
                vis: None,
                is_final: false,
                is_override: false,
                name: name.to_string(),
                is_async: false,
                async_postfix: false,
                is_init: false,
                span,
                type_params: Vec::new(),
                params,
                ret,
                body: Block {
                    stmts: Vec::new(),
                    tail: Some(Box::new(body)),
                    span,
                },
            }
        };
        let field = |base: &str, fname: &str| Expr {
            kind: ExprKind::Field(
                Box::new(Expr {
                    kind: ExprKind::Name(base.to_string()),
                    span,
                }),
                fname.to_string(),
            ),
            span,
        };
        match derive {
            "Clone" => {
                let lit_fields: Vec<(String, Expr, Span)> = fields
                    .iter()
                    .map(|f| {
                        (
                            f.name.clone(),
                            derive_clone_value(field("self", &f.name), &f.ty, span),
                            span,
                        )
                    })
                    .collect();
                vec![mk(
                    "clone",
                    vec![("self".into(), self_ref, span)],
                    self_ty,
                    Expr {
                        kind: ExprKind::StructLit(owner.to_string(), lit_fields),
                        span,
                    },
                )]
            }
            "Eq" => {
                let mut body = Expr {
                    kind: ExprKind::Bool(true),
                    span,
                };
                // Same dynamic class: a subclass instance is
                // not equal to a base instance with equal
                // inherited fields.
                if self
                    .classes
                    .get(owner)
                    .map(|c| c.in_hierarchy)
                    .unwrap_or(false)
                {
                    body = Expr {
                        kind: ExprKind::Binary(
                            BinOp::And,
                            Box::new(body),
                            Box::new(Expr {
                                kind: ExprKind::Binary(
                                    BinOp::Eq,
                                    Box::new(Expr {
                                        kind: ExprKind::Call(
                                            Box::new(Expr {
                                                kind: ExprKind::Name("class_name".into()),
                                                span,
                                            }),
                                            vec![Expr {
                                                kind: ExprKind::Unary(
                                                    UnOp::Ref,
                                                    Box::new(Expr {
                                                        kind: ExprKind::Name("self".into()),
                                                        span,
                                                    }),
                                                ),
                                                span,
                                            }],
                                        ),
                                        span,
                                    }),
                                    Box::new(Expr {
                                        kind: ExprKind::Call(
                                            Box::new(Expr {
                                                kind: ExprKind::Name("class_name".into()),
                                                span,
                                            }),
                                            vec![Expr {
                                                kind: ExprKind::Unary(
                                                    UnOp::Ref,
                                                    Box::new(Expr {
                                                        kind: ExprKind::Name("other".into()),
                                                        span,
                                                    }),
                                                ),
                                                span,
                                            }],
                                        ),
                                        span,
                                    }),
                                ),
                                span,
                            }),
                        ),
                        span,
                    };
                }
                for f in fields {
                    let cmp = derive_eq_value(
                        field("self", &f.name),
                        field("other", &f.name),
                        &f.ty,
                        span,
                    );
                    body = Expr {
                        kind: ExprKind::Binary(BinOp::And, Box::new(body), Box::new(cmp)),
                        span,
                    };
                }
                vec![mk(
                    "eq",
                    vec![
                        ("self".into(), self_ref.clone(), span),
                        ("other".into(), self_ref, span),
                    ],
                    named("Bool"),
                    body,
                )]
            }
            "Debug" => {
                let mut parts: Vec<Expr> = vec![Expr {
                    kind: ExprKind::Str(format!("{display} {{ ")),
                    span,
                }];
                for (i, f) in fields.iter().enumerate() {
                    if i > 0 {
                        parts.push(Expr {
                            kind: ExprKind::Str(", ".into()),
                            span,
                        });
                    }
                    parts.push(Expr {
                        kind: ExprKind::Str(format!("{}: ", f.name)),
                        span,
                    });
                    parts.push(derive_debug_value(field("self", &f.name), &f.ty, span));
                }
                if fields.is_empty() {
                    parts = vec![Expr {
                        kind: ExprKind::Str(format!("{display} {{ }}")),
                        span,
                    }];
                } else {
                    parts.push(Expr {
                        kind: ExprKind::Str(" }".into()),
                        span,
                    });
                }
                let body = parts
                    .into_iter()
                    .reduce(|a, b| Expr {
                        kind: ExprKind::Binary(BinOp::Add, Box::new(a), Box::new(b)),
                        span,
                    })
                    .unwrap();
                vec![mk(
                    "debug",
                    vec![("self".into(), self_ref, span)],
                    named("String"),
                    body,
                )]
            }
            "Default" => {
                let lit_fields: Vec<(String, Expr, Span)> = fields
                    .iter()
                    .map(|f| {
                        (
                            f.name.clone(),
                            f.default
                                .clone()
                                .unwrap_or_else(|| derive_default_value(&f.ty, span)),
                            span,
                        )
                    })
                    .collect();
                vec![mk(
                    "default",
                    Vec::new(),
                    self_ty,
                    Expr {
                        kind: ExprKind::StructLit(owner.to_string(), lit_fields),
                        span,
                    },
                )]
            }
            "Serialize" => {
                let mut stmts: Vec<Stmt> = vec![Stmt::Let {
                    name: "$out".into(),
                    span,
                    mutable: true,
                    ty: None,
                    value: derive_call("json_object", Vec::new(), span),
                }];
                for f in fields {
                    stmts.push(Stmt::Expr(derive_call(
                        "json_object_put",
                        vec![
                            Expr {
                                kind: ExprKind::Unary(
                                    UnOp::RefMut,
                                    Box::new(Expr {
                                        kind: ExprKind::Name("$out".into()),
                                        span,
                                    }),
                                ),
                                span,
                            },
                            Expr {
                                kind: ExprKind::Unary(
                                    UnOp::Ref,
                                    Box::new(Expr {
                                        kind: ExprKind::Str(f.name.clone()),
                                        span,
                                    }),
                                ),
                                span,
                            },
                            Expr {
                                kind: ExprKind::Try(Box::new(derive_encode_value(
                                    field("self", &f.name),
                                    &f.ty,
                                    span,
                                ))),
                                span,
                            },
                        ],
                        span,
                    )));
                }
                let body = Expr {
                    kind: ExprKind::Block(Block {
                        stmts,
                        tail: Some(Box::new(derive_ok(
                            Expr {
                                kind: ExprKind::Name("$out".into()),
                                span,
                            },
                            &Type::Named("Json".into()),
                            span,
                        ))),
                        span,
                    }),
                    span,
                };
                let mut decls = vec![mk(
                    "data_encode",
                    vec![("self".into(), named("Self"), span)],
                    TypeExpr::Result(Box::new(named("Json")), Box::new(named("String")), span),
                    body,
                )];
                decls.extend(derive_schema_methods(display, "encode", fields, span));
                decls
            }
            "Deserialize" => {
                let allowed: Vec<Expr> = fields
                    .iter()
                    .map(|f| Expr {
                        kind: ExprKind::Str(f.name.clone()),
                        span,
                    })
                    .collect();
                let mut stmts: Vec<Stmt> = vec![Stmt::Expr(Expr {
                    kind: ExprKind::Try(Box::new(derive_call(
                        "data_object_check",
                        vec![
                            Expr {
                                kind: ExprKind::Unary(
                                    UnOp::Ref,
                                    Box::new(Expr {
                                        kind: ExprKind::Name("value".into()),
                                        span,
                                    }),
                                ),
                                span,
                            },
                            Expr {
                                kind: ExprKind::Unary(
                                    UnOp::Ref,
                                    Box::new(Expr {
                                        kind: ExprKind::ListLit(allowed),
                                        span,
                                    }),
                                ),
                                span,
                            },
                            Expr {
                                kind: ExprKind::Unary(
                                    UnOp::Ref,
                                    Box::new(Expr {
                                        kind: ExprKind::Str(display.to_string()),
                                        span,
                                    }),
                                ),
                                span,
                            },
                        ],
                        span,
                    ))),
                    span,
                })];
                let mut lit_fields: Vec<(String, Expr, Span)> = Vec::new();
                for f in fields {
                    let required = derive_call(
                        "data_required_field",
                        vec![
                            Expr {
                                kind: ExprKind::Unary(
                                    UnOp::Ref,
                                    Box::new(Expr {
                                        kind: ExprKind::Name("value".into()),
                                        span,
                                    }),
                                ),
                                span,
                            },
                            Expr {
                                kind: ExprKind::Unary(
                                    UnOp::Ref,
                                    Box::new(Expr {
                                        kind: ExprKind::Str(f.name.clone()),
                                        span,
                                    }),
                                ),
                                span,
                            },
                            Expr {
                                kind: ExprKind::Unary(
                                    UnOp::Ref,
                                    Box::new(Expr {
                                        kind: ExprKind::Str(display.to_string()),
                                        span,
                                    }),
                                ),
                                span,
                            },
                        ],
                        span,
                    );
                    let decoded = derive_decode_value(
                        Expr {
                            kind: ExprKind::Try(Box::new(required)),
                            span,
                        },
                        &f.ty,
                        span,
                    );
                    lit_fields.push((
                        f.name.clone(),
                        Expr {
                            kind: ExprKind::Try(Box::new(decoded)),
                            span,
                        },
                        span,
                    ));
                }
                let _ = &mut stmts;
                let body = Expr {
                    kind: ExprKind::Block(Block {
                        stmts,
                        tail: Some(Box::new(derive_ok(
                            Expr {
                                kind: ExprKind::StructLit(owner.to_string(), lit_fields),
                                span,
                            },
                            &Type::Named(owner.to_string()),
                            span,
                        ))),
                        span,
                    }),
                    span,
                };
                let mut decls = vec![mk(
                    "data_decode",
                    vec![(
                        "value".into(),
                        TypeExpr::Ref(false, Box::new(named("Json")), span),
                        span,
                    )],
                    TypeExpr::Result(Box::new(named("Self")), Box::new(named("String")), span),
                    body,
                )];
                decls.extend(derive_schema_methods(display, "decode", fields, span));
                decls
            }
            _ => Vec::new(),
        }
    }

    fn resolve_classes(&mut self, prog: &Program) {
        if self.classes.is_empty() && self.class_templates.is_empty() {
            self.check_stray_method_marks();
            self.classes_resolved = true;
            return;
        }
        // Plain classes: own fields from the struct desugaring.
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
        // Declared methods from impl blocks for every class
        // (and every generic-class instance of the impl's
        // template). Synthetic `$…` helpers are not
        // declarations.
        for item in &prog.items {
            let Item::Impl(im) = item else { continue };
            let owners: Vec<String> = self
                .class_order
                .iter()
                .filter(|c| {
                    *c == &im.type_name
                        || self.classes[*c].template.as_deref() == Some(im.type_name.as_str())
                })
                .cloned()
                .collect();
            for owner in owners {
                for m in &im.methods {
                    if m.name.starts_with('$')
                        && !m.name.starts_with("$get$")
                        && !m.name.starts_with("$set$")
                    {
                        continue;
                    }
                    let key = format!("{}${}", im.type_name, m.name);
                    // Instance owners keep the overload
                    // suffix under the encoded name.
                    // Closure24: marks follow the exact
                    // declaration key.
                    let template_key = self.method_decl_key(&im.type_name, m);
                    let suffix = template_key.strip_prefix(&key).unwrap_or("").to_string();
                    let info = ClassMethodInfo {
                        name: m.name.clone(),
                        vis: self
                            .vis_marks
                            .get(&template_key)
                            .copied()
                            .unwrap_or(Visibility::Public),
                        is_abstract: false,
                        is_final: self.final_marks.contains(&template_key),
                        is_override: self.override_marks.contains(&template_key),
                        from_trait: im.trait_name.is_some(),
                        in_class_body: false,
                        span: m.span,
                        declaring: owner.clone(),
                        key: format!("{}${}{suffix}", owner, m.name),
                        has_self: m
                            .params
                            .first()
                            .map(|(n, _, _)| n == "self")
                            .unwrap_or(false),
                    };
                    // Closure batch 16: impl-block
                    // properties need the same receiver
                    // record as class-body ones (above).
                    self.method_key_has_self
                        .insert(info.key.clone(), info.has_self);
                    let class = self.classes.get_mut(&owner).unwrap();
                    if !class
                        .declared_methods
                        .iter()
                        .any(|d| d.name == info.name && d.span == info.span)
                    {
                        class.declared_methods.push(info);
                    }
                }
            }
        }
        self.check_stray_method_marks();
        for name in self.class_order.clone() {
            self.validate_parent_link(&name);
        }
        // Layout in declaration order; class ids are the
        // stable ABI hash of the name (closure batch 28).
        for name in self.class_order.clone() {
            if let Some(info) = self.classes.get_mut(&name) {
                info.id = 0;
            }
        }
        self.layout_reported.clear();
        for name in self.class_order.clone() {
            self.layout_one_class(&name);
        }
        // `@derive` synthesis needs the flattened field set.
        for name in self.class_order.clone() {
            self.synthesize_derives(&name);
        }
        for name in self.class_order.clone() {
            self.validate_class_rules(&name);
        }
        self.classes_resolved = true;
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
            let owner = fn_display_name(key.split('$').next().unwrap_or("")).to_string();
            if !self.classes.contains_key(&owner) && !self.class_templates.contains_key(&owner) {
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
            || self
                .trait_impls
                .contains(&(trait_name.to_string(), Self::base_owner_name(class)))
            || self.class_chain(class).iter().any(|c| {
                self.trait_impls
                    .contains(&(trait_name.to_string(), c.clone()))
                    || self
                        .trait_impls
                        .contains(&(trait_name.to_string(), Self::base_owner_name(c)))
            })
        {
            return true;
        }
        if !self.traits.contains_key(trait_name) {
            return false;
        }
        // `implements B` where `B: A` also declares the
        // supertrait obligation.
        let declared = self.class_chain(class).iter().any(|c| {
            self.classes
                .get(c)
                .map(|info| {
                    info.implements
                        .iter()
                        .any(|(t, _)| self.trait_closure(t).iter().any(|x| x == trait_name))
                })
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
                || self.trait_all_methods(trait_name).iter().all(|(_, req)| {
                    matches!(
                        self.lookup_declared_method(class, &req.name),
                        Some((_, d)) if !d.is_abstract
                    )
                }))
    }

    /// Rules for one declared method/property of class `name`.
    fn check_class_method_rules(&mut self, name: &str, m: &ClassMethodInfo, class_abstract: bool) {
        let display = m.display_name().to_string();
        let sig = self.fns.get(&m.key).cloned();
        let has_self = m.has_self;
        // Ancestor declarations of the same name, nearest
        // first. With overloading, the override target is
        // the nearest ancestor declaration with the same
        // signature identity; a different signature is a new
        // overload added to the inherited set, not an
        // override. Synthesized `@derive` methods (`clone`
        // returning the subclass, `eq` taking `&Subclass`)
        // count as overrides of the ancestor's synthesized
        // method of the same name despite the shifted types.
        let ancestors: Vec<(String, ClassMethodInfo)> = self
            .class_ancestors(name)
            .into_iter()
            .flat_map(|anc| {
                self.classes
                    .get(&anc)
                    .map(|info| {
                        info.declared_methods
                            .iter()
                            .filter(|d| d.name == m.name && d.vis != Visibility::Private)
                            .map(|d| (anc.clone(), d.clone()))
                            .collect::<Vec<_>>()
                    })
                    .unwrap_or_default()
            })
            .collect();
        let synthesized_self = self
            .synthesized_methods
            .iter()
            .any(|(o, d)| o == name && d.name == m.name);
        let identity = self.method_sig_identity(&m.key);
        let ancestor: Option<(String, ClassMethodInfo)> = ancestors
            .iter()
            .find(|(_, info)| {
                info.has_self == has_self
                    && identity.is_some()
                    && self.method_sig_identity(&info.key).as_ref() == identity.as_ref()
            })
            .cloned()
            .or_else(|| {
                if synthesized_self {
                    ancestors
                        .iter()
                        .find(|(anc, info)| {
                            info.has_self == has_self
                                && self
                                    .synthesized_methods
                                    .iter()
                                    .any(|(o, d)| o == anc && d.name == m.name)
                        })
                        .cloned()
                } else {
                    None
                }
            });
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
            // Closure batch 18: abstract associated
            // functions are virtual associated methods:
            // every concrete subclass must implement
            // one with `override`, dispatch is by the
            // subclass name (`Circle::make()`), and
            // calling through the abstract class (or
            // `super::`) is refused at the call site.
            // Closure batch 15: abstract methods may be
            // `async` and/or take an owning `self: Self`
            // receiver; dispatch selects the override by
            // class id exactly as for borrowed receivers
            // (async dispatch runs inside the spawned
            // wrapper, on a deep copy of the object).
            let _ = &sig;
        }
        match ancestor {
            None => {
                if m.is_override && !m.from_trait {
                    if ancestors.iter().any(|(_, info)| info.has_self == has_self) {
                        let sig_text = sig
                            .as_ref()
                            .map(|s| {
                                format!(
                                    "{}fn {display}({}) -> {}",
                                    if s.is_async { "async " } else { "" },
                                    s.params
                                        .iter()
                                        .map(|t| t.display())
                                        .collect::<Vec<_>>()
                                        .join(", "),
                                    s.ret.display()
                                )
                            })
                            .unwrap_or_else(|| display.clone());
                        self.err(
                            m.span,
                            "E102",
                            format!(
                                "`override` {} `{display}` in class `{name}` does not match any ancestor overload of `{display}`: `{sig_text}` is a new overload, so remove `override` (or match an ancestor signature exactly)",
                                if m.is_property() { "property" } else { "method" }
                            ),
                        );
                    } else {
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
            }
            Some((anc, anc_info)) => {
                // Associated functions (no `self` receiver, e.g.
                // constructors like `new`) are inherited and
                // freely shadowed by a subclass; only an explicit
                // `override` on one is an error.
                let anc_has_self = anc_info.has_self;
                if !has_self || !anc_has_self {
                    // Synthesized `@derive` associated functions
                    // (`default`, `data_decode`) shadow the
                    // ancestor's like a written constructor.
                    let synthesized_pair = self
                        .synthesized_methods
                        .iter()
                        .any(|(o, d)| o == name && d.name == m.name)
                        && self
                            .synthesized_methods
                            .iter()
                            .any(|(o, d)| o == &anc && d.name == m.name);
                    if anc_info.is_abstract && !synthesized_pair {
                        // Virtual associated method
                        // (closure batch 18): the
                        // implementation is an override,
                        // with the same visibility and
                        // return-covariance rules as a
                        // virtual method.
                        if !m.is_override {
                            self.err(
                                m.span,
                                "E102",
                                format!(
                                    "associated function `{display}` in class `{name}` implements abstract `{anc}::{display}`; mark it `override`"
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
                        let anc_sig = self.fns.get(&anc_info.key).cloned();
                        if let (Some(sig), Some(anc_sig)) = (&sig, &anc_sig) {
                            if sig.is_async != anc_sig.is_async {
                                self.err(
                                    m.span,
                                    "E102",
                                    format!(
                                        "`{display}` in class `{name}` cannot override `{anc}::{display}`: async effect differs (an async override needs an async ancestor method, and vice versa)"
                                    ),
                                );
                            } else if !self.override_ret_ok(&sig.ret, &anc_sig.ret) {
                                self.err(
                                    m.span,
                                    "E102",
                                    format!(
                                        "`{display}` in class `{name}` cannot override `{anc}::{display}`: return type `{}` is not a subtype of `{}`",
                                        sig.ret.display(),
                                        anc_sig.ret.display()
                                    ),
                                );
                            }
                        }
                        return;
                    }
                    if m.is_override && !synthesized_pair {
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
                let anc_sig = self.fns.get(&anc_info.key).cloned();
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
                    if sig.is_async != anc_sig.is_async {
                        self.err(
                            m.span,
                            "E102",
                            format!(
                                "`{display}` in class `{name}` cannot override `{anc}::{display}`: async effect differs (an async override needs an async ancestor method, and vice versa)"
                            ),
                        );
                    } else if self
                        .synthesized_methods
                        .iter()
                        .any(|(o, d)| o == name && d.name == m.name)
                        && self
                            .synthesized_methods
                            .iter()
                            .any(|(o, d)| o == &anc && d.name == m.name)
                        && receiver_kind(sig, name) == receiver_kind(anc_sig, &anc)
                        && (sig.ret == anc_sig.ret
                            || (sig.ret == Type::Named(name.to_string())
                                && anc_sig.ret == Type::Named(anc.clone())))
                        && rest(sig).len() == rest(anc_sig).len()
                        && rest(sig).iter().zip(rest(anc_sig).iter()).all(|(a, b)| {
                            a == b
                                || matches!(a, Type::Ref(false, inner) if **inner == Type::Named(name.to_string()))
                                    && matches!(b, Type::Ref(false, inner) if **inner == Type::Named(anc.clone()))
                        })
                    {
                        // Synthesized `@derive` override: `clone`
                        // returns the subclass (covariant, layout
                        // prefix) and `eq` takes `&Subclass`;
                        // the generated body first compares
                        // dynamic class names, so it never reads
                        // subclass fields of a plain ancestor.
                    } else if receiver_kind(sig, name) != receiver_kind(anc_sig, &anc)
                        || rest(sig) != rest(anc_sig)
                        // Covariant return: an override may
                        // return a subtype of the ancestor's
                        // return type (class layout is a
                        // prefix, so a caller expecting the
                        // ancestor type reads it soundly).
                        || !self.override_ret_ok(&sig.ret, &anc_sig.ret)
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
                    }
                    // Closure batch 15: an owning
                    // `self: Self` receiver may override and
                    // dispatch dynamically; the object layout
                    // is a prefix and the call consumes the
                    // receiver, so no slicing occurs.
                }
            }
        }
    }

    /// RAII destructor signature: `fn drop(self: &mut Self)
    /// -> Unit`, called automatically when an owned value
    /// leaves scope (before its fields are destroyed, in
    /// reverse declaration order). It is never called
    /// explicitly.
    fn check_drop_signature(&mut self, owner: &str, m: &FnDecl, sig: &FnSig) {
        if m.name != "drop" {
            return;
        }
        let ok = !m.is_async
            && m.type_params.is_empty()
            && sig.params.len() == 1
            && matches!(sig.params.first(), Some(Type::Ref(true, inner)) if matches!(&**inner, Type::Named(n) if n == owner || Self::base_owner_name(n) == owner))
            && sig.ret == Type::Unit;
        if !ok {
            self.err(
                m.span,
                "E102",
                format!(
                    "destructor `{owner}::drop` must be `fn drop(self: &mut Self) -> Unit` with no other parameters"
                ),
            );
        }
    }

    /// Does this type (or anything inside it) declare a
    /// destructor? Used to reject explicit `drop()` calls.
    pub fn has_destructor(&self, owner: &str) -> bool {
        self.lookup_method(owner, "drop").is_some()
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
            "Int128",
            "UInt128",
            "Float",
            "Float32",
            "Float16",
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
        // Associated type assignments register first, so
        // `Self::Item` in this impl's signatures resolves.
        if let Some(trait_name) = &im.trait_name {
            self.ensure_trait(trait_name);
            if let Some(tdecl) = self.traits.get(trait_name).cloned() {
                let mut seen_assoc: HashSet<&str> = HashSet::new();
                for (aname, aty, aspan) in &im.assoc_types {
                    if !seen_assoc.insert(aname.as_str()) {
                        self.err(
                            *aspan,
                            "E101",
                            format!(
                                "duplicate associated type `{aname}` in `impl {trait_name} for {}`",
                                im.type_name
                            ),
                        );
                        continue;
                    }
                    if !tdecl.assoc_types.iter().any(|(n, _, _)| n == aname) {
                        // Inherited associated types are
                        // assigned in the supertrait's impl.
                        let inherited = self
                            .trait_all_assoc(trait_name)
                            .into_iter()
                            .find(|(_, n, _)| n == aname)
                            .map(|(owner, _, _)| owner);
                        self.err(
                            *aspan,
                            "E101",
                            match inherited {
                                Some(owner) => format!(
                                    "associated type `{aname}` belongs to supertrait `{owner}`; assign it in `impl {owner} for {}`",
                                    im.type_name
                                ),
                                None => format!(
                                    "trait `{trait_name}` has no associated type `{aname}`"
                                ),
                            },
                        );
                        continue;
                    }
                    self.current_impl = Some(im.type_name.clone());
                    self.current_type_params = self.impl_type_params_for(im);
                    let ty = self.resolve_type(aty);
                    self.current_type_params = Vec::new();
                    self.current_impl = None;
                    let key = (trait_name.clone(), im.type_name.clone(), aname.clone());
                    // Pre-registration (closure29-d) may
                    // already hold this exact assignment;
                    // that is not a duplicate. A
                    // different existing assignment is.
                    match self.assoc_impls.get(&key) {
                        Some(existing) if *existing == ty => {}
                        Some(_) => {
                            self.err(
                                *aspan,
                                "E101",
                                format!(
                                    "duplicate associated type `{aname}` in `impl {trait_name} for {}`",
                                    im.type_name
                                ),
                            );
                        }
                        None => {
                            self.assoc_impls.insert(key, ty);
                        }
                    }
                }
                for (aname, default, _) in &tdecl.assoc_types {
                    let key = (trait_name.clone(), im.type_name.clone(), aname.clone());
                    if !self.assoc_impls.contains_key(&key) {
                        match default {
                            Some(dty) => {
                                self.current_impl = Some(im.type_name.clone());
                                self.current_type_params = self.impl_type_params_for(im);
                                let ty = self.resolve_type(dty);
                                self.current_type_params = Vec::new();
                                self.current_impl = None;
                                self.assoc_impls.insert(key, ty);
                            }
                            None => {
                                self.err(
                                    im.span,
                                    "E102",
                                    format!("impl {trait_name} for {} is missing associated type `{aname}`; add `type {aname} = ...;`", im.type_name),
                                );
                            }
                        }
                    }
                }
            }
        }
        // Resolve method signatures first so trait comparison uses them.
        let mut sigs: HashMap<String, FnSig> = HashMap::new();
        for m in &im.methods {
            // Closure30-a: validate a generic inherent
            // method's bounds (a trait impl method's
            // bounds are validated on the trait method
            // and must match it exactly).
            if im.trait_name.is_none() {
                for (pname, bound) in &m.type_params {
                    if let Some(bound) = bound {
                        let mut params = self.impl_type_params_for(im);
                        params.extend(m.type_params.iter().cloned());
                        self.validate_bound(m.span, pname, bound, &params);
                    }
                }
            }
            self.current_impl = Some(im.type_name.clone());
            self.current_type_params = self.impl_type_params_for(im);
            self.current_type_params.extend(m.type_params.clone());
            if !m.type_params.is_empty() {
                // Closure29-d: a generic method may
                // implement a generic trait method; the
                // trait comparison below checks the
                // parameters match (names may differ).
                self.generic_fns
                    .entry(format!("{}${}", im.type_name, m.name))
                    .or_insert_with(|| m.clone());
            }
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
            self.check_drop_signature(
                &im.type_name,
                m,
                &FnSig {
                    params: params.clone(),
                    ret: ret.clone(),
                    is_async: m.is_async,
                },
            );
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
                        | "resize"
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
                "Task" => matches!(m.name.as_str(), "join" | "is_done"),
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
                | "Int128" | "UInt128" | "Float" | "Float32" | "Float16" | "Char" => {
                    num_method(&m.name).is_some()
                }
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
                let has_self = m
                    .params
                    .first()
                    .map(|(n, _, _)| n == "self")
                    .unwrap_or(false);
                self.check_async_params_ex(m.span, &format!("fn {}", m.name), &params, has_self);
            }
            let decl_key = self.method_decl_key(&im.type_name, m);
            sigs.insert(
                decl_key,
                FnSig {
                    params,
                    ret,
                    is_async: m.is_async,
                },
            );
        }

        if let Some(trait_name) = &im.trait_name {
            self.ensure_trait(trait_name);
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
                    self.enrich_assoc_subst(&mut subst);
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
                                // Closure29-d: generic trait
                                // method parameters match by
                                // position (names may differ);
                                // bounds must be identical.
                                if req.type_params.len() != m.type_params.len()
                                    || req
                                        .type_params
                                        .iter()
                                        .zip(m.type_params.iter())
                                        .any(|((_, wb), (_, gb))| wb != gb)
                                {
                                    self.err(
                                        m.span,
                                        "E102",
                                        format!(
                                            "method `{}` does not match trait `{trait_name}`: the trait declares {} type parameter(s) ({}) but the implementation declares {} ({})",
                                            m.name,
                                            req.type_params.len(),
                                            req.type_params
                                                .iter()
                                                .map(|(n, b)| match b {
                                                    Some(b) => format!("{n}: {}", display_bound(b)),
                                                    None => n.clone(),
                                                })
                                                .collect::<Vec<_>>()
                                                .join(", "),
                                            m.type_params.len(),
                                            m.type_params
                                                .iter()
                                                .map(|(n, b)| match b {
                                                    Some(b) => format!("{n}: {}", display_bound(b)),
                                                    None => n.clone(),
                                                })
                                                .collect::<Vec<_>>()
                                                .join(", "),
                                        ),
                                    );
                                }
                                let mut subst = subst.clone();
                                for ((wn, _), (gn, _)) in
                                    req.type_params.iter().zip(m.type_params.iter())
                                {
                                    subst.insert(wn.clone(), Type::Param(gn.clone()));
                                }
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
                                let got = &sigs[&format!("{}${}", im.type_name, m.name)];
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
                                if req.is_pure && !m.is_pure {
                                    self.err(
                                        m.span,
                                        "E102",
                                        format!(
                                            "method `{}` must be declared `pure` to implement trait `{trait_name}`: the trait method is `pure fn {}`",
                                            m.name, req.name
                                        ),
                                    );
                                }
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
                            let inherited = self
                                .trait_method_owner(trait_name, &m.name)
                                .map(|(owner, _, _)| owner);
                            self.err(
                                m.span,
                                "E102",
                                match inherited {
                                    Some(owner) => format!(
                                        "method `{}` belongs to supertrait `{owner}`; implement it in `impl {owner} for {}`",
                                        m.name, im.type_name
                                    ),
                                    None => format!(
                                        "method `{}` is not declared in trait `{trait_name}`; put it in an inherent `impl {}` block",
                                        m.name, im.type_name
                                    ),
                                },
                            );
                        }
                    }
                }
            }
        }

        for m in &im.methods {
            let key = self.method_decl_key(&im.type_name, m);
            let overloaded = im.trait_name.is_none()
                && self
                    .method_overloads
                    .contains_key(&(im.type_name.clone(), m.name.clone()));
            let has_self = m
                .params
                .first()
                .map(|(n, _, _)| n == "self")
                .unwrap_or(false);
            if let Some(sig) = sigs.get(&key).cloned() {
                self.check_overload_duplicate(&im.type_name, m, &key, &sig);
            }
            if overloaded {
                // The plain (owner, method) entry points at
                // the first overload; call resolution picks
                // among all of them by argument types. An
                // entry outside the overload set (a trait
                // impl of the same name) stays a duplicate.
                if let Some((existing, _)) = self
                    .methods
                    .get(&(im.type_name.clone(), m.name.clone()))
                    .cloned()
                {
                    if !self.method_overloads[&(im.type_name.clone(), m.name.clone())]
                        .contains(&existing)
                    {
                        self.err(
                            m.span,
                            "E101",
                            format!("duplicate method `{}::{}`", im.type_name, m.name),
                        );
                    }
                }
                self.methods
                    .entry((im.type_name.clone(), m.name.clone()))
                    .or_insert((key.clone(), has_self));
                self.method_decls
                    .entry((im.type_name.clone(), m.name.clone()))
                    .or_insert_with(|| m.clone());
                self.method_decl_by_key.insert(key.clone(), m.clone());
                if let Some(sig) = sigs.remove(&key) {
                    self.fns.insert(key, sig);
                }
            } else if self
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
                self.method_decl_by_key.insert(key.clone(), m.clone());
                if let Some(sig) = sigs.remove(&key) {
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
            ExprKind::GenericCall(name, _, args) => {
                // Closure24: the reflection
                // type-check wrapper is not a call;
                // its inner result decides constness.
                if name == "$reflect$typecheck" {
                    for a in args {
                        self.check_const_form(a);
                    }
                } else {
                    self.err(e.span, "E102", "const initializer cannot call functions");
                    for a in args {
                        self.check_const_form(a);
                    }
                }
            }
            ExprKind::Lambda { .. } | ExprKind::AsyncLambda { .. } => {
                self.err(e.span, "E102", "const initializer cannot create a closure");
            }
            ExprKind::Await(_) => {
                self.err(e.span, "E204", "const initializer cannot use `await`");
            }
            ExprKind::Defer(_)
            | ExprKind::DeferExpr(_)
            | ExprKind::Select(_)
            | ExprKind::Guard { .. } => {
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
            ExprKind::NamedArg(_, inner) | ExprKind::Spread(inner) => {
                self.err(e.span, "E102", "named argument was not expanded");
                self.check_const_form(inner);
            }
            ExprKind::Try(inner) => {
                self.err(e.span, "E102", "const initializer cannot use `?`");
                self.check_const_form(inner);
            }
            ExprKind::SafeNav(..)
            | ExprKind::Coalesce(..)
            | ExprKind::Pipeline(..)
            | ExprKind::When(..)
            | ExprKind::IfLet(..)
            | ExprKind::Interp(_)
            | ExprKind::SpreadList(_) => {
                self.err(e.span, "E102", "not a constant expression");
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
            let mut calls: Vec<(usize, usize, String)> = Vec::new();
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

    /// `super(args);` as the first statement of a subclass
    /// constructor (associated fn returning the subclass) or
    /// a `&mut Self`/`Self` method: calls the parent class's
    /// associated `new` constructor. Inherited fields not
    /// given in the returned literal take the parent
    /// constructor's values (private parent fields included);
    /// in a method they are assigned into `self`. With no
    /// parent `new`, `super()` means default inherited
    /// initialization.
    fn check_super_call(&mut self, span: Span, args: &[Expr]) -> Type {
        if self.super_pending != Some(span) || self.closure_depth > 0 {
            self.err(
                span,
                "E102",
                "`super(...)` is only allowed as the first statement of a subclass constructor or `&mut Self` method",
            );
            for arg in args {
                self.check_expr(arg, None);
            }
            return Type::Error;
        }
        let Some(current) = self.current_impl.clone() else {
            self.err(
                span,
                "E102",
                "`super(...)` is only allowed inside a subclass; this function is not in a class",
            );
            for arg in args {
                self.check_expr(arg, None);
            }
            return Type::Error;
        };
        let instance = if let Some(tpl) = self.class_templates.get(&current).cloned() {
            let param_args: Vec<Type> = tpl
                .type_params
                .iter()
                .map(|(n, _)| Type::Param(n.clone()))
                .collect();
            match self.instantiate_named(&current, &param_args, span) {
                Type::Named(n) => n,
                _ => current.clone(),
            }
        } else {
            current.clone()
        };
        let parent = self
            .classes
            .get(&instance)
            .and_then(|info| info.parent.clone());
        let Some(parent) = parent else {
            self.err(
                span,
                "E102",
                format!(
                    "class `{}` has no parent class, so there is no `super(...)` constructor to call",
                    Type::Named(instance.clone()).display()
                ),
            );
            for arg in args {
                self.check_expr(arg, None);
            }
            return Type::Error;
        };
        // Context: associated constructor returning this class
        // (or a subclass), or a method that may mutate self.
        let sig = self
            .current_fn_key
            .as_ref()
            .and_then(|k| self.fns.get(k).cloned());
        let has_self = self.current_self_ty.is_some();
        if has_self {
            match &self.current_self_ty {
                Some(Type::Ref(true, _)) | Some(Type::Named(_)) => {}
                _ => {
                    self.err(
                        span,
                        "E102",
                        "`super(...)` reinitializes the inherited fields, so the method must take `self: &mut Self` (or `self: Self`); a `&Self` method cannot",
                    );
                }
            }
        } else if let Some(sig) = &sig {
            let ok_ret = match &sig.ret {
                Type::Named(n) => n == &instance || self.is_subclass(n, &instance),
                _ => false,
            };
            if !ok_ret {
                self.err(
                    span,
                    "E102",
                    format!(
                        "`super(...)` belongs in a constructor returning {}, or a `&mut Self` method; this function returns {}",
                        Type::Named(instance.clone()).display(),
                        sig.ret.display()
                    ),
                );
            }
        }
        // Parent constructor: associated `new` returning the
        // parent (or a subclass of it).
        let ctor = self
            .lookup_method(&parent, "new")
            .and_then(|(declaring, key, has_self)| {
                if has_self {
                    return None;
                }
                let sig = self.fns.get(&key).cloned()?;
                match &sig.ret {
                    Type::Named(n) if n == &parent || self.is_subclass(n, &parent) => {
                        Some((declaring, key, sig))
                    }
                    _ => None,
                }
            });
        match ctor {
            Some((_, _, ctor_sig)) => {
                if args.len() != ctor_sig.params.len() {
                    self.err(
                        span,
                        "E102",
                        format!(
                            "`super(...)` calls `{}::new`, which takes {} argument(s), found {}",
                            Type::Named(parent.clone()).display(),
                            ctor_sig.params.len(),
                            args.len()
                        ),
                    );
                }
                for (arg, pty) in args.iter().zip(ctor_sig.params.iter()) {
                    let pty = pty.clone();
                    self.check_arg(arg, &pty);
                }
                for arg in args.iter().skip(ctor_sig.params.len()) {
                    self.check_expr(arg, None);
                }
                self.super_parent = Some((parent, true));
            }
            None => {
                if !args.is_empty() {
                    self.err(
                        span,
                        "E102",
                        format!(
                            "parent class `{}` has no associated `new` constructor for `super(...)` to call; define `fn new(...) -> {}` in it, or initialize the inherited fields in the literal",
                            Type::Named(parent.clone()).display(),
                            Type::Named(parent.clone()).display()
                        ),
                    );
                }
                for arg in args {
                    self.check_expr(arg, None);
                }
                self.super_parent = Some((parent, false));
            }
        }
        Type::Unit
    }

    /// Closure28-c: is this written type a
    /// `pure fn(...)` closure type?
    fn is_pure_fn_type(ty: &TypeExpr) -> bool {
        matches!(ty, TypeExpr::Generic(name, _, _) if name == "$pure_fn")
    }

    /// Closure28-c: record arguments passed against
    /// `pure fn(...)` parameters of the callee keyed
    /// `key` (args start at parameter `skip`), to be
    /// judged in the purity pass.
    fn note_pure_args(&mut self, key: &str, args: &[Expr], skip: usize) {
        let Some(flags) = self.pure_param_flags.get(key).cloned() else {
            return;
        };
        for (i, arg) in args.iter().enumerate() {
            if flags.get(skip + i).copied().unwrap_or(false) {
                let pure_var = match &arg.kind {
                    ExprKind::Name(name) => {
                        self.lookup(name).map(|v| v.pure_closure).unwrap_or(false)
                    }
                    _ => false,
                };
                self.pending_pure_args.push((arg.clone(), pure_var));
            }
        }
    }

    fn check_pure_block(&mut self, block: &Block, fname: &str, pure_keys: &HashSet<String>) {
        for stmt in &block.stmts {
            self.check_pure_stmt(stmt, fname, pure_keys);
        }
        if let Some(tail) = &block.tail {
            self.check_pure_expr(tail, fname, pure_keys);
        }
    }

    fn check_pure_stmt(&mut self, stmt: &Stmt, fname: &str, pure_keys: &HashSet<String>) {
        match stmt {
            Stmt::Let { value, .. } => self.check_pure_expr(value, fname, pure_keys),
            Stmt::Assign {
                place, value, span, ..
            } => {
                if !matches!(place.kind, ExprKind::Name(_)) {
                    self.err(
                        *span,
                        "E102",
                        format!(
                            "`pure fn {fname}` cannot assign to a field or element; purity means no observable mutation"
                        ),
                    );
                }
                self.check_pure_expr(place, fname, pure_keys);
                self.check_pure_expr(value, fname, pure_keys);
            }
            Stmt::Return(Some(e), _) | Stmt::Expr(e) => self.check_pure_expr(e, fname, pure_keys),
            Stmt::If {
                cond, then, els, ..
            } => {
                self.check_pure_expr(cond, fname, pure_keys);
                self.check_pure_block(then, fname, pure_keys);
                if let Some(els) = els {
                    match &**els {
                        StmtOrBlock::Block(b) => self.check_pure_block(b, fname, pure_keys),
                        StmtOrBlock::If(s) => self.check_pure_stmt(s, fname, pure_keys),
                    }
                }
            }
            Stmt::While { cond, body, .. } => {
                self.check_pure_expr(cond, fname, pure_keys);
                self.check_pure_block(body, fname, pure_keys);
            }
            Stmt::For { from, to, body, .. } => {
                self.check_pure_expr(from, fname, pure_keys);
                self.check_pure_expr(to, fname, pure_keys);
                self.check_pure_block(body, fname, pure_keys);
            }
            Stmt::ForEach { iter, body, .. } => {
                self.check_pure_expr(iter, fname, pure_keys);
                self.check_pure_block(body, fname, pure_keys);
            }
            // Closure24: purity walks every form that
            // can contain a call, not only the common
            // ones — an impure call in a guard-let
            // else block or a match guard is still an
            // effect of the pure function.
            Stmt::GuardLet { value, els, .. } => {
                self.check_pure_expr(value, fname, pure_keys);
                self.check_pure_block(els, fname, pure_keys);
            }
            Stmt::IfLet {
                segs, then, els, ..
            } => {
                for seg in segs {
                    match seg {
                        LetChainSeg::Pattern(_, scrut, _) => {
                            self.check_pure_expr(scrut, fname, pure_keys)
                        }
                        LetChainSeg::Cond(cond) => self.check_pure_expr(cond, fname, pure_keys),
                    }
                }
                self.check_pure_block(then, fname, pure_keys);
                if let Some(els) = els {
                    match &**els {
                        StmtOrBlock::Block(b) => self.check_pure_block(b, fname, pure_keys),
                        StmtOrBlock::If(s) => self.check_pure_stmt(s, fname, pure_keys),
                    }
                }
            }
            Stmt::WhileLet { segs, body, .. } => {
                for seg in segs {
                    match seg {
                        LetChainSeg::Pattern(_, scrut, _) => {
                            self.check_pure_expr(scrut, fname, pure_keys)
                        }
                        LetChainSeg::Cond(cond) => self.check_pure_expr(cond, fname, pure_keys),
                    }
                }
                self.check_pure_block(body, fname, pure_keys);
            }
            Stmt::LetPattern { value, els, .. } => {
                self.check_pure_expr(value, fname, pure_keys);
                if let Some(els) = els {
                    self.check_pure_block(els, fname, pure_keys);
                }
            }
            Stmt::LetTuple { value, .. } => self.check_pure_expr(value, fname, pure_keys),
            Stmt::LocalFn(decl) if decl.is_pure => {
                self.check_pure_block(&decl.body, &decl.name, pure_keys);
            }
            _ => {}
        }
    }

    fn check_pure_expr(&mut self, e: &Expr, fname: &str, pure_keys: &HashSet<String>) {
        match &e.kind {
            ExprKind::Call(callee, args) => {
                match &callee.kind {
                    ExprKind::Name(name) => {
                        let pure_builtin = matches!(
                            name.as_str(),
                            "to_string"
                                | "debug_render"
                                | "class_name"
                                | "class_parent_name"
                                | "class_ancestors"
                                | "class_depth"
                                | "class_id"
                                | "class_is_abstract"
                                | "class_is_final"
                                | "class_is_sealed"
                                | "class_fields"
                                | "class_methods"
                                | "class_traits"
                                | "class_subclasses"
                                | "class_metadata"
                                | "is_a"
                                | "downcast"
                                | "panic"
                                | "assert"
                        ) || conversion_target(name).is_some();
                        // Closure24: purity follows the
                        // overload actually selected at
                        // this call site (recorded during
                        // checking), then the generic
                        // template, then the written name
                        // itself for a single declaration.
                        let selected = self
                            .overload_call_keys
                            .get(&(e.span.line, e.span.col))
                            .cloned()
                            .or_else(|| self.generic_key_for(name));
                        let pure = pure_builtin
                            || self.pure_closure_params.contains(name)
                            || selected
                                .as_deref()
                                .is_some_and(|key| pure_keys.contains(key))
                            || (selected.is_none()
                                && !self.overloads.contains_key(name)
                                && pure_keys.contains(name));
                        if !pure {
                            self.err(
                                e.span,
                                "E102",
                                format!(
                                    "`pure fn {fname}` cannot call `{}`, which is not declared `pure`",
                                    fn_display_name(name)
                                ),
                            );
                        }
                    }
                    ExprKind::Field(_, method) => {
                        // Closure24: the selected method
                        // declaration decides; a pure
                        // overload elsewhere does not
                        // bless this call. Builtin
                        // container/string methods keep
                        // their existing allowance.
                        let selected = self
                            .overload_call_keys
                            .get(&(e.span.line, e.span.col))
                            .cloned();
                        // A selected user method decides
                        // alone: the builtin allowance
                        // (`get`, `len`, ...) must not
                        // bless a user method that happens
                        // to share the name.
                        let pure_method = match &selected {
                            Some(key) => pure_keys.contains(key),
                            None => matches!(
                                method.as_str(),
                                "len"
                                    | "is_empty"
                                    | "get"
                                    | "contains"
                                    | "clone"
                                    | "eq"
                                    | "debug"
                                    | "to_string"
                                    | "slice"
                                    | "starts_with"
                                    | "ends_with"
                                    | "trim"
                                    | "upper"
                                    | "lower"
                            ),
                        };
                        if !pure_method {
                            self.err(
                                e.span,
                                "E102",
                                format!(
                                    "`pure fn {fname}` cannot call method `{method}`, which is not declared `pure`"
                                ),
                            );
                        }
                    }
                    ExprKind::Qualified(parts) => {
                        let key = parts.join("$");
                        let selected = self
                            .overload_call_keys
                            .get(&(e.span.line, e.span.col))
                            .cloned();
                        let pure = selected
                            .as_deref()
                            .is_some_and(|selected| pure_keys.contains(selected))
                            || (selected.is_none() && pure_keys.contains(&key))
                            || matches!(
                                parts.last().map(|s| s.as_str()),
                                Some("Some" | "None" | "Ok" | "Err" | "default")
                            );
                        if !pure {
                            self.err(
                                e.span,
                                "E102",
                                format!(
                                    "`pure fn {fname}` cannot call `{}`, which is not declared `pure`",
                                    parts
                                        .iter()
                                        .map(|part| fn_display_name(part))
                                        .collect::<Vec<_>>()
                                        .join("::")
                                ),
                            );
                        }
                    }
                    _ => self.check_pure_expr(callee, fname, pure_keys),
                }
                for arg in args {
                    self.check_pure_expr(arg, fname, pure_keys);
                }
            }
            ExprKind::GenericCall(name, _, args) => {
                // Closure24: the generic template key
                // decides (a scope-set name resolves to
                // its provider template). The synthetic
                // reflection type-check wrapper is pure.
                let pure = name == "$reflect$typecheck"
                    || self
                        .generic_key_for(name)
                        .is_some_and(|key| pure_keys.contains(&key))
                    || pure_keys.contains(name);
                if !pure {
                    self.err(
                        e.span,
                        "E102",
                        format!(
                            "`pure fn {fname}` cannot call `{}`, which is not declared `pure`",
                            fn_display_name(name)
                        ),
                    );
                }
                for arg in args {
                    self.check_pure_expr(arg, fname, pure_keys);
                }
            }
            ExprKind::Unary(_, inner)
            | ExprKind::Try(inner)
            | ExprKind::Field(inner, _)
            | ExprKind::Await(inner) => {
                if matches!(e.kind, ExprKind::Await(_)) {
                    self.err(e.span, "E102", format!("`pure fn {fname}` cannot `await`"));
                }
                self.check_pure_expr(inner, fname, pure_keys);
            }
            ExprKind::Binary(_, a, b) | ExprKind::Index(a, b) => {
                self.check_pure_expr(a, fname, pure_keys);
                self.check_pure_expr(b, fname, pure_keys);
            }
            ExprKind::If(cond, then, els) => {
                self.check_pure_expr(cond, fname, pure_keys);
                self.check_pure_block(then, fname, pure_keys);
                self.check_pure_block(els, fname, pure_keys);
            }
            ExprKind::Match(scrut, arms) => {
                self.check_pure_expr(scrut, fname, pure_keys);
                for arm in arms {
                    if let Some(guard) = &arm.guard {
                        self.check_pure_expr(guard, fname, pure_keys);
                    }
                    match &arm.body {
                        ArmBody::Expr(e) => self.check_pure_expr(e, fname, pure_keys),
                        ArmBody::Block(b) => self.check_pure_block(b, fname, pure_keys),
                    }
                }
            }
            ExprKind::Block(b) => self.check_pure_block(b, fname, pure_keys),
            ExprKind::ListLit(items) | ExprKind::TupleLit(items) => {
                for item in items {
                    self.check_pure_expr(item, fname, pure_keys);
                }
            }
            ExprKind::StructLit(_, fields) => {
                for (_, v, _) in fields {
                    self.check_pure_expr(v, fname, pure_keys);
                }
            }
            ExprKind::Lambda { body, .. } | ExprKind::AsyncLambda { body, .. } => {
                self.check_pure_expr(body, fname, pure_keys);
            }
            // Closure24: remaining call-bearing forms.
            ExprKind::Name(name) => {
                // Taking an impure function as a value
                // inside a pure function hands the
                // effect to whoever calls it; only a
                // recorded overload selection or a
                // hidden/pinned declaration name (which
                // cannot be a local) is judged here, so
                // ordinary locals are untouched.
                let selected = self
                    .overload_call_keys
                    .get(&(e.span.line, e.span.col))
                    .cloned();
                let judged = selected.or_else(|| {
                    if name.contains("$pin$") || name.starts_with("$scope$") {
                        Some(name.clone())
                    } else {
                        None
                    }
                });
                if let Some(key) = judged {
                    if !pure_keys.contains(&key) {
                        self.err(
                            e.span,
                            "E102",
                            format!(
                                "`pure fn {fname}` cannot take `{}` as a value, which is not declared `pure`",
                                fn_display_name(name)
                            ),
                        );
                    }
                }
            }
            ExprKind::Coalesce(a, b) | ExprKind::Pipeline(a, b) => {
                self.check_pure_expr(a, fname, pure_keys);
                self.check_pure_expr(b, fname, pure_keys);
            }
            ExprKind::When(scrut, arms) => {
                self.check_pure_expr(scrut, fname, pure_keys);
                for arm in arms {
                    if let Some(guard) = &arm.guard {
                        self.check_pure_expr(guard, fname, pure_keys);
                    }
                    match &arm.body {
                        ArmBody::Expr(body) => self.check_pure_expr(body, fname, pure_keys),
                        ArmBody::Block(block) => self.check_pure_block(block, fname, pure_keys),
                    }
                }
            }
            ExprKind::IfLet(segs, then, els) => {
                for seg in segs {
                    match seg {
                        LetChainSeg::Pattern(_, scrut, _) => {
                            self.check_pure_expr(scrut, fname, pure_keys)
                        }
                        LetChainSeg::Cond(cond) => self.check_pure_expr(cond, fname, pure_keys),
                    }
                }
                self.check_pure_block(then, fname, pure_keys);
                self.check_pure_block(els, fname, pure_keys);
            }
            ExprKind::Guard { cond, els } => {
                self.check_pure_expr(cond, fname, pure_keys);
                self.check_pure_block(els, fname, pure_keys);
            }
            ExprKind::Defer(block) => self.check_pure_block(block, fname, pure_keys),
            ExprKind::DeferExpr(inner)
            | ExprKind::Spread(inner)
            | ExprKind::Yield(inner)
            | ExprKind::YieldFrom(inner) => self.check_pure_expr(inner, fname, pure_keys),
            ExprKind::NamedArg(_, value) => self.check_pure_expr(value, fname, pure_keys),
            ExprKind::SpreadList(items) => {
                for item in items {
                    self.check_pure_expr(item, fname, pure_keys);
                }
            }
            ExprKind::Interp(segs) => {
                for seg in segs {
                    if let InterpSeg::Expr(inner) = seg {
                        self.check_pure_expr(inner, fname, pure_keys);
                    }
                }
            }
            ExprKind::Select(arms) => {
                self.err(
                    e.span,
                    "E102",
                    format!(
                        "`pure fn {fname}` cannot `select` on channels; purity means no observable communication"
                    ),
                );
                for arm in arms {
                    match &arm.kind {
                        SelectArmKind::Recv { channel, .. } => {
                            self.check_pure_expr(channel, fname, pure_keys)
                        }
                        SelectArmKind::Send { channel, value, .. } => {
                            self.check_pure_expr(channel, fname, pure_keys);
                            self.check_pure_expr(value, fname, pure_keys);
                        }
                        SelectArmKind::Timeout(timeout) => {
                            self.check_pure_expr(timeout, fname, pure_keys)
                        }
                        SelectArmKind::Default => {}
                    }
                    self.check_pure_block(&arm.body, fname, pure_keys);
                }
            }
            ExprKind::SafeNav(recv, method, args) => {
                self.check_pure_expr(recv, fname, pure_keys);
                if let Some(args) = args {
                    let selected = self
                        .overload_call_keys
                        .get(&(e.span.line, e.span.col))
                        .cloned();
                    let pure_method = match &selected {
                        Some(key) => pure_keys.contains(key),
                        None => matches!(
                            method.as_str(),
                            "len"
                                | "is_empty"
                                | "get"
                                | "contains"
                                | "clone"
                                | "eq"
                                | "debug"
                                | "to_string"
                                | "slice"
                                | "starts_with"
                                | "ends_with"
                                | "trim"
                                | "upper"
                                | "lower"
                        ),
                    };
                    if !pure_method {
                        self.err(
                            e.span,
                            "E102",
                            format!(
                                "`pure fn {fname}` cannot call method `{method}`, which is not declared `pure`"
                            ),
                        );
                    }
                    for arg in args {
                        self.check_pure_expr(arg, fname, pure_keys);
                    }
                }
            }
            ExprKind::MacroCall(_, args) => {
                for arg in args {
                    self.check_pure_expr(arg, fname, pure_keys);
                }
            }
            _ => {}
        }
    }

    fn check_tailrec_block(&mut self, block: &Block, fname: &str, tail: bool) {
        for stmt in &block.stmts {
            self.check_tailrec_stmt(stmt, fname);
        }
        if let Some(t) = &block.tail {
            self.check_tailrec_expr(t, fname, tail);
        }
    }

    fn check_tailrec_stmt(&mut self, stmt: &Stmt, fname: &str) {
        match stmt {
            Stmt::Return(Some(e), _) => self.check_tailrec_expr(e, fname, true),
            Stmt::Expr(e) => self.check_tailrec_expr(e, fname, false),
            Stmt::Let { value, .. } => self.check_tailrec_expr(value, fname, false),
            Stmt::Assign { place, value, .. } => {
                self.check_tailrec_expr(place, fname, false);
                self.check_tailrec_expr(value, fname, false);
            }
            Stmt::If {
                cond, then, els, ..
            } => {
                self.check_tailrec_expr(cond, fname, false);
                self.check_tailrec_block(then, fname, false);
                if let Some(els) = els {
                    match &**els {
                        StmtOrBlock::Block(b) => self.check_tailrec_block(b, fname, false),
                        StmtOrBlock::If(s) => self.check_tailrec_stmt(s, fname),
                    }
                }
            }
            Stmt::While { cond, body, .. } => {
                self.check_tailrec_expr(cond, fname, false);
                self.check_tailrec_block(body, fname, false);
            }
            Stmt::For { from, to, body, .. } => {
                self.check_tailrec_expr(from, fname, false);
                self.check_tailrec_expr(to, fname, false);
                self.check_tailrec_block(body, fname, false);
            }
            Stmt::ForEach { iter, body, .. } => {
                self.check_tailrec_expr(iter, fname, false);
                self.check_tailrec_block(body, fname, false);
            }
            _ => {}
        }
    }

    fn check_tailrec_expr(&mut self, e: &Expr, fname: &str, tail: bool) {
        match &e.kind {
            ExprKind::Call(callee, args) => {
                if matches!(&callee.kind, ExprKind::Name(n) if fn_base_name(n) == fname) && !tail {
                    self.err(
                        e.span,
                        "E102",
                        format!(
                            "`tailrec fn {fname}` must call itself only in tail position (the returned value, or an `if`/`match` arm that is returned)"
                        ),
                    );
                }
                for arg in args {
                    self.check_tailrec_expr(arg, fname, false);
                }
            }
            ExprKind::GenericCall(_, _, args) => {
                for arg in args {
                    self.check_tailrec_expr(arg, fname, false);
                }
            }
            ExprKind::Unary(_, inner)
            | ExprKind::Try(inner)
            | ExprKind::Field(inner, _)
            | ExprKind::Await(inner) => self.check_tailrec_expr(inner, fname, false),
            ExprKind::Binary(_, a, b) | ExprKind::Index(a, b) => {
                self.check_tailrec_expr(a, fname, false);
                self.check_tailrec_expr(b, fname, false);
            }
            ExprKind::If(cond, then, els) => {
                self.check_tailrec_expr(cond, fname, false);
                self.check_tailrec_block(then, fname, tail);
                self.check_tailrec_block(els, fname, tail);
            }
            ExprKind::Match(scrut, arms) => {
                self.check_tailrec_expr(scrut, fname, false);
                for arm in arms {
                    match &arm.body {
                        ArmBody::Expr(e) => self.check_tailrec_expr(e, fname, tail),
                        ArmBody::Block(b) => self.check_tailrec_block(b, fname, tail),
                    }
                }
            }
            ExprKind::Block(b) => self.check_tailrec_block(b, fname, tail),
            ExprKind::ListLit(items) | ExprKind::TupleLit(items) => {
                for item in items {
                    self.check_tailrec_expr(item, fname, false);
                }
            }
            ExprKind::StructLit(_, fields) => {
                for (_, v, _) in fields {
                    self.check_tailrec_expr(v, fname, false);
                }
            }
            _ => {}
        }
    }

    fn check_fn_as(&mut self, f: &FnDecl, key: &str) {
        let sig = self.fns.get(key).cloned().unwrap_or(FnSig {
            params: Vec::new(),
            ret: Type::Error,
            is_async: f.is_async,
        });
        let saved_key = self.current_fn_key.replace(key.to_string());
        // Closure16-e: deprecated types in the signature.
        for (_, ty, _) in &f.params {
            self.check_deprecated_in_type(ty);
        }
        self.check_deprecated_in_type(&f.ret);
        let saved_super_pending = std::mem::replace(
            &mut self.super_pending,
            match f.body.stmts.first() {
                Some(Stmt::Expr(e)) => match &e.kind {
                    ExprKind::Call(callee, _) => match &callee.kind {
                        ExprKind::Name(n) if n == "super" => Some(e.span),
                        _ => None,
                    },
                    _ => None,
                },
                _ => None,
            },
        );
        let saved_super_parent = std::mem::take(&mut self.super_parent);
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
        for ((pname, pwritten, pspan), pty) in f.params.iter().zip(sig.params.iter()) {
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
                    pure_closure: Self::is_pure_fn_type(pwritten),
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
        self.super_pending = saved_super_pending;
        self.super_parent = saved_super_parent;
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
        // A lazy cache field is interior-mutable by
        // construction: the synthesized getter fills it
        // through `&self` exactly once. User code cannot
        // write a `$lazy$` name, so this cannot be forged.
        {
            let mut cur = base;
            loop {
                match &cur.kind {
                    ExprKind::Field(inner, field) => {
                        if field.starts_with("$lazy$") {
                            return;
                        }
                        cur = inner;
                    }
                    ExprKind::Index(inner, _) => cur = inner,
                    _ => break,
                }
            }
        }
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

    /// Closure49-a: suggestion suffixes for unknown
    /// name/function/type diagnostics.
    fn name_hint(&self, name: &str) -> String {
        suggestion_suffix(
            name,
            self.scopes
                .iter()
                .flat_map(|s| s.keys().map(|k| k.as_str()))
                .chain(self.consts.keys().map(|k| k.as_str())),
        )
    }

    fn fn_hint(&self, name: &str) -> String {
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
        ];
        let shown: Vec<String> = self
            .fns
            .keys()
            .chain(self.generic_fns.keys())
            .map(|k| fn_display_name(k))
            .collect();
        suggestion_suffix(
            name,
            shown
                .iter()
                .map(|k| k.as_str())
                .chain(BUILTINS.iter().copied()),
        )
    }

    fn type_hint(&self, name: &str) -> String {
        const BUILTINS: &[&str] = &[
            "Int", "Int8", "Int16", "Int32", "Int64", "Int128", "Byte", "UInt16", "UInt32",
            "UInt64", "UInt128", "Float", "Float16", "Float32", "Float64", "Bool", "Char",
            "String", "Unit", "List", "Option", "Result", "Bytes", "Never",
        ];
        suggestion_suffix(
            name,
            self.structs
                .keys()
                .chain(self.enums.keys())
                .chain(self.classes.keys())
                .chain(self.alias_decls.keys())
                .chain(self.struct_templates.keys())
                .chain(self.enum_templates.keys())
                .chain(self.class_templates.keys())
                .map(|k| k.as_str())
                .chain(BUILTINS.iter().copied()),
        )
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

    /// Moved-state snapshot, one map per scope (by scope index).
    /// Keying by name alone was unsound: a closure capture (or any
    /// shadowing binding) shares the outer variable's name, so a
    /// loop/match/select snapshot taken inside the closure restored
    /// the capture's `moved=false` over the outer variable's
    /// `moved=true`. That let a non-Copy heap value be captured by
    /// several spawned tasks and used afterwards — an unsynchronized
    /// data race the ownership rules exist to prevent.
    fn snapshot_moved(&self) -> Vec<HashMap<String, bool>> {
        self.scopes
            .iter()
            .map(|scope| {
                scope
                    .iter()
                    .map(|(name, v)| (name.clone(), v.moved))
                    .collect()
            })
            .collect()
    }

    fn restore_moved(&mut self, snap: &[HashMap<String, bool>]) {
        for (idx, scope) in self.scopes.iter_mut().enumerate() {
            if let Some(map) = snap.get(idx) {
                for (name, v) in scope.iter_mut() {
                    if let Some(m) = map.get(name) {
                        v.moved = *m;
                    }
                }
            }
        }
    }

    fn merge_moved(&mut self, a: &[HashMap<String, bool>], b: &[HashMap<String, bool>]) {
        for (idx, scope) in self.scopes.iter_mut().enumerate() {
            for (name, v) in scope.iter_mut() {
                let ma = a
                    .get(idx)
                    .and_then(|map| map.get(name))
                    .copied()
                    .unwrap_or(v.moved);
                let mb = b
                    .get(idx)
                    .and_then(|map| map.get(name))
                    .copied()
                    .unwrap_or(v.moved);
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

    /// `select { v = ch.recv() => { ... } ch.send(x) => { ... }
    /// timeout(ms) => { ... } default => { ... } }`: exactly one
    /// arm runs. A recv binding is `Option<T>` (`None` = closed
    /// and drained); a send binding is `Result<Unit, T>`
    /// (`Err(value)` = closed, value returned). Arms are polled
    /// in written order (deterministic priority, not random).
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
                SelectArmKind::Send { channel, value, .. } => {
                    let ct = self.check_expr_borrowed(channel);
                    let elem = match ct.deref() {
                        Type::Named(name) => match Self::channel_elem(&name) {
                            Some(elem) => elem,
                            None => {
                                self.err(
                                    channel.span,
                                    "E102",
                                    format!(
                                        "select arm must send to a `Channel<T>`, found {}",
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
                                    "select arm must send to a `Channel<T>`, found {}",
                                    other.display()
                                ),
                            );
                            Type::Error
                        }
                    };
                    // The value is evaluated once on entry and
                    // moves into the select, whichever arm wins.
                    let vt = self.check_expr(value, Some(&elem));
                    self.expect_type(value.span, &elem, &vt, "select send value");
                    binding_tys.push(Some(Type::Result(Box::new(Type::Unit), Box::new(elem))));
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
        let mut merged: Option<Vec<HashMap<String, bool>>> = None;
        for (arm, binding_ty) in arms.iter().zip(binding_tys.iter()) {
            self.restore_moved(&before);
            self.scopes.push(HashMap::new());
            let arm_binding = match &arm.kind {
                SelectArmKind::Recv { binding, .. } | SelectArmKind::Send { binding, .. } => {
                    binding
                }
                _ => &None,
            };
            if let (Some(name), Some(ty)) = (arm_binding, binding_ty) {
                self.declare(
                    name,
                    VarInfo {
                        ty: ty.clone(),
                        mutable: false,
                        moved: false,
                        borrow_of: Vec::new(),
                        captured: false,
                        pure_closure: false,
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
                    for (idx, scope) in after.into_iter().enumerate() {
                        if idx >= m.len() {
                            m.push(HashMap::new());
                        }
                        for (name, moved) in scope {
                            let entry = m[idx].entry(name).or_insert(false);
                            *entry = *entry || moved;
                        }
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
                // Closure28-c: `let f: pure fn(...) = v`
                // judges v as a pure closure value.
                let pure_let = ty.as_ref().map(Self::is_pure_fn_type).unwrap_or(false);
                if pure_let {
                    let pure_var = match &value.kind {
                        ExprKind::Name(name) => {
                            self.lookup(name).map(|v| v.pure_closure).unwrap_or(false)
                        }
                        _ => false,
                    };
                    self.pending_pure_args.push((value.clone(), pure_var));
                }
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
                        pure_closure: pure_let,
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
                let place_ty =
                    self.check_place(place, *span, compound.is_some(), self.guess_type(value));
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
                // Closure17-e: compound assignment on a user
                // type goes through the operator method, like
                // the binary operator (`place += v` is
                // `place = place.add(v)` with the place
                // evaluated once). The method must take
                // `self: &Self` — a by-value or `&mut Self`
                // receiver would consume or alias the old
                // value that the store then drops — and return
                // the place type. Anything else keeps the
                // guidance to write the binary form out.
                let compound_op: Option<(String, String, FnSig)> = match compound {
                    Some(op) => match place_ty.deref() {
                        Type::Named(owner) => operator_method_name(*op)
                            .and_then(|method| {
                                self.method_sig_for_args(&owner, method, &[self.guess_type(value)])
                                    .map(|(decl, sig, _)| (decl, method.to_string(), sig))
                            })
                            .filter(|(_, _, sig)| sig.params.len() == 2),
                        // Closure18-e: compound assignment
                        // through a trait bound on `T`.
                        Type::Param(pname) => operator_method_name(*op)
                            .and_then(|method| {
                                self.bound_operator_sig(&pname, method)
                                    .map(|sig| (pname.clone(), method.to_string(), sig))
                            })
                            .filter(|(_, _, sig)| sig.params.len() == 2),
                        // Closure20-e: compound assignment
                        // through `dyn Trait`.
                        Type::Dyn(trait_name, _dyn_binds) => operator_method_name(*op)
                            .and_then(|method| {
                                self.dyn_operator_sig(&trait_name, &_dyn_binds, method)
                                    .map(|sig| (trait_name.clone(), method.to_string(), sig))
                            })
                            .filter(|(_, _, sig)| sig.params.len() == 2 && !sig.is_async),
                        _ => None,
                    },
                    None => None,
                };
                if let (Some(op), Some((decl_owner, method, sig))) = (compound, &compound_op) {
                    let base = place_ty.deref();
                    let receiver_ok = matches!(
                        sig.params.first(),
                        Some(Type::Ref(false, inner))
                            if matches!(&**inner, Type::Named(n)
                                if Self::base_owner_name(n)
                                    == Self::base_owner_name(
                                        match &base { Type::Named(o) => o, _ => "" }))
                                || matches!(&**inner, Type::Param(n)
                                    if matches!(&base, Type::Param(o) if n == o))
                                || matches!(&**inner, Type::Dyn(n, _)
                                    if matches!(&base, Type::Dyn(o, _) if n == o))
                    );
                    let ret_ok = sig.ret == base
                        || matches!(&sig.ret, Type::Named(n)
                            if matches!(&base, Type::Named(o)
                                if Self::base_owner_name(n) == Self::base_owner_name(o)));
                    if sig.is_async || !receiver_ok || !ret_ok {
                        self.err(
                            *span,
                            "E102",
                            format!(
                                "compound assignment `{}` needs `fn {method}(self: &Self, ...) -> {}` on {}; write the binary form out instead",
                                op.symbol(),
                                base.display(),
                                base.display()
                            ),
                        );
                    }
                    self.check_deprecated(
                        *span,
                        &format!("{decl_owner}${method}"),
                        &format!("method `{decl_owner}::{method}`"),
                    );
                    let expected = sig.params[1].deref();
                    let got = self.check_expr(value, Some(&expected));
                    self.expect_type(value.span, &expected, &got.deref(), "assignment");
                } else if compound.is_some() {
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
                    let ok = compound_op.is_some()
                        || match op {
                            BinOp::Add => base.is_numeric() || base == Type::Str,
                            BinOp::Sub | BinOp::Mul | BinOp::Div | BinOp::Mod => base.is_numeric(),
                            BinOp::BitAnd
                            | BinOp::BitOr
                            | BinOp::BitXor
                            | BinOp::Shl
                            | BinOp::Shr => base.is_integer(),
                            _ => false,
                        };
                    if !ok && base != Type::Error {
                        let hint = match (&base, operator_method_name(*op)) {
                            (Type::Named(_), Some(method)) => format!(
                                "; define `fn {method}(self: &Self, other: &Self) -> {}` to enable it",
                                base.display()
                            ),
                            _ => String::new(),
                        };
                        self.err(
                            *span,
                            "E102",
                            format!(
                                "compound assignment `{}` is not defined for {}{hint}",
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
                            pure_closure: false,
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
                    Type::List(e) | Type::Array(e, _) => *e,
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
                            pure_closure: false,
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
                                        pure_closure: false,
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
            Stmt::GuardLet { .. }
            | Stmt::IfLet { .. }
            | Stmt::WhileLet { .. }
            | Stmt::LetPattern { .. }
            | Stmt::LocalFn(_) => {
                self.err(
                    crate::diag::Span::default(),
                    "E205",
                    "formatter-only form reached the checker",
                );
            }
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

    fn check_place(
        &mut self,
        place: &Expr,
        span: Span,
        compound: bool,
        value_guess: Option<Type>,
    ) -> Type {
        match &place.kind {
            ExprKind::Qualified(parts) if parts.len() == 2 => {
                if let Some((_, _, ty, _)) = self
                    .static_fields
                    .iter()
                    .find(|(o, f, _, _)| o == &parts[0] && f == &parts[1])
                    .cloned()
                {
                    return ty;
                }
                self.err(
                    span,
                    "E101",
                    format!("unknown static field `{}::{}`", parts[0], parts[1]),
                );
                Type::Error
            }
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
                        let hint = self.name_hint(name);
                        self.err(span, "E101", format!("unknown name `{name}`{hint}"));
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
                // Closure17-e: index assignment on a user
                // type calls `set` (`g[i] = v` is
                // `g.set(i, v)`, base and index evaluated
                // once), mirroring index reads through `get`.
                // The index and value types are the method's,
                // so key types other than Int work. Compound
                // assignment additionally needs `get` returning
                // the value type `set` takes.
                // Closure19-e: the same through a trait
                // bound on a type parameter (`g[i] = v` is
                // `g.set(i, v)` when the bound declares
                // `set`); the bound signature has `Self`
                // substituted by the parameter.
                let set_candidate: Option<(Option<String>, FnSig)> = match bt.deref() {
                    Type::Named(owner) => self
                        .method_sig_for_args(
                            &owner,
                            "set",
                            &[self.guess_type(idx), value_guess.clone()],
                        )
                        .map(|(decl, sig, _)| (Some(decl), sig)),
                    Type::Param(pname) => self
                        .bound_operator_sig(&pname, "set")
                        .map(|sig| (None, sig)),
                    // Closure20-e: index assignment
                    // through `dyn Trait` (`g[i] = v` is
                    // the trait object's `set`).
                    Type::Dyn(trait_name, _dyn_binds) => self
                        .dyn_operator_sig(&trait_name, &_dyn_binds, "set")
                        .filter(|sig| !sig.is_async)
                        .map(|sig| (None, sig)),
                    _ => None,
                };
                if let Some((decl_owner, sig)) = set_candidate {
                    let base_deref = bt.deref();
                    let receiver_ok = matches!(
                        sig.params.first(),
                        Some(Type::Ref(true, inner))
                            if matches!(&**inner, Type::Named(n)
                                if matches!(&base_deref, Type::Named(owner)
                                    if Self::base_owner_name(n)
                                        == Self::base_owner_name(owner)))
                                || matches!(&**inner, Type::Param(n)
                                    if matches!(&base_deref, Type::Param(o) if n == o))
                                || matches!(&**inner, Type::Dyn(n, _)
                                    if matches!(&base_deref, Type::Dyn(o, _) if n == o))
                    );
                    if sig.params.len() != 3
                        || sig.is_async
                        || !receiver_ok
                        || sig.ret != Type::Unit
                    {
                        self.err(
                            span,
                            "E102",
                            format!(
                                "index assignment on {} needs `fn set(self: &mut Self, index, value) -> Unit`",
                                bt.deref().display()
                            ),
                        );
                        self.check_expr(idx, None);
                        return Type::Error;
                    }
                    if let Some(decl_owner) = &decl_owner {
                        self.check_deprecated(
                            span,
                            &format!("{decl_owner}$set"),
                            &format!("method `{decl_owner}::set`"),
                        );
                    }
                    let idx_ty = sig.params[1].deref();
                    let it = self.check_expr(idx, Some(&idx_ty));
                    self.expect_type(idx.span, &idx_ty, &it.deref(), "index");
                    let value_ty = sig.params[2].deref();
                    if compound {
                        let get_candidate: Option<(Option<String>, FnSig)> = match bt.deref() {
                            Type::Named(owner) => self
                                .method_sig_for_args(&owner, "get", &[Some(idx_ty.clone())])
                                .map(|(decl, sig, _)| (Some(decl), sig)),
                            Type::Param(pname) => self
                                .bound_operator_sig(&pname, "get")
                                .map(|sig| (None, sig)),
                            Type::Dyn(trait_name, _dyn_binds) => self
                                .dyn_operator_sig(&trait_name, &_dyn_binds, "get")
                                .filter(|sig| !sig.is_async)
                                .map(|sig| (None, sig)),
                            _ => None,
                        };
                        match get_candidate {
                            Some((get_decl, get_sig))
                                if get_sig.params.len() == 2
                                    && !get_sig.is_async
                                    && get_sig.params[1].deref() == idx_ty
                                    && get_sig.ret == value_ty =>
                            {
                                if let Some(get_decl) = &get_decl {
                                    self.check_deprecated(
                                        span,
                                        &format!("{get_decl}$get"),
                                        &format!("method `{get_decl}::get`"),
                                    );
                                }
                            }
                            _ => {
                                self.err(
                                    span,
                                    "E102",
                                    format!(
                                        "compound assignment through an index of {} needs `fn get(self: &Self, {}) -> {}` beside `set`",
                                        bt.deref().display(),
                                        idx_ty.display(),
                                        value_ty.display()
                                    ),
                                );
                            }
                        }
                    }
                    return value_ty;
                }
                let it = self.check_expr(idx, Some(&Type::Int));
                self.expect_type(idx.span, &Type::Int, &it, "index");
                match bt.deref() {
                    Type::List(elem) | Type::Array(elem, _) => *elem,
                    Type::Error => Type::Error,
                    other => {
                        let hint = if matches!(other, Type::Named(_)) {
                            "; define `fn set(self: &mut Self, index, value) -> Unit` to enable index assignment"
                        } else if matches!(other, Type::Param(_)) {
                            "; add a trait bound declaring `fn set(self: &mut Self, index, value) -> Unit` to enable index assignment"
                        } else if matches!(other, Type::Dyn(..)) {
                            "; the trait must declare `fn set(self: &mut Self, index, value) -> Unit` to enable index assignment through `dyn`"
                        } else {
                            ""
                        };
                        self.err(
                            span,
                            "E102",
                            format!("cannot index {}{hint}", other.display()),
                        );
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
                // Plain structs are not in the class table;
                // their declaring owner is the struct itself.
                let declaring = match self.lookup_field(&owner, field) {
                    Some((declaring, finfo)) => {
                        self.check_visibility(
                            span,
                            finfo.vis,
                            &declaring,
                            &format!("field `{field}`"),
                        );
                        Some(declaring)
                    }
                    None if self.structs.contains_key(&owner) => Some(owner.clone()),
                    None => None,
                };
                if let Some(declaring) = declaring {
                    // Closure16-e: deprecated field read/write.
                    // `declaring` may be a generic instance
                    // (`Box$Int`); the meta key uses the
                    // template name, so try both.
                    let base_owner = declaring.split('$').next().unwrap_or(&declaring);
                    self.check_deprecated(
                        span,
                        &format!("{declaring}$field${field}"),
                        &format!("field `{field}` of `{}`", declaring.replace('$', "::")),
                    );
                    if base_owner != declaring {
                        self.check_deprecated(
                            span,
                            &format!("{base_owner}$field${field}"),
                            &format!("field `{field}` of `{base_owner}`"),
                        );
                    }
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
                    let hint = suggestion_suffix(
                        field,
                        self.structs[&name].fields.iter().map(|(n, _)| n.as_str()),
                    );
                    self.err(
                        span,
                        "E101",
                        format!("struct `{name}` has no field or property `{field}`{hint}"),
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
            // Closure16-e: implementing a deprecated trait.
            if let Some(trait_name) = &im.trait_name {
                let base = trait_name.split('$').next().unwrap_or(trait_name);
                let saved = self.current_fn_key.clone();
                if saved.is_none() {
                    self.current_fn_key = Some(String::new());
                }
                self.check_deprecated_type(im.span, base);
                self.current_fn_key = saved;
            }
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
                if let Some(Type::Named(owner)) = self.guess_type(base).map(|t| t.deref()) {
                    if self.lookup_method(&owner, "get").is_some() {
                        return self.check_method(
                            e.span,
                            base,
                            "get",
                            std::slice::from_ref(idx.as_ref()),
                            false,
                        );
                    }
                }
                // Closure19-e: index read through a trait
                // bound (`g[i]` is `g.get(i)` when the bound
                // declares `get`); check_method's bound path
                // validates receiver and index types, and
                // monomorphisation resolves the concrete
                // implementation in YIR.
                if let Some(Type::Param(pname)) = self.guess_type(base).map(|t| t.deref()) {
                    if self
                        .bound_operator_sig(&pname, "get")
                        .map(|sig| sig.params.len() == 2 && !sig.is_async)
                        .unwrap_or(false)
                    {
                        return self.check_method(
                            e.span,
                            base,
                            "get",
                            std::slice::from_ref(idx.as_ref()),
                            false,
                        );
                    }
                }
                // Closure20-e: index read through
                // `dyn Trait` (`g[i]` is `g.get(i)`);
                // check_method's dyn path validates the
                // receiver and index types.
                if let Some(Type::Dyn(trait_name, _dyn_binds)) =
                    self.guess_type(base).map(|t| t.deref())
                {
                    if self
                        .dyn_operator_sig(&trait_name, &_dyn_binds, "get")
                        .map(|sig| sig.params.len() == 2 && !sig.is_async)
                        .unwrap_or(false)
                    {
                        return self.check_method(
                            e.span,
                            base,
                            "get",
                            std::slice::from_ref(idx.as_ref()),
                            false,
                        );
                    }
                }
                let bt = self.check_expr_borrowed(base);
                let it = self.check_expr(idx, Some(&Type::Int));
                self.expect_type(idx.span, &Type::Int, &it, "index");
                match bt.deref() {
                    Type::List(elem) | Type::Array(elem, _) => *elem,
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
                if self.lookup(name).is_none()
                    && self.fns.contains_key(name)
                    && !self.overloads.contains_key(name)
                {
                    self.check_deprecated(
                        e.span,
                        name,
                        &format!("function `{}`", fn_display_name(name)),
                    );
                }
                if self.lookup(name).is_none() {
                    if let Some(Type::Fn(exp_async, params, ret)) = expected {
                        // Overloaded name as a value: choose
                        // the overload whose signature matches
                        // the expected function type.
                        if let Some(keys) = self.overloads.get(name).cloned() {
                            let want = Type::Fn(*exp_async, params.clone(), ret.clone());
                            let matches: Vec<String> = keys
                                .into_iter()
                                .filter(|k| {
                                    self.fns
                                        .get(k)
                                        .map(|sig| {
                                            sig.is_async == *exp_async
                                                && sig.params == *params
                                                && sig.ret == **ret
                                        })
                                        .unwrap_or(false)
                                })
                                .collect();
                            if matches.len() == 1 {
                                self.check_deprecated(
                                    e.span,
                                    &matches[0],
                                    &format!("function `{}`", fn_display_name(name)),
                                );
                                self.overload_call_keys
                                    .insert((e.span.line, e.span.col), matches[0].clone());
                                return want;
                            }
                            self.err(
                                e.span,
                                "E102",
                                format!(
                                    "no overload of `{}` matches the expected function type {}; annotate with a matching fn type",
                                    fn_display_name(name),
                                    want.display()
                                ),
                            );
                            return Type::Error;
                        }
                        if let Some(sig) = self.fns.get(name).cloned() {
                            if self.generic_fns.contains_key(name) {
                                self.err(
                                    e.span,
                                    "E102",
                                    format!(
                                        "generic function `{}` cannot be used as a value",
                                        fn_display_name(name)
                                    ),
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
            ExprKind::Defer(_) | ExprKind::DeferExpr(_) => {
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
            ExprKind::NamedArg(_, inner) | ExprKind::Spread(inner) => {
                self.err(e.span, "E102", "named argument was not expanded");
                self.check_expr(inner, expected)
            }
            ExprKind::Qualified(parts) => {
                self.check_qualified(e.span, parts, &[], expected, discarded)
            }
            ExprKind::Unary(op, inner) => self.check_unary(e.span, *op, inner, expected),
            ExprKind::Binary(op, lhs, rhs) => self.check_binary(e.span, *op, lhs, rhs),
            ExprKind::Call(callee, args) => {
                self.check_call(e.span, callee, args, expected, discarded)
            }
            ExprKind::GenericCall(name, type_args, args) => {
                if name == "$reflect$typecheck" {
                    // Closure24: reflection type
                    // arguments are type-checked in the
                    // current type-parameter scope
                    // (unknown type, nested unknown,
                    // wrong nested arity all diagnose
                    // through `resolve_type`); the
                    // reflection result itself is the
                    // inner expression.
                    for ty in type_args {
                        self.resolve_type(ty);
                    }
                    return match args.first() {
                        Some(inner) => self.check_expr(inner, expected),
                        None => Type::Error,
                    };
                }
                if name == "$spread_concat" {
                    // `[a, ...list, b]` segment concatenation.
                    let elem = match expected {
                        Some(Type::List(elem)) => (**elem).clone(),
                        _ => args
                            .iter()
                            .find_map(|a| match self.guess_type(a) {
                                Some(Type::List(elem)) => Some(*elem),
                                _ => None,
                            })
                            .unwrap_or(Type::Error),
                    };
                    let list_ty = Type::List(Box::new(elem.clone()));
                    for arg in args {
                        let got = self.check_expr(arg, Some(&list_ty));
                        self.expect_type(arg.span, &list_ty, &got, "spread list");
                    }
                    return list_ty;
                }
                if let Some(method) = name.strip_prefix("$method$") {
                    let tys: Vec<Type> = type_args.iter().map(|t| self.resolve_type(t)).collect();
                    if args.is_empty() {
                        return Type::Error;
                    }
                    return self.check_method_ex(
                        e.span,
                        &args[0],
                        method,
                        &args[1..],
                        discarded,
                        expected,
                        Some(tys),
                    );
                }
                let tys: Vec<Type> = type_args.iter().map(|t| self.resolve_type(t)).collect();
                self.check_generic_call(e.span, name, Some(tys), args, expected, discarded)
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
                // A type-parameter field read through a borrow
                // clones (YIR deep-clones the concrete value),
                // exactly like indexing a `List<T>` element:
                // `fn get(self: &Self) -> T { return self.value; }`
                // is sound for every instantiation.
                if !self.is_copy(&ft) && !matches!(ft, Type::Param(_)) {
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
                if !self.is_copy(&ft) && !matches!(ft, Type::Param(_)) && blocker.is_none() {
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
                if let Some(Type::Named(owner)) = self.guess_type(base).map(|t| t.deref()) {
                    if self.lookup_method(&owner, "get").is_some() {
                        return self.check_method(
                            e.span,
                            base,
                            "get",
                            std::slice::from_ref(idx.as_ref()),
                            false,
                        );
                    }
                }
                // Closure19-e: index read through a trait
                // bound (`g[i]` is `g.get(i)` when the bound
                // declares `get`); check_method's bound path
                // validates receiver and index types, and
                // monomorphisation resolves the concrete
                // implementation in YIR.
                if let Some(Type::Param(pname)) = self.guess_type(base).map(|t| t.deref()) {
                    if self
                        .bound_operator_sig(&pname, "get")
                        .map(|sig| sig.params.len() == 2 && !sig.is_async)
                        .unwrap_or(false)
                    {
                        return self.check_method(
                            e.span,
                            base,
                            "get",
                            std::slice::from_ref(idx.as_ref()),
                            false,
                        );
                    }
                }
                // Closure20-e: index read through
                // `dyn Trait` (`g[i]` is `g.get(i)`);
                // check_method's dyn path validates the
                // receiver and index types.
                if let Some(Type::Dyn(trait_name, _dyn_binds)) =
                    self.guess_type(base).map(|t| t.deref())
                {
                    if self
                        .dyn_operator_sig(&trait_name, &_dyn_binds, "get")
                        .map(|sig| sig.params.len() == 2 && !sig.is_async)
                        .unwrap_or(false)
                    {
                        return self.check_method(
                            e.span,
                            base,
                            "get",
                            std::slice::from_ref(idx.as_ref()),
                            false,
                        );
                    }
                }
                let bt = self.check_expr_borrowed(base);
                let it = self.check_expr(idx, Some(&Type::Int));
                self.expect_type(idx.span, &Type::Int, &it, "index");
                match bt.deref() {
                    Type::List(elem) | Type::Array(elem, _) => {
                        // Indexing a non-Copy element yields
                        // an independent deep copy; the list
                        // keeps its own element (YIR clones
                        // in value context, aliases only for
                        // a borrowed receiver).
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
                if name == "$variadic" {
                    // Resolved variadic argument list.
                    return match fields.first() {
                        Some((_, v, _)) => self.check_expr(v, expected),
                        None => Type::Error,
                    };
                }
                if name == "$named" || name == "$spread" {
                    self.err(
                        e.span,
                        "E205",
                        if name == "$named" {
                            "named argument could not be resolved: the callee is not a function or uniquely-named method with that parameter (builtins and closures take positional arguments)"
                        } else {
                            "spread argument `...` could not be resolved: the callee has no variadic parameter"
                        },
                    );
                    for (_, v, _) in fields {
                        self.check_expr(v, None);
                    }
                    return Type::Error;
                }
                // Closure16-e: constructing a deprecated type,
                // or writing a deprecated field, is E205
                // (owner's own methods exempt).
                {
                    let saved = self.current_fn_key.clone();
                    if saved.is_none() {
                        self.current_fn_key = Some(String::new());
                    }
                    self.check_deprecated_type(e.span, name);
                    for (fname, _, fspan) in fields {
                        self.check_deprecated(
                            *fspan,
                            &format!("{name}$field${fname}"),
                            &format!("field `{fname}` of `{}`", name.replace('$', "::")),
                        );
                    }
                    self.current_fn_key = saved;
                }
                self.check_simultaneous_borrows(
                    e.span,
                    &fields.iter().map(|(_, v, _)| v).collect::<Vec<_>>(),
                );
                // Generic struct/class: instantiate from the
                // expected type, field guesses, or (fallback)
                // the checked field types. For a generic class
                // the field patterns are the flattened
                // inherited + own fields of its parameter
                // instance.
                let mut prechecked: Option<Vec<Type>> = None;
                let generic_params: Option<Vec<String>> = self
                    .struct_templates
                    .get(name)
                    .map(|tpl| tpl.type_params.clone())
                    .or_else(|| {
                        self.class_templates
                            .get(name)
                            .map(|tpl| tpl.type_params.iter().map(|(n, _)| n.clone()).collect())
                    });
                let concrete_name = if let Some(param_names) = generic_params {
                    match expected {
                        Some(Type::Named(n)) if n.starts_with(&format!("{name}$")) => n.clone(),
                        _ => {
                            let patterns: Vec<Option<Type>> = if let Some(tpl) =
                                self.struct_templates.get(name).cloned()
                            {
                                let saved = std::mem::replace(
                                    &mut self.current_type_params,
                                    tpl.type_params.iter().map(|n| (n.clone(), None)).collect(),
                                );
                                let pats = fields
                                    .iter()
                                    .map(|(fname, _, _)| {
                                        tpl.fields
                                            .iter()
                                            .find(|(n, _, _)| n == fname)
                                            .map(|(_, fty, _)| self.resolve_type(fty))
                                    })
                                    .collect();
                                self.current_type_params = saved;
                                pats
                            } else {
                                // Generic class: flattened
                                // field patterns from the
                                // parameter instance.
                                let args: Vec<Type> =
                                    param_names.iter().map(|n| Type::Param(n.clone())).collect();
                                let param_instance =
                                    match self.instantiate_named(name, &args, e.span) {
                                        Type::Named(n) => n,
                                        _ => name.clone(),
                                    };
                                fields
                                    .iter()
                                    .map(|(fname, _, _)| {
                                        self.lookup_field(&param_instance, fname).map(|(_, f)| f.ty)
                                    })
                                    .collect()
                            };
                            let mut subst: HashMap<String, Type> = HashMap::new();
                            // Expected ancestor instance pins
                            // the parameters it mentions
                            // (`let s: Shape<String> = Square { ... }`).
                            if let Some(Type::Named(exp)) = expected {
                                if let Some((exp_base, exp_args)) = generic_instance(exp) {
                                    let args: Vec<Type> = param_names
                                        .iter()
                                        .map(|n| Type::Param(n.clone()))
                                        .collect();
                                    if let Type::Named(param_instance) =
                                        self.instantiate_named(name, &args, e.span)
                                    {
                                        for anc in self.class_chain(&param_instance) {
                                            if let Some(ai) = self.classes.get(&anc) {
                                                if ai.template.as_deref() == Some(exp_base.as_str())
                                                {
                                                    for (pat, act) in
                                                        ai.type_args.iter().zip(exp_args.iter())
                                                    {
                                                        Self::unify(pat, act, &mut subst);
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                            for ((_, value, _), pattern) in fields.iter().zip(patterns.iter()) {
                                if let (Some(pattern), Some(actual)) =
                                    (pattern, self.guess_type(value))
                                {
                                    Self::unify(pattern, &actual, &mut subst);
                                }
                            }
                            if param_names.iter().any(|n| !subst.contains_key(n)) {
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
                            let arg_tys: Vec<Type> = param_names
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
                            let hint = suggestion_suffix(
                                fname,
                                info.fields.iter().map(|(n, _)| n.as_str()),
                            );
                            self.err(
                                *fspan,
                                "E101",
                                format!("struct `{name}` has no field `{fname}`{hint}"),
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
                    let (declaring, has_default) = self
                        .lookup_field(&concrete_name, fname)
                        .map(|(d, f)| (Some(d), f.default.is_some()))
                        .unwrap_or((None, false));
                    // `super(...)` supplies inherited fields
                    // (through the parent constructor, or
                    // defaults when the parent has no `new`).
                    let from_super = match (&self.super_parent, &declaring) {
                        (Some((parent, has_ctor)), Some(declaring)) => {
                            declaring != &concrete_name
                                && self
                                    .class_ancestors(&concrete_name)
                                    .iter()
                                    .any(|a| a == declaring)
                                && (*has_ctor || has_default)
                                && (parent == declaring
                                    || self.is_subclass(parent, declaring)
                                    || self.is_subclass(declaring, parent))
                        }
                        _ => false,
                    };
                    if !has_default && !from_super {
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
                let expected_array = match expected {
                    Some(Type::Array(t, n)) => Some(((**t).clone(), *n)),
                    _ => None,
                };
                if let Some((_, n)) = &expected_array {
                    if elems.len() != *n {
                        self.err(
                            e.span,
                            "E102",
                            format!(
                                "array literal has {} element(s), expected Array<_, {}>",
                                elems.len(),
                                n
                            ),
                        );
                    }
                }
                let expected_elem = match expected {
                    Some(Type::List(t)) => Some((**t).clone()),
                    Some(Type::Array(t, _)) => Some((**t).clone()),
                    _ => None,
                };
                if elems.is_empty() {
                    return match expected_elem {
                        Some(t) => match expected_array {
                            Some((_, n)) => Type::Array(Box::new(t), n),
                            None => Type::List(Box::new(t)),
                        },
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
                match expected_array {
                    Some((_, n)) => Type::Array(Box::new(elem_ty), n),
                    None => Type::List(Box::new(elem_ty)),
                }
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
                    // An element that coerces to the
                    // expected element type (a concrete
                    // value or `dyn B` where `dyn A` is
                    // expected, closure30-b) has the
                    // expected type in the tuple, exactly
                    // as `Option::Some` normalizes its
                    // payload; YIR lowers the element
                    // against the same expected type.
                    ts.push(match exp {
                        Some(exp) if self.type_accepts(exp, &t) => exp.clone(),
                        _ => t,
                    });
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
            ExprKind::SafeNav(..)
            | ExprKind::Coalesce(..)
            | ExprKind::Pipeline(..)
            | ExprKind::When(..)
            | ExprKind::IfLet(..)
            | ExprKind::Interp(_)
            | ExprKind::SpreadList(_) => {
                self.err(e.span, "E205", "formatter-only form reached the checker");
                Type::Error
            }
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
        let hint = self.name_hint(name);
        self.err(span, "E101", format!("unknown name `{name}`{hint}"));
        Type::Error
    }

    fn check_unary(&mut self, span: Span, op: UnOp, inner: &Expr, expected: Option<&Type>) -> Type {
        let op_method = match op {
            UnOp::Neg => Some("neg"),
            UnOp::Not => Some("not"),
            UnOp::BitNot => Some("bitnot"),
            _ => None,
        };
        if let Some(method) = op_method {
            match self.guess_type(inner).map(|t| t.deref()) {
                Some(Type::Named(owner)) => {
                    if self.lookup_method(&owner, method).is_some() {
                        return self.check_method(span, inner, method, &[], false);
                    }
                }
                // Closure18-e: unary operator through a
                // trait bound (`-v` is `v.neg()`).
                Some(Type::Param(pname)) => {
                    if self
                        .bound_operator_sig(&pname, method)
                        .map(|sig| sig.params.len() == 1 && !sig.is_async)
                        .unwrap_or(false)
                    {
                        return self.check_method(span, inner, method, &[], false);
                    }
                }
                // Closure20-e: unary operator through
                // `dyn Trait` (`-v` is `v.neg()`).
                Some(Type::Dyn(trait_name, _dyn_binds))
                    if self
                        .dyn_operator_sig(&trait_name, &_dyn_binds, method)
                        .map(|sig| sig.params.len() == 1 && !sig.is_async)
                        .unwrap_or(false) =>
                {
                    return self.check_method(span, inner, method, &[], false);
                }
                _ => {}
            }
        }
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
                // `&[]` / `&[..]` in a position expecting
                // `&List<T>`: propagate the expected element
                // type into the literal, exactly as a bare
                // list literal receives it. Without this an
                // empty list behind `&` could never infer
                // its element type (the generated
                // `@derive(Deserialize)` code for a fieldless
                // struct passes `&[]` as the allowed-field
                // list). Place expressions keep the borrowed
                // check so `&x` still does not move `x`.
                let t = match (expected, &inner.kind) {
                    (Some(Type::Ref(_, inner_ty)), ExprKind::ListLit(_)) => {
                        self.check_expr(inner, Some(inner_ty))
                    }
                    _ => self.check_expr_borrowed(inner),
                };
                // reborrowing a reference yields a reference to the inner type
                match t {
                    Type::Ref(_, inner_ty) => Type::Ref(is_mut, inner_ty),
                    other => Type::Ref(is_mut, Box::new(other)),
                }
            }
        }
    }

    /// Operator overloading: `a + b` is `a.add(&b)` when
    /// the left type declares `add` (likewise sub/mul/div/
    /// rem/eq/ne/lt/le/gt/ge, bitwise bitand/bitor/bitxor
    /// and shifts shl/shr — closure17-e — unary neg/not/
    /// bitnot, index `get`/`set`, and compound assignment
    /// through the same binary methods).
    /// Closure18-e: operator method declared by a trait
    /// bound on a type parameter (`T: Addable` makes
    /// `a + b` mean `a.add(b)` inside the generic body,
    /// exactly as the explicit method call already
    /// worked). Signature with `Self` substituted by the
    /// parameter; monomorphisation resolves the concrete
    /// implementation in YIR, so no new dispatch exists.
    fn bound_operator_sig(&self, pname: &str, method: &str) -> Option<FnSig> {
        let bound = self
            .current_type_params
            .iter()
            .find(|(n, _)| n == pname)
            .and_then(|(_, b)| b.clone())?;
        let (_trait_name, _, m) = self.bound_method(&bound, method)?;
        if !m.type_params.is_empty()
            || m.params
                .first()
                .map(|(n, _, _)| n != "self")
                .unwrap_or(true)
        {
            return None;
        }
        // resolve_type_clone_params only resolves
        // `Self` inside an impl; here Self is the
        // parameter itself, so intercept it (and
        // references to it) before delegating.
        // `Self::Item` is the type the bound fixes
        // (explicit binding or supertrait
        // constraint, closure30-a).
        fn resolve_bound(
            checker: &Checker,
            pname: &str,
            bound: &str,
            ty: &TypeExpr,
        ) -> Option<Type> {
            match ty {
                TypeExpr::Named(name, _) if name == "Self" => Some(Type::Param(pname.to_string())),
                TypeExpr::Ref(m, inner, _) => Some(Type::Ref(
                    *m,
                    Box::new(resolve_bound(checker, pname, bound, inner)?),
                )),
                TypeExpr::Generic(name, args, _) if name == "$assoc" && args.len() >= 2 => {
                    let assoc = match &args[1] {
                        TypeExpr::Named(n, _) => n.clone(),
                        _ => return None,
                    };
                    match &args[0] {
                        TypeExpr::Named(owner, _) if owner == "Self" || owner == pname => checker
                            .bound_assoc_constraint(bound, &assoc)
                            .or(Some(Type::Param(format!("{pname}::{assoc}")))),
                        _ => checker.resolve_type_clone_params(ty, &["Self".to_string()]),
                    }
                }
                _ => checker.resolve_type_clone_params(ty, &["Self".to_string()]),
            }
        }
        let params: Vec<Type> = m
            .params
            .iter()
            .map(|(_, ty, _)| resolve_bound(self, pname, &bound, ty))
            .collect::<Option<Vec<_>>>()?;
        let ret = resolve_bound(self, pname, &bound, &m.ret)?;
        Some(FnSig {
            params,
            ret,
            is_async: m.is_async,
        })
    }

    fn operator_method(&self, lhs: &Expr, method: &str) -> bool {
        match self.guess_type(lhs).map(|t| t.deref()) {
            Some(Type::Named(owner)) => self
                .lookup_method(&owner, method)
                .map(|(_, key, has_self)| {
                    has_self
                        && self
                            .fns
                            .get(&key)
                            .map(|sig| sig.params.len() == 2)
                            .unwrap_or(false)
                })
                .unwrap_or(false),
            Some(Type::Param(pname)) => self
                .bound_operator_sig(&pname, method)
                .map(|sig| sig.params.len() == 2 && !sig.is_async)
                .unwrap_or(false),
            // Closure20-e: binary operator through
            // `dyn Trait` (`a + b` is `a.add(&b)` when
            // the trait declares `add`).
            Some(Type::Dyn(trait_name, _dyn_binds)) => self
                .dyn_operator_sig(&trait_name, &_dyn_binds, method)
                .map(|sig| sig.params.len() == 2 && !sig.is_async)
                .unwrap_or(false),
            _ => false,
        }
    }

    /// Types `==`/`!=` can compare: scalars, String, and
    /// containers/tuples whose elements can, plus a named
    /// type with an `eq` method (derive or manual) and a
    /// type parameter (its bound's `eq`, or identity for
    /// an unbounded parameter, as before).
    pub fn supports_equality(&self, ty: &Type) -> bool {
        match ty.deref() {
            t if t.is_numeric() => true,
            Type::Bool | Type::Str | Type::Char | Type::Error | Type::Param(_) => true,
            Type::List(e) | Type::Array(e, _) | Type::Option(e) => self.supports_equality(&e),
            Type::Result(a, b) => self.supports_equality(&a) && self.supports_equality(&b),
            Type::Tuple(ts) => ts.iter().all(|t| self.supports_equality(t)),
            Type::Named(owner) => self.lookup_method(&owner, "eq").is_some(),
            _ => false,
        }
    }

    fn check_binary(&mut self, span: Span, op: BinOp, lhs: &Expr, rhs: &Expr) -> Type {
        let op_method = operator_method_name(op);
        if let Some(method) = op_method {
            if self.operator_method(lhs, method) {
                // `a == b` passes `&b` when `eq` takes a
                // reference (the derive convention); the
                // method checker validates the exact type.
                let rhs_ref;
                let wants_ref = match self.guess_type(lhs).map(|t| t.deref()) {
                    Some(Type::Named(owner)) => self
                        .method_sig_for_args(&owner, method, &[self.guess_type(rhs)])
                        .map(|(_, sig, _)| matches!(sig.params.get(1), Some(Type::Ref(_, _))))
                        .unwrap_or(false),
                    Some(Type::Param(pname)) => self
                        .bound_operator_sig(&pname, method)
                        .map(|sig| matches!(sig.params.get(1), Some(Type::Ref(_, _))))
                        .unwrap_or(false),
                    Some(Type::Dyn(trait_name, _dyn_binds)) => self
                        .dyn_operator_sig(&trait_name, &_dyn_binds, method)
                        .map(|sig| matches!(sig.params.get(1), Some(Type::Ref(_, _))))
                        .unwrap_or(false),
                    _ => false,
                };
                let arg = if wants_ref && !matches!(rhs.kind, ExprKind::Unary(UnOp::Ref, _)) {
                    rhs_ref = Expr {
                        kind: ExprKind::Unary(UnOp::Ref, Box::new(rhs.clone())),
                        span: rhs.span,
                    };
                    &rhs_ref
                } else {
                    rhs
                };
                return self.check_method(span, lhs, method, std::slice::from_ref(arg), false);
            }
            // `a != b` falls back to `!a.eq(&b)`.
            if op == BinOp::NotEq && self.operator_method(lhs, "eq") {
                let rhs_ref = Expr {
                    kind: ExprKind::Unary(UnOp::Ref, Box::new(rhs.clone())),
                    span: rhs.span,
                };
                let ty = self.check_method(span, lhs, "eq", &[rhs_ref], false);
                if ty != Type::Bool && ty != Type::Error {
                    self.err(
                        span,
                        "E102",
                        format!("`eq` must return Bool for `!=`, found {}", ty.display()),
                    );
                }
                return Type::Bool;
            }
        }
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
                } else if !self.supports_equality(&ld) {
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
                // Closure49-a: one diagnostic per bad
                // comparison. `1 < 2 < 3` used to report
                // both "cannot compare Bool with Int" and
                // "Bool is not ordered" at the same span.
                if ld != rd && ld != Type::Error && rd != Type::Error {
                    self.err(
                        span,
                        "E102",
                        format!("cannot compare {} with {}", ld.display(), rd.display()),
                    );
                } else if !(ld.is_numeric()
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
            let found = self.bound_method(&bound, variant);
            if let Some((bound, tdecl, m)) = found {
                {
                    let m = &m;
                    if !m.type_params.is_empty() {
                        self.err(
                            span,
                            "E205",
                            format!(
                                "generic associated function `{owner}::{variant}` of trait `{bound}` cannot be called through a bound yet; call it on the concrete type"
                            ),
                        );
                        for a in args {
                            self.check_expr(a, None);
                        }
                        return Type::Error;
                    }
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
                    if let Some(owner_bound) = self
                        .current_type_params
                        .iter()
                        .find(|(n, _)| n == owner)
                        .and_then(|(_, b)| b.clone())
                    {
                        self.bound_assoc_subst(&owner_bound, owner, &bound, &mut subst);
                    }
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
                    let key = format!("{bound}${variant}");
                    self.note_pure_args(&key, args, 0);
                    self.overload_call_keys
                        .insert((span.line, span.col), key.clone());
                    self.check_deprecated(span, &key, &format!("function `{bound}::{variant}`"));
                    self.check_must_use(span, &key, &format!("`{bound}::{variant}`"), discarded);
                    return self.call_result(&sig);
                }
            }
            self.err(
                span,
                "E101",
                format!(
                    "type parameter `{owner}` (bound by `{}`) has no associated function `{variant}`",
                            display_bound(&bound)
                ),
            );
            for a in args {
                self.check_expr(a, None);
            }
            return Type::Error;
        }
        // Closure16-e: `Owner::Variant(...)` on a deprecated
        // enum, or a deprecated variant, is E205. Associated
        // functions on a deprecated type are caught by the
        // type check alone.
        {
            let saved = self.current_fn_key.clone();
            if saved.is_none() {
                self.current_fn_key = Some(String::new());
            }
            self.check_deprecated_type(span, owner);
            let is_variant = self
                .enums
                .get(owner.as_str())
                .is_some_and(|e| e.variants.iter().any(|(n, _)| n == variant))
                || self
                    .enum_templates
                    .get(owner.as_str())
                    .is_some_and(|e| e.variants.iter().any(|(n, _, _)| n == variant));
            if is_variant {
                self.check_deprecated(
                    span,
                    &format!("{owner}$variant${variant}"),
                    &format!("variant `{owner}::{variant}`"),
                );
            }
            self.current_fn_key = saved;
        }
        // Static field read: `Owner::field`.
        if let Some((_, _, ty, _)) = self
            .static_fields
            .iter()
            .find(|(o, f, _, _)| o == owner && f == variant)
            .cloned()
        {
            if !args.is_empty() {
                self.err(
                    span,
                    "E102",
                    format!("`{owner}::{variant}` is a static field, not a function"),
                );
                for a in args {
                    self.check_expr(a, None);
                }
            }
            return ty;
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
                if let Some((mut decl_owner, mut key, mut has_self)) =
                    self.lookup_method(owner, variant)
                {
                    let assoc_candidates: Vec<(String, String, bool)> = self
                        .method_candidates(owner, variant)
                        .into_iter()
                        .filter(|(_, _, hs)| !*hs)
                        .collect();
                    if assoc_candidates.len() > 1 {
                        match self.choose_method_overload(span, owner, variant, args, 0) {
                            Some((chosen, chosen_owner)) => {
                                key = chosen;
                                decl_owner = chosen_owner;
                                has_self = false;
                            }
                            None => {
                                for arg in args {
                                    self.check_expr(arg, None);
                                }
                                return Type::Error;
                            }
                        }
                    } else if assoc_candidates.len() == 1 {
                        decl_owner = assoc_candidates[0].0.clone();
                        key = assoc_candidates[0].1.clone();
                        has_self = false;
                        self.overload_call_keys
                            .insert((span.line, span.col), key.clone());
                    }
                    if let Some((_, decl)) = self.declared_method_by_key(&decl_owner, &key) {
                        self.check_visibility(
                            span,
                            decl.vis,
                            &decl_owner,
                            &format!("associated function `{variant}`"),
                        );
                        if decl.is_abstract {
                            // Virtual associated method
                            // (closure batch 18): no
                            // implementation exists at
                            // this owner; dispatch is by
                            // concrete subclass name.
                            self.err(
                                span,
                                "E102",
                                format!(
                                    "cannot call abstract associated function `{owner}::{variant}` declared in `{decl_owner}`; call it through a concrete subclass"
                                ),
                            );
                        }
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
                            let hint = suggestion_suffix(
                                variant,
                                tpl.variants.iter().map(|(n, _, _)| n.as_str()),
                            );
                            self.err(
                                span,
                                "E101",
                                format!("enum `{owner}` has no variant `{variant}`{hint}"),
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
                            let hint = suggestion_suffix(
                                variant,
                                info.variants.iter().map(|(n, _)| n.as_str()),
                            );
                            self.err(
                                span,
                                "E101",
                                format!("enum `{owner}` has no variant `{variant}`{hint}"),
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
                if allow_move || is_async {
                    // The closure body runs on another thread
                    // (`spawn`/`spawn_cancellable`/async call).
                    let ty = v.ty.clone();
                    self.check_sendable(span, &ty, &format!("spawned-task capture `{name}`"));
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
                    pure_closure: false,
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
                    pure_closure: false,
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
        self.check_trait_bound_subst(span, ty, trait_name, pname, None);
    }

    /// Resolve a bound binding type (`Item = U`,
    /// `Item = List<U>`) at a call site: `subst` maps
    /// the callee's parameters to the call's types.
    fn resolve_bound_binding(
        &mut self,
        aty: &TypeExpr,
        subst: Option<&HashMap<String, Type>>,
    ) -> Option<Type> {
        let mut subst = subst.cloned().unwrap_or_default();
        self.enrich_assoc_subst(&mut subst);
        let extra: Vec<String> = subst.keys().cloned().collect();
        let resolved = match self.resolve_type_clone_params(aty, &extra) {
            Some(ty) => ty,
            None => {
                // A class / generic-class binding type
                // does not resolve read-only; resolve it
                // properly, suppressing a duplicate
                // diagnostic (validation already
                // reported an unknown binding type).
                let before = self.errors.len();
                let saved = std::mem::replace(
                    &mut self.current_type_params,
                    extra.iter().map(|n| (n.clone(), None)).collect(),
                );
                let ty = self.resolve_type(aty);
                self.current_type_params = saved;
                if ty == Type::Error {
                    self.errors.truncate(before);
                    return None;
                }
                ty
            }
        };
        Some(subst_type(&resolved, &subst))
    }

    /// Associated type `assoc` of `ty` as assigned by
    /// an impl of `trait_name` (or a supertrait of
    /// it), walking class ancestors; falls back to
    /// any impl's assignment, as `dyn` coercion does.
    fn assoc_type_for_trait(&self, ty: &Type, trait_name: &str, assoc: &str) -> Option<Type> {
        let owner = match ty {
            Type::Named(n) => n.clone(),
            other => Self::type_owner_name(other).unwrap_or_default(),
        };
        let mut owners = vec![owner.clone()];
        owners.extend(self.class_chain(&owner));
        for cand in &owners {
            let cand_ty = if cand == &owner {
                ty.clone()
            } else {
                Type::Named(cand.clone())
            };
            for trait_owner in self.trait_closure(trait_name) {
                if let Some(assigned) = self.assoc_impls.get(&(
                    trait_owner,
                    Self::base_owner_name(cand),
                    assoc.to_string(),
                )) {
                    // Substitute the owner's type
                    // arguments (`impl Iter for Box<T>
                    // { type Item = T; }`).
                    let resolved = match &cand_ty {
                        Type::Named(n) => match generic_instance(n) {
                            Some((base, args)) => {
                                let params = self.impl_type_params(&base);
                                let subst: HashMap<String, Type> = params
                                    .iter()
                                    .map(|(p, _)| p.clone())
                                    .zip(args.iter().cloned())
                                    .collect();
                                subst_type(assigned, &subst)
                            }
                            None => assigned.clone(),
                        },
                        _ => assigned.clone(),
                    };
                    return Some(resolved);
                }
            }
            if let Some(found) = self.assoc_type_of(&cand_ty, assoc) {
                return Some(found);
            }
        }
        None
    }

    fn check_trait_bound_subst(
        &mut self,
        span: Span,
        ty: &Type,
        bound: &str,
        pname: &str,
        subst: Option<&HashMap<String, Type>>,
    ) {
        // Multiple bounds `T: A + B`: each must hold.
        if bound.contains('+') {
            for part in bound.split('+').filter(|b| !b.is_empty()) {
                self.check_trait_bound_subst(span, ty, part, pname, subst);
            }
            return;
        }
        let trait_name = bound_part_trait(bound);
        let binds = bound_assoc_bindings(bound);
        match ty {
            Type::Error => {}
            Type::Param(p) => {
                // A bound on a subtrait implies its
                // supertraits (`T: B` where `B: A`
                // satisfies a requirement `T: A`), and
                // an associated-type binding is
                // satisfied only when the caller's own
                // bound fixes that associated type to
                // the same type (explicitly or through
                // a supertrait constraint).
                let caller_bound = self
                    .current_type_params
                    .iter()
                    .find(|(n, _)| n == p)
                    .and_then(|(_, b)| b.clone());
                let implied = caller_bound.as_deref().is_some_and(|b| {
                    Self::bound_traits(b)
                        .iter()
                        .any(|one| self.trait_closure(one).iter().any(|c| c == trait_name))
                });
                if !implied {
                    self.err(
                        span,
                        "E102",
                        format!(
                            "type parameter `{p}` does not declare bound `{}` (required by `{pname}: {}`)",
                            display_bound(bound),
                            display_bound(bound)
                        ),
                    );
                    return;
                }
                for (aname, aty) in &binds {
                    let want = self.resolve_bound_binding(aty, subst);
                    let fixed = caller_bound
                        .as_deref()
                        .and_then(|b| self.bound_assoc_constraint(b, aname));
                    match (want, fixed) {
                        (Some(want), Some(fixed)) if want == fixed => {}
                        (Some(want), Some(fixed)) => {
                            self.err(
                                span,
                                "E102",
                                format!(
                                    "type parameter `{p}` does not satisfy bound `{pname}: {}`: its bound fixes associated type `{aname}` to {}, but the bound requires {}",
                                    display_bound(bound),
                                    fixed.display(),
                                    want.display()
                                ),
                            );
                        }
                        (Some(want), None) => {
                            self.err(
                                span,
                                "E102",
                                format!(
                                    "type parameter `{p}` does not satisfy bound `{pname}: {}`: its bound does not fix associated type `{aname}` to {}",
                                    display_bound(bound),
                                    want.display()
                                ),
                            );
                        }
                        _ => {}
                    }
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
                // Generic instances register trait impls
                // under the encoded owner (`Pair$Int`), so
                // keep the full name for named types.
                let owner = match ty {
                    Type::Named(n) => n.clone(),
                    other => Self::type_owner_name(other).unwrap_or_default(),
                };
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
                // Closure30-a: the impl's associated-type
                // assignment must match every binding.
                for (aname, aty) in &binds {
                    let Some(want) = self.resolve_bound_binding(aty, subst) else {
                        continue;
                    };
                    match self.assoc_type_for_trait(ty, trait_name, aname) {
                        Some(got) if got == want => {}
                        Some(got) => {
                            self.err(
                                span,
                                "E102",
                                format!(
                                    "{} does not satisfy bound `{pname}: {}`: associated type `{aname}` of {} is {}, but the bound requires {}",
                                    ty.display(),
                                    display_bound(bound),
                                    ty.display(),
                                    got.display(),
                                    want.display()
                                ),
                            );
                        }
                        None => {
                            self.err(
                                span,
                                "E102",
                                format!(
                                    "{} does not satisfy bound `{pname}: {}`: no associated type `{aname}` assignment for {} was found, but the bound requires {}",
                                    ty.display(),
                                    display_bound(bound),
                                    ty.display(),
                                    want.display()
                                ),
                            );
                        }
                    }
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
                    ("Clone", Type::Named(n)) | ("Default", Type::Named(n)) => generic_instance(n)
                        .map(|(_, args)| args)
                        .unwrap_or_default(),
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
        if args.len() > 1 {
            self.err(
                span,
                "E102",
                "`channel` takes at most one capacity argument, e.g. `channel::<Int>(16)`; no argument means capacity 0 (rendezvous, spec 13.3)",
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
            (span.line, span.col, "channel".to_string()),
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
            (span.line, span.col, name.to_string()),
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
        discarded: bool,
    ) -> Type {
        if name == "channel" {
            return self.check_channel_ctor(span, explicit, args, expected);
        }
        if name == "downcast" || name == "is_a" {
            return self.check_cast_builtin(span, name, explicit, args);
        }
        // Closure23r2: the written name may be the
        // plain overload-set name whose generic
        // overload is pinned (`pick` -> `pick$pin$a`);
        // the template, signature and instantiation
        // use the pinned key, diagnostics the base
        // name, and the recorded instantiation is
        // keyed by the written name for lowering.
        let written = name.to_string();
        let Some(template) = self.generic_key_for(name) else {
            self.err(
                span,
                "E101",
                format!("`{}` is not a generic function", fn_display_name(name)),
            );
            for a in args {
                self.check_expr(a, None);
            }
            return Type::Error;
        };
        let name = template.as_str();
        self.check_deprecated(span, name, &format!("function `{}`", fn_display_name(name)));
        self.check_must_use(
            span,
            name,
            &format!("`{}`", fn_display_name(name)),
            discarded,
        );
        self.note_pure_args(name, args, 0);
        let tpl = self.generic_fns.get(name).cloned().unwrap();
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
                        "`{}` takes {} type argument(s), found {}",
                        fn_display_name(name),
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
                    "cannot infer type argument(s) {} of `{}`; use {}::<...>(...)",
                    missing.join(", "),
                    fn_display_name(name),
                    fn_display_name(name)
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
                    format!(
                        "type argument `{pname}` of `{}` cannot be a borrowed value",
                        fn_display_name(name)
                    ),
                );
            }
            if let Some(trait_name) = bound {
                self.check_trait_bound_subst(span, &ty, trait_name, pname, Some(&subst));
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
        self.call_instantiations.insert(
            (span.line, span.col, written.clone()),
            (name.to_string(), arg_tys),
        );
        self.enrich_assoc_subst(&mut subst);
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
                format!("`{}` cannot return a borrowed value", fn_display_name(name)),
            );
        }
        if args.len() != concrete.params.len() {
            self.err(
                span,
                "E102",
                format!(
                    "`{}` takes {} argument(s), found {}",
                    fn_display_name(name),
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

    /// Resolve a call to an overloaded free function by
    /// argument types (exact match beats subtype/upcast,
    /// which beats an unknown guess; expected return type
    /// breaks remaining ties). Returns None when no
    /// concrete overload matches, so a generic overload can
    /// still be tried; ambiguity is an error here.
    fn check_overload_call(
        &mut self,
        span: Span,
        name: &str,
        args: &[Expr],
        expected: Option<&Type>,
        discarded: bool,
    ) -> Option<Type> {
        let keys = self.overloads.get(name).cloned().unwrap_or_default();
        // A `$variadic` marker argument guesses as the list
        // it wraps; only a variadic candidate can take it.
        let guesses: Vec<Option<Type>> = args
            .iter()
            .map(|a| match &a.kind {
                ExprKind::StructLit(n, fields) if n == "$variadic" => {
                    fields.first().and_then(|(_, v, _)| self.guess_type(v))
                }
                _ => self.guess_type(a),
            })
            .collect();
        let mut scored: Vec<(i64, String, FnSig)> = Vec::new();
        for key in &keys {
            if self.generic_fns.contains_key(key) {
                continue; // generic overload (plain or pinned key)
            }
            let Some(sig) = self.fns.get(key).cloned() else {
                continue;
            };
            if sig.params.len() != args.len() {
                continue;
            }
            let is_variadic = self
                .fn_decl_by_key
                .get(key)
                .map(|d| d.variadic)
                .unwrap_or(false);
            let mut score: i64 = 0;
            let mut ok = true;
            for (arg, (guess, pty)) in args.iter().zip(guesses.iter().zip(sig.params.iter())) {
                if matches!(&arg.kind, ExprKind::StructLit(n, _) if n == "$variadic") {
                    if is_variadic {
                        score += 4;
                    } else {
                        ok = false;
                        break;
                    }
                    continue;
                }
                match guess {
                    None => {}
                    Some(g) => {
                        let g = g.deref();
                        let p = pty.deref();
                        if g == p {
                            score += 4;
                        } else if self.is_subtype(&g, &p) {
                            score += 2;
                        } else if matches!(g, Type::Error) {
                            score += 1;
                        } else {
                            ok = false;
                            break;
                        }
                    }
                }
            }
            if !ok {
                continue;
            }
            if let Some(exp) = expected {
                if sig.ret == *exp {
                    score += 1;
                }
            }
            scored.push((score, key.clone(), sig));
        }
        if scored.is_empty() {
            if self.generic_key_for(name).is_some() {
                return None;
            }
            let candidates = keys
                .iter()
                .filter_map(|k| self.fns.get(k))
                .map(|sig| {
                    format!(
                        "`{}({}) -> {}`",
                        fn_display_name(name),
                        sig.params
                            .iter()
                            .map(|t| t.display())
                            .collect::<Vec<_>>()
                            .join(", "),
                        sig.ret.display()
                    )
                })
                .collect::<Vec<_>>()
                .join(", ");
            self.err(
                span,
                "E102",
                format!(
                    "no overload of `{}` matches {} argument(s) of type ({}); candidates are {candidates}",
                    fn_display_name(name),
                    args.len(),
                    guesses
                        .iter()
                        .map(|g| g
                            .as_ref()
                            .map(|t| t.display())
                            .unwrap_or_else(|| "?".to_string()))
                        .collect::<Vec<_>>()
                        .join(", ")
                ),
            );
            for arg in args {
                self.check_expr(arg, None);
            }
            return Some(Type::Error);
        }
        scored.sort_by_key(|a| std::cmp::Reverse(a.0));
        if scored.len() > 1 && scored[0].0 == scored[1].0 {
            let tied = scored
                .iter()
                .filter(|(score, _, _)| *score == scored[0].0)
                .map(|(_, _, sig)| {
                    format!(
                        "`{}({}) -> {}`",
                        fn_display_name(name),
                        sig.params
                            .iter()
                            .map(|t| t.display())
                            .collect::<Vec<_>>()
                            .join(", "),
                        sig.ret.display()
                    )
                })
                .collect::<Vec<_>>()
                .join(", ");
            self.err(
                span,
                "E102",
                format!(
                    "ambiguous call to overloaded `{}`; it matches {tied} equally well — annotate an argument or the result type to choose",
                    fn_display_name(name)
                ),
            );
            for arg in args {
                self.check_expr(arg, None);
            }
            return Some(Type::Error);
        }
        let (_, key, sig) = scored.into_iter().next().unwrap();
        // Annotation enforcement follows the selected
        // overload, not the written set name.
        self.check_deprecated(span, &key, &format!("function `{}`", fn_display_name(name)));
        self.check_must_use(
            span,
            &key,
            &format!("`{}`", fn_display_name(name)),
            discarded,
        );
        self.note_pure_args(&key, args, 0);
        self.overload_call_keys.insert((span.line, span.col), key);
        for (arg, pty) in args.iter().zip(sig.params.iter()) {
            self.check_arg(arg, pty);
        }
        Some(self.call_result(&sig))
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
            return self.check_method_ex(span, base, method, args, discarded, expected, None);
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
            if self.lookup(name).is_none()
                && !self.overloads.contains_key(name)
                && self.generic_key_for(name).is_none()
            {
                // Overload/generic calls enforce
                // annotations on the selected overload
                // inside their resolvers.
                self.check_deprecated(span, name, &format!("function `{}`", fn_display_name(name)));
                self.check_must_use(
                    span,
                    name,
                    &format!("`{}`", fn_display_name(name)),
                    discarded,
                );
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
            if self.overloads.contains_key(name) && self.lookup(name).is_none() {
                if let Some(ty) = self.check_overload_call(span, name, args, expected, discarded) {
                    return ty;
                }
                // No concrete overload matched: a generic
                // overload may still apply (its key may
                // be pinned under the plain set name).
                if self.generic_key_for(name).is_some() {
                    return self.check_generic_call(span, name, None, args, expected, discarded);
                }
                return Type::Error;
            }
            if self.generic_key_for(name).is_some() {
                return self.check_generic_call(span, name, None, args, expected, discarded);
            }
            match name.as_str() {
                "super" => {
                    return self.check_super_call(span, args);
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
                "class_name" | "class_parent_name" | "class_ancestors" | "class_depth"
                | "class_id" | "class_is_abstract" | "class_is_final" | "class_is_sealed"
                | "class_fields" | "class_methods" | "class_traits" | "class_subclasses"
                | "class_metadata" => {
                    if args.len() != 1 {
                        self.err(
                            span,
                            "E102",
                            format!("`{name}` takes exactly one class value: `{name}(&value)`"),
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
                                        "`{name}` needs a class value, found {}",
                                        other.display()
                                    ),
                                );
                            }
                        }
                    }
                    return Self::rtti_return_type(name);
                }
                // Closure27-e: debug_render(value) renders any
                // value the way the debugger/trace hosts show
                // it (scalars, quoted strings, lists, options,
                // results, tuples, structs, enums), decided by
                // the concrete type at monomorphization, so a
                // generic `T` renders its real value instead
                // of `<T>`. Depth/element caps keep it bounded;
                // handles (fn/channel/task/dyn) render as
                // `<Type>`, never a fake value.
                "debug_render" => {
                    if args.len() != 1 {
                        self.err(span, "E102", "`debug_render` takes exactly one argument");
                    }
                    for arg in args {
                        self.check_expr_borrowed(arg);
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
                "float_bits" | "float_from_bits" => {
                    // Closure15: IEEE 754 bitcast. Float values
                    // are carried as their 64-bit pattern, so
                    // this is the identity at runtime; it makes
                    // the NaN sign/payload observable (sort
                    // totalOrder, copysign) like Rust
                    // f64::to_bits / from_bits.
                    if args.len() != 1 {
                        self.err(span, "E102", format!("`{name}` takes exactly one argument"));
                    }
                    let (want, ret) = if name == "float_bits" {
                        (Type::Float, Type::Int)
                    } else {
                        (Type::Int, Type::Float)
                    };
                    for arg in args {
                        self.check_arg(arg, &want);
                    }
                    return ret;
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
                "__yev_recover_new" => {
                    // Internal (closure batch 27-a): actor /
                    // supervision recovery control. Not a
                    // public panic-catching API; the public
                    // surfaces are the actor handle's
                    // brutal_kill/failure_message and
                    // std/supervision child specs.
                    if !args.is_empty() {
                        self.err(span, "E102", "`__yev_recover_new` takes no arguments");
                        for arg in args {
                            self.check_expr(arg, None);
                        }
                    }
                    return Type::Int;
                }
                "__yev_recover_arm"
                | "__yev_recover_disarm"
                | "__yev_recover_kill"
                | "__yev_recover_message" => {
                    if args.len() != 1 {
                        self.err(
                            span,
                            "E102",
                            format!("`{name}` takes exactly one recover-control argument"),
                        );
                    }
                    for arg in args {
                        self.check_arg(arg, &Type::Int);
                    }
                    return match name.as_str() {
                        "__yev_recover_arm" => Type::Int,
                        "__yev_recover_kill" => Type::Bool,
                        "__yev_recover_message" => Type::Str,
                        _ => Type::Unit,
                    };
                }
                "__yev_recover_set_reply" => {
                    if args.len() != 2 {
                        self.err(
                            span,
                            "E102",
                            "`__yev_recover_set_reply` takes a recover control and a reply channel",
                        );
                    }
                    if let Some(a) = args.first() {
                        self.check_arg(a, &Type::Int);
                    }
                    if let Some(a) = args.get(1) {
                        let t = self.check_expr_borrowed(a).deref();
                        let ok = t == Type::Int
                            || t == Type::Error
                            || matches!(&t, Type::Named(n) if Self::channel_elem(n).is_some());
                        if !ok {
                            self.err(
                                a.span,
                                "E102",
                                format!("`__yev_recover_set_reply` reply must be a channel or 0, found {}", t.display()),
                            );
                        }
                    }
                    return Type::Unit;
                }
                "__yev_recover_close_reply" => {
                    if args.len() != 1 {
                        self.err(span, "E102", "`__yev_recover_close_reply` takes exactly one recover-control argument");
                    }
                    for arg in args {
                        self.check_arg(arg, &Type::Int);
                    }
                    return Type::Unit;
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
                self.note_pure_args(name, args, 0);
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
            let hint = self.fn_hint(name);
            self.err(span, "E101", format!("unknown function `{name}`{hint}"));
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

    /// Pick among overloaded inherent methods by argument
    /// types: exact match beats subtype/upcast, a generic
    /// overload is the fallback (returns its plain key).
    /// `skip_self` is 1 for a receiver method, 0 for an
    /// associated function. Errors name the candidates.
    fn choose_method_overload(
        &mut self,
        span: Span,
        owner: &str,
        method: &str,
        args: &[Expr],
        skip_self: usize,
    ) -> Option<(String, String)> {
        let candidates: Vec<(String, String, bool)> = self
            .method_candidates(owner, method)
            .into_iter()
            .filter(|(_, _, has_self)| *has_self == (skip_self == 1))
            .collect();
        if candidates.is_empty() {
            return None;
        }
        // A `$variadic` marker argument guesses as the list
        // it wraps (empty list: no guess, but only a variadic
        // candidate can take it).
        let guesses: Vec<Option<Type>> = args
            .iter()
            .map(|a| match &a.kind {
                ExprKind::StructLit(name, fields) if name == "$variadic" => {
                    fields.first().and_then(|(_, v, _)| self.guess_type(v))
                }
                _ => self.guess_type(a),
            })
            .collect();
        let mut scored: Vec<(i64, String, String)> = Vec::new();
        let mut generic_fallback: Option<(String, String)> = None;
        for (decl_owner, key, _) in &candidates {
            if self.generic_fns.contains_key(key) {
                generic_fallback = Some((key.clone(), decl_owner.clone()));
                continue;
            }
            let Some(sig) = self.fns.get(key).cloned() else {
                continue;
            };
            let params = &sig.params[skip_self.min(sig.params.len())..];
            if params.len() != args.len() {
                continue;
            }
            let is_variadic = self
                .method_decl_by_key
                .get(key)
                .map(|d| d.variadic)
                .unwrap_or(false);
            let mut score: i64 = 0;
            let mut ok = true;
            for (arg, (guess, pty)) in args.iter().zip(guesses.iter().zip(params.iter())) {
                let variadic_marker = matches!(
                    &arg.kind,
                    ExprKind::StructLit(name, _) if name == "$variadic"
                );
                if variadic_marker {
                    if is_variadic {
                        score += 4;
                    } else {
                        ok = false;
                        break;
                    }
                    continue;
                }
                match guess {
                    None => {}
                    Some(g) => {
                        let g = g.deref();
                        let p = pty.deref();
                        if g == p {
                            score += 4;
                        } else if self.is_subtype(&g, &p) {
                            score += 2;
                        } else if matches!(g, Type::Error) {
                            score += 1;
                        } else {
                            ok = false;
                            break;
                        }
                    }
                }
            }
            if ok {
                scored.push((score, key.clone(), decl_owner.clone()));
            }
        }
        if scored.is_empty() {
            if let Some((key, decl_owner)) = generic_fallback {
                self.overload_call_keys
                    .insert((span.line, span.col), key.clone());
                return Some((key, decl_owner));
            }
            let cand_text = candidates
                .iter()
                .filter_map(|(decl_owner, k, _)| {
                    self.fns.get(k).map(|sig| {
                        format!(
                            "`{}::{}({}) -> {}`",
                            decl_owner,
                            method,
                            sig.params
                                .iter()
                                .skip(skip_self)
                                .map(|t| t.display())
                                .collect::<Vec<_>>()
                                .join(", "),
                            sig.ret.display()
                        )
                    })
                })
                .collect::<Vec<_>>()
                .join(", ");
            self.err(
                span,
                "E102",
                format!(
                    "no overload of `{owner}::{method}` matches {} argument(s) of type ({}); candidates are {cand_text}",
                    args.len(),
                    guesses
                        .iter()
                        .map(|g| g
                            .as_ref()
                            .map(|t| t.display())
                            .unwrap_or_else(|| "?".to_string()))
                        .collect::<Vec<_>>()
                        .join(", ")
                ),
            );
            return None;
        }
        scored.sort_by_key(|a| std::cmp::Reverse(a.0));
        if scored.len() > 1 && scored[0].0 == scored[1].0 {
            self.err(
                span,
                "E102",
                format!(
                    "ambiguous call to overloaded `{owner}::{method}`; annotate an argument to choose"
                ),
            );
            return None;
        }
        let (_, key, decl_owner) = scored.into_iter().next().unwrap();
        self.overload_call_keys
            .insert((span.line, span.col), key.clone());
        Some((key, decl_owner))
    }

    fn check_method(
        &mut self,
        span: Span,
        base: &Expr,
        method: &str,
        args: &[Expr],
        discarded: bool,
    ) -> Type {
        self.check_method_ex(span, base, method, args, discarded, None, None)
    }

    #[allow(clippy::too_many_arguments)]
    fn check_method_ex(
        &mut self,
        span: Span,
        base: &Expr,
        method: &str,
        args: &[Expr],
        discarded: bool,
        expected: Option<&Type>,
        explicit: Option<Vec<Type>>,
    ) -> Type {
        let is_super = self.is_super_base(base);
        let bt = if is_super {
            self.super_receiver_type(span)
        } else {
            self.check_expr_borrowed(base)
        };
        let derefed = bt.deref();
        // Closure24: deprecated/must_use are checked
        // after overload selection below, against the
        // exact selected declaration — never against
        // the shared `Owner$method` name, which made
        // one overload's annotation govern its
        // siblings.
        self.check_simultaneous_borrows(span, &args.iter().collect::<Vec<_>>());
        if let Type::Dyn(trait_name, _dyn_binds) = &derefed {
            let trait_name = trait_name.clone();
            let dyn_binds = _dyn_binds.clone();
            match self.dyn_method_sig(&trait_name, &dyn_binds, method) {
                Some(sig) => {
                    let owner_method = self.trait_method_owner(&trait_name, method);
                    let owner_trait = owner_method
                        .as_ref()
                        .map(|(o, _, _)| o.clone())
                        .unwrap_or_else(|| trait_name.clone());
                    let has_self = !sig.params.is_empty()
                        && owner_method
                            .as_ref()
                            .map(|(_, _, m)| {
                                m.params
                                    .first()
                                    .map(|(n, _, _)| n == "self")
                                    .unwrap_or(false)
                            })
                            .unwrap_or(false);
                    if owner_method
                        .as_ref()
                        .map(|(_, _, m)| !m.type_params.is_empty())
                        .unwrap_or(false)
                    {
                        self.err(span, "E205", format!("method `{method}` is generic; a generic method cannot be dispatched through `dyn {trait_name}` (call it on a concrete value or through a trait bound)"));
                        for a in args {
                            self.check_expr(a, None);
                        }
                        return Type::Error;
                    }
                    if !has_self {
                        self.err(span, "E102", format!("`{method}` is an associated function of trait `{trait_name}`; it cannot be called on `dyn {trait_name}`"));
                        for a in args {
                            self.check_expr(a, None);
                        }
                        return Type::Error;
                    }
                    if matches!(sig.params.first(), Some(Type::Dyn(..))) {
                        self.err(span, "E205", format!("method `{method}` takes `self` by value; `dyn {trait_name}` dispatch needs `self: &Self` or `self: &mut Self`"));
                    }
                    // An associated type not fixed by a
                    // binding, supertrait constraint, or
                    // default is unknown through the
                    // trait object.
                    fn assoc_param(t: &Type) -> Option<String> {
                        match t {
                            Type::Param(n) => n.strip_prefix("Self::").map(|a| a.to_string()),
                            Type::Option(e)
                            | Type::List(e)
                            | Type::Array(e, _)
                            | Type::Ref(_, e) => assoc_param(e),
                            Type::Result(a, b) => assoc_param(a).or_else(|| assoc_param(b)),
                            Type::Tuple(ts) => ts.iter().find_map(assoc_param),
                            Type::Fn(_, ps, r) => {
                                ps.iter().find_map(assoc_param).or_else(|| assoc_param(r))
                            }
                            Type::Dyn(_, binds) => binds.iter().find_map(|(_, t)| assoc_param(t)),
                            _ => None,
                        }
                    }
                    if let Some(aname) = sig
                        .params
                        .iter()
                        .skip(1)
                        .find_map(assoc_param)
                        .or_else(|| assoc_param(&sig.ret))
                    {
                        self.err(span, "E205", format!("method `{method}` mentions associated type `{aname}`, which is not known through `dyn {trait_name}`; bind it as `dyn {trait_name}<{aname} = ...>`"));
                    }
                    // Closure20-e: `Self` through dyn is
                    // supported at the top level only
                    // (`Self`, `&Self`, `&mut Self` params
                    // unwrap the trait object; a `Self`
                    // return rewraps with the receiver's
                    // vtable). Nested `Self` (e.g.
                    // `List<Self>`) has no such meaning.
                    fn dyn_contains(t: &Type) -> bool {
                        match t {
                            Type::Dyn(..) => true,
                            Type::Ref(_, inner) => dyn_contains(inner),
                            Type::List(e) | Type::Array(e, _) | Type::Option(e) => dyn_contains(e),
                            Type::Result(a, b) => dyn_contains(a) || dyn_contains(b),
                            Type::Tuple(ts) => ts.iter().any(dyn_contains),
                            Type::Fn(_, ps, r) => ps.iter().any(dyn_contains) || dyn_contains(r),
                            // Generic instance encoding
                            // embeds argument type codes.
                            Type::Named(n) => n.contains("$Dyn"),
                            _ => false,
                        }
                    }
                    fn dyn_top_level(t: &Type, trait_name: &str) -> bool {
                        matches!(t, Type::Dyn(n, _) if n == trait_name)
                            || matches!(t, Type::Ref(_, inner)
                                if matches!(&**inner, Type::Dyn(n, _) if n == trait_name))
                            || !dyn_contains(t)
                    }
                    if sig
                        .params
                        .iter()
                        .skip(1)
                        .any(|t| !dyn_top_level(t, &trait_name))
                        || !dyn_top_level(&sig.ret, &trait_name)
                    {
                        self.err(span, "E205", format!("method `{method}` mentions `Self` nested inside another type; only top-level `Self`/`&Self`/`&mut Self` is supported through `dyn {trait_name}`"));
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
                    // Closure24: an annotation on the
                    // trait method itself governs dyn
                    // dispatch.
                    let key = format!("{owner_trait}${method}");
                    self.note_pure_args(&key, args, 1);
                    self.overload_call_keys
                        .insert((span.line, span.col), key.clone());
                    self.check_deprecated(span, &key, &format!("method `{owner_trait}::{method}`"));
                    self.check_must_use(
                        span,
                        &key,
                        &format!("`{trait_name}::{method}`"),
                        discarded,
                    );
                    return self.call_result(&sig);
                }
                None => {
                    self.err(
                        span,
                        "E101",
                        format!("`dyn {trait_name}` has no method `{method}`"),
                    );
                    for a in args {
                        self.check_expr(a, None);
                    }
                    return Type::Error;
                }
            }
        }
        if let Type::Param(pname) = &derefed {
            let bound = self
                .current_type_params
                .iter()
                .find(|(n, _)| n == pname)
                .and_then(|(_, b)| b.clone());
            if let Some(bound) = bound {
                let found = self.bound_method(&bound, method);
                if let Some((trait_name, tdecl, m)) = found {
                    {
                        let m = &m;
                        let raw = self.trait_method_sig(&tdecl, m);
                        let mut subst: HashMap<String, Type> = HashMap::new();
                        subst.insert("Self".to_string(), Type::Param(pname.clone()));
                        // An explicit binding (`T:
                        // Iter<Item = Int>`) or a
                        // supertrait constraint on the
                        // bound fixes `Self::Item`.
                        self.bound_assoc_subst(&bound, pname, &trait_name, &mut subst);
                        // Closure29-d: generic trait
                        // method through a bound: infer
                        // its parameters from explicit
                        // type arguments, the arguments,
                        // and the expected return, exactly
                        // as a concrete generic method.
                        // The receiver parameter itself is
                        // pre-bound so inference cannot
                        // capture it.
                        if !m.type_params.is_empty() {
                            subst.insert(pname.clone(), Type::Param(pname.clone()));
                            if let Some(explicit_tys) = &explicit {
                                if explicit_tys.len() != m.type_params.len() {
                                    self.err(
                                        span,
                                        "E102",
                                        format!(
                                            "method `{method}` takes {} type argument(s), found {}",
                                            m.type_params.len(),
                                            explicit_tys.len()
                                        ),
                                    );
                                }
                                for ((mpname, _), ty) in
                                    m.type_params.iter().zip(explicit_tys.iter())
                                {
                                    subst.insert(mpname.clone(), ty.clone());
                                }
                            }
                            for (arg, pty) in args.iter().zip(raw.params.iter().skip(1)) {
                                if let Some(actual) = self.guess_type(arg) {
                                    Self::unify(&subst_type(pty, &subst), &actual, &mut subst);
                                }
                            }
                            if let Some(exp) = expected {
                                Self::unify(&subst_type(&raw.ret, &subst), exp, &mut subst);
                            }
                            let missing: Vec<&str> = m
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
                                        "cannot infer type argument(s) {} of method `{method}` from its arguments",
                                        missing.join(", ")
                                    ),
                                );
                                for a in args {
                                    self.check_expr(a, None);
                                }
                                return Type::Error;
                            }
                            for (mpname, mbound) in &m.type_params {
                                let ty = subst[mpname].clone();
                                if let Some(mbound) = mbound {
                                    self.check_trait_bound_subst(
                                        span,
                                        &ty,
                                        mbound,
                                        mpname,
                                        Some(&subst),
                                    );
                                }
                            }
                            // Record the instantiation for
                            // YIR: the concrete owner is
                            // only known at monomorphisation,
                            // so key it by trait; lowering
                            // finds it by call span.
                            let arg_tys: Vec<Type> = m
                                .type_params
                                .iter()
                                .map(|(n, _)| subst[n].clone())
                                .collect();
                            let trait_key = format!("$trait${trait_name}${method}");
                            self.call_instantiations.insert(
                                (span.line, span.col, trait_key.clone()),
                                (trait_key.clone(), arg_tys.clone()),
                            );
                            // Explicit turbofish reaches YIR
                            // as `$method$<name>`; record
                            // that alias too (lowering
                            // retargets the trait key to the
                            // concrete owner).
                            self.call_instantiations.insert(
                                (span.line, span.col, format!("$method${method}")),
                                (trait_key, arg_tys),
                            );
                        }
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
                        let key = format!("{trait_name}${method}");
                        self.note_pure_args(&key, args, 1);
                        self.overload_call_keys
                            .insert((span.line, span.col), key.clone());
                        self.check_deprecated(
                            span,
                            &key,
                            &format!("method `{trait_name}::{method}`"),
                        );
                        self.check_must_use(
                            span,
                            &key,
                            &format!("`{trait_name}::{method}`"),
                            discarded,
                        );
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
        if let Some((mut key, mut has_self, mut decl_owner)) = found {
            // Overloaded inherent method: choose by argument
            // types before anything else reads the signature.
            // Candidates merge the whole class chain, so an
            // overload added in a subclass and the inherited
            // set resolve together.
            let method_candidates: Vec<(String, String, bool)> = self
                .method_candidates(&owner, method)
                .into_iter()
                .filter(|(_, _, hs)| *hs)
                .collect();
            if method_candidates.len() > 1 {
                match self.choose_method_overload(span, &owner, method, args, 1) {
                    Some((chosen, chosen_owner)) => {
                        key = chosen;
                        decl_owner = chosen_owner;
                        has_self = true;
                    }
                    None => {
                        for arg in args {
                            self.check_expr(arg, None);
                        }
                        return Type::Error;
                    }
                }
            } else if method_candidates.len() == 1 {
                decl_owner = method_candidates[0].0.clone();
                key = method_candidates[0].1.clone();
                has_self = true;
                self.overload_call_keys
                    .insert((span.line, span.col), key.clone());
            }
            if method == "drop" {
                self.err(
                    span,
                    "E102",
                    format!(
                        "`{decl_owner}::drop` is a destructor and runs automatically when the value leaves scope; it cannot be called explicitly"
                    ),
                );
                for arg in args {
                    self.check_expr(arg, None);
                }
                return Type::Error;
            }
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
            // Closure24: annotation enforcement follows
            // the selected overload exactly.
            self.note_pure_args(&key, args, 1);
            self.check_deprecated(span, &key, &format!("method `{decl_owner}::{method}`"));
            self.check_must_use(span, &key, &format!("`{decl_owner}::{method}`"), discarded);
            let raw = self.fns.get(&key).cloned().unwrap();
            // Generic method (`fn wrap<T>(...)`): infer the
            // method's type arguments from the call arguments,
            // instantiate like a generic function, and record
            // the instantiation for YIR. No virtual dispatch:
            // the declaring class's implementation is called.
            if let Some(tpl) = self.generic_fns.get(&key).cloned() {
                let mut subst: HashMap<String, Type> = HashMap::new();
                if let Some(explicit_tys) = &explicit {
                    if explicit_tys.len() != tpl.type_params.len() {
                        self.err(
                            span,
                            "E102",
                            format!(
                                "method `{method}` takes {} type argument(s), found {}",
                                tpl.type_params.len(),
                                explicit_tys.len()
                            ),
                        );
                    }
                    for ((pname, _), ty) in tpl.type_params.iter().zip(explicit_tys.iter()) {
                        subst.insert(pname.clone(), ty.clone());
                    }
                }
                for (arg, pty) in args.iter().zip(raw.params.iter().skip(1)) {
                    if let Some(actual) = self.guess_type(arg) {
                        Self::unify(pty, &actual, &mut subst);
                    }
                }
                // Inference from the expected return type:
                // `let n: Int = s.make();`
                if let Some(exp) = expected {
                    Self::unify(&raw.ret, exp, &mut subst);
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
                            "cannot infer type argument(s) {} of method `{method}` from its arguments",
                            missing.join(", ")
                        ),
                    );
                    for a in args {
                        self.check_expr(a, None);
                    }
                    return Type::Error;
                }
                for (pname, bound) in &tpl.type_params {
                    let ty = subst[pname].clone();
                    if let Some(trait_name) = bound {
                        self.check_trait_bound_subst(span, &ty, trait_name, pname, Some(&subst));
                    }
                }
                let arg_tys: Vec<Type> = tpl
                    .type_params
                    .iter()
                    .map(|(n, _)| subst[n].clone())
                    .collect();
                let mangled = format!(
                    "{}${}",
                    key,
                    arg_tys.iter().map(type_code).collect::<Vec<_>>().join("$")
                );
                self.call_instantiations.insert(
                    (span.line, span.col, key.clone()),
                    (key.clone(), arg_tys.clone()),
                );
                // Explicit generic-method call sites reach
                // YIR as `$method$<name>`; record that alias
                // too so lowering finds the instantiation.
                self.call_instantiations.insert(
                    (span.line, span.col, format!("$method${method}")),
                    (key.clone(), arg_tys),
                );
                if !self.fns.contains_key(&mangled) {
                    let concrete = FnSig {
                        params: raw.params.iter().map(|t| subst_type(t, &subst)).collect(),
                        ret: subst_type(&raw.ret, &subst),
                        is_async: raw.is_async,
                    };
                    self.fns.insert(mangled.clone(), concrete);
                    if !subst.values().any(type_contains_param) {
                        self.instantiations
                            .push((tpl.clone(), mangled.clone(), subst.clone()));
                    }
                }
                let sig = self.fns.get(&mangled).cloned().unwrap();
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
            if let Some((_, decl)) = self.declared_method_by_key(&decl_owner, &key) {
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
            (Type::Named(name), "is_done") if name.starts_with("Task$") => {
                if !args.is_empty() {
                    self.err(span, "E102", "`is_done` takes no arguments");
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
            (Type::List(elem), "get") | (Type::Array(elem, _), "get") => {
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
            (Type::List(elem), "resize") => {
                self.check_mutable_base(span, base, &bt, "resize");
                self.check_args_vs_receiver(span, base, true, args);
                if args.len() != 2 {
                    self.err(span, "E102", "`resize` takes length and value");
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
            (Type::List(elem), "contains") | (Type::Array(elem, _), "contains") => {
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
            (Type::List(_), "is_empty")
            | (Type::Array(_, _), "is_empty")
            | (Type::Str, "is_empty") => {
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
            (Type::List(_), "len") | (Type::Array(_, _), "len") | (Type::Str, "len") => {
                if !args.is_empty() {
                    self.err(span, "E102", "`len` takes no arguments");
                    for a in args {
                        self.check_expr(a, None);
                    }
                }
                Type::Int
            }
            (Type::Char, m)
                if matches!(
                    m,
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
                ) =>
            {
                if !args.is_empty() {
                    self.err(span, "E102", format!("`{method}` takes no arguments"));
                    for a in args {
                        self.check_expr(a, None);
                    }
                }
                match m {
                    "to_uppercase" | "to_lowercase" => Type::Char,
                    "code_point" => Type::Int,
                    _ => Type::Bool,
                }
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
                // Closure23: a qualified variant pattern
                // (`Mood::Wild`, loader-rewritten
                // `v2$Mood::Wild` for `v2::Mood::Wild`)
                // names its owner enum, which must be
                // the scrutinee's enum; the variant
                // itself is the last segment.
                let (pattern_owner, variant_name) = match vname.rsplit_once("::") {
                    Some((owner, variant)) => (Some(owner.to_string()), variant.to_string()),
                    None => (None, vname.clone()),
                };
                let vname = &variant_name;
                // Pattern-matching downcast (closure batch 12):
                // `Dog(d)` / `Dog` against a class scrutinee
                // tests the dynamic class and binds the value
                // at the narrower type. The target must be
                // related to the static type, as `downcast`.
                let class_target = match st {
                    Type::Named(encoded)
                        if pattern_owner.is_none()
                            && self.classes.contains_key(vname)
                            && self.classes.contains_key(encoded) =>
                    {
                        Some(encoded.clone())
                    }
                    _ => None,
                };
                if let Some(encoded) = class_target {
                    if !self.is_subclass(vname, &encoded) && !self.is_subclass(&encoded, vname) {
                        self.err(
                            span,
                            "E102",
                            format!(
                                "cannot match `{}` as unrelated class `{vname}`: neither is an ancestor of the other",
                                st.display()
                            ),
                        );
                    } else {
                        if names.len() > 1 {
                            self.err(
                                span,
                                "E102",
                                format!(
                                    "class pattern `{vname}` binds at most one value, pattern binds {}",
                                    names.len()
                                ),
                            );
                        }
                        if let Some(b) = names.first() {
                            if b != "_" {
                                bindings.push((b.clone(), Type::Named(vname.clone())));
                            }
                        }
                        if self.is_subclass(&encoded, vname) {
                            *has_wildcard = true;
                        } else {
                            covered.insert(format!("class:{vname}"));
                        }
                    }
                } else {
                    if let Some(owner) = &pattern_owner {
                        let owner_matches = match st {
                            Type::Named(encoded) => {
                                encoded == owner
                                    || encoded.split('$').next() == Some(owner.as_str())
                            }
                            Type::Option(_) => owner == "Option",
                            Type::Result(..) => owner == "Result",
                            Type::Error => true,
                            _ => false,
                        };
                        if !owner_matches {
                            self.err(
                                span,
                                "E101",
                                format!(
                                    "pattern `{owner}::{vname}` does not match scrutinee {}",
                                    st.display()
                                ),
                            );
                        }
                    }
                    let variants = self.variants_of(st);
                    match variants {
                        Some(vs) => match vs.iter().find(|(n, _)| n == vname) {
                            Some((_, payload)) => {
                                // Closure16-e: matching a
                                // deprecated variant is E205.
                                if let Type::Named(owner) = st {
                                    let base_owner = owner.split('$').next().unwrap_or(owner);
                                    self.check_deprecated(
                                        span,
                                        &format!("{owner}$variant${vname}"),
                                        &format!("variant `{owner}::{vname}`"),
                                    );
                                    if base_owner != owner {
                                        self.check_deprecated(
                                            span,
                                            &format!("{base_owner}$variant${vname}"),
                                            &format!("variant `{base_owner}::{vname}`"),
                                        );
                                    }
                                }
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
                            None => {
                                let hint =
                                    suggestion_suffix(vname, vs.iter().map(|(n, _)| n.as_str()));
                                self.err(
                                    span,
                                    "E101",
                                    format!("{} has no variant `{vname}`{hint}", st.display()),
                                )
                            }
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
                // Closure50-a: a UInt128 bound above i128::MAX
                // is stored as its two's-complement bit pattern
                // in `value`; order those bounds as u128. An
                // unsuffixed negative bound already drew a range
                // error above and keys as 0 here so it does not
                // cascade into a second "empty range" error.
                let bound_key = |b: &crate::ast::RangeBound| -> u128 {
                    if b.suffix == Some(crate::ast::NumSuffix::U128) || b.value >= 0 {
                        b.value as u128
                    } else {
                        0
                    }
                };
                let empty = match (lo, hi) {
                    (Some(lo), Some(hi)) if *st == Type::UInt128 => {
                        if *inclusive {
                            bound_key(lo) > bound_key(hi)
                        } else {
                            bound_key(lo) >= bound_key(hi)
                        }
                    }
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
                    let bound_text = |b: Option<&crate::ast::RangeBound>| -> String {
                        match b {
                            Some(b) if *st == Type::UInt128 => bound_key(b).to_string(),
                            Some(b) => b.value.to_string(),
                            None => String::new(),
                        }
                    };
                    let text = format!(
                        "{}..{}{}",
                        bound_text(lo.as_ref()),
                        if *inclusive { "=" } else { "" },
                        bound_text(hi.as_ref())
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
                    // Struct-pattern downcast (closure batch
                    // 12): `Dog { breed, .. }` against an
                    // `Animal` scrutinee tests the dynamic
                    // class, then binds Dog's (flattened)
                    // fields. Related classes only.
                    let target = if base == *name {
                        Some(encoded.clone())
                    } else if self.classes.contains_key(name)
                        && self.classes.contains_key(encoded)
                        && (self.is_subclass(name, encoded) || self.is_subclass(encoded, name))
                    {
                        Some(name.clone())
                    } else {
                        None
                    };
                    let always_matches = target
                        .as_ref()
                        .map(|t| !self.classes.contains_key(t) || self.is_subclass(encoded, t))
                        .unwrap_or(false);
                    let target_name = target.clone().unwrap_or_default();
                    if target.is_none() {
                        self.err(
                            span,
                            "E102",
                            format!("struct pattern `{name}` cannot match {}", st.display()),
                        );
                    } else if let Some(info) = self.structs.get(&target_name).cloned() {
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
                                        self.lookup_field(&target_name, field)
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
                            if always_matches {
                                *has_wildcard = true;
                            } else {
                                covered.insert(format!("class:{name}"));
                            }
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
                        pure_closure: false,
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
                collect_int_intervals(&arm.pattern, 0, 0x10FFFF, false, &mut int_intervals);
            } else if st == Type::UInt128 {
                // Closure50-a: UInt128 intervals are mapped
                // through the order-preserving sign-bit flip
                // (see collect_int_intervals), so the full
                // range is i128::MIN..=i128::MAX in key space.
                collect_int_intervals(&arm.pattern, i128::MIN, i128::MAX, true, &mut int_intervals);
            } else if let Some((min, max)) = st.int_range() {
                collect_int_intervals(&arm.pattern, min, max, false, &mut int_intervals);
            }
            guard_state = self.snapshot_moved();
            let arm_expected = expected.cloned().or_else(|| result_ty.clone());
            let arm_ty = match &arm.body {
                ArmBody::Expr(e) => self.check_expr(e, arm_expected.as_ref()),
                ArmBody::Block(b) => self.check_block(b, arm_expected.as_ref()),
            };
            result_ty = Some(match result_ty {
                None => arm_ty,
                Some(prev) => self.branch_result(arm.span, prev, arm_ty, "match arm"),
            });
            self.scopes.pop();
            arm_states.push(self.snapshot_moved());
        }

        // Sealed-class exhaustiveness (closure batch 12):
        // unguarded downcast arms covering every direct
        // subclass of a sealed scrutinee are exhaustive
        // with no wildcard (sealed = same-file subclasses,
        // closed world). A covered intermediate class
        // covers its whole subtree.
        if !has_wildcard {
            if let Type::Named(encoded) = &st {
                if self
                    .classes
                    .get(encoded)
                    .map(|c| c.is_sealed)
                    .unwrap_or(false)
                {
                    let direct: Vec<String> = self
                        .class_order
                        .iter()
                        .filter(|c| self.classes[*c].parent.as_deref() == Some(encoded.as_str()))
                        .cloned()
                        .collect();
                    if !direct.is_empty()
                        && direct.iter().all(|sub| {
                            covered.iter().any(|entry| {
                                entry
                                    .strip_prefix("class:")
                                    .map(|t| self.is_subclass(sub, t))
                                    .unwrap_or(false)
                            })
                        })
                    {
                        has_wildcard = true;
                    }
                }
            }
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
                    } else if st == Type::UInt128
                        && int_intervals_cover_all(&int_intervals, i128::MIN, i128::MAX)
                    {
                        // Range/literal arms jointly cover every
                        // UInt128 value (key space, see above).
                    } else if st != Type::UInt128
                        && st.int_range().is_some_and(|(min, max)| {
                            int_intervals_cover_all(&int_intervals, min, max)
                        })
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
fn collect_int_intervals(
    p: &Pattern,
    min: i128,
    max: i128,
    uint128: bool,
    out: &mut Vec<(i128, i128)>,
) {
    // Closure50-a: for a UInt128 scrutinee, map each bound's
    // u128 bit pattern through the order-preserving sign-bit
    // flip into i128 key space (0 -> i128::MIN, u128::MAX ->
    // i128::MAX), so intervals above i128::MAX are exact.
    // An unsuffixed negative bound (already a range error)
    // keys below every real bound and contributes nothing
    // useful, which keeps the match non-exhaustive as it
    // should be until the error is fixed.
    let key = |value: i128, suffixed_u128: bool| -> i128 {
        if uint128 {
            if suffixed_u128 || value >= 0 {
                ((value as u128) ^ (1u128 << 127)) as i128
            } else {
                i128::MIN
            }
        } else {
            value
        }
    };
    match p {
        Pattern::Literal(LitPat::Int(n)) => {
            let n = key(*n as i128, false);
            out.push((n, n));
        }
        Pattern::Literal(LitPat::Num(v)) => {
            if let crate::ast::NumValue::UInt128(n) = v {
                let n = key(*n as i128, true);
                out.push((n, n));
            } else if let Some(n) = v.int_value() {
                let n = key(n, false);
                out.push((n, n));
            } else if let crate::ast::NumValue::Char(c) = v {
                out.push((*c as i128, *c as i128));
            }
        }
        Pattern::Range { lo, hi, inclusive } => {
            let bound_key = |b: &crate::ast::RangeBound| {
                key(b.value, b.suffix == Some(crate::ast::NumSuffix::U128))
            };
            let start = lo.as_ref().map(bound_key).unwrap_or(min);
            let end = match hi {
                Some(b) if *inclusive => bound_key(b),
                // Exclusive end at the type minimum is an
                // empty range (already diagnosed); saturating
                // keeps it empty instead of wrapping.
                Some(b) => bound_key(b).saturating_sub(1),
                None => max,
            };
            if start <= end {
                out.push((start, end));
            }
        }
        Pattern::Or(alts) => {
            for alt in alts {
                collect_int_intervals(alt, min, max, uint128, out);
            }
        }
        Pattern::At(_, inner) => collect_int_intervals(inner, min, max, uint128, out),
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
        // Closure50-a: `end + 1` overflowed at i128::MAX
        // (a full-cover Int128 match was reported
        // non-exhaustive); reaching `max` is coverage.
        if end >= max {
            return true;
        }
        next = next.max(end + 1);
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
                    SelectArmKind::Send {
                        binding,
                        channel,
                        value,
                    } => {
                        collect_free_expr(channel, bound, free);
                        collect_free_expr(value, bound, free);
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
        Type::Dyn(_, binds) => binds.iter().any(|(_, t)| type_contains_param(t)),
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
                    SelectArmKind::Send {
                        binding,
                        channel,
                        value,
                    } => {
                        collect_const_refs(channel, bound, out);
                        collect_const_refs(value, bound, out);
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
fn collect_generic_call_spans_block(b: &Block, out: &mut Vec<(usize, usize, String)>) {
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

fn collect_generic_call_spans(e: &Expr, out: &mut Vec<(usize, usize, String)>) {
    match &e.kind {
        ExprKind::Call(c, args) => {
            // Method calls record under `owner$method` and
            // `$method$<name>`; push both spellings plus the
            // plain callee name, lookup misses are ignored.
            match &c.kind {
                ExprKind::Name(n) => out.push((e.span.line, e.span.col, n.clone())),
                ExprKind::Field(_, m) => {
                    out.push((e.span.line, e.span.col, format!("$method${m}")));
                }
                _ => {}
            }
            collect_generic_call_spans(c, out);
            for a in args {
                collect_generic_call_spans(a, out);
            }
        }
        ExprKind::GenericCall(name, _, args) => {
            out.push((e.span.line, e.span.col, name.clone()));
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
                    SelectArmKind::Send { channel, value, .. } => {
                        collect_generic_call_spans(channel, out);
                        collect_generic_call_spans(value, out);
                    }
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

// ---- `@derive` synthesis helpers (extended/generic classes) ----
// These build the same shapes the parser's struct derive
// builds, but from checker `Type`s over the flattened field
// set. Generated names use `$`, which user code cannot write.

fn derive_ex(kind: ExprKind, span: Span) -> Expr {
    Expr { kind, span }
}
fn derive_name(name: &str, span: Span) -> Expr {
    derive_ex(ExprKind::Name(name.to_string()), span)
}
fn derive_call(name: &str, args: Vec<Expr>, span: Span) -> Expr {
    derive_ex(
        ExprKind::Call(Box::new(derive_name(name, span)), args),
        span,
    )
}
fn derive_method(base: Expr, method: &str, args: Vec<Expr>, span: Span) -> Expr {
    derive_ex(
        ExprKind::Call(
            Box::new(derive_ex(
                ExprKind::Field(Box::new(base), method.to_string()),
                span,
            )),
            args,
        ),
        span,
    )
}
fn derive_type_expr(ty: &Type, span: Span) -> TypeExpr {
    match ty {
        Type::Named(n) => TypeExpr::Named(n.clone(), span),
        Type::Param(n) => TypeExpr::Named(n.clone(), span),
        Type::List(inner) => TypeExpr::List(Box::new(derive_type_expr(inner, span)), span),
        Type::Option(inner) => TypeExpr::Option(Box::new(derive_type_expr(inner, span)), span),
        Type::Result(ok, err) => TypeExpr::Result(
            Box::new(derive_type_expr(ok, span)),
            Box::new(derive_type_expr(err, span)),
            span,
        ),
        Type::Tuple(items) => TypeExpr::Tuple(
            items.iter().map(|t| derive_type_expr(t, span)).collect(),
            span,
        ),
        Type::Ref(mutable, inner) => {
            TypeExpr::Ref(*mutable, Box::new(derive_type_expr(inner, span)), span)
        }
        other => TypeExpr::Named(other.display(), span),
    }
}

fn derive_ok(value: Expr, ty: &Type, span: Span) -> Expr {
    derive_ex(
        ExprKind::GenericCall(
            "data_ok".into(),
            vec![derive_type_expr(ty, span)],
            vec![value],
        ),
        span,
    )
}
fn derive_ref(value: Expr, span: Span) -> Expr {
    derive_ex(ExprKind::Unary(UnOp::Ref, Box::new(value)), span)
}
fn derive_is_primitive(ty: &Type) -> bool {
    matches!(
        ty,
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
    )
}

fn derive_clone_value(value: Expr, ty: &Type, span: Span) -> Expr {
    match ty {
        _ if derive_is_primitive(ty) => value,
        Type::Str => {
            let len = derive_method(value.clone(), "len", Vec::new(), span);
            derive_method(
                value,
                "slice",
                vec![derive_ex(ExprKind::Int(0), span), len],
                span,
            )
        }
        Type::List(inner) => {
            // { var $out = []; var $i = 0;
            //   while $i < value.len() {
            //     $out.push(clone(value[$i])); $i += 1; }
            //   $out }
            let elem = derive_clone_value(
                derive_ex(
                    ExprKind::Index(Box::new(value.clone()), Box::new(derive_name("$i", span))),
                    span,
                ),
                inner,
                span,
            );
            derive_ex(
                ExprKind::Block(Block {
                    stmts: vec![
                        Stmt::Let {
                            name: "$out".into(),
                            span,
                            mutable: true,
                            ty: Some(derive_type_expr(ty, span)),
                            value: derive_ex(ExprKind::ListLit(Vec::new()), span),
                        },
                        Stmt::Let {
                            name: "$i".into(),
                            span,
                            mutable: true,
                            ty: None,
                            value: derive_ex(ExprKind::Int(0), span),
                        },
                        Stmt::While {
                            is_loop: false,
                            invariants: Vec::new(),
                            variant: None,
                            label: None,
                            span,
                            cond: derive_ex(
                                ExprKind::Binary(
                                    BinOp::Lt,
                                    Box::new(derive_name("$i", span)),
                                    Box::new(derive_method(value, "len", Vec::new(), span)),
                                ),
                                span,
                            ),
                            body: Block {
                                stmts: vec![
                                    Stmt::Expr(derive_method(
                                        derive_name("$out", span),
                                        "push",
                                        vec![elem],
                                        span,
                                    )),
                                    Stmt::Assign {
                                        place: derive_name("$i", span),
                                        value: derive_ex(
                                            ExprKind::Binary(
                                                BinOp::Add,
                                                Box::new(derive_name("$i", span)),
                                                Box::new(derive_ex(ExprKind::Int(1), span)),
                                            ),
                                            span,
                                        ),
                                        span,
                                        compound: None,
                                    },
                                ],
                                tail: None,
                                span,
                            },
                        },
                    ],
                    tail: Some(Box::new(derive_name("$out", span))),
                    span,
                }),
                span,
            )
        }
        Type::Option(inner) => {
            let some = derive_ex(
                ExprKind::Call(
                    Box::new(derive_ex(
                        ExprKind::Qualified(vec!["Option".into(), "Some".into()]),
                        span,
                    )),
                    vec![derive_clone_value(derive_name("$v", span), inner, span)],
                ),
                span,
            );
            derive_ex(
                ExprKind::Match(
                    Box::new(value),
                    vec![
                        Arm {
                            pattern: Pattern::Variant("Some".into(), vec!["$v".into()]),
                            guard: None,
                            body: ArmBody::Expr(some),
                            span,
                        },
                        Arm {
                            pattern: Pattern::Variant("None".into(), Vec::new()),
                            guard: None,
                            body: ArmBody::Expr(derive_ex(
                                ExprKind::Qualified(vec!["Option".into(), "None".into()]),
                                span,
                            )),
                            span,
                        },
                    ],
                ),
                span,
            )
        }
        Type::Result(ok, err) => {
            let ok_arm = derive_ex(
                ExprKind::Call(
                    Box::new(derive_ex(
                        ExprKind::Qualified(vec!["Result".into(), "Ok".into()]),
                        span,
                    )),
                    vec![derive_clone_value(derive_name("$v", span), ok, span)],
                ),
                span,
            );
            let err_arm = derive_ex(
                ExprKind::Call(
                    Box::new(derive_ex(
                        ExprKind::Qualified(vec!["Result".into(), "Err".into()]),
                        span,
                    )),
                    vec![derive_clone_value(derive_name("$e", span), err, span)],
                ),
                span,
            );
            derive_ex(
                ExprKind::Match(
                    Box::new(value),
                    vec![
                        Arm {
                            pattern: Pattern::Variant("Ok".into(), vec!["$v".into()]),
                            guard: None,
                            body: ArmBody::Expr(ok_arm),
                            span,
                        },
                        Arm {
                            pattern: Pattern::Variant("Err".into(), vec!["$e".into()]),
                            guard: None,
                            body: ArmBody::Expr(err_arm),
                            span,
                        },
                    ],
                ),
                span,
            )
        }
        Type::Tuple(elems) => {
            let items: Vec<Expr> = elems
                .iter()
                .enumerate()
                .map(|(i, t)| {
                    derive_clone_value(
                        derive_ex(
                            ExprKind::Field(Box::new(value.clone()), i.to_string()),
                            span,
                        ),
                        t,
                        span,
                    )
                })
                .collect();
            derive_ex(ExprKind::TupleLit(items), span)
        }
        // Named class/struct/enum, generic instance, or a type
        // parameter bounded by `Clone`: the `clone` method.
        _ => derive_method(value, "clone", Vec::new(), span),
    }
}

fn derive_eq_value(a: Expr, b: Expr, ty: &Type, span: Span) -> Expr {
    match ty {
        _ if derive_is_primitive(ty) || matches!(ty, Type::Str) => {
            derive_ex(ExprKind::Binary(BinOp::Eq, Box::new(a), Box::new(b)), span)
        }
        Type::List(inner) => {
            // a.len() == b.len() && every element eq (index
            // loop; elements are compared, never moved out
            // when Copy, cloned-by-eq otherwise via `eq`).
            let elem_eq = derive_eq_value(
                derive_ex(
                    ExprKind::Index(Box::new(a.clone()), Box::new(derive_name("$i", span))),
                    span,
                ),
                derive_ex(
                    ExprKind::Index(Box::new(b.clone()), Box::new(derive_name("$i", span))),
                    span,
                ),
                inner,
                span,
            );
            derive_ex(
                ExprKind::Block(Block {
                    stmts: vec![
                        Stmt::Let {
                            name: "$eq".into(),
                            span,
                            mutable: true,
                            ty: None,
                            value: derive_ex(
                                ExprKind::Binary(
                                    BinOp::Eq,
                                    Box::new(derive_method(a.clone(), "len", Vec::new(), span)),
                                    Box::new(derive_method(b.clone(), "len", Vec::new(), span)),
                                ),
                                span,
                            ),
                        },
                        Stmt::Let {
                            name: "$i".into(),
                            span,
                            mutable: true,
                            ty: None,
                            value: derive_ex(ExprKind::Int(0), span),
                        },
                        Stmt::While {
                            is_loop: false,
                            invariants: Vec::new(),
                            variant: None,
                            label: None,
                            span,
                            cond: derive_ex(
                                ExprKind::Binary(
                                    BinOp::And,
                                    Box::new(derive_name("$eq", span)),
                                    Box::new(derive_ex(
                                        ExprKind::Binary(
                                            BinOp::Lt,
                                            Box::new(derive_name("$i", span)),
                                            Box::new(derive_method(a, "len", Vec::new(), span)),
                                        ),
                                        span,
                                    )),
                                ),
                                span,
                            ),
                            body: Block {
                                stmts: vec![
                                    Stmt::Assign {
                                        place: derive_name("$eq", span),
                                        value: elem_eq,
                                        span,
                                        compound: None,
                                    },
                                    Stmt::Assign {
                                        place: derive_name("$i", span),
                                        value: derive_ex(
                                            ExprKind::Binary(
                                                BinOp::Add,
                                                Box::new(derive_name("$i", span)),
                                                Box::new(derive_ex(ExprKind::Int(1), span)),
                                            ),
                                            span,
                                        ),
                                        span,
                                        compound: None,
                                    },
                                ],
                                tail: None,
                                span,
                            },
                        },
                    ],
                    tail: Some(Box::new(derive_name("$eq", span))),
                    span,
                }),
                span,
            )
        }
        Type::Option(inner) => {
            let some_arm = derive_ex(
                ExprKind::Match(
                    Box::new(b.clone()),
                    vec![
                        Arm {
                            pattern: Pattern::Variant("Some".into(), vec!["$b".into()]),
                            guard: None,
                            body: ArmBody::Expr(derive_eq_value(
                                derive_name("$a", span),
                                derive_name("$b", span),
                                inner,
                                span,
                            )),
                            span,
                        },
                        Arm {
                            pattern: Pattern::Wildcard,
                            guard: None,
                            body: ArmBody::Expr(derive_ex(ExprKind::Bool(false), span)),
                            span,
                        },
                    ],
                ),
                span,
            );
            let none_arm = derive_ex(
                ExprKind::Match(
                    Box::new(b),
                    vec![
                        Arm {
                            pattern: Pattern::Variant("None".into(), Vec::new()),
                            guard: None,
                            body: ArmBody::Expr(derive_ex(ExprKind::Bool(true), span)),
                            span,
                        },
                        Arm {
                            pattern: Pattern::Wildcard,
                            guard: None,
                            body: ArmBody::Expr(derive_ex(ExprKind::Bool(false), span)),
                            span,
                        },
                    ],
                ),
                span,
            );
            derive_ex(
                ExprKind::Match(
                    Box::new(a),
                    vec![
                        Arm {
                            pattern: Pattern::Variant("Some".into(), vec!["$a".into()]),
                            guard: None,
                            body: ArmBody::Expr(some_arm),
                            span,
                        },
                        Arm {
                            pattern: Pattern::Variant("None".into(), Vec::new()),
                            guard: None,
                            body: ArmBody::Expr(none_arm),
                            span,
                        },
                    ],
                ),
                span,
            )
        }
        Type::Tuple(elems) => {
            let mut body = derive_ex(ExprKind::Bool(true), span);
            for (i, t) in elems.iter().enumerate() {
                let cmp = derive_eq_value(
                    derive_ex(ExprKind::Field(Box::new(a.clone()), i.to_string()), span),
                    derive_ex(ExprKind::Field(Box::new(b.clone()), i.to_string()), span),
                    t,
                    span,
                );
                body = derive_ex(
                    ExprKind::Binary(BinOp::And, Box::new(body), Box::new(cmp)),
                    span,
                );
            }
            body
        }
        _ => derive_method(a, "eq", vec![derive_ref(b, span)], span),
    }
}

fn derive_debug_value(value: Expr, ty: &Type, span: Span) -> Expr {
    match ty {
        _ if derive_is_primitive(ty) || matches!(ty, Type::Str) => {
            derive_call("to_string", vec![value], span)
        }
        Type::List(inner) => {
            let elem = derive_debug_value(
                derive_ex(
                    ExprKind::Index(Box::new(value.clone()), Box::new(derive_name("$i", span))),
                    span,
                ),
                inner,
                span,
            );
            derive_ex(
                ExprKind::Block(Block {
                    stmts: vec![
                        Stmt::Let {
                            name: "$out".into(),
                            span,
                            mutable: true,
                            ty: None,
                            value: derive_ex(ExprKind::Str("[".into()), span),
                        },
                        Stmt::Let {
                            name: "$i".into(),
                            span,
                            mutable: true,
                            ty: None,
                            value: derive_ex(ExprKind::Int(0), span),
                        },
                        Stmt::While {
                            is_loop: false,
                            invariants: Vec::new(),
                            variant: None,
                            label: None,
                            span,
                            cond: derive_ex(
                                ExprKind::Binary(
                                    BinOp::Lt,
                                    Box::new(derive_name("$i", span)),
                                    Box::new(derive_method(value, "len", Vec::new(), span)),
                                ),
                                span,
                            ),
                            body: Block {
                                stmts: vec![
                                    Stmt::If {
                                        cond: derive_ex(
                                            ExprKind::Binary(
                                                BinOp::Gt,
                                                Box::new(derive_name("$i", span)),
                                                Box::new(derive_ex(ExprKind::Int(0), span)),
                                            ),
                                            span,
                                        ),
                                        then: Block {
                                            stmts: vec![Stmt::Assign {
                                                place: derive_name("$out", span),
                                                value: derive_ex(
                                                    ExprKind::Binary(
                                                        BinOp::Add,
                                                        Box::new(derive_name("$out", span)),
                                                        Box::new(derive_ex(
                                                            ExprKind::Str(", ".into()),
                                                            span,
                                                        )),
                                                    ),
                                                    span,
                                                ),
                                                span,
                                                compound: None,
                                            }],
                                            tail: None,
                                            span,
                                        },
                                        els: None,
                                        span,
                                    },
                                    Stmt::Assign {
                                        place: derive_name("$out", span),
                                        value: derive_ex(
                                            ExprKind::Binary(
                                                BinOp::Add,
                                                Box::new(derive_name("$out", span)),
                                                Box::new(elem),
                                            ),
                                            span,
                                        ),
                                        span,
                                        compound: None,
                                    },
                                    Stmt::Assign {
                                        place: derive_name("$i", span),
                                        value: derive_ex(
                                            ExprKind::Binary(
                                                BinOp::Add,
                                                Box::new(derive_name("$i", span)),
                                                Box::new(derive_ex(ExprKind::Int(1), span)),
                                            ),
                                            span,
                                        ),
                                        span,
                                        compound: None,
                                    },
                                ],
                                tail: None,
                                span,
                            },
                        },
                    ],
                    tail: Some(Box::new(derive_ex(
                        ExprKind::Binary(
                            BinOp::Add,
                            Box::new(derive_name("$out", span)),
                            Box::new(derive_ex(ExprKind::Str("]".into()), span)),
                        ),
                        span,
                    ))),
                    span,
                }),
                span,
            )
        }
        Type::Option(inner) => {
            let some = derive_ex(
                ExprKind::Binary(
                    BinOp::Add,
                    Box::new(derive_ex(
                        ExprKind::Binary(
                            BinOp::Add,
                            Box::new(derive_ex(ExprKind::Str("Some(".into()), span)),
                            Box::new(derive_debug_value(derive_name("$v", span), inner, span)),
                        ),
                        span,
                    )),
                    Box::new(derive_ex(ExprKind::Str(")".into()), span)),
                ),
                span,
            );
            derive_ex(
                ExprKind::Match(
                    Box::new(value),
                    vec![
                        Arm {
                            pattern: Pattern::Variant("Some".into(), vec!["$v".into()]),
                            guard: None,
                            body: ArmBody::Expr(some),
                            span,
                        },
                        Arm {
                            pattern: Pattern::Variant("None".into(), Vec::new()),
                            guard: None,
                            body: ArmBody::Expr(derive_ex(ExprKind::Str("None".into()), span)),
                            span,
                        },
                    ],
                ),
                span,
            )
        }
        _ => derive_method(value, "debug", Vec::new(), span),
    }
}

fn derive_default_value(ty: &Type, span: Span) -> Expr {
    match ty {
        Type::Bool => derive_ex(ExprKind::Bool(false), span),
        Type::Int => derive_ex(ExprKind::Int(0), span),
        Type::Int8 => derive_ex(ExprKind::Num(NumValue::Int8(0)), span),
        Type::Int16 => derive_ex(ExprKind::Num(NumValue::Int16(0)), span),
        Type::Int32 => derive_ex(ExprKind::Num(NumValue::Int32(0)), span),
        Type::Byte => derive_ex(ExprKind::Num(NumValue::Byte(0)), span),
        Type::UInt16 => derive_ex(ExprKind::Num(NumValue::UInt16(0)), span),
        Type::UInt32 => derive_ex(ExprKind::Num(NumValue::UInt32(0)), span),
        Type::UInt64 => derive_ex(ExprKind::Num(NumValue::UInt64(0)), span),
        Type::Float => derive_ex(ExprKind::Float(0.0), span),
        Type::Float32 => derive_ex(ExprKind::Num(NumValue::Float32(0.0)), span),
        Type::Char => derive_ex(ExprKind::Num(NumValue::Char('\0')), span),
        Type::Str => derive_ex(ExprKind::Str(String::new()), span),
        Type::Unit => derive_ex(ExprKind::TupleLit(Vec::new()), span),
        Type::List(_) => derive_ex(ExprKind::ListLit(Vec::new()), span),
        Type::Option(_) => derive_ex(
            ExprKind::Qualified(vec!["Option".into(), "None".into()]),
            span,
        ),
        Type::Tuple(elems) => derive_ex(
            ExprKind::TupleLit(
                elems
                    .iter()
                    .map(|t| derive_default_value(t, span))
                    .collect(),
            ),
            span,
        ),
        Type::Named(n) => {
            let base = Checker::base_owner_name(n);
            derive_ex(
                ExprKind::Call(
                    Box::new(derive_ex(
                        ExprKind::Qualified(vec![base, "default".into()]),
                        span,
                    )),
                    Vec::new(),
                ),
                span,
            )
        }
        Type::Param(n) => derive_ex(
            ExprKind::Call(
                Box::new(derive_ex(
                    ExprKind::Qualified(vec![n.clone(), "default".into()]),
                    span,
                )),
                Vec::new(),
            ),
            span,
        ),
        _ => derive_ex(ExprKind::Int(0), span),
    }
}

fn derive_encode_value(value: Expr, ty: &Type, span: Span) -> Expr {
    match ty {
        Type::Int => derive_call("data_encode_int", vec![value], span),
        Type::UInt64 => derive_call("data_encode_uint64", vec![value], span),
        Type::Int8 | Type::Int16 | Type::Int32 | Type::Byte | Type::UInt16 | Type::UInt32 => {
            derive_call(
                "data_encode_int",
                vec![derive_call("toInt", vec![value], span)],
                span,
            )
        }
        Type::Float => derive_call("data_encode_float", vec![value], span),
        Type::Float32 => derive_call(
            "data_encode_float",
            vec![derive_call("toFloat", vec![value], span)],
            span,
        ),
        Type::Bool => derive_call("data_encode_bool", vec![value], span),
        Type::Str => derive_call("data_encode_string", vec![value], span),
        Type::Char => derive_call("data_encode_char", vec![value], span),
        Type::Unit => derive_ok(
            derive_call("json_null", Vec::new(), span),
            &Type::Named("Json".into()),
            span,
        ),
        Type::Option(inner) => {
            let some = derive_encode_value(derive_name("$v", span), inner, span);
            derive_ex(
                ExprKind::Match(
                    Box::new(value),
                    vec![
                        Arm {
                            pattern: Pattern::Variant("Some".into(), vec!["$v".into()]),
                            guard: None,
                            body: ArmBody::Expr(some),
                            span,
                        },
                        Arm {
                            pattern: Pattern::Variant("None".into(), Vec::new()),
                            guard: None,
                            body: ArmBody::Expr(derive_ok(
                                derive_call("json_null", Vec::new(), span),
                                &Type::Named("Json".into()),
                                span,
                            )),
                            span,
                        },
                    ],
                ),
                span,
            )
        }
        Type::List(inner) => {
            // Pop from the end (elements cannot be moved out
            // by indexing), then reverse back into order —
            // the parser struct derive's shape.
            let elem = derive_encode_value(derive_name("$elem", span), inner, span);
            derive_ex(
                ExprKind::Block(Block {
                    stmts: vec![
                        Stmt::Let {
                            name: "$list".into(),
                            span,
                            mutable: true,
                            ty: None,
                            value,
                        },
                        Stmt::Let {
                            name: "$arr".into(),
                            span,
                            mutable: true,
                            ty: None,
                            value: derive_call("json_array", Vec::new(), span),
                        },
                        Stmt::While {
                            is_loop: false,
                            invariants: Vec::new(),
                            variant: None,
                            label: None,
                            span,
                            cond: derive_ex(
                                ExprKind::Binary(
                                    BinOp::Gt,
                                    Box::new(derive_method(
                                        derive_name("$list", span),
                                        "len",
                                        Vec::new(),
                                        span,
                                    )),
                                    Box::new(derive_ex(ExprKind::Int(0), span)),
                                ),
                                span,
                            ),
                            body: Block {
                                stmts: vec![Stmt::Expr(derive_ex(
                                    ExprKind::Match(
                                        Box::new(derive_method(
                                            derive_name("$list", span),
                                            "pop",
                                            Vec::new(),
                                            span,
                                        )),
                                        vec![
                                            Arm {
                                                pattern: Pattern::Variant(
                                                    "Some".into(),
                                                    vec!["$elem".into()],
                                                ),
                                                guard: None,
                                                body: ArmBody::Block(Block {
                                                    stmts: vec![Stmt::Expr(derive_call(
                                                        "json_array_push",
                                                        vec![
                                                            derive_ex(
                                                                ExprKind::Unary(
                                                                    UnOp::RefMut,
                                                                    Box::new(derive_name(
                                                                        "$arr", span,
                                                                    )),
                                                                ),
                                                                span,
                                                            ),
                                                            derive_ex(
                                                                ExprKind::Try(Box::new(elem)),
                                                                span,
                                                            ),
                                                        ],
                                                        span,
                                                    ))],
                                                    tail: None,
                                                    span,
                                                }),
                                                span,
                                            },
                                            Arm {
                                                pattern: Pattern::Variant(
                                                    "None".into(),
                                                    Vec::new(),
                                                ),
                                                guard: None,
                                                body: ArmBody::Block(Block {
                                                    stmts: Vec::new(),
                                                    tail: None,
                                                    span,
                                                }),
                                                span,
                                            },
                                        ],
                                    ),
                                    span,
                                ))],
                                tail: None,
                                span,
                            },
                        },
                    ],
                    tail: Some(Box::new(derive_ok(
                        derive_call(
                            "data_json_array_reversed",
                            vec![derive_name("$arr", span)],
                            span,
                        ),
                        &Type::Named("Json".into()),
                        span,
                    ))),
                    span,
                }),
                span,
            )
        }
        _ => derive_method(value, "data_encode", Vec::new(), span),
    }
}

fn derive_decode_value(value: Expr, ty: &Type, span: Span) -> Expr {
    // `value` is a `Json` (owned); helpers take `&Json`.
    match ty {
        Type::Int => derive_call("data_decode_int", vec![derive_ref(value, span)], span),
        Type::UInt64 => derive_call("data_decode_uint64", vec![derive_ref(value, span)], span),
        Type::Float => derive_call("data_decode_float", vec![derive_ref(value, span)], span),
        Type::Float32 => derive_call("data_decode_float32", vec![derive_ref(value, span)], span),
        Type::Bool => derive_call("data_decode_bool", vec![derive_ref(value, span)], span),
        Type::Str => derive_call("data_decode_string", vec![derive_ref(value, span)], span),
        Type::Char => derive_call("data_decode_char", vec![derive_ref(value, span)], span),
        Type::Int8 | Type::Int16 | Type::Int32 | Type::Byte | Type::UInt16 | Type::UInt32 => {
            let (lo, hi) = ty.int_range().unwrap_or((0, 0));
            let conv = match ty {
                Type::Int8 => "toInt8",
                Type::Int16 => "toInt16",
                Type::Int32 => "toInt32",
                Type::Byte => "toByte",
                Type::UInt16 => "toUInt16",
                _ => "toUInt32",
            };
            derive_ok(
                derive_call(
                    conv,
                    vec![derive_ex(
                        ExprKind::Try(Box::new(derive_call(
                            "data_decode_int_range",
                            vec![
                                derive_ref(value, span),
                                derive_ex(ExprKind::Int(lo as i64), span),
                                derive_ex(ExprKind::Int(hi as i64), span),
                            ],
                            span,
                        ))),
                        span,
                    )],
                    span,
                ),
                ty,
                span,
            )
        }
        Type::Unit => derive_ex(
            ExprKind::Block(Block {
                stmts: vec![Stmt::Expr(derive_ex(
                    ExprKind::Try(Box::new(derive_call(
                        "data_decode_unit",
                        vec![derive_ref(value, span)],
                        span,
                    ))),
                    span,
                ))],
                tail: Some(Box::new(derive_ok(
                    derive_ex(ExprKind::TupleLit(Vec::new()), span),
                    ty,
                    span,
                ))),
                span,
            }),
            span,
        ),
        Type::Option(inner) => {
            // null -> None, anything else decodes as inner.
            derive_ex(
                ExprKind::If(
                    Box::new(derive_call(
                        "json_is_null",
                        vec![derive_ref(value.clone(), span)],
                        span,
                    )),
                    Block {
                        stmts: Vec::new(),
                        tail: Some(Box::new(derive_ok(
                            derive_ex(
                                ExprKind::Qualified(vec!["Option".into(), "None".into()]),
                                span,
                            ),
                            ty,
                            span,
                        ))),
                        span,
                    },
                    Block {
                        stmts: Vec::new(),
                        tail: Some(Box::new(derive_ok(
                            derive_ex(
                                ExprKind::Call(
                                    Box::new(derive_ex(
                                        ExprKind::Qualified(vec!["Option".into(), "Some".into()]),
                                        span,
                                    )),
                                    vec![derive_ex(
                                        ExprKind::Try(Box::new(derive_decode_value(
                                            value, inner, span,
                                        ))),
                                        span,
                                    )],
                                ),
                                span,
                            ),
                            ty,
                            span,
                        ))),
                        span,
                    },
                ),
                span,
            )
        }
        Type::List(inner) => {
            let elem = derive_decode_value(derive_name("$elem", span), inner, span);
            derive_ex(
                ExprKind::Block(Block {
                    stmts: vec![
                        Stmt::Expr(derive_ex(
                            ExprKind::Try(Box::new(derive_call(
                                "data_array_check",
                                vec![
                                    derive_ref(value.clone(), span),
                                    derive_ref(derive_ex(ExprKind::Str("List".into()), span), span),
                                ],
                                span,
                            ))),
                            span,
                        )),
                        Stmt::Let {
                            name: "$out".into(),
                            span,
                            mutable: true,
                            ty: Some(derive_type_expr(ty, span)),
                            value: derive_ex(ExprKind::ListLit(Vec::new()), span),
                        },
                        Stmt::Let {
                            name: "$i".into(),
                            span,
                            mutable: true,
                            ty: None,
                            value: derive_ex(ExprKind::Int(0), span),
                        },
                        Stmt::While {
                            is_loop: false,
                            invariants: Vec::new(),
                            variant: None,
                            label: None,
                            span,
                            cond: derive_ex(
                                ExprKind::Binary(
                                    BinOp::Lt,
                                    Box::new(derive_name("$i", span)),
                                    Box::new(derive_method(
                                        derive_ex(
                                            ExprKind::Field(
                                                Box::new(value.clone()),
                                                "items".into(),
                                            ),
                                            span,
                                        ),
                                        "len",
                                        Vec::new(),
                                        span,
                                    )),
                                ),
                                span,
                            ),
                            body: Block {
                                stmts: vec![
                                    Stmt::Let {
                                        name: "$elem".into(),
                                        span,
                                        mutable: false,
                                        ty: None,
                                        value: derive_call(
                                            "json_clone",
                                            vec![derive_ref(
                                                derive_ex(
                                                    ExprKind::Index(
                                                        Box::new(derive_ex(
                                                            ExprKind::Field(
                                                                Box::new(value.clone()),
                                                                "items".into(),
                                                            ),
                                                            span,
                                                        )),
                                                        Box::new(derive_name("$i", span)),
                                                    ),
                                                    span,
                                                ),
                                                span,
                                            )],
                                            span,
                                        ),
                                    },
                                    Stmt::Expr(derive_method(
                                        derive_name("$out", span),
                                        "push",
                                        vec![derive_ex(ExprKind::Try(Box::new(elem)), span)],
                                        span,
                                    )),
                                    Stmt::Assign {
                                        place: derive_name("$i", span),
                                        value: derive_ex(
                                            ExprKind::Binary(
                                                BinOp::Add,
                                                Box::new(derive_name("$i", span)),
                                                Box::new(derive_ex(ExprKind::Int(1), span)),
                                            ),
                                            span,
                                        ),
                                        span,
                                        compound: None,
                                    },
                                ],
                                tail: None,
                                span,
                            },
                        },
                    ],
                    tail: Some(Box::new(derive_ok(derive_name("$out", span), ty, span))),
                    span,
                }),
                span,
            )
        }
        Type::Named(n) => {
            let base = Checker::base_owner_name(n);
            derive_ex(
                ExprKind::Call(
                    Box::new(derive_ex(
                        ExprKind::Qualified(vec![base, "data_decode".into()]),
                        span,
                    )),
                    vec![derive_ref(value, span)],
                ),
                span,
            )
        }
        Type::Param(n) => derive_ex(
            ExprKind::Call(
                Box::new(derive_ex(
                    ExprKind::Qualified(vec![n.clone(), "data_decode".into()]),
                    span,
                )),
                vec![derive_ref(value, span)],
            ),
            span,
        ),
        _ => derive_call("data_decode_int", vec![derive_ref(value, span)], span),
    }
}

fn derive_schema_expr(ty: &Type, prefix: &str, span: Span) -> Expr {
    match ty {
        Type::Bool => derive_call("data_schema_bool", Vec::new(), span),
        Type::Float | Type::Float32 => derive_call("data_schema_float", Vec::new(), span),
        Type::Str | Type::Char => derive_call("data_schema_string", Vec::new(), span),
        Type::Unit => derive_call("data_schema_null", Vec::new(), span),
        _ if ty.is_integer() => derive_call("data_schema_int", Vec::new(), span),
        Type::List(inner) => derive_call(
            "data_schema_array",
            vec![derive_schema_expr(inner, prefix, span)],
            span,
        ),
        Type::Option(inner) => derive_call(
            "data_schema_option",
            vec![derive_schema_expr(inner, prefix, span)],
            span,
        ),
        Type::Named(n) => {
            let base = Checker::base_owner_name(n);
            derive_ex(
                ExprKind::Call(
                    Box::new(derive_ex(
                        ExprKind::Qualified(vec![base, format!("data_{prefix}_schema")]),
                        span,
                    )),
                    Vec::new(),
                ),
                span,
            )
        }
        _ => derive_call("data_schema_any", Vec::new(), span),
    }
}

fn derive_schema_methods(
    display: &str,
    prefix: &str,
    fields: &[ClassFieldInfo],
    span: Span,
) -> Vec<FnDecl> {
    let named = |n: &str| TypeExpr::Named(n.into(), span);
    let mk = |name: String, ret: TypeExpr, body: Expr| FnDecl {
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
        name,
        is_async: false,
        async_postfix: false,
        is_init: false,
        span,
        type_params: Vec::new(),
        params: Vec::new(),
        ret,
        body: Block {
            stmts: Vec::new(),
            tail: Some(Box::new(body)),
            span,
        },
    };
    let mut schema = derive_call(
        "data_schema_object",
        vec![
            derive_ref(derive_ex(ExprKind::Str(display.to_string()), span), span),
            derive_ex(ExprKind::Int(1), span),
        ],
        span,
    );
    for f in fields {
        schema = derive_call(
            "data_schema_field",
            vec![
                derive_ref(schema, span),
                derive_ref(derive_ex(ExprKind::Str(f.name.clone()), span), span),
                derive_schema_expr(&f.ty, prefix, span),
                derive_ex(ExprKind::Bool(!matches!(f.ty, Type::Option(_))), span),
            ],
            span,
        );
    }
    vec![
        mk(
            format!("data_{prefix}_name"),
            named("String"),
            derive_ex(ExprKind::Str(display.to_string()), span),
        ),
        mk(
            format!("data_{prefix}_version"),
            named("Int"),
            derive_ex(ExprKind::Int(1), span),
        ),
        mk(format!("data_{prefix}_schema"), named("DataSchema"), schema),
    ]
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
