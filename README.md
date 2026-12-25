<p align="center">
  <img src="docs/assets/yev-logo.png" alt="YEV — لغة برمجة مستقلة" width="760">
</p>

<p align="center">
  <strong>لغة برمجة مستقلة بذاتها — قواعدها ومترجمها ومكتباتها ومحركاتها وأدواتها كلها ملكها،
  وتُترجم مسبقًا (AOT) إلى كود آلة أصلي.</strong>
</p>

<p align="center">
  <code>AOT native</code> · <code>x86-64 + AArch64</code> · <code>ownership, no mandatory GC</code> ·
  <code>no default null</code> · <code>91 std units in YEV</code> · <code>105 locales</code> ·
  <code>498 IANA zones</code> · <code>self-hosting</code> · <code>Arabic RTL first</code>
</p>

<p align="center">
  <a href="#اللغة">اللغة</a> ·
  <a href="#المترجم-والأدوات">المترجم والأدوات</a> ·
  <a href="#المكتبة-القياسية">المكتبة القياسية</a> ·
  <a href="#المحركات">المحركات</a> ·
  <a href="#الحزم-والسجل">الحزم</a> ·
  <a href="#الاستوديو-وlsp">الاستوديو</a> ·
  <a href="#الهاتف">الهاتف</a> ·
  <a href="#العربية-والتوطين">العربية والتوطين</a> ·
  <a href="#البدء-السريع">البدء السريع</a> ·
  <a href="#english">English</a>
</p>

YEV ليست واجهة فوق لغة أخرى، ولا يُفرض على المطوّر كتابة أي لغة أخرى داخل
مشروع YEV. لها قواعدها الخاصة، ومترجمها، وتمثيلها الوسيط **YIR**، ومولّدات
كود **x86-64** و**AArch64**، ومجمّعها ورابط **ELF** الخاصان بها، و**ABI**
خاصة، ومكتبة قياسية من **91 وحدة مكتوبة بلغة YEV نفسها**، ومحركات تطبيقات،
ومدير حزم وسجل موقّع، واستوديو عربي RTL، ومترجم مكتوب بـYEV يترجم مصدره
بنقطة ثبات حرفية (byte-identical fixed point).

الناتج ملف تنفيذي أصلي ثابت (static) بلا libc وبلا أدوات لغة أخرى في مسار
البناء:

<p align="center">
  <img src="docs/assets/terminal-hello.png" alt="بناء وتشغيل hello.yev" width="860">
</p>

```yev
fn main() -> Int {
    println("Hello, YEV");
    return 0;
}
```

## اللغة

<p align="center">
  <img src="docs/assets/features.png" alt="اللغة في لمحة" width="920">
</p>

### الملكية والاستعارة — Ownership & borrowing

أمان ذاكرة يُفحص وقت الترجمة: مالك واحد، واستعارات `&` و`&mut`، بلا جامع
قمامة إلزامي وبلا توقفات مفاجئة. النصوص العربية جزء طبيعي من اللغة،
وسلاسل f-string تدمج القيم مباشرة.


```yev
fn greet(name: &String) -> String {
    return f"أهلًا {name}، مرحبًا بك في YEV";
}

fn main() -> Int {
    let owner: String = "إبراهيم";
    println(greet(&owner));       // borrow: owner stays usable
    var scores: List<Int> = [90, 85];
    scores.push(100);             // owned, mutable, no GC pause
    println(f"{owner}: {scores.len()} scores, top={scores[2]}");
    return 0;
}
```

```text
أهلًا إبراهيم، مرحبًا بك في YEV
إبراهيم: 3 scores, top=100
```

### لا null افتراضيًا — Pattern matching, Option & Result

الغياب والخطأ قيم صريحة في نظام الأنواع: `Option<T>` و`Result<T, E>`
وتعدادات تحمل بيانات، ومطابقة أنماط شاملة يتحقق المترجم من اكتمالها.


```yev
enum Shape {
    Circle(Int),
    Rect(Int, Int),
    Point
}

fn area(s: &Shape) -> Int {
    return match s {
        Circle(r) => 3 * r * r,
        Rect(w, h) => w * h,
        Point => 0
    };
}

fn parse_port(text: &String) -> Result<Int, String> {
    if text.len() == 0 {
        return Result::Err("empty port");
    }
    return Result::Ok(8080);
}

fn main() -> Int {
    println(area(&Shape::Circle(10)));
    println(area(&Shape::Rect(6, 7)));
    match parse_port(&"8080") {
        Ok(port) => println(f"listening on {port}"),
        Err(msg) => println(msg)
    };
    let nickname: Option<String> = Option::None;   // no null, ever
    match nickname {
        Some(n) => println(n),
        None => println("no nickname — and no null")
    };
    return 0;
}
```

