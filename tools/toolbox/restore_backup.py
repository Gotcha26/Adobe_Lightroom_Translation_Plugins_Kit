#!/usr/bin/env python3
"""
Nom du fichier : restore_backup.py

Dépendances : core.paths, core.colors

Description :
Script pour restaurer les fichiers du plugin à partir de leurs sauvegardes .bak.

Sources proposées, dans cet ordre :
- sessions Applicator : <plugin>/__i18n_tmp__/2_Applicator/<timestamp>/backups/
- sauvegardes de repli : <plugin>/__i18n_tmp__/backups/
- ancien format : <plugin>/backups/
- à côté des fichiers : anciens <fichier>.lua.bak posés à côté des .lua

En mode CLI, une source unique est prise d'office ; s'il y en a plusieurs,
elle est demandée (défaut : la première).

Usage CLI :
    python -m tools.toolbox.restore_backup                    # Menu interactif
    python -m tools.toolbox.restore_backup /path/to/plugin    # Chemin direct

Date : 2026-12-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import os
import sys
import shutil
from typing import List, Tuple, Optional

# Ajouter la racine du projet au path pour importer core
# (remonter de 2 niveaux: tools/toolbox/ -> tools/ -> racine)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from core.paths import (
    TIMESTAMP_DIR_RE, count_bak_files, display_relative, find_backup_sources, find_session_dirs,
    get_i18n_dir, get_i18n_kit_path, validate_plugin_path,
)
from core.cli import clear_screen, use_utf8_output
from core.colors import c
from core.i18n import _



def find_applicator_sessions(plugin_path: str) -> List[Tuple[str, str]]:
    """
    Trouve toutes les sessions Applicator avec des backups.

    Recherche dans les dossiers "Applicator" ou "X_Applicator"
    pour supporter les deux formats (avec et sans préfixe).

    Args:
        plugin_path: Chemin du plugin

    Returns:
        Liste de tuples (timestamp, chemin_backup_dir) triés du plus récent au plus ancien
    """
    sessions = []

    # Sessions reconnues au motif exact (core.paths) : jamais par sous-chaîne du nom
    for session_path in find_session_dirs(get_i18n_kit_path(plugin_path), "Applicator"):
        backup_path = os.path.join(session_path, "backups")
        if os.path.isdir(backup_path) and count_bak_files(backup_path):
            sessions.append((os.path.basename(session_path), backup_path))

    # Trier du plus récent au plus ancien
    sessions.sort(key=lambda x: x[0], reverse=True)
    return sessions


def find_restore_sources(plugin_path: str) -> List[Tuple[str, str]]:
    """
    Toutes les sources de restauration proposées : sessions Applicator, dossiers hors sessions,
    puis les anciens `.lua.bak` posés à côté des fichiers.

    Les dossiers hors sessions (repli `<temp_dir>/backups`, ancien `backups/`) viennent de
    `core.paths.find_backup_sources` ; leurs `.bak` suivent l'arborescence relative au plugin,
    comme ceux des sessions (voir `find_backup_pairs_in_dir`). La source « à côté des
    fichiers » a pour dossier le plugin lui-même (voir `find_source_pairs`).

    Returns:
        Liste de tuples (timestamp ou libellé, dossier de sauvegarde)
    """
    sources = find_applicator_sessions(plugin_path) + find_backup_sources(plugin_path)
    if find_backup_pairs_legacy(plugin_path):
        sources.append((_("à côté des fichiers"), plugin_path))
    return sources


def _is_beside_source(backup_dir: str, plugin_path: str) -> bool:
    """Vrai si la source est « à côté des fichiers » (son dossier est le plugin lui-même)."""
    return os.path.normcase(os.path.normpath(backup_dir)) == os.path.normcase(os.path.normpath(plugin_path))


def find_source_pairs(backup_dir: str, plugin_path: str) -> List[Tuple[str, str]]:
    """
    Paires (fichier cible, .bak) d'une source de `find_restore_sources`.

    Source « à côté des fichiers » : les `.lua.bak` posés à côté des `.lua`
    (`find_backup_pairs_legacy`) ; autre source : les `.bak` de son dossier
    (`find_backup_pairs_in_dir`).
    """
    if _is_beside_source(backup_dir, plugin_path):
        return find_backup_pairs_legacy(plugin_path)
    return find_backup_pairs_in_dir(backup_dir, plugin_path)


def count_source_files(backup_dir: str, plugin_path: str) -> int:
    """Nombre de fichiers .bak d'une source de `find_restore_sources`."""
    if _is_beside_source(backup_dir, plugin_path):
        return len(find_backup_pairs_legacy(plugin_path))
    return count_backup_files(backup_dir)


