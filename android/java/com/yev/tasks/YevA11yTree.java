package com.yev.tasks;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * Pure-Java model of the YEV semantic tree, parsed from the
 * line format yev_android_a11y_tree() produces (see
 * android/app/yev_tasks.yev). No Android imports: the parsing,
 * role mapping and advertised-action rules are host-tested
 * (android/tests/YevA11yTreeTest.java); YevActivity turns
 * these nodes into AccessibilityNodeInfo objects for TalkBack.
 *
 * Line format:
 *   index|parent|mui_id|role|label|value|hint|state_bits|
 *   x|y|w|h|live|level[|range_min|range_max|range_current]
 * The range triple (closure stage 10) is present for
 * slider/progress nodes; older 14-field lines still parse.
 *   x|y|w|h|live|level[|range_min|range_max|range_now]
 * The three range fields (slider/progress, stage 11) are
 * optional so older producers still parse.
 * label/value/hint are percent-escaped (%25 %7C %0A %0D).
 * Bounds are dp. Roles mirror std/accessibility.yev A11Y_ROLE_*.
 */
public final class YevA11yTree {
    // State bits (mirror yev_a11y_state_bits in the YEV app).
    public static final int STATE_ENABLED = 1;
    public static final int STATE_FOCUSABLE = 2;
    public static final int STATE_CLICKABLE = 4;
    public static final int STATE_LONG_CLICKABLE = 8;
    public static final int STATE_EDITABLE = 16;
    public static final int STATE_PASSWORD = 32;
    public static final int STATE_CHECKABLE = 64;
    public static final int STATE_CHECKED = 128;
    public static final int STATE_SELECTED = 256;
    public static final int STATE_INPUT_FOCUSED = 512;
    public static final int STATE_A11Y_FOCUSED = 1024;
    public static final int STATE_SCROLLABLE = 2048;
    public static final int STATE_HEADING = 4096;
    public static final int STATE_REQUIRED = 8192;
    public static final int STATE_INVALID = 16384;
    public static final int STATE_EXPANDED = 32768;

    // Roles (std/accessibility.yev A11Y_ROLE_*).
    public static final int ROLE_NONE = 0;
    public static final int ROLE_TEXT = 1;
    public static final int ROLE_BUTTON = 2;
    public static final int ROLE_LINK = 3;
    public static final int ROLE_HEADING = 4;
    public static final int ROLE_IMAGE = 5;
    public static final int ROLE_CHECKBOX = 6;
    public static final int ROLE_RADIO = 7;
    public static final int ROLE_SWITCH = 8;
    public static final int ROLE_SLIDER = 9;
    public static final int ROLE_TEXTFIELD = 10;
    public static final int ROLE_LIST = 11;
    public static final int ROLE_LISTITEM = 12;
    public static final int ROLE_TAB = 13;
    public static final int ROLE_NAVIGATION = 14;
    public static final int ROLE_MAIN = 15;
    public static final int ROLE_DIALOG = 16;
    public static final int ROLE_ALERT = 17;
    public static final int ROLE_PROGRESSBAR = 18;

    // AccessibilityNodeInfo action ids we may advertise.
    public static final int ACTION_FOCUS = 1;
    public static final int ACTION_CLEAR_FOCUS = 2;
    public static final int ACTION_CLICK = 16;
    public static final int ACTION_LONG_CLICK = 32;
    public static final int ACTION_ACCESSIBILITY_FOCUS = 64;
    public static final int ACTION_CLEAR_ACCESSIBILITY_FOCUS = 128;
    public static final int ACTION_SCROLL_FORWARD = 4096;
    public static final int ACTION_SCROLL_BACKWARD = 8192;
    public static final int ACTION_SET_TEXT = 2097152;

    public static final class Node {
        public int index;
        public int parent;
        public int muiId;
        public int role;
        public String label = "";
        public String value = "";
        public String hint = "";
        public int state;
        public int x;
        public int y;
        public int w;
        public int h;
        public int live;
        public int level;
        public int rangeMin;
        public int rangeMax;
        public int rangeCurrent;
        public boolean hasRange;
        public int rangeNow;
        public final List<Integer> children =
            new ArrayList<Integer>();