```text
300
42
listening on 8080
no nickname — and no null
```

### العموميات والإغلاقات والـtraits — Generics & closures

بنى وتعدادات ودوال عامة `<T>` بقيود traits، وإغلاقات مكتوبة الأنواع
تُمرَّر وتُخزَّن كقيم.


```yev
struct Box<T> {
    value: T
}

impl Box {
    fn map_int(self: Self, f: fn(T) -> Int) -> Int {
        return f(self.value);
    }
}

fn apply_twice(f: fn(Int) -> Int, x: Int) -> Int {
    return f(f(x));
}

fn main() -> Int {
    let boxed = Box { value: 21 };
    println(boxed.map_int(|v: Int| -> Int { return v * 2; }));
    let add_three = |n: Int| -> Int { return n + 3; };
    println(apply_twice(add_three, 10));
    let words: List<String> = ["yev", "native", "fast"];
    println(words[1].len());
    return 0;
}
```

```text
42
16
6
```

### الوراثة — Inheritance

وراثة مفردة `extends` مع `implements` للواجهات، و`abstract` و`final`
و`sealed`، ورؤية `pub`/`protected`/`private`، وإرسال ديناميكي و`super`،
وقيم افتراضية للحقول، وتحويل نازل مفحوص `downcast`/`is_a`/`class_name`.


```yev
abstract class Animal {
    protected name: String,
    abstract fn sound(self: &Self) -> String;
    pub fn introduce(self: &Self) -> String {
        return f"{self.name} says {self.sound()}";
    }
}

final class Cat extends Animal {
    pub fn new(name: String) -> Cat {
        return Cat { name: name };
    }
    override fn sound(self: &Self) -> String {
        return "meow";
    }
}

fn main() -> Int {
    let cat = Cat::new("بسّوس");
    println(cat.introduce());
    let pet: Animal = Cat::new("لولو");
    println(class_name(&pet));
    println(pet.introduce());
    return 0;
}
```

```text
بسّوس says meow
Cat
لولو says meow
```

### غير المتزامن والقنوات — Async, channels & select

`async fn` و`await` بأنواع صارمة، ومهام `spawn`، وقنوات محدودة
`Channel<T>` بضغط خلفي (backpressure)، و`select` بمهلات، وإلغاء تعاوني
`CancelToken`، و`defer` و`guard`.


```yev
async fn price(item: String) -> Int {
    sleep_ms(20);
    return item.len() * 100;
}

async fn main() -> Int {
    let a: Task<Int> = price("keyboard");
    let b: Task<Int> = price("mouse");
    println(await a + await b);          // both ran concurrently

    let pipe: Channel<String> = channel(4);
    let producer: Task<Int> = spawn(|| -> Int {
        pipe.send("order-42 ready");
        pipe.close();
        return 1;
    });
    match pipe.recv() {
        Some(msg) => println(msg),
        None => println("closed")
    };
    println(await producer);
    return 0;
}
```

```text
1300
order-42 ready
1
```

### الممثلون والإشراف — Actors & supervision

`actor` بصندوق بريد مكتوب الأنواع: رسائل tell وأسئلة ask وإغلاق رشيق
يفرّغ المُدرج أولًا. وفوقها ممثلون عامّون `actor Store<T>` وأشجار إشراف
تعيد تشغيل الممثل بعد عطل مع بقاء رسائله، وتزامن مهيكل `TaskScope<T>`
في `std/supervision.yev` — انظر `examples/supervision.yev`.


```yev
actor Counter {
    count: Int,
    fn add(self: &mut Self, n: Int) -> Unit {
        self.count += n;
    }
    fn total(self: &Self) -> Int {
        return self.count;
    }
}

fn main() -> Int {
    let (counter, done) = Counter::spawn(16, 0);
    counter.add(40);
    counter.add(2);
    println(counter.total());
    counter.stop();
    println(done.join().count);
    return 0;
}
```

```text
42
42
```

### العقود والمولّدات — Contracts & generators

عقود وقت تشغيل كاملة: `requires` و`ensures` مع `old(...)` و`result`،
وثوابت فئات وحلقات ووراثة عقود ومستويات فحص. ومولّدات فورية وكسولة
`lazy generator fn` ترجع `Generator<T>` — سلاسل لا نهائية مع `take`
وتنظيف مضمون و`yield from`.


```yev
fn withdraw(balance: Int, amount: Int) -> Int
    requires amount > 0
    requires amount <= balance
    ensures result == old(balance) - amount
    ensures result >= 0
{
    return balance - amount;
}

lazy generator fn naturals() -> Int {
    var n = 1;
    while true {
        yield n;
        n += 1;
    }
}

fn main() -> Int {
    println(withdraw(100, 30));
    var sum = 0;
    var seen = 0;
    for v in naturals() {
        if seen >= 5 { break; }
        sum += v;
        seen += 1;
    }
    println(sum);
    return 0;
}
```

