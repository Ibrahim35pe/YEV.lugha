//! Studio visual designer: a widget tree (JSON from the
//! browser canvas) compiled to real YEV source over
//! `std/ui.yev`. The generated program builds the same
//! retained-mode `UiApp` the designer shows, renders it to a
//! PPM, and prints the widget count — so what you design is
//! what runs, and the generated code is checked by `yevc`
//! like any other source (docs/closure-compiler.md).

use crate::json::Json;

#[derive(Clone)]
pub struct Widget {
    pub kind: String,
    pub name: String,
    pub text: String,
    pub x: i64,
    pub y: i64,
    pub w: i64,
    pub h: i64,
    pub checked: bool,
    pub value: i64,
    pub children: Vec<Widget>,
}

const KINDS: [&str; 7] = [
    "panel",
    "label",
    "button",
    "checkbox",
    "slider",
    "progress",
    "textfield",
];

fn num(v: Option<&Json>, default: i64) -> i64 {
    match v {
        Some(Json::Num(n)) => *n as i64,
        _ => default,
    }
}

pub fn parse_widget(v: &Json, depth: usize) -> Result<Widget, String> {
    if depth > 16 {
        return Err("designer tree is nested too deep".into());
    }
    let kind = v
        .get("kind")
        .and_then(Json::as_str)
        .ok_or("widget has no \"kind\"")?
        .to_string();
    if !KINDS.contains(&kind.as_str()) {
        return Err(format!("unknown widget kind `{kind}`"));
    }
    let name = v
        .get("name")
        .and_then(Json::as_str)
        .unwrap_or("widget")
        .to_string();
    if name.is_empty()
        || !name
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '_')
        || name.chars().next().is_some_and(|c| c.is_ascii_digit())
    {
        return Err(format!("invalid widget name `{name}`"));
    }
    let children = match v.get("children") {
        Some(Json::Arr(items)) => items
            .iter()
            .map(|c| parse_widget(c, depth + 1))
            .collect::<Result<Vec<_>, _>>()?,
        _ => Vec::new(),
    };
    if !children.is_empty() && kind != "panel" {
        return Err(format!("only a panel can have children (`{name}`)"));
    }
    Ok(Widget {
        kind,
        name,
        text: v
            .get("text")
            .and_then(Json::as_str)
            .unwrap_or("")
            .to_string(),
        x: num(v.get("x"), 0).clamp(0, 100_000),
        y: num(v.get("y"), 0).clamp(0, 100_000),
        w: num(v.get("w"), 120).clamp(1, 100_000),
        h: num(v.get("h"), 32).clamp(1, 100_000),
        checked: matches!(v.get("checked"), Some(Json::Bool(true))),
        value: num(v.get("value"), 0).clamp(0, 100),
        children,
    })
}

