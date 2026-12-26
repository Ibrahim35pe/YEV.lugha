//! Compiler-integrated contract proving (closure batch 17,
//! stage 7 remainder): `yevc check --prove-contracts`.
//!
//! For each function/method in the root file that declares
//! `ensures` clauses, the prover symbolically executes the
//! body over linear integer expressions (let/assignment,
//! if/else and guard branching, early return, tail
//! expression, `abs`/`min`/`max`/`clamp` via auxiliary
//! variables) and decides, per clause and per path, whether
//! `requires` + path conditions imply the clause, by DNF
//! branching over boolean formulas and Fourier-Motzkin
//! elimination over the rationals (strict integer
//! inequalities are tightened first, so the rational
//! decision is exact for these linear integer goals).
//!
//! Verdicts are `proven`, `refuted` (a counterexample
//! exists in the linear model) or `unproven` with the
//! unsupported construct named. This is an opt-in check:
//! it never changes code generation, and the runtime
//! contract checks stay in place. The model is mathematical
//! integers; machine overflow is not modelled, which is
//! why a `proven` verdict does not elide the runtime check.
//! The root file and every file it imports (transitively)
//! are proven; runtime checks stay in place regardless.
//!
//! Closure batch 18 adds a sound relaxation for
//! non-linear multiplication and integer division /
//! remainder by a non-zero constant: an auxiliary
//! variable carries the product's sign cases, or the
//! quotient/remainder pair with `x == d*q + r` and the
//! truncating remainder bounds. A clause the
//! relaxation proves is proven; a clause it cannot
//! decide is `unproven`, never `refuted`, because the
//! relaxed model admits fractional quotients and
//! sign-only products. Constant division/remainder
//! folds exactly (truncating, as in YEV).
//!
//! Closure batch 19 strengthens the relaxation: product
//! auxiliaries also carry magnitude bounds (a non-zero
//! integer factor has magnitude at least 1, so
//! `|x * y| >= |x|` and `>= |y|` in sign-case form),
//! and division/remainder by a variable divisor gets a
//! quotient/remainder auxiliary pair pinned by the
//! remainder bounds `|r| < |d|`, the truncating signs
//! and `x == d * q + r` read through the product
//! relaxation. A zero divisor panics at runtime, so the
//! model only constrains the non-zero cases a returned
//! value can come from.

use crate::ast::{
    BinOp, Block, Expr, ExprKind, FnDecl, Item, Program, Stmt, StmtOrBlock, TypeExpr, UnOp,
};
use std::collections::BTreeMap;

// ---- rationals (i128) ----

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Frac {
    n: i128,
    d: i128, // > 0
}

fn gcd(mut a: i128, mut b: i128) -> i128 {
    a = a.abs();
    b = b.abs();
    while b != 0 {
        let t = a % b;
        a = b;
        b = t;
    }
    if a == 0 {
        1
    } else {
        a
    }
}

impl Frac {
    fn int(v: i128) -> Self {
        Frac { n: v, d: 1 }
    }
    fn new(n: i128, d: i128) -> Option<Self> {
        if d == 0 {
            return None;
        }
        let (mut n, mut d) = (n, d);
        if d < 0 {
            n = n.checked_neg()?;
            d = d.checked_neg()?;
        }
        let g = gcd(n, d);
        Some(Frac { n: n / g, d: d / g })
    }
    fn add(self, o: Self) -> Option<Self> {
        Frac::new(
            self.n
                .checked_mul(o.d)?
                .checked_add(o.n.checked_mul(self.d)?)?,
            self.d.checked_mul(o.d)?,
        )
    }
    fn neg(self) -> Option<Self> {
        Some(Frac {
            n: self.n.checked_neg()?,
            d: self.d,
        })
    }
    fn sub(self, o: Self) -> Option<Self> {
        self.add(o.neg()?)
    }
    fn mul(self, o: Self) -> Option<Self> {
        Frac::new(self.n.checked_mul(o.n)?, self.d.checked_mul(o.d)?)
    }
    fn div(self, o: Self) -> Option<Self> {
        if o.n == 0 {
            return None;
        }
        Frac::new(self.n.checked_mul(o.d)?, self.d.checked_mul(o.n)?)
    }
    fn is_zero(self) -> bool {
        self.n == 0
    }
    fn sign(self) -> i32 {
        self.n.signum() as i32
    }
}

// ---- linear expressions ----

#[derive(Clone, Debug, Default)]
struct Lin {
    coeffs: BTreeMap<String, Frac>,
    konst: Frac,
}

impl Default for Frac {
    fn default() -> Self {
        Frac::int(0)
    }
}

impl Lin {
    fn constant(v: i128) -> Self {
        Lin {
            coeffs: BTreeMap::new(),
            konst: Frac::int(v),
        }
    }
    fn var(name: &str) -> Self {
        let mut coeffs = BTreeMap::new();
        coeffs.insert(name.to_string(), Frac::int(1));
        Lin {
            coeffs,
            konst: Frac::int(0),
        }
    }
    fn is_const(&self) -> bool {
        self.coeffs.values().all(|c| c.is_zero())
    }
    fn add(&self, o: &Lin) -> Option<Lin> {
        let mut coeffs = self.coeffs.clone();
        for (k, v) in &o.coeffs {
            let e = coeffs.entry(k.clone()).or_insert(Frac::int(0));
            *e = e.add(*v)?;
            if e.is_zero() {
                coeffs.remove(k);
            }
        }
        Some(Lin {
            coeffs,
            konst: self.konst.add(o.konst)?,
        })
    }
    fn neg(&self) -> Option<Lin> {
        let mut coeffs = BTreeMap::new();
        for (k, v) in &self.coeffs {
            coeffs.insert(k.clone(), v.neg()?);
        }
        Some(Lin {
            coeffs,
            konst: self.konst.neg()?,
        })
    }
    fn sub(&self, o: &Lin) -> Option<Lin> {
        self.add(&o.neg()?)
    }
    fn scale(&self, f: Frac) -> Option<Lin> {
        if f.is_zero() {
            return Some(Lin::constant(0));
        }
        let mut coeffs = BTreeMap::new();
        for (k, v) in &self.coeffs {
            let c = v.mul(f)?;
            if !c.is_zero() {
                coeffs.insert(k.clone(), c);
            }
        }
        Some(Lin {
            coeffs,
            konst: self.konst.mul(f)?,
        })
    }
}

