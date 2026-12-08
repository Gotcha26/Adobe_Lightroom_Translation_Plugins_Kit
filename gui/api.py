"""
Nom du fichier : api.py

Dépendances : core, core.i18n, core.paths, gui.actions, gui.explorer, gui.jobs, gui.translations

Description :
Routes JSON de l'interface web : état, chaînes d'interface, langue, explorateur de dossiers,
plugin courant, configuration, arrêt, actions (analyse / lancement), jobs, sauvegardes et
traductions. `Api.dispatch` s'appuie sur une table de routes exactes (méthode, chemin) puis
sur une liste de routes paramétrées (méthode, expression régulière) ; les erreurs sont
toujours `{"error": <message traduit>}`. Le flux SSE des jobs est servi par gui.server.

Usage CLI :
    Non pourvu

Date : 2026-12-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import os
import re
import shutil
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple

import core
from core.i18n import _, get_current_language, get_supported_languages, set_language
from core.paths import backup_once, backup_path_for,get_i18n_kit_path, get_translator_backup_dir, validate_plugin_path
from gui import actions, explorer
from gui.actions import is_prepared, list_backup_sources
from gui.jobs import Busy, JobManager
from tools.translator.common import parse_translation_file
from gui.translations import (StaleVersion, UnknownKey, installed_languages, language_progress,
                              load_language, save_language)

# Clés de configuration modifiables depuis la page
CONFIG_KEYS = ("prefix", "lang", "temp_dir", "auto_add_gitignore")

# Code de langue accepté dans les chemins /api/translations/<lang>
LANG_RE = re.compile(r"^[a-z]{2,3}$")

def N_(text: str) -> str:
    """Marque une chaîne à extraire pour gettext sans la traduire immédiatement."""
    return text


# Chaînes sources (français) de la page, par clé stable ; traduites à chaque requête
UI_STRINGS = {
    "app.title": N_("Lightroom Translation Kit"),
    "prepare.title": N_("Préparer mon plugin"),
    "prepare.desc": N_("Rend le plugin traduisible : extraction des textes et remplacement dans le code."),
    "prepare.done": N_("Ce plugin est déjà préparé : utilisez Mettre à jour"),
    "prepare.options": N_("Options"),
    "update.title": N_("Mettre à jour mes traductions"),
    "update.short": N_("Mettre à jour"),
    "update.desc": N_("Resynchronise les fichiers de traduction avec le code du plugin."),
    "update.disabled": N_("Ce plugin n'est pas encore préparé : utilisez Préparer mon plugin"),
    "translate.title": N_("Traduire"),
    "translate.desc": N_("Ouvre l'éditeur de traductions d'une langue installée."),
    "translate.add": N_("+ langue"),
    "translate.none": N_("Aucune langue installée"),
    "advanced.title": N_("Outils avancés"),
    "tool.restore": N_("Restaurer"),
    "tool.clean": N_("Nettoyer"),
    "tool.compare_versions": N_("Comparer deux versions"),
    "tool.compare_langs": N_("Comparer deux langues"),
    "config.title": N_("Configuration"),
    "config.prefix": N_("Préfixe des clés"),
    "config.lang": N_("Langue source"),
    "config.temp_dir": N_("Dossier temporaire"),
    "config.auto_gitignore": N_("Ajouter automatiquement au .gitignore"),
    "config.save": N_("Enregistrer"),
    "config.saved": N_("Configuration enregistrée"),
    "plugin.change": N_("Changer de plugin"),
    "plugin.change.short": N_("Changer"),
    "plugin.invalid": N_("Ce dossier n'est pas un plugin Lightroom valide"),
    "explorer.title": N_("Choisir le dossier du plugin"),
    "explorer.path": N_("Chemin du dossier"),
    "explorer.browse": N_("Parcourir"),
    "explorer.roots": N_("Emplacements"),
    "explorer.up": N_("Dossier parent"),
    "explorer.choose": N_("Choisir ce dossier"),
    "explorer.cancel": N_("Annuler"),
    "explorer.plugin": N_("plugin"),
    "explorer.empty": N_("Aucun sous-dossier"),
    "soon": N_("Bientôt disponible"),
    "back": N_("Retour"),
    "error": N_("Erreur"),
    "error.network": N_("Impossible de joindre le serveur local"),
    "quit": N_("Quitter"),
    "quit.done": N_("Interface arrêtée : vous pouvez fermer cet onglet."),
    "language": N_("Langue"),
}


def ui_strings() -> Dict[str, str]:
    """Retourne les chaînes de la page dans la langue courante."""
    return {key: _(text) for key, text in UI_STRINGS.items()}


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
            ("GET", "/api/backups"): self._backups,
        }
        # Routes paramétrées, essayées dans l'ordre après la table exacte
        self._patterns: List[Tuple[str, "re.Pattern[str]", Callable[..., Response]]] = [
            ("POST", re.compile(r"^/api/actions/([a-z_]+)/analyze$"), self._action_analyze),
            ("POST", re.compile(r"^/api/actions/([a-z_]+)/run$"), self._action_run),
            ("GET", re.compile(r"^/api/jobs/([0-9a-f]+)$"), self._job_get),
            ("GET", re.compile(r"^/api/translations/([^/]+)$"), self._translation_get),
            ("POST", re.compile(r"^/api/translations/([^/]+)$"), self._translation_save),
            ("POST", re.compile(r"^/api/translations/([^/]+)/restore$"), self._translation_restore),
        ]

    def dispatch(self, method: str, path: str, query: Dict[str, List[str]],
                 body: Optional[Dict]) -> Tuple[int, Dict]:
        """Exécute la route (méthode, chemin) et retourne (statut HTTP, corps JSON)."""
        method = method.upper()
        handler = self._routes.get((method, path))
        if handler is not None:
            return handler(query, body)
        for verb, pattern, param_handler in self._patterns:
            match = pattern.match(path) if verb == method else None
            if match:
                return param_handler(match.group(1), query, body)
        return _error(404, _("Route inconnue"))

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

    # -- actions et jobs ------------------------------------------------

    def _valid_plugin(self) -> Optional[str]:
        """Chemin du plugin configuré s'il est valide, sinon None."""
        path = self.config.get("plugin_path", "") or ""
        if not path:
            return None
        valid, normalized, _warning = validate_plugin_path(path)
        return normalized if valid else None

    @staticmethod
    def _params(body: Optional[Dict]) -> Optional[Dict]:
        params = (body or {}).get("params")
        return params if isinstance(params, dict) else None

    def _action_analyze(self, name: str, query, body) -> Response:
        if name not in actions.ACTIONS:
            return _error(404, _("Action inconnue"))
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        if self.jobs.current() is not None:
            return _error(409, _("Une action est déjà en cours d'exécution."))
        return 200, actions.analyze(name, plugin, self._params(body))

    def _action_run(self, name: str, query, body) -> Response:
        if name not in actions.ACTIONS:
            return _error(404, _("Action inconnue"))
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        params = self._params(body)
        analysis = actions.analyze(name, plugin, params)
        if not analysis.get("allowed"):
            return _error(409, analysis.get("reason") or _("Action non autorisée"))
        try:
            job = self.jobs.start(name, actions.runner(name, plugin, params))
        except Busy as e:
            return _error(409, str(e))
        return 202, {"job_id": job.id}

    def _job_get(self, job_id: str, query, body) -> Response:
        job = self.jobs.get(job_id)
        if job is None:
            return _error(404, _("Job inconnu"))
        return 200, job.snapshot()

    def _backups(self, query, body) -> Response:
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        return 200, {"sources": list_backup_sources(plugin)}

    # -- traductions ----------------------------------------------------

    @staticmethod
    def _installed_lang(plugin: str, lang: str) -> bool:
        return bool(LANG_RE.match(lang)) and lang in installed_languages(plugin)

    def _translation_get(self, lang: str, query, body) -> Response:
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        if not self._installed_lang(plugin, lang):
            return _error(404, _("Langue introuvable"))
        table = load_language(plugin, lang)
        return 200, {
            "lang": table.lang,
            "version": table.version,
            "ok": table.ok,
            "total": table.total,
            "rows": [{"key": r.key, "reference": r.reference, "value": r.value,
                      "state": r.state, "tokens": r.tokens} for r in table.rows],
        }

    def _translation_save(self, lang: str, query, body) -> Response:
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        if not self._installed_lang(plugin, lang):
            return _error(404, _("Langue introuvable"))
        data = body or {}
        version, changes, force = data.get("version"), data.get("changes"), data.get("force", [])
        if (not isinstance(version, str) or not isinstance(changes, dict)
                or not all(isinstance(k, str) and isinstance(v, str) for k, v in changes.items())
                or not isinstance(force, list) or not all(isinstance(k, str) for k in force)):
            return _error(400, _("Requête invalide"))
        if self.jobs.current() is not None:
            return _error(409, _("Une action est déjà en cours d'exécution."))
        try:
            result = save_language(plugin, lang, changes, version, force)
        except StaleVersion as e:
            return _error(409, str(e))
        except UnknownKey as e:
            return _error(400, str(e))
        return 200, {"saved": result.saved, "backup_dir": result.backup_dir,
                     "version": result.version, "errors": result.errors}

    def _translation_restore(self, lang: str, query, body) -> Response:
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        if not self._installed_lang(plugin, lang):
            return _error(404, _("Langue introuvable"))
        backup_dir = (body or {}).get("backup_dir")
        if not isinstance(backup_dir, str) or not backup_dir:
            return _error(400, _("Requête invalide"))
        if self.jobs.current() is not None:
            return _error(409, _("Une action est déjà en cours d'exécution."))
        root = os.path.realpath(get_i18n_kit_path(plugin))
        real = os.path.realpath(backup_dir)
        try:
            inside = os.path.commonpath([root, real]) == root
        except ValueError:  # lecteurs différents (Windows)
            inside = False
        source = os.path.join(real, f"TranslatedStrings_{lang}.txt.bak")
        if not inside or not os.path.isdir(real) or not os.path.isfile(source):
            return _error(400, _("Sauvegarde introuvable"))
        try:
            valid_bak = bool(parse_translation_file(source))
        except (OSError, UnicodeDecodeError):
            valid_bak = False
        if not valid_bak:
            return _error(400, _("Sauvegarde introuvable"))
        target = os.path.join(plugin, f"TranslatedStrings_{lang}.txt")
        # Copie de sûreté de l'état courant (nouvelle session Translator) avant d'écraser
        # (si la session de la seconde courante contient déjà une copie, un suffixe évite de la réutiliser)
        safety_dir = get_translator_backup_dir(plugin)
        base_dir, n = safety_dir, 1
        while os.path.exists(backup_path_for(target, plugin, safety_dir)):
            n += 1
            safety_dir = f"{base_dir}_{n}"
        backup_once(target, plugin, safety_dir)
        shutil.copy2(source, target)
        return 200, {"version": load_language(plugin, lang).version, "backup_dir": safety_dir}
