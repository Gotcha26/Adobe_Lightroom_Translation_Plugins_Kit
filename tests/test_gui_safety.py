"""
Nom du fichier : test_gui_safety.py

Description :
Garde-fous de la GUI web issus de la revue finale : sauts de ligne de l'éditeur, dossier de
sauvegarde propre à chaque écriture, copie de sûreté de Restaurer, annulation de Préparer,
verrou des actions (analyse, configuration, arrêt), validation de la configuration, en-tête
Host, analyse à blanc sans effet, confinement de l'ouverture d'un dossier dans l'explorateur
du système et rechargement de la configuration du menu après la GUI.

Date : 2026-12-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr
"""

import glob
import http.client
import json
import os
import threading

import pytest

from gui import actions, jobs, translations
from tests.conftest import _call


def _unprepared(plugin_dir):
    for name in os.listdir(plugin_dir):
        if name.startswith("TranslatedStrings_"):
            os.remove(os.path.join(plugin_dir, name))
    return plugin_dir


def _read(path):
    with open(path, "rb") as f:
        return f.read()


def _plugin_files(plugin_dir):
    """Contenu (octets) de chaque .lua et TranslatedStrings_*.txt du plugin, hors dossier temporaire."""
    from core.paths import get_i18n_dir

    files = {}
    for root, dirs, names in os.walk(plugin_dir):
        dirs[:] = [d for d in dirs if d != get_i18n_dir()]
        for name in names:
            if name.endswith(".lua") or (name.startswith("TranslatedStrings_") and name.endswith(".txt")):
                path = os.path.join(root, name)
                files[os.path.relpath(path, plugin_dir)] = _read(path)
    return files


def _run(manager, name, plugin, params=None, timeout=120):
    job = manager.start(name, actions.runner(name, plugin, params))
    return manager.wait(job.id, timeout)


def _blocking_job(manager):
    """Lance un job qui tourne jusqu'à ce que l'événement retourné soit posé."""
    release = threading.Event()
    job = manager.start("test", lambda ctx: release.wait(30) and None)
    return job, release


# -- F1 : sauts de ligne saisis dans l'éditeur ---------------------------------

@pytest.mark.parametrize("typed", ["ligne1\nligne2", "ligne1\r\nligne2", "ligne1\rligne2"])
def test_save_turns_typed_newline_into_escape(plugin_dir, isolated_config, typed):
    table = translations.load_language(plugin_dir, "fr")
    key = table.rows[0].key
    result = translations.save_language(plugin_dir, "fr", {key: typed}, table.version)
    assert result.saved == 1 and result.errors == {}
    again = translations.load_language(plugin_dir, "fr")
    assert again.total == table.total == 3
    assert {r.key: r.value for r in again.rows}[key] == "ligne1\\nligne2"


def test_save_rejects_other_control_characters(plugin_dir, isolated_config):
    table = translations.load_language(plugin_dir, "fr")
    key = table.rows[0].key
    before = _read(table.path)
    with pytest.raises(translations.InvalidValue) as exc:
        translations.save_language(plugin_dir, "fr", {key: "a\x00b"}, table.version)
    assert key in str(exc.value)
    assert _read(table.path) == before


def test_api_save_control_character_is_400_naming_the_key(server, plugin_dir):
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    table = _call(server, "GET", "/api/translations/fr")[1]
    key = table["rows"][0]["key"]
    s, body, _h = _call(server, "POST", "/api/translations/fr",
                        {"version": table["version"], "changes": {key: "a\tb"}, "force": []})
    assert s == 400 and key in body["error"]


# -- lecture confinée d'un fichier Lua du plugin -------------------------------

def test_api_source_returns_the_file_text(server, plugin_dir):
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    with open(os.path.join(plugin_dir, "ui", "Dialog.lua"), encoding="utf-8", newline="") as f:
        expected = f.read()
    s, body, _h = _call(server, "GET", "/api/source?path=ui%2FDialog.lua")
    assert s == 200 and body["path"] == "ui/Dialog.lua" and body["text"] == expected


