# إغلاق المرحلة 2 — TLS/تشفير، JPEG، LSP/Studio، generators/actors

دفعة واحدة بأمر إبراهيم: إغلاق مرحلة مرحلة تلقائيًا، الدقة
أولًا، إثبات الهاتف آخرًا، دون سؤال مجددًا. العمل في فرع
`closure4-stage2` من `e1654d1`، إضافات فقط، دون رفع.
التحقق المستقل: `scripts/check_closure_stage2.py` —
**82/82 فحصًا ناجحًا** (OpenSSL وPython ssl مرجعًا لـTLS،
Pillow لاتجاه EXIF، مشفّر JPEG lossless مكتوب من المواصفة
في Python، ffmpeg ljpeg، حساب Python للمولدات، JSON-RPC
حقيقي لـLSP، HTTP حقيقي لـStudio) + مثال مطوّر خارجي
`examples/stage2_closure.yev`.

ملحوظة تعداد: أغلب حدود موجة التعميق 2 كانت أُقفلت فعلًا
في موجات لاحقة (خادم TLS و1.2 وAES-GCM وmTLS/PSK/استئناف،
JPEG تقدمي/حسابي/12-بت، LSP signature help/inlay، actors
عامة وإشراف، منسّق يتعامل مع meta). هذه الدفعة استهدفت
البقايا الحالية المسماة في `docs/TLS.md` و
`docs/JPEG_DECODE.md` و`docs/deepen8-studio.md` و
`docs/closure-langtools.md` و`docs/SUPERVISION.md`.

## المتطلبات من الوثيقتين وما نُفّذ

### TLS/تشفير — مواصفة §20.7 (yev.net) و§20.9 (yev.security/crypto)، وامتدادات الهاتف (TLS افتراضيًا، التحقق من الشهادة لا يُعطَّل بأمان)

- TLS مفعّل افتراضيًا والتحقق إلزامي: لا يوجد أي خيار
  skip-verify في أي مكان؛ أُعيد فحص رفض CA خاطئة واسم
  مضيف خاطئ على السلاسل الجديدة في فحص حقيقي.
- سلاسل SHA-384/SHA-512: RSA PKCS#1 وRSA-PSS (مع MGF1
  بنفس الهاش) وECDSA P-256 بهاش 256/384/512 في X.509
  (`std/x509.yev`، `std/crypto.yev`: `crypto_hash_bytes`،
  `rsa_pkcs1_verify_hash`، `rsa_pss_verify_hash`، توقيع CRT
  بهاش عام، `ecdsa_p256_verify_hash`/`ecdsa_p256_sign_hash`
  مع قصّ الهاش لأيسر 256 بت). مخططات توقيع TLS المعروضة
  والمُتحقق منها: PSS وPKCS#1 بهاش 256/384/512 وECDSA
  P-256 بهاش 256/384/512 في `signature_algorithms` و
  `signature_algorithms_cert` وCertificateRequest.
  مثبت ضد Python ssl: CA بهاش SHA-384 + ورقة SHA-512،
  سلسلة ECDSA SHA-384، ورقة موقعة RSA-PSS SHA-384،
  وTLS 1.2 بسلسلة SHA-512.
- ALPN متعدد الأسماء: `alpn_list` في إعدادات العميل
  والخادم (يحل محل `alpn` المفرد عند عدم فراغه؛ المفرد
  ما زال يعمل)، اختيار الخادم بتفضيل الخادم، رفض اختيار
  لم يعرضه العميل، تنبيه 120 عند عدم التطابق.
- اختيار شهادة SNI: `sni_certs` (اسم دقيق يغلب wildcard
  أحادي المقطع `*.example.com`)، و`require_sni_match`
  يرفض SNI غير مطابق/غائب بتنبيه 112. مثبت بشهادتين
  ضد عميل Python ssl (دقيق + wildcard + رفض).
- تدوير مفاتيح التذاكر: تذاكر جديدة تُختم دائمًا بـ
  `ticket_key` الحالي؛ `ticket_keys_old` تفتح تذاكر
  المفاتيح السابقة (1.3 و1.2). مثبت: إصدار بمفتاح قديم،
  استئناف بعد التدوير، وعدم استئناف (مصافحة كاملة) بعد
  تقاعد المفتاح القديم.
- تحقق إعدادات الخادم يشمل المفاتيح القديمة (≥16 حرفًا)،
  و`require_sni_match` دون شهادات SNI، وبيانات اعتماد
  كل مدخل SNI، وأطوال أسماء ALPN.

