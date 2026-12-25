# الاستضافة الذاتية (Self-hosting) — Stage 1

أربعة برامج مكتوبة بـYEV نفسها، تُبنى بالمترجم الحالي (Stage 0):

| الملف | ما يفعله |
|---|---|
| `lexer.yev` | محلل معجمي: يطبع توكن واحدًا في كل سطر `kind:text` |
| `parser.yev` | محلل قواعد لنحو اللغة كاملًا بما فيه موجات العمق: يقرأ ملف `.yev` ويطبع AST بصيغة S-expression ثابتة |
| `checker.yev` | فاحص دلالي: أسماء/أنواع أساسية/قابلية تعديل/شمولية match/ملكية مبسطة، ويرفض البرامج الخاطئة بأكواد `E1xx/E2xx/E3xx` |
| `compiler.yev` | مترجم لنطاق فرعي واسع (Int/Bool/String/List/struct/enum/match/Option/Result/عقود/مولّدات فورية) يولّد Assembly x86-64؛ يترجم مصدره نفسه بنقطة ثبات حرفية |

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
  `let (a, b) = ...`، أنماط `let`/`var` وفك بنية
  `let Point { x, .. } = p;`، و`let PAT = expr else { diverge };`
  (القابل للفشل يحتاج else متباعدة، وغير القابل يرفض else)،
  إسناد وإسناد مركب `+=` إلخ،
  `if/else/else if`، وسلاسل `if let PAT = e && cond && let PAT = e`
  (حتى 32 مقطعًا، وجملة وتعبيرًا مع `else if let`)، `while`،
  `while let` بسلاسل، `loop`، `for x in a..b` و`..=`
  و`for x in iterable`، تسميات حلقات `scan: while ...` مع
  `break scan;`/`continue scan;`، `return [expr];`، `break;`،
  `continue;`، جملة-تعبير، وتعبير أخير في الكتلة `(tail ...)`.
  حد 64 نمط `let` في الكتلة الواحدة كما في Stage 0.
- التعبيرات بأسبقية Rust نفسها: `||` ثم `&&` ثم `|` ثم `^` ثم
  `&` ثم `== !=` ثم `< <= > >=` ثم `<< >>` ثم `+ -` ثم
  `* / %` ثم الأحادي `- ! ~ & &mut` ثم الاستدعاء/الحقل/الفهرسة/
  `?`. و`match` بحراس `if` وأنماط Or وtuple وأنماطه السابقة
  (variant مع ربط أو `_`، wildcard، binding، حرفيات
  Int/String/Bool وسالب) وأنماط الموجة الثانية: مدى
  `1..=9`/`1..10`/`5..`/`..0`/`..=0` (مدى فارغ/عارٍ `..`
  مرفوض)، ربط `@` (`v @ 1..=9`، `q @ Point { x: 0, .. }`)،
  وأنماط بنية `Point { x, y: py, .. }` (`..` أخيرًا فقط)،
  إغلاقات `|x: Int| -> Int { ... }` و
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
`(or ...)`، `(tuple-pat ...)`، وصيغ الموجة الثانية:
`(range LO|_ HI|_ inclusive|exclusive)`، `(at NAME PATTERN)`،
`(struct-pat NAME (field NAME PATTERN)... [(rest)])`،
`(if-let (chain SEG...) THEN [ELSE])`،
`(while-let (chain SEG...) BLOCK)`،
`(if-let-expr (chain SEG...) THEN ELSE)` حيث مقطع السلسلة
`(let-pat PATTERN EXPR)` أو `(cond EXPR)`،
`(let-pat PATTERN EXPR)` / `(var-pat ...)` /
`(let-pat-else PATTERN EXPR BLOCK)` / `(var-pat-else ...)`،
`(label NAME STMT)`، `(break NAME)` / `(continue NAME)`).
مثال:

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
  `checker.yev` نفسه (~6500 سطر) ينجح (موثق في اختبار
  الموجة الثانية أدناه)، لكن الذاكرة تنمو مع حجم الملف
  (تسريب arena في runtime) فالملفات الأكبر بكثير قد تنفد
  ذاكرتها.
