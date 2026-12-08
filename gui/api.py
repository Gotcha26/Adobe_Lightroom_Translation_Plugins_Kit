"""
Nom du fichier : api.py

Dépendances : core, core.i18n, core.paths, gui.actions, gui.explorer, gui.jobs, gui.translations

Description :
Routes JSON de l'interface web : état, chaînes d'interface, langue, explorateur de dossiers,
plugin courant, configuration et arrêt. `Api.dispatch` s'appuie sur une table de routes
(méthode, chemin) facile à étendre ; les erreurs sont toujours `{"error": <message traduit>}`.

Usage CLI :
    Non pourvu

Date : 2026-12-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import threading
from typing import Any, Callable, Dict, List, Optional, Tuple

import core
from core.i18n import _, get_current_language, get_supported_languages, set_language
from core.paths import validate_plugin_path
from gui import explorer
from gui.actions import is_prepared
from gui.jobs import JobManager
from gui.translations import language_progress

# Clés de configuration modifiables depuis la page
CONFIG_KEYS = ("prefix", "lang", "temp_dir", "auto_add_gitignore")

# Chaînes sources (français) de la page, par clé stable ; traduites à chaque requête
_UI_SOURCES = {
    "app.title": "Lightroom Translation Kit",
    "prepare.title": "Préparer mon plugin",
    "update.title": "Mettre à jour mes traductions",
    "translate.title": "Traduire",
    "advanced.title": "Outils avancés",
    "plugin.change": "Changer de plugin",
    "quit": "Quitter",
    "language": "Langue",
}


def ui_strings() -> Dict[str, str]:
    """Retourne les chaînes de la page dans la langue courante."""
    return {key: _(text) for key, text in _UI_SOURCES.items()}


Response = Tuple[int, Dict[str, Any]]


def _error(status: int, message: str) -> Response:
    return status, {"error": message}


class Api:
    """Routeur des requêtes `/api/*` (indépendant de la couche HTTP)."""

    def __init__(self, config, jobs: JobManager) -> None:
        self.config = config
        self.jobs = jobs
        # Rappel d'arrêt, posé par le serveur
        self.on_quit: Optional[Callable[[], None]] = None
        self._routes: Dict[Tuple[str, str], Callable[[Dict, Optional[Dict]], Response]] = {
            ("GET", "/api/state"): self._state,
            ("GET", "/api/i18n"): self._i18n,
            ("POST", "/api/lang"): self._lang,
            ("GET", "/api/fs/roots"): self._fs_roots,
            ("GET", "/api/fs/list"): self._fs_list,
            ("POST", "/api/plugin"): self._set_plugin,
            ("GET", "/api/config"): self._get_config,
            ("POST", "/api/config"): self._set_config,
            ("POST", "/api/quit"): self._quit,
        }

    def dispatch(self, method: str, path: str, query: Dict[str, List[str]],
                 body: Optional[Dict]) -> Tuple[int, Dict]:
        """Exécute la route (méthode, chemin) et retourne (statut HTTP, corps JSON)."""
        handler = self._routes.get((method.upper(), path))
        if handler is None:
            return _error(404, _("Route inconnue"))
        return handler(query, body)

    # -- état -----------------------------------------------------------

    def plugin_object(self, path: str) -> Dict[str, Any]:
        """Décrit le plugin donné (validité, préparation, langues installées)."""
        valid, normalized, warning = validate_plugin_path(path)
        prepared = False
        languages: List[Dict[str, Any]] = []
        if valid:
            prepared = is_prepared(normalized)
            progress = language_progress(normalized)
            languages = [{"code": code, "ok": ok, "total": total}
                         for code, (ok, total) in sorted(progress.items())]
        return {
            "path": normalized,
            "name": normalized.replace("\\", "/").rstrip("/").split("/")[-1],
            "valid": bool(valid),
            "warning": warning,
            "prepared": prepared,
            "languages": languages,
        }

    def _state(self, query, body) -> Response:
        path = self.config.get("plugin_path", "") or ""
        current = self.jobs.current()
        return 200, {
            "version": core.__version__,
            "ui_lang": get_current_language(),
            "languages_available": get_supported_languages(),
            "plugin": self.plugin_object(path) if path else None,
            "busy": current is not None,
            "job_id": current.id if current is not None else None,
        }

    def _i18n(self, query, body) -> Response:
        return 200, ui_strings()

    def _lang(self, query, body) -> Response:
        lang = (body or {}).get("lang")
        if not isinstance(lang, str) or not set_language(lang):
            return _error(400, _("Langue non prise en charge"))
        return 200, {"ui_lang": get_current_language()}

    # -- explorateur ----------------------------------------------------

    def _fs_roots(self, query, body) -> Response:
        return 200, {"roots": explorer.list_roots()}

    def _fs_list(self, query, body) -> Response:
        path = (query.get("path") or [""])[0]
        try:
            return 200, explorer.list_dir(path)
        except explorer.NotADirectory as e:
            return _error(400, str(e))

    # -- plugin et configuration ---------------------------------------

    def _set_plugin(self, query, body) -> Response:
        raw = (body or {}).get("path")
        if not isinstance(raw, str):
            return _error(400, _("Chemin de plugin manquant"))
        cleaned = raw.strip().strip("\"'").strip()
        valid, normalized, warning = validate_plugin_path(cleaned)
        if not valid:
            return _error(400, warning or _("Chemin de plugin invalide"))
        self.config.set("plugin_path", normalized)
        return 200, self.plugin_object(normalized)

    def _get_config(self, query, body) -> Response:
        return 200, {key: self.config.get(key) for key in CONFIG_KEYS}

    def _set_config(self, query, body) -> Response:
        data = body or {}
        unknown = [key for key in data if key not in CONFIG_KEYS]
        if unknown:
            return _error(400, _("Clé de configuration non autorisée : {key}").format(key=unknown[0]))
        saved = True
        for key, value in data.items():
            saved = bool(self.config.set(key, value)) and saved
        return 200, {"saved": saved}

    def _quit(self, query, body) -> Response:
        if self.on_quit is not None:
            # Laisse la réponse partir avant l'arrêt du serveur
            timer = threading.Timer(0.2, self.on_quit)
            timer.daemon = True
            timer.start()
        return 200, {"ok": True}
