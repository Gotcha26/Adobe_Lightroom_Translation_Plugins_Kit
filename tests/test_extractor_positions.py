"""Littéraux écartés par leur position dans le code, quel que soit leur texte.

Une passe du kit sur piwigoPublish a écrit `value = bind LOC "..."` (syntaxe Lua
invalide : le plugin ne se chargeait plus), traduit des valeurs d'éléments de
menu et une chaîne comparée à la réponse du serveur.
"""

from tools.extractor.engine import LocalizableStringExtractor
from tools.extractor.utils import is_non_ui_position


def _texts(tmp_path, source):
    plugin = tmp_path / "test.lrplugin"
    plugin.mkdir()
    (plugin / "UI.lua").write_text(source, encoding="utf-8")
    extractor = LocalizableStringExtractor(str(plugin), prefix="$$$/Test")
    extractor.extract_all()
    return sorted(e.base_text for e in extractor.extracted)


def _position(line, literal):
    start = line.index('"' + literal + '"')
    return is_non_ui_position(line, start, start + len(literal) + 2)


# --- Règle unitaire ----------------------------------------------------------

def test_argument_of_call_without_parentheses():
    line = 'value = bind "Include Video", title = "Include video"'
    assert _position(line, "Include Video") is True
    assert _position(line, "Include video") is False
    assert _position('local m = require "Some Module"', "Some Module") is True


def test_keyword_before_literal_is_not_a_call():
    assert _position('return "Ready to go"', "Ready to go") is False
    assert _position('title = ok and "Done now" or "Failed now"', "Done now") is False
    assert _position('title = ok and "Done now" or "Failed now"', "Failed now") is False


def test_operand_of_comparison():
    assert _position('if r.message == "Comments are disabled" then', "Comments are disabled") is True
    assert _position('title = (x ~= "Not set") and x', "Not set") is True
    assert _position('if "Not set" == x then', "Not set") is True


def test_value_of_table_field():
    line = '{ title = "Mega pixels", value = "Mega Pixels" }'
    assert _position(line, "Mega Pixels") is True
    assert _position(line, "Mega pixels") is False


# --- Extraction de bout en bout ----------------------------------------------

def test_bind_key_is_not_extracted(tmp_path):
    source = (
        'f:checkbox {\n'
        '    title = "Include video files",\n'
        '    value = bind "Include Video Key",\n'
        '}\n'
    )
    assert _texts(tmp_path, source) == ["Include video files"]


def test_popup_item_value_is_not_extracted(tmp_path):
    source = '{ title = "Mega pixels", value = "Mega Pixels" },\n'
    assert _texts(tmp_path, source) == ["Mega pixels"]


def test_compared_message_is_not_extracted(tmp_path):
    source = 'if r.message == "Comments are disabled" then end\n'
    assert _texts(tmp_path, source) == []


def test_comparison_inside_multiline_dialog(tmp_path):
    source = (
        'LrDialogs.message(\n'
        '    "Upload failed",\n'
        '    state == "Server Busy State" and "Try again later" or "Check the log")\n'
    )
    assert _texts(tmp_path, source) == ["Check the log", "Try again later", "Upload failed"]
