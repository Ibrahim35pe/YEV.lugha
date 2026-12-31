# Device acceptance checklist — YEV Android reference app

Use this checklist for every on-device proof of the YEV Tasks
reference app (`android/app/yev_tasks.yev`, package
`com.yev.tasks`, built by `scripts/build_android_app.py`).
Host tests and symbol audits are not device proof: a capability
counts as device-verified only when its row below is marked
**pass** on a recorded device, OS version, and APK build.

Copy the record block for each run; keep completed records with
the release they tested (for example
`docs/device-acceptance-YYYY-MM-DD-<device>.md`). Mark each row
**pass**, **fail**, or **n/a** (with the reason), and note the
evidence (screenshot, screen recording, or exact observed text)
for every fail.

## Record

| Field | Value |
|---|---|
| Date (YYYY-MM-DD) | |
| Tester | |
| Device (make / model) | |
| OS (Android version / API level) | |
| APK file name | |
| APK versionName / versionCode | |
| APK sha256 | |
| Install source (direct file, store, adb) | |
| Previous version installed? (none / version) | |

## 1. Install

- [ ] APK installs without error; no "app not installed" or
      signature conflict.
- [ ] App icon and Arabic name «تطبيق خارجي» appear in the launcher.
- [ ] App info shows only the declared permissions
      (`POST_NOTIFICATIONS`, `VIBRATE`); no INTERNET, camera,
      location, microphone, or biometric permission is listed.
- [ ] Update install over the previous version succeeds and
      keeps existing tasks (skip on first install; mark n/a).

## 2. Open and first frame

- [ ] Tapping the icon opens the app; it does not exit, flash
      black, or hang on a blank frame.
- [ ] First frame is the Arabic RTL task list, fully drawn
      (not cropped to a corner, not blurred), at the panel's
      real resolution.
- [ ] Cold start after force-stop opens the same way.
- [ ] Warm return from Recents restores the same screen and
      scroll position.

## 3. Core task flow

- [ ] Type an Arabic task in the input (in-app keyboard),
      including Arabic-Indic digits (١٢٣); text renders shaped
      and right-to-left, cursor and backspace behave per
      character, not per byte.
- [ ] Type a mixed Arabic/English task; bidi ordering is
      correct and readable.
- [ ] Add the task; it appears in the list and a haptic
      pattern fires (if vibration is enabled on the device).
- [ ] Mark a task done and not done via its checkbox; the row
      state changes immediately.
- [ ] Switch tabs (all / open / done or as labelled); each tab
      shows the right subset.
- [ ] Delete a task; it disappears and does not reappear after
      restart.
- [ ] Empty state shows when no tasks match the tab.
- [ ] Toast/confirmation messages appear and dismiss.

## 4. Capabilities

- [ ] **Notifications**: when a reminder is first needed, the
      system permission prompt appears (API 33+); granting it
      lets the reminder notification arrive with the task text;
      tapping it opens the app on the right screen.
- [ ] **Notifications denied**: denying the prompt disables
      only reminders; the rest of the app keeps working and
      does not re-prompt on every open.
- [ ] **Haptics**: add/complete patterns are felt; with system
      vibration off, the app still works silently.
- [ ] **Sensors**: accelerometer/light/proximity readings the
      app surfaces update when the device moves or is covered;
      on a device without a sensor the app reports it
      unavailable instead of crashing.
- [ ] **Deep link (cold)**: opening `yevtasks://app/tasks`
      with the app closed launches it on the task list.
- [ ] **Deep link (warm)**: opening the link with the app
      already open routes in place (no second instance, no
      lost input).
- [ ] **Share in**: sharing plain text from another app offers
      YEV Tasks and creates a task with that text.
- [ ] **Share out / files**: sharing or exporting from the app
      opens the system share sheet; the receiving app can read
      the shared file (per-URI grant works).
- [ ] **File picker (SAF)**: import/export through the system
      picker works; cancelling the picker is a clean no-op,
      not an error.
- [ ] **Secure backup (Keystore)**: creating the encrypted
      backup succeeds; restoring it brings the tasks back;
      the backup does not contain readable task text.
- [ ] **TalkBack**: with TalkBack on, swiping moves through
      the input, buttons, and task rows in a sensible order;
      each element announces an Arabic label and its state;
      double-tap activates it.
- [ ] **Rotation / resize**: rotating the device redraws the
      full frame in the new orientation; typed input and task
      state survive.
- [ ] **Dark mode / font scale**: switching system dark mode
      and a larger font scale keeps text readable and layout
      intact (RTL preserved).
- [ ] **Offline**: with airplane mode on, every flow above
      still works (the app declares no INTERNET permission).

Not in this app (declared as no permission in the manifest, so
mark n/a here; they need their own opt-in app to prove):
camera, location, microphone, biometrics, Bluetooth, NFC.

## 5. Data persistence

- [ ] Add tasks, force-stop the app, reopen: tasks, done
      states, and settings are exactly as left.
- [ ] Add tasks, reboot the device, open the app: state is
      intact.
- [ ] Kill the app from Recents mid-edit; reopening shows the
      last saved state, not a crash or an empty list.
- [ ] After an update install (section 1), existing tasks are
      still present and readable.
- [ ] Arabic task text with newlines and `#` survives a
      restart byte-for-byte.

## 6. Result

| Field | Value |
|---|---|
| Rows passed / failed / n/a | |
| Blocking failures (row + evidence) | |
| Verdict (accept / reject this build) | |
| Follow-up issue or batch for each failure | |
