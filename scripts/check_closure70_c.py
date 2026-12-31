#!/usr/bin/env python3
"""Closure70-c: Studio language unification + mui preview."""
import pathlib, sys
root = pathlib.Path(__file__).resolve().parent.parent
ui = (root/"studio/src/ui.html").read_text()
rs = (root/"studio/src/studio.rs").read_text()
fails = []
def chk(name, cond):
    print(("ok  " if cond else "FAIL"), name)
    if not cond: fails.append(name)
chk("second t() falls back to STRINGS", "STRINGS[curLang]" in ui)
chk("second t() supports vars", 'function t(k,vars)' in ui)
chk("applyLang syncs ui-lang selector", 'getElementById("ui-lang")' in ui and "uiSel.value=curLang" in ui)
chk("ui-lang selector drives applyLang", 'applyLang(e.target.value)' in ui)
chk("mui preview extraction", "mui_* apps (external-app/external-app)" in rs)
chk("mui kinds", all(k in rs for k in ["mui_text(","mui_button(","mui_tab("]))
print("fails=", len(fails))
sys.exit(1 if fails else 0)
