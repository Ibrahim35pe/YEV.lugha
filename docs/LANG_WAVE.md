# YEV — موجة تعميق اللغة: مولّدات كسولة وActors وإلغاء تعاوني (2026-12-25)

ثلاث ميزات لغوية جديدة في المترجم Stage 0، إضافات فقط (الـgenerator
المبكر `generator fn` الذي يرجع `List<T>` باقٍ كما هو). التحقق:
`python3 scripts/check_lang_wave.py` — 60 فحصًا (برامج تُبنى وتُشغَّل
native بخيوط حقيقية، ورفض بتشخيصات، وpanic متوقع)، كلها بمهلة زمنية
حتى يفشل أي تعليق بدل أن يعلّق الفحص. هذه الموجة تنقل بنودًا داخل
فصول جزئية؛ **لا فصل من فصول الوثيقة الـ31 اكتمل** بمعناها الكامل.

## 1. مولّدات كسولة — `lazy generator fn` و`Generator<T>`

```yev
lazy generator fn naturals() -> Int {
    var i = 0;
    loop { yield i; i += 1; }
}

fn main() -> Int {
    let first5 = naturals().take(5);   // مولّد لا نهائي، يعمل
    var g = naturals();
    match g.next() { Some(v) => println(v), None => println(0 - 1) };
    println(g.close());                // true، ثم false بعدها
    for x in naturals() {
        if x >= 3 { break; }           // break يغلق المنتج وينظّف
        println(x);
    }
    return 0;
}
```

- الإعلان `lazy generator fn f(...) -> T` يرجع `Generator<T>`.
  `yield v;` ينتج قيمة واحدة؛ `return;` ينهي مبكرًا؛ `return v;`
  وذيل بقيمة خطأ E002. `yield from other;` يفوّض لمولّد آخر (أو
  `List` عناصرها Copy) قيمةً قيمة، وإغلاق الخارجي يغلق الداخلي.
- طرق `Generator<T>`: `next() -> Option<T>` (يلزم `var` أو
  `&mut Generator<T>`)، `take(n) -> List<T>` و`collect() -> List<T>`
  (تستهلكان المولّد)، `close() -> Bool` (idempotent)،
  `is_closed() -> Bool`. `for x in gen` يستهلكه ويسمح بعناصر غير
  Copy مثل `String`. يمكن إضافة طرق بـ`impl Generator`، لكن الطرق
  المدمجة لا تُعاد تعريفها.
- التنظيف مضمون على المسارات الحقيقية ومختبَر: `break` (بما فيه
  labeled break لحلقة خارجية)، `return`، خروج `?`، نهاية النطاق
  (drop)، وإعادة إسناد متغير محلي — كلها تغلق المنتج وتنتظره
  (`join`)، فتعمل `defer`ات المنتج قبل أن يكمل المستهلك.
- يدعم: دوال generic، وسائط افتراضية، طرقًا بـ`self: Self`،
  والتعريف في ملف مستورَد.
- **الحد بصراحة**: المنتج يعمل على خيط OS خاص بقناة سعة 1، ليس
  coroutine بلا مكدس. قد يتقدم بقيمة واحدة مخزنة، وآثاره الجانبية
  تحدث بالتزامن مع المستهلك. الإغلاق تعاوني: إن كان المنتج محظورًا
  خارج `yield` (استقبال قناة، نوم، حساب طويل) انتظر الإغلاق حتى
  يصل إلى `yield` أو يرجع؛ لا إيقاف قسري. مولّد محفوظ داخل حقل
  struct أو عنصر قائمة أو التقاط closure لا يُغلق تلقائيًا عند
  drop الحاوية (drop سطحي) — يلزم `close`/`take`/`collect`/`for`
  صريح. لا عقود `requires`/`ensures` ولا وسائط/مستقبِل مقترض ولا
  `async` على المولّد الكسول (رفض واضح E002).

## 2. Actors بصناديق بريد مكتوبة الأنواع — `actor`

```yev
actor Counter {
    count: Int,
    fn inc(self: &mut Self, by: Int) -> Unit { self.count += by; }
    fn get(self: &Self) -> Int { return self.count; }
}

fn main() -> Int {
    let (counter, done) = Counter::spawn(16, 0);
    counter.inc(2);              // tell: Bool = أُدرج في الصندوق؟
    println(counter.get());      // ask: Int، ينتظر الرد
    println(counter.stop());     // إغلاق رشيق: يفرّغ المدرج أولًا
    println(done.join().count);  // الحالة النهائية
    return 0;
}
```

- الحقول حالة محصورة في خيط الـactor؛ لا تُلمس إلا داخل المعالجات
  (`self: &Self` للقراءة، `self: &mut Self` للتعديل). استدعاء
  `self.other()` داخل معالج استدعاء مباشر متزامن على خيط الـactor،
  لا رسالة — فلا deadlock بسؤال النفس.
- معالج يرجع `Unit` = رسالة tell: طريقة المقبض ترجع `Bool`
  (أُدرجت/الـactor متوقف فتُسقَط الحمولة)، وتحظر عند امتلاء الصندوق
  المحدود (backpressure). معالج يرجع `T` = ask: ترجع `T` وتنتظر
  الرد؛ سؤال Actor متوقف panic برسالة تسمّي الـactor والطريقة، لأن
  نوع الرجوع المعلن لا مكان فيه لـ«لا جواب». Ask أُدرج قبل `stop`
  يُجاب عنه (تفريغ رشيق).
