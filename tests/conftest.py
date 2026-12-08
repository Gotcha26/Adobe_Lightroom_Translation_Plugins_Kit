"""Fixtures partagées des tests du toolkit."""

import json
import os
import shutil
import urllib.error
import urllib.request

import pytest

TOOLKIT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE_PLUGIN = os.path.join(TOOLKIT_ROOT, "tests", "fixtures", "plugin.lrplugin")


@pytest.fixture(autouse=True)
def _french_ui_language():
    """Fige la langue d'interface sur le français (langue source) pour chaque test.

    Les assertions portent sur des libellés français ; sans cela, le résultat
    dépendrait de la langue du poste ou du runner CI.
    """
    from core import i18n

    previous = i18n.get_current_language()
    i18n.set_language("fr")
    yield
    i18n.set_language(previous)


@pytest.fixture
def toolkit_root() -> str:
    """Racine du dépôt."""
    return TOOLKIT_ROOT


@pytest.fixture
def plugin_dir(tmp_path) -> str:
    """Copie du plugin de test dans un dossier temporaire ; renvoie son chemin."""
    dest = tmp_path / "plugin.lrplugin"
    shutil.copytree(FIXTURE_PLUGIN, dest)
    return str(dest)


@pytest.fixture
def isolated_config(monkeypatch, tmp_path) -> str:
    """Isole la configuration : aucun test ne lit ni n'écrit la vraie config.

    Renvoie le dossier temporaire contenant un config.json minimal.
    """
    import LocalizationToolKit
    from tools.translator import config_loader

    config_dir = tmp_path / "config_root"
    config_dir.mkdir()
    minimal = {"lang": "en", "prefix": "$$$/Test", "temp_dir": "__i18n_tmp__"}
    (config_dir / "config.json").write_text(json.dumps(minimal), encoding="utf-8")
    config_dir_str = str(config_dir)

    monkeypatch.setattr(config_loader, "_get_root_dir", lambda: config_dir_str)

    original_init = LocalizationToolKit.ConfigManager.__init__

    def patched_init(self, base_dir=None):
        original_init(self, config_dir_str)

    monkeypatch.setattr(LocalizationToolKit.ConfigManager, "__init__", patched_init)
    return config_dir_str


@pytest.fixture
def server(toolkit_root, isolated_config):
    """Serveur GUI local (port libre, navigateur désactivé)."""
    from gui.server import GuiServer

    s = GuiServer(toolkit_root, port=0, open_browser=False)
    s.start()
    yield s
    s.shutdown()


def write_extractor_session(plugin_dir, stamp, files):
    """Fabrique une session Extractor `<stamp>` dont le `replacements.json` cite des clés.

    `files` associe un chemin relatif au plugin à une liste de (ligne, rôle, clé).
    Le dossier temporaire est celui de la configuration, jamais un nom codé en dur.
    Renvoie le chemin du dossier de session.
    """
    from core.paths import get_i18n_kit_path

    session = os.path.join(get_i18n_kit_path(plugin_dir), "1_Extractor", stamp)
    os.makedirs(session, exist_ok=True)
    data = {"files": {
        path: {"replacements": [
            {"line_num": line, "pattern": role, "original_line": f"-- {key}",
             "members": [{"loc_key": key}]}
            for line, role, key in entries]}
        for path, entries in files.items()}}
    with open(os.path.join(session, "replacements.json"), "w", encoding="utf-8") as f:
        json.dump(data, f)
    return session


def _call(server, method, path, body=None, key=True, origin=None):
    """Appelle l'API du serveur ; retourne (statut, JSON, en-têtes)."""
    req = urllib.request.Request(f"http://127.0.0.1:{server.port}{path}", method=method)
    if key:
        req.add_header("X-LRTK-Key", server.token)
    if origin:
        req.add_header("Origin", origin)
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, data, timeout=5) as r:
            return r.status, json.loads(r.read() or b"{}"), dict(r.headers)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            parsed = json.loads(raw or b"{}")
        except ValueError:
            parsed = {}
        return e.code, parsed, dict(e.headers)