        public boolean has(int bit) {
            return (state & bit) != 0;
        }
    }

    private final List<Node> nodes = new ArrayList<Node>();
    // closure53-d: byIndex was a linear scan, called per
    // node while linking children (O(n^2) parse) and per
    // TalkBack query; a large list screen made every
    // binder query walk the whole tree.
    private final Map<Integer, Node> byIndexMap =
        new HashMap<Integer, Node>();

    private YevA11yTree() {
    }

    /** Parse the encoded tree; malformed lines are skipped,
     * never fatal (a broken node must not crash TalkBack). */
    public static YevA11yTree parse(String encoded) {
        YevA11yTree tree = new YevA11yTree();
        if (encoded == null || encoded.length() == 0) {
            return tree;
        }
        // closure57-d: split("\n") materialised every
        // line before the node cap below could stop the
        // loop, so an unbounded list screen allocated an
        // array (and a String per line) for the whole
        // tree on a binder thread. Walk lines in place
        // and stop at the cap.
        int pos = 0;
        int lines = 0;
        while (pos <= encoded.length()) {
            // closure59-d: the node cap below counts
            // only VALID nodes, so a tree string full of
            // malformed lines (the native copy allows
            // 64 MiB) was walked line by line with a
            // substring allocation each, unbounded, on
            // the TalkBack binder thread. Bound the lines
            // scanned (4x the node cap) and skip overlong
            // lines without splitting/unescaping them:
            // spoken text is capped at 4096 chars per
            // field, so no legitimate line is near this.
            if (++lines > 32768) {
                break;
            }
            // closure53-d: cap the node count. The encoded
            // tree is app-generated, but an unbounded list
            // screen parsed/held without limit on a binder
            // thread; TalkBack cannot usefully walk more
            // nodes than this anyway.
            if (tree.nodes.size() >= 8192) {
                break;
            }
            int nl = encoded.indexOf('\n', pos);
            int lineEnd = nl < 0 ? encoded.length() : nl;
            // closure60-d: the length check ran AFTER
            // substring, so one overlong line (the native
            // copy allows 64 MiB) was still copied whole
            // on the TalkBack binder thread before being
            // skipped -- the allocation closure59-d meant
            // to bound. Measure in place, copy only a
            // line that will actually be parsed.
            if (lineEnd - pos > 16384) {
                pos = nl < 0 ? encoded.length() + 1 : nl + 1;
                continue;
            }
            String line = encoded.substring(pos, lineEnd);
            pos = nl < 0 ? encoded.length() + 1 : nl + 1;
            Node node = parseLine(line);
            if (node == null || node.index < 0) {
                // closure54-d: a negative index collides
                // with HOST_VIEW_ID (-1) and addChild(-1)
                // is out of contract for TalkBack.
                continue;
            }
            // closure53-d: a duplicate index made byIndex
            // return the first node while children linked
            // to it too -- TalkBack saw one node with
            // another's children. First wins, rest skip.
            if (tree.byIndexMap.containsKey(
                    Integer.valueOf(node.index))) {
                continue;
            }
            tree.nodes.add(node);
            tree.byIndexMap.put(Integer.valueOf(node.index),
                                node);
        }
        // closure55-d: the cycle check walked every
        // node's full ancestor chain (O(n^2) HashMap
        // lookups; a deep 8192-node tree took seconds on
        // the TalkBack binder thread). One marking pass
        // is O(n): nodes proven acyclic are remembered,
        // and a walk that revisits a node in its own
        // path detaches the link that closes the cycle
        // (closure53-d: TalkBack's hierarchy walk loops
        // on a parent cycle; closure54-d: an orphan
        // kept its missing parent id, so setParent()
        // named a virtual view that does not exist --
        // detach to a root instead).
        java.util.Set<Integer> proven =
            new java.util.HashSet<Integer>();
        java.util.Set<Integer> path =
            new java.util.HashSet<Integer>();
        java.util.List<Node> walked =
            new ArrayList<Node>();
        for (int i = 0; i < tree.nodes.size(); i++) {
            Node node = tree.nodes.get(i);
            if (proven.contains(
                    Integer.valueOf(node.index))) {
                continue;
            }
            path.clear();
            walked.clear();
            Node cur = node;
            while (cur != null && cur.parent >= 0
                    && !proven.contains(
                        Integer.valueOf(cur.index))) {
                if (!path.add(
                        Integer.valueOf(cur.index))) {
                    // cur is already in this walk: its
                    // parent link is part of a cycle.
                    // Detach cur to a root (the same node
                    // the old per-node walk detached).
                    cur.parent = -1;
                    break;
                }
                walked.add(cur);
                Node parent = tree.byIndex(cur.parent);
                if (parent == null || parent == cur) {
                    cur.parent = -1;
                    break;
                }
                cur = parent;
            }
            for (int j = 0; j < walked.size(); j++) {
                proven.add(Integer.valueOf(
                    walked.get(j).index));
            }
        }
        for (int i = 0; i < tree.nodes.size(); i++) {
            Node node = tree.nodes.get(i);
            Node parent = node.parent < 0
                ? null : tree.byIndex(node.parent);
            if (parent != null && parent != node) {
                parent.children.add(
                    Integer.valueOf(node.index));
            } else {
                node.parent = -1;
            }
        }
        return tree;
    }

