# YEV — لغة برمجة مستقلة

YEV لغة برمجة عامة الغرض، مستقلة بذاتها: نمتلك قواعدها ومترجمها ونواتها
ونظام أنواعها ومكتباتها ومحركات تطبيقاتها ومدير حزمها وأدوات تطويرها،
ونسعى لامتلاك Backend خاص لإنتاج كود الآلة. ليست واجهة فوق لغة أخرى،
ولا يُفرض على المطور كتابة أي لغة أخرى داخل مشروع YEV.

المترجم الأول (Stage 0) يُكتب بلغة مضيفة أثناء التأسيس فقط، ثم يُبنى
مترجم YEV بلغة YEV نفسها (Bootstrap / Self-hosting). هذا لا يعني أن
اللغة تعتمد على لغة المضيف.

## الحالة

- **الحالة (2026-12-25)**: M0–M4 مكتملة، وM5–M9 بأسس عاملة ومختبَرة،
  ثم تعمق واسع موثق في `docs/DEEP.md` (impl/class/trait/generics/
  closures/tuples/`?`/f-strings/spawn-join، مكتبة std موسعة بـYEV
  تشمل HTTP خادمًا، محسن YIR، سجل حزم محلي، LSP hover/completion،
  وparser/compiler فرعي بـYEV نفسها). التحقق: `scripts/check_deep.py`.
  - M1: Lexer/Parser/AST ومحلل أسماء/أنواع/ملكية بالتشخيصات المجمّدة.
  - M2: YIR 0.1 ومدققه وتوليد كود x86-64.
  - M3: وقت تشغيل syscall-only ومجمّع ورابط ELF خاصان بـYEV (بلا libc).
  - M4: ABI 0 مجمّدة، جدول رموز ELF، خريطة تصحيح `--debug-map`.
  - M5 🔄: Lexer وParser ومترجم فرعي Int مكتوبة بـYEV نفسها (Stage 1؛ الاستضافة الذاتية الكاملة لم تكتمل).
  - M6 🔄: Backend AArch64 وجسر Android NativeActivity وحزمة APK موقّعة (التشغيل على جهاز لم يُتحقق؛ iOS يحتاج macOS/Xcode).
  - M7 🔄: وحدات `import` و`import "pkg:name"`، `yev.toml`/`yev.lock`، أوامر `new/build/test/fmt/lint/doc/publish/add` وسجل حزم محلي (لا سجل عام بعد).
  - M8 🔄: مكتبة `std/` مكتوبة بـYEV (math/text/kv/json/sort/collections/encoding/csv/hash/http) وTCP عميلًا وخادمًا.
  - M9 🔄: خادم LSP بتشخيصات وhover/definition/completion (`yevc lsp`) أساسًا لـYEV Studio.
- الوثيقة التأسيسية: `docs/YEV_Specification_Draft_0_2_AR.pdf` (مسودة 0.2، 66 صفحة).
- إضافات الهاتف (وثيقة YEVMOBEXT-001): `std/mobile.yev` و`std/mobile_ui.yev`
  مكتوبتان بـYEV، وأوامر `yevc mobile init|check|privacy|release|android|ios`،
  وتطبيق مرجعي `examples/mobile_reference.yev`. الحالة والحدود بصراحة في
  `docs/MOBILE_EXTENSIONS.md`، والتحقق `python3 scripts/check_mobile.py`.
- محركات الجهاز والحزم: 55 وحدة `std/` مكتوبة بـYEV نفسها، منها
  camera/photo/video/location/maps/sensors/bluetooth_nfc/biometric/
  contacts_calendar/files_share/haptics/secure_storage/ai/
  media_session/contracts/validation/testkit. الحالة في
  `docs/ENGINES_WAVE.md`، والتحقق `python3 scripts/check_engines.py`
  (1,295 فحصًا).
- موجة التعميق: ميزات لغوية (labels/pipeline/عقود/generators/خصائص/
  octal) وتعميق كل وحدات `std/` الـ55 (+425 دالة) ورسم عربي متصل
  وPNG حقيقي. الحالة في `docs/DEEPEN_WAVE.md`، والتحقق
  `python3 scripts/check_deepen.py`.
- موجة التعميق التلقائية: مطابقة أنماط كاملة (مدى/@/بنية/if-let/
  while-let/let-else)، 9 وحدات `std/` جديدة (decimal/url/toml/xml/
  diff/glob/websocket/dns/zip) فصارت 64 وحدة، DEFLATE/PNG مضغوط
  وbidi UAX#9 وvirtualization، HTTP chunked وقارئ SQLite.
  الحالة في `docs/AUTO_WAVE.md`، والتحقق
  `python3 scripts/check_auto.py`.