def test_api_source_refuses_a_path_leaving_the_plugin(server, plugin_dir):
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    with open(os.path.join(os.path.dirname(plugin_dir), "outside.lua"), "w") as f:
        f.write("x = 1\n")
    s, body, _h = _call(server, "GET", "/api/source?path=..%2Foutside.lua")
    assert s == 400 and body["error"]


def test_api_source_without_path_is_400(server, plugin_dir):
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    s, body, _h = _call(server, "GET", "/api/source")
    assert s == 400 and body["error"]


# -- F2 : un dossier de sauvegarde par enregistrement --------------------------

def test_two_saves_in_the_same_second_get_their_own_backup(plugin_dir, isolated_config, monkeypatch):
    from core import paths

    session = os.path.join(paths.get_i18n_kit_path(plugin_dir), "3_Translator", "20261208_120000")
    monkeypatch.setattr(paths, "get_translator_backup_dir", lambda p: os.path.join(session, "backups"))
    path = os.path.join(plugin_dir, "TranslatedStrings_fr.txt")
    original = _read(path)
    table = translations.load_language(plugin_dir, "fr")
    key = table.rows[0].key
    first = translations.save_language(plugin_dir, "fr", {key: "PREMIER"}, table.version)
    after_first = _read(path)
    table = translations.load_language(plugin_dir, "fr")
    second = translations.save_language(plugin_dir, "fr", {key: "SECOND"}, table.version)
    assert first.backup_dir != second.backup_dir
    assert os.path.basename(second.backup_dir) == "backups_2"
    assert _read(os.path.join(first.backup_dir, "TranslatedStrings_fr.txt.bak")) == original
    assert _read(os.path.join(second.backup_dir, "TranslatedStrings_fr.txt.bak")) == after_first


# -- F3 / F8 : copie de sûreté de Restaurer, annulation de Préparer ------------

def test_restore_takes_a_safety_copy_and_it_can_be_restored(plugin_dir, isolated_config):
    p = _unprepared(plugin_dir)
    original = _plugin_files(p)
    m = jobs.JobManager()
    assert _run(m, "prepare", p).status == "done"
    prepared = _read(os.path.join(p, "PWExport.lua"))
    source = actions.list_backup_sources(p)[0]["path"]
    job = _run(m, "restore", p, {"backup_dir": source})
    assert job.status == "done", job.error
    safety = job.summary["safety_backup_dir"]
    assert safety and safety != source
    assert _read(os.path.join(safety, "PWExport.lua.bak")) == prepared
    assert _read(os.path.join(p, "PWExport.lua")) == original["PWExport.lua"]
    # « Annuler (restaurer) » après la restauration : retour à l'état d'avant celle-ci
    back = _run(m, "restore", p, {"backup_dir": safety})
    assert back.status == "done", back.error
    assert _read(os.path.join(p, "PWExport.lua")) == prepared


def test_prepare_then_undo_returns_to_an_unprepared_plugin(plugin_dir, isolated_config):
    p = _unprepared(plugin_dir)
    original = _plugin_files(p)
    m = jobs.JobManager()
    job = _run(m, "prepare", p)
    assert job.status == "done", job.error
    assert job.summary["installed"] and os.path.isdir(job.summary["backup_dir"])
    params = {"backup_dir": job.summary["backup_dir"], "remove_installed": job.summary["installed"]}
    analysis = actions.analyze("restore", p, params)
    assert analysis["allowed"], analysis["reason"]
    assert any(job.summary["installed"][0] in line for line in analysis["lines"])
    undo = _run(m, "restore", p, params)
    assert undo.status == "done", undo.error
    assert undo.summary["removed"] == job.summary["installed"]
    assert not actions.is_prepared(p)
    assert _plugin_files(p) == original
    # la copie de sûreté garde aussi le fichier installé qui a été retiré
    safety = undo.summary["safety_backup_dir"]
    assert os.path.isfile(os.path.join(safety, job.summary["installed"][0] + ".bak"))


