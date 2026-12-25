# مصفوفة مطابقة وثيقة YEV — Specification Draft 0.2

لقطة بتاريخ 2026-12-25. الوثيقة
`docs/YEV_Specification_Draft_0_2_AR.pdf` فيها **31 فصلًا** لا
30؛ الفصل 31 (الاستقلال التقني) أُضيف في 0.2. قورن كل فصل
بالمنفذ فعليًا في الكود والوثائق (`docs/NEXT.md` الأحدث، ثم
`DEEP.md`/`QUALITY.md`/`ROADMAP.md`/`ABI.md`/`YIR.md`) وملفات
`std/` و`selfhost/` و`studio/` واختبارات `tests/`.

الحالات: **منفذ** = موجود ومختبر على المسار الحقيقي؛
**جزئي** = جزء حقيقي موجود وجزء من الوثيقة ناقص؛ **ناقص** =
غير موجود؛ **محظور بيئيًا** = يحتاج بيئة غير متاحة هنا
(كـmacOS/Xcode). «مُجمَّع فقط» لا يعني «يعمل على جهاز».

تحديث الدمج (2026-12-25): الإضافات التي كُتبت بالتوازي مع هذه
المصفوفة دُمجت وتُحقق منها كليًا (`scripts/check_spec.py` +
`check_m0..m9/deep/quality/next` + `cargo test` 33/33 + Studio
7/7): async/await وdefer وselect/timeout وguard في اللغة،
توقيع حزم Ed25519 و`sbom`/`audit`/`bench`/`trace`/`profile`/
`debug` في الأدوات، ثمانية محركات `std/` جديدة
(animation/state/navigation/accessibility/localization/media/
observability/graphics3d)، ومترجم ذاتي موسع يترجم نفسه إلى
Assembly مطابق حرفيًا. التفاصيل والحدود في `docs/SPEC_WAVE.md`.
الحالات أدناه تبقى كما هي: هذه الإضافات تنقل بنودًا داخل
الفصول الجزئية، ولا تجعل أي فصل تقني «منفذًا» كاملًا بمعنى
الوثيقة، والفصل 14 صار جزئيًا في موجة الإكمال (`docs/COMPLETE_WAVE.md`).

تحديث موجة التعميق السادسة (2026-12-25): 79 وحدة `std/`؛
TLS 1.2 وmTLS وPSK/استئناف، ممثلون عامّون وإشراف وتزامن
مهيكل، state/navigation/observability بمعايير اكتمال معلنة،
SQLite WAL وإنفاذ CHECK/FK/triggers، وclosures ودوال عامة
في المترجم الذاتي (`docs/DEEPEN6_WAVE.md`). العدّاد لم
يتغير: 0 فصل و0 محرك/مكتبة مكتمل بمعنى الوثيقتين الكامل.
المحظور بفحص مخاطر التنفيذ بانتظار تأكيد إبراهيم: الفئات
العامة وتوابعها واكتمال YAML/Markdown/Template.

تحديث موجة التعميق السابعة (2026-12-25): 80 وحدة `std/`؛
سجل حزم بنشر موثّق فوق TLS وملكية/yank/تدقيق، JPEG حسابي
و12-بت، graphics3d/resource/plugin بمعايير اكتمال معلنة،
عقود وقت تشغيل واختبار خصائص، وبنى/تعدادات عامة في
المترجم الذاتي (`docs/DEEPEN7_WAVE.md`). العدّاد لم يتغير:
0 فصل و0 محرك/مكتبة مكتمل بمعنى الوثيقتين الكامل.

تحديث موجة التعميق الثامنة (2026-12-25): 80 وحدة `std/`؛
محركات device/cloud/mobile ومكتبات الأساس
(collections/text/datetime/json/http) بمعايير اكتمال معلنة
ومراجع مستقلة، async/await كاملة في المترجم الذاتي بنقطة
ثبات حرفية، مصحح سطر/قيم حقيقية بالأدوات، وLSP/Studio
مكتملان بمعايير IDE معلنة مع إصلاح CSRF
(`docs/DEEPEN8_WAVE.md`). العدّاد لم يتغير: 0 فصل و0
محرك/مكتبة مكتمل بمعنى الوثيقتين الكامل.