fn yev_string(s: &str) -> String {
    let mut out = String::from("\"");
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{{{:x}}}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

fn emit_widget(out: &mut String, w: &Widget, parent: Option<&str>, seen: &mut Vec<String>) {
    // Unique variable per widget even if names repeat.
    let mut var = w.name.clone();
    let mut n = 2;
    while seen.contains(&var) {
        var = format!("{}_{n}", w.name);
        n += 1;
    }
    seen.push(var.clone());
    let text = yev_string(&w.text);
    let call = match w.kind.as_str() {
        "panel" => format!(
            "ui_add_panel(&mut app, {}, {}, {}, {})",
            w.x, w.y, w.w, w.h
        ),
        "label" => format!(
            "ui_add_label(&mut app, {}, {}, {}, {}, &{text})",
            w.x, w.y, w.w, w.h
        ),
        "button" => format!(
            "ui_add_button(&mut app, {}, {}, {}, {}, &{text})",
            w.x, w.y, w.w, w.h
        ),
        "checkbox" => format!(
            "ui_add_checkbox(&mut app, {}, {}, {}, {}, &{text}, {})",
            w.x, w.y, w.w, w.h, w.checked
        ),
        "slider" => format!(
            "ui_add_slider(&mut app, {}, {}, {}, {}, {})",
            w.x, w.y, w.w, w.h, w.value
        ),
        "progress" => format!(
            "ui_add_progress(&mut app, {}, {}, {}, {}, {})",
            w.x, w.y, w.w, w.h, w.value
        ),
        _ => format!(
            "ui_add_textfield(&mut app, {}, {}, {}, {}, &{text}, 0)",
            w.x, w.y, w.w, w.h
        ),
    };
    out.push_str(&format!("    let {var} = {call};\n"));
    if let Some(parent) = parent {
        out.push_str(&format!("    ui_set_parent(&mut app, {var}, {parent});\n"));
    }
    for child in &w.children {
        emit_widget(out, child, Some(&var), seen);
    }
    if w.kind == "panel" && !w.children.is_empty() {
        out.push_str(&format!(
            "    ui_set_layout(&mut app, {var}, UI_LAYOUT_VBOX, 8, 8);\n"
        ));
    }
}

/// Compile a designer tree (`{"width":..,"height":..,
/// "widgets":[...]}`) to a complete YEV program. Save it at
/// a project root so `std/ui.yev` resolves, or adjust the
/// import path.
pub fn generate(design: &Json) -> Result<String, String> {
    let width = num(design.get("width"), 640).clamp(16, 100_000);
    let height = num(design.get("height"), 480).clamp(16, 100_000);
    let widgets = match design.get("widgets") {
        Some(Json::Arr(items)) => items
            .iter()
            .map(|w| parse_widget(w, 0))
            .collect::<Result<Vec<_>, _>>()?,
        _ => return Err("design has no \"widgets\" array".into()),
    };
    if widgets.len() > 1000 {
        return Err("design has too many widgets".into());
    }
    let mut out = String::new();
    out.push_str(
        "// Generated by YEV Studio designer. Save at a project\n\
         // root so the std/ui.yev import resolves.\n\
         import \"std/ui.yev\";\n\n\
         fn build_ui() -> UiApp {\n",
    );
    out.push_str(&format!(
        "    var app = ui_app_new({width}, {height});\n"
    ));
    let mut seen = Vec::new();
    for w in &widgets {
        emit_widget(&mut out, w, None, &mut seen);
    }
    out.push_str(
        "    ui_relayout(&mut app);\n    return app;\n}\n\n\
         fn main() -> Int {\n    var app = build_ui();\n    \
         print(\"widgets: \");\n    println(ui_widget_count(&app));\n    return 0;\n}\n",
    );
    Ok(out)
}

/// Canonical JSON for one widget (save/load round-trip).
pub fn widget_json(w: &Widget) -> String {
    let children = w
        .children
        .iter()
        .map(widget_json)
        .collect::<Vec<_>>()
        .join(",");
    format!(
        "{{\"kind\":{},\"name\":{},\"text\":{},\"x\":{},\"y\":{},\"w\":{},\"h\":{},\"checked\":{},\"value\":{},\"children\":[{}]}}",
        crate::json::quoted(&w.kind),
        crate::json::quoted(&w.name),
        crate::json::quoted(&w.text),
        w.x,
        w.y,
        w.w,
        w.h,
        w.checked,
        w.value,
        children
    )
}

/// Canonical JSON for a whole design.
pub fn design_json(width: i64, height: i64, widgets: &[Widget]) -> String {
    format!(
        "{{\"width\":{},\"height\":{},\"widgets\":[{}]}}",
        width,
        height,
        widgets
            .iter()
            .map(widget_json)
            .collect::<Vec<_>>()
            .join(",")
    )
}

fn parse_design(design: &Json) -> Result<(i64, i64, Vec<Widget>), String> {
    let width = num(design.get("width"), 640).clamp(16, 100_000);
    let height = num(design.get("height"), 480).clamp(16, 100_000);
    let widgets = match design.get("widgets") {
        Some(Json::Arr(items)) => items
            .iter()
            .map(|w| parse_widget(w, 0))
            .collect::<Result<Vec<_>, _>>()?,
        _ => return Err("design has no \"widgets\" array".into()),
    };
    if widgets.len() > 1000 {
        return Err("design has too many widgets".into());
    }
    Ok((width, height, widgets))
}

fn find_widget<'a>(widgets: &'a mut [Widget], name: &str) -> Option<&'a mut Widget> {
    for w in widgets.iter_mut() {
        if w.name == name {
            return Some(w);
        }
        if let Some(found) = find_widget(&mut w.children, name) {
            return Some(found);
        }
    }
    None
}

