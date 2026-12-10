#!/usr/bin/env python3
"""
Nom du fichier : main.py

Dépendances : core.paths, core.colors, core.i18n, tools.extractor.utils, .menu

Description :
Script d'application des localisations aux plugins Lightroom. Remplace les chaînes
en anglais hardcodées par des appels LOC au format _("$$$/Key=Default Value") en
utilisant les fichiers générés par Extractor. Supporte le mode interactif (menu)
et le mode CLI avec arguments.

Usage CLI :
    python -m tools.applicator.main

    Mode interactif (menu):
        python -m tools.applicator.main

    Mode CLI avec auto-détection:
        python -m tools.applicator.main --plugin-path /path/to/plugin
        python -m tools.applicator.main --plugin-path /path/to/plugin --dry-run

    Mode CLI avec extraction spécifique:
        python -m tools.applicator.main --plugin-path /path/to/plugin --extraction-dir /path/to/extraction

    Options:
        --plugin-path PATH          Chemin du plugin (OBLIGATOIRE en CLI)
        --extraction-dir PATH       Dossier Extractor (défaut : auto-détection)
        --dry-run                   Mode simulation (affichage sans modification)
        --no-backup                 Ne pas créer de .bak (défaut : backups activées)
        --yes                       Aucune question (pas de gestion interactive des traductions)
        --default-plugin PATH       Plugin pré-configuré pour le menu interactif

    Sans --plugin-path : menu interactif. En CLI, la gestion des fichiers de
    traduction n'est proposée que sans --yes et si l'entrée standard est un terminal.
    Codes retour : 0 succès, 1 erreur (dont fichiers introuvables), 2 arguments invalides.

Date : 2026-12-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import os
import re
import sys
import json
import shutil
import argparse
from typing import Dict, List, Tuple, Optional

# Ajouter la racine du projet au path pour importer core
# (remonter de 2 niveaux: tools/xxx/ -> tools/ -> racine)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from core.paths import get_tool_output_path, find_latest_tool_output, backup_once, backup_to_fallback, display_relative
from core.colors import c, stdin_is_interactive
from core.cli import add_default_plugin_arg, add_plugin_path_arg, use_utf8_output
from core.i18n import _
import glob
import subprocess

from tools.extractor.utils import (
    blank_spans, build_loc_call as _build_loc_call, non_code_spans, pick_literal_position
)
from tools.translator.common import HEADER_TITLE_PREFIX
from .menu import show_interactive_menu



def _shorten(path: str, plugin_path: str) -> str:
    """Remplace le préfixe plugin_path par <plugin> dans un chemin."""
    return display_relative(path, plugin_path)


class LocalizationReport:
    """Genere un rapport detaille des modifications."""

    def __init__(self, plugin_name: str = ""):
        self.plugin_name = plugin_name
        self.changes = []
        self.skipped = []
        self.errors = []
        self.stats = {
            'files_processed': 0,
            'files_modified': 0,
            'total_replacements': 0,
            'strings_replaced': 0,
        }

    def add_change(self, file_path: str, line_num: int, before: str, after: str,
                   members: List[Dict]):
        self.changes.append({
            'file': file_path,
            'line': line_num,
            'before': before.strip(),
            'after': after.strip(),
            'members': members
        })
        self.stats['total_replacements'] += 1
        self.stats['strings_replaced'] += len(members)

    def add_skip(self, file_path: str, line_num: int, reason: str, content: str):
        self.skipped.append({
            'file': file_path,
            'line': line_num,
            'reason': reason,
            'content': content.strip()
        })

    def add_error(self, file_path: str, line_num: int, error: str):
        self.errors.append({
            'file': file_path,
            'line': line_num,
            'error': error
        })

    def generate(self, output_path: str):
        from core.i18n import debug_i18n_context
        with debug_i18n_context(), open(output_path, 'w', encoding='utf-8') as f:
            f.write("=" * 80 + "\n")
            f.write(_("RAPPORT DE LOCALISATION - {var0}\n").format(var0=self.plugin_name))
            f.write("=" * 80 + "\n\n")

            f.write(_("STATISTIQUES GLOBALES\n"))
            f.write("-" * 80 + "\n")
            f.write(_("Fichiers traites        : {var0}\n").format(var0=self.stats['files_processed']))
            f.write(_("Fichiers modifies       : {var0}\n").format(var0=self.stats['files_modified']))
            f.write(_("Lignes modifiees        : {var0}\n").format(var0=self.stats['total_replacements']))
            f.write(_("Chaines remplacees      : {var0}\n").format(var0=self.stats['strings_replaced']))
            f.write(_("Chaines ignorees        : {var0}\n").format(var0=len(self.skipped)))
            f.write(_("Erreurs                 : {var0}\n\n").format(var0=len(self.errors)))

            if self.changes:
                f.write("\n" + "=" * 80 + "\n")
                f.write(_("MODIFICATIONS EFFECTUEES\n"))
                f.write("=" * 80 + "\n\n")

                current_file = None
                for change in self.changes:
                    if change['file'] != current_file:
                        current_file = change['file']
                        f.write(f"\n{'-' * 80}\n")
                        f.write(_("Fichier: {var0}\n").format(var0=change['file']))
                        f.write(f"{'-' * 80}\n\n")

                    f.write(_("  Ligne {var0}:\n").format(var0=change['line']))
                    f.write(_("  AVANT : {var0}\n").format(var0=change['before']))
                    f.write(_("  APRES : {var0}\n").format(var0=change['after']))
                    for member in change['members']:
                        f.write(f"    - \"{member['original_text']}\" -> {member['loc_key']}\n")
                    f.write("\n")

            if self.skipped:
                f.write("\n" + "=" * 80 + "\n")
                f.write(_("CHAINES IGNOREES\n"))
                f.write("=" * 80 + "\n\n")

                for skip in self.skipped:
                    f.write(f"  {skip['file']}:{skip['line']}\n")
                    f.write(_("    Raison: {var0}\n").format(var0=skip['reason']))
                    f.write(_("    Contenu: {var0}\n\n").format(var0=skip['content']))

            if self.errors:
                f.write("\n" + "=" * 80 + "\n")
                f.write(_("ERREURS\n"))
                f.write("=" * 80 + "\n\n")

                for err in self.errors:
                    f.write(f"  {err['file']}:{err['line']}\n")
                    f.write(_("    Erreur: {var0}\n\n").format(var0=err['error']))

            f.write("\n" + "=" * 80 + "\n")
            f.write(_("RECOMMANDATIONS POST-TRAITEMENT\n"))
            f.write("=" * 80 + "\n\n")
            f.write(_("1. Verifier les modifications avec Git diff\n"))
            f.write(_("2. REDEMARRER Lightroom Classic (reload ne suffit pas)\n"))
            f.write(_("3. Verifier que TranslatedStrings_fr.txt existe a la racine\n"))
            f.write(_("4. Tester les textes dans l'interface\n\n"))


def load_replacements_json(extraction_dir: str, silent: bool = False,
                           report: Optional["LocalizationReport"] = None) -> Optional[Dict]:
    """Charge le fichier replacements.json.

    Args:
        silent: Si True, aucun affichage (les erreurs vont dans `report` s'il est fourni)
        report: Rapport où consigner l'erreur de chargement éventuelle
    """
    replacements_file = os.path.join(extraction_dir, "replacements.json")

    if not os.path.exists(replacements_file):
        message = _("ERREUR: Fichier replacements.json introuvable dans {dir}").format(dir=extraction_dir)
        if report is not None:
            report.add_error(replacements_file, 0, message)
        if not silent:
            print(message)
        return None

    try:
        with open(replacements_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception as e:
        message = _("ERREUR lors du chargement de replacements.json: {error}").format(error=e)
        if report is not None:
            report.add_error(replacements_file, 0, message)
        if not silent:
            print(message)
        return None

    if not silent:
        print(_("* replacements.json chargé"))
        print(_("  - {n} fichiers avec remplacements").format(n=len(data.get('files', {}))))
        total_replacements = sum(
            f_data.get('total_replacements', 0)
            for f_data in data.get('files', {}).values()
        )
        print(_("  - {n} remplacements prévus").format(n=total_replacements))
    return data


def build_loc_call(member: Dict) -> str:
    """
    Construit l'appel LOC pour un membre.

    Délègue à tools.extractor.utils.build_loc_call (source unique), qui
    ré-échappe `"` et `\\` de base_text (texte réel). original_text, lui,
    reste la forme source échappée recherchée dans la ligne.
    """
    return _build_loc_call(
        member['loc_key'],
        member['base_text'],
        member.get('leading_spaces', 0),
        member.get('trailing_spaces', 0),
        member.get('suffix', ''),
    )


def apply_replacements_to_line(line: str, members: List[Dict],
                               code_line: Optional[str] = None) -> Tuple[str, List[Dict]]:
    """
    Applique les remplacements a une ligne.

    Args:
        line: Ligne source, dans laquelle les littéraux sont remplacés
        members: Membres à remplacer (original_text, column éventuelle…)
        code_line: La même ligne aux commentaires effacés (même longueur, voir
            blank_spans). Le choix des littéraux et le test « déjà dans un LOC »
            s'y font : un guillemet dans un commentaire ne décale plus les
            littéraux, un littéral en commentaire n'est jamais remplacé.
            None : la ligne elle-même.

    Retourne (nouvelle_ligne, membres_appliques)
    """
    if code_line is None:
        code_line = line
    result = line
    applied_members = []

    # Trouver TOUTES les positions de chaque chaine, en evitant les doublons
    members_with_pos = []
    used_positions = set()  # Pour eviter d'utiliser la meme position deux fois

    # Colonne relevée par l'Extractor : relative à la ligne sans indentation
    indent = len(line) - len(line.lstrip())

    for member in members:
        original_text = member['original_text']
        # Délimiteur du source ; absent des replacements.json antérieurs
        quote = member.get('quote', '"')
        search_str = f'{quote}{original_text}{quote}'
        # Littéraux entiers seulement : jamais la fin d'un autre littéral. Le
        # littéral à la colonne relevée est préféré (même texte dans un appel
        # de log sur la même ligne, par exemple), sinon le premier libre (#34)
        column = member.get('column')
        preferred = indent + column if column is not None else None
        pos = pick_literal_position(code_line, original_text, used_positions, preferred, quote)
        if pos is not None:
            members_with_pos.append((pos, member, search_str))

    # Trier par position decroissante pour ne pas decaler les indices
    members_with_pos.sort(key=lambda x: x[0], reverse=True)

    for pos, member, search_str in members_with_pos:
        # Verifier que cette chaine n'est pas deja dans un LOC
        # Chercher "LOC" avant la position (dans le code : les remplacements
        # se font de droite à gauche, la partie gauche de code_line est intacte)
        before_context = code_line[max(0, pos-20):pos]
        if 'LOC ' in before_context or 'LOC("' in before_context or "LOC'" in before_context:
            continue  # Deja localisee

        # Construire le remplacement
        loc_call = build_loc_call(member)

        # Remplacer a cette position exacte
        result = result[:pos] + loc_call + result[pos + len(search_str):]
        applied_members.append(member)

    return result, applied_members


def process_file_with_replacements(file_path: str, file_replacements: Dict,
                                    report: LocalizationReport, dry_run: bool,
                                    backup_dir: Optional[str] = None, create_backup: bool = True,
                                    plugin_path: Optional[str] = None) -> int:
    """
    Traite un fichier en utilisant les remplacements du JSON.

    Retourne le nombre de remplacements effectues.
    """
    if not os.path.exists(file_path):
        report.add_error(file_path, 0, _("Fichier introuvable"))
        return 0

    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            lines = f.readlines()
    except UnicodeDecodeError as exc:
        # Fichier non UTF-8 (ex. latin-1) : le signaler et passer au fichier suivant
        # plutôt que d'interrompre une passe qui a déjà modifié d'autres fichiers
        report.add_error(file_path, 0, _("Encodage non UTF-8, fichier ignoré: {error}").format(error=exc))
        return 0

    # Indexer les remplacements par numero de ligne
    replacements_by_line = {}
    for replacement in file_replacements.get('replacements', []):
        line_num = replacement['line_num']
        replacements_by_line[line_num] = replacement

    modified = False
    new_lines = []
    total_applied = 0
    # Commentaire bloc ou chaîne longue ouvert en fin de ligne précédente (comme
    # l'Extractor) : ces blocs peuvent s'étendre sur plusieurs lignes
    block_state = None

    for line_num, line in enumerate(lines, 1):
        spans, block_state = non_code_spans(line, block_state)
        if line_num in replacements_by_line:
            replacement = replacements_by_line[line_num]
            members = replacement.get('members', [])

            # Code seul, aux mêmes colonnes : commentaires et chaînes longues
            # multi-lignes sont des espaces
            code_line = blank_spans(line, spans)

            # Appliquer les remplacements
            new_line, applied_members = apply_replacements_to_line(line, members, code_line)

            if new_line != line and applied_members:
                report.add_change(file_path, line_num, line, new_line, applied_members)
                new_lines.append(new_line)
                modified = True
                total_applied += len(applied_members)
            elif 'LOC "$$$/' in code_line:
                # Ligne deja localisee : rien a faire, pas un echec
                new_lines.append(line)
            else:
                # Pas de modification possible
                report.add_skip(file_path, line_num,
                               _("Chaine non trouvee ou deja localisee"),
                               line)
                new_lines.append(line)
        else:
            new_lines.append(line)

    # Sauvegarder les modifications
    if modified and not dry_run:
        # Créer le backup si demandé
        if create_backup:
            if backup_dir:
                # Backup de session : le premier écrivain gagne (état d'origine)
                backup_once(file_path, plugin_path or os.path.dirname(file_path), backup_dir)
            else:
                # Repli : un seul <plugin>/<temp_dir>/backups (arborescence relative conservée),
                # jamais un .bak ni un dossier de repli dans les sous-dossiers du plugin (#36).
                # Dernier recours sans plugin_path : le dossier du fichier. Le repli persiste
                # d'une exécution à l'autre : son .bak est écrasé (état juste avant cette passe).
                backup_to_fallback(file_path, plugin_path=plugin_path or os.path.dirname(file_path))
        with open(file_path, 'w', encoding='utf-8') as f:
            f.writelines(new_lines)

    return total_applied


def process_plugin_directory(plugin_path: str, extraction_dir: Optional[str] = None, dry_run: bool = False,
                              create_backup: bool = True, silent: bool = False,
                              backup_dir: Optional[str] = None) -> Tuple[bool, LocalizationReport]:
    """Traite tous les fichiers Lua du plugin en utilisant replacements.json.

    Args:
        silent: Si True, supprime tous les affichages (pour utilisation dans AUTO-SYNC)
        backup_dir: Dossier de sauvegarde d'une session Applicator existante
            (<session>/backups). S'il est fourni, aucune nouvelle session n'est
            créée : sauvegardes et rapport vont dans cette session (AUTO-SYNC).

    Returns:
        Tuple (succès, rapport). Succès vaut False si report.errors n'est pas
        vide (fichier introuvable ou non UTF-8). En dry-run, le rapport décrit les lignes qui
        seraient modifiées (report.stats['total_replacements']).
    """
    report = LocalizationReport(os.path.basename(os.path.normpath(plugin_path)))

    def fail(message: str, *details: str) -> Tuple[bool, LocalizationReport]:
        """Échec : erreur consignée dans le rapport, affichée sauf en mode silencieux."""
        report.add_error(plugin_path, 0, message)
        if not silent:
            for line in (message, *details):
                print(line)
        return False, report

    if not os.path.isdir(plugin_path):
        return fail(_("ERREUR: Répertoire du plugin introuvable: {path}").format(path=plugin_path))

    # Auto-détection du dossier d'extraction si non spécifié
    if not extraction_dir:
        extraction_dir = find_latest_tool_output(plugin_path, "Extractor")
        if not extraction_dir:
            return fail(_("ERREUR: Aucune extraction trouvée dans __i18n_tmp__/Extractor/"),
                        _("        Lancez d'abord Extractor sur ce plugin."))
        if not silent:
            print(_("* Auto-détection: {dir}").format(dir=extraction_dir))

    if not os.path.isdir(extraction_dir):
        return fail(_("ERREUR: Répertoire Extractor introuvable: {dir}").format(dir=extraction_dir))

    if backup_dir:
        # Session Applicator fournie par l'appelant : ne pas en créer une seconde
        applicator_output = os.path.dirname(os.path.normpath(backup_dir))
        os.makedirs(applicator_output, exist_ok=True)
        if not create_backup:
            backup_dir = None
    else:
        # Créer le dossier de sortie Applicator
        applicator_output = get_tool_output_path(plugin_path, "Applicator", create=True)
        backup_dir = os.path.join(applicator_output, "backups") if create_backup else None

    if not silent:
        print()

    # Charger replacements.json
    replacements_data = load_replacements_json(extraction_dir, silent=silent, report=report)

    if not replacements_data:
        if not silent:
            print(_("ERREUR: Impossible de charger les remplacements"))
        return False, report

    files_data = replacements_data.get('files', {})

    if not files_data:
        if not silent:
            print(_("Aucun remplacement à effectuer"))
        return True, report

    if not silent:
        print()

    for file_rel_path, file_replacements in sorted(files_data.items()):
        file_path = os.path.join(plugin_path, file_rel_path)

        if os.path.exists(file_path):
            if not silent:
                print(_("Traitement de {file}...").format(file=file_rel_path))
            errors_before = len(report.errors)
            replacements_count = process_file_with_replacements(
                file_path, file_replacements, report, dry_run, backup_dir, create_backup, plugin_path
            )
            report.stats['files_processed'] += 1
            if len(report.errors) > errors_before:
                if not silent:
                    print("  ! " + report.errors[-1]['error'])
            elif replacements_count > 0:
                report.stats['files_modified'] += 1
                if not silent:
                    print(_("  * {n} chaîne(s) remplacée(s)").format(n=replacements_count))
            else:
                if not silent:
                    print(_("  - Aucun remplacement"))
        else:
            if not silent:
                print(_("  ! Fichier introuvable: {file}").format(file=file_rel_path))
            report.add_error(file_rel_path, 0, _("Fichier introuvable"))

    # Generer le rapport dans le dossier Applicator
    # Le rapport de la passe à blanc ne doit pas écraser celui de la passe réelle
    report_name = "application_report_dry_run.txt" if dry_run else "application_report.txt"
    report_path = os.path.join(applicator_output, report_name)
    report.generate(report_path)

    if not silent:
        print("\n" + c.separator("─", 70))
        print(c.header(_("RÉSUMÉ")))
        print(c.separator("─", 70))
        print(c.config_line(_("Fichiers traités"),    str(report.stats['files_processed'])))
        print(c.config_line(_("Fichiers modifiés"),   str(report.stats['files_modified'])))
        print(c.config_line(_("Lignes modifiées"),    str(report.stats['total_replacements'])))
        print(c.config_line(_("Chaînes remplacées"),  str(report.stats['strings_replaced'])))
        print(c.config_line(_("Chaînes ignorées"),    str(len(report.skipped))))
        print()
        print(c.config_line(_("Sortie Applicator"),   _shorten(applicator_output, plugin_path)))
        if not dry_run and report.stats['files_modified'] > 0 and create_backup and backup_dir:
            print(c.config_line(_("Backups"),         _shorten(backup_dir, plugin_path)))
        print(c.config_line(_("Rapport détaillé"),    _shorten(report_path, plugin_path)))

        if dry_run:
            print("\n" + c.warning(_("MODE DRY-RUN: Aucun fichier n'a été modifié")))

        print("\n" + c.separator("═", 70))
        print(c.warning(_("IMPORTANT: Redémarrez Lightroom après les modifications!")))
        print(f"{c.DIM}" + _("           (le rechargement du plugin ne suffit pas)") + f"{c.RESET}")
        print(c.separator("═", 70))

    # Échec si des fichiers attendus sont introuvables (report.errors)
    return not report.errors, report


def find_translation_files(plugin_path: str) -> List[str]:
    """
    Recherche les fichiers TranslatedStrings_xx.txt a la racine du plugin.

    Returns:
        Liste des fichiers trouves
    """
    pattern = os.path.join(plugin_path, "TranslatedStrings_*.txt")
    return glob.glob(pattern)


def find_translation_template(extraction_dir: str) -> Optional[str]:
    """
    Recherche le fichier template TranslatedStrings dans le dossier d'extraction.

    Returns:
        Chemin du fichier template ou None
    """
    templates = find_all_translation_templates(extraction_dir)
    return templates[0] if templates else None


def find_all_translation_templates(extraction_dir: str) -> List[str]:
    """
    Recherche tous les fichiers TranslatedStrings_*.txt dans l'extraction.

    Returns:
        Liste des chemins trouvés, triés par nom
    """
    if not extraction_dir or not os.path.isdir(extraction_dir):
        return []

    pattern = os.path.join(extraction_dir, "TranslatedStrings_*.txt")
    return sorted(glob.glob(pattern))


def _extract_lang_code(filename: str) -> Optional[str]:
    """Extrait le code de langue d'un fichier TranslatedStrings_xx.txt."""
    m = re.match(r'TranslatedStrings_(\w+)\.txt$', os.path.basename(filename))
    return m.group(1) if m else None


def _launch_autosync(plugin_path: str) -> None:
    """Lance run_autosync() depuis tools.translator.autosync."""
    try:
        from tools.translator.autosync import run_autosync
        print("\n" + c.info(_("Lancement de AUTOSYNC...")))
        run_autosync(plugin_path)
    except ImportError:
        # Fallback : appel via subprocess sur le fichier autosync.py
        autosync_script = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "translator",
            "autosync.py"
        )
        if os.path.exists(autosync_script):
            print("\n" + c.info(_("Lancement de AUTOSYNC...")))
            try:
                subprocess.run(
                    [sys.executable, autosync_script, plugin_path],
                    env={**os.environ, 'PYTHONIOENCODING': 'utf-8'}
                )
            except Exception as e:
                print(c.error(_("Impossible de lancer AUTOSYNC: {error}").format(error=e)))
        else:
            print(c.error(_("autosync.py introuvable: {path}").format(path=autosync_script)))
    except Exception as e:
        print(c.error(_("Erreur lors du lancement de AUTOSYNC: {error}").format(error=e)))



