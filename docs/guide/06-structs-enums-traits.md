# Structs, enums and traits

`struct` is a product type with named fields; `record` is a struct
with implied `@derive(Clone, Eq, Debug)`. `enum` (and its safe
tagged-union form `union`) is a sum type whose variants carry
payloads. Methods live in `impl` blocks; `trait` (also spelled
`interface`) declares behaviour, with default methods, and
`extension Type { ... }` adds methods to an existing type.

```yev
struct Money {
    cents: Int
}
impl Money {
    fn of(dollars: Int, cents: Int) -> Self {
        return Money { cents: dollars * 100 + cents };
    }
    fn plus(self: &Self, other: &Self) -> Self {
        return Money { cents: self.cents + other.cents };
    }
    fn text(self: &Self) -> String {
        return f"{self.cents / 100}.{self.cents % 100}";
    }
}
trait Summary {
    fn summary(self: &Self) -> String;
}
impl Summary for Money {
    fn summary(self: &Self) -> String {
        return "total " + self.text();
    }
}
fn main() -> Int {
    let price = Money::of(3, 50).plus(&Money::of(1, 25));
    println(price.summary());
    return 0;
}
```

```output
total 4.75
```

A trait method may carry a default body instead of `;`.
Every implementation inherits it unless it provides its
own, and the body may call the trait's required methods:

```yev
trait Greeter {
    fn name(self: &Self) -> String;
    fn greet(self: &Self) -> String {
        return "hi " + self.name();
    }
}
struct Person { n: String }
impl Greeter for Person {
    fn name(self: &Self) -> String { return f"{self.n}"; }
}
fn main() -> Int {
    println(Person { n: "Sara" }.greet());
    return 0;
}
```

```output
hi Sara
```

Operator overloading is by method convention: `a + b` calls
`a.add(&b)` (likewise `sub`/`mul`/`div`/`rem`, comparisons, unary
`neg`/`not`, indexing via `get`). The right operand is borrowed,
so operands are not moved.