def is_session_label(label: str) -> bool:
    """Vrai si `label` est l'horodatage d'une session (et non le libellé d'une source hors session)."""
    return bool(TIMESTAMP_DIR_RE.match(label))


def find_backup_pairs_in_dir(backup_dir: str, plugin_path: str) -> List[Tuple[str, str]]:
    """
    Trouve les paires (fichier.lua dans plugin, fichier.bak dans backup_dir).

    Args:
        backup_dir: Répertoire contenant les fichiers .bak
        plugin_path: Chemin du plugin où restaurer

    Returns:
        Liste de tuples (chemin_lua_cible, chemin_bak_source)
    """
    pairs = []

    if not os.path.isdir(backup_dir):
        return pairs

    for root, _dirs, files in os.walk(backup_dir):
        for file in files:
            if file.endswith('.bak'):
                bak_path = os.path.join(root, file)
                # Cible = chemin relatif du backup (sans .bak) rejoué depuis la racine du plugin.
                # Un ancien backup plat (à la racine de backup_dir) reste restauré à la racine du plugin.
                rel_path = os.path.relpath(bak_path, backup_dir)[:-4]
                lua_path = os.path.join(plugin_path, rel_path)

                pairs.append((lua_path, bak_path))

    return sorted(pairs, key=lambda x: x[0])


def find_backup_pairs_legacy(directory: str) -> List[Tuple[str, str]]:
    """
    Trouve les paires (fichier.lua, fichier.lua.bak) dans un répertoire (mode legacy).
    Cherche les .bak à côté des .lua (ancienne structure).

    Returns:
        Liste de tuples (chemin_lua, chemin_bak)
    """
    pairs = []

    for root, dirs, files in os.walk(directory):
        # Ignorer certains dossiers
        dirs[:] = [d for d in dirs if d not in ['Locales', 'Resources', '.git', get_i18n_dir()]]

        for file in files:
            if file.endswith('.lua.bak'):
                bak_path = os.path.join(root, file)
                lua_path = bak_path[:-4]  # Enlever ".bak"

                if os.path.exists(lua_path):
                    pairs.append((lua_path, bak_path))

    return sorted(pairs, key=lambda x: x[0])


def restore_files(pairs: List[Tuple[str, str]]) -> int:
    """
    Restaure les fichiers .lua depuis leurs .bak.

    Returns:
        Nombre de fichiers restaurés
    """
    restored = 0

    for lua_path, bak_path in pairs:
        rel_path = os.path.basename(lua_path)

        try:
            shutil.copy2(bak_path, lua_path)
            print(_("  {var0}[OK]{var1} {rel_path}").format(var0=c.OK, var1=c.RESET, rel_path=rel_path))
            restored += 1
        except Exception as e:
            print(_("  {var0}[FAIL]{var1} {rel_path} {var3}- Erreur: {e}{var5}").format(var0=c.ERROR, var1=c.RESET, rel_path=rel_path, var3=c.DIM, e=e, var5=c.RESET))

    return restored


def delete_backups(pairs: List[Tuple[str, str]]) -> int:
    """
    Supprime les fichiers .bak après restauration.

    Returns:
        Nombre de fichiers supprimés
    """
    deleted = 0

    for lua_path, bak_path in pairs:
        rel_path = os.path.basename(bak_path)

        try:
            os.remove(bak_path)
            print(_("  {var0}[OK]{var1} Supprimé: {rel_path}").format(var0=c.OK, var1=c.RESET, rel_path=rel_path))
            deleted += 1
        except Exception as e:
            print(_("  {var0}[FAIL]{var1} {rel_path} {var3}- Erreur: {e}{var5}").format(var0=c.ERROR, var1=c.RESET, rel_path=rel_path, var3=c.DIM, e=e, var5=c.RESET))

    return deleted


