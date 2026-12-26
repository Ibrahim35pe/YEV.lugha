# Errors and contracts

Failure is a value: `Result<T, E>` with the `?` operator for
propagation, `Option<T>` for absence. There are no exceptions by
design; `panic` is the last resort for an unrecoverable defect and
prints a diagnostic to stderr, exiting 101. `assert` checks
programming invariants, not user input.

```yev
fn parse_positive(text: &String) -> Result<Int, String> {
    if text.len() == 0 {
        return Result::Err("empty");
    }
    var value = 0;
    var i = 0;
    while i < text.len() {
        let digit = text.byte_at(i) - 48;
        if digit < 0 || digit > 9 {
            return Result::Err("not a number");
        }
        value = value * 10 + digit;
        i += 1;
    }
    return Result::Ok(value);
}
fn doubled(text: &String) -> Result<Int, String> {
    let value = parse_positive(text)?;
    return Result::Ok(value * 2);
}
fn main() -> Int {
    match doubled(&"21") {
        Ok(v) => println("value=" + to_string(v)),
        Err(e) => println("error=" + e)
    };
    match doubled(&"x") {
        Ok(v) => println("value=" + to_string(v)),
        Err(e) => println("error=" + e)
    };
    return 0;
}
```

```output
value=42
error=not a number
```

Contracts are checked at runtime: `requires` on entry, `ensures`
on exit with `result` and `old(...)`, class and loop invariants,
and a decreasing `variant`. Checking levels are selectable with
`--contracts=off|pre|ensure|invariant|all`. See
`docs/CONTRACTS.md`.

```yev
fn withdraw(balance: Int, amount: Int) -> Int
    requires amount > 0
    requires amount <= balance
    ensures result == old(balance) - amount
    ensures result >= 0
{
    return balance - amount;
}
fn main() -> Int {
    println("balance=" + to_string(withdraw(100, 30)));
    return 0;
}
```

```output
balance=70
```
