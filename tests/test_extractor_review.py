"""Textes à vérifier (#51) : chaque littéral hors LOC est extrait, ignoré ou listé
« à vérifier », jamais oublié sans bruit.
"""

import json
import os
import time

from tools.applicator.main import process_plugin_directory
from tools.extractor.config import PluginRules
from tools.extractor.engine import LocalizableStringExtractor
from tools.extractor.main import run_extraction
from tools.extractor.output import REVIEW_FILE_NAME
from tools.extractor.utils import is_safe_owner, is_table_index, is_technical_owner

ISSUE_51_CASES = '''table.insert(warnings, "Case01 table insert message")
progressScope:setCaption("Case02 caption method call")
local reason = "Case03 local variable message"
return "Case04 returned status text"
addRow("Case05 helper label:", value)
local LABELS = { "Case06 list entry one", "Case06 list entry two" }
value_or = flag and "Case07 ternary text one" or "Case07 ternary text two"
title = LrView.bind {
    keys = { "a" },
    operation = function()
        return "Case08 inside bound title"
    end,
},
LrDialogs.message(LOC "$$$/T/A=Title",
    LOC "$$$/T/B=Body" .. " " .. count
    .. " Case09 continuation starting with dots")
x = { title = "Case10 plain title control" }
local msg = string.format("Case11 format %d photos", n)
f:static_text { title = "Case12 static text control" }
tooltip = hint or "Case13 tooltip fallback control"
'''


def _plugin(tmp_path, files, rules=None):
    plugin = tmp_path / "test.lrplugin"
    plugin.mkdir(exist_ok=True)
    for name, source in files.items():
        (plugin / name).write_text(source, encoding="utf-8")
    if rules is not None:
        (plugin / ".i18n_kit.json").write_text(json.dumps(rules), encoding="utf-8")
    return plugin


def _run(tmp_path, files, rules=None):
    extractor = LocalizableStringExtractor(str(_plugin(tmp_path, files, rules)), prefix="$$$/Test")
    extractor.extract_all()
    return extractor


def _classify(tmp_path, source, rules=None, name="UI.lua"):
    """(textes extraits triés, textes à vérifier triés) pour un fichier unique."""
    extractor = _run(tmp_path, {name: source}, rules)
    extracted = sorted(e.base_text for e in extractor.extracted if e.pattern_name != "existing_loc")
    return extracted, sorted(item.text for item in extractor.to_review)


def _span(line, literal):
    start = line.index('"' + literal + '"')
    return start, start + len(literal) + 2


# --- Règles unitaires (Tâche 3) ---------------------------------------------

def test_is_table_index():
    for line in ('local v = t["Some Key"]', 'local m = { ["Some Key"] = 1 }',
                 'local v = t[ "Some Key" ]'):
        assert is_table_index(line, *_span(line, "Some Key")) is True
    line = 'f("Some Key")'
    assert is_table_index(line, *_span(line, "Some Key")) is False


def test_is_safe_owner():
    rules = PluginRules()
    assert is_safe_owner("progressScope:setCaption", 0, rules) == "setCaption"
    assert is_safe_owner("catalog:withWriteAccessDo", 0, rules) == "withWriteAccessDo"
    assert is_safe_owner("catalog:withPrivateWriteAccessDo", 0, rules) == "withWriteAccessDo"
    assert is_safe_owner("catalog:withWriteAccessDo", 1, rules) is None
    assert is_safe_owner("synopsis", None, rules) == "synopsis"
    assert is_safe_owner("addRow", 0, rules) is None
    assert is_safe_owner(None, None, rules) is None
    declared = PluginRules(display_functions={"addRow": {0}}, display_properties={"hint"})
    assert is_safe_owner("addRow", 0, declared) == "display_function"
    assert is_safe_owner("hint", None, declared) == "display_property"


def test_is_technical_owner():
    assert is_technical_owner("require") is True
    assert is_technical_owner("import") is True
    assert is_technical_owner("LrPathUtils.child") is True
    assert is_technical_owner("LrHttp.get") is True
    assert is_technical_owner("requireAll") is False
    assert is_technical_owner("addRow") is False
    assert is_technical_owner(None) is False


# --- Classement dans le moteur (Tache 4) --------------------------------------

def test_issue_cases(tmp_path):
    extracted, review = _classify(tmp_path, ISSUE_51_CASES)
    assert extracted == [
        "Case02 caption method call",
        "Case09 continuation starting with dots",
        "Case10 plain title control",
        "Case12 static text control",
        "Case13 tooltip fallback control",
    ]
    assert review == sorted([
        "Case01 table insert message",
        "Case03 local variable message",
        "Case04 returned status text",
        "Case05 helper label:",
        "Case06 list entry one", "Case06 list entry two",
        "Case07 ternary text one", "Case07 ternary text two",
        "Case08 inside bound title",
        "Case11 format %d photos",
    ])


def test_display_function_rule(tmp_path):
    source = 'addRow("Case05 helper label:", value)\n'
    extracted, review = _classify(tmp_path, source, {"display_functions": {"addRow": [0]}})
    assert extracted == ["Case05 helper label:"] and review == []


