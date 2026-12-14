#!/usr/bin/env python3
"""
Nom du fichier : auto_ignore.py

Dépendances : Aucune

Description :
Écart d'office des textes « à vérifier » qui ne peuvent pas être de l'interface (#51) :
règles sur la forme du texte (formats sans mot, identifiants, chemins, types MIME, lignes de
commande, gabarits, tri SQL). Ne s'applique qu'aux textes qui seraient à vérifier ; un écart
reste visible (page « À vérifier », rapport) et rattrapable par une décision « Traduire ».

Usage CLI :
    Non pourvu

Date : 2026-12-15
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import re
from typing import Optional

FORM_KINDS = ("format", "identifier", "path", "mime", "command", "template", "sql")

# Spécificateur de format Lua / C (%d, %.1f, %02X, %%…)
_FORMAT_SPEC = re.compile(r'%[-+ #0]*\d*(?:\.\d+)?[sdifgeEoxXcqu%]')
_WORD = re.compile(r'[A-Za-z]{2,}')
_IDENTIFIER = re.compile(r'^_*[A-Za-z][A-Za-z0-9]*(_[A-Za-z0-9]*)+$|^_+[A-Za-z0-9]+$')
_DRIVE_PATH = re.compile(r'^[A-Za-z]:[/\\]')
_PATH_MARK = re.compile(r'[.?%:]')
_MIME = re.compile(r'^(video|audio|font|model)/[\w.+-]+$')
# Option collée (--log-file, -v) : « -- Mot » (commentaire écrit dans un fichier) n'en est pas une
_OPTION = re.compile(r'^\s*--?[a-z][\w-]*(?=\s|"|$)')
_REDIRECT = re.compile(r'\s\d?>\s*(nul|/dev/null|")')
_CMD = re.compile(r'^\s*"?\s*cmd /c\b')
_TEMPLATE = re.compile(r'^(\{\{\w+\}\}|<\w+>|[xy0-9-]{30,})$')
_SQL_ORDER = re.compile(r'^\w+ (ASC|DESC)$')


def form_reason(text: str) -> Optional[str]:
    """Famille technique (une valeur de FORM_KINDS) d'un texte réel, ou None s'il peut être affiché."""
    stripped = text.strip()
    if not _WORD.search(_FORMAT_SPEC.sub('', text)):
        return "format"
    if _IDENTIFIER.match(stripped):
        return "identifier"
    if _DRIVE_PATH.match(stripped) or (
            ' ' not in stripped and re.search(r'[/\\]', stripped) and _PATH_MARK.search(stripped)):
        return "path"
    if _MIME.match(stripped):
        return "mime"
    if _OPTION.match(text) or _REDIRECT.search(text) or _CMD.match(text):
        return "command"
    if _TEMPLATE.match(stripped):
        return "template"
    if _SQL_ORDER.match(stripped):
        return "sql"
    return None
