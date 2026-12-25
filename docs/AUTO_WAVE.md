# YEV — موجة التعميق التلقائية (2026-12-25)

أربعة مسارات متوازية ثم دمج وتحقّق كلي. إضافات فقط في `std/`
(append-only)، وميزات لغوية جديدة في المترجم، و9 وحدات `std/`
جديدة فصارت 64 وحدة مكتوبة بـYEV نفسها.

## اللغة (المترجم Stage 0)
تعميق مطابقة الأنماط: أنماط مدى في `match` (`1..=9`، `5..`،
`..=0`) بشمولية فترات Int مثبتة، ربط `@`، أنماط بنية
`Point { x, y: py, .. }`، و`if let`/`while let` بسلاسل `&&`،
و`let PAT = expr else { diverge }`، وفك بنية/tuple متداخل في
`let`/`var`، وحد عمق بتشخيص E002 بدل فيض مكدس.
الفحوص: `tests/auto_lang/auto_lang.py` — 53 فحصًا، و`cargo test`
47/47.

## مكتبات أساسية جديدة (6) وتعميق 15 وحدة
`decimal` (حساب عشري دقيق بنموذج Python Decimal)، `url`
(RFC 3986 مع resolve §5.4)، `toml` (TOML 1.0 + serializer)،
`xml` (محلّل XML 1.0 بلا DTD entities)، `diff` (LCS أدنى +
unified diff)، `glob` (fnmatch + `**` للمسارات). تعميق إلحاقي:
trig/hyperbolic في math، PBKDF2/HKDF/CRC32C في hash، JSON Patch
RFC 6902، ISBN/EAN، Poisson/binomial، وغيرها.
الفحوص: 385 فحص YEV + 112 مرجعيًا ضد Python.

## المحركات
`media`: DEFLATE كامل (ضاغط LZ77 fixed-Huffman وفكّاك
stored/fixed/dynamic) وzlib/gzip وPNG encode مضغوط باختيار
فلتر لكل صف وdecode كامل (أنواع 0/2/3/4/6، أعماق 1–16،
Adam7، PLTE/tRNS) متحقق بـPIL باتجاهين. `localization`: bidi
UAX#9 فعلي (X/W/N/I/L + mirroring). `ui`/`mobile_ui`:
virtualization بارتفاعات متغيرة وheaders لاصقة وrecycle pool.
الفحوص: 215/215.

## الحزم والشبكة
وحدات جديدة: `websocket` (RFC 6455 خادمًا وعميلًا بمقابس
حقيقية)، `dns` (wire format + resolver عبر TCP)، `zip`
(كتابة/قراءة stored بـCRC، متحقق بـPython zipfile). إلحاقات:
HTTP chunked كامل مع رفض TE+CL (smuggling) و100-continue،
قارئ ملفات SQLite حقيقي (b-tree/overflow/schema، قراءة قواعد
كتبها Python sqlite3)، Range requests في server.
الفحوص: 113 وحدة + 80 سائقًا، بتشغيل متبادل حقيقي.

## التحقق الكلي
`cargo test` 47/47، `cargo fmt --check` نظيف،
`check_m0..m9` و`check_deep/quality/next/spec/complete/mobile/
engines/deepen` وفحص جديد `scripts/check_auto.py` — كلها PASS.

## حدود صريحة
لا محرك أو فصل «مكتمل بمعنى الوثيقة» بعد؛ الكل جزئي بدرجات
أعمق. لا TLS (wss/HTTPS) ولا سجل حزم عام، DNS عبر TCP فقط،
ZIP stored فقط، SQLite قراءة فقط بلا WAL، DEFLATE ضغطًا
fixed-Huffman فقط، bidi classes نطاقات لا الجدول الكامل،
`fmt` يطبع الصورة الموسعة لـif-let/while-let/let-else، لا
نافذة/جهاز حقيقي، Android بلا تحقق جهاز، iOS يحتاج
macOS/Xcode، والاستضافة الذاتية الكاملة لم تكتمل (`selfhost/`
لا يحلّل صيغ الأنماط الجديدة بعد).
