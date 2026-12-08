"""Non-régression #17 : les backups conservent l'arborescence relative et sont restaurés en place."""

import os

from core import paths
from core.paths import backup_path_for
from tools.applicator.main import process_plugin_directory
from tools.extractor.main import run_extraction
from tools.toolbox import restore_backup


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_backup_path_for_keeps_relative_tree(tmp_path):
    plugin = str(tmp_path / "plug")
    result = backup_path_for(os.path.join(plugin, "ui", "Dialog.lua"), plugin, str(tmp_path / "bk"))
    assert result == os.path.join(str(tmp_path / "bk"), "ui", "Dialog.lua.bak")


def test_backup_path_for_root_file(tmp_path):
    plugin = str(tmp_path / "plug")
    result = backup_path_for(os.path.join(plugin, "Info.lua"), plugin, str(tmp_path / "bk"))
    assert result == os.path.join(str(tmp_path / "bk"), "Info.lua.bak")


def test_same_basename_backups_and_restore(plugin_dir, isolated_config):
    originals = {
        rel: _read(os.path.join(plugin_dir, rel))
        for rel in (os.path.join("ui", "Dialog.lua"), os.path.join("api", "Dialog.lua"))
    }

    run_extraction(plugin_dir, "", "$$$/Test", "en", [], 3, False, silent=True)
    success, _report = process_plugin_directory(plugin_dir, silent=True)
    assert success

    for rel in originals:
        assert _read(os.path.join(plugin_dir, rel)) != originals[rel]

    sessions = restore_backup.find_applicator_sessions(plugin_dir)
    assert sessions
    backup_dir = sessions[0][1]
    for rel, original in originals.items():
        assert _read(os.path.join(backup_dir, rel + ".bak")) == original

    pairs = restore_backup.find_backup_pairs_in_dir(backup_dir, plugin_dir)
    assert restore_backup.restore_files(pairs) == len(pairs)

    for rel, original in originals.items():
        assert _read(os.path.join(plugin_dir, rel)) == original
    assert not os.path.exists(os.path.join(plugin_dir, "Dialog.lua"))


def test_legacy_flat_backup_still_restores_at_root(tmp_path):
    plugin = tmp_path / "plug"
    backup = tmp_path / "bk"
    plugin.mkdir()
    backup.mkdir()
    (backup / "Info.lua.bak").write_text("x", encoding="utf-8")
    pairs = restore_backup.find_backup_pairs_in_dir(str(backup), str(plugin))
    assert pairs == [(os.path.join(str(plugin), "Info.lua"), os.path.join(str(backup), "Info.lua.bak"))]


def _write(path, text="x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _answers(monkeypatch, *answers):
    """Simule les saisies ; une saisie de trop (choix refusé en boucle) fait échouer le test."""
    remaining = list(answers)

    def fake_input(_prompt=""):
        assert remaining, "saisie inattendue : le choix précédent a été refusé"
        return remaining.pop(0)

    monkeypatch.setattr("builtins.input", fake_input)


def _plugin_with_session_and_fallback(tmp_path):
    plugin = str(tmp_path / "plug.lrplugin")
    _write(os.path.join(plugin, "ui", "Dialog.lua"), "modifié")
    session = os.path.join(paths.get_i18n_kit_path(plugin), "2_Applicator", "20260102_101010", "backups")
    _write(os.path.join(session, "Info.lua.bak"))
    fallback = paths.fallback_backup_dir(plugin)
    _write(os.path.join(fallback, "ui", "Dialog.lua.bak"), "original")
    return plugin, session, fallback


def test_restore_offers_fallback_backups(tmp_path):
    plugin, session, fallback = _plugin_with_session_and_fallback(tmp_path)

    sources = restore_backup.find_restore_sources(plugin)

    # Sessions Applicator d'abord, puis les sauvegardes de repli
    assert [folder for _label, folder in sources] == [session, fallback]
    assert sources[0][0] == "20260102_101010"
    assert sources[1][0] == "repli"


def test_restore_menu_selects_fallback_and_restores_in_place(tmp_path, monkeypatch, capsys):
    plugin, _session, fallback = _plugin_with_session_and_fallback(tmp_path)
    monkeypatch.setattr(restore_backup, "clear_screen", lambda: None)
    _answers(monkeypatch, "2")

    directory, backup_dir = restore_backup.interactive_menu(plugin)

    assert backup_dir == fallback
    out = capsys.readouterr().out
    assert "repli" in out
    assert "<plugin>/" + paths.get_i18n_dir() + "/backups" in out

    pairs = restore_backup.find_backup_pairs_in_dir(backup_dir, directory)
    assert restore_backup.restore_files(pairs) == 1
    assert _read(os.path.join(plugin, "ui", "Dialog.lua")) == "original"


def test_restore_menu_without_session_offers_fallback(tmp_path, monkeypatch):
    plugin = str(tmp_path / "plug.lrplugin")
    _write(os.path.join(plugin, "Info.lua"), "modifié")
    legacy = os.path.join(plugin, "backups")
    _write(os.path.join(legacy, "Info.lua.bak"), "original")
    monkeypatch.setattr(restore_backup, "clear_screen", lambda: None)
    _answers(monkeypatch, "")

    _directory, backup_dir = restore_backup.interactive_menu(plugin)

    assert backup_dir == legacy
