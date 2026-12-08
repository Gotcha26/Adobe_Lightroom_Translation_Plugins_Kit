#!/usr/bin/env python3
"""
Nom du fichier : LocalizationToolKit.py

Dépendances : core.paths, core.colors, core.i18n, subprocess

Description :
Script principal pour gérer tous les outils de localisation du plugin Lightroom.
Centralise la configuration (chemins), la persistance des paramètres et lance les
différents outils (Extractor, Applicator, Translator, Restore, Delete) depuis
une interface unifiée. Gère également la configuration du plugin et du dossier
temporaire (__i18n_tmp__ par défaut, configurable).

Structure attendue:
    LocalizationToolKit.py      (ce fichier)
    config.json                 (configuration persistante)
    core/                       (modules communs)
    tools/
        ├── extractor/
        ├── applicator/
        ├── translator/
        └── toolbox/

Les outils génèrent leurs sorties dans:
    <plugin>/<temp_dir>/<Outil>/<timestamp_YYYYMMDD_HHMMSS>/

Usage CLI :
    python LocalizationToolkit.py               # Menu interactif
    python LocalizationToolkit.py extract [--yes]
                                                # Lancer Extractor (--yes : mode CLI avec la config)
    python LocalizationToolkit.py apply         # Lancer Applicator (menu)
    python LocalizationToolkit.py apply [--dry-run] [--yes]
                                                # Applicator en CLI (simulation seulement avec --dry-run)
    python LocalizationToolkit.py translate     # Lancer Translator
    python LocalizationToolkit.py restore       # Lancer Restore
    python LocalizationToolkit.py delete        # Nettoyer dossier temporaire
    python LocalizationToolkit.py autosync [--yes]
                                                # AUTOSYNC (confirmation demandée sans --yes)
    python LocalizationToolkit.py config        # Afficher configuration (alias : 7, --config)
    python LocalizationToolkit.py gui [--no-browser]
                                                # Interface graphique web locale (alias : web, 8)
    python LocalizationToolkit.py --help        # Afficher l'aide CLI (alias : -h)

    Alias numériques identiques au menu : 1 extract … 6 autosync, 7 config, 8 gui.
    Codes retour : 0 succès, 1 erreur, 2 option inconnue.

Date : 2026-12-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import os
import sys
import json
import subprocess
import time
from typing import Dict, Optional, List, Tuple

# Ajouter le répertoire courant au path pour importer common
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from core.paths import (
    get_i18n_kit_path, find_latest_tool_output, get_i18n_dir, set_i18n_dir,
    validate_plugin_path, find_git_root, DEFAULT_I18N_DIR
)
from core.cli import clear_screen, use_utf8_output
from core.colors import c
from core.i18n import _, debug_language_detection
from core.defaults import DEFAULT_PREFIX



# =============================================================================
# CONFIGURATION
# =============================================================================

CONFIG_FILE       = "config.json"
CONFIG_LOCAL_FILE = "config.local.json"   # Surcharge locale, ignorée par git

DEFAULT_CONFIG = {
    "plugin_path": "",
    "output_base_dir": "",  # Vide = à côté du script
    "prefix": DEFAULT_PREFIX,
    "lang": "en",
    "temp_dir": DEFAULT_I18N_DIR,  # Nom du dossier temporaire (__i18n_tmp__ par défaut)
    "enable_flip_anim": True,  # 🎬 Lancer Flip-anim.py au démarrage (true = activé, false = désactivé)
    "auto_add_gitignore": True,  # Ajouter automatiquement le dossier temporaire au .gitignore du plugin
    "debug_i18n": False  # Afficher les infos de détection de langue i18n dans l'en-tête
}

TOOL_DIRS = {
    "extractor": "tools/extractor",
    "applicator": "tools/applicator",
    "translator": "tools/translator",
    "tools": "tools/toolbox"
}


# =============================================================================
# GESTIONNAIRE DE CONFIGURATION
# =============================================================================

class ConfigManager:
    """Gère la configuration persistante."""

    def __init__(self, base_dir: str):
        self.base_dir = base_dir
        self.config_path       = os.path.join(base_dir, CONFIG_FILE)
        self.config_local_path = os.path.join(base_dir, CONFIG_LOCAL_FILE)
        self.shared: Dict = {}   # contenu de config.json (versionné)
        self.local: Dict = {}    # contenu de config.local.json (non versionné)
        self.local_readable = True  # False si config.local.json existe mais est illisible
        self.config = self._load()

    @staticmethod
    def _read_json(path: str, message: str) -> Tuple[Dict, bool]:
        """Lit un fichier JSON de configuration.

        Renvoie (données, lisible). Un fichier absent donne ({}, True) : on peut
        le créer. Un fichier présent mais illisible (JSON invalide, racine non-objet,
        erreur d'encodage ou d'E/S) donne ({}, False) : il ne doit jamais être écrasé.
        """
        if not os.path.exists(path):
            return {}, True
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError) as e:  # ValueError couvre JSONDecodeError et UnicodeDecodeError
            print(message.format(error=e))
            return {}, False
        if not isinstance(data, dict):
            print(message.format(error=_("la racine doit être un objet JSON")))
            return {}, False
        return data, True

    # ------------------------------------------------------------------
    # Ordre de priorité :  DEFAULT_CONFIG  <  config.json  <  config.local.json
    # ------------------------------------------------------------------
    def _load(self) -> Dict:
        """Charge la configuration depuis les fichiers JSON.

        config.local.json (si présent) écrase les valeurs de config.json.
        Ce fichier est ignoré par git : utilisez-le pour des surcharges locales.
        Les deux dictionnaires sont conservés séparément (self.shared / self.local)
        afin que save() n'écrive jamais l'un dans l'autre.
        """
        self.shared, _shared_ok = self._read_json(self.config_path, _("Erreur lecture config: {error}"))
        self.local, self.local_readable = self._read_json(
            self.config_local_path, _("Erreur lecture config locale: {error}"))

        config = {**DEFAULT_CONFIG, **self.shared, **self.local}

        # Appliquer le nom du dossier temporaire
        set_i18n_dir(config.get("temp_dir", DEFAULT_I18N_DIR))

        return config

    def _target(self) -> tuple:
        """Renvoie (dictionnaire, chemin) du fichier où écrire les modifications.

        Toujours config.local.json (créé au besoin) : config.json est versionné
        et n'est jamais réécrit par l'application.
        """
        return self.local, self.config_local_path

    def save(self) -> bool:
        """Sauvegarde uniquement config.local.json (jamais config.json).

        Un config.local.json présent mais illisible n'est jamais écrasé.

        Returns:
            True si le fichier a été écrit
        """
        data, path = self._target()
        if not self.local_readable:
            print(c.error(_("{file} est illisible : la modification n'est pas enregistrée. "
                            "Corrigez ou supprimez ce fichier.").format(file=os.path.basename(path))))
            return False
        try:
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(_("Erreur sauvegarde config: {error}").format(error=e))
            return False
        return True

    def get(self, key: str, default=None):
        """Récupère une valeur de configuration."""
        return self.config.get(key, default)

    def set(self, key: str, value) -> bool:
        """Définit une valeur de configuration dans le fichier cible.

        La valeur est toujours appliquée en mémoire (session en cours).

        Returns:
            True si elle a aussi été enregistrée dans config.local.json
        """
        data, path = self._target()
        data[key] = value
        self.config[key] = value
        # save() refuse d'écraser un fichier illisible : la valeur reste en mémoire
        if not self.save():
            return False
        print(_("Configuration mise à jour dans {file}").format(file=os.path.basename(path)))
        return True

    def display(self):
        """Affiche la configuration actuelle."""
        plugin_path = self.config.get('plugin_path', '')
        temp_dir = self.config.get('temp_dir', DEFAULT_I18N_DIR)
        i18n_path = get_i18n_kit_path(plugin_path) if plugin_path else _('(non défini)')

        print()
        print(c.title(_("Configuration actuelle:")))
        print()
        short_plugin = f".../{os.path.basename(plugin_path)}" if plugin_path else f"{c.ERROR}" + _("(non défini)") + f"{c.RESET}"
        print(c.config_line(_("Plugin path"), str(short_plugin)))
        print(c.config_line(_("Dossier temporaire"), str(temp_dir)))
        print(c.config_line(_("Chemin complet"), str(i18n_path)))
        print(c.config_line(_("Préfixe LOC"), str(self.config.get('prefix', DEFAULT_PREFIX))))
        print(c.config_line(_("Langue par défaut"), str(self.config.get('lang', 'en'))))
        print()

        # Afficher les exécutions récentes si le plugin est configuré
        if plugin_path and os.path.isdir(plugin_path):
            self._display_recent_executions(plugin_path)

    def _display_recent_executions(self, plugin_path: str):
        """Affiche les dernières exécutions de chaque outil."""
        print(f"   {c.DIM}" + _("Exécutions récentes dans {dir}/:").format(dir=get_i18n_dir()) + f"{c.RESET}")

        tools = ["Extractor", "Applicator", "Translator"]

        for tool in tools:
            latest = find_latest_tool_output(plugin_path, tool)
            if latest:
                timestamp = os.path.basename(latest)
                formatted = self._format_timestamp(timestamp)
                print(f"     {c.KEY}{tool:20}{c.RESET} : {c.VALUE}{formatted}{c.RESET}")
            else:
                print(f"     {c.KEY}{tool:20}{c.RESET} : {c.DIM}" + _("(aucune)") + f"{c.RESET}")

        print()

    def _format_timestamp(self, timestamp: str) -> str:
        """Formate un timestamp YYYYMMDD_HHMMSS en format lisible."""
        try:
            date_part = timestamp[:8]
            time_part = timestamp[9:15]
            return f"{date_part[:4]}-{date_part[4:6]}-{date_part[6:8]} {time_part[:2]}:{time_part[2:4]}:{time_part[4:6]}"
        except (IndexError, TypeError):
            return timestamp

    def _gitignore_target(self, plugin_path: str) -> Optional[Tuple[str, str]]:
        """Cible .gitignore du dossier temporaire du plugin.

        Remonte depuis le plugin jusqu'à la racine du dépôt git (find_git_root),
        quelle que soit la profondeur du plugin dans le dépôt.

        Args:
            plugin_path: Chemin vers le plugin

        Returns:
            (chemin du .gitignore, ligne à ajouter) ou None si le plugin n'est
            dans aucun dépôt git
        """
        git_root = find_git_root(plugin_path)
        if not git_root:
            return None

        temp_dir = self.config.get("temp_dir", DEFAULT_I18N_DIR)
        relative = os.path.relpath(os.path.abspath(plugin_path), git_root)
        if relative == os.curdir:
            # .git est dans le plugin lui-même
            ignore_line = f"{temp_dir}/"
        else:
            # Plugin dans un sous-dossier du dépôt : chemin relatif à la racine git
            ignore_line = "{relative}/{temp_dir}/".format(relative=relative.replace(os.sep, "/"), temp_dir=temp_dir)
        return os.path.join(git_root, ".gitignore"), ignore_line

    @staticmethod
    def _read_gitignore(gitignore_path: str) -> List[str]:
        """Lignes du .gitignore (sans fin de ligne) ; liste vide s'il n'existe pas."""
        if not os.path.exists(gitignore_path):
            return []
        with open(gitignore_path, 'r', encoding='utf-8') as f:
            return [line.rstrip('\n\r') for line in f.readlines()]

    def add_temp_dir_to_gitignore(self, plugin_path: str) -> bool:
        """Ajoute le dossier temporaire au .gitignore du plugin si nécessaire.

        Args:
            plugin_path: Chemin vers le plugin

        Returns:
            True si ajouté ou déjà présent, False si erreur
        """
        if not self.config.get("auto_add_gitignore", True):
            return True  # Option désactivée, on considère que c'est OK

        if not plugin_path or not os.path.isdir(plugin_path):
            return False

        target = self._gitignore_target(plugin_path)
        if target is None:
            return True  # Pas de dépôt git, rien à faire
        gitignore_path, ignore_line = target
        temp_dir = self.config.get("temp_dir", DEFAULT_I18N_DIR)

        try:
            existing_lines = self._read_gitignore(gitignore_path)

            # Vérifier si déjà présent (avec ou sans / final)
            if ignore_line in existing_lines or temp_dir in existing_lines:
                return True  # Déjà présent

            # Ajouter la ligne
            with open(gitignore_path, 'a', encoding='utf-8') as f:
                # Ajouter une ligne vide si le fichier n'est pas vide et ne se termine pas par une ligne vide
                if existing_lines and existing_lines[-1].strip():
                    f.write('\n')
                f.write("# " + _("Dossier temporaire pour les outils de localisation") + "\n")
                f.write(f"{ignore_line}\n")

            print(f"     {c.OK}[OK]{c.RESET} " + _("Ajouté '{line}' au .gitignore").format(line=ignore_line))
            return True

        except Exception as e:
            print(f"     {c.WARNING}[!]{c.RESET} " + _("Impossible d'ajouter au .gitignore: {error}").format(error=e))
            return False

    def prompt_add_to_gitignore(self, plugin_path: str) -> bool:
        """Demande à l'utilisateur s'il veut ajouter le dossier temporaire au .gitignore.

        Args:
            plugin_path: Chemin vers le plugin

        Returns:
            True si l'utilisateur a accepté et l'ajout a réussi, False sinon
        """
        if not self.config.get("auto_add_gitignore", True):
            return False  # Option désactivée

        if not plugin_path or not os.path.isdir(plugin_path):
            return False

        target = self._gitignore_target(plugin_path)
        if target is None:
            return False  # Pas de dépôt git
        gitignore_path, ignore_line = target
        temp_dir = self.config.get("temp_dir", DEFAULT_I18N_DIR)

        # Vérifier si déjà présent
        try:
            existing_lines = self._read_gitignore(gitignore_path)
        except (OSError, UnicodeDecodeError) as e:
            print(f"     {c.WARNING}[!]{c.RESET} " + _("Impossible de lire le .gitignore: {error}").format(error=e))
            return False
        if ignore_line in existing_lines or temp_dir in existing_lines:
            return False  # Déjà présent, pas besoin de demander

        # Demander à l'utilisateur
        print()
        print(f"{c.WARNING}" + _("Le dossier temporaire '{dir}' n'est pas dans le .gitignore").format(dir=temp_dir) + f"{c.RESET}")
        print(_("Voulez-vous l'ajouter automatiquement ?"))
        print("  " + _("Ligne à ajouter:") + f" {c.VALUE}{ignore_line}{c.RESET}")
        print()
        response = input(f"{c.PROMPT}" + _("Ajouter au .gitignore? [O/n]:") + f" {c.RESET}").strip().lower()

        if response in ['', 'o', 'oui', 'y', 'yes']:
            return self.add_temp_dir_to_gitignore(plugin_path)

        return False

    def check_gitignore_status(self, plugin_path: str) -> str:
        """Vérifie le statut du dossier temporaire dans le .gitignore.

        Args:
            plugin_path: Chemin vers le plugin

        Returns:
            Chaîne de statut formatée pour l'affichage
        """
        if not plugin_path or not os.path.isdir(plugin_path):
            return ""

        target = self._gitignore_target(plugin_path)
        if target is None:
            return f"  {c.DIM}.gitignore: N/A " + _("(pas de dépôt git)") + f"{c.RESET}"
        gitignore_path, ignore_line = target
        temp_dir = self.config.get("temp_dir", DEFAULT_I18N_DIR)

        # Vérifier si le .gitignore existe
        if not os.path.exists(gitignore_path):
            return f"  {c.WARNING}.gitignore: " + _("Absent") + f"{c.RESET}"

        # Vérifier si le dossier temporaire est dans le .gitignore
        try:
            existing_lines = self._read_gitignore(gitignore_path)
        except (OSError, UnicodeDecodeError):
            return f"  {c.ERROR}.gitignore: " + _("Erreur lecture") + f"{c.RESET}"

        # Chercher plusieurs variantes possibles
        found = any(
            line in existing_lines
            for line in [ignore_line, ignore_line.rstrip('/'), temp_dir, f"{temp_dir}/"]
        )

        if found:
            return f"{c.OK}.gitignore: OK{c.RESET}"
        if self.config.get("auto_add_gitignore", True):
            return f"{c.ERROR}" + _("Exception .gitignore - sera ajouté") + f"{c.RESET}"
        return f"{c.WARNING}" + _("Exception .gitignore - manquant") + f"{c.RESET}"


# =============================================================================
# LANCEUR D'OUTILS
# =============================================================================

class ToolLauncher:
    """Lance les différents scripts d'outils."""

    def __init__(self, base_dir: str, config: ConfigManager):
        self.base_dir = base_dir
        self.config = config

    def _get_tool_path(self, category: str, script_name: str) -> Optional[str]:
        """Retourne le chemin complet d'un script."""
        tool_dir = TOOL_DIRS.get(category)
        if not tool_dir:
            return None

        path = os.path.join(self.base_dir, tool_dir, script_name)
        if os.path.exists(path):
            return path

        return None

    def _run_script(self, script_path: Optional[str], args: Optional[List[str]] = None,
                    cwd: Optional[str] = None) -> bool:
        """Exécute un script Python."""
        if not script_path or not os.path.exists(script_path):
            print(_("Script introuvable: {path}").format(path=script_path))
            return False

        # Scripts dans tools/ doivent être lancés avec -m pour préserver
        # le contexte de package nécessaire aux imports relatifs (from .xxx)
        tools_dir = os.path.join(self.base_dir, "tools")
        abs_script = os.path.abspath(script_path)
        if abs_script.startswith(os.path.abspath(tools_dir) + os.sep):
            rel = os.path.relpath(abs_script, self.base_dir)
            module_path = os.path.splitext(rel)[0].replace(os.sep, ".")
            cmd = [sys.executable, "-m", module_path]
            working_dir = cwd or self.base_dir
        else:
            cmd = [sys.executable, script_path]
            working_dir = cwd or os.path.dirname(script_path)

        if args:
            cmd.extend(args)

        try:
            print("\n" + _("Lancement:") + f" {os.path.basename(script_path)}")
            print(_("Répertoire:") + f" {working_dir}")
            print("-" * 60)

            result = subprocess.run(
                cmd,
                cwd=working_dir,
                env={**os.environ, 'PYTHONIOENCODING': 'utf-8'}
            )

            return result.returncode == 0
        except Exception as e:
            print(_("[ERREUR] Erreur exécution: {error}").format(error=e))
            return False

    def run_extractor(self, interactive: bool = True) -> bool:
        """Lance l'extracteur."""
        script = self._get_tool_path("extractor", "main.py")

        if not script:
            print(_("Erreur: Script Extractor introuvable"))
            return False

        if interactive:
            # Passer le plugin_path en tant que valeur par defaut
            plugin_path = self.config.get("plugin_path", "")
            if plugin_path and os.path.isdir(plugin_path):
                return self._run_script(script, ["--default-plugin", plugin_path])
            return self._run_script(script)
        else:
            # Mode CLI avec config
            plugin_path = self.config.get("plugin_path")
            prefix = self.config.get("prefix", DEFAULT_PREFIX)
            lang = self.config.get("lang", "en")
            output_dir = self.config.get("output_base_dir")

            args = [
                "--plugin-path", plugin_path,
                "--prefix", prefix,
                "--lang", lang
            ]
            if output_dir:
                args.extend(["--output-dir", output_dir])

            return self._run_script(script, args)

    def run_applicator(self, interactive: bool = True, dry_run: bool = False,
                       assume_yes: bool = False) -> bool:
        """Lance l'applicateur.

        Args:
            interactive: Menu de l'Applicator (sinon mode CLI avec la config)
            dry_run: Mode CLI : transmet --dry-run (seulement si demandé)
            assume_yes: Mode CLI : transmet --yes (seulement si demandé)
        """
        script = self._get_tool_path("applicator", "main.py")

        if not script:
            print(_("Erreur: Script Applicator introuvable"))
            return False

        if interactive:
            # Passer le plugin_path en tant que valeur par defaut
            plugin_path = self.config.get("plugin_path", "")
            if plugin_path and os.path.isdir(plugin_path):
                return self._run_script(script, ["--default-plugin", plugin_path])
            return self._run_script(script)
        else:
            plugin_path = self.config.get("plugin_path")
            extraction_dir = self.find_latest_extraction()

            if not extraction_dir:
                print(_("[ERREUR] Aucune extraction précédente. Lancez d'abord l'Extractor."))
                return False

            args = [
                "--plugin-path", plugin_path,
                "--extraction-dir", extraction_dir,
            ]
            if dry_run:
                args.append("--dry-run")
            if assume_yes:
                args.append("--yes")

            return self._run_script(script, args)

    def run_translation_manager(self, interactive: bool = True) -> bool:
        """Lance le gestionnaire de traductions."""
        script = self._get_tool_path("translator", "main.py")

        if not script:
            print(_("Erreur: Script Translator introuvable"))
            return False

        if interactive:
            # Passer le plugin_path en tant que valeur par défaut
            plugin_path = self.config.get("plugin_path", "")
            if plugin_path and os.path.isdir(plugin_path):
                return self._run_script(script, ["--default-plugin", plugin_path])
            return self._run_script(script)
        else:
            # Mode CLI avec config
            plugin_path = self.config.get("plugin_path")
            if not plugin_path:
                print(_("[ERREUR] Plugin non configuré."))
                return False

            # Seule commande Translator utilisable sans paramètre supplémentaire
            args = ["autosync", "--plugin-path", plugin_path]
            return self._run_script(script, args)


    def run_restore_backup(self) -> bool:
        """Lance la restauration des backups."""
        script = self._get_tool_path("tools", "restore_backup.py")

        if not script:
            print(_("Erreur: Script Restore introuvable"))
            return False

        # Passer le plugin_path en tant que valeur par défaut
        plugin_path = self.config.get("plugin_path", "")
        if plugin_path and os.path.isdir(plugin_path):
            return self._run_script(script, ["--default-plugin", plugin_path])
        return self._run_script(script)

    def run_delete_temp_dir(self) -> bool:
        """Lance la suppression du dossier temporaire."""
        script = self._get_tool_path("tools", "delete_temp_dir.py")

        if not script:
            print(_("Erreur: Script Delete introuvable"))
            return False

        # Passer le plugin_path en tant que valeur par défaut
        plugin_path = self.config.get("plugin_path", "")
        if plugin_path and os.path.isdir(plugin_path):
            return self._run_script(script, ["--default-plugin", plugin_path])
        return self._run_script(script)

    def find_latest_extraction(self) -> Optional[str]:
        """Trouve le dossier d'extraction le plus récent dans __i18n_tmp__."""
        plugin_path = self.config.get("plugin_path")
        if not plugin_path or not os.path.isdir(plugin_path):
            return None

        # Utiliser la fonction commune pour trouver la dernière extraction
        return find_latest_tool_output(plugin_path, "Extractor")

    def run_flip_anim(self) -> bool:
        """Lance l'animation Flip-anim.py.

        🎬 Cette animation s'exécute au démarrage du menu interactif.
        """
        script = os.path.join(self.base_dir, "assets", "flip_anim.py")
        return self._run_script(script)

    def run_gui(self, open_browser: bool = True) -> bool:
        """Lance l'interface graphique web locale et bloque jusqu'à Ctrl+C.

        Le port vient de TOOLKIT_GUI_PORT (0 par défaut : port libre choisi par le système).

        Args:
            open_browser: Si True, ouvre le navigateur par défaut sur l'interface.
        """
        raw_port = os.environ.get("TOOLKIT_GUI_PORT", "0")
        try:
            port = int(raw_port)
            if not 0 <= port <= 65535:
                raise ValueError(raw_port)
        except ValueError:
            print(_("[ERREUR] TOOLKIT_GUI_PORT invalide: {port}").format(port=raw_port))
            return False

        from gui.server import GuiServer  # import paresseux (évite les cycles)

        try:
            server = GuiServer(self.base_dir, port, open_browser)
            server.start()
        except OSError as exc:
            print(_("[ERREUR] Impossible de démarrer l'interface (port {port} occupé ?): {error}").format(
                port=port, error=exc))
            return False

        print(_("Interface ouverte : {url}").format(url=server.url))
        print(_("Ctrl+C pour arrêter"))
        # Une action redirige stdout vers son journal : le terminal est mémorisé avant
        console = sys.stdout
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print(file=console)
            self._stop_gui(server, console)
            print(_("Interface fermée"))
        else:
            self._stop_gui(server, console)
        return True

    @staticmethod
    def _stop_gui(server, console=None) -> None:
        """Arrête le serveur de la GUI sans couper une action en cours : attend d'abord sa fin.

        Le verrou des actions est tenu pendant l'arrêt, pour qu'aucune action ne démarre entre la
        fin de l'attente et l'arrêt du serveur. Le message d'attente va sur `console` (le
        terminal), car stdout est redirigé vers le journal de l'action en cours.
        """
        from gui.jobs import Busy  # import paresseux (comme GuiServer)

        console = console or sys.stdout
        announced = False
        try:
            while True:
                try:
                    with server.jobs.exclusive():
                        server.shutdown()
                    return
                except Busy:
                    job = server.jobs.current()
                    if job is None:
                        # Opération courte (analyse, enregistrement) : on retente aussitôt après
                        time.sleep(0.05)
                        continue
                    if not announced:
                        print(_("Action en cours, attente de la fin… (Ctrl+C à nouveau pour forcer l'arrêt)"),
                              file=console, flush=True)
                        announced = True
                    # Attente par tranches : reste interruptible sous Windows
                    server.jobs.wait(job.id, 0.5)
        except KeyboardInterrupt:
            # Second Ctrl+C : arrêt immédiat du serveur, sans attendre l'action
            print(_("Arrêt forcé"), file=console, flush=True)
            server.shutdown()

    def run_autosync(self, assume_yes: bool = False) -> bool:
        """Lance la commande AUTOSYNC du Translator.

        Args:
            assume_yes: Si True (--yes donné par l'utilisateur), transmet --yes :
                les remplacements Lua sont appliqués sans demander confirmation.
        """
        script = self._get_tool_path("translator", "main.py")

        if not script:
            print(_("Erreur: Script Translator introuvable"))
            return False

        plugin_path = self.config.get("plugin_path", "")
        if not plugin_path or not os.path.isdir(plugin_path):
            print(_("Plugin non configuré!"))
            return False

        args = ["autosync", "--plugin-path", plugin_path]
        if assume_yes:
            args.append("--yes")
        return self._run_script(script, args)


