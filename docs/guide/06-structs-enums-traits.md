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

Operator overloading is by method convention: `a + b` calls
`a.add(&b)` (likewise `sub`/`mul`/`div`/`rem`, comparisons, unary
`neg`/`not`, indexing via `get`). The right operand is borrowed,
so operands are not moved.
