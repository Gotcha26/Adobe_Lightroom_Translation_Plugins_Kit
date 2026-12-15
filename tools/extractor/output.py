#!/usr/bin/env python3
"""
Nom du fichier : output.py

Dépendances : .models, core.paths

Description :
Génération des fichiers de sortie d'extraction: TranslatedStrings_xx.txt, JSON de remplacement,
métadonnées d'espaces/suffixes. Classe OutputGenerator pour gérer la sérialisation des résultats.

Usage CLI :
    Non pourvu

Date : 2026-12-14
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import os
import sys
import json
from datetime import datetime
from typing import Dict, List
from collections import defaultdict

# Ajouter la racine du projet au path pour importer core
# (remonter de 2 niveaux: tools/xxx/ -> tools/ -> racine)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from core.i18n import _
from core.paths import display_relative
from tools.translator.common import (
    section_for_key, HEADER_SEPARATOR, HEADER_TITLE_PREFIX, HEADER_GENERATED_PREFIX,
    HEADER_TOTAL_KEYS_PREFIX, HEADER_SOURCE_PREFIX, TRANSLATION_WARNING_NOTE,
)

from .models import ExtractedString, ReviewItem
from .utils import build_loc_call, escape_lua_string, pick_literal_position

# Textes à vérifier, dans chaque session de l'Extractor (#51)
REVIEW_FILE_NAME = "to_review.json"


class OutputGenerator:
    """Gère la génération de tous les fichiers de sortie."""

    def __init__(self, plugin_path: str, prefix: str, silent: bool = False):
        self.plugin_path = plugin_path
        self.prefix = prefix
        self.silent = silent

    @staticmethod
    def _shorten_path(full_path: str, plugin_path: str) -> str:
        """Raccourcit le chemin en chemin relatif au plugin."""
        return display_relative(full_path, plugin_path)

    def generate_plugin_strings(self, extracted: List[ExtractedString], output_path: str, lang: str = "en"):
        """Génère le fichier TranslatedStrings_xx.txt avec les clés uniques (fichier de référence)."""
        # Construire un dictionnaire clé → entry (première occurrence)
        unique_keys: Dict[str, ExtractedString] = {}

        for entry in extracted:
            if entry.suggested_key not in unique_keys:
                unique_keys[entry.suggested_key] = entry

        # Grouper par catégorie
        by_category: Dict[str, List[ExtractedString]] = defaultdict(list)
        for entry in unique_keys.values():
            by_category[section_for_key(entry.suggested_key)].append(entry)

        # En-tête relu par le Translator : jamais traduit
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(HEADER_SEPARATOR + "\n")
            f.write(f"{HEADER_TITLE_PREFIX} {lang.upper()}\n")
            f.write(f"{HEADER_GENERATED_PREFIX} {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"{HEADER_TOTAL_KEYS_PREFIX} {len(unique_keys)}\n")
            f.write(f"{HEADER_SOURCE_PREFIX.upper()} Extractor\n")
            f.write(HEADER_SEPARATOR + "\n\n")

            # Add translation warning note for translators
            f.write(TRANSLATION_WARNING_NOTE)

            for category in sorted(by_category.keys()):
                entries = by_category[category]
                f.write(f"-- {category}\n")

                for entry in sorted(entries, key=lambda e: e.suggested_key):
                    # Fichier propre : uniquement clé=valeur, sans émojis ni métadonnées.
                    # La valeur est écrite sous forme échappée (\" et \\), comme dans le Lua.
                    f.write(f'"{entry.suggested_key}={escape_lua_string(entry.base_text)}"\n')

                f.write("\n")

        if not self.silent:
            short_path = self._shorten_path(output_path, self.plugin_path)
            print(_("✓ PluginStrings généré  : {path} ({n} clés uniques)").format(path=short_path, n=len(unique_keys)))

    def generate_spacing_metadata(self, spacing_metadata: Dict[str, Dict], text_to_key: Dict[str, str],
                                   output_path: str):
        """Génère le fichier spacing_metadata.json (rétrocompatibilité)."""
        data = {
            'generated': datetime.now().isoformat(),
            'total_keys_with_spacing': len(spacing_metadata),
            'metadata': spacing_metadata,
            'text_to_key': text_to_key
        }

        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        if not self.silent:
            short_path = self._shorten_path(output_path, self.plugin_path)
            print(_("✓ Spacing metadata      : {path} ({n} clés)").format(path=short_path, n=len(spacing_metadata)))

    def generate_review_json(self, items: List[ReviewItem], output_path: str) -> None:
        """Génère to_review.json : textes à vérifier, triés par fichier puis ligne (#51)."""
        ordered = sorted(items, key=lambda i: (i.file_path, i.line_num, i.column or 0))
        data = {
            'generated': datetime.now().isoformat(),
            'count': len(ordered),
            'items': [{
                'file': i.file_path, 'line': i.line_num, 'column': i.column, 'quote': i.quote,
                'text': i.text, 'original_text': i.original_text, 'line_content': i.line_content,
                'owner': i.owner, 'arg': i.arg,
            } for i in ordered],
        }
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        if not self.silent:
            short_path = self._shorten_path(output_path, self.plugin_path)
            print(_("✓ Textes à vérifier     : {path} ({n})").format(path=short_path, n=len(ordered)))

    def generate_replacements_json(self, extracted: List[ExtractedString], output_path: str,
                                   text_to_key: Dict[str, str]):
        """
        Génère le fichier JSON de remplacement avec avant/après pour chaque ligne.

        Structure:
        {
            "generated": "...",
            "plugin_path": "...",
            "stats": { ... },
            "files": {
                "fichier.lua": {
                    "replacements": [
                        {
                            "line_num": 74,
                            "original_line": "title = \"Publishing \" .. nPhotos ...",
                            "replaced_line": "title = LOC \"$$$/...\" .. \" \" .. nPhotos ...",
                            "members": [ ... ]
                        }
                    ]
                }
            }
        }
        """
        # Grouper par fichier puis par ligne
        # EXCLURE les entrées "existing_loc" qui ne doivent pas être modifiées
        by_file: Dict[str, Dict[int, List[ExtractedString]]] = defaultdict(lambda: defaultdict(list))
        for entry in extracted:
            # Ne pas inclure les clés LOC existantes dans les remplacements
            if entry.pattern_name == "existing_loc":
                continue
            by_file[entry.file_path][entry.line_num].append(entry)

        # Construire la structure JSON
        files_data = {}

        for file_path in sorted(by_file.keys()):
            lines_data = by_file[file_path]
            replacements = []

            for line_num in sorted(lines_data.keys()):
                entries = lines_data[line_num]
                if not entries:
                    continue

                # Ligne originale
                original_line = entries[0].line_content

                # Construire la ligne remplacée
                replaced_line = self._build_replaced_line(original_line, entries)

                # Détails des membres
                members = []
                for entry in entries:
                    member_info = {
                        'original_text': entry.original_text,
                        'base_text': entry.base_text,
                        'loc_key': entry.suggested_key,
                        'leading_spaces': entry.leading_spaces,
                        'trailing_spaces': entry.trailing_spaces,
                        'suffix': entry.suffix,
                        'replacement': self._build_loc_call(entry),
                        # Colonne du littéral dans la ligne sans indentation (None si inconnue)
                        'column': entry.column,
                        'quote': entry.quote
                    }
                    members.append(member_info)

                replacement_entry = {
                    'line_num': line_num,
                    'pattern': entries[0].pattern_name,
                    'is_concatenated': entries[0].is_concat_member and len(entries) > 1,
                    'original_line': original_line,
                    'replaced_line': replaced_line,
                    'members': members
                }
                replacements.append(replacement_entry)

            files_data[file_path] = {
                'total_replacements': len(replacements),
                'replacements': replacements
            }

        # Structure finale
        output_data = {
            'generated': datetime.now().isoformat(),
            'plugin_path': self.plugin_path,
            'prefix': self.prefix,
            'stats': {
                'total_strings': len(extracted),
                'unique_keys': len(set(e.suggested_key for e in extracted if e.pattern_name != "existing_loc")),
                'concatenated_lines': sum(1 for e in extracted if e.is_concat_member),
            },
            'text_to_key': text_to_key,
            'files': files_data
        }

        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(output_data, f, indent=2, ensure_ascii=False)

        total_replacements = sum(f['total_replacements'] for f in files_data.values())
        short_path = self._shorten_path(output_path, self.plugin_path)
        if not self.silent:
            print(_("✓ Replacements JSON     : {path} ({n} lignes à modifier)").format(path=short_path, n=total_replacements))

    def _build_loc_call(self, entry: ExtractedString) -> str:
        """
        Construit l'appel LOC pour une entrée.

        Délègue à utils.build_loc_call (source unique). La valeur par défaut
        EST OBLIGATOIRE sinon Lightroom affiche la clé brute.
        """
        return build_loc_call(entry.suggested_key, entry.base_text, entry.leading_spaces,
                              entry.trailing_spaces, entry.suffix)

    def _build_replaced_line(self, original_line: str, entries: List[ExtractedString]) -> str:
        """
        Construit la ligne avec les remplacements appliqués.

        Remplace chaque chaîne originale par son appel LOC correspondant.
        """
        # Position de chaque entrée : littéral entier à sa colonne, sinon premier
        # littéral non encore attribué (jamais à l'intérieur d'un autre littéral).
        # original_line est line_content : les colonnes s'y appliquent telles quelles.
        used_positions = set()
        positioned = []
        for entry in entries:
            pos = pick_literal_position(original_line, entry.original_text, used_positions,
                                        entry.column, entry.quote)
            if pos is not None:
                positioned.append((pos, entry))

        # Remplacer par position décroissante pour ne pas décaler les indices
        result = original_line
        for pos, entry in sorted(positioned, key=lambda item: item[0], reverse=True):
            search_len = len(entry.original_text) + 2  # avec les guillemets
            result = result[:pos] + self._build_loc_call(entry) + result[pos + search_len:]

        return result