**التصنيف: (3) بقايا مسماة قابلة للإغلاق هنا** — مجموعات
P-384/X448، OCSP stapling، name constraints، إلغاء
CRL/OCSP، AIA، بحث مسار cross-signed، استئناف
session-ID، مفاتيح خاصة مشفرة، اتصال IPv6 (tcp_connect
localhost/IPv4 حرفي فقط)، تدقيق constant-time. 0-RTT لا
يُرسل أبدًا عمدًا. إثبات الجهاز/الهاتف مؤجل آخرًا (2)
لما اكتمل منطقُه.

### JPEG/وسائط — مواصفة §20.14 (yev.media ImageDecoder/Encoder)، وامتدادات الهاتف §9.2 (معالجة صور ومستندات)

- `media_jpeg_metadata`: إصدار JFIF وكثافته، وجود EXIF
  واتجاهه (TIFF IFD0 وسم 0x0112 بكلا ترتيبي البايتات؛
  EXIF تالف يبقي الاتجاه 1)، ملف ICC مُعاد تجميعه من
  قطع APP2 بترتيب القطع (تكرار/نقص/ترقيم غير متسق =
  خطأ مسمى)، تعليق COM، تحويل Adobe APP14.
- `media_jpeg_apply_orientation` للاتجاهات الثمانية
  (5–8 تبدّل الأبعاد) و`media_jpeg_decode_oriented`.
  مثبت ضد Pillow `ImageOps.exif_transpose` للاتجاهات
  1–8 (أقصى فرق قناة 2 من فك DCT).
- فك lossless SOF3: متنبئات 0–7، point transform،
  علامات restart (محاذاة بايت، تدوير RSTn، إعادة ضبط
  المتنبئ)، دقة 2..16، 1–4 مكونات، مسح متداخل وأحادي
  المكون، تنبؤ على مستوى مبطّن ثم قص، تحويل
  gray/RGB/YCbCr/Adobe CMYK/YCCK. جداول DHT من فئة AC
  تُقرأ وتُتجاهل (ffmpeg ljpeg يصدرها في نفس المقطع).
  مثبت بمشفّر Python من المواصفة: كل متنبئ × دقة
  8/12/16 بمستويات خام مطابقة تمامًا، وpoint transform
  + restart، وffmpeg ljpeg. عيب حقيقي أُصلح: كل عينة في
  صف إعادة الضبط كانت تتنبأ بالقيمة الابتدائية بدل
  اليسرى — كشفه فحص restart.
- ارتفاع معرّف بـDNL: إطار بارتفاع 0 يُفك بعد تحديد
  مقطع DNL في مجرى الإنتروبيا (قواعد الحشو تجعل FFDC
  علامة حقيقية) وترقيع الارتفاع.
- `MediaJpegImage` يحمل المستويات الخام كاملة الدقة
  (عينات 12/16-بت كما هي) بجانب لوحة 8-بت. ملحوظة:
  تحويل اللوحة BT.601 قياسي JFIF؛ مستويات ffmpeg
  ljpeg محدودة المدى، فالمستويات الخام هي إثبات الدقة.

**التصنيف: (3)** — SOF11 (lossless حسابي) مرفوض بخطأ
مسمى، إطارات hierarchical/differential، مشفّر
حسابي/12-بت/lossless، تطبيق ملف ICC اللوني (استخراج
فقط الآن)، مسح تسلسلي متداخل جزئي. إثبات الهاتف آخرًا.

### LSP — مواصفة §22 (Studio/أدوات: go-to-definition/references، تنسيق وتشخيصات §22.3)

- مراجع وإعادة تسمية عبر الملفات للإعلانات العليا:
  الملف المعلِن + ملفات مفتوحة/مساحة عمل تستورده مباشرة
  (المخازن المفتوحة تغلب القرص، مسح محدود 500) ولا تعلن
  اسمًا علويًا مظلِّلًا. مثبت: مستورِد يُحرَّر، غير
  مستورِد ومظلِّل لا يُمسان. documentHighlight يبقى
  أحادي الملف؛ locals/members كما هي.
- تنسيق نطاق (`documentRangeFormattingProvider`): ينسّق
  المستند كاملًا (tabSize/insertSpaces محترمة) ويعيد فقط
  المقاطع المتقاطعة مع الأسطر المطلوبة (diff أسطر LCS،
  سقف 4000 سطر ثم تعديل نطاق كامل)؛ غير قابل للتحليل
  يرجع -32602. مثبت: أسطر مختارة فقط تتغير.