fn widget_exists(widgets: &[Widget], name: &str) -> bool {
    widgets
        .iter()
        .any(|w| w.name == name || widget_exists(&w.children, name))
}

fn remove_widget(widgets: &mut Vec<Widget>, name: &str) -> Option<Widget> {
    if let Some(at) = widgets.iter().position(|w| w.name == name) {
        return Some(widgets.remove(at));
    }
    for w in widgets.iter_mut() {
        if let Some(found) = remove_widget(&mut w.children, name) {
            return Some(found);
        }
    }
    None
}

fn subtree_names(w: &Widget, out: &mut Vec<String>) {
    out.push(w.name.clone());
    for child in &w.children {
        subtree_names(child, out);
    }
}

fn tree_depth(widgets: &[Widget]) -> usize {
    widgets
        .iter()
        .map(|w| 1 + tree_depth(&w.children))
        .max()
        .unwrap_or(0)
}

/// One flattened live-preview row: absolute coordinates
/// accumulated through panel parents.
pub struct PreviewRow {
    pub name: String,
    pub kind: String,
    pub text: String,
    pub parent: String,
    pub depth: usize,
    pub x: i64,
    pub y: i64,
    pub w: i64,
    pub h: i64,
    pub checked: bool,
    pub value: i64,
}

fn preview_rows(
    widgets: &[Widget],
    parent: &str,
    depth: usize,
    origin_x: i64,
    origin_y: i64,
    out: &mut Vec<PreviewRow>,
) {
    for w in widgets {
        out.push(PreviewRow {
            name: w.name.clone(),
            kind: w.kind.clone(),
            text: w.text.clone(),
            parent: parent.to_string(),
            depth,
            x: origin_x + w.x,
            y: origin_y + w.y,
            w: w.w,
            h: w.h,
            checked: w.checked,
            value: w.value,
        });
        preview_rows(
            &w.children,
            &w.name,
            depth + 1,
            origin_x + w.x,
            origin_y + w.y,
            out,
        );
    }
}

/// Designer session decision layer: the nested widget tree
/// plus undo/redo history. Every mutating operation is
/// validated (panel-only children, unique names, depth,
/// no reparenting into a descendant) and either applies
/// whole or leaves the session untouched; the browser
/// canvas, save/load, and live preview all read the same
/// canonical state from here.
pub struct Session {
    pub width: i64,
    pub height: i64,
    pub widgets: Vec<Widget>,
    undo: Vec<(i64, i64, Vec<Widget>)>,
    redo: Vec<(i64, i64, Vec<Widget>)>,
}

impl Session {
    pub fn new() -> Session {
        Session {
            width: 640,
            height: 480,
            widgets: Vec::new(),
            undo: Vec::new(),
            redo: Vec::new(),
        }
    }

    pub fn from_design(design: &Json) -> Result<Session, String> {
        let (width, height, widgets) = parse_design(design)?;
        Ok(Session {
            width,
            height,
            widgets,
            undo: Vec::new(),
            redo: Vec::new(),
        })
    }

    /// Restore a saved session (design + history) exactly
    /// as `session_json` wrote it.
    pub fn from_session_json(v: &Json) -> Result<Session, String> {
        let design = v.get("design").ok_or("session has no \"design\"")?;
        let mut session = Session::from_design(design)?;
        let history = |key: &str| -> Result<Vec<(i64, i64, Vec<Widget>)>, String> {
            match v.get(key) {
                Some(Json::Arr(items)) => items.iter().map(parse_design).collect(),
                _ => Ok(Vec::new()),
            }
        };
        session.undo = history("undo")?;
        session.redo = history("redo")?;
        if session.undo.len() > 200 || session.redo.len() > 200 {
            return Err("session history is too large".into());
        }
        Ok(session)
    }

