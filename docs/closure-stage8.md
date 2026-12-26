# إغلاق المرحلة 8 — device/cloud/mobile، debugger، Studio/LSP، text/http

دفعة ليلية تلقائية بأمر إبراهيم: إغلاق مرحلة مرحلة، الدقة
أولًا، إثبات الهاتف آخرًا، حفظ محلي دون رفع. العمل في فرع
`closure6-stage8` من `ac3168f`، إضافات فقط. التعداد ضد
الوثيقتين (`YEV_Specification_Draft_0_2_AR.pdf` فصول
18/20.2/20.7/20.14/20.17/22/23.2/31.7 و
`YEV_Mobile_Extensions_Specification_0_1_AR.pdf` محركات
الجهاز/الخلفية/الإشعارات/المزامنة/Studio/Debugger) وبقايا
`docs/DEEPEN8_WAVE.md` ومساراتها الأربعة، بعد خصم ما أُقفل
في المراحل اللاحقة (yev.text أُقفل (1) في المرحلة 1؛ LSP
cross-file/range/selection في المرحلة 2؛ DWARF/ptrace/
designer/packages/preview في دفعة المترجم والمرحلة 2).
التحقق المستقل: `scripts/check_closure_stage8.py`
**42/42** (51 تأكيدًا داخل برنامج YEV + مراجع Python/AWS
وخادم HTTP حي وLSP JSON-RPC وجلسة debug وDAP وStudio HTTP)
+ مثال مطوّر خارجي `examples/stage8_closure.yev`. تراجع:
cargo test 90/90، clippy/fmt نظيفان، studio test/clippy
نظيفان، deepen8 engines 147+5 وdebugger وstudio 127
وstdcore 149، mobile، engines7 (تعايش 99 وحدة)،
closure-stage2 ‏82/82.

## device/cloud/mobile — مواصفة §18 و20.14 و20.17 وMobile

- **device** (`std/device.yev`): تعداد كل مصادر الطاقة
  `/sys/class/power_supply` عبر `io_list_dir` (كان BAT0–BAT2
  فقط) وكل مناطق الحرارة؛ جدول mounts من `/proc/mounts`
  (فك هروب octal، ro/rw، أطول بادئة لمسار مع حد `/`)؛
  عمليات: `device_process_ids` من `/proc` و
  `device_process(pid)` من `/proc/<pid>/stat` (comm بأقواس
  ومسافات، ppid/threads/rss). المحللات تأخذ محتوى
  (قابلة للاختبار بتركيبات) والمغلفات تقرأ الحقيقي.
  **باقٍ (3)**: استخدام القرص (يحتاج builtin ‏statvfs غير
  موجود — لم يُزيَّف)، حساسات/شاشة/إدخال حقيقية، backend
  غير Linux. **(2)**: إثبات جهاز/هاتف أخيرًا.
- **cloud** (`std/cloud.yev`): مهلة socket حقيقية
  (`timeout_ms` افتراضي 30000، `cloud_set_timeout`، خطأ
  «timed out» مسمى — كان النظير الصامت يحجب للأبد)؛
  Retry-After بصيغة HTTP-date (IMF-fixdate، تحويل مدني
  دقيق) بجانب الثواني، موصول في إعادة المحاولة؛
  **SigV4** كامل (canonical request/query، سلسلة مفاتيح
  مشتقة) مطابق لمتجه AWS المنشور؛ JSON متداخل بمسار
  منقط `a.b.0.c` (كائنات/مصفوفات، فك هروب، غائب =
  found=false). **باقٍ (3)**: TLS داخل هذا العميل
  (std/tls منفصل، https مرفوض صراحة لا يُخفَّض)،
  pooling/keep-alive للعميل، ترويسات موقعة beyond
  host;x-amz-date (+content-type) في SigV4.
- **mobile** (`std/mobile.yev`): العمل الخلفي والإشعارات
  المعلقة أصبحا ينجوان من موت العملية مثل المزامنة:
  `mob_bg_snapshot/restore` (RUNNING يعود PENDING،
  التقدم والمحاولات محفوظة، checksum ورفض كامل للعبث،
  استمرارية next-id) و`mob_notif_snapshot/restore`
  (قنوات + قائمة، إعادة تحقق كاملة عند الاستعادة —
  نص حساس أو قناة مجهولة يُرفض ولا يُصفّ). **(2)**:
  محوّلات Android/iOS وOS prompts ودفع حقيقي وإثبات
  هاتف أخيرًا — طبقة القرار لا تعد بما يمنحه النظام فقط.

## debugger — مواصفة §23.2 و31.7

- `print <expr>` في REPL: حساب/مقارنة/منطق/دمج نصوص/
  حقل بنية `p.x`/فهرسة `xs[1]`/`.len` فوق لقطة الإطار
  المعروضة (لا كود يعمل في المصحَّح؛ `<Type>`/`?` خطأ
  مسمى لا تخمين). الاسم المفرد يحتفظ بشكل `name = value`.
