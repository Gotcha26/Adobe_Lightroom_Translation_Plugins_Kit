import os
from gui import actions, jobs

def _unprepared(plugin_dir):
    for n in os.listdir(plugin_dir):
        if n.startswith("TranslatedStrings_"):
            os.remove(os.path.join(plugin_dir, n))
    return plugin_dir

def test_is_prepared(plugin_dir):
    assert actions.is_prepared(plugin_dir)
    assert not actions.is_prepared(_unprepared(plugin_dir))

def test_prepare_refused_on_prepared_plugin(plugin_dir, isolated_config):
    res = actions.analyze("prepare", plugin_dir)
    assert res["allowed"] is False and res["reason"]

def test_prepare_analyze_leaves_no_session(plugin_dir, isolated_config):
    p = _unprepared(plugin_dir)
    res = actions.analyze("prepare", p)
    assert res["allowed"] and res["details"]["files"]
    assert any("LOC" in line for line in res["lines"])
    assert not os.path.isdir(os.path.join(p, "__i18n_tmp__")) or not os.listdir(os.path.join(p, "__i18n_tmp__"))

def test_prepare_run_installs_reference(plugin_dir, isolated_config):
    p = _unprepared(plugin_dir)
    m = jobs.JobManager()
    job = m.wait(m.start("prepare", actions.runner("prepare", p)).id, timeout=60)
    assert job.status == "done", job.error
    assert [s["label"] for s in job.steps] == ["Extraction", "Pose des clés LOC",
                                               "Installation du fichier de langue de référence", "Rapport"]
    assert os.path.isfile(os.path.join(p, "TranslatedStrings_en.txt"))
    assert job.summary["replacements"] > 0 and os.path.isdir(job.summary["report_dir"])

def test_autosync_analyze_counts(plugin_dir, isolated_config):
    res = actions.analyze("autosync", plugin_dir)
    assert res["allowed"] and len(res["lines"]) == 4
    assert isinstance(res["details"]["added"], list)

def test_autosync_run_reports_todo_per_language(plugin_dir, isolated_config):
    m = jobs.JobManager()
    job = m.wait(m.start("autosync", actions.runner("autosync", plugin_dir)).id, timeout=120)
    assert job.status == "done", job.error
    assert "fr" in job.summary["todo"] and job.summary["errors"] == []

def test_unknown_action():
    import pytest
    with pytest.raises(actions.UnknownAction):
        actions.analyze("nope", ".")

def test_restore_after_prepare(plugin_dir, isolated_config):
    p = _unprepared(plugin_dir)
    before = open(os.path.join(p, "PWExport.lua"), encoding="utf-8").read()
    m = jobs.JobManager()
    m.wait(m.start("prepare", actions.runner("prepare", p)).id, timeout=60)
    assert open(os.path.join(p, "PWExport.lua"), encoding="utf-8").read() != before
    sources = actions.list_backup_sources(p)
    assert sources and sources[0]["files"] > 0
    res = actions.analyze("restore", p, {"backup_dir": sources[0]["path"]})
    assert res["allowed"] and "PWExport.lua" in " ".join(res["details"]["files"])
    job = m.wait(m.start("restore", actions.runner("restore", p, {"backup_dir": sources[0]["path"]})).id, 30)
    assert job.status == "done" and open(os.path.join(p, "PWExport.lua"), encoding="utf-8").read() == before

def _translator_save(p):
    """Sauvegarde une valeur en français via l'éditeur ; retourne (résultat, contenu avant)."""
    from gui import translations
    path = os.path.join(p, "TranslatedStrings_fr.txt")
    before = open(path, encoding="utf-8").read()
    table = translations.load_language(p, "fr")
    result = translations.save_language(p, "fr", {table.rows[0].key: "Bonjour"}, table.version)
    return result, before

