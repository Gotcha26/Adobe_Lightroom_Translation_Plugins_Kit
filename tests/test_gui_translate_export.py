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

import json
import os

from gui import actions, jobs, translate_export, translations
from tests.conftest import write_extractor_session as _session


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


def test_origins_keep_the_latest_session_that_mentions_the_key_in_each_file(plugin_dir, isolated_config):
    _session(plugin_dir, "20260101_000000", {
        "ui/Dialog.lua": [(10, "tooltip", "K")], "PWExport.lua": [(5, "title", "K")]})
    _session(plugin_dir, "20260102_000000", {"ui/Dialog.lua": [(12, "tooltip", "K")]})
    # Session postérieure à la pose des clés : ne mentionne plus K
    _session(plugin_dir, "20260103_000000", {"ui/Dialog.lua": [(3, "title", "OTHER")]})
    found = [(o.path, o.line) for o in translate_export.load_origins(plugin_dir)["K"]]
    assert found == [("PWExport.lua", 5), ("ui/Dialog.lua", 12)]


def test_origins_tell_apart_two_files_with_the_same_name(plugin_dir, isolated_config):
    _session(plugin_dir, "20260101_000000", {
        "ui\\Dialog.lua": [(4, "title", "K")], "api/Dialog.lua": [(7, "title", "K")]})
    found = [o.path for o in translate_export.load_origins(plugin_dir)["K"]]
    assert found == ["api/Dialog.lua", "ui/Dialog.lua"]


def test_a_malformed_session_is_skipped_without_hiding_the_good_one(plugin_dir, isolated_config):
    """Un `replacements.json` en JSON valide mais d'une autre forme ne doit ni lever
    d'exception (l'éditeur entier tomberait en 500) ni masquer les sessions saines."""
    _session(plugin_dir, "20260101_000000", {"ui/Dialog.lua": [(10, "title", "K")]})
    malformed = [
        ["not", "a", "dict"],
        {"files": {"a.lua": "oops"}},
        {"files": {"b.lua": {"replacements": "oops"}}},
        {"files": {"b.lua": {"replacements": ["oops", {"line_num": 3, "members": ["x"]}]}}},
        {"files": {"c.lua": {"replacements": [
            {"line_num": 4, "pattern": ["x"], "original_line": 7, "members": [{"loc_key": ["K"]}]}]}}},
    ]
    for index, data in enumerate(malformed, start=2):
        session = _session(plugin_dir, f"2026010{index}_000000", {})
        with open(os.path.join(session, "replacements.json"), "w", encoding="utf-8") as f:
            json.dump(data, f)
    assert [(o.path, o.line) for o in translate_export.load_origins(plugin_dir)["K"]] == [
        ("ui/Dialog.lua", 10)]
    assert [(o.path, o.line) for o in translate_export.load_string_context(plugin_dir)["K"]] == [
        ("ui/Dialog.lua", 10)]


def test_origins_payload_translates_known_roles_only(isolated_config):
    payload = translate_export.origins_payload([
        translate_export.Occurrence(file="a.lua", line=3, role="tooltip", path="ui/a.lua"),
        translate_export.Occurrence(file="a.lua", line=9, role="weird", path="ui/a.lua")])
    assert payload == [
        {"path": "ui/a.lua", "line": 3, "role": "tooltip", "role_label": "infobulle"},
        {"path": "ui/a.lua", "line": 9, "role": "weird", "role_label": ""}]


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


def test_read_export_omits_an_empty_target_but_keeps_one_equal_to_the_reference():
    """« OK » traduit par « OK » est une traduction légitime : elle ne doit pas être perdue."""
    text = (
        "# commentaire\n"
        "[KEY] $$$/T/A\n[EN]  OK\n[FR] → OK\n\n"
        "[KEY] $$$/T/B\n[EN]  Cancel\n[FR] → \n\n"
        "[KEY] $$$/T/C\n[EN]  Close\n[FR] → Fermer\n"
    )
    assert translate_export.read_export(text, "fr") == {"$$$/T/A": "OK", "$$$/T/C": "Fermer"}


def test_save_language_can_mark_what_it_writes(plugin_dir, isolated_config):
    from tools.translator.common import MARKER_NEEDS_REVIEW

    lang = translations.installed_languages(plugin_dir)[0]
    table = translations.load_language(plugin_dir, lang)
    key = table.rows[0].key
    translations.save_language(plugin_dir, lang, {key: "Valeur IA"}, table.version,
                               mark=MARKER_NEEDS_REVIEW)
    after = {row.key: row for row in translations.load_language(plugin_dir, lang).rows}
    assert after[key].value == "Valeur IA"
    assert after[key].state == "review"


def test_save_language_without_mark_clears_a_marker_left_by_an_import(plugin_dir, isolated_config):
    """Une valeur importée est à relire ; la valider dans l'éditeur retire le marqueur."""
    from tools.translator.common import MARKER_NEEDS_REVIEW

    lang = translations.installed_languages(plugin_dir)[0]
    table = translations.load_language(plugin_dir, lang)
    key = table.rows[0].key
    result = translations.save_language(plugin_dir, lang, {key: "Valeur IA"}, table.version,
                                        mark=MARKER_NEEDS_REVIEW)
    translations.save_language(plugin_dir, lang, {key: "Validée"}, result.version)
    after = {row.key: row for row in translations.load_language(plugin_dir, lang).rows}
    assert after[key].value == "Validée" and after[key].state == "ok"


def test_read_export_ignores_a_reference_marker_and_keeps_the_target():
    """Une IA qui mime la flèche sur la ligne de référence ne doit pas faire écrire l'anglais."""
    text = "[KEY] $$$/A\n[EN] → OK\n[FR] → D'accord\n"
    assert translate_export.read_export(text, "fr") == {"$$$/A": "D'accord"}


def test_read_export_ignores_a_marker_of_another_language():
    text = "[KEY] $$$/A\n[DE] → Einverstanden\n[FR] → D'accord\n"
    assert translate_export.read_export(text, "fr") == {"$$$/A": "D'accord"}


def test_read_export_accepts_an_indented_paste():
    """Un collage depuis un bloc de code est indenté : il ne doit pas être lu comme vide."""
    text = "  [KEY] $$$/A\n  [FR] → Fermer\n"
    assert translate_export.read_export(text, "fr") == {"$$$/A": "Fermer"}
    assert translate_export.count_entries(text) == 1


def test_read_export_accepts_a_byte_order_mark():
    """Bloc-notes et d'autres éditeurs Windows enregistrent « UTF-8 avec BOM »."""
    text = "\ufeff[KEY] $$$/A\n[FR] → Fermer\n"
    assert translate_export.read_export(text, "fr") == {"$$$/A": "Fermer"}
    assert translate_export.count_entries(text) == 1
