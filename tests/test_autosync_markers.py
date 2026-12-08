"""AUTOSYNC conserve les marqueurs d'état ; seuls les [NEW] périmés sont retirés (#49)."""

import os

import pytest

from tools.translator.autosync import drop_stale_new_markers
from tools.translator.common import MARKER_NEEDS_REVIEW, MARKER_NEW

NEW = MARKER_NEW + " À traduire"
REVIEW = MARKER_NEEDS_REVIEW + " Texte de référence modifié"


def _write(tmp_path, lines):
    path = tmp_path / "TranslatedStrings_fr.txt"
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    return path


# =============================================================================
# NETTOYAGE CIBLÉ
# =============================================================================

def test_drops_new_marker_above_translated_value(tmp_path):
    path = _write(tmp_path, ["-- Export", NEW, '"$$$/A=Bonjour"'])
    assert drop_stale_new_markers(str(path), {"$$$/A": "Hello"}) == 1
    assert path.read_text(encoding="utf-8").splitlines() == ["-- Export", '"$$$/A=Bonjour"']


def test_keeps_new_marker_when_value_equals_reference(tmp_path):
    path = _write(tmp_path, [NEW, '"$$$/A=Piwigo"'])
    before = path.read_bytes()
    assert drop_stale_new_markers(str(path), {"$$$/A": "Piwigo"}) == 0
    assert path.read_bytes() == before


def test_keeps_new_marker_on_prefixed_or_empty_value(tmp_path):
    path = _write(tmp_path, [NEW, '"$$$/A=[FR] → Hello"', NEW, '"$$$/B="'])
    before = path.read_bytes()
    assert drop_stale_new_markers(str(path), {"$$$/A": "Hello", "$$$/B": "World"}) == 0
    assert path.read_bytes() == before


def test_keeps_new_marker_for_key_missing_from_reference(tmp_path):
    path = _write(tmp_path, [NEW, '"$$$/A=Bonjour"'])
    before = path.read_bytes()
    assert drop_stale_new_markers(str(path), {}) == 0
    assert path.read_bytes() == before


def test_never_drops_needs_review(tmp_path):
    path = _write(tmp_path, [REVIEW, '"$$$/A=Bonjour"'])
    before = path.read_bytes()
    assert drop_stale_new_markers(str(path), {"$$$/A": "Hello"}) == 0
    assert path.read_bytes() == before


def test_marker_not_directly_above_a_key_is_kept(tmp_path):
    path = _write(tmp_path, [NEW, "", '"$$$/A=Bonjour"', NEW, "-- note", '"$$$/B=Monde"'])
    before = path.read_bytes()
    assert drop_stale_new_markers(str(path), {"$$$/A": "Hello", "$$$/B": "World"}) == 0
    assert path.read_bytes() == before


def test_unchanged_file_is_not_rewritten(tmp_path):
    path = _write(tmp_path, [NEW, '"$$$/A=Hello"'])
    os.utime(path, ns=(1_000_000_000, 1_000_000_000))
    drop_stale_new_markers(str(path), {"$$$/A": "Hello"})
    assert os.stat(path).st_mtime_ns == 1_000_000_000


def test_gui_uses_the_shared_translated_value_rule():
    import gui.translations as gui_translations
    from tools.translator import common

    assert gui_translations.TRANSLATE_PREFIX_RE is common.TRANSLATE_PREFIX_RE
    assert common.is_translated_value("Bonjour", "Hello") is True
    assert common.is_translated_value("Hello", "Hello") is False
    assert common.is_translated_value("", "Hello") is False
    assert common.is_translated_value("[FR] → Hello", "Hello") is False
    assert common.is_translated_value("Bonjour", None) is False


# =============================================================================
# INJECT SEUL : pose le [NEW] d'une clé nouvelle restée en anglais, puis le retire
# =============================================================================

def _inject(tmp_path, target_value):
    import json

    from tools.translator.config_loader import get_update_filename
    from tools.translator.inject import run_inject

    (tmp_path / get_update_filename()).write_text(
        json.dumps({"added": {"$$$/T/A": "Hello"}, "changed": {}, "deleted": []}), encoding="utf-8")
    translate = tmp_path / "TRANSLATE_fr.txt"
    translate.write_text(f"[KEY] $$$/T/A\n[EN]  Hello\n[FR] → {target_value}\n", encoding="utf-8")
    target = tmp_path / "TranslatedStrings_fr.txt"
    run_inject(str(translate), str(target), update_dir=str(tmp_path), create_backup=False)
    return target.read_text(encoding="utf-8").splitlines()


def _has_new_marker(lines):
    return any(line.startswith(MARKER_NEW) for line in lines)


def test_inject_marks_new_key_left_in_english(isolated_config, tmp_path):
    assert _has_new_marker(_inject(tmp_path, ""))


def test_inject_translated_new_key_gets_no_marker(isolated_config, tmp_path):
    assert not _has_new_marker(_inject(tmp_path, "Bonjour"))


