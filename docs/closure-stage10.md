# إغلاق المرحلة 10 — Android وبقايا regex/dns/kv/sort وAHAP

دفعة ليلية تلقائية بأمر إبراهيم: إغلاق مرحلة مرحلة، الدقة
أولًا، إثبات الهاتف آخرًا، حفظ محلي دون رفع. العمل في فرع
`closure6-stage10` من `ac3168f`، إضافات فقط. المرجع:
`docs/CLOSURE_PASS.md` مرحلة 10 + قوائم `DEEPEN10_WAVE.md`
و`deepen10-{android,std,engines}.md`، مُعادة التدقيق ضد
الحالة الحالية بعد الموجات 11–13 ودفعات الإغلاق — فمعظم
بقايا الموجة 10 أُغلقت أصلًا في تلك الموجات، ولم يُعَد
عملها. التعداد ضد الوثيقتين: الرئيسة (20.2 نص/regex تحتها،
20.3 مجموعات/sort، 20.7 شبكات/dns، 20.11 تخزين/kv،
20.14 وسائط/جهاز، 21.2/25.1 Android) وملحقات الموبايل
(ف6 محركات الجهاز، 6.1/6.2 أذونات، 7.1/7.2 تخزين،
7.3 شبكات، 8 دورة حياة، 11.1 اختبارات جهاز، 13.1/13.4
بناء/توزيع، 14 واجهات مقترحة). التحقق المستقل:
`scripts/check_closure_stage10.py` — **60/60** (Python
`sorted`/`re`-الشكل/`hmac`/`hashlib`، عينة AHAP محسوبة
يدويًا، اختبار Java المضيف لشجرة TalkBack، كاتب
SBOM/الخصوصية على APK اصطناعي) + مثال مطوّر خارجي
`examples/stage10_closure.yev`.

## ما كان مغلقًا أصلًا قبل هذه الدفعة (تحقق، لا إعادة)

- **Android**: جسر TalkBack، safe-area/حجم خط، إجراءات
  إشعارات، روابط دافئة (موجة 11)؛ طبقات قرار المحوّلات
  والجلسات العتادية وhot reload وGPU (12/13).
- **regex**: دلالات Unicode كاملة، leftmost-first،
  split بالالتقاط، iterator، استبدال بدالة، مجموعة
  أنماط (11/12).
- **dns**: تحقق DNSSEC، DoT/DoH، DoQ، mDNS multicast،
  IXFR/UPDATE، SVCB منظمة، EDNS options، retry/failover
  (11–13).
- **kv**: TTL دائم، range/prefix، حدود حجم، إحصاءات،
  JSON، فهرس hash، إعادة كتابة ذرية، قفل بين العمليات
  (11+).
- **haptics**: استيراد/تصدير AHAP (11)؛ camera/location
  بلا بقايا (أ) معروفة منذ الموجة 10.

## المنجز في هذه الدفعة

### Android
- نطاق slider/progress في شجرة TalkBack: حقول
  `range_min|range_max|range_current` في سطر الشجرة
  (17 حقلًا، والأسطر القديمة 14 حقلًا ما تزال تُقرأ)،
  و`AccessibilityNodeInfo.setRangeInfo` في الشيم.
- مشاركة ملفات ثنائية: `YevFileProvider` (ContentProvider
  خاص بلا AndroidX، يخدم `files/share` فقط باحتواء
  canonical، قراءة فقط، منح لكل URI)، إعلان في
  manifest (`exported=false` + `grantUriPermissions`)،
  و`yevShareFile` في النشاط بمنح قراءة.
- SBOM ‏(CycloneDX 1.5 بهاشات SHA-256 للملفات المشحونة)
  وتقرير خصوصية مشتق من الـmanifest المعبأ فعليًا،
  يكتبهما `build_android_app.py` مع كل إصدار.

### regex (`std/regex.yev`)
- تأكيدات UTS #18: `\b{start}`/`\b{end}`/
  `\b{start-half}`/`\b{end-half}` (Unicode وASCII).
- أسماء مجموعات التقاط Unicode (`(?P<اسم>...)`).
- الصنف الفارغ `[]` (لا يطابق) و`[^]` (أي نقطة ترميز).
  **تغيير سلوك معلن**: `[]a]` صارت `[]` ثم `a` ثم `]`
  حرفيًا، لا صنفًا يحمل `]` و`a` (اكتب `[\]a]` لذلك)؛
  التداخل يحفظ القراءة القديمة فـ`[[]` ما يزال يطابق `[`.
- وضع CRLF ‏`(?R)`: ‏`^`/`$` حدود أسطر CRLF/LF/CR دون
  كسر زوج CRLF، والنقطة تستبعد CR وLF.
- خيار `$` قبل سطر أخير (شكل Python) عبر
  `regex_compile_options_ex`؛ الافتراضي لم يتغير.
- `regex_find_iter_from` (إزاحة بدء)،
  `regex_replace_all_fn_limit` (عدّاد للاستبدال بدالة)،
  `regex_set_captures` و`regex_set_find_all`.

