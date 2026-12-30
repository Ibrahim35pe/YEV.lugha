//! Closure72-c: mui live preview as a measure/arrange layout
//! pass, mirroring `std/mobile_ui.yev` instead of stacking
//! literal widgets in source order (closure71-c remainder).
//!
//! Design-parity contract (what the preview promises):
//! - The literal mui tree is rebuilt from the source: every
//!   constructor's parent argument, container nesting
//!   (column/row/stack/grid/scroll/wrap/card/form/tab-bar/…),
//!   and the layout setters (`mui_set_flex/padding/gap/align/
//!   justify/pref_size/margin/columns/scroll/visible/…`) are
//!   honoured with the engine's own defaults (root column
//!   gap 8 stretch, row gap 8 centre, card padding 16,
//!   tokens appbar 56 / tabbar 64 / touch 48, typography
//!   line heights 1.5x) and the engine colour schemes.
//! - Measure/arrange follows the engine: column stretch with
//!   fixed-size exceptions, row flex + RTL main-axis mirror,
//!   grid remainder columns, scroll viewport clipping with
//!   content height, flex distribution, overflow shrink
//!   (scroll viewports shrink before fixed controls).
//! - Branches are taken at the app's default state where it
//!   is statically known (struct-field / literal defaults:
//!   keyboard closed, no crash report, filter 0, …); an
//!   unknown condition takes its first branch, a loop body
//!   is shown once as the row template. Dynamic (non-literal)
//!   text keeps its measured box with empty text and
//!   `dynamic:true` instead of collapsing the layout.
//! - Coordinates are scaled onto the Studio 360x640 phone
//!   canvas; theme width/height keep the app's dp size.
//!
//! Honest remainder: this is still a static literal tree —
//! it does not execute the app, evaluate runtime data, or
//! measure text with the gfx font (widths are estimated per
//! script); exact pixels remain `mui_render_to_ppm` / phone.

use crate::json;
use std::collections::HashMap;

#[derive(Clone, Debug, PartialEq)]
enum Val {
    Int(i64),
    Bool(bool),
    Str(String),
}

#[derive(Clone)]
struct Node {
    kind: &'static str,    // engine kind: column, row, button…
    preview: &'static str, // widget kind for ui.html
    parent: Option<usize>,
    children: Vec<usize>,
    text: String,
    label: String,
    dynamic: bool,
    line: usize,
    value: Option<i64>,
    bg: String,
    fg: String,
    flex: i64,
    flex_basis: i64,
    flex_shrink: i64,
    padding: i64,
    gap: i64,
    align: i64,   // 0 start 1 center 2 end 3 stretch
    justify: i64, // 0 start 1 center 2 end 3 between 4 around
    columns: i64,
    pref_w: i64,
    pref_h: i64,
    margin: [i64; 4],
    min_w: i64,
    min_h: i64,
    max_w: i64,
    max_h: i64,
    visible: bool,
    enabled: bool,
    selected: bool,
    checked: bool,
    open: bool,
    clickable: bool,
    text_style: i64,
    icon: i64,
    radius: i64,
    aspect_mille: i64,
    scroll_y: i64,
    item_count: i64,
    item_h: i64,
    rect: (i64, i64, i64, i64),
    clip: (i64, i64, i64, i64), // x,y,w,h viewport clip
    content_h: i64,
    canvas_rect: bool, // rect already in 360x640 canvas px
}

impl Node {
    fn new(kind: &'static str, preview: &'static str, line: usize) -> Node {
        // Engine defaults from mui_add (std/mobile_ui.yev).
        let mut n = Node {
            kind,
            preview,
            parent: None,
            children: Vec::new(),
            text: String::new(),
            label: String::new(),
            dynamic: false,
            line,
            value: None,
            bg: String::new(),
            fg: String::new(),
            flex: 0,
            flex_basis: 0,
            flex_shrink: 1,
            padding: 0,
            gap: 0,
            align: 3,
            justify: 0,
            columns: 1,
            pref_w: 0,
            pref_h: 0,
            margin: [0; 4],
            min_w: 0,
            min_h: 0,
            max_w: 0,
            max_h: 0,
            visible: true,
            enabled: true,
            selected: false,
            checked: false,
            open: false,
            clickable: false,
            text_style: 0,
            icon: 0,
            radius: 0,
            aspect_mille: 0,
            scroll_y: 0,
            item_count: 0,
            item_h: 56,
            rect: (0, 0, 0, 0),
            clip: (0, 0, 0, 0),
            content_h: 0,
            canvas_rect: false,
        };
        if matches!(kind, "card" | "dialog" | "bottom_sheet") {
            n.padding = 16;
        }
        if matches!(
            kind,
            "column" | "form" | "list" | "card" | "dialog" | "bottom_sheet" | "drawer" | "menu"
        ) {
            n.gap = 8;
        }
        if matches!(kind, "row" | "app_bar") {
            n.gap = 8;
            n.align = 1;
        }
        if kind == "grid" {
            n.gap = 8;
            n.columns = 2;
        }
        if matches!(kind, "button" | "tab" | "menu_item") {
            n.text_style = 5;
        }
        if kind == "app_bar" {
            n.text_style = 2;
        }
        if matches!(kind, "validation" | "badge") {
            n.text_style = 4;
        }
        if matches!(kind, "empty" | "loading") {
            n.text_style = 3;
            n.align = 1;
        }
        if kind == "toast" || kind == "validation" {
            n.visible = false;
        }
        n
    }
    fn is_overlay(&self) -> bool {
        matches!(
            self.kind,
            "dialog"
                | "bottom_sheet"
                | "drawer"
                | "menu"
                | "toast"
                | "sheet"
                | "context_menu"
                | "tooltip"
        )
    }
    fn is_container(&self) -> bool {
        matches!(
            self.kind,
            "column"
                | "row"
                | "stack"
                | "grid"
                | "scroll"
                | "list"
                | "lazy"
                | "wrap"
                | "form"
                | "safe_area"
                | "overlay"
                | "card"
                | "app_bar"
                | "tab_bar"
                | "dialog"
                | "bottom_sheet"
                | "drawer"
                | "menu"
                | "empty"
                | "loading"
                | "screen"
                | "component"
                | "radio_group"
                | "table"
                | "collection"
                | "list_view"
                | "tab_view"
                | "nav_stack"
                | "route"
                | "window"
                | "keyboard_avoidance"
                | "gesture"
                | "sheet"
                | "context_menu"
                | "panel"
        )
    }
}

struct Ctx {
    dark: bool,
    rtl: bool,
    rtl_set: bool,
    app_w: i64,
    app_h: i64,
    safe: [i64; 4],
    font_scale_milli: i64,
}

impl Ctx {
    fn font_size(&self, style: i64) -> i64 {
        let base = match style {
            1 => 32,
            2 => 22,
            3 => 16,
            4 => 12,
            5 => 14,
            6 => 28,
            _ => 14,
        };
        ((base * self.font_scale_milli + 500) / 1000).max(1)
    }
    fn line_h(&self, style: i64) -> i64 {
        // 1.6x: Arabic glyphs need the extra leading the
        // preview CSS uses (line-height:1.6); at 1.5x wrapped
        // Arabic lines overlapped the next widget.
        ((self.font_size(style) * 8 + 2) / 5).max(1)
    }
}

// ---------- source chunking ----------

struct Chunk {
    text: String,
    term: char, // ';', '{', '}'
    line: usize,
}

/// Split into statements / block headers, dropping comments,
/// keeping string literals verbatim.
fn chunk_source(source: &str) -> Vec<Chunk> {
    let chars: Vec<char> = source.chars().collect();
    let mut out = Vec::new();
    let mut cur = String::new();
    let mut line = 1usize;
    let mut start_line = 1usize;
    let mut i = 0usize;
    while i < chars.len() {
        let c = chars[i];
        if c == '\n' {
            line += 1;
            cur.push(c);
            i += 1;
            continue;
        }
        if c == '/' && i + 1 < chars.len() && chars[i + 1] == '/' {
            while i < chars.len() && chars[i] != '\n' {
                i += 1;
            }
            continue;
        }
        if c == '/' && i + 1 < chars.len() && chars[i + 1] == '*' {
            i += 2;
            while i + 1 < chars.len() && !(chars[i] == '*' && chars[i + 1] == '/') {
                if chars[i] == '\n' {
                    line += 1;
                    cur.push('\n');
                }
                i += 1;
            }
            i = (i + 2).min(chars.len());
            cur.push(' ');
            continue;
        }
        if c == '"' {
            cur.push(c);
            i += 1;
            while i < chars.len() {
                let d = chars[i];
                cur.push(d);
                i += 1;
                if d == '\\' && i < chars.len() {
                    cur.push(chars[i]);
                    i += 1;
                } else if d == '"' {
                    break;
                } else if d == '\n' {
                    line += 1;
                }
            }
            continue;
        }
        if c == ';' || c == '{' || c == '}' {
            out.push(Chunk {
                text: std::mem::take(&mut cur),
                term: c,
                line: start_line,
            });
            i += 1;
            start_line = line;
            continue;
        }
        if cur.trim().is_empty() && !c.is_whitespace() {
            start_line = line;
        }
        cur.push(c);
        i += 1;
    }
    if !cur.trim().is_empty() {
        out.push(Chunk {
            text: cur,
            term: ';',
            line: start_line,
        });
    }
    out
}

fn decode_string(raw: &str) -> String {
    let mut out = String::new();
    let mut chars = raw.chars();
    while let Some(c) = chars.next() {
        if c != '\\' {
            out.push(c);
            continue;
        }
        match chars.next() {
            Some('n') => out.push('\n'),
            Some('t') => out.push('\t'),
            Some('r') => out.push('\r'),
            Some('0') => out.push('\0'),
            Some(other) => out.push(other),
            None => {}
        }
    }
    out
}

/// Split a call argument list on top-level commas.
fn split_args(text: &str) -> Vec<String> {
    let mut args = Vec::new();
    let mut depth = 0i32;
    let mut in_string = false;
    let mut escaped = false;
    let mut cur = String::new();
    for c in text.chars() {
        if in_string {
            cur.push(c);
            if escaped {
                escaped = false;
            } else if c == '\\' {
                escaped = true;
            } else if c == '"' {
                in_string = false;
            }
            continue;
        }
        match c {
            '"' => {
                in_string = true;
                cur.push(c);
            }
            '(' | '[' => {
                depth += 1;
                cur.push(c);
            }
            ')' | ']' => {
                depth -= 1;
                cur.push(c);
            }
            ',' if depth == 0 => {
                args.push(cur.trim().to_string());
                cur = String::new();
            }
            _ => cur.push(c),
        }
    }
    if !cur.trim().is_empty() {
        args.push(cur.trim().to_string());
    }
    args
}

/// Balanced-paren argument text starting at the '(' byte index.
fn call_args(text: &str, open: usize) -> Option<(Vec<String>, usize)> {
    let bytes = text.as_bytes();
    let mut depth = 0i32;
    let mut in_string = false;
    let mut escaped = false;
    let mut i = open;
    while i < bytes.len() {
        let c = bytes[i] as char;
        if in_string {
            if escaped {
                escaped = false;
            } else if c == '\\' {
                escaped = true;
            } else if c == '"' {
                in_string = false;
            }
        } else {
            match c {
                '"' => in_string = true,
                '(' => depth += 1,
                ')' => {
                    depth -= 1;
                    if depth == 0 {
                        return Some((split_args(&text[open + 1..i]), i + 1));
                    }
                }
                _ => {}
            }
        }
        i += 1;
    }
    None
}

// ---------- tiny default-state evaluator ----------

fn mui_constant(name: &str) -> Option<i64> {
    Some(match name {
        "MUI_ALIGN_START" | "MUI_JUSTIFY_START" | "MUI_TEXT_BODY" => 0,
        "MUI_ALIGN_CENTER" | "MUI_JUSTIFY_CENTER" | "MUI_TEXT_DISPLAY" => 1,
        "MUI_ALIGN_END" | "MUI_JUSTIFY_END" | "MUI_TEXT_TITLE" => 2,
        "MUI_ALIGN_STRETCH" | "MUI_JUSTIFY_SPACE_BETWEEN" | "MUI_TEXT_SUBTITLE" => 3,
        "MUI_JUSTIFY_SPACE_AROUND" | "MUI_TEXT_CAPTION" => 4,
        "MUI_TEXT_BUTTON" => 5,
        "MUI_TEXT_HEADLINE" => 6,
        _ if name.starts_with("MUI_ICON_") => match name {
            "MUI_ICON_NONE" => 0,
            "MUI_ICON_HOME" => 1,
            "MUI_ICON_SEARCH" => 2,
            "MUI_ICON_SETTINGS" => 3,
            "MUI_ICON_BACK" => 4,
            "MUI_ICON_CLOSE" => 5,
            "MUI_ICON_CHECK" => 6,
            "MUI_ICON_HEART" => 7,
            "MUI_ICON_STAR" => 8,
            "MUI_ICON_PERSON" => 9,
            "MUI_ICON_MENU" => 10,
            "MUI_ICON_ADD" => 11,
            "MUI_ICON_CALENDAR" => 12,
            "MUI_ICON_CLOCK" => 13,
            _ => return None,
        },
        _ => return None,
    })
}