def test_multiline_call_owner(tmp_path):
    source = 'mkInfoRow(f,\n    "Server version")\n'
    extracted, review = _classify(tmp_path, source, {"display_functions": {"mkInfoRow": [1]}})
    assert extracted == ["Server version"] and review == []
    extractor = _run(tmp_path, {"UI.lua": source}, {})
    assert [(i.text, i.owner, i.arg, i.line_num) for i in extractor.to_review] == [
        ("Server version", "mkInfoRow", 1, 2)]


def test_write_access_name(tmp_path):
    source = 'catalog:withWriteAccessDo("Update photo rating", function()\n  x = 1\nend)\n'
    assert _classify(tmp_path, source) == (["Update photo rating"], [])


def test_never_listed(tmp_path):
    source = (
        'local v = t["Some Key"]\n'
        'local m = require("Some Module")\n'
        'local p = LrPathUtils.child(dir, "Some File.txt")\n'
        'if x == "Some text" then end\n'
        'log:info("Some text here")\n'
        'local s = s:gsub("%s+$", "")\n'
        '-- "commented text"\n'
    )
    assert _classify(tmp_path, source) == ([], [])


def test_ignore_decision_beats_safe_context(tmp_path):
    files = {"A.lua": 'title = "Status"\n', "B.lua": 'title = "Status"\n'}
    extractor = _run(tmp_path, files, {"review": {"ignore": [{"file": "A.lua", "text": "Status"}]}})
    assert [e.file_path for e in extractor.extracted] == ["B.lua"]
    assert extractor.stats.review_ignored == 1


def test_translate_decision_is_applied(tmp_path):
    plugin = _plugin(tmp_path, {"UI.lua": 'return "Case04 returned status text"\n'},
                     {"review": {"translate": [{"text": "Case04 returned status text"}]}})
    out = tmp_path / "out"
    run_extraction(str(plugin), str(out), "$$$/Test", "en", [], 3, True, silent=True)
    session = next(out.iterdir())
    ok, report = process_plugin_directory(str(plugin), str(session), dry_run=False,
                                          create_backup=False, silent=True)
    assert ok and report.stats["total_replacements"] == 1
    text = (plugin / "UI.lua").read_text(encoding="utf-8")
    assert text.startswith('return LOC "$$$/Test/') and text.endswith('=Case04 returned status text"\n')


def test_ui_block_inside_open_call(tmp_path):
    source = ('catalog:withWriteAccessDo("Do it", function()\n'
              '    LrDialogs.message("First line",\n'
              '        "Second line")\n'
              'end)\n')
    extractor = _run(tmp_path, {"UI.lua": source})
    assert sorted(e.base_text for e in extractor.extracted) == ["Do it", "First line", "Second line"]
    assert extractor.to_review == []


def test_large_statement_is_fast(tmp_path):
    body = ''.join('    local s = "Line text %d"\n' % i for i in range(2000))
    source = 'catalog:withWriteAccessDo("Big job", function()\n' + body + 'end)\n'
    started = time.perf_counter()
    extractor = _run(tmp_path, {"UI.lua": source})
    assert len(extractor.to_review) == 2000
    assert time.perf_counter() - started < 5


# --- Relecture finale --------------------------------------------------------

def test_owner_is_not_taken_from_a_previous_statement(tmp_path):
    source = ("LrFunctionContext.callWithContext('showDialog', function(context)\n"
              "    local message = buildMessage()\n"
              "    local synopsis = compute()\n"
              "    if status == 200 then\n"
              "        return \"Not Modified Here\"\n"
              "    end\n"
              "    local x = 1\n"
              "    return \"Rank Ascending Order\"\n"
              "end)\n")
    extractor = _run(tmp_path, {"UI.lua": source}, {"display_properties": ["message"]})
    assert [e.base_text for e in extractor.extracted] == []
    assert [(i.text, i.owner) for i in extractor.to_review] == [
        ("Not Modified Here", None), ("Rank Ascending Order", None)]


def test_owner_still_found_across_continuation_lines(tmp_path):
    source = ("LrTasks.startAsyncTask(function()\n"
              "    mkInfoRow(f,\n"
              "        \"Server version\")\n"
              "    local label =\n"
              "        \"Some label text\"\n"
              "end)\n")
    extractor = _run(tmp_path, {"UI.lua": source})
    assert [(i.text, i.owner, i.arg) for i in extractor.to_review] == [
        ("Server version", "mkInfoRow", 1), ("Some label text", "label", None)]


def test_translate_decision_keeps_index_and_technical_exclusions(tmp_path):
    source = ('return "Display Name"\n'
              'labels["Display Name"] = 1\n'
              'local p = LrPathUtils.child(dir, "Display Name")\n')
    rules = {"review": {"translate": [{"file": "UI.lua", "text": "Display Name"}]}}
    extractor = _run(tmp_path, {"UI.lua": source}, rules)
    assert [e.line_num for e in extractor.extracted] == [1]


