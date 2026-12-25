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