struct Eval<'a> {
    toks: Vec<String>,
    pos: usize,
    env: &'a HashMap<String, Val>,
}

fn tokenize(expr: &str) -> Vec<String> {
    let chars: Vec<char> = expr.chars().collect();
    let mut toks = Vec::new();
    let mut i = 0;
    while i < chars.len() {
        let c = chars[i];
        if c.is_whitespace() {
            i += 1;
        } else if c == '"' {
            let mut s = String::from("\"");
            i += 1;
            while i < chars.len() {
                s.push(chars[i]);
                if chars[i] == '\\' && i + 1 < chars.len() {
                    i += 1;
                    s.push(chars[i]);
                } else if chars[i] == '"' {
                    i += 1;
                    break;
                }
                i += 1;
            }
            toks.push(s);
        } else if c.is_ascii_alphanumeric() || c == '_' {
            let mut s = String::new();
            while i < chars.len() && (chars[i].is_ascii_alphanumeric() || chars[i] == '_') {
                s.push(chars[i]);
                i += 1;
            }
            toks.push(s);
        } else if i + 1 < chars.len()
            && matches!(
                (chars[i], chars[i + 1]),
                ('=', '=') | ('!', '=') | ('<', '=') | ('>', '=') | ('&', '&') | ('|', '|')
            )
        {
            toks.push(chars[i..i + 2].iter().collect());
            i += 2;
        } else {
            toks.push(c.to_string());
            i += 1;
        }
    }
    toks
}

impl<'a> Eval<'a> {
    fn peek(&self) -> &str {
        self.toks.get(self.pos).map(|s| s.as_str()).unwrap_or("")
    }
    fn next(&mut self) -> String {
        let t = self.peek().to_string();
        self.pos += 1;
        t
    }
    fn eat(&mut self, t: &str) -> bool {
        if self.peek() == t {
            self.pos += 1;
            true
        } else {
            false
        }
    }
    fn expr(&mut self) -> Option<Val> {
        self.or()
    }
    fn or(&mut self) -> Option<Val> {
        let mut v = self.and()?;
        while self.eat("||") {
            let r = self.and()?;
            v = Val::Bool(truthy(&v)? || truthy(&r)?);
        }
        Some(v)
    }
    fn and(&mut self) -> Option<Val> {
        let mut v = self.cmp()?;
        while self.eat("&&") {
            let r = self.cmp()?;
            v = Val::Bool(truthy(&v)? && truthy(&r)?);
        }
        Some(v)
    }
    fn cmp(&mut self) -> Option<Val> {
        let v = self.add()?;
        let op = self.peek().to_string();
        if matches!(op.as_str(), "==" | "!=" | "<" | ">" | "<=" | ">=") {
            self.pos += 1;
            let r = self.add()?;
            let ord = match (&v, &r) {
                (Val::Int(a), Val::Int(b)) => a.cmp(b),
                (Val::Str(a), Val::Str(b)) => a.cmp(b),
                (Val::Bool(a), Val::Bool(b)) => a.cmp(b),
                _ => return None,
            };
            use std::cmp::Ordering::*;
            return Some(Val::Bool(match op.as_str() {
                "==" => ord == Equal,
                "!=" => ord != Equal,
                "<" => ord == Less,
                ">" => ord == Greater,
                "<=" => ord != Greater,
                _ => ord != Less,
            }));
        }
        Some(v)
    }
    fn add(&mut self) -> Option<Val> {
        let mut v = self.mul()?;
        loop {
            if self.eat("+") {
                let r = self.mul()?;
                v = match (v, r) {
                    (Val::Int(a), Val::Int(b)) => Val::Int(a + b),
                    (Val::Str(a), Val::Str(b)) => Val::Str(a + &b),
                    _ => return None,
                };
            } else if self.eat("-") {
                let r = self.mul()?;
                v = Val::Int(as_int(&v)? - as_int(&r)?);
            } else {
                break;
            }
        }
        Some(v)
    }
    fn mul(&mut self) -> Option<Val> {
        let mut v = self.unary()?;
        loop {
            if self.eat("*") {
                let r = self.unary()?;
                v = Val::Int(as_int(&v)? * as_int(&r)?);
            } else if self.eat("/") {
                let r = as_int(&self.unary()?)?;
                if r == 0 {
                    return None;
                }
                v = Val::Int(as_int(&v)? / r);
            } else if self.eat("%") {
                let r = as_int(&self.unary()?)?;
                if r == 0 {
                    return None;
                }
                v = Val::Int(as_int(&v)? % r);
            } else {
                break;
            }
        }
        Some(v)
    }
    fn unary(&mut self) -> Option<Val> {
        if self.eat("!") {
            let v = self.unary()?;
            return Some(Val::Bool(!truthy(&v)?));
        }
        if self.eat("-") {
            let v = self.unary()?;
            return Some(Val::Int(-as_int(&v)?));
        }
        if self.eat("&") {
            let _ = self.eat("mut");
            return self.unary();
        }
        self.primary()
    }
    fn primary(&mut self) -> Option<Val> {
        let t = self.next();
        match t.as_str() {
            "(" => {
                let v = self.expr()?;
                if !self.eat(")") {
                    return None;
                }
                Some(v)
            }
            "true" => Some(Val::Bool(true)),
            "false" => Some(Val::Bool(false)),
            _ if t.starts_with('"') && t.len() >= 2 => {
                Some(Val::Str(decode_string(&t[1..t.len() - 1])))
            }
            _ if t.chars().all(|c| c.is_ascii_digit()) && !t.is_empty() => {
                t.parse::<i64>().ok().map(Val::Int)
            }
            _ if t.chars().next().map(|c| c.is_alphabetic() || c == '_') == Some(true) => {
                // mui_max/min/clamp/abs calls
                if matches!(t.as_str(), "mui_max" | "mui_min" | "mui_clamp" | "mui_abs")
                    && self.peek() == "("
                {
                    self.pos += 1;
                    let a = as_int(&self.expr()?)?;
                    let v = if t == "mui_abs" {
                        a.abs()
                    } else {
                        self.eat(",");
                        let b = as_int(&self.expr()?)?;
                        if t == "mui_clamp" {
                            self.eat(",");
                            let c = as_int(&self.expr()?)?;
                            a.clamp(b, c)
                        } else if t == "mui_max" {
                            a.max(b)
                        } else {
                            a.min(b)
                        }
                    };
                    if !self.eat(")") {
                        return None;
                    }
                    return Some(Val::Int(v));
                }
                if let Some(c) = mui_constant(&t) {
                    return Some(Val::Int(c));
                }
                // path a.b.c, optional .len()
                let mut name = t.clone();
                let mut val = self.env.get(&name).cloned();
                while self.peek() == "." {
                    self.pos += 1;
                    let part = self.next();
                    if part == "len" && self.peek() == "(" {
                        self.pos += 1;
                        self.eat(")");
                        return match val {
                            Some(Val::Str(s)) => Some(Val::Int(s.chars().count() as i64)),
                            Some(Val::Int(n)) => Some(Val::Int(n)),
                            _ => self
                                .env
                                .get(&format!("{name}_len"))
                                .cloned()
                                .or(Some(Val::Int(0))),
                        };
                    }
                    name = part;
                    val = self.env.get(&name).cloned().or(val);
                }
                if self.peek() == "(" {
                    return None; // unknown call
                }
                val
            }
            _ => None,
        }
    }
}

fn truthy(v: &Val) -> Option<bool> {
    match v {
        Val::Bool(b) => Some(*b),
        Val::Int(n) => Some(*n != 0),
        Val::Str(_) => None,
    }
}
fn as_int(v: &Val) -> Option<i64> {
    match v {
        Val::Int(n) => Some(*n),
        Val::Bool(b) => Some(if *b { 1 } else { 0 }),
        Val::Str(_) => None,
    }
}

fn eval(expr: &str, env: &HashMap<String, Val>) -> Option<Val> {
    let mut e = Eval {
        toks: tokenize(expr),
        pos: 0,
        env,
    };
    let v = e.expr()?;
    if e.pos != e.toks.len() {
        // trailing `as Int` style casts are fine
        if e.peek() == "as" {
            return Some(v);
        }
        return None;
    }
    Some(v)
}
fn eval_int(expr: &str, env: &HashMap<String, Val>) -> Option<i64> {
    eval(expr, env).and_then(|v| as_int(&v))
}
fn eval_bool(expr: &str, env: &HashMap<String, Val>) -> Option<bool> {
    eval(expr, env).and_then(|v| truthy(&v))
}

/// String expression: literal / known variable / concatenation.
/// Returns (text, dynamic) — dynamic when any part is unknown.
fn eval_string(expr: &str, env: &HashMap<String, Val>) -> (String, bool) {
    let expr = expr.trim().trim_start_matches('&').trim();
    let expr = expr.strip_prefix("mut ").unwrap_or(expr).trim();
    if let Some(Val::Str(s)) = eval(expr, env) {
        return (s, false);
    }
    // Keep literal fragments of a concatenation so a label like
    // "المجموع: " + to_string(x) still previews its known part.
    let mut text = String::new();
    for part in split_top_plus(expr) {
        let part = part.trim().trim_start_matches('&').trim();
        if let Some(Val::Str(s)) = eval(part, env) {
            text.push_str(&s);
        }
    }
    (text, true)
}

fn split_top_plus(expr: &str) -> Vec<String> {
    let mut parts = Vec::new();
    let mut depth = 0i32;
    let mut in_string = false;
    let mut cur = String::new();
    for c in expr.chars() {
        match c {
            '"' => {
                in_string = !in_string;
                cur.push(c);
            }
            '(' | '[' if !in_string => {
                depth += 1;
                cur.push(c);
            }
            ')' | ']' if !in_string => {
                depth -= 1;
                cur.push(c);
            }
            '+' if !in_string && depth == 0 => {
                parts.push(std::mem::take(&mut cur));
            }
            _ => cur.push(c),
        }
    }
    parts.push(cur);
    parts
}

fn parse_color(text: &str, env: &HashMap<String, Val>) -> Option<String> {
    if let Some(at) = text.find("gfx_rgb(") {
        let (args, _) = call_args(text, at + "gfx_rgb".len())?;
        if args.len() >= 3 {
            let r = eval_int(&args[0], env)?;
            let g = eval_int(&args[1], env)?;
            let b = eval_int(&args[2], env)?;
            return Some(format!(
                "#{:02x}{:02x}{:02x}",
                r.clamp(0, 255),
                g.clamp(0, 255),
                b.clamp(0, 255)
            ));
        }
        return None;
    }
    if let Some(at) = text.find("0x") {
        let hex: String = text[at + 2..]
            .chars()
            .take_while(|c| c.is_ascii_hexdigit())
            .collect();
        if hex.len() >= 6 {
            return Some(format!("#{}", hex[hex.len() - 6..].to_lowercase()));
        }
    }
    if let Some(n) = eval_int(text, env) {
        if n >= 0 {
            return Some(format!("#{:06x}", n & 0xff_ffff));
        }
    }
    None
}

// ---------- tree extraction ----------

/// mui constructor -> (engine kind, preview kind)
fn constructor(name: &str) -> Option<(&'static str, &'static str)> {
    Some(match name {
        "mui_text"
        | "mui_text_styled"
        | "mui_rich_text"
        | "mui_label_node"
        | "mui_selectable_text" => ("text", "label"),
        "mui_icon" => ("icon", "icon"),
        "mui_image" => ("image", "image"),
        "mui_button" => ("button", "button"),
        "mui_input" | "mui_text_field" | "mui_secure_field" => ("input", "textfield"),
        "mui_textarea" => ("textarea", "textfield"),
        "mui_checkbox" => ("checkbox", "checkbox"),
        "mui_radio" => ("radio", "checkbox"),
        "mui_switch" | "mui_toggle" => ("switch", "switch"),
        "mui_slider" => ("slider", "slider"),
        "mui_column" => ("column", "container"),
        "mui_row" => ("row", "container"),
        "mui_stack" | "mui_overlay" | "mui_gesture_area" | "mui_drag_area" | "mui_drop_zone" => {
            ("stack", "container")
        }
        "mui_grid" => ("grid", "container"),
        "mui_scroll" | "mui_scroll_view" => ("scroll", "scroll"),
        "mui_list" | "mui_list_view" => ("list", "container"),
        "mui_lazy_list" => ("lazy", "scroll"),
        "mui_safe_area" => ("safe_area", "container"),
        "mui_app_bar" | "mui_status_bar" => ("app_bar", "appbar"),
        "mui_tab_bar" | "mui_navigation_bar" => ("tab_bar", "tabbar"),
        "mui_tab" => ("tab", "tab"),
        "mui_drawer" => ("drawer", "panel"),
        "mui_dialog" => ("dialog", "panel"),
        "mui_bottom_sheet" => ("bottom_sheet", "panel"),
        "mui_menu" => ("menu", "panel"),
        "mui_menu_item" => ("menu_item", "button"),
        "mui_toast" => ("toast", "panel"),
        "mui_date_picker" | "mui_time_picker" | "mui_search_field" | "mui_picker" => {
            ("input", "textfield")
        }
        "mui_form" => ("form", "container"),
        "mui_validation_message" => ("validation", "label"),
        "mui_card" | "mui_panel" => ("card", "panel"),
        "mui_avatar" => ("avatar", "avatar"),
        "mui_badge" => ("badge", "badge"),
        "mui_progress" => ("progress", "progress"),
        "mui_chart" => ("chart", "panel"),
        "mui_empty_state" => ("empty", "panel"),
        "mui_loading_state" => ("loading", "panel"),
        "mui_screen" => ("screen", "container"),
        "mui_component" => ("component", "container"),
        "mui_radio_group" => ("radio_group", "container"),
        "mui_table" | "mui_collection" => ("grid", "container"),
        "mui_navigation_stack" => ("nav_stack", "container"),
        "mui_tab_view" => ("tab_view", "container"),
        "mui_canvas_node" | "mui_video_node" | "mui_map_view" => ("image", "image"),
        "mui_flow" | "mui_wrap" => ("wrap", "container"),
        "mui_spacer" => ("spacer", "spacer"),
        "mui_divider" => ("divider", "divider"),
        "mui_tooltip" => ("tooltip", "label"),
        "mui_route" => ("route", "container"),
        "mui_window" => ("window", "container"),
        "mui_keyboard_avoidance" => ("keyboard_avoidance", "container"),
        "mui_sheet" => ("sheet", "panel"),
        "mui_context_menu" => ("context_menu", "panel"),
        _ => return None,
    })
}

