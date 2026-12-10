"""Motifs Lua jamais extraits ; textes contenant « .. » extraits comme les autres.

`:gsub("%s+$", "")` entouré de LOC casse le code dès qu'on le traduit ;
« Cloning Images... » restait en anglais.
"""

import pytest

from tests.test_extractor_positions import _texts


@pytest.mark.parametrize("source", [
    'x.statusMsg = name:gsub("%s+$", "")\n',
    'x.statusMsg = (tostring(a or b):gsub("%s+$", ""))\n',
    'x.title = string.match(name, "^Album (%d+)$")\n',
    "x.title = name:find('Some Marker', 1, true)\n",
    'for part in line.message:gmatch("[^,]+ end") do end\n',
])
def test_lua_patterns_are_not_extracted(tmp_path, source):
    assert _texts(tmp_path, source) == []


def test_text_around_a_pattern_is_still_extracted(tmp_path):
    source = 'x.title = "Album name" .. name:gsub("%s+$", "Trimmed value")\n'
    assert _texts(tmp_path, source) == ["Album name", "Trimmed value"]


@pytest.mark.parametrize("source, expected", [
    ('LrProgressScope { title = "Cloning Images..." }\n', ["Cloning Images"]),
    ("x.caption = 'Starting...'\n", ["Starting"]),
    ('x.title = "Wait.. almost done"\n', ["Wait.. almost done"]),
    ('x.title = "Folder name" .. "..." \n', ["Folder name"]),
    ('x.title = "../icons/Logo.png"\n', []),
    ('x.title = LOC "$$$/Test/UI/Wait=Wait..."\n', ["Wait..."]),
])
def test_strings_containing_two_dots(tmp_path, source, expected):
    # un LOC déjà posé est relevé deux fois (sans effet sur les fichiers)
    assert sorted(set(_texts(tmp_path, source))) == expected
