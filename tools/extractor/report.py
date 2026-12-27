#!/usr/bin/env python3
"""
Nom du fichier : report.py

Dépendances : .models, core.paths

Description :
Génération des rapports détaillés d'extraction. Classe ReportGenerator pour créer des rapports
texte avec statistiques, légende des émojis, détails par fichier et chaînes avec espaces/suffixes.

Usage CLI :
    Non pourvu

Date : 2026-12-15
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import os
import sys
from datetime import datetime
from typing import Dict, List, Optional
from collections import defaultdict

# Ajouter la racine du projet au path pour importer core
# (remonter de 2 niveaux: tools/xxx/ -> tools/ -> racine)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from core.i18n import _
from core.paths import display_relative

from .models import ExtractedString, ExtractionStats, ReviewItem
from .utils import escape_lua_string, unescape_lua_string

# Forme affichée des caractères de contrôle : un champ reste sur une ligne
_CONTROL_DISPLAY = {'\n': '\\n', '\r': '\\r', '\t': '\\t'}


def _display_text(text: str) -> str:
    """
    Forme affichée d'un texte réel (dés-échappé) dans le rapport.

    Le rapport s'adresse à un humain : il montre une seule forme, le texte
    réel (`"` et `\\` tels quels, sans échappement Lua). Seuls les
    caractères de contrôle sont rendus visibles (\\n, \\t, \\ddd) pour ne pas
    casser la mise en page. Exceptions, qui restent du Lua échappé : la
    section clé=valeur (format du fichier TranslatedStrings) et le code Lua
    affiché tel quel (LIGNE, REMPLACER).
    """
    return ''.join(
        _CONTROL_DISPLAY.get(ch, '\\%03d' % ord(ch)) if ord(ch) < 0x20 or ch == '\x7f' else ch
        for ch in text
    )


class ReportGenerator:
    """Génère les rapports détaillés d'extraction."""

    def __init__(self, plugin_path: str, prefix: str, stats: ExtractionStats, silent: bool = False):
        self.plugin_path = plugin_path
        self.prefix = prefix
        self.stats = stats
        self.silent = silent

    @staticmethod
    def _shorten_path(full_path: str, plugin_path: str) -> str:
        """Raccourcit le chemin en chemin relatif au plugin."""
        return display_relative(full_path, plugin_path)

    @staticmethod
    def _write_review_section(f, to_review: List[ReviewItem]) -> None:
        """Section « À VÉRIFIER » : textes ni extraits ni écartés d'office (#51)."""
        f.write("=" * 80 + "\n")
        f.write(_("À VÉRIFIER ({n}) : textes peut-être affichés, laissés tels quels\n").format(
            n=len(to_review)))
        f.write("=" * 80 + "\n")
        f.write(_("Trancher dans la page « À vérifier » de la GUI, ou dans .i18n_kit.json :\n"
                  "  review.translate / review.ignore : [{\"file\": \"x.lua\", \"text\": \"…\"}]\n"
                  "  display_functions : {\"maFonction\": [rang de l'argument affiché]}\n"))
        by_file: Dict[str, List[ReviewItem]] = defaultdict(list)
        for item in to_review:
            by_file[item.file_path].append(item)
        for file_path in sorted(by_file):
            f.write(f"\n{'-' * 80}\n")
            f.write(_("Fichier: {file_path}\n").format(file_path=file_path))
            f.write(f"{'-' * 80}\n")
            for item in sorted(by_file[file_path], key=lambda i: (i.line_num, i.column or 0)):
                f.write(f'  [{item.line_num}] "{_display_text(item.text)}"\n')
                if item.owner is not None:
                    owner = item.owner if item.arg is None else _("{owner} (arg. {arg})").format(
                        owner=item.owner, arg=item.arg)
                    f.write(_("      Propriétaire : {owner}\n").format(owner=owner))
                # Code Lua affiché tel quel
                f.write(_("      LIGNE        : {line}\n").format(line=item.line_content[:120]))
        f.write("\n")

    @staticmethod
    def auto_reason_text(reason: Dict) -> str:
        """Raison lisible d'un écart d'office (voir tools/extractor/auto_ignore.py)."""
        forms = {
            "format": _("format sans mot"),
            "identifier": _("identifiant technique"),
            "path": _("chemin ou adresse"),
            "mime": _("type de fichier"),
            "command": _("ligne de commande"),
            "template": _("gabarit"),
            "sql": _("ordre de tri SQL"),
            "system": _("argument d'une fonction système de Lua (os, io)"),
        }
        kind = reason.get("kind")
        if kind in forms:
            return forms[kind]
        where = "{}:{}".format(reason.get("file"), reason.get("line"))
        uses = {
            "log": _("argument de {fn} : journal seulement ({where})"),
            "compare": _("argument de {fn} : comparaison seulement ({where})"),
            "unused": _("argument de {fn} : inutilisé ({where})"),
            "search": _("{fn} : texte recherché par le code ({where}), le traduire casserait la recherche"),
            "var_log": _("variable {fn} : journal seulement ({where})"),
            "var_compare": _("{fn} : comparé mot pour mot par le code ({where})"),
        }
        return uses.get(kind, "{fn}").format(fn=reason.get("function"), where=where)

    @classmethod
    def _write_auto_section(cls, f, auto_ignored: List[ReviewItem]) -> None:
        """Section « ÉCARTÉS D'OFFICE » : textes à vérifier écartés comme techniques (#51)."""
        f.write("=" * 80 + "\n")
        f.write(_("ÉCARTÉS D'OFFICE ({n}) : textes techniques, laissés tels quels\n").format(
            n=len(auto_ignored)))
        f.write("=" * 80 + "\n")
        f.write(_("Rattraper un texte : « Traduire » dans la page « À vérifier » (filtre "
                  "« Écartés d'office »), ou review.translate dans .i18n_kit.json\n"))
        by_file: Dict[str, List[ReviewItem]] = defaultdict(list)
        for item in auto_ignored:
            by_file[item.file_path].append(item)
        for file_path in sorted(by_file):
            f.write(f"\n{'-' * 80}\n")
            f.write(_("Fichier: {file_path}\n").format(file_path=file_path))
            f.write(f"{'-' * 80}\n")
            for item in sorted(by_file[file_path], key=lambda i: (i.line_num, i.column or 0)):
                f.write(f'  [{item.line_num}] "{_display_text(item.text)}"\n')
                f.write(_("      Raison       : {reason}\n").format(reason=cls.auto_reason_text(item.reason or {})))
        f.write("\n")

    def generate_report(self, extracted: List[ExtractedString], spacing_metadata: Dict[str, Dict],
                       output_path: str, to_review: Optional[List[ReviewItem]] = None,
                       auto_ignored: Optional[List[ReviewItem]] = None):
        """Génère le rapport détaillé pour remplacement (et la section des textes à vérifier)."""
        # Grouper par fichier
        by_file: Dict[str, List[ExtractedString]] = defaultdict(list)
        for entry in extracted:
            by_file[entry.file_path].append(entry)

        from core.i18n import debug_i18n_context
        with debug_i18n_context(), open(output_path, 'w', encoding='utf-8') as f:
            # En-tête
            f.write("=" * 80 + "\n")
            f.write(_("RAPPORT D'EXTRACTION DES CHAÎNES LOCALISABLES\n"))
            f.write("=" * 80 + "\n\n")

            f.write(_("Date: {var0}\n").format(var0=datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
            f.write(_("Plugin: {var0}\n").format(var0=self.plugin_path))
            f.write(_("Préfixe: {var0}\n\n").format(var0=self.prefix))

            # Légende des émojis
            f.write(_("LÉGENDE:\n"))
            f.write(_("  ⬅️   = Espace(s) en DÉBUT de chaîne\n"))
            f.write(_("  ➡️   = Espace(s) en FIN de chaîne\n"))
            f.write(_("  ⬅️➡️ = Espaces des DEUX côtés\n"))
            f.write(_('  🔚  = Suffixe détecté (" - ", " -", "...")\n'))
            f.write(_("  🔗  = Membre d'une chaîne concaténée\n\n"))

            # Statistiques
            f.write(_("STATISTIQUES\n"))
            f.write("-" * 80 + "\n")
            f.write(_("Fichiers analysés          : {var0}\n").format(var0=self.stats.files_processed))
            f.write(_("Fichiers avec chaînes      : {var0}\n").format(var0=self.stats.files_with_strings))
            f.write(_("Total chaînes trouvées     : {var0}\n").format(var0=self.stats.total_strings))
            f.write(_("Clés uniques               : {var0}\n").format(var0=self.stats.unique_strings))
            f.write(_("Lignes de log ignorées     : {var0}\n").format(var0=self.stats.log_lines_ignored))
            f.write(_("Chaînes techniques ignorées: {var0}\n").format(var0=self.stats.technical_ignored))
            f.write(_("Chaînes avec espaces       : {var0}\n").format(var0=self.stats.strings_with_spacing))
            f.write(_("Chaînes avec suffixes      : {var0}\n").format(var0=self.stats.strings_with_suffix))
            f.write(_("Lignes concaténées         : {var0}\n").format(var0=self.stats.concatenated_lines))
            f.write(_("Membres de concaténation   : {var0}\n").format(var0=self.stats.concat_members_total))

            # Compter les clés existantes
            existing_loc_count = sum(1 for e in extracted if e.pattern_name == "existing_loc")
            f.write(_("Clés LOC existantes        : {existing_loc_count} (déjà localisées, non modifiées)\n").format(existing_loc_count=existing_loc_count))
            f.write(_("Textes à vérifier          : {var0}\n").format(var0=self.stats.review_pending))
            f.write(_("Ignorés par décision       : {var0}\n").format(var0=self.stats.review_ignored))
            f.write(_("Écartés d'office           : {var0}\n\n").format(var0=self.stats.auto_ignored))

            if to_review:
                self._write_review_section(f, to_review)
            if auto_ignored:
                self._write_auto_section(f, auto_ignored)

            # Patterns détectés
            f.write(_("PATTERNS DÉTECTÉS\n"))
            f.write("-" * 80 + "\n")
            for pattern, count in sorted(self.stats.patterns_found.items(), key=lambda x: -x[1]):
                f.write(f"  {pattern:25} : {count}\n")
            f.write("\n")

            # Section des clés LOC existantes (pour information)
            existing_entries = [e for e in extracted if e.pattern_name == "existing_loc"]
            if existing_entries:
                f.write("=" * 80 + "\n")
                f.write(_("CLÉS LOC EXISTANTES (déjà localisées - incluses dans TranslatedStrings_xx.txt)\n"))
                f.write("=" * 80 + "\n\n")
                for entry in existing_entries:
                    f.write(f"  🔒 {entry.file_path}:{entry.line_num}\n")
                    f.write(_("     Clé    : {var0}\n").format(var0=entry.suggested_key))
                    f.write(_("     Valeur : {var0}\n\n").format(var0=_display_text(entry.base_text)))
                f.write("\n")

            # Détail par fichier (pour remplacement)
            # → Ne pas tenir compte du champs vide "REMPLACER" si vide !
            f.write("=" * 80 + "\n")
            f.write(_('DÉTAIL PAR FICHIER (pour remplacement) → Ne pas tenir compte du champs "REMPLACER" si vide !\n'))
            f.write("=" * 80 + "\n")

            for file_path in sorted(by_file.keys()):
                entries = by_file[file_path]
                unique_count = len(set(e.base_text for e in entries))

                f.write(f"\n{'-' * 80}\n")
                f.write(_("Fichier: {file_path}\n").format(file_path=file_path))
                f.write(_("Chaînes: {var0} ({unique_count} clés uniques)\n").format(var0=len(entries), unique_count=unique_count))
                f.write(f"{'-' * 80}\n\n")

                # Grouper par numéro de ligne pour afficher les concaténations ensemble
                by_line: Dict[int, List[ExtractedString]] = defaultdict(list)
                for entry in entries:
                    by_line[entry.line_num].append(entry)

                for line_num in sorted(by_line.keys()):
                    line_entries = by_line[line_num]
                    first_entry = line_entries[0]

                    # Afficher l'en-tête de la ligne
                    if first_entry.is_concat_member and len(line_entries) > 1:
                        f.write(_("  [Ligne {line_num}] Pattern: {var1} 🔗 CHAÎNE CONCATÉNÉE ({var2} membres)\n").format(line_num=line_num, var1=first_entry.pattern_name, var2=len(line_entries)))
                        f.write(_("  LIGNE    : {var0}\n").format(var0=first_entry.line_content[:100]))

                        # Afficher chaque membre
                        for idx, entry in enumerate(line_entries, 1):
                            markers = self._get_markers(entry)
                            f.write(_('\n  MEMBRE {idx} : "{original_text}"{markers}\n').format(
                                idx=idx, original_text=_display_text(unescape_lua_string(entry.original_text)),
                                markers=markers))
                            f.write(_('    BASE   : "{var0}"\n').format(var0=_display_text(entry.base_text)))
                            f.write(_("    CLÉ    : {var0}\n").format(var0=entry.suggested_key))
                            if entry.has_spacing():
                                f.write(_("    ESPACES: {var0} début, {var1} fin\n").format(var0=entry.leading_spaces, var1=entry.trailing_spaces))
                            if entry.has_suffix():
                                f.write(_('    SUFFIXE: "{var0}"\n').format(var0=_display_text(entry.suffix)))

                        f.write("\n")
                    else:
                        # Chaîne simple (non concaténée)
                        for entry in line_entries:
                            markers = self._get_markers(entry)
                            f.write(_("  [Ligne {line_num}] Pattern: {var1}{markers}\n").format(line_num=line_num, var1=entry.pattern_name, markers=markers))
                            f.write(_('  CHERCHER : "{var0}"\n').format(
                                var0=_display_text(unescape_lua_string(entry.original_text))))
                            f.write(_('  BASE     : "{var0}"\n').format(var0=_display_text(entry.base_text)))
                            f.write(_("  CLÉ      : {var0}\n").format(var0=entry.suggested_key))
                            if entry.has_spacing():
                                f.write(_("  ESPACES  : {var0} début, {var1} fin\n").format(var0=entry.leading_spaces, var1=entry.trailing_spaces))
                            if entry.has_suffix():
                                f.write(_('  SUFFIXE  : "{var0}"\n').format(var0=_display_text(entry.suffix)))
                            # Code Lua à écrire dans le source : reste sous forme échappée
                            f.write(_("  REMPLACER: {var0}\n\n").format(var0=entry.replacement_code))

            # Chaînes avec espaces ou suffixes (résumé)
            if spacing_metadata:
                f.write("=" * 80 + "\n")
                f.write(_("CHAÎNES AVEC ESPACES OU SUFFIXES\n"))
                f.write("=" * 80 + "\n\n")
                f.write(_("Ces chaînes nécessitent une réinjection des espaces/suffixes.\n\n"))

                for i, (key, meta) in enumerate(sorted(spacing_metadata.items()), 1):
                    emojis = self._get_spacing_emojis(meta)
                    emoji_str = "".join(emojis)

                    f.write(f"  {i}. {emoji_str} {key}\n")
                    f.write(_('     Original: "{var0}"\n').format(
                        var0=_display_text(unescape_lua_string(meta['original_text']))))
                    f.write(_('     Base: "{var0}"\n').format(
                        var0=_display_text(meta.get('base_text', meta['clean_text']))))
                    if meta['leading_spaces'] > 0 or meta['trailing_spaces'] > 0:
                        f.write(_("     Espaces: {var0} début + {var1} fin\n").format(var0=meta['leading_spaces'], var1=meta['trailing_spaces']))
                    if meta.get('suffix'):
                        f.write(_('     Suffixe: "{var0}"\n').format(var0=_display_text(meta['suffix'])))
                    f.write(_("     Fichier: {var0}:{var1}\n\n").format(var0=meta['file'], var1=meta['line']))

            # Liste des clés uniques pour PluginStrings
            f.write("=" * 80 + "\n")
            f.write(_("LISTE DES CLÉS POUR TranslatedStrings_xx.txt\n"))
            f.write("=" * 80 + "\n\n")

            # Construire la liste des clés uniques
            unique_keys: Dict[str, ExtractedString] = {}
            for entry in extracted:
                if entry.suggested_key not in unique_keys:
                    unique_keys[entry.suggested_key] = entry

            f.write(_("-- {var0} clés uniques\n\n").format(var0=len(unique_keys)))

            for entry in sorted(unique_keys.values(), key=lambda e: e.suggested_key):
                markers = self._get_markers(entry)
                # Utiliser base_text (sans suffixe) pour la valeur, sous forme échappée
                f.write(f'"{entry.suggested_key}={escape_lua_string(entry.base_text)}"{markers}\n')

        short_path = self._shorten_path(output_path, self.plugin_path)
        if not self.silent:
            print(_("✓ Rapport               : {path}").format(path=short_path))

    def _get_markers(self, entry: ExtractedString) -> str:
        """Retourne la chaîne de marqueurs (émojis) pour une entrée."""
        markers = []
        if entry.spacing_emoji():
            markers.append(entry.spacing_emoji())
        if entry.suffix_emoji():
            markers.append(entry.suffix_emoji())
        if entry.concat_emoji():
            markers.append(entry.concat_emoji())
        marker_str = f" -- {''.join(markers)}" if markers else ""
        return marker_str

    def _get_spacing_emojis(self, meta: Dict) -> list:
        """Retourne les émojis pour les espaces et suffixes."""
        emojis = []
        if meta['leading_spaces'] > 0 and meta['trailing_spaces'] > 0:
            emojis.append("⬅️➡️")
        elif meta['leading_spaces'] > 0:
            emojis.append("⬅️")
        elif meta['trailing_spaces'] > 0:
            emojis.append("➡️")
        if meta.get('suffix'):
            emojis.append("🔚")
        return emojis
