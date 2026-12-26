# Classes and inheritance

Classes add single inheritance with `extends`, trait composition
with `implements`, dynamic dispatch, `super` (including
`super(...)` constructor chaining), `abstract`/`final`/`sealed`
classes, `pub`/`protected`/`private` visibility, field defaults
and checked downcasts (`is_a::<T>`, `class_name`, `downcast::<T>`). Classes
can be generic (chapter 8).

```yev
abstract class Shape {
    protected name: String,
    pub fn label(self: &Self) -> String {
        return f"{self.name}";
    }
    abstract fn area(self: &Self) -> Int;
    pub fn describe(self: &Self) -> String {
        return f"{self.label()} area={self.area()}";
    }
}
final class Square extends Shape {
    pub side: Int,
    pub fn new(name: String, side: Int) -> Square {
        return Square { name: name, side: side };
    }
    override fn area(self: &Self) -> Int {
        return self.side * self.side;
    }
}
fn main() -> Int {
    let shape: Shape = Square::new("square", 5);
    println(shape.describe());
    println("is_square=" + to_string(is_a::<Square>(&shape)));
    return 0;
}
```

```output
square area=25
is_square=true
```

A `Shape` value dispatches `area()` to the subclass
implementation. Downcasts are always checked; there is no
unchecked cast.
