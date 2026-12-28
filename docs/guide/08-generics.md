# Generics

Functions, structs, enums, classes, traits and methods can be
generic. Bounds name traits (`T: Clone`, or a `where` clause);
instantiation is monomorphized to native code, and bound
violations are compile errors naming the trait.

```yev
struct Box<T> {
    value: T
}
impl Box {
    fn get(self: Self) -> T {
        return self.value;
    }
}
fn first<T>(xs: &List<T>) -> Option<T> {
    if xs.len() == 0 {
        return Option::None;
    }
    return Option::Some(xs[0]);
}
fn main() -> Int {
    let boxed = Box { value: 42 };
    println("boxed=" + to_string(boxed.get()));
    match first(&["a", "b"]) {
        Some(v) => println("first=" + v),
        None => println("empty")
    };
    return 0;
}
```

```output
boxed=42
first=a
```

Type aliases can be generic too: `type Box<T> = List<T>;`
makes `Box<Int>` exactly `List<Int>` everywhere a type is
written, including inside other generic types and function
signatures. Alias parameters may carry bounds
(`type Speakers<T: Speak> = List<T>;`, or a `where` clause),
checked at each use; a bare `Box` without type arguments, a
wrong number of arguments, and a cyclic alias are compile
errors.

`?T` is shorthand for `Option<T>`. Generic classes can be extended
(`class IntBox extends Box<Int>`, `class Square<T> extends
Shape<T>`), nested (`Box<Box<Int>>`) and used heterogeneously
through a generic ancestor (`List<Base<Int>>`); containers are
invariant. See `examples/generic_structs.yev` and
`docs/closure-langtools.md` for the full surface and its named
remainders.