- نطاقات اختيار (`selectionRangeProvider`): كلمة ← سطر
  ← كتلة أقواس محيطة ← مستند، سلسلة أب متداخلة، مواضع
  UTF-16.

**التصنيف: (3)** — call/type hierarchy، تنسيق on-type،
code lens، مصحح DAP، استنتاج نوع المستقبِل beyond
التعليقات النوعية.

### Studio — مواصفة §22 (عارض حزم/تبعيات/تراخيص، مصمم UI بصري ومعاينة حية)

- `POST /api/packages` بنصي manifest/lock يعيد جدول
  تبعيات (name/version/source/license/checksum/direct)
  بدمج `[dependencies]` مع كتل `[[package]]`؛ لا جلب
  شبكي، عرض فوق ملفات يقدمها المستخدم.
- `POST /api/preview` يستخرج استدعاءات `ui_add_*`
  (panel/label/button/checkbox/slider/progress/textfield)
  بهندسة/نص حرفيين إلى قائمة عناصر ترسمها الواجهة
  صناديق؛ الوسائط غير الحرفية تُبلَّغ dynamic (null) لا
  تُخمَّن. زرّا «معاينة واجهة» و«حزم» في الواجهة العربية
  RTL. كلا المسارين خلف نفس حارس CSRF/الأصل/الرمز —
  مثبت أن أصلًا غريبًا يُرفض 401/403.

**التصنيف: (3)** — تحرير مصمم بصري بالسحب (المعاينة
استخراج حرفي ساكن)، واجهة مصحح، رسوم أداء/ذاكرة، إدارة
توقيع/بناء Android/iOS، تحرير مشروع متعدد الملفات.

### Generators — مواصفة §8.2 (Generator Functions داخل Iterator/Stream) و§10.2 (تسلسلات كسولة)

وحدة جديدة `std/generator.yev` (الوحدة 99): مركّبات كسولة
كلها `lazy generator fn` فيبقى التركيب سحبًا، والإغلاق/
الكسر يفك السلسلة ويشغّل defer المنتج: `gen_range`،
`gen_from_list`، `gen_repeat`، `gen_iterate`، `gen_cycle`،
`gen_map`، `gen_filter`، `gen_filter_map`، `gen_flat_map`،
`gen_scan`، `gen_enumerate`/`gen_zip` (زوج `GenPair`)،
`gen_chain`، `gen_chunk`، `gen_take`، `gen_drop`،
`gen_take_while`، `gen_drop_while`، `gen_step_by`،
ومنتهيات `gen_fold/count/any/all/find` (قصيرة الدائرة
على مصادر لا نهائية)، وجسر `gen_to_stream` بقناة وضغط
خلفي وإلغاء يغلق المولد. مثبت ضد حساب Python بما فيه
مصدر لا نهائي + take وتنظيف الإغلاق.

**التصنيف: (3) بقايا صغيرة** — مولدات مدعومة بخيوط لا
coroutine، لا async generator.

### Actors/إشراف — مواصفة §13 (async/actors/channels/Stream)

إضافات `std/supervision.yev`: اهتزاز backoff
(`backoff_jitter_ms`، سحب منتظم [0, jitter] من CSPRNG
نظام التشغيل، يشمل مسار السقف، رفض السالب)،
`supervisor_terminate_child` (إيقاف مع بقاء المواصفة،
بلا إعادة تشغيل، idempotent) و`supervisor_restart_child`
(بدء موقوف أو إنهاء+بدء عامل؛ يُحسب في المجاميع لا في
شدة إعادة التشغيل)، وأطفال قالب simple_one_for_one
(`child_template` + `supervisor_start_template_child`
بمعرفات مولّدة `<prefix>-<n>` فريدة). مثبت في فحص
المرحلة: إنهاء/إعادة بالمعرف، قالبان بمعرفين فريدين،
سلوك الإشراف القائم دون تغيير.

**التصنيف: (3)** — إلغاء تعاوني فقط، panic ينهي العملية،
لا brutal_kill.

## العدادات

- فصول مكتملة بالكامل: **0 من 31** بعد (لا ادعاء جديد).
- وحدات `std/`: **98 ← 99** (+`generator.yev`).
- المرحلة 2: **جارية — لم تُقفل**؛ كل مكوّناتها (3)
  ببقايا مسماة أعلاه، وإثبات الجهاز/الهاتف آخرًا.
- لا جزء حُظر بفحص مخاطر التنفيذ في هذه الدفعة.
