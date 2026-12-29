package com.yev.tasks;

/**
 * Pure-Java text diff for the IME editor bridge.
 *
 * The hidden platform editor (YevActivity) owns the IME
 * composing region; YEV owns the draft. Each editor change
 * is turned into "delete N codepoints before the cursor,
 * then insert this text", which the C bridge applies
 * through the existing yev_android_key(DEL) /
 * yev_android_text contract. Arabic composing updates,
 * autocorrect replacements and emoji all reduce to this
 * delta, so no commit text is ever appended twice.
 *
 * No Android imports: host-tested on the JVM
 * (android/tests/YevImeDiffTest.java).
 */
final class YevImeDiff {
    private YevImeDiff() {
    }

    /**
     * Returns {deleteCodepoints, insertStart, insertEnd}:
     * applying the delta to {@code before} (delete that many
     * codepoints from the end of the common prefix, then
     * insert {@code after.substring(insertStart, insertEnd)})
     * yields {@code after}. Boundaries never split a
     * surrogate pair.
     */
    static int[] diff(String before, String after) {
        if (before == null) {
            before = "";
        }
        if (after == null) {
            after = "";
        }
        int maxPrefix = Math.min(before.length(),
                                 after.length());
        int prefix = 0;
        while (prefix < maxPrefix
                && before.charAt(prefix)
                    == after.charAt(prefix)) {
            prefix++;
        }
        // Do not split a surrogate pair at the boundary.
        if (prefix > 0 && prefix < before.length()
                && Character.isHighSurrogate(
                    before.charAt(prefix - 1))
                && Character.isLowSurrogate(
                    before.charAt(prefix))) {
            prefix--;
        }
        int maxSuffix = Math.min(before.length() - prefix,
                                 after.length() - prefix);
        int suffix = 0;
        while (suffix < maxSuffix
                && before.charAt(before.length() - 1
                                 - suffix)
                    == after.charAt(after.length() - 1
                                    - suffix)) {
            suffix++;
        }
        if (suffix > 0
                && before.length() - suffix > prefix
                && Character.isLowSurrogate(
                    before.charAt(before.length() - suffix))
                && Character.isHighSurrogate(
                    before.charAt(before.length() - suffix
                                  - 1))) {
            suffix--;
        }
        int deleteEnd = before.length() - suffix;
        int deleteCp = before.codePointCount(prefix,
                                             deleteEnd);
        int insertEnd = after.length() - suffix;
        return new int[] {deleteCp, prefix, insertEnd};
    }
}
