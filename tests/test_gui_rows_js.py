"""
Nom du fichier : test_gui_rows_js.py

Description :
Lance sous Node les tests des modules purs de l'interface web : règles de l'éditeur de
traduction (tests/js/rows.test.mjs → gui/static/views/rows.js) et colorieur Lua avec
localisation de clé (tests/js/lua.test.mjs → gui/static/lua.js). Ignoré si Node est absent.

Date : 2026-12-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.mark.parametrize("script", ["rows.test.mjs", "lua.test.mjs", "review.test.mjs", "steps.test.mjs"])
def test_pure_rules_under_node(script):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node absent")
    result = subprocess.run([node, os.path.join(ROOT, "tests", "js", script)],
                            capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stdout + result.stderr