- scrutinee سلسلة let بخط أنابيب `|>` غير مدعوم هنا ولا في
  checker/compiler الذاتيين (Stage 0 يقبله).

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
  والحرفيات، ولـInt بتغطية فترات حرفيات/مدى (نهايات مفتوحة
  وحد أعلى حصري)، مع `@`/بنية كاملة كتغطية شاملة؛ الأذرع
  المحروسة لا تُحسب تغطية.
- أنماط الموجة الثانية دلاليًا: مدى على غير Int ومدى فارغ
  (E102)، نمط بنية على نوع خاطئ/حقول مفقودة بلا `..` (E102)،
  حقل مجهول (E101)، حقل مكرر و`..` غير أخير (E002)، ربط مكرر
  داخل النمط (E101)، بدائل Or يجب أن تربط الأسماء/الأنواع
  نفسها، أنماط tuple على غير tuple (E102)، وبنى عامة
  `Box<Int>` مع استبدال نوع الحقل. المطابقة عبر استعارة
  `&T` تفك النوع، وربط قيمة غير Copy من scrutinee مستعار
  خطأ E201 (Copy مسموح).
- `if let`/`while let` بسلاسل (حتى 32 مقطعًا): الربطات مرئية
  في المقاطع اللاحقة والجسم لا في else، ونمط ربط/wildcard
  عارٍ مرفوض، و`while let` على متغير غير Copy عارٍ مرفوض
  E201 لأن scrutinee يعاد تقييمه كل دورة. نمط `let`/`var`
  و`let...else`: الربطات تهرب لبقية الكتلة، غير مرئية في
  else، و`var` يجعلها قابلة للتعديل، وelse يجب أن تتباعد
  (return/break/continue/panic/exit أو if/match/block كل
  فروعها متباعدة)، وحد 64 نمط let في الكتلة.
- تسميات الحلقات: تكرار تسمية محيطة أو تسمية مجهولة E101،
  و`break`/`continue` بلا تسمية خارج حلقة E002، والتسميات
  لا تعبر حدود الإغلاقات.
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
  لمشاركته دون استيراد `main` الخاص به)؛ الملف ~6500 سطر.
  يفحص مصدره نفسه ومصدر `compiler.yev` بنجاح (اختبار الموجة
  الثانية)، لكن ذاكرته تنمو مع حجم الملف؛ ملفات أكبر بكثير
  من ~230KB قد تنفد ذاكرتها (OOM نظيف برسالة، كود 101).
- قد يقبل بعض ما يرفضه Stage 0 في زوايا دقيقة (فحص تدريجي)؛
  مثال معروف: `let...else` بفرع else فيه `if` أحد فرعيه
  `panic(...)` يقبله هنا ويرفضه Stage 0 لاختلاف نوع الإرجاع.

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
- جمل وتحكم: `let`/`var` بتعليق اختياري وتظليل، أنماط
  `let`/`var` (فك بنية، `@`، مدى) و`let...else` مع تحقق
  قابلية الفشل وتباعد else وحد 64 في الكتلة، إسناد ومركب
  `+= -= *= /= %=` لمتغيرات وحقول وعناصر قوائم، `if/else`
  جملة وتعبيرًا، `if let` بسلاسل جملة وتعبيرًا مع
  `else if let`، `while`/`while let` بسلاسل/`loop`/
  `for i in a..b` و`..=`،
  `for x in list`، `for b in string` (بايتات Int كما في
  Stage 0)، تسميات حلقات مع `break label;`/`continue label;`
  (مجهولة/مكررة مرفوضة)، `return`/`break`/`continue` (بما
  فيها داخل match/if تعبيرية داخل حلقة)، وكتل بقيمة أخيرة.
- `match` تعبيرًا وجملة: أنماط variant مع ربط، wildcard، ربط
  للقيمة كاملة، حرفيات Int/Bool/String (بما فيها Int سالب)،
  أنماط مدى (مفتوحة/شاملة/حصرية، حدود سالبة وكبيرة، مدى
  فارغ أو على غير Int مرفوض)، ربط `@`، أنماط بنية متداخلة
  مع إعادة تسمية و`..` (حقول مفقودة/مجهولة/مكررة أو نوع
  scrutinee خاطئ مرفوضة)، أنماط Or (البدائل تربط الأسماء/
  الأنواع نفسها)، حراس `if`. الأنماط المؤهلة `Enum::Variant`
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
  فقط، بلا libc، مخصّص bump على mmap بحجم 1GiB افتراضيًا لا يحرّر؛ رُفع من 256MiB لأن فحص/ترجمة مصادر selfhost نفسها (~260KB) تجاوزها، والصفحات المقيمة هي الملموسة فقط).
  تمثيل القيم خاص بهذا المترجم وليس ABI 0: كل قيمة خانة 8
  بايتات، String مؤشر `[len][bytes]`، List خلية إلى
  `[len][cap][elems]`، enum/Option/Result مؤشر
  `[tag][payload...]`، struct مؤشر لخانات الحقول.

