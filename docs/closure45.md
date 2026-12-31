# Closure batch 45 — phone crash report: Accessibility off

The batch-44 launcher dialog worked: Ibrahim's screenshot
shows the recorded crash from تطبيق خارجي v1.0.1 on his Samsung
SM-A315F:

    YEVCrash1 signal=0 stage=12
    msg=IllegalStateException: Accessibility off. Did you
    forget to check that?

This is external-spec item 10. `YevActivity` sent
accessibility events unconditionally
(`sendAccessibilityEventUnchecked` for window-content-changed
and virtual-view events, `announceForAccessibility` for
announcements). With no accessibility service running,
`AccessibilityManager.sendAccessibilityEvent` throws
IllegalStateException and kills the app shortly after open.
Host tests never saw it: no Android accessibility manager.

## Fix

In both the template
(`android/java/com/yev/tasks/YevActivity.java`, embedded via
include_str in mobile_tools) and the تطبيق خارجي copy:

- `accessibilityEnabled()`: AccessibilityManager.isEnabled()
  with RuntimeException guard.
- `sendA11yEventUnchecked(event)`: recycles and drops the
  event when accessibility is off; catches
  IllegalStateException for the check/send race. Both event
  sites route through it; it is the only unchecked send.
- `yevAnnounce`: returns early when accessibility is off,
  catches IllegalStateException around the announcement.

## Deliverable

تطبيق خارجي v1.0.2 versionCode 3, same package/key, installs
over v1.0.1. APK sha256 eba81677…, dex verified to contain
the accessibilityEnabled guard. Screenshot host-rendered,
not device capture (UI unchanged).

## Verification (sequential)

check_closure45 0 failures, check_closure44 0 failures,
cargo fmt --check clean, clippy --release --all-targets
-D warnings clean, cargo test --release 153/153, fresh yevc
rebuilt before APK build. Phone verdict pending Ibrahim.
No push until ارفع.