fn kind_from_constant(name: &str) -> Option<(&'static str, &'static str)> {
    let base = name.strip_prefix("MUI_")?.to_lowercase();
    constructor(&format!("mui_{base}")).or_else(|| match base.as_str() {
        "lazy_list" => Some(("lazy", "scroll")),
        "validation_message" => Some(("validation", "label")),
        "empty_state" => Some(("empty", "panel")),
        "loading_state" => Some(("loading", "panel")),
        "secure_field" | "picker" => Some(("input", "textfield")),
        "video_node" | "map_view" | "canvas_node" => Some(("image", "image")),
        "label" | "rich_text" | "selectable_text" => Some(("text", "label")),
        _ => None,
    })
}

struct Builder {
    nodes: Vec<Node>,
    vars: HashMap<String, usize>,
    env: HashMap<String, Val>,
    defaults: HashMap<String, Val>,
    ctx: Ctx,
    counts: HashMap<(String, String), usize>,
    app_seen: bool,
    loop_depth: usize,
}

impl Builder {
    fn resolve(&self, expr: &str) -> Option<usize> {
        let name = expr
            .trim()
            .trim_start_matches('&')
            .trim()
            .strip_prefix("mut ")
            .unwrap_or(expr.trim().trim_start_matches('&').trim())
            .trim();
        if name == "root" {
            return Some(0);
        }
        if name == "-1" || name == "0 - 1" {
            return None;
        }
        self.vars.get(name).copied().or_else(|| {
            self.vars
                .get(name.rsplit('.').next().unwrap_or(name))
                .copied()
        })
    }

    fn bind(&mut self, name: &str, idx: usize) {
        if name.is_empty() {
            return;
        }
        self.vars.insert(name.to_string(), idx);
        if let Some(last) = name.rsplit('.').next() {
            self.vars.insert(last.to_string(), idx);
        }
    }

    fn add_node(&mut self, mut node: Node, parent: Option<usize>) -> usize {
        node.parent = parent;
        let idx = self.nodes.len();
        self.nodes.push(node);
        if let Some(p) = parent {
            if p < self.nodes.len() && p != idx {
                self.nodes[p].children.push(idx);
            }
        }
        idx
    }
}

/// LHS variable of `let x = …` / `app.field = …` before a call.
fn binding_before(chunk: &str, call_at: usize) -> String {
    let before = &chunk[..call_at];
    // last assignment '=' that is not a comparison
    let bytes = before.as_bytes();
    let mut eq = None;
    for i in 0..bytes.len() {
        if bytes[i] == b'='
            && (i == 0 || !matches!(bytes[i - 1], b'=' | b'!' | b'<' | b'>'))
            && (i + 1 >= bytes.len() || bytes[i + 1] != b'=')
        {
            eq = Some(i);
        }
    }
    let Some(eq) = eq else { return String::new() };
    let lhs = before[..eq].trim();
    if lhs.contains('(') || lhs.contains(',') {
        return String::new();
    }
    let lhs = lhs
        .strip_prefix("let ")
        .or_else(|| lhs.strip_prefix("var "))
        .or_else(|| lhs.strip_prefix("pub "))
        .unwrap_or(lhs)
        .trim();
    let lhs = lhs.split(':').next().unwrap_or(lhs).trim();
    let name = lhs.split_whitespace().last().unwrap_or("");
    if name
        .chars()
        .all(|c| c.is_ascii_alphanumeric() || c == '_' || c == '.')
        && !name.is_empty()
    {
        name.to_string()
    } else {
        String::new()
    }
}

fn default_env(source: &str) -> HashMap<String, Val> {
    let mut env = HashMap::new();
    for (k, v) in [
        ("screen_w_dp", 360),
        ("screen_h_dp", 640),
        ("safe_l", 0),
        ("safe_t", 0),
        ("safe_r", 0),
        ("safe_b", 0),
        ("density_milli", 1000),
        ("font_scale_milli", 1000),
        ("filter", 0),
    ] {
        env.insert(k.to_string(), Val::Int(v));
    }
    env.insert("dark".into(), Val::Bool(false));
    env.insert("keyboard_open".into(), Val::Bool(false));
    env.insert("crash_report".into(), Val::Str(String::new()));
    // Struct-field literal defaults anywhere in the source
    // (the rebuild fn usually precedes the create fn).
    for line in source.lines() {
        let t = line.trim().trim_end_matches(',');
        let Some((name, value)) = t.split_once(':') else {
            continue;
        };
        let name = name.trim();
        if name.is_empty() || !name.chars().all(|c| c.is_ascii_alphanumeric() || c == '_') {
            continue;
        }
        let value = value.trim();
        let val = match value {
            "false" => Some(Val::Bool(false)),
            "true" => Some(Val::Bool(true)),
            "[]" => Some(Val::Int(0)), // len() of an empty list
            _ if value.starts_with('"') && value.ends_with('"') && value.len() >= 2 => {
                Some(Val::Str(decode_string(&value[1..value.len() - 1])))
            }
            _ => value.parse::<i64>().ok().map(Val::Int),
        };
        if let Some(v) = val {
            // `names: []` means len 0, stored under names_len
            if value == "[]" {
                env.entry(format!("{name}_len")).or_insert(v);
            } else {
                env.entry(name.to_string()).or_insert(v);
            }
        }
    }
    env
}

impl Builder {
    fn process_statement(&mut self, chunk: &str, line: usize, computed: &[(String, String)]) {
        // Plain assignments feed the default-state env.
        self.process_assignment(chunk);
        // Every mui_* call in the statement, in order.
        let bytes = chunk.as_bytes();
        let mut i = 0usize;
        while i + 4 < bytes.len() {
            if &bytes[i..i + 4] != b"mui_"
                || (i > 0 && (bytes[i - 1].is_ascii_alphanumeric() || bytes[i - 1] == b'_'))
            {
                i += 1;
                continue;
            }
            let mut j = i;
            while j < bytes.len() && (bytes[j].is_ascii_alphanumeric() || bytes[j] == b'_') {
                j += 1;
            }
            let name = &chunk[i..j];
            let mut k = j;
            while k < bytes.len() && (bytes[k] as char).is_whitespace() {
                k += 1;
            }
            if k >= bytes.len() || bytes[k] != b'(' {
                i = j;
                continue;
            }
            let Some((args, end)) = call_args(chunk, k) else {
                break;
            };
            let binding = binding_before(chunk, i);
            self.process_call(name, &args, &binding, line, computed);
            i = end;
        }
    }

    fn process_assignment(&mut self, chunk: &str) {
        if self.loop_depth > 0 {
            return;
        }
        let t = chunk.trim();
        if t.contains("mui_") {
            return;
        }
        for op in ["+=", "="] {
            let Some(at) = t.find(op) else { continue };
            if op == "=" && (t[..at].ends_with(['=', '!', '<', '>']) || t[at..].starts_with("==")) {
                return;
            }
            let lhs = t[..at].trim();
            if lhs.contains('(') || lhs.contains(',') {
                return;
            }
            let lhs = lhs
                .strip_prefix("let ")
                .or_else(|| lhs.strip_prefix("var "))
                .unwrap_or(lhs)
                .trim();
            let lhs = lhs.split(':').next().unwrap_or(lhs).trim();
            let name = lhs.split_whitespace().last().unwrap_or("");
            let name = name.rsplit('.').next().unwrap_or(name);
            if name.is_empty() || !name.chars().all(|c| c.is_ascii_alphanumeric() || c == '_') {
                return;
            }
            let rhs = t[at + op.len()..].trim();
            if op == "+=" {
                if let (Some(Val::Str(old)), Some(Val::Str(add))) =
                    (self.env.get(name).cloned(), eval(rhs, &self.env))
                {
                    self.env.insert(name.to_string(), Val::Str(old + &add));
                }
                return;
            }
            if let Some(v) = eval(rhs, &self.env) {
                self.env.insert(name.to_string(), v);
            } else if rhs.starts_with('[') {
                self.env.insert(format!("{name}_len"), Val::Int(0));
            }
            return;
        }
    }

    fn text_arg(
        &self,
        args: &[String],
        idx: usize,
        computed: &[(String, String)],
    ) -> (String, bool) {
        let Some(arg) = args.get(idx) else {
            return (String::new(), false);
        };
        let (mut text, dynamic) = eval_string(arg, &self.env);
        for (key, value) in computed {
            text = text.replace(&format!("{{{key}}}"), value);
        }
        (text, dynamic)
    }

    fn process_call(
        &mut self,
        name: &str,
        args: &[String],
        binding: &str,
        line: usize,
        computed: &[(String, String)],
    ) {
        match name {
            "mui_app_new" | "mui_app_new_with_inputs" => {
                if !self.app_seen {
                    self.app_seen = true;
                    if args.len() >= 2 {
                        if let (Some(w), Some(h)) =
                            (eval_int(&args[0], &self.env), eval_int(&args[1], &self.env))
                        {
                            if w > 0 && h > 0 {
                                self.ctx.app_w = w;
                                self.ctx.app_h = h;
                            }
                        }
                    }
                }
                return;
            }
            "mui_root" => {
                self.bind(binding, 0);
                return;
            }
            "mui_set_root" => {
                if let Some(idx) = args.get(1).and_then(|a| self.resolve(a)) {
                    if idx != 0 {
                        // Move root's flow children under the new root.
                        let old: Vec<usize> = self.nodes[0].children.clone();
                        for child in old {
                            if child != idx {
                                self.nodes[child].parent = Some(idx);
                                if !self.nodes[idx].children.contains(&child) {
                                    self.nodes[idx].children.push(child);
                                }
                            }
                        }
                        self.nodes[0].children = vec![idx];
                        self.nodes[idx].parent = Some(0);
                    }
                }
                return;
            }
            "mui_set_rtl" => {
                if let Some(v) = args.get(1).and_then(|a| eval_bool(a, &self.env)) {
                    self.ctx.rtl = v;
                    self.ctx.rtl_set = true;
                }
                return;
            }
            "mui_set_dark_mode" | "mui_set_system_dark" => {
                if let Some(v) = args.get(1).and_then(|a| eval_bool(a, &self.env)) {
                    self.ctx.dark = v;
                }
                return;
            }
            "mui_set_theme_mode" => {
                if let Some(v) = args.get(1).and_then(|a| eval_int(a, &self.env)) {
                    self.ctx.dark = v == 1;
                }
                return;
            }
            "mui_set_safe_insets" => {
                for (slot, arg) in self.ctx.safe.iter_mut().zip(args.iter().skip(1)) {
                    if let Some(v) = eval_int(arg, &self.env) {
                        *slot = v.max(0);
                    }
                }
                return;
            }
            "mui_set_font_scale_milli" => {
                if let Some(v) = args.get(1).and_then(|a| eval_int(a, &self.env)) {
                    self.ctx.font_scale_milli = v.clamp(800, 2000);
                }
                return;
            }
            _ => {}
        }
        if let Some((kind, preview)) = constructor(name) {
            self.construct(name, kind, preview, args, binding, line, computed);
            return;
        }
        if name == "mui_add" {
            // mui_add(app, parent, MUI_BUTTON, &"text")
            if let Some(constant) = args.get(2) {
                if let Some((kind, preview)) = kind_from_constant(constant.trim()) {
                    let mut shifted: Vec<String> = vec![args[0].clone(), args[1].clone()];
                    shifted.extend(args.iter().skip(3).cloned());
                    self.construct(name, kind, preview, &shifted, binding, line, computed);
                }
            }
            return;
        }
        self.setter(name, args, computed);
    }

