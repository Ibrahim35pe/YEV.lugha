# Values and types

YEV is statically typed with inference. `let` binds an immutable
value, `var` a mutable one, `const` a compile-time constant.
A const initializer is evaluated at compile time: one that
certainly traps at compile time (integer overflow, division
by zero, a shift out of range, a list index out of bounds)
is a compile error, never a runtime panic at first use.
Const initializers may use blocks and matches with their
own bindings (`const X: Int = { let a = 3; a * 2 };`).
There is no default null: absence is `Option<T>`, failure is
`Result<T, E>` (chapter 9).

The scalar types are `Int` (64-bit), `Int8`/`Int16`/`Int32`,
`Byte`/`UInt16`/`UInt32`/`UInt64`, `Float` (64-bit),
`Float32`, `Bool`, `Char`, `String` and `Unit`. Numeric literals
take type suffixes (`255u8`, `1.5f32`), and conversions are
explicit and checked — there are no silent implicit conversions
between numeric types. Integer overflow aborts rather than
wrapping; wrapping/saturating/checked forms are available where a
program wants them (see `docs/NUMERIC_TYPES.md`).

```yev
fn main() -> Int {
    let count: Int = 42;
    var ratio: Float = 0.5;
    ratio += 0.25;
    let letter: Char = 'ي';
    let ready: Bool = true;
    println(to_string(count) + " " + to_string(ratio));
    println(to_string(letter) + " " + to_string(ready));
    println(to_string(255u8 == 255u8));
    return 0;
}
```

```output
42 0.75
ي true
true
```

Lists are `List<T>` literals with `len()`, indexing and `push`:

```yev
fn main() -> Int {
    var scores: List<Int> = [90, 95];
    scores.push(88);
    println("count=" + to_string(scores.len()));
    println("first=" + to_string(scores[0]));
    var total = 0;
    for score in scores {
        total += score;
    }
    println("total=" + to_string(total));
    return 0;
}
```

```output
count=3
first=90
total=273
```

Tuples group values without naming a type, and destructure in
`let`:

```yev
fn divmod(a: Int, b: Int) -> (Int, Int) {
    return (a / b, a % b);
}
fn main() -> Int {
    let (q, r) = divmod(17, 5);
    println(to_string(q) + " rem " + to_string(r));
    return 0;
}
```

```output
3 rem 2
```

Strings are UTF-8. The catalogued text operations (graphemes,
normalization, case folding, collation) live in `std/text.yev`;
see its [reference page](../std/text.md). For safe Arabic
slicing and measuring there is `std/arabic_text.yev`, whose
functions clamp every index instead of panicking mid-character.

A plain string `"..."` processes escapes (`\n`, `\"`, `\\`,
`\u{...}`) and stays on one line; `f"...{expr}..."` interpolates.
A **raw string** takes every character literally — no escape
processing, no interpolation — which is what Windows paths,
regular expressions and embedded text want. Add `#` delimiters
(`r#"..."#`, `r##"..."##`, ...) when the content itself contains
quotes; the literal ends at the first quote followed by exactly
the opening number of `#`s. Newlines are allowed as written
(a CRLF pair becomes one LF). A raw literal is a plain `String`
everywhere a string literal is allowed: expressions, patterns,
`const`, default arguments, annotation arguments, import paths.
There is no raw interpolated form (`rf"..."` is an error); write
`f"..."` with escapes, or concatenate `r"..." + to_string(x)`.

```yev
fn main() -> Int {
    println(r"C:\Users\ibrahim\file.txt");
    println(r"^\d{3}-\w+$");
    println(r#"she said "سلام" \o/"#);
    println(r"a\nb");
    println(r"a\nb".len());
    println(r#"<a href="x">\d+</a>"#);
    return 0;
}
```

```output
C:\Users\ibrahim\file.txt
^\d{3}-\w+$
she said "سلام" \o/
a\nb
4
<a href="x">\d+</a>
```
