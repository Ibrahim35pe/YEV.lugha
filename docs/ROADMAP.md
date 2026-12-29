# خارطة طريق YEV

> **لقطة أرشيفية:** هذه الوثيقة تسجل حالة وقت كتابتها، وليست مرجع الحالة الحالية. الحالة الحالية في `README.md` و`docs/std/STATUS.md` و`docs/REVIEW-REPORT-2026-12-29.md`.


| المرحلة | المحتوى | معيار الخروج |
|---|---|---|
| **M0 — المواصفة** ✅ | تجميد MVP: قواعد، أنواع، ملكية، YIR، ABI، اختبارات قبول | هذه الوثائق + `scripts/check_m0.py` ناجح |
| **M1 — نواة اللغة** ✅ | Lexer، Parser، AST، محلل أسماء/أنواع/ملكية، تشخيصات | اختبارات القبول الخاطئة تُرفض بأكوادها |
| **M2 — مترجم أولي** ✅ | توليد YIR + مدقق + Backend انتقالي للهدف الأول | اختبارات القبول الصحيحة تعمل بمخرجاتها |
| **M3 — Core/Runtime + Backend أصلي** ✅ x86_64 (AArch64 لاحقًا) | وقت تشغيل YEV syscall-only، Backend x86_64، Assembler/Linker خاصان | برنامج CLI أصلي بلا أدوات لغة أخرى في المسار ✅ |
| **M4 — ABI/Debugger** ✅ أساسي | تثبيت ABI 0 (خانات 8 بايت)، جدول رموز ELF، خريطة تصحيح YDI 0.1 | رموز `_YEV` ظاهرة بـnm، خريطة تصحيح مولّدة |
| **M5 — Self-hosting** 🔄 Stage 1 | Lexer وParser ومترجم فرعي Int بـYEV (`selfhost/`) | إعادة بناء كاملة قابلة لإعادة الإنتاج — لم تكتمل بعد |
| **M6 — Android ثم iOS** 🔄 Android بناءً | Backend AArch64 + جسر NativeActivity + APK موقّع؛ iOS محظور هنا (لا macOS/Xcode) | تطبيق يعمل على جهاز فعلي — لم يُتحقق بعد (لا جهاز/محاكي) |
| **M7 — الحزم والأدوات** 🔄 محليًا | import وحدات وحزم `pkg:`، yev.toml/yev.lock، new/build/test/fmt/lint/doc/publish/add، سجل محلي | سجل حزم عام منشور — لم يُبنَ بعد |
| **M8 — محركات متقدمة** 🔄 | std بـYEV: math/text/kv/json/sort/collections/encoding/csv/hash/http + TCP عميل/خادم | محرك UI/رسوميات — لم يُبنَ بعد |
| **M9 — Studio والنظام** 🔄 أساس | خادم LSP: تشخيصات/hover/definition/completion | واجهة Studio كاملة — لم تُبنَ بعد |

Bootstrap: Stage 0 مترجم Rust مضيف → Stage 1 أجزاء بـYEV →
Stage 2 مترجم YEV يبني نفسه → Stage 3 إعادة إنتاج نظيفة موثقة →
Stage 4 Backend/Assembler/Linker أصليون في المسار المستقر.


## التعمق (2026-12-25)

موجات لغة/منصة/أدوات فوق الأسس، موثقة ومختبَرة في `docs/DEEP.md`
و`scripts/check_deep.py`: impl/class/interface/trait/generics/closures/
tuples/`?`/f-strings/بتات/spawn-join، builtins منصة وطرق List/String،
محرك HTTP بـYEV، محسن YIR `--opt`، توثيق `yevc doc`، سجل حزم محلي.

## الموجة التالية (2026-12-25)

قنوات Channels MPMC في اللغة، محركا gfx/ui + datetime/random/regex
بـYEV، parser ذاتي يغطي النحو العميق + checker ذاتي جديد، سجل حزم
HTTP ببصمات + YEV Studio ويب. موثقة في `docs/NEXT.md` ومختبَرة بـ
`scripts/check_next.py`.

## موجة مطابقة الوثيقة (2026-12-25)

مصفوفة فصلًا فصلًا في `docs/SPEC_COVERAGE.md` (31 فصلًا: منفذ 3
وثائقية، جزئي 27، ناقص 1). أُكمل أكبر الناقص القابل للاختبار:
async/await وdefer وselect/guard، ثمانية محركات std جديدة
(animation/state/navigation/accessibility/localization/media/
observability/graphics3d)، توقيع حزم Ed25519 وsbom/audit/bench/
trace/profile/debug، إصلاح List<Float>، ومترجم ذاتي موسع بنقطة
ثبات مطابقة حرفيًا. موثقة في `docs/SPEC_WAVE.md` ومختبَرة بـ
`scripts/check_spec.py`.
