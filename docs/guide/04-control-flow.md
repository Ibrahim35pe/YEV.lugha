# Control flow and pattern matching

`if`/`else`, `while`, `loop`, `for` over ranges, lists and
strings, `break`/`continue`, `defer` (run at scope exit) and
`guard` are statements; `if` and `match` are also expressions.
`for x in xs` works for every element type: a non-`Copy`
element (`String`, struct, list, ...) is cloned into the loop
variable each iteration, like an index read, so the collection
stays intact and reusable after the loop (class/`fn`/`dyn`
elements keep their shared identity). The loop variable may
instead be a destructuring pattern — `for (name, score) in
pairs`, `for Point { x, y } in points`, `for _ in xs` — which
binds like a one-arm `match` over each element. The pattern
must be exhaustive over the element type: a refutable pattern
such as `for Some(v) in options` is a compile error rather
than silently skipping elements (bind a name and use
`match`/`if let` in the body for those).

```yev
fn classify(n: Int) -> String {
    if n < 0 {
        return "negative";
    } else if n == 0 {
        return "zero";
    }
    return "positive";
}
fn main() -> Int {
    var total = 0;
    for i in 1..5 {
        total += i;
    }
    println("total=" + to_string(total));
    println(classify(0 - 3) + "/" + classify(0) + "/" + classify(9));
    return 0;
}
```

```output
total=10
negative/zero/positive
```

`match` is exhaustive and checked: patterns cover variants,
literals, ranges, or-patterns, guards and destructuring.
`when` is accepted as a synonym. Safe navigation `a?.field` and
null coalescing `a ?? b` work on `Option` values, and
`guard let` unwraps or diverges.

```yev
enum Shape { Circle(Int), Square(Int), Dot }
fn area(shape: &Shape) -> Int {
    return match shape {
        Circle(r) => 3 * r * r,
        Square(side) => side * side,
        Dot => 0
    };
}
fn main() -> Int {
    println("circle=" + to_string(area(&Shape::Circle(2))));
    println("square=" + to_string(area(&Shape::Square(5))));
    let maybe: Option<Int> = Option::None;
    println("fallback=" + to_string(maybe ?? 7));
    return 0;
}
```

```output
circle=12
square=25
fallback=7
```
