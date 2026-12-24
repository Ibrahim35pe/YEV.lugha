# الاستضافة الذاتية (Self-hosting) — Stage 1

أربعة برامج مكتوبة بـYEV نفسها، تُبنى بالمترجم الحالي (Stage 0):

| الملف | ما يفعله |
|---|---|
| `lexer.yev` | محلل معجمي: يطبع توكن واحدًا في كل سطر `kind:text` |
| `parser.yev` | محلل قواعد لنحو اللغة كاملًا بما فيه موجات العمق: يقرأ ملف `.yev` ويطبع AST بصيغة S-expression ثابتة |
| `checker.yev` | فاحص دلالي: أسماء/أنواع أساسية/قابلية تعديل/شمولية match/ملكية مبسطة، ويرفض البرامج الخاطئة بأكواد `E1xx/E2xx/E3xx` |
| `compiler.yev` | مترجم لنطاق فرعي واسع (Int/Bool/String/List/struct/enum/match/Option/Result) يولّد Assembly x86-64؛ يترجم مصدره نفسه بنقطة ثبات حرفية |

الاستضافة الذاتية الكاملة (مترجم YEV كامل بـYEV يبني نفسه) لم
تكتمل بعد؛ هذا تقدم Stage 1: الـparser والـchecker يغطيان نحو
الموجات العميقة ودلالاتها الأساسية، والـcompiler نطاق فرعي واسع
لكنه ليس اللغة كاملة. مع ذلك يترجم الـcompiler مصدره نفسه:
النسخة المبنية بـStage 0 تترجم `compiler.yev` إلى Assembly،
والنسخة الناتجة تترجم المصدر نفسه إلى Assembly مطابق حرفيًا
(fixed point، موثق في الاختبار أدناه).

## البناء والتشغيل

```sh
./target/debug/yevc build selfhost/parser.yev -o /tmp/parser
./target/debug/yevc build selfhost/checker.yev -o /tmp/checker
./target/debug/yevc build selfhost/compiler.yev -o /tmp/compiler

/tmp/parser examples/fibonacci.yev            # AST مهيأ بمسافات
/tmp/parser examples/fibonacci.yev --compact  # سطر واحد
/tmp/parser tests/deep/06_class_async.yev     # class/interface/f-string
/tmp/checker tests/deep/01_language.yev       # ok: ...
/tmp/checker std/math.yev --lib               # مكتبة: بلا شرط main
/tmp/compiler examples/fibonacci.yev /tmp/fib.s
cc -nostdlib -static /tmp/fib.s -o /tmp/fib && /tmp/fib   # 55
# أو: as /tmp/fib.s -o /tmp/fib.o && ld /tmp/fib.o -o /tmp/fib
/tmp/compiler examples/hello.yev              # Assembly على stdout
```

الـAssembly المولّد بصيغة Intel مثل مخرجات `yevc emit-asm`، وفيه
`_start` وروتينات طباعة خاصة به (syscall فقط، بلا libc). ملحوظة
صريحة: `yevc` لا يعرض CLI لتجميع ملفات `.s` عشوائية (المجمّع
داخلي)، لذا التجميع يتم بـ`cc`/`as`+`ld` كما أعلاه، لا بأداة من
المشروع مباشرة.

## parser.yev

يغطي قواعد `docs/GRAMMAR.ebnf` / `src/parser.rs` بما فيها امتدادات
الموجات العميقة (`docs/DEEP.md`):

- العناصر: `fn` / `struct` / `enum` / `const` / `import "path";`
  (الـimport يُسجَّل في الـAST ولا يُتبع)، و`impl Type` /
  `impl Trait for Type`، و`trait` / `interface` (الكلمة محفوظة في
  الـAST)، و`class` (حقول وطرق بترتيب المصدر، لا تُفكك إلى
  struct+impl كما يفعل محلل Rust)، و`type Name = Type;`.
- Generics: معاملات نوع للدوال/البنى/enums مع حدود
  `<T: Trait>` (الحدود على struct/enum مرفوضة كما في Rust)،
  أنواع عامة `Box<Int>`/`Task<Int>`، واستدعاء turbofish
  `id::<Int>(x)`.
