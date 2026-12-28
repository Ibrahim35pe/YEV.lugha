use crate::diag::Span;

#[derive(Clone, Debug, PartialEq)]
pub enum TypeExpr {
    Named(String, Span),
    Option(Box<TypeExpr>, Span),
    Result(Box<TypeExpr>, Box<TypeExpr>, Span),
    List(Box<TypeExpr>, Span),
    Tuple(Vec<TypeExpr>, Span),
    Generic(String, Vec<TypeExpr>, Span),
    Fn(Vec<TypeExpr>, Box<TypeExpr>, Span),
    Ref(bool, Box<TypeExpr>, Span), // & / &mut
}

/// Closure30-a: bound associated-type constraints
/// (`T: Iter<Item = Int>`) ride in the bound string
/// after the encoded trait use:
/// `Iter#Item=<type>;Other=<type>`, multiple bounds
/// still joined with `+`. The binding type uses a
/// self-delimiting encoding (length-prefixed names)
/// because the `$`-encoding of trait arguments is
/// lossy for `Result`/tuple/fn types and cannot carry
/// a renamed (`alias$Type`) name unambiguously. The
/// associated-type name itself is stored plainly and
/// is never import-renamed; the binding type is.
pub fn encode_bound_type(t: &TypeExpr) -> String {
    match t {
        TypeExpr::Named(name, _) => format!("n{}:{}", name.len(), name),
        TypeExpr::Generic(name, args, _) => format!(
            "g{}:{}({})",
            name.len(),
            name,
            args.iter()
                .map(encode_bound_type)
                .collect::<Vec<_>>()
                .join(",")
        ),
        TypeExpr::Option(inner, _) => format!("o({})", encode_bound_type(inner)),
        TypeExpr::List(inner, _) => format!("l({})", encode_bound_type(inner)),
        TypeExpr::Result(a, b, _) => {
            format!("r({},{})", encode_bound_type(a), encode_bound_type(b))
        }
        TypeExpr::Tuple(items, _) => format!(
            "t({})",
            items
                .iter()
                .map(encode_bound_type)
                .collect::<Vec<_>>()
                .join(",")
        ),
        TypeExpr::Fn(params, ret, _) => format!(
            "f({}>{})",
            params
                .iter()
                .map(encode_bound_type)
                .collect::<Vec<_>>()
                .join(","),
            encode_bound_type(ret)
        ),
        TypeExpr::Ref(mutable, inner, _) => format!(
            "{}({})",
            if *mutable { "m" } else { "b" },
            encode_bound_type(inner)
        ),
    }
}

fn decode_bound_type_at(s: &str, pos: &mut usize) -> Option<TypeExpr> {
    let bytes = s.as_bytes();
    let tag = *bytes.get(*pos)? as char;
    *pos += 1;
    let span = Span::default();
    let name = |pos: &mut usize| -> Option<String> {
        let start = *pos;
        while bytes.get(*pos).is_some_and(|b| b.is_ascii_digit()) {
            *pos += 1;
        }
        if start == *pos || bytes.get(*pos) != Some(&b':') {
            return None;
        }
        let len: usize = s[start..*pos].parse().ok()?;
        *pos += 1;
        let end = pos.checked_add(len)?;
        let name = s.get(*pos..end)?.to_string();
        *pos = end;
        Some(name)
    };
    let expect = |pos: &mut usize, c: u8| -> Option<()> {
        if bytes.get(*pos) == Some(&c) {
            *pos += 1;
            Some(())
        } else {
            None
        }
    };
    let list = |pos: &mut usize, end: u8| -> Option<Vec<TypeExpr>> {
        let mut out = Vec::new();
        if bytes.get(*pos) == Some(&end) {
            *pos += 1;
            return Some(out);
        }
        loop {
            out.push(decode_bound_type_at(s, pos)?);
            if bytes.get(*pos) == Some(&b',') {
                *pos += 1;
            } else {
                expect(pos, end)?;
                return Some(out);
            }
        }
    };
    match tag {
        'n' => Some(TypeExpr::Named(name(pos)?, span)),
        'g' => {
            let name = name(pos)?;
            expect(pos, b'(')?;
            let args = list(pos, b')')?;
            Some(TypeExpr::Generic(name, args, span))
        }
        'o' => {
            expect(pos, b'(')?;
            let inner = decode_bound_type_at(s, pos)?;
            expect(pos, b')')?;
            Some(TypeExpr::Option(Box::new(inner), span))
        }
        'l' => {
            expect(pos, b'(')?;
            let inner = decode_bound_type_at(s, pos)?;
            expect(pos, b')')?;
            Some(TypeExpr::List(Box::new(inner), span))
        }
        'r' => {
            expect(pos, b'(')?;
            let a = decode_bound_type_at(s, pos)?;
            expect(pos, b',')?;
            let b = decode_bound_type_at(s, pos)?;
            expect(pos, b')')?;
            Some(TypeExpr::Result(Box::new(a), Box::new(b), span))
        }
        't' => {
            expect(pos, b'(')?;
            Some(TypeExpr::Tuple(list(pos, b')')?, span))
        }
        'f' => {
            expect(pos, b'(')?;
            let params = list(pos, b'>')?;
            let ret = decode_bound_type_at(s, pos)?;
            expect(pos, b')')?;
            Some(TypeExpr::Fn(params, Box::new(ret), span))
        }
        'b' | 'm' => {
            expect(pos, b'(')?;
            let inner = decode_bound_type_at(s, pos)?;
            expect(pos, b')')?;
            Some(TypeExpr::Ref(tag == 'm', Box::new(inner), span))
        }
        _ => None,
    }
}

/// Decode one encoded binding type; the whole string
/// must be consumed.
pub fn decode_bound_type(s: &str) -> Option<TypeExpr> {
    let mut pos = 0;
    let ty = decode_bound_type_at(s, &mut pos)?;
    (pos == s.len()).then_some(ty)
}

/// The associated-type bindings of one bound part
/// (`Iter#Item=<type>` -> `[("Item", Int)]`); empty
/// for a plain bound. A part that does not decode
/// yields no bindings (it cannot be produced by the
/// parser; validation reports the trait as unknown).
pub fn bound_assoc_bindings(part: &str) -> Vec<(String, TypeExpr)> {
    let Some((_, rest)) = part.split_once('#') else {
        return Vec::new();
    };
    rest.split(';')
        .filter_map(|one| {
            let (aname, enc) = one.split_once('=')?;
            Some((aname.to_string(), decode_bound_type(enc)?))
        })
        .collect()
}

/// The trait use of one bound part, without its
/// associated-type bindings.
pub fn bound_part_trait(part: &str) -> &str {
    part.split('#').next().unwrap_or(part)
}

/// Rewrite the binding types of one bound part in
/// place (import renaming); the associated-type
/// names are not references and stay untouched.
pub fn map_bound_assoc_types(part: &str, f: &mut dyn FnMut(&mut TypeExpr)) -> String {
    let Some((trait_use, _)) = part.split_once('#') else {
        return part.to_string();
    };
    let binds = bound_assoc_bindings(part);
    if binds.is_empty() {
        return part.to_string();
    }
    let rendered: Vec<String> = binds
        .into_iter()
        .map(|(aname, mut ty)| {
            f(&mut ty);
            format!("{aname}={}", encode_bound_type(&ty))
        })
        .collect();
    format!("{trait_use}#{}", rendered.join(";"))
}