```text
70
15
```

### الماكرو والـderive والانعكاس — Macros, derive & reflection

ماكرو صحي (hygienic) `macro`، و`@derive(Debug, Eq, Clone, Default)`،
وانعكاس وقت الترجمة: `field_names!` و`variant_names!` و`type_name!`.


```yev
macro twice(x) => x + x;

@derive(Debug, Eq, Clone, Default)
struct User {
    name: String,
    age: Int,
    tags: List<String>
}

fn main() -> Int {
    let u = User { name: "ibrahim", age: 30, tags: ["yev"] };
    println(u.debug());
    println(twice!(21));
    println(field_names!(User)[0]);
    println(type_name!(User));
    println(User::default().debug());
    return 0;
}
```

```text
User { name: ibrahim, age: 30, tags: [yev] }
42
name
User
User { name: , age: 0, tags: [] }
```

### الأنواع العددية — Numeric types

`Int8/16/32/Int` و`Byte/UInt16/32/64` و`Float32/Float` و`Char`،
بحرفيات بلاحقة (`40i32`، `1.5f32`، `'é'`)، وحساب مفحوص، وتحويلات
صريحة مفحوصة، وطرق `wrapping_*`/`saturating_*`/`checked_*` وثوابت
`MIN`/`MAX`. الفيض لا يمر صامتًا أبدًا.


```yev
fn main() -> Int {
    let price: Int32 = 40i32;
    let tax: Int32 = 2i32;
    println(price + tax);
    println(UInt64::MAX);
    println(1.5f32 + 2.25f32);
    println(200u8.wrapping_add(100u8));
    match 200u8.checked_add(100u8) {
        Some(v) => println(v),
        None => println("overflow, caught — not silent")
    };
    return 0;
}
```

```text
42
18446744073709551615
3.75
44
overflow, caught — not silent
```

وإلى جانب ذلك: مطابقة أنماط كاملة (مدى و`@` وبنية وif-let وwhile-let
وlet-else)، وسائط مسماة وقيم افتراضية، وخصائص annotations، وpipeline،
وlabels، وتشخيصات أخطاء بأكواد ثابتة ومواضع دقيقة.

## المترجم والأدوات

<p align="center">
  <img src="docs/assets/architecture.png" alt="خريطة YEV" width="920">
</p>

| المكوّن | ما يفعله |
|---|---|
| `yevc` | المترجم والأداة الموحّدة: `check` و`build` و`run` و`test` و`fmt` و`lint` و`doc` و`debug` و`bench` و`profile` و`trace` و`disasm` و`emit-yir` و`emit-asm` و`emit-asm-aarch64` |
| الواجهة الأمامية | Lexer وParser وChecker: أسماء وأنواع وملكية واستعارة وشمولية `match`، بتشخيصات مجمّدة الأكواد |
| YIR | التمثيل الوسيط الخاص بـYEV مع مدقّق ومحسّن `--opt` (inlining وإحصاءات `--opt-stats`) |
| مولّدات الكود | x86-64 وAArch64، ووقت تشغيل syscall-only بلا libc |
| المجمّع والرابط | مجمّع ورابط ELF خاصان بـYEV؛ الناتج ملف تنفيذي ثابت، مع جدول رموز وخريطة تصحيح `--debug-map` وABI مجمّدة |
| المصحح | نقاط توقف سطر وشرطية، وقيم محلية حقيقية، وwatchpoints (`yevc debug`) |
| المنسّق | `yevc fmt` يطبع اللغة كاملة بما فيها الماكرو و`@derive` والانعكاس والعقود والممثلون |
| المترجم الذاتي | Lexer وParser وChecker وCompiler مكتوبة بـYEV نفسها في `selfhost/`؛ المترجم الذاتي يترجم مصدره بنقطة ثبات حرفية، وينفّذ الوراثة والإغلاقات والعموميات وasync والممثلين |

<p align="center">
  <img src="docs/assets/terminal-yevc.png" alt="yevc --help" width="860">
</p>

## المكتبة القياسية

**91 وحدة في `std/`، كلها مكتوبة بلغة YEV نفسها** — من TLS وQUIC
وHTTP/2 إلى SQLite وفك JPEG والتوطين. مكونات مغلقة بمعيار الاكتمال
الكامل ضد المواصفة: `collections` و`time` و`data` و`localization`
(و`math` و`core` مكتملتان عدا إثبات الجهاز) — الأدلة في
`docs/closure-*.md`.

<p align="center">
  <img src="docs/assets/std-map.png" alt="خريطة المكتبة القياسية" width="920">