def test_safety_copy_of_a_subfolder_file_is_a_restore_source(plugin_dir, isolated_config, monkeypatch):
    from core import paths

    # Source : une sauvegarde Translator qui ne contient que ui/Dialog.lua (sous-dossier)
    session = os.path.join(paths.get_i18n_kit_path(plugin_dir), "3_Translator", "20261208_120000")
    monkeypatch.setattr(paths, "get_translator_backup_dir", lambda p: os.path.join(session, "backups"))
    target = os.path.join(plugin_dir, "ui", "Dialog.lua")
    original = _read(target)
    source = paths.fresh_backup_dir(plugin_dir)
    paths.backup_once(target, plugin_dir, source)
    with open(target, "ab") as f:
        f.write(b"\n-- modified\n")
    modified = _read(target)
    job = _run(jobs.JobManager(), "restore", plugin_dir, {"backup_dir": source})
    assert job.status == "done", job.error
    assert _read(target) == original
    safety = job.summary["safety_backup_dir"]
    assert os.listdir(safety) == ["ui"]  # aucun .bak à la racine de la copie de sûreté
    assert _read(os.path.join(safety, "ui", "Dialog.lua.bak")) == modified
    listed = [os.path.normcase(s["path"]) for s in actions.list_backup_sources(plugin_dir)]
    assert os.path.normcase(safety) in listed
    assert actions.analyze("restore", plugin_dir, {"backup_dir": safety})["allowed"]


@pytest.mark.parametrize("bad", [["../x.txt"], ["Info.lua"], "TranslatedStrings_en.txt", [3]])
def test_restore_refuses_invalid_remove_installed(plugin_dir, isolated_config, bad):
    p = _unprepared(plugin_dir)
    m = jobs.JobManager()
    job = _run(m, "prepare", p)
    params = {"backup_dir": job.summary["backup_dir"], "remove_installed": bad}
    assert actions.analyze("restore", p, params)["allowed"] is False
    with pytest.raises(actions.NotAllowed):
        actions.runner("restore", p, params)


def test_prepare_install_failure_names_the_backup(plugin_dir, isolated_config, monkeypatch):
    from tools.translator import install

    p = _unprepared(plugin_dir)
    monkeypatch.setattr(install, "install_translation_files", lambda plugin, session: (False, []))
    job = _run(jobs.JobManager(), "prepare", p)
    assert job.status == "failed"
    backup_dir = job.summary["backup_dir"]
    assert backup_dir and backup_dir in job.error
    assert glob.glob(os.path.join(backup_dir, "**", "*.lua.bak"), recursive=True)


# -- analyse à blanc sans effet -------------------------------------------------

@pytest.mark.parametrize("name,prepared", [("autosync", True), ("prepare", False)])
def test_dry_analysis_leaves_plugin_files_byte_identical(plugin_dir, isolated_config, name, prepared):
    p = plugin_dir if prepared else _unprepared(plugin_dir)
    before = _plugin_files(p)
    assert actions.analyze(name, p)["allowed"]
    assert _plugin_files(p) == before


# -- F5 : verrou des actions -----------------------------------------------------

def test_analyze_save_restore_config_and_quit_refused_while_a_job_runs(server, plugin_dir):
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    table = _call(server, "GET", "/api/translations/fr")[1]
    job, release = _blocking_job(server.jobs)
    try:
        assert _call(server, "POST", "/api/actions/autosync/analyze")[0] == 409
        assert _call(server, "POST", "/api/translations/fr",
                     {"version": table["version"], "changes": {table["rows"][0]["key"]: "x"},
                      "force": []})[0] == 409
        assert _call(server, "POST", "/api/translations/fr/restore",
                     {"backup_dir": plugin_dir})[0] == 409
        assert _call(server, "POST", "/api/config", {"prefix": "$$$/Busy"})[0] == 409
        s, body, _h = _call(server, "POST", "/api/quit", {})
        assert s == 409 and body["error"] == "Une action est en cours, attendez la fin"
    finally:
        release.set()
        server.jobs.wait(job.id, 5)
    assert _call(server, "GET", "/api/config")[1]["prefix"] != "$$$/Busy"


def test_run_prepare_on_prepared_plugin_is_409_without_session(server, plugin_dir):
    from core.paths import get_i18n_kit_path

    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    s, body, _h = _call(server, "POST", "/api/actions/prepare/run")
    assert s == 409 and body["error"]
    assert not os.path.exists(get_i18n_kit_path(plugin_dir))


