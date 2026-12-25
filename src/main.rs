#![allow(dead_code)]
#![allow(clippy::type_complexity)]

mod assembler;
mod ast;
mod checker;
mod codegen;
mod codegen_aarch64;
mod diag;
mod fmt;
mod lexer;
mod lsp;
mod mobile_tools;
mod opt;
mod parser;
mod tools;
mod yir;

use std::process::ExitCode;

const VERSION: &str = env!("CARGO_PKG_VERSION");

/// Span lines of items from imported file `i` are offset by
/// `i * LINE_OFFSET` so checker diagnostics (which carry only
/// line/col) can be attributed to the file they came from. The root
/// file is index 0 (no offset). Consumers that print lines decode
/// with [`decode_line`]; the offset is kept in the program so the
/// checker's (line, col)-keyed side tables still match during YIR
/// lowering.
const LINE_OFFSET: usize = 1_000_000;

fn decode_line(line: usize) -> (usize, usize) {
    (line / LINE_OFFSET, line % LINE_OFFSET)
}

/// A diagnostic together with the file it belongs to.
#[derive(Debug)]
struct FileDiag {
    file: String,
    diag: diag::Diagnostic,
}

impl FileDiag {
    fn new(file: &str, diag: diag::Diagnostic) -> Self {
        Self {
            file: file.to_string(),
            diag,
        }
    }
    fn render(&self) -> String {
        self.diag.render(&self.file)
    }
}

struct Frontend {
    prog: ast::Program,
    checker: checker::Checker,
    /// Display paths by file index (see LINE_OFFSET); [0] is the root.
    files: Vec<String>,
    /// Packages resolved while loading (direct and transitive).
    packages: Vec<tools::ResolvedPackage>,
}

impl Frontend {
    fn file_for_line(&self, line: usize) -> (String, usize) {
        let (idx, real) = decode_line(line);
        let file = self
            .files
            .get(idx)
            .cloned()
            .unwrap_or_else(|| self.files.first().cloned().unwrap_or_default());
        (file, real)
    }
}

// ---- span line offsetting (import attribution) ----

fn offset_span(span: &mut diag::Span, delta: i64) {
    span.line = (span.line as i64 + delta).max(1) as usize;
}

fn offset_type(t: &mut ast::TypeExpr, delta: i64) {
    match t {
        ast::TypeExpr::Named(_, span)
        | ast::TypeExpr::Option(_, span)
        | ast::TypeExpr::Result(_, _, span)
        | ast::TypeExpr::List(_, span)
        | ast::TypeExpr::Tuple(_, span)
        | ast::TypeExpr::Generic(_, _, span)
        | ast::TypeExpr::Fn(_, _, span)
        | ast::TypeExpr::Ref(_, _, span) => offset_span(span, delta),
    }
    match t {
        ast::TypeExpr::Option(inner, _) | ast::TypeExpr::List(inner, _) => {
            offset_type(inner, delta)
        }
        ast::TypeExpr::Result(a, b, _) => {
            offset_type(a, delta);
            offset_type(b, delta);
        }
        ast::TypeExpr::Tuple(ts, _) | ast::TypeExpr::Generic(_, ts, _) => {
            for t in ts {
                offset_type(t, delta);
            }
        }
        ast::TypeExpr::Fn(params, ret, _) => {
            for p in params {
                offset_type(p, delta);
            }
            offset_type(ret, delta);
        }
        ast::TypeExpr::Ref(_, inner, _) => offset_type(inner, delta),
        ast::TypeExpr::Named(_, _) => {}
    }
}

fn offset_fn(f: &mut ast::FnDecl, delta: i64) {
    offset_span(&mut f.span, delta);
    for (_, t, span) in &mut f.params {
        offset_type(t, delta);
        offset_span(span, delta);
    }
    offset_type(&mut f.ret, delta);
    offset_block(&mut f.body, delta);
}

fn offset_item(item: &mut ast::Item, delta: i64) {
    if delta == 0 {
        return;
    }
    match item {
        ast::Item::Import(_, span) => offset_span(span, delta),
        ast::Item::Fn(f) => offset_fn(f, delta),
        ast::Item::Struct(s) => {
            offset_span(&mut s.span, delta);
            for (_, t, span) in &mut s.fields {
                offset_type(t, delta);
                offset_span(span, delta);
            }
        }
        ast::Item::Enum(e) => {
            offset_span(&mut e.span, delta);
            for (_, payload, span) in &mut e.variants {
                for t in payload {
                    offset_type(t, delta);
                }
                offset_span(span, delta);
            }
        }
        ast::Item::Const(c) => {
            offset_span(&mut c.span, delta);
            offset_type(&mut c.ty, delta);
            offset_expr(&mut c.value, delta);
        }
        ast::Item::Impl(im) => {
            offset_span(&mut im.span, delta);
            for m in &mut im.methods {
                offset_fn(m, delta);
            }
        }
        ast::Item::Trait(t) => {
            offset_span(&mut t.span, delta);
            for m in &mut t.methods {
                offset_span(&mut m.span, delta);
                for (_, ty, span) in &mut m.params {
                    offset_type(ty, delta);
                    offset_span(span, delta);
                }
                offset_type(&mut m.ret, delta);
            }
        }
        ast::Item::TypeAlias(a) => {
            offset_span(&mut a.span, delta);
            offset_type(&mut a.ty, delta);
        }
        ast::Item::Class(c) => {
            offset_span(&mut c.span, delta);
            if let Some((_, span)) = &mut c.parent {
                offset_span(span, delta);
            }
            for (_, span) in &mut c.implements {
                offset_span(span, delta);
            }
            for field in &mut c.fields {
                offset_span(&mut field.span, delta);
                offset_type(&mut field.ty, delta);
                if let Some(default) = &mut field.default {
                    offset_expr(default, delta);
                }
            }
            for method in &mut c.methods {
                offset_fn(&mut method.decl, delta);
            }
        }
    }
}

fn offset_block(b: &mut ast::Block, delta: i64) {
    offset_span(&mut b.span, delta);
    for s in &mut b.stmts {
        offset_stmt(s, delta);
    }
    if let Some(tail) = &mut b.tail {
        offset_expr(tail, delta);
    }
}

fn offset_stmt(s: &mut ast::Stmt, delta: i64) {
    match s {
        ast::Stmt::Let {
            span, ty, value, ..
        } => {
            offset_span(span, delta);
            if let Some(t) = ty {
                offset_type(t, delta);
            }
            offset_expr(value, delta);
        }
        ast::Stmt::Assign {
            place, value, span, ..
        } => {
            offset_span(span, delta);
            offset_expr(place, delta);
            offset_expr(value, delta);
        }
        ast::Stmt::Return(e, span) => {
            offset_span(span, delta);
            if let Some(e) = e {
                offset_expr(e, delta);
            }
        }
        ast::Stmt::Break(_, span) | ast::Stmt::Continue(_, span) => offset_span(span, delta),
        ast::Stmt::If {
            cond,
            then,
            els,
            span,
        } => {
            offset_span(span, delta);
            offset_expr(cond, delta);
            offset_block(then, delta);
            if let Some(els) = els {
                match &mut **els {
                    ast::StmtOrBlock::Block(b) => offset_block(b, delta),
                    ast::StmtOrBlock::If(inner) => offset_stmt(inner, delta),
                }
            }
        }
        ast::Stmt::While {
            cond, body, span, ..
        } => {
            offset_span(span, delta);
            offset_expr(cond, delta);
            offset_block(body, delta);
        }
        ast::Stmt::For {
            span,
            from,
            to,
            body,
            ..
        } => {
            offset_span(span, delta);
            offset_expr(from, delta);
            offset_expr(to, delta);
            offset_block(body, delta);
        }
        ast::Stmt::ForEach {
            span, iter, body, ..
        } => {
            offset_span(span, delta);
            offset_expr(iter, delta);
            offset_block(body, delta);
        }
        ast::Stmt::LetTuple { span, value, .. } => {
            offset_span(span, delta);
            offset_expr(value, delta);
        }
        ast::Stmt::Expr(e) => offset_expr(e, delta),
    }
}

fn offset_expr(e: &mut ast::Expr, delta: i64) {
    offset_span(&mut e.span, delta);
    match &mut e.kind {
        ast::ExprKind::Unary(_, inner) | ast::ExprKind::Try(inner) => offset_expr(inner, delta),
        ast::ExprKind::Binary(_, a, b) | ast::ExprKind::Index(a, b) => {
            offset_expr(a, delta);
            offset_expr(b, delta);
        }
        ast::ExprKind::Call(callee, args) => {
            offset_expr(callee, delta);
            for a in args {
                offset_expr(a, delta);
            }
        }
        ast::ExprKind::Field(recv, _) => offset_expr(recv, delta),
        ast::ExprKind::StructLit(_, fields) => {
            for (_, v, span) in fields {
                offset_span(span, delta);
                offset_expr(v, delta);
            }
        }
        ast::ExprKind::ListLit(items) | ast::ExprKind::TupleLit(items) => {
            for i in items {
                offset_expr(i, delta);
            }
        }
        ast::ExprKind::GenericCall(_, type_args, args) => {
            for t in type_args {
                offset_type(t, delta);
            }
            for a in args {
                offset_expr(a, delta);
            }
        }
        ast::ExprKind::Lambda { params, ret, body }
        | ast::ExprKind::AsyncLambda { params, ret, body } => {
            for (_, t, span) in params {
                if let Some(t) = t {
                    offset_type(t, delta);
                }
                offset_span(span, delta);
            }
            if let Some(t) = ret {
                offset_type(t, delta);
            }
            offset_expr(body, delta);
        }
        ast::ExprKind::If(cond, then, els) => {
            offset_expr(cond, delta);
            offset_block(then, delta);
            offset_block(els, delta);
        }
        ast::ExprKind::Match(scrut, arms) => {
            offset_expr(scrut, delta);
            for arm in arms {
                offset_span(&mut arm.span, delta);
                if let Some(g) = &mut arm.guard {
                    offset_expr(g, delta);
                }
                match &mut arm.body {
                    ast::ArmBody::Expr(e) => offset_expr(e, delta),
                    ast::ArmBody::Block(b) => offset_block(b, delta),
                }
            }
        }
        ast::ExprKind::Block(b) => offset_block(b, delta),
        ast::ExprKind::Await(inner) | ast::ExprKind::Yield(inner) => offset_expr(inner, delta),
        ast::ExprKind::Defer(b) => offset_block(b, delta),
        ast::ExprKind::Guard { cond, els } => {
            offset_expr(cond, delta);
            offset_block(els, delta);
        }
        ast::ExprKind::Select(arms) => {
            for arm in arms {
                offset_span(&mut arm.span, delta);
                match &mut arm.kind {
                    ast::SelectArmKind::Recv { channel, .. } => offset_expr(channel, delta),
                    ast::SelectArmKind::Timeout(e) => offset_expr(e, delta),
                    ast::SelectArmKind::Default => {}
                }
                offset_block(&mut arm.body, delta);
            }
        }
        _ => {}
    }
}

// ---- module loader ----

struct Loader {
    /// Canonical paths on the current import chain (cycle detection).
    stack: Vec<std::path::PathBuf>,
    /// Canonical paths fully loaded: a diamond import is loaded once
    /// and later imports of it contribute no duplicate items.
    done: std::collections::HashSet<std::path::PathBuf>,
    files: Vec<String>,
    file_ids: std::collections::HashMap<std::path::PathBuf, usize>,
    packages: Vec<tools::ResolvedPackage>,
    /// yev.toml dependencies by manifest directory.
    manifest_cache:
        std::collections::HashMap<std::path::PathBuf, Result<Vec<(String, String)>, String>>,
}

impl Loader {
    fn new() -> Self {
        Self {
            stack: Vec::new(),
            done: std::collections::HashSet::new(),
            files: Vec::new(),
            file_ids: std::collections::HashMap::new(),
            packages: Vec::new(),
            manifest_cache: std::collections::HashMap::new(),
        }
    }

    /// Dependencies declared by the nearest yev.toml at or above
    /// `dir`, plus that manifest's directory (for registry lookup).
    fn declared_deps(
        &mut self,
        dir: &std::path::Path,
    ) -> Result<Option<(std::path::PathBuf, Vec<(String, String)>)>, String> {
        let mut cur = Some(dir);
        while let Some(d) = cur {
            if d.join("yev.toml").is_file() {
                let deps = self
                    .manifest_cache
                    .entry(d.to_path_buf())
                    .or_insert_with(|| tools::read_manifest(d).map(|m| m.dependencies))
                    .clone()?;
                return Ok(Some((d.to_path_buf(), deps)));
            }
            cur = d.parent();
        }
        Ok(None)
    }

    /// Load one file and, recursively, its imports. `source` overrides
    /// the on-disk contents (the editor buffer for the root file in
    /// the LSP); imports always come from disk.
    fn load(
        &mut self,
        display: &str,
        canonical: &std::path::Path,
        source: Option<&str>,
    ) -> Result<Vec<ast::Item>, Vec<FileDiag>> {
        if self.done.contains(canonical) {
            return Ok(Vec::new());
        }
        let file_id = match self.file_ids.get(canonical) {
            Some(id) => *id,
            None => {
                let id = self.files.len();
                self.files.push(display.to_string());
                self.file_ids.insert(canonical.to_path_buf(), id);
                id
            }
        };
        let src = match source {
            Some(s) => s.to_string(),
            None => std::fs::read_to_string(canonical).map_err(|e| {
                vec![FileDiag::new(
                    display,
                    diag::Diagnostic::new(
                        diag::Span::new(1, 1),
                        "E101",
                        format!("cannot read {display}: {e}"),
                    ),
                )]
            })?,
        };
        let toks = lexer::lex(&src).map_err(|errors| {
            errors
                .into_iter()
                .map(|d| FileDiag::new(display, d))
                .collect::<Vec<_>>()
        })?;
        let mut file_parser = parser::Parser::new(toks);
        file_parser.set_source_name(display);
        let prog = file_parser
            .parse_program()
            .map_err(|e| vec![FileDiag::new(display, e)])?;
        let parent = canonical
            .parent()
            .map(|p| p.to_path_buf())
            .unwrap_or_else(|| std::path::PathBuf::from("."));
        self.stack.push(canonical.to_path_buf());
        let mut items = Vec::new();
        let mut result: Result<(), Vec<FileDiag>> = Ok(());
        for item in prog.items {
            match item {
                ast::Item::Import(rel, span) => {
                    match self.load_import(&rel, span, display, &parent) {
                        Ok(sub) => items.extend(sub),
                        Err(e) => {
                            result = Err(e);
                            break;
                        }
                    }
                }
                mut other => {
                    offset_item(&mut other, (file_id * LINE_OFFSET) as i64);
                    items.push(other);
                }
            }
        }
        self.stack.pop();
        result?;
        self.done.insert(canonical.to_path_buf());
        Ok(items)
    }

    fn load_import(
        &mut self,
        rel: &str,
        span: diag::Span,
        importer_display: &str,
        importer_dir: &std::path::Path,
    ) -> Result<Vec<ast::Item>, Vec<FileDiag>> {
        let err = |msg: String| {
            vec![FileDiag::new(
                importer_display,
                diag::Diagnostic::new(span, "E101", msg),
            )]
        };
        let dep_path = if let Some(pkg) = rel.strip_prefix("pkg:") {
            // Exact version from the importing project's yev.toml when
            // declared there; otherwise the highest published version.
            let declared = self.declared_deps(importer_dir).map_err(err)?;
            let (version, extra) = match &declared {
                Some((manifest_dir, deps)) => {
                    let v = deps.iter().find(|(n, _)| n == pkg).map(|(_, v)| v.clone());
                    (v, vec![manifest_dir.join("yev-registry")])
                }
                None => (None, Vec::new()),
            };
            match tools::resolve_package(pkg, version.as_deref(), &extra) {
                Ok(resolved) => {
                    let entry = resolved.entry.clone();
                    if !self
                        .packages
                        .iter()
                        .any(|p| p.name == resolved.name && p.version == resolved.version)
                    {
                        self.packages.push(resolved);
                    }
                    entry
                }
                Err(e) => return Err(err(e)),
            }
        } else {
            importer_dir.join(rel)
        };
        let canonical = dep_path.canonicalize().map_err(|e| {
            err(format!(
                "cannot read import `{rel}` ({}): {e}",
                dep_path.display()
            ))
        })?;
        if self.stack.contains(&canonical) {
            return Err(err(format!(
                "import cycle involving `{rel}` ({})",
                dep_path.display()
            )));
        }
        if self.done.contains(&canonical) {
            return Ok(Vec::new());
        }
        self.load(&dep_path.display().to_string(), &canonical, None)
    }
}