</p>

البيانات والتعبيرات النمطية كما يستخدمها مطوّر من الخارج:


```yev
import "../std/json.yev";
import "../std/regex.yev";

fn main() -> Int {
    let doc = "{\"city\": \"القاهرة\", \"orders\": 42}";
    println(json_get_string(&doc, &"city"));
    println(json_get_int(&doc, &"orders"));
    println(regex_match_str(&"^yev-[0-9]+$", &"yev-2026"));
    match json_parse(&"[1, 2, 3]") {
        Ok(value) => println(json_stringify(&value)),
        Err(msg) => println(msg)
    };
    return 0;
}
```

```text
القاهرة
42
true
[1,2,3]
```

### الأساس والبيانات — Core & data

| الوحدة | ماذا تفعل |
|---|---|
| `core` | عمليات yev.core الأساسية في المواصفة: تأكيدات وذعر مهيكل وعمليات القيم |
| `collections` | مجموعات عامة: `groupBy` و`sorted` و`binarySearch` وسلاسل كسولة `Seq<T>` و`Map<K,V>` |
| `math` | رياضيات كاملة بمرجع مستقل: مثلثات ولوغاريتمات وتقريب وحالات حدّية |
| `decimal` | حساب عشري دقيق بلا أخطاء فاصلة عائمة |
| `random` | أرقام شبه عشوائية xorshift64 ببذرة قابلة لإعادة الإنتاج |
| `sort` | فرز وبحث في القوائم بمقارنة بايتية |
| `hash` | تجزئة وCRC بمتجهات اختبار منشورة |
| `encoding` | Base64 وHex وترميز URL بالمئة |
| `text` | معالجة نصوص Unicode وبحث واستبدال وتقسيم |
| `time` | أنواع الزمن العشرة في المواصفة وساعتا حائط ورتيبة منفصلتان |
| `datetime` | تحويل الطابع الزمني إلى تاريخ مدني UTC |
| `tzdata` | قاعدة IANA الكاملة مضمّنة: 498 منطقة بكل عصورها |
| `localization` | توطين كامل: ترجمة وجمع وMessageFormat وتنسيق أرقام وعملات وتواريخ |
| `locdata` | بيانات CLDR مضمّنة لـ105 لغة |
| `data` | yev.data: ترميز مكتوب الأنواع وschemas وCSV مهيكل |
| `json` | تحليل وبناء وتسلسل JSON بأعداد صحيحة دقيقة |
| `csv` | CSV بصيغة RFC 4180 بعلامات اقتباس وأسطر مضمّنة |
| `xml` | محلل ومسلسل XML 1.0 بشجرة تحفظ الترتيب |
| `yaml` | محلل ومصدّر YAML 1.2 (core schema) |
| `toml` | TOML 1.0: جداول ومفاتيح منقّطة ومصفوفات جداول |
| `ini` | ملفات إعداد INI بدلالات configparser |
| `kv` | مخزن مفتاح-قيمة ملفي ذرّي ضد الانهيار |
| `db` | قاعدة جداول مضمّنة وقارئ SQLite |
| `sqlite_write` | كاتب SQLite كامل: WAL ومفاتيح أجنبية وtriggers وCHECK |
| `zip` | أرشيف ZIP حقيقي مع DEFLATE وتحقق CRC-32 |
| `diff` | فروق أسطر ومسافة تحرير |
| `glob` | مطابقة أنماط glob وfnmatch |
| `url` | تحليل وبناء وحلّ عناوين URL بصيغة RFC 3986 |
| `regex` | تعبيرات نمطية Unicode كاملة بمحرك Thompson NFA وعناقيد grapheme |
| `template` | محرك قوالب آمن بأسلوب Jinja بلا تنفيذ كود |
| `markdown` | Markdown إلى HTML (CommonMark وGitHub) |
| `validation` | أنواع قيم مُتحقق منها: بريد وهاتف وURL وحدود |
| `resource` | حزم موارد `.yres` ببصمة SHA-256 لكل مدخل |

### الشبكات والأمان — Network & security

