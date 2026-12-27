"""Écart d'office (#51) dans l'extracteur : un texte qui serait « à vérifier » mais dont la forme
est technique, ou que la fonction du plugin ne sert qu'à journaliser, est écarté d'office, listé
avec sa raison, et rattrapable par une décision « Traduire ».
"""

import json

from tools.extractor.engine import LocalizableStringExtractor
from tools.extractor.main import run_extraction

RETRY = '''function M.retry(p, label)
    log:info("retry " .. tostring(label))
end
M.retry(p, "remove image ")
'''


def _plugin(tmp_path, files, rules=None):
    plugin = tmp_path / "test.lrplugin"
    plugin.mkdir(exist_ok=True)
    for name, source in files.items():
        (plugin / name).write_text(source, encoding="utf-8")
    if rules is not None:
        (plugin / ".i18n_kit.json").write_text(json.dumps(rules), encoding="utf-8")
    return plugin


def _run(tmp_path, source, rules=None):
    extractor = LocalizableStringExtractor(str(_plugin(tmp_path, {"UI.lua": source}, rules)), prefix="$$$/Test")
    extractor.extract_all()
    return extractor


def _texts(items):
    return sorted(item.text for item in items)


def test_form_text_is_auto_ignored(tmp_path):
    extractor = _run(tmp_path, 'local s = string.format("%.1f", x)\n')
    assert _texts(extractor.to_review) == []
    [item] = extractor.auto_ignored
    assert (item.text, item.decision, item.reason) == (
        "%.1f", "auto", {"kind": "format", "function": None, "file": None, "line": None})
    assert extractor.stats.auto_ignored == 1


def test_log_only_argument_is_auto_ignored(tmp_path):
    extractor = _run(tmp_path, RETRY)
    assert _texts(extractor.to_review) == []
    [item] = extractor.auto_ignored
    assert item.text == "remove image "
    assert item.reason == {"kind": "log", "function": "M.retry", "file": "UI.lua", "line": 2}


def test_ui_argument_stays_to_review(tmp_path):
    extractor = _run(tmp_path, 'function M.say(p, msg)\n    LrDialogs.message(msg)\nend\n'
                               'M.say(p, "Album created")\n')
    assert _texts(extractor.to_review) == ["Album created"]
    assert extractor.auto_ignored == []


def test_translate_decision_wins_over_auto(tmp_path):
    extractor = _run(tmp_path, RETRY, {"review": {"translate": [{"text": "remove image ", "file": "UI.lua"}]}})
    assert [e.base_text for e in extractor.extracted if e.pattern_name != "existing_loc"] == ["remove image"]
    assert extractor.auto_ignored == []


def test_display_functions_wins_over_auto(tmp_path):
    extractor = _run(tmp_path, RETRY, {"display_functions": {"M.retry": [1]}})
    assert [e.base_text for e in extractor.extracted if e.pattern_name != "existing_loc"] == ["remove image"]
    assert extractor.auto_ignored == []


def test_safe_context_unchanged(tmp_path):
    # Valeurs relevées avant la modification (f2a49b2) : extraites en contexte sûr
    extractor = _run(tmp_path, 'local v = f:static_text { title = "%s=%s" }\n'
                               'local w = f:static_text { title = "%.1f" }\n')
    assert sorted(e.base_text for e in extractor.extracted) == ["%.1f", "%s=%s"]
    assert extractor.auto_ignored == []


def test_report_lists_auto_ignored(tmp_path):
    plugin = _plugin(tmp_path, {"UI.lua": RETRY + 'local s = string.format("%.1f", x)\n'})
    out = tmp_path / "out"
    extractor = run_extraction(str(plugin), str(out), "$$$/Test", "en", [], 3, True, silent=True)
    report = (next(out.iterdir()) / "extraction_report.txt").read_text(encoding="utf-8")
    assert len(extractor.auto_ignored) == 2
    assert '"remove image "' in report and '"%.1f"' in report
    assert "M.retry" in report and "UI.lua:2" in report


def test_local_function_of_another_file_does_not_decide(tmp_path):
    # Relecture finale : une local function notify de A.lua ne décide pas pour le notify de B.lua
    plugin = _plugin(tmp_path, {"A.lua": "local function notify(msg)\n    log:info(msg)\nend\nnotify('Debug only')\n",
                                "B.lua": "local notify = require 'Notifier'.show\nnotify('Upload finished successfully')\n"})
    extractor = LocalizableStringExtractor(str(plugin), prefix="$$$/Test")
    extractor.extract_all()
    assert _texts(extractor.to_review) == ["Upload finished successfully"]
    assert _texts(extractor.auto_ignored) == ["Debug only"]


def test_system_function_argument_is_auto_ignored(tmp_path):
    extractor = _run(tmp_path, 'local user = os.getenv("USERNAME")\n')
    [item] = extractor.auto_ignored
    assert item.reason == {"kind": "system", "function": "os.getenv", "file": None, "line": None}


def test_function_name_before_a_dash_is_not_a_text(tmp_path):
    """« Api.getInfos - » suivi de la raison : rien à traduire ; une phrase, elle, reste extraite."""
    from tools.extractor.engine import LocalizableStringExtractor
    (tmp_path / "a.lua").write_text('''st.statusMsg = "Api.getInfos - " .. why
st.statusMsg = "listFormatMismatches - " .. why
LrDialogs.message("Api:move - " .. why)
local s = "Api.setRank - " .. why
st.statusMsg = "Upload failed - " .. why
st.statusMsg = "Api.getInfos - cannot connect"
st.statusMsg = "Album - " .. why
''', encoding="utf-8")
    extractor = LocalizableStringExtractor(str(tmp_path))
    extractor.extract_all()
    assert [e.clean_text for e in extractor.extracted] == [
        "Upload failed -", "Api.getInfos - cannot connect", "Album -"]
    assert extractor.to_review == []