def count_backup_files(backup_dir: str) -> int:
    """Nombre de fichiers .bak d'une session, sous-dossiers compris (ex: ui/Dialog.lua.bak)."""
    return sum(
        1 for _root, _dirs, files in os.walk(backup_dir)
        for name in files if name.endswith('.bak')
    )


def format_timestamp(timestamp: str) -> str:
    """Formate un timestamp YYYYMMDD_HHMMSS en format lisible."""
    try:
        date_part = timestamp[:8]
        time_part = timestamp[9:15]
        return f"{date_part[:4]}-{date_part[4:6]}-{date_part[6:8]} {time_part[:2]}:{time_part[2:4]}:{time_part[4:6]}"
    except (IndexError, TypeError):
        return timestamp


def format_source(label: str, backup_dir: str, plugin_path: str = "") -> str:
    """Libellé affiché d'une source : date de la session, ou libellé et dossier relatif au plugin."""
    if is_session_label(label):
        return format_timestamp(label)
    return "{label} ({folder})".format(label=label, folder=display_relative(backup_dir, plugin_path))


def select_backup_session(sessions: List[Tuple[str, str]], plugin_path: str = "") -> Optional[Tuple[str, str]]:
    """
    Permet à l'utilisateur de sélectionner une source de backup (session ou dossier hors session).

    Returns:
        Tuple (timestamp ou libellé, backup_dir) ou None si annulé
    """
    print()
    print(c.title(_("Sauvegardes disponibles")))
    print(c.separator())
    print()

    # Afficher les sources avec numérotation
    for i, (timestamp, backup_dir) in enumerate(sessions, 1):
        bak_count = count_source_files(backup_dir, plugin_path) if plugin_path else count_backup_files(backup_dir)
        formatted = format_source(timestamp, backup_dir, plugin_path)

        # Marquer la session la plus récente (première), jamais une source hors session
        if i == 1 and is_session_label(timestamp):
            marker = _("{var0}[DERNIÈRE]{var1} ").format(var0=c.OK, var1=c.RESET)
        else:
            marker = "           "

        print(_("  {var0}{i}{var2}. {marker}{var4}{formatted}{var6} {var7}({bak_count} fichier(s)){var9}").format(var0=c.YELLOW, i=i, var2=c.RESET, marker=marker, var4=c.VALUE, formatted=formatted, var6=c.RESET, var7=c.DIM, bak_count=bak_count, var9=c.RESET))

    print(_("  {var0}0{var1}. {var2}Annuler{var3}").format(var0=c.YELLOW, var1=c.RESET, var2=c.DIM, var3=c.RESET))
    print()

    # Suggestion par défaut: la plus récente
    default_choice = "1"

    while True:
        try:
            choice = input(_("{var0}Choisir une session [{var1}{default_choice}{var3}{var4} par défaut]{var5}: ").format(var0=c.PROMPT, var1=c.OK, default_choice=default_choice, var3=c.RESET, var4=c.PROMPT, var5=c.RESET)).strip()

            # Si vide, utiliser le défaut
            if choice == '':
                choice = default_choice

            if choice == '0':
                return None

            idx = int(choice) - 1
            if 0 <= idx < len(sessions):
                return sessions[idx]
            else:
                print(c.error(_("Choix invalide. Entrez un nombre entre 0 et {var0}").format(var0=len(sessions))))
        except ValueError:
            print(c.error(_("Entrez un nombre valide")))


