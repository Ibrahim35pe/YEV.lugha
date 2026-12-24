# YEV — التعمق بعد M0–M9 (2026-12-25)

هذا الملف يوثق ما أُضيف بعد أسس M0–M9 وما اختُبر فعليًا، والحدود بصراحة.
التحقق الكلي: `python3 scripts/check_deep.py` + `scripts/check_m0.py` …
`check_m9.py` + `cargo test`.

## اللغة (موجات 1–3 و6)

- `impl Type { ... }` بطرق `&self` / `&mut self` / `self` مالكة، دوال
  مرتبطة `Type::name(...)`، ونوع `Self`.
- `class Name { fields, fn methods }` (تتحول داخليًا إلى struct + impl؛
  أنواع قيمة بلا وراثة) و`interface` مرادفًا لـ`trait`.
- أنواع عامة Generics: دوال وبنى وenums (`fn id<T>`, `struct Box<T>`,
  `enum Wrap<T>`) بتخصيص أحادي Monomorphization داخل مترجم YEV،
  استدلال من الوسائط/النوع المتوقع، وTurbofish صريح `id::<Int>(x)`.
- `trait` + `impl Trait for Type` وحدود `T: Trait` تُفحص عند الاستدعاء.
- إغلاقات Closures بأنواع دوال `fn(A) -> R`: التقاط بالنسخ/النقل،
  التقاط قابل للتعديل يبقى عبر الاستدعاءات، دوال مسماة كقيم،
  ودوال عليا (map/filter/apply مكتوبة في الاختبارات بـYEV).
- Tuples بأنواع `(A, B)` وفك `let (a, b) = ...` و`.0` وأنماط tuple.
- عامل `?` لـOption/Result مع إرجاع مبكر، أسماء أنواع مستعارة `type`.
- سلاسل مدمجة `f"...{expr}..."`، إسناد مركب `+=` إلخ، `loop`،
  مدى شامل `..=`، تكرار `for x in list/string`، عمليات بتية
  `& | ^ ~ << >>`، و`match` بحراس Guards وأنماط Or.
- تزامن منظم: `spawn(|| -> T { ... }) -> Task<T>` و`t.join()`
  (خيوط clone + futex على x86-64، pthreads على AArch64).

## المنصة والمكتبات والمحركات (موجة 4 + مكتبة موسعة)

- Builtins: `input`, `env`, `time_ms`, `sleep_ms`, `file_exists`,
  `append_file`, `remove_file`, `char_string`, `tcp_listen`,
  `tcp_accept` (إضافة إلى السابق: ملفات/وسائط/TCP client).
- طرق List: `pop/get/remove/insert/clear/contains/is_empty`؛
  طرق String: `contains/starts_with/ends_with/trim/upper/lower/
  repeat/is_empty`.
- `std/` مكتوبة بـYEV نفسها: math, text, kv, json, sort, collections
  (خرائط/مجموعات/مكدسات/طوابير), encoding (base64/hex/url), csv,
  hash، و`http.yev`: محرك HTTP/1.1 خادمًا فوق TCP
  (`http_serve_once`/`http_serve` بمعالج closure) — اختُبر بمقبس حقيقي.
  اختبار المكتبة الموسعة: 146 فحصًا ناجحًا (`tests/engines/std_extended.yev`).

## الأدوات والحزم (موجة 5)

- محسن YIR `--opt`: طي ثوابت (بلا تحويل الفيض/القسمة على صفر إلى
  طيّ يغير المعنى)، تبسيط فروع ثابتة، حذف temps نقية ميتة.
  اختُبر تفاضليًا على برامج deep.
- `yevc doc file.yev` يولد توثيق API Markdown.
- LSP: تشخيصات + hover + definition + completion.
- سجل حزم محلي: `yevc publish <project> <registry>`،
  `yevc add <project> <name> <version>`،
  `import "pkg:name";` عبر `$YEV_REGISTRY` أو `./yev-registry`،
  وبصمات التبعيات في `yev.lock`. لا يوجد سجل عام منشور بعد.

## الاستضافة الذاتية

- `selfhost/lexer.yev`: Lexer بـYEV يرمز نفسه.
- `selfhost/parser.yev` (~1600 سطر بـYEV): محلل يطبع AST بصيغة
  S-expression؛ يغطي نحو الأساس (لا يغطي بعد نحو الموجات العميقة:
  impl/trait/class/generics/closures/tuples/f-strings).
- `selfhost/compiler.yev` (~1350 سطر بـYEV): مترجم فرعي Int يولد
  x86-64 asm؛ fibonacci منه يعطي 55. خارج نطاقه خطأ واضح.
- الاستضافة الكاملة (مترجم YEV كامل بـYEV يبني نفسه) لم تكتمل بعد.

## Android / AArch64

- Backend AArch64 + runtime كامل الرموز (TCP حقيقي، to_string،
  طرق، spawn عبر pthreads)؛ كل برامج deep تُجمَّع asm AArch64 بنجاح،
  وAPK موقّع لبرنامج class/async بُني ووقّع.
- التشغيل على جهاز Android فعلي لم يُتحقق هنا (لا جهاز/محاكي).
- iOS محظور في هذه البيئة (يحتاج macOS/Xcode).

## حدود صريحة

- لا محرك UI/رسوميات بعد، ولا واجهة YEV Studio رسومية (LSP فقط).
- لا سجل حزم عام، ولا async/await لغوي (spawn/join فقط)،
  ولا actors/channels/isolates بعد.
- الوراثة غير موجودة بالتصميم الحالي (class قيمة + traits).
- تسريبات ذاكرة محافظة في بعض المسارات بدل double-free،
  وتنسيق Float بست خانات كسرية، و`eprintln` للـFloat يذهب stdout
  في مسار x86، والمجمّع يدعم مجموعة التعليمات التي يصدرها yevc،
  والرابط ملفات ثابتة فقط.
- التحقق من الملكية/الاستعارة محافظ؛ بعض البرامج الصحيحة قد تُرفض.