تحديث موجة التعميق التاسعة (2026-12-25): 80 وحدة `std/`؛
محركات biometric/photo/media_session بمعايير اكتمال
معلنة ومراجع مستقلة (إغلاق ثغرة تغيّر تسجيل البصمة أثناء
المطالبة، تصحيح EXIF 5/7)، actors كاملة في المترجم
الذاتي تفاضليًا 411/411 بنقطة ثبات حرفية، منسّق بلا رفض
metaprogramming مع حفظ التعليقات، مدير حزم بمتطلبات
semver وقفل v2 يكشف العبث وworkspaces وvendor/offline،
وباقي مكتبات الأساس (math/decimal/url/toml/xml وغيرها)
بـ1022 مقارنة مرجعية (`docs/DEEPEN9_WAVE.md`). العدّاد
لم يتغير: 0 فصل و0 محرك/مكتبة مكتمل بمعنى الوثيقتين
الكامل.

تحديث موجة التعميق العاشرة (2026-12-25): 80 وحدة `std/`؛
بمعيار إبراهيم المشدد — كل شيء يُكمل كاملًا ضد الوثيقتين،
لا معايير مختصرة — محركات camera/location/haptics
ومكتبات regex/dns/kv/sort بتعداد متطلبات كامل ومتطلبات
متبقية مسماة (قابلة للإغلاق هنا مقابل محظورة خارجيًا)،
lazy/channels/select/defer/خصائص في المترجم الذاتي بنقطة
ثبات حرفية، تطبيق Android حقيقي «مهامي» APK+AAB بلا
إثبات جهاز، ومسار التوثيق محظور بفحص مخاطر التنفيذ
(`docs/DEEPEN10_WAVE.md`). العدّاد لم يتغير: 0 فصل و0
محرك/مكتبة مكتمل بمعنى الوثيقتين الكامل.

تحديث موجة التعميق الحادية عشرة (2026-12-25): 80 وحدة
`std/`؛ بدائيات runtime (UDP/مهلات/rename/fsync/قفل)
وkv ذرّي، regex Unicode 15.1، DNSSEC/DoT/DoH/UDP في
dns، derive/macros/انعكاس/imports/عائلة أرقام في المترجم
الذاتي بنقطة ثبات حرفية، secure_storage/files_share
بتعداد كامل وAHAP، وAndroid بجسر TalkBack ومحوّلات
حساسات/Keystore/SAF بلا إثبات جهاز
(`docs/DEEPEN11_WAVE.md`). العدّاد لم يتغير: 0 فصل و0
محرك/مكتبة مكتمل بمعنى الوثيقتين الكامل. المحظور بانتظار
تأكيد إبراهيم: الفئات العامة وتوابعها،
YAML/Markdown/Template، التوثيق والأمثلة.

تحديث موجة التعميق الثانية عشرة (2026-12-25): 84 وحدة
`std/`؛ شبكات IPv6/حل أسماء/UDP/TCP مع `std/net`،
regex بكل Unicode Scripts وgrapheme UAX #29 وDNS بـ
Ed448/TSIG/DoQ/mDNS، مترجم ذاتي يستورد `pkg:` ويصدر
AArch64 وأنماط مدى Char في Stage 0 بنقطة ثبات حرفية،
maps وcontacts_calendar بتعداد كامل عند طبقة القرار،
Android بطبقات قرار محوّلات/hot reload/GPU بلا إثبات
جهاز (`docs/DEEPEN12_WAVE.md`). العدّاد لم يتغير: 0 فصل
و0 محرك/مكتبة مكتمل بمعنى الوثيقتين الكامل. المحظور
بانتظار تأكيد إبراهيم: الفئات العامة وتوابعها،
YAML/Markdown/Template، التوثيق والأمثلة.