/// Display form of an encoded trait use (`Conv$Int` ->
/// `Conv<Int>`, `Conv$List$Int` -> `Conv<List<Int>>`).
/// The encoding is lossy for nested user generics (their
/// arity is not recorded), so those decode flat, as the
/// associated-binding display already did; a plain or
/// scope-renamed name displays as written/base name.
/// Closure54-a: bound/dyn/implements diagnostics printed
/// the raw encoding (`unknown trait \`List$Int\``).
pub fn display_trait_use(name: &str) -> String {
    fn decode(segs: &[&str], pos: &mut usize) -> String {
        let Some(head) = segs.get(*pos) else {
            return "?".to_string();
        };
        *pos += 1;
        let arity = match *head {
            "List" | "Option" | "Ref" => 1,
            "Result" => 2,
            _ => 0,
        };
        if arity == 0 || *pos >= segs.len() {
            return head.to_string();
        }
        let mut args = Vec::new();
        for _ in 0..arity {
            if *pos < segs.len() {
                args.push(decode(segs, pos));
            }
        }
        format!("{head}<{}>", args.join(", "))
    }
    // A scope-renamed declaration (`$scope$<hash>$Clone`,
    // optionally with encoded arguments after the base
    // name) displays under its written name.
    let name = match name.strip_prefix("$scope$") {
        Some(rest) => match rest.split_once('$') {
            Some((hash, base))
                if hash.len() == 16 && hash.chars().all(|c| c.is_ascii_hexdigit()) =>
            {
                base
            }
            _ => name,
        },
        None => name,
    };
    if !name.contains('$') || name.starts_with('$') {
        return name.to_string();
    }
    let segs: Vec<&str> = name.split('$').collect();
    let mut pos = 0;
    let head = decode(&segs, &mut pos);
    if pos >= segs.len() {
        return head;
    }
    // Remaining segments are the trait's own type
    // arguments (`Conv$Int$String` -> `Conv<Int, String>`),
    // each decoded with the builtin arities above. When
    // the head already consumed arguments it was a
    // builtin generic used as a trait (`List$Int`), and
    // there are no remaining segments.
    let mut args = Vec::new();
    while pos < segs.len() {
        args.push(decode(&segs, &mut pos));
    }
    format!("{head}<{}>", args.join(", "))
}

/// Display form of a bound (`Iter<Item = Int> +
/// Named`) for signatures in tools/LSP; a preserving
/// parse already stores the display form.
pub fn display_bound(bound: &str) -> String {
    fn ty(t: &TypeExpr) -> String {
        match t {
            TypeExpr::Named(name, _) => name.clone(),
            TypeExpr::Generic(name, args, _) if name == "$dyn" => match args.first() {
                Some(TypeExpr::Named(trait_name, _)) => {
                    let binds: Vec<String> = args[1..]
                        .iter()
                        .filter_map(|a| match a {
                            TypeExpr::Generic(bname, bargs, _)
                                if bname == "$assoc_bind" && bargs.len() == 2 =>
                            {
                                match &bargs[0] {
                                    TypeExpr::Named(aname, _) => {
                                        Some(format!("{aname} = {}", ty(&bargs[1])))
                                    }
                                    _ => None,
                                }
                            }
                            _ => None,
                        })
                        .collect();
                    if binds.is_empty() {
                        format!("dyn {trait_name}")
                    } else {
                        format!("dyn {trait_name}<{}>", binds.join(", "))
                    }
                }
                _ => "dyn ?".to_string(),
            },
            TypeExpr::Generic(name, args, _) if name == "$assoc" && args.len() >= 2 => {
                format!("{}::{}", ty(&args[0]), ty(&args[1]))
            }
            TypeExpr::Generic(name, args, _) => format!(
                "{name}<{}>",
                args.iter().map(ty).collect::<Vec<_>>().join(", ")
            ),
            TypeExpr::Option(inner, _) => format!("Option<{}>", ty(inner)),
            TypeExpr::List(inner, _) => format!("List<{}>", ty(inner)),
            TypeExpr::Result(a, b, _) => format!("Result<{}, {}>", ty(a), ty(b)),
            TypeExpr::Tuple(items, _) => {
                format!("({})", items.iter().map(ty).collect::<Vec<_>>().join(", "))
            }
            TypeExpr::Fn(params, ret, _) => format!(
                "fn({}) -> {}",
                params.iter().map(ty).collect::<Vec<_>>().join(", "),
                ty(ret)
            ),
            TypeExpr::Ref(mutable, inner, _) => {
                format!("&{}{}", if *mutable { "mut " } else { "" }, ty(inner))
            }
        }
    }
    bound
        .split('+')
        .map(|part| {
            let trait_use = bound_part_trait(part);
            let binds = bound_assoc_bindings(part);
            if binds.is_empty() {
                display_trait_use(trait_use)
            } else {
                // `Conv$Int` + bindings displays as
                // `Conv<Int, Out = String>`.
                let shown = display_trait_use(trait_use);
                let binds: Vec<String> = binds
                    .iter()
                    .map(|(aname, aty)| format!("{aname} = {}", ty(aty)))
                    .collect();
                match shown.strip_suffix('>') {
                    Some(head) => format!("{head}, {}>", binds.join(", ")),
                    None => format!("{shown}<{}>", binds.join(", ")),
                }
            }
        })
        .collect::<Vec<_>>()
        .join(" + ")
}

#[derive(Clone, Debug)]
pub struct Program {
    pub items: Vec<Item>,
    /// True when this file used a metaprogramming form
    /// (annotation/`@derive`, macro definition or invocation,
    /// reflection form, named argument, default parameter,
    /// contract clause, loop/class invariant, actor). In a
    /// normal parse those forms are expanded away and `items`
    /// no longer contains the source form; in a
    /// source-preserving parse (`Parser::preserve_source`, the
    /// formatter's parse) `items` carries the written form.
    // Retained parse-mode record (see doc above); the
    // formatter distinguishes the two parses by `items`
    // content today, this flag is the explicit marker.
    #[allow(dead_code)]
    pub meta_expanded: bool,
}

/// A `@name` / `@name(args)` annotation (chapter 14, metaprogramming).
///
/// Annotations, macros, derive and compile-time reflection are
/// expanded by the parser into ordinary items/expressions before
/// checking (see `docs/GRAMMAR.ebnf`, "Metaprogramming"), so no
/// annotation node survives into a checked `Program`. The one
/// exception is enforcement data the checker needs across files
/// (`@deprecated`, `@must_use`, `@allow(deprecated)`), which the
/// parser records as synthetic constants named
/// `$meta$<kind>$<key>`; user code cannot write `$` in an
/// identifier, so these names cannot collide with or be forged by
/// source code. This mirrors the existing `$async_fn` / `Task$…`
/// encodings.
#[derive(Clone, Debug)]
pub struct Annotation {
    pub name: String,
    pub args: Vec<AnnArg>,
    pub span: Span,
}

#[derive(Clone, Debug)]
pub enum AnnArg {
    Ident(String, Span),
    Str(String, Span),
}

/// Prefix of synthetic metaprogramming constants (see above).
pub const META_PREFIX: &str = "$meta$";

#[derive(Clone, Debug, PartialEq)]
pub enum ImportKind {
    All,
    Alias(String),
    Names(Vec<(String, Option<String>)>),
    Reexport,
    /// Closure24: `pub import "x" { foo as bar };` —
    /// a names import whose renamed declarations,
    /// macros and contract/reflection seed are
    /// re-exported under the renamed names.
    ReexportNames(Vec<(String, Option<String>)>),
    /// Closure26: `pub import "x" as alias;` — an
    /// alias import whose qualifier is re-exported:
    /// importers of this file reach the copy as
    /// `alias::name`; plain names are not brought in.
    ReexportAlias(String),
}

#[derive(Clone, Debug)]
pub enum Item {
    /// path, span, kind, cfg condition (`linux`, `!windows`)
    Import(String, Span, ImportKind, Option<String>),
    Fn(FnDecl),
    Struct(StructDecl),
    Enum(EnumDecl),
    Const(ConstDecl),
    Impl(ImplDecl),
    Trait(TraitDecl),
    TypeAlias(TypeAliasDecl),
    /// A macro definition `macro name(params) => body;`.
    /// Only a source-preserving parse produces this item; a
    /// normal parse registers the macro for expansion and it
    /// never becomes an item.
    Macro(MacroDecl),
    /// An `actor Name { fields..., fn handlers... }`
    /// declaration. Only a source-preserving parse produces
    /// this item; a normal parse desugars it into state /
    /// message / handle items.
    Actor(ActorDecl),
    /// A class using any inheritance-era form (`extends`,
    /// `implements`, `abstract`/`final`/`sealed`, a visibility
    /// modifier, a field default, or an `abstract`/`final`/
    /// `override` method). A plain `class Name { ... }` keeps
    /// the historical desugaring to struct + impl (plus a
    /// synthetic `$class$Name` marker constant so the checker
    /// knows it is a class and may be extended); see
    /// docs/INHERITANCE.md.
    Class(ClassDecl),
}

/// `macro name(params) => body;` as written (formatter only).
#[derive(Clone, Debug)]
pub struct MacroDecl {
    pub name: String,
    pub span: Span,
    pub params: Vec<String>,
    /// Last parameter written `rest...`: it collects every
    /// remaining argument into a list (closure16-e).
    pub variadic: bool,
    pub body: Expr,
}