    pub fn session_json(&self) -> String {
        let history = |stack: &[(i64, i64, Vec<Widget>)]| {
            stack
                .iter()
                .map(|(w, h, widgets)| design_json(*w, *h, widgets))
                .collect::<Vec<_>>()
                .join(",")
        };
        format!(
            "{{\"design\":{},\"undo\":[{}],\"redo\":[{}]}}",
            design_json(self.width, self.height, &self.widgets),
            history(&self.undo),
            history(&self.redo)
        )
    }

    pub fn can_undo(&self) -> bool {
        !self.undo.is_empty()
    }

    pub fn can_redo(&self) -> bool {
        !self.redo.is_empty()
    }

    fn snapshot(&self) -> (i64, i64, Vec<Widget>) {
        (self.width, self.height, self.widgets.clone())
    }

    fn commit(&mut self, before: (i64, i64, Vec<Widget>)) {
        self.undo.push(before);
        if self.undo.len() > 200 {
            self.undo.remove(0);
        }
        self.redo.clear();
    }

    pub fn undo(&mut self) -> Result<(), String> {
        let Some((width, height, widgets)) = self.undo.pop() else {
            return Err("nothing to undo".into());
        };
        let current = self.snapshot();
        self.redo.push(current);
        self.width = width;
        self.height = height;
        self.widgets = widgets;
        Ok(())
    }

    pub fn redo(&mut self) -> Result<(), String> {
        let Some((width, height, widgets)) = self.redo.pop() else {
            return Err("nothing to redo".into());
        };
        let current = self.snapshot();
        self.undo.push(current);
        self.width = width;
        self.height = height;
        self.widgets = widgets;
        Ok(())
    }

    /// Apply one operation object:
    /// `{"op":"add","parent":name|null,"widget":{...}}`,
    /// `{"op":"delete","name":...}`,
    /// `{"op":"set","name":...,"props":{...}}`,
    /// `{"op":"move","name":...,"index":n}` (within parent),
    /// `{"op":"reparent","name":...,"parent":name|null,"index":n}`,
    /// `{"op":"resize","width":..,"height":..}`,
    /// `{"op":"load","design":{...}}`, `{"op":"clear"}`,
    /// `{"op":"undo"}`, `{"op":"redo"}`.
    pub fn apply(&mut self, op: &Json) -> Result<(), String> {
        let kind = op
            .get("op")
            .and_then(Json::as_str)
            .ok_or("operation has no \"op\"")?;
        match kind {
            "undo" => return self.undo(),
            "redo" => return self.redo(),
            _ => {}
        }
        let before = self.snapshot();
        let result = self.apply_mutating(kind, op);
        match result {
            Ok(()) => {
                self.commit(before);
                Ok(())
            }
            Err(e) => {
                // Roll back whole: a refused operation
                // never leaves a half-edited tree.
                let (width, height, widgets) = before;
                self.width = width;
                self.height = height;
                self.widgets = widgets;
                Err(e)
            }
        }
    }