    #[allow(clippy::too_many_arguments)]
    fn construct(
        &mut self,
        name: &str,
        kind: &'static str,
        preview: &'static str,
        args: &[String],
        binding: &str,
        line: usize,
        computed: &[(String, String)],
    ) {
        if self.nodes.len() >= 400 {
            return;
        }
        let parent = args.get(1).and_then(|a| self.resolve(a)).unwrap_or(0);
        let mut node = Node::new(kind, preview, line);
        // Per-constructor argument shapes (std/mobile_ui.yev).
        match name {
            "mui_grid" | "mui_table" | "mui_collection" => {
                if let Some(c) = args.get(2).and_then(|a| eval_int(a, &self.env)) {
                    node.columns = c.max(1);
                }
            }
            "mui_lazy_list" => {
                node.label = self.text_arg(args, 2, computed).0;
                node.item_count = args
                    .get(3)
                    .and_then(|a| eval_int(a, &self.env))
                    .unwrap_or(0);
                node.item_h = args
                    .get(4)
                    .and_then(|a| eval_int(a, &self.env))
                    .unwrap_or(56);
            }
            "mui_icon" => {
                node.icon = args
                    .get(2)
                    .and_then(|a| eval_int(a, &self.env))
                    .unwrap_or(0);
                node.label = self.text_arg(args, 3, computed).0;
                node.text = node.label.clone();
            }
            "mui_image" | "mui_canvas_node" | "mui_video_node" | "mui_map_view" => {
                node.label = self.text_arg(args, 2, computed).0;
                node.text = node.label.clone();
                node.pref_w = args
                    .get(3)
                    .and_then(|a| eval_int(a, &self.env))
                    .unwrap_or(0);
                node.pref_h = args
                    .get(4)
                    .and_then(|a| eval_int(a, &self.env))
                    .unwrap_or(0);
            }
            "mui_input" | "mui_textarea" | "mui_text_field" | "mui_secure_field"
            | "mui_date_picker" | "mui_time_picker" | "mui_picker" => {
                node.label = self.text_arg(args, 2, computed).0;
                node.text = self.text_arg(args, 3, computed).0; // placeholder
            }
            "mui_search_field" => {
                node.label = "Search".into();
                node.text = self.text_arg(args, 2, computed).0;
            }
            "mui_checkbox" | "mui_switch" | "mui_toggle" => {
                let (t, d) = self.text_arg(args, 2, computed);
                node.text = t;
                node.dynamic = d;
                node.checked = args
                    .get(3)
                    .and_then(|a| eval_bool(a, &self.env))
                    .unwrap_or(false);
                node.value = Some(if node.checked { 1 } else { 0 });
            }
            "mui_radio" => {
                let (t, d) = self.text_arg(args, 2, computed);
                node.text = t;
                node.dynamic = d;
                node.checked = args
                    .get(4)
                    .and_then(|a| eval_bool(a, &self.env))
                    .unwrap_or(false);
                node.value = Some(if node.checked { 1 } else { 0 });
            }
            "mui_slider" => {
                node.label = self.text_arg(args, 2, computed).0;
                node.text = node.label.clone();
                let lo = args
                    .get(3)
                    .and_then(|a| eval_int(a, &self.env))
                    .unwrap_or(0);
                let hi = args
                    .get(4)
                    .and_then(|a| eval_int(a, &self.env))
                    .unwrap_or(100);
                let v = args
                    .get(5)
                    .and_then(|a| eval_int(a, &self.env))
                    .unwrap_or(lo);
                node.value = Some(if hi > lo {
                    (v - lo) * 100 / (hi - lo)
                } else {
                    0
                });
            }
            "mui_progress" => {
                node.label = self.text_arg(args, 2, computed).0;
                node.text = node.label.clone();
                node.value = args.get(3).and_then(|a| eval_int(a, &self.env));
            }
            "mui_avatar" => {
                node.text = self.text_arg(args, 2, computed).0;
                node.label = self.text_arg(args, 3, computed).0;
            }
            "mui_badge" => {
                let count = args
                    .get(2)
                    .and_then(|a| eval_int(a, &self.env))
                    .unwrap_or(0);
                node.value = Some(count);
                node.text = if count > 99 {
                    "99+".into()
                } else {
                    count.to_string()
                };
                node.label = self.text_arg(args, 3, computed).0;
            }
            "mui_tab" => {
                let (t, d) = self.text_arg(args, 2, computed);
                node.text = t;
                node.dynamic = d;
                node.icon = args
                    .get(3)
                    .and_then(|a| eval_int(a, &self.env))
                    .unwrap_or(0);
                // Old call shape mui_tab(app, root, &"x", true)
                if let Some(sel) = args.get(3).and_then(|a| eval_bool(a, &self.env)) {
                    node.selected = sel;
                    node.value = Some(if sel { 1 } else { 0 });
                }
            }
            "mui_empty_state" => {
                let (t, d) = self.text_arg(args, 2, computed);
                node.text = t;
                node.dynamic = d;
                node.label = self.text_arg(args, 3, computed).0;
            }
            "mui_spacer" => {
                let size = args
                    .get(2)
                    .and_then(|a| eval_int(a, &self.env))
                    .unwrap_or(8);
                node.pref_w = size;
                node.pref_h = size;
            }
            "mui_text_styled" => {
                let (t, d) = self.text_arg(args, 2, computed);
                node.text = t;
                node.dynamic = d;
                if let Some(s) = args.get(3).and_then(|a| eval_int(a, &self.env)) {
                    node.text_style = s.clamp(0, 6);
                }
            }
            _ if node.is_container() && kind != "app_bar" => {
                // Container label argument where the engine has one.
                if matches!(
                    name,
                    "mui_list"
                        | "mui_form"
                        | "mui_drawer"
                        | "mui_bottom_sheet"
                        | "mui_menu"
                        | "mui_screen"
                        | "mui_window"
                        | "mui_sheet"
                        | "mui_component"
                        | "mui_route"
                ) {
                    node.label = self.text_arg(args, 2, computed).0;
                    node.text = node.label.clone();
                } else if name == "mui_dialog" || name == "mui_loading_state" {
                    let (t, d) = self.text_arg(args, 2, computed);
                    node.text = t;
                    node.dynamic = d;
                }
            }
            _ => {
                let (t, d) = self.text_arg(args, 2, computed);
                node.text = t;
                node.dynamic = d;
            }
        }
        // Duplicate literal labels at root are capped (a helper
        // fn inlined by the scan must not flood the phone);
        // container children are real repeated rows and kept.
        if parent == 0
            && !node.text.is_empty()
            && !node.is_container()
            && kind != "tab"
            && kind != "app_bar"
        {
            let seen = self
                .counts
                .entry((preview.to_string(), node.text.clone()))
                .or_insert(0);
            *seen += 1;
            if *seen > 2 {
                return;
            }
        }
        let idx = self.add_node(node, Some(parent));
        self.bind(binding, idx);
    }

    fn setter(&mut self, name: &str, args: &[String], computed: &[(String, String)]) {
        let Some(idx) = args.get(1).and_then(|a| self.resolve(a)) else {
            return;
        };
        let int_arg = |b: &Builder, i: usize| args.get(i).and_then(|a| eval_int(a, &b.env));
        let bool_arg = |b: &Builder, i: usize| args.get(i).and_then(|a| eval_bool(a, &b.env));
        match name {
            "mui_set_flex" => {
                if let Some(v) = int_arg(self, 2) {
                    self.nodes[idx].flex = v.max(0);
                }
            }
            "mui_set_flex_basis" => {
                if let Some(v) = int_arg(self, 2) {
                    self.nodes[idx].flex_basis = v.max(0);
                }
            }
            "mui_set_flex_shrink" => {
                if let Some(v) = int_arg(self, 2) {
                    self.nodes[idx].flex_shrink = v.max(0);
                }
            }
            "mui_set_padding" => {
                if let Some(v) = int_arg(self, 2) {
                    self.nodes[idx].padding = v.max(0);
                }
            }
            "mui_set_gap" => {
                if let Some(v) = int_arg(self, 2) {
                    self.nodes[idx].gap = v.max(0);
                }
            }
            "mui_set_columns" => {
                if let Some(v) = int_arg(self, 2) {
                    self.nodes[idx].columns = v.max(1);
                }
            }
            "mui_set_align" => {
                if let Some(v) = int_arg(self, 2) {
                    self.nodes[idx].align = v.clamp(0, 3);
                }
            }
            "mui_set_justify" => {
                if let Some(v) = int_arg(self, 2) {
                    self.nodes[idx].justify = v.clamp(0, 4);
                }
            }
            "mui_set_pref_size" => {
                if let Some(v) = int_arg(self, 2) {
                    self.nodes[idx].pref_w = v.max(0);
                }
                if let Some(v) = int_arg(self, 3) {
                    self.nodes[idx].pref_h = v.max(0);
                }
            }
            "mui_set_margin" => {
                for slot in 0..4 {
                    if let Some(v) = int_arg(self, 2 + slot) {
                        self.nodes[idx].margin[slot] = v;
                    }
                }
            }
            "mui_set_min_size" => {
                if let Some(v) = int_arg(self, 2) {
                    self.nodes[idx].min_w = v.max(0);
                }
                if let Some(v) = int_arg(self, 3) {
                    self.nodes[idx].min_h = v.max(0);
                }
            }
            "mui_set_max_size" => {
                if let Some(v) = int_arg(self, 2) {
                    self.nodes[idx].max_w = v.max(0);
                }
                if let Some(v) = int_arg(self, 3) {
                    self.nodes[idx].max_h = v.max(0);
                }
            }
            "mui_set_visible" => {
                if let Some(v) = bool_arg(self, 2) {
                    self.nodes[idx].visible = v;
                }
            }
            "mui_set_enabled" => {
                if let Some(v) = bool_arg(self, 2) {
                    self.nodes[idx].enabled = v;
                }
            }
            "mui_set_checked" => {
                if let Some(v) = bool_arg(self, 2) {
                    self.nodes[idx].checked = v;
                    self.nodes[idx].value = Some(if v { 1 } else { 0 });
                }
            }
            "mui_set_selected" => {
                if let Some(v) = bool_arg(self, 2) {
                    self.nodes[idx].selected = v;
                    self.nodes[idx].value = Some(if v { 1 } else { 0 });
                }
            }
            "mui_set_clickable" => {
                if let Some(v) = bool_arg(self, 2) {
                    self.nodes[idx].clickable = v;
                }
            }
            "mui_set_value" => {
                if let Some(v) = int_arg(self, 2) {
                    self.nodes[idx].value = Some(v);
                }
            }
            "mui_set_icon" => {
                if let Some(v) = int_arg(self, 2) {
                    self.nodes[idx].icon = if (0..=13).contains(&v) { v } else { 0 };
                }
            }
            "mui_set_text_style" => {
                if let Some(v) = int_arg(self, 2) {
                    self.nodes[idx].text_style = v.clamp(0, 6);
                }
            }
            "mui_set_radius" => {
                if let Some(v) = int_arg(self, 2) {
                    self.nodes[idx].radius = v.max(0);
                }
            }
            "mui_set_aspect_ratio" => {
                if let Some(v) = int_arg(self, 2) {
                    self.nodes[idx].aspect_mille = v.max(0);
                }
            }
            "mui_set_scroll" => {
                if let Some(v) = int_arg(self, 2) {
                    self.nodes[idx].scroll_y = v.max(0);
                }
            }
            "mui_set_text" => {
                let (t, d) = self.text_arg(args, 2, computed);
                if !t.is_empty() || !d {
                    self.nodes[idx].text = t;
                    self.nodes[idx].dynamic = d;
                }
            }
            "mui_set_label"
            | "mui_set_hint"
            | "mui_set_placeholder"
            | "mui_set_accessibility_label" => {
                let (t, _) = self.text_arg(args, 2, computed);
                if !t.is_empty() {
                    self.nodes[idx].label = t;
                }
            }
            "mui_set_background" => {
                if let Some(c) = args.get(2).and_then(|a| parse_color(a, &self.env)) {
                    self.nodes[idx].bg = c;
                }
            }
            "mui_set_color" => {
                if let Some(c) = args.get(2).and_then(|a| parse_color(a, &self.env)) {
                    self.nodes[idx].fg = c;
                }
            }
            "mui_set_colors" => {
                if let Some(c) = args.get(2).and_then(|a| parse_color(a, &self.env)) {
                    self.nodes[idx].fg = c;
                }
                if let Some(c) = args.get(3).and_then(|a| parse_color(a, &self.env)) {
                    self.nodes[idx].bg = c;
                }
            }
            "mui_set_parent" => {
                if let Some(new_parent) = args.get(2).and_then(|a| self.resolve(a)) {
                    if let Some(old) = self.nodes[idx].parent {
                        self.nodes[old].children.retain(|&c| c != idx);
                    }
                    self.nodes[idx].parent = Some(new_parent);
                    self.nodes[new_parent].children.push(idx);
                }
            }
            "mui_open" => {
                self.nodes[idx].open = true;
                self.nodes[idx].visible = true;
            }
            "mui_close" => {
                self.nodes[idx].open = false;
            }
            "mui_toggle_open" => {
                self.nodes[idx].open = !self.nodes[idx].open;
                self.nodes[idx].visible = true;
            }
            "mui_show_toast" => {
                let (t, d) = self.text_arg(args, 2, computed);
                self.nodes[idx].text = t;
                self.nodes[idx].dynamic = d;
                self.nodes[idx].open = true;
                self.nodes[idx].visible = true;
            }
            "mui_select_tab" => {
                if let Some(sel) = int_arg(self, 2) {
                    let children = self.nodes[idx].children.clone();
                    for (i, child) in children.iter().enumerate() {
                        let on = i as i64 == sel;
                        self.nodes[*child].selected = on;
                        self.nodes[*child].value = Some(if on { 1 } else { 0 });
                    }
                }
            }
            _ => {}
        }
    }
}

