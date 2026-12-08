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

from gui import actions, jobs, translate_export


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
