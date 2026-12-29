# YEV — الموجة التالية (2026-12-25)

> **لقطة أرشيفية:** هذه الوثيقة تسجل حالة وقت كتابتها، وليست مرجع الحالة الحالية. الحالة الحالية في `README.md` و`docs/std/STATUS.md` و`docs/REVIEW-REPORT-2026-12-29.md`.


أربعة مسارات متوازية ثم دمج وتحقق كلي. التحقق:
`cargo test` (22/22) + clippy/fmt نظيفان + `check_m0..m9` +
`check_deep` + `check_quality` + `check_next` (جديد) + اختبارات
`studio/` (5/5).

## اللغة: قنوات Channels

`Channel<T>` MPMC محدودة السعة فوق spawn/join: `channel(cap)` مع
استدلال أو `channel::<T>(cap)`، `send/try_send -> Result<Unit,T>`
(القيمة ترجع في Err فلا تضيع الملكية)، `recv/try_recv -> Option<T>`
(None بعد الإغلاق والاستنزاف)، `close/is_closed/len/capacity`.
مقبض Copy مشترك يعبر الخيوط؛ المراجع داخل القناة مرفوضة E203.
طابور حلقي + futex، FIFO، exactly-once، x86-64 وAArch64
(الثاني مُجمَّع ومربوط فقط). إصلاحات سلامة مصاحبة: قفل المخصص
بين الخيوط، spawn بـpthreads في نسخة libc، globals في `.bss`.
اختبار: `tests/deep/07_channels.yev` + إجهاد MPMC/إغلاق.
لا async/await لغوي بعد (قنوات حقيقية أولًا)، لا select/timeout،
لا إغلاق تلقائي بسقوط آخر مقبض، لا كشف deadlock.

## المحركات والمكتبات (بـYEV نفسها)

- `std/gfx.yev`: framebuffer برمجي، بدائيات كاملة (خط/دائرة/
  ellipse/مثلث/flood/blit/تدرجات/ألفا)، خط bitmap 5×7 (ASCII)،
  PPM P6 تصديرًا واستيرادًا (P3 أيضًا).
- `std/ui.yev`: widgets (panel/label/button/checkbox/slider/
  progress/textfield)، layout vbox/hbox/grid، أحداث poll-queue
  بإدخال محقون برمجيًا، render على canvas.
- `std/datetime.yev` (UTC/ISO)، `std/random.yev` (xorshift64،
  غير تشفيري)، `std/regex.yev` (Thompson NFA، زمن خطي).
- اختبارات: `gfx_ui` ‏159 فحصًا، `std_more` ‏140، ومشهد demo
  ‏640×400 يُصدَّر PPM ويُتحقق من بايتاته.
- حدود: لا نافذة/ماوس/كيبورد حقيقيين بعد — الإخراج بكسلات/PPM
  والإدخال محقون؛ الخط ASCII فقط (العربي يظهر `?`)؛ datetime بلا
  قاعدة مناطق زمنية.

## الاستضافة الذاتية

- `selfhost/parser.yev` يغطي نحو الموجات العميقة كاملًا
  (impl/trait/class/generics/closures/tuples/f-strings/?/guards…)
  ويحلّل كل ملفات المشروع عدا invalid القواعديين كما يجب.
- `selfhost/checker.yev` جديد (~5500 سطر بـYEV): أسماء/أنواع/
  شمولية match/ملكية/استعارة بالأكواد المجمّدة؛ يرفض مجموعة
  invalid كلها بالأكواد المتوقعة ويقبل الصحيحة.
- حدود: checker تدريجي (بعض الخاطئ قد يمر)، compiler الذاتي ما
  زال نطاق Int فرعيًا؛ الاستضافة الكاملة لم تكتمل.

## الأدوات والحزم

- سجل حزم HTTP حقيقي: `YEV_REGISTRY=http://host:port` يجعل
  add/build/import تنزّل ببصمات SHA-256 لكل ملف + كاش محلي
  يعمل دون شبكة ويكشف التلف.
- `studio/` (yev-studio، std-only): خادم يخدم واجهة Studio ويب
  عربية RTL (تحرير/تشغيل/فحص/تنسيق عبر yevc الفعلي) والسجل
  نفسه (نشر بتوكن، إصدارات ثابتة، لا أسرار تُنشر).
- حدود: HTTP بلا TLS وبلا توقيع حزم (لشبكة موثوقة/محلي)،
  الاستوديو بلا sandbox، لا سجل عام منشور على الإنترنت.