- الجمل: `let`/`var` (بنوع أو بدونه)، فك tuple
  `let (a, b) = ...`، إسناد وإسناد مركب `+=` إلخ،
  `if/else/else if`، `while`، `loop`، `for x in a..b` و`..=`
  و`for x in iterable`، `return [expr];`، `break;`،
  `continue;`، جملة-تعبير، وتعبير أخير في الكتلة `(tail ...)`.
- التعبيرات بأسبقية Rust نفسها: `||` ثم `&&` ثم `|` ثم `^` ثم
  `&` ثم `== !=` ثم `< <= > >=` ثم `<< >>` ثم `+ -` ثم
  `* / %` ثم الأحادي `- ! ~ & &mut` ثم الاستدعاء/الحقل/الفهرسة/
  `?`. و`match` بحراس `if` وأنماط Or وtuple وأنماطه السابقة
  (variant مع ربط أو `_`، wildcard، binding، حرفيات
  Int/String/Bool وسالب)، إغلاقات `|x: Int| -> Int { ... }` و
  `|x| expr` و`|| ...`، tuples `(a, b)` و`(a,)` و`()` وحقول
  `.0`، سلاسل مدمجة `f"...{expr}..."` مع `{{`/`}}` وهروب وتداخل،
  struct literal، list literal، if-expression، block expression،
  أسماء مؤهلة `Shape::Square`، حرفيات Int (`0x`/`0b`/شرطات سفلية)،
  Float (بما فيها الأسّي `1.0e308`)، String بهروب، تعليقات `//`
  و`/* */`.
- الأنواع: `Int/Bool/Float/String/Unit` وأسماء المستخدم و`Self`،
  `Option<T>`، `Result<T, E>`، `List<T>`، أنواع عامة، tuple
  `(A, B)`، `fn(A) -> R`، `&T`، `&mut T` متداخلة.
- قواعد الفواصل الزائدة والـstruct-literal في الشروط
  (`no_struct_lit`) مطابقة لمحلل Rust.

صيغة S-expression ثابتة وموثقة في رأس الملف؛ الصيغ القديمة لم
تتغير (إضافات فقط: `(impl ...)`، `(trait ...)`، `(class ...)`،
`(type-alias ...)`، `(type-params ...)` عند وجودها،
`(generic ...)`، `(tuple-type ...)`، `(closure ...)`،
`(tuple ...)`، `(fstr (str ...) (interp ...))`، `(try ...)`،
`(generic-call ...)`، `(let-tuple ...)`، `(for-each ...)`،
`(arm PATTERN (guard EXPR) BODY)` عند وجود حارس،
`(or ...)`، `(tuple-pat ...)`). مثال:

```lisp
(program
  (fn main
    (params) Int
    (block
      (expr-stmt (call (name println) (str "Hello, YEV")))
      (return (int 0)))))
```

أعداد Int تُطبَّع لعشري (`0xFF` ← `(int 255)`)، والنصوص تُفك
هروباتها ثم يُعاد هروبها بصيغة موحدة. الأخطاء بصيغة
`error: LINE:COL: expected ..., found ...` على stderr وكود خروج 1
(2 لخطأ الاستعمال).

ما لا يفعله، بصراحة:

- لا فحص أنواع ولا ملكية ولا أسماء: ذلك عمل `checker.yev`؛
  ملفات `tests/acceptance/invalid/` الدلالية تُحلَّل بنجاح هنا،
  و07 (حرف غير صالح) و08 (قواعد) فقط يفشلان كما يجب.
- لا يتبع `import` ولا يدمج وحدات.
- التعامل بايتي: المعرفات غير ASCII تمر كبايتات UTF-8 سليمة،
  لكن أرقام الأعمدة في الأخطاء بايتية لا حرفية.
- الإسناد المركب البتي `&=`/`|=`/`^=`/`<<=`/`>>=` مقبول هنا
  (وموثق في اختبار parser المتوقع) رغم أن محلل Rust الحالي
  يقبل `+= -= *= /= %=` فقط؛ انحراف معروف مقصود الحفاظ عليه.
- التداخل العميق جدًا مرفوض نظيفًا عند 256 مستوى
  (`nesting deeper than 256 levels`) بدل فيض المكدس.
- الأداء: توكنات عند الطلب وبناء نصي بالضم؛ تحليل
  `checker.yev` نفسه (~5500 سطر) ينتج ~277KB AST في نحو 0.8
  ثانية هنا.

## checker.yev