    fn apply_mutating(&mut self, kind: &str, op: &Json) -> Result<(), String> {
        match kind {
            "add" => {
                let widget_json = op.get("widget").ok_or("add has no \"widget\"")?;
                let widget = parse_widget(widget_json, 0)?;
                let mut names = Vec::new();
                subtree_names(&widget, &mut names);
                for name in &names {
                    if widget_exists(&self.widgets, name) {
                        return Err(format!("widget name `{name}` already exists"));
                    }
                }
                match op.get("parent").and_then(Json::as_str) {
                    None => self.widgets.push(widget),
                    Some(parent) => {
                        let target = find_widget(&mut self.widgets, parent)
                            .ok_or_else(|| format!("no widget named `{parent}`"))?;
                        if target.kind != "panel" {
                            return Err(format!("only a panel can have children (`{parent}`)"));
                        }
                        target.children.push(widget);
                    }
                }
                if tree_depth(&self.widgets) > 16 {
                    return Err("designer tree is nested too deep".into());
                }
                Ok(())
            }
            "delete" => {
                let name = op
                    .get("name")
                    .and_then(Json::as_str)
                    .ok_or("delete has no \"name\"")?;
                remove_widget(&mut self.widgets, name)
                    .map(|_| ())
                    .ok_or_else(|| format!("no widget named `{name}`"))
            }
            "set" => {
                let name = op
                    .get("name")
                    .and_then(Json::as_str)
                    .ok_or("set has no \"name\"")?
                    .to_string();
                let props = op.get("props").ok_or("set has no \"props\"")?;
                if let Some(new_name) = props.get("name").and_then(Json::as_str) {
                    if new_name != name && widget_exists(&self.widgets, new_name) {
                        return Err(format!("widget name `{new_name}` already exists"));
                    }
                    // Validate through the widget parser.
                    let probe = crate::json::parse(&format!(
                        "{{\"kind\":\"label\",\"name\":{}}}",
                        crate::json::quoted(new_name)
                    ))
                    .map_err(|e| e)?;
                    parse_widget(&probe, 0)?;
                }
                let w = find_widget(&mut self.widgets, &name)
                    .ok_or_else(|| format!("no widget named `{name}`"))?;
                if let Some(v) = props.get("name").and_then(Json::as_str) {
                    w.name = v.to_string();
                }
                if let Some(v) = props.get("text").and_then(Json::as_str) {
                    w.text = v.to_string();
                }
                if props.get("x").is_some() {
                    w.x = num(props.get("x"), w.x).clamp(0, 100_000);
                }
                if props.get("y").is_some() {
                    w.y = num(props.get("y"), w.y).clamp(0, 100_000);
                }
                if props.get("w").is_some() {
                    w.w = num(props.get("w"), w.w).clamp(1, 100_000);
                }
                if props.get("h").is_some() {
                    w.h = num(props.get("h"), w.h).clamp(1, 100_000);
                }
                if let Some(Json::Bool(v)) = props.get("checked") {
                    w.checked = *v;
                }
                if props.get("value").is_some() {
                    w.value = num(props.get("value"), w.value).clamp(0, 100);
                }
                Ok(())
            }
            "move" => {
                let name = op
                    .get("name")
                    .and_then(Json::as_str)
                    .ok_or("move has no \"name\"")?
                    .to_string();
                let index = num(op.get("index"), 0).max(0) as usize;
                fn move_in(widgets: &mut Vec<Widget>, name: &str, index: usize) -> bool {
                    if let Some(at) = widgets.iter().position(|w| w.name == name) {
                        let widget = widgets.remove(at);
                        let at = index.min(widgets.len());
                        widgets.insert(at, widget);
                        return true;
                    }
                    widgets
                        .iter_mut()
                        .any(|w| move_in(&mut w.children, name, index))
                }
                if move_in(&mut self.widgets, &name, index) {
                    Ok(())
                } else {
                    Err(format!("no widget named `{name}`"))
                }
            }
            "reparent" => {
                let name = op
                    .get("name")
                    .and_then(Json::as_str)
                    .ok_or("reparent has no \"name\"")?
                    .to_string();
                let parent = op
                    .get("parent")
                    .and_then(Json::as_str)
                    .map(|s| s.to_string());
                let index = num(op.get("index"), i64::MAX / 2).max(0) as usize;
                if let Some(parent) = &parent {
                    if parent == &name {
                        return Err("a widget cannot be its own parent".into());
                    }
                    // Refuse cycles: the new parent must not
                    // sit inside the moved subtree.
                    let mut probe = self.widgets.clone();
                    if let Some(moved) = remove_widget(&mut probe, &name) {
                        let mut names = Vec::new();
                        subtree_names(&moved, &mut names);
                        if names.iter().any(|n| n == parent) {
                            return Err(format!(
                                "cannot move `{name}` inside its own descendant `{parent}`"
                            ));
                        }
                    } else {
                        return Err(format!("no widget named `{name}`"));
                    }
                    if !widget_exists(&self.widgets, parent) {
                        return Err(format!("no widget named `{parent}`"));
                    }
                }
                let moved = remove_widget(&mut self.widgets, &name)
                    .ok_or_else(|| format!("no widget named `{name}`"))?;
                match parent {
                    None => {
                        let at = index.min(self.widgets.len());
                        self.widgets.insert(at, moved);
                    }
                    Some(parent) => {
                        let target = find_widget(&mut self.widgets, &parent)
                            .ok_or_else(|| format!("no widget named `{parent}`"))?;
                        if target.kind != "panel" {
                            return Err(format!("only a panel can have children (`{parent}`)"));
                        }
                        let at = index.min(target.children.len());
                        target.children.insert(at, moved);
                    }
                }
                if tree_depth(&self.widgets) > 16 {
                    return Err("designer tree is nested too deep".into());
                }
                Ok(())
            }
            "resize" => {
                self.width = num(op.get("width"), self.width).clamp(16, 100_000);
                self.height = num(op.get("height"), self.height).clamp(16, 100_000);
                Ok(())
            }
            "load" => {
                let design = op.get("design").ok_or("load has no \"design\"")?;
                let (width, height, widgets) = parse_design(design)?;
                self.width = width;
                self.height = height;
                self.widgets = widgets;
                Ok(())
            }
            "clear" => {
                self.widgets.clear();
                Ok(())
            }
            other => Err(format!("unknown designer operation `{other}`")),
        }
    }

