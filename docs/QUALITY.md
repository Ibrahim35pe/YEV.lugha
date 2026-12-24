# YEV — موجة الجودة (2026-12-25)

مراجعة عميقة ببرامج حدّية خارج تغطية الفحوص القائمة، ثم إصلاح كل
عيب مؤكد واختباره. التحقق الكلي:

```
cargo test && cargo clippy -- -D warnings && cargo fmt --check
for i in 0..9: python3 scripts/check_m$i.py
python3 scripts/check_deep.py
python3 scripts/check_quality.py
```

## ما أُصلح

**المترجم واللغة:** استنتاج أنواع lowering (قوائم/if/match بلا تعليق
كانت segfault أو تطبع عناوين)، التقييم المزدوج لأساس الطريقة و`+=`،
ثغرات ملكية/استعارة (تعديل let/مستعار، ترقية `&`→`&mut`، هروب borrow
عبر closure/if يعطي E203، نقل في شرط while، join مرتين)، فحص توقيع
trait كاملًا، رفض دورات const والأنواع لا نهائية الحجم وحد عمق
parser، mangling بلا تصادم ورفض الازدواجيات، مقارنة String حقيقية،
NaN صحيح، طباعة Float (inf/NaN/علمي)، إزاحة مفحوصة، spawn Float،
فيض repeat، أخطاء ملفات/TCP صادقة، char_string Unicode كامل مع
`byte_string` جديد للبايت الخام، وحارس عمق استدعاء (تكرار عميق يخرج
101 برسالة stack overflow بدل segfault). إصلاح مجمّع: إزاحة
rip-relative في تعليمات mem,imm.

**الأدوات والحزم:** LSP من نص المحرر لا القرص، JSON/UTF-16 صحيح،
أخطاء بروتوكول، نشر آمن (لا هروب من registry، لا .env/.git/symlink،
فحص قبل النشر)، حل إصدارات مضبوط وقفل صادق وبصمات، `yevc test`
بملف مؤقت فريد ومهلة، استيراد ماسي، fmt يحفظ التعليقات و`(7,)`
و`--check`/`-w`، doc/lint على المكتبات، CLI صارم، debug-map صالح،
Android بمفتاح توقيع ثابت وإصدار وصلاحية INTERNET.

**المكتبات والمحركات:** HTTP يقرأ الطلب كاملًا مهما تجزأ مع حدود
وحقن هيدر ممنوع، sqrt_float دقيق لكل النطاقات، إزالة O(n²) المسببة
لـOOM، JSON مسطح عبر المحلل الكامل، KV بهروب كامل، text/encoding/csv
حدود صحيحة وURL encode/decode، وselfhost lexer/parser محدّثان
(كلمات، تعليقات كتل، float، مركبات، حد عمق). اختبارات حدية جديدة:
`tests/engines/std_edge.yev` (101 حالة).

## حدود باقية بصراحة

- الاستضافة الذاتية الكاملة لم تكتمل (lexer/parser/مترجم فرعي بـYEV).
- AArch64 يُجمَّع ولا يُشغَّل هنا (لا جهاز/محاكي)؛ iOS يحتاج macOS.
- لا محرك UI/رسوميات، لا Studio رسومي، لا سجل حزم عام، لا
  async/await لغوي، لا DNS عام في TCP (localhost وIPv4 فقط).
- borrow checker محافظ بلا lifetimes/NLL كامل؛ تسريبات ذاكرة محافظة
  في مسارات مركبة؛ HTTP chunked يرد 501 صريحًا.
- تغييرات توقيع موثقة: `csv_parse/csv_format` يعيدان Result،
  و`*_encode_bytes` يعيد Option.
