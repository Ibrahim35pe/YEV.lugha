//! YIR optimizer (yevc build --opt): constant folding, constant-branch
//! simplification and dead pure-temp elimination. Checked arithmetic is
//! never folded into a trap: overflow / division by zero stay as runtime
//! instructions so semantics (exit 101 with message) are preserved.
use crate::ast::BinOp;
use crate::checker::Type;
use crate::yir::{Inst, Temp, YirFn, YirModule};
use std::collections::{HashMap, HashSet};

#[derive(Clone, Copy, PartialEq)]
enum Const {
    Int(i64),
    Float(u64),
    Bool(bool),
}

pub fn optimize(module: &mut YirModule) -> usize {
    let mut total = 0;
    for f in &mut module.fns {
        total += optimize_fn(f);
    }
    total
}

fn optimize_fn(f: &mut YirFn) -> usize {
    let mut changed = 0;
    for _ in 0..8 {
        let mut round = 0;
        round += fold_constants(f);
        round += simplify_branches(f);
        round += remove_dead_pure(f);
        changed += round;
        if round == 0 {
            break;
        }
    }
    changed
}

fn const_map(f: &YirFn) -> HashMap<Temp, Const> {
    let mut map = HashMap::new();
    for inst in &f.insts {
        match inst {
            Inst::ConstInt(t, n) => {
                map.insert(*t, Const::Int(*n));
            }
            Inst::ConstFloat(t, n) => {
                map.insert(*t, Const::Float(n.to_bits()));
            }
            Inst::ConstBool(t, b) => {
                map.insert(*t, Const::Bool(*b));
            }
            _ => {}
        }
    }
    map
}

fn fold_bin(op: BinOp, a: Const, b: Const, ty: &Type) -> Option<Inst> {
    match (a, b) {
        (Const::Int(x), Const::Int(y)) => {
            let int_result = match op {
                BinOp::Add => x.checked_add(y),
                BinOp::Sub => x.checked_sub(y),
                BinOp::Mul => x.checked_mul(y),
                BinOp::Div => {
                    if y == 0 {
                        None
                    } else {
                        x.checked_div(y)
                    }
                }
                BinOp::Mod => {
                    if y == 0 {
                        None
                    } else {
                        x.checked_rem(y)
                    }
                }
                BinOp::BitAnd => Some(x & y),
                BinOp::BitOr => Some(x | y),
                BinOp::BitXor => Some(x ^ y),
                BinOp::Shl => {
                    if (0..64).contains(&y) {
                        Some(x << y)
                    } else {
                        None
                    }
                }
                BinOp::Shr => {
                    if (0..64).contains(&y) {
                        Some(x >> y)
                    } else {
                        None
                    }
                }
                _ => None,
            };
            if let Some(v) = int_result {
                return Some(Inst::ConstInt(0, v));
            }
            let bool_result = match op {
                BinOp::Eq => Some(x == y),
                BinOp::NotEq => Some(x != y),
                BinOp::Lt => Some(x < y),
                BinOp::Le => Some(x <= y),
                BinOp::Gt => Some(x > y),
                BinOp::Ge => Some(x >= y),
                _ => None,
            };
            bool_result.map(|v| Inst::ConstBool(0, v))
        }
        (Const::Float(xb), Const::Float(yb)) => {
            let x = f64::from_bits(xb);
            let y = f64::from_bits(yb);
            let float_result = match op {
                BinOp::Add => Some(x + y),
                BinOp::Sub => Some(x - y),
                BinOp::Mul => Some(x * y),
                BinOp::Div => Some(x / y),
                _ => None,
            };
            if let Some(v) = float_result {
                if v.is_finite() {
                    return Some(Inst::ConstFloat(0, v));
                }
                return None;
            }
            let bool_result = match op {
                BinOp::Eq => Some(x == y),
                BinOp::NotEq => Some(x != y),
                BinOp::Lt => Some(x < y),
                BinOp::Le => Some(x <= y),
                BinOp::Gt => Some(x > y),
                BinOp::Ge => Some(x >= y),
                _ => None,
            };
            let _ = ty;
            bool_result.map(|v| Inst::ConstBool(0, v))
        }
        (Const::Bool(x), Const::Bool(y)) => {
            let v = match op {
                BinOp::And => Some(x && y),
                BinOp::Or => Some(x || y),
                BinOp::Eq => Some(x == y),
                BinOp::NotEq => Some(x != y),
                _ => None,
            };
            v.map(|v| Inst::ConstBool(0, v))
        }
        _ => None,
    }
}