// A constraint is `lin <= 0`.
type Constraint = Lin;

const MAX_BRANCHES: usize = 64;
const MAX_PATHS: usize = 64;
const MAX_CONSTRAINTS: usize = 512;

/// Fourier-Motzkin satisfiability over the rationals.
/// Returns None when a cap/overflow makes it undecidable.
fn satisfiable(constraints: &[Constraint]) -> Option<bool> {
    let mut cons: Vec<Constraint> = constraints.to_vec();
    loop {
        // Constant constraints decide immediately.
        let mut next: Vec<Constraint> = Vec::new();
        for c in cons {
            if c.is_const() {
                if c.konst.sign() > 0 {
                    return Some(false);
                }
            } else {
                next.push(c);
            }
        }
        cons = next;
        if cons.is_empty() {
            return Some(true);
        }
        if cons.len() > MAX_CONSTRAINTS {
            return None;
        }
        // Eliminate the variable with the fewest
        // positive*negative pairs.
        let mut vars: Vec<String> = Vec::new();
        for c in &cons {
            for k in c.coeffs.keys() {
                if !vars.contains(k) {
                    vars.push(k.clone());
                }
            }
        }
        let mut best: Option<(usize, String)> = None;
        for v in &vars {
            let pos = cons
                .iter()
                .filter(|c| c.coeffs.get(v).map(|f| f.sign() > 0).unwrap_or(false))
                .count();
            let neg = cons
                .iter()
                .filter(|c| c.coeffs.get(v).map(|f| f.sign() < 0).unwrap_or(false))
                .count();
            let cost = pos * neg;
            if best.as_ref().map(|(b, _)| cost < *b).unwrap_or(true) {
                best = Some((cost, v.clone()));
            }
        }
        let var = best?.1;
        let mut pos: Vec<Constraint> = Vec::new();
        let mut neg: Vec<Constraint> = Vec::new();
        let mut rest: Vec<Constraint> = Vec::new();
        for c in cons {
            match c.coeffs.get(&var).map(|f| f.sign()) {
                Some(1) => pos.push(c),
                Some(-1) => neg.push(c),
                _ => rest.push(c),
            }
        }
        let mut out = rest;
        for p in &pos {
            for n in &neg {
                // p: a*x + P <= 0 (a>0); n: -b*x + N <= 0
                // (b>0). b*p + a*n eliminates x.
                let a = *p.coeffs.get(&var)?;
                let b = n.coeffs.get(&var)?.neg()?;
                let combined = p.scale(b)?.add(&n.scale(a)?)?;
                out.push(combined);
                if out.len() > MAX_CONSTRAINTS {
                    return None;
                }
            }
        }
        cons = out;
    }
}

// ---- symbolic execution ----

#[derive(Clone)]
struct Path {
    env: BTreeMap<String, Lin>,
    // Conditions with the environment snapshot at the
    // point they were taken (locals/aux names resolve
    // against it, not the entry environment).
    conds: Vec<(Expr, BTreeMap<String, Lin>)>,
    aux_conds: Vec<(Expr, BTreeMap<String, Lin>)>,
    ret: Option<Lin>,
    done: bool,
    // A non-linear / division relaxation auxiliary was
    // introduced on this path: `proven` stays sound,
    // but a satisfiable negation is only `unproven`.
    relaxed: bool,
}

struct Prover {
    aux_counter: usize,
    unsupported: Option<String>,
}

impl Prover {
    fn fail<T>(&mut self, why: &str) -> Option<T> {
        if self.unsupported.is_none() {
            self.unsupported = Some(why.to_string());
        }
        None
    }

    /// Introduce an auxiliary variable pinned by a
    /// boolean condition over synthetic argument
    /// names, returning (aux name, argument names).
    fn aux_var(
        &mut self,
        path: &mut Path,
        arg_lins: &[Lin],
        cond: impl Fn(&str, &[String]) -> Expr,
    ) -> String {
        self.aux_counter += 1;
        let aux = format!("$aux{}", self.aux_counter);
        let mut names = Vec::new();
        for (i, l) in arg_lins.iter().enumerate() {
            let n = format!("$arg{}_{}", self.aux_counter, i);
            path.env.insert(n.clone(), l.clone());
            names.push(n);
        }
        path.env.insert(aux.clone(), Lin::var(&aux));
        let condition = cond(&aux, &names);
        let snapshot = path.env.clone();
        path.aux_conds.push((condition, snapshot));
        aux
    }