struct Block {
    parent_active: bool,
    active: bool,
    is_if: bool,
    taken: bool,
    is_loop: bool,
    loop_count: i64,
    node_start: usize,
}

/// Clone a node subtree under a (possibly new) parent.
fn clone_subtree(nodes: &mut Vec<Node>, idx: usize, parent: usize) -> usize {
    let mut copy = nodes[idx].clone();
    let children = copy.children.clone();
    copy.children = Vec::new();
    copy.parent = Some(parent);
    let new_idx = nodes.len();
    nodes.push(copy);
    for child in children {
        let cloned = clone_subtree(nodes, child, new_idx);
        nodes[new_idx].children.push(cloned);
    }
    new_idx
}

fn parse_tree(source: &str, computed: &[(String, String)]) -> Builder {
    let mut b = Builder {
        nodes: vec![Node::new("column", "container", 0)],
        vars: HashMap::new(),
        env: default_env(source),
        defaults: default_env(source),
        ctx: Ctx {
            dark: false,
            rtl: false,
            rtl_set: false,
            app_w: 360,
            app_h: 640,
            safe: [0; 4],
            font_scale_milli: 1000,
        },
        counts: HashMap::new(),
        app_seen: false,
        loop_depth: 0,
    };
    b.vars.insert("root".into(), 0);
    let mut stack: Vec<Block> = Vec::new();
    // (parent_active, already_taken) of the if-block just closed
    let mut pending_else: Option<(bool, bool)> = None;
    for chunk in chunk_source(source) {
        let parent_active = stack.last().map(|bl| bl.active).unwrap_or(true);
        match chunk.term {
            '{' => {
                let header = chunk.text.trim();
                let mut loop_count = 1i64;
                let mut is_loop = false;
                let (active, is_if) = if let Some(cond) = header.strip_prefix("else if") {
                    let (pa, taken) = pending_else.unwrap_or((parent_active, false));
                    let c = eval_bool(cond.trim(), &b.env);
                    (pa && !taken && c != Some(false), true)
                } else if header == "else" || header.starts_with("else ") {
                    let (pa, taken) = pending_else.unwrap_or((parent_active, false));
                    (pa && !taken, true)
                } else if let Some(cond) = header
                    .strip_prefix("if ")
                    .or_else(|| header.strip_prefix("if(").map(|_| &header[2..]))
                {
                    let c = eval_bool(cond.trim(), &b.env);
                    (parent_active && c != Some(false), true)
                } else if header.starts_with("while") || header.starts_with("for") {
                    // Loop body is the row template; a literal
                    // bound (while col < 4) replicates it, an
                    // unknown bound shows it once.
                    is_loop = true;
                    if let Some(cond) = header.strip_prefix("while") {
                        let cond = cond.trim();
                        for (op, inclusive) in [("<=", true), ("<", false)] {
                            if let Some((var, bound)) = cond.split_once(op) {
                                let init = eval_int(var.trim(), &b.env).unwrap_or(0);
                                if let Some(n) = eval_int(bound.trim(), &b.env) {
                                    loop_count =
                                        (n - init + if inclusive { 1 } else { 0 }).clamp(1, 12);
                                }
                                break;
                            }
                        }
                    }
                    (parent_active, false)
                } else if let Some(rest) = header
                    .strip_prefix("fn ")
                    .or_else(|| header.strip_prefix("pub fn "))
                {
                    let fname = rest
                        .split(|c: char| !(c.is_ascii_alphanumeric() || c == '_'))
                        .next()
                        .unwrap_or("");
                    // Fresh default state per function: locals
                    // and node bindings do not leak across fns
                    // (a handler's mui_show_toast must not open
                    // the rebuild tree's toast).
                    b.env = b.defaults.clone();
                    b.vars.retain(|k, _| k == "root");
                    // Engine definitions are not an app screen.
                    (parent_active && !fname.starts_with("mui_"), false)
                } else {
                    (parent_active, false)
                };
                pending_else = None;
                stack.push(Block {
                    parent_active,
                    active,
                    is_if,
                    taken: active,
                    is_loop,
                    loop_count,
                    node_start: b.nodes.len(),
                });
            }
            ';' => {
                if parent_active {
                    b.loop_depth = stack.iter().filter(|bl| bl.is_loop).count();
                    b.process_statement(&chunk.text, chunk.line, computed);
                }
                pending_else = None;
            }
            '}' => {
                if parent_active && chunk.text.contains("mui_") {
                    b.loop_depth = stack.iter().filter(|bl| bl.is_loop).count();
                    b.process_statement(&chunk.text, chunk.line, computed);
                }
                if let Some(block) = stack.pop() {
                    if block.is_loop && block.active && block.loop_count > 1 {
                        // Replicate the template roots created in
                        // this loop (parent existed before it).
                        let roots: Vec<usize> = (block.node_start..b.nodes.len())
                            .filter(|&i| {
                                b.nodes[i]
                                    .parent
                                    .map(|par| par < block.node_start)
                                    .unwrap_or(false)
                            })
                            .collect();
                        for root in roots {
                            let parent = b.nodes[root].parent.unwrap_or(0);
                            let pos = b.nodes[parent]
                                .children
                                .iter()
                                .position(|&c| c == root)
                                .map(|p| p + 1)
                                .unwrap_or(b.nodes[parent].children.len());
                            let mut clones = Vec::new();
                            for _ in 1..block.loop_count {
                                clones.push(clone_subtree(&mut b.nodes, root, parent));
                            }
                            for (offset, clone) in clones.into_iter().enumerate() {
                                b.nodes[parent].children.insert(pos + offset, clone);
                            }
                        }
                    }
                    pending_else = if block.is_if {
                        Some((block.parent_active, block.taken))
                    } else {
                        None
                    };
                }
            }
            _ => {}
        }
    }
    if !b.ctx.rtl_set {
        // Dynamic RTL (app.rtl from the OS) with Arabic UI
        // text previews RTL, the phone's Arabic locale.
        b.ctx.rtl = source
            .chars()
            .any(|c| ('\u{0600}'..='\u{06ff}').contains(&c));
    }
    b
}

// ---------- measure (mirrors mui_measure) ----------

fn text_width(ctx: &Ctx, text: &str, style: i64) -> i64 {
    // Estimated advances (the gfx font is not available to
    // Studio): Arabic ~0.64em (browser Tahoma/system Arabic
    // is wider than the gfx font; 0.58em under-measured and
    // wrapped lines overlapped), Latin ~0.5em, digits 0.55em.
    let fs = ctx.font_size(style) as f64;
    let mut w = 0.0f64;
    for c in text.chars() {
        let f = match c {
            ' ' => 0.30,
            '\u{064b}'..='\u{0652}' => 0.0, // Arabic vowel marks
            '\u{0600}'..='\u{06ff}' => 0.64,
            '0'..='9' => 0.55,
            'A'..='Z' => 0.65,
            'a'..='z' => 0.50,
            '.' | ',' | ':' | ';' | '|' | '!' | '?' | '%' => 0.35,
            _ => 0.55,
        };
        w += f * fs;
    }
    w.ceil() as i64
}

fn text_lines(ctx: &Ctx, text: &str, style: i64, avail_w: i64) -> i64 {
    if text.is_empty() {
        return 1;
    }
    let mut lines = 0i64;
    for para in text.split('\n') {
        if avail_w <= 0 {
            lines += 1;
            continue;
        }
        let mut cur = 0i64;
        let mut count = 1i64;
        for word in para.split(' ') {
            let ww = text_width(ctx, word, style);
            let need = if cur > 0 {
                cur + ctx.font_size(style) / 3 + ww
            } else {
                ww
            };
            if cur > 0 && need > avail_w {
                count += 1;
                cur = ww;
            } else {
                cur = need;
            }
            while cur > avail_w && avail_w > 0 {
                count += 1;
                cur -= avail_w;
            }
        }
        lines += count;
    }
    lines.max(1)
}

fn flow_children(nodes: &[Node], idx: usize) -> Vec<usize> {
    nodes[idx]
        .children
        .iter()
        .copied()
        .filter(|&c| nodes[c].visible && !nodes[c].is_overlay())
        .collect()
}