- `Name::spawn(capacity, initial_fields...)` يرجع
  `(Name, Task<State>)`؛ المقبض Copy كمرجع Actor (النسخ تشارك
  الصندوق، و`stop` من أي نسخة يوقف للجميع). طرق مولّدة: `stop`،
  `is_stopped`، `mailbox_len`، `mailbox_capacity` (أسماء محجوزة
  للمعالجات). الرسائل تُعالج واحدة واحدة بترتيب الإدراج؛ منتجون
  متعددون عبر نسخ المقبض مختبَرون (4×250 زيادة بلا فقد).
- **الحدود بصراحة**: لا generic actors، لا معالجات
  async/generator/عقود/خصائص/annotations، لا وسائط مقترضة في
  الرسائل، لا إشراف/إعادة تشغيل (supervision). Panic داخل معالج
  ينهي العملية كأي panic حاليًا. معالج محظور للأبد يحظر الـactor و
  `join`؛ `stop` يفرّغ ولا يقاطع. نوع الحالة النهائية مولّد
  (`$Name$State`): يُستنتج وتُقرأ حقوله، لكن لا يُكتب في annotation.

## 3. إلغاء تعاوني — `CancelToken`

```yev
fn main() -> Int {
    let token = cancel_token();
    let ch: Channel<Int> = channel(1);
    let task = spawn_cancellable(token, || -> Int {
        defer { println("cleaned"); }
        match ch.recv_cancellable(token) {
            Some(v) => { return v; },
            None => { return 0 - 1; }
        };
    });
    sleep_ms(50);
    token.cancel();
    match task.join() {
        Some(v) => println(v),
        None => println("cancelled")
    };
    return 0;
}
```

- `cancel_token() -> CancelToken`؛ المقبض Copy ويشارك الحالة.
  `cancel() -> Bool` (true مرة واحدة)، `is_cancelled() -> Bool`.
  يمكن إضافة طرق بـ`impl CancelToken`.
- `ch.recv_cancellable(token) -> Option<T>`: قيمة مدرجة تفوز على
  إلغاء لوحظ بعدها وتُفرَّغ؛ وإلا الإلغاء أو الإغلاق المفرَّغ يرجع
  `None` (ميّز بـ`token.is_cancelled()`).
- `ch.send_cancellable(token, v) -> Result<Unit, T>`: إلغاء مسبق لا
  يُدرج شيئًا؛ الإلغاء/الإغلاق أثناء الحظر يرجع `Err(v)` محافظًا
  على الملكية.
- `sleep_cancellable(token, ms) -> Bool`: true إن اكتمل النوم،
  false إن قطعه الإلغاء (وملغى مسبقًا يرجع false حتى عند `ms <= 0`).
- `spawn_cancellable(token, closure) -> Task<Option<T>>`: إن كان
  ملغى قبل بدء الجسم لا يعمل الجسم و`join` يرجع `None`؛ وإن أُلغي
  بحلول رجوع الجسم تُسقَط النتيجة ويرجع `None`؛ وإلا `Some(result)`.
  الجسم يفحص الرمز أو يستخدم العمليات القابلة للإلغاء ويرجع مبكرًا
  فتعمل `defer`اته — هذا هو ضمان التنظيف، ومختبَر أثناء استقبال
  محظور ونوم طويل وحلقة فحص.
- **الحد بصراحة**: تعاوني فقط، لا إيقاف قسري لخيط يتجاهل الرمز.
  العمليات المحظورة تفحص كل 1ms (polling كـ`select`)، لا إيقاظ
  futex فوري — زمن استجابة بحدود ميلي ثانية وكلفة CPU صغيرة.

## التحقق

- `cargo test` 53/53، `cargo clippy -- -D warnings` نظيف،
  `cargo fmt --check` نظيف. (`cargo clippy --all-targets` يفشل في
  `src/main.rs` بخطأ `items after a test module` سابق لهذه الموجة
  ولم يُلمس ملفه.)
- `scripts/check_lang_wave.py`: 60 فحصًا، منها برنامج مجمّع
  (actor+generator+cancel) مبني بـ`--opt` ومشغَّل native، وإصدار
  `emit-asm-aarch64` له (إصدار فقط؛ لا تشغيل على جهاز AArch64).
- فحوص موجودة أعيد تشغيلها ونجحت: `check_deepen`، `check_auto`،
  `check_auto2` (فيه selfhost بنقطة الثبات)، `check_deep`،
  `check_m0`، `check_quality`. `check_spec` يفشل لغياب ثنائي
  `studio/target/debug/yev-studio` في هذه النسخة — غير مرتبط
  بهذه الموجة.
- أدوات selfhost (`selfhost/*.yev`) **متأخرة** عن هذه الصيغ: لا
  تفهم `actor`/`lazy generator`/`yield from` ولا builtins الإلغاء؛
  لم تُحدَّث لأن تحديثها ليس تافهًا. `yevc fmt` يطبع الصورة
  الموسّعة للـactor والمولّد الكسول (بأسماء `$` الداخلية) كالعقود
  والخصائص قبلها؛ `yevc doc` يعرض التوقيعات العامة نظيفة. LSP
  يعرف الكلمات والـbuiltins الجديدة في الإكمال.
- الأنواع العددية الموسعة (sized ints/floats بحساب مفحوص) لم
  تُنفَّذ في هذه الموجة: لم تكن قابلة للإغلاق النظيف ضمنها،
  فاختيرت الميزات الثلاث المتصلة أعلاه بعمق بدل عدد أكبر سطحي.