| الوحدة | ماذا تفعل |
|---|---|
| `net` | سطح شبكي مكتوب الأنواع: IPv6 وحل أسماء وTCP وUDP ومهلات |
| `http` | خادم وعميل HTTP/1.1 مع chunked ورفض التهريب |
| `https` | عميل HTTPS وخادم ملفات TLS |
| `http2` | HTTP/2 عميلًا وخادمًا: HPACK وALPN `h2` فوق TLS 1.3 |
| `websocket` | WebSocket بصيغة RFC 6455: مصافحة وتأطير وإخفاء وpermessage-deflate |
| `dns` | DNS كامل: تحقق DNSSEC وDoT وDoH وDoQ وmDNS وTSIG وIDNA |
| `tls` | TLS 1.2 و1.3 عميلًا وخادمًا مع mTLS وPSK واستئناف جلسات وتحقق إلزامي |
| `x509` | تحليل شهادات X.509 وتحقق مسار الثقة |
| `crypto` | بدائيات تشفير بمتجهات RFC: X25519 وChaCha20-Poly1305 وAES-GCM وHKDF وEd25519 |
| `quic` | نقل QUIC v1: RFC 9000 و9001 و9002 |
| `mqtt` | عميل MQTT 3.1.1 بصيغة سلك حقيقية |
| `mqtt5` | MQTT 5.0 عميلًا وترميزًا سلكيًا |
| `mqtt_broker` | وسيط MQTT 5.0 و3.1.1 على المنفذ نفسه |
| `smtp` | عميل SMTP وESMTP وباني رسائل MIME |
| `server` | خادم HTTP بتوجيه وmiddleware |
| `cloud` | عميل خدمات سحابية بإعادة محاولة وHMAC-SHA256 |
| `secure_storage` | تخزين آمن بثلاث حجرات منفصلة: إعدادات وملفات وأسرار |

### التزامن والأدوات — Concurrency & tooling

| الوحدة | ماذا تفعل |
|---|---|
| `concurrent` | تزامن مهيكل فوق `spawn` و`Task<T>` |
| `supervision` | أشجار إشراف وممثلون عامّون و`TaskScope<T>` |
| `contracts` | تصميم بالعقود مع تقرير صريح عمّا لم يُثبت |
| `proptest` | اختبار خصائص بتقليص حقيقي وبذرة قابلة لإعادة الإنتاج |
| `testkit` | إطار اختبار: تأكيدات ومجموعات وتخطٍّ وتقرير |
| `debugger` | تصحيح تعاوني داخل العملية: نقاط توقف ومراقبة وأثر أحداث |
| `observability` | تسجيل مهيكل وعدّادات ومدرّجات وتصدير Prometheus وتتبّع |
| `plugin` | إضافات YEV بحدود أذونات وحصص نداء |
| `hot_reload` | إعادة تحميل ساخنة: تصنيف تغيير وحفظ حالة وتراجع عند الفشل |
| `state` | حالة تفاعلية: signals وقيم محسوبة وتأثيرات |
| `navigation` | تنقّل: أنماط مسارات وحرّاس وروابط عميقة |

### الوسائط والرسوميات — Media & graphics

| الوحدة | ماذا تفعل |
|---|---|
| `gfx` | لوحة رسوميات برمجية: بدائيات 2D وخط نقطي وتشكيل عربي وتصدير PPM/PNG |
| `graphics3d` | رسوميات ثلاثية: متجهات ومصفوفات وكاميرا منظور وعارض برمجي |
| `gpu` | طبقة قرار GPU: مستويات قدرة وسلسلة تراجع وميزانية إطار |
| `ui` | واجهة retained-mode: عناصر وتخطيط وقائمة أحداث على لوحة gfx |
| `mobile_ui` | واجهة هاتف: شجرة مكونات وقياس وترتيب حقيقيان ولمس وتركيز |
| `animation` | حركة: منحنيات easing وtweens وخطوط زمنية ونوابض |
| `audio` | توليف صوتي وتحليل وترميز WAV |
| `media` | وسائط: WAV وBMP وفك JPEG أساسي وتقدّمي وحسابي و12-بت |
| `video` | نموذج فيديو الهاتف: ترميز وحاويات وآلة حالة مسجّل |
| `vision` | معالجة صور رمادية: مرشحات وحواف وعتبات |
| `photo` | مكتبة صور: بيانات وصفية وEXIF وتخطيط مصغّرات وقص |
| `game` | نواة لعبة 2D: كيانات وتصادم وحلقة لعب |
| `geo` | جغرافيا: إحداثيات ومسافات واتجاهات |
| `maps` | خرائط: رياضيات بلاطات Web Mercator وعلامات وتجميع ومسارات |

### الهاتف والجهاز — Mobile & device