تحديث موجة التعميق الثالثة عشرة (2026-12-25): 86 وحدة
`std/`؛ video وsensors بتعداد كامل عند طبقة القرار،
شبكات Happy Eyeballs/deadlines/IDNA وتكافؤ مترجم ذاتي
لـ103 builtins، QUIC/DoQ/mDNS وIXFR/UPDATE، مترجم
ذاتي HTTPS/Ed25519 وشمولية match بنقطة ثبات حرفية،
Android بطبقة جلسات عتاد بلا إثبات جهاز
(`docs/DEEPEN13_WAVE.md`). العدّاد لم يتغير: 0 فصل و0
محرك/مكتبة مكتمل بمعنى الوثيقتين الكامل. المحظور
بانتظار تأكيد إبراهيم: الفئات العامة وتوابعها،
YAML/Markdown/Template، التوثيق والأمثلة.

تحديث مراجعة الإغلاق (2026-12-25): بطريقة إبراهيم الجديدة —
إغلاق كل مكوّن كاملًا واحدًا واحدًا، وتجربة الهاتف في الآخر —
أُقفلت 6 مكتبات من الفصل 20: collections وtime وdata/json
وlocalization مكتملة هنا بالكامل (1)، وmath وcore مكتملتان
عدا إثبات الجهاز المؤجل (2)، و9 محركات طبقة قرار بلا بقايا
منطقية في (2) أيضًا. العداد: (1) 4 مكتبات، (2) 11، فصول
مكتملة 0 من 31 بعد. القائمة والترتيب في `docs/CLOSURE_PASS.md`.
محظور بفحص مخاطر التنفيذ: log/test وState/Animation.

## ملخص الفصول

31 فصلًا: **منفذ 3** (فصول وثائقية بطبيعتها)، **جزئي 28**،
**ناقص 0**، **محظور بيئيًا 0** على مستوى
الفصل (iOS بند محظور داخل الفصل 25). لا فصل تقني مكتمل
بالكامل بمعنى الوثيقة؛ الأقرب للاكتمال: المترجم/الأدوات
الأساسية والاستضافة الذاتية الجزئية.

## الفصول 1–31