def test_run_autosync_on_unprepared_plugin_is_refused(plugin_dir, isolated_config):
    with pytest.raises(actions.NotAllowed):
        actions.runner("autosync", _unprepared(plugin_dir))


def test_exclusive_raises_busy_while_a_job_runs():
    manager = jobs.JobManager()
    with manager.exclusive():
        with pytest.raises(jobs.Busy):
            manager.start("x", lambda ctx: None)
    job, release = _blocking_job(manager)
    with pytest.raises(jobs.Busy):
        with manager.exclusive():
            pass
    release.set()
    manager.wait(job.id, 5)
    with manager.exclusive():
        pass


# -- F6 : validation de la configuration -------------------------------------------

@pytest.mark.parametrize("body", [
    {"prefix": ""}, {"prefix": 3},
    {"lang": "fra"}, {"lang": "FR"}, {"lang": ""},
    {"temp_dir": ""}, {"temp_dir": "a/b"}, {"temp_dir": "a\\b"}, {"temp_dir": "c:x"}, {"temp_dir": "x*"},
    {"temp_dir": "x?"}, {"temp_dir": 'x"'}, {"temp_dir": "x<"}, {"temp_dir": "x|"}, {"temp_dir": ".."},
    {"auto_add_gitignore": "yes"}, {"ignore_log": 1},
    {"min_length": 0}, {"min_length": 51}, {"min_length": "3"}, {"min_length": True}, {"min_length": 2.5},
    {"exclude_files": ["ok.lua", ""]}, {"exclude_files": [1]}, {"exclude_files": 5},
])
def test_config_rejects_invalid_values(server, body):
    before = _call(server, "GET", "/api/config")[1]
    s, res, _h = _call(server, "POST", "/api/config", body)
    assert s == 400 and res["error"]
    assert _call(server, "GET", "/api/config")[1] == before


def test_config_applies_temp_dir_and_extractor_options(server):
    from core.paths import get_i18n_dir, set_i18n_dir

    previous = get_i18n_dir()
    try:
        s, _b, _h = _call(server, "POST", "/api/config", {
            "temp_dir": " __gui_tmp__ ", "exclude_files": " a.lua , ,b.lua ", "min_length": 5,
            "ignore_log": False, "lang": "de", "prefix": "$$$/X"})
        assert s == 200
        assert get_i18n_dir() == "__gui_tmp__"
        config = _call(server, "GET", "/api/config")[1]
        assert config["temp_dir"] == "__gui_tmp__"
        assert config["exclude_files"] == ["a.lua", "b.lua"]
        assert config["min_length"] == 5 and config["ignore_log"] is False
        assert _call(server, "POST", "/api/config", {"exclude_files": ["c.lua"]})[0] == 200
        assert _call(server, "GET", "/api/config")[1]["exclude_files"] == ["c.lua"]
    finally:
        set_i18n_dir(previous)


def test_config_defaults_for_extractor_options(server):
    config = _call(server, "GET", "/api/config")[1]
    assert config["exclude_files"] == [] and config["min_length"] == 3 and config["ignore_log"] is True


def test_extract_reads_ignore_log_from_config(plugin_dir, isolated_config, monkeypatch):
    from tools.extractor import main as extractor

    seen = {}

    def fake(**kwargs):
        seen.update(kwargs)
        raise RuntimeError("stop")

    monkeypatch.setattr(extractor, "run_extraction", fake)
    with pytest.raises(RuntimeError):
        actions._extract(plugin_dir)
    assert seen["ignore_log"] is True
    with open(os.path.join(isolated_config, "config.local.json"), "w", encoding="utf-8") as f:
        json.dump({"ignore_log": False, "min_length": 7, "exclude_files": ["x.lua"]}, f)
    with pytest.raises(RuntimeError):
        actions._extract(plugin_dir)
    assert seen["ignore_log"] is False and seen["min_length"] == 7 and seen["exclude_files"] == ["x.lua"]