| الوحدة | ماذا تفعل |
|---|---|
| `mobile` | نواة امتدادات الهاتف: نموذج تطبيق ودورة حياة ووسيط أذونات |
| `device` | قراءة الجهاز الحقيقي: معالج وذاكرة ونظام من `/proc` |
| `device_adapters` | سياسة محوّلات الكاميرا والموقع والصوت والبصمة |
| `hardware_sessions` | سياسة جلسات موحّدة لكل قدرات الجهاز |
| `camera` | نموذج كاميرا: سجل أجهزة وآلة حالة جلسة ونتائج التقاط صريحة |
| `location` | نموذج موقع: دقة وأذونات وتشويش خشن وسياسة قبول |
| `sensors` | حساسات: سجل قدرات واشتراكات ومرشحات |
| `bluetooth_nfc` | بلوتوث BLE وNFC مع ترميز NDEF حقيقي |
| `biometric` | سياسة بصمة ووجه وقزحية مع إغلاق ثغرة تغيّر التسجيل |
| `contacts_calendar` | جهات اتصال وتقويم: تحقق وإزالة تكرار وتكرار أحداث |
| `files_share` | ملفات ومشاركة: مناطق sandbox وحصص وورقة مشاركة |
| `haptics` | اهتزاز: أنماط وترجمة خط زمني وAHAP |
| `media_session` | جلسة تشغيل: قائمة وخلط حتمي ومقاطعات |
| `accessibility` | إتاحة: شجرة دلالية ووصف قارئ شاشة وتباين WCAG |
| `ai` | ذكاء: مواضع محلية/بعيدة معلنة وميزانيات ذاكرة وحرارة وطاقة |
| `ml` | تعلّم آلي حقيقي قابل للتدريب: انحدار ولوجستي وkNN |

## المحركات

فوق المكتبة طبقة محركات تطبيقات كاملة، كل محرك وحدة YEV مستقلة بمعايير
اكتمال معلنة ومراجع مستقلة (CLDR وWCAG وRFC ومتجهات اختبار):

- **واجهة وتجربة**: `ui` و`mobile_ui` و`state` و`navigation` و`animation`
  و`accessibility` — شجرة مكونات وتخطيط حقيقي وحالة تفاعلية وتنقّل محروس
  ووصف عربي لقارئ الشاشة.
- **جهاز وهاتف**: `camera` و`location` و`sensors` و`maps` و`biometric`
  و`bluetooth_nfc` و`haptics` و`secure_storage` و`files_share` —
  طبقة قرار وحالة مستقلة عن المنصة: أذونات وسياسات وآلات حالة صريحة
  تتصل بمحوّلات المنصة.
- **وسائط ولعب**: `gfx` و`graphics3d` و`game` و`audio` و`video`
  و`media_session` و`photo` — عارض برمجي وفك JPEG كامل وتوليف صوتي
  ونواة لعبة.
- **ذكاء**: `ai` و`ml` و`vision` — نماذج قابلة للتدريب فعلًا وميزانيات
  موارد معلنة.
- **نظام**: `observability` و`plugin` و`hot_reload` و`resource`
  و`supervision` و`debugger`.

<p align="center">
  <img src="docs/assets/gfx-demo.png" alt="مشهد مرسوم بـYEV نفسها عبر std/gfx" width="860">
</p>

<p align="center"><em>مشهد رسمه برنامج YEV نفسه عبر <code>std/gfx.yev</code> — تدرّج ونجوم وتشكيل عربي — في <code>examples/gfx_demo.yev</code>.</em></p>

## الحزم والسجل

مدير حزم كامل داخل `yevc`: متطلبات semver حقيقية، وقفل `yev.lock`
موثّق يكشف العبث، وworkspaces، وvendor للعمل دون شبكة، وSBOM بصيغتي
CycloneDX وSPDX، وتدقيق `audit`.

السجل يعمل فوق **TLS بتحقق شهادة إلزامي**، والنشر موقّع بـ**Ed25519**
إلزاميًا عند الطلب: ملكية وتثبيت موقّع وyank وسجل تدقيق، ويتحقق
المستهلك من التوقيعات تلقائيًا.

```sh
yevc new myapp
yevc add myapp mathx "^1.2"
yevc build myapp --locked
yevc keygen signing.key
yevc publish myapp https://registry.example --sign-key signing.key
yevc registry serve ./registry --port 8443 --cert chain.pem --key key.pem
```

## الاستوديو وLSP

**YEV Studio** واجهة ويب محلية عربية RTL: تحرير بتلوين صياغة، وفحص
وتنسيق وبناء واختبار وتشغيل بالمترجم الحقيقي، وتشخيصات منظمة قابلة
للنقر للانتقال إلى موضع الخطأ، وحفظ تلقائي للمسودة، وأمثلة جاهزة،
وحماية CSRF وتوكن اختياري. ويخدم العملية نفسها سجل حزم HTTP.

```sh
cargo build --manifest-path studio/Cargo.toml
studio/target/debug/yev-studio serve --token <secret>
# افتح http://127.0.0.1:7878/
```

وخادم **LSP** (`yevc lsp`) بتشخيصات وhover وتعريف وإكمال ومراجع
وإعادة تسمية واعية بالنطاق ورموز مستند ومساحة عمل وsemantic tokens
وتنسيق — مع معالجة UTF-16 للنص العربي.