def test_inject_drops_its_own_new_marker_once_translated(isolated_config, tmp_path):
    assert _has_new_marker(_inject(tmp_path, ""))
    lines = _inject(tmp_path, "Bonjour")
    assert '"$$$/T/A=Bonjour"' in lines
    assert not _has_new_marker(lines)


# =============================================================================
# AUTOSYNC DE BOUT EN BOUT : l'état lu par la GUI survit à « Mettre à jour »
# =============================================================================

EXISTING = '"$$$/Test/Export/Existing=Libellé existant"'


def _autosync(plugin_dir):
    from tools.translator.autosync import run_autosync

    results = run_autosync(plugin_dir, assume_yes=True)
    assert results["errors"] == []
    return results


def _states(plugin_dir, lang):
    from gui.translations import load_language

    return {row.key: row.state for row in load_language(plugin_dir, lang).rows}


def _lang_file(plugin_dir, lang):
    return os.path.join(plugin_dir, f"TranslatedStrings_{lang}.txt")


def _replace_in(path, old, new):
    with open(path, encoding="utf-8") as f:
        content = f.read()
    assert old in content
    with open(path, "w", encoding="utf-8") as f:
        f.write(content.replace(old, new))


def test_new_language_stays_untranslated_after_autosync(plugin_dir, isolated_config):
    """Scénario de l'issue : langue neuve → « Mettre à jour » → progression toujours à 0 %."""
    from gui.translations import load_language
    from tools.translator.addlang import create_language_from_reference

    assert create_language_from_reference(plugin_dir, "de", force=True)
    _autosync(plugin_dir)

    table = load_language(plugin_dir, "de")
    assert table.ok == 0
    assert {row.state for row in table.rows} == {"todo"}


def test_new_key_arrives_todo(plugin_dir, isolated_config):
    from tools.translator.common import parse_translation_file

    before = set(parse_translation_file(_lang_file(plugin_dir, "fr")))
    _autosync(plugin_dir)

    states = _states(plugin_dir, "fr")
    new_keys = set(states) - before
    assert new_keys, "le test suppose que l'AUTOSYNC ajoute des clés"
    assert {states[key] for key in new_keys} == {"todo"}


def _row(plugin_dir, lang, key):
    from gui.translations import load_language

    return next(row for row in load_language(plugin_dir, lang).rows if row.key == key)


def test_changed_reference_is_todo_and_flagged(plugin_dir, isolated_config):
    """Référence modifiée : la traduction est à refaire (valeur reprise de l'anglais),
    signalée comme telle, et jamais validable en masse (« À faire », pas « À relire »)."""
    _replace_in(_lang_file(plugin_dir, "en"), '"$$$/Test/Export/Existing=Existing label"',
                '"$$$/Test/Export/Existing=Previous label"')
    _autosync(plugin_dir)

    row = _row(plugin_dir, "fr", "$$$/Test/Export/Existing")
    assert row.value == "Existing label"
    assert row.state == "todo"
    assert row.ref_changed is True


@pytest.mark.parametrize("marker_text, value, state, ref_changed", [
    # Motif SYNC, dans chaque langue d'interface du kit
    ("Texte de référence modifié", "Bonjour", "review", True),
    ("Reference text was modified", "Hello", "todo", True),
    # Import IA : marqueur nu
    ("", "Bonjour", "review", False),
    ("", "Hello", "todo", False),
    # Commentaire libre : pas un motif SYNC
    ("IA", "Bonjour", "review", False),
])
def test_needs_review_state_and_flag(tmp_path, isolated_config, marker_text, value, state, ref_changed):
    from gui.translations import load_language
    from tools.translator.common import MARKER_NEEDS_REVIEW

    (tmp_path / "TranslatedStrings_en.txt").write_text('"$$$/T/A=Hello"\n', encoding="utf-8")
    marker = f"{MARKER_NEEDS_REVIEW} {marker_text}".rstrip()
    (tmp_path / "TranslatedStrings_fr.txt").write_text(f'{marker}\n"$$$/T/A={value}"\n', encoding="utf-8")

    (row,) = load_language(str(tmp_path), "fr").rows
    assert (row.state, row.ref_changed) == (state, ref_changed)


def test_unreviewed_value_stays_review(plugin_dir, isolated_config):
    from tools.translator.common import MARKER_NEEDS_REVIEW

    _replace_in(_lang_file(plugin_dir, "fr"), EXISTING, f"{MARKER_NEEDS_REVIEW}\n{EXISTING}")
    _autosync(plugin_dir)

    row = _row(plugin_dir, "fr", "$$$/Test/Export/Existing")
    assert (row.state, row.ref_changed) == ("review", False)


def test_hand_translated_new_key_becomes_ok(plugin_dir, isolated_config):
    from tools.translator.addlang import create_language_from_reference

    assert create_language_from_reference(plugin_dir, "de", force=True)
    _replace_in(_lang_file(plugin_dir, "de"), '"$$$/Test/Export/Existing=Existing label"',
                '"$$$/Test/Export/Existing=Vorhandene Beschriftung"')
    _autosync(plugin_dir)

    states = _states(plugin_dir, "de")
    assert states.pop("$$$/Test/Export/Existing") == "ok"
    assert set(states.values()) == {"todo"}