/// `actor Name<T...> { fields..., fn handlers... }` as written
/// (formatter only). Fields and handlers keep their source
/// spans so the printer can interleave them as written.
#[derive(Clone, Debug)]
pub struct ActorDecl {
    pub name: String,
    pub span: Span,
    pub type_params: Vec<String>,
    pub fields: Vec<(String, TypeExpr, Span)>,
    pub methods: Vec<FnDecl>,
}

/// Member visibility (specification chapter 9). The parser
/// resolves defaults: fields of an extended class are `Private`
/// unless written otherwise (the specification default), fields
/// of a plain class stay `Public` for compatibility, and methods
/// are `Public` unless written otherwise.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Visibility {
    Public,
    Protected,
    Private,
}

impl Visibility {
    pub fn keyword(self) -> &'static str {
        match self {
            Visibility::Public => "pub",
            Visibility::Protected => "protected",
            Visibility::Private => "private",
        }
    }
    /// Restrictiveness rank: a larger rank is less visible. An
    /// override may widen visibility, never narrow it.
    pub fn rank(self) -> u8 {
        match self {
            Visibility::Public => 0,
            Visibility::Protected => 1,
            Visibility::Private => 2,
        }
    }
}

#[derive(Clone, Debug)]
pub struct ClassDecl {
    pub name: String,
    pub span: Span,
    /// `class Box<T: Bound, ...>`: generic class type
    /// parameters (empty for a non-generic class). A generic
    /// class is a template; each concrete use monomorphizes
    /// to its own class in the checker (docs/closure-langtools.md).
    pub type_params: Vec<(String, Option<String>)>,
    /// `extends Parent` (single inheritance, specification 9.2).
    pub parent: Option<(String, Span)>,
    /// Type arguments of a generic parent:
    /// `extends Box<Int>` / `extends Box<T>`.
    pub parent_args: Vec<TypeExpr>,
    /// `@derive(Clone, Eq, ...)` names on an extended or
    /// generic class. The checker synthesizes these methods
    /// once the flattened (inherited + own) field set is
    /// known; empty in a source-preserving parse, where
    /// `annotations` carries the written form.
    pub derives: Vec<String>,
    /// `implements Trait, ...`: each named trait/interface must
    /// be implemented for this class or inherited from an
    /// ancestor (checked in the checker).
    pub implements: Vec<(String, Span)>,
    pub is_abstract: bool,
    pub is_final: bool,
    /// `sealed`: abstract, and direct subclasses may only be
    /// declared in the same source file.
    pub is_sealed: bool,
    pub fields: Vec<ClassField>,
    pub methods: Vec<ClassMethod>,
    /// Annotations as written (`@derive(...)` on a plain
    /// class); empty in a normal parse, where they are
    /// expanded away. Only the formatter reads this.
    pub annotations: Vec<Annotation>,
    /// `invariant expr` clauses as written, in source order
    /// (their spans interleave with fields/methods when
    /// printing). Empty in a normal parse, where invariants
    /// are wrapped around methods instead.
    pub invariants: Vec<Expr>,
    /// Identity of the source file this declaration was parsed
    /// from (one id per `parse_program` call), for `sealed`.
    pub file_id: u64,
}

#[derive(Clone, Debug)]
pub struct ClassField {
    pub name: String,
    pub span: Span,
    pub vis: Visibility,
    /// Whether the visibility was written in the source; the
    /// formatter prints it only then (the default is
    /// re-derived on re-parse).
    pub vis_written: bool,
    pub ty: TypeExpr,
    /// `field: Type = expr`: evaluated at each construction
    /// that omits the field, in root-to-leaf declaration order.
    pub default: Option<Expr>,
    /// `lazy field: Type = expr` as written (formatter
    /// only; a normal parse expands it to a hidden cache
    /// field plus a getter).
    pub is_lazy: bool,
    /// `static field: Type = expr` as written (formatter
    /// only; a normal parse emits a `$static$…` item).
    pub is_static: bool,
}

#[derive(Clone, Debug)]
pub struct ClassMethod {
    pub vis: Visibility,
    /// Whether the visibility was written in the source.
    pub vis_written: bool,
    pub is_abstract: bool,
    pub is_final: bool,
    pub is_override: bool,
    /// The declaration; an abstract method's body is an empty
    /// block and is never checked or lowered.
    pub decl: FnDecl,
}

/// `generator fn` / `lazy generator fn` as written. In a
/// normal parse the body is rewritten (list accumulation /
/// producer thread) and `ret` becomes `List<T>` /
/// `Generator<T>`; in a source-preserving parse the body and
/// return type stay as written and this records the kind.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum GeneratorKind {
    None,
    Eager,
    Lazy,
}

#[derive(Clone, Debug)]
pub struct FnDecl {
    pub name: String,
    /// `async fn` (or the specification form `fn f() async -> T`):
    /// calling it spawns the body on its own thread and returns
    /// `Task<ret>`; `await` inside the body joins a task. See
    /// docs/GRAMMAR.ebnf for the exact (thread-backed) semantics.
    pub is_async: bool,
    /// Written as `fn f(...) async -> T` (formatter only;
    /// `is_async` carries the semantics either way).
    pub async_postfix: bool,
    /// Written as `init(params) { ... }` in a class/impl
    /// (formatter only; semantics are `fn new(...) -> Self`).
    pub is_init: bool,
    pub span: Span,
    pub type_params: Vec<(String, Option<String>)>,
    pub params: Vec<(String, TypeExpr, Span)>,
    pub ret: TypeExpr,
    pub body: Block,
    /// Source-form data for the formatter. In a normal parse
    /// annotations/defaults/contracts are expanded away and
    /// these stay empty/`None`; a source-preserving parse
    /// fills them and keeps `body` as written.
    pub annotations: Vec<Annotation>,
    /// Default value per parameter, parallel to `params`
    /// (empty when no parameter has a default).
    pub defaults: Vec<Option<Expr>>,
    /// Last parameter is variadic (`xs: ...Int`): its type
    /// is `List<Int>` and calls collect trailing arguments.
    pub variadic: bool,
    /// `pure` / `inline` / `noinline` / `tailrec` modifiers.
    pub is_pure: bool,
    pub is_inline: bool,
    pub is_noinline: bool,
    pub is_tailrec: bool,
    pub is_static: bool,
    pub requires: Vec<Expr>,
    pub ensures: Vec<Expr>,
    pub generator: GeneratorKind,
    /// `impl`-method modifiers as written (`pub`/`protected`/
    /// `private`, `final`, `override`); class methods carry
    /// theirs on `ClassMethod`. The checker reads the
    /// `$meta$…` constants a normal parse also emits.
    pub vis: Option<Visibility>,
    pub is_final: bool,
    pub is_override: bool,
}

#[derive(Clone, Debug)]
pub struct StructDecl {
    pub name: String,
    pub span: Span,
    pub type_params: Vec<String>,
    pub fields: Vec<(String, TypeExpr, Span)>,
    /// Annotations as written (`@derive(...)`); formatter only.
    pub annotations: Vec<Annotation>,
    /// `@derive(...)` names on a generic struct: the checker
    /// synthesizes per concrete instance (a plain struct's
    /// derives are expanded by the parser instead).
    pub derives: Vec<String>,
    /// Field annotations as written (formatter only;
    /// `@deprecated` on a field, closure16-e).
    pub member_annotations: Vec<(String, Vec<Annotation>)>,
    /// `lazy`/`static` fields as written (formatter only;
    /// empty in a normal parse, where they expand to a
    /// cache field + getter / a `$static$` cell).
    /// (is_lazy, name, type, initializer, span)
    pub special_fields: Vec<(bool, String, TypeExpr, Expr, Span)>,
}

#[derive(Clone, Debug)]
pub struct EnumDecl {
    pub name: String,
    pub span: Span,
    pub type_params: Vec<String>,
    pub variants: Vec<(String, Vec<TypeExpr>, Span)>,
    /// Annotations as written (`@derive(...)`); formatter only.
    pub annotations: Vec<Annotation>,
    /// `@derive(...)` names on a generic enum (checker
    /// synthesis per instance, like a generic struct).
    pub derives: Vec<String>,
    /// Variant annotations as written (formatter only).
    pub member_annotations: Vec<(String, Vec<Annotation>)>,
}

#[derive(Clone, Debug)]
pub struct ConstDecl {
    pub name: String,
    pub span: Span,
    pub ty: TypeExpr,
    pub value: Expr,
    /// Annotations as written (`@deprecated(...)`); formatter only.
    pub annotations: Vec<Annotation>,
}

