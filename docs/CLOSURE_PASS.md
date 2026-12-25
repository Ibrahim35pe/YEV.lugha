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
- **(2) مكتمل عدا إثبات الجهاز: 12** — `yev.math` (20.4،
  مسار إنتروبيا نظام التشغيل على الجهاز)، `yev.core` (20.1)
  + 9 محركات طبقة قرار
  بلا بقايا منطقية معروفة في تعدادها: camera، location،
  haptics، secure_storage، files_share، maps،
  contacts_calendar، video، sensors. الباقي لها: محوّلات
  منصة حقيقية وإثبات هاتف، مؤجلان لمرحلة الهاتف — لا يُدّعى
  وجودهما.
- فصول مكتملة بالكامل: **0 من 31** بعد (28 جزئيًا، 3
  وثائقية). الفصل 20 نفسه جزئي حتى تُقفل كل أقسامه.
- وحدات `std/`: **92**.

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

محظور بفحص مخاطر التنفيذ بانتظار تأكيد إبراهيم الصريح:
`yev.text` (20.2)، `yev.log`/`yev.test` (20.15) ومحركا State و
Animation — تدقيقهما القرائي جاهز وبقاياهما المنطقية مسماة
(State: خلايا Float/String وbinding وstore وsnapshot؛
Animation: اتجاه/ملء وtransition وسياسة تقليل الحركة).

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
| 2 | لم تبدأ إغلاقًا | TLS/تشفير، JPEG، أدوات LSP/Studio، لغة (generators/actors بقايا) |
| 3 | لم تبدأ | TLS خادم/سجل، vision/audio/ml |
| 4 | لم تبدأ | SQLite، MQTT، geo/game/server، وراثة (بقايا generic classes محظورة) |
| 5 | لم تبدأ | HTTP/2، animation/accessibility (localization أُقفلت)، استضافة ذاتية |
| 6 | لم تبدأ | TLS 1.2/mTLS/PSK، supervision، state/navigation/observability، SQLite WAL |
| 7 | لم تبدأ | سجل حزم، JPEG حسابي، graphics3d/resource/plugin، عقود/proptest |
| 8 | لم تبدأ | device/cloud/mobile، debugger، Studio/LSP، مكتبات أساس (text/http) |
| 9 | لم تبدأ | biometric/photo/media_session (قرار)، منسّق، مدير حزم، مكتبات (encoding/hash/random/decimal/url/toml/xml/ini) |
| 10 | جزئيًا (2) | camera/location/haptics في (2)؛ Android، regex/dns/kv/sort بقايا |
| 11 | جزئيًا (2) | secure_storage/files_share في (2)؛ runtime/regex/DNS بقايا، Android محوّلات |
| 12 | جزئيًا (2) | maps/contacts_calendar في (2)؛ شبكات/regex/DNS/استضافة ذاتية/Android بقايا |
| 13 | جزئيًا (2) | video/sensors في (2)؛ شبكات/QUIC/استضافة ذاتية/Android بقايا |

المحظور بفحص مخاطر التنفيذ بانتظار تأكيد صريح: log/test،
State/Animation، الفئات العامة وتوابعها، YAML/Markdown/
Template، التوثيق والأمثلة.
