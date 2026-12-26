# YEV — مراجعة الإغلاق (2026-12-25)

أمر إبراهيم: «كمل من واحد إلى 14 قفل المرحلة السابق بالكامل
الأول» ثم «قفل اللغه والتجربه الهاتف في الاخر». الطريقة
الجديدة: لا توزيع على خمسة مسارات؛ كل مكوّن يُقفل كاملًا ضد
متطلبات الوثيقتين بندًا بندًا قبل الانتقال لغيره. تجربة الهاتف
في الآخر: إثبات الجهاز لا يحجب عدّ اكتمال منطق قابل للإغلاق
هنا، ويُسمى منفصلًا.

التصنيف: **(1) مكتمل بالكامل هنا** — كل بند في الوثيقة منفذ
ومختبر على هذه الآلة. **(2) مكتمل عدا إثبات الجهاز** — المنطق
مكتمل ومختبر هنا؛ الباقي محوّل منصة/إثبات هاتف مؤجل لمرحلة
الهاتف الأخيرة. **(3) لسه فيه بقايا تتقفل هنا** — في قائمة
الإغلاق بالترتيب.

## العداد بعد الدفعة الأولى

- **(1) مكتمل بالكامل هنا: 4 مكتبات** — `yev.collections`
  (20.3)، `yev.time` (20.5)، `yev.data`/`yev.json` (20.8)،
  `yev.localization` (20.16).
- **(2) مكتمل عدا إثبات الجهاز: 14** — `yev.math` (20.4،
  مسار إنتروبيا نظام التشغيل على الجهاز)، `yev.core` (20.1)
  + 9 محركات طبقة قرار
  بلا بقايا منطقية معروفة في تعدادها: camera، location،
  haptics، secure_storage، files_share، maps،
  contacts_calendar، video، sensors. الباقي لها: محوّلات
  منصة حقيقية وإثبات هاتف، مؤجلان لمرحلة الهاتف — لا يُدّعى
  وجودهما.
- فصول مكتملة بالكامل: **0 من 31** بعد (28 جزئيًا، 3
  وثائقية). الفصل 20 نفسه جزئي حتى تُقفل كل أقسامه.
- وحدات `std/`: **96**.

## الدفعة الأولى — أُقفلت واتدمجت

| المكوّن | التصنيف | الدليل |
|---|---|---|
| yev.collections 20.3 | (1) | كل دوال الكتالوج الـ13 عامة + Ordering/Map/SortedList/SearchResult + Seq كسولة؛ `check_closure_collections` 259 مقارنة؛ `docs/closure-collections.md` |
| yev.time 20.5 | (1) | الأنواع الـ10 والدوال الـ8، قاعدة IANA كاملة مضمنة 498 منطقة، فصل ساعة حائط/رتيبة؛ `check_closure_time` 9619 مقارنة؛ `docs/closure-time.md` |
| yev.data/json 20.8 | (1) | الدوال الـ9 بأسمائها، رفض الحقول الزائدة افتراضيًا، derive تسلسل؛ `check_closure_data` 122 مقارنة؛ `docs/closure-data.md` |
| yev.math 20.4 | (2) | الدوال الـ27 كلها؛ random/randomInt منطق مكتمل، إثبات إنتروبيا الجهاز مؤجل؛ `check_closure_math` 901 مقارنة؛ `docs/closure-math.md` |

عيوب حقيقية أُصلحت في الدفعة: مفاتيح JSON مكررة تُسقط بصمت،
أعداد كبيرة تُقرّب عبر Float، NaN إلى null، UTF-8 باطل مقبول،
`select timeout` بساعة الحائط، `sleep_ms` يرجع مبكرًا عند
EINTR، أصفار موقعة في math، lerp يفيض، exp يصفر دون الطبيعي،
atan2 عند (−0,−0).

## قائمة الإغلاق — بالترتيب، الأقرب أولًا

أُقفلت أيضًا: `yev.core` (20.1) بتصنيف (2) — الأنواع
Any/Dynamic/TypeInfo/Ref/Owned وClone/Default، فحص 241؛
و`yev.localization` (20.16) بتصنيف (1) — 105 لغات ببيانات
CLDR مضمنة وتقاويم هجرية وبيدي كامل، فحص 9404 مقارنة،
ونطق قارئ الشاشة على الهاتف مؤجل (2).

أُقفلت `yev.io` (20.6) بتصنيف (2) — أخطاء مكتوبة وwatch بـinotify، فحص 126.

أُقفل محركا State وAnimation بتصنيف (2) بعد تأكيد إبراهيم
«كمل الكل» — State: خلايا Float/String في نفس الرسم وbinding
وstore أحادي الاتجاه وsnapshot دقيق ومصادر بيانات؛ Animation:
اتجاه/ملء/تكرار كسري وtransition وسياسة تقليل حركة/طاقة/حرارة
ومجدول إطارات؛ فحص 146 مقارنة، `docs/closure-stateanim.md`.
الباقي لهما إثبات جهاز فقط (مكونات إدخال حقيقية، إشارات نظام
الحركة/الحرارة، GPU، AArch64) في مرحلة الهاتف الأخيرة.

محظور بفحص مخاطر التنفيذ بانتظار تأكيد إبراهيم الصريح:
`yev.text` (20.2)، `yev.log`/`yev.test` (20.15).

