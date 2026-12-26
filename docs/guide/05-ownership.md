# Ownership and borrowing

Every value has one owner. Assigning or passing a non-`Copy` value
moves it; using it afterwards is a compile error (E201). `&T`
borrows immutably, `&mut T` borrows mutably, and the checker
rejects overlapping mutable borrows. There is no mandatory garbage
collector and no surprise pauses; cleanup is deterministic (RAII).

```yev
fn shout(text: &String) -> String {
    return text + "!";
}
fn main() -> Int {
    let greeting = "hello";
    println(shout(&greeting));
    println(greeting);
    var items: List<Int> = [1, 2];
    var moved = items;
    moved.push(3);
    println("moved=" + to_string(moved.len()));
    return 0;
}
```

```output
hello!
hello
moved=3
```

Borrowing a scalar is a copy; borrowing a `String`, list, struct
or class shares the value for the borrow's lifetime without
transferring ownership. `std/core.yev` provides the catalogued
`clone` (explicit deep copy), `drop`, `swap` over `Ref<T>` cells,
`Any`/`Dynamic` checked boxes and `default<T>()`; see its
[reference page](../std/core.md).

```yev
import "../../std/core.yev";
fn main() -> Int {
    var original: List<String> = ["a", "b"];
    var copy = clone(&original);
    copy.push("c");
    println("original=" + to_string(original.len()));
    println("copy=" + to_string(copy.len()));
    return 0;
}
```

```output
original=2
copy=3
```