    pub fn preview(&self) -> Vec<PreviewRow> {
        let mut rows = Vec::new();
        preview_rows(&self.widgets, "", 0, 0, 0, &mut rows);
        rows
    }

    pub fn preview_json(&self) -> String {
        let rows = self
            .preview()
            .iter()
            .map(|r| {
                format!(
                    "{{\"name\":{},\"kind\":{},\"text\":{},\"parent\":{},\"depth\":{},\"x\":{},\"y\":{},\"w\":{},\"h\":{},\"checked\":{},\"value\":{}}}",
                    crate::json::quoted(&r.name),
                    crate::json::quoted(&r.kind),
                    crate::json::quoted(&r.text),
                    crate::json::quoted(&r.parent),
                    r.depth,
                    r.x,
                    r.y,
                    r.w,
                    r.h,
                    r.checked,
                    r.value
                )
            })
            .collect::<Vec<_>>()
            .join(",");
        format!(
            "{{\"width\":{},\"height\":{},\"count\":{},\"widgets\":[{}]}}",
            self.width,
            self.height,
            self.preview().len(),
            rows
        )
    }

    pub fn source(&self) -> Result<String, String> {
        let design = crate::json::parse(&design_json(self.width, self.height, &self.widgets))
            .map_err(|e| e)?;
        generate(&design)
    }
}