    private static Node parseLine(String line) {
        if (line == null || line.length() == 0) {
            return null;
        }
        // -1 keeps trailing empty fields.
        String[] f = line.split("\\|", -1);
        if (f.length != 14 && f.length != 17) {
            return null;
        }
        try {
            Node node = new Node();
            node.index = Integer.parseInt(f[0]);
            node.parent = Integer.parseInt(f[1]);
            node.muiId = Integer.parseInt(f[2]);
            node.role = Integer.parseInt(f[3]);
            // closure54-d: cap spoken text per node; an
            // unbounded label/value was parcelled whole
            // to the a11y service per query (binder size).
            node.label = capText(unescape(f[4]));
            node.value = capText(unescape(f[5]));
            node.hint = capText(unescape(f[6]));
            node.state = Integer.parseInt(f[7]);
            node.x = Integer.parseInt(f[8]);
            node.y = Integer.parseInt(f[9]);
            node.w = Integer.parseInt(f[10]);
            node.h = Integer.parseInt(f[11]);
            node.live = Integer.parseInt(f[12]);
            node.level = Integer.parseInt(f[13]);
            if (f.length == 17) {
                node.rangeMin = Integer.parseInt(f[14]);
                node.rangeMax = Integer.parseInt(f[15]);
                node.rangeCurrent = Integer.parseInt(f[16]);
                node.hasRange = node.rangeMax > node.rangeMin
                    && (node.role == ROLE_SLIDER
                        || node.role == ROLE_PROGRESSBAR);
                if (node.rangeCurrent < node.rangeMin) {
                    node.rangeCurrent = node.rangeMin;
                }
                if (node.rangeCurrent > node.rangeMax) {
                    node.rangeCurrent = node.rangeMax;
                }
                node.rangeNow = Integer.parseInt(f[16]);
                // A degenerate or inverted range is not
                // advertised to TalkBack.
                node.hasRange = node.rangeMax > node.rangeMin
                    && (node.role == ROLE_SLIDER
                        || node.role == ROLE_PROGRESSBAR);
                if (node.rangeNow < node.rangeMin) {
                    node.rangeNow = node.rangeMin;
                }
                if (node.rangeNow > node.rangeMax) {
                    node.rangeNow = node.rangeMax;
                }
            }
            if (node.w < 1) {
                node.w = 1;
            }
            if (node.h < 1) {
                node.h = 1;
            }
            // closure53-d: bounds were unclamped; x + w
            // near Integer.MAX_VALUE overflowed in the
            // shim's Rect math (inverted bounds TalkBack
            // cannot focus). dp geometry beyond any real
            // screen is clamped, not trusted.
            node.live = clamp(node.live, 0, 2);
            node.x = clamp(node.x, -100000, 100000);
            node.y = clamp(node.y, -100000, 100000);
            node.w = clamp(node.w, 1, 100000);
            node.h = clamp(node.h, 1, 100000);
            return node;
        } catch (NumberFormatException e) {
            return null;
        }
    }

