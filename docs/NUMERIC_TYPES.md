# الأنواع العددية وChar في YEV

عائلة عددية كاملة بأحجام ثابتة، بلا تحويلات ضمنية أبدًا، وحساب
مفحوص دائمًا (D5): التجاوز أو القسمة على صفر أو التحويل خارج
النطاق توقف واضح (`integer overflow` / `division by zero` /
`conversion overflow`)، لا التفاف صامت.

## الأنواع

| النوع | المعنى | النطاق |
|---|---|---|
| `Int8` `Int16` `Int32` `Int` (=`Int64`) | صحيح بإشارة | ‎-2^(n-1) .. 2^(n-1)-1 |
| `Byte` (=`UInt8`) `UInt16` `UInt32` `UInt64` | صحيح بلا إشارة | ‎0 .. 2^n-1 |
| `Float32` `Float` (=`Float64`) | IEEE 754 | تقريب للأقرب |
| `Char` | قيمة Unicode scalar واحدة | ‎U+0000..U+D7FF، U+E000..U+10FFFF |

كلها أنواع قيمة (Copy): تعمل في struct/enum/tuple و`List<T>` و
`Option<T>`/`Result` والgenerics والclosures والقنوات و`impl`
وtrait impls و`@derive(Debug, Eq, Clone, Default)` و`const`.

## الحرفيات (literals)

```yev
let a: Int32 = 40i32;          // لاحقة i8/i16/i32/i64
let b: UInt64 = 18446744073709551615u64;   // u8/u16/u32/u64
let c: Byte = 0xFFu8;          // hex/binary/octal مع لاحقة
let d: Float32 = 1.5f32;       // f32/f64، وأيضًا 2f32 و1e3f32
let e: Char = 'é';             // '\n' '\u{1F600}' أيضًا
let f: Byte = b'A';            // ASCII فقط، b'\x41' أيضًا
let g: Int8 = -128i8;          // الحد الأدنى يُكتب مباشرة
```

- الحرفية بلا لاحقة تبقى `Int`/`Float` كما كانت؛ لا تبنّي ضمني
  لنوع السياق (`let x: Int32 = 5;` خطأ) — اكتب `5i32`.
- النطاق يُفحص وقت الترجمة: `256u8` خطأ E001.
- حرفية float تتجاوز إلى infinity خطأ وقت الترجمة.
- `\u{...}` يعمل في السلاسل وf-strings أيضًا.

## العمليات

- `+ - * / %` مفحوصة للأعداد الصحيحة؛ القسمة تقتطع نحو الصفر
  وباقيها بإشارة المقسوم. للfloats حساب IEEE و`%` هو fmod.
- المقارنات `== != < <= > >=` لكل الأنواع العددية و`Char`
  (NaN لا يساوي شيئًا وكل مقارنات الترتيب معه false عدا `!=`).
- البتات `& | ^ ~ << >>` للأعداد الصحيحة فقط؛ مقدار الإزاحة من
  نفس النوع ويجب أن يكون أصغر من العرض، وإلا توقف واضح.
- `-x` للأنواع بإشارة والfloats فقط؛ `-UInt32` خطأ ترجمة.
- خلط الأنواع خطأ ترجمة دائمًا، حتى التوسيع الآمن
  (`1i32 + 2` و`1.5f32 + 1.5` خطآن). حوّل صراحة.
- `Char` للمقارنة فقط، بلا حساب.
- الإسناد المركّب (`+=` إلخ) وحلقة `for i in a..=b` وأنماط
  `match` الحرفية/النطاقية تعمل لكل نوع صحيح و`Char`؛ حدود
  النطاق بلا لاحقة تتبنى نوع القيمة المفحوصة إن كانت في نطاقه،
  ونطاق يغطي `Byte` كله يجعل الـmatch شاملًا بلا `_`.

## التحويلات الصريحة المفحوصة

`toInt8 toInt16 toInt32 toInt toByte toUInt16 toUInt32 toUInt64
toFloat32 toFloat toChar` — بين الأنواع العددية، ومن `Char`
لعدد صحيح، ومن عدد صحيح لـ`Char`. لا تحويل من/إلى `Bool` أو
`String`.

- صحيح→صحيح خارج النطاق: توقف `conversion overflow`.
- float→صحيح: اقتطاع نحو الصفر؛ NaN/infinity/خارج النطاق: توقف.
- صحيح→float و`Float`→`Float32`: تقريب للأقرب (التجاوز إلى
  infinity كما في IEEE). `Float32`→`Float` توسيع دقيق.
- صحيح→`Char`: يجب أن يكون scalar صالحًا (لا surrogates).

## الطرق والثوابت المدمجة

```yev
200u8.wrapping_add(100u8)     // 44 — التفاف مقصود وصريح
200u8.saturating_add(100u8)   // 255
200u8.checked_add(100u8)      // Option<Byte> = None
(-5i32).abs()                 // 5؛ abs(MIN) توقف
3u32.min(7u32)                // min/max لكل عددي وChar؛ NaN يُتجاهل
1.5f32.is_finite()            // is_nan / is_infinite / is_finite
Int32::MAX  Byte::MIN  UInt64::MAX
Float32::INFINITY  Float32::NAN  Float::EPSILON  Char::MAX
```

`wrapping_*`/`saturating_*`/`checked_*` لـadd/sub/mul (وneg
للأولى والأخيرة، وdiv/rem لـchecked). لا يمكن إعادة تعريف هذه
الطرق في `impl`.

## الطباعة

`print/println/eprint/eprintln` و`to_string` وتضمين f-string
تعمل لكل الأنواع؛ `UInt64` يُطبع كاملًا بلا إشارة، و`Float32`
بنفس تنسيق `Float` بعد توسيع دقيق، و`Char` كحرف UTF-8.

## حدود صريحة

- لا `Int128`/`UInt128`/`Float16`/Decimal/Complex بعد.
- لا طرق تصنيف Unicode على `Char` (is_alphabetic إلخ) بعد.
- `String.byte_at` ما زال يرجع `Int` حفاظًا على البرامج
  الموجودة؛ الفهرسة تبقى بـ`Int`.
- `Float32` يسافر في سجلات الأعداد الصحيحة داخل ABI الداخلي
  (بتاته في خانة 8 بايت)، لا في سجلات xmm/d مثل `Float`.
- مكتبة self-host الفرعية لا تعرف الأنواع الجديدة بعد.
- AArch64: توليد كود كامل ومفحوص نصيًا بـemit-asm؛ التنفيذ على
  عتاد/محاكي AArch64 غير مثبت هنا.