    /// Linear value of an expression under `env`.
    /// `initial` evaluates `old(...)` snapshots and the
    /// entry values of parameters.
    fn lin(
        &mut self,
        expr: &Expr,
        env: &BTreeMap<String, Lin>,
        initial: &BTreeMap<String, Lin>,
        path: &mut Path,
    ) -> Option<Lin> {
        match &expr.kind {
            ExprKind::Int(v) => Some(Lin::constant(*v as i128)),
            ExprKind::Name(name) => match env.get(name) {
                Some(v) => Some(v.clone()),
                None => self.fail(&format!("unknown name `{name}` in linear model")),
            },
            ExprKind::Unary(UnOp::Neg, inner) => self
                .lin(inner, env, initial, path)?
                .neg()
                .or_else(|| self.fail("overflow in linear model")),
            ExprKind::Binary(op, a, b) => {
                let la = self.lin(a, env, initial, path)?;
                let lb = self.lin(b, env, initial, path)?;
                match op {
                    BinOp::Add => la
                        .add(&lb)
                        .or_else(|| self.fail("overflow in linear model")),
                    BinOp::Sub => la
                        .sub(&lb)
                        .or_else(|| self.fail("overflow in linear model")),
                    BinOp::Mul => {
                        if la.is_const() {
                            lb.scale(la.konst)
                                .or_else(|| self.fail("overflow in linear model"))
                        } else if lb.is_const() {
                            la.scale(lb.konst)
                                .or_else(|| self.fail("overflow in linear model"))
                        } else {
                            // Sign-case relaxation: the
                            // product auxiliary carries
                            // only its sign relative to
                            // the factors (enough for
                            // squares and same-sign
                            // products). Sound for
                            // `proven`; see Path::relaxed.
                            path.relaxed = true;
                            let aux =
                                self.aux_var(path, &[la.clone(), lb.clone()], |aux, names| {
                                    product_condition(aux, &names[0], &names[1])
                                });
                            Some(Lin::var(&aux))
                        }
                    }
                    BinOp::Div | BinOp::Mod => {
                        if la.is_const() && lb.is_const() {
                            // Constant truncating
                            // division/remainder folds
                            // exactly.
                            if lb.konst.is_zero() || la.konst.d != 1 || lb.konst.d != 1 {
                                self.fail("constant division by zero or non-integer")
                            } else if *op == BinOp::Div {
                                Some(Lin::constant(la.konst.n / lb.konst.n))
                            } else {
                                Some(Lin::constant(la.konst.n % lb.konst.n))
                            }
                        } else if lb.is_const()
                            && lb.konst.d == 1
                            && !lb.konst.is_zero()
                            && i64::try_from(lb.konst.n).is_ok()
                            && lb.konst.n != i128::from(i64::MIN)
                        {
                            // Quotient/remainder pair
                            // pinned by x == d*q + r
                            // and the truncating
                            // remainder bounds. The
                            // returned auxiliary is q
                            // for Div, r for Mod; the
                            // other is a second
                            // auxiliary sharing the
                            // condition.
                            let d = lb.konst.n as i64;
                            path.relaxed = true;
                            self.aux_counter += 1;
                            let q = format!("$aux{}", self.aux_counter);
                            self.aux_counter += 1;
                            let r = format!("$aux{}", self.aux_counter);
                            let x_name = format!("$arg{}_0", self.aux_counter);
                            path.env.insert(x_name.clone(), la.clone());
                            path.env.insert(q.clone(), Lin::var(&q));
                            path.env.insert(r.clone(), Lin::var(&r));
                            let cond = divmod_condition(&x_name, d, &q, &r);
                            let snapshot = path.env.clone();
                            path.aux_conds.push((cond, snapshot));
                            Some(Lin::var(if *op == BinOp::Div { &q } else { &r }))
                        } else if lb.is_const() {
                            self.fail("constant division by zero or non-integer")
                        } else {
                            // Variable divisor (closure
                            // batch 19): quotient/remainder
                            // auxiliaries pinned by
                            // `divmod_var_condition`.
                            path.relaxed = true;
                            self.aux_counter += 1;
                            let q = format!("$aux{}", self.aux_counter);
                            self.aux_counter += 1;
                            let r = format!("$aux{}", self.aux_counter);
                            let x_name = format!("$arg{}_0", self.aux_counter);
                            let d_name = format!("$arg{}_1", self.aux_counter);
                            path.env.insert(x_name.clone(), la.clone());
                            path.env.insert(d_name.clone(), lb.clone());
                            path.env.insert(q.clone(), Lin::var(&q));
                            path.env.insert(r.clone(), Lin::var(&r));
                            // One shared product auxiliary
                            // for d * q, so the equation in
                            // each sign case reads the same
                            // relaxed product.
                            self.aux_counter += 1;
                            let prod = format!("$aux{}", self.aux_counter);
                            path.env.insert(prod.clone(), Lin::var(&prod));
                            let prod_cond = product_condition(&prod, &d_name, &q);
                            let snapshot = path.env.clone();
                            path.aux_conds.push((prod_cond, snapshot));
                            let cond = divmod_var_condition(&x_name, &d_name, &q, &r, &prod);
                            let snapshot = path.env.clone();
                            path.aux_conds.push((cond, snapshot));
                            Some(Lin::var(if *op == BinOp::Div { &q } else { &r }))
                        }
                    }
                    _ => self.fail("operator outside the linear model"),
                }
            }
            ExprKind::Call(callee, args) => {
                let name = match &callee.kind {
                    ExprKind::Name(n) => n.clone(),
                    _ => return self.fail("call outside the linear model"),
                };
                if name == "old" && args.len() == 1 {
                    return self.lin(&args[0], initial, initial, path);
                }
                if (name == "abs" && args.len() == 1)
                    || ((name == "min" || name == "max") && args.len() == 2)
                    || (name == "clamp" && args.len() == 3)
                {
                    // Auxiliary variable pinned by a
                    // boolean formula over the arguments,
                    // re-expressed with synthetic names so
                    // the formula evaluator can read them
                    // from the environment.
                    let mut arg_lins = Vec::new();
                    for a in args {
                        arg_lins.push(self.lin(a, env, initial, path)?);
                    }
                    self.aux_counter += 1;
                    let aux = format!("$aux{}", self.aux_counter);
                    let mut names = Vec::new();
                    for (i, l) in arg_lins.iter().enumerate() {
                        let n = format!("$arg{}_{}", self.aux_counter, i);
                        path.env.insert(n.clone(), l.clone());
                        names.push(n);
                    }
                    path.env.insert(aux.clone(), Lin::var(&aux));
                    let cond = aux_condition(&name, &aux, &names);
                    let snapshot = path.env.clone();
                    path.aux_conds.push((cond, snapshot));
                    return Some(Lin::var(&aux));
                }
                self.fail(&format!("call to `{name}` outside the linear model"))
            }
            _ => self.fail("expression outside the linear model"),
        }
    }