فاحص دلالي بـYEV (أول خطأ فقط، مثل الـparser): يبني جداول
إعلانات في مرور أول (متتبعًا `import` النسبية لتعريفاتها فقط،
كل ملف مرة)، ثم يفحص أجسام الملف الرئيسي في مرور ثانٍ.
النجاح: `ok: <file>` وكود 0؛ الخطأ:
`error[E###]: LINE:COL: message` وكود 1؛ الاستعمال 2.
`--lib` يلغي شرط `main` لملفات المكتبات مثل `std/*.yev`.

يفحص:

- القواعد كاملة كما في الـparser (نفس النحو العميق).
- الأسماء: متغير/دالة/نوع/طريقة/حقل/variant مجهول (E101)،
  تكرار دوال/أنواع/consts/طرق/معاملات، إعادة تعريف builtin،
  trait مجهول في bound/impl، طريقة trait مفقودة في impl.
- أنواع أساسية (E102): مهيئات let/var/const، إسناد، إرجاع،
  وسائط وعددها، معاملات العمليات، شروط if/while/حارس match
  يجب أن تكون Bool، حدود المدى Int، اتفاق أنواع أذرع match
  وفروع if، حقول struct literal (وجود/اكتمال/نوع)، استدعاء
  غير دالة، فهرسة غير قائمة، تكرار على غير قابل للتكرار،
  `?` خارج Option/Result أو في دالة لا ترجع أحدهما، غياب
  إرجاع في دالة غير Unit. استدلال generics من أشكال وسائط
  مباشرة (`id(41)`، `first(&xs)`، turbofish) واستبدال `Self`
  ومعاملات نوع المالك في الطرق.
- قابلية التعديل (E104): إسناد/مركب لـlet/معامل/const،
  `&mut` لقيمة ثابتة، طرق List المعدِّلة وطرق `&mut self`
  على قيمة ثابتة.
- شمولية match (E103) لـOption/Result/enum/Bool/tuple
  والحرفيات؛ الأذرع المحروسة لا تُحسب تغطية.
- ملكية مبسطة: استعمال بعد نقل (E201) لقيمة غير Copy تمرر
  لمعامل مالك أو تُربط بـlet/var أو تُسند أو تُرجع أو تُستهلك
  بـ`join`، مع وعي بالفروع (النقل في فرع واحد لا يلوث الآخر؛
  إعادة الإسناد بعد النقل مسموحة)؛ تعارض `&mut` مع استعارة
  أخرى في الاستدعاء نفسه (E202)؛ إرجاع مرجع لمعامل/محلي
  (E203)؛ غياب/خطأ توقيع `main` (E301).

حدود صريحة (فحص تدريجي gradual):

- الأنواع المجهولة/المستدلة جزئيًا متوافقة مع كل شيء، فبعض
  البرامج الخاطئة تمر. حدود trait تُفحص وجودًا لا تحققًا،
  واستدلال generics من أشكال مباشرة فقط.
- أجسام الملفات المستوردة لا يعاد فحصها (تعريفاتها فقط)؛
  `import "pkg:..."` لا يُحل هنا فأسماؤه مجهولة تدريجيًا.
- الاستعارة بالشكل البسيط أعلاه لا أعمار كاملة؛ الإغلاقات ترى
  نطاقها المحيط ولا تُتتبع نقلات الالتقاط بدقة؛ لا تقييم
  const ولا حدود حجم/تخصيص؛ أول خطأ فقط.
- كود lexer/parser منسوخ من `parser.yev` (لا نظام وحدات
  لمشاركته دون استيراد `main` الخاص به)؛ الملف ~5500 سطر.

## compiler.yev

نطاق فرعي مقصود لكنه واسع، مكتوب داخل النطاق الذي يدعمه هو
نفسه (لهذا يترجم مصدره). كل ما خارجه خطأ ترجمة واضح
(`compiler subset: ... is not supported`) لا تجاهل صامت:

- أعلى مستوى: `fn` حتى 12 معاملًا (تكرار متبادل مسموح،
  وسائط ما بعد السادس على المكدس)، `struct`، `enum` بحمولات،
  `const` بقيمة Int/Bool/String حرفية، و`pub` مقبولة قبل
  الإعلانات. `fn main() -> Int` إلزامية وقيمتها كود الخروج.