ثم: `yev.text` (20.2، تطبيع Unicode هو البند الثقيل)،
`yev.io` (20.6)، `yev.security`/`yev.crypto` (20.9)،
`yev.concurrent` (20.10)، `yev.storage`/`yev.db` (20.11)،
`yev.net` (20.7، بقايا UTS #46/DNSSEC في المحلّل)، محركات
Navigation/Resource/Input/Accessibility/Observability،
`yev.ui` (20.12) و`yev.graphics` (20.13) وLayout/Rendering
(منطق هنا، نافذة/GPU جهاز مؤجل)، `yev.device`/`yev.media`
(20.14)، محركات Compiler/Runtime/Memory/Task/Package/Build/
Diagnostics/Native Backend/Assembler/Linker/ABI/Debugger،
QUIC (0-RTT/v2)، الاستضافة الذاتية (تكافؤ كامل)، Android
(جلسات عتاد حقيقية خلف طبقة القرار — كود هنا، إثبات آخرًا)،
ثم الفصول 1–31 فصلًا فصلًا.

## محظور بانتظار تأكيد إبراهيم الصريح — لم يُلمس

الفئات العامة وتوابعها (تمديد generics، `@derive` على فئة
موروثة، سلسلة `super(...)`)، اكتمال YAML/Markdown/Template،
مسار التوثيق والأمثلة. أي مكوّن يحتاجها للإغلاق يُتخطى في
القائمة ويُسمى السبب.

## حدود خارجية مؤجلة لمرحلة الهاتف/الخارج

إثبات جهاز Android/AArch64، iOS (macOS/Xcode)، سجل حزم
مستضاف عام، multicast على LAN حقيقية، نشر Play/FCM.

## الترتيب بتصحيح إبراهيم: مرحلة مرحلة 1 ثم 2 ثم 3...13

لا مرحلة مغلقة بالكامل بعد. الإغلاقات الستة (collections/
time/data/localization/math/core) من مكتبات الأساس المبكرة،
لكن مرحلتها لم تُقفل كلها. القائمة الباقية مرتبة بمرحلة
الظهور، الأقدم أولًا، وإثبات الجهاز آخرًا دائمًا:

| المرحلة | الحالة | الباقي بالاسم |
|---|---|---|
| الأساس M0–M9 + موجة التعميق 1 | جارية — لم تُقفل | yev.text (تطبيع Unicode)، yev.security/crypto، yev.concurrent، yev.storage/db، yev.ui/graphics، محركات UI/Layout/Rendering/Input، اللغة (أنواع/وسائط/overloading)، المترجم/الأدوات |
| 2 | جارية — دفعة أولى منجزة | بقايا مسماة في `docs/closure-stage2.md`: TLS (P-384/X448، OCSP، name constraints، CRL/AIA، IPv6)، JPEG (SOF11، hierarchical، مشفّر حسابي/12-بت، تطبيق ICC)، LSP (hierarchy، DAP)، Studio (مصمم سحب، مصحح، رسوم أداء)، generators (async)، actors (brutal_kill) |
| 3 | جارية — دفعة أولى منجزة | بقايا مسماة في `docs/closure-stage3.md`: TLS (P-384/X448، مفاتيح مشفرة، session-ID، جلب AIA/OCSP، constant-time)، سجل (استضافة/حسابات/تزامن/HTTP2)، vision (SIFT/FFT)، audio (MP3/AAC/FLAC، جهاز)، ml (GPU/autograd/ONNX) |
| 4 | لم تبدأ | SQLite، MQTT، geo/game/server، وراثة (بقايا generic classes محظورة) |
| 5 | لم تبدأ | HTTP/2، accessibility (localization وanimation أُقفلتا)، استضافة ذاتية |
| 6 | جارية — دفعة أولى منجزة (104/104) | بقايا مسماة في `docs/closure-stage6.md`: تدقيق constant-time، صيانة `-shm` لاتصال حي، INSTEAD OF/INSERT…SELECT في triggers، WITHOUT ROWID/virtual، فهارس expression/partial، إثبات جهاز |
| 7 | لم تبدأ | سجل حزم، JPEG حسابي، graphics3d/resource/plugin، عقود/proptest |
| 8 | لم تبدأ | device/cloud/mobile، debugger، Studio/LSP، مكتبات أساس (text/http) |
| 9 | لم تبدأ | biometric/photo/media_session (قرار)، منسّق، مدير حزم، مكتبات (encoding/hash/random/decimal/url/toml/xml/ini) |
| 10 | جزئيًا (2) | camera/location/haptics في (2)؛ Android، regex/dns/kv/sort بقايا |
| 11 | جزئيًا (2) | secure_storage/files_share في (2)؛ runtime/regex/DNS بقايا، Android محوّلات |
| 12 | جزئيًا (2) | maps/contacts_calendar في (2)؛ شبكات/regex/DNS/استضافة ذاتية/Android بقايا |
| 13 | جزئيًا (2) | video/sensors في (2)؛ شبكات/QUIC/استضافة ذاتية/Android بقايا |

المحظور بفحص مخاطر التنفيذ بانتظار تأكيد صريح: text،
log/test، الفئات العامة وتوابعها، YAML/Markdown/
Template، التوثيق والأمثلة.

## دفعة إغلاق المرحلة 1 الثانية (2026-12-26)

بأمر إبراهيم «كمل الكل... قفل المرحله مرحله» ثم تصحيح الإيقاع
«مش بسرعه... عشان ما تغلطش»: الدقة أولًا، مرحلة مرحلة، تحقق
كامل قبل الانتقال. أُقفلت واتدمجت خمسة مسارات بتصنيف (2)
مكتمل عدا إثبات الجهاز/الخارجي المؤجل آخرًا:

| المكوّن | التصنيف | الدليل |
|---|---|---|
| State + Animation | (2) | خلايا Float/String وbinding وstore وsnapshot؛ اتجاه/ملء وtransition وسياسة تقليل حركة؛ فحص 146 مرجعًا؛ `docs/closure-stateanim.md` |
| yev.ui + yev.graphics + UI/Layout/Rendering/Input | (2) | 28 مكوّن كتالوج و14 نوع رسوم و11 دالة؛ فحص 188 مرجعًا؛ `docs/closure-ui.md` |
| yev.log + yev.test (20.15) | (2) | Logger/Metrics/Trace/Diagnostics + دوال اختبار الكتالوج الـ13 وحجب أسرار تلقائي؛ فحص 127+40؛ `docs/closure-logtest.md` |
| yev.storage + yev.db (20.11) | (2) | 3 محركات sqlite/memory/yevdb وALTER TABLE ونسخ مشفر؛ فحص 270 مرجعًا؛ `docs/closure-storage.md` |
| yev.security + yev.crypto (20.9) | (2) | AEAD فقط وEd25519/ECDSA وخزنة مشفرة 0600؛ فحص 362 مرجعًا؛ `docs/closure-security.md` |

العداد الآن: **(1) مكتمل بالكامل هنا: 4** (collections، time،
data/json، localization). **(2) مكتمل عدا إثبات الجهاز: 23**
— السابق 12 + State وAnimation وyev.ui وyev.graphics ومحركات
UI/Layout/Rendering/Input الأربعة وyev.log/test وyev.storage/db
وyev.security/crypto. فصول مكتملة: **0 من 31** بعد. وحدات
`std/`: **96**.

عيوب حقيقية أُصلحت في الدفعة: أسرار تُخزن بنص صريح في
observability، trace id ثابت لكل العمليات، كتابة عربية تُسقط
بصمت وbackspace يفسد UTF-8، تركيز يهرب من النوافذ، `db_save`
يعيد الكتابة في المكان (انهيار يدمر النسخة الوحيدة)، معاملة
تبلغ نجاحًا بعد فشل، AArch64 لا يتجمع لثوابت 64-بت، snapshot
يحتوي inf لا يُقرأ، spring قاسٍ يتباعد إلى NaN.

**محظور بفحص مخاطر التنفيذ رغم تأكيد «كمل الكل»** — توقف ولم
يُلتف عليه، يحتاج تأكيدًا صريحًا جديدًا يسمي المحتوى:
`yev.text` (20.2، تطبيع Unicode)،
مسار اللغة/المترجم/الأدوات شاملًا الفئات العامة وتمديد generics
و`@derive` على فئة موروثة وسلسلة `super(...)`. زائد المحظور
السابق: YAML/Markdown/Template، التوثيق والأمثلة.

حالة المرحلة 1 (الأساس + موجة 1): **جارية — لم تُقفل**؛ الباقي
بالاسم: yev.text، اللغة/المترجم/الأدوات
(محظورة أعلاه)، yev.net (20.7 بقايا UTS #46/DNSSEC)،
yev.device/media (20.14)، محركات
Navigation/Resource/Accessibility/Observability وبقايا محركات
المترجم. المراحل 2–13 لم تبدأ إغلاقًا بعد (10–13 جزئيًا (2)
كما في الجدول أعلاه) — لا انتقال قبل قفل المرحلة 1.

## إغلاق yev.text (20.2) — 2026-12-26

بعد تأكيد إبراهيم الصريح باستمرار كل المسارات المحظورة
بالاسم وإغلاق مرحلة مرحلة تلقائيًا (الدقة أولًا): أُقفل
`yev.text` بتصنيف **(1) مكتمل بالكامل هنا** — دوال الكتالوج
الـ15 بأسمائها، تطبيع Unicode بأشكاله الأربعة، حالة كاملة مع
locale (tr/az/lt/سيغما أخيرة) وطي حالة، تقسيم
grapheme/word/sentence، ترتيب UCA جذري؛ جداول Unicode 15.1
مضمّنة. الدليل: `check_closure_text` 5915 مقارنة مرجعية
(شامل كل نقطة ترميز معيّنة للتطبيع/الحالة، كل حالات
UAX #29 الرسمية الـ3525، 1800 مقارنة ترتيب ضد ICU)؛
`docs/closure-text.md`. العداد: (1) أصبح **5** (+text)،
وحدات `std/` أصبحت **97** (+text_unicode). باقي المرحلة 1
بالاسم: yev.concurrent، اللغة/المترجم/الأدوات، yev.net
(بقايا UTS #46/DNSSEC)، yev.device/media، محركات
Navigation/Resource/Accessibility/Observability وبقايا
محركات المترجم.

`yev.concurrent` (20.10 + فصل 13) أُقفل (2) في 2026-12-26 بعد
تأكيد إبراهيم الصريح باسمه: الدوال الـ13، rendezvous، select
إرسال، actors try/timeout/cancellable، إصلاح سباقات بيانات
وخروج عملية، نموذج ذاكرة منفصل؛ 77 فحصًا/105 مقارنات في
`scripts/check_closure_concurrent.py`، التفاصيل والحدود في
`docs/closure-concurrent.md`. الباقي إثبات جهاز فقط.

مسار اللغة/المترجم/الأدوات (إغلاق المرحلة 1): نُفّذ في Stage 0
بأمر صريح من إبراهيم سمّى الفئات العامة وتمديدها و`@derive` على
فئة موروثة وسلسلة `super(...)` — زائد overloading وvariadic
والمشغلات والسمات/الطرق العامة وصيغ بناء جديدة وإصلاح تعيين
stat/fstat/lstat في AArch64 للمترجم الذاتي. الفحص
`scripts/check_closure_langtools.py` (99 مرجعًا) والتوثيق
`docs/closure-langtools.md` بتصنيف (1)/(2)/(3) صريح؛ أكبر باقٍ
هو تكافؤ المترجم الذاتي مع الصيغ الجديدة (رفض subset واضح).
عدادات الفصول لا تتغير (0 من 31).

## دفعة إغلاق المرحلة 1 الثالثة (2026-12-26)

بأمر إبراهيم «كمل وكل مرحله تكملها للاخر ما تسالنيش تاني
وتكمل تلقائي» — تأكيد صريح لكل المسارات المحظورة بالاسم.
أُقفلت واتدمجت أربعة مسارات:

| المكوّن | التصنيف | الدليل |
|---|---|---|
| yev.text (20.2) | (1) | تطبيع Unicode كامل وUCA؛ 5915 مقارنة؛ `docs/closure-text.md` |
| yev.concurrent (20.10 + فصل 13) | (2) | rendezvous وselect إرسال وactors؛ 77 فحصًا/105 مقارنات؛ `docs/closure-concurrent.md` |
| اللغة/المترجم/الأدوات | (1) جزئيًا | فئات عامة وتمديدها وderive على موروثة وsuper(...) وoverloading؛ 99 فحصًا؛ بقايا مسماة في `docs/closure-langtools.md` |
| Navigation/Resource/Accessibility/Observability | (2) | 137 مقارنة؛ `docs/closure-engines1.md`؛ Compiler/Runtime طبقة قرار، التنفيذ بقايا |

العداد الآن: **(1) مكتمل بالكامل هنا: 5** (+text).
**(2) مكتمل عدا إثبات الجهاز: 28** (+concurrent والمحركات
الأربعة). فصول: **0 من 31**. وحدات `std/`: **98**.
التحقق على الشجرة المدمجة: cargo test 84/84، clippy نظيف،
fmt نظيف، فحوص الإغلاق الأربعة الجديدة ناجحة
(5915+105+99+137). إصلاح دمج: حقول FnDecl الجديدة في
مصنع actor، وبناء yevc طازج قبل الفحوص.

**محظور بفحص مخاطر التنفيذ رغم التأكيد** — لم يُلتف عليه:
yev.net (UTS #46/DNSSEC في المحلّل) وyev.device/media
(20.14) في worktree `yev-closure3-netdevice`؛ التعداد منجز
قراءة فقط. بقايا مرحلة 1 المسماة: net/device/media
(محظورة)، بقايا langtools (تكافؤ self-host أكبرها)، تنفيذ
Compiler/Runtime (devirtualization/escape/LTO/PGO وأوضاع
yevc)، عيب `gmap_get<String,Any>`، YAML/Markdown/Template،
التوثيق والأمثلة. المرحلة 1 لم تُقفل بعد؛ الإغلاق مستمر
تلقائيًا مرحلة مرحلة.

## مسار التوثيق والأمثلة (2026-12-26)

بعد تأكيد إبراهيم الصريح للمسار المحظور سابقًا: دليل لغة من
13 فصلًا (`docs/guide/`) يطابق اللغة المنفذة، مرجع مولد لكل
وحدة من وحدات `std/` الـ98 (`docs/std/` بـ
`scripts/gen_std_docs.py`) بمثال قابل للتشغيل لكل وحدة
(`examples/std/`)، وكل الأمثلة الموثقة (121) والأمثلة القائمة
(26) تُستخرج وتُجمَّع وتُشغَّل وتُقارن مخرجاتها في
`scripts/check_closure_docs.py` (1052 فحصًا). `yevc doc` صار
ينقل تعليقات `///` و`/** */`. صُححت صفوف قديمة في
`SPEC_COVERAGE.md` (device/task/package/storage/security/
media/plugin/ml/cloud/debugger) وعدد الوحدات في README
(97 ← 98). التصنيف **(2)** مكتمل عدا إثبات الجهاز؛ الحدود
المسماة في `docs/closure-docs.md`. لم يعد التوثيق والأمثلة
في قائمة المحظور.
## دفعة إغلاق المرحلة 2 الأولى (2026-12-26)

دفعة واحدة: TLS/تشفير، JPEG، LSP/Studio،
generators/actors — التفاصيل والتعداد بندًا بندًا ضد
الوثيقتين في `docs/closure-stage2.md`، والدليل
`scripts/check_closure_stage2.py` **82/82** (OpenSSL/Python
ssl، Pillow، مشفّر lossless من المواصفة، ffmpeg، LSP
JSON-RPC، Studio HTTP) + مثال `examples/stage2_closure.yev`.

المنجز: سلاسل ومخططات توقيع SHA-384/512 (RSA PKCS#1/PSS
وECDSA) مع بقاء التحقق إلزاميًا بلا skip-verify، ALPN
متعدد، اختيار شهادة SNI (دقيق/wildcard/require)، تدوير
مفاتيح تذاكر؛ JPEG: بيانات EXIF/ICC/JFIF/COM واتجاهات
1–8، فك lossless SOF3 (متنبئات 0–7، point transform،
restart، دقة 2..16)، ارتفاع DNL، مستويات خام كاملة
الدقة؛ LSP: مراجع/إعادة تسمية عبر الملفات، تنسيق نطاق،
نطاقات اختيار؛ Studio: عارض حزم/تراخيص ومعاينة UI خلف
نفس حارس CSRF؛ وحدة `std/generator.yev` جديدة (مركّبات
كسولة + جسر Stream)؛ إشراف: jitter وterminate/restart
بالمعرف وأطفال قالب. عيب حقيقي أُصلح: تنبؤ صف إعادة
ضبط restart في lossless كان يطبق القيمة الابتدائية على
الصف كله.

التصنيف: كل مكوّنات المرحلة 2 **(3)** ببقايا مسماة في
وثيقة الإغلاق؛ المرحلة لم تُقفل. فصول: **0 من 31**.
وحدات `std/`: **99**. إثبات الهاتف آخرًا. لا جزء حُظر
بفحص مخاطر التنفيذ.

## دفعة إغلاق 4 (2026-12-26، ليلًا)

إبراهيم نايم: إغلاق تلقائي مرحلة مرحلة، حفظ محلي بنسخ
وcommits، بلا دفع. أُدمجت خمسة مسارات: langtools remainders
(122 فحصًا؛ gmap Any أُصلح، derive عام، RAII/lazy/static/
companion، associated types، Array/dyn، Int128/Float16،
rich imports، UCD كامل، LSP rename/range)، Compiler/Runtime
تنفيذ (40 فحصًا؛ devirtualization/escape/unrolling/
vectorization/LTO/PGO، أوضاع بناء، DWARF/ptrace، Studio
designer)، YAML/Markdown/Template (158 مرجعًا، تصنيف (3)
ببقايا مسماة)، docs/examples (1063 فحصًا، تصنيف (2)، دليل
13 فصلًا ومرجع 99 وحدة بأمثلة قابلة للتشغيل)، مرحلة 2
(82/82؛ TLS SHA-384/512 وALPN/SNI/ticket rotation، JPEG
EXIF/lossless، LSP cross-file، Studio packages/preview،
generator وحدة 99، supervision؛ كلها (3) ببقايا مسماة).
العداد: (1) 5، (2) 29 (+docs/examples)، فصول 0/31، وحدات
99. التحقق مدمجًا: cargo test 90/90، clippy/fmt نظيفان،
فحوص الإغلاق الجديدة كلها ناجحة. إصلاحات دمج: Studio
design+packages/preview معًا، LSP rename/range موحد، quic
sig-scheme. المحظور باقٍ: net/device/media. المرحلتان 1 و2
لم تُقفلا بالكامل بعد؛ الإغلاق مستمر للمراحل 3–7.


## دفعة إغلاق المرحلة 3 الأولى (2026-12-26، ليلًا)

إبراهيم نايم: إغلاق تلقائي، حفظ محلي بلا دفع، الدقة أولًا،
إثبات الهاتف آخرًا. التفاصيل والتعداد بندًا بندًا ضد
الوثيقتين في `docs/closure-stage3.md`، والدليل
`scripts/check_closure_stage3.py` **83/83** (OpenSSL
CA/CRL/OCSP و`s_client`، Python ssl، colorsys، audioop) +
مثال `examples/stage3_closure.yev`.

المنجز: TLS/X.509 — name constraints، إلغاء CRL fail-closed
باتجاهين، OCSP stapling في 1.3 و1.2 (طلب/اشتراط عميل، لصق
خادم)، استخراج روابط AIA/CRL DP (الجلب عمدًا خارج التحقق)،
بحث مسار cross-signed، اتصال IPv6 `::1`، وبقاء التحقق
إلزاميًا بلا skip-verify. سجل الحزم — قنوات
stable/beta/nightly وحلّها عند المستهلك، بحث، عدّاد
تنزيلات، blocklist، advisories مع تحذير عميل، rate limiting
429، إدارة مالكين وتدوير موقّع مدققة. vision — لون/HSV/PPM،
bilateral، Harris، Hough، NCC. audio — RBJ كامل، sinc
anti-aliased، G.711، MIDI SMF، MFCC. ml — MLP، SVM خطي
ونواة RBF، random forest/OOB، gradient boosting، sparse،
grid search، تسلسل نماذج. عيوب حقيقية أُصلحت: نسخ إعدادات
المصافحة يُسقط حقول الإلغاء، عميل 1.2 يرفض امتداد
status_request، سباق IPC في سجل HTTPS يعلّق الطلبات، وJSON
بحث السجل بقوس زائد.

التصنيف: كل مكوّنات المرحلة 3 **(3)** ببقايا مسماة في وثيقة
الإغلاق؛ المرحلة لم تُقفل. فصول: **0 من 31**. وحدات
`std/`: **99**. إثبات الهاتف آخرًا. لا جزء حُظر بفحص مخاطر
التنفيذ، ولم يُدفع شيء.
## دفعة إغلاق 7 (2026-12-26، ليلًا)

سجل حزم: بحث وعدّادات تنزيل وإدارة ملّاك وتدوير موقّع
بتوقيعي المفتاحين وقنوات وتنبيهات ثغرات وSBOM ومرساة
رأس تدقيق وحدّ معدل (وإصلاح سباق IPC كان يعلّق الطلبات).
JPEG: مشفّرات lossless SOF3 وحسابي SOF9 و12-بت، مسحات
interleaved جزئية، تطبيق ICC matrix/TRC. محركات: OBJ
وملمس ومشهد وأنيميشن وskinning وظل وAA، حزمة resource
مضغوطة وفهرس كسول وتوقيع، plugin بـABI/hooks/إعادة
تحميل ساخنة. عقود async وproptest حالة/نموذج وقاعدة
فشل وتغطية دلاء وسجلات. التحقق: `check_closure_stage7`
78/78 + مثال خارجي؛ تراجع contracts7/engines7/
jpeg_arith12/registry7 ناجح. التصنيف: كلها **(3)**
ببقايا مسماة في `docs/closure-stage7.md` (استضافة عامة
وحسابات ذاتية وتزامن خادم، SOF11 وhierarchical ومشفّر
تقدمي حسابي وICC LUT، sandbox إضافات، عقود عبر ملفات
وactor/lazy ومبرهن ساكن، اكتشاف اختبارات). فصول 0/31.
إثبات الهاتف آخرًا، بلا رفع.

## دفعتا إغلاق 5 و6 (2026-12-26، ليلًا)

مراحل 3–7 ثم 8–13 أُدمجت محليًا بلا دفع. مرحلة 3 (83/83)،
4 (97/97)، 5 (48/48؛ HTTP/2 وإمكانية وصول (2))، 6 (104/104؛
TLS P-384/X448 وOCSP/CRL وSQLite WAL)، 7 (78/78؛ سجل
وJPEG وgraphics3d وplugin وعقود/proptest)، 8 (42/42؛
device/cloud/mobile وDAP وStudio/LSP)، 9 (66/66)، 10
(60/60)، 11 (139/139؛ وحدات regex_bytes/dns_policy/
net_idna/secure_files_adapter)، 12–13 (74/74؛ QUIC v2
و0-RTT). العداد: (1) 5، (2) 29+، فصول 0/31، وحدات 103.
لا مرحلة مغلقة بالكامل بعد؛ بقايا كل مرحلة مسماة في
docs/closure-stage*.md. ملاحظات دمج صادقة: blocklist السجل
من مرحلة 3 لم ينجُ من دمج مرحلة 7 (يحتاج إعادة)، فحص
stage4 وgen-1 في stage5 فشلا تحت حمل متوازٍ/OOM ولم
يُعادا منفردين بعد، check_deepen13_quic يفشل على الأساس.
المحظور باقٍ: net/device/media. إثبات الهاتف أخيرًا.

## إعادة blocklist السجل (2026-12-26، ليلًا)

ملاحظة الدمج أعلاه عولجت: blocklist مرحلة 3
(`.registry/blocked.json`) أُعيدت فوق مزايا مرحلة 7 كلها
(بحث/تنزيلات/ملّاك/تدوير/قنوات/advisories/SBOM/مرساة
تدقيق/حدّ معدل محفوظة). المحظور: نشر مرفوض 403 مدققًا
(https ومحلي)، مخفي من البحث، وفهرس/بيانات/ملفات/SBOM
مرفوضة 403 فلا تنزيل ولا عدّ، وحلّ محلي مرفوض؛
advisories تبقى ظاهرة؛ ملف تالف يفشل مغلقًا؛ إلغاء الحظر
يعيد كل شيء. إدارة المشغّل:
`yevc registry block|unblock|blocked`. التحقق:
`scripts/check_closure_blocklist.py` **43/43** (TLS حقيقي +
مستهلك خارجي يبني ويشغّل) + اختبار وحدة Rust. التصنيف
يبقى **(3)** ببقايا مسماة في `docs/REGISTRY.md` (لا قواعد
لكل نسخة/نمط، لا مسار https للمشغّل، لا استضافة عامة).
العداد بلا تغيير: (1) 5، (2) 29+، فصول 0/31، وحدات 103.
إثبات الهاتف أخيرًا، بلا رفع.

## دفعة إغلاق 7 — QUIC (2026-12-26)

فشل check_deepen13_quic عند echo_client_aes128 لم يكن عيب
QUIC: السكربت يحتفظ بنحو 20 ملفًا تنفيذيًا (~2.3MB لكلٍّ،
~46MB) في مجلد مؤقت واحد، و/tmp هنا tmpfs بحجم 512MB
مشترك بين دفعات متوازية؛ امتلاؤه يقتل البناء بـENOSPC عند
أي echo_client_* يصادف الحد. الإصلاح: مجلد العمل المؤقت
تحت target/ (على القرص، خارج git) ما لم يُضبط TMPDIR.
التحقق منفردًا: PASS ‏112/112 حتى مع /tmp ممتلئًا 97%،
وstage1213 ‏74/74 وTLS ‏22/22. بقايا: سكربتات فحص أخرى ما
زالت على /tmp الافتراضي وقد تصاب بنفس ENOSPC تحت التوازي؛
multicast mDNS مرفوض EPERM في هذه البيئة والبديل unicast
يجيب (ملحوظة السكربت نفسها).

## دفعة إغلاق 7 — بقايا المراحل (2026-12-26، ليلًا)

إبراهيم نايم: إغلاق تلقائي مرحلة مرحلة، حفظ محلي بنسخ
وcommits، بلا دفع، إثبات الهاتف أخيرًا. أُدمجت سبعة مسارات:
blocklist السجل أُعيدت فوق مرحلة 7 (43/43)؛ فشل QUIC كان
ENOSPC على /tmp لا عيب QUIC (112/112)؛ تكافؤ المترجم الذاتي
مع صيغ langtools (146 فحصًا؛ فئات عامة وتمديد وderive على
موروثة وsuper(...) وoverloading وغيرها)؛ حقول OCSP الضائعة
في دمج TLS مرحلة 6 أُعيدت؛ مسارات سجل مرحلة 3 أُعيدت بجانب
مرحلة 7 (stage3 83/83، stage7 78/78)؛ SQLite مرحلة 4
الضائع في دمج مرحلة 6 أُعيد (stage4 98/98، stage6 104/104)؛
stage5 أُصلح (44/45؛ الباقي OOM نقطة الثبات gen-1 على ذاكرة
هذه الآلة). العداد بلا تغيير: (1) 5، (2) 29+، فصول 0/31،
وحدات 103، لا مرحلة مغلقة بالكامل بعد. المحظور باقٍ بانتظار
تأكيد إبراهيم الصريح بالاسم: yev.net runtime
(UTS #46/DNSSEC في المحلّل)، yev.device/media. بقايا مسماة:
نقطة ثبات gen-1 (ذاكرة)، تكافؤ self-host جزئي (Char UCD
كامل، derive بسلف مستورد، struct/enum derive تسلسل)،
aarch64.assembles في check_closure_storage (سابق للوجود).

## دفعة إغلاق 8 (2026-12-26، صباحًا)

إبراهيم نايم: إغلاق تلقائي مرحلة مرحلة، حفظ محلي بنسخ
وcommits، بلا دفع، إثبات الهاتف أخيرًا. أُدمجت خمسة مسارات:
تكافؤ المترجم الذاتي (Char UCD كامل لكل نقطة ترميز، derive
بسلف مستورد وsuper مستوردة، overloads مستوردة، نقاء مستورد،
derive تسلسل struct/enum، تكافؤ استنتاج؛ 131 فحصًا)؛ سجل
الحزم (خدمة متزامنة خيط لكل اتصال/طلب مع قفل كتابة، نقل
HTTP/2 بـALPN على نفس المنفذ؛ 57/57 بنظراء curl/nghttp2)؛
إصلاح aarch64.assembles (سبب جذري: إزالة تكرار LLVM لثوابت
ldr =imm عبر الملف يفيض مدى ±1MiB — كلها movz/movk الآن،
storage 270/270)؛ تقوية سكربتات الفحص ضد ENOSPC (86 سكربتًا
خدشها تحت target/check-tmp ما لم يُضبط TMPDIR)؛ تحرير arena
(mark-sweep محافظ في runtime syscall والمترجم الذاتي: نقطة
ثبات gen-1 من OOM عند 4990MiB إلى 693MiB، gen-2 ‏446MiB،
متطابقة حرفيًا). إصلاح دمج: select في https المستوردة كشف
تباعد postfix_stop في المترجم الذاتي مع المسافات بعد عرض
الاستيراد — أُصلح كالفاحص. التحقق مدمجًا تسلسليًا: cargo
test 93/93، fmt نظيف، clippy بلا تحذيرات، stage5 48/48
(نقطة ثبات 12,558,773 بايت)، closure8 selfhost 131،
closure7 selfhost 146، registry 57/57، arena 11/11،
storage 270/270. العداد بلا تغيير: (1) 5، (2) 29+، فصول
0/31، وحدات 103، لا مرحلة مغلقة بالكامل بعد. المحظور باقٍ
بانتظار تأكيد إبراهيم الصريح بالاسم: yev.net runtime
(UTS #46/DNSSEC في المحلّل)، yev.device/media. بقايا مسماة:
سجل مستضاف عام وحسابات ذاتية، pkg: غير ملخصة للفاحص،
runtime libc/AArch64 بلا جمع، إثبات هاتف أخيرًا.

## دفعة إغلاق 9 — بقايا المراحل (2026-12-26)

تدقيق بقايا كل مرحلة بالاسم وإغلاق أقرب القابل للإغلاق
هنا، إضافات فقط، بلا دفع، إثبات الهاتف أخيرًا. أُغلق:
مولدات async فوق Stream (مرحلة 2)، UPS وارتفاع GeoJSON
وWKT EMPTY وECS وحلقة خادم WebSocket طويلة العمر وحدّ
طابور MQTT غير المتصل وحفظ خصائص الرسائل بصيغة YEVB2
مع بقاء قراءة YEVB1 (مرحلة 4). الدليل:
`scripts/check_closure9_stages.py` 34/34 + مثال خارجي؛
تراجع stage4 ‏98/98 وstage2 ‏78/79 (الثانية: ثنائي
Studio غير مبني في هذه الشجرة الطازجة). التعداد الكامل
للباقي مرحلة مرحلة في `docs/closure9-stages.md`.
العداد بلا تغيير: (1) 5، (2) 29+، فصول 0/31، وحدات
103، لا مرحلة مغلقة بالكامل بعد. المحظور باقٍ بانتظار
تأكيد إبراهيم الصريح بالاسم: yev.net runtime
(UTS #46/DNSSEC في المحلّل)، yev.device/media — لم
يُحاول أيٌّ منهما في هذه الدفعة.

### دفعة 9 مدمجة كاملة (2026-12-26)

أربعة مسارات اتدمجت فوق `f900fce` بلا دفع: بقايا المراحل
(34/34)، سجل الحزم — حسابات ذاتية وشفافية وحدود لكل IP
وضغط/chunked وkeep-alive (88/88)، استضافة ذاتية — pkg:
للفاحص وحدّ extern وDeserialize الفارغ وتحميل طرق Stage 0
(273)، ذاكرة — جمع في libc/AArch64 وبعد spawn وإرجاع
الصفحات (25/25، نقطة ثبات متطابقة). التحقق على الشجرة
المدمجة بعد إعادة بناء yevc: cargo test ‏99/99، fmt نظيف،
clippy أربع تحذيرات سابقة فقط. العداد بلا تغيير: (1) 5،
(2) 29+، فصول 0/31، وحدات 103، لا مرحلة مغلقة بالكامل
بعد. المحظور باقٍ: yev.net runtime (UTS #46/DNSSEC)،
yev.device/media. إثبات الهاتف أخيرًا.

### دفعة 10 مدمجة كاملة (2026-12-26)

خمسة مسارات اتدمجت فوق `89e2391` بلا دفع: استضافة ذاتية
(208، نقطة ثبات متطابقة)، مرحلة 2 JPEG/LSP/Studio
(51/51)، مرحلة 3 رؤية/صوت/ML ‏(47/47)، مرحلة 4
SQLite/MQTT TLS/Karney ‏(316/316)، مراحل 6–9
TLS P-521/Ed448 وموارد وإضافات وعقود واختبار وتنسيق
وحزم (28/28). أُصلح انحدار دمج في LSP (توقيع decls).
التحقق على الشجرة المدمجة بعد إعادة بناء yevc وStudio:
cargo test ‏99/99، fmt نظيف، clippy تحذير واحد سابق.
العداد بلا تغيير: (1) 5، (2) 29+، فصول 0/31، وحدات
103، لا مرحلة مغلقة بالكامل بعد. المحظور باقٍ:
yev.net runtime (UTS #46/DNSSEC)، yev.device/media.
إثبات الهاتف أخيرًا.

### دفعة 11 مدمجة كاملة (2026-12-26)

خمسة مسارات اتدمجت فوق `c609300` بلا دفع: JPEG/LSP
(38/38)، رؤية/صوت/ML ‏(55/55)، مرحلة 4 جداول افتراضية
SQLite وإعادة لعب وTLS/HTTP2 ‏(104/104)، مراحل 5–9
(36/36)، مراحل 10–13 regex بايت وTSIG/TKEY وDoH/HTTP2
وفرز متوازٍ وQUIC CUBIC/Android قرارات (123/123، خمس
وحدات جديدة). أُصلح تعارض دمج LSP (اتحاد diagnosticProvider
ومشغّل `{`). التحقق على الشجرة المدمجة بعد بناء release:
cargo test ‏102/102، fmt نظيف، clippy تحذيران سابقان،
الفحوص الخمسة كلها ناجحة. العداد بلا تغيير: (1) 5،
(2) 29+، فصول 0/31، وحدات 108، لا مرحلة مغلقة بالكامل
بعد. المحظور باقٍ: yev.net runtime (UTS #46/DNSSEC)،
yev.device/media. إثبات الهاتف أخيرًا.

### دفعة 12 مدمجة كاملة (2026-12-26)

خمسة مسارات اتدمجت فوق `6b55dcf` بلا دفع: مرحلة 8
statvfs/سحابة TLS ومجمعات/مصحح/http chunked ‏(48/48)،
مرحلة 9 تنسيق تعليقات وحزم متعددة الإصدارات ‏(34/34)،
مرحلة 4 وراثة RTTI/لعبة TOI وجسر MQTT ‏(72/72)،
مراحل 5–7 HTTP/2 tunnel وقارئ خلفي وAIA/OCSP وعقود
actor/lazy ‏(32/32)، مراحل 12–13 QUIC HyStart++/BBR
وDNS موثوق UPDATE/IXFR ‏(132/132، وحدتان جديدتان).
أُصلح سباق حقيقي: قارئ HTTP/2 الخلفي كان يجوع المرسلين
بإعادة قفل mutex فورًا — نافذة تنازل ومهلة رتيبة.
التحقق على الشجرة المدمجة: cargo test ‏106/106، fmt
نظيف، clippy تحذيران سابقان، الفحوص الخمسة كلها ناجحة.
العداد بلا تغيير: (1) 5، (2) 29+، فصول 0/31، وحدات
110، لا مرحلة مغلقة بالكامل بعد. المحظور باقٍ:
yev.net runtime (UTS #46/DNSSEC)، yev.device/media.
إثبات الهاتف أخيرًا.

### دفعة 13 مدمجة كاملة (2026-12-26)

خمسة مسارات اتدمجت فوق `484543d` بلا دفع: عدالة
قناة/Mutex FIFO بتذاكر في كل runtime والمترجم الذاتي
وSemaphore بلا polling (47/47)، مراحل 1–3 LSP
بنسبة نوع المستقبِل ورؤية kd-tree وFLAC metadata
وONNX Resize (29/29)، مراحل 4–7 WebSocket-over-TLS
وHTTP/2 push من الراوتر ومجيب OCSP حي ومبرهن عقود
خطي (25/25)، مراحل 8–11 تعليقات منسّق في مكانها
وSigV4 presigned وKEY/DH وHyStart++ (55/55)، مراحل
12–13 DNS NOTIFY/refresh/TSIG ردود/تمرير UPDATE
وترميز ECN (74/74، وحدتان جديدتان). التحقق على
الشجرة المدمجة بعد بناء release: cargo test ‏108/108،
fmt نظيف، clippy تحذيران سابقان، الفحوص الخمسة كلها
ناجحة. العداد بلا تغيير: (1) 5، (2) 29+، فصول
0/31، وحدات 112، لا مرحلة مغلقة بالكامل بعد.
المحظور باقٍ: yev.net runtime (UTS #46/DNSSEC)،
yev.device/media. إثبات الهاتف أخيرًا.

### دفعة 14 مدمجة كاملة (2026-12-26)

خمسة مسارات اتدمجت فوق `bce66c0` بلا دفع: عدالة
RwLock مرحلية ومجدول FIFO وانتظار actor/supervisor حاجب
(49/49)، مراحل 1–3 استنتاج LSP عبر الملفات وFourier-Mellin
وFLAC apodization وML conv/ONNX ‏(53/53)، مراحل 4–7 MQTT
متعدد طرق المصادقة وجسر ببيانات/TLS لكل طرف وCCD
ومبرهن abs/min/max ‏(70/70)، مراحل 8–11 سحابة mTLS
ومنّسق تعليق آخر معامل وDNS DH وkv CAS ‏(59/59)، مراحل
12–13 توقيع منطقة DNSSEC وPlus Code قصير (59/59،
وحدتان جديدتان). العداد بلا تغيير: (1) 5، (2) 29+،
فصول 0/31، وحدات 114، لا مرحلة مغلقة بالكامل بعد.
المحظور باقٍ: yev.net runtime (UTS #46/DNSSEC)،
yev.device/media. إثبات الهاتف أخيرًا.