    /// DNF branches of a boolean formula: each branch is
    /// a conjunction of `lin <= 0` constraints.
    fn dnf(
        &mut self,
        expr: &Expr,
        env: &BTreeMap<String, Lin>,
        initial: &BTreeMap<String, Lin>,
        path: &mut Path,
        negate: bool,
    ) -> Option<Vec<Vec<Constraint>>> {
        match &expr.kind {
            ExprKind::Bool(v) => {
                if *v != negate {
                    Some(vec![Vec::new()])
                } else {
                    Some(Vec::new())
                }
            }
            ExprKind::Unary(UnOp::Not, inner) => self.dnf(inner, env, initial, path, !negate),
            ExprKind::Binary(BinOp::And, a, b) => {
                if negate {
                    // !(a && b) == !a || !b
                    let mut out = self.dnf(a, env, initial, path, true)?;
                    out.extend(self.dnf(b, env, initial, path, true)?);
                    self.cap_branches(out)
                } else {
                    let left = self.dnf(a, env, initial, path, false)?;
                    let right = self.dnf(b, env, initial, path, false)?;
                    self.cross(left, right)
                }
            }
            ExprKind::Binary(BinOp::Or, a, b) => {
                if negate {
                    let left = self.dnf(a, env, initial, path, true)?;
                    let right = self.dnf(b, env, initial, path, true)?;
                    self.cross(left, right)
                } else {
                    let mut out = self.dnf(a, env, initial, path, false)?;
                    out.extend(self.dnf(b, env, initial, path, false)?);
                    self.cap_branches(out)
                }
            }
            ExprKind::Binary(op, a, b)
                if matches!(
                    op,
                    BinOp::Eq | BinOp::NotEq | BinOp::Lt | BinOp::Le | BinOp::Gt | BinOp::Ge
                ) =>
            {
                let la = self.lin(a, env, initial, path)?;
                let lb = self.lin(b, env, initial, path)?;
                let diff = la
                    .sub(&lb)
                    .or_else(|| self.fail("overflow in linear model"))?;
                // diff rel 0, integers: strict tightens
                // by one.
                let le = |l: &Lin, k: i128| -> Option<Constraint> { l.add(&Lin::constant(k)) };
                let neg_diff = diff
                    .neg()
                    .or_else(|| self.fail("overflow in linear model"))?;
                let branches: Vec<Vec<Constraint>> = match (op, negate) {
                    (BinOp::Le, false) | (BinOp::Gt, true) => vec![vec![le(&diff, 0)?]],
                    (BinOp::Lt, false) | (BinOp::Ge, true) => vec![vec![le(&diff, 1)?]],
                    (BinOp::Ge, false) | (BinOp::Lt, true) => vec![vec![le(&neg_diff, 0)?]],
                    (BinOp::Gt, false) | (BinOp::Le, true) => vec![vec![le(&neg_diff, 1)?]],
                    (BinOp::Eq, false) | (BinOp::NotEq, true) => {
                        vec![vec![le(&diff, 0)?, le(&neg_diff, 0)?]]
                    }
                    (BinOp::NotEq, false) | (BinOp::Eq, true) => {
                        vec![vec![le(&diff, 1)?], vec![le(&neg_diff, 1)?]]
                    }
                    _ => unreachable!(),
                };
                Some(branches)
            }
            _ => self.fail("boolean formula outside the linear model"),
        }
    }

    fn cap_branches(&mut self, branches: Vec<Vec<Constraint>>) -> Option<Vec<Vec<Constraint>>> {
        if branches.len() > MAX_BRANCHES {
            return self.fail("boolean formula branch cap exceeded");
        }
        Some(branches)
    }

    fn cross(
        &mut self,
        left: Vec<Vec<Constraint>>,
        right: Vec<Vec<Constraint>>,
    ) -> Option<Vec<Vec<Constraint>>> {
        if left.len() * right.len() > MAX_BRANCHES {
            return self.fail("boolean formula branch cap exceeded");
        }
        let mut out = Vec::new();
        for l in &left {
            for r in &right {
                let mut branch = l.clone();
                branch.extend(r.iter().cloned());
                out.push(branch);
            }
        }
        Some(out)
    }

    fn exec_block(
        &mut self,
        block: &Block,
        initial: &BTreeMap<String, Lin>,
        paths: Vec<Path>,
    ) -> Option<Vec<Path>> {
        let mut paths = paths;
        for stmt in &block.stmts {
            let mut next = Vec::new();
            for path in paths {
                if path.done {
                    next.push(path);
                } else {
                    next.extend(self.exec_stmt(stmt, initial, path)?);
                }
                if next.len() > MAX_PATHS {
                    return self.fail("path cap exceeded");
                }
            }
            paths = next;
        }
        if let Some(tail) = &block.tail {
            let mut next = Vec::new();
            for mut path in paths {
                if !path.done {
                    let env = path.env.clone();
                    let value = self.lin(tail, &env, initial, &mut path)?;
                    path.ret = Some(value);
                    path.done = true;
                }
                next.push(path);
            }
            paths = next;
        }
        Some(paths)
    }

    fn exec_stmt(
        &mut self,
        stmt: &Stmt,
        initial: &BTreeMap<String, Lin>,
        mut path: Path,
    ) -> Option<Vec<Path>> {
        match stmt {
            Stmt::Let { name, value, .. } => {
                let env = path.env.clone();
                let v = self.lin(value, &env, initial, &mut path)?;
                path.env.insert(name.clone(), v);
                Some(vec![path])
            }
            Stmt::Assign {
                place,
                value,
                compound,
                ..
            } => {
                let name = match &place.kind {
                    ExprKind::Name(n) => n.clone(),
                    _ => return self.fail("assignment to a non-local place"),
                };
                let env = path.env.clone();
                let mut v = self.lin(value, &env, initial, &mut path)?;
                if let Some(op) = compound {
                    let current = match path.env.get(&name) {
                        Some(c) => c.clone(),
                        None => return self.fail("compound assignment to an unknown local"),
                    };
                    v = match op {
                        BinOp::Add => current.add(&v),
                        BinOp::Sub => current.sub(&v),
                        BinOp::Mul if v.is_const() => current.scale(v.konst),
                        BinOp::Mul | BinOp::Div | BinOp::Mod => {
                            // Re-read through the binary
                            // operator so the product /
                            // division relaxation
                            // applies (`x *= x`, `x /= 2`).
                            let env = path.env.clone();
                            let synthetic = bin(*op, name_expr(&name), value.clone());
                            match self.lin(&synthetic, &env, initial, &mut path) {
                                Some(value) => Some(value),
                                None => return None,
                            }
                        }
                        _ => return self.fail("compound assignment outside the linear model"),
                    }
                    .or_else(|| self.fail("overflow in linear model"))?;
                }
                path.env.insert(name, v);
                Some(vec![path])
            }
            Stmt::Return(value, _) => {
                match value {
                    Some(expr) => {
                        let env = path.env.clone();
                        let v = self.lin(expr, &env, initial, &mut path)?;
                        path.ret = Some(v);
                    }
                    None => path.ret = Some(Lin::constant(0)),
                }
                path.done = true;
                Some(vec![path])
            }
            Stmt::If {
                cond, then, els, ..
            } => {
                let mut then_path = path.clone();
                let snapshot = then_path.env.clone();
                then_path.conds.push((cond.clone(), snapshot));
                let mut out = self.exec_block(then, initial, vec![then_path])?;
                let mut else_path = path;
                let snapshot = else_path.env.clone();
                else_path.conds.push((negate_expr(cond), snapshot));
                match els.as_deref() {
                    Some(StmtOrBlock::Block(block)) => {
                        out.extend(self.exec_block(block, initial, vec![else_path])?);
                    }
                    Some(StmtOrBlock::If(stmt)) => {
                        out.extend(self.exec_stmt(stmt, initial, else_path)?);
                    }
                    None => out.push(else_path),
                }
                Some(out)
            }
            Stmt::Expr(expr) => {
                if let ExprKind::Guard { cond, els } = &expr.kind {
                    let mut ok_path = path.clone();
                    let snapshot = ok_path.env.clone();
                    ok_path.conds.push(((**cond).clone(), snapshot));
                    let mut out = vec![ok_path];
                    let mut else_path = path;
                    let snapshot = else_path.env.clone();
                    else_path.conds.push((negate_expr(cond), snapshot));
                    // The else block must diverge; keep
                    // only paths that finished inside it.
                    for else_done in self.exec_block(els, initial, vec![else_path])? {
                        if else_done.done {
                            out.push(else_done);
                        }
                    }
                    return Some(out);
                }
                self.fail("expression statement outside the linear model")
            }
            _ => self.fail("statement outside the linear model"),
        }
    }
}

