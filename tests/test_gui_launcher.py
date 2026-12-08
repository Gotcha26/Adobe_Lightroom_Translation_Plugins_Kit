"""
Nom du fichier : test_gui_launcher.py

Description :
Intégration de la GUI web au lanceur : l'arrêt (Ctrl+C) attend la fin de l'action en cours,
et le menu terminal relit la configuration enregistrée par la GUI.

Date : 2026-12-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr
"""

import json
import os
import sys
import threading


def test_stop_gui_waits_for_the_running_job(toolkit_root, isolated_config, capsys):
    import LocalizationToolKit as L
    from gui.server import GuiServer

    gui = GuiServer(toolkit_root, 0, False)
    gui.start()
    console = sys.stdout  # le job redirige stdout vers son journal pendant qu'il tourne
    release = threading.Event()
    job = gui.jobs.start("test", lambda ctx: release.wait(30) and None)
    threading.Timer(0.5, release.set).start()
    L.ToolLauncher._stop_gui(gui, console)
    assert job.status == "done"
    assert gui._closed  # serveur arrêté une fois le job terminé
    assert "Action en cours, attente de la fin… (Ctrl+C à nouveau pour forcer l'arrêt)" in capsys.readouterr().out


def test_second_ctrl_c_forces_the_stop(toolkit_root, isolated_config, capsys, monkeypatch):
    import LocalizationToolKit as L
    from gui.server import GuiServer

    gui = GuiServer(toolkit_root, 0, False)
    gui.start()
    console = sys.stdout
    release = threading.Event()
    job = gui.jobs.start("test", lambda ctx: release.wait(30) and None)

    def interrupted(job_id, timeout):
        raise KeyboardInterrupt

    monkeypatch.setattr(gui.jobs, "wait", interrupted)
    try:
        L.ToolLauncher._stop_gui(gui, console)  # ne lève pas : arrêt forcé
        assert gui._closed
        assert "Arrêt forcé" in capsys.readouterr().out
    finally:
        release.set()
        job.thread.join(5)


def test_menu_reloads_config_after_gui(isolated_config, monkeypatch, plugin_dir):
    import LocalizationToolKit as L

    def fake_gui(self, open_browser=True):
        with open(os.path.join(isolated_config, "config.local.json"), "w", encoding="utf-8") as f:
            json.dump({"plugin_path": plugin_dir, "prefix": "$$$/FromGui"}, f)
        return True

    monkeypatch.setattr(L.ToolLauncher, "run_gui", fake_gui)
    menu = L.MainMenu()
    monkeypatch.setattr(menu, "clear_screen", lambda: None)
    monkeypatch.setattr(menu, "print_header", lambda: None)
    feed = iter(["8", ""])
    monkeypatch.setattr("builtins.input", lambda *_a: next(feed, "0"))
    menu.run()
    assert menu.config.get("plugin_path") == plugin_dir
    assert menu.config.get("prefix") == "$$$/FromGui"
    assert menu.launcher.config is menu.config
