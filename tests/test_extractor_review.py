"""Textes à vérifier (#51) : chaque littéral hors LOC est extrait, ignoré ou listé
« à vérifier », jamais oublié sans bruit.
"""

from tools.extractor.config import PluginRules
from tools.extractor.utils import is_safe_owner, is_table_index, is_technical_owner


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