fn negate_expr(expr: &Expr) -> Expr {
    Expr {
        kind: ExprKind::Unary(UnOp::Not, Box::new(expr.clone())),
        span: expr.span,
    }
}

fn name_expr(name: &str) -> Expr {
    Expr {
        kind: ExprKind::Name(name.to_string()),
        span: crate::diag::Span::new(0, 0),
    }
}

fn bin(op: BinOp, a: Expr, b: Expr) -> Expr {
    Expr {
        kind: ExprKind::Binary(op, Box::new(a), Box::new(b)),
        span: crate::diag::Span::new(0, 0),
    }
}

/// Boolean formula pinning `aux` to abs/min/max/clamp of
/// the named argument variables.
fn aux_condition(kind: &str, aux: &str, args: &[String]) -> Expr {
    let a = || name_expr(aux);
    let x = || name_expr(&args[0]);
    match kind {
        "abs" => bin(
            BinOp::Or,
            bin(
                BinOp::And,
                bin(BinOp::Ge, x(), name_expr_const(0)),
                bin(BinOp::Eq, a(), x()),
            ),
            bin(
                BinOp::And,
                bin(BinOp::Lt, x(), name_expr_const(0)),
                bin(
                    BinOp::Eq,
                    a(),
                    Expr {
                        kind: ExprKind::Unary(UnOp::Neg, Box::new(x())),
                        span: crate::diag::Span::new(0, 0),
                    },
                ),
            ),
        ),
        "min" | "max" => {
            let y = || name_expr(&args[1]);
            let (le, ge) = if kind == "min" {
                (BinOp::Le, BinOp::Ge)
            } else {
                (BinOp::Ge, BinOp::Le)
            };
            bin(
                BinOp::Or,
                bin(BinOp::And, bin(le, x(), y()), bin(BinOp::Eq, a(), x())),
                bin(BinOp::And, bin(ge, x(), y()), bin(BinOp::Eq, a(), y())),
            )
        }
        _ => {
            // clamp(x, lo, hi) = min(max(x, lo), hi),
            // stated exactly, including lo > hi (the
            // result is then hi).
            let lo = || name_expr(&args[1]);
            let hi = || name_expr(&args[2]);
            bin(
                BinOp::Or,
                bin(
                    BinOp::And,
                    bin(
                        BinOp::Or,
                        bin(BinOp::Ge, x(), hi()),
                        bin(BinOp::Ge, lo(), hi()),
                    ),
                    bin(BinOp::Eq, a(), hi()),
                ),
                bin(
                    BinOp::Or,
                    bin(
                        BinOp::And,
                        bin(BinOp::Le, x(), lo()),
                        bin(
                            BinOp::And,
                            bin(BinOp::Le, lo(), hi()),
                            bin(BinOp::Eq, a(), lo()),
                        ),
                    ),
                    bin(
                        BinOp::And,
                        bin(BinOp::Ge, x(), lo()),
                        bin(
                            BinOp::And,
                            bin(BinOp::Le, x(), hi()),
                            bin(BinOp::Eq, a(), x()),
                        ),
                    ),
                ),
            )
        }
    }
}

fn name_expr_const(v: i64) -> Expr {
    Expr {
        kind: ExprKind::Int(v),
        span: crate::diag::Span::new(0, 0),
    }
}

/// Exact sign cases pinning `aux` to the sign of
/// `x * y` (the product relaxation; magnitude is not
/// modelled). Strict cases plus the zero cases, so
/// a square is non-negative and a same-sign product
/// cannot slip through at zero.
fn product_condition(aux: &str, x: &str, y: &str) -> Expr {
    // Each strict sign case also carries the magnitude
    // bounds (closure batch 19): a non-zero integer has
    // magnitude at least 1, so |x * y| >= |x| and >= |y|.
    // In sign-case form that is two extra linear bounds
    // per case, no extra DNF branches.
    let case = |x_op: BinOp, y_op: BinOp, p_op: BinOp, bounds: Vec<Expr>| {
        let mut all = vec![
            bin(x_op, name_expr(x), name_expr_const(0)),
            bin(y_op, name_expr(y), name_expr_const(0)),
            bin(p_op, name_expr(aux), name_expr_const(0)),
        ];
        all.extend(bounds);
        all.into_iter()
            .reduce(|a, b| bin(BinOp::And, a, b))
            .unwrap()
    };
    let ge = |a: &str, b: &str| bin(BinOp::Ge, name_expr(a), name_expr(b));
    let le = |a: &str, b: &str| bin(BinOp::Le, name_expr(a), name_expr(b));
    let neg = |a: &str| Expr {
        kind: ExprKind::Unary(UnOp::Neg, Box::new(name_expr(a))),
        span: crate::diag::Span::new(0, 0),
    };
    let zero_case = |name: &str| {
        bin(
            BinOp::And,
            bin(BinOp::Eq, name_expr(name), name_expr_const(0)),
            bin(BinOp::Eq, name_expr(aux), name_expr_const(0)),
        )
    };
    bin(
        BinOp::Or,
        bin(
            BinOp::Or,
            // x > 0, y > 0, aux > 0, aux >= x, aux >= y.
            case(
                BinOp::Gt,
                BinOp::Gt,
                BinOp::Gt,
                vec![
                    ge(aux, x),
                    ge(aux, y),
                    // xy >= x + y - 1 for x, y >= 1.
                    bin(
                        BinOp::Ge,
                        name_expr(aux),
                        bin(
                            BinOp::Sub,
                            bin(BinOp::Add, name_expr(x), name_expr(y)),
                            name_expr_const(1),
                        ),
                    ),
                ],
            ),
            // x < 0, y < 0, aux > 0, aux >= -x, aux >= -y.
            case(
                BinOp::Lt,
                BinOp::Lt,
                BinOp::Gt,
                vec![
                    bin(BinOp::Ge, name_expr(aux), neg(x)),
                    bin(BinOp::Ge, name_expr(aux), neg(y)),
                    bin(
                        BinOp::Ge,
                        name_expr(aux),
                        bin(
                            BinOp::Sub,
                            bin(BinOp::Sub, neg(x), name_expr(y)),
                            name_expr_const(1),
                        ),
                    ),
                ],
            ),
        ),
        bin(
            BinOp::Or,
            bin(
                BinOp::Or,
                // x > 0, y < 0, aux < 0, aux <= -x, aux <= y.
                case(
                    BinOp::Gt,
                    BinOp::Lt,
                    BinOp::Lt,
                    vec![
                        bin(BinOp::Le, name_expr(aux), neg(x)),
                        le(aux, y),
                        bin(
                            BinOp::Le,
                            name_expr(aux),
                            bin(
                                BinOp::Add,
                                bin(BinOp::Add, neg(x), name_expr(y)),
                                name_expr_const(1),
                            ),
                        ),
                    ],
                ),
                // x < 0, y > 0, aux < 0, aux <= x, aux <= -y.
                case(
                    BinOp::Lt,
                    BinOp::Gt,
                    BinOp::Lt,
                    vec![
                        le(aux, x),
                        bin(BinOp::Le, name_expr(aux), neg(y)),
                        bin(
                            BinOp::Le,
                            name_expr(aux),
                            bin(
                                BinOp::Add,
                                bin(BinOp::Sub, name_expr(x), name_expr(y)),
                                name_expr_const(1),
                            ),
                        ),
                    ],
                ),
            ),
            bin(BinOp::Or, zero_case(x), zero_case(y)),
        ),
    )
}