### dns (`std/dns.yev`)
- EDE ‏(RFC 8914): بناء/تحليل/أسماء سجل 0–30 واستخراج
  من قائمة options.
- كوكيز DNS ‏(RFC 7873/9018): سكّ كوكي خادم
  (version+timestamp+HMAC-SHA256 مقطوع) وتحقق بسرّ
  حالي/سابق (تدوير) ونافذة ساعة ومقارنة ثابتة الزمن —
  مطابق مرجع Python HMAC بايتًا ببايت.
- سياسة خصوصية ECS ‏(سقف /24 و/56، انسحاب مستخدم،
  ثقة المحلّل)، منطق قرار RRL ‏(token bucket + slip
  TC/drop)، وخطة تقليل QNAME ‏(RFC 9156) كمنطق حالة
  لحلقة تكرارية.

### kv (`std/kv.yev`)
- `kv_scan`: مؤشر مسح قابل للاستئناف (شكل Redis SCAN)
  بترتيب مفاتيح مرتب ورمز آخر مفتاح.
- `kv_entries_sorted`، `kv_diff` (مضاف/محذوف/متغير بين
  مخزنين)، `kv_change_token`/`kv_changed_since`
  (FNV-1a على المدخلات الحية؛ ثابت عبر compaction).

### sort (`std/sort.yev`)
- `sort_by_fast`/`sorted_by_fast`/`sort_argsort_by`:
  دمج مستقر O(n log n) عام (الأصلي insertion بقي).
- فرز بمفتاح مستخرج Int/String/Float (المفتاح مرة لكل
  عنصر، مستقر)، `sort_ints_radix` ‏(LSD ‏8×8 بت، كامل
  مدى Int)، `sort_floats_fast` ‏(NaN أخيرًا O(n log n))،
  argsorts سريعة، طول بنقاط الترميز، وتجميع runs.
  ترتيب locale/UCA موجود في `std/text.yev`
  (`text_collate_compare`) ويتركب مقارنًا.

### camera/location/haptics
- عيب حقيقي أُصلح: مُتحقق AHAP كان يرفض معرفي المنحنى
  الحقيقيين `HapticIntensityControl`/
  `HapticSharpnessControl` كـunknown.
- `hap_ahap_to_pattern_sampled`: تحويل صريح بالعينة
  للمنحنيات (مضاعفة شدة/إزاحة حدة بمعنى Apple،
  استيفاء خطي، دمج مقاطع)؛ التحويل الدقيق ما يزال يرفض
  المنحنيات كلها، والصوت مرفوض في الاثنين.
- استيراد GPX ‏1.1 (`loc_track_from_gpx`) مقابل التصدير
  القائم: نقاط/ارتفاع، رفض صارم، وround-trip مثبت.
  camera بلا بقايا (أ)؛ تحقق فقط.

## التصنيف

| المكوّن | التصنيف | الباقي بالاسم |
|---|---|---|
| camera/location/haptics | (2) | محوّلات منصة حقيقية وإثبات هاتف؛ geocoding عكسي (خدمة خارجية)؛ خط RAW/HDR على بيانات محوّل |
| Android | (3) | جلسات عتاد حقيقية خلف طبقة القرار (Camera2/Location/Audio/Biometric/Bluetooth/NFC)، نقل hot-reload في بناء تطوير، عارض GLES3/Vulkan، IME InputConnection، تذكيرات مجدولة/منبه دقيق (قرار إذن)، مرجعي login/DB/network/sync، تقسيمات AAB، قواعد محلل ساكن، مواصفة MOB §14، فئات أداء، مولد bindings، مختبر snapshots، مكدس شاشات، فئات لوحي؛ إثبات جهاز/Play/FCM/iOS خارجي |
| regex | (3) | وضع بايت حقيقي `(?-u)`، طي حالة كامل (ß=SS) وlocale، دلالات POSIX submatch-longest، خصائص `\p` ثنائية إضافية، شكل بحث O(text²×states) الأسوأ |
| dns | (3) | غلاف TSIG running-digest وTKEY، خوارزميات DNSSEC ‏1/3/6/12 وهضم DS ‏3، نقل DoH فوق HTTP/2، حلقة محلّل تكراري حية من الجذر |
| kv | (2) | لا بقايا منطقية معروفة في تعداد الموجة 10؛ الأسرار في keystore المنصة (secure_storage) وإثبات جهاز مؤجل |
| sort | (3) | فرز متوازٍ (يحتاج سطح thread-pool لا تملكه الوحدة)؛ علامة NaN غير قابلة للملاحظة بلا float bitcast |

تراجع: `check_deepen10_std` (328) و`check_deepen10_engines`
(156+40) و`check_deepen11_regex` (402) و`check_deepen11_dns`
(78) ناجحة؛ `check_deepen13_android` فيه 5 فشل عربي
(arabic task/keyboard) موجود بنفس العدد على `main`
‏ac3168f قبل هذه الدفعة — ليس منها، ومسجل هنا لا مخفي.

فصول مكتملة: **0 من 31** (لا تغيير). إثبات الهاتف آخرًا
كما أُمر. لا رفع — commit محلي فقط.