## الهاتف

امتدادات هاتف كاملة في المواصفة والتنفيذ: `std/mobile.yev` و
`std/mobile_ui.yev` وأوامر `yevc mobile init|check|privacy|release|android|ios`
وتطبيق مرجعي في `examples/mobile_reference.yev` وتطبيق Android عربي
RTL «مهامي» بحزمتي **APK وAAB قابلتين لإعادة البناء** لمعماريتي
arm64-v8a وx86_64، وجسر NativeActivity، وطبقات قرار لمحوّلات الكاميرا
والموقع والصوت والبصمة والحساسات وTalkBack وKeystore.

## العربية والتوطين

العربية لغة أولى في YEV لا إضافة لاحقة: استوديو RTL، وتشكيل عربي
موسّع، واتجاه بيدي UAX #9 كامل، وتوطين بـ**105 لغة** من بيانات CLDR
مضمّنة — ترجمة وجمع وتذكير/تأنيث وMessageFormat وتنسيق أرقام وعملات
وتواريخ وتقاويم (هجري أم القرى وفارسي) — وزمن بقاعدة **IANA كاملة:
498 منطقة**.

<p align="center">
  <img src="docs/assets/terminal-collections.png" alt="مجموعات وتوطين وزمن — مخرجات حقيقية" width="860">
</p>


```yev
import "../std/localization.yev";

fn main() -> Int {
    let ar = "ar-EG";
    let en = "en-US";
    println(loc_format_int(&ar, 1234567));
    println(loc_format_int(&en, 1234567));
    println(loc_format_currency(&ar, 125050, &"ج.م."));
    println(loc_format_date(&ar, 2026, 12, 25, 1));
    println(loc_plural_category_name(loc_plural_category(&ar, 3)));
    println(loc_supported_locales().len());
    println(loc_is_rtl_locale(&ar));
    return 0;
}
```

```text
١٬٢٣٤٬٥٦٧
1,234,567
‏١٬٢٥٠٫٥٠ ج.م.
٢٥ ديسمبر ٢٠٢٦
few
105
true
```

## البدء السريع

```sh
# بناء المترجم (Stage 0)
cargo build
export PATH="$PWD/target/debug:$PATH"

# أول برنامج
yevc build examples/hello.yev -o hello && ./hello

# فحص وبناء وتشغيل واختبار
yevc check examples/collections_catalog.yev
yevc run examples/fibonacci.yev
yevc new myapp && yevc build myapp && yevc test myapp

# أدوات يومية
yevc fmt examples/inheritance.yev --check
yevc lint examples/methods.yev
yevc emit-yir examples/hello.yev
yevc emit-asm-aarch64 examples/hello.yev
```

## الأمثلة

| المثال | ماذا يعرض |
|---|---|
| `examples/hello.yev` | أول برنامج: طباعة وناتج أصلي |
| `examples/fibonacci.yev` | عودية وحساب |
| `examples/ownership.yev` | ملكية واستعارة وقوائم |
| `examples/numeric.yev` | الأنواع العددية والحساب المفحوص |
| `examples/generic_structs.yev` | بنى وتعدادات عامة وقيود traits |
| `examples/methods.yev` | طرق معرّفة من المستخدم وعقود ومولّدات |
| `examples/inheritance.yev` | وراثة وإرسال ديناميكي وتحويل مفحوص |
| `examples/contracts_generators.yev` | عقود ومولّدات من الطرف إلى الطرف |
| `examples/contracts_proptest.yev` | عقود وقت تشغيل واختبار خصائص |
| `examples/collections_catalog.yev` | تجميع وفرز وبحث ثنائي وسلاسل كسولة |
| `examples/localization_time.yev` | توطين عربي/إنجليزي ومناطق IANA |
| `examples/gfx_demo.yev` | مشهد رسوميات مرسوم بـYEV وحفظ PPM |
| `examples/supervision.yev` | ممثلون عامّون وشجرة إشراف وتزامن مهيكل |
| `examples/tls_echo.yev` | TLS 1.3/1.2 عميلًا وخادمًا في برنامج واحد |
| `examples/http2.yev` | HTTP/2 من الطرفين |
| `examples/jpeg_decode.yev` | فك JPEG أساسي وتقدّمي |
| `examples/geo_game_server.yev` | جغرافيا ولعبة وخادم كما يستخدمها مطوّر |
| `examples/vision_audio_ml.yev` | رؤية وصوت وتعلّم آلي |
| `examples/graphics_resource_plugin.yev` | رسوميات 3D وحزم موارد وإضافات |
| `examples/animation_accessibility_localization.yev` | شاشة متجر عربية: حركة وإتاحة وتوطين |
| `examples/state_navigation_observability.yev` | حالة تفاعلية وتنقّل ومراقبة |
| `examples/mobile_reference.yev` | تطبيق هاتف مرجعي من مصدر YEV واحد |

