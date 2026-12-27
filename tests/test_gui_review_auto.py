"""Page « À vérifier » (#51) : textes écartés d'office dans les données de la page (décision
« auto » et raison), rattrapage par « Traduire », preuve d'usage des fonctions, export IA.
"""

import os

from gui.review import compute_review, set_decisions
from gui.review_export import write_review_export

RETRY = '''function M.retry(p, label)
    log:info("retry " .. tostring(label))
end
function M.say(msg)
    LrDialogs.message(msg)
end
M.retry(p, "Busy now")
M.say("Album created")
local s = string.format("%.1f", x)
'''


def _write(plugin, files):
    for name, source in files.items():
        with open(os.path.join(plugin, name), "w", encoding="utf-8") as f:
            f.write(source)


def _entry(result, text):
    return next(e for e in result["texts"] if e["text"] == text)


def test_review_lists_auto_ignored_texts(plugin_dir):
    _write(plugin_dir, {"A.lua": RETRY})
    result = compute_review(plugin_dir, {})
    busy = _entry(result, "Busy now")
    assert busy["decision"] == "auto"
    assert busy["reason"] == {"kind": "log", "function": "M.retry", "file": "A.lua", "line": 2}
    assert _entry(result, "%.1f")["reason"]["kind"] == "format"
    assert _entry(result, "Album created")["decision"] is None
    assert result["counts"]["auto_ignored"] == 2
    assert [p["text"] for p in result["pending"]] == ["Album created"]


def test_text_auto_in_one_place_pending_in_other(plugin_dir):
    _write(plugin_dir, {"A.lua": RETRY, "B.lua": 'return "Busy now"\n'})
    busy = _entry(compute_review(plugin_dir, {}), "Busy now")
    assert busy["decision"] is None
    assert sorted((p["file"], p["decision"]) for p in busy["places"]) == [("A.lua", "auto"), ("B.lua", None)]


def test_function_group_defined_and_usage(plugin_dir):
    _write(plugin_dir, {"A.lua": RETRY})
    groups = {(g["name"], g["arg"]): g for g in compute_review(plugin_dir, {})["functions"]}
    say = groups[("M.say", 0)]
    assert say["defined"] is True
    assert (say["usage"]["kind"], say["usage"]["file"], say["usage"]["line"]) == ("ui", "A.lua", 5)
    retry = groups[("M.retry", 1)]
    assert retry["count"] == 0 and retry["total"] == 1
    fmt = groups[("string.format", 0)]
    assert fmt["defined"] is False and fmt["usage"]["kind"] == "unknown"


def test_translate_on_auto_text_extracts_it(plugin_dir):
    _write(plugin_dir, {"A.lua": RETRY})
    set_decisions(plugin_dir, [("Busy now", "A.lua")], "translate")
    result = compute_review(plugin_dir, {})
    assert _entry(result, "Busy now")["decision"] == "translate"
    assert result["counts"]["auto_ignored"] == 1


def test_export_skips_auto_ignored(plugin_dir):
    _write(plugin_dir, {"A.lua": RETRY})
    result = write_review_export(plugin_dir, compute_review(plugin_dir, {}), 150)
    text = ""
    for name in result["files"]:
        with open(os.path.join(result["dir"], name), encoding="utf-8") as f:
            text += f.read()
    assert '"Album created"' in text
    assert '"Busy now"' not in text and '"%.1f"' not in text
    assert "M.retry" not in text


FAIL = '''local function fail(msg)
    st.statusMsg = msg
    log:info("sync - " .. msg)
end
fail("No album here")
table.insert(lines, "Nothing to create")
local mark = "Comments are off"
if string.find(reply, mark, 1, true) then stop() end
'''


def test_stored_argument_is_not_shown_and_lua_functions_are_generic(plugin_dir):
    _write(plugin_dir, {"A.lua": FAIL})
    result = compute_review(plugin_dir, {})
    groups = {g["name"]: g for g in result["functions"]}
    assert (groups["fail"]["usage"]["kind"], groups["fail"]["usage"]["why"]) == ("unknown", "stored")
    assert groups["fail"]["generic"] is False
    assert groups["table.insert"]["generic"] is True
    assert _entry(result, "Comments are off")["reason"] == {
        "kind": "search", "function": "mark", "file": "A.lua", "line": 8}


def test_export_has_no_function_block_for_lua_functions(plugin_dir):
    _write(plugin_dir, {"A.lua": FAIL})
    result = write_review_export(plugin_dir, compute_review(plugin_dir, {}), 0)
    with open(os.path.join(result["dir"], result["files"][0]), encoding="utf-8") as f:
        text = f.read()
    assert "### F1 fail arg 0" in text
    assert "table.insert arg" not in text
    assert 'TEXT: "Nothing to create"' in text


def test_every_auto_reason_has_a_label():
    from gui.api import UI_STRINGS
    from tools.extractor.report import ReportGenerator
    for kind in ("log", "compare", "unused", "search", "var_log", "var_compare"):
        assert "review.reason." + kind in UI_STRINGS
        text = ReportGenerator.auto_reason_text({"kind": kind, "function": "f", "file": "A.lua", "line": 3})
        assert "A.lua:3" in text and text != "f"