/// Absolute, lexically normalized path (for a root file that may not
/// exist on disk, e.g. an unsaved editor buffer).
fn absolute_normalized(path: &std::path::Path) -> std::path::PathBuf {
    let abs = if path.is_absolute() {
        path.to_path_buf()
    } else {
        std::env::current_dir()
            .unwrap_or_else(|_| std::path::PathBuf::from("."))
            .join(path)
    };
    let mut out = std::path::PathBuf::new();
    for comp in abs.components() {
        match comp {
            std::path::Component::ParentDir => {
                out.pop();
            }
            std::path::Component::CurDir => {}
            other => out.push(other.as_os_str()),
        }
    }
    out
}

/// Parse + check `src` as the contents of `path`. The given source is
/// always used for the root file (never re-read from disk), so LSP
/// diagnostics reflect the editor buffer; imports load from disk
/// relative to `path`. With `require_main` false (doc/lint/publish),
/// a library without `fn main` is accepted.
fn frontend_opts(path: &str, src: &str, require_main: bool) -> Result<Frontend, Vec<FileDiag>> {
    let root = std::path::Path::new(path);
    let canonical = root
        .canonicalize()
        .unwrap_or_else(|_| absolute_normalized(root));
    let mut loader = Loader::new();
    let items = loader.load(path, &canonical, Some(src))?;
    let prog = ast::Program {
        items,
        meta_expanded: false,
    };
    let mut checker = checker::Checker::new();
    let errors: Vec<FileDiag> = checker
        .check_program(&prog)
        .into_iter()
        .filter(|d| require_main || d.code != "E301")
        .map(|mut d| {
            let (idx, real_line) = decode_line(d.span.line);
            d.span.line = real_line.max(1);
            let file = loader
                .files
                .get(idx)
                .cloned()
                .unwrap_or_else(|| path.to_string());
            FileDiag::new(&file, d)
        })
        .collect();
    if errors.is_empty() {
        Ok(Frontend {
            prog,
            checker,
            files: loader.files,
            packages: loader.packages,
        })
    } else {
        Err(errors)
    }
}

fn frontend(path: &str, src: &str) -> Result<Frontend, Vec<FileDiag>> {
    frontend_opts(path, src, true)
}

/// Diagnostics for `src` as `path`, each with its file (the root or
/// an imported file). Used by the LSP.
fn check_source_files(path: &str, src: &str) -> Vec<FileDiag> {
    match frontend(path, src) {
        Ok(_) => Vec::new(),
        Err(e) => e,
    }
}

fn check_source(path: &str, src: &str) -> Vec<diag::Diagnostic> {
    check_source_files(path, src)
        .into_iter()
        .map(|fd| fd.diag)
        .collect()
}

fn print_errors(errors: &[FileDiag]) {
    for d in errors {
        eprintln!("{}", d.render());
    }
}

fn usage_text() -> String {
    format!(
        "yevc {VERSION} (YEV Stage 0 compiler)\n\
         usage:\n\
         \x20 yevc check <file.yev> [--contracts=<level>]\n\
         \x20 yevc emit-yir <file.yev> [--opt]\n\
         \x20 yevc emit-asm <file.yev> [--opt]\n\
         \x20 yevc emit-asm-aarch64 <file.yev> [--opt]\n\
         \x20 yevc build <file.yev> -o <output> [--opt] [--opt-stats] [--linker=cc] [--debug-map] [--contracts=<level>]\n\
         \x20 yevc disasm <executable> [--check]\n\
         \x20 yevc build <project-dir>\n\
         \x20 yevc new <name>\n\
         \x20 yevc init [dir] [--name <name>]\n\
         \x20 yevc run [<file.yev|project-dir>] [--contracts=<level>] [-- args...]\n\
         \x20 yevc remove [<project-dir>] <name>\n\
         \x20 yevc update [<project-dir>] [<name>]\n\
         \x20 yevc lock [<project-dir>] [--check]\n\
         \x20 yevc package [<project-dir>] [-o <archive.tar>] [--sign-key <file>]\n\
         \x20 yevc clean [<project-dir>] [--dry-run]\n\
         \x20 yevc doctor [<project-dir>] [--json]\n\
         \x20 yevc inspect [<project-dir|package-dir|file.yev>] [--json]\n\
         \x20 yevc generate <module|test|example> <name> [<project-dir>]\n\
         \x20 yevc sign <package-dir|project-dir|file> --key <file>\n\
         \x20 yevc fmt <file.yev> [--check | -w]\n\
         \x20 yevc lint <file.yev>\n\
         \x20 yevc doc <file.yev>\n\
         \x20 yevc test <project-dir>\n\
         \x20 yevc publish <project-dir> <registry-dir> [--sign-key <file>]\n\
         \x20 yevc publish <project-dir> https://<registry-host> --sign-key <file>\n\
         \x20 yevc yank <name> <version> <registry-dir|https://<registry-host>>\n\
         \x20 yevc unyank <name> <version> <registry-dir|https://<registry-host>>\n\
         \x20 yevc registry serve <registry-dir> --port <n> --cert <chain.pem> --key <key.pem> [--max-requests <n>]\n\
         \x20 yevc registry token add <registry-dir> --owner <name>\n\
         \x20 yevc registry token list <registry-dir>\n\
         \x20 yevc registry token revoke <registry-dir> --owner <name> [--id <prefix>]\n\
         \x20 yevc registry audit <registry-dir>\n\
         \x20 yevc add <project-dir> <name> <version>\n\
         \x20 yevc keygen <key-file>\n\
         \x20 yevc verify <package-dir>\n\
         \x20 yevc sbom <project-dir> [--format cyclonedx|spdx] [-o <file>]\n\
         \x20 yevc audit <project-dir> [--json]\n\
         \x20 yevc bench <file.yev|project-dir> [--runs N] [--warmup N] [--opt] [--json] [-- args...]\n\
         \x20 yevc trace <file.yev> [--fn <name>] [--all] [--json] [-- args...]\n\
         \x20 yevc profile <file.yev> [--fn <name>] [--all] [--json] [-- args...]\n\
         \x20 yevc debug <file.yev> [--break <fn>] [--all] [-- args...]\n\
         \x20 yevc mobile init <dir> --name <app name> --id <com.example.app> [--platforms android,ios] [--permission camera=\"reason\"]\n\
         \x20 yevc mobile check <dir> [--json]\n\
         \x20 yevc mobile privacy <dir> [--json] [--out <dir>]\n\
         \x20 yevc mobile release <dir> [--json] [--out <dir>]\n\
         \x20 yevc mobile android <dir>\n\
         \x20 yevc mobile ios <dir>\n\
         \x20 yevc lsp\n\
         signing: publish --sign-key (or YEV_SIGNING_KEY_FILE) Ed25519-signs;\n\
         \x20 consumers verify signatures automatically; YEV_REQUIRE_SIGNATURE=1\n\
         \x20 refuses unsigned packages, YEV_TRUSTED_PUBLIC_KEYS=<hex>[,...] pins signers\n\
         registry: https publish/yank need YEV_REGISTRY_TOKEN (never a flag);\n\
         \x20 https fetch/publish verify certificates against YEV_REGISTRY_CA_FILE\n\
         \x20 or the system CA bundle (no skip-verify); YEV_ALLOW_YANKED=1 resolves\n\
         \x20 yanked versions only to reproduce an existing lockfile\n\
         \x20 yevc --help | --version\n\
         contracts: --contracts=off|pre|ensure|invariant|all (default all, or YEV_CONTRACTS)\n\
         exit codes: 0 success, 1 compile/test/lint/format errors, 2 usage or I/O errors\n"
    )
}

fn usage_error(msg: &str) -> ExitCode {
    eprintln!("yevc: {msg}");
    eprint!("{}", usage_text());
    ExitCode::from(2)
}

fn read_source(path: &str) -> Result<String, ExitCode> {
    if std::path::Path::new(path).is_dir() {
        eprintln!("yevc: {path} is a directory, not a .yev file");
        return Err(ExitCode::from(2));
    }
    std::fs::read_to_string(path).map_err(|e| {
        eprintln!("yevc: cannot read {path}: {e}");
        ExitCode::from(2)
    })
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().collect();
    let Some(cmd) = args.get(1).map(|s| s.as_str()) else {
        return usage_error("no command given");
    };
    match cmd {
        "--help" | "-h" | "help" => {
            if args.len() > 2 {
                return usage_error("--help takes no arguments");
            }
            print!("{}", usage_text());
            return ExitCode::SUCCESS;
        }
        "--version" | "-V" | "version" => {
            if args.len() > 2 {
                return usage_error("--version takes no arguments");
            }
            println!("yevc {VERSION}");
            return ExitCode::SUCCESS;
        }
        "lsp" => {
            if args.len() > 2 {
                return usage_error("lsp takes no arguments");
            }
            return lsp::run();
        }
        _ => {}
    }
    // Contract checking level for this build: `--contracts=<level>`
    // (or `--contracts <level>`) anywhere before a `--` separator,
    // else `YEV_CONTRACTS`, else `all`. The flag is stripped here
    // so every subcommand sees its historical argument shape;
    // arguments after `--` belong to the program being run.
    let mut filtered: Vec<String> = Vec::new();
    let mut contracts_flag: Option<String> = None;
    {
        let raw = &args[2..];
        let mut i = 0;
        let mut seen_separator = false;
        while i < raw.len() {
            let a = &raw[i];
            if seen_separator {
                filtered.push(a.clone());
            } else if a == "--" {
                seen_separator = true;
                filtered.push(a.clone());
            } else if let Some(level) = a.strip_prefix("--contracts=") {
                contracts_flag = Some(level.to_string());
            } else if a == "--contracts" {
                match raw.get(i + 1) {
                    Some(level) => {
                        contracts_flag = Some(level.clone());
                        i += 1;
                    }
                    None => {
                        return usage_error(
                            "`--contracts` needs a level: off, pre, ensure, invariant, or all",
                        )
                    }
                }
            } else {
                filtered.push(a.clone());
            }
            i += 1;
        }
    }
    let contracts_value = contracts_flag.or_else(|| std::env::var("YEV_CONTRACTS").ok());
    if let Some(value) = contracts_value {
        match parser::parse_contract_level(&value) {
            Some(level) => parser::set_contract_level(level),
            None => {
                return usage_error(&format!(
                    "unknown contract level `{value}`: use off, pre, ensure, invariant, or all"
                ))
            }
        }
    }
    let rest: &[String] = &filtered;
    let help_scope: &[String] = if cmd == "run" {
        let end = rest.iter().position(|a| a == "--").unwrap_or(rest.len());
        &rest[..end]
    } else {
        rest
    };
    if help_scope.iter().any(|a| a == "--help" || a == "-h") {
        print!("{}", usage_text());
        return ExitCode::SUCCESS;
    }
    match cmd {
        "keygen" => {
            if rest.len() != 1 || rest[0].starts_with('-') {
                return usage_error("`keygen` takes exactly one key file path");
            }
            return cmd_keygen(&rest[0]);
        }
        "verify" => {
            if rest.len() != 1 || rest[0].starts_with('-') {
                return usage_error("`verify` takes exactly one package directory");
            }
            return cmd_verify(&rest[0]);
        }
        "disasm" => return cmd_disasm(rest),
        "sbom" => return cmd_sbom(rest),
        "audit" => return cmd_audit(rest),
        "bench" => return cmd_bench(rest),
        "trace" => return cmd_trace(rest, false),
        "profile" => return cmd_trace(rest, true),
        "debug" => return cmd_debug(rest),
        "publish" => return cmd_publish_args(rest),
        "yank" => return cmd_yank_args(rest, true),
        "unyank" => return cmd_yank_args(rest, false),
        "registry" => return cmd_registry(rest),
        "init" => return cmd_init(rest),
        "run" => return cmd_run(rest),
        "remove" => return cmd_remove(rest),
        "update" => return cmd_update(rest),
        "lock" => return cmd_lock(rest),
        "package" => return cmd_package(rest),
        "clean" => return cmd_clean(rest),
        "doctor" => return cmd_doctor(rest),
        "inspect" => return cmd_inspect(rest),
        "generate" => return cmd_generate(rest),
        "sign" => return cmd_sign(rest),
        "mobile" => return mobile_tools::cmd_mobile(rest, VERSION),
        _ => {}
    }
    // Reject flags where a plain positional argument is expected, and
    // wrong argument counts, per command.
    let no_flags = |rest: &[String]| -> Option<ExitCode> {
        rest.iter()
            .find(|a| a.starts_with('-'))
            .map(|a| usage_error(&format!("unknown flag `{a}` for `{cmd}`")))
    };
    match cmd {
        "new" | "lint" | "doc" | "test" | "check" => {
            if rest.len() != 1 {
                return usage_error(&format!("`{cmd}` takes exactly one argument"));
            }
            if let Some(code) = no_flags(rest) {
                return code;
            }
        }
        "emit-yir" | "emit-asm" | "emit-asm-aarch64" => {
            let positional: Vec<&String> = rest.iter().filter(|a| a.as_str() != "--opt").collect();
            if positional.len() != 1
                || rest
                    .iter()
                    .any(|a| a.starts_with('-') && a.as_str() != "--opt")
            {
                return usage_error(&format!(
                    "`{cmd}` takes one file argument and optional --opt"
                ));
            }
        }
        "add" => {
            if rest.len() != 3 {
                return usage_error("`add` takes <project-dir> <name> <version>");
            }
            if let Some(code) = no_flags(rest) {
                return code;
            }
        }
        "fmt" => return cmd_fmt(rest),
        "build" => return cmd_build(rest),
        _ => return usage_error(&format!("unknown command `{cmd}`")),
    }
    match cmd {
        "new" => cmd_new(&rest[0]),
        "lint" => cmd_lint(&rest[0]),
        "doc" => cmd_doc(&rest[0]),
        "test" => cmd_test(&rest[0]),
        "add" => cmd_add(&rest[0], &rest[1], &rest[2]),
        _ => {
            // check / emit-*
            let emit_opt = rest.iter().any(|a| a == "--opt");
            let path = rest
                .iter()
                .find(|a| a.as_str() != "--opt")
                .unwrap_or(&rest[0]);
            let src = match read_source(path) {
                Ok(s) => s,
                Err(code) => return code,
            };
            let mut front = match frontend(path, &src) {
                Ok(f) => f,
                Err(errors) => {
                    print_errors(&errors);
                    return ExitCode::from(1);
                }
            };
            if cmd == "check" {
                println!("ok: {path}");
                return ExitCode::SUCCESS;
            }
            let mut module = yir::lower(&front.prog, &mut front.checker);
            if emit_opt {
                opt::optimize(&mut module);
            }
            if let Err(e) = module.verify() {
                eprintln!("yevc: internal error: invalid YIR: {e}");
                return ExitCode::from(2);
            }
            match cmd {
                "emit-yir" => print!("{}", module.to_text()),
                "emit-asm" => {
                    print!("{}", codegen::emit_asm(&module, codegen::Runtime::Syscall))
                }
                _ => print!("{}", codegen_aarch64::emit_asm_aarch64(&module)),
            }
            ExitCode::SUCCESS
        }
    }
}

/// `yevc disasm <executable> [--check]`: disassemble a YEV-built
/// ELF into YEV assembler syntax. With `--check`, additionally
/// re-assemble + re-link the output and verify the section bytes
/// and entry point match the original exactly (round-trip proof).
fn cmd_disasm(args: &[String]) -> ExitCode {
    let mut check = false;
    let mut path: Option<&String> = None;
    for arg in args {
        match arg.as_str() {
            "--check" => check = true,
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `disasm`"));
            }
            _ => {
                if path.is_some() {
                    return usage_error("`disasm` takes exactly one executable");
                }
                path = Some(arg);
            }
        }
    }
    let Some(path) = path else {
        return usage_error("`disasm` takes an executable path");
    };
    let bytes = match std::fs::read(path) {
        Ok(b) => b,
        Err(e) => {
            eprintln!("yevc: cannot read {path}: {e}");
            return ExitCode::from(2);
        }
    };
    let result = if check {
        assembler::verify_disasm_roundtrip(&bytes)
    } else {
        assembler::disassemble_elf(&bytes)
    };
    match result {
        Ok(dis) => {
            print!("{}", dis.text);
            if check {
                eprintln!(
                    "disasm: round-trip ok ({} instructions, {} labels, {} fallback bytes)",
                    dis.instructions, dis.labels, dis.fallback_bytes
                );
            }
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("yevc: disasm: {e}");
            if check {
                ExitCode::from(1)
            } else {
                ExitCode::from(2)
            }
        }
    }
}

