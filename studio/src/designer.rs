//! Studio visual designer: a widget tree (JSON from the
//! browser canvas) compiled to real YEV source over
//! `std/ui.yev`. The generated program builds the same
//! retained-mode `UiApp` the designer shows, renders it to a
//! PPM, and prints the widget count — so what you design is
//! what runs, and the generated code is checked by `yevc`
//! like any other source (docs/closure-compiler.md).

use crate::json::Json;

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
}
