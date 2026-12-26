# Concurrency: tasks, channels, actors, async

`spawn` starts a task; `Channel<T>` is a bounded MPMC channel
(capacity 0 is rendezvous); `select` waits on receive/send arms
with timeouts; actors own their state and answer messages;
`async fn` returns `Task<T>` and `await` joins it. Cancellation
is cooperative, task scopes and groups structure lifetimes, and
`std/concurrent.yev` provides the catalogued surface (mutex,
atomics, semaphore, streams, supervision). The memory model is
documented in `docs/MEMORY_MODEL.md`.

```yev
actor Pricer {
    priced: Int,
    fn price(self: &mut Self, amount: Int) -> Int {
        self.priced += 1;
        return amount * 2;
    }
    fn count(self: &Self) -> Int {
        return self.priced;
    }
}
fn main() -> Int {
    let (pricer, pricer_task) = Pricer::spawn(8, 0);
    println("price=" + to_string(pricer.price(21)));
    println("count=" + to_string(pricer.count()));
    return 0;
}
```

```output
price=42
count=1
```

```yev
async fn compute(x: Int) -> Int {
    return x * 2;
}
async fn total() -> Int {
    let a = await compute(10);
    let b = await compute(11);
    return a + b;
}
fn main() -> Int {
    println("total=" + to_string(total().join()));
    return 0;
}
```

```output
total=42
```

Async is thread-backed: calling an `async fn` evaluates its
arguments in the caller, spawns the body immediately and returns
`Task<T>`; there is no stackless suspension. Values crossing
thread boundaries are copied, and `Sendable` is checked.
