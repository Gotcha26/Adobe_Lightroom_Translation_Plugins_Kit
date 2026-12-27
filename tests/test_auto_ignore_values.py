"""Textes que le code relit (recherche, comparaison) ou n'écrit que dans le journal.

Les traduire casserait le plugin : ils sont écartés d'office, avec leur raison. Un doute laisse
toujours le texte à vérifier.
"""

import json

from tools.extractor.auto_ignore import FunctionIndex
from tools.extractor.engine import LocalizableStringExtractor


def _extract(tmp_path, code, rules=None, name="a.lua"):
    (tmp_path / name).write_text(code, encoding="utf-8")
    if rules is not None:
        (tmp_path / ".i18n_kit.json").write_text(json.dumps(rules), encoding="utf-8")
    extractor = LocalizableStringExtractor(str(tmp_path))
    extractor.extract_all()
    auto = {i.text: i.reason["kind"] for i in extractor.auto_ignored}
    pending = [i.text for i in extractor.to_review]
    extracted = [e.clean_text for e in extractor.extracted]
    return auto, pending, extracted


def _index(files):
    return FunctionIndex({name: text.split("\n") for name, text in files.items()})


# -- variable cherchée dans un texte ----------------------------------------------

def test_searched_variable_is_ignored_even_if_also_displayed(tmp_path):
    auto, pending, extracted = _extract(tmp_path, '''function M.f(errorText)
    local disabledMsg = "Comments are disabled"
    if string.find(errorText, disabledMsg, 1, true) then
        result.message = disabledMsg
    end
end
''')
    assert auto == {"Comments are disabled": "search"}
    assert pending == [] and extracted == []


def test_searched_file_level_marker(tmp_path):
    auto, pending, _ = _extract(tmp_path, '''local MARK = " - server output: "
local function describe(text)
    return "Bad reply" .. (MARK .. text)
end
function M.rejected(msg)
    return msg:find(MARK:lower(), 1, true) ~= nil
end
''')
    assert auto == {" - server output: ": "search"}
    assert pending == ["Bad reply"]


def test_text_being_searched_in_is_not_a_marker(tmp_path):
    _, pending, _ = _extract(tmp_path, '''local text = "Upload finished"
if text:find("x") or string.find(text, "y") then show(text) end
''')
    assert pending == ["Upload finished"]


def test_same_name_in_another_function_is_another_variable(tmp_path):
    _, pending, _ = _extract(tmp_path, '''function M.a()
    local what = "Reply is empty"
    return what
end
function M.b(s, what)
    return s:find(what)
end
''')
    assert pending == ["Reply is empty"]


def test_shadowed_variable_stays_to_review(tmp_path):
    _, pending, _ = _extract(tmp_path, '''local what = "Reply is empty"
function M.b(s, what)
    return s:find(what)
end
''')
    assert pending == ["Reply is empty"]


def test_other_branch_is_out_of_scope(tmp_path):
    _, pending, _ = _extract(tmp_path, '''function M.a(s, x)
    if x then
        local what = "Reply is empty"
        show(what)
    else
        return s:find(what)
    end
end
''')
    assert pending == ["Reply is empty"]


def test_table_field_is_not_the_local_variable(tmp_path):
    _, pending, _ = _extract(tmp_path, '''local what
local t = {
    what = "Reply is empty",
}
return s:find(what)
''')
    assert pending == ["Reply is empty"]


def test_safe_context_name_does_not_protect_a_marker(tmp_path):
    auto, _, extracted = _extract(tmp_path, '''function M.f(s)
    local label = "Not licensed yet"
    return s:find(label, 1, true)
end
''')
    assert auto == {"Not licensed yet": "search"} and extracted == []


# -- variable seulement journalisée ou comparée --------------------------------------

def test_logged_only_variable(tmp_path):
    auto, _, _ = _extract(tmp_path, '''function M.f()
    local why = "Nothing to send"
    log:info("M.f - " .. why)
end
''')
    assert auto == {"Nothing to send": "var_log"}


def test_displayed_variable_compared_to_empty_stays(tmp_path):
    _, pending, _ = _extract(tmp_path, '''function M.f()
    local why = "Nothing to send"
    if why ~= "" then LrDialogs.message(why) end
end
''')
    assert pending == ["Nothing to send"]


def test_unused_or_returned_variable_stays(tmp_path):
    _, pending, _ = _extract(tmp_path, '''function M.f()
    local why = "Nothing to send"
    local other = "Never read here"
    return why
end
''')
    assert pending == ["Nothing to send", "Never read here"]


# -- valeur écrite ici, comparée mot pour mot ailleurs ---------------------------------

def test_value_compared_word_for_word_elsewhere(tmp_path):
    (tmp_path / "b.lua").write_text('if r.state == "Not Connected" then retry() end\n', encoding="utf-8")
    auto, _, _ = _extract(tmp_path, 'pt.state = "Not Connected"\n')
    assert auto == {"Not Connected": "var_compare"}


def test_status_message_compared_word_for_word_is_not_extracted(tmp_path):
    auto, _, extracted = _extract(tmp_path, '''r.statusMsg = "Upload rejected"
if "Upload rejected" ~= r.statusMsg then go() end
''')
    assert auto == {"Upload rejected": "var_compare"} and extracted == []


def test_same_text_compared_under_another_name_is_kept(tmp_path):
    _, _, extracted = _extract(tmp_path, '''local item = { title = "Long Edge", value = "Long Edge" }
if resizeParam == "Long Edge" then go() end
''')
    assert extracted == ["Long Edge"]


def test_translate_decision_wins(tmp_path):
    rules = {"review": {"translate": [{"text": "Upload rejected"}, {"text": "Nothing to send"}]}}
    auto, _, extracted = _extract(tmp_path, '''r.statusMsg = "Upload rejected"
if r.statusMsg == "Upload rejected" then go() end
local why = "Nothing to send"
log:info(why)
''', rules)
    assert auto == {} and extracted == ["Upload rejected", "Nothing to send"]


# -- lecture des fonctions -----------------------------------------------------------

def test_argument_searched_by_the_function():
    index = _index({"a.lua": "function M.has(s, mark)\n"
                             "    log:info(mark)\n"
                             "    return string.find(s, string.lower(mark), 1, true)\nend\n"
                             "function M.wrap(mark)\n    return M.has(text, mark)\nend"})
    assert (index.verdict("M.has", 1).kind, index.verdict("M.has", 1).why) == ("technical", "search")
    assert index.verdict("M.has", 0).kind == "unknown"
    assert index.verdict("M.wrap", 0).why == "search"


def test_status_field_is_not_a_proof_of_display():
    v = _index({"a.lua": "local function fail(msg)\n"
                         "    callStatus.statusMsg = msg\n"
                         "    log:info(\"sync - \" .. msg)\n"
                         "    return callStatus\nend"}).verdict("fail", 0, "a.lua")
    assert (v.kind, v.why, v.line) == ("unknown", "stored", 2)


def test_concatenation_without_space_is_a_use():
    index = _index({"a.lua": "function M.show(msg)\n    LrDialogs.message(\"Error: \"..msg)\nend\n"
                             "function M.field(msg)\n    log:info(x.msg)\nend"})
    assert index.verdict("M.show", 0).kind == "ui"
    assert index.verdict("M.field", 0).why == "unused"
