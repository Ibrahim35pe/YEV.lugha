# YEV — إغلاق المرحلة 11 (2026-12-26، ليلًا)

المرحلة 11 في جدول `docs/CLOSURE_PASS.md`: ‏secure_storage/
files_share في (2) أصلًا، والباقي runtime/regex/DNS ومحوّلات
Android. الموجتان 12/13 أغلقتا كثيرًا من بقايا الموجة 11
(سكربتات regex وgrapheme، ‏Ed448/TSIG/DoQ/mDNS/IXFR/UPDATE،
IPv6 والمهلات وHappy Eyeballs في runtime، طبقتا قرار
المحوّلات والجلسات). هذه الدفعة تُكمل ما بقي قابلًا للإغلاق
هنا، إضافات فقط، بلا دفع، وإثبات الهاتف آخرًا.

الدليل: `scripts/check_closure_stage11.py` **139/139** (مراجع مستقلة:
Python `re` على البايتات، SipHash-2-4 وRFC 9018 مكتوبان في
الفحص، حزمة `idna` لـUTS #46، ثوابت Android/iOS، ترجمة Java
ضد android.jar وتشغيل منطقها على المضيف) + مثال المطور
الخارجي `examples/stage11_closure.yev`.

## التعداد ضد الوثيقتين والبقايا المسماة

| البند (المصدر) | الحالة بعد الدفعة |
|---|---|
| regex: وضع بايت حقيقي `(?-u)` (بقية موجة 11/12) | منجز: `std/regex_bytes.yev` — NFA/Pike VM على البايتات 0..255، فئات وPOSIX و`\d\w\s\b` ASCII، أعلام `(?i)(?m)(?s)(?x)` ونطاقاتها، كسول/جشع و`{m,n}` بالاستنساخ (مجموعات الالتقاط تبقى واحدة)، مجموعات مسماة، بحث/استبدال `$1`/تقسيم/هروب. backreference/lookaround/possessive مرفوضة بالاسم (تكافؤ RE2/Rust) |
| regex: طي حالة كامل/محلي، تطبيع | جزئيًا عبر `std/net_idna.yev` (طي كامل ß→ss)؛ داخل regex نفسه ما زال الطي بسيطًا — باقٍ مسمى (3) |
| regex: `\b{start}` وخصائص ثنائية أخرى وPOSIX submatch وأداء O(text²) | باقٍ مسمى (3)، لم يُلمس |
| DNS: EDE generation (بقية موجة 12) | منجز: `std/dns_policy.yev` — ترميز/فك EDE وسجل الأكواد 0..31 |
| DNS: ECS policy | منجز: سقف خصوصية /24 و/56، فحص scope مقابل source |
| DNS: cookie secret management | منجز: كوكي خادم RFC 9018 بـSipHash-2-4 (أطراف 32-بت لأن Int مفحوص الفيض)، تدوير سرّين، نافذة زمن، مقارنة ثابتة الزمن |
| DNS: response rate limiting | منجز: token bucket لكل (بادئة عميل، صنف رد) مع slip حتمي |
| DNS: تكرار ذاتي + QNAME minimisation | منجز كطبقة قرار: مخطط خطوة RFC 9156 + مصنّف رد تكراري (answer/delegation/cname/dname/nxdomain/nodata/lame) + قاعدة fallback؛ حلقة الشبكة نفسها عند المستدعي |
| DNS: DNAME synthesis | منجز: إعادة كتابة الأحفاد فقط، القمة والمشابهات لا تُكتب |
| DNS: خوارزميات DNSSEC ‏1/3/6/12 و252–254، DS digest 3، TSIG running-digest، TKEY، DoH-over-h2 | باقٍ مسمى (3) — خوارزميات مهجورة/ناقلة، لم تُدّعَ |
| runtime: UTS #46 كامل + IDNA على AArch64 (بقية موجة 13) | منجز في std: `std/net_idna.yev` — punycode RFC 3492 في YEV نفسها (كل هدف)، map بطي حالة كامل + NFC + نقاط ideographic/fullwidth، transitional وغيره (ß/ς انحراف)، تحقق LDH/طول/شرطات/joiner/bidi RFC 5893، A-label لا يمر إلا بـround-trip. الحد المعلن: ليس نسخة حرفية من IdnaMappingTable؛ فئات disallowed خارج المفحوصة مسماة في ترويسة الوحدة |
| runtime: DNSSEC في محلل runtime، NSS، فرز getaddrinfo، socket غير مربوط لـV6ONLY، مرسلو batch recv، تجميع أخطاء Happy Eyeballs، تكافؤ self-host للـbuiltins | باقٍ مسمى (3) — يحتاج لمس checker/runtime/self-host، خارج نطاق هذه الدفعة الآمن |
| secure_storage/files_share: محوّلات Keystore/SAF/ShareSheet (بقية موجة 11) | منجز كعقد محوّل: `std/secure_files_adapter.yev` — خطة مفتاح Keystore (auth لكل استخدام للأسرار، إبطال بتسجيل بصمة جديد، StrongBox مع fallback صريح)، استرداد إبطال بلا plaintext أبدًا، خريطة Keychain iOS ورفض sync للأسرار، منح SAF الدائمة (أقنعة flags، حد 128 وطرد LRU)، خطة FileProvider (authority، مسار بلا traversal، URI مئوي الترميز، grant قراءة فقط إلا editable صريح، ClipData عند تعدد المرفقات) |
| Android: مشاركة ثنائية FileProvider + منح دائمة | منجز كودًا: `YevShareProvider.java` (قراءة فقط، canonical داخل جذر المشاركة، MIME، query اسم/حجم) + provider في المانيفست exported=false مع grantUriPermissions. إثبات جهاز (2) |
| Android: slider/progress range info في a11y | منجز: حقول range اختيارية في صيغة الشجرة (توافق خلفي)، المنتج في التطبيق، `setRangeInfo` في YevActivity، ومدى منحرف لا يُعلن. إثبات TalkBack جهاز (2) |
| Android: جلسات عتاد حقيقية (كاميرا/موقع/صوت/فيديو/بصمة/بلوتوث/NFC)، IME، hot-reload transport، GLES/Vulkan، exact-alarm، AAB splits، SBOM، MOB §14 | باقٍ مسمى (3) في تعداد الموجتين 12/13، لم يُدّعَ |
| iOS كله، Play/FCM، App Links موثقة، إثبات جهاز/محاكي | محظور خارجيًا (2) — macOS/Xcode وحسابات وجهاز، مرحلة الهاتف الأخيرة |

