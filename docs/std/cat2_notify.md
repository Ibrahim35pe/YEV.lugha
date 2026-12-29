# `std/cat2_notify.yev`

cat2: notifications + background jobs (written in YEV, group2 sweep).
Scheduling decisions only: due selection, quiet hours, de-duplication,
retry backoff. Posting to the OS is the platform bridge's job; the
Android permission/FGS decisions live in std/android_decisions.yev.

## Status

**(3) not yet complete in the documents' full sense** — component `notifications`; audit basis: category-sweep group 2; live provider/device proof remains. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cat2_notify.yev";
```

Adjust the path to where your file lives.

## Example

No runnable example yet: `examples/std/cat2_notify.yev` does not exist. The signatures below are extracted from the source; add an example there and regenerate with `python3 scripts/gen_std_docs.py`.

## Types

- `struct Cat2Notification`
- `struct Cat2Job`

## Functions

12 top-level functions. Methods on the types above are documented by their declarations in `std/cat2_notify.yev` and by `yevc doc std/cat2_notify.yev`.

```text
fn cat2_notify_copy(s: &String) -> String
fn cat2_notify_new(id: Int, title: &String, body: &String, fire_ms: Int, priority: Int, dedupe_key: &String) -> Cat2Notification
fn cat2_notify_in_quiet_hours(hour: Int, start_hour: Int, end_hour: Int) -> Bool
fn cat2_notify_should_deliver(n: &Cat2Notification, now_ms: Int, hour: Int, quiet_start: Int, quiet_end: Int) -> Bool
fn cat2_notify_due_ids(items: &List<Cat2Notification>, now_ms: Int, hour: Int, quiet_start: Int, quiet_end: Int) -> List<Int>
fn cat2_notify_key_exists(items: &List<Cat2Notification>, dedupe_key: &String) -> Bool
fn cat2_job_new(id: Int, name: &String, next_run_ms: Int, interval_ms: Int, max_attempts: Int, backoff_base_ms: Int) -> Cat2Job
fn cat2_job_due(job: &Cat2Job, now_ms: Int) -> Bool
fn cat2_job_exhausted(job: &Cat2Job) -> Bool
fn cat2_job_next_after_success(job: &Cat2Job, now_ms: Int) -> Int
fn cat2_job_backoff_ms(job: &Cat2Job) -> Int
fn cat2_job_next_after_failure(job: &Cat2Job, now_ms: Int) -> Int
```