# Langues proposées par défaut (sans celle du template)
_COMMON_LANGS = {
    'fr': 'Français',
    'de': 'Deutsch',
    'it': 'Italiano',
    'es': 'Español',
    'pt': 'Português',
    'nl': 'Nederlands',
    'en': 'English',
    'ja': 'Japanese',
    'ko': 'Korean',
    'zh': 'Chinese',
    'ru': 'Русский',
    'pl': 'Polski',
    'cs': 'Čeština',
    'sv': 'Svenska',
    'da': 'Dansk',
    'fi': 'Suomi',
    'no': 'Norsk',
    'ca': 'Català',
    'ro': 'Română',
    'hu': 'Magyar',
    'el': 'Ελληνικά',
    'tr': 'Türkçe',
    'ar': 'العربية',
    'th': 'Thai',
}


def _propose_additional_langs(template_file: str, plugin_path: str, installed_lang: str) -> None:
    """
    Après installation d'un premier fichier de traduction, propose d'en créer
    d'autres pour d'autres langues.

    Ces fichiers sont des copies vides du template : aucune traduction n'est
    effectuée ici. Leur présence permet aux traducteurs de se l'approprient
    directement, sans avoir à créer le fichier depuis zéro.
    """
    # Langues disponibles : les langues communes moins celle déjà installée
    available = {code: name for code, name in _COMMON_LANGS.items() if code != installed_lang}

    print()
    print(c.separator("─", 70))
    print(c.title(_("Préparer d'autres langues ?")))
    print(c.separator("─", 70))
    print()
    print(_("Le fichier qui vient d'être installé ne contient aucune traduction :"))
    print(_("il sert de base pour que des traducteurs puissent le remplir."))
    print(_("On peut en créer un par langue supplémentaire, pour leur simplifier la vie."))
    print()
    print(_("Langues proposées :"))
    # Afficher en colonnes de 3
    items = sorted(available.items())
    cols = 3
    for i in range(0, len(items), cols):
        row = items[i:i + cols]
        line = "  "
        for code, name in row:
            line += f"{c.VALUE}{code}{c.RESET} ({name})".ljust(28)
        print(line)
    print()
    print(_("Entrez les codes séparés par des virgules, ou ENTRÉE pour passer :"))
    print(f"  {c.DIM}" + _("Exemple : de, it, es") + f"{c.RESET}")
    print()

    raw = input(c.prompt(_("Langues :") + " ")).strip()
    if not raw:
        return

    # Parser et valider les codes
    requested = [code.strip().lower() for code in raw.split(',') if code.strip()]
    if not requested:
        return

    valid   = []
    ignored = []
    for code in requested:
        if code == installed_lang:
            ignored.append(code)   # déjà installée
        elif len(code) == 2 and code.isalpha():
            valid.append(code)
        else:
            ignored.append(code)

    if ignored:
        print(c.warning(_("Ignoré(s) : {codes}").format(codes=', '.join(ignored))))

    if not valid:
        return

    # Copier le template pour chaque langue valide
    print()
    for lang_code in valid:
        # Dériver le nom de fichier depuis le template
        base_name = os.path.basename(template_file)
        new_name  = re.sub(r'_\w+\.txt$', f'_{lang_code}.txt', base_name)
        dest_path = os.path.join(plugin_path, new_name)

        if os.path.exists(dest_path):
            print(c.warning(_("  {name} existe déjà — ignoré").format(name=new_name)))
            continue

        try:
            # Lire le template, modifier la ligne 2 pour refléter la nouvelle langue
            with open(template_file, 'r', encoding='utf-8') as f:
                lines = f.readlines()

            # Ligne 2 : "-- Plugin Localization - XX" → remplacer XX par le nouveau code
            if len(lines) >= 2:
                lines[1] = re.sub(
                    r'^(' + re.escape(HEADER_TITLE_PREFIX) + r' )\w+',
                    rf'\g<1>{lang_code.upper()}',
                    lines[1]
                )

            # Écrire le fichier modifié
            with open(dest_path, 'w', encoding='utf-8') as f:
                f.writelines(lines)

            print(c.success(_("  {name} — créé").format(name=new_name)))
        except Exception as e:
            print(c.error(_("  {name} — erreur : {error}").format(name=new_name, error=e)))

    print()