def interactive_menu(default_plugin_path: str = "") -> Tuple[str, Optional[str]]:
    """
    Menu interactif pour configurer la restauration.

    Args:
        default_plugin_path: Chemin du plugin pré-configuré (optionnel)

    Returns:
        (chemin_plugin, backup_dir ou None)
    """
    clear_screen()
    print(c.box_header(_("RESTAURATION DES FICHIERS .bak")))
    print()

    # Si un plugin par défaut est fourni et valide, l'utiliser directement
    if default_plugin_path:
        is_valid, normalized, warning = validate_plugin_path(default_plugin_path)
        if is_valid:
            print(c.success(_("Plugin: {var0}{var1}{var2}").format(var0=c.VALUE, var1=os.path.basename(normalized), var2=c.RESET)))
            print(_("{var0}  Chemin: {normalized}{var2}").format(var0=c.DIM, normalized=normalized, var2=c.RESET))
            print()
        else:
            # Le chemin par défaut est invalide, demander à l'utilisateur
            print(c.warning(_("Plugin par défaut invalide: {warning}").format(warning=warning)))
            print()
            default_plugin_path = ""

    # Si pas de plugin par défaut valide, demander à l'utilisateur
    if not default_plugin_path:
        print(c.title(_("Configuration du plugin")))
        print(c.separator())
        print()
        print(_("{var0}Répertoire du plugin à restaurer:{var1}").format(var0=c.DIM, var1=c.RESET))
        print("{var0}  Exemples: ./piwigoPublish.lrplugin{var1}".format(var0=c.DIM, var1=c.RESET))
        print("{var0}            D:\\Lightroom\\plugin.lrplugin{var1}".format(var0=c.DIM, var1=c.RESET))
        print()

        while True:
            path = input(_("{var0}Chemin du plugin: {var1}").format(var0=c.PROMPT, var1=c.RESET)).strip()

            if not path:
                print(c.error(_("Chemin obligatoire")))
                print()
                continue

            # Utiliser validate_plugin_path pour validation
            is_valid, normalized, warning = validate_plugin_path(path)

            if not is_valid:
                print(c.error(warning))
                print()
                continue

            # Avertissement si pas .lrplugin
            if warning:
                print(c.warning(warning))
                confirm = input(_("{var0}Continuer quand même? [o/N]: {var1}").format(var0=c.PROMPT, var1=c.RESET)).strip().lower()
                if confirm not in ['o', 'oui', 'y', 'yes']:
                    print()
                    continue

            break

        print()
        print(c.success(_("Plugin: {var0}{normalized}{var2}").format(var0=c.VALUE, normalized=normalized, var2=c.RESET)))
        print()
    else:
        # Utiliser le plugin par défaut validé
        normalized = default_plugin_path

    # Chercher les sessions Applicator, puis les sauvegardes hors sessions (repli, ancien
    # format, .lua.bak à côté des fichiers)
    sessions = find_applicator_sessions(normalized)
    sources = find_restore_sources(normalized)
    backup_dir = None

    if sources:
        if sessions:
            print(c.info(_("{var0} session(s) Applicator trouvée(s) dans {var1}/").format(var0=len(sessions), var1=get_i18n_dir())))
        else:
            print(c.warning(_("Aucune session Applicator trouvée dans {var0}/").format(var0=get_i18n_dir())))
        if len(sources) > len(sessions):
            print(c.info(_("{count} autre(s) dossier(s) de sauvegarde trouvé(s)").format(count=len(sources) - len(sessions))))
        print()

        selected = select_backup_session(sources, normalized)
        if selected:
            label, backup_dir = selected
            print()
            print(c.success(_("Sauvegarde sélectionnée : {var0}{var1}{var2}").format(var0=c.VALUE, var1=format_source(label, backup_dir, normalized), var2=c.RESET)))
        else:
            print()
            print(c.warning(_("Restauration annulée")))
            sys.exit(0)
    else:
        print(c.warning(_("Aucune session Applicator trouvée dans {var0}/").format(var0=get_i18n_dir())))

    return normalized, backup_dir


