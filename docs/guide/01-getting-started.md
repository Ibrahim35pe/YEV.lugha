# Getting started

Build the compiler once, then compile and run YEV programs:

```text
cargo build
./target/debug/yevc build hello.yev -o hello
./hello
./target/debug/yevc run hello.yev
```

`yevc build` produces a static native executable. `yevc run`
builds and runs in one step. `yevc check` type-checks without
producing a binary, and `yevc new <name>` / `yevc init` scaffold a
project with a `yev.toml` manifest.

A program is a set of declarations; execution starts at `main`,
which returns the process exit code as an `Int`:

```yev
fn main() -> Int {
    println("Hello, YEV");
    return 0;
}
```

```output
Hello, YEV
```

`println` writes a line to stdout. Values are converted explicitly
with `to_string(...)`; f-strings embed expressions directly, and
Arabic text is ordinary text:

```yev
fn main() -> Int {
    let name = "فازي";
    let version = 1;
    println(f"مرحبا {name}، الإصدار {version}");
    println("sum=" + to_string(20 + 22));
    return 0;
}
```

```output
مرحبا فازي، الإصدار 1
sum=42
```

Comments are `//` line comments, `/* ... */` block comments, and
`///` documentation comments. Statements end with `;`. Blocks are
expressions: the last expression without a semicolon is the value.