def _copy_template_to_plugin(template_file: str, plugin_path: str) -> None:
    """Copie un fichier template vers la racine du plugin."""
    template_name = os.path.basename(template_file)
    dest_path = os.path.join(plugin_path, template_name)
    try:
        shutil.copy2(template_file, dest_path)
        print("\n" + c.success(
            _("Fichier mis en place : {name}").format(name=template_name)))
    except Exception as e:
        print("\n" + c.error(
            _("Impossible de copier le fichier: {error}").format(error=e)))


def _select_and_copy_template(plugin_path: str, extraction_dir: Optional[str]) -> None:
    """
    Sous-menu après refus du template par défaut.

    Permet de :
      1. Choisir un autre fichier depuis l'extraction
      2. Importer un fichier depuis l'extérieur
      0. Sortir sans copier
    """
    templates = find_all_translation_templates(extraction_dir) if extraction_dir else []

    print("\n" + c.separator("─", 70))
    print(c.title(_("Que voulez-vous faire ?")))
    print()

    if templates:
        print(c.menu_option("1", _("Choisir un autre fichier depuis une extraction précédente.")))
    print(c.menu_option("2", _("Importer un fichier depuis l'extérieur")))
    print(c.menu_option("0", _("Sortir sans copier")))
    print()

    choice = input(c.prompt(_("Votre choix:") + " ")).strip()

    if choice == '1' and templates:
        # Lister les templates disponibles
        print()
        print(c.title(_("Fichiers disponibles dans l'extraction :")))
        for i, t in enumerate(templates, 1):
            # Afficher le chemin relatif depuis <temp_dir>/<timestamp>/
            # Extraire les 2 derniers niveaux du chemin (timestamp/nomfichier)
            path_parts = t.replace('\\', '/').split('/')
            if len(path_parts) >= 2:
                display_path = "<temp_dir>/{var0}/{var1}".format(var0=path_parts[-2], var1=path_parts[-1])
            else:
                display_path = os.path.basename(t)
            print(c.menu_option(str(i), display_path))
        print(c.menu_option("0", _("Retour")))
        print()

        sel = input(c.prompt(_("Votre choix:") + " ")).strip()
        try:
            idx = int(sel)
            if 1 <= idx <= len(templates):
                _copy_template_to_plugin(templates[idx - 1], plugin_path)
            else:
                print(c.info(_("Rien copié")))
        except ValueError:
            print(c.info(_("Rien copié")))

    elif choice == '2':
        # Importer depuis l'extérieur
        print()
        path = input(c.prompt(
            _("Chemin du fichier TranslatedStrings_xx.txt :") + " ")).strip()
        if not path:
            print(c.info(_("Rien copié")))
            return

        path = os.path.normpath(path)
        if not os.path.isfile(path):
            print(c.error(_("Fichier introuvable: {path}").format(path=path)))
            return

        _copy_template_to_plugin(path, plugin_path)

    else:
        print(c.info(_("Rien copié")))


