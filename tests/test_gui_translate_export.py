"""
Nom du fichier : test_gui_translate_export.py

Description :
Aller-retour de traduction par une IA : lecture du contexte d'extraction (rôle, fichier,
ligne de code) en fusionnant les sessions, écriture du fichier TRANSLATE enrichi, et
relecture du fichier revenu.

Date : 2026-12-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr
"""

import os

from gui import actions, jobs, translate_export, translations


def _with_target_language(plugin_dir, code="fr"):
    """Plugin préparé plus une langue cible : `installed_languages` exclut la référence."""
    p = _prepared(plugin_dir)
    manager = jobs.JobManager()
    job = manager.wait(manager.start("addlang", actions.runner("addlang", p, {"lang": code})).id, 30)
    assert job.status == "done", job.error
    return p, code


def _table_and_keys(plugin_dir, lang):
    table = translations.load_language(plugin_dir, lang)
    return table, [row.key for row in table.rows]


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _prepared(plugin_dir):
    """Plugin préparé : une session Extractor d'avant la pose des clés existe."""
    for name in os.listdir(plugin_dir):
        if name.startswith("TranslatedStrings_"):
            os.remove(os.path.join(plugin_dir, name))
    manager = jobs.JobManager()
    job = manager.wait(manager.start("prepare", actions.runner("prepare", plugin_dir)).id, timeout=60)
    assert job.status == "done", job.error
    return plugin_dir


def test_context_is_empty_without_any_extractor_session(plugin_dir, isolated_config):
    assert translate_export.load_string_context(plugin_dir) == {}


def test_context_gives_role_and_source_line_after_prepare(plugin_dir, isolated_config):
    p = _prepared(plugin_dir)
    context = translate_export.load_string_context(p)
    assert context
    occurrence = next(iter(context.values()))[0]
    assert occurrence.file.endswith(".lua")
    assert occurrence.line > 0 and occurrence.role


def test_context_survives_an_extraction_made_after_preparation(plugin_dir, isolated_config):
    """replacements.json d'un plugin préparé exclut les clés déjà localisées (existing_loc) :
    la fusion des sessions doit conserver celles de la session d'avant la pose des clés."""
    p = _prepared(plugin_dir)
    before = translate_export.load_string_context(p)
    manager = jobs.JobManager()
    manager.wait(manager.start("autosync", actions.runner("autosync", p)).id, timeout=60)
    after = translate_export.load_string_context(p)
    assert before
    assert set(before) <= set(after)


def test_export_writes_machine_lines_and_context(plugin_dir, isolated_config):
    p, lang = _with_target_language(plugin_dir)
    _table, keys = _table_and_keys(p, lang)
    result = translate_export.write_export(p, lang, keys)
    assert result["rows"] == len(keys) and result["degraded"] is False
    text = _read(result["files"][0])
    assert "[KEY] " + keys[0] in text
    assert "# rôle :" in text and "# code :" in text


def test_export_is_invisible_to_the_cli_inject_flow(plugin_dir, isolated_config):
    """Un export aux cibles vides injecté par le CLI remplirait tout avec l'anglais."""
    from tools.translator.autosync import find_all_translate_files

    p, lang = _with_target_language(plugin_dir)
    _table, keys = _table_and_keys(p, lang)
    result = translate_export.write_export(p, lang, keys)
    assert find_all_translate_files(os.path.dirname(result["dir"])) == []


def test_export_emits_one_block_per_key_even_with_several_occurrences(plugin_dir, isolated_config):
    p, lang = _with_target_language(plugin_dir)
    _table, keys = _table_and_keys(p, lang)
    text = _read(translate_export.write_export(p, lang, keys)["files"][0])
    for key in keys:
        assert text.count("[KEY] " + key + "\n") == 1


def test_export_prefills_only_a_value_that_differs_from_the_reference(plugin_dir, isolated_config):
    p, lang = _with_target_language(plugin_dir)
    table, keys = _table_and_keys(p, lang)
    translations.save_language(p, lang, {keys[0]: "Déjà traduit"}, table.version)
    text = _read(translate_export.write_export(p, lang, [keys[0], keys[1]])["files"][0])
    assert "Déjà traduit" in text
    # La seconde clé vaut encore la référence : sa cible reste vide
    block = text.split("[KEY] " + keys[1])[1]
    assert block.splitlines()[2].strip().endswith("→")


def test_export_splits_into_parts(plugin_dir, isolated_config):
    p, lang = _with_target_language(plugin_dir)
    _table, keys = _table_and_keys(p, lang)
    result = translate_export.write_export(p, lang, keys, chunk=1)
    assert len(result["files"]) > 1
    assert all("[KEY] " in _read(f) for f in result["files"])
