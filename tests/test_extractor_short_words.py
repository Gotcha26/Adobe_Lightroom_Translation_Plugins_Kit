"""Mots courts entre deux valeurs (`n .. " of " .. total`) : morceaux de phrase affichés, plus
courts que la longueur minimale. L'espace autour les distingue des valeurs techniques ("rb", "ok").
"""

import pytest

from tools.extractor.engine import LocalizableStringExtractor


def _extract(tmp_path, code, min_length=3):
    (tmp_path / "a.lua").write_text(code, encoding="utf-8")
    extractor = LocalizableStringExtractor(str(tmp_path), min_length=min_length)
    extractor.extract_all()
    return [e.original_text for e in extractor.extracted], [i.text for i in extractor.to_review], extractor


@pytest.mark.parametrize("code", [
    'LrDialogs.message(n .. " of " .. total)\n',
    'LrDialogs.message("Cloning images: " .. n ..\n    " of " .. total)\n',
    'scope:setCaption(n .. " of " .. total)\n',
])
def test_short_word_is_extracted_in_a_safe_context(tmp_path, code):
    extracted, _, extractor = _extract(tmp_path, code)
    assert " of " in extracted
    entry = next(e for e in extractor.extracted if e.original_text == " of ")
    assert (entry.base_text, entry.leading_spaces, entry.trailing_spaces) == ("of", 1, 1)


def test_short_word_is_to_review_elsewhere(tmp_path):
    _, pending, _ = _extract(tmp_path, 'local s = n .. " of " .. total\nreturn size .. " MB"\n')
    assert pending == [" of ", " MB"]


def test_kept_whatever_the_minimal_length(tmp_path):
    extracted, _, _ = _extract(tmp_path, 'LrDialogs.message(n .. " of " .. total .. "Done")\n', min_length=6)
    assert extracted == [" of "]


def test_short_technical_values_stay_ignored(tmp_path):
    extracted, pending, _ = _extract(tmp_path, '''local f = open(path, "rb")
local s = a .. "of" .. b
local t = a .. " - " .. b .. " %" .. c .. " 2 " .. d .. " x " .. e
LrDialogs.message(a .. ": " .. b .. "ok" .. c .. " x " .. d)
local u = join(list, " of ")
''')
    assert extracted == [] and pending == []
