"""
Nom du fichier : explorer.py

Dépendances : core.i18n

Description :
Explorateur de dossiers côté serveur pour l'interface web : un navigateur ne peut pas
fournir un chemin local, la page parcourt donc l'arborescence via ce module.
Liste les racines (lecteurs ou / et dossier personnel) et le contenu d'un dossier
(sous-dossiers seulement, plugins .lrplugin / .lrdevplugin signalés et placés en tête).

Usage CLI :
    Non pourvu

Date : 2026-12-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import os
import string
from typing import Dict, List

from core.i18n import _

PLUGIN_SUFFIXES = (".lrplugin", ".lrdevplugin")


class NotADirectory(Exception):
    """Le chemin demandé n'est pas un dossier lisible."""


def list_roots() -> List[Dict]:
    """Retourne les points de départ : lecteurs existants (Windows) ou / et ~."""
    if os.name == "nt":
        roots = []
        for letter in string.ascii_uppercase:
            drive = f"{letter}:\\"
            if os.path.exists(drive):
                roots.append({"name": drive, "path": drive})
        return roots
    return [
        {"name": "/", "path": "/"},
        {"name": "~", "path": os.path.expanduser("~")},
    ]


def _is_plugin(name: str) -> bool:
    return name.lower().endswith(PLUGIN_SUFFIXES)


def list_dir(path: str) -> Dict:
    """Liste les sous-dossiers de `path` (cachés exclus, plugins d'abord)."""
    full = os.path.normpath(os.path.abspath(path))
    if not os.path.isdir(full):
        raise NotADirectory(_("Ce chemin n'est pas un dossier : {path}").format(path=full))
    try:
        names = os.listdir(full)
    except OSError:
        raise NotADirectory(_("Ce dossier est illisible : {path}").format(path=full))

    entries = []
    for name in names:
        if name.startswith(".") and not _is_plugin(name):
            continue
        child = os.path.join(full, name)
        if not os.path.isdir(child):
            continue
        entries.append({"name": name, "path": child, "is_plugin": _is_plugin(name)})
    entries.sort(key=lambda e: (not e["is_plugin"], e["name"].lower()))

    parent = os.path.dirname(full)
    return {"path": full, "parent": None if parent == full else parent, "entries": entries}
