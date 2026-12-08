@echo off
rem Nom du fichier : LocalizationToolKit-GUI.cmd
rem Description : Lanceur double-clic de l'interface graphique (navigateur) du toolkit.
rem Date : 2026-12-08
rem GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
rem Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

cd /d "%~dp0"
py -3 LocalizationToolKit.py gui
if errorlevel 9009 python LocalizationToolKit.py gui
if errorlevel 1 pause