#[derive(Clone, Debug)]
pub struct ImplDecl {
    pub type_name: String,
    pub trait_name: Option<String>,
    pub span: Span,
    pub methods: Vec<FnDecl>,
    /// Written as `companion Name { ... }` (formatter only;
    /// a normal parse expands statics to `$static$` cells).
    pub companion: bool,
    pub companion_statics: Vec<(String, TypeExpr, Expr, Span)>,
    /// Associated type assignments (`type Item = Int;`)
    /// in a trait implementation.
    pub assoc_types: Vec<(String, TypeExpr, Span)>,
    /// Type arguments written after the owner type
    /// (`impl Box<T>`, `impl Tr for List<T>`,
    /// `extension Box<T: Clone>`), as written. The parser
    /// used to discard them, so a specialization-looking
    /// header (`impl Tr for List<String>`) silently
    /// applied to every `List`, and unknown/concrete/
    /// nested arguments were never diagnosed; the checker
    /// now requires them to repeat the owner's parameters
    /// (closure54-a). Empty when none were written.
    pub type_args: Vec<TypeExpr>,
    /// Bounds written on those arguments
    /// (`extension Box<T: Clone>`), parallel to
    /// `type_args`; empty for a plain `impl`.
    pub type_arg_bounds: Vec<Option<String>>,
    /// Type arguments written after the trait name
    /// (`impl Conv<Int> for S`), as written; empty for a
    /// non-generic trait or an inherent impl. The
    /// `$`-encoded `trait_name` is lossy for some types,
    /// so trait default-method synthesis (closure55-a)
    /// substitutes from these instead.
    pub trait_args: Vec<TypeExpr>,
}

#[derive(Clone, Debug)]
pub struct TraitDecl {
    pub name: String,
    pub span: Span,
    /// `trait Converter<T>`: type parameter names. A use
    /// `Converter<Int>` instantiates the trait (checker
    /// monomorphization, encoded `Converter$Int`).
    pub type_params: Vec<String>,
    pub methods: Vec<TraitMethod>,
    /// Associated types: (name, default, span).
    pub assoc_types: Vec<(String, Option<TypeExpr>, Span)>,
    /// Closure29-d: supertraits (`trait B: A + C<Item =
    /// Int>`). Implementing `B` requires implementing
    /// each supertrait; a `T: B` bound and `dyn B` see
    /// the supertraits' methods and associated types.
    pub supertraits: Vec<Supertrait>,
    /// Written as `interface` rather than `trait`
    /// (formatter only; the two are synonyms).
    pub is_interface: bool,
    /// Annotations as written (`@deprecated(...)`);
    /// formatter only (closure23 round 2: formatting
    /// used to drop them).
    pub annotations: Vec<Annotation>,
}

/// One supertrait use in a trait declaration:
/// `A`, `Conv<Int>`, or `Iter<Item = Int>` (an
/// associated-type constraint on the supertrait).
#[derive(Clone, Debug)]
pub struct Supertrait {
    pub name: String,
    pub args: Vec<TypeExpr>,
    pub assoc: Vec<(String, TypeExpr, Span)>,
    pub span: Span,
}

#[derive(Clone, Debug)]
pub struct TraitMethod {
    pub name: String,
    /// Closure29-d: generic trait method parameters
    /// (`fn pick<U: Named>(...)`), (name, bound) like
    /// `FnDecl::type_params`. Such a method is callable
    /// on a concrete receiver and through a trait bound
    /// (monomorphised per call); it is not dispatchable
    /// through `dyn` (E205 at the call).
    pub type_params: Vec<(String, Option<String>)>,
    pub is_async: bool,
    /// Closure28-c: `pure fn` trait method; every
    /// implementation must be `pure`, and a `dyn` /
    /// bound call from a `pure fn` is then allowed.
    pub is_pure: bool,
    /// Closure28-c: annotations as written
    /// (`@deprecated` / `@must_use`); the record is
    /// keyed `Trait$method` and governs dyn/bound
    /// dispatch (formatter prints them as written).
    pub annotations: Vec<Annotation>,
    /// Written as `fn f(...) async -> T;` (formatter only).
    pub async_postfix: bool,
    pub span: Span,
    pub params: Vec<(String, TypeExpr, Span)>,
    pub ret: TypeExpr,
    /// Contract clauses as written. A normal parse also
    /// registers them for inheritance; they stay recorded
    /// here so a default method's synthesized copy can be
    /// contract-wrapped per impl (closure55-a).
    pub requires: Vec<Expr>,
    pub ensures: Vec<Expr>,
    /// Default method body (`fn greet(...) -> String {
    /// ... }` in a trait; closure55-a). `None` for a
    /// required method ending in `;`. In a normal parse
    /// the body is synthesized into every `impl` of the
    /// trait that does not provide the method itself, so
    /// checking, dyn dispatch and codegen see an ordinary
    /// impl method; a source-preserving parse keeps it
    /// here for the formatter.
    pub body: Option<Block>,
}

#[derive(Clone, Debug)]
pub struct TypeAliasDecl {
    pub name: String,
    pub span: Span,
    /// Generic parameters with optional trait bounds
    /// (closure63-a): `type Box<T> = List<T>;`,
    /// `type Sorted<T: Ord> = List<T>;`. Empty for a
    /// plain alias. Bounds are stored joined with `+`
    /// exactly as `parse_type_params` records them.
    pub type_params: Vec<(String, Option<String>)>,
    pub ty: TypeExpr,
    /// Annotations as written (`@deprecated(...)`);
    /// formatter only (closure23 round 2).
    pub annotations: Vec<Annotation>,
}

#[derive(Clone, Debug)]
pub struct Block {
    pub stmts: Vec<Stmt>,
    pub tail: Option<Box<Expr>>,
    pub span: Span,
}

/// One segment of an `if let` / `while let` chain as
/// written (formatter only).
#[derive(Clone, Debug)]
pub enum LetChainSeg {
    /// Pattern segment; the span is the `let` keyword, so
    /// the formatter can place comments inside the pattern
    /// exactly (closure21 stage 9).
    Pattern(Pattern, Expr, Span),
    Cond(Expr),
}

/// One segment of an interpolated string `f"...{expr}..."`
/// as written (formatter only; a normal parse desugars to
/// concatenation with `to_string`).
#[derive(Clone, Debug)]
pub enum InterpSeg {
    Text(String),
    Expr(Box<Expr>),
}

#[derive(Clone, Debug)]
pub enum Stmt {
    Let {
        name: String,
        span: Span,
        mutable: bool,
        ty: Option<TypeExpr>,
        value: Expr,
    },
    Assign {
        place: Expr,
        value: Expr,
        span: Span,
        /// `place op= value` when present. Kept as a field (not a new
        /// variant) so the place expression exists exactly once in the
        /// AST and is evaluated exactly once.
        compound: Option<BinOp>,
    },
    Return(Option<Expr>, Span),
    /// `break;` / `break label;` (label names an enclosing loop).
    Break(Option<String>, Span),
    /// `continue;` / `continue label;`.
    Continue(Option<String>, Span),
    If {
        cond: Expr,
        then: Block,
        els: Option<Box<StmtOrBlock>>,
        span: Span,
    },
    While {
        cond: Expr,
        body: Block,
        span: Span,
        /// `label: while ...` / `label: loop ...`
        label: Option<String>,
        /// Written as `loop { ... }` (cond is synthetic `true`).
        is_loop: bool,
        /// Loop contract clauses as written; formatter only
        /// (a normal parse wraps the loop with checks).
        invariants: Vec<Expr>,
        variant: Option<Box<Expr>>,
    },
    For {
        name: String,
        span: Span,
        from: Expr,
        to: Expr,
        inclusive: bool,
        body: Block,
        label: Option<String>,
        invariants: Vec<Expr>,
        variant: Option<Box<Expr>>,
    },
    ForEach {
        name: String,
        /// Destructuring pattern (closure63-a):
        /// `for (a, b) in pairs { ... }`,
        /// `for Point { x, y } in points { ... }`.
        /// When present, `name` is the synthetic
        /// `$for_item` element binding and the pattern
        /// binds the body's names; the pattern must be
        /// exhaustive over the element type (checked
        /// like a one-arm match), so a refutable
        /// pattern is a diagnostic, never a silent
        /// skip. `None` is the plain `for x in xs`.
        pattern: Option<Pattern>,
        span: Span,
        iter: Expr,
        body: Block,
        label: Option<String>,
        invariants: Vec<Expr>,
        variant: Option<Box<Expr>>,
    },
    LetTuple {
        names: Vec<String>,
        span: Span,
        mutable: bool,
        value: Expr,
    },
    /// `if let PAT = expr && cond { ... } else { ... }` as
    /// written; formatter only (a normal parse desugars the
    /// chain to nested `match`/`if`).
    IfLet {
        segs: Vec<LetChainSeg>,
        then: Block,
        els: Option<Box<StmtOrBlock>>,
        span: Span,
    },
    /// `while let PAT = expr { ... }` as written; formatter
    /// only (a normal parse desugars to `while true` + match).
    WhileLet {
        segs: Vec<LetChainSeg>,
        body: Block,
        label: Option<String>,
        span: Span,
    },
    /// `let PAT = expr else { ... }` / irrefutable pattern
    /// `let` as written; formatter only (a normal parse
    /// desugars to a continuation match over the rest of
    /// the block).
    LetPattern {
        pattern: Pattern,
        mutable: bool,
        value: Expr,
        els: Option<Block>,
        span: Span,
    },
    /// `guard let x = option else { ... }` as written;
    /// formatter only (a normal parse desugars to a
    /// continuation match over the rest of the block).
    GuardLet {
        name: String,
        span: Span,
        value: Expr,
        els: Block,
    },
    /// Local `fn name(...) { ... }` as written; formatter
    /// only (a normal parse hoists it to a mangled
    /// top-level function).
    LocalFn(Box<FnDecl>),
    Expr(Expr),
}