    private static String capText(String s) {
        if (s.length() <= 4096) {
            return s;
        }
        int end = 4096;
        // closure55-d: do not split a surrogate pair;
        // a lone surrogate parcels/spoke as garbage.
        if (Character.isHighSurrogate(s.charAt(end - 1))) {
            end--;
        }
        return s.substring(0, end);
    }

    private static int clamp(int value, int lo, int hi) {
        return value < lo ? lo : (value > hi ? hi : value);
    }

    static String unescape(String s) {
        if (s.indexOf('%') < 0) {
            return s;
        }
        StringBuilder out = new StringBuilder(s.length());
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c == '%' && i + 2 < s.length()) {
                String code = s.substring(i + 1, i + 3);
                if ("25".equals(code)) {
                    out.append('%');
                    i += 2;
                    continue;
                }
                if ("7C".equals(code)) {
                    out.append('|');
                    i += 2;
                    continue;
                }
                if ("0A".equals(code)) {
                    out.append('\n');
                    i += 2;
                    continue;
                }
                if ("0D".equals(code)) {
                    out.append('\r');
                    i += 2;
                    continue;
                }
            }
            out.append(c);
        }
        return out.toString();
    }

    public int size() {
        return nodes.size();
    }

    public Node byIndex(int index) {
        return byIndexMap.get(Integer.valueOf(index));
    }

    public Node root() {
        for (int i = 0; i < nodes.size(); i++) {
            if (nodes.get(i).parent < 0) {
                return nodes.get(i);
            }
        }
        return nodes.isEmpty() ? null : nodes.get(0);
    }

    /** Node holding accessibility (TalkBack) focus, or -1. */
    public int accessibilityFocusedIndex() {
        for (int i = 0; i < nodes.size(); i++) {
            if (nodes.get(i).has(STATE_A11Y_FOCUSED)) {
                return nodes.get(i).index;
            }
        }
        return -1;
    }

    /** Node holding input focus, or -1. */
    public int inputFocusedIndex() {
        for (int i = 0; i < nodes.size(); i++) {
            if (nodes.get(i).has(STATE_INPUT_FOCUSED)) {
                return nodes.get(i).index;
            }
        }
        return -1;
    }

    /** Case-insensitive substring search over label+value,
     * for findAccessibilityNodeInfosByText. */
    public List<Integer> findByText(String query) {
        return findByText(query, -1);
    }

    /** closure61-d: findAccessibilityNodeInfosByText is
     * scoped to the subtree rooted at the virtual view
     * id the service asked about; the shim ignored the
     * scope and returned matches from the whole tree.
     * rootIndex < 0 searches everything (host); an
     * unknown root matches nothing. */
    public List<Integer> findByText(String query,
                                    int rootIndex) {
        List<Integer> out = new ArrayList<Integer>();
        if (query == null || query.length() == 0) {
            return out;
        }
        // closure53-d: an unbounded query from the a11y
        // service was copied whole per node; matching
        // must also stay locale-independent (Turkish
        // I/i), which regionMatches' character folding
        // is.
        if (query.length() > 512) {
            return out;
        }
        // closure60-d: lowercasing label+value allocated
        // two copies of every node's spoken text (up to
        // 8192 nodes x 4096 chars) on every TalkBack
        // search, on a binder thread. regionMatches
        // compares case-insensitively in place.
        if (rootIndex >= 0 && byIndex(rootIndex) == null) {
            return out;
        }
        // closure65-d: subtree membership was tested by
        // walking every node's full ancestor chain --
        // O(n^2) HashMap lookups on a deep tree (the
        // closure55-d cycle-check class, still present
        // here): a scoped TalkBack search over an
        // 8192-node chain stalled the binder thread.
        // Collect the subtree once, O(n).
        java.util.Set<Integer> subtree = null;
        if (rootIndex >= 0) {
            subtree = new java.util.HashSet<Integer>();
            java.util.ArrayDeque<Node> stack =
                new java.util.ArrayDeque<Node>();
            stack.push(byIndex(rootIndex));
            while (!stack.isEmpty()) {
                Node cur = stack.pop();
                if (!subtree.add(
                        Integer.valueOf(cur.index))) {
                    continue;
                }
                for (int i = 0; i < cur.children.size();
                        i++) {
                    Node child = byIndex(
                        cur.children.get(i).intValue());
                    if (child != null) {
                        stack.push(child);
                    }
                }
            }
        }
        // closure66-d: the substring test was the naive
        // scan -- regionMatches at every offset, each
        // comparing up to the whole query. A label of
        // 4096 'a' chars (the per-field cap) against a
        // 512-char query of 'a'*511+'b' (the query cap)
        // cost ~2M char compares per node; measured
        // 12.2 s for 2000 such nodes on the host, ~50 s
        // at the 8192-node cap, on the TalkBack binder
        // thread. KMP over case-folded chars is linear
        // in the text; the failure table is built once
        // per query, not per node.
        char[] folded = new char[query.length()];
        for (int i = 0; i < query.length(); i++) {
            folded[i] = foldCase(query.charAt(i));
        }
        int[] failure = new int[folded.length];
        for (int i = 1, k = 0; i < folded.length; i++) {
            while (k > 0 && folded[i] != folded[k]) {
                k = failure[k - 1];
            }
            if (folded[i] == folded[k]) {
                k++;
            }
            failure[i] = k;
        }
        for (int i = 0; i < nodes.size(); i++) {
            Node node = nodes.get(i);
            if (subtree != null && !subtree.contains(
                    Integer.valueOf(node.index))) {
                continue;
            }
            if (containsIgnoreCase(node.label, folded,
                                   failure)
                    || containsIgnoreCase(node.value,
                                          folded, failure)) {
                out.add(Integer.valueOf(node.index));
            }
        }
        return out;
    }

    // Case fold matching regionMatches(true, ...)
    // equivalence for the characters that occur in
    // spoken text: two chars fold equal when their
    // upper-case forms are equal (Kelvin sign / k,
    // long s / s, dotless i / I included).
    private static char foldCase(char c) {
        return Character.toLowerCase(
            Character.toUpperCase(c));
    }

    /** Spoken state for TalkBack (API 30 state
     * description), or null when the node has none.
     * closure61-d: STATE_EXPANDED and STATE_REQUIRED
     * were computed by every app, carried in the tree
     * format and parsed here, then dropped -- an open
     * dropdown/dialog and a required field announced
     * exactly like a closed/optional one. */
    public static String stateDescriptionFor(Node node) {
        // closure64-d: the spoken state was Arabic in
        // every generated app (the template transform
        // localises the notification/share strings but
        // never reached this file), so TalkBack on an
        // English phone announced Arabic state words.
        // Arabic stays for Arabic locales; every other
        // locale gets English, like the rest of the
        // generated template.
        boolean arabic = "ar".equals(
            java.util.Locale.getDefault().getLanguage());
        StringBuilder out = new StringBuilder();
        if (node.role == ROLE_SWITCH) {
            out.append(node.has(STATE_CHECKED)
                ? (arabic ? "مفعّل" : "On")
                : (arabic ? "متوقف" : "Off"));
        } else if (node.has(STATE_CHECKABLE)) {
            out.append(node.has(STATE_CHECKED)
                ? (arabic ? "منجزة" : "Done")
                : (arabic ? "غير منجزة" : "Not done"));
        } else if (node.role == ROLE_TAB) {
            out.append(node.has(STATE_SELECTED)
                ? (arabic ? "محدد" : "Selected")
                : (arabic ? "غير محدد" : "Not selected"));
        }
        if (node.has(STATE_EXPANDED)) {
            if (out.length() > 0) {
                out.append(arabic ? "، " : ", ");
            }
            out.append(arabic ? "موسّع" : "Expanded");
        }
        if (node.has(STATE_REQUIRED)) {
            if (out.length() > 0) {
                out.append(arabic ? "، " : ", ");
            }
            out.append(arabic ? "مطلوب" : "Required");
        }
        return out.length() == 0 ? null : out.toString();
    }

    // KMP scan (closure66-d, see findByText): folded
    // is the case-folded query, failure its prefix
    // function. Linear in the text length.
    private static boolean containsIgnoreCase(
            String text, char[] folded, int[] failure) {
        if (folded.length == 0) {
            return true;
        }
        int k = 0;
        for (int i = 0; i < text.length(); i++) {
            char c = foldCase(text.charAt(i));
            while (k > 0 && c != folded[k]) {
                k = failure[k - 1];
            }
            if (c == folded[k]) {
                k++;
                if (k == folded.length) {
                    return true;
                }
            }
        }
        return false;
    }

    /** Every root node, in tree order. Orphans and cycle
     * members are detached to roots by parse(), so a
     * malformed/stale tree can have several; the host
     * must advertise all of them or TalkBack can never
     * reach the later subtrees (closure60-d: hostNodeInfo
     * added only root()). */
    public List<Node> roots() {
        List<Node> out = new ArrayList<Node>();
        for (int i = 0; i < nodes.size(); i++) {
            if (nodes.get(i).parent < 0) {
                out.add(nodes.get(i));
            }
        }
        if (out.isEmpty() && !nodes.isEmpty()) {
            out.add(nodes.get(0));
        }
        return out;
    }

    /** Android widget class name TalkBack uses for role
     * announcements and actions. */
    public static String classNameForRole(int role) {
        switch (role) {
        case ROLE_BUTTON:
        case ROLE_TAB:
            return "android.widget.Button";
        case ROLE_CHECKBOX:
            return "android.widget.CheckBox";
        case ROLE_RADIO:
            return "android.widget.RadioButton";
        case ROLE_SWITCH:
            return "android.widget.Switch";
        case ROLE_SLIDER:
            return "android.widget.SeekBar";
        case ROLE_PROGRESSBAR:
            // closure64-d: a progress bar announced as
            // SeekBar told TalkBack it is adjustable;
            // no scroll/adjust action is advertised or
            // implemented for it.
            return "android.widget.ProgressBar";
        case ROLE_TEXTFIELD:
            return "android.widget.EditText";
        case ROLE_IMAGE:
            return "android.widget.ImageView";
        case ROLE_LIST:
            return "android.widget.ListView";
        case ROLE_LINK:
            return "android.widget.TextView";
        default:
            return "android.view.View";
        }
    }

    /** Actions to advertise for a node: only ones the YEV
     * side actually implements for that node's state. A
     * disabled node advertises focus only, never click. */
    public static List<Integer> actionsFor(Node node) {
        List<Integer> out = new ArrayList<Integer>();
        out.add(Integer.valueOf(ACTION_ACCESSIBILITY_FOCUS));
        out.add(Integer.valueOf(
            ACTION_CLEAR_ACCESSIBILITY_FOCUS));
        if (!node.has(STATE_ENABLED)) {
            return out;
        }
        if (node.has(STATE_CLICKABLE)) {
            out.add(Integer.valueOf(ACTION_CLICK));
        }
        if (node.has(STATE_LONG_CLICKABLE)) {
            out.add(Integer.valueOf(ACTION_LONG_CLICK));
        }
        if (node.has(STATE_EDITABLE)) {
            out.add(Integer.valueOf(ACTION_SET_TEXT));
            out.add(Integer.valueOf(ACTION_FOCUS));
            out.add(Integer.valueOf(ACTION_CLEAR_FOCUS));
        }
        if (node.has(STATE_SCROLLABLE)) {
            out.add(Integer.valueOf(ACTION_SCROLL_FORWARD));
            out.add(Integer.valueOf(ACTION_SCROLL_BACKWARD));
        }
        return out;
    }
}
