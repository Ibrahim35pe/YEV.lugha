# Metaprogramming: derive, macros, reflection

`@derive(...)` synthesizes `Clone`, `Eq`, `Debug`, `Default`,
`Serialize` and `Deserialize` implementations — including on
extended and generic classes. `Clone`/`Eq`/`Debug` recurse
through heap payloads (`Option<String>`, `List<...>`,
`Array<T, N>`, enum variants carrying strings or lists, ...). Annotations are compile-time only
and macro expansion is bounded (no network, no user secrets at
compile time).

```yev
@derive(Clone, Eq, Debug, Default)
struct Point {
    x: Int,
    y: Int
}
fn main() -> Int {
    let p = Point { x: 1, y: 2 };
    let q = p.clone();
    println(q.debug());
    println("equal=" + to_string(p == q));
    println(Point::default().debug());
    return 0;
}
```

```output
Point { x: 1, y: 2 }
equal=true
Point { x: 0, y: 0 }
```

Declarative macros expand hygienically at compile time:

```yev
macro twice(x) => x + x;
macro greet(name) => "hi " + name;
fn main() -> Int {
    println(to_string(twice!(21)));
    println(greet!("yev"));
    return 0;
}
```

```output
42
hi yev
```

Reflection is compile-time: `type_name!(T)`, `field_names!(T)`,
`variant_names!(E)` and friends produce plain data, so no runtime
metadata is forced into programs that do not ask for it.

```yev
struct Point { x: Int, y: Int }
enum Color { Red, Green, Blue }
fn main() -> Int {
    println(type_name!(Point));
    println(field_names!(Point)[1]);
    println(variant_names!(Color)[2]);
    return 0;
}
```

```output
Point
y
Blue
```