/// Variable-divisor division/remainder pinning (closure
/// batch 19): `x == d * q + r` (the product read through
/// the product relaxation), `|r| < |d|`, `r` carries
/// `x`'s sign or is zero, and `q` carries the truncating
/// quotient sign or is zero. Only the `d != 0` cases are
/// constrained: a zero divisor panics, so no returned
/// value comes from it.
fn divmod_var_condition(x: &str, d: &str, q: &str, r: &str, prod: &str) -> Expr {
    let one = || name_expr_const(1);
    let equation = || {
        bin(
            BinOp::Eq,
            name_expr(x),
            bin(BinOp::Add, name_expr(prod), name_expr(r)),
        )
    };
    // One (sign of x, sign of d) case as a conjunction.
    let case = |x_nonneg: bool, d_pos: bool| {
        let mut parts: Vec<Expr> = Vec::new();
        parts.push(if x_nonneg {
            bin(BinOp::Ge, name_expr(x), name_expr_const(0))
        } else {
            bin(BinOp::Lt, name_expr(x), name_expr_const(0))
        });
        parts.push(if d_pos {
            bin(BinOp::Gt, name_expr(d), name_expr_const(0))
        } else {
            bin(BinOp::Lt, name_expr(d), name_expr_const(0))
        });
        // Remainder sign and |r| <= |d| - 1.
        if x_nonneg {
            parts.push(bin(BinOp::Ge, name_expr(r), name_expr_const(0)));
            parts.push(if d_pos {
                bin(
                    BinOp::Le,
                    name_expr(r),
                    bin(BinOp::Sub, name_expr(d), one()),
                )
            } else {
                bin(
                    BinOp::Le,
                    bin(BinOp::Add, name_expr(r), name_expr(d)),
                    bin(BinOp::Sub, name_expr_const(0), one()),
                )
            });
        } else {
            parts.push(bin(BinOp::Le, name_expr(r), name_expr_const(0)));
            parts.push(if d_pos {
                bin(
                    BinOp::Ge,
                    name_expr(r),
                    bin(BinOp::Sub, one(), name_expr(d)),
                )
            } else {
                bin(
                    BinOp::Ge,
                    bin(BinOp::Sub, name_expr(r), name_expr(d)),
                    one(),
                )
            });
        }
        // Quotient sign (or zero).
        let q_nonneg = x_nonneg == d_pos;
        parts.push(if q_nonneg {
            bin(BinOp::Ge, name_expr(q), name_expr_const(0))
        } else {
            bin(BinOp::Le, name_expr(q), name_expr_const(0))
        });
        parts.push(equation());
        parts
            .into_iter()
            .reduce(|a, b| bin(BinOp::And, a, b))
            .unwrap()
    };
    bin(
        BinOp::Or,
        bin(BinOp::Or, case(true, true), case(true, false)),
        bin(BinOp::Or, case(false, true), case(false, false)),
    )
}

