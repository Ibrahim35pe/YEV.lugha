# YEV Studio + HTTP Package Registry

أداة واحدة (`yev-studio`، Rust بلا مكتبات خارجية) تخدم شيئين:

1. **YEV Studio** — واجهة ويب محلية عربية: تحرير مع تلوين صياغة،
   فحص، تنسيق، بناء، اختبار (مقارنة الخرج بالمتوقع عبر `yevc test`)،
   وتشغيل برامج YEV بالمترجم الحقيقي `yevc` (تشخيصات منظمة قابلة
   للنقر للانتقال إلى موضع الخطأ، حفظ تلقائي للمسودة، فتح/تنزيل
   ملفات، مهلة للبرامج الهاربة، أمثلة جاهزة). واجهة `/api` ترفض
   الطلبات من أصول أخرى (CSRF)، وإن ضُبط توكن لزم تقديمه لكل
   نداءات `/api` أيضًا.
2. **سجل حزم HTTP** — نشر وتنزيل حزم YEV عبر HTTP مع بصمة SHA-256
   لكل ملف، متوافق مع تخطيط السجل المحلي نفسه
   (`<registry>/<name>/<version>/` + `yev-package.json`)، فيعمل
   المجلد نفسه محليًا وعبر الشبكة.

## البناء والتشغيل

```sh
cargo build                 # في جذر المشروع: يبني yevc
cargo build --manifest-path studio/Cargo.toml

# خادم الاستوديو + السجل (افتراضيًا 127.0.0.1:7878 والسجل ./yev-registry)
studio/target/debug/yev-studio serve --token <سرّ>

# نشر حزمة (اختياريًا موقعة: أنشئ مفتاحًا أولًا بـ yevc keygen <file>)
studio/target/debug/yev-studio publish <project> http://127.0.0.1:7878 --token <سرّ> [--sign-key <file>]

# استهلاك الحزم من yevc نفسه عبر HTTP
YEV_REGISTRY=http://127.0.0.1:7878 yevc add <project> mathx 1.2.0
YEV_REGISTRY=http://127.0.0.1:7878 yevc build <project>
```

افتح `http://127.0.0.1:7878/` للاستوديو.

## كيف يعمل السجل

- `POST /packages/{name}/{version}` — نشر (JSON: `entry` + ملفات
  base64). يتطلب `Authorization: Bearer <token>` إن ضُبط توكن؛
  بدونه يُقبل الناشر المحلي (loopback) فقط. الإصدارات ثابتة:
  إعادة النشر ترد 409.
- `GET /packages` و`GET /packages/{name}` — الفهرس والإصدارات.
- `GET /packages/{name}/{version}/yev-package.json` — البيانات
  الوصفية مع قائمة الملفات وبصمة SHA-256 وحجم كل ملف، مسجلة وقت
  النشر في `yev-files.json` بجانب الحزمة.
- `GET /packages/{name}/{version}/files/{path}` — بايتات الملف.

عندما يكون `YEV_REGISTRY` عنوان `http://`، ينزّل `yevc` الحزمة،
يتحقق من SHA-256 كل ملف ومن `entry-hash` وقت النشر، ويخزنها في
كاش (`$YEV_CACHE` أو `~/.cache/yev/http-registry`). الكاش المتحقق
منه يعمل دون شبكة؛ `YEV_NO_CACHE=1` يجبر تنزيلًا جديدًا. الحزم
المنشورة محليًا بـ`yevc publish` تُخدم أيضًا: تُحسب بصماتها عند
أول تقديم وتُسجل (ثقة عند أول استخدام).

## توقيع الحزم (Ed25519)

`yevc keygen <file>` ينشئ بذرة توقيع (0600) ومفتاحًا عامًا
`<file>.pub`. النشر بـ`--sign-key <file>` (أو
`YEV_SIGNING_KEY_FILE`) — محليًا بـ`yevc publish` أو عبر HTTP
بـ`yev-studio publish` — يوقّع هوية الحزمة وبصمات كل ملفاتها.
السجل يتحقق من التوقيع عند النشر ويرفض التوقيع الخاطئ أو
الناقص، و`yevc` يتحقق منه قبل التخزين في الكاش وعند كل حلّ
للحزمة. سياسة المستهلك: `YEV_REQUIRE_SIGNATURE=1` يرفض غير
الموقعة، و`YEV_TRUSTED_PUBLIC_KEYS=<hex>[,...]` يثبّت الموقّعين
المقبولين. `yevc verify <package-dir>` يفحص حزمة منشورة،
و`yevc sbom`/`yevc audit` يعرضان الموقّع وبصمته.

## حدود بصراحة

- **HTTP فقط، بلا TLS** (العميل والخادم std-only): للاستخدام
  المحلي أو شبكة موثوقة. ربط عنوان غير loopback دون توكن مرفوض.
- البصمات تكشف التلف والعبث بعد النشر، والتوقيع يثبت أن الحزمة
  كما وافق عليها صاحب المفتاح؛ لكن بلا سياسة ثقة عند المستهلك
  (`YEV_REQUIRE_SIGNATURE`/`YEV_TRUSTED_PUBLIC_KEYS`) يستطيع خادم
  خبيث تقديم حزمة غير موقعة أو موقعة بمفتاحه هو. لا سلسلة
  شهادات ولا هوية ناشر سوى امتلاك المفتاح، وتنفيذ Ed25519
  هنا متغير الزمن (غير محصّن ضد قنوات التوقيت الجانبية).
- الاستوديو يشغّل كودًا يكتبه المستخدم على جهازه، كأي IDE محلي،
  **بلا عزل sandbox** — لا تعرّضه لشبكة لا تثق بها.
- حدود الحجم: 512 ملفًا، 8MiB للملف، 32MiB للحزمة؛ مصدر
  الاستوديو 256KiB ومهلة تشغيل 5 ثوانٍ.

## الاختبارات

```sh
cargo test --manifest-path studio/Cargo.toml   # تكامل HTTP حقيقي + API الاستوديو
python3 tests/tools_http_registry_e2e.py       # نشر ← add ← build ← تشغيل ← عبث وكشف
python3 tests/tools_spec_e2e.py                # توقيع/SBOM/audit/bench/trace/debug من الطرف للطرف
```