def test_revert_after_prepare_and_autosync_restores_the_original_lua(plugin_dir, isolated_config):
    p = _unprepared(plugin_dir)
    before = open(os.path.join(p, "PWExport.lua"), encoding="utf-8").read()
    m = jobs.JobManager()
    m.wait(m.start("prepare", actions.runner("prepare", p)).id, timeout=60)
    m.wait(m.start("autosync", actions.runner("autosync", p)).id, timeout=60)
    langs = [f["name"] for f in actions.language_files(p)]
    params = {"remove_langs": langs}
    res = actions.analyze("revert", p, params)
    assert res["allowed"] and "PWExport.lua" in " ".join(res["details"]["files"])
    job = m.wait(m.start("revert", actions.runner("revert", p, params)).id, 60)
    assert job.status == "done", job.error
    assert open(os.path.join(p, "PWExport.lua"), encoding="utf-8").read() == before
    assert not actions.is_prepared(p)

def _revert_lines(p, params=None):
    return " ".join(actions.analyze("revert", p, params or {"remove_langs": []})["lines"])

def test_revert_warns_about_undated_backups_only_when_there_are_some(plugin_dir, isolated_config):
    import shutil
    p = _unprepared(plugin_dir)
    m = jobs.JobManager()
    m.wait(m.start("prepare", actions.runner("prepare", p)).id, timeout=60)
    # Une sauvegarde de l'éditeur de traductions est datée : elle ne doit rien déclencher
    translator = os.path.join(p, "__i18n_tmp__", "3_Translator", "20260101_000000", "backups")
    os.makedirs(translator, exist_ok=True)
    shutil.copy2(os.path.join(p, "Info.lua"), os.path.join(translator, "Info.lua.bak"))
    assert "sans date" not in _revert_lines(p)
    # Un dossier de repli hors session, lui, n'a pas d'horodatage
    undated = os.path.join(p, "__i18n_tmp__", "backups")
    os.makedirs(undated, exist_ok=True)
    shutil.copy2(os.path.join(p, "Info.lua"), os.path.join(undated, "Info.lua.bak"))
    assert "sans date" in _revert_lines(p)

def test_revert_warns_when_a_language_file_is_kept(plugin_dir, isolated_config):
    p = _unprepared(plugin_dir)
    m = jobs.JobManager()
    m.wait(m.start("prepare", actions.runner("prepare", p)).id, timeout=60)
    names = [f["name"] for f in actions.language_files(p)]
    assert "encore vu comme préparé" in _revert_lines(p, {"remove_langs": []})
    assert "encore vu comme préparé" not in _revert_lines(p, {"remove_langs": names})

def test_revert_refused_without_applicator_session(plugin_dir, isolated_config):
    res = actions.analyze("revert", _unprepared(plugin_dir), {"remove_langs": []})
    assert res["allowed"] is False and res["reason"]

def test_revert_keeps_a_language_file_without_the_kit_header(plugin_dir, isolated_config):
    p = _unprepared(plugin_dir)
    m = jobs.JobManager()
    m.wait(m.start("prepare", actions.runner("prepare", p)).id, timeout=60)
    # Écrit après la préparation : un TranslatedStrings_*.txt présent avant rendrait
    # is_prepared vrai et ferait refuser « Préparer »
    hand = os.path.join(p, "TranslatedStrings_it.txt")
    open(hand, "w", encoding="utf-8").write('"$$$/Test/Key=Ciao"\n')
    files = {f["name"]: f["generated"] for f in actions.language_files(p)}
    assert files["TranslatedStrings_it.txt"] is False
    assert any(generated for name, generated in files.items() if name != "TranslatedStrings_it.txt")
    signed = [name for name, generated in files.items() if generated]
    job = m.wait(m.start("revert", actions.runner("revert", p, {"remove_langs": signed})).id, 60)
    assert job.status == "done", job.error
    assert os.path.isfile(hand)