#[derive(Clone, Debug)]
pub enum StmtOrBlock {
    Block(Block),
    If(Box<Stmt>),
}

#[derive(Clone, Debug)]
pub struct Expr {
    pub kind: ExprKind,
    pub span: Span,
}

/// Suffix of a numeric literal (`42i32`, `1.5f32`, `255u8`).
/// Unsuffixed integer literals are `Int` (Int64) and unsuffixed
/// float literals are `Float` (Float64); there is no literal
/// type inference or implicit conversion between numeric types.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum NumSuffix {
    I8,
    I16,
    I32,
    I64,
    U8,
    U16,
    U32,
    U64,
    I128,
    U128,
    F16,
    F32,
    F64,
}

impl NumSuffix {
    pub fn text(self) -> &'static str {
        match self {
            NumSuffix::I8 => "i8",
            NumSuffix::I16 => "i16",
            NumSuffix::I32 => "i32",
            NumSuffix::I64 => "i64",
            NumSuffix::U8 => "u8",
            NumSuffix::U16 => "u16",
            NumSuffix::U32 => "u32",
            NumSuffix::U64 => "u64",
            NumSuffix::I128 => "i128",
            NumSuffix::U128 => "u128",
            NumSuffix::F16 => "f16",
            NumSuffix::F32 => "f32",
            NumSuffix::F64 => "f64",
        }
    }
    /// The YEV type name this suffix denotes (`u8` is `Byte`).
    pub fn type_name(self) -> &'static str {
        match self {
            NumSuffix::I8 => "Int8",
            NumSuffix::I16 => "Int16",
            NumSuffix::I32 => "Int32",
            NumSuffix::I64 => "Int",
            NumSuffix::U8 => "Byte",
            NumSuffix::U16 => "UInt16",
            NumSuffix::U32 => "UInt32",
            NumSuffix::U64 => "UInt64",
            NumSuffix::I128 => "Int128",
            NumSuffix::U128 => "UInt128",
            NumSuffix::F16 => "Float16",
            NumSuffix::F32 => "Float32",
            NumSuffix::F64 => "Float",
        }
    }
    pub fn is_float(self) -> bool {
        matches!(self, NumSuffix::F16 | NumSuffix::F32 | NumSuffix::F64)
    }
    /// Inclusive value range of an integer suffix, as i128 so the
    /// full UInt64 range is representable.
    pub fn int_range(self) -> Option<(i128, i128)> {
        let r = match self {
            NumSuffix::I8 => (i8::MIN as i128, i8::MAX as i128),
            NumSuffix::I16 => (i16::MIN as i128, i16::MAX as i128),
            NumSuffix::I32 => (i32::MIN as i128, i32::MAX as i128),
            NumSuffix::I64 => (i64::MIN as i128, i64::MAX as i128),
            NumSuffix::U8 => (0, u8::MAX as i128),
            NumSuffix::U16 => (0, u16::MAX as i128),
            NumSuffix::U32 => (0, u32::MAX as i128),
            NumSuffix::U64 => (0, u64::MAX as i128),
            NumSuffix::I128 => (i128::MIN, i128::MAX),
            // UInt128 max exceeds i128; the lexer handles
            // the full u128 magnitude separately.
            NumSuffix::U128 => (0, i128::MAX),
            NumSuffix::F16 | NumSuffix::F32 | NumSuffix::F64 => return None,
        };
        Some(r)
    }
}

/// A suffixed numeric or character literal value. Plain `Int` /
/// `Float` literals keep their own `ExprKind` variants; every
/// other scalar literal (including `Char` and byte literals,
/// which are `Byte`) is carried here.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum NumValue {
    Int8(i8),
    Int16(i16),
    Int32(i32),
    Byte(u8),
    UInt16(u16),
    UInt32(u32),
    UInt64(u64),
    Int128(i128),
    UInt128(u128),
    Float16(u16),
    Float32(f32),
    Char(char),
}

impl NumValue {
    pub fn type_name(self) -> &'static str {
        match self {
            NumValue::Int8(_) => "Int8",
            NumValue::Int16(_) => "Int16",
            NumValue::Int32(_) => "Int32",
            NumValue::Byte(_) => "Byte",
            NumValue::UInt16(_) => "UInt16",
            NumValue::UInt32(_) => "UInt32",
            NumValue::UInt64(_) => "UInt64",
            NumValue::Int128(_) => "Int128",
            NumValue::UInt128(_) => "UInt128",
            NumValue::Float16(_) => "Float16",
            NumValue::Float32(_) => "Float32",
            NumValue::Char(_) => "Char",
        }
    }
    /// The 8-byte slot representation: signed integers are
    /// sign-extended, unsigned integers and `Char` codepoints are
    /// zero-extended, `Float32` is its IEEE-754 bit pattern in the
    /// low 32 bits with the high bits zero.
    pub fn slot_bits(self) -> i64 {
        match self {
            NumValue::Int8(v) => v as i64,
            NumValue::Int16(v) => v as i64,
            NumValue::Int32(v) => v as i64,
            NumValue::Byte(v) => v as i64,
            NumValue::UInt16(v) => v as i64,
            NumValue::UInt32(v) => v as i64,
            NumValue::UInt64(v) => v as i64,
            NumValue::Int128(v) => v as i64,
            NumValue::UInt128(v) => v as i64,
            NumValue::Float16(v) => v as i64,
            NumValue::Float32(v) => v.to_bits() as i64,
            NumValue::Char(v) => v as i64,
        }
    }
    /// Build an integer literal value from a suffix and a signed
    /// value, if it fits the suffix's range.
    pub fn from_int(sfx: NumSuffix, value: i128) -> Option<NumValue> {
        let (min, max) = sfx.int_range()?;
        if value < min || value > max {
            return None;
        }
        Some(match sfx {
            NumSuffix::I8 => NumValue::Int8(value as i8),
            NumSuffix::I16 => NumValue::Int16(value as i16),
            NumSuffix::I32 => NumValue::Int32(value as i32),
            NumSuffix::U8 => NumValue::Byte(value as u8),
            NumSuffix::U16 => NumValue::UInt16(value as u16),
            NumSuffix::U32 => NumValue::UInt32(value as u32),
            NumSuffix::U64 => NumValue::UInt64(value as u64),
            NumSuffix::I128 => NumValue::Int128(value),
            NumSuffix::U128 => NumValue::UInt128(value as u128),
            NumSuffix::I64 | NumSuffix::F16 | NumSuffix::F32 | NumSuffix::F64 => return None,
        })
    }
    /// The signed value of an integer literal, if this is one.
    pub fn int_value(self) -> Option<i128> {
        Some(match self {
            NumValue::Int8(v) => v as i128,
            NumValue::Int16(v) => v as i128,
            NumValue::Int32(v) => v as i128,
            NumValue::Byte(v) => v as i128,
            NumValue::UInt16(v) => v as i128,
            NumValue::UInt32(v) => v as i128,
            NumValue::UInt64(v) => v as i128,
            NumValue::Int128(v) => v,
            NumValue::UInt128(v) => v as i128,
            NumValue::Float16(_) | NumValue::Float32(_) | NumValue::Char(_) => return None,
        })
    }
    pub fn suffix(self) -> Option<NumSuffix> {
        Some(match self {
            NumValue::Int8(_) => NumSuffix::I8,
            NumValue::Int16(_) => NumSuffix::I16,
            NumValue::Int32(_) => NumSuffix::I32,
            NumValue::Byte(_) => NumSuffix::U8,
            NumValue::UInt16(_) => NumSuffix::U16,
            NumValue::UInt32(_) => NumSuffix::U32,
            NumValue::UInt64(_) => NumSuffix::U64,
            NumValue::Int128(_) => NumSuffix::I128,
            NumValue::UInt128(_) => NumSuffix::U128,
            NumValue::Float16(_) => NumSuffix::F16,
            NumValue::Float32(_) => NumSuffix::F32,
            NumValue::Char(_) => return None,
        })
    }
    /// Source rendering with suffix, for the formatter.
    pub fn render(self) -> String {
        match self {
            NumValue::Int8(v) => format!("{v}i8"),
            NumValue::Int16(v) => format!("{v}i16"),
            NumValue::Int32(v) => format!("{v}i32"),
            NumValue::Byte(v) => format!("{v}u8"),
            NumValue::UInt16(v) => format!("{v}u16"),
            NumValue::UInt32(v) => format!("{v}u32"),
            NumValue::UInt64(v) => format!("{v}u64"),
            NumValue::Int128(v) => format!("{v}i128"),
            NumValue::UInt128(v) => format!("{v}u128"),
            NumValue::Float16(v) => format!("{}f16", render_float64(f16_to_f64(v))),
            NumValue::Float32(v) => format!("{}f32", render_float32(v)),
            NumValue::Char(v) => render_char_literal(v),
        }
    }
}

