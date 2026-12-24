# موجة الإكمال — YEV

لقطة 2026-12-25. أُكملت في هذه الموجة أكبر البنود الناقصة
صراحة في `docs/SPEC_COVERAGE.md`، بأربعة مسارات متوازية ثم
دمج وتحقّق كلي. لا بند هنا «مكتمل بمعنى الوثيقة» إلا حيث
يُقال؛ الحدود مذكورة بصراحة.

## اللغة — الفصل 14 (كان ناقصًا كليًا)

- Annotations مؤثرة: `@deprecated` (استخدام خارجي = خطأ
  E205، مع `@allow(deprecated)`) و`@must_use`.
- `@derive(Debug, Eq, Clone, Default)` على struct/enum/class
  يولّد impl حقيقيًا؛ clone نسخة مستقلة فعلًا.
- Macros: `macro name(a) => قالب;` واستدعاء `name!(...)`
  بتوسيع قبل الفحص ونظافة أسماء (hygiene) وحد عمق 64.
- Reflection وقت ترجمة: `field_names!`/`field_count!`/
  `has_field!`/`variant_names!`/`variant_count!`/`type_name!`.
- وسائط مسماة وافتراضية للدوال الحرة في نفس الملف.
- اختبار: `tests/meta/run_meta.py` — 7 صحيحة تعمل native،
  12 خاطئة تُرفض بـE205.

حدود: macros/reflection/المسماة ترى نفس الملف فقط؛ derive
لا يدعم الأنواع العامة وبعض الحمولات (E205 صريح)؛ لا
reflection وقت تشغيل ولا procedural macros؛ `fmt`/`doc`
يطبعان الصورة الموسعة لملفات الميتا.

## المحركات الستة الناقصة (الفصل 18) — كلها بـYEV

`std/resource.yev` (حزمة `.yres` ببصمات SHA-256 وتحقق
صارم)، `std/device.yev` (قراءة `/proc` حقيقية)،
`std/plugin.yev` (تحميل وحدات وصلاحيات وحصص)،
`std/ml.yev` (انحدار خطي/متعدد/لوجستي وkNN مدربة فعليًا)،
`std/cloud.yev` (عميل HTTP بإعادة محاولة وتوقيع HMAC)،
`std/debugger.yev` (نقاط توقف ومراقبة داخل العملية).
اختبار: `tests/engines2/run_all.py` — 258 فحصًا + دمج.

حدود: plugin بلا تنفيذ كود ولا sandbox؛ cloud HTTP بلا
TLS (https تُرفض صراحة)؛ device Linux فقط؛ debugger
تعاوني لا ptrace؛ ml بلا GPU/autograd؛ resource بلا ضغط.

## حزم الفصل 20.17 — كلها بـYEV

`std/db.yev` (جداول واستعلامات وحفظ ملف)، `std/geo.yev`،
`std/game.yev`، `std/audio.yev` (توليف وWAV)،
`std/vision.yev` (صور رمادية وPGM)، `std/server.yev`
(خادم HTTP بمسارات وmiddleware). اختبار:
`tests/packages2/run_tests.py` — 120 فحصًا + مقبس حقيقي.

حدود: db بلا SQL نصي ولا JOIN؛ server تسلسلي بلا TLS؛
audio بلا تشغيل جهاز؛ vision رمادي فقط.

## الأدوات والتزامن (الفصلان 13 و22)

أوامر CLI حقيقية جديدة: `init/run/remove/update/lock/
package/clean/doctor/inspect/generate/sign` (أرشيف package
حتمي، sign يرفض المعدّل، doctor/inspect بـJSON اختياري).
`std/concurrent.yev`: Mutex/AtomicInt/AtomicBool/
Semaphore/TaskGroup/Stream فوق spawn/Channel. اختبار:
`tests/tools2/cli_e2e.py` — دورة registry كاملة وتنافس
4×250 على Atomic/Mutex بنتيجة 1000 بالضبط.

حدود: الذرّيات مدعومة بقنوات لا عتاد lock-free؛ لا إلغاء
مهام؛ package tar غير مضغوط؛ doctor محلي فقط.

## التحقق الكلي

`cargo test` 37/37، clippy وfmt نظيفان، `check_m0..m9` +
`check_deep/quality/next/spec` + `check_complete` (جديد،
يجمع أجنحة هذه الموجة) — كلها PASS.

## ما تبقى بصراحة

أنواع عددية/نصية كاملة، وراثة وخصائص، عقود، actors
وإلغاء مهام، نافذة/إدخال حقيقي وتشكيل عربي، TLS وسجل
عام، Windows/macOS/WASM، iOS محظور بيئيًا هنا، Android
بلا تحقق جهاز، والاستضافة الذاتية الكاملة (المترجم الذاتي
نطاق فرعي واسع بنقطة ثبات، لا اللغة كلها).