impl Default for Session {
    fn default() -> Session {
        Session::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::json;

    #[test]
    fn generates_compilable_shape() {
        let design = json::parse(
            r#"{"width":640,"height":480,"widgets":[
              {"kind":"panel","name":"root","x":0,"y":0,"w":640,"h":480,"children":[
                {"kind":"label","name":"title","text":"متجر فازي","x":8,"y":8,"w":200,"h":32},
                {"kind":"button","name":"buy","text":"اشترِ \"الآن\"","x":8,"y":48,"w":160,"h":40},
                {"kind":"checkbox","name":"agree","text":"أوافق","checked":true},
                {"kind":"slider","name":"vol","value":70}
              ]}]}"#,
        )
        .unwrap();
        let code = generate(&design).unwrap();
        assert!(code.contains("ui_add_panel"));
        assert!(code.contains("ui_add_label"));
        assert!(code.contains("ui_set_parent(&mut app, title, root)"));
        assert!(code.contains("UI_LAYOUT_VBOX"));
        assert!(code.contains("\\\"الآن\\\""), "{code}");
        assert!(code.contains("fn main() -> Int"));
    }

    #[test]
    fn rejects_bad_designs() {
        for bad in [
            r#"{"widgets":[{"kind":"window","name":"x"}]}"#,
            r#"{"widgets":[{"kind":"label","name":"1bad"}]}"#,
            r#"{"widgets":[{"kind":"label","name":"x","children":[{"kind":"label","name":"y"}]}]}"#,
            r#"{}"#,
        ] {
            assert!(generate(&json::parse(bad).unwrap()).is_err(), "{bad}");
        }
    }

    #[test]
    fn session_nested_undo_redo_save_load_preview() {
        let op = |text: &str| json::parse(text).unwrap();
        let mut session = Session::new();
        session
            .apply(&op(
                r#"{"op":"add","widget":{"kind":"panel","name":"root","x":10,"y":20,"w":300,"h":200}}"#,
            ))
            .unwrap();
        session
            .apply(&op(
                r#"{"op":"add","parent":"root","widget":{"kind":"panel","name":"inner","x":5,"y":6,"w":200,"h":100}}"#,
            ))
            .unwrap();
        session
            .apply(&op(
                r#"{"op":"add","parent":"inner","widget":{"kind":"button","name":"buy","text":"Buy","x":7,"y":8,"w":90,"h":30}}"#,
            ))
            .unwrap();
        // Live preview accumulates absolute coordinates.
        let rows = session.preview();
        assert_eq!(rows.len(), 3);
        let buy = rows.iter().find(|r| r.name == "buy").unwrap();
        assert_eq!((buy.x, buy.y, buy.depth, buy.parent.as_str()), (22, 34, 2, "inner"));
        // Refused operations leave the tree untouched.
        assert!(session
            .apply(&op(
                r#"{"op":"add","parent":"buy","widget":{"kind":"label","name":"nope"}}"#
            ))
            .is_err());
        assert!(session
            .apply(&op(r#"{"op":"reparent","name":"root","parent":"inner"}"#))
            .is_err());
        assert_eq!(session.preview().len(), 3);
        // Set + move + reparent.
        session
            .apply(&op(
                r#"{"op":"set","name":"buy","props":{"text":"اشترِ","x":9}}"#,
            ))
            .unwrap();
        session
            .apply(&op(r#"{"op":"reparent","name":"buy","parent":"root","index":0}"#))
            .unwrap();
        let buy = session.preview().into_iter().find(|r| r.name == "buy").unwrap();
        assert_eq!((buy.x, buy.parent.as_str()), (19, "root"));
        // Undo twice (reparent, set), redo once (set).
        session.apply(&op(r#"{"op":"undo"}"#)).unwrap();
        session.apply(&op(r#"{"op":"undo"}"#)).unwrap();
        let buy = session.preview().into_iter().find(|r| r.name == "buy").unwrap();
        assert_eq!((buy.x, buy.text.as_str()), (22, "Buy"));
        assert!(session.can_redo());
        session.apply(&op(r#"{"op":"redo"}"#)).unwrap();
        let buy = session.preview().into_iter().find(|r| r.name == "buy").unwrap();
        assert_eq!(buy.text, "اشترِ");
        // Save/load round-trips design and history.
        let saved = session.session_json();
        let restored = Session::from_session_json(&json::parse(&saved).unwrap()).unwrap();
        assert_eq!(restored.session_json(), saved);
        assert!(restored.can_undo() && restored.can_redo());
        // Generated source keeps the nesting.
        let code = session.source().unwrap();
        assert!(code.contains("ui_set_parent(&mut app, buy, inner)"), "{code}");
        // Load replaces the design as one undoable step.
        session
            .apply(&op(
                r#"{"op":"load","design":{"width":320,"height":240,"widgets":[{"kind":"label","name":"only","text":"hi"}]}}"#,
            ))
            .unwrap();
        assert_eq!(session.preview().len(), 1);
        session.apply(&op(r#"{"op":"undo"}"#)).unwrap();
        assert_eq!(session.preview().len(), 3);
    }
}