## التصنيف

- `std/regex_bytes.yev`، `std/dns_policy.yev`،
  `std/net_idna.yev`، `std/secure_files_adapter.yev`:
  **(3)** ببقايا مسماة أعلاه (لا مكوّن يُدّعى مكتملًا بمعنى
  الوثيقتين الكامل).
- secure_storage/files_share كمحركين: يبقيان **(2)** —
  طبقة القرار + عقد المحوّل + كود المزوّد هنا، وإثبات
  الجهاز آخرًا.
- Android: **(3)** ببقايا الجلسات المسماة؛ المشاركة
  الثنائية وrange info كودًا هنا وإثباتهما **(2)**.
- فصول مكتملة: **0 من 31** (العداد لا يتغير). وحدات
  `std/`: ‏99 ← **103**.

## عيوب حقيقية وُجدت وأُصلحت أثناء العمل

- مشفّر punycode الأول كان يسند bias المعدّلة إلى delta
  فأنتج `xn--bcher-95e` بدل `xn--bcher-kva` — كشفه مرجع
  `idna` وأُصلح. وSipHash الأول وضع بايت الطول في موضع
  خاطئ للمدخلات >8 بايتات — كشفه المرجع المستقل وأُصلح.
  وquantifier مكرر (`a**`) واسم مجموعة فارغ كانا مقبولين
  في regex البايتات — صارا مرفوضين بالاسم.
- لا عيوب في كود قائم لُمست: الدفعة إضافات فقط (وحدات
  جديدة + مزوّد Java + حقول range اختيارية + provider في
  المانيفست)، فلا سطح قائم تغيّر معناه.
