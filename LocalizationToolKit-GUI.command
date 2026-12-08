#!/bin/sh
# Nom du fichier : LocalizationToolKit-GUI.command
# Description : Lanceur double-clic (macOS) de l'interface graphique (navigateur) du toolkit.
# Date : 2026-12-08
# GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
# Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

cd "$(dirname "$0")" || exit 1
python3 LocalizationToolKit.py gui