ما لا يدعمه، بصراحة: Float، closures، generics للمستخدم،
`impl`/`trait`/`interface`/`class` وطرق أنواع المستخدم،
tuples وأنماط tuple (فك tuple بـ`let` مرفوض هنا رغم قبول
parser/checker/Stage 0 له)، imports، spawn/channels، TCP
builtins، type aliases، مساواة مركبة، والمزايا المعتمدة على
خيوط runtime: `lazy generator`/`Generator<T>` و`actor`
و`CancelToken` و`async` — تُرفض برسالة نطاق فرعي واضحة
(parser/checker يفهمانها دلاليًا؛ انظر الموجة الثالثة). وحدود داخل النطاق:

- بدائل Or التي تربط الاسم نفسه من مواضع مختلفة في
  scrutinee (مثل `Point { x: v, y: _ } | Point { x: _, y: v }`)
  مرفوضة هنا كخارج نطاق، رغم قبول Stage 0 وchecker لها.
- scrutinee سلسلة let بخط أنابيب `|>` غير مدعوم، وبناء
  `Option::Some(...)` في scrutinee بلا نوع متوقع قد يحتاج
  متغيرًا معلّق النوع أولًا (استدلال النوع المتوقع محدود).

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

## نتائج الموجة الثالثة: عقود ومولّدات فورية، وتكافؤ lazy/actor/إلغاء (2026-12-25)

معيار الاكتمال المعلن قبل التنفيذ: العقود
(`requires`/`ensures`/`old()`/`result`) والمولّدات الفورية
(`generator fn`/`yield`/`yield from`) مكتملة في الأدوات
الثلاث بنفس دلالات Stage 0 (بما فيها رسائل ذعر انتهاك
العقد حرفيًا بمواضعها، وفحص `ensures` على كل مخرج بما فيه
انتشار `?`)؛ و`lazy generator` و`actor` والإلغاء التعاوني
(`CancelToken`) مفهومة قواعديًا ودلاليًا في parser/checker
بتكافؤ قبول/رفض مع Stage 0، ومرفوضة في compiler برسالة
نطاق فرعي واضحة لأن تنفيذها يحتاج خيوط runtime لا يملكها
النطاق الفرعي بعد. الاختبار
`tests/selfhost3/test_selfhost3.py` (ويشغّله
`scripts/check_selfhost3.py`) تفاضلي ضد Stage 0: النتيجة
الفعلية **213/213 فحصًا ناجحًا** في نحو 30 ثانية، منها:

- parser: صيغ `(generator-fn ...)` و`(lazy-generator-fn ...)`
  و`(actor ...)` وبنود `(requires ...)`/`(ensures ...)` و
  `(yield ...)`/`(yield-from ...)`، و12 حالة رفض قواعدي
  مطابقة لـStage 0 (عقود على lazy/actor/trait-impl، `old()`
  في requires، تعارض معامل `result`، yield خارج مولّد،
  قيمة إرجاع/ذيل في مولّد، actor عام، handler بلا self،
  أسماء handler محجوزة).
- checker: 13 برنامجًا صحيحًا و21 خاطئًا تفاضليًا: عقود
  (old/result/نوع البند/نقل معامل في ensures)، مولّدات
  فورية وكسولة (نوع yield، yield-from Copy/Generator، نقل
  Generator، `next` على قيمة ثابتة، معامل مستعار في lazy،
  إعادة تعريف طرق Generator/CancelToken)، actors (tell/ask/
  spawn/stop/حالة نهائية، قراءة حقل عبر المقبض، معاملات
  مستعارة، أسماء محجوزة)، إلغاء (`cancel_token`/
  `sleep_cancellable`/`spawn_cancellable` وقنوات قابلة
  للإلغاء).