def main():
    """Point d'entrée principal."""
    use_utf8_output()

    # Parser les arguments
    directory = None
    backup_dir = None
    default_plugin = ""

    args = sys.argv[1:]

    if '--help' in args or '-h' in args:
        print(__doc__)
        sys.exit(0)

    # Vérifier si --default-plugin est fourni (depuis LocalizationToolKit.py)
    if '--default-plugin' in args:
        idx = args.index('--default-plugin')
        if idx + 1 < len(args):
            default_plugin = args[idx + 1]
            args.remove('--default-plugin')
            args.remove(default_plugin)

    if args:
        # Mode CLI avec chemin direct
        directory = os.path.normpath(args[0])
        if not os.path.isdir(directory):
            print(c.error(_("Répertoire introuvable: {directory}").format(directory=directory)))
            sys.exit(1)

        # En mode CLI : une seule source est prise d'office ; s'il y en a plusieurs, la
        # choisir (défaut : la première, dernière session s'il y en a une). Aucune source
        # n'est rendue inaccessible, ni choisie à la place de l'utilisateur.
        sources = find_restore_sources(directory)
        if len(sources) > 1:
            selected = select_backup_session(sources, directory)
            if not selected:
                print()
                print(c.warning(_("Restauration annulée")))
                sys.exit(0)
            label, backup_dir = selected
            print()
        elif sources:
            label, backup_dir = sources[0]
        if sources:
            if is_session_label(label):
                print(c.success(_("Session Applicator trouvée: {var0}{var1}{var2}").format(var0=c.VALUE, var1=format_timestamp(label), var2=c.RESET)))
            else:
                print(c.success(_("Sauvegarde sélectionnée : {var0}{var1}{var2}").format(var0=c.VALUE, var1=format_source(label, backup_dir, directory), var2=c.RESET)))
    else:
        # Menu interactif (avec plugin par défaut si fourni)
        directory, backup_dir = interactive_menu(default_plugin)

    # Rechercher les paires
    print(c.separator("=", 60))
    print(c.title(_("RECHERCHE DES FICHIERS .bak")))
    print(c.separator("=", 60))
    print(_("{var0}Plugin{var1}: {var2}{directory}{var4}").format(var0=c.KEY, var1=c.RESET, var2=c.VALUE, directory=directory, var4=c.RESET))

    if backup_dir and _is_beside_source(backup_dir, directory):
        print(_("{var0}Source{var1}: {var2}Legacy (fichiers .bak à côté des .lua){var3}").format(var0=c.KEY, var1=c.RESET, var2=c.DIM, var3=c.RESET))
        pairs = find_source_pairs(backup_dir, directory)
    elif backup_dir:
        print(_("{var0}Source{var1}: {var2}{backup_dir}{var4}").format(var0=c.KEY, var1=c.RESET, var2=c.VALUE, backup_dir=backup_dir, var4=c.RESET))
        pairs = find_source_pairs(backup_dir, directory)
    else:
        pairs = []  # Aucune source : find_restore_sources inclut déjà les .bak à côté des fichiers

    print()

    if not pairs:
        print(c.warning(_("Aucun fichier .bak trouvé")))
        print()
        print(c.info(_("Rien à restaurer")))
        sys.exit(0)

    # Afficher les fichiers trouvés
    print(c.info(_("Fichiers trouvés: {var0}{var1}{var2}").format(var0=c.VALUE, var1=len(pairs), var2=c.RESET)))
    print()

    for lua_path, bak_path in pairs:
        lua_name = os.path.basename(lua_path)
        if os.path.exists(lua_path):
            exists_marker = _("{var0}[REMPLACER]{var1}").format(var0=c.OK, var1=c.RESET)
        else:
            exists_marker = _("{var0}[NOUVEAU]{var1}").format(var0=c.INFO, var1=c.RESET)
        print(f"  {exists_marker} {lua_name}")

    # Confirmation
    print()
    confirm = input(_("{var0}Restaurer ces {var1} fichier(s) ? [o/N]: {var2}").format(var0=c.PROMPT, var1=len(pairs), var2=c.RESET)).strip().lower()
    if confirm not in ['o', 'oui', 'yes', 'y']:
        print()
        print(c.warning(_("Restauration annulée")))
        sys.exit(0)

    # Restaurer
    print()
    print(c.separator("=", 60))
    print(c.title(_("RESTAURATION")))
    print(c.separator("=", 60))
    print()

    restored = restore_files(pairs)

    # Demander si on supprime les .bak
    if restored > 0:
        print()
        delete_confirm = input(_("{var0}Supprimer les fichiers .bak ? [o/N]: {var1}").format(var0=c.PROMPT, var1=c.RESET)).strip().lower()

        if delete_confirm in ['o', 'oui', 'yes', 'y']:
            print()
            print(c.info(_("Suppression des .bak")))
            print()
            deleted = delete_backups(pairs)
            print()
            print(c.success(_("{deleted} fichier(s) .bak supprimé(s)").format(deleted=deleted)))

    # Résumé
    print()
    print(c.separator("=", 60))
    print(c.title(_("RÉSUMÉ")))
    print(c.separator("=", 60))

    print(_("{var0}Fichiers restaurés{var1}: {var2}{restored}{var4}").format(var0=c.KEY, var1=c.RESET, var2=c.VALUE, restored=restored, var4=c.RESET))

    print()
    print(c.success(_("Terminé!")))


if __name__ == "__main__":
    main()