/// Truncating division/remainder pinning: `x == d*q + r`
/// with the remainder carrying x's sign (or zero) and
/// `|r| < |d|`.
fn divmod_condition(x: &str, d: i64, q: &str, r: &str) -> Expr {
    let bound = d.abs() - 1;
    // Quotient sign: sign(q) is sign(x) * sign(d),
    // or q is zero.
    let (q_nonneg_op, q_nonpos_op) = if d > 0 {
        (BinOp::Ge, BinOp::Le)
    } else {
        (BinOp::Le, BinOp::Ge)
    };
    let equation = || {
        bin(
            BinOp::Eq,
            name_expr(x),
            bin(
                BinOp::Add,
                bin(BinOp::Mul, name_expr_const(d), name_expr(q)),
                name_expr(r),
            ),
        )
    };
    bin(
        BinOp::Or,
        bin(
            BinOp::And,
            bin(
                BinOp::And,
                bin(BinOp::Ge, name_expr(x), name_expr_const(0)),
                bin(
                    BinOp::And,
                    bin(BinOp::Ge, name_expr(r), name_expr_const(0)),
                    bin(BinOp::Le, name_expr(r), name_expr_const(bound)),
                ),
            ),
            bin(
                BinOp::And,
                equation(),
                bin(q_nonneg_op, name_expr(q), name_expr_const(0)),
            ),
        ),
        bin(
            BinOp::And,
            bin(
                BinOp::And,
                bin(BinOp::Lt, name_expr(x), name_expr_const(0)),
                bin(
                    BinOp::And,
                    bin(BinOp::Le, name_expr(r), name_expr_const(0)),
                    bin(BinOp::Ge, name_expr(r), name_expr_const(-bound)),
                ),
            ),
            bin(
                BinOp::And,
                equation(),
                bin(q_nonpos_op, name_expr(q), name_expr_const(0)),
            ),
        ),
    )
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Verdict {
    Proven,
    Refuted,
    Unproven(String),
}

#[derive(Clone, Debug)]
pub struct ClauseVerdict {
    pub owner: String,
    pub clause: usize,
    pub verdict: Verdict,
}

fn is_int_type(ty: &TypeExpr) -> bool {
    matches!(
        ty,
        TypeExpr::Named(name, _)
            if matches!(
                name.as_str(),
                "Int"
                    | "Int8"
                    | "Int16"
                    | "Int32"
                    | "Int64"
                    | "Int128"
                    | "UInt8"
                    | "UInt16"
                    | "UInt32"
                    | "UInt64"
                    | "UInt128"
            )
    )
}

fn prove_fn(owner: &str, decl: &FnDecl, out: &mut Vec<ClauseVerdict>) {
    if decl.ensures.is_empty() {
        return;
    }
    let mut prover = Prover {
        aux_counter: 0,
        unsupported: None,
    };
    let mut initial: BTreeMap<String, Lin> = BTreeMap::new();
    for (name, ty, _) in &decl.params {
        if name == "self" {
            continue;
        }
        if is_int_type(ty) {
            initial.insert(name.clone(), Lin::var(name));
        }
    }
    let base = Path {
        env: initial.clone(),
        conds: Vec::new(),
        aux_conds: Vec::new(),
        ret: None,
        done: false,
        relaxed: false,
    };
    let paths = prover.exec_block(&decl.body, &initial, vec![base]);
    for (index, clause) in decl.ensures.iter().enumerate() {
        let verdict = match &paths {
            None => Verdict::Unproven(
                prover
                    .unsupported
                    .clone()
                    .unwrap_or_else(|| "unsupported body".to_string()),
            ),
            Some(paths) => {
                let mut result = Verdict::Proven;
                for path in paths {
                    let Some(ret) = &path.ret else {
                        result = Verdict::Unproven("a path returns no value".to_string());
                        break;
                    };
                    let mut env = path.env.clone();
                    env.insert("result".to_string(), ret.clone());
                    let mut clause_prover = Prover {
                        aux_counter: prover.aux_counter,
                        unsupported: None,
                    };
                    let mut work = path.clone();
                    // Hypotheses: requires + path + aux.
                    // Reading a hypothesis can itself
                    // introduce auxiliaries (the product
                    // inside a variable-divisor equation);
                    // absorb those conditions too, to a
                    // fixed point (closure batch 19).
                    let mut branches: Vec<Vec<Constraint>> = vec![Vec::new()];
                    let mut failed = false;
                    let mut queue: Vec<(Expr, BTreeMap<String, Lin>)> = decl
                        .requires
                        .iter()
                        .map(|e| (e.clone(), initial.clone()))
                        .chain(path.conds.iter().cloned())
                        .chain(path.aux_conds.iter().cloned())
                        .collect();
                    let mut known_aux = path.aux_conds.len();
                    let mut qi = 0;
                    while qi < queue.len() && !failed {
                        let (hyp, hyp_env) = queue[qi].clone();
                        qi += 1;
                        match clause_prover.dnf(&hyp, &hyp_env, &initial, &mut work, false) {
                            Some(hyp_branches) => {
                                match clause_prover
                                    .cross(std::mem::take(&mut branches), hyp_branches)
                                {
                                    Some(crossed) => branches = crossed,
                                    None => failed = true,
                                }
                            }
                            None => failed = true,
                        }
                        while known_aux < work.aux_conds.len() {
                            queue.push(work.aux_conds[known_aux].clone());
                            known_aux += 1;
                        }
                    }
                    if failed {
                        result = Verdict::Unproven(
                            clause_prover
                                .unsupported
                                .clone()
                                .unwrap_or_else(|| "unsupported hypothesis".to_string()),
                        );
                        break;
                    }
                    // Goal negation under the exit env.
                    let negated = clause_prover.dnf(clause, &env, &initial, &mut work, true);
                    let Some(negated) = negated else {
                        result = Verdict::Unproven(
                            clause_prover
                                .unsupported
                                .clone()
                                .unwrap_or_else(|| "unsupported ensures clause".to_string()),
                        );
                        break;
                    };
                    // Aux conditions introduced while
                    // reading the goal itself, absorbed
                    // to a fixed point like hypotheses.
                    let mut extra_queue: Vec<(Expr, BTreeMap<String, Lin>)> = Vec::new();
                    while known_aux < work.aux_conds.len() {
                        extra_queue.push(work.aux_conds[known_aux].clone());
                        known_aux += 1;
                    }
                    let mut extra_branches: Vec<Vec<Constraint>> = vec![Vec::new()];
                    let mut ei = 0;
                    while ei < extra_queue.len() && !failed {
                        let (hyp, hyp_env) = extra_queue[ei].clone();
                        ei += 1;
                        match clause_prover.dnf(&hyp, &hyp_env, &initial, &mut work, false) {
                            Some(hb) => {
                                match clause_prover.cross(std::mem::take(&mut extra_branches), hb) {
                                    Some(c) => extra_branches = c,
                                    None => failed = true,
                                }
                            }
                            None => failed = true,
                        }
                        while known_aux < work.aux_conds.len() {
                            extra_queue.push(work.aux_conds[known_aux].clone());
                            known_aux += 1;
                        }
                    }
                    if failed {
                        result = Verdict::Unproven(
                            clause_prover
                                .unsupported
                                .clone()
                                .unwrap_or_else(|| "unsupported ensures clause".to_string()),
                        );
                        break;
                    }
                    let mut undecided = false;
                    let mut refuted = false;
                    'outer: for branch in &branches {
                        for neg in &negated {
                            for extra in &extra_branches {
                                let mut all = branch.clone();
                                all.extend(neg.iter().cloned());
                                all.extend(extra.iter().cloned());
                                match satisfiable(&all) {
                                    Some(true) => {
                                        refuted = true;
                                        break 'outer;
                                    }
                                    Some(false) => {}
                                    None => undecided = true,
                                }
                            }
                        }
                    }
                    if refuted {
                        result = if work.relaxed {
                            // The relaxation admits
                            // fractional quotients and
                            // sign-only products, so a
                            // satisfiable negation is
                            // not a counterexample.
                            Verdict::Unproven(
                                "non-linear/division relaxation does not decide this clause"
                                    .to_string(),
                            )
                        } else {
                            Verdict::Refuted
                        };
                        break;
                    }
                    if undecided {
                        result = Verdict::Unproven("decision cap exceeded".to_string());
                        break;
                    }
                }
                result
            }
        };
        out.push(ClauseVerdict {
            owner: owner.to_string(),
            clause: index,
            verdict,
        });
    }
}

