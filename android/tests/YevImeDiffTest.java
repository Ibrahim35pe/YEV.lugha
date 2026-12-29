package com.yev.tasks;

/**
 * Host test for YevImeDiff (pure Java, no Android).
 * Run: javac -encoding UTF-8 -d /tmp/ime-test \
 *   android/java/com/yev/tasks/YevImeDiff.java \
 *   android/tests/YevImeDiffTest.java \
 *   && java -cp /tmp/ime-test com.yev.tasks.YevImeDiffTest
 */
public final class YevImeDiffTest {
    private static int passed;
    private static int failed;

    private static void check(String name, String before,
                              String after) {
        int[] d = YevImeDiff.diff(before, after);
        // Apply the delta the way the bridge does: delete
        // codepoints before the cursor (end of common
        // prefix), then insert.
        int prefixChars = d[1];
        int deleteEnd = prefixChars;
        int remaining = d[0];
        while (remaining > 0 && deleteEnd < before.length()) {
            deleteEnd += Character.charCount(
                before.codePointAt(deleteEnd));
            remaining--;
        }
        String applied = before.substring(0, prefixChars)
            + after.substring(d[1], d[2])
            + before.substring(deleteEnd);
        if (applied.equals(after) && remaining == 0) {
            passed++;
            System.out.println("ok - " + name);
        } else {
            failed++;
            System.out.println("FAIL - " + name
                + " applied=[" + applied + "] want=["
                + after + "]");
        }
    }

    public static void main(String[] args) {
        check("arabic append", "مرحب", "مرحبا");
        check("arabic composing replace", "مرح", "مرحبًا");
        check("arabic delete", "مرحبا", "مرحب");
        check("english append", "hel", "hello");
        check("english autocorrect", "teh", "the");
        check("mixed arabic english", "مهمة task",
              "مهمة task جديدة");
        check("emoji insert", "أهلا ", "أهلا 🔥");
        check("emoji replace", "أهلا 🔥", "أهلا ✅");
        check("empty to arabic", "", "نبض");
        check("arabic to empty", "نبض", "");
        check("no change", "سوقنا", "سوقنا");
        check("surrogate boundary", "a🔥b", "a🔥🔥b");
        System.out.println("CHECKS passed=" + passed
            + " failed=" + failed);
        if (failed > 0) {
            System.exit(1);
        }
        System.out.println("IME DIFF HOST TEST PASSED");
    }
}