- `set` لمتغيرات Float المحلية (محلّل float في الأدوات،
  تحقق host بقيمة منتهية) بجانب Int/Bool/String.
- **`yevc dap <file.yev>`**: مضيف Debug Adapter Protocol
  كامل على stdin/stdout فوق نفس الطفل المجهز بالأدوات —
  initialize/launch (برنامج مختلف يُرفض)/setBreakpoints
  (شرطية + hitCondition)/setFunctionBreakpoints/
  configurationDone/stopped/threads/stackTrace/scopes/
  variables/evaluate/continue/next/stepIn/stepOut/
  exited/terminated/disconnect. هذا هو «مصحح DAP» الباقي
  من المرحلة 2.
- **باقٍ (3)**: تغليف methods/generic/async في مصحح
  الأدوات، خطوات داخل match/closures/defer، set لمعاملات
  وحقول بنية، خيوط متعددة في مجرى الأحداث، YDI كتنسيق
  ملف مستقل (DWARF موجود من دفعة المترجم)، تصحيح بعيد/
  جهاز. **(2)**: إثبات هاتف/AArch64 أخيرًا.

## Studio/LSP — مواصفة §22

- **LSP**: call hierarchy (prepare/incoming/outgoing،
  مواقع استدعاء حقيقية)، type hierarchy
  (prepare/supertypes من extends+implements/subtypes،
  غير المحلول في الملف يُبلَّغ عند موقع الاستخدام لا
  يُخفى)، codeLens بعدّادات مراجع من نموذج الحدوث نفسه،
  onTypeFormatting (مشغلات بنيوية فقط، غير القابل للتحليل
  no-op لا خطأ أثناء الكتابة). قدرات معلنة في initialize.
  **باقٍ (3)**: hierarchy عبر الملفات، استنتاج نوع
  المستقبِل beyond التعليقات، pattern-binding types في
  hover.
- **Studio**: `POST /api/debug` (جلسة `yevc debug` بأوامر
  ونقاط توقف، نص الجلسة كاملًا)، `POST /api/profile`
  (`yevc profile --json` مدمجًا)، `POST /api/project`
  (تحرير متعدد الملفات: مجموعة ملفات تُكتب لمشروع مؤقت
  بأسماء متحقق منها بلا traversal، أفعال
  run/check/build/debug/profile على الملف الرئيسي فتعمل
  الاستيرادات بين المخازن كما على القرص) — كلها خلف نفس
  حارس CSRF/الأصل/الرمز. الواجهة العربية RTL: تبويبات
  ملفات محفوظة محليًا، زرا «مصحح» و«أداء»، حقولا نقاط
  توقف وأوامر مصحح، وrun/check يذهبان للمشروع عند تعدد
  الملفات. **باقٍ (3)**: مصمم متداخل على اللوحة
  (undo/save/load/معاينة PPM حية)، إدارة توقيع/بناء
  Android/iOS، زر إيقاف لبرنامج جارٍ (المهلة تقتله).

## std core text/http — مواصفة 20.2 و20.7

- **text**: كان مغلقًا (1)؛ أُضيفت تخصيصات ترتيب محلية
  CLDR تغير الترتيب الأولي: sv/fi (å ä ö بعد z، ‏v=w في
  sv)، da/nb/nn (æ ø å بعد z)، es (ñ بعد n)، de phonebook
  (ä→ae…). `text_collation_key_locale` /
  `text_collate_compare_locale`؛ لغة مجهولة = ترتيب الجذر
  معلنًا. **حد مسمى**: الحروف المخصصة ترتب متأخرة ضد
  CJK/غير المعين (تحويل PUA)، وtailoring فرنسي
  secondary-backwards غير منفذ.
- **http**: اتصالات دائمة keep-alive مع ترحيل بايتات
  pipelining (`http_serve_keep_alive`، سقف طلبات ومهلة
  خمول، ترويسة Connection صادقة دائمًا)، تأطير HEAD
  (ترويسات بلا جسم)، multi-range كامل
  (`http_parse_ranges` + جسم `multipart/byteranges`؛
  غير القابل للإشباع يُسقط عند وجود قابل، والكل غير
  قابل = 416 عند المستدعي). **باقٍ (3)**: أجسام طلب
  chunked في القارئ الدائم (501 كما قبل)، TLS هنا
  (https.yev يملكه).

## التصنيف

كل مكوّنات المرحلة 8 **(3)** ببقايا مسماة أعلاه (و**(2)**
لإثبات الجهاز/الهاتف المؤجل أخيرًا كما أُمر)؛ المرحلة لم
تُقفل بالكامل بمعنى الوثيقتين. فصول مكتملة: **0 من 31**
(لا تغيير). وحدات `std/`: **99** (لا وحدة جديدة). لا رفع —
commit محلي فقط.
