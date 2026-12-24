# YIR 0.1 — التمثيل الوسيط (مجمّد في M0)

YIR تمثيل وسيط مستقل مملوك لـYEV، بين الواجهة الأمامية وأي Backend.
ليس LLVM IR ولا يتحول إليه في المسار الرسمي؛ أي جسر انتقالي في
Bootstrap لا يغير تعريف YIR.

## الشكل

- نصي في 0.1 (قابل للقراءة والاختبار الذهبي)، وحدة واحدة لكل ملف مصدر.
- صيغة SSA: كل قيمة مؤقتة `%n` تُعرّف مرة واحدة، وكتل أساسية موسومة.
- الترويسة إلزامية: `; yir 0.1` ثم `target x86_64-unknown-linux-gnu`.

```text
; yir 0.1
target x86_64-unknown-linux-gnu

fn @main() -> i64 {
entry:
  %1 = const i64 40
  %2 = const i64 2
  %3 = add.checked i64 %1, %2
  ret i64 %3
}
```

## الأنواع

`i64` (Int) · `f64` (Float) · `bool` · `unit` · `ptr` (String/List/struct/enum
بالملكية، تخطيطها في `ABI.md`) · `ref` (استعارة، لا تُخزن ولا تهرب).

## التعليمات (0.1)

| الفئة | التعليمات |
|---|---|
| ثوابت | `const`, `const.str "..."` |
| حساب مفحوص | `add.checked`, `sub.checked`, `mul.checked`, `div.checked`, `rem.checked`, `neg.checked` |
| حساب عشري | `fadd`, `fsub`, `fmul`, `fdiv`, `fneg` |
| مقارنة/منطق | `cmp.eq/ne/lt/le/gt/ge`, `and`, `or`, `not` |
| تحويل | `i64.to.f64`, `f64.to.i64` |
| ذاكرة/ملكية | `alloc`, `drop`, `move`, `borrow`, `borrow.mut`, `field.ptr`, `load`, `store` |
| تحكم | `br label`, `br.cond bool, label, label`, `ret`, `unreachable` |
| استدعاء | `call @name(args)`, `call.rt @yev_rt_*` (وقت تشغيل: طباعة، List، panic) |
| enum | `enum.make tag, payload`, `enum.tag`, `enum.payload` |

## قواعد المدقق (إلزامية قبل Backend)

1. كل `%n` معرف مرة واحدة قبل استخدامه، وأنواع المعاملات متطابقة.
2. كل كتلة تنتهي بمنهِ واحد بالضبط (`br`/`br.cond`/`ret`/`unreachable`).
3. لا `ref` يُخزن في ذاكرة أو يُرجع من دالة.
4. كل قيمة مملوكة تُحرر (`drop`) مرة واحدة على كل مسار، أو تُنقل (`move`).
5. الحساب الصحيح بصيغة `.checked` فقط؛ لا تعليمة حساب صحيحة غير مفحوصة.
6. استدعاءات وقت التشغيل من قائمة `@yev_rt_*` الموثقة فقط.

YIR غير صالح = خطأ مترجم داخلي، لا يُمرر إلى Backend أبدًا.
