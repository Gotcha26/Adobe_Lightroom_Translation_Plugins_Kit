#!/usr/bin/env python3
"""
Nom du fichier : menu.py

Dépendances : core.paths, core.colors, core.menu_helpers, core.i18n

Description :
Interface menu interactive pour Applicator. Approche "Ready to go" : affiche
la configuration complète et permet de lancer directement ou d'éditer des
options spécifiques (chemin du plugin, dossier extraction, mode simulation,
sauvegardes).

Usage CLI :
    Non pourvu

Date : 2026-11-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import os
import sys
from typing import Tuple, Optional

# Ajouter la racine du projet au path pour importer core
# (remonter de 2 niveaux: tools/xxx/ -> tools/ -> racine)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from core.paths import (
    TOOL_FOLDER_NAMES, find_latest_tool_output, validate_plugin_path, get_i18n_dir, display_relative,
)
from core.cli import clear_screen
from core.colors import c
from core.menu_helpers import choose_tool_output_dir
from core.i18n import _



class ApplicatorMenu:
    """Menu interactif pour configurer l'application des localisations."""

    def __init__(self, default_plugin_path: str = ""):
        """
        Initialise le menu avec des valeurs par défaut.

        Args:
            default_plugin_path: Chemin du plugin pré-configuré (depuis LocalisationToolKit)
        """
        self.plugin_path = ""
        self.extraction_dir = ""
        self.dry_run = False  # Par défaut: modifications réelles
        self.create_backup = True  # Par défaut: sauvegardes activées

        # Valider et appliquer le chemin par défaut
        if default_plugin_path:
            is_valid, normalized, _ = validate_plugin_path(default_plugin_path)
            if is_valid:
                self.plugin_path = normalized
                # Auto-détecter l'extraction
                self._auto_detect_extraction()

    def _auto_detect_extraction(self):
        """Auto-détecte le dossier d'extraction le plus récent."""
        if self.plugin_path:
            latest = find_latest_tool_output(self.plugin_path, "Extractor")
            if latest:
                self.extraction_dir = latest

    def clear_screen(self):
        """Efface l'écran, seulement sur un terminal."""
        clear_screen()

    def print_header(self):
        """Affiche l'en-tête du menu."""
        print()
        print(c.box_header(_("APPLICATOR - Application des localisations")))
        print()

    def is_ready(self) -> bool:
        """Vérifie si la configuration est prête pour lancer l'application."""
        return (
            bool(self.plugin_path and os.path.isdir(self.plugin_path)) and
            bool(self.extraction_dir and os.path.isdir(self.extraction_dir))
        )

    def _shorten_extraction_path(self, extraction_path: str) -> str:
        """
        Raccourcit le chemin d'extraction en remplaçant la partie du plugin par <plugin>.

        Args:
            extraction_path: Chemin complet d'extraction

        Returns:
            Chemin raccourci
        """
        return display_relative(extraction_path, self.plugin_path)

    def print_config(self):
        """Affiche la configuration actuelle."""
        print(c.title(_("Configuration:")))
        print()

        # Plugin path
        if self.plugin_path:
            if os.path.isdir(self.plugin_path):
                status = f"{c.OK}OK{c.RESET}"
            else:
                status = f"{c.ERROR}" + _("INTROUVABLE") + f"{c.RESET}"
            short_path = os.path.basename(self.plugin_path)
            print(c.config_line("1. " + _("Plugin"), ".../{short_path} {var1}[{var2}{status}{var4}]{var5}".format(short_path=short_path, var1=c.VALUE, var2=c.RESET, status=status, var4=c.VALUE, var5=c.RESET)))
        else:
            print(c.config_line("1. " + _("Plugin"), f"{c.ERROR}" + _("(non défini - REQUIS)") + f"{c.RESET}"))

        # Dossier extraction
        if self.extraction_dir:
            if os.path.isdir(self.extraction_dir):
                # Vérifier que replacements.json existe
                replacements_file = os.path.join(self.extraction_dir, "replacements.json")
                if os.path.exists(replacements_file):
                    status = f"{c.OK}OK{c.RESET}"
                else:
                    status = f"{c.WARNING}" + _("replacements.json manquant") + f"{c.RESET}"
                # Raccourcir le chemin affiché
                display_path = self._shorten_extraction_path(self.extraction_dir)
                print(c.config_line("2. " + _("Extraction"), f"{display_path} {c.VALUE}[{c.RESET}{status}{c.VALUE}]{c.RESET}"))
            else:
                display_path = self._shorten_extraction_path(self.extraction_dir)
                print(c.config_line("2. " + _("Extraction"), f"{display_path} [{c.ERROR}" + _("INTROUVABLE") + f"{c.RESET}]"))
        else:
            print(c.config_line("2. " + _("Extraction"), f"{c.ERROR}" + _("(non défini - REQUIS)") + f"{c.RESET}"))

        # Mode dry-run
        if self.dry_run:
            dry_display = f"{c.WARNING}" + _("Oui (SIMULATION)") + f"{c.RESET}"
        else:
            dry_display = f"{c.OK}" + _("Non (modifications réelles)") + f"{c.RESET}"
        print(c.config_line("3. " + _("Mode simulation"), dry_display))

        # Sauvegardes
        if self.create_backup:
            backup_display = f"{c.OK}" + _("Oui (recommandé)") + f"{c.RESET}"
        else:
            backup_display = f"{c.WARNING}" + _("Non") + f"{c.RESET}"
        print(c.config_line("4. " + _("Sauvegardes .bak"), backup_display))

        # Sortie Applicator
        if self.plugin_path:
            output_path = "<plugin>/{i18n}/{tool}/<timestamp>/".format(
                i18n=get_i18n_dir(), tool=TOOL_FOLDER_NAMES["Applicator"])
            print(c.config_line("   " + _("Sortie"), f"{c.DIM}{output_path}{c.RESET}"))

        print()

    def print_menu(self):
        """Affiche les options du menu."""
        print(c.separator("─"))

        if self.is_ready():
            if self.dry_run:
                print(c.menu_option(_("ENTRÉE"), f"{c.YELLOW}" + _("Lancer la SIMULATION") + f"{c.RESET}"))
            else:
                print(c.menu_option(_("ENTRÉE"), f"{c.GREEN}" + _("Lancer l'application") + f"{c.RESET}"))
        else:
            print(f"  {c.DIM}" + _("ENTRÉE") + "  " + _("Lancer (configurer plugin et extraction d'abord)") + f"{c.RESET}")

        print(c.menu_option(_("1-4"), _("Modifier une option")))
        print(c.menu_option("0", _("Quitter")))
        print()

    def input_plugin_path(self) -> bool:
        """Demande le chemin du plugin."""
        print()
        print(c.title("1. " + _("Chemin du plugin Lightroom")))
        print(c.separator())
        print(_("Exemples:"))
        print("  {var0}C:\\Users\\User\\Lightroom\\plugin.lrplugin{var1}".format(var0=c.VALUE, var1=c.RESET))
        print("  {var0}./piwigoPublish.lrplugin{var1}".format(var0=c.VALUE, var1=c.RESET))
        print()

        if self.plugin_path:
            print(_("Actuel:") + f" {c.VALUE}{self.plugin_path}{c.RESET}")
            path = input(c.prompt(_("Nouveau chemin (ENTRÉE pour garder, x pour annuler):") + " ")).strip()
            if path.lower() == 'x':
                print(f"{c.DIM}" + _("Annulation") + f"{c.RESET}")
                return True
            if not path:
                print(c.success(_("Chemin inchangé")))
                return True
        else:
            path = input(c.prompt(_("Chemin du plugin (x pour annuler):") + " ")).strip()
            if path.lower() == 'x':
                print(f"{c.DIM}" + _("Annulation") + f"{c.RESET}")
                return True
            if not path:
                print(c.error(_("Chemin requis!")))
                return False

        is_valid, normalized_path, warning = validate_plugin_path(path)

        if not is_valid:
            print(c.error(warning))
            return False

        if warning:
            print(c.warning(warning))
            print("            " + _("Les plugins Lightroom doivent se terminer par .lrplugin"))
            confirm = input(c.prompt(_("Continuer quand même? [o/N]:") + " ")).strip().lower()
            if confirm not in ['o', 'oui', 'y', 'yes']:
                print(c.error(_("Configuration annulée")))
                return False

        old_path = self.plugin_path
        self.plugin_path = normalized_path
        print(c.success(_("Plugin: {path}").format(path=normalized_path)))

        # Auto-détecter extraction si plugin change
        if old_path != normalized_path:
            self._auto_detect_extraction()
            if self.extraction_dir:
                print(c.info(_("Extraction auto-détectée: {name}").format(name=os.path.basename(self.extraction_dir))))

        return True

    def input_extraction_dir(self) -> bool:
        """Demande le répertoire d'extraction avec choix multiple si plusieurs disponibles."""
        selected_dir, cancelled = choose_tool_output_dir(self.plugin_path, "Extractor", self.extraction_dir)

        if selected_dir is None:
            # Erreur (chemin introuvable, choix invalide) déjà affichée
            return False
        if cancelled:
            # Annulation : dossier actuel conservé tel quel, sans confirmation ni contrôle
            return bool(selected_dir)

        if selected_dir:
            # Re-sélectionner le dossier courant le confirme (même contrôle que
            # pour un nouveau dossier)
            # Vérifier les fichiers requis
            required = ["replacements.json"]
            missing = [f for f in required if not os.path.exists(os.path.join(selected_dir, f))]

            if missing:
                print()
                print(c.warning(_("Fichiers manquants: {files}").format(files=', '.join(missing))))
                print("         " + _("Ce n'est peut-être pas un dossier Extractor valide."))
                confirm = input(c.prompt(_("Continuer quand même? [o/N]:") + " ")).strip().lower()
                if confirm not in ['o', 'oui', 'y', 'yes']:
                    return False

            self.extraction_dir = selected_dir
            print(c.success(_("Dossier d'extraction confirmé: {name}").format(name=os.path.basename(selected_dir))))
            return True

        return False

    def input_dry_run(self):
        """Demande le mode dry-run."""
        print()
        print(c.title("3. " + _("Mode simulation (dry-run)")))
        print(c.separator())
        print(f"  {c.VALUE}" + _("Oui") + f"{c.RESET} = " + _("Affiche les changements SANS modifier les fichiers"))
        print(f"  {c.VALUE}" + _("Non") + f"{c.RESET} = " + _("Applique les modifications (crée des backups)"))
        print()

        current = "O/n" if self.dry_run else "N/o"
        response = input(c.prompt(_("Mode simulation? [{current}]:").format(current=current) + " ")).strip().lower()

        if response in ['o', 'y', 'oui', 'yes']:
            self.dry_run = True
            print(c.success(_("Mode SIMULATION activé")))
        elif response in ['n', 'non', 'no']:
            self.dry_run = False
            print(c.success(_("Mode MODIFICATION activé")))
        else:
            status = _("Simulation") if self.dry_run else _("Modification")
            print(c.success(_("Option inchangée: {status}").format(status=status)))

    def input_backup(self):
        """Demande si créer des sauvegardes."""
        print()
        print(c.title("4. " + _("Sauvegardes .bak")))
        print(c.separator())
        print(_("Crée des copies de sauvegarde avant modification."))
        print(f"{c.WARNING}" + _("Fortement recommandé pour pouvoir revenir en arrière.") + f"{c.RESET}")
        print()

        if self.dry_run:
            print(f"{c.DIM}" + _("(Non utilisé en mode simulation)") + f"{c.RESET}")
            input(f"\n{c.DIM}" + _("Appuyez sur ENTRÉE...") + f"{c.RESET}")
            return

        current = "O/n" if self.create_backup else "N/o"
        response = input(c.prompt(_("Créer des sauvegardes? [{current}]:").format(current=current) + " ")).strip().lower()

        if response in ['o', 'y', 'oui', 'yes', '']:
            self.create_backup = True
            print(c.success(_("Sauvegardes activées")))
        elif response in ['n', 'non', 'no']:
            # Double confirmation
            print(c.warning(_("Êtes-vous sûr de NE PAS vouloir de sauvegardes?")))
            confirm = input(c.prompt(_("Confirmer [o/N]:") + " ")).strip().lower()
            if confirm in ['o', 'oui', 'y', 'yes']:
                self.create_backup = False
                print(c.success(_("Sauvegardes désactivées")))
            else:
                self.create_backup = True
                print(c.success(_("Sauvegardes activées")))
        else:
            status = _("Oui") if self.create_backup else _("Non")
            print(c.success(_("Option inchangée: {status}").format(status=status)))

    def run(self) -> bool:
        """
        Lance le menu interactif avec l'approche "Ready to go".

        Returns:
            True si l'application doit être lancée, False si annulé
        """
        while True:
            self.clear_screen()
            self.print_header()
            self.print_config()
            self.print_menu()

            choice = input(c.prompt(_("Votre choix:") + " ")).strip()

            if choice == '0':
                print()
                print(_("Au revoir!"))
                return False

            elif choice == '' and self.is_ready():
                # Lancer directement
                print()
                if self.dry_run:
                    print(c.success(_("Lancement de la SIMULATION...")))
                else:
                    print(c.success(_("Lancement de l'application...")))
                return True

            elif choice == '1':
                self.input_plugin_path()
                input(f"\n{c.DIM}" + _("Appuyez sur ENTRÉE...") + f"{c.RESET}")

            elif choice == '2':
                self.input_extraction_dir()
                input(f"\n{c.DIM}" + _("Appuyez sur ENTRÉE...") + f"{c.RESET}")

            elif choice == '3':
                self.input_dry_run()
                input(f"\n{c.DIM}" + _("Appuyez sur ENTRÉE...") + f"{c.RESET}")

            elif choice == '4':
                self.input_backup()

            elif choice == '':
                # ENTRÉE mais pas prêt
                print()
                if not self.plugin_path or not os.path.isdir(self.plugin_path):
                    print(c.error(_("Configurez d'abord le chemin du plugin (option 1)")))
                else:
                    print(c.error(_("Configurez d'abord le dossier d'extraction (option 2)")))
                input(f"\n{c.DIM}" + _("Appuyez sur ENTRÉE...") + f"{c.RESET}")

            else:
                print()
                print(c.error(_("Choix invalide: \"{choice}\"").format(choice=choice)))
                input(f"\n{c.DIM}" + _("Appuyez sur ENTRÉE...") + f"{c.RESET}")

    def to_args(self) -> Tuple[str, str, bool, bool]:
        """Retourne les arguments sous forme de tuple."""
        return (
            self.plugin_path,
            self.extraction_dir,
            self.dry_run,
            self.create_backup
        )


def show_interactive_menu(default_plugin_path: str = "") -> Optional[Tuple[str, str, bool, bool]]:
    """
    Affiche le menu interactif et retourne les paramètres.

    Args:
        default_plugin_path: Chemin du plugin pré-configuré (optionnel)

    Returns:
        Tuple avec (plugin_path, extraction_dir, dry_run, create_backup)
        ou None si l'utilisateur a annulé
    """
    menu = ApplicatorMenu(default_plugin_path)

    if menu.run():
        return menu.to_args()

    return None