# =============================================================================
# MENU PRINCIPAL
# =============================================================================

class MainMenu:
    """Menu principal interactif."""

    def __init__(self):
        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        self.config = ConfigManager(self.base_dir)
        self.launcher = ToolLauncher(self.base_dir, self.config)

    def clear_screen(self):
        """Efface l'écran, seulement sur un terminal."""
        clear_screen()

    def has_translated_strings(self) -> bool:
        """Détecte si le plugin contient au moins un fichier TranslatedStrings_xx.txt."""
        plugin = self.config.get("plugin_path", "")
        if not plugin or not os.path.isdir(plugin):
            return False

        # Chercher les fichiers TranslatedStrings_xx.txt à la racine du plugin
        for filename in os.listdir(plugin):
            if filename.startswith("TranslatedStrings_") and filename.endswith(".txt"):
                return True

        return False

    def print_header(self):
        """Affiche l'en-tête."""
        print()
        print(c.box_header("LIGHTROOM PLUGIN LOCALIZATION TOOLKIT"))

        # Afficher le plugin configuré
        plugin = self.config.get("plugin_path", "")
        if plugin and os.path.isdir(plugin):
            plugin_name = os.path.basename(plugin)

            # Afficher le statut .gitignore sur la même ligne
            gitignore_status = self.config.check_gitignore_status(plugin)
            if gitignore_status:
                # Le statut commence par des espaces, on les supprime et on ajoute le séparateur
                compact_status = gitignore_status.strip()
                print(f"  Plugin: {c.VALUE}{plugin_name}{c.RESET} [{c.OK}OK{c.RESET}] | {compact_status}")
            else:
                print(f"  Plugin: {c.VALUE}{plugin_name}{c.RESET} [{c.OK}OK{c.RESET}]")
        else:
            print(f"  {c.WARNING}" + _("Plugin non configuré ou introuvable") + f"{c.RESET}")

        # Debug i18n conditionnel
        if self.config.get("debug_i18n", False):
            print()
            for line in debug_language_detection().splitlines():
                print(f"  {c.DIM}{line}{c.RESET}")

        print()

    def print_menu(self):
        """Affiche le menu principal."""
        print(c.title(_("OUTILS DE LOCALISATION")))
        print(c.separator())
        print(c.menu_option("1", _("Extractor      - Extraire les chaînes")))
        print(c.menu_option("2", _("Applicator     - Appliquer les localisations")))
        print(c.menu_option("3", _("Translator     - Gérer les traductions")))
        print(c.menu_option("4", _("Restore        - Restaurer les backups")))
        print(c.menu_option("5", f"{c.WARNING}" + _("Supprimer") + f"{c.RESET}      - " + _("Nettoyer le dossier temporaire")))

        # Numérotation fixe : 6 = AUTO-SYNC (grisé sans TranslatedStrings_xx.txt), 7 = Configuration
        print()
        print(c.title(_("MISE A JOUR EXPRESS")))
        print(c.separator())
        if self.has_translated_strings():
            print(c.menu_option("6", _("AUTO-SYNC ⭐    - Maintenir à jour")))
            print("                       " + _("(code lua + traductions)"))
        else:
            print(f"  {c.DIM}6. " + _("AUTO-SYNC      - Maintenir à jour") + " "
                  + _("(aucun TranslatedStrings)") + f"{c.RESET}")
        print()
        print(c.title(_("CONFIGURATION")))
        print(c.separator())
        print(c.menu_option("7", _("Configuration du plugin")))
        print(c.menu_option("8", _("Interface graphique (navigateur)")))

        print()
        print(c.menu_option("0", _("Quitter")))
        print()

    @staticmethod
    def print_setting_result(saved: bool, message: str):
        """Confirme une modification de configuration (retour de ConfigManager.set).

        Non enregistrée (config.local.json illisible ou écriture impossible) :
        la valeur ne vaut que pour la session en cours, ce que dit le message.
        """
        if saved:
            print(c.success(message))
        else:
            print(c.warning(_("{message} (pour cette session uniquement)").format(message=message)))

    def input_plugin_path(self):
        """Configure le chemin du plugin."""
        print()
        print(c.title(_("Configuration du chemin du plugin")))
        print(c.separator())

        current = self.config.get("plugin_path", "")
        if current:
            print(_("Actuel:") + f" {c.VALUE}{current}{c.RESET}")
            print()

        print(_("Exemples:"))
        print(f"  {c.VALUE}D:\\Lightroom\\plugin.lrplugin{c.RESET}")
        print(f"  {c.VALUE}./piwigoPublish.lrplugin{c.RESET}")
        print()

        path = input(c.prompt(_("Nouveau chemin (ENTRÉE pour garder):") + " ")).strip()

        if path:
            is_valid, normalized, warning = validate_plugin_path(path)

            if not is_valid:
                print(c.error(warning))
                return

            # Avertissement si pas .lrplugin
            if warning:
                print(c.warning(warning))
                print("            " + _("Les plugins Lightroom doivent se terminer par .lrplugin"))
                confirm = input(c.prompt(_("Continuer quand même? [o/N]:") + " ")).strip().lower()
                if confirm not in ['o', 'oui', 'y', 'yes']:
                    print(c.error(_("Configuration annulée")))
                    return

            saved = self.config.set("plugin_path", normalized)
            self.print_setting_result(saved, _("Plugin configuré: {path}").format(path=normalized))

            # Afficher le chemin du dossier temporaire
            i18n_path = get_i18n_kit_path(normalized)
            print("     " + _("Sorties dans:") + f" {c.VALUE}{i18n_path}{c.RESET}")
        else:
            print(c.success(_("Chemin inchangé")))

    def input_temp_dir(self):
        """Configure le nom du dossier temporaire."""
        print()
        print(c.title(_("Configuration du dossier temporaire")))
        print(c.separator())

        current = self.config.get("temp_dir", DEFAULT_I18N_DIR)
        print(_("Actuel:") + f" {c.VALUE}{current}{c.RESET}")
        print()
        print(_("Ce dossier est créé dans le plugin pour stocker les"))
        print(_("fichiers générés par les outils (extractions, backups, etc.)"))
        print()
        print(_("Exemples:") + f" {c.VALUE}__i18n_tmp__{c.RESET}, {c.VALUE}__i18n_kit__{c.RESET}, {c.VALUE}.i18n_work{c.RESET}")
        print()

        invalid_chars = '<>:"/\\|?*'
        while True:
            name = input(c.prompt(_("Nouveau nom (ENTRÉE pour garder):") + " ")).strip()

            if not name:
                print(c.success(_("Nom inchangé")))
                return

            if any(char in name for char in invalid_chars):
                print(c.error(_("Caractères invalides dans le nom: {chars}").format(chars=invalid_chars)))
                continue

            saved = self.config.set("temp_dir", name)
            set_i18n_dir(name)
            self.print_setting_result(saved, _("Dossier temporaire: {name}").format(name=name))

            plugin_path = self.config.get("plugin_path", "")
            if plugin_path:
                print("     " + _("Nouveau chemin:") + f" {c.VALUE}{get_i18n_kit_path(plugin_path)}{c.RESET}")
            return

    def configure_paths(self):
        """Menu de configuration avec affichage et édition des paramètres."""
        self.clear_screen()
        print()
        print(c.box_header("CONFIGURATION"))
        print()

        # Afficher la configuration actuelle
        plugin_path = self.config.get('plugin_path', '')
        temp_dir = self.config.get('temp_dir', DEFAULT_I18N_DIR)
        i18n_path = get_i18n_kit_path(plugin_path) if plugin_path else _('(non défini)')
        prefix = self.config.get('prefix', DEFAULT_PREFIX)
        lang = self.config.get('lang', 'en')
        auto_gitignore = self.config.get("auto_add_gitignore", True)
        enable_flip = self.config.get("enable_flip_anim", True)
        debug_i18n = self.config.get("debug_i18n", False)

        print(c.title(_("Paramètres actuels:")))
        print()
        short_plugin = f".../{os.path.basename(plugin_path)}" if plugin_path else f"{c.ERROR}" + _("(non défini)") + f"{c.RESET}"
        print(c.config_line("1. " + _("Plugin path"), str(short_plugin)))
        print(c.config_line("2. " + _("Dossier temporaire"), str(temp_dir)))
        print(c.config_line("   " + _("Chemin complet"), str(i18n_path)))

        # Auto-ajout .gitignore
        gitignore_status = f"{c.OK}" + _("activé") + f"{c.RESET}" if auto_gitignore else f"{c.DIM}" + _("désactivé") + f"{c.RESET}"
        print(c.config_line("3. " + _("Auto-ajout .gitignore"), str(gitignore_status)))

        # Animation
        flip_status = f"{c.OK}" + _("activée") + f"{c.RESET}" if enable_flip else f"{c.DIM}" + _("désactivée") + f"{c.RESET}"
        print(c.config_line("4. " + _("Animation au démarrage"), str(flip_status)))

        print(c.config_line("5. " + _("Préfixe LOC"), str(prefix)))
        print(c.config_line("6. " + _("Langue par défaut"), str(lang)))

        # Debug i18n
        debug_status = f"{c.OK}" + _("activé") + f"{c.RESET}" if debug_i18n else f"{c.DIM}" + _("désactivé") + f"{c.RESET}"
        print(c.config_line("7. " + _("Debug i18n"), str(debug_status)))
        print()

        # Afficher les exécutions récentes si le plugin est configuré
        if plugin_path and os.path.isdir(plugin_path):
            print(f"   {c.DIM}" + _("Exécutions récentes dans {dir}/:").format(dir=get_i18n_dir()) + f"{c.RESET}")
            tools = ["Extractor", "Applicator", "Translator"]
            for tool in tools:
                latest = find_latest_tool_output(plugin_path, tool)
                if latest:
                    timestamp = os.path.basename(latest)
                    formatted = self.config._format_timestamp(timestamp)
                    print(f"     {c.KEY}{tool:20}{c.RESET} : {c.VALUE}{formatted}{c.RESET}")
                else:
                    print(f"     {c.KEY}{tool:20}{c.RESET} : {c.DIM}" + _("(aucune)") + f"{c.RESET}")
            print()

        print(c.separator())
        print(f"{c.DIM}" + _("Entrez le numéro d'un paramètre pour le modifier, ou 0 pour revenir") + f"{c.RESET}")
        print()

        choice = input(c.prompt(_("Votre choix:") + " (0-7): ")).strip()

        if choice == '0':
            # Retour au menu principal sans validation
            return
        elif choice == '1':
            self.input_plugin_path()
        elif choice == '2':
            self.input_temp_dir()
        elif choice == '3':
            # Toggle auto-ajout .gitignore
            current = self.config.get("auto_add_gitignore", True)
            new_value = not current
            saved = self.config.set("auto_add_gitignore", new_value)
            status = _("activé") if new_value else _("désactivé")
            self.print_setting_result(saved, _("Auto-ajout au .gitignore: {status}").format(status=status))
            print()
            temp_dir_name = self.config.get('temp_dir', DEFAULT_I18N_DIR)
            if new_value:
                print(_("Le dossier '{dir}' sera automatiquement ajouté au .gitignore du plugin").format(dir=temp_dir_name))
            else:
                print(_("Le dossier '{dir}' ne sera pas ajouté automatiquement au .gitignore").format(dir=temp_dir_name))
        elif choice == '4':
            # Toggle animation Flip-anim
            current = self.config.get("enable_flip_anim", True)
            new_value = not current
            saved = self.config.set("enable_flip_anim", new_value)
            status = _("activée") if new_value else _("désactivée")
            self.print_setting_result(saved, _("Animation au démarrage: {status}").format(status=status))
        elif choice == '5':
            # Modifier le préfixe
            print()
            print(c.title(_("Préfixe de localisation")))
            print(c.separator())
            print(_("Actuel:") + f" {c.VALUE}{prefix}{c.RESET}")
            print()
            new_prefix = input(c.prompt(_("Nouveau préfixe (ENTRÉE pour garder):") + " ")).strip()
            if new_prefix:
                saved = self.config.set("prefix", new_prefix)
                self.print_setting_result(saved, _("Préfixe: {prefix}").format(prefix=new_prefix))
            else:
                print(c.success(_("Préfixe inchangé")))
        elif choice == '6':
            # Modifier la langue
            print()
            print(c.title(_("Langue par défaut")))
            print(c.separator())
            print(_("Actuelle:") + f" {c.VALUE}{lang}{c.RESET}")
            print()
            print(_("Exemples:") + f" {c.VALUE}en{c.RESET}, {c.VALUE}fr{c.RESET}, {c.VALUE}es{c.RESET}, {c.VALUE}de{c.RESET}")
            print()
            new_lang = input(c.prompt(_("Nouvelle langue (ENTRÉE pour garder):") + " ")).strip()
            if new_lang:
                saved = self.config.set("lang", new_lang)
                self.print_setting_result(saved, _("Langue: {lang}").format(lang=new_lang))
            else:
                print(c.success(_("Langue inchangée")))
        elif choice == '7':
            # Toggle debug i18n
            current = self.config.get("debug_i18n", False)
            new_value = not current
            saved = self.config.set("debug_i18n", new_value)
            status = _("activé") if new_value else _("désactivé")
            self.print_setting_result(saved, _("Debug i18n: {status}").format(status=status))

        input(f"\n{c.DIM}" + _("Appuyez sur ENTRÉE pour continuer...") + f"{c.RESET}")

    def run(self):
        """Boucle principale du menu."""
        while True:
            self.clear_screen()
            self.print_header()
            self.print_menu()

            choice = input(c.prompt(_("Votre choix:") + " (0-8): ")).strip()

            if choice == '0':
                print("\n" + _("Au revoir!"))
                break
            elif choice == '1':
                # Vérifier plugin
                plugin = self.config.get("plugin_path")
                if not plugin or not os.path.isdir(plugin):
                    print(c.warning(_("Plugin non configuré!")))
                    self.input_plugin_path()
                else:
                    # Demander d'ajouter au .gitignore si nécessaire
                    self.config.prompt_add_to_gitignore(plugin)
                    self.launcher.run_extractor()
                input(f"\n{c.DIM}" + _("Appuyez sur ENTRÉE pour continuer...") + f"{c.RESET}")
            elif choice == '2':
                plugin = self.config.get("plugin_path")
                if not plugin or not os.path.isdir(plugin):
                    print(c.warning(_("Plugin non configuré!")))
                    self.input_plugin_path()
                else:
                    # Demander d'ajouter au .gitignore si nécessaire
                    self.config.prompt_add_to_gitignore(plugin)
                    self.launcher.run_applicator()
                input(f"\n{c.DIM}" + _("Appuyez sur ENTRÉE pour continuer...") + f"{c.RESET}")
            elif choice == '3':
                plugin = self.config.get("plugin_path")
                # Demander d'ajouter au .gitignore si nécessaire
                if plugin and os.path.isdir(plugin):
                    self.config.prompt_add_to_gitignore(plugin)
                self.launcher.run_translation_manager()
                input(f"\n{c.DIM}" + _("Appuyez sur ENTRÉE pour continuer...") + f"{c.RESET}")
            elif choice == '4':
                self.launcher.run_restore_backup()
                input(f"\n{c.DIM}" + _("Appuyez sur ENTRÉE pour continuer...") + f"{c.RESET}")
            elif choice == '5':
                self.launcher.run_delete_temp_dir()
                input(f"\n{c.DIM}" + _("Appuyez sur ENTRÉE pour continuer...") + f"{c.RESET}")
            elif choice == '6':
                # AUTO-SYNC : disponible seulement si des TranslatedStrings_xx.txt existent
                if self.has_translated_strings():
                    self.launcher.run_autosync()
                else:
                    print(c.warning(_("AUTO-SYNC indisponible : aucun fichier TranslatedStrings_xx.txt "
                                      "à la racine du plugin.")))
                    print(_("  → Première installation : lancez l'Extractor (1), puis la commande "
                            "INSTALL du Translator (3)."))
                input(f"\n{c.DIM}" + _("Appuyez sur ENTRÉE pour continuer...") + f"{c.RESET}")
            elif choice == '7':
                self.configure_paths()
            elif choice == '8':
                self.launcher.run_gui()
                # La GUI a pu modifier config.local.json : le menu repart de la configuration enregistrée
                self.config = ConfigManager(self.base_dir)
                self.launcher = ToolLauncher(self.base_dir, self.config)
                input(f"\n{c.DIM}" + _("Appuyez sur ENTRÉE pour continuer...") + f"{c.RESET}")
            else:
                print(c.error(_("Choix invalide")))
                input(f"{c.DIM}" + _("Appuyez sur ENTRÉE pour continuer...") + f"{c.RESET}")


