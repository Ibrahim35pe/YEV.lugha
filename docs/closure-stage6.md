# إغلاق المرحلة 6 — TLS/mTLS/PSK، supervision، navigation/observability، SQLite WAL

دفعة واحدة بأمر إبراهيم: إغلاق تلقائي ليلي، الدقة أولًا،
إثبات الهاتف آخرًا، حفظ محلي دون رفع. العمل في فرع
`closure5-stage6` من `d35cdf2`، إضافات فقط. التحقق
المستقل: `scripts/check_closure_stage6.py` — **104/104
فحصًا ناجحًا** (OpenSSL وPython `ssl`/`hashlib` مرجعًا
لـTLS والتشفير، Python `sqlite3` في الاتجاهين لـSQLite،
نماذج Python مستقلة لطبقات القرار) + مثال مطوّر خارجي
`examples/stage6_closure.yev` شُغّل فعليًا وقُرئت قاعدة
بياناته بـPython `sqlite3`.

ملحوظة تعداد: أغلب حدود المرحلة 6 كانت أُقفلت في موجات
لاحقة (المرحلة 2: سلاسل SHA-384/512 وALPN متعدد وSNI
وتدوير مفاتيح التذاكر وbackoff jitter وterminate/restart
وtemplate children؛ محركات-1: navigation/observability
في طبقة القرار؛ إغلاق التخزين 20.11). هذه الدفعة
استهدفت البقايا الحقيقية المسماة في `docs/TLS.md`
(قائمة ما بعد المرحلة 2)، `docs/SUPERVISION.md`،
`docs/WAVE6_ENGINES.md`، `docs/WAVE6_SQLITE.md`، وقارنتها
بمواصفة YEV مسودة 0.2 (§18 المحركات، §19.2 التنقل،
§20.7 الشبكة، §20.9 الأمان/التشفير، §20.10 التزامن،
§20.11 التخزين، §20.15 السجل/الاختبار، الفصل 13
actors) وامتدادات الهاتف 0.1 (§5.3 التنقل، §7.1 قاعدة
البيانات المحلية، §7.3 الشبكة).

## TLS 1.2/1.3 وmTLS وPSK — §20.7، §20.9، امتدادات §7.3

- مجموعات ECDHE: `secp384r1` (24) و`X448` (30) إضافة
  إلى x25519/secp256r1، اختيار بتفضيل الخادم،
  HelloRetryRequest عند غياب share للمجموعة المختارة،
  إعداد `groups` في العميل والخادم (الافتراضي
  `[29, 24, 30, 23]`). مثبت ضد Python `ssl` بمجموعات
  مفروضة في 1.3 و1.2. X448 مطابق لمرجع RFC 7748
  مستقل (بما فيه عدم حجب البت الأعلى لإحداثي u)،
  والسر المشترك الصفري مرفوض.
- شهادات P-384: تحليل SPKI، تحقق سلسلة وتوقيع
  ECDSA-P384 (RFC 6979، low-s)، مخطط
  `ecdsa_secp384r1_sha384`، mTLS بشهادة عميل P-384،
  مفاتيح EC خاصة SEC1/PKCS#8 بطول 48 بايت.
- قيود الأسماء (name constraints): تحليل وإنفاذ
  permitted/excluded لـDNS والبريد وURI وIP (v4/v6)،
  إعفاء الوسيط self-issued عدا الورقة (RFC 5280
  6.1.4)، رفض أشكال GeneralName غير المدعومة بدل
  تجاهل قيد حرج بصمت.
- إلغاء CRL: تحليل CRL DER/PEM، تحقق توقيع وصلاحية
  (CRL بمُصدِر مطابق وتوقيع فاسد خطأ لا يُتجاهل)،
  `crl_pem`/`require_crl` في العميل والخادم (شهادات
  العميل أيضًا)، فشل مغلق عند غياب CRL المطلوب.
