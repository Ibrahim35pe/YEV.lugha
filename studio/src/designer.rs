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
        || !name.chars().all(|c| c.is_ascii_alphanumeric() || c == '_')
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
        "panel" => format!("ui_add_panel(&mut app, {}, {}, {}, {})", w.x, w.y, w.w, w.h),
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
    out.push_str(&format!("    var app = ui_app_new({width}, {height});\n"));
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

/// Parent name of `name` ("" at the root), None when absent.
fn parent_of(widgets: &[Widget], name: &str, parent: &str) -> Option<String> {
    for w in widgets {
        if w.name == name {
            return Some(parent.to_string());
        }
        if let Some(found) = parent_of(&w.children, name, &w.name) {
            return Some(found);
        }
    }
    None
}

/// The sibling list containing `name`, mutably.
fn siblings_mut<'a>(widgets: &'a mut Vec<Widget>, name: &str) -> Option<&'a mut Vec<Widget>> {
    if widgets.iter().any(|w| w.name == name) {
        return Some(widgets);
    }
    for w in widgets.iter_mut() {
        if let Some(found) = siblings_mut(&mut w.children, name) {
            return Some(found);
        }
    }
    None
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
            // Closure17 stage 11: duplicate the selected
            // subtree beside the original (same parent,
            // offset by 16,16), every copied widget under
            // a fresh unique name (`name_copy`, then
            // `name_copy2`, ...). Undo/redo cover it like
            // every mutating op.
            "duplicate" => {
                let name = op
                    .get("name")
                    .and_then(Json::as_str)
                    .ok_or("duplicate has no \"name\"")?
                    .to_string();
                let mut taken: Vec<String> = Vec::new();
                fn collect(widgets: &[Widget], out: &mut Vec<String>) {
                    for w in widgets {
                        out.push(w.name.clone());
                        collect(&w.children, out);
                    }
                }
                collect(&self.widgets, &mut taken);
                fn fresh(base: &str, taken: &mut Vec<String>) -> String {
                    let mut candidate = format!("{base}_copy");
                    let mut n = 2;
                    while taken.contains(&candidate) {
                        candidate = format!("{base}_copy{n}");
                        n += 1;
                    }
                    taken.push(candidate.clone());
                    candidate
                }
                fn rename(widget: &mut Widget, taken: &mut Vec<String>) {
                    widget.name = fresh(&widget.name.clone(), taken);
                    for child in widget.children.iter_mut() {
                        rename(child, taken);
                    }
                }
                let siblings = siblings_mut(&mut self.widgets, &name)
                    .ok_or_else(|| format!("no widget named `{name}`"))?;
                let at = siblings
                    .iter()
                    .position(|w| w.name == name)
                    .expect("siblings contain the widget");
                let mut copy = siblings[at].clone();
                copy.x = (copy.x + 16).clamp(0, 100_000);
                copy.y = (copy.y + 16).clamp(0, 100_000);
                rename(&mut copy, &mut taken);
                siblings.insert(at + 1, copy);
                Ok(())
            }
            // Closure17: align same-parent widgets to the
            // group's edge/centre (left/right/top/bottom/
            // center_x/center_y). Mixed parents are
            // refused: coordinates are parent-relative,
            // so aligning across parents would lie.
            "align" => {
                let names: Vec<String> = match op.get("names") {
                    Some(Json::Arr(items)) => items
                        .iter()
                        .filter_map(|v| v.as_str().map(|s| s.to_string()))
                        .collect(),
                    _ => return Err("align has no \"names\" array".into()),
                };
                let edge = op
                    .get("edge")
                    .and_then(Json::as_str)
                    .ok_or("align has no \"edge\"")?;
                if names.len() < 2 {
                    return Err("align needs at least two widgets".into());
                }
                let mut parent: Option<String> = None;
                for name in &names {
                    let found = parent_of(&self.widgets, name, "")
                        .ok_or_else(|| format!("no widget named `{name}`"))?;
                    match &parent {
                        None => parent = Some(found),
                        Some(p) if *p != found => {
                            return Err("align needs widgets with the same parent".into());
                        }
                        _ => {}
                    }
                }
                let mut rects: Vec<(i64, i64, i64, i64)> = Vec::new();
                for name in &names {
                    let w = find_widget(&mut self.widgets, name).expect("checked above");
                    rects.push((w.x, w.y, w.w, w.h));
                }
                let min_x = rects.iter().map(|r| r.0).min().unwrap();
                let max_x = rects.iter().map(|r| r.0 + r.2).max().unwrap();
                let min_y = rects.iter().map(|r| r.1).min().unwrap();
                let max_y = rects.iter().map(|r| r.1 + r.3).max().unwrap();
                for (name, rect) in names.iter().zip(rects.iter()) {
                    let w = find_widget(&mut self.widgets, name).expect("checked above");
                    match edge {
                        "left" => w.x = min_x,
                        "right" => w.x = (max_x - rect.2).clamp(0, 100_000),
                        "center_x" => w.x = ((min_x + max_x) / 2 - rect.2 / 2).clamp(0, 100_000),
                        "top" => w.y = min_y,
                        "bottom" => w.y = (max_y - rect.3).clamp(0, 100_000),
                        "center_y" => w.y = ((min_y + max_y) / 2 - rect.3 / 2).clamp(0, 100_000),
                        other => {
                            return Err(format!("unknown align edge `{other}`"));
                        }
                    }
                }
                Ok(())
            }
            // Closure17: distribute same-parent widgets
            // (at least three) with equal gaps along an
            // axis, first and last staying put.
            "distribute" => {
                let names: Vec<String> = match op.get("names") {
                    Some(Json::Arr(items)) => items
                        .iter()
                        .filter_map(|v| v.as_str().map(|s| s.to_string()))
                        .collect(),
                    _ => return Err("distribute has no \"names\" array".into()),
                };
                let axis = op
                    .get("axis")
                    .and_then(Json::as_str)
                    .ok_or("distribute has no \"axis\"")?;
                if axis != "x" && axis != "y" {
                    return Err(format!("unknown distribute axis `{axis}`"));
                }
                if names.len() < 3 {
                    return Err("distribute needs at least three widgets".into());
                }
                let mut parent: Option<String> = None;
                let mut items: Vec<(String, i64, i64)> = Vec::new();
                for name in &names {
                    let found = parent_of(&self.widgets, name, "")
                        .ok_or_else(|| format!("no widget named `{name}`"))?;
                    match &parent {
                        None => parent = Some(found),
                        Some(p) if *p != found => {
                            return Err("distribute needs widgets with the same parent".into());
                        }
                        _ => {}
                    }
                    let w = find_widget(&mut self.widgets, name).expect("checked above");
                    items.push((
                        name.clone(),
                        if axis == "x" { w.x } else { w.y },
                        if axis == "x" { w.w } else { w.h },
                    ));
                }
                items.sort_by_key(|(_, start, _)| *start);
                let first = items.first().unwrap().1;
                let last_end = items.last().unwrap().1 + items.last().unwrap().2;
                let total_size: i64 = items.iter().map(|(_, _, size)| size).sum();
                let gaps = items.len() as i64 - 1;
                let gap = (last_end - first - total_size) / gaps;
                let mut cursor = first;
                for (name, _, size) in &items {
                    let w = find_widget(&mut self.widgets, name).expect("checked above");
                    if axis == "x" {
                        w.x = cursor.clamp(0, 100_000);
                    } else {
                        w.y = cursor.clamp(0, 100_000);
                    }
                    cursor += size + gap;
                }
                Ok(())
            }
            // Closure19: match same-parent widgets to
            // the first named widget's size (width,
            // height or both), positions untouched.
            // Mixed parents are refused, as
            // align/distribute/group do.
            "match_size" => {
                let names: Vec<String> = match op.get("names") {
                    Some(Json::Arr(items)) => items
                        .iter()
                        .filter_map(|v| v.as_str().map(|s| s.to_string()))
                        .collect(),
                    _ => return Err("match_size has no \"names\" array".into()),
                };
                let dimension = op
                    .get("dimension")
                    .and_then(Json::as_str)
                    .ok_or("match_size has no \"dimension\"")?;
                if dimension != "width" && dimension != "height" && dimension != "both" {
                    return Err(format!("unknown match_size dimension `{dimension}`"));
                }
                if names.len() < 2 {
                    return Err("match_size needs at least two widgets".into());
                }
                let mut parent: Option<String> = None;
                for name in &names {
                    let found = parent_of(&self.widgets, name, "")
                        .ok_or_else(|| format!("no widget named `{name}`"))?;
                    match &parent {
                        None => parent = Some(found),
                        Some(p) if *p != found => {
                            return Err("match_size needs widgets with the same parent".into());
                        }
                        _ => {}
                    }
                }
                let reference = find_widget(&mut self.widgets, &names[0]).expect("checked above");
                let (ref_w, ref_h) = (reference.w, reference.h);
                for name in &names[1..] {
                    let w = find_widget(&mut self.widgets, name).expect("checked above");
                    if dimension != "height" {
                        w.w = ref_w;
                    }
                    if dimension != "width" {
                        w.h = ref_h;
                    }
                }
                Ok(())
            }
            // Closure18: group same-parent widgets into a
            // new panel at their bounding box, children
            // rebased to the panel frame, sibling order
            // and the first widget's slot preserved.
            // Mixed parents are refused (coordinates are
            // parent-relative), as align/distribute do.
            "group" => {
                let names: Vec<String> = match op.get("names") {
                    Some(Json::Arr(items)) => items
                        .iter()
                        .filter_map(|v| v.as_str().map(|s| s.to_string()))
                        .collect(),
                    _ => return Err("group has no \"names\" array".into()),
                };
                if names.len() < 2 {
                    return Err("group needs at least two widgets".into());
                }
                let mut parent: Option<String> = None;
                for name in &names {
                    let found = parent_of(&self.widgets, name, "")
                        .ok_or_else(|| format!("no widget named `{name}`"))?;
                    match &parent {
                        None => parent = Some(found),
                        Some(p) if *p != found => {
                            return Err("group needs widgets with the same parent".into());
                        }
                        _ => {}
                    }
                }
                let group_name = match op.get("name").and_then(Json::as_str) {
                    Some(name) => {
                        if widget_exists(&self.widgets, name) {
                            return Err(format!("widget name `{name}` already exists"));
                        }
                        name.to_string()
                    }
                    None => {
                        let mut candidate = "group".to_string();
                        let mut n = 2;
                        while widget_exists(&self.widgets, &candidate) {
                            candidate = format!("group{n}");
                            n += 1;
                        }
                        candidate
                    }
                };
                let siblings = siblings_mut(&mut self.widgets, &names[0]).expect("checked above");
                let first_at = siblings
                    .iter()
                    .position(|w| names.contains(&w.name))
                    .expect("checked above");
                let mut children: Vec<Widget> = Vec::new();
                let mut rest: Vec<Widget> = Vec::new();
                for w in siblings.drain(..) {
                    if names.contains(&w.name) {
                        children.push(w);
                    } else {
                        rest.push(w);
                    }
                }
                let min_x = children.iter().map(|w| w.x).min().unwrap();
                let min_y = children.iter().map(|w| w.y).min().unwrap();
                let max_x = children.iter().map(|w| w.x + w.w).max().unwrap();
                let max_y = children.iter().map(|w| w.y + w.h).max().unwrap();
                for child in children.iter_mut() {
                    child.x -= min_x;
                    child.y -= min_y;
                }
                let panel = Widget {
                    kind: "panel".to_string(),
                    name: group_name,
                    text: String::new(),
                    x: min_x,
                    y: min_y,
                    w: (max_x - min_x).clamp(1, 100_000),
                    h: (max_y - min_y).clamp(1, 100_000),
                    checked: false,
                    value: 0,
                    children,
                };
                let at = first_at.min(rest.len());
                rest.insert(at, panel);
                *siblings = rest;
                if tree_depth(&self.widgets) > 16 {
                    return Err("designer tree is nested too deep".into());
                }
                Ok(())
            }
            // Closure18: ungroup a panel -- its children
            // take its slot in the parent, rebased by the
            // panel offset. A non-panel or an empty panel
            // is refused (delete is the empty case).
            "ungroup" => {
                let name = op
                    .get("name")
                    .and_then(Json::as_str)
                    .ok_or("ungroup has no \"name\"")?
                    .to_string();
                let siblings = siblings_mut(&mut self.widgets, &name)
                    .ok_or_else(|| format!("no widget named `{name}`"))?;
                let at = siblings
                    .iter()
                    .position(|w| w.name == name)
                    .expect("siblings contain the widget");
                if siblings[at].kind != "panel" {
                    return Err(format!("only a panel can be ungrouped (`{name}`)"));
                }
                if siblings[at].children.is_empty() {
                    return Err(format!("panel `{name}` has no children to ungroup"));
                }
                let panel = siblings.remove(at);
                let mut children = panel.children;
                for child in children.iter_mut() {
                    child.x = (child.x + panel.x).clamp(0, 100_000);
                    child.y = (child.y + panel.y).clamp(0, 100_000);
                }
                for (offset, child) in children.into_iter().enumerate() {
                    siblings.insert(at + offset, child);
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
        assert_eq!(
            (buy.x, buy.y, buy.depth, buy.parent.as_str()),
            (22, 34, 2, "inner")
        );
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
            .apply(&op(
                r#"{"op":"reparent","name":"buy","parent":"root","index":0}"#,
            ))
            .unwrap();
        let buy = session
            .preview()
            .into_iter()
            .find(|r| r.name == "buy")
            .unwrap();
        assert_eq!((buy.x, buy.parent.as_str()), (19, "root"));
        // Undo twice (reparent, set), redo once (set).
        session.apply(&op(r#"{"op":"undo"}"#)).unwrap();
        session.apply(&op(r#"{"op":"undo"}"#)).unwrap();
        let buy = session
            .preview()
            .into_iter()
            .find(|r| r.name == "buy")
            .unwrap();
        assert_eq!((buy.x, buy.text.as_str()), (22, "Buy"));
        assert!(session.can_redo());
        session.apply(&op(r#"{"op":"redo"}"#)).unwrap();
        let buy = session
            .preview()
            .into_iter()
            .find(|r| r.name == "buy")
            .unwrap();
        assert_eq!(buy.text, "اشترِ");
        // Save/load round-trips design and history.
        let saved = session.session_json();
        let restored = Session::from_session_json(&json::parse(&saved).unwrap()).unwrap();
        assert_eq!(restored.session_json(), saved);
        assert!(restored.can_undo() && restored.can_redo());
        // Generated source keeps the nesting.
        let code = session.source().unwrap();
        assert!(
            code.contains("ui_set_parent(&mut app, buy, inner)"),
            "{code}"
        );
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

    #[test]
    fn duplicate_align_distribute() {
        // Closure17 stage 11.
        let op = |text: &str| json::parse(text).unwrap();
        let mut session = Session::new();
        for (name, x, y) in [("a", 0, 10), ("b", 100, 40), ("c", 300, 25)] {
            session
                .apply(&op(&format!(
                    r#"{{"op":"add","widget":{{"kind":"label","name":"{name}","x":{x},"y":{y},"w":50,"h":20}}}}"#
                )))
                .unwrap();
        }
        // Duplicate beside the original, fresh name, offset.
        session
            .apply(&op(r#"{"op":"duplicate","name":"a"}"#))
            .unwrap();
        let rows = session.preview();
        let copy = rows.iter().find(|r| r.name == "a_copy").unwrap();
        assert_eq!((copy.x, copy.y), (16, 26));
        session
            .apply(&op(r#"{"op":"duplicate","name":"a"}"#))
            .unwrap();
        assert!(session.preview().iter().any(|r| r.name == "a_copy2"));
        // Align left/top across siblings.
        session
            .apply(&op(r#"{"op":"align","names":["a","b","c"],"edge":"left"}"#))
            .unwrap();
        assert!(session
            .preview()
            .iter()
            .filter(|r| ["a", "b", "c"].contains(&r.name.as_str()))
            .all(|r| r.x == 0));
        // Distribute x with equal gaps, ends fixed.
        session
            .apply(&op(r#"{"op":"set","name":"b","props":{"x":100}}"#))
            .unwrap();
        session
            .apply(&op(r#"{"op":"set","name":"c","props":{"x":300}}"#))
            .unwrap();
        session
            .apply(&op(
                r#"{"op":"distribute","names":["a","b","c"],"axis":"x"}"#,
            ))
            .unwrap();
        let rows = session.preview();
        let bx = rows.iter().find(|r| r.name == "b").unwrap().x;
        assert_eq!(bx, 150);
        // Mixed parents and unknown names are refused.
        session
            .apply(&op(
                r#"{"op":"add","widget":{"kind":"panel","name":"p","x":0,"y":0,"w":100,"h":100}}"#,
            ))
            .unwrap();
        session
            .apply(&op(
                r#"{"op":"add","parent":"p","widget":{"kind":"label","name":"inner","x":1,"y":1}}"#,
            ))
            .unwrap();
        assert!(session
            .apply(&op(r#"{"op":"align","names":["a","inner"],"edge":"left"}"#))
            .is_err());
        assert!(session
            .apply(&op(r#"{"op":"duplicate","name":"nope"}"#))
            .is_err());
        // Undo covers duplicate.
        let before = session.preview().len();
        session
            .apply(&op(r#"{"op":"duplicate","name":"b"}"#))
            .unwrap();
        assert_eq!(session.preview().len(), before + 1);
        session.apply(&op(r#"{"op":"undo"}"#)).unwrap();
        assert_eq!(session.preview().len(), before);
    }
    #[test]
    fn group_ungroup() {
        // Closure18 stage 11.
        let op = |text: &str| json::parse(text).unwrap();
        let mut session = Session::new();
        for (name, x, y) in [("a", 10, 10), ("b", 100, 40), ("c", 300, 25)] {
            session
                .apply(&op(&format!(
                    "{{\"op\":\"add\",\"widget\":{{\"kind\":\"label\",\"name\":\"{name}\",\"x\":{x},\"y\":{y},\"w\":50,\"h\":20}}}}"
                )))
                .unwrap();
        }
        session
            .apply(&op(r#"{"op":"group","names":["a","b"]}"#))
            .unwrap();
        let rows = session.preview();
        let group = rows.iter().find(|r| r.name == "group").unwrap();
        assert_eq!((group.x, group.y, group.w, group.h), (10, 10, 140, 50));
        let b = rows.iter().find(|r| r.name == "b").unwrap();
        assert_eq!((b.x, b.y, b.parent.as_str()), (100, 40, "group"));
        // Refusals: single, mixed parents, non-panel ungroup.
        assert!(session
            .apply(&op(r#"{"op":"group","names":["a"]}"#))
            .is_err());
        assert!(session
            .apply(&op(r#"{"op":"group","names":["a","c"]}"#))
            .is_err());
        assert!(session
            .apply(&op(r#"{"op":"ungroup","name":"a"}"#))
            .is_err());
        session
            .apply(&op(r#"{"op":"ungroup","name":"group"}"#))
            .unwrap();
        let rows = session.preview();
        assert!(rows.iter().all(|r| r.name != "group"));
        let b = rows.iter().find(|r| r.name == "b").unwrap();
        assert_eq!((b.x, b.y, b.parent.as_str()), (100, 40, ""));
        // Undo covers ungroup.
        session.apply(&op(r#"{"op":"undo"}"#)).unwrap();
        assert!(session.preview().iter().any(|r| r.name == "group"));
    }
    #[test]
    fn match_size() {
        // Closure19 stage 11.
        let op = |text: &str| json::parse(text).unwrap();
        let mut session = Session::new();
        for (name, x, w, h) in [("a", 0, 80, 30), ("b", 100, 50, 20), ("c", 200, 40, 10)] {
            session
                .apply(&op(&format!(
                    "{{\"op\":\"add\",\"widget\":{{\"kind\":\"label\",\"name\":\"{name}\",\"x\":{x},\"y\":0,\"w\":{w},\"h\":{h}}}}}"
                )))
                .unwrap();
        }
        session
            .apply(&op(
                r#"{"op":"match_size","names":["a","b","c"],"dimension":"width"}"#,
            ))
            .unwrap();
        let rows = session.preview();
        assert!(rows.iter().all(|r| r.w == 80));
        assert_eq!(rows.iter().find(|r| r.name == "b").unwrap().h, 20);
        session
            .apply(&op(
                r#"{"op":"match_size","names":["a","b"],"dimension":"both"}"#,
            ))
            .unwrap();
        let rows = session.preview();
        let b = rows.iter().find(|r| r.name == "b").unwrap();
        assert_eq!((b.x, b.w, b.h), (100, 80, 30));
        // Refusals: single, unknown dimension, unknown
        // name; refused ops roll back whole.
        assert!(session
            .apply(&op(
                r#"{"op":"match_size","names":["a"],"dimension":"both"}"#
            ))
            .is_err());
        assert!(session
            .apply(&op(
                r#"{"op":"match_size","names":["a","b"],"dimension":"area"}"#
            ))
            .is_err());
        assert!(session
            .apply(&op(
                r#"{"op":"match_size","names":["a","nope"],"dimension":"both"}"#
            ))
            .is_err());
        // Undo covers match_size.
        session.apply(&op(r#"{"op":"undo"}"#)).unwrap();
        let rows = session.preview();
        assert_eq!(rows.iter().find(|r| r.name == "b").unwrap().h, 20);
    }
}