- الموجة التلقائية الثانية: الاستضافة الذاتية تفهم الأنماط الجديدة
  بنقطة ثبات حرفية، محسن `--opt` بـinlining و`yevc disasm`،
  وحدات yaml/markdown/template/ini/mqtt/smtp فصارت 70 وحدة
  `std/`، ZIP بـDEFLATE وJPEG وpermessage-deflate. الحالة في
  `docs/AUTO2_WAVE.md`، والتحقق `python3 scripts/check_auto2.py`.
- موجة التعميق الثانية (أربعة مسارات): TLS 1.3 وتشفير بـYEV،
  مولّدات كسولة وactors وإلغاء تعاوني، مفكّك JPEG، وLSP أعمق
  مع إصلاح منسّق ملفات الميتا. الحالة والحدود بصراحة في
  `docs/DEEPEN2_WAVE.md`.
- موجة التعميق الثالثة (خمسة مسارات، اكتمال حقيقي لا عرض):
  خادم TLS 1.3 وAES-GCM وسجل فوق TLS (74 وحدة `std/`)، أنواع
  عددية وChar كاملة بمعاييرها، JPEG تقدّمي، عقود ومولّدات في
  المترجم الذاتي، وvision/audio/ml بمعايير اكتمال معلنة.
  التصنيف والحدود بصراحة في `docs/DEEPEN3_WAVE.md`.
- موجة التعميق الرابعة: كاتب SQLite بـYEV يتحقق منه Python
  `sqlite3`، MQTT 5.0 عميلًا وخادمًا، geo/game/server بمعايير
  اكتمال معلنة، وطرق معرفة من المستخدم في المترجم الذاتي
  (77 وحدة `std/`). التصنيف والحدود في `docs/DEEPEN4_WAVE.md`.
- وراثة الفئات: وراثة مفردة `class Dog extends Animal` مع
  `implements` للواجهات، `abstract`/`final`/`sealed`، رؤية
  `pub`/`protected`/`private`، إرسال ديناميكي و`super`، قيم
  افتراضية للحقول، تحويل صاعد بلا تقطيع وتحويل نازل مفحوص
  (`downcast`/`is_a`/`class_name`). التوثيق الكامل ومعايير
  الاكتمال في `docs/INHERITANCE.md`، والمثال
  `examples/inheritance.yev`، والتحقق
  `python3 scripts/check_inheritance.py` (60 فحصًا).
- موجة التعميق الخامسة: HTTP/2 عميلًا وخادمًا بـYEV ضد
  curl/nghttp2 (78 وحدة `std/`)، animation/accessibility/
  localization بمعايير اكتمال معلنة ومراجع CLDR/WCAG، ووراثة
  منفذة في الفاحص والمترجم المكتوبين بـYEV بنقطة ثبات حرفية.
  مسارا الفئات العامة وYAML/Markdown/Template محظوران بفحص
  مخاطر التنفيذ. التصنيف والحدود في `docs/DEEPEN5_WAVE.md`.
- موجة التعميق السادسة (79 وحدة `std/`): TLS 1.2 وشهادات
  عميل وPSK/استئناف جلسات بتحقق إلزامي ضد OpenSSL/Python،
  ممثلون عامّون `actor Store<T>` وأشجار إشراف في
  `std/supervision.yev` وتزامن مهيكل `TaskScope<T>`،
  محركات state/navigation/observability بمعايير اكتمال
  معلنة، SQLite WAL وإنفاذ CHECK/FK/triggers متوافقًا مع
  Python `sqlite3` في الاتجاهين، وclosures ودوال عامة في
  المترجم المكتوب بـYEV بنقطة ثبات حرفية. التصنيف والحدود
  بصراحة في `docs/DEEPEN6_WAVE.md`.
- موجة التعميق السابعة (80 وحدة `std/`): سجل حزم بنشر
  موثّق فوق TLS وملكية وتثبيت موقّع وyank وسجل تدقيق،
  فك JPEG حسابي و12-بت بمستوى libjpeg، محركات
  graphics3d/resource/plugin بمعايير اكتمال معلنة، عقود
  وقت تشغيل كاملة (ثوابت فئات وحلقات ووراثة عقود ومستويات
  فحص) ومحرك اختبار خصائص `std/proptest.yev` بتقليص حقيقي،
  وبنى وتعدادات عامة في المترجم المكتوب بـYEV بنقطة ثبات
  حرفية. التصنيف والحدود بصراحة في `docs/DEEPEN7_WAVE.md`.