- OCSP stapling: العميل يطلب `status_request`
  افتراضيًا، الخادم يرسل staple مُعدًّا
  (`ocsp_staple_hex`) في 1.3 (امتداد إدخال الشهادة) و1.2
  (CertificateStatus)، التحقق من الموقّع (المُصدِر نفسه
  أو responder مفوّض بـEKU توقيع OCSP) وCertID
  (SHA-1/256/384/512) والصلاحية، وmust-staple
  (TLS Feature) يُفرض. مثبت بـ`openssl ocsp`: صالح
  يُقبل، ملغي يُرفض، must-staple دون staple يُرفض.
- AIA: تحليل caIssuers/OCSP وCRL Distribution Points
  وSAN بريد/URI/IPv6؛ جلب caIssuers اختياري
  (`fetch_aia`، HTTP عادي فقط كما تنشره جهات التصديق،
  https مرفوض حتى لا يعود التحقق دائريًا، سقف 1MiB).
- بحث مسار: DFS من الورقة عبر pool الوسطاء (ترتيب
  مختلف وشهادات زائدة وcross-signed roots)، والتحقق
  المرتب يفحص كل رابط والصلاحية والاستخدام وقيود
  الأسماء كما كان.
- استئناف session-ID في TLS 1.2: `TlsServer` يحتفظ
  بـcache محدود FIFO (`session_cache_capacity`)، العميل
  يصدّر/يستورد الجلسة بصيغة v2 (v1 ما زالت تُقرأ)،
  قواعد EMS/ALPN/هوية العميل مطبقة. مثبت: مصافحة
  كاملة ثم استئناف فعلي ضد خادم YEV.
- مفاتيح خاصة مشفرة: PKCS#8 مشفر PBES2 +
  PBKDF2-HMAC-SHA-256/384/512 + AES-128/192/256-CBC
  (افتراضيات OpenSSL)، `key_passphrase` في العميل
  والخادم؛ scrypt/DES/PKCS#12 PBE مرفوضة بالاسم.
  أضيفت بدائيات AES inverse/CBC-decrypt وPBKDF2
  وP-384/X448 في `std/crypto.yev`، ومُصلح تجاوز limb
  في `crypto_bn_mul` كان يفسد منتجات كبيرة بصمت.
- اتصال IPv6: مثبت ضد خادم Python `ssl` على `::1`
  (وSNI يُحجب للعناوين الحرفية v6 كما في v4).
- التحقق إلزامي كما كان: لا skip-verify في أي مكان؛
  أُعيد فحص رفض CA خاطئة واسم مضيف خاطئ.

**التصنيف: (2) مكتمل عدا إثبات جهاز/خارجي** لما أُغلق
هنا، مع بقايا (3) مسماة: تدقيق constant-time للبدائيات
(غير قابل للإغلاق هنا بصدق)، 0-RTT لا يُرسل عمدًا،
جلب AIA عبر https، وOCSP responder حي/طلبات OCSP
صادرة (الـstapling فقط)، وشهادات P-521/Ed448.

## Supervision — الفصل 13، §20.10

- أبناء significant + `auto_shutdown`
  (any/all significant، دلالات OTP، نتيجة
  `SUP_AUTO_SHUTDOWN`)؛ significant مع permanent
  مرفوض عند البدء والإضافة.
- `supervisor_count_children` (specs/active/waiting).
- إحصاءات GenActor: sent/handled/dead_letters/queued،
  و`gen_actor_try_tell` غير الحاجب (رسالة ميتة عند
  الامتلاء/الإغلاق بدل backpressure صامت).
- مهلة TaskScope: `scope_join_timeout`/
  `scope_run_timeout` تلغي تعاونيًا عند انتهاء المهلة
  وتسجل `timed_out`.

**التصنيف: (2)**، مع حدود لغة مسماة لا تُدّعى: panic
يُنهي العملية كلها ولا يمكن الإشراف عليه، والإيقاف
تعاوني فقط (لا brutal_kill لأن الخيوط لا تُقتل في YEV).

## Navigation — §19.2، امتدادات §5.3

- مسارات متداخلة/layout: `nav_add_nested_route`
  (ابن نسبي تحت أب، وindex route بطفل فارغ) وسلسلة
  أسلاف بالأسماء المنقطة.