| # | الفصل | الحالة | الدليل | ما ينقص بصراحة |
|---|---|---|---|---|
| 1 | ملخص تنفيذي ورؤية | جزئي | لغة AOT بأنواع ثابتة وملكية وأدوات موحدة تعمل (`src/`، `yevc --help`) | async/UI التصريحية/المنصات ليست بمعنى الرؤية الكامل |
| 2 | دراسة لغات ومنصات مرجعية | منفذ (وثيقي) | الفصل نفسه في الوثيقة | — |
| 3 | مبادئ تصميم وقرارات معمارية | جزئي | `docs/DECISIONS.md`، ملكية/استعارة، Result/Option | قرارات كثيرة مؤجلة/مبسطة (أعمار، async) |
| 4 | بنية النظام البيئي | جزئي | مترجم+runtime+std+studio+سجل محلي/HTTP | لا سجل عام، لا منصات كاملة |
| 5 | ملفات ومشاريع ووحدات واستيراد | جزئي | `.yev`، `yev.toml`، `yev.lock`، `import "path"` و`import "pkg:name"` | لا `.yevi/.yepkg/.yevo/.yevmod/.yres/yev.workspace`، استيراد غني (مجمع/alias/إعادة تصدير/شرطي) وvisibility كاملة غير موجودة |
| 6 | قواعد ورموز وكلمات محفوظة | جزئي | `docs/GRAMMAR.ebnf`، `src/lexer.rs`، `src/parser.rs`، f-strings، أعداد hex/binary | معرفات Unicode وأعداد octal ولواحق أنواع وقائمة كلمات الوثيقة الضخمة غير كاملة |
| 7 | نظام الأنواع والقيم والبيانات | جزئي | Int8/16/32/Int=Int64، Byte/UInt16/32/64، Float32/Float=Float64، Char، Bool، String، Unit، List، Option، Result، struct/enum/class/trait، generics بـmonomorphization، closures، tuples؛ حرفيات بلاحقة وحرف/بايت، تحويلات صريحة مفحوصة، wrapping/saturating/checked (docs/NUMERIC_TYPES.md) | لا Int128/UInt128 ولا Float16 ولا Decimal ولا StringView/Bytes/Any/Dynamic ولا Array<T,N>/Map/Set كلغة ولا Slice/Span ولا record/union ولا تصنيف Unicode على Char |
| 8 | دوال وإجراءات وتعبيرات | جزئي | دوال، closures وأنواع دوال، `?`، compound assignment، bitwise | لا وسائط مسماة/افتراضية/متغيرة، لا overloading، لا generators/yield، لا operator overloading، لا pipeline |
| 9 | OOP وواجهات وأنماط | جزئي | struct/enum، `impl`، trait + `impl Trait` + bounds، وراثة class مفردة `extends` + `implements` مع إرسال ديناميكي و`super` و`abstract`/`final`/`sealed` ورؤية `pub`/`protected`/`private` وقيم افتراضية وتحويل صاعد/نازل مفحوص وخصائص افتراضية (`docs/INHERITANCE.md`، `scripts/check_inheritance.py` 60 فحصًا)، interface كاسم بديل لـtrait | لا record/union/actor/extension، لا generic classes ولا `@derive` على فئة موروثة، لا constructors/destructors بمعنى الوثيقة الكامل (لا `super(...)`)، لا انعكاس وقت تشغيل عام |
| 10 | تحكم وتطابق | جزئي | if/while/loop/for مدى وقائمة ونص، match بحراس وor-patterns وشمولية مفحوصة في Stage 0 | لا labels، لا when/guard كجملة (guard أضيف في موجة الوثيقة)، لا defer في الأساس (أضيف في موجة الوثيقة)، لا iterators كسولة/generators |
| 11 | ذاكرة وملكية وسلامة | جزئي | فاحص ملكية/استعارة بأكواد مجمدة (`src/checker.rs`)، RAII ضمني، بلا GC افتراضي | محافظ: لا أعمار كاملة/NLL، إرجاع مرجع ممنوع (قرار D4)، تسريبات محافظة في مسارات، لا unsafe مدقق ولا أدوات تسريب كاملة |
| 12 | أخطاء واستثناءات وعقود | جزئي | Result/Option و`?` وpanic برسائل وخروج 101؛ عقود runtime كاملة بمعايير معلنة: requires/ensures/result/old، ثوابت فئات وحلقات، variant متناقص، وراثة عقود (pre أضعف/post أقوى)، مستويات فحص `--contracts=off\|pre\|ensure\|invariant\|all`، تشخيص بموقع file:line:col (`docs/CONTRACTS.md`، `scripts/check_contracts7.py`)؛ محرك اختبار خصائص `std/proptest.yev` (توليد/تقليص/بذرة/replay) | لا throws/try/catch؛ وراثة العقود داخل نفس الملف فقط؛ لا إثبات ساكن؛ لا عقود على async/actor/lazy؛ لا اختبار stateful في proptest |
| 13 | تزامن ومهام وتدفقات | جزئي | `spawn`/`join`/`Task<T>`، `Channel<T>` MPMC محدودة (`tests/deep/07_channels.yev`) | لا actors/select/timeout/TaskGroup/Stream/Mutex/Atomic بمعنى الوثيقة؛ async/await وselect أضيفا في موجة الوثيقة ومتحقق منهما في الدمج |
| 14 | ميتابرامجة وماكرو وانعكاس | جزئي | annotations مؤثرة وderive وmacros وreflection وقت ترجمة (`tests/meta/`) | لا procedural macros ولا reflection وقت تشغيل؛ macros/reflection نفس الملف فقط |
| 15 | حزم واعتماديات وسلسلة إمداد | جزئي | `yev.toml`/`yev.lock`، بصمات SHA-256، سجل محلي وHTTP/HTTPS (`YEV_REGISTRY`)، كاش offline يكشف التلف، إصدارات ثابتة؛ موجة 7: نشر فوق TLS بمصادقة توكن (بصمات SHA-256 فقط) وتوقيع Ed25519 إلزامي، ملكية وتثبيت موقّع، yank/unyank، سجل تدقيق بسلسلة بصمات (`docs/REGISTRY.md`، `scripts/check_registry7.py` 32 فحص TLS حقيقي) | لا نسخة مستضافة عامة (نطاق/شهادة عامة/تشغيل) ولا حسابات ذاتية/2FA/تدوير مفاتيح/بحث/واجهة ويب/حد معدلات؛ الخادم متسلسل اتصالًا واحدًا؛ التوقيع/SBOM/audit أضيفت في موجة الوثيقة ومتحقق منها في الدمج |
| 16 | مترجم وIR وتحسين | جزئي | lexer/parser/checker/YIR 0.1 نصي SSA مع verifier إلزامي (`docs/YIR.md`)، `--opt` طي ثوابت وفروع ميتة، backend x86-64 وAArch64 | لا تحسينات الوثيقة الكاملة (inlining/devirtualization/escape/vectorization/LTO/PGO)، لا أوضاع Profile/Sanitized/Reproducible |
| 17 | نواة وruntime وإدارة موارد | جزئي | runtime syscall فقط بلا libc في المسار الرسمي، مخصص، خيوط/قنوات | لا بيئات Embedded/WASM/Plugin، لا وحدات ديناميكية، لا scheduler بمعنى الوثيقة |
| 18 | محركات YEV المتخصصة | جزئي | انظر جدول المحركات أدناه | محركات كثيرة برمجية/جزئية، بعضها ناقص |
| 19 | واجهة تطبيق YEV UI | جزئي | `std/ui.yev` widgets/layout/أحداث poll/render على canvas، `std/gfx.yev` framebuffer وPPM | لا نافذة حقيقية ولا فأرة/لوحة مفاتيح، خط ASCII فقط (العربية `?`)، لا معاينة Studio بصرية، لا virtualization/مقاييس إطار |
| 20 | مكتبة قياسية وكتالوج دوال | جزئي | 15 ملف `std/` أساسي + 8 بالتوازي؛ انظر جدول المكتبة | كتالوجات الوثيقة أوسع بكثير من المنفذ |
| 21 | توافق مع أنظمة ولغات أخرى | جزئي | جسر Android NativeActivity وAPK موقّع (`scripts/build_android.py`)، ABI 0 موثق (`docs/ABI.md`) | لا FFI C كامل موثق الاستعمال، لا JVM/JNI ولا Swift/Kotlin bindings، لا WebAssembly؛ APK لم يُتحقق على جهاز/محاكي |
| 22 | أدوات CLI وYEV Studio | جزئي | `check/emit-yir/emit-asm/emit-asm-aarch64/build/new/fmt/lint/doc/test/publish/add/lsp`، Studio ويب عربي RTL (`studio/`) يحرر ويشغّل بـ`yevc` الحقيقي | `init/run/remove/update/lock/package/clean/doctor/inspect/generate/sign` أضيفت حقيقية في موجة الإكمال؛ Studio بلا مصمم بصري/مصحح/عارض حزم/رسوم أداء، وبلا sandbox |
| 23 | اختبار وتصحيح وتحليل وأداء | جزئي | `tests/acceptance`، `tests/deep`، `tests/engines`، `scripts/check_m0..m9/deep/quality/next`، `--debug-map` YDI 0.1 JSON وsymtab | لا مصحح مستقل (breakpoints/watchpoints/خطوات)، لا fuzz/property/UI/snapshot/ABI tests بمعنى الوثيقة؛ bench/trace/profile/debug أضيفت في موجة الوثيقة |
| 24 | أمان وخصوصية وإتاحة | جزئي | فحص ملكية، بصمات حزم، حدود قنوات/مراجع E203 | لا نموذج صلاحيات least-privilege، لا عزل plugins، لا مخزن أسرار؛ accessibility/localization أضيفا في موجة الوثيقة كمحركي std |
| 25 | منصات مستهدفة وبناء حزم نهائية | جزئي | Linux x86-64 يعمل؛ AArch64 يُجمَّع ويُربط فقط؛ Android APK يُبنى ويُوقَّع | **iOS محظور بيئيًا** (لا macOS/Xcode هنا)؛ Windows/macOS/Web/WASM/Embedded غير منفذة؛ AArch64/Android لم يعملا على جهاز هنا |
| 26 | حوكمة وإصدارات وتوافق | جزئي | إصدار `yevc 0.1.0`، ABI 0 مجمد، YIR 0.1 | لا قنوات Stable/Beta/Preview/Nightly، لا سياسة إهمال/ترحيل، لا فحص قانوني للاسم/العلامة |
| 27 | خارطة طريق ومعايير قبول | جزئي | `docs/ROADMAP.md`: M0–M4 مكتملة/أساسية، M5–M9 قيد التقدم | معايير قبول الوثيقة الكاملة غير مستوفاة |
| 28 | مخاطر وقرارات مفتوحة | جزئي | مخاطر موثقة في `docs/ROADMAP.md` وحدود صريحة في NEXT/QUALITY | قرارات مفتوحة كثيرة (ترخيص/اسم/منصات) |
| 29 | مصطلحات | منفذ (وثيقي) | الفصل نفسه | — |
| 30 | مراجع رسمية | منفذ (وثيقي) | الفصل نفسه | — |
| 31 | استقلال تقني وسياسة toolchain أصلي | جزئي | frontend/YIR/backend/assembler/linker/ABI خاصون، بلا libc رسميًا؛ `selfhost/` lexer/parser/checker بـYEV ومترجم فرعي واسع يترجم مصدره بنقطة ثبات حرفية (`tests/engines/selfhost_spec_check.py`) | لا مصحح مستقل/YDI كامل، لا disassembler/رابط ديناميكي/وحدات قابلة للربط؛ الاستضافة الذاتية الكاملة غير مكتملة: Stage 0 بـRust ما زال يبني برامج selfhost، والمترجم الذاتي نطاق فرعي لا اللغة كاملة |

