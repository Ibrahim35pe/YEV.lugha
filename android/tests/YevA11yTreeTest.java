package com.yev.tasks;

import java.util.List;

/**
 * Host test for YevA11yTree (pure Java, no Android runtime).
 * Compiled and run by scripts/check_deepen11_android.py.
 */
public final class YevA11yTreeTest {
    private static int passed = 0;
    private static int failed = 0;

    private static void check(String name, boolean cond) {
        if (cond) {
            passed++;
            System.out.println("ok - " + name);
        } else {
            failed++;
            System.out.println("FAIL - " + name);
        }
    }

    public static void main(String[] args) {
        // root(main) > button + checkbox(checked) + textfield
        // state bits: enabled=1 focusable=2 clickable=4
        // long=8 editable=16 checkable=64 checked=128
        // input-focused=512 a11y-focused=1024
        String encoded =
            "0|-1|0|15|مهامي|||1|0|0|360|640|0|0\n"
            + "1|0|5|2|إضافة|||15|16|100|80|48|0|0\n"
            + "2|0|9|6|شراء حليب %7C عاجل|||207|16|160|328|48|0|0\n"
            + "3|0|3|10|مهمة جديدة|نص%0Aسطر|تلميح|529|16|60|240|48|0|0\n"
            + "broken line\n"
            + "4|0|7|1|المتبقية: 2|||1|16|40|200|24|0|0\n";
        YevA11yTree tree = YevA11yTree.parse(encoded);
        check("parses valid lines, skips broken",
              tree.size() == 5);
        check("root found", tree.root() != null
              && tree.root().index == 0);
        check("children linked", tree.root().children.size() == 4);
        YevA11yTree.Node checkbox = tree.byIndex(2);
        check("escaped pipe unescaped",
              checkbox != null
                  && checkbox.label.equals("شراء حليب | عاجل"));
        check("checked state decoded",
              checkbox != null
                  && checkbox.has(YevA11yTree.STATE_CHECKABLE)
                  && checkbox.has(YevA11yTree.STATE_CHECKED));
        YevA11yTree.Node field = tree.byIndex(3);
        check("escaped newline unescaped",
              field != null && field.value.equals("نص\nسطر"));
        check("input focus found",
              tree.inputFocusedIndex() == 3);
        check("no a11y focus initially",
              tree.accessibilityFocusedIndex() == -1);
        check("bounds in dp preserved",
              checkbox != null && checkbox.w == 328
                  && checkbox.h == 48);
        check("find by text (arabic)",
              tree.findByText("حليب").size() == 1);
        check("find by text (absent)",
              tree.findByText("غير موجود").isEmpty());
        check("class names by role",
              YevA11yTree.classNameForRole(2)
                  .equals("android.widget.Button")
              && YevA11yTree.classNameForRole(6)
                  .equals("android.widget.CheckBox")
              && YevA11yTree.classNameForRole(10)
                  .equals("android.widget.EditText"));

        List<Integer> buttonActions =
            YevA11yTree.actionsFor(tree.byIndex(1));
        check("button advertises click + long click",
              buttonActions.contains(
                  Integer.valueOf(YevA11yTree.ACTION_CLICK))
              && buttonActions.contains(Integer.valueOf(
                  YevA11yTree.ACTION_LONG_CLICK)));
        List<Integer> fieldActions =
            YevA11yTree.actionsFor(field);
        check("textfield advertises set-text",
              fieldActions.contains(Integer.valueOf(
                  YevA11yTree.ACTION_SET_TEXT)));
        YevA11yTree.Node disabled =
            YevA11yTree.parse("0|-1|0|2|معطّل|||14|0|0|10|10|0|0\n")
                .byIndex(0);
        List<Integer> disabledActions =
            YevA11yTree.actionsFor(disabled);
        check("disabled node never advertises click",
              !disabledActions.contains(
                  Integer.valueOf(YevA11yTree.ACTION_CLICK)));

        check("empty tree parses",
              YevA11yTree.parse("").size() == 0
              && YevA11yTree.parse(null).size() == 0);
        check("unknown index is null", tree.byIndex(99) == null);

        // closure59-d: malformed-line flood and overlong
        // lines are bounded, valid nodes after them in
        // range still parse.
        StringBuilder flood = new StringBuilder();
        for (int i = 0; i < 40000; i++) {
            flood.append("broken\n");
        }
        flood.append("0|-1|0|15|root|||1|0|0|10|10|0|0\n");
        check("malformed flood bounded",
              YevA11yTree.parse(flood.toString()).size()
                  == 0);
        StringBuilder big = new StringBuilder(
            "0|-1|0|15|");
        for (int i = 0; i < 20000; i++) {
            big.append('x');
        }
        big.append("|||1|0|0|10|10|0|0\n");
        big.append("1|-1|0|15|root|||1|0|0|10|10|0|0\n");
        YevA11yTree bigTree =
            YevA11yTree.parse(big.toString());
        check("overlong line skipped, next parses",
              bigTree.size() == 1
                  && bigTree.byIndex(1) != null);

        // closure60-d: multiple roots (orphan detached
        // by parse) are all advertised; case-insensitive
        // search still matches ASCII + Arabic.
        YevA11yTree multi = YevA11yTree.parse(
            "0|-1|0|15|Main|||1|0|0|10|10|0|0\n"
            + "1|99|0|2|Orphan Save|||15|0|0|10|10|0|0\n"
            + "2|0|0|1|child|||1|0|0|10|10|0|0\n");
        check("multiple roots advertised",
              multi.roots().size() == 2
              && multi.roots().get(0).index == 0
              && multi.roots().get(1).index == 1);
        check("find by text case-insensitive",
              multi.findByText("orphan save").size() == 1
              && multi.findByText("MAIN").size() == 1
              && multi.findByText("absent").isEmpty());

        // closure64-d: spoken state follows the
        // locale (Arabic only for Arabic locales);
        // a progress bar is not an adjustable SeekBar.
        java.util.Locale previousLocale =
            java.util.Locale.getDefault();
        java.util.Locale.setDefault(
            new java.util.Locale("ar"));
        check("arabic locale state described in arabic",
              "\u0645\u0648\u0633\u0651\u0639".equals(
                  YevA11yTree.stateDescriptionFor(
                      YevA11yTree.parse(
                          "0|-1|0|2|x|||32783|0|0|10|10|0|0\n")
                          .byIndex(0))));
        java.util.Locale.setDefault(
            java.util.Locale.ENGLISH);
        check("english locale state described in english",
              "On".equals(YevA11yTree.stateDescriptionFor(
                  YevA11yTree.parse(
                      "0|-1|0|8|Dark|||193|0|0|10|10|0|0\n")
                      .byIndex(0)))
              && "Expanded, Required".equals(
                  YevA11yTree.stateDescriptionFor(
                      YevA11yTree.parse(
                          "0|-1|0|2|x|||40963|0|0|10|10|0|0\n")
                          .byIndex(0))));
        java.util.Locale.setDefault(
            new java.util.Locale("ar"));
        check("progressbar class is not seekbar",
              "android.widget.ProgressBar".equals(
                  YevA11yTree.classNameForRole(
                      YevA11yTree.ROLE_PROGRESSBAR))
              && "android.widget.SeekBar".equals(
                  YevA11yTree.classNameForRole(
                      YevA11yTree.ROLE_SLIDER)));
        // closure61-d: text search honours the subtree
        // scope; expanded/required state is spoken.
        YevA11yTree scoped = YevA11yTree.parse(
            "0|-1|0|15|Main|||1|0|0|10|10|0|0\n"
            + "1|0|0|11|Save list|||1|0|0|10|10|0|0\n"
            + "2|1|0|2|Save|||15|0|0|10|10|0|0\n"
            + "3|0|0|2|Save other|||15|0|0|10|10|0|0\n");
        check("find by text scoped to subtree",
              scoped.findByText("save", 1).size() == 2
              && scoped.findByText("save", 3).size() == 1
              && scoped.findByText("save", -1).size() == 3
              && scoped.findByText("save", 99).isEmpty());
        YevA11yTree.Node expanded =
            YevA11yTree.parse(
                "0|-1|0|2|قائمة|||32783|0|0|10|10|0|0\n")
                .byIndex(0);
        check("expanded state described",
              "موسّع".equals(
                  YevA11yTree.stateDescriptionFor(
                      expanded)));
        YevA11yTree.Node required =
            YevA11yTree.parse(
                "0|-1|0|10|الاسم|||8209|0|0|10|10|0|0\n")
                .byIndex(0);
        check("required state described",
              "مطلوب".equals(
                  YevA11yTree.stateDescriptionFor(
                      required)));
        check("plain node has no state description",
              YevA11yTree.stateDescriptionFor(
                  scoped.byIndex(2)) == null);
        check("switch state still described",
              YevA11yTree.stateDescriptionFor(
                  YevA11yTree.parse(
                      "0|-1|0|8|وضع|||193|0|0|10|10|0|0\n")
                      .byIndex(0)) != null);

        // closure65-d: scoped search over a deep chain
        // (subtree collected once, not an ancestor walk
        // per node): matches only inside the scope.
        StringBuilder deep = new StringBuilder();
        for (int i = 0; i < 4000; i++) {
            deep.append(i).append('|').append(i - 1)
                .append("|0|1|")
                .append(i % 1000 == 0 ? "needle" : "node")
                .append("|||1|0|0|10|10|0|0\n");
        }
        YevA11yTree chain = YevA11yTree.parse(
                deep.toString());
        check("deep chain scoped find by text",
              chain.findByText("needle", 1500).size() == 2
              && chain.findByText("needle", -1).size() == 4
              && chain.findByText("needle", 3999)
                      .isEmpty());

        // closure66-d: adversarial text search. The
        // naive offset scan took 12.2 s host-side for
        // 2000 nodes with 4096-char 'a' labels against
        // an 'a'*511+'b' query; KMP must answer the
        // same (no match, and a match where the 'b'
        // actually is) without the quadratic blowup.
        // Case folding keeps regionMatches semantics
        // for Kelvin sign / long s / dotless i.
        StringBuilder adv = new StringBuilder();
        StringBuilder aLabel = new StringBuilder();
        for (int i = 0; i < 4096; i++) {
            aLabel.append('a');
        }
        for (int i = 0; i < 2000; i++) {
            adv.append(i).append("|-1|0|1|")
                .append(i == 1999
                        ? aLabel.substring(0, 4095) + "b"
                        : aLabel.toString())
                .append("|||1|0|0|10|10|0|0\n");
        }
        adv.append("2000|-1|0|1|")
            .append("\u212aelvin \u017fecret \u0131spanak")
            .append("|||1|0|0|10|10|0|0\n");
        YevA11yTree advTree = YevA11yTree.parse(
                adv.toString());
        StringBuilder aQuery = new StringBuilder();
        for (int i = 0; i < 511; i++) {
            aQuery.append('a');
        }
        long advStart = System.nanoTime();
        boolean advOk = advTree.findByText(
                    aQuery.toString() + "c").isEmpty()
                && advTree.findByText(
                    aQuery.toString() + "b").size() == 1
                && advTree.findByText("KELVIN SECRET")
                        .size() == 1
                && advTree.findByText("ISPANAK")
                        .size() == 1;
        long advMs = (System.nanoTime() - advStart)
                / 1000000;
        check("adversarial find by text is linear",
              advOk && advMs < 5000);

        java.util.Locale.setDefault(previousLocale);
        System.out.println("CHECKS passed=" + passed
                           + " failed=" + failed);
        if (failed == 0) {
            System.out.println("A11Y TREE HOST TEST PASSED");
            return;
        }
        System.exit(1);
    }
}