fn cmd_build(args: &[String]) -> ExitCode {
    let Some(first) = args.first() else {
        return usage_error("`build` takes a file or project directory");
    };
    if first.starts_with('-') {
        return usage_error(&format!("unknown flag `{first}` for `build`"));
    }
    if std::path::Path::new(first).is_dir() {
        if args.len() != 1 {
            return usage_error("building a project directory takes no extra arguments or flags");
        }
        return cmd_build_project(first);
    }
    // build <file.yev> -o <output> [--opt] [--opt-stats] [--linker=cc] [--debug-map] [--contracts=<level>]
    let mut output: Option<String> = None;
    let mut opt = false;
    let mut opt_stats = false;
    let mut use_cc = false;
    let mut debug_map = false;
    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "-o" => {
                if output.is_some() {
                    return usage_error("`-o` given more than once");
                }
                match args.get(i + 1) {
                    Some(v) if !v.starts_with('-') => {
                        output = Some(v.clone());
                        i += 2;
                    }
                    _ => return usage_error("`-o` needs an output path"),
                }
            }
            "--opt" => {
                opt = true;
                i += 1;
            }
            "--opt-stats" => {
                opt = true;
                opt_stats = true;
                i += 1;
            }
            "--linker=cc" => {
                use_cc = true;
                i += 1;
            }
            "--debug-map" => {
                debug_map = true;
                i += 1;
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `build`"));
            }
            other => {
                return usage_error(&format!("unexpected argument `{other}` for `build`"));
            }
        }
    }
    let Some(output) = output else {
        return usage_error("`build <file.yev>` needs `-o <output>`");
    };
    let path = first.clone();
    let src = match read_source(&path) {
        Ok(s) => s,
        Err(code) => return code,
    };
    let mut front = match frontend(&path, &src) {
        Ok(f) => f,
        Err(errors) => {
            print_errors(&errors);
            return ExitCode::from(1);
        }
    };
    let mut module = yir::lower(&front.prog, &mut front.checker);
    if opt {
        let stats = opt::optimize(&mut module);
        if opt_stats {
            eprintln!("opt: {stats}");
        }
    }
    if let Err(e) = module.verify() {
        eprintln!("yevc: internal error: invalid YIR: {e}");
        return ExitCode::from(2);
    }
    if debug_map {
        let map_path = format!("{output}.yevmap.json");
        let mut entries = Vec::new();
        for f in &module.fns {
            let (file, line) = front.file_for_line(f.line);
            entries.push(format!(
                "    {{\"function\": \"{}\", \"symbol\": \"{}\", \"file\": \"{}\", \"line\": {}}}",
                tools::json_escape(&f.name),
                tools::json_escape(&codegen::mangle(&f.name)),
                tools::json_escape(&file),
                line.max(1)
            ));
        }
        let json = format!(
            "{{\n  \"format\": \"yev-debug-map 0.1\",\n  \"functions\": [\n{}\n  ]\n}}\n",
            entries.join(",\n")
        );
        if let Err(e) = std::fs::write(&map_path, json) {
            eprintln!("yevc: cannot write debug map {map_path}: {e}");
            return ExitCode::from(2);
        }
    }
    build(&module, &output, use_cc, false)
}

fn build(module: &yir::YirModule, output: &str, use_cc: bool, quiet: bool) -> ExitCode {
    if use_cc {
        return build_cc(module, output, quiet);
    }
    // YEV assembler + linker: static ELF, syscall runtime, no libc.
    let mut asm = String::from(
        "    .text\n    .globl _start\n_start:\n    mov rax, [rsp]\n    mov [rip + yev_argc], rax\n    lea rax, [rsp + 8]\n    mov [rip + yev_argv], rax\n    call main\n    mov rdi, rax\n    mov rax, 60\n    syscall\n",
    );
    asm.push_str(&codegen::emit_asm(module, codegen::Runtime::Syscall));
    let assembled = match assembler::assemble(&asm) {
        Ok(a) => a,
        Err(e) => {
            eprintln!("yevc: assembler error: {e}");
            return ExitCode::from(2);
        }
    };
    let elf = match assembler::link_elf(&assembled, "_start") {
        Ok(e) => e,
        Err(e) => {
            eprintln!("yevc: linker error: {e}");
            return ExitCode::from(2);
        }
    };
    if let Err(e) = std::fs::write(output, elf) {
        eprintln!("yevc: cannot write {output}: {e}");
        return ExitCode::from(2);
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let _ = std::fs::set_permissions(output, std::fs::Permissions::from_mode(0o755));
    }
    if !quiet {
        println!("built: {output}");
    }
    ExitCode::SUCCESS
}

fn build_cc(module: &yir::YirModule, output: &str, quiet: bool) -> ExitCode {
    let asm = codegen::emit_asm(module, codegen::Runtime::Libc);
    // Unique temp file that does not follow a pre-planted symlink.
    let mut tmp = None;
    for attempt in 0..100u32 {
        let candidate =
            std::env::temp_dir().join(format!("yevc-{}-{attempt}.s", std::process::id()));
        match std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&candidate)
        {
            Ok(mut f) => {
                use std::io::Write;
                if let Err(e) = f.write_all(asm.as_bytes()) {
                    eprintln!("yevc: cannot write temporary assembly: {e}");
                    let _ = std::fs::remove_file(&candidate);
                    return ExitCode::from(2);
                }
                tmp = Some(candidate);
                break;
            }
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
            Err(e) => {
                eprintln!("yevc: cannot write temporary assembly: {e}");
                return ExitCode::from(2);
            }
        }
    }
    let Some(tmp) = tmp else {
        eprintln!("yevc: cannot create a unique temporary file");
        return ExitCode::from(2);
    };
    let status = std::process::Command::new("cc")
        .arg(&tmp)
        .arg("-o")
        .arg(output)
        .arg("-lm")
        .status();
    let _ = std::fs::remove_file(&tmp);
    match status {
        Ok(s) if s.success() => {
            if !quiet {
                println!("built: {output}");
            }
            ExitCode::SUCCESS
        }
        Ok(s) => {
            eprintln!("yevc: assembler/linker failed with {s}");
            ExitCode::from(2)
        }
        Err(e) => {
            eprintln!("yevc: cannot run cc: {e}");
            ExitCode::from(2)
        }
    }
}

fn cmd_new(name: &str) -> ExitCode {
    let dir = std::path::Path::new(name);
    let base = dir
        .file_name()
        .map(|n| n.to_string_lossy().to_string())
        .unwrap_or_default();
    if !tools::valid_package_name(&base)
        || dir
            .components()
            .any(|c| matches!(c, std::path::Component::ParentDir))
    {
        eprintln!("yevc: invalid project name `{name}` (use letters, digits, `-`, `_`; no `..`)");
        return ExitCode::from(2);
    }
    if dir.exists() {
        eprintln!("yevc: {name} already exists");
        return ExitCode::from(1);
    }
    let create = (|| -> std::io::Result<()> {
        std::fs::create_dir_all(dir.join("src"))?;
        std::fs::create_dir_all(dir.join("tests"))?;
        std::fs::write(
            dir.join("yev.toml"),
            format!(
                "[package]\nname = \"{base}\"\nversion = \"0.1.0\"\nentry = \"src/main.yev\"\n\n[dependencies]\n"
            ),
        )?;
        std::fs::write(
            dir.join("src/main.yev"),
            "fn main() -> Int {\n    println(\"Hello, YEV\");\n    return 0;\n}\n",
        )?;
        std::fs::write(
            dir.join("tests/hello.yev"),
            "fn main() -> Int {\n    println(\"ok\");\n    return 0;\n}\n",
        )?;
        std::fs::write(dir.join("tests/hello.expected"), "ok\n")?;
        Ok(())
    })();
    match create {
        Ok(()) => {
            println!("created project {name}");
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("yevc: cannot create project {name}: {e}");
            // Remove the half-created project we just made.
            let _ = std::fs::remove_dir_all(dir);
            ExitCode::from(2)
        }
    }
}

fn cmd_fmt(args: &[String]) -> ExitCode {
    let mut path: Option<String> = None;
    let mut check = false;
    let mut write = false;
    for arg in args {
        match arg.as_str() {
            "--check" => check = true,
            "-w" | "--write" => write = true,
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `fmt`"));
            }
            other => {
                if path.is_some() {
                    return usage_error("`fmt` takes exactly one file");
                }
                path = Some(other.to_string());
            }
        }
    }
    if check && write {
        return usage_error("`fmt --check` and `fmt -w` cannot be combined");
    }
    let Some(path) = path else {
        return usage_error("`fmt` takes exactly one file");
    };
    let src = match read_source(&path) {
        Ok(s) => s,
        Err(code) => return code,
    };
    // Format the single file as written: imports stay as statements
    // and need not exist on disk, and no type checking is required.
    let toks = match lexer::lex(&src) {
        Ok(t) => t,
        Err(errors) => {
            for d in &errors {
                eprintln!("{}", d.render(&path));
            }
            return ExitCode::from(1);
        }
    };
    let prog = match parser::Parser::new(toks).parse_program() {
        Ok(p) => p,
        Err(d) => {
            eprintln!("{}", d.render(&path));
            return ExitCode::from(1);
        }
    };
    if prog.meta_expanded {
        // Never print the expansion: it contains synthetic `$…`
        // names that do not re-parse and loses annotation
        // enforcement / default-parameter signatures.
        eprintln!("yevc: {path}: {}", fmt::META_REFUSAL);
        return ExitCode::from(1);
    }
    let formatted = fmt::format_program_with_source(&prog, &src);
    if check {
        if formatted == src {
            println!("ok: {path} is formatted");
            ExitCode::SUCCESS
        } else {
            eprintln!("yevc: {path} is not formatted (run `yevc fmt -w {path}`)");
            ExitCode::from(1)
        }
    } else if write {
        if formatted != src {
            // Write via a sibling temp file + rename so a failure
            // cannot truncate the original; preserve permissions.
            let target = std::path::Path::new(&path);
            let tmp = target.with_extension(format!("yev.fmt-tmp-{}", std::process::id()));
            let perms = std::fs::metadata(target).ok().map(|m| m.permissions());
            let write_result = (|| -> std::io::Result<()> {
                std::fs::write(&tmp, &formatted)?;
                if let Some(perms) = perms {
                    let _ = std::fs::set_permissions(&tmp, perms);
                }
                std::fs::rename(&tmp, target)
            })();
            if let Err(e) = write_result {
                let _ = std::fs::remove_file(&tmp);
                eprintln!("yevc: cannot write {path}: {e}");
                return ExitCode::from(2);
            }
        }
        println!("formatted: {path}");
        ExitCode::SUCCESS
    } else {
        print!("{formatted}");
        ExitCode::SUCCESS
    }
}

fn cmd_lint(path: &str) -> ExitCode {
    let src = match read_source(path) {
        Ok(s) => s,
        Err(code) => return code,
    };
    // Libraries (no `main`) lint fine; their functions are the API.
    match frontend_opts(path, &src, false) {
        Ok(front) => {
            let warnings = tools::lint(&front.prog);
            for w in &warnings {
                let (file, line) = front.file_for_line(w.line);
                println!("{file}:{}:{}: warning: {}", line.max(1), w.col, w.message);
            }
            if warnings.is_empty() {
                println!("ok: no warnings");
                ExitCode::SUCCESS
            } else {
                ExitCode::from(1)
            }
        }
        Err(errors) => {
            print_errors(&errors);
            ExitCode::from(1)
        }
    }
}

fn cmd_doc(path: &str) -> ExitCode {
    let src = match read_source(path) {
        Ok(s) => s,
        Err(code) => return code,
    };
    // Libraries (no `main`) document fine.
    match frontend_opts(path, &src, false) {
        Ok(front) => {
            print!("{}", tools::generate_doc(&front.prog, path));
            ExitCode::SUCCESS
        }
        Err(errors) => {
            print_errors(&errors);
            ExitCode::from(1)
        }
    }
}

fn build_entry(entry: &std::path::Path, output: &std::path::Path) -> ExitCode {
    let path = entry.to_string_lossy().to_string();
    let src = match read_source(&path) {
        Ok(s) => s,
        Err(code) => return code,
    };
    let mut front = match frontend(&path, &src) {
        Ok(f) => f,
        Err(errors) => {
            print_errors(&errors);
            return ExitCode::from(1);
        }
    };
    let module = yir::lower(&front.prog, &mut front.checker);
    if let Err(e) = module.verify() {
        eprintln!("yevc: internal error: invalid YIR: {e}");
        return ExitCode::from(2);
    }
    build(&module, &output.to_string_lossy(), false, true)
}

/// Validate a manifest for build/publish; returns an error message.
fn validate_manifest(m: &tools::Manifest, require_declared: bool) -> Result<(), String> {
    if require_declared && (!m.has_name || !m.has_version || !m.has_entry) {
        return Err("yev.toml must declare name, version and entry in [package]".to_string());
    }
    if !tools::valid_package_name(&m.name) {
        return Err(format!(
            "invalid package name `{}` in yev.toml (letters, digits, `-`, `_` only)",
            m.name
        ));
    }
    if !tools::valid_version(&m.version) {
        return Err(format!(
            "invalid version `{}` in yev.toml (no `/` or `..`)",
            m.version
        ));
    }
    let entry = std::path::Path::new(&m.entry);
    if entry.is_absolute()
        || entry
            .components()
            .any(|c| matches!(c, std::path::Component::ParentDir))
    {
        return Err(format!(
            "entry `{}` in yev.toml must be a relative path inside the project",
            m.entry
        ));
    }
    for (dep_name, dep_version) in &m.dependencies {
        if !tools::valid_package_name(dep_name) || !tools::valid_version(dep_version) {
            return Err(format!(
                "invalid dependency `{dep_name} = \"{dep_version}\"` in yev.toml"
            ));
        }
    }
    Ok(())
}

fn cmd_build_project(dir: &str) -> ExitCode {
    cmd_build_project_quiet(dir, false)
}

fn cmd_build_project_quiet(dir: &str, quiet: bool) -> ExitCode {
    let dirp = std::path::Path::new(dir);
    let manifest = match tools::read_manifest(dirp) {
        Ok(m) => m,
        Err(e) => {
            eprintln!("yevc: {e}");
            return ExitCode::from(2);
        }
    };
    if let Err(e) = validate_manifest(&manifest, false) {
        eprintln!("yevc: {e}");
        return ExitCode::from(2);
    }
    // Every declared dependency must resolve at its exact version
    // (and pass its integrity check), even if nothing imports it yet:
    // a missing dependency fails the build instead of being written
    // into the lockfile as "missing".
    let extra = vec![dirp.join("yev-registry")];
    let mut resolved: Vec<tools::ResolvedPackage> = Vec::new();
    for (dep_name, dep_version) in &manifest.dependencies {
        match tools::resolve_package(dep_name, Some(dep_version), &extra) {
            Ok(pkg) => resolved.push(pkg),
            Err(e) => {
                eprintln!("yevc: dependency `{dep_name}` {dep_version}: {e}");
                return ExitCode::from(1);
            }
        }
    }
    let entry = dirp.join(&manifest.entry);
    let entry_src = match std::fs::read(&entry) {
        Ok(s) => s,
        Err(e) => {
            eprintln!("yevc: cannot read entry {}: {e}", entry.display());
            return ExitCode::from(2);
        }
    };
    let entry_text = String::from_utf8_lossy(&entry_src).to_string();
    let entry_display = entry.to_string_lossy().to_string();
    let mut front = match frontend(&entry_display, &entry_text) {
        Ok(f) => f,
        Err(errors) => {
            print_errors(&errors);
            return ExitCode::from(1);
        }
    };
    // Transitive packages actually loaded join the lockfile too.
    for pkg in &front.packages {
        match resolved.iter().find(|p| p.name == pkg.name) {
            Some(existing) if existing.version != pkg.version => {
                eprintln!(
                    "yevc: conflicting versions of `{}`: {} and {}",
                    pkg.name, existing.version, pkg.version
                );
                return ExitCode::from(1);
            }
            Some(_) => {}
            None => resolved.push(pkg.clone()),
        }
    }
    let module = yir::lower(&front.prog, &mut front.checker);
    if let Err(e) = module.verify() {
        eprintln!("yevc: internal error: invalid YIR: {e}");
        return ExitCode::from(2);
    }
    let out_dir = dirp.join("build");
    if let Err(e) = std::fs::create_dir_all(&out_dir) {
        eprintln!("yevc: cannot create {}: {e}", out_dir.display());
        return ExitCode::from(2);
    }
    let output = out_dir.join(&manifest.name);
    let code = build(&module, &output.to_string_lossy(), false, quiet);
    if code != ExitCode::SUCCESS {
        return code;
    }
    resolved.sort_by(|a, b| a.name.cmp(&b.name));
    let mut lock = format!(
        "# yev.lock - generated by yevc\nname = \"{}\"\nversion = \"{}\"\nentry-hash = \"{}\"\n",
        manifest.name,
        manifest.version,
        tools::fnv_hash(&entry_src)
    );
    for pkg in &resolved {
        lock.push_str(&format!(
            "dependency = \"{} {} {}\"\n",
            pkg.name, pkg.version, pkg.entry_hash
        ));
        if let Some(signer) = &pkg.signer {
            lock.push_str(&format!(
                "dependency-signer = \"{} {}\"\n",
                pkg.name, signer
            ));
        }
    }
    if let Err(e) = std::fs::write(dirp.join("yev.lock"), lock) {
        eprintln!(
            "yevc: cannot write {}: {e}",
            dirp.join("yev.lock").display()
        );
        return ExitCode::from(2);
    }
    ExitCode::SUCCESS
}