- موجة التعميق الثامنة (80 وحدة `std/`): محركات
  device/cloud/mobile ومكتبات الأساس بمعايير مساواة
  المنافسين ومراجع مستقلة (تحويل عشري دقيق، Unicode،
  رفض تهريب HTTP)، async/await كاملة في المترجم المكتوب
  بـYEV بنقطة ثبات حرفية، مصحح بنقاط توقف سطر وشرطية
  وقيم محلية حقيقية وwatchpoints، وLSP/Studio بمعايير
  IDE معلنة (rename واعٍ بالنطاق، UTF-16 عربي، بناء
  واختبار حقيقيان، إصلاح CSRF). التصنيف والحدود بصراحة
  في `docs/DEEPEN8_WAVE.md`.
- موجة التعميق التاسعة (80 وحدة `std/`): محركات
  biometric/photo/media_session بمعايير معلنة (إغلاق
  ثغرة تغيّر تسجيل البصمة أثناء المطالبة)، actors كاملة
  في المترجم المكتوب بـYEV بنقطة ثبات حرفية، منسّق يطبع
  metaprogramming كما كُتبت بلا رفض، مدير حزم بمتطلبات
  semver وقفل موثّق يكشف العبث وworkspaces وvendor
  offline، وباقي مكتبات الأساس بمراجع Python مستقلة.
  التصنيف والحدود بصراحة في `docs/DEEPEN9_WAVE.md`.
- موجة التعميق العاشرة (80 وحدة `std/`): بمعيار الاكتمال
  الكامل ضد الوثيقتين لا معايير مختصرة — محركات
  camera/location/haptics ومكتبات regex/dns/kv/sort
  بتعداد متطلبات ومتطلبات متبقية مسماة،
  lazy/channels/select في المترجم المكتوب بـYEV بنقطة
  ثبات حرفية، وتطبيق Android حقيقي «مهامي» عربي RTL
  بـAPK وAAB موقّعين وقابلين لإعادة البناء (بلا إثبات
  جهاز بعد). التصنيف والحدود في `docs/DEEPEN10_WAVE.md`.
- موجة التعميق الحادية عشرة (80 وحدة `std/`): بدائيات
  runtime كاملة (UDP/مهلات/rename/fsync/قفل ملفات) مع
  kv ذرّي ضد الانهيار، regex بدلالات Unicode 15.1 كاملة،
  DNS بتحقق DNSSEC وDoT/DoH ومحلل UDP، مترجم ذاتي ينفذ
  derive/macros/انعكاس/imports وعائلة الأرقام بنقطة ثبات
  حرفية، محركا secure_storage/files_share بتعداد كامل
  وAHAP للاهتزاز، وAndroid بجسر TalkBack ومحوّلات حساسات
  وKeystore وSAF (بلا إثبات جهاز). التصنيف والحدود بصراحة
  في `docs/DEEPEN11_WAVE.md`.
- موجة التعميق الثانية عشرة (84 وحدة `std/`): شبكات
  IPv6 وحل أسماء وUDP/TCP كاملة السطح مع `std/net`،
  regex بكل Unicode Scripts وعناقيد grapheme وDNS بـ
  Ed448/TSIG/DoQ/mDNS، مترجم ذاتي يستورد حزمًا ويصدر
  AArch64 بنقطة ثبات حرفية، محركا maps وcontacts_calendar
  بتعداد كامل عند طبقة القرار، وAndroid بطبقات قرار
  محوّلات كاميرا/موقع/صوت/بصمة وhot reload وGPU (بلا
  إثبات جهاز). التصنيف والحدود بصراحة في
  `docs/DEEPEN12_WAVE.md`.
- موجة التعميق الثالثة عشرة (86 وحدة `std/`): محركا
  video وsensors بتعداد كامل عند طبقة القرار، شبكات
  بـHappy Eyeballs وdeadlines وIDNA وتكافؤ مترجم ذاتي،
  نقل QUIC وDoQ وmDNS بـYEV، مترجم ذاتي يجلب HTTPS
  ويتحقق Ed25519 ويفحص شمولية match بنقطة ثبات حرفية،
  وAndroid بطبقة جلسات عتاد موحدة (بلا إثبات جهاز).
  التصنيف والحدود بصراحة في `docs/DEEPEN13_WAVE.md`.
- مفكّك JPEG أساسي وتقدّمي (progressive) مكتوب بـYEV في
  `std/media.yev`: اختيار طيفي وتقريب متتابع كاملان،
  4:4:4/4:2:2/4:2:0، علامات إعادة تشغيل، رمادي وملون
  وCMYK، موثّق ضد Pillow وسكربتات مسح مخصصة (أسوأ خطأ
  للملفات الكاملة 3). الحالة ومعايير الاكتمال في
  `docs/JPEG_DECODE.md`، والتحقق
  `python3 scripts/check_jpeg_decode.py` و
  `python3 scripts/check_jpeg_progressive.py`.