def handle_translation_files(plugin_path: str, extraction_dir: Optional[str] = None) -> None:
    """
    Gère les fichiers de traduction après l'application.

    3 cas :
      1. Aucun fichier à la racine          → première installation, copie du template
      2. Un fichier avec même langue         → mise à jour, proposition de remplacement
      3. Plusieurs langues détectées         → mise à jour manuelle détectée, lancement AUTOSYNC
    """
    print("\n" + c.separator("─", 70))
    print(c.header(_("GESTION DES TRADUCTIONS")))
    print(c.separator("─", 70))

    existing_files = find_translation_files(plugin_path)

    # Chercher le template dans l'extraction
    if not extraction_dir:
        extraction_dir = find_latest_tool_output(plugin_path, "Extractor")
    template_file = find_translation_template(extraction_dir) if extraction_dir else None

    # --- CAS 1 : Aucun fichier à la racine ---
    if not existing_files:
        if not template_file:
            # Pas de template non plus → instructions manuelles
            print("\n" + c.warning(
                _("Aucun fichier TranslatedStrings_xx.txt à la racine.")))
            print(_("  1. Lancez l'Extractor sur le plugin"))
            print(_("  2. Copiez le fichier TranslatedStrings_xx.txt"))
            print(_("     généré à la racine du plugin"))
            print(_("  3. Éditez le fichier pour ajouter vos traductions"))
            return

        template_name = os.path.basename(template_file)

        print("\n" + _("Il semble que ce soit votre première installation d'une langue à traduire."))
        print(_("Utiliseriez-vous le dernier fichier extrait depuis Extractor comme référence ?"))
        print()
        print(_("Il sera alors simplement mis en place à la racine du plugin,"))
        print(_("prêt pour de futurs traductions."))
        print(_("Rien d'autre à faire si ce n'est d'inciter des contributeurs à"))
        print(_("venir enrichir la communauté autour de ce plugin."))
        print()
        print(f"  {c.VALUE}{template_name}{c.RESET}" +
              _("  →  <plugin>\\{template_name}").format(template_name=template_name))
        print()

        choice = input(c.prompt(
            _("Copier le fichier? [O/n]:") + " ")).strip().lower()

        if choice in ['o', 'oui', 'y', 'yes', '']:
            _copy_template_to_plugin(template_file, plugin_path)
            installed_lang = _extract_lang_code(template_file)
            if installed_lang:
                _propose_additional_langs(template_file, plugin_path, installed_lang)
        else:
            _select_and_copy_template(plugin_path, extraction_dir)
        return

    # --- Plusieurs fichiers existants : extraire les codes de langue ---
    existing_langs = {}  # code_langue -> chemin complet
    for f in existing_files:
        code = _extract_lang_code(f)
        if code:
            existing_langs[code] = f

    template_lang = _extract_lang_code(template_file) if template_file else None

    # --- CAS 3 : Plusieurs langues détectées → AUTOSYNC ---
    if len(existing_langs) > 1:
        print("\n" + c.warning(_("Plusieurs langues détectées à la racine du plugin :")))
        for code, f in sorted(existing_langs.items()):
            print(f"  - {c.VALUE}{os.path.basename(f)}{c.RESET}")
        print()
        print(_("Cela indique une mise à jour manuelle sans passer par les outils standard."))
        print(_("Lancement automatique de AUTOSYNC pour synchroniser l'ensemble."))
        print()

        choice = input(c.prompt(_("Lancer AUTOSYNC ? [O/n]:") + " ")).strip().lower()
        if choice in ['o', 'oui', 'y', 'yes', '']:
            _launch_autosync(plugin_path)
        else:
            print(c.info(_("AUTOSYNC non lancé")))
        return

    # --- CAS 2 : Un seul fichier, même langue que le template → mise à jour ---
    if template_file and template_lang and template_lang in existing_langs:
        existing_name = os.path.basename(existing_langs[template_lang])

        print("\n" + _("Vous venez certainement de mettre à jour vos clés dans votre lua."))
        print(_("Un fichier {name} se trouve déjà à la racine de votre plugin.").format(name=existing_name))
        print(_("Il est très fortement conseillé de le remplacer afin de le mettre à jour avec"))
        print(_("votre dernière mise à jour."))
        print()

        choice = input(c.prompt(_("Remplacer le fichier déjà présent? [O/n]:") + " ")).strip().lower()

        if choice in ['o', 'oui', 'y', 'yes', '']:
            try:
                shutil.copy2(template_file, existing_langs[template_lang])
                print("\n" + c.success(_("Fichier remplacé : {name}").format(name=existing_name)))
                _propose_additional_langs(template_file, plugin_path, template_lang)
            except Exception as e:
                print("\n" + c.error(_("Impossible de remplacer le fichier: {error}").format(error=e)))
        else:
            print(c.info(_("Fichier non remplacé")))
        return

    # --- Fichier existant mais pas de template correspondant : info simple ---
    print("\n" + _("Fichier(s) de traduction trouvé(s) à la racine du plugin :"))
    for f in existing_files:
        print(f"  - {c.VALUE}{os.path.basename(f)}{c.RESET}")
    print()
    print(c.info(_("Aucun template d'extraction ne correspond. Rien à faire.")))


