"""
Nom du fichier : translate_export.py

Dépendances : core.paths

Description :
Aller-retour de traduction par une IA. Lit dans les sessions de l'Extractor le contexte de
chaque chaîne (rôle dans l'interface, fichier et ligne de code), écrit un fichier
TRANSLATE_<lang>.ai.txt enrichi de ce contexte, et relit le fichier revenu.

Le contexte est reconstitué en fusionnant **toutes** les sessions de l'Extractor : le
`replacements.json` d'une extraction lancée sur un plugin déjà préparé exclut les clés déjà
localisées, seules les sessions antérieures à la pose des clés les portent.

Usage CLI :
    Non pourvu

Date : 2026-12-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import json
import os
from dataclasses import dataclass
from typing import Dict, List

from core.paths import find_session_dirs, get_i18n_kit_path


@dataclass(frozen=True)
class Occurrence:
    """Un endroit du code où une clé LOC est employée, et le rôle qu'elle y tient."""
    file: str
    line: int
    role: str


def _read_session(path: str) -> Dict[str, List[Occurrence]]:
    """Occurrences d'un `replacements.json` ; dict vide si le fichier est absent ou illisible."""
    found: Dict[str, List[Occurrence]] = {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError, ValueError):
        return found
    files = data.get("files")
    if not isinstance(files, dict):
        return found
    for file_path, entry in files.items():
        name = os.path.basename(str(file_path))
        for replacement in (entry or {}).get("replacements", []):
            line = replacement.get("line_num")
            role = replacement.get("pattern") or ""
            if not isinstance(line, int):
                continue
            for member in replacement.get("members", []):
                key = member.get("loc_key")
                if key:
                    found.setdefault(key, []).append(Occurrence(file=name, line=line, role=role))
    return found


def load_string_context(plugin_path: str) -> Dict[str, List[Occurrence]]:
    """
    Contexte de chaque clé LOC : où elle est employée et avec quel rôle.

    Les sessions de l'Extractor sont parcourues de la plus ancienne à la plus récente et
    fusionnées ; les occurrences sont dédoublonnées et triées par (fichier, ligne).
    """
    merged: Dict[str, List[Occurrence]] = {}
    for session in sorted(find_session_dirs(get_i18n_kit_path(plugin_path), "Extractor")):
        for key, occurrences in _read_session(os.path.join(session, "replacements.json")).items():
            merged.setdefault(key, []).extend(occurrences)
    return {key: sorted(set(items), key=lambda o: (o.file, o.line, o.role))
            for key, items in merged.items()}