- الأنواع: `Int`/`Bool`/`String`/`Unit`، `List<T>`،
  `Option<T>`، `Result<T,E>`، أنواع struct/enum معلنة،
  و`&T`/`&mut T` مقبولة وممحاة (القيمة نفسها تمر). فحص أنواع
  للربط والإسناد والإرجاع والوسائط والعمليات والشروط والحقول
  وعناصر القوائم وأذرع match، مع تمرير النوع المتوقع (قوائم
  فارغة، `None`، `Ok`/`Err`).
- جمل وتحكم: `let`/`var` بتعليق اختياري وتظليل، إسناد ومركب
  `+= -= *= /= %=` لمتغيرات وحقول وعناصر قوائم، `if/else`
  جملة وتعبيرًا، `while`/`loop`/`for i in a..b` و`..=`،
  `for x in list`، `for b in string` (بايتات Int كما في
  Stage 0)، `return`/`break`/`continue` (بما فيها داخل
  match/if تعبيرية داخل حلقة)، وكتل بقيمة أخيرة.
- `match` تعبيرًا وجملة: أنماط variant مع ربط، wildcard، ربط
  للقيمة كاملة، حرفيات Int/Bool/String (بما فيها Int سالب)،
  أنماط Or، حراس `if`. الأنماط المؤهلة `Enum::Variant`
  مرفوضة كما في Stage 0 (البناء قد يكون مؤهلًا). الشمولية
  غير مفحوصة هنا: لا ذراع مطابقة يعني panic وقت التشغيل
  (101)؛ فحص الشمولية عمل `checker.yev`.
- تعبيرات: Int مفحوص الفيض/القسمة على صفر (101)، بتّي
  `& | ^ ~ << >>` بإزاحة مفحوصة، مقارنات، ضمّ String
  ومساواتها وترتيبها، `&&`/`||` بقصر الدائرة، أحادي
  `- ! ~` واستعارة ممحاة، `?` على Option/Result، قوائم
  وبنى وenum (`Type::Variant(...)` و`Some`/`None`/`Ok`/`Err`
  عارية)، حقول وفهرسة مفحوصة الحدود، وسلاسل f-string
  لـInt/Bool/String.
- طرق String: `len`/`byte_at`/`slice`/`contains`/
  `starts_with`/`ends_with`/`is_empty`/`trim`/`upper`/
  `lower`/`repeat`. طرق List: `len`/`is_empty`/`push`/`pop`/
  `get`/`remove`/`insert`/`clear`/`contains` لعناصر
  Int/Bool/String. القائمة خلية إحالة، فنموّها ظاهر عبر كل
  alias (مثلًا معامل `&mut List`).
- Builtins: `print`/`println`/`eprint`/`eprintln`
  لـInt/Bool/String، `to_string`، `panic`، `exit`،
  `arg_count`/`arg`، `env`، `input`، `read_file`/
  `write_file`/`append_file`/`file_exists`/`remove_file`،
  `time_ms`/`sleep_ms`، `char_string`/`byte_string`.
- الـAssembly المولّد فيه `_start` وruntime خاص به (syscall
  فقط، بلا libc، مخصّص bump على mmap بحجم 256MiB لا يحرّر).
  تمثيل القيم خاص بهذا المترجم وليس ABI 0: كل قيمة خانة 8
  بايتات، String مؤشر `[len][bytes]`، List خلية إلى
  `[len][cap][elems]`، enum/Option/Result مؤشر
  `[tag][payload...]`، struct مؤشر لخانات الحقول.

ما لا يدعمه، بصراحة: Float، closures، generics للمستخدم،
`impl`/`trait`/`interface`/`class` وطرق أنواع المستخدم،
tuples، imports، spawn/channels، TCP builtins، type aliases،
مساواة مركبة. وحدود داخل النطاق:

- لا فحص ملكية/استعارة (عمل `checker.yev`)؛ محو الاستعارة
  يعني أن بعض البرامج التي يرفضها Stage 0 قد تُقبل هنا وتعمل
  بمعنى aliasing. تعيين معامل `&mut` نفسه (لا حقوله) لا يصل
  للمستدعي.
- استدلال النوع المتوقع محدود؛ قائمة فارغة/`None`/`Ok`/`Err`
  قد تحتاج تعليق نوع في بعض المواضع.
