# اختبارات YEV

- اختبارات المترجم والأدوات: `cargo test --bin yevc` من جذر المشروع.
- اختبارات الاستوديو: `cargo test --manifest-path studio/Cargo.toml`.
- فحوص الأمثلة والوثائق: `python3 scripts/gen_std_docs.py --check` و`scripts/check_closure_docs.py`.
- ملفات `.yev` هنا اختبارات قبول/محركات تقودها سكربتات `scripts/check_*.py`؛ ملف `.expected` بجانب الاختبار هو أوراكل المخرجات، وغيابه يعني فحص تجميع/رفض فقط لا مخرجات.
- اختبار تطبيق «تطبيق خارجي» الذاتي وقياس إطاره: `yevc run apps/external/src/main.yev` (يطبع `fails=` و`bench tab=`).
