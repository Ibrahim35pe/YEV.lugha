# Closure batch 46 — ANR after first frame: bridge self-deadlock

تطبيق خارجي v1.0.2 opened on Ibrahim's Samsung SM-A315F and
rendered the Arabic UI, then hung severely ("تطبيق خارجي لا
يستجيب"), buttons dead. Ibrahim's instruction: fix the
language/engine, not the app — every developer would hit
this — and do not send an app every minute; report causes
first. Three parallel read-only audits (bridge, Java, frame
cost) ran before any edit.

## Root cause (engine/bridge, deterministic)

`bridge_thread` held `g.mutex` across `render_locked()` and
then, still holding it, called the closure44 deferred probe
`push_sensor_capabilities()` / `push_adapter_facts()`. Both
helpers lock `g.mutex` themselves, and the mutex is
non-recursive (`pthread_mutex_init(&g.mutex, NULL)`), so the
bridge thread deadlocked on itself immediately after posting
the first frame:

- UI rendered once (the screenshot Ibrahim sent);
- input queue never drained again (dead buttons);
- every main-thread callback / JNI entry (`send_lifecycle`,
  `nativeOsSettings`, window/input callbacks) blocked on the
  mutex forever → ANR.

Introduced in closure44 (probe deferred until after first
frame, inside the render lock). Host tests never saw it: no
bridge thread, no Android looper.

## Fix

- Probe runs after `pthread_mutex_unlock` (`do_probe` flag),
  in the template bridge and the تطبيق خارجي copy (regenerated
  from the template, which also resyncs closure44 crash-mask
  bits the checked-in copy lacked).
- Hardening from the Java audit: `pushOsSettings()` dedups
  unchanged tuples (it fires on every insets dispatch, i.e.
  each keyboard-animation frame, and re-entered native code
  on the main thread contending for the bridge mutex);
  `yevA11yChanged()` returns early when accessibility is off
  instead of posting to the main looper on every redraw.
- Java audit negatives: no touch consumption in Java, no
  loops/synchronized/sleep; touch goes InputQueue → bridge
  thread directly. HardwareSessions is dead code.

## Deliverable (built, NOT sent per Ibrahim's instruction)

تطبيق خارجي v1.0.3 versionCode 4, same package/key:
`apps/external/build/android/external-app.apk`, sha256
5ed84738…, copied to `~/workspace/your_files/yev-external-app.apk`.
Screenshot host-rendered, not device capture, UI unchanged:
`~/workspace/your_files/yev-external-app-screenshot.png`.
Phone verdict pending; do not claim responsiveness until
Ibrahim confirms. No push until ارفع.

## Verification (sequential)

check_closure46 0 failures, check_closure45 0 failures,
mobile check 0 errors, cargo fmt --check clean, clippy
--release --all-targets -D warnings clean, cargo test
--release 153/153, fresh yevc rebuilt before APK build,
APK dex verified to contain the dedup guard.
