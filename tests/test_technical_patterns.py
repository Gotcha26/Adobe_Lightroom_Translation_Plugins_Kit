"""Motifs techniques par défaut de l'Extractor : identifiants à écarter (#47)."""

import pytest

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