/// Prove every `ensures` clause declared in the root
/// file's source-preserving program.
pub fn prove_program(prog: &Program) -> Vec<ClauseVerdict> {
    let mut out = Vec::new();
    for item in &prog.items {
        match item {
            Item::Fn(decl) => prove_fn(&decl.name, decl, &mut out),
            Item::Impl(impl_decl) => {
                for decl in &impl_decl.methods {
                    prove_fn(
                        &format!("{}.{}", impl_decl.type_name, decl.name),
                        decl,
                        &mut out,
                    );
                }
            }
            Item::Class(class) => {
                for method in &class.methods {
                    if !method.is_abstract {
                        prove_fn(
                            &format!("{}.{}", class.name, method.decl.name),
                            &method.decl,
                            &mut out,
                        );
                    }
                }
            }
            _ => {}
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn prove(src: &str) -> Vec<ClauseVerdict> {
        let toks = crate::lexer::lex(src).expect("lex");
        let prog = crate::parser::Parser::new(toks)
            .for_formatting()
            .parse_program()
            .expect("parse");
        prove_program(&prog)
    }

    #[test]
    fn proves_linear_ensures() {
        let verdicts = prove(
            "fn clamp_lo(x: Int) -> Int requires x >= 0 ensures result >= x ensures result == x + 1 { return x + 1; }\n\
             fn main() -> Int { return clamp_lo(1); }",
        );
        assert_eq!(verdicts.len(), 2);
        assert!(
            verdicts.iter().all(|v| v.verdict == Verdict::Proven),
            "{verdicts:?}"
        );
    }

    #[test]
    fn refutes_false_ensures() {
        let verdicts = prove(
            "fn f(x: Int) -> Int requires x > 0 ensures result < x { return x + 1; }\n\
             fn main() -> Int { return f(1); }",
        );
        assert_eq!(verdicts.len(), 1);
        assert_eq!(verdicts[0].verdict, Verdict::Refuted);
    }

    #[test]
    fn proves_branching_and_abs() {
        let verdicts = prove(
            "fn f(x: Int) -> Int ensures result >= 0 {\n\
                 if x < 0 { return 0 - x; }\n\
                 return x;\n\
             }\n\
             fn g(x: Int) -> Int ensures result >= x { return abs(x); }\n\
             fn main() -> Int { return f(1) + g(2); }",
        );
        assert_eq!(verdicts.len(), 2);
        assert!(
            verdicts.iter().all(|v| v.verdict == Verdict::Proven),
            "{verdicts:?}"
        );
    }

    #[test]
    fn unproven_names_the_construct() {
        // A call outside the model is named; a square
        // is proven by the product relaxation below.
        let verdicts = prove(
            "fn g(x: Int) -> Int { return x; }\n\
             fn f(x: Int) -> Int ensures result >= 0 { return g(x); }\n\
             fn main() -> Int { return f(1); }",
        );
        assert_eq!(verdicts.len(), 1);
        match &verdicts[0].verdict {
            Verdict::Unproven(why) => assert!(why.contains("call to `g`"), "{why}"),
            other => panic!("expected unproven, got {other:?}"),
        }
    }

    #[test]
    fn proves_square_and_product_signs() {
        let verdicts = prove(
            "fn f(x: Int) -> Int ensures result >= 0 { return x * x; }\n\
             fn g(x: Int, y: Int) -> Int requires x >= 0 requires y >= 0 ensures result >= 0 { return x * y; }\n\
             fn main() -> Int { return f(1) + g(2, 3); }",
        );
        assert_eq!(verdicts.len(), 2);
        assert!(
            verdicts.iter().all(|v| v.verdict == Verdict::Proven),
            "{verdicts:?}"
        );
    }

    #[test]
    fn proves_division_and_remainder_bounds() {
        let verdicts = prove(
            "fn f(x: Int) -> Int requires x >= 0 ensures result >= 0 ensures result <= 1 { return x % 2; }\n\
             fn g(x: Int) -> Int requires x >= 0 ensures result >= 0 ensures result * 2 <= x { return x / 2; }\n\
             fn h(x: Int) -> Int ensures result == 3 { return 7 / 2; }\n\
             fn main() -> Int { return f(1) + g(2) + h(3); }",
        );
        assert_eq!(verdicts.len(), 5);
        assert!(
            verdicts.iter().all(|v| v.verdict == Verdict::Proven),
            "{verdicts:?}"
        );
    }

    #[test]
    fn proves_product_magnitudes_and_variable_divisor() {
        let verdicts = prove(
            "fn f(x: Int) -> Int requires x > 1 ensures result > x { return x * x; }\n\
             fn g(x: Int, y: Int) -> Int requires x >= 0 requires y > 0 ensures result >= 0 ensures result < y { return x % y; }\n\
             fn h(x: Int, y: Int) -> Int requires x >= 0 requires y > 0 ensures result >= 0 ensures result <= x { return x / y; }\n\
             fn main() -> Int { return f(2) + g(7, 3) + h(7, 3); }",
        );
        assert_eq!(verdicts.len(), 5);
        assert!(
            verdicts.iter().all(|v| v.verdict == Verdict::Proven),
            "{verdicts:?}"
        );
    }

    #[test]
    fn relaxation_never_refutes() {
        // True for integers (x > 1 implies x*x > x + 1)
        // but the product relaxation cannot
        // decide it: unproven, never refuted.
        let verdicts = prove(
            "fn f(x: Int) -> Int requires x > 1 ensures result > x + 1 { return x * x; }\n\
             fn main() -> Int { return f(2); }",
        );
        assert_eq!(verdicts.len(), 1);
        match &verdicts[0].verdict {
            Verdict::Unproven(why) => assert!(why.contains("relaxation"), "{why}"),
            other => panic!("expected unproven, got {other:?}"),
        }
    }
}