## محركات الفصل 18

| المحرك | الحالة | الدليل/الحد |
|---|---|---|
| Compiler | جزئي | Stage 0 كامل للغة الحالية؛ selfhost نطاق فرعي واسع بنقطة ثبات |
| Runtime | جزئي | syscall فقط، خيوط وقنوات؛ بلا بيئات الوثيقة |
| Memory | جزئي | ملكية/استعارة محافظة، تسريبات محافظة |
| Task | جزئي | spawn/join/Channel؛ لا actors/TaskGroup |
| Package | جزئي | محلي/HTTP/HTTPS ببصمات وتوقيع؛ لا سجل عام، ولا نشر فوق TLS |
| Build | جزئي | `yevc build` ملف/مشروع، Android APK |
| Diagnostics | جزئي | أكواد مجمدة، LSP تشخيص/hover/تعريف/إكمال |
| Native Bridge | جزئي | Android NativeActivity؛ لا JVM/Apple |
| UI | جزئي | `std/ui.yev` على canvas بلا نافذة |
| Layout | جزئي | vbox/hbox/grid في `std/ui.yev` |
| Rendering | جزئي | `std/gfx.yev` برمجي + PPM |
| Animation | جزئي | `std/animation.yev` موجة الوثيقة، متحقق في الدمج |
| Navigation | جزئي | `std/navigation.yev` موجة الوثيقة، متحقق في الدمج |
| State | جزئي | `std/state.yev` signals/computed/effects |
| Resource | جزئي | لا نظام موارد `.yres` |
| Input | جزئي | إدخال محقون برمجيًا في UI؛ `input()` نصي |
| Accessibility | جزئي | `std/accessibility.yev` موجة الوثيقة، متحقق في الدمج |
| Localization | مكتمل هنا | `std/localization.yev` + `std/locdata.yev` (105 لغة)؛ العرض الخطي الطباعي حدّ محرك الرسوميات — `docs/closure-localization.md` |
| Network | جزئي | TCP/UDP IPv4+IPv6، حل أسماء (hosts/DNS/search domains/IDNA)، Happy Eyeballs، deadlines، أخطاء مكتوبة النوع، async/actors، `std/net.yev` + `std/http.yev`؛ حدود متبقية في docs/deepen13-net.md |
| Storage | جزئي | ملفات + `std/kv.yev`؛ لا محرك DB |
| Security | جزئي | SHA-256 في `std/hash.yev`؛ توقيع حزم بالتوازي |
| Media | جزئي | `std/media.yev` WAV/BMP برمجيًا |
| Graphics 3D | جزئي | `std/graphics3d.yev` renderer برمجي بلا GPU |
| Device | جزئي | لا حساسات/جهاز بمعنى الوثيقة |
| Test | جزئي | `yevc test` وفحوص scripts؛ لا إطار الوثيقة |
| Observability | جزئي | `std/observability.yev` logging/metrics/tracing |
| Plugin | جزئي | لا plugins ولا sandbox |
| ML | جزئي | لا محرك ML |
| Cloud | جزئي | لا محرك سحابة |
| Native Backend | جزئي | x86-64 يعمل، AArch64 تجميع فقط |
| Assembler | جزئي | مجمّع خاص لمجموعة تعليمات `yevc` |
| Linker | جزئي | رابط ثابت ELF خاص؛ لا ديناميكي/وحدات |
| ABI | جزئي | ABI 0 مجمد وموثق، mangling وsymtab |
| Debugger | جزئي | symtab + debug-map فقط؛ `yevc debug` بالتوازي غير متحقق |