/// Shortest round-tripping source rendering of a float
/// literal: decimal or exponential, whichever is shorter
/// (`5e-324`, not 324 decimal digits; `1.5`, not `15e-1`).
/// Always contains `.` or `e` so it re-lexes as a float.
pub fn render_float64(v: f64) -> String {
    let dec = format!("{v}");
    let exp = format!("{v:e}");
    let s = if exp.len() < dec.len() && exp.parse::<f64>() == Ok(v) {
        exp
    } else {
        dec
    };
    if s.contains('.') || s.contains('e') || s.contains("inf") || s.contains("NaN") {
        s
    } else {
        format!("{s}.0")
    }
}

pub fn render_float32(v: f32) -> String {
    let dec = format!("{v}");
    let exp = format!("{v:e}");
    let s = if exp.len() < dec.len() && exp.parse::<f32>() == Ok(v) {
        exp
    } else {
        dec
    };
    if s.contains('.') || s.contains('e') || s.contains("inf") || s.contains("NaN") {
        s
    } else {
        format!("{s}.0")
    }
}

/// IEEE-754 binary16 bits to f64 (exact).
pub fn f16_to_f64(bits: u16) -> f64 {
    let sign = if bits & 0x8000 != 0 { -1.0 } else { 1.0 };
    let exp = ((bits >> 10) & 0x1f) as i32;
    let frac = (bits & 0x3ff) as f64;
    if exp == 0 {
        sign * (frac / 1024.0) * f64::powi(2.0, -14)
    } else if exp == 31 {
        if frac == 0.0 {
            sign * f64::INFINITY
        } else {
            f64::NAN
        }
    } else {
        sign * (1.0 + frac / 1024.0) * f64::powi(2.0, exp - 15)
    }
}

/// f64 to IEEE-754 binary16 bits, round-to-nearest-even.
pub fn f64_to_f16_bits(v: f64) -> u16 {
    if v.is_nan() {
        return 0x7e00;
    }
    let sign: u16 = if v.is_sign_negative() { 0x8000 } else { 0 };
    let a = v.abs();
    if a.is_infinite() || a >= 65520.0 {
        return sign | 0x7c00;
    }
    if a == 0.0 {
        return sign;
    }
    // Scale into mantissa integer with rounding.
    // Closure64-a: values in (2^-25, 2^-24) round to
    // the smallest subnormal, not to zero; the
    // subnormal branch below handles every exp < -14
    // (its scaled value rounds to 0 or 1 there), so
    // there is no early zero return for exp < -24.
    let exp = a.log2().floor() as i32;
    if exp < -14 {
        // Subnormal: value = m * 2^-24, m in 1..1024.
        let m = (a * f64::powi(2.0, 24)).round_ties_even() as u16;
        return sign | m.min(0x3ff + 1).min(0x400);
    }
    let mut e = exp;
    let mut m = ((a / f64::powi(2.0, e) - 1.0) * 1024.0).round_ties_even() as i32;
    if m == 1024 {
        m = 0;
        e += 1;
        if e > 15 {
            return sign | 0x7c00;
        }
    }
    sign | (((e + 15) as u16) << 10) | (m as u16)
}

/// Decimal literal text to IEEE-754 binary16 bits,
/// correctly rounded (round-to-nearest-even) directly
/// from the decimal value (closure64-a). Going through
/// f64 first double-rounds: `1.00048828125000000001f16`
/// is just above the midpoint between 1.0 and the next
/// binary16, so it must round up, but the f64 parse
/// lands exactly on the midpoint and ties-to-even
/// rounds it down to 1.0. The f64 value only seeds a
/// candidate; exact big-integer comparison against the
/// neighbouring midpoints then adjusts it. Returns
/// `None` for text that is not a decimal float literal;
/// overflow returns the infinity bits (the lexer turns
/// that into its out-of-range diagnostic).
pub fn decimal_to_f16_bits(text: &str) -> Option<u16> {
    let bytes = text.as_bytes();
    let mut i = 0usize;
    let mut sign: u16 = 0;
    if i < bytes.len() && (bytes[i] == b'+' || bytes[i] == b'-') {
        if bytes[i] == b'-' {
            sign = 0x8000;
        }
        i += 1;
    }
    let mut digits: Vec<u8> = Vec::new();
    let mut frac_digits: i64 = 0;
    let mut seen_digit = false;
    while i < bytes.len() && bytes[i].is_ascii_digit() {
        digits.push(bytes[i] - b'0');
        seen_digit = true;
        i += 1;
    }
    if i < bytes.len() && bytes[i] == b'.' {
        i += 1;
        while i < bytes.len() && bytes[i].is_ascii_digit() {
            digits.push(bytes[i] - b'0');
            frac_digits += 1;
            seen_digit = true;
            i += 1;
        }
    }
    if !seen_digit {
        return None;
    }
    let mut exp10: i64 = -frac_digits;
    if i < bytes.len() && (bytes[i] == b'e' || bytes[i] == b'E') {
        i += 1;
        let mut neg = false;
        if i < bytes.len() && (bytes[i] == b'+' || bytes[i] == b'-') {
            neg = bytes[i] == b'-';
            i += 1;
        }
        if i >= bytes.len() || !bytes[i].is_ascii_digit() {
            return None;
        }
        let mut e: i64 = 0;
        while i < bytes.len() && bytes[i].is_ascii_digit() {
            e = e
                .saturating_mul(10)
                .saturating_add((bytes[i] - b'0') as i64);
            i += 1;
        }
        exp10 = if neg {
            exp10.saturating_sub(e)
        } else {
            exp10.saturating_add(e)
        };
    }
    if i != bytes.len() {
        return None;
    }
    // Strip leading zeros; an all-zero literal is zero.
    let first = digits.iter().position(|&d| d != 0);
    let Some(first) = first else {
        return Some(sign);
    };
    let mut digits = digits[first..].to_vec();
    // Strip trailing zeros into the exponent.
    while digits.last() == Some(&0) {
        digits.pop();
        exp10 += 1;
    }
    // Decimal magnitude: value is in
    // [10^mag, 10^(mag+1)). Above 65520 (the overflow
    // midpoint) is infinity; below 1e-8 is under half
    // the smallest subnormal (2^-25 ~= 2.98e-8).
    let mag = exp10 + digits.len() as i64 - 1;
    if mag > 4 {
        return Some(sign | 0x7c00);
    }
    if mag < -8 {
        return Some(sign);
    }
    // Keep 50 significant digits; dropped nonzero digits
    // become a sticky bit for exact midpoint compares.
    let mut sticky = false;
    if digits.len() > 50 {
        sticky = digits[50..].iter().any(|&d| d != 0);
        exp10 += (digits.len() - 50) as i64;
        digits.truncate(50);
    }
    let mut d = BigUint::zero();
    for &digit in &digits {
        d.mul_small(10);
        d.add_small(digit as u32);
    }
    // Candidate from the f64 parse (within one binary16
    // step of the true result), then exact adjustment.
    let approx: f64 = text.parse().ok()?;
    let mut cand = f64_to_f16_bits(approx) & 0x7fff;
    // Midpoint between magnitude bits `b` and `b + 1`
    // as `m * 2^k`, for b in 0..=0x7bff (0x7c00 is inf,
    // whose midpoint with 65504 is 65520).
    let midpoint = |b: u16| -> (u64, i32) {
        let sig = |bits: u16| -> (u64, i32) {
            let exp = ((bits >> 10) & 0x1f) as i32;
            let frac = (bits & 0x3ff) as u64;
            if exp == 0 {
                (frac, -24)
            } else if exp == 31 {
                // Infinity as the next value above 65504:
                // 65536 = 2048 * 2^5, one step up.
                (2048, 5)
            } else {
                (1024 + frac, exp - 25)
            }
        };
        let (s1, t1) = sig(b);
        let (s2, t2) = sig(b + 1);
        let t = t1.min(t2);
        let m = (s1 << (t1 - t)) + (s2 << (t2 - t));
        (m, t - 1)
    };
    // Compare the decimal value with `m * 2^k` exactly.
    let cmp_binary = |m: u64, k: i32| -> std::cmp::Ordering {
        let mut lhs = d.clone();
        let mut rhs = BigUint::from_u64(m);
        if exp10 >= 0 {
            for _ in 0..exp10 {
                lhs.mul_small(10);
            }
        } else {
            for _ in 0..(-exp10) {
                rhs.mul_small(10);
            }
        }
        if k >= 0 {
            rhs.shl(k as usize);
        } else {
            lhs.shl((-k) as usize);
        }
        match lhs.cmp(&rhs) {
            std::cmp::Ordering::Equal if sticky => std::cmp::Ordering::Greater,
            other => other,
        }
    };
    loop {
        if cand < 0x7c00 {
            let (m, k) = midpoint(cand);
            match cmp_binary(m, k) {
                std::cmp::Ordering::Greater => {
                    cand += 1;
                    continue;
                }
                std::cmp::Ordering::Equal if cand % 2 == 1 => {
                    cand += 1;
                    continue;
                }
                _ => {}
            }
        }
        if cand > 0 {
            let (m, k) = midpoint(cand - 1);
            match cmp_binary(m, k) {
                std::cmp::Ordering::Less => {
                    cand -= 1;
                    continue;
                }
                std::cmp::Ordering::Equal if cand % 2 == 1 => {
                    cand -= 1;
                    continue;
                }
                _ => {}
            }
        }
        break;
    }
    Some(sign | cand)
}