def _build_parser() -> argparse.ArgumentParser:
    """Parseur unique : mode interactif (sans --plugin-path) et mode CLI."""
    parser = argparse.ArgumentParser(
        description=_("Applique les localisations generees par Extractor au plugin"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=_("""
Exemples:
  # Mode interactif (menu)
  python -m tools.applicator.main
  python -m tools.applicator.main --default-plugin ./plugin.lrplugin

  # Mode CLI avec auto-detection de l'extraction
  python -m tools.applicator.main --plugin-path ./plugin.lrplugin
  python -m tools.applicator.main --plugin-path ./plugin.lrplugin --dry-run
  python -m tools.applicator.main --plugin-path ./plugin.lrplugin --yes

  # Mode CLI avec extraction specifique
  python -m tools.applicator.main --plugin-path ./plugin.lrplugin --extraction-dir ./plugin.lrplugin/__i18n_tmp__/Extractor/20260127_091234

Codes retour : 0 succès, 1 erreur (dont fichiers introuvables), 2 arguments invalides.
        """)
    )

    add_default_plugin_arg(parser)
    add_plugin_path_arg(parser)
    parser.add_argument('--yes', action='store_true',
                        help=_("Aucune question : ne pas lancer la gestion des fichiers de traduction"))
    parser.add_argument('--extraction-dir', default=None,
                        help=_("Repertoire Extractor (defaut: auto-detection __i18n_tmp__/Extractor/)"))
    parser.add_argument('--dry-run', action='store_true',
                        help=_("Mode simulation (affiche sans modifier)"))
    parser.add_argument('--no-backup', action='store_true',
                        help=_("Ne pas creer de fichiers de sauvegarde .bak (par defaut: backup active)"))
    return parser


def main():
    """Point d'entree principal.

    Mode interactif si --plugin-path est absent (--default-plugin pré-configure
    alors le plugin du menu) ; sinon mode CLI.
    """
    use_utf8_output()
    args = _build_parser().parse_args()

    if not args.plugin_path:
        # Menu interactif avec plugin pre-configure
        result = show_interactive_menu(args.default_plugin)

        if result is None:
            print("\n" + _("Application annulée"))
            sys.exit(1)

        plugin_path, extraction_dir, dry_run, create_backup = result

        success, _report = process_plugin_directory(plugin_path, extraction_dir, dry_run, create_backup)

        # Proposer la gestion des fichiers de traduction si succes et pas en dry-run
        if success and not dry_run:
            handle_translation_files(plugin_path, extraction_dir)

        sys.exit(0 if success else 1)
    else:
        # Arguments en ligne de commande
        success, _report = process_plugin_directory(
            args.plugin_path,
            args.extraction_dir,
            args.dry_run,
            create_backup=not args.no_backup
        )

        # Gestion des fichiers de traduction (interactive) : seulement si succès,
        # hors dry-run, sans --yes et avec un terminal capable de répondre
        if success and not args.dry_run and not args.yes and stdin_is_interactive():
            handle_translation_files(args.plugin_path, args.extraction_dir)

        sys.exit(0 if success else 1)


if __name__ == "__main__":
    # Si lancé directement (python main.py), re-lancer avec -m pour
    # préserver le contexte de package nécessaire aux imports relatifs
    if __package__ is None or __package__ == "":
        import subprocess
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        sys.exit(subprocess.run(
            [sys.executable, "-m", "tools.applicator.main"] + sys.argv[1:],
            cwd=project_root
        ).returncode)
    main()