/// Copy a project tree for publishing. Skips secrets and build
/// output (.env*, .git, build/, target/, keystores) and never
/// follows symlinks.
fn copy_tree(from: &std::path::Path, to: &std::path::Path) -> std::io::Result<()> {
    std::fs::create_dir_all(to)?;
    let mut entries: Vec<_> = std::fs::read_dir(from)?.collect::<Result<_, _>>()?;
    entries.sort_by_key(|e| e.file_name());
    for entry in entries {
        let name = entry.file_name().to_string_lossy().to_string();
        let file_type = entry.file_type()?;
        if file_type.is_symlink()
            || name == ".git"
            || name == "build"
            || name == "target"
            || name == ".env"
            || name.starts_with(".env.")
            || name.ends_with(".keystore")
            || name.ends_with(".yevkey")
            || name.ends_with(".yevkey.pub")
            || name == "yev-package.json"
            || name == "yev-files.json"
        {
            continue;
        }
        let dest = to.join(&name);
        if file_type.is_dir() {
            copy_tree(&entry.path(), &dest)?;
        } else if file_type.is_file() {
            std::fs::copy(entry.path(), dest)?;
        }
        // sockets/fifos/devices are skipped
    }
    Ok(())
}

fn cmd_publish_args(args: &[String]) -> ExitCode {
    let mut positional: Vec<String> = Vec::new();
    let mut sign_key: Option<String> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--sign-key" => {
                match args.get(i + 1) {
                    Some(v) => sign_key = Some(v.clone()),
                    None => return usage_error("`publish --sign-key` needs a key file"),
                }
                i += 2;
            }
            other if other.starts_with("--sign-key=") => {
                sign_key = Some(other["--sign-key=".len()..].to_string());
                i += 1;
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `publish`"));
            }
            other => {
                positional.push(other.to_string());
                i += 1;
            }
        }
    }
    if positional.len() != 2 {
        return usage_error(
            "`publish` takes <project-dir> <registry-dir|https://registry> [--sign-key <file>]",
        );
    }
    let sign_key = sign_key
        .or_else(|| std::env::var("YEV_SIGNING_KEY_FILE").ok())
        .filter(|key| !key.is_empty());
    if positional[1].starts_with("https://") || positional[1].starts_with("http://") {
        return cmd_publish_https(&positional[0], &positional[1], sign_key.as_deref());
    }
    cmd_publish(&positional[0], &positional[1], sign_key.as_deref())
}

/// Publish to an https registry: the package must check and be
/// signed (the registry pins owner + signer), the bearer token
/// comes from YEV_REGISTRY_TOKEN (never argv), and the upload
/// goes over TLS with mandatory certificate verification.
fn cmd_publish_https(project: &str, registry: &str, sign_key: Option<&str>) -> ExitCode {
    if registry.starts_with("http://") {
        eprintln!(
            "yevc: refusing to publish over plain http ({registry}); \
             publishing requires an https:// registry"
        );
        return ExitCode::from(2);
    }
    let Some(sign_key) = sign_key else {
        eprintln!(
            "yevc: publishing to a registry requires a signing key: \
             --sign-key <file> or YEV_SIGNING_KEY_FILE (see `yevc keygen`)"
        );
        return ExitCode::from(2);
    };
    let token = std::env::var("YEV_REGISTRY_TOKEN").unwrap_or_default();
    if token.trim().is_empty() {
        eprintln!(
            "yevc: no registry token: set YEV_REGISTRY_TOKEN \
             (created by the operator with `yevc registry token add`)"
        );
        return ExitCode::from(2);
    }
    let dirp = std::path::Path::new(project);
    if !dirp.is_dir() {
        eprintln!("yevc: project directory {project} does not exist");
        return ExitCode::from(2);
    }
    let manifest = match tools::read_manifest(dirp) {
        Ok(m) => m,
        Err(e) => {
            eprintln!("yevc: {e}");
            return ExitCode::from(2);
        }
    };
    if let Err(e) = validate_manifest(&manifest, true) {
        eprintln!("yevc: {e}");
        return ExitCode::from(2);
    }
    let entry = dirp.join(&manifest.entry);
    let entry_src = match read_source(&entry.to_string_lossy()) {
        Ok(s) => s,
        Err(code) => return code,
    };
    if let Err(errors) = frontend_opts(&entry.to_string_lossy(), &entry_src, false) {
        eprintln!("yevc: package does not check; not publishing:");
        print_errors(&errors);
        return ExitCode::from(1);
    }
    let seed = match tools::load_signing_seed(std::path::Path::new(sign_key)) {
        Ok(seed) => seed,
        Err(e) => {
            eprintln!("yevc: {e}");
            return ExitCode::from(2);
        }
    };
    // Stage a clean copy (secrets/build output skipped, as local
    // publish), sign it, and tar exactly the publishable files.
    let staging = std::env::temp_dir().join(format!(
        "yev-publish-{}-{}",
        std::process::id(),
        tools::fnv_hash(format!("{project}{registry}").as_bytes())
    ));
    let archive = (|| -> Result<Vec<u8>, String> {
        if staging.exists() {
            std::fs::remove_dir_all(&staging).map_err(|e| e.to_string())?;
        }
        copy_tree(dirp, &staging).map_err(|e| e.to_string())?;
        let files = tools::collect_package_files(&staging, false)?;
        if !files.iter().any(|f| f.path == manifest.entry) {
            return Err(format!(
                "entry {} is not among the publishable files",
                manifest.entry
            ));
        }
        let entry_hash = tools::fnv_hash(entry_src.as_bytes());
        let signature = tools::sign_package(
            &seed,
            &manifest.name,
            &manifest.version,
            &manifest.entry,
            &entry_hash,
            &files,
        );
        let mut entries: Vec<(String, Vec<u8>)> = Vec::new();
        for file in &files {
            let bytes = std::fs::read(staging.join(&file.path)).map_err(|e| e.to_string())?;
            entries.push((file.path.clone(), bytes));
        }
        entries.push((
            "yev-package.json".to_string(),
            tools::package_meta_json(
                &manifest.name,
                &manifest.version,
                &manifest.entry,
                &entry_hash,
                &files,
                Some(&signature),
            )
            .into_bytes(),
        ));
        entries.push((
            "yev-files.json".to_string(),
            format!("{{\"files\":{}}}\n", tools::package_files_json(&files)).into_bytes(),
        ));
        entries.sort_by(|a, b| a.0.cmp(&b.0));
        tools::tar_bytes(&entries)
    })();
    let _ = std::fs::remove_dir_all(&staging);
    let archive = match archive {
        Ok(archive) => archive,
        Err(e) => {
            eprintln!("yevc: publish failed: {e}");
            return ExitCode::from(2);
        }
    };
    match tools::registry_publish_https(
        registry,
        &manifest.name,
        &manifest.version,
        &archive,
        &token,
    ) {
        Ok(message) => {
            println!("{message}");
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("yevc: {e}");
            ExitCode::from(1)
        }
    }
}

fn cmd_yank_args(args: &[String], yank: bool) -> ExitCode {
    let command = if yank { "yank" } else { "unyank" };
    if args.len() != 3 || args.iter().any(|a| a.starts_with('-')) {
        return usage_error(&format!(
            "`{command}` takes <name> <version> <registry-dir|https://registry>"
        ));
    }
    let (name, version, registry) = (&args[0], &args[1], &args[2]);
    if registry.starts_with("https://") || registry.starts_with("http://") {
        let token = std::env::var("YEV_REGISTRY_TOKEN").unwrap_or_default();
        if token.trim().is_empty() {
            eprintln!(
                "yevc: no registry token: set YEV_REGISTRY_TOKEN \
                 (created by the operator with `yevc registry token add`)"
            );
            return ExitCode::from(2);
        }
        return match tools::registry_yank_https(registry, name, version, yank, &token) {
            Ok(message) => {
                println!("{message}");
                ExitCode::SUCCESS
            }
            Err(e) => {
                eprintln!("yevc: {e}");
                ExitCode::from(1)
            }
        };
    }
    match tools::registry_yank_local(std::path::Path::new(registry), name, version, yank) {
        Ok(message) => {
            println!("{message}");
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("yevc: {e}");
            ExitCode::from(1)
        }
    }
}

fn cmd_publish(project: &str, registry: &str, sign_key: Option<&str>) -> ExitCode {
    let dirp = std::path::Path::new(project);
    if !dirp.is_dir() {
        eprintln!("yevc: project directory {project} does not exist");
        return ExitCode::from(2);
    }
    let manifest = match tools::read_manifest(dirp) {
        Ok(m) => m,
        Err(e) => {
            eprintln!("yevc: {e}");
            return ExitCode::from(2);
        }
    };
    if let Err(e) = validate_manifest(&manifest, true) {
        eprintln!("yevc: {e}");
        return ExitCode::from(2);
    }
    // The registry must not live inside the project (publishing would
    // copy the registry into itself).
    let project_abs = dirp
        .canonicalize()
        .unwrap_or_else(|_| absolute_normalized(dirp));
    let registry_abs = std::path::Path::new(registry)
        .canonicalize()
        .unwrap_or_else(|_| absolute_normalized(std::path::Path::new(registry)));
    if registry_abs == project_abs || registry_abs.starts_with(&project_abs) {
        eprintln!(
            "yevc: registry {} is inside the project {}; choose a registry outside the project",
            registry_abs.display(),
            project_abs.display()
        );
        return ExitCode::from(2);
    }
    // The package must check (as a library or program) before it is
    // published; a broken package never reaches the registry.
    let entry = dirp.join(&manifest.entry);
    let entry_src = match read_source(&entry.to_string_lossy()) {
        Ok(s) => s,
        Err(code) => return code,
    };
    if let Err(errors) = frontend_opts(&entry.to_string_lossy(), &entry_src, false) {
        eprintln!("yevc: package does not check; not publishing:");
        print_errors(&errors);
        return ExitCode::from(1);
    }
    let dest = std::path::Path::new(registry)
        .join(&manifest.name)
        .join(&manifest.version);
    if dest.exists() {
        eprintln!(
            "yevc: {} {} already published in this registry",
            manifest.name, manifest.version
        );
        return ExitCode::from(1);
    }
    // Stage beside the destination, then rename into place, so a
    // failed publish leaves no half-copied version behind.
    let staging = std::path::Path::new(registry)
        .join(&manifest.name)
        .join(format!(
            ".staging-{}-{}",
            manifest.version,
            std::process::id()
        ));
    // Load the signing seed before staging anything, so a bad key
    // fails fast and never leaves a half-published package.
    let seed = match sign_key {
        Some(key_path) => match tools::load_signing_seed(std::path::Path::new(key_path)) {
            Ok(seed) => Some(seed),
            Err(e) => {
                eprintln!("yevc: {e}");
                return ExitCode::from(2);
            }
        },
        None => None,
    };
    let entry_hash = tools::fnv_hash(entry_src.as_bytes());
    let mut signed_note = String::new();
    let publish = (|| -> Result<(), String> {
        if staging.exists() {
            std::fs::remove_dir_all(&staging).map_err(|e| e.to_string())?;
        }
        copy_tree(dirp, &staging).map_err(|e| e.to_string())?;
        let files = tools::collect_package_files(&staging, false)?;
        let signature = seed.as_ref().map(|seed| {
            tools::sign_package(
                seed,
                &manifest.name,
                &manifest.version,
                &manifest.entry,
                &entry_hash,
                &files,
            )
        });
        if let Some(sig) = &signature {
            signed_note = format!(" (signed by {})", tools::key_fingerprint(&sig.public_key));
        }
        let meta = tools::package_meta_json(
            &manifest.name,
            &manifest.version,
            &manifest.entry,
            &entry_hash,
            &files,
            signature.as_ref(),
        );
        std::fs::write(staging.join("yev-package.json"), meta).map_err(|e| e.to_string())?;
        std::fs::write(
            staging.join("yev-files.json"),
            format!("{{\"files\":{}}}\n", tools::package_files_json(&files)),
        )
        .map_err(|e| e.to_string())?;
        std::fs::rename(&staging, &dest).map_err(|e| e.to_string())
    })();
    match publish {
        Ok(()) => {
            println!(
                "published {} {}{} to {}",
                manifest.name,
                manifest.version,
                signed_note,
                dest.display()
            );
            ExitCode::SUCCESS
        }
        Err(e) => {
            let _ = std::fs::remove_dir_all(&staging);
            eprintln!("yevc: publish failed: {e}");
            ExitCode::from(2)
        }
    }
}

/// `yevc registry token add|list|revoke`: operator-side token
/// management. Only SHA-256 hashes are stored; the token text is
/// printed once at creation.
fn cmd_registry_token(args: &[String]) -> ExitCode {
    let mut positional: Vec<&str> = Vec::new();
    let mut owner: Option<&str> = None;
    let mut id: Option<&str> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--owner" | "--id" => {
                let Some(value) = args.get(i + 1) else {
                    return usage_error(&format!("`registry token {}` takes a value", args[i]));
                };
                if args[i] == "--owner" {
                    owner = Some(value);
                } else {
                    id = Some(value);
                }
                i += 2;
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `registry token`"));
            }
            other => {
                positional.push(other);
                i += 1;
            }
        }
    }
    let (Some(action), Some(registry)) = (positional.first(), positional.get(1)) else {
        return usage_error(
            "`registry token` takes `add|list|revoke <registry-dir> [--owner <name>] [--id <prefix>]`",
        );
    };
    if positional.len() != 2 {
        return usage_error("`registry token` takes exactly an action and a registry directory");
    }
    let registry = std::path::Path::new(registry);
    match *action {
        "add" => {
            let Some(owner) = owner else {
                return usage_error("`registry token add` takes --owner <name>");
            };
            match tools::registry_token_add(registry, owner) {
                Ok(token) => {
                    println!("token for {owner} (shown once; only its SHA-256 is stored):");
                    println!("{token}");
                    println!("give it to the publisher as YEV_REGISTRY_TOKEN; never commit it");
                    ExitCode::SUCCESS
                }
                Err(e) => {
                    eprintln!("yevc: {e}");
                    ExitCode::from(1)
                }
            }
        }
        "list" => match tools::registry_token_list(registry) {
            Ok(tokens) => {
                if tokens.is_empty() {
                    println!("no tokens configured (registry is read-only)");
                }
                for token in &tokens {
                    println!(
                        "{} owner={} created={} {}",
                        token.id(),
                        token.owner,
                        token.created,
                        if token.revoked { "revoked" } else { "active" }
                    );
                }
                ExitCode::SUCCESS
            }
            Err(e) => {
                eprintln!("yevc: {e}");
                ExitCode::from(1)
            }
        },
        "revoke" => {
            let Some(owner) = owner else {
                return usage_error("`registry token revoke` takes --owner <name>");
            };
            match tools::registry_token_revoke(registry, owner, id) {
                Ok(0) => {
                    eprintln!("yevc: no active token matched owner {owner}");
                    ExitCode::from(1)
                }
                Ok(count) => {
                    println!("revoked {count} token(s) for {owner}");
                    ExitCode::SUCCESS
                }
                Err(e) => {
                    eprintln!("yevc: {e}");
                    ExitCode::from(1)
                }
            }
        }
        other => usage_error(&format!(
            "unknown `registry token` action `{other}` (add|list|revoke)"
        )),
    }
}

