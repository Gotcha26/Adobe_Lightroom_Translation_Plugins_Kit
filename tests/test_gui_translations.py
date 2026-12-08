import os

from gui import translations as T


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


FR = (
    "-- =====\n-- Plugin Localization - FR\n-- Total keys: 4\n-- =====\n\n"
    "-- Export\n"
    '"$$$/Test/Export/Title=Exporter"\n'
    "-- [NEW] à traduire\n"
    '"$$$/Test/Export/Progress=Uploading %1 of %2…"\n'
    '"$$$/Test/Dialog/OK=OK"\n'
    '"$$$/Test/Error/Net=Network error:\\n%s"\n'
)
EN = (
    "-- =====\n-- Plugin Localization - EN\n-- Total keys: 4\n-- =====\n\n"
    '"$$$/Test/Export/Title=Export"\n'
    '"$$$/Test/Export/Progress=Uploading %1 of %2…"\n'
    '"$$$/Test/Dialog/OK=OK"\n'
    '"$$$/Test/Error/Net=Network error:\\n%s"\n'
)


def _plugin(tmp_path):
    p = tmp_path / "p.lrplugin"
    p.mkdir()
    _write(p / "TranslatedStrings_en.txt", EN)
    _write(p / "TranslatedStrings_fr.txt", FR)
    return str(p)


def test_required_tokens_order_and_dedup():
    assert T.required_tokens("%1 of %2, %1 again\\n%s\\t") == ["%1", "%2", "\\n", "%s", "\\t"]


def test_missing_tokens_ignores_escaped_quote():
    assert T.missing_tokens('Say \\"hi\\" %s', "Dis bonjour %s") == []
    assert T.missing_tokens("Uploading %1 of %2", "Envoi de %1") == ["%2"]


def test_installed_languages_excludes_reference(tmp_path, isolated_config):
    assert T.installed_languages(_plugin(tmp_path)) == ["fr"]


def test_load_language_states(tmp_path, isolated_config):
    table = T.load_language(_plugin(tmp_path), "fr")
    states = {r.key: r.state for r in table.rows}
    assert states["$$$/Test/Export/Title"] == "ok"
    assert states["$$$/Test/Export/Progress"] == "todo"   # marqueur [NEW]
    assert states["$$$/Test/Dialog/OK"] == "ok"           # identique sans marqueur
    assert states["$$$/Test/Error/Net"] == "ok"
    assert (table.ok, table.total) == (3, 4)
    assert table.rows[1].tokens == ["%1", "%2"]
    assert table.version


REVIEW_FR = FR.replace('"$$$/Test/Export/Title=Exporter"',
                       '-- [NEEDS_REVIEW]\n"$$$/Test/Export/Title=Exporter"')


def test_needs_review_marker_gives_review_state(tmp_path, isolated_config):
    p = _plugin(tmp_path)
    _write(os.path.join(p, "TranslatedStrings_fr.txt"), REVIEW_FR)
    table = T.load_language(p, "fr")
    states = {r.key: r.state for r in table.rows}
    assert states["$$$/Test/Export/Title"] == "review"
    assert states["$$$/Test/Export/Progress"] == "todo"      # [NEW] reste à faire
    assert (table.ok, table.total) == (2, 4)                  # review ne compte pas ok


def test_review_requires_a_real_value(tmp_path, isolated_config):
    p = _plugin(tmp_path)
    text = REVIEW_FR.replace('Title=Exporter"', 'Title="').replace(
        '"$$$/Test/Dialog/OK=OK"', '-- [NEEDS_REVIEW]\n"$$$/Test/Dialog/OK=[EN] → OK"')
    _write(os.path.join(p, "TranslatedStrings_fr.txt"), text)
    states = {r.key: r.state for r in T.load_language(p, "fr").rows}
    assert states["$$$/Test/Export/Title"] == "todo"
    assert states["$$$/Test/Dialog/OK"] == "todo"


def test_saving_a_review_row_unchanged_makes_it_ok(tmp_path, isolated_config):
    p = _plugin(tmp_path)
    _write(os.path.join(p, "TranslatedStrings_fr.txt"), REVIEW_FR)
    table = T.load_language(p, "fr")
    T.save_language(p, "fr", {"$$$/Test/Export/Title": "Exporter"}, table.version)
    states = {r.key: r.state for r in T.load_language(p, "fr").rows}
    assert states["$$$/Test/Export/Title"] == "ok"


def test_load_crlf_file(tmp_path, isolated_config):
    p = _plugin(tmp_path)
    _write(os.path.join(p, "TranslatedStrings_fr.txt"), FR.replace("\n", "\r\n"))
    table = T.load_language(p, "fr")
    assert table.total == 4 and table.rows[1].state == "todo"
    res = T.save_language(p, "fr", {"$$$/Test/Dialog/OK": "Valider"}, table.version)
    with open(os.path.join(p, "TranslatedStrings_fr.txt"), "rb") as f:
        assert b"\r\r\n" not in f.read()
    assert res.saved == 1


def test_save_writes_backup_and_removes_marker(tmp_path, isolated_config):
    p = _plugin(tmp_path)
    table = T.load_language(p, "fr")
    res = T.save_language(p, "fr", {"$$$/Test/Export/Progress": "Envoi de %1 sur %2…"}, table.version)
    assert res.saved == 1 and res.errors == {}
    assert res.backup_dir and os.path.isfile(os.path.join(res.backup_dir, "TranslatedStrings_fr.txt.bak"))
    assert "Translator" in res.backup_dir and "backups" in res.backup_dir
    again = T.load_language(p, "fr")
    assert {r.key: r.state for r in again.rows}["$$$/Test/Export/Progress"] == "ok"
    text = open(os.path.join(p, "TranslatedStrings_fr.txt"), encoding="utf-8").read()
    assert "[NEW]" not in text and "-- Export" in text
    assert again.version != table.version and res.version == again.version


def test_save_refuses_missing_tokens_unless_forced(tmp_path, isolated_config):
    p = _plugin(tmp_path)
    v = T.load_language(p, "fr").version
    res = T.save_language(p, "fr", {"$$$/Test/Export/Progress": "Envoi"}, v)
    assert res.saved == 0 and res.errors == {"$$$/Test/Export/Progress": ["%1", "%2"]}
    res = T.save_language(p, "fr", {"$$$/Test/Export/Progress": "Envoi"}, v, force=["$$$/Test/Export/Progress"])
    assert res.saved == 1


def test_save_escapes_quotes(tmp_path, isolated_config):
    p = _plugin(tmp_path)
    v = T.load_language(p, "fr").version
    T.save_language(p, "fr", {"$$$/Test/Dialog/OK": 'Dites "salut"'}, v)
    text = open(os.path.join(p, "TranslatedStrings_fr.txt"), encoding="utf-8").read()
    assert '"$$$/Test/Dialog/OK=Dites \\"salut\\""' in text
    assert {r.key: r.value for r in T.load_language(p, "fr").rows}["$$$/Test/Dialog/OK"] == 'Dites "salut"'


def test_save_rejects_stale_version(tmp_path, isolated_config):
    import pytest
    p = _plugin(tmp_path)
    with pytest.raises(T.StaleVersion):
        T.save_language(p, "fr", {"$$$/Test/Dialog/OK": "Valider"}, "0:0")


def test_save_rejects_unknown_key(tmp_path, isolated_config):
    import pytest
    p = _plugin(tmp_path)
    v = T.load_language(p, "fr").version
    with pytest.raises(T.UnknownKey):
        T.save_language(p, "fr", {"$$$/Nope": "x"}, v)