fn measure(ctx: &Ctx, nodes: &[Node], idx: usize, avail_w: i64, avail_h: i64) -> (i64, i64) {
    let n = &nodes[idx];
    if !n.visible {
        return (0, 0);
    }
    let touch = 48i64;
    let style = n.text_style;
    let (mut w, mut h) = match n.kind {
        "text" => {
            // Dynamic text with no literal fragment still
            // occupies a readable line (rendered as a content
            // bar in the preview, never "···" placeholder).
            let tw = if n.text.is_empty() && n.dynamic {
                160
            } else {
                text_width(ctx, &n.text, style)
            };
            if avail_w > 0 && tw > avail_w {
                (
                    avail_w,
                    text_lines(ctx, &n.text, style, avail_w) * ctx.line_h(style),
                )
            } else if n.text.contains('\n') {
                (
                    tw,
                    text_lines(ctx, &n.text, style, avail_w) * ctx.line_h(style),
                )
            } else {
                (tw, ctx.line_h(style))
            }
        }
        "icon" => {
            let s = if n.clickable { touch } else { 24 };
            (s, s)
        }
        "image" => {
            let w = if n.pref_w > 0 {
                n.pref_w
            } else if avail_w > 0 {
                avail_w
            } else {
                160
            };
            let h = if n.pref_h > 0 {
                n.pref_h
            } else {
                (w * 3 + 2) / 4
            };
            (w, h)
        }
        "button" => (
            (text_width(ctx, &n.text, style) + 32)
                .max(if n.text.is_empty() && n.dynamic { 120 } else { 64 }),
            touch.max(ctx.line_h(style) + 16),
        ),
        "input" => (
            if avail_w > 0 { avail_w } else { 240 },
            56.max(ctx.line_h(4) + ctx.line_h(0) + 18),
        ),
        "textarea" => (
            if avail_w > 0 { avail_w } else { 240 },
            96.max(text_lines(ctx, &n.text, style, avail_w.max(1)) * ctx.line_h(style) + 24),
        ),
        "checkbox" | "radio" => (touch.max(36 + text_width(ctx, &n.text, style)), touch),
        "switch" => (60 + text_width(ctx, &n.text, style), touch),
        "slider" => (if avail_w > 0 { avail_w } else { 200 }, touch),
        "avatar" => {
            let s = if n.clickable { touch } else { 40 };
            (s, s)
        }
        "badge" => (
            20.max(text_width(ctx, &n.text, style) + 12),
            20.max(ctx.line_h(style) + 2),
        ),
        "progress" => (if avail_w > 0 { avail_w } else { 200 }, 8),
        "chart" => (if avail_w > 0 { avail_w } else { 320 }, 180),
        "validation" => {
            if n.text.is_empty() {
                (0, 0)
            } else {
                let tw = text_width(ctx, &n.text, style);
                (
                    if avail_w > 0 { tw.min(avail_w) } else { tw },
                    text_lines(ctx, &n.text, style, avail_w) * ctx.line_h(style) + 4,
                )
            }
        }
        "tab" => (
            touch.max(text_width(ctx, &n.text, style) + 24),
            if n.icon != 0 {
                64.max(40 + ctx.line_h(4))
            } else {
                64.max(ctx.line_h(style) + 16)
            },
        ),
        "menu_item" => (if avail_w > 0 { avail_w } else { 220 }, touch),
        "app_bar" => (
            if avail_w > 0 { avail_w } else { ctx.app_w },
            56.max(ctx.line_h(style) + 16),
        ),
        "tab_bar" => (
            if avail_w > 0 { avail_w } else { ctx.app_w },
            64.max(40 + ctx.line_h(4)),
        ),
        "drawer" => ((ctx.app_w * 4 / 5).min(320), ctx.app_h),
        "dialog" => {
            let w = 560.min((ctx.app_w - 48).max(1));
            let inner = measure_column(ctx, nodes, idx, w);
            (
                w,
                inner
                    .1
                    .min((ctx.app_h - 48).max(1))
                    .max(96.min((ctx.app_h - 48).max(1))),
            )
        }
        "bottom_sheet" | "sheet" => {
            let inner = measure_column(ctx, nodes, idx, ctx.app_w);
            (ctx.app_w, inner.1.min(ctx.app_h * 9 / 10).max(64))
        }
        "menu" | "context_menu" => {
            let inner = measure_column(ctx, nodes, idx, 220);
            (220, inner.1)
        }
        "toast" => {
            let w = (text_width(ctx, &n.text, 0) + 32).min((ctx.app_w - 32).max(1));
            let lines = text_lines(ctx, &n.text, 0, (w - 32).max(1));
            (w, touch.max(lines * ctx.line_h(0) + 24))
        }
        "empty" | "loading" => {
            let inner = measure_column(ctx, nodes, idx, avail_w);
            (
                if avail_w > 0 {
                    avail_w
                } else {
                    inner.0.max(240)
                },
                if avail_h > 0 {
                    avail_h
                } else {
                    (inner.1 + 96).max(160)
                },
            )
        }
        "column" | "form" | "list" | "card" | "screen" | "component" | "radio_group"
        | "tab_view" | "list_view" | "panel" | "route" | "window" | "keyboard_avoidance" => {
            let inner = measure_column(ctx, nodes, idx, avail_w);
            let w = if avail_w > 0
                && matches!(
                    n.kind,
                    "card" | "form" | "screen" | "window" | "panel" | "list_view"
                ) {
                avail_w
            } else {
                inner.0
            };
            let h = if avail_h > 0 && matches!(n.kind, "screen" | "window") {
                avail_h
            } else {
                inner.1
            };
            (w, h)
        }
        "row" => measure_row(ctx, nodes, idx, avail_h),
        "grid" => measure_grid(ctx, nodes, idx, avail_w),
        "wrap" => measure_wrap(ctx, nodes, idx, avail_w),
        "stack" | "gesture" => {
            let inner_w = if avail_w > 0 {
                (avail_w - n.padding * 2).max(0)
            } else {
                0
            };
            let inner_h = if avail_h > 0 {
                (avail_h - n.padding * 2).max(0)
            } else {
                0
            };
            let (mut w, mut h) = (0, 0);
            for c in flow_children(nodes, idx) {
                let m = measure(ctx, nodes, c, inner_w, inner_h);
                w = w.max(m.0);
                h = h.max(m.1);
            }
            (w + n.padding * 2, h + n.padding * 2)
        }
        "scroll" | "lazy" | "safe_area" | "overlay" => (
            if avail_w > 0 { avail_w } else { ctx.app_w },
            if avail_h > 0 { avail_h } else { ctx.app_h },
        ),
        "nav_stack" => {
            let children = flow_children(nodes, idx);
            match children.last() {
                Some(&last) => {
                    let m = measure(ctx, nodes, last, avail_w, avail_h);
                    (if avail_w > 0 { avail_w } else { m.0 }, m.1)
                }
                None => (avail_w, 0),
            }
        }
        "spacer" => (
            if n.pref_w > 0 { n.pref_w } else { 8 },
            if n.pref_h > 0 { n.pref_h } else { 8 },
        ),
        "divider" => (if avail_w > 0 { avail_w } else { 100 }, 1),
        "tooltip" => (text_width(ctx, &n.text, 4) + 16, 28.max(ctx.line_h(4) + 10)),
        _ => (avail_w.max(0), ctx.line_h(style)),
    };
    if n.pref_w > 0 && !matches!(n.kind, "image" | "spacer") {
        w = n.pref_w;
    }
    if n.pref_h > 0 && !matches!(n.kind, "image" | "spacer") {
        h = n.pref_h;
    }
    if n.max_w > 0 && w > n.max_w {
        w = n.max_w;
    }
    if n.min_w > 0 && w < n.min_w {
        w = n.min_w;
    }
    if n.aspect_mille > 0 && w > 0 && n.pref_h <= 0 {
        h = (w * 1000 + n.aspect_mille / 2) / n.aspect_mille;
    }
    if n.max_h > 0 && h > n.max_h {
        h = n.max_h;
    }
    if n.min_h > 0 && h < n.min_h {
        h = n.min_h;
    }
    (
        (w + n.margin[0] + n.margin[2]).max(0),
        (h + n.margin[1] + n.margin[3]).max(0),
    )
}

fn measure_column(ctx: &Ctx, nodes: &[Node], idx: usize, avail_w: i64) -> (i64, i64) {
    let n = &nodes[idx];
    let inner_w = if avail_w > 0 {
        (avail_w - n.padding * 2).max(0)
    } else {
        0
    };
    let children = flow_children(nodes, idx);
    let (mut w, mut h) = (0i64, n.padding * 2);
    for (i, c) in children.iter().enumerate() {
        let m = measure(ctx, nodes, *c, inner_w, 0);
        w = w.max(m.0);
        h += m.1;
        if i > 0 {
            h += n.gap;
        }
    }
    if matches!(n.kind, "dialog" | "empty" | "loading") && !n.text.is_empty() {
        w = w.max(text_width(ctx, &n.text, n.text_style));
        h += ctx.line_h(n.text_style) + n.gap;
    }
    (w + n.padding * 2, h)
}

fn measure_row(ctx: &Ctx, nodes: &[Node], idx: usize, avail_h: i64) -> (i64, i64) {
    let n = &nodes[idx];
    let inner_h = if avail_h > 0 {
        (avail_h - n.padding * 2).max(0)
    } else {
        0
    };
    let children = flow_children(nodes, idx);
    let (mut w, mut h) = (n.padding * 2, 0i64);
    for (i, c) in children.iter().enumerate() {
        let m = measure(ctx, nodes, *c, 0, inner_h);
        w += m.0;
        if i > 0 {
            w += n.gap;
        }
        h = h.max(m.1);
    }
    (w, h + n.padding * 2)
}

fn grid_cell_w(ctx: &Ctx, nodes: &[Node], idx: usize, avail_w: i64) -> i64 {
    let n = &nodes[idx];
    let cols = n.columns.max(1);
    let total = if avail_w > 0 { avail_w } else { ctx.app_w };
    ((total - n.padding * 2 - n.gap * (cols - 1)).max(0)) / cols
}

fn measure_grid(ctx: &Ctx, nodes: &[Node], idx: usize, avail_w: i64) -> (i64, i64) {
    let n = &nodes[idx];
    let cols = n.columns.max(1) as usize;
    let cell_w = grid_cell_w(ctx, nodes, idx, avail_w);
    let children = flow_children(nodes, idx);
    let mut h = n.padding * 2;
    let mut row_h = 0;
    for (i, c) in children.iter().enumerate() {
        let m = measure(ctx, nodes, *c, cell_w, 0);
        row_h = row_h.max(m.1);
        if (i + 1) % cols == 0 || i + 1 == children.len() {
            h += row_h;
            if i + 1 != children.len() {
                h += n.gap;
            }
            row_h = 0;
        }
    }
    let w = if avail_w > 0 {
        avail_w
    } else {
        cell_w * cols as i64 + n.gap * (cols as i64 - 1) + n.padding * 2
    };
    (w, h)
}

fn measure_wrap(ctx: &Ctx, nodes: &[Node], idx: usize, avail_w: i64) -> (i64, i64) {
    let n = &nodes[idx];
    let inner_w = if avail_w > 0 {
        (avail_w - n.padding * 2).max(0)
    } else {
        0
    };
    let children = flow_children(nodes, idx);
    let (mut line_w, mut line_h, mut best_w) = (0i64, 0i64, 0i64);
    let mut total_h = n.padding * 2;
    for c in children {
        let m = measure(ctx, nodes, c, inner_w, 0);
        let need = if line_w > 0 { n.gap + m.0 } else { m.0 };
        if inner_w > 0 && line_w > 0 && line_w + need > inner_w {
            total_h += line_h + n.gap;
            best_w = best_w.max(line_w);
            line_w = m.0;
            line_h = m.1;
        } else {
            line_w += need;
            line_h = line_h.max(m.1);
        }
    }
    best_w = best_w.max(line_w);
    total_h += line_h;
    (
        if avail_w > 0 {
            avail_w
        } else {
            best_w + n.padding * 2
        },
        total_h,
    )
}

// ---------- arrange (mirrors mui_arrange_*) ----------

fn align_place(align: i64, start: i64, extent: i64, size: i64) -> (i64, i64) {
    let extent = extent.max(0);
    let size = size.min(extent).max(0);
    match align {
        1 => (start + (extent - size) / 2, size),
        2 => (start + extent - size, size),
        3 => (start, extent),
        _ => (start, size),
    }
}

fn justify_start(justify: i64, leftover: i64, count: usize) -> i64 {
    if leftover <= 0 || count == 0 {
        return 0;
    }
    match justify {
        1 => leftover / 2,
        2 => leftover,
        4 => leftover / (2 * count as i64),
        _ => 0,
    }
}

fn justify_gap_after(justify: i64, leftover: i64, count: usize, i: usize) -> i64 {
    if leftover <= 0 || count <= 1 || i + 1 >= count {
        return 0;
    }
    match justify {
        3 => {
            let gaps = (count - 1) as i64;
            leftover / gaps + if (i as i64) < leftover % gaps { 1 } else { 0 }
        }
        4 => {
            let unit = leftover / (2 * count as i64);
            2 * unit
        }
        _ => 0,
    }
}

/// Flex main sizes: fixed children keep measured size, flex
/// children share the remainder over their basis.
fn flex_sizes(weights: &[i64], bases: &[i64], available: i64) -> Vec<i64> {
    let total_weight: i64 = weights.iter().sum();
    let fixed: i64 = weights
        .iter()
        .zip(bases)
        .filter(|(w, _)| **w <= 0)
        .map(|(_, b)| *b)
        .sum();
    let flex_basis: i64 = weights
        .iter()
        .zip(bases)
        .filter(|(w, _)| **w > 0)
        .map(|(_, b)| *b)
        .sum();
    let extra = (available - fixed - flex_basis).max(0);
    let mut sizes: Vec<i64> = weights
        .iter()
        .zip(bases)
        .map(|(w, b)| {
            if *w > 0 && total_weight > 0 {
                b + extra * w / total_weight
            } else {
                *b
            }
        })
        .collect();
    // Remainder dp to the first flex children, exact fit.
    if total_weight > 0 {
        let mut given: i64 = sizes.iter().sum();
        let mut i = 0;
        while given < available && i < sizes.len() * 2 {
            let at = i % sizes.len().max(1);
            if weights[at] > 0 {
                sizes[at] += 1;
                given += 1;
            }
            i += 1;
        }
    }
    sizes
}

/// Proportional overflow shrink respecting flex_shrink=0.
fn shrink_overflow(nodes: &[Node], children: &[usize], sizes: &mut [i64], overflow: i64) {
    if overflow <= 0 {
        return;
    }
    let shrinkable: i64 = children
        .iter()
        .zip(sizes.iter())
        .filter(|(c, _)| nodes[**c].flex_shrink > 0)
        .map(|(_, s)| *s)
        .sum();
    if shrinkable <= 0 {
        return;
    }
    let target = (shrinkable - overflow).max(0);
    let mut given = 0i64;
    for (c, s) in children.iter().zip(sizes.iter_mut()) {
        if nodes[*c].flex_shrink > 0 && *s > 0 {
            *s = *s * target / shrinkable;
            given += *s;
        }
    }
    let mut i = 0;
    while given < target && !children.is_empty() && i < children.len() * 2 {
        let at = i % children.len();
        if nodes[children[at]].flex_shrink > 0 {
            sizes[at] += 1;
            given += 1;
        }
        i += 1;
    }
}