عدّ المحركات (34): منفذ 0، جزئي 34، ناقص 0 — الستة الأخيرة
(Resource/Device/Plugin/ML/Cloud/Debugger) أضيفت في موجة
الإكمال (`docs/COMPLETE_WAVE.md`). لا محرك مكتمل بمعنى الوثيقة.

## مكتبة الفصل 20

| القسم | الحالة | الموجود |
|---|---|---|
| 20.1 `yev.core` | مكتمل هنا (كتالوج) | `std/core.yev`: الدوال الـ8 (`typeOf`/`clone`/`drop`/`assert`/`panic`/`identity`/`swap`/`default`) + `Any`/`Dynamic`/`TypeInfo`/`Ref`/`Owned` وسمتا `Clone`/`Default`؛ إثبات الجهاز مؤجل — `docs/closure-core.md` |
| 20.2 `yev.text` | جزئي | `std/text.yev`، `std/regex.yev` Thompson NFA خطي، `std/encoding.yev` base64/hex/url |
| 20.3 `yev.collections` | مكتمل هنا (كتالوج) | `std/collections.yev`: الدوال الـ13 العامة + Ordering/Map/SortedList/SearchResult + Seq كسول؛ الأدلة والحدود في `docs/closure-collections.md` |
| 20.4 `yev.math` | مكتمل عدا إثبات الجهاز | الدوال الـ27 كلها في `std/math.yev`؛ random/randomInt من إنتروبيا النظام، إثباتها على الجهاز مؤجل — `docs/closure-math.md` |
| 20.5 `yev.time` | مكتمل | `std/time.yev` (169 دالة) + قاعدة IANA كاملة مضمّنة (498 منطقة، tzdata 2026e) + ساعة رتيبة `monotonic_ms`؛ إثبات الجهاز مؤجل — `docs/closure-time.md` |
| 20.6 `yev.io` | مكتمل عدا إثبات الجهاز | `std/io.yev`: الدوال الـ11 كلها (`readText`…`watch` عبر inotify حقيقي) + `Path`/`Bytes`/`FileInfo`/`FileEvent` وأخطاء مكتوبة `IoError`؛ الأدلة والحدود في `docs/closure-io.md` |
| 20.7 `yev.net` | جزئي | TCP/UDP + `std/net.yev` (typed errors/deadlines/Happy Eyeballs/IDNA/policy)؛ حدود متبقية في docs/deepen13-net.md |
| 20.8 `yev.data`/`yev.json` | منفذ | `std/data.yev` + `json/csv/xml.yev`، إغلاق كامل (`docs/closure-data.md`) |
| 20.9 `yev.security`/`yev.crypto` | جزئي | `std/hash.yev` SHA-256/FNV/CRC32 فقط |
| 20.10 `yev.concurrent` | جزئي | spawn/Channel لغةً، لا مكتبة كاملة |
| 20.11 `yev.storage`/`yev.db` | جزئي | `std/kv.yev` + ملفات؛ لا DB |
| 20.12 `yev.ui` | جزئي | `std/ui.yev` + `std/gfx.yev` بلا نافذة |
| 20.13 `yev.graphics` | جزئي | gfx برمجي؛ 3D بالتوازي |
| 20.14 `yev.device`/`yev.media` | جزئي | `std/media.yev`؛ لا device |
| 20.15 `yev.log`/`yev.test` | جزئي | observability بالتوازي؛ لا std test |
| 20.16 `yev.localization` | مكتمل | `std/localization.yev` (184 دالة) + بيانات CLDR مضمّنة لـ105 لغة (`std/locdata.yev`) + إتاحة عربية وتشكيل عربي موسّع؛ إثبات الجهاز مؤجل — `docs/closure-localization.md` |
| 20.17 حزم مستقبلية ai/ml/game/audio/video/geo/vision/server/cloud | جزئي | `std/db/geo/game/audio/vision/server/ml/cloud.yev` موجة الإكمال + `std/ai.yev` و`std/video.yev` موجة المحركات (`docs/ENGINES_WAVE.md`) | — |