/// Minimal big unsigned integer for exact decimal to
/// binary16 rounding (closure64-a): little-endian
/// base-2^32 limbs, multiply/add by a small value,
/// shift left, compare.
#[derive(Clone)]
struct BigUint {
    limbs: Vec<u32>,
}

impl BigUint {
    fn zero() -> Self {
        BigUint { limbs: Vec::new() }
    }

    fn from_u64(v: u64) -> Self {
        let mut out = BigUint {
            limbs: vec![v as u32, (v >> 32) as u32],
        };
        out.normalize();
        out
    }

    fn normalize(&mut self) {
        while self.limbs.last() == Some(&0) {
            self.limbs.pop();
        }
    }

    fn mul_small(&mut self, m: u32) {
        let mut carry: u64 = 0;
        for limb in &mut self.limbs {
            let cur = *limb as u64 * m as u64 + carry;
            *limb = cur as u32;
            carry = cur >> 32;
        }
        while carry != 0 {
            self.limbs.push(carry as u32);
            carry >>= 32;
        }
    }

    fn add_small(&mut self, a: u32) {
        let mut carry = a as u64;
        let mut i = 0;
        while carry != 0 {
            if i == self.limbs.len() {
                self.limbs.push(0);
            }
            let cur = self.limbs[i] as u64 + carry;
            self.limbs[i] = cur as u32;
            carry = cur >> 32;
            i += 1;
        }
    }

    fn shl(&mut self, bits: usize) {
        if self.limbs.is_empty() || bits == 0 {
            return;
        }
        let words = bits / 32;
        let rem = bits % 32;
        if rem != 0 {
            let mut carry: u32 = 0;
            for limb in &mut self.limbs {
                let next = *limb >> (32 - rem);
                *limb = (*limb << rem) | carry;
                carry = next;
            }
            if carry != 0 {
                self.limbs.push(carry);
            }
        }
        if words != 0 {
            let mut out = vec![0u32; words];
            out.append(&mut self.limbs);
            self.limbs = out;
        }
    }

    fn cmp(&self, other: &Self) -> std::cmp::Ordering {
        if self.limbs.len() != other.limbs.len() {
            return self.limbs.len().cmp(&other.limbs.len());
        }
        for i in (0..self.limbs.len()).rev() {
            if self.limbs[i] != other.limbs[i] {
                return self.limbs[i].cmp(&other.limbs[i]);
            }
        }
        std::cmp::Ordering::Equal
    }
}

/// Source rendering of a character literal, escaping as needed.
pub fn render_char_literal(c: char) -> String {
    match c {
        '\n' => "'\\n'".into(),
        '\t' => "'\\t'".into(),
        '\r' => "'\\r'".into(),
        '\0' => "'\\0'".into(),
        '\\' => "'\\\\'".into(),
        '\'' => "'\\''".into(),
        c if (c as u32) < 0x20 || (c as u32) == 0x7f => format!("'\\u{{{:x}}}'", c as u32),
        c => format!("'{c}'"),
    }
}

/// One bound of an integer or Char range pattern. `value` is the
/// signed bound (i128 so UInt64 bounds fit; a Char bound carries
/// its codepoint); `suffix` records the written suffix, if any —
/// a suffixed bound must match the scrutinee type, an unsuffixed
/// bound adopts any integer scrutinee type it fits in (or Char,
/// when the value is a valid codepoint range end). `is_char`
/// marks a bound written as a Char literal (`'a'..='c'`), which
/// only matches a Char scrutinee.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RangeBound {
    pub value: i128,
    pub suffix: Option<NumSuffix>,
    pub is_char: bool,
}