#[allow(clippy::too_many_arguments)]
fn arrange(
    ctx: &Ctx,
    nodes: &mut Vec<Node>,
    idx: usize,
    x: i64,
    y: i64,
    w: i64,
    h: i64,
    clip: (i64, i64, i64, i64),
    depth: usize,
) {
    if depth > 64 || idx >= nodes.len() {
        return;
    }
    let m = nodes[idx].margin;
    let (x, y) = (x + m[0], y + m[1]);
    let (w, h) = ((w - m[0] - m[2]).max(0), (h - m[1] - m[3]).max(0));
    nodes[idx].rect = (x, y, w, h);
    nodes[idx].clip = clip;
    let kind = nodes[idx].kind;
    match kind {
        "column" | "form" | "list" | "card" | "dialog" | "bottom_sheet" | "drawer" | "menu"
        | "screen" | "component" | "radio_group" | "tab_view" | "list_view" | "panel" | "route"
        | "window" | "sheet" | "context_menu" => {
            arrange_column(ctx, nodes, idx, x, y, w, h, clip, depth)
        }
        "row" | "app_bar" | "tab_bar" => arrange_row(ctx, nodes, idx, x, y, w, h, clip, depth),
        "grid" => arrange_grid(ctx, nodes, idx, x, y, w, h, clip, depth),
        "wrap" => arrange_wrap(ctx, nodes, idx, x, y, w, h, clip, depth),
        "stack" | "overlay" | "gesture" => arrange_stack(ctx, nodes, idx, x, y, w, h, clip, depth),
        "scroll" => arrange_scroll(ctx, nodes, idx, x, y, w, h, clip, depth),
        "lazy" => arrange_lazy(ctx, nodes, idx, x, y, w, h, clip, depth),
        "safe_area" => {
            let padding = nodes[idx].padding;
            let inner = (
                x + ctx.safe[0] + padding,
                y + ctx.safe[1] + padding,
                (w - ctx.safe[0] - ctx.safe[2] - padding * 2).max(0),
                (h - ctx.safe[1] - ctx.safe[3] - padding * 2).max(0),
            );
            for c in flow_children(nodes, idx) {
                arrange(
                    ctx,
                    nodes,
                    c,
                    inner.0,
                    inner.1,
                    inner.2,
                    inner.3,
                    clip,
                    depth + 1,
                );
            }
        }
        "nav_stack" => {
            let children = flow_children(nodes, idx);
            for (i, c) in children.iter().enumerate() {
                if i + 1 == children.len() {
                    arrange(ctx, nodes, *c, x, y, w, h, clip, depth + 1);
                } else {
                    arrange(ctx, nodes, *c, x, y, 0, 0, clip, depth + 1);
                }
            }
        }
        "keyboard_avoidance" => {
            let padding = nodes[idx].padding;
            for c in flow_children(nodes, idx) {
                arrange(
                    ctx,
                    nodes,
                    c,
                    x + padding,
                    y + padding,
                    (w - padding * 2).max(0),
                    (h - padding * 2).max(0),
                    clip,
                    depth + 1,
                );
            }
        }
        "empty" | "loading" => {
            let children = flow_children(nodes, idx);
            let inner = measure_column(ctx, nodes, idx, w);
            let mut cy = y + ((h - inner.1) / 2).max(0) + ctx.line_h(nodes[idx].text_style) + 8;
            for c in children {
                let mm = measure(ctx, nodes, c, w, 0);
                arrange(
                    ctx,
                    nodes,
                    c,
                    x + (w - mm.0) / 2,
                    cy,
                    mm.0,
                    mm.1,
                    clip,
                    depth + 1,
                );
                cy += mm.1 + 8;
            }
        }
        _ => {}
    }
}

#[allow(clippy::too_many_arguments)]
fn arrange_column(
    ctx: &Ctx,
    nodes: &mut Vec<Node>,
    idx: usize,
    x: i64,
    y: i64,
    w: i64,
    h: i64,
    clip: (i64, i64, i64, i64),
    depth: usize,
) {
    let (padding, gap, align, justify) = {
        let n = &nodes[idx];
        (n.padding, n.gap, n.align, n.justify)
    };
    let inner_x = x + padding;
    let inner_y = y + padding;
    let inner_w = (w - padding * 2).max(0);
    let inner_h = (h - padding * 2).max(0);
    let children = flow_children(nodes, idx);
    let mut widths = Vec::new();
    let mut weights = Vec::new();
    let mut bases = Vec::new();
    for &c in &children {
        let mm = measure(ctx, nodes, c, inner_w, inner_h);
        widths.push(mm.0);
        weights.push(nodes[c].flex);
        bases.push(if nodes[c].flex > 0 {
            nodes[c].flex_basis
        } else {
            mm.1
        });
    }
    let gaps = if children.len() > 1 {
        gap * (children.len() as i64 - 1)
    } else {
        0
    };
    let mut heights = flex_sizes(&weights, &bases, inner_h - gaps);
    let mut leftover = inner_h - heights.iter().sum::<i64>() - gaps;
    if leftover < 0 {
        // Scroll viewports shrink first (to 48, then 0) so
        // fixed controls stay on screen (engine rule).
        for pass in 0..2 {
            for (i, &c) in children.iter().enumerate() {
                if leftover >= 0 {
                    break;
                }
                if matches!(nodes[c].kind, "scroll" | "lazy") && nodes[c].flex == 0 {
                    let floor = if pass == 0 { heights[i].min(48) } else { 0 };
                    let cut = (heights[i] - floor).min(-leftover).max(0);
                    heights[i] -= cut;
                    leftover += cut;
                }
            }
        }
    }
    if leftover < 0 {
        shrink_overflow(nodes, &children, &mut heights, -leftover);
        leftover = 0;
    }
    let mut cy = inner_y + justify_start(justify, leftover, children.len());
    for (i, &c) in children.iter().enumerate() {
        let mut child_align = align;
        if ctx.rtl && align == 0 {
            child_align = 2;
        } else if ctx.rtl && align == 2 {
            child_align = 0;
        }
        if align == 3
            && (nodes[c].pref_w > 0
                || matches!(nodes[c].kind, "icon" | "image" | "avatar" | "badge"))
        {
            child_align = if ctx.rtl { 2 } else { 0 };
        }
        let cross = align_place(child_align, inner_x, inner_w, widths[i]);
        arrange(
            ctx,
            nodes,
            c,
            cross.0,
            cy,
            cross.1,
            heights[i],
            clip,
            depth + 1,
        );
        cy += heights[i] + gap + justify_gap_after(justify, leftover, children.len(), i);
    }
    nodes[idx].content_h = gaps + padding * 2 + heights.iter().sum::<i64>();
}

#[allow(clippy::too_many_arguments)]
fn arrange_row(
    ctx: &Ctx,
    nodes: &mut Vec<Node>,
    idx: usize,
    x: i64,
    y: i64,
    w: i64,
    h: i64,
    clip: (i64, i64, i64, i64),
    depth: usize,
) {
    let (padding, gap, align, justify, kind) = {
        let n = &nodes[idx];
        (n.padding, n.gap, n.align, n.justify, n.kind)
    };
    let inner_x = x + padding;
    let inner_y = y + padding;
    let inner_w = (w - padding * 2).max(0);
    let inner_h = (h - padding * 2).max(0);
    let children = flow_children(nodes, idx);
    let mut heights = Vec::new();
    let mut weights = Vec::new();
    let mut bases = Vec::new();
    for &c in &children {
        let flex = if kind == "tab_bar" { 1 } else { nodes[c].flex };
        let mm = measure(ctx, nodes, c, 0, inner_h);
        heights.push(mm.1);
        weights.push(flex);
        bases.push(if flex > 0 {
            if nodes[c].flex > 0 {
                nodes[c].flex_basis
            } else {
                0
            }
        } else {
            mm.0
        });
    }
    let gaps = if children.len() > 1 {
        gap * (children.len() as i64 - 1)
    } else {
        0
    };
    let mut widths = flex_sizes(&weights, &bases, inner_w - gaps);
    let mut leftover = inner_w - widths.iter().sum::<i64>() - gaps;
    if leftover < 0 {
        shrink_overflow(nodes, &children, &mut widths, -leftover);
        leftover = 0;
    }
    let jstart = justify_start(justify, leftover, children.len());
    let mut cx = if ctx.rtl {
        inner_x + inner_w - jstart
    } else {
        inner_x + jstart
    };
    for (i, &c) in children.iter().enumerate() {
        let cross = align_place(align, inner_y, inner_h, heights[i]);
        let child_x = if ctx.rtl { cx - widths[i] } else { cx };
        arrange(
            ctx,
            nodes,
            c,
            child_x,
            cross.0,
            widths[i],
            cross.1,
            clip,
            depth + 1,
        );
        let jgap = justify_gap_after(justify, leftover, children.len(), i);
        if ctx.rtl {
            cx -= widths[i] + gap + jgap;
        } else {
            cx += widths[i] + gap + jgap;
        }
    }
    nodes[idx].content_h = inner_h;
}

#[allow(clippy::too_many_arguments)]
fn arrange_grid(
    ctx: &Ctx,
    nodes: &mut Vec<Node>,
    idx: usize,
    x: i64,
    y: i64,
    w: i64,
    h: i64,
    clip: (i64, i64, i64, i64),
    depth: usize,
) {
    let _ = h;
    let (padding, gap, align, cols) = {
        let n = &nodes[idx];
        (n.padding, n.gap, n.align, n.columns.max(1) as usize)
    };
    let cell_w = grid_cell_w(ctx, nodes, idx, w);
    let inner_w = (w - padding * 2 - gap * (cols as i64 - 1)).max(0);
    let rem = inner_w - cell_w * cols as i64;
    let children = flow_children(nodes, idx);
    let mut cy = y + padding;
    let mut i = 0;
    while i < children.len() {
        let mut row_h = 0;
        for j in i..(i + cols).min(children.len()) {
            let cw = cell_w + if ((j - i) as i64) < rem { 1 } else { 0 };
            row_h = row_h.max(measure(ctx, nodes, children[j], cw, 0).1);
        }
        for j in i..(i + cols).min(children.len()) {
            let col = (j - i) as i64;
            let col_w = cell_w + if col < rem { 1 } else { 0 };
            let before = col.min(rem);
            let mut cell_x = x + padding + col * (cell_w + gap) + before;
            if ctx.rtl {
                cell_x = x + w - padding - (cell_x - x - padding) - col_w;
            }
            let mm = measure(ctx, nodes, children[j], col_w, 0);
            let (mut child_w, mut child_x, mut child_h, mut child_y) = (col_w, cell_x, row_h, cy);
            if align != 3 {
                child_w = mm.0.min(col_w);
                child_h = mm.1.min(row_h);
                if align == 1 {
                    child_x = cell_x + (col_w - child_w) / 2;
                    child_y = cy + (row_h - child_h) / 2;
                } else if align == 2 {
                    child_x = if ctx.rtl {
                        cell_x
                    } else {
                        cell_x + col_w - child_w
                    };
                    child_y = cy + row_h - child_h;
                } else if ctx.rtl {
                    child_x = cell_x + col_w - child_w;
                }
            }
            arrange(
                ctx,
                nodes,
                children[j],
                child_x,
                child_y,
                child_w,
                child_h,
                clip,
                depth + 1,
            );
        }
        cy += row_h + gap;
        i += cols;
    }
    nodes[idx].content_h = if children.is_empty() {
        padding * 2
    } else {
        cy - gap - y + padding
    };
}