fn fold_constants(f: &mut YirFn) -> usize {
    let consts = const_map(f);
    let mut changed = 0;
    for inst in &mut f.insts {
        let replacement = match inst {
            Inst::Bin(t, op, a, b, ty) => match (consts.get(a), consts.get(b)) {
                (Some(x), Some(y)) => fold_bin(*op, *x, *y, ty).map(|mut r| {
                    match &mut r {
                        Inst::ConstInt(rt, _)
                        | Inst::ConstFloat(rt, _)
                        | Inst::ConstBool(rt, _) => *rt = *t,
                        _ => {}
                    }
                    r
                }),
                _ => None,
            },
            Inst::Neg(t, a, ty) => match consts.get(a) {
                Some(Const::Int(x)) => x.checked_neg().map(|v| Inst::ConstInt(*t, v)),
                Some(Const::Float(xb)) => {
                    let _ = ty;
                    Some(Inst::ConstFloat(*t, -f64::from_bits(*xb)))
                }
                _ => None,
            },
            Inst::Not(t, a) => match consts.get(a) {
                Some(Const::Bool(x)) => Some(Inst::ConstBool(*t, !x)),
                _ => None,
            },
            Inst::ToFloat(t, a) => match consts.get(a) {
                Some(Const::Int(x)) => Some(Inst::ConstFloat(*t, *x as f64)),
                _ => None,
            },
            Inst::ToInt(t, a) => match consts.get(a) {
                Some(Const::Float(xb)) => {
                    let v = f64::from_bits(*xb);
                    if v.is_finite() && v.abs() < 9.0e18 {
                        Some(Inst::ConstInt(*t, v as i64))
                    } else {
                        None
                    }
                }
                _ => None,
            },
            _ => None,
        };
        if let Some(r) = replacement {
            *inst = r;
            changed += 1;
        }
    }
    changed
}

fn simplify_branches(f: &mut YirFn) -> usize {
    let consts = const_map(f);
    let mut changed = 0;
    for inst in &mut f.insts {
        if let Inst::BrCond(c, then_l, else_l) = inst {
            if let Some(Const::Bool(v)) = consts.get(c) {
                let target = if *v { then_l.clone() } else { else_l.clone() };
                *inst = Inst::Br(target);
                changed += 1;
            }
        }
    }
    changed
}

fn inst_uses(inst: &Inst) -> Vec<Temp> {
    match inst {
        Inst::StoreLocal(_, t) => vec![*t],
        Inst::Bin(_, _, a, b, _) => vec![*a, *b],
        Inst::Neg(_, a, _) | Inst::Not(_, a) | Inst::ToFloat(_, a) | Inst::ToInt(_, a) => {
            vec![*a]
        }
        Inst::Call(_, _, args, _, _) => args.clone(),
        Inst::CallIndirect(_, callee, args, _, _) => {
            let mut v = vec![*callee];
            v.extend(args.iter().copied());
            v
        }
        Inst::RtCall(_, _, args, _) => args.clone(),
        Inst::FieldLoad(_, base, _, _) => vec![*base],
        Inst::FieldStore(base, _, val) => vec![*base, *val],
        Inst::FieldAddr(_, base, _) => vec![*base],
        Inst::BrCond(c, _, _) => vec![*c],
        Inst::Ret(t, _) => t.iter().copied().collect(),
        _ => Vec::new(),
    }
}

fn inst_def(inst: &Inst) -> Option<Temp> {
    match inst {
        Inst::ConstInt(t, _)
        | Inst::ConstFloat(t, _)
        | Inst::ConstBool(t, _)
        | Inst::ConstStr(t, _)
        | Inst::LoadLocal(t, _)
        | Inst::AddrLocal(t, _)
        | Inst::FnAddr(t, _)
        | Inst::AllocBox(t, _)
        | Inst::Bin(t, _, _, _, _)
        | Inst::Neg(t, _, _)
        | Inst::Not(t, _)
        | Inst::ToFloat(t, _)
        | Inst::ToInt(t, _)
        | Inst::Call(t, _, _, _, _)
        | Inst::CallIndirect(t, _, _, _, _)
        | Inst::RtCall(t, _, _, _)
        | Inst::FieldLoad(t, _, _, _)
        | Inst::FieldAddr(t, _, _) => Some(*t),
        _ => None,
    }
}

fn is_pure(inst: &Inst) -> bool {
    match inst {
        Inst::ConstInt(..)
        | Inst::ConstFloat(..)
        | Inst::ConstBool(..)
        | Inst::FnAddr(..)
        | Inst::Not(..)
        | Inst::ToFloat(..)
        | Inst::ToInt(..) => true,
        // checked integer ops can trap; only non-trapping ops are pure
        Inst::Bin(_, op, _, _, ty) => {
            *ty == Type::Float
                || matches!(
                    op,
                    BinOp::BitAnd
                        | BinOp::BitOr
                        | BinOp::BitXor
                        | BinOp::Eq
                        | BinOp::NotEq
                        | BinOp::Lt
                        | BinOp::Le
                        | BinOp::Gt
                        | BinOp::Ge
                        | BinOp::And
                        | BinOp::Or
                )
        }
        Inst::Neg(_, _, ty) => *ty == Type::Float,
        _ => false,
    }
}

fn remove_dead_pure(f: &mut YirFn) -> usize {
    let mut used: HashSet<Temp> = HashSet::new();
    for inst in &f.insts {
        used.extend(inst_uses(inst));
    }
    let before = f.insts.len();
    f.insts.retain(|inst| match inst_def(inst) {
        Some(t) => used.contains(&t) || !is_pure(inst),
        None => true,
    });
    before - f.insts.len()
}
