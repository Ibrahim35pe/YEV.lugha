# YEV Mobile Extensions — حالة التنفيذ

الوثيقة: `docs/YEV_Mobile_Extensions_Specification_0_1_AR.pdf`
(YEVMOBEXT-001، مسودة 0.1، 24 ديسمبر 2026). المبدأ المحوري كما في
الوثيقة: المطور يكتب تطبيق الهاتف بلغة YEV فقط، وطبقات التكامل
الداخلية تتعامل مع واجهات النظام وأدوات بنائه الرسمية، دون تجاوز
سياسات المتاجر أو أدوات التوقيع، ودون إخفاء فروق Android/iOS خلف
واجهة موحدة مضللة.

## ما نُفّذ واختُبر فعليًا

| قسم الوثيقة | التنفيذ | التحقق |
|---|---|---|
| 3 المعمارية (AppModel/MobileIR/Adapter/Runtime) | `std/mobile.yev`: AppModel بشاشات/routes/أذونات معلنة/موارد وتحقق مسمّى؛ طبقة قرار بلا ادعاء أنها نظام التشغيل | `tests/mobile/mobile_test.yev` |
| 4 إضافات اللغة والتحليل | الأنواع/Result/Option/generics/macros/reflection من موجات سابقة؛ `yevc mobile check` فحص ثابت بأكواد مسمّاة (صلاحية بلا سبب، cleartext، سر مضمّن، إشعار حساس) | `tests/mobile_tools_e2e.py` |
| 5 الواجهات والحالة والتنقل والوصول | `std/mobile_ui.yev`: كل مجموعات المكونات الخمس، تخطيط فعلي (safe-area/كثافة/اتجاه/RTL/dynamic type)، دلالات وصول لكل عنصر، رسم PPM؛ مع `std/state.yev` و`std/navigation.yev` و`std/accessibility.yev` | `tests/mobile/mobile_ui_test.yev` (315 فحصًا) |
| 6 قدرات الجهاز والأذونات | PermissionBroker بالحالات الست + سبب إلزامي + سجل تدقيق؛ CapabilityRegistry بتوفر حسب منصة/إصدار/جهاز وإظهار الفروق | mobile_test (271 فحصًا إجمالًا) |
| 7 البيانات والشبكة وOffline | OfflineSync بطابور وسياسات تعارض صريحة لكل نموذج (رفض latest-wins العام)؛ مع `std/db.yev` و`std/http.yev` و`std/cloud.yev` | mobile_test |
| 8 دورة الحياة والخلفية والإشعارات | LifecycleEngine بانتقالات صالحة فقط وحفظ/استعادة بميزانية وchecksum؛ BackgroundScheduler بقيود وبلا وعد تنفيذ (`none-best-effort`)؛ إشعارات بقنوات ومنع بيانات حساسة؛ روابط عميقة بـallowlist وتحقق معاملات | mobile_test |
| 9 الذكاء والوسائط | `std/ml.yev` و`std/media.yev` و`std/vision.yev` و`std/audio.yev` من موجات سابقة | فحوص engines2 |
| 10 الأمن والخصوصية والثقة | Diagnostics redaction؛ `yevc mobile privacy` تقرير خصوصية + `PrivacyInfo.xcprivacy`؛ توقيع حزم Ed25519 وSBOM من موجات سابقة | mobile_test + e2e |
| 11 الأدوات والاختبار | `yevc mobile init/check/build/privacy/release/android/ios`؛ LSP/debug/profile/bench/fuzz من موجات سابقة | e2e كامل |
| 12 الحزم والإضافات | مدير حزم وسجل وتوقيع من موجات سابقة؛ إعلان صلاحيات/خصوصية في `yev.toml [mobile]` | e2e |
| 13 البناء والتوقيع والتوزيع | توليد AndroidManifest/Info.plist/PrivacyInfo من الإعلانات؛ تقرير جاهزية لكل artifact يسمّي الناقص؛ `yevc mobile build` يبني APK/AAB موقّعين بنفسه (emit-asm لكل ABI + NDK clang + javac/d8 + aapt2 + zipalign/apksigner + bundletool) بقالب bridge عام من الاسم/الحزمة/الأيقونة/الأذونات المعلنة فقط | e2e |
| 14 واجهات API المقترحة | أسماء `mob_*` و`mui_*` في std، وأوامر `yevc mobile` | الفحوص أعلاه |
| 17.1 التطبيق المرجعي | `examples/mobile_reference.yev` يجمع AppModel+Lifecycle+Permissions+Diagnostics من مصدر YEV واحد | `scripts/check_mobile.py` |

محركات الفصل 6 كلها لها الآن ملفات مستقلة (camera/photo/video/location/maps/sensors/bluetooth_nfc/biometric/contacts_calendar/files_share/haptics) ومعها secure_storage/ai/media_session/contracts/validation/testkit — التفاصيل والحدود في `docs/ENGINES_WAVE.md` والتحقق `python3 scripts/check_engines.py` (1,295 فحصًا).

التحقق الكلي: `python3 scripts/check_mobile.py` (يبني ويشغّل
الفحصين والتطبيق المرجعي ودورة CLI كاملة).

## الحدود بصراحة

- لا محوّل Android/iOS حي بعد: لا prompt أذونات حقيقي، لا تنفيذ
  خلفي فعلي، لا تسليم push، لا نافذة/لمس من نظام تشغيل. الإدخال
  يُحقن برمجيًا وهي نفس النداءات التي سيجريها المحوّل مستقبلًا.
  نتائج نظام التشغيل مدخلات صريحة حتى لا تُخفى فروق المنصات.
- بناء APK/AAB من `yevc mobile build` يحتاج SDK/NDK/JDK 17+
  (وbundletool للـAAB؛ غيابه يُسمّى ولا يوقف الـAPK) ومفتاح
  توقيع خاص للنشر؛ iOS يحتاج
  macOS+Xcode+حساب Apple Developer — مستحيل في بيئة Linux هذه،
  وتقرير `mobile release` يقول ذلك صراحة بدل ادعاء الجاهزية.
- Android/AArch64 بناءً وتجميعًا فقط؛ لم يُشغَّل على جهاز فعلي هنا.
- الفحص الثابت وتقرير الخصوصية على قدر صدق إعلانات `yev.toml`،
  وليسا بديلًا عن استبيانات المتاجر أو استشارة قانونية.
- خط الواجهات bitmap لاتيني، قياس النص تقريبي، لا تشكيل عربي بعد،
  الصور placeholder بلا فك ترميز PNG/JPEG، لا حركات انتقالية
  للنوافذ ولا قصور ذاتي للتمرير.
- إخفاء الأسرار heuristic محافظ (قد يخفي رقم طلب طويل)؛ الروابط
  العميقة لا تفك percent-encoding.
- حسابات Play/Apple لا تُتحقق محليًا وتظهر دائمًا كعنصر ناقص.
