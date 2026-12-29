use crate::ast::*;
use crate::diag::{Diagnostic, Span};
use crate::lexer::{lex, InterpPart, Tok, Token};

/// One overload candidate for named/default/variadic call
/// resolution: parameters as (name, default, type head),
/// and whether the last parameter is variadic (its type
/// head is then the element type).
pub type CallSig = (Vec<(String, Option<Expr>, String)>, bool);

/// Head name of a written type (`&List<Int>` -> `List`,
/// `String` -> `String`), for literal-argument matching.
fn type_head(ty: &TypeExpr) -> String {
    match ty {
        TypeExpr::Named(name, _) => name.clone(),
        TypeExpr::Generic(name, _, _) => name.clone(),
        TypeExpr::List(_, _) => "List".to_string(),
        TypeExpr::Option(_, _) => "Option".to_string(),
        TypeExpr::Result(_, _, _) => "Result".to_string(),
        TypeExpr::Tuple(_, _) => "Tuple".to_string(),
        TypeExpr::Fn(_, _, _) => "Fn".to_string(),
        TypeExpr::Ref(_, inner, _) => type_head(inner),
    }
}

pub struct Parser {
    toks: Vec<Token>,
    pos: usize,
    /// Span of a `>>` token `expect_gt` split without
    /// consuming (the inner `>` of nested generics), so
    /// `parse_type` can record it as the inner type's end
    /// (closure21 stage 9). Cleared when consumed there.
    split_gt_span: Option<Span>,
    no_struct_lit: bool,
    depth: usize,
    /// `macro name(params) => expr;` definitions seen in this file.
    /// Macros are expanded in `parse_program` before checking and
    /// never become items. Closure16-e: a macro is also exported
    /// through imports (plain/re-export under its own name, a
    /// names import under the chosen name, an alias import as
    /// `alias::name!(...)`); the loader seeds those into
    /// `seeded_macros` before parsing the importing file.
    macros: Vec<MacroDecl>,
    seeded_macros: Vec<MacroDecl>,
    /// Every macro defined here, kept after expansion
    /// consumes `macros` (loader harvest).
    macro_defs: Vec<MacroDecl>,
    /// Free functions defined in this file: name -> every
    /// overload candidate's parameters (name, default, type
    /// head) plus its variadic flag, for named/default/
    /// variadic argument resolution. Overloaded calls pick
    /// the candidate whose shape (named parameters, arity,
    /// defaults, variadic tail) and literal argument types
    /// match; identical shapes are left for the checker to
    /// pick by type.
    fn_sigs: std::collections::HashMap<String, Vec<CallSig>>,
    /// Method candidates by name (excluding `self`), across
    /// every owner in this file: the receiver type is not
    /// known at parse time, so shape/literal matching picks
    /// the candidate, exactly as for free functions.
    method_sigs: std::collections::HashMap<String, Vec<CallSig>>,
    /// Hoisted local functions (`fn` inside a block),
    /// mangled to `$local$<frame>$name` and appended as
    /// items (closure56-a). Every block gets a frame
    /// recording the local functions declared directly in
    /// it (original name -> mangled name; overloads in one
    /// block share the mangled name so the checker resolves
    /// them by parameter types, exactly like top-level
    /// overloads). Frames are kept after their block closes
    /// so a local function's body can be renamed once the
    /// whole file is parsed, when every sibling and
    /// enclosing local is known (hoisting: mutual recursion
    /// and forward references work).
    local_fns: Vec<Item>,
    local_frames: Vec<Vec<(String, String)>>,
    local_frame_stack: Vec<usize>,
    /// Deferred body renames: (index into `local_fns`,
    /// enclosing frame chain innermost-last, parameter
    /// names that shadow locals of the same name).
    local_fn_renames: Vec<(usize, Vec<usize>, Vec<String>)>,
    /// Positive while parsing a `generator fn` body (reset inside a
    /// closure body, where `yield` is not allowed).
    in_generator: usize,
    /// True while parsing an `actor` body, where `async`/
    /// `generator` methods are rejected with an
    /// actor-specific diagnostic (the handler runs on the actor
    /// thread; see `parse_actor`). Contract clauses on
    /// handlers are supported (closure batch 12).
    in_actor: bool,
    /// Nesting depth of pattern `let`s whose continuation (the
    /// rest of the block) is still being parsed. Each one nests
    /// a `match` around everything that follows, so this is
    /// capped well below the general depth limit to keep the
    /// checker/lowering/drop recursion on the nested AST safe.
    let_pattern_depth: usize,
    /// Set when a metaprogramming form is expanded away; see
    /// `Program::meta_expanded`.
    meta_expanded: bool,
    /// Source-preserving mode for the formatter: desugarings
    /// that erase the written form (annotations/`@derive`,
    /// macros, reflection, named/default arguments, contracts,
    /// loop/class invariants, actors, generators, plain
    /// classes) are skipped and the written form is recorded
    /// in the AST instead. `parse_program` first runs a normal
    /// parse of the same tokens for validation, so a
    /// source-preserving parse rejects exactly what a normal
    /// parse rejects. Checking/codegen never see this AST.
    preserve_source: bool,
    /// Closure28-c: formatter validation only. The
    /// file imports something that does not resolve
    /// on disk, so an unknown macro / reflection
    /// type may come from that import: formatting
    /// preserves it as written instead of refusing.
    /// Compilation never sets this.
    tolerate_unknown_meta: bool,
    /// Identity of this source file for `sealed` classes: one
    /// id per parser (imports are parsed by their own parsers).
    file_id: u64,
    /// Display name of this source file, baked into contract
    /// violation messages so a panic names file:line:col.
    /// Empty when the caller does not know it (unit tests, LSP
    /// snippets); the message then carries line:col only.
    source_name: String,
    /// Effective (inheritance-merged) method contracts declared
    /// earlier in this file, keyed by class/trait name then
    /// method name. Contract inheritance is resolved here, at
    /// parse time, by inlining the ancestor clauses into the
    /// override wrapper (precondition weakened with `||`,
    /// postcondition strengthened by conjunction, Eiffel-style).
    /// The loader pre-parses imported files (and this file
    /// itself, closure11) and seeds the registry via
    /// `ContractSeed`, so an ancestor declared later in
    /// this file or in an imported file is present.
    contract_registry:
        std::collections::HashMap<String, std::collections::HashMap<String, MethodContract>>,
    /// Classes declared earlier in this file that carry at
    /// least one `invariant` clause, so a subclass check can
    /// chain to the parent check. Same same-file limit as
    /// `contract_registry`.
    classes_with_invariant: std::collections::HashSet<String>,
    /// Set by `parse_class`/`parse_impl` around a method parse:
    /// the ancestor/trait whose contract this method inherits
    /// (`override` methods and trait implementations only).
    pending_contract_parent: Option<String>,
    /// Set by `parse_class` around a method parse when the
    /// `lazy` member modifier was consumed before
    /// `generator fn`. A class lazy method keeps its
    /// historical eager-body form (a class `self` is a
    /// reference type and cannot cross to a producer
    /// thread); with contract clauses its `ensures` is
    /// still checked per yielded element in that body.
    pending_lazy_method: bool,
    /// Parent class of each class declared earlier in this
    /// file, so an `override` method in a later inherent
    /// `impl` block can find the contract it inherits.
    class_parents: std::collections::HashMap<String, String>,
    /// Reflection types seeded from imports (closure
    /// batch 19; see `ContractSeed`), plus this file's
    /// own, captured by `expand_program` for the loader
    /// harvest.
    seeded_reflection_structs: std::collections::HashMap<String, Vec<String>>,
    seeded_reflection_enums: std::collections::HashMap<String, Vec<String>>,
    seeded_reflection_class_fields: std::collections::HashMap<String, Vec<String>>,
    /// Closure23r2: type-parameter counts of reflection
    /// types, so a generic instantiation in a reflection
    /// form (`field_count!(Box<Int>)`) is arity-checked.
    seeded_reflection_arities: std::collections::HashMap<String, usize>,
    own_reflection_arities: std::collections::HashMap<String, usize>,
    /// Closure23r2: hyphenated names-import renames
    /// declared in this file (`{ foo as my-foo }`),
    /// pre-scanned from the token stream so a usage
    /// written without spaces (`my-foo()`) is one name,
    /// not a subtraction. A cfg-gated-off import does
    /// not contribute its renames.
    hyphenated_renames: Vec<String>,
    /// Import qualifiers declared in this file (plain,
    /// re-export and alias forms, raw and sanitized),
    /// pre-scanned so named-argument resolution does
    /// not mistake `qualifier::fn(...)` for an
    /// associated-function call `Type::method(...)`.
    import_qualifiers: Vec<String>,
    own_reflection_structs: std::collections::HashMap<String, Vec<String>>,
    own_reflection_enums: std::collections::HashMap<String, Vec<String>>,
    own_reflection_class_fields: std::collections::HashMap<String, Vec<String>>,
    /// Closure22: contract state that came from the
    /// loader seed (not declared in this file), so
    /// `own_contract_seed` can hand the loader only
    /// this file's own declarations. A declaration in
    /// this file removes its key again.
    seeded_contract_keys: std::collections::HashSet<(String, String)>,
    seeded_invariant_classes: std::collections::HashSet<String>,
    seeded_class_parents: std::collections::HashSet<String>,
}

/// One method's effective contract clauses as written (before
/// `old(...)` extraction), with the declaring parameter names
/// so an override with renamed parameters can substitute.
/// Contract state harvested from other files (closure10
/// stage 7): the loader pre-parses imported files and
/// seeds each file's parser with what they declared, so
/// contract inheritance and class-invariant chaining work
/// across files, not only within one. Closure11: rich
/// (alias/names) imports are harvested with the seed
/// renamed the same way the loader renames declarations
/// (`ContractSeed::renamed`), cfg-gated imports harvest
/// only when the cfg matches, and each file is also
/// pre-parsed itself so a later-declared ancestor in the
/// same file is inherited.
#[derive(Clone, Default)]
pub struct ContractSeed {
    registry: std::collections::HashMap<String, std::collections::HashMap<String, MethodContract>>,
    classes_with_invariant: std::collections::HashSet<String>,
    class_parents: std::collections::HashMap<String, String>,
    /// Compile-time reflection types harvested from other
    /// files (closure batch 19): struct/class field lists
    /// (classes flattened root-to-leaf), enum variants,
    /// and each class's own fields for flattening a local
    /// subclass of an imported parent.
    reflection_structs: std::collections::HashMap<String, Vec<String>>,
    reflection_enums: std::collections::HashMap<String, Vec<String>>,
    reflection_class_fields: std::collections::HashMap<String, Vec<String>>,
    /// Closure23r2: type-parameter count per reflection
    /// type name (struct/enum/class), for arity-checking
    /// `field_count!(Box<Int>)` and friends.
    reflection_arities: std::collections::HashMap<String, usize>,
}

impl ContractSeed {
    pub fn merge(&mut self, other: ContractSeed) {
        for (owner, methods) in other.registry {
            let entry = self.registry.entry(owner).or_default();
            for (name, contract) in methods {
                entry.insert(name, contract);
            }
        }
        self.classes_with_invariant
            .extend(other.classes_with_invariant);
        for (name, parent) in other.class_parents {
            self.class_parents.insert(name, parent);
        }
        for (name, fields) in other.reflection_structs {
            self.reflection_structs.entry(name).or_insert(fields);
        }
        for (name, variants) in other.reflection_enums {
            self.reflection_enums.entry(name).or_insert(variants);
        }
        for (name, fields) in other.reflection_class_fields {
            self.reflection_class_fields.entry(name).or_insert(fields);
        }
        for (name, arity) in other.reflection_arities {
            self.reflection_arities.entry(name).or_insert(arity);
        }
    }

    /// Closure22: merge keeping the entries already
    /// present (first provider wins). The loader
    /// builds one file's seed in import order: the
    /// first plain import providing a contract owner
    /// binds the plain owner name in that file, and a
    /// later version's plain view must not overwrite
    /// it (its mangled/qualified views use distinct
    /// owner names and still merge).
    pub fn merge_first(&mut self, other: ContractSeed) {
        for (owner, methods) in other.registry {
            let entry = self.registry.entry(owner).or_default();
            for (name, contract) in methods {
                entry.entry(name).or_insert(contract);
            }
        }
        self.classes_with_invariant
            .extend(other.classes_with_invariant);
        for (name, parent) in other.class_parents {
            self.class_parents.entry(name).or_insert(parent);
        }
        for (name, fields) in other.reflection_structs {
            self.reflection_structs.entry(name).or_insert(fields);
        }
        for (name, variants) in other.reflection_enums {
            self.reflection_enums.entry(name).or_insert(variants);
        }
        for (name, fields) in other.reflection_class_fields {
            self.reflection_class_fields.entry(name).or_insert(fields);
        }
        for (name, arity) in other.reflection_arities {
            self.reflection_arities.entry(name).or_insert(arity);
        }
    }

    /// This seed with declaration names renamed through
    /// `map` (closure11: rich alias/names imports). Owner
    /// keys, invariant classes and parent links rename
    /// when present in the map; clause expressions rename
    /// free names through it, never parameter names. When
    /// `drop_unmapped_free` is set (names imports, where
    /// unlisted declarations get loader-generated names
    /// the harvester cannot predict), a contract whose
    /// clauses mention a lowercase free name that is
    /// neither a parameter, `self`/`result`/`old`, nor in
    /// the map is dropped instead of seeded with a clause
    /// that would reference a name that does not exist.
    /// Every class/trait name this seed knows contracts,
    /// invariants or parents for.
    pub fn owner_names(&self) -> Vec<String> {
        let mut names: Vec<String> = self.registry.keys().cloned().collect();
        for name in &self.classes_with_invariant {
            if !names.contains(name) {
                names.push(name.clone());
            }
        }
        for (name, parent) in &self.class_parents {
            if !names.contains(name) {
                names.push(name.clone());
            }
            if !names.contains(parent) {
                names.push(parent.clone());
            }
        }
        for name in self
            .reflection_structs
            .keys()
            .chain(self.reflection_enums.keys())
            .chain(self.reflection_class_fields.keys())
        {
            if !names.contains(name) {
                names.push(name.clone());
            }
        }
        names
    }

    /// Closure24: rewrite every contract clause
    /// expression in place (the loader scopes plain
    /// and qualified references in a file's own seed
    /// to that file's visible providers, so an
    /// inherited clause binds the defining file's
    /// declarations wherever it is inlined).
    pub fn rewrite_clauses(&mut self, f: &mut dyn FnMut(&mut Expr, &[String])) {
        for methods in self.registry.values_mut() {
            for contract in methods.values_mut() {
                for clause in contract
                    .requires
                    .iter_mut()
                    .chain(contract.ensures.iter_mut())
                {
                    f(clause, &contract.param_names);
                }
            }
        }
    }

    pub fn renamed(
        &self,
        map: &std::collections::HashMap<String, String>,
        drop_unmapped_free: bool,
    ) -> ContractSeed {
        let rename_key = |name: &String| map.get(name).cloned().unwrap_or_else(|| name.clone());
        let mut registry = std::collections::HashMap::new();
        for (owner, methods) in &self.registry {
            let mut renamed_methods = std::collections::HashMap::new();
            for (name, contract) in methods {
                if drop_unmapped_free
                    && contract
                        .requires
                        .iter()
                        .chain(contract.ensures.iter())
                        .any(|clause| clause_has_unmapped_free(clause, &contract.param_names, map))
                {
                    continue;
                }
                let expr_map: std::collections::HashMap<String, Expr> = map
                    .iter()
                    .filter(|(k, _)| !contract.param_names.contains(k))
                    .map(|(k, v)| {
                        (
                            k.clone(),
                            Expr {
                                kind: ExprKind::Name(v.clone()),
                                span: Span::new(1, 1),
                            },
                        )
                    })
                    .collect();
                let mut renamed_contract = contract.clone();
                for clause in renamed_contract
                    .requires
                    .iter_mut()
                    .chain(renamed_contract.ensures.iter_mut())
                {
                    rename_names(clause, &expr_map);
                }
                renamed_methods.insert(name.clone(), renamed_contract);
            }
            if !renamed_methods.is_empty() {
                registry.insert(rename_key(owner), renamed_methods);
            }
        }
        ContractSeed {
            registry,
            classes_with_invariant: self
                .classes_with_invariant
                .iter()
                .map(&rename_key)
                .collect(),
            class_parents: self
                .class_parents
                .iter()
                .map(|(name, parent)| (rename_key(name), rename_key(parent)))
                .collect(),
            reflection_structs: self
                .reflection_structs
                .iter()
                .map(|(name, fields)| (rename_key(name), fields.clone()))
                .collect(),
            reflection_enums: self
                .reflection_enums
                .iter()
                .map(|(name, variants)| (rename_key(name), variants.clone()))
                .collect(),
            reflection_class_fields: self
                .reflection_class_fields
                .iter()
                .map(|(name, fields)| (rename_key(name), fields.clone()))
                .collect(),
            reflection_arities: self
                .reflection_arities
                .iter()
                .map(|(name, arity)| (rename_key(name), *arity))
                .collect(),
        }
    }

    /// Closure22: this seed with only the owner keys
    /// (registry owners, invariant classes, parent
    /// links, reflection type names) renamed through
    /// `map`; clause expressions keep referencing the
    /// final declaration names. The loader seeds
    /// plain and qualified owner views of a mangled
    /// copy (`CoreBase` and `core2$CoreBase` for a
    /// parent declared as `core2$CoreBase`) so a
    /// subclass written either way inherits the
    /// contract, while the inlined clauses still call
    /// the mangled copy's declarations.
    pub fn renamed_owners(&self, map: &std::collections::HashMap<String, String>) -> ContractSeed {
        let rename_key = |name: &String| map.get(name).cloned().unwrap_or_else(|| name.clone());
        ContractSeed {
            registry: self
                .registry
                .iter()
                .map(|(owner, methods)| (rename_key(owner), methods.clone()))
                .collect(),
            classes_with_invariant: self
                .classes_with_invariant
                .iter()
                .map(&rename_key)
                .collect(),
            class_parents: self
                .class_parents
                .iter()
                .map(|(name, parent)| (rename_key(name), rename_key(parent)))
                .collect(),
            reflection_structs: self
                .reflection_structs
                .iter()
                .map(|(name, fields)| (rename_key(name), fields.clone()))
                .collect(),
            reflection_enums: self
                .reflection_enums
                .iter()
                .map(|(name, variants)| (rename_key(name), variants.clone()))
                .collect(),
            reflection_class_fields: self
                .reflection_class_fields
                .iter()
                .map(|(name, fields)| (rename_key(name), fields.clone()))
                .collect(),
            reflection_arities: self
                .reflection_arities
                .iter()
                .map(|(name, arity)| (rename_key(name), *arity))
                .collect(),
        }
    }
}

#[derive(Clone)]
struct MethodContract {
    param_names: Vec<String>,
    requires: Vec<Expr>,
    ensures: Vec<Expr>,
}

/// Contract checking level for this build (Eiffel assertion
/// levels, cumulative): `off` < `pre` (requires) < `ensure`
/// (+ ensures/old) < `invariant` (+ class/loop invariants) <
/// `all` (+ loop variants). The default is `all`, preserving
/// the historical always-check behavior. Set once per process
/// by the CLI (`--contracts=<level>` / `YEV_CONTRACTS`); a
/// disabled clause is still parsed and type-checked (it is
/// emitted under `if false && ...`) but never evaluated.
pub const CONTRACT_OFF: u8 = 0;
pub const CONTRACT_PRE: u8 = 1;
pub const CONTRACT_ENSURE: u8 = 2;
pub const CONTRACT_INVARIANT: u8 = 3;
pub const CONTRACT_ALL: u8 = 4;
static CONTRACT_LEVEL: std::sync::atomic::AtomicU8 = std::sync::atomic::AtomicU8::new(CONTRACT_ALL);

pub fn set_contract_level(level: u8) {
    CONTRACT_LEVEL.store(level, std::sync::atomic::Ordering::Relaxed);
}
pub fn contract_level() -> u8 {
    CONTRACT_LEVEL.load(std::sync::atomic::Ordering::Relaxed)
}
pub fn parse_contract_level(s: &str) -> Option<u8> {
    match s {
        "off" | "none" | "no" => Some(CONTRACT_OFF),
        "pre" | "require" | "requires" => Some(CONTRACT_PRE),
        "ensure" | "ensures" | "post" => Some(CONTRACT_ENSURE),
        "invariant" | "invariants" => Some(CONTRACT_INVARIANT),
        "all" => Some(CONTRACT_ALL),
        _ => None,
    }
}

/// Process-wide source-file counter for `sealed` checking.
static NEXT_FILE_ID: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(1);

/// A macro definition: `macro name(a, b) => template;`. The
/// template is an expression (a block template works as a
/// statement). Invocation is `name!(args)`; expansion substitutes
/// argument expressions for parameter names, renaming every
/// template-bound name so it cannot capture call-site names.
#[derive(Clone, Debug)]
pub struct MacroDecl {
    pub name: String,
    pub params: Vec<String>,
    /// Last parameter written `rest...` (closure16-e): the
    /// invocation may pass any number of extra arguments and
    /// `rest` substitutes as a list literal of them, so
    /// `f(...rest)` spreads them into a variadic call.
    pub variadic: bool,
    pub body: Expr,
    pub span: Span,
    /// Defining file for an imported macro (loader-seeded);
    /// empty for a macro defined in the file being parsed.
    /// Diamond imports of one definition dedupe by origin.
    pub origin: String,
    /// Closure24: sibling macros this macro's body
    /// invokes, under hidden names
    /// (`$scope$<hash>$<name>`), reachable closure
    /// only. The loader seeds them alongside this
    /// macro wherever it is seeded, so a macro
    /// imported by name alone still expands its
    /// sibling invocations in its defining scope,
    /// without the importer importing the siblings.
    pub hidden_siblings: Vec<MacroDecl>,
}

// LetChainSeg lives in ast.rs (formatter preserves chains
// as written; a normal parse desugars them to nested
// match/if, later segments seeing earlier bindings).

/// Compile-time reflection forms invoked like macros:
/// `field_names!(T)`, `field_count!(T)`, `has_field!(T, "f")`,
/// `variant_names!(E)`, `variant_count!(E)`, `type_name!(T)`.
const REFLECTION_FORMS: &[&str] = &[
    "field_names",
    "field_count",
    "has_field",
    "variant_names",
    "variant_count",
    "type_name",
];

/// Hard nesting limit: deeply nested input must produce a diagnostic,
/// never a stack-overflow abort in the parser/checker/lowering/drop.
const MAX_DEPTH: usize = 256;
/// Limit for one left-associative operator chain (AST depth = chain).
const MAX_CHAIN: usize = 512;

type PResult<T> = Result<T, Diagnostic>;

/// The minimum value literal for a signed suffix, folded from
/// `-128i8` / `-9223372036854775808` (see `Tok::IntMag`).
fn min_literal_kind(sfx: NumSuffix) -> ExprKind {
    match sfx {
        NumSuffix::I8 => ExprKind::Num(NumValue::Int8(i8::MIN)),
        NumSuffix::I16 => ExprKind::Num(NumValue::Int16(i16::MIN)),
        NumSuffix::I32 => ExprKind::Num(NumValue::Int32(i32::MIN)),
        _ => ExprKind::Int(i64::MIN),
    }
}

/// Record a construct's end position on its span.
fn set_item_end(item: &mut Item, end: Span) {
    let span = match item {
        Item::Import(_, span, _, _) => span,
        Item::Fn(f) => &mut f.span,
        Item::Struct(d) => &mut d.span,
        Item::Enum(d) => &mut d.span,
        Item::Const(d) => &mut d.span,
        Item::Impl(d) => &mut d.span,
        Item::Trait(d) => &mut d.span,
        Item::TypeAlias(d) => &mut d.span,
        Item::Class(d) => &mut d.span,
        Item::Macro(d) => &mut d.span,
        Item::Actor(d) => &mut d.span,
    };
    *span = span.with_end(end);
}

fn set_stmt_end(stmt: &mut Stmt, end: Span) {
    let span = match stmt {
        Stmt::Let { span, .. }
        | Stmt::Assign { span, .. }
        | Stmt::Return(_, span)
        | Stmt::Break(_, span)
        | Stmt::Continue(_, span)
        | Stmt::If { span, .. }
        | Stmt::While { span, .. }
        | Stmt::For { span, .. }
        | Stmt::ForEach { span, .. }
        | Stmt::LetTuple { span, .. } => span,
        Stmt::Expr(e) => &mut e.span,
        Stmt::GuardLet { span, .. }
        | Stmt::IfLet { span, .. }
        | Stmt::WhileLet { span, .. }
        | Stmt::LetPattern { span, .. } => span,
        Stmt::LocalFn(decl) => &mut decl.span,
    };
    *span = span.with_end(end);
}

/// Sanitized form of an import qualifier, matching the
/// loader's `sanitize_ident` (`core-lib` -> `core_lib`).
fn sanitize_qualifier(name: &str) -> String {
    let mut out: String = name
        .chars()
        .map(|c| {
            if c.is_ascii_alphanumeric() || c == '_' {
                c
            } else {
                '_'
            }
        })
        .collect();
    if out.is_empty() {
        out = "import".to_string();
    }
    if out.chars().next().is_some_and(|c| c.is_ascii_digit()) {
        out = format!("_{out}");
    }
    out
}

/// Whether an import cfg condition matches this build
/// (the loader's `cfg_matches`, replicated for the
/// token pre-scan below).
fn import_cfg_matches(cfg: &str) -> bool {
    let (neg, name) = match cfg.strip_prefix('!') {
        Some(n) => (true, n),
        None => (false, cfg),
    };
    let yes = match name {
        "linux" => cfg!(target_os = "linux"),
        "macos" => cfg!(target_os = "macos"),
        "windows" => cfg!(target_os = "windows"),
        "android" => cfg!(target_os = "android"),
        "ios" => cfg!(target_os = "ios"),
        "unix" => cfg!(unix),
        "debug" => cfg!(debug_assertions),
        "release" => !cfg!(debug_assertions),
        _ => false,
    };
    yes != neg
}

/// Closure23r2: pre-scan this file's import statements
/// for (a) hyphenated names-import renames
/// (`{ foo as my-foo }`), so usages written without
/// spaces parse as one name, and (b) every import
/// qualifier (plain/re-export/alias, raw and
/// sanitized), so `qualifier::fn(...)` is not mistaken
/// for an associated-function call during
/// named-argument resolution. A cfg-gated-off import
/// contributes neither (its rename is not in scope,
/// so `my-foo` stays a subtraction there).
fn scan_import_names(toks: &[Token]) -> (Vec<String>, Vec<String>) {
    let ident_at = |i: usize| -> Option<String> {
        match toks.get(i).map(|t| &t.tok) {
            Some(Tok::Ident(name)) => Some(name.clone()),
            _ => None,
        }
    };
    // An identifier with optional `-segment` continuations
    // (a hyphenated alias/rename as written in the import
    // statement, where spaces are allowed as for aliases).
    let hyphenated_at = |mut i: usize| -> Option<(String, usize)> {
        let mut name = ident_at(i)?;
        i += 1;
        while toks.get(i).is_some_and(|t| t.tok == Tok::Minus) && ident_at(i + 1).is_some() {
            name.push('-');
            name.push_str(&ident_at(i + 1).unwrap_or_default());
            i += 2;
        }
        Some((name, i))
    };
    let mut renames: Vec<String> = Vec::new();
    let mut qualifiers: Vec<String> = Vec::new();
    let mut i = 0;
    while i < toks.len() {
        if !matches!(toks[i].tok, Tok::Import) {
            i += 1;
            continue;
        }
        let Some(Tok::Str(path)) = toks.get(i + 1).map(|t| &t.tok).cloned() else {
            i += 1;
            continue;
        };
        let mut j = i + 2;
        let mut found_renames: Vec<String> = Vec::new();
        let mut found_qualifiers: Vec<String> = Vec::new();
        if ident_at(j).as_deref() == Some("as") {
            if let Some((alias, next)) = hyphenated_at(j + 1) {
                found_qualifiers.push(sanitize_qualifier(&alias));
                found_qualifiers.push(alias);
                j = next;
            }
        } else if toks.get(j).is_some_and(|t| t.tok == Tok::LBrace) {
            j += 1;
            while let Some((_, next)) = hyphenated_at(j) {
                j = next;
                if ident_at(j).as_deref() == Some("as") {
                    if let Some((alias, next)) = hyphenated_at(j + 1) {
                        if alias.contains('-') {
                            found_renames.push(alias);
                        }
                        j = next;
                    } else {
                        j += 1;
                    }
                }
                if toks.get(j).is_some_and(|t| t.tok == Tok::Comma) {
                    j += 1;
                    continue;
                }
                break;
            }
            if toks.get(j).is_some_and(|t| t.tok == Tok::RBrace) {
                j += 1;
            }
        } else {
            // Plain / re-export: the qualifier is the
            // package name, the parent directory, or the
            // file stem, exactly as the loader derives it.
            let raw = if let Some(pkg) = path.strip_prefix("pkg:") {
                pkg.to_string()
            } else {
                let rel = std::path::Path::new(&path);
                rel.parent()
                    .and_then(|parent| parent.file_name())
                    .map(|name| name.to_string_lossy().into_owned())
                    .filter(|name| sanitize_qualifier(name) != "_" && !name.is_empty())
                    .unwrap_or_else(|| {
                        rel.file_stem()
                            .map(|stem| stem.to_string_lossy().into_owned())
                            .unwrap_or_else(|| "import".to_string())
                    })
            };
            found_qualifiers.push(sanitize_qualifier(&raw));
            found_qualifiers.push(raw);
        }
        let mut cfg: Option<String> = None;
        if toks.get(j).is_some_and(|t| t.tok == Tok::If) {
            j += 1;
            let neg = toks.get(j).is_some_and(|t| t.tok == Tok::Bang);
            if neg {
                j += 1;
            }
            if let Some(name) = ident_at(j) {
                cfg = Some(if neg { format!("!{name}") } else { name });
                j += 1;
            }
        }
        if cfg.as_deref().is_none_or(import_cfg_matches) {
            for name in found_renames {
                if !renames.contains(&name) {
                    renames.push(name);
                }
            }
            for name in found_qualifiers {
                if !qualifiers.contains(&name) {
                    qualifiers.push(name);
                }
            }
        }
        i = j.max(i + 1);
    }
    (renames, qualifiers)
}

impl Parser {
    pub fn new(toks: Vec<Token>) -> Self {
        let (hyphenated_renames, import_qualifiers) = scan_import_names(&toks);
        Self {
            toks,
            pos: 0,
            split_gt_span: None,
            no_struct_lit: false,
            depth: 0,
            macros: Vec::new(),
            seeded_macros: Vec::new(),
            macro_defs: Vec::new(),
            fn_sigs: std::collections::HashMap::new(),
            method_sigs: std::collections::HashMap::new(),
            local_fns: Vec::new(),
            local_frames: Vec::new(),
            local_frame_stack: Vec::new(),
            local_fn_renames: Vec::new(),
            in_generator: 0,
            in_actor: false,
            let_pattern_depth: 0,
            meta_expanded: false,
            preserve_source: false,
            tolerate_unknown_meta: false,
            file_id: NEXT_FILE_ID.fetch_add(1, std::sync::atomic::Ordering::Relaxed),
            source_name: String::new(),
            contract_registry: std::collections::HashMap::new(),
            classes_with_invariant: std::collections::HashSet::new(),
            pending_contract_parent: None,
            pending_lazy_method: false,
            class_parents: std::collections::HashMap::new(),
            seeded_reflection_structs: std::collections::HashMap::new(),
            seeded_reflection_enums: std::collections::HashMap::new(),
            seeded_reflection_class_fields: std::collections::HashMap::new(),
            seeded_reflection_arities: std::collections::HashMap::new(),
            own_reflection_arities: std::collections::HashMap::new(),
            hyphenated_renames,
            import_qualifiers,
            own_reflection_structs: std::collections::HashMap::new(),
            own_reflection_enums: std::collections::HashMap::new(),
            own_reflection_class_fields: std::collections::HashMap::new(),
            seeded_contract_keys: std::collections::HashSet::new(),
            seeded_invariant_classes: std::collections::HashSet::new(),
            seeded_class_parents: std::collections::HashSet::new(),
        }
    }

    /// Parse in source-preserving mode (formatter only; see
    /// the `preserve_source` field).
    pub fn for_formatting(mut self) -> Self {
        self.preserve_source = true;
        self
    }

    /// Closure28-c: see `tolerate_unknown_meta`.
    pub fn tolerate_unknown_meta(&mut self) {
        self.tolerate_unknown_meta = true;
    }

    /// Seed macros exported by this file's imports (loader).
    pub fn seed_macros(&mut self, macros: Vec<MacroDecl>) {
        self.seeded_macros = macros;
    }

    /// Macros defined in this file (loader harvest for
    /// importers; valid after `parse_program`).
    pub fn defined_macros(&self) -> Vec<MacroDecl> {
        self.macro_defs.clone()
    }

    pub fn set_source_name(&mut self, name: &str) {
        self.source_name = name.to_string();
    }

    /// Seed contract inheritance from declarations harvested
    /// in other files (see `ContractSeed`). Declarations in
    /// this file overwrite seeded ones of the same name as
    /// they are parsed, matching same-file order.
    pub fn seed_contracts(&mut self, seed: &ContractSeed) {
        for (owner, methods) in &seed.registry {
            let entry = self.contract_registry.entry(owner.clone()).or_default();
            for (name, contract) in methods {
                if !entry.contains_key(name) {
                    self.seeded_contract_keys
                        .insert((owner.clone(), name.clone()));
                }
                entry
                    .entry(name.clone())
                    .or_insert_with(|| contract.clone());
            }
        }
        for name in &seed.classes_with_invariant {
            if self.classes_with_invariant.insert(name.clone()) {
                self.seeded_invariant_classes.insert(name.clone());
            }
        }
        for (name, parent) in &seed.class_parents {
            if !self.class_parents.contains_key(name) {
                self.seeded_class_parents.insert(name.clone());
            }
            self.class_parents
                .entry(name.clone())
                .or_insert_with(|| parent.clone());
        }
        for (name, fields) in &seed.reflection_structs {
            self.seeded_reflection_structs
                .entry(name.clone())
                .or_insert_with(|| fields.clone());
        }
        for (name, variants) in &seed.reflection_enums {
            self.seeded_reflection_enums
                .entry(name.clone())
                .or_insert_with(|| variants.clone());
        }
        for (name, fields) in &seed.reflection_class_fields {
            self.seeded_reflection_class_fields
                .entry(name.clone())
                .or_insert_with(|| fields.clone());
        }
        for (name, arity) in &seed.reflection_arities {
            self.seeded_reflection_arities
                .entry(name.clone())
                .or_insert(*arity);
        }
    }

    /// The contract state this parse accumulated (seeded plus
    /// declared here), for the loader to pass to importers.
    pub fn contract_seed(&self) -> ContractSeed {
        let mut reflection_structs = self.seeded_reflection_structs.clone();
        for (name, fields) in &self.own_reflection_structs {
            reflection_structs.insert(name.clone(), fields.clone());
        }
        let mut reflection_enums = self.seeded_reflection_enums.clone();
        for (name, variants) in &self.own_reflection_enums {
            reflection_enums.insert(name.clone(), variants.clone());
        }
        let mut reflection_class_fields = self.seeded_reflection_class_fields.clone();
        for (name, fields) in &self.own_reflection_class_fields {
            reflection_class_fields.insert(name.clone(), fields.clone());
        }
        let mut reflection_arities = self.seeded_reflection_arities.clone();
        for (name, arity) in &self.own_reflection_arities {
            reflection_arities.insert(name.clone(), *arity);
        }
        ContractSeed {
            registry: self.contract_registry.clone(),
            classes_with_invariant: self.classes_with_invariant.clone(),
            class_parents: self.class_parents.clone(),
            reflection_structs,
            reflection_enums,
            reflection_class_fields,
            reflection_arities,
        }
    }

    /// Closure22: only the contract state declared in
    /// this file (seeded entries excluded), for the
    /// loader's per-entry export computation. The
    /// loader renames this seed to the entry's final
    /// (possibly mangled) owner names itself; seeded
    /// plain/qualified views of other entries must
    /// not leak into it.
    pub fn own_contract_seed(&self) -> ContractSeed {
        let mut registry = std::collections::HashMap::new();
        for (owner, methods) in &self.contract_registry {
            let own: std::collections::HashMap<String, MethodContract> = methods
                .iter()
                .filter(|(name, _)| {
                    !self
                        .seeded_contract_keys
                        .contains(&(owner.clone(), (*name).clone()))
                })
                .map(|(name, contract)| (name.clone(), contract.clone()))
                .collect();
            if !own.is_empty() {
                registry.insert(owner.clone(), own);
            }
        }
        ContractSeed {
            registry,
            classes_with_invariant: self
                .classes_with_invariant
                .iter()
                .filter(|name| !self.seeded_invariant_classes.contains(*name))
                .cloned()
                .collect(),
            class_parents: self
                .class_parents
                .iter()
                .filter(|(name, _)| !self.seeded_class_parents.contains(*name))
                .map(|(name, parent)| (name.clone(), parent.clone()))
                .collect(),
            reflection_structs: self.own_reflection_structs.clone(),
            reflection_enums: self.own_reflection_enums.clone(),
            reflection_class_fields: self.own_reflection_class_fields.clone(),
            reflection_arities: self.own_reflection_arities.clone(),
        }
    }

    fn peek(&self) -> &Tok {
        &self.toks[self.pos].tok
    }
    fn peek2(&self) -> &Tok {
        let i = usize::min(self.pos + 1, self.toks.len() - 1);
        &self.toks[i].tok
    }
    fn peek_at(&self, n: usize) -> &Tok {
        let i = usize::min(self.pos + n, self.toks.len() - 1);
        &self.toks[i].tok
    }
    fn span(&self) -> Span {
        self.toks[self.pos].span
    }
    /// Span of the last consumed token (a construct's end).
    fn prev_span(&self) -> Span {
        if self.pos == 0 {
            self.span()
        } else {
            self.toks[self.pos - 1].span
        }
    }
    fn bump(&mut self) -> Token {
        let t = self.toks[self.pos].clone();
        if self.pos < self.toks.len() - 1 {
            self.pos += 1;
        }
        t
    }
    fn eat(&mut self, tok: &Tok) -> bool {
        if self.peek() == tok {
            self.bump();
            true
        } else {
            false
        }
    }
    /// Consume a closing `>` of a generic argument list; `>>` counts as
    /// two closers (nested generics like List<Task<Int>>).
    /// Closure51-a: the lexer also merges the closer with a
    /// following `=` (`List<Int>=[1]`, `List<List<Int>>=[[1]]`
    /// tokenize the tail as `>=` / `>>=`); in type position
    /// that `=` can only be the initializer/alias `=`, never
    /// a comparison, so split `>=` into `>` + `=` and `>>=`
    /// into `>` + `>=` (the next closer splits that in turn).
    /// Genuine `>=`/`>>=` in expression position never reach
    /// here: every caller is parsing a type, a bound, or a
    /// turbofish argument list (whose closer is followed by
    /// the call's `(`).
    fn expect_gt(&mut self) -> PResult<Span> {
        let split = match self.peek() {
            Tok::Shr => Some(Tok::Gt),
            Tok::Ge => Some(Tok::Eq),
            Tok::ShrEq => Some(Tok::Ge),
            _ => None,
        };
        if let Some(rest) = split {
            let span = self.span();
            self.toks[self.pos].tok = rest;
            self.split_gt_span = Some(span);
            return Ok(span);
        }
        self.expect(&Tok::Gt, "`>`")
    }
    fn expect(&mut self, tok: &Tok, what: &str) -> PResult<Span> {
        if self.peek() == tok {
            Ok(self.bump().span)
        } else {
            Err(self.err_expected(what))
        }
    }
    fn err_expected(&self, what: &str) -> Diagnostic {
        Diagnostic::new(
            self.span(),
            "E002",
            format!("expected {what}, found {}", self.peek().describe()),
        )
    }
    fn ident(&mut self) -> PResult<(String, Span)> {
        match self.peek().clone() {
            Tok::Ident(s) => {
                let sp = self.span();
                self.bump();
                Ok((s, sp))
            }
            _ => Err(self.err_expected("identifier")),
        }
    }

    /// Closure23: a hyphenated import qualifier ahead
    /// (`core-lib::name`): the current token is an
    /// identifier and `-ident` segments lead to `::`.
    /// Only that exact shape is claimed, so ordinary
    /// subtraction (`core - lib`) is unaffected.
    fn hyphenated_qualifier_ahead(&self) -> bool {
        // Adjacency is required (`core-lib::name`,
        // no spaces), so a subtraction whose right
        // side is qualified (`core - lib::value()`)
        // keeps its meaning.
        let adjacent = |a: usize, b: usize| -> bool {
            match (self.toks.get(a), self.toks.get(b)) {
                (Some(left), Some(right)) => {
                    let width = match &left.tok {
                        Tok::Ident(name) => name.len(),
                        Tok::Minus => 1,
                        _ => return false,
                    };
                    left.span.line == right.span.line && left.span.col + width == right.span.col
                }
                _ => false,
            }
        };
        let mut i = self.pos;
        let mut segments = 0;
        while self.toks.get(i + 1).is_some_and(|t| t.tok == Tok::Minus)
            && matches!(self.toks.get(i + 2).map(|t| &t.tok), Some(Tok::Ident(_)))
            && adjacent(i, i + 1)
            && adjacent(i + 1, i + 2)
        {
            i += 2;
            segments += 1;
        }
        segments > 0
            && self
                .toks
                .get(i + 1)
                .is_some_and(|t| t.tok == Tok::ColonColon)
            && adjacent(i, i + 1)
    }

    /// As above, with the first segment already consumed:
    /// the current token is `-` and `-ident` segments
    /// lead to `::`.
    fn hyphenated_continuation_ahead(&self) -> bool {
        // The first segment is already consumed; its
        // end is the previous token. Adjacency as in
        // `hyphenated_qualifier_ahead`.
        let adjacent = |a: usize, b: usize| -> bool {
            match (self.toks.get(a), self.toks.get(b)) {
                (Some(left), Some(right)) => {
                    let width = match &left.tok {
                        Tok::Ident(name) => name.len(),
                        Tok::Minus => 1,
                        _ => return false,
                    };
                    left.span.line == right.span.line && left.span.col + width == right.span.col
                }
                _ => false,
            }
        };
        if self.pos == 0 || !adjacent(self.pos - 1, self.pos) {
            return false;
        }
        let mut i = self.pos;
        let mut segments = 0;
        while self.toks.get(i).is_some_and(|t| t.tok == Tok::Minus)
            && matches!(self.toks.get(i + 1).map(|t| &t.tok), Some(Tok::Ident(_)))
            && adjacent(i, i + 1)
        {
            i += 2;
            segments += 1;
        }
        segments > 0
            && self.toks.get(i).is_some_and(|t| t.tok == Tok::ColonColon)
            && adjacent(i - 1, i)
    }

    /// Consume `-ident` qualifier segments and append
    /// them to `first` (`core` + `-lib` = `core-lib`).
    fn parse_hyphenated_segments(&mut self, mut first: String) -> PResult<String> {
        while *self.peek() == Tok::Minus {
            self.bump(); // `-`
            let (segment, _) = self.ident()?;
            first.push('-');
            first.push_str(&segment);
        }
        Ok(first)
    }

    /// Closure23r2: the hyphenated names-import rename
    /// ahead (`my-foo`, written without spaces), if the
    /// adjacent `-ident` segments join to a rename this
    /// file declared. The longest matching rename wins,
    /// so `my-foo-bar` is that rename when declared and
    /// `(my-foo) - bar` otherwise. Adjacency is required
    /// exactly as for a hyphenated qualifier, so
    /// `my - foo` and `my- foo` stay subtractions.
    fn hyphenated_rename_ahead(&self) -> Option<String> {
        let adjacent = |a: usize, b: usize| -> bool {
            match (self.toks.get(a), self.toks.get(b)) {
                (Some(left), Some(right)) => {
                    let width = match &left.tok {
                        Tok::Ident(name) => name.len(),
                        Tok::Minus => 1,
                        _ => return false,
                    };
                    left.span.line == right.span.line && left.span.col + width == right.span.col
                }
                _ => false,
            }
        };
        let first = match self.toks.get(self.pos).map(|t| &t.tok) {
            Some(Tok::Ident(name)) => name.clone(),
            _ => return None,
        };
        let mut joined = first;
        let mut i = self.pos;
        let mut best: Option<String> = None;
        while self.toks.get(i + 1).is_some_and(|t| t.tok == Tok::Minus)
            && matches!(self.toks.get(i + 2).map(|t| &t.tok), Some(Tok::Ident(_)))
            && adjacent(i, i + 1)
            && adjacent(i + 1, i + 2)
        {
            let segment = match &self.toks[i + 2].tok {
                Tok::Ident(name) => name.clone(),
                _ => unreachable!(),
            };
            joined.push('-');
            joined.push_str(&segment);
            i += 2;
            if self.hyphenated_renames.contains(&joined) {
                best = Some(joined.clone());
            }
        }
        best
    }

    /// Consume the hyphenated rename ahead, if any.
    fn eat_hyphenated_rename(&mut self) -> Option<(String, Span)> {
        let name = self.hyphenated_rename_ahead()?;
        let span = self.span();
        let segments = name.matches('-').count();
        self.bump(); // first segment
        for _ in 0..segments {
            self.bump(); // `-`
            self.bump(); // segment
        }
        Some((name, span))
    }

    /// A possibly import-qualified name as written:
    /// `Name`, `alias::Name`, or `core-lib::Name`
    /// (closure23). Stored joined with `::` for the
    /// loader to rewrite through its alias maps.
    /// Closure23r2: a hyphenated names-import rename
    /// (`My-Base`, `My-Box::make`) is one name here; a
    /// lowercase rename followed by `::` keeps the
    /// qualifier reading (`core-lib::pick` when
    /// `core-lib` is also a rename of a function).
    fn parse_qualified_path_name(&mut self) -> PResult<(String, Span)> {
        if let Some(rename) = self.hyphenated_rename_ahead() {
            let segments = rename.matches('-').count();
            let after = self.pos + 1 + segments * 2;
            let qualified = self
                .toks
                .get(after)
                .is_some_and(|t| t.tok == Tok::ColonColon);
            if !qualified || rename.chars().next().is_some_and(|c| c.is_uppercase()) {
                let (mut name, span) = self.eat_hyphenated_rename().unwrap();
                while self.eat(&Tok::ColonColon) {
                    let (member, _) = self.ident()?;
                    name = format!("{name}::{member}");
                }
                return Ok((name, span));
            }
        }
        let (mut name, span) = self.ident()?;
        if self.hyphenated_continuation_ahead() {
            name = self.parse_hyphenated_segments(name)?;
        }
        while self.eat(&Tok::ColonColon) {
            let (member, _) = self.ident()?;
            name = format!("{name}::{member}");
        }
        Ok((name, span))
    }

    /// Contextual keywords (`extends`, `override`, `super`, ...)
    /// are ordinary identifiers outside their declaration
    /// positions, so existing programs may still use them as
    /// names elsewhere.
    fn at_ident(&self, word: &str) -> bool {
        matches!(self.peek(), Tok::Ident(n) if n == word)
    }
    fn eat_ident(&mut self, word: &str) -> bool {
        if self.at_ident(word) {
            self.bump();
            true
        } else {
            false
        }
    }

    fn enter(&mut self) -> PResult<()> {
        self.depth += 1;
        if self.depth > MAX_DEPTH {
            self.depth -= 1;
            return Err(Diagnostic::new(
                self.span(),
                "E002",
                format!("nesting too deep (limit {MAX_DEPTH})"),
            ));
        }
        Ok(())
    }
    fn leave(&mut self) {
        self.depth -= 1;
    }
    fn chain_tick(&mut self, chain: &mut usize) -> PResult<()> {
        *chain += 1;
        if *chain > MAX_CHAIN {
            return Err(Diagnostic::new(
                self.span(),
                "E002",
                format!("operator chain too long (limit {MAX_CHAIN}); split it with parentheses or variables"),
            ));
        }
        Ok(())
    }

    pub fn parse_program(&mut self) -> PResult<Program> {
        if self.preserve_source {
            // Validation: a normal parse of the same tokens
            // performs every expansion-time check (unknown
            // annotation/macro, bad derive, named-argument and
            // contract rules, actor handler rules, generator
            // body rules). The preserving parse below then only
            // has to record the written form.
            let mut validator = Parser::new(self.toks.clone());
            validator.set_source_name(&self.source_name.clone());
            // Closure24: the validator inherits this
            // parser's import seeds (macros, contracts,
            // reflection types), so formatting a file
            // that uses an imported macro or reflects
            // on an imported type validates exactly as
            // compiling it does.
            validator.seed_macros(self.seeded_macros.clone());
            validator.seed_contracts(&self.contract_seed());
            validator.tolerate_unknown_meta = self.tolerate_unknown_meta;
            validator.parse_program()?;
        }
        let mut items = Vec::new();
        while *self.peek() != Tok::Eof {
            let first_new = items.len();
            let anns = self.parse_annotations()?;
            if self.at_macro_decl() {
                if !anns.is_empty() {
                    return Err(Diagnostic::new(
                        anns[0].span,
                        "E205",
                        "annotations are not supported on a `macro` definition",
                    ));
                }
                let decl = self.parse_macro_decl()?;
                if self.preserve_source {
                    items.push(Item::Macro(crate::ast::MacroDecl {
                        name: decl.name,
                        span: decl.span,
                        params: decl.params,
                        variadic: decl.variadic,
                        body: decl.body,
                    }));
                }
            } else if *self.peek() == Tok::Class || self.at_class_decl() {
                items.extend(self.parse_class(anns)?);
            } else if self.at_actor_decl() {
                items.extend(self.parse_actor(anns)?);
            } else if self.at_generator_decl()
                || self.at_lazy_generator_decl()
                || self.at_fn_modifier_decl()
            {
                let (decl, meta, extra) = self.parse_fn(None, anns, false)?;
                items.push(Item::Fn(decl));
                for inner in extra {
                    items.push(Item::Fn(inner));
                }
                items.extend(meta);
            } else {
                items.extend(self.parse_item(anns)?);
            }
            // Record each new item's end position (last token
            // of the source item) for comment attachment. In a
            // normal parse one source item may yield several
            // items; they share the end, which only the
            // formatter reads.
            let end = self.prev_span();
            for item in &mut items[first_new..] {
                set_item_end(item, end);
            }
        }
        // Closure56-a: rename local-function bodies now
        // that every frame is complete, so a body can call
        // sibling and enclosing locals declared after it
        // (mutual recursion). Parameters shadow locals.
        for (index, chain, params) in std::mem::take(&mut self.local_fn_renames) {
            let mut rename = self.local_rename_map(&chain);
            for param in &params {
                rename.remove(param);
            }
            if let Some(Item::Fn(decl)) = self.local_fns.get_mut(index) {
                rename_names_block(&mut decl.body, &rename);
            }
        }
        items.extend(std::mem::take(&mut self.local_fns));
        let items = if self.preserve_source {
            items
        } else {
            self.expand_program(items)?
        };
        Ok(Program {
            items,
            meta_expanded: self.meta_expanded,
        })
    }

    /// `macro` is a contextual keyword: only `macro name(` at item
    /// position starts a definition, so `macro` stays usable as an
    /// ordinary identifier everywhere else.
    fn at_macro_decl(&self) -> bool {
        matches!(self.peek(), Tok::Ident(n) if n == "macro")
            && matches!(self.peek2(), Tok::Ident(_))
            && *self.peek_at(2) == Tok::LParen
    }

    /// `generator` is contextual: only `generator fn` /
    /// `generator async fn` at declaration position starts a
    /// generator, so it stays usable as an ordinary identifier.
    fn at_generator_decl(&self) -> bool {
        matches!(self.peek(), Tok::Ident(n) if n == "generator")
            && matches!(self.peek2(), Tok::Fn | Tok::Async)
    }

    /// `lazy` is contextual: only `lazy generator fn` at
    /// declaration position starts a lazy generator, so `lazy`
    /// stays usable as an ordinary identifier everywhere else.
    fn at_lazy_generator_decl(&self) -> bool {
        matches!(self.peek(), Tok::Ident(n) if n == "lazy")
            && matches!(self.peek2(), Tok::Ident(n) if n == "generator")
            && matches!(self.peek_at(2), Tok::Fn | Tok::Async)
    }

    /// `actor` is contextual: only `actor Name { ... }` or
    /// `actor Name<T, ...> { ... }` at item position starts an
    /// actor declaration, so `actor` stays usable as an ordinary
    /// identifier everywhere else.
    /// `pure`/`inline`/`noinline`/`tailrec`/`static` before
    /// a function declaration.
    fn at_fn_modifier_decl(&self) -> bool {
        matches!(self.peek(), Tok::Ident(n)
            if matches!(n.as_str(), "pure" | "inline" | "noinline" | "tailrec" | "static"))
            && (matches!(self.peek2(), Tok::Fn | Tok::Async)
                || matches!(self.peek2(), Tok::Ident(m)
                    if matches!(m.as_str(), "pure" | "inline" | "noinline" | "tailrec" | "static" | "generator" | "lazy")))
    }

    fn at_actor_decl(&self) -> bool {
        matches!(self.peek(), Tok::Ident(n) if n == "actor")
            && matches!(self.peek2(), Tok::Ident(_))
            && matches!(self.peek_at(2), Tok::LBrace | Tok::Lt)
    }

    /// Closure58-a: one or more annotations followed by a
    /// local function declaration (`@must_use fn f() ...`,
    /// `@deprecated("x") pure fn f() ...`). Annotations on a
    /// local function used to be a parse error ("expected
    /// expression, found `@`"), although the same
    /// annotations work on a top-level function and on a
    /// method. Scans past `@name` / `@name(args)` groups
    /// (arguments are identifiers or string literals, so a
    /// parenthesis-depth scan is exact) and then applies
    /// the same declaration-start test as the unannotated
    /// local-function forms.
    fn at_annotated_local_fn(&self) -> bool {
        let mut i = 0usize;
        while *self.peek_at(i) == Tok::At {
            i += 1;
            if !matches!(self.peek_at(i), Tok::Ident(_)) {
                return false;
            }
            i += 1;
            if *self.peek_at(i) == Tok::LParen {
                let mut depth = 0usize;
                loop {
                    match self.peek_at(i) {
                        Tok::LParen => depth += 1,
                        Tok::RParen => {
                            depth -= 1;
                            if depth == 0 {
                                i += 1;
                                break;
                            }
                        }
                        Tok::Eof => return false,
                        _ => {}
                    }
                    i += 1;
                }
            }
        }
        if i == 0 {
            return false;
        }
        while matches!(self.peek_at(i), Tok::Ident(n)
            if matches!(n.as_str(), "pure" | "inline" | "noinline" | "tailrec" | "static" | "generator" | "lazy"))
        {
            i += 1;
        }
        matches!(self.peek_at(i), Tok::Fn | Tok::Async)
    }

    /// `abstract class` / `final class` / `sealed class` at item
    /// position (the modifiers are contextual identifiers).
    fn at_class_decl(&self) -> bool {
        matches!(self.peek(), Tok::Ident(n)
            if n == "abstract" || n == "final" || n == "sealed")
            && *self.peek2() == Tok::Class
    }

    /// `get`/`set` are contextual inside `impl`/`class`:
    /// `get name -> T { ... }` / `set name(v: T) { ... }` declare
    /// a computed property. A field named `get`/`set` (`get: Int`)
    /// and a method `fn get(...)` are unaffected.
    /// `init(params) { ... }` inside a class/impl: the
    /// specification's initializer form (chapter 9), sugar
    /// for the associated constructor `fn new(params) ->
    /// Self`. A field named `init` (`init: Int`) is
    /// unaffected.
    fn at_init_decl(&self) -> bool {
        matches!(self.peek(), Tok::Ident(n) if n == "init") && *self.peek2() == Tok::LParen
    }

    fn at_property_decl(&self) -> bool {
        matches!(self.peek(), Tok::Ident(n) if n == "get" || n == "set")
            && matches!(self.peek2(), Tok::Ident(_))
    }

    fn parse_macro_decl(&mut self) -> PResult<MacroDecl> {
        self.meta_expanded = true;
        let span = self.bump().span; // `macro`
        let (name, _) = self.ident()?;
        self.expect(&Tok::LParen, "`(` after macro name")?;
        let mut params: Vec<String> = Vec::new();
        let mut variadic = false;
        if *self.peek() != Tok::RParen {
            loop {
                let (pname, pspan) = self.ident()?;
                if params.contains(&pname) {
                    return Err(Diagnostic::new(
                        pspan,
                        "E205",
                        format!("duplicate macro parameter `{pname}`"),
                    ));
                }
                params.push(pname);
                if self.eat(&Tok::Ellipsis) {
                    // `rest...` collects the remaining
                    // arguments; it must be the last parameter.
                    variadic = true;
                    self.meta_expanded = true;
                    if *self.peek() != Tok::RParen {
                        return Err(Diagnostic::new(
                            pspan,
                            "E205",
                            "a variadic macro parameter `name...` must be the last parameter",
                        ));
                    }
                    break;
                }
                if !self.eat(&Tok::Comma) {
                    break;
                }
                if *self.peek() == Tok::RParen {
                    break;
                }
            }
        }
        self.expect(&Tok::RParen, "`)`")?;
        self.expect(&Tok::FatArrow, "`=>` before the macro template")?;
        let body = self.parse_expr()?;
        self.expect(&Tok::Semi, "`;` after the macro template")?;
        let decl = MacroDecl {
            name,
            params,
            variadic,
            body,
            span,
            origin: String::new(),
            hidden_siblings: Vec::new(),
        };
        self.macros.push(decl.clone());
        self.macro_defs.push(decl.clone());
        Ok(decl)
    }

    /// `@name` / `@name(arg, ...)` where an argument is an
    /// identifier or a string literal.
    fn parse_annotations(&mut self) -> PResult<Vec<Annotation>> {
        let mut anns = Vec::new();
        while *self.peek() == Tok::At {
            let span = self.bump().span;
            let (name, _) = self.ident().map_err(|_| {
                Diagnostic::new(span, "E205", "expected an annotation name after `@`")
            })?;
            let mut args = Vec::new();
            if self.eat(&Tok::LParen) {
                if *self.peek() != Tok::RParen {
                    loop {
                        match self.peek().clone() {
                            Tok::Ident(a) => {
                                let aspan = self.bump().span;
                                args.push(AnnArg::Ident(a, aspan));
                            }
                            Tok::Str(a) => {
                                let aspan = self.bump().span;
                                args.push(AnnArg::Str(a, aspan));
                            }
                            _ => {
                                return Err(Diagnostic::new(
                                    self.span(),
                                    "E205",
                                    "annotation arguments must be identifiers or string literals",
                                ))
                            }
                        }
                        if !self.eat(&Tok::Comma) {
                            break;
                        }
                    }
                }
                self.expect(&Tok::RParen, "`)` after annotation arguments")?;
            }
            if anns.iter().any(|a: &Annotation| a.name == name) {
                return Err(Diagnostic::new(
                    span,
                    "E205",
                    format!("duplicate annotation `@{name}`"),
                ));
            }
            anns.push(Annotation { name, args, span });
        }
        if !anns.is_empty() {
            self.meta_expanded = true;
        }
        Ok(anns)
    }

    /// Class declarations (specification chapter 9).
    ///
    /// A plain `class Name { fields..., fn methods... }` keeps
    /// the historical desugaring to struct + impl (plus a
    /// synthetic `$class$Name` marker constant recording that it
    /// is a class, so another class may extend it). Any
    /// inheritance-era form — `abstract`/`final`/`sealed class`,
    /// `extends Parent`, `implements Trait, ...`, a visibility
    /// modifier, a field default, or an `abstract`/`final`/
    /// `override` method or property — produces a real
    /// `Item::Class` for the checker, which owns hierarchy
    /// resolution (the parent may live in an imported file).
    /// See docs/INHERITANCE.md for the full semantics.
    fn parse_class(&mut self, anns: Vec<Annotation>) -> PResult<Vec<Item>> {
        let mut is_abstract = false;
        let mut is_final = false;
        let mut is_sealed = false;
        let mut span = self.span();
        while self.at_class_decl() {
            let (word, wspan) = self.ident()?;
            span = wspan;
            let slot = match word.as_str() {
                "abstract" => &mut is_abstract,
                "final" => &mut is_final,
                _ => &mut is_sealed,
            };
            if *slot {
                return Err(Diagnostic::new(
                    wspan,
                    "E002",
                    format!("duplicate `{word}` on a class declaration"),
                ));
            }
            *slot = true;
        }
        if is_abstract && is_final {
            return Err(Diagnostic::new(
                span,
                "E002",
                "a class cannot be both `abstract` and `final`",
            ));
        }
        if is_sealed && is_final {
            return Err(Diagnostic::new(
                span,
                "E002",
                "a class cannot be both `sealed` and `final` (`sealed` already restricts subclassing to this file)",
            ));
        }
        let class_span = self.expect(&Tok::Class, "`class`")?;
        if !is_abstract && !is_final && !is_sealed {
            span = class_span;
        }
        let (name, _) = self.ident()?;
        // Generic class: `class Box<T: Bound, ...> { ... }`.
        // The class is a template; the checker monomorphizes
        // each concrete instantiation (docs/closure-langtools.md).
        let mut type_params = self.parse_type_params()?;
        let mut parent = None;
        let mut parent_args: Vec<TypeExpr> = Vec::new();
        if self.eat_ident("extends") {
            // `extends alias::Parent` (closure11): subclass
            // a class brought in by an alias import. The
            // name is stored as written for the formatter;
            // contract lookups normalize `alias::Parent`
            // to the loader's `alias$Parent`, and the
            // loader rewrites the stored parent likewise.
            // Closure23: the qualifier may be hyphenated
            // (`extends core-lib::Parent`).
            let (pname, pspan) = self.parse_qualified_path_name()?;
            if self.eat(&Tok::Lt) {
                loop {
                    parent_args.push(self.parse_type()?);
                    if !self.eat(&Tok::Comma) {
                        break;
                    }
                }
                self.expect_gt()?;
            }
            parent = Some((pname, pspan));
            if self.at_ident("extends") || *self.peek() == Tok::Comma {
                return Err(Diagnostic::new(
                    self.span(),
                    "E002",
                    "class inheritance is single: one `extends` parent (use `implements` for traits/interfaces)",
                ));
            }
        }
        let mut implements = Vec::new();
        if self.eat_ident("implements") {
            loop {
                implements.push(self.parse_trait_use()?);
                if !self.eat(&Tok::Comma) {
                    break;
                }
            }
        }
        self.parse_where_bounds(&mut type_params)?;
        self.expect(&Tok::LBrace, "`{`")?;
        // Members with unresolved visibility: the field default
        // (private in an extended class, public in a plain one)
        // is only known once every member has been seen.
        struct RawField {
            name: String,
            span: Span,
            vis: Option<Visibility>,
            ty: TypeExpr,
            default: Option<Expr>,
            is_lazy: bool,
            is_static: bool,
        }
        struct RawMethod {
            vis: Option<Visibility>,
            is_abstract: bool,
            is_final: bool,
            is_override: bool,
            decl: FnDecl,
        }
        let mut fields: Vec<RawField> = Vec::new();
        let mut invariants: Vec<Expr> = Vec::new();
        let mut methods: Vec<RawMethod> = Vec::new();
        let mut extra = Vec::new();
        let mut extra_methods: Vec<FnDecl> = Vec::new();
        while *self.peek() != Tok::RBrace {
            let member_fields = fields.len();
            let member_methods = methods.len();
            let manns = self.parse_annotations()?;
            // Member modifiers. A modifier word followed by `:`
            // is a field of that name (`final: Int`), not a
            // modifier.
            let mut vis: Option<Visibility> = None;
            let mut m_abstract = false;
            let mut m_final = false;
            let mut m_override = false;
            let mut m_lazy = false;
            let mut m_static = false;
            let mut first_modifier: Option<Span> = None;
            loop {
                let word = match self.peek() {
                    Tok::Ident(n)
                        if matches!(
                            n.as_str(),
                            "pub"
                                | "protected"
                                | "private"
                                | "abstract"
                                | "final"
                                | "override"
                                | "lazy"
                                | "static"
                        ) =>
                    {
                        n.clone()
                    }
                    _ => break,
                };
                if *self.peek2() == Tok::Colon {
                    break;
                }
                let wspan = self.span();
                if first_modifier.is_none() {
                    first_modifier = Some(wspan);
                }
                self.bump();
                match word.as_str() {
                    "pub" | "protected" | "private" => {
                        if vis.is_some() {
                            return Err(Diagnostic::new(
                                wspan,
                                "E002",
                                "duplicate visibility modifier on a class member",
                            ));
                        }
                        vis = Some(match word.as_str() {
                            "pub" => Visibility::Public,
                            "protected" => Visibility::Protected,
                            _ => Visibility::Private,
                        });
                    }
                    "lazy" | "static" => {
                        let slot = if word == "lazy" {
                            &mut m_lazy
                        } else {
                            &mut m_static
                        };
                        if *slot {
                            return Err(Diagnostic::new(
                                wspan,
                                "E002",
                                format!("duplicate `{word}` on a class member"),
                            ));
                        }
                        *slot = true;
                    }
                    "abstract" | "final" | "override" => {
                        let slot = match word.as_str() {
                            "abstract" => &mut m_abstract,
                            "final" => &mut m_final,
                            _ => &mut m_override,
                        };
                        if *slot {
                            return Err(Diagnostic::new(
                                wspan,
                                "E002",
                                format!("duplicate `{word}` on a class member"),
                            ));
                        }
                        *slot = true;
                    }
                    _ => unreachable!(),
                }
            }
            if m_abstract && m_final {
                return Err(Diagnostic::new(
                    self.span(),
                    "E002",
                    "a method cannot be both `abstract` and `final`",
                ));
            }
            // `invariant expr` class member (chapter 12): a
            // Bool expression over `self` that must hold on
            // entry to and exit from every exported method, and
            // after construction. Contextual: a field named
            // `invariant` (`invariant: Int`) stays a field.
            if matches!(self.peek(), Tok::Ident(n) if n == "invariant")
                && *self.peek2() != Tok::Colon
            {
                let ispan = self.span();
                if vis.is_some() || m_abstract || m_final || m_override || m_lazy || m_static {
                    return Err(Diagnostic::new(
                        ispan,
                        "E002",
                        "an `invariant` clause takes no visibility or method modifiers; write `invariant self.field >= 0`",
                    ));
                }
                if !manns.is_empty() {
                    return Err(Diagnostic::new(
                        manns[0].span,
                        "E205",
                        "annotations on an `invariant` clause are not supported",
                    ));
                }
                self.bump(); // `invariant`
                let mut clause = self.parse_cond()?;
                clause.span = Span::new(ispan.line, ispan.col).with_end(self.prev_span());
                if contains_old_call(&clause) {
                    return Err(Diagnostic::new(
                        clause.span,
                        "E002",
                        "`old(...)` is only allowed in `ensures`; an invariant reads the current `self`",
                    ));
                }
                invariants.push(clause);
                self.meta_expanded = true;
                self.eat(&Tok::Semi);
                continue;
            }
            if matches!(self.peek(), Tok::Fn | Tok::Async)
                || self.at_generator_decl()
                || self.at_lazy_generator_decl()
                || self.at_fn_modifier_decl()
                || self.at_init_decl()
            {
                if m_lazy && !self.at_generator_decl() {
                    return Err(Diagnostic::new(
                        self.span(),
                        "E002",
                        "`lazy` applies to a field (`lazy x: T = expr`) or a `lazy generator fn`, not a plain method",
                    ));
                }
                if m_static && m_abstract {
                    return Err(Diagnostic::new(
                        self.span(),
                        "E002",
                        "a `static` method cannot be `abstract`; it has no instance to dispatch on",
                    ));
                }
                if m_abstract {
                    if !manns.is_empty() {
                        return Err(Diagnostic::new(
                            manns[0].span,
                            "E205",
                            "annotations are not supported on an abstract method; annotate the implementation",
                        ));
                    }
                    self.pending_contract_parent = if m_override {
                        parent.as_ref().map(|(p, _)| p.replace("::", "$"))
                    } else {
                        None
                    };
                    let decl = self.parse_abstract_method(&name);
                    self.pending_contract_parent = None;
                    let decl = decl?;
                    methods.push(RawMethod {
                        vis,
                        is_abstract: true,
                        is_final: false,
                        is_override: m_override,
                        decl,
                    });
                } else {
                    self.pending_contract_parent = if m_override {
                        parent.as_ref().map(|(p, _)| p.replace("::", "$"))
                    } else {
                        None
                    };
                    self.pending_lazy_method = m_lazy;
                    let parsed = self.parse_fn(Some(&name), manns, false);
                    self.pending_lazy_method = false;
                    self.pending_contract_parent = None;
                    let (mut method, meta, extras) = parsed?;
                    if m_static {
                        method.is_static = true;
                    }
                    if m_lazy {
                        method.generator = GeneratorKind::Lazy;
                    }
                    methods.push(RawMethod {
                        vis,
                        is_abstract: false,
                        is_final: m_final,
                        is_override: m_override,
                        decl: method,
                    });
                    extra_methods.extend(extras);
                    extra.extend(meta);
                }
            } else if self.at_property_decl() {
                if m_lazy || m_static {
                    return Err(Diagnostic::new(
                        self.span(),
                        "E002",
                        "`lazy`/`static` do not apply to a property; use a `lazy`/`static` field or a `static fn`",
                    ));
                }
                if m_abstract {
                    if !manns.is_empty() {
                        return Err(Diagnostic::new(
                            manns[0].span,
                            "E205",
                            "annotations are not supported on an abstract property; annotate the implementation",
                        ));
                    }
                    let decl = self.parse_abstract_property()?;
                    methods.push(RawMethod {
                        vis,
                        is_abstract: true,
                        is_final: false,
                        is_override: m_override,
                        decl,
                    });
                } else {
                    let (method, meta) = self.parse_property(&name, manns)?;
                    methods.push(RawMethod {
                        vis,
                        is_abstract: false,
                        is_final: m_final,
                        is_override: m_override,
                        decl: method,
                    });
                    extra.extend(meta);
                }
            } else {
                if m_abstract || m_final || m_override {
                    return Err(Diagnostic::new(
                        self.span(),
                        "E002",
                        "`abstract`/`final`/`override` apply to methods and properties, not fields",
                    ));
                }
                if !manns.is_empty() {
                    return Err(Diagnostic::new(
                        manns[0].span,
                        "E205",
                        "annotations on class fields are not supported; annotate the class or a method",
                    ));
                }
                let (fname, fspan) = self.ident()?;
                self.expect(&Tok::Colon, "`:`")?;
                let ty = self.parse_type()?;
                let default = if self.eat(&Tok::Eq) {
                    Some(self.parse_expr()?)
                } else {
                    None
                };
                if m_lazy && m_static {
                    return Err(Diagnostic::new(
                        fspan,
                        "E002",
                        "a field cannot be both `lazy` and `static`",
                    ));
                }
                if (m_lazy || m_static) && default.is_none() {
                    return Err(Diagnostic::new(
                        fspan,
                        "E002",
                        format!(
                            "a `{}` field needs an initializer: `{} {fname}: Type = expr`",
                            if m_lazy { "lazy" } else { "static" },
                            if m_lazy { "lazy" } else { "static" }
                        ),
                    ));
                }
                if m_static && !self.preserve_source {
                    // One shared cell per owner, initialized
                    // once before `main`; the checker/YIR
                    // read the `$static$Owner$field` item.
                    self.meta_expanded = true;
                    extra.push(Item::Const(ConstDecl {
                        annotations: Vec::new(),
                        name: format!("$static${name}${fname}"),
                        span: fspan,
                        ty,
                        value: default.unwrap(),
                    }));
                } else if m_lazy && !self.preserve_source {
                    // Hidden cache + getter: the initializer
                    // runs on first access, exactly once, and
                    // every access returns an owned copy.
                    self.meta_expanded = true;
                    let init = default.unwrap();
                    fields.push(RawField {
                        name: format!("$lazy${fname}"),
                        span: fspan,
                        vis: Some(Visibility::Private),
                        ty: TypeExpr::List(Box::new(ty.clone()), fspan),
                        default: Some(ex(ExprKind::ListLit(Vec::new()), fspan)),
                        is_lazy: false,
                        is_static: false,
                    });
                    methods.push(RawMethod {
                        vis,
                        is_abstract: false,
                        is_final: m_final,
                        is_override: m_override,
                        decl: lazy_getter_decl(&fname, ty, init, fspan),
                    });
                } else {
                    fields.push(RawField {
                        name: fname,
                        span: fspan,
                        vis,
                        ty,
                        default,
                        is_lazy: m_lazy,
                        is_static: m_static,
                    });
                }
                self.eat(&Tok::Comma);
            }
            // Record the member's end position for the
            // formatter's trailing-comment attachment: the
            // member just pushed is whichever of fields /
            // methods grew (invariants record their own end
            // and `continue` above).
            let end = self.prev_span();
            if fields.len() > member_fields {
                let f = fields.last_mut().unwrap();
                f.span = f.span.with_end(end);
                // Preserving parse: the span starts at
                // the first modifier (closure23 round 2).
                if self.preserve_source {
                    if let Some(first) = first_modifier {
                        f.span.line = first.line;
                        f.span.col = first.col;
                    }
                }
            }
            if methods.len() > member_methods {
                let m = methods.last_mut().unwrap();
                m.decl.span = m.decl.span.with_end(end);
                if self.preserve_source {
                    if let Some(first) = first_modifier {
                        m.decl.span.line = first.line;
                        m.decl.span.col = first.col;
                    }
                }
            }
        }
        self.expect(&Tok::RBrace, "`}`")?;
        if let Some((pname, _)) = &parent {
            self.seeded_class_parents.remove(&name);
            self.class_parents
                .insert(name.clone(), pname.replace("::", "$"));
        }
        // Class invariants accumulate down the hierarchy: a
        // subclass with no clause of its own still checks the
        // parent invariant around its exported methods (when
        // the parent invariant is known from this file).
        let parent_with_invariant = parent
            .as_ref()
            .map(|(pname, _)| pname.replace("::", "$"))
            .filter(|pname| self.classes_with_invariant.contains(pname));
        let has_invariant = !invariants.is_empty() || parent_with_invariant.is_some();
        let decl_invariants = if self.preserve_source {
            invariants.clone()
        } else {
            Vec::new()
        };
        let mut invariant_check: Option<FnDecl> = None;
        if has_invariant && !self.preserve_source {
            self.seeded_invariant_classes.remove(&name);
            self.classes_with_invariant.insert(name.clone());
            let source = self.source_name.clone();
            invariant_check = Some(invariant_check_decl(
                &name,
                parent_with_invariant.as_deref(),
                &invariants,
                span,
                &source,
            ));
            for m in methods.iter_mut() {
                let decl = std::mem::replace(
                    &mut m.decl,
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
                        generator: GeneratorKind::None,
                        vis: None,
                        is_final: false,
                        is_override: false,
                        name: String::new(),
                        is_async: false,
                        async_postfix: false,
                        is_init: false,
                        span,
                        type_params: Vec::new(),
                        params: Vec::new(),
                        ret: named_ty("Unit", span),
                        body: Block {
                            stmts: Vec::new(),
                            tail: None,
                            span,
                        },
                    },
                );
                let (wrapped, inner) = invariant_wrap_decl(&name, decl, m.vis, m.is_abstract);
                m.decl = wrapped;
                if let Some(inner) = inner {
                    extra_methods.push(inner);
                }
            }
        }
        let extended = is_abstract
            || is_final
            || is_sealed
            || !type_params.is_empty()
            || parent.is_some()
            || !implements.is_empty()
            || fields
                .iter()
                .any(|f| f.vis.is_some() || f.default.is_some())
            || methods
                .iter()
                .any(|m| m.vis.is_some() || m.is_abstract || m.is_final || m.is_override);
        if !extended && !self.preserve_source {
            // Historical plain class: struct + impl, plus the
            // `$class$` marker so the checker knows it may be
            // extended from another file.
            let decl = StructDecl {
                derives: Vec::new(),
                annotations: Vec::new(),
                name: name.clone(),
                span,
                type_params: Vec::new(),
                fields: fields.into_iter().map(|f| (f.name, f.ty, f.span)).collect(),
                special_fields: Vec::new(),
                member_annotations: Vec::new(),
            };
            let mut plain_methods: Vec<FnDecl> = methods.into_iter().map(|m| m.decl).collect();
            if let Some(check) = invariant_check {
                plain_methods.push(check);
            }
            plain_methods.extend(extra_methods);
            let mut items = vec![Item::Struct(decl.clone())];
            items.extend(derive_items_struct(&decl, &anns)?);
            items.push(Item::Impl(ImplDecl {
                type_name: name.clone(),
                trait_name: None,
                span,
                methods: plain_methods,
                companion: false,
                companion_statics: Vec::new(),
                assoc_types: Vec::new(),
                type_args: Vec::new(),
                type_arg_bounds: Vec::new(),
                trait_args: Vec::new(),
            }));
            items.push(Item::Const(ConstDecl {
                annotations: Vec::new(),
                name: format!("$class${name}"),
                span,
                ty: named_ty("String", span),
                value: str_ex(&self.file_id.to_string(), span),
            }));
            items.extend(extra);
            if !self.preserve_source {
                items.extend(deprecated_type_items(&anns, &name)?);
            }
            return Ok(items);
        }
        // `@derive(...)` on an extended/generic class: the
        // checker synthesizes the methods once the flattened
        // inherited + own field set is known (the parent may
        // live in an imported file, so the parser cannot).
        // Other annotations stay rejected here.
        let derives = if self.preserve_source {
            // Validate exactly as a normal parse would.
            derive_names(&anns, &format!("class `{name}`"))?;
            Vec::new()
        } else {
            derive_names(&anns, &format!("class `{name}`"))?
        };
        let mut class_methods: Vec<ClassMethod> = methods
            .into_iter()
            .map(|m| ClassMethod {
                vis_written: m.vis.is_some(),
                vis: m.vis.unwrap_or(Visibility::Public),
                is_abstract: m.is_abstract,
                is_final: m.is_final,
                is_override: m.is_override,
                decl: m.decl,
            })
            .collect();
        if let Some(check) = invariant_check {
            class_methods.push(ClassMethod {
                vis_written: false,
                vis: Visibility::Protected,
                is_abstract: false,
                is_final: true,
                is_override: false,
                decl: check,
            });
        }
        let class_meta = if self.preserve_source {
            Vec::new()
        } else {
            deprecated_type_items(&anns, &name)?
        };
        let decl = ClassDecl {
            annotations: if self.preserve_source {
                anns
            } else {
                Vec::new()
            },
            invariants: decl_invariants,
            name: name.clone(),
            span,
            type_params,
            parent,
            parent_args,
            derives,
            implements,
            is_abstract,
            is_final,
            is_sealed,
            fields: fields
                .into_iter()
                .map(|f| ClassField {
                    vis_written: f.vis.is_some(),
                    name: f.name,
                    span: f.span,
                    // Specification default: fields are private
                    // in an extended class unless written `pub`
                    // or `protected`; a plain class (only kept
                    // as a class in a source-preserving parse)
                    // defaults to public.
                    vis: f.vis.unwrap_or(if extended {
                        Visibility::Private
                    } else {
                        Visibility::Public
                    }),
                    ty: f.ty,
                    default: f.default,
                    is_lazy: f.is_lazy,
                    is_static: f.is_static,
                })
                .collect(),
            methods: class_methods,
            file_id: self.file_id,
        };
        let mut items = vec![Item::Class(decl)];
        if !extra_methods.is_empty() {
            // Contract inners / lazy-generator producers of class
            // methods travel as an inherent impl block, exactly
            // as they do for a plain class.
            items.push(Item::Impl(ImplDecl {
                type_name: name,
                trait_name: None,
                span,
                methods: extra_methods,
                companion: false,
                companion_statics: Vec::new(),
                assoc_types: Vec::new(),
                type_args: Vec::new(),
                type_arg_bounds: Vec::new(),
                trait_args: Vec::new(),
            }));
        }
        items.extend(extra);
        items.extend(class_meta);
        Ok(items)
    }

    /// `abstract fn name(params) -> Type;` — a signature with no
    /// body. The returned declaration carries an empty body that
    /// the checker never checks and YIR never lowers.
    fn parse_abstract_method(&mut self, owner: &str) -> PResult<FnDecl> {
        if self.at_generator_decl() || self.at_lazy_generator_decl() {
            return Err(Diagnostic::new(
                self.span(),
                "E002",
                "an abstract method cannot be a generator; declare an ordinary abstract method returning a list or `Generator<T>`",
            ));
        }
        let async_span = if *self.peek() == Tok::Async {
            Some(self.span())
        } else {
            None
        };
        let async_prefix = self.eat(&Tok::Async);
        let span = self.expect(&Tok::Fn, "`fn`")?;
        // Preserving parse: the span starts at `async`
        // when written (closure23 round 2).
        let span = if self.preserve_source {
            async_span.unwrap_or(span)
        } else {
            span
        };
        let (name, _) = self.ident()?;
        let mut type_params = self.parse_type_params()?;
        self.expect(&Tok::LParen, "`(`")?;
        let mut params = Vec::new();
        if *self.peek() != Tok::RParen {
            loop {
                let (pname, pspan) = self.ident()?;
                self.expect(&Tok::Colon, "`:`")?;
                let ty = self.parse_type()?;
                if *self.peek() == Tok::Eq {
                    return Err(Diagnostic::new(
                        pspan,
                        "E205",
                        "default parameter values are only supported on free functions, not methods",
                    ));
                }
                params.push((pname, ty, pspan));
                if !self.eat(&Tok::Comma) {
                    break;
                }
            }
        }
        self.expect(&Tok::RParen, "`)`")?;
        let async_postfix = self.eat(&Tok::Async);
        if async_prefix && async_postfix {
            return Err(Diagnostic::new(
                span,
                "E002",
                "duplicate `async`: write `async fn` or `fn ... async`, not both",
            ));
        }
        self.expect(&Tok::Arrow, "`->`")?;
        let ret = self.parse_type()?;
        self.parse_where_bounds(&mut type_params)?;
        // An abstract method may declare the contract every
        // implementation must honor; it is registered here and
        // merged into each override later in this file.
        let (requires, ensures) = self.parse_contract_clauses()?;
        let written_requires = requires.clone();
        let written_ensures = ensures.clone();
        let (requires, ensures) = if self.preserve_source {
            (requires, ensures)
        } else {
            self.inherit_contract(&name, &params, requires, ensures)
        };
        if !ensures.is_empty() && params.iter().any(|(n, _, _)| n == "result") {
            return Err(Diagnostic::new(
                span,
                "E002",
                "a parameter named `result` conflicts with the `result` binding in `ensures`; rename the parameter",
            ));
        }
        for clause in &requires {
            if contains_old_call(clause) {
                return Err(Diagnostic::new(
                    clause.span,
                    "E002",
                    "`old(...)` is only allowed in `ensures`; in `requires` the value is already the entry value",
                ));
            }
        }
        if !requires.is_empty() || !ensures.is_empty() {
            self.seeded_contract_keys
                .remove(&(owner.to_string(), name.clone()));
            self.contract_registry
                .entry(owner.to_string())
                .or_default()
                .insert(
                    name.clone(),
                    MethodContract {
                        param_names: params.iter().map(|(n, _, _)| n.clone()).collect(),
                        requires,
                        ensures,
                    },
                );
        }
        self.expect(&Tok::Semi, "`;` after an abstract method signature")?;
        Ok(FnDecl {
            annotations: Vec::new(),
            defaults: Vec::new(),
            variadic: false,
            is_pure: false,
            is_inline: false,
            is_noinline: false,
            is_tailrec: false,
            is_static: false,
            requires: if self.preserve_source {
                written_requires
            } else {
                Vec::new()
            },
            ensures: if self.preserve_source {
                written_ensures
            } else {
                Vec::new()
            },
            generator: GeneratorKind::None,
            vis: None,
            is_final: false,
            is_override: false,
            name,
            is_async: async_prefix || async_postfix,
            async_postfix,
            is_init: false,
            span,
            type_params,
            params,
            ret,
            body: Block {
                stmts: Vec::new(),
                tail: None,
                span,
            },
        })
    }

    /// `abstract get name -> Type;` / `abstract set name(v: T);`
    fn parse_abstract_property(&mut self) -> PResult<FnDecl> {
        let (kw, span) = self.ident()?; // `get` or `set`
        let is_get = kw == "get";
        let (name, name_span) = self.ident()?;
        if name == "self" {
            return Err(Diagnostic::new(
                name_span,
                "E002",
                "a computed property cannot be named `self`",
            ));
        }
        let mut params = vec![(
            "self".to_string(),
            TypeExpr::Ref(!is_get, Box::new(named_ty("Self", span)), span),
            span,
        )];
        let ret = if is_get {
            if self.eat(&Tok::LParen) {
                self.expect(&Tok::RParen, "`)` (a getter takes no arguments)")?;
            }
            self.expect(&Tok::Arrow, "`->` before the property type")?;
            self.parse_type()?
        } else {
            self.expect(&Tok::LParen, "`(` before the setter parameter")?;
            let (pname, pspan) = self.ident()?;
            self.expect(&Tok::Colon, "`:`")?;
            let pty = self.parse_type()?;
            params.push((pname, pty, pspan));
            self.expect(&Tok::RParen, "`)`")?;
            if self.eat(&Tok::Arrow) {
                let rspan = self.span();
                let rty = self.parse_type()?;
                if !matches!(&rty, TypeExpr::Named(n, _) if n == "Unit") {
                    return Err(Diagnostic::new(
                        rspan,
                        "E002",
                        "a property setter returns `Unit`; remove the return type or write `-> Unit`",
                    ));
                }
            }
            named_ty("Unit", span)
        };
        self.expect(&Tok::Semi, "`;` after an abstract property signature")?;
        Ok(FnDecl {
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
            name: format!("${kw}${name}"),
            is_async: false,
            async_postfix: false,
            is_init: false,
            span,
            type_params: Vec::new(),
            params,
            ret,
            body: Block {
                stmts: Vec::new(),
                tail: None,
                span,
            },
        })
    }

    /// `actor Name { fields..., fn methods... }` (or the generic
    /// `actor Name<T, ...> { ... }`, where fields and handler
    /// signatures may use the type parameters) declares an actor:
    /// a state value confined to its own OS thread, reached only
    /// through a typed mailbox. It desugars here into ordinary
    /// items, so the checker/YIR/codegen see plain code:
    ///
    /// - `$Name$State<T...>`: struct holding the fields; the
    ///   written methods become its impl, so `self` in a handler
    ///   is the state and `self.other()` is a direct synchronous
    ///   call on the actor thread (never a mailbox round-trip, so
    ///   a handler cannot deadlock asking itself).
    /// - `$Name$Msg<T...>`: enum with one variant per method
    ///   carrying the argument values (plus a reply `Channel<R>`
    ///   for ask methods), and a dummy variant so a methodless
    ///   actor still has a non-empty message type.
    /// - `Name<T...>`: the handle struct, one hidden field
    ///   `$mailbox: Channel<$Name$Msg<T...>>`. It is Copy like a
    ///   channel handle: copies share the same mailbox, like an
    ///   actor reference. Its impl carries one method per handler
    ///   plus `stop`/`is_stopped`/`mailbox_len`/`mailbox_capacity`
    ///   and the associated `spawn`, whose type arguments are
    ///   inferred from the initial field values.
    /// - `$Name$run<T...>(state, mailbox) -> $Name$State<T...>`:
    ///   the actor loop. Messages are handled one at a time, in
    ///   mailbox (enqueue) order. Closing the mailbox (`stop`) is
    ///   graceful: queued messages are still handled, then the
    ///   loop returns the final state, which `spawn`'s
    ///   `Task<$Name$State<T...>>` yields on `join`.
    ///
    /// A handler returning `Unit` is a tell: the handle method
    /// returns `Bool` (`true` = enqueued, blocking while the
    /// bounded mailbox is full; `false` = actor already stopped,
    /// payload dropped). A handler returning `R` is an ask: the
    /// handle method returns `R`, blocking for the reply; asking a
    /// stopped actor panics, because the declared return type has
    /// no room for "no answer". Supervision/restart lives in
    /// `std/supervision.yev` over the generic `GenActor<S, M>`
    /// runtime (a mailbox that survives restart); a handler that
    /// blocks forever blocks the actor (and `join`): `stop`
    /// drains, it does not preempt. Closure batch 27-a: a
    /// handler `panic` (or runtime failure) no longer exits
    /// the process -- the actor loop recovers into its
    /// recover control, closes the mailbox, closes the
    /// in-flight and queued ask reply channels (askers wake
    /// and panic naming the stopped actor), records the
    /// message for `failure_message()`, and `join` yields
    /// the state as the handler left it. `brutal_kill()`
    /// requests the same death preemptively at the next
    /// safepoint (loop iteration, function entry, interrupted
    /// sleep, or the idle mailbox wait via the close), for a
    /// handler that ignores `stop`. Destructors/defers in
    /// abandoned handler frames do not run.
    ///
    /// Generic-actor limit, shared with generic structs: there is
    /// no `Copy` bound in the language, so a handler cannot move
    /// a `T` field out of borrowed `self` (`fn get(self: &Self)
    /// -> T { return self.value; }` is rejected); handlers may
    /// store, replace, echo and compute over `T` values they own.
    fn parse_actor(&mut self, anns: Vec<Annotation>) -> PResult<Vec<Item>> {
        // The actor declaration expands to state/message/handle
        // items in a normal parse; a source-preserving parse
        // keeps it as written for the formatter.
        self.meta_expanded = true;
        reject_annotations(&anns, "an `actor` declaration")?;
        let span = self.bump().span; // `actor`
        let (name, _) = self.ident()?;
        let raw_params = self.parse_type_params()?;
        if raw_params.iter().any(|(_, b)| b.is_some()) {
            return Err(Diagnostic::new(
                span,
                "E002",
                "trait bounds on actor type parameters are not supported; bound the generic functions that use it",
            ));
        }
        let type_params: Vec<String> = raw_params.into_iter().map(|(n, _)| n).collect();
        for (i, param) in type_params.iter().enumerate() {
            if param == "Self" || param == &name {
                return Err(Diagnostic::new(
                    span,
                    "E002",
                    format!(
                        "actor type parameter `{param}` collides with the actor's own name or `Self`; rename it"
                    ),
                ));
            }
            if type_params[..i].contains(param) {
                return Err(Diagnostic::new(
                    span,
                    "E002",
                    format!("duplicate type parameter `{param}` in actor `{name}`"),
                ));
            }
        }
        self.expect(&Tok::LBrace, "`{` after actor name")?;
        let state_name = format!("${name}$State");
        let msg_name = format!("${name}$Msg");
        let run_name = format!("${name}$run");
        let mut fields: Vec<(String, TypeExpr, Span)> = Vec::new();
        let mut methods: Vec<FnDecl> = Vec::new();
        // Synthetic declarations a handler expands to (the
        // `$contract$...` inner body of a handler with
        // requires/ensures, closure batch 12): they live on
        // the state impl beside the handlers but are not
        // messages, so no variant/handle method is generated
        // for them.
        let mut hidden_methods: Vec<FnDecl> = Vec::new();
        while *self.peek() != Tok::RBrace {
            let member_fields = fields.len();
            let member_methods = methods.len();
            let manns = self.parse_annotations()?;
            if matches!(self.peek(), Tok::Fn | Tok::Async)
                || self.at_generator_decl()
                || self.at_lazy_generator_decl()
                || self.at_fn_modifier_decl()
            {
                if !manns.is_empty() {
                    return Err(Diagnostic::new(
                        manns[0].span,
                        "E205",
                        "annotations are not supported on actor methods",
                    ));
                }
                let saved_actor = self.in_actor;
                self.in_actor = true;
                let parsed = self.parse_fn(Some(&state_name), Vec::new(), false);
                self.in_actor = saved_actor;
                let (method, _meta, extra_methods) = parsed?;
                methods.push(method);
                hidden_methods.extend(extra_methods);
            } else if self.at_property_decl() {
                return Err(Diagnostic::new(
                    self.span(),
                    "E002",
                    "an actor cannot declare a computed property (`get`/`set`); write a handler method instead",
                ));
            } else {
                if !manns.is_empty() {
                    return Err(Diagnostic::new(
                        manns[0].span,
                        "E205",
                        "annotations are not supported on actor fields",
                    ));
                }
                let (fname, fspan) = self.ident()?;
                self.expect(&Tok::Colon, "`:`")?;
                let ty = self.parse_type()?;
                fields.push((fname, ty, fspan));
                self.eat(&Tok::Comma);
            }
            let end = self.prev_span();
            if fields.len() > member_fields {
                let f = fields.last_mut().unwrap();
                f.2 = f.2.with_end(end);
            }
            if methods.len() > member_methods {
                let m = methods.last_mut().unwrap();
                m.span = m.span.with_end(end);
            }
        }
        self.expect(&Tok::RBrace, "`}`")?;

        // ---- validate fields and handlers ----
        for (i, (fname, _, fspan)) in fields.iter().enumerate() {
            if fname == "self" {
                return Err(Diagnostic::new(
                    *fspan,
                    "E002",
                    "an actor field cannot be named `self`",
                ));
            }
            if fields[..i].iter().any(|(n, _, _)| n == fname) {
                return Err(Diagnostic::new(
                    *fspan,
                    "E002",
                    format!("duplicate field `{fname}` in actor `{name}`"),
                ));
            }
        }
        const RESERVED: &[&str] = &[
            "spawn",
            "stop",
            "is_stopped",
            "mailbox_len",
            "mailbox_capacity",
            "brutal_kill",
            "failure_message",
        ];
        for (i, method) in methods.iter().enumerate() {
            if RESERVED.contains(&method.name.as_str()) {
                return Err(Diagnostic::new(
                    method.span,
                    "E002",
                    format!(
                        "`{}` is generated for every actor handle; rename this handler",
                        method.name
                    ),
                ));
            }
            if methods[..i].iter().any(|m| m.name == method.name) {
                return Err(Diagnostic::new(
                    method.span,
                    "E002",
                    format!("duplicate method `{}` in actor `{name}`", method.name),
                ));
            }
            // `try_<handler>`, `<handler>_timeout` and
            // `<handler>_cancellable` are generated on the handle.
            if methods.iter().any(|m| {
                m.name != method.name
                    && (method.name == format!("try_{}", m.name)
                        || method.name == format!("{}_timeout", m.name)
                        || method.name == format!("{}_cancellable", m.name))
            }) {
                return Err(Diagnostic::new(
                    method.span,
                    "E002",
                    format!(
                        "`{}` is generated for another actor handler; rename this handler",
                        method.name
                    ),
                ));
            }
            if !method.type_params.is_empty() {
                return Err(Diagnostic::new(
                    method.span,
                    "E002",
                    "generic actor methods are not supported; the mailbox message type must be concrete",
                ));
            }
            // Closure67-a: a variadic handler used to slip
            // through as a `List<T>` parameter and then fail
            // inside the generated handle method with a
            // list-element mismatch. The mailbox message
            // type is fixed, like a trait signature.
            if method.variadic {
                return Err(Diagnostic::new(
                    method.span,
                    "E205",
                    format!(
                        "actor handler `{}` cannot be variadic; the mailbox message type is fixed, so take a `List<T>` parameter instead",
                        method.name
                    ),
                ));
            }
            let receiver_ok = matches!(
                method.params.first(),
                Some((pname, TypeExpr::Ref(_, inner, _), _))
                    if pname == "self"
                        && matches!(&**inner, TypeExpr::Named(n, _) if n == "Self")
            );
            if !receiver_ok {
                return Err(Diagnostic::new(
                    method.span,
                    "E002",
                    format!(
                        "actor method `{}` must take `self: &Self` (read state) or `self: &mut Self` (mutate state) as its first parameter",
                        method.name
                    ),
                ));
            }
            for (pname, pty, pspan) in &method.params[1..] {
                if matches!(pty, TypeExpr::Ref(..)) {
                    return Err(Diagnostic::new(
                        *pspan,
                        "E002",
                        format!(
                            "actor method parameter `{pname}` cannot be a reference: the message crosses to the actor thread, so pass an owned value"
                        ),
                    ));
                }
            }
            if matches!(&method.ret, TypeExpr::Named(n, _) if n == "Never") {
                return Err(Diagnostic::new(
                    method.span,
                    "E002",
                    format!(
                        "actor method `{}` cannot return `Never`: a handler replies with its return value (use `Unit` for a tell message)",
                        method.name
                    ),
                ));
            }
        }
        let is_tell = |m: &FnDecl| matches!(&m.ret, TypeExpr::Named(n, _) if n == "Unit");
        if self.preserve_source {
            // The written form, for the formatter. Validation
            // above (and the normal-parse validation in
            // `parse_program`) has already run.
            return Ok(vec![Item::Actor(ActorDecl {
                name,
                span,
                type_params,
                fields,
                methods,
            })]);
        }

        // ---- message enum ----
        let mut variants: Vec<(String, Vec<TypeExpr>, Span)> =
            vec![("$actor$noop".to_string(), Vec::new(), span)];
        for method in &methods {
            let mut payload: Vec<TypeExpr> = method.params[1..]
                .iter()
                .map(|(_, ty, _)| ty.clone())
                .collect();
            if !is_tell(method) {
                payload.push(TypeExpr::Generic(
                    "Channel".to_string(),
                    vec![method.ret.clone()],
                    span,
                ));
            }
            variants.push((format!("$msg${}", method.name), payload, method.span));
        }

        // ---- handle methods ----
        let self_ref = |span: Span| {
            (
                "self".to_string(),
                TypeExpr::Ref(false, Box::new(named_ty("Self", span)), span),
                span,
            )
        };
        let mailbox = |span: Span| field_ex(name_ex("self", span), "$mailbox", span);
        let mut handle_methods: Vec<FnDecl> = Vec::new();
        for method in &methods {
            let mspan = method.span;
            let mut params = vec![self_ref(mspan)];
            params.extend(method.params[1..].iter().cloned());
            let mut msg_args: Vec<Expr> = method.params[1..]
                .iter()
                .map(|(pname, _, pspan)| name_ex(pname, *pspan))
                .collect();
            let variant = format!("$msg${}", method.name);
            let msg_expr = |args: Vec<Expr>| {
                call_ex(
                    ex(
                        ExprKind::Qualified(vec![msg_name.clone(), variant.clone()]),
                        mspan,
                    ),
                    args,
                    mspan,
                )
            };
            if is_tell(method) {
                let body = Block {
                    stmts: Vec::new(),
                    tail: Some(Box::new(ex(
                        ExprKind::Match(
                            Box::new(method_ex(
                                mailbox(mspan),
                                "send",
                                vec![msg_expr(msg_args)],
                                mspan,
                            )),
                            vec![
                                Arm {
                                    pattern: Pattern::Variant(
                                        "Ok".to_string(),
                                        Pattern::bindings(vec!["$sent".to_string()]),
                                    ),
                                    guard: None,
                                    body: ArmBody::Expr(ex(ExprKind::Bool(true), mspan)),
                                    span: mspan,
                                },
                                Arm {
                                    pattern: Pattern::Variant(
                                        "Err".to_string(),
                                        Pattern::bindings(vec!["$rejected".to_string()]),
                                    ),
                                    guard: None,
                                    body: ArmBody::Expr(ex(ExprKind::Bool(false), mspan)),
                                    span: mspan,
                                },
                            ],
                        ),
                        mspan,
                    ))),
                    span: mspan,
                };
                handle_methods.push(FnDecl {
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
                    name: method.name.clone(),
                    is_async: false,
                    async_postfix: false,
                    is_init: false,
                    span: mspan,
                    type_params: Vec::new(),
                    params,
                    ret: named_ty("Bool", mspan),
                    body,
                });
            } else {
                msg_args.push(name_ex("$reply", mspan));
                let stopped = format!("actor `{name}` stopped before answering `{}`", method.name);
                let panic_stmt = |span: Span| {
                    Stmt::Expr(call_ex(
                        name_ex("panic", span),
                        vec![ex(
                            ExprKind::Unary(UnOp::Ref, Box::new(str_ex(&stopped, span))),
                            span,
                        )],
                        span,
                    ))
                };
                let body = Block {
                    stmts: vec![
                        Stmt::Let {
                            name: "$reply".to_string(),
                            span: mspan,
                            mutable: false,
                            ty: Some(TypeExpr::Generic(
                                "Channel".to_string(),
                                vec![method.ret.clone()],
                                mspan,
                            )),
                            value: call_ex(
                                name_ex("channel", mspan),
                                vec![ex(ExprKind::Int(1), mspan)],
                                mspan,
                            ),
                        },
                        Stmt::Expr(ex(
                            ExprKind::Match(
                                Box::new(method_ex(
                                    mailbox(mspan),
                                    "send",
                                    vec![msg_expr(msg_args)],
                                    mspan,
                                )),
                                vec![
                                    Arm {
                                        pattern: Pattern::Variant(
                                            "Ok".to_string(),
                                            Pattern::bindings(vec!["$sent".to_string()]),
                                        ),
                                        guard: None,
                                        body: ArmBody::Block(Block {
                                            stmts: vec![Stmt::Expr(ex(
                                                ExprKind::Match(
                                                    Box::new(method_ex(
                                                        name_ex("$reply", mspan),
                                                        "recv",
                                                        Vec::new(),
                                                        mspan,
                                                    )),
                                                    vec![
                                                        Arm {
                                                            pattern: Pattern::Variant(
                                                                "Some".to_string(),
                                                                Pattern::bindings(vec![
                                                                    "$value".to_string()
                                                                ]),
                                                            ),
                                                            guard: None,
                                                            body: ArmBody::Block(Block {
                                                                stmts: vec![Stmt::Return(
                                                                    Some(name_ex("$value", mspan)),
                                                                    mspan,
                                                                )],
                                                                tail: None,
                                                                span: mspan,
                                                            }),
                                                            span: mspan,
                                                        },
                                                        Arm {
                                                            pattern: Pattern::Variant(
                                                                "None".to_string(),
                                                                Vec::new(),
                                                            ),
                                                            guard: None,
                                                            body: ArmBody::Block(Block {
                                                                stmts: vec![panic_stmt(mspan)],
                                                                tail: None,
                                                                span: mspan,
                                                            }),
                                                            span: mspan,
                                                        },
                                                    ],
                                                ),
                                                mspan,
                                            ))],
                                            tail: None,
                                            span: mspan,
                                        }),
                                        span: mspan,
                                    },
                                    Arm {
                                        pattern: Pattern::Variant(
                                            "Err".to_string(),
                                            Pattern::bindings(vec!["$rejected".to_string()]),
                                        ),
                                        guard: None,
                                        body: ArmBody::Block(Block {
                                            stmts: vec![panic_stmt(mspan)],
                                            tail: None,
                                            span: mspan,
                                        }),
                                        span: mspan,
                                    },
                                ],
                            ),
                            mspan,
                        )),
                        panic_stmt(mspan),
                    ],
                    tail: None,
                    span: mspan,
                };
                handle_methods.push(FnDecl {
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
                    name: method.name.clone(),
                    is_async: false,
                    async_postfix: false,
                    is_init: false,
                    span: mspan,
                    type_params: Vec::new(),
                    params,
                    ret: method.ret.clone(),
                    body,
                });
            }
        }

        // ---- generated try/timeout/cancellable handle methods ----
        // Tell: `try_<name>(args) -> Bool` (non-blocking enqueue),
        // `<name>_cancellable(args, token) -> Bool`.
        // Ask: `try_<name>(args) -> Option<R>` (None when the
        // mailbox is full or stopped, instead of blocking/panic),
        // `<name>_timeout(args, timeout_ms) -> Option<R>` (one
        // monotonic deadline covering enqueue + reply),
        // `<name>_cancellable(args, token) -> Option<R>`.
        for method in &methods {
            let mspan = method.span;
            let base_params = |extra: Option<(String, TypeExpr, Span)>| {
                let mut params = vec![self_ref(mspan)];
                params.extend(method.params[1..].iter().cloned());
                if let Some(e) = extra {
                    params.push(e);
                }
                params
            };
            let msg_args: Vec<Expr> = method.params[1..]
                .iter()
                .map(|(pname, _, pspan)| name_ex(pname, *pspan))
                .collect();
            let variant = format!("$msg${}", method.name);
            let msg_expr = |args: Vec<Expr>| {
                call_ex(
                    ex(
                        ExprKind::Qualified(vec![msg_name.clone(), variant.clone()]),
                        mspan,
                    ),
                    args,
                    mspan,
                )
            };
            let make_fn = |name: String,
                           params: Vec<(String, TypeExpr, Span)>,
                           ret: TypeExpr,
                           body: Block| FnDecl {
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
                span: mspan,
                type_params: Vec::new(),
                params,
                ret,
                body,
            };
            let bool_match = |send_expr: Expr| Block {
                stmts: Vec::new(),
                tail: Some(Box::new(ex(
                    ExprKind::Match(
                        Box::new(send_expr),
                        vec![
                            Arm {
                                pattern: Pattern::Variant(
                                    "Ok".to_string(),
                                    Pattern::bindings(vec!["$sent".to_string()]),
                                ),
                                guard: None,
                                body: ArmBody::Expr(ex(ExprKind::Bool(true), mspan)),
                                span: mspan,
                            },
                            Arm {
                                pattern: Pattern::Variant(
                                    "Err".to_string(),
                                    Pattern::bindings(vec!["$rejected".to_string()]),
                                ),
                                guard: None,
                                body: ArmBody::Expr(ex(ExprKind::Bool(false), mspan)),
                                span: mspan,
                            },
                        ],
                    ),
                    mspan,
                ))),
                span: mspan,
            };
            if is_tell(method) {
                handle_methods.push(make_fn(
                    format!("try_{}", method.name),
                    base_params(None),
                    named_ty("Bool", mspan),
                    bool_match(method_ex(
                        mailbox(mspan),
                        "try_send",
                        vec![msg_expr(msg_args.clone())],
                        mspan,
                    )),
                ));
                handle_methods.push(make_fn(
                    format!("{}_cancellable", method.name),
                    base_params(Some((
                        "$token".to_string(),
                        named_ty("CancelToken", mspan),
                        mspan,
                    ))),
                    named_ty("Bool", mspan),
                    bool_match(method_ex(
                        mailbox(mspan),
                        "send_cancellable",
                        vec![name_ex("$token", mspan), msg_expr(msg_args.clone())],
                        mspan,
                    )),
                ));
                continue;
            }
            // Ask variants share the reply channel.
            let reply_let = |span: Span| Stmt::Let {
                name: "$reply".to_string(),
                span,
                mutable: false,
                ty: Some(TypeExpr::Generic(
                    "Channel".to_string(),
                    vec![method.ret.clone()],
                    span,
                )),
                value: call_ex(
                    name_ex("channel", span),
                    vec![ex(ExprKind::Int(1), span)],
                    span,
                ),
            };
            let option_ret = TypeExpr::Option(Box::new(method.ret.clone()), mspan);
            let none_expr = || {
                ex(
                    ExprKind::Qualified(vec!["Option".to_string(), "None".to_string()]),
                    mspan,
                )
            };
            let return_none = || Stmt::Return(Some(none_expr()), mspan);
            // try_<name>: non-blocking enqueue, then wait for reply.
            {
                let mut args = msg_args.clone();
                args.push(name_ex("$reply", mspan));
                let body = Block {
                    stmts: vec![
                        reply_let(mspan),
                        Stmt::Expr(ex(
                            ExprKind::Match(
                                Box::new(method_ex(
                                    mailbox(mspan),
                                    "try_send",
                                    vec![msg_expr(args)],
                                    mspan,
                                )),
                                vec![
                                    Arm {
                                        pattern: Pattern::Variant(
                                            "Ok".to_string(),
                                            Pattern::bindings(vec!["$sent".to_string()]),
                                        ),
                                        guard: None,
                                        body: ArmBody::Block(Block {
                                            stmts: vec![Stmt::Return(
                                                Some(method_ex(
                                                    name_ex("$reply", mspan),
                                                    "recv",
                                                    Vec::new(),
                                                    mspan,
                                                )),
                                                mspan,
                                            )],
                                            tail: None,
                                            span: mspan,
                                        }),
                                        span: mspan,
                                    },
                                    Arm {
                                        pattern: Pattern::Variant(
                                            "Err".to_string(),
                                            Pattern::bindings(vec!["$rejected".to_string()]),
                                        ),
                                        guard: None,
                                        body: ArmBody::Block(Block {
                                            stmts: vec![return_none()],
                                            tail: None,
                                            span: mspan,
                                        }),
                                        span: mspan,
                                    },
                                ],
                            ),
                            mspan,
                        )),
                        return_none(),
                    ],
                    tail: None,
                    span: mspan,
                };
                handle_methods.push(make_fn(
                    format!("try_{}", method.name),
                    base_params(None),
                    option_ret.clone(),
                    body,
                ));
            }
            // <name>_cancellable: cancellable enqueue + reply wait.
            {
                let mut args = msg_args.clone();
                args.push(name_ex("$reply", mspan));
                let body = Block {
                    stmts: vec![
                        reply_let(mspan),
                        Stmt::Expr(ex(
                            ExprKind::Match(
                                Box::new(method_ex(
                                    mailbox(mspan),
                                    "send_cancellable",
                                    vec![name_ex("$token", mspan), msg_expr(args)],
                                    mspan,
                                )),
                                vec![
                                    Arm {
                                        pattern: Pattern::Variant(
                                            "Ok".to_string(),
                                            Pattern::bindings(vec!["$sent".to_string()]),
                                        ),
                                        guard: None,
                                        body: ArmBody::Block(Block {
                                            stmts: vec![Stmt::Return(
                                                Some(method_ex(
                                                    name_ex("$reply", mspan),
                                                    "recv_cancellable",
                                                    vec![name_ex("$token", mspan)],
                                                    mspan,
                                                )),
                                                mspan,
                                            )],
                                            tail: None,
                                            span: mspan,
                                        }),
                                        span: mspan,
                                    },
                                    Arm {
                                        pattern: Pattern::Variant(
                                            "Err".to_string(),
                                            Pattern::bindings(vec!["$rejected".to_string()]),
                                        ),
                                        guard: None,
                                        body: ArmBody::Block(Block {
                                            stmts: vec![return_none()],
                                            tail: None,
                                            span: mspan,
                                        }),
                                        span: mspan,
                                    },
                                ],
                            ),
                            mspan,
                        )),
                        return_none(),
                    ],
                    tail: None,
                    span: mspan,
                };
                handle_methods.push(make_fn(
                    format!("{}_cancellable", method.name),
                    base_params(Some((
                        "$token".to_string(),
                        named_ty("CancelToken", mspan),
                        mspan,
                    ))),
                    option_ret.clone(),
                    body,
                ));
            }
            // <name>_timeout: one monotonic deadline for both the
            // enqueue (select send arm) and the reply (select recv).
            {
                let mut args = msg_args.clone();
                args.push(name_ex("$reply", mspan));
                let remaining = |name: &str| Stmt::Let {
                    name: name.to_string(),
                    span: mspan,
                    mutable: false,
                    ty: None,
                    value: ex(
                        ExprKind::Binary(
                            BinOp::Sub,
                            Box::new(name_ex("$deadline", mspan)),
                            Box::new(call_ex(name_ex("monotonic_ms", mspan), Vec::new(), mspan)),
                        ),
                        mspan,
                    ),
                };
                let select_send = ex(
                    ExprKind::Select(vec![
                        SelectArm {
                            kind: SelectArmKind::Send {
                                binding: Some("$sent".to_string()),
                                channel: mailbox(mspan),
                                value: msg_expr(args),
                            },
                            body: Block {
                                stmts: vec![Stmt::Expr(ex(
                                    ExprKind::Match(
                                        Box::new(name_ex("$sent", mspan)),
                                        vec![
                                            Arm {
                                                pattern: Pattern::Variant(
                                                    "Ok".to_string(),
                                                    Pattern::bindings(vec!["$ok".to_string()]),
                                                ),
                                                guard: None,
                                                body: ArmBody::Block(Block {
                                                    stmts: Vec::new(),
                                                    tail: None,
                                                    span: mspan,
                                                }),
                                                span: mspan,
                                            },
                                            Arm {
                                                pattern: Pattern::Variant(
                                                    "Err".to_string(),
                                                    Pattern::bindings(
                                                        vec!["$rejected".to_string()],
                                                    ),
                                                ),
                                                guard: None,
                                                body: ArmBody::Block(Block {
                                                    stmts: vec![return_none()],
                                                    tail: None,
                                                    span: mspan,
                                                }),
                                                span: mspan,
                                            },
                                        ],
                                    ),
                                    mspan,
                                ))],
                                tail: None,
                                span: mspan,
                            },
                            span: mspan,
                        },
                        SelectArm {
                            kind: SelectArmKind::Timeout(name_ex("$remaining1", mspan)),
                            body: Block {
                                stmts: vec![return_none()],
                                tail: None,
                                span: mspan,
                            },
                            span: mspan,
                        },
                    ]),
                    mspan,
                );
                let select_recv = ex(
                    ExprKind::Select(vec![
                        SelectArm {
                            kind: SelectArmKind::Recv {
                                binding: Some("$answer".to_string()),
                                channel: name_ex("$reply", mspan),
                            },
                            body: Block {
                                stmts: vec![Stmt::Return(Some(name_ex("$answer", mspan)), mspan)],
                                tail: None,
                                span: mspan,
                            },
                            span: mspan,
                        },
                        SelectArm {
                            kind: SelectArmKind::Timeout(name_ex("$remaining2", mspan)),
                            body: Block {
                                stmts: vec![return_none()],
                                tail: None,
                                span: mspan,
                            },
                            span: mspan,
                        },
                    ]),
                    mspan,
                );
                let body = Block {
                    stmts: vec![
                        reply_let(mspan),
                        Stmt::Let {
                            name: "$deadline".to_string(),
                            span: mspan,
                            mutable: false,
                            ty: None,
                            value: ex(
                                ExprKind::Binary(
                                    BinOp::Add,
                                    Box::new(call_ex(
                                        name_ex("monotonic_ms", mspan),
                                        Vec::new(),
                                        mspan,
                                    )),
                                    Box::new(name_ex("$timeout_ms", mspan)),
                                ),
                                mspan,
                            ),
                        },
                        remaining("$remaining1"),
                        Stmt::Expr(select_send),
                        remaining("$remaining2"),
                        Stmt::Expr(select_recv),
                        return_none(),
                    ],
                    tail: None,
                    span: mspan,
                };
                handle_methods.push(make_fn(
                    format!("{}_timeout", method.name),
                    base_params(Some((
                        "$timeout_ms".to_string(),
                        named_ty("Int", mspan),
                        mspan,
                    ))),
                    option_ret.clone(),
                    body,
                ));
            }
        }

        // Lifecycle methods on the handle.
        for (lname, channel_method, ret_name) in [
            ("stop", "close", "Bool"),
            ("is_stopped", "is_closed", "Bool"),
            ("mailbox_len", "len", "Int"),
            ("mailbox_capacity", "capacity", "Int"),
        ] {
            handle_methods.push(FnDecl {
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
                name: lname.to_string(),
                is_async: false,
                async_postfix: false,
                is_init: false,
                span,
                type_params: Vec::new(),
                params: vec![self_ref(span)],
                ret: named_ty(ret_name, span),
                body: Block {
                    stmts: Vec::new(),
                    tail: Some(Box::new(method_ex(
                        mailbox(span),
                        channel_method,
                        Vec::new(),
                        span,
                    ))),
                    span,
                },
            });
        }
        // `brutal_kill() -> Bool`: request immediate actor
        // death at the next safepoint (closure batch 27-a);
        // the mailbox close wakes an idle actor at once.
        // `failure_message() -> String`: the panic message
        // (or "brutal_kill") that killed the actor, "" while
        // it is alive or after a graceful stop.
        for (lname, ret_name, body) in [
            (
                "brutal_kill",
                "Bool",
                Block {
                    stmts: vec![
                        Stmt::Let {
                            name: "$killed".to_string(),
                            span,
                            mutable: false,
                            ty: None,
                            value: call_ex(
                                name_ex("__yev_recover_kill", span),
                                vec![field_ex(name_ex("self", span), "$control", span)],
                                span,
                            ),
                        },
                        Stmt::Expr(method_ex(mailbox(span), "close", Vec::new(), span)),
                    ],
                    tail: Some(Box::new(name_ex("$killed", span))),
                    span,
                },
            ),
            (
                "failure_message",
                "String",
                Block {
                    stmts: Vec::new(),
                    tail: Some(Box::new(call_ex(
                        name_ex("__yev_recover_message", span),
                        vec![field_ex(name_ex("self", span), "$control", span)],
                        span,
                    ))),
                    span,
                },
            ),
        ] {
            handle_methods.push(FnDecl {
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
                name: lname.to_string(),
                is_async: false,
                async_postfix: false,
                is_init: false,
                span,
                type_params: Vec::new(),
                params: vec![self_ref(span)],
                ret: named_ty(ret_name, span),
                body,
            });
        }
        // Associated `spawn(capacity, field...) -> (Name, Task<State>)`.
        let mut spawn_params: Vec<(String, TypeExpr, Span)> =
            vec![("$capacity".to_string(), named_ty("Int", span), span)];
        spawn_params.extend(fields.iter().cloned());
        let state_lit = ex(
            ExprKind::StructLit(
                state_name.clone(),
                fields
                    .iter()
                    .map(|(fname, _, fspan)| (fname.clone(), name_ex(fname, *fspan), *fspan))
                    .collect(),
            ),
            span,
        );
        handle_methods.push(FnDecl {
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
            name: "spawn".to_string(),
            is_async: false,
            async_postfix: false,
            is_init: false,
            span,
            type_params: Vec::new(),
            params: spawn_params,
            ret: TypeExpr::Tuple(
                vec![
                    applied_ty(&name, &type_params, span),
                    TypeExpr::Generic(
                        "Task".to_string(),
                        vec![applied_ty(&state_name, &type_params, span)],
                        span,
                    ),
                ],
                span,
            ),
            body: Block {
                stmts: vec![
                    Stmt::Let {
                        name: "$mailbox".to_string(),
                        span,
                        mutable: false,
                        ty: Some(TypeExpr::Generic(
                            "Channel".to_string(),
                            vec![applied_ty(&msg_name, &type_params, span)],
                            span,
                        )),
                        value: call_ex(
                            name_ex("channel", span),
                            vec![name_ex("$capacity", span)],
                            span,
                        ),
                    },
                    Stmt::Let {
                        name: "$control".to_string(),
                        span,
                        mutable: false,
                        ty: None,
                        value: call_ex(name_ex("__yev_recover_new", span), Vec::new(), span),
                    },
                    Stmt::Let {
                        name: "$state".to_string(),
                        span,
                        mutable: false,
                        ty: Some(applied_ty(&state_name, &type_params, span)),
                        value: state_lit,
                    },
                    Stmt::Let {
                        name: "$task".to_string(),
                        span,
                        mutable: false,
                        ty: None,
                        value: call_ex(
                            name_ex("spawn", span),
                            vec![ex(
                                ExprKind::Lambda {
                                    params: Vec::new(),
                                    ret: Some(applied_ty(&state_name, &type_params, span)),
                                    body: Box::new(ex(
                                        ExprKind::Block(Block {
                                            stmts: Vec::new(),
                                            tail: Some(Box::new(call_ex(
                                                name_ex(&run_name, span),
                                                vec![
                                                    name_ex("$state", span),
                                                    name_ex("$mailbox", span),
                                                    name_ex("$control", span),
                                                ],
                                                span,
                                            ))),
                                            span,
                                        }),
                                        span,
                                    )),
                                },
                                span,
                            )],
                            span,
                        ),
                    },
                    Stmt::Return(
                        Some(ex(
                            ExprKind::TupleLit(vec![
                                ex(
                                    ExprKind::StructLit(
                                        name.clone(),
                                        vec![
                                            (
                                                "$mailbox".to_string(),
                                                name_ex("$mailbox", span),
                                                span,
                                            ),
                                            (
                                                "$control".to_string(),
                                                name_ex("$control", span),
                                                span,
                                            ),
                                        ],
                                    ),
                                    span,
                                ),
                                name_ex("$task", span),
                            ]),
                            span,
                        )),
                        span,
                    ),
                ],
                tail: None,
                span,
            },
        });

        // ---- actor loop ----
        let mut arms: Vec<Arm> = vec![Arm {
            pattern: Pattern::Variant("$actor$noop".to_string(), Vec::new()),
            guard: None,
            body: ArmBody::Block(Block {
                stmts: Vec::new(),
                tail: None,
                span,
            }),
            span,
        }];
        for method in &methods {
            let mspan = method.span;
            let mut bindings: Vec<String> = (0..method.params.len() - 1)
                .map(|i| format!("$arg{i}"))
                .collect();
            let call_args: Vec<Expr> = bindings.iter().map(|b| name_ex(b, mspan)).collect();
            let handler_call =
                method_ex(name_ex("$current", mspan), &method.name, call_args, mspan);
            let arm_stmts = if is_tell(method) {
                vec![Stmt::Expr(handler_call)]
            } else {
                bindings.push("$reply".to_string());
                vec![
                    Stmt::Expr(call_ex(
                        name_ex("__yev_recover_set_reply", mspan),
                        vec![name_ex("$control", mspan), name_ex("$reply", mspan)],
                        mspan,
                    )),
                    Stmt::Expr(method_ex(
                        name_ex("$reply", mspan),
                        "send",
                        vec![handler_call],
                        mspan,
                    )),
                    Stmt::Expr(call_ex(
                        name_ex("__yev_recover_set_reply", mspan),
                        vec![name_ex("$control", mspan), ex(ExprKind::Int(0), mspan)],
                        mspan,
                    )),
                ]
            };
            arms.push(Arm {
                pattern: Pattern::Variant(
                    format!("$msg${}", method.name),
                    Pattern::bindings(bindings),
                ),
                guard: None,
                body: ArmBody::Block(Block {
                    stmts: arm_stmts,
                    tail: None,
                    span: mspan,
                }),
                span: mspan,
            });
        }
        // Arms that close a queued ask's reply channel when
        // the actor dies with messages still in the mailbox,
        // so queued askers wake instead of blocking forever.
        let mut close_arms: Vec<Arm> = vec![Arm {
            pattern: Pattern::Variant("$actor$noop".to_string(), Vec::new()),
            guard: None,
            body: ArmBody::Block(Block {
                stmts: Vec::new(),
                tail: None,
                span,
            }),
            span,
        }];
        for method in &methods {
            let mspan = method.span;
            let mut bindings: Vec<String> = (0..method.params.len() - 1)
                .map(|i| format!("$arg{i}"))
                .collect();
            let arm_stmts = if is_tell(method) {
                Vec::new()
            } else {
                bindings.push("$reply".to_string());
                vec![Stmt::Expr(method_ex(
                    name_ex("$reply", mspan),
                    "close",
                    Vec::new(),
                    mspan,
                ))]
            };
            close_arms.push(Arm {
                pattern: Pattern::Variant(
                    format!("$msg${}", method.name),
                    Pattern::bindings(bindings),
                ),
                guard: None,
                body: ArmBody::Block(Block {
                    stmts: arm_stmts,
                    tail: None,
                    span: mspan,
                }),
                span: mspan,
            });
        }
        let run_fn = FnDecl {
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
            name: run_name,
            is_async: false,
            async_postfix: false,
            is_init: false,
            span,
            type_params: type_params.iter().map(|n| (n.clone(), None)).collect(),
            params: vec![
                (
                    "$state".to_string(),
                    applied_ty(&state_name, &type_params, span),
                    span,
                ),
                (
                    "$mailbox".to_string(),
                    TypeExpr::Generic(
                        "Channel".to_string(),
                        vec![applied_ty(&msg_name, &type_params, span)],
                        span,
                    ),
                    span,
                ),
                ("$control".to_string(), named_ty("Int", span), span),
            ],
            ret: applied_ty(&state_name, &type_params, span),
            body: Block {
                stmts: vec![
                    Stmt::Let {
                        name: "$current".to_string(),
                        span,
                        mutable: true,
                        ty: None,
                        value: name_ex("$state", span),
                    },
                    Stmt::Let {
                        name: "$dead".to_string(),
                        span,
                        mutable: true,
                        ty: None,
                        value: ex(ExprKind::Bool(false), span),
                    },
                    // Arm the recover control each iteration:
                    // a handler panic (code 1) or brutal_kill
                    // safepoint (code 2) longjmps back here
                    // with $current holding the state as the
                    // handler left it, instead of exiting the
                    // process (closure batch 27-a).
                    Stmt::While {
                        is_loop: false,
                        invariants: Vec::new(),
                        variant: None,
                        cond: ex(ExprKind::Bool(true), span),
                        body: Block {
                            stmts: vec![
                                Stmt::Let {
                                    name: "$code".to_string(),
                                    span,
                                    mutable: false,
                                    ty: None,
                                    value: call_ex(
                                        name_ex("__yev_recover_arm", span),
                                        vec![name_ex("$control", span)],
                                        span,
                                    ),
                                },
                                Stmt::If {
                                    cond: ex(
                                        ExprKind::Binary(
                                            BinOp::NotEq,
                                            Box::new(name_ex("$code", span)),
                                            Box::new(ex(ExprKind::Int(0), span)),
                                        ),
                                        span,
                                    ),
                                    then: Block {
                                        stmts: vec![
                                            Stmt::Assign {
                                                place: name_ex("$dead", span),
                                                value: ex(ExprKind::Bool(true), span),
                                                span,
                                                compound: None,
                                            },
                                            Stmt::Break(None, span),
                                        ],
                                        tail: None,
                                        span,
                                    },
                                    els: None,
                                    span,
                                },
                                Stmt::Expr(ex(
                                    ExprKind::Match(
                                        Box::new(method_ex(
                                            name_ex("$mailbox", span),
                                            "recv",
                                            Vec::new(),
                                            span,
                                        )),
                                        vec![
                                            Arm {
                                                pattern: Pattern::Variant(
                                                    "Some".to_string(),
                                                    Pattern::bindings(vec!["$msg".to_string()]),
                                                ),
                                                guard: None,
                                                body: ArmBody::Block(Block {
                                                    stmts: vec![Stmt::Expr(ex(
                                                        ExprKind::Match(
                                                            Box::new(name_ex("$msg", span)),
                                                            arms,
                                                        ),
                                                        span,
                                                    ))],
                                                    tail: None,
                                                    span,
                                                }),
                                                span,
                                            },
                                            Arm {
                                                pattern: Pattern::Variant(
                                                    "None".to_string(),
                                                    Vec::new(),
                                                ),
                                                guard: None,
                                                body: ArmBody::Block(Block {
                                                    stmts: vec![Stmt::Break(None, span)],
                                                    tail: None,
                                                    span,
                                                }),
                                                span,
                                            },
                                        ],
                                    ),
                                    span,
                                )),
                            ],
                            tail: None,
                            span,
                        },
                        span,
                        label: None,
                    },
                    Stmt::Expr(call_ex(
                        name_ex("__yev_recover_disarm", span),
                        vec![name_ex("$control", span)],
                        span,
                    )),
                    // Death path (panic, brutal_kill safepoint,
                    // or brutal_kill while idle in recv, which
                    // the mailbox close wakes with a recorded
                    // message): close the mailbox first so no
                    // new message can enqueue, close the
                    // in-flight ask reply, then drain queued
                    // asks closing their replies. Queued tells
                    // are dropped, as with Erlang's kill.
                    Stmt::If {
                        cond: ex(
                            ExprKind::Binary(
                                BinOp::Or,
                                Box::new(name_ex("$dead", span)),
                                Box::new(ex(
                                    ExprKind::Binary(
                                        BinOp::NotEq,
                                        Box::new(call_ex(
                                            name_ex("__yev_recover_message", span),
                                            vec![name_ex("$control", span)],
                                            span,
                                        )),
                                        Box::new(str_ex("", span)),
                                    ),
                                    span,
                                )),
                            ),
                            span,
                        ),
                        then: Block {
                            stmts: vec![
                                Stmt::Expr(method_ex(
                                    name_ex("$mailbox", span),
                                    "close",
                                    Vec::new(),
                                    span,
                                )),
                                Stmt::Expr(call_ex(
                                    name_ex("__yev_recover_close_reply", span),
                                    vec![name_ex("$control", span)],
                                    span,
                                )),
                                Stmt::Let {
                                    name: "$draining".to_string(),
                                    span,
                                    mutable: true,
                                    ty: None,
                                    value: ex(ExprKind::Bool(true), span),
                                },
                                Stmt::While {
                                    is_loop: false,
                                    invariants: Vec::new(),
                                    variant: None,
                                    cond: name_ex("$draining", span),
                                    body: Block {
                                        stmts: vec![Stmt::Expr(ex(
                                            ExprKind::Match(
                                                Box::new(method_ex(
                                                    name_ex("$mailbox", span),
                                                    "try_recv",
                                                    Vec::new(),
                                                    span,
                                                )),
                                                vec![
                                                    Arm {
                                                        pattern: Pattern::Variant(
                                                            "Some".to_string(),
                                                            Pattern::bindings(vec![
                                                                "$queued".to_string()
                                                            ]),
                                                        ),
                                                        guard: None,
                                                        body: ArmBody::Block(Block {
                                                            stmts: vec![Stmt::Expr(ex(
                                                                ExprKind::Match(
                                                                    Box::new(name_ex(
                                                                        "$queued", span,
                                                                    )),
                                                                    close_arms,
                                                                ),
                                                                span,
                                                            ))],
                                                            tail: None,
                                                            span,
                                                        }),
                                                        span,
                                                    },
                                                    Arm {
                                                        pattern: Pattern::Variant(
                                                            "None".to_string(),
                                                            Vec::new(),
                                                        ),
                                                        guard: None,
                                                        body: ArmBody::Block(Block {
                                                            stmts: vec![Stmt::Assign {
                                                                place: name_ex("$draining", span),
                                                                value: ex(
                                                                    ExprKind::Bool(false),
                                                                    span,
                                                                ),
                                                                span,
                                                                compound: None,
                                                            }],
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
                                    span,
                                    label: None,
                                },
                            ],
                            tail: None,
                            span,
                        },
                        els: None,
                        span,
                    },
                ],
                tail: Some(Box::new(name_ex("$current", span))),
                span,
            },
        };

        methods.extend(hidden_methods);
        Ok(vec![
            Item::Struct(StructDecl {
                derives: Vec::new(),
                annotations: Vec::new(),
                name: state_name.clone(),
                span,
                type_params: type_params.clone(),
                fields,
                special_fields: Vec::new(),
                member_annotations: Vec::new(),
            }),
            Item::Enum(EnumDecl {
                derives: Vec::new(),
                annotations: Vec::new(),
                name: msg_name.clone(),
                span,
                type_params: type_params.clone(),
                variants,
                member_annotations: Vec::new(),
            }),
            Item::Struct(StructDecl {
                derives: Vec::new(),
                annotations: Vec::new(),
                name: name.clone(),
                span,
                type_params: type_params.clone(),
                fields: vec![
                    (
                        "$mailbox".to_string(),
                        TypeExpr::Generic(
                            "Channel".to_string(),
                            vec![applied_ty(&msg_name, &type_params, span)],
                            span,
                        ),
                        span,
                    ),
                    ("$control".to_string(), named_ty("Int", span), span),
                ],
                special_fields: Vec::new(),
                member_annotations: Vec::new(),
            }),
            Item::Impl(ImplDecl {
                type_name: state_name,
                trait_name: None,
                span,
                methods,
                companion: false,
                companion_statics: Vec::new(),
                assoc_types: Vec::new(),
                type_args: Vec::new(),
                type_arg_bounds: Vec::new(),
                trait_args: Vec::new(),
            }),
            Item::Impl(ImplDecl {
                type_name: name,
                trait_name: None,
                span,
                methods: handle_methods,
                companion: false,
                companion_statics: Vec::new(),
                assoc_types: Vec::new(),
                type_args: Vec::new(),
                type_arg_bounds: Vec::new(),
                trait_args: Vec::new(),
            }),
            Item::Fn(run_fn),
        ])
    }

    /// After `import` / `pub import`: `"path"`, optionally
    /// `as alias`, `{a, b as c}`, and/or `if cfg`, then `;`.
    fn parse_import_tail(&mut self, span: Span, reexport: bool) -> PResult<Vec<Item>> {
        let path = match self.peek().clone() {
            Tok::Str(path) => {
                self.bump();
                path
            }
            _ => return Err(self.err_expected("import path string")),
        };
        let mut kind = if reexport {
            ImportKind::Reexport
        } else {
            ImportKind::All
        };
        if self.eat_ident("as") {
            // Closure23: the alias may be hyphenated
            // (`as core-lib`), matching a hyphenated
            // package qualifier; stored as written.
            let (mut alias, _) = self.ident()?;
            while *self.peek() == Tok::Minus && matches!(self.peek2(), Tok::Ident(_)) {
                self.bump(); // `-`
                let (segment, _) = self.ident()?;
                alias.push('-');
                alias.push_str(&segment);
            }
            kind = if reexport {
                ImportKind::ReexportAlias(alias)
            } else {
                ImportKind::Alias(alias)
            };
        } else if self.eat(&Tok::LBrace) {
            let mut names = Vec::new();
            loop {
                // Closure23r2: a rename may be hyphenated
                // (`{ foo as my-foo }`), like a hyphenated
                // alias; the original name may be too (a
                // declaration reached under a hyphenated
                // name). Stored as written; usages are
                // written without spaces (`my-foo()`).
                let (mut name, _) = self.ident()?;
                while *self.peek() == Tok::Minus && matches!(self.peek2(), Tok::Ident(_)) {
                    self.bump(); // `-`
                    let (segment, _) = self.ident()?;
                    name.push('-');
                    name.push_str(&segment);
                }
                let alias = if self.eat_ident("as") {
                    let (mut alias, _) = self.ident()?;
                    while *self.peek() == Tok::Minus && matches!(self.peek2(), Tok::Ident(_)) {
                        self.bump(); // `-`
                        let (segment, _) = self.ident()?;
                        alias.push('-');
                        alias.push_str(&segment);
                    }
                    Some(alias)
                } else {
                    None
                };
                names.push((name, alias));
                if !self.eat(&Tok::Comma) {
                    break;
                }
                if *self.peek() == Tok::RBrace {
                    break;
                }
            }
            self.expect(&Tok::RBrace, "`}`")?;
            kind = if reexport {
                ImportKind::ReexportNames(names)
            } else {
                ImportKind::Names(names)
            };
        }
        let cfg = if self.eat(&Tok::If) {
            let neg = self.eat(&Tok::Bang);
            let (name, nspan) = self.ident()?;
            if !matches!(
                name.as_str(),
                "linux" | "macos" | "windows" | "android" | "ios" | "unix" | "debug" | "release"
            ) {
                return Err(Diagnostic::new(
                    nspan,
                    "E002",
                    format!("unknown import condition `{name}`; use linux/macos/windows/android/ios/unix/debug/release"),
                ));
            }
            Some(if neg { format!("!{name}") } else { name })
        } else {
            None
        };
        self.expect(&Tok::Semi, "`;`")?;
        Ok(vec![Item::Import(path, span, kind, cfg)])
    }

    fn parse_item(&mut self, anns: Vec<Annotation>) -> PResult<Vec<Item>> {
        match self.peek() {
            Tok::Import => {
                reject_annotations(&anns, "an `import`")?;
                let span = self.bump().span;
                self.parse_import_tail(span, false)
            }
            Tok::Ident(kw) if kw == "pub" && matches!(self.peek2(), Tok::Import) => {
                reject_annotations(&anns, "an `import`")?;
                let span = self.bump().span; // `pub`
                self.bump(); // `import`
                self.parse_import_tail(span, true)
            }
            Tok::Fn | Tok::Async => {
                let (decl, meta, extra) = self.parse_fn(None, anns, false)?;
                let mut items = vec![Item::Fn(decl)];
                for inner in extra {
                    items.push(Item::Fn(inner));
                }
                items.extend(meta);
                Ok(items)
            }
            Tok::Struct => self.parse_struct(anns),
            Tok::Enum => self.parse_enum(anns),
            Tok::Const => self.parse_const(anns),
            Tok::Impl => {
                reject_annotations(&anns, "an `impl` block (annotate its methods)")?;
                self.parse_impl()
            }
            Tok::Trait | Tok::Interface => {
                // Closure16-e: `@deprecated` on a trait.
                for ann in &anns {
                    if ann.name != "deprecated" {
                        return Err(Diagnostic::new(
                            ann.span,
                            "E205",
                            format!(
                                "`@{}` cannot annotate a `trait`; only `@deprecated(...)` applies here",
                                ann.name
                            ),
                        ));
                    }
                }
                let decl = self.parse_trait(anns.clone())?;
                let mut items = vec![Item::Trait(decl.clone())];
                if !self.preserve_source {
                    items.extend(deprecated_type_items(&anns, &decl.name)?);
                    // Closure28-c: trait-method
                    // annotations record under
                    // `Trait$method`, the key dyn/bound
                    // dispatch already enforces.
                    // `@allow(deprecated)` has no body
                    // to exempt here, so it is refused.
                    for m in &decl.methods {
                        for ann in &m.annotations {
                            if ann.name == "allow" {
                                return Err(Diagnostic::new(
                                    ann.span,
                                    "E205",
                                    "`@allow(deprecated)` cannot annotate a trait method; annotate the calling function",
                                ));
                            }
                        }
                        items.extend(fn_annotation_items(
                            &m.annotations,
                            &format!("{}${}", decl.name, m.name),
                            &m.name,
                        )?);
                    }
                } else {
                    // Formatter validation still rejects
                    // unknown/misplaced annotations.
                    for m in &decl.methods {
                        let _ = fn_annotation_items(
                            &m.annotations,
                            &format!("{}${}", decl.name, m.name),
                            &m.name,
                        )?;
                    }
                }
                Ok(items)
            }
            Tok::Type => {
                for ann in &anns {
                    if ann.name != "deprecated" {
                        return Err(Diagnostic::new(
                            ann.span,
                            "E205",
                            format!(
                                "`@{}` cannot annotate a type alias; only `@deprecated(...)` applies here",
                                ann.name
                            ),
                        ));
                    }
                }
                let decl = self.parse_type_alias(anns.clone())?;
                let mut items = vec![Item::TypeAlias(decl.clone())];
                if !self.preserve_source {
                    items.extend(deprecated_type_items(&anns, &decl.name)?);
                }
                Ok(items)
            }
            Tok::Ident(kw) if kw == "extension" => {
                reject_annotations(&anns, "an `extension` block (annotate its methods)")?;
                self.parse_extension()
            }
            Tok::Ident(kw) if kw == "companion" => {
                reject_annotations(&anns, "a `companion` block (annotate its methods)")?;
                self.parse_companion()
            }
            Tok::Ident(kw) if kw == "record" => self.parse_record(anns),
            Tok::Ident(kw) if kw == "union" => self.parse_union(anns),
            _ => Err(self.err_expected(
                "`fn`, `async fn`, `generator fn`, `lazy generator fn`, `actor`, `struct`, `enum`, `class`, `record`, `union`, `extension`, `const`, `impl`, `type`, `macro` or `import`",
            )),
        }
    }

    /// A trait bound / trait use name, with optional type
    /// arguments encoded `Converter$Int` (generic traits).
    /// In a source-preserving (formatter) parse the use is
    /// stored in display form (`Converter<List<Int>>`,
    /// closure23 stage 9): the `$`-encoding is lossy for
    /// nested generic / tuple / fn / `Result` / `&mut`
    /// arguments, so formatting from it corrupted the use
    /// (`Sized<Box, Int>`, or a `Debug` dump for `Result`).
    /// A preserving parse never reaches the checker, so the
    /// checker's encoded identity is unchanged.
    fn parse_trait_use(&mut self) -> PResult<(String, Span)> {
        let (name, args, assoc, span) = self.parse_trait_use_parts()?;
        if let Some((aname, _, aspan)) = assoc.first() {
            return Err(Diagnostic::new(
                *aspan,
                "E002",
                format!(
                    "associated-type binding `{aname} = ...` is only supported in `dyn Trait<...>`, in a supertrait (`trait B: Trait<{aname} = ...>`), and in a bound (`T: Trait<{aname} = ...>`), not in an `impl` header or `implements` list"
                ),
            ));
        }
        Ok((self.encode_trait_use(name, &args), span))
    }

    /// Closure30-a: a bound trait use, which may carry
    /// associated-type bindings (`T: Iter<Item = Int>`,
    /// `T: Conv<Int, Out = String>`). The bindings ride
    /// in the bound string after `#` (see
    /// `ast::encode_bound_type`); a preserving parse
    /// stores the display form for the formatter.
    fn parse_bound_trait_use(&mut self) -> PResult<(String, Span)> {
        let (name, args, assoc, span) = self.parse_trait_use_parts()?;
        if assoc.is_empty() {
            return Ok((self.encode_trait_use(name, &args), span));
        }
        if self.preserve_source {
            let mut inside: Vec<String> = args.iter().map(crate::fmt::ty).collect();
            inside.extend(
                assoc
                    .iter()
                    .map(|(aname, aty, _)| format!("{aname} = {}", crate::fmt::ty(aty))),
            );
            return Ok((format!("{name}<{}>", inside.join(", ")), span));
        }
        let encoded = self.encode_trait_use(name, &args);
        let binds: Vec<String> = assoc
            .iter()
            .map(|(aname, aty, _)| format!("{aname}={}", encode_bound_type(aty)))
            .collect();
        Ok((format!("{encoded}#{}", binds.join(";")), span))
    }

    /// Encoded identity of a trait use (`Conv<Int>` ->
    /// `Conv$Int`; display form in a preserving parse).
    fn encode_trait_use(&self, name: String, args: &[TypeExpr]) -> String {
        if args.is_empty() {
            return name;
        }
        if self.preserve_source {
            format!(
                "{name}<{}>",
                args.iter()
                    .map(crate::fmt::ty)
                    .collect::<Vec<_>>()
                    .join(", ")
            )
        } else {
            let mut encoded = name;
            for arg in args {
                encoded.push('$');
                encoded.push_str(&encode_type_expr(arg));
            }
            encoded
        }
    }

    /// A trait use with its parts separated: the
    /// (possibly import-qualified) name, type arguments,
    /// and associated-type bindings (`Iter<Item = Int>`,
    /// closure29-d). Bindings may follow the type
    /// arguments (`Conv<Int, Out = String>`).
    fn parse_trait_use_parts(
        &mut self,
    ) -> PResult<(String, Vec<TypeExpr>, Vec<(String, TypeExpr, Span)>, Span)> {
        // Closure23: an import-qualified trait
        // (`b::Show`, `core-lib::Show`) is stored as
        // written; the loader rewrites it through its
        // alias maps like a qualified parent.
        let (name, span) = self.parse_qualified_path_name()?;
        if !self.eat(&Tok::Lt) {
            return Ok((name, Vec::new(), Vec::new(), span));
        }
        let mut args = Vec::new();
        let mut assoc = Vec::new();
        loop {
            if matches!(self.peek(), Tok::Ident(_)) && *self.peek_at(1) == Tok::Eq {
                let (aname, aspan) = self.ident()?;
                self.expect(&Tok::Eq, "`=`")?;
                let ty = self.parse_type()?;
                assoc.push((aname, ty, aspan));
            } else {
                args.push(self.parse_type()?);
            }
            if !self.eat(&Tok::Comma) {
                break;
            }
            if *self.peek() == Tok::Gt {
                break;
            }
        }
        self.expect_gt()?;
        Ok((name, args, assoc, span.with_end(self.prev_span())))
    }

    fn parse_type_params(&mut self) -> PResult<Vec<(String, Option<String>)>> {
        let mut params = Vec::new();
        if self.eat(&Tok::Lt) {
            loop {
                let (name, _) = self.ident()?;
                // Multiple bounds `T: A + B` are stored
                // joined with `+` (trait names cannot contain
                // it); the checker splits them back out.
                let bound = if self.eat(&Tok::Colon) {
                    let mut bounds = vec![self.parse_bound_trait_use()?.0];
                    while self.eat(&Tok::Plus) {
                        bounds.push(self.parse_bound_trait_use()?.0);
                    }
                    Some(bounds.join("+"))
                } else {
                    None
                };
                params.push((name, bound));
                if !self.eat(&Tok::Comma) {
                    break;
                }
            }
            self.expect_gt()?;
        }
        Ok(params)
    }

    /// `where T: Trait, U: Trait` bounds, merged into the
    /// type parameters already parsed.
    fn parse_where_bounds(&mut self, type_params: &mut [(String, Option<String>)]) -> PResult<()> {
        if !self.eat_ident("where") {
            return Ok(());
        }
        loop {
            let (name, nspan) = self.ident()?;
            self.expect(&Tok::Colon, "`:` after type parameter in `where` clause")?;
            let mut bounds = vec![self.parse_bound_trait_use()?.0];
            while self.eat(&Tok::Plus) {
                bounds.push(self.parse_bound_trait_use()?.0);
            }
            let bound = bounds.join("+");
            match type_params.iter_mut().find(|(n, _)| *n == name) {
                Some((_, slot)) => {
                    // A `where` bound adds to any inline bound.
                    match slot {
                        Some(existing) => {
                            *existing = format!("{existing}+{bound}");
                        }
                        None => *slot = Some(bound),
                    }
                }
                None => {
                    return Err(Diagnostic::new(
                        nspan,
                        "E002",
                        format!("`where` clause bounds unknown type parameter `{name}`"),
                    ))
                }
            }
            if !self.eat(&Tok::Comma) {
                break;
            }
        }
        Ok(())
    }

    /// `owner` is `Some(type)` for impl/class methods, `None` for a
    /// free function. Returns the declaration, synthetic `$meta$…`
    /// constants recording its annotations for the checker, and —
    /// when the declaration carries `requires`/`ensures` contract
    /// clauses — the synthetic `$contract$<name>` function holding
    /// the original body (the returned declaration is then a
    /// checking wrapper with the written name and signature, so
    /// recursion, function values and named/default arguments all
    /// go through the contract).
    ///
    /// `generator fn f(...) -> T { yield x; }` is rewritten here
    /// into an ordinary function returning `List<T>`: the body
    /// accumulates yielded values eagerly, in order, and `return;`
    /// finishes early with what was yielded so far.
    ///
    /// `lazy generator fn f(...) -> T { yield x; }` is rewritten
    /// into a function returning `Generator<T>` plus a synthetic
    /// `$lazy$f` producer declaration (the extra declaration in
    /// the returned vector). The wrapper spawns the producer on
    /// its own OS thread with a capacity-1 channel; each `yield`
    /// sends one value and blocks until the consumer takes it
    /// (or closes the generator, which makes the send fail and
    /// the producer return, running its `defer`s). It is a real
    /// pull iterator — an infinite lazy generator works with
    /// `take(n)` — but it is thread-backed, not a stackless
    /// coroutine: the producer may run ahead by one buffered
    /// value and its side effects happen concurrently.
    /// `requires expr` / `ensures expr` clauses between a
    /// signature and its body (or `;` for abstract/trait
    /// methods), any number of each in any order.
    fn parse_contract_clauses(&mut self) -> PResult<(Vec<Expr>, Vec<Expr>)> {
        let mut requires: Vec<Expr> = Vec::new();
        let mut ensures: Vec<Expr> = Vec::new();
        loop {
            match self.peek().clone() {
                Tok::Ident(kw) if kw == "requires" => {
                    self.bump();
                    requires.push(self.parse_cond()?);
                }
                Tok::Ident(kw) if kw == "ensures" => {
                    self.bump();
                    ensures.push(self.parse_cond()?);
                }
                _ => break,
            }
        }
        if !requires.is_empty() || !ensures.is_empty() {
            // Clauses desugar to a wrapper + synthetic inner in
            // a normal parse; a source-preserving parse keeps
            // them as written for the formatter.
            self.meta_expanded = true;
        }
        Ok((requires, ensures))
    }

    /// Merge the ancestor contract named by
    /// `pending_contract_parent` (set around an `override`
    /// method, abstract override, or trait implementation
    /// parse) into this method's own clauses.
    fn inherit_contract(
        &self,
        name: &str,
        params: &[(String, TypeExpr, Span)],
        mut requires: Vec<Expr>,
        mut ensures: Vec<Expr>,
    ) -> (Vec<Expr>, Vec<Expr>) {
        // Contract inheritance: an `override` method or trait
        // implementation inherits the ancestor contract declared
        // earlier in this file. The effective precondition is
        // the ancestor's OR this method's (an override may
        // weaken, never strengthen); the effective
        // postcondition is the ancestor's AND this method's
        // (an override may strengthen, never weaken).
        if let Some(parent) = self.pending_contract_parent.clone() {
            if let Some(inherited) = self
                .contract_registry
                .get(&parent)
                .and_then(|m| m.get(name))
                .cloned()
            {
                if inherited.param_names.len() == params.len() {
                    let subst: std::collections::HashMap<String, Expr> = inherited
                        .param_names
                        .iter()
                        .zip(params.iter())
                        .filter(|(old, (new, _, _))| *old != new)
                        .map(|(old, (new, _, pspan))| (old.clone(), name_ex(new, *pspan)))
                        .collect();
                    let mut inh_requires = inherited.requires;
                    let mut inh_ensures = inherited.ensures;
                    for c in inh_requires.iter_mut().chain(inh_ensures.iter_mut()) {
                        rename_names(c, &subst);
                    }
                    requires = if inh_requires.is_empty() {
                        requires
                    } else if requires.is_empty() {
                        inh_requires
                    } else {
                        let s = requires[0].span;
                        vec![ex(
                            ExprKind::Binary(
                                BinOp::Or,
                                Box::new(conjoin(inh_requires, s)),
                                Box::new(conjoin(requires, s)),
                            ),
                            s,
                        )]
                    };
                    inh_ensures.extend(ensures);
                    ensures = inh_ensures;
                }
            }
        }
        (requires, ensures)
    }

    fn parse_fn(
        &mut self,
        owner: Option<&str>,
        anns: Vec<Annotation>,
        in_trait_impl: bool,
    ) -> PResult<(FnDecl, Vec<Item>, Vec<FnDecl>)> {
        // `pure` / `inline` / `noinline` / `tailrec` /
        // `static` modifiers (contextual, before `fn`).
        let mut is_pure = false;
        let mut is_inline = false;
        let mut is_noinline = false;
        let mut is_tailrec = false;
        let mut is_static = false;
        // First modifier token, so a source-preserving
        // parse can start the declaration span there
        // (closure23 round 2: a comment between a modifier
        // and `fn` was claimed as a leading comment
        // because the span started at `fn`).
        let mut first_modifier: Option<Span> = None;
        loop {
            let word = match self.peek() {
                Tok::Ident(n)
                    if matches!(
                        n.as_str(),
                        "pure" | "inline" | "noinline" | "tailrec" | "static"
                    ) && (matches!(self.peek2(), Tok::Fn | Tok::Async)
                        || matches!(self.peek2(), Tok::Ident(m)
                        if matches!(m.as_str(), "pure" | "inline" | "noinline" | "tailrec" | "static" | "generator" | "lazy"))) =>
                {
                    n.clone()
                }
                _ => break,
            };
            let wspan = self.span();
            if first_modifier.is_none() {
                first_modifier = Some(wspan);
            }
            self.bump();
            let slot = match word.as_str() {
                "pure" => &mut is_pure,
                "inline" => &mut is_inline,
                "noinline" => &mut is_noinline,
                "tailrec" => &mut is_tailrec,
                _ => &mut is_static,
            };
            if *slot {
                return Err(Diagnostic::new(
                    wspan,
                    "E002",
                    format!("duplicate `{word}` modifier"),
                ));
            }
            *slot = true;
            self.meta_expanded = true;
        }
        if is_inline && is_noinline {
            return Err(Diagnostic::new(
                self.span(),
                "E002",
                "a function cannot be both `inline` and `noinline`",
            ));
        }
        if is_static && owner.is_none() {
            return Err(Diagnostic::new(
                self.span(),
                "E002",
                "`static` applies to a class/impl method (an associated function); a free function is already static",
            ));
        }
        let pending_lazy_method = self.pending_lazy_method;
        self.pending_lazy_method = false;
        let is_lazy = if self.at_lazy_generator_decl() {
            if first_modifier.is_none() {
                first_modifier = Some(self.span());
            }
            self.bump(); // `lazy`
            true
        } else {
            false
        };
        let is_generator = if self.at_generator_decl() {
            if first_modifier.is_none() {
                first_modifier = Some(self.span());
            }
            self.bump(); // `generator`
            true
        } else {
            false
        };
        if self.in_actor && is_generator {
            return Err(Diagnostic::new(
                self.span(),
                "E002",
                "an actor method cannot be a `generator fn` or `lazy generator fn`; the handler runs on the actor thread and replies with its return value",
            ));
        }
        if in_trait_impl && is_lazy {
            return Err(Diagnostic::new(
                self.span(),
                "E002",
                "a `lazy generator fn` cannot implement a trait method; declare it as an inherent method or a free function",
            ));
        }
        // `async fn name(...) -> T` and the specification form
        // `fn name(...) async -> T` are the same declaration.
        if *self.peek() == Tok::Async && first_modifier.is_none() {
            first_modifier = Some(self.span());
        }
        let async_prefix = self.eat(&Tok::Async);
        // Initializer: `init(params) { ... }` in a class or
        // inherent impl desugars to `fn new(params) -> Self`
        // (chapter 9 constructors/initializers). The body
        // returns the constructed value, exactly like an
        // associated constructor; `super(...)` chaining and
        // field defaults work unchanged.
        let is_init = owner.is_some() && !in_trait_impl && self.at_init_decl();
        let (span, name) = if is_init {
            if async_prefix || is_generator || is_lazy {
                return Err(Diagnostic::new(
                    self.span(),
                    "E002",
                    "an `init` initializer cannot be `async` or a generator",
                ));
            }
            self.meta_expanded = true;
            let span = self.bump().span; // `init`
            (span, "new".to_string())
        } else {
            let span = self.expect(&Tok::Fn, "`fn`")?;
            let (name, _) = self.ident()?;
            (span, name)
        };
        let mut type_params = self.parse_type_params()?;
        self.expect(&Tok::LParen, "`(`")?;
        let mut params = Vec::new();
        let mut defaults: Vec<(String, Option<Expr>)> = Vec::new();
        let mut seen_default = false;
        let mut variadic = false;
        if *self.peek() != Tok::RParen {
            loop {
                if variadic {
                    return Err(Diagnostic::new(
                        self.span(),
                        "E002",
                        "a variadic parameter (`xs: ...Int`) must be the last parameter",
                    ));
                }
                let (pname, pspan) = self.ident()?;
                self.expect(&Tok::Colon, "`:`")?;
                let variadic_prefix = self.eat(&Tok::Ellipsis);
                let elem_ty = self.parse_type()?;
                let variadic_suffix = self.eat(&Tok::Ellipsis);
                if variadic_prefix && variadic_suffix {
                    return Err(Diagnostic::new(
                        pspan,
                        "E002",
                        "write a variadic parameter once: `xs: ...Int` (or `xs: Int...`), not both",
                    ));
                }
                let is_variadic = variadic_prefix || variadic_suffix;
                if is_variadic {
                    if pname == "self" {
                        return Err(Diagnostic::new(pspan, "E002", "`self` cannot be variadic"));
                    }
                    if in_trait_impl {
                        return Err(Diagnostic::new(
                            pspan,
                            "E205",
                            "a trait implementation method cannot be variadic; the trait signature is fixed",
                        ));
                    }
                    variadic = true;
                    self.meta_expanded = true;
                }
                let ty = if is_variadic {
                    TypeExpr::List(Box::new(elem_ty), pspan)
                } else {
                    elem_ty
                };
                let default = if self.eat(&Tok::Eq) {
                    if is_variadic {
                        return Err(Diagnostic::new(
                            pspan,
                            "E205",
                            "a variadic parameter has no default value; it collects zero or more arguments",
                        ));
                    }
                    if in_trait_impl {
                        return Err(Diagnostic::new(
                            pspan,
                            "E205",
                            "default parameter values are not supported on trait implementation methods; the trait signature is fixed",
                        ));
                    }
                    seen_default = true;
                    self.meta_expanded = true;
                    Some(self.parse_expr()?)
                } else {
                    if seen_default && !is_variadic {
                        return Err(Diagnostic::new(
                            pspan,
                            "E205",
                            format!(
                                "parameter `{pname}` has no default but follows a parameter with one; defaulted parameters must come last"
                            ),
                        ));
                    }
                    None
                };
                defaults.push((pname.clone(), default));
                params.push((pname, ty, pspan));
                if !self.eat(&Tok::Comma) {
                    break;
                }
            }
        }
        self.expect(&Tok::RParen, "`)`")?;
        let async_postfix = self.eat(&Tok::Async);
        if async_prefix && async_postfix {
            return Err(Diagnostic::new(
                span,
                "E002",
                "duplicate `async`: write `async fn` or `fn ... async`, not both",
            ));
        }
        let mut ret = if is_init && *self.peek() != Tok::Arrow {
            TypeExpr::Named("Self".to_string(), span)
        } else {
            self.expect(&Tok::Arrow, "`->`")?;
            self.parse_type()?
        };
        if is_init {
            if params.iter().any(|(n, _, _)| n == "self") {
                return Err(Diagnostic::new(
                    span,
                    "E002",
                    "an `init` initializer has no `self` parameter; it constructs and returns the new value",
                ));
            }
            match &ret {
                TypeExpr::Named(n, _) if Some(n.as_str()) == owner || n == "Self" => {}
                _ => {
                    return Err(Diagnostic::new(
                        span,
                        "E002",
                        "an `init` initializer returns the class itself; write `init(...) { ... }` with no return type",
                    ));
                }
            }
        }
        self.parse_where_bounds(&mut type_params)?;
        if is_static && params.iter().any(|(n, _, _)| n == "self") {
            return Err(Diagnostic::new(
                span,
                "E002",
                "a `static` method has no `self` parameter; remove it (call it as `Type::name(...)`)",
            ));
        }
        // Contract clauses (chapter 12): `requires expr` /
        // `ensures expr` between the signature and the body, any
        // number of each. `requires` is checked on entry (it may
        // read the parameters); `ensures` is checked on exit with
        // `result` bound to the return value (it may also read
        // Copy parameters; a non-Copy parameter was moved into the
        // body, so reading it in `ensures` is the usual E201).
        // A violated clause panics, naming the function and clause.
        let (mut requires, mut ensures) = self.parse_contract_clauses()?;
        let is_async = async_prefix || async_postfix;
        if self.in_actor && is_async {
            return Err(Diagnostic::new(
                span,
                "E002",
                "an actor method cannot be `async fn`; the handler runs on the actor thread and replies with its return value",
            ));
        }
        if is_generator && is_async {
            return Err(Diagnostic::new(
                span,
                "E002",
                if is_lazy {
                    "`lazy generator async fn` is not supported; a lazy generator already runs its producer on its own thread and returns `Generator<T>`"
                } else {
                    "`generator async fn` is not supported; a generator runs eagerly and returns `List<T>` (write `lazy generator fn` for a pull iterator returning `Generator<T>`)"
                },
            ));
        }
        if is_lazy {
            // The producer thread may outlive the call that created
            // the generator, so nothing it captures may be borrowed.
            for (pname, pty, pspan) in &params {
                if matches!(pty, TypeExpr::Ref(..)) {
                    return Err(Diagnostic::new(
                        *pspan,
                        "E002",
                        if pname == "self" {
                            "a `lazy generator fn` method cannot borrow `self` (`&self`/`&mut self`): the producer thread may outlive the call; take `self: Self` by value".to_string()
                        } else {
                            format!(
                                "a `lazy generator fn` parameter cannot be a reference (`{pname}`): the producer thread may outlive the call; pass an owned value"
                            )
                        },
                    ));
                }
            }
        }
        if !self.preserve_source {
            // Merged clauses are an expansion; a preserving
            // parse keeps only the clauses as written.
            let (requires2, ensures2) = self.inherit_contract(&name, &params, requires, ensures);
            requires = requires2;
            ensures = ensures2;
        }
        // Class `lazy generator fn` with contracts keeps
        // the eager body (see pending_lazy_method) but
        // checks `ensures` per element there instead of
        // binding the whole List as `result`.
        let class_lazy_contract = pending_lazy_method
            && !is_lazy
            && (!requires.is_empty() || !ensures.is_empty())
            && !self.preserve_source;
        // Closure batch 12: contracts on actor handlers and
        // on `lazy generator fn` are supported. An actor
        // handler's wrapper runs on the actor thread (the
        // `$contract$...` inner is a hidden state method, not
        // a message); a lazy generator checks `requires` in
        // the caller before the producer spawns and `ensures`
        // per yielded element in the producer (see the
        // is_lazy expansion below).
        if !requires.is_empty() || !ensures.is_empty() {
            // Trait implementations may carry clauses: they are
            // merged with the trait's contract (precondition
            // weakened, postcondition strengthened) by
            // `merge_inherited_contract` below.
            if !ensures.is_empty() && params.iter().any(|(n, _, _)| n == "result") {
                return Err(Diagnostic::new(
                    span,
                    "E002",
                    "a parameter named `result` conflicts with the `result` binding in `ensures`; rename the parameter",
                ));
            }
        }
        let saved_generator = self.in_generator;
        if is_generator {
            self.in_generator += 1;
        }
        let body = self.parse_block();
        self.in_generator = saved_generator;
        let mut body = body?;
        let mut extra: Vec<FnDecl> = Vec::new();
        let mut lazy_contract_done = false;
        if self.preserve_source {
            // Body and return type stay as written; the
            // generator kind is recorded on the declaration.
        } else if is_generator && !is_lazy {
            let elem = ret.clone();
            ret = TypeExpr::List(Box::new(elem.clone()), span);
            if class_lazy_contract {
                lazy_contract_done = true;
                let source = self.source_name.clone();
                let (requires_stmts, snapshot_stmts, ensures_stmts) =
                    lazy_contract_parts(owner, &name, requires.clone(), ensures.clone(), &source)?;
                let mut checked = generator_body(body, &elem, span, &ensures_stmts)?;
                let mut stmts = requires_stmts;
                stmts.extend(snapshot_stmts);
                stmts.extend(checked.stmts);
                checked.stmts = stmts;
                body = checked;
            } else {
                body = generator_body(body, &elem, span, &[])?;
            }
        } else if is_lazy {
            let elem = ret.clone();
            ret = TypeExpr::Generic("Generator".to_string(), vec![elem.clone()], span);
            let producer_name = format!("$lazy${name}");
            let mut producer_params = params.clone();
            producer_params.push((
                "$out".to_string(),
                TypeExpr::Generic("Channel".to_string(), vec![elem.clone()], span),
                span,
            ));
            // Contract clauses (closure batch 12): requires
            // run in the wrapper before spawning, old(...)
            // snapshots at producer entry, ensures per yield.
            let (requires_stmts, snapshot_stmts, ensures_stmts) =
                if requires.is_empty() && ensures.is_empty() {
                    (Vec::new(), Vec::new(), Vec::new())
                } else {
                    lazy_contract_done = true;
                    let source = self.source_name.clone();
                    lazy_contract_parts(owner, &name, requires.clone(), ensures.clone(), &source)?
                };
            let mut producer_body = body;
            if !snapshot_stmts.is_empty() {
                let mut stmts = snapshot_stmts;
                stmts.extend(producer_body.stmts);
                producer_body.stmts = stmts;
            }
            extra.push(FnDecl {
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
                name: producer_name.clone(),
                is_async: false,
                async_postfix: false,
                is_init: false,
                span,
                type_params: type_params.clone(),
                params: producer_params,
                ret: named_ty("Unit", span),
                body: lazy_generator_body(producer_body, span, &ensures_stmts)?,
            });
            let mut wrapper_body =
                lazy_generator_wrapper(owner, &producer_name, &params, &elem, span);
            if !requires_stmts.is_empty() {
                let mut stmts = requires_stmts;
                stmts.extend(wrapper_body.stmts);
                wrapper_body.stmts = stmts;
            }
            body = wrapper_body;
        }
        let decl_defaults: Vec<Option<Expr>> = defaults.iter().map(|(_, d)| d.clone()).collect();
        {
            // Record this declaration as a named/default/
            // variadic resolution candidate. Every overload
            // is kept; call sites pick by shape and literal
            // types (see `resolve_call_candidates`).
            let candidate_params: Vec<(String, Option<Expr>, String)> = params
                .iter()
                .zip(defaults.iter())
                .filter(|((n, _, _), _)| owner.is_none() || n != "self")
                .map(|((n, ty, _), (_, default))| {
                    let head = if variadic && n == &params.last().unwrap().0 {
                        match ty {
                            TypeExpr::List(elem, _) => type_head(elem),
                            _ => type_head(ty),
                        }
                    } else {
                        type_head(ty)
                    };
                    (n.clone(), default.clone(), head)
                })
                .collect();
            let map = if owner.is_none() {
                &mut self.fn_sigs
            } else {
                &mut self.method_sigs
            };
            map.entry(name.clone())
                .or_default()
                .push((candidate_params, variadic));
        }
        let key = match owner {
            Some(owner) => format!("{owner}${name}"),
            None => name.clone(),
        };
        let meta = if self.preserve_source {
            Vec::new()
        } else {
            fn_annotation_items(&anns, &key, &name)?
        };
        let mut decl = FnDecl {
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
            name: name.clone(),
            is_async,
            async_postfix,
            is_init,
            span,
            type_params: type_params.clone(),
            params: params.clone(),
            ret: ret.clone(),
            body,
        };
        decl.variadic = variadic;
        decl.is_pure = is_pure;
        decl.is_inline = is_inline;
        decl.is_noinline = is_noinline;
        decl.is_tailrec = is_tailrec;
        decl.is_static = is_static;
        decl.generator = if is_lazy {
            GeneratorKind::Lazy
        } else if is_generator {
            GeneratorKind::Eager
        } else {
            GeneratorKind::None
        };
        // Record defaults on the declaration in every mode:
        // the merged-program pass (`resolve_imported_defaults`)
        // needs them to fill omitted arguments at call sites in
        // other files. Same-file calls are already resolved by
        // `expand_program` from `fn_sigs`.
        if decl_defaults.iter().any(|d| d.is_some()) {
            decl.defaults = decl_defaults.clone();
        }
        if self.preserve_source {
            decl.annotations = anns;
            decl.requires = requires.clone();
            decl.ensures = ensures.clone();
            if let Some(first) = first_modifier {
                decl.span.line = first.line;
                decl.span.col = first.col;
            }
            return Ok((decl, meta, extra));
        }
        if requires.is_empty() && ensures.is_empty() {
            return Ok((decl, meta, extra));
        }
        // Record the effective contract so a subclass override
        // or trait implementation later in this file inherits it.
        if let Some(owner) = owner {
            self.seeded_contract_keys
                .remove(&(owner.to_string(), name.clone()));
            self.contract_registry
                .entry(owner.to_string())
                .or_default()
                .insert(
                    name.clone(),
                    MethodContract {
                        param_names: params.iter().map(|(n, _, _)| n.clone()).collect(),
                        requires: requires.clone(),
                        ensures: ensures.clone(),
                    },
                );
        }
        if lazy_contract_done {
            // Already expanded above; the declaration itself
            // is the checking wrapper.
            return Ok((decl, meta, extra));
        }
        let source = self.source_name.clone();
        let (wrapper, inner) = contract_wrap(
            decl,
            owner,
            requires,
            ensures,
            &type_params,
            &params,
            &ret,
            span,
            &source,
        )?;
        extra.push(inner);
        Ok((wrapper, meta, extra))
    }

    /// `get name -> T { ... }` / `set name(v: T) { ... }` inside
    /// `impl`/`class`: a computed property. The getter becomes a
    /// synthetic `$get$name(self: &Self) -> T` method and the
    /// setter `$set$name(self: &mut Self, v: T) -> Unit`; the
    /// checker and YIR lower `obj.name` reads/writes to calls of
    /// those methods. There is no backing field and no caching:
    /// every read runs the getter, every write runs the setter.
    fn parse_property(
        &mut self,
        owner: &str,
        anns: Vec<Annotation>,
    ) -> PResult<(FnDecl, Vec<Item>)> {
        let (kw, span) = self.ident()?; // `get` or `set`
        let is_get = kw == "get";
        let (name, name_span) = self.ident()?;
        if name == "self" {
            return Err(Diagnostic::new(
                name_span,
                "E002",
                "a computed property cannot be named `self`",
            ));
        }
        let mut params = vec![(
            "self".to_string(),
            TypeExpr::Ref(!is_get, Box::new(named_ty("Self", span)), span),
            span,
        )];
        let ret = if is_get {
            if self.eat(&Tok::LParen) {
                self.expect(&Tok::RParen, "`)` (a getter takes no arguments)")?;
            }
            self.expect(&Tok::Arrow, "`->` before the property type")?;
            self.parse_type()?
        } else {
            self.expect(&Tok::LParen, "`(` before the setter parameter")?;
            let (pname, pspan) = self.ident()?;
            self.expect(&Tok::Colon, "`:`")?;
            let pty = self.parse_type()?;
            params.push((pname, pty, pspan));
            self.expect(&Tok::RParen, "`)`")?;
            if self.eat(&Tok::Arrow) {
                let rspan = self.span();
                let rty = self.parse_type()?;
                if !matches!(&rty, TypeExpr::Named(n, _) if n == "Unit") {
                    return Err(Diagnostic::new(
                        rspan,
                        "E002",
                        "a property setter returns `Unit`; remove the return type or write `-> Unit`",
                    ));
                }
            }
            named_ty("Unit", span)
        };
        let body = self.parse_block()?;
        let method_name = format!("${kw}${name}");
        // Only `@deprecated` applies to a property; anything else
        // is rejected rather than silently ignored.
        let mut meta = Vec::new();
        for ann in &anns {
            match ann.name.as_str() {
                "deprecated" => {
                    let msg = deprecated_message(ann)?;
                    if !self.preserve_source {
                        meta.push(meta_const(
                            "deprecated",
                            &format!("{owner}${method_name}"),
                            &msg,
                            ann.span,
                        ));
                    }
                }
                other => {
                    return Err(Diagnostic::new(
                        ann.span,
                        "E205",
                        format!(
                            "`@{other}` cannot annotate a computed property; only `@deprecated` applies"
                        ),
                    ))
                }
            }
        }
        Ok((
            FnDecl {
                annotations: if self.preserve_source {
                    anns
                } else {
                    Vec::new()
                },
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
                name: method_name,
                is_async: false,
                async_postfix: false,
                is_init: false,
                span,
                type_params: Vec::new(),
                params,
                ret,
                body,
            },
            meta,
        ))
    }

    fn parse_struct(&mut self, anns: Vec<Annotation>) -> PResult<Vec<Item>> {
        let span = self.expect(&Tok::Struct, "`struct`")?;
        let (name, _) = self.ident()?;
        let raw_params = self.parse_type_params()?;
        if raw_params.iter().any(|(_, b)| b.is_some()) {
            return Err(Diagnostic::new(span, "E002", "trait bounds on struct type parameters are not supported; bound the generic functions that use it"));
        }
        let type_params: Vec<String> = raw_params.into_iter().map(|(n, _)| n).collect();
        self.expect(&Tok::LBrace, "`{`")?;
        let mut fields = Vec::new();
        let mut special_fields = Vec::new();
        let mut extra_items: Vec<Item> = Vec::new();
        let mut lazy_getters: Vec<FnDecl> = Vec::new();
        let mut field_meta: Vec<Item> = Vec::new();
        let mut member_annotations: Vec<(String, Vec<Annotation>)> = Vec::new();
        while *self.peek() != Tok::RBrace {
            // Closure16-e: `@deprecated` on a field; other
            // annotations on fields stay rejected.
            let fann = self.parse_annotations()?;
            for ann in &fann {
                if ann.name != "deprecated" {
                    return Err(Diagnostic::new(
                        ann.span,
                        "E205",
                        format!(
                            "`@{}` cannot annotate a struct field; only `@deprecated(...)` applies here",
                            ann.name
                        ),
                    ));
                }
                deprecated_message(ann)?;
            }
            // `lazy name: T = init` / `static name: T = init`
            // (a field actually named `lazy`/`static` is
            // followed by `:` and stays a field).
            let mut m_lazy = false;
            let mut m_static = false;
            let mut modifier_span: Option<Span> = None;
            if matches!(self.peek(), Tok::Ident(n) if n == "lazy" || n == "static")
                && matches!(self.peek2(), Tok::Ident(_))
                && *self.peek_at(2) == Tok::Colon
            {
                let kw = match self.peek() {
                    Tok::Ident(n) => n.clone(),
                    _ => unreachable!(),
                };
                modifier_span = Some(self.span());
                self.bump();
                if kw == "lazy" {
                    m_lazy = true;
                } else {
                    m_static = true;
                }
                self.meta_expanded = true;
            }
            let (fname, fspan) = self.ident()?;
            if self.preserve_source && !fann.is_empty() {
                member_annotations.push((fname.clone(), fann.clone()));
            }
            for ann in &fann {
                let msg = deprecated_message(ann)?;
                field_meta.push(meta_const(
                    "deprecated",
                    &format!("{name}$field${fname}"),
                    &msg,
                    ann.span,
                ));
            }
            self.expect(&Tok::Colon, "`:`")?;
            let ty = self.parse_type()?;
            if m_lazy || m_static {
                self.expect(&Tok::Eq, "`=` (a lazy/static field needs an initializer)")?;
                let init = self.parse_expr()?;
                if self.preserve_source {
                    // The span starts at `lazy`/`static`
                    // and ends at the initializer
                    // (closure23 round 2).
                    let fspan = modifier_span.unwrap_or(fspan).with_end(self.prev_span());
                    special_fields.push((m_lazy, fname, ty, init, fspan));
                } else if m_static {
                    extra_items.push(Item::Const(ConstDecl {
                        annotations: Vec::new(),
                        name: format!("$static${name}${fname}"),
                        span: fspan,
                        ty,
                        value: init,
                    }));
                } else {
                    fields.push((
                        format!("$lazy${fname}"),
                        TypeExpr::List(Box::new(ty.clone()), fspan),
                        fspan,
                    ));
                    lazy_getters.push(lazy_getter_decl(&fname, ty, init, fspan));
                }
            } else {
                fields.push((fname, ty, fspan.with_end(self.prev_span())));
            }
            if !self.eat(&Tok::Comma) {
                break;
            }
        }
        self.expect(&Tok::RBrace, "`}`")?;
        // A generic struct's derives synthesize in the
        // checker per concrete instance (`Pair<Int>` clones
        // because `Int` does); a plain struct's expand here.
        let derives = if type_params.is_empty() {
            Vec::new()
        } else {
            derive_names(&anns, &format!("struct `{name}`"))?
        };
        let generic = !type_params.is_empty();
        let decl = StructDecl {
            derives,
            annotations: if self.preserve_source {
                anns.clone()
            } else {
                Vec::new()
            },
            name,
            span,
            type_params,
            fields,
            special_fields,
            member_annotations,
        };
        let mut items = vec![Item::Struct(decl.clone())];
        if !self.preserve_source && !generic {
            items.extend(derive_items_struct(&decl, &anns)?);
        }
        if !self.preserve_source {
            items.extend(deprecated_type_items(&anns, &decl.name)?);
            items.extend(field_meta);
        }
        if !lazy_getters.is_empty() {
            items.push(derive_impl(&decl.name, lazy_getters, span));
        }
        items.extend(extra_items);
        Ok(items)
    }

    fn parse_enum(&mut self, anns: Vec<Annotation>) -> PResult<Vec<Item>> {
        let span = self.expect(&Tok::Enum, "`enum`")?;
        let (name, _) = self.ident()?;
        let raw_params = self.parse_type_params()?;
        if raw_params.iter().any(|(_, b)| b.is_some()) {
            return Err(Diagnostic::new(span, "E002", "trait bounds on enum type parameters are not supported; bound the generic functions that use it"));
        }
        let type_params: Vec<String> = raw_params.into_iter().map(|(n, _)| n).collect();
        self.expect(&Tok::LBrace, "`{`")?;
        let mut variants = Vec::new();
        let mut variant_meta: Vec<Item> = Vec::new();
        let mut member_annotations: Vec<(String, Vec<Annotation>)> = Vec::new();
        loop {
            // Closure16-e: `@deprecated` on a variant.
            let vann = self.parse_annotations()?;
            for ann in &vann {
                if ann.name != "deprecated" {
                    return Err(Diagnostic::new(
                        ann.span,
                        "E205",
                        format!(
                            "`@{}` cannot annotate an enum variant; only `@deprecated(...)` applies here",
                            ann.name
                        ),
                    ));
                }
                deprecated_message(ann)?;
            }
            let (vname, vspan) = self.ident()?;
            if self.preserve_source && !vann.is_empty() {
                member_annotations.push((vname.clone(), vann.clone()));
            }
            for ann in &vann {
                let msg = deprecated_message(ann)?;
                variant_meta.push(meta_const(
                    "deprecated",
                    &format!("{name}$variant${vname}"),
                    &msg,
                    ann.span,
                ));
            }
            let mut tys = Vec::new();
            if self.eat(&Tok::LParen) {
                loop {
                    tys.push(self.parse_type()?);
                    if !self.eat(&Tok::Comma) {
                        break;
                    }
                }
                self.expect(&Tok::RParen, "`)`")?;
            }
            variants.push((vname, tys, vspan.with_end(self.prev_span())));
            if !self.eat(&Tok::Comma) {
                break;
            }
            if *self.peek() == Tok::RBrace {
                break;
            }
        }
        self.expect(&Tok::RBrace, "`}`")?;
        let derives = if type_params.is_empty() {
            Vec::new()
        } else {
            derive_names(&anns, &format!("enum `{name}`"))?
        };
        let generic = !type_params.is_empty();
        let decl = EnumDecl {
            derives,
            annotations: if self.preserve_source {
                anns.clone()
            } else {
                Vec::new()
            },
            name,
            span,
            type_params,
            variants,
            member_annotations,
        };
        let mut items = vec![Item::Enum(decl.clone())];
        if !self.preserve_source && !generic {
            items.extend(derive_items_enum(&decl, &anns)?);
        }
        if !self.preserve_source {
            items.extend(deprecated_type_items(&anns, &decl.name)?);
            items.extend(variant_meta);
        }
        Ok(items)
    }

    fn parse_const(&mut self, anns: Vec<Annotation>) -> PResult<Vec<Item>> {
        let span = self.expect(&Tok::Const, "`const`")?;
        let (name, _) = self.ident()?;
        self.expect(&Tok::Colon, "`:`")?;
        let ty = self.parse_type()?;
        self.expect(&Tok::Eq, "`=`")?;
        let value = self.parse_expr()?;
        self.expect(&Tok::Semi, "`;`")?;
        let mut items = vec![Item::Const(ConstDecl {
            annotations: if self.preserve_source {
                anns.clone()
            } else {
                Vec::new()
            },
            name: name.clone(),
            span,
            ty,
            value,
        })];
        for ann in &anns {
            match ann.name.as_str() {
                "deprecated" => {
                    let msg = deprecated_message(ann)?;
                    if !self.preserve_source {
                        items.push(meta_const("deprecated", &name, &msg, ann.span));
                    }
                }
                "must_use" | "allow" | "derive" => {
                    return Err(Diagnostic::new(
                        ann.span,
                        "E205",
                        format!("`@{}` cannot annotate a `const`", ann.name),
                    ))
                }
                other => return Err(unknown_annotation(ann, other)),
            }
        }
        Ok(items)
    }

    fn parse_impl(&mut self) -> PResult<Vec<Item>> {
        let span = self.expect(&Tok::Impl, "`impl`")?;
        // Closure54-a: keep the written owner type
        // arguments instead of discarding them. They used
        // to be parsed and dropped, so `impl Tr for
        // List<String>` silently applied to every `List`
        // and `impl Box<Frobnicate>` was never diagnosed;
        // the checker now validates them against the
        // owner's parameters.
        let (first_name, first_args, assoc, _) = self.parse_trait_use_parts()?;
        if let Some((aname, _, aspan)) = assoc.first() {
            return Err(Diagnostic::new(
                *aspan,
                "E002",
                format!(
                    "associated-type binding `{aname} = ...` is only supported in `dyn Trait<...>`, in a supertrait (`trait B: Trait<{aname} = ...>`), and in a bound (`T: Trait<{aname} = ...>`), not in an `impl` header or `implements` list"
                ),
            ));
        }
        let first = self.encode_trait_use(first_name.clone(), &first_args);
        let first_display = first.clone();
        let (trait_name, type_name, type_args, trait_args) = if self.eat(&Tok::For) {
            // Closure23: `impl b::Show for b::Box` and
            // `impl Show for Box<T>` (the owner is
            // the base type, as for an inherent impl).
            let (type_name, _) = self.parse_qualified_path_name()?;
            let mut type_args = Vec::new();
            if self.eat(&Tok::Lt) {
                loop {
                    type_args.push(self.parse_type()?);
                    if !self.eat(&Tok::Comma) {
                        break;
                    }
                }
                self.expect_gt()?;
            }
            (Some(first), type_name, type_args, first_args)
        } else {
            // Inherent impl on a generic type written with
            // arguments (`impl Box<T>`): owner is the base.
            // A preserving parse stores the display form
            // (`Box<T>`), a normal parse the `$`-encoding.
            (None, first_name, first_args, Vec::new())
        };
        let mut items = self.parse_impl_body(
            span,
            trait_name,
            type_name,
            type_args,
            Vec::new(),
            trait_args,
        )?;
        if self.preserve_source && first_display.contains('<') {
            // Formatter only (closure23 stage 9): keep the
            // written generic owner (`impl Box<T>`); the
            // body above was parsed under the base name.
            for item in &mut items {
                if let Item::Impl(im) = item {
                    if im.trait_name.is_none() {
                        im.type_name = first_display.clone();
                    }
                }
            }
        }
        Ok(items)
    }

    /// `extension Type { methods }` and
    /// `extension Box<T> { methods }`: an inherent impl
    /// block under the specification's name. Extension
    /// methods are ordinary methods of the type (no separate
    /// dispatch); the type parameters name the template's.
    fn parse_extension(&mut self) -> PResult<Vec<Item>> {
        let span = self.bump().span; // `extension`
        self.meta_expanded = true;
        // Closure23: `extension b::Box { ... }`.
        let (type_name, _) = self.parse_qualified_path_name()?;
        let mut display = type_name.clone();
        // Closure54-a: record the written parameters and
        // bounds for checker validation (they were
        // display-only, so `extension Box<Frobnicate>` and
        // `extension Box<T: Frobnicate>` passed silently).
        let mut type_args: Vec<TypeExpr> = Vec::new();
        let mut type_arg_bounds: Vec<Option<String>> = Vec::new();
        if self.eat(&Tok::Lt) {
            let mut params = Vec::new();
            loop {
                let (param, pspan) = self.ident()?;
                let bound = if self.eat(&Tok::Colon) {
                    Some(self.ident()?.0)
                } else {
                    None
                };
                params.push(match &bound {
                    Some(b) => format!("{param}: {b}"),
                    None => param.clone(),
                });
                type_args.push(TypeExpr::Named(param, pspan));
                type_arg_bounds.push(bound);
                if !self.eat(&Tok::Comma) {
                    break;
                }
            }
            self.expect_gt()?;
            display = format!("{type_name}<{}>", params.join(", "));
        }
        let mut items = self.parse_impl_body(
            span,
            None,
            type_name,
            type_args,
            type_arg_bounds,
            Vec::new(),
        )?;
        if self.preserve_source {
            // Formatter only (closure23): the written
            // type-parameter list stays in the header.
            for item in &mut items {
                if let Item::Impl(im) = item {
                    im.type_name = display.clone();
                }
            }
        }
        Ok(items)
    }

    /// `companion Name { ... }`: the companion object of a
    /// type — associated functions and `static` fields that
    /// belong to the type itself, reached as `Name::member`.
    /// Methods become an inherent `impl Name`; a static
    /// field becomes the shared `$static$Name$field` cell.
    fn parse_companion(&mut self) -> PResult<Vec<Item>> {
        let span = self.bump().span; // `companion`
        self.meta_expanded = true;
        // Closure23: `companion b::Box { ... }`; its
        // statics record `$static$b::Box$field` and the
        // loader rewrites the owner through the alias map.
        let (type_name, _) = self.parse_qualified_path_name()?;
        let mut display = type_name.clone();
        // Closure54-a: record the written parameters and
        // bounds for checker validation (they were
        // display-only, so `extension Box<Frobnicate>` and
        // `extension Box<T: Frobnicate>` passed silently).
        let mut type_args: Vec<TypeExpr> = Vec::new();
        let mut type_arg_bounds: Vec<Option<String>> = Vec::new();
        if self.eat(&Tok::Lt) {
            let mut params = Vec::new();
            loop {
                let (param, pspan) = self.ident()?;
                let bound = if self.eat(&Tok::Colon) {
                    Some(self.ident()?.0)
                } else {
                    None
                };
                params.push(match &bound {
                    Some(b) => format!("{param}: {b}"),
                    None => param.clone(),
                });
                type_args.push(TypeExpr::Named(param, pspan));
                type_arg_bounds.push(bound);
                if !self.eat(&Tok::Comma) {
                    break;
                }
            }
            self.expect_gt()?;
            display = format!("{type_name}<{}>", params.join(", "));
        }
        // Static fields first (they may be interleaved with
        // methods in the source; collect both in one pass by
        // peeking for `static name:`).
        let mut items = Vec::new();
        self.expect(&Tok::LBrace, "`{` after companion type name")?;
        let mut methods = Vec::new();
        let mut statics = Vec::new();
        while *self.peek() != Tok::RBrace {
            let is_static_field = matches!(self.peek(), Tok::Ident(n) if n == "static")
                && matches!(self.peek2(), Tok::Ident(_))
                && *self.peek_at(2) == Tok::Colon;
            if is_static_field {
                let modifier_span = self.span();
                self.bump(); // `static`
                let (fname, fspan) = self.ident()?;
                self.expect(&Tok::Colon, "`:`")?;
                let ty = self.parse_type()?;
                self.expect(&Tok::Eq, "`=` (a static field needs an initializer)")?;
                let value = self.parse_expr()?;
                self.eat(&Tok::Semi);
                self.eat(&Tok::Comma);
                if self.preserve_source {
                    // The span starts at `static` and
                    // ends at the initializer (closure23
                    // round 2).
                    statics.push((fname, ty, value, modifier_span.with_end(self.prev_span())));
                } else {
                    items.push(Item::Const(ConstDecl {
                        annotations: Vec::new(),
                        name: format!("$static${type_name}${fname}"),
                        span: fspan,
                        ty,
                        value,
                    }));
                }
            } else {
                // One method (with its annotations/meta).
                let manns = self.parse_annotations()?;
                let (mut decl, meta, extra) = self.parse_fn(Some(&type_name), manns, false)?;
                if self.preserve_source {
                    // Record the method end so a trailing
                    // comment after its body stays
                    // trailing (closure23 round 2).
                    decl.span = decl.span.with_end(self.prev_span());
                }
                methods.push(decl);
                methods.extend(extra);
                items.extend(meta);
            }
        }
        self.expect(&Tok::RBrace, "`}`")?;
        // Closure54-a: keep the impl item when type
        // arguments were written even if there are no
        // methods, so the checker validates them.
        if !methods.is_empty() || self.preserve_source || !type_args.is_empty() {
            items.push(Item::Impl(ImplDecl {
                // Formatter only (closure23): keep the
                // written type-parameter list in the header.
                type_name: if self.preserve_source {
                    display
                } else {
                    type_name
                },
                trait_name: None,
                span,
                methods,
                companion: self.preserve_source,
                companion_statics: statics,
                assoc_types: Vec::new(),
                type_args,
                type_arg_bounds,
                trait_args: Vec::new(),
            }));
        }
        Ok(items)
    }

    /// `record Name { fields }`: a data struct with
    /// `@derive(Clone, Eq, Debug)` implied (merged with any
    /// written derive). A generic record is a generic
    /// struct; derive there follows the generic-struct rule.
    fn parse_record(&mut self, mut anns: Vec<Annotation>) -> PResult<Vec<Item>> {
        let span = self.span();
        self.meta_expanded = true;
        // Rewrite `record` to `struct` in the token stream
        // and reuse the struct parser.
        self.toks[self.pos].tok = Tok::Struct;
        {
            // Implied derives merge for generic records too:
            // the checker synthesizes them per instance.
            let mut names: Vec<String> = Vec::new();
            for ann in &anns {
                if ann.name == "derive" {
                    for arg in &ann.args {
                        if let AnnArg::Ident(n, _) = arg {
                            names.push(n.clone());
                        }
                    }
                }
            }
            for want in ["Clone", "Eq", "Debug"] {
                if !names.iter().any(|n| n == want) {
                    names.push(want.to_string());
                }
            }
            anns.retain(|a| a.name != "derive");
            anns.push(Annotation {
                name: "derive".to_string(),
                args: names.into_iter().map(|n| AnnArg::Ident(n, span)).collect(),
                span,
            });
        }
        self.parse_struct(anns)
    }

    /// `union Name { Variant(T), ... }`: a safe tagged
    /// union — exactly an enum. (An untagged C-style union
    /// would break memory safety, so YEV's union is tagged
    /// and pattern matching is exhaustive.)
    fn parse_union(&mut self, anns: Vec<Annotation>) -> PResult<Vec<Item>> {
        self.meta_expanded = true;
        self.toks[self.pos].tok = Tok::Enum;
        self.parse_enum(anns)
    }

    fn parse_impl_body(
        &mut self,
        span: Span,
        trait_name: Option<String>,
        type_name: String,
        type_args: Vec<TypeExpr>,
        type_arg_bounds: Vec<Option<String>>,
        trait_args: Vec<TypeExpr>,
    ) -> PResult<Vec<Item>> {
        self.expect(&Tok::LBrace, "`{`")?;
        let mut methods = Vec::new();
        let mut inherent_extra: Vec<FnDecl> = Vec::new();
        let mut extra = Vec::new();
        let mut assoc_types = Vec::new();
        while *self.peek() != Tok::RBrace {
            let anns = self.parse_annotations()?;
            if *self.peek() == Tok::Type {
                if trait_name.is_none() {
                    return Err(Diagnostic::new(
                        self.span(),
                        "E002",
                        "an associated type assignment belongs in a trait implementation (`impl Trait for Type { type Item = Int; }`)",
                    ));
                }
                if !anns.is_empty() {
                    return Err(Diagnostic::new(
                        anns[0].span,
                        "E205",
                        "annotations on an associated type assignment are not supported",
                    ));
                }
                let aspan = self.bump().span;
                let (aname, _) = self.ident()?;
                self.expect(&Tok::Eq, "`=` in associated type assignment")?;
                let aty = self.parse_type()?;
                self.expect(&Tok::Semi, "`;` after associated type assignment")?;
                assoc_types.push((aname, aty, aspan));
                continue;
            }
            // Inheritance modifiers in an inherent impl block
            // (`override fn`, `final fn`, `private fn`, and the
            // same on properties) are recorded for the checker
            // as synthetic `$meta$…` constants, like annotations.
            let mut vis: Option<Visibility> = None;
            let mut m_final = false;
            let mut m_override = false;
            let mut first_modifier: Option<Span> = None;
            loop {
                let word = match self.peek() {
                    Tok::Ident(n)
                        if matches!(
                            n.as_str(),
                            "pub" | "protected" | "private" | "final" | "override" | "abstract"
                        ) =>
                    {
                        n.clone()
                    }
                    _ => break,
                };
                // Only a modifier when a method/property follows.
                let follows = matches!(self.peek2(), Tok::Fn | Tok::Async)
                    || matches!(self.peek2(), Tok::Ident(n)
                        if matches!(n.as_str(),
                            "pub" | "protected" | "private" | "final" | "override"
                                | "abstract" | "get" | "set" | "generator" | "lazy" | "pure" | "inline" | "noinline" | "tailrec" | "static" | "init"));
                if !follows {
                    break;
                }
                let wspan = self.span();
                if first_modifier.is_none() {
                    first_modifier = Some(wspan);
                }
                self.bump();
                if trait_name.is_some() {
                    return Err(Diagnostic::new(
                        wspan,
                        "E002",
                        format!(
                            "`{word}` is not allowed in a trait implementation; the trait fixes the signature and visibility"
                        ),
                    ));
                }
                match word.as_str() {
                    "abstract" => {
                        return Err(Diagnostic::new(
                            wspan,
                            "E002",
                            "an abstract method is declared in the class body, not an `impl` block",
                        ));
                    }
                    "pub" | "protected" | "private" => {
                        if vis.is_some() {
                            return Err(Diagnostic::new(
                                wspan,
                                "E002",
                                "duplicate visibility modifier on a method",
                            ));
                        }
                        vis = Some(match word.as_str() {
                            "pub" => Visibility::Public,
                            "protected" => Visibility::Protected,
                            _ => Visibility::Private,
                        });
                    }
                    "final" | "override" => {
                        let slot = if word == "final" {
                            &mut m_final
                        } else {
                            &mut m_override
                        };
                        if *slot {
                            return Err(Diagnostic::new(
                                wspan,
                                "E002",
                                format!("duplicate `{word}` on a method"),
                            ));
                        }
                        *slot = true;
                    }
                    _ => unreachable!(),
                }
            }
            let preserve = self.preserve_source;
            let record_mods = |extra: &mut Vec<Item>, method: &mut FnDecl, end: Span| {
                // Written modifiers live on the declaration for
                // the formatter; the checker reads the synthetic
                // constants a normal parse also emits.
                method.vis = vis;
                method.is_final = m_final;
                method.is_override = m_override;
                method.span = method.span.with_end(end);
                if preserve {
                    // The span starts at the first
                    // modifier (closure23 round 2).
                    if let Some(first) = first_modifier {
                        method.span.line = first.line;
                        method.span.col = first.col;
                    }
                    return;
                }
                let key = format!("{type_name}${}", method.name);
                if m_override {
                    extra.push(meta_const("override", &key, "", method.span));
                }
                if m_final {
                    extra.push(meta_const("final", &key, "", method.span));
                }
                if let Some(v) = vis {
                    extra.push(meta_const("vis", &key, v.keyword(), method.span));
                }
            };
            if self.at_property_decl() {
                if trait_name.is_some() {
                    return Err(Diagnostic::new(
                        self.span(),
                        "E002",
                        "computed properties cannot be declared in a trait implementation; declare the property in an inherent `impl` block",
                    ));
                }
                let (mut method, meta) = self.parse_property(&type_name, anns)?;
                record_mods(&mut extra, &mut method, self.prev_span());
                methods.push(method);
                extra.extend(meta);
                continue;
            }
            self.pending_contract_parent = match &trait_name {
                Some(t) => Some(t.clone()),
                None if m_override => self.class_parents.get(&type_name).cloned(),
                None => None,
            };
            let parsed = self.parse_fn(Some(&type_name), anns, trait_name.is_some());
            self.pending_contract_parent = None;
            let (mut method, meta, extra_methods) = parsed?;
            record_mods(&mut extra, &mut method, self.prev_span());
            methods.push(method);
            // Contract inners of a trait implementation travel
            // in a separate inherent impl: the trait fixes the
            // method set of its impl block, and the synthetic
            // `$contract$…` body is not a trait method.
            if trait_name.is_some() {
                inherent_extra.extend(extra_methods);
            } else {
                methods.extend(extra_methods);
            }
            extra.extend(meta);
        }
        self.expect(&Tok::RBrace, "`}`")?;
        let mut items = vec![Item::Impl(ImplDecl {
            type_name: type_name.clone(),
            trait_name,
            span,
            methods,
            companion: false,
            companion_statics: Vec::new(),
            assoc_types,
            type_args,
            type_arg_bounds,
            trait_args,
        })];
        if !inherent_extra.is_empty() {
            items.push(Item::Impl(ImplDecl {
                type_name,
                trait_name: None,
                span,
                methods: inherent_extra,
                companion: false,
                companion_statics: Vec::new(),
                assoc_types: Vec::new(),
                type_args: Vec::new(),
                type_arg_bounds: Vec::new(),
                trait_args: Vec::new(),
            }));
        }
        items.extend(extra);
        Ok(items)
    }

    fn parse_trait(&mut self, anns: Vec<Annotation>) -> PResult<TraitDecl> {
        let is_interface = *self.peek() == Tok::Interface;
        let span = if is_interface {
            self.expect(&Tok::Interface, "`interface`")?
        } else {
            self.expect(&Tok::Trait, "`trait`")?
        };
        let (name, _) = self.ident()?;
        let type_params: Vec<String> = self
            .parse_type_params()?
            .into_iter()
            .map(|(n, bound)| match bound {
                // Formatter only (closure23 stage 9): a
                // written trait type-parameter bound
                // (`trait Conv<T: Named>`) was silently
                // dropped by formatting.
                Some(bound) if self.preserve_source => {
                    format!("{n}: {}", bound.replace('+', " + "))
                }
                _ => n,
            })
            .collect();
        // Closure29-d: supertraits (`trait B: A + C`).
        let mut supertraits = Vec::new();
        if self.eat(&Tok::Colon) {
            loop {
                let (sname, sargs, sassoc, sspan) = self.parse_trait_use_parts()?;
                supertraits.push(Supertrait {
                    name: sname,
                    args: sargs,
                    assoc: sassoc,
                    span: sspan,
                });
                if !self.eat(&Tok::Plus) {
                    break;
                }
            }
        }
        self.expect(&Tok::LBrace, "`{`")?;
        let mut methods = Vec::new();
        let mut assoc_types = Vec::new();
        while *self.peek() != Tok::RBrace {
            let manns = self.parse_annotations()?;
            if *self.peek() == Tok::Type {
                if !manns.is_empty() {
                    return Err(Diagnostic::new(
                        manns[0].span,
                        "E205",
                        "annotations on an associated type are not supported",
                    ));
                }
                let aspan = self.bump().span;
                let (aname, _) = self.ident()?;
                let default = if self.eat(&Tok::Eq) {
                    Some(self.parse_type()?)
                } else {
                    None
                };
                self.expect(&Tok::Semi, "`;` after associated type")?;
                assoc_types.push((aname, default, aspan));
                continue;
            }
            // Closure28-c: `pure fn` / `pure async fn`
            // trait method.
            let pure_span = if matches!(self.peek(), Tok::Ident(n) if n == "pure")
                && matches!(self.peek2(), Tok::Fn | Tok::Async)
            {
                Some(self.span())
            } else {
                None
            };
            let is_pure = pure_span.is_some();
            if is_pure {
                self.bump(); // `pure`
            }
            let async_span = if *self.peek() == Tok::Async {
                Some(self.span())
            } else {
                None
            };
            let async_prefix = self.eat(&Tok::Async);
            let mspan = self.expect(&Tok::Fn, "`fn`")?;
            // Preserving parse: the span starts at
            // `async` when written (closure23 round 2).
            let mspan = if self.preserve_source {
                pure_span.or(async_span).unwrap_or(mspan)
            } else {
                mspan
            };
            let (mname, _) = self.ident()?;
            // Closure29-d: generic trait method
            // (`fn pick<U: Named>(...)`).
            let mut mtype_params = self.parse_type_params()?;
            self.expect(&Tok::LParen, "`(`")?;
            let mut params = Vec::new();
            if *self.peek() != Tok::RParen {
                loop {
                    let (pname, pspan) = self.ident()?;
                    self.expect(&Tok::Colon, "`:`")?;
                    // Closure67-a: name the real problem
                    // instead of `expected )`, found `...`.
                    if *self.peek() == Tok::Ellipsis {
                        return Err(Diagnostic::new(
                            pspan,
                            "E205",
                            "a trait method cannot be variadic; the trait signature is fixed, so take a `List<T>` parameter instead",
                        ));
                    }
                    let ty = self.parse_type()?;
                    if *self.peek() == Tok::Ellipsis {
                        return Err(Diagnostic::new(
                            pspan,
                            "E205",
                            "a trait method cannot be variadic; the trait signature is fixed, so take a `List<T>` parameter instead",
                        ));
                    }
                    if *self.peek() == Tok::Eq {
                        return Err(Diagnostic::new(
                            pspan,
                            "E205",
                            "default parameter values are not supported in trait methods",
                        ));
                    }
                    params.push((pname, ty, pspan));
                    if !self.eat(&Tok::Comma) {
                        break;
                    }
                }
            }
            self.expect(&Tok::RParen, "`)`")?;
            let async_postfix = self.eat(&Tok::Async);
            if async_prefix && async_postfix {
                return Err(Diagnostic::new(
                    mspan,
                    "E002",
                    "duplicate `async`: write `async fn` or `fn ... async`, not both",
                ));
            }
            self.expect(&Tok::Arrow, "`->`")?;
            let ret = self.parse_type()?;
            self.parse_where_bounds(&mut mtype_params)?;
            // A trait method may declare the contract every
            // implementation must honor (merged into each
            // `impl Trait for Type` later in this file).
            let (requires, ensures) = self.parse_contract_clauses()?;
            if !ensures.is_empty() && params.iter().any(|(n, _, _)| n == "result") {
                return Err(Diagnostic::new(
                    mspan,
                    "E002",
                    "a parameter named `result` conflicts with the `result` binding in `ensures`; rename the parameter",
                ));
            }
            for clause in &requires {
                if contains_old_call(clause) {
                    return Err(Diagnostic::new(
                        clause.span,
                        "E002",
                        "`old(...)` is only allowed in `ensures`; in `requires` the value is already the entry value",
                    ));
                }
            }
            // Closure55-a: keep the clauses on the method in
            // every parse mode. A required method's contract
            // is inherited through the registry below; a
            // default method's synthesized copy is wrapped
            // from these clauses per impl.
            let written = (requires.clone(), ensures.clone());
            if !requires.is_empty() || !ensures.is_empty() {
                self.seeded_contract_keys
                    .remove(&(name.clone(), mname.clone()));
                self.contract_registry
                    .entry(name.clone())
                    .or_default()
                    .insert(
                        mname.clone(),
                        MethodContract {
                            param_names: params.iter().map(|(n, _, _)| n.clone()).collect(),
                            requires,
                            ensures,
                        },
                    );
            }
            // Closure55-a: a trait method may carry a
            // default body instead of `;` (the guide has
            // always claimed default methods; the parser
            // used to reject the body). The body is
            // synthesized into each impl that does not
            // provide the method (`synthesize_trait_defaults`).
            let body = if *self.peek() == Tok::LBrace {
                Some(self.parse_block()?)
            } else {
                self.expect(&Tok::Semi, "`;` or a default method body")?;
                None
            };
            methods.push(TraitMethod {
                requires: written.0,
                ensures: written.1,
                name: mname,
                type_params: mtype_params,
                is_async: async_prefix || async_postfix,
                is_pure,
                annotations: manns,
                async_postfix,
                span: mspan.with_end(self.prev_span()),
                params,
                ret,
                body,
            });
        }
        self.expect(&Tok::RBrace, "`}`")?;
        Ok(TraitDecl {
            name,
            span,
            type_params,
            methods,
            assoc_types,
            supertraits,
            is_interface,
            annotations: if self.preserve_source {
                anns
            } else {
                Vec::new()
            },
        })
    }

    fn parse_type_alias(&mut self, anns: Vec<Annotation>) -> PResult<TypeAliasDecl> {
        let span = self.expect(&Tok::Type, "`type`")?;
        let (name, _) = self.ident()?;
        // Closure63-a: generic aliases, with the same
        // parameter/bound/`where` syntax as generic
        // structs and functions.
        let mut type_params = self.parse_type_params()?;
        self.parse_where_bounds(&mut type_params)?;
        for (i, (param, _)) in type_params.iter().enumerate() {
            if type_params[..i].iter().any(|(n, _)| n == param) {
                return Err(Diagnostic::new(
                    span,
                    "E002",
                    format!("duplicate type parameter `{param}` in type alias `{name}`"),
                ));
            }
        }
        self.expect(&Tok::Eq, "`=`")?;
        let ty = self.parse_type()?;
        // `type A<T> = List<T> where T: Speak;` is
        // accepted as well as the where-before-`=`
        // form; both merge into the parameter bounds.
        self.parse_where_bounds(&mut type_params)?;
        self.expect(&Tok::Semi, "`;`")?;
        Ok(TypeAliasDecl {
            name,
            span,
            type_params,
            ty,
            annotations: if self.preserve_source {
                anns
            } else {
                Vec::new()
            },
        })
    }

    fn parse_type(&mut self) -> PResult<TypeExpr> {
        self.enter()?;
        self.split_gt_span = None;
        let r = self.parse_type_inner();
        self.leave();
        // Record the type's last token as its span end, so
        // the formatter can keep a comment after the last
        // sub-type inside the type (`List<Int /* c */>`,
        // closure21 stage 9). Start line/col are unchanged,
        // so diagnostics are unaffected.
        let split_gt = self.split_gt_span.take();
        r.map(|mut t| {
            let end = split_gt.unwrap_or_else(|| self.prev_span());
            let span = match &mut t {
                TypeExpr::Named(_, span)
                | TypeExpr::Option(_, span)
                | TypeExpr::Result(_, _, span)
                | TypeExpr::List(_, span)
                | TypeExpr::Tuple(_, span)
                | TypeExpr::Generic(_, _, span)
                | TypeExpr::Fn(_, _, span)
                | TypeExpr::Ref(_, _, span) => span,
            };
            *span = span.with_end(end);
            t
        })
    }

    fn parse_type_inner(&mut self) -> PResult<TypeExpr> {
        let span = self.span();
        // Closure28-c: `pure fn(A) -> R`, a closure
        // parameter whose purity is tracked. Encoded
        // like `$async_fn`; checker/fmt/yir decode it.
        if matches!(self.peek(), Tok::Ident(n) if n == "pure") && *self.peek2() == Tok::Fn {
            let span = self.bump().span; // `pure`
            let inner = self.parse_type()?;
            return match inner {
                TypeExpr::Fn(..) => {
                    Ok(TypeExpr::Generic("$pure_fn".to_string(), vec![inner], span))
                }
                _ => Err(Diagnostic::new(
                    span,
                    "E002",
                    "`pure` in a type must precede `fn`, as in `pure fn(Int) -> Int`",
                )),
            };
        }
        if self.eat(&Tok::Async) {
            // `async fn(A) -> R`: a callable whose call returns
            // `Task<R>`. Encoded with a `$`-name user code cannot
            // write; checker/yir/fmt decode it (see GRAMMAR.ebnf).
            let inner = self.parse_type()?;
            return match inner {
                TypeExpr::Fn(..) => Ok(TypeExpr::Generic(
                    "$async_fn".to_string(),
                    vec![inner],
                    span,
                )),
                _ => Err(Diagnostic::new(
                    span,
                    "E002",
                    "`async` in a type must precede `fn`, as in `async fn(Int) -> Int`",
                )),
            };
        }
        if self.eat(&Tok::Fn) {
            self.expect(&Tok::LParen, "`(`")?;
            let mut params = Vec::new();
            if *self.peek() != Tok::RParen {
                loop {
                    params.push(self.parse_type()?);
                    if !self.eat(&Tok::Comma) {
                        break;
                    }
                }
            }
            self.expect(&Tok::RParen, "`)`")?;
            self.expect(&Tok::Arrow, "`->`")?;
            let ret = self.parse_type()?;
            return Ok(TypeExpr::Fn(params, Box::new(ret), span));
        }
        if self.eat(&Tok::Question) {
            // `?T` is `Option<T>`.
            let inner = self.parse_type()?;
            return Ok(TypeExpr::Option(Box::new(inner), span));
        }
        if self.eat(&Tok::Amp) {
            let mutable = self.eat(&Tok::Mut);
            let inner = self.parse_type()?;
            return Ok(TypeExpr::Ref(mutable, Box::new(inner), span));
        }
        if self.eat(&Tok::LParen) {
            let mut tys = Vec::new();
            if *self.peek() != Tok::RParen {
                loop {
                    tys.push(self.parse_type()?);
                    if !self.eat(&Tok::Comma) {
                        break;
                    }
                    if *self.peek() == Tok::RParen {
                        break;
                    }
                }
            }
            self.expect(&Tok::RParen, "`)`")?;
            return Ok(TypeExpr::Tuple(tys, span));
        }
        if matches!(self.peek(), Tok::Ident(n) if n == "dyn")
            && matches!(self.peek2(), Tok::Ident(_))
        {
            self.bump(); // `dyn`
                         // Closure29-d: associated-type bindings
                         // (`dyn Iter<Item = Int>`) ride after the
                         // trait name as `$assoc_bind` arguments.
            let (tname, targs, tassoc, trait_span) = self.parse_trait_use_parts()?;
            let trait_name = self.encode_trait_use(tname, &targs);
            let mut dyn_args = vec![TypeExpr::Named(trait_name, trait_span)];
            for (aname, aty, aspan) in tassoc {
                dyn_args.push(TypeExpr::Generic(
                    "$assoc_bind".to_string(),
                    vec![TypeExpr::Named(aname, aspan), aty],
                    aspan,
                ));
            }
            return Ok(TypeExpr::Generic(
                "$dyn".to_string(),
                dyn_args,
                span.with_end(self.prev_span()),
            ));
        }
        // Closure23r2: a hyphenated names-import rename
        // in type position (`let b: My-Box<Int>`).
        let (name, _) = match self.eat_hyphenated_rename() {
            Some(pair) => pair,
            None => self.ident()?,
        };
        match name.as_str() {
            "Array" if *self.peek() == Tok::Lt => {
                self.expect(&Tok::Lt, "`<`")?;
                let inner = self.parse_type()?;
                self.expect(&Tok::Comma, "`,`")?;
                let n = match self.peek().clone() {
                    Tok::Int(v) if v >= 0 => {
                        self.bump();
                        v as usize
                    }
                    _ => {
                        return Err(Diagnostic::new(
                            self.span(),
                            "E002",
                            "`Array<T, N>` needs a non-negative integer literal length, e.g. `Array<Int, 3>`",
                        ))
                    }
                };
                self.expect_gt()?;
                Ok(TypeExpr::Generic(
                    "Array".to_string(),
                    vec![inner, TypeExpr::Named(format!("$const{n}"), span)],
                    span,
                ))
            }
            "Option" if *self.peek() == Tok::Lt => {
                self.expect(&Tok::Lt, "`<`")?;
                let inner = self.parse_type()?;
                self.expect_gt()?;
                Ok(TypeExpr::Option(Box::new(inner), span))
            }
            "Result" if *self.peek() == Tok::Lt => {
                self.expect(&Tok::Lt, "`<`")?;
                let ok = self.parse_type()?;
                self.expect(&Tok::Comma, "`,`")?;
                let err = self.parse_type()?;
                self.expect_gt()?;
                Ok(TypeExpr::Result(Box::new(ok), Box::new(err), span))
            }
            "List" if *self.peek() == Tok::Lt => {
                self.expect(&Tok::Lt, "`<`")?;
                let inner = self.parse_type()?;
                self.expect_gt()?;
                Ok(TypeExpr::List(Box::new(inner), span))
            }
            _ => {
                // Closure23: an import-qualified type
                // (`b::Box`, `core-lib::Box`), optionally
                // generic (`b::Box<Int>`): `$assoc` with
                // the type arguments after owner/member,
                // which the loader rewrites to the target
                // declaration (keeping the arguments).
                let name = if self.hyphenated_continuation_ahead() {
                    self.parse_hyphenated_segments(name)?
                } else {
                    name
                };
                if self.eat(&Tok::ColonColon) {
                    let (mut assoc, _) = self.ident()?;
                    // Closure28-c: chained qualifier
                    // (`m::lib::Thing`): the member
                    // carries the rest of the path, the
                    // loader binds the longest key.
                    while *self.peek() == Tok::ColonColon && matches!(self.peek2(), Tok::Ident(_)) {
                        self.bump(); // `::`
                        let (next, _) = self.ident()?;
                        assoc = format!("{assoc}::{next}");
                    }
                    let mut args = vec![TypeExpr::Named(name, span), TypeExpr::Named(assoc, span)];
                    if self.eat(&Tok::Lt) {
                        loop {
                            args.push(self.parse_type()?);
                            if !self.eat(&Tok::Comma) {
                                break;
                            }
                        }
                        self.expect_gt()?;
                    }
                    return Ok(TypeExpr::Generic("$assoc".to_string(), args, span));
                }
                if self.eat(&Tok::Lt) {
                    let mut args = Vec::new();
                    loop {
                        args.push(self.parse_type()?);
                        if !self.eat(&Tok::Comma) {
                            break;
                        }
                    }
                    self.expect_gt()?;
                    // `Box<Int>::Item`: associated type
                    // of a generic owner, encoded
                    // `$assoc_owner` so it cannot be
                    // confused with `alias::Box<Int>`.
                    if self.eat(&Tok::ColonColon) {
                        let (assoc, _) = self.ident()?;
                        return Ok(TypeExpr::Generic(
                            "$assoc_owner".to_string(),
                            vec![
                                TypeExpr::Generic(name, args, span),
                                TypeExpr::Named(assoc, span),
                            ],
                            span,
                        ));
                    }
                    Ok(TypeExpr::Generic(name, args, span))
                } else {
                    Ok(TypeExpr::Named(name, span))
                }
            }
        }
    }

    fn parse_block(&mut self) -> PResult<Block> {
        self.enter()?;
        let r = self.parse_block_inner();
        self.leave();
        r
    }

    /// Rename map for the local functions visible through
    /// `chain` (frame ids, outermost first): an inner
    /// block's local shadows an enclosing one of the same
    /// name, and any local shadows a top-level function.
    fn local_rename_map(&self, chain: &[usize]) -> std::collections::HashMap<String, Expr> {
        let mut map = std::collections::HashMap::new();
        for &frame in chain {
            if let Some(locals) = self.local_frames.get(frame) {
                for (original, mangled) in locals {
                    map.insert(original.clone(), name_ex(mangled, Span::default()));
                }
            }
        }
        map
    }

    fn parse_block_inner(&mut self) -> PResult<Block> {
        let span = self.expect(&Tok::LBrace, "`{`")?;
        let saved = self.no_struct_lit;
        self.no_struct_lit = false;
        // Closure56-a: one local-function frame per block.
        self.local_frames.push(Vec::new());
        self.local_frame_stack.push(self.local_frames.len() - 1);
        let contents = self.parse_block_contents();
        self.local_frame_stack.pop();
        let (mut stmts, mut tail) = match contents {
            Ok(pair) => pair,
            Err(e) => {
                self.no_struct_lit = saved;
                return Err(e);
            }
        };
        if let Some(last) = stmts.last_mut() {
            let end = self.prev_span();
            set_stmt_end(last, end);
        }
        if let Some(tail) = &mut tail {
            let end = self.prev_span();
            tail.span = tail.span.with_end(end);
        }
        let close = self.expect(&Tok::RBrace, "`}`")?;
        self.no_struct_lit = saved;
        Ok(Block {
            stmts,
            tail,
            span: span.with_end(close),
        })
    }

    /// Statements and tail of a block whose `{` is already
    /// consumed, up to (not including) the closing `}`. Split
    /// out so a pattern `let` (`let Some(x) = o else { ... }`,
    /// `let Point { x, .. } = p;`) can parse the rest of the
    /// block as its continuation: the desugaring is a `match`
    /// whose matching arm body is everything that follows, so
    /// the pattern bindings are in scope for the rest of the
    /// block exactly as written.
    fn parse_block_contents(&mut self) -> PResult<(Vec<Stmt>, Option<Box<Expr>>)> {
        let mut stmts = Vec::new();
        let mut tail = None;
        while *self.peek() != Tok::RBrace {
            if *self.peek() == Tok::Eof {
                return Err(self.err_expected("`}`"));
            }
            // The previous statement's end is the last token
            // consumed before this one starts (comments are
            // not tokens), recorded for comment attachment.
            if let Some(last) = stmts.last_mut() {
                let end = self.prev_span();
                set_stmt_end(last, end);
            }
            // Closure56-a: a local function may carry the
            // same modifiers as a top-level one (`pure fn`,
            // `inline fn`, `tailrec fn`, `generator fn`,
            // `lazy generator fn`); only plain `fn`/`async
            // fn` used to be recognised in a block, so the
            // modifier forms were parse errors.
            // Closure58-a: annotations on a local function
            // (`@must_use fn`, `@deprecated("x") fn`,
            // `@allow(deprecated) fn`) parse and enforce
            // exactly as on a top-level function; they used
            // to be "expected expression, found `@`". An
            // annotation before anything else in a block
            // gets that diagnostic by name instead.
            if *self.peek() == Tok::At {
                if self.at_annotated_local_fn() {
                    let anns = self.parse_annotations()?;
                    return self.finish_local_fn(stmts, anns);
                }
                return Err(Diagnostic::new(
                    self.span(),
                    "E205",
                    "annotations inside a block can only annotate a local function declaration",
                ));
            }
            if self.at_fn_modifier_decl()
                || self.at_generator_decl()
                || self.at_lazy_generator_decl()
            {
                return self.finish_local_fn(stmts, Vec::new());
            }
            match self.peek() {
                Tok::Let | Tok::Var => {
                    if self.let_starts_pattern() {
                        return self.finish_let_pattern(stmts);
                    }
                    stmts.push(self.parse_let()?);
                }
                Tok::Return => {
                    let sp = self.bump().span;
                    let value = if *self.peek() == Tok::Semi {
                        None
                    } else {
                        Some(self.parse_expr()?)
                    };
                    self.expect(&Tok::Semi, "`;`")?;
                    stmts.push(Stmt::Return(value, sp));
                }
                Tok::Break => {
                    let sp = self.bump().span;
                    let label = match self.peek().clone() {
                        Tok::Ident(name) => {
                            self.bump();
                            Some(name)
                        }
                        _ => None,
                    };
                    self.expect(&Tok::Semi, "`;` after `break`")?;
                    stmts.push(Stmt::Break(label, sp));
                }
                Tok::Continue => {
                    let sp = self.bump().span;
                    let label = match self.peek().clone() {
                        Tok::Ident(name) => {
                            self.bump();
                            Some(name)
                        }
                        _ => None,
                    };
                    self.expect(&Tok::Semi, "`;` after `continue`")?;
                    stmts.push(Stmt::Continue(label, sp));
                }
                Tok::If => {
                    // if-statement, or if-expression as tail / expr-statement
                    let stmt = self.parse_if_stmt()?;
                    // Closure52-a: a trailing `if .. { v }
                    // else { w }` (or `else if` chain, or
                    // `if let`) is the block's value, exactly
                    // like a trailing `match`. It used to stay
                    // a statement, so `fn f() -> Int { if c
                    // { 1 } else { 2 } }` drew "may finish
                    // without returning" and a nested
                    // if-expression branch drew "expected
                    // Unit, found Int", while the `match`
                    // forms worked. Only value-producing
                    // branches convert (both branch blocks
                    // have a tail), so statement ifs whose
                    // branches end in `;` or `return` are
                    // unchanged; preserve mode (the
                    // formatter) keeps the statement form.
                    if !self.preserve_source && *self.peek() == Tok::RBrace {
                        match Self::if_stmt_tail(stmt) {
                            Ok(expr) => {
                                tail = Some(Box::new(expr));
                            }
                            Err(stmt) => stmts.push(*stmt),
                        }
                    } else {
                        stmts.push(stmt);
                    }
                }
                Tok::While => stmts.push(self.parse_while(None)?),
                Tok::Loop => stmts.push(self.parse_loop(None)?),
                Tok::For => stmts.push(self.parse_for(None)?),
                Tok::Defer => stmts.push(self.parse_defer()?),
                Tok::Select => stmts.push(self.parse_select()?),
                Tok::Guard => {
                    if *self.peek2() == Tok::Let {
                        return self.finish_guard_let(stmts);
                    }
                    stmts.push(self.parse_guard()?);
                }
                Tok::Fn | Tok::Async => {
                    return self.finish_local_fn(stmts, Vec::new());
                }
                _ => {
                    // `label: while/for/loop ...` names a loop for
                    // `break label;` / `continue label;`.
                    if matches!(self.peek(), Tok::Ident(_)) && *self.peek2() == Tok::Colon {
                        let (label, lspan) = self.ident()?;
                        self.bump(); // `:`
                                     // Preserving parse: the statement
                                     // span starts at the label, so a
                                     // comment between `label:` and the
                                     // loop keyword is not claimed as a
                                     // leading comment (closure23
                                     // round 2).
                        let preserve = self.preserve_source;
                        let labeled = |stmt: Stmt| {
                            let mut stmt = stmt;
                            if preserve {
                                match &mut stmt {
                                    Stmt::While { span, .. }
                                    | Stmt::WhileLet { span, .. }
                                    | Stmt::For { span, .. }
                                    | Stmt::ForEach { span, .. } => {
                                        span.line = lspan.line;
                                        span.col = lspan.col;
                                    }
                                    _ => {}
                                }
                            }
                            stmt
                        };
                        match self.peek() {
                            Tok::While => {
                                let stmt = self.parse_while(Some(label))?;
                                stmts.push(labeled(stmt));
                                continue;
                            }
                            Tok::Loop => {
                                let stmt = self.parse_loop(Some(label))?;
                                stmts.push(labeled(stmt));
                                continue;
                            }
                            Tok::For => {
                                let stmt = self.parse_for(Some(label))?;
                                stmts.push(labeled(stmt));
                                continue;
                            }
                            _ => {
                                return Err(Diagnostic::new(
                                    lspan,
                                    "E002",
                                    format!(
                                        "label `{label}:` can only name a loop (`{label}: while ...`, `{label}: for ...` or `{label}: loop ...`)"
                                    ),
                                ))
                            }
                        }
                    }
                    // `yield from expr;` delegates to another
                    // generator (or a `List` of Copy elements):
                    // every value it produces is yielded here, in
                    // order, and closing this generator closes the
                    // inner one (the desugared `for` does that).
                    // `from` is contextual: `yield from;`,
                    // `yield from + 1;`, `yield from.field;` and
                    // `yield from(x);` still yield the variable
                    // named `from`.
                    if matches!(self.peek(), Tok::Ident(n) if n == "yield")
                        && matches!(self.peek2(), Tok::Ident(n) if n == "from")
                        && matches!(self.peek_at(2), Tok::Ident(_) | Tok::LBracket)
                    {
                        let sp = self.bump().span; // `yield`
                        self.bump(); // `from`
                        let iter = self.parse_expr()?;
                        self.expect(&Tok::Semi, "`;` after `yield from` expression")?;
                        if self.preserve_source {
                            stmts.push(Stmt::Expr(Expr {
                                kind: ExprKind::YieldFrom(Box::new(iter)),
                                span: sp,
                            }));
                            continue;
                        }
                        stmts.push(Stmt::ForEach {
                            invariants: Vec::new(),
                            variant: None,
                            name: "$yield_from_value".to_string(),
                            pattern: None,
                            span: sp,
                            iter,
                            body: Block {
                                stmts: vec![Stmt::Expr(Expr {
                                    kind: ExprKind::Yield(Box::new(name_ex(
                                        "$yield_from_value",
                                        sp,
                                    ))),
                                    span: sp,
                                })],
                                tail: None,
                                span: sp,
                            },
                            label: None,
                        });
                        continue;
                    }
                    // `yield expr;` (generator bodies; elsewhere the
                    // checker rejects it as misplaced). `yield` stays
                    // an ordinary identifier when it cannot start a
                    // yield statement (`yield = 1;`, `yield(x);`,
                    // `yield + 1;`, `yield;`).
                    if matches!(self.peek(), Tok::Ident(n) if n == "yield")
                        && (self.in_generator > 0
                            || matches!(
                                self.peek2(),
                                Tok::Int(_)
                                    | Tok::Float(_)
                                    | Tok::Str(_)
                                    | Tok::Interp(_)
                                    | Tok::True
                                    | Tok::False
                                    | Tok::Ident(_)
                                    | Tok::Minus
                                    | Tok::Bang
                                    | Tok::Tilde
                                    | Tok::Amp
                                    | Tok::LBracket
                                    | Tok::If
                                    | Tok::Match
                                    | Tok::Await
                            ))
                        && !matches!(
                            self.peek2(),
                            Tok::Semi
                                | Tok::Eq
                                | Tok::PlusEq
                                | Tok::MinusEq
                                | Tok::StarEq
                                | Tok::SlashEq
                                | Tok::PercentEq
                                | Tok::AmpEq
                                | Tok::PipeEq
                                | Tok::CaretEq
                                | Tok::ShlEq
                                | Tok::ShrEq
                                | Tok::Dot
                                | Tok::Question
                        )
                    {
                        let sp = self.bump().span; // `yield`
                        let value = self.parse_expr()?;
                        self.expect(&Tok::Semi, "`;` after `yield` expression")?;
                        stmts.push(Stmt::Expr(Expr {
                            kind: ExprKind::Yield(Box::new(value)),
                            span: sp,
                        }));
                        continue;
                    }
                    let expr = self.parse_expr()?;
                    let compound = match self.peek() {
                        Tok::PlusEq => Some(BinOp::Add),
                        Tok::MinusEq => Some(BinOp::Sub),
                        Tok::StarEq => Some(BinOp::Mul),
                        Tok::SlashEq => Some(BinOp::Div),
                        Tok::PercentEq => Some(BinOp::Mod),
                        Tok::AmpEq => Some(BinOp::BitAnd),
                        Tok::PipeEq => Some(BinOp::BitOr),
                        Tok::CaretEq => Some(BinOp::BitXor),
                        Tok::ShlEq => Some(BinOp::Shl),
                        Tok::ShrEq => Some(BinOp::Shr),
                        _ => None,
                    };
                    if let Some(op) = compound {
                        let sp = expr.span;
                        self.bump();
                        let value = self.parse_expr()?;
                        self.expect(&Tok::Semi, "`;`")?;
                        stmts.push(Stmt::Assign {
                            place: expr,
                            value,
                            span: sp,
                            compound: Some(op),
                        });
                    } else if *self.peek() == Tok::Eq {
                        let sp = expr.span;
                        self.bump();
                        let value = self.parse_expr()?;
                        self.expect(&Tok::Semi, "`;`")?;
                        stmts.push(Stmt::Assign {
                            place: expr,
                            value,
                            span: sp,
                            compound: None,
                        });
                    } else if self.eat(&Tok::Semi) {
                        stmts.push(Stmt::Expr(expr));
                    } else if *self.peek() == Tok::RBrace {
                        tail = Some(Box::new(expr));
                    } else {
                        return Err(self.err_expected("`;` or `}`"));
                    }
                }
            }
        }
        if let Some(last) = stmts.last_mut() {
            let end = self.prev_span();
            set_stmt_end(last, end);
        }
        if let Some(tail) = &mut tail {
            let end = self.prev_span();
            tail.span = tail.span.with_end(end);
        }
        Ok((stmts, tail))
    }

    /// Does the `let`/`var` at the cursor bind a pattern (rather
    /// than a plain name with an optional type annotation)?
    /// Plain: `let x = ...`, `let x: Int = ...`. Pattern:
    /// `let Some(x) = ... else { ... }`, `let Point { x } = ...`,
    /// `let (a, Point { x }) = ...`, `let _ = ...`,
    /// `let n @ 1..=9 = ... else { ... }`.
    fn let_starts_pattern(&self) -> bool {
        match self.peek2() {
            // A plain tuple of names (`let (a, b) = pair;`) keeps
            // the historical iterative `LetTuple` parse, so a
            // block with thousands of them cannot overflow the
            // parser stack through continuation nesting.
            Tok::LParen => !self.plain_tuple_let_ahead(),
            Tok::Underscore
            | Tok::Int(_)
            | Tok::Minus
            | Tok::Str(_)
            | Tok::True
            | Tok::False
            | Tok::DotDot
            | Tok::DotDotEq => true,
            Tok::Ident(name) => {
                let upper = name.chars().next().is_some_and(|c| c.is_uppercase());
                match self.peek_at(2) {
                    // `let x @ pat = ...`
                    Tok::At => !upper,
                    // `let Some(x) = ...` / `let Point { x } = ...`
                    Tok::LParen | Tok::LBrace => upper,
                    // Closure23: a qualified pattern head
                    // (`let v2::Mood::Wild(n) = ... else`,
                    // `let core-lib::Mood::Wild(n) = ...`).
                    Tok::ColonColon | Tok::Minus => {
                        let mut i = self.pos + 1;
                        let mut qualified = false;
                        loop {
                            match self.toks.get(i + 1).map(|t| &t.tok) {
                                Some(Tok::ColonColon)
                                    if matches!(
                                        self.toks.get(i + 2).map(|t| &t.tok),
                                        Some(Tok::Ident(_))
                                    ) =>
                                {
                                    qualified = true;
                                    i += 2;
                                }
                                Some(Tok::Minus)
                                    if matches!(
                                        self.toks.get(i + 2).map(|t| &t.tok),
                                        Some(Tok::Ident(_))
                                    ) =>
                                {
                                    i += 2;
                                }
                                _ => break,
                            }
                        }
                        qualified
                            && matches!(
                                self.toks.get(i + 1).map(|t| &t.tok),
                                Some(Tok::LParen | Tok::LBrace | Tok::Eq)
                            )
                    }
                    _ => false,
                }
            }
            _ => false,
        }
    }

    /// Token scan: is this `let (name, _, ...) =` with only
    /// names/`_` inside the parentheses?
    fn plain_tuple_let_ahead(&self) -> bool {
        let mut i = self.pos + 2; // past `let` and `(`
        let mut names = 0usize;
        loop {
            match self.toks.get(i).map(|t| &t.tok) {
                Some(Tok::Ident(_)) | Some(Tok::Underscore) => {
                    names += 1;
                    i += 1;
                }
                Some(Tok::Comma) => i += 1,
                Some(Tok::RParen) => {
                    return names > 0
                        && matches!(self.toks.get(i + 1).map(|t| &t.tok), Some(Tok::Eq));
                }
                _ => return false,
            }
        }
    }

    /// Parse a pattern `let`/`var` and the rest of the enclosing
    /// block, returning the block contents with the desugared
    /// `match` as the tail:
    ///
    /// ```text
    /// let PAT = expr else { DIVERGE } REST
    ///   ==>  match expr { PAT => { REST }, _ => { DIVERGE } }
    /// let PAT = expr; REST            (PAT irrefutable)
    ///   ==>  match expr { PAT => { REST } }
    /// ```
    ///
    /// `var` makes every pattern binding mutable by shadowing it
    /// with a `var` copy at the top of REST. (A plain tuple of
    /// names never reaches here; it keeps the historical
    /// `LetTuple` node via `plain_tuple_let_ahead`.)
    /// `guard let x = option else { ... }`: bind `x` for
    /// the rest of the block when `option` is `Some`, else
    /// run the diverging else block. Desugars to the same
    /// continuation `match` as pattern `let ... else`.
    fn finish_guard_let(
        &mut self,
        mut stmts: Vec<Stmt>,
    ) -> PResult<(Vec<Stmt>, Option<Box<Expr>>)> {
        let span = self.bump().span; // `guard`
        self.bump(); // `let`
        self.meta_expanded = true;
        // Closure59-a: `guard let` takes a full pattern
        // (`guard let Option::Some(Option::Some(v)) = o
        // else { … }`), not only a plain name. A plain
        // name keeps the historical Option-unwrap meaning
        // and the source-preserving node; a compound
        // pattern desugars to the same continuation match
        // as pattern `let … else` (the formatter prints
        // that match, which is idempotent).
        let pattern = self.parse_pattern()?;
        let plain_name = match &pattern {
            Pattern::Binding(name) => Some(name.clone()),
            _ => None,
        };
        self.expect(&Tok::Eq, "`=` after `guard let` pattern")?;
        let scrutinee = self.parse_expr()?;
        self.expect(&Tok::Else, "`else` after `guard let` value")?;
        let els = self.parse_block()?;
        self.eat(&Tok::Semi);
        if !block_diverges_syntactic(&els) {
            return Err(Diagnostic::new(
                span,
                "E002",
                "the `else` block of `guard let` must exit the scope (`return`, `break` or `continue`)",
            ));
        }
        if self.preserve_source {
            if let Some(name) = plain_name.clone() {
                stmts.push(Stmt::GuardLet {
                    name,
                    // Record the end so a trailing comment
                    // after the else block stays trailing
                    // (closure23 round 2: it moved to a
                    // leading line on the second format).
                    span: span.with_end(self.prev_span()),
                    value: scrutinee,
                    els,
                });
                let (rest_stmts, rest_tail) = self.parse_block_contents()?;
                stmts.extend(rest_stmts);
                return Ok((stmts, rest_tail));
            }
        }
        if self.let_pattern_depth >= 64 {
            return Err(Diagnostic::new(
                span,
                "E002",
                "too many nested `guard let` bindings in one block (at most 64)",
            ));
        }
        self.let_pattern_depth += 1;
        let rest = self.parse_block_contents();
        self.let_pattern_depth -= 1;
        let (rest_stmts, rest_tail) = rest?;
        let match_expr = Expr {
            kind: ExprKind::Match(
                Box::new(scrutinee),
                vec![
                    Arm {
                        pattern: match plain_name {
                            Some(name) => {
                                Pattern::Variant("Some".to_string(), Pattern::bindings(vec![name]))
                            }
                            None => pattern,
                        },
                        guard: None,
                        body: ArmBody::Block(Block {
                            stmts: rest_stmts,
                            tail: rest_tail,
                            span,
                        }),
                        span,
                    },
                    Arm {
                        pattern: Pattern::Wildcard,
                        guard: None,
                        body: ArmBody::Block(els),
                        span,
                    },
                ],
            ),
            span,
        };
        stmts.push(Stmt::Expr(match_expr));
        Ok((stmts, None))
    }

    /// Local function declaration inside a block: hoisted
    /// to a mangled top-level function (it cannot capture
    /// locals — pass them as parameters). Closure56-a:
    /// hoisting is real now. The declaration is registered
    /// in its block's frame; uses in the rest of the block
    /// and in the statements before it (the guide has
    /// always said local functions are hoisted) are renamed
    /// through the visible frame chain, and the body itself
    /// is renamed at the end of the parse, when sibling and
    /// enclosing locals declared later are known too — so
    /// mutual recursion, a sibling calling an earlier (or
    /// later) local, and a nested local calling an enclosing
    /// one all resolve, and a local shadows a top-level
    /// function of the same name everywhere in its scope.
    /// Overloads in one block share the mangled name, so
    /// they resolve by parameter types and a duplicate
    /// signature is diagnosed, instead of the last
    /// declaration silently winning every call.
    fn finish_local_fn(
        &mut self,
        mut stmts: Vec<Stmt>,
        anns: Vec<Annotation>,
    ) -> PResult<(Vec<Stmt>, Option<Box<Expr>>)> {
        self.meta_expanded = true;
        let (mut decl, meta, mut extra) = self.parse_fn(None, anns, false)?;
        if self.preserve_source {
            stmts.push(Stmt::LocalFn(Box::new(decl)));
            let (rest_stmts, rest_tail) = self.parse_block_contents()?;
            stmts.extend(rest_stmts);
            return Ok((stmts, rest_tail));
        }
        if decl.is_static {
            return Err(Diagnostic::new(
                decl.span,
                "E002",
                "`static` is only for associated methods in an `impl` or `class`; a local function cannot be `static`",
            ));
        }
        let original = decl.name.clone();
        if self.local_frame_stack.is_empty() {
            self.local_frames.push(Vec::new());
            self.local_frame_stack.push(self.local_frames.len() - 1);
        }
        let frame = *self.local_frame_stack.last().unwrap();
        let mangled = match self.local_frames[frame]
            .iter()
            .find(|(name, _)| *name == original)
        {
            Some((_, mangled)) => mangled.clone(),
            None => {
                let mangled = format!("$local${frame}${original}");
                self.local_frames[frame].push((original.clone(), mangled.clone()));
                mangled
            }
        };
        decl.name = mangled.clone();
        // Synthetic companions (contract inner, lazy
        // generator producer) are named after the written
        // name; two same-named locals in different blocks
        // collided on `$contract$f` and leaked the internal
        // name in a duplicate-overload diagnostic. Rename
        // them after the mangled name and fix references.
        let mut companion_rename: std::collections::HashMap<String, Expr> =
            std::collections::HashMap::new();
        for inner in &mut extra {
            for prefix in ["$contract$", "$lazy$"] {
                if inner.name == format!("{prefix}{original}") {
                    let renamed = format!("{prefix}{mangled}");
                    companion_rename.insert(inner.name.clone(), name_ex(&renamed, inner.span));
                    inner.name = renamed;
                }
            }
        }
        if !companion_rename.is_empty() {
            rename_names_block(&mut decl.body, &companion_rename);
            for inner in &mut extra {
                rename_names_block(&mut inner.body, &companion_rename);
            }
        }
        // The named/default/variadic candidate `parse_fn`
        // registered under the written name belongs to this
        // local; move it under the mangled name so it
        // neither resolves top-level calls of the same name
        // nor is shadowed by them.
        if let Some(candidates) = self.fn_sigs.get_mut(&original) {
            if let Some(candidate) = candidates.pop() {
                self.fn_sigs
                    .entry(mangled.clone())
                    .or_default()
                    .push(candidate);
            }
        }
        let chain = self.local_frame_stack.clone();
        let params: Vec<String> = decl.params.iter().map(|(n, _, _)| n.clone()).collect();
        self.local_fn_renames
            .push((self.local_fns.len(), chain.clone(), params));
        self.local_fns.push(Item::Fn(decl));
        for inner in extra {
            let params: Vec<String> = inner.params.iter().map(|(n, _, _)| n.clone()).collect();
            self.local_fn_renames
                .push((self.local_fns.len(), chain.clone(), params));
            self.local_fns.push(Item::Fn(inner));
        }
        self.local_fns.extend(meta);
        let (mut rest_stmts, mut rest_tail) = self.parse_block_contents()?;
        let mut rest_block = Block {
            stmts: std::mem::take(&mut rest_stmts),
            tail: rest_tail.take(),
            span: self.span(),
        };
        // Uses after this declaration: every local visible
        // here (enclosing frames as declared so far, this
        // block's locals declared so far — a later sibling
        // is renamed when its own declaration is reached,
        // through the segment before it and its rest).
        let rename = self.local_rename_map(&chain);
        rename_names_block(&mut rest_block, &rename);
        // Uses before this declaration in the same block:
        // the rest of the block has been parsed by now, so
        // this block's frame is complete and forward
        // references to any of its locals resolve.
        let mut before_block = Block {
            stmts: std::mem::take(&mut stmts),
            tail: None,
            span: self.span(),
        };
        rename_names_block(&mut before_block, &rename);
        let mut out = before_block.stmts;
        out.extend(rest_block.stmts);
        Ok((out, rest_block.tail))
    }

    fn finish_let_pattern(&mut self, stmts: Vec<Stmt>) -> PResult<(Vec<Stmt>, Option<Box<Expr>>)> {
        let mutable = *self.peek() == Tok::Var;
        let span = self.bump().span; // `let` / `var`
        let pattern = self.parse_pattern()?;
        self.expect(&Tok::Eq, "`=` after `let` pattern")?;
        let scrutinee = self.parse_expr()?;
        let els = if self.eat(&Tok::Else) {
            let block = self.parse_block()?;
            self.eat(&Tok::Semi);
            Some(block)
        } else {
            self.expect(&Tok::Semi, "`;`")?;
            None
        };
        let refutable = self.pattern_is_refutable(&pattern);
        match &els {
            None if refutable => {
                return Err(Diagnostic::new(
                    span,
                    "E002",
                    "this pattern can fail to match, so it needs an `else` block that exits the scope: `let Some(x) = value else { return 0; }`",
                ));
            }
            Some(_) if !refutable => {
                return Err(Diagnostic::new(
                    span,
                    "E002",
                    "this pattern always matches, so the `else` block can never run; remove the `else` block",
                ));
            }
            Some(block) if !block_diverges_syntactic(block) => {
                return Err(Diagnostic::new(
                    span,
                    "E002",
                    "`let ... else` block must exit the scope (`return`, `break`, `continue`, or `panic(...)`), because the pattern bindings are not available after it",
                ));
            }
            _ => {}
        }
        if self.preserve_source {
            let mut stmts = stmts;
            stmts.push(Stmt::LetPattern {
                pattern,
                mutable,
                value: scrutinee,
                els,
                span: span.with_end(self.prev_span()),
            });
            let (rest_stmts, rest_tail) = self.parse_block_contents()?;
            stmts.extend(rest_stmts);
            return Ok((stmts, rest_tail));
        }
        // The rest of the block is the matching arm's body. The
        // depth cap keeps a long run of pattern `let`s a
        // diagnostic instead of a stack overflow in the
        // parser/checker/lowering recursion over the nested
        // `match`es this desugaring builds.
        if self.let_pattern_depth >= 64 {
            return Err(Diagnostic::new(
                span,
                "E002",
                "too many nested pattern `let` bindings in one block (at most 64); split the rest into a helper function",
            ));
        }
        self.let_pattern_depth += 1;
        let rest = self.parse_block_contents();
        self.let_pattern_depth -= 1;
        let (mut rest_stmts, rest_tail) = rest?;
        if mutable {
            let mut bound = Vec::new();
            collect_pattern_bindings(&pattern, &mut bound);
            let mut shadows: Vec<Stmt> = bound
                .into_iter()
                .map(|name| Stmt::Let {
                    value: Expr {
                        kind: ExprKind::Name(name.clone()),
                        span,
                    },
                    name,
                    span,
                    mutable: true,
                    ty: None,
                })
                .collect();
            shadows.append(&mut rest_stmts);
            rest_stmts = shadows;
        }
        let mut arms = vec![Arm {
            pattern,
            guard: None,
            body: ArmBody::Block(Block {
                stmts: rest_stmts,
                tail: rest_tail,
                span,
            }),
            span,
        }];
        if let Some(block) = els {
            arms.push(Arm {
                pattern: Pattern::Wildcard,
                guard: None,
                body: ArmBody::Block(block),
                span,
            });
        }
        let matched = Expr {
            kind: ExprKind::Match(Box::new(scrutinee), arms),
            span,
        };
        Ok((stmts, Some(Box::new(matched))))
    }

    fn parse_let(&mut self) -> PResult<Stmt> {
        let mutable = *self.peek() == Tok::Var;
        let span = self.bump().span;
        if self.eat(&Tok::LParen) {
            let mut names = Vec::new();
            loop {
                if self.eat(&Tok::Underscore) {
                    names.push("_".to_string());
                } else {
                    names.push(self.ident()?.0);
                }
                if !self.eat(&Tok::Comma) {
                    break;
                }
                if *self.peek() == Tok::RParen {
                    break;
                }
            }
            self.expect(&Tok::RParen, "`)`")?;
            self.expect(&Tok::Eq, "`=`")?;
            let value = self.parse_expr()?;
            self.expect(&Tok::Semi, "`;`")?;
            return Ok(Stmt::LetTuple {
                names,
                span,
                mutable,
                value,
            });
        }
        let (name, _) = self.ident()?;
        let ty = if self.eat(&Tok::Colon) {
            Some(self.parse_type()?)
        } else {
            None
        };
        self.expect(&Tok::Eq, "`=`")?;
        let value = self.parse_expr()?;
        self.expect(&Tok::Semi, "`;`")?;
        Ok(Stmt::Let {
            name,
            span,
            mutable,
            ty,
            value,
        })
    }

    fn parse_cond(&mut self) -> PResult<Expr> {
        let saved = self.no_struct_lit;
        self.no_struct_lit = true;
        let e = self.parse_expr();
        self.no_struct_lit = saved;
        e
    }

    /// Closure52-a: a trailing if-statement whose branches
    /// both produce a value becomes the block tail
    /// expression; anything else is handed back unchanged.
    /// An `if let` already desugars to a `Stmt::Expr`
    /// (match) outside preserve mode, so it converts
    /// directly. An `else if` chain converts recursively,
    /// the inner if becoming the else block's tail.
    fn if_stmt_tail(stmt: Stmt) -> Result<Expr, Box<Stmt>> {
        match stmt {
            Stmt::Expr(expr) => Ok(expr),
            Stmt::If {
                cond,
                then,
                els: Some(els),
                span,
            } if then.tail.is_some() => match *els {
                StmtOrBlock::Block(els) if els.tail.is_some() => Ok(Expr {
                    kind: ExprKind::If(Box::new(cond), then, els),
                    span,
                }),
                StmtOrBlock::If(inner) => match Self::if_stmt_tail(*inner) {
                    Ok(inner_expr) => Ok(Expr {
                        kind: ExprKind::If(
                            Box::new(cond),
                            then,
                            Block {
                                stmts: Vec::new(),
                                tail: Some(Box::new(inner_expr)),
                                span,
                            },
                        ),
                        span,
                    }),
                    Err(inner) => Err(Box::new(Stmt::If {
                        cond,
                        then,
                        els: Some(Box::new(StmtOrBlock::If(inner))),
                        span,
                    })),
                },
                els => Err(Box::new(Stmt::If {
                    cond,
                    then,
                    els: Some(Box::new(els)),
                    span,
                })),
            },
            stmt => Err(Box::new(stmt)),
        }
    }

    fn parse_if_stmt(&mut self) -> PResult<Stmt> {
        self.enter()?;
        let r = self.parse_if_stmt_inner();
        self.leave();
        r
    }

    /// Scrutinee / condition segment of a let-chain. Parsed
    /// below `&&`/`||` so the chain can continue, with struct
    /// literals disabled so the following `{` starts the body
    /// block (parenthesize a struct literal scrutinee), and
    /// pipelines still allowed: `if let Some(v) = xs |> first`.
    fn parse_chain_expr(&mut self) -> PResult<Expr> {
        let saved = self.no_struct_lit;
        self.no_struct_lit = true;
        let mut lhs = self.parse_bitor();
        if lhs.is_ok() {
            let mut chain = 0usize;
            while *self.peek() == Tok::PipeGt {
                if let Err(e) = self.chain_tick(&mut chain) {
                    lhs = Err(e);
                    break;
                }
                let span = self.bump().span;
                match self.parse_unary() {
                    Ok(rhs) => match self.pipeline_join(lhs.unwrap(), rhs, span) {
                        Ok(joined) => lhs = Ok(joined),
                        Err(e) => {
                            lhs = Err(e);
                            break;
                        }
                    },
                    Err(e) => {
                        lhs = Err(e);
                        break;
                    }
                }
            }
        }
        self.no_struct_lit = saved;
        lhs
    }

    /// Parse `let PAT = expr (&& (let PAT = expr | cond))*`
    /// after the leading `if`/`while`. The cursor is on the
    /// first `let`.
    fn parse_let_chain(&mut self, kw: &str) -> PResult<Vec<LetChainSeg>> {
        let mut segs = Vec::new();
        loop {
            if segs.len() >= 32 {
                return Err(Diagnostic::new(
                    self.span(),
                    "E002",
                    format!("`{kw} let` chain is too long (at most 32 segments)"),
                ));
            }
            let let_span = self.span();
            if self.eat(&Tok::Let) {
                let pattern = self.parse_pattern()?;
                if matches!(pattern, Pattern::Binding(_) | Pattern::Wildcard) {
                    return Err(Diagnostic::new(
                        self.span(),
                        "E002",
                        format!(
                            "`{kw} let` needs a pattern that can fail to match, such as `Some(x)`, `Ok(v)`, `1..=9` or `Point {{ x: 0, .. }}`"
                        ),
                    ));
                }
                self.expect(&Tok::Eq, "`=` after pattern")?;
                let scrutinee = self.parse_chain_expr()?;
                segs.push(LetChainSeg::Pattern(pattern, scrutinee, let_span));
            } else {
                let cond = self.parse_chain_expr()?;
                segs.push(LetChainSeg::Cond(cond));
            }
            if !self.eat(&Tok::AmpAmp) {
                break;
            }
        }
        Ok(segs)
    }

    /// Desugar a let-chain: pattern segments become `match`,
    /// condition segments become `if`, both nesting into
    /// `then`, with `els` cloned as every segment's failure
    /// branch (exactly one copy runs).
    fn build_let_chain(segs: Vec<LetChainSeg>, then: Block, els: Block, span: Span) -> Expr {
        let mut inner = then;
        for seg in segs.into_iter().rev() {
            let expr = match seg {
                LetChainSeg::Pattern(pattern, scrutinee, _) => Expr {
                    kind: ExprKind::Match(
                        Box::new(scrutinee),
                        vec![
                            Arm {
                                pattern,
                                guard: None,
                                body: ArmBody::Block(inner),
                                span,
                            },
                            Arm {
                                pattern: Pattern::Wildcard,
                                guard: None,
                                body: ArmBody::Block(els.clone()),
                                span,
                            },
                        ],
                    ),
                    span,
                },
                LetChainSeg::Cond(cond) => Expr {
                    kind: ExprKind::If(Box::new(cond), inner, els.clone()),
                    span,
                },
            };
            inner = Block {
                stmts: Vec::new(),
                tail: Some(Box::new(expr)),
                span,
            };
        }
        match inner.tail {
            Some(expr) => *expr,
            None => Expr {
                kind: ExprKind::Block(inner),
                span,
            },
        }
    }

    fn parse_if_stmt_inner(&mut self) -> PResult<Stmt> {
        let span = self.expect(&Tok::If, "`if`")?;
        if *self.peek() == Tok::Let {
            let segs = self.parse_let_chain("if")?;
            let then = self.parse_block()?;
            if self.preserve_source {
                let els = if self.eat(&Tok::Else) {
                    if *self.peek() == Tok::If {
                        Some(Box::new(StmtOrBlock::If(Box::new(self.parse_if_stmt()?))))
                    } else {
                        Some(Box::new(StmtOrBlock::Block(self.parse_block()?)))
                    }
                } else {
                    None
                };
                return Ok(Stmt::IfLet {
                    segs,
                    then,
                    els,
                    span,
                });
            }
            let els = if self.eat(&Tok::Else) {
                if *self.peek() == Tok::If {
                    Block {
                        stmts: vec![self.parse_if_stmt()?],
                        tail: None,
                        span,
                    }
                } else {
                    self.parse_block()?
                }
            } else {
                Block {
                    stmts: Vec::new(),
                    tail: None,
                    span,
                }
            };
            return Ok(Stmt::Expr(Self::build_let_chain(segs, then, els, span)));
        }
        let cond = self.parse_cond()?;
        let then = self.parse_block()?;
        let els = if self.eat(&Tok::Else) {
            if *self.peek() == Tok::If {
                Some(Box::new(StmtOrBlock::If(Box::new(self.parse_if_stmt()?))))
            } else {
                Some(Box::new(StmtOrBlock::Block(self.parse_block()?)))
            }
        } else {
            None
        };
        Ok(Stmt::If {
            cond,
            then,
            els,
            span,
        })
    }

    /// Closure52-a: the block after `else` in value
    /// position: a plain block, or an `else if` /
    /// `else if let` chain of any depth (the inner
    /// if-expression becomes the block's tail). Plain
    /// if-expressions used to demand `{` after `else`,
    /// and `if let` expressions allowed only one chain
    /// link before demanding `{`.
    fn parse_else_block(&mut self, span: Span) -> PResult<Block> {
        if *self.peek() == Tok::If {
            let inner_span = self.span();
            self.bump(); // `if`
            let inner = self.parse_if_expr_value(inner_span)?;
            Ok(Block {
                stmts: Vec::new(),
                tail: Some(Box::new(inner)),
                span,
            })
        } else {
            self.parse_block()
        }
    }

    /// An if-expression (plain or `if let`) in value
    /// position, with the leading `if` already consumed.
    fn parse_if_expr_value(&mut self, span: Span) -> PResult<Expr> {
        if *self.peek() == Tok::Let {
            return self.parse_if_let_expr(span);
        }
        let cond = self.parse_cond()?;
        let then = self.parse_block()?;
        self.expect(&Tok::Else, "`else`")?;
        let els = self.parse_else_block(span)?;
        Ok(Expr {
            kind: ExprKind::If(Box::new(cond), then, els),
            span,
        })
    }

    /// `if let PAT = expr { ... } else { ... }` in value
    /// position; the `else` branch is required, as for a plain
    /// if-expression, and may itself be an `if let`.
    fn parse_if_let_expr(&mut self, span: Span) -> PResult<Expr> {
        let segs = self.parse_let_chain("if")?;
        let then = self.parse_block()?;
        self.expect(&Tok::Else, "`else` after `if let` expression")?;
        let els = self.parse_else_block(span)?;
        if self.preserve_source {
            return Ok(Expr {
                kind: ExprKind::IfLet(segs, then, els),
                span,
            });
        }
        Ok(Self::build_let_chain(segs, then, els, span))
    }

    /// Loop contract clauses between the loop header and its
    /// body: any number of `invariant expr` and at most one
    /// `variant expr` (an Int that must stay >= 0 and strictly
    /// decrease each iteration). Contextual keywords: they are
    /// only clauses here, after a complete header.
    fn parse_loop_clauses(&mut self) -> PResult<(Vec<Expr>, Option<Expr>)> {
        let mut invariants: Vec<Expr> = Vec::new();
        let mut variant: Option<Expr> = None;
        loop {
            match self.peek().clone() {
                Tok::Ident(kw) if kw == "invariant" => {
                    self.bump();
                    let clause = self.parse_cond()?;
                    if contains_old_call(&clause) {
                        return Err(Diagnostic::new(
                            clause.span,
                            "E002",
                            "`old(...)` is only allowed in `ensures`; a loop invariant reads the current state",
                        ));
                    }
                    invariants.push(clause);
                }
                Tok::Ident(kw) if kw == "variant" => {
                    let vspan = self.span();
                    self.bump();
                    if variant.is_some() {
                        return Err(Diagnostic::new(
                            vspan,
                            "E002",
                            "a loop has at most one `variant` clause; combine measures into one Int expression",
                        ));
                    }
                    let clause = self.parse_cond()?;
                    if contains_old_call(&clause) {
                        return Err(Diagnostic::new(
                            clause.span,
                            "E002",
                            "`old(...)` is only allowed in `ensures`; a loop variant reads the current state",
                        ));
                    }
                    variant = Some(clause);
                }
                _ => break,
            }
        }
        if !invariants.is_empty() || variant.is_some() {
            self.meta_expanded = true;
        }
        Ok((invariants, variant))
    }

    fn parse_while(&mut self, label: Option<String>) -> PResult<Stmt> {
        let span = self.expect(&Tok::While, "`while`")?;
        if *self.peek() == Tok::Let {
            // `while let PAT = expr { body }` desugars to
            // `while true { match expr { PAT => body, _ => break } }`,
            // so the scrutinee is re-evaluated every iteration
            // and `break`/`continue`/labels keep their meaning.
            let segs = self.parse_let_chain("while")?;
            let body = self.parse_block()?;
            if self.preserve_source {
                return Ok(Stmt::WhileLet {
                    segs,
                    body,
                    label,
                    span,
                });
            }
            let els = Block {
                stmts: vec![Stmt::Break(None, span)],
                tail: None,
                span,
            };
            let matched = Self::build_let_chain(segs, body, els, span);
            return Ok(Stmt::While {
                cond: Expr {
                    kind: ExprKind::Bool(true),
                    span,
                },
                body: Block {
                    stmts: vec![Stmt::Expr(matched)],
                    tail: None,
                    span,
                },
                span,
                label,
                is_loop: false,
                invariants: Vec::new(),
                variant: None,
            });
        }
        let cond = self.parse_cond()?;
        let (invariants, variant) = self.parse_loop_clauses()?;
        let body = self.parse_block()?;
        if self.preserve_source {
            return Ok(Stmt::While {
                cond,
                body,
                span,
                label,
                is_loop: false,
                invariants,
                variant: variant.map(Box::new),
            });
        }
        let source = self.source_name.clone();
        Ok(loop_contract_stmt(
            Stmt::While {
                cond,
                body,
                span,
                label: label.clone(),
                is_loop: false,
                invariants: Vec::new(),
                variant: None,
            },
            invariants,
            variant,
            label,
            span,
            &source,
            true,
        ))
    }

    fn parse_loop(&mut self, label: Option<String>) -> PResult<Stmt> {
        let span = self.expect(&Tok::Loop, "`loop`")?;
        let (invariants, variant) = self.parse_loop_clauses()?;
        let body = self.parse_block()?;
        if self.preserve_source {
            return Ok(Stmt::While {
                cond: Expr {
                    kind: ExprKind::Bool(true),
                    span,
                },
                body,
                span,
                label,
                is_loop: true,
                invariants,
                variant: variant.map(Box::new),
            });
        }
        let source = self.source_name.clone();
        Ok(loop_contract_stmt(
            Stmt::While {
                cond: Expr {
                    kind: ExprKind::Bool(true),
                    span,
                },
                body,
                span,
                label: label.clone(),
                is_loop: true,
                invariants: Vec::new(),
                variant: None,
            },
            invariants,
            variant,
            label,
            span,
            &source,
            true,
        ))
    }

    /// Whether the tokens after `for` start a
    /// destructuring pattern rather than the plain
    /// loop-variable name (closure63-a). A bare
    /// identifier is a name only when `in` follows it
    /// directly; `Point { ... }`, `Some(v)`,
    /// `Mood::Wild`, `whole @ (...)` and `a | b` are
    /// patterns, as are `(...)`, `_` and literal/range
    /// heads (the checker rejects the refutable ones
    /// with the exhaustiveness diagnostic).
    fn for_pattern_ahead(&self) -> bool {
        match self.peek() {
            Tok::LParen
            | Tok::Underscore
            | Tok::Int(_)
            | Tok::Num(_)
            | Tok::IntMag(..)
            | Tok::Str(_)
            | Tok::True
            | Tok::False
            | Tok::Minus
            | Tok::DotDot
            | Tok::DotDotEq => true,
            Tok::Ident(_) => {
                self.hyphenated_rename_ahead().is_some()
                    || matches!(
                        self.peek2(),
                        Tok::LParen | Tok::LBrace | Tok::At | Tok::Pipe | Tok::ColonColon
                    )
            }
            _ => false,
        }
    }

    fn parse_for(&mut self, label: Option<String>) -> PResult<Stmt> {
        let span = self.expect(&Tok::For, "`for`")?;
        // Closure63-a: `for PATTERN in xs` destructures
        // each element, exactly like a one-arm match
        // (`for (a, b) in pairs`, `for Point { x, y } in
        // points`, `for _ in xs`). A plain identifier
        // directly followed by `in` keeps the original
        // binding form; an identifier starting a struct/
        // variant/`@`/or pattern is a pattern.
        let pattern = if self.for_pattern_ahead() {
            Some(self.parse_pattern()?)
        } else {
            None
        };
        let name = match &pattern {
            Some(_) => "$for_item".to_string(),
            None => self.ident()?.0,
        };
        self.expect(&Tok::In, "`in`")?;
        let from = self.parse_cond()?;
        if pattern.is_some() && (*self.peek() == Tok::DotDot || *self.peek() == Tok::DotDotEq) {
            return Err(Diagnostic::new(
                span,
                "E002",
                "a `for` pattern destructures collection elements; a range yields plain `Int` values, so bind a name instead: `for i in 0..n`",
            ));
        }
        if *self.peek() == Tok::DotDot || *self.peek() == Tok::DotDotEq {
            let inclusive = *self.peek() == Tok::DotDotEq;
            self.bump();
            let to = self.parse_cond()?;
            let (invariants, variant) = self.parse_loop_clauses()?;
            let body = self.parse_block()?;
            if self.preserve_source {
                return Ok(Stmt::For {
                    name,
                    span,
                    from,
                    to,
                    inclusive,
                    body,
                    label,
                    invariants,
                    variant: variant.map(Box::new),
                });
            }
            let source = self.source_name.clone();
            Ok(loop_contract_stmt(
                Stmt::For {
                    name,
                    span,
                    from,
                    to,
                    inclusive,
                    body,
                    label: label.clone(),
                    invariants: Vec::new(),
                    variant: None,
                },
                invariants,
                variant,
                label,
                span,
                &source,
                false,
            ))
        } else {
            let (invariants, variant) = self.parse_loop_clauses()?;
            let body = self.parse_block()?;
            if self.preserve_source {
                return Ok(Stmt::ForEach {
                    name,
                    pattern,
                    span,
                    iter: from,
                    body,
                    label,
                    invariants,
                    variant: variant.map(Box::new),
                });
            }
            let source = self.source_name.clone();
            Ok(loop_contract_stmt(
                Stmt::ForEach {
                    name,
                    pattern,
                    span,
                    iter: from,
                    body,
                    label: label.clone(),
                    invariants: Vec::new(),
                    variant: None,
                },
                invariants,
                variant,
                label,
                span,
                &source,
                false,
            ))
        }
    }

    /// `defer { ... }` or `defer expr;`: runs at every exit of the
    /// enclosing block scope, last-registered first (LIFO).
    fn parse_defer(&mut self) -> PResult<Stmt> {
        let span = self.expect(&Tok::Defer, "`defer`")?;
        if self.preserve_source && *self.peek() != Tok::LBrace {
            // `defer expr;` as written (formatter only).
            let expr = self.parse_expr()?;
            self.expect(&Tok::Semi, "`;` after `defer` expression")?;
            return Ok(Stmt::Expr(Expr {
                kind: ExprKind::DeferExpr(Box::new(expr)),
                span,
            }));
        }
        let block = if *self.peek() == Tok::LBrace {
            let b = self.parse_block()?;
            self.eat(&Tok::Semi);
            b
        } else {
            let expr = self.parse_expr()?;
            self.expect(&Tok::Semi, "`;` after `defer` expression")?;
            Block {
                stmts: vec![Stmt::Expr(expr)],
                tail: None,
                span,
            }
        };
        Ok(Stmt::Expr(Expr {
            kind: ExprKind::Defer(block),
            span,
        }))
    }

    /// `guard cond else { ... }`: the else block must diverge
    /// (return/break/continue), checked by the checker.
    fn parse_guard(&mut self) -> PResult<Stmt> {
        let span = self.expect(&Tok::Guard, "`guard`")?;
        let cond = self.parse_cond()?;
        self.expect(&Tok::Else, "`else` after `guard` condition")?;
        let els = self.parse_block()?;
        self.eat(&Tok::Semi);
        Ok(Stmt::Expr(Expr {
            kind: ExprKind::Guard {
                cond: Box::new(cond),
                els,
            },
            span,
        }))
    }

    /// `select { v = ch.recv() => { ... }, timeout(ms) => { ... },
    /// default => { ... } }`. Arms are blocks; commas between arms
    /// are optional. `timeout`/`default` are contextual (ordinary
    /// identifiers elsewhere, and still usable as binding names:
    /// `timeout = ch.recv() => ...`).
    fn parse_select(&mut self) -> PResult<Stmt> {
        let span = self.expect(&Tok::Select, "`select`")?;
        self.expect(&Tok::LBrace, "`{` after `select`")?;
        let mut arms = Vec::new();
        while *self.peek() != Tok::RBrace {
            if *self.peek() == Tok::Eof {
                return Err(self.err_expected("`}`"));
            }
            let aspan = self.span();
            let kind = match self.peek().clone() {
                Tok::Ident(name) if name == "timeout" && *self.peek2() == Tok::LParen => {
                    self.bump();
                    self.bump();
                    let ms = self.parse_expr()?;
                    self.expect(&Tok::RParen, "`)` after `timeout(...)`")?;
                    SelectArmKind::Timeout(ms)
                }
                Tok::Ident(name) if name == "default" && *self.peek2() == Tok::FatArrow => {
                    self.bump();
                    SelectArmKind::Default
                }
                Tok::Ident(name) if *self.peek2() == Tok::Eq => {
                    self.bump();
                    self.bump();
                    self.parse_select_arm(Some(name))?
                }
                Tok::Underscore if *self.peek2() == Tok::Eq => {
                    self.bump();
                    self.bump();
                    self.parse_select_arm(None)?
                }
                _ => self.parse_select_arm(None)?,
            };
            self.expect(&Tok::FatArrow, "`=>` after select arm")?;
            if *self.peek() != Tok::LBrace {
                return Err(self.err_expected("`{` block as select arm body"));
            }
            let body = self.parse_block()?;
            arms.push(SelectArm {
                kind,
                body,
                span: aspan.with_end(self.prev_span()),
            });
            self.eat(&Tok::Comma);
        }
        self.expect(&Tok::RBrace, "`}`")?;
        self.eat(&Tok::Semi);
        if arms.is_empty() {
            return Err(Diagnostic::new(
                span,
                "E002",
                "`select` needs at least one arm",
            ));
        }
        Ok(Stmt::Expr(Expr {
            kind: ExprKind::Select(arms),
            span: span.with_end(self.prev_span()),
        }))
    }

    /// One select arm side: `channel.recv()` or
    /// `channel.send(value)`. The shape is validated here so the
    /// error points at the arm; the channel type is checked later.
    fn parse_select_arm(&mut self, binding: Option<String>) -> PResult<SelectArmKind> {
        let expr = self.parse_expr()?;
        let span = expr.span;
        match expr.kind {
            ExprKind::Call(callee, args) => match callee.kind {
                ExprKind::Field(channel, method) if method == "recv" && args.is_empty() => {
                    Ok(SelectArmKind::Recv {
                        binding,
                        channel: *channel,
                    })
                }
                ExprKind::Field(channel, method) if method == "send" && args.len() == 1 => {
                    let value = args.into_iter().next().unwrap();
                    Ok(SelectArmKind::Send {
                        binding,
                        channel: *channel,
                        value,
                    })
                }
                _ => Err(Diagnostic::new(
                    span,
                    "E002",
                    "select arm must receive from or send to a channel: `name = channel.recv() => { ... }` or `channel.send(value) => { ... }`",
                )),
            },
            _ => Err(Diagnostic::new(
                span,
                "E002",
                "select arm must receive from or send to a channel: `name = channel.recv() => { ... }` or `channel.send(value) => { ... }`",
            )),
        }
    }

    pub fn parse_expr(&mut self) -> PResult<Expr> {
        self.enter()?;
        let r = self.parse_pipeline();
        self.leave();
        r
    }

    /// Pipeline `x |> f(a)` is `f(x, a)`; `x |> f` is `f(x)`.
    /// It binds loosest of all operators and associates to the
    /// left, so `x |> f |> g(1)` is `g(f(x), 1)`, `a + b |> f`
    /// pipes the sum, and using a pipeline inside a larger
    /// expression needs parentheses: `(x |> f) + 1`. The right side must be a call, a bare callable
    /// (name, `Type::make`, `obj.method`, a closure), or a
    /// postfix chain on a call (`x |> make().area`, `x |> f()?`):
    /// the piped value becomes the first argument of the innermost
    /// call. Named arguments after the piped value keep working
    /// (`x |> greet(punct: "!")`); naming the first parameter too
    /// is the usual duplicate-argument error.
    fn parse_pipeline(&mut self) -> PResult<Expr> {
        let mut lhs = self.parse_coalesce()?;
        let mut chain = 0usize;
        while *self.peek() == Tok::PipeGt {
            self.chain_tick(&mut chain)?;
            let span = self.bump().span;
            let rhs = self.parse_unary()?;
            lhs = self.pipeline_join(lhs, rhs, span)?;
        }
        Ok(lhs)
    }

    /// Join a pipeline stage: a normal parse inserts the
    /// left side as the first argument of the right-hand
    /// call; a source-preserving parse keeps `|>` as
    /// written (closure23 round 2), after validating the
    /// right-hand shape so both parses reject exactly
    /// the same programs.
    fn pipeline_join(&mut self, lhs: Expr, rhs: Expr, span: Span) -> PResult<Expr> {
        if self.preserve_source {
            // Validate the right-hand shape exactly as
            // `pipeline_insert` would (a nested pipeline
            // on the right, `x |> (y |> g)`, is the call
            // it desugars to in a normal parse).
            fn rhs_ok(rhs: &Expr) -> bool {
                match &rhs.kind {
                    ExprKind::Call(..)
                    | ExprKind::GenericCall(..)
                    | ExprKind::Name(_)
                    | ExprKind::Qualified(_)
                    | ExprKind::Lambda { .. }
                    | ExprKind::AsyncLambda { .. }
                    | ExprKind::Pipeline(..) => true,
                    ExprKind::Try(inner) | ExprKind::Await(inner) => rhs_ok(inner),
                    ExprKind::Field(base, _) => {
                        if matches!(
                            base.kind,
                            ExprKind::Call(..)
                                | ExprKind::GenericCall(..)
                                | ExprKind::Try(_)
                                | ExprKind::Await(_)
                                | ExprKind::Index(..)
                                | ExprKind::Pipeline(..)
                        ) {
                            rhs_ok(base)
                        } else {
                            true
                        }
                    }
                    ExprKind::Index(base, _) => {
                        if matches!(
                            base.kind,
                            ExprKind::Call(..)
                                | ExprKind::GenericCall(..)
                                | ExprKind::Try(_)
                                | ExprKind::Await(_)
                                | ExprKind::Pipeline(..)
                        ) {
                            rhs_ok(base)
                        } else {
                            true
                        }
                    }
                    _ => false,
                }
            }
            if !rhs_ok(&rhs) {
                return Err(Diagnostic::new(
                    rhs.span,
                    "E002",
                    "the right side of `|>` must be a call or a callable: write `x |> f`, `x |> f(a)`, `x |> obj.method(a)` or `x |> |v| ...`",
                ));
            }
            self.meta_expanded = true;
            return Ok(Expr {
                kind: ExprKind::Pipeline(Box::new(lhs), Box::new(rhs)),
                span,
            });
        }
        pipeline_insert(lhs, rhs, span)
    }

    /// `a ?? b`: `a` if it is `Some`, else `b` (right
    /// associative, binds looser than `||`).
    fn parse_coalesce(&mut self) -> PResult<Expr> {
        let lhs = self.parse_or()?;
        if *self.peek() == Tok::QuestionQuestion {
            let span = self.bump().span;
            self.meta_expanded = true;
            let rhs = self.parse_coalesce()?;
            if self.preserve_source {
                return Ok(Expr {
                    kind: ExprKind::Coalesce(Box::new(lhs), Box::new(rhs)),
                    span,
                });
            }
            return Ok(option_match_expr(
                lhs,
                name_ex("$coalesce", span),
                rhs,
                span,
            ));
        }
        Ok(lhs)
    }

    fn parse_or(&mut self) -> PResult<Expr> {
        let mut lhs = self.parse_and()?;
        let mut chain = 0usize;
        while *self.peek() == Tok::PipePipe {
            self.chain_tick(&mut chain)?;
            let span = self.bump().span;
            let rhs = self.parse_and()?;
            lhs = Expr {
                kind: ExprKind::Binary(BinOp::Or, Box::new(lhs), Box::new(rhs)),
                span,
            };
        }
        Ok(lhs)
    }

    fn parse_and(&mut self) -> PResult<Expr> {
        let mut lhs = self.parse_bitor()?;
        let mut chain = 0usize;
        while *self.peek() == Tok::AmpAmp {
            self.chain_tick(&mut chain)?;
            let span = self.bump().span;
            let rhs = self.parse_bitor()?;
            lhs = Expr {
                kind: ExprKind::Binary(BinOp::And, Box::new(lhs), Box::new(rhs)),
                span,
            };
        }
        Ok(lhs)
    }

    fn parse_bitor(&mut self) -> PResult<Expr> {
        let mut lhs = self.parse_bitxor()?;
        let mut chain = 0usize;
        while *self.peek() == Tok::Pipe {
            self.chain_tick(&mut chain)?;
            let span = self.bump().span;
            let rhs = self.parse_bitxor()?;
            lhs = Expr {
                kind: ExprKind::Binary(BinOp::BitOr, Box::new(lhs), Box::new(rhs)),
                span,
            };
        }
        Ok(lhs)
    }
    fn parse_bitxor(&mut self) -> PResult<Expr> {
        let mut lhs = self.parse_bitand()?;
        let mut chain = 0usize;
        while *self.peek() == Tok::Caret {
            self.chain_tick(&mut chain)?;
            let span = self.bump().span;
            let rhs = self.parse_bitand()?;
            lhs = Expr {
                kind: ExprKind::Binary(BinOp::BitXor, Box::new(lhs), Box::new(rhs)),
                span,
            };
        }
        Ok(lhs)
    }
    fn parse_bitand(&mut self) -> PResult<Expr> {
        let mut lhs = self.parse_eq()?;
        let mut chain = 0usize;
        while *self.peek() == Tok::Amp {
            self.chain_tick(&mut chain)?;
            let span = self.bump().span;
            let rhs = self.parse_eq()?;
            lhs = Expr {
                kind: ExprKind::Binary(BinOp::BitAnd, Box::new(lhs), Box::new(rhs)),
                span,
            };
        }
        Ok(lhs)
    }
    fn parse_eq(&mut self) -> PResult<Expr> {
        let mut lhs = self.parse_cmp()?;
        let mut chain = 0usize;
        loop {
            let op = match self.peek() {
                Tok::EqEq => BinOp::Eq,
                Tok::NotEq => BinOp::NotEq,
                _ => break,
            };
            self.chain_tick(&mut chain)?;
            let span = self.bump().span;
            let rhs = self.parse_cmp()?;
            lhs = Expr {
                kind: ExprKind::Binary(op, Box::new(lhs), Box::new(rhs)),
                span,
            };
        }
        Ok(lhs)
    }

    fn parse_cmp(&mut self) -> PResult<Expr> {
        let mut lhs = self.parse_shift()?;
        let mut chain = 0usize;
        loop {
            let op = match self.peek() {
                Tok::Lt => BinOp::Lt,
                Tok::Le => BinOp::Le,
                Tok::Gt => BinOp::Gt,
                Tok::Ge => BinOp::Ge,
                _ => break,
            };
            self.chain_tick(&mut chain)?;
            let span = self.bump().span;
            let rhs = self.parse_shift()?;
            lhs = Expr {
                kind: ExprKind::Binary(op, Box::new(lhs), Box::new(rhs)),
                span,
            };
        }
        Ok(lhs)
    }

    fn parse_shift(&mut self) -> PResult<Expr> {
        let mut lhs = self.parse_add()?;
        let mut chain = 0usize;
        loop {
            let op = match self.peek() {
                Tok::Shl => BinOp::Shl,
                Tok::Shr => BinOp::Shr,
                _ => break,
            };
            self.chain_tick(&mut chain)?;
            let span = self.bump().span;
            let rhs = self.parse_add()?;
            lhs = Expr {
                kind: ExprKind::Binary(op, Box::new(lhs), Box::new(rhs)),
                span,
            };
        }
        Ok(lhs)
    }

    fn parse_add(&mut self) -> PResult<Expr> {
        let mut lhs = self.parse_mul()?;
        let mut chain = 0usize;
        loop {
            let op = match self.peek() {
                Tok::Plus => BinOp::Add,
                Tok::Minus => BinOp::Sub,
                _ => break,
            };
            self.chain_tick(&mut chain)?;
            let span = self.bump().span;
            let rhs = self.parse_mul()?;
            lhs = Expr {
                kind: ExprKind::Binary(op, Box::new(lhs), Box::new(rhs)),
                span,
            };
        }
        Ok(lhs)
    }

    fn parse_mul(&mut self) -> PResult<Expr> {
        let mut lhs = self.parse_unary()?;
        let mut chain = 0usize;
        loop {
            let op = match self.peek() {
                Tok::Star => BinOp::Mul,
                Tok::Slash => BinOp::Div,
                Tok::Percent => BinOp::Mod,
                _ => break,
            };
            self.chain_tick(&mut chain)?;
            let span = self.bump().span;
            let rhs = self.parse_unary()?;
            lhs = Expr {
                kind: ExprKind::Binary(op, Box::new(lhs), Box::new(rhs)),
                span,
            };
        }
        Ok(lhs)
    }

    fn parse_unary(&mut self) -> PResult<Expr> {
        self.enter()?;
        let r = self.parse_unary_inner();
        self.leave();
        r
    }

    fn parse_unary_inner(&mut self) -> PResult<Expr> {
        let span = self.span();
        match self.peek() {
            Tok::Await => {
                self.bump();
                let e = self.parse_unary()?;
                Ok(Expr {
                    kind: ExprKind::Await(Box::new(e)),
                    span,
                })
            }
            Tok::Minus => {
                self.bump();
                // `-128i8` / `-9223372036854775808`: the magnitude
                // token only exists for a signed minimum.
                if let Tok::IntMag(_, sfx) = self.peek().clone() {
                    self.bump();
                    return Ok(Expr {
                        kind: min_literal_kind(sfx),
                        span,
                    });
                }
                let e = self.parse_unary()?;
                Ok(Expr {
                    kind: ExprKind::Unary(UnOp::Neg, Box::new(e)),
                    span,
                })
            }
            Tok::Tilde => {
                self.bump();
                let e = self.parse_unary()?;
                Ok(Expr {
                    kind: ExprKind::Unary(UnOp::BitNot, Box::new(e)),
                    span,
                })
            }
            Tok::Bang => {
                self.bump();
                let e = self.parse_unary()?;
                Ok(Expr {
                    kind: ExprKind::Unary(UnOp::Not, Box::new(e)),
                    span,
                })
            }
            Tok::Amp => {
                self.bump();
                let mutable = self.eat(&Tok::Mut);
                let e = self.parse_unary()?;
                Ok(Expr {
                    kind: ExprKind::Unary(
                        if mutable { UnOp::RefMut } else { UnOp::Ref },
                        Box::new(e),
                    ),
                    span,
                })
            }
            _ => self.parse_postfix(),
        }
    }

    /// Call arguments, including named arguments `name: expr`. A
    /// named argument is encoded as a `$named` struct literal until
    /// the expansion pass rewrites the call into positional form
    /// (or rejects it); the marker never reaches the checker.
    fn parse_call_args(&mut self) -> PResult<Vec<Expr>> {
        // Closure63-a: inside delimiters a struct
        // literal is unambiguous even in a condition
        // (`if f(P { x: 1 }) { ... }`,
        // `for p in [P { x: 1 }] { ... }` — the
        // latter was a parse error), so the
        // no-struct-literal condition context ends at
        // the opening delimiter and resumes after it.
        let saved = self.no_struct_lit;
        self.no_struct_lit = false;
        let r = self.parse_call_args_inner();
        self.no_struct_lit = saved;
        r
    }

    fn parse_call_args_inner(&mut self) -> PResult<Vec<Expr>> {
        self.expect(&Tok::LParen, "`(`")?;
        let mut args = Vec::new();
        if *self.peek() != Tok::RParen {
            loop {
                if *self.peek() == Tok::Ellipsis {
                    self.meta_expanded = true;
                    let aspan = self.bump().span;
                    let value = self.parse_expr()?;
                    if self.preserve_source {
                        args.push(Expr {
                            kind: ExprKind::Spread(Box::new(value)),
                            span: aspan,
                        });
                    } else {
                        args.push(Expr {
                            kind: ExprKind::StructLit(
                                "$spread".to_string(),
                                vec![("value".to_string(), value, aspan)],
                            ),
                            span: aspan,
                        });
                    }
                } else if matches!(self.peek(), Tok::Ident(_)) && *self.peek2() == Tok::Colon {
                    self.meta_expanded = true;
                    let (aname, aspan) = self.ident()?;
                    self.bump(); // `:`
                    let value = self.parse_expr()?;
                    if self.preserve_source {
                        args.push(Expr {
                            kind: ExprKind::NamedArg(aname, Box::new(value)),
                            span: aspan,
                        });
                    } else {
                        args.push(Expr {
                            kind: ExprKind::StructLit(
                                "$named".to_string(),
                                vec![(aname, value, aspan)],
                            ),
                            span: aspan,
                        });
                    }
                } else {
                    args.push(self.parse_expr()?);
                }
                if !self.eat(&Tok::Comma) {
                    break;
                }
                if *self.peek() == Tok::RParen {
                    break;
                }
            }
        }
        self.expect(&Tok::RParen, "`)`")?;
        Ok(args)
    }

    fn parse_postfix(&mut self) -> PResult<Expr> {
        let mut expr = self.parse_primary()?;
        let mut chain = 0usize;
        loop {
            self.chain_tick(&mut chain)?;
            match self.peek() {
                Tok::LParen => {
                    let span = self.span();
                    let args = self.parse_call_args()?;
                    // End span = closing bracket, so the
                    // formatter can keep a comment after the
                    // last argument inside the call
                    // (closure13 stage 9).
                    expr = Expr {
                        kind: ExprKind::Call(Box::new(expr), args),
                        span: span.with_end(self.prev_span()),
                    };
                }
                Tok::LBracket => {
                    let span = self.bump().span;
                    let saved = self.no_struct_lit;
                    self.no_struct_lit = false;
                    let idx = self.parse_expr();
                    self.no_struct_lit = saved;
                    let idx = idx?;
                    self.expect(&Tok::RBracket, "`]`")?;
                    expr = Expr {
                        kind: ExprKind::Index(Box::new(expr), Box::new(idx)),
                        span: span.with_end(self.prev_span()),
                    };
                }
                Tok::Question => {
                    let span = self.bump().span;
                    expr = Expr {
                        kind: ExprKind::Try(Box::new(expr)),
                        span,
                    };
                }
                Tok::QuestionDot => {
                    // `a?.field` / `a?.method(args)`:
                    // `Option` of the access, `None` when `a`
                    // is `None` (the access is not evaluated).
                    let span = self.bump().span;
                    self.meta_expanded = true;
                    let field = self.ident()?.0;
                    if self.preserve_source {
                        let args = if *self.peek() == Tok::LParen {
                            Some(self.parse_call_args()?)
                        } else {
                            None
                        };
                        expr = Expr {
                            kind: ExprKind::SafeNav(Box::new(expr), field, args),
                            span: span.with_end(self.prev_span()),
                        };
                        continue;
                    }
                    let access = if *self.peek() == Tok::LParen {
                        let args = self.parse_call_args()?;
                        call_ex(field_ex(name_ex("$safe", span), &field, span), args, span)
                    } else {
                        field_ex(name_ex("$safe", span), &field, span)
                    };
                    let some = call_ex(
                        ex(
                            ExprKind::Qualified(vec!["Option".to_string(), "Some".to_string()]),
                            span,
                        ),
                        vec![access],
                        span,
                    );
                    let none = ex(
                        ExprKind::Qualified(vec!["Option".to_string(), "None".to_string()]),
                        span,
                    );
                    expr = option_match_expr(expr, some, none, span);
                }
                Tok::Dot => {
                    // field access, but not `..`
                    let span = self.bump().span;
                    let field = match self.peek().clone() {
                        Tok::Int(n) => {
                            self.bump();
                            n.to_string()
                        }
                        _ => self.ident()?.0,
                    };
                    // Generic method explicit type arguments:
                    // `s.get::<String>(x)` encodes as a
                    // GenericCall named `$method$get` whose
                    // first argument is the receiver.
                    if *self.peek() == Tok::ColonColon && matches!(self.peek2(), Tok::Lt) {
                        self.bump(); // ::
                        self.bump(); // <
                        let mut type_args = Vec::new();
                        loop {
                            type_args.push(self.parse_type()?);
                            if !self.eat(&Tok::Comma) {
                                break;
                            }
                        }
                        self.expect_gt()?;
                        let mut args = vec![expr];
                        args.extend(self.parse_call_args()?);
                        expr = Expr {
                            kind: ExprKind::GenericCall(
                                format!("$method${field}"),
                                type_args,
                                args,
                            ),
                            span: span.with_end(self.prev_span()),
                        };
                        continue;
                    }
                    expr = Expr {
                        kind: ExprKind::Field(Box::new(expr), field),
                        span,
                    };
                }
                _ => break,
            }
        }
        Ok(expr)
    }

    fn parse_primary(&mut self) -> PResult<Expr> {
        let span = self.span();
        // closure: |x: Int, y| -> Int { ... } | |x| expr | || expr
        // async closure: async |x: Int| -> Int { ... }
        let async_closure =
            *self.peek() == Tok::Async && matches!(self.peek2(), Tok::Pipe | Tok::PipePipe);
        if async_closure {
            self.bump();
        }
        if matches!(self.peek(), Tok::Pipe | Tok::PipePipe) {
            let mut params: Vec<(String, Option<TypeExpr>, Span)> = Vec::new();
            if self.eat(&Tok::PipePipe) {
                // zero params
            } else {
                self.bump(); // |
                loop {
                    let (pname, pspan) = self.ident()?;
                    let ty = if self.eat(&Tok::Colon) {
                        Some(self.parse_type()?)
                    } else {
                        None
                    };
                    params.push((pname, ty, pspan));
                    if !self.eat(&Tok::Comma) {
                        break;
                    }
                }
                self.expect(&Tok::Pipe, "`|`")?;
            }
            let ret = if self.eat(&Tok::Arrow) {
                Some(self.parse_type()?)
            } else {
                None
            };
            let saved_generator = self.in_generator;
            self.in_generator = 0;
            let body = if *self.peek() == Tok::LBrace {
                let block = self.parse_block()?;
                Expr {
                    kind: ExprKind::Block(block),
                    span,
                }
            } else {
                self.parse_expr()?
            };
            self.in_generator = saved_generator;
            return Ok(Expr {
                kind: if async_closure {
                    ExprKind::AsyncLambda {
                        params,
                        ret,
                        body: Box::new(body),
                    }
                } else {
                    ExprKind::Lambda {
                        params,
                        ret,
                        body: Box::new(body),
                    }
                },
                span,
            });
        }
        match self.peek().clone() {
            Tok::Int(n) => {
                self.bump();
                Ok(Expr {
                    kind: ExprKind::Int(n),
                    span,
                })
            }
            Tok::Float(n) => {
                self.bump();
                Ok(Expr {
                    kind: ExprKind::Float(n),
                    span,
                })
            }
            Tok::Num(v) => {
                self.bump();
                Ok(Expr {
                    kind: ExprKind::Num(v),
                    span,
                })
            }
            Tok::IntMag(n, sfx) => Err(Diagnostic::new(
                span,
                "E001",
                format!(
                    "integer literal `{}` is out of range for {}",
                    int_mag_text(n, sfx),
                    sfx.type_name()
                ),
            )),
            Tok::Str(s) => {
                self.bump();
                Ok(Expr {
                    kind: ExprKind::Str(s),
                    span,
                })
            }
            Tok::Interp(parts) => {
                self.bump();
                let mut acc: Option<Expr> = None;
                let mut segs: Vec<InterpSeg> = Vec::new();
                for part in parts {
                    let piece = match part {
                        InterpPart::Text(t) => {
                            segs.push(InterpSeg::Text(t.clone()));
                            Expr {
                                kind: ExprKind::Str(t),
                                span,
                            }
                        }
                        InterpPart::Expr(src, expr_span) => {
                            let toks = lex(&src).map_err(|mut e| {
                                let mut d = e.remove(0);
                                shift_span(&mut d.span, expr_span);
                                d
                            })?;
                            let mut sub = Parser::new(toks);
                            sub.depth = self.depth;
                            sub.preserve_source = self.preserve_source;
                            let mut inner = sub.parse_expr().map_err(|mut d| {
                                shift_span(&mut d.span, expr_span);
                                d
                            })?;
                            if *sub.peek() != Tok::Eof {
                                let mut d = sub.err_expected("`}` (end of f-string expression)");
                                shift_span(&mut d.span, expr_span);
                                return Err(d);
                            }
                            shift_expr_spans(&mut inner, expr_span);
                            segs.push(InterpSeg::Expr(Box::new(inner.clone())));
                            Expr {
                                kind: ExprKind::Call(
                                    Box::new(Expr {
                                        kind: ExprKind::Name("to_string".into()),
                                        span,
                                    }),
                                    vec![inner],
                                ),
                                span,
                            }
                        }
                    };
                    acc = Some(match acc {
                        None => piece,
                        Some(prev) => Expr {
                            kind: ExprKind::Binary(BinOp::Add, Box::new(prev), Box::new(piece)),
                            span,
                        },
                    });
                }
                if self.preserve_source {
                    return Ok(Expr {
                        kind: ExprKind::Interp(segs),
                        span,
                    });
                }
                Ok(acc.unwrap_or(Expr {
                    kind: ExprKind::Str(String::new()),
                    span,
                }))
            }
            Tok::True => {
                self.bump();
                Ok(Expr {
                    kind: ExprKind::Bool(true),
                    span,
                })
            }
            Tok::False => {
                self.bump();
                Ok(Expr {
                    kind: ExprKind::Bool(false),
                    span,
                })
            }
            Tok::LParen => {
                // Closure63-a: delimited context (see
                // `parse_call_args`): struct literals
                // are allowed inside parentheses even
                // in a condition.
                let saved = self.no_struct_lit;
                self.no_struct_lit = false;
                let r = (|| -> PResult<Expr> {
                    self.bump();
                    if self.eat(&Tok::RParen) {
                        return Ok(Expr {
                            kind: ExprKind::TupleLit(Vec::new()),
                            span: span.with_end(self.prev_span()),
                        });
                    }
                    let first = self.parse_expr()?;
                    if self.eat(&Tok::Comma) {
                        let mut elems = vec![first];
                        while *self.peek() != Tok::RParen {
                            elems.push(self.parse_expr()?);
                            if !self.eat(&Tok::Comma) {
                                break;
                            }
                        }
                        self.expect(&Tok::RParen, "`)`")?;
                        return Ok(Expr {
                            kind: ExprKind::TupleLit(elems),
                            span: span.with_end(self.prev_span()),
                        });
                    }
                    self.expect(&Tok::RParen, "`)`")?;
                    if self.preserve_source {
                        // Record the closing paren as the
                        // expression's end (closure22 stage 9)
                        // so the formatter can keep a comment
                        // inside dropped parentheses in place;
                        // the start stays the inner expression's.
                        // A normal parse is unchanged.
                        let mut first = first;
                        first.span = first.span.with_end(self.prev_span());
                        return Ok(first);
                    }
                    Ok(first)
                })();
                self.no_struct_lit = saved;
                r
            }
            Tok::LBracket => {
                let saved = self.no_struct_lit;
                self.no_struct_lit = false;
                let r = (|| -> PResult<Expr> {
                    self.bump();
                    let mut segments: Vec<(bool, Expr)> = Vec::new();
                    if *self.peek() != Tok::RBracket {
                        loop {
                            let spread = self.eat(&Tok::Ellipsis);
                            if spread {
                                self.meta_expanded = true;
                            }
                            segments.push((spread, self.parse_expr()?));
                            if !self.eat(&Tok::Comma) {
                                break;
                            }
                            if *self.peek() == Tok::RBracket {
                                break;
                            }
                        }
                    }
                    self.expect(&Tok::RBracket, "`]`")?;
                    if segments.iter().all(|(spread, _)| !spread) {
                        return Ok(Expr {
                            kind: ExprKind::ListLit(segments.into_iter().map(|(_, e)| e).collect()),
                            span: span.with_end(self.prev_span()),
                        });
                    }
                    if self.preserve_source {
                        return Ok(Expr {
                            kind: ExprKind::SpreadList(
                                segments
                                    .into_iter()
                                    .map(|(spread, e)| {
                                        if spread {
                                            Expr {
                                                kind: ExprKind::Spread(Box::new(e.clone())),
                                                span: e.span,
                                            }
                                        } else {
                                            e
                                        }
                                    })
                                    .collect(),
                            ),
                            span: span.with_end(self.prev_span()),
                        });
                    }
                    Ok(spread_list_expr(segments, span))
                })();
                self.no_struct_lit = saved;
                r
            }
            Tok::LBrace => {
                let block = self.parse_block()?;
                Ok(Expr {
                    kind: ExprKind::Block(block),
                    span,
                })
            }
            Tok::If => {
                self.bump();
                self.parse_if_expr_value(span)
            }
            Tok::Match => self.parse_match(),
            Tok::Ident(kw)
                if kw == "when"
                    && !matches!(
                        self.peek2(),
                        Tok::Eq
                            | Tok::Dot
                            | Tok::Semi
                            | Tok::Comma
                            | Tok::RParen
                            | Tok::RBracket
                            | Tok::Question
                            | Tok::Colon
                    ) =>
            {
                // `when x { ... }` is `match x { ... }`.
                self.meta_expanded = true;
                self.toks[self.pos].tok = Tok::Match;
                let m = self.parse_match()?;
                if self.preserve_source {
                    if let ExprKind::Match(scrutinee, arms) = m.kind {
                        return Ok(Expr {
                            kind: ExprKind::When(scrutinee, arms),
                            span: m.span,
                        });
                    }
                }
                Ok(m)
            }
            Tok::Ident(name) => {
                // Closure23r2: a hyphenated names-import
                // rename (`my-foo()`, `my-macro!(...)`,
                // `My-Box { ... }`, `My-Mood::Wild(n)`,
                // `my-foo::<Int>(...)`) is one name.
                if self.hyphenated_rename_ahead().is_some() {
                    let (rename, _) = self.eat_hyphenated_rename().unwrap();
                    if *self.peek() == Tok::Bang && *self.peek2() == Tok::LParen {
                        self.meta_expanded = true;
                        self.bump(); // !
                        let args = self.parse_call_args()?;
                        if self.preserve_source {
                            return Ok(Expr {
                                kind: ExprKind::MacroCall(rename, args),
                                span: span.with_end(self.prev_span()),
                            });
                        }
                        return Ok(Expr {
                            kind: ExprKind::Call(
                                Box::new(Expr {
                                    kind: ExprKind::Name(format!("$macro${rename}")),
                                    span,
                                }),
                                args,
                            ),
                            span,
                        });
                    }
                    if !self.no_struct_lit
                        && *self.peek() == Tok::LBrace
                        && rename.chars().next().is_some_and(|c| c.is_uppercase())
                        && (*self.peek2() == Tok::RBrace
                            || (matches!(self.peek2(), Tok::Ident(_))
                                && *self.peek_at(2) == Tok::Colon))
                    {
                        self.bump(); // {
                        let mut fields = Vec::new();
                        if *self.peek() != Tok::RBrace {
                            loop {
                                let (fname, fspan) = self.ident()?;
                                self.expect(&Tok::Colon, "`:`")?;
                                let value = self.parse_expr()?;
                                fields.push((fname, value, fspan));
                                if !self.eat(&Tok::Comma) {
                                    break;
                                }
                                if *self.peek() == Tok::RBrace {
                                    break;
                                }
                            }
                        }
                        self.expect(&Tok::RBrace, "`}`")?;
                        return Ok(Expr {
                            kind: ExprKind::StructLit(rename, fields),
                            span: span.with_end(self.prev_span()),
                        });
                    }
                    return self.parse_qualified_tail(vec![rename], span);
                }
                // Closure23: a hyphenated qualifier
                // (`core-lib::name`, `core-lib::m!(...)`).
                if self.hyphenated_qualifier_ahead() {
                    self.bump(); // first segment
                    let qualifier = self.parse_hyphenated_segments(name)?;
                    self.expect(&Tok::ColonColon, "`::`")?;
                    let (member, _) = self.ident()?;
                    if *self.peek() == Tok::Bang && *self.peek2() == Tok::LParen {
                        self.meta_expanded = true;
                        self.bump(); // !
                        let args = self.parse_call_args()?;
                        let qname = format!("{qualifier}::{member}");
                        if self.preserve_source {
                            return Ok(Expr {
                                kind: ExprKind::MacroCall(qname, args),
                                span: span.with_end(self.prev_span()),
                            });
                        }
                        return Ok(Expr {
                            kind: ExprKind::Call(
                                Box::new(Expr {
                                    kind: ExprKind::Name(format!("$macro${qname}")),
                                    span,
                                }),
                                args,
                            ),
                            span,
                        });
                    }
                    return self.parse_qualified_tail(vec![qualifier, member], span);
                }
                // Closure28-c: chained alias macro
                // `m::lib::name!(args)` through an alias
                // re-export. Exact shape only:
                // ident (::ident)+ ! ( with 3+ parts.
                {
                    let mut parts = vec![name.clone()];
                    let mut at = 1usize;
                    while *self.peek_at(at) == Tok::ColonColon
                        && matches!(self.peek_at(at + 1), Tok::Ident(_))
                    {
                        if let Tok::Ident(part) = self.peek_at(at + 1).clone() {
                            parts.push(part);
                        }
                        at += 2;
                    }
                    if parts.len() >= 3
                        && *self.peek_at(at) == Tok::Bang
                        && *self.peek_at(at + 1) == Tok::LParen
                    {
                        self.meta_expanded = true;
                        for _ in 0..at {
                            self.bump();
                        }
                        self.bump(); // !
                        let args = self.parse_call_args()?;
                        let qname = parts.join("::");
                        if self.preserve_source {
                            return Ok(Expr {
                                kind: ExprKind::MacroCall(qname, args),
                                span: span.with_end(self.prev_span()),
                            });
                        }
                        return Ok(Expr {
                            kind: ExprKind::Call(
                                Box::new(Expr {
                                    kind: ExprKind::Name(format!("$macro${qname}")),
                                    span,
                                }),
                                args,
                            ),
                            span,
                        });
                    }
                }
                // Alias-imported macro: alias::name!(args)
                // (closure16-e). Only this exact shape is
                // claimed, so `Type::Variant` paths and
                // `alias::fn(...)` calls are unaffected.
                if *self.peek2() == Tok::ColonColon
                    && matches!(self.peek_at(2), Tok::Ident(_))
                    && *self.peek_at(3) == Tok::Bang
                    && *self.peek_at(4) == Tok::LParen
                {
                    self.meta_expanded = true;
                    self.bump(); // alias
                    self.bump(); // ::
                    let (member, _) = self.ident()?;
                    self.bump(); // !
                    let args = self.parse_call_args()?;
                    let qname = format!("{name}::{member}");
                    if self.preserve_source {
                        return Ok(Expr {
                            kind: ExprKind::MacroCall(qname, args),
                            span: span.with_end(self.prev_span()),
                        });
                    }
                    return Ok(Expr {
                        kind: ExprKind::Call(
                            Box::new(Expr {
                                kind: ExprKind::Name(format!("$macro${qname}")),
                                span,
                            }),
                            args,
                        ),
                        span,
                    });
                }
                // macro / reflection invocation: name!(args)
                if *self.peek2() == Tok::Bang && *self.peek_at(2) == Tok::LParen {
                    self.meta_expanded = true;
                    self.bump(); // name
                    self.bump(); // !
                                 // Closure23r2: a reflection form may
                                 // take a generic instantiation
                                 // (`field_count!(Box<Int>)`).
                    let args = if REFLECTION_FORMS.contains(&name.as_str()) {
                        match self.parse_reflection_generic_args() {
                            Some(args) => args,
                            None => self.parse_call_args()?,
                        }
                    } else {
                        self.parse_call_args()?
                    };
                    if self.preserve_source {
                        return Ok(Expr {
                            kind: ExprKind::MacroCall(name, args),
                            span: span.with_end(self.prev_span()),
                        });
                    }
                    return Ok(Expr {
                        kind: ExprKind::Call(
                            Box::new(Expr {
                                kind: ExprKind::Name(format!("$macro${name}")),
                                span,
                            }),
                            args,
                        ),
                        span,
                    });
                }
                // struct literal: Ident { field: expr, ... }
                if !self.no_struct_lit
                    && *self.peek2() == Tok::LBrace
                    && name.chars().next().is_some_and(|c| c.is_uppercase())
                {
                    // lookahead: `{ ident :` distinguishes from a block
                    let third = self.toks.get(self.pos + 2).map(|t| &t.tok);
                    let fourth = self.toks.get(self.pos + 3).map(|t| &t.tok);
                    if third == Some(&Tok::RBrace) {
                        // Empty literal: every field takes its
                        // default (checked later).
                        self.bump(); // name
                        self.bump(); // {
                        self.bump(); // }
                        return Ok(Expr {
                            kind: ExprKind::StructLit(name, Vec::new()),
                            span: span.with_end(self.prev_span()),
                        });
                    }
                    if matches!(third, Some(Tok::Ident(_))) && fourth == Some(&Tok::Colon) {
                        self.bump(); // name
                        self.bump(); // {
                        let mut fields = Vec::new();
                        loop {
                            let (fname, fspan) = self.ident()?;
                            self.expect(&Tok::Colon, "`:`")?;
                            let value = self.parse_expr()?;
                            fields.push((fname, value, fspan));
                            if !self.eat(&Tok::Comma) {
                                break;
                            }
                            if *self.peek() == Tok::RBrace {
                                break;
                            }
                        }
                        self.expect(&Tok::RBrace, "`}`")?;
                        return Ok(Expr {
                            kind: ExprKind::StructLit(name, fields),
                            span: span.with_end(self.prev_span()),
                        });
                    }
                }
                self.bump();
                self.parse_qualified_tail(vec![name], span)
            }
            _ => Err(self.err_expected("expression")),
        }
    }

    /// Closure23r2: reflection over a generic
    /// instantiation (`field_count!(Box<Int>)`,
    /// `variant_count!(v2::Mood<Int>)`,
    /// `type_name!(core-lib::Box<List<Int>>)`). Called
    /// with the reflection form and `!` consumed and
    /// `(` ahead. Speculative: only the exact shape
    /// `Head<Type, ...>` followed by `,` or `)` is
    /// claimed; anything else restores the position and
    /// the ordinary call-argument parse (and the
    /// expander's diagnostic) applies unchanged. The
    /// claimed first argument encodes the seed lookup
    /// key, the written type-argument count and the
    /// display form for the expander; a preserving
    /// (formatter) parse stores the display form alone.
    fn parse_reflection_generic_args(&mut self) -> Option<Vec<Expr>> {
        let saved = self.pos;
        let attempt = (|| -> PResult<Option<Vec<Expr>>> {
            let span = self.expect(&Tok::LParen, "`(`")?;
            let head_span = self.span();
            let (lookup, display) = if let Some((rename, _)) = self.eat_hyphenated_rename() {
                if *self.peek() == Tok::ColonColon && matches!(self.peek2(), Tok::Ident(_)) {
                    self.bump(); // `::`
                    let (member, _) = self.ident()?;
                    (format!("{rename}${member}"), format!("{rename}::{member}"))
                } else {
                    (rename.clone(), rename)
                }
            } else if self.hyphenated_qualifier_ahead() {
                let (first, _) = self.ident()?;
                let qualifier = self.parse_hyphenated_segments(first)?;
                self.expect(&Tok::ColonColon, "`::`")?;
                let (member, _) = self.ident()?;
                (
                    format!("{}${member}", sanitize_qualifier(&qualifier)),
                    format!("{qualifier}::{member}"),
                )
            } else {
                let (first, _) = self.ident()?;
                if *self.peek() == Tok::ColonColon && matches!(self.peek2(), Tok::Ident(_)) {
                    self.bump(); // `::`
                    let (member, _) = self.ident()?;
                    (
                        format!("{}${member}", sanitize_qualifier(&first)),
                        format!("{first}::{member}"),
                    )
                } else {
                    (first.clone(), first)
                }
            };
            if *self.peek() != Tok::Lt {
                return Ok(None);
            }
            self.bump(); // `<`
            let mut type_args = Vec::new();
            loop {
                type_args.push(self.parse_type()?);
                if !self.eat(&Tok::Comma) {
                    break;
                }
            }
            self.expect_gt()?;
            if !matches!(self.peek(), Tok::Comma | Tok::RParen) {
                return Ok(None);
            }
            let display = format!(
                "{display}<{}>",
                type_args
                    .iter()
                    .map(crate::fmt::ty)
                    .collect::<Vec<_>>()
                    .join(", ")
            );
            // Closure24: the written type arguments
            // travel with the reflection form in a
            // synthetic `$reflect$typecheck` wrapper,
            // so the checker type-checks them (unknown
            // type, nested unknown, wrong nested
            // arity) instead of discarding them after
            // the display form. A preserving
            // (formatter) parse keeps the display form
            // alone, exactly as written.
            let first = if self.preserve_source {
                Expr {
                    kind: ExprKind::Name(display.clone()),
                    span: head_span.with_end(self.prev_span()),
                }
            } else {
                let encoded = Expr {
                    kind: ExprKind::Name(format!(
                        "$reflect$\u{1}{lookup}\u{1}{}\u{1}{display}",
                        type_args.len()
                    )),
                    span: head_span.with_end(self.prev_span()),
                };
                Expr {
                    kind: ExprKind::GenericCall(
                        "$reflect$typecheck".to_string(),
                        type_args,
                        vec![encoded],
                    ),
                    span: head_span.with_end(self.prev_span()),
                }
            };
            let mut args = vec![first];
            while self.eat(&Tok::Comma) {
                if *self.peek() == Tok::RParen {
                    break;
                }
                if matches!(self.peek(), Tok::Ident(_)) && *self.peek2() == Tok::Colon {
                    let (aname, aspan) = self.ident()?;
                    self.bump(); // `:`
                    let value = self.parse_expr()?;
                    args.push(if self.preserve_source {
                        Expr {
                            kind: ExprKind::NamedArg(aname, Box::new(value)),
                            span: aspan,
                        }
                    } else {
                        Expr {
                            kind: ExprKind::StructLit(
                                "$named".to_string(),
                                vec![(aname, value, aspan)],
                            ),
                            span: aspan,
                        }
                    });
                } else {
                    args.push(self.parse_expr()?);
                }
            }
            self.expect(&Tok::RParen, "`)`")?;
            let _ = span;
            Ok(Some(args))
        })();
        match attempt {
            Ok(Some(args)) => Some(args),
            _ => {
                self.pos = saved;
                None
            }
        }
    }

    /// The tail of a name/path primary (closure23):
    /// further `::segment`s, an explicit generic call
    /// (`pick::<Int>(...)`, `b::pick::<Int>(...)`), a
    /// qualified struct literal (`b::Box { v: 1 }`),
    /// or the plain name / qualified path itself.
    fn parse_qualified_tail(&mut self, mut parts: Vec<String>, span: Span) -> PResult<Expr> {
        while *self.peek() == Tok::ColonColon && !matches!(self.peek2(), Tok::Lt) {
            self.bump(); // ::
            let (part, _) = self.ident()?;
            parts.push(part);
        }
        if *self.peek() == Tok::ColonColon && matches!(self.peek2(), Tok::Lt) {
            self.bump(); // ::
            self.bump(); // <
            let mut type_args = Vec::new();
            loop {
                type_args.push(self.parse_type()?);
                if !self.eat(&Tok::Comma) {
                    break;
                }
            }
            self.expect_gt()?;
            let args = self.parse_call_args()?;
            return Ok(Expr {
                kind: ExprKind::GenericCall(parts.join("::"), type_args, args),
                span: span.with_end(self.prev_span()),
            });
        }
        if parts.len() >= 2
            && !self.no_struct_lit
            && *self.peek() == Tok::LBrace
            && parts
                .last()
                .is_some_and(|last| last.chars().next().is_some_and(|c| c.is_uppercase()))
        {
            // `{ ident :` / `{}` distinguishes a literal
            // from a block, as for a plain struct literal.
            let second = self.toks.get(self.pos + 1).map(|t| &t.tok);
            let third = self.toks.get(self.pos + 2).map(|t| &t.tok);
            if second == Some(&Tok::RBrace) {
                self.bump(); // {
                self.bump(); // }
                return Ok(Expr {
                    kind: ExprKind::StructLit(parts.join("::"), Vec::new()),
                    span: span.with_end(self.prev_span()),
                });
            }
            if matches!(second, Some(Tok::Ident(_))) && third == Some(&Tok::Colon) {
                self.bump(); // {
                let mut fields = Vec::new();
                loop {
                    let (fname, fspan) = self.ident()?;
                    self.expect(&Tok::Colon, "`:`")?;
                    let value = self.parse_expr()?;
                    fields.push((fname, value, fspan));
                    if !self.eat(&Tok::Comma) {
                        break;
                    }
                    if *self.peek() == Tok::RBrace {
                        break;
                    }
                }
                self.expect(&Tok::RBrace, "`}`")?;
                return Ok(Expr {
                    kind: ExprKind::StructLit(parts.join("::"), fields),
                    span: span.with_end(self.prev_span()),
                });
            }
        }
        if parts.len() >= 2 {
            Ok(Expr {
                kind: ExprKind::Qualified(parts),
                span,
            })
        } else {
            Ok(Expr {
                kind: ExprKind::Name(parts.pop().unwrap_or_default()),
                span,
            })
        }
    }

    fn parse_match(&mut self) -> PResult<Expr> {
        let span = self.expect(&Tok::Match, "`match`")?;
        let scrutinee = self.parse_cond()?;
        self.expect(&Tok::LBrace, "`{`")?;
        let mut arms = Vec::new();
        while *self.peek() != Tok::RBrace {
            let aspan = self.span();
            let pattern = self.parse_pattern()?;
            let guard = if self.eat(&Tok::If) {
                Some(self.parse_cond()?)
            } else {
                None
            };
            self.expect(&Tok::FatArrow, "`=>`")?;
            let body = if *self.peek() == Tok::LBrace {
                ArmBody::Block(self.parse_block()?)
            } else {
                ArmBody::Expr(self.parse_expr()?)
            };
            arms.push(Arm {
                pattern,
                guard,
                body,
                span: aspan.with_end(self.prev_span()),
            });
            if !self.eat(&Tok::Comma) {
                break;
            }
        }
        self.expect(&Tok::RBrace, "`}`")?;
        Ok(Expr {
            kind: ExprKind::Match(Box::new(scrutinee), arms),
            span: span.with_end(self.prev_span()),
        })
    }

    fn parse_pattern(&mut self) -> PResult<Pattern> {
        self.enter()?;
        let r = self.parse_pattern_inner();
        self.leave();
        r
    }

    fn parse_pattern_inner(&mut self) -> PResult<Pattern> {
        let first = self.parse_pattern_atom()?;
        if *self.peek() != Tok::Pipe {
            return Ok(first);
        }
        let mut alts = vec![first];
        while self.eat(&Tok::Pipe) {
            alts.push(self.parse_pattern_atom()?);
        }
        Ok(Pattern::Or(alts))
    }

    /// One bound of a range pattern (or a negative integer
    /// literal pattern): `-`? integer literal, plain or suffixed
    /// (`-5`, `255u8`, `-128i8`), or a Char literal (`'a'`).
    fn parse_pattern_bound(&mut self) -> PResult<RangeBound> {
        let neg = self.eat(&Tok::Minus);
        let span = self.span();
        match self.peek().clone() {
            Tok::Int(n) => {
                self.bump();
                Ok(RangeBound {
                    value: if neg { -(n as i128) } else { n as i128 },
                    suffix: None,
                    is_char: false,
                })
            }
            Tok::Num(v) => {
                self.bump();
                if let NumValue::Char(c) = v {
                    if neg {
                        return Err(Diagnostic::new(
                            span,
                            "E002",
                            "a Char pattern bound cannot be negated",
                        ));
                    }
                    return Ok(RangeBound {
                        value: c as i128,
                        suffix: None,
                        is_char: true,
                    });
                }
                // Closure50-a: a UInt128 bound above i128::MAX
                // does not fit the i128 `value`; store its
                // two's-complement bit pattern there (every
                // consumer keys UInt128 bounds as u128).
                if let NumValue::UInt128(magnitude) = v {
                    if neg && magnitude != 0 {
                        return Err(Diagnostic::new(
                            span,
                            "E001",
                            format!(
                                "integer pattern `-{}u128` is out of range for UInt128",
                                magnitude
                            ),
                        ));
                    }
                    return Ok(RangeBound {
                        value: magnitude as i128,
                        suffix: Some(NumSuffix::U128),
                        is_char: false,
                    });
                }
                let Some(magnitude) = v.int_value() else {
                    return Err(Diagnostic::new(
                        span,
                        "E002",
                        format!(
                            "{} literal cannot be a pattern bound; patterns match integer, Char, String and Bool literals",
                            v.type_name()
                        ),
                    ));
                };
                let sfx = v.suffix().expect("integer literal has suffix");
                let value = if neg { -magnitude } else { magnitude };
                let (min, max) = sfx.int_range().expect("integer suffix");
                if value < min || value > max {
                    return Err(Diagnostic::new(
                        span,
                        "E001",
                        format!(
                            "integer pattern `{}{}` is out of range for {}",
                            if neg { "-" } else { "" },
                            v.render(),
                            sfx.type_name()
                        ),
                    ));
                }
                Ok(RangeBound {
                    value,
                    suffix: Some(sfx),
                    is_char: false,
                })
            }
            Tok::IntMag(n, sfx) => {
                self.bump();
                if !neg {
                    return Err(Diagnostic::new(
                        span,
                        "E001",
                        format!(
                            "integer pattern `{}` is out of range for {}",
                            int_mag_text(n, sfx),
                            sfx.type_name()
                        ),
                    ));
                }
                Ok(RangeBound {
                    value: -n,
                    suffix: if sfx == NumSuffix::I64 {
                        None
                    } else {
                        Some(sfx)
                    },
                    is_char: false,
                })
            }
            _ => Err(self.err_expected("integer or Char pattern bound")),
        }
    }

    fn parse_pattern_atom(&mut self) -> PResult<Pattern> {
        match self.peek().clone() {
            Tok::LParen => {
                self.bump();
                let mut pats = Vec::new();
                if *self.peek() != Tok::RParen {
                    loop {
                        pats.push(self.parse_pattern()?);
                        if !self.eat(&Tok::Comma) {
                            break;
                        }
                        if *self.peek() == Tok::RParen {
                            break;
                        }
                    }
                }
                self.expect(&Tok::RParen, "`)`")?;
                Ok(Pattern::Tuple(pats))
            }
            Tok::Underscore => {
                self.bump();
                Ok(Pattern::Wildcard)
            }
            // Open-start range pattern: `..=9` / `..10`.
            Tok::DotDot | Tok::DotDotEq => {
                let inclusive = *self.peek() == Tok::DotDotEq;
                self.bump();
                if !matches!(
                    self.peek(),
                    Tok::Int(_) | Tok::Num(_) | Tok::IntMag(..) | Tok::Minus
                ) {
                    return Err(Diagnostic::new(
                        self.span(),
                        "E002",
                        "range pattern needs at least one bound: `..=9`, `..10`, `5..` or `1..=9` (a bare `..` matches everything; use `_`)",
                    ));
                }
                let hi = self.parse_pattern_bound()?;
                Ok(Pattern::Range {
                    lo: None,
                    hi: Some(hi),
                    inclusive,
                })
            }
            Tok::Int(_) | Tok::Num(_) | Tok::IntMag(..) | Tok::Minus => {
                let lo = self.parse_pattern_bound()?;
                if *self.peek() == Tok::DotDot || *self.peek() == Tok::DotDotEq {
                    let inclusive = *self.peek() == Tok::DotDotEq;
                    self.bump();
                    // `5..` is open-ended; `5..=` must name its end.
                    let hi = if matches!(
                        self.peek(),
                        Tok::Int(_) | Tok::Num(_) | Tok::IntMag(..) | Tok::Minus
                    ) {
                        Some(self.parse_pattern_bound()?)
                    } else if inclusive {
                        return Err(self.err_expected("integer or Char bound after `..=`"));
                    } else {
                        None
                    };
                    Ok(Pattern::Range {
                        lo: Some(lo),
                        hi,
                        inclusive,
                    })
                } else if lo.is_char {
                    let c =
                        char::from_u32(lo.value as u32).expect("Char literal is a scalar value");
                    Ok(Pattern::Literal(LitPat::Num(NumValue::Char(c))))
                } else {
                    Ok(Pattern::Literal(match lo.suffix {
                        None => LitPat::Int(lo.value as i64),
                        // Closure50-a: UInt128 bound value is a
                        // bit pattern (see parse_pattern_bound).
                        Some(NumSuffix::U128) => LitPat::Num(NumValue::UInt128(lo.value as u128)),
                        Some(sfx) => LitPat::Num(
                            NumValue::from_int(sfx, lo.value).expect("bound range-checked"),
                        ),
                    }))
                }
            }
            Tok::Str(s) => {
                self.bump();
                Ok(Pattern::Literal(LitPat::Str(s)))
            }
            Tok::True => {
                self.bump();
                Ok(Pattern::Literal(LitPat::Bool(true)))
            }
            Tok::False => {
                self.bump();
                Ok(Pattern::Literal(LitPat::Bool(false)))
            }
            Tok::Ident(name) => {
                // Closure23r2: a hyphenated names-import
                // rename as a pattern head
                // (`My-Mood::Wild(n)`, `My-Box { v, .. }`,
                // `My-Dog(d)`).
                let renamed = self.eat_hyphenated_rename().map(|(name, _)| name);
                if renamed.is_none() {
                    self.bump();
                }
                let name = renamed.unwrap_or(name);
                // `name @ pattern` binds the whole value too.
                if !name.contains('-')
                    && !name.chars().next().is_some_and(|c| c.is_uppercase())
                    && *self.peek() == Tok::At
                {
                    self.bump(); // `@`
                    let inner = self.parse_pattern_atom()?;
                    return Ok(Pattern::At(name, Box::new(inner)));
                }
                // Closure23: a qualified pattern head —
                // `Mood::Wild(n)`, `v2::Mood::Wild(n)`,
                // `core-lib::Mood::Wild`, a qualified
                // class pattern `v2::Dog(d)`, or a
                // qualified struct pattern
                // `v2::Point { x, .. }`. Stored as
                // written; the loader rewrites the
                // qualifier through its alias maps and
                // the checker validates the owner.
                let mut name = name;
                if !name.contains('-') && self.hyphenated_continuation_ahead() {
                    name = self.parse_hyphenated_segments(name)?;
                }
                let mut qualified = false;
                while self.eat(&Tok::ColonColon) {
                    let (member, _) = self.ident()?;
                    name = format!("{name}::{member}");
                    qualified = true;
                }
                let head_is_type =
                    qualified || name.chars().next().is_some_and(|c| c.is_uppercase());
                if self.eat(&Tok::LParen) {
                    // Closure59-a: a payload is a full
                    // sub-pattern, like tuple/struct fields:
                    // `Some(Some(v))`, `Some(3)`,
                    // `Ok(Point { x, .. })`, `Some(1..=9)`.
                    // It used to accept only a binding name
                    // or `_`, so nesting a variant pattern
                    // was a parse error.
                    let mut subs = Vec::new();
                    if *self.peek() != Tok::RParen {
                        loop {
                            subs.push(self.parse_pattern()?);
                            if !self.eat(&Tok::Comma) {
                                break;
                            }
                            if *self.peek() == Tok::RParen {
                                break;
                            }
                        }
                    }
                    self.expect(&Tok::RParen, "`)`")?;
                    Ok(Pattern::Variant(name, subs))
                } else if head_is_type && *self.peek() == Tok::LBrace {
                    // Struct pattern: `Point { x, y: py, .. }`.
                    self.bump(); // `{`
                    let mut fields: Vec<(String, Pattern)> = Vec::new();
                    let mut rest = false;
                    while *self.peek() != Tok::RBrace {
                        if self.eat(&Tok::DotDot) {
                            rest = true;
                            self.eat(&Tok::Comma);
                            if *self.peek() != Tok::RBrace {
                                return Err(Diagnostic::new(
                                    self.span(),
                                    "E002",
                                    "`..` in a struct pattern must come last: `Point { x, .. }`",
                                ));
                            }
                            break;
                        }
                        let (field, fspan) = self.ident()?;
                        if fields.iter().any(|(f, _)| *f == field) {
                            return Err(Diagnostic::new(
                                fspan,
                                "E002",
                                format!("duplicate field `{field}` in struct pattern"),
                            ));
                        }
                        let sub = if self.eat(&Tok::Colon) {
                            self.parse_pattern()?
                        } else {
                            Pattern::Binding(field.clone())
                        };
                        fields.push((field, sub));
                        if !self.eat(&Tok::Comma) {
                            break;
                        }
                    }
                    self.expect(&Tok::RBrace, "`}`")?;
                    Ok(Pattern::Struct { name, fields, rest })
                } else if head_is_type {
                    Ok(Pattern::Variant(name, Vec::new()))
                } else {
                    Ok(Pattern::Binding(name))
                }
            }
            _ => Err(self.err_expected("pattern")),
        }
    }
}

/// Insert `lhs` as the first argument of the pipeline right side.
/// See `parse_pipeline` for the accepted shapes.
fn pipeline_insert(lhs: Expr, rhs: Expr, span: Span) -> PResult<Expr> {
    let rspan = rhs.span;
    match rhs.kind {
        ExprKind::Call(callee, mut args) => {
            args.insert(0, lhs);
            Ok(ex(ExprKind::Call(callee, args), rspan))
        }
        ExprKind::GenericCall(name, type_args, mut args) => {
            args.insert(0, lhs);
            Ok(ex(ExprKind::GenericCall(name, type_args, args), rspan))
        }
        ExprKind::Try(inner) => Ok(ex(
            ExprKind::Try(Box::new(pipeline_insert(lhs, *inner, span)?)),
            rspan,
        )),
        ExprKind::Await(inner) => Ok(ex(
            ExprKind::Await(Box::new(pipeline_insert(lhs, *inner, span)?)),
            rspan,
        )),
        ExprKind::Field(base, field) => {
            // `x |> make().area`: pipe into the innermost call.
            // `x |> obj.method`: bare callable, `obj.method(x)`.
            if matches!(
                base.kind,
                ExprKind::Call(..)
                    | ExprKind::GenericCall(..)
                    | ExprKind::Try(_)
                    | ExprKind::Await(_)
                    | ExprKind::Index(..)
            ) {
                Ok(ex(
                    ExprKind::Field(
                        Box::new(pipeline_insert(lhs, *base, span)?),
                        field,
                    ),
                    rspan,
                ))
            } else {
                Ok(call_ex(
                    ex(ExprKind::Field(base, field), rspan),
                    vec![lhs],
                    span,
                ))
            }
        }
        ExprKind::Index(base, idx) => {
            if matches!(
                base.kind,
                ExprKind::Call(..)
                    | ExprKind::GenericCall(..)
                    | ExprKind::Try(_)
                    | ExprKind::Await(_)
            ) {
                Ok(ex(
                    ExprKind::Index(
                        Box::new(pipeline_insert(lhs, *base, span)?),
                        idx,
                    ),
                    rspan,
                ))
            } else {
                // `x |> handlers[0]`: call the indexed closure.
                Ok(call_ex(
                    ex(ExprKind::Index(base, idx), rspan),
                    vec![lhs],
                    span,
                ))
            }
        }
        kind @ (ExprKind::Name(_)
        | ExprKind::Qualified(_)
        | ExprKind::Lambda { .. }
        | ExprKind::AsyncLambda { .. }) => Ok(call_ex(
            Expr {
                kind,
                span: rspan,
            },
            vec![lhs],
            span,
        )),
        _ => Err(Diagnostic::new(
            rspan,
            "E002",
            "the right side of `|>` must be a call or a callable: write `x |> f`, `x |> f(a)`, `x |> obj.method(a)` or `x |> |v| ...`",
        )),
    }
}

// ---- contracts and generators (chapters 12 and 8/10) ----

/// Violation message for one clause: kind (with its 1-based
/// index among clauses of that kind), the owning declaration
/// when there is one, and the clause's declared location as
/// file:line:col (line:col when the source name is unknown).
fn contract_msg(kind: &str, display: &str, span: Span, source: &str) -> String {
    let at = if source.is_empty() {
        format!("{}:{}", span.line, span.col)
    } else {
        format!("{source}:{}:{}", span.line, span.col)
    };
    if display.is_empty() {
        format!("contract violation: {kind} failed (declared at {at})")
    } else {
        format!("contract violation: {kind} of `{display}` failed (declared at {at})")
    }
}

/// `if !(clause) { panic(&msg) }`, or under a disabled level
/// `if false && !(clause) { panic(&msg) }`: the clause is
/// still type-checked but never evaluated (short-circuit), so
/// `--contracts=off` cannot hide a clause type error and a
/// clause with side effects does not run.
fn contract_check_stmt(clause: Expr, msg: String, enabled: bool) -> Stmt {
    let cspan = clause.span;
    let negated = ex(ExprKind::Unary(UnOp::Not, Box::new(clause)), cspan);
    let cond = if enabled {
        negated
    } else {
        ex(
            ExprKind::Binary(
                BinOp::And,
                Box::new(ex(ExprKind::Bool(false), cspan)),
                Box::new(negated),
            ),
            cspan,
        )
    };
    Stmt::If {
        cond,
        then: Block {
            stmts: vec![Stmt::Expr(call_ex(
                name_ex("panic", cspan),
                vec![ex(
                    ExprKind::Unary(UnOp::Ref, Box::new(str_ex(&msg, cspan))),
                    cspan,
                )],
                cspan,
            ))],
            tail: None,
            span: cspan,
        },
        els: None,
        span: cspan,
    }
}

/// Conjunction of clauses as one expression (`true` when empty).
fn conjoin(clauses: Vec<Expr>, span: Span) -> Expr {
    let mut iter = clauses.into_iter();
    match iter.next() {
        None => ex(ExprKind::Bool(true), span),
        Some(first) => iter.fold(first, |acc, c| {
            let s = c.span;
            ex(ExprKind::Binary(BinOp::And, Box::new(acc), Box::new(c)), s)
        }),
    }
}

/// Rename free names in a clause expression (parameter
/// substitution for inherited contracts, `self` -> `result`
/// for constructor invariant checks, `$oldN` -> snapshot for
/// disabled ensures). Lambda parameters shadow: a renamed
/// name bound by an inner lambda is left alone inside it.
/// Block `let` bindings are not tracked; clauses are expected
/// to be plain expressions over parameters/`self`/`result`.
/// True when a contract clause mentions a lowercase free
/// name that is not a parameter, `self`/`result`/`old`,
/// or a key of `map` (see `ContractSeed::renamed`).
/// Capitalized names are types/variants, which rich
/// imports either rename through the map or leave valid.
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

fn scope_set_name(base: &str, targets: &[String]) -> String {
    let encoded: Vec<String> = targets
        .iter()
        .map(|target| {
            target
                .replace('%', "%25")
                .replace('$', "%24")
                .replace('+', "%2B")
        })
        .collect();
    format!("{base}$scope${}", encoded.join("+"))
}

/// Closure24: rename the provider targets encoded
/// in a scope-set name through a clause rename map.
fn rename_scope_set_name(
    name: &str,
    map: &std::collections::HashMap<String, Expr>,
) -> Option<String> {
    let targets = scope_set_targets(name)?;
    let base = name.split_once("$scope$")?.0;
    let mut changed = false;
    let renamed: Vec<String> = targets
        .iter()
        .map(|target| {
            let new = match map.get(target) {
                Some(Expr {
                    kind: ExprKind::Name(new),
                    ..
                }) => new.clone(),
                _ => target
                    .split_once("$pin$")
                    .and_then(|(pin_base, _)| match map.get(pin_base) {
                        Some(Expr {
                            kind: ExprKind::Name(new),
                            ..
                        }) => Some(new.clone()),
                        _ => None,
                    })
                    .unwrap_or_else(|| target.clone()),
            };
            if new != *target {
                changed = true;
            }
            new
        })
        .collect();
    changed.then(|| scope_set_name(base, &renamed))
}

fn clause_has_unmapped_free(
    e: &Expr,
    params: &[String],
    map: &std::collections::HashMap<String, String>,
) -> bool {
    match &e.kind {
        ExprKind::Name(n) => {
            // Closure24: a scope-set reference binds
            // its encoded provider declarations; it
            // is unmapped only when a provider target
            // is a plain name absent from the map
            // (pinned/hidden targets are final names
            // of a copy the map renames by base or
            // exact key, checked in `rename_names`).
            if let Some(targets) = scope_set_targets(n) {
                return targets
                    .iter()
                    .any(|target| !target.contains('$') && !map.contains_key(target));
            }
            n.chars()
                .next()
                .is_some_and(|c| c.is_lowercase() || c == '_')
                && !params.contains(n)
                && !matches!(n.as_str(), "self" | "result" | "old")
                && !map.contains_key(n)
        }
        ExprKind::Unary(_, i)
        | ExprKind::Try(i)
        | ExprKind::Await(i)
        | ExprKind::Yield(i)
        | ExprKind::Field(i, _) => clause_has_unmapped_free(i, params, map),
        ExprKind::Binary(_, a, b) | ExprKind::Index(a, b) => {
            clause_has_unmapped_free(a, params, map) || clause_has_unmapped_free(b, params, map)
        }
        ExprKind::Call(callee, args) => {
            clause_has_unmapped_free(callee, params, map)
                || args
                    .iter()
                    .any(|a| clause_has_unmapped_free(a, params, map))
        }
        ExprKind::GenericCall(name, _, args) => {
            // Closure24: the generic callee name is a
            // free reference like any other.
            let callee_unmapped = if let Some(targets) = scope_set_targets(name) {
                targets
                    .iter()
                    .any(|target| !target.contains('$') && !map.contains_key(target))
            } else {
                name.chars()
                    .next()
                    .is_some_and(|c| c.is_lowercase() || c == '_')
                    && !params.contains(name)
                    && !map.contains_key(name)
            };
            callee_unmapped
                || args
                    .iter()
                    .any(|a| clause_has_unmapped_free(a, params, map))
        }
        ExprKind::ListLit(args) | ExprKind::TupleLit(args) => args
            .iter()
            .any(|a| clause_has_unmapped_free(a, params, map)),
        ExprKind::StructLit(_, fields) => fields
            .iter()
            .any(|(_, v, _)| clause_has_unmapped_free(v, params, map)),
        ExprKind::If(c, t, el) => {
            clause_has_unmapped_free(c, params, map)
                || t.stmts
                    .iter()
                    .any(|stmt| clause_stmt_has_unmapped_free(stmt, params, map))
                || el
                    .stmts
                    .iter()
                    .any(|stmt| clause_stmt_has_unmapped_free(stmt, params, map))
        }
        ExprKind::Match(scrut, arms) => {
            clause_has_unmapped_free(scrut, params, map)
                || arms.iter().any(|arm| {
                    arm.guard
                        .as_ref()
                        .is_some_and(|g| clause_has_unmapped_free(g, params, map))
                        || match &arm.body {
                            ArmBody::Expr(body) => clause_has_unmapped_free(body, params, map),
                            ArmBody::Block(block) => block
                                .stmts
                                .iter()
                                .any(|stmt| clause_stmt_has_unmapped_free(stmt, params, map)),
                        }
                })
        }
        // Anything else (closures, blocks, literals,
        // qualified names) is treated as auditable: its
        // free names are bound inside or are types.
        _ => false,
    }
}

fn clause_stmt_has_unmapped_free(
    stmt: &Stmt,
    params: &[String],
    map: &std::collections::HashMap<String, String>,
) -> bool {
    match stmt {
        Stmt::Let { value, .. } | Stmt::LetTuple { value, .. } => {
            clause_has_unmapped_free(value, params, map)
        }
        Stmt::Assign { place, value, .. } => {
            clause_has_unmapped_free(place, params, map)
                || clause_has_unmapped_free(value, params, map)
        }
        Stmt::Return(Some(e), _) | Stmt::Expr(e) => clause_has_unmapped_free(e, params, map),
        _ => false,
    }
}

fn rename_type_names(ty: &mut TypeExpr, map: &std::collections::HashMap<String, Expr>) {
    match ty {
        TypeExpr::Named(name, _) | TypeExpr::Generic(name, _, _) => {
            if let Some(Expr {
                kind: ExprKind::Name(new),
                ..
            }) = map.get(name)
            {
                *name = new.clone();
            }
            if let TypeExpr::Generic(_, args, _) = ty {
                for arg in args {
                    rename_type_names(arg, map);
                }
            }
        }
        TypeExpr::Option(inner, _) | TypeExpr::List(inner, _) | TypeExpr::Ref(_, inner, _) => {
            rename_type_names(inner, map)
        }
        TypeExpr::Result(a, b, _) => {
            rename_type_names(a, map);
            rename_type_names(b, map);
        }
        TypeExpr::Tuple(ts, _) => {
            for t in ts {
                rename_type_names(t, map);
            }
        }
        TypeExpr::Fn(params, ret, _) => {
            for param in params {
                rename_type_names(param, map);
            }
            rename_type_names(ret, map);
        }
    }
}

/// `map` without the names `bound` binds: a pattern, loop
/// or select binding shadows a renamed (local) function of
/// the same name inside its scope (closure56-a — renaming
/// through the binding turned the bound variable into the
/// mangled function name and the program failed with
/// `unknown name $local$1$f`).
fn rename_map_without(
    map: &std::collections::HashMap<String, Expr>,
    bound: &[String],
) -> std::collections::HashMap<String, Expr> {
    map.iter()
        .filter(|(k, _)| !bound.contains(k))
        .map(|(k, v)| (k.clone(), v.clone()))
        .collect()
}

fn rename_names(e: &mut Expr, map: &std::collections::HashMap<String, Expr>) {
    match &mut e.kind {
        ExprKind::Name(n) => {
            if let Some(replacement) = map.get(n) {
                let span = e.span;
                *e = replacement.clone();
                e.span = span;
            } else if let Some(new) = rename_scope_set_name(n, map) {
                *n = new;
            }
        }
        ExprKind::Lambda { params, body, .. } | ExprKind::AsyncLambda { params, body, .. } => {
            let inner: std::collections::HashMap<String, Expr> = map
                .iter()
                .filter(|(k, _)| !params.iter().any(|(p, _, _)| p == *k))
                .map(|(k, v)| (k.clone(), v.clone()))
                .collect();
            if !inner.is_empty() {
                rename_names(body, &inner);
            }
        }
        ExprKind::Unary(_, i)
        | ExprKind::Try(i)
        | ExprKind::Await(i)
        | ExprKind::Yield(i)
        | ExprKind::YieldFrom(i)
        | ExprKind::Spread(i)
        | ExprKind::DeferExpr(i)
        | ExprKind::NamedArg(_, i)
        | ExprKind::Field(i, _) => rename_names(i, map),
        ExprKind::Binary(_, a, b)
        | ExprKind::Index(a, b)
        | ExprKind::Coalesce(a, b)
        | ExprKind::Pipeline(a, b) => {
            rename_names(a, map);
            rename_names(b, map);
        }
        ExprKind::SafeNav(base, _, args) => {
            rename_names(base, map);
            if let Some(args) = args {
                for a in args {
                    rename_names(a, map);
                }
            }
        }
        ExprKind::MacroCall(_, args) => {
            for a in args {
                rename_names(a, map);
            }
        }
        ExprKind::Interp(segs) => {
            for seg in segs {
                if let InterpSeg::Expr(inner) = seg {
                    rename_names(inner, map);
                }
            }
        }
        ExprKind::Call(callee, args) => {
            rename_names(callee, map);
            for a in args {
                rename_names(a, map);
            }
        }
        ExprKind::GenericCall(name, type_args, args) => {
            if let Some(Expr {
                kind: ExprKind::Name(new),
                ..
            }) = map.get(name)
            {
                *name = new.clone();
            } else if let Some(new) = rename_scope_set_name(name, map) {
                *name = new;
            }
            for ty in type_args {
                rename_type_names(ty, map);
            }
            for a in args {
                rename_names(a, map);
            }
        }
        ExprKind::ListLit(args) | ExprKind::TupleLit(args) | ExprKind::SpreadList(args) => {
            for a in args {
                rename_names(a, map);
            }
        }
        ExprKind::StructLit(_, fields) => {
            for (_, v, _) in fields {
                rename_names(v, map);
            }
        }
        ExprKind::If(c, t, el) => {
            rename_names(c, map);
            rename_names_block(t, map);
            rename_names_block(el, map);
        }
        ExprKind::Match(scrut, arms) | ExprKind::When(scrut, arms) => {
            rename_names(scrut, map);
            for arm in arms {
                let mut bound = Vec::new();
                collect_pattern_bindings(&arm.pattern, &mut bound);
                let inner = rename_map_without(map, &bound);
                if let Some(g) = &mut arm.guard {
                    rename_names(g, &inner);
                }
                match &mut arm.body {
                    ArmBody::Expr(e) => rename_names(e, &inner),
                    ArmBody::Block(b) => rename_names_block(b, &inner),
                }
            }
        }
        ExprKind::IfLet(segs, then, els) => {
            let mut bound = Vec::new();
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(pattern, value, _) => {
                        rename_names(value, map);
                        collect_pattern_bindings(pattern, &mut bound);
                    }
                    LetChainSeg::Cond(cond) => {
                        let inner = rename_map_without(map, &bound);
                        rename_names(cond, &inner);
                    }
                }
            }
            let inner = rename_map_without(map, &bound);
            rename_names_block(then, &inner);
            rename_names_block(els, map);
        }
        ExprKind::Block(b) | ExprKind::Defer(b) => rename_names_block(b, map),
        ExprKind::Guard { cond, els } => {
            rename_names(cond, map);
            rename_names_block(els, map);
        }
        ExprKind::Select(arms) => {
            for arm in arms {
                let binding = match &mut arm.kind {
                    SelectArmKind::Recv { binding, channel } => {
                        rename_names(channel, map);
                        binding.clone()
                    }
                    SelectArmKind::Send {
                        binding,
                        channel,
                        value,
                    } => {
                        rename_names(channel, map);
                        rename_names(value, map);
                        binding.clone()
                    }
                    SelectArmKind::Timeout(ms) => {
                        rename_names(ms, map);
                        None
                    }
                    SelectArmKind::Default => None,
                };
                let bound: Vec<String> = binding.into_iter().collect();
                let inner = rename_map_without(map, &bound);
                rename_names_block(&mut arm.body, &inner);
            }
        }
        _ => {}
    }
}

fn rename_names_block(b: &mut Block, map: &std::collections::HashMap<String, Expr>) {
    let mut map = map.clone();
    for stmt in &mut b.stmts {
        // Bindings introduced by this statement shadow a
        // renamed function of the same name from here on
        // (closure56-a: `let (f, g) = ...` after `fn f`
        // used to rename the tuple binding's uses).
        let shadowed: Vec<String> = match stmt {
            Stmt::Let { name, .. } => vec![name.clone()],
            Stmt::LetTuple { names, .. } => names.clone(),
            _ => Vec::new(),
        };
        match stmt {
            Stmt::Let { value, .. } | Stmt::LetTuple { value, .. } => rename_names(value, &map),
            Stmt::Assign { place, value, .. } => {
                rename_names(place, &map);
                rename_names(value, &map);
            }
            Stmt::Return(Some(e), _) | Stmt::Expr(e) => rename_names(e, &map),
            Stmt::If {
                cond, then, els, ..
            } => {
                rename_names(cond, &map);
                rename_names_block(then, &map);
                if let Some(e) = els {
                    match &mut **e {
                        StmtOrBlock::Block(b) => rename_names_block(b, &map),
                        StmtOrBlock::If(s) => {
                            let mut holder = Block {
                                stmts: vec![(**s).clone()],
                                tail: None,
                                span: e_span(s),
                            };
                            rename_names_block(&mut holder, &map);
                            **s = holder.stmts.remove(0);
                        }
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
                rename_names(cond, &map);
                for inv in invariants {
                    rename_names(inv, &map);
                }
                if let Some(variant) = variant {
                    rename_names(variant, &map);
                }
                rename_names_block(body, &map);
            }
            Stmt::For {
                name,
                from,
                to,
                body,
                invariants,
                variant,
                ..
            } => {
                rename_names(from, &map);
                rename_names(to, &map);
                let inner = rename_map_without(&map, std::slice::from_ref(name));
                for inv in invariants {
                    rename_names(inv, &inner);
                }
                if let Some(variant) = variant {
                    rename_names(variant, &inner);
                }
                rename_names_block(body, &inner);
            }
            Stmt::ForEach {
                name,
                pattern,
                iter,
                body,
                invariants,
                variant,
                ..
            } => {
                rename_names(iter, &map);
                // Closure63-a: the pattern's bindings
                // shadow a renamed local function in the
                // body, exactly like the loop name.
                let bound: Vec<String> = match pattern {
                    Some(pat) => pat.binding_names(),
                    None => vec![name.clone()],
                };
                let inner = rename_map_without(&map, &bound);
                for inv in invariants {
                    rename_names(inv, &inner);
                }
                if let Some(variant) = variant {
                    rename_names(variant, &inner);
                }
                rename_names_block(body, &inner);
            }
            Stmt::IfLet {
                segs, then, els, ..
            } => {
                let mut bound = Vec::new();
                for seg in segs {
                    match seg {
                        LetChainSeg::Pattern(pattern, value, _) => {
                            rename_names(value, &map);
                            collect_pattern_bindings(pattern, &mut bound);
                        }
                        LetChainSeg::Cond(cond) => {
                            let inner = rename_map_without(&map, &bound);
                            rename_names(cond, &inner);
                        }
                    }
                }
                let inner = rename_map_without(&map, &bound);
                rename_names_block(then, &inner);
                if let Some(e) = els {
                    match &mut **e {
                        StmtOrBlock::Block(b) => rename_names_block(b, &map),
                        StmtOrBlock::If(s) => {
                            let mut holder = Block {
                                stmts: vec![(**s).clone()],
                                tail: None,
                                span: e_span(s),
                            };
                            rename_names_block(&mut holder, &map);
                            **s = holder.stmts.remove(0);
                        }
                    }
                }
            }
            Stmt::WhileLet { segs, body, .. } => {
                let mut bound = Vec::new();
                for seg in segs {
                    match seg {
                        LetChainSeg::Pattern(pattern, value, _) => {
                            rename_names(value, &map);
                            collect_pattern_bindings(pattern, &mut bound);
                        }
                        LetChainSeg::Cond(cond) => {
                            let inner = rename_map_without(&map, &bound);
                            rename_names(cond, &inner);
                        }
                    }
                }
                let inner = rename_map_without(&map, &bound);
                rename_names_block(body, &inner);
            }
            Stmt::LetPattern {
                pattern,
                value,
                els,
                ..
            } => {
                rename_names(value, &map);
                if let Some(els) = els {
                    rename_names_block(els, &map);
                }
                let mut bound = Vec::new();
                collect_pattern_bindings(pattern, &mut bound);
                for name in bound {
                    map.remove(&name);
                }
            }
            Stmt::GuardLet {
                name, value, els, ..
            } => {
                rename_names(value, &map);
                rename_names_block(els, &map);
                map.remove(name);
            }
            _ => {}
        }
        for name in &shadowed {
            map.remove(name);
        }
    }
    if let Some(tail) = &mut b.tail {
        rename_names(tail, &map);
    }
}

/// Display owner for contract messages: an actor handler's
/// owner is the synthetic `$Name$State`, shown as `Name`.
fn contract_display(owner: Option<&str>, name: &str) -> String {
    match owner {
        Some(owner) => {
            let shown = owner
                .strip_prefix('$')
                .and_then(|rest| rest.strip_suffix("$State"))
                .unwrap_or(owner);
            format!("{shown}::{name}")
        }
        None => name.to_string(),
    }
}

/// Contract parts for a `lazy generator fn` (closure batch
/// 12): `requires` statements for the wrapper (checked in
/// the caller, before the producer thread spawns),
/// `old(...)` snapshot statements for the producer entry,
/// and `ensures` check statements evaluated per yielded
/// element in the producer with `result` bound to the
/// element about to be sent. There is no final-element
/// check on exhaustion: no `result` exists there.
fn lazy_contract_parts(
    owner: Option<&str>,
    name: &str,
    requires: Vec<Expr>,
    mut ensures: Vec<Expr>,
    source: &str,
) -> PResult<(Vec<Stmt>, Vec<Stmt>, Vec<Stmt>)> {
    let level = contract_level();
    for clause in &requires {
        if contains_old_call(clause) {
            return Err(Diagnostic::new(
                clause.span,
                "E002",
                "`old(...)` is only allowed in `ensures`; in `requires` the value is already the entry value",
            ));
        }
    }
    let mut old_snapshots: Vec<Expr> = Vec::new();
    for clause in &mut ensures {
        extract_old(clause, &mut old_snapshots)?;
    }
    let display = contract_display(owner, name);
    let requires_stmts: Vec<Stmt> = requires
        .into_iter()
        .enumerate()
        .map(|(i, c)| {
            let msg = contract_msg(
                &format!("precondition #{}", i + 1),
                &display,
                c.span,
                source,
            );
            contract_check_stmt(c, msg, level >= CONTRACT_PRE)
        })
        .collect();
    let mut snapshot_stmts: Vec<Stmt> = Vec::new();
    if level >= CONTRACT_ENSURE {
        for (i, snapshot) in old_snapshots.into_iter().enumerate() {
            snapshot_stmts.push(Stmt::Let {
                name: format!("$old{i}"),
                span: snapshot.span,
                mutable: false,
                ty: None,
                value: snapshot,
            });
        }
    } else {
        let map: std::collections::HashMap<String, Expr> = old_snapshots
            .into_iter()
            .enumerate()
            .map(|(i, s)| (format!("$old{i}"), s))
            .collect();
        for clause in &mut ensures {
            rename_names(clause, &map);
        }
    }
    let ensures_stmts: Vec<Stmt> = ensures
        .into_iter()
        .enumerate()
        .map(|(i, c)| {
            let msg = contract_msg(
                &format!("postcondition #{}", i + 1),
                &display,
                c.span,
                source,
            );
            contract_check_stmt(c, msg, level >= CONTRACT_ENSURE)
        })
        .collect();
    Ok((requires_stmts, snapshot_stmts, ensures_stmts))
}

/// Build the checking wrapper + inner function for a declaration
/// with `requires`/`ensures` clauses. The wrapper keeps the
/// written name/signature; the body moves to `$contract$<name>`.
/// Clause expressions keep their written spans, so a type error
/// in a clause points at the clause, and the panic message names
/// the clause position.
#[allow(clippy::too_many_arguments)]
fn contract_wrap(
    decl: FnDecl,
    owner: Option<&str>,
    requires: Vec<Expr>,
    mut ensures: Vec<Expr>,
    type_params: &[(String, Option<String>)],
    params: &[(String, TypeExpr, Span)],
    ret: &TypeExpr,
    span: Span,
    source: &str,
) -> PResult<(FnDecl, FnDecl)> {
    let level = contract_level();
    // `old(expr)` in `ensures`: snapshot the value on entry
    // (after `requires` passes, before the body runs), because a
    // non-Copy parameter is moved into the body and cannot be read
    // afterwards. `old` in `requires` is meaningless and rejected.
    for clause in &requires {
        if contains_old_call(clause) {
            return Err(Diagnostic::new(
                clause.span,
                "E002",
                "`old(...)` is only allowed in `ensures`; in `requires` the value is already the entry value",
            ));
        }
    }
    let mut old_snapshots: Vec<Expr> = Vec::new();
    for clause in &mut ensures {
        extract_old(clause, &mut old_snapshots)?;
    }
    let display = contract_display(owner, &decl.name);
    // Owner-unique inner name: with a plain `$contract$<name>`,
    // a `super.m()` call from a subclass that overrides `m`
    // would dispatch the wrapper's inner call to the override
    // body. The `$` names cannot be written in source, so this
    // is invisible outside the compiler.
    let inner_name = match owner {
        Some(owner) => format!("$contract${owner}${}", decl.name),
        None => format!("$contract${}", decl.name),
    };
    let mut stmts: Vec<Stmt> = requires
        .into_iter()
        .enumerate()
        .map(|(i, c)| {
            let msg = contract_msg(
                &format!("precondition #{}", i + 1),
                &display,
                c.span,
                source,
            );
            contract_check_stmt(c, msg, level >= CONTRACT_PRE)
        })
        .collect();
    if level >= CONTRACT_ENSURE {
        for (i, snapshot) in old_snapshots.into_iter().enumerate() {
            stmts.push(Stmt::Let {
                name: format!("$old{i}"),
                span: snapshot.span,
                mutable: false,
                ty: None,
                value: snapshot,
            });
        }
    } else {
        // Ensures disabled: no snapshot is evaluated. The dead
        // clause still type-checks with the snapshot expression
        // inlined where `$oldN` stood.
        let map: std::collections::HashMap<String, Expr> = old_snapshots
            .into_iter()
            .enumerate()
            .map(|(i, s)| (format!("$old{i}"), s))
            .collect();
        for clause in &mut ensures {
            rename_names(clause, &map);
        }
    }
    let args: Vec<Expr> = params
        .iter()
        .map(|(n, _, pspan)| name_ex(n, *pspan))
        .collect();
    let has_self = params.first().map(|(n, _, _)| n == "self").unwrap_or(false);
    let call = match owner {
        None if !type_params.is_empty() => ex(
            ExprKind::GenericCall(
                inner_name.clone(),
                type_params.iter().map(|(n, _)| named_ty(n, span)).collect(),
                args,
            ),
            span,
        ),
        None => call_ex(name_ex(&inner_name, span), args, span),
        Some(_) if has_self => call_ex(
            field_ex(name_ex("self", span), &inner_name, span),
            args.into_iter().skip(1).collect(),
            span,
        ),
        Some(owner) => call_ex(
            ex(
                ExprKind::Qualified(vec![owner.to_string(), inner_name.clone()]),
                span,
            ),
            args,
            span,
        ),
    };
    // Async contracts (stage 7): the wrapper is async and
    // awaits the inner async body, so requires run before
    // the future starts and ensures after it completes.
    let call = if decl.is_async {
        ex(ExprKind::Await(Box::new(call)), span)
    } else {
        call
    };
    stmts.push(Stmt::Let {
        name: "result".to_string(),
        span,
        mutable: false,
        ty: None,
        value: call,
    });
    stmts.extend(ensures.into_iter().enumerate().map(|(i, c)| {
        let msg = contract_msg(
            &format!("postcondition #{}", i + 1),
            &display,
            c.span,
            source,
        );
        contract_check_stmt(c, msg, level >= CONTRACT_ENSURE)
    }));
    stmts.push(Stmt::Return(Some(name_ex("result", span)), span));
    let wrapper = FnDecl {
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
        name: decl.name.clone(),
        is_async: decl.is_async,
        async_postfix: decl.async_postfix,
        is_init: decl.is_init,
        span: decl.span,
        type_params: decl.type_params.clone(),
        params: decl.params.clone(),
        ret: ret.clone(),
        body: Block {
            stmts,
            tail: None,
            span,
        },
    };
    let inner = FnDecl {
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
        name: inner_name,
        is_async: decl.is_async,
        async_postfix: decl.async_postfix,
        is_init: decl.is_init,
        span: decl.span,
        type_params: decl.type_params,
        params: decl.params,
        ret: ret.clone(),
        body: decl.body,
    };
    Ok((wrapper, inner))
}

/// Synthetic per-class invariant checker name. Unique per
/// class (not one virtual slot) so a subclass in another file
/// never collides with a parent checker it cannot see; the
/// chain to the parent checker is explicit (`super.…`) when
/// the parent invariant is known from this file.
fn invariant_check_name(class: &str) -> String {
    format!("$invariant$check${class}")
}

fn invariant_check_stmt(class: &str, receiver: &str, span: Span) -> Stmt {
    Stmt::Expr(method_ex(
        name_ex(receiver, span),
        &invariant_check_name(class),
        Vec::new(),
        span,
    ))
}

/// The `$invariant$check$<Class>(self: &Self) -> Unit` method:
/// parent chain first (when known), then this class's clauses.
fn invariant_check_decl(
    class: &str,
    parent_with_invariant: Option<&str>,
    invariants: &[Expr],
    span: Span,
    source: &str,
) -> FnDecl {
    let mut stmts = Vec::new();
    if let Some(parent) = parent_with_invariant {
        stmts.push(Stmt::Expr(method_ex(
            name_ex("super", span),
            &invariant_check_name(parent),
            Vec::new(),
            span,
        )));
    }
    for (i, clause) in invariants.iter().enumerate() {
        let msg = contract_msg(
            &format!("class invariant #{}", i + 1),
            class,
            clause.span,
            source,
        );
        stmts.push(contract_check_stmt(
            clause.clone(),
            msg,
            contract_level() >= CONTRACT_INVARIANT,
        ));
    }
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
        generator: GeneratorKind::None,
        vis: None,
        is_final: false,
        is_override: false,
        name: invariant_check_name(class),
        is_async: false,
        async_postfix: false,
        is_init: false,
        span,
        type_params: Vec::new(),
        params: vec![(
            "self".to_string(),
            TypeExpr::Ref(false, Box::new(named_ty("Self", span)), span),
            span,
        )],
        ret: named_ty("Unit", span),
        body: Block {
            stmts,
            tail: None,
            span,
        },
    }
}

enum InvariantMode {
    None,
    /// Prepend the check to the body (async, lazy generator,
    /// owning receiver: no exit point where `self` is usable).
    EntryOnly,
    /// Wrapper checks on entry and exit around an inner body.
    EntryExit,
    /// Associated constructor returning the class: check the
    /// constructed `result` on exit.
    ConstructorExit,
}

fn invariant_mode(
    class: &str,
    decl: &FnDecl,
    vis: Option<Visibility>,
    is_abstract: bool,
) -> InvariantMode {
    if is_abstract {
        return InvariantMode::None;
    }
    let has_self = decl
        .params
        .first()
        .map(|(n, _, _)| n == "self")
        .unwrap_or(false);
    if !has_self {
        let returns_class = matches!(&decl.ret, TypeExpr::Named(n, _) if n == class || n == "Self");
        return if returns_class {
            InvariantMode::ConstructorExit
        } else {
            InvariantMode::None
        };
    }
    // Eiffel rule: the invariant is checked around exported
    // routines only; a private helper may run while the object
    // is temporarily inconsistent.
    if vis == Some(Visibility::Private) {
        return InvariantMode::None;
    }
    // Async methods with a borrowed self get entry+exit
    // checks too (stage 7): the wrapper awaits the inner
    // body, then re-checks before returning.
    if matches!(&decl.ret, TypeExpr::Generic(n, _, _) if n == "Generator") {
        return InvariantMode::EntryOnly;
    }
    match &decl.params[0].1 {
        TypeExpr::Ref(..) => InvariantMode::EntryExit,
        _ => InvariantMode::EntryOnly,
    }
}

/// Wrap one method for class-invariant checking. Returns the
/// declaration to keep under the written name plus, for the
/// wrapper modes, the inner body declaration (owner-unique
/// name, like contract inners, so `super.m()` cannot dispatch
/// into an override body).
fn invariant_wrap_decl(
    class: &str,
    mut decl: FnDecl,
    vis: Option<Visibility>,
    is_abstract: bool,
) -> (FnDecl, Option<FnDecl>) {
    let span = decl.span;
    match invariant_mode(class, &decl, vis, is_abstract) {
        InvariantMode::None => (decl, None),
        InvariantMode::EntryOnly => {
            decl.body
                .stmts
                .insert(0, invariant_check_stmt(class, "self", span));
            (decl, None)
        }
        mode @ (InvariantMode::EntryExit | InvariantMode::ConstructorExit) => {
            let inner_name = format!("$invwrap${class}${}", decl.name);
            let args: Vec<Expr> = decl
                .params
                .iter()
                .map(|(n, _, pspan)| name_ex(n, *pspan))
                .collect();
            let call = match mode {
                InvariantMode::EntryExit => call_ex(
                    field_ex(name_ex("self", span), &inner_name, span),
                    args.into_iter().skip(1).collect(),
                    span,
                ),
                _ => call_ex(
                    ex(
                        ExprKind::Qualified(vec![class.to_string(), inner_name.clone()]),
                        span,
                    ),
                    args,
                    span,
                ),
            };
            let mut stmts = Vec::new();
            if matches!(mode, InvariantMode::EntryExit) {
                stmts.push(invariant_check_stmt(class, "self", span));
            }
            let call = if decl.is_async {
                ex(ExprKind::Await(Box::new(call)), span)
            } else {
                call
            };
            stmts.push(Stmt::Let {
                name: "result".to_string(),
                span,
                mutable: false,
                ty: None,
                value: call,
            });
            let receiver = match mode {
                InvariantMode::EntryExit => "self",
                _ => "result",
            };
            stmts.push(invariant_check_stmt(class, receiver, span));
            stmts.push(Stmt::Return(Some(name_ex("result", span)), span));
            let inner = FnDecl {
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
                name: inner_name,
                is_async: decl.is_async,
                async_postfix: false,
                is_init: false,
                span: decl.span,
                type_params: decl.type_params.clone(),
                params: decl.params.clone(),
                ret: decl.ret.clone(),
                body: std::mem::replace(
                    &mut decl.body,
                    Block {
                        stmts,
                        tail: None,
                        span,
                    },
                ),
            };
            (decl, Some(inner))
        }
    }
}

/// Desugar loop contract clauses around a parsed loop
/// statement. Invariants are checked before the loop (while/
/// loop only: a `for` invariant may read the loop variable),
/// at the start and end of every iteration, and on `break`/
/// `return` exits from the body, so `continue` (which reaches
/// the next iteration start) and every other exit path are
/// covered. The variant is evaluated at each iteration start:
/// it must be >= 0 and strictly smaller than at the previous
/// iteration start. With no clauses the statement is returned
/// untouched.
fn loop_contract_stmt(
    stmt: Stmt,
    invariants: Vec<Expr>,
    variant: Option<Expr>,
    label: Option<String>,
    span: Span,
    source: &str,
    check_before: bool,
) -> Stmt {
    if invariants.is_empty() && variant.is_none() {
        return stmt;
    }
    let level = contract_level();
    let inv_checks = |invariants: &[Expr]| -> Vec<Stmt> {
        invariants
            .iter()
            .enumerate()
            .map(|(i, clause)| {
                let msg = contract_msg(
                    &format!("loop invariant #{}", i + 1),
                    "",
                    clause.span,
                    source,
                );
                contract_check_stmt(clause.clone(), msg, level >= CONTRACT_INVARIANT)
            })
            .collect()
    };
    let (mut stmt, body) = match stmt {
        Stmt::While {
            cond,
            body,
            span: s,
            label: l,
            ..
        } => (
            Stmt::While {
                is_loop: false,
                invariants: Vec::new(),
                variant: None,
                cond,
                body: Block {
                    stmts: Vec::new(),
                    tail: None,
                    span: s,
                },
                span: s,
                label: l,
            },
            body,
        ),
        Stmt::For {
            name,
            span: s,
            from,
            to,
            inclusive,
            body,
            label: l,
            ..
        } => (
            Stmt::For {
                invariants: Vec::new(),
                variant: None,
                name,
                span: s,
                from,
                to,
                inclusive,
                body: Block {
                    stmts: Vec::new(),
                    tail: None,
                    span: s,
                },
                label: l,
            },
            body,
        ),
        Stmt::ForEach {
            name,
            pattern,
            span: s,
            iter,
            body,
            label: l,
            ..
        } => (
            Stmt::ForEach {
                invariants: Vec::new(),
                variant: None,
                name,
                pattern,
                span: s,
                iter,
                body: Block {
                    stmts: Vec::new(),
                    tail: None,
                    span: s,
                },
                label: l,
            },
            body,
        ),
        other => return other,
    };
    let mut body = body;
    // `break`/`return` exits check the invariant first.
    rewrite_loop_exits_block(&mut body, label.as_deref(), &inv_checks(&invariants), 0);
    let mut new_stmts: Vec<Stmt> = Vec::new();
    if let Some(variant) = &variant {
        let vspan = variant.span;
        if level >= CONTRACT_ALL {
            new_stmts.push(Stmt::Let {
                name: "$variant".to_string(),
                span: vspan,
                mutable: false,
                ty: None,
                value: variant.clone(),
            });
            let non_negative = ex(
                ExprKind::Binary(
                    BinOp::Ge,
                    Box::new(name_ex("$variant", vspan)),
                    Box::new(ex(ExprKind::Int(0), vspan)),
                ),
                vspan,
            );
            new_stmts.push(contract_check_stmt(
                non_negative,
                format!(
                    "contract violation: loop variant is negative (declared at {})",
                    contract_at(vspan, source)
                ),
                true,
            ));
            let decreases = ex(
                ExprKind::Binary(
                    BinOp::Or,
                    Box::new(name_ex("$variant$first", vspan)),
                    Box::new(ex(
                        ExprKind::Binary(
                            BinOp::Lt,
                            Box::new(name_ex("$variant", vspan)),
                            Box::new(name_ex("$variant$prev", vspan)),
                        ),
                        vspan,
                    )),
                ),
                vspan,
            );
            new_stmts.push(contract_check_stmt(
                decreases,
                format!(
                    "contract violation: loop variant did not decrease (declared at {})",
                    contract_at(vspan, source)
                ),
                true,
            ));
            new_stmts.push(Stmt::Assign {
                place: name_ex("$variant$prev", vspan),
                value: name_ex("$variant", vspan),
                span: vspan,
                compound: None,
            });
            new_stmts.push(Stmt::Assign {
                place: name_ex("$variant$first", vspan),
                value: ex(ExprKind::Bool(false), vspan),
                span: vspan,
                compound: None,
            });
        } else {
            // Variant disabled: type-check it, never evaluate.
            let non_negative = ex(
                ExprKind::Binary(
                    BinOp::Ge,
                    Box::new(variant.clone()),
                    Box::new(ex(ExprKind::Int(0), vspan)),
                ),
                vspan,
            );
            new_stmts.push(contract_check_stmt(
                non_negative,
                format!(
                    "contract violation: loop variant is negative (declared at {})",
                    contract_at(vspan, source)
                ),
                false,
            ));
        }
    }
    new_stmts.extend(inv_checks(&invariants));
    new_stmts.extend(body.stmts);
    if let Some(tail) = body.tail {
        new_stmts.push(Stmt::Expr(*tail));
    }
    new_stmts.extend(inv_checks(&invariants));
    let new_body = Block {
        stmts: new_stmts,
        tail: None,
        span: body.span,
    };
    match &mut stmt {
        Stmt::While { body, .. } | Stmt::For { body, .. } | Stmt::ForEach { body, .. } => {
            *body = new_body;
        }
        _ => unreachable!(),
    }
    let mut outer: Vec<Stmt> = Vec::new();
    if variant.is_some() && level >= CONTRACT_ALL {
        outer.push(Stmt::Let {
            name: "$variant$prev".to_string(),
            span,
            mutable: true,
            ty: None,
            value: ex(ExprKind::Int(0), span),
        });
        outer.push(Stmt::Let {
            name: "$variant$first".to_string(),
            span,
            mutable: true,
            ty: None,
            value: ex(ExprKind::Bool(true), span),
        });
    }
    if check_before {
        outer.extend(inv_checks(&invariants));
    }
    outer.push(stmt);
    Stmt::Expr(ex(
        ExprKind::Block(Block {
            stmts: outer,
            tail: None,
            span,
        }),
        span,
    ))
}

fn contract_at(span: Span, source: &str) -> String {
    if source.is_empty() {
        format!("{}:{}", span.line, span.col)
    } else {
        format!("{source}:{}:{}", span.line, span.col)
    }
}

/// Insert invariant checks before `break` (targeting this
/// loop) and `return` statements in a loop body. `depth` is
/// the nested-loop depth: an unlabeled `break` only targets
/// this loop at depth 0, a labeled one targets it by name at
/// any depth. Closures and `defer` blocks are not entered:
/// their exits are not this loop's exits.
fn rewrite_loop_exits_block(block: &mut Block, label: Option<&str>, checks: &[Stmt], depth: usize) {
    if checks.is_empty() {
        return;
    }
    let mut out: Vec<Stmt> = Vec::with_capacity(block.stmts.len());
    for mut stmt in std::mem::take(&mut block.stmts) {
        match &mut stmt {
            Stmt::Break(break_label, _) => {
                let targets = match break_label {
                    None => depth == 0,
                    Some(l) => Some(l.as_str()) == label,
                };
                if targets {
                    out.extend(checks.iter().cloned());
                }
                out.push(stmt);
            }
            Stmt::Return(value, rspan) => {
                let rspan = *rspan;
                let mut inner: Vec<Stmt> = Vec::new();
                let ret = match value.take() {
                    Some(e) => {
                        inner.push(Stmt::Let {
                            name: "$loopret".to_string(),
                            span: rspan,
                            mutable: false,
                            ty: None,
                            value: e,
                        });
                        Stmt::Return(Some(name_ex("$loopret", rspan)), rspan)
                    }
                    None => Stmt::Return(None, rspan),
                };
                inner.extend(checks.iter().cloned());
                inner.push(ret);
                out.push(Stmt::Expr(ex(
                    ExprKind::Block(Block {
                        stmts: inner,
                        tail: None,
                        span: rspan,
                    }),
                    rspan,
                )));
            }
            _ => {
                rewrite_loop_exits_stmt(&mut stmt, label, checks, depth);
                out.push(stmt);
            }
        }
    }
    block.stmts = out;
    if let Some(tail) = &mut block.tail {
        rewrite_loop_exits_expr(tail, label, checks, depth);
    }
}

fn rewrite_loop_exits_stmt(stmt: &mut Stmt, label: Option<&str>, checks: &[Stmt], depth: usize) {
    match stmt {
        Stmt::If { then, els, .. } => {
            rewrite_loop_exits_block(then, label, checks, depth);
            if let Some(e) = els {
                match &mut **e {
                    StmtOrBlock::Block(b) => rewrite_loop_exits_block(b, label, checks, depth),
                    StmtOrBlock::If(s) => rewrite_loop_exits_stmt(s, label, checks, depth),
                }
            }
        }
        Stmt::While { body, .. } | Stmt::For { body, .. } | Stmt::ForEach { body, .. } => {
            rewrite_loop_exits_block(body, label, checks, depth + 1);
        }
        Stmt::Expr(e) | Stmt::Let { value: e, .. } | Stmt::LetTuple { value: e, .. } => {
            rewrite_loop_exits_expr(e, label, checks, depth);
        }
        Stmt::Assign { value, .. } => rewrite_loop_exits_expr(value, label, checks, depth),
        _ => {}
    }
}

fn rewrite_loop_exits_expr(e: &mut Expr, label: Option<&str>, checks: &[Stmt], depth: usize) {
    match &mut e.kind {
        ExprKind::Block(b) => rewrite_loop_exits_block(b, label, checks, depth),
        ExprKind::If(_, t, el) => {
            rewrite_loop_exits_block(t, label, checks, depth);
            rewrite_loop_exits_block(el, label, checks, depth);
        }
        ExprKind::Match(_, arms) => {
            for arm in arms {
                if let ArmBody::Block(b) = &mut arm.body {
                    rewrite_loop_exits_block(b, label, checks, depth);
                }
            }
        }
        ExprKind::Guard { els, .. } => rewrite_loop_exits_block(els, label, checks, depth),
        ExprKind::Select(arms) => {
            for arm in arms {
                rewrite_loop_exits_block(&mut arm.body, label, checks, depth);
            }
        }
        _ => {}
    }
}

fn contains_old_call(e: &Expr) -> bool {
    let mut found = false;
    fn walk(e: &Expr, found: &mut bool) {
        if *found {
            return;
        }
        match &e.kind {
            ExprKind::Call(callee, args) => {
                if matches!(&callee.kind, ExprKind::Name(n) if n == "old") {
                    *found = true;
                    return;
                }
                walk(callee, found);
                for a in args {
                    walk(a, found);
                }
            }
            ExprKind::Unary(_, i)
            | ExprKind::Try(i)
            | ExprKind::Await(i)
            | ExprKind::Yield(i)
            | ExprKind::Field(i, _) => walk(i, found),
            ExprKind::Binary(_, a, b) | ExprKind::Index(a, b) => {
                walk(a, found);
                walk(b, found);
            }
            ExprKind::GenericCall(_, _, args)
            | ExprKind::ListLit(args)
            | ExprKind::TupleLit(args) => {
                for a in args {
                    walk(a, found);
                }
            }
            ExprKind::StructLit(_, fields) => {
                for (_, v, _) in fields {
                    walk(v, found);
                }
            }
            ExprKind::Lambda { body, .. } | ExprKind::AsyncLambda { body, .. } => walk(body, found),
            ExprKind::If(c, t, el) => {
                walk(c, found);
                walk_block(t, found);
                walk_block(el, found);
            }
            ExprKind::Match(scrut, arms) => {
                walk(scrut, found);
                for arm in arms {
                    if let Some(g) = &arm.guard {
                        walk(g, found);
                    }
                    match &arm.body {
                        ArmBody::Expr(e) => walk(e, found),
                        ArmBody::Block(b) => walk_block(b, found),
                    }
                }
            }
            ExprKind::Block(b) | ExprKind::Defer(b) => walk_block(b, found),
            ExprKind::Guard { cond, els } => {
                walk(cond, found);
                walk_block(els, found);
            }
            ExprKind::Select(arms) => {
                for arm in arms {
                    walk_block(&arm.body, found);
                }
            }
            _ => {}
        }
    }
    fn walk_stmt(stmt: &Stmt, found: &mut bool) {
        match stmt {
            Stmt::Let { value, .. } | Stmt::LetTuple { value, .. } => walk(value, found),
            Stmt::Assign { place, value, .. } => {
                walk(place, found);
                walk(value, found);
            }
            Stmt::Return(Some(e), _) | Stmt::Expr(e) => walk(e, found),
            Stmt::If {
                cond, then, els, ..
            } => {
                walk(cond, found);
                walk_block(then, found);
                if let Some(e) = els {
                    match &**e {
                        StmtOrBlock::Block(b) => walk_block(b, found),
                        StmtOrBlock::If(s) => walk_stmt(s, found),
                    }
                }
            }
            Stmt::While { cond, body, .. } => {
                walk(cond, found);
                walk_block(body, found);
            }
            Stmt::For { from, to, body, .. } => {
                walk(from, found);
                walk(to, found);
                walk_block(body, found);
            }
            Stmt::ForEach { iter, body, .. } => {
                walk(iter, found);
                walk_block(body, found);
            }
            _ => {}
        }
    }
    fn walk_block(b: &Block, found: &mut bool) {
        for stmt in &b.stmts {
            walk_stmt(stmt, found);
        }
        if let Some(tail) = &b.tail {
            walk(tail, found);
        }
    }
    walk(e, &mut found);
    found
}

/// Replace each `old(expr)` in an `ensures` clause with a snapshot
/// variable, collecting the snapshot expressions in evaluation
/// order. `old` inside a closure is rejected: the snapshot would
/// have to be taken when the closure runs, not on entry.
fn extract_old(e: &mut Expr, snapshots: &mut Vec<Expr>) -> PResult<()> {
    match &mut e.kind {
        ExprKind::Call(callee, args) if matches!(&callee.kind, ExprKind::Name(n) if n == "old") => {
            if args.len() != 1 {
                return Err(Diagnostic::new(
                    e.span,
                    "E002",
                    "`old(...)` takes exactly one expression: `ensures result > old(x)`",
                ));
            }
            let mut snapshot = args.remove(0);
            extract_old(&mut snapshot, snapshots)?;
            let name = format!("$old{}", snapshots.len());
            snapshots.push(snapshot);
            e.kind = ExprKind::Name(name);
            Ok(())
        }
        ExprKind::Lambda { body, .. } | ExprKind::AsyncLambda { body, .. } => {
            if contains_old_call(body) {
                return Err(Diagnostic::new(
                    e.span,
                    "E002",
                    "`old(...)` cannot appear inside a closure in `ensures`; snapshot the value outside the closure",
                ));
            }
            Ok(())
        }
        ExprKind::Unary(_, i)
        | ExprKind::Try(i)
        | ExprKind::Await(i)
        | ExprKind::Yield(i)
        | ExprKind::Field(i, _) => extract_old(i, snapshots),
        ExprKind::Binary(_, a, b) | ExprKind::Index(a, b) => {
            extract_old(a, snapshots)?;
            extract_old(b, snapshots)
        }
        ExprKind::Call(callee, args) => {
            extract_old(callee, snapshots)?;
            for a in args {
                extract_old(a, snapshots)?;
            }
            Ok(())
        }
        ExprKind::GenericCall(_, _, args) | ExprKind::ListLit(args) | ExprKind::TupleLit(args) => {
            for a in args {
                extract_old(a, snapshots)?;
            }
            Ok(())
        }
        ExprKind::StructLit(_, fields) => {
            for (_, v, _) in fields {
                extract_old(v, snapshots)?;
            }
            Ok(())
        }
        ExprKind::If(c, t, el) => {
            extract_old(c, snapshots)?;
            extract_old_block(t, snapshots)?;
            extract_old_block(el, snapshots)
        }
        ExprKind::Match(scrut, arms) => {
            extract_old(scrut, snapshots)?;
            for arm in arms {
                if let Some(g) = &mut arm.guard {
                    extract_old(g, snapshots)?;
                }
                match &mut arm.body {
                    ArmBody::Expr(e) => extract_old(e, snapshots)?,
                    ArmBody::Block(b) => extract_old_block(b, snapshots)?,
                }
            }
            Ok(())
        }
        ExprKind::Block(b) | ExprKind::Defer(b) => extract_old_block(b, snapshots),
        ExprKind::Guard { cond, els } => {
            extract_old(cond, snapshots)?;
            extract_old_block(els, snapshots)
        }
        ExprKind::Select(arms) => {
            for arm in arms {
                extract_old_block(&mut arm.body, snapshots)?;
            }
            Ok(())
        }
        _ => Ok(()),
    }
}

fn extract_old_block(b: &mut Block, snapshots: &mut Vec<Expr>) -> PResult<()> {
    for stmt in &mut b.stmts {
        match stmt {
            Stmt::Let { value, .. } | Stmt::LetTuple { value, .. } => {
                extract_old(value, snapshots)?
            }
            Stmt::Assign { place, value, .. } => {
                extract_old(place, snapshots)?;
                extract_old(value, snapshots)?;
            }
            Stmt::Return(Some(e), _) | Stmt::Expr(e) => extract_old(e, snapshots)?,
            Stmt::If {
                cond, then, els, ..
            } => {
                extract_old(cond, snapshots)?;
                extract_old_block(then, snapshots)?;
                if let Some(e) = els {
                    match &mut **e {
                        StmtOrBlock::Block(b) => extract_old_block(b, snapshots)?,
                        StmtOrBlock::If(s) => {
                            // else-if chain: recurse via a one-stmt block
                            let mut holder = Block {
                                stmts: vec![(**s).clone()],
                                tail: None,
                                span: e_span(s),
                            };
                            extract_old_block(&mut holder, snapshots)?;
                            **s = holder.stmts.remove(0);
                        }
                    }
                }
            }
            Stmt::While { cond, body, .. } => {
                extract_old(cond, snapshots)?;
                extract_old_block(body, snapshots)?;
            }
            Stmt::For { from, to, body, .. } => {
                extract_old(from, snapshots)?;
                extract_old(to, snapshots)?;
                extract_old_block(body, snapshots)?;
            }
            Stmt::ForEach { iter, body, .. } => {
                extract_old(iter, snapshots)?;
                extract_old_block(body, snapshots)?;
            }
            _ => {}
        }
    }
    if let Some(tail) = &mut b.tail {
        extract_old(tail, snapshots)?;
    }
    Ok(())
}

fn e_span(stmt: &Stmt) -> Span {
    match stmt {
        Stmt::If { span, .. } => *span,
        _ => Span::new(1, 1),
    }
}

/// Rewrite a `generator fn` body into list accumulation:
/// `yield e;` becomes `$yielded.push(e);`, `return;` becomes
/// `return $yielded;`, and falling off the end returns what was
/// yielded. `return e;`, a tail value, and `yield` inside a
/// `defer` are errors. Closures are not descended into: a `yield`
/// there reaches the checker and is E102.
fn generator_body(
    mut body: Block,
    elem: &TypeExpr,
    span: Span,
    yield_checks: &[Stmt],
) -> PResult<Block> {
    if body.tail.is_some() {
        return Err(Diagnostic::new(
            span,
            "E002",
            "a generator body cannot end with a value expression; use `yield expr;` to produce values and `return;` to finish early",
        ));
    }
    gen_transform_block(&mut body, false, false, yield_checks)?;
    let mut stmts = vec![Stmt::Let {
        name: "$yielded".to_string(),
        span,
        mutable: true,
        ty: Some(TypeExpr::List(Box::new(elem.clone()), span)),
        value: ex(ExprKind::ListLit(Vec::new()), span),
    }];
    stmts.extend(body.stmts);
    stmts.push(Stmt::Return(Some(name_ex("$yielded", span)), span));
    Ok(Block {
        stmts,
        tail: None,
        span: body.span,
    })
}

/// Body of a `lazy generator fn` producer (`$lazy$<name>`): the
/// written body with each `yield` turned into a blocking send on
/// the `$out` channel. The first statement registers a `defer`
/// closing `$out`, so the consumer observes exhaustion only after
/// the producer's own `defer`s have run (defers are LIFO and the
/// user's are registered later). `return;` finishes early; the
/// defer still closes the channel.
fn lazy_generator_body(mut body: Block, span: Span, yield_checks: &[Stmt]) -> PResult<Block> {
    if body.tail.is_some() {
        return Err(Diagnostic::new(
            span,
            "E002",
            "a generator body cannot end with a value expression; use `yield expr;` to produce values and `return;` to finish early",
        ));
    }
    gen_transform_block(&mut body, false, true, yield_checks)?;
    let mut stmts = vec![Stmt::Expr(ex(
        ExprKind::Defer(Block {
            stmts: vec![Stmt::Expr(method_ex(
                name_ex("$out", span),
                "close",
                Vec::new(),
                span,
            ))],
            tail: None,
            span,
        }),
        span,
    ))];
    stmts.extend(body.stmts);
    Ok(Block {
        stmts,
        tail: None,
        span: body.span,
    })
}

/// Wrapper body of a `lazy generator fn`: create the capacity-1
/// channel, spawn the producer thread, and hand both to the
/// synthetic `$generator_new` builtin, which packs them into the
/// `Generator<T>` box the consumer drives with `next()`.
fn lazy_generator_wrapper(
    owner: Option<&str>,
    producer_name: &str,
    params: &[(String, TypeExpr, Span)],
    elem: &TypeExpr,
    span: Span,
) -> Block {
    let has_receiver =
        owner.is_some() && params.first().map(|(n, _, _)| n.as_str()) == Some("self");
    let mut call_args: Vec<Expr> = params
        .iter()
        .skip(if has_receiver { 1 } else { 0 })
        .map(|(pname, _, pspan)| name_ex(pname, *pspan))
        .collect();
    call_args.push(name_ex("$ch", span));
    let producer_call = if has_receiver {
        method_ex(name_ex("self", span), producer_name, call_args, span)
    } else if let Some(owner) = owner {
        // Associated lazy generator (no receiver): call the
        // producer through the owner type.
        ex(
            ExprKind::Call(
                Box::new(ex(
                    ExprKind::Qualified(vec![owner.to_string(), producer_name.to_string()]),
                    span,
                )),
                call_args,
            ),
            span,
        )
    } else {
        call_ex(name_ex(producer_name, span), call_args, span)
    };
    Block {
        stmts: vec![
            Stmt::Let {
                name: "$ch".to_string(),
                span,
                mutable: false,
                ty: Some(TypeExpr::Generic(
                    "Channel".to_string(),
                    vec![elem.clone()],
                    span,
                )),
                value: call_ex(
                    name_ex("channel", span),
                    vec![ex(ExprKind::Int(1), span)],
                    span,
                ),
            },
            Stmt::Let {
                name: "$task".to_string(),
                span,
                mutable: false,
                ty: Some(TypeExpr::Generic(
                    "Task".to_string(),
                    vec![named_ty("Unit", span)],
                    span,
                )),
                value: call_ex(
                    name_ex("spawn", span),
                    vec![ex(
                        ExprKind::Lambda {
                            params: Vec::new(),
                            ret: Some(named_ty("Unit", span)),
                            body: Box::new(ex(
                                ExprKind::Block(Block {
                                    stmts: vec![Stmt::Expr(producer_call)],
                                    tail: None,
                                    span,
                                }),
                                span,
                            )),
                        },
                        span,
                    )],
                    span,
                ),
            },
            Stmt::Return(
                Some(call_ex(
                    name_ex("$generator_new", span),
                    vec![name_ex("$ch", span), name_ex("$task", span)],
                    span,
                )),
                span,
            ),
        ],
        tail: None,
        span,
    }
}

fn gen_transform_block(
    block: &mut Block,
    in_defer: bool,
    lazy: bool,
    yield_checks: &[Stmt],
) -> PResult<()> {
    for stmt in &mut block.stmts {
        gen_transform_stmt(stmt, in_defer, lazy, yield_checks)?;
    }
    // Statements after an unconditional `return` in the same block
    // are unreachable; dropping them keeps a `yield` after
    // `return;` from tripping move analysis on `$yielded`.
    if let Some(pos) = block
        .stmts
        .iter()
        .position(|stmt| matches!(stmt, Stmt::Return(_, _)))
    {
        block.stmts.truncate(pos + 1);
        block.tail = None;
    }
    if let Some(tail) = &mut block.tail {
        gen_transform_expr(tail, in_defer, lazy, yield_checks)?;
    }
    Ok(())
}

fn gen_transform_stmt(
    stmt: &mut Stmt,
    in_defer: bool,
    lazy: bool,
    yield_checks: &[Stmt],
) -> PResult<()> {
    match stmt {
        Stmt::Expr(e) if matches!(e.kind, ExprKind::Yield(_)) => {
            if in_defer {
                return Err(Diagnostic::new(
                    e.span,
                    "E002",
                    "`yield` is not allowed inside `defer`; the defer runs while the generator is already finishing",
                ));
            }
            let span = e.span;
            let value = match std::mem::replace(&mut e.kind, ExprKind::Bool(false)) {
                ExprKind::Yield(v) => *v,
                _ => unreachable!(),
            };
            let mut value = value;
            gen_transform_expr(&mut value, in_defer, lazy, yield_checks)?;
            if lazy {
                // `yield v;` in a lazy producer sends one value to
                // the consumer and blocks until it is taken. If
                // the consumer closed the generator the send fails
                // and the producer returns, running its `defer`s;
                // the rejected value is dropped with the match.
                // With contract `ensures` (closure batch 12) the
                // value is first bound to `result` and checked,
                // so a violating element never reaches the
                // consumer.
                let mut bind_value: Option<Expr> = None;
                let sent = if yield_checks.is_empty() {
                    value
                } else {
                    bind_value = Some(value);
                    name_ex("result", span)
                };
                let send_stmt = Stmt::Expr(ex(
                    ExprKind::Match(
                        Box::new(method_ex(name_ex("$out", span), "send", vec![sent], span)),
                        vec![
                            Arm {
                                pattern: Pattern::Variant(
                                    "Ok".to_string(),
                                    Pattern::bindings(vec!["$sent".to_string()]),
                                ),
                                guard: None,
                                body: ArmBody::Block(Block {
                                    stmts: Vec::new(),
                                    tail: None,
                                    span,
                                }),
                                span,
                            },
                            Arm {
                                pattern: Pattern::Variant(
                                    "Err".to_string(),
                                    Pattern::bindings(vec!["$rejected".to_string()]),
                                ),
                                guard: None,
                                body: ArmBody::Block(Block {
                                    stmts: vec![Stmt::Return(None, span)],
                                    tail: None,
                                    span,
                                }),
                                span,
                            },
                        ],
                    ),
                    span,
                ));
                if yield_checks.is_empty() {
                    *stmt = send_stmt;
                } else {
                    let mut stmts = vec![Stmt::Let {
                        name: "result".to_string(),
                        span,
                        mutable: false,
                        ty: None,
                        value: bind_value.expect("checked yield binds result"),
                    }];
                    stmts.extend(yield_checks.iter().cloned());
                    stmts.push(send_stmt);
                    *stmt = Stmt::Expr(ex(
                        ExprKind::Block(Block {
                            stmts,
                            tail: None,
                            span,
                        }),
                        span,
                    ));
                }
            } else if yield_checks.is_empty() {
                *stmt = Stmt::Expr(method_ex(
                    name_ex("$yielded", span),
                    "push",
                    vec![value],
                    span,
                ));
            } else {
                // Per-element contract `ensures` in an eager
                // body (class lazy generator method): bind
                // `result`, check, then push.
                let mut stmts = vec![Stmt::Let {
                    name: "result".to_string(),
                    span,
                    mutable: false,
                    ty: None,
                    value,
                }];
                stmts.extend(yield_checks.iter().cloned());
                stmts.push(Stmt::Expr(method_ex(
                    name_ex("$yielded", span),
                    "push",
                    vec![name_ex("result", span)],
                    span,
                )));
                *stmt = Stmt::Expr(ex(
                    ExprKind::Block(Block {
                        stmts,
                        tail: None,
                        span,
                    }),
                    span,
                ));
            }
            Ok(())
        }
        Stmt::Return(value, span) => {
            if in_defer {
                return Ok(()); // checker rejects return in defer
            }
            match value {
                Some(_) => Err(Diagnostic::new(
                    *span,
                    "E002",
                    "a generator cannot `return` a value; use `yield expr;` to produce values and `return;` to finish early",
                )),
                None => {
                    if !lazy {
                        *value = Some(name_ex("$yielded", *span));
                    }
                    Ok(())
                }
            }
        }
        Stmt::Let { value, .. } | Stmt::LetTuple { value, .. } => {
            gen_transform_expr(value, in_defer, lazy, yield_checks)
        }
        Stmt::Assign { place, value, .. } => {
            gen_transform_expr(place, in_defer, lazy, yield_checks)?;
            gen_transform_expr(value, in_defer, lazy, yield_checks)
        }
        Stmt::If {
            cond, then, els, ..
        } => {
            gen_transform_expr(cond, in_defer, lazy, yield_checks)?;
            gen_transform_block(then, in_defer, lazy, yield_checks)?;
            match els {
                Some(e) => match &mut **e {
                    StmtOrBlock::Block(b) => gen_transform_block(b, in_defer, lazy, yield_checks),
                    StmtOrBlock::If(s) => gen_transform_stmt(s, in_defer, lazy, yield_checks),
                },
                None => Ok(()),
            }
        }
        Stmt::While { cond, body, .. } => {
            gen_transform_expr(cond, in_defer, lazy, yield_checks)?;
            gen_transform_block(body, in_defer, lazy, yield_checks)
        }
        Stmt::For { from, to, body, .. } => {
            gen_transform_expr(from, in_defer, lazy, yield_checks)?;
            gen_transform_expr(to, in_defer, lazy, yield_checks)?;
            gen_transform_block(body, in_defer, lazy, yield_checks)
        }
        Stmt::ForEach { iter, body, .. } => {
            gen_transform_expr(iter, in_defer, lazy, yield_checks)?;
            gen_transform_block(body, in_defer, lazy, yield_checks)
        }
        Stmt::Expr(e) => gen_transform_expr(e, in_defer, lazy, yield_checks),
        Stmt::Break(_, _) | Stmt::Continue(_, _) => Ok(()),
        Stmt::GuardLet { value, els, .. } => {
            gen_transform_expr(value, in_defer, lazy, yield_checks)?;
            gen_transform_block(els, in_defer, lazy, yield_checks)
        }
        Stmt::IfLet {
            segs, then, els, ..
        } => {
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, scrut, _) => {
                        gen_transform_expr(scrut, in_defer, lazy, yield_checks)?
                    }
                    LetChainSeg::Cond(cond) => {
                        gen_transform_expr(cond, in_defer, lazy, yield_checks)?
                    }
                }
            }
            gen_transform_block(then, in_defer, lazy, yield_checks)?;
            match els {
                Some(e) => match &mut **e {
                    StmtOrBlock::Block(b) => gen_transform_block(b, in_defer, lazy, yield_checks),
                    StmtOrBlock::If(st) => gen_transform_stmt(st, in_defer, lazy, yield_checks),
                },
                None => Ok(()),
            }
        }
        Stmt::WhileLet { segs, body, .. } => {
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, scrut, _) => {
                        gen_transform_expr(scrut, in_defer, lazy, yield_checks)?
                    }
                    LetChainSeg::Cond(cond) => {
                        gen_transform_expr(cond, in_defer, lazy, yield_checks)?
                    }
                }
            }
            gen_transform_block(body, in_defer, lazy, yield_checks)
        }
        Stmt::LetPattern { value, els, .. } => {
            gen_transform_expr(value, in_defer, lazy, yield_checks)?;
            match els {
                Some(b) => gen_transform_block(b, in_defer, lazy, yield_checks),
                None => Ok(()),
            }
        }
        Stmt::LocalFn(decl) => gen_transform_block(&mut decl.body, in_defer, lazy, &[]),
    }
}

fn gen_transform_expr(
    e: &mut Expr,
    in_defer: bool,
    lazy: bool,
    yield_checks: &[Stmt],
) -> PResult<()> {
    match &mut e.kind {
        ExprKind::Yield(_) | ExprKind::YieldFrom(_) | ExprKind::DeferExpr(_) => {
            Err(Diagnostic::new(
                e.span,
                "E002",
                "`yield` is a statement, not a value; write `yield expr;`",
            ))
        }
        // Source-preserving-parse nodes never reach here (a
        // generator body is rewritten only in a normal parse).
        ExprKind::MacroCall(_, args) => {
            for arg in args {
                gen_transform_expr(arg, in_defer, lazy, yield_checks)?;
            }
            Ok(())
        }
        ExprKind::IfLet(segs, then, els) => {
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, scrut, _) => {
                        gen_transform_expr(scrut, in_defer, lazy, yield_checks)?
                    }
                    LetChainSeg::Cond(cond) => {
                        gen_transform_expr(cond, in_defer, lazy, yield_checks)?
                    }
                }
            }
            gen_transform_block(then, in_defer, lazy, yield_checks)?;
            gen_transform_block(els, in_defer, lazy, yield_checks)
        }
        ExprKind::Interp(segs) => {
            for seg in segs {
                if let InterpSeg::Expr(inner) = seg {
                    gen_transform_expr(inner, in_defer, lazy, yield_checks)?;
                }
            }
            Ok(())
        }
        ExprKind::NamedArg(_, inner) | ExprKind::Spread(inner) => {
            gen_transform_expr(inner, in_defer, lazy, yield_checks)
        }
        // A closure is a new function: `yield` inside it is left
        // for the checker to reject as misplaced.
        ExprKind::Lambda { .. } | ExprKind::AsyncLambda { .. } => Ok(()),
        ExprKind::Defer(block) => gen_transform_block(block, true, lazy, yield_checks),
        ExprKind::Select(arms) => {
            for arm in arms {
                match &mut arm.kind {
                    SelectArmKind::Recv { channel, .. } => {
                        gen_transform_expr(channel, in_defer, lazy, yield_checks)?
                    }
                    SelectArmKind::Send { channel, value, .. } => {
                        gen_transform_expr(channel, in_defer, lazy, yield_checks)?;
                        gen_transform_expr(value, in_defer, lazy, yield_checks)?;
                    }
                    SelectArmKind::Timeout(ms) => {
                        gen_transform_expr(ms, in_defer, lazy, yield_checks)?
                    }
                    SelectArmKind::Default => {}
                }
                gen_transform_block(&mut arm.body, in_defer, lazy, yield_checks)?;
            }
            Ok(())
        }
        ExprKind::Guard { cond, els } => {
            gen_transform_expr(cond, in_defer, lazy, yield_checks)?;
            gen_transform_block(els, in_defer, lazy, yield_checks)
        }
        ExprKind::If(cond, then, els) => {
            gen_transform_expr(cond, in_defer, lazy, yield_checks)?;
            gen_transform_block(then, in_defer, lazy, yield_checks)?;
            gen_transform_block(els, in_defer, lazy, yield_checks)
        }
        ExprKind::Match(scrut, arms) => {
            gen_transform_expr(scrut, in_defer, lazy, yield_checks)?;
            for arm in arms {
                if let Some(g) = &mut arm.guard {
                    gen_transform_expr(g, in_defer, lazy, yield_checks)?;
                }
                match &mut arm.body {
                    ArmBody::Expr(e) => gen_transform_expr(e, in_defer, lazy, yield_checks)?,
                    ArmBody::Block(b) => gen_transform_block(b, in_defer, lazy, yield_checks)?,
                }
            }
            Ok(())
        }
        ExprKind::Block(block) => gen_transform_block(block, in_defer, lazy, yield_checks),
        ExprKind::Unary(_, inner)
        | ExprKind::Try(inner)
        | ExprKind::Await(inner)
        | ExprKind::Field(inner, _) => gen_transform_expr(inner, in_defer, lazy, yield_checks),
        ExprKind::Binary(_, a, b) | ExprKind::Index(a, b) => {
            gen_transform_expr(a, in_defer, lazy, yield_checks)?;
            gen_transform_expr(b, in_defer, lazy, yield_checks)
        }
        ExprKind::Call(callee, args) => {
            gen_transform_expr(callee, in_defer, lazy, yield_checks)?;
            for a in args {
                gen_transform_expr(a, in_defer, lazy, yield_checks)?;
            }
            Ok(())
        }
        ExprKind::GenericCall(_, _, args) | ExprKind::ListLit(args) | ExprKind::TupleLit(args) => {
            for a in args {
                gen_transform_expr(a, in_defer, lazy, yield_checks)?;
            }
            Ok(())
        }
        ExprKind::StructLit(_, fields) => {
            for (_, v, _) in fields {
                gen_transform_expr(v, in_defer, lazy, yield_checks)?;
            }
            Ok(())
        }
        ExprKind::Int(_)
        | ExprKind::Float(_)
        | ExprKind::Num(_)
        | ExprKind::Str(_)
        | ExprKind::Bool(_)
        | ExprKind::Name(_)
        | ExprKind::Qualified(_) => Ok(()),
        ExprKind::SafeNav(inner, _, args) => {
            gen_transform_expr(inner, in_defer, lazy, yield_checks)?;
            if let Some(args) = args {
                for a in args {
                    gen_transform_expr(a, in_defer, lazy, yield_checks)?;
                }
            }
            Ok(())
        }
        ExprKind::Coalesce(a, b) | ExprKind::Pipeline(a, b) => {
            gen_transform_expr(a, in_defer, lazy, yield_checks)?;
            gen_transform_expr(b, in_defer, lazy, yield_checks)
        }
        ExprKind::When(scrut, arms) => {
            gen_transform_expr(scrut, in_defer, lazy, yield_checks)?;
            for arm in arms {
                if let Some(g) = &mut arm.guard {
                    gen_transform_expr(g, in_defer, lazy, yield_checks)?;
                }
                match &mut arm.body {
                    ArmBody::Expr(e) => gen_transform_expr(e, in_defer, lazy, yield_checks)?,
                    ArmBody::Block(b) => gen_transform_block(b, in_defer, lazy, yield_checks)?,
                }
            }
            Ok(())
        }
        ExprKind::SpreadList(items) => {
            for i in items {
                gen_transform_expr(i, in_defer, lazy, yield_checks)?;
            }
            Ok(())
        }
    }
}

// ---- metaprogramming expansion (chapter 14) ----
//
// Annotations, `@derive`, macros, compile-time reflection and
// named/default arguments are expanded here, in the parser, into
// ordinary items and expressions, before the checker runs. The
// checker only enforces `@deprecated` / `@must_use` /
// `@allow(deprecated)`, recorded as synthetic `$meta$…` constants
// (see ast::Annotation). Everything else has already become plain
// code by the time checking, YIR lowering and codegen see it, so
// those stages need no metaprogramming knowledge.
//
// Consequences, documented in docs/GRAMMAR.ebnf: macros,
// reflection and named/default resolution see only declarations in
// the same file; `yevc fmt`/`doc` print the expanded form of a file
// that uses these features.

fn unknown_annotation(ann: &Annotation, name: &str) -> Diagnostic {
    Diagnostic::new(
        ann.span,
        "E205",
        format!(
            "unknown annotation `@{name}`; known annotations are @deprecated, @must_use, @allow(deprecated) and @derive(...)"
        ),
    )
}

fn reject_annotations(anns: &[Annotation], target: &str) -> PResult<()> {
    if let Some(ann) = anns.first() {
        return Err(Diagnostic::new(
            ann.span,
            "E205",
            format!("annotations are not supported on {target}"),
        ));
    }
    Ok(())
}

fn deprecated_message(ann: &Annotation) -> PResult<String> {
    match ann.args.as_slice() {
        [] => Ok(String::new()),
        [AnnArg::Str(msg, _)] => Ok(msg.clone()),
        _ => Err(Diagnostic::new(
            ann.span,
            "E205",
            "`@deprecated` takes no argument or one string message: `@deprecated(\"use X instead\")`",
        )),
    }
}

/// Synthetic constant recording annotation enforcement data for the
/// checker: `$meta$<kind>$<key>` with a String payload.
fn meta_const(kind: &str, key: &str, msg: &str, span: Span) -> Item {
    Item::Const(ConstDecl {
        annotations: Vec::new(),
        name: format!("{META_PREFIX}{kind}${key}"),
        span,
        ty: TypeExpr::Named("String".to_string(), span),
        value: Expr {
            kind: ExprKind::Str(msg.to_string()),
            span,
        },
    })
}

/// `@deprecated` on a type declaration (struct/enum/class/
/// record/union/trait/type alias, closure16-e): meta key
/// `<Name>$type`, enforced by the checker on type references,
/// struct literals and variant construction. `@allow(deprecated)`
/// on the using function exempts it, as for functions.
fn deprecated_type_items(anns: &[Annotation], name: &str) -> PResult<Vec<Item>> {
    let mut items = Vec::new();
    for ann in anns {
        if ann.name == "deprecated" {
            let msg = deprecated_message(ann)?;
            items.push(meta_const(
                "deprecated",
                &format!("{name}$type"),
                &msg,
                ann.span,
            ));
        }
    }
    Ok(items)
}

/// Validate annotations on a function/method and turn them into
/// `$meta$…` constants. `key` is the checker key: the function name
/// for a free function, `Type$method` for a method.
fn fn_annotation_items(anns: &[Annotation], key: &str, display: &str) -> PResult<Vec<Item>> {
    let mut items = Vec::new();
    for ann in anns {
        match ann.name.as_str() {
            "deprecated" => {
                let msg = deprecated_message(ann)?;
                items.push(meta_const("deprecated", key, &msg, ann.span));
            }
            "must_use" => {
                if !ann.args.is_empty() {
                    return Err(Diagnostic::new(
                        ann.span,
                        "E205",
                        "`@must_use` takes no arguments",
                    ));
                }
                items.push(meta_const("must_use", key, "", ann.span));
            }
            "allow" => match ann.args.as_slice() {
                [AnnArg::Ident(what, _)] if what == "deprecated" => {
                    items.push(meta_const("allow_deprecated", key, "", ann.span));
                }
                _ => {
                    return Err(Diagnostic::new(
                        ann.span,
                        "E205",
                        "only `@allow(deprecated)` is supported",
                    ))
                }
            },
            "derive" => {
                return Err(Diagnostic::new(
                    ann.span,
                    "E205",
                    format!("`@derive` cannot annotate function `{display}`; derive applies to a struct, enum or class"),
                ))
            }
            other => return Err(unknown_annotation(ann, other)),
        }
    }
    Ok(items)
}

// ---- derive ----

fn derive_names(anns: &[Annotation], target: &str) -> PResult<Vec<String>> {
    let mut names = Vec::new();
    for ann in anns {
        match ann.name.as_str() {
            "derive" => {
                if ann.args.is_empty() {
                    return Err(Diagnostic::new(
                        ann.span,
                        "E205",
                        "`@derive` needs at least one of Debug, Eq, Clone, Default, Ord, Hash, Serialize, Deserialize",
                    ));
                }
                for arg in &ann.args {
                    match arg {
                        AnnArg::Ident(what, aspan)
                            if ["Debug", "Eq", "Clone", "Default", "Ord", "Hash", "Serialize", "Deserialize"].contains(&what.as_str()) =>
                        {
                            if names.contains(what) {
                                return Err(Diagnostic::new(
                                    *aspan,
                                    "E205",
                                    format!("duplicate `@derive({what})`"),
                                ));
                            }
                            names.push(what.clone());
                        }
                        AnnArg::Ident(what, aspan) => {
                            return Err(Diagnostic::new(
                                *aspan,
                                "E205",
                                format!(
                                    "unknown derive `{what}`; supported derives are Debug, Eq, Clone, Default, Ord, Hash, Serialize, Deserialize"
                                ),
                            ))
                        }
                        AnnArg::Str(_, aspan) => {
                            return Err(Diagnostic::new(
                                *aspan,
                                "E205",
                                "`@derive` arguments are identifiers, as in `@derive(Debug, Eq)`",
                            ))
                        }
                    }
                }
            }
            // Closure16-e: `@deprecated` applies to a type
            // declaration too; the meta constant is emitted by
            // `deprecated_type_items`, here it is only
            // validated (derive expansion re-reads the list).
            "deprecated" => {
                deprecated_message(ann)?;
            }
            "must_use" | "allow" => {
                return Err(Diagnostic::new(
                    ann.span,
                    "E205",
                    format!(
                        "`@{}` cannot annotate {target}; only `@derive(...)` and `@deprecated(...)` apply here",
                        ann.name
                    ),
                ))
            }
            other => return Err(unknown_annotation(ann, other)),
        }
    }
    Ok(names)
}

fn ex(kind: ExprKind, span: Span) -> Expr {
    Expr { kind, span }
}
fn name_ex(name: &str, span: Span) -> Expr {
    ex(ExprKind::Name(name.to_string()), span)
}
fn str_ex(s: &str, span: Span) -> Expr {
    ex(ExprKind::Str(s.to_string()), span)
}
fn field_ex(base: Expr, field: &str, span: Span) -> Expr {
    ex(ExprKind::Field(Box::new(base), field.to_string()), span)
}
fn call_ex(callee: Expr, args: Vec<Expr>, span: Span) -> Expr {
    ex(ExprKind::Call(Box::new(callee), args), span)
}
fn method_ex(base: Expr, method: &str, args: Vec<Expr>, span: Span) -> Expr {
    call_ex(field_ex(base, method, span), args, span)
}
/// `match scrut { Some($v) => some, None => none }` where
/// the `some` expression may read `$coalesce`/`$safe`
/// (the bound value; the caller names it consistently).
fn option_match_expr(scrut: Expr, some: Expr, none: Expr, span: Span) -> Expr {
    // Binding name is whichever `$`-name the some-branch
    // uses; coalesce binds `$coalesce`, safe-nav `$safe`.
    let bind = if expr_mentions_name(&some, "$safe") {
        "$safe"
    } else {
        "$coalesce"
    };
    ex(
        ExprKind::Match(
            Box::new(scrut),
            vec![
                Arm {
                    pattern: Pattern::Variant(
                        "Some".to_string(),
                        Pattern::bindings(vec![bind.to_string()]),
                    ),
                    guard: None,
                    body: ArmBody::Expr(some),
                    span,
                },
                Arm {
                    pattern: Pattern::Variant("None".to_string(), Vec::new()),
                    guard: None,
                    body: ArmBody::Expr(none),
                    span,
                },
            ],
        ),
        span,
    )
}

fn expr_mentions_name(e: &Expr, name: &str) -> bool {
    match &e.kind {
        ExprKind::Name(n) => n == name,
        ExprKind::Field(base, _) => expr_mentions_name(base, name),
        ExprKind::Call(callee, args) => {
            expr_mentions_name(callee, name) || args.iter().any(|a| expr_mentions_name(a, name))
        }
        _ => false,
    }
}

/// `[a, ...list, b]`: fold segments with the compiler's
/// `$spread_concat` (checker/YIR), preserving order and
/// ownership of non-Copy elements.
fn spread_list_expr(segments: Vec<(bool, Expr)>, span: Span) -> Expr {
    let mut acc: Option<Expr> = None;
    let mut pending: Vec<Expr> = Vec::new();
    let flush = |acc: &mut Option<Expr>, pending: &mut Vec<Expr>| {
        if pending.is_empty() {
            return;
        }
        let lit = ex(ExprKind::ListLit(std::mem::take(pending)), span);
        *acc = Some(match acc.take() {
            None => lit,
            Some(prev) => ex(
                ExprKind::GenericCall("$spread_concat".to_string(), Vec::new(), vec![prev, lit]),
                span,
            ),
        });
    };
    for (spread, value) in segments {
        if spread {
            flush(&mut acc, &mut pending);
            acc = Some(match acc.take() {
                None => value,
                Some(prev) => ex(
                    ExprKind::GenericCall(
                        "$spread_concat".to_string(),
                        Vec::new(),
                        vec![prev, value],
                    ),
                    span,
                ),
            });
        } else {
            pending.push(value);
        }
    }
    flush(&mut acc, &mut pending);
    acc.unwrap_or_else(|| ex(ExprKind::ListLit(Vec::new()), span))
}

fn concat_ex(parts: Vec<Expr>, span: Span) -> Expr {
    let mut iter = parts.into_iter();
    let first = iter.next().unwrap_or_else(|| str_ex("", span));
    iter.fold(first, |acc, part| {
        ex(
            ExprKind::Binary(BinOp::Add, Box::new(acc), Box::new(part)),
            span,
        )
    })
}
fn named_ty(name: &str, span: Span) -> TypeExpr {
    TypeExpr::Named(name.to_string(), span)
}

/// `Name` or `Name<P1, P2, ...>` for a (possibly generic) actor's
/// generated state/message/handle types.
fn applied_ty(name: &str, params: &[String], span: Span) -> TypeExpr {
    if params.is_empty() {
        named_ty(name, span)
    } else {
        TypeExpr::Generic(
            name.to_string(),
            params.iter().map(|p| named_ty(p, span)).collect(),
            span,
        )
    }
}
fn self_ref_ty(span: Span) -> TypeExpr {
    TypeExpr::Ref(false, Box::new(named_ty("Self", span)), span)
}

fn ty_display(ty: &TypeExpr) -> String {
    match ty {
        TypeExpr::Named(n, _) => n.clone(),
        TypeExpr::Option(t, _) => format!("Option<{}>", ty_display(t)),
        TypeExpr::Result(a, b, _) => format!("Result<{}, {}>", ty_display(a), ty_display(b)),
        TypeExpr::List(t, _) => format!("List<{}>", ty_display(t)),
        TypeExpr::Tuple(ts, _) => format!(
            "({})",
            ts.iter().map(ty_display).collect::<Vec<_>>().join(", ")
        ),
        TypeExpr::Generic(n, ts, _) => format!(
            "{n}<{}>",
            ts.iter().map(ty_display).collect::<Vec<_>>().join(", ")
        ),
        TypeExpr::Fn(_, _, _) => "fn".to_string(),
        TypeExpr::Ref(m, t, _) => format!("&{}{}", if *m { "mut " } else { "" }, ty_display(t)),
    }
}

/// Source text of an out-of-range integer magnitude for a
/// diagnostic (closure61-a): the default `Int` suffix is
/// internal, so a literal the user wrote without a suffix
/// must not gain an `i64` in the message.
fn int_mag_text(n: i128, sfx: NumSuffix) -> String {
    if sfx == NumSuffix::I64 {
        format!("{n}")
    } else {
        format!("{n}{}", sfx.text())
    }
}

fn derive_unsupported(span: Span, derive: &str, what: &str, ty: &TypeExpr) -> Diagnostic {
    Diagnostic::new(
        span,
        "E205",
        format!(
            "`@derive({derive})` does not support {what} of type {}; write the method manually in an `impl` block",
            ty_display(ty)
        ),
    )
}

/// Closure57-a: `Array<T, N>` rides as Generic("Array", [T,
/// $constN]); derive treats it like a fixed-length list.
fn array_parts(ty: &TypeExpr) -> Option<(&TypeExpr, usize)> {
    match ty {
        TypeExpr::Generic(name, args, _) if name == "Array" && args.len() == 2 => match &args[1] {
            TypeExpr::Named(n, _) => n
                .strip_prefix("$const")
                .and_then(|d| d.parse::<usize>().ok())
                .map(|count| (&args[0], count)),
            _ => None,
        },
        _ => None,
    }
}

fn is_dyn(ty: &TypeExpr) -> bool {
    matches!(ty, TypeExpr::Generic(name, _, _) if name == "$dyn")
}

/// Expression rendering `value` (of type `ty`) for `@derive(Debug)`.
/// `value` must be a pure place expression: it may be duplicated.
fn debug_value(value: Expr, ty: &TypeExpr, span: Span, what: &str, depth: usize) -> PResult<Expr> {
    if is_dyn(ty) {
        return Err(derive_unsupported(span, "Debug", what, ty));
    }
    if let Some((inner, _)) = array_parts(ty) {
        let list_ty = TypeExpr::List(Box::new(inner.clone()), span);
        return debug_value(value, &list_ty, span, what, depth);
    }
    let i_name = format!("$i{depth}");
    let out_name = format!("$out{depth}");
    let v_name = format!("$v{depth}");
    match ty {
        // Closure61-a: String/Char render quoted and escaped
        // in a debug form (as `debug_render` renders them),
        // not raw -- a value containing a quote, comma or
        // newline used to break the derived rendering, and
        // an empty string was indistinguishable from a
        // missing field.
        TypeExpr::Named(n, _) if ["Char", "String"].contains(&n.as_str()) => {
            Ok(call_ex(name_ex("debug_render", span), vec![value], span))
        }
        TypeExpr::Named(n, _)
            if [
                "Int", "Int8", "Int16", "Int32", "Int64", "Byte", "UInt8", "UInt16", "UInt32",
                "UInt64", "Int128", "UInt128", "Float", "Float16", "Float32", "Float64", "Bool",
            ]
            .contains(&n.as_str()) =>
        {
            Ok(call_ex(name_ex("to_string", span), vec![value], span))
        }
        TypeExpr::Named(_, _) => Ok(method_ex(value, "debug", Vec::new(), span)),
        TypeExpr::Option(inner, _) => {
            let inner_debug = debug_value(name_ex(&v_name, span), inner, span, what, depth + 1)?;
            let some = concat_ex(
                vec![str_ex("Some(", span), inner_debug, str_ex(")", span)],
                span,
            );
            Ok(ex(
                ExprKind::Match(
                    Box::new(value),
                    vec![
                        Arm {
                            pattern: Pattern::Variant(
                                "Some".to_string(),
                                Pattern::bindings(vec![v_name.clone()]),
                            ),
                            guard: None,
                            body: ArmBody::Expr(some),
                            span,
                        },
                        Arm {
                            pattern: Pattern::Variant("None".to_string(), Vec::new()),
                            guard: None,
                            body: ArmBody::Expr(str_ex("None", span)),
                            span,
                        },
                    ],
                ),
                span,
            ))
        }
        TypeExpr::Generic(_, _, _) => Ok(method_ex(value, "debug", Vec::new(), span)),
        TypeExpr::List(inner, _) => {
            // { var $out: String = "["; var $i: Int = 0;
            //   while $i < value.len() {
            //     if $i > 0 { $out += ", "; }
            //     $out += debug(value[$i]); $i += 1; }
            //   $out + "]" }
            let elem = debug_value(
                ex(
                    ExprKind::Index(Box::new(value.clone()), Box::new(name_ex(&i_name, span))),
                    span,
                ),
                inner,
                span,
                what,
                depth + 1,
            )?;
            let body = Block {
                stmts: vec![
                    Stmt::Let {
                        name: out_name.clone(),
                        span,
                        mutable: true,
                        ty: Some(named_ty("String", span)),
                        value: str_ex("[", span),
                    },
                    Stmt::Let {
                        name: i_name.clone(),
                        span,
                        mutable: true,
                        ty: Some(named_ty("Int", span)),
                        value: ex(ExprKind::Int(0), span),
                    },
                    Stmt::While {
                        is_loop: false,
                        invariants: Vec::new(),
                        variant: None,
                        label: None,
                        cond: ex(
                            ExprKind::Binary(
                                BinOp::Lt,
                                Box::new(name_ex(&i_name, span)),
                                Box::new(method_ex(value, "len", Vec::new(), span)),
                            ),
                            span,
                        ),
                        body: Block {
                            stmts: vec![
                                Stmt::If {
                                    cond: ex(
                                        ExprKind::Binary(
                                            BinOp::Gt,
                                            Box::new(name_ex(&i_name, span)),
                                            Box::new(ex(ExprKind::Int(0), span)),
                                        ),
                                        span,
                                    ),
                                    then: Block {
                                        stmts: vec![Stmt::Assign {
                                            place: name_ex(&out_name, span),
                                            value: str_ex(", ", span),
                                            span,
                                            compound: Some(BinOp::Add),
                                        }],
                                        tail: None,
                                        span,
                                    },
                                    els: None,
                                    span,
                                },
                                Stmt::Assign {
                                    place: name_ex(&out_name, span),
                                    value: elem,
                                    span,
                                    compound: Some(BinOp::Add),
                                },
                                Stmt::Assign {
                                    place: name_ex(&i_name, span),
                                    value: ex(ExprKind::Int(1), span),
                                    span,
                                    compound: Some(BinOp::Add),
                                },
                            ],
                            tail: None,
                            span,
                        },
                        span,
                    },
                ],
                tail: Some(Box::new(concat_ex(
                    vec![name_ex(&out_name, span), str_ex("]", span)],
                    span,
                ))),
                span,
            };
            Ok(ex(ExprKind::Block(body), span))
        }
        TypeExpr::Tuple(elems, _) => {
            let mut parts = vec![str_ex("(", span)];
            for (i, elem_ty) in elems.iter().enumerate() {
                if i > 0 {
                    parts.push(str_ex(", ", span));
                }
                parts.push(debug_value(
                    field_ex(value.clone(), &i.to_string(), span),
                    elem_ty,
                    span,
                    what,
                    depth + 1,
                )?);
            }
            parts.push(str_ex(")", span));
            Ok(concat_ex(parts, span))
        }
        TypeExpr::Result(ok, err, _) => {
            let ok_debug = debug_value(name_ex(&v_name, span), ok, span, what, depth + 1)?;
            let err_debug = debug_value(name_ex(&v_name, span), err, span, what, depth + 1)?;
            let arm = |variant: &str, rendered: Expr| Arm {
                pattern: Pattern::Variant(
                    variant.to_string(),
                    Pattern::bindings(vec![v_name.clone()]),
                ),
                guard: None,
                body: ArmBody::Expr(concat_ex(
                    vec![
                        str_ex(&format!("{variant}("), span),
                        rendered,
                        str_ex(")", span),
                    ],
                    span,
                )),
                span,
            };
            Ok(ex(
                ExprKind::Match(
                    Box::new(value),
                    vec![arm("Ok", ok_debug), arm("Err", err_debug)],
                ),
                span,
            ))
        }
        _ => Err(derive_unsupported(span, "Debug", what, ty)),
    }
}

/// Expression comparing `a` and `b` (both of type `ty`) for
/// `@derive(Eq)`. Both must be pure place expressions.
fn eq_value(
    a: Expr,
    b: Expr,
    ty: &TypeExpr,
    span: Span,
    what: &str,
    depth: usize,
) -> PResult<Expr> {
    if is_dyn(ty) {
        return Err(derive_unsupported(span, "Eq", what, ty));
    }
    if let Some((inner, _)) = array_parts(ty) {
        let list_ty = TypeExpr::List(Box::new(inner.clone()), span);
        return eq_value(a, b, &list_ty, span, what, depth);
    }
    let i_name = format!("$i{depth}");
    let ok_name = format!("$ok{depth}");
    let a_name = format!("$a{depth}");
    let b_name = format!("$b{depth}");
    match ty {
        TypeExpr::Named(n, _)
            if [
                "Int", "Int8", "Int16", "Int32", "Int64", "Byte", "UInt8", "UInt16", "UInt32",
                "UInt64", "Int128", "UInt128", "Float", "Float16", "Float32", "Float64", "Bool",
                "Char", "String",
            ]
            .contains(&n.as_str()) =>
        {
            Ok(ex(
                ExprKind::Binary(BinOp::Eq, Box::new(a), Box::new(b)),
                span,
            ))
        }
        TypeExpr::Named(_, _) => Ok(method_ex(
            a,
            "eq",
            vec![ex(ExprKind::Unary(UnOp::Ref, Box::new(b)), span)],
            span,
        )),
        TypeExpr::Option(inner, _) => {
            let inner_eq = eq_value(
                name_ex(&a_name, span),
                name_ex(&b_name, span),
                inner,
                span,
                what,
                depth + 1,
            )?;
            // match a { Some(x) => match b { Some(y) => x == y, _ => false },
            //           None => match b { None => true, _ => false } }
            // `b` is a pure place expression, so evaluating it in
            // both arms is safe.
            let b_again = b.clone();
            let some_arm = ex(
                ExprKind::Match(
                    Box::new(b),
                    vec![
                        Arm {
                            pattern: Pattern::Variant(
                                "Some".to_string(),
                                Pattern::bindings(vec![b_name.clone()]),
                            ),
                            guard: None,
                            body: ArmBody::Expr(inner_eq),
                            span,
                        },
                        Arm {
                            pattern: Pattern::Wildcard,
                            guard: None,
                            body: ArmBody::Expr(ex(ExprKind::Bool(false), span)),
                            span,
                        },
                    ],
                ),
                span,
            );
            let none_arm = ex(
                ExprKind::Match(
                    Box::new(b_again),
                    vec![
                        Arm {
                            pattern: Pattern::Variant("None".to_string(), Vec::new()),
                            guard: None,
                            body: ArmBody::Expr(ex(ExprKind::Bool(true), span)),
                            span,
                        },
                        Arm {
                            pattern: Pattern::Wildcard,
                            guard: None,
                            body: ArmBody::Expr(ex(ExprKind::Bool(false), span)),
                            span,
                        },
                    ],
                ),
                span,
            );
            Ok(ex(
                ExprKind::Match(
                    Box::new(a),
                    vec![
                        Arm {
                            pattern: Pattern::Variant(
                                "Some".to_string(),
                                Pattern::bindings(vec![a_name.clone()]),
                            ),
                            guard: None,
                            body: ArmBody::Expr(some_arm),
                            span,
                        },
                        Arm {
                            pattern: Pattern::Variant("None".to_string(), Vec::new()),
                            guard: None,
                            body: ArmBody::Expr(none_arm),
                            span,
                        },
                    ],
                ),
                span,
            ))
        }
        TypeExpr::Generic(_, _, _) => Ok(method_ex(
            a,
            "eq",
            vec![ex(ExprKind::Unary(UnOp::Ref, Box::new(b)), span)],
            span,
        )),
        TypeExpr::List(inner, _) => {
            // { var $ok: Bool = a.len() == b.len(); var $i: Int = 0;
            //   while $ok && $i < a.len() { $ok = eq(a[$i], b[$i]); $i += 1; }
            //   $ok }
            let elem = eq_value(
                ex(
                    ExprKind::Index(Box::new(a.clone()), Box::new(name_ex(&i_name, span))),
                    span,
                ),
                ex(
                    ExprKind::Index(Box::new(b.clone()), Box::new(name_ex(&i_name, span))),
                    span,
                ),
                inner,
                span,
                what,
                depth + 1,
            )?;
            let body = Block {
                stmts: vec![
                    Stmt::Let {
                        name: ok_name.clone(),
                        span,
                        mutable: true,
                        ty: Some(named_ty("Bool", span)),
                        value: ex(
                            ExprKind::Binary(
                                BinOp::Eq,
                                Box::new(method_ex(a.clone(), "len", Vec::new(), span)),
                                Box::new(method_ex(b, "len", Vec::new(), span)),
                            ),
                            span,
                        ),
                    },
                    Stmt::Let {
                        name: i_name.clone(),
                        span,
                        mutable: true,
                        ty: Some(named_ty("Int", span)),
                        value: ex(ExprKind::Int(0), span),
                    },
                    Stmt::While {
                        is_loop: false,
                        invariants: Vec::new(),
                        variant: None,
                        label: None,
                        cond: ex(
                            ExprKind::Binary(
                                BinOp::And,
                                Box::new(name_ex(&ok_name, span)),
                                Box::new(ex(
                                    ExprKind::Binary(
                                        BinOp::Lt,
                                        Box::new(name_ex(&i_name, span)),
                                        Box::new(method_ex(a, "len", Vec::new(), span)),
                                    ),
                                    span,
                                )),
                            ),
                            span,
                        ),
                        body: Block {
                            stmts: vec![
                                Stmt::Assign {
                                    place: name_ex(&ok_name, span),
                                    value: elem,
                                    span,
                                    compound: None,
                                },
                                Stmt::Assign {
                                    place: name_ex(&i_name, span),
                                    value: ex(ExprKind::Int(1), span),
                                    span,
                                    compound: Some(BinOp::Add),
                                },
                            ],
                            tail: None,
                            span,
                        },
                        span,
                    },
                ],
                tail: Some(Box::new(name_ex(&ok_name, span))),
                span,
            };
            Ok(ex(ExprKind::Block(body), span))
        }
        TypeExpr::Tuple(elems, _) => {
            let mut body = ex(ExprKind::Bool(true), span);
            for (i, elem_ty) in elems.iter().enumerate() {
                let cmp = eq_value(
                    field_ex(a.clone(), &i.to_string(), span),
                    field_ex(b.clone(), &i.to_string(), span),
                    elem_ty,
                    span,
                    what,
                    depth + 1,
                )?;
                body = ex(
                    ExprKind::Binary(BinOp::And, Box::new(body), Box::new(cmp)),
                    span,
                );
            }
            Ok(body)
        }
        TypeExpr::Result(ok, err, _) => {
            let ok_eq = eq_value(
                name_ex(&a_name, span),
                name_ex(&b_name, span),
                ok,
                span,
                what,
                depth + 1,
            )?;
            let err_eq = eq_value(
                name_ex(&a_name, span),
                name_ex(&b_name, span),
                err,
                span,
                what,
                depth + 1,
            )?;
            let b_again = b.clone();
            let arm = |variant: &str, other: Expr, rendered: Expr| Arm {
                pattern: Pattern::Variant(
                    variant.to_string(),
                    Pattern::bindings(vec![a_name.clone()]),
                ),
                guard: None,
                body: ArmBody::Expr(ex(
                    ExprKind::Match(
                        Box::new(other),
                        vec![
                            Arm {
                                pattern: Pattern::Variant(
                                    variant.to_string(),
                                    Pattern::bindings(vec![b_name.clone()]),
                                ),
                                guard: None,
                                body: ArmBody::Expr(rendered),
                                span,
                            },
                            Arm {
                                pattern: Pattern::Wildcard,
                                guard: None,
                                body: ArmBody::Expr(ex(ExprKind::Bool(false), span)),
                                span,
                            },
                        ],
                    ),
                    span,
                )),
                span,
            };
            Ok(ex(
                ExprKind::Match(
                    Box::new(a),
                    vec![arm("Ok", b, ok_eq), arm("Err", b_again, err_eq)],
                ),
                span,
            ))
        }
        _ => Err(derive_unsupported(span, "Eq", what, ty)),
    }
}

// ---- derive(Ord) / derive(Hash) (closure68-a) ----
// `@derive(Ord)` generates `cmp(self: &Self, other: &Self)
// -> Int` (-1/0/1, lexicographic in declaration order;
// enum variants order by declaration, Option None < Some,
// Result Ok < Err, lists lexicographic then by length,
// Float total order with NaN greatest and -0.0 == +0.0,
// Bool false < true). `@derive(Hash)` generates
// `hash(self: &Self) -> Int`, a bounded modular mix
// (modulus 1000000007, seed 17, factor 31, the same mix
// std/collections Hashable uses) folded over the fields /
// variant index + payload, so equal values (by the Eq
// derive) hash equally; the value is not stable across
// versions and must not be persisted or used for security.
// The method names are `cmp`/`hash`, not the
// std/collections trait names `compare`/`hash_value`
// (Comparable returns its Ordering enum, which core code
// cannot name); a user who imports std/collections can
// bridge in one line per trait. Lazy cache fields are
// derived state, not data, and are skipped (as Serialize
// skips them), so cmp/hash never depend on cache state.

pub(crate) fn ord_int(v: i64, span: Span) -> Expr {
    ex(ExprKind::Int(v), span)
}
fn ord_bin(op: BinOp, a: Expr, b: Expr, span: Span) -> Expr {
    ex(ExprKind::Binary(op, Box::new(a), Box::new(b)), span)
}
fn ord_if(cond: Expr, then: Expr, els: Expr, span: Span) -> Expr {
    let block = |e: Expr| Block {
        stmts: Vec::new(),
        tail: Some(Box::new(e)),
        span,
    };
    ex(ExprKind::If(Box::new(cond), block(then), block(els)), span)
}
fn ord_block(stmts: Vec<Stmt>, tail: Expr, span: Span) -> Expr {
    ex(
        ExprKind::Block(Block {
            stmts,
            tail: Some(Box::new(tail)),
            span,
        }),
        span,
    )
}
fn ord_let(name: &str, mutable: bool, value: Expr, span: Span) -> Stmt {
    Stmt::Let {
        name: name.to_string(),
        span,
        mutable,
        ty: None,
        value,
    }
}
fn ord_assign(name: &str, value: Expr, span: Span) -> Stmt {
    Stmt::Assign {
        place: name_ex(name, span),
        value,
        span,
        compound: None,
    }
}

/// Bounded hash mix: `(h * 31 + norm(x)) % 1000000007`
/// where norm maps x into [0, modulus). Both operands are
/// bound once, so neither is duplicated.
fn hash_mix(h: Expr, x: Expr, span: Span, depth: usize) -> Expr {
    let hh = format!("$hh{depth}");
    let hx = format!("$hx{depth}");
    let modulus = || ord_int(1000000007, span);
    let norm = ord_bin(
        BinOp::Mod,
        ord_bin(
            BinOp::Add,
            ord_bin(BinOp::Mod, name_ex(&hx, span), modulus(), span),
            modulus(),
            span,
        ),
        modulus(),
        span,
    );
    ord_block(
        vec![ord_let(&hh, false, h, span), ord_let(&hx, false, x, span)],
        ord_bin(
            BinOp::Mod,
            ord_bin(
                BinOp::Add,
                ord_bin(BinOp::Mul, name_ex(&hh, span), ord_int(31, span), span),
                norm,
                span,
            ),
            modulus(),
            span,
        ),
        span,
    )
}

/// Lexicographic chain of cmp expressions: the first
/// non-zero decides; empty chain is 0.
pub(crate) fn cmp_chain(cmps: Vec<Expr>, span: Span, depth: usize) -> Expr {
    if cmps.is_empty() {
        return ord_int(0, span);
    }
    let c = format!("$c{depth}");
    let mut stmts = vec![ord_let(&c, true, ord_int(0, span), span)];
    for cmp in cmps {
        stmts.push(Stmt::If {
            cond: ord_bin(BinOp::Eq, name_ex(&c, span), ord_int(0, span), span),
            then: Block {
                stmts: vec![ord_assign(&c, cmp, span)],
                tail: None,
                span,
            },
            els: None,
            span,
        });
    }
    ord_block(stmts, name_ex(&c, span), span)
}

/// Fold hash parts over the seed 17 with hash_mix.
pub(crate) fn hash_fold(parts: Vec<Expr>, span: Span, depth: usize) -> Expr {
    parts.into_iter().fold(ord_int(17, span), |acc, part| {
        hash_mix(acc, part, span, depth)
    })
}

/// Expression comparing `a` and `b` (both of type `ty`)
/// for `@derive(Ord)`: -1, 0 or 1. Both must be pure
/// place expressions.
pub(crate) fn cmp_value(
    a: Expr,
    b: Expr,
    ty: &TypeExpr,
    span: Span,
    what: &str,
    depth: usize,
) -> PResult<Expr> {
    if is_dyn(ty) {
        return Err(derive_unsupported(span, "Ord", what, ty));
    }
    if let Some((inner, _)) = array_parts(ty) {
        let list_ty = TypeExpr::List(Box::new(inner.clone()), span);
        return cmp_value(a, b, &list_ty, span, what, depth);
    }
    let a_name = format!("$a{depth}");
    let b_name = format!("$b{depth}");
    match ty {
        TypeExpr::Named(n, _)
            if [
                "Int", "Int8", "Int16", "Int32", "Int64", "Byte", "UInt8", "UInt16", "UInt32",
                "UInt64", "Int128", "UInt128", "Char", "String",
            ]
            .contains(&n.as_str()) =>
        {
            Ok(ord_if(
                ord_bin(BinOp::Lt, a.clone(), b.clone(), span),
                ord_int(-1, span),
                ord_if(
                    ord_bin(BinOp::Gt, a, b, span),
                    ord_int(1, span),
                    ord_int(0, span),
                    span,
                ),
                span,
            ))
        }
        TypeExpr::Named(n, _)
            if ["Float", "Float16", "Float32", "Float64"].contains(&n.as_str()) =>
        {
            // Total order (the Comparable Float rule):
            // NaN greatest, -0.0 == +0.0.
            let a_nan = ord_bin(BinOp::NotEq, a.clone(), a.clone(), span);
            let b_nan = ord_bin(BinOp::NotEq, b.clone(), b.clone(), span);
            Ok(ord_if(
                a_nan,
                ord_if(b_nan.clone(), ord_int(0, span), ord_int(1, span), span),
                ord_if(
                    b_nan,
                    ord_int(-1, span),
                    ord_if(
                        ord_bin(BinOp::Lt, a.clone(), b.clone(), span),
                        ord_int(-1, span),
                        ord_if(
                            ord_bin(BinOp::Gt, a, b, span),
                            ord_int(1, span),
                            ord_int(0, span),
                            span,
                        ),
                        span,
                    ),
                    span,
                ),
                span,
            ))
        }
        TypeExpr::Named(n, _) if n == "Bool" => Ok(ord_if(
            ord_bin(BinOp::Eq, a.clone(), b, span),
            ord_int(0, span),
            ord_if(a, ord_int(1, span), ord_int(-1, span), span),
            span,
        )),
        TypeExpr::Named(n, _) if n == "Unit" => Ok(ord_int(0, span)),
        TypeExpr::Named(_, _) | TypeExpr::Generic(_, _, _) => Ok(method_ex(
            a,
            "cmp",
            vec![ex(ExprKind::Unary(UnOp::Ref, Box::new(b)), span)],
            span,
        )),
        TypeExpr::Option(inner, _) => {
            let inner_cmp = cmp_value(
                name_ex(&a_name, span),
                name_ex(&b_name, span),
                inner,
                span,
                what,
                depth + 1,
            )?;
            let arm = |variant: &str, binds: Vec<Pattern>, body: Expr| Arm {
                pattern: Pattern::Variant(variant.to_string(), binds),
                guard: None,
                body: ArmBody::Expr(body),
                span,
            };
            let some_arm = ex(
                ExprKind::Match(
                    Box::new(b.clone()),
                    vec![
                        arm("Some", Pattern::bindings(vec![b_name.clone()]), inner_cmp),
                        arm("None", Vec::new(), ord_int(1, span)),
                    ],
                ),
                span,
            );
            let none_arm = ex(
                ExprKind::Match(
                    Box::new(b),
                    vec![
                        arm("Some", vec![Pattern::Wildcard], ord_int(-1, span)),
                        arm("None", Vec::new(), ord_int(0, span)),
                    ],
                ),
                span,
            );
            Ok(ex(
                ExprKind::Match(
                    Box::new(a),
                    vec![
                        arm("Some", Pattern::bindings(vec![a_name]), some_arm),
                        arm("None", Vec::new(), none_arm),
                    ],
                ),
                span,
            ))
        }
        TypeExpr::Result(ok, err, _) => {
            let ok_cmp = cmp_value(
                name_ex(&a_name, span),
                name_ex(&b_name, span),
                ok,
                span,
                what,
                depth + 1,
            )?;
            let err_cmp = cmp_value(
                name_ex(&a_name, span),
                name_ex(&b_name, span),
                err,
                span,
                what,
                depth + 1,
            )?;
            let arm = |variant: &str, binds: Vec<Pattern>, body: Expr| Arm {
                pattern: Pattern::Variant(variant.to_string(), binds),
                guard: None,
                body: ArmBody::Expr(body),
                span,
            };
            // Ok orders before Err (declaration order).
            let ok_arm = ex(
                ExprKind::Match(
                    Box::new(b.clone()),
                    vec![
                        arm("Ok", Pattern::bindings(vec![b_name.clone()]), ok_cmp),
                        arm("Err", vec![Pattern::Wildcard], ord_int(-1, span)),
                    ],
                ),
                span,
            );
            let err_arm = ex(
                ExprKind::Match(
                    Box::new(b),
                    vec![
                        arm("Ok", vec![Pattern::Wildcard], ord_int(1, span)),
                        arm("Err", Pattern::bindings(vec![b_name]), err_cmp),
                    ],
                ),
                span,
            );
            Ok(ex(
                ExprKind::Match(
                    Box::new(a),
                    vec![
                        arm("Ok", Pattern::bindings(vec![a_name.clone()]), ok_arm),
                        arm("Err", Pattern::bindings(vec![a_name]), err_arm),
                    ],
                ),
                span,
            ))
        }
        TypeExpr::List(inner, _) => {
            let c = format!("$c{depth}");
            let i = format!("$i{depth}");
            let elem = cmp_value(
                ex(
                    ExprKind::Index(Box::new(a.clone()), Box::new(name_ex(&i, span))),
                    span,
                ),
                ex(
                    ExprKind::Index(Box::new(b.clone()), Box::new(name_ex(&i, span))),
                    span,
                ),
                inner,
                span,
                what,
                depth + 1,
            )?;
            let cond = ord_bin(
                BinOp::And,
                ord_bin(
                    BinOp::And,
                    ord_bin(BinOp::Eq, name_ex(&c, span), ord_int(0, span), span),
                    ord_bin(
                        BinOp::Lt,
                        name_ex(&i, span),
                        method_ex(a.clone(), "len", Vec::new(), span),
                        span,
                    ),
                    span,
                ),
                ord_bin(
                    BinOp::Lt,
                    name_ex(&i, span),
                    method_ex(b.clone(), "len", Vec::new(), span),
                    span,
                ),
                span,
            );
            let tail = ord_if(
                ord_bin(BinOp::NotEq, name_ex(&c, span), ord_int(0, span), span),
                name_ex(&c, span),
                ord_if(
                    ord_bin(
                        BinOp::Lt,
                        method_ex(a.clone(), "len", Vec::new(), span),
                        method_ex(b.clone(), "len", Vec::new(), span),
                        span,
                    ),
                    ord_int(-1, span),
                    ord_if(
                        ord_bin(
                            BinOp::Gt,
                            method_ex(a, "len", Vec::new(), span),
                            method_ex(b, "len", Vec::new(), span),
                            span,
                        ),
                        ord_int(1, span),
                        ord_int(0, span),
                        span,
                    ),
                    span,
                ),
                span,
            );
            Ok(ord_block(
                vec![
                    ord_let(&c, true, ord_int(0, span), span),
                    ord_let(&i, true, ord_int(0, span), span),
                    Stmt::While {
                        is_loop: false,
                        invariants: Vec::new(),
                        variant: None,
                        label: None,
                        cond,
                        body: Block {
                            stmts: vec![
                                ord_assign(&c, elem, span),
                                Stmt::Assign {
                                    place: name_ex(&i, span),
                                    value: ord_int(1, span),
                                    span,
                                    compound: Some(BinOp::Add),
                                },
                            ],
                            tail: None,
                            span,
                        },
                        span,
                    },
                ],
                tail,
                span,
            ))
        }
        TypeExpr::Tuple(elems, _) => {
            let mut cmps = Vec::new();
            for (i, elem_ty) in elems.iter().enumerate() {
                cmps.push(cmp_value(
                    field_ex(a.clone(), &i.to_string(), span),
                    field_ex(b.clone(), &i.to_string(), span),
                    elem_ty,
                    span,
                    what,
                    depth + 1,
                )?);
            }
            Ok(cmp_chain(cmps, span, depth))
        }
        _ => Err(derive_unsupported(span, "Ord", what, ty)),
    }
}

/// Expression hashing `value` (of type `ty`) for
/// `@derive(Hash)`. `value` must be a pure place
/// expression.
pub(crate) fn hash_value(
    value: Expr,
    ty: &TypeExpr,
    span: Span,
    what: &str,
    depth: usize,
) -> PResult<Expr> {
    if is_dyn(ty) {
        return Err(derive_unsupported(span, "Hash", what, ty));
    }
    if let Some((inner, _)) = array_parts(ty) {
        let list_ty = TypeExpr::List(Box::new(inner.clone()), span);
        return hash_value(value, &list_ty, span, what, depth);
    }
    let v_name = format!("$v{depth}");
    match ty {
        TypeExpr::Named(n, _)
            if [
                "Int8", "Int16", "Int32", "Byte", "UInt8", "UInt16", "UInt32", "Char",
            ]
            .contains(&n.as_str()) =>
        {
            // Fits Int, so toInt cannot overflow.
            Ok(hash_mix(
                ord_int(17, span),
                call_ex(name_ex("toInt", span), vec![value], span),
                span,
                depth,
            ))
        }
        TypeExpr::Named(n, _)
            if ["Int", "Int64", "UInt64", "Int128", "UInt128"].contains(&n.as_str()) =>
        {
            // Reduce modulo the hash modulus in the
            // value's own type first: toInt of a wide
            // value would overflow-panic.
            let modulus = match n.as_str() {
                "UInt64" => ex(ExprKind::Num(NumValue::UInt64(1000000007)), span),
                "Int128" => ex(ExprKind::Num(NumValue::Int128(1000000007)), span),
                "UInt128" => ex(ExprKind::Num(NumValue::UInt128(1000000007)), span),
                _ => ord_int(1000000007, span),
            };
            let reduced = ord_bin(BinOp::Mod, value, modulus, span);
            let as_int = if n == "Int" || n == "Int64" {
                reduced
            } else {
                call_ex(name_ex("toInt", span), vec![reduced], span)
            };
            Ok(hash_mix(ord_int(17, span), as_int, span, depth))
        }
        TypeExpr::Named(n, _)
            if ["Float", "Float16", "Float32", "Float64"].contains(&n.as_str()) =>
        {
            // Equal floats hash equally: -0.0 and +0.0
            // both hash as 0; NaN (never equal) gets a
            // fixed value.
            let fv = format!("$fv{depth}");
            let as_float = if n == "Float" || n == "Float64" {
                value
            } else {
                call_ex(name_ex("toFloat", span), vec![value], span)
            };
            let body = ord_if(
                ord_bin(BinOp::NotEq, name_ex(&fv, span), name_ex(&fv, span), span),
                hash_mix(ord_int(17, span), ord_int(987654321, span), span, depth),
                ord_if(
                    ord_bin(
                        BinOp::Eq,
                        name_ex(&fv, span),
                        ex(ExprKind::Float(0.0), span),
                        span,
                    ),
                    hash_mix(ord_int(17, span), ord_int(0, span), span, depth),
                    hash_mix(
                        ord_int(17, span),
                        call_ex(name_ex("float_bits", span), vec![name_ex(&fv, span)], span),
                        span,
                        depth,
                    ),
                    span,
                ),
                span,
            );
            Ok(ord_block(
                vec![ord_let(&fv, false, as_float, span)],
                body,
                span,
            ))
        }
        TypeExpr::Named(n, _) if n == "Bool" => Ok(ord_if(
            value,
            ord_int(1231, span),
            ord_int(1237, span),
            span,
        )),
        TypeExpr::Named(n, _) if n == "Unit" => {
            Ok(hash_mix(ord_int(17, span), ord_int(0, span), span, depth))
        }
        TypeExpr::Named(n, _) if n == "String" => {
            let h = format!("$h{depth}");
            let i = format!("$i{depth}");
            let seed = ord_bin(
                BinOp::Mod,
                ord_int(2166136261, span),
                ord_int(1000000007, span),
                span,
            );
            let byte = method_ex(value.clone(), "byte_at", vec![name_ex(&i, span)], span);
            Ok(ord_block(
                vec![
                    ord_let(&h, true, seed, span),
                    ord_let(&i, true, ord_int(0, span), span),
                    Stmt::While {
                        is_loop: false,
                        invariants: Vec::new(),
                        variant: None,
                        label: None,
                        cond: ord_bin(
                            BinOp::Lt,
                            name_ex(&i, span),
                            method_ex(value, "len", Vec::new(), span),
                            span,
                        ),
                        body: Block {
                            stmts: vec![
                                ord_assign(
                                    &h,
                                    hash_mix(name_ex(&h, span), byte, span, depth + 1),
                                    span,
                                ),
                                Stmt::Assign {
                                    place: name_ex(&i, span),
                                    value: ord_int(1, span),
                                    span,
                                    compound: Some(BinOp::Add),
                                },
                            ],
                            tail: None,
                            span,
                        },
                        span,
                    },
                ],
                name_ex(&h, span),
                span,
            ))
        }
        TypeExpr::Named(_, _) | TypeExpr::Generic(_, _, _) => {
            Ok(method_ex(value, "hash", Vec::new(), span))
        }
        TypeExpr::Option(inner, _) => {
            let inner_hash = hash_value(name_ex(&v_name, span), inner, span, what, depth + 1)?;
            Ok(ex(
                ExprKind::Match(
                    Box::new(value),
                    vec![
                        Arm {
                            pattern: Pattern::Variant(
                                "Some".to_string(),
                                Pattern::bindings(vec![v_name]),
                            ),
                            guard: None,
                            body: ArmBody::Expr(hash_fold(
                                vec![ord_int(1, span), inner_hash],
                                span,
                                depth,
                            )),
                            span,
                        },
                        Arm {
                            pattern: Pattern::Variant("None".to_string(), Vec::new()),
                            guard: None,
                            body: ArmBody::Expr(hash_fold(vec![ord_int(0, span)], span, depth)),
                            span,
                        },
                    ],
                ),
                span,
            ))
        }
        TypeExpr::Result(ok, err, _) => {
            let ok_hash = hash_value(name_ex(&v_name, span), ok, span, what, depth + 1)?;
            let err_hash = hash_value(name_ex(&v_name, span), err, span, what, depth + 1)?;
            Ok(ex(
                ExprKind::Match(
                    Box::new(value),
                    vec![
                        Arm {
                            pattern: Pattern::Variant(
                                "Ok".to_string(),
                                Pattern::bindings(vec![v_name.clone()]),
                            ),
                            guard: None,
                            body: ArmBody::Expr(hash_fold(
                                vec![ord_int(0, span), ok_hash],
                                span,
                                depth,
                            )),
                            span,
                        },
                        Arm {
                            pattern: Pattern::Variant(
                                "Err".to_string(),
                                Pattern::bindings(vec![v_name]),
                            ),
                            guard: None,
                            body: ArmBody::Expr(hash_fold(
                                vec![ord_int(1, span), err_hash],
                                span,
                                depth,
                            )),
                            span,
                        },
                    ],
                ),
                span,
            ))
        }
        TypeExpr::List(inner, _) => {
            let h = format!("$h{depth}");
            let i = format!("$i{depth}");
            let elem = hash_value(
                ex(
                    ExprKind::Index(Box::new(value.clone()), Box::new(name_ex(&i, span))),
                    span,
                ),
                inner,
                span,
                what,
                depth + 1,
            )?;
            let seed = hash_mix(
                ord_int(17, span),
                method_ex(value.clone(), "len", Vec::new(), span),
                span,
                depth,
            );
            Ok(ord_block(
                vec![
                    ord_let(&h, true, seed, span),
                    ord_let(&i, true, ord_int(0, span), span),
                    Stmt::While {
                        is_loop: false,
                        invariants: Vec::new(),
                        variant: None,
                        label: None,
                        cond: ord_bin(
                            BinOp::Lt,
                            name_ex(&i, span),
                            method_ex(value, "len", Vec::new(), span),
                            span,
                        ),
                        body: Block {
                            stmts: vec![
                                ord_assign(
                                    &h,
                                    hash_mix(name_ex(&h, span), elem, span, depth + 1),
                                    span,
                                ),
                                Stmt::Assign {
                                    place: name_ex(&i, span),
                                    value: ord_int(1, span),
                                    span,
                                    compound: Some(BinOp::Add),
                                },
                            ],
                            tail: None,
                            span,
                        },
                        span,
                    },
                ],
                name_ex(&h, span),
                span,
            ))
        }
        TypeExpr::Tuple(elems, _) => {
            let mut parts = Vec::new();
            for (i, elem_ty) in elems.iter().enumerate() {
                parts.push(hash_value(
                    field_ex(value.clone(), &i.to_string(), span),
                    elem_ty,
                    span,
                    what,
                    depth + 1,
                )?);
            }
            Ok(hash_fold(parts, span, depth))
        }
        _ => Err(derive_unsupported(span, "Hash", what, ty)),
    }
}

/// Expression producing an independent copy of `value` (of type
/// `ty`) for `@derive(Clone)`. `value` must be a pure place
/// expression: it may be duplicated.
fn clone_value(value: Expr, ty: &TypeExpr, span: Span, what: &str, depth: usize) -> PResult<Expr> {
    if is_dyn(ty) {
        return Err(derive_unsupported(span, "Clone", what, ty));
    }
    if let Some((inner, count)) = array_parts(ty) {
        let mut items = Vec::new();
        for i in 0..count {
            items.push(clone_value(
                ex(
                    ExprKind::Index(
                        Box::new(value.clone()),
                        Box::new(ex(ExprKind::Int(i as i64), span)),
                    ),
                    span,
                ),
                inner,
                span,
                what,
                depth + 1,
            )?);
        }
        return Ok(ex(ExprKind::ListLit(items), span));
    }
    let i_name = format!("$i{depth}");
    let out_name = format!("$out{depth}");
    let v_name = format!("$v{depth}");
    match ty {
        // Closure50-a: Int128/UInt128 are boxed and not Copy,
        // so a clone is a fresh box (`value + 0`), never a
        // move out of the borrowed `self` field and never a
        // shared box. Float16 is a Copy scalar like Float32.
        TypeExpr::Named(n, _) if n == "Int128" => Ok(ex(
            ExprKind::Binary(
                BinOp::Add,
                Box::new(value),
                Box::new(ex(ExprKind::Num(NumValue::Int128(0)), span)),
            ),
            span,
        )),
        TypeExpr::Named(n, _) if n == "UInt128" => Ok(ex(
            ExprKind::Binary(
                BinOp::Add,
                Box::new(value),
                Box::new(ex(ExprKind::Num(NumValue::UInt128(0)), span)),
            ),
            span,
        )),
        TypeExpr::Named(n, _)
            if [
                "Int", "Int8", "Int16", "Int32", "Int64", "Byte", "UInt8", "UInt16", "UInt32",
                "UInt64", "Float", "Float16", "Float32", "Float64", "Bool", "Char",
            ]
            .contains(&n.as_str()) =>
        {
            Ok(value)
        }
        TypeExpr::Named(n, _) if n == "String" => {
            let len = method_ex(value.clone(), "len", Vec::new(), span);
            Ok(method_ex(
                value,
                "slice",
                vec![ex(ExprKind::Int(0), span), len],
                span,
            ))
        }
        TypeExpr::Named(_, _) => Ok(method_ex(value, "clone", Vec::new(), span)),
        TypeExpr::List(inner, _) => {
            // { var $out: List<T> = []; var $i: Int = 0;
            //   while $i < value.len() { $out.push(clone(value[$i])); $i += 1; }
            //   $out }
            let elem = clone_value(
                ex(
                    ExprKind::Index(Box::new(value.clone()), Box::new(name_ex(&i_name, span))),
                    span,
                ),
                inner,
                span,
                what,
                depth + 1,
            )?;
            let body = Block {
                stmts: vec![
                    Stmt::Let {
                        name: out_name.clone(),
                        span,
                        mutable: true,
                        ty: Some(ty.clone()),
                        value: ex(ExprKind::ListLit(Vec::new()), span),
                    },
                    Stmt::Let {
                        name: i_name.clone(),
                        span,
                        mutable: true,
                        ty: Some(named_ty("Int", span)),
                        value: ex(ExprKind::Int(0), span),
                    },
                    Stmt::While {
                        is_loop: false,
                        invariants: Vec::new(),
                        variant: None,
                        label: None,
                        cond: ex(
                            ExprKind::Binary(
                                BinOp::Lt,
                                Box::new(name_ex(&i_name, span)),
                                Box::new(method_ex(value, "len", Vec::new(), span)),
                            ),
                            span,
                        ),
                        body: Block {
                            stmts: vec![
                                Stmt::Expr(method_ex(
                                    name_ex(&out_name, span),
                                    "push",
                                    vec![elem],
                                    span,
                                )),
                                Stmt::Assign {
                                    place: name_ex(&i_name, span),
                                    value: ex(ExprKind::Int(1), span),
                                    span,
                                    compound: Some(BinOp::Add),
                                },
                            ],
                            tail: None,
                            span,
                        },
                        span,
                    },
                ],
                tail: Some(Box::new(name_ex(&out_name, span))),
                span,
            };
            Ok(ex(ExprKind::Block(body), span))
        }
        TypeExpr::Option(inner, _) => {
            // Closure50-a: the binding is `&Int128` for a
            // non-Copy wide payload (match ergonomics through
            // `&Self`); clone the inner value instead of
            // storing the borrow. Copy payloads clone to
            // themselves, unchanged.
            let inner_clone = clone_value(name_ex(&v_name, span), inner, span, what, depth + 1)?;
            Ok(ex(
                ExprKind::Match(
                    Box::new(value),
                    vec![
                        Arm {
                            pattern: Pattern::Variant(
                                "Some".to_string(),
                                Pattern::bindings(vec![v_name.clone()]),
                            ),
                            guard: None,
                            body: ArmBody::Expr(call_ex(
                                ex(
                                    ExprKind::Qualified(vec![
                                        "Option".to_string(),
                                        "Some".to_string(),
                                    ]),
                                    span,
                                ),
                                vec![inner_clone],
                                span,
                            )),
                            span,
                        },
                        Arm {
                            pattern: Pattern::Variant("None".to_string(), Vec::new()),
                            guard: None,
                            body: ArmBody::Expr(ex(
                                ExprKind::Qualified(vec!["Option".to_string(), "None".to_string()]),
                                span,
                            )),
                            span,
                        },
                    ],
                ),
                span,
            ))
        }
        TypeExpr::Generic(_, _, _) => Ok(method_ex(value, "clone", Vec::new(), span)),
        TypeExpr::Tuple(elems, _) => {
            let mut items = Vec::new();
            for (i, elem_ty) in elems.iter().enumerate() {
                items.push(clone_value(
                    field_ex(value.clone(), &i.to_string(), span),
                    elem_ty,
                    span,
                    what,
                    depth + 1,
                )?);
            }
            Ok(ex(ExprKind::TupleLit(items), span))
        }
        TypeExpr::Result(ok, err, _) => {
            // Closure50-a: clone the payload (see Option above).
            let ok_clone = clone_value(name_ex(&v_name, span), ok, span, what, depth + 1)?;
            let err_clone = clone_value(name_ex(&v_name, span), err, span, what, depth + 1)?;
            let arm = |variant: &str, payload: Expr| Arm {
                pattern: Pattern::Variant(
                    variant.to_string(),
                    Pattern::bindings(vec![v_name.clone()]),
                ),
                guard: None,
                body: ArmBody::Expr(call_ex(
                    ex(
                        ExprKind::Qualified(vec!["Result".to_string(), variant.to_string()]),
                        span,
                    ),
                    vec![payload],
                    span,
                )),
                span,
            };
            Ok(ex(
                ExprKind::Match(
                    Box::new(value),
                    vec![arm("Ok", ok_clone), arm("Err", err_clone)],
                ),
                span,
            ))
        }
        _ => Err(derive_unsupported(span, "Clone", what, ty)),
    }
}

/// Zero value of `ty` for `@derive(Default)`.
fn default_value(ty: &TypeExpr, span: Span, what: &str) -> PResult<Expr> {
    if is_dyn(ty) {
        return Err(derive_unsupported(span, "Default", what, ty));
    }
    if let Some((inner, count)) = array_parts(ty) {
        let mut items = Vec::new();
        for _ in 0..count {
            items.push(default_value(inner, span, what)?);
        }
        return Ok(ex(ExprKind::ListLit(items), span));
    }
    match ty {
        TypeExpr::Named(n, _) => match n.as_str() {
            "Int" | "Int64" => Ok(ex(ExprKind::Int(0), span)),
            "Int8" => Ok(ex(ExprKind::Num(NumValue::Int8(0)), span)),
            "Int16" => Ok(ex(ExprKind::Num(NumValue::Int16(0)), span)),
            "Int32" => Ok(ex(ExprKind::Num(NumValue::Int32(0)), span)),
            "Byte" | "UInt8" => Ok(ex(ExprKind::Num(NumValue::Byte(0)), span)),
            "UInt16" => Ok(ex(ExprKind::Num(NumValue::UInt16(0)), span)),
            "UInt32" => Ok(ex(ExprKind::Num(NumValue::UInt32(0)), span)),
            "UInt64" => Ok(ex(ExprKind::Num(NumValue::UInt64(0)), span)),
            "Int128" => Ok(ex(ExprKind::Num(NumValue::Int128(0)), span)),
            "UInt128" => Ok(ex(ExprKind::Num(NumValue::UInt128(0)), span)),
            "Float" | "Float64" => Ok(ex(ExprKind::Float(0.0), span)),
            "Float16" => Ok(ex(ExprKind::Num(NumValue::Float16(0)), span)),
            "Float32" => Ok(ex(ExprKind::Num(NumValue::Float32(0.0)), span)),
            "Char" => Ok(ex(ExprKind::Num(NumValue::Char('\0')), span)),
            "Bool" => Ok(ex(ExprKind::Bool(false), span)),
            "String" => Ok(str_ex("", span)),
            "Unit" => Ok(ex(ExprKind::TupleLit(Vec::new()), span)),
            other => Ok(call_ex(
                ex(
                    ExprKind::Qualified(vec![other.to_string(), "default".to_string()]),
                    span,
                ),
                Vec::new(),
                span,
            )),
        },
        TypeExpr::List(_, _) => Ok(ex(ExprKind::ListLit(Vec::new()), span)),
        TypeExpr::Option(_, _) => Ok(ex(
            ExprKind::Qualified(vec!["Option".to_string(), "None".to_string()]),
            span,
        )),
        TypeExpr::Tuple(elems, _) => {
            let mut items = Vec::new();
            for elem_ty in elems {
                items.push(default_value(elem_ty, span, what)?);
            }
            Ok(ex(ExprKind::TupleLit(items), span))
        }
        TypeExpr::Generic(name, _, _) => Ok(call_ex(
            ex(
                ExprKind::Qualified(vec![name.clone(), "default".to_string()]),
                span,
            ),
            Vec::new(),
            span,
        )),
        _ => Err(derive_unsupported(span, "Default", what, ty)),
    }
}

fn derive_method(
    name: &str,
    params: Vec<(String, TypeExpr, Span)>,
    ret: TypeExpr,
    body: Expr,
    span: Span,
) -> FnDecl {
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
        generator: GeneratorKind::None,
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
}

/// Getter for a `lazy name: T = init` field, backed by the
/// hidden `$lazy$name: List<T>` cache field: the initializer
/// runs on first access exactly once; every access returns
/// an owned copy (indexing deep-clones), so a non-Copy lazy
/// value is never aliased out of the cache.
fn lazy_getter_decl(name: &str, ty: TypeExpr, init: Expr, span: Span) -> FnDecl {
    let cache = format!("$lazy${name}");
    let cache_field = || field_ex(name_ex("self", span), &cache, span);
    let body = Block {
        stmts: vec![
            Stmt::If {
                cond: ex(
                    ExprKind::Binary(
                        BinOp::Gt,
                        Box::new(method_ex(cache_field(), "len", Vec::new(), span)),
                        Box::new(ex(ExprKind::Int(0), span)),
                    ),
                    span,
                ),
                then: Block {
                    stmts: vec![Stmt::Return(
                        Some(ex(
                            ExprKind::Index(
                                Box::new(cache_field()),
                                Box::new(ex(ExprKind::Int(0), span)),
                            ),
                            span,
                        )),
                        span,
                    )],
                    tail: None,
                    span,
                },
                els: None,
                span,
            },
            Stmt::Expr(method_ex(cache_field(), "push", vec![init], span)),
        ],
        tail: Some(Box::new(ex(
            ExprKind::Index(
                Box::new(cache_field()),
                Box::new(ex(ExprKind::Int(0), span)),
            ),
            span,
        ))),
        span,
    };
    let mut decl = derive_method(
        &format!("$get${name}"),
        vec![("self".to_string(), self_ref_ty(span), span)],
        ty,
        ex(ExprKind::Int(0), span),
        span,
    );
    decl.body = body;
    decl
}

fn derive_impl(type_name: &str, methods: Vec<FnDecl>, span: Span) -> Item {
    Item::Impl(ImplDecl {
        type_name: type_name.to_string(),
        trait_name: None,
        span,
        methods,
        companion: false,
        companion_statics: Vec::new(),
        assoc_types: Vec::new(),
        type_args: Vec::new(),
        type_arg_bounds: Vec::new(),
        trait_args: Vec::new(),
    })
}

// ---- derive(Serialize) / derive(Deserialize) ----
// Generates DataEncode/DataDecode trait impls (std/data.yev,
// which the user must import). Encoding consumes the value;
// decoding is strict: unknown fields, missing required fields,
// wrong types and duplicate keys are Err, never silently
// dropped (spec 20.8). An Option field may be absent or null.

fn data_result_ty(inner: TypeExpr, span: Span) -> TypeExpr {
    TypeExpr::Result(Box::new(inner), Box::new(named_ty("String", span)), span)
}
/// Generated generic calls (data_ok/data_err) need distinct
/// spans: checker/YIR key generic instantiations by (line, col),
/// and every generated expression would otherwise share the
/// derive declaration's span and collide.
fn data_synth_span(span: Span) -> Span {
    use std::sync::atomic::{AtomicUsize, Ordering};
    static COUNTER: AtomicUsize = AtomicUsize::new(0);
    let n = COUNTER.fetch_add(1, Ordering::Relaxed);
    Span {
        line: span.line,
        col: 100000 + n,
        end_line: 0,
        end_col: 0,
    }
}
fn data_ok_ex(value: Expr, span: Span) -> Expr {
    // Encode-side Ok: payload is always Json. The turbofish
    // matters: generic inference from a nested block can pick
    // the wrong T from the surrounding expected type.
    ex(
        ExprKind::GenericCall(
            "data_ok".to_string(),
            vec![named_ty("Json", span)],
            vec![value],
        ),
        data_synth_span(span),
    )
}
fn data_ok_ty_ex(value: Expr, ty: &TypeExpr, span: Span) -> Expr {
    ex(
        ExprKind::GenericCall("data_ok".to_string(), vec![ty.clone()], vec![value]),
        data_synth_span(span),
    )
}
fn data_err_ex(value: Expr, span: Span) -> Expr {
    // All generated Err sites are in data_decode, returning
    // Result<Self, String>.
    ex(
        ExprKind::GenericCall(
            "data_err".to_string(),
            vec![named_ty("Self", span)],
            vec![value],
        ),
        data_synth_span(span),
    )
}
fn data_try_ex(value: Expr, span: Span) -> Expr {
    ex(ExprKind::Try(Box::new(value)), span)
}
fn data_ref_ex(value: Expr, span: Span) -> Expr {
    ex(ExprKind::Unary(UnOp::Ref, Box::new(value)), span)
}
fn data_let(name: &str, mutable: bool, ty: Option<TypeExpr>, value: Expr, span: Span) -> Stmt {
    Stmt::Let {
        name: name.to_string(),
        span,
        mutable,
        ty,
        value,
    }
}
fn data_block(stmts: Vec<Stmt>, tail: Expr, span: Span) -> Expr {
    ex(
        ExprKind::Block(Block {
            stmts,
            tail: Some(Box::new(tail)),
            span,
        }),
        span,
    )
}
fn data_temp(counter: &mut usize, base: &str) -> String {
    *counter += 1;
    format!("${base}{}", *counter)
}

/// Integer width range for a named integer type, if it fits Int.
fn data_int_range(name: &str) -> Option<(i64, i64)> {
    match name {
        "Int8" => Some((-128, 127)),
        "Int16" => Some((-32768, 32767)),
        "Int32" => Some((-2147483648, 2147483647)),
        "Byte" | "UInt8" => Some((0, 255)),
        "UInt16" => Some((0, 65535)),
        "UInt32" => Some((0, 4294967295)),
        _ => None,
    }
}

fn data_encode_expr(
    value: Expr,
    ty: &TypeExpr,
    span: Span,
    what: &str,
    counter: &mut usize,
) -> PResult<Expr> {
    match ty {
        TypeExpr::Named(n, _) => match n.as_str() {
            "Int" | "Int64" => Ok(call_ex(name_ex("data_encode_int", span), vec![value], span)),
            "UInt64" => Ok(call_ex(
                name_ex("data_encode_uint64", span),
                vec![value],
                span,
            )),
            "Float" | "Float64" => Ok(call_ex(
                name_ex("data_encode_float", span),
                vec![value],
                span,
            )),
            "Float32" => Ok(call_ex(
                name_ex("data_encode_float", span),
                vec![call_ex(name_ex("toFloat", span), vec![value], span)],
                span,
            )),
            "Bool" => Ok(call_ex(
                name_ex("data_encode_bool", span),
                vec![value],
                span,
            )),
            "String" => Ok(call_ex(
                name_ex("data_encode_string", span),
                vec![value],
                span,
            )),
            "Char" => Ok(call_ex(
                name_ex("data_encode_char", span),
                vec![value],
                span,
            )),
            "Unit" => Ok(data_ok_ex(
                call_ex(name_ex("json_null", span), Vec::new(), span),
                span,
            )),
            _ if data_int_range(n).is_some() => Ok(call_ex(
                name_ex("data_encode_int", span),
                vec![call_ex(name_ex("toInt", span), vec![value], span)],
                span,
            )),
            _ => Ok(method_ex(value, "data_encode", Vec::new(), span)),
        },
        TypeExpr::List(inner, _) => {
            // Consume by popping (an element cannot be moved out
            // of a list by indexing), then reverse the encoded
            // array back into order.
            let out = data_temp(counter, "out");
            let list = data_temp(counter, "list");
            let bind = data_temp(counter, "elem");
            let elem = data_encode_expr(name_ex(&bind, span), inner, span, what, counter)?;
            Ok(data_block(
                vec![
                    data_let(&list, true, Some(ty.clone()), value, span),
                    data_let(
                        &out,
                        true,
                        None,
                        call_ex(name_ex("json_array", span), Vec::new(), span),
                        span,
                    ),
                    Stmt::While {
                        is_loop: false,
                        invariants: Vec::new(),
                        variant: None,
                        label: None,
                        cond: ex(
                            ExprKind::Binary(
                                BinOp::Gt,
                                Box::new(method_ex(name_ex(&list, span), "len", Vec::new(), span)),
                                Box::new(ex(ExprKind::Int(0), span)),
                            ),
                            span,
                        ),
                        body: Block {
                            stmts: vec![Stmt::Expr(ex(
                                ExprKind::Match(
                                    Box::new(method_ex(
                                        name_ex(&list, span),
                                        "pop",
                                        Vec::new(),
                                        span,
                                    )),
                                    vec![
                                        Arm {
                                            pattern: Pattern::Variant(
                                                "Some".to_string(),
                                                Pattern::bindings(vec![bind.clone()]),
                                            ),
                                            guard: None,
                                            body: ArmBody::Expr(call_ex(
                                                name_ex("json_array_push", span),
                                                vec![
                                                    ex(
                                                        ExprKind::Unary(
                                                            UnOp::RefMut,
                                                            Box::new(name_ex(&out, span)),
                                                        ),
                                                        span,
                                                    ),
                                                    data_try_ex(elem, span),
                                                ],
                                                span,
                                            )),
                                            span,
                                        },
                                        Arm {
                                            pattern: Pattern::Variant(
                                                "None".to_string(),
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
                        span,
                    },
                ],
                data_ok_ex(
                    call_ex(
                        name_ex("data_json_array_reversed", span),
                        vec![name_ex(&out, span)],
                        span,
                    ),
                    span,
                ),
                span,
            ))
        }
        TypeExpr::Option(inner, _) => {
            let bind = data_temp(counter, "v");
            let some = data_encode_expr(name_ex(&bind, span), inner, span, what, counter)?;
            Ok(ex(
                ExprKind::Match(
                    Box::new(value),
                    vec![
                        Arm {
                            pattern: Pattern::Variant(
                                "Some".to_string(),
                                Pattern::bindings(vec![bind]),
                            ),
                            guard: None,
                            body: ArmBody::Expr(some),
                            span,
                        },
                        Arm {
                            pattern: Pattern::Variant("None".to_string(), Vec::new()),
                            guard: None,
                            body: ArmBody::Expr(data_ok_ex(
                                call_ex(name_ex("json_null", span), Vec::new(), span),
                                span,
                            )),
                            span,
                        },
                    ],
                ),
                span,
            ))
        }
        TypeExpr::Tuple(elems, _) => {
            let out = data_temp(counter, "out");
            let mut stmts = vec![data_let(
                &out,
                true,
                None,
                call_ex(name_ex("json_array", span), Vec::new(), span),
                span,
            )];
            for (i, elem_ty) in elems.iter().enumerate() {
                let elem = data_encode_expr(
                    field_ex(value.clone(), &i.to_string(), span),
                    elem_ty,
                    span,
                    what,
                    counter,
                )?;
                stmts.push(Stmt::Expr(call_ex(
                    name_ex("json_array_push", span),
                    vec![
                        ex(
                            ExprKind::Unary(UnOp::RefMut, Box::new(name_ex(&out, span))),
                            span,
                        ),
                        data_try_ex(elem, span),
                    ],
                    span,
                )));
            }
            Ok(data_block(
                stmts,
                data_ok_ex(name_ex(&out, span), span),
                span,
            ))
        }
        _ => Err(derive_unsupported(span, "Serialize", what, ty)),
    }
}

fn data_decode_expr(
    value: Expr,
    ty: &TypeExpr,
    span: Span,
    what: &str,
    counter: &mut usize,
) -> PResult<Expr> {
    match ty {
        TypeExpr::Named(n, _) => match n.as_str() {
            "Int" | "Int64" => Ok(call_ex(
                name_ex("data_decode_int", span),
                vec![data_ref_ex(value, span)],
                span,
            )),
            "UInt64" => Ok(call_ex(
                name_ex("data_decode_uint64", span),
                vec![data_ref_ex(value, span)],
                span,
            )),
            "Float" | "Float64" => Ok(call_ex(
                name_ex("data_decode_float", span),
                vec![data_ref_ex(value, span)],
                span,
            )),
            "Float32" => Ok(call_ex(
                name_ex("data_decode_float32", span),
                vec![data_ref_ex(value, span)],
                span,
            )),
            "Bool" => Ok(call_ex(
                name_ex("data_decode_bool", span),
                vec![data_ref_ex(value, span)],
                span,
            )),
            "String" => Ok(call_ex(
                name_ex("data_decode_string", span),
                vec![data_ref_ex(value, span)],
                span,
            )),
            "Char" => Ok(call_ex(
                name_ex("data_decode_char", span),
                vec![data_ref_ex(value, span)],
                span,
            )),
            "Unit" => Ok(data_block(
                vec![Stmt::Expr(data_try_ex(
                    call_ex(
                        name_ex("data_decode_unit", span),
                        vec![data_ref_ex(value, span)],
                        span,
                    ),
                    span,
                ))],
                data_ok_ty_ex(ex(ExprKind::TupleLit(Vec::new()), span), ty, span),
                span,
            )),
            _ if data_int_range(n).is_some() => {
                let (lo, hi) = data_int_range(n).unwrap();
                let conv = format!("to{n}");
                let conv = if n == "Byte" {
                    "toByte".to_string()
                } else {
                    conv
                };
                Ok(data_block(
                    Vec::new(),
                    data_ok_ty_ex(
                        call_ex(
                            name_ex(&conv, span),
                            vec![data_try_ex(
                                call_ex(
                                    name_ex("data_decode_int_range", span),
                                    vec![
                                        data_ref_ex(value, span),
                                        ex(ExprKind::Int(lo), span),
                                        ex(ExprKind::Int(hi), span),
                                    ],
                                    span,
                                ),
                                span,
                            )],
                            span,
                        ),
                        ty,
                        span,
                    ),
                    span,
                ))
            }
            _ => Ok(call_ex(
                ex(
                    ExprKind::Qualified(vec![n.clone(), "data_decode".to_string()]),
                    span,
                ),
                vec![data_ref_ex(value, span)],
                span,
            )),
        },
        TypeExpr::List(inner, _) => {
            let out = data_temp(counter, "out");
            let idx = data_temp(counter, "i");
            let elem = data_decode_expr(
                call_ex(
                    name_ex("json_clone", span),
                    vec![data_ref_ex(
                        ex(
                            ExprKind::Index(
                                Box::new(field_ex(value.clone(), "items", span)),
                                Box::new(name_ex(&idx, span)),
                            ),
                            span,
                        ),
                        span,
                    )],
                    span,
                ),
                inner,
                span,
                what,
                counter,
            )?;
            Ok(data_block(
                vec![
                    Stmt::Expr(data_try_ex(
                        call_ex(
                            name_ex("data_array_check", span),
                            vec![
                                data_ref_ex(value.clone(), span),
                                data_ref_ex(str_ex("List", span), span),
                            ],
                            span,
                        ),
                        span,
                    )),
                    data_let(
                        &out,
                        true,
                        Some(ty.clone()),
                        ex(ExprKind::ListLit(Vec::new()), span),
                        span,
                    ),
                    data_let(
                        &idx,
                        true,
                        Some(named_ty("Int", span)),
                        ex(ExprKind::Int(0), span),
                        span,
                    ),
                    Stmt::While {
                        is_loop: false,
                        invariants: Vec::new(),
                        variant: None,
                        label: None,
                        cond: ex(
                            ExprKind::Binary(
                                BinOp::Lt,
                                Box::new(name_ex(&idx, span)),
                                Box::new(method_ex(
                                    field_ex(value, "items", span),
                                    "len",
                                    Vec::new(),
                                    span,
                                )),
                            ),
                            span,
                        ),
                        body: Block {
                            stmts: vec![
                                Stmt::Expr(method_ex(
                                    name_ex(&out, span),
                                    "push",
                                    vec![data_try_ex(elem, span)],
                                    span,
                                )),
                                Stmt::Assign {
                                    place: name_ex(&idx, span),
                                    value: ex(ExprKind::Int(1), span),
                                    span,
                                    compound: Some(BinOp::Add),
                                },
                            ],
                            tail: None,
                            span,
                        },
                        span,
                    },
                ],
                data_ok_ty_ex(name_ex(&out, span), ty, span),
                span,
            ))
        }
        TypeExpr::Option(inner, _) => {
            let decoded = data_decode_expr(value.clone(), inner, span, what, counter)?;
            Ok(ex(
                ExprKind::If(
                    Box::new(call_ex(
                        name_ex("json_is_null", span),
                        vec![data_ref_ex(value, span)],
                        span,
                    )),
                    Block {
                        stmts: Vec::new(),
                        tail: Some(Box::new(data_ok_ty_ex(
                            ex(
                                ExprKind::Qualified(vec!["Option".to_string(), "None".to_string()]),
                                span,
                            ),
                            ty,
                            span,
                        ))),
                        span,
                    },
                    Block {
                        stmts: Vec::new(),
                        tail: Some(Box::new(data_ok_ty_ex(
                            call_ex(
                                ex(
                                    ExprKind::Qualified(vec![
                                        "Option".to_string(),
                                        "Some".to_string(),
                                    ]),
                                    span,
                                ),
                                vec![data_try_ex(decoded, span)],
                                span,
                            ),
                            ty,
                            span,
                        ))),
                        span,
                    },
                ),
                span,
            ))
        }
        TypeExpr::Tuple(elems, _) => {
            let mut stmts = vec![Stmt::Expr(data_try_ex(
                call_ex(
                    name_ex("data_tuple_check", span),
                    vec![
                        data_ref_ex(value.clone(), span),
                        ex(ExprKind::Int(elems.len() as i64), span),
                    ],
                    span,
                ),
                span,
            ))];
            let mut parts = Vec::new();
            for (i, elem_ty) in elems.iter().enumerate() {
                parts.push(data_try_ex(
                    data_decode_expr(
                        call_ex(
                            name_ex("json_clone", span),
                            vec![data_ref_ex(
                                ex(
                                    ExprKind::Index(
                                        Box::new(field_ex(value.clone(), "items", span)),
                                        Box::new(ex(ExprKind::Int(i as i64), span)),
                                    ),
                                    span,
                                ),
                                span,
                            )],
                            span,
                        ),
                        elem_ty,
                        span,
                        what,
                        counter,
                    )?,
                    span,
                ));
            }
            stmts.push(Stmt::Expr(ex(ExprKind::TupleLit(Vec::new()), span)));
            let _ = &stmts;
            Ok(data_block(
                stmts[..stmts.len() - 1].to_vec(),
                data_ok_ty_ex(ex(ExprKind::TupleLit(parts), span), ty, span),
                span,
            ))
        }
        _ => Err(derive_unsupported(span, "Deserialize", what, ty)),
    }
}

fn data_schema_expr(ty: &TypeExpr, span: Span, what: &str, prefix: &str) -> PResult<Expr> {
    match ty {
        TypeExpr::Named(n, _) => match n.as_str() {
            "Int" | "Int64" => Ok(call_ex(name_ex("data_schema_int", span), Vec::new(), span)),
            "UInt64" => Ok(call_ex(
                name_ex("data_schema_range", span),
                vec![
                    data_ref_ex(
                        call_ex(name_ex("data_schema_int", span), Vec::new(), span),
                        span,
                    ),
                    ex(ExprKind::Float(0.0), span),
                    ex(ExprKind::Float(18446744073709551616.0), span),
                ],
                span,
            )),
            "Float" | "Float64" | "Float32" => Ok(call_ex(
                name_ex("data_schema_float", span),
                Vec::new(),
                span,
            )),
            "Bool" => Ok(call_ex(name_ex("data_schema_bool", span), Vec::new(), span)),
            "String" => Ok(call_ex(
                name_ex("data_schema_string", span),
                Vec::new(),
                span,
            )),
            "Char" => Ok(call_ex(
                name_ex("data_schema_length", span),
                vec![
                    data_ref_ex(
                        call_ex(name_ex("data_schema_string", span), Vec::new(), span),
                        span,
                    ),
                    ex(ExprKind::Int(1), span),
                    ex(ExprKind::Int(1), span),
                ],
                span,
            )),
            "Unit" => Ok(call_ex(name_ex("data_schema_null", span), Vec::new(), span)),
            _ if data_int_range(n).is_some() => {
                let (lo, hi) = data_int_range(n).unwrap();
                Ok(call_ex(
                    name_ex("data_schema_range", span),
                    vec![
                        data_ref_ex(
                            call_ex(name_ex("data_schema_int", span), Vec::new(), span),
                            span,
                        ),
                        ex(ExprKind::Float(lo as f64), span),
                        ex(ExprKind::Float(hi as f64), span),
                    ],
                    span,
                ))
            }
            _ => Ok(call_ex(
                ex(
                    ExprKind::Qualified(vec![n.clone(), format!("data_{prefix}_schema")]),
                    span,
                ),
                Vec::new(),
                span,
            )),
        },
        TypeExpr::List(inner, _) => Ok(call_ex(
            name_ex("data_schema_array", span),
            vec![data_schema_expr(inner, span, what, prefix)?],
            span,
        )),
        TypeExpr::Option(inner, _) => Ok(call_ex(
            name_ex("data_schema_option", span),
            vec![data_schema_expr(inner, span, what, prefix)?],
            span,
        )),
        TypeExpr::Tuple(elems, _) => {
            let mut schema = call_ex(name_ex("data_schema_tuple", span), Vec::new(), span);
            for (i, elem_ty) in elems.iter().enumerate() {
                schema = call_ex(
                    name_ex("data_schema_field", span),
                    vec![
                        data_ref_ex(schema, span),
                        data_ref_ex(str_ex(&i.to_string(), span), span),
                        data_schema_expr(elem_ty, span, what, prefix)?,
                        ex(ExprKind::Bool(true), span),
                    ],
                    span,
                );
            }
            Ok(schema)
        }
        _ => Err(derive_unsupported(span, "Serialize", what, ty)),
    }
}

fn data_trait_impl(type_name: &str, trait_name: &str, methods: Vec<FnDecl>, span: Span) -> Item {
    Item::Impl(ImplDecl {
        type_name: type_name.to_string(),
        trait_name: Some(trait_name.to_string()),
        span,
        methods,
        companion: false,
        companion_statics: Vec::new(),
        assoc_types: Vec::new(),
        type_args: Vec::new(),
        type_arg_bounds: Vec::new(),
        trait_args: Vec::new(),
    })
}

fn data_name_version_schema_methods(
    type_name: &str,
    prefix: &str,
    schema: Expr,
    span: Span,
) -> Vec<FnDecl> {
    vec![
        derive_method(
            &format!("data_{prefix}_name"),
            Vec::new(),
            named_ty("String", span),
            str_ex(type_name, span),
            span,
        ),
        derive_method(
            &format!("data_{prefix}_version"),
            Vec::new(),
            named_ty("Int", span),
            ex(ExprKind::Int(1), span),
            span,
        ),
        derive_method(
            &format!("data_{prefix}_schema"),
            Vec::new(),
            named_ty("DataSchema", span),
            schema,
            span,
        ),
    ]
}

fn data_struct_schema(decl: &StructDecl, span: Span, prefix: &str) -> PResult<Expr> {
    let mut schema = call_ex(
        name_ex("data_schema_object", span),
        vec![
            data_ref_ex(str_ex(&decl.name, span), span),
            ex(ExprKind::Int(1), span),
        ],
        span,
    );
    for (fname, fty, _) in &decl.fields {
        // Lazy cache fields are derived state, not data
        // (closure 26-a): they never appear in the schema,
        // the encoded form, or the accepted input.
        if fname.starts_with("$lazy$") {
            continue;
        }
        let required = !matches!(fty, TypeExpr::Option(_, _));
        schema = call_ex(
            name_ex("data_schema_field", span),
            vec![
                data_ref_ex(schema, span),
                data_ref_ex(str_ex(fname, span), span),
                data_schema_expr(fty, span, &format!("field `{fname}`"), prefix)?,
                ex(ExprKind::Bool(required), span),
            ],
            span,
        );
    }
    Ok(schema)
}

fn data_derive_struct(decl: &StructDecl, derive: &str, span: Span) -> PResult<Item> {
    let mut counter = 0usize;
    if derive == "Serialize" {
        // match self { Name { f: $f_f, ... } => { build object } }
        let mut stmts = vec![data_let(
            "$out",
            true,
            None,
            call_ex(name_ex("json_object", span), Vec::new(), span),
            span,
        )];
        let mut pattern_fields = Vec::new();
        let has_lazy = decl
            .fields
            .iter()
            .any(|(fname, _, _)| fname.starts_with("$lazy$"));
        for (fname, fty, _) in &decl.fields {
            if fname.starts_with("$lazy$") {
                continue;
            }
            let bind = format!("$f_{fname}");
            pattern_fields.push((fname.clone(), Pattern::Binding(bind.clone())));
            let encoded = data_encode_expr(
                name_ex(&bind, span),
                fty,
                span,
                &format!("field `{fname}`"),
                &mut counter,
            )?;
            stmts.push(Stmt::Expr(call_ex(
                name_ex("json_object_put", span),
                vec![
                    ex(
                        ExprKind::Unary(UnOp::RefMut, Box::new(name_ex("$out", span))),
                        span,
                    ),
                    data_ref_ex(str_ex(fname, span), span),
                    data_try_ex(encoded, span),
                ],
                span,
            )));
        }
        let body = ex(
            ExprKind::Match(
                Box::new(name_ex("self", span)),
                vec![Arm {
                    pattern: Pattern::Struct {
                        name: decl.name.clone(),
                        fields: pattern_fields,
                        rest: has_lazy,
                    },
                    guard: None,
                    body: ArmBody::Block(Block {
                        stmts,
                        tail: Some(Box::new(data_ok_ex(name_ex("$out", span), span))),
                        span,
                    }),
                    span,
                }],
            ),
            span,
        );
        let mut methods = vec![derive_method(
            "data_encode",
            vec![("self".to_string(), named_ty("Self", span), span)],
            data_result_ty(named_ty("Json", span), span),
            body,
            span,
        )];
        methods.extend(data_name_version_schema_methods(
            &decl.name,
            "encode",
            data_struct_schema(decl, span, "encode")?,
            span,
        ));
        Ok(data_trait_impl(&decl.name, "DataEncode", methods, span))
    } else {
        let allowed: Vec<Expr> = decl
            .fields
            .iter()
            .filter(|(fname, _, _)| !fname.starts_with("$lazy$"))
            .map(|(fname, _, _)| str_ex(fname, span))
            .collect();
        let mut stmts = vec![Stmt::Expr(data_try_ex(
            call_ex(
                name_ex("data_object_check", span),
                vec![
                    name_ex("value", span),
                    data_ref_ex(ex(ExprKind::ListLit(allowed), span), span),
                    data_ref_ex(str_ex(&decl.name, span), span),
                ],
                span,
            ),
            span,
        ))];
        let mut fields = Vec::new();
        for (fname, fty, _) in &decl.fields {
            if fname.starts_with("$lazy$") {
                // Reconstructed with an empty cache; the
                // initializer runs on first access.
                fields.push((fname.clone(), ex(ExprKind::ListLit(Vec::new()), span), span));
                continue;
            }
            let local = format!("$f_{fname}");
            let decoded = match fty {
                TypeExpr::Option(inner, _) => {
                    let raw = data_temp(&mut counter, "raw");
                    stmts.push(data_let(
                        &raw,
                        false,
                        None,
                        call_ex(
                            name_ex("data_optional_field", span),
                            vec![
                                name_ex("value", span),
                                data_ref_ex(str_ex(fname, span), span),
                            ],
                            span,
                        ),
                        span,
                    ));
                    let bind = data_temp(&mut counter, "v");
                    let inner_decoded = data_decode_expr(
                        name_ex(&bind, span),
                        inner,
                        span,
                        &format!("field `{fname}`"),
                        &mut counter,
                    )?;
                    ex(
                        ExprKind::Match(
                            Box::new(name_ex(&raw, span)),
                            vec![
                                Arm {
                                    pattern: Pattern::Variant(
                                        "Some".to_string(),
                                        Pattern::bindings(vec![bind]),
                                    ),
                                    guard: None,
                                    body: ArmBody::Expr(data_ok_ty_ex(
                                        call_ex(
                                            ex(
                                                ExprKind::Qualified(vec![
                                                    "Option".to_string(),
                                                    "Some".to_string(),
                                                ]),
                                                span,
                                            ),
                                            vec![data_try_ex(inner_decoded, span)],
                                            span,
                                        ),
                                        fty,
                                        span,
                                    )),
                                    span,
                                },
                                Arm {
                                    pattern: Pattern::Variant("None".to_string(), Vec::new()),
                                    guard: None,
                                    body: ArmBody::Expr(data_ok_ty_ex(
                                        ex(
                                            ExprKind::Qualified(vec![
                                                "Option".to_string(),
                                                "None".to_string(),
                                            ]),
                                            span,
                                        ),
                                        fty,
                                        span,
                                    )),
                                    span,
                                },
                            ],
                        ),
                        span,
                    )
                }
                _ => {
                    let raw = data_temp(&mut counter, "raw");
                    stmts.push(data_let(
                        &raw,
                        false,
                        None,
                        data_try_ex(
                            call_ex(
                                name_ex("data_required_field", span),
                                vec![
                                    name_ex("value", span),
                                    data_ref_ex(str_ex(fname, span), span),
                                    data_ref_ex(str_ex(&decl.name, span), span),
                                ],
                                span,
                            ),
                            span,
                        ),
                        span,
                    ));
                    data_decode_expr(
                        name_ex(&raw, span),
                        fty,
                        span,
                        &format!("field `{fname}`"),
                        &mut counter,
                    )?
                }
            };
            // Wrap errors with the field name.
            let wrapped = ex(
                ExprKind::Match(
                    Box::new(decoded),
                    vec![
                        Arm {
                            pattern: Pattern::Variant(
                                "Ok".to_string(),
                                Pattern::bindings(vec![format!("$ok{}", counter)]),
                            ),
                            guard: None,
                            body: ArmBody::Expr(name_ex(&format!("$ok{}", counter), span)),
                            span,
                        },
                        Arm {
                            pattern: Pattern::Variant(
                                "Err".to_string(),
                                Pattern::bindings(vec![format!("$err{}", counter)]),
                            ),
                            guard: None,
                            body: ArmBody::Block(Block {
                                stmts: vec![Stmt::Return(
                                    Some(data_err_ex(
                                        call_ex(
                                            name_ex("data_field_error", span),
                                            vec![
                                                data_ref_ex(str_ex(fname, span), span),
                                                name_ex(&format!("$err{}", counter), span),
                                            ],
                                            span,
                                        ),
                                        span,
                                    )),
                                    span,
                                )],
                                tail: None,
                                span,
                            }),
                            span,
                        },
                    ],
                ),
                span,
            );
            stmts.push(data_let(&local, false, Some(fty.clone()), wrapped, span));
            fields.push((fname.clone(), name_ex(&local, span), span));
        }
        let body = data_block(
            stmts,
            data_ok_ty_ex(
                ex(ExprKind::StructLit(decl.name.clone(), fields), span),
                &named_ty("Self", span),
                span,
            ),
            span,
        );
        let mut methods = vec![derive_method(
            "data_decode",
            vec![(
                "value".to_string(),
                TypeExpr::Ref(false, Box::new(named_ty("Json", span)), span),
                span,
            )],
            data_result_ty(named_ty("Self", span), span),
            body,
            span,
        )];
        methods.extend(data_name_version_schema_methods(
            &decl.name,
            "decode",
            data_struct_schema(decl, span, "decode")?,
            span,
        ));
        Ok(data_trait_impl(&decl.name, "DataDecode", methods, span))
    }
}

fn data_enum_schema(decl: &EnumDecl, span: Span, prefix: &str) -> PResult<Expr> {
    let mut schema = call_ex(
        name_ex("data_schema_enum", span),
        vec![
            data_ref_ex(str_ex(&decl.name, span), span),
            ex(ExprKind::Int(1), span),
        ],
        span,
    );
    for (vname, payload, _) in &decl.variants {
        if payload.is_empty() {
            schema = call_ex(
                name_ex("data_schema_unit_variant", span),
                vec![
                    data_ref_ex(schema, span),
                    data_ref_ex(str_ex(vname, span), span),
                ],
                span,
            );
        } else {
            let payload_schema = if payload.len() == 1 {
                data_schema_expr(
                    &payload[0],
                    span,
                    &format!("variant `{vname}` payload"),
                    prefix,
                )?
            } else {
                data_schema_expr(
                    &TypeExpr::Tuple(payload.clone(), span),
                    span,
                    &format!("variant `{vname}` payload"),
                    prefix,
                )?
            };
            schema = call_ex(
                name_ex("data_schema_variant", span),
                vec![
                    data_ref_ex(schema, span),
                    data_ref_ex(str_ex(vname, span), span),
                    payload_schema,
                ],
                span,
            );
        }
    }
    Ok(schema)
}

fn data_derive_enum(decl: &EnumDecl, derive: &str, span: Span) -> PResult<Item> {
    let mut counter = 0usize;
    if derive == "Serialize" {
        let mut arms = Vec::new();
        for (vname, payload, _) in &decl.variants {
            let binds: Vec<String> = (0..payload.len()).map(|i| format!("$v{i}")).collect();
            let body = if payload.is_empty() {
                call_ex(
                    name_ex("data_encode_string", span),
                    vec![str_ex(vname, span)],
                    span,
                )
            } else if payload.len() == 1 {
                let encoded = data_encode_expr(
                    name_ex(&binds[0], span),
                    &payload[0],
                    span,
                    &format!("variant `{vname}` payload"),
                    &mut counter,
                )?;
                data_block(
                    vec![
                        data_let(
                            "$out",
                            true,
                            None,
                            call_ex(name_ex("json_object", span), Vec::new(), span),
                            span,
                        ),
                        Stmt::Expr(call_ex(
                            name_ex("json_object_put", span),
                            vec![
                                ex(
                                    ExprKind::Unary(UnOp::RefMut, Box::new(name_ex("$out", span))),
                                    span,
                                ),
                                data_ref_ex(str_ex(vname, span), span),
                                data_try_ex(encoded, span),
                            ],
                            span,
                        )),
                    ],
                    data_ok_ex(name_ex("$out", span), span),
                    span,
                )
            } else {
                let encoded = data_encode_expr(
                    ex(
                        ExprKind::TupleLit(binds.iter().map(|b| name_ex(b, span)).collect()),
                        span,
                    ),
                    &TypeExpr::Tuple(payload.clone(), span),
                    span,
                    &format!("variant `{vname}` payload"),
                    &mut counter,
                )?;
                data_block(
                    vec![
                        data_let(
                            "$out",
                            true,
                            None,
                            call_ex(name_ex("json_object", span), Vec::new(), span),
                            span,
                        ),
                        Stmt::Expr(call_ex(
                            name_ex("json_object_put", span),
                            vec![
                                ex(
                                    ExprKind::Unary(UnOp::RefMut, Box::new(name_ex("$out", span))),
                                    span,
                                ),
                                data_ref_ex(str_ex(vname, span), span),
                                data_try_ex(encoded, span),
                            ],
                            span,
                        )),
                    ],
                    data_ok_ex(name_ex("$out", span), span),
                    span,
                )
            };
            arms.push(Arm {
                pattern: Pattern::Variant(vname.clone(), Pattern::bindings(binds)),
                guard: None,
                body: ArmBody::Expr(body),
                span,
            });
        }
        let body = ex(ExprKind::Match(Box::new(name_ex("self", span)), arms), span);
        let mut methods = vec![derive_method(
            "data_encode",
            vec![("self".to_string(), named_ty("Self", span), span)],
            data_result_ty(named_ty("Json", span), span),
            body,
            span,
        )];
        methods.extend(data_name_version_schema_methods(
            &decl.name,
            "encode",
            data_enum_schema(decl, span, "encode")?,
            span,
        ));
        Ok(data_trait_impl(&decl.name, "DataEncode", methods, span))
    } else {
        // if string: unit variant by name; else if single-key
        // object: payload variant. Everything else is Err.
        let mut stmts: Vec<Stmt> = Vec::new();
        let mut unit_checks: Vec<Stmt> = Vec::new();
        for (vname, payload, _) in &decl.variants {
            if payload.is_empty() {
                unit_checks.push(Stmt::If {
                    cond: ex(
                        ExprKind::Binary(
                            BinOp::Eq,
                            Box::new(name_ex("$name", span)),
                            Box::new(str_ex(vname, span)),
                        ),
                        span,
                    ),
                    then: Block {
                        stmts: vec![Stmt::Return(
                            Some(data_ok_ty_ex(
                                ex(
                                    ExprKind::Qualified(vec![decl.name.clone(), vname.clone()]),
                                    span,
                                ),
                                &named_ty("Self", span),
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
            Some(data_err_ex(
                concat_ex(
                    vec![
                        str_ex(&format!("{}: unknown variant: ", decl.name), span),
                        name_ex("$name", span),
                    ],
                    span,
                ),
                span,
            )),
            span,
        ));
        stmts.push(Stmt::If {
            cond: ex(
                ExprKind::Binary(
                    BinOp::Eq,
                    Box::new(field_ex(name_ex("value", span), "kind", span)),
                    Box::new(name_ex("JSON_STRING", span)),
                ),
                span,
            ),
            then: Block {
                stmts: {
                    let mut inner = vec![data_let(
                        "$name",
                        false,
                        None,
                        data_try_ex(
                            call_ex(
                                name_ex("data_decode_string", span),
                                vec![name_ex("value", span)],
                                span,
                            ),
                            span,
                        ),
                        span,
                    )];
                    inner.extend(unit_checks);
                    inner
                },
                tail: None,
                span,
            },
            els: None,
            span,
        });
        let payload_names: Vec<Expr> = decl
            .variants
            .iter()
            .filter(|(_, payload, _)| !payload.is_empty())
            .map(|(vname, _, _)| str_ex(vname, span))
            .collect();
        stmts.push(Stmt::Expr(data_try_ex(
            call_ex(
                name_ex("data_object_check", span),
                vec![
                    name_ex("value", span),
                    data_ref_ex(ex(ExprKind::ListLit(payload_names), span), span),
                    data_ref_ex(str_ex(&decl.name, span), span),
                ],
                span,
            ),
            span,
        )));
        stmts.push(Stmt::If {
            cond: ex(
                ExprKind::Binary(
                    BinOp::NotEq,
                    Box::new(method_ex(
                        field_ex(name_ex("value", span), "keys", span),
                        "len",
                        Vec::new(),
                        span,
                    )),
                    Box::new(ex(ExprKind::Int(1), span)),
                ),
                span,
            ),
            then: Block {
                stmts: vec![Stmt::Return(
                    Some(data_err_ex(
                        str_ex(
                            &format!("{}: expected a single variant key", decl.name),
                            span,
                        ),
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
        for (vname, payload, _) in &decl.variants {
            if payload.is_empty() {
                continue;
            }
            let raw = data_temp(&mut counter, "raw");
            let decoded = if payload.len() == 1 {
                let one = data_decode_expr(
                    name_ex(&raw, span),
                    &payload[0],
                    span,
                    &format!("variant `{vname}` payload"),
                    &mut counter,
                )?;
                call_ex(
                    ex(
                        ExprKind::Qualified(vec![decl.name.clone(), vname.clone()]),
                        span,
                    ),
                    vec![data_try_ex(one, span)],
                    span,
                )
            } else {
                let tuple_ty = TypeExpr::Tuple(payload.clone(), span);
                let tuple_local = data_temp(&mut counter, "tuple");
                let decoded_tuple = data_decode_expr(
                    name_ex(&raw, span),
                    &tuple_ty,
                    span,
                    &format!("variant `{vname}` payload"),
                    &mut counter,
                )?;
                let args: Vec<Expr> = (0..payload.len())
                    .map(|i| field_ex(name_ex(&tuple_local, span), &i.to_string(), span))
                    .collect();
                // Block: let $tuple = decode(...)?; Variant($tuple.0, ...)
                data_block(
                    vec![data_let(
                        &tuple_local,
                        false,
                        Some(tuple_ty),
                        data_try_ex(decoded_tuple, span),
                        span,
                    )],
                    call_ex(
                        ex(
                            ExprKind::Qualified(vec![decl.name.clone(), vname.clone()]),
                            span,
                        ),
                        args,
                        span,
                    ),
                    span,
                )
            };
            stmts.push(Stmt::If {
                cond: call_ex(
                    name_ex("json_object_has", span),
                    vec![
                        name_ex("value", span),
                        data_ref_ex(str_ex(vname, span), span),
                    ],
                    span,
                ),
                then: Block {
                    stmts: vec![
                        data_let(
                            &raw,
                            false,
                            None,
                            data_try_ex(
                                call_ex(
                                    name_ex("data_required_field", span),
                                    vec![
                                        name_ex("value", span),
                                        data_ref_ex(str_ex(vname, span), span),
                                        data_ref_ex(str_ex(&decl.name, span), span),
                                    ],
                                    span,
                                ),
                                span,
                            ),
                            span,
                        ),
                        Stmt::Return(
                            Some(data_ok_ty_ex(decoded, &named_ty("Self", span), span)),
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
        let body = data_block(
            stmts,
            data_err_ex(
                str_ex(&format!("{}: unknown variant", decl.name), span),
                span,
            ),
            span,
        );
        let mut methods = vec![derive_method(
            "data_decode",
            vec![(
                "value".to_string(),
                TypeExpr::Ref(false, Box::new(named_ty("Json", span)), span),
                span,
            )],
            data_result_ty(named_ty("Self", span), span),
            body,
            span,
        )];
        methods.extend(data_name_version_schema_methods(
            &decl.name,
            "decode",
            data_enum_schema(decl, span, "decode")?,
            span,
        ));
        Ok(data_trait_impl(&decl.name, "DataDecode", methods, span))
    }
}

fn derive_items_struct(decl: &StructDecl, anns: &[Annotation]) -> PResult<Vec<Item>> {
    let names = derive_names(anns, &format!("struct `{}`", decl.name))?;
    if names.is_empty() {
        return Ok(Vec::new());
    }
    if !decl.type_params.is_empty() {
        return Err(Diagnostic::new(
            decl.span,
            "E205",
            format!(
                "`@derive` is not supported on generic struct `{}`; write the methods manually",
                decl.name
            ),
        ));
    }
    let span = decl.span;
    let mut methods = Vec::new();
    let mut items = Vec::new();
    for derive in &names {
        match derive.as_str() {
            "Serialize" | "Deserialize" => {
                items.push(data_derive_struct(decl, derive, span)?);
            }
            "Debug" => {
                let mut parts = vec![str_ex(&format!("{} {{ ", decl.name), span)];
                for (i, (fname, fty, _)) in decl.fields.iter().enumerate() {
                    if i > 0 {
                        parts.push(str_ex(", ", span));
                    }
                    parts.push(str_ex(&format!("{fname}: "), span));
                    parts.push(debug_value(
                        field_ex(name_ex("self", span), fname, span),
                        fty,
                        span,
                        &format!("field `{fname}`"),
                        0,
                    )?);
                }
                if decl.fields.is_empty() {
                    parts = vec![str_ex(&format!("{} {{ }}", decl.name), span)];
                } else {
                    parts.push(str_ex(" }", span));
                }
                methods.push(derive_method(
                    "debug",
                    vec![("self".to_string(), self_ref_ty(span), span)],
                    named_ty("String", span),
                    concat_ex(parts, span),
                    span,
                ));
            }
            "Eq" => {
                let mut body = ex(ExprKind::Bool(true), span);
                for (fname, fty, _) in &decl.fields {
                    let cmp = eq_value(
                        field_ex(name_ex("self", span), fname, span),
                        field_ex(name_ex("other", span), fname, span),
                        fty,
                        span,
                        &format!("field `{fname}`"),
                        0,
                    )?;
                    body = ex(
                        ExprKind::Binary(BinOp::And, Box::new(body), Box::new(cmp)),
                        span,
                    );
                }
                methods.push(derive_method(
                    "eq",
                    vec![
                        ("self".to_string(), self_ref_ty(span), span),
                        ("other".to_string(), self_ref_ty(span), span),
                    ],
                    named_ty("Bool", span),
                    body,
                    span,
                ));
            }
            "Clone" => {
                let mut fields = Vec::new();
                for (fname, fty, _) in &decl.fields {
                    let value = clone_value(
                        field_ex(name_ex("self", span), fname, span),
                        fty,
                        span,
                        &format!("field `{fname}`"),
                        0,
                    )?;
                    fields.push((fname.clone(), value, span));
                }
                methods.push(derive_method(
                    "clone",
                    vec![("self".to_string(), self_ref_ty(span), span)],
                    named_ty("Self", span),
                    ex(ExprKind::StructLit(decl.name.clone(), fields), span),
                    span,
                ));
            }
            "Ord" => {
                let mut cmps = Vec::new();
                for (fname, fty, _) in &decl.fields {
                    if fname.starts_with("$lazy$") {
                        continue;
                    }
                    cmps.push(cmp_value(
                        field_ex(name_ex("self", span), fname, span),
                        field_ex(name_ex("other", span), fname, span),
                        fty,
                        span,
                        &format!("field `{fname}`"),
                        0,
                    )?);
                }
                methods.push(derive_method(
                    "cmp",
                    vec![
                        ("self".to_string(), self_ref_ty(span), span),
                        ("other".to_string(), self_ref_ty(span), span),
                    ],
                    named_ty("Int", span),
                    cmp_chain(cmps, span, 0),
                    span,
                ));
            }
            "Hash" => {
                let mut parts = Vec::new();
                for (fname, fty, _) in &decl.fields {
                    if fname.starts_with("$lazy$") {
                        continue;
                    }
                    parts.push(hash_value(
                        field_ex(name_ex("self", span), fname, span),
                        fty,
                        span,
                        &format!("field `{fname}`"),
                        0,
                    )?);
                }
                methods.push(derive_method(
                    "hash",
                    vec![("self".to_string(), self_ref_ty(span), span)],
                    named_ty("Int", span),
                    hash_fold(parts, span, 0),
                    span,
                ));
            }
            "Default" => {
                let mut fields = Vec::new();
                for (fname, fty, _) in &decl.fields {
                    let value = default_value(fty, span, &format!("field `{fname}`"))?;
                    fields.push((fname.clone(), value, span));
                }
                methods.push(derive_method(
                    "default",
                    Vec::new(),
                    named_ty("Self", span),
                    ex(ExprKind::StructLit(decl.name.clone(), fields), span),
                    span,
                ));
            }
            _ => unreachable!(),
        }
    }
    if !methods.is_empty() {
        items.push(derive_impl(&decl.name, methods, span));
    }
    Ok(items)
}

fn derive_items_enum(decl: &EnumDecl, anns: &[Annotation]) -> PResult<Vec<Item>> {
    let names = derive_names(anns, &format!("enum `{}`", decl.name))?;
    if names.is_empty() {
        return Ok(Vec::new());
    }
    if !decl.type_params.is_empty() {
        return Err(Diagnostic::new(
            decl.span,
            "E205",
            format!(
                "`@derive` is not supported on generic enum `{}`; write the methods manually",
                decl.name
            ),
        ));
    }
    let span = decl.span;
    // Closure57-a: payload bindings come out of a borrowed
    // scrutinee as `&T`; Debug/Eq/Clone recurse through
    // debug_value/eq_value/clone_value, so heap payloads
    // (String, List, Option, struct, Array, ...) derive like
    // struct fields. Unsupported payloads (fn/dyn/ref) still
    // draw the clean E205 from those helpers.
    let bindings = |payload: &[TypeExpr], prefix: &str| -> Vec<String> {
        (0..payload.len())
            .map(|i| format!("${prefix}{i}"))
            .collect()
    };
    let mut methods = Vec::new();
    let mut items = Vec::new();
    for derive in &names {
        match derive.as_str() {
            "Serialize" | "Deserialize" => {
                items.push(data_derive_enum(decl, derive, span)?);
            }
            "Debug" => {
                let mut arms = Vec::new();
                for (vname, payload, _) in &decl.variants {
                    let binds = bindings(payload, "v");
                    let body = if payload.is_empty() {
                        str_ex(vname, span)
                    } else {
                        let mut parts = vec![str_ex(&format!("{vname}("), span)];
                        for (i, bind) in binds.iter().enumerate() {
                            if i > 0 {
                                parts.push(str_ex(", ", span));
                            }
                            parts.push(debug_value(
                                name_ex(bind, span),
                                &payload[i],
                                span,
                                &format!("variant `{vname}` payload"),
                                0,
                            )?);
                        }
                        parts.push(str_ex(")", span));
                        concat_ex(parts, span)
                    };
                    arms.push(Arm {
                        pattern: Pattern::Variant(vname.clone(), Pattern::bindings(binds)),
                        guard: None,
                        body: ArmBody::Expr(body),
                        span,
                    });
                }
                methods.push(derive_method(
                    "debug",
                    vec![("self".to_string(), self_ref_ty(span), span)],
                    named_ty("String", span),
                    ex(ExprKind::Match(Box::new(name_ex("self", span)), arms), span),
                    span,
                ));
            }
            "Eq" => {
                let mut arms = Vec::new();
                for (vname, payload, _) in &decl.variants {
                    let binds = bindings(payload, "a");
                    let mut cmp = ex(ExprKind::Bool(true), span);
                    for (i, pty) in payload.iter().enumerate() {
                        let one = eq_value(
                            name_ex(&format!("$a{i}"), span),
                            name_ex(&format!("$b{i}"), span),
                            pty,
                            span,
                            &format!("variant `{vname}` payload"),
                            0,
                        )?;
                        cmp = ex(
                            ExprKind::Binary(BinOp::And, Box::new(cmp), Box::new(one)),
                            span,
                        );
                    }
                    let inner = ex(
                        ExprKind::Match(
                            Box::new(name_ex("other", span)),
                            vec![
                                Arm {
                                    pattern: Pattern::Variant(
                                        vname.clone(),
                                        Pattern::bindings(bindings(payload, "b")),
                                    ),
                                    guard: None,
                                    body: ArmBody::Expr(cmp),
                                    span,
                                },
                                Arm {
                                    pattern: Pattern::Wildcard,
                                    guard: None,
                                    body: ArmBody::Expr(ex(ExprKind::Bool(false), span)),
                                    span,
                                },
                            ],
                        ),
                        span,
                    );
                    arms.push(Arm {
                        pattern: Pattern::Variant(vname.clone(), Pattern::bindings(binds)),
                        guard: None,
                        body: ArmBody::Expr(inner),
                        span,
                    });
                }
                methods.push(derive_method(
                    "eq",
                    vec![
                        ("self".to_string(), self_ref_ty(span), span),
                        ("other".to_string(), self_ref_ty(span), span),
                    ],
                    named_ty("Bool", span),
                    ex(ExprKind::Match(Box::new(name_ex("self", span)), arms), span),
                    span,
                ));
            }
            "Clone" => {
                let mut arms = Vec::new();
                for (vname, payload, _) in &decl.variants {
                    let binds = bindings(payload, "v");
                    // Closure50-a: a non-Copy payload binds as
                    // `&T` through `&Self`; clone it instead of
                    // storing the borrow (Int128/UInt128, and
                    // equally String/List/struct payloads).
                    // Payload types clone_value does not support
                    // keep the old direct binding.
                    let args = binds
                        .iter()
                        .zip(payload.iter())
                        .map(|(b, ty)| {
                            clone_value(
                                name_ex(b, span),
                                ty,
                                span,
                                &format!("variant `{vname}` payload"),
                                0,
                            )
                            .unwrap_or_else(|_| name_ex(b, span))
                        })
                        .collect();
                    let body = call_ex(
                        ex(
                            ExprKind::Qualified(vec![decl.name.clone(), vname.clone()]),
                            span,
                        ),
                        args,
                        span,
                    );
                    arms.push(Arm {
                        pattern: Pattern::Variant(vname.clone(), Pattern::bindings(binds)),
                        guard: None,
                        body: ArmBody::Expr(body),
                        span,
                    });
                }
                methods.push(derive_method(
                    "clone",
                    vec![("self".to_string(), self_ref_ty(span), span)],
                    named_ty("Self", span),
                    ex(ExprKind::Match(Box::new(name_ex("self", span)), arms), span),
                    span,
                ));
            }
            "Ord" => {
                // Variant declaration order first, then
                // payload lexicographic: the full matrix
                // of self/other variants.
                let mut arms = Vec::new();
                for (idx, (vname, payload, _)) in decl.variants.iter().enumerate() {
                    let binds = bindings(payload, "a");
                    let mut inner_arms = Vec::new();
                    for (oidx, (oname, opayload, _)) in decl.variants.iter().enumerate() {
                        let body = if oidx == idx {
                            let mut cmps = Vec::new();
                            for (i, pty) in payload.iter().enumerate() {
                                cmps.push(cmp_value(
                                    name_ex(&format!("$a{i}"), span),
                                    name_ex(&format!("$b{i}"), span),
                                    pty,
                                    span,
                                    &format!("variant `{vname}` payload"),
                                    0,
                                )?);
                            }
                            cmp_chain(cmps, span, 0)
                        } else if idx < oidx {
                            ord_int(-1, span)
                        } else {
                            ord_int(1, span)
                        };
                        inner_arms.push(Arm {
                            pattern: Pattern::Variant(
                                oname.clone(),
                                Pattern::bindings(bindings(opayload, "b")),
                            ),
                            guard: None,
                            body: ArmBody::Expr(body),
                            span,
                        });
                    }
                    let inner = ex(
                        ExprKind::Match(Box::new(name_ex("other", span)), inner_arms),
                        span,
                    );
                    arms.push(Arm {
                        pattern: Pattern::Variant(vname.clone(), Pattern::bindings(binds)),
                        guard: None,
                        body: ArmBody::Expr(inner),
                        span,
                    });
                }
                methods.push(derive_method(
                    "cmp",
                    vec![
                        ("self".to_string(), self_ref_ty(span), span),
                        ("other".to_string(), self_ref_ty(span), span),
                    ],
                    named_ty("Int", span),
                    ex(ExprKind::Match(Box::new(name_ex("self", span)), arms), span),
                    span,
                ));
            }
            "Hash" => {
                let mut arms = Vec::new();
                for (idx, (vname, payload, _)) in decl.variants.iter().enumerate() {
                    let binds = bindings(payload, "v");
                    let mut parts = vec![ord_int(idx as i64, span)];
                    for (i, pty) in payload.iter().enumerate() {
                        parts.push(hash_value(
                            name_ex(&format!("$v{i}"), span),
                            pty,
                            span,
                            &format!("variant `{vname}` payload"),
                            0,
                        )?);
                    }
                    arms.push(Arm {
                        pattern: Pattern::Variant(vname.clone(), Pattern::bindings(binds)),
                        guard: None,
                        body: ArmBody::Expr(hash_fold(parts, span, 0)),
                        span,
                    });
                }
                methods.push(derive_method(
                    "hash",
                    vec![("self".to_string(), self_ref_ty(span), span)],
                    named_ty("Int", span),
                    ex(ExprKind::Match(Box::new(name_ex("self", span)), arms), span),
                    span,
                ));
            }
            "Default" => {
                // The first variant, with zero payload values.
                let (vname, payload, _) = &decl.variants[0];
                let mut args = Vec::new();
                for ty in payload {
                    args.push(default_value(
                        ty,
                        span,
                        &format!("variant `{vname}` payload"),
                    )?);
                }
                methods.push(derive_method(
                    "default",
                    Vec::new(),
                    named_ty("Self", span),
                    call_ex(
                        ex(
                            ExprKind::Qualified(vec![decl.name.clone(), vname.clone()]),
                            span,
                        ),
                        args,
                        span,
                    ),
                    span,
                ));
            }
            _ => unreachable!(),
        }
    }
    if !methods.is_empty() {
        items.push(derive_impl(&decl.name, methods, span));
    }
    Ok(items)
}

// ---- AST walker (post-order: children first, then the node) ----

fn map_items(items: &mut [Item], f: &mut dyn FnMut(&mut Expr) -> PResult<()>) -> PResult<()> {
    for item in items {
        match item {
            Item::Fn(decl) => map_block(&mut decl.body, f)?,
            Item::Impl(decl) => {
                for method in &mut decl.methods {
                    map_block(&mut method.body, f)?;
                }
            }
            Item::Const(decl) => map_expr(&mut decl.value, f)?,
            // Closure55-a: a trait default method's body and
            // contract clauses expand (macros, named/default
            // arguments) exactly like an impl method's, in
            // the file that declares the trait.
            Item::Trait(decl) => {
                for method in &mut decl.methods {
                    for clause in method.requires.iter_mut().chain(method.ensures.iter_mut()) {
                        map_expr(clause, f)?;
                    }
                    if let Some(body) = &mut method.body {
                        map_block(body, f)?;
                    }
                }
            }
            Item::Class(decl) => {
                for field in &mut decl.fields {
                    if let Some(default) = &mut field.default {
                        map_expr(default, f)?;
                    }
                }
                for method in &mut decl.methods {
                    if !method.is_abstract {
                        map_block(&mut method.decl.body, f)?;
                    }
                }
            }
            _ => {}
        }
    }
    Ok(())
}

fn map_block(block: &mut Block, f: &mut dyn FnMut(&mut Expr) -> PResult<()>) -> PResult<()> {
    for stmt in &mut block.stmts {
        map_stmt(stmt, f)?;
    }
    if let Some(tail) = &mut block.tail {
        map_expr(tail, f)?;
    }
    Ok(())
}

fn map_stmt(stmt: &mut Stmt, f: &mut dyn FnMut(&mut Expr) -> PResult<()>) -> PResult<()> {
    match stmt {
        Stmt::Let { value, .. } | Stmt::LetTuple { value, .. } => map_expr(value, f),
        Stmt::Assign { place, value, .. } => {
            map_expr(place, f)?;
            map_expr(value, f)
        }
        Stmt::Return(Some(e), _) => map_expr(e, f),
        Stmt::Return(None, _) | Stmt::Break(_, _) | Stmt::Continue(_, _) => Ok(()),
        Stmt::If {
            cond, then, els, ..
        } => {
            map_expr(cond, f)?;
            map_block(then, f)?;
            match els {
                Some(els) => match &mut **els {
                    StmtOrBlock::Block(b) => map_block(b, f),
                    StmtOrBlock::If(s) => map_stmt(s, f),
                },
                None => Ok(()),
            }
        }
        Stmt::While { cond, body, .. } => {
            map_expr(cond, f)?;
            map_block(body, f)
        }
        Stmt::For { from, to, body, .. } => {
            map_expr(from, f)?;
            map_expr(to, f)?;
            map_block(body, f)
        }
        Stmt::ForEach { iter, body, .. } => {
            map_expr(iter, f)?;
            map_block(body, f)
        }
        Stmt::Expr(e) => map_expr(e, f),
        Stmt::GuardLet { value, els, .. } => {
            map_expr(value, f)?;
            map_block(els, f)
        }
        Stmt::IfLet {
            segs, then, els, ..
        } => {
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, scrut, _) => map_expr(scrut, f)?,
                    LetChainSeg::Cond(cond) => map_expr(cond, f)?,
                }
            }
            map_block(then, f)?;
            match els {
                Some(e) => match &mut **e {
                    StmtOrBlock::Block(b) => map_block(b, f),
                    StmtOrBlock::If(st) => map_stmt(st, f),
                },
                None => Ok(()),
            }
        }
        Stmt::WhileLet { segs, body, .. } => {
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, scrut, _) => map_expr(scrut, f)?,
                    LetChainSeg::Cond(cond) => map_expr(cond, f)?,
                }
            }
            map_block(body, f)
        }
        Stmt::LetPattern { value, els, .. } => {
            map_expr(value, f)?;
            match els {
                Some(b) => map_block(b, f),
                None => Ok(()),
            }
        }
        Stmt::LocalFn(decl) => map_block(&mut decl.body, f),
    }
}

fn map_expr(e: &mut Expr, f: &mut dyn FnMut(&mut Expr) -> PResult<()>) -> PResult<()> {
    match &mut e.kind {
        ExprKind::Unary(_, inner)
        | ExprKind::Try(inner)
        | ExprKind::Await(inner)
        | ExprKind::Yield(inner)
        | ExprKind::YieldFrom(inner)
        | ExprKind::DeferExpr(inner)
        | ExprKind::NamedArg(_, inner)
        | ExprKind::Spread(inner)
        | ExprKind::Field(inner, _) => map_expr(inner, f)?,
        ExprKind::MacroCall(_, args) => {
            for arg in args {
                map_expr(arg, f)?;
            }
        }
        ExprKind::Binary(_, a, b) | ExprKind::Index(a, b) => {
            map_expr(a, f)?;
            map_expr(b, f)?;
        }
        ExprKind::Call(callee, args) => {
            map_expr(callee, f)?;
            for arg in args {
                map_expr(arg, f)?;
            }
        }
        ExprKind::GenericCall(_, _, args) => {
            for arg in args {
                map_expr(arg, f)?;
            }
        }
        ExprKind::StructLit(_, fields) => {
            for (_, value, _) in fields {
                map_expr(value, f)?;
            }
        }
        ExprKind::ListLit(items) | ExprKind::TupleLit(items) => {
            for item in items {
                map_expr(item, f)?;
            }
        }
        ExprKind::Lambda { body, .. } | ExprKind::AsyncLambda { body, .. } => map_expr(body, f)?,
        ExprKind::If(cond, then, els) => {
            map_expr(cond, f)?;
            map_block(then, f)?;
            map_block(els, f)?;
        }
        ExprKind::Match(scrutinee, arms) => {
            map_expr(scrutinee, f)?;
            for arm in arms {
                if let Some(guard) = &mut arm.guard {
                    map_expr(guard, f)?;
                }
                match &mut arm.body {
                    ArmBody::Expr(body) => map_expr(body, f)?,
                    ArmBody::Block(body) => map_block(body, f)?,
                }
            }
        }
        ExprKind::Block(block) | ExprKind::Defer(block) => map_block(block, f)?,
        ExprKind::Select(arms) => {
            for arm in arms {
                match &mut arm.kind {
                    SelectArmKind::Recv { channel, .. } => map_expr(channel, f)?,
                    SelectArmKind::Send { channel, value, .. } => {
                        map_expr(channel, f)?;
                        map_expr(value, f)?;
                    }
                    SelectArmKind::Timeout(ms) => map_expr(ms, f)?,
                    SelectArmKind::Default => {}
                }
                map_block(&mut arm.body, f)?;
            }
        }
        ExprKind::Guard { cond, els } => {
            map_expr(cond, f)?;
            map_block(els, f)?;
        }
        ExprKind::Int(_)
        | ExprKind::Float(_)
        | ExprKind::Num(_)
        | ExprKind::Str(_)
        | ExprKind::Bool(_)
        | ExprKind::Name(_)
        | ExprKind::Qualified(_) => {}
        ExprKind::SafeNav(inner, _, args) => {
            map_expr(inner, f)?;
            if let Some(args) = args {
                for a in args {
                    map_expr(a, f)?;
                }
            }
        }
        ExprKind::Coalesce(a, b) | ExprKind::Pipeline(a, b) => {
            map_expr(a, f)?;
            map_expr(b, f)?;
        }
        ExprKind::When(scrut, arms) => {
            map_expr(scrut, f)?;
            for arm in arms {
                if let Some(g) = &mut arm.guard {
                    map_expr(g, f)?;
                }
                match &mut arm.body {
                    ArmBody::Expr(e) => map_expr(e, f)?,
                    ArmBody::Block(b) => map_block(b, f)?,
                }
            }
        }
        ExprKind::SpreadList(items) => {
            for i in items {
                map_expr(i, f)?;
            }
        }
        ExprKind::IfLet(segs, then, els) => {
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, scrut, _) => map_expr(scrut, f)?,
                    LetChainSeg::Cond(cond) => map_expr(cond, f)?,
                }
            }
            map_block(then, f)?;
            map_block(els, f)?;
        }
        ExprKind::Interp(segs) => {
            for seg in segs {
                if let InterpSeg::Expr(inner) = seg {
                    map_expr(inner, f)?;
                }
            }
        }
    }
    f(e)
}

// ---- macro substitution with hygiene for template-bound names ----

struct Subst<'a> {
    args: &'a std::collections::HashMap<String, Expr>,
    /// Template-bound name -> fresh name, innermost last.
    renames: Vec<(String, String)>,
    counter: &'a mut usize,
}

impl Subst<'_> {
    fn fresh(&mut self, name: &str) -> String {
        *self.counter += 1;
        format!("$h{}${name}", self.counter)
    }
    fn renamed(&self, name: &str) -> Option<String> {
        self.renames
            .iter()
            .rev()
            .find(|(n, _)| n == name)
            .map(|(_, fresh)| fresh.clone())
    }
    fn bind(&mut self, name: &str) -> String {
        if name == "_" {
            return name.to_string();
        }
        let fresh = self.fresh(name);
        self.renames.push((name.to_string(), fresh.clone()));
        fresh
    }
    /// Loop labels bound in a macro template are hygienic too:
    /// renaming keeps `break outer;` in the template from hitting
    /// a call-site loop that happens to use the same label.
    fn bind_label(&mut self, label: &mut Option<String>) {
        if let Some(name) = label.clone() {
            let fresh = self.fresh(&name);
            self.renames.push((format!("$label${name}"), fresh.clone()));
            *label = Some(fresh);
        }
    }
    fn rename_label_use(&mut self, label: &mut Option<String>) {
        if let Some(name) = label.clone() {
            if let Some(fresh) = self.renamed(&format!("$label${name}")) {
                *label = Some(fresh);
            }
        }
    }

    fn expr(&mut self, e: &mut Expr) {
        if let ExprKind::Name(name) = &e.kind {
            if let Some(fresh) = self.renamed(name) {
                e.kind = ExprKind::Name(fresh);
                return;
            }
            if let Some(arg) = self.args.get(name) {
                let span = e.span;
                *e = arg.clone();
                e.span = span;
                return;
            }
            // A free name in the template resolves at the call site
            // (documented); only template-bound names are hygienic.
            return;
        }
        match &mut e.kind {
            ExprKind::Unary(_, inner)
            | ExprKind::Try(inner)
            | ExprKind::Await(inner)
            | ExprKind::Yield(inner)
            | ExprKind::YieldFrom(inner)
            | ExprKind::DeferExpr(inner)
            | ExprKind::NamedArg(_, inner)
            | ExprKind::Spread(inner)
            | ExprKind::Field(inner, _) => self.expr(inner),
            ExprKind::MacroCall(_, args) => {
                for arg in args {
                    self.expr(arg);
                }
            }
            ExprKind::Binary(_, a, b) | ExprKind::Index(a, b) => {
                self.expr(a);
                self.expr(b);
            }
            ExprKind::Call(callee, args) => {
                self.expr(callee);
                for arg in args {
                    self.expr(arg);
                }
            }
            ExprKind::GenericCall(_, _, args) => {
                for arg in args {
                    self.expr(arg);
                }
            }
            ExprKind::StructLit(_, fields) => {
                for (_, value, _) in fields {
                    self.expr(value);
                }
            }
            ExprKind::ListLit(items) | ExprKind::TupleLit(items) => {
                for item in items {
                    self.expr(item);
                }
            }
            ExprKind::Lambda { params, body, .. } | ExprKind::AsyncLambda { params, body, .. } => {
                let mark = self.renames.len();
                for (pname, _, _) in params.iter_mut() {
                    *pname = self.bind(pname);
                }
                self.expr(body);
                self.renames.truncate(mark);
            }
            ExprKind::If(cond, then, els) => {
                self.expr(cond);
                self.block(then);
                self.block(els);
            }
            ExprKind::Match(scrutinee, arms) => {
                self.expr(scrutinee);
                for arm in arms {
                    let mark = self.renames.len();
                    let mut bound = Vec::new();
                    collect_pattern_bindings(&arm.pattern, &mut bound);
                    for name in &bound {
                        self.bind(name);
                    }
                    rename_pattern(&mut arm.pattern, self);
                    if let Some(guard) = &mut arm.guard {
                        self.expr(guard);
                    }
                    match &mut arm.body {
                        ArmBody::Expr(body) => self.expr(body),
                        ArmBody::Block(body) => self.block(body),
                    }
                    self.renames.truncate(mark);
                }
            }
            ExprKind::Block(block) | ExprKind::Defer(block) => self.block(block),
            ExprKind::Select(arms) => {
                for arm in arms {
                    let mark = self.renames.len();
                    match &mut arm.kind {
                        SelectArmKind::Recv { binding, channel } => {
                            self.expr(channel);
                            if let Some(binding) = binding {
                                *binding = self.bind(binding);
                            }
                        }
                        SelectArmKind::Send {
                            binding,
                            channel,
                            value,
                        } => {
                            self.expr(channel);
                            self.expr(value);
                            if let Some(binding) = binding {
                                *binding = self.bind(binding);
                            }
                        }
                        SelectArmKind::Timeout(ms) => self.expr(ms),
                        SelectArmKind::Default => {}
                    }
                    self.block(&mut arm.body);
                    self.renames.truncate(mark);
                }
            }
            ExprKind::Guard { cond, els } => {
                self.expr(cond);
                self.block(els);
            }
            ExprKind::Int(_)
            | ExprKind::Float(_)
            | ExprKind::Num(_)
            | ExprKind::Str(_)
            | ExprKind::Bool(_)
            | ExprKind::Name(_)
            | ExprKind::Qualified(_) => {}
            ExprKind::SafeNav(inner, _, args) => {
                self.expr(inner);
                if let Some(args) = args {
                    for a in args {
                        self.expr(a);
                    }
                }
            }
            ExprKind::Coalesce(a, b) | ExprKind::Pipeline(a, b) => {
                self.expr(a);
                self.expr(b);
            }
            ExprKind::When(scrut, arms) => {
                self.expr(scrut);
                for arm in arms {
                    if let Some(g) = &mut arm.guard {
                        self.expr(g);
                    }
                    match &mut arm.body {
                        ArmBody::Expr(e) => self.expr(e),
                        ArmBody::Block(b) => self.block(b),
                    }
                }
            }
            ExprKind::SpreadList(items) => {
                for i in items {
                    self.expr(i);
                }
            }
            ExprKind::IfLet(segs, then, els) => {
                for seg in segs {
                    match seg {
                        LetChainSeg::Pattern(_, scrut, _) => self.expr(scrut),
                        LetChainSeg::Cond(cond) => self.expr(cond),
                    }
                }
                self.block(then);
                self.block(els);
            }
            ExprKind::Interp(segs) => {
                for seg in segs {
                    if let InterpSeg::Expr(inner) = seg {
                        self.expr(inner);
                    }
                }
            }
        }
    }

    fn block(&mut self, block: &mut Block) {
        let mark = self.renames.len();
        for stmt in &mut block.stmts {
            self.stmt(stmt);
        }
        if let Some(tail) = &mut block.tail {
            self.expr(tail);
        }
        self.renames.truncate(mark);
    }

    fn stmt(&mut self, stmt: &mut Stmt) {
        match stmt {
            Stmt::Let { name, value, .. } => {
                self.expr(value);
                *name = self.bind(name);
            }
            Stmt::LetTuple { names, value, .. } => {
                self.expr(value);
                for name in names.iter_mut() {
                    *name = self.bind(name);
                }
            }
            Stmt::Assign { place, value, .. } => {
                self.expr(place);
                self.expr(value);
            }
            Stmt::Return(Some(e), _) => self.expr(e),
            Stmt::Return(None, _) => {}
            Stmt::Break(label, _) | Stmt::Continue(label, _) => self.rename_label_use(label),
            Stmt::If {
                cond, then, els, ..
            } => {
                self.expr(cond);
                self.block(then);
                if let Some(els) = els {
                    match &mut **els {
                        StmtOrBlock::Block(b) => self.block(b),
                        StmtOrBlock::If(s) => self.stmt(s),
                    }
                }
            }
            Stmt::While {
                cond, body, label, ..
            } => {
                let mark = self.renames.len();
                self.bind_label(label);
                self.expr(cond);
                self.block(body);
                self.renames.truncate(mark);
            }
            Stmt::For {
                name,
                from,
                to,
                body,
                label,
                ..
            } => {
                let mark = self.renames.len();
                self.bind_label(label);
                self.expr(from);
                self.expr(to);
                *name = self.bind(name);
                self.block(body);
                self.renames.truncate(mark);
            }
            Stmt::ForEach {
                name,
                iter,
                body,
                label,
                ..
            } => {
                let mark = self.renames.len();
                self.bind_label(label);
                self.expr(iter);
                *name = self.bind(name);
                self.block(body);
                self.renames.truncate(mark);
            }
            Stmt::Expr(e) => self.expr(e),
            Stmt::GuardLet {
                name, value, els, ..
            } => {
                self.expr(value);
                *name = self.bind(name);
                self.block(els);
            }
            Stmt::IfLet {
                segs, then, els, ..
            } => {
                for seg in segs {
                    match seg {
                        LetChainSeg::Pattern(_, scrut, _) => self.expr(scrut),
                        LetChainSeg::Cond(cond) => self.expr(cond),
                    }
                }
                self.block(then);
                if let Some(els) = els {
                    match &mut **els {
                        StmtOrBlock::Block(b) => self.block(b),
                        StmtOrBlock::If(st) => self.stmt(st),
                    }
                }
            }
            Stmt::WhileLet {
                segs, body, label, ..
            } => {
                let mark = self.renames.len();
                self.bind_label(label);
                for seg in segs {
                    match seg {
                        LetChainSeg::Pattern(_, scrut, _) => self.expr(scrut),
                        LetChainSeg::Cond(cond) => self.expr(cond),
                    }
                }
                self.block(body);
                self.renames.truncate(mark);
            }
            Stmt::LetPattern { value, els, .. } => {
                self.expr(value);
                if let Some(els) = els {
                    self.block(els);
                }
            }
            Stmt::LocalFn(decl) => {
                self.block(&mut decl.body);
            }
        }
    }
}

/// Can this pattern fail to match some value of its type?
/// Syntactic only: a variant pattern is refutable even for a
/// single-variant enum, and a struct/tuple pattern is
/// irrefutable exactly when every sub-pattern is.
impl Parser {
    /// Refutability for `let ... else`: a struct pattern
    /// naming a class that has a parent is a downcast
    /// pattern and can fail against an ancestor-typed
    /// scrutinee (closure batch 17; the parser knows the
    /// class hierarchy from declarations and the loader
    /// seed, but not the scrutinee type, so an exact-type
    /// scrutinee may leave the `else` dead -- the match
    /// desugaring still type-checks).
    fn pattern_is_refutable(&self, pattern: &Pattern) -> bool {
        match pattern {
            Pattern::Wildcard | Pattern::Binding(_) => false,
            Pattern::Variant(..) | Pattern::Literal(_) | Pattern::Range { .. } => true,
            Pattern::Tuple(pats) => pats.iter().any(|p| self.pattern_is_refutable(p)),
            Pattern::Struct { name, fields, .. } => {
                self.class_parents.contains_key(&name.replace("::", "$"))
                    || fields.iter().any(|(_, sub)| self.pattern_is_refutable(sub))
            }
            Pattern::At(_, inner) => self.pattern_is_refutable(inner),
            // An or-pattern is treated as refutable even if one
            // alternative covers everything (`x | 1`): the binding
            // rules make that form useless anyway.
            Pattern::Or(_) => true,
        }
    }
}

/// Syntactic divergence for a `let ... else` block: does it
/// certainly exit the enclosing scope? Mirrors the checker's
/// `block_diverges`, plus `panic(...)` / `exit(...)` calls
/// (which the checker types as `Never`). A call to a user
/// function that happens to diverge does not count.
fn block_diverges_syntactic(block: &Block) -> bool {
    block.stmts.iter().any(stmt_diverges_syntactic)
        || block
            .tail
            .as_ref()
            .is_some_and(|tail| expr_diverges_syntactic(tail))
}

fn stmt_diverges_syntactic(stmt: &Stmt) -> bool {
    match stmt {
        Stmt::Return(_, _) | Stmt::Break(_, _) | Stmt::Continue(_, _) => true,
        Stmt::If { then, els, .. } => {
            block_diverges_syntactic(then)
                && match els {
                    Some(e) => match &**e {
                        StmtOrBlock::Block(b) => block_diverges_syntactic(b),
                        StmtOrBlock::If(s) => stmt_diverges_syntactic(s),
                    },
                    None => false,
                }
        }
        Stmt::Expr(e) => expr_diverges_syntactic(e),
        _ => false,
    }
}

fn expr_diverges_syntactic(e: &Expr) -> bool {
    match &e.kind {
        ExprKind::Call(callee, _) => {
            matches!(&callee.kind, ExprKind::Name(name) if name == "panic" || name == "exit")
        }
        ExprKind::Match(_, arms) => arms.iter().all(|arm| match &arm.body {
            ArmBody::Block(b) => block_diverges_syntactic(b),
            ArmBody::Expr(body) => expr_diverges_syntactic(body),
        }),
        ExprKind::If(_, then, els) => {
            block_diverges_syntactic(then) && block_diverges_syntactic(els)
        }
        ExprKind::Block(b) => block_diverges_syntactic(b),
        _ => false,
    }
}

fn collect_pattern_bindings(pattern: &Pattern, out: &mut Vec<String>) {
    match pattern {
        Pattern::Binding(name) => {
            if name != "_" && !out.contains(name) {
                out.push(name.clone());
            }
        }
        Pattern::Variant(_, subs) => {
            for sub in subs {
                collect_pattern_bindings(sub, out);
            }
        }
        Pattern::Tuple(pats) | Pattern::Or(pats) => {
            for pat in pats {
                collect_pattern_bindings(pat, out);
            }
        }
        Pattern::At(name, inner) => {
            if name != "_" && !out.contains(name) {
                out.push(name.clone());
            }
            collect_pattern_bindings(inner, out);
        }
        Pattern::Struct { fields, .. } => {
            for (_, sub) in fields {
                collect_pattern_bindings(sub, out);
            }
        }
        Pattern::Wildcard | Pattern::Literal(_) | Pattern::Range { .. } => {}
    }
}

fn rename_pattern(pattern: &mut Pattern, subst: &mut Subst) {
    match pattern {
        Pattern::Binding(name) => {
            if let Some(fresh) = subst.renamed(name) {
                *name = fresh;
            }
        }
        Pattern::Variant(_, subs) => {
            for sub in subs {
                rename_pattern(sub, subst);
            }
        }
        Pattern::Tuple(pats) | Pattern::Or(pats) => {
            for pat in pats {
                rename_pattern(pat, subst);
            }
        }
        Pattern::At(name, inner) => {
            if let Some(fresh) = subst.renamed(name) {
                *name = fresh;
            }
            rename_pattern(inner, subst);
        }
        Pattern::Struct { fields, .. } => {
            for (_, sub) in fields {
                rename_pattern(sub, subst);
            }
        }
        Pattern::Wildcard | Pattern::Literal(_) | Pattern::Range { .. } => {}
    }
}

// ---- expansion driver ----

struct Expander {
    tolerate_unknown_meta: bool,
    macros: std::collections::HashMap<String, MacroDecl>,
    structs: std::collections::HashMap<String, Vec<String>>,
    enums: std::collections::HashMap<String, Vec<String>>,
    /// Closure23r2: type-parameter counts, for
    /// arity-checking a generic instantiation in a
    /// reflection form.
    arities: std::collections::HashMap<String, usize>,
    depth: usize,
    counter: usize,
}

const MAX_MACRO_DEPTH: usize = 64;

impl Expander {
    fn expand_node(&mut self, e: &mut Expr) -> PResult<()> {
        let (name, args) = match &e.kind {
            ExprKind::Call(callee, args) => match &callee.kind {
                ExprKind::Name(name) if name.starts_with("$macro$") => {
                    (name["$macro$".len()..].to_string(), args.clone())
                }
                _ => return Ok(()),
            },
            _ => return Ok(()),
        };
        let span = e.span;
        if args
            .iter()
            .any(|a| matches!(&a.kind, ExprKind::StructLit(n, _) if n == "$named"))
        {
            return Err(Diagnostic::new(
                span,
                "E205",
                format!("named arguments are not supported in `{name}!(...)` invocations"),
            ));
        }
        if REFLECTION_FORMS.contains(&name.as_str()) {
            *e = self.reflection(&name, &args, span)?;
            return Ok(());
        }
        let decl = match self.macros.get(&name) {
            Some(decl) => decl.clone(),
            None if self.tolerate_unknown_meta => {
                // Closure28-c: formatting a file whose
                // import does not resolve; the macro
                // may come from it. Preserve as
                // written (validator result discarded).
                return Ok(());
            }
            None => {
                return Err(Diagnostic::new(
                    span,
                    "E205",
                    format!(
                        "unknown macro `{name}!`; define it in this file with `macro {name}(...) => ...;` or import a file that defines it"
                    ),
                ))
            }
        };
        let fixed = if decl.variadic {
            decl.params.len().saturating_sub(1)
        } else {
            decl.params.len()
        };
        if (decl.variadic && args.len() < fixed) || (!decl.variadic && args.len() != fixed) {
            return Err(Diagnostic::new(
                span,
                "E205",
                if decl.variadic {
                    format!(
                        "macro `{name}!` takes at least {fixed} argument(s) (last parameter is variadic), found {}",
                        args.len()
                    )
                } else {
                    format!(
                        "macro `{name}!` takes {} argument(s), found {}",
                        decl.params.len(),
                        args.len()
                    )
                },
            ));
        }
        if self.depth >= MAX_MACRO_DEPTH {
            return Err(Diagnostic::new(
                span,
                "E205",
                format!(
                    "macro expansion too deep (limit {MAX_MACRO_DEPTH}); macro `{name}!` probably expands to itself"
                ),
            ));
        }
        let mut arg_map: std::collections::HashMap<String, Expr> = decl
            .params
            .iter()
            .take(fixed)
            .cloned()
            .zip(args.iter().cloned())
            .collect();
        if decl.variadic {
            // `rest` substitutes as a list literal of the
            // remaining arguments (possibly empty); a template
            // `f(...rest)` then spreads that literal.
            let rest: Vec<Expr> = args.into_iter().skip(fixed).collect();
            arg_map.insert(
                decl.params[fixed].clone(),
                Expr {
                    kind: ExprKind::ListLit(rest),
                    span,
                },
            );
        }
        let mut template = decl.body.clone();
        // Diagnostics inside an expansion point at the invocation.
        set_expr_spans(&mut template, span);
        {
            let mut subst = Subst {
                args: &arg_map,
                renames: Vec::new(),
                counter: &mut self.counter,
            };
            subst.expr(&mut template);
        }
        *e = template;
        self.depth += 1;
        let result = map_expr(e, &mut |node| self.expand_node(node));
        self.depth -= 1;
        result
    }

    fn reflection(&self, form: &str, args: &[Expr], span: Span) -> PResult<Expr> {
        // Closure24: unwrap the type-argument
        // carrier, expand the reflection form, and
        // re-wrap the result so the checker
        // type-checks the written type arguments.
        if let Some(Expr {
            kind: ExprKind::GenericCall(name, type_args, inner),
            ..
        }) = args.first()
        {
            if name == "$reflect$typecheck" && inner.len() == 1 {
                let mut unwrapped: Vec<Expr> = vec![inner[0].clone()];
                unwrapped.extend(args[1..].iter().cloned());
                let result = self.reflection(form, &unwrapped, span)?;
                return Ok(ex(
                    ExprKind::GenericCall(
                        "$reflect$typecheck".to_string(),
                        type_args.clone(),
                        vec![result],
                    ),
                    span,
                ));
            }
        }
        // Closure23: the type may be import-qualified
        // (`field_count!(v2::Box)`,
        // `variant_count!(core-lib::Mood)`), reaching a
        // second copy's reflection data. The seed keys
        // such a type `qualifier$Type` (sanitized
        // qualifier); `type_name!` reports the name as
        // written.
        // Closure23r2: a generic instantiation
        // (`field_count!(Box<Int>)`) arrives encoded
        // with its seed lookup key, written
        // type-argument count and display form; the
        // count is checked against the declaration's
        // type parameters below.
        let mut written_arity: Option<usize> = None;
        let (type_name, display_name) = match args.first() {
            Some(arg) => match &arg.kind {
                ExprKind::Name(name) if name.starts_with("$reflect$\u{1}") => {
                    let parts: Vec<&str> = name["$reflect$".len()..].split('\u{1}').collect();
                    // parts: ["", lookup, arity, display]
                    if parts.len() == 4 {
                        written_arity = parts[2].parse().ok();
                        (parts[1].to_string(), parts[3].to_string())
                    } else {
                        (name.clone(), name.clone())
                    }
                }
                ExprKind::Name(name) => (name.clone(), name.clone()),
                ExprKind::Qualified(parts) if parts.len() == 2 => {
                    let qualifier: String = parts[0]
                        .chars()
                        .map(|c| {
                            if c.is_ascii_alphanumeric() || c == '_' {
                                c
                            } else {
                                '_'
                            }
                        })
                        .collect();
                    (
                        format!("{qualifier}${}", parts[1]),
                        parts.join("::"),
                    )
                }
                _ => {
                    return Err(Diagnostic::new(
                        arg.span,
                        "E205",
                        format!(
                            "`{form}!(...)` takes a type name, as in `{form}!(Point)` or `{form}!(alias::Point)`"
                        ),
                    ))
                }
            },
            None => {
                return Err(Diagnostic::new(
                    span,
                    "E205",
                    format!(
                        "`{form}!(...)` takes a type name, as in `{form}!(Point)` or `{form}!(alias::Point)`"
                    ),
                ))
            }
        };
        let fields = self.structs.get(&type_name);
        let variants = self.enums.get(&type_name);
        // Closure28-c: the plain form on a generic
        // type is no longer accepted without
        // type-argument checking; the written
        // instantiation is required (and checked
        // below plus by the checker wrapper).
        if written_arity.is_none() && (fields.is_some() || variants.is_some()) {
            let declared = self.arities.get(&type_name).copied().unwrap_or(0);
            if declared > 0 {
                return Err(Diagnostic::new(
                    span,
                    "E205",
                    format!(
                        "`{display_name}` is a generic type taking {declared} type argument(s); write `{form}!({display_name}<...>)` with its type arguments"
                    ),
                ));
            }
        }
        if let Some(written) = written_arity {
            if fields.is_some() || variants.is_some() {
                let declared = self.arities.get(&type_name).copied().unwrap_or(0);
                let base = display_name
                    .split('<')
                    .next()
                    .unwrap_or(&display_name)
                    .to_string();
                if declared == 0 {
                    return Err(Diagnostic::new(
                        span,
                        "E205",
                        format!(
                            "`{base}` is not a generic type; write `{form}!({base})` without type arguments"
                        ),
                    ));
                }
                if written != declared {
                    return Err(Diagnostic::new(
                        span,
                        "E205",
                        format!(
                            "`{base}` takes {declared} type argument(s) in `{form}!(...)`, found {written}"
                        ),
                    ));
                }
            }
        }
        if self.tolerate_unknown_meta && fields.is_none() && variants.is_none() {
            // Closure28-c: reflection type may come
            // from an unresolved import; formatting
            // preserves the form as written.
            return Ok(str_ex("", span));
        }
        let unknown = || {
            Diagnostic::new(
                span,
                "E205",
                format!(
                    "reflection cannot see type `{display_name}`; it must be a struct, enum or class defined in this file or imported into it"
                ),
            )
        };
        let string_list = |names: &[String]| {
            ex(
                ExprKind::ListLit(names.iter().map(|n| str_ex(n, span)).collect()),
                span,
            )
        };
        match form {
            "field_names" | "field_count" | "has_field" => {
                let fields = match fields {
                    Some(fields) => fields,
                    None if variants.is_some() => {
                        return Err(Diagnostic::new(
                            span,
                            "E205",
                            format!(
                                "`{display_name}` is an enum; use `variant_names!({display_name})` / `variant_count!({display_name})`"
                            ),
                        ))
                    }
                    None => return Err(unknown()),
                };
                match form {
                    "field_names" => {
                        check_reflection_arity(form, args, 1, span)?;
                        Ok(string_list(fields))
                    }
                    "field_count" => {
                        check_reflection_arity(form, args, 1, span)?;
                        Ok(ex(ExprKind::Int(fields.len() as i64), span))
                    }
                    _ => {
                        check_reflection_arity(form, args, 2, span)?;
                        match &args[1].kind {
                            ExprKind::Str(field) => {
                                Ok(ex(ExprKind::Bool(fields.iter().any(|f| f == field)), span))
                            }
                            _ => Err(Diagnostic::new(
                                args[1].span,
                                "E205",
                                "`has_field!(T, \"field\")` takes a string literal field name",
                            )),
                        }
                    }
                }
            }
            "variant_names" | "variant_count" => {
                let variants = match variants {
                    Some(variants) => variants,
                    None if fields.is_some() => {
                        return Err(Diagnostic::new(
                            span,
                            "E205",
                            format!(
                                "`{display_name}` is a struct; use `field_names!({display_name})` / `field_count!({display_name})`"
                            ),
                        ))
                    }
                    None => return Err(unknown()),
                };
                check_reflection_arity(form, args, 1, span)?;
                if form == "variant_names" {
                    Ok(string_list(variants))
                } else {
                    Ok(ex(ExprKind::Int(variants.len() as i64), span))
                }
            }
            "type_name" => {
                check_reflection_arity(form, args, 1, span)?;
                if fields.is_none() && variants.is_none() {
                    return Err(unknown());
                }
                Ok(str_ex(&display_name, span))
            }
            _ => unreachable!(),
        }
    }
}

fn check_reflection_arity(form: &str, args: &[Expr], want: usize, span: Span) -> PResult<()> {
    if args.len() != want {
        return Err(Diagnostic::new(
            span,
            "E205",
            format!(
                "`{form}!(...)` takes {want} argument(s), found {}",
                args.len()
            ),
        ));
    }
    Ok(())
}

fn set_expr_spans(e: &mut Expr, span: Span) {
    e.span = span;
    match &mut e.kind {
        ExprKind::Unary(_, inner)
        | ExprKind::Try(inner)
        | ExprKind::Await(inner)
        | ExprKind::Yield(inner)
        | ExprKind::Field(inner, _) => set_expr_spans(inner, span),
        ExprKind::Binary(_, a, b) | ExprKind::Index(a, b) => {
            set_expr_spans(a, span);
            set_expr_spans(b, span);
        }
        ExprKind::Call(callee, args) => {
            set_expr_spans(callee, span);
            for arg in args {
                set_expr_spans(arg, span);
            }
        }
        ExprKind::GenericCall(_, _, args) => {
            for arg in args {
                set_expr_spans(arg, span);
            }
        }
        ExprKind::StructLit(_, fields) => {
            for (_, value, fspan) in fields {
                *fspan = span;
                set_expr_spans(value, span);
            }
        }
        ExprKind::ListLit(items) | ExprKind::TupleLit(items) => {
            for item in items {
                set_expr_spans(item, span);
            }
        }
        ExprKind::Lambda { params, body, .. } | ExprKind::AsyncLambda { params, body, .. } => {
            for (_, _, pspan) in params {
                *pspan = span;
            }
            set_expr_spans(body, span);
        }
        ExprKind::If(cond, then, els) => {
            set_expr_spans(cond, span);
            set_block_spans(then, span);
            set_block_spans(els, span);
        }
        ExprKind::Match(scrutinee, arms) => {
            set_expr_spans(scrutinee, span);
            for arm in arms {
                arm.span = span;
                if let Some(guard) = &mut arm.guard {
                    set_expr_spans(guard, span);
                }
                match &mut arm.body {
                    ArmBody::Expr(body) => set_expr_spans(body, span),
                    ArmBody::Block(body) => set_block_spans(body, span),
                }
            }
        }
        ExprKind::Block(block) | ExprKind::Defer(block) => set_block_spans(block, span),
        ExprKind::Select(arms) => {
            for arm in arms {
                arm.span = span;
                match &mut arm.kind {
                    SelectArmKind::Recv { channel, .. } => set_expr_spans(channel, span),
                    SelectArmKind::Send { channel, value, .. } => {
                        set_expr_spans(channel, span);
                        set_expr_spans(value, span);
                    }
                    SelectArmKind::Timeout(ms) => set_expr_spans(ms, span),
                    SelectArmKind::Default => {}
                }
                set_block_spans(&mut arm.body, span);
            }
        }
        ExprKind::Guard { cond, els } => {
            set_expr_spans(cond, span);
            set_block_spans(els, span);
        }
        _ => {}
    }
}

fn set_block_spans(block: &mut Block, span: Span) {
    block.span = span;
    for stmt in &mut block.stmts {
        set_stmt_spans(stmt, span);
    }
    if let Some(tail) = &mut block.tail {
        set_expr_spans(tail, span);
    }
}

fn set_stmt_spans(stmt: &mut Stmt, span: Span) {
    match stmt {
        Stmt::Let { span: s, value, .. } | Stmt::LetTuple { span: s, value, .. } => {
            *s = span;
            set_expr_spans(value, span);
        }
        Stmt::Assign {
            place,
            value,
            span: s,
            ..
        } => {
            *s = span;
            set_expr_spans(place, span);
            set_expr_spans(value, span);
        }
        Stmt::Return(Some(e), s) => {
            *s = span;
            set_expr_spans(e, span);
        }
        Stmt::Return(None, s) | Stmt::Break(_, s) | Stmt::Continue(_, s) => *s = span,
        Stmt::If {
            cond,
            then,
            els,
            span: s,
        } => {
            *s = span;
            set_expr_spans(cond, span);
            set_block_spans(then, span);
            if let Some(els) = els {
                match &mut **els {
                    StmtOrBlock::Block(b) => set_block_spans(b, span),
                    StmtOrBlock::If(inner) => set_stmt_spans(inner, span),
                }
            }
        }
        Stmt::While {
            cond,
            body,
            span: s,
            ..
        } => {
            *s = span;
            set_expr_spans(cond, span);
            set_block_spans(body, span);
        }
        Stmt::For {
            span: s,
            from,
            to,
            body,
            ..
        } => {
            *s = span;
            set_expr_spans(from, span);
            set_expr_spans(to, span);
            set_block_spans(body, span);
        }
        Stmt::ForEach {
            span: s,
            iter,
            body,
            ..
        } => {
            *s = span;
            set_expr_spans(iter, span);
            set_block_spans(body, span);
        }
        Stmt::Expr(e) => set_expr_spans(e, span),
        Stmt::GuardLet {
            span: s,
            value,
            els,
            ..
        } => {
            *s = span;
            set_expr_spans(value, span);
            set_block_spans(els, span);
        }
        Stmt::IfLet {
            span: s,
            segs,
            then,
            els,
        } => {
            *s = span;
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, scrut, seg_span) => {
                        *seg_span = span;
                        set_expr_spans(scrut, span);
                    }
                    LetChainSeg::Cond(cond) => set_expr_spans(cond, span),
                }
            }
            set_block_spans(then, span);
            if let Some(els) = els {
                match &mut **els {
                    StmtOrBlock::Block(b) => set_block_spans(b, span),
                    StmtOrBlock::If(st) => set_stmt_spans(st, span),
                }
            }
        }
        Stmt::WhileLet {
            span: s,
            segs,
            body,
            ..
        } => {
            *s = span;
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, scrut, seg_span) => {
                        *seg_span = span;
                        set_expr_spans(scrut, span);
                    }
                    LetChainSeg::Cond(cond) => set_expr_spans(cond, span),
                }
            }
            set_block_spans(body, span);
        }
        Stmt::LetPattern {
            span: s,
            value,
            els,
            ..
        } => {
            *s = span;
            set_expr_spans(value, span);
            if let Some(els) = els {
                set_block_spans(els, span);
            }
        }
        Stmt::LocalFn(decl) => {
            decl.span = span;
            set_block_spans(&mut decl.body, span);
        }
    }
}

// ---- named / default arguments ----

fn is_named_arg(e: &Expr) -> bool {
    matches!(&e.kind, ExprKind::StructLit(name, _) if name == "$named")
}

fn is_spread_arg(e: &Expr) -> bool {
    matches!(&e.kind, ExprKind::StructLit(name, _) if name == "$spread")
}

fn resolve_call_args(
    fname: &str,
    params: &[(String, Option<Expr>, String)],
    variadic: bool,
    args: &mut Vec<Expr>,
    span: Span,
) -> PResult<()> {
    let fixed = if variadic && !params.is_empty() {
        params.len() - 1
    } else {
        params.len()
    };
    let mut slots: Vec<Option<Expr>> = vec![None; params.len()];
    let mut variadic_elems: Vec<Expr> = Vec::new();
    let mut variadic_spread: Option<Expr> = None;
    let mut positional = 0usize;
    let mut seen_named = false;
    for arg in args.drain(..) {
        if is_spread_arg(&arg) {
            if !variadic {
                return Err(Diagnostic::new(
                    arg.span,
                    "E205",
                    format!(
                        "spread argument `...` in call to `{fname}`, which has no variadic parameter"
                    ),
                ));
            }
            if seen_named {
                return Err(Diagnostic::new(
                    arg.span,
                    "E205",
                    "a spread argument cannot follow named arguments",
                ));
            }
            if positional < fixed {
                return Err(Diagnostic::new(
                    arg.span,
                    "E205",
                    format!(
                        "spread argument in call to `{fname}` must fill the variadic parameter (after the {fixed} fixed argument(s))"
                    ),
                ));
            }
            if variadic_spread.is_some() || !variadic_elems.is_empty() {
                return Err(Diagnostic::new(
                    arg.span,
                    "E205",
                    format!(
                        "in call to `{fname}`, a spread argument must be the only variadic argument; pass either individual values or one `...list`"
                    ),
                ));
            }
            let value = match arg.kind {
                ExprKind::StructLit(_, mut fields) => fields.remove(0).1,
                _ => unreachable!(),
            };
            variadic_spread = Some(value);
            positional += 1;
        } else if is_named_arg(&arg) {
            seen_named = true;
            let (aname, value, aspan) = match arg.kind {
                ExprKind::StructLit(_, mut fields) => {
                    let (n, v, s) = fields.remove(0);
                    (n, v, s)
                }
                _ => unreachable!(),
            };
            let index = match params.iter().position(|(p, _, _)| *p == aname) {
                Some(index) => index,
                None => {
                    return Err(Diagnostic::new(
                        aspan,
                        "E205",
                        format!("`{fname}` has no parameter named `{aname}`"),
                    ))
                }
            };
            if slots[index].is_some()
                || (variadic
                    && index == fixed
                    && (!variadic_elems.is_empty() || variadic_spread.is_some()))
            {
                return Err(Diagnostic::new(
                    aspan,
                    "E205",
                    format!("argument `{aname}` of `{fname}` is given more than once"),
                ));
            }
            slots[index] = Some(value);
        } else {
            if seen_named {
                return Err(Diagnostic::new(
                    arg.span,
                    "E205",
                    "positional arguments cannot follow named arguments",
                ));
            }
            if variadic && positional >= fixed {
                if variadic_spread.is_some() {
                    return Err(Diagnostic::new(
                        arg.span,
                        "E205",
                        format!(
                            "in call to `{fname}`, a spread argument must be the only variadic argument"
                        ),
                    ));
                }
                variadic_elems.push(arg);
            } else if positional >= params.len() {
                return Err(Diagnostic::new(
                    span,
                    "E205",
                    format!("`{fname}` takes {} argument(s), found more", params.len()),
                ));
            } else {
                slots[positional] = Some(arg);
            }
            positional += 1;
        }
    }
    if variadic {
        if let Some(value) = slots[fixed].take() {
            // A named variadic argument (`f(xs: [1, 2])`)
            // already holds the whole list; mark it so the
            // merged-program pass does not collect it again
            // as a single element.
            if !matches!(&value.kind, ExprKind::StructLit(n, _) if n == "$variadic") {
                slots[fixed] = Some(Expr {
                    kind: ExprKind::StructLit(
                        "$variadic".to_string(),
                        vec![("value".to_string(), value, span)],
                    ),
                    span,
                });
            } else {
                slots[fixed] = Some(value);
            }
        }
    }
    if variadic && slots[fixed].is_none() {
        // Wrapped in a `$variadic` marker so the merged
        // imported-defaults pass does not collect an
        // already-resolved call a second time; the checker
        // and YIR unwrap it.
        let value = match variadic_spread {
            Some(list) => list,
            None => Expr {
                kind: ExprKind::ListLit(variadic_elems),
                span,
            },
        };
        slots[fixed] = Some(Expr {
            kind: ExprKind::StructLit(
                "$variadic".to_string(),
                vec![("value".to_string(), value, span)],
            ),
            span,
        });
    }
    let mut resolved = Vec::with_capacity(params.len());
    for ((pname, default, _), slot) in params.iter().zip(slots) {
        match (slot, default) {
            (Some(value), _) => resolved.push(value),
            (None, Some(default)) => resolved.push(default.clone()),
            (None, None) => {
                return Err(Diagnostic::new(
                    span,
                    "E205",
                    format!("missing argument `{pname}` in call to `{fname}`"),
                ))
            }
        }
    }
    *args = resolved;
    Ok(())
}

/// Literal type head of an argument expression, when it is
/// a literal whose type is known without checking.
fn literal_head(e: &Expr) -> Option<&'static str> {
    match &e.kind {
        ExprKind::Int(_) => Some("Int"),
        ExprKind::Float(_) => Some("Float"),
        ExprKind::Num(v) => Some(match v {
            NumValue::Char(_) => "Char",
            NumValue::Float16(_) | NumValue::Float32(_) => "Float",
            _ => "Int",
        }),
        ExprKind::Str(_) => Some("String"),
        ExprKind::Bool(_) => Some("Bool"),
        ExprKind::ListLit(_) => Some("List"),
        ExprKind::TupleLit(_) => Some("Tuple"),
        ExprKind::Unary(UnOp::Neg, inner) => literal_head(inner),
        ExprKind::Unary(UnOp::Ref | UnOp::RefMut, inner) => literal_head(inner),
        _ => None,
    }
}

/// Whether a call needs named/default/variadic resolution
/// against these candidates: named/spread arguments always
/// do; otherwise only when some candidate could match by
/// filling defaults or collecting a variadic tail (a plain
/// positional call that exactly matches a candidate's arity
/// is left for the checker's overload choice by type).
fn call_needs_resolution(args: &[Expr], candidates: &[CallSig]) -> bool {
    if args.iter().any(is_named_arg) || args.iter().any(is_spread_arg) {
        return true;
    }
    if args
        .iter()
        .any(|a| matches!(&a.kind, ExprKind::StructLit(n, _) if n == "$variadic"))
    {
        return false;
    }
    // A plain candidate that exactly fits the written
    // arity and whose parameter types match the literal
    // arguments needs no resolution: the checker picks it
    // (or an identical-shape overload) by type. This keeps
    // `f("a")` from being collected into a variadic
    // `f(xs: Int...)` overload when `f(a: String)` exists.
    let exact_plain = candidates.iter().any(|(params, variadic)| {
        !variadic
            && params.len() == args.len()
            && params
                .iter()
                .zip(args.iter())
                .all(|((_, _, head), arg)| match literal_head(arg) {
                    Some(lit) => lit == head || (lit == "Int" && head == "Float"),
                    None => true,
                })
    });
    if exact_plain {
        return false;
    }
    candidates.iter().any(|(params, variadic)| {
        let required =
            params.iter().filter(|(_, d, _)| d.is_none()).count() - if *variadic { 1 } else { 0 };
        *variadic
            || (params.iter().any(|(_, d, _)| d.is_some())
                && args.len() >= required
                && args.len() < params.len())
    })
}

/// Resolve a call against every overload candidate: the
/// candidate whose shape fits (named parameters, arity,
/// defaults, variadic tail) and whose parameter types match
/// the literal arguments wins. Exact-shape candidates beat
/// default-filled ones, which beat variadic collection.
/// Candidates producing identical resolved arguments are
/// equivalent here; the checker picks between them by type.
fn resolve_call_candidates(
    fname: &str,
    candidates: &[CallSig],
    args: &mut Vec<Expr>,
    span: Span,
) -> PResult<()> {
    // Score one candidate against the written arguments.
    let score = |params: &[(String, Option<Expr>, String)], variadic: bool| -> i64 {
        let fixed = if variadic && !params.is_empty() {
            params.len() - 1
        } else {
            params.len()
        };
        let mut total: i64 = 0;
        let mut positional = 0usize;
        let mut supplied: Vec<bool> = vec![false; params.len()];
        for arg in args.iter() {
            if is_spread_arg(arg) {
                total += if variadic { 4 } else { -16 };
                positional += 1;
            } else if is_named_arg(arg) {
                if let ExprKind::StructLit(_, fields) = &arg.kind {
                    let (aname, value, _) = &fields[0];
                    match params.iter().position(|(p, _, _)| p == aname) {
                        Some(index) => {
                            supplied[index] = true;
                            if let Some(head) = literal_head(value) {
                                if head == params[index].2
                                    || (head == "Int" && params[index].2 == "Float")
                                {
                                    total += 4;
                                } else {
                                    total -= 8;
                                }
                            }
                        }
                        None => total -= 16,
                    }
                }
            } else {
                let index = if variadic && positional >= fixed {
                    fixed
                } else {
                    positional
                };
                if index < params.len() {
                    supplied[index] = true;
                    if let Some(head) = literal_head(arg) {
                        if head == params[index].2 || (head == "Int" && params[index].2 == "Float")
                        {
                            total += if variadic && positional >= fixed {
                                2
                            } else {
                                4
                            };
                        } else {
                            total -= 8;
                        }
                    }
                }
                positional += 1;
            }
        }
        // Default-filled parameters and a collected variadic
        // tail are weaker matches than an exact shape.
        for (i, (_, default, _)) in params.iter().enumerate() {
            if !supplied[i] && default.is_some() {
                total -= 1;
            }
        }
        if variadic && positional <= fixed {
            total -= 2;
        }
        total
    };
    let mut successes: Vec<(i64, Vec<Expr>)> = Vec::new();
    let mut first_error: Option<Diagnostic> = None;
    for (params, variadic) in candidates {
        let mut trial = args.clone();
        match resolve_call_args(fname, params, *variadic, &mut trial, span) {
            Ok(()) => successes.push((score(params, *variadic), trial)),
            Err(e) => {
                if first_error.is_none() {
                    first_error = Some(e);
                }
            }
        }
    }
    if successes.is_empty() {
        if candidates.len() == 1 {
            return Err(first_error.unwrap());
        }
        let shapes = candidates
            .iter()
            .map(|(params, variadic)| {
                let mut names: Vec<String> = params.iter().map(|(n, _, _)| n.clone()).collect();
                if *variadic {
                    if let Some(last) = names.last_mut() {
                        *last = format!("{last}...");
                    }
                }
                format!("`{fname}({})`", names.join(", "))
            })
            .collect::<Vec<_>>()
            .join(", ");
        return Err(Diagnostic::new(
            span,
            "E205",
            format!("no overload of `{fname}` matches these arguments; candidates are {shapes}"),
        ));
    }
    successes.sort_by_key(|(s, _)| std::cmp::Reverse(*s));
    let best = successes[0].0;
    let winners: Vec<&Vec<Expr>> = successes
        .iter()
        .filter(|(s, _)| *s == best)
        .map(|(_, resolved)| resolved)
        .collect();
    // Identical resolved forms are equivalent: the checker
    // picks the overload by argument types.
    let identical = winners
        .iter()
        .all(|w| format!("{:?}", w) == format!("{:?}", winners[0]));
    if winners.len() > 1 && !identical {
        return Err(Diagnostic::new(
            span,
            "E205",
            format!(
                "ambiguous call to overloaded `{fname}`: several overloads match these arguments equally well; use named arguments to choose"
            ),
        ));
    }
    *args = winners[0].clone();
    Ok(())
}

/// Substitute trait type parameters in a type expression
/// (closure55-a, for trait default-method synthesis).
fn subst_trait_ty(te: &TypeExpr, subst: &std::collections::HashMap<String, TypeExpr>) -> TypeExpr {
    match te {
        TypeExpr::Named(name, _) => subst.get(name).cloned().unwrap_or_else(|| te.clone()),
        TypeExpr::Option(inner, span) => {
            TypeExpr::Option(Box::new(subst_trait_ty(inner, subst)), *span)
        }
        TypeExpr::Result(a, b, span) => TypeExpr::Result(
            Box::new(subst_trait_ty(a, subst)),
            Box::new(subst_trait_ty(b, subst)),
            *span,
        ),
        TypeExpr::List(inner, span) => {
            TypeExpr::List(Box::new(subst_trait_ty(inner, subst)), *span)
        }
        TypeExpr::Tuple(items, span) => TypeExpr::Tuple(
            items.iter().map(|i| subst_trait_ty(i, subst)).collect(),
            *span,
        ),
        TypeExpr::Generic(name, args, span) => TypeExpr::Generic(
            name.clone(),
            args.iter().map(|a| subst_trait_ty(a, subst)).collect(),
            *span,
        ),
        TypeExpr::Fn(params, ret, span) => TypeExpr::Fn(
            params.iter().map(|a| subst_trait_ty(a, subst)).collect(),
            Box::new(subst_trait_ty(ret, subst)),
            *span,
        ),
        TypeExpr::Ref(m, inner, span) => {
            TypeExpr::Ref(*m, Box::new(subst_trait_ty(inner, subst)), *span)
        }
    }
}

/// Substitute trait type parameters in every type written
/// inside a default method body: `let` annotations (a
/// statement walk, since `map_block` only visits
/// expressions) plus generic-call type arguments and
/// closure parameter/return types (via `map_block`).
fn subst_trait_body(block: &mut Block, subst: &std::collections::HashMap<String, TypeExpr>) {
    fn walk_block(block: &mut Block, subst: &std::collections::HashMap<String, TypeExpr>) {
        for stmt in &mut block.stmts {
            walk_stmt(stmt, subst);
        }
        if let Some(tail) = &mut block.tail {
            walk_expr(tail, subst);
        }
    }
    fn walk_stmt(stmt: &mut Stmt, subst: &std::collections::HashMap<String, TypeExpr>) {
        match stmt {
            Stmt::Let { ty, value, .. } => {
                if let Some(ty) = ty {
                    *ty = subst_trait_ty(ty, subst);
                }
                walk_expr(value, subst);
            }
            Stmt::Assign { place, value, .. } => {
                walk_expr(place, subst);
                walk_expr(value, subst);
            }
            Stmt::Return(Some(e), _) | Stmt::Expr(e) => walk_expr(e, subst),
            Stmt::If {
                cond, then, els, ..
            } => {
                walk_expr(cond, subst);
                walk_block(then, subst);
                if let Some(els) = els {
                    match &mut **els {
                        StmtOrBlock::Block(b) => walk_block(b, subst),
                        StmtOrBlock::If(s) => walk_stmt(s, subst),
                    }
                }
            }
            Stmt::While { cond, body, .. } => {
                walk_expr(cond, subst);
                walk_block(body, subst);
            }
            Stmt::For { from, to, body, .. } => {
                walk_expr(from, subst);
                walk_expr(to, subst);
                walk_block(body, subst);
            }
            Stmt::ForEach { iter, body, .. } => {
                walk_expr(iter, subst);
                walk_block(body, subst);
            }
            Stmt::LetTuple { value, .. } => walk_expr(value, subst),
            Stmt::GuardLet { value, els, .. } => {
                walk_expr(value, subst);
                walk_block(els, subst);
            }
            Stmt::LetPattern { value, els, .. } => {
                walk_expr(value, subst);
                if let Some(els) = els {
                    walk_block(els, subst);
                }
            }
            Stmt::IfLet {
                segs, then, els, ..
            } => {
                for seg in segs {
                    match seg {
                        LetChainSeg::Pattern(_, e, _) | LetChainSeg::Cond(e) => walk_expr(e, subst),
                    }
                }
                walk_block(then, subst);
                if let Some(els) = els {
                    match &mut **els {
                        StmtOrBlock::Block(b) => walk_block(b, subst),
                        StmtOrBlock::If(s) => walk_stmt(s, subst),
                    }
                }
            }
            Stmt::WhileLet { segs, body, .. } => {
                for seg in segs {
                    match seg {
                        LetChainSeg::Pattern(_, e, _) | LetChainSeg::Cond(e) => walk_expr(e, subst),
                    }
                }
                walk_block(body, subst);
            }
            Stmt::LocalFn(decl) => {
                for (_, ty, _) in &mut decl.params {
                    *ty = subst_trait_ty(ty, subst);
                }
                decl.ret = subst_trait_ty(&decl.ret, subst);
                walk_block(&mut decl.body, subst);
            }
            Stmt::Return(None, _) | Stmt::Break(_, _) | Stmt::Continue(_, _) => {}
        }
    }
    fn walk_expr(e: &mut Expr, subst: &std::collections::HashMap<String, TypeExpr>) {
        match &mut e.kind {
            ExprKind::GenericCall(_, tys, args) => {
                for ty in tys.iter_mut() {
                    *ty = subst_trait_ty(ty, subst);
                }
                for a in args {
                    walk_expr(a, subst);
                }
            }
            ExprKind::Lambda { params, ret, body }
            | ExprKind::AsyncLambda { params, ret, body } => {
                for (_, ty, _) in params.iter_mut() {
                    if let Some(ty) = ty {
                        *ty = subst_trait_ty(ty, subst);
                    }
                }
                if let Some(ret) = ret {
                    *ret = subst_trait_ty(ret, subst);
                }
                walk_expr(body, subst);
            }
            ExprKind::If(cond, then, els) => {
                walk_expr(cond, subst);
                walk_block(then, subst);
                walk_block(els, subst);
            }
            ExprKind::Match(scrut, arms) | ExprKind::When(scrut, arms) => {
                walk_expr(scrut, subst);
                for arm in arms {
                    if let Some(g) = &mut arm.guard {
                        walk_expr(g, subst);
                    }
                    match &mut arm.body {
                        ArmBody::Expr(e) => walk_expr(e, subst),
                        ArmBody::Block(b) => walk_block(b, subst),
                    }
                }
            }
            ExprKind::Block(b) | ExprKind::Defer(b) => walk_block(b, subst),
            ExprKind::Guard { cond, els } => {
                walk_expr(cond, subst);
                walk_block(els, subst);
            }
            ExprKind::Select(arms) => {
                for arm in arms {
                    match &mut arm.kind {
                        SelectArmKind::Recv { channel, .. } => walk_expr(channel, subst),
                        SelectArmKind::Send { channel, value, .. } => {
                            walk_expr(channel, subst);
                            walk_expr(value, subst);
                        }
                        SelectArmKind::Timeout(e) => walk_expr(e, subst),
                        SelectArmKind::Default => {}
                    }
                    walk_block(&mut arm.body, subst);
                }
            }
            _ => {
                // Every other form carries types only inside
                // nested expressions, which `map_expr`
                // reaches; reuse it for the generic-call and
                // closure cases nested below this node.
                let subst = subst.clone();
                let _ = map_expr(e, &mut |node| {
                    match &mut node.kind {
                        ExprKind::GenericCall(_, tys, _) => {
                            for ty in tys.iter_mut() {
                                *ty = subst_trait_ty(ty, &subst);
                            }
                        }
                        ExprKind::Lambda { params, ret, .. }
                        | ExprKind::AsyncLambda { params, ret, .. } => {
                            for (_, ty, _) in params.iter_mut() {
                                if let Some(ty) = ty {
                                    *ty = subst_trait_ty(ty, &subst);
                                }
                            }
                            if let Some(ret) = ret {
                                *ret = subst_trait_ty(ret, &subst);
                            }
                        }
                        _ => {}
                    }
                    Ok(())
                });
            }
        }
    }
    if !subst.is_empty() {
        walk_block(block, subst);
    }
}

/// Closure55-a: trait default methods. The guide has
/// always claimed traits declare behaviour "with default
/// methods", but the parser rejected a body in a trait.
/// A default body is now synthesized as an ordinary impl
/// method into every `impl Trait for Type` that does not
/// provide the method itself (an impl method wins), so
/// the checker, dyn dispatch, bound calls and codegen
/// need no special case: the copy is checked against the
/// concrete `Self` at each impl, exactly like a written
/// method. Trait type parameters are substituted from
/// the impl header's trait arguments; a generic method's
/// own parameters shadow the trait's. Contract clauses
/// on the default are wrapped per impl, with the inner
/// body in a separate inherent impl (the trait fixes its
/// impl block's method set, as for written methods).
///
/// Runs per file at the end of `expand_program` and again
/// by the loader over the merged program (a trait and its
/// impl may live in different files); idempotent, because
/// a synthesized method is then present in the impl.
pub fn synthesize_trait_defaults(items: &mut Vec<Item>, source: &str) -> PResult<()> {
    let traits: Vec<TraitDecl> = items
        .iter()
        .filter_map(|item| match item {
            Item::Trait(t) if t.methods.iter().any(|m| m.body.is_some()) => Some(t.clone()),
            _ => None,
        })
        .collect();
    if traits.is_empty() {
        return Ok(());
    }
    let mut extra_impls: Vec<Item> = Vec::new();
    for item in items.iter_mut() {
        let Item::Impl(im) = item else { continue };
        let Some(trait_name) = im.trait_name.clone() else {
            continue;
        };
        // The impl header encodes a generic trait use as
        // `Name$Arg$...`; the declaration name itself may
        // contain `$` (an import-renamed trait), so take
        // the longest declaration name that prefixes it.
        let Some(tdecl) = traits
            .iter()
            .filter(|t| {
                trait_name == t.name
                    || trait_name
                        .strip_prefix(&t.name)
                        .is_some_and(|rest| rest.starts_with('$'))
            })
            .max_by_key(|t| t.name.len())
        else {
            continue;
        };
        let mut subst: std::collections::HashMap<String, TypeExpr> =
            std::collections::HashMap::new();
        for (param, arg) in tdecl.type_params.iter().zip(im.trait_args.iter()) {
            subst.insert(param.clone(), arg.clone());
        }
        for method in &tdecl.methods {
            let Some(body) = &method.body else { continue };
            if im.methods.iter().any(|m| m.name == method.name) {
                continue;
            }
            // A generic method's own parameters shadow the
            // trait's; do not substitute those names.
            let inner: std::collections::HashMap<String, TypeExpr> = subst
                .iter()
                .filter(|(n, _)| !method.type_params.iter().any(|(p, _)| p == *n))
                .map(|(n, t)| (n.clone(), t.clone()))
                .collect();
            let params: Vec<(String, TypeExpr, Span)> = method
                .params
                .iter()
                .map(|(n, ty, sp)| (n.clone(), subst_trait_ty(ty, &inner), *sp))
                .collect();
            let ret = subst_trait_ty(&method.ret, &inner);
            let mut body = body.clone();
            subst_trait_body(&mut body, &inner);
            let decl = FnDecl {
                name: method.name.clone(),
                is_async: method.is_async,
                async_postfix: method.async_postfix,
                is_init: false,
                span: method.span,
                type_params: method.type_params.clone(),
                params: params.clone(),
                ret: ret.clone(),
                body,
                annotations: Vec::new(),
                defaults: Vec::new(),
                variadic: false,
                is_pure: method.is_pure,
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
            };
            if method.requires.is_empty() && method.ensures.is_empty() {
                im.methods.push(decl);
            } else {
                let (wrapper, inner_fn) = contract_wrap(
                    decl,
                    Some(&im.type_name),
                    method.requires.clone(),
                    method.ensures.clone(),
                    &method.type_params,
                    &params,
                    &ret,
                    method.span,
                    source,
                )?;
                im.methods.push(wrapper);
                extra_impls.push(Item::Impl(ImplDecl {
                    type_name: im.type_name.clone(),
                    trait_name: None,
                    span: im.span,
                    methods: vec![inner_fn],
                    companion: false,
                    companion_statics: Vec::new(),
                    assoc_types: Vec::new(),
                    type_args: Vec::new(),
                    type_arg_bounds: Vec::new(),
                    trait_args: Vec::new(),
                }));
            }
        }
    }
    items.extend(extra_impls);
    Ok(())
}

/// Resolve named/default/variadic arguments in calls to
/// functions and methods defined in *another* file of the
/// merged program (e.g. `assert(cond)` importing
/// `std/core.yev`, whose message parameter defaults to "").
/// Per-file expansion (`expand_program`) cannot see the
/// imported declaration, so the loader runs this once over
/// the merged items before checking. A method name must be
/// unique across the merged program for its signature to be
/// used; already-resolved calls (full positional form, or a
/// `$variadic` marker) are left exactly as they are.
pub fn resolve_imported_defaults(items: &mut [Item]) -> PResult<()> {
    let mut free: std::collections::HashMap<String, Vec<CallSig>> =
        std::collections::HashMap::new();
    let mut methods: std::collections::HashMap<String, Vec<CallSig>> =
        std::collections::HashMap::new();
    fn record(
        map: &mut std::collections::HashMap<String, Vec<CallSig>>,
        name: &str,
        decl: &FnDecl,
        skip_self: bool,
    ) {
        let params: Vec<(String, Option<Expr>, String)> = decl
            .params
            .iter()
            .enumerate()
            .filter(|(_, (n, _, _))| !(skip_self && n == "self"))
            .map(|(i, (n, ty, _))| {
                let head = if decl.variadic && i + 1 == decl.params.len() {
                    match ty {
                        TypeExpr::List(elem, _) => type_head(elem),
                        _ => type_head(ty),
                    }
                } else {
                    type_head(ty)
                };
                (
                    n.clone(),
                    decl.defaults.get(i).cloned().unwrap_or(None),
                    head,
                )
            })
            .collect();
        let sig = (params, decl.variadic);
        let entry = map.entry(name.to_string()).or_default();
        // The same declaration can be seen twice (a class
        // method also listed through an impl); identical
        // candidates are one candidate.
        if !entry
            .iter()
            .any(|existing| format!("{:?}", existing) == format!("{:?}", sig))
        {
            entry.push(sig);
        }
    }
    for item in items.iter() {
        match item {
            Item::Fn(decl) => record(&mut free, &decl.name, decl, false),
            Item::Impl(im) => {
                for decl in &im.methods {
                    record(&mut methods, &decl.name, decl, true);
                }
            }
            Item::Class(c) => {
                for m in &c.methods {
                    record(&mut methods, &m.decl.name, &m.decl, true);
                }
            }
            _ => {}
        }
    }
    if free.is_empty() && methods.is_empty() {
        return Ok(());
    }
    map_items(items, &mut |node| {
        let span = node.span;
        match &mut node.kind {
            ExprKind::Call(callee, args) => {
                match &callee.kind {
                    ExprKind::Name(name) => {
                        if let Some(candidates) = free.get(name) {
                            if call_needs_resolution(args, candidates) {
                                let name = name.clone();
                                let candidates = candidates.clone();
                                resolve_call_candidates(&name, &candidates, args, span)?;
                            }
                        }
                    }
                    ExprKind::Field(_, method) => {
                        if let Some(candidates) = methods.get(method) {
                            if call_needs_resolution(args, candidates) {
                                let method = method.clone();
                                let candidates = candidates.clone();
                                resolve_call_candidates(&method, &candidates, args, span)?;
                            }
                        }
                    }
                    ExprKind::Qualified(parts) if parts.len() == 2 => {
                        if let Some(candidates) = methods.get(&parts[1]) {
                            if call_needs_resolution(args, candidates) {
                                let method = parts[1].clone();
                                let candidates = candidates.clone();
                                resolve_call_candidates(&method, &candidates, args, span)?;
                            }
                        }
                    }
                    _ => {}
                }
                Ok(())
            }
            ExprKind::GenericCall(name, _, args) => {
                if let Some(candidates) = free.get(name) {
                    if call_needs_resolution(args, candidates) {
                        let name = name.clone();
                        let candidates = candidates.clone();
                        resolve_call_candidates(&name, &candidates, args, span)?;
                    }
                }
                Ok(())
            }
            _ => Ok(()),
        }
    })
}

fn check_default_const_form(
    e: &Expr,
    const_names: &std::collections::HashSet<String>,
) -> PResult<()> {
    let ok = match &e.kind {
        ExprKind::Int(_)
        | ExprKind::Float(_)
        | ExprKind::Num(_)
        | ExprKind::Str(_)
        | ExprKind::Bool(_)
        | ExprKind::Qualified(_) => true,
        ExprKind::Name(name) => const_names.contains(name),
        ExprKind::Unary(UnOp::Neg | UnOp::Not | UnOp::BitNot, inner) => {
            return check_default_const_form(inner, const_names)
        }
        ExprKind::Binary(_, a, b) => {
            check_default_const_form(a, const_names)?;
            return check_default_const_form(b, const_names);
        }
        ExprKind::ListLit(items) | ExprKind::TupleLit(items) => {
            for item in items {
                check_default_const_form(item, const_names)?;
            }
            true
        }
        // Closure24: reflection over a generic
        // instantiation in a default value: the
        // wrapper only carries type arguments for
        // the checker; the inner result is the
        // constant.
        ExprKind::GenericCall(name, _, args) if name == "$reflect$typecheck" && args.len() == 1 => {
            return check_default_const_form(&args[0], const_names);
        }
        _ => false,
    };
    if ok {
        Ok(())
    } else {
        Err(Diagnostic::new(
            e.span,
            "E205",
            "a default parameter value must be a constant expression (literal, same-file `const`, or arithmetic on those); it is inserted at each call site",
        ))
    }
}

impl Parser {
    /// Expand macros/reflection, then resolve named/default
    /// arguments, in one parsed file. Runs before checking.
    fn expand_program(&mut self, mut items: Vec<Item>) -> PResult<Vec<Item>> {
        // Declared top-level names in this file (for macro collisions
        // and default-value const references).
        let mut declared: std::collections::HashSet<String> = std::collections::HashSet::new();
        let mut const_names: std::collections::HashSet<String> = std::collections::HashSet::new();
        let mut structs: std::collections::HashMap<String, Vec<String>> =
            std::collections::HashMap::new();
        let mut enums: std::collections::HashMap<String, Vec<String>> =
            std::collections::HashMap::new();
        // Closure23r2: reflection type-parameter counts.
        let mut arities: std::collections::HashMap<String, usize> =
            std::collections::HashMap::new();
        for item in &items {
            match item {
                Item::Fn(decl) => {
                    declared.insert(decl.name.clone());
                }
                Item::Struct(decl) => {
                    declared.insert(decl.name.clone());
                    arities
                        .entry(decl.name.clone())
                        .or_insert(decl.type_params.len());
                    structs
                        .entry(decl.name.clone())
                        .or_insert_with(|| decl.fields.iter().map(|(n, _, _)| n.clone()).collect());
                }
                Item::Enum(decl) => {
                    declared.insert(decl.name.clone());
                    arities
                        .entry(decl.name.clone())
                        .or_insert(decl.type_params.len());
                    enums.entry(decl.name.clone()).or_insert_with(|| {
                        decl.variants.iter().map(|(n, _, _)| n.clone()).collect()
                    });
                }
                Item::Const(decl) => {
                    if !decl.name.starts_with('$') {
                        declared.insert(decl.name.clone());
                        const_names.insert(decl.name.clone());
                    }
                }
                Item::Trait(decl) => {
                    declared.insert(decl.name.clone());
                }
                Item::TypeAlias(decl) => {
                    declared.insert(decl.name.clone());
                }
                Item::Class(decl) => {
                    declared.insert(decl.name.clone());
                    arities
                        .entry(decl.name.clone())
                        .or_insert(decl.type_params.len());
                }
                Item::Import(..) | Item::Impl(_) => {}
                // Source-preserving-parse items; expansion only
                // runs on a normal parse.
                Item::Macro(decl) => {
                    declared.insert(decl.name.clone());
                }
                Item::Actor(decl) => {
                    declared.insert(decl.name.clone());
                }
            }
        }
        // Reflection over a class sees its inherited fields
        // too (root-to-leaf). Closure batch 19: the chain
        // may cross files -- imported struct/enum/class
        // types are seeded by the loader harvest, and a
        // local subclass of an imported parent flattens
        // through the seeded own-field lists. Local
        // declarations win over seeded ones of the same
        // name (a duplicate across files is the checker's
        // error to report).
        {
            let mut class_fields: std::collections::HashMap<String, Vec<String>> =
                std::collections::HashMap::new();
            let mut class_parent: std::collections::HashMap<String, Option<String>> =
                std::collections::HashMap::new();
            for item in &items {
                match item {
                    Item::Class(decl) => {
                        class_fields.insert(
                            decl.name.clone(),
                            decl.fields.iter().map(|f| f.name.clone()).collect(),
                        );
                        class_parent.insert(
                            decl.name.clone(),
                            decl.parent.as_ref().map(|(n, _)| n.clone()),
                        );
                    }
                    Item::Const(decl) if decl.name.starts_with("$class$") => {
                        let cname = decl.name["$class$".len()..].to_string();
                        if let Some(fields) = structs.get(&cname) {
                            class_fields.insert(cname.clone(), fields.clone());
                            class_parent.insert(cname, None);
                        }
                    }
                    _ => {}
                }
            }
            fn flattened(
                name: &str,
                fields: &std::collections::HashMap<String, Vec<String>>,
                parents: &std::collections::HashMap<String, Option<String>>,
                seen: &mut std::collections::HashSet<String>,
            ) -> Vec<String> {
                if !seen.insert(name.to_string()) {
                    return Vec::new();
                }
                let mut out = match parents.get(name) {
                    Some(Some(parent)) if fields.contains_key(parent) => {
                        flattened(parent, fields, parents, seen)
                    }
                    _ => Vec::new(),
                };
                if let Some(own) = fields.get(name) {
                    out.extend(own.iter().cloned());
                }
                out
            }
            // Seeded (imported) class fields/parents join
            // the flattening; local declarations win.
            for (name, fields) in &self.seeded_reflection_class_fields {
                class_fields
                    .entry(name.clone())
                    .or_insert_with(|| fields.clone());
            }
            for (name, parent) in &self.class_parents {
                class_parent
                    .entry(name.clone())
                    .or_insert_with(|| Some(parent.clone()));
            }
            self.own_reflection_class_fields = class_fields
                .iter()
                .filter(|(name, _)| !self.seeded_reflection_class_fields.contains_key(*name))
                .map(|(name, fields)| (name.clone(), fields.clone()))
                .collect();
            for name in class_fields.keys().cloned().collect::<Vec<_>>() {
                let mut seen = std::collections::HashSet::new();
                let all = flattened(&name, &class_fields, &class_parent, &mut seen);
                structs.insert(name, all);
            }
        }
        for (name, fields) in &self.seeded_reflection_structs {
            structs
                .entry(name.clone())
                .or_insert_with(|| fields.clone());
        }
        for (name, variants) in &self.seeded_reflection_enums {
            enums
                .entry(name.clone())
                .or_insert_with(|| variants.clone());
        }
        for (name, arity) in &self.seeded_reflection_arities {
            arities.entry(name.clone()).or_insert(*arity);
        }
        self.own_reflection_arities = arities
            .iter()
            .filter(|(name, _)| !self.seeded_reflection_arities.contains_key(*name))
            .map(|(name, arity)| (name.clone(), *arity))
            .collect();
        self.own_reflection_structs = structs
            .iter()
            .filter(|(name, _)| !self.seeded_reflection_structs.contains_key(*name))
            .map(|(name, fields)| (name.clone(), fields.clone()))
            .collect();
        self.own_reflection_enums = enums
            .iter()
            .filter(|(name, _)| !self.seeded_reflection_enums.contains_key(*name))
            .map(|(name, variants)| (name.clone(), variants.clone()))
            .collect();
        let mut macros: std::collections::HashMap<String, MacroDecl> =
            std::collections::HashMap::new();
        // Imported macros first (loader-seeded); a local
        // definition of the same name is a duplicate, exactly
        // like two local definitions. Diamond imports of one
        // definition (same origin) dedupe silently.
        let mut seeded_seen: std::collections::HashSet<(String, String)> =
            std::collections::HashSet::new();
        for decl in std::mem::take(&mut self.seeded_macros) {
            if !seeded_seen.insert((decl.name.clone(), decl.origin.clone())) {
                continue;
            }
            if let Some(prev) = macros.get(&decl.name) {
                if prev.origin == decl.origin && !decl.origin.is_empty() {
                    continue;
                }
                return Err(Diagnostic::new(
                    decl.span,
                    "E205",
                    format!(
                        "macro `{}` is exported by more than one import; import one of them by name (`import \"...\" {{ {} as other }};`) or by alias",
                        decl.name, decl.name
                    ),
                ));
            }
            if !decl.name.contains("::") && declared.contains(&decl.name) {
                return Err(Diagnostic::new(
                    decl.span,
                    "E205",
                    format!(
                        "imported macro `{}` collides with the top-level declaration of the same name in this file; import it by name or alias",
                        decl.name
                    ),
                ));
            }
            macros.insert(decl.name.clone(), decl);
        }
        for decl in std::mem::take(&mut self.macros) {
            if REFLECTION_FORMS.contains(&decl.name.as_str()) {
                return Err(Diagnostic::new(
                    decl.span,
                    "E205",
                    format!(
                        "`{}` is a built-in reflection form and cannot be redefined as a macro",
                        decl.name
                    ),
                ));
            }
            if declared.contains(&decl.name) {
                return Err(Diagnostic::new(
                    decl.span,
                    "E205",
                    format!(
                        "macro `{}` collides with the top-level declaration of the same name in this file",
                        decl.name
                    ),
                ));
            }
            if macros.insert(decl.name.clone(), decl.clone()).is_some() {
                return Err(Diagnostic::new(
                    decl.span,
                    "E205",
                    format!("duplicate macro definition `{}`", decl.name),
                ));
            }
        }
        let mut expander = Expander {
            tolerate_unknown_meta: self.tolerate_unknown_meta,
            macros,
            structs,
            enums,
            arities,
            depth: 0,
            counter: 0,
        };
        map_items(&mut items, &mut |node| expander.expand_node(node))?;
        // Defaults may themselves use macros/reflection.
        for candidates in self.fn_sigs.values_mut() {
            for (params, _) in candidates.iter_mut() {
                for (_, default, _) in params.iter_mut() {
                    if let Some(default) = default {
                        map_expr(default, &mut |node| expander.expand_node(node))?;
                        check_default_const_form(default, &const_names)?;
                    }
                }
            }
        }
        // Named/default/variadic argument resolution for
        // declarations in this file, choosing among overload
        // candidates by shape and literal types. Unknown
        // callees are left for the merged-program pass
        // (`resolve_imported_defaults`), which sees imports;
        // anything still unresolved there is rejected by
        // the checker with guidance.
        for candidates in self.method_sigs.values_mut() {
            for (params, _) in candidates.iter_mut() {
                for (_, default, _) in params.iter_mut() {
                    if let Some(default) = default {
                        map_expr(default, &mut |node| expander.expand_node(node))?;
                        check_default_const_form(default, &const_names)?;
                    }
                }
            }
        }
        let sigs = self.fn_sigs.clone();
        let method_sigs = self.method_sigs.clone();
        let import_qualifiers = self.import_qualifiers.clone();
        map_items(&mut items, &mut |node| {
            let span = node.span;
            match &mut node.kind {
                ExprKind::Call(callee, args) => {
                    let has_named = args.iter().any(is_named_arg);
                    let has_spread = args.iter().any(is_spread_arg);
                    match &callee.kind {
                        ExprKind::Name(name) => {
                            if let Some(candidates) = sigs.get(name) {
                                if call_needs_resolution(args, candidates) {
                                    let name = name.clone();
                                    let candidates = candidates.clone();
                                    resolve_call_candidates(&name, &candidates, args, span)?;
                                }
                            }
                        }
                        ExprKind::Field(_, method) => {
                            if let Some(candidates) = method_sigs.get(method) {
                                if call_needs_resolution(args, candidates) {
                                    let method = method.clone();
                                    let candidates = candidates.clone();
                                    resolve_call_candidates(&method, &candidates, args, span)?;
                                }
                            }
                        }
                        ExprKind::Qualified(parts) if parts.len() == 2 => {
                            // Closure23r2: `qualifier::fn(...)`
                            // is an imported function, not an
                            // associated function; its
                            // named/default arguments resolve
                            // in the merged-program pass
                            // against that file's overload
                            // alone, never against a same-name
                            // method declared here.
                            let method = &parts[1];
                            if !import_qualifiers.contains(&parts[0]) {
                                if let Some(candidates) = method_sigs.get(method) {
                                    if call_needs_resolution(args, candidates) {
                                        let method = method.clone();
                                        let candidates = candidates.clone();
                                        resolve_call_candidates(&method, &candidates, args, span)?;
                                    }
                                }
                            }
                        }
                        _ => {
                            if has_named || has_spread {
                                return Err(Diagnostic::new(
                                    span,
                                    "E205",
                                    "named/spread arguments are only supported in calls to a named function or method",
                                ));
                            }
                        }
                    }
                    Ok(())
                }
                ExprKind::GenericCall(name, _, args) => {
                    if let Some(candidates) = sigs.get(name) {
                        if call_needs_resolution(args, candidates) {
                            let name = name.clone();
                            let candidates = candidates.clone();
                            resolve_call_candidates(&name, &candidates, args, span)?;
                        }
                    }
                    Ok(())
                }
                _ => Ok(()),
            }
        })?;
        // No expansion marker may survive: a stray one means a named
        // argument ended up outside a call (e.g. through a macro).
        map_items(&mut items, &mut |node| {
            match &node.kind {
                ExprKind::StructLit(name, _) if name == "$named" || name == "$spread" => {
                    // Left for the merged-program pass; the
                    // checker rejects it if no declaration
                    // resolves it.
                    Ok(())
                }
                ExprKind::Name(name)
                    if name.starts_with("$macro$") && !self.tolerate_unknown_meta =>
                {
                    Err(Diagnostic::new(
                        node.span,
                        "E205",
                        "unexpanded macro invocation",
                    ))
                }
                _ => Ok(()),
            }
        })?;
        // Closure55-a: synthesize trait default methods
        // into this file's impls. The loader repeats this
        // over the merged program for a trait/impl pair
        // split across files (idempotent).
        let source = self.source_name.clone();
        synthesize_trait_defaults(&mut items, &source)?;
        Ok(items)
    }
}

/// Move a span parsed from an f-string fragment to its real location.
/// `base` is the span of the fragment's first character.
fn shift_span(span: &mut Span, base: Span) {
    if span.line <= 1 {
        span.col += base.col - 1;
    }
    span.line += base.line - 1;
}

fn shift_expr_spans(e: &mut Expr, base: Span) {
    shift_span(&mut e.span, base);
    match &mut e.kind {
        ExprKind::Unary(_, inner)
        | ExprKind::Try(inner)
        | ExprKind::Await(inner)
        | ExprKind::Yield(inner) => shift_expr_spans(inner, base),
        ExprKind::Binary(_, a, b) | ExprKind::Index(a, b) => {
            shift_expr_spans(a, base);
            shift_expr_spans(b, base);
        }
        ExprKind::Call(callee, args) => {
            shift_expr_spans(callee, base);
            for a in args {
                shift_expr_spans(a, base);
            }
        }
        ExprKind::Field(inner, _) => shift_expr_spans(inner, base),
        ExprKind::StructLit(_, fields) => {
            for (_, v, fspan) in fields {
                shift_span(fspan, base);
                shift_expr_spans(v, base);
            }
        }
        ExprKind::ListLit(items) | ExprKind::TupleLit(items) => {
            for i in items {
                shift_expr_spans(i, base);
            }
        }
        ExprKind::GenericCall(_, _, args) => {
            for a in args {
                shift_expr_spans(a, base);
            }
        }
        ExprKind::Lambda { params, body, .. } | ExprKind::AsyncLambda { params, body, .. } => {
            for (_, _, pspan) in params {
                shift_span(pspan, base);
            }
            shift_expr_spans(body, base);
        }
        ExprKind::If(cond, then, els) => {
            shift_expr_spans(cond, base);
            shift_block_spans(then, base);
            shift_block_spans(els, base);
        }
        ExprKind::Match(scrut, arms) => {
            shift_expr_spans(scrut, base);
            for arm in arms {
                shift_span(&mut arm.span, base);
                if let Some(g) = &mut arm.guard {
                    shift_expr_spans(g, base);
                }
                match &mut arm.body {
                    ArmBody::Expr(e) => shift_expr_spans(e, base),
                    ArmBody::Block(b) => shift_block_spans(b, base),
                }
            }
        }
        ExprKind::Block(b) | ExprKind::Defer(b) => shift_block_spans(b, base),
        ExprKind::Select(arms) => {
            for arm in arms {
                shift_span(&mut arm.span, base);
                match &mut arm.kind {
                    SelectArmKind::Recv { channel, .. } => shift_expr_spans(channel, base),
                    SelectArmKind::Send { channel, value, .. } => {
                        shift_expr_spans(channel, base);
                        shift_expr_spans(value, base);
                    }
                    SelectArmKind::Timeout(ms) => shift_expr_spans(ms, base),
                    SelectArmKind::Default => {}
                }
                shift_block_spans(&mut arm.body, base);
            }
        }
        ExprKind::Guard { cond, els } => {
            shift_expr_spans(cond, base);
            shift_block_spans(els, base);
        }
        _ => {}
    }
}

fn shift_block_spans(b: &mut Block, base: Span) {
    shift_span(&mut b.span, base);
    for stmt in &mut b.stmts {
        shift_stmt_spans(stmt, base);
    }
    if let Some(tail) = &mut b.tail {
        shift_expr_spans(tail, base);
    }
}

fn shift_stmt_spans(stmt: &mut Stmt, base: Span) {
    match stmt {
        Stmt::Let { span, value, .. } | Stmt::LetTuple { span, value, .. } => {
            shift_span(span, base);
            shift_expr_spans(value, base);
        }
        Stmt::Assign {
            place, value, span, ..
        } => {
            shift_span(span, base);
            shift_expr_spans(place, base);
            shift_expr_spans(value, base);
        }
        Stmt::Return(Some(e), span) => {
            shift_span(span, base);
            shift_expr_spans(e, base);
        }
        Stmt::Return(None, span) | Stmt::Break(_, span) | Stmt::Continue(_, span) => {
            shift_span(span, base);
        }
        Stmt::If {
            cond,
            then,
            els,
            span,
        } => {
            shift_span(span, base);
            shift_expr_spans(cond, base);
            shift_block_spans(then, base);
            if let Some(e) = els {
                match &mut **e {
                    StmtOrBlock::Block(b) => shift_block_spans(b, base),
                    StmtOrBlock::If(s) => shift_stmt_spans(s, base),
                }
            }
        }
        Stmt::While {
            cond, body, span, ..
        } => {
            shift_span(span, base);
            shift_expr_spans(cond, base);
            shift_block_spans(body, base);
        }
        Stmt::For {
            span,
            from,
            to,
            body,
            ..
        } => {
            shift_span(span, base);
            shift_expr_spans(from, base);
            shift_expr_spans(to, base);
            shift_block_spans(body, base);
        }
        Stmt::ForEach {
            span, iter, body, ..
        } => {
            shift_span(span, base);
            shift_expr_spans(iter, base);
            shift_block_spans(body, base);
        }
        Stmt::Expr(e) => shift_expr_spans(e, base),
        Stmt::GuardLet {
            span, value, els, ..
        } => {
            shift_span(span, base);
            shift_expr_spans(value, base);
            shift_block_spans(els, base);
        }
        Stmt::IfLet {
            span,
            segs,
            then,
            els,
        } => {
            shift_span(span, base);
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, scrut, seg_span) => {
                        shift_span(seg_span, base);
                        shift_expr_spans(scrut, base);
                    }
                    LetChainSeg::Cond(cond) => shift_expr_spans(cond, base),
                }
            }
            shift_block_spans(then, base);
            if let Some(els) = els {
                match &mut **els {
                    StmtOrBlock::Block(b) => shift_block_spans(b, base),
                    StmtOrBlock::If(st) => shift_stmt_spans(st, base),
                }
            }
        }
        Stmt::WhileLet {
            span, segs, body, ..
        } => {
            shift_span(span, base);
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, scrut, seg_span) => {
                        shift_span(seg_span, base);
                        shift_expr_spans(scrut, base);
                    }
                    LetChainSeg::Cond(cond) => shift_expr_spans(cond, base),
                }
            }
            shift_block_spans(body, base);
        }
        Stmt::LetPattern {
            span, value, els, ..
        } => {
            shift_span(span, base);
            shift_expr_spans(value, base);
            if let Some(els) = els {
                shift_block_spans(els, base);
            }
        }
        Stmt::LocalFn(decl) => {
            shift_span(&mut decl.span, base);
            shift_block_spans(&mut decl.body, base);
        }
    }
}

#[cfg(test)]
#[allow(clippy::items_after_test_module)]
mod tests {
    use super::*;
    use crate::lexer::lex;

    fn parse(src: &str) -> Program {
        Parser::new(lex(src).unwrap()).parse_program().unwrap()
    }

    #[test]
    fn parses_hello() {
        let p = parse("fn main() -> Int { println(\"hi\"); return 0; }");
        assert_eq!(p.items.len(), 1);
    }

    #[test]
    fn missing_semi_is_e002() {
        let err = Parser::new(lex("fn main() -> Int { let x = 1 return x; }").unwrap())
            .parse_program()
            .unwrap_err();
        assert_eq!(err.code, "E002");
    }

    #[test]
    fn parses_async_defer_select_guard() {
        let p = parse(
            "async fn f(x: Int) -> Int { return x; } \
             fn g() async -> Int { return 1; } \
             trait T { async fn m(self: Self) -> Int; } \
             async fn main() -> Int { \
                 defer { println(1); } \
                 guard true else { return 1; } \
                 let ch: Channel<Int> = channel(1); \
                 select { v = ch.recv() => { println(2); }, \
                          timeout(5) => { println(3); }, } \
                 let h: async fn(Int) -> Int = \
                     async |x: Int| -> Int { return x; }; \
                 println(await f(1)); \
                 println(await h(2)); \
                 return 0; \
             }",
        );
        assert_eq!(p.items.len(), 4);
        // Both async spellings set the same flag.
        for item in &p.items[..2] {
            match item {
                crate::ast::Item::Fn(f) => assert!(f.is_async),
                _ => panic!("expected fn"),
            }
        }
    }

    #[test]
    fn expands_macros_derive_reflection_and_named_args() {
        let p = parse(
            "@derive(Debug, Default) struct P { x: Int } \
             macro twice(v) => v + v; \
             fn add(a: Int, b: Int = 2) -> Int { return a + b; } \
             fn main() -> Int { \
                 let names: List<String> = field_names!(P); \
                 return twice!(add(b: 3, a: 1)) + field_count!(P); \
             }",
        );
        // struct + derive impl + add + main; the macro is gone.
        assert_eq!(p.items.len(), 4);
        assert!(matches!(&p.items[1], Item::Impl(im) if im.methods.len() == 2));
    }

    #[test]
    fn metaprogramming_errors_are_e205() {
        for src in [
            "@nope fn main() -> Int { return 0; }",
            "fn main() -> Int { return nope!(1); }",
            "macro m(x) => m!(x); fn main() -> Int { return m!(1); }",
            "fn f(a: Int) -> Int { return a; } fn main() -> Int { return f(b: 1); }",
            "@derive(Bogus) struct P { x: Int } fn main() -> Int { return 0; }", // closure68-a: Hash is a supported derive now
            "fn main() -> Int { return field_count!(Nope); }",
        ] {
            let err = Parser::new(lex(src).unwrap()).parse_program().unwrap_err();
            assert_eq!(err.code, "E205", "{src}");
        }
    }

    #[test]
    fn struct_lit_vs_if_block() {
        let p = parse(
            "struct P { x: Int } fn main() -> Int { let p: P = P { x: 1 }; if p.x > 0 { return 1; } return 0; }",
        );
        assert_eq!(p.items.len(), 2);
    }

    #[test]
    fn parses_range_at_and_struct_patterns() {
        let p = parse(
            "struct P { x: Int, y: Int } \
             fn main() -> Int { \
                 let a: Int = match 5 { v @ 1..=9 => v, ..0 => 0, 10.. => 1, _ => 2 }; \
                 let p: P = P { x: 1, y: 2 }; \
                 let b: Int = match p { P { x, .. } => x }; \
                 return a + b; \
             }",
        );
        let Item::Fn(main) = &p.items[1] else {
            panic!("expected fn");
        };
        let Stmt::Let { value, .. } = &main.body.stmts[0] else {
            panic!("expected let");
        };
        let ExprKind::Match(_, arms) = &value.kind else {
            panic!("expected match");
        };
        assert!(matches!(
            &arms[0].pattern,
            Pattern::At(name, inner)
                if name == "v"
                    && matches!(
                        **inner,
                        Pattern::Range {
                            lo: Some(RangeBound { value: 1, suffix: None, is_char: false }),
                            hi: Some(RangeBound { value: 9, suffix: None, is_char: false }),
                            inclusive: true
                        }
                    )
        ));
        assert!(matches!(
            arms[1].pattern,
            Pattern::Range {
                lo: None,
                hi: Some(RangeBound {
                    value: 0,
                    suffix: None,
                    is_char: false
                }),
                inclusive: false
            }
        ));
        assert!(matches!(
            arms[2].pattern,
            Pattern::Range {
                lo: Some(RangeBound {
                    value: 10,
                    suffix: None,
                    is_char: false
                }),
                hi: None,
                inclusive: false
            }
        ));
        let Stmt::Let { value, .. } = &main.body.stmts[2] else {
            panic!("expected let");
        };
        let ExprKind::Match(_, arms) = &value.kind else {
            panic!("expected match");
        };
        assert!(matches!(
            &arms[0].pattern,
            Pattern::Struct { name, fields, rest: true }
                if name == "P" && fields.len() == 1 && fields[0].0 == "x"
        ));
    }

    #[test]
    fn let_else_desugars_to_match_over_rest_of_block() {
        let p = parse(
            "fn main() -> Int { \
                 let Some(v) = Option::Some(3) else { return 0; }; \
                 println(v); \
                 return v; \
             }",
        );
        let Item::Fn(main) = &p.items[0] else {
            panic!("expected fn");
        };
        assert!(main.body.stmts.is_empty());
        let tail = main.body.tail.as_ref().expect("match tail");
        let ExprKind::Match(_, arms) = &tail.kind else {
            panic!("expected match tail");
        };
        assert_eq!(arms.len(), 2);
        assert!(matches!(&arms[0].pattern, Pattern::Variant(name, _) if name == "Some"));
        assert!(matches!(arms[1].pattern, Pattern::Wildcard));
        let ArmBody::Block(rest) = &arms[0].body else {
            panic!("expected block arm");
        };
        assert_eq!(rest.stmts.len(), 2);
    }

    #[test]
    fn pattern_let_errors_are_e002() {
        for src in [
            // refutable pattern without else
            "fn main() -> Int { let Some(v) = Option::Some(1); return v; }",
            // else block that falls through
            "fn main() -> Int { let Some(v) = Option::Some(1) else { println(0); }; return v; }",
            // irrefutable pattern with else
            "struct P { x: Int } fn main() -> Int { let P { x } = P { x: 1 } else { return 0; }; return x; }",
            // if let with a plain binding
            "fn main() -> Int { if let v = 1 { println(v); } return 0; }",
            // bare range
            "fn main() -> Int { return match 1 { .. => 1, _ => 0 }; }",
            // duplicate struct-pattern field
            "struct P { x: Int } fn main() -> Int { let p: P = P { x: 1 }; return match p { P { x, x: y } => x + y }; }",
        ] {
            let err = Parser::new(lex(src).unwrap()).parse_program().unwrap_err();
            assert_eq!(err.code, "E002", "{src}");
        }
    }
}

/// Syntactic encoding of a type expression for generic
/// trait uses (`Converter<List<Int>>` -> `Converter$List$Int`).
fn encode_type_expr(t: &TypeExpr) -> String {
    match t {
        TypeExpr::Named(name, _) => name.clone(),
        TypeExpr::Generic(name, args, _) => {
            let mut out = name.clone();
            for a in args {
                out.push('$');
                out.push_str(&encode_type_expr(a));
            }
            out
        }
        TypeExpr::List(inner, _) => format!("List${}", encode_type_expr(inner)),
        TypeExpr::Option(inner, _) => format!("Option${}", encode_type_expr(inner)),
        TypeExpr::Ref(_, inner, _) => format!("Ref${}", encode_type_expr(inner)),
        TypeExpr::Tuple(items, _) => {
            let mut out = "Tuple".to_string();
            for i in items {
                out.push('$');
                out.push_str(&encode_type_expr(i));
            }
            out
        }
        other => format!("{other:?}"),
    }
}
