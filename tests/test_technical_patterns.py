"""Motifs techniques par défaut de l'Extractor : identifiants à écarter (#47)."""

import pytest

from tests.test_extractor_positions import _texts
from tools.extractor.utils import is_technical_string


@pytest.mark.parametrize("text", [
    # Identifiants à points (méthodes d'API)
    "pwg.images.getInfo",
    "pwg.images.setInfo",
    "pwg.images.setRank",
    "pwg.session.login",
    # camelCase d'un seul mot (identifiants de réglages)
    "vtkGeneratePoster",
    "vtkHardwareAccel",
    "vtkIncludeVideo",
    "vtkPosterTimestamp",
    "vtkPresetsFile",
    "vtkPythonPath",
    # snake_case suivi de la notation tableau PHP
    "image_ids[]",
    "categories[]",
    # snake_case avec chiffres
    "key_12",
    "image_2x",
    "size_1024[]",
])
def test_identifiers_are_technical(text):
    assert is_technical_string(text) is True


@pytest.mark.parametrize("text", [
    # Vrais libellés d'interface, à laisser traduisibles
    "Piwigo",
    "Annuler",
    "Piwigo Publisher",
    "Taille (MB)",
    "Version 1.2",
    "etc.",
    "e.g.",
    "Fin.",
    "Erreur. Réessayez.",
    "Mo) :",
    "MB):\n\n",
    # Pas d'identifiant : majuscule initiale (PascalCase = mot d'interface possible)
    "PhotoShop",
])
def test_labels_stay_translatable(text):
    assert is_technical_string(text) is False


@pytest.mark.parametrize("source", [
    'f:static_text { title = pub, font = pubFont or "<system>" }\n',
    'f:static_text { title = x, font = "<system/small/bold>" }\n',
    'LrDialogs.presentModalDialog { title = x, cancelVerb = "< exclude >" }\n',
])
def test_sdk_sentinels_are_not_extracted(tmp_path, source):
    assert _texts(tmp_path, source) == []


def test_ignore_exact_is_case_sensitive():
    assert is_technical_string("error") is True
    assert is_technical_string("Error") is False


def test_padded_lowercase_word_is_a_sentence_fragment():
    # Un identifiant n'a jamais d'espace autour : " created" est un morceau de phrase
    assert is_technical_string(" created") is False
    assert is_technical_string("created ") is False
    assert is_technical_string("created") is True
    assert is_technical_string(" image_ids ") is True
    assert is_technical_string(" error") is True  # ignore_exact reste prioritaire


def test_concatenated_lowercase_word_is_extracted(tmp_path):
    # PiwigoPublish, PublishTaskImageProcessing.lua:526 (#51)
    src = 'LrDialogs.message("Missing album", albumName .. " created")\n'
    assert _texts(tmp_path, src) == ["Missing album", "created"]


def test_dialog_title_error_is_extracted(tmp_path):
    src = 'LrDialogs.message("Error", "Something failed", "error")\n'
    assert _texts(tmp_path, src) == ["Error", "Something failed"]