## ما تبقى باختصار (إجابة سؤال «باقي الوثيقة»)

1. **اللغة**: أنواع الوثيقة العددية/النصية الكاملة، وسائط
   مسماة/افتراضية، overloading، generators، وراثة/خصائص،
   عقود، وميتابرامجة أوسع (الفصل 14 جزئي منذ موجة الإكمال).
2. **التزامن**: actors وTaskGroup/Stream/Mutex/Atomic
   وcancellation؛ async/select قيد الدمج بالتوازي.
3. **المنصات**: iOS محظور بيئيًا هنا، Windows/macOS/WASM/
   Embedded ناقصة، AArch64/Android بلا تحقق جهاز.
4. **الأدوات**: مصحح مستقل، Studio بصري، سجل عام (TLS جاهز، النشر فوقه لا)،
   تحسينات مترجم كاملة، Studio بصري.
5. **الاستضافة الذاتية**: المترجم الذاتي الآن واسع ويترجم
   مصدره بنقطة ثبات، لكنه نطاق فرعي؛ الكاملة تحتاج أن يترجم
   اللغة كلها (Float/closures/generics/impl/trait/class/
   imports/spawn/TCP) وأن يبني Stage 0 نفسه أو يحل محله.
6. **المحركات/المكتبة**: لا محرك ناقص صراحة منذ موجة الإكمال، والكل
   جزئي برمجي غالبًا بلا نافذة/GPU/جهاز حقيقي.