/// `yevc registry audit <registry-dir>`: verify the hash-chained
/// audit log and print it. Nonzero exit when the chain is broken.
fn cmd_registry_audit(args: &[String]) -> ExitCode {
    if args.len() != 1 || args[0].starts_with('-') {
        return usage_error("`registry audit` takes <registry-dir>");
    }
    match tools::registry_audit_verify(std::path::Path::new(&args[0])) {
        Ok(entries) => {
            for entry in &entries {
                println!(
                    "#{} {} {} {} {} owner={} {} {}",
                    entry.seq,
                    entry.ts,
                    entry.action,
                    entry.package,
                    entry.version,
                    entry.owner,
                    entry.result,
                    entry.detail
                );
            }
            println!(
                "audit log ok: {} entr(ies), hash chain verified",
                entries.len()
            );
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("yevc: {e}");
            ExitCode::from(1)
        }
    }
}

/// `yevc registry serve <registry-dir> --port <n> --cert <chain.pem>
/// --key <key.pem> [--max-requests <n>]`: serve the live registry
/// over TLS (std/https.yev terminates TLS; publish/yank are
/// authenticated). Clients use YEV_REGISTRY=https://host:port
/// with YEV_REGISTRY_CA_FILE set to the issuing CA (or a
/// system-trusted certificate).
fn cmd_registry(rest: &[String]) -> ExitCode {
    match rest.first().map(|a| a.as_str()) {
        Some("serve") => {}
        Some("token") => return cmd_registry_token(&rest[1..]),
        Some("audit") => return cmd_registry_audit(&rest[1..]),
        _ => return usage_error("`registry` takes `serve|token|audit ...` (see usage)"),
    }
    let args = &rest[1..];
    let mut registry: Option<&str> = None;
    let mut port: Option<u16> = None;
    let mut cert: Option<&str> = None;
    let mut key: Option<&str> = None;
    let mut max_requests: u64 = 0;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--port" | "--cert" | "--key" | "--max-requests" => {
                let Some(value) = args.get(i + 1) else {
                    return usage_error(&format!("`{}` takes a value", args[i]));
                };
                match args[i].as_str() {
                    "--port" => {
                        port = value.parse::<u16>().ok().filter(|p| *p > 0);
                        if port.is_none() {
                            return usage_error("--port takes a port number 1..=65535");
                        }
                    }
                    "--cert" => cert = Some(value),
                    "--key" => key = Some(value),
                    _ => {
                        max_requests = match value.parse::<u64>() {
                            Ok(n) => n,
                            Err(_) => {
                                return usage_error("--max-requests takes a count");
                            }
                        };
                    }
                }
                i += 2;
            }
            other if !other.starts_with('-') && registry.is_none() => {
                registry = Some(other);
                i += 1;
            }
            other => {
                return usage_error(&format!(
                    "unexpected argument `{other}` for `registry serve`"
                ));
            }
        }
    }
    let (Some(registry), Some(port), Some(cert), Some(key)) = (registry, port, cert, key) else {
        return usage_error(
            "`registry serve` takes <registry-dir> --port <n> --cert <chain.pem> --key <key.pem>",
        );
    };
    match tools::registry_serve_tls(
        std::path::Path::new(registry),
        port,
        std::path::Path::new(cert),
        std::path::Path::new(key),
        max_requests,
    ) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("yevc: registry serve: {e}");
            ExitCode::from(1)
        }
    }
}

fn cmd_add(project: &str, name: &str, version: &str) -> ExitCode {
    if !tools::valid_package_name(name) {
        eprintln!("yevc: invalid package name `{name}`");
        return ExitCode::from(2);
    }
    if !tools::valid_version(version) {
        eprintln!("yevc: invalid version `{version}` (no `/` or `..`)");
        return ExitCode::from(2);
    }
    let dirp = std::path::Path::new(project);
    let toml_path = dirp.join("yev.toml");
    let text = match std::fs::read_to_string(&toml_path) {
        Ok(t) => t,
        Err(e) => {
            eprintln!("yevc: cannot read {}: {e}", toml_path.display());
            return ExitCode::from(2);
        }
    };
    // The package and exact version must exist in the registry
    // (and pass its integrity check) before the manifest is touched.
    let extra = vec![dirp.join("yev-registry")];
    if let Err(e) = tools::resolve_package(name, Some(version), &extra) {
        eprintln!("yevc: cannot add `{name}` {version}: {e}");
        return ExitCode::from(1);
    }
    let manifest = match tools::parse_manifest(&text) {
        Ok(m) => m,
        Err(e) => {
            eprintln!("yevc: {e}");
            return ExitCode::from(2);
        }
    };
    if let Some((_, existing)) = manifest.dependencies.iter().find(|(n, _)| n == name) {
        if existing == version {
            println!("dependency {name} {version} already present");
            return ExitCode::SUCCESS;
        }
    }
    // Insert/replace inside the real [dependencies] section.
    let mut lines: Vec<String> = text.lines().map(|l| l.to_string()).collect();
    let mut section = String::new();
    let mut deps_header: Option<usize> = None;
    let mut existing_line: Option<usize> = None;
    for (i, line) in lines.iter().enumerate() {
        let trimmed = line.trim();
        let code = trimmed.split('#').next().unwrap_or("").trim();
        if code.starts_with('[') && code.ends_with(']') {
            section = code[1..code.len() - 1].trim().to_string();
            if section == "dependencies" {
                deps_header = Some(i);
            }
            continue;
        }
        if section == "dependencies" {
            if let Some((k, _)) = code.split_once('=') {
                if k.trim().trim_matches(['"', '\'']) == name {
                    existing_line = Some(i);
                }
            }
        }
    }
    let entry_line = format!("{name} = \"{version}\"");
    match (existing_line, deps_header) {
        (Some(i), _) => lines[i] = entry_line,
        (None, Some(i)) => lines.insert(i + 1, entry_line),
        (None, None) => {
            if !lines.is_empty() && !lines.last().unwrap().is_empty() {
                lines.push(String::new());
            }
            lines.push("[dependencies]".to_string());
            lines.push(entry_line);
        }
    }
    let mut new_text = lines.join("\n");
    new_text.push('\n');
    match std::fs::write(&toml_path, new_text) {
        Ok(()) => {
            println!("added dependency {name} {version}");
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("yevc: cannot write {}: {e}", toml_path.display());
            ExitCode::from(2)
        }
    }
}

fn collect_tests(dir: &std::path::Path, out: &mut Vec<std::path::PathBuf>) {
    let Ok(rd) = std::fs::read_dir(dir) else {
        return;
    };
    let mut entries: Vec<_> = rd.filter_map(|e| e.ok()).collect();
    entries.sort_by_key(|e| e.file_name());
    for entry in entries {
        let path = entry.path();
        let Ok(file_type) = entry.file_type() else {
            continue;
        };
        if file_type.is_symlink() {
            continue;
        }
        if file_type.is_dir() {
            collect_tests(&path, out);
        } else if path.extension().map(|x| x == "yev").unwrap_or(false) {
            out.push(path);
        }
    }
}

/// Create a fresh private temp directory. `create_dir` fails if the
/// path already exists (including as a planted symlink), so the
/// directory is never shared or followed.
fn fresh_temp_dir(tag: &str) -> Option<std::path::PathBuf> {
    for attempt in 0..100u32 {
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.subsec_nanos())
            .unwrap_or(0);
        let dir = std::env::temp_dir().join(format!(
            "yevc-{tag}-{}-{nanos}-{attempt}",
            std::process::id()
        ));
        match std::fs::create_dir(&dir) {
            Ok(()) => return Some(dir),
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
            Err(_) => return None,
        }
    }
    None
}

fn cmd_test(dir: &str) -> ExitCode {
    let dirp = std::path::Path::new(dir);
    let tests = dirp.join("tests");
    if !tests.is_dir() {
        eprintln!(
            "yevc: cannot read tests/: {} does not exist",
            tests.display()
        );
        return ExitCode::from(2);
    }
    let mut entries = Vec::new();
    collect_tests(&tests, &mut entries);
    entries.sort();
    if entries.is_empty() {
        eprintln!("yevc: no tests found under {}", tests.display());
        println!("0/0 tests passed");
        return ExitCode::from(1);
    }
    let timeout_ms: u64 = std::env::var("YEV_TEST_TIMEOUT_MS")
        .ok()
        .and_then(|v| v.parse().ok())
        .filter(|v| *v > 0)
        .unwrap_or(10_000);
    let Some(tmp_dir) = fresh_temp_dir("test") else {
        eprintln!("yevc: cannot create a unique temporary directory");
        return ExitCode::from(2);
    };
    let mut passed = 0usize;
    for (idx, test) in entries.iter().enumerate() {
        let bin = tmp_dir.join(format!("test-{idx}"));
        let code = build_entry(test, &bin);
        if code != ExitCode::SUCCESS {
            println!("FAIL {} (build)", test.display());
            continue;
        }
        let expected_path = test.with_extension("expected");
        let expected = match std::fs::read_to_string(&expected_path) {
            Ok(e) => e,
            Err(_) => {
                println!(
                    "FAIL {} (missing .expected file: {})",
                    test.display(),
                    expected_path.display()
                );
                continue;
            }
        };
        // Run with a timeout; stdout/stderr go to files so a chatty
        // or hung test cannot deadlock on a full pipe.
        let stdout_path = tmp_dir.join(format!("test-{idx}.out"));
        let stderr_path = tmp_dir.join(format!("test-{idx}.err"));
        let run = (|| -> Result<(bool, bool), String> {
            let stdout_file = std::fs::File::create(&stdout_path).map_err(|e| e.to_string())?;
            let stderr_file = std::fs::File::create(&stderr_path).map_err(|e| e.to_string())?;
            let mut child = std::process::Command::new(&bin)
                .stdin(std::process::Stdio::null())
                .stdout(stdout_file)
                .stderr(stderr_file)
                .spawn()
                .map_err(|e| e.to_string())?;
            let deadline = std::time::Instant::now() + std::time::Duration::from_millis(timeout_ms);
            loop {
                match child.try_wait() {
                    Ok(Some(status)) => return Ok((status.success(), false)),
                    Ok(None) => {
                        if std::time::Instant::now() >= deadline {
                            let _ = child.kill();
                            let _ = child.wait();
                            return Ok((false, true));
                        }
                        std::thread::sleep(std::time::Duration::from_millis(5));
                    }
                    Err(e) => return Err(e.to_string()),
                }
            }
        })();
        match run {
            Ok((_, true)) => {
                println!("FAIL {} (timeout after {timeout_ms} ms)", test.display());
            }
            Ok((success, false)) => {
                let stdout = std::fs::read_to_string(&stdout_path).unwrap_or_default();
                if success && stdout == expected {
                    passed += 1;
                    println!("PASS {}", test.display());
                } else {
                    let stderr = std::fs::read_to_string(&stderr_path).unwrap_or_default();
                    println!(
                        "FAIL {} (exit ok: {success}, stdout {stdout:?}, expected {expected:?}{})",
                        test.display(),
                        if stderr.is_empty() {
                            String::new()
                        } else {
                            format!(", stderr {stderr:?}")
                        }
                    );
                }
            }
            Err(e) => println!("FAIL {} ({e})", test.display()),
        }
    }
    let _ = std::fs::remove_dir_all(&tmp_dir);
    println!("{passed}/{} tests passed", entries.len());
    if passed == entries.len() {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(1)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn codes(src: &str) -> Vec<&'static str> {
        check_source("test.yev", src)
            .iter()
            .map(|d| d.code)
            .collect()
    }

    #[test]
    fn valid_hello() {
        assert!(codes("fn main() -> Int { println(\"hi\"); return 0; }").is_empty());
    }

    #[test]
    fn borrow_conflict_e202() {
        let src = "fn f(a: &mut List<Int>, b: &List<Int>) -> Unit { } \
                   fn main() -> Int { var xs: List<Int> = [1]; f(&mut xs, &xs); return 0; }";
        assert!(codes(src).contains(&"E202"), "{:?}", codes(src));
    }

    #[test]
    fn return_borrow_e203() {
        let src = "fn f(s: &String) -> &String { return s; } \
                   fn main() -> Int { return 0; }";
        assert!(codes(src).contains(&"E203"), "{:?}", codes(src));
    }

    #[test]
    fn missing_return_e102() {
        let src = "fn f() -> Int { let x: Int = 1; } fn main() -> Int { return 0; }";
        assert!(codes(src).contains(&"E102"));
    }

    #[test]
    fn move_in_loop_e201() {
        let src = "fn consume(s: String) -> Unit { println(&s); } \
                   fn main() -> Int { let name: String = \"x\"; var i: Int = 0; \
                   while i < 2 { consume(name); i = i + 1; } return 0; }";
        assert!(codes(src).contains(&"E201"), "{:?}", codes(src));
    }

    #[test]
    fn yir_verifies() {
        let src = "fn main() -> Int { let x: Int = 40; println(x + 2); return 0; }";
        let mut front = frontend("test.yev", src).unwrap();
        let module = yir::lower(&front.prog, &mut front.checker);
        assert!(module.verify().is_ok(), "{:?}", module.verify());
        assert!(module.to_text().contains("add.checked"));
    }

    #[test]
    fn library_without_main_checks_when_not_required() {
        let src = "fn helper() -> Int { return 1; }";
        assert!(frontend_opts("lib.yev", src, false).is_ok());
        assert!(frontend_opts("lib.yev", src, true).is_err());
    }

    #[test]
    fn diamond_imports_load_once_and_errors_name_their_file() {
        let dir = fresh_temp_dir("unit").unwrap();
        std::fs::write(dir.join("base.yev"), "fn base() -> Int { return 1; }\n").unwrap();
        std::fs::write(
            dir.join("a.yev"),
            "import \"base.yev\";\nfn a() -> Int { return base(); }\n",
        )
        .unwrap();
        std::fs::write(
            dir.join("b.yev"),
            "import \"base.yev\";\nfn b() -> Int { return base(); }\n",
        )
        .unwrap();
        let main = dir.join("main.yev");
        let src = "import \"a.yev\";\nimport \"b.yev\";\nfn main() -> Int { return a() + b(); }\n";
        std::fs::write(&main, src).unwrap();
        let front = frontend(&main.to_string_lossy(), src);
        assert!(front.is_ok(), "diamond import must not duplicate `base`");

        // An error inside an imported file is attributed to that file,
        // and the editor buffer (not the disk copy) is what is checked.
        std::fs::write(dir.join("bad.yev"), "fn bad() -> Int { return true; }\n").unwrap();
        let src2 = "import \"bad.yev\";\nfn main() -> Int { return 0; }\n";
        let errors = check_source_files(&main.to_string_lossy(), src2);
        assert!(
            errors.iter().any(|e| e.file.ends_with("bad.yev")),
            "errors must name bad.yev: {:?}",
            errors.iter().map(|e| e.render()).collect::<Vec<_>>()
        );
        let _ = std::fs::remove_dir_all(&dir);
    }
}

// ---------------------------------------------------------------------
// Signing, SBOM/audit, bench, trace/debug commands (spec 15, 22-24).
// ---------------------------------------------------------------------

// ---- CLI completion commands (spec chapter 22) ----
// Thin wrappers: logic lives in tools.rs, except `run`, which needs
// the compiler pipeline, and `inspect <file.yev>`, which needs the
// frontend. Exit codes: 0 ok, 1 refused/failed check, 2 usage/I/O.

fn tool_exit(result: Result<String, tools::ToolError>) -> ExitCode {
    match result {
        Ok(message) => {
            println!("{message}");
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("yevc: {}", e.message);
            ExitCode::from(e.code)
        }
    }
}

fn cmd_init(args: &[String]) -> ExitCode {
    let mut dir: Option<String> = None;
    let mut name: Option<String> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--name" => match args.get(i + 1) {
                Some(v) => {
                    name = Some(v.clone());
                    i += 2;
                }
                None => return usage_error("`init --name` needs a project name"),
            },
            other if other.starts_with("--name=") => {
                name = Some(other["--name=".len()..].to_string());
                i += 1;
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `init`"));
            }
            other => {
                if dir.is_some() {
                    return usage_error("`init` takes at most one directory");
                }
                dir = Some(other.to_string());
                i += 1;
            }
        }
    }
    let dir = dir.unwrap_or_else(|| ".".to_string());
    match tools::init_project(std::path::Path::new(&dir), name.as_deref()) {
        Ok(report) => {
            println!("initialized project {} in {dir}", report.name);
            for rel in &report.created {
                println!("  created {rel}");
            }
            for rel in &report.kept {
                println!("  kept existing {rel}");
            }
            ExitCode::SUCCESS
        }
        Err(e) => tool_exit(Err(e)),
    }
}