def test_parenthesis_inside_a_literal_opens_no_block(tmp_path):
    # Avant : "(" compté dans le texte ouvrait un bloc « title » qui avalait la ligne suivante
    source = ('f:static_text { title = "Size (MB" }\n'
              'local id = "internal identifier here"\n')
    assert _classify(tmp_path, source) == (["Size (MB"], ["internal identifier here"])


def test_parenthesis_inside_a_literal_keeps_statements_apart(tmp_path):
    extractor = _run(tmp_path, {"UI.lua": 'local a = "Size (MB"\n'})
    extractor.stmt_ctx.reset()
    extractor._feed_statement(1, 'local a = "Size (MB"\n', 'local a = "Size (MB"\n', "UI.lua", "UI.lua", set())
    assert extractor.stmt_ctx.active is False


def test_ignore_function_rule(tmp_path):
    source = 'utils.handleError("x", "Some error text")\n'
    assert _classify(tmp_path, source, {"ignore_functions": {"utils.handleError": [1]}}) == ([], [])


def test_ignore_beats_display(tmp_path):
    source = 'mkInfoRow(f, "Server version")\n'
    rules = {"ignore_functions": {"mkInfoRow": [1]}, "display_functions": {"mkInfoRow": [1]}}
    assert _classify(tmp_path, source, rules) == ([], [])


# --- Sorties (Tâche 5) -------------------------------------------------------

def _extract_session(tmp_path, source):
    plugin = _plugin(tmp_path, {"UI.lua": source})
    out = tmp_path / "out"
    extractor = run_extraction(str(plugin), str(out), "$$$/Test", "en", [], 3, True, silent=True)
    return extractor, next(out.iterdir())


def test_run_extraction_returns_extractor(tmp_path):
    extractor, _session = _extract_session(tmp_path, 'return "Case04 returned status text"\n')
    assert isinstance(extractor, LocalizableStringExtractor)
    assert extractor.stats.review_pending == 1


def test_review_json_written(tmp_path):
    _extractor, session = _extract_session(tmp_path, 'local x = 1\nreturn "Case04 returned status text"\n')
    with open(session / REVIEW_FILE_NAME, encoding="utf-8") as f:
        data = json.load(f)
    assert data["count"] == 1
    item = data["items"][0]
    assert (item["file"], item["line"], item["text"], item["quote"]) == (
        "UI.lua", 2, "Case04 returned status text", '"')
    assert item["owner"] is None and item["arg"] is None


def test_report_has_review_section(tmp_path):
    _extractor, session = _extract_session(
        tmp_path, 'title = "Plain title text"\nreturn "Case04 returned status text"\n')
    report = (session / "extraction_report.txt").read_text(encoding="utf-8")
    review_line = report.index('return "Case04 returned status text"')
    detail_line = report.index('"Plain title text"')  # premier rappel : détail par fichier
    assert review_line < detail_line


def test_existing_keys_unchanged(toolkit_root):
    plugin = os.path.join(toolkit_root, "tests", "fixtures", "plugin.lrplugin")
    extractor = LocalizableStringExtractor(plugin, prefix="$$$/Test")
    extractor.extract_all()
    assert sorted({e.suggested_key for e in extractor.extracted}) == [
        "$$$/Test/Dialog/ApiDialog", "$$$/Test/Dialog/DialogSubfolder",
        "$$$/Test/Export/CannotOpenFile", "$$$/Test/Export/CannotUpload",
        "$$$/Test/Export/CheckPath", "$$$/Test/Export/Existing",
        "$$$/Test/Export/Export",
        # " photos" de `"Uploaded " .. n .. " photos"` : mot concaténé, écarté à tort avant #51
        "$$$/Test/Export/Photos",
        "$$$/Test/Export/Starting",
        "$$$/Test/Export/Uploaded", "$$$/Test/Info/TestPlugin",
    ]


def test_never_rule_on_a_bare_name_does_not_cover_methods(tmp_path):
    # « jamais » sur addRow (fonction locale) ne supprime pas les textes de ui.addRow
    source = 'addRow("Local label text")\nui.addRow("Method label text")\n'
    rules = {"ignore_functions": {"addRow": [0]}, "display_functions": {"ui.addRow": [0]}}
    assert _classify(tmp_path, source, rules) == (["Method label text"], [])


def test_decided_texts_are_reported_with_their_decision(tmp_path):
    source = 'mkInfoRow("Kept for later")\nmkInfoRow("Shown label")\nmkInfoRow("Hidden label")\n'
    rules = {"review": {"translate": [{"file": "UI.lua", "text": "Shown label"}],
                        "ignore": [{"file": "UI.lua", "text": "Hidden label"}]}}
    extractor = _run(tmp_path, {"UI.lua": source}, rules)
    assert [i.text for i in extractor.to_review] == ["Kept for later"]
    assert [(i.text, i.decision, i.owner, i.arg) for i in extractor.reviewed] == [
        ("Shown label", "translate", "mkInfoRow", 0), ("Hidden label", "ignore", "mkInfoRow", 0)]