#[allow(clippy::too_many_arguments)]
fn arrange_stack(
    ctx: &Ctx,
    nodes: &mut Vec<Node>,
    idx: usize,
    x: i64,
    y: i64,
    w: i64,
    h: i64,
    clip: (i64, i64, i64, i64),
    depth: usize,
) {
    let (padding, align, justify) = {
        let n = &nodes[idx];
        (n.padding, n.align, n.justify)
    };
    let inner_x = x + padding;
    let inner_y = y + padding;
    let inner_w = (w - padding * 2).max(0);
    let inner_h = (h - padding * 2).max(0);
    let mut halign = align;
    if ctx.rtl && align == 0 {
        halign = 2;
    } else if ctx.rtl && align == 2 {
        halign = 0;
    }
    for c in flow_children(nodes, idx) {
        if nodes[c].flex > 0 {
            arrange(
                ctx,
                nodes,
                c,
                inner_x,
                inner_y,
                inner_w,
                inner_h,
                clip,
                depth + 1,
            );
        } else {
            let mm = measure(ctx, nodes, c, inner_w, inner_h);
            let px = align_place(halign, inner_x, inner_w, mm.0);
            let valign = match justify {
                1 => 1,
                2 => 2,
                _ => 0,
            };
            let py = align_place(valign, inner_y, inner_h, mm.1);
            arrange(ctx, nodes, c, px.0, py.0, px.1, py.1, clip, depth + 1);
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn arrange_scroll(
    ctx: &Ctx,
    nodes: &mut Vec<Node>,
    idx: usize,
    x: i64,
    y: i64,
    w: i64,
    h: i64,
    clip: (i64, i64, i64, i64),
    depth: usize,
) {
    let (padding, gap, align) = {
        let n = &nodes[idx];
        (n.padding, n.gap, n.align)
    };
    let inner_w = (w - padding * 2).max(0);
    let children = flow_children(nodes, idx);
    let mut total = padding * 2;
    for (i, &c) in children.iter().enumerate() {
        total += measure(ctx, nodes, c, inner_w, 0).1;
        if i > 0 {
            total += gap;
        }
    }
    nodes[idx].content_h = total;
    let max_scroll = (total - h).max(0);
    let offset = nodes[idx].scroll_y.clamp(0, max_scroll);
    nodes[idx].scroll_y = offset;
    // Children clip to the scroll viewport.
    let view = intersect(clip, (x, y, w, h));
    let mut cy = y + padding - offset;
    for &c in &children {
        let mm = measure(ctx, nodes, c, inner_w, 0);
        let mut child_align = align;
        if ctx.rtl && child_align == 0 {
            child_align = 2;
        } else if ctx.rtl && child_align == 2 {
            child_align = 0;
        }
        if child_align == 3
            && (nodes[c].pref_w > 0
                || matches!(nodes[c].kind, "icon" | "image" | "avatar" | "badge"))
        {
            child_align = if ctx.rtl { 2 } else { 0 };
        }
        let cross = align_place(child_align, x + padding, inner_w, mm.0);
        arrange(ctx, nodes, c, cross.0, cy, cross.1, mm.1, view, depth + 1);
        cy += mm.1 + gap;
    }
}

#[allow(clippy::too_many_arguments)]
fn arrange_lazy(
    ctx: &Ctx,
    nodes: &mut Vec<Node>,
    idx: usize,
    x: i64,
    y: i64,
    w: i64,
    h: i64,
    clip: (i64, i64, i64, i64),
    depth: usize,
) {
    let item_h = nodes[idx].item_h.max(1);
    let total = nodes[idx].item_count * item_h;
    nodes[idx].content_h = total;
    let offset = nodes[idx].scroll_y.clamp(0, (total - h).max(0));
    nodes[idx].scroll_y = offset;
    let view = intersect(clip, (x, y, w, h));
    for (i, c) in flow_children(nodes, idx).iter().enumerate() {
        arrange(
            ctx,
            nodes,
            *c,
            x,
            y + i as i64 * item_h - offset,
            w,
            item_h,
            view,
            depth + 1,
        );
    }
}

#[allow(clippy::too_many_arguments)]
fn arrange_wrap(
    ctx: &Ctx,
    nodes: &mut Vec<Node>,
    idx: usize,
    x: i64,
    y: i64,
    w: i64,
    h: i64,
    clip: (i64, i64, i64, i64),
    depth: usize,
) {
    let _ = h;
    let (padding, gap, align, justify) = {
        let n = &nodes[idx];
        (n.padding, n.gap, n.align, n.justify)
    };
    let inner_w = (w - padding * 2).max(0);
    let children = flow_children(nodes, idx);
    let sizes: Vec<(i64, i64)> = children
        .iter()
        .map(|&c| measure(ctx, nodes, c, inner_w, 0))
        .collect();
    let mut cy = y + padding;
    let mut i = 0;
    while i < children.len() {
        let mut end = i;
        let mut line_w = 0;
        let mut line_h = 0;
        while end < children.len() {
            let need = if end > i {
                gap + sizes[end].0
            } else {
                sizes[end].0
            };
            if end > i && line_w + need > inner_w {
                break;
            }
            line_w += need;
            line_h = line_h.max(sizes[end].1);
            end += 1;
        }
        let count = end - i;
        let leftover = (inner_w - line_w).max(0);
        let mut cx = x + padding + justify_start(justify, leftover, count);
        for j in i..end {
            let child_x = if ctx.rtl {
                x + w - padding - (cx - x - padding) - sizes[j].0
            } else {
                cx
            };
            let (mut child_y, mut child_h) = (cy, sizes[j].1);
            if align == 3 {
                child_h = line_h;
            } else if align == 1 {
                child_y = cy + (line_h - child_h) / 2;
            } else if align == 2 {
                child_y = cy + line_h - child_h;
            }
            arrange(
                ctx,
                nodes,
                children[j],
                child_x,
                child_y,
                sizes[j].0,
                child_h,
                clip,
                depth + 1,
            );
            cx += sizes[j].0 + gap + justify_gap_after(justify, leftover, count, j - i);
        }
        cy += line_h;
        i = end;
        if i < children.len() {
            cy += gap;
        }
    }
    nodes[idx].content_h = if children.is_empty() {
        padding * 2
    } else {
        cy + padding - y
    };
}

fn intersect(a: (i64, i64, i64, i64), b: (i64, i64, i64, i64)) -> (i64, i64, i64, i64) {
    let x = a.0.max(b.0);
    let y = a.1.max(b.1);
    let r = (a.0 + a.2).min(b.0 + b.2);
    let bot = (a.1 + a.3).min(b.1 + b.3);
    (x, y, (r - x).max(0), (bot - y).max(0))
}

// ---------- emit ----------

fn scale(v: i64, from: i64, to: i64) -> i64 {
    if from <= 0 {
        return v;
    }
    (v * to + from / 2) / from
}

fn emit_node(ctx: &Ctx, nodes: &[Node], idx: usize, out: &mut Vec<String>, depth: usize) {
    if depth > 64 {
        return;
    }
    let n = &nodes[idx];
    if !n.visible {
        return;
    }
    let (x, y, w, h) = n.rect;
    let intersects = w > 0
        && h > 0
        && x + w > n.clip.0
        && y + h > n.clip.1
        && x < n.clip.0 + n.clip.2
        && y < n.clip.1 + n.clip.3;
    let emit = idx != 0
        && intersects
        && !matches!(n.preview, "container" | "spacer")
        && !(n.kind == "validation" && n.text.is_empty());
    if emit {
        let (ex, ey, ew, eh) = if n.canvas_rect {
            (x, y, w, h)
        } else {
            (
                scale(x, ctx.app_w, 360),
                scale(y, ctx.app_h, 640),
                scale(w, ctx.app_w, 360).max(1),
                scale(h, ctx.app_h, 640).max(1),
            )
        };
        let clipped = x < n.clip.0
            || y < n.clip.1
            || x + w > n.clip.0 + n.clip.2
            || y + h > n.clip.1 + n.clip.3;
        let clip_top = if n.canvas_rect {
            0
        } else {
            scale((n.clip.1 - y).max(0), ctx.app_h, 640)
        };
        let clip_bottom = if n.canvas_rect {
            0
        } else {
            scale((y + h - (n.clip.1 + n.clip.3)).max(0), ctx.app_h, 640)
        };
        let value = if n.kind == "scroll" || n.kind == "lazy" {
            Some((n.content_h - h).max(0))
        } else if n.kind == "tab" {
            Some(if n.selected { 1 } else { 0 })
        } else {
            n.value
        };
        out.push(format!(
            "{{\"kind\":{},\"x\":{},\"y\":{},\"w\":{},\"h\":{},\"text\":{},\"label\":{},\"line\":{},\"screen\":\"\",\"value\":{},\"bg\":{},\"fg\":{},\"clipped\":{},\"clip_top\":{},\"clip_bottom\":{},\"dynamic\":{},\"content_h\":{},\"enabled\":{}}}",
            json::quoted(n.preview),
            ex, ey, ew, eh,
            json::quoted(&n.text),
            json::quoted(&n.label),
            n.line,
            value.map(|v| v.to_string()).unwrap_or_else(|| "null".into()),
            if n.bg.is_empty() { "null".into() } else { json::quoted(&n.bg) },
            if n.fg.is_empty() { "null".into() } else { json::quoted(&n.fg) },
            clipped,
            clip_top,
            clip_bottom,
            n.dynamic,
            if matches!(n.kind, "scroll" | "lazy") {
                scale(n.content_h, ctx.app_h, 640).to_string()
            } else {
                "null".into()
            },
            n.enabled,
        ));
    }
    if intersects || idx == 0 || n.is_container() {
        for &c in &n.children {
            emit_node(ctx, nodes, c, out, depth + 1);
        }
    }
}

/// Build the mui preview widgets + theme JSON for a source.
/// Returns (widgets, theme_json).
pub fn mui_preview(source: &str, computed: &[(String, String)]) -> (Vec<String>, String) {
    let mut b = parse_tree(source, computed);
    let ctx = &b.ctx;
    // Bare mui_tab children of the root (no mui_tab_bar):
    // grouped into an implicit bottom tab bar on the canvas,
    // the closure71-c behaviour real tab-bar apps do not use
    // (their tab_bar flows in column order, engine-true).
    let bare_tabs: Vec<usize> = b.nodes[0]
        .children
        .iter()
        .copied()
        .filter(|&c| b.nodes[c].kind == "tab" && b.nodes[c].visible)
        .collect();
    if !bare_tabs.is_empty() {
        b.nodes[0].children.retain(|c| !bare_tabs.contains(c));
        let tab_w = 360 / bare_tabs.len() as i64;
        for (i, &tab) in bare_tabs.iter().enumerate() {
            let node = &mut b.nodes[tab];
            node.canvas_rect = true;
            node.rect = (
                if ctx.rtl {
                    360 - tab_w * (i as i64 + 1)
                } else {
                    tab_w * i as i64
                },
                576, // 640 canvas - 64 tabbar token
                tab_w,
                64,
            );
            node.clip = (0, 0, 360, 640);
        }
    }
    // Overlays arrange at screen level only when open
    // (engine effectively-visible rule); closed dialogs and
    // drawers do not cover the design.
    let overlays: Vec<usize> = (1..b.nodes.len())
        .filter(|&i| {
            b.nodes[i].is_overlay()
                && b.nodes[i].visible
                && b.nodes[i].open
                && !(b.nodes[i].kind == "toast" && b.nodes[i].text.is_empty())
        })
        .collect();
    let screen_clip = (0, 0, ctx.app_w, ctx.app_h);
    let safe_rect = (
        ctx.safe[0],
        ctx.safe[1],
        (ctx.app_w - ctx.safe[0] - ctx.safe[2]).max(0),
        (ctx.app_h - ctx.safe[1] - ctx.safe[3]).max(0),
    );
    let mut nodes = std::mem::take(&mut b.nodes);
    arrange(
        ctx,
        &mut nodes,
        0,
        safe_rect.0,
        safe_rect.1,
        safe_rect.2,
        safe_rect.3,
        screen_clip,
        0,
    );
    for idx in overlays {
        let m = measure(ctx, &nodes, idx, ctx.app_w, ctx.app_h);
        let (ox, oy, ow, oh) = match nodes[idx].kind {
            "drawer" => (if ctx.rtl { ctx.app_w - m.0 } else { 0 }, 0, m.0, ctx.app_h),
            "dialog" => ((ctx.app_w - m.0) / 2, (ctx.app_h - m.1) / 2, m.0, m.1),
            "bottom_sheet" | "sheet" => (0, ctx.app_h - m.1, ctx.app_w, m.1),
            "toast" => (
                (ctx.app_w - m.0) / 2,
                ctx.app_h - ctx.safe[3] - m.1 - 16,
                m.0,
                m.1,
            ),
            _ => ((ctx.app_w - m.0) / 2, ctx.safe[1] + 8, m.0, m.1),
        };
        // Detach from flow parent for emit order (on top).
        if let Some(p) = nodes[idx].parent {
            nodes[p].children.retain(|&c| c != idx);
        }
        nodes[idx].parent = Some(0);
        nodes[0].children.push(idx);
        arrange(ctx, &mut nodes, idx, ox, oy, ow, oh, screen_clip, 0);
    }
    let mut widgets = Vec::new();
    emit_node(ctx, &nodes, 0, &mut widgets, 0);
    for &tab in &bare_tabs {
        emit_node(ctx, &nodes, tab, &mut widgets, 0);
    }
    // Engine colour schemes, value-for-value from
    // mui_color_scheme_light/dark (std/mobile_ui.yev).
    let scheme = if ctx.dark {
        (
            "#60a5fa", "#172554", "#1e3a8a", "#dbeafe", "#020617", "#e2e8f0", "#18243c", "#e2e8f0",
            "#26344a", "#94a3b8", "#64748b", "#f87171",
        )
    } else {
        (
            "#2563eb", "#ffffff", "#dbeafe", "#1e3a8a", "#f8fafc", "#0f172a", "#ffffff", "#0f172a",
            "#e2e8f0", "#475569", "#73859b", "#dc2626",
        )
    };
    let scroll = nodes
        .iter()
        .find(|n| matches!(n.kind, "scroll" | "lazy") && n.visible);
    let dynamic_count = nodes.iter().filter(|n| n.dynamic).count();
    let theme = format!(
        "{{\"engine\":\"mui\",\"layout\":\"measure-arrange\",\"dark\":{},\"rtl\":{},\"width\":{},\"height\":{},\"primary\":{},\"on_primary\":{},\"primary_container\":{},\"on_primary_container\":{},\"background\":{},\"on_background\":{},\"surface\":{},\"on_surface\":{},\"surface_variant\":{},\"on_surface_variant\":{},\"outline\":{},\"error\":{},\"appbar_h\":56,\"tabbar_h\":64,\"touch_target\":48,\"nodes\":{},\"dynamic_text\":{},\"scroll_content_h\":{},\"scroll_max\":{}}}",
        ctx.dark,
        ctx.rtl,
        ctx.app_w,
        ctx.app_h,
        json::quoted(scheme.0),
        json::quoted(scheme.1),
        json::quoted(scheme.2),
        json::quoted(scheme.3),
        json::quoted(scheme.4),
        json::quoted(scheme.5),
        json::quoted(scheme.6),
        json::quoted(scheme.7),
        json::quoted(scheme.8),
        json::quoted(scheme.9),
        json::quoted(scheme.10),
        json::quoted(scheme.11),
        nodes.len() - 1,
        dynamic_count,
        scroll
            .map(|n| scale(n.content_h, ctx.app_h, 640).to_string())
            .unwrap_or_else(|| "null".into()),
        scroll
            .map(|n| (n.content_h - n.rect.3).max(0).to_string())
            .unwrap_or_else(|| "null".into()),
    );
    (widgets, theme)
}