- compiler: 21 برنامجًا صحيحًا يطابق Stage 0 في stdout
  وstderr وكود الخروج حرفيًا (عقود منتهكة وغير منتهكة،
  `old()` متداخل، ensures على مخرج `?`، مولّدات بعقود و
  yield-from وخروج مبكر)، و11 مرفوضًا من الطرفين، و7
  رفض نطاق فرعي صريح (lazy/actor/CancelToken/async وأنواعها).
- مثال مطوّر خارجي `examples/contracts_generators.yev`
  يعمل عبر الأدوات الأربع بالمخرجات نفسها.
- انحدار: parser يحلل ملفات selfhost الأربعة وchecker
  يقبلها كلها، وcompiler يطابق Stage 0 في hello/fibonacci.
- نقطة الثبات: الـcompiler الذاتي يترجم `compiler.yev`
  إلى Assembly، والنسخة الناتجة تترجم المصدر نفسه إلى
  Assembly **مطابق حرفيًا (1212923 بايت)**، ثم تترجم
  برنامج عقود/مولّدات وتشغّله بنجاح.

حدود باقية بصراحة: تنفيذ lazy/actor/إلغاء/async في
compiler الذاتي (خيوط runtime)، وasync/await/defer/select/
guard في parser/checker الذاتيين، إضافة لقائمة
«ما لا يدعمه» أعلاه.

## نتائج الموجة الثانية: أنماط مدى/@/بنية/if-let/while-let/let-else (2026-12-25)

الاختبار `tests/auto2_selfhost/test_auto2_selfhost.py` يبني
الأدوات الأربع بـStage 0 ثم يفحص تفاضليًا ضد Stage 0 نفسه:
برامج صحيحة يجب أن تُفحص/تُبنى/تعمل بالمخرجات وكود الخروج
نفسهما، وخاطئة يجب أن يرفضها الطرفان. النتيجة الفعلية:
**277/277 فحصًا ناجحًا** في نحو 18 ثانية، منها:

- lexer: توكنات `@` و`..=` و`..`.
- parser: صيغ AST الجديدة كلها، ثبات صيغ قديمة، و9 حالات
  رفض قواعدي مطابقة لـStage 0 (let قابل للفشل بلا else، مدى
  `..` عارٍ، `if let` بربط عارٍ، else غير متباعدة، تسمية على
  if، `..` غير أخير في نمط بنية، وغيرها).
- checker: 12 برنامجًا صحيحًا و20 خاطئًا تفاضليًا (شمولية
  مدى وفجواتها، مدى على String/فارغ، ربط مكرر، بدائل Or،
  حقول بنية، رؤية ربطات else، نقل while-let، استعارة
  Copy/غير Copy، بنية عامة، تسميات) إضافة لحدّي 32 مقطع
  سلسلة و64 نمط let.
- compiler: 17 برنامجًا صحيحًا يُبنى بـStage 0 وبالذاتي
  وتطابق مخرجاته وكود خروجه (حدود مدى سالبة/مفتوحة/كبيرة،
  `@` مع حارس وبنية، بنية متداخلة، Or مع مدى، سلاسل if-let،
  if-let تعبيرًا، while-let مع `pop` وتسمية، let-else بمسارين،
  فك بنية var، حلقات متداخلة بتسميات، سلسلة 32 مقطعًا)،
  و13 برنامجًا خاطئًا مرفوضًا من الطرفين، وحالتا خارج-نطاق
  صريحتان (Or بمواضع ربط مختلفة، نمط tuple)، وmatch غير
  شامل يرفضه Stage 0 ويذعر وقت التشغيل هنا (101).
- انحدار: parser يحلل ملفات selfhost الأربعة وchecker يقبلها
  كلها (بما فيها مصدراهما)، وcompiler يطابق Stage 0 في
  `hello`/`fibonacci`.
- نقطة الثبات: الـcompiler الذاتي يترجم `compiler.yev`
  (~5600 سطر) إلى Assembly، والنسخة الناتجة تترجم المصدر
  نفسه إلى Assembly **مطابق حرفيًا (1049067 بايت)**، ثم
  تترجم برنامج أنماط جديدة وتشغّله بنجاح.

## نتائج تشغيل حقيقية سابقة (2026-12-25)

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