- بدائل قيود المعاملات: `(en|ar)` و`([0-9]+|[a-z]+)`
  في التحقق والمطابقة.
- snapshot/restore لمكدسات التبويبات (نجاة موت
  العملية لهيكل التبويبات، تحقق بنيوي وأسماء مطابقة).
- مخزن استعادة scroll بسعة وإخلاء، آلة حالة route
  data loader (أجيال تمنع الكتابة القديمة،
  stale-while-revalidate)، قرار async guard بأجيال،
  وقرار transition مع reduced-motion.

**التصنيف: (2) طبقة قرار/حالة**؛ العرض الفعلي
والإيماءات وI/O الحقيقي للـloaders عمل محركات
المنصة/الجهاز، وإثبات الهاتف آخرًا بأمر إبراهيم.

## Observability — §18، §20.15، امتدادات §11

- مقاييس Float (counter/gauge، رفض NaN/inf وسالب
  للعداد) مع exemplars وتصدير OpenMetrics.
- تجزئة native histogram أسّية (schema 0..8).
- سمات span مكتوبة الأنواع (string/int/bool/double)
  بتصدير OTLP-JSON (intValue كنص، تنقيح الأسرار).
- ترميز OTLP protobuf (wire format) لمقياس gauge.
- أخذ عينات سجل حتمي (الأخطاء لا تُعايَن أبدًا)، قرار
  تدوير ملفات السجل، وتنبيه burn-rate متعدد النوافذ
  (النافذتان السريعة والبطيئة معًا).

**التصنيف: (2) طبقة ترميز/قرار**؛ نقل collector
(HTTP/gRPC) وسنوات الاحتفاظ الفعلية عمل المستدعي/
المنصة.

## SQLite WAL — §20.11، امتدادات §7.1

- أوضاع checkpoint: `sqlitew_wal_checkpoint_mode`
  بـPASSIVE/FULL/RESTART/TRUNCATE ونتيجة
  busy/log_frames/checkpointed على نمط
  `PRAGMA wal_checkpoint`؛ PASSIVE/FULL ينسخان ويتركان
  WAL، RESTART يعيد ترويسة جديدة، TRUNCATE يفرّغ.
  وجود `-shm` حي يجعل PASSIVE يبلغ busy=1 والأوضاع
  الأخرى تفشل بالاسم.
- أعمدة generated: VIRTUAL (لا تُخزن، تُحسب عند
  القراءة) وSTORED (تُحسب وتُخزن)، إنشاء عبر
  `sqlitew_column_generated`، حساب عند
  insert/update، رفض الكتابة المباشرة فيها، وتعديل
  قواعد كتبها Python `sqlite3` في الاتجاهين.
- جداول STRICT: إنشاء عبر `sqlitew_create_table_strict`،
  فرض الأنواع عند كل كتابة بدلالات SQLite (التحويلات
  غير الفاقدة مقبولة)، وتعديل جداول STRICT موجودة.

**التصنيف: (2)** لما أُغلق، مع بقايا (3) مسماة من
`docs/WAVE6_SQLITE.md` لم تُلمس في هذه الدفعة: صيانة
wal-index في `-shm` لاتصال SQLite حي متزامن (لا واجهة
أقفال POSIX byte-range في runtime؛ الكشف والرفض
بالاسم قائمان)، INSTEAD OF triggers،
INSERT…SELECT/REPLACE في أجسام triggers، subqueries/
aggregates في التعابير، WITHOUT ROWID/virtual tables،
فهارس expression/partial، والصورة الكاملة في الذاكرة.

## ما لم يُدّعَ

- فصول المواصفة ما زالت 0/31 مكتملة بمعنى الوثيقتين
  الكامل؛ هذه الدفعة أغلقت بقايا مسماة في خمسة مسارات.
- إثبات الهاتف/الجهاز آخرًا ولم يُنفذ هنا؛ iOS يحتاج
  macOS/Xcode؛ لا registry عام مستضاف.
- لم يُرفع شيء؛ الحفظ محلي في الفرع فقط.