- ذراع match متباعدة (`{ eprintln(m); exit(1) }`) مقبولة
  بجانب أذرع ذات قيمة، بينما Stage 0 يرفضها لاختلاف النوع
  (Unit مقابل Int)؛ تساهل معروف.
- لا تحسينات؛ كل متغير خانة مكدس وتُعاد الخانات بين الكتل
  الشقيقة. الذاكرة لا تُحرّر أبدًا (arena).

## نتائج تشغيل حقيقية (2026-12-25)

- بُنيت الملفات الثلاثة بـ`./target/debug/yevc build` بلا أخطاء.
- الـparser حلّل كل ملفات `.yev` في المشروع (58 ملفًا وقت
  القياس: `examples/`، `std/`، `selfhost/` بما فيها نفسه
  و`checker.yev`، `tests/` بما فيها `tests/deep/` كلها)
  عدا ملفي invalid القواعديين 07/08 اللذين يفشلان كما يجب.
  مخرجات `tests/engines/selfhost/parser_input.txt` طابقت
  `parser_expected.txt` حرفيًا (الصيغ القديمة لم تتغير).
  مجسات سلبية (bound على struct، f-string غير منتهية/تعبير
  خاطئ داخلها، turbofish بلا استدعاء، closure بلا `|`، حارس
  بلا `=>`، تداخل 300 قوس) رُفضت كلها بأخطاء نظيفة.
- الـchecker قبل 48 ملفًا (كل `examples/` و`tests/` الصحيحة
  و`tests/deep/` و`selfhost/` نفسها، و`std/*.yev` بـ`--lib`)
  ورفض ملفات `tests/acceptance/invalid/` العشرة كلها بالأكواد
  المتوقعة نفسها: E101/E102/E103/E104/E201/E301/E001/E002/
  E202/E203. مجسات سلبية إضافية (طريقة/حقل/نوع مجهول، عدد
  وسائط، نوع وسيط/إرجاع/شرط، إسناد لمعامل، `&mut` لـlet،
  match غير شامل، طريقة trait مفقودة، تكرار دالة، break خارج
  حلقة، `?` في دالة Int، حقل مفقود، استدعاء غير دالة، فهرسة/
  تكرار على Int، اختلاف أذرع match، حارس غير Bool) رُفضت
  كلها؛ ومجسات موجبة (نقل ثم إعادة إسناد، نقل في فرعي if/else)
  قُبلت وطابقت `yevc check`.
- الـcompiler ترجم `examples/hello.yev` و`fibonacci.yev`
  وملفات قبول 01–03؛ المخرجات `Hello, YEV` و`55` و`42` و`58`.
  ملفات قبول 04–06 و`ownership.yev` رُفضت برسائل النطاق الفرعي.
- برنامج نطاق فرعي شامل (gcd، حلقات، break/continue، أسبقية،
  قصر دائرة مع قسمة على صفر في الفرع الميت، تظليل، 6 وسائط،
  `INT_MIN`، طباعة نص بهروب) طابقت مخرجاته مخرجات نسخة `yevc`
  حرفيًا عدا طباعة Bool (`1`/`0` بدل `true`/`false`)، وكود
  الخروج 7 في الحالتين، عبر `cc -nostdlib -static` وعبر
  `as`+`ld` معًا.
- الفيض والقسمة على صفر وقت التشغيل: رسالة وخروج 101.

- الـcompiler بعد التوسيع (2026-12-25): ترجم أمثلة
  `hello`/`fibonacci`/`ownership` وملفات قبول 01–06 كلها،
  وطابقت المخرجات وكود الخروج نسخ Stage 0. الاختبار
  `tests/engines/selfhost_spec_check.py` يشغّل 15 برنامجًا
  موجبًا تفاضليًا ضد Stage 0 (String/List/struct/enum/match/
  Option/Result/تحكم/builtins ملفات وبيئة ووسائط وإدخال)،
  و4 برامج سالبة مرفوضة (نوع خاطئ، اسم مجهول، نمط مؤهل،
  Float خارج النطاق)، ثم نقطة الثبات: الـcompiler يترجم
  مصدره نفسه (~4500 سطر) في نحو 8 ثوانٍ، والنسخة الناتجة
  تترجم المصدر نفسه إلى Assembly مطابق حرفيًا (878484
  بايت)، وتترجم برنامج struct/enum وتشغّله بنجاح. كل
  الفحوص الـ28 ناجحة.