- موجة TLS/التشفير: وحدات crypto/x509/tls مكتوبة بـYEV نفسها
  فصارت 73 وحدة `std/` — X25519 وChaCha20-Poly1305 وHKDF
  بمتجهات RFC، تحقق X.509 كامل، وعميل TLS 1.3
  (ChaCha20-Poly1305) بتحقق شهادة واسم مضيف إلزامي بلا وضع
  تخطٍّ، مختبَر ضد `openssl s_server` محليًا. الحالة والحدود
  في `docs/TLS_WAVE.md`، والتحقق `python3 scripts/check_tls.py`.
- موجة تعميق TLS (المسار 1): AES-128/256-GCM وSHA-384 وتوقيع
  RSA-PSS/ECDSA بـYEV، خادم TLS 1.3 كامل الحزم الثلاث
  (AES-GCM وChaCha20-Poly1305) مع HelloRetryRequest وKeyUpdate،
  ووحدة `std/https.yev` فصارت 74 وحدة — السجل يعمل فوق TLS:
  `yevc registry serve` و`YEV_REGISTRY=https://...` بتحقق شهادة
  إلزامي. معايير الاكتمال والتصنيف والحدود في `docs/TLS.md`،
  والتحقق `python3 scripts/check_tls_server.py`.
- موجة تعميق اللغة: مولّدات كسولة `lazy generator fn` ترجع
  `Generator<T>` (لا نهائية مع `take`، تنظيف مضمون عند `break`،
  `yield from`)، و`actor` بصندوق بريد مكتوب الأنواع (tell/ask/
  stop رشيق/حالة نهائية)، وإلغاء تعاوني `CancelToken` مع
  قنوات/نوم/spawn قابلة للإلغاء. الحالة والحدود بصراحة في
  `docs/LANG_WAVE.md`، والتحقق `python3 scripts/check_lang_wave.py`
  (60 فحصًا).
- موجة الأدوات: LSP أعمق (document symbols وreferences وrename
  وتنسيق وsemantic tokens وworkspace symbols)، والمنسّق يرفض
  ملفات الميتا (`@derive`/macros/انعكاس/وسائط مسماة/قيم
  افتراضية) بدل طباعة توسيع لا يُعاد تحليله، مع مسح ثبات
  وتنسيق على كل ملفات `.yev` الـ200. الحالة في
  `docs/TOOLS_WAVE.md`، والتحقق
  `python3 tests/tools_wave/run_all.py`.
- الأنواع العددية الكاملة: `Int8/16/32/Int` و`Byte/UInt16/32/64`
  و`Float32/Float` و`Char`، بحرفيات بلاحقة (`40i32`، `1.5f32`،
  `'é'`، `b'A'`) وحساب مفحوص وتحويلات صريحة مفحوصة وطرق
  `wrapping_*`/`saturating_*`/`checked_*` وثوابت `MIN`/`MAX`.
  التوثيق في `docs/NUMERIC_TYPES.md`، والمثال
  `examples/numeric.yev`، والتحقق
  `python3 scripts/check_numeric.py`.
- `yevc check|emit-yir|emit-asm <file.yev>` و`yevc build <file.yev> -o <output>` ينتج ملفًا تنفيذيًا ثابتًا x86-64 Linux بمجمّع ورابط YEV، بلا libc ولا أدوات لغة أخرى في مسار البناء (`--linker=cc` مسار انتقالي اختياري).

## وثائق M0

| الملف | المحتوى |
|---|---|
| `docs/M0_SPEC.md` | المواصفة التنفيذية المجمّدة: النطاق، الأنواع، الملكية، الأخطاء، القبول |
| `docs/GRAMMAR.ebnf` | قواعد MVP بصيغة EBNF قابلة للاختبار |
| `docs/YIR.md` | التمثيل الوسيط YIR 0.1 وقواعد التحقق منه |
| `docs/ABI.md` | YEV ABI 0 للهدف الأول |
| `docs/DECISIONS.md` | قرارات M0 المجمّدة وأسبابها |
| `docs/ROADMAP.md` | المراحل M0–M9 وBootstrap |
| `examples/` | برامج YEV صحيحة ضمن MVP |
| `tests/acceptance/` | اختبارات قبول: صحيحة بمخرجات متوقعة، وخاطئة بأكواد أخطاء متوقعة |

## فحص M0

```sh
python3 scripts/check_m0.py
cargo test && cargo build && for i in 0 1 2 3 4 5 6 7 8 9; do python3 scripts/check_m$i.py || break; done
```

يتحقق من وجود الوثائق، واتساق الأمثلة واختبارات القبول مع القواعد المجمّدة
(كلمات محجوزة، إنهاء الجمل، ملفات `.expected` مقابلة). هذا فحص مواصفة،
ليس مترجمًا.