# -- en-tête Host ----------------------------------------------------------------------

@pytest.mark.parametrize("host", ["evil.test", "evil.test:{port}", "127.0.0.1:1", ""])
def test_foreign_host_header_is_403(server, host):
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
    try:
        conn.putrequest("GET", "/api/state", skip_host=True)
        if host:
            conn.putheader("Host", host.format(port=server.port))
        conn.putheader("X-LRTK-Key", server.token)
        conn.endheaders()
        assert conn.getresponse().status == 403
    finally:
        conn.close()


def _prepared_for_revert(plugin_dir):
    """Plugin préparé : une session Applicator existe, donc `revert` atteint la validation."""
    _unprepared(plugin_dir)
    manager = jobs.JobManager()
    job = manager.wait(manager.start("prepare", actions.runner("prepare", plugin_dir)).id, timeout=60)
    assert job.status == "done", job.error
    return plugin_dir


@pytest.mark.parametrize("bad, message", [
    (["../TranslatedStrings_en.txt"], "non retirable"),
    (["sub/TranslatedStrings_en.txt"], "non retirable"),
    (["Info.lua"], "non retirable"),
    (["TranslatedStrings_zz.txt"], "non retirable"),
    ([42], "non retirable"),
    ("TranslatedStrings_en.txt", "Requête invalide"),
])
def test_revert_refuses_invalid_remove_langs(plugin_dir, isolated_config, bad, message):
    p = _prepared_for_revert(plugin_dir)
    with pytest.raises(actions.NotAllowed, match=message):
        actions.runner("revert", p, {"remove_langs": bad})


def test_revert_accepts_a_language_file_of_the_plugin_root(plugin_dir, isolated_config):
    """Contrôle du test ci-dessus : sur le même plugin, un nom valide passe la validation."""
    p = _prepared_for_revert(plugin_dir)
    name = actions.language_files(p)[0]["name"]
    assert callable(actions.runner("revert", p, {"remove_langs": [name]}))


def _no_real_opening(monkeypatch):
    """Remplace l'ouverture système par un enregistrement des chemins demandés."""
    from gui import api as gui_api

    opened = []
    monkeypatch.setattr(gui_api, "open_in_file_manager", opened.append)
    return opened


def test_open_accepts_a_folder_of_the_plugin_temp_dir(server, plugin_dir, monkeypatch):
    from core.paths import get_i18n_kit_path

    opened = _no_real_opening(monkeypatch)
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    target = os.path.join(get_i18n_kit_path(plugin_dir), "2_Applicator", "20260101_000000")
    os.makedirs(target)
    status, body, _h = _call(server, "POST", "/api/open", {"path": target})
    assert status == 200 and body == {"ok": True}
    assert opened == [os.path.realpath(target)]


@pytest.mark.parametrize("outside", ["plugin", "parent", "traversal", "missing"])
def test_open_refuses_anything_outside_the_plugin_temp_dir(server, plugin_dir, monkeypatch, outside):
    from core.paths import get_i18n_kit_path

    opened = _no_real_opening(monkeypatch)
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    kit = get_i18n_kit_path(plugin_dir)
    os.makedirs(kit, exist_ok=True)
    path = {
        "plugin": plugin_dir,
        "parent": os.path.dirname(plugin_dir),
        "traversal": os.path.join(kit, "..", ".."),
        "missing": os.path.join(kit, "jamais_cree"),
    }[outside]
    status, body, _h = _call(server, "POST", "/api/open", {"path": path})
    assert status == 400 and body["error"] == "Dossier introuvable"
    assert opened == []


def test_open_without_a_path_is_refused(server, plugin_dir, monkeypatch):
    opened = _no_real_opening(monkeypatch)
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    assert _call(server, "POST", "/api/open", {})[0] == 400
    assert opened == []


def test_localhost_host_header_is_accepted(server):
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
    try:
        conn.putrequest("GET", "/api/state", skip_host=True)
        conn.putheader("Host", f"localhost:{server.port}")
        conn.putheader("X-LRTK-Key", server.token)
        conn.endheaders()
        assert conn.getresponse().status == 200
    finally:
        conn.close()

