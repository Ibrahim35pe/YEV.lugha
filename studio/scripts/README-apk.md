# بناء APK من الاستوديو

```bash
studio/scripts/build-apk.sh <file.yev> "<اسم التطبيق>" \
  [--slug nabdh] [--package com.yev.studio.nabdh] \
  [--out-dir ~/workspace/yev-studio-apk] \
  [--version-name 1.0.0] [--version-code 1] [--min-sdk 23] \
  [--icon-color "#00C853"] [--accent "#FF5E3A"] \
  [--accent2 "#DB2777"] [--icon-style sun] \
  [--icon-png icon.png] \
  [--permission 'internet=Fetch live weather'] \
  [--privacy-note TEXT] [--keystore PATH] [--json]
```

- المدخلات: ملف `.yev` بشكل تطبيق الاستوديو (`struct UiApp` +
  `ui_screen`/`ui_add_*` + `fn build_ui(&mut UiApp)`) أو تطبيق
  موبايل كامل يعرّف دوال العقد الـ28 `yev_android_*`، واسم عرض.
- المخرجات: `<out-dir>/<slug>.apk` موقّع ومتحقق منه
  (apksigner + aapt2 badging داخل السكربت)، مع
  `<slug>.sbom.json` و`<slug>.privacy.json`. آخر سطور stdout:
  `APK=` و`APK_SIZE=` و`APK_SHA256=`، ومع `--json` سطر `JSON=`
  فيه الحزمة والإصدار وmin/target SDK والاسم والحجم والبصمة.
- التوقيع الافتراضي debug بمفتاح ثابت
  `studio/scripts/debug.keystore` (يُنشأ مرة ويُعاد استخدامه،
  فالتثبيت فوق السابق يعمل). للنشر: `--keystore` مع
  `YEV_KEYSTORE_PASSWORD` و`YEV_KEY_ALIAS` في البيئة.
- أكواد الخروج: 0 نجاح، 2 مدخلات/استخدام، 3 شكل مصدر غير
  مدعوم (لن يُغلَّف قالب افتراضي بدل التطبيق)، 4 أدوات بناء
  ناقصة/قديمة، 5 فشل بناء أو تحقق. رسالة الخطأ على stderr
  بصيغة `error[<code>]: ...`.
- قبل البناء يُفحص الملف المولّد ويُشغَّل اختبار ذاتي على
  المضيف (شاشات/عناصر/إطار/شجرة وصول)؛ `--no-host-test`
  لتخطيه. التفاصيل الكاملة في ترويسة `build_apk.py`.

## مطابقة المعاينة والأداء (1.2)

- محرك واجهة الهاتف هو `std/studio_ui.yev` مكتوبًا بـYEV،
  وسماته من `std/studio_theme.yev` (نفس قيم معاينة
  الاستوديو)، والإيموجي يرسم من `std/emoji.yev` أيقونات
  متجهة لا علامات استفهام. الجسر غير المكتوب بـYEV هو
  طبقة أندرويد فقط (`android/yev_android_bridge.c` وشيم
  Java) لأنها تملك النافذة واللمس ولوحة المفاتيح وKeystore.
- العناصر النائبة `{key}` تستبدل عند البناء بقيم
  `preview:key=value` من تشغيل التطبيق نفسه.
- الأداء: مخزن نصوص يعيش عبر الإطارات، تعبئات معتمة
  سريعة، خلفية متدرجة بإلحاقات resize على مخزن محتفظ
  بسعته، لا إعادة رسم مع حركات لمس لا تغيّر شيئًا، وسقف
  إطار الجسر 1080×1920 بكسل بتحجيم تناسبي دقيق: هاتف
  1080×2400 يرسم 965×2146 (89٪ خطيًا، نحو 2.5 ضعف
  بكسلات الإطار القديم 607×1350). قياس المضيف
  (frame_bench.yev، وسيط 5 تشغيلات تحت حمل مشترك):
  607×1350 نحو 14.0ms، 810×1800 نحو 23.4ms،
  965×2146 نحو 33.8ms، 1080×2400 نحو 38.5ms للإطار؛
  الأرقام المطلقة تتأثر بحمل المضيف.
- إدخال النص: شيم Java يملك محرر EditText حقيقيًا
  مخفيًا؛ نص لوحة المفاتيح (عربي وإنجليزي، بما فيه
  composing والتصحيح التلقائي) يصل YEV كدلتا حذف+إدخال
  عبر nativeTextDelta، لأن NativeActivity وحده بلا
  InputConnection فلم تكن اللوحة تظهر أصلًا. تحديثات
  حشوة اللوحة مؤجلة 120ms ومفصولة عن حشوة شريط
  التنقل في المحرك.
- هوية كل تطبيق: لونا accent وأسلوب أيقونة (pulse /
  awning / star / leaf / wave) مشتقة من اسم التطبيق،
  وقابلة للتخصيص: --accent و--accent2 و--icon-style،
  ولون أيقونة المشغّل يتبع accent افتراضيًا.
- رسم الشاشات للفحص البصري:
  python3 studio/scripts/render_screens.py
  studio/demo-app/main.yev "نبض" /tmp/nabdh
  --width 965 --height 2146

- الهوية لكل تطبيق: `--accent/--accent2` لونان حيّان
  يلوّنان الخلفية والأزرار والتنقل، و`--icon-style`
  motif داخل الواجهة (pulse/awning/star/leaf/wave/
  sun/coin/book/heart)، و`--icon-png` أيقونة مشغّل
  مخصصة، و`--permission name=reason` صلاحيات معلنة
  بسببها (قابلة للتكرار). أمثلة كاملة: `studio/apps/`
  (تطبيق خارجي/تطبيق خارجي/تطبيق خارجي/تطبيق خارجي) و`studio/expansion/`.

- أيقونة المشغّل: من هوية التطبيق تلقائيًا (رمز ولونان)،
  أيقونة تكيفية خلفية+مقدمة وPNG لكل كثافة
  (mdpi..xxxhdpi)؛ `--icon-style cart|media|pulse|sun|coin|
  book|heart|star|leaf|wave|awning` و`--accent/--accent2`
  للتخصيص، و`--icon-png` لصورة مخصصة بكل الكثافات.