# =============================================================================
# POINT D'ENTRÉE
# =============================================================================

# Options CLI acceptées après chaque commande du lanceur (prise en charge réelle) :
# toute autre option est refusée (code 2) au lieu d'être ignorée en silence
CLI_OPTIONS = ("--dry-run", "--yes", "--no-browser")
COMMAND_OPTIONS = {
    'extract': ("--yes",),
    'apply': ("--dry-run", "--yes"),
    'translate': (),
    'restore': (),
    'delete': (),
    'autosync': ("--yes",),
    'config': (),
    'gui': ("--no-browser",),
}
COMMAND_ALIASES = {
    'extract': 'extract', 'extractor': 'extract', '1': 'extract',
    'apply': 'apply', 'applicator': 'apply', '2': 'apply',
    'translate': 'translate', 'translation': 'translate', '3': 'translate',
    'restore': 'restore', '4': 'restore',
    'delete': 'delete', 'clean': 'delete', '5': 'delete',
    'autosync': 'autosync', '6': 'autosync',
    '--config': 'config', 'config': 'config', '7': 'config',
    'gui': 'gui', 'web': 'gui', '8': 'gui',
}


def print_cli_usage():
    """Affiche l'aide du mode CLI du lanceur."""
    print("\n" + _("Usage:"))
    print("  python LocalizationToolKit.py                     # " + _("Menu interactif"))
    print("  python LocalizationToolKit.py extract   (1) [--yes]  # " + _("Lancer Extractor"))
    print("  python LocalizationToolKit.py apply     (2)       # " + _("Lancer Applicator (menu)"))
    print("  python LocalizationToolKit.py apply [--dry-run] [--yes]  # "
          + _("Appliquer en CLI (simulation seulement avec --dry-run)"))
    print("  python LocalizationToolKit.py translate (3)       # " + _("Lancer Translator"))
    print("  python LocalizationToolKit.py restore   (4)       # " + _("Lancer Restore"))
    print("  python LocalizationToolKit.py delete    (5)       # " + _("Supprimer dossier temporaire"))
    print("  python LocalizationToolKit.py autosync  (6) [--yes]  # "
          + _("Mettre à jour plugin + langues (AUTOSYNC)"))
    print("  python LocalizationToolKit.py config    (7)       # " + _("Afficher config"))
    print("  python LocalizationToolKit.py gui       (8) [--no-browser]  # "
          + _("Interface graphique (navigateur)"))
    print("  python LocalizationToolKit.py --help    (-h)      # " + _("Afficher cette aide"))
    print("\n" + _("Codes retour : 0 succès, 1 erreur, 2 option inconnue ou non prise en charge."))


