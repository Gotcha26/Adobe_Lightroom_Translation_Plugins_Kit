"""Les clés LOC déjà posées ne sont jamais reprises par une nouvelle chaîne.

Une clé réattribuée ferait afficher la traduction d'un texte à la place d'un autre.
"""

from tools.extractor.engine import LocalizableStringExtractor


def _keys(tmp_path, source):
    plugin = tmp_path / "test.lrplugin"
    plugin.mkdir()
    (plugin / "UI.lua").write_text(source, encoding="utf-8")
    extractor = LocalizableStringExtractor(str(plugin), prefix="$$$/Test")
    extractor.extract_all()
    return {e.base_text: e.suggested_key for e in extractor.extracted}


def test_new_string_never_takes_a_key_defined_further_down(tmp_path):
    source = (
        'f:static_text { title = "Album Summary!" }\n'
        'f:static_text { title = LOC "$$$/Test/UI/AlbumSummary=Album Summary" }\n'
    )
    keys = _keys(tmp_path, source)
    assert keys["Album Summary"] == "$$$/Test/UI/AlbumSummary"
    assert keys["Album Summary!"] == "$$$/Test/UI/AlbumSummary2"


def test_key_only_in_a_comment_is_not_reserved(tmp_path):
    source = (
        'f:static_text { title = "Album Summary!" }\n'
        '-- title = LOC "$$$/Test/UI/AlbumSummary=Album Summary"\n'
    )
    assert _keys(tmp_path, source) == {"Album Summary!": "$$$/Test/UI/AlbumSummary"}


def test_loc_with_parentheses_is_an_existing_key(tmp_path):
    source = 'x.title = LOC("$$$/Test/UI/Version=Version ^1", v)\n'
    assert _keys(tmp_path, source) == {"Version ^1": "$$$/Test/UI/Version"}