fn run_built(bin: &std::path::Path, prog_args: &[String]) -> ExitCode {
    match std::process::Command::new(bin).args(prog_args).status() {
        Ok(status) => match status.code() {
            Some(code) => ExitCode::from(u8::try_from(code).unwrap_or(1)),
            None => {
                eprintln!("yevc: program terminated by a signal ({status})");
                ExitCode::from(1)
            }
        },
        Err(e) => {
            eprintln!("yevc: cannot run {}: {e}", bin.display());
            ExitCode::from(2)
        }
    }
}

fn cmd_run(args: &[String]) -> ExitCode {
    let split = args.iter().position(|a| a == "--").unwrap_or(args.len());
    let (head, prog_args) = (&args[..split], &args[split..]);
    let prog_args: &[String] = if prog_args.is_empty() {
        prog_args
    } else {
        &prog_args[1..]
    };
    if head.len() > 1 {
        return usage_error("`run` takes one file or project directory, then `-- args...`");
    }
    if let Some(flag) = head.first().filter(|a| a.starts_with('-')) {
        return usage_error(&format!("unknown flag `{flag}` for `run`"));
    }
    let target = head.first().cloned().unwrap_or_else(|| ".".to_string());
    let path = std::path::Path::new(&target);
    if path.is_dir() {
        // Build the project (writing build/<name> + yev.lock), then
        // run it; build chatter stays off stdout so the program's
        // own output is exactly what the caller sees.
        let code = cmd_build_project_quiet(&target, true);
        if code != ExitCode::SUCCESS {
            return code;
        }
        let manifest = match tools::read_manifest(path) {
            Ok(m) => m,
            Err(e) => {
                eprintln!("yevc: {e}");
                return ExitCode::from(2);
            }
        };
        return run_built(&path.join("build").join(&manifest.name), prog_args);
    }
    if !path.is_file() {
        eprintln!("yevc: {target} is not a .yev file or project directory");
        return ExitCode::from(2);
    }
    let Some(tmp_dir) = fresh_temp_dir("run") else {
        eprintln!("yevc: cannot create a unique temporary directory");
        return ExitCode::from(2);
    };
    let bin = tmp_dir.join("program");
    let code = build_entry(path, &bin);
    let code = if code == ExitCode::SUCCESS {
        run_built(&bin, prog_args)
    } else {
        code
    };
    let _ = std::fs::remove_dir_all(&tmp_dir);
    code
}

fn cmd_remove(args: &[String]) -> ExitCode {
    let (project, name) = match args {
        [name] if !name.starts_with('-') => (".".to_string(), name.clone()),
        [project, name] if !project.starts_with('-') && !name.starts_with('-') => {
            (project.clone(), name.clone())
        }
        _ => return usage_error("`remove` takes [<project-dir>] <name>"),
    };
    tool_exit(tools::remove_dependency(
        std::path::Path::new(&project),
        &name,
    ))
}

fn cmd_update(args: &[String]) -> ExitCode {
    let mut positional: Vec<String> = Vec::new();
    for arg in args {
        if arg.starts_with('-') {
            return usage_error(&format!("unknown flag `{arg}` for `update`"));
        }
        positional.push(arg.clone());
    }
    // `update`, `update <project>`, `update <name>` (in `.`), or
    // `update <project> <name>`: a lone argument that is a project
    // directory is the project, otherwise it is a dependency name.
    let (project, only) = match positional.as_slice() {
        [] => (".".to_string(), None),
        [one] if std::path::Path::new(one).join("yev.toml").is_file() => (one.clone(), None),
        [one] => (".".to_string(), Some(one.clone())),
        [project, name] => (project.clone(), Some(name.clone())),
        _ => return usage_error("`update` takes [<project-dir>] [<name>]"),
    };
    match tools::update_dependencies(std::path::Path::new(&project), only.as_deref()) {
        Ok(changes) => {
            if changes.is_empty() {
                println!("all dependencies are up to date (yev.lock refreshed)");
            }
            for (name, old, new) in &changes {
                println!("updated {name} {old} -> {new}");
            }
            ExitCode::SUCCESS
        }
        Err(e) => tool_exit(Err(e)),
    }
}

fn cmd_lock(args: &[String]) -> ExitCode {
    let mut project: Option<String> = None;
    let mut check = false;
    for arg in args {
        match arg.as_str() {
            "--check" => check = true,
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `lock`"));
            }
            other => {
                if project.is_some() {
                    return usage_error("`lock` takes at most one project directory");
                }
                project = Some(other.to_string());
            }
        }
    }
    let project = project.unwrap_or_else(|| ".".to_string());
    let dir = std::path::Path::new(&project);
    if check {
        return match tools::expected_lockfile(dir) {
            Ok((manifest, deps, expected)) => match std::fs::read_to_string(dir.join("yev.lock")) {
                Ok(actual) if actual == expected => {
                    println!(
                        "ok: yev.lock for {} {} is up to date ({} dependencies)",
                        manifest.name,
                        manifest.version,
                        deps.len()
                    );
                    ExitCode::SUCCESS
                }
                Ok(_) => {
                    eprintln!("yevc: yev.lock is stale; run `yevc lock {project}`");
                    ExitCode::from(1)
                }
                Err(_) => {
                    eprintln!("yevc: no yev.lock; run `yevc lock {project}`");
                    ExitCode::from(1)
                }
            },
            Err(e) => tool_exit(Err(e)),
        };
    }
    match tools::write_lockfile(dir) {
        Ok((manifest, deps)) => {
            println!(
                "locked {} {} ({} dependencies) in {}",
                manifest.name,
                manifest.version,
                deps.len(),
                dir.join("yev.lock").display()
            );
            ExitCode::SUCCESS
        }
        Err(e) => tool_exit(Err(e)),
    }
}

fn cmd_package(args: &[String]) -> ExitCode {
    let mut project: Option<String> = None;
    let mut output: Option<String> = None;
    let mut sign_key: Option<String> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "-o" | "--output" => match args.get(i + 1) {
                Some(v) => {
                    output = Some(v.clone());
                    i += 2;
                }
                None => return usage_error("`package -o` needs an archive path"),
            },
            "--sign-key" | "--key" => match args.get(i + 1) {
                Some(v) => {
                    sign_key = Some(v.clone());
                    i += 2;
                }
                None => return usage_error("`package --sign-key` needs a key file"),
            },
            other if other.starts_with("--sign-key=") => {
                sign_key = Some(other["--sign-key=".len()..].to_string());
                i += 1;
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `package`"));
            }
            other => {
                if project.is_some() {
                    return usage_error("`package` takes at most one project directory");
                }
                project = Some(other.to_string());
                i += 1;
            }
        }
    }
    let project = project.unwrap_or_else(|| ".".to_string());
    let dir = std::path::Path::new(&project);
    // Like publish: a package that does not check is never packaged.
    let manifest = match tools::read_manifest(dir) {
        Ok(m) => m,
        Err(e) => {
            eprintln!("yevc: {e}");
            return ExitCode::from(2);
        }
    };
    let entry = dir.join(&manifest.entry);
    let entry_src = match read_source(&entry.to_string_lossy()) {
        Ok(s) => s,
        Err(code) => return code,
    };
    if let Err(errors) = frontend_opts(&entry.to_string_lossy(), &entry_src, false) {
        eprintln!("yevc: package does not check; not packaging:");
        print_errors(&errors);
        return ExitCode::from(1);
    }
    let sign_key = sign_key.or_else(|| std::env::var("YEV_SIGNING_KEY_FILE").ok());
    match tools::package_project(
        dir,
        output.as_deref().map(std::path::Path::new),
        sign_key.as_deref().map(std::path::Path::new),
    ) {
        Ok(report) => {
            println!(
                "packaged {} {} ({} files, {} bytes) to {}",
                manifest.name,
                manifest.version,
                report.files,
                report.bytes,
                report.archive.display()
            );
            println!("sha256: {}", report.sha256);
            match &report.signer {
                Some(key) => println!("signed: ed25519 {} ({key})", tools::key_fingerprint(key)),
                None => println!("unsigned (pass --sign-key to sign)"),
            }
            ExitCode::SUCCESS
        }
        Err(e) => tool_exit(Err(e)),
    }
}

fn cmd_clean(args: &[String]) -> ExitCode {
    let mut project: Option<String> = None;
    let mut dry_run = false;
    for arg in args {
        match arg.as_str() {
            "--dry-run" => dry_run = true,
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `clean`"));
            }
            other => {
                if project.is_some() {
                    return usage_error("`clean` takes at most one project directory");
                }
                project = Some(other.to_string());
            }
        }
    }
    let project = project.unwrap_or_else(|| ".".to_string());
    match tools::clean_project(std::path::Path::new(&project), dry_run) {
        Ok(removed) if removed.is_empty() => {
            println!("nothing to clean in {project}");
            ExitCode::SUCCESS
        }
        Ok(removed) => {
            for item in &removed {
                if dry_run {
                    println!("would remove {item}");
                } else {
                    println!("removed {item}");
                }
            }
            ExitCode::SUCCESS
        }
        Err(e) => tool_exit(Err(e)),
    }
}

fn cmd_doctor(args: &[String]) -> ExitCode {
    let mut project: Option<String> = None;
    let mut json = false;
    for arg in args {
        match arg.as_str() {
            "--json" => json = true,
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `doctor`"));
            }
            other => {
                if project.is_some() {
                    return usage_error("`doctor` takes at most one project directory");
                }
                project = Some(other.to_string());
            }
        }
    }
    // Default: the current directory when it is a project.
    let project = project.or_else(|| {
        std::path::Path::new("yev.toml")
            .is_file()
            .then(|| ".".to_string())
    });
    if let Some(dir) = &project {
        if !std::path::Path::new(dir).is_dir() {
            eprintln!("yevc: {dir} is not a project directory");
            return ExitCode::from(2);
        }
    }
    let checks = tools::doctor_checks(project.as_deref().map(std::path::Path::new), VERSION);
    let failures = checks.iter().filter(|c| c.status == "fail").count();
    let warnings = checks.iter().filter(|c| c.status == "warn").count();
    if json {
        let items: Vec<String> = checks
            .iter()
            .map(|c| {
                format!(
                    "{{\"check\":\"{}\",\"status\":\"{}\",\"detail\":\"{}\"}}",
                    tools::json_escape(&c.name),
                    c.status,
                    tools::json_escape(&c.detail)
                )
            })
            .collect();
        println!(
            "{{\"checks\":[{}],\"failures\":{failures},\"warnings\":{warnings}}}",
            items.join(",")
        );
    } else {
        for check in &checks {
            println!("[{}] {}: {}", check.status, check.name, check.detail);
        }
        println!("doctor: {failures} failures, {warnings} warnings");
    }
    if failures == 0 {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(1)
    }
}

fn cmd_inspect(args: &[String]) -> ExitCode {
    let mut target: Option<String> = None;
    let mut json = false;
    for arg in args {
        match arg.as_str() {
            "--json" => json = true,
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `inspect`"));
            }
            other => {
                if target.is_some() {
                    return usage_error("`inspect` takes at most one target");
                }
                target = Some(other.to_string());
            }
        }
    }
    let target = target.unwrap_or_else(|| ".".to_string());
    let path = std::path::Path::new(&target);
    if path.is_dir() {
        return match tools::inspect_dir(path, json) {
            Ok(text) => {
                print!("{text}");
                ExitCode::SUCCESS
            }
            Err(e) => tool_exit(Err(e)),
        };
    }
    if !path.is_file() {
        eprintln!("yevc: {target} is not a project, package or .yev file");
        return ExitCode::from(2);
    }
    let src = match read_source(&target) {
        Ok(s) => s,
        Err(code) => return code,
    };
    let front = match frontend_opts(&target, &src, false) {
        Ok(f) => f,
        Err(errors) => {
            print_errors(&errors);
            return ExitCode::from(1);
        }
    };
    let (
        mut fns,
        mut structs,
        mut enums,
        mut consts,
        mut impls,
        mut traits,
        mut aliases,
        mut imports,
        mut classes,
    ) = (0, 0, 0, 0, 0, 0, 0, 0, 0);
    let mut fn_names: Vec<String> = Vec::new();
    for item in &front.prog.items {
        match item {
            ast::Item::Fn(f) => {
                fns += 1;
                fn_names.push(f.name.clone());
            }
            ast::Item::Struct(_) => structs += 1,
            ast::Item::Enum(_) => enums += 1,
            ast::Item::Const(c) => {
                if !c.name.starts_with("$class$") && !c.name.starts_with("$meta$") {
                    consts += 1;
                }
            }
            ast::Item::Class(_) => classes += 1,
            ast::Item::Impl(_) => impls += 1,
            ast::Item::Trait(_) => traits += 1,
            ast::Item::TypeAlias(_) => aliases += 1,
            ast::Item::Import(..) => imports += 1,
        }
    }
    let has_main = fn_names.iter().any(|n| n == "main");
    if json {
        let names: Vec<String> = fn_names
            .iter()
            .map(|n| format!("\"{}\"", tools::json_escape(n)))
            .collect();
        println!(
            "{{\"kind\":\"file\",\"path\":\"{}\",\"bytes\":{},\"sha256\":\"{}\",\"has_main\":{has_main},\"functions\":[{}],\"structs\":{structs},\"enums\":{enums},\"consts\":{consts},\"impls\":{impls},\"traits\":{traits},\"type_aliases\":{aliases},\"classes\":{classes},\"imports\":{imports},\"files_loaded\":{},\"packages\":{}}}",
            tools::json_escape(&target),
            src.len(),
            tools::sha256_hex(src.as_bytes()),
            names.join(","),
            front.files.len(),
            front.packages.len()
        );
    } else {
        println!(
            "file {target} ({} bytes, sha256 {})",
            src.len(),
            tools::sha256_hex(src.as_bytes())
        );
        println!(
            "functions: {fns}{}, structs: {structs}, enums: {enums}, consts: {consts}, impls: {impls}, traits: {traits}, type aliases: {aliases}, classes: {classes}, imports: {imports}",
            if has_main { " (with main)" } else { " (library, no main)" }
        );
        if !fn_names.is_empty() {
            println!("  {}", fn_names.join(", "));
        }
        println!(
            "files loaded: {}, packages resolved: {}",
            front.files.len(),
            front.packages.len()
        );
    }
    ExitCode::SUCCESS
}

fn cmd_generate(args: &[String]) -> ExitCode {
    let mut positional: Vec<String> = Vec::new();
    for arg in args {
        if arg.starts_with('-') {
            return usage_error(&format!("unknown flag `{arg}` for `generate`"));
        }
        positional.push(arg.clone());
    }
    let (kind, name, project) = match positional.as_slice() {
        [kind, name] => (kind.clone(), name.clone(), ".".to_string()),
        [kind, name, project] => (kind.clone(), name.clone(), project.clone()),
        _ => return usage_error("`generate` takes <module|test|example> <name> [<project-dir>]"),
    };
    match tools::generate_file(std::path::Path::new(&project), &kind, &name) {
        Ok(created) => {
            for path in &created {
                println!("created {path}");
            }
            ExitCode::SUCCESS
        }
        Err(e) => tool_exit(Err(e)),
    }
}

fn cmd_sign(args: &[String]) -> ExitCode {
    let mut target: Option<String> = None;
    let mut key: Option<String> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--key" | "--sign-key" => match args.get(i + 1) {
                Some(v) => {
                    key = Some(v.clone());
                    i += 2;
                }
                None => return usage_error("`sign --key` needs a key file"),
            },
            other if other.starts_with("--key=") => {
                key = Some(other["--key=".len()..].to_string());
                i += 1;
            }
            other if other.starts_with("--sign-key=") => {
                key = Some(other["--sign-key=".len()..].to_string());
                i += 1;
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `sign`"));
            }
            other => {
                if target.is_some() {
                    return usage_error("`sign` takes exactly one target");
                }
                target = Some(other.to_string());
                i += 1;
            }
        }
    }
    let Some(target) = target else {
        return usage_error("`sign` takes <package-dir|project-dir|file> --key <file>");
    };
    let key = key.or_else(|| std::env::var("YEV_SIGNING_KEY_FILE").ok());
    let Some(key) = key else {
        return usage_error(
            "`sign` needs --key <file> (or YEV_SIGNING_KEY_FILE); create one with `yevc keygen`",
        );
    };
    tool_exit(tools::sign_target(
        std::path::Path::new(&target),
        std::path::Path::new(&key),
    ))
}