def main():
    """Point d'entrée principal."""
    use_utf8_output()

    # Mode CLI?
    if len(sys.argv) > 1:
        cmd = sys.argv[1].lower()
        extra = sys.argv[2:]

        if cmd in ("-h", "--help", "help"):
            print_cli_usage()
            sys.exit(0)

        # Options acceptées après la commande ; elles ne sont transmises aux
        # outils que si l'utilisateur les a tapées
        unknown = [arg for arg in extra if arg not in CLI_OPTIONS]
        if unknown:
            print(_("Option inconnue: {option}").format(option=" ".join(unknown)))
            print_cli_usage()
            sys.exit(2)

        # Option connue mais non prise en charge par la commande : refus explicite
        command = COMMAND_ALIASES.get(cmd)
        if command is not None:
            unsupported = [arg for arg in extra if arg not in COMMAND_OPTIONS[command]]
            if unsupported:
                print(_("Option non prise en charge par la commande {cmd}: {option}").format(
                    cmd=cmd, option=" ".join(unsupported)))
                print_cli_usage()
                sys.exit(2)
        dry_run = "--dry-run" in extra
        assume_yes = "--yes" in extra

        base_dir = os.path.dirname(os.path.abspath(__file__))
        config = ConfigManager(base_dir)
        launcher = ToolLauncher(base_dir, config)

        if command == 'extract':
            success = launcher.run_extractor(interactive=not extra)
        elif command == 'apply':
            success = launcher.run_applicator(interactive=not extra, dry_run=dry_run, assume_yes=assume_yes)
        elif command == 'translate':
            success = launcher.run_translation_manager()
        elif command == 'restore':
            success = launcher.run_restore_backup()
        elif command == 'delete':
            success = launcher.run_delete_temp_dir()
        elif command == 'autosync':
            success = launcher.run_autosync(assume_yes=assume_yes)
        elif command == 'config':
            config.display()
            success = True
        elif command == 'gui':
            success = launcher.run_gui(open_browser="--no-browser" not in extra)
        else:
            print(_("Commande inconnue: {cmd}").format(cmd=cmd))
            print_cli_usage()
            success = False

        sys.exit(0 if success else 1)

    # Mode menu interactif
    menu = MainMenu()

    # 🎬 Lancer l'animation au démarrage (si activée dans config.json et si
    # la sortie est un terminal)
    if menu.config.get("enable_flip_anim", True) and sys.stdout.isatty():
        menu.launcher.run_flip_anim()

    menu.run()


if __name__ == "__main__":
    main()