def test_revert_is_itself_undoable(plugin_dir, isolated_config):
    p = _unprepared(plugin_dir)
    m = jobs.JobManager()
    m.wait(m.start("prepare", actions.runner("prepare", p)).id, timeout=60)
    prepared = open(os.path.join(p, "PWExport.lua"), encoding="utf-8").read()
    langs = [f["name"] for f in actions.language_files(p)]
    job = m.wait(m.start("revert", actions.runner("revert", p, {"remove_langs": langs})).id, 60)
    safety = job.summary["safety_backup_dir"]
    assert safety
    undo = m.wait(m.start("restore", actions.runner("restore", p, {"backup_dir": safety})).id, 60)
    assert undo.status == "done", undo.error
    assert open(os.path.join(p, "PWExport.lua"), encoding="utf-8").read() == prepared

def test_list_backup_sources_includes_translator_saves(plugin_dir, isolated_config):
    result, _before = _translator_save(plugin_dir)
    assert result.backup_dir
    found = [s for s in actions.list_backup_sources(plugin_dir) if s["path"] == result.backup_dir]
    assert len(found) == 1 and found[0]["files"] == 1

def test_translator_backup_suffix_labels(plugin_dir, isolated_config):
    import shutil
    result, _before = _translator_save(plugin_dir)
    session = os.path.dirname(result.backup_dir)
    bak = os.path.join(result.backup_dir, "TranslatedStrings_fr.txt.bak")
    for leaf in ("backups_1", "backups_2"):
        os.makedirs(os.path.join(session, leaf))
        shutil.copy(bak, os.path.join(session, leaf, "TranslatedStrings_fr.txt.bak"))
    by_leaf = {os.path.basename(s["path"]): s for s in actions.list_backup_sources(plugin_dir)
               if os.path.dirname(s["path"]) == session}
    assert set(by_leaf) == {"backups", "backups_1", "backups_2"}
    assert by_leaf["backups_1"]["label"] != by_leaf["backups"]["label"]
    assert by_leaf["backups_1"]["label"].endswith(" (1)")
    assert by_leaf["backups_2"]["label"].endswith(" (2)")
    assert by_leaf["backups_2"]["date"][:4].isdigit() and by_leaf["backups_2"]["date"][4] == "-"
    assert by_leaf["backups_2"]["date"].endswith(" (2)")

def test_restore_translator_save_round_trip(plugin_dir, isolated_config):
    result, before = _translator_save(plugin_dir)
    path = os.path.join(plugin_dir, "TranslatedStrings_fr.txt")
    assert open(path, encoding="utf-8").read() != before
    params = {"backup_dir": result.backup_dir}
    res = actions.analyze("restore", plugin_dir, params)
    assert res["allowed"] and res["details"]["files"] == ["TranslatedStrings_fr.txt"]
    m = jobs.JobManager()
    job = m.wait(m.start("restore", actions.runner("restore", plugin_dir, params)).id, 30)
    assert job.status == "done" and open(path, encoding="utf-8").read() == before

def test_restore_refuses_unknown_backup_dir(plugin_dir, isolated_config):
    import pytest
    assert actions.analyze("restore", plugin_dir, {"backup_dir": plugin_dir + "/nope"})["allowed"] is False
    assert actions.analyze("restore", plugin_dir)["allowed"] is False
    with pytest.raises(actions.NotAllowed):
        actions.runner("restore", plugin_dir, {"backup_dir": plugin_dir + "/nope"})

def test_delete_temp_removes_folder(plugin_dir, isolated_config):
    tmp = os.path.join(plugin_dir, "__i18n_tmp__", "x"); os.makedirs(tmp)
    res = actions.analyze("delete_temp", plugin_dir)
    assert res["allowed"] and "__i18n_tmp__" in res["lines"][0]
    m = jobs.JobManager()
    job = m.wait(m.start("delete_temp", actions.runner("delete_temp", plugin_dir)).id, 30)
    assert job.status == "done" and not os.path.isdir(os.path.join(plugin_dir, "__i18n_tmp__"))
    assert actions.analyze("delete_temp", plugin_dir)["allowed"] is False

