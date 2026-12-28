# Closure batch 39 track C — Android bridge JNI reference leaks, null guards, panic logcat sink

## Defects

Local references created on a thread the bridge attached to
the JVM itself (bridge/render thread, sensor thread) are not
freed when the native call returns — there is no returning
Java frame. The bridge leaked them per call:

- `call_activity_void` (runs on every redraw via
  `handle_flags` → `yevA11yChanged`) leaked its `GetObjectClass`
  jclass every time; `call_activity_string` the same.
- `has_system_feature` (9 calls per `push_adapter_facts`) and
  `check_permission` / `should_show_rationale` (6+ calls) leaked
  the activity jclass, and `has_system_feature` also leaked the
  `PackageManager` and its class on early-return paths.
- Fluent Java calls (`Intent.setAction/putExtra/addFlags`,
  `Notification.Builder` setters, `KeyGenParameterSpec.Builder`
  setters) return `this` as a new local ref; every discarded
  return leaked (~10 per notification).
- `post_notification`, `haptic_tick`, `intent_data_uri`,
  `gles_version_milli`, `request_notification_permission` and
  the Keystore secure-storage paths leaked classes, managers,
  builders, resolvers, ciphers, keys and byte arrays, mostly on
  early-return/exception paths.
- Bridge/sensor threads attached to the JVM and never detached
  before exiting.
- `jni_env()` dereferenced `g.activity` with no null check, so
  any JNI helper running after destroy (or before create)
  crashed; `on_destroy` never nulled `g.app`/`g.activity`, so
  racing shim/lifecycle calls dereferenced dead handles.
- A YEV panic/die in the app printed to `stderr`, which is
  invisible on Android: the process exited with no logcat trace
  of the message.

## Fix

1. **Bridge** (`android/yev_android_bridge.c`): every local ref
   created is now `DeleteLocalRef`d on every path, including
   fluent-call returns and all early returns (secure-storage
   helpers restructured with a single cleanup exit). Null
   guards on `env`/`g.activity`/`clazz`/permission/feature and
   on every `FindClass`/`NewStringUTF`/`NewObject` result
   before use. `jni_env()` returns NULL when there is no
   activity/VM. Threads the bridge attaches are tracked with a
   `_Thread_local` flag and detached (`jni_detach_current_thread`)
   at bridge/sensor thread exit; JVM-attached threads never
   detach. `on_destroy` sends `LC_DESTROY` while handles are
   valid, joins the bridge thread, then nulls `g.app`,
   `g.activity`, window/input/looper and the GC root box, and
   frees pending route/shared text. `handle_flags` keyboard
   calls and `read_configuration` guard a null activity.
2. **Runtime logcat sink**: the bridge defines
   `yev_rt_android_log_die(const char*)` and
   `yev_rt_android_log_panic(const char*, int64_t)`, printing at
   `ANDROID_LOG_FATAL` under tag `YEV`. Both libc runtimes
   (`runtime/yev_rt.s`, `runtime/yev_rt_aarch64.s`) weak-reference
   them and call them, when non-NULL, at the head of
   `yev_rt_die_fatal` / `yev_rt_panic`, before the existing
   `fprintf(stderr)` + `exit(101)`. Host builds leave the weak
   symbols NULL, so host behaviour is unchanged. The syscall
   runtime (standalone, no libc) is untouched.

## Verification

- NDK 26.3 clang, `-Wall -Wextra -Werror -O2`: bridge compiles
  clean for `aarch64-linux-android21` and
  `x86_64-linux-android21`; both runtimes assemble clean for
  their Android targets. `llvm-nm`: runtime objects carry
  `w yev_rt_android_log_die/panic` (weak undefined), the bridge
  object defines them `T`, so the linked `libyev.so` resolves
  the sink with no new undefined symbols for the symbol audit.
- `cargo test`: 151 passed, 0 failed.
- Not device-verified: local-ref table growth and logcat output
  need an on-phone run (CheckJNI / `adb logcat`) to confirm.
