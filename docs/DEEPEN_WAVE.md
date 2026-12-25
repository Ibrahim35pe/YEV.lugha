# YEV — موجة التعميق (2026-12-25)

تعميق شامل للغة والمكتبات والمحركات والحزم، بأربعة مسارات متوازية
ثم دمج وتحقّق كلي. إضافات فقط في `std/` (append-only)، وميزات
لغوية جديدة في المترجم.

## اللغة (المترجم Stage 0)
- أعداد octal `0o777` وأسّية `1.5e-2` بتحقق صارم (E001).
- Loop labels: `outer: for ... { break outer; }` مع defers وmacro hygiene.
- Pipeline `|>`: دوال/generic/methods/closures/وسائط مسماة.
- عقود `requires`/`ensures` مع `result` و`old(expr)` — فحص runtime.
- Generators مبسطة: `generator fn ... { yield v; }` ترجع `List<T>`
  (eager، ليست lazy — حدّ صريح).
- خصائص محسوبة `get`/`set` في impl/class، ورفض E104 لسوء الاستعمال.
- إصلاح `impl List/Option/Result/String` الذي كان مكسورًا.
- فحوص: `tests/deepen_lang/deepen_lang.py` — 59 فحصًا.

## المكتبات الأساسية (15 وحدة، +298 دالة، 551 فحصًا)
math (ln/exp/mod_pow/isqrt/comb)، text (Levenshtein/radix)،
collections (heap/ring buffer/جبر مجموعات)، json (Merge Patch
RFC 7396 وJSON Pointer RFC 6901)، csv (جداول متحقق منها)،
encoding (base32/base64url/UTF-8 صارم)، hash (SHA-1/HMAC-SHA256)،
datetime (ISO week/أيام عمل)، random (توزيعات/UUIDv4)، regex،
sort (quickselect/bisect)، concurrent (Once/RwLock/Barrier/Latch)،
validation (IPv4/UUID/SemVer/IBAN/Luhn)، contracts، testkit.
68 فحصًا مرجعيًا ضد مكتبة Python القياسية.

## المحركات (14 وحدة، 166 فحصًا)
gfx: تشكيل ورسم عربي متصل RTL (أشكال عرض/لام-ألف/تطويل/تشكيل) —
أسلوب هندسي مقروء لا خط طباعي، وbidi لتشغيل واحد فقط.
ui: Switch/Radio/Dropdown ولفّ نص. mobile_ui: size classes وpager
وإيماءات. animation: cubic-bezier وstagger. state: undo/redo.
navigation: بناء URL وsnapshot للمكدس. accessibility: تنقّل مكاني.
localization: وقت نسبي عربي بجمع صحيح. graphics3d: كرة/أسطوانة/
ray picking. media: ترميز PNG حقيقي (stored blocks، بلا ضغط).
audio: مرشحات biquad وecho. vision: مكونات متصلة ومورفولوجيا.
game: A* وخط رؤية. mobile: backoff وsemver وقرار تحديث.

## الحزم (26 وحدة، +127 دالة، 197 فحصًا + مقابس حقيقية)
db تجميعات/snapshot، kv عدّاد/ضغط، http عميل TCP حقيقي، server
redirect/ETag-304/CORS/cookies، cloud backoff/multipart،
secure_storage تدوير أسرار، plugin نطاقات semver، resource diff/دمج،
observability SLO/percentiles، ai cosine/top-k/softmax، ml
precision/recall/F1، geo مضلعات، debugger، device من `/proc`،
camera/photo/video حسابات، location/maps quadkey وDouglas-Peucker،
sensors مرشحات، bluetooth_nfc CRC-16 وإعلانات BLE، biometric،
contacts_calendar vCard/iCalendar، files_share، haptics، media_session.

## التحقق الكلي
`cargo test` 44/44، clippy وfmt نظيفان، `check_m0..m9` (عدا m6
Android وقت بنائه) و`check_deep/quality/next/spec/complete/mobile/
engines` وفحص جديد `scripts/check_deepen.py` — كلها PASS.
أُصلح انحدار قديم: مثال mobile_reference كان يكسر check_m0/check_m2.

## حدود صريحة
لا محرك أو فصل «مكتمل بمعنى الوثيقة» بعد؛ الكل جزئي بدرجات أعمق.
generators eager، العقود runtime بلا invariants، fmt يطبع الصورة
الموسعة للعقود/generators/الخصائص، لا TLS ولا سجل عام، لا نافذة
حقيقية، Android بلا تحقق جهاز، iOS يحتاج macOS/Xcode، والاستضافة
الذاتية الكاملة لم تكتمل.