def test_addlang_refuses_installed_and_adds_new(plugin_dir, isolated_config):
    assert actions.analyze("addlang", plugin_dir, {"lang": "fr"})["allowed"] is False
    assert actions.analyze("addlang", plugin_dir, {"lang": "zz!"})["allowed"] is False
    m = jobs.JobManager()
    job = m.wait(m.start("addlang", actions.runner("addlang", plugin_dir, {"lang": "de"})).id, 30)
    assert job.status == "done" and os.path.isfile(os.path.join(plugin_dir, "TranslatedStrings_de.txt"))

def test_addlang_marks_every_key_to_translate(plugin_dir, isolated_config):
    from gui import translations
    m = jobs.JobManager()
    job = m.wait(m.start("addlang", actions.runner("addlang", plugin_dir, {"lang": "de"})).id, 30)
    assert job.status == "done", job.error
    table = translations.load_language(plugin_dir, "de")
    assert table.total > 0
    assert table.ok == 0
    assert all(row.state == "todo" for row in table.rows)

def test_compare_versions_writes_report(plugin_dir, isolated_config):
    en = os.path.join(plugin_dir, "TranslatedStrings_en.txt")
    m = jobs.JobManager()
    job = m.wait(m.start("compare_versions", actions.runner("compare_versions", plugin_dir, {"old": en, "new": en})).id, 30)
    assert job.status == "done" and os.path.isdir(job.summary["report_dir"])

def test_addlang_refuses_case_variant_file(plugin_dir, isolated_config):
    import pytest
    with open(os.path.join(plugin_dir, "TranslatedStrings_DE.txt"), "w", encoding="utf-8") as f:
        f.write("")
    assert actions.analyze("addlang", plugin_dir, {"lang": "de"})["allowed"] is False
    with pytest.raises(actions.NotAllowed):
        actions.runner("addlang", plugin_dir, {"lang": "de"})

def test_delete_temp_refuses_empty_plugin_path(isolated_config):
    import pytest
    assert actions.analyze("delete_temp", "")["allowed"] is False
    with pytest.raises(actions.NotAllowed):
        actions.runner("delete_temp", "")

def test_delete_temp_refuses_symlink(plugin_dir, isolated_config, tmp_path):
    import pytest
    target = tmp_path / "elsewhere"
    target.mkdir()
    try:
        os.symlink(str(target), os.path.join(plugin_dir, "__i18n_tmp__"), target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink indisponible")
    assert actions.analyze("delete_temp", plugin_dir)["allowed"] is False
    with pytest.raises(actions.NotAllowed):
        actions.runner("delete_temp", plugin_dir)
    assert target.is_dir()

def test_compare_langs_writes_report(plugin_dir, isolated_config):
    m = jobs.JobManager()
    params = {"lang1": "en", "lang2": "fr"}
    assert actions.analyze("compare_langs", plugin_dir, params)["allowed"]
    job = m.wait(m.start("compare_langs", actions.runner("compare_langs", plugin_dir, params)).id, 30)
    assert job.status == "done", job.error
    assert os.path.isdir(job.summary["report_dir"])

def _plugin_files(p):
    found = {}
    for folder, _dirs, names in os.walk(p):
        if "__i18n_tmp__" in folder:
            continue
        for name in names:
            path = os.path.join(folder, name)
            with open(path, "rb") as f:
                found[os.path.relpath(path, p)] = f.read()
    return found

def test_autosync_publishes_its_own_backup_which_undoes_everything(plugin_dir, isolated_config):
    with open(os.path.join(plugin_dir, "New.lua"), "w", encoding="utf-8") as f:
        f.write('LrDialogs.message("Brand new dialog text")\n')
    before = _plugin_files(plugin_dir)
    m = jobs.JobManager()
    job = m.wait(m.start("autosync", actions.runner("autosync", plugin_dir)).id, timeout=120)
    assert job.status == "done", job.error
    assert _plugin_files(plugin_dir) != before
    params = {"backup_dir": job.summary["backup_dir"]}
    job = m.wait(m.start("restore", actions.runner("restore", plugin_dir, params)).id, timeout=60)
    assert job.status == "done", job.error
    assert _plugin_files(plugin_dir) == before