## الوثائق

| الوثيقة | المحتوى |
|---|---|
| `docs/YEV_Specification_Draft_0_2_AR.pdf` | المواصفة التأسيسية (مسودة 0.2، 66 صفحة) |
| `docs/YEV_Mobile_Extensions_Specification_0_1_AR.pdf` | مواصفة امتدادات الهاتف |
| `docs/GRAMMAR.ebnf` | قواعد اللغة بصيغة EBNF |
| `docs/YIR.md` · `docs/ABI.md` | التمثيل الوسيط وABI |
| `docs/INHERITANCE.md` · `docs/NUMERIC_TYPES.md` · `docs/CONTRACTS.md` | الوراثة والأنواع العددية والعقود |
| `docs/TLS.md` · `docs/HTTP2.md` · `docs/JPEG_DECODE.md` | TLS وHTTP/2 وفك JPEG |
| `docs/REGISTRY.md` · `docs/SUPERVISION.md` | السجل والإشراف |
| `docs/MOBILE_EXTENSIONS.md` | امتدادات الهاتف |
| `docs/closure-*.md` | أدلة إغلاق المكونات بمعيار الاكتمال الكامل |
| `selfhost/README.md` · `studio/README.md` | المترجم الذاتي والاستوديو |
| `scripts/make_readme_assets.py` | إعادة توليد صور هذا الملف من مخرجات حقيقية |

---

## English

<p align="center">
  <img src="docs/assets/yev-mark.png" alt="YEV mark" width="150">
</p>

**YEV is a fully independent programming language** — its own grammar,
compiler, intermediate representation (YIR), native backends for
**x86-64 and AArch64**, its own assembler and **ELF linker**, its own
ABI, a standard library of **91 units written in YEV itself**,
application engines, a package manager with a signed TLS registry, an
Arabic RTL studio, and a self-host compiler written in YEV that
compiles its own source to a **byte-identical fixed point**. It is not
a front-end over another language, and no other language is ever
required inside a YEV project.

- **Ahead-of-time native code**: static binaries, syscall-only runtime,
  no libc, no other language's tools in the build path. Android APK/AAB
  packages are reproducible.
- **Memory safety without a mandatory GC**: ownership and borrowing
  (`&`, `&mut`) checked at compile time; **no default null** —
  `Option<T>`, `Result<T, E>` and exhaustive pattern matching.
- **The language**: generics with trait bounds, closures, inheritance
  (`abstract`/`final`/`sealed`, dynamic dispatch, `super`, checked
  downcasting), async/await, bounded channels with `select`,
  actors with typed mailboxes and supervision trees, runtime contracts
  (`requires`/`ensures`/`old`), lazy generators, hygienic macros,
  `@derive`, compile-time reflection, and a full numeric type family
  with checked arithmetic.
- **The standard library, in YEV**: collections, math, time with the
  full embedded **IANA database (498 zones)**, localization for
  **105 locales** from embedded CLDR data, TLS 1.2+1.3 client and
  server with mTLS/PSK, QUIC, HTTP/2, DNS with DNSSEC/DoT/DoH/DoQ,
  Unicode regex, SQLite reader and writer with WAL/FK/triggers,
  JPEG decoding (baseline/progressive/arithmetic/12-bit), MQTT 5.0
  and 3.1.1 with a broker, JSON/YAML/TOML/XML/CSV, crypto with RFC test
  vectors, graphics, game, media, ML — plus mobile/device engines
  (camera, location, sensors, maps, biometric, bluetooth/NFC,
  haptics, accessibility) as platform-independent decision/state
  layers.
- **Toolchain**: `yevc` (build/run/test/fmt/lint/doc/debug/bench/
  profile/disasm), an Arabic RTL **Studio**, an **LSP** server,
  and a package registry over TLS with mandatory **Ed25519** signing,
  semver resolution, tamper-evident lockfiles, workspaces and
  offline vendoring.
- **Arabic first**: RTL studio, extended Arabic shaping, full
  UAX #9 bidi, Arabic localization and accessibility descriptions.

```sh
cargo build
export PATH="$PWD/target/debug:$PATH"
yevc build examples/hello.yev -o hello && ./hello   # Hello, YEV
yevc run examples/collections_catalog.yev
yevc new myapp && yevc build myapp && yevc test myapp
```

Components closed to the full-completeness standard against the
specification: `collections`, `time`, `data`, `localization`
(`math` and `core` complete except device proof) — evidence in
`docs/closure-*.md`. Start with the examples in `examples/`, the
grammar in `docs/GRAMMAR.ebnf`, and the specification PDFs in `docs/`.