fn cmd_keygen(path: &str) -> ExitCode {
    let target = std::path::Path::new(path);
    if target.exists() {
        eprintln!("yevc: {path} already exists; refusing to overwrite a signing key");
        return ExitCode::from(1);
    }
    let seed = match tools::generate_seed() {
        Ok(seed) => seed,
        Err(e) => {
            eprintln!("yevc: {e}");
            return ExitCode::from(2);
        }
    };
    let public_key = tools::hex_encode(&tools::ed25519_public_key(&seed));
    let write_key = (|| -> std::io::Result<()> {
        use std::io::Write;
        let mut options = std::fs::OpenOptions::new();
        options.write(true).create_new(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            options.mode(0o600);
        }
        let mut file = options.open(target)?;
        writeln!(
            file,
            "# YEV Ed25519 signing seed — keep secret, never publish or commit this file"
        )?;
        writeln!(file, "{}", tools::hex_encode(&seed))?;
        std::fs::write(
            format!("{path}.pub"),
            format!("# YEV Ed25519 public key\n{public_key}\n"),
        )
    })();
    match write_key {
        Ok(()) => {
            println!("signing key written to {path} (keep it secret)");
            println!("public key: {public_key}");
            println!("fingerprint: {}", tools::key_fingerprint(&public_key));
            println!("public key also written to {path}.pub");
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("yevc: cannot write signing key {path}: {e}");
            let _ = std::fs::remove_file(target);
            ExitCode::from(2)
        }
    }
}

fn cmd_verify(dir: &str) -> ExitCode {
    let dirp = std::path::Path::new(dir);
    if !dirp.is_dir() {
        eprintln!("yevc: {dir} is not a package directory");
        return ExitCode::from(2);
    }
    match tools::verify_package_dir(dirp, None, None) {
        Ok(verified) => {
            println!(
                "ok: {} {} ({} files, entry {})",
                verified.meta.name,
                verified.meta.version,
                verified.files.len(),
                verified.meta.entry
            );
            match &verified.signer {
                Some(key) => println!(
                    "signed: ed25519 {} ({key}) — signature verified",
                    tools::key_fingerprint(key)
                ),
                None => println!(
                    "unsigned: file hashes verified, publisher not authenticated \
                     (set YEV_REQUIRE_SIGNATURE=1 to refuse unsigned packages)"
                ),
            }
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("yevc: verification failed: {e}");
            ExitCode::from(1)
        }
    }
}

fn project_manifest_and_deps(
    dir: &str,
) -> Result<(tools::Manifest, Vec<tools::ResolvedPackage>), ExitCode> {
    let dirp = std::path::Path::new(dir);
    if !dirp.is_dir() {
        eprintln!("yevc: {dir} is not a project directory");
        return Err(ExitCode::from(2));
    }
    let manifest = tools::read_manifest(dirp).map_err(|e| {
        eprintln!("yevc: {e}");
        ExitCode::from(2)
    })?;
    if let Err(e) = validate_manifest(&manifest, false) {
        eprintln!("yevc: {e}");
        return Err(ExitCode::from(2));
    }
    let extra = vec![dirp.join("yev-registry")];
    let deps = tools::resolve_dependency_graph(&manifest, &extra).map_err(|e| {
        eprintln!("yevc: {e}");
        ExitCode::from(1)
    })?;
    Ok((manifest, deps))
}

fn cmd_sbom(args: &[String]) -> ExitCode {
    let mut project: Option<String> = None;
    let mut format = "cyclonedx".to_string();
    let mut output: Option<String> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--format" => {
                match args.get(i + 1) {
                    Some(v) => format = v.clone(),
                    None => return usage_error("`sbom --format` needs cyclonedx or spdx"),
                }
                i += 2;
            }
            "-o" | "--output" => {
                match args.get(i + 1) {
                    Some(v) => output = Some(v.clone()),
                    None => return usage_error("`sbom -o` needs an output path"),
                }
                i += 2;
            }
            other if other.starts_with("--format=") => {
                format = other["--format=".len()..].to_string();
                i += 1;
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `sbom`"));
            }
            other => {
                if project.is_some() {
                    return usage_error("`sbom` takes exactly one project directory");
                }
                project = Some(other.to_string());
                i += 1;
            }
        }
    }
    let Some(project) = project else {
        return usage_error("`sbom` takes a project directory");
    };
    if !matches!(format.as_str(), "cyclonedx" | "spdx") {
        return usage_error("`sbom --format` must be cyclonedx or spdx");
    }
    let (manifest, deps) = match project_manifest_and_deps(&project) {
        Ok(v) => v,
        Err(code) => return code,
    };
    let (root, components) =
        match tools::sbom_components(&manifest, std::path::Path::new(&project), &deps) {
            Ok(v) => v,
            Err(e) => {
                eprintln!("yevc: {e}");
                return ExitCode::from(2);
            }
        };
    let text = if format == "spdx" {
        tools::sbom_spdx(&root, &components, VERSION)
    } else {
        tools::sbom_cyclonedx(&root, &components, VERSION)
    };
    match output {
        Some(path) => match std::fs::write(&path, text) {
            Ok(()) => {
                println!(
                    "sbom ({format}) for {} {} with {} dependencies written to {path}",
                    manifest.name,
                    manifest.version,
                    components.len()
                );
                ExitCode::SUCCESS
            }
            Err(e) => {
                eprintln!("yevc: cannot write {path}: {e}");
                ExitCode::from(2)
            }
        },
        None => {
            print!("{text}");
            ExitCode::SUCCESS
        }
    }
}

fn cmd_audit(args: &[String]) -> ExitCode {
    let mut project: Option<String> = None;
    let mut json = false;
    for arg in args {
        match arg.as_str() {
            "--json" => json = true,
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `audit`"));
            }
            other => {
                if project.is_some() {
                    return usage_error("`audit` takes exactly one project directory");
                }
                project = Some(other.to_string());
            }
        }
    }
    let Some(project) = project else {
        return usage_error("`audit` takes a project directory");
    };
    let dirp = std::path::Path::new(&project);
    if !dirp.is_dir() {
        eprintln!("yevc: {project} is not a project directory");
        return ExitCode::from(2);
    }
    let extra = vec![dirp.join("yev-registry")];
    let (manifest, deps, findings) = match tools::audit_project(dirp, &extra) {
        Ok(v) => v,
        Err(e) => {
            eprintln!("yevc: {e}");
            return ExitCode::from(2);
        }
    };
    let errors = findings.iter().filter(|f| f.severity == "error").count();
    let warnings = findings.iter().filter(|f| f.severity == "warning").count();
    if json {
        let items: Vec<String> = findings
            .iter()
            .map(|f| {
                format!(
                    "{{\"severity\":\"{}\",\"code\":\"{}\",\"message\":\"{}\"}}",
                    f.severity,
                    f.code,
                    tools::json_escape(&f.message)
                )
            })
            .collect();
        println!(
            "{{\"package\":\"{}\",\"version\":\"{}\",\"dependencies\":{},\"errors\":{},\"warnings\":{},\"findings\":[{}]}}",
            tools::json_escape(&manifest.name),
            tools::json_escape(&manifest.version),
            deps.len(),
            errors,
            warnings,
            items.join(",")
        );
    } else {
        println!(
            "audit {} {} ({} dependencies)",
            manifest.name,
            manifest.version,
            deps.len()
        );
        for finding in &findings {
            println!(
                "{} [{}] {}",
                finding.severity, finding.code, finding.message
            );
        }
        println!("audit: {errors} errors, {warnings} warnings");
        println!("note: local integrity/policy audit only; no vulnerability database is consulted");
    }
    if errors == 0 {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(1)
    }
}

/// Build `entry` (a .yev file) to `output`; returns the build time.
fn build_entry_timed(
    entry: &std::path::Path,
    output: &std::path::Path,
    opt: bool,
) -> Result<std::time::Duration, ExitCode> {
    let start = std::time::Instant::now();
    let path = entry.to_string_lossy().to_string();
    let src = read_source(&path)?;
    let mut front = frontend(&path, &src).map_err(|errors| {
        print_errors(&errors);
        ExitCode::from(1)
    })?;
    let mut module = yir::lower(&front.prog, &mut front.checker);
    if opt {
        opt::optimize(&mut module);
    }
    if let Err(e) = module.verify() {
        eprintln!("yevc: internal error: invalid YIR: {e}");
        return Err(ExitCode::from(2));
    }
    let code = build(&module, &output.to_string_lossy(), false, true);
    if code != ExitCode::SUCCESS {
        return Err(code);
    }
    Ok(start.elapsed())
}

/// Run a built program once with a timeout, stdout/stderr to files.
/// Returns (wall time, exit success, timed out).
fn run_timed(
    bin: &std::path::Path,
    prog_args: &[String],
    timeout_ms: u64,
    stdout_path: &std::path::Path,
    stderr_path: &std::path::Path,
) -> Result<(std::time::Duration, bool, bool), String> {
    let stdout_file = std::fs::File::create(stdout_path).map_err(|e| e.to_string())?;
    let stderr_file = std::fs::File::create(stderr_path).map_err(|e| e.to_string())?;
    let start = std::time::Instant::now();
    let mut child = std::process::Command::new(bin)
        .args(prog_args)
        .stdin(std::process::Stdio::null())
        .stdout(stdout_file)
        .stderr(stderr_file)
        .spawn()
        .map_err(|e| e.to_string())?;
    let deadline = start + std::time::Duration::from_millis(timeout_ms);
    loop {
        match child.try_wait() {
            Ok(Some(status)) => return Ok((start.elapsed(), status.success(), false)),
            Ok(None) => {
                if std::time::Instant::now() >= deadline {
                    let _ = child.kill();
                    let _ = child.wait();
                    return Ok((start.elapsed(), false, true));
                }
                std::thread::sleep(std::time::Duration::from_millis(1));
            }
            Err(e) => return Err(e.to_string()),
        }
    }
}

fn cmd_bench(args: &[String]) -> ExitCode {
    let mut target: Option<String> = None;
    let mut runs: usize = 10;
    let mut warmup: usize = 1;
    let mut opt = false;
    let mut json = false;
    let mut prog_args: Vec<String> = Vec::new();
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--" => {
                prog_args = args[i + 1..].to_vec();
                break;
            }
            "--runs" | "--warmup" => {
                let flag = args[i].clone();
                let Some(value) = args.get(i + 1).and_then(|v| v.parse::<usize>().ok()) else {
                    return usage_error(&format!("`bench {flag}` needs a non-negative number"));
                };
                if flag == "--runs" {
                    runs = value;
                } else {
                    warmup = value;
                }
                i += 2;
            }
            "--opt" => {
                opt = true;
                i += 1;
            }
            "--json" => {
                json = true;
                i += 1;
            }
            other if other.starts_with("--runs=") || other.starts_with("--warmup=") => {
                let (flag, value) = other.split_once('=').unwrap();
                let Ok(value) = value.parse::<usize>() else {
                    return usage_error(&format!("`bench {flag}` needs a non-negative number"));
                };
                if flag == "--runs" {
                    runs = value;
                } else {
                    warmup = value;
                }
                i += 1;
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `bench`"));
            }
            other => {
                if target.is_some() {
                    return usage_error("`bench` takes exactly one file or project directory");
                }
                target = Some(other.to_string());
                i += 1;
            }
        }
    }
    let Some(target) = target else {
        return usage_error("`bench` takes a .yev file or project directory");
    };
    if runs == 0 || runs > 10_000 || warmup > 10_000 {
        return usage_error("`bench --runs` must be 1..=10000 and --warmup 0..=10000");
    }
    let target_path = std::path::Path::new(&target);
    let entry = if target_path.is_dir() {
        match tools::read_manifest(target_path) {
            Ok(manifest) => target_path.join(&manifest.entry),
            Err(e) => {
                eprintln!("yevc: {e}");
                return ExitCode::from(2);
            }
        }
    } else {
        target_path.to_path_buf()
    };
    let Some(tmp_dir) = fresh_temp_dir("bench") else {
        eprintln!("yevc: cannot create a unique temporary directory");
        return ExitCode::from(2);
    };
    let bin = tmp_dir.join("bench-bin");
    let build_time = match build_entry_timed(&entry, &bin, opt) {
        Ok(t) => t,
        Err(code) => {
            let _ = std::fs::remove_dir_all(&tmp_dir);
            return code;
        }
    };
    let timeout_ms: u64 = std::env::var("YEV_BENCH_TIMEOUT_MS")
        .ok()
        .and_then(|v| v.parse().ok())
        .filter(|v| *v > 0)
        .unwrap_or(30_000);
    let stdout_path = tmp_dir.join("out");
    let stderr_path = tmp_dir.join("err");
    let mut samples: Vec<f64> = Vec::new();
    let mut stdout_hash: Option<String> = None;
    let mut stdout_bytes = 0usize;
    let mut failure: Option<String> = None;
    for run_idx in 0..warmup + runs {
        match run_timed(&bin, &prog_args, timeout_ms, &stdout_path, &stderr_path) {
            Ok((_, _, true)) => {
                failure = Some(format!("run timed out after {timeout_ms} ms"));
                break;
            }
            Ok((elapsed, success, false)) => {
                if !success {
                    let stderr = std::fs::read_to_string(&stderr_path).unwrap_or_default();
                    failure = Some(format!(
                        "program exited with failure{}",
                        if stderr.trim().is_empty() {
                            String::new()
                        } else {
                            format!(": {}", stderr.trim().chars().take(200).collect::<String>())
                        }
                    ));
                    break;
                }
                let stdout = std::fs::read(&stdout_path).unwrap_or_default();
                let hash = tools::sha256_hex(&stdout);
                match &stdout_hash {
                    None => {
                        stdout_hash = Some(hash);
                        stdout_bytes = stdout.len();
                    }
                    Some(expected) if *expected != hash => {
                        failure = Some(
                            "program output changed between runs; refusing to bench a \
                             non-deterministic program"
                                .to_string(),
                        );
                        break;
                    }
                    _ => {}
                }
                if run_idx >= warmup {
                    samples.push(elapsed.as_secs_f64() * 1000.0);
                }
            }
            Err(e) => {
                failure = Some(e);
                break;
            }
        }
    }
    let _ = std::fs::remove_dir_all(&tmp_dir);
    if let Some(failure) = failure {
        eprintln!("yevc: bench failed: {failure}");
        return ExitCode::from(1);
    }
    let stats = tools::bench_stats(&samples).expect("runs >= 1");
    let build_ms = build_time.as_secs_f64() * 1000.0;
    if json {
        println!(
            "{{\"target\":\"{}\",\"opt\":{},\"build_ms\":{:.3},\"runs\":{},\"warmup\":{},\
             \"min_ms\":{:.3},\"median_ms\":{:.3},\"mean_ms\":{:.3},\"p95_ms\":{:.3},\
             \"max_ms\":{:.3},\"stddev_ms\":{:.3},\"stdout_bytes\":{},\"stdout_sha256\":\"{}\"}}",
            tools::json_escape(&target),
            opt,
            build_ms,
            stats.runs,
            warmup,
            stats.min_ms,
            stats.median_ms,
            stats.mean_ms,
            stats.p95_ms,
            stats.max_ms,
            stats.stddev_ms,
            stdout_bytes,
            stdout_hash.as_deref().unwrap_or("")
        );
    } else {
        println!(
            "bench {target}{} ({} runs, {warmup} warmup)",
            if opt { " --opt" } else { "" },
            stats.runs
        );
        println!("  build:  {build_ms:.2} ms");
        println!(
            "  run:    median {:.2} ms  mean {:.2} ms  min {:.2} ms  p95 {:.2} ms  max {:.2} ms  stddev {:.2} ms",
            stats.median_ms, stats.mean_ms, stats.min_ms, stats.p95_ms, stats.max_ms,
            stats.stddev_ms
        );
        if stats.median_ms > 0.0 {
            println!(
                "  rate:   {:.1} runs/s (by median)",
                1000.0 / stats.median_ms
            );
        }
        println!(
            "  output: {stdout_bytes} bytes, identical every run (sha256 {})",
            &stdout_hash.as_deref().unwrap_or("")
                [..16.min(stdout_hash.as_deref().unwrap_or("").len())]
        );
    }
    ExitCode::SUCCESS
}

