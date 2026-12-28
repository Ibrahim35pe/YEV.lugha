# Functions and closures

Functions declare parameter and return types. Arguments can be
named, defaulted and variadic; free functions can be overloaded by
parameter types, with exact matches preferred over subtype matches
and ambiguity diagnosed.

```yev
fn greet(name: String, greeting: String = "Hello") -> String {
    return greeting + ", " + name;
}
fn sum_all(xs: ...Int) -> Int {
    var total = 0;
    for x in xs {
        total += x;
    }
    return total;
}
fn main() -> Int {
    println(greet("YEV"));
    println(greet(name: "سارة", greeting: "مرحبا"));
    println("sum=" + to_string(sum_all(1, 2, 3, 4)));
    return 0;
}
```

```output
Hello, YEV
مرحبا, سارة
sum=10
```

Closures capture by value or by reference and are ordinary values
with function types:

```yev
fn apply_twice(f: fn(Int) -> Int, x: Int) -> Int {
    return f(f(x));
}
fn main() -> Int {
    let factor = 3;
    let scale = |n: Int| -> Int { return n * factor; };
    println("scaled=" + to_string(apply_twice(scale, 2)));
    return 0;
}
```

```output
scaled=18
```

Local named functions are hoisted within their block: they can
be called before their declaration, call each other (mutual
recursion), call locals of enclosing blocks, overload by
parameter types, and shadow a top-level function of the same
name throughout the block. A `let`, pattern, or loop binding of
the same name shadows the local function in its own scope.
They do not capture; closures are the capturing mechanism.
Modifiers include
`pure` (no mutation, no impure calls — enforced), `inline` /
`noinline`, `tailrec` (tail position enforced, self tail calls
become a loop) and `static` associated methods.

Generators are eager: calling one runs the body and returns the
list of yielded values.

```yev
generator fn squares(n: Int) -> Int {
    var i = 0;
    while i < n {
        yield i * i;
        i += 1;
    }
}
fn main() -> Int {
    let xs = squares(5);
    println("count=" + to_string(xs.len()));
    println("last=" + to_string(xs[4]));
    return 0;
}
```

```output
count=5
last=16
```
