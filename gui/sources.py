"""
Nom du fichier : sources.py

Dépendances : core.i18n

Description :
Lecture confinée d'un fichier Lua du plugin ouvert, pour la visionneuse de sources de
l'éditeur de traductions. Le chemin demandé est relatif au plugin ; sont refusés, dans cet
ordre : chemin vide, octet nul, deux-points (lecteur `C:x.lua`, flux NTFS `x.txt:y.lua`) ou
chemin absolu (400), chemin réel hors du plugin, liens symboliques résolus (400), fichier
qui n'est pas un `.lua` ordinaire (404), fichier de plus de MAX_SOURCE_BYTES octets (413).
Le texte est décodé en UTF-8 (octets invalides remplacés), fins de ligne conservées.

Usage CLI :
    Non pourvu

Date : 2026-12-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import os

from core.i18n import _

# Plafond de taille d'un fichier source servi à la page
MAX_SOURCE_BYTES = 2 * 1024 * 1024


class SourceRefused(Exception):
    """Lecture refusée : `status` est le statut HTTP, `message` le message traduit."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def read_plugin_source(plugin_path: str, rel: str) -> str:
    """Retourne le texte du fichier Lua `rel` (relatif au plugin), confiné au plugin."""
    if (not rel or "\x00" in rel or ":" in rel
            or os.path.isabs(rel) or rel.startswith(("/", "\\"))):
        raise SourceRefused(400, _("Chemin de fichier source invalide"))
    try:
        root = os.path.realpath(plugin_path)
        real = os.path.realpath(os.path.join(plugin_path, rel))
        inside = os.path.commonpath([root, real]) == root
    except ValueError:  # lecteurs différents (Windows), chemin malformé
        inside = False
    if not inside:
        raise SourceRefused(400, _("Le fichier demandé est hors du plugin"))
    if not real.lower().endswith(".lua") or not os.path.isfile(real):
        raise SourceRefused(404, _("Fichier Lua introuvable : {path}").format(path=rel))
    # Lecture bornée : la taille annoncée peut changer entre deux appels
    try:
        with open(real, "rb") as f:
            data = f.read(MAX_SOURCE_BYTES + 1)
    except OSError as exc:
        raise SourceRefused(404, _("Fichier Lua illisible : {error}").format(error=exc))
    if len(data) > MAX_SOURCE_BYTES:
        raise SourceRefused(413, _("Fichier trop volumineux pour être affiché"))
    return data.decode("utf-8", errors="replace")
