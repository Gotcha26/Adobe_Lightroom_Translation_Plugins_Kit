"""AUTOSYNC conserve les marqueurs d'état ; seuls les [NEW] périmés sont retirés (#49)."""

import os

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