#[derive(Clone, Debug)]
pub enum ExprKind {
    Int(i64),
    Float(f64),
    Num(NumValue),
    Str(String),
    Bool(bool),
    Name(String),
    Qualified(Vec<String>),
    Unary(UnOp, Box<Expr>),
    Binary(BinOp, Box<Expr>, Box<Expr>),
    Call(Box<Expr>, Vec<Expr>),
    Field(Box<Expr>, String),
    Index(Box<Expr>, Box<Expr>),
    StructLit(String, Vec<(String, Expr, Span)>),
    ListLit(Vec<Expr>),
    TupleLit(Vec<Expr>),
    Try(Box<Expr>),
    GenericCall(String, Vec<TypeExpr>, Vec<Expr>),
    Lambda {
        params: Vec<(String, Option<TypeExpr>, Span)>,
        ret: Option<TypeExpr>,
        body: Box<Expr>,
    },
    /// `async |x| -> T { ... }`: a closure whose call spawns its body
    /// on a thread and returns `Task<T>`; `await` is allowed inside.
    AsyncLambda {
        params: Vec<(String, Option<TypeExpr>, Span)>,
        ret: Option<TypeExpr>,
        body: Box<Expr>,
    },
    /// `await expr`: inside an async fn/closure only. On `Task<T>`
    /// it joins the task and yields `T`; on any other value it is
    /// the identity.
    Await(Box<Expr>),
    /// `defer { ... }` / `defer expr;` as a statement: the block
    /// runs (LIFO) at every exit of the enclosing block scope.
    /// Statement-only; the checker rejects it in value position.
    Defer(Block),
    /// `defer expr;` as written; formatter only (a normal
    /// parse wraps it in a one-statement block).
    DeferExpr(Box<Expr>),
    /// `select { v = ch.recv() => { ... } timeout(ms) => { ... }
    /// default => { ... } }` as a statement. Statement-only.
    Select(Vec<SelectArm>),
    /// `guard cond else { ... }` as a statement; the else block
    /// must diverge (return/break/continue). Statement-only.
    Guard {
        cond: Box<Expr>,
        els: Block,
    },
    /// `yield expr;` inside a `generator fn`. The parser rewrites
    /// a generator body into list accumulation before checking, so
    /// a `Yield` that reaches the checker is always misplaced
    /// (plain function, closure, or `defer` body) and is E102.
    Yield(Box<Expr>),
    /// `yield from expr;` as written; formatter only (a normal
    /// parse desugars it to a `for` loop yielding each value).
    YieldFrom(Box<Expr>),
    /// `name!(args)` macro or reflection invocation as
    /// written; formatter only (a normal parse expands it).
    MacroCall(String, Vec<Expr>),
    /// `name: expr` named call argument as written; formatter
    /// only (a normal parse rewrites the call to positional
    /// form, filling defaults).
    NamedArg(String, Box<Expr>),
    /// `...list` spread argument (formatter form; a normal
    /// parse encodes it as a `$spread` marker until call
    /// resolution rewrites the variadic call).
    Spread(Box<Expr>),
    /// `a?.field` / `a?.method(args)` as written; formatter
    /// only (a normal parse desugars to an Option match).
    SafeNav(Box<Expr>, String, Option<Vec<Expr>>),
    /// `a ?? b` as written; formatter only.
    Coalesce(Box<Expr>, Box<Expr>),
    /// `x |> f(a)` as written; formatter only (a normal
    /// parse inserts `x` as the first argument of the
    /// right-hand call, closure23 round 2: desugaring in
    /// the formatter left a comment before `|>` with no
    /// exact slot to print in).
    Pipeline(Box<Expr>, Box<Expr>),
    /// `when x { ... }` as written; formatter only.
    When(Box<Expr>, Vec<Arm>),
    /// `[a, ...list, b]` as written (spread elements are
    /// `Spread`); formatter only.
    SpreadList(Vec<Expr>),
    If(Box<Expr>, Block, Block),
    /// `if let PAT = expr { ... } else { ... }` in value
    /// position, as written; formatter only.
    IfLet(Vec<LetChainSeg>, Block, Block),
    /// Interpolated string as written; formatter only.
    Interp(Vec<InterpSeg>),
    Match(Box<Expr>, Vec<Arm>),
    Block(Block),
}

#[derive(Clone, Debug)]
pub struct Arm {
    pub pattern: Pattern,
    pub guard: Option<Expr>,
    pub body: ArmBody,
    pub span: Span,
}

#[derive(Clone, Debug)]
pub enum ArmBody {
    Expr(Expr),
    Block(Block),
}

#[derive(Clone, Debug)]
pub enum Pattern {
    Wildcard,
    Binding(String),
    /// Variant pattern with a sub-pattern per payload value
    /// (closure59-a): `Some(Some(v))`, `Some(3)`,
    /// `Ok(Point { x, .. })`. A plain binding payload is
    /// `Binding(name)` and `_` is `Wildcard`, exactly as in
    /// tuple/struct sub-patterns.
    Variant(String, Vec<Pattern>),
    Literal(LitPat),
    Tuple(Vec<Pattern>),
    Or(Vec<Pattern>),
    /// Integer or Char range pattern: `1..=9`, `1..10`, `5..`,
    /// `..=0`, `..10`, `0u8..=255u8`, `'a'..='c'`, `..='z'`.
    /// At least one bound is present (the parser rejects a bare
    /// `..`); `inclusive` distinguishes `..=` from `..` for the
    /// upper bound. Matches any integer or Char scrutinee; the
    /// checker rejects empty ranges, bounds that do not fit the
    /// scrutinee type, Char bounds on a non-Char scrutinee, and
    /// suffixed bounds whose type differs from the scrutinee.
    Range {
        lo: Option<RangeBound>,
        hi: Option<RangeBound>,
        inclusive: bool,
    },
    /// `name @ pattern`: binds the whole scrutinee value to
    /// `name` in addition to the inner pattern's bindings.
    At(String, Box<Pattern>),
    /// Struct pattern: `Point { x, y: py, .. }`. `fields` lists
    /// `(field name, sub-pattern)` pairs (a bare `x` is stored
    /// as `("x", Binding("x"))`); `rest` is the trailing `..`
    /// that ignores the remaining fields. Without `rest` the
    /// checker requires every field to be listed.
    Struct {
        name: String,
        fields: Vec<(String, Pattern)>,
        rest: bool,
    },
}

impl Pattern {
    /// Every name this pattern binds, in written
    /// order (closure63-a; used by the `for`-pattern
    /// scope walks in rename/free-variable/debugger/
    /// LSP passes, which must treat the pattern's
    /// bindings as the loop's bound names).
    pub fn binding_names(&self) -> Vec<String> {
        let mut out = Vec::new();
        self.collect_binding_names(&mut out);
        out
    }

    fn collect_binding_names(&self, out: &mut Vec<String>) {
        match self {
            Pattern::Wildcard | Pattern::Literal(_) | Pattern::Range { .. } => {}
            Pattern::Binding(name) => out.push(name.clone()),
            Pattern::Variant(_, subs) | Pattern::Tuple(subs) => {
                for sub in subs {
                    sub.collect_binding_names(out);
                }
            }
            Pattern::Or(alts) => {
                // Or-pattern alternatives bind the same
                // names (checker-enforced); record each
                // name once.
                for alt in alts {
                    for name in alt.binding_names() {
                        if !out.contains(&name) {
                            out.push(name);
                        }
                    }
                }
            }
            Pattern::At(name, inner) => {
                out.push(name.clone());
                inner.collect_binding_names(out);
            }
            Pattern::Struct { fields, .. } => {
                for (_, sub) in fields {
                    sub.collect_binding_names(out);
                }
            }
        }
    }

    /// Payload sub-patterns for generated variant patterns
    /// that bind each payload to a name (`_` is a wildcard).
    pub fn bindings(names: Vec<String>) -> Vec<Pattern> {
        names
            .into_iter()
            .map(|n| {
                if n == "_" {
                    Pattern::Wildcard
                } else {
                    Pattern::Binding(n)
                }
            })
            .collect()
    }
}

#[derive(Clone, Debug, PartialEq)]
pub enum LitPat {
    Int(i64),
    Num(NumValue),
    Str(String),
    Bool(bool),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum UnOp {
    Neg,
    Not,
    BitNot,
    Ref,
    RefMut,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BinOp {
    Or,
    And,
    Eq,
    NotEq,
    Lt,
    Le,
    Gt,
    Ge,
    Add,
    Sub,
    Mul,
    Div,
    Mod,
    BitAnd,
    BitOr,
    BitXor,
    Shl,
    Shr,
}

impl BinOp {
    pub fn symbol(&self) -> &'static str {
        match self {
            BinOp::Or => "||",
            BinOp::And => "&&",
            BinOp::Eq => "==",
            BinOp::NotEq => "!=",
            BinOp::Lt => "<",
            BinOp::Le => "<=",
            BinOp::Gt => ">",
            BinOp::Ge => ">=",
            BinOp::Add => "+",
            BinOp::Sub => "-",
            BinOp::Mul => "*",
            BinOp::Div => "/",
            BinOp::Mod => "%",
            BinOp::BitAnd => "&",
            BinOp::BitOr => "|",
            BinOp::BitXor => "^",
            BinOp::Shl => "<<",
            BinOp::Shr => ">>",
        }
    }
}

#[derive(Clone, Debug)]
pub struct SelectArm {
    pub kind: SelectArmKind,
    pub body: Block,
    pub span: Span,
}

#[derive(Clone, Debug)]
pub enum SelectArmKind {
    /// `binding = channel.recv() => { ... }` (binding is `_`/absent
    /// to discard). The binding has type `Option<T>` for
    /// `Channel<T>`: `None` means the channel is closed and drained.
    Recv {
        binding: Option<String>,
        channel: Expr,
    },
    /// `[binding =] channel.send(value) => { ... }`: ready when
    /// the value can be enqueued (or handed off on a rendezvous
    /// channel), or when the channel is closed. The binding has
    /// type `Result<Unit, T>`: `Err(value)` on close returns the
    /// value. The value expression is evaluated once on entry.
    Send {
        binding: Option<String>,
        channel: Expr,
        value: Expr,
    },
    /// `timeout(ms) => { ... }`: fires if no recv arm is ready
    /// within `ms` milliseconds of entering the select.
    Timeout(Expr),
    /// `default => { ... }`: fires immediately if no recv arm is
    /// ready on the first poll.
    Default,
}
