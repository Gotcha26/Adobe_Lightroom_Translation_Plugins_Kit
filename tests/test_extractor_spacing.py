"""Le remplacement d'un texte doit afficher exactement le texte d'origine, espaces compris.

Défaut corrigé : « "Serveur - " .. nom » devenait « LOC "…=Serveur" .. " -" .. nom », la valeur
était collée au tiret.
"""

import os
import re

import pytest

from tools.applicator.main import process_plugin_directory
from tools.extractor.engine import LocalizableStringExtractor
from tools.extractor.main import run_extraction
from tools.extractor.utils import all_quoted_literals, build_loc_call, unescape_lua_string


def _displayed(code):
    """Texte affiché par une concaténation de littéraux et de LOC (valeur par défaut)."""
    parts = [unescape_lua_string(text) for text, _start, _end in all_quoted_literals(code)]
    return "".join(re.sub(r"^\$\$\$/[^=]+=", "", part) for part in parts)


@pytest.mark.parametrize("text", [
    "Server unreachable - ", "Server unreachable -", "Server unreachable -  ", "Loading images... ",
    "Loading images...", "  Loading images...  ", " more - ", "Server unreachable ", "Album: ",
    "Wait... - ", "Line one\\n", "Done - \\n",
])
@pytest.mark.parametrize("code", [
    'LrDialogs.message("{}" .. name)\n',                       # ligne simple
    'LrDialogs.message("Title here",\n    "{}" .. name)\n',    # bloc sur plusieurs lignes
    'synopsis = "{}" .. name\n',                               # classement par propriétaire
])
def test_replacement_displays_the_same_text(tmp_path, text, code):
    (tmp_path / "a.lua").write_text(code.format(text), encoding="utf-8")
    extractor = LocalizableStringExtractor(str(tmp_path))
    extractor.extract_all()
    entry = next(e for e in extractor.extracted if e.original_text == text)
    loc = build_loc_call(entry.suggested_key, entry.base_text, entry.leading_spaces,
                         entry.trailing_spaces, entry.suffix)
    assert _displayed(loc) == unescape_lua_string(text)


def test_dash_keeps_one_key_for_the_same_sentence(tmp_path):
    (tmp_path / "a.lua").write_text('LrDialogs.message("Not sent - " .. a)\nLrDialogs.message("Not sent")\n',
                                    encoding="utf-8")
    extractor = LocalizableStringExtractor(str(tmp_path))
    extractor.extract_all()
    assert [e.base_text for e in extractor.extracted] == ["Not sent", "Not sent"]
    assert len({e.suggested_key for e in extractor.extracted}) == 1
    assert extractor.extracted[0].suffix == " - "


def test_space_after_the_dash_reaches_the_lua_file(plugin_dir, isolated_config):
    path = os.path.join(plugin_dir, "Net.lua")
    with open(path, "w", encoding="utf-8") as f:
        f.write('LrDialogs.message("Server unreachable - " .. name)\n')
    run_extraction(plugin_dir, "", "$$$/Test", "en", [], 3, False, silent=True)
    process_plugin_directory(plugin_dir, dry_run=False, create_backup=False, silent=True)
    with open(path, encoding="utf-8") as f:
        assert '=Server unreachable" .. " - " .. name)' in f.read()
