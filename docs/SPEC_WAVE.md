# YEV — موجة مطابقة الوثيقة (2026-12-25)

إجابة سؤال: ما باقي الوثيقة؟ المصفوفة الكاملة فصلًا فصلًا
ومحركًا محركًا في `docs/SPEC_COVERAGE.md` (31 فصلًا: منفذ 3
وثائقية، جزئي 27، ناقص 1 هو الفصل 14 ميتابرامجة؛ 34 محركًا:
جزئي 28، ناقص 6). هذه الموجة أكملت أكبر الناقص القابل
للاختبار فعليًا هنا، بأربعة مسارات متوازية ثم دمج وتحقق كلي:
`cargo test` 33/33، Studio 7/7، clippy/fmt نظيفان،
`check_m0..m9` + `check_deep` + `check_quality` + `check_next`
+ `check_spec` (جديد) — كلها PASS.

## اللغة (فصل 10 و13)

- `async fn` وصيغة الوثيقة `fn f() async`، async closures
  ونوع `async fn(A) -> R`، methods وtrait methods بتطابق
  async effect (E102)، `await` على `Task<T>` أو قيمة، خارج
  async مرفوض E204، معاملات مستعارة في async مرفوضة E203.
  **بصراحة: async مبني على خيوط نظام تشغيل** (كل استدعاء خيط،
  await يحجب)، لا كوروتينات stackless ولا executor ولا إلغاء
  ولا TaskGroup ولا actors بعد.
- `defer` عند كل مخارج النطاق (return/break/continue/`?`،
  LIFO)، لا يعمل عند panic. `guard cond else` يجب أن يتباعد.
- `select { v = ch.recv() => ..., timeout(ms) => ...,
  default => ... }` — استطلاع polling بترتيب الكتابة، أذرع
  recv فقط، لا send arms ولا كشف deadlock.
- اختبار: `tests/deep/08_async_defer_select.yev` (+`--opt`،
  lint نظيف بعد إصلاح walkers الأدوات) و25 حالة رفض بأكوادها
  في unit tests.

## المحركات (فصل 18-20 و24) — بـYEV نفسها في std/

ثمانية محركات جديدة (~6,500 سطر): `animation` (25 easing،
tween/timeline/sequence/spring)، `state` (signal/computed/
effect بتتبع تبعيات وbatching بلا glitches)، `navigation`
(routes بمعاملات/wildcard، guards، deep links، tabs)،
`accessibility` (شجرة دلالية، وصف قارئ شاشة، تباين WCAG،
audit)، `localization` (جمع عربي CLDR، أرقام مشرقية، RTL،
bidi مبسط)، `media` (WAV PCM توليد/تحليل، BMP، عمليات صورة)،
`observability` (log/metrics/Prometheus/tracing/health)،
`graphics3d` (Vec3/Mat4/mesh ومصيّر برمجي على gfx).
اختبار `tests/engines/spec_engines.yev`: **397/397** (+`--opt`)،
وتحقق خارجي: WAV فتحه Python `wave`، وBMP/PPM فتحهما PIL.
حدود: لا نافذة/جهاز/صوت حقيقي، bidi ليس UAX#9 كاملًا ولا
تشكيل حروف عربية، state قيم Int فقط، 3D بلا z-buffer/GPU.

## الأدوات والحزم والأمن (فصل 15 و22-24)

- توقيع حزم **Ed25519 حقيقي** من الصفر (RFC 8032 TEST 1):
  `yevc keygen` (0600)، نشر موقّع، تحقق عند كل حلّ (عبث/
  إضافة/حذف = رفض)، سياسة `YEV_REQUIRE_SIGNATURE` و
  `YEV_TRUSTED_PUBLIC_KEYS`، `yevc verify`. بلا سلسلة شهادات
  ولا TLS بعد، والتنفيذ متغير الزمن.
- `yevc sbom` (CycloneDX 1.5 + SPDX 2.3، حتمي) و`yevc audit`
  (سلامة/أسرار/توقيعات/انحراف lock؛ محلي بلا قاعدة CVE).
- `yevc bench` بقياس حقيقي وإحصاءات ورفض غير الحتمي.
- `yevc trace/profile/debug`: تجهيز AST، شجرة نداءات، تغطية
  دوال، REPL بنقاط توقف على دخول الدوال الحرة فقط (لا
  متغيرات/أسطر، لا methods/generic/async).
- إصلاح خلل حقيقي اكتشفته المحركات: `List<Float>` كانت تخزن
  قمامة (Float يمر في xmm لنداءات runtime) — أُصلح في codegen
  x86-64 وAArch64 (الثاني مُجمَّع فقط) مع اختبار انحدار.
- اختبارات: `tests/tools_spec_e2e.py` و
  `tests/tools_spec_float_list.py` من الطرف للطرف.

## الاستضافة الذاتية (فصل 31)

`selfhost/compiler.yev` توسع من مترجم Int (~1,358 سطرًا) إلى
4,496 سطرًا: struct/enum بحمولات، String/List/Option/Result،
match بحراس، `?`، f-strings، طرق وbuiltins، runtime syscall
خاص. **نقطة ثبات محققة**: يترجم مصدره نفسه، والنسخة الناتجة
تترجم المصدر نفسه إلى Assembly مطابق حرفيًا (878,484 بايت).
اختبار `tests/engines/selfhost_spec_check.py`: 28/28 تفاضليًا
ضد Stage 0. بصراحة: ما زال نطاقًا فرعيًا (لا Float/closures/
generics/impl/trait/imports/spawn/channels)، بلا فحص ملكية،
وStage 0 بـRust ما زال يبني برامج selfhost — الاستضافة
الكاملة لم تكتمل.

## ما تبقى بصراحة

الفصل 14 كليًا (annotations/derive/macros/reflection)، actors
وTaskGroup وStream وإلغاء مهام، أنواع عددية/نصية كاملة
ووسائط مسماة وgenerators ووراثة وعقود، محركات Resource/
Device/Plugin/ML/Cloud ومصحح مستقل كامل، نافذة/إدخال حقيقي
وتشكيل عربي، TLS وسجل عام، Windows/macOS/WASM، iOS محظور
هنا (لا macOS/Xcode)، وAndroid/AArch64 بناءً وتجميعًا فقط —
لم يُشغَّل على جهاز فعلي هنا.