struct TraceOptions {
    file: String,
    breakpoints: Vec<String>,
    only: Vec<String>,
    all: bool,
    json: bool,
    prog_args: Vec<String>,
}

fn parse_trace_args(cmd: &str, args: &[String]) -> Result<TraceOptions, ExitCode> {
    let mut opts = TraceOptions {
        file: String::new(),
        breakpoints: Vec::new(),
        only: Vec::new(),
        all: false,
        json: false,
        prog_args: Vec::new(),
    };
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--" => {
                opts.prog_args = args[i + 1..].to_vec();
                break;
            }
            "--break" | "--fn" => {
                let flag = args[i].clone();
                let Some(value) = args.get(i + 1) else {
                    return Err(usage_error(&format!(
                        "`{cmd} {flag}` needs a function name"
                    )));
                };
                if flag == "--break" {
                    opts.breakpoints.push(value.clone());
                } else {
                    opts.only.push(value.clone());
                }
                i += 2;
            }
            "--all" => {
                opts.all = true;
                i += 1;
            }
            "--json" => {
                opts.json = true;
                i += 1;
            }
            other if other.starts_with("--break=") => {
                opts.breakpoints.push(other["--break=".len()..].to_string());
                i += 1;
            }
            other if other.starts_with("--fn=") => {
                opts.only.push(other["--fn=".len()..].to_string());
                i += 1;
            }
            other if other.starts_with('-') => {
                return Err(usage_error(&format!("unknown flag `{other}` for `{cmd}`")));
            }
            other => {
                if !opts.file.is_empty() {
                    return Err(usage_error(&format!("`{cmd}` takes exactly one .yev file")));
                }
                opts.file = other.to_string();
                i += 1;
            }
        }
    }
    if opts.file.is_empty() {
        return Err(usage_error(&format!("`{cmd}` takes a .yev file")));
    }
    Ok(opts)
}

/// Build an instrumented binary for trace/debug/profile.
/// Returns (temp dir, binary, traced names, skipped names).
fn build_instrumented(
    opts: &TraceOptions,
    pause: bool,
) -> Result<
    (
        std::path::PathBuf,
        std::path::PathBuf,
        Vec<String>,
        Vec<String>,
    ),
    ExitCode,
> {
    let src = read_source(&opts.file)?;
    let front = frontend(&opts.file, &src).map_err(|errors| {
        print_errors(&errors);
        ExitCode::from(1)
    })?;
    let only: Option<std::collections::HashSet<String>> = if opts.only.is_empty() {
        None
    } else {
        Some(opts.only.iter().cloned().collect())
    };
    let instrumented =
        tools::instrument_program(&front.prog, pause, !opts.all, LINE_OFFSET, only.as_ref());
    if instrumented.traced.is_empty() {
        eprintln!(
            "yevc: no functions could be traced in {} (generic/async/reference-returning \
             functions and methods are not wrapped)",
            opts.file
        );
        return Err(ExitCode::from(1));
    }
    // Re-check the transformed program so lowering sees checker
    // state for the wrappers as well as the original bodies.
    let mut checker = checker::Checker::new();
    let errors = checker.check_program(&instrumented.prog);
    if !errors.is_empty() {
        eprintln!("yevc: this program cannot be traced (instrumentation does not check):");
        for mut diag in errors {
            let (file, line) = front.file_for_line(diag.span.line);
            diag.span.line = line.max(1);
            eprintln!("{}", diag.render(&file));
        }
        return Err(ExitCode::from(1));
    }
    let module = yir::lower(&instrumented.prog, &mut checker);
    if let Err(e) = module.verify() {
        eprintln!("yevc: internal error: invalid YIR: {e}");
        return Err(ExitCode::from(2));
    }
    let Some(tmp_dir) = fresh_temp_dir("trace") else {
        eprintln!("yevc: cannot create a unique temporary directory");
        return Err(ExitCode::from(2));
    };
    let bin = tmp_dir.join("trace-bin");
    let code = build(&module, &bin.to_string_lossy(), false, true);
    if code != ExitCode::SUCCESS {
        let _ = std::fs::remove_dir_all(&tmp_dir);
        return Err(code);
    }
    Ok((tmp_dir, bin, instrumented.traced, instrumented.skipped))
}

fn parse_trace_marker(line: &str) -> Option<(&str, &str, usize)> {
    let rest = line.strip_prefix(tools::TRACE_MARKER)?.trim_start();
    let mut parts = rest.split_whitespace();
    let kind = parts.next()?;
    let name = parts.next()?;
    let line_no: usize = parts.next().and_then(|v| v.parse().ok()).unwrap_or(0);
    Some((kind, name, line_no))
}

fn cmd_trace(args: &[String], summary_only: bool) -> ExitCode {
    let opts = match parse_trace_args(if summary_only { "profile" } else { "trace" }, args) {
        Ok(o) => o,
        Err(code) => return code,
    };
    let (tmp_dir, bin, traced, skipped) = match build_instrumented(&opts, false) {
        Ok(v) => v,
        Err(code) => return code,
    };
    let mut child = match std::process::Command::new(&bin)
        .args(&opts.prog_args)
        .stdin(std::process::Stdio::inherit())
        .stdout(std::process::Stdio::piped())
        .stderr(std::process::Stdio::inherit())
        .spawn()
    {
        Ok(c) => c,
        Err(e) => {
            eprintln!("yevc: cannot run instrumented program: {e}");
            let _ = std::fs::remove_dir_all(&tmp_dir);
            return ExitCode::from(2);
        }
    };
    use std::io::BufRead;
    let stdout = child.stdout.take().expect("piped stdout");
    let mut stack: Vec<(String, std::time::Instant)> = Vec::new();
    let mut calls: std::collections::HashMap<String, u64> = std::collections::HashMap::new();
    let mut total_ms: std::collections::HashMap<String, f64> = std::collections::HashMap::new();
    let mut max_depth = 0usize;
    let mut events_json: Vec<String> = Vec::new();
    let run_start = std::time::Instant::now();
    for line in std::io::BufReader::new(stdout).lines() {
        let Ok(line) = line else { break };
        match parse_trace_marker(&line) {
            Some(("enter", name, line_no)) => {
                *calls.entry(name.to_string()).or_insert(0) += 1;
                if opts.json {
                    events_json.push(format!(
                        "{{\"event\":\"enter\",\"fn\":\"{}\",\"line\":{},\"depth\":{}}}",
                        tools::json_escape(name),
                        line_no,
                        stack.len() + 1
                    ));
                } else if !summary_only {
                    println!("{}> {name} (line {line_no})", "  ".repeat(stack.len()));
                }
                stack.push((name.to_string(), std::time::Instant::now()));
                max_depth = max_depth.max(stack.len());
            }
            Some(("exit", name, _)) => {
                let elapsed = match stack.iter().rposition(|(n, _)| n == name) {
                    Some(pos) => {
                        let (_, start) = stack.remove(pos);
                        start.elapsed().as_secs_f64() * 1000.0
                    }
                    None => 0.0,
                };
                *total_ms.entry(name.to_string()).or_insert(0.0) += elapsed;
                if opts.json {
                    events_json.push(format!(
                        "{{\"event\":\"exit\",\"fn\":\"{}\",\"depth\":{},\"elapsed_ms\":{:.3}}}",
                        tools::json_escape(name),
                        stack.len() + 1,
                        elapsed
                    ));
                } else if !summary_only {
                    println!("{}< {name} ({elapsed:.2} ms)", "  ".repeat(stack.len()));
                }
            }
            _ => {
                if opts.json {
                    events_json.push(format!(
                        "{{\"event\":\"output\",\"text\":\"{}\"}}",
                        tools::json_escape(&line)
                    ));
                } else {
                    println!("{}{line}", "  ".repeat(stack.len()));
                }
            }
        }
    }
    let status = child.wait();
    let wall_ms = run_start.elapsed().as_secs_f64() * 1000.0;
    let _ = std::fs::remove_dir_all(&tmp_dir);
    let exit_ok = status.map(|s| s.success()).unwrap_or(false);
    let called = traced.iter().filter(|n| calls.contains_key(*n)).count();
    if opts.json {
        let summary: Vec<String> = traced
            .iter()
            .map(|name| {
                format!(
                    "{{\"fn\":\"{}\",\"calls\":{},\"total_ms\":{:.3}}}",
                    tools::json_escape(name),
                    calls.get(name).copied().unwrap_or(0),
                    total_ms.get(name).copied().unwrap_or(0.0)
                )
            })
            .collect();
        println!(
            "{{\"events\":[{}],\"summary\":[{}],\"traced_functions\":{},\"called_functions\":{},\
             \"skipped\":[{}],\"max_depth\":{},\"wall_ms\":{:.3},\"exit_ok\":{}}}",
            events_json.join(","),
            summary.join(","),
            traced.len(),
            called,
            skipped
                .iter()
                .map(|n| format!("\"{}\"", tools::json_escape(n)))
                .collect::<Vec<_>>()
                .join(","),
            max_depth,
            wall_ms,
            exit_ok
        );
    } else {
        println!(
            "--- {} summary: {wall_ms:.2} ms wall, max call depth {max_depth}",
            if summary_only { "profile" } else { "trace" }
        );
        let mut rows: Vec<(&String, u64, f64)> = traced
            .iter()
            .map(|name| {
                (
                    name,
                    calls.get(name).copied().unwrap_or(0),
                    total_ms.get(name).copied().unwrap_or(0.0),
                )
            })
            .collect();
        rows.sort_by(|a, b| b.2.partial_cmp(&a.2).unwrap_or(std::cmp::Ordering::Equal));
        for (name, count, ms) in rows {
            println!("  {name}: {count} calls, {ms:.2} ms inclusive");
        }
        if !traced.is_empty() {
            println!(
                "  function coverage: {called}/{} traced functions called ({:.0}%)",
                traced.len(),
                called as f64 * 100.0 / traced.len() as f64
            );
        }
        if !skipped.is_empty() {
            println!(
                "  not traced (generic/async/reference-returning): {}",
                skipped.join(", ")
            );
        }
        println!(
            "  note: times are inclusive wall time of instrumented wrappers; \
             methods are not traced"
        );
    }
    if exit_ok {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(1)
    }
}

#[derive(Clone, Copy, PartialEq)]
enum DebugMode {
    Continue,
    Step,
    /// Pause at the next entry at depth <= this depth.
    Next(usize),
    /// Pause at the very first entry (no breakpoints given).
    Initial,
}

fn cmd_debug(args: &[String]) -> ExitCode {
    let opts = match parse_trace_args("debug", args) {
        Ok(o) => o,
        Err(code) => return code,
    };
    if opts.json {
        return usage_error("`debug` does not take --json");
    }
    let (tmp_dir, bin, traced, skipped) = match build_instrumented(&opts, true) {
        Ok(v) => v,
        Err(code) => return code,
    };
    let mut breakpoints: std::collections::HashSet<String> =
        opts.breakpoints.iter().cloned().collect();
    for bp in &breakpoints {
        if !traced.contains(bp) {
            eprintln!(
                "yevc: warning: breakpoint `{bp}` is not a traced function (traced: {})",
                traced.join(", ")
            );
        }
    }
    if !skipped.is_empty() {
        eprintln!(
            "yevc: not traced (generic/async/reference-returning): {}",
            skipped.join(", ")
        );
    }
    let mut child = match std::process::Command::new(&bin)
        .args(&opts.prog_args)
        .stdin(std::process::Stdio::piped())
        .stdout(std::process::Stdio::piped())
        .stderr(std::process::Stdio::inherit())
        .spawn()
    {
        Ok(c) => c,
        Err(e) => {
            eprintln!("yevc: cannot run instrumented program: {e}");
            let _ = std::fs::remove_dir_all(&tmp_dir);
            return ExitCode::from(2);
        }
    };
    use std::io::{BufRead, Write};
    let mut child_in = child.stdin.take().expect("piped stdin");
    let child_out = child.stdout.take().expect("piped stdout");
    let stdin = std::io::stdin();
    let mut mode = if breakpoints.is_empty() {
        DebugMode::Initial
    } else {
        DebugMode::Continue
    };
    let mut stack: Vec<String> = Vec::new();
    let mut quit = false;
    println!(
        "yev-debug: {} (breakpoints: {}) — commands: continue, step, next, break <fn>, stack, list, quit",
        opts.file,
        if breakpoints.is_empty() {
            "none, pausing at first call".to_string()
        } else {
            opts.breakpoints.join(", ")
        }
    );
    println!("note: the program's stdin belongs to the debugger; input() in the program is not available");
    for line in std::io::BufReader::new(child_out).lines() {
        let Ok(line) = line else { break };
        match parse_trace_marker(&line) {
            Some(("enter", name, line_no)) => {
                let depth = stack.len() + 1;
                println!("{}> {name} (line {line_no})", "  ".repeat(stack.len()));
                stack.push(name.to_string());
                let pause = breakpoints.contains(name)
                    || mode == DebugMode::Initial
                    || mode == DebugMode::Step
                    || matches!(mode, DebugMode::Next(d) if depth <= d);
                if pause && !quit {
                    // The child is blocked in input() inside the
                    // wrapper; run the REPL until a resume command.
                    loop {
                        print!("(yev-debug) paused at {name} depth {depth}> ");
                        let _ = std::io::stdout().flush();
                        let mut command = String::new();
                        match stdin.read_line(&mut command) {
                            Ok(0) | Err(_) => {
                                // EOF: run to completion.
                                mode = DebugMode::Continue;
                                breakpoints.clear();
                                break;
                            }
                            Ok(_) => {}
                        }
                        let parts: Vec<&str> = command.split_whitespace().collect();
                        match parts.first().copied() {
                            Some("c" | "continue") => {
                                mode = DebugMode::Continue;
                                break;
                            }
                            Some("s" | "step") => {
                                mode = DebugMode::Step;
                                break;
                            }
                            Some("n" | "next") => {
                                mode = DebugMode::Next(depth);
                                break;
                            }
                            Some("b" | "break") => match parts.get(1) {
                                Some(fn_name) => {
                                    breakpoints.insert(fn_name.to_string());
                                    println!("breakpoint set at {fn_name}");
                                }
                                None => println!("usage: break <fn>"),
                            },
                            Some("stack" | "bt") => {
                                for (i, frame) in stack.iter().enumerate() {
                                    println!("  #{i} {frame}");
                                }
                            }
                            Some("list" | "breakpoints") => {
                                let mut list: Vec<&String> = breakpoints.iter().collect();
                                list.sort();
                                println!(
                                    "breakpoints: {}",
                                    list.iter()
                                        .map(|s| s.as_str())
                                        .collect::<Vec<_>>()
                                        .join(", ")
                                );
                                println!("traced functions: {}", traced.join(", "));
                            }
                            Some("q" | "quit") => {
                                quit = true;
                                mode = DebugMode::Continue;
                                breakpoints.clear();
                                let _ = child.kill();
                                break;
                            }
                            Some("help" | "h" | "?") => {
                                println!(
                                    "continue (c), step (s) into next call, next (n) over calls, \
                                     break <fn> (b), stack (bt), list, quit (q)"
                                );
                            }
                            Some(other) => println!("unknown command `{other}` (help for list)"),
                            None => {}
                        }
                    }
                }
                if child_in.write_all(b"go\n").is_err() {
                    break;
                }
                let _ = child_in.flush();
            }
            Some(("exit", name, _)) => {
                if let Some(pos) = stack.iter().rposition(|n| n == name) {
                    stack.remove(pos);
                }
                println!("{}< {name}", "  ".repeat(stack.len()));
            }
            _ => println!("{}{line}", "  ".repeat(stack.len())),
        }
        if quit {
            break;
        }
    }
    drop(child_in);
    let status = child.wait();
    let _ = std::fs::remove_dir_all(&tmp_dir);
    if quit {
        println!("yev-debug: quit");
        return ExitCode::SUCCESS;
    }
    match status {
        Ok(s) if s.success() => {
            println!("yev-debug: program exited ok");
            ExitCode::SUCCESS
        }
        Ok(s) => {
            println!("yev-debug: program exited with {s}");
            ExitCode::from(1)
        }
        Err(e) => {
            eprintln!("yevc: cannot wait for program: {e}");
            ExitCode::from(2)
        }
    }
}
